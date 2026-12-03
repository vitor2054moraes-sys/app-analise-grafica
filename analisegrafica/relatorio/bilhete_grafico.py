"""Bilhete da análise gráfica AGENDADA: Situação / O que mudou / O que observar.

Recebe o resultado de `analise.padroes.analisar` (via api.servicos.padroes) e a
"assinatura" da execução anterior do mesmo agendamento, para dizer o que mudou.
Descreve dados; nunca diz compre/venda (princípio 5 do projeto).
"""
from __future__ import annotations

from datetime import datetime

from ..ativos import ROTULO_PERIODO

_ESTADO = {"em_formacao": "em formação", "rompido_cima": "rompeu para CIMA", "rompido_baixo": "rompeu para BAIXO"}
_ESCALA = {"diario": "diária", "semanal": "semanal", "intraday": "intraday (60 min)"}
_VIES = {"alta": "de alta", "baixa": "de baixa", "neutro": "neutra"}


def _pct(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def _br(x) -> str:
    return "—" if x is None else f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def assinatura(res: dict) -> dict:
    figs = [{"tipo": f["tipo"], "nome": f["nome"], "detectado_em": f["detectado_em"], "estado": f["status"]["estado"]}
            for f in res.get("figuras", [])]
    return {"figuras": figs, "estrutura": (res.get("estrutura") or {}).get("veredito", "")}


def _mudancas(atual: dict, anterior: dict | None) -> list[str]:
    if not anterior:
        return ["Primeira análise deste agendamento — nada para comparar ainda."]
    out = []
    antes = {(f["tipo"], f["detectado_em"]): f for f in anterior.get("figuras", [])}
    agora = {(f["tipo"], f["detectado_em"]): f for f in atual["figuras"]}
    for k, f in agora.items():
        if k not in antes:
            out.append(f"**Nova figura:** {f['nome']} (reconhecida em {f['detectado_em']}, {_ESTADO[f['estado']]}).")
        elif antes[k]["estado"] != f["estado"]:
            out.append(f"**{f['nome']}** mudou: {_ESTADO[antes[k]['estado']]} → **{_ESTADO[f['estado']]}**.")
    for k, f in antes.items():
        if k not in agora:
            out.append(f"{f['nome']} (de {f['detectado_em']}) saiu da janela analisada.")
    if anterior.get("estrutura") != atual["estrutura"]:
        out.append(f"Estrutura: “{anterior.get('estrutura', '—')}” → **“{atual['estrutura']}”**.")
    return out or ["Nada mudou desde a última análise."]


def gerar(ticker: str, periodo: str, res: dict, anterior: dict | None, quando: datetime,
          descricao: str) -> tuple[str, dict, str]:
    """-> (markdown, assinatura para a próxima comparação, linha de resumo)."""
    ass = assinatura(res)
    rot = ROTULO_PERIODO[periodo]
    L = [f"# Análise gráfica agendada — {ticker} — {rot}",
         f"_{quando:%d/%m/%Y %H:%M} (Brasília) · {descricao} · Análise Gráfica. Leitura estatística, não recomendação._", "",
         "## Situação"]
    if not res.get("disponivel"):
        L.append(f"- Análise indisponível: {res.get('motivo', 'sem dados')}.")
        return "\n".join(L) + "\n", ass, f"{ticker} {periodo}: indisponível"
    L.append(f"- **Estrutura:** {res['estrutura']['veredito']}.")
    cal = res.get("calibracao") or {}
    L.append(f"- **Calibração:** {res.get('universo', '')}, escala {_ESCALA.get(res.get('escala', ''), res.get('escala', ''))}; taxa-base de subir primeiro "
             f"{_pct(cal.get('taxa_base_sobe'))} ({cal.get('n_base') or '—'} barras comuns).")
    if not res["figuras"]:
        L.append("- **Figuras:** nenhuma figura clássica reconhecida agora.")
    for f in res["figuras"]:
        e = f["estatistica"]
        L += ["", f"### {f['nome']} — {_ESTADO[f['status']['estado']]}",
              f"- Reconhecida em {f['detectado_em']} · leitura clássica: {_VIES[f['vies_classico']]}."]
        if e.get("disponivel"):
            q = f"{e.get('q_valor', 1):.3f}".replace(".", ",")
            L.append(f"- **No histórico:** subiu primeiro {_pct(e.get('p_sobe'))} / desceu {_pct(e.get('p_desce'))} "
                     f"(taxa-base {_pct(e.get('taxa_base_sobe'))}, n={e.get('n')}, q={q}) → "
                     f"**{'vantagem estatística' if e.get('vantagem') else 'sem vantagem estatística'}**.")
        else:
            L.append(f"- {e.get('texto', '')}")
        L += [f"  {k + 1}. {c}" for k, c in enumerate(f["construcao"])]

    # sessão 35: a figura GRANDE que atravessa o período (inclusive a que começou antes dele), em retrospecto
    ctx = res.get("contexto") or {}
    if ctx.get("disponivel"):
        L += ["", "## Contexto do período (escala maior)"]
        if not ctx.get("figuras"):
            L.append(f"- Nenhuma figura grande atravessa o período desde {ctx.get('inicio_periodo', '—')}.")
        for f in ctx.get("figuras") or []:
            L.append(f"- **{f['nome']}** ({_ESTADO[f['status']['estado']]}, leitura clássica {_VIES[f['vies_classico']]}): "
                     + " ".join(f["resumo"]))
        L.append(f"- _{ctx.get('nota', '')}_")

    L += ["", "## O que mudou desde a última análise"] + [f"- {m}" for m in _mudancas(ass, anterior)]

    L += ["", "## O que observar (próximos passos)"]
    observar = []
    for f in res["figuras"]:
        st = f["status"]
        if st["estado"] == "em_formacao":
            observar.append(f"{f['nome']}: rompimento para cima com fechamento acima de {_br(st.get('nivel_cima'))}; "
                            f"para baixo, abaixo de {_br(st.get('nivel_baixo'))}.")
        elif f.get("alvo_classico"):
            alvo = f["alvo_classico"]["cima" if st["estado"] == "rompido_cima" else "baixo"]
            observar.append(f"{f['nome']} já rompeu: alvo clássico em {_br(alvo)} (referência dos livros, não validada).")
    observar.append("A próxima análise deste agendamento vai comparar com esta e listar o que mudou.")
    L += [f"- {o}" for o in observar]
    linha = (f"{ticker} {periodo}: " + (", ".join(f"{f['nome']} ({_ESTADO[f['status']['estado']]})" for f in res["figuras"])
                                         or "sem figura") + f"; {res['estrutura']['veredito'].split(':')[0].lower()}")
    return "\n".join(L) + "\n", ass, linha
