// Gestão de risco da operação (sessão 21) — pedido: "deixar mais equipado com ferramentas de traders … dicas de gerência
// de risco para o usuário". A CALCULADORA roda aqui no navegador: capital e risco por operação nunca vão para o servidor
// (ficam só neste navegador). Do servidor vem só o histórico do ativo: toque do stop, alvo × stop numa entrada qualquer,
// gaps e liquidez. Status/dicas com ícone + rótulo; sem compra/venda recomendada (é uma ferramenta de tamanho e risco).
import { useEffect, useMemo, useState } from "react";
import { useEventos, useGestaoRisco } from "../../api/cliente";
import type { GestaoRisco } from "../../api/tipos";
import { Chips, Painel } from "../../componentes/base";
import { casasCambio, dinheiro, moedaDe, pct, preco, precoDe } from "../../util/formato";
import { CHAVE_GESTAO_RISCO } from "../../util/guardado";

type Lado = "compra" | "venda";
// sessão 29: o capital em R$ (para ativos da B3) fica separado do capital em US$; sessão 30: e um capital para cada outra
// moeda de cotação do câmbio (€, ¥…), em `outras`
interface Config { capital: number; capital_brl: number; outras: Record<string, number>; risco: number; lado: Lado; stop: number; alvo: number }
const CHAVE = CHAVE_GESTAO_RISCO;
const PADRAO: Config = { capital: 10_000, capital_brl: 50_000, outras: {}, risco: 1, lado: "compra", stop: 1.5, alvo: 2 };
const RISCOS = ["0.25", "0.5", "1", "2"] as const;
const n2 = (x: number, c = 2) => x.toLocaleString("pt-BR", { maximumFractionDigits: c });

const positivo = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v > 0;

/** O que o navegador guardou é conferido campo a campo (revisão ECC: um `lado` inválido derrubava a tela). */
function lerConfig(): Config {
  try {
    const x: unknown = JSON.parse(localStorage.getItem(CHAVE) ?? "null");
    if (!x || typeof x !== "object") return PADRAO;
    const o = x as Record<string, unknown>;
    return {
      capital: positivo(o.capital) ? o.capital : PADRAO.capital,
      capital_brl: positivo(o.capital_brl) ? o.capital_brl : PADRAO.capital_brl,
      outras: o.outras && typeof o.outras === "object"
        ? Object.fromEntries(Object.entries(o.outras as Record<string, unknown>).filter(([k, v]) => k.length <= 4 && positivo(v)) as [string, number][])
        : {},
      risco: positivo(o.risco) && o.risco <= 20 ? o.risco : PADRAO.risco,
      lado: o.lado === "venda" ? "venda" : "compra",
      stop: positivo(o.stop) ? o.stop : PADRAO.stop,
      alvo: positivo(o.alvo) ? o.alvo : PADRAO.alvo,
    };
  } catch { return PADRAO; }
}

/** P(pelo menos `l` perdas seguidas em `n` operações), cada uma perdendo com probabilidade q (independentes). */
export function chanceSequencia(q: number, l: number, n: number): number {
  if (l <= 0) return 1;
  let est = new Array(l).fill(0);   // est[j] = P(sem sequência de l até aqui, terminando com j perdas seguidas)
  est[0] = 1;
  let atingiu = 0;
  for (let t = 0; t < n; t++) {
    const novo = new Array(l).fill(0);
    for (let j = 0; j < l; j++) {
      const p = est[j];
      if (!p) continue;
      novo[0] += p * (1 - q);
      if (j + 1 >= l) atingiu += p * q; else novo[j + 1] += p * q;
    }
    est = novo;
  }
  return atingiu;
}

const RECUPERA = [10, 20, 30, 40, 50, 75].map((p) => ({ perda: p / 100, alta: 1 / (1 - p / 100) - 1 }));

type Dica = { nivel: "atencao" | "info"; texto: string };
const ICONE = { atencao: { i: "⚠", nome: "atenção", cor: "var(--alerta)" }, info: { i: "ℹ", nome: "para saber", cor: "var(--eixo)" } } as const;

/** Campo numérico que guarda o TEXTO digitado: apagar o campo não vira 0, e valor inválido avisa em vez de calcular. */
function NumeroCampo({ rotulo, valor, onChange, passo, maximo, sufixo }: {
  rotulo: string; valor: number; onChange: (v: number) => void; passo?: number; maximo?: number; sufixo?: string;
}) {
  const [texto, setTexto] = useState(String(valor));
  useEffect(() => { setTexto((t) => (Number(t.replace(",", ".")) === valor ? t : String(valor))); }, [valor]);
  const n = Number(texto.replace(",", "."));
  const valido = texto.trim() !== "" && Number.isFinite(n) && n > 0 && (maximo == null || n <= maximo);
  return (
    <label className="campo" style={{ flex: "1 1 150px" }}>{rotulo}
      <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
        <input type="text" inputMode="decimal" value={texto} step={passo} aria-invalid={!valido}
               onChange={(e) => { setTexto(e.target.value); const v = Number(e.target.value.replace(",", "."));
                                  if (e.target.value.trim() !== "" && Number.isFinite(v) && v > 0 && (maximo == null || v <= maximo)) onChange(v); }}
               style={{ width: "100%" }} />
        {sufixo && <span className="apagado pequeno">{sufixo}</span>}
      </span>
      {!valido && <small className="erro" role="alert">número maior que zero{maximo != null ? ` (até ${maximo})` : ""}</small>}
    </label>
  );
}

export function AbaGestaoRisco({ ticker }: { ticker: string }) {
  const q = useGestaoRisco(ticker);
  const ev = useEventos(ticker);
  const [cfg, setCfg] = useState<Config>(lerConfig);
  const [entradaTxt, setEntrada] = useState<number | null>(null);
  useEffect(() => { try { localStorage.setItem(CHAVE, JSON.stringify(cfg)); } catch { /* sem armazenamento */ } }, [cfg]);
  useEffect(() => setEntrada(null), [ticker]);
  const d = q.data;
  const muda = <K extends keyof Config>(k: K, v: Config[K]) => setCfg((c) => ({ ...c, [k]: v }));
  const mo = moedaDe(ticker) || "US$";   // índice (pontos): a conta em US$
  const capitalAtual = mo === "R$" ? cfg.capital_brl : mo === "US$" ? cfg.capital : (cfg.outras[mo] ?? PADRAO.capital);
  const mudaCapital = (v: number) => setCfg((c) => (mo === "R$" ? { ...c, capital_brl: v } : mo === "US$" ? { ...c, capital: v }
    : { ...c, outras: { ...c.outras, [mo]: v } }));
  const cfgAtivo = { ...cfg, capital: capitalAtual };   // o cálculo usa o capital na moeda do ativo
  const casas = casasCambio(ticker) ?? (d && Math.abs(d.preco) < 1 ? 6 : 2);
  const entradaPadrao = d ? Math.round(d.preco * 10 ** casas) / 10 ** casas : 0;

  return (
    <>
      <Painel titulo={`${ticker} — gestão de risco da operação`}
              subtitulo={d ? `histórico de ${d.inicio.slice(0, 4)} a ${d.fim.slice(0, 4)} · ATR(14) ${preco(d.atr)} (${pct(d.atr_pct, 1)} do preço) · o capital e o risco que você digita ficam só neste navegador` : "carregando…"}>
        {q.isLoading && !d && <div className="carregando">Medindo o histórico do ativo…</div>}
        {q.error && <div className="erro" role="alert">Gestão de risco indisponível agora: {(q.error as Error).message}</div>}
        <div className="linha-campos">
          <NumeroCampo rotulo={mo === "US$" ? "Capital da conta" : `Capital da conta (em ${mo})`} valor={capitalAtual}
                       onChange={mudaCapital} passo={100} sufixo={mo} />
          <fieldset className="campo" style={{ flex: "2 1 260px", border: 0, padding: 0, margin: 0 }}><legend>Risco por operação (perda máxima se o stop for atingido)</legend>
            <span style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <Chips nome="risco por operação" opcoes={RISCOS} valor={(RISCOS as readonly string[]).includes(String(cfg.risco)) ? String(cfg.risco) as (typeof RISCOS)[number] : "1"}
                     onChange={(v) => muda("risco", Number(v))} rotulo={(v) => `${v.replace(".", ",")}%`} />
              <span style={{ width: 90 }}><NumeroCampo rotulo="outro valor" valor={cfg.risco} onChange={(v) => muda("risco", v)} maximo={20} sufixo="%" /></span>
            </span>
          </fieldset>
          <fieldset className="campo" style={{ flex: "1 1 200px", border: 0, padding: 0, margin: 0 }}><legend>Posição</legend>
            <Chips nome="lado da posição" opcoes={["compra", "venda"] as const} valor={cfg.lado} onChange={(v) => muda("lado", v)}
                   rotulo={(v) => (v === "compra" ? "Comprada (long)" : "Vendida (short)")} />
          </fieldset>
        </div>
        {d && (
          <div className="linha-campos" style={{ marginTop: 8 }}>
            <NumeroCampo rotulo="Preço de entrada" valor={entradaTxt ?? entradaPadrao} onChange={(v) => setEntrada(v)} sufixo={mo} />
            <fieldset className="campo" style={{ flex: "2 1 260px", border: 0, padding: 0, margin: 0 }}><legend>Stop (distância em ATR)</legend>
              <Chips nome="stop em ATR" opcoes={d.stops_atr.map(String) as string[]} valor={String(cfg.stop)} onChange={(v) => muda("stop", Number(v))}
                     rotulo={(v) => `${v.replace(".", ",")} ATR`} />
            </fieldset>
            <fieldset className="campo" style={{ flex: "2 1 220px", border: 0, padding: 0, margin: 0 }}><legend>Alvo (em R = múltiplos do risco)</legend>
              <Chips nome="alvo em R" opcoes={d.alvos_r.map(String) as string[]} valor={String(cfg.alvo)} onChange={(v) => muda("alvo", Number(v))}
                     rotulo={(v) => `${v.replace(".", ",")}R`} />
            </fieldset>
          </div>
        )}
        {d && <Resultado d={d} cfg={cfgAtivo} entrada={entradaTxt ?? entradaPadrao} eventos={ev.data?.eventos ?? []} />}
      </Painel>
    </>
  );
}

function Resultado({ d, cfg, entrada, eventos }: { d: GestaoRisco; cfg: Config; entrada: number; eventos: { titulo: string; dias_restantes: number; data_br: string; importancia: string }[] }) {
  const mo = moedaDe(d.ticker) || "US$", pr = precoDe(d.ticker);
  const din = (v: number | null | undefined) => dinheiro(v, false, mo);
  const lado = d.lados[cfg.lado];
  const k = String(cfg.stop), r = String(cfg.alvo);
  const dist = cfg.stop * d.atr;
  const sinal = cfg.lado === "compra" ? 1 : -1;
  const stopPreco = entrada - sinal * dist, alvoPreco = entrada + sinal * cfg.alvo * dist;
  const riscoUsd = (cfg.capital * cfg.risco) / 100;
  const qtdBruta = dist > 0 ? riscoUsd / dist : 0;
  const qtd = d.cripto ? Math.floor(qtdBruta * 10_000) / 10_000 : Math.floor(qtdBruta);
  const valor = qtd * entrada;
  const perda = qtd * dist;
  const est = lado.alvos[k]?.[r];
  const toque = lado.toque[k];
  const outro = d.lados[cfg.lado === "compra" ? "venda" : "compra"].alvos[k]?.[r];
  const qPerda = est?.stop ?? 0.5;
  const gapPula = d.gaps.pulou_stop?.[k]?.[cfg.lado];
  const fatiaVolume = d.volume_dia_mediana ? valor / d.volume_dia_mediana : null;
  const proximos = eventos.filter((e) => e.dias_restantes <= 5);

  const seqs = useMemo(() => [3, 5, 8, 10].map((l) => ({
    l, em20: chanceSequencia(qPerda, l, 20), em50: chanceSequencia(qPerda, l, 50), em100: chanceSequencia(qPerda, l, 100),
    queda: 1 - Math.pow(1 - cfg.risco / 100, l),
  })), [qPerda, cfg.risco]);

  const dicas: Dica[] = [];
  if (cfg.risco > 2) {
    const s8 = seqs.find((x) => x.l === 8)!;
    dicas.push({ nivel: "atencao", texto: `Risco de ${n2(cfg.risco)}% por operação: 8 perdas seguidas (chance de ${pct(s8.em100, 0)} em 100 operações, com a taxa de stop deste par) levariam a conta a ${pct(-s8.queda, 0, true)}.` });
  }
  if (cfg.stop < 1 && toque) dicas.push({ nivel: "atencao", texto: `Stop menor que 1 ATR: o movimento normal de UM pregão já chegou a essa distância em ${pct(toque["1"], 0)} dos dias deste ativo.` });
  if (valor > cfg.capital) dicas.push({ nivel: "atencao", texto: `A posição (${din(valor)}) é maior que o capital: só com alavancagem — a perda no stop continua ${din(perda)}, mas um gap pode passar disso.` });
  else if (valor > 0.25 * cfg.capital) dicas.push({ nivel: "atencao", texto: `A posição é ${pct(valor / cfg.capital, 0)} do capital: concentração alta num ativo só (o stop limita a perda planejada, não o gap).` });
  if (fatiaVolume != null && fatiaVolume > 0.01) dicas.push({ nivel: "atencao", texto: `A posição é ${pct(fatiaVolume, 1)} do dinheiro negociado num dia típico: entrar e sair pode mexer no preço (veja a aba Liquidez).` });
  if (proximos.length) dicas.push({ nivel: "atencao", texto: `Evento em até 5 dias (${proximos.slice(0, 2).map((e) => `${e.titulo} em ${e.data_br}`).join("; ")}): o preço pode abrir além do stop.` });
  if (gapPula != null && gapPula > 0.01) dicas.push({ nivel: "atencao", texto: `Em ${pct(gapPula, 1)} dos pregões a abertura já veio além de um stop de ${n2(cfg.stop)} ATR — nesses dias o stop sai a preço pior.` });
  if (est) dicas.push({ nivel: "info", texto: `Numa entrada QUALQUER deste ativo, com esse stop e esse alvo, o resultado médio foi ${n2(est.expectativa_r, 2)} R por operação${outro ? ` (no lado oposto: ${n2(outro.expectativa_r, 2)} R — a diferença é a tendência do período, não habilidade)` : ""}. Um setup só agrega se bater isso (aba Setups).` });
  dicas.push({ nivel: "info", texto: "O tamanho da posição sai da perda máxima aceita (risco ÷ distância do stop), não do valor que se quer investir." });
  dicas.push({ nivel: "info", texto: "Stop definido ANTES de entrar e não afastado depois; a perda de cada operação fica do mesmo tamanho (1R)." });

  return (
    <>
      <div className="resumo-valor" style={{ marginTop: 14 }}>
        <div><small>Tamanho da posição</small><strong className="num">{qtd.toLocaleString("pt-BR", { maximumFractionDigits: d.cripto ? 4 : 0 })}</strong><span className="apagado pequeno">{d.cripto || d.cambio ? "unidades" : "ações"}</span></div>
        <div><small>Valor da posição</small><strong className="num">{din(valor)}</strong><span className="apagado pequeno">{pct(valor / (cfg.capital || 1), 0)} do capital</span></div>
        <div><small>Stop</small><strong className="num">{mo} {pr(stopPreco)}</strong><span className="apagado pequeno">{pct(dist / entrada, 1)} · {n2(cfg.stop)} ATR</span></div>
        <div><small>Alvo</small><strong className="num">{mo} {pr(alvoPreco)}</strong><span className="apagado pequeno">{n2(cfg.alvo)}R · {pct(cfg.alvo * dist / entrada, 1)}</span></div>
        <div><small>Perda se o stop for atingido</small><strong className="num">{din(perda)}</strong><span className="apagado pequeno">{pct(perda / (cfg.capital || 1), 2)} do capital</span></div>
        <div><small>Ganho no alvo</small><strong className="num">{din(perda * cfg.alvo)}</strong></div>
      </div>

      <h3 className="subtitulo-grafico" style={{ marginTop: 16 }}>Dicas de gestão de risco para esta operação</h3>
      <ul className="lista-dicas">
        {dicas.map((x, i) => (
          <li key={i}><span className="selo-status" style={{ ["--cor" as string]: ICONE[x.nivel].cor }}><span aria-hidden>{ICONE[x.nivel].i}</span> {ICONE[x.nivel].nome}</span> {x.texto}</li>
        ))}
      </ul>

      <div className="grade-paineis" style={{ marginTop: 10 }}>
        <div className="col-6">
          <h3 className="subtitulo-grafico">No passado deste ativo: entrada qualquer, stop de {n2(cfg.stop)} ATR</h3>
          <div className="tabela-rolagem">
            <table className="dados">
              <thead><tr><th>Alvo</th><th title={`Em até ${d.horizonte} pregões`}>Alvo primeiro</th><th>Stop primeiro</th><th>Nenhum</th><th title="Resultado médio por operação, em R">Média em R</th></tr></thead>
              <tbody>{d.alvos_r.map((rr) => {
                const x = lado.alvos[k]?.[String(rr)];
                return (
                  <tr key={rr} className={String(rr) === r ? "linha-base" : undefined}>
                    <td>{n2(rr)}R{String(rr) === r ? " ◂" : ""}</td>
                    <td className="num">{pct(x?.alvo, 0)}</td><td className="num">{pct(x?.stop, 0)}</td><td className="num">{pct(x?.nenhum, 0)}</td>
                    <td className="num">{x ? `${x.expectativa_r > 0 ? "+" : ""}${n2(x.expectativa_r, 2)} R` : "—"}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          </div>
          {toque && <p className="pequeno">O preço andou {n2(cfg.stop)} ATR contra a posição em <b>{pct(toque["1"], 0)}</b> dos casos em 1 pregão,
            <b> {pct(toque["5"], 0)}</b> em 5 e <b>{pct(toque["20"], 0)}</b> em 20.</p>}
        </div>
        <div className="col-6">
          <h3 className="subtitulo-grafico">Sequência de perdas (stop primeiro em {pct(qPerda, 0)} das vezes)</h3>
          <div className="tabela-rolagem">
            <table className="dados">
              <thead><tr><th>Perdas seguidas</th><th>em 20 operações</th><th>em 50</th><th>em 100</th><th title={`Com ${n2(cfg.risco)}% de risco por operação`}>Conta cai</th></tr></thead>
              <tbody>{seqs.map((x) => (
                <tr key={x.l}><td>{x.l} ou mais</td><td className="num">{pct(x.em20, 0)}</td><td className="num">{pct(x.em50, 0)}</td>
                  <td className="num">{pct(x.em100, 0)}</td><td className="num">{pct(-x.queda, 1, true)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <h3 className="subtitulo-grafico" style={{ marginTop: 10 }}>Quanto é preciso para recuperar</h3>
          <p className="pequeno" style={{ margin: 0 }}>{RECUPERA.map((x) => `−${pct(x.perda, 0)} pede +${pct(x.alta, 0)}`).join(" · ")}</p>
        </div>
      </div>
      <p className="nota">
        Gaps: metade dos pregões abre a até {n2(d.gaps.p50 ?? 0)} ATR do fechamento anterior; 1 em 100 abre além de {n2(d.gaps.p99 ?? 0)} ATR
        (maior queda na abertura: {n2(d.gaps.maior_baixa ?? 0)} ATR).
        {fatiaVolume != null && <> Dinheiro negociado num dia típico: {din(d.volume_dia_mediana)} — a posição é {pct(fatiaVolume, 3)} disso.</>}
        {" "}{d.nota}
      </p>
    </>
  );
}
