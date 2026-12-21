import { createContext, useCallback, useContext, useState, type KeyboardEvent as TeclaReact, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useIdioma } from "../util/idioma";

export function Painel(props: {
  titulo: string; subtitulo?: ReactNode; acoes?: ReactNode; children: ReactNode; className?: string; id?: string;
}) {
  return (
    <section className={`painel ${props.className ?? ""}`} id={props.id} aria-label={props.titulo}>
      <header>
        <div>
          <h2>{props.titulo}</h2>
          {props.subtitulo && <p>{props.subtitulo}</p>}
        </div>
        {props.acoes && <div className="acoes">{props.acoes}</div>}
      </header>
      {props.children}
    </section>
  );
}

/** Estado de uma consulta: carregando / erro / conteúdo. Isola falhas por painel. */
export function Estado<T>(props: {
  q: { isLoading: boolean; error: unknown; data: T | undefined };
  carregando?: string;
  children: (d: T) => ReactNode;
}) {
  const { t } = useIdioma();
  if (props.q.isLoading) return <div className="carregando">{props.carregando ?? t("Carregando…")}</div>;
  if (props.q.error) {
    const msg = props.q.error instanceof Error ? props.q.error.message : String(props.q.error);
    return <div className="erro" role="alert">{t("Não foi possível carregar: {msg}", { msg })}</div>;
  }
  if (props.q.data === undefined) return null;
  return <>{props.children(props.q.data)}</>;
}

export function Chips<T extends string>(props: {
  opcoes: readonly T[]; valor: T; onChange: (v: T) => void; rotulo?: (v: T) => string; nome: string;
}) {
  return (
    <div role="group" aria-label={props.nome} style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
      {props.opcoes.map((o) => (
        <button key={o} type="button" className="chip" aria-pressed={o === props.valor} onClick={() => props.onChange(o)}>
          {props.rotulo ? props.rotulo(o) : o}
        </button>
      ))}
    </div>
  );
}

/** Número de destaque (cartão): rótulo, valor e uma referência para comparar. */
export function Numero({ rotulo, valor, ref_, dica }: { rotulo: string; valor: ReactNode; ref_?: ReactNode; dica?: string }) {
  return (
    <div className="numero" title={dica}>
      <small>{rotulo}</small>
      <strong className="num">{valor}</strong>
      {ref_ && <span className="apagado pequeno num">{ref_}</span>}
    </div>
  );
}

/** Aviso padrão de uma função trazida de ferramentas externas (sessão 43): "Fonte: ferramenta" + é
 *  estimativa estatística, NÃO indicação de investimento real (princípio 5). `ferramenta` cita a inspiração
 *  — o recurso é reescrito do zero, nenhum código copiado (a licença AGPL da origem não permite copiar para a
 *  nossa MIT); `fonte` cita os dados; `children` troca a frase final quando o painel precisa de algo mais específico. */
export function AvisoFerramenta({ ferramenta, fonte, children }: { ferramenta?: string; fonte?: string; children?: ReactNode }) {
  const { t } = useIdioma();
  return (
    <p className="nota aviso-fonte" role="note">
      <span className="selo">{t("Ferramenta")}</span>
      <span>
        {ferramenta ? t("Recurso inspirado em {ferramenta} e reescrito aqui (nenhum código copiado).", { ferramenta }) + " " : ""}
        {fonte ? t("Dados: {fonte}. ", { fonte }) : ""}
        {children ?? t("Estimativa estatística sobre dados públicos — não é indicação de investimento real.")}
      </span>
    </p>
  );
}

/** Alterna gráfico ⇄ tabela (regra dataviz: todo gráfico tem tabela). */
export function useAlternarTabela(): [boolean, ReactNode] {
  const { t } = useIdioma();
  const [tabela, set] = useState(false);
  return [
    tabela,
    <button key="t" type="button" className="botao fantasma pequeno" aria-pressed={tabela} onClick={() => set((x) => !x)}>
      {tabela ? t("Ver gráfico") : t("Ver tabela")}
    </button>,
  ];
}

// ------------------------------------------------------------------ dica flutuante (tooltip)
type DicaEstado = { x: number; y: number; conteudo: ReactNode } | null;
const DicaCtx = createContext<{ mostrar: (e: { clientX: number; clientY: number }, c: ReactNode) => void; esconder: () => void }>({
  mostrar: () => {}, esconder: () => {},
});

export function ProvedorDica({ children }: { children: ReactNode }) {
  const [d, set] = useState<DicaEstado>(null);
  const mostrar = useCallback((e: { clientX: number; clientY: number }, conteudo: ReactNode) => {
    const x = Math.min(e.clientX + 14, window.innerWidth - 310);
    set({ x, y: e.clientY + 14, conteudo });
  }, []);
  const esconder = useCallback(() => set(null), []);
  return (
    <DicaCtx.Provider value={{ mostrar, esconder }}>
      {children}
      {d && createPortal(<div className="dica" style={{ left: d.x, top: d.y }} role="tooltip">{d.conteudo}</div>, document.body)}
    </DicaCtx.Provider>
  );
}
export const useDica = () => useContext(DicaCtx);

// ------------------------------------------------------------------ teclado em grupos (sessão 24, revisão ECC 3.7)
/** Padrão WAI-ARIA para abas e barras de ferramentas: ← → Home End movem o foco entre os itens do grupo; nas abas
 *  (`ativar`) o item focado também é escolhido. Use no `onKeyDown` do contêiner (tablist/toolbar). */
export function teclasDeGrupo(seletor: string, ativar = false) {
  return (e: TeclaReact<HTMLElement>) => {
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key)) return;
    const itens = Array.from(e.currentTarget.querySelectorAll<HTMLElement>(seletor))
      .filter((x) => !(x as HTMLButtonElement).disabled && x.offsetParent !== null);
    const i = itens.indexOf(document.activeElement as HTMLElement);
    if (i < 0 || !itens.length) return;
    const n = itens.length;
    const j = e.key === "Home" ? 0 : e.key === "End" ? n - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + n) % n;
    e.preventDefault();
    itens[j].focus();
    if (ativar) itens[j].click();
  };
}
