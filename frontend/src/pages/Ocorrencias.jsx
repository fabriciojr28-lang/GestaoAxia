import { Fragment, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { dataBR, hojeISO, num } from "../util";

// Gravidade da classificação, da mais grave para a menos grave (ordem fixa da pirâmide).
const GRUPOS = ["Fatalidade", "Com afastamento", "Sem afastamento", "Desvio crítico", "Quase acidente", "Outros"];
const COR_GRUPO = {
  Fatalidade: "vermelha", "Com afastamento": "vermelha", "Sem afastamento": "laranja",
  "Desvio crítico": "roxa", "Quase acidente": "azul", Outros: "neutra",
};
const GRAUS = ["Crítico", "Alto", "Médio", "Baixo"];
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

export function grupoDe(classificacao) {
  const c = (classificacao || "").toLowerCase();
  if (c.includes("fatal")) return "Fatalidade";
  if (c.includes("com afastamento")) return "Com afastamento";
  if (c.includes("sem afastamento")) return "Sem afastamento";
  if (c.includes("desvio")) return "Desvio crítico";
  if (c.includes("quase")) return "Quase acidente";
  return "Outros";
}

const comAfastamento = (o) => ["Fatalidade", "Com afastamento"].includes(grupoDe(o.classificacao));
const isoMes = (d) => d.slice(0, 7);
const pctTexto = (v, total) => (total ? `${Math.round((v / total) * 100)}%` : "");

function contar(lista, chave, { ordem, limite } = {}) {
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

function Indicador({ rotulo, valor, detalhe, destaque }) {
  return (
    <div className={`indicador${destaque ? ` indicador-${destaque}` : ""}`}>
      <span className="indicador-rotulo">{rotulo}</span>
      <span className="indicador-valor">{valor}</span>
      {detalhe && <span className="indicador-detalhe">{detalhe}</span>}
    </div>
  );
}

/** Barras horizontais de uma só série (uma cor, sem legenda); clicar filtra o painel. */
function Barras({ itens, total, aoClicar, ativo }) {
  if (!itens.length) return <p className="suave">Sem ocorrências com estes filtros.</p>;
  const max = Math.max(...itens.map(([, v]) => v));
  return (
    <ul className="barras viz-barras">
      {itens.map(([rotulo, v]) => {
        const clicavel = aoClicar && rotulo !== "Demais";
        const Tag = clicavel ? "button" : "div";
        return (
          <li key={rotulo} className={ativo && ativo !== rotulo ? "viz-apagado" : ""}>
            <Tag className="viz-linha" type={clicavel ? "button" : undefined} onClick={clicavel ? () => aoClicar(rotulo) : undefined}
              title={`${rotulo}: ${num(v)} ocorrência(s) · ${pctTexto(v, total)} do total${clicavel ? " — clique para filtrar" : ""}`}>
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

function tetoBonito(v) {
  if (v <= 4) return 4;
  const passo = 10 ** Math.floor(Math.log10(v));
  return Math.ceil(v / (passo / 2)) * (passo / 2);
}

/** Colunas por mês (série única) com tooltip mostrando a composição por gravidade. */
function ColunasMensais({ lista, de, ate }) {
  const [foco, setFoco] = useState(null);
  const meses = useMemo(() => {
    if (!lista.length) return [];
    const ini = de || lista.reduce((m, o) => (o.data < m ? o.data : m), lista[0].data);
    const fim = ate || hojeISO();
    const saida = [];
    let [a, mm] = ini.slice(0, 7).split("-").map(Number);
    const [af, mf] = fim.slice(0, 7).split("-").map(Number);
    while (a < af || (a === af && mm <= mf)) {
      saida.push({ chave: `${a}-${String(mm).padStart(2, "0")}`, rotulo: `${MESES[mm - 1]}/${String(a).slice(2)}`, itens: [] });
      mm += 1;
      if (mm > 12) { mm = 1; a += 1; }
    }
    const porChave = Object.fromEntries(saida.map((s) => [s.chave, s]));
    lista.forEach((o) => porChave[isoMes(o.data)]?.itens.push(o));
    return saida;
  }, [lista, de, ate]);

  if (!meses.length) return <p className="suave">Sem ocorrências com estes filtros.</p>;
  const teto = tetoBonito(Math.max(1, ...meses.map((s) => s.itens.length)));
  const passoRotulo = Math.ceil(meses.length / 12);
  const atual = foco !== null ? meses[foco] : null;

  return (
    <div className="viz-colunas-caixa">
      <div className="viz-colunas" style={{ "--n": meses.length }} onMouseLeave={() => setFoco(null)}>
        <div className="viz-grade" aria-hidden="true">
          {[teto, teto / 2, 0].map((t) => <span key={t} className="viz-tick"><em>{num(t)}</em></span>)}
        </div>
        {meses.map((s, i) => (
          <button key={s.chave} type="button" className={`viz-coluna${foco === i ? " viz-foco" : ""}`}
            onMouseEnter={() => setFoco(i)} onFocus={() => setFoco(i)} onBlur={() => setFoco(null)}
            aria-label={`${s.rotulo}: ${s.itens.length} ocorrência(s)`}>
            <span className="viz-coluna-barra" style={{ height: `${(s.itens.length / teto) * 100}%` }} />
            <span className={`viz-coluna-rotulo${i === 0 ? " viz-rotulo-inicio" : i === meses.length - 1 ? " viz-rotulo-fim" : ""}`}>
              {i % passoRotulo === 0 || i === meses.length - 1 ? s.rotulo : ""}
            </span>
          </button>
        ))}
        {atual && (
          // ao lado da coluna em foco, nunca por cima dela
          <div className={`viz-tooltip${foco >= meses.length / 2 ? " viz-tooltip-esq" : ""}`}
            style={{ left: `${(foco >= meses.length / 2 ? foco : foco + 1) / meses.length * 100}%` }}>
            <strong>{atual.rotulo}</strong> · {num(atual.itens.length)} ocorrência(s)
            {contar(atual.itens, (o) => grupoDe(o.classificacao), { ordem: GRUPOS }).map(([g, v]) => (
              <div key={g} className="viz-tooltip-linha"><span>{g}</span><span>{v}</span></div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Importar({ aoConcluir }) {
  const entrada = useRef(null);
  const [enviando, setEnviando] = useState(false);
  const [relatorio, setRelatorio] = useState(null);
  async function enviar(e) {
    const arquivo = e.target.files?.[0];
    e.target.value = "";
    if (!arquivo) return;
    setEnviando(true);
    try {
      const corpo = new FormData();
      corpo.append("arquivo", arquivo);
      const r = await api("/ocorrencias/importar", { method: "POST", body: corpo });
      setRelatorio(r.relatorio);
      aoConcluir();
    } catch (err) {
      avisar(err.message, "erro");
    } finally {
      setEnviando(false);
    }
  }
  return (
    <>
      <input ref={entrada} type="file" accept=".xlsx" hidden onChange={enviar} />
      <button className="botao botao-primario" disabled={enviando} onClick={() => entrada.current?.click()}>
        {enviando ? "Importando…" : "Importar planilha"}
      </button>
      <Modal titulo="Planilha importada" aberto={Boolean(relatorio)} aoFechar={() => setRelatorio(null)} largura={560}>
        <pre className="relatorio">{relatorio?.join("\n")}</pre>
      </Modal>
    </>
  );
}

const PERIODOS = { "12m": "Últimos 12 meses", ano: "Este ano", "24m": "Últimos 24 meses", tudo: "Todo o histórico", livre: "Escolher datas" };

function inicioDoPeriodo(periodo) {
  const hoje = new Date();
  if (periodo === "ano") return `${hoje.getFullYear()}-01-01`;
  if (periodo === "12m" || periodo === "24m") {
    const d = new Date(hoje.getFullYear(), hoje.getMonth() - (periodo === "12m" ? 11 : 23), 1);
    return d.toLocaleDateString("sv-SE");
  }
  return "";
}

const FILTROS_VAZIOS = { classificacao: "", uf: "", fornecedor: "", instalacao: "", tipo_empregado: "", segmento: "", compromisso_vida: "" };

export default function Ocorrencias() {
  const { pode } = useApp();
  const lista = useDados("/ocorrencias");
  const base = useDados("/ocorrencias/base");
  const [periodo, setPeriodo] = useState("12m");
  const [livre, setLivre] = useState({ de: "", ate: "" });
  const [f, setF] = useState(FILTROS_VAZIOS);
  const [busca, setBusca] = useState("");
  const [aberta, setAberta] = useState(null);
  const [limite, setLimite] = useState(30);
  const muda = (campo) => (v) => setF((x) => ({ ...x, [campo]: x[campo] === v ? "" : v }));
  const troca = (campo) => (v) => setF((x) => ({ ...x, [campo]: v }));

  const todas = lista.dados || [];
  const de = periodo === "livre" ? livre.de : inicioDoPeriodo(periodo);
  const ate = periodo === "livre" ? livre.ate : "";
  const opcoesDe = (campo) => [...new Set(todas.map((o) => o[campo]).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt-BR"));

  const filtradas = useMemo(() => todas.filter((o) =>
    (!de || o.data >= de) && (!ate || o.data <= ate)
    && Object.entries(f).every(([k, v]) => !v || (k === "classificacao" ? grupoDe(o.classificacao) === v : o[k] === v))),
  [todas, de, ate, f]);

  const termo = busca.trim().toLowerCase();
  const naTabela = filtradas.filter((o) => !termo
    || `${o.descricao} ${o.instalacao} ${o.fornecedor} ${o.agente_causador} ${o.classificacao}`.toLowerCase().includes(termo));

  const total = filtradas.length;
  const porGrupo = Object.fromEntries(contar(filtradas, (o) => grupoDe(o.classificacao)));
  const ultimoAfast = filtradas.filter(comAfastamento).reduce((m, o) => (!m || o.data > m ? o.data : m), "");
  const diasSem = ultimoAfast ? Math.floor((new Date(hojeISO()) - new Date(ultimoAfast)) / 86400000) : null;
  // a fatalidade debita 6.000 dias (NBR 14280): somada à parte para não distorcer o total
  const diasPerdidos = filtradas.filter((o) => grupoDe(o.classificacao) !== "Fatalidade").reduce((s, o) => s + (o.dias_perdidos || 0), 0);
  const filtrosAtivos = Object.values(f).some(Boolean);

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Ocorrências</h1>
          <p className="subtitulo">
            {pode.coordenador
              ? "Quase acidentes, acidentes e desvios críticos nas obras da sua equipe."
              : "Quase acidentes, acidentes e desvios críticos da Engenharia · AXIA Nordeste."}
            {base.dados?.arquivo && <> Base: <strong>{base.dados.arquivo}</strong>, importada em {new Date(base.dados.importado_em).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}.</>}
          </p>
        </div>
        {pode.editar && <Importar aoConcluir={() => { lista.recarregar(); base.recarregar(); }} />}
      </header>

      <div className="filtros">
        <Campo rotulo="Período"><Selecao valor={periodo} aoMudar={setPeriodo} opcoes={PERIODOS} vazio={null} /></Campo>
        {periodo === "livre" && (
          <>
            <Campo rotulo="De"><input type="date" value={livre.de} onChange={(e) => setLivre({ ...livre, de: e.target.value })} /></Campo>
            <Campo rotulo="Até"><input type="date" value={livre.ate} min={livre.de} onChange={(e) => setLivre({ ...livre, ate: e.target.value })} /></Campo>
          </>
        )}
        <Campo rotulo="Classificação"><Selecao valor={f.classificacao} aoMudar={troca("classificacao")} opcoes={GRUPOS.slice(0, 5)} vazio="Todas" /></Campo>
        <Campo rotulo="Instalação"><Selecao valor={f.instalacao} aoMudar={troca("instalacao")} opcoes={opcoesDe("instalacao")} vazio="Todas" /></Campo>
        <Campo rotulo="Fornecedor"><Selecao valor={f.fornecedor} aoMudar={troca("fornecedor")} opcoes={opcoesDe("fornecedor")} vazio="Todos" /></Campo>
        <Campo rotulo="UF"><Selecao valor={f.uf} aoMudar={troca("uf")} opcoes={opcoesDe("uf")} vazio="Todas" /></Campo>
        <Campo rotulo="Empregado"><Selecao valor={f.tipo_empregado} aoMudar={troca("tipo_empregado")} opcoes={opcoesDe("tipo_empregado")} vazio="Todos" /></Campo>
        <Campo rotulo="Segmento"><Selecao valor={f.segmento} aoMudar={troca("segmento")} opcoes={opcoesDe("segmento")} vazio="Todos" /></Campo>
        {filtrosAtivos && <button className="botao botao-pequeno" onClick={() => setF(FILTROS_VAZIOS)}>Limpar filtros</button>}
      </div>

      <Erro>{lista.erro}</Erro>
      {lista.carregando && !lista.dados ? <Carregando /> : !todas.length ? (
        <Vazio>
          {pode.coordenador
            ? "Nenhuma ocorrência registrada nas obras da sua equipe."
            : <>Nenhuma ocorrência importada ainda.{pode.editar && " Use “Importar planilha” com o export 13.Ocorrências."}</>}
        </Vazio>
      ) : (
        <>
          <div className="indicadores indicadores-6">
            <Indicador rotulo="Ocorrências" valor={num(total)} detalhe={`${num(porGrupo["Quase acidente"] || 0)} quase acidentes`} />
            <Indicador rotulo="Acidentes com afastamento" valor={num((porGrupo["Com afastamento"] || 0) + (porGrupo.Fatalidade || 0))}
              detalhe={porGrupo.Fatalidade ? `inclui ${porGrupo.Fatalidade} fatalidade(s)` : "típico e trajeto"} destaque="vermelha" />
            <Indicador rotulo="Acidentes sem afastamento" valor={num(porGrupo["Sem afastamento"] || 0)} destaque="laranja" />
            <Indicador rotulo="Desvios críticos" valor={num(porGrupo["Desvio crítico"] || 0)} destaque="amarela" />
            <Indicador rotulo="Dias sem acidente com afastamento" valor={diasSem === null ? "—" : num(diasSem)}
              detalhe={ultimoAfast ? `último em ${dataBR(ultimoAfast)}` : "nenhum no período"} destaque="verde" />
            <Indicador rotulo="Dias perdidos" valor={num(diasPerdidos)}
              detalhe={porGrupo.Fatalidade ? "sem os 6.000 dias debitados por fatalidade" : "acidentes com afastamento"} />
          </div>

          <div className="cartao viz-cartao">
            <h3>Ocorrências por mês</h3>
            <ColunasMensais lista={filtradas} de={de} ate={ate} />
          </div>

          <div className="grade-2">
            <div className="cartao">
              <h3>Por classificação <span className="suave">· da mais grave para a menos grave</span></h3>
              <Barras itens={contar(filtradas, (o) => grupoDe(o.classificacao), { ordem: GRUPOS })} total={total}
                aoClicar={muda("classificacao")} ativo={f.classificacao} />
            </div>
            <div className="cartao">
              <h3>Grau de risco</h3>
              <Barras itens={contar(filtradas, "grau_risco", { ordem: GRAUS })} total={total} />
            </div>
            <div className="cartao">
              <h3>Instalações com mais ocorrências</h3>
              <Barras itens={contar(filtradas, "instalacao", { limite: 10 })} total={total} aoClicar={muda("instalacao")} ativo={f.instalacao} />
            </div>
            <div className="cartao">
              <h3>Fornecedores com mais ocorrências</h3>
              <Barras itens={contar(filtradas, "fornecedor", { limite: 10 })} total={total} aoClicar={muda("fornecedor")} ativo={f.fornecedor} />
            </div>
            <div className="cartao">
              <h3>Compromisso pela Vida</h3>
              <Barras itens={contar(filtradas, "compromisso_vida", { limite: 10 })} total={total} aoClicar={muda("compromisso_vida")} ativo={f.compromisso_vida} />
            </div>
            <div className="cartao">
              <h3>Agente causador</h3>
              <Barras itens={contar(filtradas, "agente_causador", { limite: 10 })} total={total} />
            </div>
          </div>

          <h2 className="secao-titulo">Lista de ocorrências</h2>
          <div className="filtros">
            <Campo rotulo="Buscar na lista"><input type="search" value={busca} placeholder="Descrição, instalação, fornecedor…" onChange={(e) => setBusca(e.target.value)} /></Campo>
          </div>
          {naTabela.length === 0 ? <Vazio>Nenhuma ocorrência com estes filtros.</Vazio> : (
            <div className="tabela-caixa">
              <p className="chip-total">{naTabela.length} ocorrência(s) · clique numa linha para ver a descrição</p>
              <table className="tabela">
                <thead><tr><th>Data</th><th>Classificação</th><th>Instalação</th><th>Fornecedor</th><th>Compromisso pela Vida</th><th>Grau de risco</th><th>Potencial</th></tr></thead>
                <tbody>
                  {naTabela.slice(0, limite).map((o) => (
                    <Fragment key={o.id}>
                      <tr className="linha-clicavel" onClick={() => setAberta(aberta === o.id ? null : o.id)}>
                        <td className="nowrap">{dataBR(o.data)}</td>
                        <td><Etiqueta tipo={COR_GRUPO[grupoDe(o.classificacao)]}>{o.classificacao || "—"}</Etiqueta></td>
                        <td className="forte">{o.instalacao}{o.coordenador && <div className="suave pequeno">{o.coordenador}</div>}</td>
                        <td>{o.fornecedor || "—"}</td>
                        <td>{o.compromisso_vida}</td>
                        <td>{o.grau_risco}</td>
                        <td>{o.potencial ?? ""}</td>
                      </tr>
                      {aberta === o.id && (
                        <tr className="linha-detalhe">
                          <td colSpan={7}>
                            <p>{o.descricao || "Sem descrição."}</p>
                            <p className="suave pequeno">
                              {[o.agente_causador && `Agente causador: ${o.agente_causador}`,
                                o.tipo_empregado && `Empregado: ${o.tipo_empregado}`,
                                o.envolvido && `Envolvido: ${o.envolvido}`,
                                o.profissional_axia && `Identificado por: ${o.profissional_axia}`,
                                o.contrato && `Contrato: ${o.contrato}`,
                                o.dias_perdidos ? `Dias perdidos: ${num(o.dias_perdidos)}` : "",
                                o.instalacao_original && o.instalacao_original.toUpperCase() !== o.instalacao && `Na planilha: ${o.instalacao_original}`,
                                o.segmento, o.gerencia && `Gerência: ${o.gerencia}`].filter(Boolean).join(" · ")}
                            </p>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
              {naTabela.length > limite && (
                <div className="acoes"><button className="botao" onClick={() => setLimite(limite + 50)}>Mostrar mais ({naTabela.length - limite} restantes)</button></div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
