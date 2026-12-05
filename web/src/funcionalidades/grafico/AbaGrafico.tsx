import { useEffect, useMemo, useRef, useState } from "react";
import {
  AreaSeries, BarSeries, CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineSeries, LineStyle, PriceScaleMode,
  createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type MouseEventParams, type SeriesMarker, type SeriesType, type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useAnalogos, useComparar, useContexto, useGraficoCompleto, useIguais, usePadroes, usePosEvento, useRegioesLiquidez } from "../../api/cliente";
import { LateralEventos, SIGLA } from "../eventos/LateralEventos";
import type { Intervalo, Janela, Periodo, Vela } from "../../api/tipos";
import { Chips, Painel } from "../../componentes/base";
import { casasCambio, ehCambio, pct, preco } from "../../util/formato";
import { FormAgendamento } from "../agenda/AbaAgenda";
import { BarraFerramentas, TIPOS, type Escala, type Ferramenta, type TipoGrafico } from "./BarraFerramentas";
import { Desenho, comAlfa, lerCores, type Cores } from "./desenho";
import { csvVelas, heikinAshi, perfilVolume } from "./ferramentas";
import { PainelAnalise } from "./PainelAnalise";
import { PainelComparacao } from "./PainelComparacao";
import { lerMesesIguais } from "../liquidez/PainelIguais";
import { lerMeses } from "../liquidez/PainelRegioes";
import { CamadaDesenhos, EixoTempo, IguaisPrimitiva, PerfilVolumePrimitiva, RegioesPrimitiva, type DesenhoUsuario, type NivelGrafico,
         type PontoDesenho } from "./primitivas";

type Medias = Map<string, ISeriesApi<"Line">>;
type Replay = { indice: number; tocando: boolean; vel: number };

const MODO: Record<Escala, PriceScaleMode> = {
  normal: PriceScaleMode.Normal, log: PriceScaleMode.Logarithmic, pct: PriceScaleMode.Percentage, base100: PriceScaleMode.IndexedTo100,
};
const ESCALAS: Escala[] = ["normal", "log", "pct", "base100"];
const VELOCIDADES = ["1", "3", "10"] as const;
const TICKER_OK = /^[A-Z0-9^][A-Z0-9.\-=^]{0,14}$/;
const CRIPTO = ["BTC", "ETH", "SOL", "XRP", "BNB", "ADA", "DOGE", "LTC", "LINK", "AVAX", "DOT", "BCH"];
const VAZIO: Vela[] = [];

// preferências deste navegador (conveniência; o app funciona igual sem armazenamento)
function lerLocal<T>(chave: string, padrao: T, valido: (v: unknown) => boolean = () => true): T {
  try {
    const v = localStorage.getItem(chave);
    if (v === null) return padrao;
    const x = JSON.parse(v) as unknown;
    return valido(x) ? (x as T) : padrao;
  } catch {
    return padrao;
  }
}
function gravarLocal(chave: string, v: unknown) {
  try { localStorage.setItem(chave, JSON.stringify(v)); } catch { /* sem armazenamento */ }
}
const desenhoValido = (x: unknown) => Array.isArray(x) && x.every((d) => d && typeof d === "object" && "a" in d && "tipo" in d);

function opcoesTema(c: Cores, intraday: boolean) {
  return {
    layout: { background: { type: ColorType.Solid, color: c.superficie }, textColor: c.tinta2, attributionLogo: true,
      fontFamily: getComputedStyle(document.body).fontFamily },
    grid: { vertLines: { color: c.grade }, horzLines: { color: c.grade } },
    rightPriceScale: { borderColor: c.eixo },
    // "Tudo" = o histórico inteiro na tela: barras finíssimas + agregação automática quando afastado (v5.1)
    timeScale: { borderColor: c.eixo, timeVisible: intraday, secondsVisible: false, minBarSpacing: 0.02, enableConflation: true },
    crosshair: { mode: CrosshairMode.Normal },
  };
}

// tempo gráfico (cada barra) × janela (quanto aparece). O histórico vem INTEIRO: dá para rolar até o começo.
const INTERVALOS: { id: Intervalo; nome: string; seg: number; maxDias: number | null }[] = [
  { id: "1m", nome: "1 min", seg: 60, maxDias: 7 }, { id: "5m", nome: "5 min", seg: 300, maxDias: 60 },
  { id: "15m", nome: "15 min", seg: 900, maxDias: 60 }, { id: "60m", nome: "1 h", seg: 3600, maxDias: 730 },
  { id: "1d", nome: "Diário", seg: 86_400, maxDias: null }, { id: "1wk", nome: "Semanal", seg: 604_800, maxDias: null },
  { id: "1mo", nome: "Mensal", seg: 2_629_800, maxDias: null },
];
const IDS_INTERVALO = INTERVALOS.map((i) => i.id);
const JANELAS: Janela[] = ["1d", "1s", "1m", "6m", "1a", "5a", "10a", "tudo"];
const DIAS_JANELA: Record<Janela, number> = { "1d": 1, "1s": 7, "1m": 31, "6m": 183, "1a": 365, "5a": 1827, "10a": 3653, tudo: Infinity };
const SUGERIDO: Record<Janela, Intervalo> = { "1d": "5m", "1s": "15m", "1m": "60m", "6m": "1d", "1a": "1d", "5a": "1wk", "10a": "1wk", tudo: "1d" };
const JANELA_DO_INTERVALO: Record<Intervalo, Janela> = { "1m": "1d", "5m": "1s", "15m": "1m", "60m": "6m", "1d": "1a", "1wk": "5a", "1mo": "tudo" };
// a análise gráfica é calibrada por escala: cada tempo gráfico usa o período equivalente
const PERIODO_ANALISE: Partial<Record<Intervalo, Periodo>> = { "5m": "1d", "15m": "1s", "60m": "1m", "1d": "1a", "1wk": "5a" };

/** O tempo gráfico mostra bem a janela? (o Yahoo limita o intraday; e uma janela de 1 barra não serve) */
function cabe(i: Intervalo, j: Janela): boolean {
  const it = INTERVALOS.find((x) => x.id === i)!;
  if (j === "tudo") return true;
  return (it.maxDias == null || DIAS_JANELA[j] <= it.maxDias) && (DIAS_JANELA[j] * 86_400) / it.seg >= 10;
}

function lerUrl() {
  const u = new URLSearchParams(window.location.search);
  const p = u.get("periodo") as Janela, it = u.get("int") as Intervalo;
  const com = (u.get("comparar") ?? "").toUpperCase();
  const tipo = u.get("vela") as TipoGrafico, escala = u.get("escala") as Escala;  // "tipo=" é o tipo de ativo do topo
  return {
    janela: JANELAS.includes(p) ? p : ("6m" as Janela), intervalo: IDS_INTERVALO.includes(it) ? it : null, analise: u.get("analise") === "1",
    com: TICKER_OK.test(com) ? com : null, invertido: u.get("inv") === "1",
    tipo: TIPOS.some((t) => t.id === tipo) ? tipo : null, escala: ESCALAS.includes(escala) ? escala : null,
    perfil: u.has("perfil") ? u.get("perfil") === "1" : null,
    regioes: u.has("reg") ? u.get("reg") === "1" : null,
    iguais: u.has("igu") ? u.get("igu") === "1" : null,
    // sessão 19: "abrir" uma referência leva ao trecho do movimento (segundos "de-até"); vale só na abertura
    foco: /^\d+-\d+$/.test(u.get("foco") ?? "") ? (u.get("foco") as string).split("-").map(Number) as [number, number] : null,
  };
}

function sugestoes(ticker: string): string[] {
  const t = ticker.toUpperCase().replace(/-USD$/, "");
  if (/\.SA$/.test(t)) return ["^BVSP", "SPY", "BTC"];   // sessão 29: B3 contra o Ibovespa
  if (ehCambio(t)) return ["DX-Y.NYB", "USDBRL=X", "EURUSD=X"].filter((s) => s !== t);   // sessão 30: câmbio × índice do dólar
  return (CRIPTO.includes(t) ? ["BTC", "ETH", "SPY", "QQQ"] : ["SPY", "QQQ", "BTC"]).filter((s) => s !== t);
}

const quando = (t: number, intraday: boolean) => {
  const iso = new Date(t * 1000).toISOString();
  const dia = iso.slice(0, 10).split("-").reverse().join("/");
  return intraday ? `${dia} ${iso.slice(11, 16)}` : dia;
};
const novoId = () => Math.random().toString(36).slice(2, 10);

function criarSerie(ch: IChartApi, tipo: TipoGrafico): ISeriesApi<SeriesType> {
  if (tipo === "barras") return ch.addSeries(BarSeries, { thinBars: false });
  if (tipo === "linha") return ch.addSeries(LineSeries, { lineWidth: 2, priceLineVisible: true });
  if (tipo === "area") return ch.addSeries(AreaSeries, { lineWidth: 2 });
  return ch.addSeries(CandlestickSeries, { borderVisible: false });
}

function coresSerie(tipo: TipoGrafico, c: Cores) {
  if (tipo === "linha") return { color: c.compra };
  if (tipo === "area") return { lineColor: c.compra, topColor: comAlfa(c.compra, 0.28), bottomColor: comAlfa(c.compra, 0.02) };
  if (tipo === "barras") return { upColor: c.compra, downColor: c.venda };
  // polaridade do projeto: alta = azul, baixa = vermelho
  return { upColor: c.compra, downColor: c.venda, wickUpColor: c.compra, wickDownColor: c.venda };
}

export function AbaGrafico({ ticker, tema, agendar: podeAgendar = false }: { ticker: string; tema: string; agendar?: boolean }) {
  const inicial = useMemo(lerUrl, []);
  const [janela, setJanela] = useState<Janela>(inicial.janela);
  const [intervalo, setIntervalo] = useState<Intervalo>(inicial.intervalo ?? SUGERIDO[inicial.janela]);
  const [faixa, setFaixa] = useState<[number, number] | null>(null);  // barras visíveis (para a variação da legenda)
  const periodoAnalise = PERIODO_ANALISE[intervalo];
  const [analise, setAnalise] = useState(inicial.analise);
  const foco = useRef<[number, number] | null>(inicial.foco);
  const base = ticker.toUpperCase().replace(/-USD$/, "");
  // a comparação continua ao trocar de ativo (como no TradingView), menos quando vira o próprio ativo
  const [com, setCom] = useState<string | null>(inicial.com && inicial.com.replace(/-USD$/, "") !== base ? inicial.com : null);
  const [invertido, setInvertido] = useState(inicial.invertido);
  // a URL manda (link compartilhado); sem ela, vale a última escolha deste navegador
  const [tipo, setTipo] = useState<TipoGrafico>(() =>
    inicial.tipo ?? lerLocal("analisegrafica-grafico-tipo", "velas", (v) => TIPOS.some((t) => t.id === v)));
  const [escala, setEscala] = useState<Escala>(() =>
    inicial.escala ?? lerLocal("analisegrafica-grafico-escala", "normal", (v) => ESCALAS.includes(v as Escala)));
  const [perfilAtivo, setPerfilAtivo] = useState<boolean>(() =>
    inicial.perfil ?? lerLocal("analisegrafica-grafico-perfil", false, (v) => typeof v === "boolean"));
  const [regioesAtivas, setRegioesAtivas] = useState<boolean>(() =>
    inicial.regioes ?? lerLocal("analisegrafica-grafico-regioes", false, (v) => typeof v === "boolean"));
  const mesesRegiao = useMemo(lerMeses, []);   // a janela escolhida na aba Liquidez
  const [iguaisAtivos, setIguaisAtivos] = useState<boolean>(() =>
    inicial.iguais ?? lerLocal("analisegrafica-grafico-iguais", false, (v) => typeof v === "boolean"));
  const mesesIguais = useMemo(lerMesesIguais, []);   // idem, a dos topos e fundos iguais
  // pedido do usuário (26/11): botão para ligar/desligar a grade atrás do gráfico (lembrado neste navegador)
  const [grade, setGrade] = useState<boolean>(() => lerLocal("analisegrafica-grafico-grade", true, (v) => typeof v === "boolean"));
  const [ferramenta, setFerramenta] = useState<Ferramenta>("nenhuma");
  const [pendente, setPendenteEstado] = useState<PontoDesenho | null>(null);
  // o 1º ponto também vai numa referência: dois cliques rápidos não dependem do React ter redesenhado
  const pendenteRef = useRef<PontoDesenho | null>(null);
  const setPendente = (p: PontoDesenho | null) => { pendenteRef.current = p; setPendenteEstado(p); };
  const chaveDesenhos = `analisegrafica-desenhos-${base}`;
  const [desenhos, setDesenhos] = useState<DesenhoUsuario[]>(() => lerLocal(chaveDesenhos, [], desenhoValido));
  const [replay, setReplay] = useState<Replay | null>(null);
  const [escolhendo, setEscolhendo] = useState(false);
  const [sel, setSel] = useState(0);
  const [selCtx, setSelCtx] = useState<number | null>(null);   // figura do contexto do período desenhada (sessão 35)
  const [limiarCtx, setLimiarCtx] = useState<number | null>(null);   // escala do contexto à mão; null = automática (sessão 36)
  const [agendar, setAgendar] = useState(false);

  // período, análise, comparação e inversão na URL: a tela pode ser salva/compartilhada
  useEffect(() => {
    const u = new URLSearchParams(window.location.search);
    u.set("periodo", janela);
    u.set("int", intervalo);
    if (analise) u.set("analise", "1"); else u.delete("analise");
    if (com) u.set("comparar", com); else u.delete("comparar");
    if (invertido) u.set("inv", "1"); else u.delete("inv");
    if (tipo !== "velas") u.set("vela", tipo); else u.delete("vela");
    if (escala !== "normal") u.set("escala", escala); else u.delete("escala");
    if (perfilAtivo) u.set("perfil", "1"); else u.delete("perfil");
    if (regioesAtivas) u.set("reg", "1"); else u.delete("reg");
    if (iguaisAtivos) u.set("igu", "1"); else u.delete("igu");
    u.delete("foco");
    window.history.replaceState(null, "", `?${u}`);
  }, [janela, intervalo, analise, com, invertido, tipo, escala, perfilAtivo, regioesAtivas, iguaisAtivos]);
  useEffect(() => gravarLocal("analisegrafica-grafico-tipo", tipo), [tipo]);
  useEffect(() => gravarLocal("analisegrafica-grafico-escala", escala), [escala]);
  useEffect(() => gravarLocal("analisegrafica-grafico-perfil", perfilAtivo), [perfilAtivo]);
  useEffect(() => gravarLocal("analisegrafica-grafico-regioes", regioesAtivas), [regioesAtivas]);
  useEffect(() => gravarLocal("analisegrafica-grafico-iguais", iguaisAtivos), [iguaisAtivos]);
  useEffect(() => gravarLocal("analisegrafica-grafico-grade", grade), [grade]);
  useEffect(() => gravarLocal(chaveDesenhos, desenhos), [desenhos, chaveDesenhos]);

  const g = useGraficoCompleto(ticker, intervalo);
  const pd = usePadroes(ticker, periodoAnalise ?? "6m", analise && !replay && !!periodoAnalise);
  const ana = useAnalogos(ticker, periodoAnalise ?? "6m", analise && !replay && !!periodoAnalise);
  const ctxQ = useContexto(ticker, periodoAnalise ?? "1a", limiarCtx, analise && !replay && !!periodoAnalise);
  const cmp = useComparar(ticker, com, intervalo, janela);
  const pe = usePosEvento(ticker);
  const rg = useRegioesLiquidez(ticker, mesesRegiao, regioesAtivas);
  const ig = useIguais(ticker, mesesIguais, iguaisAtivos);

  const caixa = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const principal = useRef<ISeriesApi<SeriesType> | null>(null);
  const volume = useRef<ISeriesApi<"Histogram"> | null>(null);
  const medias = useRef<Medias>(new Map());
  const linhaCmp = useRef<ISeriesApi<"Line"> | null>(null);
  const desenho = useRef<Desenho | null>(null);
  const perfilPrim = useRef<PerfilVolumePrimitiva | null>(null);
  const regioesPrim = useRef<RegioesPrimitiva | null>(null);
  const iguaisPrim = useRef<IguaisPrimitiva | null>(null);
  const camada = useRef<CamadaDesenhos | null>(null);
  const ajuste = useRef("");
  const [cores, setCores] = useState<Cores | null>(null);
  const [versao, setVersao] = useState(0);  // muda quando a série principal é recriada (troca de tipo)

  const d = g.data;
  const velasTodas = d?.velas ?? VAZIO;
  const n = velasTodas.length;
  const fim = replay ? Math.min(replay.indice + 1, n) : n;
  const mostradas = useMemo(() => velasTodas.slice(0, fim), [velasTodas, fim]);
  const limite = mostradas.length ? mostradas[mostradas.length - 1].time : Number.POSITIVE_INFINITY;
  const eixo = useMemo(() => new EixoTempo(velasTodas.map((v) => v.time)), [velasTodas]);
  // preços diferentes no mesmo eixo só fazem sentido em % ou base 100 (como no TradingView)
  const escalaEfetiva: Escala = com && (escala === "normal" || escala === "log") ? "pct" : escala;
  const semMedias = escalaEfetiva === "pct" || escalaEfetiva === "base100";

  // cliques e movimento do mouse vão para funções atualizadas a cada render (estado atual)
  // (o clique vem do DOM, não do subscribeClick: a biblioteca descarta o 2º clique dado em menos de
  // 0,5 s longe do 1º — e é assim que se marca o 2º ponto de uma linha)
  const aoClicar = useRef<(e: PointerEvent) => void>(() => {});
  const aoMover = useRef<(p: MouseEventParams<Time>) => void>(() => {});

  // cria o gráfico uma vez (volume no painel de baixo)
  useEffect(() => {
    if (!caixa.current) return;
    const c = lerCores();
    const ch = createChart(caixa.current, {
      autoSize: true,
      localization: {
        locale: "pt-BR", priceFormatter: (v: number) => preco(v),   // só o valor: a biblioteca faz values.map(formatador) e o índice virava "casas" (sessão 33)
        percentageFormatter: (v: number) => `${v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`,
      },
      ...opcoesTema(c, false),
    });
    const vol = ch.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false }, 1);
    try { ch.panes()[1]?.setHeight(90); } catch { /* versão sem painéis redimensionáveis */ }
    const alvo = caixa.current;
    let inicio: { x: number; y: number } | null = null;
    const apertou = (e: PointerEvent) => { inicio = e.button === 0 ? { x: e.clientX, y: e.clientY } : null; };
    const soltou = (e: PointerEvent) => {
      const de = inicio;
      inicio = null;
      if (de && Math.abs(e.clientX - de.x) + Math.abs(e.clientY - de.y) <= 4) aoClicar.current(e);  // arrastar = rolar, não clicar
    };
    alvo.addEventListener("pointerdown", apertou);
    alvo.addEventListener("pointerup", soltou);
    const movimento = (p: MouseEventParams<Time>) => aoMover.current(p);
    ch.subscribeCrosshairMove(movimento);
    chart.current = ch; volume.current = vol;
    setCores(c);
    return () => {
      alvo.removeEventListener("pointerdown", apertou);
      alvo.removeEventListener("pointerup", soltou);
      ch.unsubscribeCrosshairMove(movimento);
      ch.remove();
      chart.current = null; principal.current = null; linhaCmp.current = null; medias.current.clear();
    };
  }, []);

  // série principal conforme o tipo (velas, Heikin Ashi, barras, linha, área) + primitivas
  useEffect(() => {
    const ch = chart.current;
    if (!ch) return;
    const s = criarSerie(ch, tipo);
    const pv = new PerfilVolumePrimitiva();
    const rp = new RegioesPrimitiva();
    const ip = new IguaisPrimitiva();
    const cam = new CamadaDesenhos();
    s.attachPrimitive(rp);
    s.attachPrimitive(pv);
    s.attachPrimitive(ip);
    s.attachPrimitive(cam);
    principal.current = s; perfilPrim.current = pv; regioesPrim.current = rp; iguaisPrim.current = ip; camada.current = cam;
    desenho.current = new Desenho(ch, s);
    ajuste.current = "";
    setVersao((v) => v + 1);
    return () => {
      desenho.current?.limpar();
      try { s.detachPrimitive(rp); s.detachPrimitive(pv); s.detachPrimitive(ip); s.detachPrimitive(cam); ch.removeSeries(s); } catch { /* gráfico já desmontado */ }
      principal.current = null; perfilPrim.current = null; regioesPrim.current = null; iguaisPrim.current = null; camada.current = null;
      desenho.current = null;
    };
  }, [tipo]);

  // parte visível do gráfico → variação na legenda
  useEffect(() => {
    const ch = chart.current;
    if (!ch) return;
    let quadro = 0;
    const aoRolar = () => {
      cancelAnimationFrame(quadro);
      quadro = requestAnimationFrame(() => {
        const r = ch.timeScale().getVisibleLogicalRange();
        if (r) setFaixa([Math.ceil(r.from), Math.floor(r.to)]);
      });
    };
    ch.timeScale().subscribeVisibleLogicalRangeChange(aoRolar);
    return () => { ch.timeScale().unsubscribeVisibleLogicalRangeChange(aoRolar); cancelAnimationFrame(quadro); };
  }, []);

  // tema (claro/escuro): relê os tokens e reaplica
  useEffect(() => {
    const id = requestAnimationFrame(() => setCores(lerCores()));
    return () => cancelAnimationFrame(id);
  }, [tema]);

  // dados (respeitando o replay: nada depois da barra do replay aparece)
  useEffect(() => {
    const ch = chart.current, s = principal.current, vol = volume.current;
    if (!ch || !s || !vol || !d || !cores) return;
    ch.applyOptions(opcoesTema(cores, d.intraday));
    s.applyOptions(coresSerie(tipo, cores));
    if (tipo === "heikin") s.setData(heikinAshi(mostradas).map((x) => ({ ...x, time: x.time as UTCTimestamp })));
    else if (tipo === "linha" || tipo === "area") s.setData(mostradas.map((x) => ({ time: x.time as UTCTimestamp, value: x.close })));
    else s.setData(mostradas.map((x) => ({ ...x, time: x.time as UTCTimestamp })));
    vol.setData(d.volume.filter((x) => x.time <= limite).map((x) => ({
      time: x.time as UTCTimestamp, value: x.value, color: comAlfa(x.sobe ? cores.compra : cores.venda, 0.45),
    })));
    const paleta = [cores.serie2, cores.serie3, cores.serie4];
    const visiveis = semMedias ? {} : d.medias;
    for (const [nome, ser] of medias.current) if (!(nome in visiveis)) { ch.removeSeries(ser); medias.current.delete(nome); }
    Object.entries(visiveis).forEach(([nome, pts], i) => {
      let ser = medias.current.get(nome);
      if (!ser) {
        ser = ch.addSeries(LineSeries, { lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        medias.current.set(nome, ser);
      }
      // na análise gráfica as médias recuam para a figura ficar em primeiro plano
      ser.applyOptions({ color: analise ? comAlfa(paleta[i % paleta.length], 0.35) : paleta[i % paleta.length] });
      ser.setData(pts.filter((x) => x.time <= limite).map((x) => ({ time: x.time as UTCTimestamp, value: x.value })));
    });
    const cd = cmp.data;
    if (com && cd && cd.com === com) {
      let ln = linhaCmp.current;
      if (!ln) {
        ln = ch.addSeries(LineSeries, { lineWidth: 2, priceLineVisible: false, crosshairMarkerVisible: true });
        linhaCmp.current = ln;
      }
      ln.applyOptions({ color: cores.serie2, title: cd.com });
      ln.setData(cd.linha.filter((x) => x.time <= limite).map((x) => ({ time: x.time as UTCTimestamp, value: x.value })));
    } else if (linhaCmp.current) {
      ch.removeSeries(linhaCmp.current);
      linhaCmp.current = null;
    }
    const chave = `${intervalo}|${janela}|${tipo}|${replay ? "replay" : ""}`;
    if (ajuste.current !== chave && mostradas.length) {
      ajuste.current = chave;
      const fimT = mostradas[mostradas.length - 1].time;
      if (foco.current && !replay) {        // aberto por uma referência: mostra o trecho do movimento e um pouco em volta
        const [de, ate] = foco.current;
        foco.current = null;
        const folga = Math.max(1, (ate - de) * 0.25);
        ch.timeScale().setVisibleRange({ from: (de - folga) as UTCTimestamp, to: (ate + folga) as UTCTimestamp });
      } else if (janela === "tudo" || replay) ch.timeScale().fitContent();
      else {
        // "1 dia" no intraday = o último pregão inteiro; o resto, a janela até a última barra
        const iniT = janela === "1d" && d.intraday ? Math.floor(fimT / 86_400) * 86_400 : fimT - DIAS_JANELA[janela] * 86_400;
        ch.timeScale().setVisibleRange({ from: Math.max(iniT, mostradas[0].time) as UTCTimestamp, to: fimT as UTCTimestamp });
      }
    }
    else if (replay) ch.timeScale().scrollToRealTime();
  }, [d, mostradas, limite, cores, analise, tipo, versao, semMedias, com, cmp.data, intervalo, janela, replay]);

  // sessão 30: câmbio com 4 casas (3 cotado em iene, 6 em iene/real) no eixo, na cruz e na marca do preço
  useEffect(() => {
    const ch = chart.current, s = principal.current;
    if (!ch || !s) return;
    const c = casasCambio(ticker);
    ch.applyOptions({ localization: { priceFormatter: (v: number) => preco(v, c ?? undefined) } });
    s.applyOptions({ priceFormat: c == null ? { type: "price", precision: 2, minMove: 0.01 } : { type: "price", precision: c, minMove: 10 ** -c } });
  }, [ticker, versao]);

  // escala (normal, log, %, base 100) e inversão de ponta-cabeça
  useEffect(() => {
    principal.current?.priceScale().applyOptions({ mode: MODO[escalaEfetiva], invertScale: invertido });
  }, [escalaEfetiva, invertido, versao]);

  // análise gráfica: desenha ou limpa (desligada no replay: ela enxerga o período inteiro)
  useEffect(() => {
    if (!desenho.current || !cores) return;
    if (!analise || replay || !pd.data?.disponivel) { desenho.current.limpar(); return; }
    const ctx = selCtx != null ? ctxQ.data?.figuras?.[selCtx] : undefined;
    desenho.current.desenhar(pd.data, pd.data.figuras[sel], cores, ctx, ctxQ.data);
  }, [analise, replay, pd.data, sel, selCtx, ctxQ.data, cores, d, versao]);

  // ao escolher uma figura do contexto, o gráfico abre do 1º ponto dela até a última barra (ela pode começar antes do período)
  useEffect(() => {
    const ch = chart.current;
    const ctx = selCtx != null ? ctxQ.data?.figuras?.[selCtx] : undefined;
    if (!ch || !ctx || !mostradas.length) return;
    const de = ctx.pivos[0].tempo, ate = mostradas[mostradas.length - 1].time;
    const folga = Math.max(86_400, (ate - de) * 0.05);
    ch.timeScale().setVisibleRange({ from: (de - folga) as UTCTimestamp, to: ate as UTCTimestamp });
  }, [selCtx]);   // só quando a escolha muda (rolar depois é livre)

  // perfil de volume da parte VISÍVEL: recalcula ao rolar/aproximar
  useEffect(() => {
    const ch = chart.current, s = principal.current, pv = perfilPrim.current;
    if (!ch || !s || !pv || !cores) return;
    if (!perfilAtivo || !d || mostradas.length < 2) { pv.definir(null, null); return; }
    const vol = new Map(d.volume.map((x) => [x.time, x.value]));
    let linhas: IPriceLine[] = [];
    const tirarLinhas = () => { linhas.forEach((l) => { try { s.removePriceLine(l); } catch { /* já removida */ } }); linhas = []; };
    const calcular = () => {
      const r = ch.timeScale().getVisibleLogicalRange();
      const ini = r ? Math.max(0, Math.floor(r.from)) : 0;
      const ult = r ? Math.min(mostradas.length - 1, Math.ceil(r.to)) : mostradas.length - 1;
      const p = ult > ini ? perfilVolume(mostradas.slice(ini, ult + 1), vol, 40) : null;
      pv.definir(p, { compra: cores.compra, venda: cores.venda });
      tirarLinhas();
      if (!p) return;
      const poc = (p.faixas[p.poc].de + p.faixas[p.poc].ate) / 2;
      linhas = [
        s.createPriceLine({ price: poc, color: cores.tinta, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "POC" }),
        s.createPriceLine({ price: p.vah, color: cores.apagado, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: "VAH" }),
        s.createPriceLine({ price: p.val, color: cores.apagado, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: "VAL" }),
      ];
    };
    let quadro = 0;
    const aoRolar = () => { cancelAnimationFrame(quadro); quadro = requestAnimationFrame(calcular); };
    calcular();
    ch.timeScale().subscribeVisibleLogicalRangeChange(aoRolar);
    return () => {
      ch.timeScale().unsubscribeVisibleLogicalRangeChange(aoRolar);
      cancelAnimationFrame(quadro);
      tirarLinhas();
      pv.definir(null, null);
    };
  }, [perfilAtivo, d, mostradas, cores, versao]);

  // regiões de liquidez (sessão 17): do perfil DIÁRIO da janela escolhida na aba Liquidez, em qualquer tempo gráfico
  useEffect(() => {
    const rp = regioesPrim.current;
    if (!rp || !cores) return;
    const r = rg.data;
    if (!regioesAtivas || !r || r.ticker.replace(/-USD$/, "") !== base) { rp.definir([], 0, "", null); return; }
    const rotulo = `perfil de ${r.meses === 12 ? "1 ano" : `${r.meses} meses`} desde ${quando(r.inicio_ts, false)}`;
    rp.definir(r.zonas, eixo.logico(r.inicio_ts), rotulo,
               { tinta: cores.tinta, tinta2: cores.tinta2, apagado: cores.apagado, superficie: cores.superficie });
  }, [regioesAtivas, rg.data, cores, eixo, base, versao]);

  // grade de fundo: só a visibilidade (as cores vêm do tema em opcoesTema)
  useEffect(() => {
    chart.current?.applyOptions({ grid: { vertLines: { visible: grade }, horzLines: { visible: grade } } });
  }, [grade, versao, cores]);

  // topos e fundos iguais (sessão 18): níveis do diário (de pé até a borda direita; tocados até o pregão do toque)
  useEffect(() => {
    const ip = iguaisPrim.current;
    if (!ip || !cores) return;
    const r = ig.data;
    if (!iguaisAtivos || !r || r.ticker.replace(/-USD$/, "") !== base) { ip.definir([], null); return; }
    const niveis: NivelGrafico[] = [...r.de_pe, ...r.tocados].map((x) => ({
      tipo: x.tipo, nivel: x.nivel, n_pivos: x.n_pivos,
      pivos: x.pivos.map((p) => ({ logico: eixo.logico(p.ts), preco: p.preco })),
      fim: x.tocado_ts != null ? eixo.logico(x.tocado_ts) : null,
    }));
    ip.definir(niveis, { tinta: cores.tinta, tinta2: cores.tinta2, apagado: cores.apagado, superficie: cores.superficie });
  }, [iguaisAtivos, ig.data, cores, eixo, base, versao]);

  // eventos que já aconteceram: letra no pregão de reação (velas diárias/semanais; no intraday não há dia inteiro)
  useEffect(() => {
    const s = principal.current, ev = pe.data?.eventos;
    if (!s || !cores || !d || d.intraday || !ev?.length || !mostradas.length) return;
    const tempos = mostradas.map((v) => v.time);
    const marcas: SeriesMarker<Time>[] = [];
    for (const e of ev) {
      if (e.time == null || e.time > tempos[tempos.length - 1] || e.time < tempos[0]) continue;
      let lo = 0, hi = tempos.length - 1;  // última barra que começa até o dia (serve para barras semanais)
      while (lo < hi) { const m = (lo + hi + 1) >> 1; if (tempos[m] <= e.time) lo = m; else hi = m - 1; }
      marcas.push({ time: tempos[lo] as UTCTimestamp, position: "belowBar", shape: "circle", color: cores.tinta2,
        text: SIGLA[e.tipo]?.letra ?? "•", size: 0.7 });
    }
    marcas.sort((a, b) => (a.time as number) - (b.time as number));
    const plugin = createSeriesMarkers(s, marcas);
    return () => plugin.detach();
  }, [pe.data, d, mostradas, cores, versao]);

  // desenhos do usuário: horizontais como linhas de preço; tendência e Fibonacci na camada própria
  useEffect(() => {
    const s = principal.current;
    if (!s || !cores) return;
    const linhas = desenhos.filter((x) => x.tipo === "horizontal").map((x) => s.createPriceLine({
      price: x.a.preco, color: cores.tinta2, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, title: "",
    }));
    camada.current?.definir(desenhos.filter((x) => x.tipo !== "horizontal"), eixo,
      { tinta: cores.tinta, tinta2: cores.tinta2, superficie: cores.superficie });
    return () => linhas.forEach((l) => { try { s.removePriceLine(l); } catch { /* já removida */ } });
  }, [desenhos, eixo, cores, versao]);

  // replay: avança sozinho na velocidade escolhida
  useEffect(() => {
    if (!replay?.tocando) return;
    const id = window.setInterval(() => setReplay((r) => {
      if (!r) return r;
      return r.indice >= n - 1 ? { ...r, tocando: false } : { ...r, indice: r.indice + 1 };
    }), 1000 / replay.vel);
    return () => window.clearInterval(id);
  }, [replay?.tocando, replay?.vel, n]);

  const avancar = () => setReplay((r) => (r && r.indice < n - 1 ? { ...r, indice: r.indice + 1, tocando: false } : r));

  aoClicar.current = (e) => {
    const ch = chart.current, s = principal.current;
    if (!ch || !s || (!escolhendo && ferramenta === "nenhuma")) return;
    // só vale clique no painel do preço (não no volume nem no eixo)
    const linha = ch.panes()[0]?.getHTMLElement();
    if (!linha) return;
    const r = linha.getBoundingClientRect();
    const x = e.clientX - r.left - ch.priceScale("left").width(), y = e.clientY - r.top;
    if (x < 0 || y < 0 || y > r.height || x > ch.timeScale().width()) return;
    const logico = ch.timeScale().coordinateToLogical(x);
    if (logico === null) return;
    if (escolhendo) {
      if (n < 3) return;
      setReplay({ indice: Math.max(1, Math.min(n - 2, Math.round(logico))), tocando: false, vel: 1 });
      setEscolhendo(false);
      return;
    }
    const valor = s.coordinateToPrice(y);
    if (valor === null || ferramenta === "nenhuma") return;
    const ponto: PontoDesenho = { tempo: eixo.tempo(logico), preco: valor };
    if (ferramenta === "horizontal") { setDesenhos((ds) => [...ds, { id: novoId(), tipo: "horizontal", a: ponto }]); return; }
    const primeiro = pendenteRef.current;
    if (!primeiro) { setPendente(ponto); return; }
    if (Math.abs(eixo.logico(primeiro.tempo) - logico) < 0.5 && Math.abs(primeiro.preco / valor - 1) < 1e-4) return;  // mesmo ponto
    setDesenhos((ds) => [...ds, { id: novoId(), tipo: ferramenta, a: primeiro, b: ponto }]);
    setPendente(null);
    camada.current?.definirPrevia(null);
  };

  aoMover.current = (p) => {
    const cam = camada.current, s = principal.current, primeiro = pendenteRef.current;
    if (!cam || !s) return;
    if (!primeiro || ferramenta === "nenhuma" || ferramenta === "horizontal" || !p.point || p.logical === undefined) {
      cam.definirPrevia(null);
      return;
    }
    const valor = s.coordinateToPrice(p.point.y);
    if (valor === null) return;
    cam.definirPrevia({ id: "previa", tipo: ferramenta, a: primeiro, b: { tempo: eixo.tempo(p.logical), preco: valor } });
  };

  // teclado: Alt+I inverte; Esc cancela; Shift+↓ reproduz/pausa e Shift+→ avança o replay (atalhos do TradingView)
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      const alvo = e.target as HTMLElement | null;
      if (alvo && (alvo.tagName === "INPUT" || alvo.tagName === "TEXTAREA" || alvo.isContentEditable)) return;
      if (e.altKey && (e.key === "i" || e.key === "I")) { e.preventDefault(); setInvertido((v) => !v); }
      else if (e.key === "Escape") { setFerramenta("nenhuma"); setPendente(null); setEscolhendo(false); camada.current?.definirPrevia(null); }
      else if (replay && e.shiftKey && e.key === "ArrowDown") { e.preventDefault(); setReplay((r) => r && { ...r, tocando: !r.tocando }); }
      else if (replay && e.shiftKey && e.key === "ArrowRight") { e.preventDefault(); avancar(); }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  });

  useEffect(() => { setSel(0); setSelCtx(null); setLimiarCtx(null); }, [ticker, intervalo]);
  useEffect(() => setSelCtx(null), [limiarCtx]);     // outra escala = outras figuras
  useEffect(() => { setReplay(null); setEscolhendo(false); setPendente(null); }, [intervalo]);

  const escolherJanela = (j: Janela) => {
    setJanela(j);
    ajuste.current = "";  // reaplica a janela mesmo se for a mesma
    if (!cabe(intervalo, j)) setIntervalo(SUGERIDO[j]);  // como no TradingView: troca o tempo gráfico se não couber
  };
  const escolherIntervalo = (i: Intervalo) => {
    setIntervalo(i);
    if (!cabe(i, janela)) setJanela(JANELA_DO_INTERVALO[i]);
  };
  const escolherFerramenta = (f: Ferramenta) => { setFerramenta(f); setPendente(null); camada.current?.definirPrevia(null); };
  const alternarReplay = () => {
    if (replay || escolhendo) { setReplay(null); setEscolhendo(false); return; }
    setEscolhendo(true); setAnalise(false); escolherFerramenta("nenhuma");
  };
  const baixarCsv = () => {
    if (!d || !mostradas.length) return;
    const vol = new Map(d.volume.map((x) => [x.time, x.value]));
    const url = URL.createObjectURL(new Blob([csvVelas(mostradas, vol, d.intraday)], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${ticker.toUpperCase()}_${intervalo}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 2000);
  };

  // variação da parte VISÍVEL (o histórico inteiro está carregado; o que importa é o que está na tela)
  const de = faixa ? Math.min(Math.max(0, faixa[0]), mostradas.length - 1) : 0;
  const ate = faixa ? Math.min(Math.max(0, faixa[1]), mostradas.length - 1) : mostradas.length - 1;
  const ultima = mostradas[ate];
  const primeira = mostradas[de];
  const fig = pd.data?.figuras[sel];
  const nomesMedias = d && !semMedias ? Object.keys(d.medias) : [];
  const corMedia = ["var(--serie-2)", "var(--serie-3)", "var(--serie-4)"];
  const cmpOk = !!(com && cmp.data && cmp.data.com === com);
  const dicaFerramenta = escolhendo
    ? "Replay: clique na barra onde o replay vai começar (Esc cancela)."
    : ferramenta === "horizontal" ? "Clique no preço da linha horizontal (Esc termina)."
      : ferramenta !== "nenhuma" ? (pendente ? "Agora clique no segundo ponto." : `Clique no primeiro ponto da ${ferramenta === "fibo" ? "retração de Fibonacci" : "linha de tendência"}.`)
        : "";

  const lateral = pe.data && pe.data.eventos.length > 0 ? pe.data : null;
  return (
    <>
      <div className={lateral ? "grafico-e-lateral" : undefined}>
      <Painel titulo={`${ticker} — preço`}
              subtitulo={d ? `barras de ${INTERVALOS.find((x) => x.id === intervalo)?.nome.toLowerCase()} · histórico desde ${mostradas.length ? quando(velasTodas[0].time, false) : "—"} (${d.alcance ?? ""}) — role para a esquerda para ver o passado${d.fuso ? ` · horário ${d.fuso === "UTC" ? "UTC" : "de Nova York"}` : ""}${invertido ? " · invertido (de ponta-cabeça)" : ""} · gráfico TradingView Lightweight Charts` : "carregando…"}
              acoes={
                <div className="seletores-grafico">
                  <Chips nome="tempo gráfico (cada barra)" opcoes={IDS_INTERVALO} valor={intervalo} onChange={escolherIntervalo}
                         rotulo={(i) => INTERVALOS.find((x) => x.id === i)?.nome ?? i} />
                  <Chips nome="janela visível" opcoes={JANELAS} valor={janela} onChange={escolherJanela} rotulo={(j) => (j === "tudo" ? "Tudo" : j)} />
                </div>
              }>
        <BarraFerramentas
          tipo={tipo} setTipo={setTipo} escala={escalaEfetiva} setEscala={setEscala} invertido={invertido} setInvertido={setInvertido}
          perfil={perfilAtivo} setPerfil={setPerfilAtivo} regioes={regioesAtivas} setRegioes={setRegioesAtivas} iguais={iguaisAtivos} setIguais={setIguaisAtivos} grade={grade} setGrade={setGrade} comparando={com} comparar={setCom} sugestoes={sugestoes(ticker)}
          ferramenta={ferramenta} setFerramenta={escolherFerramenta} nDesenhos={desenhos.length}
          desfazer={() => setDesenhos((ds) => ds.slice(0, -1))} apagarTudo={() => setDesenhos([])}
          replayAtivo={!!replay || escolhendo} iniciarReplay={alternarReplay} baixarCsv={baixarCsv} />
        {dicaFerramenta && <div className="dica-ferramenta" role="status">{dicaFerramenta}</div>}
        <div className={`area-grafico${ferramenta !== "nenhuma" || escolhendo ? " desenhando" : ""}`} ref={caixa}>
          <div className="legenda-grafico" aria-hidden>
            {ultima && primeira && (
              <span className="num">
                <b>{preco(ultima.close, casasCambio(ticker) ?? undefined)}</b>{" "}
                <span className={ultima.close >= primeira.open ? "var-pos" : "var-neg"}>
                  {pct(ultima.close / primeira.open - 1, 1, true)} {replay ? `até ${quando(ultima.time, !!d?.intraday)}` : `de ${quando(primeira.time, !!d?.intraday)} a ${quando(ultima.time, !!d?.intraday)}`}
                </span>
              </span>
            )}
            {nomesMedias.map((nm, i) => <span key={nm} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
              <i style={{ width: 12, height: 2, background: corMedia[i % 3], display: "inline-block" }} />{nm}</span>)}
            {cmpOk && cmp.data && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                <i style={{ width: 12, height: 2, background: "var(--serie-2)", display: "inline-block" }} />
                {cmp.data.com} <span className="num">{pct(cmp.data.retorno_b, 1, true)}</span>
              </span>
            )}
            {regioesAtivas && rg.data && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }} title={rg.data.nota}>
                <i className="amostra amostra-regiao" /> regiões ({rg.data.meses === 12 ? "1 ano" : `${rg.data.meses}m`})
                <i className="amostra amostra-vazio" /> vazios
              </span>
            )}
            {iguaisAtivos && ig.data && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }} title={ig.data.nota}>
                <i className="amostra amostra-iguais" /> topos/fundos iguais de pé ({ig.data.de_pe.length})
                <i className="amostra amostra-iguais-tocado" /> tocados ({ig.data.tocados.length})
              </span>
            )}
            {iguaisAtivos && ig.isLoading && <span className="apagado">procurando topos e fundos iguais…</span>}
            {iguaisAtivos && ig.error && <span className="apagado">topos e fundos iguais indisponíveis agora</span>}
            {regioesAtivas && rg.isLoading && <span className="apagado">montando as regiões…</span>}
            {regioesAtivas && rg.error && <span className="apagado">regiões indisponíveis agora</span>}
            {semMedias && d && Object.keys(d.medias).length > 0 && <span className="apagado">médias ocultas na escala {escalaEfetiva === "pct" ? "%" : "base 100"}</span>}
          </div>
        </div>
        {g.error && <div className="erro" role="alert">Não foi possível carregar o gráfico: {(g.error as Error).message}</div>}
        {com && cmp.error && <div className="erro" role="alert">Não foi possível comparar com {com}: {(cmp.error as Error).message}</div>}
      </Painel>
      {lateral && <LateralEventos d={lateral} />}
      </div>

      {com && <PainelComparacao ticker={ticker.toUpperCase()} q={cmp} fechar={() => setCom(null)} />}

      {analise && !replay && <PainelAnalise p={pd.data} carregando={pd.isLoading} erro={pd.error} sel={sel} setSel={setSel}
                                            contexto={ctxQ.data} carregandoCtx={ctxQ.isFetching} erroCtx={ctxQ.error}
                                            limiarCtx={limiarCtx} setLimiarCtx={setLimiarCtx}
                                            selCtx={selCtx} setSelCtx={setSelCtx}
                                            analogos={ana.data} carregandoAnalogos={ana.isLoading} erroAnalogos={ana.error} />}

      {podeAgendar && agendar && (
        <Painel titulo="Agendar esta análise gráfica" subtitulo="Diária, semanal ou mensal — o resultado vira um bilhete na aba Bilhetes"
                acoes={<button className="botao fantasma" onClick={() => setAgendar(false)}>Fechar</button>}>
          <FormAgendamento ativoInicial={ticker.replace("-USD", "")} periodoInicial={periodoAnalise ?? "6m"} />
        </Painel>
      )}

      <div className="barra-inferior" role="toolbar" aria-label={replay ? "Replay de barras" : "Análise gráfica"}>
        {replay ? (
          <>
            <button type="button" className="botao primario" onClick={() => setReplay((r) => r && { ...r, tocando: !r.tocando })}
                    disabled={fim >= n && !replay.tocando}>
              {replay.tocando ? "⏸ Pausar" : "▶ Reproduzir"}
            </button>
            <button type="button" className="botao" onClick={avancar} disabled={fim >= n}>⏭ Avançar 1 barra</button>
            <Chips nome="velocidade do replay" opcoes={VELOCIDADES} valor={String(replay.vel) as (typeof VELOCIDADES)[number]}
                   onChange={(v) => setReplay((r) => r && { ...r, vel: Number(v) })} rotulo={(v) => `${v} barra${v === "1" ? "" : "s"}/s`} />
            <button type="button" className="botao fantasma" onClick={() => { setReplay(null); setEscolhendo(true); }}>Escolher outro início</button>
            <button type="button" className="botao" onClick={() => setReplay(null)}>✕ Sair do replay</button>
            <span className="estado">
              Replay · {ultima ? quando(ultima.time, !!d?.intraday) : "—"} · barra {fim} de {n} · Shift+↓ reproduz/pausa · Shift+→ avança
            </span>
          </>
        ) : (
          <>
            {podeAgendar && (
              <button type="button" className="botao" aria-pressed={agendar} onClick={() => setAgendar((x) => !x)}
                      title="Rodar esta análise gráfica automaticamente: diária, semanal ou mensal">⏰ Agendar</button>
            )}
            {analise ? (
              <>
                <button type="button" className="botao" onClick={() => setAnalise(false)}>✕ Sair da análise gráfica</button>
                <span className="estado">
                  {pd.isLoading ? "analisando…" : fig
                    ? <>Análise gráfica ativa · <b>{fig.nome}</b>{fig.estatistica.p_sobe != null &&
                        <> · subiu {pct(fig.estatistica.p_sobe, 0)} / desceu {pct(fig.estatistica.p_desce, 0)} no histórico</>}</>
                    : "Análise gráfica ativa · nenhuma figura clássica agora (estrutura de topos/fundos desenhada)"}
                </span>
              </>
            ) : (
              <>
                <button type="button" className="botao primario" disabled={!periodoAnalise} onClick={() => { setAnalise(true); setEscolhendo(false); }}
                        title={periodoAnalise ? "" : "A análise gráfica é calibrada em 5 min, 15 min, 1 h, diário e semanal"}>Análise gráfica</button>
                <span className="estado">Reconhece cunhas, triângulos, OCO, topo/fundo duplo… e mostra a proporção histórica de subida × descida.</span>
              </>
            )}
          </>
        )}
      </div>
    </>
  );
}
