// Alertas por e-mail — a escolha de CADA pessoa (sessão 27: "o cliente escolhe se quer ou não receber e o que receber,
// como exemplo valor de um ativo chegou x"). Cliente: liga/desliga (consentimento, desligado por padrão), escolhe os tipos
// e confirma o e-mail da conta com o código de 6 dígitos que o app manda (nada sai antes disso). Administrador: escolhe os
// tipos; liga/desliga e o destinatário dele ficam em Configurações deste computador → E-mail.
// Status sempre com ícone + rótulo (nunca só cor).
import { useState, type FormEvent } from "react";
import { useAlertasEmail, useMutacoesAlertasEmail } from "../../api/cliente";
import type { AlertasEmail, CategoriaEmail } from "../../api/tipos";
import { Painel } from "../../componentes/base";

const CATEGORIAS: { id: CategoriaEmail; nome: string; dica: string }[] = [
  { id: "preco", nome: "Preço-alvo", dica: "o ativo subiu ou caiu até o valor que você escolheu" },
  { id: "media", nome: "Médias móveis", dica: "o preço chegou a uma média (ex.: 200, 56, 21 dias)" },
  { id: "regiao", nome: "Regiões de liquidez", dica: "o preço chegou a uma região de muito volume negociado" },
  { id: "sr", nome: "Suporte e resistência", dica: "o preço chegou a um nível onde virou antes" },
  { id: "medo", nome: "Medo × ganância extremos", dica: "o medo × ganância de um ativo entrou em medo extremo ou ganância extrema" },
  { id: "rastreador", nome: "Rastreadores salvos", dica: "um ativo começou a passar na fórmula de um rastreador seu" },
];
const dataHora = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—";

function Tipos({ d }: { d: AlertasEmail }) {
  const { definir } = useMutacoesAlertasEmail();
  const alternar = (id: CategoriaEmail) =>
    definir.mutate({ tipos: d.tipos.includes(id) ? d.tipos.filter((t) => t !== id) : [...d.tipos, id] });
  return (
    <fieldset className="grupo-email" disabled={definir.isPending}>
      <legend className="rotulo">O que receber</legend>
      {CATEGORIAS.map((c) => (
        <label key={c.id} className="campo-check" title={c.dica}>
          <input type="checkbox" checked={d.tipos.includes(c.id)} onChange={() => alternar(c.id)} /> {c.nome}
        </label>
      ))}
      {definir.error && <div className="erro pequeno" role="alert">{(definir.error as Error).message}</div>}
    </fieldset>
  );
}

function Codigo({ email }: { email: string }) {
  const { codigo, confirmar } = useMutacoesAlertasEmail();
  const [valor, setValor] = useState("");
  const enviar = (e: FormEvent) => { e.preventDefault(); confirmar.mutate(valor, { onSuccess: () => setValor("") }); };
  return (
    <form className="form-alerta" onSubmit={enviar} aria-label="Confirmar o e-mail com o código">
      <p className="pequeno" style={{ margin: "0 0 6px" }}>
        <span aria-hidden>✉</span> Falta confirmar: mandamos um código de 6 dígitos para <b>{email}</b> (vale 30 minutos;
        olhe também o spam). Nenhum alerta sai antes disso.
      </p>
      <div className="linha-form">
        <input className="campo-curto" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={valor}
               onChange={(e) => setValor(e.target.value.replace(/\D/g, ""))} placeholder="000000" aria-label="Código de 6 dígitos" />
        <button className="botao primario" type="submit" disabled={valor.length !== 6 || confirmar.isPending}>Confirmar</button>
        <button className="botao fantasma pequeno" type="button" disabled={codigo.isPending} onClick={() => codigo.mutate()}>
          {codigo.isPending ? "Mandando…" : "Mandar outro código"}</button>
      </div>
      {codigo.isSuccess && !confirmar.error && <p className="pequeno" role="status">Código novo enviado.</p>}
      {(confirmar.error || codigo.error) && (
        <div className="erro pequeno" role="alert">{((confirmar.error || codigo.error) as Error).message}</div>
      )}
    </form>
  );
}

function Cliente({ d, email }: { d: AlertasEmail; email: string }) {
  const { definir } = useMutacoesAlertasEmail();
  return (
    <>
      {!d.liberado && (
        <p className="nota"><span aria-hidden>—</span> O administrador ainda não liberou o envio de alertas por e-mail neste app.
          Enquanto isso, os seus alertas continuam aparecendo aqui e no sino.</p>
      )}
      <label className="campo-check" style={{ fontSize: "1rem" }}>
        <input type="checkbox" checked={d.ligado} disabled={definir.isPending || (!d.ligado && !d.liberado)}
               onChange={(e) => definir.mutate({ ligado: e.target.checked })} />
        <b>Quero receber os meus alertas por e-mail</b>&nbsp;em <b>{email}</b>
      </label>
      {d.ligado && d.confirmado && (
        <p className="pequeno" role="status" style={{ margin: "4px 0 8px" }}>
          <span className="selo-status" style={{ ["--cor" as string]: "var(--bom)" }}><span aria-hidden>✓</span> ligado</span>{" "}
          desde {dataHora(d.desde)} · {d.envios_hoje} de {d.limite_dia} e-mails hoje
          {!d.liberado && <span className="apagado"> · parado: o administrador desligou o envio</span>}
        </p>
      )}
      {!d.ligado && d.ultimo_erro && (
        <p className="pequeno" role="alert"><span aria-hidden>⚠</span> Desligado sozinho: {d.ultimo_erro}. Confira o e-mail da conta
          com o administrador antes de ligar de novo.</p>
      )}
      {definir.error && <div className="erro pequeno" role="alert">{(definir.error as Error).message}</div>}
      {d.ligado && !d.confirmado && <Codigo email={email} />}
      <Tipos d={d} />
      <p className="nota">
        Vão só os SEUS alertas (das suas carteiras e dos seus rastreadores), um e-mail por rodada com os avisos novos — no
        máximo {d.limite_dia} por dia — e só os de depois que você ligou. O remetente é a conta de e-mail configurada pelo
        administrador. Você pode desligar quando quiser, aqui mesmo. O aviso descreve onde o preço chegou; não é
        recomendação de compra ou venda.
      </p>
    </>
  );
}

function Admin({ d }: { d: AlertasEmail }) {
  return (
    <>
      <p className="pequeno" style={{ margin: "0 0 8px" }}>
        <span className="selo-status" style={{ ["--cor" as string]: d.ligado ? "var(--bom)" : "var(--eixo)" }}>
          <span aria-hidden>{d.ligado ? "✓" : "—"}</span> {d.ligado ? "ligado" : "desligado"}
        </span>{" "}
        · Liga, desliga e o destinatário dos SEUS alertas: <b>Configurações deste computador → E-mail</b> (“Enviar também os meus
        alertas”). Lá também fica a opção que libera os clientes a receberem os deles.
      </p>
      <Tipos d={d} />
    </>
  );
}

export function PainelEmailAlertas({ email }: { email: string }) {
  const q = useAlertasEmail();
  const d = q.data;
  return (
    <Painel titulo="Receber por e-mail" subtitulo="Você escolhe se quer receber os seus alertas no e-mail e quais">
      {q.isLoading && <p className="apagado">Carregando…</p>}
      {q.error && <div className="erro" role="alert">{(q.error as Error).message}</div>}
      {d && (d.admin ? <Admin d={d} /> : <Cliente d={d} email={email} />)}
    </Painel>
  );
}
