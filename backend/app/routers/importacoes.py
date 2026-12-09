"""Atualização das bases pelas planilhas, direto pela tela (sem acesso ao servidor).

Mesmo resultado da linha de comando (python -m app.importar_ativos / app.importar_pro --gravar).
"""
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import importar_acoes_incidente, importar_ativos, importar_colaboradores, importar_planos, importar_pro
from ..vincular_equipe import vincular_pela_matriz
from ..engenharia import remapear
from .. import models as m
from ..db import get_db
from ..pendencias import atualizar_pendencias, utc
from ..security import pode_editar, usuario_atual

router = APIRouter(prefix="/api/importacoes", tags=["importações"])

TAMANHO_MAXIMO = 20 * 1024 * 1024


TIPOS = {"ativos", "pro", "ocorrencias", "efetivo", "faturamento", "equipe", "plano_acao", "acoes_incidente"}


def registrar(db: Session, tipo: str, nome: str, usuario: m.Usuario, relatorio: list[str]):
    db.add(m.Importacao(tipo=tipo, arquivo=nome, usuario_id=usuario.id, relatorio="\n".join(relatorio)))


def _saida(i: m.Importacao | None) -> dict | None:
    if i is None:
        return None
    return {"tipo": i.tipo, "arquivo": i.arquivo, "importado_em": utc(i.importado_em).isoformat(),
            "usuario": i.usuario.nome if i.usuario else "", "relatorio": i.relatorio.split("\n")}


@router.get("/ultima")
def ultima(tipo: str = Query(...), _=Depends(usuario_atual), db: Session = Depends(get_db)):
    """Última importação de um tipo (para mostrar 'base atualizada em … por …')."""
    if tipo not in TIPOS:
        raise HTTPException(422, "Tipo de importação inválido.")
    return _saida(db.scalar(select(m.Importacao).options(selectinload(m.Importacao.usuario))
                            .where(m.Importacao.tipo == tipo).order_by(m.Importacao.id.desc()).limit(1)))


def _aplicar(db: Session, arquivo: UploadFile, sincronizar, descricao: str, tipo: str, usuario: m.Usuario) -> dict:
    nome = arquivo.filename or "planilha.xlsx"
    if not nome.lower().endswith(".xlsx"):
        raise HTTPException(422, "Envie a planilha em Excel (.xlsx).")
    if (arquivo.size or 0) > TAMANHO_MAXIMO:
        raise HTTPException(413, "Arquivo grande demais (máx. 20 MB).")
    try:
        relatorio = sincronizar(db, arquivo.file)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    except Exception:
        db.rollback()
        raise HTTPException(422, f"Não foi possível ler a planilha. Confira se é a {descricao} em .xlsx.")
    relatorio = [f"Planilha: {nome}", *relatorio]
    registrar(db, tipo, nome, usuario, relatorio)
    db.commit()
    return {"relatorio": relatorio}


def _pendencias(db: Session) -> str:
    pend = atualizar_pendencias(db)
    return f"Pendências: {pend['novas']} nova(s), {pend['reabertas']} reaberta(s), {pend['resolvidas']} resolvida(s)"


def _ativos(db: Session, arquivo) -> list[str]:
    relatorio = importar_ativos.sincronizar(db, arquivo)
    equipe = vincular_pela_matriz(db)
    return relatorio + ["", "— Técnicos ligados pela Matriz —", *equipe, *remapear(db), "", _pendencias(db)]


def _efetivo(db: Session, arquivo) -> list[str]:
    relatorio = importar_colaboradores.sincronizar_efetivo(db, arquivo)
    equipe = vincular_pela_matriz(db)  # completa quem o EFETIVO deixou sem ativo/coordenador
    return relatorio + ["", "— Técnicos ligados pela Matriz de ativos —", *equipe, *remapear(db), "", _pendencias(db)]


@router.post("/ativos")
def importar_ativos_planilha(arquivo: UploadFile = File(...), u=Depends(pode_editar), db: Session = Depends(get_db)):
    """Planilha Gestão de Ativos (aba Matriz)."""
    return _aplicar(db, arquivo, _ativos, "planilha Gestão de Ativos (aba Matriz)", "ativos", u)


@router.post("/pro")
def importar_pro_planilha(arquivo: UploadFile = File(...), u=Depends(pode_editar), db: Session = Depends(get_db)):
    """Planilha Controle Evidências PRO (aba Controle PRO)."""
    return _aplicar(db, arquivo, importar_pro.sincronizar, "planilha Controle Evidências PRO", "pro", u)


@router.post("/efetivo")
def importar_efetivo_planilha(arquivo: UploadFile = File(...), u=Depends(pode_editar), db: Session = Depends(get_db)):
    """Planilha EFETIVO SST BV: dados pessoais e funcionais dos colaboradores."""
    return _aplicar(db, arquivo, _efetivo, "planilha EFETIVO SST BV", "efetivo", u)


@router.post("/faturamento")
def importar_faturamento_planilha(arquivo: UploadFile = File(...), u=Depends(pode_editar), db: Session = Depends(get_db)):
    """Planilha Faturamento Movimentação Mensal: veículo/hospedagem (FECHAMENTO MENSAL) e movimentações."""
    return _aplicar(db, arquivo, importar_colaboradores.sincronizar_faturamento,
                    "planilha Faturamento Movimentação Mensal", "faturamento", u)


@router.post("/vincular-equipe")
def vincular_equipe(u=Depends(pode_editar), db: Session = Depends(get_db)):
    """Liga técnicos sem ativo/coordenador pela coluna TÉCNICO SST da Matriz já importada (sem planilha)."""
    relatorio = [*vincular_pela_matriz(db), "", _pendencias(db)]
    registrar(db, "equipe", "Matriz de ativos (no sistema)", u, relatorio)
    db.commit()
    return {"relatorio": relatorio}


@router.post("/plano-acao")
def importar_plano_acao(arquivo: UploadFile = File(...), u=Depends(pode_editar), db: Session = Depends(get_db)):
    """Export diário do Plano de Ação (aba Export): atualiza os planos e mantém o status atualizado no sistema."""
    return _aplicar(db, arquivo, importar_planos.sincronizar, "export do Plano de Ação (aba Export)", "plano_acao", u)


@router.post("/acoes-incidente")
def importar_acoes_incidente_(arquivo: UploadFile = File(...), u=Depends(pode_editar), db: Session = Depends(get_db)):
    """Export "Detalhamento de Ações" (aba Export): ações de tratamento de incidentes."""
    return _aplicar(db, arquivo, importar_acoes_incidente.sincronizar, "export Detalhamento de Ações (aba Export)",
                    "acoes_incidente", u)
