"""Agrupa o mesmo imóvel anunciado por várias fontes.

Regras (em ordem de força):

0. mesmo ``id`` ou mesma URL (host em minúsculas, sem barra final; inclui as de ``outras_fontes``);
a. mesmo processo e mesma matrícula;
b. mesma matrícula e mesmo município;
c. mesmo processo e município, áreas com até 2% de diferença (ou ambas ausentes) e primeiras
   praças com até 1 dia de diferença (ou ausentes);
d. mesmo município, áreas com até 1% de diferença, mesma avaliação (até R$ 1) e datas de praça
   em comum.

Nada mais fraco que isso une registros. Além disso, para não juntar lotes diferentes:

- ordinais de cartório diferentes ("1º" e "2º") anulam a coincidência de matrícula;
- as regras c e d não unem registros da mesma fonte, nem com matrícula ou processo diferentes;
- pelas regras c e d, um registro que combina com dois outros incompatíveis entre si fica só.
"""
from __future__ import annotations

import copy
import json
import re
from collections import defaultdict
from dataclasses import fields
from datetime import date
from itertools import combinations
from typing import Iterable, Optional
from urllib.parse import urlsplit, urlunsplit

from .modelo import SINAIS, Imovel

PRIORIDADE_PADRAO = 50

_RE_ORDINAL = re.compile(r"(?<!\d)(\d{1,2})\s*(?:º|°|ª|\.º|o\b)")
_VAZIOS = (None, "", [])


def normalizar_url(url: Optional[str]) -> str:
    """URL sem espaços nas pontas, com esquema e host em minúsculas e sem barra final."""
    url = (url or "").strip()
    if not url:
        return ""
    p = urlsplit(url)
    # A Caixa é citada com o número do imóvel com ou sem zeros à esquerda (lista e agregadores).
    if p.netloc.lower() == "venda-imoveis.caixa.gov.br" and p.path.lower().endswith("/detalhe-imovel.asp"):
        numero = re.search(r"(?:^|&)hdnimovel=0*(\d+)(?:&|$)", p.query, re.IGNORECASE)
        if numero:
            return f"https://venda-imoveis.caixa.gov.br{p.path.lower()}?hdnimovel={numero.group(1)}"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), p.query, p.fragment))


def chave_matricula(matricula: Optional[str]) -> Optional[str]:
    if not matricula:
        return None
    digitos = re.sub(r"\D", "", matricula).lstrip("0")
    return digitos or matricula.strip().lower()


def _chave_processo(processo: Optional[str]) -> Optional[str]:
    return (re.sub(r"\D", "", processo) or None) if processo else None


def _cartorios_divergem(a: Imovel, b: Imovel) -> bool:
    ma = _RE_ORDINAL.search(a.cartorio or "")
    mb = _RE_ORDINAL.search(b.cartorio or "")
    return bool(ma and mb and int(ma.group(1)) != int(mb.group(1)))


def _datas(imovel: Imovel) -> set[date]:
    return {p.quando().date() for p in imovel.pracas if p.data}


def _diferentes(a: Optional[str], b: Optional[str]) -> bool:
    return a is not None and b is not None and a != b


def _areas_proximas(a: float, b: float, tolerancia: float) -> bool:
    return abs(a - b) <= tolerancia * max(a, b)


def _regra_forte(a: Imovel, b: Imovel) -> bool:
    """Regras a e b."""
    ma = chave_matricula(a.matricula)
    if ma is None or ma != chave_matricula(b.matricula) or _cartorios_divergem(a, b):
        return False
    pa = _chave_processo(a.processo)
    if pa is not None and pa == _chave_processo(b.processo):
        return True
    return a.ibge is not None and a.ibge == b.ibge


def _regra_fraca(a: Imovel, b: Imovel) -> bool:
    """Regras c e d."""
    if a.fonte == b.fonte or a.ibge is None or a.ibge != b.ibge:
        return False
    if _diferentes(chave_matricula(a.matricula), chave_matricula(b.matricula)):
        return False
    pa, pb = _chave_processo(a.processo), _chave_processo(b.processo)
    if _diferentes(pa, pb):
        return False
    datas_a, datas_b = _datas(a), _datas(b)

    if pa is not None and pa == pb:
        if a.area_ha is None or b.area_ha is None:
            areas = a.area_ha is None and b.area_ha is None
        else:
            areas = _areas_proximas(a.area_ha, b.area_ha, 0.02)
        primeiras = (not datas_a or not datas_b
                     or abs((min(datas_a) - min(datas_b)).days) <= 1)
        if areas and primeiras:
            return True

    return bool(
        a.area_ha and b.area_ha and a.area_ha > 0 and b.area_ha > 0
        and _areas_proximas(a.area_ha, b.area_ha, 0.01)
        and a.avaliacao is not None and b.avaliacao is not None
        and abs(a.avaliacao - b.avaliacao) <= 1
        and datas_a & datas_b)


class _Grupos:
    """União e busca; a raiz é sempre o menor índice, o que mantém o resultado estável."""

    def __init__(self, itens: list[Imovel]):
        self.pai = list(range(len(itens)))
        self.fontes = [{i.fonte} for i in itens]
        self.matriculas = [{chave_matricula(i.matricula)} - {None} for i in itens]
        self.processos = [{_chave_processo(i.processo)} - {None} for i in itens]

    def raiz(self, i: int) -> int:
        while self.pai[i] != i:
            self.pai[i] = self.pai[self.pai[i]]
            i = self.pai[i]
        return i

    def unir(self, i: int, j: int) -> None:
        a, b = sorted((self.raiz(i), self.raiz(j)))
        if a == b:
            return
        self.pai[b] = a
        for conjunto in (self.fontes, self.matriculas, self.processos):
            conjunto[a] |= conjunto[b]

    def matriculas_conflitam(self, a: int, b: int) -> bool:
        x, y = self.matriculas[a], self.matriculas[b]
        return bool(x and y and not x & y)

    def incompativeis(self, a: int, b: int) -> bool:
        """Grupos que as regras fracas não podem juntar."""
        pa, pb = self.processos[a], self.processos[b]
        return (bool(self.fontes[a] & self.fontes[b])
                or self.matriculas_conflitam(a, b)
                or bool(pa and pb and not pa & pb))


def _pares_por_chave(itens: list[Imovel]) -> tuple[list, list]:
    """Pares obrigatórios (regra 0) e pares candidatos às demais regras, sem comparar tudo."""
    iguais: dict = defaultdict(list)
    candidatos: dict = defaultdict(list)
    por_ibge: dict = defaultdict(list)
    for k, i in enumerate(itens):
        iguais["id", i.id].append(k)
        # Inclui as cópias que o próprio adaptador já reuniu em ``outras_fontes``.
        for url in sorted({normalizar_url(u) for u in [i.url, *(o.get("url") for o in i.outras_fontes)]} - {""}):
            iguais["url", url].append(k)
        if _chave_processo(i.processo):
            candidatos["processo", _chave_processo(i.processo)].append(k)
        if chave_matricula(i.matricula) and i.ibge is not None:
            candidatos["matricula", chave_matricula(i.matricula), i.ibge].append(k)
        if i.ibge is not None and i.avaliacao is not None:
            por_ibge[i.ibge].append((i.avaliacao, k))

    obrigatorios = [(g[0], k) for g in iguais.values() for k in g[1:]]
    pares = {par for g in candidatos.values() for par in combinations(g, 2)}
    for lista in por_ibge.values():
        lista.sort()
        for posicao, (valor, k) in enumerate(lista):
            for outro, j in lista[posicao + 1:]:
                if outro - valor > 1:
                    break
                pares.add((min(k, j), max(k, j)))
    return sorted(obrigatorios), sorted(pares)


def _agrupar(itens: list[Imovel]) -> list[list[Imovel]]:
    grupos = _Grupos(itens)
    obrigatorios, pares = _pares_por_chave(itens)
    for i, j in obrigatorios:
        grupos.unir(i, j)
    for i, j in pares:
        if _regra_forte(itens[i], itens[j]):
            a, b = grupos.raiz(i), grupos.raiz(j)
            if not grupos.matriculas_conflitam(a, b):
                grupos.unir(a, b)

    fracos = []
    vizinhos: dict[int, set[int]] = defaultdict(set)
    for i, j in pares:
        a, b = grupos.raiz(i), grupos.raiz(j)
        if a != b and _regra_fraca(itens[i], itens[j]) and not grupos.incompativeis(a, b):
            fracos.append((a, b))
            vizinhos[a].add(b)
            vizinhos[b].add(a)
    ambiguos = {
        g for g, lado in vizinhos.items()
        if any(grupos.incompativeis(a, b) for a, b in combinations(sorted(lado), 2))
    }
    for a, b in fracos:
        if a in ambiguos or b in ambiguos:
            continue
        ra, rb = grupos.raiz(a), grupos.raiz(b)
        if ra != rb and not grupos.incompativeis(ra, rb):
            grupos.unir(ra, rb)

    resultado: dict[int, list[Imovel]] = defaultdict(list)
    for k, imovel in enumerate(itens):
        resultado[grupos.raiz(k)].append(imovel)
    return list(resultado.values())


# ----- fusão ------------------------------------------------------------------

# Campos que só fazem sentido juntos: (campo que decide, campos copiados do mesmo registro).
_BLOCOS = (
    ("lat", ("lat", "lon", "geo_precisao")),
    ("ibge", ("ibge", "municipio", "dist_capital_km", "mesorregiao")),
    ("area_ha", ("area_ha", "area_texto")),
    ("matricula", ("matricula", "cartorio")),
    ("pracas", ("pracas", "proxima_data", "lance_min")),
    ("nota", ("nota", "nota_fatores")),
)
_NUNCA = {"id", "fonte", "url", "outras_fontes", "fotos", "docs", "sinais",
          "desagio_pct", "preco_ha"}


def _vazio(valor) -> bool:
    return valor in _VAZIOS


def _herdar_bloco(nome_decisor: str, campos: tuple, base: Imovel, outros: list[Imovel]) -> None:
    if _vazio(getattr(base, nome_decisor)):
        for doador in outros:
            if not _vazio(getattr(doador, nome_decisor)):
                for campo in campos:
                    valor = getattr(doador, campo)
                    if not _vazio(valor):
                        setattr(base, campo, copy.deepcopy(valor))
                return


def _lances(imovel: Imovel) -> set[float]:
    return {round(p.lance_min, 2) for p in imovel.pracas if p.lance_min is not None}


def _herdar_datas(base: Imovel, outros: list[Imovel]) -> None:
    """Praças sem data dão lugar às de um doador com data, se os valores forem compatíveis.

    É o caso da lista da Caixa (preço sem data) e do agregador que informa o encerramento.
    """
    if not base.pracas or any(p.data for p in base.pracas):
        return
    for doador in outros:
        if (doador.status == base.status and any(p.data for p in doador.pracas)
                and _lances(base) <= _lances(doador)):
            for campo in ("pracas", "proxima_data", "lance_min"):
                setattr(base, campo, copy.deepcopy(getattr(doador, campo)))
            return


def fundir_campos(base: Imovel, outros: Iterable[Imovel]) -> Imovel:
    """Completa em ``base`` (alterando-o) os campos ausentes, na ordem dos doadores.

    Não mexe em id, fonte, url nem em ``outras_fontes``. Também é usada pelo repositório para
    não perder dados de uma fonte que falhou.
    """
    outros = list(outros)
    if not outros:
        return base
    antes = (base.lance_min, base.avaliacao, base.area_ha)

    _herdar_datas(base, outros)
    for decisor, campos in _BLOCOS:
        _herdar_bloco(decisor, campos, base, outros)
    if base.lance_min is None and not base.pracas:  # venda sem praças, com preço só no doador
        base.lance_min = next((o.lance_min for o in outros if o.lance_min is not None), None)
    if base.matricula and not base.cartorio:
        for doador in outros:
            if doador.cartorio and chave_matricula(doador.matricula) == chave_matricula(base.matricula):
                base.cartorio = doador.cartorio
                break

    em_bloco = {campo for _, campos in _BLOCOS for campo in campos}
    for f in fields(Imovel):
        if f.name not in _NUNCA and f.name not in em_bloco and _vazio(getattr(base, f.name)):
            _herdar_bloco(f.name, (f.name,), base, outros)
    if base.modalidade == "outro":
        base.modalidade = next((o.modalidade for o in outros if o.modalidade != "outro"), "outro")

    for doador in outros:
        base.fotos += [x for x in doador.fotos if x not in base.fotos]
        urls = {d.url for d in base.docs}
        for doc in doador.docs:
            if doc.url not in urls:
                base.docs.append(copy.deepcopy(doc))
                urls.add(doc.url)

    # Nenhum alerta pode se perder: os sinais são a união de todos os anúncios. Se isso traz um
    # alerta novo, a nota (e sua explicação) passa a ser a menor do grupo.
    todos = set(base.sinais).union(*(set(o.sinais) for o in outros))
    if todos - set(base.sinais):
        menor = min((o for o in outros if o.nota is not None), key=lambda o: o.nota, default=None)
        if menor is not None and base.nota is not None and menor.nota < base.nota:
            base.nota = menor.nota
            base.nota_fatores = copy.deepcopy(menor.nota_fatores)
    base.sinais = sorted(todos, key=lambda s: (SINAIS.index(s) if s in SINAIS else len(SINAIS), s))

    if (base.lance_min, base.avaliacao, base.area_ha) != antes:
        if base.lance_min is not None and base.avaliacao and base.avaliacao > 0:
            base.desagio_pct = round((1 - base.lance_min / base.avaliacao) * 100)
        if base.lance_min is not None and base.area_ha and base.area_ha > 0:
            base.preco_ha = round(base.lance_min / base.area_ha, 2)
    return base


def _fundir(grupo: list[Imovel]) -> Imovel:
    if len(grupo) == 1:
        return grupo[0]
    principal = copy.deepcopy(grupo[0])
    outros = grupo[1:]
    fundir_campos(principal, outros)

    entradas: dict[tuple, dict] = {}
    for registro in grupo:
        proprias = [{"fonte": registro.fonte, "url": registro.url, "id": registro.id}]
        for entrada in proprias + registro.outras_fontes:
            chave = (entrada.get("fonte") or "", entrada.get("id") or "", entrada.get("url") or "")
            if entrada.get("id") != principal.id:
                entradas[chave] = dict(entrada)
    principal.outras_fontes = [entradas[c] for c in sorted(entradas)]
    return principal


def _completude(imovel: Imovel) -> int:
    return sum(not _vazio(getattr(imovel, f.name)) for f in fields(Imovel))


def deduplicar(imoveis: list[Imovel], prioridades: dict[str, int]) -> list[Imovel]:
    """Devolve um registro por imóvel, ordenado por id, sem alterar a entrada.

    O principal é o da fonte de menor prioridade; no empate, o mais completo e depois o id.
    """
    ordenados = sorted(imoveis, key=lambda i: (
        prioridades.get(i.fonte, PRIORIDADE_PADRAO),
        -_completude(i),
        i.id,
        json.dumps(i.para_dict(), sort_keys=True, ensure_ascii=False),
    ))
    return sorted((_fundir(g) for g in _agrupar(ordenados)), key=lambda i: i.id)
