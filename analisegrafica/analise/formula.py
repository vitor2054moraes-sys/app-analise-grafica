"""Fórmulas do Rastreador (sessão 23): uma linguagem pequena, NOSSA, para filtrar ativos por indicador.

Pedido do usuário: um "rastreador de Pine". Não executamos Pine (é a linguagem fechada de outra plataforma): esta é
uma linguagem própria, com a cara das fórmulas de gráfico, que também aceita a grafia em inglês com `ta.` na frente —
quem já escreve `ta.rsi(close, 14) < 30 and close > ta.sma(close, 200)` cola e funciona; em português fica
`ifr(14) < 30 e fechamento > mm(fechamento, 200)`.

SEGURANÇA — nada do texto é executado. O `ast` do Python só monta a árvore; cada nó passa por uma lista FECHADA:
números, + − × ÷, comparações, e/ou/não, `x[k]` (k barras atrás, k número fixo), as séries de preço e as funções de
FUNCOES. Sem atributo, sem chamada de nome desconhecido, sem palavra-chave, sem texto entre aspas. Limites: 400
caracteres, 120 nós, janelas de 1 a 1000 barras. A árvore validada vira funções Python nossas (compilar → avaliar).

AVALIAÇÃO — vetorizada sobre um PAINEL: DataFrames (barras × ativos) de abertura, máxima, mínima, fechamento e volume,
todos com o mesmo índice e as mesmas colunas. Cada valor numa barra usa só barras até ela (nada olha o futuro).
Indicador sem histórico suficiente sai NaN, e comparação com NaN é falsa.
"""
from __future__ import annotations

import ast
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

MAX_CARACTERES = 400
MAX_NOS = 120
MAX_JANELA = 1000
MAX_ATRAS = 1000


class ErroFormula(ValueError):
    """Fórmula inválida: a mensagem diz o que corrigir (vira HTTP 400)."""


# ------------------------------------------------------------------ tipos (checados ANTES de avaliar)
NUM, SERIE, COND = "número", "série", "condição"


@dataclass
class Dados:
    """O painel de um grupo de ativos com o MESMO calendário (cripto 24/7 separado de ações e ETFs).
    `extras`: séries de contexto alinhadas ao índice (btc, spx); `valor_mercado`: um número por ativo."""
    abertura: pd.DataFrame
    maxima: pd.DataFrame
    minima: pd.DataFrame
    fechamento: pd.DataFrame
    volume: pd.DataFrame
    extras: dict[str, pd.Series] = field(default_factory=dict)
    valor_mercado: pd.Series | None = None

    def largo(self, s: pd.Series) -> pd.DataFrame:
        """Uma série do tempo (btc) repetida em cada coluna."""
        s = s.reindex(self.fechamento.index).ffill()
        return pd.DataFrame(np.repeat(s.to_numpy(dtype=float)[:, None], self.fechamento.shape[1], axis=1),
                            index=self.fechamento.index, columns=self.fechamento.columns)

    def por_ativo(self, s: pd.Series | None) -> pd.DataFrame:
        """Um número por ativo (valor de mercado) repetido em cada barra."""
        v = (s if s is not None else pd.Series(dtype=float)).reindex(self.fechamento.columns).to_numpy(dtype=float)
        return pd.DataFrame(np.broadcast_to(v, self.fechamento.shape).copy(),
                            index=self.fechamento.index, columns=self.fechamento.columns)


# ------------------------------------------------------------------ séries de preço
def _hl2(d: Dados) -> pd.DataFrame:
    return (d.maxima + d.minima) / 2


def _hlc3(d: Dados) -> pd.DataFrame:
    return (d.maxima + d.minima + d.fechamento) / 3


SERIES: dict[str, Callable[[Dados], pd.DataFrame]] = {
    "fechamento": lambda d: d.fechamento, "abertura": lambda d: d.abertura,
    "maxima": lambda d: d.maxima, "minima": lambda d: d.minima, "volume": lambda d: d.volume,
    "hl2": _hl2, "hlc3": _hlc3,
    "valor_mercado": lambda d: d.por_ativo(d.valor_mercado),
    "btc": lambda d: d.largo(d.extras["btc"]) if "btc" in d.extras else _sem_contexto("btc"),
    "spx": lambda d: d.largo(d.extras["spx"]) if "spx" in d.extras else _sem_contexto("spx"),
}
SINONIMOS = {"close": "fechamento", "open": "abertura", "high": "maxima", "low": "minima", "vol": "volume",
             "cap": "valor_mercado", "marketcap": "valor_mercado"}
CONTEXTO = {"btc": "BTC-USD", "spx": "^GSPC"}   # séries de outro ativo que a fórmula pode usar


def _sem_contexto(nome: str) -> pd.DataFrame:
    raise ErroFormula(f"a série `{nome}` não está disponível aqui")


# ------------------------------------------------------------------ indicadores sobre o painel
def _wilder(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def mm(x, n):
    return x.rolling(n, min_periods=n).mean()


def mme(x, n):
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def ifr(x, n):
    """IFR de Wilder — a mesma conta de `indicadores.ifr` (aba RSI), coluna a coluna."""
    d = x.diff()
    ganho, perda = _wilder(d.clip(lower=0), n), _wilder((-d).clip(lower=0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        v = 100 - 100 / (1 + ganho / perda)
    v = v.where(perda > 0, pd.DataFrame(np.where(ganho > 0, 100.0, 50.0), index=x.index, columns=x.columns))
    return v.where(ganho.notna())


def atr(d: Dados, n):
    c_ant = d.fechamento.shift(1)
    tr = np.fmax(np.fmax(d.maxima - d.minima, (d.maxima - c_ant).abs()), (d.minima - c_ant).abs())
    return _wilder(tr, n)


def _bb(x, n, k):
    meio = mm(x, n)
    dp = x.rolling(n, min_periods=n).std(ddof=0)
    return meio, meio + k * dp, meio - k * dp


def _cruza(a, b, sentido):
    def ant(x):
        return x.shift(1) if isinstance(x, pd.DataFrame) else x
    antes, agora = ant(a) - ant(b), a - b
    if not isinstance(agora, pd.DataFrame):   # dois números: nunca cruzam
        return False
    return ((antes <= 0) & (agora > 0)) if sentido > 0 else ((antes >= 0) & (agora < 0))


def _subindo(x, n):
    """Subiu em cada uma das últimas n barras (como `ta.rising`)."""
    ok = x > x.shift(1)
    return ok.rolling(n, min_periods=n).sum() >= n


def _caindo(x, n):
    ok = x < x.shift(1)
    return ok.rolling(n, min_periods=n).sum() >= n


def _estoc(d: Dados, n):
    hh, ll = d.maxima.rolling(n, min_periods=n).max(), d.minima.rolling(n, min_periods=n).min()
    with np.errstate(divide="ignore", invalid="ignore"):
        rapido = (100 * (d.fechamento - ll) / (hh - ll)).where(hh > ll, 50.0).where(hh.notna())
    return mm(rapido, 3)


def _volume_rel(d: Dados, n):
    """Volume da barra ÷ média das n barras ANTERIORES (a própria barra não entra na média)."""
    media = d.volume.shift(1).rolling(n, min_periods=n).mean()
    return (d.volume / media).where(media > 0)


def _variacao(x, n):
    return (x / x.shift(n) - 1) * 100


# Cada função: (tipo de cada argumento, valores padrão, tipo do resultado, conta, aquecimento(args)).
# "s" = série (ou número), "j" = janela (inteiro fixo 1..1000), "k" = número fixo, "c" = condição.
@dataclass(frozen=True)
class Funcao:
    args: tuple[str, ...]
    padrao: tuple
    saida: str
    conta: Callable
    descricao: str
    aquecer: Callable[[list], int] = lambda a: 0
    precisa_dados: bool = False


def _j(i):
    return lambda a: int(a[i])


FUNCOES: dict[str, Funcao] = {
    "mm": Funcao(("s", "j"), (), SERIE, mm, "média móvel simples de n barras", _j(1)),
    "mme": Funcao(("s", "j"), (), SERIE, mme, "média móvel exponencial de n barras", lambda a: 3 * int(a[1])),
    "ifr": Funcao(("s", "j"), ("fechamento", 14), SERIE, ifr, "Índice de Força Relativa (RSI, de 0 a 100)",
                  lambda a: 3 * int(a[1])),
    "atr": Funcao(("j",), (14,), SERIE, atr, "amplitude média verdadeira (ATR) de n barras", lambda a: 3 * int(a[0]), True),
    "maior": Funcao(("s", "j"), (), SERIE, lambda x, n: x.rolling(n, min_periods=n).max(),
                    "o maior valor das últimas n barras (inclui a atual)", _j(1)),
    "menor": Funcao(("s", "j"), (), SERIE, lambda x, n: x.rolling(n, min_periods=n).min(),
                    "o menor valor das últimas n barras (inclui a atual)", _j(1)),
    "desvio": Funcao(("s", "j"), (), SERIE, lambda x, n: x.rolling(n, min_periods=n).std(ddof=0),
                     "desvio-padrão de n barras", _j(1)),
    "variacao": Funcao(("s", "j"), ("fechamento", 1), SERIE, _variacao, "variação em % contra n barras atrás", _j(1)),
    "diferenca": Funcao(("s", "j"), ("fechamento", 1), SERIE, lambda x, n: x - x.shift(n),
                        "diferença contra n barras atrás (como `ta.change`)", _j(1)),
    "volume_rel": Funcao(("j",), (20,), SERIE, _volume_rel,
                         "volume da barra ÷ média das n barras anteriores (2 = o dobro do normal)", _j(0), True),
    "cruza_acima": Funcao(("s", "s"), (), COND, lambda a, b: _cruza(a, b, +1), "a passou de baixo para cima de b NESTA barra"),
    "cruza_abaixo": Funcao(("s", "s"), (), COND, lambda a, b: _cruza(a, b, -1), "a passou de cima para baixo de b NESTA barra"),
    "cruza": Funcao(("s", "s"), (), COND, lambda a, b: _cruza(a, b, +1) | _cruza(a, b, -1), "a cruzou b, para qualquer lado"),
    "subindo": Funcao(("s", "j"), (), COND, _subindo, "subiu em cada uma das últimas n barras", _j(1)),
    "caindo": Funcao(("s", "j"), (), COND, _caindo, "caiu em cada uma das últimas n barras", _j(1)),
    "bb_sup": Funcao(("j", "k"), (20, 2), SERIE, None, "banda de Bollinger de cima (n barras, k desvios)", _j(0), True),
    "bb_inf": Funcao(("j", "k"), (20, 2), SERIE, None, "banda de Bollinger de baixo", _j(0), True),
    "largura_bb": Funcao(("j", "k"), (20, 2), SERIE, None, "largura das bandas em % do meio (aperto = número baixo)",
                         _j(0), True),
    "macd": Funcao((), (), SERIE, lambda d: mme(d.fechamento, 12) - mme(d.fechamento, 26), "linha do MACD (12, 26)",
                   lambda a: 78, True),
    "macd_sinal": Funcao((), (), SERIE, lambda d: mme(mme(d.fechamento, 12) - mme(d.fechamento, 26), 9),
                         "sinal do MACD (média de 9 da linha)", lambda a: 105, True),
    "estoc": Funcao(("j",), (14,), SERIE, _estoc, "estocástico lento %K (0 a 100)", _j(0), True),
    "abs": Funcao(("s",), (), SERIE, lambda x: x.abs() if hasattr(x, "abs") else abs(x), "valor absoluto"),
    "max": Funcao(("s", "s"), (), SERIE, lambda a, b: _max_min(a, b, True), "o maior entre dois valores"),
    "min": Funcao(("s", "s"), (), SERIE, lambda a, b: _max_min(a, b, False), "o menor entre dois valores"),
}
ALIAS_FUNCOES = {"sma": "mm", "media": "mm", "ema": "mme", "rsi": "ifr", "highest": "maior", "lowest": "menor",
                 "stdev": "desvio", "roc": "variacao", "change": "diferenca", "crossover": "cruza_acima",
                 "crossunder": "cruza_abaixo", "cross": "cruza", "rising": "subindo", "falling": "caindo",
                 "stoch": "estoc", "relvol": "volume_rel"}


def _max_min(a, b, maior):
    if isinstance(a, pd.DataFrame) or isinstance(b, pd.DataFrame):
        a2 = a if isinstance(a, pd.DataFrame) else b * 0 + a
        b2 = b if isinstance(b, pd.DataFrame) else a * 0 + b
        return np.fmax(a2, b2) if maior else np.fmin(a2, b2)
    return max(a, b) if maior else min(a, b)


def _bandas(d: Dados, nome: str, n: int, k: float):
    meio, sup, inf = _bb(d.fechamento, n, k)
    if nome == "bb_sup":
        return sup
    if nome == "bb_inf":
        return inf
    return ((sup - inf) / meio * 100).where(meio > 0)


# ------------------------------------------------------------------ texto → árvore validada
_PERMITIDOS = re.compile(r"^[a-z0-9_\s().,\[\]+\-*/<>=!]*$")


def _sem_acento(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, `ta.` fora, e/ou/não → and/or/not. Recusa caracteres fora da lista."""
    if not isinstance(texto, str) or not texto.strip():
        raise ErroFormula("escreva uma fórmula (ex.: ifr(14) < 30)")
    if len(texto) > MAX_CARACTERES:
        raise ErroFormula(f"fórmula longa demais (máximo {MAX_CARACTERES} caracteres)")
    s = _sem_acento(texto).lower().replace("\n", " ").replace("\t", " ")
    s = re.sub(r"\bta\.", "", s)
    if not _PERMITIDOS.match(s):
        ruim = sorted({ch for ch in s if not re.match(r"[a-z0-9_\s().,\[\]+\-*/<>=!]", ch)})
        raise ErroFormula(f"caractere não aceito: {' '.join(ruim)}")
    s = re.sub(r"\be\b", " and ", s)
    s = re.sub(r"\bou\b", " or ", s)
    s = re.sub(r"\bnao\b", " not ", s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass(frozen=True)
class Formula:
    texto: str                 # como a pessoa escreveu
    normal: str                # depois de normalizar (é o que foi lido)
    raiz: Callable             # (Dados, memória) → resultado
    usa: frozenset             # séries de contexto usadas (btc, spx) e "valor_mercado"
    aquecimento: int           # barras de histórico que a fórmula precisa antes de valer


class _Compilador:
    def __init__(self):
        self.nos = 0
        self.usa: set[str] = set()

    def erro(self, no: ast.AST, msg: str):
        col = getattr(no, "col_offset", None)
        raise ErroFormula(msg + (f" (posição {col + 1})" if isinstance(col, int) else ""))

    def __call__(self, no: ast.AST) -> tuple[str, Callable, int]:
        """Devolve (tipo, conta, aquecimento)."""
        self.nos += 1
        if self.nos > MAX_NOS:
            raise ErroFormula(f"fórmula com partes demais (máximo {MAX_NOS})")
        metodo = getattr(self, "_" + type(no).__name__, None)
        if metodo is None:
            self.erro(no, f"isso não é aceito na fórmula: {type(no).__name__}")
        return metodo(no)

    # números e nomes
    def _Constant(self, no: ast.Constant):
        if isinstance(no.value, bool) or not isinstance(no.value, (int, float)):
            self.erro(no, "só números são aceitos como valor fixo")
        v = float(no.value)
        if not np.isfinite(v):
            self.erro(no, "número inválido")
        return NUM, (lambda d, m, v=v: v), 0

    def _Name(self, no: ast.Name):
        nome = SINONIMOS.get(no.id, no.id)
        if nome not in SERIES:
            if nome in FUNCOES or nome in ALIAS_FUNCOES:
                self.erro(no, f"`{no.id}` é função: escreva com parênteses, ex.: {no.id}(14)")
            self.erro(no, f"nome desconhecido: `{no.id}`")
        if nome in CONTEXTO or nome == "valor_mercado":
            self.usa.add(nome)
        f = SERIES[nome]
        return SERIE, (lambda d, m, f=f, nome=nome: _memo(m, ("s", nome), lambda: f(d))), 0

    # operações
    def _UnaryOp(self, no: ast.UnaryOp):
        tipo, f, aq = self(no.operand)
        if isinstance(no.op, ast.Not):
            if tipo != COND:
                self.erro(no, "`não` precisa de uma condição depois")
            return COND, (lambda d, m: _nao(f(d, m))), aq
        if isinstance(no.op, (ast.USub, ast.UAdd)):
            if tipo == COND:
                self.erro(no, "sinal de menos numa condição")
            neg = isinstance(no.op, ast.USub)
            return tipo, (lambda d, m: -f(d, m) if neg else f(d, m)), aq
        self.erro(no, "operação não aceita")

    def _BinOp(self, no: ast.BinOp):
        ops = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide}
        op = ops.get(type(no.op))
        if op is None:
            self.erro(no, "só + − × ÷ são aceitos nas contas")
        ta, fa, aa = self(no.left)
        tb, fb, ab = self(no.right)
        if COND in (ta, tb):
            self.erro(no, "conta com condição (use e/ou para juntar condições)")
        tipo = NUM if ta == tb == NUM else SERIE

        def conta(d, m):
            with np.errstate(divide="ignore", invalid="ignore"):
                r = op(fa(d, m), fb(d, m))
            return r.replace([np.inf, -np.inf], np.nan) if isinstance(r, pd.DataFrame) else (
                r if np.isfinite(r) else float("nan"))
        return tipo, conta, max(aa, ab)

    def _Compare(self, no: ast.Compare):
        ops = {ast.Lt: np.less, ast.LtE: np.less_equal, ast.Gt: np.greater, ast.GtE: np.greater_equal,
               ast.Eq: np.equal, ast.NotEq: np.not_equal}
        partes = [self(no.left)] + [self(x) for x in no.comparators]
        if any(t == COND for t, _, _ in partes):
            self.erro(no, "comparação entre condições (compare números ou séries)")
        fs = []
        for op_no in no.ops:
            op = ops.get(type(op_no))
            if op is None:
                self.erro(no, "comparação não aceita (use <, <=, >, >=, ==, !=)")
            fs.append(op)

        def conta(d, m):
            vals = [f(d, m) for _, f, _ in partes]
            r = None
            for i, op in enumerate(fs):
                a, b = vals[i], vals[i + 1]
                c = op(a, b)
                # comparação com NaN é falsa (o indicador ainda não tem histórico)
                if isinstance(c, pd.DataFrame):
                    c = c & _ok(a) & _ok(b)
                r = c if r is None else (_bool(r) & _bool(c))
            return r
        return COND, conta, max(a for _, _, a in partes)

    def _BoolOp(self, no: ast.BoolOp):
        partes = [self(x) for x in no.values]
        if any(t != COND for t, _, _ in partes):
            self.erro(no, "e/ou só juntam condições (ex.: ifr(14) < 30 e fechamento > mm(fechamento, 200))")
        e = isinstance(no.op, ast.And)

        def conta(d, m):
            r = None
            for _, f, _ in partes:
                v = _bool(f(d, m))
                r = v if r is None else ((r & v) if e else (r | v))
            return r
        return COND, conta, max(a for _, _, a in partes)

    def _Subscript(self, no: ast.Subscript):
        tipo, f, aq = self(no.value)
        if tipo == NUM:
            self.erro(no, "`[k]` (k barras atrás) só vale para séries")
        k = no.slice
        if not (isinstance(k, ast.Constant) and isinstance(k.value, int) and not isinstance(k.value, bool)
                and 0 <= k.value <= MAX_ATRAS):
            self.erro(no, f"use um número inteiro fixo de 0 a {MAX_ATRAS} em [ ] (barras atrás)")
        n = int(k.value)
        if tipo == COND:
            return COND, (lambda d, m: _atras_cond(f(d, m), n)), aq + n
        return SERIE, (lambda d, m: f(d, m).shift(n)), aq + n

    def _Call(self, no: ast.Call):
        if not isinstance(no.func, ast.Name):
            self.erro(no, "chamada não aceita")
        nome = ALIAS_FUNCOES.get(no.func.id, no.func.id)
        fn = FUNCOES.get(nome)
        if fn is None:
            self.erro(no, f"função desconhecida: `{no.func.id}`")
        if no.keywords:
            self.erro(no, f"`{no.func.id}`: escreva os valores na ordem, sem nome=valor")
        args = list(no.args)
        # forma curta: ifr(14) = ifr(fechamento, 14); variacao(5) = variacao(fechamento, 5)
        if fn.args and fn.args[0] == "s" and len(args) == len(fn.args) - 1 and fn.padrao and args and \
                isinstance(args[0], ast.Constant):
            args = [ast.Name(id=fn.padrao[0], ctx=ast.Load())] + args
        if len(args) > len(fn.args):
            self.erro(no, f"`{no.func.id}` recebe no máximo {len(fn.args)} valor(es)")
        faltam = len(fn.args) - len(args)
        if faltam:
            padrao = fn.padrao[len(fn.padrao) - faltam:] if len(fn.padrao) >= faltam else None
            if padrao is None or len(padrao) != faltam:
                self.erro(no, f"`{no.func.id}` precisa de {len(fn.args)} valor(es): {_assinatura(nome)}")
            args += [ast.Name(id=p, ctx=ast.Load()) if isinstance(p, str) else ast.Constant(value=p) for p in padrao]
        contas, fixos, aquec = [], [], 0
        for tipo_arg, a in zip(fn.args, args):
            if tipo_arg in ("j", "k"):
                if not (isinstance(a, ast.Constant) and isinstance(a.value, (int, float)) and not isinstance(a.value, bool)):
                    self.erro(no, f"`{no.func.id}`: a janela/parâmetro tem de ser um número fixo")
                v = a.value
                if tipo_arg == "j" and not (float(v).is_integer() and 1 <= v <= MAX_JANELA):
                    self.erro(no, f"`{no.func.id}`: janela de 1 a {MAX_JANELA} barras (número inteiro)")
                if tipo_arg == "k" and not (0 < v <= 10):
                    self.erro(no, f"`{no.func.id}`: número de desvios entre 0 e 10")
                fixos.append(int(v) if tipo_arg == "j" else float(v))
                contas.append(None)
            else:
                t, f, aq = self(a)
                if t == COND:
                    self.erro(no, f"`{no.func.id}` recebe série ou número, não condição")
                if tipo_arg == "s" and t == NUM and nome not in NUMERO_ACEITO:
                    self.erro(no, f"`{no.func.id}`: o primeiro valor tem de ser uma série (ex.: fechamento)")
                fixos.append(None)
                contas.append(f)
                aquec = max(aquec, aq)
        aquec += fn.aquecer(fixos)
        chave_no = ast.dump(no)

        def conta(d, m, fn=fn, nome=nome, contas=contas, fixos=fixos):
            def calc():
                vals = [c(d, m) if c is not None else x for c, x in zip(contas, fixos)]
                if nome in ("bb_sup", "bb_inf", "largura_bb"):
                    return _bandas(d, nome, *vals)
                if fn.precisa_dados:
                    return fn.conta(d, *vals)
                return fn.conta(*vals)
            return _memo(m, ("f", chave_no), calc)
        tipo_saida = fn.saida
        if tipo_saida == SERIE and nome in ("abs", "max", "min"):
            tipo_saida = SERIE if any(c is not None for c in contas) else NUM
        return tipo_saida, conta, aquec

    def _Expression(self, no: ast.Expression):
        return self(no.body)


NUMERO_ACEITO = {"abs", "max", "min", "cruza_acima", "cruza_abaixo", "cruza"}   # aceitam número fixo como argumento


def _nao(x):
    return ~x if isinstance(x, pd.DataFrame) else (not bool(x))


def _atras_cond(x, n: int):
    return _bool(x).shift(n, fill_value=False) if isinstance(x, pd.DataFrame) else bool(x)


def _memo(m: dict, chave, calc):
    if chave not in m:
        m[chave] = calc()
    return m[chave]


def _ok(x):
    return x.notna() if isinstance(x, pd.DataFrame) else (not (isinstance(x, float) and np.isnan(x)))


def _bool(x):
    if isinstance(x, pd.DataFrame):
        return x.fillna(False).astype(bool) if x.dtypes.ne(bool).any() else x
    return bool(x)


def _assinatura(nome: str) -> str:
    f = FUNCOES[nome]
    rot = {"s": "série", "j": "janela", "k": "desvios", "c": "condição"}
    return f"{nome}(" + ", ".join(rot[a] for a in f.args) + ")"


def compilar(texto: str) -> Formula:
    normal = normalizar(texto)
    if normal.count("(") != normal.count(")") or normal.count("[") != normal.count("]"):
        raise ErroFormula("parênteses ou colchetes sem par")
    prof = maxprof = 0
    for ch in normal:
        if ch in "([":
            prof += 1
        elif ch in ")]":
            prof -= 1
        maxprof = max(maxprof, prof)
    if maxprof > 20:
        raise ErroFormula("parênteses demais, um dentro do outro (máximo 20)")
    try:
        arvore = ast.parse(normal, mode="eval")
    except SyntaxError as e:
        perto = normal[max(0, (e.offset or 1) - 6):(e.offset or 1) + 6]
        raise ErroFormula(f"não entendi a fórmula perto de “{perto}” — confira parênteses, vírgulas e operadores") from None
    except (ValueError, RecursionError, MemoryError):
        raise ErroFormula("fórmula inválida") from None
    comp = _Compilador()
    tipo, conta, aquec = comp(arvore)
    if tipo != COND:
        raise ErroFormula("a fórmula precisa terminar numa condição — compare com algo (ex.: ifr(14) < 30)")
    return Formula(texto=texto.strip(), normal=normal, raiz=conta, usa=frozenset(comp.usa), aquecimento=int(aquec))


def avaliar(f: Formula, d: Dados) -> pd.DataFrame:
    """A condição em cada barra × ativo (True/False; sem histórico suficiente = False)."""
    r = f.raiz(d, {})
    if not isinstance(r, pd.DataFrame):   # fórmula constante (ex.: 1 < 2)
        r = pd.DataFrame(bool(r), index=d.fechamento.index, columns=d.fechamento.columns)
    return _bool(r)


def ajuda() -> dict:
    """O que a tela mostra no "Como escrever": séries, funções e exemplos."""
    return {
        "series": [
            {"nome": "fechamento", "outros": ["close"], "descricao": "preço de fechamento da barra"},
            {"nome": "abertura", "outros": ["open"], "descricao": "preço de abertura"},
            {"nome": "maxima", "outros": ["high"], "descricao": "máxima da barra"},
            {"nome": "minima", "outros": ["low"], "descricao": "mínima da barra"},
            {"nome": "volume", "outros": ["vol"], "descricao": "volume negociado na barra"},
            {"nome": "hl2 / hlc3", "outros": [], "descricao": "(máxima + mínima)/2 e (máxima + mínima + fechamento)/3"},
            {"nome": "valor_mercado", "outros": ["cap"], "descricao": "valor de mercado do ativo em US$ (o de hoje)"},
            {"nome": "btc", "outros": [], "descricao": "fechamento do bitcoin no mesmo tempo gráfico (contexto do cripto)"},
            {"nome": "spx", "outros": [], "descricao": "fechamento do S&P 500 no mesmo tempo gráfico (contexto das ações)"},
        ],
        "funcoes": [{"nome": _assinatura(n), "outros": sorted(a for a, b in ALIAS_FUNCOES.items() if b == n),
                     "descricao": f.descricao} for n, f in FUNCOES.items()],
        "operadores": "e / ou / não (ou and / or / not) · < <= > >= == != · + − * / · x[1] = a barra anterior · "
                      "use ponto para decimal (0.5) e 1e9 para 1 bilhão",
    }
