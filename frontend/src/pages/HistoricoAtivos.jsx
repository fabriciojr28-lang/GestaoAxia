import { useState } from "react";
import { baixar } from "../api";
import { Indicador } from "../components/Graficos";
import { Busca, Campo, Carregando, Erro, Etiqueta, Selecao, Vazio, avisar, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { dataBR, hojeISO, num } from "../util";

export const COR = {
  TRANSFERIDO: "#3b82f6", MOBILIZADO: "#16a34a", MOBILIZADO_OBRA: "#16a34a", RETORNO_FOLGA: "#16a34a",
  FOLGA: "#f59e0b", FERIAS: "#eab308", AFASTADO: "#f97316", DESMOBILIZADO: "#64748b", PENDENTE: "#94a3b8",
};
export const ETIQUETA = {
  TRANSFERIDO: "azul", MOBILIZADO: "verde", MOBILIZADO_OBRA: "verde", RETORNO_FOLGA: "verde",
  FOLGA: "amarela", FERIAS: "amarela", AFASTADO: "laranja", DESMOBILIZADO: "neutra", PENDENTE: "neutra",
};
export const LEGENDA = [["TRANSFERIDO", "Transferido"], ["MOBILIZADO", "Mobilizado"], ["FOLGA", "Folga/férias"],
  ["AFASTADO", "Afastado"], ["DESMOBILIZADO", "Até desmobilizar"]];

const dia = (iso) => Math.floor(new Date(`${iso}T00:00:00`).getTime() / 86400000);

/** Linha do tempo: um segmento por período, proporcional às datas. */
function LinhaDoTempo({ periodos }) {
  const hoje = hojeISO();
  const ini = Math.min(...periodos.map((p) => dia(p.inicio)));
  const fim = Math.max(...periodos.map((p) => dia(p.fim || hoje)));
  const total = Math.max(1, fim - ini + 1);
  return (
    <div className="linha-tempo" role="img" aria-label="Linha do tempo dos períodos">
      {periodos.map((p) => {
        const a = dia(p.inicio) - ini;
        const b = dia(p.fim || hoje) - ini + 1;
        return (
          <span key={p.id} className="linha-tempo-seg"
            style={{ left: `${(a / total) * 100}%`, width: `max(3px, ${((b - a) / total) * 100}%)`, background: COR[p.tipo] }}
            title={`${p.ativo} · ${p.situacao} · ${dataBR(p.inicio)} a ${p.fim ? dataBR(p.fim) : "hoje"} (${p.dias} dias)`} />
        );
      })}
    </div>
  );
}

function Cartao({ h, filtrado }) {
  const [aberto, setAberto] = useState(true);
  return (
    <div className="cartao historico-cartao">
      <button type="button" className="historico-topo" onClick={() => setAberto(!aberto)} aria-expanded={aberto}>
        <div>
          <strong>{h.colaborador}</strong>
          <span className="suave pequeno"> {h.funcao && `· ${h.funcao}`}</span>
          <div className="suave pequeno">
            Hoje: {h.situacao_hoje}{h.ativo_hoje && ` em ${h.ativo_hoje}`} · {h.coordenador || "sem coordenador"}
          </div>
        </div>
        <div className="historico-resumo">
          {h.dias_por_ativo.slice(0, 4).map((t) => (
            <span key={t.ativo} className="chip-ativo" title={`${t.dias_fora} dia(s) de folga/férias/afastamento${filtrado ? " no período" : ""}`}>
              {t.ativo} <strong>{num(t.dias_obra)}d</strong>
            </span>
          ))}
          <span className="suave">{aberto ? "▲" : "▼"}</span>
        </div>
      </button>
      <LinhaDoTempo periodos={h.periodos} />
      {aberto && (
        <table className="tabela tabela-compacta">
          <thead><tr><th>Ativo / obra</th><th>Situação</th><th>De</th><th>Até</th><th>Dias</th>{filtrado && <th>No período</th>}<th>Veio de</th><th>Observações</th></tr></thead>
          <tbody>
            {h.periodos.map((p) => (
              <tr key={p.id}>
                <td className="forte">{p.ativo || "—"}<div className="suave pequeno">{[p.uf, p.municipio].filter(Boolean).join(" · ")}</div></td>
                <td><Etiqueta tipo={ETIQUETA[p.tipo]}>{p.situacao}</Etiqueta></td>
                <td className="nowrap">{dataBR(p.inicio)}</td>
                <td className="nowrap">
                  {p.em_andamento ? <span className="texto-verde forte">em andamento</span>
                    : <span className={p.fim_deduzido ? "suave" : ""} title={p.fim_deduzido ? "Sem data fim na planilha: até o dia anterior ao próximo registro" : undefined}>
                      {dataBR(p.fim)}{p.fim_deduzido && " *"}</span>}
                </td>
                <td className="nowrap">{num(p.dias)}</td>
                {filtrado && <td className="nowrap forte">{num(p.dias_no_periodo)}</td>}
                <td className="suave">{p.origem || "—"}</td>
                <td className="obs">{p.observacoes}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** Visão "Por colaborador" da aba Movimentações: ativo e período em que cada um ficou. */
export default function HistoricoAtivos() {
  const { listas, pode, engenharia } = useApp();
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [q, setQ] = useState("");
  const [ativo, setAtivo] = useState("");
  const [coord, setCoord] = useState("");
  const [exportando, setExportando] = useState(false);
  const filtros = { de, ate, q, ativo_id: ativo, coordenador_id: coord, engenharia };
  const { dados, erro, carregando } = useDados("/movimentacoes/historico", filtros);
  const lista = dados || [];
  const periodos = lista.flatMap((h) => h.periodos);
  const emAndamento = periodos.filter((p) => p.em_andamento).length;
  const ativos = new Set(periodos.map((p) => p.ativo).filter(Boolean));
  const deduzidos = periodos.filter((p) => p.fim_deduzido).length;

  async function exportar() {
    setExportando(true);
    try {
      await baixar("/movimentacoes/historico/exportar", filtros, `historico_ativos_${hojeISO().replaceAll("-", "_")}.xlsx`);
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setExportando(false);
    }
  }

  return (
    <>
      <div className="filtros">
        <Campo rotulo="De"><input type="date" value={de} onChange={(e) => setDe(e.target.value)} /></Campo>
        <Campo rotulo="Até"><input type="date" value={ate} onChange={(e) => setAte(e.target.value)} /></Campo>
        <Campo rotulo="Colaborador"><input type="search" placeholder="Buscar por nome…" value={q} onChange={(e) => setQ(e.target.value)} /></Campo>
        <Campo rotulo="Ativo"><Busca valor={ativo} aoMudar={setAtivo} itens={listas.ativos} placeholder="Todos os ativos" /></Campo>
        {!pode.coordenador && (
          <Campo rotulo="Coordenador"><Selecao valor={coord} aoMudar={setCoord} opcoes={listas.coordenadores} vazio="Todos" /></Campo>
        )}
        <div className="espaco" />
        <button className="botao" onClick={exportar} disabled={exportando || !lista.length}
          title="Um período por linha (colaborador, ativo, de, até, dias) + dias de cada colaborador em cada ativo">
          {exportando ? "Gerando…" : "⬇ Exportar Excel"}
        </button>
      </div>

      <div className="indicadores">
        <Indicador rotulo="Colaboradores" valor={num(lista.length)} detalhe={de || ate ? "que estiveram em obra no período" : "com histórico"} />
        <Indicador rotulo="Períodos registrados" valor={num(periodos.length)} detalhe={deduzidos ? `${deduzidos} com fim deduzido (*)` : null} />
        <Indicador rotulo="Ativos envolvidos" valor={num(ativos.size)} />
        <Indicador rotulo="Em andamento hoje" valor={num(emAndamento)} destaque="verde" />
      </div>

      <div className="legenda-tempo suave pequeno">
        {LEGENDA.map(([t, r]) => <span key={t}><i style={{ background: COR[t] }} />{r}</span>)}
        <span>* sem data fim na planilha: considerado até o dia anterior ao próximo registro</span>
        {(de || ate) && <span>· “No período” e os totais por ativo contam só os dias dentro do filtro</span>}
      </div>

      <Erro>{erro}</Erro>
      {carregando && !dados ? <Carregando /> : !lista.length ? (
        <Vazio>Nenhum colaborador com período em ativo nesses filtros.</Vazio>
      ) : lista.map((h) => <Cartao key={h.colaborador_id} h={h} filtrado={Boolean(de || ate)} />)}
    </>
  );
}
