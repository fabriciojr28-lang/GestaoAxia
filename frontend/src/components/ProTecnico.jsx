import { useState } from "react";
import { api } from "../api";
import { dataBR, hojeISO } from "../util";
import { CamposDocumentos, ListaEnvios, dataHora } from "./DocumentosPro";
import { Busca, Campo, Erro, Etiqueta, Modal, avisar, useDados } from "./ui";

/**
 * PRO pelo técnico da obra: ele cadastra um PRO novo e envia documentos, mas não exclui nada. O PRO novo só entra
 * na base geral, e cada documento só passa a contar, depois que o coordenador avalia e aprova.
 */

const ROTA_ARQUIVOS = "/minha-obra/pro/documentos";
const COR_APROVACAO = { AGUARDANDO: "amarela", REPROVADO: "vermelha" };

/** alvo: {} = PRO novo; { novo } = corrigir um que ainda não foi aprovado; { registro } = documentos de um da base. */
function FormProTecnico({ alvo, ativoId, aoFechar, aoEnviar }) {
  const { novo, registro } = alvo;
  const editaDados = !registro;
  const contratadas = useDados(editaDados ? "/minha-obra/pro/contratadas" : null);
  const [form, setForm] = useState({
    contratada_id: novo ? String(novo.contratada_id) : "", atividade: novo?.atividade || "",
    data: novo?.data || hojeISO(), observacao: "",
  });
  const [arquivos, setArquivos] = useState({});
  const [na, setNa] = useState({});
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  const muda = (c) => (v) => { setForm((f) => ({ ...f, [c]: v })); setErro(""); };
  const enviados = Object.values(arquivos).filter(Boolean).length + Object.values(na).filter(Boolean).length;

  async function enviar(e) {
    e.preventDefault();
    if (!enviados && !novo) return setErro("Anexe ao menos um documento (ou marque o que não se aplica).");
    const corpo = new FormData();
    corpo.append("ativo_id", ativoId);
    corpo.append("data_documento", form.data);
    if (novo || registro) corpo.append("registro_pro_id", (novo || registro).id);
    if (editaDados) {
      corpo.append("contratada_id", form.contratada_id);
      corpo.append("atividade", form.atividade);
    }
    corpo.append("observacao", form.observacao);
    corpo.append("nao_aplicaveis", Object.keys(na).filter((k) => na[k]).join(","));
    Object.entries(arquivos).forEach(([campo, arq]) => arq && corpo.append(`arquivo_${campo}`, arq));
    setEnviando(true);
    try {
      await api("/minha-obra/pro", { method: "POST", body: corpo });
      avisar(registro ? "Documentos enviados. Passam a contar depois que o coordenador aprovar."
        : "PRO enviado. Ele entra na base depois que o coordenador aprovar.");
      aoEnviar();
    } catch (err) {
      setErro(err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="form-coluna" onSubmit={enviar}>
      {novo?.aprovacao === "REPROVADO" && (
        <div className="erro-bloco">Recusado por {novo.decidido_por}: “{novo.comentario_decisao}”. Corrija e reenvie.</div>
      )}
      {registro && <p><strong>{dataBR(registro.data)} · {registro.contratada}</strong><br />{registro.atividade}</p>}
      <div className="grade-form">
        {editaDados && (
          <Campo rotulo="Contratada"><Busca valor={form.contratada_id} aoMudar={muda("contratada_id")} itens={contratadas.dados || []} obrigatorio /></Campo>
        )}
        <Campo rotulo={registro ? "Data do documento" : "Data do PRO"}>
          <input type="date" value={form.data} max={hojeISO()} required onChange={(e) => muda("data")(e.target.value)} />
        </Campo>
        {editaDados && (
          <Campo rotulo="Descrição da atividade" largo>
            <textarea rows={2} value={form.atividade} required minLength={3} maxLength={4000}
              placeholder="Ex.: Lançamento de cabos no vão 12-13" onChange={(e) => muda("atividade")(e.target.value)} />
          </Campo>
        )}
      </div>
      <div className="docs-envio">
        <p className="suave pequeno">Anexe um arquivo por documento (PDF, imagem, Word, Excel, PowerPoint ou ZIP, até 25 MB). Prefira PDF ou imagem: o coordenador confere sem baixar. O que faltar pode ser enviado depois.</p>
        <CamposDocumentos situacoes={(novo || registro)?.documentos} arquivos={arquivos} setArquivos={setArquivos} na={na} setNa={setNa} naSoPendente />
      </div>
      <Campo rotulo="Observação para o coordenador">
        <textarea rows={2} value={form.observacao} maxLength={2000} placeholder="Revisão, quem assinou, o que mudou…" onChange={(e) => muda("observacao")(e.target.value)} />
      </Campo>
      <Erro>{erro || contratadas.erro}</Erro>
      <p className="suave pequeno">O coordenador da obra avalia e aprova antes de qualquer envio valer. Depois de enviado, não dá para excluir: se errou, envie a versão correta.</p>
      <div className="acoes">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario" disabled={enviando}>{enviando ? "Enviando…" : "Enviar para aprovação"}</button>
      </div>
    </form>
  );
}

export function ModalProTecnico({ alvo, ativoId, aoFechar, aoEnviar }) {
  const titulo = alvo?.registro ? "Enviar documentos do PRO" : alvo?.novo ? "Corrigir / completar PRO" : "Novo PRO";
  return (
    <Modal titulo={titulo} aberto={Boolean(alvo)} aoFechar={aoFechar} largura={820}>
      {alvo && <FormProTecnico alvo={alvo} ativoId={ativoId} aoFechar={aoFechar} aoEnviar={aoEnviar} />}
    </Modal>
  );
}

/** Os PROs novos da obra que ainda não entraram na base: aguardando o coordenador ou recusados por ele. */
export function ProNovosTecnico({ novos, aoAbrir }) {
  if (!novos.length) return null;
  return (
    <div className="cartao cartao-aviso solicitacoes-plano">
      <h3>PROs novos em aprovação · {novos.length}</h3>
      <p className="suave">Ainda não contam nos números abaixo nem na base geral. Entram depois que o coordenador avaliar os documentos e aprovar.</p>
      <ul>
        {novos.map((r) => (
          <li key={r.id}>
            <div className="solicitacao-texto">
              <div><Etiqueta tipo={COR_APROVACAO[r.aprovacao]}>{r.aprovacao_rotulo}</Etiqueta> <span className="forte">{dataBR(r.data)} · {r.contratada}</span></div>
              <p className="pre">{r.atividade}</p>
              {r.aprovacao === "REPROVADO" && <p className="texto-alerta">Recusado por {r.decidido_por} em {dataHora(r.decidido_em)}: “{r.comentario_decisao}”</p>}
              <EnviosTecnico envios={r.envios} />
            </div>
            <div className="solicitacao-acoes">
              <button type="button" className={`botao botao-pequeno${r.aprovacao === "REPROVADO" ? " botao-primario" : ""}`} onClick={() => aoAbrir({ novo: r })}>
                {r.aprovacao === "REPROVADO" ? "Corrigir e reenviar" : "Corrigir / completar"}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export const EnviosTecnico = ({ envios }) => <ListaEnvios envios={envios} rota={ROTA_ARQUIVOS} />;
