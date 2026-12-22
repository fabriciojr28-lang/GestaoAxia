import { useMemo, useState } from "react";
import { Campo, Carregando, Erro, Etiqueta, Selecao, Vazio, useDados } from "../components/ui";
import { ConfirmarSaida, EscolherCoordenador, MARCAS, ModalProgramacao, diasEntre, useCoordenador } from "../components/Programacao";
import { useApp } from "../contexto";
import { dataBR, hojeISO } from "../util";

const TIPOS = ["FOLGA", "FERIAS"];
const emMeses = (n) => {
  const d = new Date();
  d.setMonth(d.getMonth() + n);
  return d.toLocaleDateString("sv-SE");
};

/** Folgas e férias programadas com antecedência para cada técnico; o coordenador alimenta. */
export default function FolgasFerias() {
  const { pode, opcoes } = useApp();
  const { coord, setCoord, params, escolhido, equipe } = useCoordenador("folgas");
  const [de, setDe] = useState(hojeISO);
  const [ate, setAte] = useState(() => emMeses(6));
  const [tecnico, setTecnico] = useState("");
  const [tipo, setTipo] = useState("");
  const [editando, setEditando] = useState(null);
  const [confirmando, setConfirmando] = useState(null);
  const progs = useDados(escolhido ? "/programacao" : "",
    { ...params, inicio: de || undefined, fim: ate || undefined, tipos: tipo || TIPOS.join(","), colaborador_id: tecnico || undefined },
    [coord, de, ate, tipo, tecnico]);
  const aguardando = useDados(escolhido ? "/programacao" : "", { ...params, aguardando: true }, [coord]);
  const recarregarTudo = () => { progs.recarregar(); aguardando.recarregar(); };
  const eq = equipe.dados || { tecnicos: [], ativos: [] };
  const lista = progs.dados || [];
  const hoje = hojeISO();
  const podeEditar = pode.lancar;

  const resumo = useMemo(() => {
    const dentro = (p) => diasEntre(p.data_inicio < de ? de : p.data_inicio, ate && p.data_fim > ate ? ate : p.data_fim);
    const folga = lista.filter((p) => p.tipo === "FOLGA").reduce((s, p) => s + dentro(p), 0);
    const ferias = lista.filter((p) => p.tipo === "FERIAS").reduce((s, p) => s + dentro(p), 0);
    const agora = lista.filter((p) => p.data_inicio <= hoje && p.data_fim >= hoje);
    const comFerias = new Set(lista.filter((p) => p.tipo === "FERIAS").map((p) => p.colaborador_id));
    const semFerias = eq.tecnicos.filter((t) => !comFerias.has(t.id));
    return { folga, ferias, agora, semFerias };
  }, [lista, de, ate, hoje, eq.tecnicos]);

  const confirmacao = (p) => (p.cobranca === "CONFIRMAR" ? <Etiqueta tipo="laranja">confirmar saída</Etiqueta>
    : p.cobranca === "ATUALIZAR" ? <Etiqueta tipo="vermelha">não saiu · atualizar</Etiqueta>
    : p.confirmacao === "CONFIRMADA" ? (
      <Etiqueta tipo="verde" titulo={[p.confirmado_por_nome, p.confirmacao_comentario,
        p.movimentacao_id ? "Lançada em Movimentações" : "Não lançada em Movimentações"].filter(Boolean).join(" · ")}>
        {p.movimentacao_id ? "saiu ✓ · em Movimentações" : "saiu ✓"}
      </Etiqueta>)
    : <span className="suave">—</span>);

  const situacao = (p) => (p.data_fim < hoje ? <Etiqueta tipo="neutra">concluída</Etiqueta>
    : p.data_inicio <= hoje ? <Etiqueta tipo="verde">em andamento</Etiqueta>
    : <Etiqueta tipo="azul">em {diasEntre(hoje, p.data_inicio) - 1} dia(s)</Etiqueta>);

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Folga / Férias</h1>
          <p className="subtitulo">
            Programação antecipada das folgas e férias de cada técnico da equipe.
          </p>
        </div>
      </header>

      <div className="filtros">
        <EscolherCoordenador coord={coord} setCoord={setCoord} />
        <Campo rotulo="De"><input type="date" value={de} onChange={(e) => setDe(e.target.value)} /></Campo>
        <Campo rotulo="Até"><input type="date" value={ate} min={de} onChange={(e) => setAte(e.target.value)} /></Campo>
        <Campo rotulo="Técnico"><Selecao valor={tecnico} aoMudar={setTecnico} opcoes={eq.tecnicos} vazio="Todos" /></Campo>
        <Campo rotulo="Tipo">
          <Selecao valor={tipo} aoMudar={setTipo} vazio="Folga e férias"
            opcoes={Object.fromEntries(TIPOS.map((k) => [k, opcoes.tipos_programacao[k]]))} />
        </Campo>
        <div className="espaco" />
        {podeEditar && escolhido && (
          <button className="botao botao-primario" disabled={!eq.tecnicos.length}
            onClick={() => setEditando({ colaborador_id: tecnico, tipo: tipo || "FOLGA", data_inicio: "", data_fim: "", observacoes: "" })}>
            + Programar folga / férias
          </button>
        )}
      </div>

      <Erro>{equipe.erro || progs.erro || aguardando.erro}</Erro>
      {escolhido && aguardando.dados?.length > 0 && (
        <div className="cartao cartao-alerta">
          <h3>Aguardando {pode.coordenador ? "sua " : ""}confirmação · {aguardando.dados.length}</h3>
          <p className="suave">Folgas e férias que já começaram: confirme se o técnico saiu mesmo. Se não saiu, informe a nova data.</p>
          <div className="lista-confirmar">
            {aguardando.dados.map((p) => (
              <div key={p.id} className="confirmar-item">
                <div>
                  <strong>{p.colaborador.nome}</strong>
                  <span className="suave"> · {opcoes.tipos_programacao[p.tipo]} de {dataBR(p.data_inicio)} a {dataBR(p.data_fim)}</span>
                  {p.cobranca === "ATUALIZAR" && <> <Etiqueta tipo="vermelha">não saiu · falta a nova data</Etiqueta></>}
                </div>
                {podeEditar && (p.cobranca === "ATUALIZAR"
                  ? <button className="botao botao-pequeno botao-primario" onClick={() => setEditando({ ...p })}>Atualizar data</button>
                  : <button className="botao botao-pequeno botao-primario" onClick={() => setConfirmando(p)}>Responder</button>)}
              </div>
            ))}
          </div>
        </div>
      )}
      {!escolhido ? <Vazio>Escolha um coordenador para ver as folgas e férias da equipe.</Vazio>
        : (progs.carregando && !progs.dados) || (equipe.carregando && !equipe.dados) ? <Carregando /> : (
          <>
            <div className="indicadores">
              <div className="indicador"><span className="indicador-rotulo">Programações no período</span><span className="indicador-valor">{lista.length}</span></div>
              <div className="indicador"><span className="indicador-rotulo">Dias de folga</span><span className="indicador-valor">{resumo.folga}</span></div>
              <div className="indicador"><span className="indicador-rotulo">Dias de férias</span><span className="indicador-valor">{resumo.ferias}</span></div>
              <div className={`indicador${resumo.agora.length ? " indicador-amarela" : ""}`}>
                <span className="indicador-rotulo">Fora hoje</span><span className="indicador-valor">{resumo.agora.length}</span>
                <span className="indicador-detalhe">de folga ou férias programada</span></div>
              {!tecnico && !tipo && (
                <div className="indicador" title={resumo.semFerias.map((t) => t.nome).join("\n")}>
                  <span className="indicador-rotulo">Técnicos sem férias programadas</span><span className="indicador-valor">{resumo.semFerias.length}</span>
                  <span className="indicador-detalhe">no período escolhido</span></div>
              )}
            </div>
            {!lista.length ? <Vazio>Nenhuma folga ou férias programada neste período.</Vazio> : (
              <div className="tabela-caixa">
                <p className="chip-total">{lista.length} programação(ões)</p>
                <table className="tabela">
                  <thead><tr><th>Técnico</th><th>Tipo</th><th>Início</th><th>Fim</th><th>Dias</th><th>Situação</th><th>Saída</th><th>Observações</th><th>Atualizado por</th>{podeEditar && <th aria-label="Ações" />}</tr></thead>
                  <tbody>
                    {lista.map((p) => (
                      <tr key={p.id}>
                        <td className="forte">{p.colaborador.nome}</td>
                        <td><Etiqueta tipo={(MARCAS[p.tipo] || MARCAS.OUTRO).cor}>{opcoes.tipos_programacao[p.tipo]}</Etiqueta></td>
                        <td className="nowrap">{dataBR(p.data_inicio)}</td>
                        <td className="nowrap">{dataBR(p.data_fim)}</td>
                        <td>{diasEntre(p.data_inicio, p.data_fim)}</td>
                        <td>{situacao(p)}</td>
                        <td>{confirmacao(p)}</td>
                        <td>{p.observacoes || <span className="suave">—</span>}</td>
                        <td className="suave">{p.atualizado_por_nome || "—"}</td>
                        {podeEditar && (
                          <td className="acoes-linha nowrap">
                            {p.cobranca === "CONFIRMAR" && <button className="botao botao-pequeno botao-primario" onClick={() => setConfirmando(p)}>Saiu?</button>}
                            <button className="botao botao-pequeno" onClick={() => setEditando({ ...p })}>Editar</button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}

      <ModalProgramacao editando={editando} aoFechar={() => setEditando(null)}
        titulo={editando?.id ? "Editar folga / férias" : "Programar folga / férias"}
        equipe={eq} coordenadorId={pode.coordenador ? null : coord} tipos={TIPOS}
        aoSalvar={() => { setEditando(null); recarregarTudo(); }} />
      {confirmando && <ConfirmarSaida prog={confirmando} aoFechar={() => setConfirmando(null)}
        aoSalvar={() => { setConfirmando(null); recarregarTudo(); }} />}
    </section>
  );
}
