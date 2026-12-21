"""Fechamento mensal (faturamento, veículos e hospedagem)."""
from datetime import date
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..schemas import FechamentoIn, FechamentoOut
from ..security import editor_ou_lote, interno_ou_lote, somente_admin
from ..escopo import Escopo
from ..historico import medicao_colaboradores
from ..servicos import exigir_mes_aberto, gerar_fechamento, limites_mes, mes_esta_fechado, primeiro_dia, salvar

router = APIRouter(prefix="/api/fechamento", tags=["fechamento"])


def _linhas(db: Session, mes: date, u: m.Usuario) -> list[m.FechamentoMensal]:
    esc = Escopo(db, u)  # administrador de lote: só as linhas do lote
    return [x for x in db.scalars(
        select(m.FechamentoMensal).join(m.FechamentoMensal.colaborador)
        .where(m.FechamentoMensal.mes == primeiro_dia(mes)).order_by(m.Colaborador.nome)
    ).all() if esc.ok(x.ativo_id, x.coordenador_id, x.colaborador_id)]


def _linha(db: Session, linha_id: int, u: m.Usuario) -> m.FechamentoMensal:
    linha = db.get(m.FechamentoMensal, linha_id)
    if not linha or not Escopo(db, u).ok(linha.ativo_id, linha.coordenador_id, linha.colaborador_id):
        raise HTTPException(404, "Linha do fechamento não encontrada.")
    return linha


def _serializar(linha: m.FechamentoMensal) -> FechamentoOut:
    out = FechamentoOut.model_validate(linha)
    if linha.ativo:
        out.uf, out.municipio, out.ativo_numero = linha.ativo.uf, linha.ativo.municipio, linha.ativo.numero
    return out


def _medicao(db: Session, linhas: list[m.FechamentoMensal], mes: date) -> dict[int, dict]:
    ini, fim = limites_mes(mes)
    return medicao_colaboradores(db, [x.colaborador for x in linhas], ini, fim)


def _com_medicao(linha: m.FechamentoMensal, med: dict | None) -> dict:
    c = linha.colaborador
    return {**_serializar(linha).model_dump(mode="json"), "medicao": med,
            "ativo_atual": c.ativo_atual.nome if c.ativo_atual else "",
            "situacao_atual": m.SITUACOES_COLABORADOR.get(c.situacao, c.situacao)}


@router.get("")
def listar(mes: date, u=Depends(interno_ou_lote), db: Session = Depends(get_db)):
    linhas = _linhas(db, mes, u)
    medicao = _medicao(db, linhas, mes)
    return {
        "mes": primeiro_dia(mes).isoformat(),
        "fechado": mes_esta_fechado(db, mes),
        "linhas": [_com_medicao(x, medicao.get(x.colaborador_id)) for x in linhas],
    }


@router.post("/gerar")
def gerar(mes: date, u: m.Usuario = Depends(editor_ou_lote), db: Session = Depends(get_db)):
    exigir_mes_aberto(db, mes, u)
    return gerar_fechamento(db, mes, u)


@router.put("/{linha_id}", response_model=FechamentoOut)
def atualizar(linha_id: int, dados: FechamentoIn, u: m.Usuario = Depends(editor_ou_lote), db: Session = Depends(get_db)):
    linha = _linha(db, linha_id, u)
    exigir_mes_aberto(db, linha.mes, u)
    for campo, valor in dados.model_dump().items():
        setattr(linha, campo, valor)
    salvar(db, linha, u, novo=False)
    return _serializar(linha)


@router.delete("/{linha_id}", status_code=204)
def excluir(linha_id: int, u: m.Usuario = Depends(editor_ou_lote), db: Session = Depends(get_db)):
    linha = _linha(db, linha_id, u)
    exigir_mes_aberto(db, linha.mes, u)
    db.delete(linha)
    db.commit()


@router.post("/fechar", status_code=204)
def fechar_mes(mes: date, u: m.Usuario = Depends(somente_admin), db: Session = Depends(get_db)):
    if not mes_esta_fechado(db, mes):
        db.add(m.MesFechado(mes=primeiro_dia(mes), fechado_por_id=u.id))
        db.commit()


@router.post("/reabrir", status_code=204)
def reabrir_mes(mes: date, _=Depends(somente_admin), db: Session = Depends(get_db)):
    registro = db.get(m.MesFechado, primeiro_dia(mes))
    if registro:
        db.delete(registro)
        db.commit()


@router.get("/exportar")
def exportar(mes: date, u=Depends(interno_ou_lote), db: Session = Depends(get_db)):
    """Planilha no mesmo formato da aba FECHAMENTO MENSAL + resumo de veículos e hospedagem."""
    linhas = _linhas(db, mes, u)
    wb = Workbook()
    ws = wb.active
    ws.title = "FECHAMENTO MENSAL"
    cab = ["Nº ATIVO", "TIPO DE ENGENHARIA", "ATIVO", "ESTADO (UF)", "MUNICÍPIO", "COORD. TÉC", "PROFISSIONAL",
           "STATUS", "INÍCIO", "FIM", "TIPO DE VEÍCULO", "HOSPEDAGEM", "DIAS FOLGA", "DIAS FÉRIAS",
           "DIAS AFASTADO", "OBSERVAÇÃO"]
    ws.append(cab)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for x in linhas:
        a = x.ativo
        ws.append([
            a.numero if a else "", m.TIPOS_ENGENHARIA.get(a.tipo_engenharia, "") if a else "",
            a.nome if a else "", a.uf if a else "", a.municipio if a else "",
            x.coordenador.nome if x.coordenador else "", x.colaborador.nome,
            m.STATUS_FECHAMENTO.get(x.status, x.status), x.inicio, x.fim,
            m.VEICULOS.get(x.veiculo, ""), m.HOSPEDAGENS.get(x.hospedagem, ""),
            x.dias_folga, x.dias_ferias, x.dias_afastado, x.observacao,
        ])
    for linha in ws.iter_rows(min_row=2, min_col=9, max_col=10):
        for c in linha:
            c.number_format = "DD/MM/YYYY"
    larguras = [9, 22, 30, 8, 22, 32, 38, 20, 12, 12, 26, 28, 10, 10, 12, 50]
    for i, w in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    resumo = wb.create_sheet("VEÍCULOS E HOSPEDAGEM")
    resumo.append(["TIPO DE VEÍCULO", "TOTAL", "", "HOSPEDAGEM", "TOTAL"])
    veic = [(r, sum(1 for x in linhas if x.veiculo == k)) for k, r in m.VEICULOS.items()]
    hosp = [(r, sum(1 for x in linhas if x.hospedagem == k)) for k, r in m.HOSPEDAGENS.items()]
    veic.append(("Sem tipo de veículo", sum(1 for x in linhas if not x.veiculo)))
    hosp.append(("Sem hospedagem", sum(1 for x in linhas if not x.hospedagem)))
    for i in range(max(len(veic), len(hosp))):
        v = veic[i] if i < len(veic) else ("", "")
        h = hosp[i] if i < len(hosp) else ("", "")
        resumo.append([v[0], v[1], "", h[0], h[1]])
    for c in resumo[1]:
        c.font = Font(bold=True)
    for col, w in zip("ABCDE", [28, 8, 3, 30, 8]):
        resumo.column_dimensions[col].width = w

    _abas_medicao(wb, linhas, _medicao(db, linhas, mes))

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    nome = f"fechamento_{mes:%Y_%m}.xlsx"
    return StreamingResponse(
        buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


def _cabecalho(ws, cab: list[str], larguras: list[int]):
    ws.append(cab)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, w in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def _abas_medicao(wb: Workbook, linhas: list[m.FechamentoMensal], medicao: dict[int, dict]):
    """MEDIÇÃO: uma linha por colaborador com a trajetória do mês; PERÍODOS DO MÊS: um período por linha."""
    ws = wb.create_sheet("MEDIÇÃO DO MÊS", 1)
    _cabecalho(ws, ["PROFISSIONAL", "COORD. TÉC", "ATIVO ATUAL (CADASTRO)", "SITUAÇÃO ATUAL", "TIPO DE VEÍCULO",
                    "HOSPEDAGEM", "DIAS NA OBRA", "DIAS FOLGA", "DIAS FÉRIAS", "DIAS AFASTADO", "TROCAS DE ATIVO",
                    "DIAS POR ATIVO", "TRAJETÓRIA NO MÊS"],
               [38, 30, 32, 16, 26, 28, 10, 10, 10, 12, 30, 40, 90])
    for x in linhas:
        med, c = medicao.get(x.colaborador_id) or {}, x.colaborador
        trocas = "; ".join(f"{t['de']} → {t['para']} em {t['data']:%d/%m}" for t in med.get("trocas_ativo", []))
        por_ativo = "; ".join(f"{t['ativo']}: {t['dias_obra']}d" for t in med.get("dias_por_ativo", []) if t["dias_obra"])
        ws.append([c.nome, x.coordenador.nome if x.coordenador else "", c.ativo_atual.nome if c.ativo_atual else "",
                   m.SITUACOES_COLABORADOR.get(c.situacao, c.situacao), m.VEICULOS.get(x.veiculo, ""),
                   m.HOSPEDAGENS.get(x.hospedagem, ""), med.get("dias_obra", 0), med.get("dias_folga", 0),
                   med.get("dias_ferias", 0), med.get("dias_afastado", 0), trocas, por_ativo,
                   med.get("trajetoria", "")])
    for linha in ws.iter_rows(min_row=2):
        for cel in linha:
            cel.alignment = Alignment(vertical="top", wrap_text=cel.column in (11, 12, 13))
    ws.auto_filter.ref = ws.dimensions

    ws = wb.create_sheet("PERÍODOS DO MÊS", 2)
    _cabecalho(ws, ["PROFISSIONAL", "SITUAÇÃO", "ATIVO", "SAIU DE (ORIGEM)", "UF", "MUNICÍPIO", "DE", "ATÉ",
                    "DIAS NO MÊS", "PERÍODO COMPLETO", "TIPO DE VEÍCULO", "HOSPEDAGEM", "OBSERVAÇÕES"],
               [38, 24, 32, 32, 6, 22, 12, 12, 10, 30, 26, 28, 50])
    for x in linhas:
        for p in (medicao.get(x.colaborador_id) or {}).get("periodos", []):
            completo = (f"{p['inicio']:%d/%m/%Y} a {p['fim']:%d/%m/%Y}" if p["fim"]
                        else f"desde {p['inicio']:%d/%m/%Y} (em andamento)")
            if p["fim_deduzido"]:
                completo += " (fim pelo próximo lançamento)"
            origem = p["origem"] if p["origem"] != p["ativo"] else ""
            ws.append([x.colaborador.nome, p["situacao"], p["ativo"], origem, p["uf"], p["municipio"], p["de"],
                       p["ate"], p["dias_no_mes"], completo, m.VEICULOS.get(x.veiculo, ""),
                       m.HOSPEDAGENS.get(x.hospedagem, ""), p["observacoes"]])
    for linha in ws.iter_rows(min_row=2, min_col=7, max_col=8):
        for cel in linha:
            cel.number_format = "DD/MM/YYYY"
    ws.auto_filter.ref = ws.dimensions
