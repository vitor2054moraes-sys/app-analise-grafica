// Rastreador (sessão 23, pedido do usuário: "rastreador de Pine" + "revise as funções do Cripto Control e melhore elas").
// Fórmula livre (linguagem nossa; aceita também a grafia ta.rsi(close, 14)), perfis day/swing/position, fórmulas prontas,
// e o histórico honesto de cada fórmula contra uma barra qualquer. Não é recomendação: descreve condições nos preços.
import { useMemo, useState } from "react";
import { useAjudaRastreador, useCarteiras, useRastreador, type PedidoRastreador } from "../../api/cliente";
import type { EstudoRastreador, IntervaloRastreador, LinhaRastreador, ResultadoRastreador, UniversoRastreador } from "../../api/tipos";
import { Chips, Estado, Painel } from "../../componentes/base";
import { data, dinheiro, num, preco, moedaDe } from "../../util/formato";
import { ListaSalvos, SalvarRastreador } from "./Salvos";

const INTERVALOS: IntervaloRastreador[] = ["1h", "4h", "1d", "1sem"];
const UNIVERSOS: UniversoRastreador[] = ["acoes", "criptos", "etfs", "renda_fixa", "carteira"];
const NOME_UNIVERSO: Record<UniversoRastreador, string> = {
  acoes: "Ações", criptos: "Criptos", etfs: "ETFs", renda_fixa: "Renda fixa", carteira: "Uma carteira",
};
const NOME_INTERVALO: Record<IntervaloRastreador, string> = { "1h": "1 hora", "4h": "4 horas", "1d": "diário", "1sem": "semanal" };
const INICIAL = "ifr(14) < 30 e fechamento > mm(fechamento, 200)";

type Coluna = "ticker" | "preco" | "var" | "ifr" | "vol_rel" | "dist_mm200" | "valor_mercado" | "seguidas";
const COLUNAS: { id: Coluna; nome: string; dica: string }[] = [
  { id: "ticker", nome: "Ativo", dica: "Clique para abrir a análise do ativo" },
  { id: "preco", nome: "Preço", dica: "Fechamento da última barra (pode estar em andamento)" },
  { id: "var", nome: "Var. da barra", dica: "Variação contra o fechamento da barra anterior" },
  { id: "ifr", nome: "IFR 14", dica: "Índice de Força Relativa de 14 barras (0 a 100)" },
  { id: "vol_rel", nome: "Volume ÷ normal", dica: "Volume da barra ÷ média das 20 anteriores (2× = o dobro do normal)" },
  { id: "dist_mm200", nome: "Dist. MM200", dica: "Distância do preço à média de 200 barras" },
  { id: "valor_mercado", nome: "Valor de mercado", dica: "Tamanho do ativo hoje" },
  { id: "seguidas", nome: "Há", dica: "Há quantas barras seguidas a condição vale (“nova” = começou nesta barra)" },
];

const pp = (x: number | null | undefined, casas = 1) =>
  x == null || !Number.isFinite(x) ? "—" : `${x > 0 ? "▲ +" : x < 0 ? "▼ −" : ""}${Math.abs(x).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas })}%`;
const porcento = (f: number | null | undefined) => (f == null ? "—" : `${(f * 100).toLocaleString("pt-BR", { maximumFractionDigits: 0 })}%`);

function Medias({ l }: { l: LinhaRastreador }) {
  const m = (v: boolean | null, n: number) => (
    <span key={n} title={v == null ? `sem histórico para a média de ${n}` : `preço ${v ? "acima" : "abaixo"} da média de ${n}`}
          className={v == null ? "apagado" : undefined}>
      {v == null ? "·" : v ? "▲" : "▼"}{n}
    </span>
  );
  return <span className="medias-rastreador num">{m(l.mm21, 21)} {m(l.mm56, 56)} {m(l.mm200, 200)}</span>;
}

function Tabela({ d, abrir }: { d: ResultadoRastreador; abrir: (t: string) => void }) {
  const [ordem, setOrdem] = useState<{ col: Coluna; desc: boolean }>({ col: "valor_mercado", desc: true });
  const linhas = useMemo(() => {
    const v = (l: LinhaRastreador) => (ordem.col === "ticker" ? l.ticker : (l[ordem.col] as number | null));
    return [...d.linhas].sort((a, b) => {
      const x = v(a), y = v(b);
      if (x == null) return 1;
      if (y == null) return -1;
      const c = typeof x === "string" ? x.localeCompare(y as string) : (x as number) - (y as number);
      return ordem.desc ? -c : c;
    });
  }, [d.linhas, ordem]);
  if (!d.linhas.length) return <p className="apagado">Nenhum ativo do universo passa na fórmula agora.</p>;
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <caption className="apagado pequeno" style={{ textAlign: "left", captionSide: "top", paddingBottom: 6 }}>
          {d.total} ativo(s) passam agora{d.cortado ? ` (mostrando ${d.linhas.length})` : ""} — clique no título da coluna para ordenar
        </caption>
        <thead>
          <tr>
            {COLUNAS.map((c) => (
              <th key={c.id} title={c.dica} aria-sort={ordem.col === c.id ? (ordem.desc ? "descending" : "ascending") : "none"}>
                <button type="button" className="ordenar" onClick={() => setOrdem((o) => ({ col: c.id, desc: o.col === c.id ? !o.desc : c.id !== "ticker" }))}>
                  {c.nome}{ordem.col === c.id ? (ordem.desc ? " ↓" : " ↑") : ""}
                </button>
              </th>
            ))}
            <th title="Preço acima (▲) ou abaixo (▼) das médias de 21, 56 e 200 barras">Médias</th>
          </tr>
        </thead>
        <tbody>
          {linhas.map((l) => (
            <tr key={l.ticker}>
              <td>
                <button type="button" className="link-ativo" onClick={() => abrir(l.ticker)} title={`Abrir ${l.ticker}`}>
                  <b>{l.ticker.replace(/-USD$/, "")}</b>
                </button>{" "}
                <span className="apagado pequeno">{l.nome !== l.ticker ? l.nome : ""}</span>
              </td>
              <td className="num">{preco(l.preco)}</td>
              <td className="num">{pp(l.var, 2)}</td>
              <td className="num">{num(l.ifr, 1)}</td>
              <td className="num">{l.vol_rel == null ? "—" : `${num(l.vol_rel, 1)}×`}</td>
              <td className="num">{pp(l.dist_mm200, 1)}</td>
              <td className="num">{dinheiro(l.valor_mercado, false, moedaDe(l.ticker))}</td>
              <td className="num">{l.entrou ? <span className="selo-novo">● nova</span> : `${l.seguidas} barras`}</td>
              <td><Medias l={l} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const VEREDITO: Record<EstudoRastreador["veredito"], { icone: string; rotulo: string }> = {
  diferenca: { icone: "◆", rotulo: "Há diferença contra uma barra qualquer" },
  sem_vantagem: { icone: "○", rotulo: "Sem vantagem estatística" },
  poucos_casos: { icone: "◌", rotulo: "Poucos casos" },
};

function Estudo({ e, intervalo }: { e: EstudoRastreador; intervalo: IntervaloRastreador }) {
  const v = VEREDITO[e.veredito];
  return (
    <div className="estudo-rastreador">
      <div className="estudo-cabeca">
        <strong><span aria-hidden="true">{v.icone}</span> {v.rotulo}</strong>
        <span className="apagado pequeno">{e.grupo} · {e.horizonte} barras de {NOME_INTERVALO[intervalo]} à frente{e.de ? ` · ${data(e.de)} → ${data(e.ate)}` : ""}</span>
      </div>
      {e.casos && e.base && (
        <table className="dados compacta">
          <thead><tr><th /><th>Casos</th><th>Subiu depois</th><th>Mediana</th></tr></thead>
          <tbody>
            <tr><td>Quando a condição começou</td><td className="num">{e.n}</td><td className="num">{porcento(e.casos.subiu)}</td><td className="num">{pp(e.casos.mediana, 2)}</td></tr>
            <tr><td>Uma barra qualquer (taxa-base)</td><td className="num">{(e.n_base ?? 0).toLocaleString("pt-BR")}</td><td className="num">{porcento(e.base.subiu)}</td><td className="num">{pp(e.base.mediana, 2)}</td></tr>
          </tbody>
        </table>
      )}
      <p className="pequeno" style={{ margin: "6px 0 0" }}>{e.texto}
        {e.metades && e.metades.every((m) => m != null) && <> Diferença de “subiu” nas metades do período: {e.metades.map((m) => `${m! > 0 ? "+" : "−"}${Math.abs(m! * 100).toFixed(0)} p.p.`).join(" e ")}.</>}
        {e.n_antes_do_limite != null && e.n_antes_do_limite > e.n && <> ({e.n_antes_do_limite} começos no total; no máximo 3 por {intervalo === "1sem" ? "mês" : intervalo === "1d" ? "semana" : "dia"} entram, para um dia de pânico geral não contar como centenas de casos.)</>}
      </p>
    </div>
  );
}

function ComoEscrever() {
  const q = useAjudaRastreador();
  if (!q.data) return null;
  const l = q.data.linguagem;
  return (
    <div className="como-escrever pequeno">
      <p style={{ marginTop: 0 }}><b>Operadores:</b> {l.operadores}. Também aceita a grafia das plataformas de gráfico em inglês,
        com <code>ta.</code> na frente: <code>ta.rsi(close, 14) &lt; 30 and close &gt; ta.sma(close, 200)</code>.</p>
      <div className="duas-colunas-ajuda">
        <div>
          <b>Séries</b>
          <ul>{l.series.map((s) => <li key={s.nome}><code>{s.nome}</code>{s.outros.length ? <span className="apagado"> ({s.outros.join(", ")})</span> : null} — {s.descricao}</li>)}</ul>
        </div>
        <div>
          <b>Funções</b>
          <ul>{l.funcoes.map((f) => <li key={f.nome}><code>{f.nome}</code>{f.outros.length ? <span className="apagado"> ({f.outros.join(", ")})</span> : null} — {f.descricao}</li>)}</ul>
        </div>
      </div>
    </div>
  );
}

export function AbaRastreador({ abrir }: { abrir: (t: string) => void }) {
  const ajuda = useAjudaRastreador();
  const carteiras = useCarteiras();
  const [intervalo, setIntervalo] = useState<IntervaloRastreador>("1d");
  const [universo, setUniverso] = useState<UniversoRastreador>("acoes");
  const [carteira, setCarteira] = useState<string>("");
  const [texto, setTexto] = useState(INICIAL);
  const [pronto, setPronto] = useState("");
  const [verAjuda, setVerAjuda] = useState(false);
  const [pedido, setPedido] = useState<PedidoRastreador | null>(null);
  const q = useRastreador(pedido);
  const perfis = ajuda.data?.perfis ?? INTERVALOS.map((id) => ({ id, nome: NOME_INTERVALO[id], detalhe: "" }));
  const tamanho = universo !== "carteira" ? ajuda.data?.tamanho[universo]?.[intervalo] : undefined;
  const descPronto = ajuda.data?.prontos.find((p) => p.id === pronto)?.descricao;

  const rodar = () => {
    if (!texto.trim() || (universo === "carteira" && !carteira)) return;
    setPedido({ formula: texto.trim(), universo, intervalo, carteira: universo === "carteira" ? carteira : null });
  };
  const escolherPronto = (id: string) => {
    setPronto(id);
    const p = ajuda.data?.prontos.find((x) => x.id === id);
    if (!p) return;
    setTexto(p.formula);
    setUniverso(p.universo);
    setIntervalo(p.intervalo);
    setPedido({ formula: p.formula, universo: p.universo, intervalo: p.intervalo });
  };
  const carregando = pedido && universo !== "carteira"
    ? `Rodando a fórmula em ${tamanho ?? "vários"} ativos (${NOME_INTERVALO[pedido.intervalo]}). Na primeira vez de cada universo e tempo gráfico as barras são baixadas — pode levar até um minuto; depois ficam guardadas.`
    : "Rodando a fórmula…";

  return (
    <Painel titulo="Rastreador" subtitulo="Escreva uma condição sobre os preços e veja quem passa nela AGORA — e o que aconteceu, no passado, depois das vezes em que ela começou. Não é recomendação de compra ou venda.">
      <form className="rastreador-form" onSubmit={(e) => { e.preventDefault(); rodar(); }}>
        <div className="linha-controles">
          <div>
            <small className="apagado">Perfil (tempo gráfico)</small>
            <div role="group" aria-label="Perfil e tempo gráfico" style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
              {perfis.map((p) => (
                <button key={p.id} type="button" className="chip" aria-pressed={intervalo === p.id} onClick={() => setIntervalo(p.id)}
                        title={p.detalhe}>{p.nome} <span className="apagado">· {NOME_INTERVALO[p.id]}</span></button>
              ))}
            </div>
          </div>
          <div>
            <small className="apagado">Onde procurar</small>
            <Chips nome="Universo" opcoes={UNIVERSOS} valor={universo} onChange={setUniverso} rotulo={(u) => NOME_UNIVERSO[u]} />
          </div>
          {universo === "carteira" && (
            <label className="campo">Carteira
              <select value={carteira} onChange={(e) => setCarteira(e.target.value)}>
                <option value="">escolha…</option>
                {(carteiras.data?.carteiras ?? []).map((c) => <option key={c.id} value={c.id}>{c.nome}</option>)}
              </select>
            </label>
          )}
          <label className="campo" style={{ minWidth: 260 }}>Fórmulas prontas
            <select value={pronto} onChange={(e) => escolherPronto(e.target.value)}>
              <option value="">escolha uma para começar…</option>
              {(ajuda.data?.prontos ?? []).map((p) => <option key={p.id} value={p.id}>{p.nome}</option>)}
            </select>
          </label>
        </div>
        {descPronto && <p className="pequeno apagado" style={{ margin: "0 0 6px" }}>{descPronto}</p>}
        <label className="campo">Fórmula
          <textarea className="formula" rows={2} maxLength={ajuda.data?.max_caracteres ?? 400} value={texto} spellCheck={false}
                    onChange={(e) => { setTexto(e.target.value); setPronto(""); }}
                    onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); rodar(); } }}
                    aria-describedby="dica-formula" />
        </label>
        <div className="linha-controles" style={{ alignItems: "center" }}>
          <button type="submit" className="botao primario" disabled={!texto.trim() || (universo === "carteira" && !carteira) || q.isFetching}>
            {q.isFetching ? "Rastreando…" : "Rastrear"}
          </button>
          <span id="dica-formula" className="pequeno apagado">
            Ctrl+Enter também roda. {universo !== "carteira" && tamanho ? `${NOME_UNIVERSO[universo]}: os ${tamanho} maiores.` : ""}
          </span>
          <button type="button" className="botao fantasma pequeno" aria-expanded={verAjuda} onClick={() => setVerAjuda((v) => !v)}>
            {verAjuda ? "Fechar a ajuda" : "Como escrever a fórmula"}
          </button>
        </div>
      </form>
      {verAjuda && <ComoEscrever />}
      <ListaSalvos carregar={(r) => {
        setTexto(r.formula); setUniverso(r.universo); setIntervalo(r.intervalo); setCarteira(r.carteira_id ?? ""); setPronto("");
        setPedido({ formula: r.formula, universo: r.universo, intervalo: r.intervalo, carteira: r.carteira_id });
      }} />

      {!pedido ? (
        <p className="apagado" style={{ marginTop: 16 }}>Escolha uma fórmula pronta ou escreva a sua e clique em <b>Rastrear</b>.</p>
      ) : (
        <Estado q={{ isLoading: q.isLoading, error: q.error, data: q.data }} carregando={carregando}>
          {(d) => (
            <div className="resultado-rastreador" aria-busy={q.isFetching}>
              <p className="pequeno" style={{ margin: "14px 0 8px" }}>
                <b>{d.total}</b> de {d.n_com_dados} ativos passam agora
                {d.linhas.filter((l) => l.entrou).length > 0 && <> · <b>{d.linhas.filter((l) => l.entrou).length}</b> começaram nesta barra</>}
                {" "}· {d.descricao} · {d.nome_intervalo}{d.dados_ate ? ` · barras até ${d.intervalo === "1h" || d.intervalo === "4h" ? `${d.dados_ate.slice(0, 16).replace("T", " ")} UTC` : data(d.dados_ate)}` : ""}
                {d.n_curto > 0 && <span className="apagado"> · {d.n_curto} com histórico curto para a fórmula (precisa de ~{d.aquecimento} barras)</span>}
                {d.sem_dados.length > 0 && <span className="apagado"> · sem barras: {d.sem_dados.slice(0, 8).join(", ")}{d.sem_dados.length > 8 ? "…" : ""}</span>}
              </p>
              {pedido && <SalvarRastreador key={JSON.stringify(pedido)} pedido={pedido} />}
              <Tabela d={d} abrir={abrir} />
              <h3>O que aconteceu depois, no passado</h3>
              <p className="pequeno apagado" style={{ marginTop: 0 }}>
                Nas vezes em que a condição COMEÇOU (estava falsa na barra anterior), quanto o preço andou nas {d.horizonte} barras
                seguintes — contra uma barra qualquer dos mesmos ativos e período. Mesmo ativo conta uma vez por {d.horizonte} barras.
              </p>
              <div className="estudos-rastreador">{d.estudos.map((e) => <Estudo key={e.grupo} e={e} intervalo={d.intervalo} />)}</div>
              <p className="nota">Lida como: <code>{d.lida_como}</code>. {d.nota} Fonte: {d.fonte}.</p>
            </div>
          )}
        </Estado>
      )}
    </Painel>
  );
}
