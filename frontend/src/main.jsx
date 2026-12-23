import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { Avisos, Carregando } from "./components/ui";
import { ProvedorApp, useApp } from "./contexto";
import Cadastros from "./pages/Cadastros";
import Colaboradores from "./pages/Colaboradores";
import Cronograma from "./pages/Cronograma";
import Fechamento from "./pages/Fechamento";
import FolgasFerias from "./pages/FolgasFerias";
import Login from "./pages/Login";
import MeusAtivos from "./pages/MeusAtivos";
import Movimentacoes from "./pages/Movimentacoes";
import Ocorrencias from "./pages/Ocorrencias";
import Painel from "./pages/Painel";
import PlanoAcao from "./pages/PlanoAcao";
import AcoesIncidente from "./pages/AcoesIncidente";
import Pendencias from "./pages/Pendencias";
import Pro from "./pages/Pro";
import Usuarios from "./pages/Usuarios";
import MinhaObra from "./pages/MinhaObra";
import Alteracoes from "./pages/Alteracoes";
import "./estilo.css";

function Rotas() {
  const { usuario, carregando, opcoes, pode } = useApp();
  if (carregando) return <Carregando />;
  if (!usuario || !opcoes) return <Login />;
  const interno = (el) => (pode.interno ? el : <Navigate to="/movimentacoes" replace />);
  if (pode.tecnico) {
    return (
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<MinhaObra />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    );
  }
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={interno(<Painel />)} />
        <Route path="movimentacoes" element={<Movimentacoes />} />
        <Route path="ativos" element={pode.equipe ? <MeusAtivos /> : <Navigate to="/cadastros" replace />} />
        <Route path="colaboradores" element={<Colaboradores />} />
        <Route path="pendencias" element={<Pendencias />} />
        <Route path="folgas-ferias" element={<FolgasFerias />} />
        <Route path="cronograma" element={<Cronograma />} />
        <Route path="fechamento" element={interno(<Fechamento />)} />
        <Route path="pro" element={<Pro />} />
        <Route path="ocorrencias" element={<Ocorrencias />} />
        <Route path="plano-acao" element={<PlanoAcao />} />
        <Route path="acoes-incidente" element={pode.geral ? <AcoesIncidente /> : <Navigate to="/" replace />} />
        <Route path="cadastros" element={interno(<Cadastros />)} />
        <Route path="alteracoes" element={<Alteracoes />} />
        <Route path="usuarios" element={pode.admin ? <Usuarios /> : <Navigate to="/" replace />} />
        <Route path="*" element={<Navigate to={pode.interno ? "/" : "/movimentacoes"} replace />} />
      </Route>
    </Routes>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <ProvedorApp>
      <BrowserRouter>
        <Rotas />
        <Avisos />
      </BrowserRouter>
    </ProvedorApp>
  </StrictMode>,
);
