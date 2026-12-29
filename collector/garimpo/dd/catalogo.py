"""Leitura do catálogo de regras da due diligence (``regras.json``).

O catálogo é a única fonte dos textos jurídicos. Este módulo só lê, confere a estrutura e
filtra por modalidade: nada é reescrito. Cada chamada de :func:`carregar_catalogo` devolve
objetos novos, para que quem usa possa copiar e alterar sem contaminar outra análise.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

__all__ = [
    "ARQUIVO_REGRAS",
    "Catalogo",
    "carregar_catalogo",
    "regras_da_modalidade",
    "checklist_da_modalidade",
]

ARQUIVO_REGRAS = Path(__file__).with_name("regras.json")

_MODALIDADES_CONHECIDAS = ("judicial", "extrajudicial", "venda_direta", "licitacao")


@dataclass
class Catalogo:
    """Catálogo carregado. ``por_sinal`` leva do nome do sinal à única regra que o explica."""

    regras: list[dict] = field(default_factory=list)
    por_id: dict[str, dict] = field(default_factory=dict)
    por_sinal: dict[str, dict] = field(default_factory=dict)
    checklist: list[dict] = field(default_factory=list)
    custos: dict = field(default_factory=dict)
    conferido_em: str = ""
    aviso: str = ""

    def ordem(self, id_regra: str) -> int:
        """Posição da regra no catálogo (para ordenar achados); desconhecida vai para o fim."""
        for i, regra in enumerate(self.regras):
            if regra["id"] == id_regra:
                return i
        return len(self.regras)


def _exigir(condicao: bool, mensagem: str) -> None:
    if not condicao:
        raise ValueError(f"Catálogo de regras inválido: {mensagem}")


def carregar_catalogo(caminho: Optional[Union[str, Path]] = None) -> Catalogo:
    """Lê o catálogo. Arquivo ausente ou malformado lança ``OSError`` ou ``ValueError``."""
    arquivo = Path(caminho) if caminho is not None else ARQUIVO_REGRAS
    dados: Any = json.loads(arquivo.read_text(encoding="utf-8"))
    _exigir(isinstance(dados, dict), "o topo precisa ser um objeto")
    regras = dados.get("regras")
    checklist = dados.get("checklist")
    custos = dados.get("custos")
    _exigir(isinstance(regras, list) and bool(regras), "falta a lista de regras")
    _exigir(isinstance(checklist, list), "falta a lista de conferência")
    _exigir(isinstance(custos, dict) and isinstance(custos.get("itens"), list), "falta o bloco de custos")

    por_id: dict[str, dict] = {}
    por_sinal: dict[str, dict] = {}
    for regra in regras:
        _exigir(isinstance(regra, dict) and bool(regra.get("id")), "regra sem id")
        for chave in ("titulo", "gravidade", "por_que_importa", "o_que_fazer"):
            _exigir(isinstance(regra.get(chave), str), f"regra {regra['id']} sem {chave}")
        for chave in ("base_legal", "jurisprudencia", "confirmar", "modalidades"):
            _exigir(isinstance(regra.get(chave), list), f"regra {regra['id']} sem a lista {chave}")
        _exigir(regra["id"] not in por_id, f"id repetido: {regra['id']}")
        por_id[regra["id"]] = regra
        sinal = regra.get("sinal")
        if sinal:
            _exigir(sinal not in por_sinal, f"sinal com duas regras: {sinal}")
            por_sinal[sinal] = regra
    for item in checklist:
        _exigir(isinstance(item, dict) and bool(item.get("id")) and bool(item.get("titulo")),
                "item de conferência sem id ou título")

    return Catalogo(
        regras=regras,
        por_id=por_id,
        por_sinal=por_sinal,
        checklist=checklist,
        custos=custos,
        conferido_em=str(dados.get("conferido_em") or ""),
        aviso=str(dados.get("aviso") or ""),
    )


def _aplica(item: dict, modalidade: Optional[str]) -> bool:
    modalidades = item.get("modalidades") or []
    if not modalidade or not modalidades:
        return True
    if modalidade in _MODALIDADES_CONHECIDAS:
        return modalidade in modalidades
    # "outro" ou desconhecida: só o que vale para qualquer modalidade
    return all(m in modalidades for m in _MODALIDADES_CONHECIDAS)


def regras_da_modalidade(catalogo: Catalogo, modalidade: Optional[str]) -> list[dict]:
    """Regras aplicáveis, na ordem do catálogo.

    Sem modalidade (``None`` ou vazio), todas. Modalidade desconhecida ou ``"outro"``: só as
    que valem para todas as modalidades conhecidas.
    """
    return [r for r in catalogo.regras if _aplica(r, modalidade)]


def checklist_da_modalidade(catalogo: Catalogo, modalidade: Optional[str]) -> list[dict]:
    """Itens de conferência aplicáveis (mesma regra de :func:`regras_da_modalidade`)."""
    return [i for i in catalogo.checklist if _aplica(i, modalidade)]
