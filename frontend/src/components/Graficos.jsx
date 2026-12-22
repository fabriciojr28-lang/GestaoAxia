import { useState } from "react";
import { dataBR, num } from "../util";
import { useApp } from "../contexto";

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

const VISOES_PADRAO = [["dashboard", "▦ Dashboard"], ["lista", "☰ Lista"]];

export function SeletorVisao({ visao, aoMudar, opcoes = VISOES_PADRAO }) {
  return (
    <div className="abas seletor-visao" role="tablist" aria-label="Forma de visualização">
      {opcoes.map(([v, rotulo]) => (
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

export function Celula({ valor, max, alerta }) {
  return (
    <span className="celula-barra" title={num(valor)}>
      <span className="celula-trilho">
        {valor > 0 && <span className={`celula-marca${alerta ? " celula-alerta" : ""}`} style={{ width: `${(valor / (max || 1)) * 100}%` }} />}
      </span>
      <span className="celula-valor">{num(valor)}</span>
    </span>
  );
}

export function EfetivoPorAtivo({ linhas }) {
  const [todos, setTodos] = useState(false);
  if (!linhas.length) return <p className="suave">Nenhuma obra com efetivo informado.</p>;
  const max = Math.max(...linhas.map((l) => l.efetivo));
  const visiveis = todos ? linhas : linhas.slice(0, 10);
  return (
    <>
      <table className="tabela tabela-compacta tabela-efetivo">
        <thead><tr><th>Ativo</th><th>Coordenador</th><th>Efetivo da obra</th><th>Técnicos SST</th><th>Energização</th><th>Finalização da obra</th></tr></thead>
        <tbody>
          {visiveis.map((l) => (
            <tr key={l.id}>
              <td className="forte">{l.nome}</td>
              <td className="suave">{l.coordenador || "sem coordenador"}</td>
              <td><Celula valor={l.efetivo} max={max} /></td>
              <td>{num(l.tecnicos)}</td>
              <td className="nowrap">{l.energizacao_prevista ? dataBR(l.energizacao_prevista) : <span className="suave">—</span>}</td>
              <td className="nowrap">{l.finalizacao_obra ? dataBR(l.finalizacao_obra) : <span className="suave">—</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {linhas.length > 10 && (
        <button type="button" className="botao botao-pequeno botao-ver-mais" onClick={() => setTodos((v) => !v)}>
          {todos ? "Mostrar só as 10 maiores" : `Ver todas as ${linhas.length} obras`}
        </button>
      )}
    </>
  );
}


/** Comparativo por tipo de engenharia: uma linha por tipo; clicar aplica o filtro geral. */
export function PorEngenharia({ titulo = "Por tipo de engenharia", lista, colunas }) {
  const { opcoes, engDe, engenharia, setEngenharia } = useApp();
  const tipos = [...Object.entries(opcoes.tipos_engenharia), ["", "Não informado"]];
  const linhas = tipos.map(([k, rotulo]) => [k, rotulo, lista.filter((x) => engDe(x) === k)])
    .filter(([k, , l]) => k || l.length);
  const totais = lista;
  return (
    <div className="cartao cartao-largo">
      <h3>{titulo} <span className="suave">· clique para filtrar todo o sistema</span></h3>
      <table className="tabela tabela-compacta tabela-painel">
        <thead><tr><th>Tipo de engenharia</th>{colunas.map((c) => <th key={c.rotulo}>{c.rotulo}</th>)}</tr></thead>
        <tbody>
          {linhas.map(([k, rotulo, l]) => (
            <tr key={k || "nenhum"} className={`linha-clicavel${engenharia === k && k ? " linha-selecionada" : ""}`}
              onClick={() => k && setEngenharia(engenharia === k ? "" : k)}>
              <td className="forte">{rotulo}</td>
              {colunas.map((c) => <td key={c.rotulo}>{c.valor(l)}</td>)}
            </tr>
          ))}
          {!engenharia && linhas.length > 1 && (
            <tr className="linha-total">
              <td className="forte">Total</td>
              {colunas.map((c) => <td key={c.rotulo} className="forte">{c.valor(totais)}</td>)}
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
