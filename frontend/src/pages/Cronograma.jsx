import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Campo, Carregando, Erro, Modal, Selecao, Vazio, avisar, confirmar, useDados } from "../components/ui";
import { diasEntre, marcarAtivos, useCoordenador } from "../components/Programacao";
import { useApp } from "../contexto";
import { dataBR, hojeISO } from "../util";

const SEMANA = ["D", "S", "T", "Q", "Q", "S", "S"];
const NOMES_MES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
// o que não é visita: código curto e cor
const MARCAS = {
  ESCRITORIO: { codigo: "E", cor: "neutra" },
  DESLOCAMENTO: { codigo: "D", cor: "amarela" },
  TREINAMENTO: { codigo: "T", cor: "roxa" },
  FOLGA: { codigo: "F", cor: "verde" },
  FERIAS: { codigo: "FÉ", cor: "azul" },
  OUTRO: { codigo: "O", cor: "neutra" },
};
const COR_VISITA = "#4f46e5";

function diasDoMes(mes) {
  const [a, m] = mes.split("-").map(Number);
  const total = new Date(a, m, 0).getDate();
  return Array.from({ length: total }, (_, i) => {
    const d = new Date(a, m - 1, i + 1);
    return { iso: d.toLocaleDateString("sv-SE"), dia: i + 1, semana: d.getDay() };
  });
}

function mudarMes(mes, passo) {
  const [a, m] = mes.split("-").map(Number);
  return new Date(a, m - 1 + passo, 1).toLocaleDateString("sv-SE").slice(0, 7);
}

const fds = (d) => d.semana === 0 || d.semana === 6;
const NOMES_SEMANA = ["Domingo", "Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado"];

/** Segunda-feira da semana de uma data ISO. */
function segunda(iso) {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return d.toLocaleDateString("sv-SE");
}

function diasDaSemana(inicioISO) {
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(`${inicioISO}T00:00:00`);
    d.setDate(d.getDate() + i);
    return { iso: d.toLocaleDateString("sv-SE"), dia: d.getDate(), semana: d.getDay() };
  });
}

function mudarSemana(inicioISO, passo) {
  const d = new Date(`${inicioISO}T00:00:00`);
  d.setDate(d.getDate() + 7 * passo);
  return d.toLocaleDateString("sv-SE");
}

/** Dia a dia: { iso: { visitas: [itens], outro: item|null } } */
function porDia(itens, dias) {
  const mapa = new Map(dias.map((d) => [d.iso, { visitas: [], outro: null }]));
  itens.forEach((p) => dias.forEach((d) => {
    if (d.iso < p.data_inicio || d.iso > p.data_fim) return;
    const dia = mapa.get(d.iso);
    if (p.tipo === "VISITA") dia.visitas.push(p);
    else dia.outro = p;
  }));
  return mapa;
}

function CabecalhoDias({ dias, hoje, rotulo }) {
  return (
    <div className="crono-linha crono-cabecalho">
      <div className="crono-nome">{rotulo}</div>
      <div className="crono-dias">
        {dias.map((d) => (
          <div key={d.iso} className={`crono-dia-cab${fds(d) ? " fim-de-semana" : ""}${d.iso === hoje ? " hoje" : ""}`}>
            <span>{SEMANA[d.semana]}</span><strong>{d.dia}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}

function FormAgenda({ inicial, ativos, coordenadorId, aoFechar, aoSalvar }) {
  const { opcoes, pode } = useApp();
  // o coordenador informa só onde vai estar (visita aos ativos); folga, escritório etc. ficam com a equipe interna
  const tipos = pode.coordenador ? { VISITA: opcoes.tipos_agenda.VISITA } : opcoes.tipos_agenda;
  const [form, setForm] = useState(() => ({ observacoes: "", ...inicial, ativo_id: inicial.ativo_id ? String(inicial.ativo_id) : "" }));
  const [erro, setErro] = useState("");
  const muda = (c) => (v) => setForm((f) => ({ ...f, [c]: v }));
  const opcoesAtivo = [...ativos.values()].filter((a) => a.em_uso || String(a.id) === form.ativo_id);
  const executar = async (fn, msg) => {
    try {
      await fn();
      avisar(msg);
      aoSalvar();
    } catch (e) {
      setErro(e.message);
    }
  };
  const coord = coordenadorId ? Number(coordenadorId) : null;

  const salvar = (e) => {
    e.preventDefault();
    const corpo = { tipo: form.tipo, ativo_id: form.tipo === "VISITA" && form.ativo_id ? Number(form.ativo_id) : null,
      data_inicio: form.data_inicio, data_fim: form.data_fim, observacoes: form.observacoes, coordenador_id: coord };
    executar(() => (inicial.id ? api(`/agenda/${inicial.id}`, { method: "PUT", body: corpo })
      : api("/agenda", { method: "POST", body: corpo })), "Cronograma salvo.");
  };
  const limpar = () => {
    const ativo = inicial.linhaAtivo ? ativos.get(inicial.linhaAtivo) : null;
    if (!confirmar(`Tirar ${ativo ? `as visitas a ${ativo.nome}` : "tudo o que está programado"} de ${dataBR(form.data_inicio)} a ${dataBR(form.data_fim)}?`)) return;
    executar(() => api("/agenda/limpar", { method: "POST", body: { coordenador_id: coord, data_inicio: form.data_inicio,
      data_fim: form.data_fim, ativo_id: ativo?.id || null } }), "Período liberado.");
  };
  const excluir = () => confirmar("Excluir este item do cronograma?")
    && executar(() => api(`/agenda/${inicial.id}`, { method: "DELETE" }), "Item excluído.");

  return (
    <form onSubmit={salvar} className="grade-form">
      <Campo rotulo="O que está programado">
        <Selecao valor={form.tipo} aoMudar={muda("tipo")} opcoes={tipos} obrigatorio desabilitado={pode.coordenador} />
      </Campo>
      {form.tipo === "VISITA" ? (
        <Campo rotulo="Ativo a visitar"><Selecao valor={form.ativo_id} aoMudar={muda("ativo_id")} opcoes={opcoesAtivo} obrigatorio /></Campo>
      ) : <span />}
      <Campo rotulo="Início"><input type="date" value={form.data_inicio} required onChange={(e) => muda("data_inicio")(e.target.value)} /></Campo>
      <Campo rotulo="Fim" dica={form.data_inicio && form.data_fim >= form.data_inicio ? `${diasEntre(form.data_inicio, form.data_fim)} dia(s)` : undefined}>
        <input type="date" value={form.data_fim} min={form.data_inicio} required onChange={(e) => muda("data_fim")(e.target.value)} />
      </Campo>
      <Campo rotulo={form.tipo === "VISITA" ? "Objetivo da visita / observações" : "Observações"} largo>
        <textarea rows={2} value={form.observacoes} onChange={(e) => muda("observacoes")(e.target.value)} />
      </Campo>
      <p className="suave campo-largo">
        {form.tipo === "VISITA" ? "Pode haver visita a mais de um ativo no mesmo dia. Folga, férias e os outros tipos desses dias são substituídos."
          : "Ocupa o dia inteiro: o que já estiver programado nesses dias (inclusive visitas) é substituído."}
      </p>
      <Erro>{erro}</Erro>
      <div className="acoes campo-largo">
        {inicial.id && <button type="button" className="botao botao-perigo" onClick={excluir}>Excluir</button>}
        {!inicial.id && inicial.daGrade && <button type="button" className="botao" onClick={limpar}>Limpar período</button>}
        <div className="espaco" />
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">Salvar</button>
      </div>
    </form>
  );
}

/** Equipe interna, "Todos": o mês de cada coordenador numa linha. */
function VisaoGeral({ dias, hoje, itens, aoEscolher }) {
  const { listas, opcoes } = useApp();
  const coords = listas.coordenadores.filter((c) => c.em_atividade !== false);
  const porCoord = useMemo(() => {
    const g = new Map();
    itens.forEach((p) => g.set(p.coordenador_id, [...(g.get(p.coordenador_id) || []), p]));
    return new Map([...g].map(([k, l]) => [k, porDia(l, dias)]));
  }, [itens, dias]);
  return (
    <div className="cartao crono-cartao">
      <h3>Cronograma de visitas de todos os coordenadores <span className="suave">· clique no nome para ver e programar</span></h3>
      <div className="crono" style={{ "--dias": dias.length }}>
        <CabecalhoDias dias={dias} hoje={hoje} rotulo="Coordenador" />
        {coords.map((c) => {
          const mapa = porCoord.get(c.id);
          const visitas = mapa ? [...mapa.values()].filter((d) => d.visitas.length).length : 0;
          return (
            <div key={c.id} className="crono-linha">
              <button type="button" className="crono-nome crono-nome-botao" onClick={() => aoEscolher(String(c.id))}>
                <strong>{c.nome}</strong><small>{visitas ? `${visitas} dia(s) com visita` : "nada programado no mês"}</small>
              </button>
              <div className="crono-dias">
                {dias.map((d) => {
                  const dia = mapa?.get(d.iso);
                  const n = dia?.visitas.length || 0;
                  const outro = dia?.outro;
                  const mk = outro ? MARCAS[outro.tipo] || MARCAS.OUTRO : null;
                  const titulo = n ? dia.visitas.map((v) => v.ativo?.nome).join(", ") : outro ? opcoes.tipos_agenda[outro.tipo] : "sem programação";
                  return (
                    <div key={d.iso} title={`${c.nome} · ${dataBR(d.iso)} · ${titulo}`}
                      className={`crono-celula ${n ? "crono-obra" : mk ? `crono-${mk.cor}` : "crono-vazio"}${fds(d) ? " fim-de-semana" : ""}${d.iso === hoje ? " hoje" : ""}`}
                      style={n ? { background: COR_VISITA, color: "#fff", cursor: "default" } : { cursor: "default" }}>
                      <span className="crono-num">{d.dia}</span>
                      <span className="crono-cod">{n ? (n > 1 ? `${n}V` : "V") : mk?.codigo || ""}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
      <Legenda />
    </div>
  );
}

/** Equipe interna, semana: onde cada coordenador vai estar, dia a dia, com o nome do ativo. */
function VisaoSemana({ dias, hoje, itens, aoEscolher }) {
  const { listas, opcoes } = useApp();
  const coords = listas.coordenadores.filter((c) => c.em_atividade !== false);
  const porCoord = useMemo(() => {
    const g = new Map();
    itens.forEach((p) => g.set(p.coordenador_id, [...(g.get(p.coordenador_id) || []), p]));
    return new Map([...g].map(([k, l]) => [k, porDia(l, dias)]));
  }, [itens, dias]);
  return (
    <div className="tabela-caixa">
      <table className="tabela tabela-semana">
        <thead>
          <tr><th>Coordenador</th>{dias.map((d) => (
            <th key={d.iso} className={d.iso === hoje ? "hoje" : ""}>{NOMES_SEMANA[d.semana]} {dataBR(d.iso).slice(0, 5)}</th>
          ))}</tr>
        </thead>
        <tbody>
          {coords.map((c) => {
            const mapa = porCoord.get(c.id);
            return (
              <tr key={c.id}>
                <td className="forte"><button type="button" className="crono-nome-botao" onClick={() => aoEscolher(String(c.id))}>{c.nome}</button></td>
                {dias.map((d) => {
                  const dia = mapa?.get(d.iso);
                  if (dia?.visitas.length) {
                    return <td key={d.iso} className={d.iso === hoje ? "hoje" : ""}>{dia.visitas.map((v) => (
                      <span key={v.id} className="semana-visita" title={v.observacoes || undefined}>{v.ativo?.nome}</span>))}</td>;
                  }
                  const o = dia?.outro;
                  const mk = o ? MARCAS[o.tipo] || MARCAS.OUTRO : null;
                  return <td key={d.iso} className={d.iso === hoje ? "hoje" : ""}>{o
                    ? <span className={`semana-outro crono-${mk.cor}`} title={o.observacoes || undefined}>{opcoes.tipos_agenda[o.tipo]}</span>
                    : <span className="suave">—</span>}</td>;
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Legenda({ ativos }) {
  const { opcoes } = useApp();
  return (
    <div className="crono-legenda">
      {ativos ? [...ativos.values()].filter((a) => a.em_uso).map((a) => (
        <span key={a.id}><i style={{ background: a.tom }}>V</i>{a.nome}</span>
      )) : <span><i style={{ background: COR_VISITA }}>V</i>Visita (2V = dois ativos no dia)</span>}
      {Object.entries(MARCAS).map(([k, m]) => (
        <span key={k}><i className={`crono-${m.cor}`}>{m.codigo}</i>{opcoes.tipos_agenda[k]}</span>
      ))}
    </div>
  );
}

/** Cronograma de visitas: em que dias o coordenador visita cada ativo dele e onde estará nos outros dias. */
export default function Cronograma() {
  const { pode, opcoes, listas } = useApp();
  const { coord, setCoord, params, escolhido, equipe } = useCoordenador("cronograma-visitas");
  const [mes, setMes] = useState(() => hojeISO().slice(0, 7));
  const [escala, setEscala] = useState(() => localStorage.getItem("gestaoaxia.cronograma.escala") || "semana");
  const [inicioSemana, setInicioSemana] = useState(() => segunda(hojeISO()));
  const semanal = !pode.coordenador && !coord && escala === "semana";
  const dias = useMemo(() => (semanal ? diasDaSemana(inicioSemana) : diasDoMes(mes)), [semanal, inicioSemana, mes]);
  const inicio = dias[0].iso;
  const fim = dias[dias.length - 1].iso;
  const agenda = useDados("/agenda", { ...params, inicio, fim }, [coord, inicio, fim]);
  const [selecao, setSelecao] = useState(null); // { linha, de } esperando o segundo clique
  const [passando, setPassando] = useState(null);
  const [editando, setEditando] = useState(null);
  const hoje = hojeISO();
  const podeEditar = pode.lancar;

  useEffect(() => {
    const esc = (e) => e.key === "Escape" && setSelecao(null);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, []);

  const ativos = useMemo(() => marcarAtivos(equipe.dados?.ativos || []), [equipe.dados]);
  const itens = agenda.dados || [];
  const mapa = useMemo(() => porDia(escolhido ? itens : [], dias), [itens, dias, escolhido]);
  // linhas de ativo: em uso, ou com visita no mês
  const linhasAtivo = [...ativos.values()].filter((a) => a.em_uso || itens.some((p) => p.ativo_id === a.id));

  const resumo = useMemo(() => {
    const visitados = new Set(itens.filter((p) => p.tipo === "VISITA").map((p) => p.ativo_id));
    const emUso = [...ativos.values()].filter((a) => a.em_uso);
    const valores = [...mapa.values()];
    return {
      emUso: emUso.length,
      visitados: emUso.filter((a) => visitados.has(a.id)).length,
      semVisita: emUso.filter((a) => !visitados.has(a.id)),
      diasVisita: valores.filter((d) => d.visitas.length).length,
      diasFora: valores.filter((d) => d.outro && ["FOLGA", "FERIAS"].includes(d.outro.tipo)).length,
      vazios: valores.filter((d) => !d.visitas.length && !d.outro).length,
    };
  }, [itens, ativos, mapa]);

  function clicar(linha, d, item) {
    if (!podeEditar) return;
    if (selecao && selecao.linha === linha) {
      const [de, ate] = [selecao.de, d.iso].sort();
      setSelecao(null);
      if (item && de === ate) return setEditando({ ...item }); // dois cliques no mesmo dia programado: editar
      const ativo = linha === "agenda" ? null : Number(linha);
      return setEditando({ tipo: ativo ? "VISITA" : "", ativo_id: ativo, data_inicio: de, data_fim: ate,
        observacoes: "", daGrade: true, linhaAtivo: ativo });
    }
    setSelecao({ linha, de: d.iso });
  }

  const naSelecao = (linha, iso) => {
    if (!selecao || selecao.linha !== linha) return false;
    const ate = passando?.linha === linha ? passando.iso : selecao.de;
    const [a, b] = [selecao.de, ate].sort();
    return iso >= a && iso <= b;
  };

  const celula = (linha, d, conteudo) => {
    const sel = naSelecao(linha, d.iso);
    return (
      <button type="button" key={d.iso} disabled={!podeEditar}
        className={`crono-celula ${conteudo.classe}${fds(d) ? " fim-de-semana" : ""}${sel ? " selecionada" : ""}${d.iso === hoje ? " hoje" : ""}`}
        style={sel ? undefined : conteudo.estilo} title={conteudo.titulo}
        onMouseEnter={() => setPassando({ linha, iso: d.iso })} onClick={() => clicar(linha, d, conteudo.item)}>
        <span className="crono-num">{d.dia}</span>
        <span className="crono-cod">{conteudo.codigo}</span>
      </button>
    );
  };

  const [ano, numMes] = mes.split("-").map(Number);
  const nomeCoord = pode.coordenador ? equipe.dados?.coordenador?.nome
    : listas.coordenadores.find((c) => String(c.id) === coord)?.nome;

  return (
    <section className="cronograma">
      <header className="pagina-topo">
        <div>
          <h1>Cronograma de visitas</h1>
          <p className="subtitulo">
            {pode.coordenador ? "Informe em quais dias você vai estar em cada um dos seus ativos."
              : "Onde cada coordenador vai estar: em que dias visita cada um dos seus ativos e, nos outros dias, escritório, deslocamento, treinamento, folga ou férias."}
            {podeEditar && escolhido && " Clique no primeiro e no último dia na linha do ativo para programar a visita."}
          </p>
        </div>
      </header>

      <div className="filtros">
        {!pode.coordenador && (
          <Campo rotulo="Coordenador">
            <Selecao valor={coord} aoMudar={(v) => { setSelecao(null); setCoord(v); }} opcoes={listas.coordenadores} vazio="Todos os coordenadores" />
          </Campo>
        )}
        {!pode.coordenador && !coord && (
          <Campo rotulo="Ver">
            <div className="abas" role="tablist">
              {[["semana", "Semana"], ["mes", "Mês"]].map(([k, r]) => (
                <button key={k} type="button" role="tab" aria-selected={escala === k} className={escala === k ? "ativa" : ""}
                  onClick={() => { localStorage.setItem("gestaoaxia.cronograma.escala", k); setEscala(k); }}>{r}</button>
              ))}
            </div>
          </Campo>
        )}
        {semanal ? (
          <Campo rotulo="Semana">
            <div className="crono-mes">
              <button type="button" className="botao botao-pequeno" onClick={() => setInicioSemana(mudarSemana(inicioSemana, -1))} aria-label="Semana anterior">‹</button>
              <span className="crono-semana-rotulo">{dataBR(dias[0].iso).slice(0, 5)} a {dataBR(dias[6].iso)}</span>
              <button type="button" className="botao botao-pequeno" onClick={() => setInicioSemana(mudarSemana(inicioSemana, 1))} aria-label="Próxima semana">›</button>
              <button type="button" className="botao botao-pequeno" onClick={() => setInicioSemana(segunda(hojeISO()))}>Hoje</button>
            </div>
          </Campo>
        ) : (
        <Campo rotulo="Mês">
          <div className="crono-mes">
            <button type="button" className="botao botao-pequeno" onClick={() => setMes(mudarMes(mes, -1))} aria-label="Mês anterior">‹</button>
            <input type="month" value={mes} onChange={(e) => e.target.value && setMes(e.target.value)} />
            <button type="button" className="botao botao-pequeno" onClick={() => setMes(mudarMes(mes, 1))} aria-label="Próximo mês">›</button>
          </div>
        </Campo>
        )}
        <div className="espaco" />
        {podeEditar && escolhido && (
          <button className="botao botao-primario" disabled={!ativos.size}
            onClick={() => setEditando({ tipo: "VISITA", ativo_id: "", data_inicio: inicio, data_fim: inicio, observacoes: "" })}>
            + Programar
          </button>
        )}
      </div>

      <Erro>{equipe.erro || agenda.erro}</Erro>
      {agenda.carregando && !agenda.dados ? <Carregando />
        : !escolhido && semanal ? <VisaoSemana dias={dias} hoje={hoje} itens={itens} aoEscolher={setCoord} />
        : !escolhido ? <VisaoGeral dias={dias} hoje={hoje} itens={itens} aoEscolher={setCoord} />
        : equipe.carregando && !equipe.dados ? <Carregando />
        : !ativos.size ? <Vazio>Nenhum ativo ligado a {nomeCoord || "este coordenador"}.</Vazio> : (
          <>
            <div className="indicadores">
              <div className="indicador"><span className="indicador-rotulo">Ativos em uso</span><span className="indicador-valor">{resumo.emUso}</span></div>
              <div className={`indicador${resumo.semVisita.length ? " indicador-laranja" : " indicador-verde"}`}
                title={resumo.semVisita.map((a) => a.nome).join("\n")}>
                <span className="indicador-rotulo">Ativos com visita no mês</span><span className="indicador-valor">{resumo.visitados}</span>
                <span className="indicador-detalhe">{resumo.semVisita.length ? `${resumo.semVisita.length} sem visita programada` : "todos com visita"}</span></div>
              <div className="indicador"><span className="indicador-rotulo">Dias com visita</span><span className="indicador-valor">{resumo.diasVisita}</span></div>
              <div className="indicador"><span className="indicador-rotulo">Folga / férias</span><span className="indicador-valor">{resumo.diasFora}</span>
                <span className="indicador-detalhe">dia(s) no mês</span></div>
              <div className={`indicador${resumo.vazios ? " indicador-amarela" : ""}`}><span className="indicador-rotulo">Dias sem programação</span>
                <span className="indicador-valor">{resumo.vazios}</span></div>
            </div>

            <div className="cartao crono-cartao">
              <h3>{nomeCoord ? `${nomeCoord} · ` : ""}{NOMES_MES[numMes - 1]} de {ano}
                {selecao && <span className="crono-dica"> · agora clique no último dia (Esc cancela)</span>}</h3>
              <div className="crono" style={{ "--dias": dias.length }}>
                <CabecalhoDias dias={dias} hoje={hoje} rotulo="Ativo" />
                {!pode.coordenador && <div className="crono-linha crono-linha-agenda">
                  <div className="crono-nome"><strong>Agenda</strong><small>folga, férias, escritório, deslocamento…</small></div>
                  <div className="crono-dias" onMouseLeave={() => setPassando(null)}>
                    {dias.map((d) => {
                      const dia = mapa.get(d.iso);
                      const o = dia.outro;
                      const mk = o ? MARCAS[o.tipo] || MARCAS.OUTRO : null;
                      const n = dia.visitas.length;
                      return celula("agenda", d, {
                        item: o, classe: mk ? `crono-${mk.cor}` : n ? "crono-com-visita" : "crono-vazio", codigo: mk?.codigo || (n ? `${n}V` : ""),
                        titulo: `${dataBR(d.iso)} · ${o ? opcoes.tipos_agenda[o.tipo] + (o.observacoes ? ` · ${o.observacoes}` : "")
                          : n ? `visita: ${dia.visitas.map((v) => v.ativo?.nome).join(", ")}` : "sem programação"}`,
                      });
                    })}
                  </div>
                </div>}
                {linhasAtivo.map((a) => (
                  <div key={a.id} className={`crono-linha${a.em_uso ? "" : " crono-fora"}`}>
                    <div className="crono-nome" title={a.nome}>
                      <strong><i className="crono-bolinha" style={{ background: a.tom }} />{a.nome}</strong>
                      <small>{[a.municipio, a.uf].filter(Boolean).join(" / ") || (a.em_uso ? "" : "fora de uso")}</small>
                    </div>
                    <div className="crono-dias" onMouseLeave={() => setPassando(null)}>
                      {dias.map((d) => {
                        const dia = mapa.get(d.iso);
                        const v = dia.visitas.find((x) => x.ativo_id === a.id);
                        const o = dia.outro;
                        return celula(String(a.id), d, v
                          ? { item: v, classe: "crono-obra", estilo: { background: a.tom, color: "#fff" }, codigo: "V",
                              titulo: `${a.nome} · ${dataBR(d.iso)} · visita${v.observacoes ? ` · ${v.observacoes}` : ""}` }
                          : { classe: o ? "crono-indisponivel" : "crono-vazio", codigo: o ? (MARCAS[o.tipo] || MARCAS.OUTRO).codigo : "",
                              titulo: `${a.nome} · ${dataBR(d.iso)} · ${o ? opcoes.tipos_agenda[o.tipo] : "sem visita"}` });
                      })}
                    </div>
                  </div>
                ))}
              </div>
              <Legenda ativos={ativos} />
            </div>

            <div className="cartao">
              <h3>Visitas por ativo no mês</h3>
              <table className="tabela tabela-compacta">
                <thead><tr><th>Ativo</th><th>Dias de visita</th><th>Datas</th></tr></thead>
                <tbody>
                  {linhasAtivo.map((a) => {
                    const datas = dias.filter((d) => mapa.get(d.iso).visitas.some((x) => x.ativo_id === a.id));
                    return (
                      <tr key={a.id}>
                        <td className="forte">{a.nome}</td>
                        <td>{datas.length || <span className="falta">nenhuma</span>}</td>
                        <td className="suave">{datas.map((d) => String(d.dia).padStart(2, "0")).join(", ")}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}

      <Modal titulo={editando?.id ? "Editar cronograma" : "Programar no cronograma"} aberto={Boolean(editando)}
        aoFechar={() => setEditando(null)} largura={600}>
        {editando && <FormAgenda inicial={editando} ativos={ativos} coordenadorId={pode.coordenador ? null : coord}
          aoFechar={() => setEditando(null)} aoSalvar={() => { setEditando(null); agenda.recarregar(); }} />}
      </Modal>
    </section>
  );
}
