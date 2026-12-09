/**
 * Dashboards de cada aba. Recebem a MESMA lista que a tabela da aba (já com os filtros aplicados),
 * então o que aparece segue os filtros e, para coordenador, só a parte dele.
 */
import { hojeISO, num, pct } from "../util";
import { CartaoBarras, EfetivoPorAtivo, Indicador, PorEngenharia, contar } from "./Graficos";
import { PorTecnico } from "./ui";

const ROTULO = (dic) => (k) => (k ? dic?.[k] || k : "");
const somaPor = (lista, chave, valor, limite = 10) => {
  const m = new Map();
  lista.forEach((x) => {
    const k = chave(x);
    const v = valor(x) || 0;
    if (k && v) m.set(k, (m.get(k) || 0) + v);
  });
  return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, limite);
};
const dias = (de, ate) => Math.max(0, Math.round((new Date(`${ate}T00:00:00`) - new Date(`${de}T00:00:00`)) / 86400000));
const emDias = (n) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE");
};

// ------------------------------------------------------------------ colaboradores

export function DashColaboradores({ lista, base = lista, opcoes }) {
  const ativos = lista.filter((c) => c.situacao !== "DESMOBILIZADO");
  const por = (s) => lista.filter((c) => c.situacao === s).length;
  const incompletos = ativos.filter((c) => c.pendencias_cadastro.length);
  const total = lista.length;
  const u = "colaborador(es)";
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Colaboradores" valor={num(total)} detalhe={`${num(ativos.length)} em campo (não desmobilizados)`} />
        <Indicador rotulo="Mobilizados" valor={num(por("MOBILIZADO"))} destaque="verde" />
        <Indicador rotulo="Folga / férias / afastado" valor={num(por("FOLGA") + por("FERIAS") + por("AFASTADO"))} destaque="amarela"
          detalhe={`${por("FOLGA")} folga · ${por("FERIAS")} férias · ${por("AFASTADO")} afastado`} />
        <Indicador rotulo="Desmobilizados" valor={num(por("DESMOBILIZADO"))} />
        <Indicador rotulo="Cadastros incompletos" valor={num(incompletos.length)} destaque={incompletos.length ? "laranja" : "verde"}
          detalhe="entre os que estão em campo" />
        <Indicador rotulo="Sem veículo ou hospedagem" valor={num(ativos.filter((c) => !c.veiculo || !c.hospedagem).length)}
          detalhe="entre os que estão em campo" />
      </div>
      <PorEngenharia lista={base} colunas={[
        { rotulo: "Colaboradores", valor: (l) => num(l.length) },
        { rotulo: "Em campo", valor: (l) => num(l.filter((c) => c.situacao !== "DESMOBILIZADO").length) },
        { rotulo: "Mobilizados", valor: (l) => num(l.filter((c) => c.situacao === "MOBILIZADO").length) },
        { rotulo: "Folga / férias / afastado", valor: (l) => num(l.filter((c) => ["FOLGA", "FERIAS", "AFASTADO"].includes(c.situacao)).length) },
        { rotulo: "Cadastros incompletos", valor: (l) => num(l.filter((c) => c.situacao !== "DESMOBILIZADO" && c.pendencias_cadastro.length).length) },
      ]} />
      <div className="grade-2">
        <CartaoBarras titulo="Por situação" itens={contar(lista, (c) => opcoes.situacoes_colaborador[c.situacao],
          { ordem: Object.values(opcoes.situacoes_colaborador) })} total={total} unidade={u} />
        <CartaoBarras titulo="Em campo por coordenador" itens={contar(ativos, (c) => c.coordenador?.nome || "Sem coordenador")}
          total={ativos.length} unidade={u} />
        <CartaoBarras titulo="Em campo por ativo" nota="10 maiores" itens={contar(ativos, (c) => c.ativo_atual?.nome || "Sem obra", { limite: 10 })}
          total={ativos.length} unidade={u} />
        <CartaoBarras titulo="Veículo" nota="em campo" itens={contar(ativos, (c) => ROTULO(opcoes.veiculos)(c.veiculo) || "Não definido",
          { ordem: [...Object.values(opcoes.veiculos), "Não definido"] })} total={ativos.length} unidade={u} />
        <CartaoBarras titulo="Hospedagem" nota="em campo" itens={contar(ativos, (c) => ROTULO(opcoes.hospedagens)(c.hospedagem) || "Não definida",
          { ordem: [...Object.values(opcoes.hospedagens), "Não definida"] })} total={ativos.length} unidade={u} />
        <CartaoBarras titulo="O que falta nos cadastros" nota="em campo"
          itens={contar(ativos.flatMap((c) => c.pendencias_cadastro.map((p) => ({ p }))), "p")} total={ativos.length}
          unidade={u} vazio="Todos os cadastros em campo estão completos." />
        <CartaoBarras titulo="Estado de origem" nota="em campo" itens={contar(ativos, (c) => c.uf_origem || "Não informado", { limite: 10 })}
          total={ativos.length} unidade={u} />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ ativos

/** tecnicos: {ativo_id: nº de técnicos mobilizados} */
export function DashAtivos({ ativos: todos, tecnicos, opcoes, base = todos }) {
  const lista = todos.filter((a) => a.em_uso);
  const hoje = hojeISO();
  const ate90 = emDias(90);
  const efetivo = lista.reduce((s, a) => s + (a.efetivo || 0), 0);
  const tec = lista.reduce((s, a) => s + (tecnicos[a.id] || 0), 0);
  const semTecnico = lista.filter((a) => a.efetivo && !tecnicos[a.id]);
  const u = "ativo(s)";
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Ativos em uso" valor={num(lista.length)} detalhe={`${num(todos.length - lista.length)} fora de uso`} />
        <Indicador rotulo="Efetivo nas obras" valor={num(efetivo)} detalhe={`${num(lista.filter((a) => !a.efetivo).length)} sem efetivo informado`} />
        <Indicador rotulo="Técnicos SST mobilizados" valor={num(tec)}
          detalhe={tec && efetivo ? `${num(Math.round(efetivo / tec))} trabalhadores por técnico` : null} />
        <Indicador rotulo="Obras com efetivo e sem técnico" valor={num(semTecnico.length)} destaque={semTecnico.length ? "vermelha" : "verde"} />
        <Indicador rotulo="Energizações em 90 dias" valor={num(lista.filter((a) => a.energizacao_prevista && a.energizacao_prevista >= hoje && a.energizacao_prevista <= ate90).length)} />
        <Indicador rotulo="Sem coordenador" valor={num(lista.filter((a) => !a.coordenador_id).length)}
          destaque={lista.some((a) => !a.coordenador_id) ? "laranja" : ""} />
      </div>
      <PorEngenharia lista={base.filter((a) => a.em_uso)} colunas={[
        { rotulo: "Ativos em uso", valor: (l) => num(l.length) },
        { rotulo: "Efetivo nas obras", valor: (l) => num(l.reduce((s, a) => s + (a.efetivo || 0), 0)) },
        { rotulo: "Técnicos SST", valor: (l) => num(l.reduce((s, a) => s + (tecnicos[a.id] || 0), 0)) },
        { rotulo: "Trabalhadores por técnico", valor: (l) => <PorTecnico efetivo={l.reduce((s, a) => s + (a.efetivo || 0), 0)}
          tecnicos={l.reduce((s, a) => s + (tecnicos[a.id] || 0), 0)} /> },
        { rotulo: "Obras com efetivo e sem técnico", valor: (l) => num(l.filter((a) => a.efetivo && !tecnicos[a.id]).length) },
        { rotulo: "Pendências abertas", valor: (l) => num(l.reduce((s, a) => s + (a.pendencias_abertas || 0), 0)) },
      ]} />
      <EfetivoTecnicos lista={lista} tecnicos={tecnicos} />
      <div className="grade-2">
        <CartaoBarras titulo="Situação da obra" itens={contar(lista, (a) => ROTULO(opcoes.situacoes_obra)(a.situacao_obra) || "Não informado",
          { ordem: [...Object.values(opcoes.situacoes_obra), "Não informado"] })} total={lista.length} unidade={u} />
        <CartaoBarras titulo="Ativos por coordenador" itens={contar(lista, (a) => a.coordenador?.nome || "Sem coordenador")}
          total={lista.length} unidade={u} />
        <CartaoBarras titulo="Efetivo por ativo" nota="10 maiores · trabalhadores" itens={somaPor(lista, (a) => a.nome, (a) => a.efetivo)}
          total={efetivo} unidade="trabalhador(es)" vazio="Nenhum ativo com efetivo informado." />
        <CartaoBarras titulo="Efetivo por coordenador" nota="trabalhadores" itens={somaPor(lista, (a) => a.coordenador?.nome || "Sem coordenador", (a) => a.efetivo)}
          total={efetivo} unidade="trabalhador(es)" vazio="Nenhum ativo com efetivo informado." />
        <CartaoBarras titulo="Por UF" itens={contar(lista, (a) => a.uf || "Não informada")} total={lista.length} unidade={u} />
        <CartaoBarras titulo="Situação TST" itens={contar(lista, (a) => ROTULO(opcoes.situacoes_tst)(a.situacao_tst) || "Não informado")}
          total={lista.length} unidade={u} />
        <CartaoBarras titulo="Tipo de ativo" itens={contar(lista, (a) => ROTULO(opcoes.tipos_ativo)(a.tipo_ativo) || "Não informado")}
          total={lista.length} unidade={u} />
      </div>
    </>
  );
}

/** Efetivo da obra x técnicos SST mobilizados, obra a obra (antes na aba "Ativos por coordenador"). */
function EfetivoTecnicos({ lista, tecnicos }) {
  const linhas = lista.filter((a) => a.em_uso && (a.efetivo || tecnicos[a.id]))
    .map((a) => ({ id: a.id, nome: a.nome, coordenador: a.coordenador?.nome || "", efetivo: a.efetivo || 0, tecnicos: tecnicos[a.id] || 0 }))
    .sort((a, b) => b.efetivo - a.efetivo || a.nome.localeCompare(b.nome));
  return (
    <div className="cartao cartao-largo">
      <h3>Efetivo da obra × técnicos SST mobilizados</h3>
      <EfetivoPorAtivo linhas={linhas} />
    </div>
  );
}

// ------------------------------------------------------------------ PRO

export function DashPro({ lista, base = lista, opcoes }) {
  const total = lista.length;
  const st = (s) => lista.filter((r) => r.status_documental === s).length;
  const aplic = lista.filter((r) => r.aderencia !== null && r.aderencia !== undefined);
  const aderencia = aplic.length ? aplic.reduce((s, r) => s + r.aderencia, 0) / aplic.length : null;
  const abertos = lista.filter((r) => r.documentos_em_aberto.length);
  const u = "registro(s)";
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Registros de PRO" valor={num(total)} detalhe={`${num(new Set(lista.map((r) => r.ativo_id)).size)} ativos`} />
        <Indicador rotulo="Completos" valor={num(st("Completo"))} destaque="verde"
          detalhe={total ? `${Math.round((st("Completo") / total) * 100)}% dos registros` : null} />
        <Indicador rotulo="Incompletos" valor={num(st("Incompleto"))} destaque={st("Incompleto") ? "laranja" : ""} />
        <Indicador rotulo="Sem evidência" valor={num(st("Sem evidência"))} destaque={st("Sem evidência") ? "vermelha" : ""} />
        <Indicador rotulo="Aderência média" valor={pct(aderencia)} detalhe="documentos OK / aplicáveis" />
        <Indicador rotulo="Prazo vencido" valor={num(lista.filter((r) => r.prazo_vencido).length)}
          destaque={lista.some((r) => r.prazo_vencido) ? "vermelha" : "verde"} />
      </div>
      <PorEngenharia lista={base} colunas={[
        { rotulo: "Registros", valor: (l) => num(l.length) },
        { rotulo: "Completos", valor: (l) => num(l.filter((r) => r.status_documental === "Completo").length) },
        { rotulo: "Incompletos", valor: (l) => num(l.filter((r) => r.status_documental === "Incompleto").length) },
        { rotulo: "Sem evidência", valor: (l) => num(l.filter((r) => r.status_documental === "Sem evidência").length) },
        { rotulo: "Aderência média", valor: (l) => { const a = l.filter((r) => r.aderencia != null); return pct(a.length ? a.reduce((s, r) => s + r.aderencia, 0) / a.length : null); } },
        { rotulo: "Prazo vencido", valor: (l) => num(l.filter((r) => r.prazo_vencido).length) },
      ]} />
      <div className="grade-2">
        <CartaoBarras titulo="Status documental" itens={contar(lista, "status_documental",
          { ordem: ["Completo", "Incompleto", "Sem evidência", "Não aplicável"] })} total={total} unidade={u} />
        <CartaoBarras titulo="Documentos em aberto" nota="quantas vezes cada um falta"
          itens={contar(lista.flatMap((r) => r.documentos_em_aberto.map((d) => ({ d }))), "d")} total={total}
          unidade="ocorrência(s)" vazio="Nenhum documento em aberto." />
        <CartaoBarras titulo="Ativos com documento em aberto" nota="10 maiores" itens={contar(abertos, (r) => r.ativo.nome, { limite: 10 })}
          total={abertos.length} unidade={u} vazio="Nenhum registro com documento em aberto." />
        <CartaoBarras titulo="Contratadas com documento em aberto" nota="10 maiores" itens={contar(abertos, (r) => r.contratada.nome, { limite: 10 })}
          total={abertos.length} unidade={u} vazio="Nenhum registro com documento em aberto." />
        <CartaoBarras titulo="Registros por coordenador" itens={contar(lista, (r) => r.coordenador?.nome || "Sem coordenador")}
          total={total} unidade={u} />
        <CartaoBarras titulo="Registros por ativo" nota="10 maiores" itens={contar(lista, (r) => r.ativo.nome, { limite: 10 })}
          total={total} unidade={u} />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ movimentações

export function DashMovimentacoes({ lista, base = lista, opcoes }) {
  const total = lista.length;
  const tipo = (t) => lista.filter((m) => m.tipo === t);
  const diasDe = (t) => tipo(t).reduce((s, m) => s + (m.data_fim ? dias(m.data_inicio, m.data_fim) + 1 : 0), 0);
  const u = "lançamento(s)";
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Lançamentos" valor={num(total)} detalhe={`${num(new Set(lista.map((m) => m.colaborador_id)).size)} pessoa(s)`} />
        <Indicador rotulo="Folgas" valor={num(tipo("FOLGA").length)} destaque="amarela" detalhe={`${num(diasDe("FOLGA"))} dia(s) lançados`} />
        <Indicador rotulo="Férias" valor={num(tipo("FERIAS").length)} destaque="amarela" detalhe={`${num(diasDe("FERIAS"))} dia(s) lançados`} />
        <Indicador rotulo="Transferências" valor={num(tipo("TRANSFERIDO").length)} />
        <Indicador rotulo="Mobilizações" valor={num(tipo("MOBILIZADO").length + tipo("MOBILIZADO_OBRA").length)} destaque="verde" />
        <Indicador rotulo="Desmobilizações / afastamentos" valor={num(tipo("DESMOBILIZADO").length + tipo("AFASTADO").length)}
          detalhe={`${tipo("DESMOBILIZADO").length} desmob. · ${tipo("AFASTADO").length} afast.`} />
      </div>
      <PorEngenharia lista={base} colunas={[
        { rotulo: "Lançamentos", valor: (l) => num(l.length) },
        { rotulo: "Pessoas", valor: (l) => num(new Set(l.map((m) => m.colaborador_id)).size) },
        { rotulo: "Folgas", valor: (l) => num(l.filter((m) => m.tipo === "FOLGA").length) },
        { rotulo: "Férias", valor: (l) => num(l.filter((m) => m.tipo === "FERIAS").length) },
        { rotulo: "Transferências", valor: (l) => num(l.filter((m) => m.tipo === "TRANSFERIDO").length) },
        { rotulo: "Mobilizações", valor: (l) => num(l.filter((m) => m.tipo.startsWith("MOBILIZADO")).length) },
      ]} />
      <div className="grade-2">
        <CartaoBarras titulo="Por tipo" itens={contar(lista, (m) => opcoes.tipos_movimentacao[m.tipo])} total={total} unidade={u} />
        <CartaoBarras titulo="Por coordenador" itens={contar(lista, (m) => m.coordenador?.nome || "Sem coordenador")} total={total} unidade={u} />
        <CartaoBarras titulo="Por ativo / obra" nota="10 maiores" itens={contar(lista, (m) => m.ativo?.nome || "Sem obra", { limite: 10 })}
          total={total} unidade={u} />
        <CartaoBarras titulo="Colaboradores com mais lançamentos" nota="10 maiores"
          itens={contar(lista, (m) => m.colaborador.nome).slice(0, 10)} total={total} unidade={u} />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ pendências

const IDADES = ["Até 7 dias", "8 a 30 dias", "31 a 90 dias", "Mais de 90 dias"];
const idadeDe = (p, hoje) => {
  const d = dias(p.aberta_em.slice(0, 10), hoje);
  return d <= 7 ? IDADES[0] : d <= 30 ? IDADES[1] : d <= 90 ? IDADES[2] : IDADES[3];
};

export function DashPendencias({ lista, base = lista, opcoes }) {
  const hoje = hojeISO();
  const abertas = lista.filter((p) => p.status === "ABERTA");
  const vencidas = abertas.filter((p) => p.prazo && p.prazo < hoje);
  const u = "pendência(s)";
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Pendências" valor={num(lista.length)} detalhe="com os filtros da tela" />
        <Indicador rotulo="Em aberto" valor={num(abertas.length)} destaque={abertas.length ? "laranja" : "verde"} />
        <Indicador rotulo="Prazo vencido" valor={num(vencidas.length)} destaque={vencidas.length ? "vermelha" : "verde"} />
        <Indicador rotulo="Abertas há mais de 30 dias" valor={num(abertas.filter((p) => dias(p.aberta_em.slice(0, 10), hoje) > 30).length)} />
        <Indicador rotulo="Sem coordenador" valor={num(abertas.filter((p) => !p.coordenador_id).length)} />
        <Indicador rotulo="Resolvidas / justificadas" valor={num(lista.filter((p) => p.status !== "ABERTA").length)} destaque="verde" />
      </div>
      <PorEngenharia lista={base} colunas={[
        { rotulo: "Pendências", valor: (l) => num(l.length) },
        { rotulo: "Em aberto", valor: (l) => num(l.filter((p) => p.status === "ABERTA").length) },
        { rotulo: "Prazo vencido", valor: (l) => num(l.filter((p) => p.status === "ABERTA" && p.prazo && p.prazo < hoje).length) },
        { rotulo: "Abertas há mais de 30 dias", valor: (l) => num(l.filter((p) => p.status === "ABERTA" && dias(p.aberta_em.slice(0, 10), hoje) > 30).length) },
      ]} />
      <div className="grade-2">
        <CartaoBarras titulo="Por tipo" itens={contar(lista, (p) => opcoes.categorias_pendencia[p.categoria])} total={lista.length} unidade={u} />
        <CartaoBarras titulo="Por coordenador" itens={contar(lista, (p) => p.coordenador?.nome || "Sem coordenador")} total={lista.length} unidade={u} />
        <CartaoBarras titulo="Há quanto tempo estão abertas" itens={contar(abertas, (p) => idadeDe(p, hoje), { ordem: IDADES })}
          total={abertas.length} unidade={u} vazio="Nenhuma pendência em aberto." />
        <CartaoBarras titulo="Por ativo" nota="10 maiores" itens={contar(lista, (p) => p.ativo?.nome || "Sem ativo", { limite: 10 })}
          total={lista.length} unidade={u} />
        <CartaoBarras titulo="Por situação" itens={contar(lista, (p) => opcoes.status_pendencia[p.status])} total={lista.length} unidade={u} />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ fechamento mensal

export function DashFechamento({ linhas, base = linhas, opcoes }) {
  const total = linhas.length;
  const soma = (c) => linhas.reduce((s, l) => s + (l[c] || 0), 0);
  const u = "profissional(is)";
  return (
    <>
      <div className="indicadores indicadores-6">
        <Indicador rotulo="Profissionais no mês" valor={num(total)} />
        <Indicador rotulo="Dias de folga" valor={num(soma("dias_folga"))} destaque="amarela" />
        <Indicador rotulo="Dias de férias" valor={num(soma("dias_ferias"))} destaque="amarela" />
        <Indicador rotulo="Dias de afastamento" valor={num(soma("dias_afastado"))} />
        <Indicador rotulo="Sem tipo de veículo" valor={num(linhas.filter((l) => !l.veiculo).length)} destaque={linhas.some((l) => !l.veiculo) ? "laranja" : "verde"} />
        <Indicador rotulo="Sem hospedagem" valor={num(linhas.filter((l) => !l.hospedagem).length)} destaque={linhas.some((l) => !l.hospedagem) ? "laranja" : "verde"} />
      </div>
      <PorEngenharia lista={base} colunas={[
        { rotulo: "Profissionais", valor: (l) => num(l.length) },
        { rotulo: "Dias de folga", valor: (l) => num(l.reduce((s, x) => s + (x.dias_folga || 0), 0)) },
        { rotulo: "Dias de férias", valor: (l) => num(l.reduce((s, x) => s + (x.dias_ferias || 0), 0)) },
        { rotulo: "Sem tipo de veículo", valor: (l) => num(l.filter((x) => !x.veiculo).length) },
        { rotulo: "Sem hospedagem", valor: (l) => num(l.filter((x) => !x.hospedagem).length) },
      ]} />
      <div className="grade-2">
        <CartaoBarras titulo="Veículos" itens={contar(linhas, (l) => ROTULO(opcoes.veiculos)(l.veiculo) || "Sem tipo",
          { ordem: [...Object.values(opcoes.veiculos), "Sem tipo"] })} total={total} unidade={u} />
        <CartaoBarras titulo="Hospedagem" itens={contar(linhas, (l) => ROTULO(opcoes.hospedagens)(l.hospedagem) || "Sem hospedagem",
          { ordem: [...Object.values(opcoes.hospedagens), "Sem hospedagem"] })} total={total} unidade={u} />
        <CartaoBarras titulo="Status no mês" itens={contar(linhas, (l) => ROTULO(opcoes.status_fechamento)(l.status))} total={total} unidade={u} />
        <CartaoBarras titulo="Por coordenador" itens={contar(linhas, (l) => l.coordenador?.nome || "Sem coordenador")} total={total} unidade={u} />
        <CartaoBarras titulo="Por ativo" nota="10 maiores" itens={contar(linhas, (l) => l.ativo?.nome || "Sem ativo", { limite: 10 })}
          total={total} unidade={u} />
        <CartaoBarras titulo="Por UF" itens={contar(linhas, (l) => l.uf || "Não informada")} total={total} unidade={u} />
      </div>
    </>
  );
}
