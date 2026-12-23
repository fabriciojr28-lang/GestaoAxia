import { useState } from "react";
import { api } from "../api";
import { Campo, Carregando, Erro, Etiqueta, Modal, Vazio, avisar, useDados } from "../components/ui";
import { Indicador } from "../components/Graficos";
import { useApp } from "../contexto";
import { dataBR, num } from "../util";

const COR_OBRA = { EM_ANDAMENTO: "verde", RETIRADA_PENDENCIA: "amarela", PARALISADA: "vermelha", A_INICIAR: "azul", FINALIZADO: "neutra" };
const COR_CRITICIDADE = { Alto: "vermelha", Moderado: "laranja", Baixo: "neutra" };
const COR_STATUS = { EXECUCAO: "azul", VERIFICACAO: "roxa", CONCLUIDO: "verde" };
const COR_SITUACAO = { MOBILIZADO: "verde", FOLGA: "amarela", FERIAS: "amarela", AFASTADO: "laranja", DESMOBILIZADO: "vermelha" };
const COR_DOC = { OK: "verde", PENDENTE: "laranja", A_VALIDAR: "amarela", NA: "neutra" };
const COR_PRO = { Completo: "verde", Incompleto: "laranja", "Sem evidência": "vermelha", "Não aplicável": "neutra" };
const SIGLA_DOC = { apr: "APR", pex: "PEX", cr: "CR", lista_forum: "FOR", lista_rpac: "RPAC", forum_aprovacao: "APROV" };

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

function EditarEfetivo({ atual, aoFechar, aoSalvar }) {
  const [valor, setValor] = useState(atual ?? "");
  const [erro, setErro] = useState("");
  async function salvar(e) {
    e.preventDefault();
    try {
      await api("/minha-obra/efetivo", { method: "PUT", body: { efetivo: valor === "" ? null : Number(valor) } });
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

function VisaoGeral({ dados, opcoes, aoMudar }) {
  const a = dados.ativo;
  const [editando, setEditando] = useState(false);
  return (
    <>
      <div className="grade-2 grade-sem-topo">
        <div className="cartao">
          <div className="cartao-topo">
            <h3>Informações gerais</h3>
            <button type="button" className="botao botao-pequeno" onClick={() => setEditando(true)}>Atualizar efetivo</button>
          </div>
          <div className="ficha">
            <Dado rotulo="Efetivo da obra">{a.efetivo != null && <span className="forte">{num(a.efetivo)} trabalhadores</span>}</Dado>
            <Dado rotulo="Nº do contrato">{a.numero_contrato}</Dado>
            <Dado rotulo="Engenharia">{opcoes.tipos_engenharia?.[a.tipo_engenharia]}</Dado>
            <Dado rotulo="Local">{[a.municipio, a.uf].filter(Boolean).join(" / ")}</Dado>
            <Dado rotulo="Situação">{a.situacao_obra && <Etiqueta tipo={COR_OBRA[a.situacao_obra]}>{opcoes.situacoes_obra?.[a.situacao_obra]}</Etiqueta>}</Dado>
            <Dado rotulo="Construtora">{a.construtora}</Dado>
            <Dado rotulo="Coordenador">{a.coordenador && <>{a.coordenador.nome}{a.coordenador.email && <span className="suave"> · {a.coordenador.email}</span>}</>}</Dado>
            <Dado rotulo="Gestor Axia">{[a.gestor_axia, a.telefone_gestor_axia].filter(Boolean).join(" · ")}</Dado>
            <Dado rotulo="Fiscalização">{[a.gestor_fiscalizacao, a.telefone_fiscalizacao].filter(Boolean).join(" · ")}</Dado>
            <Dado rotulo="Início da obra">{a.inicio_obra && dataBR(a.inicio_obra)}</Dado>
            <Dado rotulo="Energização prevista">{a.energizacao_prevista && dataBR(a.energizacao_prevista)}</Dado>
            <Dado rotulo="Finalização da obra">{a.finalizacao_obra && dataBR(a.finalizacao_obra)}</Dado>
          </div>
          {a.observacoes && <p className="ficha-obs">{a.observacoes}</p>}
        </div>
        <div className="cartao">
          <h3>Técnicos SST na obra</h3>
          <ul className="lista-simples">
            {dados.equipe.map((e) => (
              <li key={e.id}>
                <span className="forte">{e.nome}</span>
                <span className="suave">{e.funcao}</span>
                <Etiqueta tipo={COR_SITUACAO[e.situacao]}>{opcoes.situacoes_colaborador?.[e.situacao]}</Etiqueta>
              </li>
            ))}
          </ul>
          <h3 className="ficha-subtitulo">Próximas visitas do coordenador</h3>
          {dados.visitas.length ? (
            <ul className="lista-simples">
              {dados.visitas.map((v, i) => (
                <li key={i}><span className="forte">{periodo(v)}</span>{v.observacoes && <span className="suave">{v.observacoes}</span>}</li>
              ))}
            </ul>
          ) : <p className="suave">Nenhuma visita marcada nos próximos 60 dias.</p>}
        </div>
      </div>
      <Modal titulo="Atualizar efetivo da obra" aberto={editando} aoFechar={() => setEditando(false)} largura={440}>
        {editando && <EditarEfetivo atual={a.efetivo} aoFechar={() => setEditando(false)}
          aoSalvar={() => { setEditando(false); aoMudar(); }} />}
      </Modal>
    </>
  );
}

function Planos({ planos }) {
  const [concluidos, setConcluidos] = useState(false);
  const abertos = planos.filter((p) => p.status !== "CONCLUIDO");
  const visiveis = concluidos ? planos : abertos;
  return (
    <>
      {planos.length > abertos.length && (
        <label className="check check-fora-uso">
          <input type="checkbox" checked={concluidos} onChange={(e) => setConcluidos(e.target.checked)} />
          Mostrar também {planos.length - abertos.length} concluído(s)
        </label>
      )}
      {!visiveis.length ? <Vazio>Nenhum plano de ação {concluidos ? "" : "aberto "}nesta obra.</Vazio> : (
        <div className="tabela-caixa">
          <p className="chip-total">{visiveis.length} plano(s)</p>
          <table className="tabela">
            <thead><tr><th>ID</th><th>Descrição</th><th>Plano de ação</th><th>Criticidade</th><th>Prazo</th><th>Status</th><th>Andamento</th></tr></thead>
            <tbody>
              {visiveis.map((p) => (
                <tr key={p.id}>
                  <td className="nowrap">{p.id_pa}</td>
                  <td>{p.descricao}{p.area_avaliada && <span className="suave"> · {p.area_avaliada}</span>}</td>
                  <td>{p.plano}{p.executor && <span className="suave"> · Executor: {p.executor}</span>}</td>
                  <td>{p.criticidade && <Etiqueta tipo={COR_CRITICIDADE[p.criticidade]}>{p.criticidade}</Etiqueta>}</td>
                  <td className="nowrap">{p.data_prazo ? dataBR(p.data_prazo) : "—"}
                    {p.fora_do_prazo && <> <Etiqueta tipo="vermelha">fora do prazo</Etiqueta></>}</td>
                  <td><Etiqueta tipo={COR_STATUS[p.status]}>{p.status_rotulo}</Etiqueta></td>
                  <td className="suave">{p.andamento}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function Pendencias({ pendencias }) {
  if (!pendencias.length) return <Vazio>Nenhuma pendência aberta nesta obra.</Vazio>;
  return (
    <div className="tabela-caixa">
      <p className="chip-total">{pendencias.length} pendência(s) aberta(s)</p>
      <table className="tabela">
        <thead><tr><th>Pendência</th><th>Tipo</th><th>Aberta em</th><th>Prazo</th></tr></thead>
        <tbody>
          {pendencias.map((p) => (
            <tr key={p.id}>
              <td><span className="forte">{p.titulo}</span>{p.descricao && <span className="suave"> · {p.descricao}</span>}</td>
              <td>{p.categoria}</td>
              <td className="nowrap">{dataBR(p.aberta_em)}</td>
              <td className="nowrap">{p.prazo ? dataBR(p.prazo) : "—"}{p.vencida && <> <Etiqueta tipo="vermelha">vencida</Etiqueta></>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Pro({ registros, opcoes }) {
  if (!registros.length) return <Vazio>Nenhum registro de PRO nesta obra.</Vazio>;
  return (
    <div className="tabela-caixa">
      <p className="chip-total">{registros.length} registro(s) de PRO</p>
      <table className="tabela">
        <thead><tr><th>Data</th><th>Atividade</th><th>Contratada</th><th>Documentos</th><th>Situação</th><th>Próxima ação</th></tr></thead>
        <tbody>
          {registros.map((r) => (
            <tr key={r.id} className={r.prazo_vencido ? "linha-alerta" : ""}>
              <td className="nowrap">{dataBR(r.data)}</td>
              <td className="obs">{r.atividade}</td>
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
                {r.prazo_vencido && <> <Etiqueta tipo="vermelha">prazo vencido</Etiqueta></>}</td>
              <td className="suave">{[r.proxima_acao, r.responsavel_acao && `Resp.: ${r.responsavel_acao}`, r.prazo && `Prazo: ${dataBR(r.prazo)}`].filter(Boolean).join(" · ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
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

/** Perfil técnico: a obra em que ele está mobilizado (consulta), o efetivo e os próprios dados de contato (edita). */
export default function MinhaObra() {
  const { opcoes } = useApp();
  const { dados, erro, carregando, recarregar } = useDados("/minha-obra");
  const [aba, setAba] = useState("geral");
  const [versao, setVersao] = useState(0);
  const mudou = () => { recarregar(); setVersao((v) => v + 1); };

  if (carregando && !dados) return <Carregando />;
  const a = dados?.ativo;
  const abertos = (dados?.planos || []).filter((p) => p.status !== "CONCLUIDO");
  const foraPrazo = abertos.filter((p) => p.fora_do_prazo).length;
  const pendencias = dados?.pendencias || [];
  const pro = dados?.pro || [];
  const proAberto = pro.filter((r) => r.documentos_em_aberto.length).length;

  const abas = [
    ...(a ? [["geral", "Visão geral"], ["planos", `Planos de ação (${abertos.length})`],
      ["pendencias", `Pendências (${pendencias.length})`], ["pro", `PRO (${pro.length})`]] : []),
    ["dados", "Meus dados"], ["historico", "Minhas alterações"],
  ];
  const abaAtual = abas.some(([k]) => k === aba) ? aba : abas[0][0];

  return (
    <section className="minha-obra">
      <header className="pagina-topo">
        <div>
          <h1>{a ? a.nome : "Minha obra"}</h1>
          <p className="subtitulo">
            {a ? "A obra em que você está mobilizado: informações, planos de ação, pendências e PRO. Você pode atualizar o efetivo da obra e os seus dados de contato."
              : "Consulta da obra em que você está mobilizado e dos seus dados."}
          </p>
        </div>
      </header>
      <Erro>{erro}</Erro>
      {dados && !a && (
        <Vazio>Você não está vinculado a nenhuma obra no momento. Quando o seu coordenador registrar a sua mobilização, a obra aparece aqui.</Vazio>
      )}
      {a && (
        <div className="indicadores indicadores-obra">
          <Indicador rotulo="Situação da obra" valor={opcoes.situacoes_obra?.[a.situacao_obra] || "Não informada"} />
          <Indicador rotulo="Efetivo da obra" valor={a.efetivo != null ? num(a.efetivo) : "—"} detalhe={`${dados.equipe.length} técnico(s) SST na obra`} />
          <Indicador rotulo="Planos de ação abertos" valor={num(abertos.length)} destaque={foraPrazo ? "vermelha" : ""}
            detalhe={foraPrazo ? `${foraPrazo} fora do prazo` : null} />
          <Indicador rotulo="Pendências abertas" valor={num(pendencias.length)} destaque={pendencias.length ? "laranja" : ""} />
          <Indicador rotulo="PRO com documento em aberto" valor={num(proAberto)} detalhe={`${pro.length} registro(s) de PRO`} />
        </div>
      )}
      <div className="abas abas-obra" role="tablist" aria-label="Seções da minha obra">
        {abas.map(([k, rotulo]) => (
          <button key={k} type="button" role="tab" aria-selected={abaAtual === k} className={abaAtual === k ? "ativa" : ""}
            onClick={() => setAba(k)}>{rotulo}</button>
        ))}
      </div>
      {abaAtual === "geral" && a && <VisaoGeral dados={dados} opcoes={opcoes} aoMudar={mudou} />}
      {abaAtual === "planos" && <Planos planos={dados.planos} />}
      {abaAtual === "pendencias" && <Pendencias pendencias={pendencias} />}
      {abaAtual === "pro" && <Pro registros={pro} opcoes={opcoes} />}
      {abaAtual === "dados" && <MeusDados opcoes={opcoes} aoMudar={mudou} />}
      {abaAtual === "historico" && <Historico versao={versao} />}
    </section>
  );
}
