"""Técnico vinculado a mais de um ativo: obra principal (cadastro) + ativos adicionais da mesma equipe."""
from io import BytesIO

from openpyxl import load_workbook

from conftest import entrar
from test_tecnico import _base


def _cenario(client, admin):
    x = _base(client, admin)
    x["gama"] = client.post("/api/ativos", json={"nome": "SE Gama", "coordenador_id": x["a"]["id"]}, headers=admin).json()
    client.put(f"/api/acessos-tecnicos/{x['joao']['id']}", json={"email": "joao@teste.com", "senha": "senha-tec-123"}, headers=admin)
    x["t"] = entrar(client, "joao@teste.com", "senha-tec-123")
    x["url"] = f"/api/colaboradores/{x['joao']['id']}/ativos"
    return x


def _vincular(client, x, *nomes, quem="coord"):
    return client.put(x["url"], json={"ativos_ids": [x[n]["id"] for n in nomes]}, headers=x[quem])


def test_tecnico_ve_e_atualiza_os_dois_ativos(client, admin):
    x = _cenario(client, admin)
    alfa, beta, gama = (x[n]["id"] for n in ("alfa", "beta", "gama"))
    r = _vincular(client, x, "alfa", "gama")  # a principal enviada junto é ignorada
    assert r.status_code == 200, r.text
    assert r.json()["ativo_atual"]["id"] == alfa and [a["id"] for a in r.json()["ativos_extras"]] == [gama]

    obra = client.get("/api/minha-obra", headers=x["t"]).json()
    assert obra["ativo"]["id"] == alfa and [(o["id"], o["principal"]) for o in obra["obras"]] == [(alfa, True), (gama, False)]
    obra = client.get("/api/minha-obra", params={"ativo_id": gama}, headers=x["t"]).json()
    assert obra["ativo"]["id"] == gama and [e["nome"] for e in obra["equipe"]] == ["JOAO TECNICO"]
    assert client.get("/api/minha-obra", params={"ativo_id": beta}, headers=x["t"]).json()["ativo"]["id"] == alfa

    assert client.put("/api/minha-obra/efetivo", params={"ativo_id": gama}, json={"efetivo": 33}, headers=x["t"]).status_code == 200
    assert client.put("/api/minha-obra/efetivo", params={"ativo_id": beta}, json={"efetivo": 1}, headers=x["t"]).status_code == 409
    efetivos = {a["nome"]: a["efetivo"] for a in client.get("/api/ativos", headers=admin).json()}
    assert efetivos == {"SE ALFA": None, "SE BETA": None, "SE GAMA": 33}

    ct = client.post("/api/contratadas", json={"nome": "HWM"}, headers=admin).json()["id"]
    corpo = {"data_documento": "2026-07-01", "contratada_id": ct, "atividade": "Içamento"}
    for ativo, esperado in ((gama, 201), (beta, 409)):
        assert client.post("/api/minha-obra/pro", data={**corpo, "ativo_id": ativo}, headers=x["t"],
                           files={"arquivo_apr": ("a.pdf", b"%PDF", "application/pdf")}).status_code == esperado
    novo = client.get("/api/pro-documentos/novos", headers=x["coord"]).json()[0]
    assert novo["ativo_id"] == gama
    assert client.get(f"/api/minha-obra/pro/documentos/{novo['envios'][0]['id']}/arquivo", headers=x["t"]).status_code == 200

    # tirou o vínculo: perde o acesso; tudo fica no histórico
    assert _vincular(client, x).json()["ativos_extras"] == []
    assert client.put("/api/minha-obra/efetivo", params={"ativo_id": gama}, json={"efetivo": 1}, headers=x["t"]).status_code == 409
    hist = [h for h in client.get("/api/alteracoes", headers=x["coord"]).json() if h["campo"] == "Ativos adicionais"]
    assert [(h["valor_antigo"], h["valor_novo"]) for h in hist] == [("SE GAMA", ""), ("", "SE GAMA")]


def test_conta_em_cada_ativo_e_uma_vez_no_total(client, admin):
    x = _cenario(client, admin)
    _vincular(client, x, "gama")
    resumo = {a["nome"]: a for a in client.get("/api/ativos/meus", headers=x["coord"]).json()}
    assert {n: a["colaboradores"] for n, a in resumo.items()} == {"SE ALFA": 1, "SE GAMA": 1}
    assert resumo["SE ALFA"]["colaborador_ids"] == resumo["SE GAMA"]["colaborador_ids"]
    wb = load_workbook(BytesIO(client.get("/api/ativos/exportar", headers=admin).content))
    ws = wb["Dashboard"]
    kpis = {ws.cell(4, c).value: ws.cell(5, c).value for c in range(1, 8)}
    assert kpis["Técnicos SST mobilizados"] == 2  # João (2 ativos) e Maria
    equipe = [(l[0], l[3], l[9]) for l in wb["Equipe SST"].iter_rows(min_row=2, values_only=True)]
    assert equipe == [("SE ALFA", "JOAO TECNICO", "Principal"), ("SE BETA", "MARIA OUTRA", "Principal"),
                      ("SE GAMA", "JOAO TECNICO", "Adicional")]


def test_so_ativos_da_propria_equipe(client, admin):
    x = _cenario(client, admin)
    x["admin"] = admin
    assert _vincular(client, x, "beta").status_code == 403
    assert _vincular(client, x, "beta", quem="admin").status_code == 422
    assert _vincular(client, x, "gama", quem="t").status_code == 403
    maria = f"/api/colaboradores/{x['maria']['id']}/ativos"
    assert client.put(maria, json={"ativos_ids": [x["alfa"]["id"]]}, headers=x["coord"]).status_code == 404


def test_vinculo_cai_ao_mudar_de_equipe_ou_desmobilizar(client, admin):
    x = _cenario(client, admin)

    def mover(tipo, ativo, dia):
        r = client.post("/api/movimentacoes", json={"colaborador_id": x["joao"]["id"], "tipo": tipo, "data_inicio": dia,
                                                    "ativo_id": x[ativo]["id"] if ativo else None}, headers=admin)
        assert r.status_code == 201, r.text
        c = client.get(f"/api/colaboradores/{x['joao']['id']}", headers=admin).json()
        return (c["ativo_atual"]["nome"], [a["nome"] for a in c["ativos_extras"]])

    _vincular(client, x, "gama")
    assert mover("MOBILIZADO", "beta", "2026-07-01") == ("SE BETA", [])
    assert mover("MOBILIZADO", "alfa", "2026-07-02") == ("SE ALFA", [])  # voltou: o vínculo antigo não ressuscita
    _vincular(client, x, "gama")
    assert mover("DESMOBILIZADO", None, "2026-07-03")[1] == []
    assert client.get("/api/minha-obra", headers=x["t"]).json()["ativo"] is None
    assert _vincular(client, x, "gama").status_code == 409


def test_mesclar_ativos_nao_repete_vinculo(client, admin):
    x = _cenario(client, admin)
    delta = client.post("/api/ativos", json={"nome": "SE Delta", "coordenador_id": x["a"]["id"]}, headers=admin).json()
    x["delta"] = delta
    _vincular(client, x, "gama", "delta")
    r = client.post(f"/api/ativos/{x['gama']['id']}/mesclar/{delta['id']}", headers=admin)
    assert r.status_code == 200, r.text
    c = client.get(f"/api/colaboradores/{x['joao']['id']}", headers=admin).json()
    assert [a["nome"] for a in c["ativos_extras"]] == ["SE DELTA"]
