from datetime import date, timedelta

from conftest import entrar


def _base(client, admin):
    """Dois coordenadores, uma obra para cada, um colaborador em cada equipe."""
    c1 = client.post("/api/coordenadores", json={"nome": "Rafael Costa Leandro Bitu"}, headers=admin).json()
    c2 = client.post("/api/coordenadores", json={"nome": "Helder Damasceno"}, headers=admin).json()
    a1 = client.post("/api/ativos", json={"nome": "SE Milagres II", "uf": "CE", "coordenador_id": c1["id"]},
                     headers=admin).json()
    a2 = client.post("/api/ativos", json={"nome": "SE Bongi", "uf": "PE", "coordenador_id": c2["id"]},
                     headers=admin).json()
    p1 = client.post("/api/colaboradores", json={"nome": "Ana Lopes", "coordenador_id": c1["id"],
                                                 "ativo_atual_id": a1["id"]}, headers=admin).json()
    p2 = client.post("/api/colaboradores", json={"nome": "Aline Paulo", "coordenador_id": c2["id"],
                                                 "ativo_atual_id": a2["id"]}, headers=admin).json()
    return c1, c2, a1, a2, p1, p2


def _criar_login_coordenador(client, admin, coord_id, email="rafael@teste.com"):
    r = client.post("/api/usuarios", json={"email": email, "nome": "Rafael", "perfil": "coordenador",
                                           "coordenador_id": coord_id, "senha": "senha-coord-123"}, headers=admin)
    assert r.status_code == 201, r.text
    return entrar(client, email, "senha-coord-123")


def test_login_errado_e_rota_protegida(client):
    assert client.post("/api/auth/login", data={"username": "admin@teste.com", "password": "x"}).status_code == 401
    assert client.get("/api/colaboradores").status_code == 401


def test_admin_criado_pela_stack(client, admin):
    eu = client.get("/api/auth/eu", headers=admin).json()
    assert eu["perfil"] == "admin" and eu["email"] == "admin@teste.com"


def test_nome_duplicado_ignora_acento_e_espacos(client, admin):
    assert client.post("/api/coordenadores", json={"nome": "Américo dos Santos"}, headers=admin).status_code == 201
    r = client.post("/api/coordenadores", json={"nome": "AMERICO  DOS SANTOS"}, headers=admin)
    assert r.status_code == 409


def test_movimentacao_valida_datas_e_destino(client, admin):
    _, _, _, _, p1, _ = _base(client, admin)
    r = client.post("/api/movimentacoes", json={"colaborador_id": p1["id"], "tipo": "FOLGA",
                                                "data_inicio": "2026-08-28", "data_fim": "2026-08-14"}, headers=admin)
    assert r.status_code == 422 and "anterior" in r.json()["detail"]
    r = client.post("/api/movimentacoes", json={"colaborador_id": p1["id"], "tipo": "TRANSFERIDO",
                                                "data_inicio": "2026-08-01"}, headers=admin)
    assert r.status_code == 422 and "destino" in r.json()["detail"]


def test_coordenador_so_ve_e_lanca_para_sua_equipe(client, admin):
    c1, _, _, _, p1, p2 = _base(client, admin)
    rafael = _criar_login_coordenador(client, admin, c1["id"])

    nomes = [c["nome"] for c in client.get("/api/colaboradores", headers=rafael).json()]
    assert nomes == ["ANA LOPES"]

    ontem = (date.today() - timedelta(days=1)).isoformat()
    daqui = (date.today() + timedelta(days=5)).isoformat()
    ok = client.post("/api/movimentacoes", json={"colaborador_id": p1["id"], "tipo": "FOLGA",
                                                 "data_inicio": ontem, "data_fim": daqui}, headers=rafael)
    assert ok.status_code == 201, ok.text
    assert ok.json()["coordenador"]["id"] == c1["id"]
    assert client.get(f"/api/colaboradores/{p1['id']}", headers=admin).json()["situacao"] == "FOLGA"

    negado = client.post("/api/movimentacoes", json={"colaborador_id": p2["id"], "tipo": "FOLGA",
                                                     "data_inicio": ontem, "data_fim": daqui}, headers=rafael)
    assert negado.status_code == 403

    # o coordenador não acessa outras áreas
    assert client.get("/api/painel", headers=rafael).status_code == 403
    pro = client.get("/api/pro", headers=rafael)  # vê o PRO, mas só das próprias obras
    assert pro.status_code == 200 and pro.json() == []
    assert client.get("/api/fechamento?mes=2026-11-01", headers=rafael).status_code == 403
    assert client.post("/api/ativos", json={"nome": "X"}, headers=rafael).status_code == 403
    assert client.get(f"/api/colaboradores/{p2['id']}", headers=rafael).status_code == 404


def test_transferencia_entre_equipes_exige_aprovacao_do_destino(client, admin):
    c1, c2, a1, a2, p1, _ = _base(client, admin)
    rafael = _criar_login_coordenador(client, admin, c1["id"])
    helder = _criar_login_coordenador(client, admin, c2["id"], email="helder@teste.com")
    hoje = date.today().isoformat()
    corpo = {"colaborador_id": p1["id"], "tipo": "TRANSFERIDO", "ativo_id": a2["id"], "data_inicio": hoje}

    # direto não pode: a obra é de outra equipe
    direto = client.post("/api/movimentacoes", json=corpo, headers=rafael)
    assert direto.status_code == 409 and "solicitação" in direto.json()["detail"]
    # dentro da própria equipe continua direto
    assert client.post("/api/movimentacoes", json={**corpo, "ativo_id": a1["id"]}, headers=rafael).status_code == 201

    r = client.post("/api/transferencias", json={**corpo, "observacoes": "reforço na obra"}, headers=rafael)
    assert r.status_code == 201, r.text
    t = r.json()
    assert (t["coordenador_origem_id"], t["coordenador_destino_id"], t["status"]) == (c1["id"], c2["id"], "PENDENTE")
    assert client.post("/api/transferencias", json=corpo, headers=rafael).status_code == 409  # um pedido por vez
    assert client.get(f"/api/colaboradores/{p1['id']}", headers=admin).json()["coordenador"]["id"] == c1["id"]

    # vira pendência do coordenador de destino
    transf_pend = lambda: client.get("/api/pendencias", params={"categoria": "TRANSFERENCIA"}, headers=helder).json()
    assert len(transf_pend()) == 1 and "ANA LOPES" in transf_pend()[0]["titulo"]
    # quem pediu não aprova; o destino aprova
    assert client.post(f"/api/transferencias/{t['id']}/aprovar", json={}, headers=rafael).status_code == 403
    ok = client.post(f"/api/transferencias/{t['id']}/aprovar", json={}, headers=helder)
    assert ok.status_code == 200 and ok.json()["status"] == "APROVADA", ok.text
    colab = client.get(f"/api/colaboradores/{p1['id']}", headers=admin).json()
    assert colab["ativo_atual"]["id"] == a2["id"] and colab["coordenador"]["id"] == c2["id"]
    assert transf_pend() == []

    # quem pediu continua vendo a movimentação, mas não altera a transferência aprovada
    movs = client.get("/api/movimentacoes", headers=rafael).json()
    transf = next(x for x in movs if x["tipo"] == "TRANSFERIDO")
    assert transf["criado_por_nome"] == "Rafael"
    assert client.delete(f"/api/movimentacoes/{transf['id']}", headers=rafael).status_code == 403
    # agora a pessoa é do Helder
    assert [c["nome"] for c in client.get("/api/colaboradores", headers=helder).json()] == ["ALINE PAULO", "ANA LOPES"]


def test_transferencia_recusada_mantem_equipe(client, admin):
    c1, c2, _, a2, p1, _ = _base(client, admin)
    rafael = _criar_login_coordenador(client, admin, c1["id"])
    helder = _criar_login_coordenador(client, admin, c2["id"], email="helder@teste.com")
    t = client.post("/api/transferencias", json={"colaborador_id": p1["id"], "ativo_id": a2["id"],
                                                 "data_inicio": date.today().isoformat()}, headers=rafael).json()
    assert client.post(f"/api/transferencias/{t['id']}/recusar", json={"motivo": ""}, headers=helder).status_code == 422
    r = client.post(f"/api/transferencias/{t['id']}/recusar", json={"motivo": "Equipe completa"}, headers=helder)
    assert r.status_code == 200 and r.json()["status"] == "RECUSADA"
    assert client.get(f"/api/colaboradores/{p1['id']}", headers=admin).json()["coordenador"]["id"] == c1["id"]
    assert client.get("/api/movimentacoes", headers=rafael).json() == []
    historico = client.get("/api/transferencias", params={"status": "TODAS"}, headers=rafael).json()
    assert [(x["status"], x["resposta"]) for x in historico] == [("RECUSADA", "Equipe completa")]


def test_fechamento_calcula_dias_e_mes_fechado_bloqueia(client, admin):
    c1, _, _, _, p1, _ = _base(client, admin)
    client.post("/api/movimentacoes", json={"colaborador_id": p1["id"], "tipo": "FERIAS",
                                            "data_inicio": "2026-10-25", "data_fim": "2026-11-03"}, headers=admin)
    r = client.post("/api/fechamento/gerar?mes=2026-11-01", headers=admin)
    assert r.status_code == 200 and r.json()["criadas"] == 2
    linhas = client.get("/api/fechamento?mes=2026-11-01", headers=admin).json()["linhas"]
    ana = next(x for x in linhas if x["colaborador"]["nome"] == "ANA LOPES")
    assert ana["dias_ferias"] == 3  # 1, 2 e 3 de novembro

    assert client.post("/api/fechamento/fechar?mes=2026-11-01", headers=admin).status_code == 204
    rafael = _criar_login_coordenador(client, admin, c1["id"])
    r = client.post("/api/movimentacoes", json={"colaborador_id": p1["id"], "tipo": "FOLGA",
                                                "data_inicio": "2026-11-10", "data_fim": "2026-11-12"}, headers=rafael)
    assert r.status_code == 423

    xlsx = client.get("/api/fechamento/exportar?mes=2026-11-01", headers=admin)
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"


def test_pro_status_documental(client, admin):
    _, _, a1, _, _, _ = _base(client, admin)
    ct = client.post("/api/contratadas", json={"nome": "HWM Engenharia"}, headers=admin).json()
    docs = {k: "OK" for k in ("apr", "pex", "cr", "lista_forum", "lista_rpac", "forum_aprovacao")}
    r = client.post("/api/pro", json={"contratada_id": ct["id"], "ativo_id": a1["id"], "data": "2026-11-20",
                                      "atividade": "Lançamento de cabos", **docs, "cr": "PENDENTE"}, headers=admin)
    assert r.status_code == 201, r.text
    assert r.json()["status_documental"] == "Incompleto" and r.json()["documentos_em_aberto"] == ["CR"]
    assert r.json()["coordenador"] is not None  # herdado do ativo
    painel = client.get("/api/painel?mes=2026-11-01", headers=admin).json()
    assert painel["pro"]["docs_em_aberto"]["CR"] == 1


def test_leitura_nao_altera(client, admin):
    client.post("/api/usuarios", json={"email": "ver@teste.com", "nome": "Visitante", "perfil": "leitura",
                                       "senha": "senha-leitura-1"}, headers=admin)
    leitor = entrar(client, "ver@teste.com", "senha-leitura-1")
    assert client.get("/api/painel", headers=leitor).status_code == 200
    assert client.post("/api/contratadas", json={"nome": "X Ltda"}, headers=leitor).status_code == 403


def test_config_js_publica_endereco_da_api(client):
    r = client.get("/config.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/javascript")
    assert r.text.strip() == 'window.GESTAOAXIA_API = "";'


def test_coordenador_ve_so_os_proprios_ativos(client, admin):
    from conftest import entrar
    a = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador B"}, headers=admin).json()
    obra_a = client.post("/api/ativos", json={"nome": "SE Alfa", "coordenador_id": a["id"]}, headers=admin).json()
    client.post("/api/ativos", json={"nome": "SE Beta", "coordenador_id": b["id"]}, headers=admin)
    client.post("/api/colaboradores", json={"nome": "Tecnico Um", "coordenador_id": a["id"],
                                            "ativo_atual_id": obra_a["id"]}, headers=admin)
    r = client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coordenador A", "perfil": "coordenador",
                                           "coordenador_id": a["id"], "senha": "senha-coord-123"}, headers=admin)
    assert r.status_code == 201, r.text
    coord = entrar(client, "a@teste.com", "senha-coord-123")

    meus = client.get("/api/ativos/meus", headers=coord).json()
    assert [x["nome"] for x in meus] == ["SE ALFA"] and meus[0]["colaboradores"] == 1
    # o parâmetro não deixa o coordenador espiar outra equipe
    assert [x["nome"] for x in client.get("/api/ativos/meus", params={"coordenador_id": b["id"]},
                                          headers=coord).json()] == ["SE ALFA"]
    # a equipe interna escolhe o coordenador
    assert [x["nome"] for x in client.get("/api/ativos/meus", params={"coordenador_id": b["id"]},
                                          headers=admin).json()] == ["SE BETA"]
    assert client.get("/api/ativos/meus", headers=admin).json() == []


def test_equipe_do_coordenador_inclui_quem_esta_nos_ativos_dele(client, admin):
    from conftest import entrar
    a = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador B"}, headers=admin).json()
    obra_a = client.post("/api/ativos", json={"nome": "SE Alfa", "coordenador_id": a["id"]}, headers=admin).json()
    obra_a2 = client.post("/api/ativos", json={"nome": "SE Gama", "coordenador_id": a["id"]}, headers=admin).json()
    obra_b = client.post("/api/ativos", json={"nome": "SE Beta", "coordenador_id": b["id"]}, headers=admin).json()
    novo = lambda nome, coord, obra, **x: client.post("/api/colaboradores", json={  # noqa: E731
        "nome": nome, "coordenador_id": coord, "ativo_atual_id": obra, **x}, headers=admin).json()
    do_cadastro = novo("Tecnico Cadastro", a["id"], obra_b["id"])        # EFETIVO diz A, está em obra de B
    na_obra = novo("Tecnico Na Obra", b["id"], obra_a["id"])             # EFETIVO diz B, está em obra de A
    novo("Tecnico Saiu", b["id"], obra_a["id"], situacao="DESMOBILIZADO")  # já saiu: não entra pela obra
    fora = novo("Tecnico De B", b["id"], obra_b["id"])
    r = client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coord A", "perfil": "coordenador",
                                       "coordenador_id": a["id"], "senha": "senha-coord-123"}, headers=admin)
    assert r.status_code == 201, r.text
    coord = entrar(client, "a@teste.com", "senha-coord-123")

    nomes = {c["nome"] for c in client.get("/api/colaboradores", headers=coord).json()}
    assert nomes == {"TECNICO CADASTRO", "TECNICO NA OBRA"}
    assert client.get(f"/api/colaboradores/{na_obra['id']}", headers=coord).status_code == 200
    assert client.get(f"/api/colaboradores/{fora['id']}", headers=coord).status_code == 404
    assert {x["nome"]: x["colaboradores"] for x in client.get("/api/ativos/meus", headers=coord).json()} == {
        "SE ALFA": 1, "SE GAMA": 0}
    # pode lançar movimentação de quem está na obra dele, dentro dos próprios ativos
    r = client.post("/api/movimentacoes", json={"colaborador_id": na_obra["id"], "tipo": "TRANSFERIDO",
                                               "ativo_id": obra_a2["id"], "data_inicio": "2026-12-01"}, headers=coord)
    assert r.status_code == 201, r.text
    assert client.post("/api/movimentacoes", json={"colaborador_id": fora["id"], "tipo": "FOLGA",
                                                  "data_inicio": "2026-12-01", "data_fim": "2026-12-05"},
                       headers=coord).status_code == 403
    assert do_cadastro["id"]


def test_vincula_tecnicos_pela_matriz(client, admin):
    a = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador B"}, headers=admin).json()
    ativo = lambda nome, coord, tec, **x: client.post("/api/ativos", json={  # noqa: E731
        "nome": nome, "coordenador_id": coord, "tecnico_sst": tec, **x}, headers=admin).json()
    alfa = ativo("SE Alfa", a["id"], "Joao Paulo Quintela / Maria Souza Lima")
    ativo("SE Beta", a["id"], "Carlos Dias Rocha")
    ativo("SE Gama", a["id"], "Carlos Dias Rocha")
    ativo("SE Antiga", b["id"], "Pedro Alves Neto", situacao_tst="DESMOBILIZADO")
    colab = lambda nome, **x: client.post("/api/colaboradores", json={"nome": nome, **x}, headers=admin).json()  # noqa: E731
    joao = colab("Joao Paulo Rodrigues Quintela")   # nome mais completo no cadastro
    maria = colab("Maria Souza Lima", coordenador_id=b["id"])  # coordenador já preenchido: fica
    carlos = colab("Carlos Dias Rocha")              # em duas obras do mesmo coordenador
    pedro = colab("Pedro Alves Neto")                # só em obra com TST desmobilizado

    r = client.post("/api/importacoes/vincular-equipe", headers=admin)
    assert r.status_code == 200, r.text
    rel = "\n".join(r.json()["relatorio"])
    ver = lambda c: client.get(f"/api/colaboradores/{c['id']}", headers=admin).json()  # noqa: E731
    assert (ver(joao)["ativo_atual_id"], ver(joao)["coordenador_id"]) == (alfa["id"], a["id"])
    assert (ver(maria)["ativo_atual_id"], ver(maria)["coordenador_id"]) == (alfa["id"], b["id"])
    assert (ver(carlos)["ativo_atual_id"], ver(carlos)["coordenador_id"]) == (None, a["id"])
    assert (ver(pedro)["ativo_atual_id"], ver(pedro)["coordenador_id"]) == (None, None)
    assert "CARLOS DIAS ROCHA: SE BETA, SE GAMA" in rel
    assert client.get("/api/importacoes/ultima", params={"tipo": "equipe"}, headers=admin).json()["usuario"]
    # rodar de novo não muda nada
    assert "Ativo atual preenchido: 0" in client.post("/api/importacoes/vincular-equipe", headers=admin).json()["relatorio"]
