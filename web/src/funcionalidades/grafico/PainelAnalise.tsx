// Painel da análise gráfica: figuras com a proporção histórica e, desde a sessão 19, as REFERÊNCIAS (de qual ativo e de
// quando veio cada caso) e os MOVIMENTOS PARECIDOS em outros ativos, atrás do botão 📚 Referências.
// Dataviz: desfecho com ícone + rótulo (sem verde/vermelho fora do Valor de mercado); mini gráficos com legenda e tabela.
import { useState } from "react";
import type { Analogos, CasoParecido, ContextoPeriodo, Estatistica, Figura, Padroes } from "../../api/tipos";
import { pct } from "../../util/formato";

const VIES = { alta: "de alta", baixa: "de baixa", neutro: "neutra" } as const;
const ESCALA_NOME: Record<string, string> = { diario: "diário", semanal: "semanal", intraday: "60 min" };
/** escala da calibração → tempo gráfico e janela do link "abrir" (os mesmos da análise: 1h/diário/semanal) */
const LINK_ESCALA: Record<string, { int: string; periodo: string; barra_s: number }> = {
  diario: { int: "1d", periodo: "1a", barra_s: 1.45 * 86_400 },
  semanal: { int: "1wk", periodo: "5a", barra_s: 7 * 86_400 },
  intraday: { int: "60m", periodo: "1m", barra_s: 3_600 * 3.5 },
};
const DESFECHO: Record<string, string> = {
  subiu: "▲ subiu primeiro", desceu: "▼ desceu primeiro", nenhum: "— nenhum dos dois", em_aberto: "… em aberto",
};
const VEREDITO = {
  vantagem: { icone: "✓", nome: "vantagem estatística", cor: "var(--bom)" },
  sem_vantagem: { icone: "○", nome: "sem vantagem estatística", cor: "var(--eixo)" },
  poucos: { icone: "?", nome: "poucos casos", cor: "var(--alerta)" },
} as const;

function linkAbrir(ticker: string, escala: string, de: number, ate: number): string {
  const l = LINK_ESCALA[escala] ?? LINK_ESCALA.diario;
  const u = new URLSearchParams({ ativo: ticker, aba: "grafico", int: l.int, periodo: l.periodo, foco: `${Math.round(de)}-${Math.round(ate)}` });
  return `/?${u}`;
}
const dataBr = (iso: string) => {
  const [d, h] = iso.split(/[T ]/);
  const [a, m, dia] = d.split("-");
  return `${dia}/${m}/${a}${h && h !== "00:00:00" && h !== "00:00" ? ` ${h.slice(0, 5)}` : ""}`;
};

function Probabilidade({ e, barreira, horizonte }: { e: Estatistica; barreira: number; horizonte: number }) {
  if (!e.disponivel || e.p_sobe == null || e.p_desce == null) {
    return <p className="apagado pequeno">{e.texto}</p>;
  }
  const base = e.taxa_base_sobe;
  return (
    <div>
      <div className="pequeno secundario">
        Depois desta figura, o preço andou primeiro {String(+barreira.toFixed(1)).replace(".", ",")} ATR para cima ou para baixo (até {horizonte} barras):
      </div>
      <div className="prob">
        <span>▲ Subiu</span>
        <div className="trilho" title={`IC95 ${pct(e.ic95_sobe?.[0], 0)}–${pct(e.ic95_sobe?.[1], 0)}`}>
          <div className="cheio" style={{ width: `${e.p_sobe * 100}%`, background: "var(--compra)" }} />
          <div className="base" style={{ left: `${base * 100}%` }} title={`taxa-base ${pct(base, 0)}`} />
        </div>
        <strong className="num">{pct(e.p_sobe, 0)}</strong>
      </div>
      <div className="prob">
        <span>▼ Desceu</span>
        <div className="trilho" title={`IC95 ${pct(e.ic95_desce?.[0], 0)}–${pct(e.ic95_desce?.[1], 0)}`}>
          <div className="cheio" style={{ width: `${e.p_desce * 100}%`, background: "var(--venda)" }} />
          <div className="base" style={{ left: `${(1 - base) * 100}%` }} title={`taxa-base ${pct(1 - base, 0)}`} />
        </div>
        <strong className="num">{pct(e.p_desce, 0)}</strong>
      </div>
      <div className="pequeno apagado num">
        n = {e.n} figuras · IC95 de subir {pct(e.ic95_sobe?.[0], 0)}–{pct(e.ic95_sobe?.[1], 0)} · taxa-base (barras comuns) {pct(base, 0)} sobe ·
        p = {e.p_valor?.toFixed(3)} · q (corrigido p/ 15 figuras) = {e.q_valor?.toFixed(3)} · ▮ = taxa-base
      </div>
      <div className="aviso-linha" style={{ borderLeft: `3px solid ${e.vantagem ? "var(--bom)" : "var(--eixo)"}` }}>
        <strong>{e.vantagem ? "✓ Vantagem estatística" : "○ Sem vantagem estatística"}</strong> — {e.texto}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ referências da figura (casos da calibração)
function ReferenciasFigura({ e, escala, nome }: { e: Estatistica; escala: string; nome: string }) {
  const [aberto, setAberto] = useState(false);
  const [todos, setTodos] = useState(false);
  const casos = e.casos ?? [];
  if (!casos.length) return null;
  const mostrar = todos ? casos : casos.slice(0, 60);
  const ativos = new Set(casos.map((c) => c.ticker)).size;
  const l = LINK_ESCALA[escala] ?? LINK_ESCALA.diario;
  return (
    <div style={{ marginTop: 10 }}>
      <button type="button" className="chip" aria-pressed={aberto} aria-expanded={aberto} onClick={() => setAberto(!aberto)}
              title="De qual ativo e de quando veio cada caso usado na proporção acima">
        📚 Referências ({casos.length} casos em {ativos} ativos)
      </button>
      {aberto && (
        <div className="tabela-rolagem" style={{ maxHeight: 360, marginTop: 8 }}>
          <table className="dados">
            <caption className="pequeno apagado" style={{ textAlign: "left", captionSide: "top" }}>
              Cada vez que a figura “{nome}” foi reconhecida no universo, em barras de {ESCALA_NOME[escala] ?? escala}, e o que veio depois.
            </caption>
            <thead><tr><th>Ativo</th><th>Reconhecida em</th><th>Tempo gráfico</th><th>O que aconteceu depois</th><th /></tr></thead>
            <tbody>{mostrar.map((c, i) => {
              const t = Date.parse(c.data) / 1000;
              return (
                <tr key={i}>
                  <td><b>{c.ticker}</b></td>
                  <td className="num">{dataBr(c.data)}</td>
                  <td>{ESCALA_NOME[escala] ?? escala}</td>
                  <td>{DESFECHO[c.resultado]}</td>
                  <td><a href={linkAbrir(c.ticker, escala, t - 60 * l.barra_s, t + 25 * l.barra_s)} title={`Abrir ${c.ticker} nesse trecho`}>abrir ↗</a></td>
                </tr>
              );
            })}</tbody>
          </table>
          {!todos && casos.length > mostrar.length && (
            <button type="button" className="botao fantasma pequeno" onClick={() => setTodos(true)}>Mostrar os {casos.length} casos</button>
          )}
        </div>
      )}
    </div>
  );
}

function CartaoFigura({ f, p }: { f: Figura; p: Padroes }) {
  return (
    <div>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <strong style={{ fontSize: 16 }}>{f.nome}</strong>
        <span className="etiqueta-vies">Leitura clássica: {VIES[f.vies_classico]}</span>
        <span className="pequeno secundario">{f.status.texto} · reconhecida em {f.detectado_em}</span>
      </div>
      <div className="grade-paineis" style={{ marginTop: 10 }}>
        <div className="col-6">
          <h3 style={{ marginTop: 0 }}>Proporção histórica de movimentos</h3>
          <Probabilidade e={f.estatistica} barreira={p.metodo.barreira_atr} horizonte={p.metodo.horizonte_barras} />
          <ReferenciasFigura e={f.estatistica} escala={p.escala} nome={f.nome} />
        </div>
        <div className="col-6">
          <h3 style={{ marginTop: 0 }}>Como o movimento está sendo construído</h3>
          <ol className="passos">{f.construcao.map((c) => <li key={c}>{c}</li>)}</ol>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ movimentos parecidos (outros ativos)
/** Mini gráfico: o movimento parecido (linha cheia), o que veio depois (tracejado) e o movimento de agora (azul, por cima). */
function MiniCaminho({ caso, agora, janela }: { caso: CasoParecido; agora: number[]; janela: number }) {
  const W = 150, H = 38, pad = 3;
  const todos = [...caso.caminho, ...agora];
  const lo = Math.min(...todos), hi = Math.max(...todos);
  const n = caso.caminho.length;
  const X = (i: number) => pad + (i / Math.max(1, n - 1)) * (W - 2 * pad);
  const Y = (v: number) => pad + (1 - (v - lo) / Math.max(1e-9, hi - lo)) * (H - 2 * pad);
  const linha = (vals: number[], ini = 0) => vals.map((v, i) => `${i ? "L" : "M"}${X(i + ini).toFixed(1)},${Y(v).toFixed(1)}`).join("");
  return (
    <svg width={W} height={H} role="img" aria-label={`${caso.ticker}: movimento parecido e o que veio depois (${DESFECHO[caso.desfecho]})`}>
      <line x1={X(janela - 1)} x2={X(janela - 1)} y1={0} y2={H} stroke="var(--grade)" />
      <path d={linha(agora)} fill="none" stroke="var(--marca)" strokeWidth={2} opacity={0.55} />
      <path d={linha(caso.caminho.slice(0, janela))} fill="none" stroke="var(--tinta)" strokeWidth={1.5} />
      <path d={linha(caso.caminho.slice(janela - 1), janela - 1)} fill="none" stroke="var(--tinta-2)" strokeWidth={1.5} strokeDasharray="3 2" />
    </svg>
  );
}

function MovimentosParecidos({ a, carregando, erro }: { a: Analogos | undefined; carregando: boolean; erro: unknown }) {
  const [aberto, setAberto] = useState(false);
  if (carregando && !a) return <div className="carregando" style={{ marginTop: 12 }}>Procurando o mesmo movimento em outros ativos (na primeira vez leva alguns segundos)…</div>;
  if (erro) return <div className="erro" role="alert" style={{ marginTop: 12 }}>Movimentos parecidos indisponíveis agora: {(erro as Error).message}</div>;
  if (!a) return null;
  const v = VEREDITO[a.veredito];
  const ativos = new Set(a.casos.map((c) => c.ticker)).size;
  const auc = a.validacao.auc;
  return (
    <div style={{ marginTop: 16 }}>
      <h3 style={{ marginTop: 0 }}>Movimentos parecidos em outros ativos</h3>
      <p style={{ margin: "0 0 6px" }}>
        Movimento de agora: as últimas <b>{a.janela} barras</b> em <b>{a.escala_nome}</b> ({dataBr(a.inicio)} a {dataBr(a.fim)}).
        Os <b>{a.casos.length}</b> mais parecidos ({ativos} ativos, entre {a.n_janelas.toLocaleString("pt-BR")} trechos de {a.n_ativos} ativos):
        depois deles o preço andou primeiro {a.barreira_atr} ATR para cima em <b className="num">{pct(a.p_sobe, 0)}</b> dos {a.n} com desfecho
        {" "}(taxa-base <span className="num">{pct(a.taxa_base_sobe, 0)}</span>; IC95 {pct(a.ic95_sobe[0], 0)}–{pct(a.ic95_sobe[1], 0)}).
      </p>
      <div className="aviso-linha" style={{ borderLeft: `3px solid ${v.cor}` }}>
        <strong><span aria-hidden>{v.icone}</span> {v.nome[0].toUpperCase() + v.nome.slice(1)}</strong> — {a.motivo}
        {auc != null && !a.motivo.includes("AUC") && <span className="apagado"> · validação: em {a.validacao.n} datas do passado, AUC {auc.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}
          {" "}(0,5 = acaso)</span>}
      </div>
      <button type="button" className="chip" style={{ marginTop: 8 }} aria-pressed={aberto} aria-expanded={aberto} onClick={() => setAberto(!aberto)}
              title="Quais ativos, quando e em que tempo gráfico fizeram o mesmo movimento — e o que veio depois">
        📚 Referências ({a.casos.length} movimentos parecidos)
      </button>
      {aberto && (
        <>
          <div className="legenda pequeno" style={{ marginTop: 8 }} aria-hidden>
            <span><i className="linha" style={{ background: "var(--tinta)" }} />movimento parecido</span>
            <span><i className="linha" style={{ background: "var(--tinta-2)" }} />o que veio depois (tracejado)</span>
            <span><i className="linha" style={{ background: "var(--marca)" }} />o movimento de agora</span>
          </div>
          <div className="tabela-rolagem" style={{ maxHeight: 460 }}>
            <table className="dados">
              <thead><tr>
                <th>Mini gráfico</th><th>Ativo</th><th>Movimento</th><th>Tempo gráfico</th>
                <th title="Diferença média entre os dois caminhos, em ATRs (menor = mais parecido)">Diferença</th>
                <th title={`Andou primeiro ${a.barreira_atr} ATR para cima ou para baixo em até ${a.horizonte} barras`}>O que aconteceu</th>
                <th>Em {a.horizonte} barras</th><th />
              </tr></thead>
              <tbody>{a.casos.map((c, i) => (
                <tr key={i}>
                  <td><MiniCaminho caso={c} agora={a.caminho} janela={a.janela} /></td>
                  <td><b>{c.ticker}</b>{c.proprio && <div className="apagado pequeno">o próprio ativo</div>}</td>
                  <td className="num">{dataBr(c.inicio)} a {dataBr(c.fim)}</td>
                  <td>{a.escala_nome}</td>
                  <td className="num">{c.distancia.toLocaleString("pt-BR", { maximumFractionDigits: 2 })} ATR</td>
                  <td>{DESFECHO[c.desfecho]}</td>
                  <td className="num">{pct(c.retorno_depois, 1, true)}</td>
                  <td><a href={linkAbrir(c.ticker, a.escala, c.inicio_ts, c.depois_ts)} title={`Abrir ${c.ticker} nesse trecho`}>abrir ↗</a></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
      <p className="nota">{a.nota}</p>
    </div>
  );
}

// ------------------------------------------------------------------ contexto do período (sessão 35)
const ESTADO_CTX: Record<string, string> = { rompido_baixo: "▼ rompeu para baixo", rompido_cima: "▲ rompeu para cima", em_formacao: "… em formação" };

/** A figura GRANDE que atravessa o período, inclusive a que começou antes dele. Escolher uma desenha no gráfico
 *  (tracejado longo, pontos C1, C2…) e abre o gráfico do 1º ponto dela até hoje. */
function ContextoDoPeriodo(props: {
  c: ContextoPeriodo | undefined; carregando: boolean; erro: unknown; sel: number | null; setSel: (i: number | null) => void;
  limiar: number | null; setLimiar: (x: number | null) => void;
}) {
  const { c, sel, setSel } = props;
  const figs = c?.figuras ?? [];
  const f = sel != null ? figs[sel] : undefined;
  const virgula = (x: number) => String(+x.toFixed(1)).replace(".", ",");
  const auto = c?.limiar_auto;
  return (
    <div style={{ marginTop: 4, marginBottom: 14 }}>
      <div style={{ display: "flex", gap: 12, alignItems: "baseline", flexWrap: "wrap" }}>
        <h3 style={{ margin: 0 }}>Contexto do período <span className="pequeno secundario">(escala maior)</span></h3>
        {/* sessão 36: a escala à mão; "automática" = a menor com até 4 topos/fundos dentro do período */}
        <label className="campo-curto">
          Escala
          <select value={props.limiar ?? ""} onChange={(e) => props.setLimiar(e.target.value === "" ? null : Number(e.target.value))}
                  aria-label="Escala do contexto (ATRs de reversão dos topos e fundos)">
            <option value="">Automática{auto != null ? ` (${virgula(auto)} ATR)` : ""}</option>
            {(c?.limiares ?? [2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6, 7, 8]).map((x) => (
              <option key={x} value={x}>{virgula(x)} ATR{x === auto ? " — a automática" : ""}</option>
            ))}
          </select>
        </label>
        {props.carregando && <span className="pequeno apagado">medindo no histórico (na 1ª vez de cada escala, alguns segundos)…</span>}
      </div>
      {props.erro ? <p className="erro pequeno" role="alert">Falha no contexto: {String((props.erro as Error).message ?? props.erro)}</p>
        : !c ? null : !c.disponivel ? <p className="apagado pequeno">{c.motivo}</p> : !figs.length ? (
        <p className="secundario pequeno">Nenhuma figura grande atravessa o período desde {c.inicio_periodo} nesta escala ({virgula(c.limiar_atr ?? 0)} ATR).
          Experimente outra escala acima; a leitura de agora, abaixo, segue valendo.</p>
      ) : (
        <>
          <div className="acoes" role="group" aria-label="Figuras do contexto do período" style={{ flexWrap: "wrap", marginTop: 6 }}>
            {figs.map((x, i) => (
              <button key={x.tipo + x.inicio} type="button" className="chip" aria-pressed={i === sel}
                      onClick={() => setSel(i === sel ? null : i)}
                      title={i === sel ? "Tirar do gráfico" : "Desenhar no gráfico (abre do 1º ponto até hoje)"}>
                {x.nome} <span className="apagado">· desde {x.inicio}{x.comecou_antes ? " (antes do período)" : ""} · {ESTADO_CTX[x.status.estado]}</span>
              </button>
            ))}
          </div>
          {f ? (
            <div className="grade-paineis" style={{ marginTop: 10 }}>
              <div className="col-6">
                <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                  <strong>{f.nome}</strong>
                  <span className="etiqueta-vies">Leitura clássica: {VIES[f.vies_classico]}</span>
                </div>
                <ul className="passos">{f.resumo.map((r) => <li key={r}>{r}</li>)}</ul>
                <h3>Proporção histórica nesta escala <span className="pequeno secundario">(depois do reconhecimento)</span></h3>
                {c.metodo && <Probabilidade e={f.estatistica} barreira={c.metodo.barreira_atr} horizonte={c.metodo.horizonte_barras} />}
                {c.escala_calibracao && <ReferenciasFigura e={f.estatistica} escala={c.escala_calibracao} nome={f.nome} />}
              </div>
              <div className="col-6">
                <h3 style={{ marginTop: 0 }}>Como a figura foi construída</h3>
                <ol className="passos">{f.construcao.map((x) => <li key={x}>{x}</li>)}</ol>
              </div>
            </div>
          ) : (
            <p className="secundario pequeno" style={{ marginTop: 8 }}>Escolha uma figura para desenhá-la no gráfico (tracejado longo, pontos C1, C2…).
              {c.omitidas ? ` ${c.omitidas} figura(s) mais antiga(s) fora da lista.` : ""}</p>
          )}
          <p className="nota" style={{ marginTop: 8 }}>{c.nota} Calibrado em {c.universo}
            {c.calibracao?.n_base ? ` (${c.calibracao.n_base} barras comuns na taxa-base)` : ""}.</p>
        </>
      )}
    </div>
  );
}

export function PainelAnalise(props: {
  p: Padroes | undefined; carregando: boolean; erro: unknown; sel: number; setSel: (i: number) => void;
  contexto?: ContextoPeriodo; carregandoCtx?: boolean; erroCtx?: unknown;
  limiarCtx: number | null; setLimiarCtx: (x: number | null) => void;
  selCtx: number | null; setSelCtx: (i: number | null) => void;
  analogos?: Analogos; carregandoAnalogos?: boolean; erroAnalogos?: unknown;
}) {
  const { p } = props;
  if (props.carregando) {
    return <div className="painel"><div className="carregando">Reconhecendo figuras e calibrando no histórico (na primeira vez pode levar ~1 min)…</div></div>;
  }
  if (props.erro) return <div className="painel"><div className="erro" role="alert">Falha na análise gráfica: {String((props.erro as Error).message ?? props.erro)}</div></div>;
  if (!p) return null;
  if (!p.disponivel) return <div className="painel"><p className="apagado">{p.motivo}</p></div>;
  const fig = p.figuras[props.sel];
  return (
    <section className="painel" aria-label="Análise gráfica" style={{ marginTop: 16 }}>
      <header>
        <div>
          <h2>Análise gráfica</h2>
          <p>{p.estrutura.veredito}</p>
        </div>
        {p.figuras.length > 1 && (
          <div className="acoes" role="group" aria-label="Figuras encontradas">
            {p.figuras.map((f, i) => (
              <button key={f.tipo + f.detectado_tempo} className="chip" aria-pressed={i === props.sel} onClick={() => props.setSel(i)}>
                {f.nome}
              </button>
            ))}
          </div>
        )}
      </header>
      <ContextoDoPeriodo c={props.contexto} carregando={!!props.carregandoCtx} erro={props.erroCtx} sel={props.selCtx}
                         setSel={props.setSelCtx} limiar={props.limiarCtx} setLimiar={props.setLimiarCtx} />
      <h3 style={{ marginTop: 0, marginBottom: 6 }}>Agora <span className="pequeno secundario">(últimos topos e fundos, escala fina)</span></h3>
      {fig ? <CartaoFigura f={fig} p={p} /> : (
        <p className="secundario">Nenhuma figura clássica reconhecida neste período. Os topos (T) e fundos (F) confirmados estão marcados no gráfico:
          ↑ = mais alto que o anterior, ↓ = mais baixo.</p>
      )}
      <div className="legenda" style={{ marginTop: 12 }}>
        <span><i className="linha" style={{ background: "var(--tinta)" }} />linhas da figura (tracejada = pescoço)</span>
        <span><i style={{ background: "var(--tinta)", borderRadius: "50%" }} />pontos 1, 2, 3… da figura</span>
        <span><i className="linha" style={{ background: "var(--apagado)" }} />estrutura T/F (↑ mais alto, ↓ mais baixo)</span>
        <span><i className="linha" style={{ background: "var(--compra)" }} />rompe ↑</span>
        <span><i className="linha" style={{ background: "var(--venda)" }} />rompe ↓</span>
        <span><i className="linha tracejada-longa" />contexto do período (pontos C1, C2…)</span>
      </div>
      <MovimentosParecidos a={props.analogos} carregando={!!props.carregandoAnalogos} erro={props.erroAnalogos} />
      <p className="nota">
        Calibrado em {p.universo}, escala {p.escala} ({p.calibracao.n_base ?? "—"} barras comuns na taxa-base). Topos/fundos confirmados quando o preço
        reverte {p.metodo.limiar_zigzag_atr} ATR — nada olha o futuro. "Leitura clássica" é o que os livros dizem; a proporção é o que de fato
        aconteceu. Alvo clássico = altura da figura projetada (referência, não validado). Não é recomendação.
        {p.aviso_escala ? ` ${p.aviso_escala}` : ""}
      </p>
    </section>
  );
}
