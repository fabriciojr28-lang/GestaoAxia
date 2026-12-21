import { useMemo, useState } from "react";
import { api, baixar } from "../api";
import { Busca, Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, confirmar, limparVazios, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { Indicador, SeletorVisao, useVisao } from "../components/Graficos";
import { DashFechamento } from "../components/Dashboards";
import { dataBR, mesAtualISO, mesBR, num } from "../util";
import { COR as COR_TEMPO, LEGENDA } from "./HistoricoAtivos";

const COR = { MOBILIZADO_OBRA: "verde", FOLGA: "amarela", FERIAS: "amarela", AFASTADO: "laranja", TRANSFERIDO: "azul", DESMOBILIZADO: "vermelha", PENDENTE: "neutra" };

function FormLinha({ linha, aoSalvar, aoFechar }) {
  const { opcoes, listas } = useApp();
  const [form, setForm] = useState({
    ativo_id: linha.ativo_id ? String(linha.ativo_id) : "", coordenador_id: linha.coordenador_id ? String(linha.coordenador_id) : "",
    status: linha.status, inicio: linha.inicio || "", fim: linha.fim || "", veiculo: linha.veiculo, hospedagem: linha.hospedagem,
    dias_folga: linha.dias_folga, dias_ferias: linha.dias_ferias, dias_afastado: linha.dias_afastado, observacao: linha.observacao,
  });
  const [erro, setErro] = useState("");
  const muda = (c) => (v) => setForm((f) => ({ ...f, [c]: v }));

  async function salvar(e) {
    e.preventDefault();
    try {
      const corpo = limparVazios(form, ["ativo_id", "coordenador_id", "inicio", "fim"]);
      ["dias_folga", "dias_ferias", "dias_afastado"].forEach((k) => (corpo[k] = Number(corpo[k] || 0)));
      await api(`/fechamento/${linha.id}`, { method: "PUT", body: corpo });
      avisar("Linha do fechamento salva.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <form onSubmit={salvar} className="grade-form">
      <Campo rotulo="Ativo / obra" largo><Busca valor={form.ativo_id} aoMudar={muda("ativo_id")} itens={listas.ativos} /></Campo>
      <Campo rotulo="Coordenador técnico">
        <Selecao valor={form.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores} vazio="Sem coordenador" />
      </Campo>
      <Campo rotulo="Status"><Selecao valor={form.status} aoMudar={muda("status")} opcoes={opcoes.status_fechamento} vazio={null} /></Campo>
      <Campo rotulo="Início"><input type="date" value={form.inicio} onChange={(e) => muda("inicio")(e.target.value)} /></Campo>
      <Campo rotulo="Fim"><input type="date" value={form.fim} min={form.inicio || undefined} onChange={(e) => muda("fim")(e.target.value)} /></Campo>
      <Campo rotulo="Tipo de veículo"><Selecao valor={form.veiculo} aoMudar={muda("veiculo")} opcoes={opcoes.veiculos} vazio="Não definido" /></Campo>
      <Campo rotulo="Hospedagem"><Selecao valor={form.hospedagem} aoMudar={muda("hospedagem")} opcoes={opcoes.hospedagens} vazio="Não definida" /></Campo>
      <Campo rotulo="Dias de folga"><input type="number" min={0} max={31} value={form.dias_folga} onChange={(e) => muda("dias_folga")(e.target.value)} /></Campo>
      <Campo rotulo="Dias de férias"><input type="number" min={0} max={31} value={form.dias_ferias} onChange={(e) => muda("dias_ferias")(e.target.value)} /></Campo>
      <Campo rotulo="Dias afastado"><input type="number" min={0} max={31} value={form.dias_afastado} onChange={(e) => muda("dias_afastado")(e.target.value)} /></Campo>
      <Campo rotulo="Observação" largo><textarea rows={3} value={form.observacao} onChange={(e) => muda("observacao")(e.target.value)} /></Campo>
      <Erro>{erro}</Erro>
      <div className="acoes campo-largo">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">Salvar</button>
      </div>
    </form>
  );
}

const VISOES = [["dashboard", "▦ Dashboard"], ["lista", "☰ Lista"], ["medicao", "📋 Medição por colaborador"]];
const diaN = (iso) => Math.floor(new Date(`${iso}T00:00:00`).getTime() / 86400000);
const ddmm = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "");

/** Barra do mês (dia 1 ao último dia), um segmento por período. */
function BarraMes({ mes, periodos }) {
  const ini = diaN(mes);
  const [a, m] = mes.split("-").map(Number);
  const total = new Date(a, m, 0).getDate();
  return (
    <div className="linha-tempo barra-mes" role="img" aria-label="Períodos no mês">
      {periodos.map((p) => {
        const x = diaN(p.de) - ini;
        const w = diaN(p.ate) - diaN(p.de) + 1;
        return (
          <span key={`${p.id}-${p.de}`} className="linha-tempo-seg"
            style={{ left: `${(x / total) * 100}%`, width: `max(3px, ${(w / total) * 100}%)`, background: COR_TEMPO[p.tipo] }}
            title={`${p.ativo || ""} · ${p.situacao} · ${ddmm(p.de)} a ${ddmm(p.ate)} (${p.dias_no_mes} dias)`} />
        );
      })}
    </div>
  );
}

function Medicao({ linhas, mes, opcoes }) {
  const soma = (k) => linhas.reduce((t, l) => t + (l.medicao?.[k] || 0), 0);
  const trocas = linhas.reduce((t, l) => t + (l.medicao?.trocas_ativo?.length || 0), 0);
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Colaboradores" valor={num(linhas.length)} />
        <Indicador rotulo="Dias na obra" valor={num(soma("dias_obra"))} destaque="verde" />
        <Indicador rotulo="Dias de folga" valor={num(soma("dias_folga"))} />
        <Indicador rotulo="Dias de férias" valor={num(soma("dias_ferias"))} />
        <Indicador rotulo="Dias afastado" valor={num(soma("dias_afastado"))} />
        <Indicador rotulo="Trocas de ativo no mês" valor={num(trocas)} />
      </div>
      <div className="legenda-tempo pequeno suave">
        {LEGENDA.map(([k, r]) => <span key={k}><i style={{ background: COR_TEMPO[k] }} />{r}</span>)}
        <span>· barra = dia 1 ao fim de {mesBR(mes)}</span>
      </div>
      <div className="tabela-caixa">
        <table className="tabela tabela-medicao">
          <thead>
            <tr>
              <th>Profissional</th><th>Ativo atual</th><th>Veículo</th><th>Hospedagem</th><th>Onde passou no mês</th>
              <th title="Dias na obra">Obra</th><th>Folga</th><th>Férias</th><th title="Afastado">Afast.</th>
            </tr>
          </thead>
          <tbody>
            {linhas.map((l) => {
              const md = l.medicao || { periodos: [], trocas_ativo: [] };
              return (
                <tr key={l.id}>
                  <td>
                    <span className="forte">{l.colaborador.nome}</span>
                    <div className="suave pequeno">{l.coordenador?.nome || "sem coordenador"} · {l.situacao_atual}</div>
                  </td>
                  <td>{l.ativo_atual || <span className="falta">—</span>}</td>
                  <td>{opcoes.veiculos[l.veiculo] || <span className="falta">—</span>}</td>
                  <td>{opcoes.hospedagens[l.hospedagem] || <span className="falta">—</span>}</td>
                  <td className="medicao-trajeto">
                    {md.periodos.length ? (
                      <>
                        <BarraMes mes={mes} periodos={md.periodos} />
                        <ul>
                          {md.periodos.map((p) => (
                            <li key={`${p.id}-${p.de}`}>
                              <i style={{ background: COR_TEMPO[p.tipo] }} />
                              <span className="nowrap">{ddmm(p.de)}–{ddmm(p.ate)}</span>{" "}
                              <strong>{p.situacao}</strong>
                              {p.ativo && <> · {p.ativo}</>}
                              {p.origem && p.origem !== p.ativo && p.tipo === "TRANSFERIDO" && <span className="suave"> (veio de {p.origem})</span>}
                              <span className="suave"> · {p.dias_no_mes}d</span>
                            </li>
                          ))}
                        </ul>
                        {md.trocas_ativo.map((t) => (
                          <div key={`${t.data}-${t.para}`} className="pequeno texto-azul">⇄ {t.de} → {t.para} em {ddmm(t.data)}</div>
                        ))}
                      </>
                    ) : <span className="suave pequeno">{md.trajetoria}</span>}
                  </td>
                  <td className="forte">{md.dias_obra}</td><td>{md.dias_folga}</td><td>{md.dias_ferias}</td><td>{md.dias_afastado}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function Fechamento() {
  const { opcoes, pode, naEngenharia } = useApp();
  const [mes, setMes] = useState(mesAtualISO());
  const [busca, setBusca] = useState("");
  const [editando, setEditando] = useState(null);
  const { dados, erro, carregando, recarregar } = useDados("/fechamento", { mes });
  const bloqueado = dados?.fechado && !pode.admin;
  const [visao, setVisao] = useVisao("fechamento", "dashboard");

  const todasLinhas = useMemo(() => {
    const termo = busca.trim().toUpperCase();
    return (dados?.linhas || []).filter((l) => !termo || l.colaborador.nome.includes(termo) || (l.ativo?.nome || "").includes(termo));
  }, [dados, busca]);
  const linhas = todasLinhas.filter(naEngenharia);

  async function acao(fn, msg) {
    try {
      const r = await fn();
      avisar(typeof msg === "function" ? msg(r) : msg);
      recarregar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  const gerar = () => acao(() => api("/fechamento/gerar", { method: "POST", params: { mes } }),
    (r) => `Fechamento atualizado: ${r.criadas} linha(s) nova(s), ${r.atualizadas} recalculada(s).`);
  const fechar = () => confirmar(`Fechar ${mesBR(mes)}? Depois disso, só administradores poderão alterar lançamentos deste mês.`)
    && acao(() => api("/fechamento/fechar", { method: "POST", params: { mes } }), "Mês fechado.");
  const reabrir = () => acao(() => api("/fechamento/reabrir", { method: "POST", params: { mes } }), "Mês reaberto.");
  const remover = (l) => confirmar(`Remover ${l.colaborador.nome} do fechamento de ${mesBR(mes)}?`)
    && acao(() => api(`/fechamento/${l.id}`, { method: "DELETE" }), "Linha removida.");
  const exportar = () => baixar("/fechamento/exportar", { mes }, `fechamento_${mes.slice(0, 7)}.xlsx`).catch((e) => avisar(e.message, "erro"));

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Fechamento mensal {dados?.fechado && <Etiqueta tipo="neutra">fechado</Etiqueta>}</h1>
          <p className="subtitulo">
            Uma linha por profissional no mês, com veículo, hospedagem e dias de folga/férias calculados das movimentações. Em Medição por colaborador, veja por onde cada um passou no mês (ativos, folgas, férias, transferências).
          </p>
        </div>
        <div className="linha">
          <button className="botao" onClick={exportar} disabled={!dados?.linhas?.length}>⬇ Exportar Excel</button>
          {pode.editar && !bloqueado && <button className="botao botao-primario" onClick={gerar}>↻ Gerar / atualizar do mês</button>}
          {pode.admin && (dados?.fechado
            ? <button className="botao" onClick={reabrir}>Reabrir mês</button>
            : <button className="botao" onClick={fechar} disabled={!dados?.linhas?.length}>🔒 Fechar mês</button>)}
        </div>
      </header>

      <SeletorVisao visao={visao} aoMudar={setVisao} opcoes={VISOES} />
      <div className="filtros">
        <Campo rotulo="Mês">
          <input type="month" value={mes.slice(0, 7)} onChange={(e) => e.target.value && setMes(`${e.target.value}-01`)} />
        </Campo>
        <Campo rotulo="Buscar">
          <input type="search" placeholder="Profissional ou ativo…" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </Campo>
      </div>

      <Erro>{erro}</Erro>
      {carregando && !dados ? <Carregando /> : !dados?.linhas?.length ? (
        <Vazio>
          Ainda não há fechamento para {mesBR(mes)}.
          {pode.editar && <> Clique em <strong>Gerar / atualizar do mês</strong> para montar a partir do efetivo e das movimentações.</>}
        </Vazio>
      ) : visao === "dashboard" ? (
        <DashFechamento linhas={linhas} base={todasLinhas} opcoes={opcoes} />
      ) : visao === "medicao" ? (
        <Medicao linhas={linhas} mes={dados.mes} opcoes={opcoes} />
      ) : (
        <div className="tabela-caixa">
          <p className="chip-total">{linhas.length} profissional(is)</p>
          <table className="tabela">
            <thead>
              <tr>
                <th>Nº</th><th>Ativo</th><th>UF</th><th>Município</th><th>Coord.</th><th>Profissional</th><th>Status</th>
                <th>Início</th><th>Fim</th><th>Veículo</th><th>Hosp.</th><th title="Dias de folga / férias / afastado">Folga/Fér./Af.</th>
                <th>Observação</th>{pode.editar && !bloqueado && <th aria-label="Ações" />}
              </tr>
            </thead>
            <tbody>
              {linhas.map((l) => (
                <tr key={l.id}>
                  <td className="suave">{l.ativo_numero}</td>
                  <td>{l.ativo?.nome || "—"}</td><td>{l.uf}</td><td>{l.municipio}</td>
                  <td className="suave">{l.coordenador?.nome?.split(" ")[0] || "—"}</td>
                  <td className="forte">{l.colaborador.nome}</td>
                  <td><Etiqueta tipo={COR[l.status]}>{opcoes.status_fechamento[l.status]}</Etiqueta></td>
                  <td className="nowrap">{dataBR(l.inicio)}</td><td className="nowrap">{dataBR(l.fim)}</td>
                  <td title={opcoes.veiculos[l.veiculo]}>{l.veiculo || <span className="falta">—</span>}</td>
                  <td title={opcoes.hospedagens[l.hospedagem]}>{l.hospedagem || <span className="falta">—</span>}</td>
                  <td className="nowrap">{l.dias_folga} / {l.dias_ferias} / {l.dias_afastado}</td>
                  <td className="obs">{l.observacao}</td>
                  {pode.editar && !bloqueado && (
                    <td className="nowrap acoes-linha">
                      <button className="botao botao-pequeno" onClick={() => setEditando(l)}>Editar</button>
                      <button className="botao botao-pequeno botao-perigo" onClick={() => remover(l)}>×</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal titulo={editando ? `${editando.colaborador.nome} · ${mesBR(mes)}` : ""} aberto={Boolean(editando)}
        aoFechar={() => setEditando(null)} largura={760}>
        {editando && <FormLinha linha={editando} aoFechar={() => setEditando(null)} aoSalvar={() => { setEditando(null); recarregar(); }} />}
      </Modal>
    </section>
  );
}
