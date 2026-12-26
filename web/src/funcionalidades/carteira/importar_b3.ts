// Importar as operações da B3 (sessão 51): o arquivo "Negociação" da Área do Investidor, em Excel. Módulo puro, sem React, para ser
// testado sozinho. NADA sai do navegador: quantidade e preço pago nunca vão para o servidor (regra das Posições, sessão 23).
//
// O .xlsx é um zip com XML dentro. Aqui ele é lido sem biblioteca: o próprio navegador descompacta (DecompressionStream), e só interessam
// a tabela de textos e a primeira planilha. O nome das colunas foi conferido em dois projetos que leem o mesmo arquivo (guilhermecgs/ir,
// MPL-2.0, e matheusmongarde/carteirada, MIT); nenhum código veio deles.
import { numero, type Operacao } from "./posicoes_conta";

export interface Ignorada { linha: number; ativo: string; motivo: string }
export interface Importacao { novas: Operacao[]; repetidas: number; ignoradas: Ignorada[] }
type Celula = string | number | null;

const ARQUIVO_MAX = 8_000_000;
const ABERTO_MAX = 80_000_000;      // um zip pequeno pode crescer muito ao abrir: acima disto, para
const LINHAS_MAX = 100_000;

async function inflarNoNavegador(dados: Uint8Array): Promise<Uint8Array> {
  const fluxo = new Blob([dados]).stream().pipeThrough(new DecompressionStream("deflate-raw" as CompressionFormat));
  const leitor = fluxo.getReader();
  const partes: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { done, value } = await leitor.read();
    if (done) break;
    total += value.length;
    if (total > ABERTO_MAX) { await leitor.cancel(); throw new Error("o arquivo cresce demais ao abrir"); }
    partes.push(value);
  }
  const tudo = new Uint8Array(total);
  let i = 0;
  for (const p of partes) { tudo.set(p, i); i += p.length; }
  return tudo;
}

/** Os arquivos de dentro do zip que interessam, já em texto. */
async function abrirZip(bytes: Uint8Array, quais: (nome: string) => boolean, inflar: (d: Uint8Array) => Promise<Uint8Array>): Promise<Map<string, string>> {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let fim = bytes.length - 22;
  while (fim >= 0 && bytes.length - fim < 70_000 && v.getUint32(fim, true) !== 0x06054b50) fim--;
  if (fim < 0 || v.getUint32(fim, true) !== 0x06054b50) throw new Error("não é um arquivo do Excel (.xlsx)");
  const quantos = v.getUint16(fim + 10, true);
  let p = v.getUint32(fim + 16, true);
  const saida = new Map<string, string>();
  for (let n = 0; n < quantos; n++) {
    if (p + 46 > bytes.length || v.getUint32(p, true) !== 0x02014b50) throw new Error("o arquivo está corrompido");
    const metodo = v.getUint16(p + 10, true), tamanho = v.getUint32(p + 20, true), aberto = v.getUint32(p + 24, true);
    const nNome = v.getUint16(p + 28, true), nExtra = v.getUint16(p + 30, true), nNota = v.getUint16(p + 32, true), onde = v.getUint32(p + 42, true);
    const nome = new TextDecoder().decode(bytes.subarray(p + 46, p + 46 + nNome));
    p += 46 + nNome + nExtra + nNota;
    if (!quais(nome)) continue;
    if (aberto > ABERTO_MAX) throw new Error("o arquivo cresce demais ao abrir");
    if (onde + 30 > bytes.length || v.getUint32(onde, true) !== 0x04034b50) throw new Error("o arquivo está corrompido");
    const comeca = onde + 30 + v.getUint16(onde + 26, true) + v.getUint16(onde + 28, true);
    const dados = bytes.subarray(comeca, comeca + tamanho);
    if (metodo !== 0 && metodo !== 8) throw new Error("o arquivo está protegido ou num formato que não leio");
    saida.set(nome, new TextDecoder().decode(metodo === 0 ? dados : await inflar(dados)));
  }
  return saida;
}

const ENTIDADES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };
const semXml = (s: string) => s.replace(/&(#x[0-9a-fA-F]{1,6}|#\d{1,7}|amp|lt|gt|quot|apos);/g, (_, e: string) => {
  if (e[0] !== "#") return ENTIDADES[e];
  const c = e[1] === "x" ? parseInt(e.slice(2), 16) : Number(e.slice(1));
  return c <= 0x10ffff ? String.fromCodePoint(c) : "";
});
const textos = (xml: string) => [...xml.matchAll(/<t(?:\s[^>]*)?>([^<]*)<\/t>/g)].map((m) => semXml(m[1])).join("");
const coluna = (ref: string) => [...ref.replace(/\d+$/, "")].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1;

/** A primeira planilha, linha por linha. As células vazias vêm como null. */
export async function lerXlsx(bytes: Uint8Array, inflar = inflarNoNavegador): Promise<Celula[][]> {
  if (bytes.length > ARQUIVO_MAX) throw new Error("arquivo grande demais: baixe um período menor na B3");
  const arqs = await abrirZip(bytes, (n) => n === "xl/sharedStrings.xml" || /^xl\/worksheets\/sheet\d+\.xml$/.test(n), inflar);
  const folha = [...arqs.keys()].filter((n) => n.startsWith("xl/worksheets/")).sort((a, b) => a.length - b.length || a.localeCompare(b))[0];
  if (!folha) throw new Error("não achei a planilha dentro do arquivo");
  const lista = [...(arqs.get("xl/sharedStrings.xml") ?? "").matchAll(/<si(?:\s[^>]*)?>([\s\S]*?)<\/si>/g)].map((m) => textos(m[1]));
  const linhas: Celula[][] = [];
  for (const l of (arqs.get(folha) ?? "").matchAll(/<row(?:\s[^>]*)?>([\s\S]*?)<\/row>/g)) {
    const cels: Celula[] = [];
    let seguinte = 0;
    for (const c of l[1].matchAll(/<c((?:\s[^>]*?)?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
      const ref = /\sr="([A-Z]{1,3}\d+)"/.exec(c[1]), tipo = /\st="(\w+)"/.exec(c[1])?.[1];
      const i = ref ? coluna(ref[1]) : seguinte;
      seguinte = i + 1;
      if (i > 200 || c[2] === undefined) continue;
      const cru = /<v(?:\s[^>]*)?>([^<]*)<\/v>/.exec(c[2])?.[1];
      let valor: Celula = null;
      if (tipo === "inlineStr") valor = textos(c[2]);
      else if (cru === undefined) valor = null;
      else if (tipo === "s") valor = lista[Number(cru)] ?? null;
      else if (tipo === "str" || tipo === "d") valor = semXml(cru);
      else if (tipo === "e" || tipo === "b") valor = null;
      else valor = Number(cru);
      while (cels.length < i) cels.push(null);
      cels[i] = valor;
    }
    linhas.push(cels);
    if (linhas.length > LINHAS_MAX) throw new Error("linhas demais: baixe um período menor na B3");
  }
  return linhas;
}

const simples = (v: Celula) => String(v ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z]+/g, " ").trim();
/** O arquivo é brasileiro: como texto, "1.000" é mil, e não um (o `numero` do app aceita também o jeito americano). */
const valor = (v: Celula) => {
  if (typeof v === "number") return v;
  const t = String(v ?? "").replace(/R\$|\s/g, "");
  return numero(/^\d{1,3}(\.\d{3})+$/.test(t) ? t.replace(/\./g, "") : t);
};

/** "23/12/2026" ou o número de série do Excel → "2026-12-23"; o que não for data → null. */
export function dataDaB3(v: Celula): string | null {
  let d: Date;
  if (typeof v === "number") {
    if (!(v > 20_000 && v < 80_000)) return null;
    d = new Date(Date.UTC(1899, 11, 30) + Math.floor(v) * 86_400_000);
  } else {
    const m = /^(\d{2})\/(\d{2})\/(\d{4})/.exec(String(v ?? "").trim()) ?? null;
    const i = m ? null : /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v ?? "").trim());
    if (!m && !i) return null;
    const [a, mes, dia] = m ? [+m[3], +m[2], +m[1]] : [+i![1], +i![2], +i![3]];
    d = new Date(Date.UTC(a, mes - 1, dia));
    if (d.getUTCMonth() !== mes - 1 || d.getUTCDate() !== dia) return null;
  }
  return d.toISOString().slice(0, 10);
}

/** O código no app ("PETR4.SA") ou o motivo de não entrar. O fracionário (PETR4F) é o mesmo papel. */
export function codigoDaB3(codigo: string, mercado: string): { ticker: string } | { motivo: string } {
  if (/opca|exercicio/.test(mercado)) return { motivo: "opção" };
  if (/termo|futuro/.test(mercado)) return { motivo: "mercado a termo ou futuro" };
  const m = /^([A-Z][A-Z0-9]{3})(\d{1,2})F?$/.exec(codigo);
  if (!m) return { motivo: "código que o app não reconhece" };
  const n = Number(m[2]);
  if ([1, 2, 9, 10, 12, 13, 14, 15].includes(n)) return { motivo: "direito ou recibo de subscrição" };
  return { ticker: `${m[1]}${n}.SA` };
}

const NECESSARIAS = { data: "data do negocio", tipo: "tipo de movimentacao", codigo: "codigo de negociacao", quantidade: "quantidade", preco: "preco" } as const;

/**
 * As linhas do arquivo "Negociação" → operações novas. Baixar um período que se cruza com o já importado não duplica: cada negócio
 * ganha um código feito dos próprios dados e da ordem entre os iguais do mesmo dia.
 */
export function operacoesDaB3(linhas: Celula[][], existentes: Operacao[]): Importacao {
  let topo = -1;
  let onde: Record<keyof typeof NECESSARIAS, number> & { mercado: number } | null = null;
  for (let i = 0; i < Math.min(linhas.length, 30); i++) {
    const nomes = linhas[i].map(simples);
    const achadas = Object.fromEntries(Object.entries(NECESSARIAS).map(([k, n]) => [k, nomes.indexOf(n)])) as Record<keyof typeof NECESSARIAS, number>;
    if (Object.values(achadas).every((x) => x >= 0)) { topo = i; onde = { ...achadas, mercado: nomes.indexOf("mercado") }; break; }
  }
  if (!onde) throw new Error("não achei as colunas do arquivo de Negociação. Na Área do Investidor da B3, use Extratos → Negociação → baixar em Excel");
  const ja = new Set(existentes.map((o) => o.id));
  const vezes = new Map<string, number>();
  const novas: Operacao[] = [];
  const ignoradas: Ignorada[] = [];
  let repetidas = 0;
  linhas.slice(topo + 1).forEach((l, k) => {
    if (l.every((c) => c === null || String(c).trim() === "")) return;
    const linha = topo + k + 2, codigo = String(l[onde!.codigo] ?? "").trim().toUpperCase();
    const pular = (motivo: string) => { ignoradas.push({ linha, ativo: codigo.slice(0, 20) || "—", motivo }); };
    const tipo = simples(l[onde!.tipo]), data = dataDaB3(l[onde!.data]), quantidade = valor(l[onde!.quantidade]), preco = valor(l[onde!.preco]);
    if (!codigo && !tipo) return;                              // a linha de total, no fim
    const lado = tipo.startsWith("compra") ? "compra" : tipo.startsWith("venda") ? "venda" : null;
    if (!lado) return pular("nem compra nem venda");
    const c = codigoDaB3(codigo, onde!.mercado >= 0 ? simples(l[onde!.mercado]) : "");
    if ("motivo" in c) return pular(c.motivo);
    if (!data) return pular("data que não dá para ler");
    if (!(quantidade > 0) || !(preco > 0) || !Number.isFinite(quantidade * preco)) return pular("quantidade ou preço que não dá para ler");
    const base = `b3:${data}:${c.ticker}:${lado}:${quantidade}:${preco}`;
    const n = (vezes.get(base) ?? 0) + 1;
    vezes.set(base, n);
    const id = `${base}:${n}`;
    if (ja.has(id)) { repetidas++; return; }
    novas.push({ id, ticker: c.ticker, lado, data, quantidade, preco, custos: 0 });
  });
  // o arquivo não traz a hora: no mesmo dia, a compra vai antes, senão a venda parece maior do que a posição
  novas.sort((a, b) => a.data.localeCompare(b.data) || Number(a.lado === "venda") - Number(b.lado === "venda"));
  return { novas, repetidas, ignoradas };
}
