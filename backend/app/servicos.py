"""Regras de negócio do fluxo diário, separadas das rotas para serem testáveis."""
from calendar import monthrange
from datetime import date

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models as m
from .texto import chave_busca, limpar_nome


def na_equipe_sql(coordenador_id: int):
    """Equipe de um coordenador: quem está ligado a ele no cadastro (EFETIVO) ou quem está
    mobilizado em um ativo dele. Desmobilizados só contam pelo cadastro."""
    return or_(
        m.Colaborador.coordenador_id == coordenador_id,
        and_(m.Colaborador.situacao != "DESMOBILIZADO",
             m.Colaborador.ativo_atual_id.in_(select(m.Ativo.id).where(m.Ativo.coordenador_id == coordenador_id))),
    )


def na_equipe(colab: m.Colaborador, coordenador_id: int | None) -> bool:
    """Mesma regra de na_equipe_sql, para um colaborador já carregado."""
    if not coordenador_id:
        return False
    if colab.coordenador_id == coordenador_id:
        return True
    return (colab.situacao != "DESMOBILIZADO" and colab.ativo_atual is not None
            and colab.ativo_atual.coordenador_id == coordenador_id)


def editores_coordenadores(db: Session) -> set[int]:
    """Logins de coordenador. Registro cuja última edição foi de um deles é atualizado no sistema
    pelo próprio coordenador: as importações de planilha mantêm o que ele gravou."""
    return set(db.scalars(select(m.Usuario.id).where(m.Usuario.perfil == "coordenador")))


def primeiro_dia(valor: date) -> date:
    return valor.replace(day=1)


def limites_mes(mes: date) -> tuple[date, date]:
    return date(mes.year, mes.month, 1), date(mes.year, mes.month, monthrange(mes.year, mes.month)[1])


def salvar(db: Session, obj, usuario: m.Usuario | None, novo: bool):
    """Grava com auditoria e transforma violação de unicidade em mensagem amigável."""
    if usuario is not None:
        if novo:
            obj.criado_por_id = usuario.id
        obj.atualizado_por_id = usuario.id
    if novo:
        db.add(obj)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        texto = str(exc.orig).lower()
        if "unique" in texto and "chave" in texto:
            raise HTTPException(409, "Já existe um cadastro com esse nome (ignorando acentos e espaços).")
        if "unique" in texto:
            raise HTTPException(409, "Registro duplicado.")
        if "foreign key" in texto:
            raise HTTPException(409, "Este registro está em uso por outros lançamentos e não pode ser removido.")
        raise
    db.refresh(obj)
    return obj


def aplicar_nome(obj, nome: str):
    obj.nome = limpar_nome(nome)
    obj.chave = chave_busca(nome)


def mes_esta_fechado(db: Session, mes: date) -> bool:
    return db.get(m.MesFechado, primeiro_dia(mes)) is not None


def exigir_mes_aberto(db: Session, mes: date, usuario: m.Usuario):
    if usuario.perfil != "admin" and mes_esta_fechado(db, mes):
        raise HTTPException(423, f"O mês {mes:%m/%Y} já foi fechado. Peça a um administrador para reabrir.")


# ---------------------------------------------------------------- movimentações

def aplicar_movimentacao_no_colaborador(db: Session, mov: m.Movimentacao, hoje: date | None = None):
    """Mantém a situação/ativo atual do colaborador coerente com o lançamento mais recente.

    Só altera o colaborador se o lançamento já começou (data início <= hoje). Lançamentos
    futuros ficam registrados e passam a valer quando chegar a data.
    """
    hoje = hoje or date.today()
    if mov.data_inicio > hoje:
        return
    c = mov.colaborador
    if mov.tipo in m.TIPOS_COM_DESTINO or mov.tipo == "RETORNO_FOLGA":
        c.situacao = "MOBILIZADO"
        if mov.ativo_id:
            c.ativo_atual_id = mov.ativo_id
        # a pessoa passa para a equipe do coordenador da obra de destino (se a obra tiver um)
        destino = db.get(m.Ativo, mov.ativo_id) if mov.ativo_id else None
        novo_coord = (destino.coordenador_id if destino else None) or mov.coordenador_id
        if novo_coord:
            c.coordenador_id = novo_coord
    elif mov.tipo == "DESMOBILIZADO":
        c.situacao = "DESMOBILIZADO"
        c.data_demissao = c.data_demissao or mov.data_inicio
    elif mov.tipo in m.TIPOS_COM_PERIODO and (mov.data_fim is None or mov.data_fim >= hoje):
        c.situacao = {"FOLGA": "FOLGA", "FERIAS": "FERIAS", "AFASTADO": "AFASTADO"}[mov.tipo]
    limpar_ativos_extras(db, c)


def limpar_ativos_extras(db: Session, c: m.Colaborador):
    """Tira os vínculos adicionais que perderam o sentido (desmobilizado, virou a obra principal ou é de outra
    equipe), para não voltarem sozinhos numa mobilização futura. Sem commit."""
    principal = db.get(m.Ativo, c.ativo_atual_id) if c.ativo_atual_id else None
    equipe = {c.coordenador_id, principal.coordenador_id if principal else None} - {None}
    for v in list(c.vinculos):
        if c.situacao == "DESMOBILIZADO" or v.ativo_id == c.ativo_atual_id or v.ativo.coordenador_id not in equipe:
            c.vinculos.remove(v)


TIPOS_COM_ORIGEM = m.TIPOS_COM_DESTINO | {"RETORNO_FOLGA"}


def recalcular_origens(db: Session, colaborador_ids=None) -> int:
    """Preenche o "de onde saiu" das mobilizações e transferências pela linha do tempo de cada colaborador.

    A planilha de Faturamento traz, em cada linha, o ativo em que a pessoa ficou naquele período. A origem é o
    ativo do lançamento anterior dela (qualquer tipo com ativo: obra, folga na base, transferência...).
    Sem lançamento anterior, mantém o que já houver (ex.: o ativo do cadastro no momento do lançamento manual).
    Devolve quantas origens mudaram. Sem commit.
    """
    consulta = select(m.Movimentacao).order_by(m.Movimentacao.colaborador_id, m.Movimentacao.data_inicio, m.Movimentacao.id)
    if colaborador_ids is not None:
        ids = {i for i in colaborador_ids if i}
        if not ids:
            return 0
        consulta = consulta.where(m.Movimentacao.colaborador_id.in_(ids))
    mudou, atual, anterior = 0, None, None
    for mov in db.scalars(consulta):
        if mov.colaborador_id != atual:
            atual, anterior = mov.colaborador_id, None
        if mov.tipo in TIPOS_COM_ORIGEM:
            novo = anterior if anterior is not None else mov.ativo_origem_id
        else:
            novo = None
        if mov.ativo_origem_id != novo:
            mov.ativo_origem_id = novo
            mudou += 1
        if mov.ativo_id:
            anterior = mov.ativo_id
    return mudou


def recalcular_origens_na_inicializacao(sessao_factory):
    import logging
    try:
        with sessao_factory() as db:
            n = recalcular_origens(db)
            db.commit()
        if n:
            logging.getLogger("gestaoaxia.movimentacoes").info("Ativo de origem preenchido em %s movimentação(ões)", n)
    except Exception:
        logging.getLogger("gestaoaxia.movimentacoes").exception("Falha ao calcular o ativo de origem")


def movimentacoes_do_mes(db: Session, mes: date):
    ini, fim = limites_mes(mes)
    return db.scalars(
        select(m.Movimentacao)
        .where(m.Movimentacao.data_inicio <= fim)
        .where(or_(m.Movimentacao.data_fim.is_(None), m.Movimentacao.data_fim >= ini))
        .order_by(m.Movimentacao.data_inicio)
    ).all()


# ---------------------------------------------------------------- fechamento

def gerar_fechamento(db: Session, mes: date, usuario: m.Usuario) -> dict:
    """Cria/atualiza as linhas do fechamento do mês a partir do cadastro e das movimentações.

    - Inclui todo colaborador não desmobilizado e quem teve movimentação no mês.
    - Preenche ativo, coordenador, veículo e hospedagem do cadastro.
    - Calcula dias de folga, férias e afastamento que caem no mês.
    - Linhas já existentes mantêm o que foi editado à mão (veículo, hospedagem, observação),
      só os dias são recalculados (pela linha do tempo do colaborador, a mesma da medição).
    """
    mes = primeiro_dia(mes)
    ini, fim = limites_mes(mes)
    movs = movimentacoes_do_mes(db, mes)
    por_colab: dict[int, list[m.Movimentacao]] = {}
    for mov in movs:
        por_colab.setdefault(mov.colaborador_id, []).append(mov)

    colaboradores = db.scalars(
        select(m.Colaborador).where(
            or_(m.Colaborador.situacao != "DESMOBILIZADO", m.Colaborador.id.in_(por_colab.keys()))
        )
    ).all()
    if usuario.eh_coordenador:  # administrador de lote: gera só a equipe do lote
        from .escopo import Escopo
        esc = Escopo(db, usuario)
        colaboradores = [c for c in colaboradores if esc.ok(c.ativo_atual_id, c.coordenador_id, c.id)]
    existentes = {
        f.colaborador_id: f
        for f in db.scalars(select(m.FechamentoMensal).where(m.FechamentoMensal.mes == mes))
    }

    from .historico import medicao_colaboradores
    medicao = medicao_colaboradores(db, list(colaboradores), ini, fim)

    criadas = atualizadas = 0
    for c in colaboradores:
        lista = por_colab.get(c.id, [])
        med = medicao.get(c.id, {})  # dias contados pela linha do tempo (folga sem data fim vai até o próximo lançamento)
        dias = {"FOLGA": med.get("dias_folga", 0), "FERIAS": med.get("dias_ferias", 0),
                "AFASTADO": med.get("dias_afastado", 0)}
        ultimo = lista[-1] if lista else None

        linha = existentes.get(c.id)
        nova = linha is None
        if nova:
            linha = m.FechamentoMensal(
                mes=mes, colaborador_id=c.id,
                ativo_id=c.ativo_atual_id, coordenador_id=c.coordenador_id,
                veiculo=c.veiculo, hospedagem=c.hospedagem,
                inicio=c.data_admissao if c.data_admissao and c.data_admissao >= ini else None,
            )
        linha.dias_folga = min(dias["FOLGA"], 31)
        linha.dias_ferias = min(dias["FERIAS"], 31)
        linha.dias_afastado = min(dias["AFASTADO"], 31)

        if nova:
            if c.situacao == "DESMOBILIZADO" or (ultimo and ultimo.tipo == "DESMOBILIZADO"):
                linha.status = "DESMOBILIZADO"
                linha.fim = (ultimo.data_inicio if ultimo and ultimo.tipo == "DESMOBILIZADO" else c.data_demissao)
            elif ultimo and ultimo.tipo == "TRANSFERIDO":
                linha.status = "TRANSFERIDO"
            else:
                linha.status = "MOBILIZADO_OBRA"
            resumo = [f"{m.TIPOS_MOVIMENTACAO[x.tipo]} {x.data_inicio:%d/%m}"
                      + (f" a {x.data_fim:%d/%m}" if x.data_fim else "") for x in lista]
            linha.observacao = "; ".join(resumo)
            db.add(linha)
            if usuario:
                linha.criado_por_id = usuario.id
            criadas += 1
        else:
            atualizadas += 1
        if usuario:
            linha.atualizado_por_id = usuario.id
    db.commit()
    return {"mes": mes.isoformat(), "criadas": criadas, "atualizadas": atualizadas}
