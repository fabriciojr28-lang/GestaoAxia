import { useState } from "react";
import { Link } from "react-router-dom";
import { Campo, Carregando, Erro, Etiqueta, Modal, PorTecnico, Selecao, Vazio, useDados } from "../components/ui";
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
  const todos = dados || [];
  const lista = foraDeUso ? todos : todos.filter((a) => a.em_uso);
  const ocultos = todos.length - todos.filter((a) => a.em_uso).length;
  const equipe = lista.reduce((s, a) => s + a.colaboradores, 0);
  const abertas = lista.reduce((s, a) => s + a.pendencias_abertas, 0);
  const efetivo = lista.reduce((s, a) => s + (a.efetivo || 0), 0);
  const semTecnico = lista.filter((a) => a.efetivo && !a.colaboradores).length;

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
            <div className="indicadores">
              <div className="indicador"><span className="indicador-rotulo">{foraDeUso ? "Ativos" : "Ativos em uso"}</span><span className="indicador-valor">{lista.length}</span></div>
              <div className="indicador"><span className="indicador-rotulo">Efetivo nas obras</span><span className="indicador-valor">{efetivo.toLocaleString("pt-BR")}</span>
                <span className="indicador-detalhe">trabalhadores, pela Matriz de ativos</span></div>
              <div className="indicador"><span className="indicador-rotulo">Técnicos SST mobilizados</span><span className="indicador-valor">{equipe}</span>
                {efetivo > 0 && equipe > 0 && <span className="indicador-detalhe">{Math.round(efetivo / equipe).toLocaleString("pt-BR")} trabalhadores por técnico</span>}</div>
              {semTecnico > 0 && (
                <div className="indicador indicador-vermelha"><span className="indicador-rotulo">Obras com efetivo e sem técnico</span>
                  <span className="indicador-valor">{semTecnico}</span><span className="indicador-detalhe">ninguém mobilizado no sistema</span></div>
              )}
              <div className={`indicador${abertas ? " indicador-laranja" : ""}`}><span className="indicador-rotulo">Pendências em aberto</span><span className="indicador-valor">{abertas}</span></div>
            </div>
            {ocultos > 0 && (
              <label className="check check-fora-uso">
                <input type="checkbox" checked={foraDeUso} onChange={(e) => setForaDeUso(e.target.checked)} />
                Mostrar também {ocultos} obra(s) fora de uso (finalizadas ou desativadas)
              </label>
            )}
            <div className="tabela-caixa">
              <table className="tabela tabela-painel">
                <thead><tr><th>Ativo</th><th>Local</th><th>Situação da obra</th><th>Energização prevista</th><th>Efetivo da obra</th><th>Técnicos SST</th><th>Por técnico</th><th>Pendências</th>{podeEditar && <th aria-label="Ações" />}</tr></thead>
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
                      <td>{a.efetivo ? a.efetivo.toLocaleString("pt-BR") : <span className="suave">—</span>}</td>
                      <td>{a.colaboradores}</td>
                      <td><PorTecnico efetivo={a.efetivo} tecnicos={a.colaboradores} /></td>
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
