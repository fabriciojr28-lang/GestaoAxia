"""Histórico de permanência: em qual ativo cada colaborador ficou e por qual período.

Vem das movimentações (aba MOVIMENTAÇÃO da planilha de Faturamento + lançamentos do sistema). Cada lançamento é
um período num ativo. Sem data fim: vai até o dia anterior ao próximo lançamento da pessoa ("fim deduzido") ou,
se for o último, está em andamento (conta até hoje).
"""
from collections import defaultdict
from datetime import date, timedelta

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
