// Minha conta: perfil, senha, segundo fator e os DIREITOS DO TITULAR da LGPD (art. 18):
// acesso, portabilidade, correção e eliminação.
import { useState, type FormEvent } from "react";
import { useAcesso, useMeusDados } from "../../api/cliente";
import type { Usuario } from "../../api/tipos";
import { Painel } from "../../componentes/base";
import { PainelEmailAlertas } from "../alertas/EmailAlertas";
import { AvisoPrivacidade } from "./Entrada";

const dataHora = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "—";

function Senha() {
  const { trocarSenha } = useAcesso();
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [ok, setOk] = useState(false);
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    setOk(false);
    trocarSenha.mutate({ atual, nova }, { onSuccess: () => { setAtual(""); setNova(""); setOk(true); } });
  };
  return (
    <form className="form-agenda" onSubmit={enviar}>
      <div className="linha-campos">
        <label className="campo" style={{ flex: "1 1 200px" }}>Senha atual<input type="password" value={atual} onChange={(e) => setAtual(e.target.value)} autoComplete="current-password" required /></label>
        <label className="campo" style={{ flex: "1 1 200px" }}>Nova senha (12+ caracteres)<input type="password" value={nova} onChange={(e) => setNova(e.target.value)} autoComplete="new-password" required minLength={12} maxLength={128} /></label>
      </div>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <button className="botao" type="submit" disabled={trocarSenha.isPending}>Trocar senha</button>
        {ok && <span className="pequeno" role="status">✓ Senha trocada. As suas outras sessões foram encerradas.</span>}
        {trocarSenha.error && <span className="erro" role="alert">{(trocarSenha.error as Error).message}</span>}
      </div>
    </form>
  );
}

function SegundoFator({ u }: { u: Usuario }) {
  const { totpIniciar, totpConfirmar, totpDesativar } = useAcesso();
  const [codigo, setCodigo] = useState("");
  const [senha, setSenha] = useState("");
  if (u.totp_ativo) {
    return (
      <form className="linha-campos" onSubmit={(e) => { e.preventDefault(); totpDesativar.mutate(senha, { onSuccess: () => setSenha("") }); }}>
        <span className="selo-status" style={{ ["--cor" as string]: "var(--bom)" }}><span aria-hidden>✓</span> ativo</span>
        <label className="campo">Senha para desativar<input type="password" value={senha} onChange={(e) => setSenha(e.target.value)} autoComplete="current-password" required /></label>
        <button className="botao" type="submit" disabled={totpDesativar.isPending}>Desativar</button>
        {totpDesativar.error && <span className="erro" role="alert">{(totpDesativar.error as Error).message}</span>}
      </form>
    );
  }
  const s = totpIniciar.data;
  return (
    <div>
      <p className="pequeno secundario" style={{ marginTop: 0 }}>
        Além da senha, pede um código de 6 dígitos do celular (Google Authenticator, Microsoft Authenticator, Authy…).
        {u.papel === "admin" && <b> Recomendado para o administrador (ISO 27002 8.5: acesso privilegiado).</b>}
      </p>
      {!s ? (
        <button className="botao primario" onClick={() => totpIniciar.mutate()} disabled={totpIniciar.isPending}>
          Gerar o QR code e configurar o segundo fator</button>
      ) : (
        <form className="form-agenda" onSubmit={(e) => { e.preventDefault(); totpConfirmar.mutate(codigo); }}>
          <ol className="passos">
            <li>No aplicativo autenticador do celular, toque em <b>adicionar conta</b> e em <b>ler QR code</b>, e aponte a câmera:
              <img className="qr-totp" src={s.qr} alt="QR code para configurar o aplicativo autenticador (Análise Gráfica)" width={220} height={220} /></li>
            <li>Sem câmera? Escolha <b>inserir chave de configuração</b>: conta <code>Analise Grafica</code>, chave (baseada no tempo)<br />
              <code className="chave-totp">{s.segredo.replace(/(.{4})/g, "$1 ").trim()}</code>
              <br /><span className="pequeno secundario">Anote esta chave em papel e guarde: o app não tem códigos de recuperação
              — com ela você recoloca a conta num celular novo.</span></li>
            <li>Digite abaixo o código de 6 dígitos que aparecer no aplicativo e clique em <b>Ativar</b>.</li>
          </ol>
          <div className="linha-campos">
            <label className="campo">Código<input value={codigo} onChange={(e) => setCodigo(e.target.value.replace(/\D/g, "").slice(0, 6))}
                                                   inputMode="numeric" autoComplete="one-time-code" required pattern="\d{6}" /></label>
            <button className="botao primario" type="submit" disabled={totpConfirmar.isPending}>Ativar</button>
          </div>
          {totpConfirmar.error && <span className="erro" role="alert">{(totpConfirmar.error as Error).message}</span>}
        </form>
      )}
    </div>
  );
}

function MeusDadosLGPD() {
  const [ver, setVer] = useState(false);
  const q = useMeusDados(ver);
  const d = q.data;
  return (
    <div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="botao" aria-pressed={ver} onClick={() => setVer((x) => !x)}>{ver ? "Esconder" : "Ver os dados que o app guarda sobre mim"}</button>
        <a className="botao" href="/api/conta/dados/exportar" download="meus-dados-analisegrafica.json">Baixar meus dados (JSON)</a>
      </div>
      {ver && d && (
        <div className="dados-titular">
          <table className="dados">
            <tbody>
              <tr><td>Nome</td><td>{d.titular.nome}</td></tr>
              <tr><td>E-mail</td><td>{d.titular.email}</td></tr>
              <tr><td>Papel</td><td>{d.titular.papel === "admin" ? "administrador" : "cliente"}</td></tr>
              <tr><td>Conta criada em</td><td>{dataHora(d.titular.criado_em)}</td></tr>
              <tr><td>Último acesso</td><td>{dataHora(d.titular.ultimo_login)}</td></tr>
              <tr><td>Segundo fator</td><td>{d.titular.segundo_fator ? "ativo" : "não"}</td></tr>
              <tr><td>Aviso de privacidade</td><td>versão {d.titular.aviso_privacidade.versao ?? "—"}, ciência em {dataHora(d.titular.aviso_privacidade.ciencia_em)}</td></tr>
              <tr><td>Senha</td><td>{d.senha}</td></tr>
              <tr><td>Sessões ativas</td><td>{d.sessoes_ativas.length}</td></tr>
              <tr><td>Finalidade</td><td>{d.finalidade}</td></tr>
            </tbody>
          </table>
          <h3>Registros de segurança da sua conta ({d.registros_de_seguranca.length})</h3>
          <div className="tabela-rolagem" style={{ maxHeight: 260 }}>
            <table className="dados">
              <thead><tr><th>Quando</th><th style={{ textAlign: "left" }}>O quê</th><th>Endereço</th></tr></thead>
              <tbody>{d.registros_de_seguranca.map((r) => (
                <tr key={r.id}><td className="num">{dataHora(r.quando)}</td><td style={{ textAlign: "left" }}>{r.descricao}</td><td>{r.ip ?? "—"}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function Excluir({ u }: { u: Usuario }) {
  const { excluirConta } = useAcesso();
  const [senha, setSenha] = useState("");
  const [certeza, setCerteza] = useState(false);
  return (
    <form className="form-agenda" onSubmit={(e) => { e.preventDefault(); if (certeza) excluirConta.mutate(senha); }}>
      <p className="pequeno secundario" style={{ margin: 0 }}>
        Apaga a sua conta (nome, e-mail, senha, sessões). Os registros de segurança que restarem ficam só com um código
        aleatório que não identifica mais você e somem no prazo de retenção.
        {u.papel === "admin" && " Se você for o único administrador, crie outro antes."}
      </p>
      <div className="linha-campos">
        <label className="campo">Senha<input type="password" value={senha} onChange={(e) => setSenha(e.target.value)} autoComplete="current-password" required /></label>
        <label className="campo-check"><input type="checkbox" checked={certeza} onChange={(e) => setCerteza(e.target.checked)} /> Entendo que não dá para desfazer</label>
        <button className="botao perigo" type="submit" disabled={!certeza || excluirConta.isPending}>Excluir minha conta</button>
      </div>
      {excluirConta.error && <span className="erro" role="alert">{(excluirConta.error as Error).message}</span>}
    </form>
  );
}

export function MinhaConta({ u }: { u: Usuario }) {
  const { perfil } = useAcesso();
  const [nome, setNome] = useState(u.nome);
  return (
    <div className="grade-paineis">
      <div className="col-12">
        <Painel titulo="Minha conta" subtitulo={`${u.papel === "admin" ? "Administrador" : "Cliente"} · sessão até ${dataHora(u.sessao_expira_em)} (cai antes por inatividade)`}>
          <form className="linha-campos" onSubmit={(e) => { e.preventDefault(); perfil.mutate(nome); }}>
            <label className="campo" style={{ flex: "1 1 220px" }}>Nome<input value={nome} onChange={(e) => setNome(e.target.value)} maxLength={80} required /></label>
            <label className="campo" style={{ flex: "1 1 220px" }}>E-mail (login)<input value={u.email} disabled /></label>
            <button className="botao" type="submit" disabled={perfil.isPending || nome === u.nome}>Salvar nome</button>
          </form>
          {perfil.error && <div className="erro" role="alert">{(perfil.error as Error).message}</div>}
          <p className="pequeno apagado">Para trocar o e-mail, fale com o administrador.</p>
        </Painel>
      </div>
      <div className="col-6"><Painel titulo="Senha"><Senha /></Painel></div>
      <div className="col-6"><Painel titulo="Segundo fator (código no celular)"><SegundoFator u={u} /></Painel></div>
      <div className="col-12"><PainelEmailAlertas email={u.email} /></div>
      <div className="col-12">
        <Painel titulo="Meus dados (LGPD)" subtitulo="Seus direitos como titular: ver, baixar, corrigir e excluir os dados da sua conta">
          <MeusDadosLGPD />
          <AvisoPrivacidade />
        </Painel>
      </div>
      <div className="col-12"><Painel titulo="Excluir conta" className="painel-perigo"><Excluir u={u} /></Painel></div>
    </div>
  );
}
