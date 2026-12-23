// Mundo e inflação (sessão 49): o risco geopolítico medido pelo noticiário (índice GPR) e a inflação com o juro real do
// Brasil e dos EUA. Cada painel tem a própria consulta: uma fonte fora não apaga a outra. Tudo aqui descreve; nada prevê.
import { useState } from "react";
import { useGeopolitica, useInflacao } from "../../api/cliente";
import type { FaixaGeopolitica, ItemInflacao } from "../../api/tipos";
import { AvisoFerramenta, Chips, Estado, Numero, Painel } from "../../componentes/base";
import { GraficoLinha } from "../../componentes/graficos";
import { data, num, pct } from "../../util/formato";
import { tt, useIdioma } from "../../util/idioma";

const FAIXA: Record<FaixaGeopolitica, { icone: string; nome: string }> = {
  muito_alto: { icone: "◆", nome: tt("muito acima do normal") },
  alto: { icone: "▲", nome: tt("acima do normal") },
  normal: { icone: "●", nome: tt("dentro do normal") },
  baixo: { icone: "▽", nome: tt("abaixo do normal") },
};
const inteiro = (v: number) => num(v, 0);
const taxa = (v: number | null | undefined, casas = 1) => (v == null ? "—" : `${num(v, casas)}%`);
const mes = (iso: string | null | undefined) => (iso ? iso.slice(0, 7).split("-").reverse().join("/") : "—");

function PainelGeopolitica() {
  const { t } = useIdioma();
  const q = useGeopolitica();
  return (
    <Painel titulo={t("Risco geopolítico")}
            subtitulo={q.data?.ok ? t("Quanto os jornais falam de guerra e tensão entre países · dados até {ate}", { ate: data(q.data.ate) }) : undefined}>
      <Estado q={q}>
        {(d) => {
          if (!d.ok) return <p className="apagado">{t("Sem histórico suficiente para a leitura.")}</p>;
          const f = FAIXA[d.faixa];
          const pontos = d.serie.map(([dia, valor]) => ({ data: dia, valor }));
          return (
            <>
              <p style={{ marginTop: 0 }}>
                <b><span aria-hidden="true">{f.icone}</span> {t("O noticiário está {faixa}.", { faixa: t(f.nome) })}</b>{" "}
                {t("A média dos últimos 30 dias é maior que a de {p}% dos dias dos {n} anos anteriores.", { p: Math.floor(d.percentil), n: d.anos_percentil })}
              </p>
              <div className="numeros quebra">
                <Numero rotulo={t("Média de 30 dias")} valor={inteiro(d.media30)} ref_={t("100 = média de 1985 a 2019")} />
                <Numero rotulo={t("Em 30 dias")} valor={pct(d.var_30d, 0, true)} ref_={t("variação da média")} />
                <Numero rotulo={t("Em 1 ano")} valor={pct(d.var_1a, 0, true)} ref_={t("variação da média")} />
                <Numero rotulo={t("Ameaças")} valor={num(d.ameacas, 0)} ref_={t("tensão e preparativos")} />
                <Numero rotulo={t("Atos")} valor={num(d.atos, 0)} ref_={t("guerra e ataques")} />
              </div>
              <GraficoLinha pontos={pontos} formatar={inteiro} referencia={100} cor="var(--tinta-2)" altura={210}
                            rotulo={t("Risco geopolítico, média de 30 dias")} />
              <p className="pequeno secundario">{t("Maiores episódios em 5 anos:")}{" "}
                {d.picos.map((p) => `${data(p.data)} (${inteiro(p.valor)})`).join(" · ")}</p>
              <p className="nota">{t("O índice conta a parte das notícias de 10 jornais em inglês que trata de tensão geopolítica, e a fonte revisa dias passados. Ele mede o noticiário, não o mercado.")}{" "}
                {t("Fonte:")} <a href={d.pagina} target="_blank" rel="noreferrer noopener">{d.credito}</a>.</p>
              <AvisoFerramenta />
            </>
          );
        }}
      </Estado>
    </Painel>
  );
}

const INDICES: Record<ItemInflacao["id"], { nome: string; oque: string }> = {
  ipca: { nome: tt("IPCA (Brasil)"), oque: tt("a inflação oficial do Brasil") },
  igpm: { nome: tt("IGP-M (Brasil)"), oque: tt("muito usado em aluguel; sente mais o dólar e o atacado") },
  cpi: { nome: tt("CPI (EUA)"), oque: tt("a inflação ao consumidor dos EUA") },
};

function PainelInflacao() {
  const { t } = useIdioma();
  const q = useInflacao();
  const [id, setId] = useState<ItemInflacao["id"]>("ipca");
  return (
    <Painel titulo={t("Inflação e juro real")} subtitulo={t("Quanto os preços subiram em 12 meses e quanto o juro rende acima disso")}>
      <Estado q={q}>
        {(d) => {
          const atual = d.itens.find((i) => i.id === id);
          const pontos = (atual?.serie ?? []).map(([dia, valor]) => ({ data: dia, valor }));
          const rotulo = t("{indice}, acumulado em 12 meses", { indice: t(INDICES[id].nome) });
          return (
            <>
              {d.avisos.length > 0 && <div className="aviso-linha" role="status">{t("Parte das fontes não respondeu: {lista}", { lista: d.avisos.join(" · ") })}</div>}
              <div className="numeros quebra">
                {d.juros.map((j) => (
                  <Numero key={j.pais} rotulo={j.pais === "BR" ? t("Juro real no Brasil") : t("Juro real nos Estados Unidos")} valor={taxa(j.real, 2)}
                          ref_={t("juro de {juro} contra inflação de {inflacao}", { juro: taxa(j.juro, 2), inflacao: taxa(j.inflacao, 2) })} />
                ))}
              </div>
              <div className="tabela-rolagem">
                <table className="dados compacta tabela-inflacao">
                  <thead><tr><th scope="col">{t("Índice")}</th><th scope="col">{t("12 meses")}</th><th scope="col">{t("Há 1 ano")}</th><th scope="col">{t("No mês")}</th></tr></thead>
                  <tbody>
                    {d.itens.map((i) => (
                      <tr key={i.id}>
                        <td><b>{t(INDICES[i.id].nome)}</b><br /><span className="apagado pequeno">{t(INDICES[i.id].oque)}</span></td>
                        {i.ok ? <><td className="num">{taxa(i.doze, 2)}</td><td className="num">{taxa(i.doze_ha_1a, 2)}</td>
                          <td className="num">{taxa(i.no_mes, 2)}<br /><span className="apagado pequeno">{mes(i.mes_do_dado)}</span></td></>
                          : <td colSpan={3} className="esq apagado">{t("sem dado agora")}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div style={{ margin: "12px 0 8px" }}>
                <Chips opcoes={["ipca", "igpm", "cpi"] as const} valor={id} onChange={setId} nome={t("Índice do gráfico")} rotulo={(x) => t(INDICES[x].nome)} />
              </div>
              <GraficoLinha pontos={pontos} formatar={(v) => taxa(v)} referencia={0} cor="var(--tinta-2)" altura={200} rotulo={rotulo} />
              <p className="nota">{t("Juro real = (1 + juro de hoje) ÷ (1 + inflação dos últimos 12 meses) − 1. É contra a inflação que já passou, não a esperada, e antes de impostos. Mês que a fonte não divulgou fica em branco.")}</p>
              <AvisoFerramenta fonte={t("Banco Central do Brasil (SGS) e FRED")} />
            </>
          );
        }}
      </Estado>
    </Painel>
  );
}

export function AbaMundo() {
  return (
    <div className="grade-paineis">
      <div className="col-6"><PainelGeopolitica /></div>
      <div className="col-6"><PainelInflacao /></div>
    </div>
  );
}
