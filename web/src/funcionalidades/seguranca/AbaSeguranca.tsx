import { useState, type FormEvent } from "react";
import { useFontesSeguranca, useMutacoesSeguranca } from "../../api/cliente";
import type { ItemFerramenta, StatusFerramenta, Verificacao } from "../../api/tipos";
import { Estado, Painel } from "../../componentes/base";
import { ConfigLocal } from "./ConfigLocal";

// status = paleta de STATUS, sempre com ícone + rótulo (nunca só a cor)
const STATUS: Record<StatusFerramenta, { icone: string; nome: string; cor: string }> = {
  ok: { icone: "✓", nome: "ok", cor: "var(--bom)" },
  alerta: { icone: "⚠", nome: "atenção", cor: "var(--alerta)" },
  perigo: { icone: "✖", nome: "perigo", cor: "var(--critico)" },
  informativo: { icone: "ℹ", nome: "informativo", cor: "var(--apagado)" },
  indisponivel: { icone: "—", nome: "sem resposta", cor: "var(--eixo)" },
  manual: { icone: "↗", nome: "conferir à mão", cor: "var(--eixo)" },
};

function Selo({ s }: { s: StatusFerramenta }) {
  const x = STATUS[s];
  return (
    <span className="selo-status" style={{ ["--cor" as string]: x.cor }}>
      <span aria-hidden>{x.icone}</span> {x.nome}
    </span>
  );
}

function ListaFerramentas({ itens }: { itens: ItemFerramenta[] }) {
  return (
    <div className="tabela-rolagem">
      <table className="dados">
        <thead><tr><th>Ferramenta</th><th>Resultado</th><th style={{ textAlign: "left" }}>O que encontrou</th><th></th></tr></thead>
        <tbody>
          {itens.map((i) => (
            <tr key={i.ferramenta}>
              <td>{i.ferramenta}</td>
              <td><Selo s={i.status} /></td>
              <td style={{ textAlign: "left", whiteSpace: "normal" }}>{i.resumo}</td>
              <td>{i.link && <a href={i.link} target="_blank" rel="noopener noreferrer">abrir ↗</a>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Resultado({ v }: { v: Verificacao }) {
  return (
    <div style={{ marginTop: 12 }}>
      <div className={`veredito veredito-${v.veredito.status}`}>
        <Selo s={v.veredito.status} /> <strong>{v.alvo}</strong> — {v.veredito.texto}
      </div>
      <ListaFerramentas itens={v.ferramentas} />
    </div>
  );
}

function Verificador() {
  const { verificar } = useMutacoesSeguranca();
  const [alvo, setAlvo] = useState("");
  const enviar = (e: FormEvent) => { e.preventDefault(); if (alvo.trim()) verificar.mutate(alvo.trim()); };
  return (
    <Painel titulo="Verificar um site" subtitulo="Antes de cadastrar numa corretora, exchange de cripto ou clicar num link de “oportunidade”">
      <form onSubmit={enviar} className="busca" style={{ maxWidth: 560 }}>
        <input style={{ flex: 1, width: "auto", textTransform: "none" }} value={alvo} onChange={(e) => setAlvo(e.target.value)}
               placeholder="ex.: corretora-exemplo.com.br" aria-label="Site a verificar" />
        <button className="botao primario" disabled={verificar.isPending}>{verificar.isPending ? "Verificando… (até 30 s)" : "Verificar"}</button>
      </form>
      <p className="nota">
        O domínio é consultado em VirusTotal, Google Safe Browsing, URLScan.io (só busca — nada é publicado), Whois/ICANN, SSL Labs e
        nos critérios do Security Headers; Scamadviser, Trustpilot e Reclame Aqui ficam como links. Nenhum dado seu é enviado.
        Endereços internos (127.0.0.1, 192.168.x…) são recusados.
      </p>
      {verificar.error && <div className="erro" role="alert">{(verificar.error as Error).message}</div>}
      {verificar.data && <Resultado v={verificar.data} />}
    </Painel>
  );
}

const COLUNAS = ["VirusTotal", "Google Safe Browsing", "URLScan.io", "Whois / ICANN", "SSL Labs", "TLS (conferência local)", "Security Headers"];
const CURTO: Record<string, string> = { "Google Safe Browsing": "Safe Browsing", "TLS (conferência local)": "TLS", "Whois / ICANN": "Whois" };

export function AbaSeguranca({ admin = false }: { admin?: boolean }) {
  if (!admin) {  // cliente: só o verificador; configuração e auditoria das fontes são do administrador
    return <div className="grade-paineis"><div className="col-12"><Verificador /></div></div>;
  }
  return <SegurancaAdmin />;
}

function SegurancaAdmin() {
  const q = useFontesSeguranca();
  const { reauditar } = useMutacoesSeguranca();
  return (
    <div className="grade-paineis">
      <div className="col-12" id="config-local"><ConfigLocal /></div>
      <div className="col-12"><Verificador /></div>
      <div className="col-12">
        <Painel titulo="Os sites que o app consulta" subtitulo="Auditoria com as mesmas ferramentas (cache de 24 h)"
                acoes={<button className="botao" disabled={reauditar.isPending || q.data?.estado.status === "rodando"}
                               onClick={() => reauditar.mutate()}>Refazer auditoria</button>}>
          <Estado q={q}>
            {(d) => (
              <>
                {d.estado.status === "rodando" && <div className="carregando">Auditando {d.estado.feitos}/{d.estado.total} sites…</div>}
                <div className="tabela-rolagem">
                  <table className="dados">
                    <thead><tr><th>Site</th><th>Uso no app</th><th>Veredito</th>{COLUNAS.map((c) => <th key={c}>{CURTO[c] ?? c}</th>)}</tr></thead>
                    <tbody>
                      {d.fontes.map((f) => {
                        const it = Object.fromEntries((f.ferramentas ?? []).map((i) => [i.ferramenta, i]));
                        return (
                          <tr key={f.host}>
                            <td>{f.host}</td>
                            <td style={{ textAlign: "left", whiteSpace: "normal", minWidth: 160 }} className="secundario">{f.uso}</td>
                            <td>{f.veredito ? <Selo s={f.veredito.status} /> : "…"}</td>
                            {COLUNAS.map((c) => (
                              <td key={c} title={it[c]?.resumo}>
                                {it[c] ? (it[c].link ? <a href={it[c].link} target="_blank" rel="noopener noreferrer"><Selo s={it[c].status} /></a> : <Selo s={it[c].status} />) : "…"}
                              </td>
                            ))}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <p className="nota">
                  Passe o mouse num resultado para ver o detalhe; clique para abrir a ferramenta. "Security Headers" é informativo: esses
                  cabeçalhos protegem quem navega no site, e o app só lê dados dessas APIs.
                  {!d.chaves.virustotal || !d.chaves.safe_browsing ? (
                    <> Para consultar VirusTotal e Google Safe Browsing automaticamente, crie chaves gratuitas e informe em <b>Configuração deste computador</b>, acima:
                      {" "}<code>VIRUSTOTAL_API_KEY=…</code> e <code>GOOGLE_SAFE_BROWSING_KEY=…</code>.</>
                  ) : null}
                </p>
                <h3>Este app (Análise Gráfica)</h3>
                <div className="aviso-linha">
                  Nota <b>{d.proprio.nota}</b> nos critérios do Security Headers: {d.proprio.presentes.join(", ")}.
                  {" "}{d.proprio.nota_texto} Também: só aceita chamadas como 127.0.0.1/localhost, e ações que alteram algo exigem o
                  cabeçalho do próprio app (proteção contra sites maliciosos abertos no navegador).
                </div>
              </>
            )}
          </Estado>
        </Painel>
      </div>
    </div>
  );
}
