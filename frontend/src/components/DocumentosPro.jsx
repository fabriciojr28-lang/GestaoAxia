import { useEffect, useState } from "react";
import { baixar, urlDoArquivo } from "../api";
import { useApp } from "../contexto";
import { Carregando, Erro, Etiqueta, Modal, avisar } from "./ui";

/** Peças comuns ao envio e à avaliação dos documentos do PRO (técnico, coordenador e equipe interna). */

export const COR_STATUS = { AGUARDANDO: "amarela", APROVADO: "verde", REPROVADO: "vermelha" };
export const ICONE_STATUS = { AGUARDANDO: "◷", APROVADO: "✓", REPROVADO: "✕" };
const ACEITOS = ".pdf,.jpg,.jpeg,.png,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.zip";
const COR_DOC = { OK: "verde", PENDENTE: "vermelha", A_VALIDAR: "amarela", NA: "neutra" };

export const tamanho = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
export const dataHora = (v) => (v ? new Date(v).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "");
export const descricaoArquivo = (d) => (d.nao_aplicavel ? "pedido de “não se aplica”" : `${d.arquivo_nome} · ${tamanho(d.tamanho)}`);

const TIPO_PREVIA = { pdf: "application/pdf", jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png" };
const tipoDaPrevia = (d) => (d.nao_aplicavel ? null : TIPO_PREVIA[d.arquivo_nome.split(".").pop().toLowerCase()]);

/** Janela que mostra o PDF ou a imagem sem baixar. children: o que fazer com ele (ex.: aprovar/reprovar). */
export function VisualizarDocumento({ doc, rota, aoFechar, children }) {
  const [url, setUrl] = useState("");
  const [erro, setErro] = useState("");
  const tipo = tipoDaPrevia(doc);
  useEffect(() => {
    let local = "";
    let fechado = false;
    urlDoArquivo(`${rota}/${doc.id}/arquivo`, tipo)
      .then((u) => { if (fechado) URL.revokeObjectURL(u); else { local = u; setUrl(u); } })
      .catch((e) => !fechado && setErro(e.message));
    return () => { fechado = true; if (local) URL.revokeObjectURL(local); };
  }, [doc.id, rota, tipo]);
  return (
    <Modal titulo={`${doc.documento} · ${doc.ativo}`} aberto aoFechar={aoFechar} largura={1100} rodape={children}>
      <div className="previa-topo">
        <span className="suave pequeno">{descricaoArquivo(doc)} · {doc.atividade.slice(0, 120)}</span>
        {url && <a className="botao botao-pequeno" href={url} target="_blank" rel="noreferrer">Abrir em outra aba</a>}
      </div>
      <Erro>{erro}</Erro>
      {!url && !erro && <Carregando />}
      {url && (tipo === "application/pdf"
        ? <iframe className="previa-pdf" src={url} title={`Documento ${doc.arquivo_nome}`} />
        : <img className="print-grande" src={url} alt={`${doc.documento}: ${doc.arquivo_nome}`} />)}
    </Modal>
  );
}

/** Visualizar (PDF e imagem) e baixar. avaliar(doc, fechar) desenha a avaliação dentro da janela. */
export function BotoesArquivo({ doc, rota, avaliar }) {
  const [vendo, setVendo] = useState(false);
  if (doc.nao_aplicavel) return null;
  const baixarArquivo = () => baixar(`${rota}/${doc.id}/arquivo`, {}, doc.arquivo_nome).catch((e) => avisar(e.message, "erro"));
  return (
    <span className="botoes-arquivo">
      {tipoDaPrevia(doc) && <button type="button" className="botao botao-pequeno" onClick={() => setVendo(true)}>👁 Visualizar</button>}
      <button type="button" className="botao botao-pequeno" onClick={baixarArquivo}
        title={tipoDaPrevia(doc) ? "" : "Este tipo de arquivo não abre no navegador"}>⬇ Baixar</button>
      {vendo && (
        <VisualizarDocumento doc={doc} rota={rota} aoFechar={() => setVendo(false)}>
          {avaliar?.(doc, () => setVendo(false))}
        </VisualizarDocumento>
      )}
    </span>
  );
}

/** Um arquivo por documento do PRO, ou "não se aplica". naSoPendente: só o que está pendente pode virar N/A. */
export function CamposDocumentos({ situacoes, arquivos, setArquivos, na, setNa, naSoPendente = false }) {
  const { opcoes } = useApp();
  return Object.entries(opcoes.documentos_pro).map(([campo, rotulo]) => {
    const atual = situacoes?.[campo];
    return (
      <div key={campo} className={`doc-envio${arquivos[campo] ? " com-arquivo" : ""}`}>
        <div className="doc-envio-nome">
          <span className="forte">{rotulo}</span>
          {atual && <Etiqueta tipo={COR_DOC[atual]}>{opcoes.situacoes_doc[atual]}</Etiqueta>}
        </div>
        <input type="file" accept={ACEITOS} disabled={na[campo]} aria-label={`Arquivo: ${rotulo}`}
          onChange={(e) => { const f = e.target.files[0] || null; setArquivos((a) => ({ ...a, [campo]: f })); }} />
        <label className="check pequeno">
          <input type="checkbox" checked={Boolean(na[campo])}
            disabled={Boolean(arquivos[campo]) || (naSoPendente && Boolean(atual) && atual !== "PENDENTE")}
            onChange={(e) => { const v = e.target.checked; setNa((n) => ({ ...n, [campo]: v })); }} /> não se aplica
        </label>
      </div>
    );
  });
}

/** O que já foi enviado, com a avaliação do coordenador. "rota" é de onde o arquivo é baixado; "acao(d, fechar)" desenha a
 *  avaliação, na lista e dentro da janela de visualização. */
export function ListaEnvios({ envios, rota, acao }) {
  return (
    <ul className="envios-pro">
      {envios.map((d) => (
        <li key={d.id}>
          <div className="envios-pro-linha">
            <Etiqueta tipo={COR_STATUS[d.status]}>{ICONE_STATUS[d.status]} {d.status_rotulo}</Etiqueta>
            <span className="envios-pro-nome"><strong>{d.documento}</strong> <span className="suave">{descricaoArquivo(d)}</span></span>
            <BotoesArquivo doc={d} rota={rota} avaliar={acao} />
          </div>
          <div className="suave pequeno">
            Enviado por {d.enviado_por || "—"} em {dataHora(d.enviado_em)}
            {d.avaliado_por && ` · avaliado por ${d.avaliado_por} em ${dataHora(d.avaliado_em)}`}
          </div>
          {d.observacao && <div className="pequeno">Observação: {d.observacao}</div>}
          {d.comentario_avaliacao && <div className="pequeno">Avaliação: <em>“{d.comentario_avaliacao}”</em></div>}
          {acao?.(d)}
        </li>
      ))}
    </ul>
  );
}
