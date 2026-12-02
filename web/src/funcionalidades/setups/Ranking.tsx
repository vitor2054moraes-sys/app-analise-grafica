import { useMemo, useState } from "react";
import type { LinhaSetup, Setups, VereditoSetup } from "../../api/tipos";
import { data, num, pct, preco, sinalClasse } from "../../util/formato";
import { SeloLado, SeloVeredito } from "./comum";

type Coluna = "nome" | "operacoes" | "acerto" | "payoff" | "expectativa" | "retorno_total" | "cagr" | "queda_maxima" | "veredito";
const ORDEM_VEREDITO: Record<VereditoSetup, number> = { vantagem: 0, sem_vantagem: 1, poucas: 2 };
const COLUNAS: { id: Coluna; nome: string; dica?: string }[] = [
  { id: "nome", nome: "Setup" },
  { id: "operacoes", nome: "Operações" },
  { id: "acerto", nome: "Acerto" },
  { id: "payoff", nome: "Payoff", dica: "ganho médio ÷ perda média" },
  { id: "expectativa", nome: "Por operação", dica: "resultado médio por operação, já com custos" },
  { id: "retorno_total", nome: "Retorno total" },
  { id: "cagr", nome: "Ao ano" },
  { id: "queda_maxima", nome: "Queda máx." },
  { id: "veredito", nome: "Contra o acaso", dica: "teste contra a taxa-base, corrigido pelos testes juntos" },
];

function valor(l: LinhaSetup, c: Coluna): number | string {
  if (c === "nome") return l.nome;
  if (c === "veredito") return ORDEM_VEREDITO[l.veredito] * 10 + l.teste.q_valor;
  return l[c] ?? -Infinity;
}

export function Ranking({ s, lado, sel, aoSelecionar }: {
  s: Setups; lado: "compra" | "venda" | "ambos"; sel: string | null; aoSelecionar: (chave: string) => void;
}) {
  const [col, setCol] = useState<Coluna>("veredito");
  const [cresc, setCresc] = useState(true);
  const linhas = useMemo(() => {
    const f = s.linhas.filter((l) => lado === "ambos" || l.lado === lado);
    return [...f].sort((a, b) => {
      const va = valor(a, col), vb = valor(b, col);
      const r = typeof va === "string" ? va.localeCompare(vb as string, "pt-BR") : (va as number) - (vb as number);
      return (cresc ? r : -r) || (b.expectativa ?? -1) - (a.expectativa ?? -1);
    });
  }, [s.linhas, lado, col, cresc]);
  const ordenar = (c: Coluna) => {
    if (c === col) setCresc((x) => !x);
    else { setCol(c); setCresc(c === "nome" || c === "veredito"); }
  };
  return (
    <div className="tabela-rolagem">
      <table className="dados ranking">
        <thead>
          <tr>
            {COLUNAS.map((c) => (
              <th key={c.id} title={c.dica} aria-sort={col === c.id ? (cresc ? "ascending" : "descending") : "none"}>
                <button type="button" className="th-ordenar" onClick={() => ordenar(c.id)}>
                  {c.nome}{col === c.id ? (cresc ? " ↑" : " ↓") : ""}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {linhas.map((l) => (
            <tr key={l.chave} aria-selected={sel === l.chave} className={sel === l.chave ? "linha-sel" : ""}
                onClick={() => aoSelecionar(l.chave)} style={{ cursor: "pointer" }}>
              <td>
                <button type="button" className="link-linha" onClick={(e) => { e.stopPropagation(); aoSelecionar(l.chave); }}>
                  <b>{l.nome}</b>
                </button>{" "}
                {lado === "ambos" && <SeloLado lado={l.lado} />}
                <div className="apagado pequeno">{l.autor}</div>
              </td>
              <td className="num">{l.operacoes}</td>
              <td className="num">{pct(l.acerto, 0)}</td>
              <td className="num">{l.payoff === null ? "—" : `${num(l.payoff, 2)}×`}</td>
              <td className={`num ${sinalClasse(l.expectativa)}`}>{pct(l.expectativa, 2, true)}</td>
              <td className={`num ${sinalClasse(l.retorno_total)}`}>{pct(l.retorno_total, 0, true)}</td>
              <td className="num">{pct(l.cagr, 1, true)}</td>
              <td className="num">{pct(l.queda_maxima, 0)}</td>
              <td title={l.motivo}><SeloVeredito v={l.veredito} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const ORDEM: Record<string, string> = { abertura: "na abertura", stop: "stop em", limite: "limite em" };

const MAX_LISTA = 5;

export function Hoje({ s, lado, aoSelecionar }: {
  s: Setups; lado: "compra" | "venda" | "ambos"; aoSelecionar: (chave: string) => void;
}) {
  const [tudoA, setTudoA] = useState(false);
  const [tudoO, setTudoO] = useState(false);
  const doLado = <T extends { lado: string }>(xs: T[]) => xs.filter((x) => lado === "ambos" || x.lado === lado);
  const todosArmados = doLado(s.hoje.armados);
  const todasAbertas = doLado(s.hoje.em_operacao).sort((a, b) => b.desde.localeCompare(a.desde));  // mais recentes primeiro
  const armados = tudoA ? todosArmados : todosArmados.slice(0, MAX_LISTA);
  const em_operacao = tudoO ? todasAbertas : todasAbertas.slice(0, MAX_LISTA);
  const proximo = s.escala === "semanal" ? "a próxima semana" : "o próximo pregão";
  const mais = (n: number, aberto: boolean, alternar: () => void) => n > MAX_LISTA && (
    <button type="button" className="botao fantasma pequeno" style={{ marginTop: 6 }} onClick={alternar}>
      {aberto ? "Mostrar menos" : `Mostrar todos (${n})`}
    </button>
  );
  return (
    <div className="hoje-setups">
      <div>
        <h3 style={{ marginTop: 0 }}>Armados para {proximo} <span className="apagado">(sinal no fechamento de {data(s.hoje.data_sinal)})</span></h3>
        {armados.length === 0 ? <div className="apagado pequeno">Nenhum setup deu sinal no último candle fechado.</div> : (
          <ul className="lista-hoje">
            {armados.map((a) => (
              <li key={a.chave}>
                <button type="button" className="link-linha" onClick={() => aoSelecionar(a.chave)}><b>{a.nome}</b></button>{" "}
                <SeloLado lado={a.lado} /> <SeloVeredito v={a.veredito} />
                <div className="pequeno secundario num">
                  {a.lado === "compra" ? "Compra" : "Venda"} {ORDEM[a.tipo]}{a.nivel !== null ? ` ${preco(a.nivel)}` : ""}
                  {a.stop !== null && ` · stop ${preco(a.stop)}`}{a.alvo !== null && ` · alvo ${preco(a.alvo)}`}
                </div>
              </li>
            ))}
          </ul>
        )}
        {mais(todosArmados.length, tudoA, () => setTudoA((x) => !x))}
      </div>
      <div>
        <h3 style={{ marginTop: 0 }}>Em operação agora <span className="apagado">({todasAbertas.length})</span></h3>
        {em_operacao.length === 0 ? <div className="apagado pequeno">Nenhum setup está posicionado.</div> : (
          <ul className="lista-hoje">
            {em_operacao.map((a) => (
              <li key={a.chave}>
                <button type="button" className="link-linha" onClick={() => aoSelecionar(a.chave)}><b>{a.nome}</b></button>{" "}
                <SeloLado lado={a.lado} /> <SeloVeredito v={a.veredito} />
                <div className="pequeno secundario num">
                  desde {data(a.desde)} a {preco(a.preco_entrada)} · <span className={sinalClasse(a.retorno)}>{pct(a.retorno, 1, true)}</span>
                  {a.stop !== null && ` · stop ${preco(a.stop)}`}{a.alvo !== null && ` · alvo ${preco(a.alvo)}`}
                  {a.sair_na_abertura && " · sai na próxima abertura"}
                </div>
              </li>
            ))}
          </ul>
        )}
        {mais(todasAbertas.length, tudoO, () => setTudoO((x) => !x))}
      </div>
    </div>
  );
}
