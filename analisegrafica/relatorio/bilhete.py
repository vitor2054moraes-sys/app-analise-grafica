"""Bilhete de pregão: resumo em Markdown deixado a cada análise, no formato
Situação / Passos tomados / Passos a seguir."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import fmt


def gerar(R: dict, destino: Path, relatorio: Path | None = None) -> Path:
    n, g = R["niveis"], R["cfg"]["geral"]
    moeda = R["info"].get("moeda") or ("BRL" if R["b3"] else "USD")
    m, rg = R.get("modelo", {}), R.get("regime", {})
    L: list[str] = []
    L.append(f"# Bilhete de pregão — {R['ticker']} — {fmt.data(n['data'])}")
    L.append(f"_Gerado em {R['gerado_em']:%d/%m/%Y %H:%M} pelo Análise Gráfica. Análise estatística, não recomendação._\n")
    if R.get("parcial"):
        L.append("> ⚠ **Pregão em andamento:** o último candle é PARCIAL. Rode de novo após o fechamento para o bilhete definitivo.\n")

    L.append("## Situação")
    L.append(f"- **Preço:** {fmt.moeda_simbolo(moeda)} {fmt.num(n['preco'])} ({fmt.pp(n['variacao_dia'], 2)} no dia)")
    L.append(f"- **Tendência (MM20):** {'ALTA' if n['direcao'] == 1 else 'BAIXA'} há {n['dias_tendencia']} pregões; "
             f"{fmt.num(n['extensao_atr'], 1)} ATR da média de 20")
    L.append(f"- **Fluxo líquido estimado:** 5 pregões {fmt.pct(n['fluxo_5d'], 0, True)} · 20 pregões {fmt.pct(n['fluxo_20d'], 0, True)} de um dia médio · CMF {fmt.num(n['cmf'], 2)}")
    L.append(f"- **Sinais de exaustão ativos:** {n['placar']} de 5")
    if rg.get("disponivel"):
        L.append(f"- **Fase (HMM):** {rg['rotulo_atual']} há {rg['dias_na_fase']} pregões · P(acabar em 5) {fmt.pct(rg['p_mudar_5d_km'])} (Kaplan-Meier)")
    if m.get("disponivel"):
        if m["tem_vantagem"]:
            L.append(f"- **P(reversão ≥{fmt.num(g['atr_reversao'], 1)} ATR em {g['horizonte_dias']} pregões):** {fmt.pct(m['prob_hoje'])} (base {fmt.pct(m['taxa_base'])}, AUC {fmt.num(m['auc'], 2)})")
        else:
            L.append(f"- **Probabilidade de reversão:** sem vantagem estatística (AUC {fmt.num(m['auc'], 2)}); taxa-base {fmt.pct(m['taxa_base'])}")
    mm = R.get("modelo_mov", {})
    if mm.get("disponivel"):
        if mm["tem_vantagem"]:
            L.append(f"- **P(movimento ≥{fmt.num(g['atr_movimento'], 1)} ATR em {g['horizonte_dias']} pregões, qualquer direção):** "
                     f"{fmt.pct(mm['prob_hoje'])} (base {fmt.pct(mm['taxa_base'])}, AUC {fmt.num(mm['auc'], 2)} — vantagem pequena)")
        else:
            L.append(f"- **Movimento forte:** sem vantagem (AUC {fmt.num(mm['auc'], 2)}); taxa-base {fmt.pct(mm['taxa_base'])}")
    if pd.notna(n.get("vpin_pct")):
        L.append(f"- **VPIN:** percentil {fmt.pct(n['vpin_pct'])}")
    L.append("")
    L.append("### Leitura")
    for i in R["leitura"]:
        marca = {"alerta": "▲", "atencao": "●", "info": "○"}[i["nivel"]]
        L.append(f"- {marca} **{i['titulo']}:** {i['texto']}")
    L.append("")

    ep = R.get("episodios")
    if ep is not None and len(ep):
        L.append("### Últimas operações de grande capital")
        L.append("| Início | Fim | Min | Momento | Tipo | Lado | Financeiro |")
        L.append("|---|---|---:|---|---|---|---:|")
        for _, e in ep.head(10).iterrows():
            L.append(f"| {fmt.data(e['inicio'], True)} | {pd.Timestamp(e['fim']):%H:%M} | {fmt.num(e['duracao_min'], 0)} | {e['janela']} | "
                     f"{e['tipo_dominante']} | {e['lado']} ({fmt.pct(e['p_compra'])}) | {fmt.dinheiro(e['financeiro'], moeda)} |")
        L.append("")

    L.append("## Passos tomados (o que foi calculado)")
    L.append(f"1. Baixados {len(R['d'])} pregões diários e barras intraday ({R['intervalo_intra']} para grandes negócios, 5 min para perfil horário, 60 min para VPIN).")
    q = R.get("prints_suspeitos")
    L.append(f"2. Intraday reconciliado com o volume oficial: {0 if q is None else len(q)} barras com volume impossível neutralizadas.")
    L.append("3. Lado comprador/vendedor estimado barra a barra (BVC); delta, CMF, MFI, OBV e VWAP calculados.")
    L.append("4. Grandes negócios detectados (volume ≥ múltiplo do típico do horário) e agrupados em episódios com início/fim/duração.")
    L.append(f"5. Sinais de exaustão avaliados contra a taxa-base no papel e num universo de {len(R.get('universo', {}).get('tickers', []))} papéis.")
    L.append("6. Fases por HMM e tempo de fase por Kaplan-Meier; mudanças estruturais por PELT.")
    L.append("7. Insiders (" + ("CVM" if R["b3"] else "SEC Form 4 + 13F + opções + FINRA") + ") e notícias (sentimento + estudo de evento).")
    if R["avisos"]:
        L.append("\n**Avisos:** " + " · ".join(R["avisos"]))
    L.append("")

    L.append("## Passos a seguir (o que observar no próximo pregão)")
    alta = n["direcao"] == 1
    if alta:
        L.append(f"- **Confirmação de exaustão da alta:** fechamento abaixo da VWAP20 ({fmt.num(n['vwap20'])}) e da MM20 ({fmt.num(n['mm20'])}) com fluxo 5d negativo.")
        L.append(f"- **Invalidação:** nova máxima acima de {fmt.num(n['max20'])} com fluxo comprador (delta positivo e CMF > 0).")
    else:
        L.append(f"- **Confirmação de exaustão da baixa:** fechamento acima da VWAP20 ({fmt.num(n['vwap20'])}) e da MM20 ({fmt.num(n['mm20'])}) com fluxo 5d positivo.")
        L.append(f"- **Invalidação:** nova mínima abaixo de {fmt.num(n['min20'])} com fluxo vendedor (delta negativo e CMF < 0).")
    L.append(f"- **Volatilidade de referência:** ATR {fmt.num(n['atr'])} ({fmt.num(n['atr_pct'], 1)}%) — movimento de {fmt.num(g['atr_reversao'], 1)} ATR = {fmt.num(n['atr'] * g['atr_reversao'])}.")
    L.append("- Observar se novos episódios de grande capital aparecem na janela de maior desequilíbrio do perfil horário e de que lado.")
    if pd.notna(n.get("vpin_pct")) and n["vpin_pct"] >= 0.75:
        L.append("- VPIN elevado: esperar volatilidade maior; checar se o lado do fluxo confirma a direção.")
    L.append("- Rodar o app de novo após o fechamento: o histórico intraday de 1 min é acumulado a cada execução.")
    if relatorio:
        L.append(f"\nRelatório completo: `{relatorio.name}`")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("\n".join(L) + "\n", encoding="utf-8")
    return destino
