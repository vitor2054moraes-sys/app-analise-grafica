// Valor de mercado por tipo de ativo (ações por setor, REITs por subtipo, criptos, ETFs e renda fixa por categoria):
// quem ganhou (VERDE) e quem perdeu (VERMELHO), em %. Pedido do usuário: verde/vermelho. Regra dataviz: a cor nunca vem sozinha —
// todo número leva ▲/▼ e o sinal (+/−), e há tabela. Par validado para daltonismo (claro e escuro).
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { useValorMercado, useValorOutros } from "../../api/cliente";
import { TIPOS_VALOR, type AcaoValor, type ItemOutros, type Periodo, type SetorValor, type TipoValor, type ValorMercado } from "../../api/tipos";
import { Chips, Estado, Painel, useAlternarTabela, useDica } from "../../componentes/base";
import { BarrasDivergentes, useLargura } from "../../componentes/graficos";
import { data, dinheiro, pct } from "../../util/formato";

const PERIODOS: Periodo[] = ["1d", "1s", "1m", "6m", "1a", "5a", "10a"];
const NOME_P: Record<string, string> = { "1d": "1 dia", "1s": "1 semana", "1m": "1 mês", "6m": "6 meses", "1a": "1 ano", "5a": "5 anos", "10a": "10 anos" };
// variação que já pinta a cor no máximo, por período (escala divergente com cinza no zero)
const TETO: Record<string, number> = { "1d": 0.03, "1s": 0.06, "1m": 0.1, "6m": 0.25, "1a": 0.4, "5a": 1, "10a": 2 };
// cripto anda muito mais e renda fixa muito menos: a escala de cor acompanha (senão é tudo cor cheia ou tudo cinza)
const ESCALA_TIPO: Record<TipoValor, number> = { acoes: 1, reits: 1, etfs: 1, criptos: 2.5, renda_fixa: 0.3 };
const NOME_GRUPO: Record<ValorMercado["agrupado_por"], string> = { setor: "setor", subtipo: "subtipo", categoria: "categoria" };
const maiuscula = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

// nomes curtos para o cabeçalho dos blocos do mapa (o nome inteiro fica na dica e nas barras)
const CURTO: Record<string, string> = {
  "Consumo não essencial": "Cons. não essencial", "Consumo essencial": "Cons. essencial", "Telecomunicações": "Telecom",
  "Serviços públicos": "Serv. públicos", "Materiais básicos": "Materiais", "Sem setor informado": "Sem setor",
  "Especiais (torres, data centers…)": "Especiais", "Industrial (galpões)": "Industrial", "Hipotecas (mREITs)": "Hipotecas",
  "Subtipo não informado": "Sem subtipo", "Contratos inteligentes": "Contratos intelig.", "Ações EUA: índice amplo": "EUA: amplo",
  "Ações EUA: estilo e dividendos": "EUA: estilo", "Ações EUA: Nasdaq e tecnologia": "EUA: Nasdaq/tec.",
  "Crédito grau de investimento": "Grau de invest.", "Tesouro curto e médio": "Tesouro curto/médio", "Agregado (vários tipos)": "Agregado",
};
const seta = (v: number | null | undefined) => (v == null ? "" : v > 0 ? "▲ " : v < 0 ? "▼ " : "");
const varTexto = (v: number | null | undefined, casas = 1) => (v == null ? "sem dado" : `${seta(v)}${pct(v, casas, true)}`);
const classeVar = (v: number | null | undefined) => (v == null || v === 0 ? "" : v > 0 ? "var-alta" : "var-baixa");
// sessão 15: retorno total (preço + dividendos/juros) ao lado da variação do preço — só nos tipos que pagam (não cripto)
const LinhaRT = ({ d, v }: { d: ValorMercado; v: number | null | undefined }) => (d.com_retorno_total
  ? <>Retorno total (com dividendos): <span className={classeVar(v)}>{varTexto(v, 2)}</span><br /></> : null);

function corDe(v: number | null, teto: number): string {
  if (v == null) return "var(--superficie-2)";
  const f = Math.min(1, Math.abs(v) / teto);
  const p = Math.round(12 + f * 58); // 12% a 70% de mistura: o texto em --tinta fica legível nos dois temas
  return `color-mix(in srgb, var(${v >= 0 ? "--alta" : "--baixa"}) ${p}%, var(--superficie))`;
}

// ------------------------------------------------------------------ treemap "quadrado" (Bruls et al.)
interface Ret { x: number; y: number; w: number; h: number }
function squarify<T>(itens: { valor: number; dado: T }[], r: Ret): (Ret & { dado: T })[] {
  const total = itens.reduce((s, i) => s + i.valor, 0);
  if (total <= 0 || r.w <= 0 || r.h <= 0) return [];
  const escala = (r.w * r.h) / total;
  const fila = itens.filter((i) => i.valor > 0).map((i) => ({ area: i.valor * escala, dado: i.dado })).sort((a, b) => b.area - a.area);
  const saida: (Ret & { dado: T })[] = [];
  let { x, y, w, h } = r;
  let linha: typeof fila = [];
  const pior = (l: typeof fila, lado: number) => {
    const s = l.reduce((a, i) => a + i.area, 0);
    const mx = Math.max(...l.map((i) => i.area)), mn = Math.min(...l.map((i) => i.area));
    return Math.max((lado * lado * mx) / (s * s), (s * s) / (lado * lado * mn));
  };
  const assentar = () => {
    const s = linha.reduce((a, i) => a + i.area, 0);
    if (w >= h) {
      const lw = s / h; let yy = y;
      for (const i of linha) { const ih = i.area / lw; saida.push({ x, y: yy, w: lw, h: ih, dado: i.dado }); yy += ih; }
      x += lw; w -= lw;
    } else {
      const lh = s / w; let xx = x;
      for (const i of linha) { const iw = i.area / lh; saida.push({ x: xx, y, w: iw, h: lh, dado: i.dado }); xx += iw; }
      y += lh; h -= lh;
    }
    linha = [];
  };
  while (fila.length) {
    const lado = Math.min(w, h);
    if (linha.length === 0 || pior([...linha, fila[0]], lado) <= pior(linha, lado)) linha.push(fila.shift()!);
    else assentar();
  }
  if (linha.length) assentar();
  return saida;
}

// código curto no mapa: "BTC-USD" → "BTC"; "HYPE32196-USD" → "HYPE" (o Yahoo põe um número em moedas com código repetido)
const rotuloTicker = (t: string) => t.replace(/-USD$/, "").replace(/(\D)\d{4,}$/, "$1");
const n = (x: number) => x.toLocaleString("pt-BR");

function Mapa({ setores, teto, periodo, d, abrir, abrirOutros, abrirSetor }: {
  setores: SetorValor[]; teto: number; periodo: string; d: ValorMercado; abrir: (t: string) => void; abrirOutros?: () => void;
  abrirSetor?: (setor: string) => void;
}) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const { mostrar, esconder } = useDica();
  // sessão 23: com a tela larga o mapa cresce junto (antes parava em 720 px de altura)
  const altura = Math.max(420, Math.min(Math.round(window.innerHeight * 0.82), 1000, Math.round(largura * 0.52)));
  const blocos = squarify(setores.map((s) => ({ valor: s.valor_mercado, dado: s })), { x: 0, y: 0, w: largura, h: altura });
  const CAB = 18;
  return (
    <div ref={ref} className="mapa-valor">
      <svg width={largura} height={altura} role="img" aria-label={`Mapa: ${d.descricao}, por ${NOME_GRUPO[d.agrupado_por]}; tamanho = ${d.unidade}; cor = variação em ${NOME_P[periodo]}. Clique num ativo para abrir a análise dele.`}>
        {blocos.map((b) => {
          if (b.dado.outros) {  // "Outros": um bloco só; clicar amplia e mostra quem são
            const s = b.dado, cx = b.x + b.w / 2, cy = b.y + b.h / 2, cabe = b.w > 90 && b.h > 60;
            return (
              <g key="__outros__" className="mapa-clicavel mapa-outros" onClick={abrirOutros}
                 {...(abrirOutros ? {   // sessão 24 (revisão ECC, 3.2): o bloco "Outros" também pelo teclado
                   role: "button", tabIndex: 0, "aria-label": `Outros: ${n(s.n ?? 0)} ${d.itens} fora dos maiores do mapa — ampliar`,
                   onKeyDown: (e: KeyboardEvent<SVGGElement>) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); abrirOutros(); } },
                 } : {})}
                 onMouseMove={(e) => mostrar(e, <>
                   <b>Outros: {n(s.n ?? 0)} {d.itens}</b>fora dos maiores do mapa<br />
                   {maiuscula(d.unidade)}: {dinheiro(s.valor_mercado)}<br />
                   Variação em {NOME_P[periodo]}: <span className={classeVar(s.variacao)}>{varTexto(s.variacao, 2)}</span>
                   {" "}(calculada com {pct(s.cobertura ?? 0, 0)} do valor do bloco)<br />
                   <LinhaRT d={d} v={s.retorno_total} />
                   <span className="apagado">Clique para ampliar e ver quem são</span>
                 </>)} onMouseLeave={esconder}>
                <rect x={b.x} y={b.y} width={b.w} height={b.h} fill={corDe(s.variacao, teto)} stroke="var(--pagina)" strokeWidth={2} />
                <rect x={b.x + 3} y={b.y + 3} width={Math.max(0, b.w - 6)} height={Math.max(0, b.h - 6)} fill="none"
                      stroke="var(--tinta-2)" strokeWidth={1} strokeDasharray="5 4" />
                {cabe && <>
                  <text x={cx} y={cy - 10} textAnchor="middle" className="mapa-ticker" style={{ fontSize: 15 }}>Outros</text>
                  <text x={cx} y={cy + 6} textAnchor="middle" className="mapa-var">{n(s.n ?? 0)} {d.itens} · {varTexto(s.variacao)}</text>
                  <text x={cx} y={cy + 21} textAnchor="middle" className="mapa-var">▸ clique para ampliar</text>
                </>}
              </g>
            );
          }
          const temCab = b.h > 40 && b.w > 60;
          const acoes = squarify(b.dado.acoes.map((a) => ({ valor: a.valor_mercado, dado: a })),
            { x: b.x + 1, y: b.y + (temCab ? CAB : 1), w: b.w - 2, h: b.h - (temCab ? CAB + 1 : 2) });
          return (
            <g key={b.dado.setor || "?"}>
              <rect x={b.x} y={b.y} width={b.w} height={b.h} fill="var(--superficie-2)" stroke="var(--pagina)" strokeWidth={2} />
              {temCab && (
                <g className={abrirSetor ? "mapa-clicavel" : undefined} onClick={() => abrirSetor?.(b.dado.setor)}
                   {...(abrirSetor ? {
                     role: "button", tabIndex: 0, "aria-label": `${b.dado.nome}: ver a lista de ativos do ${NOME_GRUPO[d.agrupado_por]}`,
                     onKeyDown: (e: KeyboardEvent<SVGGElement>) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); abrirSetor(b.dado.setor); } },
                   } : {})}>
                  <svg x={b.x} y={b.y} width={Math.max(0, b.w - 2)} height={CAB} overflow="hidden">
                    <text x={5} y={13} className="mapa-cab">
                      {(b.dado.nome.length * 6.6 < b.w - 64 ? b.dado.nome : CURTO[b.dado.nome] ?? b.dado.nome)} {varTexto(b.dado.variacao)}
                      {abrirSetor ? " ▸" : ""}
                    </text>
                  </svg>
                </g>
              )}
              {acoes.map((t) => {
                const a: AcaoValor = t.dado;
                const grande = t.w > 38 && t.h > 28, medio = t.w > 26 && t.h > 14;
                return (
                  <g key={a.ticker} className="mapa-clicavel" onClick={() => { esconder(); abrir(a.ticker); }}
                     onMouseMove={(e) => mostrar(e, <>
                    <b>{a.ticker} · {a.nome}</b>{b.dado.nome}{a.industria ? ` — ${a.industria}` : ""}<br />
                    {maiuscula(d.unidade)}: {dinheiro(a.valor_mercado)}<br />
                    Variação em {NOME_P[periodo]}: <span className={classeVar(a.variacao)}>{varTexto(a.variacao, 2)}</span>
                    {a.variacao_usd != null && <> ({dinheiro(a.variacao_usd, true)})</>}<br />
                    <LinhaRT d={d} v={a.retorno_total} />
                    <span className="apagado">Clique para abrir {a.ticker}: gráfico, RSI, setups…</span>
                  </>)} onMouseLeave={esconder}>
                    <rect x={t.x} y={t.y} width={Math.max(0, t.w)} height={Math.max(0, t.h)} fill={corDe(a.variacao, teto)}
                          stroke="var(--superficie)" strokeWidth={1} />
                    {medio && (
                      <text x={t.x + t.w / 2} y={t.y + t.h / 2 + (grande ? -2 : 4)} textAnchor="middle" className="mapa-ticker"
                            style={{ fontSize: Math.min(15, Math.max(9, Math.sqrt(t.w * t.h) / 5.5)) }}>{rotuloTicker(a.ticker)}</text>
                    )}
                    {grande && (
                      <text x={t.x + t.w / 2} y={t.y + t.h / 2 + 12} textAnchor="middle" className="mapa-var">{varTexto(a.variacao)}</text>
                    )}
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function Legenda({ teto, unidade }: { teto: number; unidade: string }) {
  const passos = [-1, -0.66, -0.33, 0, 0.33, 0.66, 1];
  return (
    <div className="legenda-valor" aria-label="Legenda de cores">
      <span>▼ perdeu valor</span>
      {passos.map((p) => <i key={p} style={{ background: corDe(p * teto, teto) }} title={pct(p * teto, 0, true)} />)}
      <span>ganhou valor ▲</span>
      <span className="apagado">(cor cheia a partir de {pct(teto, teto < 0.02 ? 1 : 0)}; tamanho = {unidade}; clique num ativo para abrir a análise)</span>
    </div>
  );
}

function Tabela({ setores, d, abrir, abrirOutros, abrirSetor }: {
  setores: SetorValor[]; d: ValorMercado; abrir: (t: string) => void; abrirOutros: () => void; abrirSetor: (s: string) => void;
}) {
  const [aberto, setAberto] = useState<string | null>(null);
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr><th>{maiuscula(NOME_GRUPO[d.agrupado_por])} / ativo</th><th>{maiuscula(d.unidade)}</th><th>Variação do preço</th>
          {d.com_retorno_total && <th title="Preço + dividendos e juros pagos no período">Retorno total</th>}<th>Ganho/perda (US$)</th><th>Sobem / caem</th></tr></thead>
        <tbody>
          {setores.map((s) => (
            <SetorLinhas key={s.setor || "?"} s={s} abrir={abrir} aberto={aberto === s.setor} rt={!!d.com_retorno_total} abrirSetor={abrirSetor}
                         alternar={() => (s.outros ? abrirOutros() : setAberto(aberto === s.setor ? null : s.setor))} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SetorLinhas({ s, aberto, alternar, abrir, rt, abrirSetor }: {
  s: SetorValor; aberto: boolean; alternar: () => void; abrir: (t: string) => void; rt: boolean; abrirSetor: (s: string) => void;
}) {
  return (
    <>
      <tr className="linha-setor" onClick={alternar} style={{ cursor: "pointer" }} aria-expanded={s.outros ? undefined : aberto}>
        <td><button type="button" className="link-linha"><b>{s.outros ? "⤢" : aberto ? "▾" : "▸"} {s.nome}</b></button>{" "}
          <span className="apagado">({n(s.outros ? s.n ?? 0 : s.acoes.length)}{s.outros ? " — clique para ampliar" : ""})</span>
          {!s.outros && <>{" "}<button type="button" className="botao fantasma pequeno" onClick={(e) => { e.stopPropagation(); abrirSetor(s.setor); }}
                                       title="Todos os ativos deste grupo, inclusive os que estão nos Outros">ver todos ▸</button></>}</td>
        <td className="num">{dinheiro(s.valor_mercado)}</td>
        <td className={`num ${classeVar(s.variacao)}`}>{varTexto(s.variacao, 2)}</td>
        {rt && <td className={`num ${classeVar(s.retorno_total)}`}>{varTexto(s.retorno_total, 2)}</td>}
        <td className={`num ${classeVar(s.variacao_usd)}`}>{dinheiro(s.variacao_usd, true)}</td>
        <td className="num"><span className="var-alta">▲ {s.sobem}</span> / <span className="var-baixa">▼ {s.caem}</span></td>
      </tr>
      {aberto && s.acoes.map((a) => (
        <tr key={a.ticker}>
          <td style={{ paddingLeft: 28 }}><button type="button" className="link-ativo" onClick={() => abrir(a.ticker)} title={`Abrir ${a.ticker}`}>
            <b>{a.ticker}</b> <span className="secundario">{a.nome.replace(/ (Common|Class|Ordinary|American Depositary).*$/i, "")}</span></button></td>
          <td className="num">{dinheiro(a.valor_mercado)}</td>
          <td className={`num ${classeVar(a.variacao)}`}>{varTexto(a.variacao, 2)}</td>
          {rt && <td className={`num ${classeVar(a.retorno_total)}`}>{varTexto(a.retorno_total, 2)}</td>}
          <td className={`num ${classeVar(a.variacao_usd)}`}>{dinheiro(a.variacao_usd, true)}</td>
          <td className="pequeno apagado">{a.industria}</td>
        </tr>
      ))}
    </>
  );
}

/** Junta os "Outros" por grupo (setor nas ações) para o mapa ampliado. */
function agrupar(itens: ItemOutros[]): SetorValor[] {
  const m = new Map<string, ItemOutros[]>();
  for (const i of itens) m.set(i.grupo || "Outros", [...(m.get(i.grupo || "Outros") ?? []), i]);
  return [...m.entries()].map(([k, l]) => {
    const ok = l.filter((i) => i.variacao != null);
    const ini = ok.reduce((s, i) => s + i.valor_mercado / (1 + (i.variacao as number)), 0);
    const fim = ok.reduce((s, i) => s + i.valor_mercado, 0);
    const okRt = ok.filter((i) => i.retorno_total != null);
    const iniRt = okRt.reduce((s, i) => s + i.valor_mercado / (1 + (i.variacao as number)), 0);
    const fimRt = okRt.reduce((s, i) => s + (i.valor_mercado / (1 + (i.variacao as number))) * (1 + (i.retorno_total as number)), 0);
    return {
      setor: k, nome: k, valor_mercado: l.reduce((s, i) => s + i.valor_mercado, 0), variacao: ini > 0 ? fim / ini - 1 : null,
      variacao_usd: ok.length ? ok.reduce((s, i) => s + (i.variacao_usd ?? 0), 0) : null,
      sobem: ok.filter((i) => (i.variacao as number) > 0).length, caem: ok.filter((i) => (i.variacao as number) < 0).length,
      sem_dado: l.length - ok.length, retorno_total: iniRt > 0 ? fimRt / iniRt - 1 : null,
      acoes: l.map((i) => ({ ticker: i.ticker, nome: i.nome, industria: "", pais: "", valor_mercado: i.valor_mercado,
                             variacao: i.variacao, variacao_usd: i.variacao_usd, retorno_total: i.retorno_total })),
    };
  });
}

const ORDENS = ["valor", "subiram", "caíram"] as const;
const curto = (t: string, m = 48) => (t.length > m ? `${t.slice(0, m - 1)}…` : t);

/** Sessão 22 (pedido do usuário): clicar num setor (mapa, barras ou tabela) abre a LISTA dos ativos dele — os grandes do
 *  mapa e os do mesmo setor que estão nos "Outros". Clicar num ativo abre a análise dele. */
function PainelSetor({ setor, periodo, tipo, d, abrir, fechar }: {
  setor: SetorValor; periodo: Periodo; tipo: TipoValor; d: ValorMercado; abrir: (t: string) => void; fechar: () => void;
}) {
  const temOutros = d.setores.some((s) => s.outros);
  const q = useValorOutros(periodo, tipo, temOutros);
  const [filtro, setFiltro] = useState("");
  const [ordem, setOrdem] = useState<(typeof ORDENS)[number]>("valor");
  const caixa = useRef<HTMLElement>(null);
  useEffect(() => { caixa.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }, [setor.setor]);
  const doMapa = useMemo(() => setor.acoes.map((a) => ({ ...a, outros: false })), [setor]);
  const dosOutros = useMemo(() => (q.data?.itens ?? []).filter((i) => i.grupo === setor.nome)
    .map((i) => ({ ticker: i.ticker, nome: i.nome, industria: "", pais: "", valor_mercado: i.valor_mercado, variacao: i.variacao,
                   variacao_usd: i.variacao_usd, retorno_total: i.retorno_total, outros: true })), [q.data, setor.nome]);
  const lista = useMemo(() => {
    const f = filtro.trim().toLowerCase();
    let l = [...doMapa, ...dosOutros];
    if (f) l = l.filter((a) => a.ticker.toLowerCase().includes(f) || a.nome.toLowerCase().includes(f));
    if (ordem === "valor") l.sort((a, b) => b.valor_mercado - a.valor_mercado);
    else l = l.filter((a) => a.variacao != null).sort((a, b) => (ordem === "subiram" ? 1 : -1) * ((b.variacao as number) - (a.variacao as number)));
    return l;
  }, [doMapa, dosOutros, filtro, ordem]);
  const total = doMapa.length + dosOutros.length;
  return (
    <section ref={caixa} className="painel-outros" aria-label={`Ativos de ${setor.nome}`}>
      <header>
        <div>
          <h3>{setor.nome} — {n(total)} {d.itens}{temOutros ? ` (${n(doMapa.length)} no mapa + ${q.isLoading ? "…" : n(dosOutros.length)} nos Outros)` : ""}</h3>
          <p className="apagado pequeno">{maiuscula(d.unidade)} dos {n(doMapa.length)} do mapa: {dinheiro(setor.valor_mercado)} · variação em {NOME_P[periodo]}:{" "}
            <span className={classeVar(setor.variacao)}>{varTexto(setor.variacao, 2)}</span> · ▲ {setor.sobem} / ▼ {setor.caem} · clique num ativo para abrir a análise dele</p>
        </div>
        <button type="button" className="botao fantasma" onClick={fechar}>✕ Fechar</button>
      </header>
      <div className="barra-outros">
        <input type="search" value={filtro} onChange={(e) => setFiltro(e.target.value)} placeholder={`Procurar em ${setor.nome}: código ou nome`}
               aria-label={`Procurar em ${setor.nome}`} />
        <Chips nome="ordem" opcoes={ORDENS} valor={ordem} onChange={setOrdem}
               rotulo={(o) => (o === "valor" ? "Maiores" : o === "subiram" ? "Mais subiram" : "Mais caíram")} />
        <span className="apagado pequeno">{n(lista.length)} de {n(total)}</span>
        {q.error && <span className="erro pequeno" role="alert">os dos Outros não vieram agora</span>}
      </div>
      <div className="tabela-rolagem" style={{ maxHeight: 520 }}>
        <table className="dados">
          <thead><tr><th>Ativo</th><th>{maiuscula(d.unidade)}</th><th>Variação do preço</th>
            {d.com_retorno_total && <th title="Preço + dividendos e juros pagos no período">Retorno total</th>}<th>Ganho/perda (US$)</th><th>Onde</th></tr></thead>
          <tbody>{lista.map((a) => (
            <tr key={a.ticker}>
              <td><button type="button" className="link-ativo" onClick={() => abrir(a.ticker)} title={`Abrir ${a.ticker}`}>
                <b>{rotuloTicker(a.ticker)}</b> <span className="secundario" title={a.nome}>{curto(a.nome.replace(/ (Common|Class|Ordinary|American Depositary|Sponsored).*$/i, ""))}</span></button></td>
              <td className="num">{dinheiro(a.valor_mercado)}</td>
              <td className={`num ${classeVar(a.variacao)}`}>{varTexto(a.variacao, 2)}</td>
              {d.com_retorno_total && <td className={`num ${classeVar(a.retorno_total)}`}>{varTexto(a.retorno_total, 2)}</td>}
              <td className={`num ${classeVar(a.variacao_usd)}`}>{dinheiro(a.variacao_usd, true)}</td>
              <td className="pequeno apagado">{a.outros ? "nos Outros" : a.industria || "no mapa"}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}

/** "Outros" ampliado: mapa dos 300 maiores do bloco + a lista inteira com busca. Clicar abre a análise do ativo. */
function PainelOutros({ periodo, tipo, d, teto, abrir, fechar }: {
  periodo: Periodo; tipo: TipoValor; d: ValorMercado; teto: number; abrir: (t: string) => void; fechar: () => void;
}) {
  const q = useValorOutros(periodo, tipo);
  const [filtro, setFiltro] = useState("");
  const [ordem, setOrdem] = useState<(typeof ORDENS)[number]>("valor");
  const [limite, setLimite] = useState(100);
  const caixa = useRef<HTMLElement>(null);
  useEffect(() => { caixa.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }, []);
  const itens = useMemo(() => q.data?.itens ?? [], [q.data]);
  const grupos = useMemo(() => agrupar(itens.slice(0, 300)), [itens]);
  const lista = useMemo(() => {
    const f = filtro.trim().toLowerCase();
    let l = f ? itens.filter((i) => i.ticker.toLowerCase().includes(f) || i.nome.toLowerCase().includes(f)) : itens;
    if (ordem !== "valor") {
      l = l.filter((i) => i.variacao != null)
        .sort((a, b) => (ordem === "subiram" ? 1 : -1) * ((b.variacao as number) - (a.variacao as number)));
    }
    return l;
  }, [itens, filtro, ordem]);
  const g = q.data?.grupo ?? d.setores.find((s) => s.outros);
  const maiores = d.total.acoes - (g?.n ?? 0);
  return (
    <section ref={caixa} className="painel-outros" aria-label="Outros ampliado">
      <header>
        <div>
          <h3>Outros — {n(g?.n ?? 0)} {d.itens} fora dos {n(maiores)} maiores</h3>
          {g && <p className="apagado pequeno">{maiuscula(d.unidade)} somado: {dinheiro(g.valor_mercado)} ·
            variação em {NOME_P[periodo]}: <span className={classeVar(g.variacao)}>{varTexto(g.variacao, 2)}</span>, calculada
            com {pct(g.cobertura ?? 0, 0)} do valor do bloco · clique em qualquer ativo para abrir a análise dele</p>}
        </div>
        <button type="button" className="botao fantasma" onClick={fechar}>✕ Fechar</button>
      </header>
      <Estado q={q} carregando="Carregando a lista completa dos Outros…">
        {() => (
          <>
            <p className="pequeno apagado" style={{ margin: "0 0 6px" }}>
              Mapa dos {n(Math.min(300, itens.length))} maiores do bloco{grupos.length > 1 ? `, por ${NOME_GRUPO[d.agrupado_por]}` : ""}.
            </p>
            <Mapa setores={grupos} teto={teto} periodo={periodo} d={d} abrir={abrir} />
            <div className="barra-outros">
              <input type="search" value={filtro} onChange={(e) => { setFiltro(e.target.value); setLimite(100); }}
                     placeholder="Procurar nos Outros: código ou nome" aria-label="Procurar nos Outros" />
              <Chips nome="ordem" opcoes={ORDENS} valor={ordem} onChange={(o) => { setOrdem(o); setLimite(100); }}
                     rotulo={(o) => (o === "valor" ? "Maiores" : o === "subiram" ? "Mais subiram" : "Mais caíram")} />
              <span className="apagado pequeno">{n(lista.length)} de {n(itens.length)}</span>
            </div>
            <div className="tabela-rolagem">
              <table className="dados">
                <thead><tr><th>Ativo</th><th>{maiuscula(d.unidade)}</th><th>Variação do preço</th>
                  {d.com_retorno_total && <th title="Preço + dividendos e juros pagos no período">Retorno total</th>}<th>Ganho/perda (US$)</th><th>{maiuscula(NOME_GRUPO[d.agrupado_por])}</th></tr></thead>
                <tbody>
                  {lista.slice(0, limite).map((i) => (
                    <tr key={i.ticker}>
                      <td><button type="button" className="link-ativo" onClick={() => abrir(i.ticker)} title={`Abrir ${i.ticker}`}>
                        <b>{rotuloTicker(i.ticker)}</b> <span className="secundario">{i.nome}</span></button></td>
                      <td className="num">{dinheiro(i.valor_mercado)}</td>
                      <td className={`num ${classeVar(i.variacao)}`}>{varTexto(i.variacao, 2)}</td>
                      {d.com_retorno_total && <td className={`num ${classeVar(i.retorno_total)}`}>{varTexto(i.retorno_total, 2)}</td>}
                      <td className={`num ${classeVar(i.variacao_usd)}`}>{dinheiro(i.variacao_usd, true)}</td>
                      <td className="pequeno apagado">{i.grupo}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {lista.length > limite && (
              <button type="button" className="botao" style={{ marginTop: 8 }} onClick={() => setLimite((l) => l + 200)}>
                Mostrar mais 200 ({n(lista.length - limite)} restantes)
              </button>
            )}
          </>
        )}
      </Estado>
    </section>
  );
}

/** Um cartão por tipo de ativo: a variação do tipo no período (consulta própria) e, ao clicar, o mapa dele. */
function CartaoTipo({ tipo, nome, periodo, ativo, escolher }: {
  tipo: TipoValor; nome: string; periodo: Periodo; ativo: boolean; escolher: () => void;
}) {
  const q = useValorMercado(periodo, tipo);
  const d = q.data?.periodo === periodo ? q.data : undefined;
  return (
    <button type="button" className="cartao-tipo" aria-pressed={ativo} onClick={escolher}>
      <span className="nome">{nome}</span>
      {q.error && !d ? <small className="apagado">indisponível agora</small>
        : !d ? <small className="apagado">carregando…</small>
        : <>
          <strong className={`num ${classeVar(d.total.variacao)}`}>{varTexto(d.total.variacao, 2)}</strong>
          {d.com_retorno_total && d.total.retorno_total != null && (
            <small className="num">com dividendos: <span className={classeVar(d.total.retorno_total)}>{varTexto(d.total.retorno_total, 2)}</span></small>
          )}
          <small className="apagado num">{dinheiro(d.total.valor_mercado)} · {d.total.acoes} {d.itens}</small>
        </>}
    </button>
  );
}

const CARREGANDO: Record<TipoValor, string> = {
  acoes: "Baixando a lista da Nasdaq e os preços de 500 ações (a primeira vez leva até 1 minuto)…",
  reits: "Baixando os REITs e o subtipo de cada um (a primeira vez leva até 1 minuto)…",
  criptos: "Baixando o valor de mercado e os preços das criptos…",
  etfs: "Baixando o patrimônio e as cotas dos ETFs…",
  renda_fixa: "Baixando o patrimônio e as cotas dos ETFs de renda fixa…",
};

export function AbaValorMercado({ abrir }: { abrir: (t: string) => void }) {
  const [periodo, setPeriodo] = useState<Periodo>("1d");
  const [tipo, setTipo] = useState<TipoValor>("acoes");
  const [verOutros, setVerOutros] = useState(false);   // "Outros" ampliado
  const [setorAberto, setSetorAberto] = useState<string | null>(null);   // sessão 22: lista de um setor
  const q = useValorMercado(periodo, tipo);
  const [tabela, botaoTabela] = useAlternarTabela();
  const teto = TETO[periodo] * ESCALA_TIPO[tipo];
  const doTipo = q.data?.tipo === tipo ? q.data : undefined;   // ao trocar de tipo, não mostra o mapa do tipo anterior
  const estado = { isLoading: q.isLoading || (!!q.data && !doTipo), error: q.error, data: doTipo };
  const setoresOrd = useMemo(() => [...(doTipo?.setores ?? [])].sort((a, b) => (b.variacao ?? -9) - (a.variacao ?? -9)), [doTipo]);
  const nomeTipo = TIPOS_VALOR.find((t) => t.id === tipo)?.nome ?? "";
  const grupo = doTipo ? NOME_GRUPO[doTipo.agrupado_por] : "grupo";
  const [cheia, setCheia] = useState(false);   // sessão 23: o mapa na janela inteira, por cima da barra lateral
  useEffect(() => {
    if (!cheia) return;
    const fechar = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") setCheia(false); };
    window.addEventListener("keydown", fechar);
    return () => window.removeEventListener("keydown", fechar);
  }, [cheia]);
  const painel = (
    <Painel titulo={`Valor de mercado — ${nomeTipo}${doTipo ? ` por ${grupo}` : ""}`} acoes={<>
      <Chips nome="período" opcoes={PERIODOS} valor={periodo} onChange={setPeriodo} rotulo={(p) => p} />{botaoTabela}
      <button type="button" className="botao fantasma" aria-pressed={cheia} onClick={() => setCheia((c) => !c)}
              title={cheia ? "Voltar ao tamanho normal (Esc)" : "Abrir o mapa na janela inteira"}>{cheia ? "✕ Sair da tela cheia" : "⤢ Tela cheia"}</button></>}
            subtitulo={doTipo ? `${doTipo.descricao} · ${NOME_P[periodo]}: ${data(doTipo.de)} → ${data(doTipo.ate)}` : "carregando…"}>
      <div className="tipos-valor" role="group" aria-label={`Tipos de ativo: variação em ${NOME_P[periodo]}; clique para ver o mapa`}>
        {TIPOS_VALOR.map((t) => (
          <CartaoTipo key={t.id} tipo={t.id} nome={t.nome} periodo={periodo} ativo={tipo === t.id} escolher={() => { setTipo(t.id); setVerOutros(false); setSetorAberto(null); }} />
        ))}
      </div>
      <p className="pequeno apagado" style={{ margin: "-4px 0 12px" }}>
        Cada tipo é medido à parte. ETFs e renda fixa mostram o patrimônio dos fundos, e o que está dentro deles (ações, títulos)
        já entra nos outros tipos: compare as variações, não some os valores. A variação é do PREÇO (é ela que muda o valor de
        mercado e pinta o mapa); o <b>retorno total</b>, ao lado, soma os dividendos e juros pagos — é o que o investidor ganhou.
        Na renda fixa e nos REITs a diferença é grande.
      </p>
      <Estado q={estado} carregando={CARREGANDO[tipo]}>
        {(d) => (
          <>
            <div className="resumo-valor">
              <div><small>{d.unidade === "patrimônio" ? "Patrimônio somado" : "Valor somado"}</small><strong className="num">{dinheiro(d.total.valor_mercado)}</strong></div>
              <div><small>Variação do preço em {NOME_P[periodo]}</small><strong className={`num ${classeVar(d.total.variacao)}`}>{varTexto(d.total.variacao, 2)}</strong></div>
              {d.com_retorno_total && (
                <div title={d.total.retorno_total_cobertura != null && d.total.retorno_total_cobertura < 0.99
                  ? `Calculado com ${pct(d.total.retorno_total_cobertura, 0)} do valor (quem ainda não tem o ajuste de dividendos fica de fora)` : undefined}>
                  <small>Retorno total (com dividendos)</small>
                  <strong className={`num ${classeVar(d.total.retorno_total)}`}>{varTexto(d.total.retorno_total, 2)}</strong>
                </div>
              )}
              <div><small>Ganho/perda</small><strong className={`num ${classeVar(d.total.variacao_usd)}`}>{seta(d.total.variacao_usd)}{dinheiro(d.total.variacao_usd, true)}</strong></div>
              <div><small>Ganharam valor</small><strong className="num var-alta">▲ {d.total.sobem}</strong></div>
              <div><small>Perderam valor</small><strong className="num var-baixa">▼ {d.total.caem}</strong></div>
            </div>
            {tabela ? <Tabela setores={d.setores} d={d} abrir={abrir} abrirOutros={() => setVerOutros(true)} abrirSetor={setSetorAberto} /> : (
              <>
                <Legenda teto={teto} unidade={d.unidade} />
                <Mapa setores={d.setores} teto={teto} periodo={periodo} d={d} abrir={abrir} abrirOutros={() => setVerOutros(true)}
                      abrirSetor={setSetorAberto} />
                <h3>Variação de cada {grupo} (soma {d.unidade === "patrimônio" ? "dos patrimônios" : "dos valores de mercado"})</h3>
                <BarrasDivergentes colRotulo={190} corPos="var(--alta)" corNeg="var(--baixa)" rotuloPos="ganhou ▲" rotuloNeg="▼ perdeu"
                  rotuloAria={`Variação de cada ${grupo}`} rotuloClique="ver a lista de ativos"
                  aoClicar={(chave) => (chave === "__outros__" ? setVerOutros(true) : setSetorAberto(chave))}
                  linhas={setoresOrd.map((s) => ({
                    chave: s.setor || "?", rotulo: s.outros ? `Outros (${n(s.n ?? 0)})` : s.nome, valor: s.variacao, texto: varTexto(s.variacao),
                    detalhe: `▲${s.sobem} ▼${s.caem}`,
                    dica: <><b>{s.nome}</b>{dinheiro(s.valor_mercado)} hoje · {varTexto(s.variacao, 2)} ({dinheiro(s.variacao_usd, true)})<br />
                      <LinhaRT d={d} v={s.retorno_total} />
                      {s.sobem} ganharam, {s.caem} perderam{s.sem_dado ? `, ${s.sem_dado} sem preço no início` : ""}</>,
                  }))} />
              </>
            )}
            {setorAberto && (() => {
              const s = d.setores.find((x) => x.setor === setorAberto && !x.outros);
              return s ? <PainelSetor key={s.setor} setor={s} periodo={periodo} tipo={tipo} d={d} abrir={abrir} fechar={() => setSetorAberto(null)} /> : null;
            })()}
            {verOutros && d.setores.some((s) => s.outros) && (
              <PainelOutros periodo={periodo} tipo={tipo} d={d} teto={teto} abrir={abrir} fechar={() => setVerOutros(false)} />
            )}
            <p className="nota">{d.nota} {d.total.sem_dado > 0 && `${d.total.sem_dado} ativo(s) sem preço no início do período (estrearam depois) ficam fora das porcentagens.`}
              {" "}Fonte: {d.fonte}.</p>
          </>
        )}
      </Estado>
    </Painel>
  );
  return cheia ? <div className="tela-cheia" role="dialog" aria-modal="true" aria-label="Valor de mercado em tela cheia">{painel}</div> : painel;
}
