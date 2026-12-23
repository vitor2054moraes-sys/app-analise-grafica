// Barra lateral (sessão 10): navegação por "o que você está olhando" — um ativo, o mercado inteiro ou as
// suas carteiras. Embaixo, o que é do sistema e da pessoa: configurações, conta, tema, idioma (sessão 37) e sair.
// Em telas largas ela fica fixa; em telas estreitas vira gaveta aberta pelo ☰ do topo.
// Itens de administração só aparecem para o admin (o servidor também nega).
import { useEffect, useRef, type ReactNode } from "react";
import { useAvisosMedia, useAvisosRastreador, useCarteiras } from "../../api/cliente";
import type { Usuario } from "../../api/tipos";
import { tt, useIdioma, type Idioma } from "../../util/idioma";
import { Logo } from "../acesso/Entrada";

export type Area = "ativo" | "mercado" | "carteiras";
export type PaginaAtivo = "visao" | "grafico" | "rsi" | "liquidez" | "setups" | "gestao";
export type PaginaMercado = "valor" | "rastreador" | "macro" | "mundo" | "radar" | "sopr" | "cripto";
export type PaginaSistema = "agenda" | "bilhetes" | "admin" | "seguranca" | "conta" | "uso" | "alertas";
export type Pagina = PaginaAtivo | PaginaMercado | "carteiras" | PaginaSistema;

type Item<P> = { id: P; nome: string; dica: string; admin?: boolean };

/** Abas horizontais de cada área. Na área Carteiras as abas são as próprias carteiras. */
export const ABAS_ATIVO: Item<PaginaAtivo>[] = [
  { id: "visao", nome: tt("Visão geral"), dica: tt("Capital, medo e risco do ativo") },
  { id: "grafico", nome: tt("Gráfico"), dica: tt("Histórico inteiro, figuras e comparação") },
  { id: "rsi", nome: tt("RSI"), dica: tt("Sobrecompra e sobrevenda, com teste contra o acaso") },
  { id: "liquidez", nome: tt("Liquidez"), dica: tt("Spread, profundidade e squeeze") },
  { id: "setups", nome: tt("Setups"), dica: tt("Regras públicas testadas no ativo") },
  { id: "gestao", nome: tt("Gestão de risco"), dica: tt("Tamanho da posição, stop em ATR, alvo em R, sequência de perdas e dicas — o capital fica no navegador") },
];
export const ABAS_MERCADO: Item<PaginaMercado>[] = [
  { id: "valor", nome: tt("Valor de mercado"), dica: tt("Quem ganhou e quem perdeu valor, por setor") },
  { id: "rastreador", nome: tt("Rastreador"), dica: tt("Fórmula sobre os preços: quem passa nela agora e o que aconteceu depois, no passado") },
  { id: "macro", nome: tt("Tendência macro"), dica: tt("Bolsa, juros, dólar, crédito, commodities e cripto: em que tendência cada um está") },
  { id: "mundo", nome: tt("Mundo e inflação"), dica: tt("Risco geopolítico no noticiário, inflação e juro real do Brasil e dos EUA") },
  { id: "radar", nome: tt("Radar de capital"), dica: tt("Para onde o capital grande está indo") },
  { id: "sopr", nome: tt("Cripto on-chain (SOPR)"), dica: tt("Quem vendeu bitcoin, vendeu no lucro ou no prejuízo?") },
  { id: "cripto", nome: tt("Cripto ao vivo"), dica: tt("Livro, paredes, liquidações e RSI ao vivo (Hyperliquid) — mede e conta, não prevê direção") },
];
export const PAGINAS_SISTEMA: Item<PaginaSistema>[] = [
  { id: "agenda", nome: tt("Agenda"), dica: tt("Análise gráfica automática: diária, semanal, mensal"), admin: true },
  { id: "bilhetes", nome: tt("Bilhetes"), dica: tt("Cartas de cada sessão e de cada análise"), admin: true },
  { id: "admin", nome: tt("Administração"), dica: tt("Contas, auditoria, cópias de segurança, varredura"), admin: true },
  { id: "seguranca", nome: tt("Configurações e segurança"), dica: tt("Verificar sites, fontes e configuração deste computador") },
  { id: "conta", nome: tt("Conta e detalhes"), dica: tt("Seus dados, senha, segundo fator e privacidade") },
  { id: "uso", nome: tt("Tempo de uso"), dica: tt("Quanto tempo você passa no app, por dia e por área, e alertas de limite (só se você ligar)") },
  { id: "alertas", nome: tt("Alertas"), dica: tt("Avisos de quando um ativo das suas carteiras chegou ao preço-alvo, a uma média móvel, região ou suporte/resistência, ou entrou em medo ou ganância extremos, e de quando um ativo começou a passar numa fórmula salva do Rastreador — e se você quer recebê-los por e-mail") },
];
export const INICIO_DA_AREA: Record<Area, Pagina> = { ativo: "visao", mercado: "valor", carteiras: "carteiras" };

export function areaDe(p: Pagina): Area | null {
  if (ABAS_ATIVO.some((a) => a.id === p)) return "ativo";
  if (ABAS_MERCADO.some((a) => a.id === p)) return "mercado";
  return p === "carteiras" ? "carteiras" : null;
}

export function paginaValida(p: string | null, admin: boolean): Pagina | null {
  if (p === "carteira") return "carteiras";  // endereço antigo (sessão 09)
  if (!p) return null;
  if (areaDe(p as Pagina)) return p as Pagina;
  const s = PAGINAS_SISTEMA.find((x) => x.id === p);
  return s && (!s.admin || admin) ? s.id : null;
}

export function nomeDaPagina(p: Pagina): string {
  return [...ABAS_ATIVO, ...ABAS_MERCADO, ...PAGINAS_SISTEMA].find((x) => x.id === p)?.nome ?? "Carteiras";
}

const ICONES: Record<string, ReactNode> = {
  ativo: <><path d="M7 3v4M7 17v4M17 5v4M17 15v4" /><rect x="5" y="7" width="4" height="10" rx="1" /><rect x="15" y="9" width="4" height="6" rx="1" /></>,
  mercado: <><rect x="3" y="3" width="10" height="11" rx="1.5" /><rect x="15" y="3" width="6" height="7" rx="1.5" /><rect x="15" y="12" width="6" height="9" rx="1.5" /><rect x="3" y="16" width="10" height="5" rx="1.5" /></>,
  carteiras: <path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z" />,
  agenda: <><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 10h17M8 3v4M16 3v4" /></>,
  bilhetes: <><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4M9 12h6M9 16h6" /></>,
  admin: <path d="M12 3l7 3v5c0 4.5-3 8.2-7 10-4-1.8-7-5.5-7-10V6z" />,
  seguranca: <><path d="M4 7h10M18 7h2M4 17h2M10 17h10" /><circle cx="16" cy="7" r="2" /><circle cx="8" cy="17" r="2" /></>,
  sair: <path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l5-5-5-5M15 12H4" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  uso: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
  alertas: <><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.8h-15z" /><path d="M10 20.5a2 2 0 0 0 4 0" /></>,
  guia: <><circle cx="12" cy="12" r="8.5" /><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.1-2.4 3.7M12 17h.01" /></>,
};

export function Icone({ nome }: { nome: keyof typeof ICONES | string }) {
  return (
    <svg className="icone" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden>{ICONES[nome]}</svg>
  );
}

function ItemLateral({ icone, nome, extra, dica, atual, onClick }: {
  icone: string; nome: string; extra?: ReactNode; dica: string; atual: boolean; onClick: () => void;
}) {
  const { t } = useIdioma();   // nome e dica chegam em português (as chaves do dicionário)
  return (
    <li>
      <button type="button" className="item-lateral" aria-current={atual ? "page" : undefined} title={t(dica)} onClick={onClick}>
        <Icone nome={icone} /><span className="nome">{t(nome)}</span>{extra != null && <span className="extra">{extra}</span>}
      </button>
    </li>
  );
}

export function BarraLateral({ usuario, area, pagina, ativo, irArea, irPara, tema, setTema, sair, aberta, fechar, abrirGuia }: {
  usuario: Usuario; area: Area | null; pagina: Pagina; ativo: string;
  irArea: (a: Area) => void; irPara: (p: PaginaSistema) => void;
  tema: string; setTema: (t: string) => void; sair: () => void;
  aberta: boolean; fechar: () => void; abrirGuia: () => void;
}) {
  const admin = usuario.papel === "admin";
  const { t, idioma, setIdioma } = useIdioma();
  const carteiras = useCarteiras();
  const avisos = useAvisosMedia();   // sessão 16: o número de avisos de média não vistos
  const avisosR = useAvisosRastreador();   // sessão 23: + os dos rastreadores salvos
  const naoVistos = (avisos.data?.nao_vistos ?? 0) + (avisosR.data?.nao_vistos ?? 0);
  const caixa = useRef<HTMLElement>(null);
  useEffect(() => {  // gaveta (tela estreita): foco no 1º item e Esc fecha
    if (!aberta) return;
    caixa.current?.querySelector<HTMLButtonElement>(".item-lateral")?.focus();
    const tecla = (e: KeyboardEvent) => { if (e.key === "Escape") fechar(); };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [aberta, fechar]);
  const area_ = (a: Area) => () => { irArea(a); fechar(); };
  const pag = (p: PaginaSistema) => () => { irPara(p); fechar(); };
  const sistema = (id: PaginaSistema) => PAGINAS_SISTEMA.find((p) => p.id === id)!;
  return (
    <>
      {aberta && <div className="veu veu-lateral" onClick={fechar} aria-hidden />}
      <aside className={`barra-lateral${aberta ? " aberta" : ""}`} ref={caixa} aria-label={t("Navegação principal")}>
        <div className="marca">
          <Logo />
          <div>Análise Gráfica<small>{t("rastreador de capital")}</small></div>
          <button type="button" className="botao fantasma so-estreito fechar-lateral" onClick={fechar} aria-label={t("Fechar o menu")}>✕</button>
        </div>

        <nav aria-label={t("Áreas")}>
          <span className="rotulo-grupo" id="grupo-analise">{t("Análise")}</span>
          <ul aria-labelledby="grupo-analise" data-guia="areas">
            <ItemLateral icone="ativo" nome={tt("Ativo")} extra={ativo} atual={area === "ativo"} onClick={area_("ativo")}
                         dica={t("Análise de um ativo (agora: {ativo}) — visão geral, gráfico, RSI, liquidez e setups", { ativo })} />
            <ItemLateral icone="mercado" nome={tt("Mercado")} atual={area === "mercado"} onClick={area_("mercado")}
                         dica={tt("O mercado inteiro: valor de mercado por setor, radar de capital e on-chain do bitcoin")} />
            <ItemLateral icone="carteiras" nome={tt("Carteiras")} extra={carteiras.data?.carteiras.length} atual={area === "carteiras"}
                         onClick={area_("carteiras")} dica={tt("As suas listas de ativos")} />
            <ItemLateral icone="alertas" nome={tt("Alertas")} atual={pagina === "alertas"} onClick={pag("alertas")}
                         extra={naoVistos ? <span className="selo-contador" aria-label={t("{n} não vistos", { n: naoVistos })}>{naoVistos}</span> : undefined}
                         dica={sistema("alertas").dica} />
          </ul>
          {admin && (
            <>
              <span className="rotulo-grupo" id="grupo-admin">{t("Administração")}</span>
              <ul aria-labelledby="grupo-admin" data-guia="admin">
                {(["agenda", "bilhetes", "admin"] as const).map((id) => (
                  <ItemLateral key={id} icone={id} nome={sistema(id).nome} dica={sistema(id).dica} atual={pagina === id} onClick={pag(id)} />
                ))}
              </ul>
            </>
          )}
        </nav>

        <div className="rodape-lateral">
          <ul data-guia="sistema">
            <ItemLateral icone="uso" nome={tt("Tempo de uso")} dica={sistema("uso").dica} atual={pagina === "uso"} onClick={pag("uso")} />
            <ItemLateral icone="seguranca" nome={tt("Configurações")} dica={`${t(sistema("seguranca").nome)}: ${t(sistema("seguranca").dica)}`}
                         atual={pagina === "seguranca"} onClick={pag("seguranca")} />
          </ul>
          <div className="aparencia-lateral" data-guia="aparencia">
          <div className="tema-lateral" role="group" aria-label={t("Tema")}>
            {[["auto", tt("Auto")], ["dark", tt("Escuro")], ["light", tt("Claro")]].map(([id, nome]) => (
              <button key={id} type="button" className="chip" aria-pressed={tema === id} onClick={() => setTema(id)}
                      title={id === "auto" ? t("Segue o tema do sistema") : undefined}>{t(nome)}</button>
            ))}
          </div>
          {/* sessão 37 (pedido do usuário): o idioma ao lado do tema, lembrado neste navegador */}
          <div className="tema-lateral" role="group" aria-label={t("Idioma")}>
            {([["pt", "PT", tt("Português")], ["en", "EN", tt("Inglês")]] as [Idioma, string, string][]).map(([id, sigla, nome]) => (
              <button key={id} type="button" className="chip" aria-pressed={idioma === id} onClick={() => setIdioma(id)}
                      title={t(nome)} lang={id === "en" ? "en" : "pt-BR"}>{sigla}</button>
            ))}
          </div>
          </div>
          {/* sessão 39 (pedido do usuário): o guia de primeiro acesso reabre aqui */}
          <button type="button" className="item-lateral" data-guia="guia" onClick={abrirGuia}
                  title={t("O que é cada parte da tela e como funciona")}><Icone nome="guia" /><span className="nome">{t("Guia rápido")}</span></button>
          <button type="button" className="conta-lateral" data-guia="conta" aria-current={pagina === "conta" ? "page" : undefined}
                  onClick={pag("conta")} title={t(sistema("conta").dica)}>
            <span className="avatar" aria-hidden>{usuario.nome.slice(0, 1).toUpperCase()}</span>
            <span className="ident">
              <b>{usuario.nome}{admin && <span className="selo selo-admin">admin</span>}</b>
              <small>{t("Conta e detalhes")}</small>
            </span>
          </button>
          <button type="button" className="item-lateral sair" data-guia="sair" onClick={sair}><Icone nome="sair" /><span className="nome">{t("Sair")}</span></button>
        </div>
      </aside>
    </>
  );
}
