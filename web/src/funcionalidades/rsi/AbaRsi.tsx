// Aba RSI: configuração fácil (predefinições + três números), gráfico preço + RSI com as zonas,
// entradas nas zonas e divergências, a leitura de agora e "o que aconteceu depois" contra o acaso.
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  CandlestickSeries, ColorType, CrosshairMode, LineSeries, LineStyle, createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type ISeriesMarkersPluginApi, type SeriesMarker, type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useRsi } from "../../api/cliente";
import { PERIODOS_RSI, ROTULO, type ConfigRsi, type PeriodoRsi, type Rsi, type SinalRsi } from "../../api/tipos";
import { Chips, Numero, Painel, useAlternarTabela } from "../../componentes/base";
import { data as dataBr, num, pct, preco, precoDe, sinalClasse } from "../../util/formato";
import { lerCores, type Cores } from "../grafico/desenho";
import { CamadaDesenhos, EixoTempo, type DesenhoUsuario } from "../grafico/primitivas";

const PADRAO: ConfigRsi = { n: 14, sobrecompra: 70, sobrevenda: 30 };
const HORIZONTES = ["5", "10", "20"] as const;
const NOME_SINAL: Record<string, string> = {
  entrou_sobrevenda: "entrou na sobrevenda", saiu_sobrevenda: "saiu da sobrevenda",
  entrou_sobrecompra: "entrou na sobrecompra", saiu_sobrecompra: "saiu da sobrecompra",
};
// status sempre com ícone + rótulo (regra dataviz: nunca só a cor)
const VEREDITO = {
  vantagem: { icone: "✓", nome: "vantagem", cor: "var(--bom)" },
  sem_vantagem: { icone: "—", nome: "sem vantagem", cor: "var(--eixo)" },
  poucos: { icone: "?", nome: "poucos casos", cor: "var(--alerta)" },
} as const;

function validar(c: ConfigRsi): string | null {
  if (!Number.isInteger(c.n) || c.n < 2 || c.n > 50) return "Período: número inteiro de 2 a 50.";
  if (!(c.sobrevenda >= 5 && c.sobrevenda <= 50)) return "Sobrevenda: de 5 a 50.";
  if (!(c.sobrecompra >= 50 && c.sobrecompra <= 95)) return "Sobrecompra: de 50 a 95.";
  if (c.sobrevenda >= c.sobrecompra) return "A sobrevenda tem de ser menor que a sobrecompra.";
  return null;
}

function lerConfig(): ConfigRsi {
  try {
    const x = JSON.parse(localStorage.getItem("analisegrafica-rsi") ?? "null") as ConfigRsi | null;
    if (x && typeof x === "object" && validar(x) === null) return { n: x.n, sobrecompra: x.sobrecompra, sobrevenda: x.sobrevenda };
  } catch { /* sem armazenamento */ }
  return PADRAO;
}

const igual = (a: ConfigRsi, b: ConfigRsi) => a.n === b.n && a.sobrecompra === b.sobrecompra && a.sobrevenda === b.sobrevenda;

export function AbaRsi({ ticker, tema }: { ticker: string; tema: string }) {
  const [periodo, setPeriodo] = useState<PeriodoRsi>("1a");
  const [cfg, setCfg] = useState<ConfigRsi>(lerConfig);
  const [rascunho, setRascunho] = useState({ n: String(cfg.n), sobrecompra: String(cfg.sobrecompra), sobrevenda: String(cfg.sobrevenda) });
  const [erro, setErro] = useState<string | null>(null);
  const [horizonte, setHorizonte] = useState<(typeof HORIZONTES)[number]>("10");
  const q = useRsi(ticker, periodo, cfg);
  const d = q.data;

  const aplicar = (c: ConfigRsi) => {
    const e = validar(c);
    setErro(e);
    if (e) return;
    setCfg(c);
    setRascunho({ n: String(c.n), sobrecompra: String(c.sobrecompra), sobrevenda: String(c.sobrevenda) });
    try { localStorage.setItem("analisegrafica-rsi", JSON.stringify(c)); } catch { /* sem armazenamento */ }
  };
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    aplicar({ n: Number(rascunho.n), sobrecompra: Number(rascunho.sobrecompra), sobrevenda: Number(rascunho.sobrevenda) });
  };

  return (
    <>
      <Painel titulo={`${ticker} — RSI (Índice de Força Relativa)`}
              subtitulo="Mede a força das altas contra a das baixas nas últimas N barras, de 0 a 100. Velas diárias, só fechadas."
              acoes={<Chips nome="período do RSI" opcoes={PERIODOS_RSI} valor={periodo} onChange={setPeriodo} rotulo={(p) => p} />}>
        <div className="config-rsi">
          <div className="grupo-ferr" role="group" aria-label="Predefinições do RSI">
            {(d?.presets ?? []).map((p) => (
              <button key={p.id} type="button" className="chip" aria-pressed={igual(p, cfg)} title={p.descricao}
                      onClick={() => aplicar({ n: p.n, sobrecompra: p.sobrecompra, sobrevenda: p.sobrevenda })}>{p.nome}</button>
            ))}
          </div>
          <form className="grupo-ferr" onSubmit={enviar} aria-label="Configuração própria do RSI">
            <label className="campo-curto">Barras <input type="number" min={2} max={50} step={1} value={rascunho.n}
              onChange={(e) => setRascunho({ ...rascunho, n: e.target.value })} /></label>
            <label className="campo-curto">Sobrecompra <input type="number" min={50} max={95} value={rascunho.sobrecompra}
              onChange={(e) => setRascunho({ ...rascunho, sobrecompra: e.target.value })} /></label>
            <label className="campo-curto">Sobrevenda <input type="number" min={5} max={50} value={rascunho.sobrevenda}
              onChange={(e) => setRascunho({ ...rascunho, sobrevenda: e.target.value })} /></label>
            <button type="submit" className="botao">Aplicar</button>
          </form>
        </div>
        {erro && <div className="erro" role="alert">{erro}</div>}
        {q.error && <div className="erro" role="alert">Não foi possível calcular o RSI: {(q.error as Error).message}</div>}
        {!d && q.isLoading && <div className="carregando">Calculando o RSI…</div>}
        {d && <GraficoRsi d={d} tema={tema} />}
      </Painel>

      {d?.atual && (
        <Painel titulo="Agora" subtitulo={`no fechamento de ${dataBr(d.ultimo_fechamento)} · RSI(${d.config.n}), zonas ${d.config.sobrevenda}/${d.config.sobrecompra}`}>
          <div className="numeros quebra">
            <Numero rotulo="RSI" valor={num(d.atual.valor, 0)} ref_={<SeloZona zona={d.atual.zona} />} />
            <Numero rotulo="Direção" valor={d.atual.tendencia} ref_="contra 3 barras atrás" />
            <Numero rotulo={d.atual.zona === "neutro" ? "Na zona neutra há" : "Na zona há"}
                    valor={`${d.atual.barras_na_zona} barra${d.atual.barras_na_zona === 1 ? "" : "s"}`} />
            <Numero rotulo="Último cruzamento" valor={d.atual.ultimo_cruzamento ? dataBr(d.atual.ultimo_cruzamento.data) : "—"}
                    ref_={d.atual.ultimo_cruzamento ? NOME_SINAL[d.atual.ultimo_cruzamento.tipo] : ""} />
          </div>
          <p style={{ margin: "8px 0 0" }}>{d.atual.leitura}</p>
          <div className="nota">Zona não é ordem: sobrecompra pode durar semanas numa alta forte. Veja abaixo o que aconteceu de fato depois de cada sinal neste ativo.</div>
        </Painel>
      )}

      {d && (
        <Painel titulo="O que aconteceu depois de cada sinal"
                subtitulo={`${d.historico.barras} pregões desde ${dataBr(d.historico.inicio)} · comparado com um dia qualquer · custo de ida e volta ${pct(d.custo, 2)}`}
                acoes={<Chips nome="horizonte" opcoes={HORIZONTES} valor={horizonte} onChange={setHorizonte} rotulo={(h) => `${h} barras`} />}>
          <TabelaEstudo sinais={d.estudo.sinais.filter((s) => String(s.horizonte) === horizonte)} base={d.estudo.base[horizonte]} />
          <div className="nota">{d.estudo.observacao} Leitura clássica: sobrevenda e divergência de alta → alta; sobrecompra e divergência de baixa → baixa.</div>
        </Painel>
      )}
    </>
  );
}

function SeloZona({ zona }: { zona: "sobrecompra" | "sobrevenda" | "neutro" }) {
  // sessão 24 (revisão ECC, 3.9): ▲/▼ ficam só para a DIREÇÃO (marcas do gráfico, direção esperada); a ZONA do IFR usa
  // ▀ (topo da faixa) e ▄ (fundo) — antes ▲ era "sobrecompra" aqui e "entrou na sobrevenda" na legenda do gráfico
  const x = zona === "sobrecompra" ? { i: "▀", t: "sobrecompra", c: "var(--venda)" }
    : zona === "sobrevenda" ? { i: "▄", t: "sobrevenda", c: "var(--compra)" } : { i: "•", t: "zona neutra", c: "var(--eixo)" };
  return <span className="selo-status" style={{ ["--cor" as string]: x.c }}><span aria-hidden>{x.i}</span> {x.t}</span>;
}

export function TabelaEstudo({ sinais, base }: { sinais: SinalRsi[]; base: { p_sobe: number; media: number; n: number } | undefined }) {
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead>
          <tr>
            <th>Sinal</th><th>Leitura clássica</th><th>Casos</th>
            <th title="Fração dos casos em que o preço estava mais alto depois do horizonte">Subiu depois</th>
            <th>Retorno médio</th><th title="Benjamini-Hochberg: já corrigido pelos testes feitos">q</th>
            <th title="Retorno a mais que um dia qualquer, em cada metade do histórico">Metades</th><th style={{ textAlign: "left" }}>Veredito</th>
          </tr>
          {base && (
            <tr className="linha-base">
              <td>Um dia qualquer (taxa-base)</td><td>—</td><td className="num">{base.n}</td><td className="num">{pct(base.p_sobe, 0)}</td>
              <td className="num">{pct(base.media, 2, true)}</td><td>—</td><td>—</td><td style={{ textAlign: "left" }}>referência</td>
            </tr>
          )}
        </thead>
        <tbody>
          {sinais.map((s) => {
            const v = VEREDITO[s.veredito];
            return (
              <tr key={s.sinal}>
                <td>{s.nome}</td>
                <td className={s.direcao_esperada === "alta" ? "var-pos" : "var-neg"}>{s.direcao_esperada === "alta" ? "▲ alta" : "▼ baixa"}</td>
                <td className="num">{s.n}</td>
                <td className="num" title={s.ic[0] != null ? `IC 95%: ${pct(s.ic[0], 0)}–${pct(s.ic[1], 0)}` : undefined}>{pct(s.p_sobe, 0)}</td>
                <td className="num"><span className={sinalClasse(s.media)}>{pct(s.media, 2, true)}</span></td>
                <td className="num">{num(s.q, 3)}</td>
                <td className="num">{s.metades.map((x) => pct(x, 1, true)).join(" / ")}</td>
                <td title={s.motivo} style={{ textAlign: "left" }}>
                  <span className="selo-status" style={{ ["--cor" as string]: v.cor }}><span aria-hidden>{v.icone}</span> {v.nome}</span>
                  <div className="apagado pequeno" style={{ whiteSpace: "normal", maxWidth: 260 }}>{s.motivo}</div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function GraficoRsi({ d, tema }: { d: Rsi; tema: string }) {
  const caixa = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const velas = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const linha = useRef<ISeriesApi<"Line"> | null>(null);
  const marcas = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const camadas = useRef<{ preco: CamadaDesenhos; rsi: CamadaDesenhos } | null>(null);
  const [cores, setCores] = useState<Cores | null>(null);
  const [tabela, botaoTabela] = useAlternarTabela();
  const eixo = useMemo(() => new EixoTempo(d.velas.map((v) => v.time)), [d.velas]);

  useEffect(() => {
    if (!caixa.current) return;
    const ch = createChart(caixa.current, { autoSize: true, localization: { locale: "pt-BR" } });
    const v = ch.addSeries(CandlestickSeries, {
      borderVisible: false, priceLineVisible: false, priceFormat: { type: "custom", formatter: (v: number) => preco(v), minMove: 0.0001 },
    });
    const l = ch.addSeries(LineSeries, {
      lineWidth: 2, priceLineVisible: false, priceFormat: { type: "custom", formatter: (x: number) => num(x, 0), minMove: 0.01 },
      autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
    }, 1);
    try { ch.panes()[1]?.setHeight(210); } catch { /* sem painéis redimensionáveis */ }
    l.priceScale().applyOptions({ scaleMargins: { top: 0.06, bottom: 0.06 } });  // 0–100 sem sobra acima de 100
    const cp = new CamadaDesenhos(), cr = new CamadaDesenhos();
    v.attachPrimitive(cp);
    l.attachPrimitive(cr);
    chart.current = ch; velas.current = v; linha.current = l; camadas.current = { preco: cp, rsi: cr };
    marcas.current = createSeriesMarkers(v, []);
    return () => { ch.remove(); chart.current = null; };
  }, []);

  // sessão 30: o câmbio com 4 casas na escala de preço
  useEffect(() => {
    velas.current?.applyOptions({ priceFormat: { type: "custom", formatter: precoDe(d.ticker), minMove: 0.000001 } });
  }, [d.ticker]);

  useEffect(() => {
    const id = requestAnimationFrame(() => setCores(lerCores()));
    return () => cancelAnimationFrame(id);
  }, [tema]);

  useEffect(() => {
    const ch = chart.current, v = velas.current, l = linha.current, cam = camadas.current;
    if (!ch || !v || !l || !cam || !cores) return;
    ch.applyOptions({
      layout: { background: { type: ColorType.Solid, color: cores.superficie }, textColor: cores.tinta2, attributionLogo: true,
        fontFamily: getComputedStyle(document.body).fontFamily },
      grid: { vertLines: { color: cores.grade }, horzLines: { color: cores.grade } },
      rightPriceScale: { borderColor: cores.eixo }, timeScale: { borderColor: cores.eixo },
      crosshair: { mode: CrosshairMode.Normal },
    });
    v.applyOptions({ upColor: cores.compra, downColor: cores.venda, wickUpColor: cores.compra, wickDownColor: cores.venda });
    v.setData(d.velas.map((x) => ({ ...x, time: x.time as UTCTimestamp })));
    l.applyOptions({ color: cores.tinta });
    l.setData(d.rsi.map((x) => ({ time: x.time as UTCTimestamp, value: x.value })));
    const niveis: IPriceLine[] = [
      l.createPriceLine({ price: d.config.sobrecompra, color: cores.venda, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "sobrecompra" }),
      l.createPriceLine({ price: d.config.sobrevenda, color: cores.compra, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "sobrevenda" }),
      l.createPriceLine({ price: 50, color: cores.apagado, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: "" }),
    ];
    // entradas nas zonas marcadas no preço (forma + cor; o rótulo vem na dica e na tabela)
    const m: SeriesMarker<Time>[] = d.cruzamentos
      .filter((c) => c.tipo === "entrou_sobrevenda" || c.tipo === "entrou_sobrecompra")
      .map((c) => c.tipo === "entrou_sobrevenda"
        ? { time: c.time as UTCTimestamp, position: "belowBar", color: cores.compra, shape: "arrowUp", size: 0.8 }
        : { time: c.time as UTCTimestamp, position: "aboveBar", color: cores.venda, shape: "arrowDown", size: 0.8 });
    marcas.current?.setMarkers(m);
    const linhas = (campo: "preco" | "rsi"): DesenhoUsuario[] => d.divergencias.map((x, i) => ({
      id: `${campo}${i}`, tipo: "tendencia", cor: x.tipo === "alta" ? cores.compra : cores.venda,
      a: { tempo: x.time_1, preco: campo === "preco" ? x.preco_1 : x.rsi_1 },
      b: { tempo: x.time_2, preco: campo === "preco" ? x.preco_2 : x.rsi_2 },
    }));
    const tintas = { tinta: cores.tinta, tinta2: cores.tinta2, superficie: cores.superficie };
    cam.preco.definir(linhas("preco"), eixo, tintas);
    cam.rsi.definir(linhas("rsi"), eixo, tintas);
    ch.timeScale().fitContent();
    return () => niveis.forEach((p) => { try { l.removePriceLine(p); } catch { /* já removida */ } });
  }, [d, cores, eixo]);

  const ultimo = d.rsi[d.rsi.length - 1];
  const eventos = [
    ...d.cruzamentos.map((c) => ({ quando: c.data, texto: NOME_SINAL[c.tipo], rsi: c.rsi, preco: null as number | null })),
    ...d.divergencias.map((x) => ({ quando: x.confirmada_em, texto: `divergência de ${x.tipo} (fundos/topos em ${dataBr(x.data_1)} e ${dataBr(x.data_2)})`, rsi: x.rsi_2, preco: x.preco_2 })),
  ].sort((a, b) => b.quando.localeCompare(a.quando));
  return (
    <>
      <div className="legenda-externa">
        <span className="num"><b>RSI({d.config.n})</b> {ultimo ? num(ultimo.value, 1) : "—"}</span>
        <span><i className="traco" style={{ borderColor: "var(--venda)" }} /> sobrecompra {d.config.sobrecompra}</span>
        <span><i className="traco" style={{ borderColor: "var(--compra)" }} /> sobrevenda {d.config.sobrevenda}</span>
        <span><span className="var-pos">▲</span> entrou na sobrevenda · <span className="var-neg">▼</span> entrou na sobrecompra</span>
        <span>linhas: divergências (azul de alta, vermelha de baixa) — {d.divergencias.length} em {ROTULO[d.periodo]}</span>
        <span className="espaco" />{botaoTabela}
      </div>
      {tabela ? (
        <div className="tabela-rolagem" style={{ maxHeight: 420 }}>
          <table className="dados">
            <thead><tr><th>Data</th><th>Evento</th><th>RSI</th></tr></thead>
            <tbody>{eventos.map((e, i) => <tr key={i}><td className="num">{dataBr(e.quando)}</td><td>{e.texto}</td><td className="num">{num(e.rsi, 1)}</td></tr>)}</tbody>
          </table>
        </div>
      ) : null}
      <div className="area-grafico" ref={caixa} style={{ display: tabela ? "none" : undefined, height: "min(70vh, 640px)" }} />
    </>
  );
}
