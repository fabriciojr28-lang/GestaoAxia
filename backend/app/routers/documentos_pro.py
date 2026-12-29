"""Documentos do PRO enviados pelo sistema: arquivamento, avaliação pelo coordenador e contagem automática.

Fluxo: quem lança (equipe interna ou coordenador) envia os arquivos de uma atividade do PRO (APR, PEX, CR,
listas, fórum). Cada arquivo fica "Aguardando avaliação" e o documento passa a "A validar" no registro;
o coordenador do ativo recebe e-mail e uma pendência. Ao aprovar, o documento vira OK no registro — status
documental, aderência e pendências do PRO se recalculam sozinhos. Reprovado, volta a Pendente com o motivo.

O técnico da obra também envia (rotas em tecnico.py, mesma função arquivar), sem nunca excluir: o "não se aplica"
dele também passa pela avaliação, e o PRO novo fica fora da base geral até o coordenador avaliar os documentos e
aprovar o PRO (/novos).
"""
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from .. import pendencias
from ..config import get_config
from ..db import get_db
from ..security import pode_lancar_movimentacao, usuario_atual

router = APIRouter(prefix="/api/pro-documentos", tags=["PRO — documentos"])

TAMANHO_MAXIMO = 25 * 1024 * 1024
EXTENSOES = {".pdf", ".jpg", ".jpeg", ".png", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip"}
CAMPOS = tuple(m.DOCUMENTOS_PRO)


def pasta_arquivos() -> Path:
    """Ao lado do banco (volume /dados na stack): /dados/documentos_pro."""
    pasta = Path(get_config().database_path).resolve().parent / "documentos_pro"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _ativos_do_coordenador(u: m.Usuario):
    return select(m.Ativo.id).where(m.Ativo.coordenador_id == u.coordenador_id)


def _visivel(u: m.Usuario, d: m.DocumentoPRO, db: Session) -> bool:
    if not u.eh_coordenador:
        return True
    ativo = db.get(m.Ativo, d.ativo_id)
    return d.coordenador_id == u.coordenador_id or (ativo is not None and ativo.coordenador_id == u.coordenador_id)


def pode_avaliar(u: m.Usuario, d: m.DocumentoPRO) -> bool:
    """O coordenador responsável avalia; admin e editor também (ex.: coordenador sem login)."""
    return responsavel(u, d.coordenador_id)


def responsavel(u: m.Usuario, coordenador_id: int | None) -> bool:
    if u.perfil in ("admin", "editor"):
        return True
    return u.eh_coordenador and u.coordenador_id is not None and coordenador_id == u.coordenador_id


def serializar(d: m.DocumentoPRO, u: m.Usuario) -> dict:
    return {
        "id": d.id, "registro_pro_id": d.registro_pro_id, "campo": d.campo,
        "documento": m.DOCUMENTOS_PRO.get(d.campo, d.campo), "ativo_id": d.ativo_id, "ativo": d.ativo.nome,
        "coordenador_id": d.coordenador_id, "coordenador": d.coordenador.nome if d.coordenador else "",
        "atividade": d.registro.atividade, "data_registro": d.registro.data, "contratada": d.registro.contratada.nome,
        "data_documento": d.data_documento, "arquivo_nome": d.arquivo_nome, "tamanho": d.tamanho,
        "observacao": d.observacao, "status": d.status, "status_rotulo": m.STATUS_DOCUMENTO_PRO[d.status],
        "enviado_por": d.enviado_por.nome if d.enviado_por else "", "enviado_em": pendencias.utc(d.enviado_em),
        "avaliado_por": d.avaliado_por.nome if d.avaliado_por else "", "avaliado_em": pendencias.utc(d.avaliado_em),
        "comentario_avaliacao": d.comentario_avaliacao, "nao_aplicavel": d.nao_aplicavel,
        "aprovacao_pro": d.registro.aprovacao,
        "pode_avaliar": d.status == "AGUARDANDO" and d.registro.aprovacao != "REPROVADO" and pode_avaliar(u, d),
        "situacao_no_registro": m.SITUACOES_DOC.get(getattr(d.registro, d.campo, ""), ""),
    }


def consulta_documentos():
    """Do mais recente ao mais antigo, com as ligações que o serializar usa."""
    return select(m.DocumentoPRO).options(
        selectinload(m.DocumentoPRO.registro).selectinload(m.RegistroPRO.contratada),
        selectinload(m.DocumentoPRO.ativo), selectinload(m.DocumentoPRO.coordenador),
        selectinload(m.DocumentoPRO.enviado_por), selectinload(m.DocumentoPRO.avaliado_por)
    ).order_by(m.DocumentoPRO.enviado_em.desc(), m.DocumentoPRO.id.desc())


@router.get("")
def listar(status: str = "", ativo_id: int | None = None, registro_pro_id: int | None = None,
           u=Depends(usuario_atual), db: Session = Depends(get_db)):
    # o que ainda aguardava num PRO recusado sai da fila; volta se o técnico corrigir e reenviar o PRO
    recusados = select(m.RegistroPRO.id).where(m.RegistroPRO.aprovacao == "REPROVADO")
    consulta = consulta_documentos().where(or_(m.DocumentoPRO.status != "AGUARDANDO",
                                               m.DocumentoPRO.registro_pro_id.not_in(recusados)))
    if status:
        consulta = consulta.where(m.DocumentoPRO.status == status)
    if ativo_id:
        consulta = consulta.where(m.DocumentoPRO.ativo_id == ativo_id)
    if registro_pro_id:
        consulta = consulta.where(m.DocumentoPRO.registro_pro_id == registro_pro_id)
    if u.eh_coordenador:
        consulta = consulta.where(or_(m.DocumentoPRO.coordenador_id == u.coordenador_id,
                                      m.DocumentoPRO.ativo_id.in_(_ativos_do_coordenador(u))))
    return [serializar(d, u) for d in db.scalars(consulta)]


@router.get("/atividades")
def atividades(ativo_id: int, u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """Atividades do PRO de um ativo, para escolher no formulário de envio."""
    ativo = db.get(m.Ativo, ativo_id)
    if not ativo or (u.eh_coordenador and ativo.coordenador_id != u.coordenador_id):
        raise HTTPException(404, "Ativo não encontrado.")
    regs = db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.ativo_id == ativo_id, m.RegistroPRO.aprovacao == "APROVADO")
                      .order_by(m.RegistroPRO.data.desc(), m.RegistroPRO.id.desc())).all()
    return [{"id": r.id, "data": r.data, "atividade": r.atividade, "contratada": r.contratada.nome,
             "coordenador_id": r.coordenador_id,
             "documentos": {c: getattr(r, c) for c in CAMPOS}, "status_documental": r.status_documental} for r in regs]


@router.get("/contratadas")
def contratadas(_=Depends(usuario_atual), db: Session = Depends(get_db)):
    return [{"id": c.id, "nome": c.nome} for c in db.scalars(select(m.Contratada).order_by(m.Contratada.nome))]


@router.post("", status_code=201)
async def enviar(
    tarefas: BackgroundTasks,
    ativo_id: int = Form(...),
    data_documento: date = Form(...),
    registro_pro_id: int | None = Form(None),
    contratada_id: int | None = Form(None),
    atividade: str = Form(""),
    coordenador_id: int | None = Form(None),
    observacao: str = Form(""),
    nao_aplicaveis: str = Form(""),  # campos marcados como N/A, separados por vírgula
    arquivo_apr: UploadFile | None = File(None),
    arquivo_pex: UploadFile | None = File(None),
    arquivo_cr: UploadFile | None = File(None),
    arquivo_lista_forum: UploadFile | None = File(None),
    arquivo_lista_rpac: UploadFile | None = File(None),
    arquivo_forum_aprovacao: UploadFile | None = File(None),
    u=Depends(pode_lancar_movimentacao), db: Session = Depends(get_db),
):
    ativo = db.get(m.Ativo, ativo_id)
    if not ativo:
        raise HTTPException(422, "Ativo não encontrado.")
    if u.eh_coordenador and ativo.coordenador_id != u.coordenador_id:
        raise HTTPException(403, "Este ativo não é da sua equipe.")
    coord_id = coordenador_id if (coordenador_id and not u.eh_coordenador) else ativo.coordenador_id
    if coord_id and not db.get(m.Coordenador, coord_id):
        raise HTTPException(422, "Coordenador não encontrado.")

    return await arquivar(
        db, tarefas, u, ativo, coord_id, data_documento, registro_pro_id, contratada_id, atividade, observacao, nao_aplicaveis,
        (arquivo_apr, arquivo_pex, arquivo_cr, arquivo_lista_forum, arquivo_lista_rpac, arquivo_forum_aprovacao))


async def arquivar(db: Session, tarefas: BackgroundTasks, u: m.Usuario, ativo: m.Ativo, coord_id: int | None,
                   data_documento: date, registro_pro_id: int | None, contratada_id: int | None, atividade: str,
                   observacao: str, nao_aplicaveis: str, enviados: tuple[UploadFile | None, ...]) -> dict:
    """Envio de documentos (na ordem de CAMPOS), comum à equipe interna/coordenador e ao técnico da obra."""
    tecnico = u.eh_tecnico
    arquivos = {c: a for c, a in zip(CAMPOS, enviados) if a and a.filename}
    na = {c.strip() for c in nao_aplicaveis.split(",") if c.strip() in CAMPOS} - set(arquivos)
    for campo, arq in arquivos.items():
        if Path(arq.filename).suffix.lower() not in EXTENSOES:
            raise HTTPException(422, f"{m.DOCUMENTOS_PRO[campo]}: tipo de arquivo não aceito ({arq.filename}). "
                                     "Use PDF, imagem, Word, Excel, PowerPoint ou ZIP.")
        if (arq.size or 0) > TAMANHO_MAXIMO:
            raise HTTPException(413, f"{m.DOCUMENTOS_PRO[campo]}: arquivo maior que 25 MB.")

    registro = None
    if registro_pro_id:
        registro = db.get(m.RegistroPRO, registro_pro_id)
        if not registro or registro.ativo_id != ativo.id or (registro.aprovacao == "REPROVADO" and not tecnico):
            raise HTTPException(422, "Atividade do PRO não encontrada neste ativo.")
    # o técnico corrige os dados do PRO novo enquanto não foi aprovado (se recusado, volta para a fila)
    corrigindo = tecnico and registro is not None and registro.aprovacao != "APROVADO"
    if not arquivos and not na and not corrigindo:
        raise HTTPException(422, "Anexe ao menos um documento (ou marque o que não se aplica).")
    if registro is None or corrigindo:
        if not contratada_id or not db.get(m.Contratada, contratada_id):
            raise HTTPException(422, "Para uma atividade nova, escolha a contratada.")
        if len(atividade.strip()) < 3:
            raise HTTPException(422, "Descreva a atividade (mínimo 3 caracteres).")
    if tecnico and registro is not None:
        for campo in na:
            if getattr(registro, campo) != "PENDENTE":
                raise HTTPException(422, f"{m.DOCUMENTOS_PRO[campo]}: só um documento pendente pode ser marcado "
                                         "como não se aplica.")

    if registro is None:
        registro = m.RegistroPRO(contratada_id=contratada_id, ativo_id=ativo.id, coordenador_id=coord_id,
                                 data=data_documento, atividade=atividade.strip(), criado_por_id=u.id,
                                 aprovacao="AGUARDANDO" if tecnico else "APROVADO")
        db.add(registro)
        db.flush()
    elif corrigindo:
        registro.contratada_id, registro.atividade, registro.data = contratada_id, atividade.strip(), data_documento
        registro.coordenador_id = coord_id
        registro.aprovacao, registro.decidido_por_id, registro.decidido_em = "AGUARDANDO", None, None
        registro.comentario_decisao = ""
        # o que ainda espera avaliação segue o coordenador atual da obra
        for d in db.scalars(select(m.DocumentoPRO).where(m.DocumentoPRO.registro_pro_id == registro.id,
                                                        m.DocumentoPRO.status == "AGUARDANDO")):
            d.coordenador_id = coord_id

    agora = datetime.now(timezone.utc)
    pasta = pasta_arquivos()
    salvos: list[Path] = []

    def lancar(campo: str, **dados):
        db.add(m.DocumentoPRO(
            registro_pro_id=registro.id, campo=campo, ativo_id=ativo.id, coordenador_id=coord_id,
            data_documento=data_documento, observacao=observacao.strip(), status="AGUARDANDO",
            enviado_por_id=u.id, enviado_em=agora, **dados))
        # nova versão de um documento já OK não tira a evidência atual; o técnico também não mexe no que é N/A
        atual = getattr(registro, campo)
        if atual == "PENDENTE" or (not tecnico and atual != "OK"):
            setattr(registro, campo, "A_VALIDAR")

    try:
        for campo, arq in arquivos.items():
            conteudo = await arq.read()
            if len(conteudo) > TAMANHO_MAXIMO:
                raise HTTPException(413, f"{m.DOCUMENTOS_PRO[campo]}: arquivo maior que 25 MB.")
            if tecnico and not conteudo:
                raise HTTPException(422, f"{m.DOCUMENTOS_PRO[campo]}: o arquivo está vazio.")
            nome_salvo = f"{uuid.uuid4().hex}{Path(arq.filename).suffix.lower()}"
            (pasta / nome_salvo).write_bytes(conteudo)
            salvos.append(pasta / nome_salvo)
            lancar(campo, arquivo_nome=Path(arq.filename).name[:255], arquivo_salvo=nome_salvo,
                   tamanho=len(conteudo), tipo_conteudo=(arq.content_type or "")[:120])
        for campo in na:
            if tecnico:  # sem arquivo; arquivo_salvo é único na tabela, por isso o marcador
                lancar(campo, arquivo_nome="", arquivo_salvo=f"na-{uuid.uuid4().hex}", nao_aplicavel=True)
            else:
                setattr(registro, campo, "NA")
        if not tecnico:
            registro.atualizado_por_id = u.id  # alterado no sistema: a planilha do PRO não desfaz
            if coord_id and not registro.coordenador_id:
                registro.coordenador_id = coord_id
        db.commit()
    except Exception:
        db.rollback()
        for p in salvos:
            p.unlink(missing_ok=True)
        raise

    pendencias.atualizar_agora(db)
    na_a_avaliar = [c for c in CAMPOS if tecnico and c in na]
    if coord_id and (arquivos or na_a_avaliar or corrigindo):
        nomes = ", ".join([m.DOCUMENTOS_PRO[c] for c in arquivos]
                          + [f"{m.DOCUMENTOS_PRO[c]} (não se aplica)" for c in na_a_avaliar])
        em_aprovacao = registro.aprovacao == "AGUARDANDO"
        tarefas.add_task(
            pendencias.notificar_coordenador, coord_id,
            f"PRO {ativo.nome}: " + ("novo PRO para aprovar" if em_aprovacao else "documentos para aprovar"),
            f"{u.nome} enviou {nomes or 'a correção'} da atividade \"{registro.atividade[:150]}\" "
            f"({registro.data:%d/%m/%Y}) do ativo {ativo.nome}. "
            + ("O PRO só entra na base depois da sua aprovação. " if em_aprovacao else "")
            + "Abra Evidências PRO › Documentos para avaliar e aprovar.",
            "pro?visao=documentos", "Avaliar documentos")
    return {"registro_pro_id": registro.id, "enviados": len(arquivos), "nao_aplicaveis": len(na)}


# ---------------------------------------------------------------- PRO novo enviado pelo técnico

def serializar_novo(db: Session, r: m.RegistroPRO, u: m.Usuario) -> dict:
    docs = db.scalars(consulta_documentos().where(m.DocumentoPRO.registro_pro_id == r.id)).all()
    autor = db.get(m.Usuario, r.criado_por_id) if r.criado_por_id else None
    decisor = db.get(m.Usuario, r.decidido_por_id) if r.decidido_por_id else None
    return {
        "id": r.id, "ativo_id": r.ativo_id, "ativo": r.ativo.nome, "coordenador_id": r.coordenador_id,
        "coordenador": r.coordenador.nome if r.coordenador else "", "contratada_id": r.contratada_id,
        "contratada": r.contratada.nome, "data": r.data, "atividade": r.atividade,
        "documentos": {c: getattr(r, c) for c in CAMPOS}, "aprovacao": r.aprovacao,
        "aprovacao_rotulo": m.APROVACAO_PRO[r.aprovacao], "enviado_por": autor.nome if autor else "",
        "enviado_em": pendencias.utc(r.criado_em), "decidido_por": decisor.nome if decisor else "",
        "decidido_em": pendencias.utc(r.decidido_em), "comentario_decisao": r.comentario_decisao,
        "envios": [serializar(d, u) for d in docs], "a_avaliar": sum(d.status == "AGUARDANDO" for d in docs),
        "pode_decidir": r.aprovacao == "AGUARDANDO" and responsavel(u, r.coordenador_id),
    }


@router.get("/novos")
def listar_novos(u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """PROs novos dos técnicos esperando aprovação. O coordenador vê os das próprias obras."""
    consulta = select(m.RegistroPRO).where(m.RegistroPRO.aprovacao == "AGUARDANDO").order_by(m.RegistroPRO.id)
    if u.eh_coordenador:
        consulta = consulta.where(or_(m.RegistroPRO.coordenador_id == u.coordenador_id,
                                      m.RegistroPRO.ativo_id.in_(_ativos_do_coordenador(u))))
    return [serializar_novo(db, r, u) for r in db.scalars(consulta)]


@router.get("/{doc_id}/arquivo")
def baixar(doc_id: int, u=Depends(usuario_atual), db: Session = Depends(get_db)):
    d = db.get(m.DocumentoPRO, doc_id)
    if not d or not _visivel(u, d, db):
        raise HTTPException(404, "Documento não encontrado.")
    return resposta_arquivo(d)


def resposta_arquivo(d: m.DocumentoPRO) -> FileResponse:
    if d.nao_aplicavel:
        raise HTTPException(404, "Este envio é um \"não se aplica\", sem arquivo.")
    caminho = pasta_arquivos() / d.arquivo_salvo
    if not caminho.is_file():
        raise HTTPException(410, "O arquivo não está mais no servidor.")
    return FileResponse(caminho, media_type=d.tipo_conteudo or "application/octet-stream", filename=d.arquivo_nome)


class AvaliacaoIn(BaseModel):
    aprovado: bool
    comentario: str = Field("", max_length=2000)


@router.post("/novos/{registro_id}/decidir")
def decidir_novo(registro_id: int, dados: AvaliacaoIn, u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """Aprovado, o PRO entra na base geral com a situação dos documentos já avaliados. Recusado, volta ao técnico."""
    r = db.get(m.RegistroPRO, registro_id)
    if not r:
        raise HTTPException(404, "PRO não encontrado.")
    if not responsavel(u, r.coordenador_id):
        raise HTTPException(403, "Só o coordenador responsável pelo ativo (ou a equipe interna) aprova este PRO.")
    if r.aprovacao != "AGUARDANDO":
        raise HTTPException(409, "Este PRO já foi decidido.")
    if dados.aprovado:
        if db.scalars(select(m.DocumentoPRO.id).where(m.DocumentoPRO.registro_pro_id == r.id,
                                                       m.DocumentoPRO.status == "AGUARDANDO")).first():
            raise HTTPException(409, "Avalie todos os documentos deste PRO antes de aprovar.")
    elif len(dados.comentario.strip()) < 3:
        raise HTTPException(422, "Explique o motivo da recusa para o técnico corrigir.")
    r.aprovacao = "APROVADO" if dados.aprovado else "REPROVADO"
    r.decidido_por_id, r.decidido_em = u.id, datetime.now(timezone.utc)
    r.comentario_decisao = dados.comentario.strip()
    r.atualizado_por_id = u.id
    db.commit()
    pendencias.atualizar_agora(db)
    return serializar_novo(db, r, u)


@router.post("/{doc_id}/avaliar")
def avaliar(doc_id: int, dados: AvaliacaoIn, u=Depends(usuario_atual), db: Session = Depends(get_db)):
    d = db.scalars(consulta_documentos().where(m.DocumentoPRO.id == doc_id)).first()
    if not d or not _visivel(u, d, db):
        raise HTTPException(404, "Documento não encontrado.")
    if not pode_avaliar(u, d):
        raise HTTPException(403, "Só o coordenador responsável pelo ativo (ou a equipe interna) avalia este documento.")
    if d.status != "AGUARDANDO" or d.registro.aprovacao == "REPROVADO":
        raise HTTPException(409, "Este documento já foi avaliado.")
    if not dados.aprovado and len(dados.comentario.strip()) < 3:
        raise HTTPException(422, "Explique o motivo da reprovação para quem enviou corrigir.")
    d.status = "APROVADO" if dados.aprovado else "REPROVADO"
    d.avaliado_por_id, d.avaliado_em = u.id, datetime.now(timezone.utc)
    d.comentario_avaliacao = dados.comentario.strip()

    registro = d.registro
    outros_aguardando = db.scalars(select(m.DocumentoPRO.id).where(
        m.DocumentoPRO.registro_pro_id == registro.id, m.DocumentoPRO.campo == d.campo,
        m.DocumentoPRO.status == "AGUARDANDO", m.DocumentoPRO.id != d.id)).first()
    if dados.aprovado:
        setattr(registro, d.campo, "NA" if d.nao_aplicavel else "OK")
    elif not outros_aguardando and getattr(registro, d.campo) == "A_VALIDAR":
        setattr(registro, d.campo, "PENDENTE")
    registro.atualizado_por_id = u.id
    db.commit()
    pendencias.atualizar_agora(db)
    db.refresh(d)
    return serializar(d, u)


@router.delete("/{doc_id}", status_code=204)
def excluir(doc_id: int, u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """Quem enviou pode retirar enquanto aguarda; o administrador pode sempre."""
    d = db.get(m.DocumentoPRO, doc_id)
    if not d or not _visivel(u, d, db):
        raise HTTPException(404, "Documento não encontrado.")
    if not (u.perfil == "admin" or (d.enviado_por_id == u.id and d.status == "AGUARDANDO")):
        raise HTTPException(403, "Só quem enviou (enquanto aguarda avaliação) ou o administrador pode excluir.")
    registro = d.registro
    if d.status == "AGUARDANDO" and getattr(registro, d.campo) == "A_VALIDAR":
        resta = db.scalars(select(m.DocumentoPRO.id).where(
            m.DocumentoPRO.registro_pro_id == registro.id, m.DocumentoPRO.campo == d.campo,
            m.DocumentoPRO.status == "AGUARDANDO", m.DocumentoPRO.id != d.id)).first()
        if not resta:
            setattr(registro, d.campo, "PENDENTE")
    arquivo = pasta_arquivos() / d.arquivo_salvo
    db.delete(d)
    db.commit()
    arquivo.unlink(missing_ok=True)
    pendencias.atualizar_agora(db)
