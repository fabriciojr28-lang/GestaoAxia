import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { PainelImportacao } from "../components/Importar";
import {
  Busca, Campo, CampoSenha, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, confirmar, limparVazios, useDados,
} from "../components/ui";
import { useApp } from "../contexto";
import { SeletorVisao, useVisao } from "../components/Graficos";
import { DashColaboradores } from "../components/Dashboards";
import { dataBR } from "../util";

const COR_SITUACAO = { MOBILIZADO: "verde", FOLGA: "amarela", FERIAS: "amarela", AFASTADO: "laranja", DESMOBILIZADO: "vermelha" };

const VAZIO = {
  nome: "", cpf: "", matricula: "", funcao: "TÉCNICO DE SEGURANÇA DO TRABALHO", tipo_engenharia: "",
  coordenador_id: "", ativo_atual_id: "", situacao: "MOBILIZADO", data_admissao: "", data_demissao: "",
  uf_origem: "", cidade_origem: "", telefone_corporativo: "", telefone_pessoal: "", email_corporativo: "",
  email_pessoal: "", veiculo: "", hospedagem: "",
};

const CAMPOS_NULOS = ["coordenador_id", "ativo_atual_id", "data_admissao", "data_demissao"];

export function paraForm(c) {
  const f = { ...VAZIO };
  Object.keys(VAZIO).forEach((k) => (f[k] = c[k] ?? ""));
  f.coordenador_id = c.coordenador_id ? String(c.coordenador_id) : "";
  f.ativo_atual_id = c.ativo_atual_id ? String(c.ativo_atual_id) : "";
  return { ...f, id: c.id };
}

function Historico({ colaboradorId }) {
  const { opcoes } = useApp();
  const { dados } = useDados(`/colaboradores/${colaboradorId}/movimentacoes`);
  if (!dados) return <Carregando />;
  if (!dados.length) return <p className="suave">Nenhuma movimentação registrada.</p>;
  return (
    <table className="tabela tabela-compacta">
      <thead><tr><th>Movimentação</th><th>Ativo</th><th>Início</th><th>Fim</th><th>Obs.</th></tr></thead>
      <tbody>
        {dados.map((m) => (
          <tr key={m.id}>
            <td>{opcoes.tipos_movimentacao[m.tipo]}</td><td>{m.ativo?.nome || "—"}</td>
            <td className="nowrap">{dataBR(m.data_inicio)}</td><td className="nowrap">{dataBR(m.data_fim) || "—"}</td>
            <td className="obs">{m.observacoes}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function FormColaborador({ inicial, aoSalvar, aoFechar, somenteLeitura }) {
  const { opcoes, listas, pode, usuario } = useApp();
  // coordenador: a equipe é a dele e a obra só pode ser um ativo dele (outra equipe = transferência)
  const meu = pode.coordenador ? usuario.coordenador_id : null;
  const ativosPermitidos = meu
    ? listas.ativos.filter((a) => a.coordenador_id === meu || String(a.id) === inicial.ativo_atual_id)
    : listas.ativos;
  const [form, setForm] = useState(inicial);
  const [erro, setErro] = useState("");
  const [aba, setAba] = useState("dados");
  const muda = (campo) => (v) => setForm((f) => ({ ...f, [campo]: v }));
  const texto = (campo, props = {}) => (
    <input value={form[campo] || ""} onChange={(e) => muda(campo)(e.target.value)} disabled={somenteLeitura} {...props} />
  );

  async function salvar(e) {
    e.preventDefault();
    try {
      const { id, ...resto } = form;
      const corpo = limparVazios(resto, CAMPOS_NULOS);
      if (id) await api(`/colaboradores/${id}`, { method: "PUT", body: corpo });
      else await api("/colaboradores", { method: "POST", body: corpo });
      avisar("Colaborador salvo.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <>
      {form.id && (
        <div className="abas">
          <button className={aba === "dados" ? "ativa" : ""} onClick={() => setAba("dados")}>Dados</button>
          <button className={aba === "hist" ? "ativa" : ""} onClick={() => setAba("hist")}>Histórico de movimentações</button>
        </div>
      )}
      {aba === "hist" ? <Historico colaboradorId={form.id} /> : (
        <form onSubmit={salvar} className="grade-form">
          <Campo rotulo="Nome completo" largo>{texto("nome", { required: true, minLength: 3 })}</Campo>
          <Campo rotulo="CPF">{texto("cpf", { placeholder: "000.000.000-00" })}</Campo>
          <Campo rotulo="Matrícula">{texto("matricula")}</Campo>
          <Campo rotulo="Função">{texto("funcao")}</Campo>
          <Campo rotulo="Tipo de engenharia">
            <Selecao valor={form.tipo_engenharia} aoMudar={muda("tipo_engenharia")} opcoes={opcoes.tipos_engenharia}
              vazio="Não informado" desabilitado={somenteLeitura} />
          </Campo>
          <Campo rotulo="Coordenador técnico">
            <Selecao valor={form.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores}
              vazio="Sem coordenador" desabilitado={somenteLeitura || Boolean(meu)} />
          </Campo>
          <Campo rotulo="Ativo / obra principal" dica={meu ? "Só os seus ativos — para outra equipe, use a transferência"
            : "Muda sozinho quando há mobilização ou transferência"}>
            {somenteLeitura ? texto("_ativo", { value: listas.ativos.find((a) => String(a.id) === form.ativo_atual_id)?.nome || "" })
              : <Busca valor={form.ativo_atual_id} aoMudar={muda("ativo_atual_id")} itens={ativosPermitidos} />}
          </Campo>
          <Campo rotulo="Situação">
            <Selecao valor={form.situacao} aoMudar={muda("situacao")} opcoes={opcoes.situacoes_colaborador} vazio={null}
              desabilitado={somenteLeitura} />
          </Campo>
          <Campo rotulo="Admissão">{texto("data_admissao", { type: "date" })}</Campo>
          <Campo rotulo="Demissão">{texto("data_demissao", { type: "date" })}</Campo>
          <Campo rotulo="Tipo de veículo">
            <Selecao valor={form.veiculo} aoMudar={muda("veiculo")} opcoes={opcoes.veiculos} vazio="Não definido"
              desabilitado={somenteLeitura} />
          </Campo>
          <Campo rotulo="Hospedagem">
            <Selecao valor={form.hospedagem} aoMudar={muda("hospedagem")} opcoes={opcoes.hospedagens} vazio="Não definida"
              desabilitado={somenteLeitura} />
          </Campo>
          <Campo rotulo="Estado de origem">{texto("uf_origem")}</Campo>
          <Campo rotulo="Cidade de origem / residência">{texto("cidade_origem")}</Campo>
          <Campo rotulo="Telefone corporativo">{texto("telefone_corporativo")}</Campo>
          <Campo rotulo="Telefone pessoal">{texto("telefone_pessoal")}</Campo>
          <Campo rotulo="E-mail corporativo">{texto("email_corporativo", { type: "email" })}</Campo>
          <Campo rotulo="E-mail pessoal">{texto("email_pessoal", { type: "email" })}</Campo>
          <Erro>{erro}</Erro>
          <div className="acoes campo-largo">
            <button type="button" className="botao" onClick={aoFechar}>{somenteLeitura ? "Fechar" : "Cancelar"}</button>
            {!somenteLeitura && <button className="botao botao-primario">Salvar</button>}
          </div>
        </form>
      )}
    </>
  );
}

/** Ativos adicionais de quem atende mais de uma obra. A principal continua sendo a do cadastro/movimentações. */
function VincularAtivos({ colaborador: c, aoFechar, aoSalvar }) {
  const { listas, pode, usuario } = useApp();
  const [marcados, setMarcados] = useState(() => new Set(c.ativos_extras.map((a) => a.id)));
  const [busca, setBusca] = useState("");
  const [erro, setErro] = useState("");
  const [salvando, setSalvando] = useState(false);
  const jaVinculados = new Set(c.ativos_extras.map((a) => a.id));
  const donoPrincipal = listas.ativos.find((a) => a.id === c.ativo_atual_id)?.coordenador_id;
  const equipe = pode.coordenador ? [usuario.coordenador_id] : [c.coordenador_id, donoPrincipal].filter(Boolean);
  const disponiveis = listas.ativos.filter((a) => a.id !== c.ativo_atual_id && equipe.includes(a.coordenador_id)
    && (a.em_uso || jaVinculados.has(a.id)));
  const termo = busca.trim().toLowerCase();
  const visiveis = disponiveis.filter((a) => !termo || `${a.nome} ${a.municipio} ${a.uf}`.toLowerCase().includes(termo));
  const alternar = (id) => setMarcados((s) => {
    const n = new Set(s);
    if (!n.delete(id)) n.add(id);
    return n;
  });

  async function salvar(e) {
    e.preventDefault();
    setSalvando(true);
    try {
      await api(`/colaboradores/${c.id}/ativos`, { method: "PUT", body: { ativos_ids: [...marcados] } });
      avisar("Ativos do técnico atualizados.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    } finally {
      setSalvando(false);
    }
  }

  if (!c.ativo_atual) {
    return <Vazio>{c.nome} está sem ativo / obra principal. Defina primeiro em “Editar” e depois vincule os outros ativos.</Vazio>;
  }
  return (
    <form onSubmit={salvar} className="form-coluna">
      <p><span className="forte">{c.nome}</span><span className="suave"> · obra principal: {c.ativo_atual.nome}</span></p>
      <p className="suave">Marque os outros ativos da equipe que ele(a) também atende. O técnico passa a ver e atualizar todos na
        “Minha obra” e conta como técnico SST em cada um. As movimentações e o fechamento mensal seguem a obra principal.</p>
      {disponiveis.length > 8 && (
        <Campo rotulo="Buscar ativo"><input type="search" value={busca} placeholder="Nome ou cidade…" onChange={(e) => setBusca(e.target.value)} /></Campo>
      )}
      <div className="lista-vinculos">
        {!visiveis.length && <p className="suave">{disponiveis.length ? "Nenhum ativo com esta busca." : "Não há outro ativo em uso nesta equipe."}</p>}
        {visiveis.map((a) => (
          <label key={a.id} className="check">
            <input type="checkbox" checked={marcados.has(a.id)} onChange={() => alternar(a.id)} />
            <span>{a.nome}<span className="suave pequeno"> {[a.municipio, a.uf].filter(Boolean).join(" / ")}</span></span>
          </label>
        ))}
      </div>
      <Erro>{erro}</Erro>
      <div className="acoes">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario" disabled={salvando}>{salvando ? "Salvando…" : "Salvar vínculos"}</button>
      </div>
    </form>
  );
}

/** Login de técnico do colaborador: ele passa a ver a obra em que está mobilizado (a mesma do cadastro). */
function FormAcesso({ colaborador, acesso, aoFechar, aoSalvar }) {
  const [email, setEmail] = useState(acesso?.email || colaborador.email_corporativo || colaborador.email_pessoal || "");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");

  async function salvar(e) {
    e.preventDefault();
    try {
      await api(`/acessos-tecnicos/${colaborador.id}`, { method: "PUT", body: { email, senha: senha || null } });
      avisar(acesso ? "Acesso atualizado." : "Acesso liberado. Envie o e-mail e a senha inicial para o técnico.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  async function bloquear() {
    if (!confirmar(`Bloquear o acesso de ${colaborador.nome}? Ele não consegue mais entrar até você liberar de novo.`)) return;
    try {
      await api(`/acessos-tecnicos/${colaborador.id}`, { method: "DELETE" });
      avisar("Acesso bloqueado.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <form onSubmit={salvar} className="form-coluna" autoComplete="off">
      <p className="suave">
        Com o login, o técnico vê só a obra em que está mobilizado: informações gerais do ativo, técnicos SST da obra,
        planos de ação e as próximas visitas do coordenador. A obra acompanha o cadastro dele: ao registrar a mobilização ou mudar
        o ativo em Movimentações ou aqui na equipe, o acesso muda junto, e a planilha de ativos já conta o técnico na obra nova.
        Se ele atende mais de um ativo, use “Vincular ativos” na lista: ele escolhe na tela qual quer ver.
      </p>
      <p><span className="forte">{colaborador.nome}</span>{colaborador.ativo_atual
        ? <span className="suave"> · obra atual: {colaborador.ativo_atual.nome}</span>
        : <span className="suave"> · sem obra no cadastro (vai ver a mensagem de que não está vinculado)</span>}</p>
      <Campo rotulo="E-mail do técnico (login)">
        <input type="email" name="email-do-tecnico" autoComplete="off" value={email} required onChange={(e) => setEmail(e.target.value)} />
      </Campo>
      <CampoSenha rotulo={acesso ? "Nova senha provisória (opcional)" : "Senha provisória"} nome="senha-do-tecnico" visivelInicial
        valor={senha} aoMudar={setSenha} obrigatorio={!acesso}
        dica={acesso ? "Deixe em branco para manter a senha atual. Se preencher, o técnico cria a dele no próximo acesso."
          : "Mínimo de 8 caracteres. Envie para o técnico: no primeiro acesso ele cria a própria senha."} />
      <Erro>{erro}</Erro>
      <div className="acoes">
        {acesso?.liberado && <button type="button" className="botao botao-perigo" onClick={bloquear}>Bloquear acesso</button>}
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">{acesso?.liberado ? "Salvar" : "Liberar acesso"}</button>
      </div>
    </form>
  );
}

export default function Colaboradores() {
  const { opcoes, listas, pode, usuario, recarregarListas, naEngenharia } = useApp();
  const podeAlterar = pode.editar || pode.coordenador;
  const novo = () => setEditando({ ...VAZIO, coordenador_id: pode.coordenador ? String(usuario.coordenador_id) : "" });
  const [params] = useSearchParams();
  const [filtros, setFiltros] = useState({
    q: "", situacao: "", coordenador_id: "", tipo_engenharia: "", pendentes: params.get("pendentes") === "1",
  });
  const [editando, setEditando] = useState(null);
  const { dados: brutos, erro, carregando, recarregar } = useDados("/colaboradores", filtros);
  const dados = brutos && brutos.filter(naEngenharia);
  const { dados: listaAcessos, recarregar: recarregarAcessos } = useDados(podeAlterar ? "/acessos-tecnicos" : null);
  const acessos = Object.fromEntries((listaAcessos || []).map((x) => [x.colaborador_id, x]));
  const [liberando, setLiberando] = useState(null);
  const [vinculandoAtivos, setVinculandoAtivos] = useState(null);
  const [visao, setVisao] = useVisao("colaboradores", "dashboard");
  const muda = (campo) => (v) => setFiltros((f) => ({ ...f, [campo]: v }));
  const [vinculando, setVinculando] = useState(false);
  const [relatorioVinculo, setRelatorioVinculo] = useState(null);

  async function vincularPelaMatriz() {
    setVinculando(true);
    try {
      const r = await api("/importacoes/vincular-equipe", { method: "POST" });
      setRelatorioVinculo(r.relatorio);
      recarregar();
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setVinculando(false);
    }
  }

  async function excluir(c) {
    if (!confirmar(`Excluir ${c.nome}? Só é possível se não houver movimentações. Para quem saiu, prefira "Desmobilizado".`)) return;
    try {
      await api(`/colaboradores/${c.id}`, { method: "DELETE" });
      avisar("Colaborador excluído.");
      recarregar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>{pode.coordenador ? "Minha equipe" : "Colaboradores"}</h1>
          <p className="subtitulo">{pode.coordenador
            ? "Quem está ligado a você e quem está mobilizado nos seus ativos. Mantenha os dados em dia aqui mesmo: o que você grava vale sobre as planilhas."
            : "Cadastro único do efetivo SST — substitui a planilha EFETIVO."}</p>
        </div>
        {podeAlterar && (
          <div className="acoes">
            {pode.importar && (
              <button className="botao" disabled={vinculando} onClick={vincularPelaMatriz}
                title="Preenche ativo e coordenador de quem está em branco, pela coluna TÉCNICO SST da Matriz de ativos">
                {vinculando ? "Vinculando…" : "Vincular pela Matriz de ativos"}
              </button>
            )}
            <button className="botao botao-primario" onClick={novo}>+ Novo colaborador</button>
          </div>
        )}
      </header>

      <Modal titulo="Técnicos ligados pela Matriz de ativos" aberto={Boolean(relatorioVinculo)}
        aoFechar={() => setRelatorioVinculo(null)} largura={620}>
        <pre className="relatorio">{relatorioVinculo?.join("\n")}</pre>
      </Modal>

      {pode.importar && (
        <div className="grade-2 importacoes">
          <PainelImportacao tipo="efetivo" caminho="/importacoes/efetivo" titulo="Atualizar cadastros pelo EFETIVO"
            descricao="Planilha EFETIVO SST BV: nome, CPF, matrícula, função, e-mails, telefones, cidade, admissão/demissão, situação e férias programadas. Cadastra quem é novo; célula vazia não apaga dado. Coordenador e obra/ativo não são lidos desta planilha: vêm da Gestão de Ativos (Matriz)."
            aoConcluir={() => { recarregar(); recarregarListas(); }} />
        </div>
      )}

      <SeletorVisao visao={visao} aoMudar={setVisao} />
      <div className="filtros">
        <Campo rotulo="Buscar">
          <input type="search" placeholder="Nome, CPF ou matrícula…" value={filtros.q} onChange={(e) => muda("q")(e.target.value)} />
        </Campo>
        <Campo rotulo="Situação">
          <Selecao valor={filtros.situacao} aoMudar={muda("situacao")} opcoes={opcoes.situacoes_colaborador} vazio="Todas" />
        </Campo>
        {!pode.coordenador && (
          <>
            <Campo rotulo="Coordenador">
              <Selecao valor={filtros.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores} vazio="Todos" />
            </Campo>
          </>
        )}
        <label className="check">
          <input type="checkbox" checked={filtros.pendentes} onChange={(e) => muda("pendentes")(e.target.checked)} />
          Só cadastros incompletos
        </label>
      </div>

      <Erro>{erro}</Erro>
      {carregando && !dados ? <Carregando /> : !dados?.length ? <Vazio>Nenhum colaborador encontrado.</Vazio>
        : visao === "dashboard" ? <DashColaboradores lista={dados} base={brutos} opcoes={opcoes} /> : (
        <div className="tabela-caixa">
          <p className="chip-total">{dados.length} colaborador(es)</p>
          <table className="tabela">
            <thead>
              <tr>
                <th>Nome</th><th>Situação</th><th>Ativo / obra</th><th>Coordenador</th><th>Função</th>
                <th>Matrícula</th><th>Veículo</th><th>Hosp.</th><th>Pendências</th>{podeAlterar && <th>Acesso</th>}<th aria-label="Ações" />
              </tr>
            </thead>
            <tbody>
              {dados.map((c) => (
                <tr key={c.id}>
                  <td className="forte">{c.nome}</td>
                  <td><Etiqueta tipo={COR_SITUACAO[c.situacao]}>{opcoes.situacoes_colaborador[c.situacao]}</Etiqueta></td>
                  <td>
                    {c.ativo_atual?.nome || "—"}
                    {c.ativos_extras.map((a) => <div key={a.id} className="suave pequeno">+ {a.nome}</div>)}
                    {podeAlterar && c.situacao !== "DESMOBILIZADO" && (
                      <div><button className="botao botao-pequeno" onClick={() => setVinculandoAtivos(c)}>Vincular ativos</button></div>
                    )}
                  </td>
                  <td>{c.coordenador?.nome || "—"}</td>
                  <td className="suave">{c.funcao}</td>
                  <td>{c.matricula}</td>
                  <td>{c.veiculo}</td>
                  <td>{c.hospedagem}</td>
                  <td>{c.pendencias_cadastro.length ? <Etiqueta tipo="laranja" titulo={`Falta: ${c.pendencias_cadastro.join(", ")}`}>falta {c.pendencias_cadastro.join(", ")}</Etiqueta> : ""}</td>
                  {podeAlterar && (
                    <td>
                      <div className="acesso-celula">
                        {acessos[c.id] && (acessos[c.id].liberado
                          ? <Etiqueta tipo="verde" titulo={acessos[c.id].email}>liberado</Etiqueta>
                          : <Etiqueta tipo="vermelha" titulo={acessos[c.id].email}>bloqueado</Etiqueta>)}
                        {(acessos[c.id] || c.situacao !== "DESMOBILIZADO") && (
                          <button className="botao botao-pequeno" onClick={() => setLiberando(c)}>
                            {acessos[c.id] ? "Gerenciar" : "Liberar acesso"}
                          </button>
                        )}
                      </div>
                    </td>
                  )}
                  <td className="nowrap acoes-linha">
                    <button className="botao botao-pequeno" onClick={() => setEditando(paraForm(c))}>
                      {podeAlterar ? "Editar" : "Ver"}
                    </button>
                    {pode.admin && <button className="botao botao-pequeno botao-perigo" onClick={() => excluir(c)}>Excluir</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal titulo="Vincular a mais de um ativo" aberto={Boolean(vinculandoAtivos)} aoFechar={() => setVinculandoAtivos(null)} largura={560}>
        {vinculandoAtivos && (
          <VincularAtivos colaborador={vinculandoAtivos} aoFechar={() => setVinculandoAtivos(null)}
            aoSalvar={() => { setVinculandoAtivos(null); recarregar(); }} />
        )}
      </Modal>

      <Modal titulo="Acesso do técnico ao sistema" aberto={Boolean(liberando)} aoFechar={() => setLiberando(null)} largura={560}>
        {liberando && (
          <FormAcesso colaborador={liberando} acesso={acessos[liberando.id]} aoFechar={() => setLiberando(null)}
            aoSalvar={() => { setLiberando(null); recarregarAcessos(); }} />
        )}
      </Modal>

      <Modal titulo={editando?.id ? editando.nome : "Novo colaborador"} aberto={Boolean(editando)}
        aoFechar={() => setEditando(null)} largura={860}>
        {editando && (
          <FormColaborador inicial={editando} somenteLeitura={!podeAlterar} aoFechar={() => setEditando(null)}
            aoSalvar={() => { setEditando(null); recarregar(); recarregarListas(); }} />
        )}
      </Modal>
    </section>
  );
}
