"""Relatório HTML autocontido (abre offline): painéis, leitura, gráficos
interativos (Plotly) e tabelas. Tema claro/escuro selecionado (não invertido)."""
from __future__ import annotations

import html as _h
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs
from plotly.subplots import make_subplots

from . import fmt
from .tema import CLARO as C, FONTE, MAPA_ESCURO, SIMBOLO_SINAL, SIMBOLO_TIPO
from ..analise.exaustao import NOMES

E = _h.escape


# ======================================================================= util
def _eixos(fig: go.Figure) -> None:
    fig.update_xaxes(showgrid=False, linecolor=C["axis"], tickfont=dict(color=C["muted"]), zeroline=False, showline=True)
    fig.update_yaxes(gridcolor=C["grid"], gridwidth=1, linecolor=C["axis"], tickfont=dict(color=C["muted"]),
                     zerolinecolor=C["axis"], showline=False, title_font=dict(color=C["ink2"], size=11))
    fig.update_layout(
        font=dict(family=FONTE, size=12, color=C["ink2"]),
        paper_bgcolor=C["surface"], plot_bgcolor=C["surface"],
        margin=dict(l=64, r=20, t=40, b=40),
        # legenda ABAIXO do gráfico: no topo ela cobria o título do 1º painel
        legend=dict(orientation="h", y=-0.06, yanchor="top", x=0, font=dict(color=C["ink2"], size=11), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor=C["surface"], bordercolor=C["axis"], font=dict(color=C["ink"], family=FONTE)),
        bargap=0.15,
    )
    for a in fig.layout.annotations or []:
        a.font = dict(color=C["ink2"], size=12, family=FONTE)
        a.xanchor, a.x = "left", 0


def _quebras(intr: pd.DataFrame) -> list:
    if intr is None or intr.empty:
        return [dict(bounds=["sat", "mon"])]
    h = intr.index.hour + intr.index.minute / 60
    abre, fecha = float(h.min()), float(h.max()) + 0.25
    return [dict(bounds=["sat", "mon"]), dict(bounds=[fecha, abre], pattern="hour")]


def _tabela(df: pd.DataFrame | None, cols: list[tuple], max_linhas: int = 40, vazio: str = "Sem dados.") -> str:
    if df is None or len(df) == 0:
        return f'<p class="muted">{E(vazio)}</p>'
    cab = "".join(f"<th>{E(t)}</th>" for _, t, _ in cols)
    linhas = []
    for _, r in df.head(max_linhas).iterrows():
        cel = []
        for c, _, f in cols:
            v = r.get(c, None) if c != "__index__" else r.name
            try:
                txt = f(v) if f else ("—" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v))
            except Exception:
                txt = str(v)
            num = isinstance(v, (int, float, np.number)) and not isinstance(v, bool)
            cel.append(f'<td class="{"n" if num else ""}">{txt if txt.startswith("<a ") else E(txt)}</td>')
        linhas.append("<tr>" + "".join(cel) + "</tr>")
    return f'<div class="tw"><table><thead><tr>{cab}</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>'


def _visao_tabela(titulo: str, conteudo: str) -> str:
    return f'<details class="tv"><summary>{E(titulo)}</summary>{conteudo}</details>'


class _Figuras:
    def __init__(self):
        self.lista: list[tuple[str, str]] = []

    def add(self, fig: go.Figure, altura: int) -> str:
        fid = f"fig{len(self.lista)}"
        fig.update_layout(height=altura)
        self.lista.append((fid, fig.to_json()))
        return f'<div class="fig" id="{fid}" style="height:{altura}px"></div>'


# ===================================================================== gráficos
def _cor_lado(lados):
    return [C["compra"] if l == "compra" else C["venda"] if l == "venda" else C["muted"] for l in lados]


def fig_diario(R: dict, pregões: int = 252) -> tuple[go.Figure, int]:
    d = R["d"].iloc[-pregões:]
    s = R["sinais"].reindex(d.index)
    tem_vpin = d["vpin_pct"].notna().sum() > 20
    rg = R.get("regime", {})
    linhas = ["Preço, média de 20 e VWAP de 20 pregões", "Fluxo líquido estimado do dia (BVC, em dinheiro)",
              "Delta acumulado (ações compradas − vendidas)", "Chaikin Money Flow (20)"]
    alturas = [0.40, 0.14, 0.13, 0.11]
    if tem_vpin:
        linhas.append("VPIN — percentil do próprio histórico (fluxo informado)")
        alturas.append(0.11)
    if rg.get("disponivel"):
        linhas.append("Fase de mercado (HMM)")
        alturas.append(0.05)
    fig = make_subplots(rows=len(linhas), cols=1, shared_xaxes=True, vertical_spacing=0.035,
                        row_heights=alturas, subplot_titles=linhas)
    x = d.index
    fig.add_trace(go.Candlestick(x=x, open=d["open"], high=d["high"], low=d["low"], close=d["close"], name="Preço",
                                 increasing=dict(line=dict(color=C["compra"], width=1), fillcolor=C["compra"]),
                                 decreasing=dict(line=dict(color=C["venda"], width=1), fillcolor=C["venda"]),
                                 showlegend=False), 1, 1)
    fig.add_trace(go.Scatter(x=x, y=d["mm20"], name="Média 20", line=dict(color=C["muted"], width=1.5),
                             hovertemplate="MM20 %{y:.2f}<extra></extra>"), 1, 1)
    fig.add_trace(go.Scatter(x=x, y=d["vwap20"], name="VWAP 20", line=dict(color=C["s2"], width=2),
                             hovertemplate="VWAP20 %{y:.2f}<extra></extra>"), 1, 1)
    # sinais de exaustão: forma = tipo, cor = para onde aponta (vermelho = risco de queda)
    pares = {
        "Divergência preço × fluxo": ("div_baixista", "div_altista"),
        "Absorção (esforço sem resultado)": ("absorcao_topo", "absorcao_fundo"),
        "Clímax de volume": ("climax_compra", "climax_venda"),
        "Movimento sem fluxo": ("alta_sem_fluxo", "baixa_sem_fluxo"),
        "VPIN alto (fluxo informado)": ("vpin_alto", None),
    }
    for nome, (cb, ca) in pares.items():
        xs, ys, cores, txt = [], [], [], []
        for col, topo in ((cb, True), (ca, False)):
            if col is None or col not in s:
                continue
            idx = s.index[s[col].fillna(False).astype(bool)]
            for i in idx:
                xs.append(i)
                ys.append(d.at[i, "high"] + 0.35 * d.at[i, "atr"] if topo else d.at[i, "low"] - 0.35 * d.at[i, "atr"])
                if col == "vpin_alto":
                    cores.append(C["muted"])
                    txt.append("VPIN alto")
                else:
                    cores.append(C["venda"] if topo else C["compra"])
                    txt.append("exaustão da ALTA (risco de queda)" if topo else "exaustão da BAIXA (risco de alta)")
        if xs:
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=nome, text=txt,
                                     marker=dict(symbol=SIMBOLO_SINAL[nome], size=10, color=cores,
                                                 line=dict(color=C["surface"], width=2) if "open" not in SIMBOLO_SINAL[nome] else dict(color=C["muted"], width=2)),
                                     hovertemplate=f"{nome}<br>%{{text}}<extra></extra>"), 1, 1)
    # fluxo diário
    fig.add_trace(go.Bar(x=x, y=d["delta_fin"], name="Fluxo do dia", showlegend=False,
                         marker=dict(color=[C["compra"] if v > 0 else C["venda"] for v in d["delta_fin"]]),
                         hovertemplate="Fluxo líquido %{y:,.0f}<extra></extra>"), 2, 1)
    fig.add_trace(go.Scatter(x=x, y=d["delta_acum"] - d["delta_acum"].iloc[0], name="Delta acumulado", showlegend=False,
                             line=dict(color=C["ink2"], width=2), hovertemplate="Delta acum. %{y:,.0f}<extra></extra>"), 3, 1)
    fig.add_trace(go.Scatter(x=x, y=d["cmf"], name="CMF", showlegend=False, line=dict(color=C["s1"], width=2),
                             hovertemplate="CMF %{y:.2f}<extra></extra>"), 4, 1)
    fig.add_hline(y=0, line=dict(color=C["axis"], width=1), row=4, col=1)
    linha = 5
    if tem_vpin:
        fig.add_trace(go.Scatter(x=x, y=d["vpin_pct"] * 100, name="VPIN (percentil)", showlegend=False,
                                 line=dict(color=C["s3"], width=2), hovertemplate="VPIN percentil %{y:.0f}%<extra></extra>"), linha, 1)
        fig.add_hline(y=90, line=dict(color=C["muted"], width=1, dash="dot"), row=linha, col=1,
                      annotation_text="90% = alto", annotation_font=dict(color=C["muted"], size=10), annotation_position="bottom right")
        fig.update_yaxes(range=[0, 100], row=linha, col=1)
        linha += 1
    if rg.get("disponivel"):
        est = rg["estados"].reindex(x)
        medias = rg["medias"]
        ordem = medias["ret"].sort_values(ascending=False).index.tolist()
        paleta = [C["s1"], C["s3"], C["muted"], C["s2"]] if len(ordem) == 4 else [C["s1"], C["s3"], C["s2"]]
        cor_estado = {e: paleta[i % len(paleta)] for i, e in enumerate(ordem)}
        for e in ordem:
            xs = est.index[est == e]
            if len(xs) == 0:
                continue
            fig.add_trace(go.Bar(x=xs, y=[1] * len(xs), name=medias.loc[e, "rotulo"], marker=dict(color=cor_estado[e], line=dict(width=0)),
                                 hovertemplate=f"{E(medias.loc[e, 'rotulo'])}<extra></extra>", legendgroup="regime",
                                 legendgrouptitle_text="Fase (HMM)"), linha, 1)
        fig.update_yaxes(visible=False, row=linha, col=1)
    fig.update_layout(barmode="overlay", hovermode="x unified", xaxis_rangeslider_visible=False)
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    _eixos(fig)
    fig.update_layout(margin=dict(t=30, b=110), legend=dict(y=-0.035))
    return fig, 1240 if len(linhas) >= 6 else 1100


def fig_intraday(R: dict) -> go.Figure | None:
    intr, g = R.get("intra"), R.get("grandes")
    if intr is None or intr.empty:
        return None
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=intr.index, y=intr["close"], name="Preço", line=dict(color=C["ink2"], width=1.2),
                             hovertemplate="%{x|%d/%m %H:%M}  %{y:.2f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=intr.index, y=intr["vwap_dia"], name="VWAP do dia", line=dict(color=C["s2"], width=1.5),
                             hovertemplate="VWAP %{y:.2f}<extra></extra>"))
    if g is not None and len(g):
        fin_max = g["financeiro"].max()
        moeda = R["info"].get("moeda", "")
        for tipo, sub in g.groupby("tipo"):
            tam = 9 + 20 * np.sqrt(sub["financeiro"] / fin_max)
            txt = [f"{tipo}<br>{fmt.dinheiro(f, moeda)} · P(compra) {fmt.pct(p)}<br>{m:.1f}× o volume típico do horário"
                   for f, p, m in zip(sub["financeiro"], sub["p_compra"], sub["mult_volume"])]
            fig.add_trace(go.Scatter(x=sub.index, y=sub["close"], mode="markers", name=tipo, text=txt,
                                     marker=dict(symbol=SIMBOLO_TIPO.get(tipo, "circle"), size=tam, color=_cor_lado(sub["lado"]),
                                                 line=dict(color=C["surface"], width=2)),
                                     hovertemplate="%{x|%d/%m %H:%M}<br>%{text}<extra></extra>"))
    fig.update_xaxes(rangebreaks=_quebras(intr))
    fig.update_layout(hovermode="closest", title=dict(text=f"Preço intraday ({R['intervalo_intra']}) e operações de grande capital",
                      font=dict(size=12, color=C["ink2"]), x=0, xanchor="left"))
    _eixos(fig)
    fig.update_layout(margin=dict(t=36, b=120), legend=dict(y=-0.12))
    return fig


def fig_perfil(R: dict) -> go.Figure | None:
    p = R.get("perfil")
    if p is None or p.empty:
        return None
    fig = go.Figure(go.Bar(x=p["faixa"], y=p["delta_medio_dia"], name="Fluxo médio",
                           marker=dict(color=[C["compra"] if v > 0 else C["venda"] for v in p["delta_medio_dia"]]),
                           customdata=np.c_[p["pct_financeiro"], p["desequilibrio"] * 100],
                           hovertemplate="%{x}<br>Fluxo líquido médio/dia %{y:,.0f}<br>%{customdata[0]:.1f}% do financeiro"
                                         "<br>Desequilíbrio %{customdata[1]:.1f}%<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=C["axis"], width=1))
    fig.update_layout(title=dict(text="Em que horário o dinheiro grande atua — fluxo líquido médio por faixa de 30 min (barras de 5 min, ~60 pregões)",
                                 font=dict(size=12, color=C["ink2"]), x=0, xanchor="left"), showlegend=False)
    _eixos(fig)
    return fig


def fig_insiders(R: dict) -> go.Figure | None:
    ins = R.get("insiders")
    if ins is None or len(ins) == 0:
        return None
    m = ins[ins["sinal"] != 0].copy()
    if m.empty:
        return None
    m["mes"] = m["data"].dt.to_period("M").dt.to_timestamp()
    s = m.groupby("mes")["valor_assinado"].sum()
    fig = go.Figure(go.Bar(x=s.index, y=s.values, marker=dict(color=[C["compra"] if v > 0 else C["venda"] for v in s.values]),
                           hovertemplate="%{x|%m/%Y}<br>Saldo %{y:,.0f}<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=C["axis"], width=1))
    fig.update_layout(title=dict(text="Insiders — saldo mensal de compras − vendas a mercado", font=dict(size=12, color=C["ink2"]), x=0, xanchor="left"),
                      showlegend=False)
    _eixos(fig)
    return fig


# ======================================================================= página
_CSS = """
:root{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;--grid:#e1e0d9;
--axis:#c3c2b7;--border:rgba(11,11,11,.10);--compra:#2a78d6;--venda:#e34948;--critical:#d03b3b;--warning:#b07a00;--good:#006300}
:root[data-theme=dark]{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;
--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--compra:#3987e5;--venda:#e66767;--critical:#e66767;--warning:#fab219;--good:#0ca30c}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1280px;margin:0 auto;padding:24px}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;margin-bottom:8px}
h1{font-size:24px;margin:0;font-weight:650}h1 small{font-size:14px;color:var(--ink2);font-weight:400;margin-left:8px}
h2{font-size:16px;margin:32px 0 10px;font-weight:650}h3{font-size:14px;margin:18px 0 6px;color:var(--ink2);font-weight:600}
.muted{color:var(--muted)}.sec{color:var(--ink2)}
.preco{font-size:28px;font-weight:600}.var-p{color:var(--good)}.var-n{color:var(--critical)}
.aviso{border:1px solid var(--border);background:var(--surface);border-radius:8px;padding:8px 12px;color:var(--ink2);font-size:12px;margin:8px 0 16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.tile{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:14px 16px}
.tile .rot{font-size:12px;color:var(--ink2)}.tile .val{font-size:26px;font-weight:600;margin:4px 0 2px}.tile .val.txt{font-size:17px;line-height:1.3;margin:8px 0 4px}.tile .sub{font-size:12px;color:var(--muted)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:12px 16px;margin-bottom:12px}
.leitura{list-style:none;padding:0;margin:0}.leitura li{padding:10px 0;border-bottom:1px solid var(--grid);display:grid;grid-template-columns:120px 1fr;gap:12px}
.leitura li:last-child{border-bottom:0}.chip{font-size:12px;font-weight:600;white-space:nowrap}
.chip.alerta{color:var(--critical)}.chip.atencao{color:var(--warning)}.chip.info{color:var(--muted)}
.leitura b{display:block;font-weight:600}
.fig{width:100%}
details.tv{margin:6px 0 4px}details.tv summary{cursor:pointer;color:var(--ink2);font-size:12px}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:12.5px;margin:6px 0}
th{text-align:left;font-weight:600;color:var(--ink2);border-bottom:1px solid var(--axis);padding:6px 8px;white-space:nowrap}
td{padding:5px 8px;border-bottom:1px solid var(--grid);vertical-align:top}td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
a{color:var(--compra)}button{font:inherit;font-size:12px;background:var(--surface);color:var(--ink2);border:1px solid var(--border);border-radius:6px;padding:4px 10px;cursor:pointer}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:900px){.grid2{grid-template-columns:1fr}.leitura li{grid-template-columns:1fr}}
footer{margin:40px 0 20px;color:var(--muted);font-size:12px}
"""

_JS = """
const MAPA = __MAPA__;
const FIGS = __FIGS__;
function escuro(){const t=document.documentElement.dataset.theme;return t==='dark'};
function trocar(j){if(!escuro())return j;const re=new RegExp(Object.keys(MAPA).join('|'),'gi');return j.replace(re,m=>MAPA[m.toLowerCase()]||m)}
function desenhar(){for(const [id,j] of FIGS){const f=JSON.parse(trocar(j));Plotly.react(id,f.data,f.layout,{responsive:true,displaylogo:false,locale:'pt-BR'})}}
function aplicarTema(pref){const sis=matchMedia('(prefers-color-scheme: dark)').matches;
 document.documentElement.dataset.theme=(pref==='auto'?(sis?'dark':'light'):pref);document.getElementById('tema').textContent='Tema: '+({auto:'automático',light:'claro',dark:'escuro'}[pref]);desenhar()}
let pref=localStorage.getItem('analisegrafica-tema')||'auto';
document.getElementById('tema').onclick=()=>{pref={auto:'light',light:'dark',dark:'auto'}[pref];localStorage.setItem('analisegrafica-tema',pref);aplicarTema(pref)};
matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if(pref==='auto')aplicarTema('auto')});
aplicarTema(pref);
"""


def _tile(rot: str, val: str, sub: str = "", chip: str = "") -> str:
    classe = "val txt" if len(val) > 14 else "val"
    return f'<div class="tile"><div class="rot">{E(rot)}</div><div class="{classe}">{E(val)}</div><div class="sub">{chip}{E(sub)}</div></div>'


def _chip(nivel: str) -> str:
    rot = {"alerta": "▲ Alerta", "atencao": "● Atenção", "info": "○ Info"}[nivel]
    return f'<span class="chip {nivel}">{rot}</span>'


def gerar(R: dict, destino: Path) -> Path:
    d, n = R["d"], R["niveis"]
    moeda = R["info"].get("moeda") or ("BRL" if R["b3"] else "USD")
    figs = _Figuras()
    g = R["cfg"]["geral"]
    m, rg, a = R.get("modelo", {}), R.get("regime", {}), R.get("analogos", {})

    # ------------------------------------------------ tiles
    tiles = []
    if m.get("disponivel"):
        if m["tem_vantagem"]:
            tiles.append(_tile(f"P(reversão ≥{fmt.num(g['atr_reversao'], 1)} ATR em {g['horizonte_dias']} pregões)", fmt.pct(m["prob_hoje"]),
                               f"taxa-base {fmt.pct(m['taxa_base'])} · AUC {fmt.num(m['auc'], 2)}"))
        else:
            tiles.append(_tile(f"Chance de reversão ≥{fmt.num(g['atr_reversao'], 1)} ATR em {g['horizonte_dias']} pregões", fmt.pct(m["taxa_base"]),
                               f"taxa-base · modelo sem vantagem (AUC {fmt.num(m['auc'], 2)})"))
    mm = R.get("modelo_mov", {})
    if mm.get("disponivel"):
        k_mov = g["atr_movimento"]
        if mm["tem_vantagem"]:
            tiles.append(_tile(f"Chance de movimento ≥{fmt.num(k_mov, 0)} ATR em {g['horizonte_dias']} preg. (qualquer direção)",
                               fmt.pct(mm["prob_hoje"]), f"taxa-base {fmt.pct(mm['taxa_base'])} · AUC {fmt.num(mm['auc'], 2)} (vantagem pequena)"))
        else:
            tiles.append(_tile(f"Chance de movimento ≥{fmt.num(k_mov, 0)} ATR em {g['horizonte_dias']} preg.", fmt.pct(mm["taxa_base"]),
                               f"taxa-base · sem vantagem (AUC {fmt.num(mm['auc'], 2)})"))
    if a.get("disponivel"):
        tiles.append(_tile("Análogos históricos que reverteram", fmt.pct(a["prob"]),
                           f"{a['reverteram']} de {a['k']} · IC95 {fmt.pct(a['ic95_min'])}–{fmt.pct(a['ic95_max'])}"))
    tiles.append(_tile("Tendência (MM20)", ("Alta" if n["direcao"] == 1 else "Baixa") + f" · {n['dias_tendencia']} preg.",
                       f"{fmt.num(n['extensao_atr'], 1)} ATR da média de 20"))
    tiles.append(_tile("Fluxo líquido 5 pregões", fmt.pct(n["fluxo_5d"], 0, True), f"de um dia médio · 20 preg.: {fmt.pct(n['fluxo_20d'], 0, True)}"))
    tiles.append(_tile("Sinais de exaustão ativos", f"{n['placar']} de 5", "últimos 5 pregões",
                       _chip("alerta") + " " if n["placar"] >= 2 else ""))
    if rg.get("disponivel"):
        tiles.append(_tile("Fase (HMM)", rg["rotulo_atual"].split(" (")[0].split(" — ")[0],
                           f"{rg['dias_na_fase']} preg. · P(mudar em 5) {fmt.pct(rg['p_mudar_5d_km'])}"))
    if pd.notna(n.get("vpin_pct")):
        tiles.append(_tile("VPIN (percentil)", fmt.pct(n["vpin_pct"]), "≥ 90% = fluxo informado alto",
                           _chip("alerta") + " " if n["vpin_pct"] >= 0.9 else ""))

    leitura = "".join(f'<li>{_chip(i["nivel"])}<div><b>{E(i["titulo"])}</b>{E(i["texto"])}</div></li>' for i in R["leitura"])

    # ------------------------------------------------ gráficos
    fd, alt = fig_diario(R)
    bloco_diario = figs.add(fd, alt)
    tab_diario = _tabela(d.iloc[::-1].head(30).reset_index(), [
        ("data", "Data", fmt.data), ("close", "Fech.", fmt.num), ("ret", "Var.", lambda v: fmt.pct(v, 1, True)),
        ("volume", "Volume", lambda v: fmt.num(v, 0)), ("vol_z", "Vol. z", lambda v: fmt.num(v, 1)),
        ("frac_compra", "P(compra)", fmt.pct), ("delta_fin", "Fluxo líquido", lambda v: fmt.dinheiro(v, moeda, True)),
        ("cmf", "CMF", lambda v: fmt.num(v, 2)), ("vpin_pct", "VPIN pct", fmt.pct), ("placar", "Sinais", lambda v: fmt.num(v, 0)),
    ])
    fi = fig_intraday(R)
    bloco_intra = figs.add(fi, 520) if fi else '<p class="muted">Sem dados intraday.</p>'
    fp = fig_perfil(R)
    bloco_perfil = figs.add(fp, 320) if fp else ""
    fins = fig_insiders(R)
    bloco_ins = figs.add(fins, 300) if fins else ""

    ep_cols = [("inicio", "Início", lambda v: fmt.data(v, True)), ("fim", "Fim", lambda v: pd.Timestamp(v).strftime("%H:%M")),
               ("duracao_min", "Duração (min)", lambda v: fmt.num(v, 0)), ("janela", "Momento do pregão", None),
               ("tipo_dominante", "Tipo de operação", None), ("lado", "Lado provável", None), ("p_compra", "P(compra)", fmt.pct),
               ("financeiro", "Financeiro", lambda v: fmt.dinheiro(v, moeda)), ("delta_fin", "Saldo", lambda v: fmt.dinheiro(v, moeda, True)),
               ("mult_volume_max", "× volume típico", lambda v: fmt.num(v, 1)), ("variacao_pct", "Variação", lambda v: fmt.pp(v, 2))]

    # ------------------------------------------------ estatística
    ts = R.get("tabela_sinais")
    tab_sinais = _tabela(ts, [
        ("sinal", "Sinal", None), ("ativo_5d", "Ativo agora?", lambda v: "SIM" if v else "não"),
        ("ocorrencias", "n (papel)", lambda v: fmt.num(v, 0)), ("taxa", "Reverteu (papel)", fmt.pct),
        ("u_ocorrencias", "n (universo)", lambda v: fmt.num(v, 0)), ("u_taxa", "Reverteu (universo)", fmt.pct),
        ("u_ic95_min", "IC95 mín", fmt.pct), ("u_ic95_max", "IC95 máx", fmt.pct), ("u_base", "Taxa-base", fmt.pct),
        ("u_p_valor", "p-valor", lambda v: fmt.num(v, 3)), ("ultima_vez", "Última vez", fmt.data),
    ])
    bloco_modelo = ""
    if m.get("disponivel"):
        bloco_modelo = (
            f'<p>Regressão logística treinada em <b>{m["n_papeis"]} papéis</b> ({fmt.num(m["n_treino"], 0)} pregões rotulados), '
            f'validada em janela deslizante por data com purga de {int(g["horizonte_dias"] * 1.5)} dias. '
            f'AUC fora da amostra <b>{fmt.num(m["auc"], 3)}</b> (0,5 = moeda) · Brier {fmt.num(m["brier"], 4)} vs. taxa-base {fmt.num(m["brier_base"], 4)} '
            f'({fmt.pct(m["melhora_brier"], 1, True)}). '
            + ("<b>Há vantagem estatística.</b>" if m["tem_vantagem"] else "<b>Sem vantagem estatística — a probabilidade útil é a taxa-base.</b>")
            + "</p><div class='grid2'><div><h3>Calibração fora da amostra (quintis)</h3>"
            + _tabela(m["calibracao"], [("prevista", "Prevista", fmt.pct), ("realizada", "Realizada", fmt.pct), ("n", "n", lambda v: fmt.num(v, 0))])
            + "</div><div><h3>O que mais pesa hoje (contribuição ao log-odds)</h3>"
            + _tabela(m["contribuicoes"], [("variavel", "Variável", None), ("valor_hoje", "Valor hoje", lambda v: fmt.num(v, 2)),
                                          ("coef", "Coef.", lambda v: fmt.num(v, 3)), ("contribuicao", "Contribuição", lambda v: fmt.num(v, 3))], 8)
            + "</div></div>"
        )
    if mm.get("disponivel"):
        bloco_modelo += (
            f"<h3>Movimento forte (≥{fmt.num(g['atr_movimento'], 1)} ATR em {g['horizonte_dias']} pregões, qualquer direção)</h3>"
            f"<p>Mesmo método e mesmo universo. AUC fora da amostra <b>{fmt.num(mm['auc'], 3)}</b> · Brier {fmt.num(mm['brier'], 4)} vs. taxa-base "
            f"{fmt.num(mm['brier_base'], 4)} ({fmt.pct(mm['melhora_brier'], 1, True)}). "
            + ("<b>Vantagem pequena, validada.</b> " if mm["tem_vantagem"] else "<b>Sem vantagem estatística.</b> ")
            + "A maior parte da vantagem vem da própria volatilidade de preço (AUC 0,55 sozinha); o fluxo acrescenta pouco "
              "(+0,01 de AUC: melhorou 5 de 5 blocos de tempo com modelo não linear e 3 de 5 com este logístico — sessão 02). "
              "Fluxo ajuda a antecipar MOVIMENTO, não a direção. Rode <code>python -m analisegrafica validar</code> para refazer o teste.</p>"
              "<div class='grid2'><div><h3>Calibração fora da amostra</h3>"
            + _tabela(mm["calibracao"], [("prevista", "Prevista", fmt.pct), ("realizada", "Realizada", fmt.pct), ("n", "n", lambda v: fmt.num(v, 0))])
            + "</div><div><h3>O que mais pesa hoje</h3>"
            + _tabela(mm["contribuicoes"], [("variavel", "Variável", None), ("valor_hoje", "Valor hoje", lambda v: fmt.num(v, 2)),
                                           ("contribuicao", "Contribuição", lambda v: fmt.num(v, 3))], 8)
            + "</div></div>"
        )
    bloco_regime = ""
    if rg.get("disponivel"):
        med = rg["medias"].copy()
        med["dur"] = [1 / (1 - rg["transicao"].iloc[i, i]) for i in range(len(med))]
        bloco_regime = (
            f"<p>Fase atual: <b>{E(rg['rotulo_atual'])}</b> ({fmt.pct(rg['prob_estado'])}) há <b>{rg['dias_na_fase']}</b> pregões, desde {fmt.data(rg['inicio_fase'])}. "
            f"Duração esperada pela matriz de Markov: {fmt.num(rg['duracao_esperada'], 1)} pregões; mediana histórica: {fmt.num(rg['duracao_mediana_hist'], 0)} "
            f"({rg['n_fases_hist']} fases). P(acabar em 5 pregões): Markov {fmt.pct(rg['p_mudar_5d_markov'])} · Kaplan-Meier {fmt.pct(rg['p_mudar_5d_km'])}.</p>"
            + _tabela(med, [("rotulo", "Estado", None), ("ret", "Retorno médio/dia", lambda v: fmt.pp(v, 2)), ("fluxo", "Fluxo 5d médio", lambda v: fmt.pct(v, 0, True)),
                            ("vol", "Volume (z)", lambda v: fmt.num(v, 2)), ("volat", "Volatilidade/dia", lambda v: fmt.pp(v, 2, False)),
                            ("dur", "Duração esperada", lambda v: fmt.num(v, 1))])
        )
        mu = R.get("mudancas", {})
        if mu.get("disponivel"):
            bloco_regime += f"<p class='sec'>Pontos de mudança estrutural (preço+fluxo, ruptures/PELT): {', '.join(fmt.data(x) for x in mu['datas'][-6:]) or '—'}.</p>"

    # ------------------------------------------------ insiders / opções / notícias
    if R["b3"]:
        tab_ins = _tabela(R.get("insiders"), [("data", "Data", fmt.data), ("cargo", "Quem", None), ("tipo", "Tipo de operação", None),
                                               ("categoria", "Categoria", None), ("classe", "Classe", None), ("quantidade", "Qtd.", lambda v: fmt.num(v, 0)),
                                               ("preco", "Preço", fmt.num), ("volume", "Volume", lambda v: fmt.dinheiro(v, moeda)),
                                               ("intermediario", "Intermediário", None)], 30, "Sem movimentações na CVM para este papel.")
    else:
        tab_ins = _tabela(R.get("insiders"), [("data", "Data", fmt.data), ("insider", "Quem", None), ("cargo", "Cargo", None),
                                               ("tipo", "Tipo de operação", None), ("codigo", "Cód.", None), ("acoes", "Ações", lambda v: fmt.num(v, 0)),
                                               ("preco_medio", "Preço", fmt.num), ("valor", "Valor", lambda v: fmt.dinheiro(v, moeda)),
                                               ("propriedade", "Propriedade", None)], 30, "Sem Form 4 recentes.")
    tab_inst = ""
    if R.get("institucionais") is not None and len(R["institucionais"]):
        tab_inst = "<h3>Maiores detentores institucionais (13F) — variação no trimestre</h3>" + _tabela(R["institucionais"], [
            ("detentor", "Detentor", None), ("origem", "Origem", None), ("data_ref", "Data-base", fmt.data), ("pct_capital", "% capital", lambda v: fmt.pct(v, 2)),
            ("acoes", "Ações", lambda v: fmt.num(v, 0)), ("variacao_trimestre", "Variação", lambda v: fmt.pct(v, 1, True))], 20)

    op = R.get("opcoes") or {}
    if op.get("disponivel"):
        bloco_op = (f"<p>Pregão {op['pregao']} · put/call volume <b>{fmt.num(op['put_call_volume'], 2)}</b> · put/call prêmio <b>{fmt.num(op['put_call_premio'], 2)}</b> · "
                    f"viés direcional do prêmio <b>{fmt.pct(op['vies'], 0, True)}</b> · prêmio total {fmt.dinheiro(op['premio_total'], moeda)}</p>"
                    + _tabela(op["incomuns"], [("tipo", "Tipo", None), ("vencimento", "Vencimento", fmt.data), ("strike", "Strike", fmt.num),
                                                ("moneyness", "Fora do dinheiro", lambda v: fmt.pct(v, 1, True)), ("volume", "Volume", lambda v: fmt.num(v, 0)),
                                                ("openInterest", "Em aberto", lambda v: fmt.num(v, 0)), ("vol_oi", "Vol/OI", lambda v: fmt.num(v, 1)),
                                                ("premio", "Prêmio", lambda v: fmt.dinheiro(v, moeda)), ("operacao", "Operação provável", None),
                                                ("impliedVolatility", "Vol. impl.", fmt.pct)], 25, "Nenhum contrato incomum."))
    else:
        bloco_op = f"<p class='muted'>{E(op.get('motivo', 'Sem dados de opções.'))}</p>"
    fin = R.get("finra")
    bloco_finra = ""
    if fin is not None and len(fin):
        bloco_finra = "<h3>Venda a descoberto diária (FINRA)</h3>" + _tabela(fin.iloc[::-1].reset_index(), [
            ("data", "Data", fmt.data), ("vendido", "Vol. vendido", lambda v: fmt.num(v, 0)), ("total", "Vol. total", lambda v: fmt.num(v, 0)),
            ("razao", "% vendido", lambda v: fmt.pct(v, 1)), ("razao_z", "z", lambda v: fmt.num(v, 2))], 15)

    nd = R.get("noticias_dias")
    tab_nd = _tabela(nd.reset_index() if nd is not None and len(nd) else None, [
        ("pregao", "Pregão", fmt.data), ("manchetes", "Manchetes", lambda v: fmt.num(v, 0)), ("sentimento_medio", "Sentimento", lambda v: fmt.num(v, 2)),
        ("ar_dia_pct", "Retorno anormal", lambda v: fmt.pp(v, 2)), ("t_ar", "t", lambda v: fmt.num(v, 2)), ("car_2d_pct", "CAR 2 dias", lambda v: fmt.pp(v, 2)),
        ("volume_z", "Volume z", lambda v: fmt.num(v, 1)), ("veredito", "Interferiu?", None), ("coerencia", "Reação", None), ("principal", "Manchete de maior tom", None)],
        30, "Sem notícias.")
    nt = R.get("noticias")
    tab_nt = _tabela(nt, [("publicada", "Publicada", lambda v: fmt.data(v, True)), ("titulo", "Manchete", None), ("fonte", "Fonte", None),
                          ("sentimento", "Sentimento", lambda v: fmt.num(v, 2)), ("veredito", "Pregão interferiu?", None),
                          ("link", "Link", lambda v: f'<a href="{E(v)}" target="_blank" rel="noopener">abrir</a>' if v else "—")], 60)
    fsn = R.get("fluxo_sem_noticia")
    tab_fsn = _tabela(fsn.reset_index() if fsn is not None and len(fsn) else None, [
        ("data", "Data", fmt.data), ("ret", "Var.", lambda v: fmt.pct(v, 1, True)), ("vol_z", "Volume z", lambda v: fmt.num(v, 1)),
        ("delta_fin", "Fluxo líquido", lambda v: fmt.dinheiro(v, moeda, True)), ("leitura", "Leitura", None)], 20, "Nenhum dia de volume extremo na janela.")

    # ------------------------------------------------ qualidade
    q_partes = []
    for iv, conf in (R.get("qualidade") or {}).items():
        if conf is not None and len(conf):
            q_partes.append(f"<h3>Barras de {iv}: soma intraday ÷ volume oficial</h3>" + _tabela(conf.iloc[::-1], [
                ("dia", "Dia", fmt.data), ("referencia", "Referência", None), ("razao_original", "Razão bruta", lambda v: fmt.num(v, 2)),
                ("razao_limpa", "Razão após limpeza", lambda v: fmt.num(v, 2)), ("barras_suspeitas", "Barras neutralizadas", lambda v: fmt.num(v, 0)),
                ("blocos_confirmados", "Blocos confirmados", lambda v: fmt.num(v, 0)),
                ("dia_reescalado", "Dia reescalado", lambda v: "SIM" if v else "não")], 10))
    ps = R.get("prints_suspeitos")
    if ps is not None and len(ps):
        q_partes.append("<h3>Prints suspeitos (neutralizados)</h3>" + _tabela(ps.reset_index().iloc[::-1], [
            (ps.index.name or "index", "Horário", lambda v: fmt.data(v, True)), ("intervalo", "Barra", None),
            ("volume_informado", "Volume informado", lambda v: fmt.num(v, 0)), ("volume_usado", "Volume usado", lambda v: fmt.num(v, 0))], 30))
    avisos = "".join(f"<li>{E(a_)}</li>" for a_ in R["avisos"]) or "<li>Nenhum.</li>"

    titulo = f"{R['ticker']} — Análise Gráfica"
    variacao_cls = "var-p" if n["variacao_dia"] >= 0 else "var-n"
    corpo = f"""
<main>
<header>
  <div><h1>{E(R['ticker'])}<small>{E(R['info'].get('nome', ''))}</small></h1>
  <div class="sec">Último pregão {fmt.data(n['data'])}{' — <b>PARCIAL, pregão em andamento</b>' if R.get('parcial') else (' (montado do intraday)' if R.get('dias_do_intraday') else '')} · relatório gerado em {R['gerado_em']:%d/%m/%Y %H:%M}</div></div>
  <div style="text-align:right"><div class="preco">{fmt.moeda_simbolo(moeda)} {fmt.num(n['preco'])} <span class="{variacao_cls}" style="font-size:16px">{fmt.pp(n['variacao_dia'], 2)}</span></div>
  <button id="tema">Tema</button></div>
</header>
<div class="aviso">Ferramenta de análise estatística de fluxo — não é recomendação de compra ou venda. Lado comprador/vendedor é <b>estimado</b> (BVC) a partir de barras, não do livro de ofertas.</div>
<section class="tiles">{''.join(tiles)}</section>

<h2>Leitura</h2>
<div class="card"><ul class="leitura">{leitura}</ul></div>

<h2>Fluxo diário, exaustão e fases</h2>
<div class="card">{bloco_diario}
<p class="sec" style="font-size:12px">Marcadores no preço: forma = tipo de sinal; <b>vermelho acima da máxima</b> = exaustão da alta (risco de queda); <b>azul abaixo da mínima</b> = exaustão da baixa; cinza = VPIN alto.</p>
{_visao_tabela('Ver tabela (últimos 30 pregões)', tab_diario)}</div>

<h2>Entradas e saídas de grande capital — quando e de que tipo</h2>
<div class="card">{bloco_intra}
<p class="sec" style="font-size:12px">Forma do marcador = <b>tipo de operação</b> (▲ agressão compradora, ▼ agressão vendedora, ◆ absorção, ■ leilão, ★ bloco confirmado pelo volume oficial, ● bloco neutro); cor = <b>lado provável</b> (azul compra · vermelho venda · cinza indefinido); tamanho = financeiro. Passe o mouse para ver valor, P(compra) e quantas vezes o volume típico daquele horário.</p>
{_visao_tabela('Ver tabela de barras de grande capital', _tabela(R.get('grandes', pd.DataFrame()).iloc[::-1].reset_index() if R.get('grandes') is not None and len(R.get('grandes')) else None, [
    (R['grandes'].index.name or 'Datetime', 'Horário', lambda v: fmt.data(v, True)), ('tipo', 'Tipo', None), ('lado', 'Lado', None), ('p_compra', 'P(compra)', fmt.pct),
    ('financeiro', 'Financeiro', lambda v: fmt.dinheiro(v, moeda)), ('mult_volume', '× típico', lambda v: fmt.num(v, 1)), ('janela', 'Momento', None)], 80))}
<h3>Episódios (barras próximas agrupadas: início, fim e duração)</h3>
{_tabela(R.get('episodios'), ep_cols, 40, 'Nenhum episódio detectado.')}
{bloco_perfil}
{_visao_tabela('Ver tabela do perfil horário', _tabela(R.get('perfil'), [('faixa', 'Faixa', None), ('delta_medio_dia', 'Fluxo médio/dia', lambda v: fmt.dinheiro(v, moeda, True)), ('pct_financeiro', '% do financeiro', lambda v: fmt.pp(v, 1, False)), ('desequilibrio', 'Desequilíbrio', lambda v: fmt.pct(v, 1, True))], 40)) if bloco_perfil else ''}
</div>

<h2>Estatística dos sinais de exaustão</h2>
<div class="card"><p class="sec">Reversão = preço andar ≥ {fmt.num(g['atr_reversao'], 1)} ATR contra a tendência em até {g['horizonte_dias']} pregões. Cada sinal contado uma vez por grupo (5 pregões). IC95 de Wilson; p-valor binomial unilateral contra a taxa-base. Universo: {len(R.get('universo', {}).get('tickers', []))} papéis.</p>
{tab_sinais}
<h3>Divergências preço × fluxo recentes</h3>
{_tabela(R.get('divergencias'), [('confirmada_em', 'Confirmada em', fmt.data), ('tipo', 'Tipo', None), ('pivo_1', 'Pivô 1', fmt.data), ('pivo_2', 'Pivô 2', fmt.data), ('preco_1', 'Preço 1', fmt.num), ('preco_2', 'Preço 2', fmt.num), ('por_cmf', 'Pelo CMF', lambda v: 'sim' if v else 'não'), ('por_delta', 'Pelo delta', lambda v: 'sim' if v else 'não')], 10, 'Nenhuma.')}
</div>

<h2>Probabilidades — reversão e movimento forte (modelos validados)</h2>
<div class="card">{bloco_modelo or '<p class="muted">Modelo indisponível.</p>'}</div>

<h2>Fases e tempo do movimento</h2>
<div class="card">{bloco_regime or '<p class="muted">Indisponível.</p>'}</div>

<h2>Insiders e institucionais</h2>
<div class="card">{bloco_ins}{tab_ins}{tab_inst}</div>

<h2>Derivativos e venda a descoberto</h2>
<div class="card">{bloco_op}{bloco_finra}</div>

<h2>Notícias — interferem ou não?</h2>
<div class="card"><p class="sec">Estudo de evento: retorno anormal = retorno do papel − (α + β × retorno do {'Ibovespa' if R['b3'] else 'S&amp;P 500 (SPY)'}), com α e β estimados em {R['cfg']['noticias']['estimacao_dias']} pregões antes da notícia. Interferiu = |t| ≥ {fmt.num(R['cfg']['noticias']['t_critico'], 2)} ou volume z ≥ 2.</p>
<h3>Por pregão</h3>{tab_nd}
<h3>Dias de volume extremo — com ou sem notícia?</h3>{tab_fsn}
{_visao_tabela('Ver todas as manchetes', tab_nt)}</div>

<h2>Qualidade dos dados</h2>
<div class="card">{''.join(q_partes) or '<p class="muted">Sem verificações.</p>'}<h3>Avisos da execução</h3><ul>{avisos}</ul></div>

<footer>Análise Gráfica · fontes: Yahoo Finance (yfinance), CVM Dados Abertos (VLMO/FCA), SEC Form 4/13F via Yahoo, FINRA Reg SHO, Google Notícias.
Métodos: BVC e VPIN (Easley, López de Prado &amp; O'Hara 2012), Wyckoff (esforço × resultado), HMM (hmmlearn), PELT (ruptures), Kaplan-Meier, estudo de evento (MacKinlay 1997), LeIA/VADER.</footer>
</main>"""

    js = _JS.replace("__MAPA__", json.dumps(MAPA_ESCURO)).replace("__FIGS__", json.dumps(figs.lista))
    pagina = (f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
              f"<title>{E(titulo)}</title><style>{_CSS}</style><script>{get_plotlyjs()}</script></head><body>{corpo}<script>{js}</script></body></html>")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(pagina, encoding="utf-8")
    return destino
