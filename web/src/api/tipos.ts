// Contrato da API (espelha analisegrafica/api/servicos.py). Campos numéricos podem vir
// null quando a fonte não tem o dado — a interface mostra "—", nunca inventa.
import { tt } from "../util/idioma";

export type Periodo = "10a" | "5a" | "1a" | "6m" | "1m" | "1s" | "1d";
export const PERIODOS: Periodo[] = ["10a", "5a", "1a", "6m", "1m", "1s", "1d"];
export const PERIODOS_GRAFICO: Periodo[] = ["1d", "1s", "1m", "6m", "1a", "5a", "10a"];
export const ROTULO: Record<Periodo, string> = {
  "10a": tt("10 anos"), "5a": tt("5 anos"), "1a": tt("1 ano"), "6m": tt("6 meses"), "1m": tt("1 mês"), "1s": tt("1 semana"),
  "1d": tt("1 dia"),
};

export type Classe = "acao" | "etf" | "cripto" | "indice" | "cambio";

export interface Resumo {
  ticker: string; classe: Classe; nome: string; moeda: string; setor: string; industria: string; bolsa: string;
  preco: number; variacao_pct: number | null; cotacao_em: string | null; ultimo_fechamento: string;
  benchmark: string; historico_desde: string;
}

// ---------------------------------------------------------------- capital
export interface FluxoPeriodo {
  periodo: Periodo; rotulo: string; disponivel?: boolean; inicio?: string; fim?: string; pregoes?: number;
  completo?: boolean; saldo?: number | null; financeiro?: number | null; saldo_pct?: number | null;
  variacao_preco?: number | null; fonte?: string; leitura?: string; etfs?: string[];
}
export interface Episodio { inicio: string; duracao_min: number; tipo: string; lado: string; financeiro: number; janela: string }
export interface GrandesPeriodo { n: number; compra: number; venda: number; saldo: number; maiores: Episodio[] }
export interface Movimento13F {
  gestor: string; pessoa: string; acoes_antes: number; acoes_agora: number; variacao_acoes: number;
  status: "novo" | "zerou" | "aumentou" | "reduziu"; financeiro: number | null;
}
export interface Periodo13F {
  de: string; ate: string; gestores_comparaveis: number; acoes_antes: number; acoes_agora: number;
  variacao_pct: number | null; detentores_antes: number; detentores_agora: number;
  financeiro_liquido: number | null; movimentos: Movimento13F[]; fator_desdobramento: number;
}
export interface EstadoSEC {
  status: "parado" | "rodando" | "pronto" | "erro"; feitos: number; total: number; erro: string | null;
  identificado: boolean;
}
export interface Institucional {
  tipo: "13f" | "etfs" | "nenhum"; disponivel?: boolean; nota?: string; estado?: EstadoSEC;
  trimestre_atual?: string; n_gestores?: number; periodos?: Partial<Record<Periodo, Periodo13F>>;
  etfs?: string[]; por_periodo?: FluxoPeriodo[];
}
export interface Capital {
  ticker: string; classe: Classe; por_periodo: FluxoPeriodo[];
  grandes_negocios: Partial<Record<Periodo, GrandesPeriodo>>; institucional: Institucional;
  avisos: string[]; metodo: string;
}

// ---------------------------------------------------------------- risco
export interface Metricas {
  periodo: Periodo; disponivel: boolean; motivo?: string; inicio?: string; fim?: string; n_retornos?: number;
  amostra_pequena?: boolean; historico_completo?: boolean; retorno_total?: number | null;
  retorno_anualizado?: number | null; volatilidade?: number | null; sharpe?: number | null;
  sortino?: number | null; calmar?: number | null; var95?: number | null; cvar95?: number | null;
  beta?: number | null; correlacao?: number | null; omega?: number | null; ulcer?: number | null;
  information_ratio?: number | null; drawdown_max?: number | null; drawdown_pico?: string;
  drawdown_fundo?: string; drawdown_atual?: number | null; melhor_dia?: number | null; pior_dia?: number | null;
  pct_dias_positivos?: number | null; taxa_livre?: number | null; leitura?: string;
}
export interface Comparativo {
  ticker: string; nome: string;
  periodos: Partial<Record<Periodo, Pick<Metricas, "retorno_total" | "retorno_anualizado" | "volatilidade" | "sharpe" | "drawdown_max" | "historico_completo">>>;
}
export interface Ponto { data: string; valor: number | null }
export interface Risco {
  ticker: string; benchmark: string; metricas: Metricas[]; comparativos: Comparativo[];
  drawdown: { periodo: Periodo; serie: Ponto[] }; nota: string;
}

// ---------------------------------------------------------------- medo
export interface ComponenteMedo {
  chave: string; nome: string; grupo: "ativo" | "mercado"; pontuacao: number; valor: string; leitura: string; escala: string;
}
/** Sessão 36: o medo × ganância de cada FECHAMENTO (componentes com série) — o da carteira e do alerta. */
export interface LeituraMedo {
  valor: number | null; faixa: string; extremo: "medo" | "ganancia" | null; data?: string;
  variacao_1?: number | null; variacao_5?: number | null; pregoes_na_faixa?: number; motivo?: string;
}
export interface MedoCarteira { ativos: Record<string, LeituraMedo>; faixas: { ate: number; nome: string }[]; nota: string }
/** Sessão 38: o que aconteceu DEPOIS das entradas nos extremos × um dia qualquer (retornos em %; subiu em fração;
 *  `ResumoRetorno` é o mesmo do estudo do Rastreador). */
export interface CelulaEstudoMedo {
  lado: "medo" | "ganancia"; horizonte: number; n: number; n_antes_do_limite: number; n_base: number;
  casos: ResumoRetorno | null; base: ResumoRetorno | null; p: number | null; q: number | null;
  metades: (number | null)[] | null; estavel: boolean | null; diferenca?: number;
  veredito: "diferenca" | "sem_vantagem" | "poucos_casos"; sentido?: "mais" | "menos";
}
export interface CasoEstudoMedo { data: string; ticker: string; lado: "medo" | "ganancia"; valor: number; [r: string]: string | number | null }
export interface EstudoMedo {
  ticker?: string; horizontes: number[]; celulas: CelulaEstudoMedo[]; casos: CasoEstudoMedo[]; n_ativos: number;
  n_entradas: number; n_min: number; max_por_semana: number | null; de: string | null; ate: string | null;
  fora?: string[]; nota: string;
}
export interface Medo {
  ticker: string; diario?: LeituraMedo;
  indice: { valor: number | null; faixa: string; n_componentes: number; por_grupo?: { ativo: number | null; mercado: number | null } };
  componentes: ComponenteMedo[]; historico: Ponto[]; faixas: { ate: number; nome: string }[]; avisos: string[]; nota: string;
}

// ---------------------------------------------------------------- eventos
export interface Evento {
  data: string; data_br: string; hora: string | null; titulo: string; detalhe: string; dias_restantes: number;
  tipo: string; escopo: "ativo" | "mercado"; importancia: "alta" | "media" | "baixa"; fonte: string; estimado: boolean;
}
export interface Eventos { ticker: string; janela_dias: number; hoje: string; eventos: Evento[]; avisos: string[] }

// ---------------------------------------------------------------- gráfico e padrões
export interface Vela { time: number; open: number; high: number; low: number; close: number }
export type Intervalo = "1m" | "5m" | "15m" | "60m" | "1d" | "1wk" | "1mo";
export type Janela = Periodo | "tudo";
export interface Grafico {
  ticker: string; periodo: Periodo | null; intervalo: string; intraday: boolean; velas: Vela[]; completo?: boolean; alcance?: string;
  volume: { time: number; value: number; sobe: boolean }[]; medias: Record<string, { time: number; value: number }[]>;
  fuso: string | null;
}
export interface PontoLinha { time: number; value: number }
/** Outro ativo sobre o gráfico + se os RETORNOS andam juntos (GET /comparar). */
export interface Comparacao {
  ticker: string; com: string; nome_com: string; classe_com: string; periodo: Periodo;
  linha: PontoLinha[]; razao: PontoLinha[]; movel: PontoLinha[];
  disponivel: boolean; n: number; motivo?: string;
  pearson?: number; pearson_ic95?: [number, number]; p_valor?: number; spearman?: number; beta?: number | null;
  mesma_direcao?: number; mesma_direcao_acaso?: number; metades?: number[]; estavel?: boolean; faixa?: string;
  leitura?: string; retorno_a?: number; retorno_b?: number; janela_movel?: number;
}
// ---------------------------------------------------------------- squeeze (sessão 09)
export interface ComponenteSqueeze { nome: string; valor: string; pontos: number | null; peso: number; explica: string }
export interface LadoSqueeze {
  indice: number | null; nivel: "baixa" | "moderada" | "alta" | null; componentes: ComponenteSqueeze[]; leitura: string; cobertura: string;
}
export interface Squeeze {
  ticker: string; tipo: "acao" | "cripto"; short: LadoSqueeze; long: LadoSqueeze; avisos: string[]; nota: string;
  ultimo_fechamento: string; dados: { posicao_data?: string | null; fonte_posicao?: string; par?: string; fonte?: string };
}

// ---------------------------------------------------------------- SOPR (sessão 09)
export interface LeituraSopr {
  serie: "sopr" | "sth" | "lth"; valor: number; media7: number; lado: "acima" | "abaixo"; data: string;
  ultimo_cruzamento: { data: string; tipo: "acima" | "abaixo" } | null; dias_do_lado: number | null;
}
export interface Sopr {
  series: Partial<Record<"sopr" | "sth" | "lth", PontoLinha[]>>; preco: PontoLinha[]; leituras: LeituraSopr[];
  estudo: { base: Record<string, { p_sobe: number; media: number; n: number }>; sinais: SinalRsi[]; custo: number; testes: number; inicio: string } | null;
  ultimo_dado: string; fonte: string; avisos: string[];
}

// ---------------------------------------------------------------- tipos de ativo e carteira (sessão 09)
export type TipoAtivo = "acoes" | "criptos" | "reits" | "etfs" | "renda_fixa" | "b3" | "moedas";
// (sessão 37) os nomes são as chaves do dicionário de idioma: a tela mostra com t(nome) — ver util/idioma_en.ts
export const TIPOS_ATIVO: { id: TipoAtivo; nome: string }[] = [
  { id: "acoes", nome: "Ações" }, { id: "criptos", nome: "Criptos" }, { id: "reits", nome: "REITs" },
  { id: "etfs", nome: "ETFs" }, { id: "renda_fixa", nome: "Renda fixa" }, { id: "b3", nome: "Brasil (B3)" },
  { id: "moedas", nome: "Moedas" },
];
/** Sessões 29–30: a B3 (fase 2) e as moedas (câmbio não tem valor de mercado) ficam fora do Valor de mercado. */
export type TipoValor = Exclude<TipoAtivo, "b3" | "moedas">;
export const TIPOS_VALOR = TIPOS_ATIVO.filter((t): t is { id: TipoValor; nome: string } => t.id !== "b3" && t.id !== "moedas");
/** B3: ação, FII, ETF ou BDR (só para mostrar). */
export type SubtipoB3 = "ação" | "FII" | "ETF" | "BDR";
export interface Cotacao { preco?: number; dia?: number; semana?: number | null; mes?: number | null; ano?: number | null; data?: string; serie?: number[] }
export interface ItemCategoria extends Cotacao { ticker: string; nome: string; valor_mercado?: number; subtipo?: SubtipoB3 }
export interface Categoria { tipo: TipoAtivo; nome: string; fonte: string; itens: ItemCategoria[] }
export interface ResultadoBusca { ticker: string; nome: string; tipo: TipoAtivo; bolsa: string; subtipo?: SubtipoB3 }
export interface ItemCarteira extends Cotacao { ticker: string; nome: string; tipo: TipoAtivo; criado_em: string }
export interface CarteiraResumo { id: string; nome: string; criado_em: string; tickers: string[] }
export interface Carteiras { carteiras: CarteiraResumo[]; max_carteiras: number; max_ativos: number }
export interface Carteira { id: string; nome: string; criado_em: string; itens: ItemCarteira[]; maximo: number }

// ---------------------------------------------------------------- depois do evento (sessão 08)
export interface FatorPosEvento { fator: string; texto: string; peso: "alto" | "medio" | "baixo"; link?: string }
export interface ReacaoEvento {
  dia: string; ret_dia: number; gap: number; intradia: number; ret_mercado: number | null; anormal: number | null;
  sar: number | null; p_empirico: number | null; volume_x: number | null; beta_mercado: number | null;
  parte_mercado: number | null; parte_setor: number | null; car: number | null; maior_desde: string | null;
}
export interface EventoPassado extends Omit<Evento, "dias_restantes"> {
  dias_desde: number; momento: string | null; resultado: Record<string, number | string | null> | null;
  pregao_reacao: string | null; time: number | null; reacao: ReacaoEvento | null;
  tipico: { n: number; mediana_abs_ret: number; fracao_alta: number; percentil_atual: number | null;
    lista: { dia: string; ret_dia: number; anormal: number | null }[] } | null;
  resumo: { o_que_aconteceu: string[]; o_que_interfere: FatorPosEvento[] };
  noticias: { data: string; titulo: string; fonte: string; link: string }[];
}
export interface PosEvento {
  ticker: string; hoje: string; janela_dias: number; eventos: EventoPassado[]; avisos: string[];
  referencia: string; setor_etf: string | null;
}

// ---------------------------------------------------------------- liquidez (sessão 08)
export interface MedidasLiquidez {
  periodo: Periodo; rotulo: string; historico_completo: boolean; n_pregoes: number; dias_sem_volume: number;
  volume_medio: number | null; financeiro_medio: number | null; financeiro_mediano: number | null;
  impacto_amihud: number | null; capacidade_10pct: number | null; giro_diario_pct: number | null;
  spread: number | null; spread_max: number | null; spread_mensuravel: boolean | null; spread_fonte: string | null;
  spread_motivo: string | null; variacao_vs_anterior: number | null; percentil_historico: number | null;
  percentil_impacto: number | null;
}
export interface Liquidez {
  ticker: string; classe: string; volume_em_dolar: boolean; acoes_circulacao: number | null; ultimo_fechamento: string;
  periodos: MedidasLiquidez[];
  historico: { time: number; financeiro: number | null; impacto: number | null; spread: number | null }[];
  spread_recente: { spread: number; spread_max: number; mensuravel: boolean; pares: number; inicio: string; fim: string } | null;
  nota: string;
}
export interface MapaLiquidez {
  ticker: string; periodo: Periodo; intervalo: string; intraday: boolean; ultimo: number; bordas: number[];
  colunas: { inicio: number; fim: number; volumes: number[] }[]; perfil: number[]; poc: number; vah: number; val: number;
  fracao_valor: number; total: number; max_celula: number;
}
// ---------------------------------------------------------------- regiões de liquidez (sessão 17)
export type MesesRegiao = 3 | 6 | 12;
export interface ZonaLiquidez {
  tipo: "regiao" | "vazio"; de: number; ate: number; pico: number | null; volume_pct: number; forca: number | null;
  lado: "acima" | "abaixo" | "dentro"; distancia: number;
}
export interface RegioesLiquidez {
  ticker: string; meses: MesesRegiao; janela_barras: number; volume_em_dolar: boolean; inicio: string; fim: string; inicio_ts: number;
  bordas: number[]; perfil: number[]; poc: number; vah: number; val: number; total: number; zonas: ZonaLiquidez[]; preco: number; nota: string;
}
export type VereditoRegiao = "vantagem" | "sem_vantagem" | "poucos";
export interface TesteRegiao {
  tipo: "regiao" | "vazio"; direcao: "de_cima" | "de_baixo"; nome: string; leitura: string; esperado: 1 | -1;
  n: number; reagiu: number; p_reagiu: number | null; ic: [number | null, number | null]; p_base: number | null; diferenca: number | null;
  p_valor: number | null; q: number | null; metades: (number | null)[]; estavel: boolean; indefinidos: number;
  veredito: VereditoRegiao; motivo: string;
}
export interface EstudoRegioes {
  ticker: string; meses: MesesRegiao; testes: TesteRegiao[]; base: Record<"de_cima" | "de_baixo", { p_reagiu: number | null; n: number }>;
  k_atr: number; horizonte: number; janela_barras: number; inicio: string | null; fim: string | null; n_testes: number; observacao: string;
}
// Topos e fundos iguais (sessão 18): regiões CANDIDATAS de stops — onde as ordens estão de fato não é público
export type TipoIguais = "topos" | "fundos";
export interface PivoIgual { data: string; ts: number; preco: number }
export interface NivelIgual {
  tipo: TipoIguais; nivel: number; de: number; ate: number; n_pivos: number; pivos: PivoIgual[]; formado_em: string; tolerancia: number;
  distancia?: number; lado?: "acima" | "abaixo";
  tocado_em?: string; tocado_ts?: number; desfecho?: "reagiu" | "atravessou" | "em_aberto" | "sem_desfecho";
}
export interface ToposFundosIguais {
  ticker: string; meses: MesesRegiao; janela_barras: number; fim: string; preco: number; atr: number | null;
  de_pe: NivelIgual[]; tocados: NivelIgual[]; pivo_k: number; tol_atr: number; nota: string;
}
export interface TesteIguais {
  tipo: TipoIguais; referencia: "qualquer" | "isolado"; nome: string; chegada: string;
  n: number; reagiu: number; p_reagiu: number | null; ic: [number | null, number | null]; p_base: number | null; n_base: number;
  diferenca: number | null; p_valor: number | null; q: number | null; metades: (number | null)[]; estavel: boolean; indefinidos: number;
  veredito: VereditoRegiao; motivo: string;
}
export interface EstudoIguais {
  ticker: string; meses: MesesRegiao; testes: TesteIguais[];
  referencias: Record<string, { p_reagiu: number | null; n: number; nome: string }>;
  k_atr: number; horizonte: number; janela_barras: number; pivo_k: number; tol_atr: number; min_sep: number;
  inicio: string | null; fim: string | null; n_testes: number; observacao: string;
}
export interface PontoProfundidade { preco: number; acumulado_usd: number }
export interface LivroOfertas {
  ticker: string; disponivel: boolean; motivo?: string; fonte?: string; par?: string; cotacao?: string; hora?: string;
  falhas?: string[]; meio?: number; melhor_compra?: number; melhor_venda?: number; spread_bps?: number;
  profundidade?: { faixa_pct: number; compra_usd: number; venda_usd: number; desequilibrio: number | null }[];
  curvas?: { compra: PontoProfundidade[]; venda: PontoProfundidade[] };
  paredes?: { lado: "compra" | "venda"; preco: number; usd: number; distancia_pct: number }[];
  niveis?: { compra: number; venda: number };
  mapa?: { faixa_pct: number; n_faixas: number; fotos: { time: number; meio: number; usd: number[] }[] };
}

// ---------------------------------------------------------------- RSI (sessão 08)
export type PeriodoRsi = "6m" | "1a" | "5a" | "10a";
export const PERIODOS_RSI: PeriodoRsi[] = ["6m", "1a", "5a", "10a"];
export interface ConfigRsi { n: number; sobrecompra: number; sobrevenda: number }
export interface PresetRsi extends ConfigRsi { id: string; nome: string; descricao: string }
export type SinalRsiId = "entrou_sobrevenda" | "saiu_sobrevenda" | "entrou_sobrecompra" | "saiu_sobrecompra"
  | "divergencia_alta" | "divergencia_baixa";
export interface SinalRsi {
  sinal: SinalRsiId; nome: string; direcao_esperada: "alta" | "baixa"; horizonte: number; n: number;
  p_sobe: number | null; ic: [number | null, number | null]; media: number | null; mediana: number | null;
  excesso: number | null; p_valor: number | null; p_valor_media: number | null; q: number | null; estavel: boolean;
  metades: (number | null)[]; ganho_liquido: number | null; veredito: "vantagem" | "sem_vantagem" | "poucos"; motivo: string;
}
export interface CruzamentoRsi { data: string; tipo: SinalRsiId; rsi: number; time: number }
export interface DivergenciaRsi {
  tipo: "alta" | "baixa"; data_1: string; data_2: string; confirmada_em: string; preco_1: number; preco_2: number;
  rsi_1: number; rsi_2: number; time_1: number; time_2: number; time_confirmada: number;
}
export interface Rsi {
  ticker: string; periodo: PeriodoRsi; config: ConfigRsi; presets: PresetRsi[]; ultimo_fechamento: string;
  historico: { inicio: string; barras: number }; velas: Vela[]; rsi: PontoLinha[]; cruzamentos: CruzamentoRsi[];
  divergencias: DivergenciaRsi[]; custo: number;
  atual: {
    valor: number; zona: "sobrecompra" | "sobrevenda" | "neutro"; barras_na_zona: number; tendencia: string; data: string;
    ultimo_cruzamento: { data: string; tipo: SinalRsiId; rsi: number } | null; leitura: string;
  } | null;
  estudo: { base: Record<string, { p_sobe: number; media: number; n: number }>; sinais: SinalRsi[]; custo: number; testes: number; observacao: string };
}
export interface PontoTempo { tempo: number; preco: number }
export interface Estatistica {
  disponivel: boolean; texto: string; taxa_base_sobe: number; n?: number; sobe?: number; desce?: number;
  nao_resolvidos?: number; p_sobe?: number; p_desce?: number; ic95_sobe?: [number, number]; ic95_desce?: [number, number];
  p_valor?: number; q_valor?: number; estavel?: boolean; vantagem?: boolean; metades_p_sobe?: (number | null)[];
  /** sessão 19: as referências — de qual ativo e de quando veio cada caso da figura (o mais recente primeiro) */
  casos?: { ticker: string; data: string; resultado: "subiu" | "desceu" | "nenhum" }[];
}
export interface Figura {
  tipo: string; nome: string; vies_classico: "alta" | "baixa" | "neutro"; detectado_em: string; detectado_tempo: number;
  status: { estado: "em_formacao" | "rompido_cima" | "rompido_baixo"; texto: string; nivel_cima?: number | null; nivel_baixo?: number | null };
  linhas: { nome: string; de: PontoTempo; ate: PontoTempo }[];
  pivos: { tempo: number; preco: number; tipo: "H" | "L"; ordem: number; data: string }[];
  apice_barras: number | null; volume_variacao: number | null; altura: number; atr: number;
  alvo_classico: { cima: number; baixo: number } | null; construcao: string[];
  barreira: { cima: number; baixo: number }; estatistica: Estatistica;
}
// Contexto do período (sessão 35): a figura GRANDE que atravessa o período, inclusive a que começou antes dele.
// Leitura em retrospecto, sem proporção histórica (figuras desse tamanho são poucas para medir).
// Sessão 36: rota própria (/contexto), escala à mão e a proporção medida NESTA escala (barreira e horizonte escalados).
export interface FiguraContexto extends Omit<Figura, "barreira"> {
  comecou_antes: boolean; inicio: string; reconhecivel_em: string; reconhecivel_tempo: number; resumo: string[];
}
export interface ContextoPeriodo {
  disponivel: boolean; motivo?: string; figuras?: FiguraContexto[]; omitidas?: number;
  limiar_atr?: number; limiar_auto?: number; automatico?: boolean; limiares?: number[];
  pivos_no_periodo?: number; barras_antes?: number; barras_periodo?: number; inicio_periodo?: string; inicio_tempo?: number;
  metodo?: { limiar_zigzag_atr: number; barreira_atr: number; horizonte_barras: number };
  calibracao?: { taxa_base_sobe: number | null; n_base: number | null; n_series: number | null };
  escala_calibracao?: string; universo?: string; nota?: string;
}
export interface Padroes {
  disponivel: boolean; motivo?: string; figuras: Figura[];
  estrutura: { pivos: { tempo: number; preco: number; tipo: "H" | "L"; rotulo: string; data: string }[]; veredito: string };
  calibracao: { taxa_base_sobe: number | null; n_base: number | null; n_series: number | null };
  metodo: { limiar_zigzag_atr: number; barreira_atr: number; horizonte_barras: number };
  escala: string; universo: string; aviso_escala?: string;
}

// Movimentos parecidos (sessão 19): outros ativos (e o passado do próprio) que já fizeram o mesmo movimento
export interface CasoParecido {
  ticker: string; inicio: string; fim: string; depois: string; inicio_ts: number; fim_ts: number; depois_ts: number;
  distancia: number; desfecho: "subiu" | "desceu" | "nenhum" | "em_aberto"; retorno_depois: number; barras_depois: number;
  caminho: number[]; proprio: boolean;
}
export interface Analogos {
  ticker: string; periodo: Periodo; escala: "diario" | "semanal" | "intraday"; escala_nome: string; janela: number; horizonte: number;
  barreira_atr: number; inicio: string; fim: string; caminho: number[]; universo: string[]; n_ativos: number; n_janelas: number;
  n: number; subiu: number; desceu: number; nenhum: number; p_sobe: number | null; ic95_sobe: [number | null, number | null];
  taxa_base_sobe: number; p_valor: number | null; veredito: "vantagem" | "sem_vantagem" | "poucos"; motivo: string;
  validacao: { n: number; auc: number | null; p_auc?: number | null; brier: number | null; brier_base: number | null; taxa_real?: number };
  casos: CasoParecido[]; nota: string;
}

// Gestão de risco da operação (sessão 21): o histórico do ativo; a calculadora roda no navegador
export interface AlvoStop { n: number; alvo: number; stop: number; nenhum: number; expectativa_r: number; pregoes_mediana: number | null }
export interface LadoRisco { toque: Record<string, Record<string, number>>; alvos: Record<string, Record<string, AlvoStop>> }
export interface GestaoRisco {
  ticker: string; cripto: boolean; cambio?: boolean; inicio: string; fim: string; preco: number; atr: number; atr_pct: number;
  vol_diaria: number | null; volume_dia_mediana: number | null; pregoes: number;
  gaps: { n: number; p50?: number; p90?: number; p99?: number; maior_baixa?: number; maior_alta?: number;
          pulou_stop?: Record<string, Record<"compra" | "venda", number>> };
  lados: Record<"compra" | "venda", LadoRisco>; stops_atr: number[]; alvos_r: number[]; dias_toque: number[]; horizonte: number; nota: string;
}

// ---------------------------------------------------------------- mercado e bilhetes
export interface RadarLinha { ticker: string; nome: string; grupo: string; por_periodo: Partial<Record<Periodo, FluxoPeriodo>> }
export interface Radar { ativos: RadarLinha[]; periodos: Periodo[]; nota: string }
export interface Linha13F { ticker: string; nome: string; fluxo: number; acoes_antes: number; acoes_agora: number; n_gestores: number }
export interface Radar13F {
  disponivel: boolean; motivo?: string; periodo?: Periodo; de?: string; ate?: string; gestores_comparaveis?: number;
  entradas?: Linha13F[]; saidas?: Linha13F[]; estado: EstadoSEC; gestores: { cik: string; nome: string; pessoa: string }[];
}
export type TipoBilhete = "sessoes" | "pregao" | "analise" | "carteiras";
export interface BilheteItem { nome: string; titulo: string; data: string; modificado: string }
export type Bilhetes = Record<TipoBilhete, BilheteItem[]>;
export interface Bilhete { tipo: TipoBilhete; nome: string; markdown: string }

// ---------------------------------------------------------------- segurança (verificador de sites)
export type StatusFerramenta = "ok" | "alerta" | "perigo" | "informativo" | "indisponivel" | "manual";
export interface ItemFerramenta { ferramenta: string; status: StatusFerramenta; resumo: string; link: string; detalhes: Record<string, unknown> }
export interface Verificacao {
  alvo: string; dominio?: string; verificado_em?: string; ferramentas: ItemFerramenta[];
  veredito: { status: "ok" | "alerta" | "perigo" | "indisponivel"; texto: string };
}
export interface FontesSeguranca {
  estado: { status: "parado" | "rodando" | "pronto"; feitos: number; total: number; concluida_em?: string };
  fontes: (Partial<Verificacao> & { host: string; uso: string })[];
  chaves: { virustotal: boolean; safe_browsing: boolean };
  proprio: { nota: string; presentes: string[]; ausentes: string[]; nota_texto: string };
}

// ---------------------------------------------------------------- agenda da análise gráfica
export type Frequencia = "diaria" | "semanal" | "mensal";
export interface AgendamentoEntrada {
  nome?: string; ativos: string[]; periodos: Periodo[]; frequencia: Frequencia; hora: string;
  dia_semana?: number; dia_mes?: number; so_dias_uteis?: boolean; ativo?: boolean;
  /** sessão 20: também enviar por e-mail (conta configurada neste computador) */
  email?: boolean;
}
export interface ResultadoExecucao {
  quando: string; ok: boolean; arquivos: string[]; resumo: string[]; erros: string[];
  email?: { enviado: boolean; quando?: string; relatorios?: number; erro?: string };
}
export interface Agendamento extends AgendamentoEntrada {
  /** sessão 12: relatório de condições de uma carteira (ativos/periodos vêm vazios) */
  tipo?: "carteira"; carteira_id?: string; carteira_nome?: string;
  id: string; descricao: string; criado_em: string; proxima_execucao: string; ultima_execucao: string | null;
  ultimo_resultado: ResultadoExecucao | null;
}
export interface EstadoWindows {
  disponivel: boolean; instalado: boolean; estado?: string; ultima?: string | null; proxima?: string | null;
  resultado?: number; erro?: string;
}
export interface Agenda {
  agendamentos: Agendamento[]; relogio: { rodando: boolean; ultima_volta: string | null }; windows: EstadoWindows; fuso: string;
  /** sessão 24: análises "Executar agora" em andamento (id → desde) e a falha da última, se houve */
  executando?: Record<string, { desde: string }>; falhas_execucao?: Record<string, string>;
}

// ---------------------------------------------------------------- setups (backtest, sessão 05)
export type Escala = "diario" | "semanal";
export type Lado = "compra" | "venda";
export type VereditoSetup = "vantagem" | "sem_vantagem" | "poucas";
export interface TesteAcaso {
  p_valor: number; q_valor: number; excesso_medio: number | null; taxa_base_barra: number;
  metades: (number | null)[]; n_metades: number[]; estavel: boolean;
}
export interface MetricasSetup {
  operacoes: number; acerto: number | null; acerto_ic95: [number, number] | null; payoff: number | null;
  expectativa: number | null; fator_lucro: number | null; retorno_total: number; cagr: number | null;
  queda_maxima: number; barras_medias: number | null; exposicao: number; melhor: number | null; pior: number | null;
  maior_sequencia_perdas: number; anos: number;
}
export interface LinhaSetup extends MetricasSetup {
  chave: string; id: string; nome: string; autor: string; familia: string; lado: Lado;
  teste: TesteAcaso; veredito: VereditoSetup; motivo: string;
}
interface BaseHoje { chave: string; id: string; nome: string; lado: Lado; veredito: VereditoSetup }
export interface Armado extends BaseHoje {
  tipo: "abertura" | "stop" | "limite"; nivel: number | null; stop: number | null; alvo: number | null; referencia: number;
}
export interface EmOperacao extends BaseHoje {
  desde: string; preco_entrada: number; stop: number | null; alvo: number | null; retorno: number; barras: number;
  sair_na_abertura: boolean;
}
export interface BuyHold { retorno_total: number; cagr: number | null; queda_maxima: number }
export interface PeriodoTestado { de: string; ate: string; barras: number }
export interface Setups {
  ticker: string; escala: Escala; anos: number; custo: number; custo_padrao: number; periodo: PeriodoTestado;
  n_testes: number; linhas: LinhaSetup[]; buy_and_hold: BuyHold; regras_execucao: string[];
  hoje: { data_sinal: string; armados: Armado[]; em_operacao: EmOperacao[] };
}
export interface SpecSetup {
  condicoes: string[];
  entrada?: { tipo: "abertura" | "stop" | "limite"; nivel?: string; validade?: number; manter?: string[] };
  stop?: { tipo: "nivel"; nivel: string; movel?: boolean } | { tipo: "atr"; mult: number; n: number } | { tipo: "pct"; valor: number } | null;
  alvo?: { tipo: "nivel"; nivel: string } | { tipo: "r" | "amplitude"; mult: number } | { tipo: "pct"; valor: number } | null;
  saida?: string[]; max_barras?: number | null;
}
export interface SetupCatalogo { id: string; nome: string; autor: string; familia: string; descricao: string; spec: SpecSetup }
export interface OperacaoSetup {
  entrada_i: number; saida_i: number; preco_entrada: number; preco_saida: number; stop_inicial: number | null;
  alvo_inicial: number | null; retorno: number; liquido: number; barras: number; motivo: "stop" | "alvo" | "sinal" | "tempo";
  entrada: string; saida: string; t_entrada: number; t_saida: number;
}
export interface DetalheSetup {
  ticker: string; escala: Escala; linha: LinhaSetup; periodo: PeriodoTestado; buy_and_hold: BuyHold;
  curva: { time: number; setup: number; buy_and_hold: number }[]; velas: Vela[]; operacoes: OperacaoSetup[];
  aberta: { desde: string; t_entrada: number; preco_entrada: number; stop: number | null; alvo: number | null; retorno: number;
    barras: number; sair_na_abertura: boolean } | null;
  setup: SetupCatalogo; custo: number; anos: number; n_testes: number;
}
export interface PedidoTeste { spec: SpecSetup; lado: Lado; escala: Escala; anos: number; custo: number | null }
export interface CatalogoSetups {
  setups: SetupCatalogo[]; familias: Record<string, string>; regras_execucao: string[]; anos: number[];
  vocabulario: {
    operandos: { nome: string; padrao: number[]; descricao: string }[]; padroes: { nome: string; descricao: string }[];
    comparadores: string[]; unarios: string[]; exemplos: string[];
  };
}
export interface LinhaAnatomia {
  grupo: number; rotulo: string; n: number; media: number; mediana: number; positivos: number; diferenca: number;
  p_valor: number; q_valor: number; estavel: boolean; destaque: boolean;
}
export interface GrupoAnatomia { linhas: LinhaAnatomia[]; media_geral: number; n_testes: number; destaques: string[] }
export interface Anatomia { ticker: string; meses: GrupoAnatomia; dias: GrupoAnatomia; anos: number; mes_atual: LinhaAnatomia | null; desde: string }

// ---------------------------------------------------------------- acesso (sessão 06: admin × cliente, LGPD)
export type Papel = "admin" | "cliente";
export interface Usuario {
  id: string; nome: string; email: string; papel: Papel; ativo: boolean; trocar_senha: boolean; aviso_ok: boolean;
  totp_ativo: boolean; criado_em: string; ultimo_login: string | null; bloqueado: boolean; sessoes?: number;
  sessao_expira_em?: string;
  precisa_2fa: boolean;            // sessão 40: admin sem 2º fator só cadastra (pendência)
  guia_visto: boolean;             // sessão 40: o guia de primeiro acesso fica marcado na conta
  recuperacao_restantes?: number;  // só na resposta do login feito com um código de recuperação
}
export interface SituacaoSegundoFator { ativo: boolean; obrigatorio: boolean; codigos_restantes: number }
export interface EstadoAuth { usuario: Usuario | null; primeiro_acesso: boolean }
export interface LinhaAuditoria {
  id: number; quando: string; evento: string; usuario_id: string | null; alvo_id: string | null; ip: string | null;
  detalhe: string; descricao: string;
}
export interface MeusDados {
  titular: { nome: string; email: string; papel: Papel; criado_em: string; atualizado_em: string; ultimo_login: string | null;
    segundo_fator: boolean; aviso_privacidade: { versao: string | null; ciencia_em: string | null } };
  senha: string; sessoes_ativas: { criada_em: string; ultimo_uso: string; expira_em: string }[];
  registros_de_seguranca: LinhaAuditoria[]; finalidade: string; gerado_em: string;
}
export interface Auditoria {
  linhas: LinhaAuditoria[]; integridade: { integra: boolean; linhas: number; quebra_em: number | null; cabeca: string | null; formato: string };
  retencao_dias: number; eventos: Record<string, string>;
}
export interface AchadoVarredura {
  severidade: "CRÍTICA" | "ALTA" | "MÉDIA" | "BAIXA"; regra: string; arquivo?: string; linha?: number; descricao?: string;
  pacote?: string; correcao?: string | null; onde?: string; commit?: string;
}
export interface Varredura {
  ultimo: { quando: string; duracao_s: number; resumo: Record<string, number>;
    ferramentas: Record<string, { ok: boolean; versao?: string; erro?: string; achados: AchadoVarredura[] }> } | null;
  estado: { status: "parado" | "rodando" | "pronto" | "erro"; etapa: string; erro: string | null };
  ferramentas: Record<string, boolean | string>;
}

export interface Backups { backups: { nome: string; bytes: number; quando: number; com_chave: boolean }[]; pasta: string; manter: number }

// ---------------------------------------------------------------- valor de mercado por setor
export interface AcaoValor {
  ticker: string; nome: string; industria: string; pais: string; valor_mercado: number;
  variacao: number | null; variacao_usd: number | null;
  /** sessão 15: preço + dividendos/juros do período (null = sem o ajuste ainda, ou cripto) */
  retorno_total?: number | null;
}
export interface SetorValor {
  setor: string; nome: string; valor_mercado: number; variacao: number | null; variacao_usd: number | null;
  sobem: number; caem: number; sem_dado: number; acoes: AcaoValor[];
  /** sessão 12: o bloco "Outros" (todo o resto do universo) não tem filhos no mapa principal */
  outros?: boolean; n?: number; cobertura?: number;
  retorno_total?: number | null; retorno_total_cobertura?: number;
}
export interface ItemOutros {
  ticker: string; nome: string; grupo: string; valor_mercado: number; variacao: number | null; variacao_usd: number | null;
  retorno_total?: number | null;
}
export interface ValorOutros {
  periodo: Periodo; tipo: TipoAtivo; itens: ItemOutros[]; grupo: SetorValor | null; unidade: string; de: string | null; ate: string | null;
}
export interface ValorMercado {
  periodo: Periodo; de: string | null; ate: string | null; setores: SetorValor[]; fonte: string; nota: string;
  /** sessão 11: tipo de ativo; `setores` são os grupos do mapa (setor, subtipo ou categoria) */
  tipo: TipoAtivo; agrupado_por: "setor" | "subtipo" | "categoria"; unidade: "valor de mercado" | "patrimônio";
  itens: string; descricao: string; fora: string[]; universo: string;
  total: {
    valor_mercado: number; variacao: number | null; variacao_usd: number; sobem: number; caem: number; acoes: number; sem_dado: number;
    retorno_total?: number | null; retorno_total_cobertura?: number;
  };
  /** sessão 15: o tipo paga dividendos/juros (tudo menos cripto) — mostra o retorno total ao lado da variação */
  com_retorno_total?: boolean;
}

// ---------------------------------------------------------------- configuração deste computador (.env)
export type ChaveConfig = "SEC_USER_AGENT" | "VIRUSTOTAL_API_KEY" | "GOOGLE_SAFE_BROWSING_KEY" | "URLSCAN_API_KEY"
  | "SMTP_SERVIDOR" | "SMTP_PORTA" | "SMTP_USUARIO" | "SMTP_SENHA" | "EMAIL_PARA" | "EMAIL_ALERTAS" | "EMAIL_CLIENTES";
/** sessão 20: e-mail dos relatórios — só "configurado", servidor e porta; nunca conta, senha ou destino.
 *  sessão 26: `alertas` = os alertas do administrador também vão por e-mail.
 *  sessão 27: `clientes` = os clientes que escolherem recebem os alertas DELES no e-mail da própria conta */
export interface EstadoEmail { configurado: boolean; servidor: string; porta: number; para_outro: boolean; alertas: boolean; clientes: boolean }
export interface ConfigLocal { configurado: Record<ChaveConfig, boolean>; email: EstadoEmail; arquivo: string }
export interface PedidoConfig {
  sec_nome?: string; sec_email?: string; virustotal?: string; safe_browsing?: string; urlscan?: string; remover?: ChaveConfig[];
  smtp_servidor?: string; smtp_porta?: number; smtp_usuario?: string; smtp_senha?: string; email_para?: string;
  email_alertas?: boolean; email_clientes?: boolean;
}

// ---------------------------------------------------------------- relatório de condições da carteira (sessão 12)
export type ComparaRelatorio = "dia" | "semana" | "mes";
export interface EstudoCondicao {
  horizonte: number; n: number; p_sobe?: number; ic?: number[]; media?: number | null; mediana?: number | null;
  base_p_sobe?: number; base_media?: number; excesso?: number | null; queda_mediana?: number | null;
  base_queda_mediana?: number; pior_queda_frac?: number | null; p_valor?: number | null; p_valor_queda?: number | null;
  estavel?: boolean; q?: number; q_queda?: number; veredito?: "diferente" | "igual" | "poucos"; motivo?: string;
}
export interface CondicaoAtivo {
  id: string; nome: string; regra: string; leitura: string; hoje: boolean; ha_pregoes: number;
  mudou: "entrou" | "saiu" | null; vezes_no_historico: number; estudo: EstudoCondicao[] | null;
}
export interface EventoCurto { data: string; data_br: string; titulo: string; escopo: string }
export interface AtivoRelatorio {
  ticker: string; erro?: string; cripto?: boolean; preco?: number; data?: string; comparado_com?: string | null;
  variacao_desde?: number | null; desde_inicio?: string; condicoes?: CondicaoAtivo[]; eventos?: EventoCurto[];
}
export interface RiscoCarteira {
  dias: number; de: string; ate: string; retorno: number; vol_anual: number; queda_maxima: number; queda_atual: number;
  n_ativos: number; correlacao_media?: number; pares_altos?: { a: string; b: string; correlacao: number }[];
  apostas_efetivas?: number; ativos: { ticker: string; vol_anual: number; correlacao_carteira: number }[];
}
export interface AgendarRelatorio {
  carteira_id: string; frequencia: "diaria" | "semanal" | "mensal"; hora: string; dia_semana?: number; dia_mes?: number;
  so_dias_uteis?: boolean; condicoes?: string[]; regras?: string[]; email?: boolean;
}
export interface RelatorioCarteira {
  carteira: { id: string; nome: string }; comparar: ComparaRelatorio; gerado_em: string;
  condicoes: { id: string; nome: string; regra: string; leitura: string }[]; ativos: AtivoRelatorio[];
  mudancas: { ticker: string; condicao: string; mudou: "entrou" | "saiu" }[]; eventos_mercado: EventoCurto[];
  risco: RiscoCarteira | null; testes: number; horizontes: number[]; min_casos: number; observacao: string;
}

// ---------------------------------------------------------------- cripto ao vivo (sessão 13) — mede e conta, não prevê direção
export interface CardCripto {
  moeda: string; erro?: string; preco?: number; variacao_24h?: number | null; funding_h?: number; oi_usd?: number; volume_24h?: number;
  rsi_15m?: number | null; rsi_4h?: number | null; rsi_15m_leitura?: string; rsi_4h_leitura?: string;
  apoio?: number | null; venda?: number | null; alerta?: boolean; alertas?: number;
}
export interface ListaCripto { moedas: CardCripto[]; principio: string; leitura_s: number; rodape: string; coletor: { rodando: boolean; abertas: string[] } }
export interface ChanceToque { frequencia: number | null; n: number; n_efetivo: number; poucos: boolean; sem_filtro_vol: boolean; modelo: number | null }
export type RsiProjetado = Record<string, { rsi: number | null; leitura: string }>;
export interface FaixaLivro {
  min: number; max: number; centro: number; dist_pct: number; compra_usd: number; venda_usd: number; agregado: boolean;
  lido_compra: boolean; lido_venda: boolean; acumulado_usd: number | null; liq_long_usd: number; liq_short_usd: number;
  toque: Record<string, ChanceToque>; rsi_projetado: RsiProjetado;
}
export interface Firmeza { estado: "firme" | "instável" | "medindo"; presenca: number | null; minutos: number; fotos: number }
export interface ParedeVivo { min: number; max: number; usd: number; dist_pct: number; agregado: boolean; fracao_lado: number | null; firmeza: Firmeza; rsi_projetado: RsiProjetado }
export interface RsiTempo { tempo: string; rsi: number | null; anterior: number | null; zona: [number, number]; leitura: string; seta: string | null }
export interface EventoLivro {
  id: number; moeda: string; ts: number; tipo: "apoio_retirado" | "venda_retirada" | "parede_sumiu" | "parede_consumida"; lado: string;
  faixa_min: number; faixa_max: number; usd_antes: number; usd_depois: number; detalhe: string;
}
export interface PainelCripto {
  moeda: string; preco: number; mark: number; variacao_24h: number | null; funding_h: number; oi_usd: number; volume_24h: number;
  alavancagem_max: number; passo: number; lido_em: number; rsi: RsiTempo[]; faixas: FaixaLivro[];
  vacuos: { lado: string; min: number; max: number; faixas: number; texto: string }[];
  paredes: { apoio: ParedeVivo[]; venda: ParedeVivo[] };
  liquidacoes: { fonte: string; long_1h: number; short_1h: number; long_24h: number; short_24h: number; n_24h: number; desde: number | null };
  eventos: EventoLivro[];
  toque_info: { horizontes_h: number[]; historico_1h: string[]; historico_4h: string[]; min_efetivo: number };
  coleta: {
    rodando: boolean; fotos_5min: number; erros: Record<string, string>;
    /** sessão 15: "canal" = WebSocket ao vivo; "consulta" = pedido a cada 12 s */
    livro?: "canal" | "consulta"; canal?: { conectado: boolean; erro: string; assinadas: string[]; negocios_desde: number | null };
  };
  principio: string; rodape: string;
}
export interface EventosCripto { eventos: EventoLivro[]; alertas: EventoLivro[]; agora: number }

// ---------------------------------------------------------------- livro no tempo (sessão 18)
export type PeriodoLivro = "6h" | "24h" | "7d" | "30d";
export interface ColunaLivro { inicio: number; fim: number; meio: number; blocos: number; compra: (number | null)[]; venda: (number | null)[] }
export interface RegiaoLivro {
  de: number; ate: number; persistencia: number; persistencia_media: number; horas_lidas: number; usd_tipico: number;
  lado: "compra" | "venda" | "os_dois"; blocos_compra: number; blocos_venda: number;
  primeira_vez: number | null; ultima_vez: number | null; agora: boolean; onde: "acima" | "abaixo" | "dentro"; distancia: number;
}
export interface LivroTempo {
  moeda: string; periodo: PeriodoLivro; desde: number; ate: number; coluna_ms: number; blocos: number; horas_lidas: number;
  cobertura: number; primeiro: number | null; ultimo: number | null; preco: number; colunas: ColunaLivro[]; bordas: number[];
  max_celula: number; regioes: RegiaoLivro[]; persistencia?: number[]; lido_blocos?: number[];
  guardar_sempre: boolean; coletor_rodando: boolean; nota: string; principio: string;
  parametros: { bloco_min: number; forte_mult: number; persiste_min: number; medido_min: number; reter_dias: number };
}

// ---------------------------------------------------------------- tempo de uso (sessão 14)
export interface UsoConfig { ligado: boolean; limite_dia_min: number | null; limite_sessao_min: number | null }
export type AreaUso = "ativo" | "mercado" | "carteiras" | "sistema";
export interface UsoDia { dia: string; segundos: number; por_area: Record<AreaUso, number> }
export interface UsoResumo {
  config: UsoConfig; dias: UsoDia[]; hoje_segundos: number; media_7d_segundos: number;
  por_area_7d: Record<AreaUso, number>; reter_dias: number;
}

// ---------------------------------------------------------------- alertas da carteira: média (sessão 16) e região (sessão 17)
/** "regiao" = região de liquidez; "sr" = suporte e resistência (sessão 25). Nos dois, `periodo` é a janela em MESES (3, 6 ou 12).
 *  "preco" = preço-alvo (sessão 27): `valor` = o alvo, `direcao` = sobe/cai, `periodo` = só o número do alvo. */
export type TipoMedia = "simples" | "exponencial" | "regiao" | "sr" | "preco" | "medo";
export type DirecaoAlvo = "sobe" | "cai";
/** Sessão 36: quais extremos do medo × ganância avisam (no alerta tipo "medo", fica em `direcao`). */
export type LadosMedo = "ambos" | "medo" | "ganancia";
/** Um nível de suporte ou resistência: preço médio dos pivôs juntos, quantos pivôs (toques) e a distância do preço de agora. */
export interface NivelSR { preco: number; toques: number; topos: number; fundos: number; ultimo: string; distancia: number }
export type ComoChegou = "tocou_de_cima" | "tocou_de_baixo" | "cruzou_para_cima" | "cruzou_para_baixo" | "perto_de_cima" | "perto_de_baixo"
  | "entrou_de_cima" | "entrou_de_baixo" | "atravessou_para_cima" | "atravessou_para_baixo" | "subiu_ate" | "caiu_ate"
  | "entrou_medo_extremo" | "entrou_ganancia_extrema";
export interface RegraMedia {
  id: string; carteira_id: string; ticker: string | null; periodo: number; tipo: TipoMedia; margem: number; ligado: boolean; criado_em: string;
  valor?: number | null; direcao?: DirecaoAlvo | LadosMedo | null; disparado_em?: string | null;   // preço-alvo (e os extremos do medo)
  /** preço-alvo: avisa toda vez que chegar (no máximo 1 por pregão); `armado` = falso enquanto espera o preço voltar */
  repetir?: boolean; armado?: boolean;
}
export interface MediaAgora {
  periodo: number; tipo: TipoMedia; margem: number; ligado: boolean; media: number | null; preco?: number | null;
  distancia?: number; lado?: "acima" | "abaixo" | "dentro"; hoje?: ComoChegou | null; motivo?: string;
  // só nas regiões: a região mais perto, quantas há e qual foi tocada hoje
  faixa?: [number, number]; volume_pct?: number; n_regioes?: number; faixa_hoje?: [number, number]; nivel_hoje?: number;
  // só em suporte e resistência: o suporte mais perto abaixo, a resistência mais perto acima e qual foi alcançado hoje
  suporte?: NivelSR | null; resistencia?: NivelSR | null; n_niveis?: number; papel_hoje?: "suporte" | "resistencia"; toques_hoje?: number;
  // só no preço-alvo: o alvo, a direção e quando avisou (aí o alerta se desliga)
  valor?: number; direcao?: DirecaoAlvo | LadosMedo; disparado_em?: string | null; repetir?: boolean; armado?: boolean;
  // só no medo × ganância (media = o índice do último fechamento)
  faixa_medo?: string; extremo?: "medo" | "ganancia" | null; data_medo?: string; variacao_5?: number | null; pregoes_na_faixa?: number;
}
export interface AtivoMedias { ticker: string; preco: number | null; pregao: string | null; minima: number | null; maxima: number | null; medias: MediaAgora[] }
export interface AvisoMedia {
  id: number; ticker: string; dia: string; ts: number; periodo: number; tipo: TipoMedia; media: number; preco: number;
  como: ComoChegou; visto: boolean; carteira: string | null; carteira_id: string | null;
  faixa_de: number | null; faixa_ate: number | null;   // só nos avisos de região
}
export interface AlertasCarteira {
  regras: RegraMedia[]; ativos: AtivoMedias[]; avisos: AvisoMedia[]; avaliar_min: number; aviso: string;
  limites: { periodo_min: number; periodo_max: number; margem_max: number; max_regras: number; janelas_regiao: number[] };
  criadas?: number; ja_existiam?: number;
}
export interface AvisosMedia { disparos: AvisoMedia[]; nao_vistos: number; reter_dias: number }
export interface PedidoAlertaMedia { periodos: number[]; tipo: TipoMedia; ticker: string | null; margem: number }
export interface PedidoAlertaPreco { ticker: string; valor: number; direcao: DirecaoAlvo; repetir?: boolean }
export interface PedidoAlertaMedo { ticker: string | null; lados: LadosMedo }

// ---------------------------------------------------------------- alertas por e-mail: a escolha de cada pessoa (sessão 27)
export type CategoriaEmail = "preco" | "media" | "regiao" | "sr" | "medo" | "rastreador";
export interface AlertasEmail {
  ligado: boolean; tipos: CategoriaEmail[]; confirmado: boolean; aguardando_codigo: boolean; desde: string | null;
  envios_hoje: number; limite_dia: number; ultimo_erro: string | null; admin: boolean;
  /** cliente: o administrador liberou o envio; administrador: a conta de e-mail está configurada */
  liberado: boolean;
}

// ---------------------------------------------------------------- rastreador (sessão 23)
export type IntervaloRastreador = "1h" | "4h" | "1d" | "1sem";
export type UniversoRastreador = "acoes" | "criptos" | "etfs" | "renda_fixa" | "carteira";
export interface ProntoRastreador { id: string; nome: string; universo: UniversoRastreador; intervalo: IntervaloRastreador; formula: string; descricao: string }
export interface ItemLinguagem { nome: string; outros: string[]; descricao: string }
export interface AjudaRastreador {
  prontos: ProntoRastreador[];
  perfis: { id: IntervaloRastreador; nome: string; detalhe: string }[];
  universos: Record<UniversoRastreador, string>;
  tamanho: Record<string, Record<IntervaloRastreador, number>>;
  horizonte: Record<IntervaloRastreador, number>;
  linguagem: { series: ItemLinguagem[]; funcoes: ItemLinguagem[]; operadores: string };
  max_caracteres: number;
}
export interface LinhaRastreador {
  ticker: string; nome: string; preco: number | null; var: number | null; ifr: number | null; vol_rel: number | null;
  dist_mm200: number | null; mm21: boolean | null; mm56: boolean | null; mm200: boolean | null; valor_mercado: number | null;
  seguidas: number; entrou: boolean; barra: string;
}
export interface ResumoRetorno { subiu: number; mediana: number; media: number | null }
export interface EstudoRastreador {
  grupo: string; n: number; n_antes_do_limite?: number; n_base?: number; horizonte: number;
  casos?: ResumoRetorno | null; base?: ResumoRetorno; de?: string; ate?: string;
  p?: number | null; diferenca?: number; metades?: (number | null)[]; estavel?: boolean;
  veredito: "diferenca" | "sem_vantagem" | "poucos_casos"; texto: string;
}
export interface ResultadoRastreador {
  universo: UniversoRastreador; descricao: string; intervalo: IntervaloRastreador; nome_intervalo: string;
  formula: string; lida_como: string; aquecimento: number; n_universo: number; n_com_dados: number; n_curto: number;
  sem_dados: string[]; total: number; linhas: LinhaRastreador[]; cortado: boolean; estudos: EstudoRastreador[];
  horizonte: number; dados_ate: string | null; nota: string; fonte: string;
}

// ---------------------------------------------------------------- tendência macro (sessão 23)
export type EstadoTendencia = "alta" | "baixa" | "transicao" | "sem_dado";
export interface ItemMacro {
  id: string; grupo: string; nome: string; fonte: string; codigo: string; unidade: "nivel" | "taxa"; risco: -1 | 0 | 1; oque: string;
  ok: boolean; motivo?: string; ultimo?: number; data?: string; taxa?: boolean;
  var_1m?: number | null; var_3m?: number | null; var_1a?: number | null;
  curto?: EstadoTendencia; medio?: EstadoTendencia; longo?: EstadoTendencia; mm_21?: number | null; mm_56?: number | null; mm_200?: number | null;
  dist_mm200?: number | null; desde?: string; barras_no_estado?: number; mini?: [string, number, number | null][];
}
export interface LeituraMacro { total: number; apetite?: string[]; aversao?: string[]; transicao?: string[]; texto: string }
export interface TendenciaMacro { itens: ItemMacro[]; leitura: LeituraMacro; avisos: string[]; ate: string | null; nota: string; fonte: string }

// ---------------------------------------------------------------- mundo e inflação, mapa de relações (sessão 49)
export type FaixaGeopolitica = "muito_alto" | "alto" | "normal" | "baixo";
export type Geopolitica = { credito: string; pagina: string } & ({ ok: false; motivo: string } | {
  ok: true; ate: string; dia: number; media30: number; percentil: number; faixa: FaixaGeopolitica; anos_percentil: number;
  var_30d: number | null; var_1a: number | null; ameacas: number | null; atos: number | null;
  serie: [string, number][]; picos: { data: string; valor: number }[];
});
export interface ItemInflacao {
  id: "ipca" | "igpm" | "cpi"; pais: "BR" | "US"; ok: boolean; motivo?: string; mes?: string; doze?: number; doze_ha_1a?: number | null;
  no_mes?: number | null; mes_do_dado?: string | null; serie?: [string, number][];
}
export interface Inflacao {
  itens: ItemInflacao[]; avisos: string[]; juros: { pais: "BR" | "US"; juro: number | null; inflacao: number | null; real: number | null }[];
}
export type PeriodoRelacoes = "3m" | "6m" | "1a";
export interface ParRelacao { a: string; b: string; r: number }
export type MapaRelacoes = { periodo: PeriodoRelacoes; sem_dados?: string[]; fora?: string[]; dias: number } & (
  { ok: false; motivo: "poucos_ativos" | "poucos_dias" } | {
    ok: true; de: string; ate: string; ativos: string[]; matriz: number[][]; grupos: string[][]; sozinhos: string[];
    espinha: ParRelacao[]; opostos: ParRelacao[]; media: number; corte_grupo: number; limiar_ruido: number;
  });

// ---------------------------------------------------------------- rastreadores salvos (sessão 23)
export interface RastreadorSalvo {
  id: string; nome: string; formula: string; universo: UniversoRastreador; carteira_id: string | null;
  intervalo: IntervaloRastreador; avisar: boolean; avaliado_em: string | null; criado_em: string;
}
export interface RastreadoresSalvos { rastreadores: RastreadorSalvo[]; max: number }
export interface AvisoRastreador { id: number; rastreador_id: string | null; nome: string; ticker: string; barra: string; ts: number; preco: number | null; visto: boolean }
export interface AvisosRastreador { avisos: AvisoRastreador[]; nao_vistos: number; reter_dias: number }
