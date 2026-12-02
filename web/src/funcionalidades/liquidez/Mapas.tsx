// Mapas de liquidez em canvas (muitas células: SVG ficaria pesado) e o gráfico de profundidade do livro.
// Cor por PAPEL: volume negociado = uma cor só (sequencial, mais forte = mais dinheiro); no livro,
// ofertas de compra (abaixo do preço) em azul e de venda (acima) em vermelho, intensidade = dinheiro.
import { useEffect, useRef, useState, type MouseEvent } from "react";
import type { LivroOfertas, MapaLiquidez } from "../../api/tipos";
import { useLargura } from "../../componentes/graficos";
import { dinheiro, num, preco } from "../../util/formato";
import { comAlfa, type Cores } from "../grafico/desenho";

const quando = (t: number, intraday: boolean) => {
  const iso = new Date(t * 1000).toISOString();
  const dia = `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  return intraday ? `${dia} ${iso.slice(11, 16)}` : `${dia}/${iso.slice(2, 4)}`;
};

export function prepararTela(cv: HTMLCanvasElement, largura: number, altura: number): CanvasRenderingContext2D {
  const dpr = window.devicePixelRatio || 1;
  cv.width = Math.round(largura * dpr);
  cv.height = Math.round(altura * dpr);
  cv.style.width = `${largura}px`;
  cv.style.height = `${altura}px`;
  const ctx = cv.getContext("2d")!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, largura, altura);
  ctx.font = `11px ${getComputedStyle(document.body).fontFamily}`;
  return ctx;
}

// ------------------------------------------------------------------ volume negociado por preço × tempo
export function MapaVolume({ m, cores }: { m: MapaLiquidez; cores: Cores }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const tela = useRef<HTMLCanvasElement>(null);
  const [foco, setFoco] = useState<{ x: number; y: number; texto: string } | null>(null);
  const H = 380, M = { e: 4, t: 8, b: 22 }, PERFIL = 110, EIXO = 92;
  const plotW = Math.max(120, largura - M.e - PERFIL - EIXO - 12), plotH = H - M.t - M.b;
  const nF = m.perfil.length, nC = m.colunas.length, lo = m.bordas[0], hi = m.bordas[nF];
  const Y = (p: number) => M.t + (1 - (p - lo) / (hi - lo)) * plotH;
  const X = (i: number) => M.e + (i / nC) * plotW;
  const xPerfil = M.e + plotW + 8;

  useEffect(() => {
    const cv = tela.current;
    if (!cv || !nC) return;
    const ctx = prepararTela(cv, largura, H);
    const max = m.max_celula || 1;
    for (let i = 0; i < nC; i++) {
      const x0 = X(i), w = Math.max(1, X(i + 1) - x0 - 1);
      m.colunas[i].volumes.forEach((v, f) => {
        if (!(v > 0)) return;
        ctx.fillStyle = comAlfa(cores.compra, 0.05 + 0.95 * Math.sqrt(v / max));
        const y0 = Y(m.bordas[f + 1]), y1 = Y(m.bordas[f]);
        ctx.fillRect(x0, y0, w, Math.max(1, y1 - y0 - 1));
      });
    }
    const maxP = Math.max(...m.perfil) || 1;
    m.perfil.forEach((v, f) => {
      const naArea = m.bordas[f] >= m.val - 1e-9 && m.bordas[f + 1] <= m.vah + 1e-9;
      ctx.fillStyle = f === m.poc ? cores.tinta : comAlfa(cores.compra, naArea ? 0.6 : 0.25);
      const y0 = Y(m.bordas[f + 1]), y1 = Y(m.bordas[f]);
      ctx.fillRect(xPerfil, y0, Math.max(1, (v / maxP) * PERFIL), Math.max(1, y1 - y0 - 1));
    });
    const linha = (p: number, cor: string, traco: number[], rotulo: string) => {
      const y = Y(p);
      ctx.strokeStyle = cor; ctx.setLineDash(traco); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(M.e, y); ctx.lineTo(xPerfil + PERFIL, y); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = cor;
      ctx.fillText(rotulo, xPerfil + PERFIL + 6, y + 4);
    };
    const poc = (m.bordas[m.poc] + m.bordas[m.poc + 1]) / 2;
    linha(m.vah, cores.apagado, [2, 3], `VAH ${preco(m.vah)}`);
    linha(m.val, cores.apagado, [2, 3], `VAL ${preco(m.val)}`);
    linha(poc, cores.tinta, [], `POC ${preco(poc)}`);
    if (m.ultimo >= lo && m.ultimo <= hi) linha(m.ultimo, cores.venda, [5, 4], `agora ${preco(m.ultimo)}`);
    ctx.fillStyle = cores.tinta2;
    for (const i of [0, Math.floor(nC / 2), nC - 1]) {
      const t = quando(m.colunas[i].inicio, m.intraday);
      const x = Math.min(Math.max(X(i), M.e), M.e + plotW - ctx.measureText(t).width);
      ctx.fillText(t, x, H - 6);
    }
  }, [m, cores, largura]);  // eslint-disable-line react-hooks/exhaustive-deps

  const mover = (e: MouseEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left, y = e.clientY - r.top;
    const i = Math.floor(((x - M.e) / plotW) * nC), f = Math.floor((1 - (y - M.t) / plotH) * nF);
    if (i < 0 || i >= nC || f < 0 || f >= nF) { setFoco(null); return; }
    const c = m.colunas[i];
    setFoco({ x, y, texto: `${quando(c.inicio, m.intraday)} a ${quando(c.fim, m.intraday)} · US$ ${preco(m.bordas[f])}–${preco(m.bordas[f + 1])}: ${dinheiro(c.volumes[f])} negociados` });
  };

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <canvas ref={tela} role="img" onMouseMove={mover} onMouseLeave={() => setFoco(null)}
              aria-label={`Mapa de liquidez de ${m.ticker}: volume negociado por faixa de preço ao longo do tempo; mais forte = mais dinheiro`} />
      {foco && <div className="dica" style={{ position: "absolute", left: Math.min(foco.x + 12, largura - 300), top: foco.y + 12 }}>{foco.texto}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ livro de ofertas no tempo (cripto)
export function MapaLivro({ l, zoom, cores }: { l: LivroOfertas; zoom: number; cores: Cores }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const tela = useRef<HTMLCanvasElement>(null);
  const fotos = l.mapa?.fotos ?? [];
  const H = 320, M = { e: 4, t: 8, b: 22 }, EIXO = 70;
  const plotW = Math.max(120, largura - M.e - EIXO - 8), plotH = H - M.t - M.b;
  const meio = l.meio ?? 0, lo = meio * (1 - zoom / 100), hi = meio * (1 + zoom / 100);
  const Y = (p: number) => M.t + (1 - (p - lo) / (hi - lo)) * plotH;

  useEffect(() => {
    const cv = tela.current;
    if (!cv || !fotos.length || !l.mapa) return;
    const ctx = prepararTela(cv, largura, H);
    const nF = l.mapa.n_faixas, faixa = l.mapa.faixa_pct;
    const valores = fotos.flatMap((f) => f.usd).filter((v) => v > 0).sort((a, b) => a - b);
    const teto = valores.length ? valores[Math.floor(valores.length * 0.98)] || 1 : 1;  // uma parede não apaga o resto
    const largCol = plotW / Math.max(fotos.length, 30);  // poucas fotos: colunas da largura de 30
    fotos.forEach((foto, i) => {
      const x0 = M.e + plotW - (fotos.length - i) * largCol;
      const base = foto.meio * (1 - faixa / 100), passo = (foto.meio * 2 * faixa / 100) / nF;
      foto.usd.forEach((v, f) => {
        if (!(v > 0)) return;
        const p0 = base + f * passo, p1 = p0 + passo;
        if (p1 < lo || p0 > hi) return;
        const cor = (p0 + p1) / 2 < foto.meio ? cores.compra : cores.venda;
        ctx.fillStyle = comAlfa(cor, 0.06 + 0.94 * Math.sqrt(Math.min(1, v / teto)));
        const y0 = Y(Math.min(p1, hi)), y1 = Y(Math.max(p0, lo));
        ctx.fillRect(x0, y0, Math.max(1, largCol - 1), Math.max(1, y1 - y0 - 1));
      });
    });
    ctx.strokeStyle = cores.tinta; ctx.lineWidth = 1.5;
    ctx.beginPath();
    fotos.forEach((foto, i) => {
      const x = M.e + plotW - (fotos.length - i - 0.5) * largCol, y = Y(foto.meio);
      if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
    });
    ctx.stroke();
    ctx.fillStyle = cores.tinta2;
    for (let k = 0; k <= 4; k++) {
      const p = lo + ((hi - lo) * k) / 4;
      ctx.fillText(preco(p), M.e + plotW + 6, Y(p) + 4);
    }
    const t0 = new Date(fotos[0].time * 1000), t1 = new Date(fotos[fotos.length - 1].time * 1000);
    const hm = (d: Date) => d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    ctx.fillText(fotos.length > 1 ? `${hm(t0)} → ${hm(t1)} (hora local)` : `${hm(t1)} (hora local)`, M.e, H - 6);
  }, [l, zoom, cores, largura]);  // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div ref={ref}>
      <canvas ref={tela} role="img"
              aria-label="Mapa do livro de ofertas: dinheiro parado em cada faixa de preço a cada foto; azul = ordens de compra, vermelho = de venda; linha = preço" />
    </div>
  );
}

// ------------------------------------------------------------------ profundidade (curvas acumuladas)
export function Profundidade({ l, zoom }: { l: LivroOfertas; zoom: number }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const [foco, setFoco] = useState<{ x: number; texto: string } | null>(null);
  if (!l.curvas || !l.meio) return null;
  const meio = l.meio, lo = meio * (1 - zoom / 100), hi = meio * (1 + zoom / 100);
  const compra = l.curvas.compra.filter((p) => p.preco >= lo), venda = l.curvas.venda.filter((p) => p.preco <= hi);
  const topo = Math.max(compra[compra.length - 1]?.acumulado_usd ?? 0, venda[venda.length - 1]?.acumulado_usd ?? 0) || 1;
  const H = 200, M = { e: 64, d: 8, t: 8, b: 22 };
  const X = (p: number) => M.e + ((p - lo) / (hi - lo)) * (largura - M.e - M.d);
  const Y = (v: number) => M.t + (1 - v / topo) * (H - M.t - M.b);
  const degraus = (pts: typeof compra, de: number) => {
    let d = `M${X(de)},${Y(0)}`;
    for (const p of pts) d += `H${X(p.preco)}V${Y(p.acumulado_usd)}`;
    const fim = pts.length ? X(pts[pts.length - 1].preco) : X(de);
    return { linha: d, area: `${d}H${fim}V${Y(0)}Z` };
  };
  const c = degraus(compra, meio), v = degraus(venda, meio);
  const mover = (e: MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left;
    const p = lo + ((x - M.e) / (largura - M.e - M.d)) * (hi - lo);
    const lado = p < meio ? compra : venda;
    const alcancado = p < meio ? lado.filter((q) => q.preco >= p) : lado.filter((q) => q.preco <= p);
    const total = alcancado.length ? alcancado[alcancado.length - 1].acumulado_usd : 0;
    setFoco({ x, texto: `até ${preco(p)} (${num(((p / meio) - 1) * 100, 2)}%): ${dinheiro(total)} em ordens de ${p < meio ? "compra" : "venda"}` });
  };
  return (
    <div ref={ref} style={{ position: "relative" }}>
      <svg className="viz" width={largura} height={H} role="img" onMouseMove={mover} onMouseLeave={() => setFoco(null)}
           aria-label="Profundidade do livro: dinheiro acumulado em ordens de compra (à esquerda do preço) e de venda (à direita)">
        {[0, 0.5, 1].map((k) => (
          <g key={k}>
            <line className="grade" x1={M.e} x2={largura - M.d} y1={Y(topo * k)} y2={Y(topo * k)} />
            <text x={M.e - 6} y={Y(topo * k) + 4} textAnchor="end">{dinheiro(topo * k)}</text>
          </g>
        ))}
        <path d={c.area} fill="var(--compra)" opacity={0.18} />
        <path d={c.linha} fill="none" stroke="var(--compra)" strokeWidth={2} />
        <path d={v.area} fill="var(--venda)" opacity={0.18} />
        <path d={v.linha} fill="none" stroke="var(--venda)" strokeWidth={2} />
        <line className="eixo" x1={X(meio)} x2={X(meio)} y1={M.t} y2={H - M.b} strokeDasharray="3 3" />
        {[lo, meio, hi].map((p, k) => (
          <text key={k} x={X(p)} y={H - 6} textAnchor={k === 0 ? "start" : k === 2 ? "end" : "middle"}>{preco(p)}</text>
        ))}
        {foco && <line x1={foco.x} x2={foco.x} y1={M.t} y2={H - M.b} stroke="var(--tinta-2)" strokeWidth={1} />}
      </svg>
      {foco && <div className="pequeno" style={{ position: "absolute", top: 0, right: 8, background: "var(--superficie)", padding: "2px 6px", borderRadius: 6 }}>{foco.texto}</div>}
    </div>
  );
}
