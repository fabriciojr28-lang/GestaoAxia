"""Tipo de engenharia (Geração, Transmissão, Projetos Estratégicos) em todo o sistema.

Regra única usada nos filtros e na divisão dos números:
  - ativo: o tipo cadastrado no ativo;
  - registro ligado a um ativo (PRO, plano de ação, pendência, ocorrência, movimentação, fechamento): o do ativo;
  - colaborador: o da obra em que está mobilizado; sem obra, o do próprio cadastro;
  - sem ativo: o tipo predominante nas obras do coordenador.

`remapear` completa o que falta: ativo sem tipo recebe o tipo pelo nome (SE/LT = Transmissão,
UHE/EOL/UFV… = Geração) ou pelo coordenador; colaborador mobilizado passa a ter o tipo da obra.
"""
import logging
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .servicos import editores_coordenadores
from .texto import chave_busca

TIPOS = tuple(m.TIPOS_ENGENHARIA)  # TRANSMISSAO, GERACAO, PROJETOS
_TRANSMISSAO = re.compile(r"^(SE|LT|SECC|SUBESTACAO|LINHA)\b|^LT\d|\bLT \d")
_GERACAO = re.compile(r"^(UHE|UTE|EOL|UFV|PCH|CGH|USINA|PARQUE EOLICO)\b")


def tipo_pelo_nome(nome: str) -> str:
    chave = chave_busca(nome)
    if _GERACAO.search(chave):
        return "GERACAO"
    if _TRANSMISSAO.search(chave):
        return "TRANSMISSAO"
    return ""


class Mapa:
    """Resolve o tipo de engenharia de qualquer registro com poucas consultas."""

    def __init__(self, db: Session):
        ativos = db.scalars(select(m.Ativo)).all()
        self.ativo = {a.id: a.tipo_engenharia for a in ativos}
        por_coord: dict[int, Counter] = {}
        for a in ativos:
            if a.coordenador_id and a.tipo_engenharia:
                por_coord.setdefault(a.coordenador_id, Counter())[a.tipo_engenharia] += 1 + 3 * a.em_uso
        self.coordenador = {k: c.most_common(1)[0][0] for k, c in por_coord.items()}
        self.colaborador = {c.id: self.de_colaborador(c) for c in db.scalars(select(m.Colaborador))}

    def de_colaborador(self, c: m.Colaborador) -> str:
        if c.ativo_atual_id and c.situacao != "DESMOBILIZADO" and self.ativo.get(c.ativo_atual_id):
            return self.ativo[c.ativo_atual_id]
        return c.tipo_engenharia or self.ativo.get(c.ativo_atual_id) or self.coordenador.get(c.coordenador_id, "")

    def de(self, ativo_id=None, coordenador_id=None, colaborador_id=None) -> str:
        return (self.ativo.get(ativo_id) or self.colaborador.get(colaborador_id)
                or self.coordenador.get(coordenador_id) or "")

    def por_coordenador(self) -> dict[int, str]:
        return dict(self.coordenador)


def remapear(db: Session) -> list[str]:
    """Completa o tipo de engenharia de ativos e colaboradores (sem commit). Devolve o relatório."""
    ativos = db.scalars(select(m.Ativo)).all()
    rel: list[str] = []
    coord_tipo: dict[int, Counter] = {}
    for a in ativos:
        if a.coordenador_id and a.tipo_engenharia:
            coord_tipo.setdefault(a.coordenador_id, Counter())[a.tipo_engenharia] += 1 + 3 * a.em_uso
    preenchidos = []
    for a in ativos:
        if a.tipo_engenharia:
            continue
        novo = tipo_pelo_nome(a.nome)
        if not novo and a.coordenador_id in coord_tipo:
            novo = coord_tipo[a.coordenador_id].most_common(1)[0][0]
        if novo:
            a.tipo_engenharia = novo
            preenchidos.append(f"{a.nome} → {m.TIPOS_ENGENHARIA[novo]}")
    if preenchidos:
        rel.append(f"Ativos sem tipo de engenharia preenchidos: {len(preenchidos)} ({'; '.join(preenchidos[:15])})")

    db.flush()
    tipo_ativo = {a.id: a.tipo_engenharia for a in ativos}
    protegidos = editores_coordenadores(db)  # o que o coordenador gravou no cadastro não é trocado
    alinhados = []
    for c in db.scalars(select(m.Colaborador)):
        obra = tipo_ativo.get(c.ativo_atual_id) if c.situacao != "DESMOBILIZADO" else ""
        if obra and c.tipo_engenharia != obra and not (c.tipo_engenharia and c.atualizado_por_id in protegidos):
            alinhados.append(f"{c.nome}: {m.TIPOS_ENGENHARIA.get(c.tipo_engenharia, 'sem tipo')} → {m.TIPOS_ENGENHARIA[obra]}")
            c.tipo_engenharia = obra
    if alinhados:
        rel.append(f"Colaboradores com o tipo de engenharia da obra onde estão: {len(alinhados)} ({'; '.join(alinhados[:15])})")
    db.flush()
    return rel


def remapear_na_inicializacao(sessao_factory):
    log = logging.getLogger("gestaoaxia.engenharia")
    try:
        with sessao_factory() as db:
            rel = remapear(db)
            db.commit()
        for linha in rel:
            log.info(linha)
    except Exception:
        log.exception("Falha ao remapear o tipo de engenharia")
