// Painel da comparação: "os dois seguem uma tendência semelhante?" respondido nos RETORNOS
// (correlação, beta, mesma direção contra o acaso, estabilidade), não no desenho dos preços.
import type { UseQueryResult } from "@tanstack/react-query";
import type { Comparacao, PontoLinha } from "../../api/tipos";
import { Numero, Painel, useAlternarTabela } from "../../componentes/base";
import { GraficoLinha } from "../../componentes/graficos";
import { num, pct, sinalClasse } from "../../util/formato";

const isoDe = (t: number) => new Date(t * 1000).toISOString().slice(0, 10);
const paraLinha = (pts: PontoLinha[]) => pts.map((p) => ({ data: isoDe(p.time), valor: p.value }));

export function PainelComparacao({ ticker, q, fechar }: { ticker: string; q: UseQueryResult<Comparacao>; fechar: () => void }) {
  const [tabela, botaoTabela] = useAlternarTabela();
  const c = q.data;
  const nome = c ? `${ticker} × ${c.com}` : "Comparação";
  return (
    <Painel titulo={nome}
            subtitulo={c ? `${c.nome_com} · medido nos retornos de cada barra: subir junto no período não basta, é preciso subir e cair nos mesmos momentos` : "carregando…"}
            acoes={<>{c?.disponivel && botaoTabela}<button type="button" className="botao fantasma pequeno" onClick={fechar}>✕ Parar de comparar</button></>}>
      {q.isLoading && <div className="carregando">Comparando…</div>}
      {q.error && <div className="erro" role="alert">Não foi possível comparar: {(q.error as Error).message}</div>}
      {c && !c.disponivel && <div className="nota" role="status">{c.motivo}</div>}
      {c?.disponivel && (
        <>
          <div className="numeros quebra">
            <Numero rotulo="Movimento conjunto" valor={primeiraMaiuscula(c.faixa ?? "—")}
                    ref_={`correlação ${num(c.pearson, 2)} · IC 95% ${num(c.pearson_ic95?.[0], 2)} a ${num(c.pearson_ic95?.[1], 2)}`}
                    dica="Correlação de Pearson dos retornos; o intervalo de confiança vem da transformação z de Fisher" />
            <Numero rotulo="Mesma direção" valor={pct(c.mesma_direcao, 0)} ref_={`o acaso daria ${pct(c.mesma_direcao_acaso, 0)}`}
                    dica="Fração das barras em que os dois subiram juntos ou caíram juntos" />
            <Numero rotulo="Beta" valor={c.beta == null ? "—" : `${num(c.beta, 2)}×`}
                    ref_={`a cada 1% de ${c.com}, ${ticker} andou ${num(c.beta, 2)}% em média`} />
            <Numero rotulo="No período" valor={<span className={sinalClasse(c.retorno_a)}>{pct(c.retorno_a, 1, true)}</span>}
                    ref_={<>{c.com}: <span className={sinalClasse(c.retorno_b)}>{pct(c.retorno_b, 1, true)}</span></>} />
            <Numero rotulo="Estabilidade" valor={c.estavel ? "✓ Estável" : "⚠ Muda"}
                    ref_={`1ª metade ${num(c.metades?.[0], 2)} · 2ª ${num(c.metades?.[1], 2)}`}
                    dica="Correlação em cada metade do período: se troca de sinal ou some, a relação não é confiável" />
          </div>
          <p style={{ margin: "8px 0 12px" }}>{c.leitura}</p>
          {tabela ? (
            <div className="tabela-rolagem" style={{ maxHeight: 340 }}>
              <table className="dados">
                <thead><tr><th>Data</th><th>Correlação móvel ({c.janela_movel} barras)</th><th>Força relativa (base 100)</th></tr></thead>
                <tbody>
                  {c.razao.map((r) => {
                    const m = c.movel.find((x) => x.time === r.time);
                    return <tr key={r.time}><td className="num">{isoDe(r.time).split("-").reverse().join("/")}</td>
                      <td className="num">{m ? num(m.value, 2) : "—"}</td><td className="num">{num(r.value, 1)}</td></tr>;
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="grade-paineis">
              <div className="col-6">
                <h3 className="subtitulo-grafico">Correlação móvel de {c.janela_movel} barras</h3>
                <GraficoLinha pontos={paraLinha(c.movel)} dominio={[-1, 1]} referencia={0} formatar={(v) => num(v, 2)}
                              rotulo={`Correlação móvel dos retornos de ${ticker} e ${c.com}`} altura={170} />
                <div className="nota">Acima de 0: andam juntos; abaixo: em sentidos opostos. Oscilar muito = relação instável.</div>
              </div>
              <div className="col-6">
                <h3 className="subtitulo-grafico">Força relativa: {ticker} ÷ {c.com} (base 100)</h3>
                <GraficoLinha pontos={paraLinha(c.razao)} referencia={100} formatar={(v) => num(v, 1)}
                              rotulo={`Razão entre ${ticker} e ${c.com}, base 100`} altura={170} />
                <div className="nota">Subindo: {ticker} rende mais que {c.com}; caindo: rende menos (gráfico de spread).</div>
              </div>
            </div>
          )}
          <div className="nota">{c.n} retornos em comum · Spearman {num(c.spearman, 2)} · p = {num(c.p_valor, 3)}</div>
        </>
      )}
    </Painel>
  );
}

function primeiraMaiuscula(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
