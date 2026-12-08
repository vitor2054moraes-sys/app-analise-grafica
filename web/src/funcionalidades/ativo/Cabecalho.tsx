import { useResumo } from "../../api/cliente";
import { data, ehB3, pp, sinalClasse, precoEm } from "../../util/formato";
import { BotaoCarteira } from "../carteira/AbaCarteira";
import { tt, useIdioma } from "../../util/idioma";

const CLASSE = { acao: tt("Ação EUA"), etf: tt("ETF"), cripto: tt("Cripto"), indice: tt("Índice"), cambio: tt("Câmbio") } as const;

export function Cabecalho({ ticker }: { ticker: string }) {
  const { t } = useIdioma();
  const q = useResumo(ticker);
  if (q.isLoading) return <div className="cabecalho"><h1>{ticker}</h1><span className="carregando">{t("carregando…")}</span></div>;
  if (q.error || !q.data) {
    return (
      <div className="cabecalho">
        <h1>{ticker}</h1>
        <div className="erro" role="alert">{t("Ativo não encontrado ou sem dados: {msg}", { msg: (q.error as Error)?.message })}</div>
      </div>
    );
  }
  const r = q.data;
  return (
    <div className="cabecalho">
      <h1>{r.ticker}</h1>
      <span className="secundario">{r.nome}</span>
      <span className="selo">{ehB3(r.ticker) ? "B3 · R$" : t(CLASSE[r.classe])}</span>
      {r.setor && <span className="selo">{r.setor}</span>}
      <span className="preco num">{precoEm(r.ticker, r.preco)}</span>
      <span className={`num ${sinalClasse(r.variacao_pct)}`} style={{ fontWeight: 600 }}>{pp(r.variacao_pct)}</span>
      <span className="apagado pequeno">{t("último fechamento {fim} · histórico desde {inicio}", { fim: data(r.ultimo_fechamento), inicio: data(r.historico_desde) })}</span>
      <span style={{ marginLeft: "auto" }}><BotaoCarteira ticker={r.ticker} /></span>
    </div>
  );
}
