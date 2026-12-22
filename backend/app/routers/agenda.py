"""Cronograma de visitas: agenda do coordenador nos próprios ativos.

Cada coordenador programa o mês: em que dias visita cada ativo dele e, nos outros dias, onde estará
(escritório, deslocamento, treinamento, folga, férias...). Pode visitar mais de um ativo no mesmo dia;
os outros tipos ocupam o dia inteiro: programar um deles substitui o que havia naqueles dias, e uma
visita substitui o que não for visita (e junta com a visita vizinha ao mesmo ativo).

O login de coordenador (ou de lote) vê e informa só as próprias visitas, só nos próprios ativos (onde vai
estar). Folga, férias, escritório e os demais tipos ficam com a equipe interna, que vê a agenda de todos e
também pode programar; somente leitura só consulta.

Só obras em andamento: ativo finalizado ou a iniciar (situação da obra, ex.: pela Matriz) ou fora de uso sai do
cronograma de todos os perfis na hora — as visitas a ele deixam de ser listadas (ficam guardadas) e não
aceita visita nova.
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..schemas import AgendaIn, AgendaOut, AgendaPeriodo
from ..security import pode_lancar_movimentacao, usuario_atual

router = APIRouter(prefix="/api/agenda", tags=["cronograma de visitas"])
UM_DIA = timedelta(days=1)
A = m.AgendaCoordenador


def _out(p: A, autores: dict[int, str]) -> AgendaOut:
    out = AgendaOut.model_validate(p)
    out.atualizado_por_nome = autores.get(p.atualizado_por_id or p.criado_por_id)
    return out


def _autores(db: Session) -> dict[int, str]:
    return {x.id: x.nome for x in db.scalars(select(m.Usuario))}


def _coordenador(db: Session, u: m.Usuario, coordenador_id: int | None) -> int:
    alvo = u.coordenador_id if u.eh_coordenador else coordenador_id
    if not alvo:
        raise HTTPException(422, "Escolha o coordenador.")
    if db.get(m.Coordenador, alvo) is None:
        raise HTTPException(404, "Coordenador não encontrado.")
    return alvo


@router.get("", response_model=list[AgendaOut])
def listar(inicio: date | None = None, fim: date | None = None, coordenador_id: int | None = None,
           u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Agenda que toca o período; sem coordenador (equipe interna), a de todos."""
    # visita a obra finalizada ou fora de uso some do cronograma (o cronograma é só do que está em andamento)
    em_andamento = select(m.Ativo.id).where(m.Ativo.em_uso.is_(True), m.Ativo.situacao_obra.not_in(m.SITUACOES_FORA_CRONOGRAMA))
    consulta = (select(A).where(or_(A.tipo != "VISITA", and_(A.ativo_id.is_not(None), A.ativo_id.in_(em_andamento))))
                .order_by(A.coordenador_id, A.data_inicio))
    alvo = u.coordenador_id if u.eh_coordenador else coordenador_id
    if alvo:
        consulta = consulta.where(A.coordenador_id == alvo)
    if inicio:
        consulta = consulta.where(A.data_fim >= inicio)
    if fim:
        consulta = consulta.where(A.data_inicio <= fim)
    autores = _autores(db)
    return [_out(p, autores) for p in db.scalars(consulta.limit(10000))]


def _liberar(db: Session, coordenador_id: int, inicio: date, fim: date, *condicoes, ignorar: int | None = None) -> int:
    """Tira de [inicio, fim] os itens do coordenador que atendem às condições (corta, divide ou exclui)."""
    mexidos = 0
    for p in db.scalars(select(A).where(A.coordenador_id == coordenador_id, A.data_inicio <= fim,
                                        A.data_fim >= inicio, *condicoes)).all():
        if p.id == ignorar:
            continue
        mexidos += 1
        if p.data_inicio >= inicio and p.data_fim <= fim:
            db.delete(p)
        elif p.data_inicio < inicio and p.data_fim > fim:  # o período novo cai no meio: divide em dois
            copia = {c.name: getattr(p, c.name) for c in A.__table__.columns if c.name != "id"}
            db.add(A(**{**copia, "data_inicio": fim + UM_DIA}))
            p.data_fim = inicio - UM_DIA
        elif p.data_inicio < inicio:
            p.data_fim = inicio - UM_DIA
        else:
            p.data_inicio = fim + UM_DIA
    db.flush()
    return mexidos


def _juntar_vizinhos(db: Session, p: A):
    """Item igual (tipo, ativo e observação) colado antes ou depois vira um só."""
    for v in db.scalars(select(A).where(
            A.coordenador_id == p.coordenador_id, A.id != p.id, A.tipo == p.tipo, A.observacoes == p.observacoes,
            (A.ativo_id == p.ativo_id) if p.ativo_id else A.ativo_id.is_(None),
            or_(A.data_fim == p.data_inicio - UM_DIA, A.data_inicio == p.data_fim + UM_DIA))).all():
        p.data_inicio, p.data_fim = min(p.data_inicio, v.data_inicio), max(p.data_fim, v.data_fim)
        db.delete(v)


def _aplicar(db: Session, u: m.Usuario, dados: AgendaIn, existente: A | None = None) -> A:
    coord_id = _coordenador(db, u, dados.coordenador_id)
    if u.eh_coordenador and (dados.tipo != "VISITA" or (existente and existente.tipo != "VISITA")):
        raise HTTPException(403, "No cronograma você informa as visitas aos seus ativos. Folga, férias e os demais "
                                 "tipos são lançados pela equipe interna.")
    if dados.ativo_id:
        ativo = db.get(m.Ativo, dados.ativo_id)
        if ativo is None:
            raise HTTPException(404, "Ativo não encontrado.")
        if ativo.coordenador_id != coord_id:
            raise HTTPException(403, "A visita é só aos ativos deste coordenador.")
        if not ativo.em_andamento:
            raise HTTPException(422, f"{ativo.nome} não está em andamento (finalizado, a iniciar ou fora de uso): não entra no cronograma de visitas.")
    ignorar = existente.id if existente else None
    if dados.tipo == "VISITA":  # tira o que não é visita e a visita a este mesmo ativo; outras visitas ficam
        _liberar(db, coord_id, dados.data_inicio, dados.data_fim,
                 or_(A.tipo != "VISITA", A.ativo_id == dados.ativo_id), ignorar=ignorar)
    else:
        _liberar(db, coord_id, dados.data_inicio, dados.data_fim, ignorar=ignorar)
    p = existente or A(criado_por_id=u.id)
    p.coordenador_id, p.tipo, p.ativo_id = coord_id, dados.tipo, dados.ativo_id
    p.data_inicio, p.data_fim, p.observacoes = dados.data_inicio, dados.data_fim, dados.observacoes
    p.atualizado_por_id = u.id
    if existente is None:
        db.add(p)
    db.flush()
    _juntar_vizinhos(db, p)
    db.commit()
    db.refresh(p)
    return p


def _buscar(db: Session, u: m.Usuario, item_id: int) -> A:
    p = db.get(A, item_id)
    if p is None or (u.eh_coordenador and (p.coordenador_id != u.coordenador_id or p.tipo != "VISITA")):
        raise HTTPException(404, "Item da agenda não encontrado.")
    return p


@router.post("", response_model=AgendaOut, status_code=201)
def programar(dados: AgendaIn, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    return _out(_aplicar(db, u, dados), _autores(db))


@router.put("/{item_id}", response_model=AgendaOut)
def alterar(item_id: int, dados: AgendaIn, u: m.Usuario = Depends(pode_lancar_movimentacao),
            db: Session = Depends(get_db)):
    return _out(_aplicar(db, u, dados, existente=_buscar(db, u, item_id)), _autores(db))


@router.delete("/{item_id}", status_code=204)
def excluir(item_id: int, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    db.delete(_buscar(db, u, item_id))
    db.commit()


@router.post("/limpar")
def limpar(dados: AgendaPeriodo, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    """Libera o período; com ativo_id, tira só as visitas a esse ativo."""
    coord_id = _coordenador(db, u, dados.coordenador_id)
    condicoes = (A.tipo == "VISITA", A.ativo_id == dados.ativo_id) if dados.ativo_id else ()
    if u.eh_coordenador and not dados.ativo_id:  # o coordenador só tira as próprias visitas
        condicoes = (A.tipo == "VISITA",)
    mexidos = _liberar(db, coord_id, dados.data_inicio, dados.data_fim, *condicoes)
    db.commit()
    return {"alterados": mexidos}
