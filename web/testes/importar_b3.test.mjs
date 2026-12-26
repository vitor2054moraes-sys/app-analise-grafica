// Importar da B3 (sessão 51). Rode com `npm run teste`. O arquivo de teste é montado aqui, com operações inventadas.
import assert from "node:assert/strict";
import zlib from "node:zlib";
import { codigoDaB3, dataDaB3, lerXlsx, operacoesDaB3 } from "./.gerado/importar_b3.mjs";

const inflar = async (d) => new Uint8Array(zlib.inflateRawSync(d));
const crc = (b) => { let c = ~0; for (const x of b) { c ^= x; for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1)); } return ~c >>> 0; };
function zip(arquivos, metodo = 8) {
  const partes = [], indice = [];
  let onde = 0;
  for (const [nome, texto] of Object.entries(arquivos)) {
    const n = Buffer.from(nome), cru = Buffer.from(texto), dados = metodo === 8 ? zlib.deflateRawSync(cru) : cru;
    const l = Buffer.alloc(30); l.writeUInt32LE(0x04034b50, 0); l.writeUInt16LE(metodo, 8); l.writeUInt32LE(crc(cru), 14); l.writeUInt32LE(dados.length, 18); l.writeUInt32LE(cru.length, 22); l.writeUInt16LE(n.length, 26);
    const c = Buffer.alloc(46); c.writeUInt32LE(0x02014b50, 0); c.writeUInt16LE(metodo, 10); c.writeUInt32LE(crc(cru), 16); c.writeUInt32LE(dados.length, 20); c.writeUInt32LE(cru.length, 24); c.writeUInt16LE(n.length, 28); c.writeUInt32LE(onde, 42);
    partes.push(l, n, dados); indice.push(c, n); onde += 30 + n.length + dados.length;
  }
  const i = Buffer.concat(indice), f = Buffer.alloc(22);
  f.writeUInt32LE(0x06054b50, 0); f.writeUInt16LE(indice.length / 2, 8); f.writeUInt16LE(indice.length / 2, 10); f.writeUInt32LE(i.length, 12); f.writeUInt32LE(onde, 16);
  return new Uint8Array(Buffer.concat([...partes, i, f]));
}
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
const letra = (i) => String.fromCharCode(65 + i);
/** Como o Excel da B3: textos na tabela à parte e números na célula. */
function planilha(linhas) {
  const lista = [], num = (s) => { let i = lista.indexOf(s); if (i < 0) i = lista.push(s) - 1; return i; };
  const corpo = linhas.map((l, r) => `<row r="${r + 1}">${l.map((c, i) => (c === null ? "" : typeof c === "number" ? `<c r="${letra(i)}${r + 1}"><v>${c}</v></c>` : `<c r="${letra(i)}${r + 1}" t="s"><v>${num(c)}</v></c>`)).join("")}</row>`).join("");
  return zip({ "[Content_Types].xml": "<x/>", "xl/worksheets/sheet1.xml": `<worksheet><sheetData>${corpo}</sheetData></worksheet>`,
    "xl/sharedStrings.xml": `<sst>${lista.map((s) => `<si><t xml:space="preserve">${esc(s)}</t></si>`).join("")}</sst>` });
}
const TOPO = ["Data do Negócio", "Tipo de Movimentação", "Mercado", "Prazo/Vencimento", "Instituição", "Código de Negociação", "Quantidade", "Preço", "Valor"];
const neg = (d, t, cod, q, p, m = "Mercado à Vista") => [d, t, m, "-", "CORRETORA FICTÍCIA S/A", cod, q, p, q * p];

// ---- o arquivo inteiro
const arq = planilha([TOPO, neg("10/12/2026", "Venda", "PETR4", 50, 40), neg("10/12/2026", "Compra", "PETR4F", 7, 38.5, "Mercado Fracionário"), neg("01/12/2026", "Compra", "PETR4", 100, 35),
  neg("01/12/2026", "Compra", "PETR4", 100, 35), neg("02/12/2026", "Compra", "PETRL400", 100, 1.2, "Opção de Compra"), neg("02/12/2026", "Compra", "KNRI11", 3, 160.1), neg("03/12/2026", "Compra", "AAPL34", 10, 60),
  neg("03/12/2026", "Compra", "HGLG12", 1, 100), [null, null, null, null, null, null, 271, null, 9999]]);
const linhas = await lerXlsx(arq, inflar);
assert.deepEqual(linhas[0], TOPO); assert.equal(linhas[1][6], 50); assert.equal(linhas.length, 10);
const r = operacoesDaB3(linhas, []);
assert.deepEqual(r.novas.map((o) => [o.data, o.lado, o.ticker, o.quantidade, o.preco]), [
  ["2026-12-01", "compra", "PETR4.SA", 100, 35], ["2026-12-01", "compra", "PETR4.SA", 100, 35], ["2026-12-02", "compra", "KNRI11.SA", 3, 160.1],
  ["2026-12-03", "compra", "AAPL34.SA", 10, 60], ["2026-12-10", "compra", "PETR4.SA", 7, 38.5], ["2026-12-10", "venda", "PETR4.SA", 50, 40]]);   // no mesmo dia, a compra antes
assert.deepEqual(r.ignoradas.map((i) => [i.linha, i.ativo, i.motivo]), [[6, "PETRL400", "opção"], [9, "HGLG12", "direito ou recibo de subscrição"]]);   // o total do fim não reclama

// ---- importar de novo, ou um período que se cruza, não duplica; e duas compras iguais no mesmo dia são duas
const outra = operacoesDaB3(linhas, r.novas);
assert.equal(outra.novas.length, 0); assert.equal(outra.repetidas, 6);
const cruzada = operacoesDaB3([TOPO, ...[1, 2, 3].map(() => neg("01/12/2026", "Compra", "PETR4", 100, 35))], r.novas);
assert.equal(cruzada.repetidas, 2); assert.equal(cruzada.novas.length, 1);

// ---- datas e códigos
assert.equal(dataDaB3("23/12/2026"), "2026-12-23"); assert.equal(dataDaB3(46379), "2026-12-23"); assert.equal(dataDaB3("2026-12-23T00:00:00"), "2026-12-23");
for (const ruim of ["31/02/2026", "12/2026", "", null, 5]) assert.equal(dataDaB3(ruim), null, String(ruim));
for (const [c, t] of [["VALE3", "VALE3.SA"], ["VALE3F", "VALE3.SA"], ["B3SA3", "B3SA3.SA"], ["TAEE11", "TAEE11.SA"], ["BOVA11F", "BOVA11.SA"]]) assert.deepEqual(codigoDaB3(c, "mercado a vista"), { ticker: t });
for (const c of ["", "<SCRIPT>", "PETR", "1234", "PETR444"]) assert.ok("motivo" in codigoDaB3(c, ""), c);
assert.equal(codigoDaB3("PETR4T", "mercado a termo").motivo, "mercado a termo ou futuro");

// ---- texto no lugar de número, célula em linha, linha ruim
const solto = zip({ "xl/worksheets/sheet1.xml": `<worksheet><sheetData><row>${TOPO.map((t) => `<c t="inlineStr"><is><t>${t}</t></is></c>`).join("")}</row>`
  + `<row>${["05/01/2026", "Compra", "x", "-", "A &amp; B", "ITUB4", "1.000", "R$ 32,50", ""].map((t) => (t ? `<c t="inlineStr"><is><t>${t}</t></is></c>` : "<c/>")).join("")}</row>`
  + `<row>${["05/01/2026", "Compra", "x", "-", "", "ITUB4", "zero", "32", ""].map((t) => `<c t="str"><v>${t}</v></c>`).join("")}</row></sheetData></worksheet>` }, 0);
const s = operacoesDaB3(await lerXlsx(solto, inflar), []);
assert.deepEqual([s.novas[0].quantidade, s.novas[0].preco, s.ignoradas[0].motivo], [1000, 32.5, "quantidade ou preço que não dá para ler"]);

// ---- arquivo errado: diz o que fazer, e nunca importa pela metade
await assert.rejects(() => lerXlsx(new TextEncoder().encode("não é um excel, só um texto qualquer aqui"), inflar), /não é um arquivo do Excel/);
assert.throws(() => operacoesDaB3([["Produto", "Quantidade"], ["PETR4", 1]], []), /Extratos → Negociação/);
await assert.rejects(() => lerXlsx(zip({ "outro.xml": "<x/>" }), inflar), /não achei a planilha/);
const corrompido = arq.slice(); corrompido[corrompido.length - 22 + 16] ^= 0xff;
await assert.rejects(() => lerXlsx(corrompido, inflar), /corrompido/);
await assert.rejects(() => lerXlsx(new Uint8Array(8_000_001), inflar), /grande demais/);
console.log("importar da B3: tudo certo");
