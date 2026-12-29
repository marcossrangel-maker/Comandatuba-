#!/usr/bin/env python3
"""Restaura o código-fonte a partir do arquivo gerado por tools/empacotar_fonte.py.

Uso:
    python tools/desempacotar_fonte.py codigo-fonte.json [pasta_de_destino]

Não apaga nada: apenas grava (ou sobrescreve) os arquivos listados no pacote.
"""

from __future__ import annotations

import base64
import json
import os
import sys


def restaurar(origem: str, destino: str) -> int:
    destino = os.path.abspath(destino)
    quantidade = 0
    with open(origem, encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip().rstrip(",")
            if not linha.startswith("{"):
                continue
            registro = json.loads(linha)
            if "c" not in registro:
                continue
            alvo = os.path.abspath(os.path.join(destino, registro["c"]))
            if not alvo.startswith(destino + os.sep):
                raise SystemExit("caminho inválido no pacote: " + registro["c"])
            os.makedirs(os.path.dirname(alvo), exist_ok=True)
            if "b64" in registro:
                dados = base64.b64decode(registro["b64"])
            else:
                dados = registro["t"].encode("utf-8")
            with open(alvo, "wb") as saida:
                saida.write(dados)
            if registro.get("x"):
                os.chmod(alvo, 0o755)
            quantidade += 1
    return quantidade


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    destino = argv[2] if len(argv) > 2 else "."
    quantidade = restaurar(argv[1], destino)
    print(f"{quantidade} arquivos restaurados em {os.path.abspath(destino)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
