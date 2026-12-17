// Sessão 39 (pedido do usuário, 15/12/2026: "avisos de primeiro acesso para que um iniciante no app entenda oq é cada
// botão e como funciona"): um guia curto que passa pela moldura do app e destaca cada parte, com o que ela faz.
// Abre sozinho na primeira vez de cada CONTA (sessão 40, pedido do usuário: a marca "já viu" fica na conta, no servidor —
// `POST /api/conta/guia` —, e não mais no navegador); "Guia rápido", na barra lateral, reabre. Alvos marcados com data-guia.
import { useCallback, useEffect, useRef, useState } from "react";
import { useAcesso } from "../../api/cliente";
import { tt, useIdioma } from "../../util/idioma";

type Passo = { titulo: string; texto: string; alvo?: string; lateral?: boolean; admin?: boolean; ativo?: boolean };

const PASSOS: Passo[] = [
  { titulo: tt("Bem-vindo ao Análise Gráfica"),
    texto: tt("O app mostra para onde vai o capital em ações e ETFs dos EUA, cripto, B3 e moedas, com dados públicos. Ele descreve dados e condições: não é recomendação de investimento. Este guia mostra cada parte da tela; dá para pular e rever no botão “Guia rápido”, na barra lateral.") },
  { titulo: tt("Busca"), alvo: "busca",
    texto: tt("Digite o código ou o nome de um ativo (NVDA, BTC-USD, PETR4.SA…). Ele abre na área Ativo.") },
  { titulo: tt("Tipos de ativo"), alvo: "tipos",
    texto: tt("Um clique mostra os maiores daquele tipo e filtra a busca; o segundo clique desliga.") },
  { titulo: tt("Áreas"), alvo: "areas", lateral: true,
    texto: tt("Ativo: as análises do ativo aberto. Mercado: o mercado inteiro, sem escolher ativo. Carteiras: as suas listas, que só você vê. Alertas: os avisos das suas carteiras e dos rastreadores salvos; o número mostra os não vistos.") },
  { titulo: tt("Abas"), alvo: "abas", ativo: true,
    texto: tt("Cada área tem abas. No Ativo: Visão geral, Gráfico, RSI, Liquidez, Setups e Gestão de risco. Pare o mouse sobre uma aba para ver o que ela mostra.") },
  { titulo: tt("Probabilidade honesta"), alvo: "abas", ativo: true,
    texto: tt("Os números são estimativas estatísticas, testadas contra o acaso. Quando não há vantagem, a tela diz “sem vantagem estatística”, em vez de esconder.") },
  { titulo: tt("Administração"), alvo: "admin", lateral: true, admin: true,
    texto: tt("Só sua: Agenda (análise gráfica automática), Bilhetes (as cartas de cada sessão) e Administração (contas, auditoria, cópias de segurança e varredura do código).") },
  { titulo: tt("Tempo de uso e Configurações"), alvo: "sistema", lateral: true,
    texto: tt("Tempo de uso: quanto tempo você passa no app, só se você ligar. Configurações: verificar sites, fontes e a configuração deste computador.") },
  { titulo: tt("Tema e idioma"), alvo: "aparencia", lateral: true,
    texto: tt("Tema claro, escuro ou o do sistema; telas em português ou em inglês. Ficam guardados neste navegador.") },
  { titulo: tt("Conta e detalhes"), alvo: "conta", lateral: true,
    texto: tt("Seus dados, senha, segundo fator e privacidade.") },
  { titulo: tt("Sair"), alvo: "sair", lateral: true,
    texto: tt("Encerra a sessão neste navegador.") },
  { titulo: tt("Pronto"), alvo: "guia", lateral: true,
    texto: tt("Este botão abre o guia de novo quando quiser.") },
];

const estreito = () => window.matchMedia("(max-width: 1099px)").matches;   // o mesmo corte da barra lateral (app.css)
const MARCAS_ANTIGAS = ["analisegrafica-guia-admin-v1", "analisegrafica-guia-cliente-v1"];   // sessão 39: a marca no navegador, que sai

export function Guia({ papel, fechar, irAtivo, setGaveta }: {
  papel: string; fechar: () => void; irAtivo: () => void; setGaveta: (aberta: boolean) => void;
}) {
  const { t } = useIdioma();
  const { marcarGuia } = useAcesso();
  const marcar = marcarGuia.mutate;
  const passos = PASSOS.filter((p) => !p.admin || papel === "admin");
  const [i, setI] = useState(0);
  const caixa = useRef<HTMLDivElement>(null);
  const p = passos[i];

  const terminar = useCallback(() => {
    marcar();   // falhou (sem rede)? aparece de novo no próximo acesso
    try { MARCAS_ANTIGAS.forEach((m) => localStorage.removeItem(m)); } catch { /* armazenamento indisponível */ }
    document.querySelectorAll(".guia-alvo").forEach((x) => x.classList.remove("guia-alvo"));
    setGaveta(false);
    fechar();
  }, [marcar, fechar, setGaveta]);

  useEffect(() => {
    if (p.ativo) irAtivo();
    if (estreito()) setGaveta(!!p.lateral);   // tela estreita: a barra lateral é gaveta; abre só nos passos dela
    const id = window.setTimeout(() => {      // depois da troca de área e da gaveta abrir
      document.querySelectorAll(".guia-alvo").forEach((x) => x.classList.remove("guia-alvo"));
      const alvo = p.alvo ? document.querySelector<HTMLElement>(`[data-guia="${p.alvo}"]`) : null;
      if (alvo && alvo.offsetParent !== null) {
        alvo.classList.add("guia-alvo");
        alvo.scrollIntoView({ block: "nearest" });
      }
      caixa.current?.focus({ preventScroll: true });
    }, 120);
    return () => window.clearTimeout(id);
  }, [p, irAtivo, setGaveta]);

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => { if (e.key === "Escape") terminar(); };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [terminar]);

  const ultimo = i === passos.length - 1;
  return (
    <div className="guia" ref={caixa} role="dialog" aria-modal="false" aria-labelledby="guia-titulo" aria-describedby="guia-texto" tabIndex={-1}>
      <p className="guia-contagem">{t("Passo {n} de {total}", { n: i + 1, total: passos.length })}</p>
      <h2 id="guia-titulo">{t(p.titulo)}</h2>
      <p id="guia-texto">{t(p.texto)}</p>
      <div className="guia-botoes">
        <button type="button" className="botao fantasma" disabled={i === 0} onClick={() => setI(i - 1)}>{t("Voltar")}</button>
        <button type="button" className="botao primario" onClick={() => (ultimo ? terminar() : setI(i + 1))}>{ultimo ? t("Concluir") : t("Próximo")}</button>
        <button type="button" className="botao fantasma" onClick={terminar}>{t("Pular o guia")}</button>
      </div>
    </div>
  );
}
