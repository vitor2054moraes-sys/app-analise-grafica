// Conta das posições da carteira (sessão 23). Rode com `npm run teste` (o esbuild do Vite compila o módulo puro).
import assert from "node:assert/strict";
import { calcular, numero, porMes, porMoeda, valida } from "./.gerado/posicoes_conta.mjs";
const op = (lado, data, q, p, c = 0, t = "AAA") => ({ id: data + lado + q, ticker: t, lado, data, quantidade: q, preco: p, custos: c });
// compra 10 a 100 (+ 10 de custo) e 10 a 120: preço médio = (1010 + 1200) / 20 = 110,5
let m = calcular([op("compra", "2026-01-02", 10, 100, 10), op("compra", "2026-02-02", 10, 120)]).get("AAA");
assert.equal(m.quantidade, 20); assert.equal(m.precoMedio, 110.5); assert.equal(m.investido, 2210);
// vende 5 a 130 com 2 de custo: realizado = 5 × (130 − 110,5) − 2 = 95,5; preço médio não muda
m = calcular([op("compra", "2026-01-02", 10, 100, 10), op("compra", "2026-02-02", 10, 120), op("venda", "2026-03-02", 5, 130, 2)]).get("AAA");
assert.equal(m.quantidade, 15); assert.equal(m.precoMedio, 110.5); assert.equal(m.realizado, 95.5); assert.equal(m.investido, 1657.5);
// a ordem é a da DATA, não a do cadastro
m = calcular([op("venda", "2026-03-02", 5, 130), op("compra", "2026-01-02", 10, 100)]).get("AAA");
assert.equal(m.quantidade, 5); assert.equal(m.vendeuDemais, false); assert.equal(m.realizado, 150);
// vender mais do que tem: marca e zera, sem quantidade negativa
m = calcular([op("compra", "2026-01-02", 1, 100), op("venda", "2026-01-03", 3, 90)]).get("AAA");
assert.equal(m.quantidade, 0); assert.equal(m.vendeuDemais, true); assert.equal(m.investido, 0); assert.equal(m.realizado, -10);
// números no jeito brasileiro e no americano
assert.equal(numero("1.234,56"), 1234.56); assert.equal(numero("0.05"), 0.05); assert.equal(numero("0,5"), 0.5); assert.ok(Number.isNaN(numero("")));
assert.ok(valida(op("compra", "2026-01-02", 1, 1))); assert.ok(!valida({ ...op("compra", "2026-01-02", 1, 1), quantidade: -1 }));
assert.ok(!valida({ ...op("compra", "2026-01-02", 1, 1), ticker: "<script>" })); assert.ok(!valida(null));
// sessão 29: B3 (R$) e EUA (US$) na mesma carteira — totais separados, sem somar real com dólar; peso dentro da moeda
const pos = (t, valor, investido, extra = {}) => ({ ticker: t, quantidade: 1, precoMedio: investido, investido, realizado: 0, vendeuDemais: false, valor, resultado: valor - investido, ...extra });
const r = porMoeda([pos("PETR4.SA", 300, 200), pos("AAPL", 100, 80, { hoje: 5 }), pos("VALE3.SA", 100, 100, { realizado: 7 }), pos("BTC-USD", 300, 400)]);
assert.deepEqual(r.totais.map((t) => t.moeda), ["US$", "R$"]);
assert.deepEqual(r.totais[0], { moeda: "US$", investido: 480, valor: 400, resultado: -80, realizado: 0, hoje: 5 });
assert.deepEqual(r.totais[1], { moeda: "R$", investido: 300, valor: 400, resultado: 100, realizado: 7, hoje: 0 });
assert.equal(r.peso.get("PETR4.SA"), 0.75); assert.equal(r.peso.get("AAPL"), 0.25); assert.equal(r.peso.get("BTC-USD"), 0.75);
// só uma moeda: um total só
assert.deepEqual(porMoeda([pos("NVDA", 10, 5)]).totais.map((t) => t.moeda), ["US$"]);
// sessão 30: um par de câmbio vale na moeda de COTAÇÃO (a segunda): EUR/USD em US$, USD/BRL em R$, USD/JPY em ¥ (depois)
const c = porMoeda([pos("EURUSD=X", 1100, 1000), pos("USDBRL=X", 560, 500), pos("USDJPY=X", 16000, 15000), pos("NVDA", 900, 800)]);
assert.deepEqual(c.totais.map((t) => t.moeda), ["US$", "R$", "¥"]);
assert.equal(c.totais[0].valor, 2000); assert.equal(c.totais[1].valor, 560); assert.equal(c.peso.get("USDJPY=X"), 1);
// sessão 51: vendas por mês, por moeda, do mais novo ao mais antigo; a soma dos meses é o realizado das posições
const vendas = [op("compra", "2026-01-05", 10, 100, 10), op("venda", "2026-01-20", 4, 120, 2), op("venda", "2026-03-10", 3, 90), op("compra", "2026-03-10", 1, 80),
  op("compra", "2026-03-01", 5, 20, 0, "PETR4.SA"), op("venda", "2026-03-30", 5, 30, 1, "PETR4.SA")];
const mm = porMes(vendas);
assert.deepEqual(mm.map((x) => [x.mes, x.moeda, x.vendido, x.noMesmoDia]), [["2026-03", "R$", 150, false], ["2026-03", "US$", 270, true], ["2026-01", "US$", 480, false]]);
assert.equal(mm[2].resultado, 4 * (120 - 101) - 2); assert.equal(mm[0].resultado, 49);
assert.ok(Math.abs(mm.reduce((a, x) => a + x.resultado, 0) - [...calcular(vendas).values()].reduce((a, x) => a + x.realizado, 0)) < 1e-9);
assert.deepEqual(porMes([op("compra", "2026-01-05", 1, 1)]), []);
console.log("posições: tudo certo");
