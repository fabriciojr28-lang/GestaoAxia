import { useState } from "react";
import { api } from "../api";
import { Campo, Carregando, Erro, Etiqueta, Modal, Selecao, Vazio, avisar, limparVazios, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { ListaSimples } from "./Cadastros";

const COR_PERFIL = { admin: "roxa", editor: "azul", coordenador: "verde", leitura: "neutra" };

function FormUsuario({ inicial, aoSalvar, aoFechar }) {
  const { opcoes, listas } = useApp();
  const [form, setForm] = useState(inicial);
  const [erro, setErro] = useState("");
  const muda = (c) => (v) => setForm((f) => ({ ...f, [c]: v }));

  function aoEscolherCoordenador(id) {
    const coord = listas.coordenadores.find((c) => String(c.id) === id);
    setForm((f) => ({ ...f, coordenador_id: id, nome: f.nome || (coord ? coord.nome : "") }));
  }

  async function salvar(e) {
    e.preventDefault();
    try {
      const { id, ...resto } = form;
      const corpo = limparVazios(resto, ["coordenador_id", "senha"]);
      if (id) await api(`/usuarios/${id}`, { method: "PUT", body: corpo });
      else await api("/usuarios", { method: "POST", body: corpo });
      avisar(id ? "Usuário atualizado." : "Usuário criado. Envie o e-mail e a senha inicial para a pessoa.");
      aoSalvar();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <form onSubmit={salvar} className="form-coluna">
      <Campo rotulo="Perfil de acesso">
        <Selecao valor={form.perfil} aoMudar={muda("perfil")} opcoes={opcoes.perfis} vazio={null} />
      </Campo>
      {form.perfil === "coordenador" && (
        <Campo rotulo="Coordenador técnico" dica="Este login verá e lançará movimentações só da equipe deste coordenador">
          <Selecao valor={form.coordenador_id} aoMudar={aoEscolherCoordenador} opcoes={listas.coordenadores} obrigatorio />
        </Campo>
      )}
      {form.perfil === "gestor_lote" && (
        <Campo rotulo="Lote: obras do coordenador" dica="Administra tudo das obras deste coordenador (ex.: Lote 03 = AMERICO DOS SANTOS): painel, ativos, colaboradores, movimentações, PRO, pendências e fechamento. Não vê os outros lotes nem as importações gerais.">
          <Selecao valor={form.coordenador_id} aoMudar={muda("coordenador_id")} opcoes={listas.coordenadores} obrigatorio />
        </Campo>
      )}
      <Campo rotulo="Nome"><input value={form.nome} required minLength={2} onChange={(e) => muda("nome")(e.target.value)} /></Campo>
      <Campo rotulo="E-mail (login)"><input type="email" value={form.email} required onChange={(e) => muda("email")(e.target.value)} /></Campo>
      <Campo rotulo={form.id ? "Nova senha" : "Senha inicial"} dica={form.id ? "Deixe em branco para manter a atual" : "Mínimo de 8 caracteres — a pessoa pode trocar depois"}>
        <input type="text" value={form.senha} minLength={8} required={!form.id} autoComplete="new-password"
          onChange={(e) => muda("senha")(e.target.value)} />
      </Campo>
      <label className="check"><input type="checkbox" checked={form.ativo} onChange={(e) => muda("ativo")(e.target.checked)} /> Acesso liberado</label>
      <Erro>{erro}</Erro>
      <div className="acoes">
        <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>
        <button className="botao botao-primario">Salvar</button>
      </div>
    </form>
  );
}

export default function Usuarios() {
  const { opcoes, usuario, listas, recarregarListas } = useApp();
  const { dados, erro, carregando, recarregar } = useDados("/usuarios");
  const [editando, setEditando] = useState(null);
  const comLogin = new Set((dados || []).filter((u) => u.perfil === "coordenador").map((u) => u.coordenador_id));
  const semLogin = dados ? listas.coordenadores.filter((c) => c.em_atividade && !comLogin.has(c.id)) : [];
  const criarLogin = (c) => setEditando({
    email: (c.email || "").split(/[,;]/)[0].trim(), nome: c.nome, perfil: "coordenador",
    coordenador_id: String(c.id), senha: "", ativo: true,
  });

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Usuários e acessos</h1>
          <p className="subtitulo">Cada pessoa entra com o próprio e-mail. Coordenadores acessam só os próprios ativos, equipe, pendências e movimentações.</p>
        </div>
        <button className="botao botao-primario" onClick={() => setEditando({ email: "", nome: "", perfil: "coordenador", coordenador_id: "", senha: "", ativo: true })}>
          + Novo usuário
        </button>
      </header>
      <Erro>{erro}</Erro>
      {semLogin.length > 0 && (
        <div className="cartao sem-login">
          <h2>Coordenadores ainda sem login</h2>
          <p className="suave">Ao entrar, cada um vê só os próprios ativos, a equipe, as pendências, as movimentações e as ocorrências.</p>
          <ul>
            {semLogin.map((c) => (
              <li key={c.id}>
                <span className="forte">{c.nome}</span>
                {c.email ? <span className="suave">{c.email}</span> : <span className="suave">sem e-mail no cadastro</span>}
                <button className="botao botao-pequeno" onClick={() => criarLogin(c)}>Criar login</button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {carregando && !dados ? <Carregando /> : !dados?.length ? <Vazio>Nenhum usuário.</Vazio> : (
        <div className="tabela-caixa">
          <table className="tabela">
            <thead><tr><th>Nome</th><th>E-mail</th><th>Perfil</th><th>Equipe</th><th>Último acesso</th><th>Situação</th><th aria-label="Ações" /></tr></thead>
            <tbody>
              {dados.map((u) => (
                <tr key={u.id}>
                  <td className="forte">{u.nome}{u.id === usuario.id && <span className="suave"> (você)</span>}</td>
                  <td>{u.email}</td>
                  <td><Etiqueta tipo={COR_PERFIL[u.perfil]}>{opcoes.perfis[u.perfil]?.split(" (")[0]}</Etiqueta></td>
                  <td>{u.coordenador?.nome || ""}</td>
                  <td className="suave">{u.ultimo_acesso ? new Date(u.ultimo_acesso).toLocaleString("pt-BR") : "nunca entrou"}</td>
                  <td>{u.ativo ? <Etiqueta tipo="verde">liberado</Etiqueta> : <Etiqueta tipo="vermelha">bloqueado</Etiqueta>}</td>
                  <td className="acoes-linha">
                    <button className="botao botao-pequeno" onClick={() => setEditando({ ...u, coordenador_id: u.coordenador_id ? String(u.coordenador_id) : "", senha: "" })}>Editar</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h2 className="secao-titulo">Coordenadores técnicos</h2>
      <p className="suave">Cadastro de cada coordenador: é a ele que os ativos, a equipe e as pendências ficam ligados, e o e-mail daqui recebe os avisos de pendências. O login de acesso é criado acima.</p>
      <ListaSimples caminho="/coordenadores" titulo="coordenador" novo={{ nome: "", apelido: "", email: "", em_atividade: true }}
        aoMudar={recarregarListas}
        extras={[
          { campo: "apelido", rotulo: "Nome curto", dica: "Como aparece nas planilhas antigas" },
          { campo: "email", rotulo: "E-mail", dica: "Recebe os avisos de pendências. Mais de um: separe por vírgula" },
          { campo: "em_atividade", rotulo: "Em atividade", tipo: "bool", exibir: (v) => (v ? <Etiqueta tipo="verde">sim</Etiqueta> : <Etiqueta>não</Etiqueta>) },
        ]} />

      <Modal titulo={editando?.id ? `Editar ${editando.nome}` : "Novo usuário"} aberto={Boolean(editando)} aoFechar={() => setEditando(null)} largura={520}>
        {editando && <FormUsuario inicial={editando} aoFechar={() => setEditando(null)} aoSalvar={() => { setEditando(null); recarregar(); }} />}
      </Modal>
    </section>
  );
}
