// Sessão 37 (pedido do usuário: "um botão próximo do tema para alterar a língua para inglês também"): idioma da TELA,
// por etapas. A chave é o PRÓPRIO texto em português — `t("Carteiras")` —, então o código continua legível e o que ainda
// não tem tradução sai em português, sem quebrar nada. O dicionário fica em `idioma_en.ts`; o teste
// `testes/idioma.test.mjs` confere que todo texto marcado com t() ou tt() tem a versão em inglês.
// Os textos que o SERVIDOR escreve (notas, explicações das análises) continuam em português nesta etapa.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { EN } from "./idioma_en";

export type Idioma = "pt" | "en";
const CHAVE = "analisegrafica-idioma";

function lerIdioma(): Idioma {
  try { return localStorage.getItem(CHAVE) === "en" ? "en" : "pt"; } catch { return "pt"; }
}

type Variaveis = Record<string, string | number | null | undefined>;

/** Tradução de um texto fora de componente (ex.: o título da aba do navegador). `{nome}` vira `vars.nome`. */
export function traduzir(idioma: Idioma, pt: string, vars?: Variaveis): string {
  const s = idioma === "en" ? (EN[pt] ?? pt) : pt;
  return vars ? s.replace(/\{(\w+)\}/g, (m, k: string) => (vars[k] == null ? m : String(vars[k]))) : s;
}

/** Marca um texto de uma LISTA de dados para tradução sem traduzir agora (como o N_ do gettext): o teste acha a
 *  marca, e a tela traduz com t() na hora de mostrar. */
export const tt = (s: string) => s;

type Contexto = { idioma: Idioma; setIdioma: (i: Idioma) => void; t: (pt: string, vars?: Variaveis) => string };
/** O tipo do t() para funções que montam texto fora de componente (recebem o t de quem chama). */
export type Traduzir = Contexto["t"];
const Ctx = createContext<Contexto>({ idioma: "pt", setIdioma: () => {}, t: (pt, vars) => traduzir("pt", pt, vars) });

export function ProvedorIdioma({ children }: { children: ReactNode }) {
  const [idioma, setIdioma] = useState<Idioma>(lerIdioma);
  useEffect(() => {
    document.documentElement.lang = idioma === "en" ? "en" : "pt-BR";   // leitor de tela e hifenização acompanham
    try { localStorage.setItem(CHAVE, idioma); } catch { /* armazenamento indisponível */ }
  }, [idioma]);
  const t = useCallback((pt: string, vars?: Variaveis) => traduzir(idioma, pt, vars), [idioma]);
  const valor = useMemo(() => ({ idioma, setIdioma, t }), [idioma, t]);
  return <Ctx.Provider value={valor}>{children}</Ctx.Provider>;
}

export const useIdioma = () => useContext(Ctx);
