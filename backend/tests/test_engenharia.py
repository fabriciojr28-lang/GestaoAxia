from io import BytesIO

from openpyxl import load_workbook

from app.db import SessionLocal
from app.engenharia import remapear, tipo_pelo_nome


def _cenario(client, admin):
    a = client.post("/api/coordenadores", json={"nome": "Coordenador Geracao"}, headers=admin).json()
    b = client.post("/api/coordenadores", json={"nome": "Coordenador Transmissao"}, headers=admin).json()
    uhe = client.post("/api/ativos", json={"nome": "UHE Teste", "tipo_engenharia": "GERACAO", "coordenador_id": a["id"],
                                           "efetivo": 100}, headers=admin).json()
    client.post("/api/ativos", json={"nome": "Obra Sem Nome Claro", "coordenador_id": a["id"]}, headers=admin)
    se = client.post("/api/ativos", json={"nome": "SE Nova", "coordenador_id": b["id"], "efetivo": 40}, headers=admin).json()
    client.post("/api/colaboradores", json={"nome": "Tecnico Um", "ativo_atual_id": uhe["id"], "coordenador_id": a["id"],
                                            "tipo_engenharia": "TRANSMISSAO"}, headers=admin)
    return uhe, se


def test_tipo_pelo_nome():
    assert tipo_pelo_nome("SE Milagres") == "TRANSMISSAO" and tipo_pelo_nome("LT 03 - LT 230KV") == "TRANSMISSAO"
    assert tipo_pelo_nome("UHE Sobradinho") == "GERACAO" and tipo_pelo_nome("EOL Casa Nova") == "GERACAO"
    assert tipo_pelo_nome("Home Office") == ""


def test_remapear_e_filtrar_painel(client, admin):
    _cenario(client, admin)
    with SessionLocal() as db:
        rel = "\n".join(remapear(db))
        db.commit()
    assert "SE NOVA → Transmissão" in rel and "OBRA SEM NOME CLARO → Geração" in rel  # pelo nome / pelo coordenador
    assert "TECNICO UM: Transmissão → Geração" in rel  # colaborador segue a obra onde está
    ativos = {a["nome"]: a for a in client.get("/api/ativos", headers=admin).json()}
    assert ativos["SE NOVA"]["tipo_engenharia"] == "TRANSMISSAO"

    todos = client.get("/api/painel", headers=admin).json()
    ger = client.get("/api/painel", params={"engenharia": "GERACAO"}, headers=admin).json()
    tra = client.get("/api/painel", params={"engenharia": "TRANSMISSAO"}, headers=admin).json()
    assert (todos["obras"]["em_uso"], ger["obras"]["em_uso"], tra["obras"]["em_uso"]) == (3, 2, 1)
    assert (ger["efetivo"]["em_campo"], tra["efetivo"]["em_campo"]) == (1, 0)
    comp = {l["tipo"]: l for l in todos["por_engenharia"]}
    assert (comp["GERACAO"]["ativos"], comp["GERACAO"]["efetivo_obras"], comp["GERACAO"]["tecnicos"]) == (2, 100, 1)
    assert comp["TRANSMISSAO"]["efetivo_obras"] == 40 and comp["PROJETOS"]["ativos"] == 0


def test_resumo_e_exportar_excel(client, admin):
    _cenario(client, admin)
    resumo = {a["nome"]: a for a in client.get("/api/ativos/resumo", headers=admin).json()}
    assert resumo["UHE TESTE"]["colaboradores"] == 1 and resumo["SE NOVA"]["colaboradores"] == 0

    r = client.get("/api/ativos/exportar", params={"engenharia": "GERACAO"}, headers=admin)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == ["Dashboard", "Ativos", "Equipe SST"]
    nomes = [row[1] for row in wb["Ativos"].iter_rows(min_row=2, values_only=True)]
    assert nomes == ["UHE TESTE"]  # só Geração (a obra sem tipo ainda não foi remapeada aqui)
    assert wb["Dashboard"]["A5"].value == 1 and wb["Dashboard"]["B5"].value == 100
    assert [row[3] for row in wb["Equipe SST"].iter_rows(min_row=2, values_only=True)] == ["TECNICO UM"]
    assert "cpf" not in " ".join(str(c.value).lower() for c in wb["Equipe SST"][1])

    todos = load_workbook(BytesIO(client.get("/api/ativos/exportar", params={"em_uso": "todos"}, headers=admin).content))
    assert todos["Ativos"].max_row == 4


def test_coordenador_nao_exporta(client, admin):
    from conftest import entrar
    c = client.post("/api/coordenadores", json={"nome": "Coordenador A"}, headers=admin).json()
    client.post("/api/usuarios", json={"email": "a@teste.com", "nome": "Coord A", "perfil": "coordenador",
                                       "coordenador_id": c["id"], "senha": "senha-coord-123"}, headers=admin)
    coord = entrar(client, "a@teste.com", "senha-coord-123")
    assert client.get("/api/ativos/exportar", headers=coord).status_code == 403
    assert client.get("/api/ativos/resumo", headers=coord).status_code == 403
