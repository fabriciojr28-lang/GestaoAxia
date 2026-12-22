import { useState } from "react";
import { Link } from "react-router-dom";
import { Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, useDados } from "../components/ui";
import { SeletorVisao, useVisao } from "../components/Graficos";
import { DashAtivos } from "../components/Dashboards";
import { useApp } from "../contexto";
import { FormAtivo } from "./Cadastros";

const fmt = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString("pt-BR") : "");

/** Ativos de um coordenador: o login de coordenador vê só os seus; a equipe interna escolhe de quem. */
export default function MeusAtivos() {
  const { pode, usuario, listas, opcoes, recarregarListas } = useApp();
  const [coord, setCoord] = useState("");
  const [editando, setEditando] = useState(null);
  const podeEditar = pode.editar || pode.coordenador;
  const params = pode.coordenador ? undefined : { coordenador_id: coord || undefined };
  const { dados, erro, carregando, recarregar } = useDados("/ativos/meus", params, [coord]);
  const [foraDeUso, setForaDeUso] = useState(false);
  const [visao, setVisao] = useVisao("meus-ativos", "dashboard");
  const todos = dados || [];
  const lista = foraDeUso ? todos : todos.filter((a) => a.em_uso);
  const ocultos = todos.length - todos.filter((a) => a.em_uso).length;
  const tecnicos = Object.fromEntries(todos.map((a) => [a.id, a.colaboradores]));

  return (
    <section className="meus-ativos">
      <header className="pagina-topo">
        <div>
          <h1>{pode.coordenador ? "Meus ativos" : "Ativos por coordenador"}</h1>
          <p className="subtitulo">
            {pode.coordenador
              ? `Obras sob a coordenação de ${usuario.coordenador?.nome || "você"}. Atualize a situação, datas e contatos de cada obra direto aqui.`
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
            <SeletorVisao visao={visao} aoMudar={setVisao} />
            {ocultos > 0 && (
              <label className="check check-fora-uso">
                <input type="checkbox" checked={foraDeUso} onChange={(e) => setForaDeUso(e.target.checked)} />
                Mostrar também {ocultos} obra(s) fora de uso (finalizadas ou desativadas)
              </label>
            )}
            {visao === "dashboard" ? <DashAtivos ativos={lista} tecnicos={tecnicos} opcoes={opcoes} /> : (
            <div className="tabela-caixa">
              <p className="chip-total">{lista.length} ativo(s)</p>
              <table className="tabela tabela-painel">
                <thead><tr><th>Ativo</th><th>Local</th><th>Situação da obra</th><th>Energização prevista</th><th>Finalização da obra</th><th>Efetivo da obra</th><th>Técnicos SST</th><th>Pendências</th>{podeEditar && <th aria-label="Ações" />}</tr></thead>
                <tbody>
                  {lista.map((a) => (
                    <tr key={a.id}>
                      <td className="forte">{a.nome}{a.numero_contrato
                          ? <span className="suave"> · Contrato {a.numero_contrato}</span>
                          : <span className="suave"> · sem nº de contrato</span>}
                        {!a.em_uso && <> <Etiqueta tipo="neutra">fora de uso</Etiqueta></>}</td>
                      <td>{[a.municipio, a.uf].filter(Boolean).join(" / ")}</td>
                      <td>{opcoes.situacoes_obra?.[a.situacao_obra] || a.situacao_obra}</td>
                      <td>{fmt(a.energizacao_prevista)}</td>
                      <td>{fmt(a.finalizacao_obra)}</td>
                      <td>{a.efetivo ? a.efetivo.toLocaleString("pt-BR") : <span className="suave">—</span>}</td>
                      <td>{a.colaboradores}</td>
                      <td>{a.pendencias_abertas
                        ? <Link to="/pendencias"><Etiqueta tipo="vermelha">{a.pendencias_abertas} em aberto</Etiqueta></Link>
                        : <span className="suave">nenhuma</span>}</td>
                      {podeEditar && (
                        <td className="acoes-linha">
                          <button className="botao botao-pequeno" onClick={() => setEditando(a)}>Editar</button>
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
      <Modal titulo={editando ? `Editar ${editando.nome}` : ""} aberto={Boolean(editando)} aoFechar={() => setEditando(null)} largura={860}>
        {editando && (
          <FormAtivo inicial={editando} restrito={pode.coordenador} aoFechar={() => setEditando(null)}
            aoSalvar={() => { setEditando(null); recarregar(); recarregarListas(); }} />
        )}
      </Modal>
    </section>
  );
}
