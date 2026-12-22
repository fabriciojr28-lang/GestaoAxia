"""Programação antecipada dos técnicos: cronograma do mês e folgas/férias, alimentados pelo coordenador.

É o planejado (onde cada técnico vai estar, folga, férias, treinamento...), separado das movimentações,
que são o realizado. Um técnico tem um único item por dia: programar um período substitui o que havia
naqueles dias (cortando ou dividindo os períodos vizinhos) e junta com o vizinho igual.

O coordenador vê e programa só a própria equipe e só nas próprias obras; a equipe interna vê todos
(escolhendo o coordenador) e também pode programar.

Confirmação: no dia em que uma folga/férias programada começa, abre uma pendência para o coordenador
(com aviso por e-mail, pelo ciclo de pendências) perguntando se o técnico saiu mesmo. Ele responde aqui
(POST /{id}/confirmar): "saiu" encerra; "não saiu" pede a nova data — já informada na resposta ou depois,
editando a programação (até lá fica a pendência "Atualizar folga/férias").

Lançamento automático: confirmada a saída, a folga/férias entra em Movimentações (mesmas regras do
lançamento manual: situação do colaborador, origem, mês fechado) e passa a contar no fechamento mensal.
A movimentação fica ligada à programação: mudar o fim ou a observação atualiza a movimentação; remarcar
(outro início ou tipo) ou excluir a programação tira a movimentação lançada por ela.
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..pendencias import atualizar_pendencias
from ..schemas import ConfirmacaoIn, ProgramacaoIn, ProgramacaoOut, ProgramacaoPeriodo
from ..security import pode_lancar_movimentacao, usuario_atual
from ..servicos import (aplicar_movimentacao_no_colaborador, mes_esta_fechado, na_equipe, na_equipe_sql,
                        recalcular_origens)

router = APIRouter(prefix="/api/programacao", tags=["programação"])
UM_DIA = timedelta(days=1)


def _coord_alvo(u: m.Usuario, coordenador_id: int | None) -> int | None:
    return u.coordenador_id if u.eh_coordenador else coordenador_id


def _da_equipe(coordenador_id: int):
    """Programações de um coordenador: as que ele lançou para a equipe ou de quem é da equipe dele hoje."""
    return or_(m.Programacao.coordenador_id == coordenador_id,
               m.Programacao.colaborador_id.in_(select(m.Colaborador.id).where(na_equipe_sql(coordenador_id))))


def _out(p: m.Programacao, autores: dict[int, str]) -> ProgramacaoOut:
    out = ProgramacaoOut.model_validate(p)
    out.atualizado_por_nome = autores.get(p.atualizado_por_id or p.criado_por_id)
    out.confirmado_por_nome = autores.get(p.confirmado_por_id)
    out.cobranca = p.a_cobrar(date.today())
    return out


ORIGEM_AUTOMATICA = "Lançada pela confirmação de saída (Folga / Férias)"


def _lancar_movimentacao(db: Session, u: m.Usuario, p: m.Programacao) -> str:
    """Folga/férias confirmada vira (ou atualiza) a movimentação do fechamento. Devolve um aviso, se não lançou."""
    mov = db.get(m.Movimentacao, p.movimentacao_id) if p.movimentacao_id else None
    if mov is None:  # a mesma folga já lançada à mão ou pela planilha de Faturamento: só liga
        mov = db.scalar(select(m.Movimentacao).where(m.Movimentacao.colaborador_id == p.colaborador_id,
                                                     m.Movimentacao.tipo == p.tipo,
                                                     m.Movimentacao.data_inicio == p.data_inicio))
    if mov is None and u.perfil != "admin" and mes_esta_fechado(db, p.data_inicio):
        return (f"O mês {p.data_inicio:%m/%Y} já foi fechado: a {m.TIPOS_PROGRAMACAO[p.tipo].lower()} não foi lançada "
                "em Movimentações. Peça a um administrador para lançar.")
    colab = p.colaborador
    obs = "; ".join(x for x in (ORIGEM_AUTOMATICA, p.observacoes) if x)
    if mov is None:
        mov = m.Movimentacao(colaborador_id=p.colaborador_id, tipo=p.tipo, ativo_id=colab.ativo_atual_id,
                             ativo_origem_id=colab.ativo_atual_id, observacoes=obs, criado_por_id=u.id,
                             coordenador_id=p.coordenador_id or colab.coordenador_id,
                             data_inicio=p.data_inicio, data_fim=p.data_fim)
        db.add(mov)
    elif ORIGEM_AUTOMATICA in (mov.observacoes or ""):  # só mexe na que a própria confirmação lançou
        if mes_esta_fechado(db, mov.data_inicio) and u.perfil != "admin":
            p.movimentacao_id = mov.id
            return ""
        mov.data_fim, mov.observacoes = p.data_fim, obs
    mov.atualizado_por_id = u.id
    db.flush()
    p.movimentacao_id = mov.id
    recalcular_origens(db, [p.colaborador_id])
    db.refresh(mov)
    aplicar_movimentacao_no_colaborador(db, mov)
    return ""


def _desfazer_movimentacao(db: Session, u: m.Usuario, p: m.Programacao):
    """Tira a movimentação que a confirmação lançou (programação remarcada ou excluída), se o mês estiver aberto."""
    mov = db.get(m.Movimentacao, p.movimentacao_id) if p.movimentacao_id else None
    p.movimentacao_id = None
    if mov is None or ORIGEM_AUTOMATICA not in (mov.observacoes or ""):
        return
    if u.perfil != "admin" and mes_esta_fechado(db, mov.data_inicio):
        return
    db.delete(mov)
    db.flush()
    recalcular_origens(db, [p.colaborador_id])


def _gravar(db: Session):
    """Grava e já abre/fecha as pendências de confirmação (a lista de pendências fica em dia na hora)."""
    db.flush()
    atualizar_pendencias(db)
    db.commit()


def _autores(db: Session) -> dict[int, str]:
    return {x.id: x.nome for x in db.scalars(select(m.Usuario))}


@router.get("/equipe")
def equipe(coordenador_id: int | None = None, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Técnicos da equipe (linhas do cronograma) e ativos do coordenador (opções de obra)."""
    alvo = _coord_alvo(u, coordenador_id)
    if not alvo:
        return {"coordenador": None, "tecnicos": [], "ativos": []}
    coord = db.get(m.Coordenador, alvo)
    if coord is None:
        raise HTTPException(404, "Coordenador não encontrado.")
    tecnicos = db.scalars(select(m.Colaborador).where(na_equipe_sql(alvo), m.Colaborador.situacao != "DESMOBILIZADO")
                          .order_by(m.Colaborador.nome)).all()
    ativos = db.scalars(select(m.Ativo).where(m.Ativo.coordenador_id == alvo).order_by(m.Ativo.nome)).all()
    return {
        "coordenador": {"id": coord.id, "nome": coord.nome},
        "tecnicos": [{"id": c.id, "nome": c.nome, "funcao": c.funcao, "situacao": c.situacao,
                      "ativo_atual": {"id": c.ativo_atual.id, "nome": c.ativo_atual.nome} if c.ativo_atual else None}
                     for c in tecnicos],
        "ativos": [{"id": a.id, "nome": a.nome, "municipio": a.municipio, "uf": a.uf, "em_uso": a.em_uso,
                    "situacao_obra": a.situacao_obra, "em_andamento": a.em_andamento}
                   for a in ativos],
    }


@router.get("", response_model=list[ProgramacaoOut])
def listar(inicio: date | None = None, fim: date | None = None, coordenador_id: int | None = None,
           colaborador_id: int | None = None, tipos: str = "", aguardando: bool = False,
           u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Programações que tocam o período [inicio, fim]; tipos separados por vírgula (ex.: FOLGA,FERIAS).
    aguardando=true: só as folgas/férias que o coordenador ainda precisa confirmar ou atualizar (qualquer data)."""
    consulta = select(m.Programacao).join(m.Programacao.colaborador).order_by(
        m.Colaborador.nome, m.Programacao.data_inicio)
    alvo = _coord_alvo(u, coordenador_id)
    if alvo:
        consulta = consulta.where(_da_equipe(alvo))
    hoje = date.today()
    if aguardando:
        consulta = consulta.where(m.Programacao.tipo.in_(m.TIPOS_PROGRAMACAO_FOLGA), m.Programacao.data_inicio <= hoje,
                                  m.Programacao.confirmacao != "CONFIRMADA")
    else:
        if inicio:
            consulta = consulta.where(m.Programacao.data_fim >= inicio)
        if fim:
            consulta = consulta.where(m.Programacao.data_inicio <= fim)
    if colaborador_id:
        consulta = consulta.where(m.Programacao.colaborador_id == colaborador_id)
    lista_tipos = [t for t in tipos.split(",") if t.strip()]
    if lista_tipos:
        consulta = consulta.where(m.Programacao.tipo.in_(lista_tipos))
    autores = _autores(db)
    itens = db.scalars(consulta.limit(5000)).all()
    if aguardando:
        itens = [p for p in itens if p.a_cobrar(hoje)]
    return [_out(p, autores) for p in itens]


def _exigir_colaborador(db: Session, u: m.Usuario, colaborador_id: int) -> m.Colaborador:
    colab = db.get(m.Colaborador, colaborador_id)
    if colab is None:
        raise HTTPException(404, "Colaborador não encontrado.")
    if u.eh_coordenador and not na_equipe(colab, u.coordenador_id):
        raise HTTPException(403, "Você só programa técnicos da sua equipe.")
    return colab


def _pode_mexer(db: Session, u: m.Usuario, p: m.Programacao) -> bool:
    return not u.eh_coordenador or p.coordenador_id == u.coordenador_id or na_equipe(p.colaborador, u.coordenador_id)


def _liberar(db: Session, colaborador_id: int, inicio: date, fim: date, ignorar: int | None = None) -> int:
    """Tira de [inicio, fim] o que estava programado para o técnico (corta, divide ou exclui). Devolve quantos mexeu."""
    mexidos = 0
    existentes = db.scalars(select(m.Programacao).where(
        m.Programacao.colaborador_id == colaborador_id, m.Programacao.data_inicio <= fim,
        m.Programacao.data_fim >= inicio)).all()
    for p in existentes:
        if p.id == ignorar:
            continue
        mexidos += 1
        if p.data_inicio >= inicio and p.data_fim <= fim:
            db.delete(p)
        elif p.data_inicio < inicio and p.data_fim > fim:  # o novo período cai no meio: divide em dois
            db.add(m.Programacao(colaborador_id=p.colaborador_id, coordenador_id=p.coordenador_id, tipo=p.tipo,
                                 ativo_id=p.ativo_id, data_inicio=fim + UM_DIA, data_fim=p.data_fim,
                                 observacoes=p.observacoes, criado_por_id=p.criado_por_id,
                                 atualizado_por_id=p.atualizado_por_id, criado_em=p.criado_em,
                                 confirmacao=p.confirmacao, confirmacao_comentario=p.confirmacao_comentario,
                                 confirmado_em=p.confirmado_em, confirmado_por_id=p.confirmado_por_id))
            p.data_fim = inicio - UM_DIA
        elif p.data_inicio < inicio:
            p.data_fim = inicio - UM_DIA
        else:
            p.data_inicio = fim + UM_DIA
    db.flush()
    return mexidos


def _juntar_vizinhos(db: Session, p: m.Programacao):
    """Período igual (mesmo tipo, obra e observação) colado antes ou depois vira um só."""
    vizinhos = db.scalars(select(m.Programacao).where(
        m.Programacao.colaborador_id == p.colaborador_id, m.Programacao.id != p.id,
        m.Programacao.tipo == p.tipo, m.Programacao.observacoes == p.observacoes,
        (m.Programacao.ativo_id == p.ativo_id) if p.ativo_id else m.Programacao.ativo_id.is_(None),
        or_(m.Programacao.data_fim == p.data_inicio - UM_DIA, m.Programacao.data_inicio == p.data_fim + UM_DIA))).all()
    for v in vizinhos:
        p.data_inicio, p.data_fim = min(p.data_inicio, v.data_inicio), max(p.data_fim, v.data_fim)
        db.delete(v)


def _aplicar(db: Session, u: m.Usuario, dados: ProgramacaoIn, existente: m.Programacao | None = None) -> m.Programacao:
    colab = _exigir_colaborador(db, u, dados.colaborador_id)
    ativo = None
    if dados.ativo_id:
        ativo = db.get(m.Ativo, dados.ativo_id)
        if ativo is None:
            raise HTTPException(404, "Ativo não encontrado.")
        if u.eh_coordenador and ativo.coordenador_id != u.coordenador_id:
            raise HTTPException(403, "Você só programa técnicos nas suas obras. Para outra equipe, use a transferência.")
    if u.eh_coordenador:
        coord_id = u.coordenador_id
    else:
        coord_id = dados.coordenador_id or (ativo.coordenador_id if ativo else None) or colab.coordenador_id
    _liberar(db, colab.id, dados.data_inicio, dados.data_fim, ignorar=existente.id if existente else None)
    p = existente or m.Programacao(criado_por_id=u.id)
    remarcada = existente is not None and (existente.data_inicio != dados.data_inicio or existente.tipo != dados.tipo)
    if remarcada:
        # nova data (ex.: remarcada porque não saiu): no novo início pergunta de novo
        _desfazer_movimentacao(db, u, p)
        p.confirmacao, p.confirmado_em, p.confirmado_por_id = "", None, None
        if existente.data_inicio > date.today() or dados.data_inicio > date.today():
            p.criado_em = m.agora()  # remarcada com antecedência: vale como lançada agora
    p.colaborador_id, p.coordenador_id, p.tipo, p.ativo_id = colab.id, coord_id, dados.tipo, dados.ativo_id
    p.data_inicio, p.data_fim, p.observacoes = dados.data_inicio, dados.data_fim, dados.observacoes
    p.atualizado_por_id = u.id
    if existente is None:
        db.add(p)
    db.flush()
    _juntar_vizinhos(db, p)
    if p.confirmacao == "CONFIRMADA" and p.movimentacao_id:  # fim/observação mudou: acompanha a movimentação
        _lancar_movimentacao(db, u, p)
    _gravar(db)
    db.refresh(p)
    return p


@router.post("", response_model=ProgramacaoOut, status_code=201)
def programar(dados: ProgramacaoIn, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    """Programa o período (substitui o que havia nesses dias para o técnico)."""
    return _out(_aplicar(db, u, dados), _autores(db))


@router.put("/{prog_id}", response_model=ProgramacaoOut)
def alterar(prog_id: int, dados: ProgramacaoIn, u: m.Usuario = Depends(pode_lancar_movimentacao),
            db: Session = Depends(get_db)):
    p = db.get(m.Programacao, prog_id)
    if p is None or not _pode_mexer(db, u, p):
        raise HTTPException(404, "Programação não encontrada.")
    return _out(_aplicar(db, u, dados, existente=p), _autores(db))


@router.delete("/{prog_id}", status_code=204)
def excluir(prog_id: int, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    p = db.get(m.Programacao, prog_id)
    if p is None or not _pode_mexer(db, u, p):
        raise HTTPException(404, "Programação não encontrada.")
    _desfazer_movimentacao(db, u, p)
    db.delete(p)
    _gravar(db)


@router.post("/{prog_id}/confirmar", response_model=ProgramacaoOut)
def confirmar(prog_id: int, dados: ConfirmacaoIn, u: m.Usuario = Depends(pode_lancar_movimentacao),
              db: Session = Depends(get_db)):
    """O técnico saiu mesmo de folga/férias? Sim encerra; não pede a nova data (agora ou depois)."""
    p = db.get(m.Programacao, prog_id)
    if p is None or not _pode_mexer(db, u, p):
        raise HTTPException(404, "Programação não encontrada.")
    if p.tipo not in m.TIPOS_PROGRAMACAO_FOLGA:
        raise HTTPException(400, "Só folga e férias são confirmadas.")
    if p.data_inicio > date.today():
        raise HTTPException(400, "Esta folga/férias ainda não começou: confirme a partir do dia programado.")
    if dados.saiu or not dados.nova_data_inicio:
        p.confirmacao = "CONFIRMADA" if dados.saiu else "NAO_SAIU"
        p.confirmacao_comentario, p.confirmado_em, p.confirmado_por_id = dados.comentario, m.agora(), u.id
        aviso = _lancar_movimentacao(db, u, p) if dados.saiu else ""
        _gravar(db)
        db.refresh(p)
        out = _out(p, _autores(db))
        out.aviso = aviso
        return out
    # não saiu e já informou a nova data: remarca (a confirmação volta a valer no novo início)
    comentario = f"Não saiu em {p.data_inicio:%d/%m/%Y}" + (f": {dados.comentario}" if dados.comentario else "")
    observacoes = "; ".join(x for x in (p.observacoes, comentario) if x)
    novo = ProgramacaoIn(colaborador_id=p.colaborador_id, tipo=p.tipo, data_inicio=dados.nova_data_inicio,
                         data_fim=dados.nova_data_fim, observacoes=observacoes, coordenador_id=p.coordenador_id)
    p = _aplicar(db, u, novo, existente=p)
    if p.data_inicio <= date.today():  # a nova data já começou: é o dia em que ele saiu de fato
        p.confirmacao, p.confirmado_em, p.confirmado_por_id = "CONFIRMADA", m.agora(), u.id
        p.confirmacao_comentario = comentario
        aviso = _lancar_movimentacao(db, u, p)
        _gravar(db)
        db.refresh(p)
        out = _out(p, _autores(db))
        out.aviso = aviso
        return out
    return _out(p, _autores(db))


@router.post("/limpar")
def limpar(dados: ProgramacaoPeriodo, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    """Deixa o técnico sem programação no período."""
    _exigir_colaborador(db, u, dados.colaborador_id)
    mexidos = _liberar(db, dados.colaborador_id, dados.data_inicio, dados.data_fim)
    _gravar(db)
    return {"alterados": mexidos}
