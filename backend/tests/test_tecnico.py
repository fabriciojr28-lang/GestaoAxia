import re

from conftest import entrar

from app.main import app


def _base(client, admin):
    a = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador B"}, headers=admin).json()
    alfa = client.post("/api/ativos", json={"nome": "SE Alfa", "coordenador_id": a["id"],
                                            "energizacao_prevista": "2027-03-01"}, headers=admin).json()
    beta = client.post("/api/ativos", json={"nome": "SE Beta", "coordenador_id": b["id"]}, headers=admin).json()
    joao = client.post("/api/colaboradores", json={"nome": "Joao Tecnico", "coordenador_id": a["id"],
                                                   "ativo_atual_id": alfa["id"]}, headers=admin).json()
    maria = client.post("/api/colaboradores", json={"nome": "Maria Outra", "coordenador_id": b["id"],
                                                    "ativo_atual_id": beta["id"]}, headers=admin).json()
    client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coord A", "perfil": "coordenador",
                                       "coordenador_id": a["id"], "senha": "senha-coord-123"}, headers=admin)
    return dict(a=a, b=b, alfa=alfa, beta=beta, joao=joao, maria=maria,
                coord=entrar(client, "a@teste.com", "senha-coord-123"))


def test_coordenador_libera_acesso_e_tecnico_ve_a_obra(client, admin):
    x = _base(client, admin)
    c = x["coord"]
    url = f"/api/acessos-tecnicos/{x['joao']['id']}"
    assert client.put(url, json={"email": "joao@teste.com"}, headers=c).status_code == 422          # sem senha
    assert client.put(url, json={"email": "admin@teste.com", "senha": "senha-tec-123"}, headers=c).status_code == 409
    assert client.put(f"/api/acessos-tecnicos/{x['maria']['id']}", json={"email": "m@teste.com", "senha": "senha-tec-123"},
                      headers=c).status_code == 404                                                   # fora da equipe
    r = client.put(url, json={"email": "Joao@Teste.com", "senha": "senha-tec-123"}, headers=c)
    assert r.status_code == 200 and r.json()["email"] == "joao@teste.com"
    assert [l["colaborador_id"] for l in client.get("/api/acessos-tecnicos", headers=c).json()] == [x["joao"]["id"]]

    t = entrar(client, "joao@teste.com", "senha-tec-123")
    assert client.get("/api/auth/eu", headers=t).json()["perfil"] == "tecnico"
    assert client.get("/api/opcoes", headers=t).status_code == 200
    obra = client.get("/api/minha-obra", headers=t).json()
    assert obra["ativo"]["nome"] == "SE ALFA" and obra["ativo"]["energizacao_prevista"] == "2027-03-01"
    assert obra["ativo"]["coordenador"]["nome"] == "COORDENADOR A"
    assert [e["nome"] for e in obra["equipe"]] == ["JOAO TECNICO"]

    # a obra acompanha o cadastro: mudou o ativo do técnico, muda o que ele vê
    corpo = {**{k: v for k, v in x["joao"].items() if k in ("nome", "coordenador_id", "situacao")},
             "ativo_atual_id": x["beta"]["id"]}
    assert client.put(f"/api/colaboradores/{x['joao']['id']}", json=corpo, headers=admin).status_code == 200
    assert client.get("/api/minha-obra", headers=t).json()["ativo"]["nome"] == "SE BETA"
    corpo["situacao"] = "DESMOBILIZADO"
    client.put(f"/api/colaboradores/{x['joao']['id']}", json=corpo, headers=admin)
    assert client.get("/api/minha-obra", headers=t).json()["ativo"] is None

    # bloqueio pelo coordenador (Joao agora está em obra do B, mas o cadastro continua com o coordenador A)
    assert client.delete(url, headers=c).status_code == 204
    assert client.post("/api/auth/login", data={"username": "joao@teste.com", "password": "senha-tec-123"}).status_code == 403
    assert client.put(url, json={"email": "joao@teste.com"}, headers=c).status_code == 200            # libera de novo
    entrar(client, "joao@teste.com", "senha-tec-123")


def test_tecnico_nao_entra_em_outras_areas(client, admin):
    x = _base(client, admin)
    client.put(f"/api/acessos-tecnicos/{x['joao']['id']}", json={"email": "joao@teste.com", "senha": "senha-tec-123"},
               headers=admin)
    t = entrar(client, "joao@teste.com", "senha-tec-123")
    liberadas = {"/api/opcoes", "/api/minha-obra", "/api/auth/eu", "/api/saude", "/config.js", "/api/openapi.json"}
    testadas = 0
    for caminho, metodos in app.openapi()["paths"].items():   # todas as rotas da API, com os parâmetros trocados por 1
        if caminho in liberadas or caminho.startswith("/api/auth/"):   # login, eu e troca da própria senha
            continue
        for metodo in metodos:
            r = client.request(metodo.upper(), re.sub(r"\{[^}]+\}", "1", caminho), headers=t)
            assert r.status_code in (403, 405), f"{metodo} {caminho}: {r.status_code}"
            testadas += 1
    assert testadas > 90
    assert client.get(f"/api/ativos/{x['beta']['id']}", headers=t).status_code == 403
    assert client.get("/api/minha-obra", headers=admin).status_code == 403
    assert client.get("/api/acessos-tecnicos", headers=t).status_code == 403
    # admin também cria pela tela de usuários, sempre ligado a um colaborador
    r = client.post("/api/usuarios", json={"email": "m@teste.com", "nome": "Maria", "perfil": "tecnico",
                                           "senha": "senha-tec-123"}, headers=admin)
    assert r.status_code == 422
    r = client.post("/api/usuarios", json={"email": "m@teste.com", "nome": "Maria", "perfil": "tecnico",
                                           "colaborador_id": x["joao"]["id"], "senha": "senha-tec-123"}, headers=admin)
    assert r.status_code == 409                                                       # Joao já tem login


def test_logins_em_lote_com_senha_padrao(client, admin):
    x = _base(client, admin)
    a = x["a"]["id"]
    novo = lambda nome, **k: client.post("/api/colaboradores", json={"nome": nome, "coordenador_id": a, **k},  # noqa: E731
                                         headers=admin).json()
    for colab, email in ((x["joao"], "joao@empresa.com"), (x["maria"], "a@teste.com")):  # Maria: e-mail já usado
        client.put(f"/api/colaboradores/{colab['id']}", json={"nome": colab["nome"], "coordenador_id": colab["coordenador_id"],
                                                               "ativo_atual_id": colab["ativo_atual_id"],
                                                               "email_corporativo": email}, headers=admin)
    novo("Sem Email")
    novo("Saiu", situacao="DESMOBILIZADO", email_corporativo="saiu@empresa.com")
    corpo = {"senha": "padrao-2027"}
    assert client.post("/api/acessos-tecnicos/em-lote", json=corpo, headers=x["coord"]).status_code == 403
    r = client.post("/api/acessos-tecnicos/em-lote", json=corpo, headers=admin).json()   # simulação por padrão
    assert r["simulacao"] and r["criados"] == ["JOAO TECNICO (joao@empresa.com)"]
    assert r["sem_email"] == ["SEM EMAIL"] and r["email_em_uso"] == ["MARIA OUTRA (a@teste.com)"]
    assert client.post("/api/auth/login", data={"username": "joao@empresa.com", "password": "padrao-2027"}).status_code == 401

    r = client.post("/api/acessos-tecnicos/em-lote", json={**corpo, "simular": False}, headers=admin).json()
    assert len(r["criados"]) == 1
    t = entrar(client, "joao@empresa.com", "padrao-2027")
    assert client.get("/api/auth/eu", headers=t).json()["trocar_senha"] is True
    assert client.post("/api/auth/senha", json={"senha_atual": "padrao-2027", "senha_nova": "padrao-2027"},
                       headers=t).status_code == 400                                   # tem de ser outra
    r = client.post("/api/auth/senha", json={"senha_atual": "padrao-2027", "senha_nova": "minha-senha-1"}, headers=t)
    assert r.status_code == 200
    assert client.get("/api/minha-obra", headers=t).status_code == 401                # token antigo deixa de valer
    novo_token = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/minha-obra", headers=novo_token).status_code == 200       # segue logado com o novo
    t = entrar(client, "joao@empresa.com", "minha-senha-1")
    assert client.get("/api/auth/eu", headers=t).json()["trocar_senha"] is False
    r = client.post("/api/acessos-tecnicos/em-lote", json={**corpo, "simular": False}, headers=admin).json()
    assert r["criados"] == [] and r["ja_tinham"] == ["JOAO TECNICO"]               # rodar de novo não duplica
    # o coordenador redefine a senha de um técnico: volta a ser provisória
    client.put(f"/api/acessos-tecnicos/{x['joao']['id']}", json={"email": "joao@empresa.com", "senha": "nova-prov-123"},
               headers=x["coord"])
    t = entrar(client, "joao@empresa.com", "nova-prov-123")
    assert client.get("/api/auth/eu", headers=t).json()["trocar_senha"] is True
