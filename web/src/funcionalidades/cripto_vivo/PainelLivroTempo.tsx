// Livro no tempo (sessão 18) — pedido: das leituras de "região de liquidez", a 2 ("onde há ordens paradas no livro"),
// só para cripto. Mapa preço × tempo do livro guardado (blocos de 5 min) e as REGIÕES onde as ordens persistiram.
// Regras dataviz: compra = azul, venda = vermelho (intensidade = dinheiro, sequencial em raiz); região = traço NEUTRO
// (não é compra nem venda por si); sem leitura = fundo cinza, nunca "zero"; tabela no lugar do mapa; dica no mouse.
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { useGuardarLivro, useLivroTempo } from "../../api/cliente";
import type { LivroTempo, PeriodoLivro, RegiaoLivro } from "../../api/tipos";
import { Chips, Painel, useAlternarTabela } from "../../componentes/base";
import { useLargura } from "../../componentes/graficos";
import { dinheiro, pct } from "../../util/formato";
import { comAlfa, lerCores, type Cores } from "../grafico/desenho";
import { prepararTela } from "../liquidez/Mapas";

const PERIODOS: PeriodoLivro[] = ["6h", "24h", "7d", "30d"];
const NOME_PERIODO: Record<PeriodoLivro, string> = { "6h": "6 h", "24h": "24 h", "7d": "7 dias", "30d": "30 dias" };
const CHAVE = "analisegrafica-livro-periodo";
const px = (x: number | null | undefined) =>
  x == null || !Number.isFinite(x) ? "—" : x.toLocaleString("pt-BR", { maximumSignificantDigits: 6 });
const quando = (ms: number | null | undefined, comDia = true) =>
  ms == null ? "—" : new Date(ms).toLocaleString("pt-BR", {
    timeZone: "America/Sao_Paulo", hour: "2-digit", minute: "2-digit", ...(comDia ? { day: "2-digit", month: "2-digit" } : {}),
  });
const NOME_LADO: Record<RegiaoLivro["lado"], string> = { compra: "ordens de compra", venda: "ordens de venda", os_dois: "compra e venda" };

function lerPeriodo(): PeriodoLivro {
  try { const v = localStorage.getItem(CHAVE) as PeriodoLivro | null; return v && PERIODOS.includes(v) ? v : "24h"; } catch { return "24h"; }
}

function useCores(tema: string): Cores | null {
  const [cores, setCores] = useState<Cores | null>(null);
  useEffect(() => {
    const id = requestAnimationFrame(() => setCores(lerCores()));
    return () => cancelAnimationFrame(id);
  }, [tema]);
  return cores;
}

function onde(z: RegiaoLivro): string {
  if (z.onde === "dentro") return "● preço dentro";
  return `${z.onde === "acima" ? "▲ preço acima" : "▼ preço abaixo"} ${pct(Math.abs(z.distancia), 1)}`;
}

// ------------------------------------------------------------------ mapa preço × tempo (canvas: muitas células)
function MapaTempo({ d, cores }: { d: LivroTempo; cores: Cores }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const tela = useRef<HTMLCanvasElement>(null);
  const [foco, setFoco] = useState<{ x: number; y: number; texto: string } | null>(null);
  const H = 360, M = { e: 4, t: 8, b: 22 }, EIXO = 84;
  const plotW = Math.max(120, largura - M.e - EIXO), plotH = H - M.t - M.b;
  const nL = d.bordas.length - 1, lo = d.bordas[0], hi = d.bordas[nL];
  const X = (t: number) => M.e + ((t - d.desde) / (d.ate - d.desde)) * plotW;
  const Y = (p: number) => M.t + (1 - (p - lo) / (hi - lo)) * plotH;

  useEffect(() => {
    const cv = tela.current;
    if (!cv || nL < 1) return;
    const ctx = prepararTela(cv, largura, H);
    ctx.fillStyle = comAlfa(cores.apagado, 0.1);             // sem leitura = fundo cinza (as colunas pintam por cima)
    ctx.fillRect(M.e, M.t, plotW, plotH);
    const max = d.max_celula || 1;
    for (const c of d.colunas) {
      const x0 = X(c.inicio), w = Math.max(1, X(c.fim) - x0 - (X(c.fim) - x0 > 8 ? 1 : 0));   // vão só entre células largas
      ctx.fillStyle = cores.superficie;
      ctx.fillRect(x0, M.t, w, plotH);
      for (let r = 0; r < nL; r++) {
        const vc = c.compra[r] ?? 0, vv = c.venda[r] ?? 0;
        const v = Math.max(vc, vv);
        if (!(v > 0)) continue;
        ctx.fillStyle = comAlfa(vc >= vv ? cores.compra : cores.venda, 0.06 + 0.94 * Math.sqrt(Math.min(1, v / max)));
        const y0 = Y(d.bordas[r + 1]), y1 = Y(d.bordas[r]);
        ctx.fillRect(x0, y0, w, Math.max(1, y1 - y0 - (y1 - y0 > 8 ? 1 : 0)));
      }
    }
    // preço médio de cada coluna (interrompido onde não há leitura)
    ctx.strokeStyle = cores.tinta;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    let fim = -Infinity;
    for (const c of d.colunas) {
      const x = (X(c.inicio) + X(c.fim)) / 2, y = Y(c.meio);
      if (c.inicio - fim > d.coluna_ms * 1.01) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      fim = c.fim;
    }
    ctx.stroke();
    // regiões do livro: bordas tracejadas neutras sobre o mapa inteiro + rótulo direto
    ctx.font = `11px ${getComputedStyle(document.body).fontFamily}`;
    for (const z of d.regioes) {
      const ya = Y(z.ate), yb = Y(z.de);
      ctx.strokeStyle = cores.tinta;
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1;
      for (const y of [ya, yb]) { ctx.beginPath(); ctx.moveTo(M.e, Math.round(y) + 0.5); ctx.lineTo(M.e + plotW, Math.round(y) + 0.5); ctx.stroke(); }
      ctx.setLineDash([]);
      const texto = `região · ${pct(z.persistencia_media, 0)} das leituras`;
      const tx = M.e + plotW - ctx.measureText(texto).width - 6, ty = ya - 4;   // acima da faixa: não cobre o traço
      ctx.lineWidth = 3; ctx.strokeStyle = cores.superficie; ctx.strokeText(texto, tx, ty);
      ctx.fillStyle = cores.tinta; ctx.fillText(texto, tx, ty);
    }
    // eixos: preço à direita, tempo embaixo
    ctx.fillStyle = cores.tinta2;
    ctx.textAlign = "left";
    for (let i = 0; i <= 5; i++) {
      const p = lo + ((hi - lo) * i) / 5;
      ctx.fillText(px(p), M.e + plotW + 6, Y(p) + 4);
    }
    ctx.textAlign = "center";
    const comDia = d.ate - d.desde > 24 * 3_600_000;
    for (let i = 0; i <= 4; i++) {
      const t = d.desde + ((d.ate - d.desde) * i) / 4;
      ctx.fillText(quando(t, comDia), Math.min(Math.max(X(t), M.e + 30), M.e + plotW - 30), H - 6);
    }
    ctx.textAlign = "left";
    // preço de agora
    if (d.preco >= lo && d.preco <= hi) {
      ctx.strokeStyle = cores.tinta2; ctx.setLineDash([2, 3]); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(M.e, Y(d.preco)); ctx.lineTo(M.e + plotW, Y(d.preco)); ctx.stroke(); ctx.setLineDash([]);
    }
  }, [d, cores, largura, nL]);  // eslint-disable-line react-hooks/exhaustive-deps

  const mover = (e: MouseEvent<HTMLCanvasElement>) => {
    const caixa = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - caixa.left, y = e.clientY - caixa.top;
    const t = d.desde + ((x - M.e) / plotW) * (d.ate - d.desde);
    const r = Math.floor((1 - (y - M.t) / plotH) * nL);
    const c = d.colunas.find((k) => t >= k.inicio && t < k.fim);
    if (r < 0 || r >= nL || x > M.e + plotW) { setFoco(null); return; }
    const faixa = `US$ ${px(d.bordas[r])} – ${px(d.bordas[r + 1])}`;
    if (!c) { setFoco({ x, y, texto: `${quando(t)} · ${faixa}: sem leitura (app fechado ou moeda não aberta)` }); return; }
    const partes = [c.compra[r] != null ? `compra ${dinheiro(c.compra[r])}` : null, c.venda[r] != null ? `venda ${dinheiro(c.venda[r])}` : null]
      .filter(Boolean).join(" · ") || "o livro não chegou até aqui";
    setFoco({ x, y, texto: `${quando(c.inicio)}–${quando(c.fim, false)} · ${faixa}: ${partes} (média de ${c.blocos} bloco(s) de 5 min) · preço médio ${px(c.meio)}` });
  };

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <canvas ref={tela} role="img" onMouseMove={mover} onMouseLeave={() => setFoco(null)}
              aria-label={`Livro de ${d.moeda} no tempo: ${d.colunas.length} colunas lidas, ${d.regioes.length} região(ões) onde as ordens persistiram`} />
      {foco && <div className="dica" style={{ position: "absolute", left: Math.min(foco.x + 12, largura - 320), top: foco.y + 12 }}>{foco.texto}</div>}
      <div className="legenda-regioes pequeno" aria-hidden>
        <span><i className="amostra" style={{ background: "var(--compra)" }} /> ordens de compra</span>
        <span><i className="amostra" style={{ background: "var(--venda)" }} /> ordens de venda</span>
        <span><i className="amostra amostra-iguais" /> preço médio</span>
        <span><i className="amostra amostra-regiao" /> região do livro</span>
        <span><i className="amostra" style={{ background: "color-mix(in srgb, var(--apagado) 25%, transparent)" }} /> sem leitura</span>
      </div>
    </div>
  );
}

function TabelaLinhas({ d }: { d: LivroTempo }) {
  const nL = d.bordas.length - 1;
  const media = (r: number, lado: "compra" | "venda") => {
    const v = d.colunas.map((c) => c[lado][r]).filter((x): x is number => x != null);
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  };
  return (
    <div className="tabela-rolagem" style={{ maxHeight: 360 }}>
      <table className="dados">
        <thead><tr><th>Faixa de preço</th><th>Compra parada (média)</th><th>Venda parada (média)</th>
          <th title={`Blocos em que estava forte (${d.parametros.forte_mult}× o típico) ÷ blocos em que o livro chegou até lá`}>Persistência</th>
          <th>Blocos lidos</th></tr></thead>
        <tbody>{Array.from({ length: nL }, (_, k) => nL - 1 - k).map((r) => (
          <tr key={r}>
            <td className="num">{px(d.bordas[r])} – {px(d.bordas[r + 1])}</td>
            <td className="num">{dinheiro(media(r, "compra"))}</td>
            <td className="num">{dinheiro(media(r, "venda"))}</td>
            <td className="num">{d.lido_blocos?.[r] ? pct(d.persistencia?.[r], 0) : "—"}</td>
            <td className="num">{d.lido_blocos?.[r] ?? 0}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function TabelaRegioes({ d, admin }: { d: LivroTempo; admin: boolean }) {
  if (!d.regioes.length) {
    return (
      <p className="nota">
        {d.horas_lidas < d.parametros.medido_min * d.parametros.bloco_min / 60
          ? <>Ainda há pouco livro guardado ({d.horas_lidas.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} h): uma região pede a faixa lida em
              pelo menos {d.parametros.medido_min} blocos de {d.parametros.bloco_min} min. Deixe a moeda aberta{admin ? " ou ligue 📌 Guardar com a tela fechada" : ""}.</>
          : <>Nenhuma faixa teve ordens grandes paradas em pelo menos {pct(d.parametros.persiste_min, 0)} das leituras neste período.</>}
      </p>
    );
  }
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr>
          <th>Região do livro</th><th>Ordens</th>
          <th title={`Em que parte das leituras a faixa tinha ${d.parametros.forte_mult}× ou mais o típico àquela distância do preço (a melhor linha / a média da região)`}>Persistência</th>
          <th>Horas lidas</th>
          <th title="Dinheiro médio parado na região nas leituras em que ela estava forte">Dinheiro quando forte</th>
          <th title="Forte no último bloco de 5 min?">Agora</th>
          <th>Onde está o preço</th>
        </tr></thead>
        <tbody>{d.regioes.map((z, i) => (
          <tr key={i}>
            <td className="num"><i className="amostra amostra-regiao" aria-hidden /> US$ {px(z.de)} – {px(z.ate)}
              <div className="apagado pequeno">de {quando(z.primeira_vez)} a {quando(z.ultima_vez)}</div></td>
            <td>{z.lado !== "venda" && <i className="amostra" style={{ background: "var(--compra)", marginRight: 4 }} aria-hidden />}
              {z.lado !== "compra" && <i className="amostra" style={{ background: "var(--venda)", marginRight: 4 }} aria-hidden />}
              {NOME_LADO[z.lado]}</td>
            <td className="num">{pct(z.persistencia, 0)}<div className="apagado pequeno">média {pct(z.persistencia_media, 0)}</div></td>
            <td className="num">{z.horas_lidas.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} h</td>
            <td className="num">{dinheiro(z.usd_tipico)}</td>
            <td>{z.agora ? "● está lá agora" : "— não no último bloco"}</td>
            <td className="num">{onde(z)}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export function PainelLivroTempo({ moeda, tema, admin }: { moeda: string; tema: string; admin: boolean }) {
  const [periodo, setPeriodoEstado] = useState<PeriodoLivro>(lerPeriodo);
  const setPeriodo = (p: PeriodoLivro) => { setPeriodoEstado(p); try { localStorage.setItem(CHAVE, p); } catch { /* sem armazenamento */ } };
  const q = useLivroTempo(moeda, periodo);
  const guardar = useGuardarLivro(moeda);
  const [tabela, botaoTabela] = useAlternarTabela();
  const cores = useCores(tema);
  const d = q.data?.moeda === moeda ? q.data : undefined;
  return (
    <Painel titulo={`${moeda} — livro no tempo: onde as ordens ficaram paradas`}
            subtitulo={d ? `${d.principio} · livro da Hyperliquid em médias de ${d.parametros.bloco_min} min, guardado por ${d.parametros.reter_dias} dias neste computador` : "carregando…"}
            acoes={<>
              {d && botaoTabela}
              <Chips nome="Período do livro" opcoes={PERIODOS} valor={periodo} onChange={setPeriodo} rotulo={(p) => NOME_PERIODO[p]} />
              {admin && d && (
                <button type="button" className="chip" aria-pressed={d.guardar_sempre} disabled={guardar.isPending}
                        onClick={() => guardar.mutate(!d.guardar_sempre)}
                        title="Continua lendo e guardando o livro desta moeda mesmo com a tela fechada (só enquanto o app estiver aberto). Só o admin muda.">
                  📌 Guardar com a tela fechada
                </button>
              )}
            </>}>
      {q.isLoading && !d && <div className="carregando">Lendo o livro guardado…</div>}
      {q.error && <div className="erro" role="alert">Livro no tempo indisponível agora: {(q.error as Error).message}</div>}
      {guardar.error && <div className="erro" role="alert">{(guardar.error as Error).message}</div>}
      {d && (
        <>
          <p className="pequeno" style={{ margin: "0 0 8px" }}>
            <b>{d.horas_lidas.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} h</b> de livro lido nas últimas {NOME_PERIODO[d.periodo]}{" "}
            ({pct(d.cobertura, 0)} do período){d.primeiro != null && <> · de {quando(d.primeiro)} a {quando(d.ultimo)}</>}
            {" · "}{d.guardar_sempre ? "📌 guardando mesmo com a tela fechada" : "guardado só enquanto a moeda está aberta (e 30 min depois)"}
            {!d.coletor_rodando && <span className="apagado"> · coleta parada neste momento</span>}
          </p>
          {d.colunas.length === 0
            ? <p className="nota">Nenhum livro guardado de {moeda} neste período. A coleta começa quando a moeda é aberta aqui
                (o primeiro bloco de {d.parametros.bloco_min} min aparece em instantes){admin ? "; para guardar com a tela fechada, ligue 📌" : ""}.</p>
            : <>
                {tabela ? <TabelaLinhas d={d} /> : cores && <MapaTempo d={d} cores={cores} />}
                <TabelaRegioes d={d} admin={admin} />
              </>}
          <div className="nota">{d.nota}</div>
        </>
      )}
    </Painel>
  );
}
