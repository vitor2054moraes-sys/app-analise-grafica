// Relatório de CONDIÇÕES da carteira (sessão 12): o que vale hoje, o que mudou desde o último relatório e o que
// aconteceu depois dessas condições no passado do próprio ativo, contra um dia qualquer. Nunca "compre/venda".
// Status sempre com ícone + rótulo (regra dataviz); as condições escolhidas ficam só neste navegador.
import { useEffect, useState } from "react";
import { useConfigLocal, useMutacoesAgenda, useRelatorioCarteira } from "../../api/cliente";
import type { ComparaRelatorio, CondicaoAtivo, EstudoCondicao, RelatorioCarteira as Rel } from "../../api/tipos";
import { Chips, Estado, Painel } from "../../componentes/base";
import { pct, preco } from "../../util/formato";
import { chaveRelatorio } from "../../util/guardado";

// a ordem dos chips; `padrao` = já escolhida quando a pessoa ainda não escolheu (igual a relatorio_carteira.PADRAO)
const PRONTAS = [
  { id: "abaixo_mm200", nome: "Abaixo da média de 200", padrao: true },
  { id: "abaixo_mm56", nome: "Abaixo da média de 56", padrao: true },
  { id: "abaixo_mm21", nome: "Abaixo da média de 21", padrao: true },
  { id: "abaixo_mm50", nome: "Abaixo da média de 50", padrao: false },
  { id: "rsi_sobrevenda", nome: "RSI abaixo de 30", padrao: true },
  { id: "rsi_sobrecompra", nome: "RSI acima de 70", padrao: true },
  { id: "queda_20", nome: "20%+ abaixo da máxima de 1 ano", padrao: true },
];
// sessão 18: as médias de 56 e 21 entram uma vez nas escolhas já guardadas (quem tirou depois, continua sem)
const NOVAS_V2 = ["abaixo_mm56", "abaixo_mm21"];
const VERSAO_ESCOLHA = 2;
const COMPARAR: ComparaRelatorio[] = ["dia", "semana", "mes"];
const NOME_COMPARAR: Record<ComparaRelatorio, string> = { dia: "Desde ontem", semana: "Desde a semana passada", mes: "Desde o mês passado" };
const VEREDITO: Record<string, { icone: string; nome: string; classe: string }> = {
  diferente: { icone: "≠", nome: "diferente de um dia qualquer", classe: "selo-diferente" },
  igual: { icone: "≈", nome: "igual a um dia qualquer", classe: "selo-igual" },
  poucos: { icone: "?", nome: "poucos casos", classe: "selo-poucos" },
};

interface Escolha { comparar: ComparaRelatorio; condicoes: string[]; regras: string[]; v?: number }
const PADRAO: Escolha = { comparar: "semana", condicoes: PRONTAS.filter((p) => p.padrao).map((p) => p.id), regras: [], v: VERSAO_ESCOLHA };

function lerEscolha(cid: string): Escolha {
  try {
    const x = JSON.parse(localStorage.getItem(chaveRelatorio(cid)) ?? "null");
    if (!(x && Array.isArray(x.condicoes) && Array.isArray(x.regras) && COMPARAR.includes(x.comparar))) return PADRAO;
    if ((x.v ?? 1) < VERSAO_ESCOLHA) {
      const ordem = PRONTAS.map((p) => p.id);
      const condicoes = [...new Set([...x.condicoes, ...NOVAS_V2])].sort((a, b) => ordem.indexOf(a) - ordem.indexOf(b));
      return { ...x, condicoes, v: VERSAO_ESCOLHA };
    }
    return x;
  } catch { return PADRAO; }
}

function Estado_({ c }: { c: CondicaoAtivo }) {
  if (c.mudou === "entrou") return <span className="estado-cond entrou" title={c.nome}>↗ entrou</span>;
  if (c.mudou === "saiu") return <span className="estado-cond saiu" title={c.nome}>↘ saiu</span>;
  if (c.hoje) return <span className="estado-cond vale" title={c.nome}>● há {c.ha_pregoes}</span>;
  return <span className="apagado" title={`${c.nome}: não vale hoje`}>—</span>;
}

function LinhaEstudo({ e }: { e: EstudoCondicao }) {
  const v = VEREDITO[e.veredito ?? "poucos"];
  if (!e.n) return <li className="pequeno apagado">{e.horizonte} pregões depois: nenhuma vez no histórico.</li>;
  return (
    <li className="pequeno">
      <b>{e.horizonte} pregões depois:</b> subiu em {pct(e.p_sobe, 0)} de {e.n} entradas sem sobreposição (dia qualquer: {pct(e.base_p_sobe, 0)}) ·
      retorno médio {pct(e.media, 1, true)} (dia qualquer {pct(e.base_media, 1, true)}) · queda mediana no caminho{" "}
      {pct(e.queda_mediana, 1, true)} (dia qualquer {pct(e.base_queda_mediana, 1, true)}){" "}
      <span className={`selo ${v.classe}`}>{v.icone} {v.nome}</span>
      <span className="apagado"> — {e.motivo}</span>
    </li>
  );
}

function Corpo({ r, abrir }: { r: Rel; abrir: (t: string) => void }) {
  const validos = r.ativos.filter((a) => !a.erro);
  const observar = validos.flatMap((a) => (a.condicoes ?? []).filter((c) => c.estudo).map((c) => ({ a, c })));
  const rk = r.risco;
  return (
    <>
      <h3>O que mudou ({NOME_COMPARAR[r.comparar].toLowerCase()})</h3>
      {r.mudancas.length === 0 ? <p className="apagado">Nenhuma condição mudou.</p> : (
        <ul className="lista-mudancas">
          {r.mudancas.map((m, i) => (
            <li key={i}><span className={`estado-cond ${m.mudou}`}>{m.mudou === "entrou" ? "↗ entrou em" : "↘ saiu de"}</span>{" "}
              <button type="button" className="link-ativo" onClick={() => abrir(m.ticker)}><b>{m.ticker}</b></button> · {m.condicao}</li>
          ))}
        </ul>
      )}

      <h3>Situação de hoje</h3>
      <div className="tabela-rolagem">
        <table className="dados">
          <thead><tr><th>Ativo</th><th>Preço</th><th>No período</th>{r.condicoes.map((c) => <th key={c.id} title={c.regra}>{c.nome}</th>)}</tr></thead>
          <tbody>
            {r.ativos.map((a) => (
              <tr key={a.ticker}>
                <td><button type="button" className="link-ativo" onClick={() => abrir(a.ticker)} title={`Abrir ${a.ticker}`}><b>{a.ticker}</b></button></td>
                {a.erro ? <td colSpan={2 + r.condicoes.length} className="apagado pequeno">sem dado: {a.erro}</td> : <>
                  <td className="num">{preco(a.preco)}</td>
                  <td className={`num ${(a.variacao_desde ?? 0) > 0 ? "var-pos" : (a.variacao_desde ?? 0) < 0 ? "var-neg" : ""}`}>{pct(a.variacao_desde, 1, true)}</td>
                  {r.condicoes.map((c) => {
                    const x = a.condicoes?.find((y) => y.id === c.id);
                    return <td key={c.id}>{x ? <Estado_ c={x} /> : "—"}</td>;
                  })}
                </>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="pequeno apagado">● vale hoje (há N pregões) · ↗ passou a valer · ↘ deixou de valer · — não vale.</p>

      <h3>O que observar: o que aconteceu depois, no passado de cada ativo</h3>
      {observar.length === 0 ? <p className="apagado">Nenhuma condição vale hoje nem mudou.</p> : (
        <div className="grade-observar">
          {observar.map(({ a, c }) => (
            <article key={`${a.ticker}-${c.id}`} className="cartao-observar">
              <header><button type="button" className="link-ativo" onClick={() => abrir(a.ticker)}><b>{a.ticker}</b></button> — {c.nome}
                <span className="apagado pequeno"> · {c.hoje ? `vale há ${c.ha_pregoes} pregões` : "deixou de valer"} · {c.vezes_no_historico} entradas desde {a.desde_inicio?.slice(0, 4)}</span></header>
              <p className="pequeno apagado" style={{ margin: "2px 0 6px" }}>{c.leitura}</p>
              <ul>{(c.estudo ?? []).map((e) => <LinhaEstudo key={e.horizonte} e={e} />)}</ul>
            </article>
          ))}
        </div>
      )}

      {rk && <>
        <h3>Risco da carteira (pesos iguais, {rk.dias} pregões em comum)</h3>
        <div className="resumo-valor">
          <div><small>Retorno</small><strong className="num">{pct(rk.retorno, 1, true)}</strong></div>
          <div><small>Volatilidade anual</small><strong className="num">{pct(rk.vol_anual, 0)}</strong></div>
          <div><small>Queda máxima</small><strong className="num">{pct(rk.queda_maxima, 1, true)}</strong></div>
          <div><small>Abaixo do pico hoje</small><strong className="num">{pct(rk.queda_atual, 1, true)}</strong></div>
          {rk.apostas_efetivas != null && (
            <div><small>Apostas independentes</small><strong className="num">{rk.apostas_efetivas.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} de {rk.n_ativos}</strong></div>
          )}
        </div>
        {rk.apostas_efetivas != null && (
          <p className="pequeno">Correlação média {rk.correlacao_media?.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}.{" "}
            {rk.pares_altos?.length ? <>Andam quase juntos: {rk.pares_altos.slice(0, 5).map((p) => `${p.a} e ${p.b} (${p.correlacao.toLocaleString("pt-BR", { maximumFractionDigits: 2 })})`).join("; ")}.</>
              : "Nenhum par com correlação acima de 0,8."}{" "}
            <span className="apagado">"Apostas independentes" = quantos ativos a carteira vale se as correlações forem levadas em conta (1 = tudo a mesma aposta).</span></p>
        )}
      </>}

      {(validos.some((a) => a.eventos?.length) || r.eventos_mercado.length > 0) && <>
        <h3>Eventos nos próximos 7 dias</h3>
        <ul className="pequeno">
          {validos.flatMap((a) => (a.eventos ?? []).map((e, i) => <li key={`${a.ticker}${i}`}><b>{a.ticker}</b>: {e.titulo} em {e.data_br}</li>))}
          {r.eventos_mercado.map((e, i) => <li key={`m${i}`}>Mercado: {e.titulo} em {e.data_br}</li>)}
        </ul>
      </>}
      <p className="nota">{r.observacao} {r.testes} testes neste relatório; "poucos casos" abaixo de {r.min_casos} entradas.</p>
    </>
  );
}

const FREQ = ["diaria", "semanal", "mensal"] as const;
const NOME_FREQ: Record<(typeof FREQ)[number], string> = { diaria: "Todo dia útil", semanal: "Toda semana", mensal: "Todo mês" };
const DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];

/** Só o admin tem Agenda: o relatório desta carteira chega em Bilhetes → Relatórios de carteira (fica neste computador). */
function Agendar({ cid, esc }: { cid: string; esc: Escolha }) {
  const { relatorio } = useMutacoesAgenda();
  const [aberto, setAberto] = useState(false);
  const [freq, setFreq] = useState<(typeof FREQ)[number]>("semanal");
  const [hora, setHora] = useState("18:30");
  const [dia, setDia] = useState(4);
  const cfg = useConfigLocal();
  const emailOk = !!cfg.data?.email?.configurado;
  const [email, setEmail] = useState(false);
  if (!aberto) return <button type="button" className="botao fantasma pequeno" onClick={() => setAberto(true)}>⏰ Agendar</button>;
  return (
    <form className="form-agendar" onSubmit={(e) => {
      e.preventDefault();
      relatorio.mutate({ carteira_id: cid, frequencia: freq, hora, dia_semana: freq === "semanal" ? dia : undefined,
                         dia_mes: freq === "mensal" ? -1 : undefined, condicoes: esc.condicoes, regras: esc.regras,
                         email: email && emailOk });
    }}>
      <Chips nome="Frequência" opcoes={FREQ} valor={freq} onChange={setFreq} rotulo={(f) => NOME_FREQ[f]} />
      {freq === "semanal" && (
        <select value={dia} onChange={(e) => setDia(Number(e.target.value))} aria-label="Dia da semana">
          {DIAS.map((d, i) => <option key={d} value={i}>{d}</option>)}
        </select>
      )}
      {freq === "mensal" && <span className="pequeno apagado">no último dia do mês</span>}
      <input type="time" value={hora} onChange={(e) => setHora(e.target.value)} aria-label="Hora (Brasília)" required />
      <label className="pequeno" title={emailOk ? "" : "Configure a conta de e-mail em Configurações deste computador"}>
        <input type="checkbox" checked={email && emailOk} disabled={!emailOk} onChange={(e) => setEmail(e.target.checked)} /> ✉ por e-mail</label>
      <button type="submit" className="botao primario pequeno" disabled={relatorio.isPending}>Agendar</button>
      <button type="button" className="botao fantasma pequeno" onClick={() => { setAberto(false); relatorio.reset(); }}>Fechar</button>
      {relatorio.isSuccess && <span className="pequeno" role="status">✓ Agendado: “{relatorio.data.nome}”. Chega em Bilhetes → Relatórios de carteira e fica só neste computador.</span>}
      {relatorio.error && <span className="erro pequeno" role="alert">{(relatorio.error as Error).message}</span>}
    </form>
  );
}

export function RelatorioCarteira({ cid, abrir, admin = false }: { cid: string; abrir: (t: string) => void; admin?: boolean }) {
  const [esc, setEsc] = useState<Escolha>(() => lerEscolha(cid));
  const [nova, setNova] = useState("");
  useEffect(() => { try { localStorage.setItem(chaveRelatorio(cid), JSON.stringify(esc)); } catch { /* sem armazenamento */ } }, [cid, esc]);
  const q = useRelatorioCarteira(cid, esc.comparar, esc.condicoes, esc.regras);
  const params = new URLSearchParams({ comparar: esc.comparar, condicoes: esc.condicoes.join(",") });
  esc.regras.forEach((x) => params.append("regra", x));
  const alternar = (id: string) => setEsc((e) => ({ ...e, condicoes: e.condicoes.includes(id) ? e.condicoes.filter((x) => x !== id) : [...e.condicoes, id] }));
  return (
    <Painel titulo="Relatório de condições"
            subtitulo={q.data ? `${q.data.carteira.nome} · gerado agora · descreve condições e o passado — não é recomendação de compra ou venda` : "calculando…"}
            acoes={<a className="botao fantasma pequeno" href={`/api/carteiras/${encodeURIComponent(cid)}/relatorio.md?${params}`} download>⬇ Baixar (.md)</a>}>
      <div className="controles-relatorio">
        <Chips nome="Comparar com" opcoes={COMPARAR} valor={esc.comparar} onChange={(c) => setEsc((e) => ({ ...e, comparar: c }))} rotulo={(c) => NOME_COMPARAR[c]} />
        <div role="group" aria-label="Condições" className="grupo-ferr">
          {PRONTAS.map((p) => (
            <button key={p.id} type="button" className="chip" aria-pressed={esc.condicoes.includes(p.id)} onClick={() => alternar(p.id)}>{p.nome}</button>
          ))}
          {esc.regras.map((x) => (
            <span key={x} className="filtro-tipo" title="Condição sua">{x}
              <button type="button" aria-label={`Tirar ${x}`} onClick={() => setEsc((e) => ({ ...e, regras: e.regras.filter((y) => y !== x) }))}>×</button></span>
          ))}
        </div>
        {admin && <Agendar cid={cid} esc={esc} />}
        {esc.regras.length < 3 && (
          <form className="form-nome" onSubmit={(e) => { e.preventDefault(); const t = nova.trim(); if (t && !esc.regras.includes(t)) setEsc((x) => ({ ...x, regras: [...x.regras, t] })); setNova(""); }}>
            <input value={nova} onChange={(e) => setNova(e.target.value)} maxLength={80} placeholder="Condição sua: fechamento < mme(21)"
                   aria-label="Condição sua, na linguagem do Laboratório" />
            <button type="submit" className="botao" disabled={!nova.trim()}>+ Pôr</button>
          </form>
        )}
      </div>
      <Estado q={q} carregando="Lendo o histórico de cada ativo e medindo o que aconteceu depois de cada condição…">
        {(r) => <Corpo r={r} abrir={abrir} />}
      </Estado>
    </Painel>
  );
}
