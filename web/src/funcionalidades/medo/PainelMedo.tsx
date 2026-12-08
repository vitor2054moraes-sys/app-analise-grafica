import { useMedo } from "../../api/cliente";
import type { LeituraMedo, Medo } from "../../api/tipos";
import { Estado, Painel } from "../../componentes/base";
import { GraficoLinha } from "../../componentes/graficos";
import { num } from "../../util/formato";
import { tt, useIdioma } from "../../util/idioma";

// escala DIVERGENTE: vermelho (medo) ↔ cinza (neutro) ↔ azul (ganância)
export const FAIXAS = [
  { de: 0, ate: 25, nome: tt("Medo extremo"), cor: "var(--venda)" },
  { de: 25, ate: 45, nome: tt("Medo"), cor: "color-mix(in oklab, var(--venda) 50%, var(--eixo))" },
  { de: 45, ate: 56, nome: tt("Neutro"), cor: "var(--eixo)" },
  { de: 56, ate: 76, nome: tt("Ganância"), cor: "color-mix(in oklab, var(--compra) 50%, var(--eixo))" },
  { de: 76, ate: 100, nome: tt("Ganância extrema"), cor: "var(--compra)" },
];

function Escala({ valor }: { valor: number }) {
  const { t } = useIdioma();
  return (
    <div>
      <div className="escala-medo" role="img" aria-label={t("Índice {v} de 100", { v: valor.toFixed(0) })}>
        {FAIXAS.map((f) => <div key={f.nome} title={t(f.nome)} style={{ width: `${f.ate - f.de}%`, background: f.cor }} />)}
      </div>
      <div className="marcador-medo"><i style={{ left: `${valor}%` }} /></div>
      <div style={{ display: "flex", justifyContent: "space-between" }} className="apagado pequeno">
        <span>{t("0 · medo extremo")}</span><span>50</span><span>{t("ganância extrema · 100")}</span>
      </div>
    </div>
  );
}

/** O número do medo × ganância TRUNCADO: 24,6 é medo extremo (< 25) e aparece 24, nunca "25" (que seria a faixa ao lado). */
export const valorMedo = (v: number) => String(Math.floor(v));

/** Sessão 36: a escala compacta da carteira — o número, a faixa (texto, nunca só a cor), a variação de 5 pregões e
 *  uma barra fina com o marcador; o extremo leva ◆ no rótulo. */
export function MiniMedo({ l }: { l: LeituraMedo | undefined }) {
  const { t } = useIdioma();
  if (!l) return <span className="apagado pequeno">…</span>;
  if (l.valor == null) return <span className="apagado pequeno" title={l.motivo}>—</span>;
  const v5 = l.variacao_5;
  return (
    <div className="mini-medo" title={t("{faixa}: {v} de 100 no fechamento de {data}", { faixa: t(l.faixa), v: valorMedo(l.valor), data: (l.data ?? "").split("-").reverse().join("/") })
      + (l.pregoes_na_faixa ? " · " + t("há {n} pregão(ões) nesta faixa", { n: l.pregoes_na_faixa }) : "")}>
      <span className="num"><b>{valorMedo(l.valor)}</b> {l.extremo ? <b>◆ {t(l.faixa)}</b> : t(l.faixa)}
        {v5 != null && <span className="apagado"> {v5 > 0 ? "▲" : v5 < 0 ? "▼" : "="}{Math.abs(v5).toFixed(0)}</span>}</span>
      <div className="mini-escala" aria-hidden>
        {FAIXAS.map((f) => <i key={f.nome} style={{ width: `${f.ate - f.de}%`, background: f.cor }} />)}
        <b style={{ left: `${l.valor}%` }} />
      </div>
    </div>
  );
}

function Conteudo({ m }: { m: Medo }) {
  const { t } = useIdioma();
  const v = m.indice.valor;
  if (v === null) return <p className="apagado">{t("Sem componentes disponíveis.")}</p>;
  const grupos = m.indice.por_grupo;
  return (
    <>
      <div className="hero-medo">
        <strong className="num">{v.toFixed(0)}</strong>
        <span>{t(m.indice.faixa)}</span>
        <span className="apagado pequeno" style={{ fontWeight: 400 }}>
          {t("{n} componentes", { n: m.indice.n_componentes })}
          {grupos?.ativo != null && " · " + t("do ativo {v}", { v: num(grupos.ativo, 0) })}
          {grupos?.mercado != null && " · " + t("do mercado {v}", { v: num(grupos.mercado, 0) })}
        </span>
      </div>
      <Escala valor={v} />
      {m.diario?.valor != null && (
        <p className="pequeno secundario" style={{ marginTop: 6 }}>
          {t("No fechamento de {data}:", { data: (m.diario.data ?? "").split("-").reverse().join("/") })} <b className="num">{valorMedo(m.diario.valor)}</b> ({t(m.diario.faixa)})
          {" "}{t("— só com os componentes que têm série; é o valor da carteira e do alerta de medo × ganância.")}
        </p>
      )}

      <h3>{t("Componentes (0 = medo, 100 = ganância)")}</h3>
      <div>
        {m.componentes.map((c) => (
          <div key={c.chave} className="componente" title={`${c.leitura} · escala: ${c.escala}`}>
            <div>
              <div style={{ fontSize: 13 }}>{c.nome} {c.grupo === "mercado" && <span className="selo">{t("mercado")}</span>}</div>
              <div className="apagado pequeno num">{c.valor} · {c.leitura}</div>
            </div>
            <div className="barra-fundo" aria-hidden><i style={{ left: `${c.pontuacao}%` }} /></div>
            <div className="num" style={{ textAlign: "right", fontWeight: 600 }}>{c.pontuacao.toFixed(0)}</div>
          </div>
        ))}
      </div>

      <h3>{t("Último ano")}</h3>
      <GraficoLinha pontos={m.historico} dominio={[0, 100]} referencia={50} cor="var(--tinta-2)" faixas={FAIXAS}
                    formatar={(x) => x.toFixed(0)} rotulo={t("Histórico do índice de medo")} />
      <p className="nota">{m.nota}</p>
      {m.avisos.length > 0 && <div className="aviso-linha">{t("Fontes fora agora: {lista}", { lista: m.avisos.join(", ") })}</div>}
    </>
  );
}

export function PainelMedo({ ticker }: { ticker: string }) {
  const { t } = useIdioma();
  const q = useMedo(ticker);
  return (
    <Painel titulo={t("Medo do mercado sobre o ativo")} subtitulo={t("Medo × ganância de 0 a 100, com cada componente à mostra")}>
      <Estado q={q} carregando={t("Lendo opções, volatilidade e VIX…")}>{(m) => <Conteudo m={m} />}</Estado>
    </Painel>
  );
}
