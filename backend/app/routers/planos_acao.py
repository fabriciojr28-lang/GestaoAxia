"""Plano de Ação: lista para o painel, atualização de status pelo coordenador e vínculo projeto -> ativo."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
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


def serializar(p: m.PlanoAcao, hoje: date | None = None) -> dict:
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
        "ativo_id": p.ativo_id, "ativo": p.ativo.nome if p.ativo else None,
        "coordenador_id": coord.id if coord else None, "coordenador": coord.nome if coord else None,
    }


@router.get("")
def listar(u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    hoje = date.today()
    planos = db.scalars(_visiveis(u).order_by(m.PlanoAcao.data_prazo, m.PlanoAcao.id_pa)).all()
    return [serializar(p, hoje) for p in planos]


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
