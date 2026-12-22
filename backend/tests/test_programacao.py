from conftest import entrar


def _base(client, admin):
    a = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador B"}, headers=admin).json()
    alfa = client.post("/api/ativos", json={"nome": "SE Alfa", "coordenador_id": a["id"]}, headers=admin).json()
    gama = client.post("/api/ativos", json={"nome": "SE Gama", "coordenador_id": a["id"]}, headers=admin).json()
    beta = client.post("/api/ativos", json={"nome": "SE Beta", "coordenador_id": b["id"]}, headers=admin).json()
    ana = client.post("/api/colaboradores", json={"nome": "Ana Lopes", "coordenador_id": a["id"],
                                                  "ativo_atual_id": alfa["id"]}, headers=admin).json()
    bia = client.post("/api/colaboradores", json={"nome": "Bia Souza", "coordenador_id": b["id"],
                                                  "ativo_atual_id": beta["id"]}, headers=admin).json()
    client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coord A", "perfil": "coordenador",
                                       "coordenador_id": a["id"], "senha": "senha-coord-123"}, headers=admin)
    coord = entrar(client, "a@teste.com", "senha-coord-123")
    return dict(a=a, b=b, alfa=alfa, gama=gama, beta=beta, ana=ana, bia=bia, coord=coord)


def _periodos(client, h, **params):
    r = client.get("/api/programacao", params=params, headers=h)
    assert r.status_code == 200, r.text
    return [(p["tipo"], p["data_inicio"][-2:], p["data_fim"][-2:], (p["ativo"] or {}).get("nome")) for p in r.json()]


def test_cronograma_substitui_divide_e_junta(client, admin):
    x = _base(client, admin)
    c = x["coord"]
    eq = client.get("/api/programacao/equipe", headers=c).json()
    assert [t["nome"] for t in eq["tecnicos"]] == ["ANA LOPES"]
    assert {a["nome"] for a in eq["ativos"]} == {"SE ALFA", "SE GAMA"}

    prog = lambda tipo, ini, fim, ativo=None: client.post("/api/programacao", json={  # noqa: E731
        "colaborador_id": x["ana"]["id"], "tipo": tipo, "ativo_id": ativo,
        "data_inicio": f"2027-01-{ini:02d}", "data_fim": f"2027-01-{fim:02d}"}, headers=c)
    assert prog("OBRA", 1, 31, x["alfa"]["id"]).status_code == 201
    assert prog("FOLGA", 10, 14).status_code == 201          # cai no meio: divide a obra em duas
    assert _periodos(client, c, inicio="2027-01-01", fim="2027-01-31") == [
        ("OBRA", "01", "09", "SE ALFA"), ("FOLGA", "10", "14", None), ("OBRA", "15", "31", "SE ALFA")]
    assert prog("OBRA", 10, 14, x["alfa"]["id"]).status_code == 201  # volta para a obra: vira um período só
    assert _periodos(client, c, inicio="2027-01-01", fim="2027-01-31") == [("OBRA", "01", "31", "SE ALFA")]

    r = client.post("/api/programacao/limpar", json={"colaborador_id": x["ana"]["id"], "data_inicio": "2027-01-20",
                                                     "data_fim": "2027-01-31"}, headers=c)
    assert r.status_code == 200 and r.json()["alterados"] == 1
    assert _periodos(client, c) == [("OBRA", "01", "19", "SE ALFA")]

    # validações
    assert prog("OBRA", 1, 2).status_code == 422                           # obra sem ativo
    assert prog("FOLGA", 5, 2).status_code == 422                          # fim antes do início
    assert prog("OBRA", 1, 2, x["beta"]["id"]).status_code == 403          # obra de outro coordenador


def test_coordenador_so_ve_e_programa_a_propria_equipe(client, admin):
    x = _base(client, admin)
    c = x["coord"]
    r = client.post("/api/programacao", json={"colaborador_id": x["bia"]["id"], "tipo": "FOLGA",
                                              "data_inicio": "2027-02-01", "data_fim": "2027-02-05"}, headers=c)
    assert r.status_code == 403
    # a equipe interna programa qualquer um; o coordenador não vê o que é de outra equipe
    r = client.post("/api/programacao", json={"colaborador_id": x["bia"]["id"], "tipo": "FERIAS",
                                              "data_inicio": "2027-02-01", "data_fim": "2027-02-20"}, headers=admin)
    assert r.status_code == 201 and r.json()["coordenador_id"] == x["b"]["id"]
    bia_prog = r.json()["id"]
    r = client.post("/api/programacao", json={"colaborador_id": x["ana"]["id"], "tipo": "FERIAS",
                                              "data_inicio": "2027-02-01", "data_fim": "2027-02-20",
                                              "observacoes": "Férias anuais"}, headers=c)
    assert r.status_code == 201 and r.json()["atualizado_por_nome"] == "Coord A"
    assert [p[0] for p in _periodos(client, c, tipos="FOLGA,FERIAS")] == ["FERIAS"]
    assert len(_periodos(client, admin, tipos="FOLGA,FERIAS")) == 2
    assert len(_periodos(client, admin, coordenador_id=x["b"]["id"])) == 1
    assert client.delete(f"/api/programacao/{bia_prog}", headers=c).status_code == 404
    # editar o período
    r = client.put(f"/api/programacao/{r.json()['id']}", json={"colaborador_id": x["ana"]["id"], "tipo": "FOLGA",
                                                               "data_inicio": "2027-02-03", "data_fim": "2027-02-07"},
                   headers=c)
    assert r.status_code == 200 and (r.json()["tipo"], r.json()["data_fim"]) == ("FOLGA", "2027-02-07")
    assert client.delete(f"/api/programacao/{r.json()['id']}", headers=c).status_code == 204
    assert _periodos(client, c) == []
    # somente leitura não programa
    client.post("/api/usuarios", json={"email": "l@teste.com", "nome": "Leitor", "perfil": "leitura",
                                       "senha": "senha-leitor-123"}, headers=admin)
    leitor = entrar(client, "l@teste.com", "senha-leitor-123")
    assert client.post("/api/programacao", json={"colaborador_id": x["ana"]["id"], "tipo": "FOLGA",
                                                 "data_inicio": "2027-03-01", "data_fim": "2027-03-02"},
                       headers=leitor).status_code == 403


def test_confirmacao_de_folga_vira_pendencia_e_fecha_com_a_resposta(client, admin):
    from datetime import date, timedelta
    x = _base(client, admin)
    c = x["coord"]
    hoje = date.today()
    iso = lambda d: d.isoformat()  # noqa: E731
    pend = lambda cat: [p for p in client.get("/api/pendencias", params={"categoria": cat}, headers=c).json()]  # noqa: E731

    # programada com antecedência e ainda não começou: nada a confirmar
    r = client.post("/api/programacao", json={"colaborador_id": x["ana"]["id"], "tipo": "FOLGA",
                                              "data_inicio": iso(hoje + timedelta(days=5)),
                                              "data_fim": iso(hoje + timedelta(days=9))}, headers=c)
    futura = r.json()
    assert futura["cobranca"] == "" and not pend("FOLGA_CONFIRMAR")
    assert client.post(f"/api/programacao/{futura['id']}/confirmar", json={"saiu": True}, headers=c).status_code == 400

    # chegou o dia (simula: programação lançada antes e começando hoje)
    from app.db import SessionLocal
    from app import models as m
    with SessionLocal() as db:
        p = db.get(m.Programacao, futura["id"])
        p.data_inicio, p.data_fim = hoje, hoje + timedelta(days=4)
        p.criado_em = p.criado_em - timedelta(days=10)
        db.commit()
    abertas = pend("FOLGA_CONFIRMAR")
    assert len(abertas) == 1 and "ANA LOPES saiu de folga" in abertas[0]["titulo"]
    assert [p["id"] for p in client.get("/api/programacao", params={"aguardando": True}, headers=c).json()] == [futura["id"]]

    # não saiu (sem nova data): troca para a pendência de atualizar
    r = client.post(f"/api/programacao/{futura['id']}/confirmar", json={"saiu": False, "comentario": "Ficou na obra"}, headers=c)
    assert r.status_code == 200 and r.json()["confirmacao"] == "NAO_SAIU" and r.json()["cobranca"] == "ATUALIZAR"
    assert not pend("FOLGA_CONFIRMAR") and "Ficou na obra" in pend("FOLGA_ATUALIZAR")[0]["descricao"]

    # atualiza com a nova data (futura): pendência fecha e volta a perguntar só no novo início
    r = client.put(f"/api/programacao/{futura['id']}", json={"colaborador_id": x["ana"]["id"], "tipo": "FOLGA",
                   "data_inicio": iso(hoje + timedelta(days=20)), "data_fim": iso(hoje + timedelta(days=24))}, headers=c)
    assert r.status_code == 200 and r.json()["confirmacao"] == "" and r.json()["cobranca"] == ""
    assert not pend("FOLGA_ATUALIZAR")

    # lançada depois de já ter começado (registro do que aconteceu): não pergunta
    r = client.post("/api/programacao", json={"colaborador_id": x["ana"]["id"], "tipo": "FERIAS",
                                              "data_inicio": iso(hoje - timedelta(days=3)), "data_fim": iso(hoje)}, headers=c)
    assert r.json()["cobranca"] == "" and not pend("FOLGA_CONFIRMAR")

    # outra que começou hoje: "não saiu" já com a nova data passada => fica confirmada nessa data
    with SessionLocal() as db:
        p = m.Programacao(colaborador_id=x["ana"]["id"], coordenador_id=x["a"]["id"], tipo="FOLGA",
                          data_inicio=hoje - timedelta(days=2), data_fim=hoje - timedelta(days=1),
                          criado_em=m.agora() - timedelta(days=30))
        db.add(p)
        db.commit()
        pid = p.id
    assert len(pend("FOLGA_CONFIRMAR")) == 1
    r = client.post(f"/api/programacao/{pid}/confirmar", json={"saiu": False, "nova_data_inicio": iso(hoje - timedelta(days=1)),
                                                               "nova_data_fim": iso(hoje)}, headers=c)
    assert r.status_code == 200, r.text
    assert (r.json()["confirmacao"], r.json()["data_inicio"]) == ("CONFIRMADA", iso(hoje - timedelta(days=1)))
    assert "Não saiu em" in r.json()["observacoes"]
    assert not pend("FOLGA_CONFIRMAR")

    # saiu: confirma e a pendência some
    with SessionLocal() as db:
        p = m.Programacao(colaborador_id=x["ana"]["id"], coordenador_id=x["a"]["id"], tipo="FERIAS",
                          data_inicio=hoje + timedelta(days=40), data_fim=hoje + timedelta(days=50))
        db.add(p)
        db.flush()
        p.data_inicio = hoje - timedelta(days=10)
        p.data_fim = hoje - timedelta(days=5)
        p.criado_em = m.agora() - timedelta(days=60)
        db.commit()
        pid = p.id
    assert len(pend("FOLGA_CONFIRMAR")) == 1
    r = client.post(f"/api/programacao/{pid}/confirmar", json={"saiu": True}, headers=c)
    assert r.json()["confirmacao"] == "CONFIRMADA" and r.json()["confirmado_por_nome"] == "Coord A"
    assert not pend("FOLGA_CONFIRMAR")


def test_saida_confirmada_lanca_em_movimentacoes(client, admin):
    from datetime import date, timedelta
    from app.db import SessionLocal
    from app import models as m
    x = _base(client, admin)
    c = x["coord"]
    hoje = date.today()

    def programada(tipo, ini, fim):  # lançada com antecedência, começando em `ini`
        with SessionLocal() as db:
            p = m.Programacao(colaborador_id=x["ana"]["id"], coordenador_id=x["a"]["id"], tipo=tipo,
                              data_inicio=ini, data_fim=fim, observacoes="Escala", criado_em=m.agora() - timedelta(days=30))
            db.add(p)
            db.commit()
            return p.id

    movs = lambda: client.get("/api/movimentacoes", params={"colaborador_id": x["ana"]["id"]}, headers=admin).json()  # noqa: E731
    pid = programada("FOLGA", hoje, hoje + timedelta(days=4))
    r = client.post(f"/api/programacao/{pid}/confirmar", json={"saiu": True}, headers=c)
    assert r.status_code == 200 and r.json()["movimentacao_id"] and r.json()["aviso"] == ""
    lista = movs()
    assert [(v["tipo"], v["data_inicio"], v["data_fim"], v["ativo_id"]) for v in lista] == [
        ("FOLGA", hoje.isoformat(), (hoje + timedelta(days=4)).isoformat(), x["alfa"]["id"])]
    assert "Escala" in lista[0]["observacoes"]
    assert client.get(f"/api/colaboradores/{x['ana']['id']}", headers=admin).json()["situacao"] == "FOLGA"

    # voltou antes: muda o fim na programação e a movimentação acompanha
    r = client.put(f"/api/programacao/{pid}", json={"colaborador_id": x["ana"]["id"], "tipo": "FOLGA",
                   "data_inicio": hoje.isoformat(), "data_fim": (hoje + timedelta(days=2)).isoformat(),
                   "observacoes": "Escala"}, headers=c)
    assert r.json()["confirmacao"] == "CONFIRMADA"
    assert movs()[0]["data_fim"] == (hoje + timedelta(days=2)).isoformat() and len(movs()) == 1

    # excluir a programação tira a movimentação lançada por ela
    assert client.delete(f"/api/programacao/{pid}", headers=c).status_code == 204
    assert movs() == []

    # já lançada à mão (ou pela planilha): só liga, não duplica
    ini = hoje - timedelta(days=1)
    client.post("/api/movimentacoes", json={"colaborador_id": x["ana"]["id"], "tipo": "FERIAS", "ativo_id": x["alfa"]["id"],
                                            "data_inicio": ini.isoformat(), "data_fim": (hoje + timedelta(days=10)).isoformat()},
                headers=admin)
    pid = programada("FERIAS", ini, hoje + timedelta(days=10))
    r = client.post(f"/api/programacao/{pid}/confirmar", json={"saiu": True}, headers=c)
    assert r.json()["movimentacao_id"] == movs()[0]["id"] and len(movs()) == 1

    # mês já fechado: confirma, mas avisa que não lançou
    passado = date(hoje.year - 1, hoje.month, 1)
    client.post("/api/fechamento/fechar", params={"mes": passado.isoformat()}, headers=admin)
    pid = programada("FOLGA", passado, passado + timedelta(days=2))
    r = client.post(f"/api/programacao/{pid}/confirmar", json={"saiu": True}, headers=c)
    assert r.status_code == 200 and r.json()["confirmacao"] == "CONFIRMADA"
    assert client.get("/api/fechamento", params={"mes": passado.isoformat()}, headers=admin).json()["fechado"]
    assert "já foi fechado" in r.json()["aviso"] and r.json()["movimentacao_id"] is None
