from datetime import date

from app import models as m
from app.db import SessionLocal
from conftest import entrar


def _cenario(client, admin):
    with SessionLocal() as db:
        americo = m.Coordenador(nome="AMERICO DOS SANTOS", chave="AMERICO DOS SANTOS")
        outro = m.Coordenador(nome="RAFAEL BITU", chave="RAFAEL BITU")
        lote = m.Ativo(nome="LT NOVA ERA CEARA", chave="LT NOVA ERA CEARA", coordenador=americo, em_uso=True)
        fora = m.Ativo(nome="SE ALAGOINHAS", chave="SE ALAGOINHAS", coordenador=outro, em_uso=True)
        hwm = m.Contratada(nome="HWM", chave="HWM")
        ana = m.Colaborador(nome="ANA LOPES", chave="ANA LOPES", coordenador=americo, ativo_atual=lote, situacao="MOBILIZADO")
        bia = m.Colaborador(nome="BIA SOUZA", chave="BIA SOUZA", coordenador=outro, ativo_atual=fora, situacao="MOBILIZADO")
        db.add_all([americo, outro, lote, fora, hwm, ana, bia,
                    m.RegistroPRO(contratada=hwm, ativo=lote, coordenador=americo, data=date(2026, 7, 1), atividade="Do lote"),
                    m.RegistroPRO(contratada=hwm, ativo=fora, coordenador=outro, data=date(2026, 7, 1), atividade="De fora"),
                    m.FechamentoMensal(mes=date(2026, 7, 1), colaborador=ana, ativo=lote, coordenador=americo),
                    m.FechamentoMensal(mes=date(2026, 7, 1), colaborador=bia, ativo=fora, coordenador=outro)])
        db.commit()
        ids = {"americo": americo.id, "outro": outro.id, "lote": lote.id, "fora": fora.id, "hwm": hwm.id}
    r = client.post("/api/usuarios", json={"email": "lote3@teste.com", "nome": "Gestora Lote 03", "perfil": "gestor_lote",
                                           "coordenador_id": ids["americo"], "senha": "senha-lote-123"}, headers=admin)
    assert r.status_code == 201, r.text
    return ids, entrar(client, "lote3@teste.com", "senha-lote-123")


def test_administrador_de_lote_ve_so_o_lote(client, admin):
    ids, lote = _cenario(client, admin)
    sem_coord = client.post("/api/usuarios", json={"email": "x@teste.com", "nome": "X", "perfil": "gestor_lote",
                                                   "senha": "senha-lote-123"}, headers=admin)
    assert sem_coord.status_code == 422

    painel = client.get("/api/painel", params={"mes": "2026-07-01"}, headers=lote).json()
    assert painel["obras"]["em_uso"] == 1 and painel["efetivo"]["total"] == 1
    assert painel["pro"]["registros"] == 1 and [c["nome"] for c in painel["coordenadores"]] == ["AMERICO DOS SANTOS"]
    assert painel["fechamento"]["linhas"] == 1
    assert [a["nome"] for a in client.get("/api/ativos/resumo", headers=lote).json()] == ["LT NOVA ERA CEARA"]
    assert [c["nome"] for c in client.get("/api/colaboradores", headers=lote).json()] == ["ANA LOPES"]
    assert [r["atividade"] for r in client.get("/api/pro", headers=lote).json()] == ["Do lote"]
    assert len(client.get("/api/fechamento", params={"mes": "2026-07-01"}, headers=lote).json()["linhas"]) == 1
    assert client.get("/api/ativos/exportar", headers=lote).status_code == 200
    # o admin geral continua vendo tudo
    assert client.get("/api/painel", params={"mes": "2026-07-01"}, headers=admin).json()["obras"]["em_uso"] == 2


def test_administrador_de_lote_alimenta_so_o_lote(client, admin):
    ids, lote = _cenario(client, admin)
    # ativo novo nasce no lote, mesmo pedindo outro coordenador
    novo = client.post("/api/ativos", json={"nome": "SE NOVA DO LOTE", "coordenador_id": ids["outro"]}, headers=lote)
    assert novo.status_code == 201 and novo.json()["coordenador_id"] == ids["americo"]
    fora = client.get("/api/ativos", headers=admin).json()
    fora = next(a for a in fora if a["id"] == ids["fora"])
    assert client.put(f"/api/ativos/{ids['fora']}", json={**fora, "efetivo": 99}, headers=lote).status_code == 404

    reg = {"contratada_id": ids["hwm"], "ativo_id": ids["lote"], "data": "2026-07-02", "atividade": "Montagem", "apr": "OK"}
    assert client.post("/api/pro", json=reg, headers=lote).status_code == 201
    assert client.post("/api/pro", json={**reg, "ativo_id": ids["fora"]}, headers=lote).status_code == 403
    pro_fora = next(r for r in client.get("/api/pro", headers=admin).json() if r["atividade"] == "De fora")
    assert client.delete(f"/api/pro/{pro_fora['id']}", headers=lote).status_code == 404

    p = client.post("/api/pendencias", json={"titulo": "Conferir EPI", "coordenador_id": ids["outro"]}, headers=lote)
    assert p.status_code == 201 and p.json()["coordenador"]["id"] == ids["americo"]

    linhas = client.get("/api/fechamento", params={"mes": "2026-07-01"}, headers=admin).json()["linhas"]
    da_bia = next(x for x in linhas if x["colaborador"]["nome"] == "BIA SOUZA") if isinstance(linhas[0].get("colaborador"), dict) \
        else next(x for x in linhas if x["coordenador_id"] == ids["outro"])
    assert client.delete(f"/api/fechamento/{da_bia['id']}", headers=lote).status_code == 404

    # gerar o fechamento do mês: só a equipe do lote
    r = client.post("/api/fechamento/gerar", params={"mes": "2026-08-01"}, headers=lote)
    assert r.status_code == 200, r.text
    agosto = client.get("/api/fechamento", params={"mes": "2026-08-01"}, headers=admin).json()["linhas"]
    assert len(agosto) == 1

    # o que continua só da equipe interna: importações, usuários, fechar mês
    assert client.get("/api/usuarios", headers=lote).status_code == 403
    assert client.get("/api/acoes-incidente", headers=lote).status_code == 403
