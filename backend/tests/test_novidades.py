"""Avisos do técnico: aparece o que ele ainda não viu, por aba e por ativo, e some quando ele abre a aba."""
from datetime import datetime, timedelta, timezone

from app import models as m
from app.db import SessionLocal
from test_pro_tecnico import _avaliar, _cenario, _novo


def _novidades(client, headers):
    r = client.get("/api/minha-obra/novidades", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _visto(client, headers, ativo_id, aba, ate):
    return client.post("/api/minha-obra/novidades/visto", json={"ativo_id": ativo_id, "aba": aba, "ate": ate},
                       headers=headers).status_code


def _do_pro(client, headers):
    return [(i["tipo"], i["texto"]) for i in _novidades(client, headers)["itens"] if i["aba"] == "pro"]


def test_recusa_do_pro_avisa_ate_o_tecnico_abrir_a_aba(client, admin):
    x = _cenario(client, admin)
    alfa = x["alfa"]["id"]
    reg_id = _novo(client, x).json()["registro_pro_id"]
    antes = _novidades(client, x["t_joao"])
    # o próprio envio, e a pendência que ele gera ao coordenador, não é novidade para o técnico
    assert not [i for i in antes["itens"] if i["aba"] == "pro" or "Aprovar" in i["texto"]]
    client.post(f"/api/pro-documentos/novos/{reg_id}/decidir", json={"aprovado": False, "comentario": "Falta PEX"}, headers=x["coord"])

    lista = _novidades(client, x["t_joao"])
    do_pro = [i for i in lista["itens"] if i["aba"] == "pro"]
    assert [(i["tipo"], i["ativo_id"]) for i in do_pro] == [("ruim", alfa)] and "Falta PEX" in do_pro[0]["detalhe"]
    assert _do_pro(client, x["t_maria"]) == []  # outra obra
    # "visto" com a lista de antes da recusa não esconde a recusa; ver outra aba também não
    assert _visto(client, x["t_joao"], alfa, "pro", antes["gerado_em"]) == 204
    assert _visto(client, x["t_joao"], alfa, "planos", lista["gerado_em"]) == 204
    assert len(_do_pro(client, x["t_joao"])) == 1
    assert _visto(client, x["t_joao"], alfa, "pro", lista["gerado_em"]) == 204
    assert _do_pro(client, x["t_joao"]) == []
    # data no futuro não silencia o que ainda vai chegar, e uma lista antiga não desfaz o visto
    futuro = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    assert _visto(client, x["t_joao"], alfa, "pro", futuro) == 204
    assert _visto(client, x["t_joao"], alfa, "pro", antes["gerado_em"]) == 204
    assert _do_pro(client, x["t_joao"]) == []

    doc = client.get("/api/minha-obra", headers=x["t_joao"]).json()["pro_novos"][0]["envios"][0]["id"]
    client.post("/api/minha-obra/pro", data={"data_documento": "2026-07-09", "registro_pro_id": reg_id,
                                             "contratada_id": x["contratada"], "atividade": "Corrigida"}, headers=x["t_joao"])
    _avaliar(client, x["coord"], doc)
    assert [t for t, _ in _do_pro(client, x["t_joao"])] == ["ok"]


def test_visto_so_nas_proprias_obras_e_so_tecnico(client, admin):
    x = _cenario(client, admin)
    agora = datetime.now(timezone.utc).isoformat()
    assert _visto(client, x["t_joao"], x["beta"]["id"], "pro", agora) == 404
    assert _visto(client, x["t_joao"], x["alfa"]["id"], "outra", agora) == 422
    assert client.get("/api/minha-obra/novidades", headers=x["coord"]).status_code == 403


def test_planos_e_pendencias_novos(client, admin):
    x = _cenario(client, admin)
    alfa = x["alfa"]["id"]
    agora = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.add_all([m.PlanoAcao(id_pa=i, ativo_id=alfa, tema="Altura", importado_em=agora) for i in range(1, 6)])
        db.add(m.PlanoAcao(id_pa=99, ativo_id=alfa, tema="Antigo", importado_em=agora - timedelta(days=60)))
        db.add(m.Pendencia(titulo="Enviar DDS", ativo_id=alfa, aberta_em=agora))
        db.add(m.Pendencia(titulo="Antiga", ativo_id=alfa, aberta_em=agora - timedelta(days=60)))
        db.commit()
    itens = _novidades(client, x["t_joao"])["itens"]
    assert {(i["aba"], i["texto"], i["qtd"]) for i in itens if "cadastro incompleto" not in i["texto"]} == {
        ("planos", "5 planos de ação novos", 5), ("pendencias", "Pendência nova: Enviar DDS", 1)}
