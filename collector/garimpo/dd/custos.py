"""Estimativa do custo total de uma arrematação.

É a MESMA conta de ``app/js/dominio/custos.js`` (``calcularCustos``): itens da modalidade,
valor informado ou padrão do catálogo ou zero, percentual aplicado ao lance, arredondamento
em centavos como o ``Math.round`` do JavaScript. Mudou lá, mude aqui.

Os números são estimativas: cada item leva a nota do catálogo (por exemplo, a de confirmar a
alíquota do ITBI). Item sem valor conhecido entra com zero, e o app o mostra como "A estimar".
"""
from __future__ import annotations

import math
import sys
from typing import Any, Mapping, Optional

__all__ = ["centavos", "itens_de_custo", "estimar_custos"]


def centavos(valor: float) -> float:
    """``Math.round((v + Number.EPSILON) * 100) / 100``: meio centavo sobe."""
    x = (float(valor) + sys.float_info.epsilon) * 100
    inteiro = math.floor(x)
    if x - inteiro >= 0.5:
        inteiro += 1
    return inteiro / 100


def _numero_valido(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def itens_de_custo(catalogo: Any, modalidade: Optional[str]) -> list[dict]:
    """Itens aplicáveis à modalidade (sem modalidade, todos).

    ``catalogo`` é um :class:`~garimpo.dd.catalogo.Catalogo` ou o próprio bloco ``custos``.
    """
    custos = getattr(catalogo, "custos", catalogo)
    itens = custos.get("itens") if isinstance(custos, Mapping) else None
    if not isinstance(itens, list):
        return []
    saida = []
    for item in itens:
        if not isinstance(item, Mapping) or not isinstance(item.get("id"), str):
            continue
        modalidades = item.get("modalidades")
        if modalidade and isinstance(modalidades, list) and modalidades and modalidade not in modalidades:
            continue
        saida.append(item)
    return saida


def estimar_custos(
    lance: Any,
    modalidade: Optional[str],
    catalogo: Any,
    valores: Optional[Mapping[str, Any]] = None,
) -> Optional[dict]:
    """``{"base", "itens": [{"id", "titulo", "valor", "nota", "confirmar"?}], "total"}``.

    ``nota`` é o texto simples do catálogo; ``confirmar``, quando o catálogo traz, diz o que o
    usuário ainda precisa conferir (a tela mostra com a etiqueta "A confirmar").

    Como no app, devolve ``None`` quando o lance não é um número positivo. ``valores`` traz o
    que se sabe de cada item: percentual para itens ``pct_lance``, reais para os demais.
    """
    if not _numero_valido(lance) or lance <= 0:
        return None
    linhas = []
    for item in itens_de_custo(catalogo, modalidade):
        informado = valores.get(item["id"]) if valores else None
        if _numero_valido(informado):
            bruto = informado
        else:
            bruto = item.get("padrao") if _numero_valido(item.get("padrao")) else 0
        valor = (lance * bruto) / 100 if item.get("tipo") == "pct_lance" else bruto
        nota = item.get("nota")
        linha = {
            "id": item["id"],
            "titulo": item.get("titulo", ""),
            "valor": centavos(valor),
            "nota": nota if isinstance(nota, str) else "",
        }
        confirmar = item.get("confirmar")
        if isinstance(confirmar, str) and confirmar.strip():
            linha["confirmar"] = confirmar
        linhas.append(linha)
    adicionais = 0.0
    for linha in linhas:
        adicionais += linha["valor"]
    return {"base": centavos(lance), "itens": linhas, "total": centavos(lance + centavos(adicionais))}
