// 29/12/2026 (LGPD): "Excluir minha conta" apaga deste navegador o que é da conta e deixa o que é do navegador.
// Sem dependência nova: o esbuild do Vite gera testes/.gerado/guardado.mjs (ver o script "teste" do package.json).
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chavesDaConta, esquecerNoNavegador } from "./.gerado/guardado.mjs";

const guardado = new Map([
  ["analisegrafica-posicoes-v1:c1", "[]"], ["analisegrafica-simulada-v1:c1", "{}"], ["analisegrafica-relatorio-c1", "{}"],
  ["analisegrafica-posicoes-v1:c2", "[]"], ["analisegrafica-gestao-risco", "{}"],
  ["analisegrafica-posicoes-v1:de-outra-conta", "[]"], ["analisegrafica-tema", "escuro"], ["analisegrafica-rsi", "{}"],
]);
globalThis.localStorage = { removeItem: (k) => guardado.delete(k) };

esquecerNoNavegador(["c1", "c2"]);
assert.deepEqual([...guardado.keys()].sort(), ["analisegrafica-posicoes-v1:de-outra-conta", "analisegrafica-rsi", "analisegrafica-tema"]);

// Sem armazenamento (navegador que bloqueia): não derruba a exclusão.
globalThis.localStorage = { removeItem: () => { throw new Error("bloqueado"); } };
esquecerNoNavegador(["c1"]);

// Nenhuma tela grava uma chave "analisegrafica-…" de conta escrita à mão: todas vêm de util/guardado.ts.
const RAIZ = join(fileURLToPath(new URL("../src/", import.meta.url)), "/");
function arquivos(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? arquivos(p) : /\.tsx?$/.test(n) && n !== "guardado.ts" ? [p] : [];
  });
}
const prefixos = chavesDaConta(["X"]).map((k) => k.replace("X", ""));
for (const arq of arquivos(RAIZ)) {
  const texto = readFileSync(arq, "utf8");
  for (const p of prefixos) assert.ok(!texto.includes(`"${p}`) && !texto.includes(`\`${p}`), `${arq} escreve "${p}" à mão`);
}
console.log("guardado: ok");
