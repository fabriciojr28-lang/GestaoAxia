import { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api, token } from "../api";
import { useApp } from "../contexto";
import Icone from "./Icone";
import { CampoSenha, Modal, Requisitos, avisar } from "./ui";

const primeiroNome = (nome = "") => {
  const p = nome.trim().split(/\s+/)[0] || "";
  return p.charAt(0).toUpperCase() + p.slice(1).toLowerCase();
};

const SENHA_VAZIA = { senha_atual: "", senha_nova: "", confirmar: "" };

function TrocarSenha({ aberto, aoFechar, obrigatoria }) {
  const { usuario, atualizarUsuario, sair } = useApp();
  const [form, setForm] = useState(SENHA_VAZIA);
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  const muda = (c) => (v) => { setForm((f) => ({ ...f, [c]: v })); setErro(""); };
  useEffect(() => { if (aberto) { setForm(SENHA_VAZIA); setErro(""); } }, [aberto]);

  const requisitos = [
    ["Ter pelo menos 8 caracteres", form.senha_nova.length >= 8],
    [obrigatoria ? "Ser diferente da senha provisória (a antiga)" : "Ser diferente da senha atual (a antiga)",
      Boolean(form.senha_nova) && form.senha_nova !== form.senha_atual],
    ["Ser digitada igual nos campos “Nova senha” e “Repita a nova senha”", Boolean(form.confirmar) && form.senha_nova === form.confirmar],
  ];
  const valido = Boolean(form.senha_atual) && requisitos.every(([, ok]) => ok);

  async function enviar(e) {
    e.preventDefault();
    if (!valido) return setErro("Confira os itens marcados em vermelho.");
    setEnviando(true);
    try {
      const r = await api("/auth/senha", { method: "POST", body: { senha_atual: form.senha_atual, senha_nova: form.senha_nova } });
      token.set(r.access_token); // a senha nova invalida o token antigo: segue logado com o novo
      avisar(obrigatoria ? "Senha criada. Use a nova senha nos próximos acessos." : "Senha alterada. Use a nova senha no próximo acesso.");
      atualizarUsuario({ trocar_senha: false });
      aoFechar();
    } catch (err) {
      setErro(err.message === "Senha atual incorreta."
        ? (obrigatoria ? "A senha provisória não confere. Digite a senha que você recebeu." : "A senha atual não confere.")
        : err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Modal titulo={obrigatoria ? "Crie a sua senha" : "Trocar minha senha"} aberto={aberto}
      aoFechar={obrigatoria ? () => {} : aoFechar} semFechar={obrigatoria} largura={440}>
      <form onSubmit={enviar} className="form-coluna form-senha" autoComplete="on">
        {obrigatoria && (
          <p className="suave">Olá, {primeiroNome(usuario.nome)}. Você entrou com uma senha provisória: escolha uma senha só sua para continuar.</p>
        )}
        {/* ajuda o gerenciador de senhas do navegador a salvar a senha nova no login certo */}
        <input type="email" name="username" autoComplete="username" value={usuario.email} readOnly hidden />
        <CampoSenha rotulo={obrigatoria ? "Senha provisória (a que você recebeu)" : "Senha atual"} nova={false}
          nome="senha-atual" valor={form.senha_atual} aoMudar={muda("senha_atual")} minimo={0} />
        <CampoSenha rotulo="Nova senha" nome="senha-nova" valor={form.senha_nova} aoMudar={muda("senha_nova")} />
        <CampoSenha rotulo="Repita a nova senha" nome="senha-confirmar" valor={form.confirmar} aoMudar={muda("confirmar")}
          dica={!form.confirmar ? "Digite de novo a mesma nova senha, para confirmar."
            : form.confirmar === form.senha_nova ? "✓ Confere com a nova senha." : "Ainda não confere com a nova senha."} />
        <Requisitos titulo="A nova senha precisa:" itens={requisitos} conferir={Boolean(form.senha_nova)} />
        {erro && <div className="erro-bloco">{erro}</div>}
        <div className="acoes">
          {obrigatoria
            ? <button type="button" className="botao" onClick={sair}>Sair</button>
            : <button type="button" className="botao" onClick={aoFechar}>Cancelar</button>}
          <button className="botao botao-primario" disabled={!valido || enviando}>
            {enviando ? "Salvando…" : obrigatoria ? "Criar minha senha" : "Salvar nova senha"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/**
 * Tabelas sem rolagem lateral: cada célula recebe o nome da coluna (data-rotulo) para que,
 * quando não couber na largura, a linha vire um cartão com "rótulo: valor" quebrando para baixo.
 */
const LARGURA_MINIMA_COLUNA = 95; // px por coluna para a tabela ficar confortável

function useTabelasResponsivas(ref) {
  useEffect(() => {
    const raiz = ref.current;
    if (!raiz) return undefined;
    let agendado = 0;
    const ajustar = () => {
      agendado = 0;
      raiz.querySelectorAll("table.tabela").forEach((tabela) => {
        const titulos = [...tabela.querySelectorAll("thead th")].map((th) => th.textContent.trim());
        tabela.querySelectorAll("tbody tr").forEach((tr) => {
          [...tr.children].forEach((td, i) => {
            if (td.dataset.rotulo !== (titulos[i] || "")) td.dataset.rotulo = titulos[i] || "";
          });
        });
        const caixa = tabela.parentElement;
        tabela.classList.remove("tabela-cartoes");
        const disponivel = caixa.clientWidth;
        const estoura = tabela.scrollWidth > disponivel + 1;
        // tabela compacta (poucas colunas, dentro de cartões) só vira cartões quando realmente não cabe
        const apertada = tabela.classList.contains("tabela-compacta")
          ? disponivel < 360
          : tabela.classList.contains("tabela-painel") ? disponivel < 760
          : disponivel < titulos.length * LARGURA_MINIMA_COLUNA || disponivel < 600;
        tabela.classList.toggle("tabela-cartoes", estoura || apertada);
      });
    };
    const agendar = () => {
      if (!agendado) agendado = requestAnimationFrame(ajustar);
    };
    ajustar();
    const mutacoes = new MutationObserver(agendar);
    mutacoes.observe(raiz, { childList: true, subtree: true });
    const tamanho = new ResizeObserver(agendar);
    tamanho.observe(raiz);
    return () => {
      mutacoes.disconnect();
      tamanho.disconnect();
      cancelAnimationFrame(agendado);
    };
  }, [ref]);
}

// abas sem ativo/coordenador: o filtro de engenharia não se aplica
const SEM_ENGENHARIA = ["/usuarios", "/acoes-incidente", "/alteracoes"];

/** Filtro geral por tipo de engenharia: vale para todas as abas e fica lembrado no navegador. */
function BarraEngenharia() {
  const { opcoes, engenharia, setEngenharia } = useApp();
  const tipos = { "": "Todas", ...(opcoes?.tipos_engenharia || {}) };
  return (
    <div className={`barra-engenharia${engenharia ? " filtrando" : ""}`}>
      <span className="barra-engenharia-rotulo">Tipo de engenharia</span>
      <div className="abas" role="tablist" aria-label="Filtrar por tipo de engenharia">
        {Object.entries(tipos).map(([k, rotulo]) => (
          <button key={k || "todas"} type="button" role="tab" aria-selected={engenharia === k}
            className={engenharia === k ? "ativa" : ""} onClick={() => setEngenharia(k)}>{rotulo}</button>
        ))}
      </div>
      {engenharia && <span className="barra-engenharia-aviso">Todas as abas mostram só {tipos[engenharia]}.</span>}
    </div>
  );
}

const iniciais = (nome = "") => nome.split(" ").filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase();

export default function Layout() {
  const { usuario, opcoes, sair, pode } = useApp();
  const [senhaAberta, setSenhaAberta] = useState(false);
  const [menuAberto, setMenuAberto] = useState(false);
  const conteudo = useRef(null);
  const local = useLocation();
  useTabelasResponsivas(conteudo);
  useEffect(() => setMenuAberto(false), [local.pathname]);
  // folgas/férias que começaram e esperam o coordenador confirmar se o técnico saiu (contador no menu)
  const [aConfirmar, setAConfirmar] = useState(0);
  useEffect(() => {
    if (!pode.coordenador) return;
    api("/programacao", { params: { aguardando: true } }).then((l) => setAConfirmar(l.length)).catch(() => {});
  }, [pode.coordenador, local.pathname]);

  // técnico: o que chegou nas obras dele e ainda não foi visto (avisos no menu e nas abas da Minha obra)
  const [novidades, setNovidades] = useState({ itens: [] });
  const buscarNovidades = useCallback(() => {
    if (!pode.tecnico || document.visibilityState !== "visible") return;
    api("/minha-obra/novidades").then(setNovidades).catch(() => {});
  }, [pode.tecnico]);
  useEffect(() => {
    if (!pode.tecnico) return undefined;
    buscarNovidades();
    const relogio = setInterval(buscarNovidades, 60000);
    document.addEventListener("visibilitychange", buscarNovidades); // voltou para a aba do navegador
    return () => { clearInterval(relogio); document.removeEventListener("visibilitychange", buscarNovidades); };
  }, [pode.tecnico, buscarNovidades]);
  const qtdNovidades = novidades.itens.reduce((s, i) => s + i.qtd, 0);

  const secoes = pode.tecnico
    ? [{ titulo: "Minha área", itens: [{ para: "/", rotulo: "Minha obra", icone: "cadastros", fim: true,
        contador: qtdNovidades, aviso: "Novidades que você ainda não viu" }] }]
    : pode.equipe
    ? [{ titulo: "Minha área", itens: [
        { para: "/movimentacoes", rotulo: "Movimentações", icone: "movimentacoes" },
        { para: "/ativos", rotulo: "Meus ativos", icone: "cadastros" },
        { para: "/colaboradores", rotulo: "Minha equipe", icone: "colaboradores" },
        { para: "/cronograma", rotulo: "Cronograma de visitas", icone: "calendario" },
        { para: "/folgas-ferias", rotulo: "Folga / Férias", icone: "folga", contador: aConfirmar },
        { para: "/plano-acao", rotulo: "Plano de Ação", icone: "plano" },
        { para: "/pro", rotulo: "Evidências PRO", icone: "pro" },
        { para: "/pendencias", rotulo: "Pendências", icone: "pendencias" },
        { para: "/ocorrencias", rotulo: "Ocorrências", icone: "ocorrencias" },
        { para: "/alteracoes", rotulo: "Histórico de alterações", icone: "historico" },
      ] }]
    : [
        { titulo: pode.lote ? "Gestão do lote" : "Visão geral", itens: [
          { para: "/", rotulo: "Painel", icone: "painel", fim: true },
          { para: "/ocorrencias", rotulo: "Ocorrências", icone: "ocorrencias" },
        ] },
        { titulo: "Operação", itens: [
          { para: "/movimentacoes", rotulo: "Movimentações", icone: "movimentacoes" },
          { para: "/fechamento", rotulo: "Fechamento mensal", icone: "fechamento" },
          { para: "/cronograma", rotulo: "Cronograma de visitas", icone: "calendario" },
          { para: "/folgas-ferias", rotulo: "Folga / Férias", icone: "folga" },
          { para: "/plano-acao", rotulo: "Plano de Ação", icone: "plano" },
          ...(pode.geral ? [{ para: "/acoes-incidente", rotulo: "Ações de incidentes", icone: "incidente" }] : []),
          { para: "/pro", rotulo: "Evidências PRO", icone: "pro" },
          { para: "/pendencias", rotulo: "Pendências", icone: "pendencias" },
        ] },
        { titulo: "Cadastros", itens: [
          { para: "/colaboradores", rotulo: "Colaboradores", icone: "colaboradores" },
          { para: "/cadastros", rotulo: "Ativos", icone: "cadastros" },
          { para: "/alteracoes", rotulo: "Histórico de alterações", icone: "historico" },
          ...(pode.admin ? [{ para: "/usuarios", rotulo: "Usuários e acessos", icone: "usuarios" }] : []),
        ] },
      ];

  const perfil = pode.tecnico ? "Técnico SST" : pode.lote ? `Adm. do lote · ${usuario.coordenador?.nome || ""}`
    : usuario.coordenador ? usuario.coordenador.nome : opcoes?.perfis?.[usuario.perfil]?.split(" (")[0];

  return (
    <div className={`app${menuAberto ? " menu-aberto" : ""}`}>
      <header className="barra-topo">
        <button className="botao-icone-claro" onClick={() => setMenuAberto(true)} aria-label="Abrir menu">
          <Icone nome="menu" tamanho={22} />
        </button>
        <span className="barra-topo-marca"><span className="marca-logo">AX</span> GestaoAxia</span>
        <span className="avatar avatar-pequeno" title={usuario.nome}>{iniciais(usuario.nome)}</span>
      </header>
      <div className="lateral-fundo" onClick={() => setMenuAberto(false)} />

      <aside className="lateral">
        <div className="marca">
          <span className="marca-logo">AX</span>
          <div className="marca-texto">
            <strong>GestaoAxia</strong>
            <small>SST · Axia Nordeste</small>
          </div>
          <button className="botao-icone-claro lateral-fechar" onClick={() => setMenuAberto(false)} aria-label="Fechar menu">
            <Icone nome="fechar" />
          </button>
        </div>
        <nav className="nav">
          {secoes.map((s) => (
            <div key={s.titulo} className="nav-secao">
              <span className="nav-titulo">{s.titulo}</span>
              {s.itens.map((i) => (
                <NavLink key={i.para} to={i.para} end={i.fim} className="nav-item">
                  <Icone nome={i.icone} />
                  <span>{i.rotulo}</span>
                  {i.contador > 0 && <span className="nav-contador" title={i.aviso || "Aguardando confirmação de saída"}>{i.contador}</span>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="cartao-usuario">
          <span className="avatar">{iniciais(usuario.nome)}</span>
          <div className="cartao-usuario-texto">
            <strong>{usuario.nome}</strong>
            <small>{perfil}</small>
          </div>
          <div className="cartao-usuario-acoes">
            <button className="botao-icone-claro" onClick={() => setSenhaAberta(true)} title="Trocar senha" aria-label="Trocar senha">
              <Icone nome="chave" tamanho={16} />
            </button>
            <button className="botao-icone-claro" onClick={sair} title="Sair" aria-label="Sair">
              <Icone nome="sair" tamanho={16} />
            </button>
          </div>
        </div>
      </aside>

      <main className="conteudo" ref={conteudo}>
        {pode.interno && !SEM_ENGENHARIA.includes(local.pathname) && <BarraEngenharia />}
        <Outlet context={{ novidades, buscarNovidades }} />
      </main>
      <TrocarSenha aberto={senhaAberta || usuario.trocar_senha} obrigatoria={usuario.trocar_senha}
        aoFechar={() => setSenhaAberta(false)} />
    </div>
  );
}
