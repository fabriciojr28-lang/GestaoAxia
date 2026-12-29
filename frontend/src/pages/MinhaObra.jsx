import { Fragment, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api";
import { Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, useDados } from "../components/ui";
import { Barras, Indicador, SeletorVisao, contar, useVisao } from "../components/Graficos";
import { useApp } from "../contexto";
import Icone from "../components/Icone";
import { AtualizarPlano } from "../components/PlanoTecnico";
import { EnviosTecnico, ModalProTecnico, ProNovosTecnico } from "../components/ProTecnico";
import { dataBR, hojeISO, num, pct } from "../util";

const COR_OBRA = { EM_ANDAMENTO: "verde", RETIRADA_PENDENCIA: "amarela", PARALISADA: "vermelha", A_INICIAR: "azul", FINALIZADO: "neutra" };
const COR_CRITICIDADE = { Alto: "vermelha", Moderado: "laranja", Baixo: "neutra" };
const COR_STATUS = { EXECUCAO: "azul", VERIFICACAO: "roxa", CONCLUIDO: "verde" };
const COR_SITUACAO = { MOBILIZADO: "verde", FOLGA: "amarela", FERIAS: "amarela", AFASTADO: "laranja", DESMOBILIZADO: "vermelha" };
const COR_DOC = { OK: "verde", PENDENTE: "laranja", A_VALIDAR: "amarela", NA: "neutra" };
const COR_PRO = { Completo: "verde", Incompleto: "laranja", "Sem evidência": "vermelha", "Não aplicável": "neutra" };
const SIGLA_DOC = { apr: "APR", pex: "PEX", cr: "CR", lista_forum: "FOR", lista_rpac: "RPAC", forum_aprovacao: "APROV" };
const CRITICIDADES = ["Alto", "Moderado", "Baixo"];
const STATUS_PLANO = { EXECUCAO: "Execução", VERIFICACAO: "Verificação", CONCLUIDO: "Concluído" };
const FILTRO_STATUS = { ABERTOS: "Em aberto", EXECUCAO: "Execução", VERIFICACAO: "Verificação", CONCLUIDO: "Concluído", TODOS: "Todos" };
const FAIXAS = ["No prazo", "1 a 7 dias", "8 a 15 dias", "16 a 30 dias", "Mais de 30 dias"];
const STATUS_PRO = ["Completo", "Incompleto", "Sem evidência", "Não aplicável"];
const IDADES = ["Até 7 dias", "8 a 30 dias", "31 a 90 dias", "Mais de 90 dias"];

function Dado({ rotulo, children }) {
  return (
    <div className="ficha-dado">
      <span className="ficha-rotulo">{rotulo}</span>
      <span className="ficha-valor">{children || <span className="suave">—</span>}</span>
    </div>
  );
}

const periodo = (v) => (v.data_inicio === v.data_fim ? dataBR(v.data_inicio) : `${dataBR(v.data_inicio)} a ${dataBR(v.data_fim)}`);
const dataHora = (iso) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
const diasEntre = (de, ate) => Math.round((new Date(`${ate}T00:00:00`) - new Date(`${de}T00:00:00`)) / 86400000);
const emDias = (n) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE");
};
const faixaDe = (p) => {
  if (p.status === "CONCLUIDO") return "";
  const d = p.dias_atraso;
  return !d ? FAIXAS[0] : d <= 7 ? FAIXAS[1] : d <= 15 ? FAIXAS[2] : d <= 30 ? FAIXAS[3] : FAIXAS[4];
};
const idadeDe = (p, hoje) => {
  const d = diasEntre(p.aberta_em.slice(0, 10), hoje);
  return d <= 7 ? IDADES[0] : d <= 30 ? IDADES[1] : d <= 90 ? IDADES[2] : IDADES[3];
};
const mesDe = (iso) => {
  const [a, m] = iso.split("-");
  return `${m}/${a}`;
};
/** Últimos n meses (mm/aaaa), do mais antigo ao atual: o eixo do gráfico de PRO por mês. */
const ultimosMeses = (n) => Array.from({ length: n }, (_, i) => {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() - (n - 1 - i));
  return `${String(d.getMonth() + 1).padStart(2, "0")}/${d.getFullYear()}`;
});
/** Filtro de clique nos gráficos: clicar de novo na mesma barra limpa. */
const alternar = (setF, campo) => (v) => setF((f) => ({ ...f, [campo]: f[campo] === v ? "" : v }));

function Grafico({ titulo, nota, children }) {
  return (
    <div className="cartao">
      <h3>{titulo}{nota && <span className="suave"> · {nota}</span>}</h3>
      {children}
    </div>
  );
}

function EditarEfetivo({ atual, ativoId, aoFechar, aoSalvar }) {
  const [valor, setValor] = useState(atual ?? "");
  const [erro, setErro] = useState("");
  async function salvar(e) {
    e.preventDefault();
    try {
      await api("/minha-obra/efetivo", { method: "PUT", params: { ativo_id: ativoId }, body: { efetivo: valor === "" ? null : Number(valor) } });
      avisar("Efetivo atualizado. A alteração fica registrada no histórico.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }
  return (
    <form className="form-coluna" onSubmit={salvar}>
      <Campo rotulo="Efetivo da obra (trabalhadores hoje)" dica={`Valor atual: ${atual ?? "não informado"}. O coordenador e a gestão veem quem alterou e quando.`}>
        <input type="number" min={0} max={100000} step={1} inputMode="numeric" value={valor} required
          onChange={(e) => setValor(e.target.value)} />
      </Campo>
      <Erro>{erro}</Erro>
      <div className="acoes">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">Salvar efetivo</button>
      </div>
    </form>
  );
}


/** Início → energização → finalização, com o "hoje" marcado. */
function LinhaDoTempo({ a }) {
  const hoje = hojeISO();
  const marcos = [["Início da obra", a.inicio_obra], ["Energização prevista", a.energizacao_prevista], ["Finalização da obra", a.finalizacao_obra]]
    .filter(([, d]) => d);
  if (!marcos.length) return <p className="suave obra-sem-datas">Datas da obra ainda não informadas.</p>;
  const de = marcos[0][1];
  const ate = marcos[marcos.length - 1][1];
  const total = Math.max(1, diasEntre(de, ate));
  const pos = (d) => Math.min(100, Math.max(0, (diasEntre(de, d) / total) * 100));
  const avanco = marcos.length > 1 ? pos(hoje) : null;
  const falta = (d, nome) => {
    const n = diasEntre(hoje, d);
    return n > 0 ? `faltam ${num(n)} dia(s) para a ${nome}` : n === 0 ? `${nome} prevista para hoje` : `${nome} prevista há ${num(-n)} dia(s)`;
  };
  const destaque = a.energizacao_prevista && a.energizacao_prevista >= hoje
    ? falta(a.energizacao_prevista, "energização")
    : a.finalizacao_obra ? falta(a.finalizacao_obra, "finalização") : null;
  return (
    <div className="obra-tempo">
      {avanco !== null && (
        <div className="obra-trilho" role="img" aria-label={`Andamento do prazo da obra: ${Math.round(avanco)}%`}>
          <span className="obra-avanco" style={{ width: `${avanco}%` }} />
          {marcos.map(([nome, d]) => <span key={nome} className="obra-marco" style={{ left: `${pos(d)}%` }} title={`${nome}: ${dataBR(d)}`} />)}
          {hoje > de && hoje < ate && <span className="obra-hoje" style={{ left: `${avanco}%` }} title={`Hoje: ${dataBR(hoje)}`} />}
        </div>
      )}
      <div className="obra-marcos">
        {marcos.map(([nome, d]) => (
          <div key={nome}><span className="ficha-rotulo">{nome}</span><span className="forte">{dataBR(d)}</span></div>
        ))}
      </div>
      {destaque && <p className="obra-destaque">{destaque.charAt(0).toUpperCase() + destaque.slice(1)}</p>}
    </div>
  );
}

function CabecalhoObra({ a, opcoes }) {
  return (
    <header className="obra-cabecalho">
      <div className="obra-titulo">
        <span className="obra-sobre">Minha obra</span>
        <h1>{a.nome}{a.situacao_obra && <Etiqueta tipo={COR_OBRA[a.situacao_obra]}>{opcoes.situacoes_obra?.[a.situacao_obra]}</Etiqueta>}</h1>
        <p className="subtitulo">
          {[a.numero_contrato && `Contrato ${a.numero_contrato}`, opcoes.tipos_engenharia?.[a.tipo_engenharia],
            [a.municipio, a.uf].filter(Boolean).join(" / "), a.construtora].filter(Boolean).join(" · ")}
        </p>
      </div>
      <LinhaDoTempo a={a} />
    </header>
  );
}

// ------------------------------------------------------------------ aba Ativo

function Resumo({ rotulo, valor, detalhe, cor, aoClicar }) {
  return (
    <button type="button" className={`obra-resumo${cor ? ` obra-resumo-${cor}` : ""}`} onClick={aoClicar}>
      <span className="ficha-rotulo">{rotulo}</span>
      <span className="obra-resumo-valor">{valor}</span>
      <span className="suave">{detalhe}</span>
      <span className="obra-resumo-ir">Ver →</span>
    </button>
  );
}

function AbaAtivo({ dados, opcoes, aoMudar, irPara }) {
  const a = dados.ativo;
  const [editando, setEditando] = useState(false);
  const hoje = hojeISO();
  const abertos = dados.planos.filter((p) => p.status !== "CONCLUIDO");
  const fora = abertos.filter((p) => p.fora_do_prazo).length;
  const aplic = dados.pro.filter((r) => r.aderencia != null);
  const aderencia = aplic.length ? aplic.reduce((s, r) => s + r.aderencia, 0) / aplic.length : null;
  const proAberto = dados.pro.filter((r) => r.documentos_em_aberto.length).length;
  const vencidas = dados.pendencias.filter((p) => p.vencida).length;
  const presentes = dados.equipe.filter((e) => e.situacao === "MOBILIZADO").length;
  return (
    <>
      <div className="obra-resumos">
        <div className="obra-resumo obra-resumo-efetivo">
          <span className="ficha-rotulo">Efetivo da obra</span>
          <span className="obra-resumo-valor">{a.efetivo != null ? num(a.efetivo) : "—"}</span>
          <span className="suave">{a.efetivo != null ? "trabalhadores hoje" : "não informado"}</span>
          <button type="button" className="botao botao-pequeno botao-primario" onClick={() => setEditando(true)}>Atualizar efetivo</button>
        </div>
        <Resumo rotulo="Planos de ação" valor={num(abertos.length)} cor={fora ? "vermelha" : abertos.length ? "" : "verde"}
          detalhe={abertos.length ? `em aberto · ${fora} fora do prazo` : "nenhum em aberto"} aoClicar={() => irPara("planos")} />
        <Resumo rotulo="PRO" valor={pct(aderencia)} cor={proAberto ? "laranja" : dados.pro.length ? "verde" : ""}
          detalhe={dados.pro.length ? `aderência · ${proAberto} com documento em aberto` : "nenhum registro"} aoClicar={() => irPara("pro")} />
        <Resumo rotulo="Pendências" valor={num(dados.pendencias.length)} cor={vencidas ? "vermelha" : dados.pendencias.length ? "laranja" : "verde"}
          detalhe={dados.pendencias.length ? `em aberto · ${vencidas} vencida(s)` : "nenhuma em aberto"} aoClicar={() => irPara("pendencias")} />
      </div>

      <div className="grade-2">
        <div className="cartao">
          <h3>Dados do ativo</h3>
          <div className="ficha">
            <Dado rotulo="Nº do contrato">{a.numero_contrato}</Dado>
            <Dado rotulo="Engenharia">{opcoes.tipos_engenharia?.[a.tipo_engenharia]}</Dado>
            <Dado rotulo="Local">{[a.municipio, a.uf].filter(Boolean).join(" / ")}</Dado>
            <Dado rotulo="Construtora">{a.construtora}</Dado>
            <Dado rotulo="Situação">{a.situacao_obra && <Etiqueta tipo={COR_OBRA[a.situacao_obra]}>{opcoes.situacoes_obra?.[a.situacao_obra]}</Etiqueta>}</Dado>
            <Dado rotulo="Efetivo">{a.efetivo != null && `${num(a.efetivo)} trabalhadores`}</Dado>
            <Dado rotulo="Início da obra">{a.inicio_obra && dataBR(a.inicio_obra)}</Dado>
            <Dado rotulo="Energização prevista">{a.energizacao_prevista && dataBR(a.energizacao_prevista)}</Dado>
            <Dado rotulo="Finalização da obra">{a.finalizacao_obra && dataBR(a.finalizacao_obra)}</Dado>
          </div>
          {a.observacoes && <p className="ficha-obs">{a.observacoes}</p>}
        </div>
        <div className="cartao">
          <h3>Contatos da obra</h3>
          <ul className="obra-contatos">
            <li><span className="ficha-rotulo">Coordenador SST</span>
              {a.coordenador ? <><span className="forte">{a.coordenador.nome}</span>
                {a.coordenador.email && <a href={`mailto:${a.coordenador.email}`}>{a.coordenador.email}</a>}</> : <span className="suave">—</span>}</li>
            <li><span className="ficha-rotulo">Gestor Axia</span>
              <span className="forte">{a.gestor_axia || "—"}</span>
              {a.telefone_gestor_axia && <a href={`tel:${a.telefone_gestor_axia.replace(/[^\d+]/g, "")}`}>{a.telefone_gestor_axia}</a>}</li>
            <li><span className="ficha-rotulo">Fiscalização</span>
              <span className="forte">{a.gestor_fiscalizacao || "—"}</span>
              {a.telefone_fiscalizacao && <a href={`tel:${a.telefone_fiscalizacao.replace(/[^\d+]/g, "")}`}>{a.telefone_fiscalizacao}</a>}</li>
          </ul>
        </div>
        <div className="cartao">
          <h3>Técnicos SST na obra <span className="suave">· {presentes} de {dados.equipe.length} mobilizado(s) hoje</span></h3>
          <ul className="lista-simples">
            {dados.equipe.map((e) => (
              <li key={e.id}>
                <span className="forte">{e.nome}</span>
                <span className="suave">{e.funcao}</span>
                <Etiqueta tipo={COR_SITUACAO[e.situacao]}>{opcoes.situacoes_colaborador?.[e.situacao]}</Etiqueta>
              </li>
            ))}
          </ul>
        </div>
        <div className="cartao">
          <h3>Próximas visitas do coordenador <span className="suave">· 60 dias</span></h3>
          {dados.visitas.length ? (
            <ul className="lista-simples">
              {dados.visitas.map((v, i) => (
                <li key={i}>
                  <span className="forte">{periodo(v)}</span>
                  {v.data_inicio <= hoje ? <Etiqueta tipo="verde">em andamento</Etiqueta>
                    : <span className="suave">em {num(diasEntre(hoje, v.data_inicio))} dia(s)</span>}
                  {v.observacoes && <span className="suave">{v.observacoes}</span>}
                </li>
              ))}
            </ul>
          ) : <p className="suave">Nenhuma visita marcada nos próximos 60 dias.</p>}
        </div>
      </div>
      <Modal titulo="Atualizar efetivo da obra" aberto={editando} aoFechar={() => setEditando(false)} largura={440}>
        {editando && <EditarEfetivo atual={a.efetivo} ativoId={a.id} aoFechar={() => setEditando(false)}
          aoSalvar={() => { setEditando(false); aoMudar(); }} />}
      </Modal>
    </>
  );
}

// ------------------------------------------------------------------ aba Planos de ação

const PLANO_VAZIO = { status: "ABERTOS", criticidade: "", faixa: "", tema: "", contratada: "", busca: "" };

function AbaPlanos({ planos, aoMudar }) {
  const [visao, setVisao] = useVisao("tecnico_planos", "dashboard");
  const [f, setF] = useState(PLANO_VAZIO);
  const [aberta, setAberta] = useState(null);
  const troca = (c) => (v) => setF((x) => ({ ...x, [c]: v }));
  const hoje = hojeISO();
  const semana = emDias(7);

  const porStatus = planos.filter((p) => f.status === "TODOS" || (f.status === "ABERTOS" ? p.status !== "CONCLUIDO" : p.status === f.status));
  const filtrados = porStatus.filter((p) => (!f.criticidade || p.criticidade === f.criticidade) && (!f.faixa || faixaDe(p) === f.faixa)
    && (!f.tema || p.tema === f.tema) && (!f.contratada || (p.contratada || "Não informada") === f.contratada));
  const termo = f.busca.trim().toLowerCase();
  const naLista = filtrados.filter((p) => !termo
    || `${p.id_pa} ${p.descricao} ${p.plano} ${p.requisito} ${p.tema} ${p.contratada} ${p.executor} ${p.area_avaliada}`.toLowerCase().includes(termo));

  const abertos = planos.filter((p) => p.status !== "CONCLUIDO");
  const fora = abertos.filter((p) => p.fora_do_prazo);
  const vencem = abertos.filter((p) => p.data_prazo && p.data_prazo >= hoje && p.data_prazo <= semana);
  const temFiltro = JSON.stringify({ ...f, busca: "" }) !== JSON.stringify({ ...PLANO_VAZIO, busca: "" });
  const temas = new Set(filtrados.map((p) => p.tema).filter(Boolean)).size;
  const aguardando = planos.filter((p) => p.solicitacao?.situacao === "PENDENTE").length;

  if (!planos.length) return <Vazio>Nenhum plano de ação registrado nesta obra.</Vazio>;
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Em aberto" valor={num(abertos.length)}
          detalhe={`${num(abertos.filter((p) => p.status === "EXECUCAO").length)} em execução · ${num(abertos.filter((p) => p.status === "VERIFICACAO").length)} em verificação`} />
        <Indicador rotulo="Fora do prazo" valor={num(fora.length)} destaque={fora.length ? "vermelha" : "verde"}
          detalhe={abertos.length ? `${Math.round((fora.length / abertos.length) * 100)}% dos abertos` : null} />
        <Indicador rotulo="Criticidade alta" valor={num(abertos.filter((p) => p.criticidade === "Alto").length)}
          destaque={abertos.some((p) => p.criticidade === "Alto") ? "laranja" : ""} detalhe="em aberto" />
        <Indicador rotulo="Vencem em 7 dias" valor={num(vencem.length)} destaque={vencem.length ? "amarela" : ""} />
        <Indicador rotulo="Aguardando o coordenador" valor={num(aguardando)} destaque={aguardando ? "amarela" : ""}
          detalhe="atualizações enviadas por você e a equipe" />
        <Indicador rotulo="Concluídos" valor={num(planos.length - abertos.length)} destaque="verde" detalhe={`de ${num(planos.length)} no total`} />
      </div>

      <div className="obra-barra-ferramentas">
        <SeletorVisao visao={visao} aoMudar={setVisao} />
      </div>
      <div className="filtros">
        <Campo rotulo="Status"><Selecao valor={f.status} aoMudar={troca("status")} opcoes={FILTRO_STATUS} vazio={null} /></Campo>
        <Campo rotulo="Criticidade"><Selecao valor={f.criticidade} aoMudar={troca("criticidade")} opcoes={CRITICIDADES} vazio="Todas" /></Campo>
        <Campo rotulo="Atraso"><Selecao valor={f.faixa} aoMudar={troca("faixa")} opcoes={FAIXAS} vazio="Todos" /></Campo>
        {visao === "lista" && (
          <Campo rotulo="Buscar"><input type="search" value={f.busca} placeholder="ID, descrição, tema, executor…" onChange={(e) => troca("busca")(e.target.value)} /></Campo>
        )}
        {temFiltro && <button type="button" className="botao botao-pequeno" onClick={() => setF((x) => ({ ...PLANO_VAZIO, busca: x.busca }))}>Limpar filtros</button>}
      </div>

      {visao === "dashboard" ? (
        <div className="grade-2">
          <Grafico titulo="Por criticidade" nota="clique para filtrar">
            <Barras itens={contar(filtrados, "criticidade", { ordem: CRITICIDADES })} total={filtrados.length} aoClicar={alternar(setF, "criticidade")}
              ativo={f.criticidade} unidade="plano(s)" vazio="Nenhum plano com estes filtros." />
          </Grafico>
          <Grafico titulo="Atraso dos planos em aberto" nota="clique para filtrar">
            <Barras itens={contar(filtrados.filter((p) => p.status !== "CONCLUIDO"), faixaDe, { ordem: FAIXAS })}
              total={filtrados.filter((p) => p.status !== "CONCLUIDO").length} aoClicar={alternar(setF, "faixa")} ativo={f.faixa}
              unidade="plano(s)" vazio="Nenhum plano em aberto com estes filtros." />
          </Grafico>
          <Grafico titulo="Por status">
            <Barras itens={contar(filtrados, "status_rotulo", { ordem: Object.values(STATUS_PLANO) })} total={filtrados.length}
              unidade="plano(s)" vazio="Nenhum plano com estes filtros." />
          </Grafico>
          <Grafico titulo="Por contratada" nota="clique para filtrar">
            <Barras itens={contar(filtrados, (p) => p.contratada || "Não informada", { limite: 8 })} total={filtrados.length}
              aoClicar={alternar(setF, "contratada")} ativo={f.contratada} unidade="plano(s)" vazio="Nenhum plano com estes filtros." />
          </Grafico>
          <Grafico titulo="Temas mais frequentes" nota={`${Math.min(10, temas)} de ${num(temas)} tema(s)`}>
            <Barras itens={contar(filtrados, "tema").slice(0, 10)} total={filtrados.length} aoClicar={alternar(setF, "tema")} ativo={f.tema}
              unidade="plano(s)" vazio="Sem tema informado." />
          </Grafico>
          <Grafico titulo="Por origem">
            <Barras itens={contar(filtrados, (p) => p.origem || "Não informada")} total={filtrados.length} unidade="plano(s)"
              vazio="Nenhum plano com estes filtros." />
          </Grafico>
        </div>
      ) : !naLista.length ? <Vazio>Nenhum plano com estes filtros.</Vazio> : (
        <div className="tabela-caixa">
          <p className="chip-total">{naLista.length} plano(s) · toque numa linha para ver a descrição completa e atualizar o status</p>
          <table className="tabela">
            <thead><tr><th>ID P.A</th><th>Tema / descrição</th><th>Criticidade</th><th>Prazo</th><th>Status</th><th>Contratada</th></tr></thead>
            <tbody>
              {naLista.map((p) => (
                <Fragment key={p.id}>
                  <tr className={`linha-clicavel${p.fora_do_prazo ? " linha-alerta" : ""}`} onClick={() => setAberta(aberta === p.id ? null : p.id)}>
                    <td className="nowrap">{p.id_pa}</td>
                    <td className="forte">{p.tema || p.requisito || p.descricao.slice(0, 90)}</td>
                    <td>{p.criticidade && <Etiqueta tipo={COR_CRITICIDADE[p.criticidade]}>{p.criticidade}</Etiqueta>}</td>
                    <td className="nowrap">{p.data_prazo ? dataBR(p.data_prazo) : "—"}
                      {p.dias_atraso > 0 && <div><Etiqueta tipo="vermelha">⚠ {p.dias_atraso} dia(s) de atraso</Etiqueta></div>}</td>
                    <td><Etiqueta tipo={COR_STATUS[p.status]}>{p.status_rotulo}</Etiqueta>
                      {p.solicitacao?.situacao === "PENDENTE" && <div><Etiqueta tipo="amarela">⏳ {p.solicitacao.status_proposto_rotulo} · aguardando aprovação</Etiqueta></div>}
                      {p.solicitacao?.situacao === "RECUSADA" && <div><Etiqueta tipo="vermelha">atualização recusada</Etiqueta></div>}</td>
                    <td className="suave">{p.contratada || "—"}</td>
                  </tr>
                  {aberta === p.id && (
                    <tr className="linha-detalhe">
                      <td colSpan={6}>
                        <div className="plano-detalhe">
                          <div>
                            <h4>Descrição do avaliador</h4>
                            <p className="pre">{p.descricao || "—"}</p>
                            <h4>Plano de ação</h4>
                            <p className="pre">{p.plano || "—"}</p>
                            {p.requisito && <><h4>Requisito avaliado</h4><p className="pre">{p.requisito}</p></>}
                            {p.andamento && <><h4>Andamento</h4><p className="pre">{p.andamento}</p></>}
                          </div>
                          <div className="suave pequeno plano-meta">
                            {[["Registro", dataBR(p.data_registro)], ["Origem", p.origem], ["Área", p.area_avaliada],
                              ["Executor", p.executor], ["Verificador", p.verificador], ["Cópia", p.responsaveis_copia],
                              ["Finalizado em", dataBR(p.data_conclusao || p.data_finalizado)],
                              ["Atualizado no sistema", p.atualizado_em && dataHora(p.atualizado_em)]]
                              .filter(([, v]) => v).map(([k, v]) => <div key={k}><strong>{k}:</strong> {v}</div>)}
                          </div>
                        </div>
                        <AtualizarPlano p={p} aoMudar={aoMudar} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ aba PRO

const PRO_VAZIO = { status: "", documento: "", contratada: "", busca: "" };

function AbaPro({ ativoId, registros, novos, opcoes, aoMudar }) {
  const [enviando, setEnviando] = useState(null); // o que o formulário de envio está tratando
  const [visao, setVisao] = useVisao("tecnico_pro", "dashboard");
  const [f, setF] = useState(PRO_VAZIO);
  const [aberta, setAberta] = useState(null);
  const troca = (c) => (v) => setF((x) => ({ ...x, [c]: v }));
  const filtrados = registros.filter((r) => (!f.status || r.status_documental === f.status)
    && (!f.documento || r.documentos_em_aberto.includes(f.documento)) && (!f.contratada || r.contratada === f.contratada));
  const termo = f.busca.trim().toLowerCase();
  const naLista = filtrados.filter((r) => !termo || `${r.atividade} ${r.contratada} ${r.proxima_acao} ${r.observacao}`.toLowerCase().includes(termo));

  const st = (s) => registros.filter((r) => r.status_documental === s).length;
  const aplic = registros.filter((r) => r.aderencia != null);
  const aderencia = aplic.length ? aplic.reduce((s, r) => s + r.aderencia, 0) / aplic.length : null;
  const vencidos = registros.filter((r) => r.prazo_vencido).length;
  const meses = ultimosMeses(6);
  const porMes = meses.map((m) => [m, filtrados.filter((r) => mesDe(r.data) === m).length]);
  const semMes = porMes.every(([, v]) => !v);
  const contratadas = [...new Set(registros.map((r) => r.contratada).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt-BR"));
  const docs = Object.values(opcoes.documentos_pro || {});
  const temFiltro = f.status || f.documento || f.contratada;

  const topo = (
    <>
      <div className="obra-barra-ferramentas">
        <button type="button" className="botao botao-primario" onClick={() => setEnviando({})}>+ Novo PRO</button>
        <span className="suave pequeno">Para completar um PRO que já existe, abra-o na lista e use “Enviar documentos”.</span>
      </div>
      <ProNovosTecnico novos={novos} aoAbrir={setEnviando} />
      <ModalProTecnico alvo={enviando} ativoId={ativoId} aoFechar={() => setEnviando(null)} aoEnviar={() => { setEnviando(null); aoMudar(); }} />
    </>
  );

  if (!registros.length) return <>{topo}<Vazio>Nenhum registro de PRO aprovado nesta obra.</Vazio></>;
  return (
    <>
      {topo}
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Registros de PRO" valor={num(registros.length)} detalhe={`${contratadas.length} contratada(s)`} />
        <Indicador rotulo="Completos" valor={num(st("Completo"))} destaque="verde"
          detalhe={`${Math.round((st("Completo") / registros.length) * 100)}% dos registros`} />
        <Indicador rotulo="Incompletos" valor={num(st("Incompleto"))} destaque={st("Incompleto") ? "laranja" : ""} />
        <Indicador rotulo="Sem evidência" valor={num(st("Sem evidência"))} destaque={st("Sem evidência") ? "vermelha" : ""} />
        <Indicador rotulo="Aderência média" valor={pct(aderencia)} detalhe="documentos OK / aplicáveis" />
        <Indicador rotulo="Prazo vencido" valor={num(vencidos)} destaque={vencidos ? "vermelha" : "verde"} />
      </div>

      <div className="obra-barra-ferramentas">
        <SeletorVisao visao={visao} aoMudar={setVisao} />
      </div>
      <div className="filtros">
        <Campo rotulo="Situação"><Selecao valor={f.status} aoMudar={troca("status")} opcoes={STATUS_PRO} vazio="Todas" /></Campo>
        <Campo rotulo="Documento em aberto"><Selecao valor={f.documento} aoMudar={troca("documento")} opcoes={docs} vazio="Qualquer" /></Campo>
        {contratadas.length > 1 && <Campo rotulo="Contratada"><Selecao valor={f.contratada} aoMudar={troca("contratada")} opcoes={contratadas} vazio="Todas" /></Campo>}
        {visao === "lista" && (
          <Campo rotulo="Buscar"><input type="search" value={f.busca} placeholder="Atividade, próxima ação…" onChange={(e) => troca("busca")(e.target.value)} /></Campo>
        )}
        {temFiltro && <button type="button" className="botao botao-pequeno" onClick={() => setF((x) => ({ ...PRO_VAZIO, busca: x.busca }))}>Limpar filtros</button>}
      </div>

      {visao === "dashboard" ? (
        <div className="grade-2">
          <Grafico titulo="Situação documental" nota="clique para filtrar">
            <Barras itens={contar(filtrados, "status_documental", { ordem: STATUS_PRO })} total={filtrados.length}
              aoClicar={alternar(setF, "status")} ativo={f.status} unidade="registro(s)" vazio="Nenhum registro com estes filtros." />
          </Grafico>
          <Grafico titulo="Documentos em aberto" nota="quantas vezes cada um falta · clique para filtrar">
            <Barras itens={contar(filtrados.flatMap((r) => r.documentos_em_aberto.map((d) => ({ d }))), "d")} total={filtrados.length}
              aoClicar={alternar(setF, "documento")} ativo={f.documento} unidade="registro(s)" vazio="Nenhum documento em aberto." />
          </Grafico>
          <Grafico titulo="Registros por mês" nota="últimos 6 meses">
            <Barras itens={semMes ? [] : porMes} total={filtrados.length} unidade="registro(s)" vazio="Nenhum registro nos últimos 6 meses." />
          </Grafico>
          <Grafico titulo="Por contratada" nota="clique para filtrar">
            <Barras itens={contar(filtrados, "contratada", { limite: 8 })} total={filtrados.length} aoClicar={alternar(setF, "contratada")}
              ativo={f.contratada} unidade="registro(s)" vazio="Nenhum registro com estes filtros." />
          </Grafico>
        </div>
      ) : !naLista.length ? <Vazio>Nenhum registro com estes filtros.</Vazio> : (
        <div className="tabela-caixa">
          <p className="chip-total">{naLista.length} registro(s) de PRO · toque numa linha para ver o detalhe</p>
          <table className="tabela">
            <thead><tr><th>Data</th><th>Atividade</th><th>Contratada</th><th>Documentos</th><th>Situação</th><th>Próxima ação</th></tr></thead>
            <tbody>
              {naLista.map((r) => (
                <Fragment key={r.id}>
                  <tr className={`linha-clicavel${r.prazo_vencido ? " linha-alerta" : ""}`} onClick={() => setAberta(aberta === r.id ? null : r.id)}>
                    <td className="nowrap">{dataBR(r.data)}</td>
                    <td className="forte">{r.atividade}</td>
                    <td className="suave">{r.contratada}</td>
                    <td>
                      <div className="docs-mini">
                        {Object.entries(SIGLA_DOC).map(([campo, sigla]) => (
                          <Etiqueta key={campo} tipo={COR_DOC[r.documentos[campo]]}
                            titulo={`${opcoes.documentos_pro?.[campo] || sigla}: ${opcoes.situacoes_doc?.[r.documentos[campo]] || r.documentos[campo]}`}>{sigla}</Etiqueta>
                        ))}
                      </div>
                    </td>
                    <td><Etiqueta tipo={COR_PRO[r.status_documental]}>{r.status_documental}</Etiqueta>
                      {r.prazo_vencido && <div><Etiqueta tipo="vermelha">prazo vencido</Etiqueta></div>}</td>
                    <td className="suave">{r.proxima_acao || "—"}</td>
                  </tr>
                  {aberta === r.id && (
                    <tr className="linha-detalhe">
                      <td colSpan={6}>
                        <div className="plano-detalhe">
                          <div>
                            <h4>Documentos</h4>
                            <ul className="pro-docs">
                              {Object.keys(SIGLA_DOC).map((campo) => (
                                <li key={campo}><span>{opcoes.documentos_pro?.[campo] || SIGLA_DOC[campo]}</span>
                                  <Etiqueta tipo={COR_DOC[r.documentos[campo]]}>{opcoes.situacoes_doc?.[r.documentos[campo]] || r.documentos[campo]}</Etiqueta></li>
                              ))}
                            </ul>
                            {r.observacao && <><h4>Observação</h4><p className="pre">{r.observacao}</p></>}
                          </div>
                          <div className="suave pequeno plano-meta">
                            {[["Aderência", r.aderencia != null && pct(r.aderencia)], ["Próxima ação", r.proxima_acao],
                              ["Responsável", r.responsavel_acao], ["Prazo", dataBR(r.prazo)],
                              ["Em aberto", r.documentos_em_aberto.join(", ")]]
                              .filter(([, v]) => v).map(([k, v]) => <div key={k}><strong>{k}:</strong> {v}</div>)}
                          </div>
                        </div>
                        <div className="plano-tecnico">
                          {r.envios.length > 0 && <EnviosTecnico envios={r.envios} />}
                          <button type="button" className="botao botao-primario" onClick={() => setEnviando({ registro: r })}>Enviar documentos</button>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ aba Pendências

function AbaPendencias({ pendencias, resolvidas }) {
  const [visao, setVisao] = useVisao("tecnico_pendencias", "lista");
  const [f, setF] = useState({ categoria: "", idade: "" });
  const hoje = hojeISO();
  const filtradas = pendencias.filter((p) => (!f.categoria || p.categoria === f.categoria) && (!f.idade || idadeDe(p, hoje) === f.idade));
  const vencidas = pendencias.filter((p) => p.vencida).length;
  const antigas = pendencias.filter((p) => diasEntre(p.aberta_em.slice(0, 10), hoje) > 30).length;
  const categorias = [...new Set(pendencias.map((p) => p.categoria))].sort((a, b) => a.localeCompare(b, "pt-BR"));
  return (
    <>
      <div className="indicadores indicadores-obra">
        <Indicador rotulo="Em aberto" valor={num(pendencias.length)} destaque={pendencias.length ? "laranja" : "verde"} />
        <Indicador rotulo="Prazo vencido" valor={num(vencidas)} destaque={vencidas ? "vermelha" : "verde"} />
        <Indicador rotulo="Abertas há mais de 30 dias" valor={num(antigas)} destaque={antigas ? "amarela" : ""} />
        <Indicador rotulo="Resolvidas em 90 dias" valor={num(resolvidas)} destaque="verde" detalhe="resolvidas ou justificadas" />
      </div>
      {!pendencias.length ? <Vazio>Nenhuma pendência aberta nesta obra. 👍</Vazio> : (
        <>
          <div className="obra-barra-ferramentas">
            <SeletorVisao visao={visao} aoMudar={setVisao} />
          </div>
          <div className="filtros">
            <Campo rotulo="Tipo"><Selecao valor={f.categoria} aoMudar={(v) => setF((x) => ({ ...x, categoria: v }))} opcoes={categorias} vazio="Todos" /></Campo>
            <Campo rotulo="Aberta há"><Selecao valor={f.idade} aoMudar={(v) => setF((x) => ({ ...x, idade: v }))} opcoes={IDADES} vazio="Qualquer tempo" /></Campo>
            {(f.categoria || f.idade) && <button type="button" className="botao botao-pequeno" onClick={() => setF({ categoria: "", idade: "" })}>Limpar filtros</button>}
          </div>
          {visao === "dashboard" ? (
            <div className="grade-2">
              <Grafico titulo="Por tipo" nota="clique para filtrar">
                <Barras itens={contar(filtradas, "categoria")} total={filtradas.length} aoClicar={alternar(setF, "categoria")} ativo={f.categoria}
                  unidade="pendência(s)" vazio="Nenhuma pendência com estes filtros." />
              </Grafico>
              <Grafico titulo="Há quanto tempo estão abertas" nota="clique para filtrar">
                <Barras itens={contar(filtradas, (p) => idadeDe(p, hoje), { ordem: IDADES })} total={filtradas.length}
                  aoClicar={alternar(setF, "idade")} ativo={f.idade} unidade="pendência(s)" vazio="Nenhuma pendência com estes filtros." />
              </Grafico>
            </div>
          ) : !filtradas.length ? <Vazio>Nenhuma pendência com estes filtros.</Vazio> : (
            <div className="tabela-caixa">
              <p className="chip-total">{filtradas.length} pendência(s) aberta(s)</p>
              <table className="tabela">
                <thead><tr><th>Pendência</th><th>Tipo</th><th>Colaborador</th><th>Aberta em</th><th>Prazo</th></tr></thead>
                <tbody>
                  {filtradas.map((p) => (
                    <tr key={p.id} className={p.vencida ? "linha-alerta" : ""}>
                      <td className="forte">{p.titulo}{p.descricao && <div className="suave pequeno">{p.descricao}</div>}</td>
                      <td>{p.categoria}</td>
                      <td className="suave">{p.colaborador || "—"}</td>
                      <td className="nowrap">{dataBR(p.aberta_em)}</td>
                      <td className="nowrap">{p.prazo ? dataBR(p.prazo) : "—"}{p.vencida && <div><Etiqueta tipo="vermelha">vencida</Etiqueta></div>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}

const EDITAVEIS = ["telefone_corporativo", "telefone_pessoal", "email_pessoal", "uf_origem", "cidade_origem"];

function MeusDados({ opcoes, aoMudar }) {
  const { dados, erro, carregando, recarregar } = useDados("/meus-dados");
  const [form, setForm] = useState(null);
  const [falha, setFalha] = useState("");
  const [salvando, setSalvando] = useState(false);
  if (carregando && !dados) return <Carregando />;
  if (!dados) return <Erro>{erro}</Erro>;
  const editar = () => setForm(Object.fromEntries(EDITAVEIS.map((c) => [c, dados[c] || ""])));
  const muda = (c) => (e) => { setForm((f) => ({ ...f, [c]: e.target.value })); setFalha(""); };

  async function salvar(e) {
    e.preventDefault();
    setSalvando(true);
    try {
      await api("/meus-dados", { method: "PUT", body: form });
      avisar("Seus dados foram atualizados. A alteração fica registrada no histórico.");
      setForm(null);
      recarregar();
      aoMudar();
    } catch (err) {
      setFalha(err.message);
    } finally {
      setSalvando(false);
    }
  }

  return (
    <div className="grade-2 grade-sem-topo">
      <div className="cartao">
        <div className="cartao-topo">
          <h3>Meus dados de contato</h3>
          {!form && <button type="button" className="botao botao-pequeno botao-primario" onClick={editar}>Editar</button>}
        </div>
        {!form ? (
          <div className="ficha">
            <Dado rotulo="Telefone corporativo">{dados.telefone_corporativo}</Dado>
            <Dado rotulo="Telefone pessoal">{dados.telefone_pessoal}</Dado>
            <Dado rotulo="E-mail pessoal">{dados.email_pessoal}</Dado>
            <Dado rotulo="Estado de origem">{dados.uf_origem}</Dado>
            <Dado rotulo="Cidade de origem / residência">{dados.cidade_origem}</Dado>
          </div>
        ) : (
          <form className="grade-form" onSubmit={salvar}>
            <Campo rotulo="Telefone corporativo"><input type="tel" value={form.telefone_corporativo} maxLength={30} onChange={muda("telefone_corporativo")} /></Campo>
            <Campo rotulo="Telefone pessoal"><input type="tel" value={form.telefone_pessoal} maxLength={30} onChange={muda("telefone_pessoal")} /></Campo>
            <Campo rotulo="E-mail pessoal" largo><input type="email" value={form.email_pessoal} maxLength={200} onChange={muda("email_pessoal")} /></Campo>
            <Campo rotulo="Estado de origem"><input value={form.uf_origem} maxLength={40} onChange={muda("uf_origem")} /></Campo>
            <Campo rotulo="Cidade de origem / residência"><input value={form.cidade_origem} maxLength={100} onChange={muda("cidade_origem")} /></Campo>
            {falha && <div className="erro-bloco">{falha}</div>}
            <div className="acoes">
              <button type="button" className="botao" onClick={() => { setForm(null); setFalha(""); }}>Cancelar</button>
              <button className="botao botao-primario" disabled={salvando}>{salvando ? "Salvando…" : "Salvar meus dados"}</button>
            </div>
          </form>
        )}
      </div>
      <div className="cartao">
        <h3>Cadastro na empresa</h3>
        <p className="suave">Estes dados vêm do RH e do coordenador. Se algo estiver errado, avise o seu coordenador.</p>
        <div className="ficha">
          <Dado rotulo="Nome">{dados.nome}</Dado>
          <Dado rotulo="CPF">{dados.cpf}</Dado>
          <Dado rotulo="Matrícula">{dados.matricula}</Dado>
          <Dado rotulo="Função">{dados.funcao}</Dado>
          <Dado rotulo="E-mail corporativo (login)">{dados.email_corporativo}</Dado>
          <Dado rotulo="Admissão">{dados.data_admissao && dataBR(dados.data_admissao)}</Dado>
          <Dado rotulo="Situação">{dados.situacao && <Etiqueta tipo={COR_SITUACAO[dados.situacao]}>{opcoes.situacoes_colaborador?.[dados.situacao]}</Etiqueta>}</Dado>
          <Dado rotulo="Coordenador">{dados.coordenador}</Dado>
          <Dado rotulo="Obra atual">{dados.obra}</Dado>
          {dados.outras_obras && <Dado rotulo="Outros ativos que atende">{dados.outras_obras}</Dado>}
        </div>
      </div>
    </div>
  );
}

export function TabelaAlteracoes({ linhas, mostrarUsuario = true, mostrarRegistro = true }) {
  if (!linhas.length) return <Vazio>Nenhuma alteração registrada.</Vazio>;
  return (
    <div className="tabela-caixa">
      <p className="chip-total">{linhas.length} alteração(ões)</p>
      <table className="tabela">
        <thead>
          <tr>
            <th>Quando</th>{mostrarUsuario && <th>Quem</th>}{mostrarRegistro && <th>Registro</th>}
            <th>Campo</th><th>Antes</th><th>Depois</th>
          </tr>
        </thead>
        <tbody>
          {linhas.map((x) => (
            <tr key={x.id}>
              <td className="nowrap">{dataHora(x.em)}</td>
              {mostrarUsuario && <td>{x.usuario}{x.perfil === "tecnico" && <> <Etiqueta tipo="amarela">técnico</Etiqueta></>}</td>}
              {mostrarRegistro && <td><span className="suave">{x.entidade === "ativo" ? "Ativo" : "Colaborador"} · </span>{x.entidade_nome}</td>}
              <td className="forte">{x.campo}</td>
              <td className="suave">{x.valor_antigo || "(vazio)"}</td>
              <td>{x.valor_novo || <span className="suave">(vazio)</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Historico({ versao }) {
  const { dados, erro, carregando } = useDados("/alteracoes", { v: versao });
  if (carregando && !dados) return <Carregando />;
  return (
    <>
      <p className="suave">Tudo o que você alterou no sistema fica registrado aqui, com data, hora, o valor anterior e o novo. O seu coordenador e a gestão também veem este histórico.</p>
      <Erro>{erro}</Erro>
      {dados && <TabelaAlteracoes linhas={dados} mostrarUsuario={false} />}
    </>
  );
}

const COR_NOVIDADE = { ok: "verde", ruim: "vermelha", info: "azul" };
const ICONE_NOVIDADE = { ok: "✓", ruim: "✕", info: "●" };
const NOME_ABA = { pro: "PRO", planos: "Planos de ação", pendencias: "Pendências" };

/** Lista do que mudou. Com aoAbrir, cada linha leva à aba (e ao ativo) onde está. */
function Novidades({ titulo, itens, mostrarAtivo, aoAbrir, aoFechar }) {
  if (!itens.length) return null;
  return (
    <div className="cartao novidades" role="status">
      <div className="cartao-topo">
        <h3><Icone nome="sino" tamanho={17} /> {titulo}</h3>
        {aoFechar && <button type="button" className="botao botao-pequeno" onClick={aoFechar}>Ok, entendi</button>}
      </div>
      <ul>
        {itens.map((i) => (
          <li key={i.id}>
            <Etiqueta tipo={COR_NOVIDADE[i.tipo]}>{ICONE_NOVIDADE[i.tipo]} {NOME_ABA[i.aba]}</Etiqueta>
            <div className="novidades-texto">
              <span className="forte">{i.texto}</span>
              {i.detalhe && <span className="suave pequeno">{i.detalhe}</span>}
              <span className="suave pequeno">{mostrarAtivo && `${i.ativo} · `}{dataHora(i.em)}</span>
            </div>
            {aoAbrir && <button type="button" className="botao botao-pequeno" onClick={() => aoAbrir(i)}>Ver</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Perfil técnico: a obra em que ele está mobilizado, em abas (Ativo, Planos de ação, PRO, Pendências),
 *  cada uma com dashboard e lista só do ativo; mais os dados pessoais e o histórico de alterações. */
export default function MinhaObra() {
  const { opcoes } = useApp();
  const [aba, setAba] = useState("ativo");
  const [obraId, setObraId] = useState(""); // vazio = a principal; só há escolha com mais de um ativo
  const { dados, erro, carregando, recarregar } = useDados("/minha-obra", { ativo_id: obraId });
  const [versao, setVersao] = useState(0);
  const mudou = () => { recarregar(); setVersao((v) => v + 1); };
  const irPara = (k) => { setAba(k); window.scrollTo({ top: 0, behavior: "smooth" }); };

  const { novidades, buscarNovidades } = useOutletContext();
  const [recentes, setRecentes] = useState({ onde: "", itens: [] }); // o que acabou de ser visto, na aba aberta

  // abriu uma aba com novidade: mostra o que mudou no topo dela, atualiza os dados e marca como visto
  const ativoId = dados?.ativo?.id;
  const trocandoObra = Boolean(obraId) && String(ativoId) !== obraId;
  const naAba = trocandoObra ? [] : novidades.itens.filter((i) => i.ativo_id === ativoId && i.aba === aba);
  const chaveNaAba = naAba.map((i) => i.id).join("|");
  useEffect(() => {
    if (!chaveNaAba) return;
    const onde = `${ativoId}:${aba}`;
    setRecentes((r) => {
      const antes = r.onde === onde ? r.itens.filter((x) => !naAba.some((n) => n.id === x.id)) : [];
      return { onde, itens: [...naAba, ...antes] };
    });
    recarregar();
    api("/minha-obra/novidades/visto", { method: "POST", body: { ativo_id: ativoId, aba, ate: novidades.gerado_em } })
      .then(buscarNovidades).catch(() => {});
  }, [chaveNaAba, ativoId, aba]); // eslint-disable-line react-hooks/exhaustive-deps

  if (carregando && !dados) return <Carregando />;
  const a = dados?.ativo;
  const varias = (dados?.obras.length || 0) > 1;
  const novasEm = (filtro) => novidades.itens.filter(filtro).reduce((s, i) => s + i.qtd, 0);
  const abertos = (dados?.planos || []).filter((p) => p.status !== "CONCLUIDO").length;
  const pendencias = dados?.pendencias || [];
  const pro = dados?.pro || [];

  const abas = [
    ...(a ? [["ativo", "Ativo", null], ["planos", "Planos de ação", abertos], ["pro", "PRO", pro.length],
      ["pendencias", "Pendências", pendencias.length]] : []),
    ["dados", "Meus dados", null], ["historico", "Minhas alterações", null],
  ];
  const abaAtual = abas.some(([k]) => k === aba) ? aba : abas[0][0];

  return (
    <section className="minha-obra">
      {a && dados.obras.length > 1 && (
        <div className="obra-seletor">
          <Campo rotulo={`Você atende ${dados.obras.length} ativos. Mostrando:`}>
            <Selecao valor={String(a.id)} aoMudar={setObraId} vazio={null} desabilitado={carregando}
              opcoes={dados.obras.map((o) => {
                const n = novasEm((i) => i.ativo_id === o.id);
                return { id: o.id, nome: `${o.nome}${o.principal ? " (principal)" : ""}${n ? ` · ${n} novidade(s)` : ""}` };
              })} />
          </Campo>
        </div>
      )}
      {a ? <CabecalhoObra a={a} opcoes={opcoes} /> : (
        <header className="pagina-topo">
          <div>
            <h1>Minha obra</h1>
            <p className="subtitulo">Consulta da obra em que você está mobilizado e dos seus dados.</p>
          </div>
        </header>
      )}
      <Erro>{erro}</Erro>
      {dados && !a && (
        <Vazio>Você não está vinculado a nenhuma obra no momento. Quando o seu coordenador registrar a sua mobilização, a obra aparece aqui.</Vazio>
      )}
      <nav className="obra-abas" role="tablist" aria-label="Seções da minha obra">
        {abas.map(([k, rotulo, n]) => {
          const daAba = novidades.itens.filter((i) => i.ativo_id === a?.id && i.aba === k);
          const novas = daAba.reduce((s, i) => s + i.qtd, 0);
          return (
          <button key={k} type="button" role="tab" aria-selected={abaAtual === k} className={abaAtual === k ? "ativa" : ""}
            onClick={() => setAba(k)}>
            {rotulo}{n != null && <span className="obra-abas-n">{num(n)}</span>}
            {novas > 0 && (
              <span className={`obra-abas-novo${daAba.some((i) => i.tipo === "ruim") ? " obra-abas-novo-ruim" : ""}`} title={`${novas} novidade(s)`}>
                <Icone nome="sino" tamanho={12} /> {num(novas)}
              </span>
            )}
          </button>
          );
        })}
      </nav>
      {abaAtual === "ativo" && a && (
        <Novidades titulo="Novidades para você" itens={novidades.itens} mostrarAtivo={varias}
          aoAbrir={(i) => { if (i.ativo_id !== a.id) setObraId(String(i.ativo_id)); irPara(i.aba); }} />
      )}
      {recentes.onde === `${a?.id}:${abaAtual}` && (
        <Novidades titulo="O que mudou desde a sua última visita" itens={recentes.itens} aoFechar={() => setRecentes({ onde: "", itens: [] })} />
      )}
      {abaAtual === "ativo" && a && <AbaAtivo key={a.id} dados={dados} opcoes={opcoes} aoMudar={mudou} irPara={irPara} />}
      {abaAtual === "planos" && <AbaPlanos key={a.id} planos={dados.planos} aoMudar={mudou} />}
      {abaAtual === "pro" && <AbaPro key={a.id} ativoId={a.id} registros={pro} novos={dados.pro_novos || []} opcoes={opcoes} aoMudar={mudou} />}
      {abaAtual === "pendencias" && <AbaPendencias key={a.id} pendencias={pendencias} resolvidas={dados.pendencias_resolvidas_90d || 0} />}
      {abaAtual === "dados" && <MeusDados opcoes={opcoes} aoMudar={mudou} />}
      {abaAtual === "historico" && <Historico versao={versao} />}
    </section>
  );
}
