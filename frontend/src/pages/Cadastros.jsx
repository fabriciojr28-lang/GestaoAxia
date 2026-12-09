import { useState } from "react";
import { Link } from "react-router-dom";
import { api, baixar } from "../api";
import { PainelImportacao } from "../components/Importar";
import { Busca, Campo, Carregando, Erro, Etiqueta, Modal, PorTecnico, Selecao, Vazio, avisar, confirmar, limparVazios, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { SeletorVisao, useVisao } from "../components/Graficos";
import { DashAtivos } from "../components/Dashboards";
import { dataBR, hojeISO } from "../util";

const ATIVO_VAZIO = {
  nome: "", numero: "", codigo: "", numero_contrato: "", tipo_engenharia: "", tipo_ativo: "", uf: "", municipio: "", coordenador_id: "", em_uso: true,
  efetivo: "", situacao_obra: "", situacao_tst: "", construtora: "", gestor_axia: "", telefone_gestor_axia: "",
  gestor_fiscalizacao: "", telefone_fiscalizacao: "", tecnico_sst: "", inicio_obra: "", energizacao_prevista: "",
  finalizacao_obra: "", observacoes: "",
};
const COR_OBRA = { EM_ANDAMENTO: "verde", RETIRADA_PENDENCIA: "amarela", PARALISADA: "vermelha", A_INICIAR: "azul", FINALIZADO: "neutra" };

/** restrito: edição pelo coordenador — nome, código e coordenador ficam com a equipe interna. */
export function FormAtivo({ inicial, aoSalvar, aoFechar, restrito = false }) {
  const { opcoes, listas, pode, usuario } = useApp();
  const [form, setForm] = useState(() => {
    const f = { ...ATIVO_VAZIO };
    Object.entries(inicial).forEach(([k, v]) => { if (k in f) f[k] = v ?? ""; });
    const coord = pode.lote ? usuario.coordenador_id : inicial.coordenador_id; // no lote, o ativo é sempre do lote
    return { ...f, id: inicial.id, coordenador_id: coord ? String(coord) : "" };
  });
  const [erro, setErro] = useState("");
  const muda = (c) => (v) => setForm((f) => ({ ...f, [c]: v }));
  async function salvar(e) {
    e.preventDefault();
    try {
      const { id, ...resto } = form;
      const corpo = limparVazios(resto, ["coordenador_id", "efetivo", "inicio_obra", "energizacao_prevista", "finalizacao_obra"]);
      if (corpo.efetivo !== null) corpo.efetivo = Number(corpo.efetivo);
      if (id) await api(`/ativos/${id}`, { method: "PUT", body: corpo });
      else await api("/ativos", { method: "POST", body: corpo });
      avisar("Ativo salvo.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }
  return (
    <form onSubmit={salvar} className="grade-form">
      <Campo rotulo="Nome do ativo / obra" largo><input value={form.nome} required disabled={restrito} onChange={(e) => muda("nome")(e.target.value)} /></Campo>
      <Campo rotulo="Nº Contrato" dica={form.codigo ? `Registro na Matriz: ${form.codigo}` : undefined}>
        <input value={form.numero_contrato} placeholder="Informe o nº do contrato" onChange={(e) => muda("numero_contrato")(e.target.value)} />
      </Campo>
      <Campo rotulo="Nº do ativo"><input value={form.numero} onChange={(e) => muda("numero")(e.target.value)} /></Campo>
      <Campo rotulo="Tipo de engenharia"><Selecao valor={form.tipo_engenharia} aoMudar={muda("tipo_engenharia")} opcoes={opcoes.tipos_engenharia} vazio="Não informado" /></Campo>
      <Campo rotulo="Tipo de ativo"><Selecao valor={form.tipo_ativo} aoMudar={muda("tipo_ativo")} opcoes={opcoes.tipos_ativo} vazio="Não informado" /></Campo>
      <Campo rotulo="UF"><Selecao valor={form.uf} aoMudar={muda("uf")} opcoes={opcoes.ufs} vazio="—" /></Campo>
      <Campo rotulo="Município / cidade de apoio"><input value={form.municipio} onChange={(e) => muda("municipio")(e.target.value)} /></Campo>
      <Campo rotulo="Coordenador técnico (engenheiro SST)" dica="Quem for transferido para esta obra passa para a equipe deste coordenador">
        <Selecao valor={form.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores} vazio="Sem coordenador" desabilitado={restrito || pode.lote} />
      </Campo>
      <Campo rotulo="Técnico(s) SST"><input value={form.tecnico_sst} onChange={(e) => muda("tecnico_sst")(e.target.value)} /></Campo>
      <h4 className="campo-largo">Obra</h4>
      <Campo rotulo="Situação da obra"><Selecao valor={form.situacao_obra} aoMudar={muda("situacao_obra")} opcoes={opcoes.situacoes_obra} vazio="Não informado" /></Campo>
      <Campo rotulo="Situação TST"><Selecao valor={form.situacao_tst} aoMudar={muda("situacao_tst")} opcoes={opcoes.situacoes_tst} vazio="Não informado" /></Campo>
      <Campo rotulo="Efetivo"><input type="number" min="0" value={form.efetivo} onChange={(e) => muda("efetivo")(e.target.value)} /></Campo>
      <Campo rotulo="Construtora / montadora"><input value={form.construtora} onChange={(e) => muda("construtora")(e.target.value)} /></Campo>
      <Campo rotulo="Início da obra"><input type="date" value={form.inicio_obra} onChange={(e) => muda("inicio_obra")(e.target.value)} /></Campo>
      <Campo rotulo="Energização prevista"><input type="date" value={form.energizacao_prevista} onChange={(e) => muda("energizacao_prevista")(e.target.value)} /></Campo>
      <Campo rotulo="Finalização da obra"><input type="date" value={form.finalizacao_obra} onChange={(e) => muda("finalizacao_obra")(e.target.value)} /></Campo>
      <h4 className="campo-largo">Gestão</h4>
      <Campo rotulo="Gestor Axia"><input value={form.gestor_axia} onChange={(e) => muda("gestor_axia")(e.target.value)} /></Campo>
      <Campo rotulo="Telefone gestor Axia"><input value={form.telefone_gestor_axia} onChange={(e) => muda("telefone_gestor_axia")(e.target.value)} /></Campo>
      <Campo rotulo="Gestor fiscalização"><input value={form.gestor_fiscalizacao} onChange={(e) => muda("gestor_fiscalizacao")(e.target.value)} /></Campo>
      <Campo rotulo="Telefone fiscalização"><input value={form.telefone_fiscalizacao} onChange={(e) => muda("telefone_fiscalizacao")(e.target.value)} /></Campo>
      <Campo rotulo="Observações" largo><textarea rows={2} value={form.observacoes} onChange={(e) => muda("observacoes")(e.target.value)} /></Campo>
      <label className="check"><input type="checkbox" checked={form.em_uso} onChange={(e) => muda("em_uso")(e.target.checked)} /> Em uso</label>
      <Erro>{erro}</Erro>
      <div className="acoes campo-largo">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">Salvar</button>
      </div>
    </form>
  );
}

function Mesclar({ origem, aoFechar, aoConcluir }) {
  const { listas } = useApp();
  const [destino, setDestino] = useState("");
  const [erro, setErro] = useState("");
  async function mesclar() {
    const alvo = listas.ativos.find((a) => String(a.id) === destino);
    if (!confirmar(`Tudo que aponta para "${origem.nome}" passará para "${alvo.nome}" e "${origem.nome}" será removido. Confirmar?`)) return;
    try {
      await api(`/ativos/${origem.id}/mesclar/${destino}`, { method: "POST" });
      avisar("Ativos mesclados.");
      aoConcluir();
    } catch (e) {
      setErro(e.message);
    }
  }
  return (
    <div className="form-coluna">
      <p>Use quando o mesmo ativo foi cadastrado com nomes diferentes. Colaboradores, movimentações, fechamentos e registros de PRO de <strong>{origem.nome}</strong> passarão para o ativo escolhido.</p>
      <Campo rotulo="Manter qual ativo?">
        <Busca valor={destino} aoMudar={setDestino} itens={listas.ativos.filter((a) => a.id !== origem.id)} />
      </Campo>
      <Erro>{erro}</Erro>
      <div className="acoes">
        <button className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-perigo" disabled={!destino} onClick={mesclar}>Mesclar</button>
      </div>
    </div>
  );
}

const USO = { EM_USO: "Em uso", FORA: "Fora de uso", TODOS: "Todos" };
const FILTROS_ATIVOS = { q: "", coordenador_id: "", situacao_obra: "", uf: "", uso: "EM_USO" };

function Ativos() {
  const { opcoes, listas, pode, recarregarListas, engenharia } = useApp();
  const { dados, erro, carregando, recarregar } = useDados("/ativos/resumo");
  const [f, setF] = useState(FILTROS_ATIVOS);
  const [editando, setEditando] = useState(null);
  const [mesclando, setMesclando] = useState(null);
  const [exportando, setExportando] = useState(false);
  const [visao, setVisao] = useVisao("ativos", "dashboard");
  const muda = (c) => (v) => setF((x) => ({ ...x, [c]: v }));
  const todos = dados || [];
  const ufs = [...new Set(todos.map((a) => a.uf).filter(Boolean))].sort();

  const termo = f.q.trim().toUpperCase();
  const semEngenharia = todos.filter((a) => (f.uso === "TODOS" || a.em_uso === (f.uso === "EM_USO"))
    && (!f.coordenador_id || String(a.coordenador_id) === f.coordenador_id)
    && (!f.situacao_obra || a.situacao_obra === f.situacao_obra)
    && (!f.uf || a.uf === f.uf)
    && (!termo || a.nome.includes(termo) || a.municipio.includes(termo) || a.codigo.includes(termo)
      || (a.numero_contrato || "").toUpperCase().includes(termo)));
  const itens = semEngenharia.filter((a) => !engenharia || a.tipo_engenharia === engenharia);
  const tecnicos = Object.fromEntries(todos.map((a) => [a.id, a.colaboradores]));
  const filtrosAtivos = Object.entries(f).some(([k, v]) => (k === "uso" ? v !== "EM_USO" : v));
  const atualizar = () => { setEditando(null); setMesclando(null); recarregarListas(); recarregar(); };

  async function exportar() {
    setExportando(true);
    try {
      const uso = { EM_USO: true, FORA: false }[f.uso];
      await baixar("/ativos/exportar", { engenharia, coordenador_id: f.coordenador_id, situacao_obra: f.situacao_obra, uf: f.uf,
        q: f.q.trim(), em_uso: uso === undefined ? "todos" : String(uso) }, `ativos_${hojeISO()}.xlsx`);
    } catch (e) {
      avisar(e.message, "erro");
    } finally {
      setExportando(false);
    }
  }

  async function excluir(a) {
    if (!confirmar(`Excluir o ativo ${a.nome}?`)) return;
    try {
      await api(`/ativos/${a.id}`, { method: "DELETE" });
      avisar("Ativo excluído.");
      atualizar();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  return (
    <>
      <SeletorVisao visao={visao} aoMudar={setVisao} />
      <div className="filtros">
        <Campo rotulo="Buscar"><input type="search" value={f.q} placeholder="Ativo, contrato ou município…" onChange={(e) => muda("q")(e.target.value)} /></Campo>
        {!pode.lote && <Campo rotulo="Coordenador"><Selecao valor={f.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores} vazio="Todos" /></Campo>}
        <Campo rotulo="Situação da obra"><Selecao valor={f.situacao_obra} aoMudar={muda("situacao_obra")} opcoes={opcoes.situacoes_obra} vazio="Todas" /></Campo>
        <Campo rotulo="UF"><Selecao valor={f.uf} aoMudar={muda("uf")} opcoes={ufs} vazio="Todas" /></Campo>
        <Campo rotulo="Uso"><Selecao valor={f.uso} aoMudar={muda("uso")} opcoes={USO} vazio={null} /></Campo>
        {filtrosAtivos && <button className="botao botao-pequeno" onClick={() => setF(FILTROS_ATIVOS)}>Limpar filtros</button>}
        <div className="espaco" />
        <button className="botao" onClick={exportar} disabled={exportando || !itens.length}
          title="Planilha com aba de dashboard, lista de ativos e equipe SST, com os filtros desta tela">
          {exportando ? "Gerando…" : "⬇ Exportar Excel"}
        </button>
        {pode.editar && (
          <button className="botao botao-primario" onClick={() => setEditando({ ...ATIVO_VAZIO, tipo_engenharia: engenharia })}>
            + Novo ativo
          </button>
        )}
      </div>
      <Erro>{erro}</Erro>
      {carregando && !dados ? <Carregando /> : !itens.length ? <Vazio>Nenhum ativo com estes filtros.</Vazio>
        : visao === "dashboard" ? <DashAtivos ativos={itens} base={semEngenharia} tecnicos={tecnicos} opcoes={opcoes} /> : (
      <div className="tabela-caixa">
        <p className="chip-total">{itens.length} ativo(s)</p>
        <table className="tabela">
          <thead><tr><th>Nº Contrato</th><th>Ativo / obra</th><th>Engenharia</th><th>Local</th><th>Situação da obra</th><th>Efetivo</th><th>Técnicos SST</th><th>Por técnico</th><th>Energização</th><th>Coordenador</th><th>Pendências</th><th aria-label="Ações" /></tr></thead>
          <tbody>
            {itens.map((a) => (
              <tr key={a.id} className={a.em_uso ? "" : "linha-inativa"}>
                <td className="nowrap" title={a.codigo ? `Registro na Matriz: ${a.codigo}` : undefined}>{a.numero_contrato || <span className="suave">—</span>}</td>
                <td className="forte" title={[a.construtora, a.tecnico_sst && `Técnico SST: ${a.tecnico_sst}`].filter(Boolean).join(" · ")}>
                  {a.nome}{!a.em_uso && <> <Etiqueta tipo="neutra">fora de uso</Etiqueta></>}
                </td>
                <td>{opcoes.tipos_engenharia[a.tipo_engenharia] || <span className="falta">—</span>}</td>
                <td>{[a.municipio, a.uf].filter(Boolean).join(" / ")}</td>
                <td>{a.situacao_obra && <Etiqueta tipo={COR_OBRA[a.situacao_obra]}>{opcoes.situacoes_obra?.[a.situacao_obra]}</Etiqueta>}</td>
                <td>{a.efetivo ? a.efetivo.toLocaleString("pt-BR") : <span className="suave">—</span>}</td>
                <td>{a.colaboradores || <span className="suave">0</span>}</td>
                <td>{a.em_uso && <PorTecnico efetivo={a.efetivo} tecnicos={a.colaboradores} />}</td>
                <td className="nowrap">{a.energizacao_prevista ? dataBR(a.energizacao_prevista) : ""}</td>
                <td>{a.coordenador?.nome || <span className="falta">—</span>}</td>
                <td>{a.pendencias_abertas ? <Link to="/pendencias"><Etiqueta tipo="vermelha">{a.pendencias_abertas}</Etiqueta></Link> : <span className="suave">0</span>}</td>
                <td className="nowrap acoes-linha">
                  {pode.editar && (
                    <button className="botao botao-pequeno" onClick={() => setEditando(a)}>Editar</button>
                  )}
                  {pode.admin && <button className="botao botao-pequeno" onClick={() => setMesclando(a)}>Mesclar</button>}
                  {pode.admin && <button className="botao botao-pequeno botao-perigo" onClick={() => excluir(a)}>×</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      )}
      <Modal titulo={editando?.id ? "Editar ativo" : "Novo ativo"} aberto={Boolean(editando)} aoFechar={() => setEditando(null)}>
        {editando && <FormAtivo inicial={editando} aoFechar={() => setEditando(null)} aoSalvar={atualizar} />}
      </Modal>
      <Modal titulo={`Mesclar ${mesclando?.nome || ""}`} aberto={Boolean(mesclando)} aoFechar={() => setMesclando(null)} largura={520}>
        {mesclando && <Mesclar origem={mesclando} aoFechar={() => setMesclando(null)} aoConcluir={atualizar} />}
      </Modal>
    </>
  );
}

/** Lista simples (coordenadores técnicos): nome + extras. */
export function ListaSimples({ caminho, titulo, extras = [], novo, aoMudar }) {
  const { pode } = useApp();
  const { dados, erro, carregando, recarregar } = useDados(caminho);
  const [editando, setEditando] = useState(null);
  const [erroForm, setErroForm] = useState("");

  async function salvar(e) {
    e.preventDefault();
    try {
      const { id, ...corpo } = editando;
      if (id) await api(`${caminho}/${id}`, { method: "PUT", body: corpo });
      else await api(caminho, { method: "POST", body: corpo });
      avisar("Salvo.");
      setEditando(null);
      recarregar();
      aoMudar?.();
    } catch (err) {
      setErroForm(err.message);
    }
  }
  async function excluir(item) {
    if (!confirmar(`Excluir ${item.nome}?`)) return;
    try {
      await api(`${caminho}/${item.id}`, { method: "DELETE" });
      recarregar();
      aoMudar?.();
    } catch (e) {
      avisar(e.message, "erro");
    }
  }

  if (carregando && !dados) return <Carregando />;
  return (
    <>
      <Erro>{erro}</Erro>
      <div className="filtros">
        <div className="espaco" />
        {pode.editar && <button className="botao botao-primario" onClick={() => { setErroForm(""); setEditando({ ...novo }); }}>+ Adicionar</button>}
      </div>
      {!dados?.length ? <Vazio>Nada cadastrado.</Vazio> : (
        <div className="tabela-caixa">
          <table className="tabela">
            <thead><tr><th>Nome</th>{extras.map((x) => <th key={x.campo}>{x.rotulo}</th>)}<th aria-label="Ações" /></tr></thead>
            <tbody>
              {dados.map((item) => (
                <tr key={item.id}>
                  <td className="forte">{item.nome}</td>
                  {extras.map((x) => <td key={x.campo}>{x.exibir ? x.exibir(item[x.campo]) : item[x.campo]}</td>)}
                  <td className="nowrap acoes-linha">
                    {pode.editar && <button className="botao botao-pequeno" onClick={() => { setErroForm(""); setEditando({ ...item }); }}>Editar</button>}
                    {pode.admin && <button className="botao botao-pequeno botao-perigo" onClick={() => excluir(item)}>×</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Modal titulo={editando?.id ? `Editar ${titulo}` : `Novo(a) ${titulo}`} aberto={Boolean(editando)} aoFechar={() => setEditando(null)} largura={480}>
        {editando && (
          <form onSubmit={salvar} className="form-coluna">
            <Campo rotulo="Nome"><input value={editando.nome} required onChange={(e) => setEditando({ ...editando, nome: e.target.value })} /></Campo>
            {extras.map((x) => (
              <Campo key={x.campo} rotulo={x.rotulo} dica={x.dica}>
                {x.tipo === "bool" ? (
                  <input type="checkbox" checked={Boolean(editando[x.campo])} onChange={(e) => setEditando({ ...editando, [x.campo]: e.target.checked })} />
                ) : (
                  <input value={editando[x.campo] || ""} onChange={(e) => setEditando({ ...editando, [x.campo]: e.target.value })} />
                )}
              </Campo>
            ))}
            <Erro>{erroForm}</Erro>
            <div className="acoes">
              <button type="button" className="botao" onClick={() => setEditando(null)}>Cancelar</button>
              <button className="botao botao-primario">Salvar</button>
            </div>
          </form>
        )}
      </Modal>
    </>
  );
}

export default function Cadastros() {
  const { recarregarListas, pode } = useApp();
  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Ativos</h1>
          <p className="subtitulo">Obras e ativos com efetivo, técnicos SST mobilizados, situação e coordenador. Use o filtro de engenharia no topo para ver Geração, Transmissão ou Projetos Estratégicos.</p>
        </div>
      </header>
      {pode.importar && (
        <PainelImportacao tipo="ativos" caminho="/importacoes/ativos" titulo="Atualizar ativos pela planilha Gestão de Ativos"
          descricao="Aba Matriz. Inclui obras novas, atualiza situação, datas, gestores e equipe SST e mescla nomes duplicados. Célula vazia não apaga dado; nenhuma movimentação é perdida. Ativo sem tipo de engenharia é completado pelo nome (SE/LT = Transmissão, UHE/EOL = Geração) ou pelo coordenador."
          aoConcluir={recarregarListas} />
      )}
      <Ativos />
    </section>
  );
}
