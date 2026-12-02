// Aba SOPR: lucro ou prejuízo de quem moveu bitcoins (modelo pronto da BGeometrics), com o preço do
// BTC em cima (painel separado: um eixo por painel), a leitura de hoje e o estudo contra o acaso.
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ColorType, CrosshairMode, LineSeries, LineStyle, PriceScaleMode, createChart,
  type IChartApi, type ISeriesApi, type UTCTimestamp,
} from "lightweight-charts";
import { useSopr } from "../../api/cliente";
import type { LeituraSopr, PontoLinha } from "../../api/tipos";
import { Chips, Numero, Painel } from "../../componentes/base";
import { data as dataBr, num, preco } from "../../util/formato";
import { lerCores, type Cores } from "../grafico/desenho";
import { TabelaEstudo } from "../rsi/AbaRsi";

type Serie = "sopr" | "sth" | "lth";
const NOMES: Record<Serie, { nome: string; cor: string; tinta: keyof Cores; dica: string }> = {
  sopr: { nome: "SOPR", cor: "var(--serie-2)", tinta: "serie2", dica: "todas as moedas que se moveram no dia" },
  sth: { nome: "STH-SOPR", cor: "var(--serie-3)", tinta: "serie3", dica: "detentores de curto prazo (moedas com menos de ~155 dias)" },
  lth: { nome: "LTH-SOPR", cor: "var(--serie-4)", tinta: "serie4", dica: "detentores de longo prazo" },
};
const JANELAS = ["6m", "1a", "2a", "tudo"] as const;
const HORIZONTES = ["30", "90"] as const;

function media7(pts: PontoLinha[]): PontoLinha[] {
  const out: PontoLinha[] = [];
  let soma = 0;
  pts.forEach((p, i) => {
    soma += p.value;
    if (i >= 7) soma -= pts[i - 7].value;
    if (i >= 6) out.push({ time: p.time, value: soma / 7 });
  });
  return out;
}

function Leitura({ l }: { l: LeituraSopr }) {
  const n = NOMES[l.serie];
  return (
    <Numero rotulo={n.nome} valor={num(l.valor, 3)}
            ref_={<>média de 7 dias {num(l.media7, 3)} · <b>{l.lado === "acima" ? "▲ acima de 1 (lucro)" : "▼ abaixo de 1 (prejuízo)"}</b>
              {l.ultimo_cruzamento ? ` há ${l.dias_do_lado} dias (desde ${dataBr(l.ultimo_cruzamento.data)})` : ""}</>}
            dica={n.dica} />
  );
}

/** Sessão 24 (revisão ECC, 3.3): os números do gráfico em canvas — uma linha por semana (a última de cada série). */
function TabelaSopr({ dados, visiveis }: { dados: Partial<Record<Serie, PontoLinha[]>>; visiveis: Serie[] }) {
  const base = dados[visiveis[0]] ?? [];
  const mapas = visiveis.map((k) => new Map((dados[k] ?? []).map((p) => [p.time, p.value])));
  const linhas = base.filter((_, i) => (base.length - 1 - i) % 7 === 0).slice(-104).reverse();
  return (
    <details className="tabela-grafico">
      <summary className="pequeno apagado">Ver os números (uma linha por semana, últimos 2 anos)</summary>
      <div className="tabela-rolagem" style={{ maxHeight: 300 }}>
        <table className="dados compacta">
          <thead><tr><th>Data</th>{visiveis.map((k) => <th key={k}>{NOMES[k].nome}</th>)}</tr></thead>
          <tbody>
            {linhas.map((p) => (
              <tr key={p.time}>
                <td className="num">{dataBr(new Date(p.time * 1000).toISOString().slice(0, 10))}</td>
                {mapas.map((m, j) => { const v = m.get(p.time); return <td key={visiveis[j]} className="num">{v == null ? "—" : num(v, 3)}</td>; })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

// Fica na área Mercado: o SOPR é da blockchain do Bitcoin, termômetro do mercado cripto (não de um ativo).
export function AbaSopr({ tema }: { tema: string }) {
  const q = useSopr();
  const d = q.data;
  const [visiveis, setVisiveis] = useState<Serie[]>(["sopr", "sth"]);  // já selecionadas
  const [suave, setSuave] = useState(true);
  const [janela, setJanela] = useState<(typeof JANELAS)[number]>("1a");
  const [horizonte, setHorizonte] = useState<(typeof HORIZONTES)[number]>("30");
  const caixa = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const linhas = useRef<Map<string, ISeriesApi<"Line">>>(new Map());
  const [cores, setCores] = useState<Cores | null>(null);

  useEffect(() => {
    if (!caixa.current) return;
    const ch = createChart(caixa.current, { autoSize: true, localization: { locale: "pt-BR" } });
    chart.current = ch;
    return () => { ch.remove(); chart.current = null; linhas.current.clear(); };
  }, [d === undefined]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const id = requestAnimationFrame(() => setCores(lerCores()));
    return () => cancelAnimationFrame(id);
  }, [tema]);

  const dados = useMemo(() => {
    if (!d) return null;
    const s: Partial<Record<Serie, PontoLinha[]>> = {};
    for (const k of Object.keys(NOMES) as Serie[]) {
      const pts = d.series[k];
      if (pts) s[k] = suave ? media7(pts) : pts;
    }
    return s;
  }, [d, suave]);

  useEffect(() => {
    const ch = chart.current;
    if (!ch || !d || !dados || !cores) return;
    ch.applyOptions({
      layout: { background: { type: ColorType.Solid, color: cores.superficie }, textColor: cores.tinta2, attributionLogo: true,
        fontFamily: getComputedStyle(document.body).fontFamily },
      grid: { vertLines: { color: cores.grade }, horzLines: { color: cores.grade } },
      rightPriceScale: { borderColor: cores.eixo }, timeScale: { borderColor: cores.eixo }, crosshair: { mode: CrosshairMode.Normal },
    });
    for (const s of linhas.current.values()) ch.removeSeries(s);
    linhas.current.clear();
    const p = ch.addSeries(LineSeries, { color: cores.tinta2, lineWidth: 2, title: "BTC", priceLineVisible: false,
      priceFormat: { type: "custom", formatter: (v: number) => preco(v), minMove: 0.01 } }, 0);
    p.setData(d.preco.map((x) => ({ time: x.time as UTCTimestamp, value: x.value })));
    p.priceScale().applyOptions({ mode: PriceScaleMode.Logarithmic });
    linhas.current.set("preco", p);
    const tempos = (dados.sopr ?? []).map((x) => x.time);
    const um = ch.addSeries(LineSeries, { color: cores.tinta, lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false,
      lastValueVisible: false, crosshairMarkerVisible: false, priceFormat: { type: "custom", formatter: (v: number) => num(v, 3), minMove: 0.001 } }, 1);
    um.setData(tempos.map((t) => ({ time: t as UTCTimestamp, value: 1 })));
    linhas.current.set("um", um);
    for (const k of visiveis) {
      const pts = dados[k];
      if (!pts) continue;
      const s = ch.addSeries(LineSeries, { color: cores[NOMES[k].tinta], lineWidth: 2, title: NOMES[k].nome, priceLineVisible: false,
        priceFormat: { type: "custom", formatter: (v: number) => num(v, 3), minMove: 0.001 } }, 1);
      s.setData(pts.map((x) => ({ time: x.time as UTCTimestamp, value: x.value })));
      linhas.current.set(k, s);
    }
    try { ch.panes()[1]?.setHeight(240); } catch { /* sem painéis redimensionáveis */ }
    const fim = Math.max(tempos[tempos.length - 1] ?? 0, d.preco[d.preco.length - 1]?.time ?? 0);  // o preço vai até hoje
    if (fim) {
      const dias = { "6m": 182, "1a": 365, "2a": 730, tudo: 0 }[janela];
      if (dias) ch.timeScale().setVisibleRange({ from: (fim - dias * 86400) as UTCTimestamp, to: fim as UTCTimestamp });
      else ch.timeScale().fitContent();
    }
  }, [d, dados, cores, visiveis, janela]);

  const alternar = (k: Serie) => setVisiveis((v) => (v.includes(k) ? (v.length > 1 ? v.filter((x) => x !== k) : v) : [...v, k]));
  return (
    <>
      <Painel titulo="SOPR do Bitcoin — quem vendeu, vendeu no lucro ou no prejuízo?"
              subtitulo={d ? `dado até ${dataBr(d.ultimo_dado)} (a fonte publica com alguns dias de atraso) · em cima o preço do BTC (escala log), embaixo o SOPR` : "carregando…"}
              acoes={<Chips nome="janela" opcoes={JANELAS} valor={janela} onChange={setJanela} rotulo={(j) => (j === "tudo" ? "Tudo" : j)} />}>
        <div className="barra-ferramentas">
          <div className="grupo-ferr" role="group" aria-label="Séries">
            {(Object.keys(NOMES) as Serie[]).map((k) => (
              <button key={k} type="button" className="chip" aria-pressed={visiveis.includes(k)} onClick={() => alternar(k)} title={NOMES[k].dica}>
                <i style={{ display: "inline-block", width: 12, height: 2, background: NOMES[k].cor, marginRight: 6, verticalAlign: "middle" }} />{NOMES[k].nome}
              </button>
            ))}
          </div>
          <button type="button" className="chip" aria-pressed={suave} onClick={() => setSuave((x) => !x)}
                  title="Média de 7 dias: o SOPR diário oscila muito; a média mostra a tendência">Média de 7 dias</button>
          <span className="apagado pequeno">linha tracejada = 1 (nem lucro nem prejuízo)</span>
        </div>
        {q.isLoading && <div className="carregando">Buscando o SOPR…</div>}
        {q.error && <div className="erro" role="alert">SOPR indisponível agora: {(q.error as Error).message}</div>}
        {d && <div className="area-grafico" ref={caixa} style={{ height: "min(70vh, 620px)" }} role="img"
                   aria-label={`Preço do bitcoin em cima (escala log) e, embaixo, ${visiveis.map((k) => NOMES[k].nome).join(", ")}${suave ? " (média de 7 dias)" : ""}; janela ${janela === "tudo" ? "toda a história" : janela}. Os números estão em “Ver os números”, logo abaixo.`} />}
        {d && dados && <TabelaSopr dados={dados} visiveis={visiveis} />}
        {d && d.avisos.length > 0 && <div className="nota">{d.avisos.join("; ")}</div>}
      </Painel>

      {d && (
        <Painel titulo="Agora" subtitulo="acima de 1 = moedas movidas no lucro; abaixo = no prejuízo">
          <div className="numeros quebra">{d.leituras.map((l) => <Leitura key={l.serie} l={l} />)}</div>
          <p className="pequeno" style={{ margin: "8px 0 0" }}>
            Como ler: em mercados de alta, o SOPR costuma voltar a 1 e subir de novo (quem comprou não quer vender no
            prejuízo); em mercados de baixa, o 1 costuma travar as altas (quem estava no prejuízo vende ao empatar).
            STH-SOPR abaixo de 1 = compradores recentes vendendo no prejuízo (capitulação de curto prazo). É descrição do
            comportamento, não ordem de compra ou venda — veja abaixo o que aconteceu de fato.
          </p>
        </Painel>
      )}

      {d?.estudo && (
        <Painel titulo="O que aconteceu com o BTC depois de cada cruzamento do 1"
                subtitulo={`desde ${dataBr(d.estudo.inicio)} · comparado com um dia qualquer do mesmo período · custo de ida e volta 0,30%`}
                acoes={<Chips nome="horizonte" opcoes={HORIZONTES} valor={horizonte} onChange={setHorizonte} rotulo={(h) => `${h} dias`} />}>
          <TabelaEstudo sinais={d.estudo.sinais.filter((s) => String(s.horizonte) === horizonte)} base={d.estudo.base[horizonte]} />
          <div className="nota">
            Sinais na média de 7 dias, no dia em que o cruzamento acontece. Com poucos anos de dados públicos grátis, quase tudo
            fica em "poucos casos": o histórico cresce a cada atualização. {d.fonte}
          </div>
        </Painel>
      )}
    </>
  );
}
