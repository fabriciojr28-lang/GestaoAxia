from datetime import datetime
from io import BytesIO

from openpyxl import Workbook

CAB_EFETIVO = ["TIPO DE ENGENHARIA", "COLABORADORES", "COORD. TÉC", "IDENTIFICAÇÃO DO ATIVO", "CPF", "FUNÇÃO",
               "MATRICULA", "STATUS", "DATA DE ADMISSÃO", "DATA DE DEMISSÃO", "ESTADO (REGIÃO NORDESTE)",
               "CIDADE DE ORIGEM / RESIDÊNCIA", "FÉRIAS(INICIO)", "FÉRIAS(FIM)", "TELEFONE / CORPORATIVO",
               "TELEFONE /  PESSOAL", "E-MAIL CORPORATIVO", "E-MAIL PESSOAL"]
CAB_MOV = ["TIPO DE ENGENHARIA", "COORDENADOR RESPONSÁVEL", "COLABORADOR", "ATIVO / OBRA", "ESTADO (UF)", "MUNICÍPIO",
           "DATA INÍCIO", "DATA FIM", "SITUAÇÃO / MOVIMENTAÇÃO", "OBSERVAÇÕES"]
CAB_FECHAMENTO = ["N° ATIVO", "TIPO DE ENGENHARIA", "ATIVO", "ESTADO (UF)", "MUNICÍPIO", "COORD. TÉC", "PROFISSIONAL",
                  "STATUS", "INÍCIO", "FIM", "TIPO DE VEÍCULO", "HOSPEDAGEM", "OBSERVAÇÃO"]


def _xlsx(abas: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for titulo, linhas in abas.items():
        ws = wb.create_sheet(titulo)
        for linha in linhas:
            ws.append(linha)
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


def _enviar(client, headers, tipo, conteudo, nome):
    return client.post(f"/api/importacoes/{tipo}", headers=headers, files={"arquivo": (nome, conteudo)})


def _efetivo(nome, coord, obra, email="", telefone="", status="MOBILIZADO", ferias=(None, None)):
    return ["ENGENHARIA DE TRANSMISSÃO", nome, coord, obra, "", "TÉCNICO DE SEGURANÇA DO TRABALHO", "", status,
            datetime(2026, 2, 2), None, "BAHIA", "SALVADOR-BA", *ferias, telefone, "", email, ""]


def test_efetivo_atualiza_sem_apagar_e_sem_mudar_equipe(client, admin):
    helder = client.post("/api/coordenadores", json={"nome": "Helder Pereira Nunes Damasceno"}, headers=admin).json()
    rafael = client.post("/api/coordenadores", json={"nome": "Rafael Costa Leandro Bitu"}, headers=admin).json()
    obra = client.post("/api/ativos", json={"nome": "SE Alagoinhas", "coordenador_id": helder["id"]}, headers=admin).json()
    ana = client.post("/api/colaboradores", json={"nome": "Ana Lopes", "coordenador_id": helder["id"],
                                                  "ativo_atual_id": obra["id"], "telefone_pessoal": "(71) 9999-0000"},
                      headers=admin).json()
    total_ativos = len(client.get("/api/ativos", headers=admin).json())

    r = _enviar(client, admin, "efetivo", _xlsx({"EFETIVO SST BV": [CAB_EFETIVO,
        _efetivo("ANA LOPES", "RAFAEL COSTA LEANDRO BITU", "SE ALAGOINHAS", email="Ana.Lopes@BV.com",
                 ferias=(datetime(2026, 10, 5), datetime(2026, 10, 19))),
        _efetivo("BRUNO NOVO", "HELDER PEREIRA NUNES DAMASCENO", "SE OBRA QUE NAO EXISTE"),
    ]}), "EFETIVO SST BV.xlsx")
    assert r.status_code == 200, r.text
    texto = "\n".join(r.json()["relatorio"])
    assert "Colaboradores novos: 1" in texto
    assert "ANA LOPES: coordenador no sistema HELDER" in texto  # diferença só reportada
    assert "SE OBRA QUE NAO EXISTE" in texto
    assert "Férias lançadas como movimentação: 1" in texto

    a = client.get(f"/api/colaboradores/{ana['id']}", headers=admin).json()
    assert a["email_corporativo"] == "ana.lopes@bv.com"
    assert a["telefone_pessoal"] == "(71) 9999-0000"  # célula vazia não apaga
    assert a["coordenador_id"] == helder["id"]         # equipe é controlada por transferência
    novo = next(c for c in client.get("/api/colaboradores", headers=admin).json() if c["nome"] == "BRUNO NOVO")
    assert novo["coordenador_id"] == helder["id"] and novo["ativo_atual_id"] is None
    assert len(client.get("/api/ativos", headers=admin).json()) == total_ativos  # nenhum ativo inventado

    # faturamento: veículo e hospedagem
    mov = lambda tipo, ini, fim=None, obra="SE ALAGOINHAS": [  # noqa: E731
        "TRANSMISSÃO", "HELDER", "ANA LOPES", obra, "BA", "ALAGOINHAS", ini, fim, tipo, ""]
    planilha = _xlsx({
        "FECHAMENTO MENSAL": [CAB_FECHAMENTO,
            ["", "TRANSMISSÃO", "SE ALAGOINHAS", "BA", "ALAGOINHAS", "HELDER", "ANA LOPES", "MOBILIZADO NA OBRA",
             datetime(2026, 2, 2), None, "V3 - SUV", "H2 - NECESSITA DE HOTEL PERMANENTE", ""],
            ["", "TRANSMISSÃO", "SE ALAGOINHAS", "BA", "ALAGOINHAS", "HELDER", "FULANO SEM CADASTRO", "MOBILIZADO NA OBRA",
             None, None, "V1 - LEVE(MOB E KWID)", "H0 - LOCAL", ""]],
        "MOVIMENTAÇÃO(FATURAMENTO)": [CAB_MOV,
            mov("MOBILIZADO", datetime(2026, 2, 2)),
            mov("FOLGA", datetime(2026, 3, 1), datetime(2026, 3, 10)),
            mov("FÉRIAS", datetime(2026, 10, 5), datetime(2026, 10, 19)),  # já veio do EFETIVO
            mov("FOLGA", None, None)],
        "DASHBOARD GERENCIAL": [["DASHBOARD"]],
    })
    r = _enviar(client, admin, "faturamento", planilha, "Faturamento Movimentacao Mensal.xlsx")
    assert r.status_code == 200, r.text
    texto = "\n".join(r.json()["relatorio"])
    assert "Colaboradores com veículo/hospedagem atualizados: 1" in texto and "FULANO SEM CADASTRO" in texto
    a = client.get(f"/api/colaboradores/{ana['id']}", headers=admin).json()
    assert (a["veiculo"], a["hospedagem"]) == ("V3", "H2")
    assert "Movimentações novas: 2" in texto and "sem datas" in texto
    tipos = sorted(x["tipo"] for x in client.get("/api/movimentacoes", params={"colaborador_id": ana["id"]},
                                                  headers=admin).json())
    assert tipos == ["FERIAS", "FOLGA", "MOBILIZADO"]

    # reimportar a mesma planilha não duplica nada
    r = _enviar(client, admin, "faturamento", planilha, "Faturamento Movimentacao Mensal.xlsx")
    assert "Movimentações novas: 0" in "\n".join(r.json()["relatorio"])
    ultima = client.get("/api/importacoes/ultima", params={"tipo": "faturamento"}, headers=admin).json()
    assert ultima["arquivo"] == "Faturamento Movimentacao Mensal.xlsx"


def test_planilha_errada_nao_grava(client, admin):
    r = _enviar(client, admin, "faturamento", _xlsx({"Outra": [["A", "B"]]}), "x.xlsx")
    assert r.status_code == 422 and "FECHAMENTO MENSAL" in r.json()["detail"]
    r = _enviar(client, admin, "efetivo", _xlsx({"Outra": [["A", "B"]]}), "x.xlsx")
    assert r.status_code == 422 and "COLABORADORES" in r.json()["detail"]
