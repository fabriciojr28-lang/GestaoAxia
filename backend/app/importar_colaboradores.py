"""Atualiza os cadastros de colaboradores pelas planilhas, sem apagar nada do sistema.

    EFETIVO SST BV*.xlsx                   -> dados pessoais e funcionais (e-mail, telefone, CPF, função, obra...)
    Faturamento Movimentacao Mensal*.xlsx  -> aba FECHAMENTO MENSAL: tipo de veículo e hospedagem de cada um;
                                              aba MOVIMENTAÇÃO: obra, folga, férias, transferências (histórico)

Regras:
- célula vazia nunca apaga dado do sistema; valor diferente na planilha substitui (e aparece no relatório);
- colaborador novo no EFETIVO é cadastrado; quem não está na planilha é mantido;
- coordenador e obra atual só são preenchidos quando estão vazios: a equipe é controlada pelas
  movimentações e transferências do sistema, então diferenças só aparecem no relatório para conferir;
- veículo e hospedagem também são corrigidos no fechamento dos meses ainda abertos.

Uso (dentro de backend/):
    python -m app.importar_colaboradores --pasta ..           # simula e mostra o que mudaria
    python -m app.importar_colaboradores --pasta .. --gravar  # aplica
"""
import argparse
import sys
from collections import Counter
from datetime import date
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .db import SessionLocal, criar_tabelas
from .importar_ativos import APELIDOS
from .importar import ORIGEM, TIPO_MOV, Resolvedor, _achar, _codigo, _data, _linhas, _tipo_engenharia, _txt
from .pendencias import atualizar_pendencias
from .servicos import editores_coordenadores, recalcular_origens
from .texto import chave_busca, limpar_nome

PLANILHA_EFETIVO = "EFETIVO SST BV"
PLANILHA_FATURAMENTO = "Faturamento Movimentacao Mensal"

ROTULOS = {
    "cpf": "CPF", "matricula": "matrícula", "funcao": "função", "tipo_engenharia": "engenharia",
    "data_admissao": "admissão", "data_demissao": "demissão", "uf_origem": "estado", "cidade_origem": "cidade",
    "telefone_corporativo": "tel. corporativo", "telefone_pessoal": "tel. pessoal",
    "email_corporativo": "e-mail corporativo", "email_pessoal": "e-mail pessoal",
    "situacao": "situação", "veiculo": "veículo", "hospedagem": "hospedagem",
}


def _fmt(v) -> str:
    if isinstance(v, date):
        return f"{v:%d/%m/%Y}"
    return str(v) if v not in (None, "") else "(vazio)"


def _aba(wb, coluna: str, nome: str | None = None):
    """A aba pelo nome ou, sem nome, a primeira cuja linha 1 tem a coluna pedida."""
    for ws in wb.worksheets:
        if nome and chave_busca(ws.title) == chave_busca(nome):
            return ws
        if not nome:
            cab = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
            if any(chave_busca(v) == coluna for v in cab if v):
                return ws
    raise ValueError(f"Aba '{nome}' não encontrada na planilha." if nome
                     else f"Nenhuma aba com a coluna '{coluna}' — confira se é a planilha certa.")


def _resolvedor(db: Session, avisos: list[str]) -> Resolvedor:
    r = Resolvedor(db, avisos)
    for c in db.scalars(select(m.Coordenador)):
        r.coord[c.chave] = c
        if c.apelido:
            r.coord.setdefault(chave_busca(c.apelido), c)
    for a in db.scalars(select(m.Ativo)):
        r.ativos[a.chave] = a
    for c in db.scalars(select(m.Colaborador)):
        r.colabs[c.chave] = c
    return r


def _achar_coord(r: Resolvedor, nome, avisos: list[str]) -> m.Coordenador | None:
    """Só procura: coordenador novo se cadastra na tela, nunca por grafia diferente na planilha."""
    chave = chave_busca(nome)
    if not chave:
        return None
    c = r._casar(chave, r.coord)
    if c is None:
        avisos.append(f"Coordenador '{limpar_nome(nome)}' não encontrado no sistema — não preenchido.")
    return c


def _achar_ativo(r: Resolvedor, nome, avisos: list[str]) -> m.Ativo | None:
    """Só procura (com as grafias conhecidas); nunca cria ativo — a fonte dos ativos é a Gestão de Ativos."""
    chave = chave_busca(nome)
    if not chave:
        return None
    chave = chave_busca(APELIDOS.get(chave, chave))
    if chave in r.ativos:
        return r.ativos[chave]
    sem_se = chave.removeprefix("SE ")
    candidatos = {id(a): a for k, a in r.ativos.items()
                  if k.removeprefix("SE ") == sem_se or k.endswith(" " + chave)}  # 'LT 230KV' ~ 'LT 03 - LT 230KV'
    if len(candidatos) == 1:
        return next(iter(candidatos.values()))
    avisos.append(f"Obra '{limpar_nome(nome)}' não encontrada nos ativos do sistema — não preenchida.")
    return None


def _achar_colab(r: Resolvedor, nome) -> m.Colaborador | None:
    chave = chave_busca(nome)
    return r._casar(chave, r.colabs) if chave else None


def sincronizar_efetivo(db: Session, arquivo) -> list[str]:
    """Aplica o EFETIVO nos cadastros (sem commit) e devolve o relatório."""
    criar_tabelas()
    avisos: list[str] = []
    wb = load_workbook(arquivo, data_only=True, read_only=True)
    linhas = list(_linhas(_aba(wb, "COLABORADORES"), 1, "COLABORADORES"))
    wb.close()

    r = _resolvedor(db, avisos)
    vistos: set[int] = set()
    novos, mudancas, conferir, mantidos = [], [], [], []
    pelo_coordenador = editores_coordenadores(db)
    programadas: list[tuple] = []  # férias das colunas FÉRIAS (INÍCIO/FIM)
    for x in linhas:
        nome = limpar_nome(x["COLABORADORES"])
        c = _achar_colab(r, nome)
        if c is not None and id(c) in vistos:
            avisos.append(f"Linha {x['_linha']}: '{nome}' repetido na planilha — mantida a primeira linha.")
            continue

        status = chave_busca(x.get("STATUS"))
        plan = {
            "cpf": _txt(x.get("CPF")), "matricula": _txt(x.get("MATRICULA")),
            "funcao": limpar_nome(x.get("FUNCAO")), "tipo_engenharia": _tipo_engenharia(x.get("TIPO DE ENGENHARIA")),
            "data_admissao": _data(x.get("DATA DE ADMISSAO")), "data_demissao": _data(x.get("DATA DE DEMISSAO")),
            "uf_origem": limpar_nome(x.get("ESTADO REGIAO NORDESTE")),
            "cidade_origem": limpar_nome(x.get("CIDADE DE ORIGEM RESIDENCIA")),
            "telefone_corporativo": _txt(x.get("TELEFONE CORPORATIVO")),
            "telefone_pessoal": _txt(x.get("TELEFONE PESSOAL")),
            "email_corporativo": _txt(x.get("E MAIL CORPORATIVO")).lower(),
            "email_pessoal": _txt(x.get("E MAIL PESSOAL")).lower(),
        }
        coord = _achar_coord(r, x.get("COORD TEC"), avisos)
        ativo = _achar_ativo(r, x.get("IDENTIFICACAO DO ATIVO"), avisos)
        ferias = (_data(x.get("FERIAS INICIO")), _data(x.get("FERIAS FIM")), x["_linha"], nome)

        if c is None:
            c = m.Colaborador(nome=nome, chave=chave_busca(nome), coordenador=coord, ativo_atual=ativo,
                              situacao="DESMOBILIZADO" if status == "DESMOBILIZADO" else "MOBILIZADO",
                              **{k: v for k, v in plan.items() if v not in (None, "")})
            db.add(c)
            r.colabs[c.chave] = c
            vistos.add(id(c))
            programadas.append((c, *ferias))
            novos.append(f"{nome} — {coord.nome if coord else 'sem coordenador'}, {ativo.nome if ativo else 'sem obra'}")
            continue
        vistos.add(id(c))
        programadas.append((c, *ferias))
        if c.atualizado_por_id in pelo_coordenador:
            mantidos.append(c.nome)  # o coordenador atualizou o cadastro no sistema: vale o que ele gravou
            continue

        alteracoes = []
        for campo, valor in plan.items():
            if valor not in (None, "") and getattr(c, campo) != valor:
                alteracoes.append(f"{ROTULOS[campo]}: {_fmt(getattr(c, campo))} → {_fmt(valor)}")
                setattr(c, campo, valor)
        if status == "DESMOBILIZADO" and c.situacao != "DESMOBILIZADO":
            alteracoes.append(f"situação: {m.SITUACOES_COLABORADOR.get(c.situacao, c.situacao)} → Desmobilizado")
            c.situacao = "DESMOBILIZADO"
        elif status == "MOBILIZADO" and c.situacao == "DESMOBILIZADO":
            alteracoes.append("situação: Desmobilizado → Mobilizado")
            c.situacao = "MOBILIZADO"
        if alteracoes:
            mudancas.append(f"{c.nome} — " + "; ".join(alteracoes))

        # equipe e obra: o sistema manda (movimentações/transferências); a planilha só completa o que falta
        if coord and c.coordenador_id is None:
            c.coordenador = coord
            mudancas.append(f"{c.nome} — coordenador preenchido: {coord.nome}")
        elif coord and c.coordenador_id != coord.id:
            conferir.append(f"{c.nome}: coordenador no sistema {c.coordenador.nome if c.coordenador else '-'}, "
                            f"na planilha {coord.nome}")
        if ativo and c.ativo_atual_id is None:
            c.ativo_atual = ativo
            mudancas.append(f"{c.nome} — obra preenchida: {ativo.nome}")
        elif ativo and c.ativo_atual_id != ativo.id:
            conferir.append(f"{c.nome}: obra no sistema {c.ativo_atual.nome if c.ativo_atual else '-'}, "
                            f"na planilha {ativo.nome}")
    db.flush()

    n_ferias = 0
    for c, inicio, fim, linha, nome in programadas:
        if not inicio and not fim:
            continue
        if not inicio or not fim or fim < inicio:
            avisos.append(f"Linha {linha}: férias de {nome} com datas inválidas "
                          f"({_fmt(inicio)} a {_fmt(fim)}) — não lançadas.")
            continue
        ja = db.scalar(select(m.Movimentacao.id).where(m.Movimentacao.colaborador_id == c.id,
                                                       m.Movimentacao.tipo == "FERIAS",
                                                       m.Movimentacao.data_inicio == inicio))
        if ja is None:
            db.add(m.Movimentacao(colaborador=c, tipo="FERIAS", data_inicio=inicio, data_fim=fim,
                                  coordenador_id=c.coordenador_id, observacoes="Férias do EFETIVO"))
            mudancas.append(f"{c.nome} — férias lançadas: {_fmt(inicio)} a {_fmt(fim)}")
            n_ferias += 1
    db.flush()

    fora = sorted(c.nome for c in {id(v): v for v in r.colabs.values()}.values()
                  if id(c) not in vistos and c.situacao != "DESMOBILIZADO")
    pend = atualizar_pendencias(db)
    resumo = [
        f"Linhas no EFETIVO: {len(linhas)}",
        f"Colaboradores novos: {len(novos)}",
        f"Colaboradores com dados atualizados: {len({t.split(' — ')[0] for t in mudancas})}",
        f"Férias lançadas como movimentação: {n_ferias}",
        f"Diferenças de equipe/obra para conferir: {len(conferir)}",
        f"Atualizados pelo coordenador no sistema (planilha ignorada): {len(mantidos)}",
        f"Mobilizados no sistema que não estão no EFETIVO (mantidos): {len(fora)}",
        f"Pendências: {pend['novas']} nova(s), {pend['reabertas']} reaberta(s), {pend['resolvidas']} resolvida(s)",
    ]
    return (resumo + ["", "Novos:"] + (novos or ["nenhum"])
            + ["", "Mudanças:"] + (mudancas or ["nenhuma"])
            + ["", "Equipe/obra diferente do sistema (não alterado — use movimentação ou transferência):"]
            + (conferir or ["nenhuma"])
            + ["", "Mobilizados no sistema que não estão no EFETIVO:"] + (fora or ["nenhum"])
            + ["", "Mantidos como o coordenador gravou no sistema:"] + (sorted(mantidos) or ["nenhum"])
            + ["", "Pontos para conferir:"] + (list(dict.fromkeys(avisos)) or ["nenhum"]))


def sincronizar_veiculos(db: Session, arquivo) -> list[str]:
    """Aplica veículo e hospedagem da aba FECHAMENTO MENSAL (sem commit) e devolve o relatório."""
    criar_tabelas()
    avisos: list[str] = []
    wb = load_workbook(arquivo, data_only=True, read_only=True)
    linhas = list(_linhas(_aba(wb, "PROFISSIONAL", "FECHAMENTO MENSAL"), 1, "PROFISSIONAL"))
    wb.close()

    r = _resolvedor(db, avisos)
    fechados = set(db.scalars(select(m.MesFechado.mes)))
    abertos = [f for f in db.scalars(select(m.FechamentoMensal)) if f.mes not in fechados]
    por_colab: dict[int, list[m.FechamentoMensal]] = {}
    for f in abertos:
        por_colab.setdefault(f.colaborador_id, []).append(f)

    mudancas, sem_cadastro, sem_valor, mantidos = [], [], 0, []
    pelo_coordenador = editores_coordenadores(db)
    for x in linhas:
        nome = limpar_nome(x["PROFISSIONAL"])
        c = _achar_colab(r, nome)
        if c is None:
            sem_cadastro.append(f"Linha {x['_linha']}: {nome}")
            continue
        if c.atualizado_por_id in pelo_coordenador:
            mantidos.append(c.nome)
            continue
        veiculo, hosp = _codigo(x.get("TIPO DE VEICULO"), m.VEICULOS), _codigo(x.get("HOSPEDAGEM"), m.HOSPEDAGENS)
        if not veiculo and not hosp:
            sem_valor += 1
            continue
        alteracoes = []
        for campo, valor, opcoes in (("veiculo", veiculo, m.VEICULOS), ("hospedagem", hosp, m.HOSPEDAGENS)):
            if valor and getattr(c, campo) != valor:
                alteracoes.append(f"{ROTULOS[campo]}: {opcoes.get(getattr(c, campo), '(vazio)')} → {opcoes[valor]}")
                setattr(c, campo, valor)
            for f in por_colab.get(c.id, []):
                if valor and getattr(f, campo) != valor:
                    setattr(f, campo, valor)
        if alteracoes:
            mudancas.append(f"{c.nome} — " + "; ".join(alteracoes))
    db.flush()

    sem_tipo = sorted(c.nome for c in {id(v): v for v in r.colabs.values()}.values()
                      if c.situacao != "DESMOBILIZADO" and (not c.veiculo or not c.hospedagem))
    resumo = [
        f"Linhas na aba FECHAMENTO MENSAL: {len(linhas)}",
        f"Colaboradores com veículo/hospedagem atualizados: {len(mudancas)}",
        f"Linhas sem veículo nem hospedagem na planilha (mantido o do sistema): {sem_valor}",
        f"Nomes sem cadastro no sistema (importe antes o EFETIVO): {len(sem_cadastro)}",
    ]
    return (resumo + ["", "Mudanças:"] + (mudancas or ["nenhuma"])
            + ["", "Sem cadastro:"] + (sem_cadastro or ["nenhum"])
            + ["", "Mantidos como o coordenador gravou no sistema:"] + (sorted(set(mantidos)) or ["nenhum"])
            + ["", "Mobilizados ainda sem veículo ou hospedagem no sistema:"] + (sem_tipo or ["nenhum"])
            + ["", "Pontos para conferir:"] + (avisos or ["nenhum"]))


def sincronizar_movimentacoes(db: Session, arquivo) -> list[str]:
    """Aplica a aba MOVIMENTAÇÃO(FATURAMENTO): obra, folga, férias, transferências... (sem commit).

    Cada linha é casada por colaborador + tipo + data de início: o que já existe não é duplicado;
    as importadas antes têm fim, obra e observação atualizados; as lançadas no sistema não são tocadas.
    Não muda a situação atual do colaborador (é histórico); nada é apagado.
    """
    criar_tabelas()
    avisos: list[str] = []
    wb = load_workbook(arquivo, data_only=True, read_only=True)
    aba = next((ws for ws in wb.worksheets if chave_busca(ws.title).startswith("MOVIMENTACAO")), None)
    if aba is None:
        raise ValueError("Aba 'MOVIMENTAÇÃO(FATURAMENTO)' não encontrada na planilha.")
    linhas = list(_linhas(aba, 1, "COLABORADOR"))
    wb.close()

    r = _resolvedor(db, avisos)
    existentes: dict[tuple, m.Movimentacao] = {}
    for mv in db.scalars(select(m.Movimentacao)):
        existentes.setdefault((mv.colaborador_id, mv.tipo, mv.data_inicio), mv)
    fechados = set(db.scalars(select(m.MesFechado.mes)))

    novas, atualizadas, iguais, sem_cadastro = Counter(), 0, 0, []
    for x in linhas:
        nome = limpar_nome(x["COLABORADOR"])
        c = _achar_colab(r, nome)
        if c is None:
            sem_cadastro.append(f"Linha {x['_linha']}: {nome}")
            continue
        tipo = TIPO_MOV.get(chave_busca(x.get("SITUACAO MOVIMENTACAO")))
        if not tipo:
            avisos.append(f"Linha {x['_linha']} ({c.nome}): situação "
                          f"'{_txt(x.get('SITUACAO MOVIMENTACAO'))}' desconhecida — ignorada.")
            continue
        inicio, fim = _data(x.get("DATA INICIO")), _data(x.get("DATA FIM"))
        obs = _txt(x.get("OBSERVACOES"))
        notas = []  # mesmo texto da carga inicial (app.importar), para reimportar sem mudar nada
        if not inicio:
            if not fim:
                avisos.append(f"Linha {x['_linha']} ({c.nome}): sem datas — ignorada.")
                continue
            inicio = fim
            notas.append("data início ausente na planilha (usada a data fim)")
        if fim and fim < inicio:
            avisos.append(f"Linha {x['_linha']} ({c.nome}): fim {_fmt(fim)} antes do início {_fmt(inicio)} — fim removido.")
            notas.append(f"data fim original {fim:%d/%m/%Y} anterior ao início")
            fim = None
        if notas:
            obs = f"{obs} {ORIGEM} {'; '.join(notas)} — conferir.".strip()
        ativo = _achar_ativo(r, x.get("ATIVO OBRA"), avisos)
        coord = _achar_coord(r, x.get("COORDENADOR RESPONSAVEL"), avisos)

        mv = existentes.get((c.id, tipo, inicio))
        if mv is None:
            mv = m.Movimentacao(colaborador=c, tipo=tipo, ativo=ativo, coordenador=coord,
                                data_inicio=inicio, data_fim=fim, observacoes=obs)
            db.add(mv)
            existentes[(c.id, tipo, inicio)] = mv
            novas[m.TIPOS_MOVIMENTACAO[tipo]] += 1
            if inicio.replace(day=1) in fechados:
                avisos.append(f"Linha {x['_linha']} ({c.nome}): {m.TIPOS_MOVIMENTACAO[tipo]} de {_fmt(inicio)} "
                              "entrou em mês já fechado — o fechamento daquele mês não foi recalculado.")
            continue
        if mv.criado_por_id is not None:  # lançada no sistema: o sistema manda
            iguais += 1
            continue
        mudou = False
        for campo, valor in (("data_fim", fim), ("ativo", ativo), ("coordenador", coord), ("observacoes", obs)):
            if valor not in (None, "") and getattr(mv, campo) != valor:
                setattr(mv, campo, valor)
                mudou = True
        atualizadas += mudou
        iguais += not mudou
    db.flush()
    n_origens = recalcular_origens(db)  # de onde saiu cada um, pela sequência de datas da aba

    resumo = [
        f"Linhas na aba MOVIMENTAÇÃO: {len(linhas)}",
        f"Movimentações novas: {sum(novas.values())}"
        + (f" ({', '.join(f'{k} {q}' for k, q in novas.most_common())})" if novas else ""),
        f"Movimentações atualizadas: {atualizadas}",
        f"Já existentes sem mudança: {iguais}",
        f"Ativo de origem (de onde saiu) preenchido/ajustado: {n_origens}",
        f"Nomes sem cadastro no sistema (importe antes o EFETIVO): {len(sem_cadastro)}",
    ]
    return (resumo + ["", "Sem cadastro:"] + (sem_cadastro or ["nenhum"])
            + ["", "Pontos para conferir:"] + (list(dict.fromkeys(avisos)) or ["nenhum"]))


def sincronizar_faturamento(db: Session, arquivo) -> list[str]:
    """Planilha de faturamento inteira: veículo/hospedagem (FECHAMENTO MENSAL) e movimentações."""
    dados = arquivo.read_bytes() if isinstance(arquivo, Path) else arquivo.read()
    return (["VEÍCULO E HOSPEDAGEM (aba FECHAMENTO MENSAL)"] + sincronizar_veiculos(db, BytesIO(dados))
            + ["", "MOVIMENTAÇÕES (aba MOVIMENTAÇÃO)"] + sincronizar_movimentacoes(db, BytesIO(dados)))


def main():
    parser = argparse.ArgumentParser(description="Atualiza colaboradores pelo EFETIVO e veículo/hospedagem pelo Faturamento")
    parser.add_argument("--pasta", default="..", help="pasta onde estão as planilhas")
    parser.add_argument("--gravar", action="store_true", help="grava no banco (sem isto, só simula)")
    args = parser.parse_args()
    pasta = Path(args.pasta)
    sys.stdout.reconfigure(encoding="utf-8")
    with SessionLocal() as db:
        for prefixo, funcao in ((PLANILHA_EFETIVO, sincronizar_efetivo), (PLANILHA_FATURAMENTO, sincronizar_faturamento)):
            arquivo = _achar(pasta, prefixo)
            print(f"===== {arquivo.name}")
            print("\n".join(funcao(db, arquivo)))
            print()
        if args.gravar:
            db.commit()
        else:
            db.rollback()
    print("GRAVADO no banco." if args.gravar else "SIMULAÇÃO — nada foi gravado. Rode com --gravar para aplicar.")


if __name__ == "__main__":
    main()
