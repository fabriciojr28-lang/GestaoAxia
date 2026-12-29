"""Coordenadores, ativos, contratadas e colaboradores."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .. import models as m
from ..auditoria import foto, registrar as registrar_alteracoes
from ..db import get_db
from ..schemas import (
    AtivosExtrasIn,
    AtivoIn, AtivoOut, ColaboradorIn, ColaboradorOut, ContratadaIn, ContratadaOut,
    CoordenadorIn, CoordenadorOut, MovimentacaoOut,
)
from ..security import editor_ou_lote, interno_ou_lote, pode_atualizar_cadastro, pode_editar, somente_admin, usuario_atual
from ..servicos import aplicar_nome, limpar_ativos_extras, na_equipe, na_equipe_sql, salvar
from ..texto import chave_busca
from .movimentacoes import serializar as serializar_mov

router = APIRouter(prefix="/api", tags=["cadastros"])


def _buscar(db: Session, modelo, obj_id: int, nome: str):
    obj = db.get(modelo, obj_id)
    if not obj:
        raise HTTPException(404, f"{nome} não encontrado(a).")
    return obj


def _excluir(db: Session, obj):
    db.delete(obj)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(409, "Este cadastro está em uso em outros lançamentos e não pode ser excluído. "
                                 "Desative-o ou mescle com outro.")


# ---------------------------------------------------------------- coordenadores

@router.get("/coordenadores", response_model=list[CoordenadorOut])
def listar_coordenadores(_=Depends(usuario_atual), db: Session = Depends(get_db)):
    return db.scalars(select(m.Coordenador).order_by(m.Coordenador.nome)).all()


@router.post("/coordenadores", response_model=CoordenadorOut, status_code=201)
def criar_coordenador(dados: CoordenadorIn, u=Depends(pode_editar), db: Session = Depends(get_db)):
    obj = m.Coordenador(apelido=dados.apelido.strip().upper(), em_atividade=dados.em_atividade, email=dados.email)
    aplicar_nome(obj, dados.nome)
    return salvar(db, obj, u, novo=True)


@router.put("/coordenadores/{obj_id}", response_model=CoordenadorOut)
def atualizar_coordenador(obj_id: int, dados: CoordenadorIn, u=Depends(pode_editar), db: Session = Depends(get_db)):
    obj = _buscar(db, m.Coordenador, obj_id, "Coordenador")
    aplicar_nome(obj, dados.nome)
    obj.apelido, obj.em_atividade = dados.apelido.strip().upper(), dados.em_atividade
    obj.email = dados.email
    return salvar(db, obj, u, novo=False)


@router.delete("/coordenadores/{obj_id}", status_code=204)
def excluir_coordenador(obj_id: int, _=Depends(somente_admin), db: Session = Depends(get_db)):
    _excluir(db, _buscar(db, m.Coordenador, obj_id, "Coordenador"))


# ---------------------------------------------------------------- ativos

@router.get("/ativos", response_model=list[AtivoOut])
def listar_ativos(_=Depends(usuario_atual), db: Session = Depends(get_db)):
    return db.scalars(select(m.Ativo).order_by(m.Ativo.nome)).all()


@router.get("/ativos/meus")
def meus_ativos(coordenador_id: int | None = None, u: m.Usuario = Depends(usuario_atual),
                db: Session = Depends(get_db)):
    """Ativos de um coordenador com o efetivo mobilizado e as pendências abertas de cada um.
    O login de coordenador vê sempre só os próprios; a equipe interna escolhe o coordenador."""
    alvo = u.coordenador_id if u.eh_coordenador else coordenador_id
    if not alvo:
        return []
    return resumo_ativos(db, alvo)


def resumo_ativos(db: Session, coordenador_id: int | None = None) -> list[dict]:
    """Ativos com os técnicos SST mobilizados (equipe da obra, seja de qual cadastro for) e as pendências abertas."""
    consulta = select(m.Ativo).order_by(m.Ativo.nome)
    if coordenador_id:
        consulta = consulta.where(m.Ativo.coordenador_id == coordenador_id)
    ativos = db.scalars(consulta).all()
    ids = [a.id for a in ativos]
    equipe: dict[int, list[int]] = {}  # quem atende mais de um ativo aparece em cada um
    for c in db.scalars(select(m.Colaborador).where(m.Colaborador.situacao != "DESMOBILIZADO")):
        for a in c.ativos_vinculados:
            equipe.setdefault(a.id, []).append(c.id)
    abertas = dict(db.execute(
        select(m.Pendencia.ativo_id, func.count())
        .where(m.Pendencia.ativo_id.in_(ids), m.Pendencia.status == "ABERTA")
        .group_by(m.Pendencia.ativo_id)).all())
    return [{**AtivoOut.model_validate(a).model_dump(mode="json"),
             "colaboradores": len(equipe.get(a.id, [])),
             "colaborador_ids": equipe.get(a.id, []),  # para os totais contarem cada pessoa uma vez só
             "pendencias_abertas": abertas.get(a.id, 0)} for a in ativos]


@router.get("/ativos/resumo")
def ativos_resumo(u=Depends(interno_ou_lote), db: Session = Depends(get_db)):
    """Todos os ativos com técnicos mobilizados e pendências abertas (aba Ativos); no lote, só os do lote."""
    return resumo_ativos(db, u.coordenador_id if u.eh_coordenador else None)


@router.get("/ativos/exportar")
def ativos_exportar(engenharia: str | None = None, coordenador_id: int | None = None, situacao_obra: str | None = None,
                    uf: str | None = None, em_uso: str = "true", q: str | None = None,
                    u=Depends(interno_ou_lote), db: Session = Depends(get_db)):
    """Planilha dos ativos (com os filtros da tela): aba Dashboard, aba Ativos e aba Equipe SST."""
    from ..exportar_ativos import planilha_ativos  # import local: openpyxl só quando exporta
    from fastapi.responses import StreamingResponse
    from datetime import date as _date

    filtros = {"engenharia": engenharia, "coordenador_id": coordenador_id, "situacao_obra": situacao_obra,
               "uf": uf, "em_uso": {"true": True, "false": False}.get(em_uso.lower()), "q": q}  # "todos" = None
    if u.eh_coordenador:
        filtros["coordenador_id"] = u.coordenador_id
    buffer = planilha_ativos(db, resumo_ativos(db, filtros["coordenador_id"] if u.eh_coordenador else None), filtros)
    nome = f"ativos_{_date.today():%Y_%m_%d}.xlsx"
    return StreamingResponse(buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{nome}"'})


CAMPOS_TEXTO_ATIVO = ("codigo", "numero_contrato", "construtora", "gestor_axia", "telefone_gestor_axia",
                      "gestor_fiscalizacao", "telefone_fiscalizacao", "tecnico_sst")
CAMPOS_ATIVO_MESCLA = ("numero", "tipo_engenharia", "uf", "municipio", "coordenador_id", "codigo", "tipo_ativo",
                       "efetivo", "situacao_obra", "situacao_tst", "construtora", "gestor_axia",
                       "telefone_gestor_axia", "gestor_fiscalizacao", "telefone_fiscalizacao", "tecnico_sst",
                       "inicio_obra", "energizacao_prevista", "finalizacao_obra", "observacoes")


def _preencher_ativo(obj: m.Ativo, dados: AtivoIn):
    aplicar_nome(obj, dados.nome)
    obj.numero = dados.numero.strip()
    obj.tipo_engenharia, obj.uf = dados.tipo_engenharia, dados.uf
    obj.municipio = " ".join(dados.municipio.split()).upper()
    obj.coordenador_id, obj.em_uso = dados.coordenador_id, dados.em_uso
    for campo in CAMPOS_TEXTO_ATIVO:
        setattr(obj, campo, " ".join(getattr(dados, campo).split()))
    obj.codigo = obj.codigo.upper()
    obj.tipo_ativo, obj.efetivo = dados.tipo_ativo, dados.efetivo
    obj.situacao_obra, obj.situacao_tst = dados.situacao_obra, dados.situacao_tst
    obj.inicio_obra, obj.energizacao_prevista = dados.inicio_obra, dados.energizacao_prevista
    obj.finalizacao_obra, obj.observacoes = dados.finalizacao_obra, dados.observacoes.strip()


@router.post("/ativos", response_model=AtivoOut, status_code=201)
def criar_ativo(dados: AtivoIn, u=Depends(editor_ou_lote), db: Session = Depends(get_db)):
    if u.eh_coordenador:  # administrador de lote: o ativo novo já nasce no lote
        dados = dados.model_copy(update={"coordenador_id": u.coordenador_id})
    obj = m.Ativo()
    _preencher_ativo(obj, dados)
    return salvar(db, obj, u, novo=True)


@router.get("/ativos/{obj_id}", response_model=AtivoOut)
def obter_ativo(obj_id: int, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Um ativo completo (usado pela correção direto da pendência); coordenador/lote só os seus."""
    obj = _buscar(db, m.Ativo, obj_id, "Ativo")
    if u.eh_coordenador and obj.coordenador_id != u.coordenador_id:
        raise HTTPException(404, "Ativo não encontrado.")
    return obj


@router.put("/ativos/{obj_id}", response_model=AtivoOut)
def atualizar_ativo(obj_id: int, dados: AtivoIn, u: m.Usuario = Depends(pode_atualizar_cadastro),
                    db: Session = Depends(get_db)):
    obj = _buscar(db, m.Ativo, obj_id, "Ativo")
    if u.eh_coordenador:
        if obj.coordenador_id != u.coordenador_id:
            raise HTTPException(404, "Ativo não encontrado.")
        # nome e código ligam o ativo à Matriz; o dono só muda pela equipe interna (o lote pode corrigir nome/código)
        fixos = {"coordenador_id": obj.coordenador_id}
        if not u.eh_gestor_lote:
            fixos |= {"nome": obj.nome, "codigo": obj.codigo}
        dados = dados.model_copy(update=fixos)
    antes = foto(obj)
    _preencher_ativo(obj, dados)
    registrar_alteracoes(db, u, obj, antes)
    return salvar(db, obj, u, novo=False)


@router.delete("/ativos/{obj_id}", status_code=204)
def excluir_ativo(obj_id: int, _=Depends(somente_admin), db: Session = Depends(get_db)):
    _excluir(db, _buscar(db, m.Ativo, obj_id, "Ativo"))


@router.post("/ativos/{origem_id}/mesclar/{destino_id}", response_model=AtivoOut)
def mesclar_ativos(origem_id: int, destino_id: int, _=Depends(somente_admin), db: Session = Depends(get_db)):
    """Junta dois cadastros do mesmo ativo (ex.: 'BOM NOME' e 'SE BOM NOME'):
    tudo que apontava para a origem passa a apontar para o destino e a origem é removida."""
    if origem_id == destino_id:
        raise HTTPException(400, "Escolha dois ativos diferentes.")
    origem = _buscar(db, m.Ativo, origem_id, "Ativo de origem")
    destino = _buscar(db, m.Ativo, destino_id, "Ativo de destino")
    mesclar_ativo(db, origem, destino)
    db.commit()
    db.refresh(destino)
    return destino


def mesclar_ativo(db: Session, origem: m.Ativo, destino: m.Ativo):
    """Passa tudo que aponta para a origem ao destino, completa campos vazios e remove a origem (sem commit)."""
    db.flush()
    # quem já está vinculado aos dois ativos ficaria com o vínculo repetido
    no_destino = select(m.ColaboradorAtivo.colaborador_id).where(m.ColaboradorAtivo.ativo_id == destino.id)
    for v in db.scalars(select(m.ColaboradorAtivo).where(m.ColaboradorAtivo.ativo_id == origem.id,
                                                          m.ColaboradorAtivo.colaborador_id.in_(no_destino))).all():
        db.delete(v)
    db.flush()
    # toda coluna que referencia ativos.id: uma esquecida seria apagada (CASCADE) ou ficaria sem ativo (SET NULL)
    for mapper in m.Base.registry.mappers:
        for coluna in mapper.local_table.columns:
            if any(fk.target_fullname == "ativos.id" for fk in coluna.foreign_keys):
                atributo = mapper.get_property_by_column(coluna).key
                db.execute(update(mapper.class_).where(getattr(mapper.class_, atributo) == origem.id)
                           .values({atributo: destino.id}))
    for campo in CAMPOS_ATIVO_MESCLA:
        if getattr(destino, campo) in (None, "") and getattr(origem, campo) not in (None, ""):
            setattr(destino, campo, getattr(origem, campo))
    db.delete(origem)


# ---------------------------------------------------------------- contratadas

@router.get("/contratadas", response_model=list[ContratadaOut])
def listar_contratadas(_=Depends(interno_ou_lote), db: Session = Depends(get_db)):
    return db.scalars(select(m.Contratada).order_by(m.Contratada.nome)).all()


@router.post("/contratadas", response_model=ContratadaOut, status_code=201)
def criar_contratada(dados: ContratadaIn, u=Depends(editor_ou_lote), db: Session = Depends(get_db)):
    obj = m.Contratada()
    aplicar_nome(obj, dados.nome)
    return salvar(db, obj, u, novo=True)


@router.put("/contratadas/{obj_id}", response_model=ContratadaOut)
def atualizar_contratada(obj_id: int, dados: ContratadaIn, u=Depends(pode_editar), db: Session = Depends(get_db)):
    obj = _buscar(db, m.Contratada, obj_id, "Contratada")
    aplicar_nome(obj, dados.nome)
    return salvar(db, obj, u, novo=False)


@router.delete("/contratadas/{obj_id}", status_code=204)
def excluir_contratada(obj_id: int, _=Depends(somente_admin), db: Session = Depends(get_db)):
    _excluir(db, _buscar(db, m.Contratada, obj_id, "Contratada"))


# ---------------------------------------------------------------- colaboradores

@router.get("/colaboradores", response_model=list[ColaboradorOut])
def listar_colaboradores(
    q: str = "", situacao: str = "", coordenador_id: int | None = None, ativo_id: int | None = None,
    tipo_engenharia: str = "", pendentes: bool = False,
    u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db),
):
    consulta = select(m.Colaborador).order_by(m.Colaborador.nome)
    if u.eh_coordenador:
        consulta = consulta.where(na_equipe_sql(u.coordenador_id))
    if q:
        termo = f"%{chave_busca(q)}%"
        consulta = consulta.where(or_(m.Colaborador.chave.like(termo), m.Colaborador.matricula.like(f"%{q}%"),
                                      m.Colaborador.cpf.like(f"%{q}%")))
    if situacao:
        consulta = consulta.where(m.Colaborador.situacao == situacao)
    if coordenador_id:
        consulta = consulta.where(na_equipe_sql(coordenador_id))
    if tipo_engenharia:
        consulta = consulta.where(m.Colaborador.tipo_engenharia == tipo_engenharia)
    resultado = db.scalars(consulta).all()
    if ativo_id:
        resultado = [c for c in resultado if ativo_id in (c.ativo_atual_id, *(a.id for a in c.ativos_extras))]
    if pendentes:
        resultado = [c for c in resultado if c.pendencias_cadastro]
    return resultado


def _colaborador_visivel(db: Session, obj_id: int, u: m.Usuario) -> m.Colaborador:
    obj = _buscar(db, m.Colaborador, obj_id, "Colaborador")
    if u.eh_coordenador and not na_equipe(obj, u.coordenador_id):
        raise HTTPException(404, "Colaborador não encontrado.")
    return obj


@router.get("/colaboradores/{obj_id}", response_model=ColaboradorOut)
def obter_colaborador(obj_id: int, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return _colaborador_visivel(db, obj_id, u)


@router.get("/colaboradores/{obj_id}/movimentacoes", response_model=list[MovimentacaoOut])
def historico_colaborador(obj_id: int, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    _colaborador_visivel(db, obj_id, u)
    movs = db.scalars(select(m.Movimentacao).where(m.Movimentacao.colaborador_id == obj_id)
                      .order_by(m.Movimentacao.data_inicio.desc(), m.Movimentacao.id.desc())).all()
    return [serializar_mov(db, x) for x in movs]


def _conferir_obra_do_coordenador(db: Session, u: m.Usuario, ativo_id: int | None, atual_id: int | None):
    """Coordenador só põe colaborador em obra dele; obra de outra equipe é pela transferência."""
    if not ativo_id or ativo_id == atual_id:
        return
    ativo = db.get(m.Ativo, ativo_id)
    if ativo is None:
        raise HTTPException(422, "Ativo não encontrado.")
    if ativo.coordenador_id != u.coordenador_id:
        dono = ativo.coordenador.nome if ativo.coordenador else "sem coordenador"
        raise HTTPException(403, f"{ativo.nome} não é um ativo seu ({dono}). "
                                 "Para levar o colaborador para lá, use a transferência entre equipes.")


def _preencher_colaborador(obj: m.Colaborador, dados: ColaboradorIn):
    aplicar_nome(obj, dados.nome)
    for campo, valor in dados.model_dump(exclude={"nome"}).items():
        if isinstance(valor, str):
            valor = valor.strip()
            if campo in ("funcao", "uf_origem", "cidade_origem", "matricula"):
                valor = " ".join(valor.split()).upper()
            if campo.startswith("email"):
                valor = valor.lower()
        setattr(obj, campo, valor)


@router.post("/colaboradores", response_model=ColaboradorOut, status_code=201)
def criar_colaborador(dados: ColaboradorIn, u: m.Usuario = Depends(pode_atualizar_cadastro),
                      db: Session = Depends(get_db)):
    if u.eh_coordenador:
        dados = dados.model_copy(update={"coordenador_id": u.coordenador_id})  # entra na equipe de quem cadastrou
        _conferir_obra_do_coordenador(db, u, dados.ativo_atual_id, None)
    obj = m.Colaborador()
    _preencher_colaborador(obj, dados)
    return salvar(db, obj, u, novo=True)


@router.put("/colaboradores/{obj_id}", response_model=ColaboradorOut)
def atualizar_colaborador(obj_id: int, dados: ColaboradorIn, u: m.Usuario = Depends(pode_atualizar_cadastro),
                          db: Session = Depends(get_db)):
    obj = _colaborador_visivel(db, obj_id, u)
    if u.eh_coordenador:
        if dados.coordenador_id not in (obj.coordenador_id, u.coordenador_id):
            raise HTTPException(403, "Para passar o colaborador a outro coordenador, use a transferência entre equipes.")
        _conferir_obra_do_coordenador(db, u, dados.ativo_atual_id, obj.ativo_atual_id)
    antes = foto(obj)
    _preencher_colaborador(obj, dados)
    limpar_ativos_extras(db, obj)
    registrar_alteracoes(db, u, obj, antes)
    return salvar(db, obj, u, novo=False)


@router.put("/colaboradores/{obj_id}/ativos", response_model=ColaboradorOut)
def vincular_ativos(obj_id: int, dados: AtivosExtrasIn, u: m.Usuario = Depends(pode_atualizar_cadastro),
                    db: Session = Depends(get_db)):
    """Define os ativos adicionais do colaborador (a obra principal não muda). Só ativos da equipe dele; o
    coordenador só mexe nos vínculos com os próprios ativos."""
    obj = _colaborador_visivel(db, obj_id, u)
    if obj.situacao == "DESMOBILIZADO":
        raise HTTPException(409, "Colaborador desmobilizado não pode ser vinculado a ativos.")
    if not obj.ativo_atual:
        raise HTTPException(422, "Defina primeiro o ativo / obra principal no cadastro do colaborador.")
    pedidos = set(dados.ativos_ids) - {obj.ativo_atual_id}
    equipe = {obj.coordenador_id, obj.ativo_atual.coordenador_id} - {None}
    atuais = {v.ativo_id: v for v in obj.vinculos}
    for ativo_id in pedidos - set(atuais):
        ativo = db.get(m.Ativo, ativo_id)
        if ativo is None:
            raise HTTPException(422, "Ativo não encontrado.")
        if u.eh_coordenador:
            _conferir_obra_do_coordenador(db, u, ativo_id, None)
        elif ativo.coordenador_id not in equipe:
            raise HTTPException(422, f"{ativo.nome} não é um ativo da equipe do coordenador deste colaborador.")
    antes = foto(obj)
    for ativo_id, v in atuais.items():
        if ativo_id not in pedidos and (not u.eh_coordenador or v.ativo.coordenador_id == u.coordenador_id):
            obj.vinculos.remove(v)
    for ativo_id in pedidos - set(atuais):
        obj.vinculos.append(m.ColaboradorAtivo(ativo=db.get(m.Ativo, ativo_id), ativo_id=ativo_id))
    registrar_alteracoes(db, u, obj, antes)
    # sem atualizado_por_id: o vínculo não muda a regra "editado no sistema x planilha" do cadastro
    db.commit()
    return obj


@router.delete("/colaboradores/{obj_id}", status_code=204)
def excluir_colaborador(obj_id: int, _=Depends(somente_admin), db: Session = Depends(get_db)):
    obj = _buscar(db, m.Colaborador, obj_id, "Colaborador")
    usos = db.scalar(select(func.count()).select_from(m.Movimentacao).where(m.Movimentacao.colaborador_id == obj_id))
    if usos:
        raise HTTPException(409, f"Colaborador tem {usos} movimentação(ões). Use a situação 'Desmobilizado' em vez de excluir.")
    _excluir(db, obj)
