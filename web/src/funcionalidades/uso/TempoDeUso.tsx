// Tempo de uso (sessão 14) — SÓ se a pessoa ligar. Conta minuto ATIVO (aba visível + uso real nos últimos 2 min);
// uma pausa de 15 min recomeça a sessão. Alertas: limite por sessão contínua e por dia, avisados na tela.
// Gráficos (regras dataviz): uma série só por gráfico, uma cor, linha tracejada com rótulo para o limite, dica e tabela.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { enviarPulso, ultimaAtividadeEm, useMutacoesUso, useUso } from "../../api/cliente";
import type { AreaUso, UsoDia, UsoResumo } from "../../api/tipos";
import { Estado, Painel, useAlternarTabela, useDica } from "../../componentes/base";
import { useLargura } from "../../componentes/graficos";

const PAUSA_MS = 15 * 60_000;
const ATIVO_MS = 2 * 60_000;
const NOME_AREA: Record<AreaUso, string> = { ativo: "Ativo", mercado: "Mercado", carteiras: "Carteiras", sistema: "Sistema e conta" };

export function duracao(segundos: number): string {
  const min = Math.round(segundos / 60);
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
}
const diaBr = (iso: string) => { const [, m, d] = iso.split("-"); return `${d}/${m}`; };
const hojeIso = () => new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });

// ------------------------------------------------------------------ contador + alertas (fica no App, em toda tela)
export function useContadorUso(area: AreaUso) {
  const q = useUso();
  const cfg = q.data?.config;
  const areaRef = useRef(area);
  areaRef.current = area;
  const estado = useRef({ ultimoAtivo: 0, sessaoMin: 0, hojeExtraMin: 0, base: 0, avisoSessao: 0, avisoDia: "", adiarAte: 0 });
  const [aviso, setAviso] = useState<string | null>(null);
  const [sessaoMin, setSessaoMin] = useState(0);

  useEffect(() => { estado.current.base = q.data?.hoje_segundos ?? 0; estado.current.hojeExtraMin = 0; }, [q.data?.hoje_segundos]);

  useEffect(() => {
    if (!cfg?.ligado) return;
    const id = window.setInterval(() => {
      const e = estado.current;
      const agora = Date.now();
      const ativo = document.visibilityState === "visible" && agora - ultimaAtividadeEm() < ATIVO_MS;
      if (!ativo) return;
      if (agora - e.ultimoAtivo > PAUSA_MS) { e.sessaoMin = 0; e.avisoSessao = 0; }   // voltou de uma pausa: sessão nova
      e.ultimoAtivo = agora;
      e.sessaoMin += 1;
      e.hojeExtraMin += 1;
      setSessaoMin(e.sessaoMin);
      enviarPulso(areaRef.current, 60).catch(() => { /* sem conexão: o minuto não conta, sem alarde */ });
      if (agora < e.adiarAte) return;
      const hojeMin = e.base / 60 + e.hojeExtraMin;
      if (cfg.limite_sessao_min && e.sessaoMin >= cfg.limite_sessao_min && e.avisoSessao < e.sessaoMin - 1) {
        e.avisoSessao = e.sessaoMin;
        setAviso(`Você está há ${duracao(e.sessaoMin * 60)} seguidos no app (seu limite por sessão: ${duracao(cfg.limite_sessao_min * 60)}). Que tal uma pausa?`);
      } else if (cfg.limite_dia_min && hojeMin >= cfg.limite_dia_min && e.avisoDia !== hojeIso()) {
        e.avisoDia = hojeIso();
        setAviso(`Hoje você já usou o app por ${duracao(hojeMin * 60)} (seu limite por dia: ${duracao(cfg.limite_dia_min * 60)}).`);
      }
    }, 60_000);
    return () => window.clearInterval(id);
  }, [cfg?.ligado, cfg?.limite_dia_min, cfg?.limite_sessao_min]);

  return {
    aviso, sessaoMin, ligado: !!cfg?.ligado,
    fechar: () => setAviso(null),
    adiar: () => { estado.current.adiarAte = Date.now() + PAUSA_MS; estado.current.avisoSessao = 0; setAviso(null); },
  };
}

export function AvisoUso({ texto, fechar, adiar }: { texto: string; fechar: () => void; adiar: () => void }) {
  return (
    <div className="aviso-uso" role="alert">
      <span>⏱ {texto}</span>
      <span className="acoes-aviso">
        <button type="button" className="botao pequeno" onClick={adiar}>Lembrar em 15 min</button>
        <button type="button" className="botao primario pequeno" onClick={fechar}>Ok</button>
      </span>
    </div>
  );
}

// ------------------------------------------------------------------ gráficos
function BarrasDias({ dias, limiteMin }: { dias: UsoDia[]; limiteMin: number | null }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const { mostrar, esconder } = useDica();
  const H = 200, base = 10 + H;
  const maxMin = Math.max(30, limiteMin ?? 0, ...dias.map((d) => d.segundos / 60)) * 1.1;
  const w = largura / dias.length;
  const Y = (min: number) => base - (min / maxMin) * H;
  useEffect(() => esconder, [esconder]);
  return (
    <div ref={ref} className="hist-uso">
      <svg width={largura} height={base + 20} role="img" aria-label="Minutos de uso por dia nos últimos 30 dias">
        {[0.25, 0.5, 0.75].map((f) => (
          <line key={f} x1={0} x2={largura} y1={Y(maxMin * f)} y2={Y(maxMin * f)} stroke="var(--grade)" />
        ))}
        {dias.map((d, i) => {
          const min = d.segundos / 60;
          return (
            <g key={d.dia} onMouseMove={(e) => mostrar(e, <>
              <b>{diaBr(d.dia)}: {duracao(d.segundos)}</b>
              {(Object.keys(NOME_AREA) as AreaUso[]).filter((a) => d.por_area[a] > 0)
                .map((a) => <span key={a}>{NOME_AREA[a]}: {duracao(d.por_area[a])}<br /></span>)}
              {limiteMin && min >= limiteMin ? <span>⚠ passou do limite por dia</span> : null}
            </>)} onMouseLeave={esconder}>
              <rect x={i * w} y={10} width={w} height={H} fill="transparent" />
              {min > 0 && <rect x={i * w + 1.5} y={Y(min)} width={Math.max(1, w - 3)} height={base - Y(min)} rx={3} fill="var(--marca)" />}
            </g>
          );
        })}
        {limiteMin ? <>
          <line x1={0} x2={largura} y1={Y(limiteMin)} y2={Y(limiteMin)} stroke="var(--tinta-2)" strokeDasharray="5 4" />
          <text x={largura - 4} y={Y(limiteMin) - 4} textAnchor="end" className="mapa-var">limite {duracao(limiteMin * 60)}</text>
        </> : null}
        <line x1={0} x2={largura} y1={base} y2={base} stroke="var(--eixo)" />
        {dias.map((d, i) => (i % 5 === 0 || i === dias.length - 1) && (
          <text key={d.dia} x={i * w + w / 2} y={base + 14} textAnchor="middle" className="mapa-var">{diaBr(d.dia)}</text>
        ))}
      </svg>
    </div>
  );
}

function PorArea({ r }: { r: UsoResumo }) {
  const total = Math.max(1, ...Object.values(r.por_area_7d));
  return (
    <div className="por-area-uso">
      {(Object.keys(NOME_AREA) as AreaUso[]).map((a) => (
        <div key={a} className="linha-area-uso">
          <span>{NOME_AREA[a]}</span>
          <span className="trilho"><i style={{ width: `${(r.por_area_7d[a] / total) * 100}%` }} /></span>
          <span className="num">{duracao(r.por_area_7d[a])}</span>
        </div>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ página
function Configurar({ r }: { r: UsoResumo }) {
  const { definir } = useMutacoesUso();
  const [dia, setDia] = useState(r.config.limite_dia_min?.toString() ?? "");
  const [sessao, setSessao] = useState(r.config.limite_sessao_min?.toString() ?? "");
  const salvar = (e: FormEvent) => {
    e.preventDefault();
    definir.mutate({ ligado: true, limite_dia_min: dia ? Number(dia) : null, limite_sessao_min: sessao ? Number(sessao) : null });
  };
  return (
    <form className="form-uso" onSubmit={salvar}>
      <label className="campo">Alerta por dia (minutos)
        <input type="number" min={5} max={1440} value={dia} onChange={(e) => setDia(e.target.value)} placeholder="sem limite" /></label>
      <label className="campo">Alerta por sessão contínua (minutos)
        <input type="number" min={5} max={1440} value={sessao} onChange={(e) => setSessao(e.target.value)} placeholder="sem limite" /></label>
      <button type="submit" className="botao primario" disabled={definir.isPending}>Salvar alertas</button>
      {definir.isSuccess && <span className="pequeno" role="status">✓ Salvo</span>}
      {definir.error && <span className="erro pequeno" role="alert">{(definir.error as Error).message}</span>}
    </form>
  );
}

export function AbaTempoUso({ sessaoMin }: { sessaoMin: number }) {
  const q = useUso();
  const { definir, apagar } = useMutacoesUso();
  const [tabela, botaoTabela] = useAlternarTabela();
  const [confirmar, setConfirmar] = useState(false);
  return (
    <Estado q={q} carregando="Lendo o seu tempo de uso…">
      {(r) => !r.config.ligado ? (
        <Painel titulo="Tempo de uso" subtitulo="Desligado — nada é registrado">
          <p>Ligando, o app soma os minutos em que você está <b>usando de verdade</b> (aba aberta e mexendo nos últimos 2 min), por dia e por
            área, para mostrar gráficos e avisar quando passar dos limites que você escolher.</p>
          <p className="pequeno apagado">Só você vê. Fica no banco deste computador, sai na exportação dos seus dados, é apagado depois de
            {" "}{r.reter_dias} dias, quando você pedir ou junto com a conta.</p>
          <button type="button" className="botao primario" disabled={definir.isPending}
                  onClick={() => definir.mutate({ ligado: true, limite_dia_min: null, limite_sessao_min: null })}>Ligar o registro</button>
        </Painel>
      ) : (
        <div className="grade-paineis">
          <div className="col-12">
            <Painel titulo="Tempo de uso — últimos 30 dias" subtitulo="minutos ativos por dia (fuso de Brasília) · só você vê"
                    acoes={<>{botaoTabela}
                      <button type="button" className="botao fantasma pequeno" onClick={() => definir.mutate({ ...r.config, ligado: false })}>Desligar</button></>}>
              <div className="resumo-valor">
                <div><small>Hoje</small><strong className="num">{duracao(r.hoje_segundos)}</strong></div>
                <div><small>Sessão agora</small><strong className="num">{duracao(sessaoMin * 60)}</strong></div>
                <div><small>Média dos últimos 7 dias</small><strong className="num">{duracao(r.media_7d_segundos)}</strong></div>
                <div><small>Alerta por dia</small><strong className="num">{r.config.limite_dia_min ? duracao(r.config.limite_dia_min * 60) : "—"}</strong></div>
                <div><small>Alerta por sessão</small><strong className="num">{r.config.limite_sessao_min ? duracao(r.config.limite_sessao_min * 60) : "—"}</strong></div>
              </div>
              {tabela ? (
                <div className="tabela-rolagem">
                  <table className="dados">
                    <thead><tr><th>Dia</th><th>Total</th>{(Object.keys(NOME_AREA) as AreaUso[]).map((a) => <th key={a}>{NOME_AREA[a]}</th>)}</tr></thead>
                    <tbody>{[...r.dias].reverse().map((d) => (
                      <tr key={d.dia}><td>{diaBr(d.dia)}</td><td className="num">{duracao(d.segundos)}</td>
                        {(Object.keys(NOME_AREA) as AreaUso[]).map((a) => <td key={a} className="num">{duracao(d.por_area[a])}</td>)}</tr>
                    ))}</tbody>
                  </table>
                </div>
              ) : <BarrasDias dias={r.dias} limiteMin={r.config.limite_dia_min} />}
            </Painel>
          </div>
          <div className="col-6">
            <Painel titulo="Onde o tempo foi (7 dias)" subtitulo="por área do app"><PorArea r={r} /></Painel>
          </div>
          <div className="col-6">
            <Painel titulo="Alertas" subtitulo="aviso na tela quando passar — deixe vazio para não ter limite">
              <Configurar key={`${r.config.limite_dia_min}-${r.config.limite_sessao_min}`} r={r} />
              <div style={{ marginTop: 12 }}>
                {confirmar ? (
                  <><button type="button" className="botao perigo pequeno" onClick={() => { apagar.mutate(); setConfirmar(false); }}>Apagar todo o histórico</button>{" "}
                    <button type="button" className="botao fantasma pequeno" onClick={() => setConfirmar(false)}>Cancelar</button></>
                ) : <button type="button" className="botao fantasma pequeno" onClick={() => setConfirmar(true)}>Apagar meu histórico</button>}
              </div>
            </Painel>
          </div>
        </div>
      )}
    </Estado>
  );
}
