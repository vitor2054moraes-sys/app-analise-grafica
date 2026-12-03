import { useState } from "react";
import { useCapital } from "../../api/cliente";
import { PERIODOS, ROTULO, type Capital, type FluxoPeriodo, type Institucional, type Periodo } from "../../api/tipos";
import { Chips, Estado, Painel, useAlternarTabela } from "../../componentes/base";
import { BarrasDivergentes, type LinhaDivergente } from "../../componentes/graficos";
import { acoes, data, dinheiro, moedaDe, pct, type Moeda } from "../../util/formato";

function linhas(pp: FluxoPeriodo[], mo: Moeda = "US$"): LinhaDivergente[] {
  return PERIODOS.map((p) => {
    const x = pp.find((y) => y.periodo === p);
    const ok = x && x.saldo_pct !== undefined && x.saldo_pct !== null;
    return {
      chave: p, rotulo: ROTULO[p], valor: ok ? x!.saldo_pct! : null, esmaecido: x?.completo === false,
      texto: ok ? `${pct(x!.saldo_pct, 1, true)} · ${dinheiro(x!.saldo, true, mo)}` : "",
      detalhe: x?.variacao_preco !== undefined && x?.variacao_preco !== null ? `preço ${pct(x.variacao_preco, 1, true)}` : undefined,
      dica: x && (
        <>
          <b>{ROTULO[p]} · {x.fonte ?? "fluxo"}</b>
          {x.inicio && <div className="num">{data(x.inicio)} → {data(x.fim)}{x.pregoes ? ` · ${x.pregoes} pregões` : ""}</div>}
          <div>Saldo {dinheiro(x.saldo, true, mo)} de {dinheiro(x.financeiro, false, mo)} negociados</div>
          {x.etfs && <div>ETFs: {x.etfs.join(", ")}</div>}
          {x.leitura && <div style={{ marginTop: 4 }}>{x.leitura}</div>}
          {x.completo === false && <div className="apagado">Histórico não cobre o período inteiro.</div>}
        </>
      ),
    };
  });
}

function TabelaFluxo({ pp, mo }: { pp: FluxoPeriodo[]; mo: Moeda }) {
  return (
    <div className="tabela-rolagem">
      <table className="dados num">
        <thead><tr><th>Período</th><th>Saldo (% do financeiro)</th><th>Saldo</th><th>Financeiro</th><th>Preço</th><th>Leitura</th></tr></thead>
        <tbody>
          {PERIODOS.map((p) => {
            const x = pp.find((y) => y.periodo === p);
            return (
              <tr key={p}>
                <td>{ROTULO[p]}{x?.completo === false ? " *" : ""}</td>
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
  const pers = (["1d", "1s", "1m"] as Periodo[]).filter((p) => c.grandes_negocios[p]);
  if (!pers.length) return <p className="apagado pequeno">Sem barras intraday suficientes para detectar grandes negócios.</p>;
  const hoje = c.grandes_negocios["1d"];
  return (
    <>
      <div className="tabela-rolagem">
        <table className="dados num">
          <thead><tr><th>Janela</th><th>Episódios</th><th>Lado comprador</th><th>Lado vendedor</th><th>Saldo</th></tr></thead>
          <tbody>
            {pers.map((p) => {
              const g = c.grandes_negocios[p]!;
              return <tr key={p}><td>{ROTULO[p]}</td><td>{g.n}</td><td>{dinheiro(g.compra, false, moedaDe(c.ticker))}</td><td>{dinheiro(g.venda, false, moedaDe(c.ticker))}</td><td>{dinheiro(g.saldo, true, moedaDe(c.ticker))}</td></tr>;
            })}
          </tbody>
        </table>
      </div>
      {hoje && hoje.maiores.length > 0 && (
        <>
          <h3>Maiores operações do último pregão</h3>
          <div className="tabela-rolagem">
            <table className="dados num">
              <thead><tr><th>Início</th><th>Duração</th><th>Momento</th><th>Tipo</th><th>Lado provável</th><th>Financeiro</th></tr></thead>
              <tbody>
                {hoje.maiores.map((e) => (
                  <tr key={e.inicio + e.tipo}>
                    <td>{e.inicio}</td><td>{e.duracao_min} min</td><td>{e.janela}</td>
                    <td style={{ textAlign: "left", whiteSpace: "normal", minWidth: 160 }}>{e.tipo}</td>
                    <td>{e.lado === "compra" ? "▲ compra" : e.lado === "venda" ? "▼ venda" : "◆ neutro"}</td>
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
  const [p, setP] = useState<P13>("1a");
  const est = inst.estado;
  if (!inst.disponivel) {
    if (est && !est.identificado) {
      return (
        <div className="aviso-linha">
          Para ver os 13F (capital institucional declarado em 6m, 1a, 5a e 10a), a SEC exige identificação.
          O administrador informa o nome e o e-mail em <b>Segurança → Configuração deste computador</b> (fica só no <code>.env</code> local, fora do git).
        </div>
      );
    }
    if (est?.status === "rodando") {
      const frac = est.total ? est.feitos / est.total : 0;
      return (
        <div>
          <div className="pequeno secundario">Baixando carteiras 13F da SEC (uma vez; depois fica em cache): {est.feitos}/{est.total}</div>
          <div style={{ height: 6, background: "var(--superficie-2)", borderRadius: 3, marginTop: 6 }}>
            <div style={{ width: `${frac * 100}%`, height: "100%", background: "var(--compra)", borderRadius: 3 }} />
          </div>
        </div>
      );
    }
    if (est?.status === "erro") return <div className="erro" role="alert">Falha ao ler a SEC: {est.erro}</div>;
    return <div className="apagado pequeno">13F ainda não carregado.</div>;
  }
  const per = inst.periodos ?? {};
  const atual = per[p];
  return (
    <>
      <div className="tabela-rolagem">
        <table className="dados num">
          <thead><tr><th>Período (trimestres)</th><th>Ações detidas pelo grupo</th><th>Variação</th><th>Gestores com posição</th><th>Dinheiro líquido*</th></tr></thead>
          <tbody>
            {PERIODOS_13F.map((k) => {
              const x = per[k];
              if (!x) return null;
              return (
                <tr key={k}>
                  <td>{ROTULO[k]} <span className="apagado">({data(x.de)} → {data(x.ate)})</span></td>
                  <td>{acoes(x.acoes_antes)} → {acoes(x.acoes_agora)}</td>
                  <td>{x.variacao_pct === null ? (x.acoes_agora ? "nova" : "—") : pct(x.variacao_pct, 0, true)}</td>
                  <td>{x.detentores_antes} → {x.detentores_agora} <span className="apagado">de {x.gestores_comparaveis}</span></td>
                  <td>{dinheiro(x.financeiro_liquido, true)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <h3 style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        Quem mexeu <Chips nome="período 13F" opcoes={PERIODOS_13F} valor={p} onChange={setP} rotulo={(v) => ROTULO[v]} />
      </h3>
      {atual && atual.movimentos.length ? (
        <div className="tabela-rolagem">
          <table className="dados num">
            <thead><tr><th>Gestor</th><th>Movimento</th><th>Ações antes → agora</th><th>Dinheiro*</th></tr></thead>
            <tbody>
              {atual.movimentos.map((m) => (
                <tr key={m.gestor}>
                  <td title={m.pessoa}>{m.gestor}</td>
                  <td>{{ novo: "▲ entrou", aumentou: "▲ aumentou", reduziu: "▼ reduziu", zerou: "▼ zerou" }[m.status]}</td>
                  <td>{acoes(m.acoes_antes)} → {acoes(m.acoes_agora)}</td>
                  <td>{dinheiro(m.financeiro, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="apagado pequeno">Nenhum gestor do grupo mudou a posição neste período.</p>}
      <p className="nota">
        Grupo de {inst.n_gestores} gestores ativos conhecidos (Berkshire, Bridgewater, Renaissance, Soros, Pershing, Tiger…), lista do
        trader-skill. *Variação de ações × preço do trimestre atual; ações ajustadas por desdobramento. 13F é trimestral, sai até 45 dias
        depois e só mostra posições compradas.
      </p>
    </>
  );
}

// Sessão 34: os limites dos dados NO TOPO do painel, não só no rodapé — quem lê o número precisa saber o que ele é.
function Limites({ c }: { c: Capital }) {
  const inst = c.institucional;
  return (
    <div className="limites" role="note" aria-label="Limites destes dados">
      <p><span aria-hidden="true">⚠</span> <strong>Estimativa.</strong> O lado comprador × vendedor é calculado do preço e do
        volume de cada barra (método BVC). Não é o livro de ofertas nem o registro de quem comprou ou vendeu cada negócio.</p>
      {inst.tipo === "13f" && (
        <p><span aria-hidden="true">⚠</span> <strong>13F com atraso.</strong> Os gestores entregam até 45 dias depois do fim do
          trimestre{inst.trimestre_atual ? ` — o mais recente aqui é o trimestre encerrado em ${data(inst.trimestre_atual)}` : ""}. O
          formulário mostra só posições compradas.</p>
      )}
    </div>
  );
}

export function PainelCapital({ ticker }: { ticker: string }) {
  const q = useCapital(ticker);
  const [tabela, alternar] = useAlternarTabela();
  return (
    <Painel titulo="Para onde o capital está indo"
            subtitulo="Saldo comprador − vendedor estimado (BVC) em % do financeiro negociado em cada período"
            acoes={alternar}>
      <Estado q={q} carregando="Calculando fluxo nos 7 períodos…">
        {(c) => (
          <>
            <Limites c={c} />
            {tabela ? <TabelaFluxo pp={c.por_periodo} mo={moedaDe(c.ticker)} /> : <BarrasDivergentes linhas={linhas(c.por_periodo, moedaDe(c.ticker))} />}
            <div className="legenda">
              <span><i style={{ background: "var(--compra)" }} />saldo comprador</span>
              <span><i style={{ background: "var(--venda)" }} />saldo vendedor</span>
              <span className="apagado">esmaecido = histórico menor que o período · passe o mouse para a leitura</span>
            </div>

            <h3>{c.institucional.tipo === "etfs" ? "Capital institucional: ETFs à vista" : "Capital institucional declarado (13F)"}</h3>
            {c.institucional.tipo === "13f" && <Bloco13F inst={c.institucional} />}
            {c.institucional.tipo === "etfs" && (
              <>
                {c.institucional.por_periodo?.length ? (
                  <BarrasDivergentes linhas={linhas(c.institucional.por_periodo)} rotuloPos="entrada →" rotuloNeg="← saída" />
                ) : null}
                <p className="nota">{c.institucional.nota} {c.institucional.etfs?.length ? `ETFs: ${c.institucional.etfs.join(", ")}.` : ""}</p>
              </>
            )}
            {c.institucional.tipo === "nenhum" && <p className="nota">{c.institucional.nota}</p>}

            <h3>Grandes negócios intraday (lado provável)</h3>
            <GrandesNegocios c={c} />
            {c.avisos.map((a) => <div key={a} className="aviso-linha">{a}</div>)}
            <p className="nota">{c.metodo}</p>
          </>
        )}
      </Estado>
    </Painel>
  );
}
