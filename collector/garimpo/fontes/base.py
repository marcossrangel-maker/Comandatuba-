"""Classe base das fontes (adaptadores) e o registro em que elas se inscrevem.

Cada módulo de ``garimpo.fontes`` define uma ou mais subclasses de :class:`Fonte` decoradas
com :func:`registrar`. :func:`carregar_todas` importa todos os módulos do pacote.
"""
from __future__ import annotations

import importlib
import pkgutil
import re
from abc import ABC, abstractmethod
from typing import Iterator, TypeVar

from ..modelo import Imovel
from ..rede import Cliente

_RE_ID_FONTE = re.compile(r"[a-z0-9-]+")

_registro: dict[str, "Fonte"] = {}
_erros_de_carga: dict[str, str] = {}


class Fonte(ABC):
    """Uma origem de anúncios de leilão."""

    id: str
    nome: str
    url_base: str
    prioridade: int = 50  # menor = preferida como registro principal na deduplicação
    modalidades: tuple[str, ...] = ()
    limite_paginas: int = 60  # trava de segurança contra paginação sem fim

    @abstractmethod
    def coletar(self, cliente: Cliente) -> Iterator[Imovel]:
        """Produz candidatos. Pode incluir itens não rurais: a classificação vem depois."""


F = TypeVar("F", bound=type[Fonte])


def registrar(cls: F) -> F:
    """Decorador de classe: instancia a fonte e a inscreve no registro."""
    fonte = cls()
    identificador = getattr(fonte, "id", None)
    if not isinstance(identificador, str) or not _RE_ID_FONTE.fullmatch(identificador):
        raise ValueError(f"{cls.__name__}: o id da fonte precisa conter apenas a-z, 0-9 e '-'")
    for atributo in ("nome", "url_base"):
        if not getattr(fonte, atributo, None):
            raise ValueError(f"{cls.__name__}: falta o atributo '{atributo}'")
    if identificador in _registro:
        anterior = type(_registro[identificador])
        raise ValueError(
            f"Fonte com id duplicado '{identificador}': {anterior.__module__}.{anterior.__name__} "
            f"e {cls.__module__}.{cls.__name__}")
    _registro[identificador] = fonte
    return cls


def fontes_registradas() -> dict[str, Fonte]:
    """Cópia do registro, indexada pelo id da fonte."""
    return dict(_registro)


def carregar_todas() -> None:
    """Importa os módulos do pacote de fontes. A falha de um não impede os demais."""
    pacote = importlib.import_module(__package__)
    _erros_de_carga.clear()
    for info in sorted(pkgutil.iter_modules(pacote.__path__), key=lambda i: i.name):
        if info.name == "base":
            continue
        nome_completo = f"{pacote.__name__}.{info.name}"
        try:
            importlib.import_module(nome_completo)
        except Exception as erro:  # um adaptador quebrado não derruba a coleta
            _erros_de_carga[info.name] = f"{type(erro).__name__}: {erro}"
            # Desfaz inscrições parciais, para que uma nova tentativa não acuse id duplicado.
            for identificador, fonte in list(_registro.items()):
                if type(fonte).__module__ == nome_completo:
                    del _registro[identificador]


def erros_de_carga() -> dict[str, str]:
    """Módulos que não puderam ser importados na última chamada de :func:`carregar_todas`."""
    return dict(_erros_de_carga)
