// Cripto ao vivo (sessão 13): livro da Hyperliquid em faixas, paredes (firmes ou retiradas), vácuos, liquidações REAIS
// (OKX), RSI em 4 tempos com projeção e a frequência REAL de toque. Princípio na tela: mede e conta, não prevê direção.
// Regras dataviz: compra = azul, venda = vermelho; liquidações reais em laranja num painel PRÓPRIO (sem eixo duplo);
// status sempre com ícone + rótulo; tabela para o gráfico; dica ao passar o mouse.
import { useEffect, useMemo, useState } from "react";
import { useCriptoEventos, useCriptoLista, useCriptoPainel } from "../../api/cliente";
import type { CardCripto, EventoLivro, FaixaLivro, PainelCripto, ParedeVivo, RsiProjetado, RsiTempo } from "../../api/tipos";
import { Chips, Estado, Painel, useAlternarTabela, useDica } from "../../componentes/base";
import { useLargura } from "../../componentes/graficos";
import { dinheiro, pct } from "../../util/formato";
import { PainelLivroTempo } from "./PainelLivroTempo";

const NOME_TEMPO: Record<string, string> = { "1w": "1 sem", "1d": "1 dia", "4h": "4 h", "15m": "15 min" };
const NOME_HORIZONTE: Record<string, string> = { "1": "1 h", "4": "4 h", "24": "24 h", "168": "1 sem" };
// zona do RSI: ▀ topo / ▄ fundo da faixa — os mesmos da aba RSI (▲/▼ ficam para direção; revisão ECC, 3.9)
const ICONE_LEITURA: Record<string, string> = { sobrevenda: "▄", sobrecompra: "▀", neutro: "●", "sem dado": "?" };
type Modo = "essencial" | "completo";

const px = (x: number | null | undefined) =>
  x == null || !Number.isFinite(x) ? "—" : x.toLocaleString("pt-BR", { maximumSignificantDigits: 6 });
const hora = (ms: number | null | undefined, seg = false) =>
  ms == null ? "—" : new Date(ms).toLocaleTimeString("pt-BR", { timeZone: "America/Sao_Paulo", hour: "2-digit", minute: "2-digit", ...(seg ? { second: "2-digit" } : {}) });
const varTexto = (v: number | null | undefined) => (v == null ? "—" : `${v > 0 ? "▲" : v < 0 ? "▼" : ""} ${pct(v, 2, true)}`);
const classeVar = (v: number | null | undefined) => (v == null || v === 0 ? "" : v > 0 ? "var-pos" : "var-neg");
const rsiTxt = (r: number | null | undefined) => (r == null ? "—" : r.toLocaleString("pt-BR", { maximumFractionDigits: 1 }));

function ler<T>(chave: string, padrao: T): T {
  try { const x = localStorage.getItem(chave); return x == null ? padrao : (JSON.parse(x) as T); } catch { return padrao; }
}
function guardar(chave: string, valor: unknown) {
  try { localStorage.setItem(chave, JSON.stringify(valor)); } catch { /* sem armazenamento: só não lembra */ }
}

// ------------------------------------------------------------------ grade de moedas
function Card({ c, ativo, escolher }: { c: CardCripto; ativo: boolean; escolher: () => void }) {
  return (
    <button type="button" className={`card-cripto${c.alerta ? " alerta" : ""}`} aria-pressed={ativo} onClick={escolher}
            title={c.erro ?? `${c.moeda}: abrir o painel`}>
      <span className="topo-card"><b>{c.moeda}</b>{c.alerta && <span className="selo-alerta">⚠ parede retirada</span>}</span>
      {c.erro ? <small className="apagado">{c.erro}</small> : <>
        <span className="num">{px(c.preco)}</span>
        <small className={`num ${classeVar(c.variacao_24h)}`}>{varTexto(c.variacao_24h)} <span className="apagado">24 h</span></small>
        <small className="apagado">RSI 15 min {rsiTxt(c.rsi_15m)} {c.rsi_15m_leitura && c.rsi_15m_leitura !== "neutro" ? `${ICONE_LEITURA[c.rsi_15m_leitura]} ${c.rsi_15m_leitura}` : ""}</small>
      </>}
    </button>
  );
}

// ------------------------------------------------------------------ RSI em quatro tempos
function CartaoRsi({ r }: { r: RsiTempo }) {
  const [lo, hi] = r.zona;
  const v = r.rsi ?? 50;
  return (
    <div className="cartao-rsi">
      <span className="apagado pequeno">RSI {NOME_TEMPO[r.tempo]}</span>
      <strong className="num">{rsiTxt(r.rsi)} <span className="pequeno apagado">{r.seta}</span></strong>
      <div className="barra-rsi" aria-hidden>
        <i style={{ left: `${lo}%` }} /><i style={{ left: `${hi}%` }} />
        <b style={{ left: `${Math.max(0, Math.min(100, v))}%` }} />
      </div>
      <small className={`leitura-rsi ${r.leitura}`}>{ICONE_LEITURA[r.leitura]} {r.leitura} <span className="apagado">({lo}/{hi})</span></small>
    </div>
  );
}

function Projetado({ p }: { p: RsiProjetado }) {
  return (
    <span className="pequeno">
      {Object.entries(p).map(([t, x], i) => (
        <span key={t} className={x.leitura !== "neutro" ? `leitura-rsi ${x.leitura}` : ""}>
          {i ? " · " : ""}{NOME_TEMPO[t]} {rsiTxt(x.rsi)}{x.leitura !== "neutro" ? ` ${ICONE_LEITURA[x.leitura]} ${x.leitura}` : ""}
        </span>
      ))}
    </span>
  );
}

// ------------------------------------------------------------------ histograma do livro (SVG: ~40 faixas)
function Dica({ f, p, modo }: { f: FaixaLivro; p: PainelCripto; modo: Modo }) {
  const t24 = f.toque["24"];
  return (
    <>
      <b>{px(f.min)}–{px(f.max)} · {pct(f.dist_pct, 2, true)} do preço</b>
      Livro: compra {dinheiro(f.compra_usd)} · venda {dinheiro(f.venda_usd)}
      {f.agregado && <span className="apagado"> (livro agregado)</span>}
      {(!f.lido_compra && f.max <= p.preco) || (!f.lido_venda && f.min >= p.preco) ? <><br /><i>sem leitura: o livro não chega aqui</i></> : null}<br />
      {modo === "completo" && f.acumulado_usd != null && <>Acumulado do preço até aqui: {dinheiro(f.acumulado_usd)}<br /></>}
      {modo === "completo" && (f.liq_long_usd > 0 || f.liq_short_usd > 0) &&
        <>Liquidações reais (OKX): compradas {dinheiro(f.liq_long_usd)} · vendidas {dinheiro(f.liq_short_usd)}<br /></>}
      {modo === "essencial"
        ? <>Chance real de chegar aqui em 24 h: <strong>{t24?.frequencia == null ? "—" : pct(t24.frequencia, 0)}</strong>{t24?.poucos ? " (poucos casos)" : ""}</>
        : <>Chance REAL de chegar aqui: {Object.entries(f.toque).map(([h, c], i) => (
            <span key={h}>{i ? " · " : ""}{NOME_HORIZONTE[h]} <strong>{c.frequencia == null ? "—" : pct(c.frequencia, 0)}</strong>{c.poucos ? "*" : ""}</span>))}
          <br /><span className="apagado">modelo de caminho aleatório (só para comparar): {Object.entries(f.toque).map(([h, c], i) =>
            `${i ? " · " : ""}${NOME_HORIZONTE[h]} ${c.modelo == null ? "—" : pct(c.modelo, 0)}`).join("")}{Object.values(f.toque).some((c) => c.poucos) ? " · * poucos casos" : ""}</span>
          <br />RSI se o preço for a {px(f.centro)}: <Projetado p={f.rsi_projetado} /></>}
    </>
  );
}

function Histograma({ p, modo }: { p: PainelCripto; modo: Modo }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const { mostrar, esconder } = useDica();
  useEffect(() => esconder, [esconder]);  // ao trocar para a tabela, a dica não fica presa na tela
  const fx = p.faixas;
  const H = 230, HL = 46, ESP = 22, base = 10 + H;
  const w = largura / Math.max(1, fx.length);
  const max = Math.max(1, ...fx.map((f) => Math.max(f.compra_usd, f.venda_usd)));
  const maxL = Math.max(1, ...fx.map((f) => f.liq_long_usd + f.liq_short_usd));
  const x0 = fx.length ? fx[0].min : 0, x1 = fx.length ? fx[fx.length - 1].max : 1;
  const X = (preco: number) => ((preco - x0) / (x1 - x0)) * largura;
  const apoio = p.paredes.apoio[0], venda = p.paredes.venda[0];
  const marcas = fx.filter((_, i) => i % Math.max(1, Math.round(fx.length / 7)) === 0);
  return (
    <div ref={ref} className="hist-livro">
      <svg width={largura} height={base + ESP + HL + 18} role="img"
           aria-label={`Livro de ${p.moeda} em faixas de ${px(p.passo)}: compra em azul abaixo do preço, venda em vermelho acima; liquidações reais em laranja embaixo`}>
        <defs>
          <pattern id="hachura" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="var(--eixo)" strokeWidth="2" />
          </pattern>
        </defs>
        {p.vacuos.map((v, i) => (
          <g key={i}>
            <rect x={X(v.min)} y={10} width={Math.max(2, X(v.max) - X(v.min))} height={H} fill="url(#hachura)" opacity={0.7} />
            <text x={(X(v.min) + X(v.max)) / 2} y={22} textAnchor="middle" className="mapa-var">↔ vácuo</text>
          </g>
        ))}
        {fx.map((f, i) => {
          const xa = i * w;
          const sem = (f.max <= p.preco && !f.lido_compra) || (f.min >= p.preco && !f.lido_venda);
          const meio = f.min < p.preco && f.max > p.preco;
          const hc = (f.compra_usd / max) * (H - 16), hv = (f.venda_usd / max) * (H - 16);
          const hl = ((f.liq_long_usd + f.liq_short_usd) / maxL) * (HL - 4);
          const ehApoio = apoio && f.min === apoio.min, ehVenda = venda && f.min === venda.min;
          return (
            <g key={f.min} onMouseMove={(e) => mostrar(e, <Dica f={f} p={p} modo={modo} />)} onMouseLeave={esconder}>
              <rect x={xa} y={10} width={w} height={H + ESP + HL} fill="transparent" />
              {sem && <line x1={xa + 1} x2={xa + w - 1} y1={base - 1} y2={base - 1} stroke="var(--eixo)" strokeDasharray="2 2" />}
              {f.compra_usd > 0 && <rect x={xa + 1} y={base - hc} width={Math.max(1, (meio ? w / 2 : w) - 2)} height={hc} rx={2}
                                         fill="var(--compra)" opacity={f.agregado ? 0.5 : 0.9} />}
              {f.venda_usd > 0 && <rect x={xa + (meio ? w / 2 : 0) + 1} y={base - hv} width={Math.max(1, (meio ? w / 2 : w) - 2)} height={hv}
                                        rx={2} fill="var(--venda)" opacity={f.agregado ? 0.5 : 0.9} />}
              {(ehApoio || ehVenda) && <rect x={xa} y={base - Math.max(hc, hv) - 3} width={w} height={Math.max(hc, hv) + 3} fill="none"
                                             stroke="var(--tinta)" strokeWidth={1.5} rx={3} />}
              {(ehApoio || ehVenda) && <text x={xa + w / 2} y={base - Math.max(hc, hv) - 7} textAnchor="middle" className="mapa-var">
                {ehApoio ? "apoio" : "venda"}</text>}
              {hl > 0 && <rect x={xa + 1} y={base + ESP + (HL - 4 - hl)} width={Math.max(1, w - 2)} height={hl} rx={2} fill="var(--serio)" />}
            </g>
          );
        })}
        <line x1={X(p.preco)} x2={X(p.preco)} y1={6} y2={base + ESP + HL} stroke="var(--tinta)" strokeDasharray="4 3" />
        <text x={X(p.preco) + 4} y={base + 14} className="mapa-var">agora {px(p.preco)}</text>
        <line x1={0} x2={largura} y1={base} y2={base} stroke="var(--eixo)" />
        <text x={0} y={base + ESP - 6} className="mapa-var">liquidações reais (OKX) por faixa</text>
        <line x1={0} x2={largura} y1={base + ESP + HL - 4} y2={base + ESP + HL - 4} stroke="var(--eixo)" />
        {marcas.map((f, i) => <text key={f.min} x={X(f.min)} y={base + ESP + HL + 12} className="mapa-var"
                                    textAnchor={i === 0 ? "start" : i === marcas.length - 1 ? "end" : "middle"}>{px(f.min)}</text>)}
      </svg>
      <p className="pequeno apagado legenda-livro">
        <span className="ponto" style={{ background: "var(--compra)" }} /> ordens de compra
        <span className="ponto" style={{ background: "var(--venda)" }} /> ordens de venda
        <span className="ponto" style={{ background: "var(--serio)" }} /> liquidações reais
        · mais claro = livro agregado · tracejado no chão = sem leitura · hachurado = vácuo · faixas de {px(p.passo)}
      </p>
    </div>
  );
}

function TabelaFaixas({ p }: { p: PainelCripto }) {
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr><th>Faixa</th><th>Do preço</th><th>Compra</th><th>Venda</th><th>Acumulado</th><th>Liq. compradas</th><th>Liq. vendidas</th><th>Chance real 24 h</th><th>Modelo 24 h</th></tr></thead>
        <tbody>
          {[...p.faixas].reverse().map((f) => (
            <tr key={f.min}>
              <td className="num">{px(f.min)}–{px(f.max)}{f.agregado ? " ·ag" : ""}</td>
              <td className="num">{pct(f.dist_pct, 2, true)}</td>
              <td className="num">{dinheiro(f.compra_usd)}</td><td className="num">{dinheiro(f.venda_usd)}</td>
              <td className="num">{dinheiro(f.acumulado_usd)}</td>
              <td className="num">{dinheiro(f.liq_long_usd)}</td><td className="num">{dinheiro(f.liq_short_usd)}</td>
              <td className="num">{f.toque["24"]?.frequencia == null ? "—" : pct(f.toque["24"].frequencia, 0)}{f.toque["24"]?.poucos ? "*" : ""}</td>
              <td className="num apagado">{f.toque["24"]?.modelo == null ? "—" : pct(f.toque["24"].modelo, 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ------------------------------------------------------------------ paredes
const FIRMEZA: Record<string, string> = { firme: "● firme", "instável": "◐ instável", medindo: "⏳ medindo" };

function CartaoParede({ w, lado, p, modo, retirada, fechar }: {
  w?: ParedeVivo; lado: "apoio" | "venda"; p: PainelCripto; modo: Modo; retirada?: EventoLivro; fechar: () => void;
}) {
  if (retirada) {
    return (
      <div className="cartao-parede aviso" role="alert">
        <header><b>⚠ Tiraram {lado === "apoio" ? "o apoio" : "a parede de venda"}</b>
          <button type="button" className="botao fantasma pequeno" onClick={fechar} aria-label="Dispensar aviso">✕</button></header>
        <p className="pequeno">Às {hora(retirada.ts)}: {px(retirada.faixa_min)}–{px(retirada.faixa_max)} caiu de {dinheiro(retirada.usd_antes)} para{" "}
          {dinheiro(retirada.usd_depois)}. {retirada.detalhe}.</p>
        <p className="pequeno apagado">Parede pode sumir a qualquer momento — conta, não previsão.</p>
      </div>
    );
  }
  if (!w) return <div className="cartao-parede"><b>{lado === "apoio" ? "Apoio comprador" : "Parede de venda"}</b><p className="apagado pequeno">Sem parede lida.</p></div>;
  const f = p.faixas.find((x) => x.min === w.min);
  const t = f?.toque;
  return (
    <div className={`cartao-parede ${lado}`}>
      <header><b>{lado === "apoio" ? "Apoio comprador" : "Parede de venda"}</b>
        <span className={`estado-firmeza ${w.firmeza.estado}`}>{FIRMEZA[w.firmeza.estado]}
          {w.firmeza.estado === "medindo" ? ` (${w.firmeza.minutos.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} de 5 min)` :
            w.firmeza.presenca != null ? ` (${pct(w.firmeza.presenca, 0)} das fotos)` : ""}</span></header>
      <p><b className="num">{px(w.min)}–{px(w.max)}</b> · {dinheiro(w.usd)} · {pct(w.dist_pct, 2, true)} do preço{w.agregado ? " · livro agregado" : ""}
        {w.fracao_lado != null && <span className="apagado"> · {pct(w.fracao_lado, 0)} de toda a {lado === "apoio" ? "compra" : "venda"} lida</span>}</p>
      {t && <p className="pequeno">Chance real de chegar lá: {modo === "essencial"
        ? <>24 h <b>{t["24"]?.frequencia == null ? "—" : pct(t["24"].frequencia, 0)}</b></>
        : Object.entries(t).map(([h, c], i) => <span key={h}>{i ? " · " : ""}{NOME_HORIZONTE[h]} <b>{c.frequencia == null ? "—" : pct(c.frequencia, 0)}</b>{c.poucos ? "*" : ""}</span>)}</p>}
      {modo === "completo" && <p className="pequeno">RSI se o preço for a {px(lado === "apoio" ? w.min : w.max)}: <Projetado p={w.rsi_projetado} /></p>}
      <p className="pequeno apagado">conta, não previsão</p>
    </div>
  );
}

// ------------------------------------------------------------------ painel de uma moeda
function PainelMoeda({ moeda, modo }: { moeda: string; modo: Modo }) {
  const q = useCriptoPainel(moeda);
  const [tabela, botaoTabela] = useAlternarTabela();
  const [dispensados, setDispensados] = useState<number[]>([]);
  const atual = q.data?.moeda === moeda ? q.data : undefined;
  const estado = { isLoading: q.isLoading || (!!q.data && !atual), error: q.error, data: atual };
  return (
    <Estado q={estado} carregando={`Lendo o livro de ${moeda} e baixando o histórico (a primeira vez leva uns segundos)…`}>
      {(p) => {
        const recente = (lado: string) => p.eventos.find((e) => e.lado === lado && (e.tipo === "apoio_retirado" || e.tipo === "venda_retirada")
          && p.lido_em - e.ts < 15 * 60_000 && !dispensados.includes(e.id));
        const ap = p.paredes.apoio[0], vd = p.paredes.venda[0];
        const retApoio = recente("compra"), retVenda = recente("venda");
        return (
          <div className="painel-cripto">
            <div className="linha-topo-cripto">
              <span><b>{p.moeda}</b> <span className="num">{px(p.preco)}</span> <span className={`num ${classeVar(p.variacao_24h)}`}>{varTexto(p.variacao_24h)} 24 h</span></span>
              <span className="pequeno apagado">financiamento {pct(p.funding_h, 4, true)}/h · contratos em aberto {dinheiro(p.oi_usd)} · volume 24 h {dinheiro(p.volume_24h)}
                · lido às {hora(p.lido_em, true)}{" "}
                <span title={p.coleta.livro === "canal"
                  ? "Livro e negócios chegam pelo canal ao vivo (WebSocket): a retirada de parede é medida pelos negócios."
                  : "Livro lido por consulta a cada 12 s; a retirada de parede é medida pelas velas de 1 min."}>
                  · {p.coleta.livro === "canal" ? "● ao vivo" : "○ por consulta"}</span></span>
            </div>
            <div className="grade-rsi">{p.rsi.map((r) => <CartaoRsi key={r.tempo} r={r} />)}</div>
            <div className="linha-paredes">
              <span className="apoio">apoio comprador {ap ? <b className="num">{px(ap.min)}</b> : "—"} · {dinheiro(ap?.usd)}
                {retApoio && <span className="selo-alerta"> ✕ apoio retirado {hora(retApoio.ts)}</span>}</span>
              <span>agora <b className="num">{px(p.preco)}</b></span>
              <span className="venda">parede de venda {vd ? <b className="num">{px(vd.max)}</b> : "—"} · {dinheiro(vd?.usd)}
                {retVenda && <span className="selo-alerta"> ✕ venda retirada {hora(retVenda.ts)}</span>}</span>
            </div>
            <div className="duas-colunas">
              <div>
                <div className="acoes-hist">{botaoTabela}</div>
                {tabela ? <TabelaFaixas p={p} /> : <Histograma p={p} modo={modo} />}
              </div>
              <div className="coluna-lateral">
                <CartaoParede w={ap} lado="apoio" p={p} modo={modo} retirada={retApoio} fechar={() => retApoio && setDispensados((d) => [...d, retApoio.id])} />
                <CartaoParede w={vd} lado="venda" p={p} modo={modo} retirada={retVenda} fechar={() => retVenda && setDispensados((d) => [...d, retVenda.id])} />
                {p.vacuos.length > 0 && <div className="cartao-parede"><b>Vácuos no livro</b>
                  <ul className="pequeno">{p.vacuos.map((v, i) => <li key={i}>⚠ {v.texto}</li>)}</ul></div>}
                <div className="cartao-parede">
                  <b>Liquidações reais (OKX)</b>
                  <p className="pequeno">{p.liquidacoes.desde ? `desde ${hora(p.liquidacoes.desde)}` : "nenhuma lida ainda"}: compradas (long) {dinheiro(p.liquidacoes.long_24h)} ·
                    vendidas (short) {dinheiro(p.liquidacoes.short_24h)}; na última hora {dinheiro(p.liquidacoes.long_1h)} / {dinheiro(p.liquidacoes.short_1h)}</p>
                  <p className="pequeno apagado">Uma corretora só: o mercado todo liquida mais. Vai acumulando enquanto o app está aberto.</p>
                </div>
                {modo === "completo" && p.eventos.length > 0 && <div className="cartao-parede"><b>Livro nas últimas 24 h</b>
                  <ul className="pequeno">{p.eventos.slice(0, 8).map((e) => (
                    <li key={e.id} title={e.detalhe}>{hora(e.ts)} · {ROTULO_EVENTO[e.tipo] ?? e.tipo}{" "}
                      {px(e.faixa_min)}–{px(e.faixa_max)} ({dinheiro(e.usd_antes)} → {dinheiro(e.usd_depois)})</li>))}</ul></div>}
              </div>
            </div>
            {modo === "completo" && <p className="nota">Chance REAL de toque = em quantas vezes, nesta moeda e com volatilidade parecida com a de agora
              (±30%), o preço chegou àquela distância dentro do horizonte (velas de 1 h de {p.toque_info.historico_1h[0].slice(0, 10)} a hoje; 1 semana
              pelas velas de 4 h). "*" = menos de {p.toque_info.min_efetivo} casos independentes. O modelo de caminho aleatório aparece só para
              comparar: ele costuma subestimar movimentos grandes. RSI projetado = o mesmo cálculo de Wilder com a vela de agora fechando no nível.</p>}
            {Object.keys(p.coleta.erros).length > 0 && <p className="erro pequeno">Leitura com falha: {Object.values(p.coleta.erros).join(" · ")}</p>}
            <p className="pequeno apagado rodape-cripto">{p.rodape}</p>
          </div>
        );
      }}
    </Estado>
  );
}

// ------------------------------------------------------------------ alertas
const NOME_EVENTO: Record<string, string> = {
  apoio_retirado: "apoio retirado", venda_retirada: "parede de venda retirada", parede_sumiu: "parede sumiu",
  parede_consumida: "parede consumida por negócios",
};
// lista do painel: ⚠ = retirada (cancelada, sem negócio); ● = gasta por negócios; ◌ = não dá para separar
const ROTULO_EVENTO: Record<string, string> = {
  apoio_retirado: "⚠ apoio retirado", venda_retirada: "⚠ venda retirada", parede_sumiu: "◌ parede sumiu",
  parede_consumida: "● parede consumida (negócios)",
};

function Sino({ ligado, setLigado, escolher }: { ligado: boolean; setLigado: (x: boolean) => void; escolher: (m: string) => void }) {
  const [visto, setVisto] = useState<number>(() => ler("analisegrafica-cripto-visto", Date.now() - 3_600_000));
  const [aberto, setAberto] = useState(false);
  const [desde] = useState(() => Date.now() - 24 * 3_600_000);  // fixo na montagem: a chave da consulta não muda a cada render
  const q = useCriptoEventos(desde, ligado);
  const novos = (q.data?.alertas ?? []).filter((e) => e.ts > visto);
  const marcar = () => { const t = q.data?.agora ?? Date.now(); setVisto(t); guardar("analisegrafica-cripto-visto", t); };
  return (
    <div className="sino">
      <button type="button" className="botao fantasma" aria-expanded={aberto} onClick={() => { setAberto((x) => !x); if (aberto) marcar(); }}
              title="Alertas: parede retirada nas moedas ao vivo">🔔 {ligado ? (novos.length ? <b className="contador">{novos.length}</b> : "0") : "desligado"}</button>
      <button type="button" className="chip" aria-pressed={ligado} onClick={() => { setLigado(!ligado); guardar("analisegrafica-cripto-alertas", !ligado); }}>
        {ligado ? "Alertas ligados" : "Alertas desligados"}</button>
      {aberto && (
        <div className="pop-carteiras" role="dialog" aria-label="Alertas">
          <b className="pequeno">Paredes retiradas (o preço não chegou lá)</b>
          {!ligado ? <p className="apagado pequeno">Ligue os alertas para acompanhar.</p> : (q.data?.alertas ?? []).length === 0
            ? <p className="apagado pequeno">Nenhum alerta nas últimas horas.</p>
            : <ul>{(q.data?.alertas ?? []).slice(0, 12).map((e) => (
                <li key={e.id}><button type="button" className="link-ativo pequeno" onClick={() => { escolher(e.moeda); setAberto(false); marcar(); }}>
                  {e.ts > visto ? "● " : ""}<b>{e.moeda}</b> {hora(e.ts)} · {NOME_EVENTO[e.tipo]} {px(e.faixa_min)}–{px(e.faixa_max)} ({dinheiro(e.usd_antes)} → {dinheiro(e.usd_depois)})</button></li>))}</ul>}
          <p className="apagado pequeno">Só enquanto o app está aberto e só das moedas abertas nos últimos 30 min.</p>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ aba
export function AbaCriptoVivo({ tema, admin = false }: { tema: string; admin?: boolean }) {
  const lista = useCriptoLista();
  const [moeda, setMoeda] = useState<string>(() => new URLSearchParams(window.location.search).get("moeda")?.toUpperCase() || "BTC");
  const [modo, setModo] = useState<Modo>(() => ler<Modo>("analisegrafica-cripto-modo", "essencial"));
  const [alertas, setAlertas] = useState<boolean>(() => ler("analisegrafica-cripto-alertas", true));
  useEffect(() => {
    const u = new URLSearchParams(window.location.search);
    u.set("moeda", moeda);
    window.history.replaceState(null, "", `?${u}`);
  }, [moeda]);
  const cards = useMemo(() => lista.data?.moedas ?? [], [lista.data]);
  return (
    <Painel titulo="Cripto ao vivo" subtitulo={`${lista.data?.principio ?? "mede e conta, não prevê direção"} · perpétuos da Hyperliquid, lidos a cada ${lista.data?.leitura_s ?? 12} s`}
            acoes={<>
              <Chips nome="Modo" opcoes={["essencial", "completo"] as const} valor={modo}
                     onChange={(m) => { setModo(m); guardar("analisegrafica-cripto-modo", m); }} rotulo={(m) => (m === "essencial" ? "Essencial" : "Completo")} />
              <Sino ligado={alertas} setLigado={setAlertas} escolher={setMoeda} />
            </>}>
      <Estado q={lista} carregando="Lendo as moedas na Hyperliquid…">
        {() => (
          <div className="grade-cripto" role="group" aria-label="Moedas ao vivo">
            {cards.map((c) => <Card key={c.moeda} c={c} ativo={c.moeda === moeda} escolher={() => setMoeda(c.moeda)} />)}
          </div>
        )}
      </Estado>
      <p className="pequeno apagado legenda-cripto">borda âmbar = parede retirada nos últimos 15 min · RSI 15 min com limiar 35/67 · não prevê direção</p>
      <PainelMoeda key={moeda} moeda={moeda} modo={modo} />
      <PainelLivroTempo key={`livro-${moeda}`} moeda={moeda} tema={tema} admin={admin} />
    </Painel>
  );
}
