import { useState, type FormEvent } from "react";
import { useAgenda, useConfigLocal, useMutacoesAgenda } from "../../api/cliente";
import { PERIODOS_GRAFICO, ROTULO, type Agendamento, type AgendamentoEntrada, type Frequencia, type Periodo } from "../../api/tipos";
import { Estado, Painel } from "../../componentes/base";

const DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];
const FREQ: { id: Frequencia; nome: string; ajuda: string }[] = [
  { id: "diaria", nome: "Diária", ajuda: "todo dia (ou só dias úteis)" },
  { id: "semanal", nome: "Semanal", ajuda: "um dia da semana" },
  { id: "mensal", nome: "Mensal", ajuda: "um dia do mês" },
];

function quandoFalta(iso: string): string {
  const ms = new Date(iso).getTime() - Date.now();
  if (ms <= 0) return "agora";
  const min = Math.round(ms / 60000);
  if (min < 60) return `em ${min} min`;
  const h = Math.round(min / 60);
  if (h < 48) return `em ${h} h`;
  return `em ${Math.round(h / 24)} dias`;
}

const dataHora = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" }) : "—";

/** Formulário de agendamento — usado na aba Agenda e na barra da análise gráfica. */
export function FormAgendamento(props: { ativoInicial?: string; periodoInicial?: Periodo; aoSalvar?: () => void }) {
  const { criar } = useMutacoesAgenda();
  const [ativos, setAtivos] = useState(props.ativoInicial ?? "");
  const [periodos, setPeriodos] = useState<Periodo[]>([props.periodoInicial ?? "6m"]);
  const [freq, setFreq] = useState<Frequencia>("diaria");
  const [hora, setHora] = useState("18:30");
  const [diaSemana, setDiaSemana] = useState(0);
  const [diaMes, setDiaMes] = useState(1);
  const [uteis, setUteis] = useState(!(props.ativoInicial ?? "").toUpperCase().includes("BTC"));
  const [nome, setNome] = useState("");
  const cfg = useConfigLocal();
  const emailOk = !!cfg.data?.email?.configurado;
  const [email, setEmail] = useState(false);

  const alternarPeriodo = (p: Periodo) =>
    setPeriodos((xs) => (xs.includes(p) ? (xs.length > 1 ? xs.filter((x) => x !== p) : xs) : [...xs, p]));

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    const lista = ativos.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);
    const corpo: AgendamentoEntrada = { ativos: lista, periodos, frequencia: freq, hora, so_dias_uteis: uteis, email: email && emailOk };
    if (nome.trim()) corpo.nome = nome.trim();
    if (freq === "semanal") corpo.dia_semana = diaSemana;
    if (freq === "mensal") corpo.dia_mes = diaMes;
    criar.mutate(corpo, { onSuccess: () => props.aoSalvar?.() });
  };

  return (
    <form className="form-agenda" onSubmit={enviar}>
      <label className="campo">Ativos <small>(separe por vírgula: NVDA, AAPL, BTC)</small>
        <input value={ativos} onChange={(e) => setAtivos(e.target.value)} required placeholder="NVDA, BTC" />
      </label>
      <fieldset className="campo">
        <legend>Períodos do gráfico analisados</legend>
        <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
          {PERIODOS_GRAFICO.map((p) => (
            <button type="button" key={p} className="chip" aria-pressed={periodos.includes(p)} onClick={() => alternarPeriodo(p)}>{ROTULO[p]}</button>
          ))}
        </div>
      </fieldset>
      <fieldset className="campo">
        <legend>Frequência</legend>
        <div className="opcoes-freq" role="radiogroup">
          {FREQ.map((f) => (
            <label key={f.id} className={`opcao ${freq === f.id ? "marcada" : ""}`}>
              <input type="radio" name="freq" value={f.id} checked={freq === f.id} onChange={() => setFreq(f.id)} />
              <strong>{f.nome}</strong><small>{f.ajuda}</small>
            </label>
          ))}
        </div>
      </fieldset>
      <div className="linha-campos">
        <label className="campo">Horário (Brasília)
          <input type="time" value={hora} onChange={(e) => setHora(e.target.value)} required />
        </label>
        {freq === "diaria" && (
          <label className="campo campo-check">
            <input type="checkbox" checked={uteis} onChange={(e) => setUteis(e.target.checked)} /> Só dias úteis
            <small>desmarque para cripto (negocia todo dia)</small>
          </label>
        )}
        {freq === "semanal" && (
          <label className="campo">Dia da semana
            <select value={diaSemana} onChange={(e) => setDiaSemana(Number(e.target.value))}>
              {DIAS.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </select>
          </label>
        )}
        {freq === "mensal" && (
          <label className="campo">Dia do mês
            <select value={diaMes} onChange={(e) => setDiaMes(Number(e.target.value))}>
              {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
              <option value={-1}>último dia</option>
            </select>
          </label>
        )}
      </div>
      <label className="campo">Nome <small>(opcional)</small>
        <input value={nome} maxLength={60} onChange={(e) => setNome(e.target.value)} placeholder="ex.: Big techs toda segunda" />
      </label>
      <label className="campo campo-check" title={emailOk ? "" : "Configure a conta de e-mail em Configurações deste computador"}>
        <input type="checkbox" checked={email && emailOk} disabled={!emailOk} onChange={(e) => setEmail(e.target.checked)} /> ✉ Enviar por e-mail
        <small>{emailOk ? "o bilhete também chega no seu e-mail" : "configure a conta em Configurações deste computador"}</small>
      </label>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <button className="botao primario" type="submit" disabled={criar.isPending}>{criar.isPending ? "Salvando…" : "Agendar análise gráfica"}</button>
        <span className="apagado pequeno">Sugestão: 18:30 — depois do fechamento de Nova York.</span>
        {criar.error && <span className="erro" role="alert">{(criar.error as Error).message}</span>}
        {criar.isSuccess && <span className="secundario pequeno">✓ Agendado: {criar.data.descricao}.</span>}
      </div>
    </form>
  );
}

function Cartao({ a, abrirBilhetes, executando, falha }: { a: Agendamento; abrirBilhetes: () => void; executando: boolean; falha?: string }) {
  const { alterar, excluir, executar } = useMutacoesAgenda();
  const r = a.ultimo_resultado;
  const rodando = executando || (executar.isPending && executar.variables === a.id);
  return (
    <div className="cartao-agenda" style={{ opacity: a.ativo === false ? 0.6 : 1 }}>
      <div style={{ display: "flex", gap: 10, alignItems: "baseline", flexWrap: "wrap" }}>
        <strong>{a.nome}</strong>
        <span className="selo">{a.ativo === false ? "⏸ pausado" : "● ativo"}</span>
      </div>
      <div className="secundario pequeno">
        {a.tipo === "carteira"
          ? <>{a.descricao} · relatório de condições da carteira “{a.carteira_nome}” · vai para Bilhetes → Relatórios de carteira</>
          : <>{a.descricao} · {a.ativos.join(", ")} · gráfico {a.periodos.map((p) => ROTULO[p]).join(", ")}</>}
        {a.email && <> · <span title="Também enviado pela conta de e-mail configurada">✉ por e-mail</span></>}
      </div>
      <div className="pequeno" style={{ marginTop: 4 }}>
        Próxima: <b className="num">{dataHora(a.proxima_execucao)}</b>
        {a.ativo !== false && <span className="apagado"> ({quandoFalta(a.proxima_execucao)})</span>}
        {" · "}Última: <span className="num">{dataHora(a.ultima_execucao)}</span>
        {r && <span>{r.ok ? " ✓" : " ⚠"} {r.arquivos.length} bilhete(s){r.erros.length ? `, ${r.erros.length} erro(s)` : ""}</span>}
      </div>
      {r?.resumo?.length ? <ul className="passos pequeno">{r.resumo.map((x) => <li key={x}>{x}</li>)}</ul> : null}
      {r?.erros?.length ? <div className="aviso-linha">{r.erros.join(" · ")}</div> : null}
      {r?.email && (r.email.enviado
        ? <div className="pequeno secundario">✉ enviado por e-mail ({r.email.relatorios} relatório{r.email.relatorios === 1 ? "" : "s"})</div>
        : <div className="aviso-linha">✉ e-mail não enviado: {r.email.erro}</div>)}
      <div style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}>
        <button className="botao" disabled={rodando} onClick={() => executar.mutate(a.id)}>{rodando ? "Analisando…" : "▶ Executar agora"}</button>
        <button className="botao" onClick={() => alterar.mutate({ id: a.id, dados: { ativo: a.ativo === false } })}>
          {a.ativo === false ? "Ativar" : "Pausar"}
        </button>
        <button className="botao" aria-pressed={!!a.email} onClick={() => alterar.mutate({ id: a.id, dados: { email: !a.email } })}
                title="Também enviar este relatório pela conta de e-mail configurada neste computador">
          {a.email ? "✉ Parar o e-mail" : "✉ Enviar por e-mail"}
        </button>
        {r?.arquivos?.length ? <button className="botao fantasma" onClick={abrirBilhetes}>Ver bilhetes</button> : null}
        <button className="botao fantasma" onClick={() => { if (confirm(`Excluir "${a.nome}"?`)) excluir.mutate(a.id); }}>Excluir</button>
      </div>
      {executar.error && executar.variables === a.id && <div className="erro" role="alert">{(executar.error as Error).message}</div>}
      {falha && !rodando && <div className="erro" role="alert">A última execução falhou: {falha}</div>}
      {rodando && <div className="pequeno secundario" role="status">Analisando em segundo plano — pode sair desta tela; o resultado aparece aqui.</div>}
    </div>
  );
}

export function AbaAgenda({ abrirBilhetes }: { abrirBilhetes: () => void }) {
  const q = useAgenda();
  const { windows } = useMutacoesAgenda();
  return (
    <div className="grade-paineis">
      <div className="col-7">
        <Painel titulo="Análises gráficas agendadas" subtitulo="Cada execução grava um bilhete: Situação · O que mudou · O que observar">
          <Estado q={q}>
            {(ag) => (
              <>
                {ag.agendamentos.length === 0 && <p className="apagado">Nenhum agendamento ainda. Crie o primeiro ao lado →</p>}
                {ag.agendamentos.map((a) => <Cartao key={a.id} a={a} abrirBilhetes={abrirBilhetes}
                                                    executando={!!ag.executando?.[a.id]} falha={ag.falhas_execucao?.[a.id]} />)}
                <h3>Quem dispara as análises</h3>
                <div className="pequeno secundario">
                  ● <b>O app</b>: confere a agenda a cada minuto enquanto está aberto
                  ({ag.relogio.rodando ? "rodando" : "parado"}{ag.relogio.ultima_volta ? `, última conferência ${dataHora(ag.relogio.ultima_volta)}` : ""}).
                </div>
                {ag.windows.disponivel && (
                  <div className="aviso-linha">
                    <b>Rodar também com o app fechado</b> (Agendador de Tarefas do Windows):{" "}
                    {ag.windows.instalado
                      ? <>ligado — confere a cada 30 min{ag.windows.proxima ? `, próxima ${dataHora(ag.windows.proxima)}` : ""}. </>
                      : <>desligado. </>}
                    <button className="botao" style={{ marginLeft: 6 }} disabled={windows.isPending}
                            onClick={() => windows.mutate(!ag.windows.instalado)}>
                      {windows.isPending ? "Aguarde…" : ag.windows.instalado ? "Desligar" : "Ligar"}
                    </button>
                    <div className="apagado" style={{ marginTop: 4 }}>
                      Cria uma única tarefa “\AnaliseGrafica\Analise grafica”, sem janela e sem administrador, só com você conectado.
                      Com os alertas por e-mail ligados (Configurações → E-mail), ela também confere os seus alertas e manda o
                      e-mail. Desligar remove a tarefa. {windows.error ? `Erro: ${(windows.error as Error).message}` : ""}
                    </div>
                  </div>
                )}
                <p className="nota">Horários em {ag.fuso}. Se o computador ficar desligado na hora marcada, a análise roda uma vez na próxima oportunidade.</p>
              </>
            )}
          </Estado>
        </Painel>
      </div>
      <div className="col-5">
        <Painel titulo="Novo agendamento" subtitulo="Diária, semanal ou mensal — como você preferir">
          <FormAgendamento />
        </Painel>
      </div>
    </div>
  );
}
