"""Painel de ocorrências (incidentes de SST), alimentado pelo export 13.Ocorrências.

Equipe interna vê tudo; cada coordenador vê as ocorrências dos ativos sob sua responsabilidade."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from ..db import get_db
from ..importar_ocorrencias import importar
from ..pendencias import utc
from ..schemas import OcorrenciaOut
from ..security import pode_editar, usuario_atual

router = APIRouter(prefix="/api/ocorrencias", tags=["ocorrências"])

TAMANHO_MAXIMO = 20 * 1024 * 1024


def _visiveis(u: m.Usuario):
    consulta = select(m.Ocorrencia)
    if u.eh_coordenador:
        consulta = consulta.where(or_(
            m.Ocorrencia.ativo_id.in_(select(m.Ativo.id).where(m.Ativo.coordenador_id == u.coordenador_id)),
            and_(m.Ocorrencia.ativo_id.is_(None), m.Ocorrencia.coordenador_id == u.coordenador_id)))
    return consulta


@router.get("", response_model=list[OcorrenciaOut])
def listar(u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """Todas as ocorrências visíveis (a base é pequena): filtros e totais do painel são feitos na tela."""
    consulta = (_visiveis(u).options(selectinload(m.Ocorrencia.ativo).selectinload(m.Ativo.coordenador),
                                     selectinload(m.Ocorrencia.responsavel))
                .order_by(m.Ocorrencia.data.desc(), m.Ocorrencia.id))
    saida = []
    for o in db.scalars(consulta):
        out = OcorrenciaOut.model_validate(o)
        coord = o.ativo.coordenador if o.ativo else o.responsavel
        out.coordenador = coord.nome if coord else ""
        out.coordenador_id = coord.id if coord else None
        saida.append(out)
    return saida


@router.get("/base")
def base(u=Depends(usuario_atual), db: Session = Depends(get_db)):
    """De qual planilha e quando a base atual foi importada (total = ocorrências visíveis ao usuário)."""
    importado_em, arquivo = db.execute(select(func.max(m.Ocorrencia.importado_em), func.max(m.Ocorrencia.arquivo))).one()
    total = db.scalar(select(func.count()).select_from(_visiveis(u).subquery()))
    return {"total": total, "arquivo": arquivo or "",
            "importado_em": utc(importado_em).isoformat() if importado_em else None}


@router.post("/importar")
def importar_planilha(arquivo: UploadFile = File(...), u=Depends(pode_editar), db: Session = Depends(get_db)):
    nome = arquivo.filename or "planilha.xlsx"
    if not nome.lower().endswith(".xlsx"):
        raise HTTPException(422, "Envie o export em Excel (.xlsx).")
    if (arquivo.size or 0) > TAMANHO_MAXIMO:
        raise HTTPException(413, "Arquivo grande demais (máx. 20 MB).")
    try:
        relatorio = importar(db, arquivo.file, nome)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    except Exception:
        db.rollback()
        raise HTTPException(422, "Não foi possível ler a planilha. Confira se é o export de ocorrências em .xlsx.")
    from .importacoes import registrar
    registrar(db, "ocorrencias", nome, u, relatorio)
    db.commit()
    return {"relatorio": relatorio}
