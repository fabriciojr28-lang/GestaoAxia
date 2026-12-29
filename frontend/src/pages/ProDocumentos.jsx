import { Fragment, useEffect, useState } from "react";
import { api } from "../api";
import { BotoesArquivo, CamposDocumentos, COR_STATUS, ICONE_STATUS, ListaEnvios, dataHora, descricaoArquivo } from "../components/DocumentosPro";
import { Indicador } from "../components/Graficos";
import { Busca, Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, confirmar, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { dataBR, hojeISO, num } from "../util";

const FILTRO = { AGUARDANDO: "Aguardando avaliação", APROVADO: "Aprovados", REPROVADO: "Reprovados", "": "Todos" };

/** Formulário: ativo, coordenador, data, atividade (existente ou nova) e um arquivo por documento do PRO. */
export function FormEnvioDocumentos({ inicial = {}, aoFechar, aoEnviar }) {
  const { listas, pode, usuario } = useApp();
  const ativos = pode.coordenador ? listas.ativos.filter((a) => a.coordenador_id === usuario.coordenador_id) : listas.ativos;
  const [ativoId, setAtivoId] = useState(inicial.ativo_id ? String(inicial.ativo_id) : "");
  const [coordId, setCoordId] = useState("");
  const [data, setData] = useState(hojeISO());
  const [registroId, setRegistroId] = useState(inicial.registro_pro_id ? String(inicial.registro_pro_id) : "");
  const [nova, setNova] = useState({ contratada_id: "", atividade: "" });
  const [arquivos, setArquivos] = useState({});
  const [na, setNa] = useState({});
  const [observacao, setObservacao] = useState("");
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  const atividades = useDados(ativoId ? "/pro-documentos/atividades" : null, { ativo_id: ativoId }, [ativoId]);
  const contratadas = useDados("/pro-documentos/contratadas");
  const ativo = listas.ativos.find((a) => String(a.id) === ativoId);
  const registro = (atividades.dados || []).find((r) => String(r.id) === registroId);

  useEffect(() => { // coordenador segue o ativo
    if (ativo) setCoordId(ativo.coordenador_id ? String(ativo.coordenador_id) : "");
  }, [ativo]);
  useEffect(() => {
    if (registro) setData(registro.data);
  }, [registro]);

  const qtdArquivos = Object.values(arquivos).filter(Boolean).length;

  async function enviar(e) {
    e.preventDefault();
    setErro("");
    if (!qtdArquivos && !Object.values(na).some(Boolean)) {
      setErro("Anexe ao menos um documento (ou marque o que não se aplica).");
      return;
    }
    const corpo = new FormData();
    corpo.append("ativo_id", ativoId);
    corpo.append("data_documento", data);
    if (coordId && !pode.coordenador) corpo.append("coordenador_id", coordId);
    if (registroId && registroId !== "nova") corpo.append("registro_pro_id", registroId);
    else {
      corpo.append("contratada_id", nova.contratada_id);
      corpo.append("atividade", nova.atividade);
    }
    corpo.append("observacao", observacao);
    corpo.append("nao_aplicaveis", Object.keys(na).filter((k) => na[k]).join(","));
    Object.entries(arquivos).forEach(([campo, arq]) => arq && corpo.append(`arquivo_${campo}`, arq));
    setEnviando(true);
    try {
      const r = await api("/pro-documentos", { method: "POST", body: corpo });
      avisar(r.enviados
        ? `${r.enviados} documento(s) arquivado(s). O coordenador foi avisado para avaliar.`
        : "Atividade atualizada.");
      aoEnviar(r);
    } catch (err) {
      setErro(err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form onSubmit={enviar} className="form-coluna">
      <div className="grade-form">
        <Campo rotulo="Ativo / obra"><Busca valor={ativoId} aoMudar={(v) => { setAtivoId(v); setRegistroId(""); }} itens={ativos} obrigatorio /></Campo>
        <Campo rotulo="Coordenador responsável" dica="Recebe o aviso para avaliar e aprovar">
          {pode.coordenador
            ? <input value={usuario.coordenador?.nome || ""} disabled />
            : <Selecao valor={coordId} aoMudar={setCoordId} opcoes={listas.coordenadores} vazio="Sem coordenador" />}
        </Campo>
        <Campo rotulo="Data do documento"><input type="date" value={data} required max={hojeISO()} onChange={(e) => setData(e.target.value)} /></Campo>
      </div>

      {ativoId && (
        <Campo rotulo="Atividade do PRO">
          <select value={registroId} required onChange={(e) => setRegistroId(e.target.value)}>
            <option value="">Selecione…</option>
            <option value="nova">+ Nova atividade</option>
            {(atividades.dados || []).map((r) => (
              <option key={r.id} value={r.id}>{dataBR(r.data)} · {r.atividade.slice(0, 90)} ({r.contratada})</option>
            ))}
          </select>
        </Campo>
      )}
      {registroId === "nova" && (
        <div className="grade-form">
          <Campo rotulo="Contratada"><Selecao valor={nova.contratada_id} aoMudar={(v) => setNova((n) => ({ ...n, contratada_id: v }))}
            opcoes={contratadas.dados || []} obrigatorio /></Campo>
          <Campo rotulo="Descrição da atividade" largo>
            <input value={nova.atividade} required minLength={3} placeholder="Ex.: Lançamento de cabos no vão 12-13"
              onChange={(e) => setNova((n) => ({ ...n, atividade: e.target.value }))} />
          </Campo>
        </div>
      )}

      {registroId && (
        <div className="docs-envio">
          <p className="suave pequeno">Anexe um arquivo por documento (PDF, imagem, Word, Excel ou ZIP, até 25 MB). PDF e imagem podem ser conferidos sem baixar. O que não for desta atividade, marque como “não se aplica”.</p>
          <CamposDocumentos situacoes={registro?.documentos} arquivos={arquivos} setArquivos={setArquivos} na={na} setNa={setNa} />
          <Campo rotulo="Observação para o coordenador">
            <textarea rows={2} value={observacao} maxLength={2000} placeholder="Revisão, quem assinou, o que mudou…" onChange={(e) => setObservacao(e.target.value)} />
          </Campo>
        </div>
      )}
      <Erro>{erro}</Erro>
      <div className="acoes">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario" disabled={enviando || !registroId}>
          {enviando ? "Enviando…" : qtdArquivos ? `Arquivar e enviar ${qtdArquivos} para aprovação` : "Salvar"}
        </button>
      </div>
    </form>
  );
}

function Avaliar({ doc, aoAvaliar }) {
  const [comentario, setComentario] = useState("");
  const [salvando, setSalvando] = useState(false);
  async function decidir(aprovado) {
    if (!aprovado && comentario.trim().length < 3) {
      avisar("Escreva o motivo da reprovação para quem enviou corrigir.", "erro");
      return;
    }
    setSalvando(true);
    try {
      const novo = await api(`/pro-documentos/${doc.id}/avaliar`, { method: "POST", body: { aprovado, comentario } });
      avisar(aprovado ? `${doc.documento} aprovado${doc.aprovacao_pro === "APROVADO" ? " — já conta no PRO" : ""}.` : `${doc.documento} reprovado.`);
      aoAvaliar(novo);
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setSalvando(false);
    }
  }
  return (
    <div className="avaliar-doc">
      <input value={comentario} maxLength={2000} placeholder="Comentário (obrigatório para reprovar)" onChange={(e) => setComentario(e.target.value)} />
      <button className="botao botao-pequeno botao-aprovar" disabled={salvando} onClick={() => decidir(true)}>✓ Aprovar</button>
      <button className="botao botao-pequeno botao-perigo" disabled={salvando} onClick={() => decidir(false)}>✕ Reprovar</button>
    </div>
  );
}

/** Aprovar (só com todos os documentos avaliados) ou recusar o PRO novo inteiro. */
function DecidirNovo({ r, aoDecidir }) {
  const [comentario, setComentario] = useState("");
  const [salvando, setSalvando] = useState(false);
  async function decidir(aprovado) {
    if (!aprovado && comentario.trim().length < 3) {
      avisar("Escreva o motivo da recusa para o técnico corrigir.", "erro");
      return;
    }
    setSalvando(true);
    try {
      await api(`/pro-documentos/novos/${r.id}/decidir`, { method: "POST", body: { aprovado, comentario } });
      avisar(aprovado ? "PRO aprovado: já está na base geral." : "PRO recusado. O técnico vê o motivo e pode corrigir.");
      aoDecidir();
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setSalvando(false);
    }
  }
  return (
    <div className="avaliar-doc decidir-pro">
      <input value={comentario} maxLength={2000} placeholder="Comentário sobre o PRO (obrigatório para recusar)" onChange={(e) => setComentario(e.target.value)} />
      <button type="button" className="botao botao-aprovar" disabled={salvando || r.a_avaliar > 0} onClick={() => decidir(true)}
        title={r.a_avaliar ? "Avalie todos os documentos antes" : ""}>✓ Aprovar PRO</button>
      <button type="button" className="botao botao-perigo" disabled={salvando} onClick={() => decidir(false)}>✕ Recusar PRO</button>
      {r.a_avaliar > 0 && <span className="suave pequeno">Falta avaliar {r.a_avaliar} documento(s) para poder aprovar.</span>}
    </div>
  );
}

function NovosPro({ novos, aoMudar }) {
  if (!novos.length) return null;
  return (
    <div className="cartao cartao-aviso solicitacoes-plano">
      <h3>Novos PROs enviados pelos técnicos · {novos.length}</h3>
      <p className="suave">Só entram na base geral depois de aprovados. Avalie cada documento e, por fim, aprove o PRO.</p>
      <ul>
        {novos.map((r) => (
          <li key={r.id}>
            <div className="solicitacao-texto">
              <span className="forte">{r.ativo} · {dataBR(r.data)} · {r.contratada}</span>
              <p className="pre">{r.atividade}</p>
              <span className="suave pequeno">Enviado por {r.enviado_por} em {dataHora(r.enviado_em)}{r.coordenador && ` · coordenador ${r.coordenador}`}</span>
              <ListaEnvios envios={r.envios} rota="/pro-documentos" acao={(d, fechar) => d.pode_avaliar && <Avaliar doc={d} aoAvaliar={() => { fechar?.(); aoMudar(); }} />} />
              {r.pode_decidir && <DecidirNovo r={r} aoDecidir={aoMudar} />}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Visão "Documentos" da aba PRO: o que foi arquivado, o que espera avaliação e o histórico. */
export default function DocumentosPRO({ aoMudar }) {
  const { pode, usuario, naEngenharia } = useApp();
  const [status, setStatus] = useState("AGUARDANDO");
  const [busca, setBusca] = useState("");
  const [enviando, setEnviando] = useState(null);
  const [aberto, setAberto] = useState(null);
  const todos = useDados("/pro-documentos");
  const novos = useDados("/pro-documentos/novos");
  const lista = (todos.dados || []).filter(naEngenharia);
  const termo = busca.trim().toLowerCase();
  const visiveis = lista.filter((d) => (!status || d.status === status)
    && (!termo || `${d.ativo} ${d.atividade} ${d.documento} ${d.arquivo_nome} ${d.enviado_por}`.toLowerCase().includes(termo)));
  const conta = (s) => lista.filter((d) => d.status === s).length;
  const meus = lista.filter((d) => d.pode_avaliar).length;
  const antigos = lista.filter((d) => d.status === "AGUARDANDO" && d.enviado_em
    && (Date.now() - new Date(d.enviado_em)) / 86400000 > 3).length;
  const avaliados = conta("APROVADO") + conta("REPROVADO");

  const recarregar = () => { todos.recarregar(); novos.recarregar(); aoMudar?.(); };
  async function excluir(d) {
    if (!confirmar(`Excluir ${d.documento} (${descricaoArquivo(d)})? O arquivo é apagado do servidor.`)) return;
    try {
      await api(`/pro-documentos/${d.id}`, { method: "DELETE" });
      avisar("Documento excluído.");
      recarregar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  return (
    <>
      {meus > 0 && (
        <div className="cartao cartao-aviso">
          <strong>{meus} documento(s) aguardando a sua avaliação.</strong>{" "}
          <span className="suave">Abra o arquivo, confira e aprove — aprovado, ele já conta como OK no PRO da atividade.</span>
        </div>
      )}
      <Erro>{novos.erro}</Erro>
      <NovosPro novos={(novos.dados || []).filter(naEngenharia)} aoMudar={recarregar} />
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Aguardando avaliação" valor={num(conta("AGUARDANDO"))} destaque={conta("AGUARDANDO") ? "amarela" : "verde"}
          detalhe={antigos ? `${antigos} há mais de 3 dias` : "nenhum atrasado"} />
        <Indicador rotulo="Aprovados" valor={num(conta("APROVADO"))} destaque="verde"
          detalhe={avaliados ? `${Math.round((conta("APROVADO") / avaliados) * 100)}% dos avaliados` : null} />
        <Indicador rotulo="Reprovados" valor={num(conta("REPROVADO"))} destaque={conta("REPROVADO") ? "vermelha" : ""} />
        <Indicador rotulo="Documentos arquivados" valor={num(lista.length)}
          detalhe={`${num(new Set(lista.map((d) => d.registro_pro_id)).size)} atividade(s)`} />
        <Indicador rotulo="Para você avaliar" valor={num(meus)} destaque={meus ? "laranja" : ""} />
      </div>

      <div className="filtros">
        <Campo rotulo="Situação"><Selecao valor={status} aoMudar={setStatus} opcoes={FILTRO} vazio={null} /></Campo>
        <Campo rotulo="Buscar"><input type="search" value={busca} placeholder="Ativo, atividade, arquivo…" onChange={(e) => setBusca(e.target.value)} /></Campo>
        <div className="espaco" />
        {pode.lancar && <button className="botao botao-primario" onClick={() => setEnviando({})}>+ Arquivar documentos</button>}
      </div>

      <Erro>{todos.erro}</Erro>
      {todos.carregando && !todos.dados ? <Carregando /> : !visiveis.length ? (
        <Vazio>{status === "AGUARDANDO" ? "Nenhum documento aguardando avaliação." : "Nenhum documento com estes filtros."}
          {pode.lancar && !lista.length && " Use “+ Arquivar documentos” para enviar os arquivos de uma atividade."}</Vazio>
      ) : (
        <div className="tabela-caixa">
          <p className="chip-total">{visiveis.length} documento(s) · clique na linha para ver o detalhe</p>
          <table className="tabela">
            <thead><tr><th>Documento</th><th>Ativo</th><th>Atividade</th><th>Data</th><th>Enviado por</th><th>Coordenador</th><th>Situação</th><th aria-label="Ações" /></tr></thead>
            <tbody>
              {visiveis.map((d) => (
                <Fragment key={d.id}>
                  <tr className="linha-clicavel" onClick={() => setAberto(aberto === d.id ? null : d.id)}>
                    <td className="forte">{d.documento}<div className="suave pequeno">{descricaoArquivo(d)}</div>{d.aprovacao_pro !== "APROVADO" && <Etiqueta tipo="roxa">PRO novo</Etiqueta>}</td>
                    <td>{d.ativo}</td>
                    <td className="obs">{d.atividade.slice(0, 80)}<div className="suave pequeno">{d.contratada}</div></td>
                    <td className="nowrap">{dataBR(d.data_documento)}</td>
                    <td className="suave">{d.enviado_por}<div className="pequeno">{dataHora(d.enviado_em)}</div></td>
                    <td className="suave">{d.coordenador || "—"}</td>
                    <td>
                      <Etiqueta tipo={COR_STATUS[d.status]}>{ICONE_STATUS[d.status]} {d.status_rotulo}</Etiqueta>
                      {d.avaliado_por && <div className="suave pequeno">{d.avaliado_por} · {dataHora(d.avaliado_em)}</div>}
                    </td>
                    <td className="nowrap acoes-linha" onClick={(e) => e.stopPropagation()}>
                      <BotoesArquivo doc={d} rota="/pro-documentos"
                        avaliar={(x, fechar) => x.pode_avaliar && <Avaliar doc={x} aoAvaliar={() => { fechar(); recarregar(); }} />} />
                      {(pode.admin || (d.status === "AGUARDANDO" && d.enviado_por === usuario.nome)) && (
                        <button className="botao botao-pequeno botao-perigo" onClick={() => excluir(d)} title="Excluir">×</button>
                      )}
                    </td>
                  </tr>
                  {(aberto === d.id || (d.pode_avaliar && d.aprovacao_pro === "APROVADO")) && (
                    <tr className="linha-detalhe">
                      <td colSpan={8}>
                        {aberto === d.id && (
                          <div className="suave pequeno plano-meta">
                            <div><strong>Atividade:</strong> {d.atividade}</div>
                            {d.observacao && <div><strong>Observação de quem enviou:</strong> {d.observacao}</div>}
                            {d.comentario_avaliacao && <div><strong>Avaliação:</strong> {d.comentario_avaliacao}</div>}
                            <div><strong>{d.documento} no PRO agora:</strong> {d.situacao_no_registro}</div>
                          </div>
                        )}
                        {/* os de PRO novo são avaliados no cartão do próprio PRO, acima */}
                        {d.pode_avaliar && d.aprovacao_pro === "APROVADO" && <Avaliar doc={d} aoAvaliar={() => recarregar()} />}
                        {d.status === "REPROVADO" && d.aprovacao_pro === "APROVADO" && pode.lancar && aberto === d.id && (
                          <button className="botao botao-pequeno" onClick={() => setEnviando({ ativo_id: d.ativo_id, registro_pro_id: d.registro_pro_id })}>
                            Enviar versão corrigida
                          </button>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal titulo="Arquivar documentos do PRO" aberto={Boolean(enviando)} aoFechar={() => setEnviando(null)} largura={820}>
        {enviando && <FormEnvioDocumentos inicial={enviando} aoFechar={() => setEnviando(null)}
          aoEnviar={() => { setEnviando(null); setStatus("AGUARDANDO"); recarregar(); }} />}
      </Modal>
    </>
  );
}
