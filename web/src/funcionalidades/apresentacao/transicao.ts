// A troca da apresentação para a entrada (sessão 44). Fica fora de Apresentacao.tsx para o App importar só isto no pacote
// principal: a apresentação inteira (componente, CSS, fontes, o mar) vem num pacote à parte (sessão 45).
import { flushSync } from "react-dom";

type DocumentoComTransicao = Document & { startViewTransition?: (atualizar: () => void) => { finished: Promise<unknown> } };

/** Troca de tela com View Transition (a apresentação sobe e some, a entrada chega); sem suporte ou com movimento
 *  reduzido, troca direto. `flushSync` faz o React pintar a tela nova dentro da transição. */
export function trocarComTransicao(atualizar: () => void) {
  const trocar = () => { flushSync(atualizar); window.scrollTo(0, 0); };
  const doc = document as DocumentoComTransicao;
  const reduzido = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (typeof doc.startViewTransition !== "function" || reduzido) { trocar(); return; }
  const raiz = document.documentElement;
  raiz.classList.add("ap-saindo");
  doc.startViewTransition(trocar).finished.finally(() => raiz.classList.remove("ap-saindo")).catch(() => { /* a troca já aconteceu */ });
}
