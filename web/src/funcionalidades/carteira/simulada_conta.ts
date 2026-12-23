// Conta da carteira simulada (sessão 49), pura — sem React, para poder ser testada sozinha (ver Simulada.tsx).
// Dinheiro fictício por moeda: R$ e US$ não se misturam. Preço médio e realizado saem da MESMA conta das posições.
import { moedaDe } from "../../util/formato";
import { calcular, valida, type Operacao, type Posicao } from "./posicoes_conta";

export const MOEDAS_SIMULADAS = ["US$", "R$"] as const;
export type MoedaSimulada = (typeof MOEDAS_SIMULADAS)[number];
export interface ContaSimulada { versao: 1; inicio: string; capital: Record<MoedaSimulada, number>; custoPct: number; ops: Operacao[] }
export const CAPITAL_MAXIMO = 1e9;
export const CUSTO_MAXIMO = 5;

export const moedaSimulada = (ticker: string): MoedaSimulada | null => {
  const m = moedaDe(ticker);
  return m === "US$" || m === "R$" ? m : null;
};

const dinheiroOk = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= CAPITAL_MAXIMO;

export function validaConta(x: unknown): x is ContaSimulada {
  const c = x as ContaSimulada;
  return !!c && c.versao === 1 && /^\d{4}-\d{2}-\d{2}$/.test(c.inicio) && !!c.capital && MOEDAS_SIMULADAS.every((m) => dinheiroOk(c.capital[m]))
    && MOEDAS_SIMULADAS.some((m) => c.capital[m] > 0) && dinheiroOk(c.custoPct) && c.custoPct <= CUSTO_MAXIMO
    && Array.isArray(c.ops) && c.ops.every((o) => valida(o) && moedaSimulada(o.ticker) !== null);
}

/** O que sobrou em dinheiro em cada moeda: começa no capital, a compra tira (preço + custo), a venda devolve (preço − custo). */
export function caixa(c: ContaSimulada): Record<MoedaSimulada, number> {
  const out = { ...c.capital };
  for (const o of c.ops) {
    const m = moedaSimulada(o.ticker);
    if (m) out[m] += o.lado === "compra" ? -(o.quantidade * o.preco + o.custos) : o.quantidade * o.preco - o.custos;
  }
  return out;
}

export type ErroOrdem = "quantidade" | "sem_preco" | "moeda" | "caixa" | "posicao";
export type Ordem = Pick<Operacao, "id" | "ticker" | "lado" | "data" | "quantidade"> & { preco: number | null | undefined };

/** Executa a ordem ao preço dado (o de agora). Sem vender o que não tem e sem gastar o que não há: nada de alavancagem. */
export function executar(c: ContaSimulada, o: Ordem): { conta: ContaSimulada } | { erro: ErroOrdem; tem?: number } {
  const m = moedaSimulada(o.ticker);
  if (!m) return { erro: "moeda" };
  if (!(Number.isFinite(o.quantidade) && o.quantidade > 0)) return { erro: "quantidade" };
  if (!(typeof o.preco === "number" && Number.isFinite(o.preco) && o.preco > 0)) return { erro: "sem_preco" };
  const total = o.quantidade * o.preco;
  const op: Operacao = { ...o, preco: o.preco, custos: (total * c.custoPct) / 100 };
  if (!valida(op)) return { erro: "quantidade" };
  if (o.lado === "compra") {
    const tem = caixa(c)[m];
    if (total + op.custos > tem + 1e-6) return { erro: "caixa", tem };
  } else {
    const tem = calcular(c.ops).get(o.ticker)?.quantidade ?? 0;
    if (o.quantidade > tem + 1e-9) return { erro: "posicao", tem };
  }
  return { conta: { ...c, ops: [...c.ops, op] } };
}

export interface ResumoSimulado {
  moeda: MoedaSimulada; inicial: number; caixa: number; ativos: number | null; patrimonio: number | null; resultado: number | null; semPreco: string[];
}

/** Patrimônio por moeda. Ativo na mão sem preço agora = patrimônio desconhecido (null), nunca um número pela metade. */
export function resumir(c: ContaSimulada, precos: Map<string, number | null | undefined>): { totais: ResumoSimulado[]; posicoes: Posicao[] } {
  const posicoes = [...calcular(c.ops).values()].map((p): Posicao => {
    const px = precos.get(p.ticker);
    if (!p.quantidade || px == null) return p;
    const valor = p.quantidade * px;
    return { ...p, precoAgora: px, valor, resultado: valor - p.investido, resultadoPct: p.investido > 0 ? valor / p.investido - 1 : undefined };
  });
  const livre = caixa(c);
  const totais = MOEDAS_SIMULADAS.filter((m) => c.capital[m] > 0).map((m): ResumoSimulado => {
    const minhas = posicoes.filter((p) => p.quantidade > 0 && moedaSimulada(p.ticker) === m);
    const semPreco = minhas.filter((p) => p.valor == null).map((p) => p.ticker);
    const ativos = semPreco.length ? null : minhas.reduce((s, p) => s + (p.valor ?? 0), 0);
    const patrimonio = ativos == null ? null : livre[m] + ativos;
    return { moeda: m, inicial: c.capital[m], caixa: livre[m], ativos, patrimonio, resultado: patrimonio == null ? null : patrimonio - c.capital[m], semPreco };
  });
  return { totais, posicoes };
}
