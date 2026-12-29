import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  AlertasCarteira, AvisosMedia, PedidoAlertaMedia, PedidoAlertaMedo, PedidoAlertaPreco, RegraMedia, AlertasEmail, CategoriaEmail, LadosMedo, MedoCarteira,
  Geopolitica, Inflacao, MapaRelacoes, PeriodoRelacoes,
  Agenda, Agendamento, AgendamentoEntrada, Anatomia, Auditoria, Bilhete, Bilhetes, Capital, CatalogoSetups, Comparacao, ConfigLocal,
  Analogos, ConfigRsi, GestaoRisco, EstudoIguais, EstudoRegioes, ToposFundosIguais, Liquidez, LivroOfertas, MapaLiquidez, MesesRegiao, RegioesLiquidez, PeriodoRsi, PosEvento, Rsi, Carteira, Carteiras, Categoria, Intervalo, Janela, ResultadoBusca, Sopr, Squeeze, TipoAtivo, ValorOutros, ComparaRelatorio, RelatorioCarteira, AgendarRelatorio, ListaCripto, PainelCripto, EventosCripto, LivroTempo, PeriodoLivro, UsoResumo, UsoConfig,
  ContextoPeriodo, DetalheSetup, Escala, EstadoAuth, Eventos, FontesSeguranca, Grafico, Medo, MeusDados, Padroes, Papel, PedidoConfig,
  PedidoTeste, Periodo, Radar, Radar13F, Resumo, Risco, Setups, SituacaoSegundoFator, TipoBilhete, Usuario, ValorMercado, Backups,
  Varredura, Verificacao, AjudaRastreador, ResultadoRastreador, IntervaloRastreador, UniversoRastreador, TendenciaMacro, RastreadorSalvo, RastreadoresSalvos, AvisosRastreador, EstudoMedo,
} from "./tipos";
import { esquecerNoNavegador } from "../util/guardado";

export class ErroApi extends Error {
  constructor(public status: number, mensagem: string) {
    super(mensagem);
  }
}

export class ErroApiDetalhado extends ErroApi {
  constructor(status: number, mensagem: string, public corpo: Record<string, unknown>) {
    super(status, mensagem);
  }
}

/** Sessão caiu (expirou, foi encerrada pelo admin, conta desativada): o App volta para a entrada. */
export const EVENTO_SEM_SESSAO = "analisegrafica:sem-sessao";

// revisão ECC 4.8 (sessão 24): toda consulta passa o `signal` do React Query — trocar de aba ou de ativo CANCELA o
// pedido que ninguém vai mais ver (o navegador abre só 6 conexões por servidor; um rastreio longo segurava uma delas)
async function obter<T>(caminho: string, init?: RequestInit, fundo = false): Promise<T> {
  // `fundo`: atualização automática (não é o usuário): o servidor NÃO renova a inatividade da sessão
  const r = await fetch(caminho, {
    ...init, credentials: "same-origin",
    headers: { Accept: "application/json", ...(fundo ? { "X-Analise-Fundo": "1" } : {}), ...(init?.headers ?? {}) },
  });
  if (!r.ok) {
    let msg = `HTTP ${r.status}`;
    let corpo: Record<string, unknown> = {};
    try {
      corpo = await r.json();
      const det = corpo.erro ?? corpo.detail;
      if (det) msg = typeof det === "string" ? det : JSON.stringify(det);
    } catch {
      /* corpo não-JSON */
    }
    if (r.status === 401 && corpo.codigo === "sem_sessao") window.dispatchEvent(new Event(EVENTO_SEM_SESSAO));
    throw new ErroApiDetalhado(r.status, msg, corpo);
  }
  if (r.status === 204) return undefined as T;  // sem corpo (ex.: pulso do tempo de uso)
  return r.json() as Promise<T>;
}

const enc = encodeURIComponent;

/** 1ª busca de uma consulta = ação do usuário; as repetições automáticas dela = "fundo" (não renovam a sessão). */
const vistos = new Set<string>();
const repeticao = (chave: readonly unknown[]): boolean => {
  const k = JSON.stringify(chave);
  const ja = vistos.has(k);
  vistos.add(k);
  return ja;
};
const MIN = 60_000;

// Cada painel tem sua consulta: um erro numa fonte afeta só aquele painel.
export const useResumo = (t: string) =>
  // revisão ECC (sessão 22): o preço do cabeçalho ficava parado a tarde toda — atualiza a cada minuto, como "fundo"
  useQuery({ queryKey: ["resumo", t], queryFn: ({ queryKey, signal }) => obter<Resumo>(`/api/ativos/${enc(t)}/resumo`, { signal }, repeticao(queryKey)),
             staleTime: MIN, retry: 1, refetchInterval: MIN });

export const useCapital = (t: string) =>
  useQuery({
    queryKey: ["capital", t],
    queryFn: ({ queryKey, signal }) => obter<Capital>(`/api/ativos/${enc(t)}/capital`, { signal }, repeticao(queryKey)),
    staleTime: 5 * MIN,
    // enquanto os 13F são baixados em segundo plano, consulta o progresso
    refetchInterval: (q) => (q.state.data?.institucional?.estado?.status === "rodando" ? 4000 : false),
  });

export const useRisco = (t: string, dd: Periodo) =>
  useQuery({
    queryKey: ["risco", t, dd], queryFn: ({ signal }) => obter<Risco>(`/api/ativos/${enc(t)}/risco?drawdown=${dd}`, { signal }),
    staleTime: 10 * MIN, placeholderData: keepPreviousData,
  });

export const useMedo = (t: string) =>
  useQuery({ queryKey: ["medo", t], queryFn: ({ signal }) => obter<Medo>(`/api/ativos/${enc(t)}/medo`, { signal }), staleTime: 10 * MIN });

export const useEventos = (t: string) =>
  useQuery({ queryKey: ["eventos", t], queryFn: ({ signal }) => obter<Eventos>(`/api/ativos/${enc(t)}/eventos`, { signal }), staleTime: 30 * MIN });

/** Todo o histórico do tempo gráfico (o gráfico rola até o começo, como no TradingView). */
export const useGraficoCompleto = (t: string, intervalo: Intervalo) =>
  useQuery({
    queryKey: ["grafico-completo", t, intervalo], staleTime: MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<Grafico>(`/api/ativos/${enc(t)}/grafico/completo?intervalo=${intervalo}`, { signal }),
  });

export const useComparar = (t: string, com: string | null, intervalo: Intervalo, janela: Janela) =>
  useQuery({
    queryKey: ["comparar", t, com, intervalo, janela], enabled: !!com, staleTime: 5 * MIN, retry: 0,
    queryFn: ({ signal }) => obter<Comparacao>(`/api/ativos/${enc(t)}/comparar?com=${enc(com ?? "")}&intervalo=${intervalo}&periodo=${janela}`, { signal }),
  });

export const useSqueeze = (t: string) =>
  useQuery({ queryKey: ["squeeze", t], queryFn: ({ signal }) => obter<Squeeze>(`/api/ativos/${enc(t)}/squeeze`, { signal }), staleTime: 15 * MIN });

export const useSopr = () =>
  useQuery({ queryKey: ["sopr"], queryFn: ({ signal }) => obter<Sopr>("/api/mercado/sopr", { signal }), staleTime: 60 * MIN });

export const useCategoria = (tipo: TipoAtivo | null) =>
  useQuery({
    queryKey: ["categoria", tipo], enabled: !!tipo, staleTime: 15 * MIN,
    queryFn: ({ signal }) => obter<Categoria>(`/api/mercado/categoria/${tipo}`, { signal }),
  });

export const useBusca = (texto: string, tipo: TipoAtivo | null) =>
  useQuery({
    queryKey: ["busca", texto, tipo], enabled: texto.trim().length >= 1, staleTime: 60 * MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<{ itens: ResultadoBusca[] }>(`/api/mercado/busca?q=${enc(texto.trim())}${tipo ? `&tipo=${tipo}` : ""}`, { signal }),
  });

export const useCarteiras = () =>
  useQuery({ queryKey: ["carteiras"], queryFn: ({ signal }) => obter<Carteiras>("/api/carteiras", { signal }), staleTime: 5 * MIN });

/** Sessão 36: o medo × ganância de cada ativo da carteira (rota própria: a tabela não espera por ela). */
export const useMedoCarteira = (cid: string | null) =>
  useQuery({
    queryKey: ["medo-carteira", cid], enabled: !!cid, staleTime: 15 * MIN, retry: 0, refetchInterval: 15 * MIN,
    queryFn: ({ queryKey, signal }) => obter<MedoCarteira>(`/api/carteiras/${enc(cid ?? "")}/medo`, { signal }, repeticao(queryKey)),
  });

/** Sessão 38: o estudo dos extremos — do ativo, ou dos ativos da carteira juntos. Só busca quando `ligado`. */
export const useEstudoMedo = (t: string, ligado = true) =>
  useQuery({ queryKey: ["medo-estudo", t], enabled: ligado, staleTime: 60 * MIN, retry: 0,
             queryFn: ({ signal }) => obter<EstudoMedo>(`/api/ativos/${enc(t)}/medo/estudo`, { signal }) });

export const useEstudoMedoCarteira = (cid: string | null, ligado = true) =>
  useQuery({ queryKey: ["medo-estudo-carteira", cid], enabled: !!cid && ligado, staleTime: 60 * MIN, retry: 0,
             queryFn: ({ signal }) => obter<EstudoMedo>(`/api/carteiras/${enc(cid ?? "")}/medo/estudo`, { signal }) });

export const useCarteira = (cid: string | null) =>
  useQuery({
    queryKey: ["carteira", cid], enabled: !!cid, staleTime: 5 * MIN, retry: 0, refetchInterval: 5 * MIN,
    queryFn: ({ queryKey, signal }) => obter<Carteira>(`/api/carteiras/${enc(cid ?? "")}`, { signal }, repeticao(queryKey)),
  });

export function useMutacoesCarteiras() {
  const qc = useQueryClient();
  const lista = () => qc.invalidateQueries({ queryKey: ["carteiras"] });
  // a lista (barra lateral, abas, ☆) muda na hora; depois confere com o servidor
  const naLista = (d: Carteira) => qc.setQueryData<Carteiras>(["carteiras"], (x) => {
    if (!x) return x;
    const resumo = { id: d.id, nome: d.nome, criado_em: d.criado_em, tickers: d.itens.map((i) => i.ticker) };
    const tem = x.carteiras.some((c) => c.id === d.id);
    return { ...x, carteiras: tem ? x.carteiras.map((c) => (c.id === d.id ? resumo : c)) : [...x.carteiras, resumo] };
  });
  const guardar = (d: Carteira) => {
    qc.setQueryData(["carteira", d.id], d); naLista(d); lista();
    qc.invalidateQueries({ queryKey: ["relatorio-carteira", d.id] });  // mudou a lista: o relatório refaz
  };
  return {
    criar: useMutation({ mutationFn: (nome: string) => enviar<Carteira>("POST", "/api/carteiras", { nome }), onSuccess: guardar }),
    renomear: useMutation({
      mutationFn: ({ cid, nome }: { cid: string; nome: string }) => enviar<Carteira>("PUT", `/api/carteiras/${enc(cid)}`, { nome }),
      onSuccess: (d) => { naLista(d); qc.invalidateQueries({ queryKey: ["carteira", d.id] }); lista(); },
    }),
    apagar: useMutation({
      mutationFn: (cid: string) => enviar<{ ok: boolean }>("DELETE", `/api/carteiras/${enc(cid)}`),
      onSuccess: (_d, cid) => {
        qc.removeQueries({ queryKey: ["carteira", cid] });
        qc.setQueryData<Carteiras>(["carteiras"], (x) => x && { ...x, carteiras: x.carteiras.filter((c) => c.id !== cid) });
        lista();
      },
    }),
    por: useMutation({
      mutationFn: ({ cid, ticker }: { cid: string; ticker: string }) => enviar<Carteira>("POST", `/api/carteiras/${enc(cid)}/ativos`, { ticker }),
      onSuccess: guardar,
    }),
    tirar: useMutation({
      mutationFn: ({ cid, ticker }: { cid: string; ticker: string }) =>
        enviar<Carteira>("DELETE", `/api/carteiras/${enc(cid)}/ativos/${enc(ticker)}`),
      onSuccess: guardar,
    }),
  };
}

export const usePosEvento = (t: string) =>
  useQuery({ queryKey: ["pos-evento", t], queryFn: ({ signal }) => obter<PosEvento>(`/api/ativos/${enc(t)}/pos-evento`, { signal }), staleTime: 30 * MIN });

export const useLiquidez = (t: string) =>
  useQuery({ queryKey: ["liquidez", t], queryFn: ({ signal }) => obter<Liquidez>(`/api/ativos/${enc(t)}/liquidez`, { signal }), staleTime: 15 * MIN });

export const useMapaLiquidez = (t: string, p: Periodo) =>
  useQuery({
    queryKey: ["mapa-liquidez", t, p], staleTime: 5 * MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<MapaLiquidez>(`/api/ativos/${enc(t)}/liquidez/mapa?periodo=${p}`, { signal }),
  });

/** Regiões de liquidez (sessão 17): rápidas — vêm do perfil da janela. O estudo (10 anos) é outra consulta: falha isolada. */
export const useRegioesLiquidez = (t: string, meses: MesesRegiao, ligado = true) =>
  useQuery({
    queryKey: ["regioes-liquidez", t, meses], enabled: ligado, staleTime: 15 * MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<RegioesLiquidez>(`/api/ativos/${enc(t)}/regioes?meses=${meses}`, { signal }),
  });

export const useEstudoRegioes = (t: string, meses: MesesRegiao) =>
  useQuery({
    queryKey: ["regioes-estudo", t, meses], staleTime: 60 * MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<EstudoRegioes>(`/api/ativos/${enc(t)}/regioes/estudo?meses=${meses}`, { signal }),
  });

/** Topos e fundos iguais (sessão 18): de pé e tocados (rápido); o estudo de 10 anos é outra consulta (falha isolada). */
export const useIguais = (t: string, meses: MesesRegiao, ligado = true) =>
  useQuery({
    queryKey: ["iguais", t, meses], enabled: ligado, staleTime: 15 * MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<ToposFundosIguais>(`/api/ativos/${enc(t)}/iguais?meses=${meses}`, { signal }),
  });

export const useEstudoIguais = (t: string, meses: MesesRegiao) =>
  useQuery({
    queryKey: ["iguais-estudo", t, meses], staleTime: 60 * MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<EstudoIguais>(`/api/ativos/${enc(t)}/iguais/estudo?meses=${meses}`, { signal }),
  });

/** Livro de ofertas (cripto): nova foto a cada 30 s enquanto a aba está aberta — repetição automática = "fundo". */
export const useLivro = (t: string) =>
  useQuery<LivroOfertas>({
    queryKey: ["livro", t], staleTime: 20_000, retry: 1,
    refetchInterval: (q) => (q.state.data?.disponivel === false ? false : 30_000),  // ações: resposta fixa
    queryFn: ({ queryKey, signal }) => obter<LivroOfertas>(`/api/ativos/${enc(t)}/livro`, { signal }, repeticao(queryKey)),
  });

export const useRsi = (t: string, p: PeriodoRsi, c: ConfigRsi) =>
  useQuery({
    queryKey: ["rsi", t, p, c.n, c.sobrecompra, c.sobrevenda], staleTime: 15 * MIN, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<Rsi>(`/api/ativos/${enc(t)}/rsi?periodo=${p}&n=${c.n}&sobrecompra=${c.sobrecompra}&sobrevenda=${c.sobrevenda}`, { signal }),
  });

/** Contexto do período (sessões 35–36): rota própria; `limiar` null = escala automática. */
export const useContexto = (t: string, p: Periodo, limiar: number | null, ativo: boolean) =>
  useQuery({
    queryKey: ["contexto", t, p, limiar],
    queryFn: ({ signal }) => obter<ContextoPeriodo>(
      `/api/ativos/${enc(t)}/contexto?periodo=${p}${limiar != null ? `&limiar=${limiar}` : ""}`, { signal }),
    staleTime: 5 * MIN, enabled: ativo, placeholderData: keepPreviousData,
  });

export const usePadroes = (t: string, p: Periodo, ativo: boolean) =>
  useQuery({
    queryKey: ["padroes", t, p], queryFn: ({ signal }) => obter<Padroes>(`/api/ativos/${enc(t)}/padroes?periodo=${p}`, { signal }),
    staleTime: 5 * MIN, enabled: ativo,
  });

/** Movimentos parecidos (sessão 19): consulta própria (falha isolada da análise das figuras). */
export const useAnalogos = (t: string, p: Periodo, ativo: boolean) =>
  useQuery({
    queryKey: ["analogos", t, p], queryFn: ({ signal }) => obter<Analogos>(`/api/ativos/${enc(t)}/analogos?periodo=${p}`, { signal }),
    staleTime: 5 * MIN, enabled: ativo,
  });

/** Gestão de risco (sessão 21): só o histórico do ativo — capital e risco ficam no navegador. */
export const useGestaoRisco = (t: string) =>
  useQuery({ queryKey: ["gestao-risco", t], queryFn: ({ signal }) => obter<GestaoRisco>(`/api/ativos/${enc(t)}/gestao-risco`, { signal }), staleTime: 30 * MIN });

export const useRadar = () =>
  useQuery({ queryKey: ["radar"], queryFn: ({ signal }) => obter<Radar>("/api/mercado/radar", { signal }), staleTime: 15 * MIN });

export const useRadar13F = (p: Periodo) =>
  useQuery({
    queryKey: ["radar13f", p],
    queryFn: ({ queryKey, signal }) => obter<Radar13F>(`/api/mercado/radar-13f?periodo=${p}`, { signal }, repeticao(queryKey)),
    enabled: ["6m", "1a", "5a", "10a"].includes(p),
    refetchInterval: (q) => (q.state.data?.estado?.status === "rodando" ? 4000 : false),
  });

export const useBilhetes = () =>
  useQuery({ queryKey: ["bilhetes"], queryFn: ({ signal }) => obter<Bilhetes>("/api/bilhetes", { signal }), staleTime: MIN });

// ---------------------------------------------------------------- agenda (escrita)
/** Toda escrita leva X-Analise-App: o backend recusa pedidos sem ele (anti-CSRF). */
function enviar<T>(metodo: "POST" | "PUT" | "DELETE", caminho: string, corpo?: unknown): Promise<T> {
  return obter<T>(caminho, {
    method: metodo,
    headers: { "Content-Type": "application/json", "X-Analise-App": "1" },
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  });
}

export const useAgenda = () =>
  useQuery({
    queryKey: ["agenda"], queryFn: ({ queryKey, signal }) => obter<Agenda>("/api/agenda", { signal }, repeticao(queryKey)),
    // sessão 24: com uma análise rodando em segundo plano, confere a cada 2 s até ela terminar
    refetchInterval: (q) => (Object.keys(q.state.data?.executando ?? {}).length ? 2000 : 30_000),
  });

export function useMutacoesAgenda() {
  const qc = useQueryClient();
  const recarregar = () => {
    qc.invalidateQueries({ queryKey: ["agenda"] });
    qc.invalidateQueries({ queryKey: ["bilhetes"] });
  };
  return {
    criar: useMutation({ mutationFn: (a: AgendamentoEntrada) => enviar<Agendamento>("POST", "/api/agenda", a), onSuccess: recarregar }),
    alterar: useMutation({
      mutationFn: ({ id, dados }: { id: string; dados: Partial<AgendamentoEntrada> }) => enviar<Agendamento>("PUT", `/api/agenda/${enc(id)}`, dados),
      onSuccess: recarregar,
    }),
    excluir: useMutation({ mutationFn: (id: string) => enviar("DELETE", `/api/agenda/${enc(id)}`), onSuccess: recarregar }),
    executar: useMutation({ mutationFn: (id: string) => enviar<{ iniciado: boolean; id: string }>("POST", `/api/agenda/${enc(id)}/executar`), onSuccess: recarregar }),
    relatorio: useMutation({ mutationFn: (a: AgendarRelatorio) => enviar<Agendamento>("POST", "/api/agenda/carteira", a), onSuccess: recarregar }),
    windows: useMutation({ mutationFn: (instalar: boolean) => enviar("POST", "/api/agenda/windows", { instalar }), onSuccess: recarregar }),
  };
}

// ---------------------------------------------------------------- segurança
export const useFontesSeguranca = () =>
  useQuery({
    queryKey: ["seguranca"], staleTime: 5 * MIN,
    queryFn: ({ queryKey, signal }) => obter<FontesSeguranca>("/api/seguranca/fontes", { signal }, repeticao(queryKey)),
    refetchInterval: (q) => (q.state.data?.estado?.status === "rodando" ? 4000 : false),
  });

export function useMutacoesSeguranca() {
  const qc = useQueryClient();
  return {
    verificar: useMutation({ mutationFn: (alvo: string) => enviar<Verificacao>("POST", "/api/seguranca/verificar", { alvo }) }),
    reauditar: useMutation({
      mutationFn: () => enviar("POST", "/api/seguranca/auditar"),
      onSuccess: () => qc.invalidateQueries({ queryKey: ["seguranca"] }),
    }),
  };
}

export const useBilhete = (tipo: TipoBilhete, nome: string | null) =>
  useQuery({
    queryKey: ["bilhete", tipo, nome], queryFn: ({ signal }) => obter<Bilhete>(`/api/bilhetes/${tipo}/${enc(nome ?? "")}`, { signal }),
    enabled: !!nome,
  });

// ---------------------------------------------------------------- setups (sessão 05)
const consultaSetup = (escala: Escala, anos: number, custo: number | null) =>
  `escala=${escala}&anos=${anos}${custo === null ? "" : `&custo=${custo}`}`;

export const useCatalogoSetups = () =>
  useQuery({ queryKey: ["setups-catalogo"], queryFn: ({ signal }) => obter<CatalogoSetups>("/api/setups/catalogo", { signal }), staleTime: Infinity });

export const useSetups = (t: string, escala: Escala, anos: number, custo: number | null) =>
  useQuery({
    queryKey: ["setups", t, escala, anos, custo],
    queryFn: ({ signal }) => obter<Setups>(`/api/ativos/${enc(t)}/setups?${consultaSetup(escala, anos, custo)}`, { signal }),
    staleTime: 10 * MIN, placeholderData: keepPreviousData,
  });

export const useDetalheSetup = (t: string, chave: string | null, escala: Escala, anos: number, custo: number | null) => {
  const [id, lado] = (chave ?? ":").split(":");
  return useQuery({
    queryKey: ["setup", t, chave, escala, anos, custo],
    queryFn: ({ signal }) => obter<DetalheSetup>(`/api/ativos/${enc(t)}/setups/${enc(id)}?lado=${lado}&${consultaSetup(escala, anos, custo)}`, { signal }),
    enabled: !!chave, staleTime: 10 * MIN,
  });
};

export const useTestarSetup = (t: string) =>
  useMutation({ mutationFn: (p: PedidoTeste) => enviar<DetalheSetup>("POST", `/api/ativos/${enc(t)}/setups/testar`, p) });

export const useAnatomia = (t: string) =>
  useQuery({ queryKey: ["anatomia", t], queryFn: ({ signal }) => obter<Anatomia>(`/api/ativos/${enc(t)}/anatomia`, { signal }), staleTime: 30 * MIN });

// ---------------------------------------------------------------- configuração deste computador
export const useConfigLocal = () =>
  useQuery({ queryKey: ["config"], queryFn: ({ signal }) => obter<ConfigLocal>("/api/config", { signal }) });

/** Sessão 20: manda um e-mail de teste pela conta configurada (só o admin). */
export function useEmailTeste() {
  return useMutation({ mutationFn: () => enviar<{ ok: boolean }>("POST", "/api/config/email/teste") });
}

export function useGravarConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: PedidoConfig) => enviar<ConfigLocal>("PUT", "/api/config", p),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["config"] });
      qc.invalidateQueries({ queryKey: ["capital"] });
      qc.invalidateQueries({ queryKey: ["seguranca"] });
    },
  });
}

// ---------------------------------------------------------------- acesso (sessão 06)
export const useEstadoAuth = () =>
  useQuery({ queryKey: ["auth"], queryFn: ({ signal }) => obter<EstadoAuth>("/api/auth/estado", { signal }), retry: false, staleTime: 60_000 });

export const usePrivacidade = (ativo = true) =>
  useQuery({ queryKey: ["privacidade"], queryFn: ({ signal }) => obter<{ versao: string; markdown: string }>("/api/privacidade", { signal }),
    staleTime: Infinity, enabled: ativo });

/** Depois de entrar, sair ou mudar a conta: recarrega o estado e descarta o que era da sessão anterior. */
function useRecomecar() {
  const qc = useQueryClient();
  return () => {
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" && q.queryKey[0] !== "privacidade" });
    qc.invalidateQueries({ queryKey: ["auth"] });
  };
}

export function useAcesso() {
  const recomecar = useRecomecar();
  const qc = useQueryClient();
  const atualizarEu = (r: { usuario: Usuario }) => {
    qc.setQueryData<EstadoAuth>(["auth"], (e) => (e ? { ...e, usuario: r.usuario } : e));
    qc.invalidateQueries({ queryKey: ["auth"] });
  };
  return {
    entrar: useMutation({
      mutationFn: (p: { email: string; senha: string; codigo?: string }) => enviar<{ usuario: Usuario }>("POST", "/api/auth/login", p),
      onSuccess: recomecar,
    }),
    primeiroAcesso: useMutation({
      mutationFn: (p: { codigo: string; nome: string; email: string; senha: string }) =>
        enviar<{ usuario: Usuario }>("POST", "/api/auth/primeiro-acesso", p),
      onSuccess: recomecar,
    }),
    sair: useMutation({ mutationFn: () => enviar("POST", "/api/auth/sair"), onSettled: recomecar }),
    trocarSenha: useMutation({
      mutationFn: (p: { atual: string; nova: string }) => enviar<{ usuario: Usuario }>("PUT", "/api/conta/senha", p),
      onSuccess: atualizarEu,
    }),
    aceitarAviso: useMutation({ mutationFn: () => enviar<{ usuario: Usuario }>("POST", "/api/conta/aviso"), onSuccess: atualizarEu }),
    perfil: useMutation({ mutationFn: (nome: string) => enviar<{ usuario: Usuario }>("PUT", "/api/conta", { nome }), onSuccess: atualizarEu }),
    // LGPD (29/12/2026): o que ficou só neste navegador sai junto com a conta. Os ids das carteiras são lidos ANTES, porque
    // depois da exclusão a rota já não responde.
    excluirConta: useMutation({
      mutationFn: async (senha: string) => {
        const ids = (qc.getQueryData<Carteiras>(["carteiras"]) ?? (await obter<Carteiras>("/api/carteiras").catch(() => null)))
          ?.carteiras.map((c) => c.id) ?? [];
        await enviar("POST", "/api/conta/excluir", { senha });
        esquecerNoNavegador(ids);
      },
      onSuccess: recomecar,
    }),
    // sessão 40: o confirmar NÃO atualiza a conta sozinho — a tela mostra os códigos e só depois chama concluir()
    totpIniciar: useMutation({
      mutationFn: (senha?: string) =>
        enviar<{ segredo: string; uri: string; qr: string }>("POST", "/api/conta/totp/iniciar", senha ? { senha } : undefined),
    }),
    totpConfirmar: useMutation({
      mutationFn: (codigo: string) =>
        enviar<{ usuario: Usuario; codigos_recuperacao: string[] }>("POST", "/api/conta/totp/confirmar", { codigo }),
      onSuccess: () => qc.invalidateQueries({ queryKey: ["segundo-fator"] }),
    }),
    totpDesativar: useMutation({
      mutationFn: (senha: string) => enviar<{ usuario: Usuario }>("POST", "/api/conta/totp/desativar", { senha }),
      onSuccess: (r) => { atualizarEu(r); qc.invalidateQueries({ queryKey: ["segundo-fator"] }); },
    }),
    novosCodigos: useMutation({
      mutationFn: (p: { senha: string; codigo: string }) =>
        enviar<{ codigos_recuperacao: string[] }>("POST", "/api/conta/segundo-fator/codigos", p),
      onSuccess: () => qc.invalidateQueries({ queryKey: ["segundo-fator"] }),
    }),
    marcarGuia: useMutation({ mutationFn: () => enviar<{ usuario: Usuario }>("POST", "/api/conta/guia"), onSuccess: atualizarEu }),
    concluir: atualizarEu,
  };
}

export const useSegundoFator = () =>
  useQuery({ queryKey: ["segundo-fator"], queryFn: ({ signal }) => obter<SituacaoSegundoFator>("/api/conta/segundo-fator", { signal }) });

export const useMeusDados = (ativo: boolean) =>
  useQuery({ queryKey: ["meus-dados"], queryFn: ({ signal }) => obter<MeusDados>("/api/conta/dados", { signal }), enabled: ativo, staleTime: 0 });

// ---------------------------------------------------------------- administração
export const useUsuarios = () =>
  useQuery({ queryKey: ["admin-usuarios"], queryFn: ({ signal }) => obter<{ usuarios: Usuario[] }>("/api/admin/usuarios", { signal }) });

export const useAuditoria = (evento: string) =>
  useQuery({
    queryKey: ["admin-auditoria", evento],
    queryFn: ({ signal }) => obter<Auditoria>(`/api/admin/auditoria?limite=500${evento ? `&evento=${enc(evento)}` : ""}`, { signal }),
    placeholderData: keepPreviousData,
  });

export const useBackups = () =>
  useQuery({ queryKey: ["admin-backups"], queryFn: ({ signal }) => obter<Backups>("/api/admin/backups", { signal }) });

export const useVarredura = () =>
  useQuery({
    queryKey: ["admin-varredura"],
    queryFn: ({ queryKey, signal }) => obter<Varredura>("/api/admin/varredura", { signal }, repeticao(queryKey)),
    refetchInterval: (q) => (q.state.data?.estado.status === "rodando" ? 3000 : false),
  });

export function useAdmin() {
  const qc = useQueryClient();
  const recarregar = () => {
    qc.invalidateQueries({ queryKey: ["admin-usuarios"] });
    qc.invalidateQueries({ queryKey: ["admin-auditoria"] });
  };
  return {
    criar: useMutation({
      mutationFn: (p: { nome: string; email: string; papel: Papel }) =>
        enviar<{ usuario: Usuario; senha_provisoria: string }>("POST", "/api/admin/usuarios", p),
      onSuccess: recarregar,
    }),
    alterar: useMutation({
      mutationFn: ({ id, ...p }: { id: string; ativo?: boolean; papel?: Papel }) => enviar("PUT", `/api/admin/usuarios/${enc(id)}`, p),
      onSuccess: recarregar,
    }),
    redefinir: useMutation({
      mutationFn: (id: string) => enviar<{ usuario: Usuario; senha_provisoria: string }>("POST", `/api/admin/usuarios/${enc(id)}/senha`),
      onSuccess: recarregar,
    }),
    zerarFator: useMutation({
      mutationFn: (id: string) => enviar<{ havia: boolean }>("POST", `/api/admin/usuarios/${enc(id)}/segundo-fator/zerar`),
      onSuccess: recarregar,
    }),
    encerrar: useMutation({ mutationFn: (id: string) => enviar("DELETE", `/api/admin/usuarios/${enc(id)}/sessoes`), onSuccess: recarregar }),
    excluir: useMutation({ mutationFn: (id: string) => enviar("DELETE", `/api/admin/usuarios/${enc(id)}`), onSuccess: recarregar }),
    backup: useMutation({
      mutationFn: () => enviar<{ feito: boolean; nome?: string; motivo?: string }>("POST", "/api/admin/backups"),
      onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-backups"] }); qc.invalidateQueries({ queryKey: ["admin-auditoria"] }); },
    }),
    varrer: useMutation({
      mutationFn: () => enviar("POST", "/api/admin/varredura"),
      onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-varredura"] }),
    }),
  };
}

// ---------------------------------------------------------------- valor de mercado por setor
export const useValorMercado = (p: Periodo, tipo: TipoAtivo = "acoes") =>
  useQuery({
    queryKey: ["valor-mercado", p, tipo], queryFn: ({ signal }) => obter<ValorMercado>(`/api/mercado/valor?periodo=${p}&tipo=${tipo}`, { signal }),
    staleTime: 10 * MIN, placeholderData: keepPreviousData,
  });

export const useValorOutros = (p: Periodo, tipo: TipoAtivo, ligado = true) =>
  useQuery({
    queryKey: ["valor-outros", p, tipo], staleTime: 10 * MIN, enabled: ligado,
    queryFn: ({ signal }) => obter<ValorOutros>(`/api/mercado/valor/outros?periodo=${p}&tipo=${tipo}`, { signal }),
  });


/** Uso real (clique, tecla, rolagem) mantém a sessão viva — no máximo um aviso ao servidor a cada 4 min. */
let ultimoAviso = 0;
let ultimaAtividade = Date.now();
/** Quando foi o último uso REAL (clique, tecla, rolagem): o tempo de uso só conta minuto ativo. */
export const ultimaAtividadeEm = () => ultimaAtividade;
export function avisarAtividade(): void {
  const agora = Date.now();
  ultimaAtividade = agora;
  if (agora - ultimoAviso < 4 * MIN) return;
  ultimoAviso = agora;
  obter("/api/auth/eu").catch(() => { /* 401 já é tratado pelo evento de sessão */ });
}

// ---------------------------------------------------------------- relatório de condições da carteira (sessão 12)
export const useRelatorioCarteira = (cid: string, comparar: ComparaRelatorio, condicoes: string[], regras: string[]) =>
  useQuery({
    queryKey: ["relatorio-carteira", cid, comparar, condicoes, regras], staleTime: 10 * MIN, retry: 0,
    queryFn: ({ signal }) => {
      const p = new URLSearchParams({ comparar, condicoes: condicoes.join(",") });
      regras.forEach((r) => p.append("regra", r));
      return obter<RelatorioCarteira>(`/api/carteiras/${enc(cid)}/relatorio?${p}`, { signal });
    },
  });

// ---------------------------------------------------------------- cripto ao vivo (sessão 13): lido a cada 12 s
export const useCriptoLista = () =>
  useQuery({ queryKey: ["cripto-vivo"], queryFn: ({ queryKey, signal }) => obter<ListaCripto>("/api/mercado/cripto-vivo", { signal }, repeticao(queryKey)),
             refetchInterval: 12_000,
             placeholderData: keepPreviousData });
export const useCriptoPainel = (moeda: string) =>
  useQuery({ queryKey: ["cripto-vivo", moeda], queryFn: ({ queryKey, signal }) => obter<PainelCripto>(`/api/mercado/cripto-vivo/${enc(moeda)}`, { signal }, repeticao(queryKey)),
             refetchInterval: 12_000, placeholderData: keepPreviousData, retry: 1 });
/** Livro no tempo (sessão 18): o livro guardado em blocos de 5 min (+ o bloco aberto) — atualiza a cada 30 s (repetição = "fundo"). */
export const useLivroTempo = (moeda: string, periodo: PeriodoLivro) =>
  useQuery({ queryKey: ["livro-tempo", moeda, periodo], refetchInterval: 30_000, placeholderData: keepPreviousData,
             queryFn: ({ queryKey, signal }) => obter<LivroTempo>(`/api/mercado/cripto-vivo/${enc(moeda)}/livro-tempo?periodo=${periodo}`,
                                                                  { signal }, repeticao(queryKey)) });

/** Admin: guardar o livro desta moeda mesmo com a tela fechada (enquanto o app estiver aberto). */
export function useGuardarLivro(moeda: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ligado: boolean) => enviar<{ moeda: string; guardar_sempre: boolean }>("PUT", `/api/admin/cripto-vivo/${enc(moeda)}/guardar`, { ligado }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["livro-tempo", moeda] }),
  });
}

export const useCriptoEventos = (desde: number, ligado: boolean) =>
  useQuery({ queryKey: ["cripto-vivo-eventos", desde], enabled: ligado, refetchInterval: 12_000,
             queryFn: ({ queryKey, signal }) => obter<EventosCripto>(`/api/mercado/cripto-vivo/eventos?desde=${desde}`, { signal }, repeticao(queryKey)) });

// ---------------------------------------------------------------- tempo de uso (sessão 14) — só se a pessoa ligar
export const useUso = () =>
  useQuery({ queryKey: ["uso"], queryFn: ({ queryKey, signal }) => obter<UsoResumo>("/api/conta/uso", { signal }, repeticao(queryKey)),
             refetchInterval: 5 * MIN, staleTime: MIN });

/** Um minuto ativo. Vai como "fundo": o pulso NÃO mantém a sessão viva (quem mantém é o uso real). */
export function enviarPulso(area: string, segundos: number): Promise<void> {
  return obter<void>("/api/conta/uso/pulso", {
    method: "POST", headers: { "Content-Type": "application/json", "X-Analise-App": "1" }, body: JSON.stringify({ area, segundos }),
  }, true);
}

export function useMutacoesUso() {
  const qc = useQueryClient();
  const recarregar = () => qc.invalidateQueries({ queryKey: ["uso"] });
  return {
    definir: useMutation({ mutationFn: (c: UsoConfig) => enviar<UsoConfig>("PUT", "/api/conta/uso", c), onSuccess: recarregar }),
    apagar: useMutation({ mutationFn: () => enviar<{ apagados: number }>("DELETE", "/api/conta/uso"), onSuccess: recarregar }),
  };
}

// ---------------------------------------------------------------- alertas de média da carteira (sessão 16)
export const useAlertasCarteira = (cid: string) =>
  useQuery({ queryKey: ["alertas-carteira", cid],
             queryFn: ({ queryKey, signal }) => obter<AlertasCarteira>(`/api/carteiras/${enc(cid)}/alertas`, { signal }, repeticao(queryKey)),
             refetchInterval: 5 * MIN, staleTime: MIN, retry: 1 });

/** Avisos de todas as carteiras: o sino confere a cada minuto, como consulta automática (não segura a sessão). */
export const useAvisosMedia = () =>
  useQuery({ queryKey: ["avisos-media"], queryFn: ({ queryKey, signal }) => obter<AvisosMedia>("/api/alertas/disparos", { signal }, repeticao(queryKey)),
             refetchInterval: MIN, staleTime: 30_000 });

export function useMutacoesAlertas() {
  const qc = useQueryClient();
  const recarregar = () => { qc.invalidateQueries({ queryKey: ["alertas-carteira"] }); qc.invalidateQueries({ queryKey: ["avisos-media"] }); };
  return {
    criar: useMutation({
      mutationFn: ({ cid, ...p }: PedidoAlertaMedia & { cid: string }) => enviar<AlertasCarteira>("POST", `/api/carteiras/${enc(cid)}/alertas`, p),
      onSuccess: (d, v) => { qc.setQueryData(["alertas-carteira", v.cid], d); recarregar(); },
    }),
    /** sessão 27: preço-alvo ("avisar quando o ativo chegar a X") */
    criarPreco: useMutation({
      mutationFn: ({ cid, ...p }: PedidoAlertaPreco & { cid: string }) => enviar<AlertasCarteira>("POST", `/api/carteiras/${enc(cid)}/alertas/preco`, p),
      onSuccess: (d, v) => { qc.setQueryData(["alertas-carteira", v.cid], d); recarregar(); },
    }),
    /** sessão 36: medo × ganância ("avisar no medo extremo ou na ganância extrema") */
    criarMedo: useMutation({
      mutationFn: ({ cid, ...p }: PedidoAlertaMedo & { cid: string }) => enviar<AlertasCarteira>("POST", `/api/carteiras/${enc(cid)}/alertas/medo`, p),
      onSuccess: (d, v) => { qc.setQueryData(["alertas-carteira", v.cid], d); recarregar(); },
    }),
    alterar: useMutation({
      mutationFn: ({ id, ...p }: { id: string; ligado?: boolean; margem?: number; repetir?: boolean; lados?: LadosMedo }) =>
        enviar<RegraMedia>("PUT", `/api/alertas/${enc(id)}`, p),
      onSuccess: recarregar,
    }),
    apagar: useMutation({ mutationFn: (id: string) => enviar<{ ok: boolean }>("DELETE", `/api/alertas/${enc(id)}`), onSuccess: recarregar }),
    vistos: useMutation({
      mutationFn: (ate_id?: number) => enviar<{ marcados: number }>("POST", "/api/alertas/disparos/vistos", { ate_id: ate_id ?? null }),
      onSuccess: recarregar,
    }),
  };
}

// ---------------------------------------------------------------- alertas por e-mail: a escolha de cada pessoa (sessão 27)
export const useAlertasEmail = () =>
  useQuery({ queryKey: ["alertas-email"], queryFn: ({ signal }) => obter<AlertasEmail>("/api/conta/alertas-email", { signal }) });

export function useMutacoesAlertasEmail() {
  const qc = useQueryClient();
  const guardar = (d: AlertasEmail) => qc.setQueryData(["alertas-email"], d);
  return {
    definir: useMutation({
      mutationFn: (p: { ligado?: boolean; tipos?: CategoriaEmail[] }) => enviar<AlertasEmail>("PUT", "/api/conta/alertas-email", p),
      onSuccess: guardar, onError: () => qc.invalidateQueries({ queryKey: ["alertas-email"] }),
    }),
    codigo: useMutation({ mutationFn: () => enviar<AlertasEmail>("POST", "/api/conta/alertas-email/codigo"), onSuccess: guardar }),
    confirmar: useMutation({
      mutationFn: (codigo: string) => enviar<AlertasEmail>("POST", "/api/conta/alertas-email/confirmar", { codigo }), onSuccess: guardar,
    }),
  };
}

// ---------------------------------------------------------------- rastreador (sessão 23)
export const useAjudaRastreador = () =>
  useQuery({ queryKey: ["rastreador-ajuda"], queryFn: ({ signal }) => obter<AjudaRastreador>("/api/mercado/rastreador/ajuda", { signal }), staleTime: 60 * MIN });

export interface PedidoRastreador { formula: string; universo: UniversoRastreador; intervalo: IntervaloRastreador; carteira?: string | null }

/** Roda só quando a pessoa pede (botão): `pedido` null = nada ainda. */
export const useRastreador = (pedido: PedidoRastreador | null) =>
  useQuery({
    queryKey: ["rastreador", pedido], enabled: !!pedido, staleTime: 5 * MIN, retry: 0, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => {
      const p = pedido!;
      const q = new URLSearchParams({ formula: p.formula, universo: p.universo, intervalo: p.intervalo });
      if (p.carteira) q.set("carteira", p.carteira);
      return obter<ResultadoRastreador>(`/api/mercado/rastreador?${q}`, { signal });
    },
  });

// ---------------------------------------------------------------- tendência macro (sessão 23)
export const useTendenciaMacro = () =>
  useQuery({
    queryKey: ["tendencia-macro"], staleTime: 15 * MIN, refetchInterval: 30 * MIN,
    queryFn: ({ queryKey, signal }) => obter<TendenciaMacro>("/api/mercado/macro", { signal }, repeticao(queryKey)),
  });

// ---------------------------------------------------------------- mundo e inflação, mapa de relações (sessão 49)
export const useGeopolitica = () =>
  useQuery({ queryKey: ["geopolitica"], staleTime: 60 * MIN, queryFn: ({ signal }) => obter<Geopolitica>("/api/mercado/geopolitica", { signal }) });

export const useInflacao = () =>
  useQuery({ queryKey: ["inflacao"], staleTime: 60 * MIN, queryFn: ({ signal }) => obter<Inflacao>("/api/mercado/inflacao", { signal }) });

export const useRelacoes = (cid: string, periodo: PeriodoRelacoes) =>
  useQuery({
    queryKey: ["relacoes", cid, periodo], staleTime: 15 * MIN, retry: 0, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => obter<MapaRelacoes>(`/api/carteiras/${enc(cid)}/relacoes?periodo=${periodo}`, { signal }),
  });

// ---------------------------------------------------------------- rastreadores salvos e avisos (sessão 23)
export const useRastreadoresSalvos = () =>
  useQuery({ queryKey: ["rastreadores"], queryFn: ({ signal }) => obter<RastreadoresSalvos>("/api/rastreadores", { signal }), staleTime: MIN });

export const useAvisosRastreador = () =>
  useQuery({ queryKey: ["avisos-rastreador"], queryFn: ({ queryKey, signal }) => obter<AvisosRastreador>("/api/rastreadores/avisos", { signal }, repeticao(queryKey)),
             refetchInterval: MIN, staleTime: 30_000 });

export interface PedidoSalvarRastreador extends PedidoRastreador { nome: string; avisar: boolean }

export function useMutacoesRastreadores() {
  const qc = useQueryClient();
  const recarregar = () => { qc.invalidateQueries({ queryKey: ["rastreadores"] }); qc.invalidateQueries({ queryKey: ["avisos-rastreador"] }); };
  return {
    criar: useMutation({ mutationFn: (p: PedidoSalvarRastreador) => enviar<RastreadorSalvo>("POST", "/api/rastreadores", p), onSuccess: recarregar }),
    alterar: useMutation({
      mutationFn: ({ id, ...p }: { id: string; avisar?: boolean; nome?: string }) => enviar<RastreadorSalvo>("PUT", `/api/rastreadores/${enc(id)}`, p),
      onSuccess: recarregar,
    }),
    apagar: useMutation({ mutationFn: (id: string) => enviar<void>("DELETE", `/api/rastreadores/${enc(id)}`), onSuccess: recarregar }),
    vistos: useMutation({ mutationFn: () => enviar<{ marcados: number }>("POST", "/api/rastreadores/avisos/vistos"), onSuccess: recarregar }),
  };
}
