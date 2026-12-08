import { useState } from "react";
import { useCapital } from "../../api/cliente";
import { PERIODOS, ROTULO, type Capital, type FluxoPeriodo, type Institucional, type Periodo } from "../../api/tipos";
import { Chips, Estado, Painel, useAlternarTabela } from "../../componentes/base";
import { BarrasDivergentes, type LinhaDivergente } from "../../componentes/graficos";
import { acoes, data, dinheiro, moedaDe, pct, type Moeda } from "../../util/formato";
import { tt, type Traduzir, useIdioma } from "../../util/idioma";

function linhas(t: Traduzir, pp: FluxoPeriodo[], mo: Moeda = "US$"): LinhaDivergente[] {
  return PERIODOS.map((p) => {
    const x = pp.find((y) => y.periodo === p);
    const ok = x && x.saldo_pct !== undefined && x.saldo_pct !== null;
    return {
      chave: p, rotulo: t(ROTULO[p]), valor: ok ? x!.saldo_pct! : null, esmaecido: x?.completo === false,
      texto: ok ? `${pct(x!.saldo_pct, 1, true)} · ${dinheiro(x!.saldo, true, mo)}` : "",
      detalhe: x?.variacao_preco !== undefined && x?.variacao_preco !== null ? t("preço {v}", { v: pct(x.variacao_preco, 1, true) }) : undefined,
      dica: x && (
        <>
          <b>{t(ROTULO[p])} · {x.fonte ?? t("fluxo")}</b>
          {x.inicio && <div className="num">{data(x.inicio)} → {data(x.fim)}{x.pregoes ? " · " + t("{n} pregões", { n: x.pregoes }) : ""}</div>}
          <div>{t("Saldo {saldo} de {financeiro} negociados", { saldo: dinheiro(x.saldo, true, mo), financeiro: dinheiro(x.financeiro, false, mo) })}</div>
          {x.etfs && <div>{t("ETFs: {lista}", { lista: x.etfs.join(", ") })}</div>}
          {x.leitura && <div style={{ marginTop: 4 }}>{x.leitura}</div>}
          {x.completo === false && <div className="apagado">{t("Histórico não cobre o período inteiro.")}</div>}
        </>
      ),
    };
  });
}

function TabelaFluxo({ pp, mo }: { pp: FluxoPeriodo[]; mo: Moeda }) {
  const { t } = useIdioma();
  return (
    <div className="tabela-rolagem">
      <table className="dados num">
        <thead><tr><th>{t("Período")}</th><th>{t("Saldo (% do financeiro)")}</th><th>{t("Saldo")}</th><th>{t("Financeiro")}</th><th>{t("Preço")}</th><th>{t("Leitura")}</th></tr></thead>
        <tbody>
          {PERIODOS.map((p) => {
            const x = pp.find((y) => y.periodo === p);
            return (
              <tr key={p}>
                <td>{t(ROTULO[p])}{x?.completo === false ? " *" : ""}</td>
                <td>{pct(x?.saldo_pct, 1, true)}</td><td>{dinheiro(x?.saldo, true, mo)}</td><td>{dinheiro(x?.financeiro, false, mo)}</td>
                <td>{pct(x?.variacao_preco, 1, true)}</td><td style={{ textAlign: "left", whiteSpace: "normal" }}>{x?.leitura ?? "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function GrandesNegocios({ c }: { c: Capital }) {
  const { t } = useIdioma();
  const pers = (["1d", "1s", "1m"] as Periodo[]).filter((p) => c.grandes_negocios[p]);
  if (!pers.length) return <p className="apagado pequeno">{t("Sem barras intraday suficientes para detectar grandes negócios.")}</p>;
  const hoje = c.grandes_negocios["1d"];
  return (
    <>
      <div className="tabela-rolagem">
        <table className="dados num">
          <thead><tr><th>{t("Janela")}</th><th>{t("Episódios")}</th><th>{t("Lado comprador")}</th><th>{t("Lado vendedor")}</th><th>{t("Saldo")}</th></tr></thead>
          <tbody>
            {pers.map((p) => {
              const g = c.grandes_negocios[p]!;
              return <tr key={p}><td>{t(ROTULO[p])}</td><td>{g.n}</td><td>{dinheiro(g.compra, false, moedaDe(c.ticker))}</td><td>{dinheiro(g.venda, false, moedaDe(c.ticker))}</td><td>{dinheiro(g.saldo, true, moedaDe(c.ticker))}</td></tr>;
            })}
          </tbody>
        </table>
      </div>
      {hoje && hoje.maiores.length > 0 && (
        <>
          <h3>{t("Maiores operações do último pregão")}</h3>
          <div className="tabela-rolagem">
            <table className="dados num">
              <thead><tr><th>{t("Início")}</th><th>{t("Duração")}</th><th>{t("Momento")}</th><th>{t("Tipo")}</th><th>{t("Lado provável")}</th><th>{t("Financeiro")}</th></tr></thead>
              <tbody>
                {hoje.maiores.map((e) => (
                  <tr key={e.inicio + e.tipo}>
                    <td>{e.inicio}</td><td>{e.duracao_min} min</td><td>{e.janela}</td>
                    <td style={{ textAlign: "left", whiteSpace: "normal", minWidth: 160 }}>{e.tipo}</td>
                    <td>{e.lado === "compra" ? t("▲ compra") : e.lado === "venda" ? t("▼ venda") : t("◆ neutro")}</td>
                    <td>{dinheiro(e.financeiro, false, moedaDe(c.ticker))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}

type P13 = "10a" | "5a" | "1a" | "6m";
const PERIODOS_13F: P13[] = ["10a", "5a", "1a", "6m"];

function Bloco13F({ inst }: { inst: Institucional }) {
  const { t } = useIdioma();
  const [p, setP] = useState<P13>("1a");
  const est = inst.estado;
  if (!inst.disponivel) {
    if (est && !est.identificado) {
      return (
        <div className="aviso-linha">
          {t("Para ver os 13F (capital institucional declarado em 6m, 1a, 5a e 10a), a SEC exige identificação. O administrador informa o nome e o e-mail em")}{" "}
          <b>{t("Segurança → Configuração deste computador")}</b> {t("(fica só no .env local, fora do git).")}
        </div>
      );
    }
    if (est?.status === "rodando") {
      const frac = est.total ? est.feitos / est.total : 0;
      return (
        <div>
          <div className="pequeno secundario">{t("Baixando carteiras 13F da SEC (uma vez; depois fica em cache): {feitos}/{total}", { feitos: est.feitos, total: est.total })}</div>
          <div style={{ height: 6, background: "var(--superficie-2)", borderRadius: 3, marginTop: 6 }}>
            <div style={{ width: `${frac * 100}%`, height: "100%", background: "var(--compra)", borderRadius: 3 }} />
          </div>
        </div>
      );
    }
    if (est?.status === "erro") return <div className="erro" role="alert">{t("Falha ao ler a SEC: {erro}", { erro: est.erro })}</div>;
    return <div className="apagado pequeno">{t("13F ainda não carregado.")}</div>;
  }
  const per = inst.periodos ?? {};
  const atual = per[p];
  return (
    <>
      <div className="tabela-rolagem">
        <table className="dados num">
          <thead><tr><th>{t("Período (trimestres)")}</th><th>{t("Ações detidas pelo grupo")}</th><th>{t("Variação")}</th><th>{t("Gestores com posição")}</th><th>{t("Dinheiro líquido*")}</th></tr></thead>
          <tbody>
            {PERIODOS_13F.map((k) => {
              const x = per[k];
              if (!x) return null;
              return (
                <tr key={k}>
                  <td>{t(ROTULO[k])} <span className="apagado">({data(x.de)} → {data(x.ate)})</span></td>
                  <td>{acoes(x.acoes_antes)} → {acoes(x.acoes_agora)}</td>
                  <td>{x.variacao_pct === null ? (x.acoes_agora ? t("nova") : "—") : pct(x.variacao_pct, 0, true)}</td>
                  <td>{x.detentores_antes} → {x.detentores_agora} <span className="apagado">{t("de {n}", { n: x.gestores_comparaveis })}</span></td>
                  <td>{dinheiro(x.financeiro_liquido, true)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <h3 style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        {t("Quem mexeu")} <Chips nome={t("período 13F")} opcoes={PERIODOS_13F} valor={p} onChange={setP} rotulo={(v) => t(ROTULO[v])} />
      </h3>
      {atual && atual.movimentos.length ? (
        <div className="tabela-rolagem">
          <table className="dados num">
            <thead><tr><th>{t("Gestor")}</th><th>{t("Movimento")}</th><th>{t("Ações antes → agora")}</th><th>{t("Dinheiro*")}</th></tr></thead>
            <tbody>
              {atual.movimentos.map((m) => (
                <tr key={m.gestor}>
                  <td title={m.pessoa}>{m.gestor}</td>
                  <td>{t({ novo: tt("▲ entrou"), aumentou: tt("▲ aumentou"), reduziu: tt("▼ reduziu"), zerou: tt("▼ zerou") }[m.status])}</td>
                  <td>{acoes(m.acoes_antes)} → {acoes(m.acoes_agora)}</td>
                  <td>{dinheiro(m.financeiro, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="apagado pequeno">{t("Nenhum gestor do grupo mudou a posição neste período.")}</p>}
      <p className="nota">
        {t("Grupo de {n} gestores ativos conhecidos (Berkshire, Bridgewater, Renaissance, Soros, Pershing, Tiger…), lista do trader-skill. *Variação de ações × preço do trimestre atual; ações ajustadas por desdobramento. 13F é trimestral, sai até 45 dias depois e só mostra posições compradas.", { n: inst.n_gestores })}
      </p>
    </>
  );
}

// Sessão 34: os limites dos dados NO TOPO do painel, não só no rodapé — quem lê o número precisa saber o que ele é.
function Limites({ c }: { c: Capital }) {
  const { t } = useIdioma();
  const inst = c.institucional;
  return (
    <div className="limites" role="note" aria-label={t("Limites destes dados")}>
      <p><span aria-hidden="true">⚠</span> <strong>{t("Estimativa.")}</strong> {t("O lado comprador × vendedor é calculado do preço e do volume de cada barra (método BVC). Não é o livro de ofertas nem o registro de quem comprou ou vendeu cada negócio.")}</p>
      {inst.tipo === "13f" && (
        <p><span aria-hidden="true">⚠</span> <strong>{t("13F com atraso.")}</strong> {t("Os gestores entregam até 45 dias depois do fim do trimestre")}
          {inst.trimestre_atual ? " — " + t("o mais recente aqui é o trimestre encerrado em {data}", { data: data(inst.trimestre_atual) }) : ""}.{" "}
          {t("O formulário mostra só posições compradas.")}</p>
      )}
    </div>
  );
}

export function PainelCapital({ ticker }: { ticker: string }) {
  const { t } = useIdioma();
  const q = useCapital(ticker);
  const [tabela, alternar] = useAlternarTabela();
  return (
    <Painel titulo={t("Para onde o capital está indo")}
            subtitulo={t("Saldo comprador − vendedor estimado (BVC) em % do financeiro negociado em cada período")}
            acoes={alternar}>
      <Estado q={q} carregando={t("Calculando fluxo nos 7 períodos…")}>
        {(c) => (
          <>
            <Limites c={c} />
            {tabela ? <TabelaFluxo pp={c.por_periodo} mo={moedaDe(c.ticker)} /> : <BarrasDivergentes linhas={linhas(t, c.por_periodo, moedaDe(c.ticker))} />}
            <div className="legenda">
              <span><i style={{ background: "var(--compra)" }} />{t("saldo comprador")}</span>
              <span><i style={{ background: "var(--venda)" }} />{t("saldo vendedor")}</span>
              <span className="apagado">{t("esmaecido = histórico menor que o período · passe o mouse para a leitura")}</span>
            </div>

            <h3>{c.institucional.tipo === "etfs" ? t("Capital institucional: ETFs à vista") : t("Capital institucional declarado (13F)")}</h3>
            {c.institucional.tipo === "13f" && <Bloco13F inst={c.institucional} />}
            {c.institucional.tipo === "etfs" && (
              <>
                {c.institucional.por_periodo?.length ? (
                  <BarrasDivergentes linhas={linhas(t, c.institucional.por_periodo)} rotuloPos={t("entrada →")} rotuloNeg={t("← saída")} />
                ) : null}
                <p className="nota">{c.institucional.nota} {c.institucional.etfs?.length ? t("ETFs: {lista}.", { lista: c.institucional.etfs.join(", ") }) : ""}</p>
              </>
            )}
            {c.institucional.tipo === "nenhum" && <p className="nota">{c.institucional.nota}</p>}

            <h3>{t("Grandes negócios intraday (lado provável)")}</h3>
            <GrandesNegocios c={c} />
            {c.avisos.map((a) => <div key={a} className="aviso-linha">{a}</div>)}
            <p className="nota">{c.metodo}</p>
          </>
        )}
      </Estado>
    </Painel>
  );
}
