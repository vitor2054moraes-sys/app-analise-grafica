import { useState, type ReactNode } from "react";
import type { DetalheSetup, OperacaoSetup } from "../../api/tipos";
import { Numero } from "../../componentes/base";
import { data, num, pct, preco, sinalClasse } from "../../util/formato";
import { classeVeredito, descreverSpec, SeloLado, SeloVeredito, TITULO_VEREDITO } from "./comum";
import { CurvaCapital, GraficoOperacoes } from "./GraficosSetup";

const MOTIVO: Record<OperacaoSetup["motivo"], string> = { stop: "stop", alvo: "alvo", sinal: "sinal de saída", tempo: "tempo" };


export function Veredito({ d }: { d: DetalheSetup }) {
  const l = d.linha, t = l.teste;
  const corrigido = d.n_testes > 1;
  return (
    <div className={`veredito ${classeVeredito(l.veredito)}`} role="status">
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <SeloVeredito v={l.veredito} /> <b>{TITULO_VEREDITO[l.veredito]}</b>
        <span className="secundario pequeno">— {l.motivo}.</span>
      </div>
      <div className="pequeno secundario" style={{ marginTop: 6 }}>
        Cada operação foi comparada com entrar em qualquer dia e ficar o mesmo tempo, na mesma direção (taxa-base).
        Excesso médio por operação: <b className="num">{pct(t.excesso_medio, 2, true)}</b>
        {" · "}p = <span className="num">{num(t.p_valor, 3)}</span>
        {corrigido ? <> → q = <span className="num">{num(t.q_valor, 3)}</span> (corrigido pelos {d.n_testes} testes feitos juntos)</>
          : <> · <b>um teste só, sem correção</b></>}
        {" · "}metades do período: <span className="num">{pct(t.metades[0], 2, true)}</span> ({t.n_metades[0]} op.) e{" "}
        <span className="num">{pct(t.metades[1], 2, true)}</span> ({t.n_metades[1]} op.).
      </div>
    </div>
  );
}

export function Detalhe({ d, tema, aviso }: { d: DetalheSetup; tema: string; aviso?: ReactNode }) {
  const l = d.linha, bh = d.buy_and_hold;
  const [todas, setTodas] = useState(false);
  const ops = [...d.operacoes].reverse();
  const visiveis = todas ? ops : ops.slice(0, 12);
  return (
    <div>
      <div style={{ display: "flex", gap: 10, alignItems: "baseline", flexWrap: "wrap" }}>
        <h3 style={{ margin: 0, fontSize: 17, color: "var(--tinta)" }}>{d.setup.nome}</h3>
        <SeloLado lado={l.lado} />
        <span className="apagado pequeno">{d.setup.autor} · {data(d.periodo.de)} a {data(d.periodo.ate)} · {d.escala === "semanal" ? "semanal" : "diário"} ·
          custo {num(d.custo, 2)}% por lado</span>
      </div>
      {d.setup.descricao && <p className="secundario" style={{ margin: "6px 0" }}>{d.setup.descricao}
        {l.lado === "venda" && " Na venda, a regra é o espelho da compra."}</p>}
      <ul className="passos pequeno secundario">{descreverSpec(d.setup.spec).map((x) => <li key={x}><code>{x}</code></li>)}</ul>
      {aviso}
      <Veredito d={d} />

      <div className="numeros">
        <Numero rotulo="Operações" valor={l.operacoes} ref_={`${num(l.barras_medias, 1)} candles em média`} />
        <Numero rotulo="Acerto" valor={pct(l.acerto, 0)} ref_={l.acerto_ic95 ? `IC 95%: ${pct(l.acerto_ic95[0], 0)}–${pct(l.acerto_ic95[1], 0)}` : ""} />
        <Numero rotulo="Payoff" valor={l.payoff === null ? "—" : `${num(l.payoff, 2)}×`} ref_="ganho médio ÷ perda média" />
        <Numero rotulo="Por operação" valor={<span className={sinalClasse(l.expectativa)}>{pct(l.expectativa, 2, true)}</span>}
                ref_={`fator de lucro ${num(l.fator_lucro, 2)}`} dica="Expectativa: resultado médio por operação, já com custos" />
        <Numero rotulo="Retorno total" valor={<span className={sinalClasse(l.retorno_total)}>{pct(l.retorno_total, 0, true)}</span>}
                ref_={`buy & hold ${pct(bh.retorno_total, 0, true)}`} />
        <Numero rotulo="Ao ano (CAGR)" valor={pct(l.cagr, 1, true)} ref_={`buy & hold ${pct(bh.cagr, 1, true)}`} />
        <Numero rotulo="Queda máxima" valor={pct(l.queda_maxima, 1)} ref_={`buy & hold ${pct(bh.queda_maxima, 1)}`} />
        <Numero rotulo="Tempo posicionado" valor={pct(l.exposicao, 0)} ref_={`pior sequência: ${l.maior_sequencia_perdas} perdas`} />
      </div>

      <h3>Evolução do patrimônio</h3>
      <CurvaCapital d={d} tema={tema} />
      <h3>Entradas e saídas no gráfico</h3>
      <GraficoOperacoes d={d} tema={tema} />

      <h3>Operações ({d.operacoes.length}){d.aberta ? " + 1 em aberto" : ""}</h3>
      <div className="tabela-rolagem">
        <table className="dados">
          <thead><tr><th>Entrada</th><th>Saída</th><th>Preço de entrada</th><th>Preço de saída</th><th>Resultado (com custo)</th>
            <th>Candles</th><th>Saiu por</th></tr></thead>
          <tbody>
            {d.aberta && (
              <tr><td className="num">{data(d.aberta.desde)}</td><td>em aberto</td><td className="num">{preco(d.aberta.preco_entrada)}</td>
                <td className="num">stop {preco(d.aberta.stop)} · alvo {preco(d.aberta.alvo)}</td>
                <td className={`num ${sinalClasse(d.aberta.retorno)}`}>{pct(d.aberta.retorno, 2, true)} (sem custo)</td>
                <td className="num">{d.aberta.barras}</td><td>{d.aberta.sair_na_abertura ? "sai na próxima abertura" : "—"}</td></tr>
            )}
            {visiveis.map((o) => (
              <tr key={`${o.entrada_i}-${o.saida_i}`}>
                <td className="num">{data(o.entrada)}</td><td className="num">{data(o.saida)}</td>
                <td className="num">{preco(o.preco_entrada)}</td><td className="num">{preco(o.preco_saida)}</td>
                <td className={`num ${sinalClasse(o.liquido)}`}>{pct(o.liquido, 2, true)}</td>
                <td className="num">{num(o.barras, 0)}</td><td>{MOTIVO[o.motivo]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {ops.length > 12 && (
        <button type="button" className="botao fantasma pequeno" style={{ marginTop: 8 }} onClick={() => setTodas((x) => !x)}>
          {todas ? "Mostrar só as 12 mais recentes" : `Mostrar todas as ${ops.length}`}
        </button>
      )}
    </div>
  );
}
