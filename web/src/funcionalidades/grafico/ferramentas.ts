// Ferramentas puras do gráfico (sem DOM, sem biblioteca): fáceis de testar e de reaproveitar.
import type { Vela } from "../../api/tipos";

/** Heikin Ashi: velas "suavizadas" (tipo de gráfico do TradingView). Só usa a vela atual e a anterior. */
export function heikinAshi(velas: Vela[]): Vela[] {
  const saida: Vela[] = [];
  for (let i = 0; i < velas.length; i++) {
    const v = velas[i];
    const close = (v.open + v.high + v.low + v.close) / 4;
    const open = i === 0 ? (v.open + v.close) / 2 : (saida[i - 1].open + saida[i - 1].close) / 2;
    saida.push({ time: v.time, open, close, high: Math.max(v.high, open, close), low: Math.min(v.low, open, close) });
  }
  return saida;
}

/** CSV das velas (ponto como separador decimal, para abrir em qualquer planilha). */
export function csvVelas(velas: Vela[], volume?: Map<number, number>, intraday = false): string {
  const linhas = ["data,abertura,maxima,minima,fechamento,volume"];
  for (const v of velas) {
    const d = new Date(v.time * 1000).toISOString();
    linhas.push([intraday ? d.slice(0, 16).replace("T", " ") : d.slice(0, 10), v.open, v.high, v.low, v.close,
      volume?.get(v.time) ?? ""].join(","));
  }
  return linhas.join("\n") + "\n";
}

export interface PerfilVolume {
  faixas: { de: number; ate: number; volume: number; compra: number }[];
  poc: number;          // índice da faixa com mais volume (Point of Control)
  vah: number;          // topo da área de valor (preço)
  val: number;          // fundo da área de valor (preço)
  total: number;
}

/**
 * Perfil de volume por faixa de preço — como o "Volume Profile" do TradingView (recurso pago).
 * Sem dados de negócio a negócio, o volume de cada vela é espalhado de forma UNIFORME entre a mínima
 * e a máxima dela (aproximação padrão; com velas intraday o erro diminui). "compra" = parte do volume
 * de velas de alta (cor), só para leitura visual.
 * Área de valor: 70% do volume, crescendo a partir do POC pelo lado com mais volume, de duas em duas
 * faixas (método CBOT, o mesmo do TradingView).
 */
export function perfilVolume(velas: Vela[], volume: Map<number, number>, nFaixas = 40, fracaoValor = 0.7): PerfilVolume | null {
  const com = velas.filter((v) => (volume.get(v.time) ?? 0) > 0 && Number.isFinite(v.high) && Number.isFinite(v.low));
  if (com.length === 0) return null;
  const min = Math.min(...com.map((v) => v.low)), max = Math.max(...com.map((v) => v.high));
  if (!(max > min)) return null;
  const passo = (max - min) / nFaixas;
  const faixas = Array.from({ length: nFaixas }, (_, i) => ({ de: min + i * passo, ate: min + (i + 1) * passo, volume: 0, compra: 0 }));
  for (const v of com) {
    const vol = volume.get(v.time) ?? 0;
    const alta = v.close >= v.open;
    if (v.high === v.low) {
      const i = Math.min(nFaixas - 1, Math.floor((v.close - min) / passo));
      faixas[i].volume += vol;
      if (alta) faixas[i].compra += vol;
      continue;
    }
    const i0 = Math.max(0, Math.floor((v.low - min) / passo)), i1 = Math.min(nFaixas - 1, Math.floor((v.high - min) / passo));
    for (let i = i0; i <= i1; i++) {
      const sobre = Math.min(v.high, faixas[i].ate) - Math.max(v.low, faixas[i].de);
      if (sobre <= 0) continue;
      const parte = (vol * sobre) / (v.high - v.low);
      faixas[i].volume += parte;
      if (alta) faixas[i].compra += parte;
    }
  }
  const total = faixas.reduce((s, f) => s + f.volume, 0);
  let poc = 0;
  faixas.forEach((f, i) => { if (f.volume > faixas[poc].volume) poc = i; });
  let baixo = poc, alto = poc, soma = faixas[poc].volume;
  while (soma < fracaoValor * total && (baixo > 0 || alto < nFaixas - 1)) {
    const acima = (alto + 1 < nFaixas ? faixas[alto + 1].volume : 0) + (alto + 2 < nFaixas ? faixas[alto + 2].volume : 0);
    const abaixo = (baixo - 1 >= 0 ? faixas[baixo - 1].volume : 0) + (baixo - 2 >= 0 ? faixas[baixo - 2].volume : 0);
    if (alto < nFaixas - 1 && (acima >= abaixo || baixo === 0)) {
      const passos = Math.min(2, nFaixas - 1 - alto);
      for (let k = 0; k < passos; k++) { alto++; soma += faixas[alto].volume; }
    } else {
      const passos = Math.min(2, baixo);
      for (let k = 0; k < passos; k++) { baixo--; soma += faixas[baixo].volume; }
    }
  }
  return { faixas, poc, vah: faixas[alto].ate, val: faixas[baixo].de, total };
}

/** Retração de Fibonacci entre dois preços (níveis clássicos do TradingView). */
export const NIVEIS_FIBO = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
export function fibonacci(de: number, ate: number): { nivel: number; preco: number }[] {
  return NIVEIS_FIBO.map((n) => ({ nivel: n, preco: ate - (ate - de) * n }));
}
