import { useAnatomia } from "../../api/cliente";
import type { GrupoAnatomia } from "../../api/tipos";
import { Estado, useAlternarTabela } from "../../componentes/base";
import { BarrasDivergentes } from "../../componentes/graficos";
import { num, pct } from "../../util/formato";

const NOME_MES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
  "novembro", "dezembro"];

function Grupo({ g, titulo, unidade }: { g: GrupoAnatomia; titulo: string; unidade: string }) {
  const [tabela, botao] = useAlternarTabela();
  const ha = g.destaques.length > 0;
  return (
    <div>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
        <h3 style={{ margin: "12px 0 4px" }}>{titulo}</h3>
        <span style={{ marginLeft: "auto" }}>{botao}</span>
      </div>
      <p className="pequeno secundario" style={{ margin: "0 0 6px" }}>
        {ha ? <>Destaque contra o acaso: <b>{g.destaques.join(", ")}</b> (q &lt; 0,10 depois de corrigir pelos {g.n_testes} testes, mesmo sinal nas duas metades).</>
          : <>Nenhum {unidade} se destaca do acaso depois de corrigir pelos {g.n_testes} testes — as diferenças abaixo cabem no ruído.</>}
      </p>
      {tabela ? (
        <div className="tabela-rolagem">
          <table className="dados">
            <thead><tr><th>{unidade}</th><th>Retorno médio</th><th>Mediana</th><th>Positivos</th><th>vs. resto</th><th>q</th><th>n</th></tr></thead>
            <tbody>
              {g.linhas.map((l) => (
                <tr key={l.rotulo}><td>{l.rotulo}{l.destaque ? " ✓" : ""}</td><td className="num">{pct(l.media, 2, true)}</td>
                  <td className="num">{pct(l.mediana, 2, true)}</td><td className="num">{pct(l.positivos, 0)}</td>
                  <td className="num">{pct(l.diferenca, 2, true)}</td><td className="num">{num(l.q_valor, 2)}</td><td className="num">{l.n}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <BarrasDivergentes rotuloPos="sobe →" rotuloNeg="← cai" linhas={g.linhas.map((l) => ({
          chave: l.rotulo, rotulo: l.rotulo, valor: l.media, texto: pct(l.media, 2, true),
          detalhe: `${pct(l.positivos, 0)} positivos`, esmaecido: ha && !l.destaque,
          dica: <><b>{l.rotulo}{l.destaque ? " — destaque" : ""}</b>Média {pct(l.media, 2, true)} · mediana {pct(l.mediana, 2, true)}<br />
            {pct(l.positivos, 0)} positivos em {l.n} · vs. resto {pct(l.diferenca, 2, true)} · q = {num(l.q_valor, 2)}</>,
        }))} />
      )}
    </div>
  );
}

export function Anatomia({ ticker }: { ticker: string }) {
  const q = useAnatomia(ticker);
  return (
    <Estado q={q} carregando="Calculando a sazonalidade…">
      {(a) => (
        <div>
          <p className="secundario" style={{ marginTop: 0 }}>
            {num(a.anos, 1)} anos de histórico. Cada mês (e dia da semana) é comparado com todos os outros; a diferença só
            vira destaque se sobreviver à correção pelos testes feitos juntos e aparecer nas duas metades do período.
          </p>
          {a.mes_atual && (
            <div className="aviso-linha">
              Estamos em <b>{NOME_MES[a.mes_atual.grupo]}</b>: média histórica de <b className="num">{pct(a.mes_atual.media, 2, true)}</b>,
              positivo em <span className="num">{pct(a.mes_atual.positivos, 0)}</span> de {a.mes_atual.n} anos —{" "}
              {a.mes_atual.destaque ? "diferença que bate o acaso." : "sem diferença estatística em relação aos outros meses."}
            </div>
          )}
          <Grupo g={a.meses} titulo="Retorno médio por mês do ano" unidade="mês" />
          <Grupo g={a.dias} titulo="Retorno médio por dia da semana" unidade="dia" />
        </div>
      )}
    </Estado>
  );
}
