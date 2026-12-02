// Configuração DESTE computador: o usuário digita a identificação da SEC e as chaves
// opcionais; o backend grava só no .env local (fora do git, bloqueado pela guarda de
// privacidade) e nunca devolve os valores — a tela só mostra se cada item está configurado.
import { useState, type FormEvent } from "react";
import { useConfigLocal, useEmailTeste, useGravarConfig } from "../../api/cliente";
import type { ChaveConfig, PedidoConfig } from "../../api/tipos";
import { Estado, Painel } from "../../componentes/base";

const ITENS: { chave: ChaveConfig; nome: string; libera: string }[] = [
  { chave: "SEC_USER_AGENT", nome: "Identificação na SEC", libera: "capital institucional 13F (6m, 1a, 5a, 10a)" },
  { chave: "VIRUSTOTAL_API_KEY", nome: "VirusTotal", libera: "verificação automática de sites (opcional, gratuita)" },
  { chave: "GOOGLE_SAFE_BROWSING_KEY", nome: "Google Safe Browsing", libera: "verificação automática de sites (opcional, gratuita)" },
];

export function ConfigLocal() {
  return <><ConfigChaves /><ConfigEmail /></>;
}

function ConfigChaves() {
  const q = useConfigLocal();
  const gravar = useGravarConfig();
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [vt, setVt] = useState("");
  const [gsb, setGsb] = useState("");
  const [ok, setOk] = useState(false);

  const salvar = (e: FormEvent) => {
    e.preventDefault();
    const p: PedidoConfig = {};
    if (nome || email) { p.sec_nome = nome; p.sec_email = email; }
    if (vt) p.virustotal = vt;
    if (gsb) p.safe_browsing = gsb;
    setOk(false);
    gravar.mutate(p, { onSuccess: () => { setNome(""); setEmail(""); setVt(""); setGsb(""); setOk(true); } });
  };
  const remover = (chave: ChaveConfig) => gravar.mutate({ remover: [chave] });

  return (
    <Painel titulo="Configuração deste computador"
            subtitulo="Fica só em %LOCALAPPDATA%\AnaliseGrafica\.env neste computador: fora do git (a guarda bloqueia) e fora do OneDrive; a tela nunca mostra o valor de volta">
      <Estado q={q}>
        {(c) => (
          <ul className="lista-config">
            {ITENS.map((i) => (
              <li key={i.chave}>
                <span className={`selo-status`} style={{ ["--cor" as string]: c.configurado[i.chave] ? "var(--bom)" : "var(--eixo)" }}>
                  <span aria-hidden>{c.configurado[i.chave] ? "✓" : "—"}</span> {c.configurado[i.chave] ? "configurado" : "não configurado"}
                </span>
                <b>{i.nome}</b> <span className="apagado pequeno">libera: {i.libera}</span>
                {c.configurado[i.chave] && (
                  <button type="button" className="botao fantasma pequeno" onClick={() => remover(i.chave)} disabled={gravar.isPending}>remover</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Estado>
      <form className="form-agenda" onSubmit={salvar} autoComplete="off" style={{ marginTop: 12 }}>
        <div className="linha-campos">
          <label className="campo" style={{ flex: "1 1 180px" }}>Seu nome (para a SEC)
            <input value={nome} onChange={(e) => setNome(e.target.value)} autoComplete="off" maxLength={59} /></label>
          <label className="campo" style={{ flex: "1 1 240px" }}>Seu e-mail (para a SEC)
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" maxLength={120} /></label>
        </div>
        <small className="apagado" style={{ marginTop: -6 }}>A SEC exige nome e e-mail em todo pedido; o valor vai só para sec.gov.</small>
        <div className="linha-campos">
          <label className="campo" style={{ flex: "1 1 240px" }}>Chave do VirusTotal (opcional)
            <input type="password" value={vt} onChange={(e) => setVt(e.target.value)} autoComplete="off" /></label>
          <label className="campo" style={{ flex: "1 1 240px" }}>Chave do Google Safe Browsing (opcional)
            <input type="password" value={gsb} onChange={(e) => setGsb(e.target.value)} autoComplete="off" /></label>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <button className="botao primario" type="submit" disabled={gravar.isPending || !(nome || email || vt || gsb)}>
            {gravar.isPending ? "Gravando…" : "Gravar neste computador"}</button>
          {ok && <span className="pequeno" role="status">✓ Gravado no .env local.</span>}
          {gravar.error && <span className="erro" role="alert">{(gravar.error as Error).message}</span>}
        </div>
      </form>
    </Painel>
  );
}

// ------------------------------------------------------------------ e-mail dos relatórios (sessão 20)
const CHAVES_EMAIL: ChaveConfig[] = ["SMTP_SERVIDOR", "SMTP_PORTA", "SMTP_USUARIO", "SMTP_SENHA", "EMAIL_PARA", "EMAIL_ALERTAS", "EMAIL_CLIENTES"];

/** A conta que ENVIA é a sua; a senha é uma "senha de app" (não a senha da conta). Nada disso volta para a tela. */
function ConfigEmail() {
  const q = useConfigLocal();
  const gravar = useGravarConfig();
  const teste = useEmailTeste();
  const [usuario, setUsuario] = useState("");
  const [senha, setSenha] = useState("");
  const [para, setPara] = useState("");
  const [servidor, setServidor] = useState("");
  const [porta, setPorta] = useState("");
  const [ok, setOk] = useState(false);
  const e = q.data?.email;

  const salvar = (ev: FormEvent) => {
    ev.preventDefault();
    const p: PedidoConfig = {};
    if (usuario) p.smtp_usuario = usuario;
    if (senha) p.smtp_senha = senha;
    if (para) p.email_para = para;
    if (servidor) p.smtp_servidor = servidor;
    if (porta) p.smtp_porta = Number(porta);
    setOk(false);
    gravar.mutate(p, { onSuccess: () => { setUsuario(""); setSenha(""); setPara(""); setServidor(""); setPorta(""); setOk(true); } });
  };

  return (
    <Painel titulo="E-mail dos relatórios e alertas"
            subtitulo="Os relatórios agendados e os seus alertas podem chegar no seu e-mail. O app envia pela SUA conta, sempre com criptografia (TLS); conta, senha de app e destinatário ficam só no .env deste computador e nunca voltam para a tela">
      {e && (
        <p style={{ margin: "0 0 10px" }}>
          <span className="selo-status" style={{ ["--cor" as string]: e.configurado ? "var(--bom)" : "var(--eixo)" }}>
            <span aria-hidden>{e.configurado ? "✓" : "—"}</span> {e.configurado ? "configurado" : "não configurado"}
          </span>{" "}
          <span className="pequeno apagado">servidor {e.servidor}, porta {e.porta}{e.configurado ? (e.para_outro ? " · envia para outro endereço" : " · envia para a própria conta") : ""}</span>
        </p>
      )}
      <ol className="passos pequeno">
        <li>No Gmail: ligue a <b>verificação em duas etapas</b> da sua conta Google.</li>
        <li>Crie uma <b>senha de app</b> em <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer noopener">myaccount.google.com/apppasswords</a> (16 letras; pode colar com espaços).</li>
        <li>Grave abaixo a conta e a senha de app, e clique em <b>Enviar e-mail de teste</b>.</li>
        <li>Na <b>Agenda</b> (ou no ⏰ Agendar do relatório da carteira), marque <b>✉ Enviar por e-mail</b>. Os envios acontecem com o app aberto (ou com a execução pelo Windows ligada).</li>
        <li>Para os <b>alertas</b> (preço-alvo, médias, regiões, suporte/resistência e rastreadores salvos): marque as opções abaixo.</li>
      </ol>
      <label className="pequeno" style={{ display: "flex", gap: 8, alignItems: "flex-start", margin: "4px 0 10px" }}>
        <input type="checkbox" checked={!!e?.alertas} disabled={!e?.configurado || gravar.isPending}
               onChange={(x) => { setOk(false); gravar.mutate({ email_alertas: x.target.checked }, { onSuccess: () => setOk(true) }); }} />
        <span>
          <b>✉ Enviar também os meus alertas</b> — um e-mail por rodada com os avisos novos das SUAS carteiras e dos SEUS
          rastreadores salvos, para o destinatário acima (os de cada cliente vão só para o próprio cliente, se você liberar abaixo e ele escolher). Com o app aberto, a conferência é a cada 5 min; com o app
          fechado, ligue “Rodar também com o app fechado” na Agenda (a cada 30 min).
          {!e?.configurado && <span className="apagado"> Grave a conta e a senha de app primeiro.</span>}
          {" "}Para escolher QUAIS alertas: Alertas → Receber por e-mail.
        </span>
      </label>
      <label className="pequeno" style={{ display: "flex", gap: 8, alignItems: "flex-start", margin: "4px 0 10px" }}>
        <input type="checkbox" checked={!!e?.clientes} disabled={!e?.configurado || gravar.isPending}
               onChange={(x) => { setOk(false); gravar.mutate({ email_clientes: x.target.checked }, { onSuccess: () => setOk(true) }); }} />
        <span>
          <b>✉ Permitir que os clientes recebam os alertas deles</b> — cada cliente escolhe, em Alertas → Receber por e-mail,
          se quer e o que quer receber, e confirma o e-mail da conta com um código. Cada um recebe SÓ os próprios alertas, no
          e-mail da própria conta (no máximo 24 e-mails por pessoa e 300 no total por dia). <b>Atenção:</b> o remetente é a
          conta gravada aqui — os clientes verão esse endereço.
        </span>
      </label>
      <form className="form-agenda" onSubmit={salvar} autoComplete="off" style={{ marginTop: 8 }}>
        <div className="linha-campos">
          <label className="campo" style={{ flex: "1 1 240px" }}>Conta que envia (seu e-mail)
            <input type="email" value={usuario} onChange={(x) => setUsuario(x.target.value)} autoComplete="off" maxLength={120} /></label>
          <label className="campo" style={{ flex: "1 1 200px" }}>Senha de app
            <input type="password" value={senha} onChange={(x) => setSenha(x.target.value)} autoComplete="new-password" maxLength={100} /></label>
          <label className="campo" style={{ flex: "1 1 240px" }}>Enviar para <small>(opcional)</small>
            <input type="email" value={para} onChange={(x) => setPara(x.target.value)} autoComplete="off" maxLength={120} /></label>
        </div>
        <details>
          <summary className="pequeno">Outro provedor (servidor e porta)</summary>
          <div className="linha-campos" style={{ marginTop: 6 }}>
            <label className="campo" style={{ flex: "1 1 220px" }}>Servidor SMTP <small>(padrão smtp.gmail.com)</small>
              <input value={servidor} onChange={(x) => setServidor(x.target.value)} placeholder="smtp.gmail.com" maxLength={100} /></label>
            <label className="campo" style={{ flex: "0 1 120px" }}>Porta <small>(587 ou 465)</small>
              <input inputMode="numeric" value={porta} onChange={(x) => setPorta(x.target.value.replace(/\D/g, ""))} placeholder="587" maxLength={5} /></label>
          </div>
        </details>
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <button className="botao primario" type="submit" disabled={gravar.isPending || !(usuario || senha || para || servidor || porta)}>
            {gravar.isPending ? "Gravando…" : "Gravar neste computador"}</button>
          <button className="botao" type="button" disabled={!e?.configurado || teste.isPending} onClick={() => teste.mutate()}>
            {teste.isPending ? "Enviando…" : "✉ Enviar e-mail de teste"}</button>
          {e?.configurado && (
            <button className="botao fantasma pequeno" type="button" disabled={gravar.isPending}
                    onClick={() => { if (confirm("Remover a conta de e-mail deste computador?")) gravar.mutate({ remover: CHAVES_EMAIL }); }}>remover</button>
          )}
          {ok && <span className="pequeno" role="status">✓ Gravado no .env local.</span>}
          {teste.isSuccess && <span className="pequeno" role="status">✓ Enviado — confira a caixa de entrada (e o spam).</span>}
          {gravar.error && <span className="erro" role="alert">{(gravar.error as Error).message}</span>}
          {teste.error && <span className="erro" role="alert">{(teste.error as Error).message}</span>}
        </div>
      </form>
    </Painel>
  );
}
