import type { UseQueryResult } from "@tanstack/react-query";
import { useEstudoMedo } from "../../api/cliente";
import type { CelulaEstudoMedo, EstudoMedo } from "../../api/tipos";
import { Estado, Painel } from "../../componentes/base";
import { data, num, pct, pp } from "../../util/formato";
import { useIdioma } from "../../util/idioma";

/** Sessão 38: o que aconteceu DEPOIS das entradas em medo extremo ou ganância extrema, contra um dia qualquer dos
 *  mesmos ativos (princípio 2: teste, Benjamini-Hochberg e as duas metades do período; sem isso, "sem vantagem").
 *  O texto do resultado é montado AQUI a partir dos códigos (o servidor manda números), para sair em PT ou EN. */
function Resultado({ c }: { c: CelulaEstudoMedo }) {
  const { t } = useIdioma();
  if (c.veredito === "poucos_casos") return <span className="apagado">○ {t("Poucos casos")}</span>;
  const q = num(c.q, 2);
  if (c.veredito === "diferenca") {
    return <b>◆ {c.sentido === "mais" ? t("Subiu mais que num dia qualquer") : t("Subiu menos que num dia qualquer")} (q = {q})</b>;
  }
  const motivo = c.q != null && c.q < 0.05 && !c.estavel ? t("muda entre as metades do período") : `q = ${q}`;
  return <span>— {t("Sem vantagem")} ({motivo})</span>;
}

function Conteudo({ e, juntos }: { e: EstudoMedo; juntos: boolean }) {
  const { t } = useIdioma();
  const lado = (l: string) => (l === "medo" ? t("Medo extremo") : t("Ganância extrema"));
  if (!e.n_entradas) return <p className="apagado pequeno">{t("O índice não entrou em nenhum extremo no histórico disponível.")}</p>;
  return (
    <>
      <p className="pequeno secundario">
        {t("{n} entradas nos extremos de {de} a {ate}.", { n: e.n_entradas, de: data(e.de), ate: data(e.ate) })}
        {juntos && " " + t("{n} ativos juntos, no máximo {m} casos por semana.", { n: e.n_ativos, m: e.max_por_semana ?? "—" })}
        {" " + t("Menos de {n} casos: a linha só descreve, sem teste.", { n: e.n_min })}
      </p>
      {e.fora && e.fora.length > 0 && (
        <p className="aviso-linha pequeno">{t("Sem histórico para o índice: {lista}.", { lista: e.fora.join(", ") })}</p>
      )}
      <div className="tabela-rolagem">
        <table className="dados compacta">
          <caption className="sr-only">{t("O que aconteceu depois das entradas nos extremos, contra um dia qualquer")}</caption>
          <thead>
            <tr>
              <th scope="col">{t("Extremo")}</th>
              <th scope="col">{t("Depois de")}</th>
              <th scope="col" className="num">{t("Casos")}</th>
              <th scope="col" className="num" title={t("Fração dos casos em que o preço estava mais alto no fim do prazo")}>{t("Subiu")}</th>
              <th scope="col" className="num">{t("Mediana")}</th>
              <th scope="col" className="num">{t("Subiu (dia qualquer)")}</th>
              <th scope="col" className="num">{t("Mediana (dia qualquer)")}</th>
              <th scope="col">{t("Resultado")}</th>
            </tr>
          </thead>
          <tbody>
            {e.celulas.map((c) => (
              <tr key={`${c.lado}${c.horizonte}`}>
                <td>{lado(c.lado)}</td>
                <td>{t("{n} pregões", { n: c.horizonte })}</td>
                <td className="num">{c.n}</td>
                <td className="num">{pct(c.casos?.subiu, 0)}</td>
                <td className="num">{pp(c.casos?.mediana, 1)}</td>
                <td className="num apagado">{pct(c.base?.subiu, 0)}</td>
                <td className="num apagado">{pp(c.base?.mediana, 1)}</td>
                <td><Resultado c={c} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {e.casos.length > 0 && (
        <details>
          <summary className="pequeno">{t("Os casos (as {n} entradas mais recentes)", { n: e.casos.length })}</summary>
          <div className="tabela-rolagem">
            <table className="dados compacta">
              <thead>
                <tr>
                  <th scope="col">{t("Data")}</th>
                  {juntos && <th scope="col">{t("Ativo")}</th>}
                  <th scope="col">{t("Extremo")}</th>
                  <th scope="col" className="num">{t("Índice")}</th>
                  {e.horizontes.map((h) => <th key={h} scope="col" className="num">{t("{n} pregões", { n: h })}</th>)}
                </tr>
              </thead>
              <tbody>
                {e.casos.map((c) => (
                  <tr key={`${c.data}${c.ticker}`}>
                    <td>{data(c.data)}</td>
                    {juntos && <td>{c.ticker}</td>}
                    <td>{lado(c.lado)}</td>
                    <td className="num">{Math.floor(c.valor)}</td>
                    {e.horizontes.map((h) => <td key={h} className="num">{pp(c[`r${h}`] as number | null, 1)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      <p className="nota">{t(e.nota)}</p>
    </>
  );
}

export function EstudoExtremos({ q, juntos = false }: { q: UseQueryResult<EstudoMedo>; juntos?: boolean }) {
  const { t } = useIdioma();
  return (
    <Estado q={q} carregando={t("Medindo o que aconteceu depois de cada entrada…")}>
      {(e) => <Conteudo e={e} juntos={juntos} />}
    </Estado>
  );
}

/** O estudo do ativo aberto, num painel próprio na largura toda da Visão geral (a tabela não cabe na coluna do medo).
 *  Rota própria: o painel do medo não espera por ele. */
export function PainelEstudoMedo({ ticker }: { ticker: string }) {
  const { t } = useIdioma();
  const q = useEstudoMedo(ticker);
  return (
    <Painel titulo={t("Depois das entradas nos extremos")}
            subtitulo={t("O que o preço fez depois de cada entrada em medo extremo ou ganância extrema, contra um dia qualquer")}>
      <EstudoExtremos q={q} />
    </Painel>
  );
}
