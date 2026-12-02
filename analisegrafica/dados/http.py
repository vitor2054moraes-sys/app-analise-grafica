"""Conexões HTTP REAPROVEITADAS (sessão 14): uma `requests.Session` por linha de execução, com keep-alive.

Antes cada `requests.get` abria uma conexão nova (DNS + TCP + TLS a cada pedido — dezenas de ms por pedido, e
centenas de pedidos por minuto na Cripto ao vivo). Uma sessão por thread porque `requests.Session` não garante
segurança entre threads. Os módulos chamam `http.get` / `http.post` (os testes trocam essas duas funções).
"""
from __future__ import annotations

import threading

import requests
from requests.adapters import HTTPAdapter

_local = threading.local()


def sessao() -> requests.Session:
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        adaptador = HTTPAdapter(pool_connections=16, pool_maxsize=16)
        s.mount("https://", adaptador)
        s.mount("http://", adaptador)
        _local.s = s
    return s


def get(url: str, **kw) -> requests.Response:
    return sessao().get(url, **kw)


def post(url: str, **kw) -> requests.Response:
    return sessao().post(url, **kw)
