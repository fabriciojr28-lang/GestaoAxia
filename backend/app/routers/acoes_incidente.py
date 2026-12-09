"""Ações de tratamento de incidentes: lista para o painel (só equipe interna)."""
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..security import equipe_interna
from ..texto import chave_busca

router = APIRouter(prefix="/api/acoes-incidente", tags=["ações de incidentes"])


def situacao(a: m.AcaoIncidente, hoje: date) -> str:
    """Concluída: no prazo ou fora, pelas datas (ou pelo status da planilha, sem data).
    Aberta: em atraso se a data prevista já passou, senão em andamento — recalculado todo dia."""
    concluida = a.data_conclusao is not None or chave_busca(a.status_planilha).startswith("CONCLUIDO")
    if concluida:
        if a.data_conclusao and a.data_prevista:
            return "CONCLUIDO_PRAZO" if a.data_conclusao <= a.data_prevista else "CONCLUIDO_FORA"
        return "CONCLUIDO_FORA" if "FORA" in chave_busca(a.status_planilha) else "CONCLUIDO_PRAZO"
    if a.data_prevista and a.data_prevista < hoje:
        return "EM_ATRASO"
    return "EM_ANDAMENTO"


def serializar(a: m.AcaoIncidente, hoje: date) -> dict:
    st = situacao(a, hoje)
    atraso = 0
    if st == "EM_ATRASO":
        atraso = (hoje - a.data_prevista).days
    elif st == "CONCLUIDO_FORA" and a.data_conclusao and a.data_prevista:
        atraso = (a.data_conclusao - a.data_prevista).days
    return {
        "id": a.id, "id_acao": a.id_acao, "id_plano": a.id_plano, "titulo": a.titulo, "descricao": a.descricao,
        "incidente": a.incidente, "tipo_incidente": a.tipo_incidente, "potencial_alto": a.potencial_alto,
        "data_incidente": a.data_incidente, "causa_raiz": a.causa_raiz, "responsavel": a.responsavel or "Sem responsável",
        "matricula": a.matricula, "data_prevista": a.data_prevista, "data_conclusao": a.data_conclusao,
        "comentario": a.comentario, "status_planilha": a.status_planilha, "situacao": st,
        "situacao_rotulo": m.STATUS_ACAO_INCIDENTE[st], "dias_atraso": atraso, "uo": a.uo, "local": a.local,
        "na_ultima_planilha": a.na_ultima_planilha,
    }


@router.get("")
def listar(_=Depends(equipe_interna), db: Session = Depends(get_db)):
    hoje = date.today()
    acoes = db.scalars(select(m.AcaoIncidente).order_by(m.AcaoIncidente.id_acao.desc()))
    return [serializar(a, hoje) for a in acoes]
