from datetime import date, datetime, timedelta
from io import BytesIO

from openpyxl import Workbook

from app.importar_acoes_incidente import corrigir_digitacao, ler_incidente
from conftest import entrar

CAB = ["ID Plano", "Titulo Ação", "Plano de Ação", "Causa Raiz", "ID Ação", "Descrição da Ação", "Responsável", "Matrícula",
       "Data Prevista de Conclusão", "Comentario", "Data Efetiva de Conclusão", "Status", "VP", "UO", "Empresa", "Local"]
HOJE = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
PLANO = "20261109 - Potencial Alto - Região Nordeste - Típico sem afastamento - Travessa atingiu a coxa do colaborador."


def _linha(id_acao, responsavel="Uilton Trajano Dos Santos", prevista=5, conclusao=None, status="Em Andamento"):
    fim = HOJE + timedelta(days=conclusao) if conclusao is not None else None
    return [10, "Inspecionar", PLANO, "Falha", id_acao, "Inspecionar contêineres", responsavel, "360409",
            HOJE + timedelta(days=prevista), None, fim, status, "VP Engenharia", "Projeto Nova Era", "Axia Nordeste", "Sede Recife"]


def _enviar(client, headers, linhas):
    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    ws.append(CAB)
    for linha in linhas:
        ws.append(linha)
    ws.append([])
    ws.append(["Filtros aplicados:\nCodigoEmpresa é Axia Nordeste"])
    buf = BytesIO()
    wb.save(buf)
    return client.post("/api/importacoes/acoes-incidente", headers=headers,
                       files={"arquivo": ("Detalhamento de Ações.xlsx", buf.getvalue())})


def test_le_o_incidente_do_titulo_do_plano():
    x = ler_incidente(PLANO)
    assert x == {"data_incidente": date(2026, 11, 9), "potencial_alto": True, "tipo_incidente": "Típico sem afastamento",
                 "incidente": "Travessa atingiu a coxa do colaborador."}
    y = ler_incidente("2026615 - Região Nordeste - Quase Acidente - Colisão - com jumento")
    assert (y["data_incidente"], y["potencial_alto"], y["tipo_incidente"], y["incidente"]) == \
        (date(2026, 6, 15), False, "Quase Acidente", "Colisão - com jumento")
    assert ler_incidente("20206506 - Região Nordeste - Quase Acidente - X")["data_incidente"] == date(2026, 5, 6)
    assert corrigir_digitacao("22060911") == date(2026, 9, 11)
    assert corrigir_digitacao("20261340") is None


def test_importa_e_recalcula_situacao(client, admin):
    r = _enviar(client, admin, [
        _linha(1, prevista=5),                                                    # em andamento
        _linha(2, prevista=-4, status="Em Andamento"),                            # venceu desde o export: em atraso
        _linha(3, prevista=-10, conclusao=-12, status="Concluído no Prazo"),
        _linha(4, "Rondineli Dos Santos Silva", prevista=-10, conclusao=-2, status="Concluído Fora do Prazo"),
    ])
    assert r.status_code == 200, r.text
    assert "Ações novas: 4" in "\n".join(r.json()["relatorio"])
    acoes = {a["id_acao"]: a for a in client.get("/api/acoes-incidente", headers=admin).json()}
    assert {k: a["situacao"] for k, a in acoes.items()} == {
        1: "EM_ANDAMENTO", 2: "EM_ATRASO", 3: "CONCLUIDO_PRAZO", 4: "CONCLUIDO_FORA"}
    assert acoes[2]["dias_atraso"] == 4 and acoes[4]["dias_atraso"] == 8
    assert acoes[4]["responsavel"] == "RONDINELI DOS SANTOS SILVA" and acoes[1]["tipo_incidente"] == "Típico sem afastamento"

    # nova planilha: ação 1 concluída, ação 4 sumiu (mantida), nada duplica
    r = _enviar(client, admin, [_linha(1, conclusao=0, status="Concluído no Prazo"), _linha(2, prevista=-4), _linha(3, prevista=-10, conclusao=-12)])
    rel = "\n".join(r.json()["relatorio"])
    assert "Ações novas: 0" in rel and "Saíram do export (mantidas no sistema): 1" in rel
    acoes = {a["id_acao"]: a for a in client.get("/api/acoes-incidente", headers=admin).json()}
    assert len(acoes) == 4 and acoes[1]["situacao"] == "CONCLUIDO_PRAZO" and acoes[4]["na_ultima_planilha"] is False

    # planilha incompleta é recusada
    assert _enviar(client, admin, [_linha(1)]).status_code == 422


def test_coordenador_nao_acessa(client, admin):
    c = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coord A", "perfil": "coordenador",
                                       "coordenador_id": c["id"], "senha": "senha-coord-123"}, headers=admin)
    coord = entrar(client, "a@teste.com", "senha-coord-123")
    assert client.get("/api/acoes-incidente", headers=coord).status_code == 403
