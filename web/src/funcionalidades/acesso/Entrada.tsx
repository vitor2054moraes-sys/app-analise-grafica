// Tela de entrada: login (com 2º fator quando ativo) e o PRIMEIRO ACESSO, que cria a conta do
// administrador com o código de uso único que só existe neste computador (%LOCALAPPDATA%\AnaliseGrafica).
import DOMPurify from "dompurify";
import { marked } from "marked";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import { ErroApiDetalhado, useAcesso, usePrivacidade } from "../../api/cliente";
import type { Usuario } from "../../api/tipos";
import { useIdioma } from "../../util/idioma";
import { SEGUIDOR, TUBARAO } from "../apresentacao/formas";
import { SegundoFatorObrigatorio } from "./SegundoFator";

/** Sessão 40: quem entrou com um código de recuperação vê, já dentro do app, quantos restam (só nesta aba). */
export const CHAVE_RECUPERACAO = "analisegrafica-recuperacao-restantes";

export function Logo({ tamanho = 28 }: { tamanho?: number }) {
  return (
    <svg width={tamanho} height={tamanho} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="7" fill="var(--tinta)" />
      <path d="M5 20c5-9 13-11 22-6-6 0-9 2-11 6-3-2-7-2-11 0z" fill="var(--marca)" />
    </svg>
  );
}

/** O fundo da entrada (29/12/2026, pedido do adm: "uma imagem que tenha relação com o produto"): o mar da apresentação,
 *  parado. O tubarão (o capital grande) e o peixe pequeno que o segue, com as formas de apresentacao/formas.ts, sem WebGL, sem
 *  arquivo e sem rede (CSP). É enfeite: o leitor de tela não o vê. */
function ArteEntrada() {
  return (
    <div className="entrada-arte" aria-hidden>
      <svg className="entrada-arte__peixes" viewBox="0 0 1024 512" focusable="false">
        <path d={TUBARAO} className="entrada-arte__tubarao" />
        <path d={SEGUIDOR} className="entrada-arte__analisegrafica" />
      </svg>
    </div>
  );
}

export function Cartao({ titulo, subtitulo, children }: { titulo: string; subtitulo?: ReactNode; children: ReactNode }) {
  const { t } = useIdioma();
  return (
    <main className="entrada">
      <ArteEntrada />
      <p className="entrada-lema">{t("Siga o capital grande")}</p>
      <section className="cartao-entrada" aria-labelledby="titulo-entrada">
        <div className="marca" style={{ marginBottom: 18 }}><Logo />
          <div>Análise Gráfica<small>rastreador de capital</small></div>
        </div>
        <h1 id="titulo-entrada">{titulo}</h1>
        {subtitulo && <p className="secundario">{subtitulo}</p>}
        {children}
      </section>
    </main>
  );
}

export function AvisoPrivacidade({ aberto = false }: { aberto?: boolean }) {
  const q = usePrivacidade();
  const html = useMemo(() => (q.data ? DOMPurify.sanitize(marked.parse(q.data.markdown, { async: false }) as string) : ""), [q.data]);
  return (
    <details className="aviso-privacidade" open={aberto}>
      <summary>Aviso de privacidade (LGPD){q.data ? ` — versão ${q.data.versao}` : ""}</summary>
      {/* conteúdo vem do próprio app e passa pelo DOMPurify antes de virar HTML */}
      <div className="markdown" dangerouslySetInnerHTML={{ __html: html }} />
    </details>
  );
}

const DICA_SENHA = "Pelo menos 12 caracteres. Uma frase curta é mais forte e mais fácil de lembrar (ex.: três palavras e um número).";

function lerCodigoDoEndereco(): string {
  const m = window.location.hash.match(/primeiro-acesso=([A-Za-z0-9_-]{10,100})/);
  if (m) window.history.replaceState(null, "", window.location.pathname + window.location.search);  // tira da barra
  return m ? m[1] : "";
}

function PrimeiroAcesso() {
  const { primeiroAcesso } = useAcesso();
  const [codigo, setCodigo] = useState(lerCodigoDoEndereco);
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [conf, setConf] = useState("");
  const diferente = conf.length > 0 && conf !== senha;
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (senha !== conf) return;
    primeiroAcesso.mutate({ codigo, nome, email, senha });
  };
  return (
    <Cartao titulo="Primeiro acesso: crie a conta do administrador"
            subtitulo="O administrador é você: gerencia as contas de clientes, os bilhetes, a agenda, a configuração e a segurança.">
      <form className="form-entrada" onSubmit={enviar}>
        {!codigo || primeiroAcesso.isError ? (
          <label className="campo">Código de primeiro acesso
            <input value={codigo} onChange={(e) => setCodigo(e.target.value.trim())} autoComplete="off" required />
            <small>Abra o app pelo atalho "Análise Gráfica": ele já vem preenchido. O código também está em
              <code> %LOCALAPPDATA%\AnaliseGrafica\primeiro-acesso.txt</code> e vale 24 h.</small>
          </label>
        ) : <div className="aviso-linha">✓ Código de primeiro acesso recebido deste computador.</div>}
        <label className="campo">Seu nome<input value={nome} onChange={(e) => setNome(e.target.value)} autoComplete="name" required maxLength={80} /></label>
        <label className="campo">Seu e-mail (é o seu login)<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required maxLength={254} /></label>
        <label className="campo">Senha<input type="password" value={senha} onChange={(e) => setSenha(e.target.value)} autoComplete="new-password" required minLength={12} maxLength={128} />
          <small>{DICA_SENHA}</small></label>
        <label className="campo">Repita a senha<input type="password" value={conf} onChange={(e) => setConf(e.target.value)} autoComplete="new-password" required aria-invalid={diferente} />
          {diferente && <small className="var-neg">As senhas não conferem.</small>}</label>
        <AvisoPrivacidade />
        <button className="botao primario" type="submit" disabled={primeiroAcesso.isPending || diferente}>
          {primeiroAcesso.isPending ? "Criando…" : "Criar conta de administrador"}</button>
        {primeiroAcesso.error && <div className="erro" role="alert">{(primeiroAcesso.error as Error).message}</div>}
      </form>
    </Cartao>
  );
}

function Login() {
  const { t } = useIdioma();
  const { entrar } = useAcesso();
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [codigo, setCodigo] = useState("");
  const erro = entrar.error as ErroApiDetalhado | null;
  const precisaTotp = Boolean(erro?.corpo?.precisa_totp);
  const pedeCodigo = precisaTotp || codigo.length > 0;
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    entrar.mutate({ email, senha, codigo }, {
      onSuccess: (r) => {
        if (r.usuario.recuperacao_restantes !== undefined) sessionStorage.setItem(CHAVE_RECUPERACAO, String(r.usuario.recuperacao_restantes));
      },
    });
  };
  return (
    <Cartao titulo={t("Entrar")}>
      <form className="form-entrada" onSubmit={enviar}>
        <label className="campo">E-mail<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required autoFocus maxLength={254} /></label>
        <label className="campo">Senha<input type="password" value={senha} onChange={(e) => setSenha(e.target.value)} autoComplete="current-password" required maxLength={256} /></label>
        {pedeCodigo && (
          <label className="campo">{t("Código do aplicativo autenticador ou código de recuperação")}
            <input value={codigo} onChange={(e) => setCodigo(e.target.value.replace(/[^0-9A-Za-z -]/g, "").slice(0, 40))}
                   autoComplete="one-time-code" autoFocus autoCapitalize="none" spellCheck={false} maxLength={40}
                   placeholder={t("6 dígitos (ou um código de recuperação)")} />
            <small>{t("Perdeu o celular? Use um dos códigos de recuperação que você guardou.")}</small>
          </label>
        )}
        <button className="botao primario" type="submit" disabled={entrar.isPending}>{entrar.isPending ? "Entrando…" : "Entrar"}</button>
        {erro && !(precisaTotp && !codigo) && <div className="erro" role="alert">{erro.message}</div>}
        {precisaTotp && !codigo && <div className="aviso-linha" role="status">{t("Digite o código de 6 dígitos do seu aplicativo autenticador (ou um código de recuperação).")}</div>}
        {/* compacto (29/12/2026): as duas perguntas de quem não entra, uma linha cada; não há cadastro aberto, a conta é
            criada pelo administrador */}
        <ul className="entrada-ajuda">
          <li><strong>{t("Não tem conta?")}</strong> {t("Peça ao administrador: é ele quem cria.")}</li>
          <li><strong>{t("Esqueceu a senha?")}</strong> {t("O administrador redefine. Depois de 5 tentativas erradas, espere 15 minutos.")}</li>
        </ul>
        <AvisoPrivacidade />
      </form>
    </Cartao>
  );
}

export function Entrada({ primeiroAcesso }: { primeiroAcesso: boolean }) {
  return primeiroAcesso ? <PrimeiroAcesso /> : <Login />;
}

/** Senha provisória (troca obrigatória) e ciência do aviso de privacidade antes de usar o app. */
export function Pendencias({ usuario }: { usuario: Usuario }) {
  const { t } = useIdioma();
  const { trocarSenha, aceitarAviso, sair } = useAcesso();
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [conf, setConf] = useState("");
  const diferente = conf.length > 0 && conf !== nova;
  if (usuario.trocar_senha) {
    return (
      <Cartao titulo={`Olá, ${usuario.nome.split(" ")[0]}: crie a sua senha`}
              subtitulo="A senha que você recebeu é provisória e vale só para este primeiro acesso.">
        <form className="form-entrada" onSubmit={(e) => { e.preventDefault(); if (!diferente) trocarSenha.mutate({ atual, nova }); }}>
          <label className="campo">Senha provisória<input type="password" value={atual} onChange={(e) => setAtual(e.target.value)} autoComplete="current-password" required /></label>
          <label className="campo">Nova senha<input type="password" value={nova} onChange={(e) => setNova(e.target.value)} autoComplete="new-password" required minLength={12} maxLength={128} />
            <small>{DICA_SENHA}</small></label>
          <label className="campo">Repita a nova senha<input type="password" value={conf} onChange={(e) => setConf(e.target.value)} autoComplete="new-password" required aria-invalid={diferente} />
            {diferente && <small className="var-neg">As senhas não conferem.</small>}</label>
          <button className="botao primario" type="submit" disabled={trocarSenha.isPending || diferente}>Salvar a nova senha</button>
          {trocarSenha.error && <div className="erro" role="alert">{(trocarSenha.error as Error).message}</div>}
          <button type="button" className="botao fantasma" onClick={() => sair.mutate()}>Sair</button>
        </form>
      </Cartao>
    );
  }
  if (usuario.aviso_ok && usuario.precisa_2fa) {
    return (
      <Cartao titulo={t("Configure o segundo fator")} subtitulo={t("Obrigatório para o administrador.")}>
        <SegundoFatorObrigatorio />
        <button type="button" className="botao fantasma" style={{ marginTop: 12 }} onClick={() => sair.mutate()}>{t("Sair")}</button>
      </Cartao>
    );
  }
  return (
    <Cartao titulo="Aviso de privacidade" subtitulo="Antes de continuar, leia como os seus dados de conta são tratados.">
      <AvisoPrivacidade aberto />
      <div style={{ display: "flex", gap: 8, marginTop: 14, flexWrap: "wrap" }}>
        <button className="botao primario" onClick={() => aceitarAviso.mutate()} disabled={aceitarAviso.isPending}>Li e estou ciente</button>
        <button className="botao fantasma" onClick={() => sair.mutate()}>Sair</button>
      </div>
      {aceitarAviso.error && <div className="erro" role="alert">{(aceitarAviso.error as Error).message}</div>}
    </Cartao>
  );
}
