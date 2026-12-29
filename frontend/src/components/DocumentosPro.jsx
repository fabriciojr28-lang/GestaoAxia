import { baixar } from "../api";
import { useApp } from "../contexto";
import { Etiqueta, avisar } from "./ui";

/** Peças comuns ao envio e à avaliação dos documentos do PRO (técnico, coordenador e equipe interna). */

export const COR_STATUS = { AGUARDANDO: "amarela", APROVADO: "verde", REPROVADO: "vermelha" };
export const ICONE_STATUS = { AGUARDANDO: "◷", APROVADO: "✓", REPROVADO: "✕" };
const ACEITOS = ".pdf,.jpg,.jpeg,.png,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.zip";
const COR_DOC = { OK: "verde", PENDENTE: "vermelha", A_VALIDAR: "amarela", NA: "neutra" };

export const tamanho = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
export const dataHora = (v) => (v ? new Date(v).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "");
export const descricaoArquivo = (d) => (d.nao_aplicavel ? "pedido de “não se aplica”" : `${d.arquivo_nome} · ${tamanho(d.tamanho)}`);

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

/** O que já foi enviado, com a avaliação do coordenador. "rota" é de onde o arquivo é baixado; "acao" desenha extras. */
export function ListaEnvios({ envios, rota, acao }) {
  const abrir = (d) => baixar(`${rota}/${d.id}/arquivo`, {}, d.arquivo_nome).catch((e) => avisar(e.message, "erro"));
  return (
    <ul className="envios-pro">
      {envios.map((d) => (
        <li key={d.id}>
          <div className="envios-pro-linha">
            <Etiqueta tipo={COR_STATUS[d.status]}>{ICONE_STATUS[d.status]} {d.status_rotulo}</Etiqueta>
            <span className="envios-pro-nome"><strong>{d.documento}</strong> <span className="suave">{descricaoArquivo(d)}</span></span>
            {!d.nao_aplicavel && <button type="button" className="botao botao-pequeno" onClick={() => abrir(d)}>⬇ Abrir</button>}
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
