// Lateral do gráfico: depois que um evento acontece (balanço, dividendo, Fed, CPI, vencimento),
// o que aconteceu e o que interfere — mercado, setor, parte própria, histórico do evento, notícias.
import { useState } from "react";
import type { EventoPassado, FatorPosEvento, PosEvento } from "../../api/tipos";

export const SIGLA: Record<string, { letra: string; nome: string }> = {
  balanco: { letra: "B", nome: "Balanço" }, dividendo: { letra: "D", nome: "Dividendo" }, fomc: { letra: "F", nome: "Juros (Fed)" },
  cpi: { letra: "C", nome: "Inflação (CPI)" }, vencimento: { letra: "V", nome: "Vencimento" },
};

// peso usa forma + rótulo (nunca só a cor)
const PESO: Record<FatorPosEvento["peso"], { icone: string; nome: string; cor: string }> = {
  alto: { icone: "●", nome: "pesa muito", cor: "var(--tinta)" },
  medio: { icone: "◐", nome: "pesa", cor: "var(--tinta-2)" },
  baixo: { icone: "○", nome: "contexto", cor: "var(--apagado)" },
};

function Cartao({ e, aberto, alternar }: { e: EventoPassado; aberto: boolean; alternar: () => void }) {
  const s = SIGLA[e.tipo] ?? { letra: "•", nome: "Evento" };
  return (
    <article className={`cartao-pos${aberto ? " aberto" : ""}`}>
      <button type="button" className="cabeca-pos" aria-expanded={aberto} onClick={alternar}>
        <span className="sigla-evento" aria-hidden>{s.letra}</span>
        <span style={{ minWidth: 0 }}>
          <b>{e.titulo}</b>
          <small className="apagado"> · {e.data_br}{e.dias_desde === 0 ? " · hoje" : e.dias_desde === 1 ? " · ontem" : ` · há ${e.dias_desde} dias`}</small>
        </span>
        <span className="apagado" aria-hidden>{aberto ? "▾" : "▸"}</span>
      </button>
      {aberto && (
        <div className="corpo-pos">
          <h4>O que aconteceu</h4>
          <ul>{e.resumo.o_que_aconteceu.map((f, i) => <li key={i}>{f}</li>)}</ul>
          {e.resumo.o_que_interfere.length > 0 && (
            <>
              <h4>O que interfere</h4>
              <ul className="fatores">
                {e.resumo.o_que_interfere.map((f, i) => {
                  const p = PESO[f.peso];
                  return (
                    <li key={i}>
                      <span className="selo-peso" style={{ color: p.cor }} title={p.nome}><span aria-hidden>{p.icone}</span> {f.fator}</span>
                      <span className="sr-only"> ({p.nome})</span>
                      <div>{f.link && /^https?:\/\//i.test(f.link)  // feed externo: nada de javascript: ou data:
                        ? <a href={f.link} target="_blank" rel="noopener noreferrer">{f.texto}</a> : f.texto}</div>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
          {e.tipico && e.tipico.lista.length > 0 && (
            <details className="nota">
              <summary>Reações anteriores ({e.tipico.n})</summary>
              <table className="dados">
                <thead><tr><th>Pregão</th><th>No dia</th><th>Parte própria</th></tr></thead>
                <tbody>{e.tipico.lista.map((x) => (
                  <tr key={x.dia}><td className="num">{x.dia.slice(0, 10).split("-").reverse().join("/")}</td>
                    <td className={`num ${x.ret_dia >= 0 ? "var-pos" : "var-neg"}`}>{(x.ret_dia * 100).toLocaleString("pt-BR", { maximumFractionDigits: 1, signDisplay: "always" })}%</td>
                    <td className="num">{x.anormal == null ? "—" : `${(x.anormal * 100).toLocaleString("pt-BR", { maximumFractionDigits: 1, signDisplay: "always" })}%`}</td></tr>
                ))}</tbody>
              </table>
            </details>
          )}
          <div className="nota">{e.fonte}{e.resultado && "nota" in e.resultado && e.resultado.nota ? ` · ${e.resultado.nota}` : ""}</div>
        </div>
      )}
    </article>
  );
}

/** Só aparece quando houve evento nos últimos 30 dias (pedido do usuário: "após um evento ocorre"). */
export function LateralEventos({ d }: { d: PosEvento }) {
  const primeiro = d.eventos.find((e) => e.escopo === "ativo") ?? d.eventos[0];
  const [abertos, setAbertos] = useState<Set<string>>(() => new Set(primeiro ? [`${primeiro.data}${primeiro.titulo}`] : []));
  const alternar = (k: string) => setAbertos((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  return (
    <aside className="lateral-eventos" aria-label="Depois dos eventos dos últimos 30 dias">
      <h2>Depois do evento</h2>
      <p className="apagado pequeno">
        Últimos {d.janela_dias} dias · reação separada em mercado ({d.referencia}){d.setor_etf ? `, setor (${d.setor_etf})` : ""} e parte própria.
        Letras no gráfico marcam o pregão de reação.
      </p>
      {d.eventos.map((e) => {
        const k = `${e.data}${e.titulo}`;
        return <Cartao key={k} e={e} aberto={abertos.has(k)} alternar={() => alternar(k)} />;
      })}
      {d.avisos.length > 0 && <div className="nota">Indisponível agora: {d.avisos.join(", ")}</div>}
      <div className="nota">Descreve o que aconteceu; não é previsão nem recomendação.</div>
    </aside>
  );
}
