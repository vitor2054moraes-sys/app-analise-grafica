// Ao clicar num tipo do topo (Ações, Criptos, REITs, ETFs, Renda fixa): os maiores ativos daquele tipo.
import { useCategoria } from "../../api/cliente";
import type { Cotacao, TipoAtivo } from "../../api/tipos";
import { dinheiro, pct, sinalClasse, moedaDe, precoEm, rotuloTicker } from "../../util/formato";
import { NOME_TIPO } from "./CampoBusca";

/** Minigráfico dos últimos 60 fechamentos (uma série, sem eixo: a tabela ao lado traz os números). */
export function Minigrafico({ serie, rotulo }: { serie?: number[]; rotulo: string }) {
  if (!serie || serie.length < 2) return null;
  const lo = Math.min(...serie), hi = Math.max(...serie), W = 80, H = 22;
  const pts = serie.map((v, i) => `${((i / (serie.length - 1)) * W).toFixed(1)},${(H - 2 - ((v - lo) / (hi - lo || 1)) * (H - 4)).toFixed(1)}`);
  return (
    <svg width={W} height={H} role="img" aria-label={rotulo} className="minigrafico">
      <polyline points={pts.join(" ")} fill="none" stroke="var(--tinta-2)" strokeWidth={1.5} strokeLinejoin="round" />
    </svg>
  );
}

export function Variacao({ x, casas = 1 }: { x: Cotacao["dia"] | null }  & { casas?: number }) {
  if (x == null) return <span className="apagado">—</span>;
  return <span className={sinalClasse(x)}>{x > 0 ? "▲" : x < 0 ? "▼" : ""} {pct(Math.abs(x), casas)}</span>;
}

export function PainelTipo({ tipo, abrir, fechar }: { tipo: TipoAtivo; abrir: (t: string) => void; fechar: () => void }) {
  const q = useCategoria(tipo);
  return (
    <section className="painel-tipo" aria-label={`Maiores ativos: ${NOME_TIPO[tipo]}`}>
      <header>
        <h2>Maiores — {NOME_TIPO[tipo]}</h2>
        <span className="apagado pequeno">{q.data ? `por ${q.data.fonte} · a busca acima agora mostra só ${tipo === "b3" ? "ativos da B3" : tipo === "moedas" ? "câmbio" : NOME_TIPO[tipo].toLowerCase()}` : "carregando…"}</span>
        <button type="button" className="botao fantasma pequeno" onClick={fechar} style={{ marginLeft: "auto" }}>Fechar ✕</button>
      </header>
      {q.error && <div className="erro" role="alert">Não foi possível carregar a lista: {(q.error as Error).message}</div>}
      <div className="grade-tipo">
        {(q.data?.itens ?? []).map((i, k) => (
          <button key={i.ticker} type="button" className="cartao-ativo" onClick={() => abrir(i.ticker)} title={`Abrir ${i.ticker}`}>
            <span className="pos apagado num">{k + 1}</span>
            <span className="ident"><b>{rotuloTicker(i.ticker)}</b><small className="apagado">{i.nome}{i.subtipo ? ` · ${i.subtipo}` : ""}</small></span>
            <span className="valores num">
              <span>{precoEm(i.ticker, i.preco)}</span>
              <small><Variacao x={i.dia} /> {i.valor_mercado ? <span className="apagado">· {dinheiro(i.valor_mercado, false, moedaDe(i.ticker))}</span> : null}</small>
            </span>
            <Minigrafico serie={i.serie} rotulo={`${i.ticker}: últimos 60 pregões`} />
          </button>
        ))}
      </div>
    </section>
  );
}
