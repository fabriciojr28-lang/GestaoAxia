import { Fragment, useMemo, useState } from "react";
import { PainelImportacao } from "../components/Importar";
import { CartaoBarras, Indicador, SeletorVisao, contar, useVisao } from "../components/Graficos";
import { Campo, Carregando, Erro, Etiqueta, Selecao, Vazio, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { dataBR, num } from "../util";

const SITUACOES = {
  CONCLUIDO_PRAZO: "Concluído no prazo",
  CONCLUIDO_FORA: "Concluído fora do prazo",
  EM_ANDAMENTO: "Em andamento",
  EM_ATRASO: "Em atraso",
};
const COR = { CONCLUIDO_PRAZO: "verde", CONCLUIDO_FORA: "laranja", EM_ANDAMENTO: "azul", EM_ATRASO: "vermelha" };
const ICONE = { CONCLUIDO_PRAZO: "✓", CONCLUIDO_FORA: "✓", EM_ANDAMENTO: "", EM_ATRASO: "⚠" };
const FILTRO_SITUACAO = { ABERTAS: "Abertas (em andamento + em atraso)", CONCLUIDAS: "Concluídas", ...SITUACOES };
const MES_DE = { data_prevista: "Prazo previsto", data_conclusao: "Conclusão", data_incidente: "Data do incidente" };
const FAIXAS = ["1 a 7 dias", "8 a 30 dias", "31 a 90 dias", "Mais de 90 dias"];
const FILTROS_VAZIOS = { situacao: "", responsavel: "", tipo: "", potencial: "", ano: "", mes: "" };
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

const valida = (chave) => chave >= "2000" && chave < "2101";
const rotuloMes = (chave) => (!chave ? "Sem data" : !valida(chave) ? "Data inválida" : `${MESES[Number(chave.slice(5, 7)) - 1]}/${chave.slice(0, 4)}`);
const concluida = (a) => a.situacao.startsWith("CONCLUIDO");
const faixa = (d) => (d <= 7 ? FAIXAS[0] : d <= 30 ? FAIXAS[1] : d <= 90 ? FAIXAS[2] : FAIXAS[3]);

function EtiquetaSituacao({ a }) {
  return (
    <Etiqueta tipo={COR[a.situacao]}>
      {ICONE[a.situacao]} {a.situacao_rotulo}{a.dias_atraso > 0 && ` · ${a.dias_atraso} dia(s)`}
    </Etiqueta>
  );
}

/** Uma linha por grupo com total, as quatro situações e o % concluído no prazo. */
function TabelaQuantitativos({ titulo, nota, cabecalho, grupos, aoClicar, ativo, rodape }) {
  const max = Math.max(1, ...grupos.map(([, l]) => l.length));
  return (
    <div className="cartao cartao-largo">
      <h3>{titulo}{nota && <span className="suave"> · {nota}</span>}</h3>
      <table className="tabela tabela-compacta tabela-painel">
        <thead>
          <tr>
            <th>{cabecalho}</th><th>Total</th><th>Concluído no prazo</th><th>Concluído fora do prazo</th>
            <th>Em andamento</th><th>Em atraso</th><th title="Concluídas no prazo / concluídas">% no prazo</th>
          </tr>
        </thead>
        <tbody>
          {grupos.map(([nome, lista]) => {
            const n = (s) => lista.filter((a) => a.situacao === s).length;
            const conc = n("CONCLUIDO_PRAZO") + n("CONCLUIDO_FORA");
            return (
              <tr key={nome} className={aoClicar ? `linha-clicavel${ativo === nome ? " linha-selecionada" : ""}` : ""}
                onClick={aoClicar ? () => aoClicar(nome) : undefined}>
                <td className="forte">{nome}</td>
                <td>
                  <span className="celula-barra">
                    <span className="celula-trilho"><span className="celula-marca" style={{ width: `${(lista.length / max) * 100}%` }} /></span>
                    <span className="celula-valor">{num(lista.length)}</span>
                  </span>
                </td>
                <td>{num(n("CONCLUIDO_PRAZO"))}</td>
                <td>{n("CONCLUIDO_FORA") ? <Etiqueta tipo="laranja">{n("CONCLUIDO_FORA")}</Etiqueta> : <span className="suave">0</span>}</td>
                <td>{n("EM_ANDAMENTO") ? <Etiqueta tipo="azul">{n("EM_ANDAMENTO")}</Etiqueta> : <span className="suave">0</span>}</td>
                <td>{n("EM_ATRASO") ? <Etiqueta tipo="vermelha">⚠ {n("EM_ATRASO")}</Etiqueta> : <span className="suave">0</span>}</td>
                <td>{conc ? `${Math.round((n("CONCLUIDO_PRAZO") / conc) * 100)}%` : <span className="suave">—</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {rodape && <div className="acoes">{rodape}</div>}
    </div>
  );
}

const agrupar = (lista, chave) => {
  const m = new Map();
  lista.forEach((a) => {
    const k = chave(a);
    m.set(k, [...(m.get(k) || []), a]);
  });
  return m;
};

export default function AcoesIncidente() {
  const { pode } = useApp();
  const { dados, erro, carregando, recarregar } = useDados("/acoes-incidente");
  const [visao, setVisao] = useVisao("acoes_incidente", "dashboard");
  const [f, setF] = useState(FILTROS_VAZIOS);
  const [mesDe, setMesDe] = useState("data_prevista");
  const [busca, setBusca] = useState("");
  const [aberta, setAberta] = useState(null);
  const [limite, setLimite] = useState(40);
  const [todosMeses, setTodosMeses] = useState(false);
  const troca = (campo) => (v) => setF((x) => ({ ...x, [campo]: v }));
  const alterna = (campo) => (v) => setF((x) => ({ ...x, [campo]: x[campo] === v ? "" : v }));

  const todos = dados || [];
  const mesDa = (a) => (a[mesDe] || "").slice(0, 7);
  const anos = [...new Set(todos.map((a) => (a[mesDe] || "").slice(0, 4)).filter((x) => x >= "2000" && x <= "2100"))].sort().reverse();

  const filtradas = useMemo(() => todos.filter((a) => {
    if (f.situacao === "ABERTAS" && concluida(a)) return false;
    if (f.situacao === "CONCLUIDAS" && !concluida(a)) return false;
    if (SITUACOES[f.situacao] && a.situacao !== f.situacao) return false;
    if (f.responsavel && a.responsavel !== f.responsavel) return false;
    if (f.tipo && (a.tipo_incidente || "Não informado") !== f.tipo) return false;
    if (f.potencial && String(a.potencial_alto) !== f.potencial) return false;
    if (f.ano && (a[mesDe] || "").slice(0, 4) !== f.ano) return false;
    if (f.mes && rotuloMes(mesDa(a)) !== f.mes) return false;
    return true;
  }), [todos, f, mesDe]); // eslint-disable-line react-hooks/exhaustive-deps

  const termo = busca.trim().toLowerCase();
  const naTabela = filtradas.filter((a) => !termo
    || `${a.id_acao} ${a.id_plano} ${a.titulo} ${a.descricao} ${a.incidente} ${a.causa_raiz} ${a.responsavel}`.toLowerCase().includes(termo));

  const qtd = (s) => filtradas.filter((a) => a.situacao === s).length;
  const conc = qtd("CONCLUIDO_PRAZO") + qtd("CONCLUIDO_FORA");
  const abertas = filtradas.filter((a) => !concluida(a));
  const atrasadas = filtradas.filter((a) => a.situacao === "EM_ATRASO");
  const incidentes = new Set(filtradas.map((a) => a.id_plano)).size;
  const filtrosAtivos = Object.values(f).some(Boolean);

  const porResponsavel = [...agrupar(filtradas, (a) => a.responsavel)].sort((a, b) => b[1].length - a[1].length);
  // mais recente primeiro; sem data e data inválida no fim
  const porMes = [...agrupar(filtradas, mesDa)]
    .sort((a, b) => (valida(b[0]) ? b[0] : "0").localeCompare(valida(a[0]) ? a[0] : "0"))
    .map(([k, l]) => [rotuloMes(k), l]);

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Ações de incidentes</h1>
          <p className="subtitulo">Ações de tratamento dos incidentes por responsável e por mês. A situação é recalculada todo dia pela data prevista.</p>
        </div>
      </header>

      {pode.editar && (
        <PainelImportacao tipo="acoes_incidente" caminho="/importacoes/acoes-incidente" titulo="Atualizar pela planilha do dia"
          descricao="Export “Detalhamento de Ações” (aba Export). Cada ação é identificada pelo ID Ação: ação nova entra e a existente é atualizada. Ação que sair do export é mantida no sistema; nada é apagado."
          aoConcluir={recarregar} />
      )}

      <SeletorVisao visao={visao} aoMudar={setVisao} />
      <div className="filtros">
        <Campo rotulo="Situação"><Selecao valor={f.situacao} aoMudar={troca("situacao")} opcoes={FILTRO_SITUACAO} vazio="Todas" /></Campo>
        <Campo rotulo="Responsável"><Selecao valor={f.responsavel} aoMudar={troca("responsavel")}
          opcoes={[...new Set(todos.map((a) => a.responsavel))].sort()} vazio="Todos" /></Campo>
        <Campo rotulo="Tipo de incidente"><Selecao valor={f.tipo} aoMudar={troca("tipo")}
          opcoes={[...new Set(todos.map((a) => a.tipo_incidente || "Não informado"))].sort()} vazio="Todos" /></Campo>
        <Campo rotulo="Potencial alto"><Selecao valor={f.potencial} aoMudar={troca("potencial")} opcoes={{ true: "Sim", false: "Não" }} vazio="Todos" /></Campo>
        <Campo rotulo="Mês pela data de"><Selecao valor={mesDe} aoMudar={(v) => { setMesDe(v); setF((x) => ({ ...x, ano: "", mes: "" })); }} opcoes={MES_DE} vazio={null} /></Campo>
        <Campo rotulo="Ano"><Selecao valor={f.ano} aoMudar={troca("ano")} opcoes={anos} vazio="Todos" /></Campo>
        {filtrosAtivos && <button className="botao botao-pequeno" onClick={() => setF(FILTROS_VAZIOS)}>Limpar filtros{f.mes && ` (${f.mes})`}</button>}
      </div>

      <Erro>{erro}</Erro>
      {carregando && !dados ? <Carregando /> : !todos.length ? (
        <Vazio>Nenhuma ação importada ainda.{pode.editar && " Envie o export Detalhamento de Ações no campo acima."}</Vazio>
      ) : visao === "dashboard" ? (
        <>
          <div className="indicadores indicadores-6">
            <Indicador rotulo="Total de ações" valor={num(filtradas.length)} detalhe={`${num(incidentes)} incidente(s)`} />
            <Indicador rotulo="Concluídas" valor={num(conc)} destaque="verde"
              detalhe={conc ? `${Math.round((qtd("CONCLUIDO_PRAZO") / conc) * 100)}% no prazo` : null} />
            <Indicador rotulo="Concluídas fora do prazo" valor={num(qtd("CONCLUIDO_FORA"))} destaque={qtd("CONCLUIDO_FORA") ? "laranja" : ""} />
            <Indicador rotulo="Em andamento" valor={num(qtd("EM_ANDAMENTO"))} detalhe="dentro do prazo" />
            <Indicador rotulo="Em atraso" valor={num(atrasadas.length)} destaque={atrasadas.length ? "vermelha" : "verde"}
              detalhe={abertas.length ? `${Math.round((atrasadas.length / abertas.length) * 100)}% das abertas` : null} />
            <Indicador rotulo="Potencial alto" valor={num(filtradas.filter((a) => a.potencial_alto).length)}
              detalhe={`${num(abertas.filter((a) => a.potencial_alto).length)} em aberto`} />
          </div>

          <TabelaQuantitativos titulo="Por responsável" nota="clique para filtrar" cabecalho="Responsável" grupos={porResponsavel}
            aoClicar={alterna("responsavel")} ativo={f.responsavel} />
          <TabelaQuantitativos titulo="Por mês" nota={`${MES_DE[mesDe].toLowerCase()} · clique para filtrar`} cabecalho="Mês"
            grupos={todosMeses ? porMes : porMes.slice(0, 12)} aoClicar={alterna("mes")} ativo={f.mes}
            rodape={porMes.length > 12 && (
              <button className="botao botao-pequeno" onClick={() => setTodosMeses(!todosMeses)}>
                {todosMeses ? "Mostrar só os 12 mais recentes" : `Mostrar todos os ${porMes.length} meses`}
              </button>)} />

          <div className="grade-2">
            <CartaoBarras titulo="Por situação" itens={contar(filtradas, "situacao_rotulo", { ordem: Object.values(SITUACOES) })}
              total={filtradas.length} unidade="ação(ões)" />
            <CartaoBarras titulo="Atraso das ações em atraso" itens={contar(atrasadas, (a) => faixa(a.dias_atraso), { ordem: FAIXAS })}
              total={atrasadas.length} unidade="ação(ões)" vazio="Nenhuma ação em atraso." />
            <CartaoBarras titulo="Por tipo de incidente" itens={contar(filtradas, (a) => a.tipo_incidente || "Não informado")}
              total={filtradas.length} unidade="ação(ões)" aoClicar={alterna("tipo")} ativo={f.tipo} />
            <CartaoBarras titulo="Em aberto por responsável" itens={contar(abertas, "responsavel")}
              total={abertas.length} unidade="ação(ões)" vazio="Nenhuma ação em aberto." />
          </div>
        </>
      ) : (
        <>
          <div className="filtros">
            <Campo rotulo="Buscar na lista"><input type="search" value={busca} placeholder="ID, ação, incidente, causa raiz…" onChange={(e) => setBusca(e.target.value)} /></Campo>
          </div>
          {naTabela.length === 0 ? <Vazio>Nenhuma ação com estes filtros.</Vazio> : (
            <div className="tabela-caixa">
              <p className="chip-total">{naTabela.length} ação(ões) · clique numa linha para ver o detalhe</p>
              <table className="tabela">
                <thead><tr><th>ID Ação</th><th>Ação</th><th>Incidente</th><th>Responsável</th><th>Prevista</th><th>Concluída</th><th>Situação</th></tr></thead>
                <tbody>
                  {naTabela.slice(0, limite).map((a) => (
                    <Fragment key={a.id}>
                      <tr className="linha-clicavel" onClick={() => setAberta(aberta === a.id ? null : a.id)}>
                        <td className="nowrap">{a.id_acao}</td>
                        <td className="forte">{a.titulo}</td>
                        <td className="obs">
                          {a.tipo_incidente || "—"}{a.data_incidente && ` · ${dataBR(a.data_incidente)}`}
                          {a.potencial_alto && <div><Etiqueta tipo="laranja">potencial alto</Etiqueta></div>}
                        </td>
                        <td className="suave">{a.responsavel}</td>
                        <td className="nowrap">{dataBR(a.data_prevista) || "—"}</td>
                        <td className="nowrap">{dataBR(a.data_conclusao) || "—"}</td>
                        <td><EtiquetaSituacao a={a} /></td>
                      </tr>
                      {aberta === a.id && (
                        <tr className="linha-detalhe">
                          <td colSpan={7}>
                            <div className="plano-detalhe">
                              <div>
                                <h4>Incidente</h4>
                                <p className="pre">{a.incidente || "—"}</p>
                                <h4>Causa raiz</h4>
                                <p className="pre">{a.causa_raiz || "—"}</p>
                                <h4>Descrição da ação</h4>
                                <p className="pre">{a.descricao || "—"}</p>
                                {a.comentario && <><h4>Comentário</h4><p className="pre">{a.comentario}</p></>}
                              </div>
                              <div className="suave pequeno plano-meta">
                                {[["ID do plano", a.id_plano], ["Responsável", a.responsavel], ["Matrícula", a.matricula],
                                  ["UO", a.uo], ["Local", a.local], ["Status na planilha", a.status_planilha],
                                  ["Na última planilha", a.na_ultima_planilha ? "sim" : "não (saiu do export)"]]
                                  .filter(([, v]) => v).map(([k, v]) => <div key={k}><strong>{k}:</strong> {v}</div>)}
                              </div>
                            </div>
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
