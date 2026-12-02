import DOMPurify from "dompurify";
import { marked } from "marked";
import { useMemo, useState } from "react";
import { useBilhete, useBilhetes } from "../../api/cliente";
import type { TipoBilhete } from "../../api/tipos";
import { Estado, Painel } from "../../componentes/base";
import { data } from "../../util/formato";

type Tipo = TipoBilhete;
const ROTULO_TIPO: Record<Tipo, string> = { sessoes: "Sessões", pregao: "Pregões", analise: "Análises agendadas", carteiras: "Carteiras" };

/** Bilhetes: cada sessão de trabalho deixa Situação / Decisões / Próximos passos. */
export function AbaBilhetes({ tipoInicial = "sessoes" }: { tipoInicial?: Tipo }) {
  const lista = useBilhetes();
  const [tipo, setTipo] = useState<Tipo>(tipoInicial);
  const [nome, setNome] = useState<string | null>(null);
  const itens = lista.data?.[tipo] ?? [];
  const atual = nome ?? itens[0]?.nome ?? null;
  const b = useBilhete(tipo, atual);
  const html = useMemo(() => (b.data ? DOMPurify.sanitize(marked.parse(b.data.markdown, { async: false }) as string) : ""), [b.data]);
  return (
    <div className="bilhetes">
      <Painel titulo="Bilhetes" subtitulo="O que foi feito, decidido e o que vem depois">
        <div role="group" aria-label="Tipo de bilhete" style={{ display: "flex", gap: 4, marginBottom: 8 }}>
          {(Object.keys(ROTULO_TIPO) as Tipo[]).map((t) => (
            <button key={t} className="chip" aria-pressed={t === tipo} onClick={() => { setTipo(t); setNome(null); }}>
              {ROTULO_TIPO[t]}
            </button>
          ))}
        </div>
        <Estado q={lista}>
          {() => (
            <nav className="lista-bilhetes" aria-label="Lista de bilhetes">
              {itens.map((i) => (
                <button key={i.nome} aria-current={i.nome === atual} onClick={() => setNome(i.nome)}>
                  <div className="num">{data(i.data)}</div>
                  <div className="pequeno secundario">{i.titulo}</div>
                </button>
              ))}
              {!itens.length && <p className="apagado">Nenhum bilhete ainda.</p>}
            </nav>
          )}
        </Estado>
      </Painel>
      <Painel titulo={atual ?? "—"}>
        <Estado q={b} carregando="Abrindo bilhete…">
          {() => <article className="markdown" dangerouslySetInnerHTML={{ __html: html }} />}
        </Estado>
      </Painel>
    </div>
  );
}
