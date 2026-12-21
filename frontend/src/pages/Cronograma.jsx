import { useEffect, useMemo, useState } from "react";
import { Campo, Carregando, Erro, Vazio, useDados } from "../components/ui";
import { EscolherCoordenador, MARCAS, ModalProgramacao, marcarAtivos, useCoordenador } from "../components/Programacao";
import { useApp } from "../contexto";
import { dataBR, hojeISO } from "../util";

const SEMANA = ["D", "S", "T", "Q", "Q", "S", "S"];
const NOMES_MES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];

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
  const d = new Date(a, m - 1 + passo, 1);
  return d.toLocaleDateString("sv-SE").slice(0, 7);
}

/** Cronograma do mês: uma linha por técnico, um quadradinho por dia (obra, folga, férias...). */
export default function Cronograma() {
  const { pode, opcoes } = useApp();
  const { coord, setCoord, params, escolhido, equipe } = useCoordenador("cronograma");
  const [mes, setMes] = useState(() => hojeISO().slice(0, 7));
  const dias = useMemo(() => diasDoMes(mes), [mes]);
  const inicio = dias[0].iso;
  const fim = dias[dias.length - 1].iso;
  const progs = useDados(escolhido ? "/programacao" : "", { ...params, inicio, fim }, [coord, mes]);
  const [selecao, setSelecao] = useState(null); // { colaborador_id, de } esperando o segundo clique
  const [passando, setPassando] = useState(null);
  const [editando, setEditando] = useState(null);
  const hoje = hojeISO();
  const podeEditar = pode.lancar;

  useEffect(() => {
    const esc = (e) => e.key === "Escape" && setSelecao(null);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, []);

  const eq = equipe.dados || { tecnicos: [], ativos: [] };
  const ativos = useMemo(() => marcarAtivos(eq.ativos), [eq.ativos]);
  const lista = progs.dados || [];

  // linhas: a equipe de hoje + quem tem programação do coordenador no mês (ex.: transferido depois)
  const tecnicos = useMemo(() => {
    const mapa = new Map(eq.tecnicos.map((t) => [t.id, t]));
    lista.forEach((p) => { if (!mapa.has(p.colaborador_id)) mapa.set(p.colaborador_id, { id: p.colaborador_id, nome: p.colaborador.nome, fora: true }); });
    return [...mapa.values()].sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
  }, [eq.tecnicos, lista]);

  // dia a dia de cada técnico
  const grade = useMemo(() => {
    const g = new Map();
    lista.forEach((p) => {
      const linha = g.get(p.colaborador_id) || new Map();
      dias.forEach((d) => { if (d.iso >= p.data_inicio && d.iso <= p.data_fim) linha.set(d.iso, p); });
      g.set(p.colaborador_id, linha);
    });
    return g;
  }, [lista, dias]);

  const marca = (p) => {
    if (!p) return null;
    if (p.tipo === "OBRA") {
      const a = ativos.get(p.ativo_id);
      return { codigo: a?.codigo || "OB", estilo: { background: a?.tom || "#475569", color: "#fff" }, classe: "crono-obra",
        titulo: `${p.ativo?.nome || "Obra"}` };
    }
    const m = MARCAS[p.tipo] || MARCAS.OUTRO;
    return { codigo: m.codigo, classe: `crono-${m.cor}`, titulo: opcoes.tipos_programacao[p.tipo] };
  };

  function clicar(tecnico, d, p) {
    if (!podeEditar || tecnico.fora) return;
    if (selecao && selecao.colaborador_id === tecnico.id) {
      const [de, ate] = [selecao.de, d.iso].sort();
      setSelecao(null);
      const unico = p && de === ate;
      setEditando(unico
        ? { colaborador_id: tecnico.id, tipo: p.tipo, ativo_id: p.ativo_id, data_inicio: de, data_fim: ate, observacoes: p.observacoes }
        : { colaborador_id: tecnico.id, tipo: "", data_inicio: de, data_fim: ate, observacoes: "" });
      return;
    }
    setSelecao({ colaborador_id: tecnico.id, de: d.iso });
  }

  const naSelecao = (tecnicoId, iso) => {
    if (!selecao || selecao.colaborador_id !== tecnicoId) return false;
    const ate = passando?.colaborador_id === tecnicoId ? passando.iso : selecao.de;
    const [a, b] = [selecao.de, ate].sort();
    return iso >= a && iso <= b;
  };

  // técnicos programados em cada obra, dia a dia
  const porAtivo = useMemo(() => {
    const cont = new Map();
    grade.forEach((linha) => linha.forEach((p, iso) => {
      if (p.tipo !== "OBRA" || !p.ativo_id) return;
      const c = cont.get(p.ativo_id) || new Map();
      c.set(iso, (c.get(iso) || 0) + 1);
      cont.set(p.ativo_id, c);
    }));
    return cont;
  }, [grade]);

  // resumo do mês
  const resumo = useMemo(() => {
    const r = { programados: 0, vazios: 0, folga: 0, ferias: 0 };
    tecnicos.filter((t) => !t.fora).forEach((t) => {
      const linha = grade.get(t.id);
      const n = linha ? linha.size : 0;
      if (n === dias.length) r.programados += 1;
      r.vazios += dias.length - n;
      linha?.forEach((p) => { if (p.tipo === "FOLGA") r.folga += 1; if (p.tipo === "FERIAS") r.ferias += 1; });
    });
    return r;
  }, [tecnicos, grade, dias]);

  const [ano, numMes] = mes.split("-").map(Number);
  const colunas = { "--dias": dias.length };
  const coordenadorId = pode.coordenador ? null : coord;

  return (
    <section className="cronograma">
      <header className="pagina-topo">
        <div>
          <h1>Cronograma</h1>
          <p className="subtitulo">
            Programação do mês de cada técnico: em qual obra vai estar, folga, férias, treinamento ou deslocamento.
            {podeEditar && " Clique no primeiro e no último dia do período na linha do técnico para programar."}
          </p>
        </div>
      </header>

      <div className="filtros">
        <EscolherCoordenador coord={coord} setCoord={setCoord} />
        <Campo rotulo="Mês">
          <div className="crono-mes">
            <button type="button" className="botao botao-pequeno" onClick={() => setMes(mudarMes(mes, -1))} aria-label="Mês anterior">‹</button>
            <input type="month" value={mes} onChange={(e) => e.target.value && setMes(e.target.value)} />
            <button type="button" className="botao botao-pequeno" onClick={() => setMes(mudarMes(mes, 1))} aria-label="Próximo mês">›</button>
          </div>
        </Campo>
        <div className="espaco" />
        {podeEditar && escolhido && (
          <button className="botao botao-primario" disabled={!eq.tecnicos.length}
            onClick={() => setEditando({ colaborador_id: "", tipo: "", data_inicio: inicio, data_fim: fim, observacoes: "", livre: true })}>
            + Programar período
          </button>
        )}
      </div>

      <Erro>{equipe.erro || progs.erro}</Erro>
      {!escolhido ? <Vazio>Escolha um coordenador para ver o cronograma da equipe.</Vazio>
        : (equipe.carregando && !equipe.dados) || (progs.carregando && !progs.dados) ? <Carregando />
        : !tecnicos.length ? <Vazio>Nenhum técnico na equipe deste coordenador.</Vazio> : (
          <>
            <div className="indicadores">
              <div className="indicador"><span className="indicador-rotulo">Técnicos na equipe</span><span className="indicador-valor">{eq.tecnicos.length}</span></div>
              <div className={`indicador${resumo.programados < eq.tecnicos.length ? " indicador-laranja" : " indicador-verde"}`}>
                <span className="indicador-rotulo">Com o mês todo programado</span><span className="indicador-valor">{resumo.programados}</span>
                <span className="indicador-detalhe">{resumo.vazios} dia(s) sem programação na equipe</span></div>
              <div className="indicador"><span className="indicador-rotulo">Dias de folga</span><span className="indicador-valor">{resumo.folga}</span></div>
              <div className="indicador"><span className="indicador-rotulo">Dias de férias</span><span className="indicador-valor">{resumo.ferias}</span></div>
            </div>

            <div className="cartao crono-cartao">
              <h3>{NOMES_MES[numMes - 1]} de {ano}{selecao && <span className="crono-dica"> · agora clique no último dia do período (Esc cancela)</span>}</h3>
              <div className="crono" style={colunas}>
                <div className="crono-linha crono-cabecalho">
                  <div className="crono-nome">Técnico</div>
                  <div className="crono-dias">
                    {dias.map((d) => (
                      <div key={d.iso} className={`crono-dia-cab${d.semana === 0 || d.semana === 6 ? " fim-de-semana" : ""}${d.iso === hoje ? " hoje" : ""}`}>
                        <span>{SEMANA[d.semana]}</span><strong>{d.dia}</strong>
                      </div>
                    ))}
                  </div>
                </div>
                {tecnicos.map((t) => {
                  const linha = grade.get(t.id);
                  return (
                    <div key={t.id} className={`crono-linha${t.fora ? " crono-fora" : ""}`}>
                      <div className="crono-nome" title={t.fora ? "Não está mais na equipe" : t.ativo_atual ? `Hoje em ${t.ativo_atual.nome}` : ""}>
                        <strong>{t.nome}</strong>
                        <small>{t.fora ? "fora da equipe" : t.ativo_atual?.nome || t.funcao || ""}</small>
                      </div>
                      <div className="crono-dias" onMouseLeave={() => setPassando(null)}>
                        {dias.map((d) => {
                          const p = linha?.get(d.iso);
                          const mk = marca(p);
                          const sel = naSelecao(t.id, d.iso);
                          return (
                            <button type="button" key={d.iso}
                              className={`crono-celula ${mk?.classe || "crono-vazio"}${d.semana === 0 || d.semana === 6 ? " fim-de-semana" : ""}${sel ? " selecionada" : ""}${d.iso === hoje ? " hoje" : ""}`}
                              style={mk?.estilo} disabled={!podeEditar || t.fora}
                              title={`${t.nome} · ${dataBR(d.iso)}${mk ? ` · ${mk.titulo}` : " · sem programação"}${p?.observacoes ? ` · ${p.observacoes}` : ""}`}
                              onMouseEnter={() => setPassando({ colaborador_id: t.id, iso: d.iso })}
                              onClick={() => clicar(t, d, p)}>
                              <span className="crono-num">{d.dia}</span>
                              <span className="crono-cod">{mk?.codigo || ""}</span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="crono-legenda">
                {[...ativos.values()].filter((a) => a.em_uso || porAtivo.has(a.id)).map((a) => (
                  <span key={a.id}><i style={{ background: a.tom }}>{a.codigo}</i>{a.nome}</span>
                ))}
                {Object.entries(MARCAS).map(([k, m]) => (
                  <span key={k}><i className={`crono-${m.cor}`}>{m.codigo}</i>{opcoes.tipos_programacao[k]}</span>
                ))}
              </div>
            </div>

            <div className="cartao crono-cartao">
              <h3>Técnicos programados por obra, dia a dia</h3>
              {!ativos.size ? <p className="suave">Nenhum ativo ligado a este coordenador.</p> : (
                <div className="crono" style={colunas}>
                  {[...ativos.values()].filter((a) => a.em_uso || porAtivo.has(a.id)).map((a) => {
                    const cont = porAtivo.get(a.id);
                    return (
                      <div key={a.id} className="crono-linha">
                        <div className="crono-nome">
                          <strong><i className="crono-bolinha" style={{ background: a.tom }} />{a.codigo} · {a.nome}</strong>
                          <small>{[a.municipio, a.uf].filter(Boolean).join(" / ")}</small>
                        </div>
                        <div className="crono-dias">
                          {dias.map((d) => {
                            const n = cont?.get(d.iso) || 0;
                            return (
                              <div key={d.iso} className={`crono-celula crono-contagem${n ? "" : " crono-zero"}${d.semana === 0 || d.semana === 6 ? " fim-de-semana" : ""}`}
                                title={`${a.nome} · ${dataBR(d.iso)} · ${n} técnico(s) programado(s)`}>
                                <span className="crono-num">{d.dia}</span>
                                <span className="crono-cod">{n || "–"}</span>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </>
        )}

      <ModalProgramacao editando={editando} aoFechar={() => setEditando(null)}
        titulo={editando?.livre ? "Programar período" : `Programar ${tecnicos.find((t) => t.id === editando?.colaborador_id)?.nome || ""}`}
        equipe={eq} coordenadorId={coordenadorId} fixarTecnico={!editando?.livre}
        aoSalvar={() => { setEditando(null); progs.recarregar(); }} />
    </section>
  );
}
