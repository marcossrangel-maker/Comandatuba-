"""Due diligence automática do Garimpo Rural (contrato em ``docs/due-diligence.md``).

``analisar`` vem de ``motor.py`` e só é importado quando pedido, para que o catálogo, a
leitura de PDF e os extratores possam ser usados sozinhos.
"""
from __future__ import annotations

from typing import Any

from .catalogo import carregar_catalogo

__all__ = ["analisar", "carregar_catalogo"]


def __getattr__(nome: str) -> Any:
    if nome == "analisar":
        from .motor import analisar

        return analisar
    raise AttributeError(f"o módulo {__name__!r} não tem o atributo {nome!r}")
