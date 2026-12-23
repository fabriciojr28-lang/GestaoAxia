"""Plano de Ação: lista para o painel, atualização de status pelo coordenador e vínculo projeto -> ativo."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from .. import pendencias as pend
from .. import solicitacoes_plano as sp
from ..escopo import Escopo
from ..db import get_db
from ..importar_planos import LigaAtivo
from ..pendencias import utc
from ..security import pode_atualizar_cadastro, pode_editar, usuario_atual
from ..texto import chave_busca, limpar_nome

router = APIRouter(prefix="/api/planos-acao", tags=["plano de ação"])


def _visiveis(u: m.Usuario):
    consulta = select(m.PlanoAcao).options(
        selectinload(m.PlanoAcao.ativo).selectinload(m.Ativo.coordenador), selectinload(m.PlanoAcao.editado_por))
    if u.eh_coordenador:
        consulta = consulta.where(m.PlanoAcao.ativo_id.in_(
            select(m.Ativo.id).where(m.Ativo.coordenador_id == u.coordenador_id)))
    return consulta


def _situacao_prazo(p: m.PlanoAcao, hoje: date) -> tuple[str, int]:
    """('No prazo' | 'Fora do prazo' | 'Concluído', dias de atraso)."""
    if p.status == "CONCLUIDO":
        return "Concluído", 0
    if p.data_prazo and p.data_prazo < hoje:
        return "Fora do prazo", (hoje - p.data_prazo).days
    return "No prazo", 0


def serializar(p: m.PlanoAcao, hoje: date | None = None, pendente: m.SolicitacaoPlano | None = None) -> dict:
    hoje = hoje or date.today()
    prazo, atraso = _situacao_prazo(p, hoje)
    coord = p.ativo.coordenador if p.ativo else None
    return {
        "id": p.id, "id_pa": p.id_pa,
        "data_registro": p.data_registro.isoformat() if p.data_registro else None,
        "regional": p.regional, "projeto": p.projeto, "origem": p.origem, "verificador": p.verificador,
        "executor": p.executor, "responsaveis_copia": p.responsaveis_copia, "area_avaliada": p.area_avaliada,
        "contratada": p.contratada, "requisito": p.requisito, "descricao": p.descricao, "plano": p.plano,
        "tema": p.tema, "ver_e_agir": p.ver_e_agir,
        "criticidade": m.CRITICIDADES_PLANO.get(p.criticidade, ""),
        "data_prazo": p.data_prazo.isoformat() if p.data_prazo else None,
        "status": p.status, "status_rotulo": m.STATUS_PLANO.get(p.status, p.status),
        "status_planilha": m.STATUS_PLANO.get(p.status_planilha, p.status_planilha),
        "prazo": prazo, "dias_atraso": atraso,
        "andamento": p.andamento,
        "editado_por": p.editado_por.nome if p.editado_por else None,
        "editado_em": utc(p.status_editado_em).isoformat() if p.status_editado_em else None,
        "na_ultima_planilha": p.na_ultima_planilha,
        "data_conclusao": p.data_conclusao.isoformat() if p.data_conclusao else None,
        "solicitacao_pendente": {"id": pendente.id, "status_proposto_rotulo": m.STATUS_PLANO.get(pendente.status_proposto, ""),
                                 "solicitante": pendente.solicitante_nome} if pendente else None,
        "ativo_id": p.ativo_id, "ativo": p.ativo.nome if p.ativo else None,
        "coordenador_id": coord.id if coord else None, "coordenador": coord.nome if coord else None,
    }


@router.get("")
def listar(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    hoje = date.today()
    planos = db.scalars(_visiveis(u).order_by(m.PlanoAcao.data_prazo, m.PlanoAcao.id_pa)).all()
    pendentes = {x.plano_id: x for x in db.scalars(select(m.SolicitacaoPlano).where(m.SolicitacaoPlano.situacao == "PENDENTE"))}
    return [serializar(p, hoje, pendentes.get(p.id)) for p in planos]


# ---------------------------------------------------------------- atualizações enviadas pelos técnicos

@router.get("/solicitacoes")
def listar_solicitacoes(situacao: str = "PENDENTE", u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Atualizações de status enviadas pelos técnicos. Coordenador: só as das obras dele."""
    consulta = select(m.SolicitacaoPlano).options(
        selectinload(m.SolicitacaoPlano.plano).selectinload(m.PlanoAcao.ativo).selectinload(m.Ativo.coordenador),
        selectinload(m.SolicitacaoPlano.decidida_por)).order_by(m.SolicitacaoPlano.criada_em.desc())
    if situacao:
        consulta = consulta.where(m.SolicitacaoPlano.situacao == situacao)
    else:
        consulta = consulta.where(m.SolicitacaoPlano.situacao != "CANCELADA").limit(300)
    escopo = Escopo(db, u)
    lista = [x for x in db.scalars(consulta) if escopo.ok(ativo_id=x.plano.ativo_id if x.plano else x.ativo_id)]
    return [sp.serializar(x, u, db) for x in lista]


class DecisaoIn(BaseModel):
    aprovado: bool
    comentario: str = Field("", max_length=2000)


@router.post("/solicitacoes/{solicitacao_id}/decidir")
def decidir_solicitacao(solicitacao_id: int, dados: DecisaoIn, u: m.Usuario = Depends(pode_atualizar_cadastro),
                        db: Session = Depends(get_db)):
    """Aprovado: o plano recebe o status (e a data de conclusão) e passa a contar nos dashboards gerais."""
    s = db.get(m.SolicitacaoPlano, solicitacao_id)
    if not s or not sp.pode_ver(db, u, s):
        raise HTTPException(404, "Solicitação não encontrada.")
    if not sp.pode_decidir(db, u, s):
        raise HTTPException(403, "Só o coordenador do ativo (ou a equipe interna) aprova esta atualização.")
    if s.situacao != "PENDENTE":
        raise HTTPException(409, "Esta atualização já foi decidida ou cancelada.")
    if not dados.aprovado and len(dados.comentario.strip()) < 3:
        raise HTTPException(422, "Explique o motivo da recusa para o técnico corrigir.")
    s.comentario = dados.comentario.strip()
    if dados.aprovado:
        sp.aplicar(s, u)
    else:
        s.situacao = "RECUSADA"
        s.decidida_por_id, s.decidida_em = u.id, datetime.now(timezone.utc)
    db.commit()
    pend.atualizar_agora(db)
    db.refresh(s)
    return sp.serializar(s, u, db)


class StatusIn(BaseModel):
    status: str
    andamento: str = Field("", max_length=4000)

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        if v not in m.STATUS_PLANO:
            raise ValueError(f"status inválido '{v}'")
        return v


@router.put("/{plano_id}")
def atualizar_status(plano_id: int, dados: StatusIn, u: m.Usuario = Depends(pode_atualizar_cadastro),
                     db: Session = Depends(get_db)):
    """Coordenador (só dos seus ativos) e equipe interna atualizam status e andamento em tempo real.
    A partir daqui, planilha atrasada não desfaz o status (ver importar_planos)."""
    p = db.scalar(_visiveis(u).where(m.PlanoAcao.id == plano_id))
    if p is None:
        raise HTTPException(404, "Plano de ação não encontrado.")
    p.andamento = dados.andamento.strip()
    if dados.status != p.status or p.status_editado_por_id is None:
        p.status = dados.status
        p.status_editado_por_id = u.id
        p.status_editado_em = datetime.now(timezone.utc)
    db.commit()
    db.refresh(p)
    return serializar(p)


@router.get("/projetos-sem-ativo")
def projetos_sem_ativo(_=Depends(pode_editar), db: Session = Depends(get_db)):
    contagem: dict[str, int] = {}
    for nome in db.scalars(select(m.PlanoAcao.projeto).where(m.PlanoAcao.ativo_id.is_(None))):
        if nome:
            contagem[nome] = contagem.get(nome, 0) + 1
    return [{"projeto": k, "planos": v} for k, v in sorted(contagem.items())]


class VinculoIn(BaseModel):
    projeto: str = Field(min_length=1, max_length=200)
    ativo_id: int


@router.post("/vincular-projeto")
def vincular_projeto(dados: VinculoIn, _=Depends(pode_editar), db: Session = Depends(get_db)):
    """Liga um nome de Projeto do export a um ativo; vale para os planos atuais e para as próximas planilhas."""
    ativo = db.get(m.Ativo, dados.ativo_id)
    if ativo is None:
        raise HTTPException(422, "Ativo não encontrado.")
    chave = chave_busca(dados.projeto)
    v = db.scalar(select(m.VinculoProjeto).where(m.VinculoProjeto.chave == chave))
    if v is None:
        v = m.VinculoProjeto(chave=chave, projeto=limpar_nome(dados.projeto))
        db.add(v)
    v.ativo_id = ativo.id
    db.flush()
    liga = LigaAtivo(db)
    n = 0
    for p in db.scalars(select(m.PlanoAcao)):
        if chave_busca(p.projeto) == chave:
            p.ativo_id = liga(p.projeto).id
            n += 1
    db.commit()
    return {"planos": n, "ativo": ativo.nome}
