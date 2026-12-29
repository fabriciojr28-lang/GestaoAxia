"""Pendências: regras automáticas e aviso por e-mail ao coordenador responsável.

Ciclo (executar_ciclo), rodado de tempos em tempos pelo main.py (PENDENCIAS_VERIFICAR_MINUTOS):
  1. atualizar_pendencias: confere as regras abaixo; abre o que surgiu, fecha o que foi corrigido.
  2. enviar_avisos: cada coordenador com pendência NOVA recebe um e-mail com todas as suas
     pendências em aberto; enquanto houver alguma, recebe um lembrete a cada EMAIL_LEMBRETE_DIAS.
"""
import html
import logging
import smtplib
import ssl
import threading
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .config import Config, get_config
from .db import SessionLocal

log = logging.getLogger("gestaoaxia.pendencias")
_trava = threading.Lock()  # verificação automática e botão "verificar agora" nunca rodam juntos

TEXTO_RESOLVIDA = "Resolvida automaticamente: a situação foi corrigida no sistema."


def _br(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else ""


def utc(d: datetime | None) -> datetime | None:
    """O SQLite devolve as datas sem fuso; elas são gravadas em UTC."""
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


# ---------------------------------------------------------------- regras

def _achados(db: Session) -> dict[str, dict]:
    """Tudo que hoje é pendência, indexado por uma chave estável."""
    achados: dict[str, dict] = {}

    def add(chave, categoria, titulo, descricao, coordenador_id, **ligacoes):
        achados[chave] = {"categoria": categoria, "titulo": titulo[:200], "descricao": descricao,
                          "coordenador_id": coordenador_id, "ativo_id": ligacoes.get("ativo_id"),
                          "colaborador_id": ligacoes.get("colaborador_id"),
                          "registro_pro_id": ligacoes.get("registro_pro_id"), "prazo": ligacoes.get("prazo")}

    ativos = list(db.scalars(select(m.Ativo)))
    matriz_em_uso = any(a.codigo for a in ativos)  # só cobra a Matriz depois que ela foi importada
    for a in ativos:
        if not a.em_uso:
            continue
        if matriz_em_uso and not a.codigo:
            add(f"ativo-fora-matriz:{a.id}", "ATIVO_FORA_MATRIZ", f"{a.nome}: fora da Matriz de ativos",
                "Este ativo não está na planilha Gestao Ativos. Confirme se é o mesmo de outro cadastro "
                "(use Mesclar em Ativos), inclua-o na Matriz ou marque-o como fora de uso.",
                a.coordenador_id, ativo_id=a.id)
        if a.inicio_obra:
            erros = []
            if a.energizacao_prevista and a.energizacao_prevista < a.inicio_obra:
                erros.append(f"energização prevista {_br(a.energizacao_prevista)}")
            if a.finalizacao_obra and a.finalizacao_obra < a.inicio_obra:
                erros.append(f"finalização {_br(a.finalizacao_obra)}")
            if erros:
                add(f"ativo-datas:{a.id}", "ATIVO_DATAS", f"{a.nome}: datas da obra inconsistentes",
                    f"{' e '.join(erros).capitalize()} antes do início da obra ({_br(a.inicio_obra)}). "
                    "Corrija na Matriz (Gestao Ativos) ou no cadastro do ativo.", a.coordenador_id, ativo_id=a.id)
        if a.codigo and not a.municipio:
            add(f"ativo-sem-cidade:{a.id}", "ATIVO_SEM_CIDADE", f"{a.nome}: sem cidade de apoio",
                f"O registro {a.codigo} está sem cidade de apoio na Matriz.", a.coordenador_id, ativo_id=a.id)
        if not a.coordenador_id:
            add(f"ativo-sem-coordenador:{a.id}", "ATIVO_SEM_COORDENADOR", f"{a.nome}: sem coordenador técnico",
                "Defina o coordenador (engenheiro SST) responsável por este ativo.", None, ativo_id=a.id)

    for c in db.scalars(select(m.Colaborador).where(m.Colaborador.situacao != "DESMOBILIZADO")):
        faltando = c.pendencias_cadastro
        if faltando:
            add(f"colaborador-cadastro:{c.id}", "COLABORADOR_CADASTRO", f"{c.nome}: cadastro incompleto",
                f"Falta: {', '.join(faltando)}.", c.coordenador_id, colaborador_id=c.id, ativo_id=c.ativo_atual_id)

    for p in db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.aprovacao == "APROVADO")):
        docs = p.documentos_em_aberto
        if docs:
            partes = [f"Documentos em aberto: {', '.join(docs)}.", f"Atividade: {p.atividade[:200]}"]
            if p.proxima_acao:
                partes.append(f"Próxima ação: {p.proxima_acao}"
                              + (f" ({p.responsavel_acao})" if p.responsavel_acao else ""))
            add(f"pro-documentos:{p.id}", "PRO_DOCUMENTOS", f"PRO {p.ativo.nome} de {_br(p.data)}: documentação em aberto",
                " ".join(partes), p.coordenador_id, ativo_id=p.ativo_id, registro_pro_id=p.id, prazo=p.prazo)

    # documentos enviados pelo sistema aguardando o coordenador aprovar (um aviso por atividade)
    aguardando: dict[int, list[m.DocumentoPRO]] = {}
    for d in db.scalars(select(m.DocumentoPRO).where(m.DocumentoPRO.status == "AGUARDANDO")):
        if d.registro.aprovacao == "APROVADO":  # os de PRO novo vão na pendência do próprio PRO, abaixo
            aguardando.setdefault(d.registro_pro_id, []).append(d)
    for reg_id, docs in aguardando.items():
        d = docs[0]
        nomes = ", ".join(sorted({m.DOCUMENTOS_PRO.get(x.campo, x.campo) for x in docs}))
        add(f"pro-aprovar:{reg_id}", "PRO_APROVAR", f"Aprovar documentos do PRO {d.ativo.nome} de {_br(d.registro.data)}",
            f"Aguardando sua avaliação: {nomes}. Atividade: {d.registro.atividade[:200]}. "
            "Abra Evidências PRO › Documentos para ver os arquivos e aprovar ou reprovar.",
            d.coordenador_id, ativo_id=d.ativo_id, registro_pro_id=reg_id)

    # PRO novo enviado pelo técnico da obra: só entra na base depois que o coordenador aprova
    for p in db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.aprovacao == "AGUARDANDO")):
        add(f"pro-aprovar:{p.id}", "PRO_APROVAR", f"Aprovar novo PRO {p.ativo.nome} de {_br(p.data)}",
            f"PRO enviado pelo técnico da obra. Atividade: {p.atividade[:200]}. "
            "Abra Evidências PRO › Documentos, avalie os documentos e aprove ou recuse o PRO.",
            p.coordenador_id, ativo_id=p.ativo_id, registro_pro_id=p.id)

    # plano de ação atualizado pelo técnico da obra, aguardando o coordenador aprovar
    for sol in db.scalars(select(m.SolicitacaoPlano).where(m.SolicitacaoPlano.situacao == "PENDENTE")):
        p = sol.plano
        if not p:
            continue
        status = m.STATUS_PLANO.get(sol.status_proposto, sol.status_proposto)
        add(f"plano-aprovar:{sol.id}", "PLANO_APROVAR", f"Aprovar plano de ação {p.id_pa} ({status})",
            f"{sol.solicitante_nome} informou o plano de ação {p.id_pa}"
            + (f" ({p.tema})" if p.tema else "") + f" como {status}"
            + (f", concluído em {_br(sol.data_conclusao)}" if sol.data_conclusao else "") + ". "
            "Abra Plano de Ação para conferir" + (" o print do Obrasoft" if sol.print_salvo else "")
            + " e aprovar ou recusar.",
            p.ativo.coordenador_id if p.ativo else sol.coordenador_id, ativo_id=p.ativo_id)

    for t in db.scalars(select(m.SolicitacaoTransferencia).where(m.SolicitacaoTransferencia.status == "PENDENTE")):
        origem = t.coordenador_origem.nome if t.coordenador_origem else "outra equipe"
        add(f"transferencia:{t.id}", "TRANSFERENCIA", f"Aprovar transferência de {t.colaborador.nome}",
            f"{origem} pediu para levar {t.colaborador.nome} para {t.ativo.nome} (sua equipe) a partir de "
            f"{_br(t.data_inicio)}. Aprove ou recuse em Movimentações."
            + (f" Observação: {t.observacoes}" if t.observacoes else ""),
            t.coordenador_destino_id, colaborador_id=t.colaborador_id, ativo_id=t.ativo_id, prazo=t.data_inicio)

    # folga/férias programada que começou: o coordenador confirma se o técnico saiu mesmo
    hoje = date.today()
    for p in db.scalars(select(m.Programacao).where(m.Programacao.tipo.in_(m.TIPOS_PROGRAMACAO_FOLGA),
                                                    m.Programacao.data_inicio <= hoje,
                                                    m.Programacao.confirmacao != "CONFIRMADA")):
        cobrar = p.a_cobrar(hoje)
        tipo = m.TIPOS_PROGRAMACAO[p.tipo].lower()
        periodo = f"{_br(p.data_inicio)} a {_br(p.data_fim)}"
        if cobrar == "CONFIRMAR":
            add(f"folga-confirmar:{p.id}", "FOLGA_CONFIRMAR", f"{p.colaborador.nome} saiu de {tipo} em {_br(p.data_inicio)}?",
                f"Estava programada {tipo} de {p.colaborador.nome} de {periodo}. Confirme se ele(a) saiu mesmo: "
                "abra Folga / Férias e responda Saiu ou Não saiu. Se não saiu, atualize a programação com a nova data.",
                p.coordenador_id, colaborador_id=p.colaborador_id, prazo=p.data_inicio)
        elif cobrar == "ATUALIZAR":
            add(f"folga-atualizar:{p.id}", "FOLGA_ATUALIZAR", f"Atualize a {tipo} de {p.colaborador.nome}",
                f"Você informou que {p.colaborador.nome} não saiu de {tipo} programada para {periodo}. "
                "Abra Folga / Férias e informe a nova data (Editar) ou exclua a programação."
                + (f" Comentário: {p.confirmacao_comentario}" if p.confirmacao_comentario else ""),
                p.coordenador_id, colaborador_id=p.colaborador_id, prazo=p.data_inicio)
    return achados


def atualizar_pendencias(db: Session) -> dict:
    """Sincroniza as pendências automáticas com as regras (sem commit)."""
    achados = _achados(db)
    existentes = {p.chave: p for p in db.scalars(select(m.Pendencia).where(m.Pendencia.origem == "AUTOMATICA"))}
    agora = m.agora()
    novas = reabertas = resolvidas = 0
    for chave, dados in achados.items():
        p = existentes.get(chave)
        if p is None:
            db.add(m.Pendencia(chave=chave, origem="AUTOMATICA", status="ABERTA", aberta_em=agora, **dados))
            novas += 1
            continue
        if p.coordenador_id != dados["coordenador_id"]:
            p.notificada_em = None  # o novo responsável precisa ser avisado
        for campo, valor in dados.items():
            if getattr(p, campo) != valor:
                setattr(p, campo, valor)
        if p.status == "RESOLVIDA":  # voltou a acontecer
            p.status, p.aberta_em, p.notificada_em = "ABERTA", agora, None
            p.resolvida_em = p.resolvida_por_id = None
            p.comentario = ""
            reabertas += 1
    for chave, p in existentes.items():
        if chave not in achados and p.status != "RESOLVIDA":
            if p.status == "ABERTA":
                p.comentario = TEXTO_RESOLVIDA
            p.status, p.resolvida_em, p.resolvida_por_id = "RESOLVIDA", agora, None
            resolvidas += 1
    db.flush()
    return {"novas": novas, "reabertas": reabertas, "resolvidas": resolvidas}


# ---------------------------------------------------------------- e-mail

def destinatarios(db: Session, coord: m.Coordenador) -> list[str]:
    """E-mail(s) do cadastro do coordenador + logins (coordenador e administrador do lote) ligados a ele."""
    emails = [e.strip().lower() for e in (coord.email or "").replace(";", ",").split(",") if e.strip()]
    emails += db.scalars(select(m.Usuario.email).where(
        m.Usuario.coordenador_id == coord.id, m.Usuario.perfil.in_(("coordenador", "gestor_lote")),
        m.Usuario.ativo.is_(True)))
    return list(dict.fromkeys(emails))


def enviar_email(cfg: Config, para: list[str], assunto: str, texto: str, corpo_html: str):
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = assunto, cfg.smtp_remetente, ", ".join(para)
    msg.set_content(texto)
    msg.add_alternative(corpo_html, subtype="html")
    contexto = ssl.create_default_context()
    if cfg.smtp_seguranca == "SSL":
        servidor = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_porta, context=contexto, timeout=30)
    else:
        servidor = smtplib.SMTP(cfg.smtp_host, cfg.smtp_porta, timeout=30)
    with servidor:
        if cfg.smtp_seguranca == "STARTTLS":
            servidor.starttls(context=contexto)
        if cfg.smtp_usuario:
            servidor.login(cfg.smtp_usuario, cfg.smtp_senha)
        servidor.send_message(msg)


def _montar(cfg: Config, coord: m.Coordenador, itens: list[m.Pendencia], novas: set[int]) -> tuple[str, str, str]:
    qtd_novas = len(novas)
    assunto = (f"GestaoAxia: {qtd_novas} pendência(s) nova(s) para você" if qtd_novas
               else f"GestaoAxia: lembrete de {len(itens)} pendência(s) em aberto")
    link = f"{cfg.app_url}/pendencias" if cfg.app_url else ""
    itens = sorted(itens, key=lambda p: (p.id not in novas, p.prazo or date.max, p.titulo))

    linhas = [f"Olá, {coord.nome}.", "",
              f"Você tem {len(itens)} pendência(s) em aberto no GestaoAxia"
              + (f", sendo {qtd_novas} nova(s)." if qtd_novas else "."), ""]
    for p in itens:
        marca = "[NOVA] " if p.id in novas else ""
        prazo = f" — prazo {_br(p.prazo)}" if p.prazo else ""
        linhas += [f"- {marca}{p.titulo}{prazo}", f"  {p.descricao}"]
    linhas += ["", f"Para ver e responder: {link}" if link else "Acesse o GestaoAxia, menu Pendências.",
               "", "Mensagem automática — não responda este e-mail."]

    e = html.escape
    selo = "<b style='color:#b45309'>NOVA</b> "
    tabela = "".join(
        f"<tr><td style='padding:8px;border-bottom:1px solid #e5e7eb'>"
        f"{selo if p.id in novas else ''}<b>{e(p.titulo)}</b><br>"
        f"<span style='color:#475569'>{e(p.descricao)}</span></td>"
        f"<td style='padding:8px;border-bottom:1px solid #e5e7eb;white-space:nowrap'>{e(_br(p.prazo))}</td></tr>"
        for p in itens)
    botao = (f"<p><a href='{e(link)}' style='background:#4f46e5;color:#fff;padding:10px 16px;border-radius:6px;"
             f"text-decoration:none'>Abrir pendências</a></p>") if link else ""
    sendo = f", sendo <b>{qtd_novas}</b> nova(s)" if qtd_novas else ""
    corpo = (f"<div style='font-family:Arial,sans-serif;font-size:14px;color:#0f172a'>"
             f"<p>Olá, {e(coord.nome)}.</p><p>Você tem <b>{len(itens)}</b> pendência(s) em aberto no GestaoAxia"
             f"{sendo}.</p>"
             f"<table style='border-collapse:collapse;width:100%'><tr><th align='left' style='padding:8px'>Pendência</th>"
             f"<th align='left' style='padding:8px'>Prazo</th></tr>{tabela}</table>{botao}"
             f"<p style='color:#94a3b8;font-size:12px'>Mensagem automática do GestaoAxia — não responda.</p></div>")
    return assunto, "\n".join(linhas), corpo


def enviar_avisos(db: Session, cfg: Config) -> dict:
    """Envia um e-mail por coordenador com pendência nova ou lembrete vencido (sem commit)."""
    resultado = {"enviados": 0, "falhas": 0, "sem_email": []}
    if not cfg.smtp_host:
        return resultado
    agora = m.agora()
    limite = agora - timedelta(days=cfg.email_lembrete_dias) if cfg.email_lembrete_dias > 0 else None
    por_coord: dict[int, list[m.Pendencia]] = {}
    for p in db.scalars(select(m.Pendencia).where(m.Pendencia.status == "ABERTA", m.Pendencia.coordenador_id.is_not(None))):
        por_coord.setdefault(p.coordenador_id, []).append(p)
    for coord_id, itens in por_coord.items():
        novas = {p.id for p in itens if p.notificada_em is None}
        lembrete = limite is not None and any(p.notificada_em and utc(p.notificada_em) <= limite for p in itens)
        if not novas and not lembrete:
            continue
        coord = db.get(m.Coordenador, coord_id)
        para = destinatarios(db, coord)
        if not para:
            resultado["sem_email"].append(coord.nome)
            continue
        assunto, texto, corpo = _montar(cfg, coord, itens, novas)
        envio = m.EnvioEmail(coordenador_id=coord_id, destinatarios=", ".join(para)[:500], assunto=assunto[:200],
                             qtd_pendencias=len(itens))
        try:
            enviar_email(cfg, para, assunto, texto, corpo)
            for p in itens:
                p.notificada_em = agora
            resultado["enviados"] += 1
        except Exception as exc:  # falha de um coordenador não impede os outros; tenta de novo no próximo ciclo
            log.warning("Falha ao enviar pendências para %s: %s", coord.nome, exc)
            envio.sucesso, envio.erro = False, str(exc)[:1000]
            resultado["falhas"] += 1
        db.add(envio)
        db.commit()  # grava a cada envio: se cair no meio, ninguém recebe o mesmo e-mail duas vezes
    return resultado


def executar_ciclo(enviar: bool = True) -> dict:
    with _trava, SessionLocal() as db:
        resultado = atualizar_pendencias(db)
        db.commit()
        if enviar:
            resultado |= enviar_avisos(db, get_config())
            db.commit()
    return resultado


def atualizar_agora(db: Session):
    """Atualiza as regras dentro da sessão da tela (lista sempre em dia), sem enviar e-mails."""
    with _trava:
        atualizar_pendencias(db)
        db.commit()


def notificar_coordenador(coordenador_id: int | None, assunto: str, texto: str, pagina: str = "movimentacoes",
                          rotulo_link: str = "Abrir movimentações"):
    """E-mail avulso para um coordenador (ex.: resposta de transferência). Roda em segundo plano."""
    cfg = get_config()
    if not cfg.smtp_host or not coordenador_id:
        return
    with SessionLocal() as db:
        coord = db.get(m.Coordenador, coordenador_id)
        para = destinatarios(db, coord) if coord else []
        if not para:
            return
        link = f"{cfg.app_url}/{pagina}" if cfg.app_url else ""
        linhas = [f"Olá, {coord.nome}.", "", texto, ""]
        if link:
            linhas += [f"Ver em: {link}", ""]
        corpo_txt = "\n".join(linhas + ["Mensagem automática do GestaoAxia — não responda."])
        corpo_html = (f"<div style='font-family:Arial,sans-serif;font-size:14px'><p>Olá, {html.escape(coord.nome)}.</p>"
                      f"<p>{html.escape(texto)}</p>"
                      + (f"<p><a href='{html.escape(link)}'>{html.escape(rotulo_link)}</a></p>" if link else "")
                      + "<p style='color:#94a3b8;font-size:12px'>Mensagem automática do GestaoAxia — não responda.</p></div>")
        envio = m.EnvioEmail(coordenador_id=coordenador_id, destinatarios=", ".join(para)[:500], assunto=assunto[:200])
        try:
            enviar_email(cfg, para, assunto, corpo_txt, corpo_html)
        except Exception as exc:
            log.warning("Falha ao avisar %s: %s", coord.nome, exc)
            envio.sucesso, envio.erro = False, str(exc)[:1000]
        db.add(envio)
        db.commit()
