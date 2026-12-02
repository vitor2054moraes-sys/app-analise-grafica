// Aba Liquidez: quanto dinheiro passa pelo ativo, quanto custa negociar, se está secando ou enchendo
// e ONDE o dinheiro se concentra (mapa de liquidez). Todos os períodos já vêm selecionados.
import { useEffect, useState } from "react";
import { useLiquidez, useLivro, useMapaLiquidez } from "../../api/cliente";
import { PERIODOS_GRAFICO, type Liquidez, type LivroOfertas, type MedidasLiquidez, type Periodo } from "../../api/tipos";
import { Chips, Painel, useAlternarTabela } from "../../componentes/base";
import { GraficoLinha } from "../../componentes/graficos";
import { data as dataBr, dinheiro, moedaDe, num, pct, preco, sinalClasse } from "../../util/formato";
import { lerCores, type Cores } from "../grafico/desenho";
import { MapaLivro, MapaVolume, Profundidade } from "./Mapas";
import { PainelIguais } from "./PainelIguais";
import { PainelRegioes } from "./PainelRegioes";
import { PainelSqueeze } from "./PainelSqueeze";

const ORDEM: Periodo[] = ["10a", "5a", "1a", "6m", "1m", "1s", "1d"];
const JANELAS_HIST = ["1a", "5a", "10a"] as const;
const ZOOMS = ["1", "2", "5"] as const;

function useCores(tema: string): Cores | null {
  const [cores, setCores] = useState<Cores | null>(null);
  useEffect(() => {
    const id = requestAnimationFrame(() => setCores(lerCores()));
    return () => cancelAnimationFrame(id);
  }, [tema]);
  return cores;
}

export function AbaLiquidez({ ticker, tema }: { ticker: string; tema: string }) {
  const q = useLiquidez(ticker);
  const cores = useCores(tema);
  return (
    <>
      <PainelPeriodos ticker={ticker} q={q} />
      <PainelSqueeze ticker={ticker} />
      {q.data && <PainelHistorico d={q.data} imp={unidadeImpacto(q.data)} />}
      <PainelRegioes ticker={ticker} />
      <PainelIguais ticker={ticker} />
      {cores && <PainelMapa ticker={ticker} cores={cores} />}
      {cores && <PainelLivro ticker={ticker} cores={cores} />}
    </>
  );
}

// ------------------------------------------------------------------ medidas por período
function unidadeImpacto(d: Liquidez): { fator: number; rotulo: string } {
  const vals = d.periodos.map((p) => p.impacto_amihud).filter((x): x is number => x != null).sort((a, b) => a - b);
  const mediana = vals[Math.floor(vals.length / 2)] ?? 1;
  const mo = moedaDe(d.ticker);
  return mediana < 0.01 ? { fator: 1000, rotulo: `${mo} 1 bilhão` } : { fator: 1, rotulo: `${mo} 1 milhão` };
}

function Spread({ p }: { p: MedidasLiquidez }) {
  if (p.spread == null) return <span className="apagado" title={p.spread_motivo ?? ""}>—</span>;
  const fonte = p.spread_fonte === "barras de 5 min" ? " (5 min)" : "";
  if (!p.spread_mensuravel) {
    return <span className="apagado" title={p.spread_motivo ?? ""}>abaixo de {pct(p.spread_max, 2)}{fonte}</span>;
  }
  return <span title={`até ${pct(p.spread_max, 2)} (IC 95%)`}>{pct(p.spread, 2)}{fonte}</span>;
}

function PainelPeriodos({ ticker, q }: { ticker: string; q: ReturnType<typeof useLiquidez> }) {
  const [sel, setSel] = useState<Periodo[]>(ORDEM);  // todos os períodos já selecionados
  const d = q.data;
  const alternar = (p: Periodo) => setSel((s) => (s.includes(p) ? (s.length > 1 ? s.filter((x) => x !== p) : s) : ORDEM.filter((x) => x === p || s.includes(x))));
  const imp = d ? unidadeImpacto(d) : { fator: 1, rotulo: `${moedaDe(ticker)} 1 milhão` };
  return (
    <Painel titulo={`${ticker} — liquidez por período`}
            subtitulo={d ? `pregões fechados até ${dataBr(d.ultimo_fechamento)} · ${d.volume_em_dolar ? "volume do Yahoo já em dólares (várias corretoras)" : "volume financeiro = volume × preço típico"}` : "carregando…"}
            acoes={
              <div role="group" aria-label="períodos mostrados" style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                {ORDEM.map((p) => (
                  <button key={p} type="button" className="chip" aria-pressed={sel.includes(p)} onClick={() => alternar(p)}>{p}</button>
                ))}
              </div>
            }>
      {q.isLoading && <div className="carregando">Medindo a liquidez…</div>}
      {q.error && <div className="erro" role="alert">Não foi possível medir a liquidez: {(q.error as Error).message}</div>}
      {d && (
        <>
          <div className="tabela-rolagem">
            <table className="dados">
              <thead>
                <tr>
                  <th>Período</th><th>Pregões</th>
                  <th title="Mediana do volume financeiro diário (metade dos dias negociou mais que isso)">Dinheiro por dia</th>
                  <th title="Mediana deste período contra a do período anterior de mesmo tamanho">vs. período anterior</th>
                  <th title="Posição desta liquidez entre todas as janelas de mesmo tamanho da história do ativo (100 = a maior)">Na história</th>
                  <th title={`Impacto de Amihud: quanto o preço anda, em média, a cada ${imp.rotulo} negociado. Menor = mais líquido`}>Impacto por {imp.rotulo}</th>
                  <th title="Spread entre compra e venda estimado só com máxima, mínima e fechamento (Abdi-Ranaldo). Em ativos muito líquidos fica abaixo do ruído da medida">Spread estimado</th>
                  <th title="Quanto dá para negociar por dia sem passar de 10% do volume (regra de mesa)">Capacidade (10%)</th>
                  {!d.volume_em_dolar && <th title="Volume médio ÷ ações em circulação">Giro por dia</th>}
                </tr>
              </thead>
              <tbody>
                {d.periodos.filter((p) => sel.includes(p.periodo)).map((p) => (
                  <tr key={p.periodo}>
                    <td>{p.rotulo}{!p.historico_completo && <span className="apagado" title="o histórico disponível é menor que o período"> *</span>}</td>
                    <td className="num">{p.n_pregoes}</td>
                    <td className="num">{dinheiro(p.financeiro_mediano, false, moedaDe(ticker))}</td>
                    <td className="num">{p.variacao_vs_anterior == null ? "—" : Math.abs(p.variacao_vs_anterior) < 0.005 ? "≈ 0%" : (
                      <span className={sinalClasse(p.variacao_vs_anterior)}>{p.variacao_vs_anterior > 0 ? "▲" : "▼"} {pct(Math.abs(p.variacao_vs_anterior), 0)}</span>)}</td>
                    <td className="num">{p.percentil_historico == null ? "—" : `${num(p.percentil_historico, 0)}º percentil`}</td>
                    <td className="num">{p.impacto_amihud == null ? "—" : `${num(p.impacto_amihud * imp.fator, 3)}%`}</td>
                    <td className="num"><Spread p={p} /></td>
                    <td className="num">{dinheiro(p.capacidade_10pct, false, moedaDe(ticker))}</td>
                    {!d.volume_em_dolar && <td className="num">{p.giro_diario_pct == null ? "—" : `${num(p.giro_diario_pct, 2)}%`}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {d.spread_recente && (
            <p className="pequeno" style={{ margin: "10px 0 0" }}>
              <b>Spread recente</b> (barras de 5 min, {dataBr(d.spread_recente.inicio)} a {dataBr(d.spread_recente.fim)}, {d.spread_recente.pares} pares):{" "}
              {d.spread_recente.mensuravel ? <>cerca de <b>{pct(d.spread_recente.spread, 3)}</b> (até {pct(d.spread_recente.spread_max, 3)})</>
                : <>abaixo de <b>{pct(d.spread_recente.spread_max, 3)}</b> — ativo muito líquido: o spread real é menor do que estes dados conseguem medir.</>}
            </p>
          )}
          <div className="nota">{d.nota} * período maior que o histórico disponível.</div>
        </>
      )}
    </Painel>
  );
}

// ------------------------------------------------------------------ histórico móvel
function PainelHistorico({ d, imp }: { d: Liquidez; imp: { fator: number; rotulo: string } }) {
  const [janela, setJanela] = useState<(typeof JANELAS_HIST)[number]>("1a");
  const [tabela, botaoTabela] = useAlternarTabela();
  const anos = { "1a": 1, "5a": 5, "10a": 10 }[janela];
  const ultimo = d.historico[d.historico.length - 1]?.time ?? 0;
  const pts = d.historico.filter((h) => h.time >= ultimo - anos * 365.25 * 86400);
  const iso = (t: number) => new Date(t * 1000).toISOString().slice(0, 10);
  const linha = (k: "financeiro" | "impacto" | "spread", fator = 1) =>
    pts.map((h) => ({ data: iso(h.time), valor: h[k] == null ? null : (h[k] as number) * fator }));
  const maxSpread = Math.max(0.0001, ...pts.map((h) => h.spread ?? 0));
  return (
    <Painel titulo="Histórico da liquidez" subtitulo="média móvel de 21 pregões — está secando ou enchendo?"
            acoes={<>{botaoTabela}<Chips nome="janela do histórico" opcoes={JANELAS_HIST} valor={janela} onChange={setJanela} rotulo={(j) => j} /></>}>
      {tabela ? (
        <div className="tabela-rolagem" style={{ maxHeight: 360 }}>
          <table className="dados">
            <thead><tr><th>Data</th><th>Dinheiro por dia (mediana)</th><th>Impacto por {imp.rotulo}</th><th>Spread estimado</th></tr></thead>
            <tbody>{[...pts].reverse().map((h) => (
              <tr key={h.time}><td className="num">{dataBr(iso(h.time))}</td><td className="num">{dinheiro(h.financeiro, false, moedaDe(d.ticker))}</td>
                <td className="num">{h.impacto == null ? "—" : `${num(h.impacto * imp.fator, 3)}%`}</td><td className="num">{pct(h.spread, 2)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      ) : (
        <div className="grade-paineis">
          <div className="col-4">
            <h3 className="subtitulo-grafico">Dinheiro negociado por dia</h3>
            <GraficoLinha pontos={linha("financeiro")} area formatar={(v) => dinheiro(v, false, moedaDe(d.ticker))} rotulo="Volume financeiro diário, mediana móvel de 21 pregões" altura={170} />
          </div>
          <div className="col-4">
            <h3 className="subtitulo-grafico">Impacto por {imp.rotulo} (menor = mais líquido)</h3>
            <GraficoLinha pontos={linha("impacto", imp.fator)} formatar={(v) => `${num(v, 3)}%`} rotulo="Impacto de Amihud, média móvel de 21 pregões" altura={170} />
          </div>
          <div className="col-4">
            <h3 className="subtitulo-grafico">Spread estimado (diário, ruidoso)</h3>
            <GraficoLinha pontos={linha("spread")} dominio={[0, maxSpread]} formatar={(v) => pct(v, 2)} rotulo="Spread estimado de Abdi-Ranaldo, 21 pregões" altura={170} />
          </div>
        </div>
      )}
    </Painel>
  );
}

// ------------------------------------------------------------------ mapa de liquidez (volume × preço × tempo)
function PainelMapa({ ticker, cores }: { ticker: string; cores: Cores }) {
  const [periodo, setPeriodo] = useState<Periodo>("6m");
  const [tabela, botaoTabela] = useAlternarTabela();
  const q = useMapaLiquidez(ticker, periodo);
  const m = q.data;
  return (
    <Painel titulo="Mapa de liquidez — onde o dinheiro negociou"
            subtitulo={m ? `barras de ${m.intervalo} · cada célula = dinheiro negociado naquela faixa de preço e naquele trecho de tempo (mais forte = mais) · à direita, o perfil do período com POC e área de valor (70%)` : "carregando…"}
            acoes={<>{m && botaoTabela}<Chips nome="período do mapa" opcoes={PERIODOS_GRAFICO} valor={periodo} onChange={setPeriodo} rotulo={(p) => p} /></>}>
      {q.isLoading && !m && <div className="carregando">Montando o mapa…</div>}
      {q.error && <div className="erro" role="alert">Não foi possível montar o mapa: {(q.error as Error).message}</div>}
      {m && (tabela ? (
        <div className="tabela-rolagem" style={{ maxHeight: 380 }}>
          <table className="dados">
            <thead><tr><th>Faixa de preço</th><th>Dinheiro negociado</th><th>% do período</th><th>Marca</th></tr></thead>
            <tbody>{m.perfil.map((v, f) => ({ v, f })).reverse().map(({ v, f }) => (
              <tr key={f} className={f === m.poc ? "linha-sel" : undefined}>
                <td className="num">{preco(m.bordas[f])} – {preco(m.bordas[f + 1])}</td><td className="num">{dinheiro(v, false, moedaDe(ticker))}</td>
                <td className="num">{pct(v / m.total, 1)}</td>
                <td>{f === m.poc ? "POC (mais negociado)" : m.bordas[f] >= m.val - 1e-9 && m.bordas[f + 1] <= m.vah + 1e-9 ? "área de valor" : ""}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ) : <MapaVolume m={m} cores={cores} />)}
      {m && (
        <div className="nota">
          POC = preço com mais dinheiro negociado; área de valor = faixa onde passou 70% do dinheiro (método CBOT). Preço longe da área de
          valor costuma estar em região de pouca negociação. Total do período: {dinheiro(m.total, false, moedaDe(ticker))}.
        </div>
      )}
    </Painel>
  );
}

// ------------------------------------------------------------------ livro de ofertas (cripto)
function PainelLivro({ ticker, cores }: { ticker: string; cores: Cores }) {
  const q = useLivro(ticker);
  const [zoom, setZoom] = useState<(typeof ZOOMS)[number]>("2");
  const l: LivroOfertas | undefined = q.data;
  if (l && !l.disponivel) {
    return (
      <Painel titulo="Livro de ofertas" subtitulo="ordens de compra e venda paradas em cada preço">
        <div className="nota" role="status" style={{ marginTop: 0 }}>{l.motivo}</div>
      </Painel>
    );
  }
  return (
    <Painel titulo="Livro de ofertas agora — o mapa das ordens paradas"
            subtitulo={l?.disponivel ? `${l.fonte} · ${l.par} · ${l.niveis?.compra.toLocaleString("pt-BR")} níveis de compra e ${l.niveis?.venda.toLocaleString("pt-BR")} de venda · atualiza a cada 30 s` : "carregando…"}
            acoes={<Chips nome="faixa de preço" opcoes={ZOOMS} valor={zoom} onChange={setZoom} rotulo={(z) => `±${z}%`} />}>
      {q.isLoading && !l && <div className="carregando">Lendo o livro de ofertas…</div>}
      {q.error && <div className="erro" role="alert">Livro de ofertas indisponível agora: {(q.error as Error).message}</div>}
      {l?.disponivel && (
        <>
          <div className="grade-paineis">
            <div className="col-6">
              <h3 className="subtitulo-grafico">Profundidade: dinheiro acumulado do preço para fora</h3>
              <Profundidade l={l} zoom={Number(zoom)} />
            </div>
            <div className="col-6">
              <h3 className="subtitulo-grafico">Quanto há perto do preço</h3>
              <table className="dados">
                <thead><tr><th>Distância</th><th>Para comprar</th><th>Para vender</th><th>Desequilíbrio</th></tr></thead>
                <tbody>{l.profundidade?.map((p) => (
                  <tr key={p.faixa_pct}>
                    <td>±{num(p.faixa_pct, p.faixa_pct < 1 ? 1 : 0)}%</td><td className="num">{dinheiro(p.compra_usd)}</td><td className="num">{dinheiro(p.venda_usd)}</td>
                    <td className="num">{p.desequilibrio == null ? "—" : (
                      <span className={sinalClasse(p.desequilibrio)}>{p.desequilibrio > 0 ? "▲ mais compra" : p.desequilibrio < 0 ? "▼ mais venda" : "equilibrado"} {num(Math.abs(p.desequilibrio), 2)}</span>
                    )}</td>
                  </tr>
                ))}</tbody>
              </table>
              <h3 className="subtitulo-grafico" style={{ marginTop: 12 }}>Maiores paredes (até ±5%)</h3>
              <ul className="lista-paredes">
                {l.paredes?.map((w, i) => (
                  <li key={i}><span className={w.lado === "compra" ? "var-pos" : "var-neg"}>{w.lado === "compra" ? "▲ compra" : "▼ venda"}</span>{" "}
                    <b className="num">{dinheiro(w.usd)}</b> em {preco(w.preco)} <span className="apagado num">({num(w.distancia_pct, 2)}%)</span></li>
                ))}
              </ul>
            </div>
          </div>
          <h3 className="subtitulo-grafico">Mapa do livro no tempo (ordens paradas; azul = compra, vermelho = venda; linha = preço)</h3>
          <MapaLivro l={l} zoom={Number(zoom)} cores={cores} />
          <div className="nota">
            Preço {preco(l.meio)} · spread {num(l.spread_bps, 2)} pontos-base · foto de {l.hora ? new Date(l.hora).toLocaleTimeString("pt-BR") : "—"}.
            O mapa guarda uma foto a cada 30 s enquanto o app está aberto (até 2 horas) — começa com uma coluna.
            Ordens paradas podem ser canceladas a qualquer momento: parede não é garantia de suporte.
            {(l.falhas?.length ?? 0) > 0 && ` Fontes que falharam antes desta: ${l.falhas?.join(", ")}.`}
          </div>
        </>
      )}
    </Painel>
  );
}
