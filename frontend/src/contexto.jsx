import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, quandoSessaoExpirar, token } from "./api";

const Contexto = createContext(null);

/** Sessão do usuário + listas usadas nos formulários (carregadas uma vez). */
export function ProvedorApp({ children }) {
  const [usuario, setUsuario] = useState(null);
  const [carregando, setCarregando] = useState(Boolean(token.get()));
  const [opcoes, setOpcoes] = useState(null);
  const [listas, setListas] = useState({ coordenadores: [], ativos: [] });
  // filtro geral por tipo de engenharia (TRANSMISSAO, GERACAO, PROJETOS), lembrado no navegador
  const [engenharia, setEngenhariaEstado] = useState(() => localStorage.getItem("gestaoaxia.engenharia") || "");
  const setEngenharia = useCallback((v) => {
    localStorage.setItem("gestaoaxia.engenharia", v || "");
    setEngenhariaEstado(v || "");
  }, []);

  /** Tipo de engenharia de qualquer registro: o do ativo; senão o do próprio cadastro; senão o predominante
   *  nas obras do coordenador (mesma regra do servidor). */
  const engDe = useMemo(() => {
    const porAtivo = new Map(listas.ativos.map((a) => [a.id, a.tipo_engenharia]));
    const contagem = new Map();
    listas.ativos.forEach((a) => {
      if (!a.coordenador_id || !a.tipo_engenharia) return;
      const c = contagem.get(a.coordenador_id) || {};
      c[a.tipo_engenharia] = (c[a.tipo_engenharia] || 0) + (a.em_uso ? 4 : 1);
      contagem.set(a.coordenador_id, c);
    });
    const porCoord = new Map([...contagem].map(([k, c]) => [k, Object.entries(c).sort((a, b) => b[1] - a[1])[0][0]]));
    return (r) => {
      if (!r) return "";
      const ativo = r.ativo_atual_id ?? r.ativo_id ?? r.ativo?.id;
      const desmob = r.situacao === "DESMOBILIZADO";
      return (!desmob && porAtivo.get(ativo)) || r.tipo_engenharia || porAtivo.get(ativo)
        || porCoord.get(r.coordenador_id ?? r.coordenador?.id) || "";
    };
  }, [listas.ativos]);
  const naEngenharia = useCallback((r) => !engenharia || engDe(r) === engenharia, [engenharia, engDe]);

  const sair = useCallback(() => {
    token.limpar();
    setUsuario(null);
    setOpcoes(null);
  }, []);

  const recarregarListas = useCallback(async () => {
    const [coordenadores, ativos] = await Promise.all([api("/coordenadores"), api("/ativos")]);
    setListas({ coordenadores, ativos });
  }, []);

  const iniciar = useCallback(async () => {
    const [eu, ops] = await Promise.all([api("/auth/eu"), api("/opcoes")]);
    setUsuario(eu);
    setOpcoes(ops);
    if (eu.perfil !== "tecnico") await recarregarListas(); // o técnico só enxerga a própria obra
  }, [recarregarListas]);

  useEffect(() => {
    quandoSessaoExpirar(sair);
    if (token.get()) {
      iniciar().catch(sair).finally(() => setCarregando(false));
    }
  }, [iniciar, sair]);

  async function entrar(email, senha) {
    const r = await api("/auth/login", { method: "POST", form: { username: email, password: senha } });
    token.set(r.access_token);
    await iniciar();
  }

  const perfil = usuario?.perfil;
  const permissoes = {
    interno: ["admin", "editor", "leitura", "gestor_lote"].includes(perfil), // telas de gestão
    geral: ["admin", "editor", "leitura"].includes(perfil), // a empresa toda (não recortada num lote)
    editar: ["admin", "editor", "gestor_lote"].includes(perfil),
    importar: ["admin", "editor"].includes(perfil), // planilhas gerais alimentam todos os lotes
    lancar: ["admin", "editor", "coordenador", "gestor_lote"].includes(perfil),
    admin: perfil === "admin",
    coordenador: ["coordenador", "gestor_lote"].includes(perfil), // dados recortados nas obras de um coordenador
    equipe: perfil === "coordenador", // só a "Minha área"
    lote: perfil === "gestor_lote",
    tecnico: perfil === "tecnico", // só a obra em que está mobilizado
  };

  return (
    <Contexto.Provider
      value={{ usuario, atualizarUsuario: (d) => setUsuario((u) => ({ ...u, ...d })), carregando, opcoes, listas, recarregarListas, entrar, sair, pode: permissoes,
        engenharia: permissoes.interno ? engenharia : "", setEngenharia, engDe, naEngenharia: permissoes.interno ? naEngenharia : () => true }}
    >
      {children}
    </Contexto.Provider>
  );
}

export const useApp = () => useContext(Contexto);
