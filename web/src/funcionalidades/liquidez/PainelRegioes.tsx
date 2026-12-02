// Regiões de liquidez (sessão 17) — pedido: "o que falta para construir a região de liquidez" → "faça a 1": regiões
// pelo volume negociado em cada faixa de preço, para ações, ETFs e cripto.
// Cores por PAPEL: volume = uma cor só (a mesma do mapa de liquidez); região = faixa neutra (não é compra nem venda);
// vazio = textura (hachura), não cor; preço de agora = a mesma linha tracejada do mapa. Status com ícone + rótulo.
import { useState, type MouseEvent } from "react";
import { useEstudoRegioes, useRegioesLiquidez } from "../../api/cliente";
import type { EstudoRegioes, MesesRegiao, RegioesLiquidez, TesteRegiao, ZonaLiquidez } from "../../api/tipos";
import { Chips, Painel, useAlternarTabela } from "../../componentes/base";
import { useLargura } from "../../componentes/graficos";
import { data as dataBr, dinheiro, num, pct, preco, moedaDe } from "../../util/formato";

export const JANELAS_REGIAO = ["3", "6", "12"] as const;
const ROTULO_JANELA: Record<string, string> = { "3": "3 meses", "6": "6 meses", "12": "1 ano" };
export const CHAVE_MESES = "analisegrafica-regioes-meses";

/** Janela das regiões: a mesma na aba Liquidez e no gráfico (guardada neste navegador). */
export function lerMeses(): MesesRegiao {
  try {
    const v = Number(localStorage.getItem(CHAVE_MESES));
    return v === 3 || v === 6 || v === 12 ? v : 6;
  } catch {
    return 6;
  }
}
function gravarMeses(m: MesesRegiao) {
  try { localStorage.setItem(CHAVE_MESES, String(m)); } catch { /* sem armazenamento */ }
}

const nomeZona = (z: ZonaLiquidez) => (z.tipo === "regiao" ? "Região" : "Vazio");
export function ondeEsta(lado: ZonaLiquidez["lado"], distancia: number): string {
  if (lado === "dentro") return "● preço dentro";
  return `${lado === "acima" ? "▲ preço acima" : "▼ preço abaixo"} ${pct(distancia, 1, true)}`;
}

const VEREDITO = {
  vantagem: { icone: "✓", nome: "vantagem", cor: "var(--bom)" },
  sem_vantagem: { icone: "—", nome: "sem vantagem", cor: "var(--eixo)" },
  poucos: { icone: "?", nome: "poucos casos", cor: "var(--alerta)" },
} as const;
const pontos = (x: number | null | undefined) => (x == null ? "—" : `${x > 0 ? "+" : ""}${num(x * 100, 0)} p.p.`);

// ------------------------------------------------------------------ perfil com as regiões (SVG: 50 faixas)
function PerfilRegioes({ r }: { r: RegioesLiquidez }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const [foco, setFoco] = useState<{ x: number; y: number; texto: string } | null>(null);
  const H = 380, M = { e: 70, d: 8, t: 8, b: 8 }, ROTULOS = 132;
  const plotW = Math.max(80, largura - M.e - M.d - ROTULOS), plotH = H - M.t - M.b;
  const nF = r.perfil.length, lo = r.bordas[0], hi = r.bordas[nF];
  const Y = (p: number) => M.t + (1 - (p - lo) / (hi - lo)) * plotH;
  const max = Math.max(...r.perfil) || 1;
  const zonaDe = (f: number) => r.zonas.find((z) => r.bordas[f] >= z.de - 1e-9 && r.bordas[f + 1] <= z.ate + 1e-9);
  const ticks = Array.from({ length: 6 }, (_, i) => lo + ((hi - lo) * i) / 5);

  const mover = (e: MouseEvent<SVGSVGElement>) => {
    const caixa = e.currentTarget.getBoundingClientRect();
    const y = e.clientY - caixa.top, x = e.clientX - caixa.left;
    const f = Math.floor((1 - (y - M.t) / plotH) * nF);
    if (f < 0 || f >= nF) { setFoco(null); return; }
    const z = zonaDe(f);
    setFoco({ x, y, texto: `${moedaDe(r.ticker)} ${preco(r.bordas[f])} – ${preco(r.bordas[f + 1])}: ${dinheiro(r.perfil[f], false, moedaDe(r.ticker))} negociados `
      + `(${pct(r.perfil[f] / r.total, 1)} da janela)${z ? ` · ${nomeZona(z).toLowerCase()}` : ""}` });
  };

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <svg width={largura} height={H} role="img" onMouseMove={mover} onMouseLeave={() => setFoco(null)}
           aria-label={`Perfil de volume de ${r.ticker} com ${r.zonas.filter((z) => z.tipo === "regiao").length} região(ões) de negociação e ${r.zonas.filter((z) => z.tipo === "vazio").length} vazio(s)`}>
        <defs>
          <pattern id="hachura-vazio" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="var(--apagado)" strokeWidth="1.5" />
          </pattern>
        </defs>
        {/* faixas das zonas, atrás das barras */}
        {r.zonas.map((z, i) => {
          const y0 = Y(z.ate), y1 = Y(z.de);
          return z.tipo === "regiao" ? (
            <g key={i}>
              <rect x={M.e} y={y0} width={plotW + ROTULOS} height={Math.max(1, y1 - y0)} fill="var(--tinta)" opacity={0.07} />
              <line x1={M.e} x2={M.e + plotW + ROTULOS} y1={y0} y2={y0} stroke="var(--tinta-2)" strokeDasharray="4 3" />
              <line x1={M.e} x2={M.e + plotW + ROTULOS} y1={y1} y2={y1} stroke="var(--tinta-2)" strokeDasharray="4 3" />
            </g>
          ) : (
            <rect key={i} x={M.e} y={y0} width={plotW + ROTULOS} height={Math.max(1, y1 - y0)} fill="url(#hachura-vazio)" opacity={0.45} />
          );
        })}
        {r.perfil.map((v, f) => {
          const y0 = Y(r.bordas[f + 1]), y1 = Y(r.bordas[f]);
          const z = zonaDe(f);
          return <rect key={f} x={M.e} y={y0 + 0.5} width={Math.max(v > 0 ? 1 : 0, (v / max) * plotW)} height={Math.max(1, y1 - y0 - 1)}
                       fill="var(--compra)" opacity={z?.tipo === "regiao" ? 0.85 : 0.35} />;
        })}
        {/* eixo de preço */}
        {ticks.map((p) => (
          <text key={p} x={M.e - 6} y={Y(p) + 4} textAnchor="end" fontSize={11} fill="var(--tinta-2)" className="num">{preco(p)}</text>
        ))}
        {/* preço de agora (último fechamento) */}
        {r.preco >= lo && r.preco <= hi && (
          <g>
            <line x1={M.e} x2={M.e + plotW + ROTULOS} y1={Y(r.preco)} y2={Y(r.preco)} stroke="var(--venda)" strokeDasharray="5 4" />
            <text x={M.e + plotW + ROTULOS - 2} y={Y(r.preco) - 4} textAnchor="end" fontSize={11} fill="var(--tinta)"
                  stroke="var(--superficie)" strokeWidth={3} paintOrder="stroke">último {preco(r.preco)}</text>
          </g>
        )}
        {/* rótulo direto de cada zona */}
        {r.zonas.map((z, i) => {
          const meio = (Y(z.ate) + Y(z.de)) / 2;
          return (
            <text key={`r${i}`} x={M.e + plotW + ROTULOS - 2} y={meio + 4} textAnchor="end" fontSize={11}
                  fill={z.tipo === "regiao" ? "var(--tinta)" : "var(--tinta-2)"} fontWeight={z.tipo === "regiao" ? 600 : 400}
                  stroke="var(--superficie)" strokeWidth={3} paintOrder="stroke">
              {nomeZona(z)} · {pct(z.volume_pct, 0)}
            </text>
          );
        })}
      </svg>
      {foco && <div className="dica" style={{ position: "absolute", left: Math.min(foco.x + 12, largura - 300), top: foco.y + 12 }}>{foco.texto}</div>}
      <div className="legenda-regioes pequeno" aria-hidden>
        <span><i className="amostra amostra-volume" /> dinheiro negociado na faixa</span>
        <span><i className="amostra amostra-regiao" /> região (pico de volume)</span>
        <span><i className="amostra amostra-vazio" /> vazio (pouca negociação)</span>
        <span><i className="amostra amostra-agora" /> último fechamento</span>
      </div>
    </div>
  );
}

function TabelaFaixas({ r }: { r: RegioesLiquidez }) {
  return (
    <div className="tabela-rolagem" style={{ maxHeight: 380 }}>
      <table className="dados">
        <thead><tr><th>Faixa de preço</th><th>Dinheiro negociado</th><th>% da janela</th><th>Zona</th></tr></thead>
        <tbody>{r.perfil.map((v, f) => ({ v, f })).reverse().map(({ v, f }) => {
          const z = r.zonas.find((x) => r.bordas[f] >= x.de - 1e-9 && r.bordas[f + 1] <= x.ate + 1e-9);
          return (
            <tr key={f}><td className="num">{preco(r.bordas[f])} – {preco(r.bordas[f + 1])}</td><td className="num">{dinheiro(v, false, moedaDe(r.ticker))}</td>
              <td className="num">{pct(v / r.total, 1)}</td><td>{z ? nomeZona(z) : ""}</td></tr>
          );
        })}</tbody>
      </table>
    </div>
  );
}

function TabelaZonas({ r }: { r: RegioesLiquidez }) {
  if (!r.zonas.length) return <p className="nota">Nenhum pico claro no perfil desta janela: o dinheiro se espalhou sem concentração.</p>;
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr>
          <th>Zona</th><th>Faixa de preço</th>
          <th title="O preço mais negociado dentro da região">Mais negociado</th>
          <th title="Parte do dinheiro da janela que passou nesta faixa">Dinheiro</th>
          <th title="Onde o último fechamento está em relação à zona (distância até a borda mais perto)">Onde está o preço</th>
        </tr></thead>
        <tbody>{r.zonas.map((z, i) => (
          <tr key={i}>
            <td><i className={`amostra ${z.tipo === "regiao" ? "amostra-regiao" : "amostra-vazio"}`} aria-hidden /> <b>{nomeZona(z)}</b>
              {z.forca != null && <span className="apagado pequeno"> {num(z.forca, 1)}× a média por faixa</span>}</td>
            <td className="num">{moedaDe(r.ticker)} {preco(z.de)} – {preco(z.ate)}</td>
            <td className="num">{z.pico != null ? `${moedaDe(r.ticker)} ${preco(z.pico)}` : "—"}</td>
            <td className="num">{pct(z.volume_pct, 1)}</td>
            <td className="num">{ondeEsta(z.lado, z.distancia)}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function LinhaTeste({ t }: { t: TesteRegiao }) {
  const v = VEREDITO[t.veredito];
  return (
    <tr>
      <td>{t.nome}<div className="apagado pequeno">{t.leitura}; leitura clássica: reage {t.esperado > 0 ? "mais" : "menos"}</div></td>
      <td className="num">{t.n}{t.indefinidos > 0 && <div className="apagado pequeno" title="Nenhuma das duas barreiras em 20 pregões">+{t.indefinidos} sem desfecho</div>}</td>
      <td className="num" title={t.ic[0] != null ? `IC 95%: ${pct(t.ic[0], 0)}–${pct(t.ic[1], 0)}` : undefined}>{t.n ? pct(t.p_reagiu, 0) : "—"}</td>
      <td className="num">{pct(t.p_base, 0)}</td>
      <td className="num">{t.n ? pontos(t.diferenca) : "—"}</td>
      <td className="num">{num(t.q, 2)}</td>
      <td className="num">{t.metades.map(pontos).join(" / ")}</td>
      <td title={t.motivo} style={{ textAlign: "left" }}>
        <span className="selo-status" style={{ ["--cor" as string]: v.cor }}><span aria-hidden>{v.icone}</span> {v.nome}</span>
        <div className="apagado pequeno" style={{ whiteSpace: "normal", maxWidth: 260 }}>{t.motivo}</div>
      </td>
    </tr>
  );
}

function Estudo({ e, carregando, erro }: { e: EstudoRegioes | undefined; carregando: boolean; erro: unknown }) {
  return (
    <>
      <h3 className="subtitulo-grafico" style={{ marginTop: 16 }}>
        O que aconteceu depois de chegar — {e?.inicio ? `${dataBr(e.inicio)} a ${dataBr(e.fim)}` : "10 anos"}, contra um nível qualquer
      </h3>
      {carregando && !e && <div className="carregando">Testando as regiões em todo o histórico (leva alguns segundos)…</div>}
      {erro != null && <div className="erro" role="alert">Teste indisponível agora: {(erro as Error).message}</div>}
      {e && (
        <>
          <div className="tabela-rolagem">
            <table className="dados">
              <thead>
                <tr>
                  <th>Onde chegou</th><th>Casos</th>
                  <th title={`Fechou ${num(e.k_atr, 0)} ATR de volta para o lado de onde veio antes de fechar ${num(e.k_atr, 0)} ATR além (até ${e.horizonte} pregões)`}>Reagiu</th>
                  <th title="O mesmo cálculo em todos os níveis do perfil tocados nos mesmos dias, na mesma direção">Um nível qualquer</th>
                  <th>Diferença</th>
                  <th title={`Corrigido (Benjamini-Hochberg) para os ${e.n_testes} testes`}>q</th>
                  <th title="Diferença na 1ª e na 2ª metade do histórico">Metades</th>
                  <th>Leitura</th>
                </tr>
                {(["de_cima", "de_baixo"] as const).map((d) => (
                  <tr key={d} className="linha-base">
                    <td>Um nível qualquer, vindo de {d === "de_cima" ? "cima" : "baixo"} (taxa-base)</td>
                    <td className="num">{e.base[d].n.toLocaleString("pt-BR")}</td><td className="num">{pct(e.base[d].p_reagiu, 0)}</td>
                    <td>—</td><td>—</td><td>—</td><td>—</td><td style={{ textAlign: "left" }}>referência</td>
                  </tr>
                ))}
              </thead>
              <tbody>{e.testes.map((t) => <LinhaTeste key={`${t.tipo}${t.direcao}`} t={t} />)}</tbody>
            </table>
          </div>
          <div className="nota">{e.observacao} As regiões de cada dia usam só os {e.janela_barras} pregões anteriores a ele (sem olhar o futuro).</div>
        </>
      )}
    </>
  );
}

export function PainelRegioes({ ticker }: { ticker: string }) {
  const [meses, setMesesEstado] = useState<MesesRegiao>(lerMeses);
  const setMeses = (m: MesesRegiao) => { setMesesEstado(m); gravarMeses(m); };
  const [tabela, botaoTabela] = useAlternarTabela();
  const q = useRegioesLiquidez(ticker, meses);
  const est = useEstudoRegioes(ticker, meses);
  const r = q.data;
  const regioes = r?.zonas.filter((z) => z.tipo === "regiao") ?? [];
  const perto = regioes.length ? regioes.reduce((a, b) => (Math.abs(b.distancia) < Math.abs(a.distancia) ? b : a)) : null;
  return (
    <Painel titulo="Regiões de liquidez — onde o preço mais negociou e onde quase não negociou"
            subtitulo={r ? `perfil dos ${r.janela_barras} pregões fechados de ${dataBr(r.inicio)} a ${dataBr(r.fim)} · região = pico de volume (preço "aceito"); vazio = trecho de pouca negociação entre duas regiões` : "carregando…"}
            acoes={<>{r && botaoTabela}<Chips nome="janela do perfil" opcoes={JANELAS_REGIAO} valor={String(meses) as (typeof JANELAS_REGIAO)[number]}
                                               onChange={(v) => setMeses(Number(v) as MesesRegiao)} rotulo={(v) => ROTULO_JANELA[v]} /></>}>
      {q.isLoading && !r && <div className="carregando">Montando o perfil…</div>}
      {q.error && <div className="erro" role="alert">Não foi possível montar as regiões: {(q.error as Error).message}</div>}
      {r && (
        <>
          {perto && (
            <p style={{ margin: "0 0 10px" }}>
              Último fechamento <b className="num">{moedaDe(r.ticker)} {preco(r.preco)}</b>: {perto.lado === "dentro"
                ? <>dentro da região <b className="num">{moedaDe(r.ticker)} {preco(perto.de)} – {preco(perto.ate)}</b> ({pct(perto.volume_pct, 0)} do dinheiro da janela).</>
                : <>a região mais perto é <b className="num">{moedaDe(r.ticker)} {preco(perto.de)} – {preco(perto.ate)}</b> ({pct(perto.volume_pct, 0)} do dinheiro
                   da janela); o preço está <b className="num">{pct(Math.abs(perto.distancia), 1)} {perto.lado === "acima" ? "acima" : "abaixo"}</b> dela.</>}
            </p>
          )}
          <div className="grade-paineis">
            <div className="col-5">{tabela ? <TabelaFaixas r={r} /> : <PerfilRegioes r={r} />}</div>
            <div className="col-7"><TabelaZonas r={r} /></div>
          </div>
          <Estudo e={est.data} carregando={est.isLoading} erro={est.error} />
          <div className="nota">
            {r.nota} Para ser avisado quando o preço chegar a uma região, crie o alerta em <b>Carteiras</b> → a carteira → <b>Alertas</b>.
            No gráfico, ligue <b>▦ Regiões de liquidez</b> na barra de ferramentas.
          </div>
        </>
      )}
    </Painel>
  );
}
