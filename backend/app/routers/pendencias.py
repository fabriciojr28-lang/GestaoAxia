"""Aba Pendências: lista, lançamento manual, resolução e envio dos avisos por e-mail."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from .. import pendencias as servico
from ..config import get_config
from ..db import get_db
from ..schemas import EnvioEmailOut, PendenciaIn, PendenciaOut, ResolverPendenciaIn, TesteEmailIn
from ..security import editor_ou_lote, equipe_interna, pode_editar, somente_admin, usuario_atual

router = APIRouter(prefix="/api/pendencias", tags=["pendencias"])


def _ciclo_em_segundo_plano():
    try:
        servico.executar_ciclo()
    except Exception:  # o aviso sai no próximo ciclo automático
        servico.log.exception("Falha no envio imediato de pendências")


def _buscar(db: Session, pid: int, u: m.Usuario) -> m.Pendencia:
    p = db.get(m.Pendencia, pid)
    if not p or (u.eh_coordenador and p.coordenador_id != u.coordenador_id):
        raise HTTPException(404, "Pendência não encontrada.")
    return p


@router.get("", response_model=list[PendenciaOut])
def listar(status: str = "ABERTA", coordenador_id: int | None = None, categoria: str = "",
           u=Depends(usuario_atual), db: Session = Depends(get_db)):
    servico.atualizar_agora(db)
    consulta = (select(m.Pendencia)
                .options(selectinload(m.Pendencia.coordenador), selectinload(m.Pendencia.ativo),
                         selectinload(m.Pendencia.colaborador), selectinload(m.Pendencia.resolvida_por))
                .order_by(m.Pendencia.aberta_em.desc(), m.Pendencia.id.desc()))
    if status and status != "TODAS":
        consulta = consulta.where(m.Pendencia.status == status)
    if u.eh_coordenador:
        consulta = consulta.where(m.Pendencia.coordenador_id == u.coordenador_id)
    elif coordenador_id:
        consulta = consulta.where(m.Pendencia.coordenador_id == coordenador_id)
    if categoria:
        consulta = consulta.where(m.Pendencia.categoria == categoria)
    return db.scalars(consulta).all()


@router.get("/situacao")
def situacao(_=Depends(equipe_interna), db: Session = Depends(get_db)):
    """Como está o envio de e-mails: configuração, quem não tem e-mail e últimos envios."""
    cfg = get_config()
    coords = db.scalars(select(m.Coordenador).where(m.Coordenador.id.in_(
        select(m.Pendencia.coordenador_id).where(m.Pendencia.status == "ABERTA")))).all()
    sem_email = sorted(c.nome for c in coords if not servico.destinatarios(db, c))
    envios = db.scalars(select(m.EnvioEmail).options(selectinload(m.EnvioEmail.coordenador))
                        .order_by(m.EnvioEmail.enviado_em.desc()).limit(15)).all()
    return {
        "email_ativo": bool(cfg.smtp_host),
        "lembrete_dias": cfg.email_lembrete_dias,
        "verificar_minutos": cfg.pendencias_verificar_minutos,
        "coordenadores_sem_email": sem_email,
        "envios": [EnvioEmailOut.model_validate(e).model_dump(mode="json") for e in envios],
    }


@router.post("", response_model=PendenciaOut, status_code=201)
def criar(dados: PendenciaIn, tarefas: BackgroundTasks, u=Depends(editor_ou_lote), db: Session = Depends(get_db)):
    p = m.Pendencia(origem="MANUAL", categoria="MANUAL", status="ABERTA", criado_por_id=u.id, atualizado_por_id=u.id)
    _preencher(db, p, dados, u)
    db.add(p)
    db.commit()
    tarefas.add_task(_ciclo_em_segundo_plano)  # o coordenador é avisado na hora
    return p


def _preencher(db: Session, p: m.Pendencia, dados: PendenciaIn, u: m.Usuario):
    if u.eh_coordenador:  # administrador de lote: a pendência fica no lote
        ativo = db.get(m.Ativo, dados.ativo_id) if dados.ativo_id else None
        if ativo and ativo.coordenador_id != u.coordenador_id:
            raise HTTPException(403, "Este ativo não é do seu lote.")
        dados = dados.model_copy(update={"coordenador_id": u.coordenador_id})
    if dados.coordenador_id and not db.get(m.Coordenador, dados.coordenador_id):
        raise HTTPException(422, "Coordenador não encontrado.")
    if dados.ativo_id and not db.get(m.Ativo, dados.ativo_id):
        raise HTTPException(422, "Ativo não encontrado.")
    if p.coordenador_id != dados.coordenador_id:
        p.notificada_em = None
    p.titulo, p.descricao = " ".join(dados.titulo.split()), dados.descricao.strip()
    p.coordenador_id, p.ativo_id, p.prazo = dados.coordenador_id, dados.ativo_id, dados.prazo


@router.put("/{pid}", response_model=PendenciaOut)
def editar(pid: int, dados: PendenciaIn, tarefas: BackgroundTasks, u=Depends(editor_ou_lote),
           db: Session = Depends(get_db)):
    p = _buscar(db, pid, u)
    if p.origem != "MANUAL":
        raise HTTPException(400, "Pendências automáticas mudam sozinhas: corrija o dado de origem.")
    _preencher(db, p, dados, u)
    p.atualizado_por_id = u.id
    db.commit()
    tarefas.add_task(_ciclo_em_segundo_plano)
    return p


@router.post("/{pid}/resolver", response_model=PendenciaOut)
def resolver(pid: int, dados: ResolverPendenciaIn, u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """Manual: conclui. Automática: só pode ser justificada (some da lista mesmo sem corrigir o dado)."""
    p = _buscar(db, pid, u)
    if u.perfil == "leitura":
        raise HTTPException(403, "Seu perfil é somente leitura.")
    if p.status != "ABERTA":
        raise HTTPException(400, "Esta pendência não está em aberto.")
    if p.categoria == "TRANSFERENCIA":
        raise HTTPException(400, "Aprove ou recuse a transferência em Movimentações: a pendência fecha sozinha.")
    comentario = dados.comentario.strip()
    if p.origem == "AUTOMATICA" and not comentario:
        raise HTTPException(422, "Explique por que esta pendência não se aplica: ela é conferida automaticamente "
                                 "e fecha sozinha quando o dado é corrigido.")
    p.status = "IGNORADA" if p.origem == "AUTOMATICA" else "RESOLVIDA"
    p.comentario, p.resolvida_em, p.resolvida_por_id, p.atualizado_por_id = comentario, m.agora(), u.id, u.id
    db.commit()
    return p


@router.put("/{pid}/justificativa", response_model=PendenciaOut)
def editar_justificativa(pid: int, dados: ResolverPendenciaIn, u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """Corrige o texto da justificativa (ou comentário de conclusão) sem reabrir a pendência."""
    p = _buscar(db, pid, u)
    if u.perfil == "leitura":
        raise HTTPException(403, "Seu perfil é somente leitura.")
    if p.status == "ABERTA":
        raise HTTPException(400, "A pendência está em aberto: corrija o dado ou justifique-a.")
    if p.status == "RESOLVIDA" and p.origem == "AUTOMATICA":
        raise HTTPException(400, "Esta pendência foi resolvida pelo sistema quando o dado foi corrigido.")
    comentario = dados.comentario.strip()
    if p.status == "IGNORADA" and not comentario:
        raise HTTPException(422, "A justificativa não pode ficar vazia: para voltar a cobrar, reabra a pendência.")
    p.comentario, p.atualizado_por_id = comentario, u.id
    db.commit()
    return p


@router.post("/{pid}/reabrir", response_model=PendenciaOut)
def reabrir(pid: int, u=Depends(editor_ou_lote), db: Session = Depends(get_db)):
    p = _buscar(db, pid, u)
    if p.status == "ABERTA":
        raise HTTPException(400, "A pendência já está em aberto.")
    p.status, p.resolvida_em, p.resolvida_por_id, p.atualizado_por_id = "ABERTA", None, None, u.id
    p.notificada_em = None
    db.commit()
    return p


@router.delete("/{pid}", status_code=204)
def excluir(pid: int, u=Depends(somente_admin), db: Session = Depends(get_db)):
    p = _buscar(db, pid, u)
    if p.origem != "MANUAL":
        raise HTTPException(400, "Pendências automáticas não são excluídas: justifique-a.")
    db.delete(p)
    db.commit()


@router.post("/verificar")
def verificar_agora(_=Depends(pode_editar)):
    """Confere as regras e envia os e-mails devidos agora, sem esperar o ciclo automático."""
    return servico.executar_ciclo()


@router.post("/testar-email")
def testar_email(dados: TesteEmailIn, _=Depends(somente_admin)):
    cfg = get_config()
    if not cfg.smtp_host:
        raise HTTPException(400, "Envio de e-mail desligado: preencha SMTP_HOST e as demais variáveis SMTP na stack.")
    try:
        servico.enviar_email(cfg, [dados.email], "GestaoAxia: teste de e-mail",
                             "Se você recebeu esta mensagem, o envio de pendências está funcionando.",
                             "<p>Se você recebeu esta mensagem, o envio de pendências do <b>GestaoAxia</b> está funcionando.</p>")
    except Exception as exc:
        raise HTTPException(502, f"Falha ao enviar: {exc}")
    return {"ok": True}
