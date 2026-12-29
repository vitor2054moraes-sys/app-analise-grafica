// O que fica SÓ neste navegador (localStorage) e é da pessoa logada (29/12/2026, revisão da LGPD).
// As posições (quantidade e preço pago), a carteira simulada, as escolhas do relatório e o capital da gestão de risco nunca
// vão para o servidor. Por isso, "Excluir minha conta" também os apaga daqui: sem isso, ficariam no navegador depois da conta.
// As chaves moram aqui, num lugar só, para a tela que grava e a exclusão que apaga não discordarem.

export const chavePosicoes = (cid: string) => `analisegrafica-posicoes-v1:${cid}`;
export const chaveSimulada = (cid: string) => `analisegrafica-simulada-v1:${cid}`;
export const chaveRelatorio = (cid: string) => `analisegrafica-relatorio-${cid}`;
export const CHAVE_GESTAO_RISCO = "analisegrafica-gestao-risco";

/** As chaves a apagar quando a conta sai. O tema, o idioma e o ajuste do IFR ficam: são do navegador, não da pessoa. */
export function chavesDaConta(cids: readonly string[]): string[] {
  return [...cids.flatMap((c) => [chavePosicoes(c), chaveSimulada(c), chaveRelatorio(c)]), CHAVE_GESTAO_RISCO];
}

export function esquecerNoNavegador(cids: readonly string[]): void {
  try { for (const k of chavesDaConta(cids)) localStorage.removeItem(k); } catch { /* armazenamento indisponível */ }
}
