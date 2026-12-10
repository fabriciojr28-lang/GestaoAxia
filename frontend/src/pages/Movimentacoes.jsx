import { useMemo, useState } from "react";
import { api, baixar } from "../api";
import { PainelImportacao } from "../components/Importar";
import {
  Busca, Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, confirmar, limparVazios, useDados,
} from "../components/ui";
import { useApp } from "../contexto";
import { SeletorVisao, useVisao } from "../components/Graficos";
import { DashMovimentacoes } from "../components/Dashboards";
import HistoricoAtivos from "./HistoricoAtivos";
import { dataBR, hojeISO, mesAtualISO, mesBR } from "../util";

const COR_TIPO = {
  MOBILIZADO: "verde", MOBILIZADO_OBRA: "verde", RETORNO_FOLGA: "verde", TRANSFERIDO: "azul",
  FOLGA: "amarela", FERIAS: "amarela", AFASTADO: "laranja", DESMOBILIZADO: "vermelha", PENDENTE: "neutra",
};

const VAZIO = {
  colaborador_id: "", tipo: "", ativo_id: "", ativo_origem_id: "", coordenador_id: "", data_inicio: hojeISO(), data_fim: "",
  observacoes: "",
};

/** "Saiu de → Foi para": transferência/mobilização mostra a origem; desmobilização, de onde saiu. */
function DePara({ m, opcoes }) {
  const destino = m.ativo?.nome;
  if (opcoes.tipos_com_destino.includes(m.tipo) || m.tipo === "RETORNO_FOLGA") {
    const mesmo = m.ativo_origem && m.ativo_origem.id === m.ativo?.id;
    return (
      <div className="de-para">
        {m.ativo_origem ? <span>{m.ativo_origem.nome}</span>
          : m.tipo === "TRANSFERIDO"
            ? <span className="suave" title="Primeiro registro da pessoa na planilha: sem ativo anterior. Informe em Editar.">origem não informada</span>
            : <span className="suave" title="Sem ativo anterior registrado: primeira obra da pessoa">1ª mobilização</span>}
        <span><span className="seta" aria-label="para">→</span> <strong>{destino || "—"}</strong>
          {mesmo && <span className="suave pequeno"> (mesmo ativo)</span>}</span>
      </div>
    );
  }
  if (m.tipo === "DESMOBILIZADO") {
    return <div className="de-para"><span>{destino || "—"}</span><span><span className="seta">→</span> <span className="suave">saiu da empresa</span></span></div>;
  }
  return <span>{destino ? <>{destino} <span className="suave pequeno">(base)</span></> : "—"}</span>;
}

function FormMovimentacao({ inicial, colaboradores, aoSalvar, aoFechar }) {
  const { opcoes, listas, pode } = useApp();
  const [form, setForm] = useState(inicial);
  const [erro, setErro] = useState("");
  const [salvando, setSalvando] = useState(false);
  const muda = (campo) => (v) => setForm((f) => ({ ...f, [campo]: v }));

  const comPeriodo = opcoes.tipos_com_periodo.includes(form.tipo);
  const comDestino = opcoes.tipos_com_destino.includes(form.tipo);
  const colab = colaboradores.find((c) => String(c.id) === String(form.colaborador_id));
  const ativo = listas.ativos.find((a) => String(a.id) === String(form.ativo_id));
  const coordColab = colab ? (colab.coordenador_id ?? colab.coordenador?.id ?? null) : null;
  // coordenador levando alguém para obra de outra equipe: vira solicitação, que o destino aprova
  const pedeTransferencia = Boolean(pode.coordenador && !form.id && comDestino && colab && ativo?.coordenador_id
    && ativo.coordenador_id !== coordColab);

  async function salvar(e) {
    e.preventDefault();
    setSalvando(true);
    setErro("");
    try {
      const { colaborador: _ignorado, ...resto } = form;
      const corpo = limparVazios(resto, ["colaborador_id", "ativo_id", "ativo_origem_id", "coordenador_id", "data_fim"]);
      if (pedeTransferencia) {
        const { colaborador_id, ativo_id, tipo, data_inicio, observacoes } = corpo;
        await api("/transferencias", { method: "POST", body: { colaborador_id, ativo_id, tipo, data_inicio, observacoes } });
        avisar(`Solicitação enviada para ${ativo.coordenador?.nome || "o coordenador da obra"} aprovar.`);
        aoSalvar();
        return;
      }
      if (form.id) await api(`/movimentacoes/${form.id}`, { method: "PUT", body: corpo });
      else await api("/movimentacoes", { method: "POST", body: corpo });
      avisar(form.id ? "Movimentação atualizada." : "Movimentação lançada.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    } finally {
      setSalvando(false);
    }
  }

  return (
    <form onSubmit={salvar} className="grade-form">
      <Campo rotulo="Colaborador" largo>
        <Busca valor={form.colaborador_id} aoMudar={muda("colaborador_id")} itens={colaboradores} obrigatorio
          placeholder="Digite o nome do colaborador…" />
      </Campo>
      {colab && (
        <div className="info-linha campo-largo">
          Hoje: <strong>{opcoes.situacoes_colaborador[colab.situacao]}</strong>
          {colab.ativo_atual && <> em <strong>{colab.ativo_atual.nome}</strong></>}
          {colab.coordenador && <> · coord. {colab.coordenador.nome}</>}
        </div>
      )}
      <Campo rotulo="Situação / movimentação">
        <Selecao valor={form.tipo} aoMudar={muda("tipo")} opcoes={opcoes.tipos_movimentacao} obrigatorio />
      </Campo>
      <Campo rotulo={comDestino ? "Ativo / obra de destino" : "Ativo / obra"}
        dica={ativo ? [ativo.uf, ativo.municipio].filter(Boolean).join(" · ") : comDestino ? "Obrigatório" : "Opcional"}>
        <Busca valor={form.ativo_id} aoMudar={muda("ativo_id")} itens={listas.ativos} obrigatorio={comDestino}
          placeholder="Digite o ativo…" />
      </Campo>
      {comDestino && (
        <Campo rotulo="Saiu de (ativo de origem)"
          dica="Preenchido sozinho pelo lançamento anterior da pessoa. Informe só se for o primeiro registro dela.">
          <Busca valor={form.ativo_origem_id} aoMudar={muda("ativo_origem_id")} itens={listas.ativos} placeholder="Automático" />
        </Campo>
      )}
      {pedeTransferencia && (
        <div className="info-linha campo-largo aviso-transferencia">
          <strong>{ativo.nome}</strong> é da equipe de <strong>{ativo.coordenador?.nome}</strong>. Será enviada uma
          <strong> solicitação de transferência</strong>: {colab.nome} só passa para a nova equipe depois que o
          coordenador de destino aprovar.
        </div>
      )}
      <Campo rotulo="Data início">
        <input type="date" value={form.data_inicio} required onChange={(e) => muda("data_inicio")(e.target.value)} />
      </Campo>
      <Campo rotulo="Data fim" dica={comPeriodo ? "Obrigatória para folga, férias e afastamento" : "Opcional"}>
        <input type="date" value={form.data_fim || ""} min={form.data_inicio} required={comPeriodo}
          onChange={(e) => muda("data_fim")(e.target.value)} />
      </Campo>
      {!pode.coordenador && (
        <Campo rotulo="Coordenador responsável" dica="Se vazio, usa o coordenador do colaborador">
          <Selecao valor={form.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores}
            vazio="Automático" />
        </Campo>
      )}
      <Campo rotulo="Observações" largo>
        <textarea rows={3} value={form.observacoes} onChange={(e) => muda("observacoes")(e.target.value)} />
      </Campo>
      <Erro>{erro}</Erro>
      <div className="acoes campo-largo">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario" disabled={salvando}>{salvando ? "Salvando…" : pedeTransferencia ? "Enviar solicitação" : "Salvar"}</button>
      </div>
    </form>
  );
}

const COR_TRANSF = { PENDENTE: "laranja", APROVADA: "verde", RECUSADA: "vermelha", CANCELADA: "neutra" };

function Transferencias({ aoMudar, versao }) {
  const { opcoes, pode, usuario } = useApp();
  const [historico, setHistorico] = useState(false);
  const [recusando, setRecusando] = useState(null);
  const [motivo, setMotivo] = useState("");
  const { dados, erro, recarregar } = useDados("/transferencias", { status: historico ? "TODAS" : "PENDENTE" }, [versao]);
  const meu = usuario.coordenador?.id;
  const podeResponder = (t) => t.status === "PENDENTE" && (pode.editar || (pode.coordenador && meu === t.coordenador_destino_id));
  const podeCancelar = (t) => t.status === "PENDENTE" && (pode.editar || (pode.coordenador && meu === t.coordenador_origem_id));
  const lista = dados || [];
  const aguardandoMim = lista.filter((t) => t.status === "PENDENTE" && pode.coordenador && meu === t.coordenador_destino_id).length;
  if (!historico && lista.length === 0) {
    return (
      <p className="suave pequeno transf-vazio">
        Nenhuma transferência entre equipes aguardando aprovação.{" "}
        <button className="link" onClick={() => setHistorico(true)}>Ver histórico</button>
      </p>
    );
  }

  async function agir(t, acao, corpo = {}) {
    try {
      await api(`/transferencias/${t.id}/${acao}`, { method: "POST", body: corpo });
      avisar({ aprovar: "Transferência aprovada.", recusar: "Transferência recusada.", cancelar: "Solicitação cancelada." }[acao]);
      setRecusando(null);
      recarregar();
      aoMudar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  return (
    <div className="cartao transferencias">
      <div className="linha-espacada">
        <div>
          <strong>Transferências entre equipes</strong>{" "}
          {aguardandoMim > 0 && <Etiqueta tipo="laranja">{aguardandoMim} aguardando sua aprovação</Etiqueta>}
          <p className="suave pequeno">Levar alguém para obra de outro coordenador exige a aprovação dele. A pessoa só muda de equipe após aprovada.</p>
        </div>
        <button className="botao botao-pequeno" onClick={() => setHistorico(!historico)}>{historico ? "Só pendentes" : "Ver histórico"}</button>
      </div>
      <Erro>{erro}</Erro>
      <table className="tabela">
        <thead><tr><th>Colaborador</th><th>Para a obra</th><th>De → Para</th><th>A partir de</th><th>Pedido</th><th>Situação</th><th aria-label="Ações" /></tr></thead>
        <tbody>
          {lista.map((t) => (
            <tr key={t.id}>
              <td className="forte">{t.colaborador.nome}{t.observacoes && <div className="suave pequeno">{t.observacoes}</div>}</td>
              <td>{t.ativo.nome}<div className="suave pequeno">{opcoes.tipos_movimentacao[t.tipo]}</div></td>
              <td>{t.coordenador_origem?.nome || "—"} → <strong>{t.coordenador_destino?.nome || "—"}</strong></td>
              <td className="nowrap">{dataBR(t.data_inicio)}</td>
              <td className="suave pequeno">{t.solicitado_por?.nome}<br />{new Date(t.criado_em).toLocaleDateString("pt-BR")}</td>
              <td>
                <Etiqueta tipo={COR_TRANSF[t.status]}>{opcoes.status_transferencia[t.status]}</Etiqueta>
                {t.resposta && <div className="pequeno"><em>{t.resposta}</em></div>}
                {t.respondido_por && t.status !== "PENDENTE" && <div className="suave pequeno">{t.respondido_por.nome}</div>}
              </td>
              <td className="nowrap acoes-linha">
                {podeResponder(t) && (
                  <>
                    <button className="botao botao-pequeno botao-primario"
                      onClick={() => confirmar(`Aprovar a transferência de ${t.colaborador.nome} para ${t.ativo.nome}? Ele(a) passa para a equipe de ${t.coordenador_destino?.nome}.`) && agir(t, "aprovar")}>
                      Aprovar
                    </button>
                    <button className="botao botao-pequeno botao-perigo" onClick={() => { setMotivo(""); setRecusando(t); }}>Recusar</button>
                  </>
                )}
                {podeCancelar(t) && !podeResponder(t) && (
                  <button className="botao botao-pequeno" onClick={() => confirmar("Cancelar esta solicitação?") && agir(t, "cancelar")}>Cancelar</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Modal titulo="Recusar transferência" aberto={Boolean(recusando)} aoFechar={() => setRecusando(null)} largura={460}>
        {recusando && (
          <form className="form-coluna" onSubmit={(e) => { e.preventDefault(); agir(recusando, "recusar", { motivo }); }}>
            <p>{recusando.colaborador.nome} → {recusando.ativo.nome}</p>
            <Campo rotulo="Motivo" dica="Quem pediu recebe por e-mail">
              <textarea rows={3} required value={motivo} onChange={(e) => setMotivo(e.target.value)} />
            </Campo>
            <div className="acoes">
              <button type="button" className="botao" onClick={() => setRecusando(null)}>Voltar</button>
              <button className="botao botao-perigo">Recusar</button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

export default function Movimentacoes() {
  const { opcoes, listas, pode, naEngenharia } = useApp();
  const [versaoTransf, setVersaoTransf] = useState(0);
  const [mes, setMes] = useState(mesAtualISO());
  const [tipo, setTipo] = useState("");
  const [coord, setCoord] = useState("");
  const [busca, setBusca] = useState("");
  const [ativoFiltro, setAtivoFiltro] = useState("");
  const [editando, setEditando] = useState(null);
  const [exportando, setExportando] = useState(false);

  const filtros = { mes, tipo, coordenador_id: coord, q: busca, ativo_id: ativoFiltro };
  async function exportar() {
    setExportando(true);
    try {
      await baixar("/movimentacoes/exportar", filtros, `movimentacoes_${(mes || hojeISO()).slice(0, 7).replace("-", "_")}.xlsx`);
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setExportando(false);
    }
  }
  const { dados: brutos, erro, carregando, recarregar } = useDados("/movimentacoes", filtros);
  const dados = brutos && brutos.filter(naEngenharia);
  const colabs = useDados("/colaboradores");
  const [visao, setVisao] = useVisao("movimentacoes", "dashboard");

  const resumo = useMemo(() => {
    const cont = {};
    (dados || []).forEach((m) => (cont[m.tipo] = (cont[m.tipo] || 0) + 1));
    return cont;
  }, [dados]);

  async function excluir(mov) {
    if (!confirmar(`Excluir a movimentação de ${mov.colaborador.nome} (${opcoes.tipos_movimentacao[mov.tipo]})?`)) return;
    try {
      await api(`/movimentacoes/${mov.id}`, { method: "DELETE" });
      avisar("Movimentação excluída.");
      recarregar();
      colabs.recarregar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  const abrirNova = () => setEditando({ ...VAZIO, data_inicio: hojeISO() });
  const abrirEdicao = (m) =>
    setEditando({
      id: m.id, colaborador: m.colaborador, colaborador_id: String(m.colaborador_id), tipo: m.tipo, ativo_id: m.ativo_id ? String(m.ativo_id) : "",
      ativo_origem_id: m.ativo_origem_id ? String(m.ativo_origem_id) : "",
      coordenador_id: m.coordenador_id ? String(m.coordenador_id) : "", data_inicio: m.data_inicio,
      data_fim: m.data_fim || "", observacoes: m.observacoes,
    });

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>{pode.coordenador ? "Movimentações da minha equipe" : "Movimentações"}</h1>
          <p className="subtitulo">
            Mobilizações, transferências, folgas, férias e afastamentos.
            {pode.coordenador && " Você lança para os colaboradores da sua equipe; para levar alguém a obra de outra equipe, a transferência vai para aprovação do coordenador de destino."}
          </p>
        </div>
        {pode.lancar && (
          <button className="botao botao-primario" onClick={abrirNova}>+ Nova movimentação</button>
        )}
      </header>

      <Transferencias versao={versaoTransf} aoMudar={() => { recarregar(); colabs.recarregar(); }} />
      {pode.importar && (
        <PainelImportacao tipo="faturamento" caminho="/importacoes/faturamento" titulo="Importar movimentações pela planilha de Faturamento"
          descricao="Planilha Faturamento Movimentação Mensal, aba MOVIMENTAÇÃO: obra, folga, férias, transferências, afastamentos e desmobilizações. O que já existe não é duplicado e o que foi lançado no sistema não é alterado. Também atualiza veículo e hospedagem (aba FECHAMENTO MENSAL)."
          aoConcluir={() => { recarregar(); colabs.recarregar(); }} />
      )}

      <SeletorVisao visao={visao} aoMudar={setVisao} opcoes={[["dashboard", "▦ Dashboard"], ["lista", "☰ Lista"], ["historico", "🕒 Por colaborador (ativo e período)"]]} />
      {visao === "historico" ? <HistoricoAtivos /> : (<>
      <div className="filtros">
        <Campo rotulo="Mês">
          <div className="linha">
            <input type="month" value={mes ? mes.slice(0, 7) : ""}
              onChange={(e) => setMes(e.target.value ? `${e.target.value}-01` : "")} />
            <button className="botao botao-pequeno" onClick={() => setMes("")} disabled={!mes}>Todos</button>
          </div>
        </Campo>
        <Campo rotulo="Tipo">
          <Selecao valor={tipo} aoMudar={setTipo} opcoes={opcoes.tipos_movimentacao} vazio="Todos" />
        </Campo>
        {!pode.coordenador && (
          <Campo rotulo="Coordenador">
            <Selecao valor={coord} aoMudar={setCoord} opcoes={listas.coordenadores} vazio="Todos" />
          </Campo>
        )}
        <Campo rotulo="Colaborador">
          <input type="search" placeholder="Buscar por nome…" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </Campo>
        <Campo rotulo="Ativo (entrou ou saiu)">
          <Busca valor={ativoFiltro} aoMudar={setAtivoFiltro} itens={listas.ativos} placeholder="Todos os ativos" />
        </Campo>
        <div className="espaco" />
        <button className="botao" onClick={exportar} disabled={exportando} title="Planilha para a gerência: de qual ativo saiu, para qual foi, datas e resumo por ativo">
          {exportando ? "Gerando…" : "⬇ Exportar Excel"}
        </button>
      </div>

      {dados && dados.length > 0 && (
        <div className="chips">
          <span className="chip-total">{dados.length} lançamento(s){mes && ` em ${mesBR(mes)}`}</span>
          {Object.entries(resumo).map(([k, v]) => (
            <Etiqueta key={k} tipo={COR_TIPO[k]}>{opcoes.tipos_movimentacao[k]}: {v}</Etiqueta>
          ))}
        </div>
      )}

      <Erro>{erro}</Erro>
      {carregando && !dados ? (
        <Carregando />
      ) : !dados?.length ? (
        <Vazio>Nenhuma movimentação encontrada com esses filtros.</Vazio>
      ) : visao === "dashboard" ? (
        <DashMovimentacoes lista={dados} base={brutos} opcoes={opcoes} />
      ) : (
        <div className="tabela-caixa">
          <table className="tabela">
            <thead>
              <tr>
                <th>Colaborador</th>
                <th>Movimentação</th>
                <th>Saiu de → Foi para</th>
                <th>Início</th>
                <th>Fim</th>
                <th>Coordenador</th>
                <th>Observações</th>
                <th>Lançado por</th>
                {pode.lancar && <th aria-label="Ações" />}
              </tr>
            </thead>
            <tbody>
              {dados.map((m) => (
                <tr key={m.id}>
                  <td className="forte">{m.colaborador.nome}</td>
                  <td><Etiqueta tipo={COR_TIPO[m.tipo]}>{opcoes.tipos_movimentacao[m.tipo]}</Etiqueta></td>
                  <td><DePara m={m} opcoes={opcoes} /></td>
                  <td className="nowrap">{dataBR(m.data_inicio)}</td>
                  <td className="nowrap">{dataBR(m.data_fim) || "—"}</td>
                  <td>{m.coordenador?.nome || "—"}</td>
                  <td className="obs">{m.observacoes}</td>
                  <td className="suave">{m.criado_por_nome || "importação"}</td>
                  {pode.lancar && (
                    <td className="nowrap acoes-linha">
                      <button className="botao botao-pequeno" onClick={() => abrirEdicao(m)}>Editar</button>
                      <button className="botao botao-pequeno botao-perigo" onClick={() => excluir(m)}>Excluir</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      </>)}

      <Modal titulo={editando?.id ? "Editar movimentação" : "Nova movimentação"} aberto={Boolean(editando)}
        aoFechar={() => setEditando(null)} largura={720}>
        {editando && (
          <FormMovimentacao
            inicial={editando}
            colaboradores={
              // a pessoa pode ter saído da equipe por causa deste lançamento: mantém o nome disponível na edição
              editando.colaborador && !(colabs.dados || []).some((c) => c.id === editando.colaborador.id)
                ? [...(colabs.dados || []), editando.colaborador]
                : colabs.dados || []
            }
            aoFechar={() => setEditando(null)}
            aoSalvar={() => {
              setEditando(null);
              recarregar();
              colabs.recarregar();
              setVersaoTransf((v) => v + 1);
            }}
          />
        )}
      </Modal>
    </section>
  );
}
