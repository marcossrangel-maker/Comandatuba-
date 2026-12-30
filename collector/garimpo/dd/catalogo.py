"""Leitura do catálogo de regras da due diligence (``regras.json``).

O catálogo é a única fonte dos textos jurídicos. Este módulo só lê, confere a estrutura e
filtra por modalidade de venda e por ramo da Justiça: nada é reescrito. Cada chamada de
:func:`carregar_catalogo` devolve objetos novos, para que quem usa possa copiar e alterar sem
contaminar outra análise.

Campos opcionais do catálogo (seção 5 de ``docs/due-diligence.md``): ``em_resumo``,
``controversia``, ``ramos``, ``notas_ramo``, ``base``, ``por_que_partes``, ``o_que_fazer_partes``,
``em_resumo_partes`` e ``o_que_e_partes`` nas regras; ``base`` nos itens de custo; ``modalidades`` e ``ramos`` em cada referência; ``ramos``, ``tribunal``, ``regra`` e
``base`` nos itens da lista; ``glossario``.
Catálogo antigo, sem eles, continua válido.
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
    "RAMOS",
    "vale_para",
    "regras_do_imovel",
    "checklist_do_imovel",
    "referencias_para",
    "nota_do_ramo",
    "texto_da_venda",
    "pendencia_em_markdown",
]

ARQUIVO_REGRAS = Path(__file__).with_name("regras.json")

_MODALIDADES_CONHECIDAS = ("judicial", "extrajudicial", "venda_direta", "licitacao")
RAMOS = ("estadual", "trabalho", "federal")  # ramo da Justiça do leilão judicial
# texto inteiro da regra e o campo opcional com o mesmo texto em partes, por modalidade de venda
_PARTES = {"por_que_importa": "por_que_partes", "o_que_fazer": "o_que_fazer_partes",
           "em_resumo": "em_resumo_partes", "resumo": "o_que_e_partes"}


@dataclass
class Catalogo:
    """Catálogo carregado. ``por_sinal`` leva do nome do sinal à única regra que o explica."""

    regras: list[dict] = field(default_factory=list)
    por_id: dict[str, dict] = field(default_factory=dict)
    por_sinal: dict[str, dict] = field(default_factory=dict)
    checklist: list[dict] = field(default_factory=list)
    custos: dict = field(default_factory=dict)
    glossario: list[dict] = field(default_factory=list)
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
        for chave in _PARTES.values():
            partes = regra.get(chave)
            _exigir(partes is None or (isinstance(partes, list) and all(
                isinstance(p, dict) and isinstance(p.get("texto"), str)
                and isinstance(p.get("modalidades"), (list, type(None))) for p in partes)),
                f"regra {regra['id']} com {chave} malformado")
        _exigir(regra["id"] not in por_id, f"id repetido: {regra['id']}")
        por_id[regra["id"]] = regra
        sinal = regra.get("sinal")
        if sinal:
            _exigir(sinal not in por_sinal, f"sinal com duas regras: {sinal}")
            por_sinal[sinal] = regra
    for item in checklist:
        _exigir(isinstance(item, dict) and bool(item.get("id")) and bool(item.get("titulo")),
                "item de conferência sem id ou título")
    glossario = dados.get("glossario", [])
    _exigir(isinstance(glossario, list), "o glossário precisa ser uma lista")
    for termo in glossario:
        _exigir(isinstance(termo, dict) and bool(termo.get("id")) and bool(termo.get("termo")),
                "termo do glossário sem id ou nome")

    return Catalogo(
        regras=regras,
        por_id=por_id,
        por_sinal=por_sinal,
        checklist=checklist,
        custos=custos,
        glossario=glossario,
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


# --------------------------------------------------------------------------- #
# Modalidade e ramo da Justiça
# --------------------------------------------------------------------------- #

def vale_para(item: dict, modalidade: Optional[str], ramo: Optional[str] = None) -> bool:
    """O item (regra, referência ou item da lista) vale para a venda desta modalidade e deste ramo?

    ``ramos`` só restringe o leilão judicial: item com ``ramos`` não vale para leilão
    extrajudicial, venda direta ou licitação; no judicial sem ramo conhecido, vale (na dúvida,
    mostra-se tudo); com ramo conhecido, vale se o ramo está na lista.
    """
    if not _aplica(item, modalidade):
        return False
    ramos = item.get("ramos") or []
    if not ramos:
        return True
    if modalidade in _MODALIDADES_CONHECIDAS and modalidade != "judicial":
        return False
    return ramo not in RAMOS or ramo in ramos


def regras_do_imovel(catalogo: Catalogo, modalidade: Optional[str], ramo: Optional[str] = None) -> list[dict]:
    """Regras aplicáveis à modalidade e, no leilão judicial, ao ramo da Justiça."""
    return [r for r in catalogo.regras if vale_para(r, modalidade, ramo)]


_DUAS_REGIOES = "2ª ou 15ª Região"


def checklist_do_imovel(catalogo: Catalogo, modalidade: Optional[str], ramo: Optional[str] = None,
                        tribunal: Optional[str] = None) -> list[dict]:
    """Itens de conferência da modalidade e do ramo. Sem ramo conhecido, aparecem todos.

    Com o tribunal conhecido (``"TJSP"``, ``"TRT2"``, ``"TRT15"``, ``"TRF3"``...), sai o item
    que aponta a consulta de OUTRO tribunal (campo ``tribunal`` do item), e o texto "2ª ou 15ª Região"
    do item de recursos cita só a região do leilão (como ``doTribunal`` faz no aplicativo).
    """
    itens = [i for i in catalogo.checklist
             if vale_para(i, modalidade, ramo) and (not tribunal or i.get("tribunal") in (None, "", tribunal))]
    if tribunal not in ("TRT2", "TRT15"):
        return itens
    regiao = f"{tribunal[3:]}ª Região"
    return [{**i, "onde": i["onde"].replace(_DUAS_REGIOES, regiao)} if _DUAS_REGIOES in i.get("onde", "") else i
            for i in itens]


def referencias_para(regra: dict, modalidade: Optional[str], ramo: Optional[str] = None) -> tuple[list[dict], list[dict]]:
    """``(base_legal, jurisprudencia)`` da regra, só com o que vale para a modalidade e o ramo.

    Devolve os próprios objetos do catálogo, na ordem do catálogo: copie antes de alterar.
    """
    return ([b for b in regra.get("base_legal", []) if vale_para(b, modalidade, ramo)],
            [j for j in regra.get("jurisprudencia", []) if vale_para(j, modalidade, ramo)])


def nota_do_ramo(regra: dict, modalidade: Optional[str], ramo: Optional[str]) -> str:
    """Parágrafo adicional da regra para o leilão judicial daquele ramo (``""`` se não houver)."""
    notas = regra.get("notas_ramo")
    if modalidade != "judicial" or ramo not in RAMOS or not isinstance(notas, dict):
        return ""
    nota = notas.get(ramo)
    return nota if isinstance(nota, str) else ""


def texto_da_venda(regra: dict, campo: str, modalidade: Optional[str]) -> str:
    """``por_que_importa``, ``o_que_fazer``, ``em_resumo`` ou ``resumo`` (o "O que é" da tela) só com as
    partes que valem para a modalidade da venda.

    Entram as partes gerais (``modalidades`` nulo) e as da modalidade, na ordem do catálogo. Fica o
    texto inteiro quando a regra não vem dividida, quando a modalidade não é conhecida e quando
    nenhuma parte vale para ela (melhor mostrar tudo do que nada).
    """
    partes = regra.get(_PARTES[campo])
    if not partes or modalidade not in _MODALIDADES_CONHECIDAS:
        return regra.get(campo) or ""  # catálogo antigo pode não ter ``em_resumo`` nem ``resumo``
    return " ".join(p["texto"] for p in partes if _aplica(p, modalidade)) or regra.get(campo) or ""


def pendencia_em_markdown(frase: str) -> str:
    """Pendência do catálogo (frase simples) no formato do relatório em Markdown: ``[CONFIRMAR: frase]``.

    Na tela a frase aparece como está, sob o título "A confirmar antes de usar". No relatório
    para o advogado, cada pendência vai entre colchetes para não ser lida como afirmação.
    """
    texto = " ".join(str(frase).split())
    if texto.startswith("[") and texto.endswith("]"):
        return texto  # catálogo antigo: já veio marcado
    return f"[CONFIRMAR: {texto}]"
