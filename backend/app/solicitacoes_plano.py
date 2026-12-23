"""Atualização de plano de ação pelo técnico da obra, com aprovação do coordenador.

O técnico propõe o novo status (e, para concluir, a data de conclusão e o print da tela do Obrasoft). Nada muda
no plano enquanto o coordenador do ativo não aprova: os dashboards gerais só mostram o que foi aprovado.
Aprovado, o plano passa a ter o status como "atualizado no sistema" (a planilha do dia seguinte não desfaz).
"""
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .config import get_config
from .escopo import Escopo
from .pendencias import utc

TAMANHO_MAXIMO_PRINT = 10 * 1024 * 1024
EXTENSOES_PRINT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
STATUS_DO_TECNICO = ("EXECUCAO", "VERIFICACAO", "CONCLUIDO")


def pasta_prints() -> Path:
    """Ao lado do banco (volume /dados na stack): /dados/prints_plano_acao."""
    pasta = Path(get_config().database_path).resolve().parent / "prints_plano_acao"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def pendente_do_plano(db: Session, plano_id: int) -> m.SolicitacaoPlano | None:
    return db.scalar(select(m.SolicitacaoPlano).where(m.SolicitacaoPlano.plano_id == plano_id,
                                                      m.SolicitacaoPlano.situacao == "PENDENTE"))


def ultimas_por_plano(db: Session, plano_ids) -> dict[int, m.SolicitacaoPlano]:
    """A solicitação mais recente de cada plano (pendente ou já decidida)."""
    ids = list(plano_ids)
    if not ids:
        return {}
    ultimas: dict[int, m.SolicitacaoPlano] = {}
    for s in db.scalars(select(m.SolicitacaoPlano).where(m.SolicitacaoPlano.plano_id.in_(ids))
                        .order_by(m.SolicitacaoPlano.criada_em, m.SolicitacaoPlano.id)):
        ultimas[s.plano_id] = s
    return ultimas


def pode_ver(db: Session, u: m.Usuario, s: m.SolicitacaoPlano) -> bool:
    ativo_id = s.plano.ativo_id if s.plano else s.ativo_id
    if u.eh_tecnico:
        c = u.colaborador
        return s.solicitante_id == u.id or bool(c and c.situacao != "DESMOBILIZADO" and c.ativo_atual_id == ativo_id)
    return Escopo(db, u).ok(ativo_id=ativo_id)


def pode_decidir(db: Session, u: m.Usuario, s: m.SolicitacaoPlano) -> bool:
    """O coordenador do ativo (ou o administrador do lote dele) e a equipe interna (admin/editor)."""
    if u.perfil in ("admin", "editor"):
        return True
    return u.eh_coordenador and pode_ver(db, u, s)


def serializar(s: m.SolicitacaoPlano, u: m.Usuario | None = None, db: Session | None = None) -> dict:
    p = s.plano
    coord = p.ativo.coordenador if p and p.ativo else None
    return {
        "id": s.id, "plano_id": s.plano_id, "id_pa": p.id_pa if p else None,
        "ativo": p.ativo.nome if p and p.ativo else "", "coordenador": coord.nome if coord else "",
        "tema": p.tema if p else "", "descricao": p.descricao if p else "", "plano": p.plano if p else "",
        "criticidade": m.CRITICIDADES_PLANO.get(p.criticidade, "") if p else "",
        "data_prazo": p.data_prazo if p else None,
        "status_atual": p.status if p else "", "status_atual_rotulo": m.STATUS_PLANO.get(p.status, "") if p else "",
        "status_proposto": s.status_proposto, "status_proposto_rotulo": m.STATUS_PLANO.get(s.status_proposto, s.status_proposto),
        "data_conclusao": s.data_conclusao, "andamento": s.andamento,
        "tem_print": bool(s.print_salvo), "print_nome": s.print_nome,
        "solicitante": s.solicitante_nome, "criada_em": utc(s.criada_em),
        "situacao": s.situacao, "situacao_rotulo": m.SITUACOES_SOLICITACAO_PLANO.get(s.situacao, s.situacao),
        "decidida_por": s.decidida_por.nome if s.decidida_por else "", "decidida_em": utc(s.decidida_em),
        "comentario": s.comentario,
        "pode_decidir": bool(u and db and s.situacao == "PENDENTE" and pode_decidir(db, u, s)),
    }


def aplicar(s: m.SolicitacaoPlano, u: m.Usuario):
    """Aprovação: o plano recebe o status, o andamento e a data de conclusão propostos."""
    p = s.plano
    agora = datetime.now(timezone.utc)
    if s.andamento:
        p.andamento = s.andamento
    p.status = s.status_proposto
    p.status_editado_por_id = u.id
    p.status_editado_em = agora
    p.data_conclusao = s.data_conclusao if s.status_proposto == "CONCLUIDO" else None
    s.situacao = "APROVADA"
    s.decidida_por_id, s.decidida_em = u.id, agora


def apagar_print(s: m.SolicitacaoPlano):
    if s.print_salvo:
        (pasta_prints() / s.print_salvo).unlink(missing_ok=True)
