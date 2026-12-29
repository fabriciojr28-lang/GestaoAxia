"""Planilha de ativos para enviar (gerência, fiscalização…): Dashboard, Ativos e Equipe SST.

Segue os mesmos filtros da aba Ativos. Só dados de trabalho: nada de CPF nem contato pessoal.
"""
from datetime import date, datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .texto import chave_busca

AZUL = "1F3A5F"
AZUL_CLARO = "E8EEF7"
CINZA = "F4F6FA"
VERMELHO_CLARO = "FDE2E1"
BORDA = Border(*(Side(style="thin", color="D5DBE5"),) * 4)
TITULO = Font(bold=True, size=16, color=AZUL)
SUBTITULO = Font(bold=True, size=12, color=AZUL)
CAB = Font(bold=True, color="FFFFFF")
FUNDO_CAB = PatternFill("solid", fgColor=AZUL)
SUAVE = Font(color="5B6B82", size=9)
ENG = {**m.TIPOS_ENGENHARIA, "": "Não informado"}


def _filtrar(ativos: list[dict], f: dict) -> list[dict]:
    termo = chave_busca(f.get("q") or "")
    saida = []
    for a in ativos:
        if f.get("em_uso") is not None and a["em_uso"] != f["em_uso"]:
            continue
        if f.get("engenharia") and a["tipo_engenharia"] != f["engenharia"]:
            continue
        if f.get("coordenador_id") and a["coordenador_id"] != f["coordenador_id"]:
            continue
        if f.get("situacao_obra") and a["situacao_obra"] != f["situacao_obra"]:
            continue
        if f.get("uf") and a["uf"] != f["uf"]:
            continue
        if termo and termo not in chave_busca(f"{a['nome']} {a['municipio']} {a['numero_contrato']}"):
            continue
        saida.append(a)
    return saida


def _qtd_tecnicos(lista) -> int:
    """Pessoas diferentes: quem atende mais de um ativo conta uma vez só no total."""
    return len({cid for a in lista for cid in a["colaborador_ids"]})


def _por_tecnico(efetivo, tecnicos):
    return round(efetivo / tecnicos) if efetivo and tecnicos else None


def _cabecalho(ws, linha, col, titulos):
    for i, t in enumerate(titulos):
        c = ws.cell(linha, col + i, t)
        c.font, c.fill, c.border = CAB, FUNDO_CAB, BORDA
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _linha(ws, linha, col, valores, destaque=False):
    for i, v in enumerate(valores):
        c = ws.cell(linha, col + i, v)
        c.border = BORDA
        c.alignment = Alignment(vertical="center", horizontal="left" if i == 0 else "center")
        if destaque:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor=AZUL_CLARO)


def _agrupado(ativos, chave):
    grupos: dict[str, list] = {}
    for a in ativos:
        grupos.setdefault(chave(a), []).append(a)
    return grupos


def _resumo_grupo(lista):
    efetivo = sum(a["efetivo"] or 0 for a in lista)
    tecnicos = _qtd_tecnicos(lista)
    return [len(lista), efetivo, tecnicos, _por_tecnico(efetivo, tecnicos),
            sum(1 for a in lista if a["efetivo"] and not a["colaboradores"]), sum(a["pendencias_abertas"] for a in lista)]


def _tabela_resumo(ws, linha, titulo, nome_col, grupos, ordem=None):
    """Escreve uma tabela de resumo e devolve (linha seguinte, primeira linha de dados, última linha de dados)."""
    ws.cell(linha, 1, titulo).font = SUBTITULO
    linha += 1
    _cabecalho(ws, linha, 1, [nome_col, "Ativos", "Efetivo nas obras", "Técnicos SST", "Trabalhadores por técnico",
                              "Obras com efetivo e sem técnico", "Pendências abertas"])
    chaves = ordem or sorted(grupos, key=lambda k: (-len(grupos[k]), k))
    inicio = linha + 1
    todos = []
    for k in chaves:
        if k not in grupos:
            continue
        linha += 1
        todos += grupos[k]
        _linha(ws, linha, 1, [k, *_resumo_grupo(grupos[k])])
    linha += 1
    _linha(ws, linha, 1, ["Total", *_resumo_grupo(todos)], destaque=True)
    return linha + 2, inicio, linha - 1


def _grafico(ws, titulo, cats_ref, dados_ref, ancora, altura=7.5, largura=15):
    g = BarChart()
    g.type = "bar"
    g.style = 10
    g.title = titulo
    g.legend = None
    g.add_data(dados_ref, titles_from_data=False)
    g.set_categories(cats_ref)
    g.series[0].graphicalProperties.solidFill = "257DE0"
    g.series[0].graphicalProperties.line.noFill = True
    g.dataLabels = DataLabelList()
    g.dataLabels.showVal = True
    g.y_axis.majorGridlines = None
    g.x_axis.scaling.orientation = "maxMin"  # maior em cima, na ordem da tabela
    g.y_axis.delete = True
    g.height, g.width = altura, largura
    ws.add_chart(g, ancora)


def _dashboard(ws, ativos, filtros, coordenadores):
    agora = datetime.now(ZoneInfo("America/Recife"))
    hoje = agora.date()
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Relatório de ativos — Gestão SST"
    ws["A1"].font = TITULO
    descr = []
    if filtros.get("engenharia"):
        descr.append(f"Engenharia: {ENG.get(filtros['engenharia'])}")
    if filtros.get("coordenador_id"):
        descr.append(f"Coordenador: {coordenadores.get(filtros['coordenador_id'], '')}")
    if filtros.get("situacao_obra"):
        descr.append(f"Situação: {m.SITUACOES_OBRA.get(filtros['situacao_obra'], filtros['situacao_obra'])}")
    if filtros.get("uf"):
        descr.append(f"UF: {filtros['uf']}")
    if filtros.get("q"):
        descr.append(f"Busca: {filtros['q']}")
    descr.append("Só ativos em uso" if filtros.get("em_uso") else "Ativos em uso e fora de uso" if filtros.get("em_uso") is None
                 else "Só ativos fora de uso")
    ws["A2"] = f"Gerado em {agora:%d/%m/%Y %H:%M} · " + " · ".join(descr)
    ws["A2"].font = SUAVE

    efetivo = sum(a["efetivo"] or 0 for a in ativos)
    tecnicos = _qtd_tecnicos(ativos)
    sem_tec = sum(1 for a in ativos if a["efetivo"] and not a["colaboradores"])
    ate = (hoje + timedelta(days=90)).isoformat()
    energ = [a for a in ativos if a["energizacao_prevista"] and hoje.isoformat() <= a["energizacao_prevista"] <= ate]
    kpis = [("Ativos", len(ativos)), ("Efetivo nas obras", efetivo), ("Técnicos SST mobilizados", tecnicos),
            ("Trabalhadores por técnico", _por_tecnico(efetivo, tecnicos) or "—"),
            ("Obras com efetivo e sem técnico", sem_tec), ("Pendências abertas", sum(a["pendencias_abertas"] for a in ativos)),
            ("Energizações em 90 dias", len(energ))]
    for i, (rotulo, valor) in enumerate(kpis):
        col = 1 + i
        r = ws.cell(4, col, rotulo)
        r.font, r.alignment = Font(size=9, bold=True, color="5B6B82"), Alignment(wrap_text=True, vertical="top")
        v = ws.cell(5, col, valor)
        alerta = rotulo == "Obras com efetivo e sem técnico" and sem_tec
        v.font = Font(size=20, bold=True, color="C0392B" if alerta else AZUL)
        for c in (r, v):
            c.fill = PatternFill("solid", fgColor=VERMELHO_CLARO if alerta else AZUL_CLARO)
            c.border = BORDA
        v.number_format = "#,##0"
    ws.row_dimensions[4].height = 30
    ws.row_dimensions[5].height = 34

    linha = 7
    graficos = []
    for titulo, nome_col, chave, ordem in [
        ("Por tipo de engenharia", "Tipo de engenharia", lambda a: ENG.get(a["tipo_engenharia"], "Não informado"),
         [*m.TIPOS_ENGENHARIA.values(), "Não informado"]),
        ("Por coordenador", "Coordenador", lambda a: (a.get("coordenador") or {}).get("nome") or "Sem coordenador", None),
        ("Por situação da obra", "Situação da obra", lambda a: m.SITUACOES_OBRA.get(a["situacao_obra"], "Não informado"), None),
        ("Por UF", "UF", lambda a: a["uf"] or "Não informada", None),
    ]:
        topo = linha
        linha, ini, fim = _tabela_resumo(ws, linha, titulo, nome_col, _agrupado(ativos, chave), ordem)
        if fim >= ini:
            graficos.append((titulo, ini, fim, topo))

    # gráficos ao lado das tabelas: efetivo por grupo
    for titulo, ini, fim, topo in graficos[:3]:
        _grafico(ws, f"Efetivo nas obras — {titulo.lower()}", Reference(ws, min_col=1, min_row=ini, max_row=fim),
                 Reference(ws, min_col=3, min_row=ini, max_row=fim), f"I{topo}",
                 altura=max(4.5, 1.0 * (fim - ini + 1) + 2.5))

    ws.cell(linha, 1, "Próximas energizações (90 dias)").font = SUBTITULO
    linha += 1
    _cabecalho(ws, linha, 1, ["Ativo", "Energização prevista", "Tipo de engenharia", "Coordenador", "Situação da obra"])
    for a in sorted(energ, key=lambda a: a["energizacao_prevista"]):
        linha += 1
        _linha(ws, linha, 1, [a["nome"], date.fromisoformat(a["energizacao_prevista"]), ENG.get(a["tipo_engenharia"]),
                              (a.get("coordenador") or {}).get("nome", ""), m.SITUACOES_OBRA.get(a["situacao_obra"], "")])
        ws.cell(linha, 2).number_format = "DD/MM/YYYY"
    if not energ:
        linha += 1
        ws.cell(linha, 1, "Nenhuma energização prevista nos próximos 90 dias.").font = SUAVE
    linha += 2
    sem = [a for a in ativos if a["efetivo"] and not a["colaboradores"]]
    ws.cell(linha, 1, "Obras com efetivo e sem técnico SST mobilizado").font = SUBTITULO
    linha += 1
    _cabecalho(ws, linha, 1, ["Ativo", "Efetivo", "Tipo de engenharia", "Coordenador", "Situação da obra"])
    for a in sorted(sem, key=lambda a: -(a["efetivo"] or 0)):
        linha += 1
        _linha(ws, linha, 1, [a["nome"], a["efetivo"], ENG.get(a["tipo_engenharia"]),
                              (a.get("coordenador") or {}).get("nome", ""), m.SITUACOES_OBRA.get(a["situacao_obra"], "")])
    if not sem:
        linha += 1
        ws.cell(linha, 1, "Todas as obras com efetivo têm técnico mobilizado.").font = SUAVE

    for col, w in zip("ABCDEFG", [34, 14, 16, 16, 16, 18, 14]):
        ws.column_dimensions[col].width = w


COLUNAS_ATIVOS = [
    ("Nº Contrato", 14), ("Ativo", 32), ("Tipo de engenharia", 20), ("Tipo de ativo", 16), ("UF", 6), ("Município", 22),
    ("Coordenador", 30), ("Situação da obra", 20), ("Situação TST", 16), ("Efetivo da obra", 12), ("Técnicos SST", 11),
    ("Trabalhadores por técnico", 13), ("Pendências abertas", 12), ("Início da obra", 12), ("Energização prevista", 13),
    ("Finalização da obra", 13), ("Construtora", 28), ("Gestor Axia", 26), ("Telefone gestor Axia", 16),
    ("Gestor fiscalização", 26), ("Telefone fiscalização", 16), ("Técnico SST (Matriz)", 30), ("Em uso", 8),
    ("Observações", 40),
]


def _aba_ativos(ws, ativos):
    _cabecalho(ws, 1, 1, [c for c, _ in COLUNAS_ATIVOS])
    dt = lambda v: date.fromisoformat(v) if v else None  # noqa: E731
    for i, a in enumerate(sorted(ativos, key=lambda a: (ENG.get(a["tipo_engenharia"]), a["nome"])), start=2):
        valores = [
            a["numero_contrato"], a["nome"], ENG.get(a["tipo_engenharia"]), m.TIPOS_ATIVO.get(a["tipo_ativo"], a["tipo_ativo"]),
            a["uf"], a["municipio"], (a.get("coordenador") or {}).get("nome", ""),
            m.SITUACOES_OBRA.get(a["situacao_obra"], a["situacao_obra"]), m.SITUACOES_TST.get(a["situacao_tst"], a["situacao_tst"]),
            a["efetivo"], a["colaboradores"], _por_tecnico(a["efetivo"], a["colaboradores"]), a["pendencias_abertas"],
            dt(a["inicio_obra"]), dt(a["energizacao_prevista"]), dt(a["finalizacao_obra"]), a["construtora"], a["gestor_axia"],
            a["telefone_gestor_axia"], a["gestor_fiscalizacao"], a["telefone_fiscalizacao"], a["tecnico_sst"],
            "Sim" if a["em_uso"] else "Não", a["observacoes"],
        ]
        for j, v in enumerate(valores, start=1):
            c = ws.cell(i, j, v)
            c.border = BORDA
            if j in (14, 15, 16):
                c.number_format = "DD/MM/YYYY"
        if a["efetivo"] and not a["colaboradores"]:
            ws.cell(i, 11).fill = PatternFill("solid", fgColor=VERMELHO_CLARO)
    for j, (_, w) in enumerate(COLUNAS_ATIVOS, start=1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "C2"
    fim = len(ativos) + 1
    if ativos:
        ws.add_table(Table(displayName="Ativos", ref=f"A1:{get_column_letter(len(COLUNAS_ATIVOS))}{fim}",
                           tableStyleInfo=TableStyleInfo(name="TableStyleLight9", showRowStripes=True)))
        ws.conditional_formatting.add(f"J2:J{fim}", DataBarRule(start_type="min", end_type="max", color="257DE0"))


def _aba_equipe(ws, db: Session, ativos):
    ids = {a["id"]: a for a in ativos}
    colabs = db.scalars(select(m.Colaborador).where(m.Colaborador.situacao != "DESMOBILIZADO")).all()
    cab = ["Ativo", "Tipo de engenharia", "Coordenador do ativo", "Técnico SST", "Função", "Matrícula", "Situação",
           "Telefone corporativo", "E-mail corporativo", "Vínculo"]
    _cabecalho(ws, 1, 1, cab)
    linhas = sorted(((ids[x.id], c) for c in colabs for x in c.ativos_vinculados if x.id in ids),
                    key=lambda par: (par[0]["nome"], par[1].nome))
    for i, (a, c) in enumerate(linhas, start=2):
        for j, v in enumerate([a["nome"], ENG.get(a["tipo_engenharia"]), (a.get("coordenador") or {}).get("nome", ""),
                               c.nome, c.funcao, c.matricula, m.SITUACOES_COLABORADOR.get(c.situacao, c.situacao),
                               c.telefone_corporativo, c.email_corporativo,
                               "Principal" if a["id"] == c.ativo_atual_id else "Adicional"], start=1):
            ws.cell(i, j, v).border = BORDA
    for j, w in enumerate([32, 20, 30, 34, 26, 12, 14, 18, 32, 12], start=1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A2"
    if linhas:
        ws.add_table(Table(displayName="EquipeSST", ref=f"A1:J{len(linhas) + 1}",
                           tableStyleInfo=TableStyleInfo(name="TableStyleLight9", showRowStripes=True)))


def planilha_ativos(db: Session, resumo: list[dict], filtros: dict) -> BytesIO:
    ativos = _filtrar(resumo, filtros)
    coordenadores = {c.id: c.nome for c in db.scalars(select(m.Coordenador))}
    wb = Workbook()
    _dashboard(wb.active, ativos, filtros, coordenadores)
    wb.active.title = "Dashboard"
    _aba_ativos(wb.create_sheet("Ativos"), ativos)
    _aba_equipe(wb.create_sheet("Equipe SST"), db, ativos)
    for ws in wb.worksheets:
        ws.sheet_properties.tabColor = AZUL
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer

