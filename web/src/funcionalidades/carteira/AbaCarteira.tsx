// Carteiras: várias listas com nome, cada uma com os ativos que o usuário quer acompanhar.
// As carteiras são as abas horizontais da área "Carteiras"; a ☆ do cabeçalho de um ativo põe/tira em qualquer uma.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useCarteira, useCarteiras, useMedoCarteira, useMutacoesCarteiras } from "../../api/cliente";
import { TIPOS_ATIVO, type TipoAtivo } from "../../api/tipos";
import { Painel, teclasDeGrupo } from "../../componentes/base";
import { diaLocal, precoEm } from "../../util/formato";
import { CampoBusca, NOME_TIPO } from "../navegacao/CampoBusca";
import { Minigrafico, Variacao } from "../navegacao/PainelTipo";
import { RelatorioCarteira } from "./RelatorioCarteira";
import { PainelAlertasCarteira } from "../alertas/AlertasMedia";
import { PainelPosicoes } from "./Posicoes";
import { PainelRelacoes } from "./MapaRelacoes";
import { PainelSimulada } from "./Simulada";
import { MiniMedo } from "../medo/PainelMedo";
import { tt, useIdioma } from "../../util/idioma";

const SUGESTOES = ["Favoritas", "Dividendos", "Cripto", "Para estudar"];

function FormNome({ inicial = "", rotulo, enviar, cancelar, ocupado }: {
  inicial?: string; rotulo: string; enviar: (nome: string) => void; cancelar?: () => void; ocupado?: boolean;
}) {
  const [nome, setNome] = useState(inicial);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { ref.current?.focus(); }, []);
  const ok = (e: FormEvent) => { e.preventDefault(); if (nome.trim()) enviar(nome.trim()); };
  return (
    <form className="form-nome" onSubmit={ok}>
      <input ref={ref} value={nome} onChange={(e) => setNome(e.target.value)} maxLength={40} placeholder="Nome da carteira"
             aria-label="Nome da carteira" onKeyDown={(e) => { if (e.key === "Escape") cancelar?.(); }} />
      <button className="botao primario" type="submit" disabled={ocupado || !nome.trim()}>{rotulo}</button>
      {cancelar && <button className="botao fantasma" type="button" onClick={cancelar}>Cancelar</button>}
    </form>
  );
}

/** ☆ no cabeçalho do ativo: em quais carteiras ele está; marcar/desmarcar; criar uma carteira nova já com ele. */
export function BotaoCarteira({ ticker }: { ticker: string }) {
  const q = useCarteiras();
  const { criar, por, tirar } = useMutacoesCarteiras();
  const [aberto, setAberto] = useState(false);
  const [nova, setNova] = useState(false);
  const caixa = useRef<HTMLDivElement>(null);
  const lista = q.data?.carteiras ?? [];
  const em = lista.filter((c) => c.tickers.includes(ticker));
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => { if (!caixa.current?.contains(e.target as Node)) setAberto(false); };
    const tecla = (e: KeyboardEvent) => { if (e.key === "Escape") setAberto(false); };
    document.addEventListener("mousedown", fora);
    document.addEventListener("keydown", tecla);
    return () => { document.removeEventListener("mousedown", fora); document.removeEventListener("keydown", tecla); };
  }, [aberto]);
  const ocupado = por.isPending || tirar.isPending || criar.isPending;
  const erro = (por.error ?? tirar.error ?? criar.error) as Error | null;
  return (
    <div className="botao-carteira" ref={caixa}>
      <button type="button" className={`botao ${em.length ? "" : "fantasma"} pequeno`} aria-expanded={aberto} aria-haspopup="dialog"
              onClick={() => setAberto((x) => !x)} disabled={q.isLoading}>
        {em.length ? `★ Em ${em.length === 1 ? em[0].nome : `${em.length} carteiras`}` : "☆ Pôr numa carteira"} ▾
      </button>
      {aberto && (
        <div className="pop-carteiras" role="dialog" aria-label={`Carteiras com ${ticker}`}>
          <b className="pequeno">{ticker} nas suas carteiras</b>
          {lista.length === 0 && <p className="apagado pequeno" style={{ margin: "6px 0" }}>Você ainda não tem carteira: crie a primeira já com {ticker}.</p>}
          <ul>
            {lista.map((c) => {
              const dentro = c.tickers.includes(ticker);
              return (
                <li key={c.id}>
                  <label>
                    <input type="checkbox" checked={dentro} disabled={ocupado}
                           onChange={() => (dentro ? tirar : por).mutate({ cid: c.id, ticker })} />
                    {c.nome} <span className="apagado pequeno">({c.tickers.length})</span>
                  </label>
                </li>
              );
            })}
          </ul>
          {nova ? (
            <FormNome rotulo="Criar e pôr" ocupado={ocupado} cancelar={() => setNova(false)}
                      enviar={(nome) => criar.mutate(nome, { onSuccess: (c) => { por.mutate({ cid: c.id, ticker }); setNova(false); } })} />
          ) : (
            <button type="button" className="botao fantasma pequeno" onClick={() => setNova(true)}>+ Nova carteira com {ticker}</button>
          )}
          {erro && <div className="erro pequeno" role="alert">{erro.message}</div>}
        </div>
      )}
    </div>
  );
}

function PainelUma({ cid, abrir, apagada }: { cid: string; abrir: (t: string) => void; apagada: () => void }) {
  const q = useCarteira(cid);
  const medo = useMedoCarteira(cid);   // sessão 36: rota própria — a tabela não espera por ela
  const { por, tirar, renomear, apagar } = useMutacoesCarteiras();
  const [filtro, setFiltro] = useState<TipoAtivo | null>(null);
  const [editando, setEditando] = useState(false);
  const [confirmar, setConfirmar] = useState(false);
  const c = q.data;
  const itens = (c?.itens ?? []).filter((i) => !filtro || i.tipo === filtro);
  const tipos = new Set((c?.itens ?? []).map((i) => i.tipo));
  const erro = (por.error ?? tirar.error ?? renomear.error ?? apagar.error) as Error | null;
  return (
    <Painel titulo={c?.nome ?? "Carteira"}
            subtitulo={c ? `${c.itens.length} de ${c.maximo} ativos · criada em ${diaLocal(c.criado_em)} · só você vê · cotações com até 15 min de atraso` : "carregando…"}
            acoes={c && !editando && (
              <>
                <button type="button" className="botao fantasma pequeno" onClick={() => setEditando(true)}>✎ Renomear</button>
                {confirmar ? (
                  <>
                    <button type="button" className="botao perigo pequeno" disabled={apagar.isPending}
                            onClick={() => apagar.mutate(cid, { onSuccess: apagada })}>Apagar “{c.nome}”</button>
                    <button type="button" className="botao fantasma pequeno" onClick={() => setConfirmar(false)}>Cancelar</button>
                  </>
                ) : (
                  <button type="button" className="botao fantasma pequeno" onClick={() => setConfirmar(true)}>Apagar carteira</button>
                )}
              </>
            )}>
      {editando && c && (
        <FormNome inicial={c.nome} rotulo="Salvar nome" ocupado={renomear.isPending} cancelar={() => setEditando(false)}
                  enviar={(nome) => renomear.mutate({ cid, nome }, { onSuccess: () => setEditando(false) })} />
      )}
      <div className="linha-carteira">
        <CampoBusca tipo={filtro} escolher={(x) => por.mutate({ cid, ticker: x })} rotuloBotao={tt("Pôr nesta carteira")}
                    placeholder={tt("Ativo para pôr: NVDA, Bitcoin, TLT…")} />
        <div role="group" aria-label="Filtrar por tipo" className="grupo-ferr">
          <button type="button" className="chip" aria-pressed={!filtro} onClick={() => setFiltro(null)}>Todos</button>
          {TIPOS_ATIVO.filter((t) => tipos.has(t.id)).map((t) => (
            <button key={t.id} type="button" className="chip" aria-pressed={filtro === t.id} onClick={() => setFiltro(t.id)}>{t.nome}</button>
          ))}
        </div>
      </div>
      {erro && <div className="erro" role="alert">{erro.message}</div>}
      {q.error && <div className="erro" role="alert">Não foi possível carregar a carteira: {(q.error as Error).message}</div>}
      {c && c.itens.length === 0 && (
        <div className="nota" role="status">Carteira vazia. Use a busca acima ou a ☆ no cabeçalho de qualquer ativo.</div>
      )}
      {itens.length > 0 && (
        <div className="tabela-rolagem">
          <table className="dados">
            <thead>
              <tr><th>Ativo</th><th>Tipo</th><th>Preço</th><th>Dia</th><th>Semana</th><th>1 mês</th><th>1 ano</th><th>60 pregões</th>
                <th title={medo.data?.nota ?? "0 = medo extremo, 100 = ganância extrema (índice de cada fechamento)"}>Medo × ganância</th>
                <th>Desde</th><th /></tr>
            </thead>
            <tbody>
              {itens.map((i) => (
                <tr key={i.ticker}>
                  <td><button type="button" className="link-ativo" onClick={() => abrir(i.ticker)} title={`Abrir ${i.ticker}`}>
                    <b>{i.ticker}</b> <span className="apagado">{i.nome}</span></button></td>
                  <td>{NOME_TIPO[i.tipo]}</td>
                  <td className="num">{precoEm(i.ticker, i.preco)}</td>
                  <td className="num"><Variacao x={i.dia} /></td>
                  <td className="num"><Variacao x={i.semana} /></td>
                  <td className="num"><Variacao x={i.mes} /></td>
                  <td className="num"><Variacao x={i.ano} /></td>
                  <td><Minigrafico serie={i.serie} rotulo={`${i.ticker}: últimos 60 pregões`} /></td>
                  <td>{medo.error ? <span className="apagado pequeno">indisponível</span> : <MiniMedo l={medo.data?.ativos[i.ticker]} />}</td>
                  <td className="num apagado">{diaLocal(i.criado_em)}</td>
                  <td><button type="button" className="botao fantasma pequeno" disabled={tirar.isPending}
                              onClick={() => tirar.mutate({ cid, ticker: i.ticker })} aria-label={`Tirar ${i.ticker} desta carteira`}>Tirar</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {itens.length > 0 && medo.data && (
        <p className="nota">Medo × ganância: {medo.data.nota} Para ser avisado quando um ativo entrar em medo extremo ou ganância
          extrema, crie o alerta na vista “Alertas” desta carteira. ◆ = faixa extrema; ▲▼ = variação em 5 pregões.</p>
      )}
    </Painel>
  );
}

/** Área "Carteiras": as abas horizontais são as carteiras do usuário (+ Nova carteira). */
export function AreaCarteiras({ cid, setCid, abrir, admin = false }: {
  cid: string | null; setCid: (c: string | null) => void; abrir: (t: string) => void; admin?: boolean;
}) {
  const q = useCarteiras();
  const { t } = useIdioma();
  const { criar } = useMutacoesCarteiras();
  const [nova, setNova] = useState(false);
  const [vista, setVista] = useState<"ativos" | "posicoes" | "simulada" | "relacoes" | "relatorio" | "alertas">("ativos");
  const lista = q.data?.carteiras ?? [];
  const atual = lista.find((c) => c.id === cid)?.id ?? lista[0]?.id ?? null;
  useEffect(() => {  // endereço com carteira apagada (ou de outra pessoa): corrige para a que está aberta
    if (q.data && cid !== atual) setCid(atual);
  }, [q.data, cid, atual, setCid]);
  const criarNova = (nome: string) => criar.mutate(nome, { onSuccess: (c) => { setCid(c.id); setNova(false); } });
  return (
    <>
      <nav className="abas" role="tablist" aria-label={t("Suas carteiras")} onKeyDown={teclasDeGrupo('[role="tab"]', true)}>
        {lista.map((c) => (
          <button key={c.id} role="tab" className="aba" aria-selected={c.id === atual} tabIndex={c.id === atual ? 0 : -1}
                  onClick={() => setCid(c.id)}>
            {c.nome} <span className="apagado pequeno">{c.tickers.length}</span>
          </button>
        ))}
        {q.data && !nova && lista.length > 0 && lista.length < q.data.max_carteiras && (
          <button type="button" className="aba aba-nova" onClick={() => setNova(true)}>{t("+ Nova carteira")}</button>
        )}
      </nav>
      {q.error && <div className="erro" role="alert">Não foi possível carregar as carteiras: {(q.error as Error).message}</div>}
      {(nova || (q.data && lista.length === 0)) && (
        <Painel titulo={lista.length ? t("Nova carteira") : t("Crie sua primeira carteira")}
                subtitulo="Separe os ativos do jeito que fizer sentido para você: por objetivo, por tipo, para estudar…">
          <FormNome rotulo="Criar carteira" ocupado={criar.isPending} enviar={criarNova} cancelar={lista.length ? () => setNova(false) : undefined} />
          <div className="grupo-ferr" style={{ marginTop: 8 }}>
            <span className="apagado pequeno">Sugestões:</span>
            {SUGESTOES.filter((s) => !lista.some((c) => c.nome.toLowerCase() === s.toLowerCase())).map((s) => (
              <button key={s} type="button" className="chip" onClick={() => criarNova(s)}>{s}</button>
            ))}
          </div>
          {criar.error && <div className="erro" role="alert">{(criar.error as Error).message}</div>}
        </Painel>
      )}
      {atual && (
        <div role="group" aria-label={t("Vista da carteira")} className="grupo-ferr vista-carteira">
          <button type="button" className="chip" aria-pressed={vista === "ativos"} onClick={() => setVista("ativos")}>{t("Ativos")}</button>
          <button type="button" className="chip" aria-pressed={vista === "posicoes"} onClick={() => setVista("posicoes")}
                  title={t("Compras e vendas, preço médio e resultado — ficam só neste navegador")}>{t("Posições")}</button>
          <button type="button" className="chip" aria-pressed={vista === "simulada"} onClick={() => setVista("simulada")}
                  title={t("Treinar com dinheiro fictício — nenhuma ordem de verdade")}>{t("Simulada")}</button>
          <button type="button" className="chip" aria-pressed={vista === "relacoes"} onClick={() => setVista("relacoes")}
                  title={t("Quais ativos da carteira sobem e caem juntos")}>{t("Relações")}</button>
          <button type="button" className="chip" aria-pressed={vista === "relatorio"} onClick={() => setVista("relatorio")}>{t("Relatório de condições")}</button>
          <button type="button" className="chip" aria-pressed={vista === "alertas"} onClick={() => setVista("alertas")}>{t("🔔 Alertas")}</button>
        </div>
      )}
      {atual && vista === "ativos" && <PainelUma key={atual} cid={atual} abrir={abrir} apagada={() => setCid(null)} />}
      {atual && vista === "posicoes" && <PainelPosicoes key={atual} cid={atual} abrir={abrir} />}
      {atual && vista === "simulada" && <PainelSimulada key={atual} cid={atual} abrir={abrir} />}
      {atual && vista === "relacoes" && <PainelRelacoes key={atual} cid={atual} abrir={abrir} />}
      {atual && vista === "relatorio" && <RelatorioCarteira key={atual} cid={atual} abrir={abrir} admin={admin} />}
      {atual && vista === "alertas" && <PainelAlertasCarteira key={atual} cid={atual} abrir={abrir} />}
    </>
  );
}
