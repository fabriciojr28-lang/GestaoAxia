import dataclasses
from datetime import timedelta

import pytest

from app import models as m
from app import pendencias as servico
from app.config import get_config
from app.db import SessionLocal
from app.routers import pendencias as rotas
from conftest import entrar


@pytest.fixture()
def emails(monkeypatch):
    """Liga o SMTP (falso) e guarda os e-mails que seriam enviados."""
    enviados = []
    cfg = dataclasses.replace(get_config(), smtp_host="smtp.teste", smtp_porta=587, smtp_remetente="gestao@teste.com")
    monkeypatch.setattr(servico, "get_config", lambda: cfg)
    monkeypatch.setattr(rotas, "get_config", lambda: cfg)
    monkeypatch.setattr(servico, "enviar_email",
                        lambda _cfg, para, assunto, texto, corpo: enviados.append((para, assunto, texto)))
    return enviados


def _pendencias(client, headers, **params):
    r = client.get("/api/pendencias", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_regras_abrem_e_fecham_sozinhas(client, admin):
    c = client.post("/api/coordenadores", json={"nome": "Helder Damasceno"}, headers=admin).json()
    a = client.post("/api/ativos", json={"nome": "SE Natal II", "codigo": "AX-062", "municipio": "Natal",
                                         "inicio_obra": "2026-11-09", "energizacao_prevista": "2026-01-30"},
                    headers=admin).json()
    abertas = {p["categoria"]: p for p in _pendencias(client, admin)}
    assert set(abertas) == {"ATIVO_DATAS", "ATIVO_SEM_COORDENADOR"}
    assert "30/01/2026" in abertas["ATIVO_DATAS"]["descricao"]

    corpo = {**a, "coordenador_id": c["id"], "energizacao_prevista": "2027-01-30"}
    assert client.put(f"/api/ativos/{a['id']}", json=corpo, headers=admin).status_code == 200
    assert _pendencias(client, admin) == []
    resolvidas = _pendencias(client, admin, status="RESOLVIDA")
    assert len(resolvidas) == 2 and all("automaticamente" in p["comentario"] for p in resolvidas)


def test_email_ao_coordenador_sem_repetir_e_com_lembrete(client, admin, emails):
    c = client.post("/api/coordenadores", json={"nome": "Rafael Bitu", "email": "Rafael@Teste.com; rb@teste.com"},
                    headers=admin).json()
    assert c["email"] == "rafael@teste.com, rb@teste.com"
    r = client.post("/api/pendencias", json={"titulo": "Corrigir cidade na Matriz", "coordenador_id": c["id"],
                                             "prazo": "2026-12-20"}, headers=admin)
    assert r.status_code == 201, r.text
    assert len(emails) == 1  # enviado na hora, em segundo plano
    para, assunto, texto = emails[0]
    assert para == ["rafael@teste.com", "rb@teste.com"] and "1 pendência(s) nova(s)" in assunto
    assert "Corrigir cidade na Matriz" in texto and "https://app.teste/pendencias" in texto

    client.post("/api/pendencias/verificar", headers=admin)
    assert len(emails) == 1  # nada novo, lembrete ainda não venceu

    with SessionLocal() as db:
        p = db.get(m.Pendencia, r.json()["id"])
        p.notificada_em = m.agora() - timedelta(days=4)
        db.commit()
    client.post("/api/pendencias/verificar", headers=admin)
    assert len(emails) == 2 and "lembrete" in emails[1][1]

    situacao = client.get("/api/pendencias/situacao", headers=admin).json()
    assert situacao["email_ativo"] and len(situacao["envios"]) == 2 and situacao["coordenadores_sem_email"] == []


def test_coordenador_sem_email_aparece_na_situacao(client, admin, emails):
    c = client.post("/api/coordenadores", json={"nome": "Americo dos Santos"}, headers=admin).json()
    client.post("/api/pendencias", json={"titulo": "Revisar efetivo", "coordenador_id": c["id"]}, headers=admin)
    assert emails == []
    assert client.get("/api/pendencias/situacao", headers=admin).json()["coordenadores_sem_email"] == ["AMERICO DOS SANTOS"]
    assert client.post("/api/coordenadores", json={"nome": "Outro", "email": "sem-arroba"},
                       headers=admin).status_code == 422


def test_coordenador_ve_so_as_suas_e_justifica_automatica(client, admin):
    c1 = client.post("/api/coordenadores", json={"nome": "Rafael Bitu"}, headers=admin).json()
    c2 = client.post("/api/coordenadores", json={"nome": "Helder Damasceno"}, headers=admin).json()
    client.post("/api/ativos", json={"nome": "SE A", "inicio_obra": "2026-05-01", "finalizacao_obra": "2026-01-01",
                                     "coordenador_id": c1["id"]}, headers=admin)
    client.post("/api/pendencias", json={"titulo": "Da outra equipe", "coordenador_id": c2["id"]}, headers=admin)
    r = client.post("/api/usuarios", json={"email": "rafael@teste.com", "nome": "Rafael", "perfil": "coordenador",
                                           "coordenador_id": c1["id"], "senha": "senha-coord-123"}, headers=admin)
    assert r.status_code == 201, r.text
    coord = entrar(client, "rafael@teste.com", "senha-coord-123")

    minhas = _pendencias(client, coord)
    assert [p["categoria"] for p in minhas] == ["ATIVO_DATAS"]
    pid = minhas[0]["id"]
    assert client.post(f"/api/pendencias/{pid}/resolver", json={"comentario": ""}, headers=coord).status_code == 422
    r = client.post(f"/api/pendencias/{pid}/resolver", json={"comentario": "Datas corretas, obra reprogramada"},
                    headers=coord)
    assert r.status_code == 200 and r.json()["status"] == "IGNORADA"
    assert _pendencias(client, coord) == []  # justificada não reabre sozinha
    outra = _pendencias(client, admin)[0]
    assert client.post(f"/api/pendencias/{outra['id']}/resolver", json={}, headers=coord).status_code == 404


def test_corrigir_pelo_cadastro_e_editar_justificativa(client, admin):
    c1 = client.post("/api/coordenadores", json={"nome": "Rafael Bitu"}, headers=admin).json()
    c2 = client.post("/api/coordenadores", json={"nome": "Helder Damasceno"}, headers=admin).json()
    a = client.post("/api/ativos", json={"nome": "SE A", "inicio_obra": "2026-05-01", "finalizacao_obra": "2026-01-01",
                                         "coordenador_id": c1["id"]}, headers=admin).json()
    b = client.post("/api/ativos", json={"nome": "SE B", "coordenador_id": c2["id"]}, headers=admin).json()
    client.post("/api/usuarios", json={"email": "rafael@teste.com", "nome": "Rafael", "perfil": "coordenador",
                                       "coordenador_id": c1["id"], "senha": "senha-coord-123"}, headers=admin)
    coord = entrar(client, "rafael@teste.com", "senha-coord-123")

    # a ferramenta Corrigir abre o cadastro completo do ativo (só os do coordenador)
    r = client.get(f"/api/ativos/{a['id']}", headers=coord)
    assert r.status_code == 200 and r.json()["finalizacao_obra"] == "2026-01-01"
    assert client.get(f"/api/ativos/{b['id']}", headers=coord).status_code == 404

    # corrigir o dado de origem fecha a pendência sozinha
    pid = _pendencias(client, coord)[0]["id"]
    dados = {**r.json(), "finalizacao_obra": "2026-12-01"}
    assert client.put(f"/api/ativos/{a['id']}", json=dados, headers=coord).status_code == 200
    assert _pendencias(client, coord) == []
    fechada = next(p for p in _pendencias(client, coord, status="TODAS") if p["id"] == pid)
    assert fechada["status"] == "RESOLVIDA"
    # resolvida pelo sistema: o texto automático não é editável
    assert client.put(f"/api/pendencias/{pid}/justificativa", json={"comentario": "x"}, headers=coord).status_code == 400

    # justificativa pode ser corrigida depois, sem reabrir; vazia não
    client.put(f"/api/ativos/{a['id']}", json={**dados, "finalizacao_obra": "2026-01-01"}, headers=coord)
    pid = _pendencias(client, coord)[0]["id"]
    assert client.put(f"/api/pendencias/{pid}/justificativa", json={"comentario": "x"}, headers=coord).status_code == 400
    client.post(f"/api/pendencias/{pid}/resolver", json={"comentario": "Obra reprogramda"}, headers=coord)
    r = client.put(f"/api/pendencias/{pid}/justificativa", json={"comentario": "Obra reprogramada pela Axia"}, headers=coord)
    assert r.status_code == 200 and r.json()["comentario"] == "Obra reprogramada pela Axia" and r.json()["status"] == "IGNORADA"
    assert client.put(f"/api/pendencias/{pid}/justificativa", json={"comentario": " "}, headers=coord).status_code == 422
