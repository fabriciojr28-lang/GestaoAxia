import { useState } from "react";
import { num } from "../util";

/** Gráficos e indicadores compartilhados pelos dashboards (uma série, uma cor, valores escritos). */

export const pctTexto = (v, total) => (total ? `${Math.round((v / total) * 100)}%` : "");

export function contar(lista, chave, { ordem, limite } = {}) {
  const c = new Map();
  lista.forEach((o) => {
    const k = typeof chave === "function" ? chave(o) : o[chave];
    if (k) c.set(k, (c.get(k) || 0) + 1);
  });
  let itens = [...c.entries()];
  if (ordem) itens = ordem.filter((k) => c.has(k)).map((k) => [k, c.get(k)]);
  else itens.sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "pt-BR"));
  if (limite && itens.length > limite) {
    const resto = itens.slice(limite - 1).reduce((s, [, v]) => s + v, 0);
    itens = [...itens.slice(0, limite - 1), ["Demais", resto]];
  }
  return itens;
}

export function Indicador({ rotulo, valor, detalhe, destaque }) {
  return (
    <div className={`indicador${destaque ? ` indicador-${destaque}` : ""}`}>
      <span className="indicador-rotulo">{rotulo}</span>
      <span className="indicador-valor">{valor}</span>
      {detalhe && <span className="indicador-detalhe">{detalhe}</span>}
    </div>
  );
}

/** Barras horizontais de uma só série (uma cor, sem legenda); clicar filtra o painel. */
export function Barras({ itens, total, aoClicar, ativo, unidade = "ocorrência(s)", vazio = "Sem ocorrências com estes filtros." }) {
  if (!itens.length) return <p className="suave">{vazio}</p>;
  const max = Math.max(...itens.map(([, v]) => v));
  return (
    <ul className="barras viz-barras">
      {itens.map(([rotulo, v]) => {
        const clicavel = aoClicar && rotulo !== "Demais";
        const Tag = clicavel ? "button" : "div";
        return (
          <li key={rotulo} className={ativo && ativo !== rotulo ? "viz-apagado" : ""}>
            <Tag className="viz-linha" type={clicavel ? "button" : undefined} onClick={clicavel ? () => aoClicar(rotulo) : undefined}
              title={`${rotulo}: ${num(v)} ${unidade} · ${pctTexto(v, total)} do total${clicavel ? " — clique para filtrar" : ""}`}>
              <span className="barra-rotulo">{rotulo}</span>
              <span className="viz-trilho"><span className="viz-barra" style={{ width: `${(v / max) * 100}%` }} /></span>
              <span className="barra-valor">{num(v)}</span>
            </Tag>
          </li>
        );
      })}
    </ul>
  );
}

/** Escolha entre o dashboard e a lista da aba; lembrada por aba neste navegador. */
export function useVisao(aba, padrao = "lista") {
  const chave = `gestaoaxia.visao.${aba}`;
  const [visao, setVisao] = useState(() => localStorage.getItem(chave) || padrao);
  const mudar = (v) => { localStorage.setItem(chave, v); setVisao(v); };
  return [visao, mudar];
}

export function SeletorVisao({ visao, aoMudar }) {
  return (
    <div className="abas seletor-visao" role="tablist" aria-label="Forma de visualização">
      {[["dashboard", "▦ Dashboard"], ["lista", "☰ Lista"]].map(([v, rotulo]) => (
        <button key={v} type="button" role="tab" aria-selected={visao === v} className={visao === v ? "ativa" : ""}
          onClick={() => aoMudar(v)}>{rotulo}</button>
      ))}
    </div>
  );
}

/** Cartão com título e gráfico de barras. */
export function CartaoBarras({ titulo, nota, itens, total, unidade, vazio, aoClicar, ativo }) {
  return (
    <div className="cartao">
      <h3>{titulo}{nota && <span className="suave"> · {nota}</span>}</h3>
      <Barras itens={itens} total={total} unidade={unidade} vazio={vazio || "Sem dados com estes filtros."} aoClicar={aoClicar} ativo={ativo} />
    </div>
  );
}
