import { useState, type FormEvent } from "react";
import { useCatalogoSetups, useTestarSetup } from "../../api/cliente";
import type { Escala, Lado, SpecSetup } from "../../api/tipos";
import { Chips } from "../../componentes/base";
import { ROTULO_LADO } from "./comum";
import { Detalhe } from "./Detalhe";

type TipoStop = "nenhum" | "nivel" | "atr" | "pct";
type TipoAlvo = "nenhum" | "r" | "pct" | "amplitude" | "nivel";
interface Form {
  condicoes: string; entrada: "abertura" | "stop" | "limite"; nivelEntrada: string; validade: number; manter: string;
  stop: TipoStop; stopNivel: string; stopMovel: boolean; stopMult: number; stopN: number; stopPct: number;
  alvo: TipoAlvo; alvoMult: number; alvoPct: number; alvoNivel: string; saida: string; maxBarras: string;
}

const INICIAL: Form = {
  condicoes: "fechamento > mms(200)\nifr(2) < 10", entrada: "abertura", nivelEntrada: "maxima", validade: 1, manter: "",
  stop: "nenhum", stopNivel: "minima", stopMovel: false, stopMult: 2, stopN: 14, stopPct: 5,
  alvo: "nenhum", alvoMult: 2, alvoPct: 5, alvoNivel: "max(2)", saida: "fechamento > mms(5)", maxBarras: "",
};

const linhas = (t: string) => t.split("\n").map((x) => x.trim()).filter(Boolean);

function paraSpec(f: Form): SpecSetup {
  return {
    condicoes: linhas(f.condicoes),
    entrada: f.entrada === "abertura" ? { tipo: "abertura" }
      : { tipo: f.entrada, nivel: f.nivelEntrada, validade: f.validade, manter: linhas(f.manter) },
    stop: f.stop === "nenhum" ? null : f.stop === "nivel" ? { tipo: "nivel", nivel: f.stopNivel, movel: f.stopMovel }
      : f.stop === "atr" ? { tipo: "atr", mult: f.stopMult, n: f.stopN } : { tipo: "pct", valor: f.stopPct },
    alvo: f.alvo === "nenhum" ? null : f.alvo === "nivel" ? { tipo: "nivel", nivel: f.alvoNivel }
      : f.alvo === "pct" ? { tipo: "pct", valor: f.alvoPct } : { tipo: f.alvo, mult: f.alvoMult },
    saida: linhas(f.saida),
    max_barras: f.maxBarras ? Number(f.maxBarras) : null,
  };
}

function deSpec(s: SpecSetup): Form {
  const f: Form = { ...INICIAL, condicoes: s.condicoes.join("\n"), saida: (s.saida ?? []).join("\n"),
    maxBarras: s.max_barras ? String(s.max_barras) : "", stop: "nenhum", alvo: "nenhum", entrada: "abertura", manter: "" };
  const e = s.entrada;
  if (e && e.tipo !== "abertura") Object.assign(f, { entrada: e.tipo, nivelEntrada: e.nivel ?? "maxima", validade: e.validade ?? 1,
    manter: (e.manter ?? []).join("\n") });
  const st = s.stop;
  if (st?.tipo === "nivel") Object.assign(f, { stop: "nivel", stopNivel: st.nivel, stopMovel: !!st.movel });
  if (st?.tipo === "atr") Object.assign(f, { stop: "atr", stopMult: st.mult, stopN: st.n });
  if (st?.tipo === "pct") Object.assign(f, { stop: "pct", stopPct: st.valor });
  const al = s.alvo;
  if (al?.tipo === "nivel") Object.assign(f, { alvo: "nivel", alvoNivel: al.nivel });
  if (al?.tipo === "r" || al?.tipo === "amplitude") Object.assign(f, { alvo: al.tipo, alvoMult: al.mult });
  if (al?.tipo === "pct") Object.assign(f, { alvo: "pct", alvoPct: al.valor });
  return f;
}

export function Laboratorio({ ticker, escala, anos, custo, tema }: {
  ticker: string; escala: Escala; anos: number; custo: number | null; tema: string;
}) {
  const cat = useCatalogoSetups();
  const testar = useTestarSetup(ticker);
  const [f, setF] = useState<Form>(INICIAL);
  const [lado, setLado] = useState<Lado>("compra");
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }));
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    testar.mutate({ spec: paraSpec(f), lado, escala, anos, custo });
  };
  const voc = cat.data?.vocabulario;
  return (
    <div>
      <form className="form-lab" onSubmit={enviar}>
        <div className="linha-campos">
          <label className="campo" style={{ flex: "1 1 260px" }}>
            Começar de um setup do catálogo
            <select defaultValue="" onChange={(e) => {
              const s = cat.data?.setups.find((x) => x.id === e.target.value);
              if (s) setF(deSpec(s.spec));
            }}>
              <option value="">— modelo em branco / atual —</option>
              {cat.data?.setups.map((s) => <option key={s.id} value={s.id}>{s.nome} ({s.autor})</option>)}
            </select>
          </label>
          <fieldset className="campo">
            <legend>Lado</legend>
            <Chips nome="lado" opcoes={["compra", "venda"] as Lado[]} valor={lado} onChange={setLado} rotulo={(l) => ROTULO_LADO[l]} />
          </fieldset>
        </div>

        <label className="campo">
          Condições de entrada — todas verdadeiras no fechamento (uma por linha)
          <textarea rows={3} value={f.condicoes} onChange={(e) => set("condicoes", e.target.value)} spellCheck={false} />
        </label>

        <div className="linha-campos">
          <label className="campo">
            Entrada
            <select value={f.entrada} onChange={(e) => set("entrada", e.target.value as Form["entrada"])}>
              <option value="abertura">na abertura seguinte</option>
              <option value="stop">ordem stop (rompimento)</option>
              <option value="limite">ordem limite</option>
            </select>
          </label>
          {f.entrada !== "abertura" && <>
            <label className="campo">Nível<input value={f.nivelEntrada} onChange={(e) => set("nivelEntrada", e.target.value)} spellCheck={false} /></label>
            <label className="campo">Validade (candles)<input type="number" min={1} max={20} value={f.validade} onChange={(e) => set("validade", Number(e.target.value))} /></label>
            <label className="campo" style={{ flex: "1 1 200px" }}>Reposicionar enquanto (opcional)
              <input value={f.manter} onChange={(e) => set("manter", e.target.value)} placeholder="ex.: mme(9) sobe" spellCheck={false} /></label>
          </>}
        </div>

        <div className="linha-campos">
          <label className="campo">
            Stop
            <select value={f.stop} onChange={(e) => set("stop", e.target.value as TipoStop)}>
              <option value="nenhum">sem stop</option><option value="nivel">num nível</option>
              <option value="atr">em ATR</option><option value="pct">em %</option>
            </select>
          </label>
          {f.stop === "nivel" && <>
            <label className="campo">Nível do stop<input value={f.stopNivel} onChange={(e) => set("stopNivel", e.target.value)} spellCheck={false} /></label>
            <label className="campo-check"><input type="checkbox" checked={f.stopMovel} onChange={(e) => set("stopMovel", e.target.checked)} /> móvel</label>
          </>}
          {f.stop === "atr" && <>
            <label className="campo">Multiplicador<input type="number" step="0.1" value={f.stopMult} onChange={(e) => set("stopMult", Number(e.target.value))} /></label>
            <label className="campo">Período do ATR<input type="number" value={f.stopN} onChange={(e) => set("stopN", Number(e.target.value))} /></label>
          </>}
          {f.stop === "pct" && <label className="campo">% abaixo da entrada<input type="number" step="0.1" value={f.stopPct} onChange={(e) => set("stopPct", Number(e.target.value))} /></label>}

          <label className="campo">
            Alvo
            <select value={f.alvo} onChange={(e) => set("alvo", e.target.value as TipoAlvo)}>
              <option value="nenhum">sem alvo</option><option value="r">múltiplo do risco (R)</option>
              <option value="pct">em %</option><option value="amplitude">× amplitude do candle</option><option value="nivel">num nível</option>
            </select>
          </label>
          {(f.alvo === "r" || f.alvo === "amplitude") && <label className="campo">Multiplicador<input type="number" step="0.1" value={f.alvoMult} onChange={(e) => set("alvoMult", Number(e.target.value))} /></label>}
          {f.alvo === "pct" && <label className="campo">% acima da entrada<input type="number" step="0.1" value={f.alvoPct} onChange={(e) => set("alvoPct", Number(e.target.value))} /></label>}
          {f.alvo === "nivel" && <label className="campo">Nível do alvo<input value={f.alvoNivel} onChange={(e) => set("alvoNivel", e.target.value)} spellCheck={false} /></label>}
        </div>

        <div className="linha-campos">
          <label className="campo" style={{ flex: "1 1 320px" }}>
            Saída por sinal — qualquer uma (uma por linha; opcional)
            <textarea rows={2} value={f.saida} onChange={(e) => set("saida", e.target.value)} spellCheck={false} />
          </label>
          <label className="campo">Tempo máximo (candles)<input type="number" min={1} max={500} value={f.maxBarras} placeholder="sem limite" onChange={(e) => set("maxBarras", e.target.value)} /></label>
        </div>

        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <button className="botao primario" type="submit" disabled={testar.isPending}>{testar.isPending ? "Testando…" : "Testar modelo"}</button>
          <span className="pequeno apagado">Usa o período, a escala e o custo escolhidos no topo da aba.</span>
        </div>
        {testar.error && <div className="erro" role="alert">{(testar.error as Error).message}</div>}
      </form>

      {voc && (
        <details className="ajuda-lab">
          <summary>Vocabulário das regras</summary>
          <p className="pequeno">Formatos: <code>A &gt; B</code>, <code>A cruza_acima B</code>, <code>A vira_cima</code>, <code>A sobe</code>,
            <code> padrao NOME</code>, <code>sempre</code>. <code>[k]</code> = valor de k candles atrás. Exemplos:{" "}
            {voc.exemplos.map((x) => <code key={x} style={{ marginRight: 6 }}>{x}</code>)}</p>
          <div className="tabela-rolagem">
            <table className="dados">
              <thead><tr><th>Operando</th><th style={{ textAlign: "left" }}>O que é</th></tr></thead>
              <tbody>
                {voc.operandos.map((o) => <tr key={o.nome}><td><code>{o.nome}{o.padrao.length ? `(${o.padrao.join(",")})` : ""}</code></td>
                  <td style={{ textAlign: "left", whiteSpace: "normal" }}>{o.descricao}</td></tr>)}
                {voc.padroes.map((o) => <tr key={o.nome}><td><code>padrao {o.nome}</code></td>
                  <td style={{ textAlign: "left", whiteSpace: "normal" }}>{o.descricao}</td></tr>)}
              </tbody>
            </table>
          </div>
        </details>
      )}

      {testar.data && (
        <div style={{ marginTop: 16 }}>
          <Detalhe d={testar.data} tema={tema} aviso={
            <div className="aviso-linha">
              Um teste só, <b>sem correção para comparações múltiplas</b>. Se você testar muitas variações e ficar com a
              melhor, o p deixa de valer: confira o mesmo modelo em outro período (2a, 5a) ou na escala semanal antes de confiar.
            </div>
          } />
        </div>
      )}
    </div>
  );
}
