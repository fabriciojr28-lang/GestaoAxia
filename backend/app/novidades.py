"""Novidades para o técnico: o que mudou nas obras dele desde a última vez que abriu cada aba da Minha obra.

Nada é gravado quando algo acontece: a lista sai das datas que já existem (avaliação do documento, decisão do PRO e
do plano, abertura da pendência) comparadas com o "visto até" de cada usuário, ativo e aba.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from .pendencias import utc

ABAS = ("pro", "planos", "pendencias")
DIAS_SEM_VISITA = 7  # aba nunca aberta: só o recente, para não despejar o histórico inteiro da obra
# pendências que são tarefa do coordenador (muitas nascem do envio do próprio técnico)
DO_COORDENADOR = ("PRO_APROVAR", "PLANO_APROVAR")


def _item(ativo: m.Ativo, aba: str, chave: str, tipo: str, texto: str, detalhe: str, em: datetime, qtd: int = 1) -> dict:
    return {"id": f"{chave}:{utc(em).isoformat()}", "ativo_id": ativo.id, "ativo": ativo.nome, "aba": aba, "tipo": tipo,
            "texto": texto, "detalhe": detalhe[:300], "em": utc(em), "qtd": qtd}


def _com_comentario(texto: str, comentario: str) -> str:
    return texto[:150] + (f" — “{comentario}”" if comentario else "")


def do_tecnico(db: Session, u: m.Usuario, ativos: list[m.Ativo]) -> list[dict]:
    recente = datetime.now(timezone.utc) - timedelta(days=DIAS_SEM_VISITA)
    vistos = {(a, aba): utc(ate) for a, aba, ate in db.execute(
        select(m.NovidadeVista.ativo_id, m.NovidadeVista.aba, func.max(m.NovidadeVista.visto_ate))
        .where(m.NovidadeVista.usuario_id == u.id).group_by(m.NovidadeVista.ativo_id, m.NovidadeVista.aba))}
    itens: list[dict] = []
    for a in ativos:
        def novo(aba: str, em: datetime | None, meu: bool = False) -> bool:
            """Resposta a um envio do próprio técnico não expira: fica até ele abrir a aba."""
            visto = vistos.get((a.id, aba))
            if em is None:
                return False
            return utc(em) > visto if visto else meu or utc(em) > recente

        for r in db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.ativo_id == a.id, m.RegistroPRO.decidido_em.is_not(None))):
            if novo("pro", r.decidido_em, r.criado_por_id == u.id):
                ok = r.aprovacao == "APROVADO"
                itens.append(_item(a, "pro", f"pro{r.id}", "ok" if ok else "ruim",
                                   "PRO novo aprovado" if ok else "PRO novo recusado: corrija e reenvie",
                                   _com_comentario(r.atividade, r.comentario_decisao), r.decidido_em))
        for d in db.scalars(select(m.DocumentoPRO).join(m.RegistroPRO).where(
                m.RegistroPRO.ativo_id == a.id, m.DocumentoPRO.avaliado_em.is_not(None))):
            if novo("pro", d.avaliado_em, d.enviado_por_id == u.id):
                ok = d.status == "APROVADO"
                itens.append(_item(a, "pro", f"doc{d.id}", "ok" if ok else "ruim",
                                   f"{m.DOCUMENTOS_PRO.get(d.campo, d.campo)}"
                                   + (" (não se aplica)" if d.nao_aplicavel else "")
                                   + (" aprovado" if ok else " reprovado: envie a correção"),
                                   _com_comentario(d.registro.atividade, d.comentario_avaliacao), d.avaliado_em))

        for s in db.scalars(select(m.SolicitacaoPlano).join(m.PlanoAcao).where(
                m.PlanoAcao.ativo_id == a.id, m.SolicitacaoPlano.situacao.in_(("APROVADA", "RECUSADA")))):
            if novo("planos", s.decidida_em, s.solicitante_id == u.id):
                ok = s.situacao == "APROVADA"
                itens.append(_item(a, "planos", f"sol{s.id}", "ok" if ok else "ruim",
                                   f"Plano de ação {s.plano.id_pa}: atualização {'aprovada' if ok else 'recusada'}",
                                   _com_comentario(s.plano.tema or s.plano.descricao, s.comentario), s.decidida_em))
        planos = [p for p in db.scalars(select(m.PlanoAcao).where(m.PlanoAcao.ativo_id == a.id, m.PlanoAcao.status != "CONCLUIDO"))
                  if novo("planos", p.importado_em)]
        itens += _agrupar(a, "planos", planos, lambda p: p.importado_em, lambda p: f"Plano de ação novo: {p.id_pa}",
                          lambda p: p.tema or p.descricao, "planos de ação novos")

        pendencias = [p for p in db.scalars(select(m.Pendencia).where(
            m.Pendencia.ativo_id == a.id, m.Pendencia.status == "ABERTA", m.Pendencia.categoria.not_in(DO_COORDENADOR)))
            if novo("pendencias", p.aberta_em)]
        itens += _agrupar(a, "pendencias", pendencias, lambda p: p.aberta_em, lambda p: f"Pendência nova: {p.titulo}",
                          lambda p: p.descricao, "pendências novas")
    return sorted(itens, key=lambda i: i["em"], reverse=True)


def _agrupar(ativo, aba, registros, em, texto, detalhe, plural) -> list[dict]:
    """Uma importação pode trazer dezenas de uma vez: acima de 3, uma linha só com o total."""
    if len(registros) <= 3:
        return [_item(ativo, aba, f"{aba}{r.id}", "info", texto(r), detalhe(r), em(r)) for r in registros]
    return [_item(ativo, aba, aba, "info", f"{len(registros)} {plural}", "", max(map(em, registros), key=utc), len(registros))]


def marcar_visto(db: Session, u: m.Usuario, ativo_id: int, aba: str, ate: datetime):
    """"ate" é a hora da lista que o técnico viu: o que chegou depois dela continua como novo. Sem commit."""
    ate = min(utc(ate), datetime.now(timezone.utc))
    v = db.scalar(select(m.NovidadeVista).where(
        m.NovidadeVista.usuario_id == u.id, m.NovidadeVista.ativo_id == ativo_id, m.NovidadeVista.aba == aba)
        .order_by(m.NovidadeVista.visto_ate.desc()))
    if v is None:
        db.add(m.NovidadeVista(usuario_id=u.id, ativo_id=ativo_id, aba=aba, visto_ate=ate))
    elif utc(v.visto_ate) < ate:
        v.visto_ate = ate
