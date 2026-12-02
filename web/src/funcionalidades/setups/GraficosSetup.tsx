// Gráficos do backtest com TradingView Lightweight Charts (o mesmo da aba Gráfico):
// curva de capital (setup × buy & hold, um eixo só, escala log opcional) e o preço com as
// operações marcadas. Cores por papel: compra = azul, venda = vermelho; buy & hold = referência cinza.
import { useEffect, useRef, useState } from "react";
import {
  CandlestickSeries, ColorType, CrosshairMode, LineSeries, LineStyle, PriceScaleMode, createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type ISeriesMarkersPluginApi, type SeriesMarker, type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { DetalheSetup, Lado } from "../../api/tipos";
import { dinheiro, pct, preco, moedaDe } from "../../util/formato";
import { comAlfa, lerCores, type Cores } from "../grafico/desenho";

const CAPITAL = 10_000;

function base(c: Cores) {
  return {
    layout: { background: { type: ColorType.Solid, color: c.superficie }, textColor: c.tinta2, attributionLogo: true,
      fontFamily: getComputedStyle(document.body).fontFamily },
    grid: { vertLines: { color: c.grade }, horzLines: { color: c.grade } },
    rightPriceScale: { borderColor: c.eixo },
    timeScale: { borderColor: c.eixo },
    crosshair: { mode: CrosshairMode.Normal },
  };
}

function useCores(tema: string): Cores | null {
  const [cores, setCores] = useState<Cores | null>(null);
  useEffect(() => {
    const id = requestAnimationFrame(() => setCores(lerCores()));
    return () => cancelAnimationFrame(id);
  }, [tema]);
  return cores;
}

const dataDe = (t: number) => new Date(t * 1000).toISOString().slice(0, 10).split("-").reverse().join("/");

// ------------------------------------------------------------------ curva de capital
export function CurvaCapital({ d, tema }: { d: DetalheSetup; tema: string }) {
  const caixa = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const serie = useRef<ISeriesApi<"Line"> | null>(null);
  const bh = useRef<ISeriesApi<"Line"> | null>(null);
  const [log, setLog] = useState(true);
  const [foco, setFoco] = useState<number | null>(null);
  const cores = useCores(tema);

  useEffect(() => {
    if (!caixa.current) return;
    const ch = createChart(caixa.current, { autoSize: true, localization: { locale: "pt-BR", priceFormatter: (v: number) => dinheiro(v, false, moedaDe(d.ticker)) } });
    bh.current = ch.addSeries(LineSeries, { lineWidth: 2, lineStyle: LineStyle.Dashed, priceLineVisible: false, title: "buy & hold" });
    serie.current = ch.addSeries(LineSeries, { lineWidth: 2, priceLineVisible: false, title: "setup" });
    ch.subscribeCrosshairMove((p) => setFoco(p.time === undefined ? null : (p.time as number)));
    chart.current = ch;
    return () => { ch.remove(); chart.current = null; };
  }, []);

  useEffect(() => {
    const ch = chart.current;
    if (!ch || !cores || !serie.current || !bh.current) return;
    ch.applyOptions({ ...base(cores), rightPriceScale: { borderColor: cores.eixo, mode: log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal } });
    serie.current.applyOptions({ color: d.linha.lado === "venda" ? cores.venda : cores.compra });
    bh.current.applyOptions({ color: cores.apagado });
    serie.current.setData(d.curva.map((p) => ({ time: p.time as UTCTimestamp, value: p.setup * CAPITAL })));
    bh.current.setData(d.curva.map((p) => ({ time: p.time as UTCTimestamp, value: p.buy_and_hold * CAPITAL })));
    ch.timeScale().fitContent();
  }, [d, cores, log]);

  const ponto = (foco !== null && d.curva.find((p) => p.time === foco)) || d.curva[d.curva.length - 1];
  return (
    <div>
      <div className="legenda" style={{ alignItems: "center" }}>
        <span><i className="linha" style={{ background: d.linha.lado === "venda" ? "var(--venda)" : "var(--compra)" }} />
          Setup: <b className="num">{dinheiro(ponto ? ponto.setup * CAPITAL : null, false, moedaDe(d.ticker))}</b></span>
        <span><i className="linha" style={{ background: "var(--apagado)" }} />
          Buy & hold: <b className="num">{dinheiro(ponto ? ponto.buy_and_hold * CAPITAL : null, false, moedaDe(d.ticker))}</b></span>
        <span className="apagado num">{ponto ? dataDe(ponto.time) : ""} · {moedaDe(d.ticker)} 10 mil no início</span>
        <button type="button" className="botao fantasma pequeno" style={{ marginLeft: "auto" }} aria-pressed={log}
                onClick={() => setLog((x) => !x)}>{log ? "Escala log" : "Escala linear"}</button>
      </div>
      <div ref={caixa} style={{ height: 300 }} role="img" aria-label="Curva de capital do setup contra o buy & hold" />
    </div>
  );
}

// ------------------------------------------------------------------ preço com as operações
export function GraficoOperacoes({ d, tema }: { d: DetalheSetup; tema: string }) {
  const caixa = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const velas = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const marcas = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const linhas = useRef<IPriceLine[]>([]);
  const cores = useCores(tema);

  useEffect(() => {
    if (!caixa.current) return;
    const ch = createChart(caixa.current, { autoSize: true, localization: { locale: "pt-BR", priceFormatter: (v: number) => preco(v) } });
    velas.current = ch.addSeries(CandlestickSeries, { borderVisible: false });
    chart.current = ch;
    return () => { ch.remove(); chart.current = null; marcas.current = null; linhas.current = []; };
  }, []);

  useEffect(() => {
    const ch = chart.current, v = velas.current;
    if (!ch || !v || !cores) return;
    ch.applyOptions(base(cores));
    v.applyOptions({ upColor: comAlfa(cores.compra, 0.55), downColor: comAlfa(cores.venda, 0.55),
      wickUpColor: comAlfa(cores.compra, 0.55), wickDownColor: comAlfa(cores.venda, 0.55) });
    v.setData(d.velas.map((x) => ({ ...x, time: x.time as UTCTimestamp })));
    const lado: Lado = d.linha.lado;
    const corLado = lado === "compra" ? cores.compra : cores.venda;
    const m: SeriesMarker<Time>[] = [];
    for (const o of d.operacoes) {
      m.push({ time: o.t_entrada as UTCTimestamp, position: lado === "compra" ? "belowBar" : "aboveBar",
        shape: lado === "compra" ? "arrowUp" : "arrowDown", color: corLado });
      m.push({ time: o.t_saida as UTCTimestamp, position: lado === "compra" ? "aboveBar" : "belowBar", shape: "circle",
        color: o.liquido >= 0 ? cores.compra : cores.venda });
    }
    if (d.aberta) {
      m.push({ time: d.aberta.t_entrada as UTCTimestamp, position: lado === "compra" ? "belowBar" : "aboveBar",
        shape: lado === "compra" ? "arrowUp" : "arrowDown", color: corLado, text: "aberta" });
    }
    m.sort((a, b) => (a.time as number) - (b.time as number));
    if (marcas.current) marcas.current.setMarkers(m); else marcas.current = createSeriesMarkers(v, m);
    for (const l of linhas.current) v.removePriceLine(l);
    linhas.current = [];
    if (d.aberta) {
      const a = d.aberta;
      const add = (price: number | null, title: string, color: string, style: LineStyle) => {
        if (price !== null) linhas.current.push(v.createPriceLine({ price, title, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true }));
      };
      add(a.preco_entrada, "entrada", cores.tinta2, LineStyle.Solid);
      add(a.stop, "stop", cores.venda, LineStyle.Dashed);
      add(a.alvo, "alvo", cores.compra, LineStyle.Dashed);
    }
    // mostra o último ano (com zoom livre para o resto)
    const n = d.velas.length;
    if (n > 0) ch.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - (d.escala === "semanal" ? 104 : 260)), to: n + 3 });
  }, [d, cores]);

  return (
    <div>
      <div className="legenda">
        <span><i style={{ background: d.linha.lado === "compra" ? "var(--compra)" : "var(--venda)" }} />
          {d.linha.lado === "compra" ? "▲ entrada (compra)" : "▼ entrada (venda)"}</span>
        <span><i style={{ background: "var(--compra)", borderRadius: "50%" }} />saída com ganho</span>
        <span><i style={{ background: "var(--venda)", borderRadius: "50%" }} />saída com perda</span>
        {d.aberta && <span className="num">em operação desde {d.aberta.desde.split("-").reverse().join("/")}: {pct(d.aberta.retorno, 1, true)}</span>}
      </div>
      <div ref={caixa} style={{ height: 360 }} role="img" aria-label="Preço com as entradas e saídas do setup" />
    </div>
  );
}
