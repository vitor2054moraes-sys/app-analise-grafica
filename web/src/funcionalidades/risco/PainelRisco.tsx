import { useState } from "react";
import { useRisco } from "../../api/cliente";
import { PERIODOS, ROTULO, type Metricas, type Periodo, type Risco } from "../../api/tipos";
import { AvisoFerramenta, Chips, Estado, Painel } from "../../componentes/base";
import { Dispersao, GraficoLinha, type PontoDispersao } from "../../componentes/graficos";
import { data, num, pct } from "../../util/formato";
import { tt, useIdioma } from "../../util/idioma";

type P = "1m" | "6m" | "1a" | "5a" | "10a";
const PERIODOS_DISP: P[] = ["10a", "5a", "1a", "6m", "1m"];

const LINHAS: { rotulo: string; f: (m: Metricas) => string; dica: string }[] = [
  { rotulo: tt("Retorno total"), f: (m) => pct(m.retorno_total, 1, true), dica: tt("variação do preço ajustado no período") },
  { rotulo: tt("Retorno ao ano"), f: (m) => pct(m.retorno_anualizado, 1, true), dica: tt("CAGR; só a partir de ~1 ano") },
  { rotulo: tt("Volatilidade ao ano"), f: (m) => pct(m.volatilidade, 0), dica: tt("desvio-padrão dos retornos diários anualizado") },
  { rotulo: tt("Sharpe"), f: (m) => num(m.sharpe), dica: tt("retorno acima do T-bill por unidade de volatilidade") },
  { rotulo: tt("Sortino"), f: (m) => num(m.sortino), dica: tt("como o Sharpe, mas só penaliza as quedas") },
  { rotulo: tt("Queda máxima"), f: (m) => pct(m.drawdown_max, 1), dica: tt("pior queda do pico ao fundo") },
  { rotulo: tt("Calmar"), f: (m) => num(m.calmar), dica: tt("retorno ao ano ÷ queda máxima") },
  { rotulo: tt("VaR 95% (1 dia)"), f: (m) => pct(m.var95, 1), dica: tt("em 95% dos dias a perda foi menor que isto") },
  { rotulo: tt("CVaR 95% (1 dia)"), f: (m) => pct(m.cvar95, 1), dica: tt("perda média nos 5% piores dias") },
  { rotulo: tt("Beta"), f: (m) => num(m.beta), dica: tt("sensibilidade à referência (1 = anda junto)") },
  { rotulo: tt("Correlação"), f: (m) => num(m.correlacao), dica: tt("com a referência") },
  { rotulo: tt("Omega"), f: (m) => num(m.omega), dica: tt("ganhos ÷ perdas em torno de zero (acima de 1 = mais ganho que perda)") },
  { rotulo: tt("Ulcer Index"), f: (m) => pct(m.ulcer, 1), dica: tt("profundidade e duração das quedas juntas (menor é melhor)") },
  { rotulo: tt("Information Ratio"), f: (m) => num(m.information_ratio), dica: tt("retorno acima da referência por unidade de erro de tracking") },
  { rotulo: tt("Dias positivos"), f: (m) => pct(m.pct_dias_positivos, 0), dica: tt("fração de dias de alta") },
];

function retornoEixo(m: { retorno_anualizado?: number | null; retorno_total?: number | null }, p: P) {
  return p === "1m" || p === "6m" ? m.retorno_total ?? null : m.retorno_anualizado ?? null;
}

function Conteudo({ r, p, setP }: { r: Risco; p: P; setP: (p: P) => void }) {
  const { t } = useIdioma();
  const m = r.metricas.find((x) => x.periodo === p);
  const pontos: PontoDispersao[] = [];
  if (m && m.volatilidade && retornoEixo(m, p) !== null) {
    pontos.push({ rotulo: r.ticker, x: m.volatilidade, y: retornoEixo(m, p)!, destaque: true,
      dica: <><b>{r.ticker}</b>{t("Vol. {vol} · retorno {ret} · Sharpe {sharpe}", { vol: pct(m.volatilidade, 0), ret: pct(retornoEixo(m, p), 1, true), sharpe: num(m.sharpe) })}</> });
  }
  for (const c of r.comparativos) {
    const x = c.periodos[p];
    if (x?.volatilidade && retornoEixo(x, p) !== null) {
      pontos.push({ rotulo: c.ticker, x: x.volatilidade, y: retornoEixo(x, p)!,
        dica: <><b>{c.nome} ({c.ticker})</b>{t("Vol. {vol} · retorno {ret} · Sharpe {sharpe}", { vol: pct(x.volatilidade, 0), ret: pct(retornoEixo(x, p), 1, true), sharpe: num(x.sharpe) })}{x.historico_completo === false ? " · " + t("histórico parcial") : ""}</> });
    }
  }
  return (
    <>
      <div className="tabela-rolagem">
        <table className="dados num">
          <thead><tr><th>{t("Métrica")}</th>{PERIODOS.map((k) => <th key={k}>{t(ROTULO[k])}</th>)}</tr></thead>
          <tbody>
            {LINHAS.map((l) => (
              <tr key={l.rotulo}>
                <td title={t(l.dica)}>{t(l.rotulo)}</td>
                {PERIODOS.map((k) => {
                  const mm = r.metricas.find((x) => x.periodo === k);
                  // sessão 24 (revisão ECC, 3.10): histórico curto não fica só na transparência — leva "*" com explicação
                  const curto = mm?.historico_completo === false;
                  return <td key={k} style={{ opacity: curto ? 0.7 : 1 }}>{mm?.disponivel ? l.f(mm) : "—"}
                    {curto && mm?.disponivel && <sup title={t("Histórico mais curto que o período: o ativo é mais novo")} aria-label={t("histórico incompleto")}>*</sup>}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="nota">{t("Razões (Sharpe, VaR, beta…) exigem pelo menos 20 retornos — por isso ficam vazias em 1 dia e 1 semana. Beta contra {ref}. Valores com * (e apagados): histórico menor que o período (o ativo é mais novo).", { ref: r.benchmark })}</p>

      <h3 style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        {t("Risco × retorno")} <Chips nome={t("período do gráfico")} opcoes={PERIODOS_DISP} valor={p} onChange={setP} rotulo={(v) => t(ROTULO[v])} />
      </h3>
      <div className="grade-paineis">
        <div className="col-6">
          <Dispersao pontos={pontos} rotuloX={t("volatilidade ao ano")} rotuloY={p === "1m" || p === "6m" ? t("retorno no período") : t("retorno ao ano")}
                     formatar={(v) => pct(v, 0)} />
          <div className="legenda"><span><i style={{ background: "var(--compra)" }} />{r.ticker}</span><span><i style={{ background: "var(--apagado)" }} />{t("referências")}</span></div>
        </div>
        <div className="col-6">
          <div className="pequeno secundario">{t("Queda a partir do pico (drawdown) — {periodo}", { periodo: t(ROTULO[r.drawdown.periodo]) })}</div>
          <GraficoLinha pontos={r.drawdown.serie} area cor="var(--venda)" formatar={(v) => pct(v, 0)} referencia={0}
                        rotulo="Drawdown" />
          {m?.drawdown_max != null && (
            <div className="pequeno secundario">{t("Pior queda {queda}: pico em {pico}, fundo em {fundo}. Hoje {hoje} do pico.", { queda: pct(m.drawdown_max, 1), pico: data(m.drawdown_pico), fundo: data(m.drawdown_fundo), hoje: pct(m.drawdown_atual, 1) })}</div>
          )}
        </div>
      </div>
      {m?.leitura && <div className="aviso-linha">{m.leitura}</div>}
      <p className="nota">{r.nota}</p>
      <AvisoFerramenta ferramenta="FinceptTerminal">
        {t("Omega, Ulcer Index e Information Ratio descrevem o passado com regras fixas — não são recomendação de investimento.")}
      </AvisoFerramenta>
    </>
  );
}

export function PainelRisco({ ticker }: { ticker: string }) {
  const { t } = useIdioma();
  const [p, setP] = useState<P>("1a");
  const q = useRisco(ticker, p as Periodo);
  return (
    <Painel titulo={t("Risco × retorno")} subtitulo={t("Quanto o ativo rendeu e quanto risco correu para isso, em cada período")}>
      <Estado q={q} carregando={t("Calculando métricas de risco…")}>{(r) => <Conteudo r={r} p={p} setP={setP} />}</Estado>
    </Painel>
  );
}
