import { useState } from "react";
import { api } from "../api";
import { Busca, Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, confirmar, limparVazios, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { SeletorVisao, useVisao } from "../components/Graficos";
import { DashPendencias } from "../components/Dashboards";
import { dataBR, hojeISO } from "../util";

const COR_STATUS = { ABERTA: "laranja", RESOLVIDA: "verde", IGNORADA: "neutra" };
const COR_CATEGORIA = {
  ATIVO_FORA_MATRIZ: "roxa", ATIVO_DATAS: "vermelha", ATIVO_SEM_CIDADE: "amarela", ATIVO_SEM_COORDENADOR: "vermelha",
  COLABORADOR_CADASTRO: "azul", PRO_DOCUMENTOS: "laranja", MANUAL: "neutra",
};

const dataHora = (iso) => (iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "");

function FormPendencia({ inicial, aoSalvar, aoFechar }) {
  const { listas } = useApp();
  const [form, setForm] = useState(inicial);
  const [erro, setErro] = useState("");
  const muda = (c) => (v) => setForm((f) => ({ ...f, [c]: v }));
  async function salvar(e) {
    e.preventDefault();
    try {
      const { id, ...resto } = form;
      const corpo = limparVazios(resto, ["coordenador_id", "ativo_id", "prazo"]);
      if (id) await api(`/pendencias/${id}`, { method: "PUT", body: corpo });
      else await api("/pendencias", { method: "POST", body: corpo });
      avisar(id ? "Pendência atualizada." : "Pendência lançada — o coordenador será avisado por e-mail.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }
  return (
    <form onSubmit={salvar} className="grade-form">
      <Campo rotulo="O que precisa ser feito" largo><input value={form.titulo} required minLength={3} maxLength={200} onChange={(e) => muda("titulo")(e.target.value)} /></Campo>
      <Campo rotulo="Detalhes" largo><textarea rows={3} value={form.descricao} onChange={(e) => muda("descricao")(e.target.value)} /></Campo>
      <Campo rotulo="Coordenador responsável" dica="Recebe o aviso por e-mail">
        <Selecao valor={form.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores} vazio="Sem responsável" />
      </Campo>
      <Campo rotulo="Ativo (opcional)"><Busca valor={form.ativo_id} aoMudar={muda("ativo_id")} itens={listas.ativos} /></Campo>
      <Campo rotulo="Prazo"><input type="date" value={form.prazo} onChange={(e) => muda("prazo")(e.target.value)} /></Campo>
      <Erro>{erro}</Erro>
      <div className="acoes campo-largo">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">Salvar</button>
      </div>
    </form>
  );
}

function Resolver({ pendencia, aoFechar, aoConcluir }) {
  const automatica = pendencia.origem === "AUTOMATICA";
  const [comentario, setComentario] = useState("");
  const [erro, setErro] = useState("");
  async function enviar(e) {
    e.preventDefault();
    try {
      await api(`/pendencias/${pendencia.id}/resolver`, { method: "POST", body: { comentario } });
      avisar(automatica ? "Pendência justificada." : "Pendência concluída.");
      aoConcluir();
    } catch (err) {
      setErro(err.message);
    }
  }
  return (
    <form onSubmit={enviar} className="form-coluna">
      <p><strong>{pendencia.titulo}</strong></p>
      {automatica ? (
        <p className="info-linha">Esta pendência é conferida automaticamente e <strong>fecha sozinha</strong> quando o dado é corrigido. Justifique só se ela não se aplicar — ela deixa de ser cobrada.</p>
      ) : null}
      <Campo rotulo={automatica ? "Justificativa" : "Comentário (opcional)"}>
        <textarea rows={3} value={comentario} required={automatica} onChange={(e) => setComentario(e.target.value)} />
      </Campo>
      <Erro>{erro}</Erro>
      <div className="acoes">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">{automatica ? "Justificar" : "Concluir"}</button>
      </div>
    </form>
  );
}

function SituacaoEmail({ situacao, aoVerificar, verificando }) {
  const { pode } = useApp();
  const [testando, setTestando] = useState(false);
  const [emailTeste, setEmailTeste] = useState("");
  if (!situacao) return null;

  async function testar(e) {
    e.preventDefault();
    try {
      await api("/pendencias/testar-email", { method: "POST", body: { email: emailTeste } });
      avisar("E-mail de teste enviado.");
      setTestando(false);
    } catch (err) {
      avisar(err.message, "erro");
    }
  }

  return (
    <div className="cartao pendencias-email">
      <div className="linha-espacada">
        <div>
          <strong>Aviso por e-mail: </strong>
          {situacao.email_ativo ? (
            <Etiqueta tipo="verde">ligado</Etiqueta>
          ) : (
            <Etiqueta tipo="vermelha" titulo="Preencha SMTP_HOST e as demais variáveis SMTP na stack do Portainer">desligado</Etiqueta>
          )}
          <p className="suave pequeno">
            {situacao.verificar_minutos > 0 ? `Conferido a cada ${situacao.verificar_minutos} min.` : "Verificação automática desligada."}{" "}
            O coordenador recebe e-mail quando surge pendência nova
            {situacao.lembrete_dias > 0 ? ` e um lembrete a cada ${situacao.lembrete_dias} dia(s) enquanto houver pendência em aberto.` : "."}
          </p>
        </div>
        <div className="linha">
          {pode.editar && <button className="botao" disabled={verificando} onClick={aoVerificar}>{verificando ? "Verificando…" : "Verificar e enviar agora"}</button>}
          {pode.admin && <button className="botao" onClick={() => setTestando(true)}>Testar e-mail</button>}
        </div>
      </div>
      {situacao.coordenadores_sem_email.length > 0 && (
        <p className="erro-bloco">
          Sem e-mail cadastrado (não recebem aviso): <strong>{situacao.coordenadores_sem_email.join(", ")}</strong>.
          Cadastre em Usuários e acessos › Coordenadores técnicos.
        </p>
      )}
      {situacao.envios.length > 0 && (
        <details>
          <summary>Últimos envios</summary>
          <table className="tabela">
            <thead><tr><th>Quando</th><th>Coordenador</th><th>Para</th><th>Pendências</th><th>Resultado</th></tr></thead>
            <tbody>
              {situacao.envios.map((e) => (
                <tr key={e.id}>
                  <td className="nowrap">{dataHora(e.enviado_em)}</td>
                  <td>{e.coordenador?.nome}</td>
                  <td className="suave">{e.destinatarios}</td>
                  <td>{e.qtd_pendencias}</td>
                  <td>{e.sucesso ? <Etiqueta tipo="verde">enviado</Etiqueta> : <Etiqueta tipo="vermelha" titulo={e.erro}>falhou</Etiqueta>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      <Modal titulo="Testar envio de e-mail" aberto={testando} aoFechar={() => setTestando(false)} largura={420}>
        <form onSubmit={testar} className="form-coluna">
          <Campo rotulo="Enviar para"><input type="email" required value={emailTeste} onChange={(e) => setEmailTeste(e.target.value)} /></Campo>
          <div className="acoes">
            <button type="button" className="botao" onClick={() => setTestando(false)}>Cancelar</button>
            <button className="botao botao-primario">Enviar teste</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export default function Pendencias() {
  const { opcoes, listas, pode, naEngenharia } = useApp();
  const [status, setStatus] = useState("ABERTA");
  const [coordenador, setCoordenador] = useState("");
  const [categoria, setCategoria] = useState("");
  const [busca, setBusca] = useState("");
  const [editando, setEditando] = useState(null);
  const [resolvendo, setResolvendo] = useState(null);
  const [verificando, setVerificando] = useState(false);
  const lista = useDados("/pendencias", { status, coordenador_id: coordenador, categoria });
  const situacao = useDados(pode.interno ? "/pendencias/situacao" : null);
  const podeResolver = pode.editar || pode.coordenador;
  const [visao, setVisao] = useVisao("pendencias", "dashboard");

  const atualizar = () => { setEditando(null); setResolvendo(null); lista.recarregar(); if (pode.interno) situacao.recarregar(); };
  const termo = busca.trim().toUpperCase();
  const todosItens = (lista.dados || []).filter((p) => !termo || `${p.titulo} ${p.descricao} ${p.ativo?.nome || ""}`.toUpperCase().includes(termo));
  const itens = todosItens.filter(naEngenharia);
  const hoje = hojeISO();

  async function verificar() {
    setVerificando(true);
    try {
      const r = await api("/pendencias/verificar", { method: "POST" });
      const partes = [`${r.novas} nova(s)`, `${r.resolvidas} resolvida(s)`];
      if (r.enviados !== undefined) partes.push(`${r.enviados} e-mail(s) enviado(s)`);
      if (r.falhas) partes.push(`${r.falhas} falha(s)`);
      avisar(`Verificado: ${partes.join(", ")}.`, r.falhas ? "erro" : "ok");
      atualizar();
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setVerificando(false);
    }
  }

  async function reabrir(p) {
    try {
      await api(`/pendencias/${p.id}/reabrir`, { method: "POST" });
      avisar("Pendência reaberta.");
      atualizar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  async function excluir(p) {
    if (!confirmar(`Excluir a pendência "${p.titulo}"?`)) return;
    try {
      await api(`/pendencias/${p.id}`, { method: "DELETE" });
      atualizar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Pendências</h1>
          <p className="subtitulo">
            {pode.coordenador
              ? "O que está pendente na sua equipe e nos seus ativos. Corrija o dado de origem e a pendência fecha sozinha."
              : "Geradas automaticamente a partir dos cadastros (ativos, colaboradores e PRO) ou lançadas pela equipe. Cada coordenador é avisado por e-mail sobre as suas."}
          </p>
        </div>
        {pode.editar && (
          <button className="botao botao-primario" onClick={() => setEditando({ titulo: "", descricao: "", coordenador_id: "", ativo_id: "", prazo: "" })}>
            + Nova pendência
          </button>
        )}
      </header>

      {pode.interno && <SituacaoEmail situacao={situacao.dados} aoVerificar={verificar} verificando={verificando} />}

      <SeletorVisao visao={visao} aoMudar={setVisao} />
      <div className="filtros">
        <Campo rotulo="Situação"><Selecao valor={status} aoMudar={setStatus} opcoes={{ ...opcoes.status_pendencia, TODAS: "Todas" }} vazio={null} /></Campo>
        {!pode.coordenador && (
          <Campo rotulo="Coordenador"><Selecao valor={coordenador} aoMudar={setCoordenador} opcoes={listas.coordenadores} vazio="Todos" /></Campo>
        )}
        <Campo rotulo="Tipo"><Selecao valor={categoria} aoMudar={setCategoria} opcoes={opcoes.categorias_pendencia} vazio="Todos" /></Campo>
        <Campo rotulo="Buscar"><input type="search" value={busca} placeholder="Título, ativo…" onChange={(e) => setBusca(e.target.value)} /></Campo>
      </div>

      {lista.carregando && !lista.dados ? <Carregando /> : <Erro>{lista.erro}</Erro>}
      {lista.dados && (itens.length === 0 ? (
        <Vazio>{status === "ABERTA" ? "Nenhuma pendência em aberto." : "Nenhuma pendência encontrada."}</Vazio>
      ) : visao === "dashboard" ? (
        <DashPendencias lista={itens} base={todosItens} opcoes={opcoes} />
      ) : (
        <div className="tabela-caixa">
          <p className="chip-total">{itens.length} pendência(s)</p>
          <table className="tabela">
            <thead><tr><th>Tipo</th><th>Pendência</th><th>Responsável</th><th>Prazo</th><th>Aberta em</th><th>Último e-mail</th><th>Situação</th><th aria-label="Ações" /></tr></thead>
            <tbody>
              {itens.map((p) => (
                <tr key={p.id}>
                  <td><Etiqueta tipo={COR_CATEGORIA[p.categoria]}>{opcoes.categorias_pendencia[p.categoria]}</Etiqueta></td>
                  <td>
                    <span className="forte">{p.titulo}</span>
                    {p.descricao && <div className="suave pequeno">{p.descricao}</div>}
                    {p.comentario && p.status !== "ABERTA" && (
                      <div className="pequeno"><em>{p.comentario}</em>{p.resolvida_por && ` — ${p.resolvida_por.nome}`}</div>
                    )}
                  </td>
                  <td>{p.coordenador?.nome || <span className="falta">sem responsável</span>}</td>
                  <td className={`nowrap${p.status === "ABERTA" && p.prazo && p.prazo < hoje ? " falta" : ""}`}>{dataBR(p.prazo)}</td>
                  <td className="nowrap suave">{dataHora(p.aberta_em)}</td>
                  <td className="nowrap suave">{dataHora(p.notificada_em) || "—"}</td>
                  <td><Etiqueta tipo={COR_STATUS[p.status]}>{opcoes.status_pendencia[p.status]}</Etiqueta></td>
                  <td className="nowrap acoes-linha">
                    {p.status === "ABERTA" && podeResolver && (
                      <button className="botao botao-pequeno" onClick={() => setResolvendo(p)}>{p.origem === "AUTOMATICA" ? "Justificar" : "Concluir"}</button>
                    )}
                    {p.status === "ABERTA" && p.origem === "MANUAL" && pode.editar && (
                      <button className="botao botao-pequeno" onClick={() => setEditando({ ...p, coordenador_id: p.coordenador_id ? String(p.coordenador_id) : "", ativo_id: p.ativo_id ? String(p.ativo_id) : "", prazo: p.prazo || "" })}>Editar</button>
                    )}
                    {p.status !== "ABERTA" && pode.editar && <button className="botao botao-pequeno" onClick={() => reabrir(p)}>Reabrir</button>}
                    {p.origem === "MANUAL" && pode.admin && <button className="botao botao-pequeno botao-perigo" onClick={() => excluir(p)}>×</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}

      <Modal titulo={editando?.id ? "Editar pendência" : "Nova pendência"} aberto={Boolean(editando)} aoFechar={() => setEditando(null)}>
        {editando && <FormPendencia inicial={editando} aoFechar={() => setEditando(null)} aoSalvar={atualizar} />}
      </Modal>
      <Modal titulo={resolvendo?.origem === "AUTOMATICA" ? "Justificar pendência" : "Concluir pendência"} aberto={Boolean(resolvendo)} aoFechar={() => setResolvendo(null)} largura={520}>
        {resolvendo && <Resolver pendencia={resolvendo} aoFechar={() => setResolvendo(null)} aoConcluir={atualizar} />}
      </Modal>
    </section>
  );
}
