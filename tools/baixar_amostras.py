#!/usr/bin/env python3
"""Baixa amostras reais das bases abertas usadas nos testes opcionais do coletor.

As amostras ficam em collector/tests/amostras_reais/ (fora do git). Os testes que
dependem delas são pulados quando a pasta não existe.

Uso: python tools/baixar_amostras.py
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "collector" / "tests" / "amostras_reais"

ARQUIVOS = {
    "leiloes_dados/idx.json": "https://raw.githubusercontent.com/alissonlimasantos8-dotcom/leiloes-dados/main/app/idx.json",
    "leiloes_dados/SP.json": "https://raw.githubusercontent.com/alissonlimasantos8-dotcom/leiloes-dados/main/app/uf/SP.json",
    "oak/index.html": "https://raw.githubusercontent.com/Oak-Accountant/leiloes-radar-site/main/index.html",
    "caixa_espelho/imoveis_SP.csv": "https://raw.githubusercontent.com/xnetinho/caixa-imoveis/master/data/SP/imoveis.csv",
}


def main() -> int:
    falhas = 0
    for relativo, url in ARQUIVOS.items():
        alvo = DESTINO / relativo
        alvo.parent.mkdir(parents=True, exist_ok=True)
        try:
            requisicao = urllib.request.Request(url, headers={"User-Agent": "garimpo-rural/1.0"})
            with urllib.request.urlopen(requisicao, timeout=90) as resposta:
                dados = resposta.read()
            alvo.write_bytes(dados)
            print(f"ok    {relativo} ({len(dados)} bytes)")
        except Exception as erro:  # rede fora do ar não pode quebrar o resto
            falhas += 1
            print(f"falha {relativo}: {erro}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
