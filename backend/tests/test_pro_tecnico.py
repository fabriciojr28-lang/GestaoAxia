"""PRO enviado pelo técnico: PRO novo e documentos só valem depois que o coordenador avalia e aprova."""
from datetime import date, timedelta

from sqlalchemy import select

from app import models as m
from app.db import SessionLocal
from app.importar_pro import sincronizar
from conftest import entrar
from test_importar_pro import _planilha
from test_tecnico import _base

PDF = b"%PDF-1.4 teste"


def _cenario(client, admin):
    x = _base(client, admin)
    x["contratada"] = client.post("/api/contratadas", json={"nome": "HWM Engenharia"}, headers=admin).json()["id"]
    client.post("/api/usuarios", json={"email": "b@teste.com", "nome": "Coord B", "perfil": "coordenador",
                                       "coordenador_id": x["b"]["id"], "senha": "senha-coord-123"}, headers=admin)
    x["coord_b"] = entrar(client, "b@teste.com", "senha-coord-123")
    for quem, email in (("joao", "joao@teste.com"), ("maria", "maria@teste.com")):
        client.put(f"/api/acessos-tecnicos/{x[quem]['id']}", json={"email": email, "senha": "senha-tec-123"}, headers=admin)
        x[f"t_{quem}"] = entrar(client, email, "senha-tec-123")
    return x


def _enviar(client, headers, arquivos=("apr",), **dados):
    corpo = {"data_documento": "2026-07-09", **dados}
    return client.post("/api/minha-obra/pro", data=corpo, headers=headers,
                       files={f"arquivo_{c}": (f"{c}.pdf", PDF, "application/pdf") for c in arquivos} or None)


def _novo(client, x, **extra):
    return _enviar(client, x["t_joao"], ("apr", "pex"), contratada_id=x["contratada"], atividade="Lançamento de cabos", **extra)


def _avaliar(client, headers, doc_id, aprovado=True):
    return client.post(f"/api/pro-documentos/{doc_id}/avaliar", json={"aprovado": aprovado, "comentario": "ver"}, headers=headers)


def _registro_na_base(client, admin, x, **campos):
    r = client.post("/api/pro", json={"contratada_id": x["contratada"], "ativo_id": x["alfa"]["id"], "data": "2026-07-01",
                                      "atividade": "Montagem de torre", **campos}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _na_base(client, admin):
    return client.get("/api/pro", headers=admin).json()


def test_pro_novo_so_entra_na_base_depois_da_aprovacao(client, admin):
    x = _cenario(client, admin)
    r = _novo(client, x, nao_aplicaveis="cr")
    assert r.status_code == 201, r.text
    reg_id = r.json()["registro_pro_id"]

    # fora da base geral, inclusive para o próprio técnico e nas pendências de documentação
    assert _na_base(client, admin) == []
    assert client.get(f"/api/pro/{reg_id}", headers=admin).status_code == 404
    assert client.get("/api/pro-documentos/atividades", params={"ativo_id": x["alfa"]["id"]}, headers=admin).json() == []
    obra = client.get("/api/minha-obra", headers=x["t_joao"]).json()
    assert obra["pro"] == [] and obra["pro_novos"][0]["aprovacao"] == "AGUARDANDO"
    assert client.get("/api/pendencias", params={"categoria": "PRO_DOCUMENTOS"}, headers=admin).json() == []
    pend = client.get("/api/pendencias", params={"categoria": "PRO_APROVAR"}, headers=admin).json()
    assert len(pend) == 1 and pend[0]["coordenador"]["id"] == x["a"]["id"] and "novo PRO" in pend[0]["titulo"]

    # só o coordenador da obra decide, e só depois de avaliar cada documento
    url = f"/api/pro-documentos/novos/{reg_id}/decidir"
    novo = client.get("/api/pro-documentos/novos", headers=x["coord"]).json()[0]
    assert novo["pode_decidir"] and novo["a_avaliar"] == 3 and novo["enviado_por"] == "JOAO TECNICO"
    assert client.get("/api/pro-documentos/novos", headers=x["coord_b"]).json() == []
    assert client.post(url, json={"aprovado": True}, headers=x["coord_b"]).status_code == 403
    assert client.post(url, json={"aprovado": True}, headers=x["t_joao"]).status_code == 403
    assert client.post(url, json={"aprovado": True}, headers=x["coord"]).status_code == 409
    for d in novo["envios"]:
        assert _avaliar(client, x["coord"], d["id"], aprovado=d["campo"] != "pex").status_code == 200
    assert _na_base(client, admin) == []  # documentos avaliados, PRO ainda não aprovado
    assert client.post(url, json={"aprovado": True}, headers=x["coord"]).status_code == 200
    assert client.post(url, json={"aprovado": True}, headers=x["coord"]).status_code == 409

    reg = _na_base(client, admin)[0]
    assert (reg["apr"], reg["pex"], reg["cr"], reg["lista_forum"]) == ("OK", "PENDENTE", "NA", "PENDENTE")
    obra = client.get("/api/minha-obra", headers=x["t_joao"]).json()
    assert obra["pro_novos"] == [] and len(obra["pro"][0]["envios"]) == 3
    assert client.get("/api/pendencias", params={"categoria": "PRO_APROVAR"}, headers=admin).json() == []


def test_pro_recusado_volta_ao_tecnico_que_corrige_e_reenvia(client, admin):
    x = _cenario(client, admin)
    reg_id = _novo(client, x).json()["registro_pro_id"]
    url = f"/api/pro-documentos/novos/{reg_id}/decidir"
    assert client.post(url, json={"aprovado": False}, headers=x["coord"]).status_code == 422  # sem motivo
    assert client.post(url, json={"aprovado": False, "comentario": "Atividade errada"}, headers=x["coord"]).status_code == 200
    novo = client.get("/api/minha-obra", headers=x["t_joao"]).json()["pro_novos"][0]
    assert (novo["aprovacao"], novo["comentario_decisao"]) == ("REPROVADO", "Atividade errada")
    assert client.get("/api/pro-documentos", headers=x["coord"]).json() == []  # sai da fila
    assert _avaliar(client, x["coord"], novo["envios"][0]["id"]).status_code == 409
    assert client.get("/api/pendencias", params={"categoria": "PRO_APROVAR"}, headers=admin).json() == []

    # corrige só o texto, sem reenviar os arquivos: volta para a fila com os mesmos documentos
    r = _enviar(client, x["t_joao"], (), registro_pro_id=reg_id, contratada_id=x["contratada"], atividade="Içamento de carga")
    assert r.status_code == 201 and r.json()["registro_pro_id"] == reg_id
    novo = client.get("/api/pro-documentos/novos", headers=x["coord"]).json()[0]
    assert novo["atividade"] == "Içamento de carga" and novo["a_avaliar"] == 2 and novo["comentario_decisao"] == ""
    assert _na_base(client, admin) == []


def test_documento_pendente_de_pro_existente(client, admin):
    x = _cenario(client, admin)
    reg_id = _registro_na_base(client, admin, x, pex="OK", cr="NA")
    assert _enviar(client, x["t_joao"], (), registro_pro_id=reg_id).status_code == 422                  # nada enviado
    assert _enviar(client, x["t_joao"], (), registro_pro_id=reg_id, nao_aplicaveis="pex").status_code == 422  # já OK
    r = _enviar(client, x["t_joao"], ("apr", "pex", "cr"), registro_pro_id=reg_id, nao_aplicaveis="lista_rpac",
                atividade="não pode mudar", contratada_id=x["contratada"])
    assert r.status_code == 201, r.text
    reg = _na_base(client, admin)[0]
    assert reg["atividade"] == "Montagem de torre"
    # o que já estava OK ou N/A continua até o coordenador avaliar
    assert (reg["apr"], reg["pex"], reg["cr"], reg["lista_rpac"]) == ("A_VALIDAR", "OK", "NA", "A_VALIDAR")
    docs = {d["campo"]: d for d in client.get("/api/pro-documentos", headers=x["coord"]).json()}
    assert docs["lista_rpac"]["nao_aplicavel"]
    assert client.get(f"/api/pro-documentos/{docs['lista_rpac']['id']}/arquivo", headers=x["coord"]).status_code == 404
    _avaliar(client, x["coord"], docs["apr"]["id"])
    _avaliar(client, x["coord"], docs["lista_rpac"]["id"])
    _avaliar(client, x["coord"], docs["cr"]["id"], aprovado=False)
    reg = _na_base(client, admin)[0]
    assert (reg["apr"], reg["cr"], reg["lista_rpac"]) == ("OK", "NA", "NA")


def test_tecnico_nao_exclui_nem_alcanca_outra_obra(client, admin):
    x = _cenario(client, admin)
    reg_id = _registro_na_base(client, admin, x)
    _enviar(client, x["t_joao"], registro_pro_id=reg_id)
    doc = client.get("/api/pro-documentos", headers=admin).json()[0]["id"]
    assert client.delete(f"/api/pro-documentos/{doc}", headers=x["t_joao"]).status_code == 403
    assert client.delete(f"/api/pro/{reg_id}", headers=x["t_joao"]).status_code == 403
    assert client.delete(f"/api/minha-obra/pro/documentos/{doc}/arquivo", headers=x["t_joao"]).status_code == 405
    assert _avaliar(client, x["t_joao"], doc).status_code == 403
    arquivo = f"/api/minha-obra/pro/documentos/{doc}/arquivo"
    assert client.get(arquivo, headers=x["t_joao"]).content == PDF
    assert client.get(arquivo, headers=x["t_maria"]).status_code == 404
    assert _enviar(client, x["t_maria"], registro_pro_id=reg_id).status_code == 422
    assert client.get(arquivo, headers=admin).status_code == 403
    assert _enviar(client, admin, registro_pro_id=reg_id).status_code == 403
    amanha = (date.today() + timedelta(days=1)).isoformat()
    assert _enviar(client, x["t_joao"], registro_pro_id=reg_id, data_documento=amanha).status_code == 422


def test_planilha_ignora_pro_que_aguarda_aprovacao(client, admin, tmp_path):
    x = _cenario(client, admin)
    reg_id = _novo(client, x).json()["registro_pro_id"]
    arquivo = _planilha(tmp_path, [("SE ALFA", date(2026, 7, 9), "Lançamento de cabos", "OK")])
    with SessionLocal() as db:
        sincronizar(db, arquivo)
        db.commit()
        novo = db.get(m.RegistroPRO, reg_id)
        assert novo.aprovacao == "AGUARDANDO" and novo.pex == "A_VALIDAR"
        assert len(db.scalars(select(m.RegistroPRO)).all()) == 2
    assert len(_na_base(client, admin)) == 1


def test_mesclar_ativos_leva_documentos_visitas_e_planos(client, admin):
    x = _cenario(client, admin)
    reg_id = _novo(client, x).json()["registro_pro_id"]
    alfa, beta = x["alfa"]["id"], x["beta"]["id"]
    with SessionLocal() as db:
        db.add_all([
            m.AgendaCoordenador(coordenador_id=x["a"]["id"], tipo="VISITA", ativo_id=alfa,
                                data_inicio=date(2026, 7, 1), data_fim=date(2026, 7, 1)),
            m.Programacao(colaborador_id=x["joao"]["id"], tipo="OBRA", ativo_id=alfa,
                          data_inicio=date(2026, 7, 1), data_fim=date(2026, 7, 2)),
            m.SolicitacaoTransferencia(colaborador_id=x["joao"]["id"], ativo_id=alfa, data_inicio=date(2026, 7, 1),
                                       coordenador_destino_id=x["a"]["id"], status="RECUSADA")])
        db.commit()
    r = client.post(f"/api/ativos/{alfa}/mesclar/{beta}", headers=admin)
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        docs = db.scalars(select(m.DocumentoPRO).where(m.DocumentoPRO.registro_pro_id == reg_id)).all()
        assert [d.ativo_id for d in docs] == [beta, beta]
        for modelo in (m.RegistroPRO, m.AgendaCoordenador, m.Programacao, m.SolicitacaoTransferencia):
            assert db.scalars(select(modelo.ativo_id)).all() == [beta], modelo.__name__
        assert db.get(m.Ativo, alfa) is None
