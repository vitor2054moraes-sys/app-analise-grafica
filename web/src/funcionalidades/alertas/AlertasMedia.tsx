// Alertas dos ativos da carteira — média móvel (sessão 16: "alertas quando chega a determinadas médias, como 200, 56,
// 21"), região de liquidez (sessão 17: as regiões do perfil de volume da aba Liquidez) e suporte e resistência (sessão 25:
// "no alerta, pontos de suporte e resistência" — níveis dos topos e fundos da janela). Cada carteira tem as suas
// regras (um ativo ou todos); o servidor confere a cada 5 min com o app aberto e grava UM aviso por ativo, média (ou
// janela da região) e dia. Sessão 27: preço-alvo ("como exemplo, valor de um ativo chegou x") — avisa UMA vez quando o
// ativo sobe (ou cai) até o valor e se desliga — ou, com "toda vez que chegar", avisa de novo depois de o preço voltar para
// o outro lado do alvo (no máximo um aviso por pregão). Sessão 36: medo × ganância ("alerta no medo extremo ou ganância
// extrema") — avisa quando o índice diário do ativo ENTRA no extremo. O aviso descreve uma condição; não diz o que fazer.
// Cores: nada de verde/vermelho (só o Valor de mercado usa); lado com ▲/▼ e sinal; "chegou hoje" com ícone + rótulo.
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useAlertasCarteira, useAvisosMedia, useEstudoMedoCarteira, useMutacoesAlertas } from "../../api/cliente";
import type { AlertasCarteira, AvisoMedia, ComoChegou, DirecaoAlvo, LadosMedo, MediaAgora, NivelSR, RegraMedia, TipoMedia } from "../../api/tipos";
import { Painel } from "../../componentes/base";
import { data, moedaDe, pct, precoDe, precoEm } from "../../util/formato";
import { useIdioma } from "../../util/idioma";
import { ondeEsta } from "../liquidez/PainelRegioes";
import { EstudoExtremos } from "../medo/EstudoExtremos";
import { valorMedo } from "../medo/PainelMedo";

const SUGERIDAS = [200, 100, 56, 50, 21, 9];
const MARGENS = [0, 0.5, 1, 2];
const JANELA: Record<number, string> = { 3: "3 meses", 6: "6 meses", 12: "1 ano" };
/** Nome curto da regra: MM200, MME21, região 6m. (Na região, `periodo` = janela do perfil em meses.) */
const janelaCurta = (periodo: number) => (periodo === 12 ? "1 ano" : `${periodo}m`);
export const nomeMedia = (periodo: number, tipo: TipoMedia) =>
  tipo === "medo" ? "medo × ganância" : tipo === "preco" ? "preço-alvo" : tipo === "regiao" ? `região de liquidez (${janelaCurta(periodo)})`
    : tipo === "sr" ? `suporte/resistência (${janelaCurta(periodo)})` : `${tipo === "simples" ? "MM" : "MME"}${periodo}`;
const cabecalho = (periodo: number, tipo: TipoMedia) => (tipo === "medo" ? "Medo × ganância" : tipo === "preco" ? "Preço-alvo" : tipo === "regiao" ? `Região ${periodo === 12 ? "1a" : `${periodo}m`}`
  : tipo === "sr" ? `Suporte/resist. ${periodo === 12 ? "1a" : `${periodo}m`}` : nomeMedia(periodo, tipo));

const FRASE: Record<ComoChegou, (m: string) => string> = {
  tocou_de_cima: (m) => `chegou à ${m} vindo de cima`,
  tocou_de_baixo: (m) => `chegou à ${m} vindo de baixo`,
  cruzou_para_cima: (m) => `cruzou a ${m} para cima`,
  cruzou_para_baixo: (m) => `cruzou a ${m} para baixo`,
  perto_de_cima: (m) => `chegou perto da ${m}, por cima`,
  perto_de_baixo: (m) => `chegou perto da ${m}, por baixo`,
  entrou_de_cima: (m) => `chegou à ${m} vindo de cima`,
  entrou_de_baixo: (m) => `chegou à ${m} vindo de baixo`,
  atravessou_para_cima: (m) => `atravessou a ${m} para cima`,
  atravessou_para_baixo: (m) => `atravessou a ${m} para baixo`,
  subiu_ate: (m) => `subiu até o ${m}`,
  caiu_ate: (m) => `caiu até o ${m}`,
  entrou_medo_extremo: () => "entrou em medo extremo",
  entrou_ganancia_extrema: () => "entrou em ganância extrema",
};
const CURTO: Record<ComoChegou, string> = {
  tocou_de_cima: "tocou por cima", tocou_de_baixo: "tocou por baixo", cruzou_para_cima: "cruzou para cima",
  cruzou_para_baixo: "cruzou para baixo", perto_de_cima: "perto, por cima", perto_de_baixo: "perto, por baixo",
  entrou_de_cima: "entrou por cima", entrou_de_baixo: "entrou por baixo", atravessou_para_cima: "atravessou para cima",
  atravessou_para_baixo: "atravessou para baixo", subiu_ate: "subiu até o alvo", caiu_ate: "caiu até o alvo",
  entrou_medo_extremo: "entrou em medo extremo", entrou_ganancia_extrema: "entrou em ganância extrema",
};
/** medo × ganância: quais extremos avisam */
const LADOS: Record<LadosMedo, string> = { ambos: "medo extremo ou ganância extrema", medo: "só medo extremo", ganancia: "só ganância extrema" };

// suporte e resistência: o papel sai de onde o preço veio (de cima = suporte; de baixo = resistência)
const FRASE_SR: Partial<Record<ComoChegou, string>> = {
  tocou_de_cima: "chegou ao suporte vindo de cima", cruzou_para_baixo: "rompeu o suporte para baixo",
  perto_de_cima: "chegou perto do suporte, por cima", tocou_de_baixo: "chegou à resistência vindo de baixo",
  cruzou_para_cima: "rompeu a resistência para cima", perto_de_baixo: "chegou perto da resistência, por baixo",
};
const fraseAviso = (a: { como: ComoChegou; periodo: number; tipo: TipoMedia }) =>
  a.tipo === "medo" ? CURTO[a.como] : a.tipo === "preco" ? `${a.como === "caiu_ate" ? "caiu" : "subiu"} até o preço-alvo`
  : a.tipo === "sr" ? `${FRASE_SR[a.como] ?? CURTO[a.como]} (pivôs de ${JANELA[a.periodo] ?? `${a.periodo} meses`})` : FRASE[a.como](nomeMedia(a.periodo, a.tipo));

export const textoAviso = (a: AvisoMedia) =>
  a.tipo === "medo" ? `${a.ticker} entrou em ${a.como === "entrou_medo_extremo" ? "MEDO EXTREMO" : "GANÂNCIA EXTREMA"} no medo × ganância (${valorMedo(a.media)} de 100 no fechamento de ${data(a.dia)})`
  : a.tipo === "preco" ? `${a.ticker} ${a.como === "caiu_ate" ? "caiu" : "subiu"} até o seu preço-alvo de ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.media)} (preço ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.preco)})`
  : a.tipo === "sr" ? `${a.ticker} ${fraseAviso(a)} (nível ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.media)}; preço ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.preco)})`
  : a.tipo === "regiao" && a.faixa_de != null
    ? `${a.ticker} ${FRASE[a.como](nomeMedia(a.periodo, a.tipo))} (região ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.faixa_de)} – ${precoDe(a.ticker)(a.faixa_ate)}; preço ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.preco)})`
    : `${a.ticker} ${FRASE[a.como](nomeMedia(a.periodo, a.tipo))} (média ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.media)}; preço ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.preco)})`;
const nivelAviso = (a: AvisoMedia) =>
  a.tipo === "medo" ? `índice ${valorMedo(a.media)} de 100` : a.tipo === "preco" ? `alvo ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.media)}` : a.tipo === "regiao" && a.faixa_de != null ? `região ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.faixa_de)} – ${precoDe(a.ticker)(a.faixa_ate)}`
    : a.tipo === "sr" ? `nível ${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.media)}` : `${moedaDe(a.ticker)} ${precoDe(a.ticker)(a.media)}`;
const quando = (ts: number) => new Date(ts).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

// ------------------------------------------------------------------ dentro da carteira
function FormNovo({ d, cid }: { d: AlertasCarteira; cid: string }) {
  const { criar } = useMutacoesAlertas();
  const [periodos, setPeriodos] = useState<number[]>([200, 56, 21]);   // as do pedido do usuário já vêm marcadas
  const [outra, setOutra] = useState("");
  const [tipo, setTipo] = useState<TipoMedia>("simples");
  const [alvo, setAlvo] = useState("");
  const [margem, setMargem] = useState(0);
  const opcoes = useMemo(() => [...new Set([...SUGERIDAS, ...periodos])].sort((a, b) => b - a), [periodos]);
  const alternar = (p: number) => setPeriodos((x) => (x.includes(p) ? x.filter((y) => y !== p) : [...x, p]));
  const porOutra = () => {
    const n = Number(outra);
    if (Number.isInteger(n) && n >= d.limites.periodo_min && n <= d.limites.periodo_max && !periodos.includes(n)) setPeriodos((x) => [...x, n]);
    setOutra("");
  };
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (periodos.length) criar.mutate({ cid, periodos, tipo, ticker: alvo || null, margem });
  };
  return (
    <form className="form-alerta" onSubmit={enviar}>
      <div className="linha-form">
        <span className="rotulo">Avisar quando chegar às médias de</span>
        <div role="group" aria-label="Médias, em dias" className="grupo-ferr">
          {opcoes.map((p) => (
            <button key={p} type="button" className="chip" aria-pressed={periodos.includes(p)} onClick={() => alternar(p)}>{p} dias</button>
          ))}
          <input className="campo-curto" inputMode="numeric" value={outra} onChange={(e) => setOutra(e.target.value.replace(/\D/g, ""))}
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); porOutra(); } }}
                 placeholder="outra" aria-label={`Outra média, de ${d.limites.periodo_min} a ${d.limites.periodo_max} dias`} />
          <button type="button" className="botao fantasma pequeno" onClick={porOutra} disabled={!outra}>+ pôr</button>
        </div>
      </div>
      <div className="linha-form">
        <span className="rotulo">Tipo</span>
        <div role="group" aria-label="Tipo da média" className="grupo-ferr">
          <button type="button" className="chip" aria-pressed={tipo === "simples"} onClick={() => setTipo("simples")}
                  title="A mesma MM do gráfico do app">Simples (MM)</button>
          <button type="button" className="chip" aria-pressed={tipo === "exponencial"} onClick={() => setTipo("exponencial")}>Exponencial (MME)</button>
        </div>
        <span className="rotulo">Ativo</span>
        <select value={alvo} onChange={(e) => setAlvo(e.target.value)} aria-label="Para qual ativo">
          <option value="">Todos da carteira (inclusive os que entrarem depois)</option>
          {d.ativos.map((a) => <option key={a.ticker} value={a.ticker}>{a.ticker}</option>)}
        </select>
        <span className="rotulo">Avisar</span>
        <select value={margem} onChange={(e) => setMargem(Number(e.target.value))} aria-label="Quando avisar">
          {MARGENS.map((m) => <option key={m} value={m}>{m === 0 ? "ao tocar a média" : `a até ${String(m).replace(".", ",")}% dela`}</option>)}
        </select>
        <button className="botao primario" type="submit" disabled={criar.isPending || !periodos.length || !d.ativos.length}>Criar alertas</button>
      </div>
      {criar.data && criar.variables?.tipo !== "regiao" && criar.variables?.tipo !== "sr" && <p className="pequeno" role="status">{criar.data.criadas} criado(s){criar.data.ja_existiam ? `; ${criar.data.ja_existiam} já existia(m)` : ""}.</p>}
      {criar.error && criar.variables?.tipo !== "regiao" && criar.variables?.tipo !== "sr" && <div className="erro pequeno" role="alert">{(criar.error as Error).message}</div>}
    </form>
  );
}

/** "110,50", "1.234,5" ou "110.50" → número (o campo aceita o jeito brasileiro e o com ponto). */
const lerValor = (s: string) => { const t = s.trim(); return Number(t.includes(",") ? t.replace(/\./g, "").replace(",", ".") : t); };

/** Preço-alvo: "avisar quando NVDA subir até US$ 150" (PETR4.SA: R$). A direção vem sugerida pelo preço de agora; dá para trocar. */
function FormPreco({ d, cid }: { d: AlertasCarteira; cid: string }) {
  const { criarPreco } = useMutacoesAlertas();
  const [alvo, setAlvo] = useState("");
  const [texto, setTexto] = useState("");
  const [escolhida, setEscolhida] = useState<DirecaoAlvo | null>(null);
  const [repetir, setRepetir] = useState(false);
  const ticker = alvo || d.ativos[0]?.ticker || "";
  const agora = d.ativos.find((a) => a.ticker === ticker)?.preco ?? null;
  const mo = moedaDe(ticker);
  const valor = lerValor(texto);
  const ok = texto !== "" && Number.isFinite(valor) && valor > 0;
  const direcao: DirecaoAlvo = escolhida ?? (ok && agora != null && valor < agora ? "cai" : "sobe");
  const jaPassou = ok && agora != null && (direcao === "sobe" ? agora >= valor : agora <= valor);
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (ok && ticker) criarPreco.mutate({ cid, ticker, valor, direcao, repetir }, { onSuccess: () => { setTexto(""); setEscolhida(null); } });
  };
  return (
    <form className="form-alerta" onSubmit={enviar} aria-label="Alerta de preço-alvo">
      <div className="linha-form">
        <span className="rotulo">Avisar quando</span>
        <select value={ticker} onChange={(e) => { setAlvo(e.target.value); setEscolhida(null); }} aria-label="Ativo do preço-alvo">
          {d.ativos.map((a) => <option key={a.ticker} value={a.ticker}>{a.ticker}</option>)}
        </select>
        <div role="group" aria-label="Avisar quando o preço subir ou cair até o alvo" className="grupo-ferr">
          <button type="button" className="chip" aria-pressed={direcao === "sobe"} onClick={() => setEscolhida("sobe")}>▲ subir até</button>
          <button type="button" className="chip" aria-pressed={direcao === "cai"} onClick={() => setEscolhida("cai")}>▼ cair até</button>
        </div>
        <span className="rotulo">{mo}</span>
        <input className="campo-alvo" inputMode="decimal" value={texto} maxLength={14}
               onChange={(e) => setTexto(e.target.value.replace(/[^\d.,]/g, ""))}
               placeholder={agora != null ? precoDe(ticker)(agora) : "0,00"} aria-label={`Preço-alvo em ${mo}`} />
        <select value={repetir ? "sempre" : "uma"} onChange={(e) => setRepetir(e.target.value === "sempre")} aria-label="Quantas vezes avisar">
          <option value="uma">uma vez</option>
          <option value="sempre">toda vez que chegar</option>
        </select>
        <button className="botao primario" type="submit" disabled={criarPreco.isPending || !ok || !ticker}>Criar alerta de preço</button>
      </div>
      <span className="dica-alvo">
        {agora != null ? <>Preço agora: <b className="num">{mo} {precoDe(ticker)(agora)}</b>{ok && <> · o alvo está <span className="num">{pct(valor / agora - 1, 1, true)}</span> dele</>}</>
          : "Escolha se é para avisar quando o preço subir ou quando cair até o alvo"}
        {repetir ? " · avisa TODA vez que chegar: depois de cada aviso, espera o preço voltar para o outro lado do alvo; no máximo um aviso por pregão"
          : " · avisa UMA vez e se desliga (ligue de novo para outro aviso)"}
      </span>
      {jaPassou && <span className="dica-alvo" role="status">⚠ O preço de agora já está {direcao === "sobe" ? "acima" : "abaixo"} do alvo: o aviso sai na próxima conferência.</span>}
      {criarPreco.data && <p className="pequeno" role="status">{criarPreco.data.criadas ? "Alerta de preço-alvo criado." : "Esse alerta de preço-alvo já existia."}</p>}
      {criarPreco.error && <div className="erro pequeno" role="alert">{(criarPreco.error as Error).message}</div>}
    </form>
  );
}

const TEXTO_JANELA = {
  regiao: { rotulo: <>Avisar quando chegar a uma <b>região de liquidez</b> do perfil de</>, dica: "As regiões da aba Liquidez: picos do volume negociado por faixa de preço",
            nome: "região", aria: "Alerta de região de liquidez", grupo: "Janela do perfil", chegar: "ao chegar na região", botao: "Criar alerta de região" },
  sr: { rotulo: <>Avisar quando chegar a um <b>suporte ou resistência</b> dos topos e fundos de</>,
        dica: "Níveis onde o preço virou antes: topos e fundos (5 pregões de cada lado) da janela; pivôs próximos viram um nível só",
        nome: "suporte e resistência", aria: "Alerta de suporte e resistência", grupo: "Janela dos topos e fundos", chegar: "ao tocar o nível",
        botao: "Criar alerta de suporte e resistência" },
} as const;

function FormJanela({ d, cid, tipo }: { d: AlertasCarteira; cid: string; tipo: "regiao" | "sr" }) {
  const { criar } = useMutacoesAlertas();
  const janelas = d.limites.janelas_regiao?.length ? d.limites.janelas_regiao : [3, 6, 12];
  const [meses, setMeses] = useState(6);
  const [alvo, setAlvo] = useState("");
  const [margem, setMargem] = useState(0);
  const tx = TEXTO_JANELA[tipo];
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    criar.mutate({ cid, periodos: [meses], tipo, ticker: alvo || null, margem });
  };
  return (
    <form className="form-alerta" onSubmit={enviar} aria-label={tx.aria}>
      <div className="linha-form">
        <span className="rotulo" title={tx.dica}>{tx.rotulo}</span>
        <div role="group" aria-label={tx.grupo} className="grupo-ferr">
          {janelas.map((m) => (
            <button key={m} type="button" className="chip" aria-pressed={meses === m} onClick={() => setMeses(m)}>{JANELA[m] ?? `${m} meses`}</button>
          ))}
        </div>
        <span className="rotulo">Ativo</span>
        <select value={alvo} onChange={(e) => setAlvo(e.target.value)} aria-label={`Para qual ativo (${tx.nome})`}>
          <option value="">Todos da carteira (inclusive os que entrarem depois)</option>
          {d.ativos.map((a) => <option key={a.ticker} value={a.ticker}>{a.ticker}</option>)}
        </select>
        <span className="rotulo">Avisar</span>
        <select value={margem} onChange={(e) => setMargem(Number(e.target.value))} aria-label={`Quando avisar (${tx.nome})`}>
          {MARGENS.map((m) => <option key={m} value={m}>{m === 0 ? tx.chegar : `a até ${String(m).replace(".", ",")}% ${tipo === "sr" ? "do nível" : "dela"}`}</option>)}
        </select>
        <button className="botao primario" type="submit" disabled={criar.isPending || !d.ativos.length}>{tx.botao}</button>
      </div>
      {criar.data && criar.variables?.tipo === tipo && (
        <p className="pequeno" role="status">{criar.data.criadas ? `Alerta de ${tx.nome} criado.` : `Esse alerta de ${tx.nome} já existia.`}</p>
      )}
      {criar.error && criar.variables?.tipo === tipo && <div className="erro pequeno" role="alert">{(criar.error as Error).message}</div>}
    </form>
  );
}

function FormMedo({ d, cid }: { d: AlertasCarteira; cid: string }) {
  const { criarMedo } = useMutacoesAlertas();
  const [alvo, setAlvo] = useState("");
  const [lados, setLados] = useState<LadosMedo>("ambos");
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    criarMedo.mutate({ cid, ticker: alvo || null, lados });
  };
  return (
    <form className="form-alerta" onSubmit={enviar} aria-label="Alerta de medo × ganância">
      <div className="linha-form">
        <span className="rotulo" title="O índice de cada fechamento: 0 = medo extremo, 100 = ganância extrema; abaixo de 25 = medo extremo, de 76 para cima = ganância extrema">
          Avisar quando o <b>medo × ganância</b> entrar em</span>
        <div role="group" aria-label="Quais extremos avisam" className="grupo-ferr">
          {(Object.keys(LADOS) as LadosMedo[]).map((l) => (
            <button key={l} type="button" className="chip" aria-pressed={lados === l} onClick={() => setLados(l)}>{LADOS[l]}</button>
          ))}
        </div>
        <span className="rotulo">Ativo</span>
        <select value={alvo} onChange={(e) => setAlvo(e.target.value)} aria-label="Para qual ativo (medo × ganância)">
          <option value="">Todos da carteira (inclusive os que entrarem depois)</option>
          {d.ativos.map((a) => <option key={a.ticker} value={a.ticker}>{a.ticker}</option>)}
        </select>
        <button className="botao primario" type="submit" disabled={criarMedo.isPending || !d.ativos.length}>Criar alerta de medo × ganância</button>
      </div>
      {criarMedo.data && (
        <p className="pequeno" role="status">{criarMedo.data.criadas ? "Alerta de medo × ganância criado." : "Esse alerta já existia: os extremos foram atualizados."}</p>
      )}
      {criarMedo.error && <div className="erro pequeno" role="alert">{(criarMedo.error as Error).message}</div>}
      <EstudoDaCarteira cid={cid} />
    </form>
  );
}

/** Sessão 38: antes de criar o alerta, o que aconteceu depois das entradas nos extremos com os ativos DESTA carteira
 *  juntos. Só calcula quando a pessoa abre. */
function EstudoDaCarteira({ cid }: { cid: string }) {
  const { t } = useIdioma();
  const [aberto, setAberto] = useState(false);
  const q = useEstudoMedoCarteira(cid, aberto);
  return (
    <details onToggle={(e) => setAberto((e.currentTarget as HTMLDetailsElement).open)}>
      <summary className="pequeno">{t("O que aconteceu depois das entradas nos extremos (ativos desta carteira juntos)")}</summary>
      {aberto && <EstudoExtremos q={q} juntos />}
    </details>
  );
}

function Regras({ regras }: { regras: RegraMedia[] }) {
  const { alterar, apagar } = useMutacoesAlertas();
  if (!regras.length) return <p className="nota">Nenhum alerta nesta carteira ainda. Escolha um preço-alvo, as médias (a região de liquidez, ou suporte e resistência) acima e clique em “Criar”.</p>;
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr><th>Ativo</th><th>Alerta</th><th>Avisa</th><th>Ligado</th><th /></tr></thead>
        <tbody>
          {regras.map((r) => (
            <tr key={r.id}>
              <td>{r.ticker ?? <span className="apagado">todos da carteira</span>}</td>
              <td>{r.tipo === "preco"
                ? <><b>Preço-alvo</b> <span className="num">{r.direcao === "cai" ? "▼ cair até" : "▲ subir até"} {moedaDe(r.ticker)} {precoDe(r.ticker)(r.valor ?? 0)}</span>
                    {r.disparado_em && (!r.ligado || (r.repetir && r.armado === false)) && (
                      <span className="apagado pequeno" style={{ display: "block", whiteSpace: "normal" }}>
                        avisou em {quando(Date.parse(r.disparado_em))}
                        {!r.ligado ? " · ligue para avisar de novo" : ` · espera o preço voltar para ${r.direcao === "cai" ? "cima" : "baixo"} do alvo`}
                      </span>)}</>
                : r.tipo === "medo"
                ? <><b>Medo × ganância</b> <span className="apagado pequeno">ao entrar no extremo</span></>
                : r.tipo === "regiao"
                ? <><b>Região de liquidez</b> <span className="apagado pequeno">perfil de {JANELA[r.periodo] ?? `${r.periodo} meses`}</span></>
                : r.tipo === "sr" ? <><b>Suporte e resistência</b> <span className="apagado pequeno">topos e fundos de {JANELA[r.periodo] ?? `${r.periodo} meses`}</span></>
                : <><b>{nomeMedia(r.periodo, r.tipo)}</b> <span className="apagado pequeno">{r.periodo} dias, {r.tipo}</span></>}</td>
              <td>{r.tipo === "preco"
                ? <select value={r.repetir ? "sempre" : "uma"} disabled={alterar.isPending} aria-label={`Quantas vezes avisar (${r.ticker})`}
                          onChange={(e) => alterar.mutate({ id: r.id, repetir: e.target.value === "sempre" })}>
                    <option value="uma">uma vez</option>
                    <option value="sempre">toda vez que chegar</option>
                  </select>
                : r.tipo === "medo"
                ? <select value={(r.direcao as LadosMedo) ?? "ambos"} disabled={alterar.isPending} aria-label={`Quais extremos avisam (${r.ticker ?? "todos"})`}
                          onChange={(e) => alterar.mutate({ id: r.id, lados: e.target.value as LadosMedo })}>
                    {(Object.keys(LADOS) as LadosMedo[]).map((l) => <option key={l} value={l}>{LADOS[l]}</option>)}
                  </select>
                : r.margem ? `a até ${String(r.margem).replace(".", ",")}%` : "ao tocar"}</td>
              <td><label className="pequeno"><input type="checkbox" checked={r.ligado} disabled={alterar.isPending}
                                                    onChange={() => alterar.mutate({ id: r.id, ligado: !r.ligado })} /> {r.ligado ? "ligado" : "desligado"}</label></td>
              <td><button type="button" className="botao fantasma pequeno" disabled={apagar.isPending} onClick={() => apagar.mutate(r.id)}
                          aria-label={`Apagar o alerta ${nomeMedia(r.periodo, r.tipo)} de ${r.ticker ?? "todos"}`}>Apagar</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CelulaRegiao({ m, t }: { m: MediaAgora; t: string }) {
  const mo = moedaDe(t), pr = precoDe(t);
  return (
    <td className="num">
      {m.faixa ? `${mo} ${pr(m.faixa[0])} – ${pr(m.faixa[1])}` : "—"}
      {m.distancia != null && m.lado && <><br /><span className="pequeno" title="Onde o preço de agora está em relação à região mais perto">
        {ondeEsta(m.lado, m.distancia)}</span></>}
      {m.hoje && m.faixa_hoje && <><br /><span className="selo-media" title={`Região ${mo} ${pr(m.faixa_hoje[0])} – ${pr(m.faixa_hoje[1])}`}>● {CURTO[m.hoje]} hoje</span></>}
      {(m.n_regioes ?? 0) > 1 && <><br /><span className="apagado pequeno">a mais perto de {m.n_regioes} regiões</span></>}
      {!m.ligado && <><br /><span className="apagado pequeno">(alerta desligado)</span></>}
    </td>
  );
}

function LinhaNivel({ n, papel, t }: { n: NivelSR | null | undefined; papel: "Suporte" | "Resistência"; t: string }) {
  const mo = moedaDe(t), pr = precoDe(t);
  if (!n) return <span className="apagado pequeno">{papel}: nenhum na janela</span>;
  return (
    <span className="pequeno" title={`${n.toques} pivô(s) neste nível (${n.topos} topo(s), ${n.fundos} fundo(s)); o último em ${data(n.ultimo)}`}>
      {papel === "Suporte" ? "▼" : "▲"} {papel}: <b className="num">{mo} {pr(n.preco)}</b> <span className="num">({pct(-n.distancia, 1, true)})</span>
      {" "}<span className="apagado">· {n.toques} {n.toques === 1 ? "toque" : "toques"}</span>
    </span>
  );
}

function CelulaSR({ m, t }: { m: MediaAgora; t: string }) {
  const mo = moedaDe(t), pr = precoDe(t);
  return (
    <td>
      <LinhaNivel n={m.resistencia} papel="Resistência" t={t} /><br />
      <LinhaNivel n={m.suporte} papel="Suporte" t={t} />
      {m.hoje && m.nivel_hoje != null && <><br /><span className="selo-media" title={`Nível ${mo} ${pr(m.nivel_hoje)}`}>
        ● {FRASE_SR[m.hoje] ?? CURTO[m.hoje]} hoje</span></>}
      {!m.ligado && <><br /><span className="apagado pequeno">(alerta desligado)</span></>}
    </td>
  );
}

function CelulaMedo({ m }: { m: MediaAgora }) {
  const v5 = m.variacao_5;
  return (
    <td className="num">
      <b>{valorMedo(m.media ?? 0)}</b> {m.extremo ? <b>◆ {m.faixa_medo}</b> : m.faixa_medo}
      {v5 != null && <span className="apagado pequeno" title="Variação em 5 pregões"> {v5 > 0 ? "▲" : v5 < 0 ? "▼" : "="}{Math.abs(v5).toFixed(0)}</span>}
      <br /><span className="apagado pequeno">fechamento de {data(m.data_medo)} · avisa {LADOS[(m.direcao as LadosMedo) ?? "ambos"] ?? "nos extremos"}</span>
      {m.hoje && <><br /><span className="selo-media" title="Entrou no extremo neste fechamento">● {CURTO[m.hoje]} neste fechamento</span></>}
      {!m.ligado && <><br /><span className="apagado pequeno">(alerta desligado)</span></>}
    </td>
  );
}

function Celula({ m, t }: { m: MediaAgora | undefined; t: string }) {
  const mo = moedaDe(t), pr = precoDe(t);
  if (!m) return <td className="apagado">—</td>;
  if (m.media == null) return <td className="apagado pequeno">{m.motivo}</td>;
  if (m.tipo === "medo") return <CelulaMedo m={m} />;
  if (m.tipo === "regiao") return <CelulaRegiao m={m} t={t} />;
  if (m.tipo === "sr") return <CelulaSR m={m} t={t} />;
  return (
    <td className="num">
      {mo} {pr(m.media)}
      {m.distancia != null && <><br /><span className="pequeno" title="Onde o preço de agora está em relação à média">
        {m.lado === "acima" ? "▲ preço acima" : "▼ preço abaixo"} {pct(m.distancia, 1, true)}</span></>}
      {m.hoje && <><br /><span className="selo-media" title="Chegou à média neste pregão">● {CURTO[m.hoje]} hoje</span></>}
      {!m.ligado && <><br /><span className="apagado pequeno">(alerta desligado)</span></>}
    </td>
  );
}

function CelulaAlvos({ alvos, t }: { alvos: MediaAgora[]; t: string }) {
  const mo = moedaDe(t), pr = precoDe(t);
  if (!alvos.length) return <td className="apagado">—</td>;
  return (
    <td className="num">
      {alvos.map((m, i) => (
        <span key={i} className="pequeno" style={{ display: "block" }}
              title={m.direcao === "cai" ? "Avisa quando o preço cair até o alvo" : "Avisa quando o preço subir até o alvo"}>
          {m.direcao === "cai" ? "▼" : "▲"} {mo} {pr(m.valor ?? 0)}{m.repetir && <span title="Avisa toda vez que chegar (no máximo 1 por pregão)"> ↻</span>}
          {m.ligado ? (m.repetir && m.armado === false ? <span className="apagado"> · avisou; espera voltar</span>
            : m.distancia != null && <span className="apagado"> · preço {pct(m.distancia, 1, true)} dele</span>)
            : <span className="apagado"> · {m.disparado_em ? "avisou" : "desligado"}</span>}
        </span>
      ))}
    </td>
  );
}

function Situacao({ d, abrir }: { d: AlertasCarteira; abrir: (t: string) => void }) {
  const temAlvo = d.ativos.some((a) => a.medias.some((m) => m.tipo === "preco"));
  const colunas = useMemo(() => {
    const vistas = new Map<string, { periodo: number; tipo: TipoMedia }>();
    d.ativos.forEach((a) => a.medias.forEach((m) => { if (m.tipo !== "preco") vistas.set(`${m.tipo}${m.periodo}`, { periodo: m.periodo, tipo: m.tipo }); }));
    const ordem = (x: { periodo: number; tipo: TipoMedia }) => (x.tipo === "regiao" ? 1 : x.tipo === "sr" ? 2 : x.tipo === "medo" ? 3 : 0);   // médias, regiões, suporte/resistência, medo
    return [...vistas.values()].sort((a, b) => ordem(a) - ordem(b) || b.periodo - a.periodo || a.tipo.localeCompare(b.tipo));
  }, [d]);
  if (!colunas.length && !temAlvo) return null;
  return (
    <>
      <h3>Onde cada ativo está agora</h3>
      <div className="tabela-rolagem">
        <table className="dados">
          <thead><tr><th>Ativo</th><th>Preço</th><th>Faixa do dia</th>{temAlvo && <th>Preço-alvo</th>}{colunas.map((c) => <th key={`${c.tipo}${c.periodo}`}>{cabecalho(c.periodo, c.tipo)}</th>)}</tr></thead>
          <tbody>
            {d.ativos.map((a) => (
              <tr key={a.ticker}>
                <td><button type="button" className="link-ativo" onClick={() => abrir(a.ticker)} title={`Abrir ${a.ticker}`}><b>{a.ticker}</b></button></td>
                <td className="num">{a.preco != null ? precoEm(a.ticker, a.preco) : <span className="apagado">sem cotação agora</span>}</td>
                <td className="num pequeno">{a.minima != null && a.maxima != null ? `${precoDe(a.ticker)(a.minima)} – ${precoDe(a.ticker)(a.maxima)}` : "—"}</td>
                {temAlvo && <CelulaAlvos alvos={a.medias.filter((m) => m.tipo === "preco")} t={a.ticker} />}
                {colunas.map((c) => <Celula key={`${c.tipo}${c.periodo}`} m={a.medias.find((m) => m.periodo === c.periodo && m.tipo === c.tipo)} t={a.ticker} />)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function PainelAlertasCarteira({ cid, abrir }: { cid: string; abrir: (t: string) => void }) {
  const q = useAlertasCarteira(cid);
  const d = q.data;
  return (
    <Painel titulo="Alertas: preço-alvo, médias, região de liquidez, suporte e resistência e medo × ganância"
            subtitulo={`Aviso quando o preço chega ao preço-alvo que você escolheu, a uma média móvel, a uma região de liquidez ou a um suporte/resistência, ou quando o medo × ganância entra no extremo · conferido a cada ${d?.avaliar_min ?? 5} min com o app aberto · só você vê (e no seu e-mail, se você ligar em Alertas → Receber por e-mail)`}>
      {q.isLoading && <p className="apagado">Carregando as médias dos ativos (a primeira vez baixa o histórico de cada um)…</p>}
      {q.error && <div className="erro" role="alert">Não foi possível carregar os alertas: {(q.error as Error).message}</div>}
      {d && (
        <>
          {d.ativos.length === 0 && <p className="nota">Ponha ativos na carteira para criar alertas.</p>}
          {d.ativos.length > 0 && <FormPreco d={d} cid={cid} />}
          <FormNovo d={d} cid={cid} />
          <FormJanela d={d} cid={cid} tipo="regiao" />
          <FormJanela d={d} cid={cid} tipo="sr" />
          <FormMedo d={d} cid={cid} />
          <Regras regras={d.regras} />
          <Situacao d={d} abrir={abrir} />
          {d.avisos.length > 0 && (
            <>
              <h3>Últimos avisos desta carteira</h3>
              <ul className="lista-avisos">
                {d.avisos.slice(0, 10).map((a) => <li key={a.id}><span className="apagado num">{quando(a.ts)}</span> {textoAviso(a)}</li>)}
              </ul>
            </>
          )}
          <p className="nota">
            Média = a dos fechamentos até o pregão anterior (a mesma MM do gráfico do app; a MME usa os 10 anos de histórico):
            fica fixa durante o pregão. “Chegou” = a faixa do dia passou pela média, ou o preço cruzou a média desde o fechamento
            anterior (inclusive num salto de abertura). Região de liquidez = as da aba Liquidez (picos do volume negociado
            por faixa de preço), montadas com os pregões até o anterior; “chegou” = a faixa do dia entrou na região vindo de
            fora, ou o preço a atravessou. Suporte e resistência = topos e fundos da janela (5 pregões de cada lado,
            conhecidos só 5 pregões depois), com os próximos juntos num nível; abaixo do preço é suporte, acima é resistência
            (um topo rompido passa a ser suporte); “chegou” = como na média. Preço-alvo = avisa UMA vez quando o preço de
            agora, ou a máxima (mínima) do pregão depois de o alerta ser ligado, chega ao valor; aí o alerta se desliga — ou, com
            “toda vez que chegar” (↻), avisa de novo depois de o preço voltar para o outro lado do alvo, no máximo uma vez por
            pregão. Medo × ganância = o índice de cada FECHAMENTO do ativo (só os componentes que têm série; o mesmo da
            coluna da carteira): avisa quando ele ENTRA em medo extremo (abaixo de 25) ou ganância extrema (76 ou mais) —
            ficar lá por semanas é um aviso só, sair e voltar é outro; se o app estava fechado no dia, o aviso sai depois
            com a data em que entrou (até 7 dias); só conta o que aconteceu depois de o alerta ser criado. Um
            aviso por ativo, média (ou janela) e dia; os avisos ficam 90 dias.
            {" "}{d.aviso}
          </p>
        </>
      )}
    </Painel>
  );
}

// ------------------------------------------------------------------ página "Alertas" (todas as carteiras)
function NotificacaoNavegador() {
  const suporta = typeof window !== "undefined" && "Notification" in window;
  const [estado, setEstado] = useState(suporta ? Notification.permission : "denied");
  if (!suporta) return null;
  if (estado === "granted") return <span className="pequeno apagado">✓ avisos também pelo Windows (com o app aberto numa aba)</span>;
  if (estado === "denied") return <span className="pequeno apagado">Notificações do navegador bloqueadas (libere nas configurações do site para receber pelo Windows)</span>;
  return (
    <button type="button" className="botao fantasma pequeno" onClick={() => Notification.requestPermission().then(setEstado)}>
      Avisar também pelo Windows
    </button>
  );
}

export function PaginaAlertas({ abrir, irCarteira }: { abrir: (t: string) => void; irCarteira: (cid: string) => void }) {
  const q = useAvisosMedia();
  const { vistos } = useMutacoesAlertas();
  const d = q.data;
  return (
    <Painel titulo="Avisos de preço-alvo, média, região e suporte/resistência" subtitulo={d ? `${d.nao_vistos} não visto(s) · ficam ${d.reter_dias} dias` : "carregando…"}
            acoes={<>
              <NotificacaoNavegador />
              {d && d.nao_vistos > 0 && <button type="button" className="botao pequeno" disabled={vistos.isPending} onClick={() => vistos.mutate(undefined)}>Marcar todos como vistos</button>}
            </>}>
      {q.error && <div className="erro" role="alert">{(q.error as Error).message}</div>}
      {d && d.disparos.length === 0 && (
        <p className="nota">Nenhum aviso ainda. Crie os alertas em <b>Carteiras</b> → a carteira → <b>Alertas</b> (ex.: um preço-alvo, médias de 200, 56 e 21 dias, a região de liquidez ou suporte e resistência).</p>
      )}
      {d && d.disparos.length > 0 && (
        <div className="tabela-rolagem">
          <table className="dados">
            <thead><tr><th>Quando</th><th>Ativo</th><th>Aviso</th><th>Alvo, média, região ou nível</th><th>Preço</th><th>Carteira</th></tr></thead>
            <tbody>
              {d.disparos.map((a) => (
                <tr key={a.id} className={a.visto ? "" : "nao-visto"}>
                  <td className="num">{a.visto ? "" : <span className="selo-media" title="Não visto">●</span>} {quando(a.ts)}<br /><span className="apagado pequeno">pregão {data(a.dia)}</span></td>
                  <td><button type="button" className="link-ativo" onClick={() => abrir(a.ticker)} title={`Abrir ${a.ticker}`}><b>{a.ticker}</b></button></td>
                  <td>{fraseAviso(a)}</td>
                  <td className="num">{nivelAviso(a)}</td>
                  <td className="num">{precoEm(a.ticker, a.preco)}</td>
                  <td>{a.carteira_id ? <button type="button" className="link-linha" onClick={() => irCarteira(a.carteira_id as string)}>{a.carteira}</button>
                    : <span className="apagado">carteira apagada</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="nota">Aviso de condição (o preço chegou ao alvo, à média, à região ou a um suporte/resistência), não recomendação de compra ou venda.</p>
    </Painel>
  );
}

// ------------------------------------------------------------------ aviso na tela + notificação do navegador
const CHAVE_NOTIFICADO = "analisegrafica-alerta-media-notificado";

/** Novos avisos desde a última vez que ESTE navegador avisou: aparece na tela e, se permitido, pelo Windows. */
export function useAvisosNovos() {
  const q = useAvisosMedia();
  const [novos, setNovos] = useState<AvisoMedia[] | null>(null);
  useEffect(() => {
    const lista = q.data?.disparos ?? [];
    const ultimo = Number(localStorage.getItem(CHAVE_NOTIFICADO) ?? "0");
    const n = lista.filter((a) => !a.visto && a.id > ultimo);
    if (!n.length) return;
    localStorage.setItem(CHAVE_NOTIFICADO, String(Math.max(...n.map((a) => a.id))));
    setNovos(n);
    if ("Notification" in window && Notification.permission === "granted" && document.visibilityState !== "visible") {
      try {
        new Notification(n.length === 1 ? "Análise Gráfica — alerta" : `Análise Gráfica — ${n.length} alertas`,
                         { body: n.slice(0, 3).map(textoAviso).join("\n"), tag: "analisegrafica-alerta-media" });
      } catch { /* alguns navegadores só notificam por service worker: fica o aviso na tela */ }
    }
  }, [q.data]);
  return { naoVistos: q.data?.nao_vistos ?? 0, novos, fechar: () => setNovos(null) };
}

export function AvisoAlertas({ avisos, fechar, ver }: { avisos: AvisoMedia[]; fechar: () => void; ver: () => void }) {
  return (
    <div className="aviso-uso aviso-alerta" role="alert">
      <span><b>🔔 {avisos.length === 1 ? "Alerta" : `${avisos.length} alertas`}</b>
        {avisos.slice(0, 3).map((a) => <span key={a.id} className="linha-aviso">{textoAviso(a)}</span>)}
        {avisos.length > 3 && <span className="linha-aviso apagado">e mais {avisos.length - 3}…</span>}
      </span>
      <span className="acoes-aviso">
        <button type="button" className="botao pequeno" onClick={() => { ver(); fechar(); }}>Ver alertas</button>
        <button type="button" className="botao primario pequeno" onClick={fechar}>Ok</button>
      </span>
    </div>
  );
}
