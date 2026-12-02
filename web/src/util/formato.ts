// Formatação pt-BR. Valor ausente vira "—" (nunca 0, nunca NaN).
const ok = (x: number | null | undefined): x is number => typeof x === "number" && Number.isFinite(x);

export const num = (x: number | null | undefined, casas = 2) =>
  ok(x) ? x.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }) : "—";

/** fração -> "12,3%"; `sinal` força "+". */
export const pct = (x: number | null | undefined, casas = 1, sinal = false) =>
  ok(x) ? `${sinal && x > 0 ? "+" : ""}${(x * 100).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas })}%` : "—";

/** já em pontos percentuais (ex.: variação do dia vinda como -2,01). */
export const pp = (x: number | null | undefined, casas = 2) =>
  ok(x) ? `${x > 0 ? "+" : ""}${x.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas })}%` : "—";

/** Moeda em que o PREÇO do ativo está (sessões 29–30): R$ na B3 (".SA"), US$ nos EUA e em cripto, a SEGUNDA moeda
 *  no câmbio (USD/BRL em R$, EUR/USD em US$, USD/JPY em ¥) e "" num índice (pontos). Igual a `ativos.moeda_cotacao`. */
export type Moeda = string;
const SIMBOLOS: Record<string, string> = { BRL: "R$", USD: "US$", EUR: "€", GBP: "£", JPY: "¥", CHF: "CHF", CAD: "C$",
  AUD: "A$", CNY: "CN¥", MXN: "MX$", ARS: "AR$" };
const PAR = /^([A-Z]{3})?([A-Z]{3})=X$/;             // "USDBRL=X"; "BRL=X" (forma curta do Yahoo) = USD/BRL
const MIUDAS = new Set(["JPY", "ARS", "CLP", "COP", "KRW", "INR"]);   // uma unidade vale centavos
export const ehB3 = (ticker: string | null | undefined) => /\.SA$/i.test(ticker ?? "");
export const ehCambio = (ticker: string | null | undefined) => PAR.test((ticker ?? "").toUpperCase());
export function moedaDe(ticker: string | null | undefined): Moeda {
  const t = (ticker ?? "").toUpperCase();
  const m = PAR.exec(t);
  if (m) return SIMBOLOS[m[2]] ?? m[2];
  if (t.startsWith("^") || t === "DX-Y.NYB") return "";
  return ehB3(t) ? "R$" : "US$";
}
/** Casas do câmbio: 3 se cotado em iene, 6 se a moeda-base vale centavos (iene/real, peso/real), 4 no resto; null = não é
 *  câmbio (vale a regra comum de `preco`). Igual a `ativos.casas_preco`. */
export function casasCambio(ticker: string | null | undefined): number | null {
  const m = PAR.exec((ticker ?? "").toUpperCase());
  if (!m) return null;
  if (m[2] === "JPY") return 3;
  return MIUDAS.has(m[1] ?? "USD") ? 6 : 4;
}
/** "USD/BRL" no lugar de "USDBRL=X", "DXY" no lugar de "DX-Y.NYB", "BTC" no lugar de "BTC-USD". */
export function rotuloTicker(ticker: string): string {
  const u = ticker.toUpperCase();
  const m = PAR.exec(u);
  if (m) return `${m[1] ?? "USD"}/${m[2]}`;
  if (u === "DX-Y.NYB") return "DXY";
  return ticker.replace(/-USD$/, "");
}

export function dinheiro(x: number | null | undefined, sinal = false, moeda: Moeda = "US$"): string {
  if (!ok(x)) return "—";
  const a = Math.abs(x);
  const s = x < 0 ? "−" : sinal && x > 0 ? "+" : "";
  const [v, suf] = a >= 1e12 ? [a / 1e12, " tri"] : a >= 1e9 ? [a / 1e9, " bi"] : a >= 1e6 ? [a / 1e6, " mi"] : a >= 1e3 ? [a / 1e3, " mil"] : [a, ""];
  return `${s}${moeda ? `${moeda} ` : ""}${v.toLocaleString("pt-BR", { maximumFractionDigits: v >= 100 ? 0 : 1 })}${suf}`;
}

export function preco(x: number | null | undefined, casasFixas?: number): string {
  if (!ok(x)) return "—";
  const casas = casasFixas ?? (Math.abs(x) >= 1000 ? 0 : Math.abs(x) >= 1 || x === 0 ? 2 : 4);
  return x.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
}

/** "R$ 38,50" / "US$ 182,30" pela moeda do ativo; sem valor, "—" (sem a moeda). */
export const precoEm = (ticker: string | null | undefined, x: number | null | undefined) =>
  ok(x) ? `${moedaDe(ticker) ? `${moedaDe(ticker)} ` : ""}${preco(x, casasCambio(ticker) ?? undefined)}` : "—";
/** O formatador de preço do ativo (o câmbio com 4 casas), sem a moeda. */
export const precoDe = (ticker: string | null | undefined) => (x: number | null | undefined) => preco(x, casasCambio(ticker) ?? undefined);

export function acoes(x: number | null | undefined): string {
  if (!ok(x)) return "—";
  const a = Math.abs(x);
  const [v, suf] = a >= 1e9 ? [x / 1e9, " bi"] : a >= 1e6 ? [x / 1e6, " mi"] : a >= 1e3 ? [x / 1e3, " mil"] : [x, ""];
  return `${v.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}${suf}`;
}

export const data = (iso: string | null | undefined) => {
  if (!iso) return "—";
  const [a, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${a}`;
};

/** Dia de um MOMENTO gravado em UTC (ex.: quando algo entrou na carteira), no fuso de quem vê.
 *  `data()` é para datas de pregão (AAAA-MM-DD, sem fuso) e não pode converter. */
export const diaLocal = (iso: string | null | undefined) => {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? data(iso) : d.toLocaleDateString("pt-BR");
};

export const sinalClasse =(x: number | null | undefined) => (!ok(x) || x === 0 ? "" : x > 0 ? "var-pos" : "var-neg");
export const finito = ok;
