// Sessão 37: o inglês da tela não pode ter buraco. Todo t("…") e tt("…") do código precisa estar no dicionário
// (src/util/idioma_en.ts), com as MESMAS variáveis {assim} nos dois idiomas. Sem dependência nova: o esbuild do Vite gera o
// dicionário em testes/.gerado/idioma_en.mjs (ver o script "teste" do package.json).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { EN } from "./.gerado/idioma_en.mjs";

const RAIZ = join(fileURLToPath(new URL("../src/", import.meta.url)), "/");   // acentos e espaços no caminho
const IGNORAR = new Set(["idioma_en.ts"]);   // o próprio dicionário (os comentários dele citam t("…"))

function arquivos(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return arquivos(p);
    return /\.(tsx?|mts)$/.test(n) && !IGNORAR.has(n) ? [p] : [];
  });
}

/** O texto de um literal "…" ou '…' como o JavaScript o lê (escapes resolvidos). */
function literal(s) {
  if (s.startsWith('"')) return JSON.parse(s);
  return JSON.parse(`"${s.slice(1, -1).replace(/\\'/g, "'").replace(/"/g, '\\"')}"`);
}

const USO = /\b(?:t|tt)\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')/g;
const usados = new Map();   // chave -> arquivo onde apareceu primeiro
for (const f of arquivos(RAIZ)) {
  for (const m of readFileSync(f, "utf8").matchAll(USO)) {
    const k = literal(m[1]);
    if (!usados.has(k)) usados.set(k, f.slice(RAIZ.length));
  }
}

const variaveis = (s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");
const faltam = [...usados].filter(([k]) => !(k in EN));
const vazias = Object.entries(EN).filter(([, v]) => !v || !v.trim()).map(([k]) => k);
const tortas = Object.entries(EN).filter(([k, v]) => variaveis(k) !== variaveis(v)).map(([k]) => k);

if (usados.size < 50) { console.error(`idioma: só ${usados.size} textos marcados — a varredura quebrou?`); process.exit(1); }
if (faltam.length) { console.error("idioma: sem tradução em inglês:\n" + faltam.map(([k, f]) => `  ${f}: ${k}`).join("\n")); process.exit(1); }
if (vazias.length) { console.error("idioma: tradução vazia:\n  " + vazias.join("\n  ")); process.exit(1); }
if (tortas.length) { console.error("idioma: variáveis {…} diferentes nos dois idiomas:\n  " + tortas.join("\n  ")); process.exit(1); }
console.log(`idioma: tudo certo (${usados.size} textos marcados, ${Object.keys(EN).length} no dicionário)`);
