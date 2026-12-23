"""Atualiza o cadastro de ativos a partir da planilha "Gestao Ativos.xlsx" (aba Matriz).

Uso (dentro de backend/):
    python -m app.importar_ativos --pasta ..            # só mostra o que mudaria (não grava)
    python -m app.importar_ativos --pasta .. --gravar   # aplica no banco

Regras:
  - A Matriz manda: cada campo preenchido nela sobrescreve o cadastro. Célula vazia,
    "Não informado" ou "-" não apaga o que já existe no sistema.
  - O ativo é encontrado pelo nome (sem acento/pontuação). Grafias antigas conhecidas do
    mesmo ativo (APELIDOS abaixo) são mescladas: colaboradores, movimentações, fechamentos
    e PRO passam para o cadastro da Matriz.
  - Mesmo nome em mais de uma linha da Matriz (obra nova no mesmo ativo): vale a obra em
    curso; as demais ficam resumidas nas observações.
  - "Engenheiro SST" da Matriz = coordenador técnico do ativo.
  - Em uso = obra não finalizada. Ativos fora da Matriz não são alterados nem excluídos.
"""
import argparse
import re
import sys
from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .db import SessionLocal, criar_tabelas
from .importar import Resolvedor, _achar, _data, _linhas, _tipo_engenharia, _txt, _uf
from .routers.cadastros import mesclar_ativo
from .auditoria import campos_do_tecnico
from .servicos import editores_coordenadores
from .texto import chave_busca, limpar_nome

PLANILHA = "Gestao Ativos"

# chave antiga no sistema -> chave do nome na Matriz (mesmo ativo, grafia diferente)
APELIDOS = {
    "LT 230KV": "LT 03 LT 230KV",
    "LT 500KV": "LT 03 LT 500KV",
    "SE ALEX": "LT 03 SE ALEX",
    "SE MORADA NOVA": "LT 03 SE MORADA NOVA",
    "SE PACATUBA": "LT 03 SE PACATUBA",
    "SE RUSSAS": "LT 03 SE RUSSAS",
    "SE BANABUIU": "LT 03 SE BANABUIU",
    "SE ALAGOINHA": "SE ALAGOINHAS",
    "SE CAMPINA FRANDE II": "SE CAMPINA GRANDE II",
    "SE JARDIIM": "SE JARDIM",
    "UHE PAULO AFONSO I II E III": "UHE PAULO AFONSO I II III",
    "UHE SOBRADINHO BA": "UHE SOBRADINHO",
    "SECC LT BANABUIU MILAGRES": "SECC LT BNB MLG",
    "SECC LT LGZ MILAGRES": "SECC LT LGZ SE MLG",
}

SITUACAO_OBRA = {
    "EM ANDAMENTO": "EM_ANDAMENTO", "RETIRADA DE PENDENCIA": "RETIRADA_PENDENCIA",
    "PARALISADA": "PARALISADA", "A INICIAR": "A_INICIAR", "FINALIZADO": "FINALIZADO", "FINALIZADA": "FINALIZADO",
}
# qual linha vale quando o mesmo ativo aparece mais de uma vez
PRIORIDADE = ["EM_ANDAMENTO", "RETIRADA_PENDENCIA", "PARALISADA", "A_INICIAR", "FINALIZADO", ""]

VAZIOS = {"", "NAO INFORMADO", "NAO INFORMADA", "N A", "NA"}


def _valor(v) -> str:
    texto = " / ".join(p for p in (_txt(x) for x in str(v or "").splitlines()) if p)
    return "" if chave_busca(texto) in VAZIOS else texto


def _data_ok(v) -> date | None:
    return None if _valor(v) == "" else _data(v)


def _cidade(v) -> str:
    """'CASA NOVA-BA' / 'MORADA NOVA - CE' -> 'CASA NOVA'."""
    return re.sub(r"\s*-\s*[A-Z]{2}$", "", limpar_nome(_valor(v)))


def _efetivo(v) -> int | None:
    try:
        return int(float(_valor(v).replace(",", ".")))
    except ValueError:
        return None


def ler_matriz(arquivo: Path) -> list[dict]:
    wb = load_workbook(arquivo, data_only=True, read_only=True)
    ws = next((w for w in wb.worksheets if chave_busca(w.title) == "MATRIZ"), None)
    if ws is None:
        raise ValueError(f"Aba 'Matriz' não encontrada na planilha.")
    linha_cab = next(i for i, row in enumerate(ws.iter_rows(max_row=20, values_only=True), start=1)
                     if any(chave_busca(v) == "PROJETO ATIVO" for v in row if v))
    registros = []
    for x in _linhas(ws, linha_cab, "PROJETO ATIVO"):
        nome = re.sub(r"^SE\.\s*", "SE ", limpar_nome(_valor(x["PROJETO ATIVO"])))  # 'SE. EUNAPOLIS'
        if not nome:
            continue
        registros.append({
            "_linha": x["_linha"],
            "nome": nome,
            "codigo": _valor(x.get("ID REGISTRO")).upper(),
            "tipo_engenharia": _tipo_engenharia(x.get("ENGENHARIA")),
            "tipo_ativo": _valor(x.get("TIPO DE ATIVO")).upper(),
            "uf": _uf(x.get("UF")),
            "municipio": _cidade(x.get("CIDADE DE APOIO")),
            "efetivo": _efetivo(x.get("EFETIVO")),
            "situacao_obra_txt": _valor(x.get("SITUACAO DA OBRA")),
            "situacao_obra": SITUACAO_OBRA.get(chave_busca(x.get("SITUACAO DA OBRA")), ""),
            "situacao_tst": chave_busca(x.get("SITUACAO TST")) if chave_busca(x.get("SITUACAO TST")) in m.SITUACOES_TST else "",
            "construtora": limpar_nome(_valor(x.get("CONSTRUTORA MONTADORA"))),
            "gestor_axia": limpar_nome(_valor(x.get("GESTOR AXIA"))),
            "telefone_gestor_axia": _valor(x.get("TELEFONE GESTOR AXIA")),
            "gestor_fiscalizacao": limpar_nome(_valor(x.get("GESTOR FISCALIZACAO"))),
            "telefone_fiscalizacao": _valor(x.get("TELEFONE FISCALIZACAO")),
            "engenheiro_sst": limpar_nome(_valor(x.get("ENGENHEIRO SST"))),
            "tecnico_sst": limpar_nome(_valor(x.get("TECNICO SST"))),
            "inicio_obra": _data_ok(x.get("INICIO DA OBRA")),
            "energizacao_prevista": _data_ok(x.get("ENERGIZACAO PREVISTA")),
            "finalizacao_obra": _data_ok(x.get("FINALIZACAO DA OBRA")),
            "observacoes": _valor(x.get("OBSERVACOES DE GESTAO")),
        })
    wb.close()
    return registros


def _fmt(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else "?"


def _agrupar(registros: list[dict], avisos: list[str]) -> dict[str, dict]:
    grupos: dict[str, list[dict]] = {}
    for r in registros:
        grupos.setdefault(chave_busca(r["nome"]), []).append(r)
    escolhidos = {}
    for chave, linhas in grupos.items():
        linhas.sort(key=lambda r: (PRIORIDADE.index(r["situacao_obra"]), -(r["inicio_obra"] or date.min).toordinal()))
        principal, outras = linhas[0], linhas[1:]
        if outras:
            nota = "; ".join(f"{r['codigo']} {r['situacao_obra_txt'] or 'sem situação'} "
                             f"({_fmt(r['inicio_obra'])} a {_fmt(r['finalizacao_obra'] or r['energizacao_prevista'])})"
                             for r in outras)
            principal = {**principal, "observacoes": " ".join(
                p for p in (principal["observacoes"], f"[Matriz] Outros registros deste ativo: {nota}.") if p)}
            avisos.append(f"'{principal['nome']}' aparece {len(linhas)}x na Matriz — usado {principal['codigo']} "
                          f"({principal['situacao_obra_txt']}); os demais ({nota}) foram para as observações.")
        escolhidos[chave] = principal
    return escolhidos


def _validar(r: dict, avisos: list[str]):
    ini, ene, fim = r["inicio_obra"], r["energizacao_prevista"], r["finalizacao_obra"]
    ref = f"{r['codigo']} {r['nome']}"
    if ini and ene and ene < ini:
        avisos.append(f"{ref}: energização prevista {_fmt(ene)} antes do início {_fmt(ini)} — conferir na planilha.")
    if ini and fim and fim < ini:
        avisos.append(f"{ref}: finalização {_fmt(fim)} antes do início {_fmt(ini)} — conferir na planilha.")
    if not r["municipio"]:
        avisos.append(f"{ref}: sem cidade de apoio na Matriz.")
    if r["tipo_ativo"] and r["tipo_ativo"] not in m.TIPOS_ATIVO:
        avisos.append(f"{ref}: tipo de ativo '{r['tipo_ativo']}' desconhecido — não gravado.")


CAMPOS = ("codigo", "tipo_engenharia", "tipo_ativo", "uf", "municipio", "efetivo", "situacao_obra", "situacao_tst",
          "construtora", "gestor_axia", "telefone_gestor_axia", "gestor_fiscalizacao", "telefone_fiscalizacao",
          "tecnico_sst", "inicio_obra", "energizacao_prevista", "finalizacao_obra", "observacoes")


def sincronizar(db: Session, arquivo: Path) -> list[str]:
    """Aplica a Matriz no banco (sem commit) e devolve o relatório."""
    criar_tabelas()
    avisos: list[str] = []
    detalhes: list[str] = []
    registros = ler_matriz(arquivo)
    matriz = _agrupar(registros, avisos)

    ativos = {a.chave: a for a in db.scalars(select(m.Ativo))}

    # 1) grafias antigas do mesmo ativo
    n_mesclados = 0
    for antiga, nova in APELIDOS.items():
        origem = ativos.get(antiga)
        if origem is None or nova not in matriz:
            continue
        destino = ativos.get(nova)
        if destino is None:
            detalhes.append(f"Renomeado: '{origem.nome}' -> '{matriz[nova]['nome']}'.")
            origem.nome, origem.chave = matriz[nova]["nome"], nova
            ativos[nova] = origem
        else:
            mesclar_ativo(db, origem, destino)
            detalhes.append(f"Mesclado: '{origem.nome}' -> '{destino.nome}'.")
            n_mesclados += 1
        del ativos[antiga]
    db.flush()
    db.expire_all()  # as mesclas foram feitas com UPDATE direto

    # 2) coordenadores = engenheiros SST
    r = Resolvedor(db, avisos)
    for c in db.scalars(select(m.Coordenador)):
        r.coord[c.chave] = c
        if c.apelido:
            r.coord.setdefault(chave_busca(c.apelido), c)
    coord_antes = set(r.coord.values())

    # 3) aplica cada linha
    n_novos = n_alterados = 0
    pelo_coordenador = editores_coordenadores(db)
    pelo_tecnico = campos_do_tecnico(db, "ativo")  # efetivo que o técnico da obra informou no sistema
    efetivo_do_tecnico = []
    mantidos = []
    for chave, reg in matriz.items():
        _validar(reg, avisos)
        obj = ativos.get(chave)
        novo = obj is None
        if not novo and obj.atualizado_por_id in pelo_coordenador:
            mantidos.append(obj.nome)  # o coordenador atualizou no sistema: vale o que ele gravou
            continue
        if novo:
            obj = m.Ativo(nome=reg["nome"], chave=chave, numero="")
            db.add(obj)
            ativos[chave] = obj
        mudancas = []
        valores = {campo: reg[campo] for campo in CAMPOS}
        if valores["tipo_ativo"] not in m.TIPOS_ATIVO:
            valores["tipo_ativo"] = ""
        coord = r.coordenador(reg["engenheiro_sst"]) if reg["engenheiro_sst"] else None
        if coord is not None and coord not in coord_antes:
            coord_antes.add(coord)
            avisos.append(f"Coordenador novo cadastrado a partir do engenheiro SST: '{coord.nome}'.")
        valores["coordenador"] = coord
        if reg["situacao_obra"]:
            valores["em_uso"] = reg["situacao_obra"] != "FINALIZADO"
        alterou = False
        for campo, valor in valores.items():
            if valor is None or valor == "":
                continue  # vazio na Matriz não apaga o que existe
            if not novo and (obj.id, campo) in pelo_tecnico:
                if getattr(obj, campo) != valor:
                    efetivo_do_tecnico.append(f"{obj.nome}: {getattr(obj, campo)} (Matriz traz {valor})")
                continue  # o técnico da obra atualizou no sistema: vale o que ele gravou
            atual = getattr(obj, campo)
            if atual == valor or (isinstance(valor, str) and chave_busca(atual) == chave_busca(valor)):
                continue  # igual, ou só muda acento/pontuação (a Matriz grafa 'ICÔ', o certo é 'ICÓ')
            # só lista troca de valor já existente; preencher campo vazio é atualização normal
            if not novo and campo != "observacoes" and atual not in (None, ""):
                antes = atual.nome if isinstance(atual, m.Coordenador) else atual
                depois = valor.nome if isinstance(valor, m.Coordenador) else valor
                mudancas.append(f"{campo}: {antes} -> {depois}")
            setattr(obj, campo, valor)
            alterou = True
        if novo:
            n_novos += 1
            detalhes.append(f"Novo: {reg['codigo']} {reg['nome']}.")
        elif alterou:
            n_alterados += 1
            if mudancas:
                detalhes.append(f"Alterado: {reg['nome']} — " + "; ".join(mudancas))
    db.flush()

    fora = sorted(a.nome for k, a in ativos.items() if k not in matriz)
    resumo = [
        f"Registros na Matriz: {len(registros)} ({len(matriz)} ativos distintos)",
        f"Ativos novos: {n_novos}",
        f"Ativos atualizados: {n_alterados}",
        f"Cadastros duplicados mesclados: {n_mesclados}",
        f"Ativos do sistema fora da Matriz (mantidos como estão): {len(fora)}",
        f"Ativos atualizados pelo coordenador no sistema (planilha ignorada): {len(mantidos)}",
        f"Efetivo informado pelo técnico da obra (Matriz ignorada nesse campo): {len(efetivo_do_tecnico)}",
    ]
    return (resumo + ["", "Mudanças em dados que já existiam:"] + (detalhes or ["nenhuma"])
            + ["", "Fora da Matriz:"] + (fora or ["nenhum"])
            + ["", "Mantidos como o coordenador gravou:"] + (sorted(mantidos) or ["nenhum"])
            + ["", "Efetivo mantido como o técnico informou:"] + (sorted(efetivo_do_tecnico) or ["nenhum"])
            + ["", "Pontos para conferir:"] + (avisos or ["nenhum"]))


def main():
    parser = argparse.ArgumentParser(description="Atualiza os ativos pela planilha Gestao Ativos (aba Matriz)")
    parser.add_argument("--pasta", default="..", help="pasta onde está o Gestao Ativos*.xlsx")
    parser.add_argument("--gravar", action="store_true", help="grava no banco (sem isto, só simula)")
    args = parser.parse_args()
    arquivo = _achar(Path(args.pasta), PLANILHA)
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
