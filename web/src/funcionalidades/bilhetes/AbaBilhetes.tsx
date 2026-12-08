import DOMPurify from "dompurify";
import { marked } from "marked";
import { useMemo, useState } from "react";
import { useBilhete, useBilhetes } from "../../api/cliente";
import type { TipoBilhete } from "../../api/tipos";
import { Estado, Painel, teclasDeGrupo } from "../../componentes/base";
import { data } from "../../util/formato";
import { tt, useIdioma } from "../../util/idioma";

type Tipo = TipoBilhete;
const ROTULO_TIPO: Record<Tipo, string> = { sessoes: tt("Sessões"), pregao: tt("Pregões"), analise: tt("Análises agendadas"), carteiras: tt("Carteiras") };
const ROTULO_UM: Record<Tipo, string> = { sessoes: tt("Sessão"), pregao: tt("Pregão"), analise: tt("Análise agendada"), carteiras: tt("Carteira") };

/** Bilhetes: cada sessão de trabalho deixa Situação / Decisões / Próximos passos. */
export function AbaBilhetes({ tipoInicial = "sessoes" }: { tipoInicial?: Tipo }) {
  const { t } = useIdioma();
  const lista = useBilhetes();
  const [tipo, setTipo] = useState<Tipo>(tipoInicial);
  const [nome, setNome] = useState<string | null>(null);
  const itens = lista.data?.[tipo] ?? [];
  const atual = nome ?? itens[0]?.nome ?? null;
  const item = itens.find((i) => i.nome === atual);
  const b = useBilhete(tipo, atual);
  const html = useMemo(() => (b.data ? DOMPurify.sanitize(marked.parse(b.data.markdown, { async: false }) as string) : ""), [b.data]);
  return (
    <div className="bilhetes">
      <Painel titulo={t("Bilhetes")} subtitulo={t("O que foi feito, decidido e o que vem depois")}>
        <div role="group" aria-label={t("Tipo de bilhete")} className="grupo-ferr" style={{ marginBottom: 8 }}
             onKeyDown={teclasDeGrupo("button")}>
          {(Object.keys(ROTULO_TIPO) as Tipo[]).map((x) => (
            <button key={x} type="button" className="chip" aria-pressed={x === tipo} onClick={() => { setTipo(x); setNome(null); }}>
              {t(ROTULO_TIPO[x])}
            </button>
          ))}
        </div>
        <Estado q={lista}>
          {() => (
            <nav className="lista-bilhetes" aria-label={t("Lista de bilhetes")}>
              {itens.map((i) => (
                <button key={i.nome} aria-current={i.nome === atual} onClick={() => setNome(i.nome)}>
                  <div className="num">{data(i.data)}</div>
                  <div className="pequeno secundario">{i.titulo}</div>
                </button>
              ))}
              {!itens.length && <p className="apagado">{t("Nenhum bilhete ainda.")}</p>}
            </nav>
          )}
        </Estado>
      </Painel>
      {/* sessão 37: título legível (tipo + data); o nome do arquivo fica em letra menor */}
      <Painel titulo={item ? t("{tipo} de {data}", { tipo: t(ROTULO_UM[tipo]), data: data(item.data) }) : "—"} subtitulo={atual ?? undefined}>
        <Estado q={b} carregando={t("Abrindo bilhete…")}>
          {() => <article className="markdown" dangerouslySetInnerHTML={{ __html: html }} />}
        </Estado>
      </Painel>
    </div>
  );
}
