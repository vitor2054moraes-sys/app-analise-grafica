// Desenho da análise gráfica sobre o Lightweight Charts (v5).
// Tudo que é desenhado fica registrado em `Desenho` para ser removido de uma vez
// ao trocar de figura, de período ou ao sair da análise gráfica.
import {
  LineSeries, LineStyle, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type ISeriesMarkersPluginApi, type SeriesMarker, type SeriesType, type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { ContextoPeriodo, Figura, FiguraContexto, Padroes } from "../../api/tipos";

export interface Cores {
  superficie: string; tinta: string; tinta2: string; apagado: string; grade: string; eixo: string;
  compra: string; venda: string; serie2: string; serie3: string; serie4: string;
}

export function lerCores(): Cores {
  const s = getComputedStyle(document.documentElement);
  const v = (n: string) => s.getPropertyValue(n).trim() || "#888";
  return {
    superficie: v("--superficie"), tinta: v("--tinta"), tinta2: v("--tinta-2"), apagado: v("--apagado"),
    grade: v("--grade"), eixo: v("--eixo"), compra: v("--compra"), venda: v("--venda"),
    serie2: v("--serie-2"), serie3: v("--serie-3"), serie4: v("--serie-4"),
  };
}

export function comAlfa(hex: string, a: number): string {
  const h = hex.replace("#", "");
  if (h.length !== 6) return hex;
  const n = parseInt(h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

export class Desenho {
  private series: ISeriesApi<"Line">[] = [];
  private linhasPreco: IPriceLine[] = [];
  private marcadores: ISeriesMarkersPluginApi<Time> | null = null;

  constructor(private chart: IChartApi, private velas: ISeriesApi<SeriesType>) {}

  limpar() {
    for (const s of this.series) {
      try { this.chart.removeSeries(s); } catch { /* já removida */ }
    }
    for (const p of this.linhasPreco) {
      try { this.velas.removePriceLine(p); } catch { /* idem */ }
    }
    this.marcadores?.setMarkers([]);
    this.series = [];
    this.linhasPreco = [];
  }

  private linha(pontos: { time: number; value: number }[], cor: string, largura: 1 | 2 | 3, estilo: LineStyle) {
    const unicos = pontos
      .filter((p, i, arr) => arr.findIndex((q) => q.time === p.time) === i)
      .sort((a, b) => a.time - b.time);
    if (unicos.length < 2) return;
    const s = this.chart.addSeries(LineSeries, {
      color: cor, lineWidth: largura, lineStyle: estilo, lastValueVisible: false, priceLineVisible: false,
      crosshairMarkerVisible: false, pointMarkersVisible: false,
    });
    s.setData(unicos.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
    this.series.push(s);
  }

  private nivel(preco: number, cor: string, titulo: string, estilo = LineStyle.Dashed) {
    this.linhasPreco.push(this.velas.createPriceLine({
      price: preco, color: cor, lineWidth: 1, lineStyle: estilo, axisLabelVisible: true, title: titulo,
    }));
  }

  desenhar(p: Padroes, fig: Figura | undefined, c: Cores, ctx?: FiguraContexto, contexto?: ContextoPeriodo) {
    this.limpar();
    // 1) estrutura: zigue-zague dos topos e fundos confirmados
    const est = p.estrutura.pivos;
    this.linha(est.map((x) => ({ time: x.tempo, value: x.preco })), c.apagado, 1, LineStyle.Dotted);
    const curto: Record<string, string> = {
      "Topo mais alto": "T↑", "Topo mais baixo": "T↓", "Fundo mais alto": "F↑", "Fundo mais baixo": "F↓", Topo: "T", Fundo: "F",
    };
    const marcas: SeriesMarker<Time>[] = [];
    const daFigura = new Set([...(fig?.pivos ?? []), ...(ctx?.pivos ?? [])].map((x) => x.tempo));
    for (const x of est) {
      if (daFigura.has(x.tempo)) continue;
      marcas.push({ time: x.tempo as UTCTimestamp, position: x.tipo === "H" ? "aboveBar" : "belowBar",
        color: c.apagado, shape: "circle", size: 0.6, text: curto[x.rotulo] ?? "" });
    }
    // 2) a figura: linhas, pivôs numerados, níveis de rompimento e alvo clássico
    if (fig) {
      // tinta principal: não disputa identidade com as médias (que usam as cores categóricas)
      for (const l of fig.linhas) {
        this.linha([{ time: l.de.tempo, value: l.de.preco }, { time: l.ate.tempo, value: l.ate.preco }],
          c.tinta, 2, l.nome === "pescoço" ? LineStyle.Dashed : LineStyle.Solid);
      }
      for (const x of fig.pivos) {
        marcas.push({ time: x.tempo as UTCTimestamp, position: x.tipo === "H" ? "aboveBar" : "belowBar",
          color: c.tinta, shape: "circle", size: 1, text: String(x.ordem) });
      }
      if (fig.status.estado === "em_formacao") {
        if (fig.status.nivel_cima != null) this.nivel(fig.status.nivel_cima, c.compra, "rompe ↑");
        if (fig.status.nivel_baixo != null) this.nivel(fig.status.nivel_baixo, c.venda, "rompe ↓");
      }
      if (fig.alvo_classico) {
        const alvo = fig.vies_classico === "baixa" || fig.status.estado === "rompido_baixo" ? fig.alvo_classico.baixo
          : fig.vies_classico === "alta" || fig.status.estado === "rompido_cima" ? fig.alvo_classico.cima : null;
        if (alvo != null && alvo > 0) this.nivel(alvo, c.apagado, "alvo clássico", LineStyle.SparseDotted);
      }
    }
    // 3) o contexto do período (sessão 35): a figura grande, em tinta secundária, tracejado LONGO e pontos C1, C2…
    //    (identidade pelo traço e pelo rótulo, não só pela cor — skill dataviz); e a marca do início do período
    if (ctx) {
      for (const l of ctx.linhas) {
        this.linha([{ time: l.de.tempo, value: l.de.preco }, { time: l.ate.tempo, value: l.ate.preco }],
          c.tinta2, 2, LineStyle.LargeDashed);
      }
      for (const x of ctx.pivos) {
        marcas.push({ time: x.tempo as UTCTimestamp, position: x.tipo === "H" ? "aboveBar" : "belowBar",
          color: c.tinta2, shape: "square", size: 1, text: `C${x.ordem}` });
      }
      const ini = contexto?.inicio_tempo;
      if (ctx.comecou_antes && ini != null) {
        marcas.push({ time: ini as UTCTimestamp, position: "belowBar", color: c.tinta2, shape: "arrowUp", size: 1,
          text: "início do período" });
      }
    }
    marcas.sort((a, b) => (a.time as number) - (b.time as number));
    if (!this.marcadores) this.marcadores = createSeriesMarkers(this.velas, marcas);
    else this.marcadores.setMarkers(marcas);
  }
}
