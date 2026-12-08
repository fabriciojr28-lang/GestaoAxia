from datetime import date, datetime

from openpyxl import Workbook
from sqlalchemy import select

from app import models as m
from app.db import SessionLocal
from app.importar_pro import sincronizar

CABECALHO = ["Nº", "Contratada", "Ativo", "Coordenador técnico", "Data", "Atividade", "PEX", "APR",
             "Fórum de aprovação", "Lista de forum de Aprovação", "Lista RPAC", "CR", "Observação original",
             "Status documental", "OK", "Em aberto", "Aderência", "Checagem da data", "Responsável pela ação",
             "Próxima ação", "Link da evidência", "Prazo"]


def _planilha(tmp_path, linhas):
    wb = Workbook()
    ws = wb.active
    ws.title = "Controle PRO"
    for _ in range(4):
        ws.append([])
    ws.append(CABECALHO)
    for i, (ativo, data, atividade, doc) in enumerate(linhas, start=1):
        ws.append([i, "HWM Engenharia", ativo, "RAFAEL BITU", data, atividade, doc, "OK", "OK", "OK", "OK", "OK"])
    arquivo = tmp_path / "Controle Evidencias PRO - GERAL (1).xlsx"
    wb.save(arquivo)
    return arquivo


def test_atualiza_pro_casando_registros_e_fecha_pendencia(client, admin, tmp_path):
    with SessionLocal() as db:
        coord = m.Coordenador(nome="RAFAEL COSTA LEANDRO BITU", chave="RAFAEL COSTA LEANDRO BITU", apelido="RAFAEL BITU")
        ativo = m.Ativo(nome="SE ALAGOINHAS", chave="SE ALAGOINHAS", coordenador=coord)
        hwm = m.Contratada(nome="HWM ENGENHARIA", chave="HWM ENGENHARIA")
        db.add_all([
            m.RegistroPRO(contratada=hwm, ativo=ativo, coordenador=coord, data=date(2026, 7, 9),
                          atividade="Lançamento de cabos", pex="PENDENTE", observacao="obs antiga"),
            m.RegistroPRO(contratada=hwm, ativo=ativo, coordenador=coord, data=date(2026, 1, 1), atividade="Saiu"),
        ])
        db.commit()
    assert any(p["categoria"] == "PRO_DOCUMENTOS" for p in client.get("/api/pendencias", headers=admin).json())

    arquivo = _planilha(tmp_path, [
        ("SE ALAGOINHAS", datetime(2026, 7, 9), "LANÇAMENTO DE CABOS", "OK"),
        ("SE ALAGOINHA", datetime(2026, 9, 1), "Montagem", "OK"),  # grafia antiga do mesmo ativo
    ])
    with SessionLocal() as db:
        relatorio = sincronizar(db, arquivo)
        db.commit()
        registros = db.scalars(select(m.RegistroPRO).order_by(m.RegistroPRO.data)).all()
        assert [(p.atividade, p.pex, p.ativo.nome) for p in registros] == [
            ("LANÇAMENTO DE CABOS", "OK", "SE ALAGOINHAS"), ("Montagem", "OK", "SE ALAGOINHAS")]
        assert registros[0].observacao == "obs antiga"  # vazio na planilha não apaga
    assert "Registros novos: 1" in relatorio and "Registros excluídos (saíram da planilha): 1" in relatorio
    assert client.get("/api/pendencias", headers=admin).json() == []
