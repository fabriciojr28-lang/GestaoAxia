from conftest import entrar


def _base(client, admin):
    a = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador B"}, headers=admin).json()
    alfa = client.post("/api/ativos", json={"nome": "SE Alfa", "coordenador_id": a["id"]}, headers=admin).json()
    gama = client.post("/api/ativos", json={"nome": "SE Gama", "coordenador_id": a["id"]}, headers=admin).json()
    beta = client.post("/api/ativos", json={"nome": "SE Beta", "coordenador_id": b["id"]}, headers=admin).json()
    client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coord A", "perfil": "coordenador",
                                       "coordenador_id": a["id"], "senha": "senha-coord-123"}, headers=admin)
    return dict(a=a, b=b, alfa=alfa, gama=gama, beta=beta, coord=entrar(client, "a@teste.com", "senha-coord-123"))


def _agenda(client, h, **params):
    r = client.get("/api/agenda", params=params, headers=h)
    assert r.status_code == 200, r.text
    return sorted((p["tipo"], p["data_inicio"][-2:], p["data_fim"][-2:], (p["ativo"] or {}).get("nome")) for p in r.json())


def test_agenda_de_visitas(client, admin):
    x = _base(client, admin)
    c = x["coord"]
    item = lambda tipo, ini, fim, ativo=None, h=c, **k: client.post("/api/agenda", json={  # noqa: E731
        "tipo": tipo, "ativo_id": ativo, "data_inicio": f"2027-01-{ini:02d}", "data_fim": f"2027-01-{fim:02d}", **k},
        headers=h)
    assert item("VISITA", 4, 6, x["alfa"]["id"]).status_code == 201
    assert item("VISITA", 5, 5, x["gama"]["id"]).status_code == 201   # dois ativos no mesmo dia: convivem
    assert item("VISITA", 7, 8, x["alfa"]["id"]).status_code == 201   # colada na anterior: junta
    assert _agenda(client, c) == [("VISITA", "04", "08", "SE ALFA"), ("VISITA", "05", "05", "SE GAMA")]
    assert item("FOLGA", 5, 6).status_code == 403                      # coordenador só informa visitas
    assert item("FOLGA", 5, 6, h=admin, coordenador_id=x["a"]["id"]).status_code == 201  # folga ocupa o dia inteiro
    assert _agenda(client, c) == [("FOLGA", "05", "06", None), ("VISITA", "04", "04", "SE ALFA"),
                                  ("VISITA", "07", "08", "SE ALFA")]
    assert item("VISITA", 6, 6, x["gama"]["id"]).status_code == 201   # visita tira a folga do dia
    assert ("FOLGA", "05", "05", None) in _agenda(client, c)
    r = client.post("/api/agenda/limpar", json={"data_inicio": "2027-01-01", "data_fim": "2027-01-31",
                                                "ativo_id": x["alfa"]["id"]}, headers=c)
    assert r.json()["alterados"] == 2
    assert _agenda(client, c) == [("FOLGA", "05", "05", None), ("VISITA", "06", "06", "SE GAMA")]

    # regras de acesso
    assert item("VISITA", 10, 10, x["beta"]["id"]).status_code == 403           # ativo de outro coordenador
    assert item("VISITA", 10, 10).status_code == 422                            # visita sem ativo
    assert item("VISITA", 10, 10, x["beta"]["id"], h=admin).status_code == 422  # interno sem coordenador
    r = item("VISITA", 10, 12, x["beta"]["id"], h=admin, coordenador_id=x["b"]["id"])
    assert r.status_code == 201
    assert len(_agenda(client, c)) == 2 and len(_agenda(client, admin)) == 3    # coordenador só vê a dele
    assert client.delete(f"/api/agenda/{r.json()['id']}", headers=c).status_code == 404
    assert client.delete(f"/api/agenda/{r.json()['id']}", headers=admin).status_code == 204
    folga = next(p for p in client.get("/api/agenda", headers=admin).json() if p["tipo"] == "FOLGA")
    assert client.delete(f"/api/agenda/{folga['id']}", headers=c).status_code == 404  # não mexe na folga
    r = client.post("/api/agenda/limpar", json={"data_inicio": "2027-01-01", "data_fim": "2027-01-31"}, headers=c)
    assert r.json()["alterados"] == 1 and _agenda(client, c) == [("FOLGA", "05", "05", None)]


def test_ativo_finalizado_sai_do_cronograma(client, admin):
    x = _base(client, admin)
    c = x["coord"]
    corpo = {"tipo": "VISITA", "ativo_id": x["gama"]["id"], "data_inicio": "2027-02-01", "data_fim": "2027-02-03"}
    assert client.post("/api/agenda", json=corpo, headers=c).status_code == 201
    assert client.post("/api/agenda", json={**corpo, "ativo_id": x["alfa"]["id"]}, headers=c).status_code == 201
    gama = client.get("/api/ativos", headers=admin).json()
    gama = next(a for a in gama if a["id"] == x["gama"]["id"])
    r = client.put(f"/api/ativos/{gama['id']}", json={**{k: v for k, v in gama.items() if v is not None},
                   "situacao_obra": "FINALIZADO"}, headers=admin)
    assert r.status_code == 200, r.text
    # some do cronograma do coordenador e da equipe interna, e não aceita visita nova
    assert [p[3] for p in _agenda(client, c)] == ["SE ALFA"]
    assert [p[3] for p in _agenda(client, admin)] == ["SE ALFA"]
    eq = client.get("/api/programacao/equipe", headers=c).json()
    assert {a["nome"]: a["em_andamento"] for a in eq["ativos"]} == {"SE ALFA": True, "SE GAMA": False}
    r = client.post("/api/agenda", json={**corpo, "data_inicio": "2027-02-10", "data_fim": "2027-02-10"}, headers=c)
    assert r.status_code == 422 and "não está em andamento" in r.json()["detail"]
    # a iniciar também sai; voltando para em andamento, as visitas reaparecem
    gama = next(a for a in client.get("/api/ativos", headers=admin).json() if a["id"] == x["gama"]["id"])
    client.put(f"/api/ativos/{gama['id']}", json={**{k: v for k, v in gama.items() if v is not None},
               "situacao_obra": "A_INICIAR"}, headers=admin)
    assert [p[3] for p in _agenda(client, c)] == ["SE ALFA"]
    client.put(f"/api/ativos/{gama['id']}", json={**{k: v for k, v in gama.items() if v is not None},
               "situacao_obra": "EM_ANDAMENTO"}, headers=admin)
    assert [p[3] for p in _agenda(client, c)] == ["SE ALFA", "SE GAMA"]
    # fora de uso também sai
    alfa = next(a for a in client.get("/api/ativos", headers=admin).json() if a["id"] == x["alfa"]["id"])
    client.put(f"/api/ativos/{alfa['id']}", json={**{k: v for k, v in alfa.items() if v is not None}, "em_uso": False},
               headers=admin)
    assert [p[3] for p in _agenda(client, c)] == ["SE GAMA"]
