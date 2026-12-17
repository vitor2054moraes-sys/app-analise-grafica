// Administração (só o papel admin; o servidor nega o resto — ISO 27001 A.8.2 acesso privilegiado):
// contas de clientes, registro de auditoria encadeado e a varredura de segurança do código.
import { useMemo, useState, type FormEvent } from "react";
import { useAdmin, useAuditoria, useBackups, useUsuarios, useVarredura } from "../../api/cliente";
import type { AchadoVarredura, Papel, Usuario } from "../../api/tipos";
import { Chips, Estado, Painel } from "../../componentes/base";
import { useIdioma } from "../../util/idioma";

type Parte = "usuarios" | "auditoria" | "backups" | "codigo";
const NOME: Record<Parte, string> = {
  usuarios: "Usuários", auditoria: "Registro de auditoria", backups: "Cópias de segurança", codigo: "Segurança do código",
};
const dataHora = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "—";

function SenhaProvisoria({ email, senha, fechar }: { email: string; senha: string; fechar: () => void }) {
  const [copiado, setCopiado] = useState(false);
  return (
    <div className="veredito veredito-alerta" role="status">
      <b>Senha provisória de {email}</b> — aparece só agora:
      <div style={{ display: "flex", gap: 8, alignItems: "center", margin: "6px 0", flexWrap: "wrap" }}>
        <code className="chave-totp">{senha}</code>
        <button className="botao fantasma pequeno" onClick={() => { navigator.clipboard?.writeText(senha); setCopiado(true); }}>
          {copiado ? "✓ copiada" : "copiar"}</button>
        <button className="botao fantasma pequeno" onClick={fechar}>já entreguei</button>
      </div>
      <span className="pequeno secundario">Entregue por um canal seguro (pessoalmente ou por mensagem que se apaga); a pessoa troca no primeiro acesso.</span>
    </div>
  );
}

function Usuarios({ eu }: { eu: Usuario }) {
  const q = useUsuarios();
  const a = useAdmin();
  const { t } = useIdioma();
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [papel, setPapel] = useState<Papel>("cliente");
  const [provisoria, setProvisoria] = useState<{ email: string; senha: string } | null>(null);
  const criar = (e: FormEvent) => {
    e.preventDefault();
    a.criar.mutate({ nome, email, papel }, {
      onSuccess: (r) => { setProvisoria({ email: r.usuario.email, senha: r.senha_provisoria }); setNome(""); setEmail(""); },
    });
  };
  const erro = a.criar.error ?? a.alterar.error ?? a.redefinir.error ?? a.excluir.error ?? a.encerrar.error ?? a.zerarFator.error;
  return (
    <>
      <Painel titulo="Nova conta" subtitulo="Provisionamento formal: o administrador cria; a pessoa recebe uma senha provisória e a troca no primeiro acesso">
        <form className="linha-campos" onSubmit={criar}>
          <label className="campo" style={{ flex: "1 1 200px" }}>Nome<input value={nome} onChange={(e) => setNome(e.target.value)} required maxLength={80} /></label>
          <label className="campo" style={{ flex: "1 1 240px" }}>E-mail<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} autoComplete="off" /></label>
          <fieldset className="campo"><legend>Papel</legend>
            <Chips nome="papel" opcoes={["cliente", "admin"] as Papel[]} valor={papel} onChange={setPapel} rotulo={(p) => (p === "admin" ? "Administrador" : "Cliente")} />
          </fieldset>
          <button className="botao primario" type="submit" disabled={a.criar.isPending}>Criar conta</button>
        </form>
        {papel === "admin" && <p className="pequeno apagado">Administrador tem acesso total (bilhetes, agenda, configuração, contas). Conceda só a quem precisa.</p>}
        {provisoria && <SenhaProvisoria {...provisoria} fechar={() => setProvisoria(null)} />}
        {erro && <div className="erro" role="alert">{(erro as Error).message}</div>}
      </Painel>
      <Painel titulo="Contas" subtitulo="Revise periodicamente: quem não precisa mais de acesso deve ser desativado (ISO 27001 A.5.18)">
        <Estado q={q}>
          {(d) => (
            <div className="tabela-rolagem">
              <table className="dados">
                <thead><tr><th>Nome</th><th style={{ textAlign: "left" }}>E-mail</th><th>Papel</th><th>Situação</th><th>2º fator</th>
                  <th>Último acesso</th><th>Sessões</th><th style={{ textAlign: "left" }}>Ações</th></tr></thead>
                <tbody>
                  {d.usuarios.map((u) => {
                    const souEu = u.id === eu.id;
                    return (
                      <tr key={u.id}>
                        <td>{u.nome}{souEu && <span className="apagado"> (você)</span>}</td>
                        <td style={{ textAlign: "left" }}>{u.email}</td>
                        <td>{u.papel === "admin" ? "admin" : "cliente"}</td>
                        <td>{!u.ativo ? "desativada" : u.bloqueado ? "bloqueada" : u.trocar_senha ? "senha provisória" : "ativa"}</td>
                        <td>{u.totp_ativo ? "✓" : "—"}</td>
                        <td className="num">{dataHora(u.ultimo_login)}</td>
                        <td className="num">{u.sessoes ?? 0}</td>
                        <td style={{ textAlign: "left" }}>
                          <div className="acoes-linha">
                            <button className="botao fantasma pequeno" disabled={souEu}
                                    onClick={() => a.alterar.mutate({ id: u.id, ativo: !u.ativo })}>{u.ativo ? "desativar" : "ativar"}</button>
                            <button className="botao fantasma pequeno" disabled={souEu}
                                    onClick={() => window.confirm(`Mudar ${u.nome} para ${u.papel === "admin" ? "cliente" : "administrador"}?`)
                                      && a.alterar.mutate({ id: u.id, papel: u.papel === "admin" ? "cliente" : "admin" })}>
                              {u.papel === "admin" ? "tornar cliente" : "tornar admin"}</button>
                            <button className="botao fantasma pequeno" disabled={souEu}
                                    onClick={() => window.confirm(`Gerar senha provisória para ${u.nome}? A senha atual deixa de valer.`)
                                      && a.redefinir.mutate(u.id, { onSuccess: (r) => setProvisoria({ email: r.usuario.email, senha: r.senha_provisoria }) })}>
                              redefinir senha</button>
                            {u.totp_ativo && (
                              <button className="botao fantasma pequeno" disabled={souEu}
                                      title={souEu ? t("O próprio segundo fator se troca em Conta e detalhes; sem acesso nenhum, use a linha de comando (zerar-segundo-fator).") : undefined}
                                      onClick={() => window.confirm(t("Zerar o segundo fator de {nome}? O aplicativo e os códigos de recuperação deixam de valer e as sessões caem. Confira a identidade da pessoa antes.", { nome: u.nome }))
                                        && a.zerarFator.mutate(u.id)}>{t("zerar 2º fator")}</button>
                            )}
                            <button className="botao fantasma pequeno" disabled={!u.sessoes} onClick={() => a.encerrar.mutate(u.id)}>encerrar sessões</button>
                            <button className="botao fantasma pequeno texto-perigo" disabled={souEu}
                                    onClick={() => window.confirm(`Excluir a conta de ${u.nome}? Não dá para desfazer.`) && a.excluir.mutate(u.id)}>excluir</button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Estado>
      </Painel>
    </>
  );
}

function RegistroAuditoria() {
  const [evento, setEvento] = useState("");
  const q = useAuditoria(evento);
  const u = useUsuarios();
  const nomes = useMemo(() => Object.fromEntries((u.data?.usuarios ?? []).map((x) => [x.id, x.nome])), [u.data]);
  const quem = (id: string | null) => (id ? nomes[id] ?? `conta excluída (${id.slice(0, 6)})` : "—");
  return (
    <Painel titulo="Registro de auditoria" subtitulo="Eventos de segurança e de administração (ISO 27002 8.15), encadeados e assinados com chave guardada fora do banco; sem senhas, tokens ou e-mails">
      <Estado q={q}>
        {(d) => (
          <>
            <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
              <span className="selo-status" style={{ ["--cor" as string]: d.integridade.integra ? "var(--bom)" : "var(--critico)" }}>
                <span aria-hidden>{d.integridade.integra ? "✓" : "✖"}</span>
                {d.integridade.integra ? ` cadeia íntegra (${d.integridade.linhas} registros)` : ` ALTERADO a partir do registro #${d.integridade.quebra_em}`}
              </span>
              <span className="pequeno apagado">retenção: {d.retencao_dias} dias</span>
              {d.integridade.cabeca && (
                <span className="pequeno secundario" title="Anote este código fora do computador (papel, celular): se um dia a cadeia for refeita, ele deixa de bater.">
                  âncora: <code>{d.integridade.cabeca}</code></span>
              )}
              <label className="pequeno secundario" style={{ marginLeft: "auto" }}>Evento{" "}
                <select value={evento} onChange={(e) => setEvento(e.target.value)}>
                  <option value="">todos</option>
                  {Object.entries(d.eventos).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </label>
            </div>
            <div className="tabela-rolagem" style={{ maxHeight: 520 }}>
              <table className="dados">
                <thead><tr><th>Quando</th><th style={{ textAlign: "left" }}>Evento</th><th>Quem</th><th>Sobre</th><th>Endereço</th><th style={{ textAlign: "left" }}>Detalhe</th></tr></thead>
                <tbody>{d.linhas.map((l) => (
                  <tr key={l.id} className={["login_falha", "conta_bloqueada", "acesso_negado", "limite_ip", "login_bloqueado"].includes(l.evento) ? "linha-alerta" : ""}>
                    <td className="num">{dataHora(l.quando)}</td><td style={{ textAlign: "left" }}>{l.descricao}</td>
                    <td>{quem(l.usuario_id)}</td><td>{l.alvo_id ? quem(l.alvo_id) : "—"}</td><td>{l.ip ?? "—"}</td>
                    <td style={{ textAlign: "left", whiteSpace: "normal" }} className="pequeno secundario">{l.detalhe}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </>
        )}
      </Estado>
    </Painel>
  );
}

const COR_SEV: Record<AchadoVarredura["severidade"], string> = {
  "CRÍTICA": "var(--critico)", ALTA: "var(--serio)", "MÉDIA": "var(--alerta)", BAIXA: "var(--eixo)",
};

function SegurancaCodigo() {
  const q = useVarredura();
  const { varrer } = useAdmin();
  return (
    <Painel titulo="Segurança do código" subtitulo="gitleaks (segredos), Semgrep (análise estática) e Trivy (dependências vulneráveis) — ISO 27002 8.8 e 8.25–8.29"
            acoes={<button className="botao primario" disabled={varrer.isPending || q.data?.estado.status === "rodando"} onClick={() => varrer.mutate()}>
              {q.data?.estado.status === "rodando" ? "Rodando…" : "Rodar agora"}</button>}>
      <Estado q={q}>
        {(d) => (
          <>
            {d.estado.status === "rodando" && <div className="carregando">{d.estado.etapa || "rodando…"}</div>}
            {d.estado.status === "erro" && <div className="erro" role="alert">A varredura falhou: {d.estado.erro}</div>}
            {!d.ultimo ? <p className="apagado">Ainda não houve varredura. Clique em "Rodar agora" (leva menos de 1 minuto).</p> : (
              <>
                <p className="secundario">Última: {dataHora(d.ultimo.quando)} · {d.ultimo.duracao_s} s ·{" "}
                  {Object.entries(d.ultimo.resumo).map(([s, n]) => `${s} ${n}`).join(" · ")}</p>
                {Object.entries(d.ultimo.ferramentas).map(([nome, f]) => (
                  <div key={nome} className="bloco-ferramenta">
                    <h3>{nome} {f.versao && <span className="apagado">v{f.versao}</span>} —{" "}
                      {!f.ok ? <span className="var-neg">não rodou: {f.erro}</span> : f.achados.length === 0 ? "✓ nenhum achado" : `${f.achados.length} achado(s)`}</h3>
                    {f.achados.length > 0 && (
                      <ul className="lista-achados">{f.achados.map((x, i) => (
                        <li key={i}><span className="selo-status" style={{ ["--cor" as string]: COR_SEV[x.severidade] }}><span aria-hidden>!</span> {x.severidade}</span>{" "}
                          <code>{x.regra}</code> {x.arquivo}{x.linha ? `:${x.linha}` : ""}{x.pacote ? ` — ${x.pacote} → ${x.correcao ?? "sem correção"}` : ""}
                          <div className="pequeno secundario">{x.descricao}</div></li>
                      ))}</ul>
                    )}
                  </div>
                ))}
              </>
            )}
            <p className="pequeno apagado">As ferramentas ficam fora do projeto ({String(d.ferramentas.pasta)}), em versões fixas com SHA-256 conferido.
              Nenhum código é enviado: o Semgrep roda com métricas desligadas e o gitleaks mascara o que encontrar.
              Linha de comando: <code>python -m analisegrafica varredura</code>.</p>
          </>
        )}
      </Estado>
    </Painel>
  );
}

function CopiasSeguranca() {
  const q = useBackups();
  const { backup } = useAdmin();
  return (
    <Painel titulo="Cópias de segurança do banco de contas" subtitulo="Automáticas a cada 24 h (e ao abrir o app), conferidas, com a chave da auditoria junto (ISO 27002 8.13)"
            acoes={<button className="botao primario" disabled={backup.isPending} onClick={() => backup.mutate()}>Fazer cópia agora</button>}>
      {backup.data && <div className="aviso-linha" role="status">{backup.data.feito ? `✓ Cópia ${backup.data.nome} feita e conferida.` : backup.data.motivo}</div>}
      {backup.error && <div className="erro" role="alert">{(backup.error as Error).message}</div>}
      <Estado q={q}>
        {(d) => (
          <>
            {d.backups.length === 0 ? <p className="apagado">Nenhuma cópia ainda.</p> : (
              <div className="tabela-rolagem">
                <table className="dados">
                  <thead><tr><th>Cópia</th><th>Quando</th><th>Tamanho</th><th>Chave da auditoria</th></tr></thead>
                  <tbody>{d.backups.map((b) => (
                    <tr key={b.nome}><td><code>{b.nome}</code></td><td className="num">{new Date(b.quando * 1000).toLocaleString("pt-BR")}</td>
                      <td className="num">{(b.bytes / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} KB</td><td>{b.com_chave ? "✓" : "—"}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            )}
            <p className="pequeno apagado">Ficam as {d.manter} mais recentes em <code>{d.pasta}</code> (fora do OneDrive). Protegem contra corrupção e
              exclusão acidental, não contra perda do disco: copie de vez em quando essa pasta para um pendrive/HD com BitLocker
              (ela tem nomes e e-mails dos clientes). Para restaurar, com o app fechado: <code>python -m analisegrafica contas restaurar NOME_DA_COPIA</code>.</p>
          </>
        )}
      </Estado>
    </Painel>
  );
}

export function AbaAdmin({ eu }: { eu: Usuario }) {
  const [parte, setParte] = useState<Parte>("usuarios");
  return (
    <>
      <nav className="sub-abas" aria-label="Partes da administração">
        <Chips nome="parte" opcoes={["usuarios", "auditoria", "backups", "codigo"] as Parte[]} valor={parte} onChange={setParte} rotulo={(p) => NOME[p]} />
      </nav>
      {parte === "usuarios" && <Usuarios eu={eu} />}
      {parte === "auditoria" && <RegistroAuditoria />}
      {parte === "backups" && <CopiasSeguranca />}
      {parte === "codigo" && <SegurancaCodigo />}
    </>
  );
}
