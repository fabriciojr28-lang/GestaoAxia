from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from app import models as m
from app.db import SessionLocal
from app.servicos import recalcular_origens


def _base():
    with SessionLocal() as db:
        co = m.Coordenador(nome="RAFAEL BITU", chave="RAFAEL BITU")
        mos = m.Ativo(nome="SE MOSSORO IV", chave="SE MOSSORO IV", coordenador=co)
        cor = m.Ativo(nome="SE COREMAS", chave="SE COREMAS", coordenador=co)
        delm = m.Ativo(nome="SE DELMIRO GOUVEIA", chave="SE DELMIRO GOUVEIA", coordenador=co)
        c = m.Colaborador(nome="SHIRLEY SILVA", chave="SHIRLEY SILVA", coordenador=co, ativo_atual=mos, situacao="MOBILIZADO")
        # mesma sequência da planilha de Faturamento
        db.add_all([co, mos, cor, delm, c,
                    m.Movimentacao(colaborador=c, tipo="TRANSFERIDO", ativo=mos, data_inicio=date(2026, 8, 13), data_fim=date(2026, 8, 29)),
                    m.Movimentacao(colaborador=c, tipo="TRANSFERIDO", ativo=cor, data_inicio=date(2026, 9, 1), data_fim=date(2026, 10, 2)),
                    m.Movimentacao(colaborador=c, tipo="FOLGA", ativo=mos, data_inicio=date(2026, 10, 2), data_fim=date(2026, 10, 20)),
                    m.Movimentacao(colaborador=c, tipo="TRANSFERIDO", ativo=delm, data_inicio=date(2026, 10, 22), data_fim=date(2026, 10, 30)),
                    m.Movimentacao(colaborador=c, tipo="MOBILIZADO", ativo=mos, data_inicio=date(2026, 11, 3))])
        db.commit()
        recalcular_origens(db)
        db.commit()
        return {"colab": c.id, "mos": mos.id, "cor": cor.id, "delm": delm.id}


def test_origem_pela_linha_do_tempo_e_exportacao(client, admin):
    ids = _base()
    lista = client.get("/api/movimentacoes", headers=admin).json()
    de_para = [(x["tipo"], (x["ativo_origem"] or {}).get("nome"), x["ativo"]["nome"]) for x in reversed(lista)]
    assert de_para == [
        ("TRANSFERIDO", None, "SE MOSSORO IV"),  # primeiro registro: origem não informada
        ("TRANSFERIDO", "SE MOSSORO IV", "SE COREMAS"),
        ("FOLGA", None, "SE MOSSORO IV"),
        ("TRANSFERIDO", "SE MOSSORO IV", "SE DELMIRO GOUVEIA"),
        ("MOBILIZADO", "SE DELMIRO GOUVEIA", "SE MOSSORO IV"),
    ]
    # filtro por ativo traz quem chegou e quem saiu
    coremas = client.get("/api/movimentacoes", params={"ativo_id": ids["cor"]}, headers=admin).json()
    assert len(coremas) == 1
    assert len(client.get("/api/movimentacoes", params={"ativo_id": ids["delm"]}, headers=admin).json()) == 2

    # lançamento manual no meio da linha do tempo recalcula a origem do seguinte
    r = client.post("/api/movimentacoes", json={"colaborador_id": ids["colab"], "tipo": "TRANSFERIDO", "ativo_id": ids["cor"],
                                                "data_inicio": "2026-10-21", "data_fim": "2026-10-21"}, headers=admin)
    assert r.status_code == 201 and r.json()["ativo_origem"]["nome"] == "SE MOSSORO IV"
    delm = next(x for x in client.get("/api/movimentacoes", params={"ativo_id": ids["delm"]}, headers=admin).json()
                if x["ativo"]["nome"] == "SE DELMIRO GOUVEIA")
    assert delm["ativo_origem"]["nome"] == "SE COREMAS"
    client.delete(f"/api/movimentacoes/{r.json()['id']}", headers=admin)
    delm = next(x for x in client.get("/api/movimentacoes", params={"ativo_id": ids["delm"]}, headers=admin).json()
                if x["ativo"]["nome"] == "SE DELMIRO GOUVEIA")
    assert delm["ativo_origem"]["nome"] == "SE MOSSORO IV"

    # primeiro registro: origem informada à mão fica
    with SessionLocal() as db:
        primeiro = db.query(m.Movimentacao).order_by(m.Movimentacao.data_inicio).first()
        pid = primeiro.id
    dados = {"colaborador_id": ids["colab"], "tipo": "TRANSFERIDO", "ativo_id": ids["mos"], "ativo_origem_id": ids["delm"],
             "data_inicio": "2026-08-13", "data_fim": "2026-08-29"}
    assert client.put(f"/api/movimentacoes/{pid}", json=dados, headers=admin).json()["ativo_origem"]["nome"] == "SE DELMIRO GOUVEIA"

    arq = client.get("/api/movimentacoes/exportar", headers=admin)
    assert arq.status_code == 200
    wb = load_workbook(BytesIO(arq.content))
    assert wb.sheetnames == ["Resumo por ativo", "Movimentações", "Transferências"]
    linhas = [r for r in wb["Transferências"].iter_rows(min_row=5, values_only=True)]
    assert ("SHIRLEY SILVA", "SE MOSSORO IV", "SE COREMAS") in [r[:3] for r in linhas]
    resumo = {r[0]: r[1:4] for r in wb["Resumo por ativo"].iter_rows(min_row=1, values_only=True) if r[0]}
    assert resumo["SE COREMAS"] == (1, 0, 1)


def test_historico_de_permanencia(client, admin):
    ids = _base()
    h = client.get("/api/movimentacoes/historico", headers=admin).json()
    assert len(h) == 1 and h[0]["colaborador"] == "SHIRLEY SILVA"
    p = h[0]["periodos"]
    assert [(x["ativo"], x["inicio"], x["fim"], x["dias"]) for x in p[:2]] == [
        ("SE MOSSORO IV", "2026-08-13", "2026-08-29", 17), ("SE COREMAS", "2026-09-01", "2026-10-02", 32)]
    assert p[-1]["em_andamento"] and p[-1]["fim"] is None
    dias = {t["ativo"]: (t["dias_obra"], t["dias_fora"]) for t in h[0]["dias_por_ativo"]}
    assert dias["SE COREMAS"] == (31, 0)  # 02/10 é folga: conta uma vez só, como fora
    # quem esteve em Coremas em setembro
    set_ = client.get("/api/movimentacoes/historico", params={"ativo_id": ids["cor"], "de": "2026-09-01", "ate": "2026-09-30"},
                      headers=admin).json()
    assert len(set_) == 1 and [x["ativo"] for x in set_[0]["periodos"]] == ["SE COREMAS"]
    assert client.get("/api/movimentacoes/historico", params={"ativo_id": ids["cor"], "de": "2026-11-01"}, headers=admin).json() == []
    arq = client.get("/api/movimentacoes/historico/exportar", headers=admin)
    wb = load_workbook(BytesIO(arq.content))
    assert wb.sheetnames == ["Períodos por ativo", "Dias por ativo"]
    assert wb["Períodos por ativo"].cell(5, 3).value == "SE MOSSORO IV"


def test_historico_conta_dias_dentro_do_filtro(client, admin):
    ids = _base()
    h = client.get("/api/movimentacoes/historico", params={"de": "2026-09-15", "ate": "2026-09-30"}, headers=admin).json()[0]
    coremas = next(p for p in h["periodos"] if p["ativo"] == "SE COREMAS")
    assert coremas["dias"] == 32 and coremas["dias_no_periodo"] == 16
    assert {t["ativo"]: t["dias_obra"] for t in h["dias_por_ativo"]} == {"SE COREMAS": 16}


def test_medicao_do_mes_no_fechamento(client, admin):
    _base()
    assert client.post("/api/fechamento/gerar?mes=2026-10-01", headers=admin).status_code == 200
    linha = client.get("/api/fechamento?mes=2026-10-01", headers=admin).json()["linhas"][0]
    md = linha["medicao"]
    assert linha["ativo_atual"] == "SE MOSSORO IV"
    assert [(p["situacao"], p["ativo"], p["de"], p["ate"], p["dias_no_mes"]) for p in md["periodos"]] == [
        ("Transferido (temporário)", "SE COREMAS", "2026-10-01", "2026-10-02", 2),
        ("Folga", "SE MOSSORO IV", "2026-10-02", "2026-10-20", 19),
        ("Transferido (temporário)", "SE DELMIRO GOUVEIA", "2026-10-22", "2026-10-30", 9),
    ]
    # dia 2 é folga (contado uma vez): obra = 1 (Coremas) + 9 (Delmiro)
    assert (md["dias_obra"], md["dias_folga"], md["dias_ferias"]) == (10, 19, 0)
    assert linha["dias_folga"] == 19  # a linha do fechamento usa a mesma conta
    assert [(t["de"], t["para"], t["data"]) for t in md["trocas_ativo"]] == [
        ("SE COREMAS", "SE DELMIRO GOUVEIA", "2026-10-22")]
    assert "SE COREMAS: Transferido (temporário) 01/10–02/10 (2d) → Folga 02/10–20/10 (19d)" in md["trajetoria"]

    r = client.get("/api/fechamento/exportar?mes=2026-10-01", headers=admin)
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames[:3] == ["FECHAMENTO MENSAL", "MEDIÇÃO DO MÊS", "PERÍODOS DO MÊS"]
    med = [c.value for c in wb["MEDIÇÃO DO MÊS"][2]]
    assert med[0] == "SHIRLEY SILVA" and med[2] == "SE MOSSORO IV" and med[6:10] == [10, 19, 0, 0]
    assert wb["PERÍODOS DO MÊS"].max_row == 4
