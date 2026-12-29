"""Atualiza os registros de PRO a partir da planilha "Controle Evidencias PRO*.xlsx" (aba Controle PRO).

Uso (dentro de backend/):
    python -m app.importar_pro --pasta ..            # só mostra o que mudaria (não grava)
    python -m app.importar_pro --pasta .. --gravar   # aplica no banco

Regras:
  - Cada linha é casada com o registro existente por ativo + data + atividade (+ contratada).
    Casou: a planilha atualiza documentos, contratada, coordenador e textos. Não casou: registro novo.
  - Texto vazio na planilha (observação, próxima ação, link, prazo) não apaga o que existe.
  - Registro do banco que não está mais na planilha é excluído só se nunca foi criado/editado
    pelo sistema; os demais ficam e são listados para conferência.
  - Nomes antigos de ativos (APELIDOS de importar_ativos.py) apontam para o cadastro atual.
  - Ao final, as pendências automáticas são recalculadas (PRO completo fecha a pendência).
"""
import argparse
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .db import SessionLocal, criar_tabelas
from .importar import Resolvedor, _achar, _data, _linhas, _situacao_doc, _txt
from .importar_ativos import APELIDOS
from .pendencias import atualizar_pendencias
from .texto import chave_busca

PLANILHA = "Controle Evidencias PRO"
DOCS = {"apr": "APR", "pex": "PEX", "cr": "CR", "lista_forum": "LISTA DE FORUM DE APROVACAO",
        "lista_rpac": "LISTA RPAC", "forum_aprovacao": "FORUM DE APROVACAO"}


def _chave(ativo_id: int, data: date, atividade: str, contratada_id: int) -> tuple:
    return ativo_id, data, chave_busca(atividade), contratada_id


def _br(d) -> str:
    return f"{d:%d/%m/%Y}" if d else "?"


def sincronizar(db: Session, arquivo: Path) -> list[str]:
    """Aplica a planilha no banco (sem commit) e devolve o relatório."""
    criar_tabelas()
    avisos: list[str] = []
    wb = load_workbook(arquivo, data_only=True, read_only=True)
    ws = next((w for w in wb.worksheets if chave_busca(w.title) == "CONTROLE PRO"), None)
    if ws is None:
        raise ValueError(f"Aba 'Controle PRO' não encontrada na planilha.")
    linha_cab = next(i for i, row in enumerate(ws.iter_rows(max_row=20, values_only=True), start=1)
                     if any(chave_busca(v) == "ATIVIDADE" for v in row if v))
    linhas = list(_linhas(ws, linha_cab, "ATIVO"))
    wb.close()

    # cadastros atuais (o Resolvedor cria só o que faltar)
    r = Resolvedor(db, avisos)
    for c in db.scalars(select(m.Coordenador)):
        r.coord[c.chave] = c
        if c.apelido:
            r.coord.setdefault(chave_busca(c.apelido), c)
    for a in db.scalars(select(m.Ativo)):
        r.ativos[a.chave] = a
    for c in db.scalars(select(m.Contratada)):
        r.contratadas[c.chave] = c
    ativos_antes, contratadas_antes = len({id(v) for v in r.ativos.values()}), len(r.contratadas)

    existentes: dict[tuple, list[m.RegistroPRO]] = {}
    # PRO de técnico ainda não aprovado está fora da base: a planilha não casa com ele nem o altera
    todos = list(db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.aprovacao == "APROVADO")
                            .order_by(m.RegistroPRO.id)))
    for p in todos:
        existentes.setdefault(_chave(p.ativo_id, p.data, p.atividade, p.contratada_id), []).append(p)

    vistos: set[int] = set()
    n_novos = n_alterados = 0
    mudancas_docs = Counter()
    # documentos avaliados/enviados pelo sistema: a planilha não rebaixa (aprovado = OK; enviado = A validar)
    pelo_sistema: dict[tuple[int, str], str] = {}
    for d in db.scalars(select(m.DocumentoPRO).order_by(m.DocumentoPRO.id)):
        if d.status == "APROVADO":
            pelo_sistema[(d.registro_pro_id, d.campo)] = "OK"
        elif d.status == "AGUARDANDO" and pelo_sistema.get((d.registro_pro_id, d.campo)) != "OK":
            pelo_sistema[(d.registro_pro_id, d.campo)] = "A_VALIDAR"
    mantidos_sistema = 0

    for x in linhas:
        data_reg = _data(x.get("DATA"))
        if not data_reg:
            avisos.append(f"Linha {x['_linha']}: sem data válida — ignorada.")
            continue
        nome_ativo = chave_busca(x["ATIVO"])
        ativo = r.ativos.get(APELIDOS.get(nome_ativo, nome_ativo)) or r.ativo(x["ATIVO"])
        if ativo.id is None:
            avisos.append(f"Linha {x['_linha']}: ativo '{ativo.nome}' não existia — cadastrado, conferir.")
        db.flush()
        contratada = r.contratada(x.get("CONTRATADA") or "NÃO INFORMADA")
        coord = r.coordenador(x.get("COORDENADOR TECNICO")) or ativo.coordenador
        db.flush()
        atividade = _txt(x.get("ATIVIDADE")) or "(sem descrição)"

        candidatos = existentes.get(_chave(ativo.id, data_reg, atividade, contratada.id))
        if not candidatos:  # contratada pode ter mudado na planilha
            candidatos = next((lst for k, lst in existentes.items()
                               if k[:3] == _chave(ativo.id, data_reg, atividade, 0)[:3] and any(p.id not in vistos for p in lst)), None)
        obj = next((p for p in candidatos or [] if p.id not in vistos), None)

        link = _txt(x.get("LINK DA EVIDENCIA"))
        valores = {
            "contratada": contratada, "ativo": ativo, "coordenador": coord, "data": data_reg, "atividade": atividade,
            **{campo: _situacao_doc(x.get(col)) for campo, col in DOCS.items()},
            "observacao": _txt(x.get("OBSERVACAO ORIGINAL")),
            "responsavel_acao": _txt(x.get("RESPONSAVEL PELA ACAO")),
            "proxima_acao": _txt(x.get("PROXIMA ACAO")),
            "link_evidencia": link if link.lower().startswith(("http://", "https://")) else "",
            "prazo": _data(x.get("PRAZO")),
        }
        if obj is None:
            db.add(m.RegistroPRO(**valores))
            n_novos += 1
            continue
        vistos.add(obj.id)
        alterou = False
        for campo, valor in valores.items():
            if valor in (None, "") or getattr(obj, campo) == valor:
                continue
            if campo in DOCS and (obj.id, campo) in pelo_sistema and valor != "OK" and valor != "NA":
                mantidos_sistema += 1  # aprovado/enviado no sistema: planilha atrasada não desfaz
                continue
            if campo in DOCS:
                mudancas_docs[f"{getattr(obj, campo)} -> {valor}"] += 1
            setattr(obj, campo, valor)
            alterou = True
        if alterou:
            n_alterados += 1
            if obj.atualizado_por_id:
                avisos.append(f"PRO {ativo.nome} {_br(data_reg)}: tinha sido editado no sistema e foi sobrescrito "
                              "pela planilha — conferir.")
    db.flush()

    n_excluidos, mantidos = 0, []
    for p in todos:
        if p.id in vistos:
            continue
        if p.criado_por_id is None and p.atualizado_por_id is None:
            db.delete(p)
            n_excluidos += 1
        else:
            mantidos.append(f"{p.ativo.nome} {_br(p.data)} — {p.atividade[:80]}")
    db.flush()

    pend = atualizar_pendencias(db)
    na_base = db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.aprovacao == "APROVADO")).all()
    abertos = sum(1 for p in na_base if p.documentos_em_aberto)
    total = len(na_base)
    resumo = [
        f"Linhas na planilha: {len(linhas)}",
        f"Registros novos: {n_novos}",
        f"Registros atualizados: {n_alterados}"
        + (f" (documentos: {', '.join(f'{k} {q}x' for k, q in mudancas_docs.most_common())})" if mudancas_docs else ""),
        f"Registros excluídos (saíram da planilha): {n_excluidos}",
        f"Documentos mantidos como enviados/aprovados no sistema: {mantidos_sistema}",
        f"Total de registros de PRO: {total} — com documentos em aberto: {abertos}",
        f"Ativos novos: {len({id(v) for v in r.ativos.values()}) - ativos_antes}",
        f"Contratadas novas: {len(r.contratadas) - contratadas_antes}",
        f"Pendências: {pend['novas']} nova(s), {pend['reabertas']} reaberta(s), {pend['resolvidas']} resolvida(s)",
    ]
    return (resumo + ["", "Fora da planilha, mantidos (criados/editados no sistema):"] + (mantidos or ["nenhum"])
            + ["", "Pontos para conferir:"] + (avisos or ["nenhum"]))


def main():
    parser = argparse.ArgumentParser(description="Atualiza os registros de PRO pela planilha Controle Evidencias PRO")
    parser.add_argument("--pasta", default="..", help="pasta onde está o Controle Evidencias PRO*.xlsx")
    parser.add_argument("--gravar", action="store_true", help="grava no banco (sem isto, só simula)")
    args = parser.parse_args()
    pasta = Path(args.pasta)
    candidatos = sorted((p for p in pasta.glob("*.xlsx") if chave_busca(p.stem).startswith(chave_busca(PLANILHA))),
                        key=lambda p: p.stat().st_mtime, reverse=True)
    arquivo = candidatos[0] if candidatos else _achar(pasta, PLANILHA)  # a mais recente
    sys.stdout.reconfigure(encoding="utf-8")
    with SessionLocal() as db:
        linhas = sincronizar(db, arquivo)
        if args.gravar:
            db.commit()
        else:
            db.rollback()
    print(f"Planilha: {arquivo.name}")
    print("\n".join(linhas))
    print("\nGRAVADO no banco." if args.gravar else "\nSIMULAÇÃO — nada foi gravado. Rode com --gravar para aplicar.")


if __name__ == "__main__":
    main()
