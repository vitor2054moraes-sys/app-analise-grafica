import { useState } from "react";
import { useRadar, useRadar13F } from "../../api/cliente";
import { PERIODOS, ROTULO, type Periodo, type Radar, type Radar13F } from "../../api/tipos";
import { Chips, Estado, Painel, useAlternarTabela } from "../../componentes/base";
import { BarrasDivergentes } from "../../componentes/graficos";
import { acoes, data, dinheiro, pct } from "../../util/formato";

function FluxoSetores({ r, p, abrir }: { r: Radar; p: Periodo; abrir: (t: string) => void }) {
  const [tabela, alternar] = useAlternarTabela();
  const linhas = r.ativos
    .map((a) => ({ a, x: a.por_periodo[p] }))
    .filter(({ x }) => x && x.saldo_pct != null)
    .sort((u, v) => (v.x!.saldo_pct ?? 0) - (u.x!.saldo_pct ?? 0));
  return (
    <>
      <div style={{ display: "flex", justifyContent: "flex-end" }}>{alternar}</div>
      {tabela ? (
        <div className="tabela-rolagem">
          <table className="dados num">
            <thead><tr><th>Setor / classe</th><th>Saldo (% do financeiro)</th><th>Saldo</th><th>Preço</th></tr></thead>
            <tbody>{linhas.map(({ a, x }) => (
              <tr key={a.ticker}><td>{a.nome} ({a.ticker})</td><td>{pct(x!.saldo_pct, 1, true)}</td><td>{dinheiro(x!.saldo, true)}</td><td>{pct(x!.variacao_preco, 1, true)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      ) : (
        <BarrasDivergentes aoClicar={abrir} altura={26} rotuloAria={`Saldo estimado de compra e venda em ${ROTULO[p]}, por ativo`}
          rotuloClique="abrir a análise do ativo"
          linhas={linhas.map(({ a, x }) => ({
            chave: a.ticker, rotulo: a.ticker, valor: x!.saldo_pct ?? null, esmaecido: x!.completo === false,
            texto: `${pct(x!.saldo_pct, 1, true)} · ${a.nome}`, detalhe: `preço ${pct(x!.variacao_preco, 0, true)}`,
            dica: <><b>{a.nome} ({a.ticker})</b><div>Saldo {dinheiro(x!.saldo, true)} de {dinheiro(x!.financeiro)}</div>
              <div>{x!.leitura}</div><div className="apagado">clique para abrir o ativo</div></>,
          }))} />
      )}
      <p className="nota">{r.nota} Clique numa barra para abrir o ativo.</p>
    </>
  );
}

function Gestores13F({ r, abrir }: { r: Radar13F; abrir: (t: string) => void }) {
  if (!r.disponivel) {
    const e = r.estado;
    if (!e.identificado) return <div className="aviso-linha">Para ler os 13F, o administrador informa nome e e-mail em <b>Segurança → Configuração deste computador</b>.</div>;
    if (e.status === "rodando") return <div className="carregando">Baixando carteiras 13F da SEC: {e.feitos}/{e.total}…</div>;
    return <div className="apagado">{r.motivo ?? e.erro ?? "13F indisponível."}</div>;
  }
  const linhas = [...(r.entradas ?? []), ...(r.saidas ?? []).slice().reverse()];
  return (
    <>
      <BarrasDivergentes aoClicar={abrir} altura={26} rotuloPos="entrou dinheiro →" rotuloNeg="← saiu dinheiro"
        rotuloAria="Dinheiro que entrou e saiu dos gestores 13F, por ativo" rotuloClique="abrir a análise do ativo"
        linhas={linhas.map((l) => ({
          chave: l.ticker, rotulo: l.ticker, valor: l.fluxo, texto: `${dinheiro(l.fluxo, true)} · ${l.nome}`,
          dica: <><b>{l.nome} ({l.ticker})</b><div>Ações do grupo: {acoes(l.acoes_antes)} → {acoes(l.acoes_agora)}</div>
            <div>{l.n_gestores} gestor(es) com posição</div></>,
        }))} />
      <p className="nota">
        {r.gestores_comparaveis} gestores que entregaram 13F em {data(r.de)} e em {data(r.ate)} (de {r.gestores.length} na lista).
        Dinheiro = variação de ações (ajustada por desdobramento) × preço do trimestre atual.
      </p>
    </>
  );
}

export function AbaRadar({ abrir }: { abrir: (t: string) => void }) {
  const [p, setP] = useState<Periodo>("1a");
  const [p13, setP13] = useState<"10a" | "5a" | "1a" | "6m">("1a");
  const q = useRadar();
  const q13 = useRadar13F(p13);
  return (
    <div className="grade-paineis">
      <div className="col-7">
        <Painel titulo="Para onde o capital está indo — setores e classes"
                subtitulo="Fluxo estimado (BVC) em ETFs de setor, índices, títulos, ouro e cripto"
                acoes={<Chips nome="período" opcoes={PERIODOS} valor={p} onChange={setP} rotulo={(v) => ROTULO[v]} />}>
          <Estado q={q} carregando="Calculando fluxo de 18 mercados…">{(r) => <FluxoSetores r={r} p={p} abrir={abrir} />}</Estado>
        </Painel>
      </div>
      <div className="col-5">
        <Painel titulo="Onde os grandes gestores puseram dinheiro (13F)"
                subtitulo="Carteiras declaradas à SEC por gestores ativos conhecidos"
                acoes={<Chips nome="período 13F" opcoes={["10a", "5a", "1a", "6m"] as const} valor={p13} onChange={setP13} rotulo={(v) => ROTULO[v]} />}>
          <Estado q={q13} carregando="Lendo 13F…">{(r) => <Gestores13F r={r} abrir={abrir} />}</Estado>
        </Painel>
      </div>
    </div>
  );
}
