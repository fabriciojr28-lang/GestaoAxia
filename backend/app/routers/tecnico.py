"""Perfil técnico: a obra em que o técnico está mobilizado (somente leitura) e o acesso liberado pelo coordenador.

A obra do técnico é sempre o "ativo atual" do cadastro dele, o mesmo que as movimentações e a Minha equipe
atualizam e que conta como técnico SST do ativo na planilha de ativos. Não há vínculo separado para manter:
mudou a obra do técnico, muda o que ele enxerga.
"""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..escopo import Escopo
from ..auditoria import foto, registrar
from ..schemas import AcessosEmLoteIn, AcessoTecnicoIn, EfetivoIn, MeusDadosIn
from ..security import gerar_hash, pode_lancar_movimentacao, somente_admin, somente_tecnico, usuario_atual

router = APIRouter(prefix="/api", tags=["tecnico"])


def obra_do_tecnico(u: m.Usuario) -> m.Ativo | None:
    c = u.colaborador
    if not c or c.situacao == "DESMOBILIZADO":
        return None
    return c.ativo_atual


@router.get("/minha-obra")
def minha_obra(u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    c = u.colaborador
    a = obra_do_tecnico(u)
    tecnico = {"nome": c.nome if c else u.nome, "funcao": c.funcao if c else "",
               "situacao": c.situacao if c else ""}
    if not a:
        return {"tecnico": tecnico, "ativo": None}

    equipe = db.scalars(select(m.Colaborador).where(
        m.Colaborador.ativo_atual_id == a.id, m.Colaborador.situacao != "DESMOBILIZADO").order_by(m.Colaborador.nome)).all()
    planos = db.scalars(select(m.PlanoAcao).where(m.PlanoAcao.ativo_id == a.id)).all()
    planos = sorted(planos, key=lambda p: (m.ORDEM_STATUS_PLANO.get(p.status, 9), p.data_prazo or date.max, p.id_pa))
    hoje = date.today()
    visitas = db.scalars(select(m.AgendaCoordenador).where(
        m.AgendaCoordenador.ativo_id == a.id, m.AgendaCoordenador.tipo == "VISITA",
        m.AgendaCoordenador.data_fim >= hoje, m.AgendaCoordenador.data_inicio <= hoje + timedelta(days=60),
    ).order_by(m.AgendaCoordenador.data_inicio)).all()

    return {
        "tecnico": tecnico,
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
            "atualizado_em": p.status_editado_em,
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
        } for r in db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.ativo_id == a.id)
                              .order_by(m.RegistroPRO.data.desc()).limit(200))],
    }


@router.put("/minha-obra/efetivo")
def atualizar_efetivo(dados: EfetivoIn, u: m.Usuario = Depends(somente_tecnico), db: Session = Depends(get_db)):
    """O técnico informa o efetivo atual da obra dele (fica no histórico de alterações)."""
    a = obra_do_tecnico(u)
    if not a:
        raise HTTPException(409, "Você não está vinculado a nenhuma obra no momento.")
    antes = foto(a)
    a.efetivo = dados.efetivo
    registrar(db, u, a, antes)
    db.commit()  # atualizado_por_id fica como estava: não mexe na regra coordenador x planilha do registro
    return {"efetivo": a.efetivo}


CAMPOS_MEUS_DADOS = ("nome", "cpf", "matricula", "funcao", "situacao", "data_admissao", "email_corporativo",
                     "telefone_corporativo", "telefone_pessoal", "email_pessoal", "uf_origem", "cidade_origem")


def _meus_dados_out(c: m.Colaborador) -> dict:
    return {campo: getattr(c, campo) for campo in CAMPOS_MEUS_DADOS} | {
        "coordenador": c.coordenador.nome if c.coordenador else "", "obra": c.ativo_atual.nome if c.ativo_atual else ""}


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
