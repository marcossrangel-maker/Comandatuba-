"""Piso de segurança da leitura de risco.

A leitura de anúncios e documentos ganha, a cada correção, regras que calam alarmes falsos. Cada regra dessas
pode, numa redação que ninguém testou, calar um risco verdadeiro, e esconder risco é o erro mais caro para quem
vai dar lance. Este módulo impede isso por construção: a leitura anterior (cópia congelada em
``garimpo.anterior``) é refeita ao lado da leitura viva, e as duas são combinadas assim:

- **risco vale a união**: o que qualquer uma das duas leituras acusa aparece. O que só a anterior acusa sai
  com certeza "baixa" ("A confirmar:"); o que ela dava só em tese continua em tese. O sinal que a leitura viva
  rebaixou para "em tese" e a anterior afirmava volta a "baixa" (a tese tiraria o vermelho);
- **fato favorável vale a interseção**: o imóvel só sai "desocupado" quando as duas leituras concordam, e um
  ônus só sai da lista quando nenhuma das duas o lista (o que só a anterior lista volta marcado "a confirmar").

A união nunca apaga o que a leitura viva acusa. Se a leitura anterior falhar, vale a leitura viva sozinha.

``GARIMPO_SEM_PISO=1`` (ou ``piso.ATIVO = False``) desliga a combinação, para medir a leitura viva sozinha.
"""
from __future__ import annotations

import dataclasses
import logging
import os
import re
from typing import Any, Iterable, Optional

from .modelo import SINAIS

__all__ = [
    "ATIVO", "MARCA_DE_ONUS", "completar_extracao", "ocupacao_do_anuncio", "sinais_do_anuncio",
    "so_da_leitura_anterior", "trechos_do_anuncio", "unir",
]

ATIVO = os.environ.get("GARIMPO_SEM_PISO", "") != "1"

_LOG = logging.getLogger(__name__)
MARCA_DE_ONUS = "a confirmar"
_MAX_EVIDENCIAS_DE_ONUS = 12
_RE_ATO = re.compile(r"\b(?:R|Av)\.\d+")
# como cada ponto é dito no aviso do documento (o motor tem a sua própria tabela para os achados)
_NOMES = {
    "fracao_ideal": "venda de fração ideal",
    "direitos_possessorios": "venda de posse ou de direitos",
    "nua_propriedade": "nua-propriedade ou usufruto",
    "maior_area": "parte de área maior",
    "condominio_rural": "lote em condomínio ou loteamento de chácaras",
    "sem_matricula": "falta de matrícula",
    "sem_georreferenciamento": "falta de georreferenciamento",
    "passivo_ambiental": "pendência ambiental",
    "debitos_arrematante": "débitos por conta de quem arrematar",
    "indisponibilidade": "indisponibilidade de bens",
    "penhoras_multiplas": "outras penhoras, hipoteca ou outros credores",
    "recurso_pendente": "recurso, embargos ou ação pendente",
    "ocupado": "imóvel ocupado",
    "arrendamento": "arrendamento, parceria ou comodato",
    "onus": "ônus que a lista atual não traz",
}


def _falhou(onde: str) -> None:
    _LOG.warning("piso de segurança: a leitura anterior falhou (%s); vale a leitura atual", onde, exc_info=True)


# --------------------------------------------------------------------------- #
# Anúncio (coletor)
# --------------------------------------------------------------------------- #

def ocupacao_do_anuncio(nova: Optional[str], texto: Any) -> Optional[str]:
    """Combina ``nova`` (a leitura viva do texto) com a leitura anterior.

    "ocupado" vale se qualquer uma o diz; "desocupado", só se as duas concordam.
    """
    if not ATIVO or nova == "ocupado":
        return nova
    try:
        from .anterior import texto as _ant

        antes = _ant.detectar_ocupacao(texto)
    except Exception:
        _falhou("ocupação do anúncio")
        return nova
    if antes == "ocupado":
        return "ocupado"
    return nova if nova == antes else None


def sinais_do_anuncio(novos: list[str], titulo: str, descricao: str = "", tipo: Optional[str] = None) -> list[str]:
    """Os sinais da leitura viva mais os que só a leitura anterior acende, na ordem de ``modelo.SINAIS``."""
    if not ATIVO:
        return novos
    try:
        from .anterior import enriquecer as _ant

        antes = _ant.detectar_sinais(titulo, descricao, tipo)
    except Exception:
        _falhou("sinais do anúncio")
        return novos
    if all(s in novos for s in antes):
        return novos
    juntos = set(novos) | set(antes)
    return [s for s in SINAIS if s in juntos]


def trechos_do_anuncio(trechos: dict[str, str], sinais: Iterable[str], titulo: str, descricao: str = "",
                       tipo: Optional[str] = None) -> dict[str, str]:
    """Completa ``trechos`` com o trecho que a leitura anterior dá aos sinais que a viva não explica."""
    sinais = list(sinais)
    faltam = [s for s in sinais if s not in trechos]
    if not ATIVO or not faltam:
        return trechos
    try:
        from .anterior import enriquecer as _ant

        antes = _ant.trechos_dos_sinais(faltam, titulo, descricao, tipo)
    except Exception:
        _falhou("trechos do anúncio")
        return trechos
    if not antes:
        return trechos
    juntos = {**antes, **trechos}
    return {s: juntos[s] for s in sinais if s in juntos}


def so_da_leitura_anterior(sinais: Iterable[Any], titulo: Any, descricao: Any, tipo: Any = None) -> set[str]:
    """Dos ``sinais`` guardados no anúncio, os que só a leitura anterior acende no texto guardado.

    Serve à análise: o sinal que o coletor marcou vale como afirmação, salvo quando só a leitura anterior o
    sustenta no texto guardado; aí ele sai "A confirmar:". O que nenhuma das duas acende nesse texto (veio da
    fonte, ou do texto antes do corte) fica de fora deste conjunto e continua afirmado.
    """
    sinais = [s for s in sinais if isinstance(s, str)]
    if not ATIVO or not sinais:
        return set()
    titulo = titulo if isinstance(titulo, str) else ""
    descricao = descricao if isinstance(descricao, str) else ""
    tipo = tipo if isinstance(tipo, str) else None
    try:
        from . import enriquecer as _viva
        from . import texto as _txt
        from .anterior import enriquecer as _ant
        from .anterior import texto as _ant_txt

        vivos = set(_viva.sinais_lidos(titulo, descricao, tipo))
        antes = set(_ant.detectar_sinais(titulo, descricao, tipo))
        inteiro = " . ".join(t for t in (titulo, descricao) if t)
        if "ocupado" in sinais and _ant_txt.detectar_ocupacao(inteiro) == "ocupado":
            antes.add("ocupado")
            if _txt.ocupacao_lida(inteiro) == "ocupado":
                vivos.add("ocupado")
    except Exception:
        _falhou("sinais guardados no anúncio")
        return set()
    return {s for s in sinais if s in antes and s not in vivos}


# --------------------------------------------------------------------------- #
# Documento (edital, matrícula, laudo) e texto do anúncio relido na análise
# --------------------------------------------------------------------------- #

def _chave_do_onus(frase: str) -> tuple[str, frozenset]:
    """("penhora", {"Av.5"}) de "Penhora (Av.5, em favor do exequente)"."""
    return frase.split(" (")[0].strip().lower(), frozenset(_RE_ATO.findall(frase))


def _marcar_onus(frase: str) -> str:
    if frase.endswith(")") and " (" in frase:
        return f"{frase[:-1]}, {MARCA_DE_ONUS})"
    return f"{frase} ({MARCA_DE_ONUS})"


def _onus_que_faltam(novos: list[str], antigos: list[str]) -> list[str]:
    chaves = [_chave_do_onus(f) for f in novos]
    faltam = []
    for frase in antigos:
        rotulo, atos = _chave_do_onus(frase)
        mesmos = [a for r, a in chaves if r == rotulo]
        # o mesmo ato já está na lista; a menção sem ato é coberta por qualquer ônus do mesmo tipo
        if any(atos & a for a in mesmos) or (not atos and mesmos):
            continue
        faltam.append(frase)
    return faltam


def unir(nova: Any, antiga: Any) -> list[str]:
    """Acrescenta a ``nova`` (extração viva) o risco que só ``antiga`` afirma e tira o favorável sem acordo.

    Devolve o que mudou: nomes de sinais, "onus" e "desocupado".
    """
    from .dd.extrair import Evidencia

    def copiar(evidencias: Any) -> list:
        return [Evidencia(e.trecho, e.fonte, e.url) for e in evidencias or []]

    mudou: list[str] = []
    for sinal in (s for s in SINAIS if s in antiga.sinais):
        antes = antiga.certeza_sinais.get(sinal, "baixa")
        if sinal not in nova.sinais:
            nova.sinais.add(sinal)
            nova.certeza_sinais[sinal] = "tese" if antes == "tese" else "baixa"
            nova.evidencias_sinais[sinal] = copiar(antiga.evidencias_sinais.get(sinal))
            if antes != "tese":
                mudou.append(sinal)
        elif nova.certeza_sinais.get(sinal) == "tese" and antes != "tese":
            nova.certeza_sinais[sinal] = "baixa"
            mudou.append(sinal)

    if nova.fatos.get("ocupacao") == "desocupado" and antiga.fatos.get("ocupacao") != "desocupado":
        del nova.fatos["ocupacao"]
        nova.evidencias.pop("ocupacao", None)
        if "ocupado" not in mudou:
            mudou.append("desocupado")

    novos = list(nova.fatos.get("onus") or [])
    faltam = _onus_que_faltam(novos, list(antiga.fatos.get("onus") or []))
    if faltam:
        nova.fatos["onus"] = novos + [_marcar_onus(f) for f in faltam]
        evidencias = list(nova.evidencias.get("onus") or [])
        vistos = {e.trecho for e in evidencias}
        evidencias += [e for e in copiar(antiga.evidencias.get("onus")) if e.trecho not in vistos]
        nova.evidencias["onus"] = evidencias[:_MAX_EVIDENCIAS_DE_ONUS]
        mudou.append("onus")
    return mudou


def _leilao_para_a_anterior(ant: Any, leilao: Any) -> Any:
    """O mesmo contexto do leilão, na classe da leitura anterior (só os campos que ela conhece)."""
    if leilao is None:
        return None
    campos = [c.name for c in dataclasses.fields(ant.Leilao) if hasattr(leilao, c.name)]
    return ant.Leilao(**{c: getattr(leilao, c) for c in campos})


def _aviso(mudou: list[str]) -> str:
    acusava = [_NOMES.get(m, m) for m in mudou if m != "desocupado"]
    frases = []
    if acusava:
        frases.append(f"a leitura anterior deste texto acusava {', '.join(acusava)} e a atual não; "
                      "o ponto foi mantido como \"a confirmar\"")
    if "desocupado" in mudou:
        frases.append("só a leitura atual deu o imóvel como desocupado; sem o acordo da leitura anterior, "
                      "isso não foi afirmado")
    return "Piso de segurança: " + "; ".join(frases) + ". Confira o trecho."


def completar_extracao(nova: Any, doc: Any, tipo: str, *, titulo: Optional[str] = None, url: Optional[str] = None,
                       alvo: Any = None, leilao: Any = None) -> list[str]:
    """Relê ``doc`` com a leitura anterior e combina as duas em ``nova``. Devolve o que mudou."""
    if not ATIVO or doc is None or getattr(doc, "erro", None) or not getattr(doc, "paginas", None):
        return []
    try:
        from .anterior import extrair as _ant

        antiga = _ant.extrair(doc, tipo, titulo=titulo, url=url, alvo=alvo, leilao=_leilao_para_a_anterior(_ant, leilao))
        mudou = unir(nova, antiga)
    except Exception:
        _falhou("documento")
        return []
    if mudou:
        nova.avisar(_aviso(mudou))
    return mudou
