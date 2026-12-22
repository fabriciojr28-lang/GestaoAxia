/**
 * Peças comuns às abas Cronograma e Folga / Férias: escolha do coordenador, cores/códigos de cada tipo
 * e o formulário que programa um período (substitui o que havia nesses dias para o técnico).
 */
import { useState } from "react";
import { api } from "../api";
import { useApp } from "../contexto";
import { dataBR } from "../util";
import { Campo, Erro, Modal, Selecao, avisar, confirmar, useDados } from "./ui";

/** Código curto e cor de cada tipo que não é obra (obra usa o código do ativo: A1, A2...). */
export const MARCAS = {
  FOLGA: { codigo: "F", cor: "verde" },
  FERIAS: { codigo: "FÉ", cor: "azul" },
  TREINAMENTO: { codigo: "T", cor: "roxa" },
  DESLOCAMENTO: { codigo: "D", cor: "amarela" },
  AFASTADO: { codigo: "AF", cor: "vermelha" },
  OUTRO: { codigo: "O", cor: "neutra" },
};
// tons para as obras do coordenador (cada ativo fica com um)
export const TONS_OBRA = ["#4f46e5", "#0891b2", "#c2410c", "#7c3aed", "#0f766e", "#be185d", "#4d7c0f", "#1d4ed8", "#a16207", "#475569"];

/** Ativos do coordenador com código (A1, A2...) e cor fixa, na ordem em que aparecem na legenda. */
export function marcarAtivos(ativos) {
  return new Map(ativos.map((a, i) => [a.id, { ...a, codigo: `A${i + 1}`, tom: TONS_OBRA[i % TONS_OBRA.length] }]));
}

export const diasEntre = (ini, fim) =>
  Math.round((new Date(`${fim}T00:00:00`) - new Date(`${ini}T00:00:00`)) / 86400000) + 1;

/** Coordenador da tela: o próprio (login de coordenador/lote) ou o escolhido pela equipe interna. */
export function useCoordenador(aba) {
  const { pode } = useApp();
  const chave = `gestaoaxia.coord.${aba}`;
  const [coord, setCoordEstado] = useState(() => localStorage.getItem(chave) || "");
  const setCoord = (v) => { localStorage.setItem(chave, v || ""); setCoordEstado(v || ""); };
  const params = pode.coordenador ? {} : { coordenador_id: coord || undefined };
  const escolhido = pode.coordenador || Boolean(coord);
  const equipe = useDados(escolhido ? "/programacao/equipe" : "", params, [coord]);
  return { coord, setCoord, params, escolhido, equipe };
}

export function EscolherCoordenador({ coord, setCoord }) {
  const { pode, listas } = useApp();
  if (pode.coordenador) return null;
  return (
    <Campo rotulo="Coordenador">
      <Selecao valor={coord} aoMudar={setCoord} opcoes={listas.coordenadores} vazio="Selecione…" />
    </Campo>
  );
}

/**
 * inicial: { id?, colaborador_id, tipo, ativo_id, data_inicio, data_fim, observacoes }
 * tipos: limita as opções (ex.: só folga e férias); fixarTecnico: técnico já escolhido no cronograma.
 */
export function FormProgramacao({ inicial, equipe, coordenadorId, tipos, fixarTecnico, aoFechar, aoSalvar }) {
  const { opcoes } = useApp();
  const [form, setForm] = useState(() => ({ tipo: "", ativo_id: "", observacoes: "", ...inicial,
    colaborador_id: inicial.colaborador_id ? String(inicial.colaborador_id) : "",
    ativo_id: inicial.ativo_id ? String(inicial.ativo_id) : "" }));
  const [erro, setErro] = useState("");
  const muda = (c) => (v) => setForm((f) => ({ ...f, [c]: v }));
  const opcoesTipo = Object.fromEntries(Object.entries(opcoes.tipos_programacao || {})
    .filter(([k]) => !tipos || tipos.includes(k)));
  const ativosEmUso = equipe.ativos.filter((a) => a.em_uso || String(a.id) === form.ativo_id);
  const tecnico = equipe.tecnicos.find((t) => String(t.id) === form.colaborador_id);

  function mudaTipo(v) {
    setForm((f) => {
      // obra: já sugere onde o técnico está hoje, se for obra deste coordenador
      const atual = tecnico?.ativo_atual?.id;
      const sugerido = !f.ativo_id && v === "OBRA" && equipe.ativos.some((a) => a.id === atual) ? String(atual) : f.ativo_id;
      return { ...f, tipo: v, ativo_id: sugerido };
    });
  }

  async function salvar(e) {
    e.preventDefault();
    try {
      const corpo = { colaborador_id: Number(form.colaborador_id), tipo: form.tipo,
        ativo_id: form.tipo === "OBRA" && form.ativo_id ? Number(form.ativo_id) : null,
        data_inicio: form.data_inicio, data_fim: form.data_fim, observacoes: form.observacoes,
        coordenador_id: coordenadorId ? Number(coordenadorId) : null };
      if (inicial.id) await api(`/programacao/${inicial.id}`, { method: "PUT", body: corpo });
      else await api("/programacao", { method: "POST", body: corpo });
      avisar("Programação salva.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  async function limpar() {
    if (!confirmar(`Tirar toda a programação de ${tecnico?.nome || "este técnico"} de ${dataBR(form.data_inicio)} a ${dataBR(form.data_fim)}?`)) return;
    try {
      await api("/programacao/limpar", { method: "POST", body: {
        colaborador_id: Number(form.colaborador_id), data_inicio: form.data_inicio, data_fim: form.data_fim } });
      avisar("Período liberado.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  async function excluir() {
    if (!confirmar("Excluir esta programação?")) return;
    try {
      await api(`/programacao/${inicial.id}`, { method: "DELETE" });
      avisar("Programação excluída.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <form onSubmit={salvar} className="grade-form">
      <Campo rotulo="Técnico" largo>
        <Selecao valor={form.colaborador_id} aoMudar={muda("colaborador_id")} opcoes={equipe.tecnicos}
          desabilitado={fixarTecnico} obrigatorio />
      </Campo>
      <Campo rotulo="O que está programado">
        <Selecao valor={form.tipo} aoMudar={mudaTipo} opcoes={opcoesTipo} obrigatorio />
      </Campo>
      {form.tipo === "OBRA" ? (
        <Campo rotulo="Ativo / obra">
          <Selecao valor={form.ativo_id} aoMudar={muda("ativo_id")} opcoes={ativosEmUso} obrigatorio />
        </Campo>
      ) : <span />}
      <Campo rotulo="Início"><input type="date" value={form.data_inicio} required onChange={(e) => muda("data_inicio")(e.target.value)} /></Campo>
      <Campo rotulo="Fim" dica={form.data_inicio && form.data_fim >= form.data_inicio ? `${diasEntre(form.data_inicio, form.data_fim)} dia(s)` : undefined}>
        <input type="date" value={form.data_fim} min={form.data_inicio} required onChange={(e) => muda("data_fim")(e.target.value)} />
      </Campo>
      <Campo rotulo="Observações" largo>
        <textarea rows={2} value={form.observacoes} onChange={(e) => muda("observacoes")(e.target.value)} />
      </Campo>
      <p className="suave campo-largo">O que já estiver programado para o técnico nesses dias é substituído.</p>
      <Erro>{erro}</Erro>
      <div className="acoes campo-largo">
        {inicial.id && <button type="button" className="botao botao-perigo" onClick={excluir}>Excluir</button>}
        {!inicial.id && fixarTecnico && <button type="button" className="botao" onClick={limpar}>Limpar período</button>}
        <div className="espaco" />
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">Salvar</button>
      </div>
    </form>
  );
}

export function ModalProgramacao({ editando, aoFechar, titulo, ...resto }) {
  return (
    <Modal titulo={titulo} aberto={Boolean(editando)} aoFechar={aoFechar} largura={620}>
      {editando && <FormProgramacao inicial={editando} aoFechar={aoFechar} {...resto} />}
    </Modal>
  );
}

/** Resposta do coordenador: o técnico saiu mesmo de folga/férias no dia programado? */
export function ConfirmarSaida({ prog, aoFechar, aoSalvar }) {
  const { opcoes } = useApp();
  const [naoSaiu, setNaoSaiu] = useState(prog?.cobranca === "ATUALIZAR");
  const [form, setForm] = useState({ comentario: "", nova_data_inicio: "", nova_data_fim: "" });
  const [erro, setErro] = useState("");
  if (!prog) return null;
  const tipo = (opcoes.tipos_programacao[prog.tipo] || "").toLowerCase();

  async function responder(saiu) {
    try {
      const r = await api(`/programacao/${prog.id}/confirmar`, { method: "POST", body: saiu ? { saiu: true } : {
        saiu: false, comentario: form.comentario,
        nova_data_inicio: form.nova_data_inicio || null, nova_data_fim: form.nova_data_fim || null } });
      if (r.aviso) avisar(r.aviso, "erro");
      else if (r.movimentacao_id && r.confirmacao === "CONFIRMADA") avisar("Saída confirmada e lançada em Movimentações.");
      else avisar(form.nova_data_inicio ? "Programação atualizada com a nova data." : "Registrado: não saiu. Atualize a data quando souber.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <Modal titulo={`${prog.colaborador.nome} saiu de ${tipo}?`} aberto aoFechar={aoFechar} largura={560}>
      <div className="form-coluna">
        <p>Estava programada <strong>{tipo}</strong> de <strong>{prog.colaborador.nome}</strong> de {dataBR(prog.data_inicio)} a {dataBR(prog.data_fim)}.</p>
        {!naoSaiu && <p className="suave">Ao confirmar, a {tipo} é lançada automaticamente em Movimentações e entra no fechamento mensal.</p>}
        {!naoSaiu ? (
          <div className="acoes">
            <button type="button" className="botao" onClick={() => setNaoSaiu(true)}>Não saiu</button>
            <button type="button" className="botao botao-primario" onClick={() => responder(true)}>Sim, saiu</button>
          </div>
        ) : (
          <>
            <p className="suave">Informe a nova data, se já souber. Se ainda não souber, envie sem a data: a pendência fica aberta pedindo a atualização.</p>
            <div className="grade-form">
              <Campo rotulo="Nova data — início"><input type="date" value={form.nova_data_inicio}
                onChange={(e) => setForm({ ...form, nova_data_inicio: e.target.value })} /></Campo>
              <Campo rotulo="Nova data — fim"><input type="date" value={form.nova_data_fim} min={form.nova_data_inicio}
                onChange={(e) => setForm({ ...form, nova_data_fim: e.target.value })} /></Campo>
              <Campo rotulo="Motivo / comentário" largo><textarea rows={2} value={form.comentario}
                onChange={(e) => setForm({ ...form, comentario: e.target.value })} /></Campo>
            </div>
            <Erro>{erro}</Erro>
            <div className="acoes">
              {prog.cobranca !== "ATUALIZAR" && <button type="button" className="botao" onClick={() => setNaoSaiu(false)}>Voltar</button>}
              <div className="espaco" />
              <button type="button" className="botao botao-primario" onClick={() => responder(false)}>
                {form.nova_data_inicio ? "Salvar nova data" : "Confirmar que não saiu"}
              </button>
            </div>
          </>
        )}
        {!naoSaiu && <Erro>{erro}</Erro>}
      </div>
    </Modal>
  );
}
