import { useMedo } from "../../api/cliente";
import type { Medo } from "../../api/tipos";
import { Estado, Painel } from "../../componentes/base";
import { GraficoLinha } from "../../componentes/graficos";
import { num } from "../../util/formato";

// escala DIVERGENTE: vermelho (medo) ↔ cinza (neutro) ↔ azul (ganância)
const FAIXAS = [
  { de: 0, ate: 25, nome: "Medo extremo", cor: "var(--venda)" },
  { de: 25, ate: 45, nome: "Medo", cor: "color-mix(in oklab, var(--venda) 50%, var(--eixo))" },
  { de: 45, ate: 56, nome: "Neutro", cor: "var(--eixo)" },
  { de: 56, ate: 76, nome: "Ganância", cor: "color-mix(in oklab, var(--compra) 50%, var(--eixo))" },
  { de: 76, ate: 100, nome: "Ganância extrema", cor: "var(--compra)" },
];

function Escala({ valor }: { valor: number }) {
  return (
    <div>
      <div className="escala-medo" role="img" aria-label={`Índice ${valor.toFixed(0)} de 100`}>
        {FAIXAS.map((f) => <div key={f.nome} title={f.nome} style={{ width: `${f.ate - f.de}%`, background: f.cor }} />)}
      </div>
      <div className="marcador-medo"><i style={{ left: `${valor}%` }} /></div>
      <div style={{ display: "flex", justifyContent: "space-between" }} className="apagado pequeno">
        <span>0 · medo extremo</span><span>50</span><span>ganância extrema · 100</span>
      </div>
    </div>
  );
}

function Conteudo({ m }: { m: Medo }) {
  const v = m.indice.valor;
  if (v === null) return <p className="apagado">Sem componentes disponíveis.</p>;
  const grupos = m.indice.por_grupo;
  return (
    <>
      <div className="hero-medo">
        <strong className="num">{v.toFixed(0)}</strong>
        <span>{m.indice.faixa}</span>
        <span className="apagado pequeno" style={{ fontWeight: 400 }}>
          {m.indice.n_componentes} componentes
          {grupos?.ativo != null && ` · do ativo ${num(grupos.ativo, 0)}`}
          {grupos?.mercado != null && ` · do mercado ${num(grupos.mercado, 0)}`}
        </span>
      </div>
      <Escala valor={v} />

      <h3>Componentes (0 = medo, 100 = ganância)</h3>
      <div>
        {m.componentes.map((c) => (
          <div key={c.chave} className="componente" title={`${c.leitura} · escala: ${c.escala}`}>
            <div>
              <div style={{ fontSize: 13 }}>{c.nome} {c.grupo === "mercado" && <span className="selo">mercado</span>}</div>
              <div className="apagado pequeno num">{c.valor} · {c.leitura}</div>
            </div>
            <div className="barra-fundo" aria-hidden><i style={{ left: `${c.pontuacao}%` }} /></div>
            <div className="num" style={{ textAlign: "right", fontWeight: 600 }}>{c.pontuacao.toFixed(0)}</div>
          </div>
        ))}
      </div>

      <h3>Último ano</h3>
      <GraficoLinha pontos={m.historico} dominio={[0, 100]} referencia={50} cor="var(--tinta-2)" faixas={FAIXAS}
                    formatar={(x) => x.toFixed(0)} rotulo="Histórico do índice de medo" />
      <p className="nota">{m.nota}</p>
      {m.avisos.length > 0 && <div className="aviso-linha">Fontes fora agora: {m.avisos.join(", ")}</div>}
    </>
  );
}

export function PainelMedo({ ticker }: { ticker: string }) {
  const q = useMedo(ticker);
  return (
    <Painel titulo="Medo do mercado sobre o ativo" subtitulo="Medo × ganância de 0 a 100, com cada componente à mostra">
      <Estado q={q} carregando="Lendo opções, volatilidade e VIX…">{(m) => <Conteudo m={m} />}</Estado>
    </Painel>
  );
}
