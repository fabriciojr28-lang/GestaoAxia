"""Recorte do que cada login enxerga: a empresa toda (equipe interna) ou as obras de um coordenador.

O coordenador e o administrador de lote (ex.: Lote 03, todos os ativos do Américo) veem só o que é da
equipe dele: itens com o coordenador dele, nas obras dele ou de colaboradores da equipe dele.
"""
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import models as m


class Escopo:
    def __init__(self, db: Session, u: m.Usuario):
        self.coordenador_id = u.coordenador_id if u.eh_coordenador else None
        self.ativos: set[int] = set()
        self.colaboradores: set[int] = set()
        if self.coordenador_id:
            self.ativos = set(db.scalars(select(m.Ativo.id).where(m.Ativo.coordenador_id == self.coordenador_id)))
            self.colaboradores = set(db.scalars(select(m.Colaborador.id).where(or_(
                m.Colaborador.coordenador_id == self.coordenador_id,
                m.Colaborador.ativo_atual_id.in_(self.ativos or {0})))))

    @property
    def tudo(self) -> bool:
        return self.coordenador_id is None

    def ok(self, ativo_id=None, coordenador_id=None, colaborador_id=None) -> bool:
        if self.tudo:
            return True
        return (coordenador_id == self.coordenador_id or (ativo_id is not None and ativo_id in self.ativos)
                or (colaborador_id is not None and colaborador_id in self.colaboradores))
