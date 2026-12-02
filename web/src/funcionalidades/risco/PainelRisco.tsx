import { useState } from "react";
import { useRisco } from "../../api/cliente";
import { PERIODOS, ROTULO, type Metricas, type Periodo, type Risco } from "../../api/tipos";
import { Chips, Estado, Painel } from "../../componentes/base";
import { Dispersao, GraficoLinha, type PontoDispersao } from "../../componentes/graficos";
import { data, num, pct } from "../../util/formato";

type P = "1m" | "6m" | "1a" | "5a" | "10a";
const PERIODOS_DISP: P[] = ["10a", "5a", "1a", "6m", "1m"];

const LINHAS: { rotulo: string; f: (m: Metricas) => string; dica: string }[] = [
  { rotulo: "Retorno total", f: (m) => pct(m.retorno_total, 1, true), dica: "variação do preço ajustado no período" },
  { rotulo: "Retorno ao ano", f: (m) => pct(m.retorno_anualizado, 1, true), dica: "CAGR; só a partir de ~1 ano" },
  { rotulo: "Volatilidade ao ano", f: (m) => pct(m.volatilidade, 0), dica: "desvio-padrão dos retornos diários anualizado" },
  { rotulo: "Sharpe", f: (m) => num(m.sharpe), dica: "retorno acima do T-bill por unidade de volatilidade" },
  { rotulo: "Sortino", f: (m) => num(m.sortino), dica: "como o Sharpe, mas só penaliza as quedas" },
  { rotulo: "Queda máxima", f: (m) => pct(m.drawdown_max, 1), dica: "pior queda do pico ao fundo" },
  { rotulo: "Calmar", f: (m) => num(m.calmar), dica: "retorno ao ano ÷ queda máxima" },
  { rotulo: "VaR 95% (1 dia)", f: (m) => pct(m.var95, 1), dica: "em 95% dos dias a perda foi menor que isto" },
  { rotulo: "CVaR 95% (1 dia)", f: (m) => pct(m.cvar95, 1), dica: "perda média nos 5% piores dias" },
  { rotulo: "Beta", f: (m) => num(m.beta), dica: "sensibilidade à referência (1 = anda junto)" },
  { rotulo: "Correlação", f: (m) => num(m.correlacao), dica: "com a referência" },
  { rotulo: "Dias positivos", f: (m) => pct(m.pct_dias_positivos, 0), dica: "fração de dias de alta" },
];

function retornoEixo(m: { retorno_anualizado?: number | null; retorno_total?: number | null }, p: P) {
  return p === "1m" || p === "6m" ? m.retorno_total ?? null : m.retorno_anualizado ?? null;
}

function Conteudo({ r, p, setP }: { r: Risco; p: P; setP: (p: P) => void }) {
  const m = r.metricas.find((x) => x.periodo === p);
  const pontos: PontoDispersao[] = [];
  if (m && m.volatilidade && retornoEixo(m, p) !== null) {
    pontos.push({ rotulo: r.ticker, x: m.volatilidade, y: retornoEixo(m, p)!, destaque: true,
      dica: <><b>{r.ticker}</b>Vol. {pct(m.volatilidade, 0)} · retorno {pct(retornoEixo(m, p), 1, true)} · Sharpe {num(m.sharpe)}</> });
  }
  for (const c of r.comparativos) {
    const x = c.periodos[p];
    if (x?.volatilidade && retornoEixo(x, p) !== null) {
      pontos.push({ rotulo: c.ticker, x: x.volatilidade, y: retornoEixo(x, p)!,
        dica: <><b>{c.nome} ({c.ticker})</b>Vol. {pct(x.volatilidade, 0)} · retorno {pct(retornoEixo(x, p), 1, true)} · Sharpe {num(x.sharpe)}{x.historico_completo === false ? " · histórico parcial" : ""}</> });
    }
  }
  return (
    <>
      <div className="tabela-rolagem">
        <table className="dados num">
          <thead><tr><th>Métrica</th>{PERIODOS.map((k) => <th key={k}>{ROTULO[k]}</th>)}</tr></thead>
          <tbody>
            {LINHAS.map((l) => (
              <tr key={l.rotulo}>
                <td title={l.dica}>{l.rotulo}</td>
                {PERIODOS.map((k) => {
                  const mm = r.metricas.find((x) => x.periodo === k);
                  // sessão 24 (revisão ECC, 3.10): histórico curto não fica só na transparência — leva "*" com explicação
                  const curto = mm?.historico_completo === false;
                  return <td key={k} style={{ opacity: curto ? 0.7 : 1 }}>{mm?.disponivel ? l.f(mm) : "—"}
                    {curto && mm?.disponivel && <sup title="Histórico mais curto que o período: o ativo é mais novo" aria-label="histórico incompleto">*</sup>}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="nota">Razões (Sharpe, VaR, beta…) exigem pelo menos 20 retornos — por isso ficam vazias em 1 dia e 1 semana. Beta contra {r.benchmark}. Valores com * (e apagados): histórico menor que o período (o ativo é mais novo).</p>

      <h3 style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        Risco × retorno <Chips nome="período do gráfico" opcoes={PERIODOS_DISP} valor={p} onChange={setP} rotulo={(v) => ROTULO[v]} />
      </h3>
      <div className="grade-paineis">
        <div className="col-6">
          <Dispersao pontos={pontos} rotuloX="volatilidade ao ano" rotuloY={p === "1m" || p === "6m" ? "retorno no período" : "retorno ao ano"}
                     formatar={(v) => pct(v, 0)} />
          <div className="legenda"><span><i style={{ background: "var(--compra)" }} />{r.ticker}</span><span><i style={{ background: "var(--apagado)" }} />referências</span></div>
        </div>
        <div className="col-6">
          <div className="pequeno secundario">Queda a partir do pico (drawdown) — {ROTULO[r.drawdown.periodo]}</div>
          <GraficoLinha pontos={r.drawdown.serie} area cor="var(--venda)" formatar={(v) => pct(v, 0)} referencia={0}
                        rotulo="Drawdown" />
          {m?.drawdown_max != null && (
            <div className="pequeno secundario">Pior queda {pct(m.drawdown_max, 1)}: pico em {data(m.drawdown_pico)}, fundo em {data(m.drawdown_fundo)}. Hoje {pct(m.drawdown_atual, 1)} do pico.</div>
          )}
        </div>
      </div>
      {m?.leitura && <div className="aviso-linha">{m.leitura}</div>}
      <p className="nota">{r.nota}</p>
    </>
  );
}

export function PainelRisco({ ticker }: { ticker: string }) {
  const [p, setP] = useState<P>("1a");
  const q = useRisco(ticker, p as Periodo);
  return (
    <Painel titulo="Risco × retorno" subtitulo="Quanto o ativo rendeu e quanto risco correu para isso, em cada período">
      <Estado q={q} carregando="Calculando métricas de risco…">{(r) => <Conteudo r={r} p={p} setP={setP} />}</Estado>
    </Painel>
  );
}
