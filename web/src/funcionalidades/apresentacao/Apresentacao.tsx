// Apresentação (pedido do usuário, 20/12/2026): um mini-site que abre TODA VEZ que o app abre, antes da entrada.
// A ideia: o peixe pequeno segue o tubarão; o app segue o capital grande. A abertura é um mar de verdade (mar.ts, em
// WebGL): o tubarão sai da neblina com o peixe pequeno, e a régua de profundidade à esquerda põe as 7 janelas do painel "Para onde
// o capital está indo" na água — 1 dia na superfície, 10 anos no fundo —, com as partículas de cada profundidade correndo
// na direção do saldo de demonstração. A página conta, com os números publicados nos docs, o que o app mede e o que ele
// mostra quando NÃO há vantagem.
// Sessão 45 ("deixe mais fluido, fontes mais profissionais, o mar mais realista"): o mar em WebGL no lugar das faixas, a
// Source Serif 4 nos títulos e a Libre Franklin no texto (no lugar da Archivo), e o movimento preso à rolagem e ao quadro.
// Regras: nada inventado (fatos do README, docs/defesa_tecnica.md e docs/funcionalidades.md); toda ilustração com dado é
// "dados de demonstração"; movimento só com WebGL, CSS e a Web Animations API (sem dependência nova), parado fora da tela e
// desligado com "reduzir movimento"; tokens e temas do próprio app; textos com t()/tt() e a versão em inglês.
import { useEffect, useRef, useState, type CSSProperties, type MouseEvent, type RefObject } from "react";
import { PERIODOS, ROTULO, type Periodo } from "../../api/tipos";
import { tt, useIdioma, type Idioma } from "../../util/idioma";
import { Logo } from "../acesso/Entrada";
import { FAIXAS } from "../medo/PainelMedo";
import { SEGUIDOR, TUBARAO } from "./formas";
import type { Banda, Mar } from "./mar";
import "./apresentacao.css";

/** O nome na tela. A cópia pública troca só esta constante (e o rodapé). */
const MARCA = "Análise Gráfica";
const SAIDA = "cubic-bezier(0.16, 1, 0.3, 1)";   // saída exponencial: rápida no começo, assenta devagar

/** Os dias de cada janela: a régua usa o log dos dias, então o salto entre 1 mês e 6 meses fica visível (a "termoclina":
 *  o barulho do dia em cima, o capital que fica embaixo). */
const DIAS: Record<Periodo, number> = { "1d": 1, "1s": 7, "1m": 30, "6m": 182, "1a": 365, "5a": 1825, "10a": 3650 };
const posicao = (p: Periodo) => Math.log10(DIAS[p]) / Math.log10(DIAS["10a"]);   // 0 (1 dia) → 1 (10 anos)

/** Saldo de DEMONSTRAÇÃO de cada janela (% do financeiro), na ordem da régua: da superfície para o fundo. */
const CAMADAS: { p: Periodo; saldo: number }[] = [
  { p: "1d", saldo: 6.4 }, { p: "1s", saldo: -3.1 }, { p: "1m", saldo: 11.8 }, { p: "6m", saldo: 4.2 },
  { p: "1a", saldo: -2.6 }, { p: "5a", saldo: 7.9 }, { p: "10a", saldo: 9.3 },
];
const CAMADA = Object.fromEntries(CAMADAS.map((c) => [c.p, c])) as Record<Periodo, (typeof CAMADAS)[number]>;
/** Velocidade da corrente (alturas da tela por segundo): o lado é o do saldo; mais funda, mais lenta; mais saldo, mais rápida. */
const VELOCIDADE = CAMADAS.map((c) => Math.sign(c.saldo) * (0.006 + 0.032 * Math.pow(1 - posicao(c.p), 1.5)) * (0.55 + Math.abs(c.saldo) / 14));

/** A silhueta do logo (a mesma do favicon), em coordenadas de 32 × 32. */
const PEIXE = "M5 20c5-9 13-11 22-6-6 0-9 2-11 6-3-2-7-2-11 0z";

const PASSOS = [
  tt("Testamos 15 figuras gráficas clássicas em 5 combinações de mercado e tempo gráfico: 75 testes. Cada um pergunta se, depois da figura, o preço toca +2 ATR antes de −2 ATR, dentro de 20 barras, com frequência diferente da de um dia qualquer."),
  tt("Sem correção, 6 pareciam funcionar — algumas ao contrário do que dizem os livros: o OCO em cripto subiu primeiro em 59% dos casos."),
  tt("Com a correção para comparações múltiplas (Benjamini-Hochberg) e a exigência de valer nas duas metades do histórico, ficaram 2, as duas no sentido da leitura clássica. As outras 4 eram acaso."),
  tt("Nos setups, o mesmo filtro. Em NVDA, o IFR 2 de Connors acertou 78% em 82 operações: p = 0,036 sozinho, mas q = 0,90 entre os 48 testes (24 setups × 2 lados). Em NVDA e em BTC, nenhum dos 48 bateu o acaso."),
];
const CONTAGEM = [
  { n: 75, r: tt("testes") },
  { n: 6, r: tt("pareciam funcionar") },
  { n: 2, r: tt("de 75 ficaram") },
  { n: 0, r: tt("de 48 bateram o acaso") },
];

const INSTRUMENTOS: { nome: string; texto: string; visual?: "medo" | "formula" }[] = [
  { nome: tt("Risco × retorno"), texto: tt("Sharpe, Sortino, Calmar, Omega, Ulcer Index, Information Ratio e a queda máxima do ativo, lado a lado.") },
  { nome: tt("Medo × ganância"), texto: tt("Um índice de 0 a 100 sobre o próprio ativo e o estudo do que o preço fez depois de cada extremo, contra um dia qualquer."), visual: "medo" },
  { nome: tt("Gráfico completo"), texto: tt("O histórico inteiro em cada tempo gráfico, as 15 figuras clássicas com a taxa-base ao lado, regiões de liquidez e topos e fundos iguais.") },
  { nome: tt("Setups"), texto: tt("24 setups de regras públicas, nos dois lados, com custo por operação e o teste contra o acaso.") },
  { nome: tt("Rastreador"), texto: tt("Uma linguagem de fórmulas própria, sem eval: quem passa agora e como a regra se saiu contra a taxa-base."), visual: "formula" },
  { nome: tt("Liquidez, carteiras e alertas"), texto: tt("Regiões de liquidez e o livro de ofertas do cripto; carteiras com o nome que você quiser; alertas de média, preço-alvo, suporte e resistência, região e extremo do medo, também por e-mail.") },
];
/** A fórmula de exemplo do próprio Rastreador (AbaRastreador.INICIAL). É código: não se traduz. */
const FORMULA = "ifr(14) < 30 e fechamento > mm(fechamento, 200)";

const MERCADOS = [
  { nome: tt("Ações e ETFs dos EUA"), nota: tt("em US$, no pregão da NYSE") },
  { nome: "B3", nota: tt("ações, FIIs, ETFs e BDRs, em R$") },
  { nome: tt("Cripto"), nota: tt("24 horas, todos os dias") },
  { nome: tt("Câmbio"), nota: tt("pares de moedas e o DXY, sem volume na fonte") },
];

const REGRAS = [
  { titulo: tt("Nada olha o futuro."), texto: tt("Cada sinal é datado no dia em que seria conhecido.") },
  { titulo: tt("Probabilidade só contra a taxa-base."), texto: tt("Validada fora da amostra e corrigida para comparações múltiplas.") },
  { titulo: tt("Falha isolada."), texto: tt("Cada painel tem a sua própria consulta: uma fonte fora do ar vira aviso só ali.") },
  { titulo: tt("Não é recomendação."), texto: tt("O app descreve dados e condições. Nunca diz compre ou venda.") },
];

// ------------------------------------------------------------------------------------------------ peças de apoio
/** Cardume em filotaxia (ângulo de ouro) dentro de uma elipse: espalha sem padrão. A posição não significa nada. */
function cardume(n: number) {
  const c = 104 / Math.sqrt(n);
  return Array.from({ length: n }, (_, i) => {
    const r = c * Math.sqrt(i + 0.5), a = i * 2.399963;
    return { x: 240 + 1.55 * r * Math.cos(a), y: 160 + r * Math.sin(a), giro: ((i * 37) % 17) - 8 };
  });
}
const C75 = cardume(75), C48 = cardume(48);
const APARENTES = [70, 74, 12, 31, 45, 58];   // os 6 que "pareciam funcionar"
const FICAM = [70, 74];                       // canal de alta (cripto) e topo duplo (ações)
const IFR = 44;                               // IFR 2 de Connors em NVDA, entre os 48

function useMovimentoReduzido() {
  const consulta = "(prefers-reduced-motion: reduce)";
  const [r, setR] = useState(() => typeof matchMedia === "function" && matchMedia(consulta).matches);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const m = matchMedia(consulta);
    const mudou = () => setR(m.matches);
    m.addEventListener("change", mudou);
    return () => m.removeEventListener("change", mudou);
  }, []);
  return r;
}

/** Vira `true` uma vez, quando o elemento entra na tela. */
function useRevelar<T extends Element>(margem = "0px 0px -12% 0px"): [RefObject<T>, boolean] {
  const ref = useRef<T>(null);
  const [visto, setVisto] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (typeof IntersectionObserver !== "function") { setVisto(true); return; }
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setVisto(true); io.disconnect(); } }, { rootMargin: margem });
    io.observe(el);
    return () => io.disconnect();
  }, [margem]);
  return [ref, visto];
}

/** Composição: palavra de 1 ou 2 letras ("o", "e", "do", "no") não fica sozinha no fim da linha — gruda na seguinte com um
 *  espaço que não quebra. Só na tela: a chave do dicionário continua com o espaço comum. */
const amarrar = (s: string) => s.replace(/(?<=^|\s)(\S{1,2}) (?=\S)/g, "$1\u00a0");

function formatar(v: number, idioma: Idioma) {
  const s = new Intl.NumberFormat(idioma === "en" ? "en-US" : "pt-BR", {
    minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero",
  }).format(v);
  return `${s.replace("-", "−")}%`;
}

function Seta() {
  return (
    <svg className="ap-seta" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
      <path d="M3 8h9.5M8.5 3.5 13 8l-4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** Seta pequena do lado do saldo (desenhada: a fonte só tem o recorte latino). */
function SetaLado({ compra }: { compra: boolean }) {
  return (
    <svg className="ap-seta-lado" viewBox="0 0 12 8" width="12" height="8" aria-hidden="true">
      <path d={compra ? "M1 4h9M7 1l3 3-3 3" : "M11 4H2M5 1 2 4l3 3"} fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** Um número que corre até o valor novo (em vez de trocar de repente). */
function NumeroAnimado({ valor, reduzido }: { valor: number; reduzido: boolean }) {
  const [mostrado, setMostrado] = useState(valor);
  const atual = useRef(valor);
  useEffect(() => {
    if (reduzido) { atual.current = valor; setMostrado(valor); return; }
    const de = atual.current, inicio = performance.now(), duracao = 900;
    let id = 0;
    const passo = (agora: number) => {
      const k = Math.min(1, (agora - inicio) / duracao);
      atual.current = de + (valor - de) * (1 - Math.pow(1 - k, 4));
      setMostrado(Math.round(atual.current));
      if (k < 1) id = requestAnimationFrame(passo);
    };
    id = requestAnimationFrame(passo);
    return () => cancelAnimationFrame(id);
  }, [valor, reduzido]);
  return <>{mostrado}</>;
}

// ------------------------------------------------------------------------------------------------ abertura: o mar
/** A entrada da cena (0 → 1 em ~3 s): a luz sobe e o tubarão sai da neblina. */
const entrada = (t: number) => { const k = Math.min(1, Math.max(0, (t - 0.1) / 3.1)); return 1 - Math.pow(1 - k, 3); };

type EstadoMar = "iniciando" | "pronto" | "sem-gl";

/** Liga a cena: mede o herói (canvas, régua, lugar do tubarão), roda o laço de quadros só com o herói na tela e a aba
 *  visível, faz a cena descer com a rolagem e o texto subir devagar. Devolve a limpeza. */
function animarMar(mar: Mar, el: HTMLElement, canvas: HTMLCanvasElement, txt: HTMLElement | null, reduzido: boolean,
                   setEstado: (e: EstadoMar) => void) {
  let bandas: Banda[] = [];
  let tubarao = { x: 0.69, y: 0.62, largura: 0.58 };
  const medir = () => {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    // a água é macia: até 1,5× a densidade da tela e no máximo ~1,9 milhão de pixels por quadro
    const escala = Math.min(window.devicePixelRatio || 1, 1.5);
    let w = r.width * escala, h = r.height * escala;
    const k = Math.min(1, Math.sqrt(1_900_000 / (w * h)));
    w = Math.round(w * k); h = Math.round(h * k);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    // as correntes ficam exatamente na altura dos rótulos da régua, em qualquer layout
    bandas = Array.from(el.querySelectorAll<HTMLElement>(".ap-sonda li")).map((li, i) => {
      const b = li.getBoundingClientRect();
      return { y: (b.top + b.height / 2 - r.top) / r.height, v: VELOCIDADE[i] };
    });
    const aspecto = r.width / r.height;
    tubarao = aspecto < 0.85
      ? { x: 0.93, y: 0.8, largura: 1.0 }   // celular: entra pela direita (focinho depois dos rótulos da régua, rabo cortado)
      : { x: 0.705, y: 0.62, largura: Math.min(0.56, 1.1 / aspecto) }; // computador: à direita do título
  };

  let rodando = false, visivel = true, id = 0, ultimo = 0, tempo = 0, prof = 0, luz = 0, alvoLuz = 0, primeiro = true;
  const parar = () => { rodando = false; cancelAnimationFrame(id); };
  const pintar = (q: Parameters<Mar["desenhar"]>[0]) => {
    mar.desenhar(q);
    if (mar.perdido()) { parar(); setEstado("sem-gl"); return; }
    if (primeiro) { primeiro = false; setEstado("pronto"); }
  };
  const parado = () => pintar({ tempo: 9, entrada: 1, profundidade: 0, luzX: 0, bandas, tubarao });
  const quadro = (agora: number) => {
    const dt = Math.min(0.05, Math.max(0, (agora - ultimo) / 1000));
    ultimo = agora; tempo += dt;
    const r = el.getBoundingClientRect();
    const alvoProf = Math.min(1, Math.max(0, -r.top / Math.max(1, r.height)));
    prof += (alvoProf - prof) * (1 - Math.exp(-dt * 7));      // a descida segue a rolagem com um leve atraso
    luz += (alvoLuz - luz) * (1 - Math.exp(-dt * 2.2));
    pintar({ tempo: 6 + tempo, entrada: entrada(tempo), profundidade: prof, luzX: luz, bandas, tubarao });
    if (txt) {
      txt.style.transform = `translate3d(0, ${(prof * 72).toFixed(2)}px, 0)`;
      txt.style.opacity = (1 - Math.min(1, prof * 1.25)).toFixed(3);
    }
    if (rodando) id = requestAnimationFrame(quadro);
  };
  const ligar = () => { if (rodando) return; rodando = true; ultimo = performance.now(); id = requestAnimationFrame(quadro); };
  const avaliar = () => { if (!reduzido && visivel && !document.hidden) ligar(); else parar(); };

  medir();
  if (reduzido) parado();
  const ro = typeof ResizeObserver === "function"
    ? new ResizeObserver(() => {
        medir();
        if (reduzido) parado();
        else if (!rodando) pintar({ tempo: 6 + tempo, entrada: entrada(tempo), profundidade: prof, luzX: luz, bandas, tubarao });
      })
    : null;
  ro?.observe(el);
  const io = typeof IntersectionObserver === "function"
    ? new IntersectionObserver(([e]) => { visivel = e.isIntersecting; avaliar(); })
    : null;
  io?.observe(el);
  document.addEventListener("visibilitychange", avaliar);
  const fino = typeof matchMedia === "function" && matchMedia("(pointer: fine)").matches;
  const aoMover = (e: PointerEvent) => { alvoLuz = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2; };
  if (fino && !reduzido) window.addEventListener("pointermove", aoMover, { passive: true });
  avaliar();
  return () => {
    parar(); ro?.disconnect(); io?.disconnect();
    document.removeEventListener("visibilitychange", avaliar);
    window.removeEventListener("pointermove", aoMover);
    if (txt) { txt.style.transform = ""; txt.style.opacity = ""; }
    mar.destruir();
  };
}

function useMar(heroi: RefObject<HTMLElement>, tela: RefObject<HTMLCanvasElement>, texto: RefObject<HTMLElement>, reduzido: boolean) {
  const [estado, setEstado] = useState<EstadoMar>("iniciando");
  useEffect(() => {
    const el = heroi.current, canvas = tela.current, txt = texto.current;
    if (!el || !canvas) return;
    let desfazer: (() => void) | null = null, cancelado = false;
    // o shader vem sob demanda: até ele chegar, o fundo em CSS já é o mesmo mar, parado
    import("./mar").then(({ criarMar }) => {
      if (cancelado) return;
      const mar = criarMar(canvas);
      if (!mar) { setEstado("sem-gl"); return; }
      desfazer = animarMar(mar, el, canvas, txt, reduzido, setEstado);
    }).catch(() => { if (!cancelado) setEstado("sem-gl"); });
    return () => { cancelado = true; desfazer?.(); };
  }, [heroi, tela, texto, reduzido]);
  return estado;
}

function Heroi({ entrar, reduzido }: { entrar: () => void; reduzido: boolean }) {
  const { t, idioma } = useIdioma();
  const heroi = useRef<HTMLElement>(null);
  const tela = useRef<HTMLCanvasElement>(null);
  const texto = useRef<HTMLDivElement>(null);
  const estado = useMar(heroi, tela, texto, reduzido);

  // a abertura do texto: as palavras do título sobem e ganham foco, depois o lide, os botões e as leituras da régua,
  // de cima para baixo. O conteúdo existe desde o primeiro quadro (sem JS ou com "reduzir movimento", fica parado).
  useEffect(() => {
    const el = heroi.current;
    if (!el || reduzido || typeof el.animate !== "function") return;
    const anims: Animation[] = [];
    el.querySelectorAll<HTMLElement>(".ap-palavra").forEach((p, i) => anims.push(p.animate(
      [{ opacity: 0, transform: "translateY(0.42em)", filter: "blur(8px)" }, { opacity: 1, transform: "none", filter: "blur(0)" }],
      { duration: 1250, delay: 180 + i * 75, easing: SAIDA, fill: "backwards" })));
    el.querySelectorAll<HTMLElement>(".ap-heroi-revela").forEach((p, i) => anims.push(p.animate(
      [{ opacity: 0, transform: "translateY(14px)" }, { opacity: 1, transform: "none" }],
      { duration: 1100, delay: 620 + i * 120, easing: SAIDA, fill: "backwards" })));
    el.querySelectorAll<HTMLElement>(".ap-sonda li").forEach((li, i) => anims.push(li.animate(
      [{ opacity: 0, transform: "translate(-10px, -50%)" }, { opacity: 1, transform: "translate(0, -50%)" }],
      { duration: 900, delay: 900 + i * 95, easing: SAIDA, fill: "backwards" })));
    return () => anims.forEach((a) => a.cancel());
  }, [reduzido, idioma]);

  const irParaComoFunciona = (e: MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();   // a URL do app usa ?ativo=&aba=; não suja com #
    document.getElementById("ap-capital")?.scrollIntoView({ behavior: reduzido ? "auto" : "smooth", block: "start" });
  };

  const titulo = amarrar(t("Siga o capital grande.")).split(" ");
  return (
    <section className="ap-heroi" ref={heroi} aria-labelledby="ap-titulo" data-mar={estado}>
      <canvas className="ap-mar" ref={tela} aria-hidden="true" />
      {estado === "sem-gl" && (
        <svg className="ap-mar-parado" viewBox="0 0 1024 512" aria-hidden="true">
          <g transform="translate(1024 0) scale(-1 1)"><path d={TUBARAO} /><path d={SEGUIDOR} /></g>
        </svg>
      )}
      <ol className="ap-sonda" aria-hidden="true">
        {CAMADAS.map((c) => (
          <li key={c.p} style={{ "--pos": posicao(c.p) } as CSSProperties} data-lado={c.saldo >= 0 ? "compra" : "venda"}>
            <span className="ap-sonda-prazo">{t(ROTULO[c.p])}</span>
            <span className="ap-sonda-saldo num">{formatar(c.saldo, idioma)}<SetaLado compra={c.saldo >= 0} /></span>
          </li>
        ))}
      </ol>
      <div className="ap-heroi-texto" ref={texto}>
        <h1 id="ap-titulo" className="ap-titulo">
          {titulo.map((p, i) => <span key={i}><span className="ap-palavra">{p}</span>{i < titulo.length - 1 ? " " : ""}</span>)}
        </h1>
        <p className="ap-lide ap-heroi-revela">
          {t("{marca} estima o saldo do capital grande em sete janelas, de 1 dia a 10 anos, e põe ao lado o risco, o medo do mercado e o gráfico inteiro. Quando não há vantagem estatística, a tela diz.", { marca: MARCA })}
        </p>
        <div className="ap-acoes ap-heroi-revela">
          {/* autoFocus: Enter já entra; quem lê com teclado começa aqui */}
          <button type="button" className="ap-botao ap-claro" onClick={entrar} autoFocus>
            {t("Entrar")} <Seta />
          </button>
          <a className="ap-botao ap-fantasma-agua" href="#ap-capital" onClick={irParaComoFunciona}>{t("Como funciona")}</a>
        </div>
      </div>
      <p className="ap-heroi-legenda">
        {t("Ilustração. A régua à esquerda põe cada janela numa profundidade, de 1 dia na superfície a 10 anos no fundo; as partículas correm para a direita onde o saldo é comprador e para a esquerda onde é vendedor. Dados de demonstração.")}
      </p>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ painel das 7 janelas
function PainelDemonstracao() {
  const { t, idioma } = useIdioma();
  const [ref, visto] = useRevelar<HTMLElement>();
  const max = Math.max(...CAMADAS.map((c) => Math.abs(c.saldo))) * 1.08;
  return (
    <figure className="ap-painel ap-surge" ref={ref} data-revelado={visto ? "" : undefined}>
      <header>
        <h3>{t("Para onde o capital está indo")}</h3>
        <p>{t("Saldo comprador − vendedor estimado (BVC) em % do financeiro negociado em cada período")}</p>
      </header>
      <div className="ap-painel-eixo" aria-hidden="true"><span>{t("← venda")}</span><span>{t("compra →")}</span></div>
      <table className="ap-barras" aria-label={t("Saldo por período")}>
        <thead className="ap-so-leitor"><tr><th scope="col">{t("Janela")}</th><th scope="col">{t("Saldo")}</th></tr></thead>
        <tbody>
          {PERIODOS.map((p, i) => {
            const c = CAMADA[p];
            const metade = (Math.abs(c.saldo) / max) * 50;
            return (
              <tr key={p} style={{ "--i": i } as CSSProperties}>
                <th scope="row">{t(ROTULO[p])}</th>
                <td className="ap-trilho-barra" aria-hidden="true">
                  <i className={c.saldo >= 0 ? "compra" : "venda"}
                     style={c.saldo >= 0 ? { left: "50%", width: `${metade}%` } : { right: "50%", width: `${metade}%` }} />
                </td>
                <td className="ap-valor num">{formatar(c.saldo, idioma)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="ap-legenda-painel">
        <span><i className="compra" />{t("saldo comprador")}</span>
        <span><i className="venda" />{t("saldo vendedor")}</span>
      </div>
      <figcaption>{t("Dados de demonstração.")}</figcaption>
    </figure>
  );
}

// ------------------------------------------------------------------------------------------------ correção (cardume)
function Peixinho({ x, y, giro, estado, i }: { x: number; y: number; giro: number; estado?: string; i: number }) {
  return (
    <g transform={`translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${giro}) scale(0.72) translate(-16 -15.5)`}>
      <path d={PEIXE} className="ap-peixinho" data-e={estado} style={{ "--i": i } as CSSProperties} />
    </g>
  );
}

function RotuloPeixe({ x, y, acima, linhas, visivel }: { x: number; y: number; acima: boolean; linhas: string[]; visivel: boolean }) {
  const y0 = acima ? y - 26 : y + 34;
  return (
    <g className="ap-rotulo-peixe" data-visivel={visivel ? "" : undefined}>
      <line x1={x} x2={x} y1={acima ? y - 9 : y + 9} y2={acima ? y0 + 6 : y0 - 13} />
      {linhas.map((l, k) => (
        <text key={l} x={x} y={acima ? y0 - (linhas.length - 1 - k) * 15 : y0 + k * 15} textAnchor="middle" className={k === 0 ? "forte" : undefined}>{l}</text>
      ))}
    </g>
  );
}

function Correcao({ reduzido }: { reduzido: boolean }) {
  const { t } = useIdioma();
  const raiz = useRef<HTMLDivElement>(null);
  const [passo, setPasso] = useState(0);
  const [ifr, setIfr] = useState<0 | 1 | 2>(0);   // 0 apagado, 1 aceso (p sozinho), 2 depois da correção (q)

  // o passo ativo é o do parágrafo que cruza a linha a ~60% da altura da tela: no computador o palco fica ao lado;
  // no celular ele fica preso no topo, e o parágrafo só é lido abaixo dele
  useEffect(() => {
    const el = raiz.current;
    if (!el || typeof IntersectionObserver !== "function") return;
    const io = new IntersectionObserver((es) => {
      for (const e of es) {
        const n = (e.target.closest(".ap-passo") as HTMLElement | null)?.dataset.passo;
        if (e.isIntersecting && n !== undefined) setPasso(Number(n));
      }
    }, { rootMargin: "-58% 0px -40% 0px" });
    el.querySelectorAll(".ap-passo p").forEach((p) => io.observe(p));
    return () => io.disconnect();
  }, []);

  // o IFR 2 acende sozinho (p = 0,036) e apaga quando entra na conta dos 48 (q = 0,90)
  useEffect(() => {
    if (passo !== 3) { setIfr(0); return; }
    if (reduzido) { setIfr(2); return; }
    setIfr(1);
    const id = window.setTimeout(() => setIfr(2), 1800);
    return () => window.clearTimeout(id);
  }, [passo, reduzido]);

  const estado75 = (i: number) => {
    if (passo === 1 && APARENTES.includes(i)) return "aceso";
    if (passo >= 2 && FICAM.includes(i)) return "fica";
    if (passo >= 2 && APARENTES.includes(i)) return "afunda";
    return undefined;
  };
  const conta = CONTAGEM[passo];
  const [canal, topo] = FICAM.map((i) => C75[i]);
  const pIfr = C48[IFR];

  return (
    <section className="ap-secao ap-correcao" aria-labelledby="ap-correcao-titulo">
      <div className="ap-recipiente">
        <h2 id="ap-correcao-titulo" className="ap-h2 ap-surge">{amarrar(t("Quando não há vantagem, a tela diz."))}</h2>
        <div className="ap-correcao-grade" ref={raiz}>
          <div className="ap-passos">
            {PASSOS.map((p, i) => (
              <div key={p} className="ap-passo" data-passo={i} data-ativo={passo === i ? "" : undefined}><p>{t(p)}</p></div>
            ))}
          </div>
          <div className="ap-palco" aria-hidden="true">
            <div className="ap-palco-fixo">
              <div className="ap-contagem">
                <span className="ap-contagem-n num"><NumeroAnimado valor={conta.n} reduzido={reduzido} /></span>
                <span className="ap-contagem-r" key={passo}>{t(conta.r)}</span>
              </div>
              <svg className="ap-cardume" viewBox="0 0 480 320" data-passo={passo}>
                <g className="ap-grupo" data-visivel={passo < 3 ? "" : undefined}>
                  {C75.map((f, i) => <Peixinho key={i} {...f} i={APARENTES.indexOf(i)} estado={estado75(i)} />)}
                  <RotuloPeixe x={canal.x} y={canal.y} acima visivel={passo === 2}
                               linhas={[t("Canal de alta"), t("12 criptos, diário · q < 0,001")]} />
                  <RotuloPeixe x={topo.x} y={topo.y} acima={false} visivel={passo === 2}
                               linhas={[t("Topo duplo"), t("25 ações, diário · q = 0,054")]} />
                </g>
                <g className="ap-grupo" data-visivel={passo === 3 ? "" : undefined}>
                  {C48.map((f, i) => <Peixinho key={i} {...f} i={0} estado={i === IFR ? (ifr === 1 ? "aceso" : undefined) : undefined} />)}
                  <RotuloPeixe x={pIfr.x} y={pIfr.y} acima visivel={passo === 3 && ifr > 0}
                               linhas={ifr === 2
                                 ? [t("IFR 2 · NVDA"), t("p = 0,036 sozinho"), t("q = 0,90 entre os 48")]
                                 : [t("IFR 2 · NVDA"), t("p = 0,036 sozinho")]} />
                </g>
              </svg>
              <p className="ap-palco-legenda">{t("Cada peixe é um teste. A posição no cardume não tem significado.")}</p>
            </div>
          </div>
        </div>
        <p className="ap-auc ap-surge">{amarrar(t("Os sinais clássicos de exaustão ficaram em AUC 0,51, onde 0,50 é o acaso: não preveem reversão."))}</p>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ instrumentos
function Termometro() {
  const { t } = useIdioma();
  const [ref, visto] = useRevelar<HTMLDivElement>();
  return (
    <div className="ap-termo" ref={ref} data-revelado={visto ? "" : undefined}>
      <div className="ap-termo-escala" aria-hidden="true">
        <div className="ap-termo-faixas">{FAIXAS.map((f) => <i key={f.nome} style={{ flexGrow: f.ate - f.de, background: f.cor }} />)}</div>
        <div className="ap-termo-agulha"><i /></div>
      </div>
      <div className="ap-termo-leitura"><strong>{t("Ganância")}</strong> <span className="num">62</span> <span className="ap-apagado">· {t("Dados de demonstração.")}</span></div>
    </div>
  );
}

function Formula() {
  const [ref, visto] = useRevelar<HTMLDivElement>();
  return (
    <div className="ap-formula" ref={ref} data-revelado={visto ? "" : undefined} translate="no">
      <code><span className="ap-formula-texto">{FORMULA}</span></code>
    </div>
  );
}

function Instrumentos() {
  const { t } = useIdioma();
  return (
    <section className="ap-secao ap-instrumentos" aria-labelledby="ap-instrumentos-titulo">
      <div className="ap-recipiente">
        <h2 id="ap-instrumentos-titulo" className="ap-h2 ap-surge">{amarrar(t("Risco, medo e o gráfico inteiro, no mesmo lugar."))}</h2>
        <ul className="ap-indice">
          {INSTRUMENTOS.map((x) => (
            <li key={x.nome} className="ap-surge">
              <h3>{t(x.nome)}</h3>
              <div className="ap-indice-corpo">
                <p>{t(x.texto)}</p>
                {x.visual === "medo" && <Termometro />}
                {x.visual === "formula" && <Formula />}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Mercados() {
  const { t } = useIdioma();
  return (
    <section className="ap-secao ap-mercados" aria-labelledby="ap-mercados-titulo">
      <div className="ap-recipiente">
        <h2 id="ap-mercados-titulo" className="ap-h2 ap-surge">{amarrar(t("Cada mercado com a sua moeda, o seu pregão e o seu calendário."))}</h2>
        <ul className="ap-mercados-lista">
          {MERCADOS.map((m) => (
            <li key={m.nome} className="ap-surge">
              <span className="ap-mercado-nome"><span>{t(m.nome)}</span></span>
              <span className="ap-mercado-nota">{t(m.nota)}</span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Regras() {
  const { t } = useIdioma();
  return (
    <section className="ap-secao ap-regras" aria-labelledby="ap-regras-titulo">
      <div className="ap-recipiente">
        <h2 id="ap-regras-titulo" className="ap-h2 ap-surge">{amarrar(t("Regras que não se quebram."))}</h2>
        <ul className="ap-regras-lista">
          {REGRAS.map((r) => <li key={r.titulo} className="ap-surge"><h3>{t(r.titulo)}</h3><p>{t(r.texto)}</p></li>)}
        </ul>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ página
export function Apresentacao({ entrar }: { entrar: () => void }) {
  const { t, idioma, setIdioma } = useIdioma();
  const reduzido = useMovimentoReduzido();
  const raiz = useRef<HTMLDivElement>(null);
  const topo = useRef<HTMLDivElement>(null);
  const [saiuDoTopo, setSaiuDoTopo] = useState(false);
  const [sobreAgua, setSobreAgua] = useState(true);

  useEffect(() => {
    document.title = MARCA;
    // o tema escolhido mora em Principal; aqui (antes da entrada) ele já vale para a apresentação e a tela de entrada
    let tema = "auto";
    try { tema = localStorage.getItem("analisegrafica-tema") ?? "auto"; } catch { /* armazenamento indisponível */ }
    const raiz = document.documentElement;
    if (tema === "light" || tema === "dark") raiz.setAttribute("data-theme", tema); else raiz.removeAttribute("data-theme");
  }, []);

  // a barra tem três estados: transparente no topo, vidro escuro quando há água por baixo dela (o herói, a
  // correção e o fecho) e papel sobre as seções claras
  useEffect(() => {
    const a = topo.current, r = raiz.current;
    if (!a || !r || typeof IntersectionObserver !== "function") return;
    const io1 = new IntersectionObserver(([e]) => setSaiuDoTopo(!e.isIntersecting));
    io1.observe(a);
    const agua = r.querySelectorAll(".ap-heroi, .ap-correcao, .ap-fecho");
    const sob = new Set<Element>();
    let io2: IntersectionObserver | null = null;
    // a faixa observada é a própria barra (os 64 px do topo da janela); muda com a altura da janela
    const montar = () => {
      io2?.disconnect();
      sob.clear();
      const obs = new IntersectionObserver((es) => {
        for (const e of es) { if (e.isIntersecting) sob.add(e.target); else sob.delete(e.target); }
        setSobreAgua(sob.size > 0);
      }, { rootMargin: `0px 0px ${-Math.max(0, window.innerHeight - 64)}px 0px` });
      agua.forEach((el) => obs.observe(el));
      io2 = obs;
    };
    montar();
    let espera = 0;
    const aoRedimensionar = () => { window.clearTimeout(espera); espera = window.setTimeout(montar, 150); };
    window.addEventListener("resize", aoRedimensionar);
    return () => {
      io1.disconnect(); io2?.disconnect();
      window.clearTimeout(espera);
      window.removeEventListener("resize", aoRedimensionar);
    };
  }, []);
  const barra = !saiuDoTopo ? "topo" : sobreAgua ? "agua" : "papel";

  return (
    <div className="ap" ref={raiz} data-movimento={reduzido ? "reduzido" : undefined}>
      <div className="ap-sentinela" ref={topo} aria-hidden="true" />
      <header className="ap-barra" data-estado={barra}>
        <div className="ap-marca"><Logo tamanho={26} /><span>{MARCA}</span></div>
        <div className="ap-barra-acoes">
          <div className="ap-idioma" role="group" aria-label={t("Idioma")}>
            {([["pt", "PT", "Português"], ["en", "EN", "Inglês"]] as const).map(([id, sigla, nome]) => (
              <button key={id} type="button" aria-pressed={idioma === id} onClick={() => setIdioma(id)}
                      title={t(nome)} lang={id === "en" ? "en" : "pt-BR"}>{sigla}</button>
            ))}
          </div>
          <button type="button" className="ap-botao ap-barra-entrar ap-pequeno" onClick={entrar}>{t("Entrar")}</button>
        </div>
      </header>

      <main>
        <Heroi entrar={entrar} reduzido={reduzido} />

        <section id="ap-capital" className="ap-secao ap-capital" aria-labelledby="ap-capital-titulo">
          <div className="ap-recipiente ap-capital-grade">
            <div className="ap-capital-texto">
              <h2 id="ap-capital-titulo" className="ap-h2 ap-surge">
                <span className="ap-h2-raso">{amarrar(t("Na superfície, o barulho do dia."))}</span>{" "}
                <span>{amarrar(t("No fundo, o capital que fica."))}</span>
              </h2>
              <p className="ap-surge">{t("Cada barra de preço e volume ganha um lado provável, comprador ou vendedor, pelo método BVC. O app soma esse saldo em sete janelas e o mostra em % do financeiro negociado: um dia agitado e uma década inteira ficam na mesma régua.")}</p>
              <p className="ap-surge">{t("Ao lado, o que os grandes declaram: nas ações, os 13F de gestores conhecidos como Berkshire, Bridgewater e Renaissance; no cripto, os ETFs à vista; e os grandes negócios do intraday, cada um com o seu lado provável.")}</p>
              <p className="ap-nota ap-surge">{t("O painel começa pelos limites: o saldo é uma estimativa, não o livro de ofertas, e o 13F chega até 45 dias depois do trimestre.")}</p>
            </div>
            <PainelDemonstracao />
          </div>
        </section>

        <Correcao reduzido={reduzido} />
        <Instrumentos />
        <Mercados />
        <Regras />

        <section className="ap-fecho" aria-labelledby="ap-fecho-titulo">
          <div className="ap-recipiente">
            <div className="ap-fecho-marca ap-surge"><Logo tamanho={52} /><span id="ap-fecho-titulo">{MARCA}</span></div>
            <p className="ap-fecho-frase ap-surge">{amarrar(t("Siga o capital grande. Veja quando não há vantagem."))}</p>
            <button type="button" className="ap-botao ap-claro" onClick={entrar}>{t("Entrar")} <Seta /></button>
          </div>
        </section>
      </main>

      <footer className="ap-rodape">
        {t("Análise Gráfica · dados públicos (Yahoo Finance, Nasdaq, SEC EDGAR, FINRA, Fed, BLS, FRED, Coinbase, Binance, BGeometrics, alternative.me, Deribit, DefiLlama) · estimativas estatísticas, não recomendação de investimento.")}
      </footer>
    </div>
  );
}
