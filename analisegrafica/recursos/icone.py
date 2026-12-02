"""Gera `analisegrafica.ico` (o logotipo do app) sem dependências: rasteriza o desenho do
`web/public/favicon.svg` e grava um ICO com imagens PNG de 16 a 256 px.

Uso:  python -m analisegrafica.recursos.icone      (sobrescreve analisegrafica/recursos/analisegrafica.ico)
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

FUNDO = (0x0B, 0x0B, 0x0B)
COR = (0x2A, 0x78, 0xD6)
TAMANHOS = (16, 24, 32, 48, 64, 128, 256)
AMOSTRAS = 4  # supersampling por eixo (antisserrilhado)


def _bezier(p0, p1, p2, p3, n=24):
    for k in range(1, n + 1):
        t = k / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        yield (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])


# "M5 20c5-9 13-11 22-6-6 0-9 2-11 6-3-2-7-2-11 0z" em coordenadas absolutas (caixa 32×32)
_CURVAS = [((5, 20), (10, 11), (18, 9), (27, 14)), ((27, 14), (21, 14), (18, 16), (16, 20)),
           ((16, 20), (13, 18), (9, 18), (5, 20))]
BARBATANA = [(5.0, 20.0)] + [pt for c in _CURVAS for pt in _bezier(*c)]


def _dentro_poligono(x: float, y: float, pol) -> bool:
    dentro = False
    j = len(pol) - 1
    for i in range(len(pol)):
        (xi, yi), (xj, yj) = pol[i], pol[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            dentro = not dentro
        j = i
    return dentro


def _dentro_quadrado(x: float, y: float, r: float = 7.0, lado: float = 32.0) -> bool:
    cx = min(max(x, r), lado - r)
    cy = min(max(y, r), lado - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r and 0 <= x <= lado and 0 <= y <= lado


def _pixels(n: int) -> bytes:
    linhas = bytearray()
    passo = 32.0 / n
    for py in range(n):
        linhas.append(0)  # filtro PNG "nenhum"
        for px in range(n):
            fundo = cor = 0
            for sy in range(AMOSTRAS):
                for sx in range(AMOSTRAS):
                    x = (px + (sx + 0.5) / AMOSTRAS) * passo
                    y = (py + (sy + 0.5) / AMOSTRAS) * passo
                    if _dentro_quadrado(x, y):
                        fundo += 1
                        cor += _dentro_poligono(x, y, BARBATANA)
            tot = AMOSTRAS * AMOSTRAS
            if fundo == 0:
                linhas += b"\0\0\0\0"
                continue
            f = cor / fundo
            rgb = [round(FUNDO[i] * (1 - f) + COR[i] * f) for i in range(3)]
            linhas += bytes(rgb + [round(255 * fundo / tot)])
    return bytes(linhas)


def _png(n: int) -> bytes:
    def bloco(tipo: bytes, dados: bytes) -> bytes:
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)  # RGBA 8 bits
    return b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", ihdr) + bloco(b"IDAT", zlib.compress(_pixels(n), 9)) + bloco(b"IEND", b"")


def gerar(destino: Path) -> Path:
    imagens = [_png(n) for n in TAMANHOS]
    cab = struct.pack("<HHH", 0, 1, len(imagens))
    deslocamento = 6 + 16 * len(imagens)
    dir_, dados = b"", b""
    for n, img in zip(TAMANHOS, imagens):
        dir_ += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(img), deslocamento + len(dados))
        dados += img
    destino.write_bytes(cab + dir_ + dados)
    return destino


if __name__ == "__main__":
    print(gerar(Path(__file__).with_name("analisegrafica.ico")))
