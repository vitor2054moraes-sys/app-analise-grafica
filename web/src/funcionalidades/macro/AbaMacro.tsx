// Tendência macro (sessão 23, pedido do usuário: "rastreador de tendência macro como do TradingView").
// Bolsa, juros, curva, crédito, dólar, commodities e cripto: em que tendência está cada um nas médias de 21, 56 e 200.
// Regras: status sempre com ícone + rótulo; verde/vermelho fica só no Valor de mercado (aqui o texto usa as tintas
// neutras); a tabela É o gráfico (o mini gráfico de cada linha é apoio, com os números ao lado).
import { useTendenciaMacro } from "../../api/cliente";
import type { EstadoTendencia, ItemMacro, TendenciaMacro } from "../../api/tipos";
import { AvisoFerramenta, Estado, Painel } from "../../componentes/base";
import { data, dinheiro, preco } from "../../util/formato";

const ESTADO: Record<EstadoTendencia, { icone: string; rotulo: string }> = {
  alta: { icone: "▲", rotulo: "alta" },
  baixa: { icone: "▼", rotulo: "baixa" },
  transicao: { icone: "◆", rotulo: "transição" },
  sem_dado: { icone: "·", rotulo: "sem dado" },
};
const br = (x: number, casas: number) => x.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });

function valor(it: ItemMacro): string {
  if (it.ultimo == null) return "—";
  if (it.taxa) return `${br(it.ultimo, 2)}%`;
  if (it.id === "stable") return dinheiro(it.ultimo);
  if (it.id === "cobre_ouro") return br(it.ultimo, 3);
  return preco(it.ultimo);
}

function variacao(x: number | null | undefined, taxa?: boolean): string {
  if (x == null || !Number.isFinite(x)) return "—";
  const s = x > 0 ? "▲ +" : x < 0 ? "▼ −" : "";
  return taxa ? `${s}${br(Math.abs(x), 2)} p.p.` : `${s}${br(Math.abs(x), 1)}%`;
}

function Selo({ e }: { e?: EstadoTendencia }) {
  const x = ESTADO[e ?? "sem_dado"];
  return <span className={`tendencia tendencia-${e ?? "sem_dado"}`}><span aria-hidden="true">{x.icone}</span> {x.rotulo}</span>;
}

/** Mini gráfico do último ano: o valor (linha) e a média de 200 (tracejada). Os números estão nas colunas ao lado. */
function Mini({ it }: { it: ItemMacro }) {
  const p = it.mini ?? [];
  if (p.length < 2) return <span className="apagado">—</span>;
  const W = 150, H = 36, M = 2;
  const vals = p.flatMap(([, v, m]) => (m == null ? [v] : [v, m]));
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const x = (i: number) => M + (i * (W - 2 * M)) / (p.length - 1);
  const y = (v: number) => (hi === lo ? H / 2 : M + (H - 2 * M) * (1 - (v - lo) / (hi - lo)));
  const linha = p.map(([, v], i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  let media = "";
  p.forEach(([, , m], i) => { if (m != null) media += `${media ? "L" : "M"}${x(i).toFixed(1)},${y(m).toFixed(1)}`; });
  const primeiro = p[0], ultimo = p[p.length - 1];
  return (
    <svg width={W} height={H} role="img" className="mini-macro"
         aria-label={`${it.nome}, último ano: de ${valor({ ...it, ultimo: primeiro[1] })} em ${data(primeiro[0])} a ${valor({ ...it, ultimo: ultimo[1] })} em ${data(ultimo[0])}; tracejado = média de 200`}>
      <title>{`${data(primeiro[0])} → ${data(ultimo[0])} · linha = valor · tracejado = média de 200`}</title>
      {media && <path d={media} fill="none" stroke="var(--apagado)" strokeWidth={1.5} strokeDasharray="3 3" />}
      <path d={linha} fill="none" stroke="var(--tinta-2)" strokeWidth={2} strokeLinejoin="round" />
      <circle cx={x(p.length - 1)} cy={y(ultimo[1])} r={2.5} fill="var(--tinta)" />
    </svg>
  );
}

function Leitura({ d }: { d: TendenciaMacro }) {
  const l = d.leitura;
  if (!l.total) return null;
  const bloco = (titulo: string, icone: string, itens: string[] | undefined, dica: string) => (
    <div className="leitura-bloco" title={dica}>
      <strong><span aria-hidden="true">{icone}</span> {titulo} <span className="num">({itens?.length ?? 0})</span></strong>
      <span className="pequeno secundario">{itens?.length ? itens.join(" · ") : "nenhum"}</span>
    </div>
  );
  return (
    <div className="leitura-macro" role="group" aria-label="Leitura do conjunto (tendência de longo prazo)">
      <p style={{ margin: "0 0 8px" }}><b>{l.texto}</b> <span className="apagado pequeno">
        Conta só os {l.total} itens com lado definido, pela tendência de LONGO prazo (média de 200). Juros, ouro e petróleo
        ficam fora: subir ou cair neles não tem um lado só.</span></p>
      <div className="leitura-grade">
        {bloco("Do lado de apetite a risco", "↗", l.apetite, "Bolsa, cobre/ouro, bitcoin ou stablecoins em alta; VIX, spread de crédito ou dólar em baixa")}
        {bloco("Do lado de aversão a risco", "↘", l.aversao, "Bolsa, cobre/ouro, bitcoin ou stablecoins em baixa; VIX, spread de crédito ou dólar em alta")}
        {bloco("Em transição", "◆", l.transicao, "Preço e média de 200 não concordam: nem alta nem baixa definida")}
      </div>
    </div>
  );
}

export function AbaMacro() {
  const q = useTendenciaMacro();
  return (
    <Painel titulo="Tendência macro" subtitulo={q.data?.ate ? `Bolsa, juros, crédito, dólar, commodities e cripto · dados até ${data(q.data.ate)}` : "carregando…"}>
      <Estado q={q} carregando="Juntando índices, juros, dólar, commodities, cripto (Yahoo), curvas e crédito (FRED) e stablecoins (DefiLlama)…">
        {(d) => {
          const grupos = [...new Set(d.itens.map((i) => i.grupo))];
          return (
            <>
              {d.avisos.length > 0 && <div className="aviso-linha" role="status">Parte das fontes não respondeu: {d.avisos.join(" · ")}</div>}
              <Leitura d={d} />
              <div className="tabela-rolagem">
                <table className="dados tabela-macro">
                  <thead>
                    <tr>
                      <th>Item</th><th>Último</th><th>1 mês</th><th>3 meses</th><th>1 ano</th>
                      <th title="Média de 21 barras">Curto (21)</th><th title="Média de 56 barras">Médio (56)</th><th title="Média de 200 barras">Longo (200)</th>
                      <th title="Desde quando o estado de longo prazo é o mesmo">Longo desde</th><th title="Distância à média de 200">Dist. MM200</th>
                      <th className="esq" title="Linha = valor; tracejado = média de 200">Último ano</th>
                    </tr>
                  </thead>
                  {grupos.map((g) => (
                    <tbody key={g}>
                      <tr className="grupo-macro"><th colSpan={11} scope="colgroup">{g}</th></tr>
                      {d.itens.filter((i) => i.grupo === g).map((it) => (
                        <tr key={it.id}>
                          <td><b>{it.nome}</b><br /><span className="apagado pequeno">{it.oque}</span></td>
                          {it.ok ? (
                            <>
                              <td className="num">{valor(it)}</td>
                              <td className="num">{variacao(it.var_1m, it.taxa)}</td>
                              <td className="num">{variacao(it.var_3m, it.taxa)}</td>
                              <td className="num">{variacao(it.var_1a, it.taxa)}</td>
                              <td><Selo e={it.curto} /></td>
                              <td><Selo e={it.medio} /></td>
                              <td><Selo e={it.longo} /></td>
                              <td className="num">{it.desde ? <>{data(it.desde)}<br /><span className="apagado pequeno">{it.barras_no_estado} barras</span></> : "—"}</td>
                              <td className="num">{variacao(it.dist_mm200, it.taxa)}</td>
                              <td className="esq"><Mini it={it} /></td>
                            </>
                          ) : (
                            <td colSpan={10} className="esq apagado">sem dado agora ({it.motivo})</td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  ))}
                </table>
              </div>
              <p className="nota">{d.nota} Fontes: {d.fonte}.</p>
              <AvisoFerramenta ferramenta="FinceptTerminal" />
            </>
          );
        }}
      </Estado>
    </Painel>
  );
}
