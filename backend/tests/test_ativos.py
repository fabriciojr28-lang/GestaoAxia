from datetime import datetime

from openpyxl import Workbook

from app.db import SessionLocal
from app.importar_ativos import sincronizar

CABECALHO = ["ID registro", "Engenharia", "Tipo de ativo", "Projeto / ativo", "UF", "Região", "Cidade de apoio",
             "Efetivo", "Situação da obra", "Situação TST", "Construtora / montadora", "Gestor Axia",
             "Telefone gestor Axia", "Gestor fiscalização", "Telefone fiscalização", "Engenheiro SST",
             "Técnico SST", "Início da obra", "Energização prevista", "Finalização da obra", "Observações de gestão"]


def _linha(codigo, nome, situacao="EM ANDAMENTO", cidade="ALAGOINHAS-BA", inicio=datetime(2026, 1, 27), tecnico="EDUARDO"):
    return [codigo, "Transmissão", "SE", nome, "BA", "Nordeste", cidade, 16, situacao, "MOBILIZADO", "ENIND",
            "LORENA", "(81) 9529 0051", "Não informado", "Não informado", "Helder Damasceno", tecnico,
            inicio, datetime(2027, 1, 11), "Não informado", None]


def _planilha(tmp_path, linhas):
    wb = Workbook()
    ws = wb.active
    ws.title = "Matriz"
    ws.append(["Matriz de obras e ativos"])
    ws.append([])
    ws.append(CABECALHO)
    for linha in linhas:
        ws.append(linha)
    arquivo = tmp_path / "Gestao Ativos.xlsx"
    wb.save(arquivo)
    return arquivo


def test_sincroniza_matriz_mescla_grafia_antiga_e_nao_apaga_com_vazio(client, admin, tmp_path):
    coord = client.post("/api/coordenadores", json={"nome": "Helder Pereira Nunes Damasceno"}, headers=admin).json()
    antigo = client.post("/api/ativos", json={"nome": "SE Alagoinha", "numero": "7"}, headers=admin).json()
    certo = client.post("/api/ativos", json={"nome": "SE Alagoinhas", "municipio": "Alagoinhas"}, headers=admin).json()
    pessoa = client.post("/api/colaboradores", json={"nome": "Ana Lopes", "ativo_atual_id": antigo["id"]},
                         headers=admin).json()
    arquivo = _planilha(tmp_path, [
        _linha("AX-008", "SE ALAGOINHAS", cidade=""),
        _linha("AX-090", "SE NOVA", situacao="FINALIZADO", cidade="CATU - BA", inicio=datetime(2025, 1, 1)),
        _linha("AX-091", "SE NOVA", situacao="A INICIAR", cidade="CATU - BA", tecnico="Não informado"),
    ])

    with SessionLocal() as db:
        relatorio = sincronizar(db, arquivo)
        db.commit()
    assert any("aparece 2x" in linha for linha in relatorio)

    ativos = {a["nome"]: a for a in client.get("/api/ativos", headers=admin).json()}
    assert "SE ALAGOINHA" not in ativos  # mesclado
    a = ativos["SE ALAGOINHAS"]
    assert a["id"] == certo["id"] and a["numero"] == "7"  # herdou o número da grafia antiga
    assert a["municipio"] == "ALAGOINHAS"  # cidade vazia na Matriz não apaga
    assert a["codigo"] == "AX-008" and a["efetivo"] == 16 and a["situacao_obra"] == "EM_ANDAMENTO"
    assert a["coordenador_id"] == coord["id"]  # 'Helder Damasceno' casa com o nome completo
    assert a["gestor_fiscalizacao"] == "" and a["inicio_obra"] == "2026-01-27" and a["finalizacao_obra"] is None
    assert client.get(f"/api/colaboradores/{pessoa['id']}", headers=admin).json()["ativo_atual_id"] == certo["id"]

    nova = ativos["SE NOVA"]
    assert nova["codigo"] == "AX-091" and nova["situacao_obra"] == "A_INICIAR" and nova["em_uso"]
    assert nova["municipio"] == "CATU" and "AX-090" in nova["observacoes"]


def test_api_salva_campos_da_matriz(client, admin):
    r = client.post("/api/ativos", json={"nome": "SE Teste", "codigo": "ax-100", "tipo_ativo": "se", "efetivo": 5,
                                         "situacao_obra": "PARALISADA", "situacao_tst": "MOBILIZADO",
                                         "inicio_obra": "2026-02-01", "tecnico_sst": "  JOAO   SILVA "},
                    headers=admin)
    assert r.status_code == 201, r.text
    a = r.json()
    assert (a["codigo"], a["tipo_ativo"], a["tecnico_sst"]) == ("AX-100", "SE", "JOAO SILVA")
    assert client.post("/api/ativos", json={"nome": "SE X", "situacao_obra": "QUALQUER"},
                       headers=admin).status_code == 422


def test_importa_matriz_pela_tela(client, admin, tmp_path):
    arquivo = _planilha(tmp_path, [_linha("A-01", "SE Alagoinhas")])
    with open(arquivo, "rb") as f:
        r = client.post("/api/importacoes/ativos", headers=admin,
                        files={"arquivo": ("Gestao Ativos.xlsx", f, "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert any("Ativos novos: 1" in linha for linha in r.json()["relatorio"])
    assert [a["nome"] for a in client.get("/api/ativos", headers=admin).json()] == ["SE ALAGOINHAS"]

    # planilha errada não grava nada e explica o motivo
    errado = tmp_path / "outra.xlsx"
    Workbook().save(errado)
    with open(errado, "rb") as f:
        r = client.post("/api/importacoes/ativos", headers=admin, files={"arquivo": ("outra.xlsx", f)})
    assert r.status_code == 422 and "Matriz" in r.json()["detail"]
    r = client.post("/api/importacoes/pro", headers=admin, files={"arquivo": ("x.csv", b"a;b")})
    assert r.status_code == 422
    # a última importação fica registrada (quem/quando/arquivo)
    ultima = client.get("/api/importacoes/ultima", params={"tipo": "ativos"}, headers=admin).json()
    assert ultima["arquivo"] == "Gestao Ativos.xlsx" and ultima["usuario"] and ultima["importado_em"]
    assert client.get("/api/importacoes/ultima", params={"tipo": "pro"}, headers=admin).json() is None
