from datetime import datetime, timedelta
from io import BytesIO

from openpyxl import Workbook

from conftest import entrar

CAB = ["ID P.A", "Data Registro", "Regional", "Projeto", "Origem", "Verificador do Plano", "Executor do Plano",
       "Respons. Copia", "Área Avaliada", "Contratada", "Requisito Avaliado", "Descrição Avaliador", "Plano de Ação",
       "Status Geral", "Status Prazo", "Data Prazo", "Data Finalizado", "Ver e Agir", "Nome UO",
       "Nível de Criticidade", "Tema P.A"]
HOJE = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)


def _linha(id_pa, projeto, status="Execução", prazo_dias=5, criticidade="Baixo", finalizado=None):
    return [id_pa, HOJE - timedelta(days=10), "AXIA Nordeste", projeto, "Desvio", "FULANO", "CICLANO", "", "VP Engenharia",
            "ANDRITZ HYDRO LTDA", "", "Descrição\ncom duas linhas", "Fazer algo", status, "Em Aberto", HOJE + timedelta(days=prazo_dias),
            finalizado, "Não", None, criticidade, "TRABALHO EM ALTURA"]


def _xlsx(linhas) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    ws.append(CAB)
    for linha in linhas:
        ws.append(linha)
    ws.append(["Filtros aplicados:\nStatus é Em Aberto"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _enviar(client, headers, linhas):
    return client.post("/api/importacoes/plano-acao", headers=headers,
                       files={"arquivo": ("Plano de ação ABERTO.xlsx", _xlsx(linhas))})


def _preparar(client, admin):
    a = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador B"}, headers=admin).json()
    client.post("/api/ativos", json={"nome": "LT 03 - LT-500KV", "coordenador_id": a["id"]}, headers=admin)
    client.post("/api/ativos", json={"nome": "UHE Sobradinho", "coordenador_id": b["id"]}, headers=admin)
    client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coord A", "perfil": "coordenador",
                                       "coordenador_id": a["id"], "senha": "senha-coord-123"}, headers=admin)
    return entrar(client, "a@teste.com", "senha-coord-123")


def test_importa_liga_ao_coordenador_e_calcula_prazo(client, admin):
    coord = _preparar(client, admin)
    r = _enviar(client, admin, [_linha(1, "LT- 500 KV", prazo_dias=-3, criticidade="Alto"),
                                _linha(2, " UHE Sobradinho"), _linha(3, "Projeto Desconhecido")])
    assert r.status_code == 200, r.text
    rel = "\n".join(r.json()["relatorio"])
    assert "Planos novos: 3" in rel and "PROJETO DESCONHECIDO: 1 plano(s)" in rel and "inválido" not in rel

    todos = {p["id_pa"]: p for p in client.get("/api/planos-acao", headers=admin).json()}
    assert todos[1]["ativo"] == "LT 03 - LT-500KV" and todos[1]["coordenador"] == "COORDENADOR A"
    assert (todos[1]["prazo"], todos[1]["dias_atraso"], todos[1]["criticidade"]) == ("Fora do prazo", 3, "Alto")
    assert todos[2]["prazo"] == "No prazo" and todos[3]["ativo"] is None
    assert todos[1]["descricao"] == "Descrição\ncom duas linhas"
    # coordenador vê só os planos dos seus ativos
    assert [p["id_pa"] for p in client.get("/api/planos-acao", headers=coord).json()] == [1]

    # vínculo manual de projeto vale para os planos atuais e para as próximas planilhas
    ativo_b = next(x for x in client.get("/api/ativos", headers=admin).json() if x["nome"] == "UHE SOBRADINHO")
    assert client.get("/api/planos-acao/projetos-sem-ativo", headers=admin).json() == [
        {"projeto": "PROJETO DESCONHECIDO", "planos": 1}]
    r = client.post("/api/planos-acao/vincular-projeto", json={"projeto": "PROJETO DESCONHECIDO",
                                                              "ativo_id": ativo_b["id"]}, headers=admin)
    assert r.json()["planos"] == 1
    _enviar(client, admin, [_linha(1, "LT- 500 KV"), _linha(2, "UHE Sobradinho"), _linha(3, "Projeto Desconhecido")])
    assert client.get("/api/planos-acao/projetos-sem-ativo", headers=admin).json() == []


def test_status_do_coordenador_nao_e_desfeito_por_planilha_atrasada(client, admin):
    coord = _preparar(client, admin)
    _enviar(client, admin, [_linha(1, "LT- 500 KV"), _linha(2, "LT- 500 KV"), _linha(3, "UHE Sobradinho")])
    planos = {p["id_pa"]: p for p in client.get("/api/planos-acao", headers=coord).json()}

    r = client.put(f"/api/planos-acao/{planos[1]['id']}", json={"status": "CONCLUIDO", "andamento": "Resolvido em campo"},
                   headers=coord)
    assert r.status_code == 200, r.text
    assert (r.json()["status_rotulo"], r.json()["prazo"], r.json()["editado_por"]) == ("Concluído", "Concluído", "Coord A")
    client.put(f"/api/planos-acao/{planos[2]['id']}", json={"status": "VERIFICACAO"}, headers=coord)
    # plano de outro coordenador: não encontrado
    todos = {p["id_pa"]: p for p in client.get("/api/planos-acao", headers=admin).json()}
    assert client.put(f"/api/planos-acao/{todos[3]['id']}", json={"status": "CONCLUIDO"}, headers=coord).status_code == 404

    # dia seguinte: planilha ainda diz Execução para o 1 (atrasada) e Concluído para o 2 (avanço novo)
    r = _enviar(client, admin, [_linha(1, "LT- 500 KV"), _linha(2, "LT- 500 KV", finalizado=HOJE),
                                _linha(3, "UHE Sobradinho")])
    rel = r.json()["relatorio"]
    assert "Status mantido como atualizado no sistema (planilha sem novidade): 1" in rel
    assert "Status atualizado no sistema e avançado pela planilha: 1" in rel
    depois = {p["id_pa"]: p for p in client.get("/api/planos-acao", headers=admin).json()}
    assert depois[1]["status"] == "CONCLUIDO" and depois[1]["status_planilha"] == "Execução"
    assert depois[1]["andamento"] == "Resolvido em campo"
    assert depois[2]["status"] == "CONCLUIDO"


def test_plano_que_some_do_export_e_concluido_e_planilha_incompleta_e_recusada(client, admin):
    _preparar(client, admin)
    _enviar(client, admin, [_linha(i, "LT- 500 KV") for i in range(1, 7)])
    # só 1 dos 6 abertos: parece filtrada — nada muda
    r = _enviar(client, admin, [_linha(1, "LT- 500 KV")])
    assert r.status_code == 422 and "incompleta" in r.text
    assert all(p["status"] == "EXECUCAO" for p in client.get("/api/planos-acao", headers=admin).json())
    # 5 dos 6: o que sumiu saiu da lista de abertos
    r = _enviar(client, admin, [_linha(i, "LT- 500 KV") for i in range(1, 6)])
    assert "Saíram da lista de abertos (passaram a Concluído): 1" in r.json()["relatorio"]
    p6 = next(p for p in client.get("/api/planos-acao", headers=admin).json() if p["id_pa"] == 6)
    assert p6["status"] == "CONCLUIDO" and p6["na_ultima_planilha"] is False
