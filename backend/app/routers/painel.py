"""Indicadores do painel e listas de opções para os formulários."""
from collections import Counter
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..engenharia import Mapa
from ..escopo import Escopo
from ..security import interno_ou_lote, usuario_atual
from ..servicos import mes_esta_fechado, movimentacoes_do_mes, primeiro_dia

router = APIRouter(prefix="/api", tags=["painel"])


@router.get("/opcoes")
def opcoes(_=Depends(usuario_atual)):
    return {
        "perfis": m.PERFIS,
        "tipos_engenharia": m.TIPOS_ENGENHARIA,
        "ufs": m.UFS,
        "veiculos": m.VEICULOS,
        "hospedagens": m.HOSPEDAGENS,
        "situacoes_colaborador": m.SITUACOES_COLABORADOR,
        "tipos_movimentacao": m.TIPOS_MOVIMENTACAO,
        "tipos_com_periodo": sorted(m.TIPOS_COM_PERIODO),
        "tipos_programacao": m.TIPOS_PROGRAMACAO,
        "tipos_programacao_folga": sorted(m.TIPOS_PROGRAMACAO_FOLGA),
        "tipos_agenda": m.TIPOS_AGENDA,
        "tipos_com_destino": sorted(m.TIPOS_COM_DESTINO),
        "status_fechamento": m.STATUS_FECHAMENTO,
        "situacoes_doc": m.SITUACOES_DOC,
        "situacoes_obra": m.SITUACOES_OBRA,
        "situacoes_tst": m.SITUACOES_TST,
        "tipos_ativo": m.TIPOS_ATIVO,
        "categorias_pendencia": m.CATEGORIAS_PENDENCIA,
        "status_pendencia": m.STATUS_PENDENCIA,
        "status_transferencia": m.STATUS_TRANSFERENCIA,
        "documentos_pro": m.DOCUMENTOS_PRO,
    }


def _comparativo(db: Session, mapa: Mapa, esc: Escopo) -> list[dict]:
    """Números lado a lado por tipo de engenharia (sem o filtro de engenharia; no lote, só o lote)."""
    hoje = date.today()
    linhas = {k: {"tipo": k, "rotulo": r, "ativos": 0, "efetivo_obras": 0, "tecnicos": 0, "pendencias_abertas": 0,
                  "pro_registros": 0, "pro_completos": 0, "planos_abertos": 0, "planos_fora_prazo": 0,
                  "ocorrencias_12m": 0} for k, r in m.TIPOS_ENGENHARIA.items()}
    linhas[""] = {**linhas["TRANSMISSAO"], "tipo": "", "rotulo": "Não informado"}
    linhas[""] = {k: (0 if isinstance(v, int) else v) for k, v in linhas[""].items()}

    def soma(tipo, campo, n=1):
        linhas.get(tipo or "", linhas[""])[campo] += n

    em_uso = {}
    for a in db.scalars(select(m.Ativo).where(m.Ativo.em_uso.is_(True))):
        if not esc.ok(ativo_id=a.id):
            continue
        em_uso[a.id] = a.tipo_engenharia
        soma(a.tipo_engenharia, "ativos")
        soma(a.tipo_engenharia, "efetivo_obras", a.efetivo or 0)
    # técnicos = mobilizados numa obra em uso (mesma conta da aba Ativos)
    for c in db.scalars(select(m.Colaborador).where(m.Colaborador.situacao != "DESMOBILIZADO")):
        if c.ativo_atual_id in em_uso:
            soma(em_uso[c.ativo_atual_id], "tecnicos")
    for p in db.scalars(select(m.Pendencia).where(m.Pendencia.status == "ABERTA")):
        if not esc.ok(p.ativo_id, p.coordenador_id, p.colaborador_id):
            continue
        soma(mapa.de(p.ativo_id, p.coordenador_id, p.colaborador_id), "pendencias_abertas")
    for r in db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.aprovacao == "APROVADO")):
        if not esc.ok(r.ativo_id, r.coordenador_id):
            continue
        t = mapa.de(r.ativo_id, r.coordenador_id)
        soma(t, "pro_registros")
        soma(t, "pro_completos", r.status_documental == "Completo")
    for p in db.scalars(select(m.PlanoAcao).where(m.PlanoAcao.status != "CONCLUIDO")):
        if not esc.ok(ativo_id=p.ativo_id):
            continue
        t = mapa.de(p.ativo_id)
        soma(t, "planos_abertos")
        soma(t, "planos_fora_prazo", bool(p.data_prazo and p.data_prazo < hoje))
    for o in db.scalars(select(m.Ocorrencia).where(m.Ocorrencia.data >= hoje - timedelta(days=365))):
        if not esc.ok(o.ativo_id, o.coordenador_id):
            continue
        soma(mapa.de(o.ativo_id, o.coordenador_id), "ocorrencias_12m")
    saida = [linhas[k] for k in m.TIPOS_ENGENHARIA]
    if any(v for k, v in linhas[""].items() if isinstance(v, int)):
        saida.append(linhas[""])
    return saida


@router.get("/painel")
def painel(mes: date | None = None, engenharia: str | None = None, u=Depends(interno_ou_lote),
           db: Session = Depends(get_db)):
    """Indicadores gerais. Com `engenharia` (TRANSMISSAO, GERACAO, PROJETOS), só o que é daquele tipo.
    O administrador de lote vê os mesmos indicadores, só das obras do lote."""
    mes = primeiro_dia(mes or date.today())
    mapa = Mapa(db)
    engenharia = engenharia if engenharia in m.TIPOS_ENGENHARIA else None
    esc = Escopo(db, u)
    comparativo = _comparativo(db, mapa, esc)

    def ok(tipo: str, ativo_id=None, coordenador_id=None, colaborador_id=None) -> bool:
        return (not engenharia or tipo == engenharia) and esc.ok(ativo_id, coordenador_id, colaborador_id)

    colaboradores = [c for c in db.scalars(select(m.Colaborador)).all()
                     if ok(mapa.colaborador.get(c.id, ""), colaborador_id=c.id)]
    ativos_em_campo = [c for c in colaboradores if c.situacao != "DESMOBILIZADO"]

    movs = [x for x in movimentacoes_do_mes(db, mes)
            if ok(mapa.de(x.ativo_id, x.coordenador_id, x.colaborador_id), x.ativo_id, x.coordenador_id, x.colaborador_id)]
    movs_iniciadas = [x for x in movs if x.data_inicio >= mes]
    dias = Counter()
    em_folga_ferias = set()
    for x in movs:
        d = x.dias_no_mes(mes.year, mes.month)
        if d:
            dias[x.tipo] += d
            if x.tipo in ("FOLGA", "FERIAS"):
                em_folga_ferias.add(x.colaborador_id)

    # quem está fora hoje, pelas movimentações de período que cobrem a data de hoje
    hoje = date.today()
    fora_hoje: dict[str, set[int]] = {"FOLGA": set(), "FERIAS": set(), "AFASTADO": set()}
    for x in movimentacoes_do_mes(db, primeiro_dia(hoje)):
        if not ok(mapa.de(x.ativo_id, x.coordenador_id, x.colaborador_id), x.ativo_id, x.coordenador_id, x.colaborador_id):
            continue
        if x.tipo in fora_hoje and x.data_inicio <= hoje <= (x.data_fim or x.data_inicio):
            fora_hoje[x.tipo].add(x.colaborador_id)

    pro = [r for r in db.scalars(select(m.RegistroPRO).where(m.RegistroPRO.aprovacao == "APROVADO")).all()
           if ok(mapa.de(r.ativo_id, r.coordenador_id), r.ativo_id, r.coordenador_id)]
    status_pro = Counter(r.status_documental for r in pro)
    docs_em_aberto = Counter()
    docs_a_validar = Counter()
    for r in pro:
        for campo, rotulo in m.DOCUMENTOS_PRO.items():
            valor = getattr(r, campo)
            if valor == "PENDENTE":
                docs_em_aberto[rotulo] += 1
            elif valor == "A_VALIDAR":
                docs_a_validar[rotulo] += 1

    fechamento = [f for f in db.scalars(select(m.FechamentoMensal).where(m.FechamentoMensal.mes == mes)).all()
                  if ok(mapa.de(f.ativo_id, f.coordenador_id, f.colaborador_id), f.ativo_id, f.coordenador_id, f.colaborador_id)]

    # ---------------------------------------------------------- obras, pendências e visão por coordenador
    ativos = [a for a in db.scalars(select(m.Ativo)) if a.em_uso and ok(a.tipo_engenharia, ativo_id=a.id)]
    por_situacao_obra = Counter(m.SITUACOES_OBRA.get(a.situacao_obra, "Não informado") for a in ativos)
    proximas = sorted((a for a in ativos if a.energizacao_prevista and hoje <= a.energizacao_prevista <= hoje + timedelta(days=90)),
                      key=lambda a: a.energizacao_prevista)
    sem_tecnico = sorted(a.nome for a in ativos if a.situacao_obra == "EM_ANDAMENTO" and not a.tecnico_sst)
    na_obra = Counter(c.ativo_atual_id for c in ativos_em_campo if c.ativo_atual_id)
    andamento_sem_equipe = sorted(a.nome for a in ativos if a.situacao_obra == "EM_ANDAMENTO" and not na_obra[a.id])

    abertas = [p for p in db.scalars(select(m.Pendencia).where(m.Pendencia.status == "ABERTA")).all()
               if ok(mapa.de(p.ativo_id, p.coordenador_id, p.colaborador_id), p.ativo_id, p.coordenador_id, p.colaborador_id)]
    vencidas = [p for p in abertas if p.prazo and p.prazo < hoje]
    um_ano = hoje - timedelta(days=365)
    ocorr = [o for o in db.scalars(select(m.Ocorrencia).where(m.Ocorrencia.data >= um_ano)).all()
             if ok(mapa.de(o.ativo_id, o.coordenador_id), o.ativo_id, o.coordenador_id)]
    com_login = set(db.scalars(select(m.Usuario.coordenador_id).where(
        m.Usuario.perfil.in_(("coordenador", "gestor_lote")), m.Usuario.ativo.is_(True))))
    fora_ids = set().union(*fora_hoje.values())

    coordenadores = []
    for co in db.scalars(select(m.Coordenador).where(m.Coordenador.em_atividade.is_(True)).order_by(m.Coordenador.nome)):
        if not esc.tudo and co.id != esc.coordenador_id:
            continue
        meus_ativos = {a.id for a in ativos if a.coordenador_id == co.id}
        equipe = [c for c in ativos_em_campo
                  if c.coordenador_id == co.id or (c.ativo_atual_id in meus_ativos)]
        if engenharia and not meus_ativos and not equipe:
            continue  # coordenador sem nada deste tipo de engenharia
        coordenadores.append({
            "id": co.id, "nome": co.nome, "login": co.id in com_login,
            "ativos": len(meus_ativos),
            "efetivo_obras": sum(a.efetivo or 0 for a in ativos if a.id in meus_ativos),
            "em_campo": len(equipe),
            "fora_hoje": sum(1 for c in equipe if c.id in fora_ids),
            "cadastros_incompletos": sum(1 for c in equipe if c.pendencias_cadastro),
            "pendencias_abertas": sum(1 for p in abertas if p.coordenador_id == co.id),
            "pendencias_vencidas": sum(1 for p in vencidas if p.coordenador_id == co.id),
            "ocorrencias_12m": sum(1 for o in ocorr if (o.ativo.coordenador_id if o.ativo else o.coordenador_id) == co.id),
        })

    por_coord = Counter(c.coordenador.nome if c.coordenador else "Sem coordenador" for c in ativos_em_campo)
    por_ativo_pro: dict[str, dict] = {}
    for r in pro:
        item = por_ativo_pro.setdefault(r.ativo.nome, {"ativo": r.ativo.nome, "registros": 0, "completos": 0,
                                                        "docs_em_aberto": 0, "ok": 0, "aplicaveis": 0})
        item["registros"] += 1
        item["completos"] += r.status_documental == "Completo"
        item["docs_em_aberto"] += len(r.documentos_em_aberto)
        item["ok"] += r.qtd_ok
        item["aplicaveis"] += r.qtd_aplicaveis
    for item in por_ativo_pro.values():
        item["aderencia"] = round(item["ok"] / item["aplicaveis"], 4) if item["aplicaveis"] else None

    return {
        "mes": mes.isoformat(),
        "engenharia": engenharia,
        "por_engenharia": comparativo,
        "mes_fechado": mes_esta_fechado(db, mes),
        "efetivo": {
            "total": len(colaboradores),
            "em_campo": len(ativos_em_campo),
            "por_situacao": {k: sum(1 for c in colaboradores if c.situacao == k) for k in m.SITUACOES_COLABORADOR},
            "por_tipo_engenharia": dict(Counter(m.TIPOS_ENGENHARIA.get(mapa.colaborador.get(c.id), "Não informado")
                                                for c in ativos_em_campo)),
            "por_coordenador": dict(por_coord.most_common()),
            "cadastros_incompletos": sum(1 for c in colaboradores if c.pendencias_cadastro),
            "fora_hoje": {
                "total": len(set().union(*fora_hoje.values())),
                "folga": len(fora_hoje["FOLGA"]), "ferias": len(fora_hoje["FERIAS"]),
                "afastado": len(fora_hoje["AFASTADO"]),
            },
        },
        "movimentacoes": {
            "no_mes": len(movs_iniciadas),
            "pessoas_movimentadas": len({x.colaborador_id for x in movs_iniciadas}),
            "por_tipo": {m.TIPOS_MOVIMENTACAO[k]: v for k, v in Counter(x.tipo for x in movs_iniciadas).items()},
            "pessoas_folga_ferias": len(em_folga_ferias),
            "dias_folga": dias["FOLGA"],
            "dias_ferias": dias["FERIAS"],
            "dias_afastado": dias["AFASTADO"],
            "ultimas": [
                {"id": x.id, "colaborador": x.colaborador.nome, "tipo": m.TIPOS_MOVIMENTACAO[x.tipo],
                 "ativo": x.ativo.nome if x.ativo else "", "data_inicio": x.data_inicio.isoformat(),
                 "data_fim": x.data_fim.isoformat() if x.data_fim else None}
                for x in sorted(movs_iniciadas, key=lambda x: (x.data_inicio, x.id), reverse=True)[:8]
            ],
        },
        "pro": {
            "registros": len(pro),
            "completos": status_pro.get("Completo", 0),
            "incompletos": status_pro.get("Incompleto", 0),
            "sem_evidencia": status_pro.get("Sem evidência", 0),
            "completude": round(status_pro.get("Completo", 0) / len(pro), 4) if pro else None,
            "ativos": len({r.ativo_id for r in pro}),
            "docs_em_aberto": {rotulo: docs_em_aberto.get(rotulo, 0) for rotulo in m.DOCUMENTOS_PRO.values()},
            "docs_a_validar": {rotulo: docs_a_validar.get(rotulo, 0) for rotulo in m.DOCUMENTOS_PRO.values()},
            "prazos_vencidos": sum(1 for r in pro if r.prazo_vencido),
            "por_ativo": sorted(por_ativo_pro.values(), key=lambda i: (-i["docs_em_aberto"], i["ativo"])),
        },
        "obras": {
            "em_uso": len(ativos),
            "por_situacao": dict(por_situacao_obra.most_common()),
            "proximas_energizacoes": [{"id": a.id, "nome": a.nome, "data": a.energizacao_prevista.isoformat(),
                                       "coordenador": a.coordenador.nome if a.coordenador else ""} for a in proximas],
            "em_andamento_sem_tecnico": sem_tecnico,
            "em_andamento_sem_equipe": andamento_sem_equipe,
            "efetivo_total": sum(a.efetivo or 0 for a in ativos),
            "sem_efetivo": sum(1 for a in ativos if not a.efetivo),
            # efetivo da obra (Matriz) x técnicos SST mobilizados nela
            "efetivo_por_ativo": sorted(
                ({"id": a.id, "nome": a.nome, "coordenador": a.coordenador.nome if a.coordenador else "",
                  "efetivo": a.efetivo or 0, "tecnicos": na_obra[a.id],
                  "energizacao_prevista": a.energizacao_prevista, "finalizacao_obra": a.finalizacao_obra}
                 for a in ativos if a.efetivo or na_obra[a.id]),
                key=lambda x: (-x["efetivo"], x["nome"])),
        },
        "pendencias": {
            "abertas": len(abertas),
            "vencidas": len(vencidas),
            "sem_coordenador": sum(1 for p in abertas if not p.coordenador_id),
            "por_categoria": dict(Counter(m.CATEGORIAS_PENDENCIA.get(p.categoria, p.categoria) for p in abertas).most_common()),
        },
        "coordenadores": coordenadores,
        "fechamento": {
            "linhas": len(fechamento),
            "veiculos": {rot: sum(1 for f in fechamento if f.veiculo == k) for k, rot in m.VEICULOS.items()}
            | {"Sem tipo": sum(1 for f in fechamento if not f.veiculo)},
            "hospedagens": {rot: sum(1 for f in fechamento if f.hospedagem == k) for k, rot in m.HOSPEDAGENS.items()}
            | {"Sem hospedagem": sum(1 for f in fechamento if not f.hospedagem)},
        },
    }
