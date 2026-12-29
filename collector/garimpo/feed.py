"""Feed compacto para o widget (``data/feed.json``, seção 4 do contrato de dados).

Também concentra a regra "Próxima praça" (seção 1 do contrato), usada pelo repositório.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

from .modelo import Imovel, Praca, iso

LIMITE_BYTES = 400_000

_CODIGO_MODALIDADE = {
    "judicial": "j",
    "extrajudicial": "e",
    "venda_direta": "v",
    "licitacao": "l",
    "outro": "o",
}


def proxima_praca(pracas: list[Praca], agora: datetime) -> Optional[Praca]:
    """Praça futura de menor data; na falta dela, a de menor ``n`` sem data; senão, ``None``."""
    futuras = [p for p in pracas if p.data and p.quando() >= agora]
    if futuras:
        return min(futuras, key=lambda p: (p.quando(), p.n))
    sem_data = [p for p in pracas if not p.data]
    if sem_data:
        return min(sem_data, key=lambda p: p.n)
    return None


def lance_vigente(imovel: Imovel, agora: datetime) -> Optional[float]:
    """Lance da próxima praça; senão o menor entre as praças; sem praças, o do imóvel."""
    if not imovel.pracas:
        return imovel.lance_min
    proxima = proxima_praca(imovel.pracas, agora)
    if proxima is not None and proxima.lance_min is not None:
        return proxima.lance_min
    conhecidos = [p.lance_min for p in imovel.pracas if p.lance_min is not None]
    return min(conhecidos) if conhecidos else None


def esta_aberto(imovel: Imovel, agora: datetime) -> bool:
    """Status "aberto" e com próxima praça, ou sem nenhuma praça cadastrada."""
    if imovel.status != "aberto":
        return False
    return not imovel.pracas or proxima_praca(imovel.pracas, agora) is not None


def serializar(feed: dict) -> str:
    """JSON sem espaços, no formato cujo tamanho é limitado."""
    return json.dumps(feed, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _item(imovel: Imovel, agora: datetime) -> dict:
    proxima = proxima_praca(imovel.pracas, agora)
    return {
        "i": imovel.id,
        "t": imovel.tipo,
        "m": imovel.municipio,
        "k": imovel.dist_capital_km,
        "a": imovel.area_ha,
        "l": lance_vigente(imovel, agora),
        "v": imovel.avaliacao,
        "d": iso(proxima.quando()) if proxima and proxima.data else None,
        "p": proxima.n if proxima else None,
        "o": _CODIGO_MODALIDADE.get(imovel.modalidade, "o"),
        "s": imovel.nota,
        "x": imovel.primeira_vez,
        "u": imovel.url,
    }


def montar_feed(imoveis: list[Imovel], agora: datetime, exemplo: bool = False,
                limite_bytes: int = LIMITE_BYTES) -> dict:
    """Monta o feed só com imóveis abertos, por data; acima do limite, saem as menores notas.

    ``n`` é o total de imóveis abertos, mesmo quando parte deles não cabe no feed.
    """
    itens = [_item(i, agora) for i in imoveis if esta_aberto(i, agora)]
    itens.sort(key=lambda x: (x["d"] is None, x["d"] or "", x["i"]))
    feed = {"g": iso(agora), "n": len(itens), "ex": bool(exemplo), "itens": itens}

    excesso = len(serializar(feed).encode("utf-8")) - limite_bytes
    if excesso > 0:
        # Sem nota conta como a menor. Entre notas iguais, sai primeiro o de data mais distante.
        candidatos = sorted(
            reversed(range(len(itens))),
            key=lambda k: -1 if itens[k]["s"] is None else itens[k]["s"])
        cortados: set[int] = set()
        for posicao in candidatos:
            if excesso <= 0:
                break
            excesso -= len(serializar(itens[posicao]).encode("utf-8")) + 1  # +1 da vírgula
            cortados.add(posicao)
        feed["itens"] = [x for k, x in enumerate(itens) if k not in cortados]
    return feed
