// Posições da carteira (sessão 23): a "gestão de carteira" do Cripto Control (registrar compras e vendas e ver o valor
// das posições), na nossa versão — e com a regra de privacidade do projeto: quantidade, preço pago e valor NUNCA vão
// para o servidor (o banco guarda só os códigos dos ativos). Ficam neste navegador (localStorage), como o capital da
// Gestão de risco; um arquivo exportado serve de cópia de segurança e para levar a outro navegador.
// Método do preço médio (o de costume no Brasil): a venda não muda o preço médio; o resultado realizado é
// (preço da venda − preço médio) × quantidade − custos.
import { useMemo, useState } from "react";
import { useCarteira } from "../../api/cliente";
import type { ItemCarteira } from "../../api/tipos";
import { Painel } from "../../componentes/base";
import { data, dinheiro, moedaDe, precoEm, type Moeda } from "../../util/formato";
import { chavePosicoes } from "../../util/guardado";
import { lerXlsx, operacoesDaB3, type Importacao } from "./importar_b3";
import { calcular, numero, porMes, porMoeda, valida, type Operacao } from "./posicoes_conta";

const chave = chavePosicoes;
const hojeIso = () => new Date().toLocaleDateString("sv-SE");   // AAAA-MM-DD no fuso de quem usa (não em UTC)

function ler(cid: string): Operacao[] {
  try {
    const x: unknown = JSON.parse(localStorage.getItem(chave(cid)) ?? "[]");
    return Array.isArray(x) ? x.filter(valida) : [];
  } catch { return []; }
}

const sinal = (x: number | undefined, f: (v: number) => string) =>
  x == null || !Number.isFinite(x) ? "—" : `${x > 0 ? "▲ +" : x < 0 ? "▼ −" : ""}${f(Math.abs(x))}`;
const em = (m: Moeda) => (v: number) => dinheiro(v, false, m).replace(/^−/, "");   // sessão 29: R$ na B3, US$ no resto
const pct = (v: number) => `${(v * 100).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`;

export function PainelPosicoes({ cid, abrir }: { cid: string; abrir: (t: string) => void }) {
  const q = useCarteira(cid);
  const [ops, setOps] = useState<Operacao[]>(() => ler(cid));
  const itens = q.data?.itens ?? [];
  const [ticker, setTicker] = useState("");
  const [lado, setLado] = useState<"compra" | "venda">("compra");
  const [dia, setDia] = useState(hojeIso());
  const [qtd, setQtd] = useState("");
  const [px, setPx] = useState("");
  const [custos, setCustos] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [verOps, setVerOps] = useState(false);
  const [verMeses, setVerMeses] = useState(false);
  const [daB3, setDaB3] = useState<(Importacao & { fora: string[] }) | null>(null);
  const atual = ticker || itens[0]?.ticker || "";

  const gravar = (novas: Operacao[]) => {
    setOps(novas);
    try { localStorage.setItem(chave(cid), JSON.stringify(novas)); } catch { setErro("o navegador não deixou gravar (armazenamento cheio ou bloqueado)"); }
  };
  const registrar = () => {
    const o: Operacao = { id: crypto.randomUUID(), ticker: atual, lado, data: dia, quantidade: numero(qtd), preco: numero(px), custos: custos.trim() ? numero(custos) : 0 };
    if (!valida(o)) { setErro("confira: ativo, data, quantidade e preço maiores que zero (custos podem ficar em branco)"); return; }
    if (o.data > hojeIso()) { setErro("a data não pode ser no futuro"); return; }
    const pos = calcular(ops).get(o.ticker);
    if (o.lado === "venda" && o.quantidade > (pos?.quantidade ?? 0) + 1e-12) { setErro(`você tem ${pos?.quantidade ?? 0} de ${o.ticker} — não dá para vender ${o.quantidade}`); return; }
    setErro(null);
    gravar([...ops, o]);
    setQtd(""); setCustos("");
  };

  const posicoes = useMemo(() => {
    const cot = new Map<string, ItemCarteira>(itens.map((i) => [i.ticker, i]));
    const lista = [...calcular(ops).values()].map((p) => {
      const c = cot.get(p.ticker);
      if (c?.preco == null || !p.quantidade) return p;
      const valor = p.quantidade * c.preco;
      const resultado = valor - p.investido;
      const hoje = c.dia != null ? valor - valor / (1 + c.dia) : undefined;
      return { ...p, precoAgora: c.preco, valor, resultado, resultadoPct: p.investido > 0 ? resultado / p.investido : undefined, hoje };
    });
    const { peso } = porMoeda(lista);   // peso dentro da mesma moeda
    return lista.map((p) => ({ ...p, peso: peso.get(p.ticker) }))
      .sort((a, b) => moedaDe(b.ticker).localeCompare(moedaDe(a.ticker)) || (b.valor ?? 0) - (a.valor ?? 0));
  }, [ops, itens]);
  const { totais } = porMoeda(posicoes);   // sessão 29: real e dólar não se somam sem câmbio — um resumo por moeda
  const moAtual = moedaDe(atual);

  const exportar = () => {
    const blob = new Blob([JSON.stringify({ formato: "analisegrafica-posicoes", versao: 1, carteira: q.data?.nome ?? "", operacoes: ops }, null, 1)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `posicoes-${(q.data?.nome ?? "carteira").replace(/[^\w-]+/g, "_")}-${hojeIso()}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const importar = (arq: File | undefined) => {
    if (!arq) return;
    if (arq.size > 2_000_000) { setErro("arquivo grande demais"); return; }
    arq.text().then((t) => {
      const x = JSON.parse(t) as { formato?: string; operacoes?: unknown[] };
      const lidas = Array.isArray(x?.operacoes) ? x.operacoes.filter(valida) : [];
      if (x?.formato !== "analisegrafica-posicoes" || !lidas.length) throw new Error("formato");
      if (!window.confirm(`Trocar as ${ops.length} operações desta carteira pelas ${lidas.length} do arquivo?`)) return;
      setErro(null);
      gravar(lidas);
    }).catch(() => setErro("não é um arquivo de posições do Análise Gráfica (ou está corrompido)"));
  };

  // sessão 51: o arquivo da B3 é lido aqui mesmo, no navegador. Nada dele vai para o servidor
  const importarDaB3 = async (arq: File | undefined) => {
    if (!arq) return;
    setErro(null); setDaB3(null);
    try {
      const r = operacoesDaB3(await lerXlsx(new Uint8Array(await arq.arrayBuffer())), ops);
      if (r.novas.length) gravar([...ops, ...r.novas]);
      const naCarteira = new Set(itens.map((i) => i.ticker));
      setDaB3({ ...r, fora: [...new Set(r.novas.map((o) => o.ticker))].filter((x) => !naCarteira.has(x)).sort() });
    } catch (e) { setErro(`arquivo da B3: ${e instanceof Error ? e.message : "não consegui ler"}`); }
  };
  const meses = useMemo(() => porMes(ops), [ops]);
  const nomeDoMes = (m: string) => new Date(`${m}-15T12:00:00`).toLocaleDateString("pt-BR", { month: "long", year: "numeric" });

  return (
    <Painel titulo="Posições" subtitulo="Compras e vendas, preço médio e resultado. Ficam SÓ neste navegador — quantidade, preço pago e valor não vão para o servidor.">
      {!itens.length ? <p className="apagado">Ponha ativos na carteira (vista “Ativos”) para registrar operações deles.</p> : (
        <form className="form-posicao" onSubmit={(e) => { e.preventDefault(); registrar(); }}>
          <label className="campo">Ativo
            <select value={atual} onChange={(e) => { setTicker(e.target.value); setPx(""); }}>
              {itens.map((i) => <option key={i.ticker} value={i.ticker}>{i.ticker}</option>)}
            </select>
          </label>
          <fieldset className="campo"><legend>Operação</legend>
            <div style={{ display: "flex", gap: 4 }}>
              {(["compra", "venda"] as const).map((l) => <button key={l} type="button" className="chip" aria-pressed={lado === l} onClick={() => setLado(l)}>{l === "compra" ? "Compra" : "Venda"}</button>)}
            </div>
          </fieldset>
          <label className="campo">Data<input type="date" value={dia} max={hojeIso()} onChange={(e) => setDia(e.target.value)} /></label>
          <label className="campo">Quantidade<input inputMode="decimal" value={qtd} onChange={(e) => setQtd(e.target.value)} placeholder="ex.: 10 ou 0,05" /></label>
          <label className="campo">Preço ({moAtual})
            <span style={{ display: "flex", gap: 4 }}>
              <input inputMode="decimal" value={px} onChange={(e) => setPx(e.target.value)} placeholder="por unidade" />
              {itens.find((i) => i.ticker === atual)?.preco != null && (
                <button type="button" className="botao fantasma pequeno" title="Usar o preço de agora"
                        onClick={() => setPx(String(itens.find((i) => i.ticker === atual)!.preco))}>agora</button>
              )}
            </span>
          </label>
          <label className="campo">Custos ({moAtual})<input inputMode="decimal" value={custos} onChange={(e) => setCustos(e.target.value)} placeholder="corretagem, taxas" /></label>
          <button type="submit" className="botao primario">Registrar</button>
        </form>
      )}
      {erro && <div className="erro" role="alert" style={{ marginTop: 8 }}>{erro}</div>}

      {posicoes.length > 0 && (
        <>
          {totais.map((tot) => (
            <div key={tot.moeda} className="resumo-valor" style={{ marginTop: 14 }}
                 aria-label={totais.length > 1 ? `Totais em ${tot.moeda}` : undefined}>
              {totais.length > 1 && <div><small>Moeda</small><strong>{tot.moeda}</strong></div>}
              <div><small>Valor agora</small><strong className="num">{dinheiro(tot.valor, false, tot.moeda)}</strong></div>
              <div><small>Investido (no que está na mão)</small><strong className="num">{dinheiro(tot.investido, false, tot.moeda)}</strong></div>
              <div><small>Resultado não realizado</small><strong className="num">{sinal(tot.resultado, em(tot.moeda))}</strong>
                {tot.investido > 0 && <span className="apagado pequeno num">{sinal(tot.resultado / tot.investido, pct)}</span>}</div>
              <div><small>Realizado (vendas)</small><strong className="num">{sinal(tot.realizado, em(tot.moeda))}</strong></div>
              <div><small>Hoje</small><strong className="num">{sinal(tot.hoje, em(tot.moeda))}</strong></div>
            </div>
          ))}
          {totais.length > 1 && <p className="nota">Totais separados por moeda (R$, US$ e, no câmbio, a moeda de cotação
            do par): moedas diferentes não se somam sem converter. O peso de cada ativo é a parte dele no valor da mesma moeda.</p>}
          <div className="tabela-rolagem">
            <table className="dados">
              <thead><tr><th>Ativo</th><th>Quantidade</th><th>Preço médio</th><th>Investido</th><th>Preço agora</th><th>Valor agora</th>
                <th>Resultado</th><th>Realizado</th><th title="Parte do valor da carteira (na mesma moeda)">Peso</th></tr></thead>
              <tbody>
                {posicoes.map((p) => (
                  <tr key={p.ticker}>
                    <td><button type="button" className="link-ativo" onClick={() => abrir(p.ticker)}><b>{p.ticker}</b></button>
                      {p.vendeuDemais && <span className="pequeno" title="Há venda maior do que a posição na data: confira as operações"> ⚠ confira</span>}</td>
                    <td className="num">{p.quantidade ? p.quantidade.toLocaleString("pt-BR", { maximumFractionDigits: 8 }) : "zerada"}</td>
                    <td className="num">{p.quantidade ? precoEm(p.ticker, p.precoMedio) : "—"}</td>
                    <td className="num">{p.quantidade ? dinheiro(p.investido, false, moedaDe(p.ticker)) : "—"}</td>
                    <td className="num">{p.precoAgora != null ? precoEm(p.ticker, p.precoAgora) : "—"}</td>
                    <td className="num">{p.valor != null ? dinheiro(p.valor, false, moedaDe(p.ticker)) : "—"}</td>
                    <td className="num">{sinal(p.resultado, em(moedaDe(p.ticker)))}{p.resultadoPct != null && <><br /><span className="apagado pequeno">{sinal(p.resultadoPct, pct)}</span></>}</td>
                    <td className="num">{p.realizado ? sinal(p.realizado, em(moedaDe(p.ticker))) : "—"}</td>
                    <td className="num">{p.peso != null ? pct(p.peso) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="linha-controles" style={{ marginTop: 10, alignItems: "center" }}>
        {ops.length > 0 && <button type="button" className="botao fantasma pequeno" aria-expanded={verOps} onClick={() => setVerOps((v) => !v)}>
          {verOps ? "Esconder as operações" : `Ver as ${ops.length} operações`}</button>}
        {meses.length > 0 && <button type="button" className="botao fantasma pequeno" aria-expanded={verMeses} onClick={() => setVerMeses((v) => !v)}>
          {verMeses ? "Esconder as vendas por mês" : "Ver as vendas por mês"}</button>}
        <label className="botao fantasma pequeno" style={{ cursor: "pointer" }}>Importar da B3 (Excel)
          <input type="file" accept=".xlsx" style={{ display: "none" }} onChange={(e) => { void importarDaB3(e.target.files?.[0]); e.target.value = ""; }} />
        </label>
        {ops.length > 0 && <button type="button" className="botao fantasma pequeno" onClick={exportar}>Baixar cópia (arquivo)</button>}
        <label className="botao fantasma pequeno" style={{ cursor: "pointer" }}>Carregar cópia
          <input type="file" accept="application/json,.json" style={{ display: "none" }} onChange={(e) => { importar(e.target.files?.[0]); e.target.value = ""; }} />
        </label>
      </div>
      {daB3 && (
        <div className="nota" role="status" style={{ marginTop: 8 }}>
          <p><b>{daB3.novas.length === 0 ? "Nenhuma operação nova no arquivo." : daB3.novas.length === 1 ? "1 operação importada." : `${daB3.novas.length} operações importadas.`}</b>
            {daB3.repetidas > 0 && ` ${daB3.repetidas} já estava${daB3.repetidas > 1 ? "m" : ""} aqui.`} O arquivo não traz corretagem e taxas: some à mão, se quiser.</p>
          {daB3.fora.length > 0 && <p>Para ver o preço de agora, ponha na carteira (vista “Ativos”): {daB3.fora.map((x) => x.replace(".SA", "")).join(", ")}.</p>}
          {daB3.ignoradas.length > 0 && (
            <details><summary>{daB3.ignoradas.length === 1 ? "1 linha ficou de fora" : `${daB3.ignoradas.length} linhas ficaram de fora`}</summary>
              <ul>{daB3.ignoradas.slice(0, 100).map((i) => <li key={i.linha}>linha {i.linha}, {i.ativo}: {i.motivo}</li>)}</ul></details>
          )}
          <p>Desdobramento, grupamento e bonificação não estão nesse arquivo: se um ativo passou por isso, confira a quantidade.</p>
        </div>
      )}
      {verMeses && meses.length > 0 && (
        <div className="tabela-rolagem">
          <table className="dados compacta">
            <caption className="nota">O que você vendeu e o resultado pelo preço médio. O app não calcula imposto: isenção, alíquota e prejuízo a compensar dependem do
              tipo do ativo e da regra do ano. Confira com a Receita ou com um contador.</caption>
            <thead><tr><th>Mês</th><th>Vendido</th><th>Resultado</th><th>Compra e venda no mesmo dia</th></tr></thead>
            <tbody>
              {meses.map((m) => (
                <tr key={m.mes + m.moeda}><td>{nomeDoMes(m.mes)}</td><td className="num">{dinheiro(m.vendido, false, m.moeda)}</td>
                  <td className="num">{sinal(m.resultado, em(m.moeda))}</td><td>{m.noMesmoDia ? "sim: conta separada para a Receita" : "não"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {verOps && (
        <div className="tabela-rolagem">
          <table className="dados compacta">
            <thead><tr><th>Data</th><th>Ativo</th><th>Operação</th><th>Quantidade</th><th>Preço</th><th>Custos</th><th /></tr></thead>
            <tbody>
              {[...ops].sort((a, b) => b.data.localeCompare(a.data)).map((o) => (
                <tr key={o.id}>
                  <td className="num">{data(o.data)}</td><td>{o.ticker}</td><td>{o.lado === "compra" ? "compra" : "venda"}</td>
                  <td className="num">{o.quantidade.toLocaleString("pt-BR", { maximumFractionDigits: 8 })}</td>
                  <td className="num">{precoEm(o.ticker, o.preco)}</td><td className="num">{o.custos ? precoEm(o.ticker, o.custos) : "—"}</td>
                  <td><button type="button" className="botao fantasma pequeno" onClick={() => { if (window.confirm("Apagar esta operação?")) gravar(ops.filter((x) => x.id !== o.id)); }}>Apagar</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="nota">Preço médio: a venda não muda o preço médio; o realizado é (preço da venda − preço médio) × quantidade − custos.
        Valor agora pela cotação do app (a última barra pode estar em andamento). Limpar os dados do navegador apaga as posições:
        guarde uma cópia em arquivo. Não é recomendação de compra ou venda.</p>
    </Painel>
  );
}
