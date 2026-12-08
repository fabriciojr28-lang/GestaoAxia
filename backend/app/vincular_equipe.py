"""Liga cada técnico ao ativo e ao coordenador pela Matriz de ativos (planilha Gestão de Ativos).

A coluna TÉCNICO SST da Matriz, já gravada em Ativo.tecnico_sst, diz quem está alocado em cada obra
(vários nomes separados por "/"). Para cada colaborador não desmobilizado encontrado ali:
  - ativo atual vazio  -> recebe o ativo da Matriz;
  - coordenador vazio  -> recebe o coordenador desse ativo.
O que já está preenchido e diverge da Matriz não é trocado: vai para a lista "conferir".
Ativos fora de uso ou com TST desmobilizado na Matriz não contam.

Uso pela linha de comando:  python -m app.vincular_equipe [--gravar]
"""
import argparse
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .texto import chave_busca


def _parecido(curto: str, completo: str) -> bool:
    """'JOAO PAULO QUINTELA' ~ 'JOAO PAULO RODRIGUES QUINTELA' (mesmo primeiro nome, tokens em ordem)."""
    a, b = curto.split(), completo.split()
    if not a or not b or a[0] != b[0] or len(a) >= len(b):
        return False
    it = iter(b)
    return all(tok in it for tok in a)


def _achar(chave: str, colabs: dict[str, m.Colaborador]) -> m.Colaborador | None:
    if chave in colabs:
        return colabs[chave]
    achados = {c.id: c for k, c in colabs.items() if _parecido(chave, k) or _parecido(k, chave)}
    return next(iter(achados.values())) if len(achados) == 1 else None


def nomes_da_celula(valor: str) -> list[str]:
    return [n for n in (chave_busca(p) for p in re.split(r"[/;,\n]|\s+E\s+", valor or "")) if len(n.split()) >= 2]


def vincular_pela_matriz(db: Session) -> list[str]:
    """Aplica a Matriz nos colaboradores (sem commit) e devolve o relatório."""
    colabs = {c.chave or chave_busca(c.nome): c for c in db.scalars(select(m.Colaborador))}
    ativos = db.scalars(select(m.Ativo).where(m.Ativo.em_uso.is_(True), m.Ativo.tecnico_sst != "")
                        .order_by(m.Ativo.nome)).all()

    alocacoes: dict[int, list[m.Ativo]] = {}
    nao_achados: list[str] = []
    for a in ativos:
        if a.situacao_tst == "DESMOBILIZADO":
            continue
        for nome in nomes_da_celula(a.tecnico_sst):
            c = _achar(nome, colabs)
            if c is None:
                nao_achados.append(f"{nome} ({a.nome})")
            elif a not in alocacoes.setdefault(c.id, []):
                alocacoes[c.id].append(a)

    por_id = {c.id: c for c in colabs.values()}
    ativos_preenchidos, coords_preenchidos, conferir, ambiguos = [], [], [], []
    for cid, lista in sorted(alocacoes.items(), key=lambda x: por_id[x[0]].nome):
        c = por_id[cid]
        if c.situacao == "DESMOBILIZADO":
            conferir.append(f"{c.nome}: desmobilizado — retire o nome da Matriz em {', '.join(a.nome for a in lista)}")
            continue
        if len(lista) == 1:
            alvo = lista[0]
        elif c.ativo_atual_id in {a.id for a in lista}:
            alvo = next(a for a in lista if a.id == c.ativo_atual_id)
        else:
            alvo = None
            ambiguos.append(f"{c.nome}: {', '.join(a.nome for a in lista)}")
        if alvo is not None:
            if not c.ativo_atual_id:
                c.ativo_atual_id = alvo.id
                ativos_preenchidos.append(f"{c.nome} -> {alvo.nome}")
            elif c.ativo_atual_id != alvo.id:
                atual = db.get(m.Ativo, c.ativo_atual_id)
                conferir.append(f"{c.nome}: cadastro em {atual.nome if atual else '?'}, Matriz em {alvo.nome}")
        coords = {a.coordenador_id for a in ([alvo] if alvo else lista) if a.coordenador_id}
        if len(coords) == 1:
            coord_id = coords.pop()
            if not c.coordenador_id:
                c.coordenador_id = coord_id
                coords_preenchidos.append(f"{c.nome} -> {db.get(m.Coordenador, coord_id).nome}")
            elif c.coordenador_id != coord_id and alvo is not None and c.ativo_atual_id == alvo.id:
                conferir.append(f"{c.nome}: coordenador no cadastro {c.coordenador.nome if c.coordenador else '?'}, "
                                f"dono de {alvo.nome} na Matriz {alvo.coordenador.nome}")
    db.flush()

    sem_vinculo = [c.nome for c in por_id.values() if c.situacao != "DESMOBILIZADO"
                   and (not c.ativo_atual_id or not c.coordenador_id)]
    rel = [
        f"Técnicos encontrados na Matriz (coluna TÉCNICO SST): {len(alocacoes)}",
        f"Ativo atual preenchido: {len(ativos_preenchidos)}",
        *[f"  {x}" for x in ativos_preenchidos],
        f"Coordenador preenchido: {len(coords_preenchidos)}",
        *[f"  {x}" for x in coords_preenchidos],
    ]
    if ambiguos:
        rel += [f"Em mais de um ativo na Matriz (ativo não definido): {len(ambiguos)}", *[f"  {x}" for x in ambiguos]]
    if conferir:
        rel += [f"Divergências mantidas como estão (conferir): {len(conferir)}", *[f"  {x}" for x in conferir]]
    if nao_achados:
        rel += [f"Nomes da Matriz sem colaborador cadastrado: {len(nao_achados)}", *[f"  {x}" for x in nao_achados]]
    if sem_vinculo:
        rel += [f"Colaboradores ativos ainda sem ativo ou coordenador: {len(sem_vinculo)}",
                *[f"  {x}" for x in sorted(sem_vinculo)]]
    return rel


def main():
    from .db import SessionLocal
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--gravar", action="store_true", help="grava no banco (sem isso, só mostra o relatório)")
    args = p.parse_args()
    with SessionLocal() as db:
        print("\n".join(vincular_pela_matriz(db)))
        if args.gravar:
            db.commit()
            print("Gravado.")
        else:
            db.rollback()
            print("Simulação: nada foi gravado (use --gravar).")


if __name__ == "__main__":
    main()
