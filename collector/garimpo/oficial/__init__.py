"""Leitura da página oficial de cada lote, no site do leiloeiro.

As fontes do coletor são bases de terceiros. Aqui o coletor abre a página do próprio lote e confere,
na origem, datas, lance mínimo e situação, além de recolher os documentos (edital, matrícula, laudo)
e a descrição completa. Um leitor por site (``megaleiloes``, ``superbid``...); cada módulo define
``LEITOR``, um objeto com ``nome``, ``hosts`` e ``ler(pagina, url)`` (ver :mod:`garimpo.oficial.base`).

Regras do projeto: o ``robots.txt`` de cada site é obedecido, bloqueio não se contorna, o intervalo
entre pedidos ao mesmo site é de segundos e cada lote é lido no máximo uma vez por coleta.
"""
from __future__ import annotations

import importlib
import threading
from typing import Optional
from urllib.parse import urlsplit

from .base import DocumentoOficial, Leitor, PaginaIlegivel, PaginaOficial, PracaOficial

MODULOS = ("megaleiloes", "superbid", "leiloesjudiciais", "portalzuk", "leilaovip", "grupolance", "d1lance")

_LEITORES: dict[str, Leitor] = {}
_ERROS: dict[str, str] = {}
_carregados = False
_carregando = False
_TRAVA = threading.RLock()


def registrar(leitor: Leitor) -> Leitor:
    for host in leitor.hosts:
        _LEITORES[host.lower()] = leitor
    return leitor


def carregar_leitores() -> None:
    """Importa os leitores. Um leitor com defeito não derruba os demais (ver :func:`erros_de_carga`).

    A conferência roda um fio por site, e todos pedem o seu leitor ao mesmo tempo: quem chega durante a
    carga espera que ela termine. Sem isso, o fio veria a lista pela metade, concluiria que o site não
    tem leitor e conferiria o lote só por presença, sem corrigir nada.
    """
    global _carregados, _carregando
    if _carregados:
        return
    with _TRAVA:
        if _carregados or _carregando:  # ``_carregando``: o mesmo fio, de dentro de um leitor que está sendo importado
            return
        _carregando = True
        try:
            for nome in MODULOS:
                try:
                    modulo = importlib.import_module(f"{__name__}.{nome}")
                    registrar(modulo.LEITOR)
                except Exception as erro:  # noqa: BLE001
                    _ERROS[nome] = f"{type(erro).__name__}: {erro}"[:200]
        finally:
            _carregando = False
            _carregados = True


def leitor_para(url: str) -> Optional[Leitor]:
    carregar_leitores()
    return _LEITORES.get(urlsplit(url or "").netloc.lower())


def leitores() -> dict[str, Leitor]:
    carregar_leitores()
    return dict(_LEITORES)


def erros_de_carga() -> dict[str, str]:
    carregar_leitores()
    return dict(_ERROS)


__all__ = ["DocumentoOficial", "Leitor", "PaginaIlegivel", "PaginaOficial", "PracaOficial", "MODULOS",
           "carregar_leitores", "erros_de_carga", "leitor_para", "leitores", "registrar"]
