// Conta das posições (sessão 23), pura — sem React, para poder ser testada sozinha (ver Posicoes.tsx).
import { moedaDe, type Moeda } from "../../util/formato";
export interface Operacao { id: string; ticker: string; lado: "compra" | "venda"; data: string; quantidade: number; preco: number; custos: number }
export interface Posicao {
  ticker: string; quantidade: number; precoMedio: number; investido: number; realizado: number; vendeuDemais: boolean;
  precoAgora?: number; valor?: number; resultado?: number; resultadoPct?: number; hoje?: number; peso?: number;
}

/** "1.234,56" (jeito brasileiro) ou "0.05" → número; texto vazio ou inválido → NaN. */
export const numero = (t: string) => {
  const s = t.trim();
  return s ? Number(s.includes(",") ? s.replace(/\./g, "").replace(",", ".") : s) : NaN;
};

export function valida(x: unknown): x is Operacao {
  const o = x as Operacao;
  return !!o && typeof o.id === "string" && typeof o.ticker === "string" && /^[A-Z0-9.\-=^]{1,20}$/.test(o.ticker)
    && (o.lado === "compra" || o.lado === "venda") && /^\d{4}-\d{2}-\d{2}$/.test(o.data)
    && [o.quantidade, o.preco].every((v) => typeof v === "number" && Number.isFinite(v) && v > 0)
    && typeof o.custos === "number" && Number.isFinite(o.custos) && o.custos >= 0;
}

/** Preço médio, investido (custo do que ainda está na mão) e realizado, operação a operação, em ordem de data. */
export function calcular(ops: Operacao[]): Map<string, Posicao> {
  const out = new Map<string, Posicao>();
  const ordem = [...ops].sort((a, b) => a.data.localeCompare(b.data));
  for (const o of ordem) {
    const p = out.get(o.ticker) ?? { ticker: o.ticker, quantidade: 0, precoMedio: 0, investido: 0, realizado: 0, vendeuDemais: false };
    if (o.lado === "compra") {
      p.investido += o.quantidade * o.preco + o.custos;
      p.quantidade += o.quantidade;
      p.precoMedio = p.investido / p.quantidade;
    } else {
      const q = Math.min(o.quantidade, p.quantidade);
      if (o.quantidade > p.quantidade + 1e-12) p.vendeuDemais = true;
      p.realizado += q * (o.preco - p.precoMedio) - o.custos;
      p.investido -= q * p.precoMedio;
      p.quantidade -= q;
      if (p.quantidade <= 1e-12) { p.quantidade = 0; p.investido = 0; }
    }
    out.set(o.ticker, p);
  }
  return out;
}

/** Sessão 51: o que foi vendido e o resultado de cada mês, por moeda, do mais novo ao mais antigo. Só os fatos: isenção, alíquota e compensação
 *  dependem do tipo do ativo e da regra do ano, e o app não calcula imposto. `noMesmoDia`: comprou e vendeu o mesmo ativo no mesmo dia, que a
 *  Receita trata à parte. */
export interface Mes { mes: string; moeda: Moeda; vendido: number; resultado: number; noMesmoDia: boolean }

export function porMes(ops: Operacao[]): Mes[] {
  const meses = new Map<string, Mes>();
  const estado = new Map<string, { q: number; investido: number }>();
  const compras = new Set(ops.filter((o) => o.lado === "compra").map((o) => `${o.ticker} ${o.data}`));
  for (const o of [...ops].sort((a, b) => a.data.localeCompare(b.data))) {
    const e = estado.get(o.ticker) ?? { q: 0, investido: 0 };
    estado.set(o.ticker, e);
    if (o.lado === "compra") { e.q += o.quantidade; e.investido += o.quantidade * o.preco + o.custos; continue; }
    const q = Math.min(o.quantidade, e.q), medio = e.q ? e.investido / e.q : 0, moeda = moedaDe(o.ticker), chave = `${o.data.slice(0, 7)} ${moeda}`;
    const m = meses.get(chave) ?? { mes: o.data.slice(0, 7), moeda, vendido: 0, resultado: 0, noMesmoDia: false };
    m.vendido += o.quantidade * o.preco;
    m.resultado += q * (o.preco - medio) - o.custos;
    m.noMesmoDia ||= compras.has(`${o.ticker} ${o.data}`);
    meses.set(chave, m);
    e.investido -= q * medio;
    e.q -= q;
    if (e.q <= 1e-12) { e.q = 0; e.investido = 0; }
  }
  return [...meses.values()].sort((a, b) => b.mes.localeCompare(a.mes) || a.moeda.localeCompare(b.moeda));
}

/** Sessão 29: totais POR MOEDA — R$ (B3) e US$ (EUA e cripto) não se somam sem câmbio; um par de câmbio vale na moeda de
 *  cotação dele (sessão 30). O peso de cada posição é a parte do valor na MESMA moeda. Ordem: US$, R$ e as outras. */
export interface Totais { moeda: Moeda; investido: number; valor: number; resultado: number; realizado: number; hoje: number }

export function porMoeda(lista: Posicao[]): { totais: Totais[]; peso: Map<string, number> } {
  const tot = new Map<Moeda, Totais>();
  for (const p of lista) {
    const m = moedaDe(p.ticker);
    const t = tot.get(m) ?? { moeda: m, investido: 0, valor: 0, resultado: 0, realizado: 0, hoje: 0 };
    t.investido += p.quantidade ? p.investido : 0;
    t.valor += p.valor ?? 0;
    t.resultado += p.resultado ?? 0;
    t.realizado += p.realizado;
    t.hoje += p.hoje ?? 0;
    tot.set(m, t);
  }
  const peso = new Map<string, number>();
  for (const p of lista) {
    const t = tot.get(moedaDe(p.ticker));
    if (t && t.valor > 0 && p.valor) peso.set(p.ticker, p.valor / t.valor);
  }
  const ordem: Record<string, number> = { "US$": 0, "R$": 1 };   // depois, as outras moedas (câmbio) pelo símbolo
  return { totais: [...tot.values()].sort((a, b) => (ordem[a.moeda] ?? 2) - (ordem[b.moeda] ?? 2) || a.moeda.localeCompare(b.moeda)), peso };
}
