import { useState } from "react";
import { useEventos } from "../../api/cliente";
import type { Evento } from "../../api/tipos";

// importância usa a paleta de STATUS, sempre com rótulo (nunca só a cor)
const IMPORTANCIA = {
  alta: { cor: "var(--critico)", nome: "Alta" },
  media: { cor: "var(--alerta)", nome: "Média" },
  baixa: { cor: "var(--apagado)", nome: "Baixa" },
} as const;

function Contagem({ dias }: { dias: number }) {
  return (
    <div className="contagem" aria-label={dias === 0 ? "hoje" : `faltam ${dias} dias`}>
      <strong className="num">{dias === 0 ? "Hoje" : dias}</strong>
      <small>{dias === 0 ? "" : dias === 1 ? "dia" : "dias"}</small>
    </div>
  );
}

function ItemEvento({ e }: { e: Evento }) {
  const imp = IMPORTANCIA[e.importancia];
  return (
    <div className="evento">
      <Contagem dias={e.dias_restantes} />
      <div style={{ minWidth: 0 }}>
        <div className="titulo">{e.titulo}{e.estimado && <span className="apagado" title="data estimada"> (estimado)</span>}</div>
        <div className="meta num">{e.data_br}{e.hora ? ` · ${e.hora}` : ""}</div>
        {e.detalhe && <div className="meta">{e.detalhe}</div>}
        <div style={{ display: "flex", gap: 10, marginTop: 2 }}>
          <span className="marca-importancia" style={{ ["--cor" as string]: imp.cor }}>Importância {imp.nome.toLowerCase()}</span>
          <span className="apagado pequeno">{e.fonte}</span>
        </div>
      </div>
    </div>
  );
}

/** Caixa de aviso: aparece só quando há evento em até 30 dias (pedido do usuário). */
export function CaixaEventos({ ticker }: { ticker: string }) {
  const q = useEventos(ticker);
  const [verMercado, setVerMercado] = useState(false);
  if (!q.data || q.data.eventos.length === 0) return null;
  const doAtivo = q.data.eventos.filter((e) => e.escopo === "ativo");
  const mercado = q.data.eventos.filter((e) => e.escopo === "mercado");
  const altaMercado = mercado.filter((e) => e.importancia === "alta");
  const visiveis = [...doAtivo, ...(verMercado ? mercado : altaMercado)];
  const proximo = q.data.eventos[0];
  return (
    <section className="caixa-eventos" aria-label="Eventos nos próximos 30 dias">
      <header>
        <span aria-hidden>⚠</span>
        <span>
          Eventos nos próximos {q.data.janela_dias} dias
          <span className="apagado pequeno" style={{ fontWeight: 400 }}>
            {" "}· próximo: {proximo.titulo} {proximo.dias_restantes === 0 ? "hoje" : `em ${proximo.dias_restantes} dia${proximo.dias_restantes > 1 ? "s" : ""}`}
          </span>
        </span>
        {mercado.length > altaMercado.length && (
          <span className="acoes">
            <button type="button" className="botao fantasma pequeno" onClick={() => setVerMercado((v) => !v)}>
              {verMercado ? "Só os principais" : `Ver todos do mercado (${mercado.length})`}
            </button>
          </span>
        )}
      </header>
      <div className="lista-eventos">
        {visiveis.map((e) => <ItemEvento key={`${e.data}-${e.titulo}`} e={e} />)}
      </div>
      {q.data.avisos.length > 0 && <div className="nota">Fontes indisponíveis agora: {q.data.avisos.join(", ")}</div>}
    </section>
  );
}
