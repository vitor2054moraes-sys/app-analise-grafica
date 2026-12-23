// Mapa de relações (sessão 49): quais ativos da carteira sobem e caem juntos. A matriz É a tabela (o número vai em cada
// célula; a cor só reforça: azul = juntos, vermelho = ao contrário, neutro = sem relação), então serve sem cor e no leitor.
import { useState } from "react";
import { useRelacoes } from "../../api/cliente";
import type { MapaRelacoes, ParRelacao, PeriodoRelacoes } from "../../api/tipos";
import { AvisoFerramenta, Chips, Estado, Painel } from "../../componentes/base";
import { data, num, rotuloTicker } from "../../util/formato";
import { tt, useIdioma } from "../../util/idioma";

const ROTULO: Record<PeriodoRelacoes, string> = { "3m": tt("3 meses"), "6m": tt("6 meses"), "1a": tt("1 ano") };
const fundo = (r: number) => `color-mix(in srgb, var(${r >= 0 ? "--compra" : "--venda"}) ${Math.round(Math.abs(r) * 45)}%, var(--superficie))`;
/** Duas casas, sem o "-0,00" de um número minúsculo. */
const corr = (r: number) => num(Math.abs(r) < 0.005 ? 0 : r, 2);
const lista = (xs: string[]) => xs.map(rotuloTicker).join(", ");

function Pares({ titulo, pares }: { titulo: string; pares: ParRelacao[] }) {
  return (
    <div className="col-6">
      <h3 className="titulo-lista">{titulo}</h3>
      <ul className="lista-ligacoes">
        {pares.map((e) => <li key={e.a + e.b}><span>{rotuloTicker(e.a)} — {rotuloTicker(e.b)}</span><span className="num">{corr(e.r)}</span></li>)}
      </ul>
    </div>
  );
}

function Conteudo({ d, abrir }: { d: MapaRelacoes; abrir: (t: string) => void }) {
  const { t } = useIdioma();
  const fora = [...(d.sem_dados ?? []), ...(d.fora ?? [])];
  const avisoFora = fora.length > 0 && <p className="aviso-linha pequeno">{t("Fora do mapa, por falta de histórico: {lista}.", { lista: lista(fora) })}</p>;
  if (!d.ok) {
    return <>{avisoFora}<p className="apagado">{d.motivo === "poucos_dias"
      ? t("Os ativos desta carteira têm poucos dias em comum para comparar.")
      : t("O mapa precisa de pelo menos 2 ativos com histórico. Ponha mais ativos na carteira, na vista Ativos.")}</p></>;
  }
  return (
    <>
      {avisoFora}
      {d.grupos.length > 0
        ? <><p style={{ margin: "0 0 4px" }}><b>{t("Andam juntos")}</b></p>
          <ul className="lista-grupos">{d.grupos.map((g) => <li key={g.join()}>{lista(g)}</li>)}</ul></>
        : <p style={{ marginTop: 0 }}><b>{t("Nenhum grupo: os ativos desta carteira se movem de forma bem independente.")}</b></p>}
      {d.sozinhos.length > 0 && d.grupos.length > 0 && <p className="pequeno secundario">{t("Seguem caminho próprio: {lista}.", { lista: lista(d.sozinhos) })}</p>}
      <div className="tabela-rolagem">
        <table className="mapa-relacoes">
          <caption className="sr-only">{t("Correlação dos retornos diários entre cada par de ativos")}</caption>
          <thead><tr><td />{d.ativos.map((a) => <th key={a} scope="col" title={a}>{rotuloTicker(a)}</th>)}</tr></thead>
          <tbody>
            {d.ativos.map((a, i) => (
              <tr key={a}>
                <th scope="row"><button type="button" className="link-ativo" onClick={() => abrir(a)}>{rotuloTicker(a)}</button></th>
                {d.matriz[i].map((r, j) => i === j
                  ? <td key={j} className="proprio">·</td>
                  : <td key={j} className="num" style={{ background: fundo(r) }}
                        title={t("{a} e {b}: correlação {r}", { a: rotuloTicker(a), b: rotuloTicker(d.ativos[j]), r: corr(r) })}>
                      <span className={Math.abs(r) < d.limiar_ruido ? "ruido" : undefined}>{corr(r)}</span></td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="pequeno secundario">{t("1 = sobem e caem juntos · 0 = sem relação · −1 = um sobe quando o outro cai. Número em itálico (entre −{x} e {x}): não se separa do acaso neste período.", { x: num(d.limiar_ruido, 2) })}</p>
      <div className="grade-paineis">
        <Pares titulo={t("A ligação mais forte de cada um")} pares={d.espinha} />
        <Pares titulo={t("Os pares menos parecidos")} pares={d.opostos} />
      </div>
      <p className="nota">{t("Correlação dos retornos de {n} dias em que todos negociaram, de {de} a {ate}. Muda com o tempo, costuma subir nas quedas e não diz quem puxa quem.", { n: d.dias, de: data(d.de), ate: data(d.ate) })}</p>
      <AvisoFerramenta fonte="Yahoo Finance" />
    </>
  );
}

export function PainelRelacoes({ cid, abrir }: { cid: string; abrir: (t: string) => void }) {
  const { t } = useIdioma();
  const [periodo, setPeriodo] = useState<PeriodoRelacoes>("1a");
  const q = useRelacoes(cid, periodo);
  return (
    <Painel titulo={t("Mapa de relações")} subtitulo={t("Quais ativos da carteira sobem e caem juntos")}
            acoes={<Chips opcoes={["3m", "6m", "1a"] as const} valor={periodo} onChange={setPeriodo} nome={t("Período")} rotulo={(p) => t(ROTULO[p])} />}>
      <Estado q={q} carregando={t("Comparando os ativos da carteira…")}>{(d) => <Conteudo d={d} abrir={abrir} />}</Estado>
    </Painel>
  );
}
