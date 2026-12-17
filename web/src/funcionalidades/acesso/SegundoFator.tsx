// Sessão 40 (pedido do usuário, 16/12/2026: "códigos de recuperação no app, e o segundo fator obrigatório para o admin"):
// cadastro do aplicativo autenticador, os 10 códigos de recuperação (aparecem UMA vez), troca de celular e códigos novos.
// O servidor guarda só o HMAC de cada código; a tela nunca os grava no navegador.
import { useState } from "react";
import { useAcesso, useSegundoFator } from "../../api/cliente";
import type { Usuario } from "../../api/tipos";
import { useIdioma } from "../../util/idioma";

const so6 = (s: string) => s.replace(/\D/g, "").slice(0, 6);

/** Os códigos de recuperação, mostrados uma vez. "Continuar" só depois de confirmar que guardou. */
export function CodigosRecuperacao({ codigos, continuar }: { codigos: string[]; continuar: () => void }) {
  const { t } = useIdioma();
  const [guardei, setGuardei] = useState(false);
  const [copiado, setCopiado] = useState(false);
  const texto = codigos.join("\n");
  const baixar = () => {
    const corpo = `${t("Análise Gráfica — códigos de recuperação (cada um vale uma vez)")}\n\n${texto}\n`;
    const url = URL.createObjectURL(new Blob([corpo], { type: "text/plain;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "analisegrafica-codigos-recuperacao.txt" });
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div className="veredito veredito-alerta" role="status">
      <b>{t("Seus códigos de recuperação — aparecem só agora")}</b>
      <p className="pequeno" style={{ margin: "6px 0" }}>
        {t("Se perder o celular, entre com a senha e um destes códigos no lugar do código do aplicativo. Cada um vale uma vez. Guarde fora do computador (papel ou gerenciador de senhas).")}
      </p>
      <ol className="codigos-recuperacao">{codigos.map((c) => <li key={c}><code>{c}</code></li>)}</ol>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", margin: "8px 0" }}>
        <button type="button" className="botao pequeno"
                onClick={() => navigator.clipboard?.writeText(texto).then(() => setCopiado(true), () => setCopiado(false))}>
          {copiado ? t("Copiados") : t("Copiar")}</button>
        <button type="button" className="botao pequeno" onClick={baixar}>{t("Baixar (.txt)")}</button>
      </div>
      <label className="campo-check"><input type="checkbox" checked={guardei} onChange={(e) => setGuardei(e.target.checked)} />
        {" "}{t("Guardei os códigos em lugar seguro")}</label>
      <div style={{ marginTop: 8 }}>
        <button type="button" className="botao primario" disabled={!guardei} onClick={continuar}>{t("Continuar")}</button>
      </div>
    </div>
  );
}

/** QR code + código de 6 dígitos. Com `pedirSenha`, é a troca de celular (o servidor exige a senha). */
export function CadastroAutenticador({ pedirSenha = false, terminou, cancelar }: {
  pedirSenha?: boolean; terminou: (r: { usuario: Usuario; codigos_recuperacao: string[] }) => void; cancelar?: () => void;
}) {
  const { t } = useIdioma();
  const { totpIniciar, totpConfirmar } = useAcesso();
  const [senha, setSenha] = useState("");
  const [codigo, setCodigo] = useState("");
  const s = totpIniciar.data;
  if (!s) {
    return (
      <form className="form-agenda" onSubmit={(e) => { e.preventDefault(); totpIniciar.mutate(pedirSenha ? senha : undefined); }}>
        {pedirSenha && (
          <label className="campo">{t("Sua senha (para trocar de celular)")}
            <input type="password" value={senha} onChange={(e) => setSenha(e.target.value)} autoComplete="current-password" required /></label>
        )}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="botao primario" type="submit" disabled={totpIniciar.isPending}>
            {t("Gerar o QR code e configurar o segundo fator")}</button>
          {cancelar && <button type="button" className="botao fantasma" onClick={cancelar}>{t("Cancelar")}</button>}
        </div>
        {totpIniciar.error && <span className="erro" role="alert">{(totpIniciar.error as Error).message}</span>}
      </form>
    );
  }
  return (
    <form className="form-agenda" onSubmit={(e) => { e.preventDefault(); totpConfirmar.mutate(codigo, { onSuccess: terminou }); }}>
      <ol className="passos">
        <li>{t("No aplicativo autenticador do celular (Google Authenticator, Microsoft Authenticator, Authy…), toque em adicionar conta e em ler QR code, e aponte a câmera:")}
          <img className="qr-totp" src={s.qr} alt={t("QR code para configurar o aplicativo autenticador (Análise Gráfica)")} width={220} height={220} /></li>
        <li>{t("Sem câmera? Escolha inserir chave de configuração: conta Analise Grafica, chave baseada no tempo:")}<br />
          <code className="chave-totp">{s.segredo.replace(/(.{4})/g, "$1 ").trim()}</code></li>
        <li>{t("Digite abaixo o código de 6 dígitos que aparecer no aplicativo e clique em Ativar. Em seguida aparecem os códigos de recuperação.")}</li>
      </ol>
      <div className="linha-campos">
        <label className="campo">{t("Código")}<input value={codigo} onChange={(e) => setCodigo(so6(e.target.value))}
                                                      inputMode="numeric" autoComplete="one-time-code" required pattern="\d{6}" /></label>
        <button className="botao primario" type="submit" disabled={totpConfirmar.isPending}>{t("Ativar")}</button>
        {cancelar && <button type="button" className="botao fantasma" onClick={cancelar}>{t("Cancelar")}</button>}
      </div>
      {totpConfirmar.error && <span className="erro" role="alert">{(totpConfirmar.error as Error).message}</span>}
    </form>
  );
}

/** Cadastro obrigatório do administrador (pendência): o app só abre depois. */
export function SegundoFatorObrigatorio() {
  const { t } = useIdioma();
  const { concluir } = useAcesso();
  const [feito, setFeito] = useState<{ usuario: Usuario; codigos_recuperacao: string[] } | null>(null);
  if (feito) return <CodigosRecuperacao codigos={feito.codigos_recuperacao} continuar={() => concluir(feito)} />;
  return (
    <>
      <p className="secundario" style={{ marginTop: 0 }}>
        {t("A conta de administrador tem acesso a tudo (contas, configuração e chaves, bilhetes). Por isso, além da senha, ela pede um código do celular. Configure agora para continuar.")}
      </p>
      <CadastroAutenticador terminou={setFeito} />
    </>
  );
}

/** Painel "Segundo fator" em Conta e detalhes. */
export function SegundoFatorConta({ u }: { u: Usuario }) {
  const { t } = useIdioma();
  const { totpDesativar, novosCodigos, concluir } = useAcesso();
  const sit = useSegundoFator();
  const [modo, setModo] = useState<"" | "trocar" | "novos" | "desativar">("");
  const [codigos, setCodigos] = useState<string[] | null>(null);
  const [depois, setDepois] = useState<Usuario | null>(null);   // a conta só é atualizada depois de ver os códigos
  const [senha, setSenha] = useState("");
  const [codigo, setCodigo] = useState("");
  const admin = u.papel === "admin";
  const limpar = () => { setModo(""); setSenha(""); setCodigo(""); };

  if (codigos) {
    return <CodigosRecuperacao codigos={codigos} continuar={() => { setCodigos(null); if (depois) concluir({ usuario: depois }); setDepois(null); }} />;
  }
  const terminou = (r: { usuario: Usuario; codigos_recuperacao: string[] }) => { limpar(); setDepois(r.usuario); setCodigos(r.codigos_recuperacao); };

  if (!u.totp_ativo) {
    return (
      <div>
        <p className="pequeno secundario" style={{ marginTop: 0 }}>
          {t("Além da senha, pede um código de 6 dígitos do celular. Ao ativar, você recebe 10 códigos de recuperação para o caso de perder o celular.")}
        </p>
        <CadastroAutenticador terminou={terminou} />
      </div>
    );
  }
  const restantes = sit.data?.codigos_restantes;
  return (
    <div className="form-agenda">
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <span className="selo-status" style={{ ["--cor" as string]: "var(--bom)" }}><span aria-hidden>✓</span> {t("ativo")}</span>
        {admin && <span className="pequeno secundario">{t("Obrigatório para o administrador.")}</span>}
        {restantes !== undefined && (
          <span className={restantes <= 2 ? "pequeno var-neg" : "pequeno secundario"}>
            {restantes <= 2 && <span aria-hidden>⚠ </span>}{t("Códigos de recuperação restantes: {n} de 10", { n: restantes })}</span>
        )}
      </div>
      {modo === "" && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="botao" onClick={() => setModo("novos")}>{t("Gerar novos códigos de recuperação")}</button>
          <button type="button" className="botao" onClick={() => setModo("trocar")}>{t("Trocar de celular")}</button>
          {!admin && <button type="button" className="botao fantasma" onClick={() => setModo("desativar")}>{t("Desativar")}</button>}
        </div>
      )}
      {modo === "trocar" && <CadastroAutenticador pedirSenha terminou={terminou} cancelar={limpar} />}
      {modo === "novos" && (
        <form className="linha-campos" onSubmit={(e) => {
          e.preventDefault();
          novosCodigos.mutate({ senha, codigo }, { onSuccess: (r) => { limpar(); setCodigos(r.codigos_recuperacao); } });
        }}>
          <label className="campo">{t("Senha")}<input type="password" value={senha} onChange={(e) => setSenha(e.target.value)} autoComplete="current-password" required /></label>
          <label className="campo">{t("Código do aplicativo")}<input value={codigo} onChange={(e) => setCodigo(so6(e.target.value))}
                                                                    inputMode="numeric" autoComplete="one-time-code" required pattern="\d{6}" /></label>
          <button className="botao primario" type="submit" disabled={novosCodigos.isPending}>{t("Gerar")}</button>
          <button type="button" className="botao fantasma" onClick={limpar}>{t("Cancelar")}</button>
          <span className="pequeno secundario" style={{ flexBasis: "100%" }}>{t("Os códigos antigos deixam de valer.")}</span>
          {novosCodigos.error && <span className="erro" role="alert">{(novosCodigos.error as Error).message}</span>}
        </form>
      )}
      {modo === "desativar" && (
        <form className="linha-campos" onSubmit={(e) => { e.preventDefault(); totpDesativar.mutate(senha, { onSuccess: limpar }); }}>
          <label className="campo">{t("Senha para desativar")}<input type="password" value={senha} onChange={(e) => setSenha(e.target.value)} autoComplete="current-password" required /></label>
          <button className="botao" type="submit" disabled={totpDesativar.isPending}>{t("Desativar")}</button>
          <button type="button" className="botao fantasma" onClick={limpar}>{t("Cancelar")}</button>
          {totpDesativar.error && <span className="erro" role="alert">{(totpDesativar.error as Error).message}</span>}
        </form>
      )}
    </div>
  );
}
