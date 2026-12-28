"""Rotas HTTP. Finas de propósito: validam entrada e delegam a `servicos`.

Cada painel da tela tem sua rota — se uma fonte cair, só aquele painel mostra
erro (o mesmo isolamento por etapa que o pipeline do motor usa).
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ..acesso import alertas as ac_alertas, auditoria, carteira as ac_carteira, rastreadores as ac_rastreadores
from ..relatorio import relatorio_carteira as rel_md
from . import servicos as s
from . import servicos_alertas as sa
from . import servicos_cripto as sc
from . import servicos_liquidez as sl
from . import servicos_macro as sm
from . import servicos_medo as smd
from . import servicos_mundo as smu
from . import servicos_rastreador as sr
from . import servicos_setups as ss
from . import servicos_agenda as sag
from .papeis import papel

Periodo = Literal["10a", "5a", "1a", "6m", "1m", "1s", "1d"]
Periodo13F = Literal["10a", "5a", "1a", "6m"]
Frequencia = Literal["diaria", "semanal", "mensal"]


def exigir_app(x_analise_app: str | None = Header(None)) -> None:
    """Anti-CSRF: rotas que ALTERAM algo exigem um cabeçalho que só o próprio app
    envia. Um site malicioso aberto no navegador não consegue mandar cabeçalho
    personalizado para 127.0.0.1 sem a permissão do CORS (que só libera o app)."""
    if x_analise_app != "1":
        raise HTTPException(403, "pedido sem o cabeçalho do app (X-Analise-App)")


# papel declarado em cada roteador/rota (2ª camada; ver api/papeis.py e acesso/politica.py)
ativos = APIRouter(prefix="/api/ativos/{ticker}", tags=["ativo"], dependencies=[papel("usuario")])
mercado = APIRouter(prefix="/api/mercado", tags=["mercado"], dependencies=[papel("usuario")])
bilhetes = APIRouter(prefix="/api/bilhetes", tags=["bilhetes"], dependencies=[papel("admin")])
agenda = APIRouter(prefix="/api/agenda", tags=["agenda"], dependencies=[papel("admin")])


class AgendamentoEntrada(BaseModel):
    nome: str | None = Field(None, max_length=60)
    ativos: list[str] = Field(min_length=1, max_length=20)
    periodos: list[Periodo] = Field(default=["6m"], min_length=1)
    frequencia: Frequencia
    hora: str = Field("18:30", pattern=r"^\d{2}:\d{2}$")
    dia_semana: int | None = Field(None, ge=0, le=6)
    dia_mes: int | None = Field(None, ge=-1, le=31)
    so_dias_uteis: bool = True
    ativo: bool = True
    email: bool = False      # sessão 20: também enviar por e-mail


class AgendamentoCarteira(BaseModel):
    carteira_id: str = Field(pattern=r"^[0-9a-f]{8,32}$")
    frequencia: Frequencia
    hora: str = Field("18:30", pattern=r"^\d{2}:\d{2}$")
    dia_semana: int | None = Field(None, ge=0, le=6)
    dia_mes: int | None = Field(None, ge=-1, le=31)
    so_dias_uteis: bool = True
    condicoes: list[str] | None = Field(None, max_length=10)
    regras: list[str] = Field(default_factory=list, max_length=3)
    email: bool = False


class AgendamentoParcial(BaseModel):
    nome: str | None = Field(None, max_length=60)
    ativos: list[str] | None = Field(None, min_length=1, max_length=20)
    periodos: list[Periodo] | None = None
    frequencia: Frequencia | None = None
    hora: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    dia_semana: int | None = Field(None, ge=0, le=6)
    dia_mes: int | None = Field(None, ge=-1, le=31)
    so_dias_uteis: bool | None = None
    ativo: bool | None = None
    email: bool | None = None


class PedidoWindows(BaseModel):
    instalar: bool


class PedidoVerificacao(BaseModel):
    alvo: str = Field(min_length=3, max_length=300)


seguranca = APIRouter(prefix="/api/seguranca", tags=["segurança"])


@seguranca.get("/fontes", dependencies=[papel("admin")], summary="Auditoria dos sites que o app consulta (8 ferramentas) + nota do próprio app")
async def seguranca_fontes():
    return await run_in_threadpool(s.seguranca_fontes)


@seguranca.post("/auditar", dependencies=[papel("admin"), Depends(exigir_app)], summary="Refaz a auditoria das fontes")
async def seguranca_auditar():
    return await run_in_threadpool(s.seguranca_reauditar)


@seguranca.post("/verificar", dependencies=[papel("usuario"), Depends(exigir_app)], summary="Verifica um site qualquer (ex.: corretora)")
async def seguranca_verificar(pedido: PedidoVerificacao, request: Request):
    return await run_in_threadpool(s.seguranca_verificar, pedido.alvo, request.state.usuario["id"])


@ativos.get("/resumo", summary="Nome, classe (ação/ETF/cripto), preço e variação")
async def resumo(ticker: str):
    return await run_in_threadpool(s.resumo, ticker)


@ativos.get("/capital", summary="Para onde o capital está indo nos 7 períodos (BVC, grandes negócios, 13F/ETFs)")
async def capital(ticker: str):
    return await run_in_threadpool(s.capital, ticker)


@ativos.get("/risco", summary="Risco × retorno por período e contra referências")
async def risco(ticker: str, drawdown: Periodo = "1a"):
    return await run_in_threadpool(s.risco, ticker, drawdown)


@ativos.get("/medo", summary="Medo × ganância do mercado sobre o ativo (0–100)")
async def medo(ticker: str):
    return await run_in_threadpool(smd.medo, ticker)


@ativos.get("/medo/estudo", summary="O que aconteceu depois das entradas em medo extremo ou ganância extrema (× um dia qualquer)")
async def medo_estudo(ticker: str):
    return await run_in_threadpool(smd.medo_estudo, ticker)


@ativos.get("/eventos", summary="Eventos nos próximos 30 dias, com contagem regressiva")
async def eventos(ticker: str):
    return await run_in_threadpool(s.eventos, ticker)


@ativos.get("/pos-evento", summary="Depois de cada evento dos últimos 30 dias: o que aconteceu e o que interfere")
async def pos_evento(ticker: str):
    return await run_in_threadpool(s.pos_evento, ticker)


@ativos.get("/grafico", summary="Velas, volume e médias para o gráfico")
async def grafico(ticker: str, periodo: Periodo = "6m"):
    return await run_in_threadpool(s.grafico, ticker, periodo)


Intervalo = Literal["1m", "5m", "15m", "60m", "1d", "1wk", "1mo"]


@ativos.get("/grafico/completo", summary="Todo o histórico do tempo gráfico (rolar até o começo, como no TradingView)")
async def grafico_completo(ticker: str, intervalo: Intervalo = "1d"):
    return await run_in_threadpool(s.grafico_completo, ticker, intervalo)


@ativos.get("/comparar", summary="Outro ativo sobre o gráfico e se os RETORNOS andam juntos (não só a tendência)")
async def comparar(ticker: str, com: str = Query(..., min_length=1, max_length=20), intervalo: Intervalo = "1d",
                   periodo: Literal["10a", "5a", "1a", "6m", "1m", "1s", "1d", "tudo"] = "6m"):
    return await run_in_threadpool(s.comparar, ticker, com, intervalo, periodo)


@ativos.get("/padroes", summary="Análise gráfica: figuras, estrutura e probabilidade histórica")
async def padroes(ticker: str, periodo: Periodo = "6m"):
    return await run_in_threadpool(s.padroes, ticker, periodo)


@ativos.get("/contexto", summary="Contexto do período: a figura grande que atravessa o período (inclusive a de antes)")
async def contexto(ticker: str, periodo: Periodo = "1a", limiar: float | None = Query(None, ge=2, le=8)):
    return await run_in_threadpool(s.contexto, ticker, periodo, limiar)


@mercado.get("/radar", summary="Fluxo estimado em setores e classes de ativo, nos 7 períodos")
async def radar():
    return await run_in_threadpool(s.radar_fluxo)


TipoAtivo = Literal["acoes", "criptos", "reits", "etfs", "renda_fixa"]
TipoBusca = Literal["acoes", "criptos", "reits", "etfs", "renda_fixa", "b3", "moedas"]   # sessões 29/30: B3 e câmbio (sem Valor de mercado)


@mercado.get("/valor", summary="Quem ganhou/perdeu valor no período, por grupo, num tipo de ativo (ações por setor, REITs, criptos, ETFs, renda fixa)")
async def valor_mercado(periodo: Literal["1d", "1s", "1m", "6m", "1a", "5a", "10a"] = "1d", tipo: TipoAtivo = "acoes"):
    return await run_in_threadpool(s.valor_mercado, periodo, tipo)


@mercado.get("/valor/outros", summary="Os \"Outros\" de um tipo no Valor de mercado (tudo fora dos maiores), do maior para o menor")
async def valor_mercado_outros(periodo: Literal["1d", "1s", "1m", "6m", "1a", "5a", "10a"] = "1d", tipo: TipoAtivo = "acoes"):
    return await run_in_threadpool(s.valor_mercado_outros, periodo, tipo)


@mercado.get("/macro", summary="Tendência macro: bolsa, juros, curva, crédito, dólar, commodities e cripto — em que tendência "
                               "cada um está nas médias de 21, 56 e 200 (descreve; não prevê)")
async def tendencia_macro():
    return await run_in_threadpool(sm.tendencia_macro)


@mercado.get("/geopolitica", summary="Risco geopolítico: índice GPR (Caldara e Iacoviello), média de 30 dias contra os últimos 10 anos "
                                     "(descreve o noticiário; não prevê)")
async def risco_geopolitico():
    return await run_in_threadpool(smu.risco_geopolitico)


@mercado.get("/inflacao", summary="Inflação em 12 meses (IPCA, IGP-M, CPI) e juro real do Brasil e dos EUA")
async def inflacao_juro_real():
    return await run_in_threadpool(smu.inflacao_juro_real)


@mercado.get("/rastreador/ajuda", summary="Rastreador: fórmulas prontas, perfis (day/swing/position), universos e a linguagem")
async def rastreador_ajuda():
    return sr.ajuda()


@mercado.get("/rastreador", summary="Rastreador: quem passa na fórmula agora e o que aconteceu depois das vezes em que ela "
                                    "começou, contra uma barra qualquer (não é recomendação)")
async def rastreador(request: Request,
                     formula: str = Query(..., min_length=1, max_length=400),
                     universo: Literal["acoes", "criptos", "etfs", "renda_fixa", "carteira"] = "acoes",
                     intervalo: Literal["1h", "4h", "1d", "1sem"] = "1d",
                     carteira: str | None = Query(None, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")):
    return await run_in_threadpool(sr.rastrear, request.state.usuario["id"], universo, intervalo, formula, carteira)


@mercado.get("/sopr", summary="SOPR do Bitcoin (lucro/prejuízo de quem moveu moedas) e o que aconteceu depois")
async def sopr():
    return await run_in_threadpool(s.sopr)


@mercado.get("/cripto-vivo", summary="Cripto ao vivo: grade das moedas (Hyperliquid) — mede e conta, não prevê direção")
async def cripto_vivo_lista():
    return await run_in_threadpool(sc.lista)


@mercado.get("/cripto-vivo/eventos", summary="Paredes retiradas e outros eventos do livro desde `desde` (ms) — alimenta o sino")
async def cripto_vivo_eventos(desde: int = Query(0, ge=0)):
    return await run_in_threadpool(sc.eventos, desde)


@mercado.get("/cripto-vivo/{moeda}/livro-tempo", summary="Livro no tempo: mapa preço × tempo do livro guardado e as "
                                                         "regiões onde as ordens persistiram (mede; não prevê)")
async def cripto_vivo_livro_tempo(moeda: str = Path(..., max_length=12, pattern=r"^[A-Za-z0-9\-]+$"),
                                  periodo: Literal["6h", "24h", "7d", "30d"] = "24h"):
    return await run_in_threadpool(sc.livro_tempo, moeda, periodo)


@mercado.get("/cripto-vivo/{moeda}", summary="Painel de uma moeda: livro em faixas, paredes, vácuos, RSI em 4 tempos, "
                                             "liquidações reais e frequência real de toque")
async def cripto_vivo_painel(moeda: str = Path(..., max_length=12, pattern=r"^[A-Za-z0-9\-]+$")):
    return await run_in_threadpool(sc.painel, moeda)


@mercado.get("/categoria/{tipo}", summary="Os maiores ativos de um tipo (ações, criptos, REITs, ETFs, renda fixa), com cotação")
async def categoria(tipo: TipoBusca):
    return await run_in_threadpool(s.categoria, tipo)


@mercado.get("/busca", summary="Busca de ativos; com `tipo`, só aparecem ativos daquele tipo")
async def busca(q: str = Query(..., min_length=1, max_length=40), tipo: TipoBusca | None = None):
    return await run_in_threadpool(s.busca, q, tipo)


# ------------------------------------------------------------------ carteiras (várias por usuário)
carteira = APIRouter(prefix="/api/carteiras", tags=["carteiras"], dependencies=[papel("usuario")])


class PedidoNomeCarteira(BaseModel):
    nome: str = Field(min_length=1, max_length=60)


class PedidoAtivoCarteira(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)


def _uid(request: Request) -> str:
    return request.state.usuario["id"]


@carteira.get("", summary="As carteiras de quem está logado (nome e códigos de cada uma)")
async def carteiras_listar(request: Request):
    return {"carteiras": await run_in_threadpool(ac_carteira.listar, _uid(request)),
            "max_carteiras": ac_carteira.MAX_CARTEIRAS, "max_ativos": ac_carteira.MAXIMO}


@carteira.post("", dependencies=[Depends(exigir_app)], status_code=201, summary="Cria uma carteira")
async def carteiras_criar(pedido: PedidoNomeCarteira, request: Request):
    return await run_in_threadpool(ac_carteira.criar, _uid(request), pedido.nome)


@carteira.get("/{cid}", summary="Uma carteira com cotação e variação de cada ativo")
async def carteira_ver(cid: str, request: Request):
    return await run_in_threadpool(s.carteira, _uid(request), cid)


@carteira.put("/{cid}", dependencies=[Depends(exigir_app)], summary="Renomeia a carteira")
async def carteira_renomear(cid: str, pedido: PedidoNomeCarteira, request: Request):
    return await run_in_threadpool(ac_carteira.renomear, _uid(request), cid, pedido.nome)


@carteira.delete("/{cid}", dependencies=[Depends(exigir_app)], summary="Apaga a carteira (e a lista de ativos dela)")
async def carteira_apagar(cid: str, request: Request):
    await run_in_threadpool(ac_carteira.apagar, _uid(request), cid)
    await run_in_threadpool(sag.carteira_esquecida, cid)
    return {"ok": True}


def _lista_param(texto: str | None) -> list[str] | None:
    return None if texto is None else [x for x in texto.split(",") if x.strip()]


@carteira.get("/{cid}/relatorio", summary="Relatório de condições da carteira: o que vale hoje, o que mudou e o que aconteceu depois")
async def carteira_relatorio(cid: str, request: Request, comparar: Literal["dia", "semana", "mes"] = "semana",
                             condicoes: str | None = Query(None, max_length=200),
                             regra: list[str] = Query(default_factory=list, max_length=3)):
    return await run_in_threadpool(s.relatorio_carteira, _uid(request), cid, comparar, _lista_param(condicoes), regra)


@carteira.get("/{cid}/relatorio.md", summary="O mesmo relatório em Markdown, para baixar")
async def carteira_relatorio_md(cid: str, request: Request, comparar: Literal["dia", "semana", "mes"] = "semana",
                                condicoes: str | None = Query(None, max_length=200),
                                regra: list[str] = Query(default_factory=list, max_length=3)):
    r = await run_in_threadpool(s.relatorio_carteira, _uid(request), cid, comparar, _lista_param(condicoes), regra)
    nome = f"relatorio_carteira_{r['gerado_em'][:10]}.md"
    return PlainTextResponse(rel_md.markdown(r), media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@carteira.post("/{cid}/ativos", dependencies=[Depends(exigir_app)], summary="Põe um ativo na carteira")
async def carteira_por(cid: str, pedido: PedidoAtivoCarteira, request: Request):
    await run_in_threadpool(ac_carteira.adicionar, _uid(request), cid, pedido.ticker)
    return await run_in_threadpool(s.carteira, _uid(request), cid)


@carteira.delete("/{cid}/ativos/{ticker}", dependencies=[Depends(exigir_app)], summary="Tira um ativo da carteira")
async def carteira_tirar(cid: str, ticker: str, request: Request):
    await run_in_threadpool(ac_carteira.remover, _uid(request), cid, ticker)
    await run_in_threadpool(ac_alertas.ativo_saiu, _uid(request), cid, ticker)   # alertas SÓ desse ativo saem junto
    return await run_in_threadpool(s.carteira, _uid(request), cid)


# ------------------------------------------------------------------ alertas de média móvel (sessão 16)
class PedidoAlertaMedia(BaseModel):
    periodos: list[int] = Field(min_length=1, max_length=ac_alertas.MAX_PERIODOS_POR_PEDIDO)
    tipo: Literal["simples", "exponencial", "regiao", "sr"] = "simples"   # regiao/sr: periodos = janela em meses (3, 6, 12)
    ticker: str | None = Field(default=None, max_length=20)     # vazio = todos os ativos da carteira
    margem: float = Field(default=0.0, ge=0, le=ac_alertas.MARGEM_MAX)


class PedidoAlertaPreco(BaseModel):
    """Sessão 27: "avisar quando o valor do ativo chegar a X" — um ativo da carteira, o alvo e a direção."""
    ticker: str = Field(min_length=1, max_length=20)
    valor: float = Field(gt=0, le=ac_alertas.VALOR_MAX)
    direcao: Literal["sobe", "cai"]
    repetir: bool = False          # toda vez que chegar (no máximo uma por pregão), não só uma vez


class PedidoAlertaMedo(BaseModel):
    """Sessão 36: "alerta no medo extremo ou ganância extrema" — um ativo da carteira (ou todos) e quais extremos."""
    ticker: str | None = Field(default=None, max_length=20)     # vazio = todos os ativos da carteira
    lados: Literal["ambos", "medo", "ganancia"] = "ambos"


class PedidoAlterarAlerta(BaseModel):
    ligado: bool | None = None
    margem: float | None = Field(default=None, ge=0, le=ac_alertas.MARGEM_MAX)
    repetir: bool | None = None    # só preço-alvo
    lados: Literal["ambos", "medo", "ganancia"] | None = None   # só medo × ganância


class PedidoVistos(BaseModel):
    ate_id: int | None = Field(default=None, ge=0)


@carteira.get("/{cid}/alertas", summary="Alertas de média da carteira e onde cada ativo está em relação às médias")
async def carteira_alertas(cid: str, request: Request):
    return await run_in_threadpool(sa.situacao, _uid(request), cid)


@carteira.post("/{cid}/alertas", dependencies=[Depends(exigir_app)], status_code=201,
               summary="Cria alertas de média (ex.: 200, 56 e 21 dias) para um ativo ou para todos da carteira")
async def carteira_alertas_criar(cid: str, pedido: PedidoAlertaMedia, request: Request):
    r = await run_in_threadpool(ac_alertas.criar, _uid(request), cid, pedido.periodos, pedido.tipo,
                                (pedido.ticker or "").strip() or None, pedido.margem)
    return {"criadas": r["criadas"], "ja_existiam": r["ja_existiam"],
            **(await run_in_threadpool(sa.situacao, _uid(request), cid))}


@carteira.post("/{cid}/alertas/preco", dependencies=[Depends(exigir_app)], status_code=201,
               summary="Cria um alerta de preço-alvo (avisa uma vez quando o ativo subir ou cair até o valor)")
async def carteira_alerta_preco(cid: str, pedido: PedidoAlertaPreco, request: Request):
    r = await run_in_threadpool(ac_alertas.criar_preco, _uid(request), cid, pedido.ticker, pedido.valor, pedido.direcao,
                                pedido.repetir)
    return {"criadas": r["criadas"], "ja_existiam": r["ja_existiam"],
            **(await run_in_threadpool(sa.situacao, _uid(request), cid))}


@carteira.post("/{cid}/alertas/medo", dependencies=[Depends(exigir_app)], status_code=201,
               summary="Cria um alerta de medo × ganância (avisa quando o índice do ativo entra no extremo)")
async def carteira_alerta_medo(cid: str, pedido: PedidoAlertaMedo, request: Request):
    r = await run_in_threadpool(ac_alertas.criar_medo, _uid(request), cid, (pedido.ticker or "").strip() or None, pedido.lados)
    return {"criadas": r["criadas"], "ja_existiam": r["ja_existiam"],
            **(await run_in_threadpool(sa.situacao, _uid(request), cid))}


@carteira.get("/{cid}/medo", summary="Medo × ganância diário de cada ativo da carteira (0 = medo extremo, 100 = ganância extrema)")
async def carteira_medo(cid: str, request: Request):
    return await run_in_threadpool(smd.medo_carteira, _uid(request), cid)


@carteira.get("/{cid}/relacoes", summary="Mapa de relações: quais ativos da carteira sobem e caem juntos (correlação dos retornos)")
async def carteira_relacoes(cid: str, request: Request, periodo: Literal["3m", "6m", "1a"] = "1a"):
    return await run_in_threadpool(smu.relacoes_carteira, _uid(request), cid, periodo)


@carteira.get("/{cid}/medo/estudo", summary="O que aconteceu depois das entradas nos extremos, com os ativos da carteira juntos")
async def carteira_medo_estudo(cid: str, request: Request):
    return await run_in_threadpool(smd.medo_estudo_carteira, _uid(request), cid)


alertas = APIRouter(prefix="/api/alertas", tags=["alertas"], dependencies=[papel("usuario")])


@alertas.get("/disparos", summary="Os avisos de média de quem está logado (os mais recentes primeiro)")
async def alertas_disparos(request: Request, limite: int = Query(100, ge=1, le=500)):
    return await run_in_threadpool(ac_alertas.disparos, _uid(request), limite)


@alertas.post("/disparos/vistos", dependencies=[Depends(exigir_app)], summary="Marca os avisos como vistos")
async def alertas_vistos(pedido: PedidoVistos, request: Request):
    return {"marcados": await run_in_threadpool(ac_alertas.marcar_vistos, _uid(request), pedido.ate_id)}


@alertas.put("/{aid}", dependencies=[Depends(exigir_app)], summary="Liga/desliga um alerta ou muda a margem")
async def alerta_alterar(aid: str, pedido: PedidoAlterarAlerta, request: Request):
    return await run_in_threadpool(ac_alertas.alterar, _uid(request), aid, pedido.ligado, pedido.margem, pedido.repetir,
                                   pedido.lados)


@alertas.delete("/{aid}", dependencies=[Depends(exigir_app)], summary="Apaga um alerta")
async def alerta_apagar(aid: str, request: Request):
    await run_in_threadpool(ac_alertas.apagar, _uid(request), aid)
    return {"ok": True}


@mercado.get("/radar-13f", summary="Onde os gestores 13F puseram/tiraram dinheiro")
async def radar_13f(periodo: Periodo13F = Query("1a")):
    return await run_in_threadpool(s.radar_13f, periodo)


@bilhetes.get("", summary="Lista de bilhetes de sessão e de pregão")
async def lista_bilhetes():
    return await run_in_threadpool(s.bilhetes)


@bilhetes.get("/{tipo}/{nome}", summary="Conteúdo (markdown) de um bilhete")
async def ler_bilhete(tipo: Literal["sessoes", "pregao", "analise", "carteiras"], nome: str):
    return await run_in_threadpool(s.bilhete, tipo, nome)


# ------------------------------------------------------------------ agenda da análise gráfica
@agenda.get("", summary="Agendamentos, relógio do app e tarefa do Windows")
async def agenda_listar():
    return await run_in_threadpool(sag.agenda_listar)


@agenda.post("", status_code=201, dependencies=[Depends(exigir_app)], summary="Cria um agendamento")
async def agenda_criar(dados: AgendamentoEntrada):
    return await run_in_threadpool(sag.agenda_criar, dados.model_dump(exclude_none=True))


@agenda.post("/carteira", status_code=201, dependencies=[Depends(exigir_app)],
             summary="Agenda o relatório de condições de uma carteira sua (diário, semanal ou mensal)")
async def agenda_criar_carteira(dados: AgendamentoCarteira, request: Request):
    return await run_in_threadpool(sag.agenda_criar_carteira, request.state.usuario["id"], dados.model_dump(exclude_none=True))


@agenda.put("/{id_}", dependencies=[Depends(exigir_app)], summary="Altera (ex.: pausar/ativar) um agendamento")
async def agenda_atualizar(id_: str, dados: AgendamentoParcial):
    return await run_in_threadpool(sag.agenda_atualizar, id_, dados.model_dump(exclude_none=True))


@agenda.delete("/{id_}", dependencies=[Depends(exigir_app)], summary="Exclui um agendamento")
async def agenda_remover(id_: str):
    return await run_in_threadpool(sag.agenda_remover, id_)


@agenda.post("/{id_}/executar", dependencies=[Depends(exigir_app)], status_code=202,
             summary="Começa a análise agora, em segundo plano (acompanhe por `executando` em GET /api/agenda)")
async def agenda_executar(id_: str):
    return await run_in_threadpool(sag.agenda_executar, id_)


@agenda.post("/windows", dependencies=[Depends(exigir_app)], summary="Liga/desliga a execução com o app fechado")
async def agenda_windows(pedido: PedidoWindows):
    return await run_in_threadpool(sag.agenda_windows_definir, pedido.instalar)


# ------------------------------------------------------------------ setups (backtest)
Escala = Literal["diario", "semanal"]
Lado = Literal["compra", "venda"]
setups_cat = APIRouter(prefix="/api/setups", tags=["setups"], dependencies=[papel("usuario")])


class PedidoTeste(BaseModel):
    spec: dict
    lado: Lado = "compra"
    escala: Escala = "diario"
    anos: int = Field(10, ge=2, le=10)
    custo: float | None = Field(None, ge=0, le=2)


@setups_cat.get("/catalogo", summary="Setups clássicos, vocabulário do Laboratório e regras de execução")
async def setups_catalogo():
    return await run_in_threadpool(ss.setups_catalogo)


@ativos.get("/setups", summary="Todos os setups no ativo: métricas, teste contra o acaso e o que está armado hoje")
async def setups(ticker: str, escala: Escala = "diario", anos: int = Query(10, ge=2, le=10),
                 custo: float | None = Query(None, ge=0, le=2)):
    return await run_in_threadpool(ss.setups, ticker, escala, anos, custo)


@ativos.post("/setups/testar", dependencies=[Depends(exigir_app)], summary="Laboratório: testa um modelo próprio")
async def setups_testar(ticker: str, pedido: PedidoTeste):
    return await run_in_threadpool(ss.setup_testar, ticker, pedido.spec, pedido.lado, pedido.escala, pedido.anos,
                                   pedido.custo)


@ativos.get("/setups/{id_}", summary="Um setup: curva de capital × buy & hold, operações e marcações no gráfico")
async def setup_detalhe(ticker: str, id_: str, lado: Lado = "compra", escala: Escala = "diario",
                        anos: int = Query(10, ge=2, le=10), custo: float | None = Query(None, ge=0, le=2)):
    return await run_in_threadpool(ss.setup_detalhe, ticker, id_, lado, escala, anos, custo)


@ativos.get("/liquidez", summary="Liquidez nos 7 períodos: volume financeiro, impacto (Amihud), spread estimado, capacidade")
async def liquidez(ticker: str):
    return await run_in_threadpool(sl.liquidez, ticker)


@ativos.get("/liquidez/mapa", summary="Mapa de liquidez: volume negociado por faixa de preço ao longo do tempo")
async def mapa_liquidez(ticker: str, periodo: Periodo = "6m"):
    return await run_in_threadpool(sl.mapa_liquidez, ticker, periodo)


@ativos.get("/regioes", summary="Regiões de liquidez: onde o preço mais negociou (nós de alto volume) e os vazios entre elas")
async def regioes_liquidez(ticker: str, meses: int = Query(6, description="janela do perfil em meses: 3, 6 ou 12")):
    return await run_in_threadpool(sl.regioes_liquidez, ticker, meses)


@ativos.get("/regioes/estudo", summary="O que aconteceu depois de chegar às regiões e aos vazios, contra um nível qualquer (10 anos)")
async def regioes_estudo(ticker: str, meses: int = Query(6, description="janela do perfil em meses: 3, 6 ou 12")):
    return await run_in_threadpool(sl.regioes_estudo, ticker, meses)


@ativos.get("/analogos", summary="Movimentos parecidos: outros ativos (e o passado do próprio) que já fizeram o mesmo "
                                   "movimento e o que veio depois, contra a taxa-base e com validação")
async def analogos(ticker: str, periodo: Periodo = "6m"):
    return await run_in_threadpool(s.analogos, ticker, periodo)


@ativos.get("/gestao-risco", summary="Gestão de risco: toque do stop, alvo × stop numa entrada qualquer, gaps e liquidez "
                                       "(o capital fica no navegador)")
async def gestao_risco(ticker: str):
    return await run_in_threadpool(s.gestao_risco, ticker)


@ativos.get("/iguais", summary="Topos e fundos iguais: regiões candidatas de stops (de pé e tocados na janela)")
async def topos_fundos_iguais(ticker: str, meses: int = Query(6, description="janela em meses: 3, 6 ou 12")):
    return await run_in_threadpool(sl.topos_fundos_iguais, ticker, meses)


@ativos.get("/iguais/estudo", summary="O que aconteceu depois de chegar a topos e fundos iguais (10 anos), contra o acaso")
async def topos_fundos_iguais_estudo(ticker: str, meses: int = Query(6, description="janela em meses: 3, 6 ou 12")):
    return await run_in_threadpool(sl.topos_fundos_iguais_estudo, ticker, meses)


@ativos.get("/squeeze", summary="Possibilidade de short squeeze e de long squeeze: as condições de hoje (não é probabilidade)")
async def squeeze(ticker: str):
    return await run_in_threadpool(s.squeeze, ticker)


@ativos.get("/livro", summary="Cripto: livro de ofertas agora (profundidade, paredes) e o mapa do livro no tempo")
async def livro(ticker: str):
    return await run_in_threadpool(s.livro_ofertas, ticker)


@ativos.get("/rsi", summary="RSI com configuração fácil: zonas, cruzamentos, divergências e o que aconteceu depois")
async def rsi(ticker: str, periodo: Literal["6m", "1a", "5a", "10a"] = "1a", n: int = Query(14, ge=2, le=50),
              sobrecompra: float = Query(70, ge=50, le=95), sobrevenda: float = Query(30, ge=5, le=50)):
    return await run_in_threadpool(s.rsi_ativo, ticker, periodo, n, sobrecompra, sobrevenda)


@ativos.get("/anatomia", summary="Sazonalidade (mês do ano, dia da semana) testada contra o acaso")
async def anatomia(ticker: str):
    return await run_in_threadpool(s.anatomia, ticker)


# ------------------------------------------------------------------ configuração deste computador
# sessão 18: guardar o livro de uma moeda com a tela fechada muda o que ESTE computador coleta — só o admin
cripto_admin = APIRouter(prefix="/api/admin/cripto-vivo", tags=["cripto ao vivo"], dependencies=[papel("admin")])


class PedidoGuardarLivro(BaseModel):
    ligado: bool


@cripto_admin.put("/{moeda}/guardar", summary="Guardar o livro desta moeda mesmo com a tela fechada (enquanto o app estiver aberto)",
                  dependencies=[Depends(exigir_app)])
async def cripto_vivo_guardar(dados: PedidoGuardarLivro, request: Request,
                              moeda: str = Path(..., max_length=12, pattern=r"^[A-Za-z0-9\-]+$")):
    r = await run_in_threadpool(sc.guardar_livro, moeda, dados.ligado)
    await run_in_threadpool(auditoria.registrar, "config_alterada", request.state.usuario["id"], None,
                            request.client.host if request.client else "",
                            f"cripto ao vivo: guardar o livro de {r['moeda']} com a tela fechada = {'sim' if r['guardar_sempre'] else 'não'}")
    return r


config_local = APIRouter(prefix="/api/config", tags=["configuração"], dependencies=[papel("admin")])


class PedidoConfig(BaseModel):
    sec_nome: str | None = Field(None, max_length=60)
    sec_email: str | None = Field(None, max_length=120)
    virustotal: str | None = Field(None, max_length=130)
    safe_browsing: str | None = Field(None, max_length=130)
    urlscan: str | None = Field(None, max_length=130)
    # sessão 20: e-mail dos relatórios — conta do próprio usuário, SENHA DE APP; nada disso volta na resposta
    smtp_servidor: str | None = Field(None, max_length=100)
    smtp_porta: int | None = Field(None, ge=1, le=65535)
    smtp_usuario: str | None = Field(None, max_length=120)
    smtp_senha: str | None = Field(None, max_length=100)
    email_para: str | None = Field(None, max_length=120)
    email_alertas: bool | None = None       # sessão 26: os alertas do administrador também por e-mail
    email_clientes: bool | None = None      # sessão 27: libera o envio aos clientes que escolherem receber os deles
    remover: list[Literal["SEC_USER_AGENT", "VIRUSTOTAL_API_KEY", "GOOGLE_SAFE_BROWSING_KEY", "URLSCAN_API_KEY",
                          "SMTP_SERVIDOR", "SMTP_PORTA", "SMTP_USUARIO", "SMTP_SENHA", "EMAIL_PARA",
                          "EMAIL_ALERTAS", "EMAIL_CLIENTES"]] = []


@config_local.get("", summary="O que está configurado no .env deste computador (só sim/não, nunca os valores)")
async def config_estado():
    return await run_in_threadpool(s.config_estado)


@config_local.put("", dependencies=[Depends(exigir_app)], summary="Grava a identificação da SEC e chaves no .env local")
async def config_gravar(pedido: PedidoConfig, request: Request):
    r = await run_in_threadpool(s.config_gravar, pedido.model_dump())
    chaves = [k for k, v in pedido.model_dump().items() if v not in (None, [], "")]
    await run_in_threadpool(auditoria.registrar, "config_alterada", request.state.usuario["id"], None,
                            request.client.host if request.client else "", "campos: " + ", ".join(chaves))
    return r


@config_local.post("/email/teste", dependencies=[Depends(exigir_app)],
                   summary="Envia um e-mail de teste pela conta configurada (nunca devolve o endereço)")
async def config_email_teste(request: Request):
    ip = request.client.host if request.client else ""
    try:
        r = await run_in_threadpool(s.email_teste)
    except Exception as e:
        await run_in_threadpool(auditoria.registrar, "email_falhou", request.state.usuario["id"], None, ip, f"teste: {str(e)[:150]}")
        raise
    await run_in_threadpool(auditoria.registrar, "email_enviado", request.state.usuario["id"], None, ip, "e-mail de teste")
    return r


# ------------------------------------------------------------------ rastreadores salvos (sessão 23)
rastreadores = APIRouter(prefix="/api/rastreadores", tags=["rastreador"], dependencies=[papel("usuario")])
IdRastreador = Path(..., pattern=r"^[0-9a-f]{16}$")


class PedidoRastreadorSalvo(BaseModel):
    nome: str = Field(min_length=1, max_length=60)
    formula: str = Field(min_length=1, max_length=400)
    universo: Literal["acoes", "criptos", "etfs", "renda_fixa", "carteira"]
    intervalo: Literal["1h", "4h", "1d", "1sem"]
    carteira: str | None = Field(None, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    avisar: bool = True


class PedidoAlterarRastreador(BaseModel):
    avisar: bool | None = None
    nome: str | None = Field(None, min_length=1, max_length=60)


@rastreadores.get("", summary="Os rastreadores salvos de quem está logado")
async def rastreadores_listar(request: Request):
    return {"rastreadores": await run_in_threadpool(ac_rastreadores.listar, _uid(request)),
            "max": ac_rastreadores.MAX_POR_PESSOA}


@rastreadores.post("", dependencies=[Depends(exigir_app)], status_code=201,
                   summary="Salva uma fórmula do Rastreador (com \"avisar\": aviso quando um ativo começar a passar nela)")
async def rastreadores_criar(pedido: PedidoRastreadorSalvo, request: Request):
    return await run_in_threadpool(ac_rastreadores.criar, _uid(request), pedido.nome, pedido.formula, pedido.universo,
                                   pedido.intervalo, pedido.carteira, pedido.avisar)


@rastreadores.put("/{rid}", dependencies=[Depends(exigir_app)], summary="Liga/desliga o aviso ou renomeia")
async def rastreadores_alterar(pedido: PedidoAlterarRastreador, request: Request, rid: str = IdRastreador):
    return await run_in_threadpool(ac_rastreadores.alterar, _uid(request), rid, pedido.avisar, pedido.nome)


@rastreadores.delete("/{rid}", dependencies=[Depends(exigir_app)], status_code=204, summary="Apaga (com os avisos dele)")
async def rastreadores_apagar(request: Request, rid: str = IdRastreador):
    await run_in_threadpool(ac_rastreadores.apagar, _uid(request), rid)


@rastreadores.get("/avisos", summary="Avisos dos rastreadores salvos (ativo que começou a passar na fórmula)")
async def rastreadores_avisos(request: Request):
    return await run_in_threadpool(ac_rastreadores.avisos, _uid(request))


@rastreadores.post("/avisos/vistos", dependencies=[Depends(exigir_app)], summary="Marca todos os avisos como vistos")
async def rastreadores_avisos_vistos(request: Request):
    return {"marcados": await run_in_threadpool(ac_rastreadores.marcar_vistos, _uid(request))}
