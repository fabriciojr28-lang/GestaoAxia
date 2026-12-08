import io
from datetime import datetime

from openpyxl import Workbook

from conftest import entrar

CABECALHO = ["Empresa", "Tipo", "Profissional AXIA (Identificou o Quase Acidente)", "Nº do Contrato", "Fornecedor",
             "Classificação", "Diretoria", "Gerência", "Gerência Executiva", "Divisão", "UF", "Instalação",
             "Data Ocorrência", "Segmento", "Gravidade", "Potencial", "Grau de Risco", "Descrição", "Comp. Pela Vida",
             "Dias Perdidos", "Dias Debitados", "Reabilitado", "Agente Causador", "ID"]


def _linha(instalacao, fornecedor, classificacao, data, grau="Médio"):
    return ["AXIA Nordeste", "Terceiro", None, "4500042164", fornecedor, classificacao, "Engenharia", "EEGI", "EEG",
            "EETIN.C", "BA", instalacao, data, "Expansão", "NA", 11, grau, "Descrição do evento",
            "Percepção de Risco", None, None, "Não", "Outros", "A.B.C."]


def _export(linhas) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    ws.append(CABECALHO)
    for linha in linhas:
        ws.append(linha)
    ws.append(["Filtros aplicados:\n_Nova Diretoria é Engenharia"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _enviar(client, headers, conteudo, nome="13.Ocorrências-Base de Dados.xlsx"):
    return client.post("/api/ocorrencias/importar", headers=headers,
                       files={"arquivo": (nome, conteudo, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def test_importa_padroniza_e_liga_ao_ativo(client, admin):
    coord = client.post("/api/coordenadores", json={"nome": "Rogerio Cunha de Andrade"}, headers=admin).json()
    ativo = client.post("/api/ativos", json={"nome": "UHE Paulo Afonso IV", "coordenador_id": coord["id"]},
                        headers=admin).json()
    r = _enviar(client, admin, _export([
        _linha("PA IV", " Voith Hydro", "Quase Acidente", datetime(2026, 11, 25)),
        _linha("UHE PA IV", "VOITH Hydro Services", "Típico com afastamento", datetime(2026, 10, 2), grau="Alto"),
        _linha("BR 316 km 252", "-", "Trajeto sem afastamento", datetime(2025, 3, 1)),
    ]))
    assert r.status_code == 200, r.text
    assert "Ocorrências importadas: 3 (antes: 0)" in r.json()["relatorio"]

    lista = client.get("/api/ocorrencias", headers=admin).json()
    assert [o["data"] for o in lista] == ["2026-11-25", "2026-10-02", "2025-03-01"]
    pa4 = [o for o in lista if o["ativo_id"] == ativo["id"]]
    assert len(pa4) == 2 and {o["instalacao"] for o in pa4} == {"UHE PAULO AFONSO IV"}
    assert {o["fornecedor"] for o in pa4} == {"VOITH HYDRO"} and pa4[0]["coordenador"] == "ROGERIO CUNHA DE ANDRADE"
    assert lista[2]["instalacao"] == "BR 316 KM 252" and lista[2]["fornecedor"] == ""

    # nova versão do export substitui a base inteira
    r = _enviar(client, admin, _export([_linha("SE Icó", "HWM", "Desvio Crítico", datetime(2026, 12, 1))]))
    assert "Ocorrências importadas: 1 (antes: 3)" in r.json()["relatorio"]
    base = client.get("/api/ocorrencias/base", headers=admin).json()
    assert base["total"] == 1 and base["arquivo"].startswith("13.Ocorr") and base["importado_em"].endswith("+00:00")


def test_planilha_errada_e_permissoes(client, admin):
    wb = Workbook()
    wb.active.append(["Nome", "CPF"])
    buf = io.BytesIO()
    wb.save(buf)
    r = _enviar(client, admin, buf.getvalue())
    assert r.status_code == 422 and "faltam as colunas" in r.json()["detail"]
    assert _enviar(client, admin, b"x", nome="dados.csv").status_code == 422

    c = client.post("/api/coordenadores", json={"nome": "Rafael Bitu"}, headers=admin).json()
    client.post("/api/usuarios", json={"email": "r@teste.com", "nome": "Rafael", "perfil": "coordenador",
                                       "coordenador_id": c["id"], "senha": "senha-coord-123"}, headers=admin)
    coord = entrar(client, "r@teste.com", "senha-coord-123")
    assert client.get("/api/ocorrencias", headers=coord).json() == []  # nenhuma obra dele ainda
    assert _enviar(client, coord, _export([])).status_code == 403
    client.post("/api/usuarios", json={"email": "l@teste.com", "nome": "Leitor", "perfil": "leitura",
                                       "senha": "senha-leit-123"}, headers=admin)
    leitura = entrar(client, "l@teste.com", "senha-leit-123")
    assert client.get("/api/ocorrencias", headers=leitura).status_code == 200
    assert _enviar(client, leitura, _export([])).status_code == 403


def test_coordenador_ve_so_ocorrencias_dos_seus_ativos(client, admin):
    c1 = client.post("/api/coordenadores", json={"nome": "Rogerio Cunha de Andrade"}, headers=admin).json()
    c2 = client.post("/api/coordenadores", json={"nome": "Rafael Bitu"}, headers=admin).json()
    client.post("/api/ativos", json={"nome": "UHE Paulo Afonso IV", "coordenador_id": c1["id"]}, headers=admin)
    client.post("/api/ativos", json={"nome": "SE Icó", "coordenador_id": c2["id"]}, headers=admin)
    americo = client.post("/api/coordenadores", json={"nome": "Americo dos Santos"}, headers=admin).json()
    _enviar(client, admin, _export([
        _linha("PA IV", "Voith Hydro", "Quase Acidente", datetime(2026, 11, 25)),
        _linha("SE Icó", "HWM", "Desvio Crítico", datetime(2026, 11, 9)),
        _linha("Sede", "-", "Trajeto sem afastamento", datetime(2026, 1, 9)),
        _linha("SPE NOVA ERA CEARÁ (LOTE 03)", "CCEE", "Típico com afastamento", datetime(2026, 11, 18)),
    ]))
    client.post("/api/usuarios", json={"email": "rog@teste.com", "nome": "Rogerio", "perfil": "coordenador",
                                       "coordenador_id": c1["id"], "senha": "senha-coord-123"}, headers=admin)
    rogerio = entrar(client, "rog@teste.com", "senha-coord-123")
    lista = client.get("/api/ocorrencias", headers=rogerio).json()
    assert [o["instalacao"] for o in lista] == ["UHE PAULO AFONSO IV"]
    assert client.get("/api/ocorrencias/base", headers=rogerio).json()["total"] == 1
    assert client.get("/api/ocorrencias/base", headers=admin).json()["total"] == 4

    # LOTE 03 não é um ativo, mas é do Américo pela instalação
    client.post("/api/usuarios", json={"email": "am@teste.com", "nome": "Americo", "perfil": "coordenador",
                                       "coordenador_id": americo["id"], "senha": "senha-coord-123"}, headers=admin)
    lote = client.get("/api/ocorrencias", headers=entrar(client, "am@teste.com", "senha-coord-123")).json()
    assert [(o["instalacao"], o["coordenador"]) for o in lote] == [("LOTE 03 – NOVA ERA CEARÁ", "AMERICO DOS SANTOS")]
