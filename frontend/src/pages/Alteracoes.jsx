import { useState } from "react";
import { Campo, Carregando, Erro, Selecao, useDados } from "../components/ui";
import { useApp } from "../contexto";
import { TabelaAlteracoes } from "./MinhaObra";

const ENTIDADES = { ativo: "Ativos", colaborador: "Colaboradores" };
const QUEM = { tecnico: "Só técnicos", coordenador: "Só coordenadores", admin: "Só administradores", editor: "Só editores" };

/** Rastreabilidade: cada campo de ativo ou colaborador alterado no sistema, com quem, quando e de/para. */
export default function Alteracoes() {
  const { pode } = useApp();
  const [f, setF] = useState({ entidade: "", perfil: "", q: "" });
  const muda = (c) => (v) => setF((x) => ({ ...x, [c]: v }));
  const { dados, erro, carregando } = useDados("/alteracoes", { entidade: f.entidade || undefined, perfil: f.perfil || undefined, limite: 1000 });
  const termo = f.q.trim().toLowerCase();
  const linhas = (dados || []).filter((x) => !termo
    || [x.entidade_nome, x.usuario, x.campo, x.valor_antigo, x.valor_novo].some((v) => (v || "").toLowerCase().includes(termo)));

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Histórico de alterações</h1>
          <p className="subtitulo">
            {pode.coordenador
              ? "Quem alterou o quê nos seus ativos e na sua equipe (inclusive os técnicos): data, hora, valor anterior e novo."
              : "Rastreabilidade das alterações feitas no sistema em ativos e colaboradores: quem, quando, valor anterior e novo. As importações de planilha ficam no relatório de cada importação."}
          </p>
        </div>
      </header>
      <div className="filtros">
        <Campo rotulo="Buscar"><input type="search" placeholder="Ativo, colaborador, pessoa ou campo…" value={f.q} onChange={(e) => muda("q")(e.target.value)} /></Campo>
        <Campo rotulo="Registro"><Selecao valor={f.entidade} aoMudar={muda("entidade")} opcoes={ENTIDADES} vazio="Ativos e colaboradores" /></Campo>
        <Campo rotulo="Quem alterou"><Selecao valor={f.perfil} aoMudar={muda("perfil")} opcoes={QUEM} vazio="Todos" /></Campo>
      </div>
      <Erro>{erro}</Erro>
      {carregando && !dados ? <Carregando /> : <TabelaAlteracoes linhas={linhas} />}
    </section>
  );
}
