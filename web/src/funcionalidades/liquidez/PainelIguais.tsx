// Topos e fundos iguais (sessão 18) — pedido: das leituras de "região de liquidez", a 3 ("onde estariam os stops"),
// do jeito que dá com dados públicos: topos e fundos iguais como regiões CANDIDATAS, com o teste contra o acaso.
// Sem cor de compra/venda (o nível não é nem um nem outro); status e desfechos com ícone + rótulo.
import { useState } from "react";
import { useEstudoIguais, useIguais } from "../../api/cliente";
import type { EstudoIguais, MesesRegiao, NivelIgual, TesteIguais } from "../../api/tipos";
import { Chips, Painel } from "../../componentes/base";
import { data as dataBr, num, pct, moedaDe, precoDe } from "../../util/formato";

const JANELAS = ["3", "6", "12"] as const;
const ROTULO_JANELA: Record<string, string> = { "3": "3 meses", "6": "6 meses", "12": "1 ano" };
export const CHAVE_MESES_IGUAIS = "analisegrafica-iguais-meses";

/** Janela dos topos e fundos iguais: a mesma na aba Liquidez e no gráfico (guardada neste navegador). */
export function lerMesesIguais(): MesesRegiao {
  try {
    const v = Number(localStorage.getItem(CHAVE_MESES_IGUAIS));
    return v === 3 || v === 6 || v === 12 ? v : 6;
  } catch {
    return 6;
  }
}

export const nomeIguais = (t: NivelIgual["tipo"]) => (t === "topos" ? "Topos iguais" : "Fundos iguais");
const DESFECHO: Record<NonNullable<NivelIgual["desfecho"]>, (t: NivelIgual["tipo"]) => string> = {
  reagiu: (t) => `↩ voltou para ${t === "topos" ? "baixo" : "cima"} (reagiu)`,
  atravessou: (t) => `→ seguiu para ${t === "topos" ? "cima" : "baixo"} (atravessou)`,
  em_aberto: () => "… em aberto (menos de 20 pregões)",
  sem_desfecho: () => "— nenhuma das barreiras em 20 pregões",
};
const VEREDITO = {
  vantagem: { icone: "✓", nome: "vantagem", cor: "var(--bom)" },
  sem_vantagem: { icone: "—", nome: "sem vantagem", cor: "var(--eixo)" },
  poucos: { icone: "?", nome: "poucos casos", cor: "var(--alerta)" },
} as const;
const pontos = (x: number | null | undefined) => (x == null ? "—" : `${x > 0 ? "+" : ""}${num(x * 100, 0)} p.p.`);
const datas = (n: NivelIgual) => n.pivos.map((p) => dataBr(p.data)).join(", ");

function TabelaDePe({ niveis, t }: { niveis: NivelIgual[]; t: string }) {
  const mo = moedaDe(t), pr = precoDe(t);
  if (!niveis.length) return <p className="nota">Nenhum topo ou fundo igual de pé nesta janela.</p>;
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr>
          <th>De pé (ainda não tocados)</th>
          <th title="Topos: a maior máxima do grupo; fundos: a menor mínima. Os stops, se houver, ficariam logo além">Nível</th>
          <th title="Do menor ao maior pivô do grupo">Faixa dos pivôs</th>
          <th>Pivôs</th>
          <th title="Quando o grupo virou &quot;iguais&quot; (2º pivô confirmado, 2 pregões depois dele)">Desde</th>
          <th>Onde está o preço</th>
        </tr></thead>
        <tbody>{niveis.map((n, i) => (
          <tr key={i}>
            <td><b>{nomeIguais(n.tipo)}</b><div className="apagado pequeno">stops candidatos logo {n.tipo === "topos" ? "acima" : "abaixo"}</div></td>
            <td className="num">{mo} {pr(n.nivel)}</td>
            <td className="num">{pr(n.de)} – {pr(n.ate)}</td>
            <td className="num" title={datas(n)}>×{n.n_pivos}<div className="apagado pequeno">{datas(n)}</div></td>
            <td className="num">{dataBr(n.formado_em)}</td>
            <td className="num">{n.lado === "acima" ? "▼ preço abaixo" : "▲ preço acima"} {pct(Math.abs(n.distancia ?? 0), 1)}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function TabelaTocados({ niveis, t }: { niveis: NivelIgual[]; t: string }) {
  const mo = moedaDe(t), pr = precoDe(t);
  if (!niveis.length) return <p className="nota">Nenhum topo ou fundo igual foi tocado nesta janela.</p>;
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr><th>Tocados na janela</th><th>Nível</th><th>Pivôs</th><th>Tocado em</th>
          <th title="Barreiras de 1 ATR para os dois lados do nível, pelos fechamentos, em até 20 pregões">O que aconteceu</th></tr></thead>
        <tbody>{niveis.map((n, i) => (
          <tr key={i}>
            <td>{nomeIguais(n.tipo)}</td>
            <td className="num">{mo} {pr(n.nivel)}</td>
            <td className="num" title={datas(n)}>×{n.n_pivos}</td>
            <td className="num">{n.tocado_em ? dataBr(n.tocado_em) : "—"}</td>
            <td>{n.desfecho ? DESFECHO[n.desfecho](n.tipo) : "—"}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function LinhaTeste({ t }: { t: TesteIguais }) {
  const v = VEREDITO[t.veredito];
  return (
    <tr>
      <td>{t.nome}<div className="apagado pequeno">{t.chegada}; "reagiu" = voltou para {t.tipo === "topos" ? "baixo" : "cima"}</div></td>
      <td className="num">{t.n}{t.indefinidos > 0 && <div className="apagado pequeno" title="Nenhuma das duas barreiras em 20 pregões">+{t.indefinidos} sem desfecho</div>}</td>
      <td className="num" title={t.ic[0] != null ? `IC 95%: ${pct(t.ic[0], 0)}–${pct(t.ic[1], 0)}` : undefined}>{t.n ? pct(t.p_reagiu, 0) : "—"}</td>
      <td className="num" title={`${t.n_base.toLocaleString("pt-BR")} casos`}>{pct(t.p_base, 0)}</td>
      <td className="num">{t.n ? pontos(t.diferenca) : "—"}</td>
      <td className="num">{num(t.q, 2)}</td>
      <td className="num">{t.metades.map(pontos).join(" / ")}</td>
      <td title={t.motivo} style={{ textAlign: "left" }}>
        <span className="selo-status" style={{ ["--cor" as string]: v.cor }}><span aria-hidden>{v.icone}</span> {v.nome}</span>
        <div className="apagado pequeno" style={{ whiteSpace: "normal", maxWidth: 280 }}>{t.motivo}</div>
      </td>
    </tr>
  );
}

function Estudo({ e, carregando, erro }: { e: EstudoIguais | undefined; carregando: boolean; erro: unknown }) {
  return (
    <>
      <h3 className="subtitulo-grafico" style={{ marginTop: 16 }}>
        O que aconteceu depois de chegar — {e?.inicio ? `${dataBr(e.inicio)} a ${dataBr(e.fim)}` : "10 anos"}
      </h3>
      {carregando && !e && <div className="carregando">Procurando topos e fundos iguais em todo o histórico…</div>}
      {erro != null && <div className="erro" role="alert">Teste indisponível agora: {(erro as Error).message}</div>}
      {e && (
        <>
          <div className="tabela-rolagem">
            <table className="dados">
              <thead><tr>
                <th>Comparação</th><th>Casos</th>
                <th title={`Fechou ${num(e.k_atr, 0)} ATR de volta antes de fechar ${num(e.k_atr, 0)} ATR além (até ${e.horizonte} pregões)`}>Reagiu</th>
                <th title="A mesma conta na referência: um nível qualquer da janela (mesmos dias e direção) ou o 1º toque de um pivô que não fez par">Referência</th>
                <th>Diferença</th>
                <th title={`Corrigido (Benjamini-Hochberg) para os ${e.n_testes} testes`}>q</th>
                <th title="Diferença na 1ª e na 2ª metade do histórico">Metades</th>
                <th>Leitura</th>
              </tr></thead>
              <tbody>{e.testes.map((t) => <LinhaTeste key={`${t.tipo}${t.referencia}`} t={t} />)}</tbody>
            </table>
          </div>
          <div className="nota">{e.observacao} Os níveis de cada dia usam só os pregões anteriores a ele (sem olhar o futuro).</div>
        </>
      )}
    </>
  );
}

export function PainelIguais({ ticker }: { ticker: string }) {
  const [meses, setMesesEstado] = useState<MesesRegiao>(lerMesesIguais);
  const setMeses = (m: MesesRegiao) => {
    setMesesEstado(m);
    try { localStorage.setItem(CHAVE_MESES_IGUAIS, String(m)); } catch { /* sem armazenamento */ }
  };
  const q = useIguais(ticker, meses);
  const est = useEstudoIguais(ticker, meses);
  const r = q.data;
  const acima = r?.de_pe.filter((n) => n.lado === "acima").sort((a, b) => a.nivel - b.nivel)[0];
  const abaixo = r?.de_pe.filter((n) => n.lado === "abaixo").sort((a, b) => b.nivel - a.nivel)[0];
  return (
    <Painel titulo="Topos e fundos iguais — onde costumam ficar stops (regiões candidatas)"
            subtitulo={r ? `pregões fechados até ${dataBr(r.fim)} · topo/fundo = pivô de ${r.pivo_k} pregões de cada lado · iguais = a até ${num(r.tol_atr, 1)} ATR · um nível vale até ser tocado ou por ${ROTULO_JANELA[String(meses)]}` : "carregando…"}
            acoes={<Chips nome="janela" opcoes={JANELAS} valor={String(meses) as (typeof JANELAS)[number]}
                          onChange={(v) => setMeses(Number(v) as MesesRegiao)} rotulo={(v) => ROTULO_JANELA[v]} />}>
      {q.isLoading && !r && <div className="carregando">Procurando topos e fundos iguais…</div>}
      {q.error && <div className="erro" role="alert">Não foi possível ler os topos e fundos: {(q.error as Error).message}</div>}
      {r && (
        <>
          <p style={{ margin: "0 0 10px" }}>
            Último fechamento <b className="num">{moedaDe(ticker)} {precoDe(ticker)(r.preco)}</b>.{" "}
            {acima ? <>Acima, os topos iguais mais perto estão em <b className="num">{moedaDe(ticker)} {precoDe(ticker)(acima.nivel)}</b> (×{acima.n_pivos}, {pct(Math.abs(acima.distancia ?? 0), 1)} acima). </>
              : <>Nenhum topo igual de pé acima. </>}
            {abaixo ? <>Abaixo, os fundos iguais mais perto estão em <b className="num">{moedaDe(ticker)} {precoDe(ticker)(abaixo.nivel)}</b> (×{abaixo.n_pivos}, {pct(Math.abs(abaixo.distancia ?? 0), 1)} abaixo).</>
              : <>Nenhum fundo igual de pé abaixo.</>}
          </p>
          <TabelaDePe t={ticker} niveis={r.de_pe} />
          <div style={{ marginTop: 12 }}><TabelaTocados t={ticker} niveis={r.tocados} /></div>
          <Estudo e={est.data} carregando={est.isLoading} erro={est.error} />
          <div className="nota">
            {r.nota} No gráfico, ligue <b>≡ Topos e fundos iguais</b> na barra de ferramentas.
          </div>
        </>
      )}
    </Painel>
  );
}
