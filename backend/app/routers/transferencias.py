"""Transferência de colaborador entre equipes: o coordenador de origem solicita, o de destino aprova.

A pessoa só muda de equipe (e a movimentação só é lançada) depois da aprovação. Enquanto isso o
pedido aparece como pendência do coordenador de destino, que recebe o aviso por e-mail.
Admin e editor podem aprovar ou recusar qualquer pedido.
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from .. import pendencias
from ..db import get_db
from ..schemas import RespostaTransferenciaIn, SolicitacaoTransferenciaIn, SolicitacaoTransferenciaOut
from ..security import pode_lancar_movimentacao, usuario_atual
from ..servicos import aplicar_movimentacao_no_colaborador, exigir_mes_aberto, na_equipe, recalcular_origens

router = APIRouter(prefix="/api/transferencias", tags=["transferências"])

T = m.SolicitacaoTransferencia


def _ciclo():
    try:
        pendencias.executar_ciclo()
    except Exception:
        pendencias.log.exception("Falha ao atualizar pendências de transferência")


def _buscar(db: Session, tid: int, u: m.Usuario) -> m.SolicitacaoTransferencia:
    t = db.get(T, tid)
    if not t or (u.eh_coordenador and u.coordenador_id not in (t.coordenador_origem_id, t.coordenador_destino_id)):
        raise HTTPException(404, "Solicitação não encontrada.")
    return t


def _pode_responder(u: m.Usuario, t: m.SolicitacaoTransferencia):
    if u.perfil in ("admin", "editor"):
        return
    if u.eh_coordenador and u.coordenador_id == t.coordenador_destino_id:
        return
    raise HTTPException(403, "Só o coordenador de destino (ou um administrador) pode responder a esta solicitação.")


def _pendente(t: m.SolicitacaoTransferencia):
    if t.status != "PENDENTE":
        raise HTTPException(400, f"Esta solicitação já foi {m.STATUS_TRANSFERENCIA[t.status].lower()}.")


@router.get("", response_model=list[SolicitacaoTransferenciaOut])
def listar(status: str = "PENDENTE", u=Depends(usuario_atual), db: Session = Depends(get_db)):
    consulta = (select(T).options(*(selectinload(r) for r in (
        T.colaborador, T.ativo, T.coordenador_origem, T.coordenador_destino, T.solicitado_por, T.respondido_por)))
        .order_by(T.criado_em.desc(), T.id.desc()).limit(300))
    if status and status != "TODAS":
        consulta = consulta.where(T.status == status)
    if u.eh_coordenador:
        consulta = consulta.where(or_(T.coordenador_origem_id == u.coordenador_id,
                                      T.coordenador_destino_id == u.coordenador_id))
    return db.scalars(consulta).all()


@router.post("", response_model=SolicitacaoTransferenciaOut, status_code=201)
def solicitar(dados: SolicitacaoTransferenciaIn, tarefas: BackgroundTasks, u=Depends(pode_lancar_movimentacao),
              db: Session = Depends(get_db)):
    colab = db.get(m.Colaborador, dados.colaborador_id)
    if not colab:
        raise HTTPException(422, "Colaborador não encontrado.")
    if u.eh_coordenador and not na_equipe(colab, u.coordenador_id):
        raise HTTPException(403, f"{colab.nome} não faz parte da sua equipe.")
    ativo = db.get(m.Ativo, dados.ativo_id)
    if not ativo:
        raise HTTPException(422, "Ativo não encontrado.")
    if not ativo.coordenador_id or ativo.coordenador_id == colab.coordenador_id:
        raise HTTPException(422, f"{ativo.nome} não é de outra equipe: lance a movimentação diretamente.")
    if db.scalar(select(T.id).where(T.colaborador_id == colab.id, T.status == "PENDENTE")):
        raise HTTPException(409, f"Já existe uma solicitação de transferência pendente para {colab.nome}.")
    exigir_mes_aberto(db, dados.data_inicio, u)
    t = T(colaborador_id=colab.id, tipo=dados.tipo, ativo_id=ativo.id, coordenador_origem_id=colab.coordenador_id,
          coordenador_destino_id=ativo.coordenador_id, data_inicio=dados.data_inicio,
          observacoes=dados.observacoes.strip(), status="PENDENTE", criado_por_id=u.id, atualizado_por_id=u.id)
    db.add(t)
    db.commit()
    tarefas.add_task(_ciclo)  # vira pendência do coordenador de destino e o e-mail sai na hora
    return t


@router.post("/{tid}/aprovar", response_model=SolicitacaoTransferenciaOut)
def aprovar(tid: int, dados: RespostaTransferenciaIn, tarefas: BackgroundTasks, u=Depends(usuario_atual),
            db: Session = Depends(get_db)):
    t = _buscar(db, tid, u)
    _pode_responder(u, t)
    _pendente(t)
    if t.colaborador.coordenador_id != t.coordenador_origem_id:
        raise HTTPException(409, f"{t.colaborador.nome} mudou de equipe depois do pedido. Recuse esta solicitação "
                                 "e peça uma nova, se ainda for o caso.")
    exigir_mes_aberto(db, t.data_inicio, u)
    nota = f"[Transferência solicitada por {t.solicitado_por.nome if t.solicitado_por else 'coordenador'}, " \
           f"aprovada por {u.nome}]"
    mov = m.Movimentacao(colaborador_id=t.colaborador_id, tipo=t.tipo, ativo_id=t.ativo_id,
                         coordenador_id=t.coordenador_destino_id, data_inicio=t.data_inicio,
                         observacoes=" ".join(p for p in (t.observacoes, nota) if p),
                         criado_por_id=t.criado_por_id, atualizado_por_id=u.id,  # quem pediu continua vendo
                         ativo_origem_id=t.colaborador.ativo_atual_id)
    db.add(mov)
    db.flush()
    recalcular_origens(db, [mov.colaborador_id])
    db.refresh(mov)
    aplicar_movimentacao_no_colaborador(db, mov)
    t.status, t.resposta, t.respondido_em, t.respondido_por_id = "APROVADA", dados.motivo.strip(), m.agora(), u.id
    t.movimentacao_id, t.atualizado_por_id = mov.id, u.id
    db.commit()
    tarefas.add_task(pendencias.notificar_coordenador, t.coordenador_origem_id,
                     f"GestaoAxia: transferência de {t.colaborador.nome} aprovada",
                     f"{u.nome} aprovou a transferência de {t.colaborador.nome} para {t.ativo.nome} "
                     f"a partir de {t.data_inicio:%d/%m/%Y}." + (f" Observação: {t.resposta}" if t.resposta else ""))
    tarefas.add_task(_ciclo)
    return t


@router.post("/{tid}/recusar", response_model=SolicitacaoTransferenciaOut)
def recusar(tid: int, dados: RespostaTransferenciaIn, tarefas: BackgroundTasks, u=Depends(usuario_atual),
            db: Session = Depends(get_db)):
    t = _buscar(db, tid, u)
    _pode_responder(u, t)
    _pendente(t)
    motivo = dados.motivo.strip()
    if not motivo:
        raise HTTPException(422, "Informe o motivo da recusa.")
    t.status, t.resposta, t.respondido_em, t.respondido_por_id = "RECUSADA", motivo, m.agora(), u.id
    t.atualizado_por_id = u.id
    db.commit()
    tarefas.add_task(pendencias.notificar_coordenador, t.coordenador_origem_id,
                     f"GestaoAxia: transferência de {t.colaborador.nome} recusada",
                     f"{u.nome} recusou a transferência de {t.colaborador.nome} para {t.ativo.nome}. Motivo: {motivo}")
    tarefas.add_task(_ciclo)
    return t


@router.post("/{tid}/cancelar", response_model=SolicitacaoTransferenciaOut)
def cancelar(tid: int, tarefas: BackgroundTasks, u=Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    t = _buscar(db, tid, u)
    _pendente(t)
    if u.eh_coordenador and u.coordenador_id != t.coordenador_origem_id:
        raise HTTPException(403, "Só quem pediu a transferência pode cancelá-la.")
    t.status, t.respondido_em, t.respondido_por_id, t.atualizado_por_id = "CANCELADA", m.agora(), u.id, u.id
    db.commit()
    tarefas.add_task(_ciclo)
    return t
