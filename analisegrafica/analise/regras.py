"""Linguagem dos setups: operandos, condições e padrões de candle.

Um setup é escrito em texto curto, legível na tela e no Laboratório:

    operando   mme(9)   ifr(2)   maxima[1]   max(20)[1]   bb_inf(20,2)   30
    condição   "ifr(2) < 10"   "mme(9) cruza_acima mme(21)"   "mme(9) vira_cima"   "padrao pfr"

`[k]` = valor de k barras atrás. Nada é avaliado com `eval`: o texto passa por uma
gramática fechada (lista branca de nomes, faixas de parâmetros) e qualquer coisa
fora dela vira `ErroRegra` com a mensagem para o usuário.

Venda = compra no preço ESPELHADO (ver `indicadores`): a mesma regra serve aos dois
lados e "ifr(2) < 10" na venda significa IFR(2) > 90.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from . import indicadores as ind


class ErroRegra(ValueError):
    pass


# nome → (parâmetros padrão, (mínimo, máximo) de cada parâmetro, descrição)
OPERANDOS: dict[str, tuple[tuple[float, ...], tuple[tuple[float, float], ...], str]] = {
    "abertura": ((), (), "preço de abertura"),
    "maxima": ((), (), "máxima do candle"),
    "minima": ((), (), "mínima do candle"),
    "fechamento": ((), (), "preço de fechamento"),
    "volume": ((), (), "volume"),
    "amplitude": ((), (), "máxima − mínima"),
    "mms": ((21,), ((1, 400),), "média móvel simples de n fechamentos"),
    "mme": ((9,), ((1, 400),), "média móvel exponencial de n fechamentos"),
    "mms_volume": ((20,), ((1, 400),), "média simples do volume"),
    "ifr": ((14,), ((2, 100),), "IFR (RSI) de Wilder, 0–100"),
    "estoc": ((14,), ((2, 100),), "estocástico lento %K, 0–100"),
    "estoc_d": ((14,), ((2, 100),), "estocástico lento %D, 0–100"),
    "macd": ((12, 26), ((2, 100), (3, 200)), "linha do MACD"),
    "macd_sinal": ((12, 26, 9), ((2, 100), (3, 200), (2, 100)), "linha de sinal do MACD"),
    "macd_hist": ((12, 26, 9), ((2, 100), (3, 200), (2, 100)), "histograma do MACD"),
    "bb_sup": ((20, 2), ((2, 400), (0.5, 5)), "banda de Bollinger superior (n, desvios)"),
    "bb_inf": ((20, 2), ((2, 400), (0.5, 5)), "banda de Bollinger inferior (n, desvios)"),
    "atr": ((14,), ((1, 200),), "ATR de Wilder"),
    "max": ((20,), ((1, 400),), "maior máxima das últimas n barras (inclui a atual)"),
    "min": ((20,), ((1, 400),), "menor mínima das últimas n barras (inclui a atual)"),
    "fmax": ((20,), ((1, 400),), "maior fechamento das últimas n barras"),
    "fmin": ((20,), ((1, 400),), "menor fechamento das últimas n barras"),
    "williams": ((14,), ((2, 200),), "%R de Williams, −100 a 0"),
    "hilo": ((8,), ((2, 200),), "linha do HiLo Activator"),
    "hilo_dir": ((8,), ((2, 200),), "direção do HiLo: +1 alta, −1 baixa"),
}

PADROES = {
    "inside_bar": "candle inteiro dentro do anterior (máxima menor e mínima maior)",
    "pfr": "preço de fechamento de reversão: mínima abaixo das 2 anteriores e fechamento acima do anterior",
    "123": "o candle do meio tem a mínima mais baixa dos três (fundo de 3 candles)",
    "engolfo": "corpo de alta que engole o corpo de baixa anterior",
    "martelo": "sombra inferior ≥ 2× o corpo e sombra superior pequena",
    "key_reversal": "faz mínima nova e fecha acima da máxima anterior",
}

COMPARADORES = {">", "<", ">=", "<=", "cruza_acima", "cruza_abaixo"}
UNARIOS = {"vira_cima", "vira_baixo", "sobe", "desce"}
_SINONIMOS = [  # formas que as pessoas escrevem → forma canônica
    (r"\bcruza\s+(para\s+)?(acima|cima)(\s+de)?\b", "cruza_acima"),
    (r"\bcruza\s+(para\s+)?(abaixo|baixo)(\s+de)?\b", "cruza_abaixo"),
    (r"\bvira\s+(para\s+)?cima\b", "vira_cima"),
    (r"\bvira\s+(para\s+)?baixo\b", "vira_baixo"),
    (r"\bpadr[aã]o\b", "padrao"),
    (r"\bm[aá]xima\b", "maxima"), (r"\bm[ií]nima\b", "minima"),
]
_OPERANDO = re.compile(r"^(?P<nome>[a-z_]+)(\((?P<args>[0-9.,]*)\))?(\[(?P<off>\d{1,3})\])?$")
_NUMERO = re.compile(r"^-?\d+(\.\d+)?$")


@dataclass(frozen=True)
class Operando:
    nome: str
    args: tuple[float, ...] = ()
    atras: int = 0
    constante: float | None = None

    def texto(self) -> str:
        if self.constante is not None:
            return f"{self.constante:g}"
        a = f"({','.join(f'{x:g}' for x in self.args)})" if self.args and OPERANDOS[self.nome][0] else ""
        return f"{self.nome}{a}" + (f"[{self.atras}]" if self.atras else "")


def operando(texto: str) -> Operando:
    t = re.sub(r"\s+", "", texto.strip().lower())
    if _NUMERO.match(t):
        return Operando("constante", constante=float(t))
    m = _OPERANDO.match(t)
    if not m or m.group("nome") not in OPERANDOS:
        raise ErroRegra(f"operando desconhecido: '{texto}'. Use um destes: {', '.join(OPERANDOS)} ou um número")
    nome = m.group("nome")
    padrao, faixas, _ = OPERANDOS[nome]
    if m.group("args") is not None and m.group("args") != "":
        try:
            args = tuple(float(x) for x in m.group("args").split(","))
        except ValueError as e:
            raise ErroRegra(f"parâmetros inválidos em '{texto}'") from e
        if len(args) > len(padrao):
            raise ErroRegra(f"'{nome}' aceita no máximo {len(padrao)} parâmetro(s)")
        args = args + padrao[len(args):]
    else:
        args = padrao
    for v, (lo, hi) in zip(args, faixas):
        if not lo <= v <= hi:
            raise ErroRegra(f"parâmetro {v:g} de '{nome}' fora da faixa {lo:g}–{hi:g}")
    return Operando(nome, tuple(args), int(m.group("off") or 0))


@dataclass(frozen=True)
class Condicao:
    tipo: str          # "comparacao" | "unario" | "padrao" | "sempre"
    a: Operando | None = None
    op: str = ""
    b: Operando | None = None
    padrao: str = ""
    texto: str = ""


def condicao(texto: str) -> Condicao:
    bruto = texto.strip()
    t = bruto.lower()
    for padrao, canonico in _SINONIMOS:
        t = re.sub(padrao, canonico, t)
    t = re.sub(r"\(\s*([^)]*?)\s*\)", lambda m: "(" + re.sub(r"\s+", "", m.group(1)) + ")", t)  # "bb_inf(20, 2)"
    t = re.sub(r"\s*(>=|<=|>|<)\s*", r" \1 ", t)
    partes = t.split()
    if partes == ["sempre"]:
        return Condicao("sempre", texto=bruto)
    if len(partes) == 2 and partes[0] == "padrao":
        if partes[1] not in PADROES:
            raise ErroRegra(f"padrão desconhecido: '{partes[1]}'. Padrões: {', '.join(PADROES)}")
        return Condicao("padrao", padrao=partes[1], texto=bruto)
    if len(partes) == 2 and partes[1] in UNARIOS:
        return Condicao("unario", a=operando(partes[0]), op=partes[1], texto=bruto)
    if len(partes) == 3 and partes[1] in COMPARADORES:
        return Condicao("comparacao", a=operando(partes[0]), op=partes[1], b=operando(partes[2]), texto=bruto)
    raise ErroRegra(f"condição não entendida: '{bruto}'. Formatos: 'A > B', 'A cruza_acima B', "
                    f"'A vira_cima', 'A sobe', 'padrao NOME' ou 'sempre'")


def _atras(x: np.ndarray, k: int) -> np.ndarray:
    if k == 0:
        return x
    y = np.full(len(x), np.nan)
    if k < len(x):
        y[k:] = x[:-k]
    return y


@dataclass
class Precos:
    """OHLCV (talvez espelhado para a venda) + cache dos operandos já calculados."""
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray
    _cache: dict = field(default_factory=dict, repr=False)

    @classmethod
    def de(cls, df, lado: str = "compra") -> "Precos":
        o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
        v = df["volume"].to_numpy(dtype=float) if "volume" in df else np.zeros(len(df))
        if lado == "venda":
            o, h, l, c = -o, -l, -h, -c
        return cls(o, h, l, c, v)

    def __len__(self) -> int:
        return len(self.c)

    def base(self, nome: str, args: tuple[float, ...]) -> np.ndarray:
        chave = (nome, args)
        if chave in self._cache:
            return self._cache[chave]
        o, h, l, c, v = self.o, self.h, self.l, self.c, self.v
        n = int(args[0]) if args else 0
        r = {
            "abertura": lambda: o, "maxima": lambda: h, "minima": lambda: l, "fechamento": lambda: c,
            "volume": lambda: v, "amplitude": lambda: h - l,
            "mms": lambda: ind.mms(c, n), "mme": lambda: ind.mme(c, n), "mms_volume": lambda: ind.mms(v, n),
            "ifr": lambda: ind.ifr(c, n),
            "estoc": lambda: ind.estocastico(h, l, c, n)[0], "estoc_d": lambda: ind.estocastico(h, l, c, n)[1],
            "macd": lambda: ind.macd(c, n, int(args[1]))[0],
            "macd_sinal": lambda: ind.macd(c, n, int(args[1]), int(args[2]))[1],
            "macd_hist": lambda: ind.macd(c, n, int(args[1]), int(args[2]))[2],
            "bb_sup": lambda: ind.bollinger(c, n, args[1])[0], "bb_inf": lambda: ind.bollinger(c, n, args[1])[2],
            "atr": lambda: ind.atr(h, l, c, n),
            "max": lambda: ind.maximo(h, n), "min": lambda: ind.minimo(l, n),
            "fmax": lambda: ind.maximo(c, n), "fmin": lambda: ind.minimo(c, n),
            "williams": lambda: ind.williams_r(h, l, c, n),
            "hilo": lambda: ind.hilo(h, l, c, n)[1], "hilo_dir": lambda: ind.hilo(h, l, c, n)[0],
        }[nome]()
        self._cache[chave] = np.asarray(r, dtype=float)
        return self._cache[chave]

    def serie(self, op: Operando | str) -> np.ndarray:
        if isinstance(op, str):
            op = operando(op)
        if op.constante is not None:
            return np.full(len(self), op.constante)
        return _atras(self.base(op.nome, op.args), op.atras)

    def avaliar(self, cond: Condicao | str) -> np.ndarray:
        """Vetor booleano: a condição vale no FECHAMENTO de cada barra (NaN = falso)."""
        if isinstance(cond, str):
            cond = condicao(cond)
        if cond.tipo == "sempre":
            return np.ones(len(self), dtype=bool)
        with np.errstate(invalid="ignore"):
            if cond.tipo == "padrao":
                return self._padrao(cond.padrao)
            a = self.serie(cond.a)
            a1 = _atras(a, 1)
            if cond.tipo == "unario":
                a2 = _atras(a, 2)
                r = {"sobe": a > a1, "desce": a < a1,
                     "vira_cima": (a > a1) & (a1 <= a2), "vira_baixo": (a < a1) & (a1 >= a2)}[cond.op]
                return r & ~np.isnan(a2 if cond.op.startswith("vira") else a1)
            b = self.serie(cond.b)
            b1 = _atras(b, 1)
            r = {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b,
                 "cruza_acima": (a > b) & (a1 <= b1), "cruza_abaixo": (a < b) & (a1 >= b1)}[cond.op]
            return r & ~np.isnan(a) & ~np.isnan(b)

    def _padrao(self, nome: str) -> np.ndarray:
        o, h, l, c = self.o, self.h, self.l, self.c
        o1, h1, l1, c1 = (_atras(x, 1) for x in (o, h, l, c))
        l2 = _atras(l, 2)
        corpo = np.abs(c - o)
        r = {
            "inside_bar": (h < h1) & (l > l1),
            "pfr": (l < l1) & (l < l2) & (c > c1),
            "123": (l1 < l2) & (l1 < l),
            "engolfo": (c1 < o1) & (c > o) & (o <= c1) & (c >= o1),
            "martelo": (corpo > 0) & (np.minimum(o, c) - l >= 2 * corpo) & (h - np.maximum(o, c) <= corpo),
            "key_reversal": (l < l1) & (c > h1),
        }[nome]
        return np.asarray(r, dtype=bool) & ~np.isnan(l2)


def vocabulario() -> dict:
    """Para a ajuda do Laboratório na tela."""
    return {
        "operandos": [{"nome": k, "padrao": list(v[0]), "descricao": v[2]} for k, v in OPERANDOS.items()],
        "padroes": [{"nome": k, "descricao": v} for k, v in PADROES.items()],
        "comparadores": sorted(COMPARADORES), "unarios": sorted(UNARIOS),
        "exemplos": ["ifr(2) < 10", "fechamento > mms(200)", "mme(9) cruza_acima mme(21)", "mme(9) vira_cima",
                     "fechamento > max(20)[1]", "padrao inside_bar", "macd_hist cruza_acima 0", "sempre"],
    }
