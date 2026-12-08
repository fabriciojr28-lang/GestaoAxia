"""Importa o export diário "Plano de ação ABERTO DENTRO E FORA DO PRAZO" (aba Export).

Uso (dentro de backend/):
    python -m app.importar_planos --pasta ..            # simula e mostra o relatório
    python -m app.importar_planos --pasta .. --gravar   # grava

Também pela tela (Plano de Ação › Atualizar pela planilha do dia). Regras:
  - cada plano é identificado pelo ID P.A: plano novo entra, plano existente tem os dados atualizados;
  - o "Projeto" é ligado ao ativo do sistema (e por ele ao coordenador responsável);
  - o export só traz planos ABERTOS: o que some dele saiu da lista de abertos e passa a "Concluído";
  - status atualizado no sistema (pelo coordenador ou pela equipe interna) não é desfeito por planilha
    atrasada: a planilha só o muda quando traz um avanço NOVO (ex.: de Execução para Concluído).
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .db import SessionLocal, criar_tabelas
from .importar import _achar, _data, _linhas, _txt
from .importar_ativos import APELIDOS
from .texto import chave_busca, limpar_nome

PLANILHA = "Plano de acao"
CRITICIDADE = {"ALTO": "ALTO", "ALTA": "ALTO", "MODERADO": "MODERADO", "MODERADA": "MODERADO", "MEDIO": "MODERADO",
               "BAIXO": "BAIXO", "BAIXA": "BAIXO"}
STATUS = {"EXECUCAO": "EXECUCAO", "VERIFICACAO": "VERIFICACAO", "CONCLUIDO": "CONCLUIDO", "FINALIZADO": "CONCLUIDO",
          "ENCERRADO": "CONCLUIDO"}
FRACAO_MINIMA = 0.5  # planilha com menos da metade dos planos abertos conhecidos é tratada como incompleta


def _texto_longo(valor) -> str:
    """Mantém quebras de linha das descrições; tira espaços sobrando."""
    if valor is None:
        return ""
    return "\n".join(" ".join(linha.split()) for linha in str(valor).strip().splitlines()).strip()


def _compacta(chave: str) -> str:
    return chave.replace(" ", "")


class LigaAtivo:
    """Liga o nome do Projeto ao ativo: vínculo salvo na tela, grafias conhecidas e comparação tolerante."""

    def __init__(self, db: Session):
        self.ativos = {a.chave or chave_busca(a.nome): a for a in db.scalars(select(m.Ativo))}
        self.vinculos = {v.chave: v.ativo_id for v in db.scalars(select(m.VinculoProjeto))}
        self.por_id = {a.id: a for a in self.ativos.values()}

    def __call__(self, projeto: str) -> m.Ativo | None:
        chave = chave_busca(projeto)
        if not chave:
            return None
        if chave in self.vinculos:
            return self.por_id.get(self.vinculos[chave])
        chave = chave_busca(APELIDOS.get(chave, chave))
        if chave in self.ativos:
            return self.ativos[chave]
        sem_se, comp = chave.removeprefix("SE "), _compacta(chave)
        regras = (
            lambda k: k.removeprefix("SE ") == sem_se,                      # 'SE ALEX' ~ 'ALEX'
            lambda k: _compacta(k).endswith(comp),                           # 'LT- 500 KV' ~ 'LT 03 - LT-500KV'
            lambda k: _compacta(k).endswith(_compacta(sem_se)),              # 'SE BANABUIU' ~ 'LT 03 - SE BANABUIU'
            lambda k: comp.startswith(_compacta(k)) and len(k) >= 8,         # 'EOL CASA NOVA B' ~ 'EOL CASA NOVA'
        )
        for regra in regras:
            achados = {a.id: a for k, a in self.ativos.items() if regra(k)}
            if len(achados) == 1:
                return next(iter(achados.values()))
            if len(achados) > 1:
                em_uso = [a for a in achados.values() if a.em_uso]
                if len(em_uso) == 1:
                    return em_uso[0]
        return None


def _ler(arquivo) -> list[dict]:
    wb = load_workbook(arquivo, data_only=True)
    ws = next((w for w in wb.worksheets if any(chave_busca(c.value) == "ID P A" for c in w[1] if c.value)), None)
    if ws is None:
        raise ValueError("Coluna 'ID P.A' não encontrada: envie o export do Plano de Ação (aba Export).")
    linhas = list(_linhas(ws, 1, "ID P.A"))
    wb.close()
    return linhas


def sincronizar(db: Session, arquivo) -> list[str]:
    """Aplica o export nos planos de ação (sem commit) e devolve o relatório."""
    criar_tabelas()
    linhas = _ler(arquivo)
    liga = LigaAtivo(db)
    agora = datetime.now(timezone.utc)
    existentes = {p.id_pa: p for p in db.scalars(select(m.PlanoAcao))}
    abertos_antes = {k for k, p in existentes.items() if p.na_ultima_planilha and p.status_planilha != "CONCLUIDO"}

    vistos: set[int] = set()
    avisos, novos, mantidos, avancos, sem_ativo = [], [], [], [], {}
    for x in linhas:
        if str(x["ID P A"]).strip().lower().startswith("filtros aplicados"):
            continue  # rodapé do export com os filtros usados
        try:
            id_pa = int(float(x["ID P A"]))
        except (TypeError, ValueError):
            avisos.append(f"Linha {x['_linha']}: ID P.A inválido ({x['ID P A']}) — ignorada.")
            continue
        if id_pa in vistos:
            avisos.append(f"Linha {x['_linha']}: ID P.A {id_pa} repetido — mantida a primeira linha.")
            continue
        vistos.add(id_pa)

        projeto = _txt(x.get("PROJETO"))
        ativo = liga(projeto)
        if ativo is None and projeto:
            sem_ativo[limpar_nome(projeto)] = sem_ativo.get(limpar_nome(projeto), 0) + 1
        criticidade = CRITICIDADE.get(chave_busca(x.get("NIVEL DE CRITICIDADE")), "")
        finalizado = _data(x.get("DATA FINALIZADO"))
        status_planilha = "CONCLUIDO" if finalizado else STATUS.get(chave_busca(x.get("STATUS GERAL")), "EXECUCAO")
        dados = {
            "data_registro": _data(x.get("DATA REGISTRO")), "regional": _txt(x.get("REGIONAL")),
            "projeto": limpar_nome(projeto), "origem": _txt(x.get("ORIGEM")),
            "verificador": limpar_nome(x.get("VERIFICADOR DO PLANO")), "executor": limpar_nome(x.get("EXECUTOR DO PLANO")),
            "responsaveis_copia": _txt(x.get("RESPONS COPIA")).strip(" ,"),
            "area_avaliada": _txt(x.get("AREA AVALIADA")), "contratada": limpar_nome(x.get("CONTRATADA")),
            "requisito": _texto_longo(x.get("REQUISITO AVALIADO")), "descricao": _texto_longo(x.get("DESCRICAO AVALIADOR")),
            "plano": _texto_longo(x.get("PLANO DE ACAO")), "tema": limpar_nome(x.get("TEMA P A")),
            "nome_uo": _txt(x.get("NOME UO")), "ver_e_agir": _txt(x.get("VER E AGIR")), "criticidade": criticidade,
            "data_prazo": _data(x.get("DATA PRAZO")), "data_finalizado": finalizado,
            "status_prazo_planilha": _txt(x.get("STATUS PRAZO")),
        }
        p = existentes.get(id_pa)
        if p is None:
            p = m.PlanoAcao(id_pa=id_pa, status=status_planilha, status_planilha=status_planilha,
                            ativo_id=ativo.id if ativo else None, **dados)
            db.add(p)
            existentes[id_pa] = p
            novos.append(id_pa)
        else:
            for campo, valor in dados.items():
                setattr(p, campo, valor)
            if ativo is not None:
                p.ativo_id = ativo.id
            _aplicar_status(p, status_planilha, mantidos, avancos)
        p.na_ultima_planilha = True
        p.atualizado_planilha_em = agora

    # planos abertos que sumiram do export: saíram da lista de abertos
    sumiram = [k for k in abertos_antes if k not in vistos]
    if abertos_antes and len(abertos_antes & vistos) < FRACAO_MINIMA * len(abertos_antes):
        raise ValueError(f"A planilha traz só {len(abertos_antes & vistos)} dos {len(abertos_antes)} planos abertos "
                         "conhecidos — parece incompleta (filtro aplicado?). Nada foi alterado.")
    encerrados = []
    for k in sumiram:
        p = existentes[k]
        p.na_ultima_planilha = False
        if _aplicar_status(p, "CONCLUIDO", mantidos, avancos):
            encerrados.append(k)
    db.flush()

    total = len(existentes)
    abertos = sum(1 for p in existentes.values() if p.status != "CONCLUIDO")
    rel = [
        f"Planos na planilha: {len(vistos)}",
        f"Planos novos: {len(novos)}",
        f"Planos atualizados: {len(vistos) - len(novos)}",
        f"Saíram da lista de abertos (passaram a Concluído): {len(encerrados)}",
        f"Status mantido como atualizado no sistema (planilha sem novidade): {len(mantidos)}",
        f"Status atualizado no sistema e avançado pela planilha: {len(avancos)}",
        f"Planos no sistema: {total} ({abertos} em aberto)",
    ]
    if sem_ativo:
        rel += ["", "Projetos sem ativo vinculado (vincule na tela Plano de Ação):",
                *[f"  {nome}: {n} plano(s)" for nome, n in sorted(sem_ativo.items())]]
    if mantidos:
        rel += ["", "Mantidos como atualizados no sistema:", *[f"  {x}" for x in mantidos]]
    if avancos:
        rel += ["", "Avançados pela planilha:", *[f"  {x}" for x in avancos]]
    if avisos:
        rel += ["", "Pontos para conferir:", *avisos]
    return rel


def _aplicar_status(p: m.PlanoAcao, novo: str, mantidos: list, avancos: list) -> bool:
    """Atualiza status_planilha e, se for o caso, o status em vigor. Devolve True se o status em vigor mudou."""
    anterior_planilha = p.status_planilha
    p.status_planilha = novo
    if p.status_editado_por_id is None:
        mudou = p.status != novo
        p.status = novo
        return mudou
    # status atualizado no sistema: só muda com novidade da planilha que seja um avanço
    ordem = m.ORDEM_STATUS_PLANO
    if novo != anterior_planilha and ordem[novo] > ordem.get(p.status, 0):
        avancos.append(f"P.A {p.id_pa}: {m.STATUS_PLANO[p.status]} → {m.STATUS_PLANO[novo]}")
        p.status = novo
        return True
    if novo != p.status:
        mantidos.append(f"P.A {p.id_pa}: sistema {m.STATUS_PLANO[p.status]}, planilha {m.STATUS_PLANO[novo]}")
    return False


def main():
    parser = argparse.ArgumentParser(description="Atualiza os planos de ação pelo export do dia")
    parser.add_argument("--pasta", default="..", help="pasta onde está o 'Plano de ação*.xlsx'")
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


if __name__ == "__main__":
    main()
