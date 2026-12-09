import { useState } from "react";
import { Link } from "react-router-dom";
import { Carregando, Erro, Etiqueta, PorTecnico, useDados } from "../components/ui";
import { Celula, EfetivoPorAtivo } from "../components/Graficos";
import { dataBR, mesAtualISO, mesBR, num, pct } from "../util";
import { useApp } from "../contexto";

function Indicador({ rotulo, valor, detalhe, destaque, para }) {
  const conteudo = (
    <>
      <span className="indicador-rotulo">{rotulo}</span>
      <span className="indicador-valor">{valor}</span>
      {detalhe && <span className="indicador-detalhe">{detalhe}</span>}
    </>
  );
  const classe = `indicador${destaque ? ` indicador-${destaque}` : ""}`;
  return para ? <Link to={para} className={`${classe} indicador-link`}>{conteudo}</Link> : <div className={classe}>{conteudo}</div>;
}

/** Lista de barras horizontais: rótulo, barra proporcional e valor. */
function Barras({ dados, cor = "azul", vazio = "Sem dados" }) {
  const itens = Object.entries(dados || {}).filter(([, v]) => v > 0);
  if (!itens.length) return <p className="suave">{vazio}</p>;
  const max = Math.max(...itens.map(([, v]) => v));
  return (
    <ul className="barras">
      {itens.map(([rotulo, v]) => (
        <li key={rotulo} title={`${rotulo}: ${num(v)}`}>
          <span className="barra-rotulo">{rotulo}</span>
          <span className="barra-trilho">
            <span className={`barra barra-${cor}`} style={{ width: `${(v / max) * 100}%` }} />
          </span>
          <span className="barra-valor">{num(v)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Valor com barra proporcional dentro da célula da tabela (compara coordenadores de relance). */
function PorCoordenador({ linhas }) {
  if (!linhas.length) return null;
  const max = (campo) => Math.max(...linhas.map((l) => l[campo]));
  const m = { ativos: max("ativos"), em_campo: max("em_campo"), pend: max("pendencias_abertas"), oc: max("ocorrencias_12m"),
    efetivo: max("efetivo_obras") };
  return (
    <div className="tabela-caixa">
      <table className="tabela tabela-painel tabela-coordenadores">
        <thead>
          <tr>
            <th>Coordenador</th><th>Ativos em uso</th><th>Efetivo nas obras</th><th>Equipe em campo</th><th>Fora hoje</th>
            <th>Pendências abertas</th><th>Cadastros incompletos</th><th>Ocorrências (12 meses)</th>
          </tr>
        </thead>
        <tbody>
          {linhas.map((l) => (
            <tr key={l.id}>
              <td className="forte">
                {l.nome}
                {!l.login && <> <Etiqueta tipo="neutra" titulo="Ainda sem login no sistema">sem login</Etiqueta></>}
              </td>
              <td><Celula valor={l.ativos} max={m.ativos} /></td>
              <td><Celula valor={l.efetivo_obras} max={m.efetivo} /></td>
              <td><Celula valor={l.em_campo} max={m.em_campo} /></td>
              <td>{l.fora_hoje ? num(l.fora_hoje) : <span className="suave">0</span>}</td>
              <td>
                <Celula valor={l.pendencias_abertas} max={m.pend} />
                {l.pendencias_vencidas > 0 && <Etiqueta tipo="vermelha">⚠ {l.pendencias_vencidas} vencida(s)</Etiqueta>}
              </td>
              <td>{l.cadastros_incompletos ? <Etiqueta tipo="laranja">{l.cadastros_incompletos} incompleto(s)</Etiqueta> : <span className="suave">0</span>}</td>
              <td><Celula valor={l.ocorrencias_12m} max={m.oc} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Geração × Transmissão × Projetos Estratégicos lado a lado (sempre sobre tudo). Clicar filtra o sistema. */
function ComparativoEngenharia({ linhas, ativo, aoEscolher }) {
  const cols = [
    ["Ativos em uso", (l) => num(l.ativos)],
    ["Efetivo nas obras", (l) => num(l.efetivo_obras)],
    ["Técnicos SST nas obras", (l) => num(l.tecnicos)],
    ["Trabalhadores por técnico", (l) => <PorTecnico efetivo={l.efetivo_obras} tecnicos={l.tecnicos} />],
    ["Pendências abertas", (l) => num(l.pendencias_abertas)],
    ["PRO completos", (l) => (l.pro_registros ? `${num(l.pro_completos)} de ${num(l.pro_registros)} (${pct(l.pro_completos / l.pro_registros)})` : "—")],
    ["Planos de ação abertos", (l) => (l.planos_abertos
      ? <>{num(l.planos_abertos)}{l.planos_fora_prazo > 0 && <> <Etiqueta tipo="vermelha">⚠ {l.planos_fora_prazo} fora do prazo</Etiqueta></>}</>
      : "0")],
    ["Ocorrências 12 meses", (l) => num(l.ocorrencias_12m)],
  ];
  return (
    <div className="tabela-caixa">
      <table className="tabela tabela-painel">
        <thead><tr><th>Tipo de engenharia</th>{cols.map(([r]) => <th key={r}>{r}</th>)}</tr></thead>
        <tbody>
          {linhas.map((l) => (
            <tr key={l.tipo || "nenhum"} className={`linha-clicavel${ativo && ativo === l.tipo ? " linha-selecionada" : ""}`}
              onClick={() => l.tipo && aoEscolher(ativo === l.tipo ? "" : l.tipo)} title={l.tipo ? "Clique para filtrar todo o sistema por este tipo" : undefined}>
              <td className="forte">{l.rotulo}</td>
              {cols.map(([r, f]) => <td key={r}>{f(l)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Painel() {
  const [mes, setMes] = useState(mesAtualISO());
  const { engenharia, setEngenharia } = useApp();
  const { dados: d, erro, carregando } = useDados("/painel", { mes, engenharia }, [engenharia]);

  return (
    <section>
      <header className="pagina-topo">
        <div>
          <h1>Painel</h1>
          <p className="subtitulo">Efetivo, coordenadores, obras, pendências, movimentações e PRO num só lugar.</p>
        </div>
        <label className="campo campo-inline">
          <span className="campo-rotulo">Mês de referência</span>
          <input type="month" value={mes.slice(0, 7)} onChange={(e) => e.target.value && setMes(`${e.target.value}-01`)} />
        </label>
      </header>
      <Erro>{erro}</Erro>
      {carregando && !d ? <Carregando /> : d && (
        <>
          <h2 className="secao-titulo">Por tipo de engenharia</h2>
          <ComparativoEngenharia linhas={d.por_engenharia} ativo={engenharia} aoEscolher={setEngenharia} />

          <h2 className="secao-titulo">Efetivo</h2>
          <div className="indicadores">
            <Indicador rotulo="Em campo" valor={num(d.efetivo.em_campo)} detalhe={`de ${num(d.efetivo.total)} cadastrados`} para="/colaboradores" />
            <Indicador rotulo="Trabalhando hoje" valor={num(d.efetivo.em_campo - d.efetivo.fora_hoje.total)} destaque="verde"
              detalhe="em campo, sem folga/férias/afastamento hoje" />
            <Indicador rotulo="Fora hoje" valor={num(d.efetivo.fora_hoje.total)} destaque="amarela"
              detalhe={`${d.efetivo.fora_hoje.folga} folga · ${d.efetivo.fora_hoje.ferias} férias · ${d.efetivo.fora_hoje.afastado} afastado`} />
            <Indicador rotulo="Cadastros incompletos" valor={num(d.efetivo.cadastros_incompletos)}
              detalhe="sem CPF, matrícula, função ou ativo" destaque={d.efetivo.cadastros_incompletos ? "laranja" : ""}
              para="/colaboradores?pendentes=1" />
          </div>

          <h2 className="secao-titulo">Visão por coordenador</h2>
          <PorCoordenador linhas={d.coordenadores} />

          <h2 className="secao-titulo">Obras</h2>
          <div className="indicadores">
            <Indicador rotulo="Ativos em uso" valor={num(d.obras.em_uso)} para="/cadastros" />
            <Indicador rotulo="Efetivo nas obras" valor={num(d.obras.efetivo_total)}
              detalhe={d.obras.sem_efetivo ? `${d.obras.sem_efetivo} obra(s) sem efetivo informado` : "todas as obras com efetivo"} />
            <Indicador rotulo="Obras em andamento" valor={num(d.obras.por_situacao["Em andamento"] || 0)} destaque="verde" />
            <Indicador rotulo="Energizações em 90 dias" valor={num(d.obras.proximas_energizacoes.length)}
              detalhe={d.obras.proximas_energizacoes[0] ? `próxima: ${d.obras.proximas_energizacoes[0].nome} em ${dataBR(d.obras.proximas_energizacoes[0].data)}` : "nenhuma prevista"} />
            <Indicador rotulo="Em andamento sem ninguém mobilizado" valor={num(d.obras.em_andamento_sem_equipe.length)}
              destaque={d.obras.em_andamento_sem_equipe.length ? "laranja" : ""} detalhe="nenhum colaborador com esta obra como atual" />
          </div>
          <div className="grade-2">
            <div className="cartao">
              <h3>Ativos por situação da obra</h3>
              <Barras dados={d.obras.por_situacao} vazio="Nenhum ativo em uso." />
            </div>
            <div className="cartao">
              <h3>Próximas energizações · 90 dias</h3>
              {d.obras.proximas_energizacoes.length ? (
                <table className="tabela tabela-compacta">
                  <thead><tr><th>Data</th><th>Ativo</th><th>Coordenador</th></tr></thead>
                  <tbody>
                    {d.obras.proximas_energizacoes.map((a) => (
                      <tr key={a.id}>
                        <td className="nowrap">{dataBR(a.data)}</td>
                        <td className="forte">{a.nome}</td>
                        <td className="suave">{a.coordenador || "sem coordenador"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="suave">Nenhuma energização prevista nos próximos 90 dias.</p>}
            </div>
          </div>
          <div className="cartao cartao-largo">
            <h3>Efetivo por ativo · trabalhadores da obra × técnicos SST mobilizados</h3>
            <EfetivoPorAtivo linhas={d.obras.efetivo_por_ativo} />
          </div>
          {d.obras.em_andamento_sem_equipe.length > 0 && (
            <div className="cartao cartao-aviso">
              <h3>Obras em andamento sem ninguém mobilizado no sistema</h3>
              <p className="suave">Confira se falta mobilizar alguém ou atualizar a situação da obra.</p>
              <div className="lista-etiquetas">
                {d.obras.em_andamento_sem_equipe.map((n) => <Etiqueta key={n} tipo="laranja">{n}</Etiqueta>)}
              </div>
            </div>
          )}

          <h2 className="secao-titulo">Pendências</h2>
          <div className="grade-2">
            <div className="indicadores indicadores-coluna">
              <Indicador rotulo="Pendências em aberto" valor={num(d.pendencias.abertas)} para="/pendencias"
                destaque={d.pendencias.abertas ? "laranja" : "verde"} />
              <Indicador rotulo="Com prazo vencido" valor={num(d.pendencias.vencidas)}
                destaque={d.pendencias.vencidas ? "vermelha" : ""}
                detalhe={d.pendencias.sem_coordenador ? `${d.pendencias.sem_coordenador} sem coordenador responsável` : null} />
            </div>
            <div className="cartao">
              <h3>Em aberto por tipo</h3>
              <Barras dados={d.pendencias.por_categoria} cor="laranja" vazio="Nenhuma pendência em aberto." />
            </div>
          </div>

          <h2 className="secao-titulo">Movimentações · {mesBR(d.mes)} {d.mes_fechado && <Etiqueta tipo="neutra">mês fechado</Etiqueta>}</h2>
          <div className="indicadores">
            <Indicador rotulo="Movimentações no mês" valor={num(d.movimentacoes.no_mes)}
              detalhe={`${num(d.movimentacoes.pessoas_movimentadas)} pessoa(s)`} para="/movimentacoes" />
            <Indicador rotulo="Pessoas em folga / férias" valor={num(d.movimentacoes.pessoas_folga_ferias)} />
            <Indicador rotulo="Dias de folga" valor={num(d.movimentacoes.dias_folga)} />
            <Indicador rotulo="Dias de férias" valor={num(d.movimentacoes.dias_ferias)}
              detalhe={d.movimentacoes.dias_afastado ? `+ ${d.movimentacoes.dias_afastado} dia(s) de afastamento` : null} />
          </div>

          <div className="grade-2">
            <div className="cartao">
              <h3>Movimentações por tipo</h3>
              <Barras dados={d.movimentacoes.por_tipo} vazio="Nenhuma movimentação iniciada neste mês." />
            </div>
            <div className="cartao">
              <h3>Últimos lançamentos</h3>
              {d.movimentacoes.ultimas.length ? (
                <ul className="lista-simples">
                  {d.movimentacoes.ultimas.map((u) => (
                    <li key={u.id}>
                      <strong>{u.colaborador}</strong>
                      <span>{u.tipo}{u.ativo && ` · ${u.ativo}`}</span>
                      <span className="suave">{dataBR(u.data_inicio)}{u.data_fim && ` a ${dataBR(u.data_fim)}`}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="suave">Nada lançado neste mês.</p>}
            </div>
          </div>

          <h2 className="secao-titulo">Evidências do PRO</h2>
          <div className="indicadores">
            <Indicador rotulo="Registros de PRO" valor={num(d.pro.registros)} detalhe={`${d.pro.ativos} ativos`} para="/pro" />
            <Indicador rotulo="Completos" valor={num(d.pro.completos)} destaque="verde" />
            <Indicador rotulo="Incompletos" valor={num(d.pro.incompletos)} destaque={d.pro.incompletos ? "laranja" : ""}
              para="/pro?aberto=1" />
            <Indicador rotulo="Completude" valor={pct(d.pro.completude)}
              detalhe={d.pro.prazos_vencidos ? `${d.pro.prazos_vencidos} com prazo vencido` : "registros 100% documentados"}
              destaque={d.pro.prazos_vencidos ? "vermelha" : ""} />
          </div>
          <div className="grade-2">
            <div className="cartao">
              <h3>Documentos em aberto</h3>
              <Barras dados={d.pro.docs_em_aberto} cor="laranja" vazio="Nenhum documento pendente." />
              {Object.values(d.pro.docs_a_validar).some(Boolean) && (
                <>
                  <h4>A validar</h4>
                  <Barras dados={d.pro.docs_a_validar} cor="amarela" />
                </>
              )}
            </div>
            <div className="cartao">
              <h3>Ativos com pendência documental</h3>
              {d.pro.por_ativo.filter((a) => a.docs_em_aberto).length ? (
                <table className="tabela tabela-compacta">
                  <thead><tr><th>Ativo</th><th>Registros</th><th>Docs. em aberto</th><th>Aderência</th></tr></thead>
                  <tbody>
                    {d.pro.por_ativo.filter((a) => a.docs_em_aberto).map((a) => (
                      <tr key={a.ativo}>
                        <td>{a.ativo}</td><td>{a.registros}</td><td>{a.docs_em_aberto}</td><td>{pct(a.aderencia)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="suave">Todos os ativos estão com a documentação completa.</p>}
            </div>
          </div>

          <div className="grade-2">
            <div className="cartao">
              <h3>Veículos e hospedagem · fechamento {mesBR(d.mes)}</h3>
              {d.fechamento.linhas ? (
                <div className="grade-2 grade-interna">
                  <Barras dados={d.fechamento.veiculos} cor="azul" />
                  <Barras dados={d.fechamento.hospedagens} cor="roxa" />
                </div>
              ) : <p className="suave">Fechamento deste mês ainda não gerado. <Link to="/fechamento">Gerar agora</Link></p>}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
