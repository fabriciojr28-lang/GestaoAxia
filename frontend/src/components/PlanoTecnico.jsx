import { useEffect, useState } from "react";
import { api, urlDoArquivo } from "../api";
import { Campo, Erro, Etiqueta, Modal, Selecao, avisar, useDados } from "./ui";
import { dataBR, hojeISO } from "../util";

/**
 * Plano de ação atualizado pelo técnico da obra: o técnico envia o novo status (para concluir, a data e o print
 * do Obrasoft) e o coordenador do ativo aprova. Só depois da aprovação o plano muda nos dashboards gerais.
 */

const STATUS_TECNICO = { EXECUCAO: "Execução", VERIFICACAO: "Verificação", CONCLUIDO: "Concluído" };
const COR_SITUACAO = { PENDENTE: "amarela", APROVADA: "verde", RECUSADA: "vermelha", CANCELADA: "neutra" };
const ACEITOS = "image/png,image/jpeg,image/webp";
const MAX_MB = 10;
const dataHora = (iso) => (iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "");

/** Janela com o print do Obrasoft (o arquivo exige login, então vem pela API). */
export function VerPrint({ solicitacao, aoFechar }) {
  const [url, setUrl] = useState("");
  const [erro, setErro] = useState("");
  useEffect(() => {
    if (!solicitacao) return undefined;
    let local = "";
    setUrl("");
    setErro("");
    urlDoArquivo(`/solicitacoes-plano/${solicitacao.id}/print`)
      .then((u) => { local = u; setUrl(u); })
      .catch((e) => setErro(e.message));
    return () => local && URL.revokeObjectURL(local);
  }, [solicitacao]);
  if (!solicitacao) return null;
  return (
    <Modal titulo={`Print do Obrasoft · P.A ${solicitacao.id_pa || ""}`} aberto
      aoFechar={aoFechar} largura={1000}>
      <Erro>{erro}</Erro>
      {!url && !erro && <p className="suave">Carregando o print…</p>}
      {url && (
        <a href={url} target="_blank" rel="noreferrer" title="Abrir em tamanho real numa nova aba">
          <img className="print-grande" src={url} alt={`Print do Obrasoft enviado por ${solicitacao.solicitante}`} />
        </a>
      )}
      {url && <p className="suave pequeno">Enviado por {solicitacao.solicitante} em {dataHora(solicitacao.criada_em)} · toque na imagem para abrir em tamanho real.</p>}
    </Modal>
  );
}

/** Escolher, arrastar ou colar (Ctrl+V) o print da tela. */
function CampoPrint({ arquivo, aoMudar, jaEnviado }) {
  const [previa, setPrevia] = useState("");
  const [erro, setErro] = useState("");
  useEffect(() => {
    if (!arquivo) return setPrevia("");
    const u = URL.createObjectURL(arquivo);
    setPrevia(u);
    return () => URL.revokeObjectURL(u);
  }, [arquivo]);

  function usar(f) {
    if (!f) return;
    if (!ACEITOS.split(",").includes(f.type)) return setErro("Use uma imagem PNG, JPG ou WEBP.");
    if (f.size > MAX_MB * 1024 * 1024) return setErro(`A imagem passou de ${MAX_MB} MB.`);
    setErro("");
    // imagem colada vem sem nome útil: dá um nome com a extensão certa
    const ext = { "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp" }[f.type];
    aoMudar(f.name && f.name !== "image.png" ? f : new File([f], `print-obrasoft.${ext}`, { type: f.type }));
  }
  const colar = (e) => {
    const f = [...(e.clipboardData?.files || [])].find((x) => x.type.startsWith("image/"));
    if (f) { e.preventDefault(); usar(f); }
  };

  return (
    <div className="campo campo-largo">
      <span className="campo-rotulo">Print da tela do Obrasoft</span>
      <div className={`print-zona${arquivo ? " com-arquivo" : ""}`} tabIndex={0} onPaste={colar}
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); usar(e.dataTransfer.files?.[0]); }}>
        {previa ? <img src={previa} alt="Prévia do print" className="print-previa" /> : (
          <p>Clique aqui e cole o print (<kbd>Ctrl</kbd>+<kbd>V</kbd>), arraste a imagem ou escolha o arquivo.</p>
        )}
        <div className="linha">
          <label className="botao botao-pequeno">
            {arquivo ? "Trocar imagem" : "Escolher imagem"}
            <input type="file" accept={ACEITOS} hidden onChange={(e) => { usar(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          {arquivo && <button type="button" className="botao botao-pequeno" onClick={() => aoMudar(null)}>Remover</button>}
        </div>
      </div>
      <span className="campo-dica">
        {erro ? <span className="texto-alerta">{erro}</span>
          : jaEnviado && !arquivo ? "O print enviado antes continua valendo. Anexe outro só se quiser trocar."
            : `A tela do Obrasoft com o plano concluído, para o coordenador validar. PNG, JPG ou WEBP, até ${MAX_MB} MB.`}
      </span>
    </div>
  );
}

function FormAtualizar({ p, pendente, aoFechar, aoEnviar }) {
  const [status, setStatus] = useState(pendente?.status_proposto || (p.status === "CONCLUIDO" ? "VERIFICACAO" : "CONCLUIDO"));
  const [data, setData] = useState(pendente?.data_conclusao || hojeISO());
  const [andamento, setAndamento] = useState(pendente?.andamento || p.andamento || "");
  const [arquivo, setArquivo] = useState(null);
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  const concluir = status === "CONCLUIDO";
  const faltaPrint = concluir && !arquivo && !pendente?.tem_print;

  async function enviar(e) {
    e.preventDefault();
    if (faltaPrint) return setErro("Anexe o print da tela do Obrasoft com o plano concluído.");
    const corpo = new FormData();
    corpo.append("status", status);
    if (concluir) corpo.append("data_conclusao", data);
    corpo.append("andamento", andamento);
    if (arquivo) corpo.append("print_obrasoft", arquivo);
    setEnviando(true);
    try {
      await api(`/minha-obra/planos/${p.id}/solicitacao`, { method: "POST", body: corpo });
      avisar("Enviado para o coordenador aprovar. O plano muda nos painéis depois da aprovação.");
      aoEnviar();
    } catch (err) {
      setErro(err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="grade-form" onSubmit={enviar}>
      <Campo rotulo="Novo status"><Selecao valor={status} aoMudar={(v) => { setStatus(v); setErro(""); }} opcoes={STATUS_TECNICO} vazio={null} /></Campo>
      {concluir && (
        <Campo rotulo="Data da conclusão" dica="Quando o plano foi concluído na obra.">
          <input type="date" value={data} max={hojeISO()} min={p.data_registro || undefined} required onChange={(e) => setData(e.target.value)} />
        </Campo>
      )}
      <Campo rotulo={concluir ? "O que foi feito" : "Andamento"} largo>
        <textarea rows={3} maxLength={4000} value={andamento} onChange={(e) => setAndamento(e.target.value)}
          placeholder={concluir ? "Ex.: guarda-corpo instalado e conferido com a contratada." : "O que já foi feito, o que falta…"} />
      </Campo>
      {(concluir || arquivo) && <CampoPrint arquivo={arquivo} aoMudar={(f) => { setArquivo(f); setErro(""); }} jaEnviado={pendente?.tem_print} />}
      {erro && <div className="erro-bloco">{erro}</div>}
      <p className="suave pequeno campo-largo">O coordenador da obra recebe para aprovar. Até lá o plano continua como está nos painéis.</p>
      <div className="acoes">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario" disabled={enviando}>{enviando ? "Enviando…" : pendente ? "Reenviar para aprovação" : "Enviar para aprovação"}</button>
      </div>
    </form>
  );
}

/** Dentro do detalhe do plano, na Minha obra do técnico. */
export function AtualizarPlano({ p, aoMudar }) {
  const [aberto, setAberto] = useState(false);
  const [print, setPrint] = useState(null);
  const s = p.solicitacao;
  const pendente = s?.situacao === "PENDENTE" ? s : null;

  async function cancelar() {
    if (!window.confirm("Cancelar o envio? O plano continua como está.")) return;
    try {
      await api(`/minha-obra/planos/${p.id}/solicitacao`, { method: "DELETE" });
      avisar("Envio cancelado.");
      aoMudar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  return (
    <div className="plano-tecnico">
      {s && s.situacao !== "CANCELADA" && (
        <div className={`plano-solicitacao plano-solicitacao-${COR_SITUACAO[s.situacao]}`}>
          <div>
            <Etiqueta tipo={COR_SITUACAO[s.situacao]}>{s.situacao === "PENDENTE" ? "Aguardando o coordenador" : s.situacao_rotulo}</Etiqueta>
            <span>
              {s.situacao === "PENDENTE" ? "Você" : s.solicitante} informou <strong>{s.status_proposto_rotulo}</strong>
              {s.data_conclusao && <> em <strong>{dataBR(s.data_conclusao)}</strong></>} · enviado em {dataHora(s.criada_em)}
            </span>
          </div>
          {s.situacao !== "PENDENTE" && (
            <p>{s.situacao === "APROVADA" ? "Aprovado" : "Recusado"} por {s.decidida_por || "—"} em {dataHora(s.decidida_em)}
              {s.comentario && <>: <em>“{s.comentario}”</em></>}</p>
          )}
          <div className="linha">
            {s.tem_print && <button type="button" className="botao botao-pequeno" onClick={() => setPrint(s)}>Ver print</button>}
            {pendente && !aberto && <button type="button" className="botao botao-pequeno" onClick={() => setAberto(true)}>Corrigir envio</button>}
            {pendente && <button type="button" className="botao botao-pequeno botao-perigo" onClick={cancelar}>Cancelar envio</button>}
          </div>
        </div>
      )}
      {!aberto && !pendente && (
        <button type="button" className="botao botao-primario" onClick={() => setAberto(true)}>
          {p.status === "CONCLUIDO" ? "Atualizar status" : "Atualizar status / concluir"}
        </button>
      )}
      {aberto && (
        <div className="plano-tecnico-form">
          <h4>{pendente ? "Corrigir o envio" : "Atualizar o plano de ação"}</h4>
          <FormAtualizar p={p} pendente={pendente} aoFechar={() => setAberto(false)} aoEnviar={() => { setAberto(false); aoMudar(); }} />
        </div>
      )}
      <VerPrint solicitacao={print} aoFechar={() => setPrint(null)} />
    </div>
  );
}

function Decidir({ s, aoDecidir }) {
  const [recusando, setRecusando] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [salvando, setSalvando] = useState(false);
  async function decidir(aprovado) {
    setSalvando(true);
    try {
      await api(`/planos-acao/solicitacoes/${s.id}/decidir`, { method: "POST", body: { aprovado, comentario: aprovado ? "" : motivo } });
      avisar(aprovado ? `P.A ${s.id_pa} aprovado: já vale nos painéis.` : `P.A ${s.id_pa} recusado. O técnico vê o motivo.`);
      aoDecidir();
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setSalvando(false);
    }
  }
  if (recusando) {
    return (
      <div className="solicitacao-recusa">
        <textarea rows={2} maxLength={2000} value={motivo} placeholder="Motivo da recusa (o técnico vê)…" autoFocus
          onChange={(e) => setMotivo(e.target.value)} />
        <div className="linha">
          <button type="button" className="botao botao-pequeno" onClick={() => setRecusando(false)}>Voltar</button>
          <button type="button" className="botao botao-pequeno botao-perigo" disabled={salvando || motivo.trim().length < 3}
            onClick={() => decidir(false)}>Confirmar recusa</button>
        </div>
      </div>
    );
  }
  return (
    <div className="linha">
      <button type="button" className="botao botao-pequeno botao-primario" disabled={salvando} onClick={() => decidir(true)}>Aprovar</button>
      <button type="button" className="botao botao-pequeno botao-perigo" disabled={salvando} onClick={() => setRecusando(true)}>Recusar</button>
    </div>
  );
}

/** Card na tela Plano de Ação: o que os técnicos enviaram e aguarda o coordenador. */
export function SolicitacoesTecnicos({ aoDecidir }) {
  const { dados, recarregar } = useDados("/planos-acao/solicitacoes");
  const [print, setPrint] = useState(null);
  if (!dados?.length) return null;
  return (
    <div className="cartao cartao-aviso solicitacoes-plano">
      <h3>Atualizações dos técnicos aguardando aprovação · {dados.length}</h3>
      <p className="suave">Só depois de aprovadas elas mudam o plano e entram nos painéis. Confira o print do Obrasoft antes de aprovar uma conclusão.</p>
      <ul>
        {dados.map((s) => (
          <li key={s.id}>
            <div className="solicitacao-texto">
              <span><span className="forte">P.A {s.id_pa} · {s.ativo}</span>{s.tema && <span className="suave"> · {s.tema}</span>}</span>
              <div>
                <Etiqueta tipo="neutra">{s.status_atual_rotulo}</Etiqueta> → <Etiqueta tipo={s.status_proposto === "CONCLUIDO" ? "verde" : "azul"}>{s.status_proposto_rotulo}</Etiqueta>
                {s.data_conclusao && <span> concluído em <strong>{dataBR(s.data_conclusao)}</strong></span>}
              </div>
              {s.andamento && <p className="pre">{s.andamento}</p>}
              <span className="suave pequeno">Enviado por {s.solicitante} em {dataHora(s.criada_em)}{s.coordenador && ` · coordenador ${s.coordenador}`}</span>
            </div>
            <div className="solicitacao-acoes">
              {s.tem_print ? <button type="button" className="botao botao-pequeno" onClick={() => setPrint(s)}>🖼 Ver print</button>
                : <span className="suave pequeno">sem print</span>}
              {s.pode_decidir && <Decidir s={s} aoDecidir={() => { recarregar(); aoDecidir?.(); }} />}
            </div>
          </li>
        ))}
      </ul>
      <VerPrint solicitacao={print} aoFechar={() => setPrint(null)} />
    </div>
  );
}
