"""Gera a "leitura" em português a partir dos números (sem recomendação de
compra/venda: descreve o que os dados mostram e o que confirmaria/invalidaria)."""
from __future__ import annotations

import math

import pandas as pd

from . import fmt


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def gerar(R: dict) -> list[dict]:
    d, n = R["d"], R["niveis"]
    moeda = R["info"].get("moeda", "BRL" if R["b3"] else "USD")
    h = R["cfg"]["geral"]["horizonte_dias"]
    k_atr = R["cfg"]["geral"]["atr_reversao"]
    itens: list[dict] = []
    alta = n["direcao"] == 1
    lado_tend = "ALTA" if alta else "BAIXA"

    # 1. tendência
    ext = n["extensao_atr"]
    esticado = " — esticado" if abs(ext) >= 2 else ""
    itens.append({
        "titulo": "Tendência",
        "nivel": "info",
        "texto": f"Tendência de {lado_tend} há {n['dias_tendencia']} pregões (inclinação da média de 20). "
                 f"Preço a {fmt.num(ext, 1)} ATR da média de 20{esticado}. IFR(14) {fmt.num(n['ifr'], 0)}, MFI(14) {fmt.num(n['mfi'], 0)}.",
    })

    # 2. fluxo
    f5, f20 = n["fluxo_5d"], n["fluxo_20d"]
    a_favor = (f5 > 0) == alta
    itens.append({
        "titulo": "Fluxo de dinheiro (BVC)",
        "nivel": "info" if a_favor else "atencao",
        "texto": f"Saldo líquido estimado de 5 pregões: {fmt.num(f5 * 100, 0)}% de um dia médio de volume "
                 f"({'comprador' if f5 > 0 else 'vendedor'}); 20 pregões: {fmt.num(f20 * 100, 0)}%. CMF(20) {fmt.num(n['cmf'], 2)}. "
                 + ("O fluxo está A FAVOR da tendência." if a_favor else "O fluxo recente está CONTRA a tendência — força se esgotando."),
    })

    # 3. sinais de exaustão ativos
    ts = R.get("tabela_sinais")
    if ts is not None and len(ts):
        ativos = ts[ts["ativo_5d"]]
        if len(ativos):
            partes = []
            for _, r in ativos.iterrows():
                if r.get("u_ocorrencias", 0) and r["u_ocorrencias"] >= 20:
                    signif = "acima da taxa-base" if r["u_p_valor"] < 0.05 else "NÃO significativamente diferente da taxa-base"
                    partes.append(f"{r['sinal']} — no universo reverteu {fmt.pct(r['u_taxa'])} das vezes "
                                  f"(IC95 {fmt.pct(r['u_ic95_min'])}–{fmt.pct(r['u_ic95_max'])}, n={r['u_ocorrencias']}; {signif})")
                elif r["ocorrencias"] >= 5:
                    partes.append(f"{r['sinal']} (neste papel: {fmt.pct(r['taxa'])} reverteram, IC95 {fmt.pct(r['ic95_min'])}–{fmt.pct(r['ic95_max'])}, n={r['ocorrencias']})")
                else:
                    partes.append(f"{r['sinal']} (poucos casos no histórico, n={r['ocorrencias']})")
            itens.append({
                "titulo": f"Sinais de exaustão ativos ({len(ativos)}/5)",
                "nivel": "alerta" if len(ativos) >= 2 else "atencao",
                "texto": "; ".join(partes) + f". Taxa-base de reversão do papel: {fmt.pct(ts['taxa_base'].iloc[0])}.",
            })
        else:
            itens.append({"titulo": "Sinais de exaustão", "nivel": "info", "texto": "Nenhum sinal de exaustão nos últimos 5 pregões."})

    # 4. probabilidade
    m = R.get("modelo", {})
    if m.get("disponivel"):
        auc = m["auc"]
        if m["tem_vantagem"]:
            txt = (f"P(reversão de ≥{fmt.num(k_atr, 1)} ATR contra a tendência em {h} pregões) = {fmt.pct(m['prob_hoje'])} "
                   f"(taxa-base {fmt.pct(m['taxa_base'])}). Modelo treinado em {m['n_papeis']} papéis; validação fora da amostra: "
                   f"AUC {fmt.num(auc, 2)}, Brier {fmt.pct(m['melhora_brier'], 1, sinal=True)} vs. taxa-base.")
        else:
            txt = (f"Sem vantagem estatística: o modelo treinado em {m['n_papeis']} papéis ({fmt.num(m['n_treino'], 0)} pregões) teve "
                   f"AUC {fmt.num(auc, 2)} fora da amostra (0,50 = moeda). Use a TAXA-BASE: {fmt.pct(m['taxa_base'])} de chance de "
                   f"reversão de ≥{fmt.num(k_atr, 1)} ATR em {h} pregões. (Leitura do modelo hoje: {fmt.pct(m['prob_hoje'])}, não confiável.)")
        a = R.get("analogos", {})
        if a.get("disponivel"):
            txt += (f" Análogos: nas {a['k']} situações passadas mais parecidas, {a['reverteram']} reverteram "
                    f"({fmt.pct(a['prob'])}, IC95 {fmt.pct(a['ic95_min'])}–{fmt.pct(a['ic95_max'])}).")
        nivel = "alerta" if m["tem_vantagem"] and m["prob_hoje"] >= max(0.5, 1.5 * m["taxa_base"]) else "info"
        itens.append({"titulo": "Probabilidade de reversão", "nivel": nivel, "texto": txt})

    # 4b. movimento forte (qualquer direção) — onde o fluxo teve vantagem
    mm = R.get("modelo_mov", {})
    if mm.get("disponivel"):
        k_mov = R["cfg"]["geral"]["atr_movimento"]
        if mm["tem_vantagem"]:
            rel = mm["prob_hoje"] / mm["taxa_base"] if mm["taxa_base"] else float("nan")
            txt = (f"P(movimento de ≥{fmt.num(k_mov, 1)} ATR em {h} pregões, para cima OU para baixo) = {fmt.pct(mm['prob_hoje'])} "
                   f"(taxa-base {fmt.pct(mm['taxa_base'])}; {fmt.num(rel, 2)}× a base). Vantagem PEQUENA mas validada: "
                   f"AUC {fmt.num(mm['auc'], 2)} fora da amostra em {mm['n_papeis']} papéis, vinda sobretudo da volatilidade de preço "
                   f"(o fluxo acrescenta pouco). Não diz a direção — diz se vem movimento grande.")
            nivel = "atencao" if rel >= 1.3 else "info"
        else:
            txt = (f"Sem vantagem estatística para movimento forte (AUC {fmt.num(mm['auc'], 2)}); "
                   f"taxa-base {fmt.pct(mm['taxa_base'])} de mover ≥{fmt.num(k_mov, 1)} ATR em {h} pregões.")
            nivel = "info"
        itens.append({"titulo": "Chance de movimento forte", "nivel": nivel, "texto": txt})

    # 5. regime e tempo
    rg = R.get("regime", {})
    if rg.get("disponivel"):
        txt = (f"Fase atual (HMM): “{rg['rotulo_atual']}” com {fmt.pct(rg['prob_estado'])} de probabilidade, há {rg['dias_na_fase']} pregões "
               f"(desde {fmt.data(rg['inicio_fase'])}; mediana histórica dessa fase: {fmt.num(rg['duracao_mediana_hist'], 0)} pregões). "
               f"P(mudar de fase em 5 pregões): {fmt.pct(rg['p_mudar_5d_markov'])} pela matriz de Markov, "
               f"{fmt.pct(rg['p_mudar_5d_km'])} pela curva de sobrevivência (Kaplan-Meier).")
        mu = R.get("mudancas", {})
        if mu.get("disponivel"):
            txt += f" Último ponto de mudança estrutural em preço+fluxo: {fmt.data(mu['inicio_movimento_atual'])} ({mu['pregoes_desde']} pregões atrás)."
        itens.append({"titulo": "Regime e tempo do movimento", "nivel": "info", "texto": txt})

    # 6. grande capital intraday
    ep = R.get("episodios")
    if ep is not None and len(ep):
        compra = ep.loc[ep["lado"] == "compra", "financeiro"].sum()
        venda = ep.loc[ep["lado"] == "venda", "financeiro"].sum()
        u = ep.iloc[0]
        dias = R["intra"]["dia"].nunique()
        txt = (f"Em {dias} pregões de barras de {R['intervalo_intra']}: {len(ep)} episódios de grande capital — "
               f"lado comprador {fmt.dinheiro(compra, moeda)}, vendedor {fmt.dinheiro(venda, moeda)}. "
               f"Mais recente: {fmt.data(u['inicio'], True)}–{pd.Timestamp(u['fim']).strftime('%H:%M')} ({fmt.num(u['duracao_min'], 0)} min, {u['janela']}), "
               f"{u['tipo_dominante']}, {fmt.dinheiro(u['financeiro'], moeda)}, P(compra) {fmt.pct(u['p_compra'])}.")
        pf = R.get("perfil")
        if pf is not None and len(pf):
            ext_ = pf.loc[pf["delta_medio_dia"].abs().idxmax()]
            txt += f" Horário com maior desequilíbrio médio: {ext_['faixa']} ({'comprador' if ext_['delta_medio_dia'] > 0 else 'vendedor'})."
        nivel = "atencao" if (venda > compra) == alta else "info"
        itens.append({"titulo": "Operações de grande capital (intraday)", "nivel": nivel, "texto": txt})

    # 7. VPIN
    if _ok(n.get("vpin_pct")):
        vp = n["vpin_pct"]
        itens.append({
            "titulo": "VPIN (fluxo informado)",
            "nivel": "alerta" if vp >= 0.9 else "atencao" if vp >= 0.75 else "info",
            "texto": f"VPIN no percentil {fmt.pct(vp)} do próprio histórico (barras de 60 min). "
                     + ("Nível alto: liquidez sendo consumida por fluxo direcional — historicamente antecede volatilidade/viradas." if vp >= 0.9 else "Nível normal."),
        })

    # 8. insiders
    ir = R.get("insiders_resumo", {})
    if ir.get("disponivel"):
        txt = (f"Últimos {ir['janela_dias']} dias: {ir['n_compras']} compras ({fmt.dinheiro(ir['valor_compras'], moeda)}) e "
               f"{ir['n_vendas']} vendas ({fmt.dinheiro(ir['valor_vendas'], moeda)}) a mercado; saldo {fmt.dinheiro(ir['saldo'], moeda, True)}.")
        if R["b3"]:
            txt += f" Fonte: CVM (mensal; último mês entregue {fmt.data(ir.get('ultimo_mes_entregue'))})."
        itens.append({"titulo": "Insiders" + (" (CVM)" if R["b3"] else " (SEC Form 4)"), "nivel": "info", "texto": txt})

    # 9. opções
    op = R.get("opcoes") or {}
    if op.get("disponivel"):
        itens.append({
            "titulo": "Opções (fluxo incomum)",
            "nivel": "info",
            "texto": f"Pregão {op['pregao']}: put/call (volume) {fmt.num(op['put_call_volume'], 2)}, put/call (prêmio) {fmt.num(op['put_call_premio'], 2)}. "
                     f"Viés direcional do prêmio {fmt.pct(op['vies'], 0, True)} (positivo = altista). {op['n_incomuns']} contratos com volume > contratos em aberto "
                     f"({fmt.dinheiro(op['premio_incomum'], moeda)} em prêmio).",
        })

    # 10. notícias
    nr = R.get("noticias_resumo", {})
    if nr.get("disponivel"):
        fsn = R.get("fluxo_sem_noticia")
        sem = int((~fsn["com_noticia"]).sum()) if fsn is not None and len(fsn) else 0
        itens.append({
            "titulo": "Notícias interferem?",
            "nivel": "info",
            "texto": f"{nr['n']} manchetes em {nr['pregoes']} pregões. Por pregão: {nr['interferiu']} com interferência estatisticamente "
                     f"significativa no preço/volume, {nr['fraca']} fraca, {nr['nao']} sem interferência. "
                     f"Pregões com reação CONTRÁRIA ao tom das notícias: {nr['reacoes_contrarias']} (notícia boa e preço caindo = já precificado ou "
                     f"saída usando a notícia como liquidez). Dias de volume extremo SEM notícia por perto: {sem}"
                     + (" — compatível com posicionamento informado." if sem else "."),
        })

    # 11. níveis que confirmam / invalidam
    if alta:
        conf = (f"Confirmação de virada para baixo: fechamento abaixo da VWAP20 ({fmt.num(n['vwap20'])}) e da MM20 ({fmt.num(n['mm20'])}) "
                f"com saldo de fluxo 5d negativo. Invalidação da exaustão: nova máxima acima de {fmt.num(n['max20'])} com fluxo comprador.")
    else:
        conf = (f"Confirmação de virada para cima: fechamento acima da VWAP20 ({fmt.num(n['vwap20'])}) e da MM20 ({fmt.num(n['mm20'])}) "
                f"com saldo de fluxo 5d positivo. Invalidação da exaustão: nova mínima abaixo de {fmt.num(n['min20'])} com fluxo vendedor.")
    itens.append({"titulo": "O que confirmaria / invalidaria", "nivel": "info", "texto": conf + f" ATR(14) = {fmt.num(n['atr'])} ({fmt.num(n['atr_pct'], 1)}%)."})
    return itens
