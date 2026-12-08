import { useState } from "react";
import { Link } from "react-router-dom";
import { Campo, Carregando, Erro, Etiqueta, Selecao, Vazio, useDados } from "../components/ui";
import { useApp } from "../contexto";

const fmt = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString("pt-BR") : "");

/** Ativos de um coordenador: o login de coordenador vê só os seus; a equipe interna escolhe de quem. */
export default function MeusAtivos() {
  const { pode, usuario, listas, opcoes } = useApp();
  const [coord, setCoord] = useState("");
  const params = pode.coordenador ? undefined : { coordenador_id: coord || undefined };
  const { dados, erro, carregando } = useDados("/ativos/meus", params, [coord]);
  const lista = dados || [];
  const equipe = lista.reduce((s, a) => s + a.colaboradores, 0);
  const abertas = lista.reduce((s, a) => s + a.pendencias_abertas, 0);

  return (
    <section className="meus-ativos">
      <header className="pagina-topo">
        <div>
          <h1>{pode.coordenador ? "Meus ativos" : "Ativos por coordenador"}</h1>
          <p className="subtitulo">
            {pode.coordenador
              ? `Obras sob a coordenação de ${usuario.coordenador?.nome || "você"}, com a equipe mobilizada e as pendências em aberto.`
              : "Veja exatamente o que cada coordenador enxerga ao entrar com o próprio login."}
          </p>
        </div>
      </header>

      {!pode.coordenador && (
        <div className="filtros">
          <Campo rotulo="Coordenador">
            <Selecao valor={coord} aoMudar={setCoord} opcoes={listas.coordenadores} vazio="Selecione…" />
          </Campo>
        </div>
      )}

      <Erro>{erro}</Erro>
      {!pode.coordenador && !coord ? <Vazio>Escolha um coordenador.</Vazio>
        : carregando && !dados ? <Carregando />
        : !lista.length ? <Vazio>Nenhum ativo vinculado a este coordenador.</Vazio> : (
          <>
            <div className="indicadores">
              <div className="indicador"><span className="indicador-rotulo">Ativos</span><span className="indicador-valor">{lista.length}</span></div>
              <div className="indicador"><span className="indicador-rotulo">Colaboradores na equipe</span><span className="indicador-valor">{equipe}</span></div>
              <div className={`indicador${abertas ? " indicador-laranja" : ""}`}><span className="indicador-rotulo">Pendências em aberto</span><span className="indicador-valor">{abertas}</span></div>
            </div>
            <div className="tabela-caixa">
              <table className="tabela">
                <thead><tr><th>Ativo</th><th>Tipo</th><th>Local</th><th>Situação da obra</th><th>Início</th><th>Energização prevista</th><th>Equipe</th><th>Pendências</th></tr></thead>
                <tbody>
                  {lista.map((a) => (
                    <tr key={a.id}>
                      <td className="forte">{a.nome}{a.codigo && <span className="suave"> · {a.codigo}</span>}</td>
                      <td>{opcoes.tipos_engenharia?.[a.tipo_engenharia] || a.tipo_engenharia}</td>
                      <td>{[a.municipio, a.uf].filter(Boolean).join(" / ")}</td>
                      <td>{opcoes.situacoes_obra?.[a.situacao_obra] || a.situacao_obra}</td>
                      <td>{fmt(a.inicio_obra)}</td>
                      <td>{fmt(a.energizacao_prevista)}</td>
                      <td>{a.colaboradores}</td>
                      <td>{a.pendencias_abertas
                        ? <Link to="/pendencias"><Etiqueta tipo="vermelha">{a.pendencias_abertas} em aberto</Etiqueta></Link>
                        : <span className="suave">nenhuma</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
    </section>
  );
}
