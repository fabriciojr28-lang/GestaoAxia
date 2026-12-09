from datetime import date

from sqlalchemy import select

from app import models as m
from app.db import SessionLocal
from app.importar_pro import sincronizar
from conftest import entrar
from test_importar_pro import _planilha

PDF = b"%PDF-1.4 teste"


def _cenario(client, admin):
    with SessionLocal() as db:
        a = m.Coordenador(nome="RAFAEL COSTA LEANDRO BITU", chave="RAFAEL COSTA LEANDRO BITU", apelido="RAFAEL BITU")
        b = m.Coordenador(nome="OUTRO COORDENADOR", chave="OUTRO COORDENADOR")
        ativo = m.Ativo(nome="SE ALAGOINHAS", chave="SE ALAGOINHAS", coordenador=a)
        outro = m.Ativo(nome="UHE OUTRA", chave="UHE OUTRA", coordenador=b)
        hwm = m.Contratada(nome="HWM ENGENHARIA", chave="HWM ENGENHARIA")
        db.add_all([a, b, ativo, outro, hwm])
        db.commit()
        ids = {"coord": a.id, "outro_coord": b.id, "ativo": ativo.id, "outro": outro.id, "contratada": hwm.id}
    for email, cid in (("a@teste.com", ids["coord"]), ("b@teste.com", ids["outro_coord"])):
        client.post("/api/usuarios", json={"email": email, "nome": email[0].upper() + " Coord", "perfil": "coordenador",
                                           "coordenador_id": cid, "senha": "senha-coord-123"}, headers=admin)
    return ids, entrar(client, "a@teste.com", "senha-coord-123"), entrar(client, "b@teste.com", "senha-coord-123")


def _enviar(client, headers, ids, **extra):
    dados = {"ativo_id": ids["ativo"], "data_documento": "2026-07-09", "contratada_id": ids["contratada"],
             "atividade": "Lançamento de cabos", "observacao": "Revisão 1", **extra}
    arquivos = {"arquivo_apr": ("APR assinada.pdf", PDF, "application/pdf"),
                "arquivo_pex": ("PEX.pdf", PDF, "application/pdf")}
    return client.post("/api/pro-documentos", data=dados, files=arquivos, headers=headers)


def test_envio_aprovacao_e_contagem(client, admin):
    ids, coord, outro = _cenario(client, admin)
    r = _enviar(client, admin, ids, nao_aplicaveis="lista_rpac")
    assert r.status_code == 201, r.text
    reg_id = r.json()["registro_pro_id"]

    reg = client.get("/api/pro", headers=admin).json()[0]
    assert (reg["apr"], reg["pex"], reg["lista_rpac"], reg["cr"]) == ("A_VALIDAR", "A_VALIDAR", "NA", "PENDENTE")
    pend = client.get("/api/pendencias", params={"categoria": "PRO_APROVAR"}, headers=admin).json()
    assert len(pend) == 1 and pend[0]["coordenador"]["id"] == ids["coord"] and "APR, PEX" in pend[0]["descricao"]

    # o coordenador do ativo vê e avalia; o outro não vê nada
    docs = client.get("/api/pro-documentos", headers=coord).json()
    assert len(docs) == 2 and all(d["pode_avaliar"] for d in docs)
    assert client.get("/api/pro-documentos", headers=outro).json() == []
    apr = next(d for d in docs if d["campo"] == "apr")
    pex = next(d for d in docs if d["campo"] == "pex")
    assert client.post(f"/api/pro-documentos/{apr['id']}/avaliar", json={"aprovado": True}, headers=outro).status_code == 404
    baixado = client.get(f"/api/pro-documentos/{apr['id']}/arquivo", headers=coord)
    assert baixado.status_code == 200 and baixado.content == PDF

    r = client.post(f"/api/pro-documentos/{apr['id']}/avaliar", json={"aprovado": True}, headers=coord)
    assert r.status_code == 200 and r.json()["status"] == "APROVADO" and r.json()["avaliado_por"] == "A Coord"
    assert client.post(f"/api/pro-documentos/{pex['id']}/avaliar", json={"aprovado": False}, headers=coord).status_code == 422
    client.post(f"/api/pro-documentos/{pex['id']}/avaliar", json={"aprovado": False, "comentario": "Falta assinatura"}, headers=coord)

    reg = client.get("/api/pro", headers=coord).json()[0]
    assert (reg["apr"], reg["pex"]) == ("OK", "PENDENTE")  # contabilizado automaticamente
    assert reg["status_documental"] == "Incompleto" and reg["aderencia"] == 0.2  # 1 OK de 5 aplicáveis
    assert client.get("/api/pendencias", params={"categoria": "PRO_APROVAR"}, headers=admin).json() == []

    # coordenador não envia para obra de outra equipe
    assert _enviar(client, coord, ids, ativo_id=ids["outro"]).status_code == 403
    # mesma atividade: novo envio do PEX corrigido
    r = client.post("/api/pro-documentos", data={"ativo_id": ids["ativo"], "data_documento": "2026-07-10",
                                                  "registro_pro_id": reg_id},
                    files={"arquivo_pex": ("PEX v2.pdf", PDF, "application/pdf")}, headers=coord)
    assert r.status_code == 201 and r.json()["registro_pro_id"] == reg_id


def test_planilha_atrasada_nao_desfaz_aprovacao(client, admin, tmp_path):
    ids, coord, _ = _cenario(client, admin)
    _enviar(client, admin, ids)
    apr = next(d for d in client.get("/api/pro-documentos", headers=coord).json() if d["campo"] == "apr")
    client.post(f"/api/pro-documentos/{apr['id']}/avaliar", json={"aprovado": True}, headers=coord)

    # a planilha ainda traz APR e PEX pendentes para esta atividade
    arquivo = _planilha(tmp_path, [("SE ALAGOINHAS", date(2026, 7, 9), "Lançamento de cabos", "PENDENTE")])
    from openpyxl import load_workbook
    wb = load_workbook(arquivo)
    wb.active.cell(6, 8).value = "PENDENTE"  # coluna APR
    wb.save(arquivo)
    with SessionLocal() as db:
        rel = "\n".join(sincronizar(db, arquivo))
        db.commit()
        reg = db.scalars(select(m.RegistroPRO)).one()
        assert (reg.apr, reg.pex) == ("OK", "A_VALIDAR")
    assert "Documentos mantidos como enviados/aprovados no sistema: 2" in rel


def test_validacoes(client, admin):
    ids, coord, _ = _cenario(client, admin)
    r = client.post("/api/pro-documentos", data={"ativo_id": ids["ativo"], "data_documento": "2026-07-09",
                                                 "contratada_id": ids["contratada"], "atividade": "Teste"}, headers=admin)
    assert r.status_code == 422  # sem nenhum documento
    r = client.post("/api/pro-documentos", data={"ativo_id": ids["ativo"], "data_documento": "2026-07-09",
                                                 "contratada_id": ids["contratada"], "atividade": "Teste"},
                    files={"arquivo_apr": ("virus.exe", b"x", "application/octet-stream")}, headers=admin)
    assert r.status_code == 422 and "tipo de arquivo" in r.json()["detail"]
    _enviar(client, admin, ids)
    doc = client.get("/api/pro-documentos", headers=admin).json()[0]
    assert client.delete(f"/api/pro-documentos/{doc['id']}", headers=coord).status_code == 403  # não foi ele que enviou
    assert client.delete(f"/api/pro-documentos/{doc['id']}", headers=admin).status_code == 204
    leitura = client.post("/api/usuarios", json={"email": "l@teste.com", "nome": "Leitura", "perfil": "leitura",
                                                 "senha": "senha-leitura-1"}, headers=admin)
    assert leitura.status_code in (200, 201)
    assert _enviar(client, entrar(client, "l@teste.com", "senha-leitura-1"), ids).status_code == 403


def test_nova_versao_reprovada_nao_tira_documento_ja_ok(client, admin):
    ids, coord, _ = _cenario(client, admin)
    reg_id = _enviar(client, admin, ids).json()["registro_pro_id"]
    apr = next(d for d in client.get("/api/pro-documentos", headers=coord).json() if d["campo"] == "apr")
    client.post(f"/api/pro-documentos/{apr['id']}/avaliar", json={"aprovado": True}, headers=coord)
    client.post("/api/pro-documentos", data={"ativo_id": ids["ativo"], "data_documento": "2026-07-10", "registro_pro_id": reg_id},
                files={"arquivo_apr": ("APR v2.pdf", PDF, "application/pdf")}, headers=admin)
    assert client.get("/api/pro", headers=admin).json()[0]["apr"] == "OK"  # continua contando enquanto avalia
    v2 = next(d for d in client.get("/api/pro-documentos", params={"status": "AGUARDANDO"}, headers=coord).json() if d["campo"] == "apr")
    client.post(f"/api/pro-documentos/{v2['id']}/avaliar", json={"aprovado": False, "comentario": "Versão errada"}, headers=coord)
    assert client.get("/api/pro", headers=admin).json()[0]["apr"] == "OK"
