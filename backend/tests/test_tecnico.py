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
    liberadas = {"/api/opcoes", "/api/minha-obra", "/api/auth/eu", "/api/saude", "/config.js", "/api/openapi.json",
                 "/api/minha-obra/efetivo", "/api/meus-dados", "/api/alteracoes",
                 "/api/minha-obra/planos/{plano_id}/solicitacao", "/api/solicitacoes-plano/{solicitacao_id}/print",
                 "/api/minha-obra/pro", "/api/minha-obra/pro/contratadas",
                 "/api/minha-obra/novidades", "/api/minha-obra/novidades/visto",
                 "/api/minha-obra/pro/documentos/{doc_id}/arquivo"}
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


def test_tecnico_atualiza_efetivo_e_dados_com_historico(client, admin):
    from app.auditoria import campos_do_tecnico
    from app.db import SessionLocal

    x = _base(client, admin)
    client.put(f"/api/acessos-tecnicos/{x['joao']['id']}", json={"email": "joao@teste.com", "senha": "senha-tec-123"},
               headers=admin)
    t = entrar(client, "joao@teste.com", "senha-tec-123")
    obra = client.get("/api/minha-obra", headers=t).json()
    assert obra["pendencias"] == [] and obra["pro"] == []

    assert client.put("/api/minha-obra/efetivo", json={"efetivo": -1}, headers=t).status_code == 422
    assert client.put("/api/minha-obra/efetivo", json={"efetivo": 120}, headers=t).json() == {"efetivo": 120}
    assert client.get(f"/api/ativos/{x['alfa']['id']}", headers=admin).json()["efetivo"] == 120
    assert client.put("/api/minha-obra/efetivo", json={"efetivo": 120}, headers=t).status_code == 200  # igual: sem histórico

    assert client.get("/api/meus-dados", headers=t).json()["nome"] == "JOAO TECNICO"
    assert client.put("/api/meus-dados", json={"email_pessoal": "nao-e-email"}, headers=t).status_code == 422
    r = client.put("/api/meus-dados", json={"telefone_pessoal": "(81) 99999-0000", "email_pessoal": "Joao@Casa.com",
                                            "cidade_origem": "recife", "uf_origem": "pe", "nome": "Outro Nome"}, headers=t)
    assert r.status_code == 200 and r.json()["email_pessoal"] == "joao@casa.com" and r.json()["nome"] == "JOAO TECNICO"

    # o coordenador também altera o ativo: entra no histórico com o nome dele
    ativo = client.get(f"/api/ativos/{x['alfa']['id']}", headers=admin).json()
    corpo = {k: v for k, v in ativo.items() if k not in ("id", "coordenador", "criado_em", "atualizado_em")}
    client.put(f"/api/ativos/{x['alfa']['id']}", json={**corpo, "construtora": "Construtora X"}, headers=x["coord"])

    meu = client.get("/api/alteracoes", headers=t).json()                       # técnico: só as dele
    assert sorted(a["campo"] for a in meu) == ["Cidade de origem", "E-mail pessoal", "Efetivo da obra",
                                               "Estado de origem", "Telefone pessoal"]
    efetivo = next(a for a in meu if a["campo"] == "Efetivo da obra")
    assert efetivo["valor_antigo"] == "" and efetivo["valor_novo"] == "120" and efetivo["usuario"] == "JOAO TECNICO"
    do_coord = client.get("/api/alteracoes", headers=x["coord"]).json()         # coordenador: a equipe dele
    assert {a["campo"] for a in do_coord} >= {"Construtora", "Efetivo da obra", "Telefone pessoal"}
    assert client.get("/api/alteracoes", params={"perfil": "tecnico"}, headers=admin).json()[0]["perfil"] == "tecnico"
    outro = client.post("/api/usuarios", json={"email": "b@teste.com", "nome": "Coord B", "perfil": "coordenador",
                                               "coordenador_id": x["b"]["id"], "senha": "senha-coord-123"}, headers=admin)
    assert outro.status_code == 201
    assert client.get("/api/alteracoes", headers=entrar(client, "b@teste.com", "senha-coord-123")).json() == []

    with SessionLocal() as db:                                                   # as planilhas não sobrescrevem
        assert (x["alfa"]["id"], "efetivo") in campos_do_tecnico(db, "ativo")
        assert (x["joao"]["id"], "telefone_pessoal") in campos_do_tecnico(db, "colaborador")
        assert (x["alfa"]["id"], "construtora") not in campos_do_tecnico(db, "ativo")


def test_planilhas_respeitam_o_que_o_tecnico_gravou(client, admin, tmp_path):
    from test_ativos import _linha, _planilha
    from test_importar_colaboradores import CAB_EFETIVO, _efetivo, _enviar, _xlsx

    from app.db import SessionLocal
    from app.importar_ativos import sincronizar

    x = _base(client, admin)
    client.put(f"/api/acessos-tecnicos/{x['joao']['id']}", json={"email": "joao@teste.com", "senha": "senha-tec-123"},
               headers=admin)
    t = entrar(client, "joao@teste.com", "senha-tec-123")
    client.put("/api/minha-obra/efetivo", json={"efetivo": 99}, headers=t)
    client.put("/api/meus-dados", json={"telefone_corporativo": "(81) 3333-0000"}, headers=t)

    r = _enviar(client, admin, "efetivo", _xlsx({"EFETIVO SST BV": [CAB_EFETIVO,
        _efetivo("JOAO TECNICO", "", "", telefone="(71) 1111-2222", email="joao@bv.com")]}), "EFETIVO SST BV.xlsx")
    assert r.status_code == 200, r.text
    joao = client.get(f"/api/colaboradores/{x['joao']['id']}", headers=admin).json()
    assert joao["telefone_corporativo"] == "(81) 3333-0000"      # o que o técnico gravou fica
    assert joao["email_corporativo"] == "joao@bv.com"            # o resto a planilha continua atualizando

    with SessionLocal() as db:
        relatorio = sincronizar(db, _planilha(tmp_path, [_linha("AX-001", "SE ALFA")]))  # Matriz traz efetivo 16
        db.commit()
    alfa = client.get(f"/api/ativos/{x['alfa']['id']}", headers=admin).json()
    assert alfa["efetivo"] == 99 and alfa["construtora"] == "ENIND"
    assert "SE ALFA: 99 (Matriz traz 16)" in relatorio


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def test_tecnico_atualiza_plano_e_coordenador_aprova(client, admin):
    from datetime import date, timedelta

    from app import models as m
    from app.db import SessionLocal

    x = _base(client, admin)
    with SessionLocal() as db:
        p1 = m.PlanoAcao(id_pa=101, ativo_id=x["alfa"]["id"], descricao="Guarda-corpo", tema="ALTURA",
                         data_registro=date.today() - timedelta(days=30))
        p2 = m.PlanoAcao(id_pa=102, ativo_id=x["beta"]["id"], descricao="Outra obra")
        db.add_all([p1, p2])
        db.commit()
        p1_id, p2_id = p1.id, p2.id
    client.put(f"/api/acessos-tecnicos/{x['joao']['id']}", json={"email": "joao@teste.com", "senha": "senha-tec-123"},
               headers=admin)
    t = entrar(client, "joao@teste.com", "senha-tec-123")
    url = f"/api/minha-obra/planos/{p1_id}/solicitacao"
    ontem = (date.today() - timedelta(days=1)).isoformat()

    assert client.post(f"/api/minha-obra/planos/{p2_id}/solicitacao", data={"status": "CONCLUIDO"}, headers=t).status_code == 404
    assert client.post(url, data={"status": "CONCLUIDO"}, headers=t).status_code == 422                  # sem data
    assert client.post(url, data={"status": "CONCLUIDO", "data_conclusao": ontem}, headers=t).status_code == 422  # sem print
    futuro = (date.today() + timedelta(days=2)).isoformat()
    assert client.post(url, data={"status": "CONCLUIDO", "data_conclusao": futuro},
                       files={"print_obrasoft": ("tela.png", PNG, "image/png")}, headers=t).status_code == 422
    assert client.post(url, data={"status": "CONCLUIDO", "data_conclusao": ontem},
                       files={"print_obrasoft": ("tela.pdf", b"%PDF", "application/pdf")}, headers=t).status_code == 422
    r = client.post(url, data={"status": "CONCLUIDO", "data_conclusao": ontem, "andamento": "Guarda-corpo instalado"},
                    files={"print_obrasoft": ("tela.png", PNG, "image/png")}, headers=t)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    # corrigir antes da decisão: atualiza a mesma solicitação e mantém o print
    r = client.post(url, data={"status": "CONCLUIDO", "data_conclusao": ontem, "andamento": "Instalado e conferido"}, headers=t)
    assert r.status_code == 201 and r.json()["id"] == sid and r.json()["tem_print"]

    # nada muda no plano (nem nos dashboards gerais) antes da aprovação
    geral = {p["id_pa"]: p for p in client.get("/api/planos-acao", headers=admin).json()}
    assert geral[101]["status"] == "EXECUCAO" and geral[101]["solicitacao_pendente"]["solicitante"] == "JOAO TECNICO"
    obra = client.get("/api/minha-obra", headers=t).json()
    assert obra["planos"][0]["status"] == "EXECUCAO" and obra["planos"][0]["solicitacao"]["situacao"] == "PENDENTE"
    pend = client.get("/api/pendencias", headers=x["coord"]).json()
    assert any(p["categoria"] == "PLANO_APROVAR" for p in pend)

    # print: técnico, coordenador do ativo e equipe interna veem; coordenador de outra obra não
    assert client.get(f"/api/solicitacoes-plano/{sid}/print", headers=t).content == PNG
    assert client.get(f"/api/solicitacoes-plano/{sid}/print", headers=x["coord"]).status_code == 200
    client.post("/api/usuarios", json={"email": "b@teste.com", "nome": "Coord B", "perfil": "coordenador",
                                       "coordenador_id": x["b"]["id"], "senha": "senha-coord-123"}, headers=admin)
    b = entrar(client, "b@teste.com", "senha-coord-123")
    assert client.get(f"/api/solicitacoes-plano/{sid}/print", headers=b).status_code == 404
    assert client.get("/api/planos-acao/solicitacoes", headers=b).json() == []
    assert client.post(f"/api/planos-acao/solicitacoes/{sid}/decidir", json={"aprovado": True}, headers=b).status_code == 404

    lista = client.get("/api/planos-acao/solicitacoes", headers=x["coord"]).json()
    assert [s["id_pa"] for s in lista] == [101] and lista[0]["pode_decidir"]
    decidir = f"/api/planos-acao/solicitacoes/{sid}/decidir"
    assert client.post(decidir, json={"aprovado": False}, headers=x["coord"]).status_code == 422          # recusa sem motivo
    r = client.post(decidir, json={"aprovado": True, "comentario": "Conferido no Obrasoft"}, headers=x["coord"])
    assert r.status_code == 200 and r.json()["situacao"] == "APROVADA"
    assert client.post(decidir, json={"aprovado": True}, headers=x["coord"]).status_code == 409

    geral = {p["id_pa"]: p for p in client.get("/api/planos-acao", headers=admin).json()}
    assert geral[101]["status"] == "CONCLUIDO" and geral[101]["data_conclusao"] == ontem
    assert geral[101]["andamento"] == "Instalado e conferido" and geral[101]["solicitacao_pendente"] is None
    assert not any(p["categoria"] == "PLANO_APROVAR" and p["status"] == "ABERTA"
                   for p in client.get("/api/pendencias", headers=x["coord"]).json())

    # nova atualização recusada: o plano fica como estava e o técnico vê o motivo
    sid2 = client.post(url, data={"status": "EXECUCAO", "andamento": "Reabrir"}, headers=t).json()["id"]
    client.post(f"/api/planos-acao/solicitacoes/{sid2}/decidir", json={"aprovado": False, "comentario": "Já está concluído"},
                headers=x["coord"])
    plano = client.get("/api/minha-obra", headers=t).json()["planos"][0]
    assert plano["status"] == "CONCLUIDO" and plano["solicitacao"]["situacao"] == "RECUSADA"
    assert plano["solicitacao"]["comentario"] == "Já está concluído"
    # cancelar a própria solicitação pendente
    client.post(url, data={"status": "VERIFICACAO"}, headers=t)
    assert client.delete(url, headers=t).status_code == 204
    assert client.delete(url, headers=t).status_code == 404
