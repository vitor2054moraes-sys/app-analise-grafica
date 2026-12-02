// Rastreadores salvos e os avisos deles (sessão 23): o "alerta do radar" do Cripto Control, na nossa versão — avisa
// quando um ativo COMEÇA a passar na fórmula (uma vez por ativo e barra), nunca de quem já estava na lista.
import { useEffect, useState } from "react";
import { useAvisosRastreador, useCarteiras, useMutacoesRastreadores, useRastreadoresSalvos, type PedidoRastreador } from "../../api/cliente";
import type { AvisoRastreador, IntervaloRastreador, RastreadorSalvo, UniversoRastreador } from "../../api/tipos";
import { Painel } from "../../componentes/base";
import { data, precoEm } from "../../util/formato";

const NOME_UNIVERSO: Record<UniversoRastreador, string> = { acoes: "Ações", criptos: "Criptos", etfs: "ETFs", renda_fixa: "Renda fixa", carteira: "carteira" };
const NOME_INTERVALO: Record<IntervaloRastreador, string> = { "1h": "1 hora", "4h": "4 horas", "1d": "diário", "1sem": "semanal" };
const erroDe = (e: unknown) => (e instanceof Error ? e.message : String(e));
const quando = (ts: number) => new Date(ts * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
// barra diária/semanal ("2026-11-27 00:00:00") → data; de 1 h / 4 h → data e hora em UTC
const barraTexto = (b: string) => (b.length > 10 && !/[ T]00:00:00$/.test(b) ? `${b.slice(0, 16).replace("T", " ")} UTC` : data(b));

export function SalvarRastreador({ pedido }: { pedido: PedidoRastreador }) {
  const { criar } = useMutacoesRastreadores();
  const [nome, setNome] = useState("");
  const [avisar, setAvisar] = useState(true);
  return (
    <form className="salvar-rastreador" onSubmit={(e) => { e.preventDefault(); if (nome.trim()) criar.mutate({ ...pedido, nome: nome.trim(), avisar }); }}>
      <label className="campo" style={{ minWidth: 220 }}>Salvar esta fórmula como
        <input value={nome} maxLength={60} placeholder="ex.: IFR baixo em tendência de alta" onChange={(e) => { setNome(e.target.value); criar.reset(); }} />
      </label>
      <label className="campo-check"><input type="checkbox" checked={avisar} onChange={(e) => setAvisar(e.target.checked)} />
        avisar quando um ativo começar a passar nela</label>
      <button type="submit" className="botao" disabled={!nome.trim() || criar.isPending}>Salvar</button>
      {criar.isSuccess && <span className="pequeno" role="status">✓ Salvo{avisar ? " — os avisos aparecem no sino e em Alertas" : ""}.</span>}
      {criar.error && <span className="erro pequeno" role="alert">{erroDe(criar.error)}</span>}
    </form>
  );
}

export function ListaSalvos({ carregar }: { carregar: (r: RastreadorSalvo) => void }) {
  const q = useRastreadoresSalvos();
  const carteiras = useCarteiras();
  const { alterar, apagar } = useMutacoesRastreadores();
  const lista = q.data?.rastreadores ?? [];
  if (!lista.length) return null;
  const nomeCarteira = (id: string | null) => carteiras.data?.carteiras.find((c) => c.id === id)?.nome ?? "carteira";
  return (
    <details className="salvos-rastreador" open>
      <summary><b>Seus rastreadores salvos</b> <span className="apagado pequeno">({lista.length} de {q.data?.max})</span></summary>
      <div className="tabela-rolagem">
        <table className="dados compacta">
          <thead><tr><th>Nome</th><th className="esq">Fórmula</th><th>Onde · tempo</th><th>Avisar</th><th /></tr></thead>
          <tbody>
            {lista.map((r) => (
              <tr key={r.id}>
                <td><button type="button" className="link-ativo" onClick={() => carregar(r)} title="Abrir e rodar"><b>{r.nome}</b></button></td>
                <td className="esq"><code className="formula-curta">{r.formula}</code></td>
                <td>{r.universo === "carteira" ? nomeCarteira(r.carteira_id) : NOME_UNIVERSO[r.universo]} · {NOME_INTERVALO[r.intervalo]}</td>
                <td>
                  <label className="campo-check" style={{ padding: 0 }} title={r.avaliado_em ? `Rodado pela última vez em ${new Date(r.avaliado_em).toLocaleString("pt-BR")}` : "Ainda não rodou (roda a cada 5 min com o app aberto)"}>
                    <input type="checkbox" checked={r.avisar} disabled={alterar.isPending}
                           onChange={(e) => alterar.mutate({ id: r.id, avisar: e.target.checked })} />
                    {r.avisar ? "ligado" : "desligado"}
                  </label>
                </td>
                <td><button type="button" className="botao fantasma pequeno" disabled={apagar.isPending}
                            onClick={() => { if (window.confirm(`Apagar “${r.nome}” e os avisos dele?`)) apagar.mutate(r.id); }}>Apagar</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(alterar.error || apagar.error) && <div className="erro" role="alert">{erroDe(alterar.error ?? apagar.error)}</div>}
    </details>
  );
}

export function PainelAvisosRastreador({ abrir }: { abrir: (t: string) => void }) {
  const q = useAvisosRastreador();
  const { vistos } = useMutacoesRastreadores();
  const d = q.data;
  return (
    <Painel titulo="Avisos do Rastreador" subtitulo={d ? `${d.nao_vistos} não visto(s) · ficam ${d.reter_dias} dias` : "carregando…"}
            acoes={d && d.nao_vistos > 0 ? <button type="button" className="botao pequeno" disabled={vistos.isPending} onClick={() => vistos.mutate()}>Marcar todos como vistos</button> : undefined}>
      {q.error && <div className="erro" role="alert">{erroDe(q.error)}</div>}
      {d && d.avisos.length === 0 && (
        <p className="nota">Nenhum aviso ainda. Em <b>Mercado → Rastreador</b>, rode uma fórmula e salve com “avisar”: quando um ativo
          COMEÇAR a passar nela, o aviso aparece aqui (uma vez por ativo e barra).</p>
      )}
      {d && d.avisos.length > 0 && (
        <div className="tabela-rolagem">
          <table className="dados">
            <thead><tr><th>Quando</th><th>Ativo</th><th>Rastreador</th><th>Barra</th><th>Preço</th></tr></thead>
            <tbody>
              {d.avisos.map((a) => (
                <tr key={a.id} className={a.visto ? "" : "nao-visto"}>
                  <td className="num">{a.visto ? "" : <span className="selo-media" title="Não visto">●</span>} {quando(a.ts)}</td>
                  <td><button type="button" className="link-ativo" onClick={() => abrir(a.ticker)} title={`Abrir ${a.ticker}`}><b>{a.ticker}</b></button></td>
                  <td>começou a passar em <b>{a.nome}</b>{a.rastreador_id ? "" : <span className="apagado"> (apagado)</span>}</td>
                  <td className="num">{barraTexto(a.barra)}</td>
                  <td className="num">{precoEm(a.ticker, a.preco)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="nota">Aviso de condição (a fórmula passou a valer), não recomendação de compra ou venda. A barra pode estar em andamento quando o aviso sai.</p>
    </Painel>
  );
}

const CHAVE_NOTIFICADO = "analisegrafica-alerta-rastreador-notificado";
export const textoAvisoRastreador = (a: AvisoRastreador) => `${a.ticker} começou a passar em “${a.nome}”`;

/** Avisos novos desde a última vez que ESTE navegador avisou (como os alertas de média). */
export function useAvisosRastreadorNovos() {
  const q = useAvisosRastreador();
  const [novos, setNovos] = useState<AvisoRastreador[] | null>(null);
  useEffect(() => {
    const lista = q.data?.avisos ?? [];
    const ultimo = Number(localStorage.getItem(CHAVE_NOTIFICADO) ?? "0");
    const n = lista.filter((a) => !a.visto && a.id > ultimo);
    if (!n.length) return;
    localStorage.setItem(CHAVE_NOTIFICADO, String(Math.max(...n.map((a) => a.id))));
    setNovos(n);
    if ("Notification" in window && Notification.permission === "granted" && document.visibilityState !== "visible") {
      try {
        new Notification(n.length === 1 ? "Análise Gráfica — rastreador" : `Análise Gráfica — ${n.length} avisos do rastreador`,
                         { body: n.slice(0, 3).map(textoAvisoRastreador).join("\n"), tag: "analisegrafica-alerta-rastreador" });
      } catch { /* sem notificação do sistema: fica o aviso na tela */ }
    }
  }, [q.data]);
  return { naoVistos: q.data?.nao_vistos ?? 0, novos, fechar: () => setNovos(null) };
}

export function AvisoRastreadorNaTela({ avisos, fechar, ver }: { avisos: AvisoRastreador[]; fechar: () => void; ver: () => void }) {
  return (
    <div className="aviso-uso aviso-alerta" role="alert" style={{ bottom: 120 }}>
      <span><b>🔔 {avisos.length === 1 ? "Rastreador" : `${avisos.length} avisos do rastreador`}</b>
        {avisos.slice(0, 3).map((a) => <span key={a.id} className="linha-aviso">{textoAvisoRastreador(a)}</span>)}
        {avisos.length > 3 && <span className="linha-aviso apagado">e mais {avisos.length - 3}…</span>}
      </span>
      <span className="acoes-aviso">
        <button type="button" className="botao pequeno" onClick={() => { ver(); fechar(); }}>Ver avisos</button>
        <button type="button" className="botao primario pequeno" onClick={fechar}>Ok</button>
      </span>
    </div>
  );
}
