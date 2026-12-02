// Barra de ferramentas do gráfico — o que o TradingView oferece (inclusive nos planos pagos),
// do nosso jeito: tipo de gráfico, escala (log, %, base 100), inverter, perfil de volume, comparar,
// desenhar, replay de barras e exportar os dados.
import { useState, type FormEvent } from "react";
import { teclasDeGrupo } from "../../componentes/base";

export type TipoGrafico = "velas" | "heikin" | "barras" | "linha" | "area";
export type Escala = "normal" | "log" | "pct" | "base100";
export type Ferramenta = "nenhuma" | "horizontal" | "tendencia" | "fibo";

export const TIPOS: { id: TipoGrafico; nome: string }[] = [
  { id: "velas", nome: "Velas" }, { id: "heikin", nome: "Heikin Ashi" }, { id: "barras", nome: "Barras" },
  { id: "linha", nome: "Linha" }, { id: "area", nome: "Área" },
];
const ESCALAS: { id: Escala; nome: string; dica: string }[] = [
  { id: "normal", nome: "Normal", dica: "Preço em dólares" },
  { id: "log", nome: "Log", dica: "Escala logarítmica: a mesma distância vertical = a mesma variação %" },
  { id: "pct", nome: "%", dica: "Variação % desde a primeira barra visível" },
  { id: "base100", nome: "Base 100", dica: "Índice: a primeira barra visível vale 100" },
];
const FERRAMENTAS: { id: Exclude<Ferramenta, "nenhuma">; nome: string; dica: string }[] = [
  { id: "horizontal", nome: "— Horizontal", dica: "Um clique: linha de preço (suporte/resistência)" },
  { id: "tendencia", nome: "⟋ Tendência", dica: "Dois cliques: do primeiro ao segundo ponto" },
  { id: "fibo", nome: "Fibonacci", dica: "Dois cliques: do início ao fim do movimento (0% no 2º ponto)" },
];

export interface PropsBarra {
  tipo: TipoGrafico; setTipo: (t: TipoGrafico) => void;
  escala: Escala; setEscala: (e: Escala) => void;
  invertido: boolean; setInvertido: (v: boolean) => void;
  perfil: boolean; setPerfil: (v: boolean) => void;
  regioes: boolean; setRegioes: (v: boolean) => void;
  iguais: boolean; setIguais: (v: boolean) => void;
  grade: boolean; setGrade: (v: boolean) => void;
  comparando: string | null; comparar: (t: string | null) => void; sugestoes: string[];
  ferramenta: Ferramenta; setFerramenta: (f: Ferramenta) => void; nDesenhos: number; desfazer: () => void; apagarTudo: () => void;
  replayAtivo: boolean; iniciarReplay: () => void;
  baixarCsv: () => void;
}

export function BarraFerramentas(p: PropsBarra) {
  const [texto, setTexto] = useState("");
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    const t = texto.trim().toUpperCase();
    if (/^[A-Z0-9^][A-Z0-9.\-=^]{0,14}$/.test(t)) { p.comparar(t); setTexto(""); }
  };
  return (
    <div className="barra-ferramentas" role="toolbar" aria-label="Ferramentas do gráfico" onKeyDown={teclasDeGrupo("button")}>
      <div className="grupo-ferr" role="group" aria-label="Tipo de gráfico">
        {TIPOS.map((t) => (
          <button key={t.id} type="button" className="chip" aria-pressed={p.tipo === t.id} onClick={() => p.setTipo(t.id)}>{t.nome}</button>
        ))}
      </div>
      <div className="grupo-ferr" role="group" aria-label="Escala de preço">
        {ESCALAS.map((e) => {
          const bloqueada = !!p.comparando && (e.id === "normal" || e.id === "log");
          return (
            <button key={e.id} type="button" className="chip" aria-pressed={p.escala === e.id} disabled={bloqueada}
                    title={bloqueada ? "Com comparação, a escala fica em % ou base 100 (preços diferentes no mesmo eixo)" : e.dica}
                    onClick={() => p.setEscala(e.id)}>{e.nome}</button>
          );
        })}
        <button type="button" className="chip" aria-pressed={p.invertido} onClick={() => p.setInvertido(!p.invertido)}
                title="Inverter o gráfico de ponta-cabeça (Alt+I): a alta aparece descendo — ajuda a ver o padrão sem o viés da direção">
          ⇅ Inverter
        </button>
        <button type="button" className="chip" aria-pressed={p.perfil} onClick={() => p.setPerfil(!p.perfil)}
                title="Perfil de volume da parte visível: volume por faixa de preço, POC e área de valor (70%)">
          ▤ Perfil de volume
        </button>
        <button type="button" className="chip" aria-pressed={p.regioes} onClick={() => p.setRegioes(!p.regioes)}
                title="Regiões de liquidez: onde o preço mais negociou (picos do perfil de volume diário) e os vazios entre elas — a janela é a escolhida na aba Liquidez">
          ▦ Regiões de liquidez
        </button>
        <button type="button" className="chip" aria-pressed={p.iguais} onClick={() => p.setIguais(!p.iguais)}
                title="Topos e fundos iguais: onde o preço voltou ao mesmo lugar e não passou — regiões candidatas de stops (do diário; a janela é a escolhida na aba Liquidez)">
          ≡ Topos e fundos iguais
        </button>
        <button type="button" className="chip" aria-pressed={p.grade} onClick={() => p.setGrade(!p.grade)}
                title="Liga ou desliga a grade (linhas de fundo) atrás do gráfico">
          ⊞ Grade
        </button>
      </div>
      <form className="grupo-ferr" onSubmit={enviar} role="search" aria-label="Comparar com outro ativo">
        {p.comparando ? (
          <button type="button" className="chip" aria-pressed onClick={() => p.comparar(null)} title="Parar de comparar">
            × {p.comparando}
          </button>
        ) : (
          <>
            <input className="entrada-curta" value={texto} onChange={(e) => setTexto(e.target.value)} placeholder="Comparar com…"
                   aria-label="Ticker para comparar" maxLength={20} />
            {p.sugestoes.map((s) => (
              <button key={s} type="button" className="chip" onClick={() => p.comparar(s)} title={`Comparar com ${s}`}>{s}</button>
            ))}
          </>
        )}
      </form>
      <div className="grupo-ferr" role="group" aria-label="Desenhar">
        {FERRAMENTAS.map((f) => (
          <button key={f.id} type="button" className="chip" aria-pressed={p.ferramenta === f.id} title={f.dica}
                  onClick={() => p.setFerramenta(p.ferramenta === f.id ? "nenhuma" : f.id)}>{f.nome}</button>
        ))}
        {p.nDesenhos > 0 && (
          <>
            <button type="button" className="botao fantasma pequeno" onClick={p.desfazer} title="Remove o último desenho">↶ Desfazer</button>
            <button type="button" className="botao fantasma pequeno" onClick={p.apagarTudo}>Apagar desenhos ({p.nDesenhos})</button>
          </>
        )}
      </div>
      <div className="grupo-ferr" role="group" aria-label="Replay e dados">
        <button type="button" className="chip" aria-pressed={p.replayAtivo} onClick={p.iniciarReplay}
                title="Replay de barras: escolha um ponto do passado e veja o gráfico avançar barra a barra, sem enxergar o futuro">
          ⏮ Replay
        </button>
        <button type="button" className="chip" onClick={p.baixarCsv} title="Baixa as velas e o volume mostrados (CSV)">⬇ CSV</button>
      </div>
    </div>
  );
}
