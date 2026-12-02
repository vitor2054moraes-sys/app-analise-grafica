// Possibilidade de short squeeze e de long squeeze: as condições de hoje, com cada componente à mostra.
// Nível com ícone + rótulo (nunca só a cor); a barra é uma cor só (sequencial: mais cheia = mais condição).
import { useSqueeze } from "../../api/cliente";
import type { LadoSqueeze } from "../../api/tipos";
import { Painel } from "../../componentes/base";
import { data as dataBr, num } from "../../util/formato";

const NIVEL = { baixa: "○ baixa", moderada: "◐ moderada", alta: "● alta" } as const;

function Lado({ titulo, explica, l }: { titulo: string; explica: string; l: LadoSqueeze }) {
  return (
    <div className="lado-squeeze">
      <h3>{titulo}</h3>
      <p className="apagado pequeno" style={{ margin: "0 0 8px" }}>{explica}</p>
      <div className="indice-squeeze">
        <strong className="num">{l.indice ?? "—"}</strong><span className="apagado">/100</span>
        {l.nivel && <span className="selo">{NIVEL[l.nivel]}</span>}
      </div>
      <div className="medidor" role="img" aria-label={`${titulo}: ${l.indice ?? "sem dado"} de 100`}>
        <i style={{ width: `${l.indice ?? 0}%` }} />
        <span style={{ left: "34%" }} /><span style={{ left: "67%" }} />
      </div>
      <p className="pequeno" style={{ margin: "6px 0 10px" }}>{l.leitura} · {l.cobertura}</p>
      <table className="dados">
        <thead><tr><th>Condição</th><th>Hoje</th><th>Pontos</th><th>Peso</th></tr></thead>
        <tbody>
          {l.componentes.map((c) => (
            <tr key={c.nome} title={c.explica}>
              <td style={{ whiteSpace: "normal" }}>{c.nome}<div className="apagado pequeno">{c.explica}</div></td>
              <td className="num" style={{ whiteSpace: "normal" }}>{c.valor}</td>
              <td className="num">{c.pontos == null ? "sem dado" : (
                <span className="barrinha" aria-label={`${num(c.pontos * 100, 0)} de 100`}><i style={{ width: `${c.pontos * 100}%` }} /></span>
              )}</td>
              <td className="num">{num(c.peso * 100, 0)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PainelSqueeze({ ticker }: { ticker: string }) {
  const q = useSqueeze(ticker);
  const d = q.data;
  const cripto = d?.tipo === "cripto";
  return (
    <Painel titulo="Possibilidade de squeeze — as condições de hoje"
            subtitulo={d ? `pregões fechados até ${dataBr(d.ultimo_fechamento)} · ${cripto ? `mercado futuro: ${d.dados.fonte ?? ""} ${d.dados.par ?? ""}` : `posição vendida de ${dataBr(d.dados.posicao_data)} (${d.dados.fonte_posicao ?? ""})`}` : "carregando…"}>
      {q.isLoading && <div className="carregando">Lendo as condições…</div>}
      {q.error && <div className="erro" role="alert">Não foi possível ler as condições de squeeze: {(q.error as Error).message}</div>}
      {d && (
        <>
          <div className="grade-paineis">
            <div className="col-6">
              <Lado titulo="Short squeeze (alta forçada)" l={d.short}
                    explica={cripto ? "Muitos vendidos alavancados + preço subindo → recompras forçadas empurram o preço para cima."
                      : "Muitas ações vendidas a descoberto + preço e volume subindo → os vendidos são forçados a recomprar."} />
            </div>
            <div className="col-6">
              <Lado titulo="Long squeeze (queda forçada)" l={d.long}
                    explica={cripto ? "Muitos comprados alavancados + preço virando → vendas forçadas (liquidações) em cascata."
                      : "Preço esticado e todo mundo comprado + preço virando → vendas em cascata."} />
            </div>
          </div>
          <div className="nota">{d.nota}{d.avisos.length ? ` Indisponível agora: ${d.avisos.join("; ")}.` : ""}</div>
        </>
      )}
    </Painel>
  );
}
