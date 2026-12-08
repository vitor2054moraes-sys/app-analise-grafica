// Gráficos SVG leves (sem biblioteca), seguindo a skill dataviz:
// marcas finas, ponta de 4px arredondada só no lado do dado, linha zero visível,
// grade recessiva, dica (tooltip) por marca, um eixo só, cor por PAPEL
// (azul = compra/positivo, vermelho = venda/negativo).
import { type KeyboardEvent, useEffect, useRef, useState, type ReactNode } from "react";
import { useDica } from "./base";
import { useIdioma } from "../util/idioma";

export function useLargura<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(260, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

/** Retângulo com cantos de 4px arredondados só na ponta do dado (a base fica reta). */
function barraPath(x0: number, x1: number, y: number, h: number, r = 4): string {
  const esq = Math.min(x0, x1), dir = Math.max(x0, x1), w = dir - esq;
  const rr = Math.min(r, w / 2, h / 2);
  if (w < 0.5) return "";
  if (x1 >= x0) {
    return `M${esq},${y} H${dir - rr} Q${dir},${y} ${dir},${y + rr} V${y + h - rr} Q${dir},${y + h} ${dir - rr},${y + h} H${esq} Z`;
  }
  return `M${dir},${y} H${esq + rr} Q${esq},${y} ${esq},${y + rr} V${y + h - rr} Q${esq},${y + h} ${esq + rr},${y + h} H${dir} Z`;
}

export interface LinhaDivergente {
  chave: string; rotulo: string; valor: number | null; texto: string; dica?: ReactNode; detalhe?: string; esmaecido?: boolean;
}

export function BarrasDivergentes(props: {
  linhas: LinhaDivergente[]; altura?: number; rotuloPos?: string; rotuloNeg?: string; aoClicar?: (chave: string) => void;
  /** sessão 22: nome do gráfico para leitor de tela e o que o clique faz (ex.: "ver a lista de ativos") */
  rotuloAria?: string; rotuloClique?: string;
  corPos?: string; corNeg?: string; colRotulo?: number;
}) {
  const { t } = useIdioma();
  const [ref, largura] = useLargura<HTMLDivElement>();
  const { mostrar, esconder } = useDica();
  const alturaLinha = props.altura ?? 30;
  const colRotulo = props.colRotulo ?? 74, colTexto = 128;
  const util = Math.max(120, largura - colRotulo - colTexto);
  const max = Math.max(1e-9, ...props.linhas.map((l) => Math.abs(l.valor ?? 0))) * 1.08;
  const meio = colRotulo + util / 2;
  const escala = (v: number) => (v / max) * (util / 2);
  const H = props.linhas.length * alturaLinha + 22;
  return (
    <div ref={ref}>
      <svg className="viz" width={largura} height={H} role={props.aoClicar ? "group" : "img"} aria-label={props.rotuloAria ?? t("Saldo por período")}>
        <text x={meio - 6} y={12} textAnchor="end">{props.rotuloNeg ?? t("← venda")}</text>
        <text x={meio + 6} y={12}>{props.rotuloPos ?? t("compra →")}</text>
        <line className="eixo" x1={meio} x2={meio} y1={18} y2={H} />
        {props.linhas.map((l, i) => {
          const y = 22 + i * alturaLinha;
          const v = l.valor ?? 0;
          const x1 = meio + escala(v);
          const cor = v >= 0 ? props.corPos ?? "var(--compra)" : props.corNeg ?? "var(--venda)";
          // rótulo na ponta da barra; se não couber (barra longa), vai para o outro lado do zero
          const larguraTexto = l.texto.length * 6.4;
          const cabeFora = v >= 0 ? x1 + 6 + larguraTexto <= colRotulo + util : x1 - 6 - larguraTexto >= colRotulo;
          const ladoDireito = v >= 0 ? cabeFora : !cabeFora;
          const xTexto = v >= 0 ? (cabeFora ? x1 + 6 : meio - 6) : (cabeFora ? x1 - 6 : meio + 6);
          return (
            <g key={l.chave} opacity={l.esmaecido ? 0.45 : 1} style={{ cursor: props.aoClicar ? "pointer" : undefined }}
               onClick={() => props.aoClicar?.(l.chave)}
               {...(props.aoClicar ? {
                 role: "button", tabIndex: 0, "aria-label": `${l.rotulo}: ${l.valor === null ? t("sem dados") : l.texto}${props.rotuloClique ? ` — ${props.rotuloClique}` : ""}`,
                 onKeyDown: (e: KeyboardEvent<SVGGElement>) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); props.aoClicar?.(l.chave); } },
               } : {})}
               onMouseMove={(e) => l.dica && mostrar(e, l.dica)} onMouseLeave={esconder}>
              <rect x={0} y={y} width={largura} height={alturaLinha} fill="transparent" />
              <text x={0} y={y + alturaLinha / 2 + 4} className="rotulo-forte">{l.rotulo}</text>
              {l.valor !== null && <path d={barraPath(meio, x1, y + (alturaLinha - 14) / 2, 14)} fill={cor} />}
              <text x={l.valor === null ? meio + 6 : xTexto} y={y + alturaLinha / 2 + 4}
                    textAnchor={l.valor === null || ladoDireito ? "start" : "end"}>{l.valor === null ? t("sem dados") : l.texto}</text>
              {l.detalhe && <text x={largura} y={y + alturaLinha / 2 + 4} textAnchor="end">{l.detalhe}</text>}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

// ------------------------------------------------------------------ linha/área no tempo
export interface PontoLinha { data: string; valor: number | null }

export function GraficoLinha(props: {
  pontos: PontoLinha[]; altura?: number; area?: boolean; cor?: string; dominio?: [number, number];
  formatar: (v: number) => string; referencia?: number; faixas?: { de: number; ate: number; cor: string; nome: string }[];
  rotulo: string;
}) {
  const { t } = useIdioma();
  const [ref, largura] = useLargura<HTMLDivElement>();
  const [foco, setFoco] = useState<number | null>(null);
  const pts = props.pontos.filter((p) => p.valor !== null) as { data: string; valor: number }[];
  const H = props.altura ?? 180, m = { e: 44, d: 8, t: 8, b: 22 };
  if (pts.length < 2) return <div className="apagado pequeno">{t("Sem pontos suficientes.")}</div>;
  const vals = pts.map((p) => p.valor);
  const [y0, y1] = props.dominio ?? [Math.min(...vals, props.referencia ?? Infinity), Math.max(...vals, props.referencia ?? -Infinity)];
  const pad = (y1 - y0) * 0.06 || 1;
  const lo = props.dominio ? y0 : y0 - pad, hi = props.dominio ? y1 : y1 + pad;
  const X = (i: number) => m.e + (i / (pts.length - 1)) * (largura - m.e - m.d);
  const Y = (v: number) => m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p.valor).toFixed(1)}`).join("");
  const base = Y(props.referencia ?? (lo <= 0 && hi >= 0 ? 0 : lo));
  const ticks = [lo, (lo + hi) / 2, hi];
  const cor = props.cor ?? "var(--compra)";
  const passoData = Math.max(1, Math.floor(pts.length / 4));
  // sessão 24 (revisão ECC, 3.3): o nome do gráfico diz o essencial (início, fim, mínimo, máximo) e há tabela
  const iMin = vals.indexOf(Math.min(...vals)), iMax = vals.indexOf(Math.max(...vals));
  const dBr = (s: string) => s.split("-").reverse().join("/");
  const resumo = t("{rotulo}: de {v0} em {d0} a {v1} em {d1}; mínimo {vmin} em {dmin}, máximo {vmax} em {dmax}", {
    rotulo: props.rotulo, v0: props.formatar(pts[0].valor), d0: dBr(pts[0].data), v1: props.formatar(pts[pts.length - 1].valor),
    d1: dBr(pts[pts.length - 1].data), vmin: props.formatar(vals[iMin]), dmin: dBr(pts[iMin].data), vmax: props.formatar(vals[iMax]),
    dmax: dBr(pts[iMax].data) });
  return (
    <div ref={ref} style={{ position: "relative" }}>
      <svg className="viz" width={largura} height={H} role="img" aria-label={resumo}
           onMouseMove={(e) => {
             const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
             const i = Math.round(((e.clientX - r.left - m.e) / (largura - m.e - m.d)) * (pts.length - 1));
             setFoco(Math.max(0, Math.min(pts.length - 1, i)));
           }}
           onMouseLeave={() => setFoco(null)}>
        {props.faixas?.map((f) => (
          <rect key={f.nome} x={m.e} width={largura - m.e - m.d} y={Y(Math.min(hi, f.ate))}
                height={Math.max(0, Y(Math.max(lo, f.de)) - Y(Math.min(hi, f.ate)))} fill={f.cor} opacity={0.12} />
        ))}
        {ticks.map((t, k) => (
          <g key={k}>
            <line className="grade" x1={m.e} x2={largura - m.d} y1={Y(t)} y2={Y(t)} />
            <text x={m.e - 6} y={Y(t) + 4} textAnchor="end">{props.formatar(t)}</text>
          </g>
        ))}
        {props.referencia !== undefined && <line className="eixo" x1={m.e} x2={largura - m.d} y1={Y(props.referencia)} y2={Y(props.referencia)} strokeDasharray="3 3" />}
        {props.area && <path d={`${d}L${X(pts.length - 1)},${base}L${X(0)},${base}Z`} fill={cor} opacity={0.18} />}
        <path d={d} fill="none" stroke={cor} strokeWidth={2} strokeLinejoin="round" />
        {pts.map((p, i) => ((i % passoData === 0 && pts.length - 1 - i >= passoData / 2) || i === pts.length - 1) && (
          <text key={p.data} x={X(i)} y={H - 4} textAnchor={i === 0 ? "start" : i === pts.length - 1 ? "end" : "middle"}>
            {p.data.slice(5, 7)}/{p.data.slice(2, 4)}
          </text>
        ))}
        {foco !== null && (
          <g>
            <line x1={X(foco)} x2={X(foco)} y1={m.t} y2={H - m.b} stroke="var(--tinta-2)" strokeWidth={1} />
            <circle cx={X(foco)} cy={Y(pts[foco].valor)} r={4} fill={cor} stroke="var(--superficie)" strokeWidth={2} />
          </g>
        )}
      </svg>
      {foco !== null && (
        <div className="pequeno" style={{ position: "absolute", top: 0, right: 8, background: "var(--superficie)", padding: "2px 6px", borderRadius: 6 }}>
          <span className="num">{pts[foco].data.split("-").reverse().join("/")}</span> · <b className="num">{props.formatar(pts[foco].valor)}</b>
        </div>
      )}
      <TabelaDaLinha pontos={pts} formatar={props.formatar} rotulo={props.rotulo} />
    </div>
  );
}

/** Os números do gráfico de linha (regra dataviz: todo gráfico tem tabela), do mais recente para o mais antigo;
 *  com muitos pontos, um a cada k (no máximo ~120 linhas), sempre com o último. */
export function TabelaDaLinha({ pontos, formatar, rotulo }: { pontos: { data: string; valor: number }[]; formatar: (v: number) => string; rotulo: string }) {
  const { t } = useIdioma();
  const passo = Math.max(1, Math.ceil(pontos.length / 120));
  const linhas = pontos.filter((_, i) => (pontos.length - 1 - i) % passo === 0).reverse();
  return (
    <details className="tabela-grafico">
      <summary className="pequeno apagado">{t("Ver os números")}{passo > 1 ? " " + t("(1 a cada {n})", { n: passo }) : ""}</summary>
      <div className="tabela-rolagem" style={{ maxHeight: 260 }}>
        <table className="dados compacta">
          <caption className="apagado pequeno" style={{ textAlign: "left", captionSide: "top" }}>{rotulo}</caption>
          <thead><tr><th>{t("Data")}</th><th>{t("Valor")}</th></tr></thead>
          <tbody>{linhas.map((p) => <tr key={p.data}><td className="num">{p.data.split("-").reverse().join("/")}</td><td className="num">{formatar(p.valor)}</td></tr>)}</tbody>
        </table>
      </div>
    </details>
  );
}

// ------------------------------------------------------------------ dispersão risco × retorno
export interface PontoDispersao { rotulo: string; x: number; y: number; destaque?: boolean; dica?: ReactNode }

export function Dispersao(props: { pontos: PontoDispersao[]; rotuloX: string; rotuloY: string; formatar: (v: number) => string }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const { mostrar, esconder } = useDica();
  const H = 260, m = { e: 52, d: 16, t: 12, b: 34 };
  const xs = props.pontos.map((p) => p.x), ys = props.pontos.map((p) => p.y);
  if (!xs.length) return null;
  const x0 = 0, x1 = Math.max(...xs) * 1.15 || 1;
  const yMin = Math.min(0, ...ys), yMax = Math.max(0, ...ys);
  const pad = (yMax - yMin) * 0.12 || 0.1;
  const y0 = yMin - pad, y1 = yMax + pad;
  const X = (v: number) => m.e + ((v - x0) / (x1 - x0)) * (largura - m.e - m.d);
  const Y = (v: number) => m.t + (1 - (v - y0) / (y1 - y0)) * (H - m.t - m.b);
  const ticksX = [0, x1 / 2, x1], ticksY = [y0, 0, y1];
  return (
    <div ref={ref}>
      <svg className="viz" width={largura} height={H} role="img" aria-label="Risco contra retorno">
        {ticksY.map((t, k) => (
          <g key={`y${k}`}>
            <line className={t === 0 ? "eixo" : "grade"} x1={m.e} x2={largura - m.d} y1={Y(t)} y2={Y(t)} />
            <text x={m.e - 6} y={Y(t) + 4} textAnchor="end">{props.formatar(t)}</text>
          </g>
        ))}
        {ticksX.map((t, k) => (
          <text key={`x${k}`} x={X(t)} y={H - 16} textAnchor={k === 0 ? "start" : k === 2 ? "end" : "middle"}>{props.formatar(t)}</text>
        ))}
        <text x={largura - m.d} y={H - 2} textAnchor="end">{props.rotuloX} →</text>
        <text x={m.e} y={m.t - 2}>↑ {props.rotuloY}</text>
        {props.pontos.filter((p) => !p.destaque).concat(props.pontos.filter((p) => p.destaque)).map((p) => (
          <g key={p.rotulo} onMouseMove={(e) => p.dica && mostrar(e, p.dica)} onMouseLeave={esconder}>
            <circle cx={X(p.x)} cy={Y(p.y)} r={14} fill="transparent" />
            <circle cx={X(p.x)} cy={Y(p.y)} r={p.destaque ? 7 : 5} fill={p.destaque ? "var(--compra)" : "var(--apagado)"}
                    stroke="var(--superficie)" strokeWidth={2} />
            <text x={X(p.x) + 10} y={Y(p.y) + 4} className={p.destaque ? "rotulo-forte" : ""}>{p.rotulo}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}
