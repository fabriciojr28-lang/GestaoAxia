"""Lançamento diário de movimentações (mobilização, transferência, folga, férias...).

Equivale à aba MOVIMENTAÇÃO(FATURAMENTO). Admin/editor lançam para qualquer pessoa;
cada coordenador lança apenas para os colaboradores da própria equipe. Para levar alguém a uma
obra de outro coordenador, o coordenador faz uma solicitação (routers/transferencias.py).
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..schemas import MovimentacaoIn, MovimentacaoOut
from ..security import pode_lancar_movimentacao, usuario_atual
from ..servicos import (
    aplicar_movimentacao_no_colaborador, exigir_mes_aberto, limites_mes, na_equipe, na_equipe_sql, recalcular_origens,
    salvar,
)
from ..texto import chave_busca

router = APIRouter(prefix="/api/movimentacoes", tags=["movimentações"])


def serializar(db: Session, mov: m.Movimentacao) -> MovimentacaoOut:
    out = MovimentacaoOut.model_validate(mov)
    if mov.criado_por_id:
        autor = db.get(m.Usuario, mov.criado_por_id)
        out.criado_por_nome = autor.nome if autor else None
    return out


def filtro_da_equipe(usuario: m.Usuario):
    """Para coordenador: movimentações de quem é da equipe dele, ou que ele mesmo lançou/é responsável."""
    return or_(
        na_equipe_sql(usuario.coordenador_id),
        m.Movimentacao.coordenador_id == usuario.coordenador_id,
        m.Movimentacao.criado_por_id == usuario.id,
    )


def _pode_mexer(usuario: m.Usuario, mov: m.Movimentacao) -> bool:
    if not usuario.eh_coordenador:
        return True
    return (mov.coordenador_id == usuario.coordenador_id or mov.criado_por_id == usuario.id
            or na_equipe(mov.colaborador, usuario.coordenador_id))


def _consulta(u: m.Usuario, mes: date | None, colaborador_id: int | None, tipo: str,
              coordenador_id: int | None, ativo_id: int | None, q: str):
    consulta = (select(m.Movimentacao).join(m.Movimentacao.colaborador)
                .order_by(m.Movimentacao.data_inicio.desc(), m.Movimentacao.id.desc()))
    if u.eh_coordenador:
        consulta = consulta.where(filtro_da_equipe(u))
    if mes:
        ini, fim = limites_mes(mes)
        consulta = consulta.where(m.Movimentacao.data_inicio <= fim).where(
            or_(m.Movimentacao.data_fim.is_(None), m.Movimentacao.data_fim >= ini))
    if colaborador_id:
        consulta = consulta.where(m.Movimentacao.colaborador_id == colaborador_id)
    if tipo:
        consulta = consulta.where(m.Movimentacao.tipo == tipo)
    if coordenador_id:
        consulta = consulta.where(m.Movimentacao.coordenador_id == coordenador_id)
    if ativo_id:  # quem entrou ou saiu do ativo
        consulta = consulta.where(or_(m.Movimentacao.ativo_id == ativo_id, m.Movimentacao.ativo_origem_id == ativo_id))
    if q:
        consulta = consulta.where(m.Colaborador.chave.like(f"%{chave_busca(q)}%"))
    return consulta


@router.get("", response_model=list[MovimentacaoOut])
def listar(
    mes: date | None = None, colaborador_id: int | None = None, tipo: str = "",
    coordenador_id: int | None = None, ativo_id: int | None = None, q: str = "",
    u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db),
):
    consulta = _consulta(u, mes, colaborador_id, tipo, coordenador_id, ativo_id, q)
    autores = {x.id: x.nome for x in db.scalars(select(m.Usuario))}
    saida = []
    for mov in db.scalars(consulta.limit(1000)):
        out = MovimentacaoOut.model_validate(mov)
        out.criado_por_nome = autores.get(mov.criado_por_id)
        saida.append(out)
    return saida


@router.get("/exportar")
def exportar(
    mes: date | None = None, colaborador_id: int | None = None, tipo: str = "",
    coordenador_id: int | None = None, ativo_id: int | None = None, q: str = "",
    u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db),
):
    """Planilha para a gerência (com os filtros da tela): de qual ativo saiu, para qual foi, datas e dias."""
    from fastapi.responses import StreamingResponse
    from ..exportar_movimentacoes import planilha_movimentacoes
    movs = db.scalars(_consulta(u, mes, colaborador_id, tipo, coordenador_id, ativo_id, q)).all()
    autores = {x.id: x.nome for x in db.scalars(select(m.Usuario))}
    nome = f"movimentacoes_{mes:%Y_%m}.xlsx" if mes else f"movimentacoes_{date.today():%Y_%m_%d}.xlsx"
    return StreamingResponse(planilha_movimentacoes(movs, autores, mes),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{nome}"'})


def _historico(db: Session, u: m.Usuario, colaborador_id, coordenador_id, ativo_id, q, de, ate, tipo_engenharia=""):
    """Períodos (ativo, de, até, dias) de cada colaborador. O período filtra quem esteve lá naquelas datas."""
    from ..historico import _dias, dias_por_ativo, janela, no_intervalo, periodos
    recorte = janela(de, ate)
    hoje = date.today()
    consulta = select(m.Movimentacao).join(m.Movimentacao.colaborador)
    if u.eh_coordenador:
        consulta = consulta.where(filtro_da_equipe(u))
    if colaborador_id:
        consulta = consulta.where(m.Movimentacao.colaborador_id == colaborador_id)
    if coordenador_id:
        consulta = consulta.where(m.Colaborador.id.in_(select(m.Movimentacao.colaborador_id).where(
            m.Movimentacao.coordenador_id == coordenador_id)))
    if q:
        consulta = consulta.where(m.Colaborador.chave.like(f"%{chave_busca(q)}%"))
    movs = db.scalars(consulta).all()
    saida = []
    for cid, itens in periodos(movs).items():
        visiveis = [p for p in itens if no_intervalo(p, de, ate)
                    and (not ativo_id or p["ativo_id"] == ativo_id)
                    and (not tipo_engenharia or p["tipo_engenharia"] == tipo_engenharia)]
        if not visiveis:
            continue
        for p in visiveis:  # dias dentro do período filtrado
            p["dias_no_periodo"] = len(_dias(p, hoje) & recorte) if recorte is not None else p["dias"]
        c = db.get(m.Colaborador, cid)
        atual = itens[-1]
        saida.append({
            "colaborador_id": cid, "colaborador": c.nome, "funcao": getattr(c, "funcao", "") or "",
            "situacao_hoje": m.SITUACOES_COLABORADOR.get(c.situacao, c.situacao),
            "ativo_hoje": c.ativo_atual.nome if c.ativo_atual else "",
            "ultimo_registro": atual["ativo"], "periodos": visiveis, "todos": len(itens),
            "dias_por_ativo": dias_por_ativo(visiveis, hoje, recorte),
            "coordenador": c.coordenador.nome if c.coordenador else "",
        })
    return sorted(saida, key=lambda h: h["colaborador"])


@router.get("/historico")
def historico(colaborador_id: int | None = None, coordenador_id: int | None = None, ativo_id: int | None = None,
              q: str = "", de: date | None = None, ate: date | None = None, engenharia: str = "",
              u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return _historico(db, u, colaborador_id, coordenador_id, ativo_id, q, de, ate, engenharia)


@router.get("/historico/exportar")
def historico_exportar(colaborador_id: int | None = None, coordenador_id: int | None = None, ativo_id: int | None = None,
                       q: str = "", de: date | None = None, ate: date | None = None, engenharia: str = "",
                       u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Planilha: um período por linha (colaborador, ativo, de, até, dias) + dias por ativo de cada colaborador."""
    from fastapi.responses import StreamingResponse
    from ..exportar_movimentacoes import planilha_historico
    dados = _historico(db, u, colaborador_id, coordenador_id, ativo_id, q, de, ate, engenharia)
    nome = f"historico_ativos_{date.today():%Y_%m_%d}.xlsx"
    return StreamingResponse(planilha_historico(dados, de, ate),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{nome}"'})


def _validar(db: Session, dados: MovimentacaoIn, u: m.Usuario, checar_equipe: bool = True) -> m.Colaborador:
    colab = db.get(m.Colaborador, dados.colaborador_id)
    if not colab:
        raise HTTPException(422, "Colaborador não encontrado.")
    for campo in ("ativo_id", "ativo_origem_id"):
        if getattr(dados, campo) and not db.get(m.Ativo, getattr(dados, campo)):
            raise HTTPException(422, "Ativo não encontrado.")
    if dados.coordenador_id and not db.get(m.Coordenador, dados.coordenador_id):
        raise HTTPException(422, "Coordenador não encontrado.")
    if checar_equipe and u.eh_coordenador and not na_equipe(colab, u.coordenador_id):
        raise HTTPException(403, f"{colab.nome} não faz parte da sua equipe. "
                                 "Peça ao coordenador dele(a) ou ao administrador.")
    if u.eh_coordenador and dados.tipo in m.TIPOS_COM_DESTINO and dados.ativo_id:
        destino = db.get(m.Ativo, dados.ativo_id)
        if destino.coordenador_id and destino.coordenador_id not in (colab.coordenador_id, u.coordenador_id):
            dono = destino.coordenador.nome if destino.coordenador else "outro coordenador"
            raise HTTPException(409, f"{destino.nome} é da equipe de {dono}. Para levar {colab.nome} para lá, "
                                     "envie uma solicitação de transferência — ela vale depois que ele(a) aprovar.")
    return colab


def _bloquear_transferencia_aprovada(db: Session, u: m.Usuario, mov: m.Movimentacao):
    if u.eh_coordenador and db.scalar(select(m.SolicitacaoTransferencia.id)
                                      .where(m.SolicitacaoTransferencia.movimentacao_id == mov.id)):
        raise HTTPException(403, "Esta movimentação veio de uma transferência aprovada entre equipes. "
                                 "Para alterá-la, fale com o administrador.")


@router.post("", response_model=MovimentacaoOut, status_code=201)
def criar(dados: MovimentacaoIn, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    colab = _validar(db, dados, u)
    exigir_mes_aberto(db, dados.data_inicio, u)
    mov = m.Movimentacao(**dados.model_dump())
    if u.eh_coordenador:
        mov.coordenador_id = u.coordenador_id  # o responsável é sempre quem lançou
    elif not mov.coordenador_id:
        mov.coordenador_id = colab.coordenador_id
    if not mov.ativo_origem_id:  # onde estava antes deste lançamento (vale se não houver lançamento anterior)
        mov.ativo_origem_id = colab.ativo_atual_id
    db.add(mov)
    db.flush()
    recalcular_origens(db, [mov.colaborador_id])
    aplicar_movimentacao_no_colaborador(db, mov)
    salvar(db, mov, u, novo=True)
    return serializar(db, mov)


@router.put("/{mov_id}", response_model=MovimentacaoOut)
def atualizar(mov_id: int, dados: MovimentacaoIn, u: m.Usuario = Depends(pode_lancar_movimentacao),
              db: Session = Depends(get_db)):
    mov = db.get(m.Movimentacao, mov_id)
    if not mov or not _pode_mexer(u, mov):
        raise HTTPException(404, "Movimentação não encontrada.")
    _bloquear_transferencia_aprovada(db, u, mov)
    # Se o próprio lançamento transferiu a pessoa para outra equipe, o coordenador ainda pode corrigi-lo;
    # mas não pode trocar o colaborador por alguém de fora da equipe.
    _validar(db, dados, u, checar_equipe=dados.colaborador_id != mov.colaborador_id)
    exigir_mes_aberto(db, mov.data_inicio, u)
    exigir_mes_aberto(db, dados.data_inicio, u)
    valores = dados.model_dump()
    if u.eh_coordenador:
        valores["coordenador_id"] = mov.coordenador_id or u.coordenador_id
    antes = mov.colaborador_id
    for campo, valor in valores.items():
        setattr(mov, campo, valor)
    db.flush()
    recalcular_origens(db, [antes, mov.colaborador_id])
    db.refresh(mov)
    aplicar_movimentacao_no_colaborador(db, mov)
    salvar(db, mov, u, novo=False)
    return serializar(db, mov)


@router.delete("/{mov_id}", status_code=204)
def excluir(mov_id: int, u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    mov = db.get(m.Movimentacao, mov_id)
    if not mov or not _pode_mexer(u, mov):
        raise HTTPException(404, "Movimentação não encontrada.")
    _bloquear_transferencia_aprovada(db, u, mov)
    exigir_mes_aberto(db, mov.data_inicio, u)
    colab_id = mov.colaborador_id
    db.delete(mov)
    db.flush()
    recalcular_origens(db, [colab_id])
    db.commit()
