// Aba Setups: backtest dos setups clássicos no ativo, para ações dos EUA e cripto.
// Três partes: ranking + o que está armado
// hoje, Laboratório (modelo próprio) e Anatomia do ativo (sazonalidade contra o acaso).
import { useEffect, useState } from "react";
import { useDetalheSetup, useSetups } from "../../api/cliente";
import type { Escala } from "../../api/tipos";
import { Chips, Estado, Painel } from "../../componentes/base";
import { data, num, pct } from "../../util/formato";
import { Anatomia } from "./Anatomia";
import { Detalhe } from "./Detalhe";
import { Laboratorio } from "./Laboratorio";
import { Hoje, Ranking } from "./Ranking";

type Parte = "ranking" | "laboratorio" | "anatomia";
type FiltroLado = "compra" | "venda" | "ambos";
const PARTES: Parte[] = ["ranking", "laboratorio", "anatomia"];
const NOME_PARTE: Record<Parte, string> = { ranking: "Ranking e hoje", laboratorio: "Laboratório", anatomia: "Anatomia do ativo" };

function lerUrl() {
  const u = new URLSearchParams(window.location.search);
  const p = u.get("parte") as Parte;
  const s = u.get("setup");
  return { parte: PARTES.includes(p) ? p : "ranking", setup: s && /^[a-z0-9_]+:(compra|venda)$/.test(s) ? s : null };
}

export function AbaSetups({ ticker, tema }: { ticker: string; tema: string }) {
  const inicial = lerUrl();
  const [parte, setParte] = useState<Parte>(inicial.parte);
  const [escala, setEscala] = useState<Escala>("diario");
  const [anos, setAnos] = useState(10);
  const [lado, setLado] = useState<FiltroLado>("compra");
  const [custoTxt, setCustoTxt] = useState("");
  const [sel, setSel] = useState<string | null>(inicial.setup);
  const custoNum = custoTxt.trim() === "" ? null : Number(custoTxt.replace(",", "."));
  const custo = custoNum !== null && Number.isFinite(custoNum) && custoNum >= 0 && custoNum <= 2 ? custoNum : null;

  useEffect(() => {
    const u = new URLSearchParams(window.location.search);
    u.set("parte", parte);
    if (sel) u.set("setup", sel); else u.delete("setup");
    window.history.replaceState(null, "", `?${u}`);
  }, [parte, sel]);

  const q = useSetups(ticker, escala, anos, custo);
  const det = useDetalheSetup(ticker, parte === "ranking" ? sel : null, escala, anos, custo);
  const selecionar = (chave: string) => {
    setSel(chave);
    if (chave.endsWith(":venda") && lado === "compra") setLado("ambos");
    requestAnimationFrame(() => document.getElementById("detalhe-setup")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };

  const controles = (
    <>
      <Chips nome="escala" opcoes={["diario", "semanal"] as Escala[]} valor={escala} onChange={setEscala}
             rotulo={(e) => (e === "diario" ? "Diário" : "Semanal")} />
      <Chips nome="período" opcoes={["2", "5", "10"]} valor={String(anos)} onChange={(v) => setAnos(Number(v))} rotulo={(a) => `${a} anos`} />
      <label className="pequeno secundario" style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
        custo/lado %
        <input className="entrada-curta" inputMode="decimal" value={custoTxt} onChange={(e) => setCustoTxt(e.target.value)}
               placeholder={q.data ? num(q.data.custo_padrao, 2) : "auto"} aria-label="Custo por lado, em %" />
      </label>
    </>
  );

  return (
    <>
      <nav className="sub-abas" aria-label="Partes da aba Setups">
        <Chips nome="parte" opcoes={PARTES} valor={parte} onChange={setParte} rotulo={(p) => NOME_PARTE[p]} />
      </nav>

      {parte === "ranking" && (
        <>
          <Painel titulo={`Setups em ${ticker}`} acoes={controles}
                  subtitulo={q.data ? `${q.data.n_testes / 2} setups clássicos × compra e venda · ${data(q.data.periodo.de)} a ${data(q.data.periodo.ate)} (${q.data.periodo.barras} candles) · custo ${num(q.data.custo, 2)}% por lado`
                    : "carregando…"}>
            <Estado q={q} carregando="Rodando os 48 backtests…">
              {(s) => {
                const vant = s.linhas.filter((l) => l.veredito === "vantagem");
                return (
                  <>
                    <Hoje s={s} lado={lado} aoSelecionar={selecionar} />
                    <div className="aviso-linha" style={{ margin: "14px 0 10px" }}>
                      <b>{vant.length} de {s.n_testes}</b> combinações setup × lado batem o acaso neste ativo e período
                      {vant.length ? `: ${vant.map((l) => `${l.nome} (${l.lado})`).join(", ")}` : ""}.
                      Buy & hold no mesmo período: <b className="num">{pct(s.buy_and_hold.retorno_total, 0, true)}</b>
                      {" "}({pct(s.buy_and_hold.cagr, 1, true)} ao ano, queda máxima {pct(s.buy_and_hold.queda_maxima, 0)}).
                    </div>
                    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 6 }}>
                      <Chips nome="lado" opcoes={["compra", "venda", "ambos"] as FiltroLado[]} valor={lado} onChange={setLado}
                             rotulo={(l) => (l === "compra" ? "Compra" : l === "venda" ? "Venda" : "Os dois")} />
                      <span className="pequeno apagado">Clique num setup para ver a curva, o gráfico e as operações.</span>
                    </div>
                    <Ranking s={s} lado={lado} sel={sel} aoSelecionar={selecionar} />
                    <details className="nota">
                      <summary>Como o backtest é feito</summary>
                      <ul className="passos">{s.regras_execucao.map((r) => <li key={r}>{r}</li>)}</ul>
                    </details>
                  </>
                );
              }}
            </Estado>
          </Painel>
          {sel && (
            <Painel id="detalhe-setup" titulo="Setup selecionado" acoes={<button className="botao fantasma" onClick={() => setSel(null)}>Fechar</button>}>
              <Estado q={det} carregando="Montando a curva e as operações…">{(d) => <Detalhe d={d} tema={tema} />}</Estado>
            </Painel>
          )}
        </>
      )}

      {parte === "laboratorio" && (
        <Painel titulo={`Laboratório — monte o seu modelo em ${ticker}`} acoes={controles}
                subtitulo="Condições em texto simples, sem código. O motor, os custos e o teste contra o acaso são os mesmos do ranking.">
          <Laboratorio ticker={ticker} escala={escala} anos={anos} custo={custo} tema={tema} />
        </Painel>
      )}

      {parte === "anatomia" && (
        <Painel titulo={`Anatomia de ${ticker}`} subtitulo="Sazonalidade por mês e por dia da semana, testada contra o acaso">
          <Anatomia ticker={ticker} />
        </Painel>
      )}

      <p className="nota">Backtest descreve o passado com regras fixas; não prevê o futuro e não é recomendação de investimento.</p>
    </>
  );
}
