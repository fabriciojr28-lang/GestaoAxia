"""Importa o export "Detalhamento de Ações" (ações de tratamento de incidentes, aba Export).

Uso (dentro de backend/):
    python -m app.importar_acoes_incidente --pasta ..            # simula e mostra o relatório
    python -m app.importar_acoes_incidente --pasta .. --gravar   # grava

Também pela tela (Ações de incidentes › Atualizar pela planilha do dia). Regras:
  - cada ação é identificada pelo ID Ação: ação nova entra, ação existente tem os dados atualizados;
  - o export traz o histórico (concluídas e abertas); ação que sumiu dele é mantida e marcada
    como "fora da última planilha" — nada é apagado;
  - planilha com menos da metade das ações conhecidas é recusada (provável filtro diferente).
"""
import argparse
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .db import SessionLocal, criar_tabelas
from .importar import _achar, _data, _linhas, _txt
from .importar_planos import _texto_longo
from .texto import chave_busca, limpar_nome

PLANILHA = "Detalhamento de Acoes"
FRACAO_MINIMA = 0.5
ANO_MIN, ANO_MAX = 2020, 2030  # datas fora disso são tratadas como erro de digitação
_DATA = re.compile(r"^\s*(\d{7,8})\s*-\s*")


def _valida(texto: str) -> date | None:
    try:
        d = date(int(texto[:4]), int(texto[4:6]), int(texto[6:8]))
    except ValueError:
        return None
    return d if ANO_MIN <= d.year <= ANO_MAX else None


def corrigir_digitacao(texto: str) -> date | None:
    """Data AAAAMMDD impossível ('22060911', '20206506'): testa a troca de dois dígitos vizinhos e
    só corrige quando uma única troca dá data válida no período esperado (2206 -> 2026)."""
    if len(texto) != 8 or not texto.isdigit():
        return None
    achadas = {d for i in range(7) if (d := _valida(texto[:i] + texto[i + 1] + texto[i] + texto[i + 2:]))}
    return achadas.pop() if len(achadas) == 1 else None


def _data_compacta(texto: str) -> date | None:
    """'20260807' -> 07/08/2026; '2026615' -> 15/06/2026 (mês sem zero à esquerda)."""
    ano, resto = int(texto[:4]), texto[4:]
    mes, dia = (int(resto[:2]), int(resto[2:])) if len(resto) == 4 else (int(resto[:1]), int(resto[1:]))
    try:
        d = date(ano, mes, dia)
        if ANO_MIN <= d.year <= ANO_MAX:
            return d
    except ValueError:
        pass
    return corrigir_digitacao(texto)


def ler_incidente(plano: str) -> dict:
    """'20261109 - Potencial Alto - Região Nordeste - Típico sem afastamento - Descrição' em partes."""
    resto, data_inc = plano.strip(), None
    achado = _DATA.match(resto)
    if achado:
        data_inc = _data_compacta(achado.group(1))
        resto = resto[achado.end():]
    partes = [p.strip() for p in resto.split(" - ")]
    potencial = False
    if partes and chave_busca(partes[0]).startswith("POTENCIAL"):
        potencial = "ALTO" in chave_busca(partes[0])
        partes = partes[1:]
    if partes and chave_busca(partes[0]).startswith("REGIAO"):
        partes = partes[1:]
    tipo = partes[0] if len(partes) > 1 else ""
    descricao = " - ".join(partes[1:] if tipo else partes)
    return {"data_incidente": data_inc, "potencial_alto": potencial, "tipo_incidente": tipo[:80], "incidente": descricao}


def _ler(arquivo) -> list[dict]:
    wb = load_workbook(arquivo, data_only=True)
    ws = next((w for w in wb.worksheets if any(chave_busca(c.value) == "ID ACAO" for c in w[1] if c.value)), None)
    if ws is None:
        raise ValueError("Coluna 'ID Ação' não encontrada: envie o export Detalhamento de Ações (aba Export).")
    linhas = list(_linhas(ws, 1, "ID Ação"))
    wb.close()
    return linhas


def sincronizar(db: Session, arquivo) -> list[str]:
    """Aplica o export nas ações de incidente (sem commit) e devolve o relatório."""
    criar_tabelas()
    linhas = _ler(arquivo)
    agora = datetime.now(timezone.utc)
    existentes = {a.id_acao: a for a in db.scalars(select(m.AcaoIncidente))}
    conhecidas = {k for k, a in existentes.items() if a.na_ultima_planilha}

    vistos: set[int] = set()
    avisos, novas, atualizadas, datas_estranhas, incidentes_corrigidos = [], 0, 0, [], set()
    for x in linhas:
        try:
            id_acao = int(float(x["ID ACAO"]))
        except (TypeError, ValueError):
            avisos.append(f"Linha {x['_linha']}: ID Ação inválido ({x['ID ACAO']}) — ignorada.")
            continue
        if id_acao in vistos:
            avisos.append(f"Linha {x['_linha']}: ID Ação {id_acao} repetido — mantida a primeira linha.")
            continue
        vistos.add(id_acao)
        try:
            id_plano = int(float(x.get("ID PLANO")))
        except (TypeError, ValueError):
            id_plano = None
        plano = _texto_longo(x.get("PLANO DE ACAO"))
        prevista = _data(x.get("DATA PREVISTA DE CONCLUSAO"))
        if prevista and not ANO_MIN <= prevista.year <= ANO_MAX:
            original = prevista.strftime("%d/%m/%Y")
            prevista = corrigir_digitacao(prevista.strftime("%Y%m%d"))
            datas_estranhas.append(f"ID Ação {id_acao}: data prevista {original} → "
                                   + (prevista.strftime("%d/%m/%Y") if prevista else "sem data (não deu para corrigir)"))
        prefixo = _DATA.match(plano)
        if prefixo and len(prefixo.group(1)) == 8 and not _valida(prefixo.group(1)):
            corrigida = corrigir_digitacao(prefixo.group(1))
            incidentes_corrigidos.add(f"{prefixo.group(1)} → " + (corrigida.strftime("%d/%m/%Y") if corrigida else "sem data"))
        dados = {
            "id_plano": id_plano, "titulo": _texto_longo(x.get("TITULO ACAO")), "descricao": _texto_longo(x.get("DESCRICAO DA ACAO")),
            "plano": plano, **ler_incidente(plano), "causa_raiz": _texto_longo(x.get("CAUSA RAIZ")),
            "responsavel": limpar_nome(x.get("RESPONSAVEL")), "matricula": _txt(x.get("MATRICULA")),
            "data_prevista": prevista, "data_conclusao": _data(x.get("DATA EFETIVA DE CONCLUSAO")),
            "comentario": _texto_longo(x.get("COMENTARIO")), "status_planilha": _txt(x.get("STATUS")),
            "vp": _txt(x.get("VP")), "uo": _txt(x.get("UO")), "empresa": _txt(x.get("EMPRESA")), "local": _txt(x.get("LOCAL")),
        }
        acao = existentes.get(id_acao)
        if acao is None:
            acao = m.AcaoIncidente(id_acao=id_acao, importado_em=agora)
            db.add(acao)
            novas += 1
        elif any(getattr(acao, k) != v for k, v in dados.items()) or not acao.na_ultima_planilha:
            atualizadas += 1
        for k, v in dados.items():
            setattr(acao, k, v)
        acao.na_ultima_planilha = True
        acao.atualizado_planilha_em = agora

    if conhecidas and len(conhecidas & vistos) < FRACAO_MINIMA * len(conhecidas):
        raise ValueError(
            f"A planilha parece incompleta: traz só {len(conhecidas & vistos)} das {len(conhecidas)} ações já conhecidas. "
            "Confira se o export saiu sem filtro de responsável ou período. Nada foi alterado.")
    sairam = 0
    for k in conhecidas - vistos:
        existentes[k].na_ultima_planilha = False
        sairam += 1
    db.flush()

    total = db.query(m.AcaoIncidente).count()
    linhas_rel = [
        f"Ações na planilha: {len(vistos)}",
        f"Ações novas: {novas}",
        f"Ações atualizadas: {atualizadas}",
        f"Saíram do export (mantidas no sistema): {sairam}",
        f"Ações no sistema: {total}",
    ]
    if datas_estranhas:
        linhas_rel.append("Data prevista com erro de digitação na origem, corrigida: " + "; ".join(datas_estranhas[:10]))
    if incidentes_corrigidos:
        linhas_rel.append("Data do incidente com erro de digitação no título do plano, corrigida: " + "; ".join(sorted(incidentes_corrigidos)))
    return linhas_rel + avisos[:30]


def main():
    parser = argparse.ArgumentParser(description="Atualiza as ações de incidentes pelo export Detalhamento de Ações")
    parser.add_argument("--pasta", default="..", help="pasta onde está o 'Detalhamento de Ações*.xlsx'")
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
