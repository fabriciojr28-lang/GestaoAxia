import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Modal, avisar } from "./ui";

/**
 * Botão que envia uma planilha .xlsx para a API e mostra o relatório da importação.
 * Usado em Ativos (Gestão de Ativos), PRO (Controle Evidências) e Ocorrências (13.Ocorrências).
 */
export default function Importar({ caminho, aoConcluir, rotulo = "Importar planilha", dica }) {
  const entrada = useRef(null);
  const [enviando, setEnviando] = useState(false);
  const [relatorio, setRelatorio] = useState(null);
  async function enviar(e) {
    const arquivo = e.target.files?.[0];
    e.target.value = "";
    if (!arquivo) return;
    setEnviando(true);
    try {
      const corpo = new FormData();
      corpo.append("arquivo", arquivo);
      const r = await api(caminho, { method: "POST", body: corpo });
      setRelatorio(r.relatorio);
      aoConcluir?.();
    } catch (err) {
      avisar(err.message, "erro");
    } finally {
      setEnviando(false);
    }
  }
  return (
    <>
      <input ref={entrada} type="file" accept=".xlsx" hidden onChange={enviar} />
      <button className="botao" title={dica} disabled={enviando} onClick={() => entrada.current?.click()}>
        {enviando ? "Importando…" : rotulo}
      </button>
      <Modal titulo="Planilha importada" aberto={Boolean(relatorio)} aoFechar={() => setRelatorio(null)} largura={560}>
        <pre className="relatorio">{relatorio?.join("\n")}</pre>
      </Modal>
    </>
  );
}

const dataHora = (iso) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });

/**
 * Campo de importação fixo na página: arraste a planilha ou clique para escolher.
 * Mostra quando, por quem e com qual arquivo a base foi atualizada pela última vez, e o relatório.
 */
export function PainelImportacao({ tipo, caminho, titulo, descricao, aoConcluir }) {
  const entrada = useRef(null);
  const [enviando, setEnviando] = useState(false);
  const [arrastando, setArrastando] = useState(false);
  const [ultima, setUltima] = useState(undefined);
  const [relatorio, setRelatorio] = useState(null);
  const [verRelatorio, setVerRelatorio] = useState(false);

  const carregar = () => api("/importacoes/ultima", { params: { tipo } }).then(setUltima).catch(() => setUltima(null));
  useEffect(() => { carregar(); }, [tipo]); // eslint-disable-line react-hooks/exhaustive-deps

  async function enviar(arquivo) {
    if (!arquivo) return;
    if (!arquivo.name.toLowerCase().endsWith(".xlsx")) {
      avisar("Envie a planilha em Excel (.xlsx).", "erro");
      return;
    }
    setEnviando(true);
    setRelatorio(null);
    try {
      const corpo = new FormData();
      corpo.append("arquivo", arquivo);
      const r = await api(caminho, { method: "POST", body: corpo });
      setRelatorio(r.relatorio);
      setVerRelatorio(true);
      avisar("Base atualizada com a planilha.");
      carregar();
      aoConcluir?.();
    } catch (err) {
      avisar(err.message, "erro");
    } finally {
      setEnviando(false);
    }
  }

  const linhas = relatorio || ultima?.relatorio;
  return (
    <div className="cartao importacao">
      <div className="importacao-topo">
        <div>
          <h3>{titulo}</h3>
          <p className="suave pequeno">{descricao}</p>
        </div>
        <p className="importacao-situacao pequeno">
          {ultima === undefined ? "…" : ultima
            ? <>Última atualização: <strong>{dataHora(ultima.importado_em)}</strong>{ultima.usuario && <> por {ultima.usuario}</>}<br /><span className="suave">{ultima.arquivo}</span></>
            : <span className="suave">Ainda não atualizada pela tela.</span>}
        </p>
      </div>
      <button type="button" className={`importacao-area${arrastando ? " arrastando" : ""}`} disabled={enviando}
        onClick={() => entrada.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setArrastando(true); }}
        onDragLeave={() => setArrastando(false)}
        onDrop={(e) => { e.preventDefault(); setArrastando(false); enviar(e.dataTransfer.files?.[0]); }}>
        {enviando
          ? <strong>Importando e atualizando a base…</strong>
          : <><strong>Arraste a planilha aqui</strong> ou clique para escolher o arquivo (.xlsx)</>}
      </button>
      <input ref={entrada} type="file" accept=".xlsx" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; enviar(f); }} />
      {linhas && (
        <div className="importacao-relatorio">
          <button type="button" className="link pequeno" onClick={() => setVerRelatorio(!verRelatorio)}>
            {verRelatorio ? "Ocultar relatório" : relatorio ? "Ver relatório desta importação" : "Ver relatório da última importação"}
          </button>
          {verRelatorio && <pre className="relatorio">{linhas.join("\n")}</pre>}
        </div>
      )}
    </div>
  );
}
