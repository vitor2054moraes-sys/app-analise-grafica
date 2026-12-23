import { useQueryClient } from "@tanstack/react-query";
import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { EVENTO_SEM_SESSAO, avisarAtividade, useAcesso, useEstadoAuth } from "./api/cliente";
import { TIPOS_ATIVO, type TipoAtivo, type TipoBilhete, type Usuario } from "./api/tipos";
import { ProvedorDica, teclasDeGrupo } from "./componentes/base";
import { tt, useIdioma } from "./util/idioma";
import { LimiteErro } from "./componentes/LimiteErro";
import { CHAVE_RECUPERACAO, Entrada, Logo, Pendencias } from "./funcionalidades/acesso/Entrada";
import { trocarComTransicao } from "./funcionalidades/apresentacao/transicao";
import { MinhaConta } from "./funcionalidades/acesso/MinhaConta";
import { Cabecalho } from "./funcionalidades/ativo/Cabecalho";
import { PainelCapital } from "./funcionalidades/capital/PainelCapital";
import { CaixaEventos } from "./funcionalidades/eventos/CaixaEventos";
import { PainelMedo } from "./funcionalidades/medo/PainelMedo";
import { CampoBusca } from "./funcionalidades/navegacao/CampoBusca";
import {
  ABAS_ATIVO, ABAS_MERCADO, BarraLateral, INICIO_DA_AREA, Icone, PAGINAS_SISTEMA, areaDe, nomeDaPagina, paginaValida,
  type Area, type Pagina,
} from "./funcionalidades/navegacao/BarraLateral";
import { PainelTipo } from "./funcionalidades/navegacao/PainelTipo";
import { Guia } from "./funcionalidades/navegacao/Guia";
import { PainelRisco } from "./funcionalidades/risco/PainelRisco";
import { PainelEstudoMedo } from "./funcionalidades/medo/EstudoExtremos";
import { AbaTempoUso, AvisoUso, useContadorUso } from "./funcionalidades/uso/TempoDeUso";
import { AvisoAlertas, PaginaAlertas, useAvisosNovos } from "./funcionalidades/alertas/AlertasMedia";
import { PainelEmailAlertas } from "./funcionalidades/alertas/EmailAlertas";
import { AvisoRastreadorNaTela, PainelAvisosRastreador, useAvisosRastreadorNovos } from "./funcionalidades/rastreador/Salvos";

// sessão 45: a apresentação (a 1ª tela) vem num pacote próprio — o mar, o CSS e as fontes não pesam no app logado
const Apresentacao = lazy(() => import("./funcionalidades/apresentacao/Apresentacao").then((m) => ({ default: m.Apresentacao })));
// sessão 22 (revisão ECC): cada aba é baixada só quando abre — o pacote único tinha ~795 kB, até na tela de entrada
const AbaAdmin = lazy(() => import("./funcionalidades/admin/AbaAdmin").then((m) => ({ default: m.AbaAdmin })));
const AbaAgenda = lazy(() => import("./funcionalidades/agenda/AbaAgenda").then((m) => ({ default: m.AbaAgenda })));
const AbaBilhetes = lazy(() => import("./funcionalidades/bilhetes/AbaBilhetes").then((m) => ({ default: m.AbaBilhetes })));
const AreaCarteiras = lazy(() => import("./funcionalidades/carteira/AbaCarteira").then((m) => ({ default: m.AreaCarteiras })));
const AbaGrafico = lazy(() => import("./funcionalidades/grafico/AbaGrafico").then((m) => ({ default: m.AbaGrafico })));
const AbaLiquidez = lazy(() => import("./funcionalidades/liquidez/AbaLiquidez").then((m) => ({ default: m.AbaLiquidez })));
const AbaGestaoRisco = lazy(() => import("./funcionalidades/gestao/AbaGestaoRisco").then((m) => ({ default: m.AbaGestaoRisco })));
const AbaRadar = lazy(() => import("./funcionalidades/radar/AbaRadar").then((m) => ({ default: m.AbaRadar })));
const AbaRsi = lazy(() => import("./funcionalidades/rsi/AbaRsi").then((m) => ({ default: m.AbaRsi })));
const AbaSeguranca = lazy(() => import("./funcionalidades/seguranca/AbaSeguranca").then((m) => ({ default: m.AbaSeguranca })));
const AbaSetups = lazy(() => import("./funcionalidades/setups/AbaSetups").then((m) => ({ default: m.AbaSetups })));
const AbaSopr = lazy(() => import("./funcionalidades/sopr/AbaSopr").then((m) => ({ default: m.AbaSopr })));
const AbaCriptoVivo = lazy(() => import("./funcionalidades/cripto_vivo/AbaCriptoVivo").then((m) => ({ default: m.AbaCriptoVivo })));
const AbaMacro = lazy(() => import("./funcionalidades/macro/AbaMacro").then((m) => ({ default: m.AbaMacro })));
const AbaMundo = lazy(() => import("./funcionalidades/mundo/AbaMundo").then((m) => ({ default: m.AbaMundo })));
const AbaRastreador = lazy(() => import("./funcionalidades/rastreador/AbaRastreador").then((m) => ({ default: m.AbaRastreador })));
const AbaValorMercado = lazy(() => import("./funcionalidades/valor/AbaValorMercado").then((m) => ({ default: m.AbaValorMercado })));

const TIPOS_IDS = TIPOS_ATIVO.map((t) => t.id);
// sessão 23 (pedido do usuário): telas de mercado com mapa/tabela larga usam a largura inteira da janela
const PAGINAS_LARGAS = new Set<Pagina>(["valor", "rastreador", "macro", "mundo"]);

function lerUrl(admin: boolean): { ativo: string; pagina: Pagina; tipo: TipoAtivo | null; cart: string | null } {
  const u = new URLSearchParams(window.location.search);
  const tipo = u.get("tipo") as TipoAtivo | null;
  return {
    ativo: (u.get("ativo") ?? "NVDA").toUpperCase(),
    pagina: paginaValida(u.get("aba"), admin) ?? "visao",
    tipo: tipo && TIPOS_IDS.includes(tipo) ? tipo : null,
    cart: u.get("cart"),
  };
}

const SUBTITULO_AREA: Record<Exclude<Area, "ativo">, string> = {
  mercado: tt("O mercado inteiro, sem escolher ativo: quem ganhou e perdeu valor, quem passa nas suas fórmulas, a tendência das peças grandes (juros, dólar, crédito), para onde vai o capital grande e o termômetro do cripto."),
  carteiras: tt("Suas listas de ativos para acompanhar, cada uma com o nome que você quiser. Só você vê."),
};

function lerTema(): string {
  try { return localStorage.getItem("analisegrafica-tema") ?? "auto"; } catch { return "auto"; }
}

function useTema(): [string, (t: string) => void] {
  const [tema, setTema] = useState(lerTema);
  useEffect(() => {
    const raiz = document.documentElement;
    if (tema === "auto") raiz.removeAttribute("data-theme");
    else raiz.setAttribute("data-theme", tema);
    try { localStorage.setItem("analisegrafica-tema", tema); } catch { /* armazenamento indisponível */ }
  }, [tema]);
  return [tema, setTema];
}

export default function App() {
  const auth = useEstadoAuth();
  const qc = useQueryClient();
  useEffect(() => {  // sessão caiu em qualquer consulta → volta para a entrada
    const voltar = () => qc.invalidateQueries({ queryKey: ["auth"] });
    window.addEventListener(EVENTO_SEM_SESSAO, voltar);
    return () => window.removeEventListener(EVENTO_SEM_SESSAO, voltar);
  }, [qc]);
  // 20/12/2026 (pedido do usuário): a apresentação abre TODA VEZ que o app abre, antes da entrada. Enquanto ela está na
  // tela, a consulta da sessão já corre por trás; a sessão que cai depois NÃO volta para cá (volta para a entrada).
  const [apresentacao, setApresentacao] = useState(true);
  const entrar = useCallback(() => trocarComTransicao(() => setApresentacao(false)), []);
  const { t } = useIdioma();
  const u = auth.data?.usuario;
  // enquanto o pacote chega (milissegundos, no mesmo computador), um fundo da cor do mar — sem piscar branco
  if (apresentacao) return <Suspense fallback={<div style={{ minHeight: "100svh", background: "#0b3a66" }} />}><Apresentacao entrar={entrar} /></Suspense>;
  if (auth.isLoading) return <div className="entrada"><div className="carregando">{t("Carregando…")}</div></div>;
  if (auth.error) return <div className="entrada"><div className="erro" role="alert">{t("Não foi possível falar com o servidor do app.")}</div></div>;
  if (!u) return <Entrada primeiroAcesso={!!auth.data?.primeiro_acesso} />;
  if (u.trocar_senha || !u.aviso_ok || u.precisa_2fa) return <Pendencias usuario={u} />;
  return <Principal usuario={u} />;
}

function Principal({ usuario }: { usuario: Usuario }) {
  const admin = usuario.papel === "admin";
  const { t } = useIdioma();
  const inicial = useRef(lerUrl(admin)).current;
  const [ativo, setAtivo] = useState(inicial.ativo);
  // sessão 40: o admin sem segundo fator nem chega aqui (pendência). Quem entrou com um código de recuperação vê quantos restam.
  const [recuperacao, setRecuperacao] = useState(() => sessionStorage.getItem(CHAVE_RECUPERACAO));
  const [pagina, setPagina] = useState<Pagina>(inicial.pagina);
  const [cart, setCart] = useState<string | null>(inicial.cart);
  const [tipo, setTipo] = useState<TipoAtivo | null>(inicial.tipo);   // filtro da busca (pedido do usuário)
  const [painelTipo, setPainelTipo] = useState(false);                 // lista dos maiores do tipo
  const [gaveta, setGaveta] = useState(false);                         // barra lateral em tela estreita
  const [tema, setTema] = useTema();
  const [guia, setGuia] = useState(() => !usuario.guia_visto);   // sessão 39: guia de primeiro acesso (sessão 40: na conta)
  const [tipoBilhete, setTipoBilhete] = useState<TipoBilhete>("sessoes");
  const { sair } = useAcesso();
  const area = areaDe(pagina);
  // cada área lembra a última aba aberta: voltar ao "Mercado" cai onde você estava
  const ultima = useRef<Record<Area, Pagina>>({ ...INICIO_DA_AREA, ...(area ? { [area]: pagina } : {}) });
  useEffect(() => { if (area) ultima.current[area] = pagina; }, [area, pagina]);

  useEffect(() => {  // inatividade de verdade: só interação do usuário renova a sessão
    const eventos = ["pointerdown", "keydown", "wheel"] as const;
    eventos.forEach((e) => window.addEventListener(e, avisarAtividade, { passive: true }));
    return () => eventos.forEach((e) => window.removeEventListener(e, avisarAtividade));
  }, []);

  useEffect(() => {
    const u = new URLSearchParams(window.location.search);  // preserva os parâmetros do gráfico
    u.set("ativo", ativo);
    u.set("aba", pagina);
    if (tipo) u.set("tipo", tipo); else u.delete("tipo");
    if (cart) u.set("cart", cart); else u.delete("cart");
    window.history.replaceState(null, "", `?${u}`);
    document.title = `${area === "ativo" ? `${ativo} · ${t(nomeDaPagina(pagina))}` : t(nomeDaPagina(pagina))} · Análise Gráfica`;
  }, [ativo, pagina, tipo, cart, area, t]);

  const irArea = useCallback((a: Area) => { setPagina(ultima.current[a]); window.scrollTo({ top: 0 }); }, []);
  const abrir = useCallback((t: string) => {   // abrir um ativo leva para a área Ativo, na última aba usada
    setAtivo(t.toUpperCase());
    setPagina((p) => (areaDe(p) === "ativo" ? p : ultima.current.ativo));
    setPainelTipo(false);
    window.scrollTo({ top: 0 });
  }, []);
  const clicarTipo = (t: TipoAtivo) => {
    if (tipo === t && painelTipo) { setPainelTipo(false); setTipo(null); return; }  // 2º clique desliga
    setTipo(t);
    setPainelTipo(true);
  };
  const fecharGaveta = useCallback(() => setGaveta(false), []);
  const fecharGuia = useCallback(() => setGuia(false), []);
  const guiaNoAtivo = useCallback(() => setPagina((p) => (areaDe(p) === "ativo" ? p : "visao")), []);
  const abasDaArea = area === "ativo" ? ABAS_ATIVO : area === "mercado" ? ABAS_MERCADO : null;
  const sistema = PAGINAS_SISTEMA.find((p) => p.id === pagina);
  const contador = useContadorUso(area ?? "sistema");   // sessão 14: tempo de uso (só se a pessoa ligou)
  const alertas = useAvisosNovos();                       // sessão 16: avisos de média das carteiras
  const alertasR = useAvisosRastreadorNovos();            // sessão 23: avisos dos rastreadores salvos

  return (
    <ProvedorDica>
      <div className="app-layout">
        <BarraLateral usuario={usuario} area={area} pagina={pagina} ativo={ativo} irArea={irArea} irPara={setPagina}
                      tema={tema} setTema={setTema} sair={() => sair.mutate()} aberta={gaveta} fechar={fecharGaveta}
                      abrirGuia={() => { setGaveta(false); setGuia(true); }} />
        <div className={`app-principal${PAGINAS_LARGAS.has(pagina) ? " largo" : ""}`}>
          <header className="topo">
            <button type="button" className="botao fantasma so-estreito" aria-expanded={gaveta} onClick={() => setGaveta(true)}
                    aria-label={t("Abrir o menu")}><Icone nome="menu" /></button>
            <div className="marca so-estreito"><Logo /><div>Análise Gráfica</div></div>
            <CampoBusca tipo={tipo} limparTipo={() => { setTipo(null); setPainelTipo(false); }} escolher={abrir} />
            <div className="tipos-ativo" data-guia="tipos" role="group" aria-label={t("Tipos de ativo: mostra os maiores e filtra a busca")}>
              {TIPOS_ATIVO.map((x) => (
                <button key={x.id} type="button" className="chip" aria-pressed={tipo === x.id} aria-expanded={tipo === x.id && painelTipo}
                        onClick={() => clicarTipo(x.id)}>{t(x.nome)}</button>
              ))}
            </div>
          </header>

          {painelTipo && tipo && <PainelTipo tipo={tipo} abrir={abrir} fechar={() => setPainelTipo(false)} />}
          {recuperacao !== null && (
            <div className="aviso-fator" role="status">
              <span><strong>{t("Você entrou com um código de recuperação; restam {n}.", { n: recuperacao })}</strong>{" "}
                {t("Se perdeu o celular, configure o novo em")}{" "}
                <button type="button" className="link-linha" onClick={() => setPagina("conta")}><u>{t("Conta e detalhes")}</u></button>{" "}
                {t("(Trocar de celular) e gere códigos novos.")}</span>
              <button type="button" className="botao fantasma pequeno"
                      onClick={() => { sessionStorage.removeItem(CHAVE_RECUPERACAO); setRecuperacao(null); }}>{t("Entendi")}</button>
            </div>
          )}

          {area === "ativo" && (
            <>
              <Cabecalho ticker={ativo} />
              <CaixaEventos ticker={ativo} />
            </>
          )}
          {(area === "mercado" || area === "carteiras") && (
            <div className="titulo-area"><h1>{area === "mercado" ? t("Mercado") : t("Carteiras")}</h1><p>{t(SUBTITULO_AREA[area])}</p></div>
          )}
          {sistema && <div className="titulo-area"><h1>{t(sistema.nome)}</h1><p>{t(sistema.dica)}</p></div>}

          {abasDaArea && (
            <nav className="abas" data-guia="abas" role="tablist" aria-label={area === "ativo" ? t("Análises de {ativo}", { ativo }) : t("Mercado")}
                 onKeyDown={teclasDeGrupo('[role="tab"]', true)}>
              {abasDaArea.map((a) => (
                <button key={a.id} role="tab" className="aba" aria-selected={pagina === a.id} tabIndex={pagina === a.id ? 0 : -1}
                        title={t(a.dica)} onClick={() => setPagina(a.id)}>{t(a.nome)}</button>
              ))}
            </nav>
          )}

          <LimiteErro key={`${pagina}|${ativo}`}>
            <Suspense fallback={<div className="carregando">{t("Abrindo a tela…")}</div>}>
              {pagina === "visao" && (
                <div className="grade-paineis">
                  <div className="col-7"><PainelCapital ticker={ativo} /></div>
                  <div className="col-5"><PainelMedo ticker={ativo} /></div>
                  <div className="col-12"><PainelEstudoMedo ticker={ativo} /></div>
                  <div className="col-12"><PainelRisco ticker={ativo} /></div>
                </div>
              )}
              {pagina === "grafico" && <AbaGrafico key={ativo} ticker={ativo} tema={tema} agendar={admin} />}
              {pagina === "rsi" && <AbaRsi key={ativo} ticker={ativo} tema={tema} />}
              {pagina === "liquidez" && <AbaLiquidez key={ativo} ticker={ativo} tema={tema} />}
              {pagina === "setups" && <AbaSetups key={ativo} ticker={ativo} tema={tema} />}
              {pagina === "gestao" && <AbaGestaoRisco key={ativo} ticker={ativo} />}
              {pagina === "valor" && <AbaValorMercado abrir={abrir} />}
              {pagina === "rastreador" && <AbaRastreador abrir={abrir} />}
              {pagina === "macro" && <AbaMacro />}
              {pagina === "mundo" && <AbaMundo />}
              {pagina === "radar" && <AbaRadar abrir={abrir} />}
              {pagina === "sopr" && <AbaSopr tema={tema} />}
              {pagina === "cripto" && <AbaCriptoVivo tema={tema} admin={admin} />}
              {pagina === "carteiras" && <AreaCarteiras cid={cart} setCid={setCart} abrir={abrir} admin={admin} />}
              {pagina === "seguranca" && <AbaSeguranca admin={admin} />}
              {admin && pagina === "agenda" && <AbaAgenda abrirBilhetes={() => { setTipoBilhete("analise"); setPagina("bilhetes"); }} />}
              {admin && pagina === "bilhetes" && <AbaBilhetes tipoInicial={tipoBilhete} />}
              {admin && pagina === "admin" && <AbaAdmin eu={usuario} />}
              {pagina === "conta" && <MinhaConta u={usuario} />}
              {pagina === "uso" && <AbaTempoUso sessaoMin={contador.sessaoMin} />}
              {pagina === "alertas" && (
                <>
                  <PaginaAlertas abrir={abrir} irCarteira={(c) => { setCart(c); setPagina("carteiras"); }} />
                  <PainelAvisosRastreador abrir={abrir} />
                  <PainelEmailAlertas email={usuario.email} />
                </>
              )}
            </Suspense>
          </LimiteErro>
          {guia && <Guia papel={usuario.papel} fechar={fecharGuia} irAtivo={guiaNoAtivo} setGaveta={setGaveta} />}
          {contador.aviso && <AvisoUso texto={contador.aviso} fechar={contador.fechar} adiar={contador.adiar} />}
          {alertas.novos && <AvisoAlertas avisos={alertas.novos} fechar={alertas.fechar} ver={() => setPagina("alertas")} />}
          {alertasR.novos && <AvisoRastreadorNaTela avisos={alertasR.novos} fechar={alertasR.fechar} ver={() => setPagina("alertas")} />}

          <footer className="rodape">
            {t("Análise Gráfica · dados públicos (Yahoo Finance, Nasdaq, SEC EDGAR, FINRA, Fed, BLS, FRED, Coinbase, Binance, BGeometrics, alternative.me, Deribit, DefiLlama, Banco Central do Brasil, índice GPR) · estimativas estatísticas, não recomendação de investimento.")}
          </footer>
        </div>
      </div>
    </ProvedorDica>
  );
}
