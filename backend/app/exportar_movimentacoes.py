"""Planilha de movimentações para a gerência: quem saiu de qual ativo, para onde foi e quando."""
from collections import Counter
from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from . import models as m
from .servicos import TIPOS_COM_ORIGEM

AZUL = "1F3A5F"
CINZA = "F2F4F7"
FINO = Side(style="thin", color="D0D5DD")


def _titulo(ws, texto: str, sub: str, colunas: int):
    ws["A1"] = texto
    ws["A1"].font = Font(bold=True, size=14, color=AZUL)
    ws["A2"] = sub
    ws["A2"].font = Font(italic=True, color="667085")
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=colunas)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=colunas)


def _cabecalho(ws, linha: int, nomes: list[str]):
    for i, nome in enumerate(nomes, start=1):
        c = ws.cell(linha, i, nome)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=AZUL)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[linha].height = 32


def _larguras(ws, larguras):
    for i, w in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def de_para(mov: m.Movimentacao) -> tuple[str, str]:
    """(saiu de, foi para) como texto, do jeito que aparece na tela."""
    destino = mov.ativo.nome if mov.ativo else ""
    if mov.tipo in TIPOS_COM_ORIGEM:
        origem = (mov.ativo_origem.nome if mov.ativo_origem
                  else "não informado na planilha" if mov.tipo == "TRANSFERIDO" else "1ª mobilização (sem ativo anterior)")
        return origem, destino or "não informado"
    if mov.tipo == "DESMOBILIZADO":
        return destino or "não informado", "Desmobilizado (saiu da empresa)"
    return destino, f"{m.TIPOS_MOVIMENTACAO[mov.tipo]} (base: {destino})" if destino else m.TIPOS_MOVIMENTACAO[mov.tipo]


def planilha_movimentacoes(movs: list[m.Movimentacao], autores: dict[int, str], mes: date | None) -> BytesIO:
    periodo = f"{mes:%m/%Y}" if mes else "todo o período"
    gerado = f"Gerado em {date.today():%d/%m/%Y} · período: {periodo} · {len(movs)} movimentação(ões)"
    movs = sorted(movs, key=lambda x: (x.data_inicio, x.colaborador.nome))
    wb = Workbook()

    # ------------------------------------------------------------ Movimentações (lista completa)
    ws = wb.active
    ws.title = "Movimentações"
    cab = ["Colaborador", "Movimentação", "Saiu de (ativo)", "Foi para (ativo)", "Tipo de engenharia (destino)",
           "UF", "Município", "Início", "Fim", "Dias", "Coordenador", "Observações", "Lançado por"]
    _titulo(ws, "Movimentações de técnicos SST — de onde saiu e para onde foi", gerado, len(cab))
    _cabecalho(ws, 4, cab)
    for i, x in enumerate(movs, start=5):
        origem, destino = de_para(x)
        a = x.ativo
        dias = ((x.data_fim - x.data_inicio).days + 1) if x.data_fim else None
        ws.append([x.colaborador.nome, m.TIPOS_MOVIMENTACAO[x.tipo], origem, destino,
                   m.TIPOS_ENGENHARIA.get(a.tipo_engenharia, "") if a else "", a.uf if a else "",
                   a.municipio if a else "", x.data_inicio, x.data_fim, dias,
                   x.coordenador.nome if x.coordenador else "", x.observacoes,
                   autores.get(x.criado_por_id, "importação (Faturamento)")])
        for col in (8, 9):
            ws.cell(i, col).number_format = "DD/MM/YYYY"
        if not x.ativo_origem and x.tipo in TIPOS_COM_ORIGEM:
            ws.cell(i, 3).font = Font(italic=True, color="98A2B3")
    if movs:
        tabela = Table(displayName="Movimentacoes", ref=f"A4:{get_column_letter(len(cab))}{len(movs) + 4}")
        tabela.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(tabela)
    _larguras(ws, [38, 18, 32, 34, 24, 6, 18, 12, 12, 7, 32, 45, 24])
    ws.freeze_panes = "B5"

    # ------------------------------------------------------------ Transferências (só quem mudou de ativo)
    tr = wb.create_sheet("Transferências")
    cab_t = ["Colaborador", "Saiu de (ativo)", "Foi para (ativo)", "A partir de", "Até", "Dias", "Coordenador"]
    trans = [x for x in movs if x.tipo in TIPOS_COM_ORIGEM]
    _titulo(tr, "Transferências e mobilizações — origem → destino", gerado, len(cab_t))
    _cabecalho(tr, 4, cab_t)
    for i, x in enumerate(trans, start=5):
        origem, destino = de_para(x)
        tr.append([x.colaborador.nome, origem, destino, x.data_inicio, x.data_fim,
                   ((x.data_fim - x.data_inicio).days + 1) if x.data_fim else None,
                   x.coordenador.nome if x.coordenador else ""])
        for col in (4, 5):
            tr.cell(i, col).number_format = "DD/MM/YYYY"
    if trans:
        t = Table(displayName="Transferencias", ref=f"A4:G{len(trans) + 4}")
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium9", showRowStripes=True)
        tr.add_table(t)
    _larguras(tr, [38, 34, 34, 12, 12, 7, 32])
    tr.freeze_panes = "B5"

    # ------------------------------------------------------------ Resumo por ativo (entradas x saídas)
    rs = wb.create_sheet("Resumo por ativo", 0)
    entradas = Counter(x.ativo.nome for x in trans if x.ativo and x.ativo_id != x.ativo_origem_id)
    saidas = Counter(x.ativo_origem.nome for x in trans if x.ativo_origem and x.ativo_id != x.ativo_origem_id)
    saidas += Counter(x.ativo.nome for x in movs if x.tipo == "DESMOBILIZADO" and x.ativo)
    por_tipo = Counter(m.TIPOS_MOVIMENTACAO[x.tipo] for x in movs)
    _titulo(rs, "Resumo das movimentações", gerado, 4)
    _cabecalho(rs, 4, ["Movimentação", "Quantidade", "", ""])
    linha = 5
    for rotulo, q in por_tipo.most_common():
        rs.cell(linha, 1, rotulo)
        rs.cell(linha, 2, q)
        linha += 1
    rs.cell(linha, 1, "Total").font = Font(bold=True)
    rs.cell(linha, 2, len(movs)).font = Font(bold=True)
    linha += 2
    _cabecalho(rs, linha, ["Ativo / obra", "Entradas (chegaram)", "Saídas (saíram)", "Saldo"])
    ativos = sorted(set(entradas) | set(saidas), key=lambda n: (-(entradas[n] + saidas[n]), n))
    for nome in ativos:
        linha += 1
        rs.append([nome, entradas[nome], saidas[nome], entradas[nome] - saidas[nome]])
        for col in range(1, 5):
            rs.cell(linha, col).border = Border(bottom=FINO)
        if linha % 2:
            for col in range(1, 5):
                rs.cell(linha, col).fill = PatternFill("solid", fgColor=CINZA)
    if not ativos:
        rs.cell(linha + 1, 1, "Nenhuma transferência entre ativos no período.")
    _larguras(rs, [40, 20, 18, 10])
    nota = rs.cell(linha + 3, 1, "Origem = ativo do lançamento anterior do colaborador (planilha de Faturamento, "
                                 "aba MOVIMENTAÇÃO). \"Não informado\" = primeiro registro da pessoa na planilha.")
    nota.font = Font(italic=True, color="667085")

    saida = BytesIO()
    wb.save(saida)
    saida.seek(0)
    return saida
