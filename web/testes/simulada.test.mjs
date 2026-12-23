// Conta da carteira simulada (sessão 49). Rode com `npm run teste`.
import assert from "node:assert/strict";
import { caixa, executar, resumir, validaConta } from "./.gerado/simulada_conta.mjs";
const nova = (x = {}) => ({ versao: 1, inicio: "2026-12-23", capital: { "US$": 10000, "R$": 0 }, custoPct: 0.1, ops: [], ...x });
const ordem = (lado, quantidade, preco, ticker = "AAA", id = "1") => ({ id, ticker, lado, data: "2026-12-23", quantidade, preco });
// compra 10 a 100 com 0,1% de custo: sai 1.001 do caixa
let c = executar(nova(), ordem("compra", 10, 100)).conta;
assert.equal(caixa(c)["US$"], 8999); assert.equal(c.ops[0].custos, 1);
// o preço sobe para 110: patrimônio = 8.999 + 1.100 = 10.099; o resultado já desconta o custo
let r = resumir(c, new Map([["AAA", 110]])).totais;
assert.equal(r.length, 1); assert.equal(r[0].patrimonio, 10099); assert.equal(r[0].resultado, 99);
// vende tudo a 110: entram 1.100 − 1,10; resultado = 100 de ganho − 1 − 1,10 de custos = 97,90
c = executar(c, ordem("venda", 10, 110, "AAA", "2")).conta;
r = resumir(c, new Map()).totais;
assert.ok(Math.abs(r[0].resultado - 97.9) < 1e-9); assert.equal(r[0].ativos, 0); assert.deepEqual(r[0].semPreco, []);
// não gasta o que não tem (o custo conta), não vende o que não tem, não opera sem preço
assert.equal(executar(nova(), ordem("compra", 100, 100)).erro, "caixa");
assert.ok(executar(nova({ custoPct: 0 }), ordem("compra", 100, 100)).conta);
assert.deepEqual(executar(nova(), ordem("venda", 1, 100)), { erro: "posicao", tem: 0 });
assert.equal(executar(nova(), ordem("compra", 1, null)).erro, "sem_preco");
for (const q of [0, -1, NaN, Infinity]) assert.equal(executar(nova(), ordem("compra", q, 1)).erro, "quantidade");
// B3 em R$ não usa o dólar; par em iene e índice ficam fora
assert.equal(executar(nova(), ordem("compra", 1, 30, "PETR4.SA")).erro, "caixa");
assert.equal(executar(nova(), ordem("compra", 1, 150, "USDJPY=X")).erro, "moeda");
assert.equal(executar(nova(), ordem("compra", 1, 5000, "^GSPC")).erro, "moeda");
// ativo na mão sem preço agora: patrimônio desconhecido, não um número pela metade
c = executar(nova(), ordem("compra", 10, 100)).conta;
r = resumir(c, new Map()).totais;
assert.equal(r[0].patrimonio, null); assert.deepEqual(r[0].semPreco, ["AAA"]);
// o que vem do navegador é conferido antes de usar
assert.ok(validaConta(c)); assert.ok(!validaConta(null)); assert.ok(!validaConta({ ...c, custoPct: 90 }));
assert.ok(!validaConta({ ...c, capital: { "US$": 0, "R$": 0 } })); assert.ok(!validaConta({ ...c, ops: [{ ticker: "<b>" }] }));
console.log("carteira simulada: tudo certo");
