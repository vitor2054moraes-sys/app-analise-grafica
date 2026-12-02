import type { Lado, SpecSetup, VereditoSetup } from "../../api/tipos";
import { num } from "../../util/formato";

// status sempre com ícone + rótulo (regra dataviz: nunca só a cor)
const VEREDITO: Record<VereditoSetup, { icone: string; nome: string; cor: string; classe: string }> = {
  vantagem: { icone: "✓", nome: "vantagem", cor: "var(--bom)", classe: "veredito-ok" },
  sem_vantagem: { icone: "—", nome: "sem vantagem", cor: "var(--eixo)", classe: "" },
  poucas: { icone: "?", nome: "poucas operações", cor: "var(--alerta)", classe: "veredito-alerta" },
};

export const TITULO_VEREDITO: Record<VereditoSetup, string> = {
  vantagem: "Vantagem sobre o acaso",
  sem_vantagem: "Sem vantagem estatística",
  poucas: "Poucas operações para confiar",
};

export const classeVeredito = (v: VereditoSetup) => VEREDITO[v].classe;

export function SeloVeredito({ v }: { v: VereditoSetup }) {
  const x = VEREDITO[v];
  return (
    <span className="selo-status" style={{ ["--cor" as string]: x.cor }}>
      <span aria-hidden>{x.icone}</span> {x.nome}
    </span>
  );
}

export const ROTULO_LADO: Record<Lado, string> = { compra: "Compra", venda: "Venda" };

export function SeloLado({ lado }: { lado: Lado }) {
  return <span className={`selo ${lado === "compra" ? "var-pos" : "var-neg"}`}>{lado === "compra" ? "▲" : "▼"} {ROTULO_LADO[lado]}</span>;
}

/** A regra do setup em português, linha a linha (o que o motor executa de fato). */
export function descreverSpec(s: SpecSetup): string[] {
  const linhas = [`Sinal (no fechamento): ${s.condicoes.join(" E ")}`];
  const e = s.entrada ?? { tipo: "abertura" };
  if (e.tipo === "abertura") linhas.push("Entrada: na abertura do candle seguinte");
  else {
    linhas.push(`Entrada: ordem ${e.tipo === "stop" ? "stop (rompimento)" : "limite"} em ${e.nivel}` +
      `${e.validade && e.validade > 1 ? `, válida por ${e.validade} candles` : ", válida no candle seguinte"}` +
      `${e.manter?.length ? `; reposiciona enquanto ${e.manter.join(" E ")}` : ""}`);
  }
  const st = s.stop;
  if (st) {
    linhas.push(`Stop: ${st.tipo === "nivel" ? `${st.nivel} do candle de sinal${st.movel ? " (móvel: acompanha a cada candle)" : ""}`
      : st.tipo === "atr" ? `${num(st.mult, 1)} ATR(${st.n}) abaixo da entrada` : `${num(st.valor, 1)}% abaixo da entrada`}`);
  }
  const al = s.alvo;
  if (al) {
    const texto = al.tipo === "nivel" ? `${al.nivel} (recalculado a cada candle)`
      : al.tipo === "pct" ? `${num(al.valor, 1)}% acima da entrada`
      : al.tipo === "r" ? `${num(al.mult, 1)}× o risco` : `${num(al.mult * 100, 0)}% da amplitude do candle de sinal`;
    linhas.push(`Alvo: ${texto}`);
  }
  if (s.saida?.length) linhas.push(`Saída por sinal: ${s.saida.join(" OU ")} (na abertura seguinte)`);
  if (s.max_barras) linhas.push(`Tempo máximo: ${s.max_barras} candles`);
  return linhas;
}
