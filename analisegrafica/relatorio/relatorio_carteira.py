"""Relatório de condições da carteira em Markdown (para baixar e para o bilhete da Agenda).

Mesmo formato dos bilhetes da análise agendada: Situação / O que mudou / O que observar — e nunca "compre/venda".
"""
from __future__ import annotations

from .fmt import num, pct

NOME_JANELA = {"dia": "ontem", "semana": "a semana passada", "mes": "o mês passado"}
VEREDITO = {"diferente": "diferente de um dia qualquer", "igual": "igual a um dia qualquer", "poucos": "poucos casos"}


def _p(x, casas=1, sinal=True) -> str:
    return "—" if x is None else pct(x, casas, sinal)


def _estudo(e: dict) -> str:
    if not e.get("n"):
        return f"{e['horizonte']} pregões: nenhuma vez no histórico"
    return (f"{e['horizonte']} pregões: subiu em {_p(e['p_sobe'], 0, False)} de {e['n']} entradas sem sobreposição "
            f"(dia qualquer: {_p(e['base_p_sobe'], 0, False)}); queda mediana no caminho {_p(e['queda_mediana'])} "
            f"(dia qualquer: {_p(e['base_queda_mediana'])}) — **{VEREDITO.get(e.get('veredito'), '?')}**: {e.get('motivo', '')}")


def markdown(r: dict) -> str:
    c = r["carteira"]
    linhas = [f"# Relatório de condições — {c['nome']}", "",
              f"*Gerado em {r['gerado_em'][:16].replace('T', ' ')} (UTC) · o que mudou desde {NOME_JANELA[r['comparar']]} · "
              "descreve condições e o que aconteceu depois delas no passado — não é recomendação de investimento.*", "",
              "## Situação", "", "| Ativo | Preço | Variação no período | Condições de hoje |", "|---|---|---|---|"]
    for a in r["ativos"]:
        if a.get("erro"):
            linhas.append(f"| {a['ticker']} | — | — | sem dado: {a['erro']} |")
            continue
        hoje = [f"{x['nome']} (há {x['ha_pregoes']} pregões)" for x in a["condicoes"] if x["hoje"]]
        linhas.append(f"| {a['ticker']} | {num(a['preco'], 2)} | {_p(a.get('variacao_desde'))} | {'; '.join(hoje) or 'nenhuma'} |")
    linhas += ["", "## O que mudou", ""]
    if r["mudancas"]:
        linhas += [f"- **{m['ticker']}** {'entrou em' if m['mudou'] == 'entrou' else 'saiu de'}: {m['condicao']}" for m in r["mudancas"]]
    else:
        linhas.append(f"- Nenhuma condição mudou desde {NOME_JANELA[r['comparar']]}.")
    linhas += ["", "## O que observar", "",
               f"O que aconteceu depois das entradas anteriores em cada condição, no próprio ativo, contra um dia qualquer "
               f"({r['testes']} testes no relatório, corrigidos por Benjamini-Hochberg).", ""]
    for a in r["ativos"]:
        for x in a.get("condicoes") or []:
            if x.get("estudo"):
                estado = f"vale há {x['ha_pregoes']} pregões" if x["hoje"] else "deixou de valer"
                linhas.append(f"- **{a['ticker']} — {x['nome']}** ({estado}; {x['leitura']})")
                linhas += [f"  - {_estudo(e)}" for e in x["estudo"]]
    if not any(x.get("estudo") for a in r["ativos"] for x in a.get("condicoes") or []):
        linhas.append("- Nenhuma condição vale hoje nem mudou.")
    rk = r.get("risco")
    if rk:
        linhas += ["", "## Risco da carteira (pesos iguais, último ano)", "",
                   f"- Retorno {_p(rk['retorno'])} · volatilidade anual {_p(rk['vol_anual'], 0, False)} · "
                   f"queda máxima {_p(rk['queda_maxima'])} · hoje {_p(rk['queda_atual'])} abaixo do pico"]
        if "apostas_efetivas" in rk:
            linhas.append(f"- {rk['n_ativos']} ativos valem por **{rk['apostas_efetivas']:.1f} apostas independentes** "
                          f"(correlação média {rk['correlacao_media']:.2f})")
            linhas += [f"- {p['a']} e {p['b']} andam quase juntos (correlação {p['correlacao']:.2f})" for p in rk["pares_altos"][:5]]
    eventos = [(a["ticker"], e) for a in r["ativos"] for e in a.get("eventos") or []]
    if eventos or r.get("eventos_mercado"):
        linhas += ["", "## Eventos nos próximos 7 dias", ""]
        linhas += [f"- {t}: {e['titulo']} em {e['data_br']}" for t, e in eventos]
        linhas += [f"- Mercado: {e['titulo']} em {e['data_br']}" for e in r.get("eventos_mercado") or []]
    return "\n".join(linhas) + "\n"
