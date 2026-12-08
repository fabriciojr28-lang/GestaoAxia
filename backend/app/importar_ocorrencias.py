"""Importa o export "13.Ocorrências - Base de Dados" (aba Export) para o painel de ocorrências.

Uso (dentro de backend/):
    python -m app.importar_ocorrencias --pasta ..            # simula e mostra o relatório
    python -m app.importar_ocorrencias --pasta .. --gravar   # substitui a base de ocorrências

Também pode ser feito pela tela (Ocorrências › Importar planilha). O export é sempre completo e
não tem identificador por ocorrência (a coluna "ID" traz as iniciais do envolvido), por isso cada
importação SUBSTITUI todas as ocorrências. Instalações e fornecedores são padronizados
(ex.: 'PA IV' e 'UHE PA IV' -> 'UHE PAULO AFONSO IV') e, quando possível, ligados ao ativo.
"""
import argparse
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import models as m
from .db import SessionLocal, criar_tabelas
from .texto import chave_busca, limpar_nome

PREFIXO = "OCORRENCIAS"  # '13.Ocorrências-Base de Dados-04-12-2026.xlsx'

# chave da instalação no export -> nome padronizado (o mesmo nome de um ativo, quando existe)
INSTALACOES = {
    "PA IV": "UHE PAULO AFONSO IV",
    "UHE PA IV": "UHE PAULO AFONSO IV",
    "UHE PAULO AFONSO I": "UHE PAULO AFONSO I, II, III",
    "UHE PAULO ALFONSO": "UHE PAULO AFONSO",
    "EOL CASA NOVA B": "EOL CASA NOVA",
    "EOLICA CASA NOVA": "EOL CASA NOVA",
    "EOLICA CASA NOVA B": "EOL CASA NOVA",
    "SPE NOVA ERA CEARA LOTE 03": "LOTE 03 – NOVA ERA CEARÁ",
    "LOTE 03 NOVA ERA CEARA": "LOTE 03 – NOVA ERA CEARÁ",
    "LOTE 01 NOVA ERA TERESINA": "LOTE 01 – NOVA ERA TERESINA",
    "UH UAS APOLOLONIO SALES": "UHE APOLONIO SALES",
    "UHE DE XINGO": "UHE XINGÓ",
    "SEDE RECIFE": "SEDE",
}

# instalações que não são um ativo do sistema -> coordenador responsável (pela chave do nome)
COORDENADOR_POR_INSTALACAO = {
    "LOTE 03 – NOVA ERA CEARÁ": "AMERICO DOS SANTOS",
}

FORNECEDORES = {
    "VOITH HYDRO SERVICES": "VOITH HYDRO",
    "HWM": "HWM ENGENHARIA",
    "ENPECEL": "ENPECEL ENGENHARIA",
    "IOSI PROJETOS LTDA": "IOSI",
    "JPW": "JPW ENGENHARIA",
    "CCEE": "CCEE - ELASTRI E ENGEFORM",
    "I V GUINDASTES": "I.V. GUINDASTES",
}

VAZIOS = {"", "NA", "N A", "NONE", "NAO INFORMADO"}
GRAUS = {"BAIXO": "Baixo", "MEDIO": "Médio", "ALTO": "Alto", "CRITICO": "Crítico"}

COLUNAS = {  # campo -> chave do cabeçalho no export
    "empresa": "EMPRESA", "tipo_empregado": "TIPO", "profissional_axia": "PROFISSIONAL AXIA IDENTIFICOU O QUASE ACIDENTE",
    "contrato": "N DO CONTRATO", "fornecedor": "FORNECEDOR", "classificacao": "CLASSIFICACAO",
    "diretoria": "DIRETORIA", "gerencia": "GERENCIA", "gerencia_executiva": "GERENCIA EXECUTIVA",
    "divisao": "DIVISAO", "uf": "UF", "instalacao_original": "INSTALACAO", "data": "DATA OCORRENCIA",
    "segmento": "SEGMENTO", "gravidade": "GRAVIDADE", "potencial": "POTENCIAL", "grau_risco": "GRAU DE RISCO",
    "descricao": "DESCRICAO", "compromisso_vida": "COMP PELA VIDA", "dias_perdidos": "DIAS PERDIDOS",
    "dias_debitados": "DIAS DEBITADOS", "reabilitado": "REABILITADO", "agente_causador": "AGENTE CAUSADOR",
    "envolvido": "ID",
}


def _txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    texto = " ".join(str(v).split())
    return "" if chave_busca(texto) in VAZIOS or texto == "-" else texto


def _int(v) -> int | None:
    try:
        return int(float(str(v).replace(",", "."))) if _txt(v) else None
    except ValueError:
        return None


def _data(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(_txt(v), fmt).date()
        except ValueError:
            pass
    return None


def achar_planilha(pasta: Path) -> Path:
    candidatos = sorted((p for p in pasta.glob("*.xlsx") if PREFIXO in chave_busca(p.stem)),
                        key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidatos:
        raise SystemExit(f"Planilha de ocorrências (*Ocorrências*.xlsx) não encontrada em {pasta.resolve()}")
    return candidatos[0]


def ler(arquivo, ativos: dict[str, m.Ativo], coordenadores: dict[str, m.Coordenador] | None = None
        ) -> tuple[list[dict], list[str]]:
    """Lê o export (caminho ou arquivo aberto) e devolve as ocorrências padronizadas + avisos."""
    wb = load_workbook(arquivo, data_only=True, read_only=True)
    ws = next((w for w in wb.worksheets if chave_busca(w.title) == "EXPORT"), wb.worksheets[0])
    linhas = ws.iter_rows(values_only=True)
    cab = [chave_busca(c) for c in next(linhas, [])]
    faltando = [col for col in ("DATA OCORRENCIA", "CLASSIFICACAO", "INSTALACAO") if col not in cab]
    if faltando:
        wb.close()
        raise ValueError("Esta planilha não parece o export de ocorrências: faltam as colunas "
                         + ", ".join(faltando) + ".")
    pos = {campo: cab.index(col) for campo, col in COLUNAS.items() if col in cab}
    registros, avisos = [], []
    sem_data = 0
    for numero, valores in enumerate(linhas, start=2):
        bruto = {campo: (valores[i] if i < len(valores) else None) for campo, i in pos.items()}
        data = _data(bruto.get("data"))
        if not data:
            if any(_txt(v) for v in valores) and "FILTROS APLICADOS" not in chave_busca(valores[0]):
                sem_data += 1
            continue  # linhas vazias e a nota "Filtros aplicados" no fim do export
        r = {campo: _txt(bruto.get(campo)) for campo in pos if campo not in ("data", "potencial", "dias_perdidos", "dias_debitados")}
        r.update(data=data, potencial=_int(bruto.get("potencial")), dias_perdidos=_int(bruto.get("dias_perdidos")),
                 dias_debitados=_int(bruto.get("dias_debitados")), linha_planilha=numero)
        r["uf"] = r.get("uf", "").upper()[:2]

        chave_inst = chave_busca(r.get("instalacao_original"))
        padrao = INSTALACOES.get(chave_inst)
        ativo = ativos.get(chave_busca(padrao)) if padrao else ativos.get(chave_inst)
        r["ativo_id"] = ativo.id if ativo else None
        r["instalacao"] = ativo.nome if ativo else (padrao or limpar_nome(r.get("instalacao_original")))
        coord = None
        if not ativo and r["instalacao"] in COORDENADOR_POR_INSTALACAO:
            coord = (coordenadores or {}).get(chave_busca(COORDENADOR_POR_INSTALACAO[r["instalacao"]]))
            if coord is None:
                avisos.append(f"Coordenador '{COORDENADOR_POR_INSTALACAO[r['instalacao']]}' de {r['instalacao']} "
                              "não está cadastrado.")
        r["coordenador_id"] = coord.id if coord else None

        chave_forn = chave_busca(r.get("fornecedor"))
        r["fornecedor"] = FORNECEDORES.get(chave_forn) or limpar_nome(r.get("fornecedor"))

        grau = GRAUS.get(chave_busca(r.get("grau_risco")))
        if r.get("grau_risco") and not grau:
            avisos.append(f"Linha {numero}: grau de risco '{r['grau_risco']}' fora do padrão.")
        r["grau_risco"] = grau or r.get("grau_risco", "")
        if r.get("gravidade") and chave_busca(r["gravidade"]) not in GRAUS:
            avisos.append(f"Linha {numero}: gravidade '{r['gravidade']}' fora do padrão (esperado Baixo/Médio/Alto).")
        if r.get("compromisso_vida", "").isdigit():
            avisos.append(f"Linha {numero}: Compromisso pela Vida '{r['compromisso_vida']}' parece um código, não um nome.")
        if not r.get("classificacao"):
            avisos.append(f"Linha {numero}: sem classificação.")
        registros.append(r)
    wb.close()
    if sem_data:
        avisos.append(f"{sem_data} linha(s) com dados mas sem data da ocorrência — ignoradas.")
    return registros, avisos


def importar(db: Session, arquivo, nome_arquivo: str) -> list[str]:
    """Substitui todas as ocorrências pelas do export (sem commit) e devolve o relatório."""
    criar_tabelas()
    ativos = {a.chave: a for a in db.scalars(select(m.Ativo))}
    coordenadores = {c.chave: c for c in db.scalars(select(m.Coordenador))}
    registros, avisos = ler(arquivo, ativos, coordenadores)
    avisos = list(dict.fromkeys(avisos))
    if not registros:
        raise ValueError("Nenhuma ocorrência encontrada na planilha.")
    anteriores = db.query(m.Ocorrencia).count()
    db.execute(delete(m.Ocorrencia))
    agora = m.agora()
    for r in registros:
        db.add(m.Ocorrencia(**r, arquivo=nome_arquivo[:200], importado_em=agora))
    db.flush()
    sem_ativo = Counter(r["instalacao"] for r in registros if not r["ativo_id"] and not r["coordenador_id"])
    datas = [r["data"] for r in registros]
    return ([f"Ocorrências importadas: {len(registros)} (antes: {anteriores})",
             f"Período: {min(datas):%d/%m/%Y} a {max(datas):%d/%m/%Y}",
             f"Ligadas a um ativo do sistema: {sum(1 for r in registros if r['ativo_id'])}",
             f"Ligadas a um coordenador pela instalação (sem ativo): {sum(1 for r in registros if r['coordenador_id'])}",
             "", "Instalações sem ativo nem coordenador (só a equipe interna vê):"]
            + [f"{nome} ({q})" for nome, q in sem_ativo.most_common()]
            + ["", "Pontos para conferir:"] + (avisos or ["nenhum"]))


def main():
    parser = argparse.ArgumentParser(description="Importa o export de ocorrências (13.Ocorrências)")
    parser.add_argument("--pasta", default="..", help="pasta onde está o *Ocorrências*.xlsx (vale o mais recente)")
    parser.add_argument("--gravar", action="store_true", help="grava no banco (sem isto, só simula)")
    args = parser.parse_args()
    arquivo = achar_planilha(Path(args.pasta))
    sys.stdout.reconfigure(encoding="utf-8")
    with SessionLocal() as db:
        linhas = importar(db, arquivo, arquivo.name)
        if args.gravar:
            db.commit()
        else:
            db.rollback()
    print(f"Planilha: {arquivo.name}")
    print("\n".join(linhas))
    print("\nGRAVADO no banco." if args.gravar else "\nSIMULAÇÃO — nada foi gravado. Rode com --gravar para aplicar.")


if __name__ == "__main__":
    main()
