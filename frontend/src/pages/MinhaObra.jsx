import { useState } from "react";
import { Carregando, Erro, Etiqueta, Vazio, useDados } from "../components/ui";
import { Indicador } from "../components/Graficos";
import { useApp } from "../contexto";
import { dataBR, num } from "../util";

const COR_OBRA = { EM_ANDAMENTO: "verde", RETIRADA_PENDENCIA: "amarela", PARALISADA: "vermelha", A_INICIAR: "azul", FINALIZADO: "neutra" };
const COR_CRITICIDADE = { Alto: "vermelha", Moderado: "laranja", Baixo: "neutra" };
const COR_STATUS = { EXECUCAO: "azul", VERIFICACAO: "roxa", CONCLUIDO: "verde" };
const COR_SITUACAO = { MOBILIZADO: "verde", FOLGA: "amarela", FERIAS: "amarela", AFASTADO: "laranja" };

function Dado({ rotulo, children }) {
  return (
    <div className="ficha-dado">
      <span className="ficha-rotulo">{rotulo}</span>
      <span className="ficha-valor">{children || <span className="suave">—</span>}</span>
    </div>
  );
}

const periodo = (v) => (v.data_inicio === v.data_fim ? dataBR(v.data_inicio) : `${dataBR(v.data_inicio)} a ${dataBR(v.data_fim)}`);

/** Perfil técnico: a obra em que ele está mobilizado, só para consulta. */
export default function MinhaObra() {
  const { opcoes } = useApp();
  const { dados, erro, carregando } = useDados("/minha-obra");
  const [concluidos, setConcluidos] = useState(false);

  if (carregando && !dados) return <Carregando />;
  const a = dados?.ativo;
  const planos = dados?.planos || [];
  const abertos = planos.filter((p) => p.status !== "CONCLUIDO");
  const visiveis = concluidos ? planos : abertos;

  return (
    <section className="minha-obra">
      <header className="pagina-topo">
        <div>
          <h1>{a ? a.nome : "Minha obra"}</h1>
          <p className="subtitulo">
            {a ? "Informações da obra em que você está mobilizado, os planos de ação dela e as próximas visitas do coordenador."
              : "Consulta da obra em que você está mobilizado."}
          </p>
        </div>
      </header>
      <Erro>{erro}</Erro>
      {dados && !a && (
        <Vazio>Você não está vinculado a nenhuma obra no momento. Quando o seu coordenador registrar a sua mobilização, a obra aparece aqui.</Vazio>
      )}
      {a && (
        <>
          <div className="indicadores">
            <Indicador rotulo="Situação da obra" valor={opcoes.situacoes_obra?.[a.situacao_obra] || "Não informada"} />
            <Indicador rotulo="Efetivo da obra" valor={a.efetivo ? num(a.efetivo) : "—"} detalhe={`${dados.equipe.length} técnico(s) SST na obra`} />
            <Indicador rotulo="Planos de ação abertos" valor={num(abertos.length)}
              destaque={abertos.some((p) => p.fora_do_prazo) ? "vermelha" : ""}
              detalhe={abertos.some((p) => p.fora_do_prazo) ? `${abertos.filter((p) => p.fora_do_prazo).length} fora do prazo` : null} />
            <Indicador rotulo="Energização prevista" valor={a.energizacao_prevista ? dataBR(a.energizacao_prevista) : "—"}
              detalhe={a.finalizacao_obra ? `Finalização: ${dataBR(a.finalizacao_obra)}` : null} />
          </div>

          <div className="grade-2">
            <div className="cartao">
              <h3>Informações gerais</h3>
              <div className="ficha">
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

          <h2 className="secao-titulo">Planos de ação da obra</h2>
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
      )}
    </section>
  );
}
