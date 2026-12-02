// Primitivas desenhadas DENTRO do painel do Lightweight Charts (API de plugins da v5):
// o perfil de volume da faixa visível (recurso pago do TradingView) e os desenhos do usuário
// (linha de tendência e retração de Fibonacci). Linhas horizontais usam createPriceLine.
import type {
  IChartApiBase, IPrimitivePaneRenderer, IPrimitivePaneView, ISeriesApi, ISeriesPrimitive, Logical,
  SeriesAttachedParameter, SeriesType, Time,
} from "lightweight-charts";
import { preco } from "../../util/formato";
import { comAlfa } from "./desenho";
import { fibonacci, type PerfilVolume } from "./ferramentas";

type Alvo = Parameters<IPrimitivePaneRenderer["draw"]>[0];

/** Tempo ↔ posição lógica (índice da barra). Interpola entre barras e extrapola depois da última,
 *  para que um desenho feito em um período apareça no lugar certo em outro (diário × semanal). */
export class EixoTempo {
  constructor(private readonly tempos: number[]) {}

  private passo(): number {
    const t = this.tempos, n = t.length;
    if (n < 2) return 86_400;
    const k = Math.min(n - 1, 20);
    return Math.max(1, (t[n - 1] - t[n - 1 - k]) / k);
  }

  logico(tempo: number): number {
    const t = this.tempos, n = t.length;
    if (!n) return 0;
    if (tempo >= t[n - 1]) return n - 1 + (tempo - t[n - 1]) / this.passo();
    if (tempo <= t[0]) return (tempo - t[0]) / this.passo();
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) {
      const m = (lo + hi) >> 1;
      if (t[m] <= tempo) lo = m; else hi = m;
    }
    return lo + (tempo - t[lo]) / Math.max(1, t[hi] - t[lo]);
  }

  tempo(logico: number): number {
    const t = this.tempos, n = t.length;
    if (!n) return 0;
    if (logico >= n - 1) return t[n - 1] + (logico - (n - 1)) * this.passo();
    if (logico <= 0) return t[0] + logico * this.passo();
    const i = Math.floor(logico);
    return t[i] + (logico - i) * (t[i + 1] - t[i]);
  }
}

abstract class Primitiva implements ISeriesPrimitive<Time> {
  protected serie: ISeriesApi<SeriesType> | null = null;
  protected chart: IChartApiBase<Time> | null = null;
  private pedir: () => void = () => {};
  private readonly visoes: IPrimitivePaneView[];

  constructor(camada: "bottom" | "top") {
    const renderer: IPrimitivePaneRenderer = { draw: (alvo) => this.desenhar(alvo) };
    this.visoes = [{ zOrder: () => camada, renderer: () => renderer }];
  }

  attached(p: SeriesAttachedParameter<Time>) {
    this.serie = p.series;
    this.chart = p.chart;
    this.pedir = p.requestUpdate;
  }

  detached() {
    this.serie = null;
    this.chart = null;
    this.pedir = () => {};
  }

  paneViews() { return this.visoes; }

  protected redesenhar() { this.pedir(); }

  protected abstract desenhar(alvo: Alvo): void;
}

// ------------------------------------------------------------------ perfil de volume
export interface CoresPerfil { compra: string; venda: string }

/** Histograma horizontal à direita: volume por faixa de preço das barras VISÍVEIS (compra = barras de
 *  alta, venda = de baixa). A área de valor (70%) fica mais forte; POC/VAH/VAL são linhas de preço. */
export class PerfilVolumePrimitiva extends Primitiva {
  private perfil: PerfilVolume | null = null;
  private cores: CoresPerfil | null = null;

  constructor() { super("bottom"); }

  definir(perfil: PerfilVolume | null, cores: CoresPerfil | null) {
    this.perfil = perfil;
    this.cores = cores;
    this.redesenhar();
  }

  protected desenhar(alvo: Alvo) {
    const p = this.perfil, s = this.serie, c = this.cores;
    if (!p || !s || !c || !(p.total > 0)) return;
    const maximo = Math.max(...p.faixas.map((f) => f.volume));
    if (!(maximo > 0)) return;
    alvo.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const largura = mediaSize.width * 0.22;
      for (const f of p.faixas) {
        const y1 = s.priceToCoordinate(f.ate), y2 = s.priceToCoordinate(f.de);
        if (y1 == null || y2 == null) continue;
        const topo = Math.min(y1, y2), altura = Math.max(1, Math.abs(y2 - y1) - 1);
        const naArea = f.de >= p.val - 1e-9 && f.ate <= p.vah + 1e-9;
        const alfa = naArea ? 0.5 : 0.2;
        const total = (f.volume / maximo) * largura, compra = (f.compra / maximo) * largura;
        const x0 = mediaSize.width - total;
        ctx.fillStyle = comAlfa(c.compra, alfa);
        ctx.fillRect(x0, topo, compra, altura);
        ctx.fillStyle = comAlfa(c.venda, alfa);
        ctx.fillRect(x0 + compra, topo, total - compra, altura);
      }
    });
  }
}

// ------------------------------------------------------------------ regiões de liquidez (sessão 17)
export interface ZonaGrafico { tipo: "regiao" | "vazio"; de: number; ate: number; volume_pct: number }
export interface CoresRegioes { tinta: string; tinta2: string; apagado: string; superficie: string }

/** Faixas horizontais das regiões (neutras: não são compra nem venda) e dos vazios (hachura), do início da janela do
 *  perfil até a borda direita. Ficam ATRÁS das velas. Rótulo direto à esquerda de cada faixa. */
export class RegioesPrimitiva extends Primitiva {
  private zonas: ZonaGrafico[] = [];
  private inicio = 0;            // posição lógica (índice da barra) do 1º pregão da janela
  private rotulo = "";
  private cores: CoresRegioes | null = null;

  constructor() { super("bottom"); }

  definir(zonas: ZonaGrafico[], inicioLogico: number, rotulo: string, cores: CoresRegioes | null) {
    this.zonas = zonas;
    this.inicio = inicioLogico;
    this.rotulo = rotulo;
    this.cores = cores;
    this.redesenhar();
  }

  protected desenhar(alvo: Alvo) {
    const s = this.serie, ch = this.chart, c = this.cores;
    if (!s || !ch || !c || !this.zonas.length) return;
    const x0bruto = ch.timeScale().logicalToCoordinate(this.inicio as Logical);
    alvo.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const x0 = Math.max(0, Math.min(mediaSize.width, x0bruto ?? 0));
      const largura = mediaSize.width - x0;
      if (largura <= 0) return;
      ctx.font = "11px system-ui, sans-serif";
      for (const z of this.zonas) {
        const ya = s.priceToCoordinate(z.ate), yb = s.priceToCoordinate(z.de);
        if (ya == null || yb == null) continue;
        const topo = Math.min(ya, yb), altura = Math.max(1, Math.abs(yb - ya));
        if (z.tipo === "regiao") {
          ctx.fillStyle = comAlfa(c.tinta, 0.07);
          ctx.fillRect(x0, topo, largura, altura);
          ctx.strokeStyle = comAlfa(c.tinta2, 0.7);
          ctx.setLineDash([4, 3]);
          ctx.lineWidth = 1;
          for (const y of [topo, topo + altura]) {
            ctx.beginPath(); ctx.moveTo(x0, Math.round(y) + 0.5); ctx.lineTo(mediaSize.width, Math.round(y) + 0.5); ctx.stroke();
          }
          ctx.setLineDash([]);
        } else {
          ctx.save();
          ctx.beginPath(); ctx.rect(x0, topo, largura, altura); ctx.clip();
          ctx.strokeStyle = comAlfa(c.apagado, 0.45);
          ctx.lineWidth = 1;
          for (let x = x0 - altura; x < mediaSize.width; x += 7) {
            ctx.beginPath(); ctx.moveTo(x, topo + altura); ctx.lineTo(x + altura, topo); ctx.stroke();
          }
          ctx.restore();
        }
        const texto = `${z.tipo === "regiao" ? "região" : "vazio"} · ${Math.round(z.volume_pct * 100)}%`;
        const y = topo + Math.min(altura / 2, 14) + 4;
        ctx.lineWidth = 3;
        ctx.strokeStyle = c.superficie;
        ctx.strokeText(texto, x0 + 6, y);
        ctx.fillStyle = z.tipo === "regiao" ? c.tinta : c.tinta2;
        ctx.fillText(texto, x0 + 6, y);
      }
      if (x0 > 0 && this.rotulo) {   // onde começa a janela do perfil
        ctx.strokeStyle = comAlfa(c.tinta2, 0.5);
        ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(Math.round(x0) + 0.5, 0); ctx.lineTo(Math.round(x0) + 0.5, mediaSize.height); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = c.tinta2;
        ctx.fillText(this.rotulo, x0 + 4, mediaSize.height - 6);
      }
    });
  }
}

// ------------------------------------------------------------------ topos e fundos iguais (sessão 18)
// Linha NEUTRA no nível (não é compra nem venda): cheia enquanto está de pé (até a borda direita), tracejada e apagada
// quando já foi tocada (até o pregão do toque). Pontos nos pivôs; rótulo direto com ⌃/⌄ e quantos pivôs.
export interface NivelGrafico {
  tipo: "topos" | "fundos"; nivel: number; n_pivos: number;
  pivos: { logico: number; preco: number }[]; fim: number | null;   // fim = posição lógica do toque (null = de pé)
}

export class IguaisPrimitiva extends Primitiva {
  private niveis: NivelGrafico[] = [];
  private cores: CoresRegioes | null = null;

  constructor() { super("top"); }

  definir(niveis: NivelGrafico[], cores: CoresRegioes | null) {
    this.niveis = niveis;
    this.cores = cores;
    this.redesenhar();
  }

  protected desenhar(alvo: Alvo) {
    const s = this.serie, ch = this.chart, c = this.cores;
    if (!s || !ch || !c || !this.niveis.length) return;
    const ts = ch.timeScale();
    alvo.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.font = "11px system-ui, sans-serif";
      for (const n of this.niveis) {
        const y = s.priceToCoordinate(n.nivel);
        const x0 = ts.logicalToCoordinate(n.pivos[0].logico as Logical);
        if (y == null || x0 == null) continue;
        const x1 = n.fim == null ? mediaSize.width : ts.logicalToCoordinate(n.fim as Logical) ?? mediaSize.width;
        const xa = Math.max(0, Math.min(mediaSize.width, x0)), xb = Math.max(xa, Math.min(mediaSize.width, x1));
        const yy = Math.round(y) + 0.5;
        const dePe = n.fim == null;
        ctx.strokeStyle = dePe ? c.tinta : comAlfa(c.tinta2, 0.55);
        ctx.lineWidth = dePe ? 1.5 : 1;
        ctx.setLineDash(dePe ? [] : [3, 3]);
        ctx.beginPath(); ctx.moveTo(xa, yy); ctx.lineTo(xb, yy); ctx.stroke();
        ctx.setLineDash([]);
        for (const p of n.pivos) {          // os pivôs: de pé = ponto cheio com aro da superfície; tocado = aro vazio
          const px = ts.logicalToCoordinate(p.logico as Logical), py = s.priceToCoordinate(p.preco);
          if (px == null || py == null) continue;
          ctx.beginPath(); ctx.arc(px, py, dePe ? 4 : 3, 0, Math.PI * 2);
          if (dePe) {
            ctx.fillStyle = c.tinta; ctx.fill();
            ctx.lineWidth = 2; ctx.strokeStyle = c.superficie; ctx.stroke();
          } else {
            ctx.lineWidth = 1; ctx.strokeStyle = c.tinta2; ctx.stroke();
          }
        }
        // rótulo só nos de pé (os tocados, vários e próximos, embolariam o gráfico; a legenda explica o tracejado)
        if (!dePe || xb - xa < 20) continue;
        const texto = `${n.tipo === "topos" ? "⌃ topos" : "⌄ fundos"} iguais ×${n.n_pivos}`;
        const largura = ctx.measureText(texto).width;
        const tx = Math.max(4, Math.min(Math.max(xa + 4, xb - largura - 70), mediaSize.width - largura - 6));
        const ty = n.tipo === "topos" ? yy - 5 : yy + 13;
        ctx.lineWidth = 3; ctx.strokeStyle = c.superficie; ctx.strokeText(texto, tx, ty);
        ctx.fillStyle = dePe ? c.tinta : c.tinta2; ctx.fillText(texto, tx, ty);
      }
    });
  }
}

// ------------------------------------------------------------------ desenhos do usuário
export type TipoDesenho = "horizontal" | "tendencia" | "fibo";
export interface PontoDesenho { tempo: number; preco: number }
export interface DesenhoUsuario { id: string; tipo: TipoDesenho; a: PontoDesenho; b?: PontoDesenho; cor?: string }
export interface CoresDesenho { tinta: string; tinta2: string; superficie: string }

export class CamadaDesenhos extends Primitiva {
  private lista: DesenhoUsuario[] = [];
  private previa: DesenhoUsuario | null = null;
  private eixo = new EixoTempo([]);
  private cores: CoresDesenho | null = null;

  constructor() { super("top"); }

  definir(lista: DesenhoUsuario[], eixo: EixoTempo, cores: CoresDesenho) {
    this.lista = lista;
    this.eixo = eixo;
    this.cores = cores;
    this.redesenhar();
  }

  definirPrevia(previa: DesenhoUsuario | null) {
    if (previa === null && this.previa === null) return;  // o mouse se move o tempo todo: só redesenha se mudou
    this.previa = previa;
    this.redesenhar();
  }

  private x(tempo: number): number | null {
    return this.chart?.timeScale().logicalToCoordinate(this.eixo.logico(tempo) as Logical) ?? null;
  }

  protected desenhar(alvo: Alvo) {
    const s = this.serie, c = this.cores;
    if (!s || !c) return;
    const todos = this.previa ? [...this.lista, this.previa] : this.lista;
    alvo.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.font = `11px ${getComputedStyle(document.body).fontFamily}`;
      for (const d of todos) {
        if (!d.b || d.tipo === "horizontal") continue;
        const xa = this.x(d.a.tempo), xb = this.x(d.b.tempo);
        const ya = s.priceToCoordinate(d.a.preco), yb = s.priceToCoordinate(d.b.preco);
        if (xa == null || xb == null || ya == null || yb == null) continue;
        ctx.setLineDash(d === this.previa ? [5, 4] : []);
        if (d.tipo === "tendencia") {
          ctx.strokeStyle = d.cor ?? c.tinta;
          ctx.lineWidth = 2;
          ctx.beginPath(); ctx.moveTo(xa, ya); ctx.lineTo(xb, yb); ctx.stroke();
          ctx.fillStyle = d.cor ?? c.tinta;
          for (const [x, y] of [[xa, ya], [xb, yb]]) { ctx.beginPath(); ctx.arc(x, y, 3, 0, Math.PI * 2); ctx.fill(); }
          continue;
        }
        // Fibonacci: níveis do 2º ponto (0%) ao 1º (100%), estendidos até a borda direita
        const esq = Math.min(xa, xb);
        ctx.strokeStyle = comAlfa(c.tinta2, 0.6);
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(xa, ya); ctx.lineTo(xb, yb); ctx.stroke();
        for (const n of fibonacci(d.a.preco, d.b.preco)) {
          const y = s.priceToCoordinate(n.preco);
          if (y == null) continue;
          ctx.strokeStyle = n.nivel === 0.618 || n.nivel === 0.5 ? c.tinta : comAlfa(c.tinta2, 0.7);
          ctx.beginPath(); ctx.moveTo(esq, y); ctx.lineTo(mediaSize.width, y); ctx.stroke();
          const rotulo = `${(n.nivel * 100).toFixed(1).replace(".", ",")}%  ${preco(n.preco)}`;
          ctx.fillStyle = comAlfa(c.superficie, 0.85);
          ctx.fillRect(esq + 2, y - 13, ctx.measureText(rotulo).width + 6, 12);
          ctx.fillStyle = c.tinta2;
          ctx.fillText(rotulo, esq + 5, y - 3);
        }
      }
      ctx.setLineDash([]);
    });
  }
}
