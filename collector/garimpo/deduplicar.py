"""Agrupa o mesmo imóvel anunciado em vários sites (ou repetido no mesmo site).

Um cartão do app é uma venda de um bem. "Site" é o endereço em que o anúncio está (o host da
URL, sem "www."), não o agregador de onde o registro veio: dois anúncios do mesmo leiloeiro
recebidos por agregadores diferentes são do mesmo site.

Regras, em ordem de força:

0. mesmo ``id`` ou mesma URL (host em minúsculas, sem barra final). Uma URL que um anúncio
   cita em ``outras_fontes`` vale como a mesma coisa, salvo matrícula ou processo divergentes;
r. réplica no mesmo site: mesmo município, mesmo lance mínimo (ao centavo), mesmas praças
   (datas e valores) e, se os dois informam, mesma avaliação e mesma área (0,5%). Vindo os dois
   do mesmo agregador, o título também tem de ser igual; de agregadores diferentes, os dois
   precisam informar a área. É o caso das redes de leiloeiros que repetem o lote em vários
   endereços;
a. sites diferentes, mesmo processo e mesma matrícula;
b. sites diferentes, mesma matrícula e mesmo município;
c. sites diferentes, mesmo processo e município, áreas com até 2% de diferença (ou ambas
   ausentes) e primeiras praças com até 1 dia de diferença (ou ausentes);
d. sites diferentes, mesmo município, áreas com até 1% de diferença, mesma avaliação (até
   R$ 1) e datas de praça em comum;
e. sites diferentes, mesmo município, áreas com até 0,5% de diferença, mesma avaliação ou mesmo
   lance da primeira praça (ao centavo) e próxima praça no mesmo dia;
f. sites diferentes, mesmo município, áreas com até 0,5% de diferença e mesmo lance mínimo
   vigente (ao centavo);
g. sites diferentes, mesmo município, áreas iguais (0,05%) escritas com 4 ou mais algarismos
   significativos, quando um dos anúncios não traz preço algum (linha de portal sem valores);
h. mesma matrícula, no mesmo cartório ou no mesmo município, áreas com até 0,5% de diferença, leilão
   no mesmo dia e a mesma situação, ainda que o processo e o preço sejam outros e que o site seja o
   mesmo. É o lote repetido em duas execuções contra o mesmo dono: vendido um, o outro é fechado.
   Não vale entre partes ideais que possam ser de pessoas diferentes nem entre porções diferentes
   da mesma matrícula (ver ``_mesmo_objeto``).

Nada mais fraco que isso une registros. Para não juntar lotes ou vendas diferentes:

- dois anúncios do mesmo site só se unem pelas regras 0, r e h; e dois grupos que tenham anúncios
  do mesmo site não se unem pelas demais (se fossem o mesmo lote, a regra r os teria unido);
- matrículas diferentes, ou (salvo na regra h) processos diferentes, desmentem qualquer coincidência;
- com a mesma matrícula, área com mais de 5% de diferença indica partes diferentes; e, quando
  os anúncios não são do mesmo processo, também a falta de qualquer valor em comum (lance de
  alguma praça ou avaliação, com até 2% de diferença);
- ordinais de cartório diferentes ("1º" e "2º") anulam a coincidência de matrícula;
- um registro que combina com dois outros incompatíveis entre si fica só.

Os registros que continuam separados mas têm a mesma matrícula no mesmo município (outra data,
outra parte ou outra venda do mesmo bem) ficam ligados em ``relacionados``.

Quando os anúncios unidos dizem municípios diferentes, vale o que o texto liga à localização do
imóvel ("situado em", "no município de"): alguns sites põem a comarca no campo da cidade.
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import fields
from datetime import date
from itertools import combinations
from typing import Callable, Collection, Iterable, Optional
from urllib.parse import urlsplit, urlunsplit

from . import municipios
from .modelo import BRT, SINAIS, Imovel, de_iso
from .texto import sem_acento

PRIORIDADE_PADRAO = 50
# Com a mesma matrícula, diferença acima disto indica lotes (ou partes) diferentes.
TOLERANCIA_LANCE_MATRICULA = 0.02
TOLERANCIA_AREA_MATRICULA = 0.05
TOLERANCIA_AREA_DUPLICATA = 0.005
# Regra g: a área só identifica o imóvel quando é escrita com precisão e coincide de verdade.
TOLERANCIA_AREA_EXATA = 0.0005
ALGARISMOS_AREA_EXATA = 4
# Regra h: avaliações do mesmo bem em processos diferentes variam, mas não passam disto. Abaixo, é
# provável que um dos anúncios venda só uma parte.
RAZAO_MINIMA_DE_AVALIACAO = 0.6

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


def site_da_url(url: Optional[str]) -> str:
    """Host da URL em minúsculas e sem "www."; vazio quando não há URL aproveitável."""
    host = urlsplit((url or "").strip()).netloc.lower()
    host = host.rsplit("@", 1)[-1].split(":", 1)[0]
    return host[4:] if host.startswith("www.") else host


_NOMES_DE_SITE = {
    "venda-imoveis.caixa.gov.br": "Caixa",
    "comprei.pgfn.gov.br": "Comprei (PGFN)",
    "superbid.net": "Superbid",
    "megaleiloes.com.br": "Mega Leilões",
    "leiloesjudiciais.com.br": "Leilões Judiciais",
    "grupolance.com.br": "Grupo Lance",
    "portalzuk.com.br": "Portal Zuk",
    "leilaovip.com.br": "Leilão VIP",
    "d1lance.com.br": "D1Lance",
    "frazaoleiloes.com.br": "Frazão Leilões",
    "sodresantoro.com.br": "Sodré Santoro",
    "kwara.com.br": "Kwara",
}


def nome_do_site(url: Optional[str]) -> str:
    """Nome legível do site de um anúncio; para site fora da lista, o próprio endereço (host)."""
    host = site_da_url(url)
    for dominio, nome in _NOMES_DE_SITE.items():
        if host == dominio or host.endswith(f".{dominio}"):
            return nome
    return host or "site não informado"


def site_do_anuncio(imovel: Imovel) -> str:
    """Site em que o anúncio está publicado; sem URL, o próprio adaptador."""
    return site_da_url(imovel.url) or f"fonte:{imovel.fonte}"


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


def _proximos(a: float, b: float, tolerancia: float) -> bool:
    """Diferença relativa ao maior valor dentro da tolerância."""
    return abs(a - b) <= tolerancia * max(a, b)


def _valores(imovel: Imovel) -> set[float]:
    """Todos os valores que o anúncio mostra: lance vigente, lance de cada praça e avaliação."""
    valores = {imovel.lance_min, imovel.avaliacao} | {p.lance_min for p in imovel.pracas}
    return {v for v in valores if v}


def _valores_compativeis(a: Imovel, b: Imovel) -> bool:
    """Algum valor em comum (até 2%), ou um dos anúncios sem valor nenhum.

    Cada site mostra a praça que quiser: um traz a 1ª pelo valor da avaliação e outro só a 2ª.
    """
    va, vb = _valores(a), _valores(b)
    if not va or not vb:
        return True
    return any(_proximos(x, y, TOLERANCIA_LANCE_MATRICULA) for x in va for y in vb)


def _lotes_diferentes(a: Imovel, b: Imovel) -> bool:
    """Mesma matrícula, mas os números dizem que o que se vende não é a mesma coisa."""
    matricula = chave_matricula(a.matricula)
    if matricula is None or matricula != chave_matricula(b.matricula):
        return False
    if a.area_ha and b.area_ha and not _proximos(a.area_ha, b.area_ha, TOLERANCIA_AREA_MATRICULA):
        return True
    pa = _chave_processo(a.processo)
    if pa is not None and pa == _chave_processo(b.processo):
        return False  # a mesma execução: os valores só divergem porque as praças mostradas divergem
    return not _valores_compativeis(a, b)


def _lance_da_primeira(imovel: Imovel) -> Optional[float]:
    return next((p.lance_min for p in imovel.pracas if p.n == 1), None)


def _mesmo_valor(a: Optional[float], b: Optional[float]) -> bool:
    """Iguais ao centavo; valor ausente não é igual a nada."""
    return a is not None and b is not None and round(a, 2) == round(b, 2)


def _dia_da_proxima(imovel: Imovel) -> Optional[date]:
    quando = de_iso(imovel.proxima_data) if imovel.proxima_data else None
    return quando.astimezone(BRT).date() if quando else None


def _pracas_resumidas(imovel: Imovel) -> list[tuple]:
    return sorted(
        (p.n, p.quando().astimezone(BRT).date().isoformat() if p.data else "",
         None if p.lance_min is None else round(p.lance_min, 2))
        for p in imovel.pracas)


def _algarismos_significativos(valor: float) -> int:
    """Quantos algarismos a área usa (13,911 tem 5; 3,0 tem 1; 0,25 tem 2)."""
    return len(f"{valor:.4f}".rstrip("0").replace(".", "").lstrip("0"))


def _sem_preco(imovel: Imovel) -> bool:
    return imovel.lance_min is None and not any(p.lance_min for p in imovel.pracas)


def _desmentidos(a: Imovel, b: Imovel) -> bool:
    """Matrícula ou processo diferentes: não são a mesma venda do mesmo bem."""
    return (_diferentes(chave_matricula(a.matricula), chave_matricula(b.matricula))
            or _diferentes(_chave_processo(a.processo), _chave_processo(b.processo)))


def _replica(a: Imovel, b: Imovel) -> bool:
    """Regra r: o mesmo anúncio repetido no mesmo site."""
    if site_do_anuncio(a) != site_do_anuncio(b) or a.ibge is None or a.ibge != b.ibge:
        return False
    if _desmentidos(a, b) or _cartorios_divergem(a, b):
        return False
    if not _mesmo_valor(a.lance_min, b.lance_min) or _pracas_resumidas(a) != _pracas_resumidas(b):
        return False
    if a.avaliacao is not None and b.avaliacao is not None and not _mesmo_valor(a.avaliacao, b.avaliacao):
        return False
    if bool(a.area_ha) != bool(b.area_ha):
        return False
    if a.area_ha and not _proximos(a.area_ha, b.area_ha, TOLERANCIA_AREA_DUPLICATA):
        return False
    if a.fonte == b.fonte:
        # O agregador listou os dois em separado: só são réplicas se o título também for o mesmo.
        return sem_acento(a.titulo) == sem_acento(b.titulo)
    return bool(a.area_ha)


def _duplicata_evidente(a: Imovel, b: Imovel) -> bool:
    """Regra e. Quem chama já conferiu sites, município, matrícula e processo."""
    if not (a.area_ha and b.area_ha and a.area_ha > 0 and b.area_ha > 0
            and _proximos(a.area_ha, b.area_ha, TOLERANCIA_AREA_DUPLICATA)):
        return False
    if not (_mesmo_valor(a.avaliacao, b.avaliacao)
            or _mesmo_valor(_lance_da_primeira(a), _lance_da_primeira(b))):
        return False
    dia = _dia_da_proxima(a)
    return dia is not None and dia == _dia_da_proxima(b) and not _cartorios_divergem(a, b)


def _mesma_area_e_lance(a: Imovel, b: Imovel) -> bool:
    """Regra f. Quem chama já conferiu sites, município, matrícula e processo."""
    return bool(a.area_ha and b.area_ha
                and _proximos(a.area_ha, b.area_ha, TOLERANCIA_AREA_DUPLICATA)
                and _mesmo_valor(a.lance_min, b.lance_min) and not _cartorios_divergem(a, b))


def _mesma_area_exata(a: Imovel, b: Imovel) -> bool:
    """Regra g. Quem chama já conferiu sites, município, matrícula e processo."""
    return bool(a.area_ha and b.area_ha
                and min(_algarismos_significativos(a.area_ha),
                        _algarismos_significativos(b.area_ha)) >= ALGARISMOS_AREA_EXATA
                and _proximos(a.area_ha, b.area_ha, TOLERANCIA_AREA_EXATA)
                and (_sem_preco(a) or _sem_preco(b)))


def _regra_forte(a: Imovel, b: Imovel) -> bool:
    """Regras a e b."""
    if site_do_anuncio(a) == site_do_anuncio(b):
        return False
    ma = chave_matricula(a.matricula)
    if ma is None or ma != chave_matricula(b.matricula) or _cartorios_divergem(a, b):
        return False
    pa, pb = _chave_processo(a.processo), _chave_processo(b.processo)
    if pa is not None and pa == pb:
        return True
    return not _diferentes(pa, pb) and a.ibge is not None and a.ibge == b.ibge


def _regra_fraca(a: Imovel, b: Imovel) -> bool:
    """Regras c a g."""
    if site_do_anuncio(a) == site_do_anuncio(b) or a.ibge is None or a.ibge != b.ibge:
        return False
    if _desmentidos(a, b):
        return False
    pa, pb = _chave_processo(a.processo), _chave_processo(b.processo)
    datas_a, datas_b = _datas(a), _datas(b)

    if pa is not None and pa == pb:
        if a.area_ha is None or b.area_ha is None:
            areas = a.area_ha is None and b.area_ha is None
        else:
            areas = _proximos(a.area_ha, b.area_ha, 0.02)
        primeiras = (not datas_a or not datas_b
                     or abs((min(datas_a) - min(datas_b)).days) <= 1)
        if areas and primeiras:
            return True

    if (a.area_ha and b.area_ha and a.area_ha > 0 and b.area_ha > 0
            and _proximos(a.area_ha, b.area_ha, 0.01)
            and a.avaliacao is not None and b.avaliacao is not None
            and abs(a.avaliacao - b.avaliacao) <= 1
            and datas_a & datas_b):
        return True
    return _duplicata_evidente(a, b) or _mesma_area_e_lance(a, b) or _mesma_area_exata(a, b)


# ----- regra h: o mesmo bem em lotes de processos diferentes --------------------

_SINAIS_DO_OBJETO = ("fracao_ideal", "nua_propriedade", "direitos_possessorios")
_RE_PARTE = re.compile(r"\b(?:partes?|frac(?:ao|oes)|metades?)\s+idea(?:l|is)\b|\bquotas?[\s-]+partes?\b|\bquinha?(?:o|oes)\b")
_RE_PERCENTUAL = re.compile(r"(?<![\d.,])(\d{1,2}(?:[.,]\d+)?)\s*(?:%|por\s+cento)")
_RE_ORDINARIA = re.compile(r"(?<![\d/])(\d{1,2})\s*/\s*(\d{1,3})(?![\d/])")
_RE_MEIO_A_MEIO = re.compile(r"\bmetade\b")
# "gleba B", "quinhão 2", "quadra C": a porção do todo que está à venda. "Lote 03" é a ordem no leilão.
_RE_PORCAO = re.compile(
    r"\b(gleba|quinhao|quadra|chacara|sitio|area|parte|unidade|remanescente)\s+(?:n[.º°o]*\s*)?([\"“']?)"
    r"([a-z]|\d{1,3}|[ivx]{1,5})\b(?![.,/]\d|\s*(?:%|ha\b|m2|m²|hectares?|alqueires?))", re.IGNORECASE
)
_PALAVRAS_DE_UMA_LETRA = frozenset("aeo")  # "gleba e casa", "área a desmembrar": só maiúsculas dão nome à porção
_RE_NUMERO_OU_DATA = re.compile(r"r\$\s*[\d.,]+|\d[\d./:-]*\d|\d")
_PALAVRAS_DE_CARTORIO = frozenset(
    "ri cri sri srgi cartorio oficio oficial serventia registro geral imobiliario imoveis imovel de do da dos das e "
    "comarca municipio cidade local sp anexo anexos o a".split())


def _texto_de(imovel: Imovel) -> str:
    return sem_acento(f"{imovel.titulo} . {imovel.descricao}")


def _percentuais(texto: str) -> set[float]:
    achados = {round(float(p.replace(",", ".")), 2) for p in _RE_PERCENTUAL.findall(texto)}
    achados |= {round(100 * int(n) / int(d), 2) for n, d in _RE_ORDINARIA.findall(texto) if 0 < int(n) < int(d)}
    return achados | ({50.0} if _RE_MEIO_A_MEIO.search(texto) else set())


def _partes_ideais(texto: str) -> set[float]:
    """Percentuais escritos perto de "parte ideal" ou "fração ideal"."""
    achados: set[float] = set()
    for m in _RE_PARTE.finditer(texto):
        achados |= _percentuais(texto[max(0, m.start() - 40):m.end() + 70])
    return achados


def _porcoes(imovel: Imovel) -> dict[str, set[str]]:
    """``{"gleba": {"b"}}``: o nome da porção que o anúncio diz vender."""
    decomposto = unicodedata.normalize("NFD", f"{imovel.titulo} . {imovel.descricao}")
    texto = "".join(c for c in decomposto if not unicodedata.combining(c))
    achadas: dict[str, set[str]] = defaultdict(set)
    for nome, aspas, qual in _RE_PORCAO.findall(texto):
        if aspas or qual not in _PALAVRAS_DE_UMA_LETRA:
            achadas[nome.lower()].add(qual.lower())
    return achadas


def _sem_numeros(texto: str) -> str:
    """O texto sem valores, datas e números: o que resta tem de ser igual em lotes de parte ideal."""
    return " ".join(re.sub(r"[\W_]+", " ", _RE_NUMERO_OU_DATA.sub(" ", texto)).split())


def _lugar_do_cartorio(cartorio: Optional[str]) -> tuple[str, ...]:
    palavras = re.findall(r"[a-z]+", sem_acento(cartorio or "").replace("'", " "))
    return tuple(p for p in palavras if p not in _PALAVRAS_DE_CARTORIO)


def _mesmo_registro(a: Imovel, b: Imovel) -> bool:
    """A matrícula é a mesma: número igual, no mesmo cartório ou no mesmo município."""
    matricula = chave_matricula(a.matricula)
    if matricula is None or matricula != chave_matricula(b.matricula) or _cartorios_divergem(a, b):
        return False
    la, lb = _lugar_do_cartorio(a.cartorio), _lugar_do_cartorio(b.cartorio)
    if la and lb:
        return la == lb
    return a.ibge is not None and a.ibge == b.ibge


def _mesmo_objeto(a: Imovel, b: Imovel) -> bool:
    """Os dois vendem a mesma coisa: o todo, ou a mesma parte. Na dúvida, ``False``.

    Duas partes ideais do mesmo tamanho podem ser quinhões de donos diferentes; só se unem quando os
    anúncios dizem o mesmo, fora números de processo, valores e datas.
    """
    ta, tb = _texto_de(a), _texto_de(b)
    parte_a, parte_b = _RE_PARTE.search(ta) is not None, _RE_PARTE.search(tb) is not None
    if parte_a != parte_b or any((s in a.sinais) != (s in b.sinais) for s in _SINAIS_DO_OBJETO):
        return False
    if parte_a or "fracao_ideal" in a.sinais:
        if _percentuais(ta) != _percentuais(tb) or _sem_numeros(ta) != _sem_numeros(tb):
            return False
    pa, pb = _porcoes(a), _porcoes(b)
    if any(pa[nome] != pb[nome] for nome in pa.keys() & pb.keys()):
        return False
    if site_do_anuncio(a) == site_do_anuncio(b):
        if pa != pb:
            return False
        processo = _chave_processo(a.processo)
        if processo is not None and processo == _chave_processo(b.processo) and _sem_numeros(ta) != _sem_numeros(tb):
            return False  # a mesma execução, em dois lotes do mesmo site: podem ser duas porções
    if "maior_area" in a.sinais or "maior_area" in b.sinais:  # duas porções iguais do mesmo todo
        return _sem_numeros(ta) == _sem_numeros(tb) and pa == pb
    return True


def _mesma_parte(a: Imovel, b: Imovel) -> bool:
    """Os dois falam em parte ideal, com os mesmos percentuais, ou nenhum fala."""
    ta, tb = _texto_de(a), _texto_de(b)
    return ((_RE_PARTE.search(ta) is None) == (_RE_PARTE.search(tb) is None)
            and _partes_ideais(ta) == _partes_ideais(tb))


def _dia_do_leilao(imovel: Imovel) -> Optional[date]:
    """Dia da próxima praça ou, passadas todas, o da última."""
    datas = _datas(imovel)
    return _dia_da_proxima(imovel) or (max(datas) if datas else None)


def _mesmo_bem_em_outro_lote(a: Imovel, b: Imovel) -> bool:
    """Regra h."""
    if not _mesmo_registro(a, b) or a.status != b.status:
        return False
    if not (a.area_ha and b.area_ha and _proximos(a.area_ha, b.area_ha, TOLERANCIA_AREA_DUPLICATA)):
        return False
    dia, datas_a, datas_b = _dia_do_leilao(a), _datas(a), _datas(b)
    if dia is None or dia != _dia_do_leilao(b) or (datas_a and datas_b and not datas_a & datas_b):
        return False
    if a.avaliacao and b.avaliacao:
        menor, maior = sorted((a.avaliacao, b.avaliacao))
        if menor < RAZAO_MINIMA_DE_AVALIACAO * maior:
            return False
    return _mesmo_objeto(a, b)


class _Grupos:
    """União e busca; a raiz é sempre o menor índice, o que mantém o resultado estável."""

    def __init__(self, itens: list[Imovel]):
        self.itens = itens
        self.pai = list(range(len(itens)))
        self.membros = [[k] for k in range(len(itens))]
        self.sites = [{site_do_anuncio(i)} for i in itens]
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
        for conjunto in (self.sites, self.matriculas, self.processos):
            conjunto[a] |= conjunto[b]
        self.membros[a] += self.membros[b]

    def desmentidos(self, a: int, b: int) -> bool:
        """Os dois grupos têm matrícula, ou processo, e nenhum em comum."""
        return any(x and y and not x & y
                   for x, y in ((self.matriculas[a], self.matriculas[b]),
                                (self.processos[a], self.processos[b])))

    def incompativeis(self, a: int, b: int) -> bool:
        """Grupos que as regras entre sites (a a g) não podem juntar.

        Vale para todos os pares de anúncios dos dois grupos, para que um terceiro não sirva
        de ponte entre lotes que não se uniriam diretamente.
        """
        return (bool(self.sites[a] & self.sites[b])
                or self.desmentidos(a, b)
                or any(_lotes_diferentes(self.itens[i], self.itens[j])
                       for i in self.membros[a] for j in self.membros[b]))

    def objetos_diferentes(self, a: int, b: int) -> bool:
        """Grupos que a regra h não pode juntar: algum par vende outra coisa ou outra área."""
        if self.matriculas[a] and self.matriculas[b] and not self.matriculas[a] & self.matriculas[b]:
            return True
        for i in self.membros[a]:
            for j in self.membros[b]:
                x, y = self.itens[i], self.itens[j]
                if x.area_ha and y.area_ha and not _proximos(x.area_ha, y.area_ha, TOLERANCIA_AREA_MATRICULA):
                    return True
                if ("fracao_ideal" in x.sinais) != ("fracao_ideal" in y.sinais) or not _mesma_parte(x, y):
                    return True
        return False


def _pares_por_chave(itens: list[Imovel]) -> tuple[list, list, list]:
    """Pares da regra 0 (mesmo id ou URL própria; URL apenas citada) e candidatos às demais.

    Nada é comparado com tudo.
    """
    ids: dict = defaultdict(list)
    proprias: dict = defaultdict(list)
    citadas: dict = defaultdict(list)
    candidatos: dict = defaultdict(list)
    por_avaliacao: dict = defaultdict(list)
    por_area: dict = defaultdict(list)
    for k, i in enumerate(itens):
        ids[i.id].append(k)
        propria = normalizar_url(i.url)
        if propria:
            proprias[propria].append(k)
        # Cópias que o próprio adaptador já reuniu em ``outras_fontes``.
        for url in sorted({normalizar_url(o.get("url")) for o in i.outras_fontes} - {"", propria}):
            citadas[url].append(k)
        if _chave_processo(i.processo):
            candidatos["processo", _chave_processo(i.processo)].append(k)
        if chave_matricula(i.matricula):
            candidatos["matricula", chave_matricula(i.matricula)].append(k)
        if i.ibge is not None:
            if _lance_da_primeira(i) is not None:
                candidatos["primeira", round(_lance_da_primeira(i), 2), i.ibge].append(k)
            if i.lance_min is not None:
                candidatos["lance", round(i.lance_min, 2), i.ibge].append(k)
            if i.avaliacao is not None:
                por_avaliacao[i.ibge].append((i.avaliacao, k))
            if i.area_ha:
                por_area[i.ibge].append((i.area_ha, k))

    diretos = [(g[0], k) for grupos in (ids, proprias) for g in grupos.values() for k in g[1:]]
    por_citacao = {
        (min(j, k), max(j, k))
        for url, quem_cita in citadas.items()
        for j in quem_cita
        for k in quem_cita + proprias.get(url, [])
        if j != k
    }
    pares = {par for g in candidatos.values() for par in combinations(g, 2)}
    for lista in por_avaliacao.values():
        lista.sort()
        for posicao, (valor, k) in enumerate(lista):
            for outro, j in lista[posicao + 1:]:
                if outro - valor > 1:
                    break
                pares.add((min(k, j), max(k, j)))
    for lista in por_area.values():  # regra g: áreas praticamente idênticas no município
        lista.sort()
        for posicao, (area, k) in enumerate(lista):
            for outra, j in lista[posicao + 1:]:
                if outra - area > TOLERANCIA_AREA_EXATA * outra:
                    break
                pares.add((min(k, j), max(k, j)))
    return sorted(diretos), sorted(por_citacao), sorted(pares)


def _unir_sem_ambiguidade(grupos: _Grupos, itens: list[Imovel], pares: list,
                          regra: Callable[[Imovel, Imovel], bool],
                          incompativeis: Callable[[int, int], bool]) -> None:
    """Une os pares que passam na regra; quem combina com dois incompatíveis entre si fica só."""
    candidatos = []
    vizinhos: dict[int, set[int]] = defaultdict(set)
    for i, j in pares:
        a, b = grupos.raiz(i), grupos.raiz(j)
        if a != b and regra(itens[i], itens[j]) and not incompativeis(a, b):
            candidatos.append((a, b))
            vizinhos[a].add(b)
            vizinhos[b].add(a)
    ambiguos = {
        g for g, lado in vizinhos.items()
        if any(incompativeis(a, b) for a, b in combinations(sorted(lado), 2))
    }
    for a, b in candidatos:
        if a in ambiguos or b in ambiguos:
            continue
        ra, rb = grupos.raiz(a), grupos.raiz(b)
        if ra != rb and not incompativeis(ra, rb):
            grupos.unir(ra, rb)


def _agrupar(itens: list[Imovel]) -> list[list[Imovel]]:
    grupos = _Grupos(itens)
    diretos, por_citacao, pares = _pares_por_chave(itens)
    for i, j in diretos:
        grupos.unir(i, j)
    for i, j in por_citacao:
        # Quem cita uma URL declara que é o mesmo anúncio; matrícula ou processo desmentem.
        a, b = grupos.raiz(i), grupos.raiz(j)
        if a != b and not grupos.desmentidos(a, b):
            grupos.unir(a, b)

    _unir_sem_ambiguidade(grupos, itens, pares, _replica, grupos.desmentidos)
    _unir_sem_ambiguidade(grupos, itens, pares, _regra_forte, grupos.incompativeis)
    _unir_sem_ambiguidade(grupos, itens, pares, _regra_fraca, grupos.incompativeis)
    _unir_sem_ambiguidade(grupos, itens, pares, _mesmo_bem_em_outro_lote, grupos.objetos_diferentes)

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
# "oficial" é a conferência na página de UM anúncio: não passa a outro anúncio nem à coleta seguinte.
_NUNCA = {"id", "fonte", "url", "outras_fontes", "relacionados", "fotos", "docs", "sinais",
          "sinais_trechos", "tem_construcao", "construcao_trecho", "data_divergente", "lance_divergente",
          "desagio_pct", "preco_ha", "oficial"}
# Campos calculados a partir dos outros: não contam para escolher o registro principal.
_DERIVADOS = {"tem_construcao", "construcao_trecho", "ramo", "tribunal", "sinais_trechos", "data_divergente",
              "lance_divergente"}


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
    for doador in outros:  # o trecho do principal tem preferência
        for sinal, trecho in doador.sinais_trechos.items():
            base.sinais_trechos.setdefault(sinal, trecho)

    # Construção mencionada em qualquer anúncio vale; a negação só se ninguém menciona. O trecho do
    # principal tem preferência.
    construcao = [r.tem_construcao for r in [base] + outros]
    base.tem_construcao = True if True in construcao else False if False in construcao else None
    base.construcao_trecho = next((r.construcao_trecho for r in [base] + outros if r.construcao_trecho), None)

    if (base.lance_min, base.avaliacao, base.area_ha) != antes:
        if base.lance_min is not None and base.avaliacao and base.avaliacao > 0:
            base.desagio_pct = round((1 - base.lance_min / base.avaliacao) * 100)
        if base.lance_min is not None and base.area_ha and base.area_ha > 0:
            base.preco_ha = round(base.lance_min / base.area_ha, 2)
    return base


def _acertar_municipio(principal: Imovel, grupo: list[Imovel]) -> None:
    """Anúncios do mesmo imóvel em municípios diferentes: vale o que os textos ligam à localização.

    O campo da cidade às vezes traz a comarca ou a cidade do leilão. A troca só acontece quando todos
    os textos que dizem o lugar concordam e algum anúncio do grupo já está nesse município.
    """
    if len({i.ibge for i in grupo if i.ibge is not None}) < 2:
        return
    ditos = {int(m["ibge"]) for i in grupo
             if (m := municipios.da_localizacao(f"{i.titulo}. {i.descricao}")) is not None}
    if len(ditos) != 1 or principal.ibge in ditos:
        return
    certo = next((i for i in grupo if i.ibge in ditos), None)
    if certo is None:
        return
    for campo in ("municipio", "ibge", "dist_capital_km", "mesorregiao"):
        setattr(principal, campo, getattr(certo, campo))
    if principal.geo_precisao in (None, "municipio"):
        for campo in ("lat", "lon", "geo_precisao"):
            setattr(principal, campo, getattr(certo, campo))


def _fundir(grupo: list[Imovel]) -> Imovel:
    if len(grupo) == 1:
        return grupo[0]
    principal = copy.deepcopy(grupo[0])
    outros = grupo[1:]
    _acertar_municipio(principal, grupo)
    fundir_campos(principal, outros)

    # Cada anúncio do grupo fica em ``outras_fontes`` com o lance e a data que ele mostra: os
    # sites nem sempre concordam, e a praça mais próxima pode estar em outro endereço.
    entradas: dict[tuple, dict] = {}
    for registro in grupo:
        propria = {"fonte": registro.fonte, "url": registro.url, "id": registro.id}
        if registro.lance_min is not None:
            propria["lance_min"] = registro.lance_min
        if registro.proxima_data:
            propria["proxima_data"] = registro.proxima_data
        if registro.processo:
            propria["processo"] = registro.processo
        for entrada in [propria] + registro.outras_fontes:
            chave = (entrada.get("fonte") or "", entrada.get("id") or "", entrada.get("url") or "")
            if entrada.get("id") != principal.id:
                entradas[chave] = dict(entrada)
    # Uma URL que alguém só citou e que também é um anúncio do grupo aparece uma vez só.
    com_id = {normalizar_url(e.get("url")) for e in entradas.values() if e.get("id")}
    com_id.add(normalizar_url(principal.url))
    principal.outras_fontes = [
        entradas[c] for c in sorted(entradas)
        if entradas[c].get("id") or normalizar_url(entradas[c].get("url")) not in com_id]
    return principal


def _completude(imovel: Imovel) -> int:
    return sum(not _vazio(getattr(imovel, f.name)) for f in fields(Imovel) if f.name not in _DERIVADOS)


def deduplicar(imoveis: list[Imovel], prioridades: dict[str, int],
               principais: Collection[str] = ()) -> list[Imovel]:
    """Devolve um registro por imóvel, ordenado por id, sem alterar a entrada.

    O principal é o da fonte de menor prioridade; no empate, o que já era o principal na base
    (``principais``: ids dela), o mais completo e depois o id. Sem isso, dois lotes do mesmo imóvel
    com preços diferentes poderiam se alternar de uma coleta para a outra, como se o preço mudasse.
    """
    conhecidos = set(principais)
    ordenados = sorted(imoveis, key=lambda i: (
        prioridades.get(i.fonte, PRIORIDADE_PADRAO),
        i.id not in conhecidos,
        -_completude(i),
        i.id,
        json.dumps(i.para_dict(), sort_keys=True, ensure_ascii=False),
    ))
    fundidos = sorted((_fundir(g) for g in _agrupar(ordenados)), key=lambda i: i.id)
    ligar_relacionados(fundidos)
    return fundidos


def ligar_relacionados(imoveis: list[Imovel]) -> None:
    """Preenche ``relacionados``: outros registros da mesma matrícula no mesmo município.

    São vendas que a deduplicação manteve separadas (outra data, outra parte ou outra praça
    do mesmo bem). Quem dá lance em uma precisa saber da outra.
    """
    por_chave: dict[tuple, list[Imovel]] = defaultdict(list)
    for imovel in imoveis:
        imovel.relacionados = []
        chave = chave_matricula(imovel.matricula)
        if chave and imovel.ibge is not None:
            por_chave[chave, imovel.ibge].append(imovel)
    for grupo in por_chave.values():
        for imovel in grupo:
            imovel.relacionados = sorted(
                outro.id for outro in grupo
                if outro.id != imovel.id and not _cartorios_divergem(imovel, outro))
