"""Perfil técnico: a obra em que o técnico está mobilizado (somente leitura) e o acesso liberado pelo coordenador.

A obra principal do técnico é sempre o "ativo atual" do cadastro dele (mais os ativos adicionais, se houver), o mesmo que as movimentações e a Minha equipe
atualizam e que conta como técnico SST do ativo na planilha de ativos. Não há vínculo separado para manter:
mudou a obra do técnico, muda o que ele enxerga.
"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from .. import models as m
from .. import pendencias as pend
from .. import solicitacoes_plano as sp
from .. import novidades as nov
from ..db import get_db
from ..escopo import Escopo
from ..auditoria import foto, registrar
from ..schemas import AcessosEmLoteIn, AcessoTecnicoIn, EfetivoIn, MeusDadosIn, NovidadeVistaIn
from ..security import gerar_hash, pode_lancar_movimentacao, somente_admin, somente_tecnico, usuario_atual

from . import documentos_pro as docs_pro

router = APIRouter(prefix="/api", tags=["tecnico"])


def obras_do_tecnico(u: m.Usuario) -> list[m.Ativo]:
    """A obra principal primeiro, depois os ativos adicionais vinculados pelo coordenador."""
    return u.colaborador.ativos_vinculados if u.colaborador else []


def obra_do_tecnico(u: m.Usuario, ativo_id: int | None = None) -> m.Ativo | None:
    """A obra pedida, se for uma das dele; sem pedir nenhuma, a principal."""
    obras = obras_do_tecnico(u)
    if ativo_id is None:
        return obras[0] if obras else None
    return next((a for a in obras if a.id == ativo_id), None)


@router.get("/minha-obra")
def minha_obra(ativo_id: int | None = None, u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    c = u.colaborador
    a = obra_do_tecnico(u, ativo_id) or obra_do_tecnico(u)  # vínculo retirado com a tela aberta: volta à principal
    tecnico = {"nome": c.nome if c else u.nome, "funcao": c.funcao if c else "",
               "situacao": c.situacao if c else ""}
    if not a:
        return {"tecnico": tecnico, "obras": [], "ativo": None}

    equipe = [e for e in db.scalars(select(m.Colaborador).where(m.Colaborador.situacao != "DESMOBILIZADO", or_(
        m.Colaborador.ativo_atual_id == a.id,
        m.Colaborador.id.in_(select(m.ColaboradorAtivo.colaborador_id).where(m.ColaboradorAtivo.ativo_id == a.id))))
        .order_by(m.Colaborador.nome)) if a in e.ativos_vinculados]
    planos = db.scalars(select(m.PlanoAcao).where(m.PlanoAcao.ativo_id == a.id)).all()
    planos = sorted(planos, key=lambda p: (m.ORDEM_STATUS_PLANO.get(p.status, 9), p.data_prazo or date.max, p.id_pa))
    solicitacoes = sp.ultimas_por_plano(db, (p.id for p in planos))
    hoje = date.today()
    visitas = db.scalars(select(m.AgendaCoordenador).where(
        m.AgendaCoordenador.ativo_id == a.id, m.AgendaCoordenador.tipo == "VISITA",
        m.AgendaCoordenador.data_fim >= hoje, m.AgendaCoordenador.data_inicio <= hoje + timedelta(days=60),
    ).order_by(m.AgendaCoordenador.data_inicio)).all()

    registros_pro = db.scalars(select(m.RegistroPRO).where(
        m.RegistroPRO.ativo_id == a.id, m.RegistroPRO.aprovacao == "APROVADO")
        .order_by(m.RegistroPRO.data.desc()).limit(200)).all()
    envios_pro: dict[int, list[dict]] = {}
    for d in db.scalars(docs_pro.consulta_documentos().where(
            m.DocumentoPRO.registro_pro_id.in_([r.id for r in registros_pro]))):
        envios_pro.setdefault(d.registro_pro_id, []).append(docs_pro.serializar(d, u))
    pro_novos = db.scalars(select(m.RegistroPRO).where(
        m.RegistroPRO.ativo_id == a.id, m.RegistroPRO.aprovacao != "APROVADO").order_by(m.RegistroPRO.id.desc())).all()

    return {
        "tecnico": tecnico,
        "obras": [{"id": x.id, "nome": x.nome, "principal": x.id == c.ativo_atual_id} for x in obras_do_tecnico(u)],
        "ativo": {
            "id": a.id, "nome": a.nome, "numero_contrato": a.numero_contrato,
            "tipo_engenharia": a.tipo_engenharia, "municipio": a.municipio, "uf": a.uf,
            "situacao_obra": a.situacao_obra, "construtora": a.construtora, "efetivo": a.efetivo,
            "gestor_axia": a.gestor_axia, "telefone_gestor_axia": a.telefone_gestor_axia,
            "gestor_fiscalizacao": a.gestor_fiscalizacao, "telefone_fiscalizacao": a.telefone_fiscalizacao,
            "inicio_obra": a.inicio_obra, "energizacao_prevista": a.energizacao_prevista,
            "finalizacao_obra": a.finalizacao_obra, "observacoes": a.observacoes,
            "coordenador": {"nome": a.coordenador.nome, "email": a.coordenador.email} if a.coordenador else None,
        },
        "equipe": [{"id": e.id, "nome": e.nome, "funcao": e.funcao, "situacao": e.situacao} for e in equipe],
        "planos": [{
            "id": p.id, "id_pa": p.id_pa, "data_registro": p.data_registro, "descricao": p.descricao,
            "plano": p.plano, "requisito": p.requisito, "tema": p.tema, "area_avaliada": p.area_avaliada,
            "contratada": p.contratada, "executor": p.executor,
            "criticidade": m.CRITICIDADES_PLANO.get(p.criticidade, ""),
            "data_prazo": p.data_prazo, "data_finalizado": p.data_finalizado, "status": p.status,
            "status_rotulo": m.STATUS_PLANO.get(p.status, p.status),
            "andamento": p.andamento, "origem": p.origem, "verificador": p.verificador,
            "responsaveis_copia": p.responsaveis_copia,
            "fora_do_prazo": p.status != "CONCLUIDO" and bool(p.data_prazo) and p.data_prazo < hoje,
            "dias_atraso": (hoje - p.data_prazo).days if p.status != "CONCLUIDO" and p.data_prazo and p.data_prazo < hoje else 0,
            "atualizado_em": p.status_editado_em, "data_conclusao": p.data_conclusao,
            "solicitacao": sp.serializar(solicitacoes[p.id]) if p.id in solicitacoes else None,
        } for p in planos],
        "visitas": [{"data_inicio": v.data_inicio, "data_fim": v.data_fim, "observacoes": v.observacoes} for v in visitas],
        "pendencias": [{
            "id": p.id, "titulo": p.titulo, "descricao": p.descricao,
            "categoria": m.CATEGORIAS_PENDENCIA.get(p.categoria, p.categoria), "prazo": p.prazo,
            "aberta_em": p.aberta_em, "vencida": bool(p.prazo and p.prazo < hoje),
            "colaborador": p.colaborador.nome if p.colaborador else "",
        } for p in db.scalars(select(m.Pendencia).where(m.Pendencia.ativo_id == a.id, m.Pendencia.status == "ABERTA")
                              .order_by(m.Pendencia.prazo.is_(None), m.Pendencia.prazo, m.Pendencia.aberta_em))],
        "pendencias_resolvidas_90d": db.scalar(select(func.count()).select_from(m.Pendencia).where(
            m.Pendencia.ativo_id == a.id, m.Pendencia.status != "ABERTA",
            m.Pendencia.resolvida_em >= datetime.now(timezone.utc) - timedelta(days=90))) or 0,
        "pro": [{
            "id": r.id, "data": r.data, "atividade": r.atividade, "contratada": r.contratada.nome if r.contratada else "",
            "documentos": {campo: getattr(r, campo) for campo in m.DOCUMENTOS_PRO},
            "status_documental": r.status_documental, "documentos_em_aberto": r.documentos_em_aberto,
            "prazo": r.prazo, "prazo_vencido": r.prazo_vencido, "proxima_acao": r.proxima_acao,
            "responsavel_acao": r.responsavel_acao, "aderencia": r.aderencia, "observacao": r.observacao,
            "envios": envios_pro.get(r.id, []),
        } for r in registros_pro],
        # fora da base (e das contas acima) até o coordenador aprovar
        "pro_novos": [docs_pro.serializar_novo(db, r, u) for r in pro_novos],
    }


@router.put("/minha-obra/efetivo")
def atualizar_efetivo(dados: EfetivoIn, ativo_id: int | None = None, u: m.Usuario = Depends(somente_tecnico),
                      db: Session = Depends(get_db)):
    """O técnico informa o efetivo atual da obra dele (fica no histórico de alterações)."""
    a = obra_do_tecnico(u, ativo_id)
    if not a:
        raise HTTPException(409, "Você não está vinculado a nenhuma obra no momento.")
    antes = foto(a)
    a.efetivo = dados.efetivo
    registrar(db, u, a, antes)
    db.commit()  # atualizado_por_id fica como estava: não mexe na regra coordenador x planilha do registro
    return {"efetivo": a.efetivo}


@router.get("/minha-obra/novidades")
def listar_novidades(u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    """O que chegou em todas as obras do técnico e ele ainda não abriu (avisos nas abas e no menu)."""
    gerado_em = datetime.now(timezone.utc)  # antes de consultar: o que entrar durante a consulta continua novo
    return {"gerado_em": gerado_em, "itens": nov.do_tecnico(db, u, obras_do_tecnico(u))}


@router.post("/minha-obra/novidades/visto", status_code=204)
def marcar_novidades_vistas(dados: NovidadeVistaIn, u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    if not obra_do_tecnico(u, dados.ativo_id):
        raise HTTPException(404, "Ativo não encontrado entre as suas obras.")
    nov.marcar_visto(db, u, dados.ativo_id, dados.aba, dados.ate)
    db.commit()


CAMPOS_MEUS_DADOS = ("nome", "cpf", "matricula", "funcao", "situacao", "data_admissao", "email_corporativo",
                     "telefone_corporativo", "telefone_pessoal", "email_pessoal", "uf_origem", "cidade_origem")


def _meus_dados_out(c: m.Colaborador) -> dict:
    return {campo: getattr(c, campo) for campo in CAMPOS_MEUS_DADOS} | {
        "coordenador": c.coordenador.nome if c.coordenador else "", "obra": c.ativo_atual.nome if c.ativo_atual else "",
        "outras_obras": c.nomes_ativos_extras}


@router.get("/meus-dados")
def meus_dados(u: m.Usuario = Depends(somente_tecnico)):
    if not u.colaborador:
        raise HTTPException(404, "Seu login não está ligado a um cadastro de colaborador.")
    return _meus_dados_out(u.colaborador)


@router.put("/meus-dados")
def atualizar_meus_dados(dados: MeusDadosIn, u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    c = u.colaborador
    if not c:
        raise HTTPException(404, "Seu login não está ligado a um cadastro de colaborador.")
    antes = foto(c)
    c.telefone_corporativo = dados.telefone_corporativo.strip()
    c.telefone_pessoal = dados.telefone_pessoal.strip()
    c.email_pessoal = dados.email_pessoal
    c.uf_origem = " ".join(dados.uf_origem.split()).upper()
    c.cidade_origem = " ".join(dados.cidade_origem.split()).upper()
    registrar(db, u, c, antes)
    db.commit()
    return _meus_dados_out(c)


# ---------------------------------------------------------------- plano de ação: atualização pelo técnico

def _plano_da_obra(db: Session, u: m.Usuario, plano_id: int) -> m.PlanoAcao:
    p = db.get(m.PlanoAcao, plano_id)
    if not p or p.ativo_id is None or not obra_do_tecnico(u, p.ativo_id):
        raise HTTPException(404, "Plano de ação não encontrado na sua obra.")
    return p


@router.post("/minha-obra/planos/{plano_id}/solicitacao", status_code=201)
async def solicitar_status_plano(
    plano_id: int, tarefas: BackgroundTasks,
    status: str = Form(...), data_conclusao: date | None = Form(None), andamento: str = Form("", max_length=4000),
    print_obrasoft: UploadFile | None = File(None),
    u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db),
):
    """O técnico propõe o novo status do plano. Só vale depois que o coordenador aprova.
    Para concluir: data de conclusão e print da tela do Obrasoft obrigatórios."""
    p = _plano_da_obra(db, u, plano_id)
    if status not in sp.STATUS_DO_TECNICO:
        raise HTTPException(422, "Status inválido.")
    andamento = andamento.strip()
    pendente = sp.pendente_do_plano(db, p.id)
    if pendente and pendente.solicitante_id != u.id:
        raise HTTPException(409, f"{pendente.solicitante_nome} já enviou uma atualização deste plano, "
                                 "que aguarda o coordenador. Espere a decisão para enviar outra.")
    arquivo = print_obrasoft if print_obrasoft and print_obrasoft.filename else None
    if status == "CONCLUIDO":
        if not data_conclusao:
            raise HTTPException(422, "Informe a data da conclusão do plano de ação.")
        if data_conclusao > date.today():
            raise HTTPException(422, "A data da conclusão não pode ser no futuro.")
        if p.data_registro and data_conclusao < p.data_registro:
            raise HTTPException(422, "A data da conclusão é anterior ao registro do plano.")
        if not arquivo and not (pendente and pendente.print_salvo):
            raise HTTPException(422, "Anexe o print da tela do Obrasoft com o plano concluído.")
    else:
        data_conclusao = None
        if status == p.status and not andamento and not arquivo:
            raise HTTPException(422, "Nada mudou: escolha outro status ou escreva o andamento.")

    conteudo, extensao = b"", ""
    if arquivo:
        extensao = Path(arquivo.filename).suffix.lower()
        if extensao not in sp.EXTENSOES_PRINT:
            raise HTTPException(422, "O print precisa ser uma imagem (PNG, JPG ou WEBP).")
        conteudo = await arquivo.read()
        if len(conteudo) > sp.TAMANHO_MAXIMO_PRINT:
            raise HTTPException(413, "O print passou de 10 MB. Recorte a imagem ou salve em JPG.")
        if not conteudo:
            raise HTTPException(422, "O arquivo do print está vazio.")

    s = pendente or m.SolicitacaoPlano(plano_id=p.id, solicitante_id=u.id, situacao="PENDENTE")
    print_antigo = s.print_salvo if arquivo else ""
    s.ativo_id = p.ativo_id
    s.coordenador_id = p.ativo.coordenador_id if p.ativo else None
    s.solicitante_nome = u.colaborador.nome if u.colaborador else u.nome
    s.status_proposto, s.data_conclusao, s.andamento = status, data_conclusao, andamento
    s.criada_em = datetime.now(timezone.utc)
    if arquivo:
        s.print_salvo = f"{uuid.uuid4().hex}{extensao}"
        s.print_nome = Path(arquivo.filename).name[:255]
        s.print_tipo = sp.EXTENSOES_PRINT[extensao]
        s.print_tamanho = len(conteudo)
        (sp.pasta_prints() / s.print_salvo).write_bytes(conteudo)
    if pendente is None:
        db.add(s)
    try:
        db.commit()
    except Exception:
        db.rollback()
        if arquivo:
            (sp.pasta_prints() / s.print_salvo).unlink(missing_ok=True)
        raise
    if print_antigo:
        (sp.pasta_prints() / print_antigo).unlink(missing_ok=True)
    db.refresh(s)
    pend.atualizar_agora(db)
    if s.coordenador_id:
        tarefas.add_task(
            pend.notificar_coordenador, s.coordenador_id, f"Plano de ação {p.id_pa}: atualização para aprovar",
            f"{s.solicitante_nome} (técnico da obra {p.ativo.nome}) informou o plano de ação {p.id_pa} como "
            f"{m.STATUS_PLANO[status]}"
            + (f", concluído em {data_conclusao:%d/%m/%Y}" if data_conclusao else "")
            + ". Abra Plano de Ação para conferir" + (" o print do Obrasoft" if s.print_salvo else "")
            + " e aprovar ou recusar.", "plano-acao", "Abrir Plano de Ação")
    return sp.serializar(s)


@router.delete("/minha-obra/planos/{plano_id}/solicitacao", status_code=204)
def cancelar_solicitacao_plano(plano_id: int, u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    p = _plano_da_obra(db, u, plano_id)
    s = sp.pendente_do_plano(db, p.id)
    if not s or s.solicitante_id != u.id:
        raise HTTPException(404, "Você não tem atualização aguardando aprovação neste plano.")
    s.situacao = "CANCELADA"
    s.decidida_em = datetime.now(timezone.utc)
    db.commit()
    pend.atualizar_agora(db)


@router.get("/solicitacoes-plano/{solicitacao_id}/print")
def ver_print(solicitacao_id: int, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """O print do Obrasoft: para o técnico que enviou (e os da mesma obra), o coordenador do ativo e a equipe interna."""
    s = db.get(m.SolicitacaoPlano, solicitacao_id)
    if not s or not s.print_salvo or not sp.pode_ver(db, u, s):
        raise HTTPException(404, "Print não encontrado.")
    caminho = sp.pasta_prints() / s.print_salvo
    if not caminho.is_file():
        raise HTTPException(410, "O arquivo do print não está mais no servidor.")
    return FileResponse(caminho, media_type=s.print_tipo or "image/png", filename=s.print_nome or caminho.name)


# ---------------------------------------------------------------- PRO: envio pelo técnico (sem exclusão)

@router.get("/minha-obra/pro/contratadas")
def contratadas_pro(_: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    return [{"id": c.id, "nome": c.nome} for c in db.scalars(select(m.Contratada).order_by(m.Contratada.nome))]


@router.post("/minha-obra/pro", status_code=201)
async def enviar_pro(
    tarefas: BackgroundTasks,
    data_documento: date = Form(...),
    ativo_id: int | None = Form(None),
    registro_pro_id: int | None = Form(None),
    contratada_id: int | None = Form(None),
    atividade: str = Form("", max_length=4000),
    observacao: str = Form("", max_length=2000),
    nao_aplicaveis: str = Form(""),
    arquivo_apr: UploadFile | None = File(None),
    arquivo_pex: UploadFile | None = File(None),
    arquivo_cr: UploadFile | None = File(None),
    arquivo_lista_forum: UploadFile | None = File(None),
    arquivo_lista_rpac: UploadFile | None = File(None),
    arquivo_forum_aprovacao: UploadFile | None = File(None),
    u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db),
):
    """PRO novo da obra do técnico, ou documentos de um PRO que já existe nela. Nada vale sem o coordenador aprovar."""
    a = obra_do_tecnico(u, ativo_id)
    if not a:
        raise HTTPException(409, "Você não está vinculado a esta obra no momento.")
    if data_documento > date.today():
        raise HTTPException(422, "A data não pode ser no futuro.")
    return await docs_pro.arquivar(
        db, tarefas, u, a, a.coordenador_id, data_documento, registro_pro_id, contratada_id, atividade, observacao,
        nao_aplicaveis,
        (arquivo_apr, arquivo_pex, arquivo_cr, arquivo_lista_forum, arquivo_lista_rpac, arquivo_forum_aprovacao))


@router.get("/minha-obra/pro/documentos/{doc_id}/arquivo")
def baixar_documento_pro(doc_id: int, u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    d = db.get(m.DocumentoPRO, doc_id)
    if not d or not obra_do_tecnico(u, d.registro.ativo_id):
        raise HTTPException(404, "Documento não encontrado na sua obra.")
    return docs_pro.resposta_arquivo(d)


# ---------------------------------------------------------------- histórico de alterações

@router.get("/alteracoes")
def listar_alteracoes(entidade: str | None = None, entidade_id: int | None = None, perfil: str | None = None,
                      limite: int = 500, u: m.Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Quem alterou o quê. Técnico: só as próprias alterações. Coordenador/lote: ativos e colaboradores da equipe.
    Equipe interna: tudo."""
    consulta = select(m.Alteracao).order_by(m.Alteracao.em.desc(), m.Alteracao.id.desc())
    if entidade:
        consulta = consulta.where(m.Alteracao.entidade == entidade)
    if entidade_id:
        consulta = consulta.where(m.Alteracao.entidade_id == entidade_id)
    if perfil:
        consulta = consulta.where(m.Alteracao.perfil == perfil)
    if u.eh_tecnico:
        consulta = consulta.where(m.Alteracao.usuario_id == u.id)
    elif u.eh_coordenador:
        escopo = Escopo(db, u)
        consulta = consulta.where(or_(
            and_(m.Alteracao.entidade == "ativo", m.Alteracao.entidade_id.in_(escopo.ativos or {0})),
            and_(m.Alteracao.entidade == "colaborador", m.Alteracao.entidade_id.in_(escopo.colaboradores or {0}))))
    linhas = db.scalars(consulta.limit(max(1, min(limite, 2000)))).all()
    # o SQLite devolve a data sem fuso; ela foi gravada em UTC: marca o fuso para a tela mostrar a hora local
    return [{"id": x.id, "em": x.em if x.em.tzinfo else x.em.replace(tzinfo=timezone.utc), "usuario": x.usuario_nome, "perfil": x.perfil, "entidade": x.entidade,
             "entidade_id": x.entidade_id, "entidade_nome": x.entidade_nome, "campo": x.campo_rotulo or x.campo,
             "valor_antigo": x.valor_antigo, "valor_novo": x.valor_novo} for x in linhas]


# ---------------------------------------------------------------- acesso liberado pelo coordenador

def _colaborador_da_equipe(db: Session, u: m.Usuario, colaborador_id: int) -> m.Colaborador:
    c = db.get(m.Colaborador, colaborador_id)
    if not c or not Escopo(db, u).ok(colaborador_id=c.id):
        raise HTTPException(404, "Colaborador não encontrado na sua equipe.")
    return c


def _login_do_colaborador(db: Session, colaborador_id: int) -> m.Usuario | None:
    return db.scalar(select(m.Usuario).where(m.Usuario.colaborador_id == colaborador_id, m.Usuario.perfil == "tecnico"))


def _acesso_out(usuario: m.Usuario) -> dict:
    return {"colaborador_id": usuario.colaborador_id, "usuario_id": usuario.id, "email": usuario.email,
            "liberado": usuario.ativo, "ultimo_acesso": usuario.ultimo_acesso}


@router.get("/acessos-tecnicos")
def listar_acessos(u: m.Usuario = Depends(pode_lancar_movimentacao), db: Session = Depends(get_db)):
    """Logins de técnico dos colaboradores que este usuário enxerga."""
    escopo = Escopo(db, u)
    logins = db.scalars(select(m.Usuario).where(m.Usuario.perfil == "tecnico", m.Usuario.colaborador_id.is_not(None))).all()
    return [_acesso_out(x) for x in logins if escopo.ok(colaborador_id=x.colaborador_id)]


@router.post("/acessos-tecnicos/em-lote")
def criar_acessos_em_lote(dados: AcessosEmLoteIn, _: m.Usuario = Depends(somente_admin), db: Session = Depends(get_db)):
    """Um login de técnico para cada colaborador mobilizado com e-mail corporativo (vindo do EFETIVO),
    todos com a senha padrão informada e a troca pedida no primeiro acesso. simular=True só mostra o que faria."""
    colaboradores = db.scalars(select(m.Colaborador).where(m.Colaborador.situacao == "MOBILIZADO")
                               .order_by(m.Colaborador.nome)).all()
    com_login = set(db.scalars(select(m.Usuario.colaborador_id).where(
        m.Usuario.perfil == "tecnico", m.Usuario.colaborador_id.is_not(None))))
    emails_usados = {e.lower() for e in db.scalars(select(m.Usuario.email))}
    criados, ja_tinham, sem_email, email_em_uso = [], [], [], []
    senha_hash = None
    for c in colaboradores:
        email = (c.email_corporativo or "").strip().lower()
        if c.id in com_login:
            ja_tinham.append(c.nome)
        elif not email or "@" not in email or "," in email or ";" in email or " " in email:
            sem_email.append(c.nome)
        elif email in emails_usados:
            email_em_uso.append(f"{c.nome} ({email})")
        else:
            emails_usados.add(email)
            criados.append(f"{c.nome} ({email})")
            if not dados.simular:
                senha_hash = senha_hash or gerar_hash(dados.senha)
                db.add(m.Usuario(email=email, nome=c.nome, perfil="tecnico", colaborador_id=c.id, ativo=True,
                                 senha_hash=senha_hash, trocar_senha=True))
    if not dados.simular:
        db.commit()
    return {"simulacao": dados.simular, "criados": criados, "ja_tinham": ja_tinham,
            "sem_email": sem_email, "email_em_uso": email_em_uso}


@router.put("/acessos-tecnicos/{colaborador_id}")
def liberar_acesso(colaborador_id: int, dados: AcessoTecnicoIn, u: m.Usuario = Depends(pode_lancar_movimentacao),
                   db: Session = Depends(get_db)):
    """Cria (ou atualiza e libera de novo) o login de técnico do colaborador."""
    c = _colaborador_da_equipe(db, u, colaborador_id)
    login = _login_do_colaborador(db, c.id)
    email = dados.email.lower()
    outro = db.scalar(select(m.Usuario).where(m.Usuario.email == email))
    if outro and (not login or outro.id != login.id):
        raise HTTPException(409, "Já existe um login com esse e-mail.")
    if login is None:
        if not dados.senha:
            raise HTTPException(422, "Informe uma senha inicial (mínimo 8 caracteres).")
        login = m.Usuario(email=email, nome=c.nome, perfil="tecnico", colaborador_id=c.id, ativo=True,
                          senha_hash=gerar_hash(dados.senha), trocar_senha=True)
        db.add(login)
    else:
        login.email, login.nome, login.ativo = email, c.nome, True
        if dados.senha:
            login.senha_hash = gerar_hash(dados.senha)
            login.trocar_senha = True
    db.commit()
    db.refresh(login)
    return _acesso_out(login)


@router.delete("/acessos-tecnicos/{colaborador_id}", status_code=204)
def bloquear_acesso(colaborador_id: int, u: m.Usuario = Depends(pode_lancar_movimentacao),
                    db: Session = Depends(get_db)):
    c = _colaborador_da_equipe(db, u, colaborador_id)
    login = _login_do_colaborador(db, c.id)
    if not login:
        raise HTTPException(404, "Esse colaborador não tem login.")
    login.ativo = False
    db.commit()
