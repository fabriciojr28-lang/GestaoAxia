import { Fragment, useMemo, useState } from "react";
import { api } from "../api";
import { PainelImportacao } from "../components/Importar";
import { SolicitacoesTecnicos } from "../components/PlanoTecnico";
import { Busca, Campo, Carregando, Erro, Etiqueta, Selecao, Vazio, avisar, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { SeletorVisao, useVisao } from "../components/Graficos";
import { dataBR, hojeISO, num } from "../util";
import { Barras, Indicador, PorEngenharia, contar } from "../components/Graficos";

const CRITICIDADES = ["Alto", "Moderado", "Baixo"];
const COR_CRITICIDADE = { Alto: "vermelha", Moderado: "laranja", Baixo: "neutra" };
const STATUS = { EXECUCAO: "Execução", VERIFICACAO: "Verificação", CONCLUIDO: "Concluído" };
const COR_STATUS = { EXECUCAO: "azul", VERIFICACAO: "roxa", CONCLUIDO: "verde" };
const FILTRO_STATUS = { ABERTOS: "Em aberto (execução + verificação)", EXECUCAO: "Execução", VERIFICACAO: "Verificação", CONCLUIDO: "Concluído", TODOS: "Todos" };
const FILTRO_PRAZO = { "Fora do prazo": "Fora do prazo", "No prazo": "No prazo", semana: "Vence em até 7 dias" };
// faixas de atraso, na ordem do menos para o mais atrasado
const FAIXAS = ["No prazo", "1 a 7 dias", "8 a 15 dias", "16 a 30 dias", "Mais de 30 dias"];
const FILTROS_VAZIOS = { criticidade: "", prazo: "", coordenador: "", ativo: "", contratada: "", origem: "", tema: "", faixa: "" };

function faixaDe(p) {
  if (p.status === "CONCLUIDO") return "";
  const d = p.dias_atraso;
  if (!d) return "No prazo";
  if (d <= 7) return "1 a 7 dias";
  if (d <= 15) return "8 a 15 dias";
  if (d <= 30) return "16 a 30 dias";
  return "Mais de 30 dias";
}

const emDias = (iso, dias) => {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + dias);
  return d.toLocaleDateString("sv-SE");
};

function EtiquetaPrazo({ p }) {
  if (p.status === "CONCLUIDO") return <Etiqueta tipo="verde">concluído</Etiqueta>;
  if (p.prazo === "Fora do prazo") return <Etiqueta tipo="vermelha">⚠ {p.dias_atraso} dia(s) de atraso</Etiqueta>;
  return <Etiqueta tipo="neutra">no prazo</Etiqueta>;
}

/** Status e andamento: editáveis pelo coordenador do ativo e pela equipe interna. */
function EditarStatus({ p, aoSalvar }) {
  const [status, setStatus] = useState(p.status);
  const [andamento, setAndamento] = useState(p.andamento || "");
  const [salvando, setSalvando] = useState(false);
  const mudou = status !== p.status || andamento !== (p.andamento || "");
  async function salvar() {
    setSalvando(true);
    try {
      const novo = await api(`/planos-acao/${p.id}`, { method: "PUT", body: { status, andamento } });
      avisar("Plano de ação atualizado.");
      aoSalvar(novo);
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setSalvando(false);
    }
  }
  return (
    <div className="plano-editar">
      <Campo rotulo="Status"><Selecao valor={status} aoMudar={setStatus} opcoes={STATUS} vazio={null} /></Campo>
      <Campo rotulo="Andamento / observação">
        <textarea rows={2} value={andamento} maxLength={4000} placeholder="O que já foi feito, o que falta, quem está tratando…"
          onChange={(e) => setAndamento(e.target.value)} />
      </Campo>
      <button type="button" className="botao botao-primario" disabled={!mudou || salvando} onClick={salvar}>
        {salvando ? "Salvando…" : "Salvar"}
      </button>
    </div>
  );
}

function ProjetosSemAtivo({ aoVincular }) {
  const { listas } = useApp();
  const { dados, recarregar } = useDados("/planos-acao/projetos-sem-ativo");
  const [escolha, setEscolha] = useState({});
  if (!dados?.length) return null;
  async function vincular(projeto) {
    try {
      const r = await api("/planos-acao/vincular-projeto", { method: "POST", body: { projeto, ativo_id: Number(escolha[projeto]) } });
      avisar(`${r.planos} plano(s) ligados a ${r.ativo}. Vale também para as próximas planilhas.`);
      recarregar();
      aoVincular();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }
  return (
    <div className="cartao cartao-aviso">
      <h3>Projetos da planilha sem ativo vinculado</h3>
      <p className="suave">Sem o ativo, o plano não chega a nenhum coordenador. Escolha o ativo uma vez e o vínculo fica salvo.</p>
      <ul className="vinculos">
        {dados.map((x) => (
          <li key={x.projeto}>
            <span className="forte">{x.projeto}</span><span className="suave">{x.planos} plano(s)</span>
            <Busca valor={escolha[x.projeto] || ""} aoMudar={(v) => setEscolha((e) => ({ ...e, [x.projeto]: v }))} itens={listas.ativos} />
            <button className="botao botao-pequeno" disabled={!escolha[x.projeto]} onClick={() => vincular(x.projeto)}>Vincular</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PorCoordenador({ lista }) {
  const linhas = useMemo(() => {
    const m = new Map();
    lista.filter((p) => p.status !== "CONCLUIDO").forEach((p) => {
      const k = p.coordenador || "Sem coordenador (projeto sem ativo)";
      const l = m.get(k) || { nome: k, abertos: 0, fora: 0, alto: 0, verificacao: 0, atualizados: 0 };
      l.abertos += 1;
      l.fora += p.prazo === "Fora do prazo";
      l.alto += p.criticidade === "Alto";
      l.verificacao += p.status === "VERIFICACAO";
      l.atualizados += Boolean(p.editado_por);
      m.set(k, l);
    });
    return [...m.values()].sort((a, b) => b.fora - a.fora || b.abertos - a.abertos);
  }, [lista]);
  if (!linhas.length) return null;
  const max = Math.max(...linhas.map((l) => l.abertos));
  return (
    <div className="cartao cartao-largo">
      <h3>Por coordenador · planos em aberto</h3>
      <table className="tabela tabela-compacta tabela-painel">
        <thead><tr><th>Coordenador</th><th>Em aberto</th><th>Fora do prazo</th><th>Criticidade alta</th><th>Em verificação</th><th>Atualizados no sistema</th></tr></thead>
        <tbody>
          {linhas.map((l) => (
            <tr key={l.nome}>
              <td className="forte">{l.nome}</td>
              <td>
                <span className="celula-barra">
                  <span className="celula-trilho"><span className="celula-marca" style={{ width: `${(l.abertos / max) * 100}%` }} /></span>
                  <span className="celula-valor">{num(l.abertos)}</span>
                </span>
              </td>
              <td>{l.fora ? <Etiqueta tipo="vermelha">⚠ {l.fora}</Etiqueta> : <span className="suave">0</span>}</td>
              <td>{l.alto ? <Etiqueta tipo="laranja">{l.alto}</Etiqueta> : <span className="suave">0</span>}</td>
              <td>{num(l.verificacao)}</td>
              <td>{l.atualizados ? `${l.atualizados} de ${l.abertos}` : <span className="suave">nenhum</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function PlanoAcao() {
  const { pode, naEngenharia } = useApp();
  const { dados, erro, carregando, recarregar, setDados } = useDados("/planos-acao");
  const [status, setStatus] = useState("ABERTOS");
  const [f, setF] = useState(FILTROS_VAZIOS);
  const [busca, setBusca] = useState("");
  const [aberta, setAberta] = useState(null);
  const [limite, setLimite] = useState(40);
  const [visao, setVisao] = useVisao("plano_acao", "dashboard");
  const podeEditar = pode.editar || pode.coordenador;
  const troca = (campo) => (v) => setF((x) => ({ ...x, [campo]: v }));
  const alterna = (campo) => (v) => setF((x) => ({ ...x, [campo]: x[campo] === v ? "" : v }));

  const todosBrutos = dados || [];
  const todos = todosBrutos.filter(naEngenharia);
  const hoje = hojeISO();
  const semana = emDias(hoje, 7);
  const opcoesDe = (campo) => [...new Set(todos.map((p) => p[campo]).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt-BR"));

  const passa = (p) => {
    if (status === "ABERTOS" && p.status === "CONCLUIDO") return false;
    if (!["ABERTOS", "TODOS"].includes(status) && p.status !== status) return false;
    if (f.prazo === "semana") {
      if (p.status === "CONCLUIDO" || !p.data_prazo || p.data_prazo < hoje || p.data_prazo > semana) return false;
    } else if (f.prazo && p.prazo !== f.prazo) return false;
    if (f.faixa && faixaDe(p) !== f.faixa) return false;
    if (f.coordenador && (p.coordenador || "Sem coordenador") !== f.coordenador) return false;
    return ["criticidade", "ativo", "contratada", "origem", "tema"].every((k) => !f[k] || (p[k] || "") === f[k]);
  };
  const baseFiltros = todosBrutos.filter(passa); // sem o filtro de engenharia: para a divisão por tipo
  const filtrados = baseFiltros.filter(naEngenharia);

  const termo = busca.trim().toLowerCase();
  const naTabela = filtrados.filter((p) => !termo
    || `${p.id_pa} ${p.descricao} ${p.plano} ${p.requisito} ${p.tema} ${p.ativo || p.projeto} ${p.contratada} ${p.executor} ${p.verificador}`
      .toLowerCase().includes(termo));

  const abertos = filtrados.filter((p) => p.status !== "CONCLUIDO");
  const fora = abertos.filter((p) => p.prazo === "Fora do prazo");
  const vencem = abertos.filter((p) => p.data_prazo && p.data_prazo >= hoje && p.data_prazo <= semana);
  const atualizados = filtrados.filter((p) => p.editado_por);
  const filtrosAtivos = Object.values(f).some(Boolean) || status !== "ABERTOS";

  function atualizar(novo) {
    setDados((lista) => lista.map((p) => (p.id === novo.id ? novo : p)));
  }

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Plano de Ação</h1>
          <p className="subtitulo">
            {pode.coordenador
              ? "Planos de ação das suas obras. Atualize o status aqui assim que avançar: a planilha do dia seguinte não desfaz o que você gravou."
              : "Planos de ação abertos por ativo e coordenador, com criticidade, prazo e status atualizados em tempo real."}
          </p>
        </div>
      </header>

      {pode.importar && (
        <>
          <PainelImportacao tipo="plano_acao" caminho="/importacoes/plano-acao" titulo="Atualizar pela planilha do dia"
            descricao="Export “Plano de ação ABERTO DENTRO E FORA DO PRAZO” (aba Export). Atualiza os dados de cada plano pelo ID P.A, liga o projeto ao ativo e ao coordenador. Status atualizado no sistema só muda se a planilha trouxer um avanço novo; plano que sai do export passa a Concluído."
            aoConcluir={recarregar} />
          <ProjetosSemAtivo aoVincular={recarregar} />
        </>
      )}

      <SolicitacoesTecnicos aoDecidir={recarregar} />
      <SeletorVisao visao={visao} aoMudar={setVisao} />
      <div className="filtros">
        <Campo rotulo="Status"><Selecao valor={status} aoMudar={setStatus} opcoes={FILTRO_STATUS} vazio={null} /></Campo>
        <Campo rotulo="Criticidade"><Selecao valor={f.criticidade} aoMudar={troca("criticidade")} opcoes={CRITICIDADES} vazio="Todas" /></Campo>
        <Campo rotulo="Prazo"><Selecao valor={f.prazo} aoMudar={troca("prazo")} opcoes={FILTRO_PRAZO} vazio="Todos" /></Campo>
        {!pode.coordenador && (
          <Campo rotulo="Coordenador"><Selecao valor={f.coordenador} aoMudar={troca("coordenador")}
            opcoes={[...opcoesDe("coordenador"), ...(todos.some((p) => !p.coordenador) ? ["Sem coordenador"] : [])]} vazio="Todos" /></Campo>
        )}
        <Campo rotulo="Ativo"><Selecao valor={f.ativo} aoMudar={troca("ativo")} opcoes={opcoesDe("ativo")} vazio="Todos" /></Campo>
        <Campo rotulo="Contratada"><Selecao valor={f.contratada} aoMudar={troca("contratada")} opcoes={opcoesDe("contratada")} vazio="Todas" /></Campo>
        <Campo rotulo="Origem"><Selecao valor={f.origem} aoMudar={troca("origem")} opcoes={opcoesDe("origem")} vazio="Todas" /></Campo>
        {filtrosAtivos && <button className="botao botao-pequeno" onClick={() => { setF(FILTROS_VAZIOS); setStatus("ABERTOS"); }}>Limpar filtros</button>}
      </div>

      <Erro>{erro}</Erro>
      {carregando && !dados ? <Carregando /> : !todos.length ? (
        <Vazio>
          {pode.coordenador ? "Nenhum plano de ação nas obras da sua equipe."
            : <>Nenhum plano de ação importado ainda.{pode.importar && " Envie o export do dia no campo acima."}</>}
        </Vazio>
      ) : (
        <>
          {visao === "dashboard" && (<>
          <div className="indicadores indicadores-6">
            <Indicador rotulo="Em aberto" valor={num(abertos.length)}
              detalhe={`${num(abertos.filter((p) => p.status === "EXECUCAO").length)} em execução`} />
            <Indicador rotulo="Fora do prazo" valor={num(fora.length)} destaque={fora.length ? "vermelha" : "verde"}
              detalhe={abertos.length ? `${Math.round((fora.length / abertos.length) * 100)}% dos abertos` : null} />
            <Indicador rotulo="Criticidade alta" valor={num(abertos.filter((p) => p.criticidade === "Alto").length)} destaque="laranja"
              detalhe={`${num(fora.filter((p) => p.criticidade === "Alto").length)} fora do prazo`} />
            <Indicador rotulo="Vencem em 7 dias" valor={num(vencem.length)} destaque={vencem.length ? "amarela" : ""} />
            <Indicador rotulo="Em verificação" valor={num(abertos.filter((p) => p.status === "VERIFICACAO").length)} />
            <Indicador rotulo="Atualizados no sistema" valor={num(atualizados.length)} destaque="verde"
              detalhe={`${num(filtrados.filter((p) => p.status === "CONCLUIDO").length)} concluído(s) no filtro`} />
          </div>

          <div className="grade-2">
            <div className="cartao">
              <h3>Por criticidade <span className="suave">· clique para filtrar</span></h3>
              <Barras itens={contar(filtrados, "criticidade", { ordem: CRITICIDADES })} total={filtrados.length}
                aoClicar={alterna("criticidade")} ativo={f.criticidade} unidade="plano(s)" vazio="Nenhum plano com estes filtros." />
            </div>
            <div className="cartao">
              <h3>Atraso dos planos em aberto</h3>
              <Barras itens={contar(abertos, faixaDe, { ordem: FAIXAS })} total={abertos.length}
                aoClicar={alterna("faixa")} ativo={f.faixa} unidade="plano(s)" vazio="Nenhum plano em aberto." />
            </div>
            <div className="cartao">
              <h3>Por ativo</h3>
              <Barras itens={contar(filtrados, (p) => p.ativo || p.projeto, { limite: 10 })} total={filtrados.length}
                aoClicar={alterna("ativo")} ativo={f.ativo} unidade="plano(s)" vazio="Nenhum plano com estes filtros." />
            </div>
            <div className="cartao">
              <h3>Por contratada</h3>
              <Barras itens={contar(filtrados, (p) => p.contratada || "Não informada", { limite: 10 })} total={filtrados.length}
                aoClicar={(v) => v !== "Não informada" && alterna("contratada")(v)} ativo={f.contratada} unidade="plano(s)"
                vazio="Nenhum plano com estes filtros." />
            </div>
            <div className="cartao">
              <h3>Temas mais frequentes <span className="suave">· 10 de {num(new Set(filtrados.map((p) => p.tema).filter(Boolean)).size)} temas</span></h3>
              <Barras itens={contar(filtrados, "tema").slice(0, 10)} total={filtrados.length}
                aoClicar={alterna("tema")} ativo={f.tema} unidade="plano(s)" vazio="Sem tema informado." />
            </div>
            <div className="cartao">
              <h3>Por status</h3>
              <Barras itens={contar(filtrados, "status_rotulo", { ordem: Object.values(STATUS) })} total={filtrados.length}
                unidade="plano(s)" vazio="Nenhum plano com estes filtros." />
            </div>
          </div>

          {!pode.coordenador && (
            <PorEngenharia lista={baseFiltros} colunas={[
              { rotulo: "Em aberto", valor: (l) => num(l.filter((p) => p.status !== "CONCLUIDO").length) },
              { rotulo: "Fora do prazo", valor: (l) => num(l.filter((p) => p.prazo === "Fora do prazo").length) },
              { rotulo: "Criticidade alta", valor: (l) => num(l.filter((p) => p.status !== "CONCLUIDO" && p.criticidade === "Alto").length) },
              { rotulo: "Em verificação", valor: (l) => num(l.filter((p) => p.status === "VERIFICACAO").length) },
              { rotulo: "Atualizados no sistema", valor: (l) => num(l.filter((p) => p.editado_por).length) },
            ]} />
          )}
          {!pode.coordenador && <PorCoordenador lista={filtrados} />}
          </>)}

          {visao === "lista" && (<>

          <h2 className="secao-titulo">Lista de planos</h2>
          <div className="filtros">
            <Campo rotulo="Buscar na lista"><input type="search" value={busca} placeholder="ID, descrição, tema, executor…" onChange={(e) => setBusca(e.target.value)} /></Campo>
          </div>
          {naTabela.length === 0 ? <Vazio>Nenhum plano com estes filtros.</Vazio> : (
            <div className="tabela-caixa">
              <p className="chip-total">{naTabela.length} plano(s) · clique numa linha para ver o detalhe{podeEditar && " e atualizar o status"}</p>
              <table className="tabela">
                <thead><tr><th>ID P.A</th><th>Ativo</th><th>Criticidade</th><th>Tema / requisito</th><th>Prazo</th><th>Status</th><th>Coordenador</th></tr></thead>
                <tbody>
                  {naTabela.slice(0, limite).map((p) => (
                    <Fragment key={p.id}>
                      <tr className="linha-clicavel" onClick={() => setAberta(aberta === p.id ? null : p.id)}>
                        <td className="nowrap">{p.id_pa}</td>
                        <td className="forte">{p.ativo || <span className="suave">{p.projeto} (sem ativo)</span>}</td>
                        <td>{p.criticidade && <Etiqueta tipo={COR_CRITICIDADE[p.criticidade]}>{p.criticidade}</Etiqueta>}</td>
                        <td className="obs">{p.tema || p.requisito || p.descricao.slice(0, 90)}</td>
                        <td className="nowrap">{dataBR(p.data_prazo) || "—"}<div><EtiquetaPrazo p={p} /></div></td>
                        <td>
                          <Etiqueta tipo={COR_STATUS[p.status]}>{p.status_rotulo}</Etiqueta>
                          {p.editado_por && <div className="suave pequeno" title={`Por ${p.editado_por} em ${new Date(p.editado_em).toLocaleString("pt-BR")}`}>atualizado no sistema</div>}
                          {p.solicitacao_pendente && <div><Etiqueta tipo="amarela" titulo={`Enviado por ${p.solicitacao_pendente.solicitante}`}>⏳ técnico: {p.solicitacao_pendente.status_proposto_rotulo}</Etiqueta></div>}
                        </td>
                        <td className="suave">{p.coordenador || "—"}</td>
                      </tr>
                      {aberta === p.id && (
                        <tr className="linha-detalhe">
                          <td colSpan={7}>
                            <div className="plano-detalhe">
                              <div>
                                <h4>Descrição do avaliador</h4>
                                <p className="pre">{p.descricao || "—"}</p>
                                <h4>Plano de ação</h4>
                                <p className="pre">{p.plano || "—"}</p>
                                {p.requisito && <><h4>Requisito avaliado</h4><p className="pre">{p.requisito}</p></>}
                              </div>
                              <div className="suave pequeno plano-meta">
                                {[["Registro", dataBR(p.data_registro)], ["Origem", p.origem], ["Contratada", p.contratada],
                                  ["Executor", p.executor], ["Verificador", p.verificador], ["Cópia", p.responsaveis_copia],
                                  ["Área", p.area_avaliada], ["Status na planilha", p.status_planilha],
                                  ["Concluído em (sistema)", dataBR(p.data_conclusao)],
                                  ["Na última planilha", p.na_ultima_planilha ? "sim" : "não (saiu da lista de abertos)"],
                                  ["Atualizado no sistema", p.editado_por && `${p.editado_por} · ${new Date(p.editado_em).toLocaleString("pt-BR")}`]]
                                  .filter(([, v]) => v).map(([k, v]) => <div key={k}><strong>{k}:</strong> {v}</div>)}
                              </div>
                            </div>
                            {podeEditar ? <EditarStatus p={p} aoSalvar={atualizar} />
                              : p.andamento && <p><strong>Andamento:</strong> {p.andamento}</p>}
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
          </>)}
        </>
      )}
    </section>
  );
}
