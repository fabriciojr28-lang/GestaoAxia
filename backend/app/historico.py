"""Histórico de permanência: em qual ativo cada colaborador ficou e por qual período.

Vem das movimentações (aba MOVIMENTAÇÃO da planilha de Faturamento + lançamentos do sistema). Cada lançamento é
um período num ativo. Sem data fim: vai até o dia anterior ao próximo lançamento da pessoa ("fim deduzido") ou,
se for o último, está em andamento (conta até hoje).
"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import models as m

SITUACAO = {"TRANSFERIDO": "Transferido (temporário)", "MOBILIZADO": "Mobilizado", "MOBILIZADO_OBRA": "Mobilizado",
            "RETORNO_FOLGA": "Retorno de folga", "FOLGA": "Folga", "FERIAS": "Férias", "AFASTADO": "Afastado",
            "DESMOBILIZADO": "Desmobilizado", "PENDENTE": "Pendente"}
# dias trabalhados no ativo (a linha DESMOBILIZADO da planilha é o tempo na obra até a desmobilização)
NA_OBRA = {"TRANSFERIDO", "MOBILIZADO", "MOBILIZADO_OBRA", "RETORNO_FOLGA", "DESMOBILIZADO"}


def periodos(movs: list[m.Movimentacao], hoje: date | None = None) -> dict[int, list[dict]]:
    """Por colaborador, os períodos em ordem de data."""
    hoje = hoje or date.today()
    por_colab: dict[int, list[m.Movimentacao]] = defaultdict(list)
    for x in movs:
        por_colab[x.colaborador_id].append(x)
    saida: dict[int, list[dict]] = {}
    for cid, lista in por_colab.items():
        lista.sort(key=lambda x: (x.data_inicio, x.id))
        itens = []
        for i, x in enumerate(lista):
            prox = lista[i + 1] if i + 1 < len(lista) else None
            fim, deduzido, em_andamento = x.data_fim, False, False
            if fim is None and x.tipo != "DESMOBILIZADO":
                if prox and prox.data_inicio > x.data_inicio:
                    fim, deduzido = prox.data_inicio - timedelta(days=1), True
                else:
                    em_andamento = True
            if x.tipo == "DESMOBILIZADO":
                fim = fim or x.data_inicio
            ate = hoje if em_andamento else fim
            dias = max(0, ate.toordinal() - x.data_inicio.toordinal() + 1)
            a = x.ativo
            itens.append({
                "id": x.id, "tipo": x.tipo, "situacao": SITUACAO.get(x.tipo, x.tipo),
                "ativo_id": x.ativo_id, "ativo": a.nome if a else "", "uf": a.uf if a else "",
                "municipio": a.municipio if a else "",
                "tipo_engenharia": a.tipo_engenharia if a else "",
                "origem": x.ativo_origem.nome if x.ativo_origem else "",
                "inicio": x.data_inicio, "fim": fim, "fim_deduzido": deduzido, "em_andamento": em_andamento,
                "dias": dias,
                "coordenador": x.coordenador.nome if x.coordenador else "",
                "observacoes": x.observacoes,
            })
        saida[cid] = itens
    return saida


def no_intervalo(p: dict, de: date | None, ate: date | None) -> bool:
    fim = p["fim"] or date.max
    return (de is None or fim >= de) and (ate is None or p["inicio"] <= ate)


def _dias(p: dict, hoje: date) -> set[int]:
    fim = p["fim"] or hoje
    return set(range(p["inicio"].toordinal(), fim.toordinal() + 1))


def janela(de: date | None, ate: date | None) -> set[int] | None:
    """Dias do filtro de período (None = sem filtro)."""
    if de is None and ate is None:
        return None
    ini = (de or date(2000, 1, 1)).toordinal()
    fim = (ate or date.today()).toordinal()
    return set(range(ini, fim + 1))


def dias_por_ativo(itens: list[dict], hoje: date | None = None, recorte: set[int] | None = None) -> list[dict]:
    """Total de dias em cada ativo, contando cada dia uma vez: folga/férias/afastamento que cai dentro de um
    período na obra (a planilha às vezes sobrepõe) sai dos dias na obra e entra em "fora"."""
    hoje = hoje or date.today()
    fora_total: set[int] = set()
    for p in itens:
        if p["tipo"] not in NA_OBRA:
            fora_total |= _dias(p, hoje)
    total: dict[str, dict] = {}
    for p in itens:
        if not p["ativo"]:
            continue
        t = total.setdefault(p["ativo"], {"ativo": p["ativo"], "_obra": set(), "_fora": set(),
                                          "primeiro": p["inicio"], "ultimo": p["fim"]})
        dias = _dias(p, hoje)
        if recorte is not None:
            dias &= recorte
        if p["tipo"] in NA_OBRA:
            t["_obra"] |= dias - fora_total
        else:
            t["_fora"] |= dias
        t["primeiro"] = min(t["primeiro"], p["inicio"])
        t["ultimo"] = None if (t["ultimo"] is None or p["fim"] is None) else max(t["ultimo"], p["fim"])
    saida = []
    for t in total.values():
        obra, fora = t.pop("_obra"), t.pop("_fora")
        saida.append({**t, "dias_obra": len(obra), "dias_fora": len(fora)})
    return sorted(saida, key=lambda t: -t["dias_obra"])


# ---------------------------------------------------------------- medição do mês (fechamento)

FORA = {"FOLGA": "folga", "FERIAS": "ferias", "AFASTADO": "afastado"}


def _br(d: date) -> str:
    return f"{d:%d/%m}"


def medicao_mes(movs: list[m.Movimentacao], colaboradores: list[m.Colaborador], ini: date, fim: date,
                hoje: date | None = None) -> dict[int, dict]:
    """Por colaborador, o que aconteceu no mês [ini, fim]: cada período (ativo, situação, de, até, dias), dias na
    obra / folga / férias / afastado (cada dia contado uma vez), dias por ativo, trocas de ativo e um texto
    corrido da trajetória. `movs` deve ter todo o histórico das pessoas (o período pode ter começado antes)."""
    hoje = hoje or date.today()
    todos = periodos(movs, hoje)
    recorte = set(range(ini.toordinal(), fim.toordinal() + 1))
    saida = {}
    for c in colaboradores:
        no_mes = []
        for p in todos.get(c.id, []):
            if not no_intervalo(p, ini, fim):
                continue
            de, ate = max(p["inicio"], ini), min(p["fim"] or hoje, fim)
            if ate < de:
                continue
            no_mes.append({**p, "de": de, "ate": ate, "dias_no_mes": ate.toordinal() - de.toordinal() + 1})
        dias = {k: set() for k in ("obra", "folga", "ferias", "afastado")}
        for p in no_mes:
            d = _dias(p, hoje) & recorte
            if p["tipo"] in FORA:
                dias[FORA[p["tipo"]]] |= d
            elif p["tipo"] in NA_OBRA:
                dias["obra"] |= d
        dias["obra"] -= dias["folga"] | dias["ferias"] | dias["afastado"]
        trocas, anterior = [], None
        for p in no_mes:
            if p["ativo"] and p["tipo"] in NA_OBRA:
                if anterior and p["ativo"] != anterior and p["de"] >= ini and p["inicio"] >= ini:
                    trocas.append({"de": anterior, "para": p["ativo"], "data": p["inicio"]})
                anterior = p["ativo"]
        partes = []
        for p in no_mes:
            lugar = f"{p['ativo']}: " if p["ativo"] and p["tipo"] in NA_OBRA else ""
            partes.append(f"{lugar}{p['situacao']} {_br(p['de'])}–{_br(p['ate'])} ({p['dias_no_mes']}d)")
        saida[c.id] = {
            "periodos": no_mes,
            "dias_obra": len(dias["obra"]), "dias_folga": len(dias["folga"]),
            "dias_ferias": len(dias["ferias"]), "dias_afastado": len(dias["afastado"]),
            "dias_por_ativo": [t for t in dias_por_ativo(no_mes, hoje, recorte) if t["dias_obra"] or t["dias_fora"]],
            "trocas_ativo": trocas,
            "trajetoria": " → ".join(partes) if partes else (
                "Sem movimentação registrada no mês"
                + (f" (no cadastro: {c.ativo_atual.nome})" if c.ativo_atual else "")),
        }
    return saida


def medicao_colaboradores(db: Session, colaboradores: list[m.Colaborador], ini: date, fim: date) -> dict[int, dict]:
    """medicao_mes buscando o histórico inteiro dessas pessoas."""
    ids = [c.id for c in colaboradores]
    if not ids:
        return {}
    movs = db.scalars(select(m.Movimentacao).where(m.Movimentacao.colaborador_id.in_(ids)).options(
        selectinload(m.Movimentacao.ativo), selectinload(m.Movimentacao.ativo_origem),
        selectinload(m.Movimentacao.coordenador))).all()
    return medicao_mes(list(movs), colaboradores, ini, fim)
