// Campo de busca com sugestões. Com um tipo marcado (Ações, Criptos, REITs, ETFs, Renda fixa),
// só aparecem ativos daquele tipo — pedido do usuário.
import { useEffect, useId, useState, type FormEvent, type KeyboardEvent } from "react";
import { useBusca } from "../../api/cliente";
import { TIPOS_ATIVO, type TipoAtivo } from "../../api/tipos";
import { tt, useIdioma } from "../../util/idioma";

const TICKER = /^[A-Z0-9^][A-Z0-9.\-=^]{0,14}$/;
export const NOME_TIPO = Object.fromEntries(TIPOS_ATIVO.map((t) => [t.id, t.nome])) as Record<TipoAtivo, string>;

function useAtrasado(valor: string, ms: number): string {
  const [v, setV] = useState(valor);
  useEffect(() => {
    const id = window.setTimeout(() => setV(valor), ms);
    return () => window.clearTimeout(id);
  }, [valor, ms]);
  return v;
}

export function CampoBusca({ tipo, limparTipo, escolher, rotuloBotao = tt("Abrir"), placeholder }: {
  tipo: TipoAtivo | null; limparTipo?: () => void; escolher: (ticker: string) => void; rotuloBotao?: string; placeholder?: string;
}) {
  const { t } = useIdioma();
  const nomeTipo = tipo ? t(NOME_TIPO[tipo]) : "";
  const [texto, setTexto] = useState("");
  const [aberta, setAberta] = useState(false);
  const [foco, setFoco] = useState(-1);
  const id = useId();
  const atrasado = useAtrasado(texto, 280);
  const b = useBusca(atrasado, tipo);
  const itens = texto.trim() ? (b.data?.itens ?? []) : [];

  const ir = (t: string) => { escolher(t); setTexto(""); setAberta(false); setFoco(-1); };
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (foco >= 0 && itens[foco]) return ir(itens[foco].ticker);
    const t = texto.trim().toUpperCase();
    if (tipo && itens.length) return ir(itens[0].ticker);  // com tipo marcado, vale a 1ª sugestão daquele tipo
    if (TICKER.test(t)) ir(t);
  };
  const teclas = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setAberta(true); setFoco((f) => Math.min(itens.length - 1, f + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setFoco((f) => Math.max(-1, f - 1)); }
    else if (e.key === "Escape") { setAberta(false); setFoco(-1); }
  };
  const mostrar = aberta && texto.trim().length > 0;
  return (
    <form className="busca" data-guia="busca" onSubmit={enviar} role="search">
      {tipo && (
        <span className="filtro-tipo" title={t("A busca mostra só ativos deste tipo")}>
          {nomeTipo}
          {limparTipo && <button type="button" aria-label={t("Tirar o filtro {tipo}", { tipo: nomeTipo })} onClick={limparTipo}>×</button>}
        </span>
      )}
      <input value={texto} onChange={(e) => { setTexto(e.target.value); setAberta(true); setFoco(-1); }} onKeyDown={teclas}
             onFocus={() => setAberta(true)} onBlur={() => window.setTimeout(() => setAberta(false), 150)}
             placeholder={placeholder ? t(placeholder) : (tipo ? t("Buscar em {tipo}…", { tipo: nomeTipo }) : t("Ticker ou nome: NVDA, Bitcoin…"))}
             aria-label={tipo ? t("Buscar ativo em {tipo}", { tipo: nomeTipo }) : t("Buscar ativo")} role="combobox" aria-expanded={mostrar}
             aria-controls={id} aria-autocomplete="list" aria-activedescendant={foco >= 0 ? `${id}-${foco}` : undefined} maxLength={40} />
      <button className="botao" type="submit">{t(rotuloBotao)}</button>
      {mostrar && (
        <ul className="sugestoes" id={id} role="listbox" aria-label={t("Sugestões")}>
          {b.isFetching && itens.length === 0 && <li className="apagado">{t("Buscando…")}</li>}
          {!b.isFetching && itens.length === 0 && <li className="apagado">{tipo ? t("Nada em {tipo} com \"{texto}\"", { tipo: nomeTipo, texto: texto.trim() }) : t("Nada encontrado")}</li>}
          {itens.map((x, i) => (
            <li key={x.ticker} id={`${id}-${i}`} role="option" aria-selected={i === foco} className={i === foco ? "ativa" : undefined}
                onMouseDown={(e) => { e.preventDefault(); ir(x.ticker); }}>
              <b>{x.ticker}</b> <span className="apagado">{x.nome}</span>
              <span className="selo">{t(NOME_TIPO[x.tipo])}{x.subtipo ? ` · ${x.subtipo}` : ""}</span>
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}
