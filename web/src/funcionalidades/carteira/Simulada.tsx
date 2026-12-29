// Carteira simulada (sessão 49): treinar compra e venda com dinheiro FICTÍCIO, ao preço de agora. Não há conta em
// corretora nem ordem de verdade. Como as posições, fica SÓ neste navegador (nada de quantidade ou valor no servidor).
// A ordem sai sempre com a data de hoje e o preço do app: não dá para "comprar" no passado sabendo o que veio depois.
import { useState, type FormEvent } from "react";
import { useCarteira } from "../../api/cliente";
import { AvisoFerramenta, Painel } from "../../componentes/base";
import { data, moedaDe, num, precoEm, rotuloTicker } from "../../util/formato";
import { chaveSimulada } from "../../util/guardado";
import { tt, useIdioma } from "../../util/idioma";
import { numero } from "./posicoes_conta";
import {
  CAPITAL_MAXIMO, CUSTO_MAXIMO, caixa, executar, moedaSimulada, resumir, validaConta, type ContaSimulada, type ErroOrdem,
} from "./simulada_conta";

const chave = chaveSimulada;
const hojeIso = () => new Date().toLocaleDateString("sv-SE");
const MENSAGEM: Record<ErroOrdem, string> = {
  quantidade: tt("Escreva uma quantidade maior que zero."),
  sem_preco: tt("O app está sem o preço deste ativo agora. Tente de novo em alguns minutos."),
  moeda: tt("A simulação aceita ativos em US$ ou em R$."),
  caixa: tt("O dinheiro fictício não dá: você tem {tem} livres, e o custo também conta."),
  posicao: tt("Você tem {tem} deste ativo na simulação."),
};

function ler(cid: string): ContaSimulada | null {
  try {
    const x: unknown = JSON.parse(localStorage.getItem(chave(cid)) ?? "null");
    return validaConta(x) ? x : null;
  } catch { return null; }
}
/** Dinheiro com centavos (o `dinheiro()` do app abrevia em "mil" e "mi", e aqui a conta precisa fechar à vista). */
const valor = (m: string, x: number | null | undefined) => (x == null || !Number.isFinite(x) ? "—" : `${x < 0 ? "−" : ""}${m} ${num(Math.abs(x), 2)}`);
const sinal = (x: number | null | undefined, f: (v: number) => string) =>
  x == null || !Number.isFinite(x) ? "—" : `${x > 0 ? "▲ +" : x < 0 ? "▼ −" : ""}${f(Math.abs(x))}`;
const cento = (v: number) => `${num(v * 100, 2)}%`;
const quantia = (x: number) => x.toLocaleString("pt-BR", { maximumFractionDigits: 8 });
/** "10.000" (milhar brasileiro) → 10000; o `numero()` das posições lê o ponto sozinho como decimal. */
const inteiroOuDecimal = (s: string) => (s.trim() ? numero(s.includes(",") ? s : s.replace(/\.(?=\d{3}(?:\D|$))/g, "")) : 0);

function Comecar({ iniciar }: { iniciar: (c: ContaSimulada) => void }) {
  const { t } = useIdioma();
  const [us, setUs] = useState("10.000");
  const [br, setBr] = useState("10.000");
  const [custo, setCusto] = useState("0,1");
  const [erro, setErro] = useState(false);
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    const c = { versao: 1 as const, inicio: hojeIso(), capital: { "US$": inteiroOuDecimal(us), "R$": inteiroOuDecimal(br) },
      custoPct: custo.trim() ? numero(custo) : 0, ops: [] };
    if (!validaConta(c)) { setErro(true); return; }
    iniciar(c);
  };
  return (
    <form className="form-posicao" onSubmit={enviar}>
      <label className="campo">{t("Dinheiro fictício em US$")}<input inputMode="decimal" value={us} onChange={(e) => setUs(e.target.value)} /></label>
      <label className="campo">{t("Dinheiro fictício em R$")}<input inputMode="decimal" value={br} onChange={(e) => setBr(e.target.value)} /></label>
      <label className="campo">{t("Custo por ordem (%)")}<input inputMode="decimal" value={custo} onChange={(e) => setCusto(e.target.value)} /></label>
      <button type="submit" className="botao primario">{t("Começar a simulação")}</button>
      {erro && <div className="erro" role="alert">{t("Ponha um valor em pelo menos uma moeda (até {max}) e um custo de 0 a {custo}%.", { max: num(CAPITAL_MAXIMO, 0), custo: CUSTO_MAXIMO })}</div>}
    </form>
  );
}

export function PainelSimulada({ cid, abrir }: { cid: string; abrir: (t: string) => void }) {
  const { t } = useIdioma();
  const q = useCarteira(cid);
  const [conta, setConta] = useState<ContaSimulada | null>(() => ler(cid));
  const [ticker, setTicker] = useState("");
  const [lado, setLado] = useState<"compra" | "venda">("compra");
  const [qtd, setQtd] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const itens = (q.data?.itens ?? []).filter((i) => moedaSimulada(i.ticker));
  const atual = itens.find((i) => i.ticker === ticker) ?? itens[0];

  const gravar = (c: ContaSimulada | null) => {
    setConta(c);
    try { if (c) localStorage.setItem(chave(cid), JSON.stringify(c)); else localStorage.removeItem(chave(cid)); }
    catch { setErro(t("O navegador não deixou gravar: a simulação some ao fechar a página.")); }
  };
  const mandar = (e: FormEvent) => {
    e.preventDefault();
    if (!conta || !atual) return;
    const r = executar(conta, { id: crypto.randomUUID(), ticker: atual.ticker, lado, data: hojeIso(), quantidade: inteiroOuDecimal(qtd), preco: atual.preco });
    if ("erro" in r) {
      setErro(t(MENSAGEM[r.erro], { tem: r.erro === "caixa" ? valor(moedaDe(atual.ticker), r.tem) : quantia(r.tem ?? 0) }));
      return;
    }
    setErro(null); setQtd(""); gravar(r.conta);
  };
  const recomecar = () => { if (window.confirm(t("Apagar esta simulação e começar outra?"))) { setErro(null); gravar(null); } };

  const { totais, posicoes } = conta ? resumir(conta, new Map((q.data?.itens ?? []).map((i) => [i.ticker, i.preco]))) : { totais: [], posicoes: [] };
  const naMao = posicoes.filter((p) => p.quantidade > 0);
  const pedida = inteiroOuDecimal(qtd);
  const previa = conta && atual?.preco != null && pedida > 0 ? pedida * atual.preco : null;
  return (
    <Painel titulo={t("Carteira simulada")} subtitulo={t("Compre e venda com dinheiro fictício, ao preço de agora. Fica só neste navegador; nenhuma ordem vai para corretora.")}
            acoes={conta && <button type="button" className="botao fantasma pequeno" onClick={recomecar}>{t("Recomeçar")}</button>}>
      {!conta ? <Comecar iniciar={gravar} /> : (
        <>
          {!q.isLoading && totais.map((x) => (
            <div key={x.moeda} className="resumo-valor" role="group" aria-label={t("Simulação em {moeda}", { moeda: x.moeda })}>
              <div><small>{t("Total em {moeda}", { moeda: x.moeda })}</small><strong className="num">{valor(x.moeda, x.patrimonio)}</strong></div>
              <div><small>{t("Resultado desde {dia}", { dia: data(conta.inicio) })}</small>
                <strong className="num">{sinal(x.resultado, (v) => valor(x.moeda, v))}</strong>
                <span className="apagado pequeno num">{sinal(x.resultado == null ? null : x.resultado / x.inicial, cento)}</span></div>
              <div><small>{t("Livre para comprar")}</small><strong className="num">{valor(x.moeda, caixa(conta)[x.moeda])}</strong></div>
              <div><small>{t("Em ativos")}</small><strong className="num">{valor(x.moeda, x.ativos)}</strong></div>
              {x.semPreco.length > 0 && <div role="status"><small>
                {t("Sem preço agora: {lista}. Se saiu da carteira, ponha de volta na vista Ativos para o total aparecer.", { lista: x.semPreco.map(rotuloTicker).join(", ") })}</small></div>}
            </div>
          ))}
          {q.isLoading ? <div className="carregando">{t("Carregando…")}</div>
            : !atual ? <p className="apagado">{t("Ponha na carteira (vista Ativos) um ativo em US$ ou em R$ para operar na simulação.")}</p> : (
              <form className="form-posicao" onSubmit={mandar}>
                <label className="campo">{t("Ativo")}
                  <select value={atual.ticker} onChange={(e) => { setTicker(e.target.value); setErro(null); }}>
                    {itens.map((i) => <option key={i.ticker} value={i.ticker}>{rotuloTicker(i.ticker)}</option>)}
                  </select>
                </label>
                <fieldset className="campo"><legend>{t("Operação")}</legend>
                  <div style={{ display: "flex", gap: 4 }}>
                    <button type="button" className="chip" aria-pressed={lado === "compra"} onClick={() => setLado("compra")}>{t("Compra")}</button>
                    <button type="button" className="chip" aria-pressed={lado === "venda"} onClick={() => setLado("venda")}>{t("Venda")}</button>
                  </div>
                </fieldset>
                <label className="campo">{t("Quantidade")}<input inputMode="decimal" value={qtd} onChange={(e) => setQtd(e.target.value)} placeholder={t("ex.: 10 ou 0,05")} /></label>
                <div className="campo"><small className="apagado">{t("Preço agora")}</small><strong className="num">{precoEm(atual.ticker, atual.preco)}</strong></div>
                <button type="submit" className="botao primario">{lado === "compra" ? t("Comprar na simulação") : t("Vender na simulação")}</button>
                {previa != null && <span className="pequeno secundario num">{t("{valor} + {custo} de custo", { valor: valor(moedaDe(atual.ticker), previa), custo: valor(moedaDe(atual.ticker), (previa * conta.custoPct) / 100) })}</span>}
              </form>
            )}
          {erro && <div className="erro" role="alert" style={{ marginTop: 8 }}>{erro}</div>}
          {naMao.length > 0 && (
            <div className="tabela-rolagem" style={{ marginTop: 12 }}>
              <table className="dados">
                <thead><tr><th scope="col">{t("Ativo")}</th><th scope="col">{t("Quantidade")}</th><th scope="col">{t("Preço médio")}</th><th scope="col">{t("Preço agora")}</th><th scope="col">{t("Valor agora")}</th><th scope="col">{t("Resultado")}</th></tr></thead>
                <tbody>{naMao.map((p) => (
                  <tr key={p.ticker}>
                    <td><button type="button" className="link-ativo" onClick={() => abrir(p.ticker)}><b>{rotuloTicker(p.ticker)}</b></button></td>
                    <td className="num">{quantia(p.quantidade)}</td>
                    <td className="num">{precoEm(p.ticker, p.precoMedio)}</td><td className="num">{precoEm(p.ticker, p.precoAgora)}</td>
                    <td className="num">{valor(moedaDe(p.ticker), p.valor)}</td>
                    <td className="num">{sinal(p.resultado, (v) => valor(moedaDe(p.ticker), v))}{p.resultadoPct != null && <><br /><span className="apagado pequeno">{sinal(p.resultadoPct, cento)}</span></>}</td>
                  </tr>))}</tbody>
              </table>
            </div>
          )}
          {conta.ops.length > 0 && (
            <details style={{ marginTop: 10 }}>
              <summary className="pequeno">{t("Ordens da simulação ({n})", { n: conta.ops.length })}</summary>
              <div className="tabela-rolagem" style={{ maxHeight: 300 }}>
                <table className="dados compacta">
                  <thead><tr><th scope="col">{t("Data")}</th><th scope="col">{t("Ativo")}</th><th scope="col">{t("Operação")}</th><th scope="col">{t("Quantidade")}</th><th scope="col">{t("Preço")}</th><th scope="col">{t("Custo")}</th></tr></thead>
                  <tbody>{[...conta.ops].reverse().map((o) => (
                    <tr key={o.id}><td className="num">{data(o.data)}</td><td>{rotuloTicker(o.ticker)}</td><td>{o.lado === "compra" ? t("Compra") : t("Venda")}</td>
                      <td className="num">{quantia(o.quantidade)}</td><td className="num">{precoEm(o.ticker, o.preco)}</td>
                      <td className="num">{valor(moedaDe(o.ticker), o.custos)}</td></tr>))}</tbody>
                </table>
              </div>
            </details>
          )}
        </>
      )}
      <p className="nota">{t("A ordem usa o último preço que o app tem, mesmo com a bolsa fechada. Numa ordem de verdade o preço pode ser pior, e há impostos. Ganhar na simulação não diz que ganharia com dinheiro real. Limpar os dados do navegador apaga a simulação.")}</p>
      <AvisoFerramenta fonte="Yahoo Finance">{t("Treino com dinheiro fictício — não é indicação de investimento real.")}</AvisoFerramenta>
    </Painel>
  );
}
