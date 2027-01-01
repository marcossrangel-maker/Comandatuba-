"""Recorte de um documento pelo imóvel do anúncio.

Edital de vários lotes e laudo de mais de um imóvel trazem, no mesmo arquivo, dados de imóveis
vizinhos. Lido de ponta a ponta, o arquivo empresta ao imóvel do anúncio a área, a avaliação e os
ônus do lote ao lado. Este módulo separa o texto em três partes:

* o que é do imóvel procurado (o "alvo", reconhecido pela matrícula, pelos códigos rurais, pelos
  valores e pela área do anúncio);
* o que é de outro imóvel;
* o que é geral (cláusulas do leilão, que valem para todos).

Devolve versões do documento com as mesmas páginas e linhas em branco no lugar do que saiu:
``geral`` (tudo menos os outros imóveis), ``proprio`` (só os trechos do alvo) e, no modo "itens",
``duvidoso`` (o que não se sabe se é de um imóvel ou de todos).

Dois modos (e o "certidao", de :func:`recortar_certidoes`, para o arquivo com mais de uma matrícula):

* ``"itens"``: há títulos de item ("Lote 1 -", "ITEM 02)"); cada título abre um trecho;
* ``"matriculas"``: não há títulos, mas duas ou mais matrículas são tratadas ao longo do texto
  (laudo conjunto); vale a vizinhança de cada menção.

Sem alvo reconhecível o documento não é recortado. ``varios`` avisa quem chama de que o texto
trata de mais de um imóvel, para que os dados próprios não sejam aproveitados às cegas;
``conjunto`` diz que o anúncio reúne mais de um item do documento (vendidos juntos).

:func:`sem_fichas_de_pesquisa` tira do laudo as fichas de pesquisa de mercado, que descrevem
outros imóveis (as amostras usadas na comparação).
"""
from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Optional

from .. import texto as _txt
from .pdf import DocumentoLido, chave_de_linha, linhas_repetidas

__all__ = ["Alvo", "DadosDeOutro", "Recorte", "alvo_do_anuncio", "dados_de_outro_imovel", "recortar", "recortar_certidoes",
           "sem_fichas_de_pesquisa"]

LINHAS_DO_TRECHO = 12           # linhas depois da menção à matrícula que ainda contam como daquele imóvel
LINHAS_ANTES_DA_MENCAO = 3      # a frase da menção pode ter começado nas linhas de cima
MENCOES_DE_OUTRO_IMOVEL = 3     # a partir de quantas menções outra matrícula é outro imóvel tratado
PONTOS_MINIMOS = 2              # abaixo disso o alvo não foi reconhecido
FOLGA_ENTRE_ITENS = 2           # o melhor item precisa ficar à frente do segundo por esta margem


# --------------------------------------------------------------------------- #
# O imóvel procurado
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Alvo:
    """O imóvel do anúncio, pelo que permite reconhecê-lo dentro de um documento."""

    matriculas: frozenset = frozenset()   # só dígitos, sem zeros à esquerda
    area_ha: Optional[float] = None
    valores: tuple = ()                   # avaliação e lances do anúncio, em reais
    codigos: frozenset = frozenset()      # CCIR/INCRA e CIB, só dígitos

    @property
    def vazio(self) -> bool:
        return not (self.matriculas or self.area_ha or self.valores or self.codigos)


def _positivo(valor: Any) -> Optional[float]:
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if 0 < numero < float("inf") else None


def alvo_do_anuncio(imovel: Optional[dict]) -> Alvo:
    """Identificadores do imóvel tirados do registro do anúncio (o que faltar fica vazio)."""
    imovel = imovel if isinstance(imovel, dict) else {}
    matriculas = set()
    for numero in re.findall(r"\d[\d.]*\d|\d", str(imovel.get("matricula") or "")):
        digitos = numero.replace(".", "").lstrip("0")
        if digitos and len(digitos) <= 7:
            matriculas.add(digitos)
    brutos = [imovel.get("avaliacao"), imovel.get("lance_min")]
    pracas = imovel.get("pracas")
    brutos += [p.get("lance_min") for p in pracas if isinstance(p, dict)] if isinstance(pracas, list) else []
    valores = sorted({round(v, 2) for v in map(_positivo, brutos) if v and v >= 100})
    codigos = set()
    for campo in ("ccir", "cib"):
        digitos = re.sub(r"\D", "", str(imovel.get(campo) or ""))
        if len(digitos) >= 8:
            codigos.add(digitos)
    return Alvo(frozenset(matriculas), _positivo(imovel.get("area_ha")), tuple(valores), frozenset(codigos))


# --------------------------------------------------------------------------- #
# Resultado
# --------------------------------------------------------------------------- #

@dataclass
class Recorte:
    """``modo`` vazio: nada foi recortado (``proprio`` fica ``None``).

    Sem ``modo``, ``geral`` só vem preenchido com ``conjunto``: é o documento sem os itens que o
    anúncio não reúne. ``duvidoso`` (modo "itens") traz as linhas que não puderam ser atribuídas
    nem a um imóvel nem às cláusulas gerais: quem chama só aproveita delas os sinais, e como
    "pode indicar".
    """

    modo: str = ""
    itens: int = 0          # quantos imóveis (lotes, itens ou matrículas) o documento trata
    escolhido: str = ""     # "Lote 2", "Item 2", "matrícula 22.222"
    varios: bool = False    # o documento trata de mais de um imóvel
    conjunto: bool = False  # o anúncio reúne mais de um item do documento
    partes: bool = False    # os "Lote N" do texto são as partes de um imóvel só
    geral: Optional[DocumentoLido] = None
    proprio: Optional[DocumentoLido] = None
    duvidoso: Optional[DocumentoLido] = None
    certidoes: list[DocumentoLido] = field(default_factory=list)  # as de cada matrícula, quando não se sabe qual é a do anúncio


# --------------------------------------------------------------------------- #
# Linhas do documento
# --------------------------------------------------------------------------- #

@dataclass
class _Linha:
    pagina: int     # índice da página
    indice: int     # índice da linha dentro da página
    texto: str
    n: str          # minúsculas, sem acento, espaços colapsados
    borda: bool     # cabeçalho ou rodapé repetido
    ini: int = -1   # posição no texto corrido (linhas de borda e vazias ficam fora)
    p: str = ""     # como ``n``, mas com cada caractere na mesma posição de ``texto``


def _linhas(doc: DocumentoLido) -> tuple[list[_Linha], str]:
    """Linhas do documento e o texto corrido normalizado (sem cabeçalhos repetidos)."""
    repetidas = linhas_repetidas(doc.paginas)
    linhas: list[_Linha] = []
    pedacos: list[str] = []
    tamanho = 0
    for p, pagina in enumerate(doc.paginas):
        for i, bruta in enumerate(pagina.split("\n")):
            bruta, posicional = _txt._posicional(bruta)
            n = " ".join(posicional.split())
            borda = bool(n) and chave_de_linha(bruta) in repetidas
            linha = _Linha(p, i, bruta, n, borda, p=posicional)
            if n and not borda:
                linha.ini = tamanho
                pedacos.append(n)
                tamanho += len(n) + 1
            linhas.append(linha)
    return linhas, " ".join(pedacos)


def _linha_da_posicao(linhas: list[_Linha], inicios: list[int], indices: list[int], pos: int) -> int:
    return indices[max(0, bisect_right(inicios, pos) - 1)]


def _montar(doc: DocumentoLido, linhas: list[_Linha], textos: list[str]) -> DocumentoLido:
    """Cópia do documento com ``textos`` no lugar das linhas (vazio onde a linha saiu; as páginas não mudam)."""
    paginas: list[list[str]] = [[] for _ in doc.paginas]
    for linha, texto in zip(linhas, textos):
        paginas[linha.pagina].append(texto)
    return DocumentoLido(
        paginas=["\n".join(p) for p in paginas], total_paginas=doc.total_paginas, digitalizado=doc.digitalizado,
        erro=doc.erro, paginas_sem_texto=list(doc.paginas_sem_texto), avisos=list(doc.avisos),
    )


# --------------------------------------------------------------------------- #
# O que o texto de um trecho cita
# --------------------------------------------------------------------------- #

_RE_MATRICULA_ANTERIOR = re.compile(
    r"\b(?:anterior\w*|origem|oriund\w+|(?<!a ser )(?:desmembrad|destacad)\w+|aberta\s+a\s+partir|encerrad\w+)\b")
# o de que o imóvel saiu, dito sem "anterior" nem "desmembrado": "originário da", "fazia parte da", "gleba extraída da"
_RE_ORIGEM_PROVAVEL = re.compile(
    r"\b(?:originari[oa]s?|originad[oa]s?|provenientes?|provind[oa]s?|(?:fazia|faziam|fez|fizeram|era|eram)\s+parte(?:\s+integrante)?|"
    r"(?:imovel|gleba|area|sitio|fazenda|chacara|terras?|terreno|porcao|parcela|propriedade)\s+(?:(?:rural|foi|ora\s+\w+)\s+)?"
    r"(?:extraid|havid|advind|retirad|said|separad)[oa])\s+d[aeo]s?\s+(?:(?:antig[oa]|imovel|area\s+maior|registro|objeto)\s+(?:d[aeo]s?\s+)?)*$")
_RE_NUMERO_DA_ANTERIOR = re.compile(r"(?:\s+sob)?\s*[:,]?\s*(?:de\s+)?(?:n[º°o.]*\s*)?\d[\d.]*")  # "matrícula anterior nº X", sem a palavra de novo
_RE_LIGA_A_ANTERIOR = re.compile(r"^[\s,()]*(?:e\s+)?(?:d?[ao]s?\s+)?$")  # "desmembrado da matrícula X e da matrícula Y"
_NUMERO = r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"
_RE_HECTARES = re.compile(_NUMERO + r"\s*(?:ha\b|hectares?\b)")
_RE_METROS = re.compile(_NUMERO + r"\s*(?:m2\b|metros\s+quadrados)")
_RE_ALQUEIRES = re.compile(_NUMERO + r"\s*(?:\([^)]{1,40}\)\s*)?alqueires?\b")
_RE_CONFRONTO = re.compile(
    r"\b(?:confront\w*|confin(?:am?|ando|antes?)|ladead\w+|margea\w+|divisas?|dividindo|limita(?:-se|ndo)?(?:-se)?|limites?|lindeir\w+|vizinh\w+|extrema(?:ndo)?|"
    r"contigu[oa]s?|adjacentes?|limitrofes?|ao\s+lado\s+d[aeo]s?|divid(?:e|em)(?:-se)?(?=\s+com\b)|confrs?\b\.?|"
    r"separad[oa]s?\s+(?:por|pel[oa]s?)\s+(?:[a-z]+\s+){1,3}?d[aeo]s?|encravad[oa]\s+entre|rodead[oa]s?|(?:frente|fundos?)\s+com|"
    r"(?:d?o|n?o)\s+outro\s+lado\s+d[aeo]s?)(?!\w)"
)
# "na divisa com Minas", "no município vizinho": diz onde o imóvel fica, e não quem é o vizinho de cerca
_RE_SO_LOCALIZA = re.compile(
    r"\b(?:n[ao]s?|dentro\s+d[ao]s?|(?:junto|proxim[oa]|perto)\s+(?:[ao]s?|d[ao]s?))\s+(?:divisas?|limites?)\b|"
    r"\b(?:municipio|cidade|bairro|estado|comarca|distrito|regiao)s?\s+(?:vizinh|limitrof|lindeir|confront|confin|contigu|adjacent)\w+")
_RE_TERRAS_DE_ALGUEM = re.compile(r"\b(?:propriedade|imovel|terras?|sitio|fazenda|gleba)\s+(?:d[aeo]s?|pertencente\s+a[os]?)\b")
_RE_ROTEIRO = re.compile(r"\b(?:rumos?|azimutes?|marcos?|vertices?|deflet\w+|ate\s+o\s+ponto|metros\s+(?:com|ate)|pela\s+cerca|"
    r"dai|segue\s+(?:com|por|pel[ao]))\b")
_RE_PONTO_FINAL = re.compile(r"(?<!\bn)(?<!\bconfr)(?<!\bmat)(?<!\bmatr)(?<!\bsr)(?<!\bdr)(?<!\bart)(?<!\bfls)\.\s|\n")
_RE_LADO_DA_DIVISA = re.compile(  # "ao norte com", "Norte:", "do lado direito, o imóvel da"
    r"(?<!zona )(?<!regiao )\b(?:norte|sul|leste|oeste|nordeste|noroeste|sudeste|sudoeste|nascente|poente)\b\s*"
    r"(?:\([^)]{1,30}\)\s*)?(?::|-|,?\s*(?:com|por|faz|segue)\b)|"
    r"\b(?:(?:lado|lateral)\s+(?:direit[oa]|esquerd[oa])|(?:n|a|pel)os\s+fundos|(?:n|pel)a\s+frente)\b[^.;:,]{0,40}?(?::|-|,|\b(?:com|por)\b)|"
    r"(?<![^\s;,.(])(?:n|s|l|o|e|w|ne|nw|no|se|sw|so)\s*:\s*$"
)
# lista sob o título "CONFRONTAÇÕES": o que vem entre uma matrícula e outra não traz dado do imóvel
_RE_TITULO_DE_DIVISAS = re.compile(r"\b(?:confronta(?:ntes?|coes)|divisas|lindeiros)\b\s*:?(?P<meio>.{0,60})$")
_RE_MAIS_UM_DA_LISTA = re.compile(r"(?:(?<![\d.])\d{1,2}\s*[.)-]|\b[a-z]\s*[.)]|[-•;,(])\s*(?P<imovel>imovel\s+(?:objeto\s+)?d[ae]\s+)?$")
_RE_VIZINHO_DEPOIS = re.compile(  # "matrícula nº X (confrontante)", "matrícula nº X, do imóvel vizinho"
    r"\s*(?:\(\s*(?:(?:d[oa]|imovel)\s+){0,2}|,?\s*(?:(?:de\s+propriedade\s+)?d[oa]\s+(?:imovel\s+)?|imovel\s+))"
    r"(?:confrontante|confinante|lindeir[oa]|vizinh[oa]|contigu[oa]|adjacente|limitrofe)\b(?!\s+(?:com|a|ao|d[aeo])\b)|"
    r"\s*,\s*(?:confrontante|confinante|lindeir[oa]|vizinh[oa]|contigu[oa]|adjacente|limitrofe)\s*,")
_RE_SAI_DA_LISTA_DE_DIVISAS = re.compile(
    r"\b(?:imove(?:l|is)|avalia\w+|valor|onus|gravames|ocupa\w+|objeto|presente|lotes?|descri\w+|conform\w+|benfeitorias?|leil\w+)\b|r\s?\$")
_RE_PROPRIA_DEPOIS_DA_DIVISA = re.compile(
    r"(?:[,;]|\be(?:\s+e)?\s)\s*(?:(?:o\s+)?imovel\s+|tudo\s+)?(?:tudo\s+)?(?:(?:objeto\s+d[ae]|descrit[oa]\s+n[ae]|"
    r"registrad[oa]\s+(?:n[ao]|sob)(?:\s+a)?)\s*m|matriculad)")


def _antes_na_frase(n: str, pos: int, alcance: int = 250) -> str:
    """O que vem antes de ``pos`` na mesma frase."""
    antes = n[max(0, pos - alcance):pos]
    cortes = [m.end() for m in _RE_PONTO_FINAL.finditer(antes)]
    return antes[cortes[-1]:] if cortes else antes


def _e_de_confrontante(n: str, pos: int) -> bool:
    """A matrícula citada em ``pos`` é a do vizinho de cerca, e não a de um imóvel de que o texto trata?"""
    antes = _antes_na_frase(n, pos)
    so_localiza = [m.span() for m in _RE_SO_LOCALIZA.finditer(antes)]
    divisas = [m.end() for padrao in (_RE_CONFRONTO, _RE_ROTEIRO, _RE_LADO_DA_DIVISA) for m in padrao.finditer(antes)
               if not any(a <= m.start() < b for a, b in so_localiza)]
    if not divisas:
        return False
    # "confrontando com a estrada, objeto da matrícula X": a matrícula é a do imóvel descrito
    return not (_RE_PROPRIA_DEPOIS_DA_DIVISA.search(antes + n[pos:pos + 10], max(divisas))
                and not _RE_TERRAS_DE_ALGUEM.search(antes, max(divisas)))


def _e_matricula_de_origem(n: str, pos: int) -> bool:
    """A matrícula citada em ``pos`` é a anterior, ou a de que o imóvel saiu?"""
    antes = _antes_na_frase(n, pos, 60)
    if _RE_ORIGEM_PROVAVEL.search(antes):
        return True
    anterior = [m for m in _RE_MATRICULA_ANTERIOR.finditer(antes) if m.end() >= len(antes) - 50]
    if not anterior or _RE_MATRICULA_ABERTA.search(antes, anterior[-1].end()):
        return False  # "desmembrado de área maior, tendo sido aberta a matrícula X"
    numero = _RE_NUMERO_DA_ANTERIOR.match(antes, anterior[-1].end()) if anterior[-1].group(0).startswith("anterior") else None
    if numero:  # "matrícula anterior nº X, atual matrícula nº Y": só "nº X e matrícula nº Y" junta as duas
        return bool(re.match(r"[\s(]*(?:,\s*)?e\s+(?:d?[ao]s?\s+)?$", antes[numero.end():]))
    outra = list(_txt._RE_MATRICULA.finditer(antes, anterior[-1].end()))
    return not outra or bool(_RE_LIGA_A_ANTERIOR.match(antes[outra[-1].end():]))


# "Gleba contígua ao sítio, matrícula X, avaliada em R$ 900.000,00": o que tem avaliação também está à venda
_RE_ABRE_COM_O_CONTIGUO = re.compile(
    r"^\W*(?:\d{1,2}\s*[.):-]\s*)?(?:e\s+)?(?:[oa]|um[a]?)?\s*(?:imovel|sitio|fazenda|chacara|gleba|terreno|area|propriedade)\s+(?:rural\s+|de\s+terras?\s+)?"
    r"(?:vizinh|contigu|adjacent|limitrof|lindeir)")
_RE_AVALIADO_EM = re.compile(r"\bavalia(?:d[oa]|cao)\b[^.;$]{0,40}r\s?\$")


def _contiguo_a_venda(n: str, pos: int, fim: int) -> bool:
    if not _RE_ABRE_COM_O_CONTIGUO.match(_antes_na_frase(n, pos)):
        return False
    avaliado = _RE_AVALIADO_EM.search(n, fim, fim + 200)
    return bool(avaliado) and not _txt._RE_MATRICULA.search(n, fim, avaliado.start())


def _mencoes_de_matricula(n: str, de_divisa: Optional[list] = None) -> list[tuple[int, list[str]]]:
    """``(posição, números)`` de cada menção a matrícula de imóvel; a de confrontante não conta (vai para ``de_divisa``)."""
    mencoes = []
    na_lista = -1  # onde acaba a última matrícula de uma lista de confrontantes
    for m in _txt._RE_MATRICULA.finditer(n):
        if _txt._e_matricula_de_leiloeiro(n, m) or not _txt._numero_plausivel(m.group("n1")):
            continue
        meio = n[na_lista:m.start()] if na_lista >= 0 and m.start() - na_lista <= 90 else None
        if meio is None and (titulo := _RE_TITULO_DE_DIVISAS.search(n, max(0, m.start() - 90), m.start())):
            meio = titulo.group("meio")
        item = _RE_MAIS_UM_DA_LISTA.search(meio) if meio else None
        if item and item.group(0)[0] in ",(" and _RE_PONTO_FINAL.search(meio):
            item = None  # a vírgula é de outra frase: "Confrontante: Fulano. Sítio de 4,84 ha, matrícula X"
        numeros, fim = _txt._lista_de_numeros(n, m)
        if item and not _RE_SAI_DA_LISTA_DE_DIVISAS.search(meio[:item.start("imovel")] if item.group("imovel") else meio):
            na_lista, vizinho = m.end(), True
        else:
            vizinho = (_e_de_confrontante(n, m.start()) or bool(_RE_VIZINHO_DEPOIS.match(n, fim))) and not _contiguo_a_venda(n, m.start(), fim)
        if _e_matricula_de_origem(n, m.start()) or (vizinho and de_divisa is None):
            continue
        (de_divisa if vizinho else mencoes).append((m.start(), [d.lstrip("0") for d in numeros if d.lstrip("0")]))
    return mencoes


def _valores_em(n: str) -> list[float]:
    valores = []
    for m in _txt._RE_VALOR_COM_CIFRAO.finditer(n):
        valor = _txt.parse_brl(m.group(0))
        if valor:
            valores.append(valor)
    return valores


def _areas_em(n: str) -> list[float]:
    areas = []
    for padrao, divisor in ((_RE_HECTARES, 1.0), (_RE_METROS, 10000.0)):
        for m in padrao.finditer(n):
            numero = _txt.parse_numero_br(m.group(1))
            if numero and numero > 0:
                areas.append(numero / divisor)
    return areas


def _tem_area(n: str) -> bool:
    return bool(_areas_em(n) or _RE_ALQUEIRES.search(n))


def _matricula_propria(n: str) -> set[str]:
    """Matrícula do item: a primeira que o texto dele cita (as demais costumam ser de vizinhos)."""
    mencoes = _mencoes_de_matricula(n)
    return set(mencoes[0][1]) if mencoes else set()


def _pontos(alvo: Alvo, n: str, proprias: set) -> int:
    """Quanto o texto de um item se parece com o imóvel do anúncio."""
    pontos = 0
    citadas = {numero for _, numeros in _mencoes_de_matricula(n) for numero in numeros}
    if alvo.matriculas & proprias:
        pontos += 4
    elif alvo.matriculas & citadas:
        pontos += 1
    if alvo.codigos:
        digitos = re.sub(r"\D", "", n)
        if any(codigo in digitos for codigo in alvo.codigos):
            pontos += 4
    if alvo.valores:
        vistos = _valores_em(n)
        iguais = sum(1 for v in alvo.valores if any(abs(v - x) <= 0.5 for x in vistos))
        pontos += min(4, 2 * iguais)
    if alvo.area_ha and any(abs(a - alvo.area_ha) <= 0.005 * alvo.area_ha for a in _areas_em(n)):
        pontos += 2
    return pontos


_RE_FIM_DE_FRASE = re.compile(r"[.:;!?]\s*$")


# --------------------------------------------------------------------------- #
# Modo "itens": títulos de lote ou de item
# --------------------------------------------------------------------------- #

_EXTENSO = ("um|uma", "dois|duas", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez")
_ORDINAL = ("primeir[oa]", "segund[oa]", "terceir[oa]", "quart[oa]", "quint[oa]", "sext[oa]", "setim[oa]", "oitav[oa]", "non[oa]",
            "decim[oa]")
_ROTULOS = r"(?P<rotulo>lote|item|bem|imovel|gleba|area)"
# "Lote 1", "LOTE Nº 01", "LOTE 01 (UM)", "LOTE I", "DO LOTE 1"; o que vem depois do número decide se é título
_RE_ROTULO_E_NUMERO = re.compile(
    rf"^(?P<do>d[oa]\s+)?{_ROTULOS}(?:\s+|(?<=lote)\s*:\s*|(?<=item)\s*:\s*)(?:n[º°o.]*\s*:?\s*)?"
    rf"(?:0*(?P<n>\d{{1,3}})|(?P<romano>[ivx]{{1,6}})|(?P<extenso>{'|'.join(_EXTENSO)}))(?![\w/])"
    r"\s*(?P<parenteses>\([a-z ]{2,30}\))?\s*(?P<resto>.*)$"
)
_RE_NUMERO_E_ROTULO = re.compile(  # "1º LOTE", "PRIMEIRO LOTE"
    rf"^(?:0*(?P<n>\d{{1,3}})\s?[ºªoa]\.?|(?P<ordinal>{'|'.join(_ORDINAL)}))\s+{_ROTULOS}\b\s*(?P<resto>.*)$"
)
_RE_SEPARADOR = re.compile(r"^(?:[-:)|]|\.(?!\d))\s*")
_RE_LOTE_DE_QUADRA = re.compile(r"^[\s,.:;)(-]*(?:d[aeo]s?\s+)?(?:quadra|qd)\b")
_BEM_A_VENDA = r"(?:sitios?|fazendas?|chacaras?|glebas?|terrenos?|areas?|propriedades?|estancias?|haras)"
_RE_BEM_DE_RAIZ = re.compile(
    r"\b(?:imove(?:l|is)|terrenos?|glebas?|sitios?|fazendas?|chacaras?|estancias?|haras|terras?|propriedades?|apartamentos?|"
    r"predios?|casa\s+(?:residencial|e\s+(?:seu\s+|respectivo\s+)?terreno)|area\s+(?:rural|urbana|de\s+terras?)|matriculas?)\b"
)
_RE_PEDE_CONTINUACAO = re.compile(
    r"(?:\b(?:d[aeo]s?|n[ao]s?|aos?|as?|os?|e|ou|em|com|como|pel[ao]s?|sob|sobre|entre|para|por|ate|referid[ao]|mesm[ao]|"
    r"denominad[ao]|citad[ao]|vizinh[ao]|n[º.])|,)\s*$"
)
_NOME_DO_ROTULO = {"lote": "Lote", "item": "Item", "bem": "Bem", "imovel": "Imóvel", "gleba": "Gleba", "area": "Área"}
_RE_ROTULO_DE_LINHA = re.compile(r"^(?P<rotulo>[a-z][a-z0-9 ºª./()-]{1,44}?)\s*:(?!\d)")
_RE_ROTULO_COM_TRACO = re.compile(r"^(?P<rotulo>[a-z][a-z0-9 ºª./()]{2,44}?)\s+-\s")
_RE_ATO_DE_MATRICULA = re.compile(r"^(?:r|av)\s*[.\-]?\s*\d")
_ARTIGO = r"(?:d[aeo]s?|d[ao]\(s\))\s+"
# títulos das cláusulas que valem para todos os itens; os da primeira linha só contam com o artigo
# ("DOS LANCES"), porque sem ele também rotulam dados de um item ("LANCE MÍNIMO:")
_RE_TITULO_GERAL = re.compile(
    rf"^{_ARTIGO}(?:leil(?:ao|oes)|lances?|debitos|pracas?|preco|onus|hipoteca|bens?\s+em\s+geral)\b|"
    rf"^(?:{_ARTIGO})?(?:condicoes|disposicoes|pagamento|forma\s+de\s+pagamento|comissao|leiloeir[oa]|"
    r"visitacao|arrematacao|auto\s+de\s+arrematacao|carta\s+de\s+arrematacao|intimac\w+|publicacao|duvidas|"
    r"remicao|parcelamento|proposta|como\s+participar|participacao|venda\s+direta|repasse|recursos?|"
    r"direito\s+de\s+preferencia|transferencia|imissao|penalidades?|atraso|acordo|adjudicacao|advertencias?|"
    r"meacao|baixa\s+(?:d[aeo]s?\s+)?penhoras?|informacoes\s+gerais|observacoes\s+gerais)\b"
)
_RE_ROTULO_DE_TOTAL = re.compile(r"\b(?:tota(?:l|is)|global|globais|conjunto|soma)\b")
_RE_LOCAL_E_DATA = re.compile(r"^[a-z][a-z .'/-]{2,40},\s*\d{1,2}\s+de\s+[a-z]+\s+de\s+\d{4}\.?$")


def _em_caixa_alta(texto: str, tamanho: int) -> bool:
    letras = [ch for ch in texto.strip()[:tamanho] if ch.isalpha()]
    return len(letras) >= 2 and sum(ch.isupper() for ch in letras) >= 0.8 * len(letras)


def _rotulo(linha: _Linha) -> str:
    """Rótulo que abre a linha ("Débitos:", "DO PAGAMENTO -"), já normalizado; vazio se não há."""
    if _RE_ATO_DE_MATRICULA.match(linha.n):
        return ""  # "AV.4 - PENHORA" é um ato da lista de ônus, não um título
    m = _RE_ROTULO_DE_LINHA.match(linha.n)
    if m:
        return m.group("rotulo").strip()
    m = _RE_ROTULO_COM_TRACO.match(linha.n)
    if m and _em_caixa_alta(linha.texto, len(m.group("rotulo"))):
        return m.group("rotulo").strip()
    if len(linha.n) <= 60 and _em_caixa_alta(linha.texto, len(linha.texto)) and _RE_TITULO_GERAL.match(linha.n):
        return linha.n  # título sozinho na linha: "CONDIÇÕES GERAIS"
    return ""


def _romano(numeral: str) -> int:
    valores = [{"i": 1, "v": 5, "x": 10}[letra] for letra in numeral]
    return sum(-v if v < max(valores[k + 1:], default=0) else v for k, v in enumerate(valores))


def _numero_do_titulo(m: re.Match[str]) -> int:
    grupos = m.groupdict()
    if grupos.get("n"):
        return int(grupos["n"])
    if grupos.get("romano"):
        return _romano(grupos["romano"])
    lista, palavra = (_EXTENSO, grupos["extenso"]) if grupos.get("extenso") else (_ORDINAL, grupos["ordinal"])
    return next(k for k, padrao in enumerate(lista, 1) if re.fullmatch(padrao, palavra))


def _titulo_de_item(linha: _Linha, antes: Optional[_Linha], depois: Optional[_Linha]) -> Optional[tuple[str, int, str]]:
    """``(rótulo, número, texto depois do título)`` se a linha abre um item.

    Não abre: a referência no meio de uma frase que a quebra de linha deixou no começo da linha, e o
    lote de loteamento ("lote 12, quadra B").
    """
    m = _RE_ROTULO_E_NUMERO.match(linha.n) or _RE_NUMERO_E_ROTULO.match(linha.n)
    if not m:
        return None
    grupos, resto = m.groupdict(), m.group("resto")
    if _RE_LOTE_DE_QUADRA.match(resto) or (not resto and depois is not None and _RE_LOTE_DE_QUADRA.match(depois.n)):
        return None
    if antes is not None and _RE_PEDE_CONTINUACAO.search(antes.n):
        return None
    separador = _RE_SEPARADOR.match(resto)
    frase_fechada = antes is None or _RE_FIM_DE_FRASE.search(antes.n) or _em_caixa_alta(antes.texto, len(antes.texto))
    forte = bool(separador) and separador.group(0).strip() in ("-", ":", ")", "|")
    maiuscula = next((ch for ch in linha.texto if ch.isalpha()), "a").isupper()
    if grupos.get("n") and m.re is _RE_NUMERO_E_ROTULO:  # em "1o LOTE" a primeira letra é a do ordinal
        maiuscula = linha.texto[linha.p.find(grupos["rotulo"])].isupper()
    if not maiuscula and not (forte and frase_fechada):
        return None
    if grupos.get("do") and not (forte or not resto):
        return None
    if not forte and not frase_fechada and len(antes.n) >= 60:
        return None  # a linha de cima está cheia e não acabou: é continuação dela
    if separador:
        resto = resto[separador.end():]
    elif resto:
        # sem separador, só a descrição que começa com maiúscula ("LOTE 1 Imóvel rural...")
        primeira = re.match(r"[^\W\d_]+", " ".join(linha.texto.split())[-len(resto):])
        if not primeira or not primeira.group(0)[0].isupper() or not (grupos.get("n") or grupos.get("ordinal")):
            return None
        if primeira.group(0).isupper() and not (_RE_BEM_DE_RAIZ.match(resto) or _RE_MOVEL.match(resto)):
            return None
    return grupos["rotulo"], _numero_do_titulo(m), resto


# cláusula do edital que usa o mesmo rótulo dos itens ("ITEM 2 - DA OCUPAÇÃO:")
_BEM_NO_TITULO = (r"(?:bem\b|bens\b|imove|propriedade|lote|gleba|matricula|objeto|terreno|area\b|sitio|fazenda|chacara|direitos|"
                  r"parte\b|fracao|nua)")
_RE_CLAUSULA = re.compile(
    rf"^(?:{_ARTIGO}(?!{_BEM_NO_TITULO})[a-z]|(?:ocupacao|onus|gravames|avaliacao|lances?|preco|valor|debitos|localizacao|visitacao|"
    r"vistoria|observac\w+|comissao|pagamento|condicoes|disposicoes|prazos?|leil(?:ao|oes)|pracas?|arrematacao|imissao|"
    r"intimac\w+|penalidades?|informacoes|documentos|obrigacoes|responsabilidades?)\b)"
)
_RE_SOBRE_O_IMOVEL = re.compile(  # frase sobre um imóvel já apresentado, e não a apresentação de outro
    r"^(?:[oa]s?|n[oa]s?|em|ao?s?|sobre|fica\w*|sera\w*|havera|nao|caso|se|para|ser)\s"
)
_RE_MOVEL = re.compile(
    r"\b(?:trator\w*|veiculos?|caminha\w+|caminhone\w+|automove\w+|maquinas?|maquinarios?|equipamentos?|implementos?|semoventes?|"
    r"bovinos?|gado|motociclet\w+|colheitadeiras?|carretas?|reboques?|moveis|chassi|placas?)\b"
)
_RE_COMPLEMENTO = re.compile(r"\b(?:d[aeo]s?|n[ao]s?|aos?|sobre|em|por|para|com)\b")
_RE_PARTE_DO_IMOVEL = re.compile(r"%|\b(?:parte|fracao|quota|cota|metade|direitos?|nua|usufruto|posse|remanescente)\b")


@dataclass
class _Serie:
    """Uma série de títulos ("Lote 1", "Lote 2"...) e o que cada trecho é."""

    rotulo: str
    titulos: list[tuple[int, int, str]]                       # (linha, número, resto do título)
    classes: dict[int, str] = field(default_factory=dict)     # "imovel", "bem" (outro bem) ou "texto" (cláusula)
    textos: dict[int, str] = field(default_factory=dict)
    aberturas: dict[int, str] = field(default_factory=dict)   # a primeira frase de cada trecho, sem o título
    matriculas: dict[int, set] = field(default_factory=dict)
    fora: set = field(default_factory=set)                    # matrículas citadas antes do primeiro título
    antes: str = ""                                           # o texto que vem antes do primeiro título
    tudo: str = ""                                            # o texto do documento inteiro
    unica: bool = True                                        # falso: o mesmo número abre imóveis diferentes
    com_subitens: bool = False                                # há títulos de outra série dentro dos trechos

    def numeros(self, classe: str = "") -> list[int]:
        return [n for n, c in self.classes.items() if not classe or c == classe]


def _classe(rotulo: str, abertura: str, texto: str, vistas: set) -> str:
    """O trecho apresenta um imóvel, outro bem, ou é só texto (cláusula, frase sobre o imóvel)?

    ``abertura`` é a primeira frase do trecho, sem o título: é ela que diz do que ele trata. O "lote"
    é sempre coisa à venda, nunca cláusula.
    """
    lote = rotulo == "lote"
    novas = _matricula_propria(texto) - vistas
    if novas and _tem_area(texto):
        return "imovel"
    if _RE_CLAUSULA.match(abertura) and not lote:
        return "texto"
    raiz, movel = _RE_BEM_DE_RAIZ.search(abertura), _RE_MOVEL.search(abertura)
    if movel and not (raiz and raiz.start() < movel.start()):
        return "bem"
    if novas:
        return "imovel"
    if _RE_SOBRE_O_IMOVEL.match(abertura) and not lote:
        return "texto"
    # "Hipoteca do imóvel, de R$ ..." fala do imóvel; "Gleba de terras", "50% do imóvel" o apresentam
    antes = abertura[:raiz.start()] if raiz else ""
    if raiz and (lote or ((not _RE_COMPLEMENTO.search(antes) or _RE_PARTE_DO_IMOVEL.search(antes))
                          and (_valores_em(texto) or _tem_area(texto)))):
        return "imovel"
    if (_RE_HECTARES.search(texto) or _RE_ALQUEIRES.search(texto)) and (lote or re.match(r"(?:area|\d)", abertura)):
        return "imovel"
    return "bem" if not raiz and re.search(r"\bavalia\w+[^.;]{0,40}r\s?\$", texto[:500]) else "texto"


def _analisar_serie(rotulo: str, titulos: list[tuple[int, int, str]], todos: dict[str, list[tuple[int, int, str]]],
                    linhas: list[_Linha]) -> _Serie:
    serie = _Serie(rotulo, titulos)
    fim = _fim_do_ultimo(linhas, titulos)
    limites = [i for i, _, _ in titulos[1:]] + [fim]
    internos = sorted(i for outro, lista in todos.items() if outro != rotulo for i, _, _ in lista)
    serie.com_subitens = any(titulos[0][0] < i < fim for i in internos)
    for (ini, numero, resto), limite in zip(titulos, limites):
        # o lote com subitens reúne as matrículas de todos eles
        partes = [ini] + [i for i in internos if ini < i < limite] + [limite]
        pedacos = [" ".join(l.n for l in linhas[a:b] if l.n and not l.borda) for a, b in zip(partes, partes[1:])]
        proprias = set().union(*(_matricula_propria(p) for p in pedacos))
        antes = serie.matriculas.get(numero, set())
        if antes and proprias and not antes & proprias:
            serie.unica = False
        serie.matriculas[numero] = antes | proprias
        serie.textos[numero] = (serie.textos.get(numero, "") + " " + " ".join(pedacos)).strip()
        if not serie.aberturas.get(numero):
            abaixo = " ".join(l.n for l in linhas[ini + 1:min(limite, ini + 12)] if l.n and not l.borda)
            serie.aberturas[numero] = _RE_PONTO_FINAL.split(f"{resto} {abaixo}".strip() + " ")[0][:250]
    serie.antes = " ".join(l.n for l in linhas[:titulos[0][0]] if l.n and not l.borda)
    serie.tudo = " ".join(l.n for l in linhas if l.n and not l.borda)
    serie.fora = {numero for _, numeros in _mencoes_de_matricula(serie.antes) for numero in numeros}
    vistas = set(serie.fora) if len(serie.fora) == 1 and rotulo != "lote" else set()
    for numero, texto in serie.textos.items():
        serie.classes[numero] = _classe(rotulo, serie.aberturas[numero], texto, vistas)
        vistas |= serie.matriculas[numero]
    return serie


_RE_COMPOSICAO = re.compile(
    r"\b(?:imovel|area|gleba|propriedade|sitio|fazenda|chacara|matricula)\b.*\b(?:(?:formad|compost|constituid|dividid|subdividid|integrad|"
    r"parcelad|distribuid)[oa]\b|resultante\s+d[ao]\b|compreende\b|abrange\b|engloba\b|compoe-se\b|sendo\s*:\s*$)")


# "dividido, para fins de leilão, nos lotes": aí cada lote é um bem à venda
_PARA_VENDER = r"para\s+(?:(?:os\s+)?(?:fins|efeitos?)\s+d[eao]\s+)?(?:a\s+)?(?:leil|vend[ae]|alien|arremat)\w*"
_DIVIDIDO = r"\b(?:sub)?(?:dividid|parcelad|separad|distribuid)[oa]s?\b"
_VENDER = r"(?:vend|leilo|arremat|alien|licita|apregoa|ofert|adquir)\w*"
_EM_SEPARADO = (r"(?:(?:separad|individual|isolad|independente)\w*|em\s+separado|um\s+(?:a|por)\s+um|cada\s+um|em\s+sequencia|"
                r"sucessivamente|por\s+lotes?\b)")
_UM_DOS_LOTES = r"(?:cada|qualquer|algum|um|uma?\s+ou\s+mais|um\s+ou\s+mais|apenas\s+um|somente\s+um)\s+(?:(?:dos|deles|d[oe])\s*)?(?:lotes?\b)?"
_RE_LOTES_PARA_VENDER = re.compile(
    rf"{_DIVIDIDO}[^.;]{{0,60}}\b{_PARA_VENDER}|\b{_PARA_VENDER}[^.;]{{0,60}}{_DIVIDIDO}|"
    r"\b(?:lotes|arrematad[oa]s|vendid[oa]s|leiload[oa]s|alienad[oa]s)\s+(?:distint|separad|independent|individua)\w+|"
    rf"\blotes?\b[^.;]{{0,80}}\b{_VENDER}[^.;]{{0,60}}\b{_EM_SEPARADO}|\b{_VENDER}[^.;]{{0,60}}\b{_EM_SEPARADO}[^.;]{{0,60}}\blotes?\b|"
    rf"\bcada\s+(?:um\s+dos\s+)?lotes?\b[^.;]{{0,60}}\b{_VENDER}|\b{_VENDER}\s+(?:de\s+)?{_UM_DOS_LOTES}|"
    r"\b(?:lances?|lanco|propostas?|disputas?|venda|pregao|arrematac(?:ao|oes))\b[^.;]{0,40}"
    r"\b(?:por\s+|(?:por|para|em|de|a)\s+(?:cada|um|qualquer)\s+(?:(?:um\s+)?dos\s+)?)lotes?\b|"
    r"\blotes?\s+(?:autonom|avuls)\w+")
_RE_SEM_VENDA_SEPARADA = re.compile(
    r"\b(?:nao|vedad[oa]|proibid[oa]|impossibilidade|impossivel|inviavel|indivis\w+|sem\s+(?:a\s+)?possibilidade|nem|"
    r"(?:em|num|por)\s+(?:um\s+)?(?:so|unico)\s+(?:lote|lance)|"
    r"conjuntamente|em\s+conjunto|globalmente|englobad\w+)\b")

_RE_PROIBE = re.compile(r"\b(?:nao\s+(?:sera\w*|e|sao|pode\w*|esta\w*)\s+(?:admit|permit|possive|aceit|autoriz|vend|arremat)\w*|(?:e|esta|fica)\s+(?:vedad|proibid)[oa]|"
                        r"conjuntamente|em\s+conjunto)\b")


def _vendem_os_lotes(n: str) -> bool:
    """O texto oferece os lotes em separado ("cada lote será vendido separadamente"), e não nega que o faça?"""
    for m in _RE_LOTES_PARA_VENDER.finditer(n):
        fim = _RE_PONTO_FINAL.search(n, m.end())
        depois = n[m.end():min(fim.start() if fim else len(n), m.end() + 80)]
        if not _RE_SEM_VENDA_SEPARADA.search(_antes_na_frase(n, m.start(), 120) + m.group(0)) and not _RE_PROIBE.search(depois):
            return True
    return False


def _so_partes_de_um_imovel(serie: _Serie) -> bool:
    """"Gleba 1 - pastagem, 5 ha" e "Gleba 2 - mata, 3 ha" podem ser as partes do imóvel de uma matrícula só."""
    imoveis = serie.numeros("imovel")
    if serie.rotulo == "lote":  # lote é coisa à venda, salvo se o texto diz que o imóvel se compõe deles ou se eles somam a área dele
        apresentacao = _antes_na_frase(serie.antes, len(serie.antes), 400)
        partes = [_areas_em(serie.textos[n])[:1] for n in imoveis]
        soma = sum(area for achada in partes for area in achada) if all(partes) else 0
        somam = (not re.search(r"\b(?:glebas|lotes|imoveis|areas|bens)\b", apresentacao)
                 and any(abs(area - soma) <= 0.005 * area for area in _areas_em(apresentacao)))
        compoem = bool(_RE_COMPOSICAO.search(apresentacao))
        # a regra da venda pode vir antes ou depois dos lotes
        if not (somam or compoem) or _vendem_os_lotes(serie.tudo) or (somam and len(imoveis) < 2):
            return False
        # o que vem depois do último lote (matrícula, avaliação) é do imóvel inteiro
        _, ultimo, titulo = serie.titulos[-1]
        com_matricula = [n for n in serie.numeros() if serie.matriculas[n]]
        com_valor = [n for n in serie.numeros() if _valores_em(serie.textos[n])]
        if com_matricula == [ultimo] and not serie.fora and not _matricula_propria(titulo):
            return not com_valor or com_valor == [ultimo]
        return not com_matricula and (com_valor in ([], [ultimo]) if not serie.fora else len(serie.fora) == 1 and len(com_valor) < 2)
    if any(serie.matriculas[n] for n in imoveis):
        return serie.rotulo in ("gleba", "area") and len(set().union(*(serie.matriculas[n] for n in imoveis))) < 2
    com_valor = sum(1 for n in imoveis if _valores_em(serie.textos[n]))
    if serie.rotulo in ("gleba", "area"):
        return len(serie.fora) == 1 or com_valor < 2
    return len(serie.fora) == 1 and com_valor < 2


def _serie_de_imoveis(linhas: list[_Linha]) -> tuple[Optional[_Serie], Optional[_Serie]]:
    """A série de títulos que separa imóveis, e a dos "Lote N" que são partes de um imóvel só (``None`` se não há).

    Não servem: números fora de ordem (referências no texto), cláusulas numeradas ("ITEM 2 - DA
    OCUPAÇÃO") e as partes de um imóvel só. Com séries uma dentro da outra (lote com subitens), a
    unidade é a de fora, que é a que se vende.
    """
    todos: dict[str, list[tuple[int, int, str]]] = {}
    visiveis = [i for i, l in enumerate(linhas) if l.n and not l.borda]
    for k, i in enumerate(visiveis):
        titulo = _titulo_de_item(linhas[i], linhas[visiveis[k - 1]] if k else None,
                                 linhas[visiveis[k + 1]] if k + 1 < len(visiveis) else None)
        if titulo:
            todos.setdefault(titulo[0], []).append((i, titulo[1], titulo[2]))
    lotes_partes = None
    for rotulo, titulos in sorted(todos.items(), key=lambda par: par[1][0][0]):
        ordem = list(dict.fromkeys(n for _, n, _ in titulos))
        if len(ordem) < 2 or ordem != sorted(ordem):
            continue
        serie = _analisar_serie(rotulo, titulos, todos, linhas)
        imoveis, partes = len(serie.numeros("imovel")), _so_partes_de_um_imovel(serie)
        if imoveis >= 2 and not partes:
            return serie, None
        if (rotulo == "lote" and not partes) or (imoveis == 1 and serie.numeros("bem") and not (rotulo == "lote" and partes)):
            return serie, None
        if rotulo == "lote":
            lotes_partes = serie
    return None, lotes_partes


# --------------------------------------------------------------------------- #
# Modo "itens": frases que citam os itens
# --------------------------------------------------------------------------- #

@dataclass
class _Frase:
    partes: list[tuple[int, int, int]]  # (linha, início, fim) de cada pedaço
    n: str = ""
    de_titulo: bool = False


_RE_CORTE = re.compile(r"[.;!?](?=\s+\S)")
_RE_ACABA_EM_DADO = re.compile(r"(?:r\s?\$\s?[\d.]+(?:,\d{2})?|\d\s?(?:ha|hectares?|m2)\)?)\s*$")  # "Valor: R$ 900.000,00"
_RE_ABREVIATURA = re.compile(r"(?:^|[^a-z0-9])(?:[a-z]|av|art|arts|sr|sra|dr|dra|fls?|mat|matr|nr|num|inc|ltda|cia|proc|reg|est|rod)$")


def _frases(linhas: list[_Linha], titulos: set[int]) -> list[_Frase]:
    """Frases do documento, com a posição de cada pedaço nas linhas (cabeçalhos ficam fora)."""
    frases: list[_Frase] = []
    aberta = vazia = em_dado = de_titulo = False
    for i, linha in enumerate(linhas):
        if not linha.n:
            vazia = True
            continue
        if linha.borda:
            continue
        p, inicio = linha.p, 0
        comeco = linha.texto.lstrip()[:1]
        if i in titulos or _rotulo(linha) or (vazia and not comeco.islower()) or (em_dado and (comeco.isupper() or comeco in "-•*")):
            aberta = False
        elif de_titulo and comeco.isupper() and not _em_caixa_alta(linha.texto, len(linha.texto)):
            aberta = False  # "EDITAL DE LEILÃO", e a frase na linha de baixo
        cortes = []
        for m in _RE_CORTE.finditer(p):
            seguinte = linha.texto[m.end():].lstrip()[:1]
            if m.group(0) == "." and (seguinte.islower() or _RE_ABREVIATURA.search(p[max(0, m.start() - 12):m.start()])):
                continue
            cortes.append(m.end())
        for fim in cortes + [len(p)]:
            if not p[inicio:fim].strip():
                continue
            if not aberta:
                frases.append(_Frase([], de_titulo=i in titulos and inicio == 0))
            frases[-1].partes.append((i, inicio, fim))
            aberta, inicio = fim == len(p), fim
        fecho = p.rstrip()
        em_dado = bool(_RE_ACABA_EM_DADO.search(linha.n))
        de_titulo = len(linha.n) <= 80 and _em_caixa_alta(linha.texto, len(linha.texto))
        aberta = aberta and not (fecho[-1:] in ("!", "?", ";") or
                                 (fecho[-1:] == "." and not _RE_ABREVIATURA.search(fecho[-13:-1])))
        vazia = False
    for frase in frases:
        frase.n = " ".join(" ".join(linhas[i].p[a:b] for i, a, b in frase.partes).split())
    return frases


_PLURAIS = {"lote": "lotes?", "item": "(?:item|itens)", "bem": "(?:bem|bens)", "imovel": "imove(?:l|is)", "gleba": "glebas?",
            "area": "areas?"}
_RE_EXCETO = re.compile(r"\b(?:exceto|salvo|menos|(?:(?:com|a)\s+)?excecao|excetuad\w+|ressalvad\w+)\b")
_RE_TODOS_SEM_NOME = re.compile(r"\b(?:tod|amb)[oa]s\b")  # "todos, menos o lote 2": a ressalva diz todos quem
_RE_ROTULO_NA_FRASE = re.compile(r"^[a-z][a-z0-9 ºª./()-]{1,60}(?::|\s-)\s*")
_RE_CITACAO_NO_COMECO = re.compile(
    r"^(?:(?:ja|apenas|somente|so|tanto|quanto|em\s+relacao|com\s+relacao|no\s+tocante|relativamente|constat\w+-se|verific\w+-se|consta|ha|recai)\s+)?"
    r"(?:(?:que|sobre|a|ao|para)\s+)?(?:[oa]s?|n[oa]s?|aos?)?\s*"
    r"(?:(?:valor(?:es)?|de\s+mercado|avaliac\w+|preco|lances?|onus|ocupacao|situacao|posse|"
    r"imove(?:l|is)|be(?:m|ns)|areas?|sitios?|terrenos?|glebas?|descrit[oa]s?|objeto|referentes?|"
    r"correspondentes?|constantes?|"
    r"n[oa]s?|d[oa]s?|ao?)\s+){0,5}$"
)
# o que pode separar duas orações da mesma frase
_RE_LIGA_ORACOES = re.compile(
    r"[,;:)]\s*(?:(?:e|mas|porem|enquanto|ja|estando|sendo|ficando|permanecendo|encontrando-se|achando-se|ao\s+passo\s+que)\s+)?|"
    r"\b(?:e|mas|porem|enquanto|ja|estando|sendo|ficando|permanecendo|encontrando-se|achando-se|ao\s+passo\s+que)\s+"
)
_RE_SO_LIGA = re.compile(  # "o lote 1 (matrícula X)", "o lote 1, assim como o lote 2": uma citação só
    r"^[\s,()-]*(?:(?:e|ou|assim\s+como|bem\s+como|tal\s+como|como|quanto|e\s+tambem)\s+)?(?:[oa]s?\s+)?(?:d[oa]s?\s+)?"
    r"(?:imovel\s+)?(?:(?:d[ae]|objeto\s+da|de)\s+)?$"
)
_RE_PREDICADO = re.compile(
    r"\b(?:esta|estao|estando|encontra(?:m|ndo)?(?:-se)?|acha(?:m|ndo)?-se|possu(?:i|em)|tem|ha|consta[mn]?\w*|existe[m]?|foi|foram|sao|"
    r"permanece\w*|continua[m]?|recai|recaem|nao|sem|(?:des)?ocupad[oa]s?|livres?|arrendad[oa]s?|locad[oa]s?|invadid[oa]s?|vag[oa]s?)\b"
)
_RE_IGUAL_AO_OUTRO = re.compile(r"\b(?:tambem|igualmente|idem|respectivamente|mesm[oa]s?|ambos)\b")
_RE_IMPESSOAL = re.compile(r"^(?:ja\s+)?(?:ha|existe[m]?|consta[m]?|recai|recaem|incide[m]?|foi|foram|verific\w+|constat\w+)\b")
_RE_LOCAL = re.compile(  # "há posseiros NO lote 1", "penhora SOBRE o imóvel da matrícula X"
    r"\b(?:n[oa]s?|sobre\s+[oa]s?)\s+(?:(?:imove(?:l|is)|areas?|glebas?|sitios?|terrenos?|objeto|d[eoa]s?)\s+){0,3}$")
_RE_O_IMOVEL = re.compile(r"(?:^|[^a-z])(?:[oa]|ao|n[oa]|est[ea]|do)\s+(?:(?:referid|citad|mencionad|presente)[oa]?\s+)?(?:imovel|propriedade)\b")
_RE_ASSUNTO_DO_LEILAO = re.compile(r"\b(?:comiss\w+|leil\w+|pagament\w+|lances?|lanco|arremata\w+|edital|processo|vara|visita\w*|pracas?)\b")


@dataclass
class _Citacao:
    """Um grupo de itens citado numa frase ("os lotes 1 e 2", "a matrícula X", "os demais lotes")."""

    ini: int
    fim: int
    itens: set
    corte: int = -1   # onde começa a oração que a citação abre (-1: citada no meio de uma oração)
    demais: bool = False


class _Citacoes:
    """Diz de que itens uma frase fala, pelo número, pela matrícula ou por "todos"."""

    def __init__(self, serie: _Serie):
        self.numeros = set(serie.classes)
        self.matriculas = serie.matriculas
        # "imóveis 1 e 2" também são os lotes 1 e 2, salvo se os lotes têm subitens numerados
        rotulos = _PLURAIS[serie.rotulo] + ("" if serie.com_subitens else "|imoveis|bens")
        # "lote 1 ha posseiros" é o verbo haver sem acento, e não um hectare
        hectare = r"ha\b(?=\s*(?:$|[^\sa-z]|(?:de|d[oa]s?|com|e|ou|em|n[oa]s?|cada)\b))"
        algarismo = rf"0*(?:\d{{1,3}})(?![\d/%]|[.,]\d|\s*(?:{hectare}|(?:hectares?|m2|metros)\b))" + r"|[ivx]{1,6}(?![\w])"
        liga = r"(?:,?\s*\b(?:assim\s+como|bem\s+como|tal\s+como|e\s+tambem|quanto|como)\b|,|/|\be\b|\bou\b|\ba\b|\bao\b)"
        self.por_numero = re.compile(
            rf"\b(?P<rotulo>{rotulos})\s+(?:n[º.os]*\s*)?(?P<lista>(?:{algarismo})(?:\s*\([a-z ]+\))?"
            rf"(?:\s*{liga}\s*(?:[oa]\s+)?(?:d?[oa]\s+)?(?:(?:{rotulos})\s+)?(?:n[º.os]*\s*)?(?:{algarismo})(?:\s*\([a-z ]+\))?)*)"
        )
        # "o primeiro lote", "os 1º e 2º lotes"; "o de nº 2"
        ordinal = rf"(?:0*\d{{1,3}}\s?[ºª°]|{'|'.join(_ORDINAL)})"
        self.por_ordinal = re.compile(
            rf"(?<!\w)(?<!decimo )(?<!decima )(?P<lista>{ordinal}(?:(?:\s*,|\s+e)\s+(?:[oa]\s+)?{ordinal})*)\s+(?:{_PLURAIS[serie.rotulo]})\b")
        self.por_elipse = re.compile(rf"\b[oa]s?\s+de\s+n[º°o.s]*\s*(?P<lista>(?:{algarismo})(?:\s*{liga}\s*(?:{algarismo}))*)")
        self.algum = re.compile(rf"\b(?:{rotulos}|[oa]s?\s+de\s+n[º°o.s]*\s*\d|imoveis|lotes|itens|bens|propriedades|mat|tod[oa]s|demais|outr[oa]s|restantes)")
        nomes = ["lotes", "imoveis", "itens", "bens", "propriedades"]
        nomes += {"gleba": ["glebas"], "area": ["areas"]}.get(serie.rotulo, [])
        nome = rf"(?:{'|'.join(nomes)})\b(?!\s+(?:vizinh|confront|lindeir|moveis|da\s+regiao|e\s+direitos))"
        self.por_todos = re.compile(
            rf"\b(?:tod[oa]s\s+(?:el[ea]s\b|(?:[oa]s|esses|estes)\s+(?:(?:dois|tres|quatro|referid[oa]s|demais)\s+)?{nome})|"
            rf"amb[oa]s\s+(?:[oa]s\s+)?{nome}|nenhum[a]?\s+d[oa]s\s+{nome}|cada\s+um[a]?\s+d[oa]s\s+{nome}|"
            rf"[na]?[oa]s\s+(?:dois|duas|tres|quatro|cinco|\d{{1,2}})\s+{nome})"
        )
        self.sujeito = re.compile(
            rf"^(?:[oa]s\s+)(?:referid[oa]s\s+)?{nome}(?:\s+(?:acima|supra|descrit[oa]s|objeto|relacionad[oa]s|deste|do)(?:\s+\w+){{0,3}})?\s+"
            r"(?:(?:se|nao|ja)\s+)?(?:encontram|estao|sao|possuem|foram|acham|permanecem|tem|contam|continuam|apresentam)\b"
        )
        self.plural = re.compile(rf"\b[oa]s\s+{nome}(?!\s+(?:n[º.]|\d|[ivx]+\b))")
        self.por_demais = re.compile(
            rf"\b(?:tod[oa]s\s+)?[oa]s\s+(?:(?:demais|outr[oa]s|restantes)\s+{nome}|{nome}\s+(?:restantes|remanescentes)|"
            r"(?:demais|outr[oa]s|restantes)(?=\s*,?\s*(?:(?:se|nao|ja)\s+)?(?:estao|encontram|acham|sao|possuem|tem|permanecem|"
            r"(?:des)?ocupad|livres|arrendad)))"
        )

    def ler(self, frase: str) -> tuple[set, bool, bool]:
        """``(itens citados, fala de todos, a citação abre a frase)``; confrontação não é citação."""
        citacoes, todos = self.citacoes(frase)
        itens = set().union(*(c.itens for c in citacoes))
        return itens, todos, any(c.corte >= 0 and c.corte <= self._corpo(frase) for c in citacoes)

    @staticmethod
    def _corpo(frase: str) -> int:
        m = _RE_ROTULO_NA_FRASE.match(frase)
        return m.end() if m else 0

    def citacoes(self, frase: str, anteriores: Iterable = ()) -> tuple[list[_Citacao], bool]:
        """As citações de itens da frase, em ordem, e se ela fala de todos eles.

        ``anteriores``: itens citados na frase de antes, para o caso de "Os demais estão ocupados".
        """
        if not self.algum.search(frase):
            return [], False

        def confronta(pos: int) -> bool:
            return bool(_RE_CONFRONTO.search(frase[max(0, pos - 90):pos]))

        achadas = [_Citacao(m.start(), m.end(), self._numeros(m.group("lista"))) for m in self.por_numero.finditer(frase)]
        achadas += [_Citacao(m.start(), m.end(), self._numeros(m.group("lista"))) for m in self.por_elipse.finditer(frase)]
        for m in self.por_ordinal.finditer(frase):
            ditos = {int(d) if d else _ORDINAL.index(next(p for p in _ORDINAL if re.fullmatch(p, palavra))) + 1
                     for d, palavra in re.findall(r"0*(\d{1,3})\s?[ºª°]|([a-z]{2,})", m.group("lista"))}
            achadas.append(_Citacao(m.start(), m.end(), ditos & self.numeros))
        for pos, numeros in _mencoes_de_matricula(frase) if "mat" in frase else ():
            m = _txt._RE_MATRICULA.match(frase, pos)
            donos = {n for n, proprias in self.matriculas.items() if proprias & set(numeros)}
            achadas.append(_Citacao(pos, _txt._lista_de_numeros(frase, m)[1] if m else pos + 1, donos))
        achadas = sorted((c for c in achadas if c.itens and not confronta(c.ini)), key=lambda c: c.ini)
        demais = [_Citacao(m.start(), m.end(), set(), demais=True) for m in self.por_demais.finditer(frase) if not confronta(m.start())]
        if demais:
            citados = set().union(*(c.itens for c in achadas)) or set(anteriores)
            for c in demais:
                c.itens = self.numeros - citados if citados else set(self.numeros)
            achadas = sorted((c for c in achadas + demais if c.itens), key=lambda c: c.ini)
        juntas: list[_Citacao] = []
        for c in achadas:
            if juntas and not c.demais and not juntas[-1].demais and _RE_SO_LIGA.match(frase[juntas[-1].fim:c.ini]):
                juntas[-1].itens |= c.itens
                juntas[-1].fim = c.fim
            elif not juntas or c.ini >= juntas[-1].fim:
                juntas.append(c)
        corpo, anterior = self._corpo(frase), 0
        for c in juntas:
            c.corte = self._corte(frase, anterior, corpo, c.ini)
            anterior = c.fim
        todos = not demais and (bool(self.sujeito.match(frase[corpo:])) or any(
            not confronta(m.start()) for m in self.por_todos.finditer(frase)))
        return juntas, todos

    @staticmethod
    def _corte(frase: str, anterior: int, corpo: int, ini: int) -> int:
        """Onde começa a oração que a citação em ``ini`` abre; -1 se ela está no meio de uma oração."""
        if not anterior:
            for inicio in {0, corpo if corpo <= ini else 0}:
                if _RE_CITACAO_NO_COMECO.match(frase[inicio:ini]):
                    return 0
        perto = max(anterior, ini - 90)
        for m in reversed(list(_RE_LIGA_ORACOES.finditer(frase, perto, ini))):
            if _RE_CITACAO_NO_COMECO.match(frase[m.end():ini]):
                return m.start()
        return -1

    def _numeros(self, lista: str) -> set:
        vistos: list[int] = []
        for m in re.finditer(r"(?P<ate>\ba\s+|\bao\s+)?(?:\b0*(?P<n>\d{1,3})\b|\b(?P<r>[ivx]{1,6})\b)", re.sub(r"\([^)]*\)", " ", lista)):
            numero = int(m.group("n")) if m.group("n") else _romano(m.group("r"))
            if m.group("ate") and vistos and numero > vistos[-1]:  # "lotes 1 a 5"
                vistos.extend(range(vistos[-1] + 1, numero))
            vistos.append(numero)
        return set(vistos) & self.numeros


# --------------------------------------------------------------------------- #
# Modo "itens": onde acaba o último item
# --------------------------------------------------------------------------- #

@dataclass
class _Bloco:
    """Linha com rótulo, ou frase que abre linha, com as linhas que a continuam."""

    ini: int          # índice da primeira linha
    rotulo: str = ""
    depois_de_vazia: bool = False
    n: str = ""


_RE_CONTINUA_A_LISTA = re.compile(r"^(?:(?:r|av)\s*[.\-]?\s*\d|[-•▪●*]\s|[a-z]\)|\()")
# rótulos que também são campo de um item quando não são cláusula
_RE_CAMPO_POSSIVEL = re.compile(
    rf"^(?:{_ARTIGO})?(?:onus|debitos|preco|lances?|hipoteca|visitacao|pagamento|forma\s+de\s+pagamento|recursos?|transferencia)\b")
_RE_CAMPO_DO_IMOVEL = re.compile(
    r"\b(?:benfeitorias?|ocupacao|onus|gravames|avaliac\w+|avaliado|area|matricula|ccir|cib|car|incra|localizac\w+|local|descric\w+|"
    r"confront\w+|divisas|observac\w+|debitos?|dividas?|lances?|endereco|proprietari[oa]s?|valor|preco|cadastro|acesso|vegetacao|"
    r"georreferenciamento|situacao|estado|caracteristicas|posse)\b"
)
_RE_ONUS_CONCRETO = re.compile(r"\b(?:r|av)\s*[.\-]?\s*\d{1,3}\b|\bem\s+favor\s+d[eoa]\b")
_RE_FALA_DO_IMOVEL = re.compile(r"\bimove(?:l|is)\b|\bmatriculas?\b|\bposse\w*\b|\bocupad\w+\b|\b(?:r|av)\s*[.\-]\s*\d{1,3}\b")
_RE_IMOVEL_E_O_SUJEITO = re.compile(
    r"(?:^|[.;:,]\s*|\be\s+|\bque\s+)(?:(?:o|este|dito)\s+)?(?:(?:referido|citado|mencionado)\s+)?imovel\b|"
    r"^sobre\s+o\s+(?:referido\s+)?imovel\b|\bmatricula\b|\b(?:r|av)\s*[.\-]\s*\d{1,3}\b")
_RE_DEPOSITADO = re.compile(r"^(?:local\w*|endereco)\b[^:]{0,30}:|\bdeposit\w+|\bguardad[oa]\b|\b(?:em|num)\s+(?:um\s+)?imovel\b")

# afirmação sobre um imóvel só, mesmo sob título de cláusula geral
_RE_GRAVAME = re.compile(
    r"\b(?:penhoras?|hipotecas?|indisponibilidades?|arrestos?|sequestros?|usufrutos?|alienac\w+\s+fiduciaria|servid\w+|onus|gravames?|"
    r"debitos?|dividas?)\b")
_RE_GRAVAME_CONCRETO = re.compile(
    r"\b(?:r|av)\s*[.\-]?\s*\d{1,3}\b|\bem\s+favor\s+d[eoa]\b|\bconsta[mn]?\w*|\bha\b|\bnos\s+autos\b|\baverbad\w+|\bregistrad\w+|\brecai\w*|r\s?\$")
_RE_OCUPACAO_AFIRMADA = re.compile(
    r"\b(?:esta|estao|encontra(?:m)?(?:-se)?|acha(?:m)?-se|consta[m]?|permanece[m]?|imovel|continua[m]?)\s+(?:\w+\s+){0,2}?"
    r"(?:ocupad|arrendad|locad|alugad|invadid|habitad)|\bocupad[oa]s?\s+(?:por|pel[oa]s?)\b|\bposseir\w+|\binvasor\w*|"
    r"\b(?:contrato|existencia)\s+de\s+(?:arrendamento|locacao|parceria|comodato)|\b(?:arrendatari|inquilin|meeir|caseir)\w+")
_RE_ESTADO_DO_IMOVEL = re.compile(
    r"\b(?:o|a|este|referid[oa])\s+(?:imovel|area|gleba|propriedade|terreno|sitio|fazenda)\s+(?:\w+\s+){0,2}?"
    r"(?:esta|encontra-se|encontra|possui|tem|acha-se|consta|permanece)\b")
_RE_HIPOTESE = re.compile(r"\b(?:caso|se\s+(?:houver|estiver|existir\w*)|havendo|eventua\w*|na\s+hipotese|porventura|quando)\b")
_RE_CLAUSULA_DE_PRAXE = re.compile(
    r"\b(?:sera[o]?|devera\w*|podera\w*|ficara\w*|extingu\w+|sub-?\s?rog\w+|parcel\w+|garanti\w+|intimad\w+|intimac\w+|baixas?|cancel\w+|"
    r"levantamento|art\.?|artigo|independente\w*|correra\w*|cabera\w*)\b|\bestado\s+(?:de\s+\w+\s+)?em\s+que\s+se\b")


def _afirma_de_um_imovel(n: str) -> bool:
    """A frase afirma ônus, ocupação ou estado de "o imóvel", sem dizer qual, e não é hipótese nem praxe?"""
    def sem_hipotese(m: Optional[re.Match[str]]) -> bool:
        return bool(m) and not _RE_HIPOTESE.search(n[:m.start()])

    if sem_hipotese(_RE_OCUPACAO_AFIRMADA.search(n)):
        return True
    gravame = _RE_GRAVAME.search(n, _RE_ROTULO_NA_FRASE.match(n).end() if _RE_ROTULO_NA_FRASE.match(n) else 0)
    praxe = _RE_CLAUSULA_DE_PRAXE.search(n)
    if sem_hipotese(gravame) and (not praxe or _RE_GRAVAME_CONCRETO.search(n[:praxe.start()])):
        return True
    return not praxe and sem_hipotese(_RE_ESTADO_DO_IMOVEL.search(n))


def _blocos(linhas: list[_Linha], ini: int, fim: int) -> list[_Bloco]:
    blocos: list[_Bloco] = []
    anterior, vazia = "", False
    for i in range(ini, fim):
        linha = linhas[i]
        if not linha.n:
            vazia = True
            continue
        if linha.borda:
            continue
        rotulo = _rotulo(linha)
        if re.match(r"^(?:[oa]s?|n[oa]s?|em)\s", rotulo) or _RE_CONTINUA_A_LISTA.match(linha.n):
            rotulo = ""
        fechada = bool(re.search(r"[.!?]\s*$", anterior)) or (vazia and not re.search(r"[,;:]\s*$", anterior))
        continua = (not rotulo and anterior and not _RE_LOCAL_E_DATA.match(linha.n)
                    and (not fechada or _RE_CONTINUA_A_LISTA.match(linha.n) or linha.texto.lstrip()[:1].islower()))
        if continua and blocos:
            blocos[-1].n += " " + linha.n
        else:
            blocos.append(_Bloco(i, rotulo, vazia, linha.n))
        anterior, vazia = linha.n, False
    return blocos


def _destino_do_fim(linhas: list[_Linha], titulos: list[tuple[int, int, str]], *, do_alvo: bool,
                    citacoes: Optional[_Citacoes] = None) -> list[tuple[_Bloco, str]]:
    """O último item não tem título seguinte que o encerre: diz, bloco a bloco, o que ainda é dele.

    Cada bloco sai como "item", "geral" ou "duvida". Serve de régua a forma dos itens anteriores:
    rótulo que aparece dentro deles é campo de item ("DOS ÔNUS:", "VISITAÇÃO:"), e não cláusula; e
    frase solta além do que eles costumam ter já não é, com certeza, a descrição do último. Encerram
    o item o título de cláusula geral, a linha com rótulo que cita vários itens e o fecho com local
    e data. Quando o último item é o do anúncio, um rótulo de total também encerra, para que a soma
    não passe por dado do item, e a frase solta fica com ele.
    """
    limites = [i for i, _, _ in titulos] + [len(linhas)]
    campos: Counter = Counter()
    soltas, com_vazia = 0, False
    for ini, fim in zip(limites[:-2], limites[1:-1]):
        anteriores = _blocos(linhas, ini, fim)
        campos |= Counter(b.rotulo for b in anteriores[1:] if b.rotulo)
        com_vazia = com_vazia or any(b.depois_de_vazia for b in anteriores[1:])
        seguidas = 0
        for bloco in anteriores[1:]:
            seguidas = 0 if bloco.rotulo else seguidas + 1
            soltas = max(soltas, seguidas)
    com_artigo = any(re.match(_ARTIGO, rotulo) for rotulo in campos)
    ultimo = _blocos(linhas, limites[-2], limites[-1])
    vistos: Counter = Counter()

    def titulo_geral(bloco: _Bloco) -> bool:
        return bool(bloco.rotulo and _RE_TITULO_GERAL.match(bloco.rotulo)
                    and _em_caixa_alta(linhas[bloco.ini].texto, len(bloco.rotulo)))

    def cita_varios(bloco: _Bloco) -> bool:
        if not bloco.rotulo or citacoes is None:
            return False
        citados, todos, _ = citacoes.ler(bloco.n[:200])
        return len(citados) > 1 or todos

    def e_campo_de_imovel(rotulo: str) -> bool:
        return bool(_RE_CAMPO_DO_IMOVEL.search(rotulo)) and not re.search(r"\d{2}", rotulo)  # "matrícula 11.111:" é citação

    def e_clausula(bloco: _Bloco) -> bool:
        return bool(re.match(_ARTIGO, bloco.rotulo)) and not com_artigo

    def decide(bloco: _Bloco) -> Optional[bool]:
        """O bloco já responde a :func:`falta_campo`? ``None``: é preciso olhar o seguinte."""
        if _RE_LOCAL_E_DATA.match(linhas[bloco.ini].n):
            return False
        if not bloco.rotulo or bloco.rotulo in campos:
            return None
        if (titulo_geral(bloco) and not _RE_CAMPO_POSSIVEL.match(bloco.rotulo)) or cita_varios(bloco):
            return False
        if (e_campo_de_imovel(bloco.rotulo) and not titulo_geral(bloco) and not e_clausula(bloco)
                and (com_vazia or not bloco.depois_de_vazia)):
            return True
        return None

    decisivos = [(k, resposta) for k, resposta in enumerate(map(decide, ultimo)) if resposta is not None]
    onde_vem: dict[str, list[int]] = {}
    for k, bloco in enumerate(ultimo):
        if bloco.rotulo in campos:
            onde_vem.setdefault(bloco.rotulo, []).append(k)

    def falta_campo(k: int) -> bool:
        """Depois do bloco ``k`` ainda vem um campo que é dos itens e que este não mostrou?"""
        d = bisect_right(decisivos, (k, True))
        limite, resposta = decisivos[d] if d < len(decisivos) else (len(ultimo), False)
        return resposta or any(
            vistos[rotulo] < campos[rotulo] and k < onde[-1] and onde[bisect_right(onde, k)] < limite
            for rotulo, onde in onde_vem.items())

    destinos: list[tuple[_Bloco, str]] = []
    fase, na_sequencia = "item", 0
    for k, bloco in enumerate(ultimo):
        rotulo, destino = bloco.rotulo, "item"
        if k == 0:
            pass
        elif fase == "geral":
            destino = "duvida" if not do_alvo and rotulo in campos and not vistos[rotulo] else "geral"
        elif _RE_LOCAL_E_DATA.match(linhas[bloco.ini].n):
            fase = destino = "geral"
        elif rotulo in campos and vistos[rotulo] < campos[rotulo]:
            vistos[rotulo] += 1
            na_sequencia = 0
        elif cita_varios(bloco) or (do_alvo and _RE_ROTULO_DE_TOTAL.search(rotulo)):
            fase = destino = "geral"
        elif titulo_geral(bloco):
            if _RE_CAMPO_POSSIVEL.match(rotulo) and falta_campo(k):
                pass  # campo que só este item tem, no meio dos outros
            elif _RE_CAMPO_POSSIVEL.match(rotulo) and _RE_ONUS_CONCRETO.search(bloco.n[len(rotulo):]):
                destino = "item" if do_alvo else "duvida"
            else:
                fase = destino = "geral"
        elif do_alvo:
            pass
        elif fase == "duvida":
            destino = "duvida"
        else:
            separado = bloco.depois_de_vazia and not com_vazia and not falta_campo(k)
            if rotulo:
                do_item = not separado and not e_clausula(bloco) and rotulo not in campos and e_campo_de_imovel(rotulo)
                na_sequencia = 0
            else:
                na_sequencia += 1
                do_item = falta_campo(k) or (not separado and na_sequencia <= soltas)
            if not do_item:
                fase = destino = "duvida"
        destinos.append((bloco, destino))
    return destinos


def _fim_do_ultimo(linhas: list[_Linha], titulos: list[tuple[int, int, str]], citacoes: Optional[_Citacoes] = None) -> int:
    """Até onde vai o último item, se ele for o do anúncio."""
    for bloco, destino in _destino_do_fim(linhas, titulos, do_alvo=True, citacoes=citacoes):
        if destino != "item":
            return bloco.ini
    return len(linhas)


# --------------------------------------------------------------------------- #
# Modo "itens": a separação
# --------------------------------------------------------------------------- #

def _estados_por_itens(linhas: list[_Linha], serie: _Serie, escolhidos: set, citacoes: _Citacoes) -> list[str]:
    """De quem é cada linha: "T" do alvo, "O" de outro item, "D" sem dono certo, "" geral."""
    estado = [""] * len(linhas)
    unico = len(serie.numeros("imovel")) == 1
    limites = [i for i, _, _ in serie.titulos] + [len(linhas)]
    for k, (ini, numero, _) in enumerate(serie.titulos):
        fim, classe, abertura = limites[k + 1], serie.classes[numero], serie.aberturas[numero]
        if numero in escolhidos:
            dono = "T"
        elif classe == "texto" and serie.rotulo != "lote":
            # cláusula com o rótulo dos itens é geral; o que não se sabe o que é fica em dúvida
            dono = "" if unico or _RE_CLAUSULA.match(abertura) or _RE_SOBRE_O_IMOVEL.match(abertura) else "D"
        else:
            dono = "O"
        estado[ini:fim] = [dono] * (fim - ini)
        outro_bem = dono == "O" and classe == "bem" and unico
        if dono in ("T", "O") and k == len(serie.titulos) - 1:
            destinos = _destino_do_fim(linhas, serie.titulos, do_alvo=dono == "T", citacoes=citacoes)
        elif outro_bem:
            destinos = [(bloco, "item") for bloco in _blocos(linhas, ini, fim)]
        else:
            continue
        for (bloco, destino), ate in zip(destinos, [b.ini for b, _ in destinos[1:]] + [fim]):
            novo = {"item": dono, "geral": "", "duvida": "D"}[destino]
            if outro_bem and bloco.ini != ini:
                # depois de um trator, "o imóvel" só pode ser o único do edital; "depositado em imóvel", não
                if _RE_IMOVEL_E_O_SUJEITO.search(bloco.n) and not _RE_DEPOSITADO.search(bloco.n):
                    novo = ""
                elif _RE_FALA_DO_IMOVEL.search(bloco.n):
                    novo = "D"
            estado[bloco.ini:ate] = [novo] * (ate - bloco.ini)
    return estado


def _pedacos_por_frase(linhas: list[_Linha], serie: _Serie, escolhidos: set, citacoes: _Citacoes,
                       estado: list[str]) -> dict[int, list[tuple[int, int, str]]]:
    """Frases cujo dono não é o do trecho em que estão: a que fala de todos os itens, ou só de um deles."""
    titulos = {i for i, _, _ in serie.titulos}
    inicios = sorted(titulos)
    numero_em = {i: n for i, n, _ in serie.titulos}
    mudancas: dict[int, list[tuple[int, int, str]]] = {}
    anteriores: set = set()
    for frase in _frases(linhas, titulos):
        linha = frase.partes[0][0]
        if frase.de_titulo:
            anteriores = set()
            continue
        k = bisect_right(inicios, linha) - 1
        dono = numero_em[inicios[k]] if k >= 0 else None
        no_ultimo = k == len(inicios) - 1
        citadas, todos = citacoes.citacoes(frase.n, anteriores)
        anteriores = set().union(*(c.itens for c in citadas))
        donos = _donos_da_frase(frase, estado[linha], citadas, todos, escolhidos, citacoes)
        if (not donos and citadas and estado[linha] == "T" and no_ultimo and not anteriores & escolhidos
                and not _RE_ROTULO_NA_FRASE.match(frase.n) and not re.search(rf"\b(?:imovel|{_BEM_A_VENDA})\b", frase.n)):
            # "O acesso passa pelo lote 1", solta depois do último lote, que é o do anúncio
            donos = [(0, len(frase.n), "D")]
        if todos and dono is not None and not (anteriores | {dono}) & escolhidos and len(serie.matriculas[dono]) > 1:
            # "todos os imóveis" pode ser só os do próprio lote
            donos = [(0, len(frase.n), "D")] if no_ultimo else []
        if (not citadas and not todos and estado[linha] == "" and no_ultimo and dono not in escolhidos
                and serie.classes[dono] != "bem" and _afirma_de_um_imovel(frase.n)):
            donos = [(0, len(frase.n), "D")]  # "o imóvel", dito depois do lote de outro: pode ser esse lote
        for ini, fim, novo in donos:
            for i, a, b in _pedaco_nas_linhas(frase, linhas, ini, fim):
                mudancas.setdefault(i, []).append((a, b, novo))
    return mudancas


def _pedaco_nas_linhas(frase: _Frase, linhas: list[_Linha], ini: int, fim: int) -> list[tuple[int, int, int]]:
    """O trecho ``ini:fim`` do texto normalizado da frase, nas posições de cada linha."""
    if ini <= 0 and fim >= len(frase.n):
        return frase.partes
    pedacos, pos = [], 0
    for i, a, b in frase.partes:
        dentro = []
        for palavra in re.finditer(r"\S+", linhas[i].p[a:b]):
            x, y = max(ini, pos), min(fim, pos + len(palavra.group(0)))
            if x < y:
                dentro += [a + palavra.start() + x - pos, a + palavra.start() + y - pos]
            pos += len(palavra.group(0)) + 1
        if dentro:
            pedacos.append((i, dentro[0], dentro[-1]))
    return pedacos


def _donos_da_frase(frase: _Frase, atual: str, citadas: list[_Citacao], todos: bool, escolhidos: set,
                    citacoes: _Citacoes) -> list[tuple[int, int, str]]:
    """De quem é cada pedaço da frase que cita itens: ``(início, fim, dono)``; vazio se não muda nada.

    A frase que dá a situação de cada lote ("o lote 1 está ocupado e o lote 2, desocupado") é dividida
    em orações; se não dá para dividir com segurança e ela cita o do anúncio, vai inteira para a dúvida.
    """
    n = frase.n
    tudo = len(n)

    def inteira(novo: str) -> list[tuple[int, int, str]]:
        return [(0, tudo, novo)] if novo != atual else []

    def das(itens: set) -> str:
        return "O" if not itens & escolhidos else "T" if itens <= escolhidos else ""

    exceto = _RE_EXCETO.search(n)
    fora = next((c for c in citadas if exceto and not c.demais and 0 <= c.ini - exceto.end() <= 30), None)
    if fora:
        antes = set().union(*(c.itens for c in citadas if c.fim <= exceto.start()))
        resto = n[:exceto.start()] + " " + n[fora.fim:]
        if todos or citacoes.plural.search(resto) or _RE_TODOS_SEM_NOME.search(resto):
            antes = citacoes.numeros
        if fora.itens & escolhidos:
            return inteira(atual if atual == "O" else "D")
        if antes & escolhidos:
            virgula = n.find(",", fora.fim)
            so_a_ressalva = not _RE_PREDICADO.search(n[:exceto.start()])  # "todos, exceto o lote 3, estão ocupados"
            fim = tudo if not so_a_ressalva else virgula + 1 if 0 <= virgula <= fora.fim + 40 else fora.fim
            return [(0, tudo, ""), (exceto.start(), fim, "O")]

    citados = set().union(*(c.itens for c in citadas))
    oracoes = [c for c in citadas if c.corte >= 0]
    limites = [c.corte for c in oracoes] + [tudo]
    repete = bool(_RE_IGUAL_AO_OUTRO.search(n))
    completa = [not repete and bool(_RE_PREDICADO.search(n[c.corte:c.ini] + " " + n[c.fim:b])) for c, b in zip(oracoes, limites[1:])]
    if todos:
        alheias = [(c.corte, b, "O") for c, b, ok in zip(oracoes, limites[1:], completa) if ok and not c.itens & escolhidos]
        return [(0, tudo, ""), *alheias] if alheias or atual else []
    if not citadas:
        return []

    abre = bool(oracoes) and oracoes[0].corte == 0
    if any(c.itens != citadas[0].itens for c in citadas) and oracoes:
        if all(completa):
            donos = []
            for c, b in zip(oracoes, limites[1:]):
                novo = das(c.itens)
                if novo == "O" and any(outra.itens & escolhidos for outra in citadas if c.fim <= outra.ini < b):
                    novo = "D"
                donos.append((c.corte, b, novo))
            return donos
        if citados & escolhidos:
            return inteira("D")
        return inteira("O") if abre else [] if atual in ("T", "O") else inteira("D")
    if citados & escolhidos:
        if atual == "T":
            return []
        if any(c.itens != citadas[0].itens for c in citadas):
            return inteira("D")
        if abre or das(citados) == "T" and oracoes and all(completa):
            return [(0 if abre else oracoes[0].corte, tudo, das(citados))]
        if das(citados) == "T":
            return inteira("" if atual == "D" or _RE_IMPESSOAL.match(n) else atual)
        return inteira("D" if atual == "O" and not _RE_IMPESSOAL.match(n) else "")
    if abre:
        return inteira("O")
    unica = citadas[0]
    if (len(citadas) == 1 and _RE_IMPESSOAL.match(n) and not n[unica.fim:].strip(" .;") and (local := _RE_LOCAL.search(n[:unica.ini]))
            and not _RE_O_IMOVEL.search(n[:local.start()])):
        return inteira("O")  # "Há posseiros no lote 1.": é dele, esteja a frase onde estiver
    if oracoes and all(completa):
        return [(c.corte, b, "O") for c, b in zip(oracoes, limites[1:])]
    if atual in ("T", "O") or len(frase.partes) > 3:
        return []
    if oracoes or _RE_O_IMOVEL.search(n):
        return inteira("D")
    return [] if _RE_ASSUNTO_DO_LEILAO.search(n) else inteira("O")


def _textos_de(linhas: list[_Linha], estado: list[str], mudancas: dict[int, list[tuple[int, int, str]]],
               quais: tuple, *, borda: bool = True) -> list[str]:
    """O texto de cada linha que tem um dos estados pedidos; linha com mais de um dono sai em parte."""
    textos = []
    for i, linha in enumerate(linhas):
        if linha.borda and not borda:
            textos.append("")
        elif i not in mudancas:
            textos.append(linha.texto if estado[i] in quais else "")
        else:
            donos = [estado[i]] * len(linha.texto)
            for a, b, dono in mudancas[i]:
                donos[a:b] = [dono] * (b - a)
            textos.append("".join(ch if d in quais else " " for ch, d in zip(linha.texto, donos)).strip())
    return textos


def _com_as_linhas_dos_itens(linhas: list[_Linha]) -> list[_Linha]:
    """Com um item por página, a frase de praxe que se repete neles parece cabeçalho: aqui volta a ser texto.

    Cabeçalho ou rodapé de verdade aparece também antes do primeiro item, ou em todas as páginas.
    """
    primeiro = next((i for i, l in enumerate(linhas) if not l.borda and _titulo_de_item(l, None, None)), None)
    if primeiro is None or not any(l.borda for l in linhas):
        return linhas
    antes = {chave_de_linha(l.texto) for l in linhas[:primeiro] if l.borda}
    paginas: dict[str, set] = {}
    for l in linhas:
        if l.borda:
            paginas.setdefault(chave_de_linha(l.texto), set()).add(l.pagina)
    com_texto = len({l.pagina for l in linhas if l.n})
    dos_itens = {chave for chave, onde in paginas.items() if chave not in antes and len(onde) < com_texto}
    return [replace(l, borda=False) if l.borda and chave_de_linha(l.texto) in dos_itens else l for l in linhas]


def _por_itens(doc: DocumentoLido, linhas: list[_Linha], alvo: Optional[Alvo]) -> Optional[Recorte]:
    linhas = _com_as_linhas_dos_itens(linhas)
    serie, partes = _serie_de_imoveis(linhas)
    if serie is None:
        if partes is None:
            return None
        # a área do anúncio é a de um dos lotes, e não a do imóvel inteiro: o que se vende pode ser só ele
        area = alvo.area_ha if alvo else None

        def e_a_do_anuncio(areas: list[float]) -> bool:
            return any(abs(a - area) <= 0.005 * area for a in areas)

        if area and not e_a_do_anuncio(_areas_em(partes.antes)) and any(
                e_a_do_anuncio(_areas_em(texto)[:1]) for texto in partes.textos.values()):
            return Recorte(itens=len(partes.numeros()), varios=True)
        return Recorte(partes=True)
    imoveis = serie.numeros("imovel")
    itens = len([n for n in serie.numeros() if serie.rotulo == "lote" or serie.classes[n] != "texto"])
    sem_recorte = Recorte(itens=itens, varios=True)
    if alvo is None or alvo.vazio or not serie.unica or not imoveis:
        return sem_recorte

    citacoes = _Citacoes(serie)
    fim_se_alvo = _fim_do_ultimo(linhas, serie.titulos, citacoes)
    # o anúncio cita a matrícula de mais de um item, ou o valor dele é o de uma linha de total
    proprios = {n for n in imoveis if alvo.matriculas & serie.matriculas[n]}
    totais = " ".join(l.n for l in linhas[fim_se_alvo:] if l.n and not l.borda and _RE_ROTULO_DE_TOTAL.search(_rotulo(l)))
    vistos = _valores_em(totais)
    reune_todos = any(abs(v - x) <= 0.5 for v in alvo.valores for x in vistos)
    if len(proprios) > 1 or reune_todos:
        conjunto = Recorte(itens=itens, conjunto=True)
        if not reune_todos and len(proprios) < len(imoveis):  # sem os itens que o anúncio não reúne
            estado = _estados_por_itens(linhas, serie, proprios, citacoes)
            mudancas = _pedacos_por_frase(linhas, serie, proprios, citacoes, estado)
            conjunto.geral = _montar(doc, linhas, _textos_de(linhas, estado, mudancas, ("T", "", "D")))
        return conjunto

    pontos = sorted(((_pontos(alvo, serie.textos[n], serie.matriculas[n]), n) for n in imoveis), reverse=True)
    melhor, escolhido = pontos[0]
    segundo = pontos[1][0] if len(pontos) > 1 else 0
    if melhor < PONTOS_MINIMOS or melhor - segundo < FOLGA_ENTRE_ITENS or _matricula_contradiz(alvo, serie, escolhido):
        return sem_recorte

    estado = _estados_por_itens(linhas, serie, {escolhido}, citacoes)
    mudancas = _pedacos_por_frase(linhas, serie, {escolhido}, citacoes, estado)
    duvidoso = _textos_de(linhas, estado, mudancas, ("D",))
    return Recorte(
        modo="itens", itens=itens, escolhido=f"{_NOME_DO_ROTULO[serie.rotulo]} {escolhido}", varios=True,
        geral=_montar(doc, linhas, _textos_de(linhas, estado, mudancas, ("T", ""))),
        proprio=_montar(doc, linhas, _textos_de(linhas, estado, mudancas, ("T",), borda=False)),
        duvidoso=_montar(doc, linhas, duvidoso) if any(duvidoso) else None,
    )


def _matricula_contradiz(alvo: Alvo, serie: _Serie, numero: int) -> bool:
    """O item tem matrícula, não é a do anúncio, e nem o CCIR ou o CIB dizem que é o mesmo imóvel."""
    texto = serie.textos[numero]
    citadas = serie.matriculas[numero] | {d for _, numeros in _mencoes_de_matricula(texto) for d in numeros}
    if not alvo.matriculas or not citadas or alvo.matriculas & citadas:
        return False
    digitos = re.sub(r"\D", "", texto)
    return not any(codigo in digitos for codigo in alvo.codigos)


# --------------------------------------------------------------------------- #
# Modo "matriculas": várias matrículas tratadas ao longo do texto
# --------------------------------------------------------------------------- #

# títulos de seção que ainda descrevem o imóvel de que se vinha falando
_RE_SUBTITULO_DA_DESCRICAO = re.compile(
    r"^(?:\d[\d.]*\s*[-.)]?\s*)?(?:d[aeo]s?\s+)?(?:benfeitorias?|descricao|caracteristicas|topografia|solos?|relevo|acesso|localizacao|"
    r"confrontac\w+|edificac\w+|construc\w+)\b"
)
_RE_NOME_DE_IMOVEL = re.compile(r"^(?:sitio|fazenda|chacara|estancia|haras|gleba)(?:\s+[a-z'\-]+){1,5}$")
_RE_LINHA_DE_APRESENTACAO = re.compile(r"^(?:[\d.)\-\s]*)(?:imovel|matriculas?|gleba|sitio|fazenda|chacara|objeto)\b")
ALCANCE_DO_DADO = 250           # até onde, na frase da menção, se procura a área ou o valor do imóvel


def _com_pontos(digitos: str) -> str:
    return f"{int(digitos):,}".replace(",", ".") if digitos.isdigit() else digitos


def _e_titulo_novo(linha: _Linha, antes: Optional[_Linha]) -> bool:
    """Linha curta em caixa alta, ou só com o nome de uma propriedade: começa outro assunto."""
    t = linha.texto.strip()
    if not 4 <= sum(ch.isalpha() for ch in t) or len(t) > 60 or re.search(r"[.,;]$|:.|r\$|\d[.,]\d", linha.n):
        return False
    if _RE_ATO_DE_MATRICULA.match(linha.n) or (antes is not None and _RE_PEDE_CONTINUACAO.search(antes.n)):
        return False
    aberta = antes is not None and not _RE_FIM_DE_FRASE.search(antes.n) and len(antes.n) >= 60
    if _em_caixa_alta(t, len(t)):
        return not (aberta and _em_caixa_alta(antes.texto, len(antes.texto)))  # fim de parágrafo todo em maiúsculas
    return t[0].isupper() and not aberta and bool(_RE_NOME_DE_IMOVEL.match(linha.n))


def _espacado(linhas: list[_Linha]) -> bool:
    """Há linha vazia entre quase todas as linhas? Então ela não separa parágrafos."""
    cheias = sum(1 for l in linhas if l.n)
    seguidas = sum(1 for a, b in zip(linhas, linhas[1:]) if a.n and not b.n and a.pagina == b.pagina)
    return seguidas * 2 > cheias


_RE_SO_TITULO_DE_DIVISAS = re.compile(r"^(?:\d[\d.]*\s*[-.)]?\s*)?(?:d[ao]s\s+)?(?:confronta(?:ntes|coes)|divisas|lindeiros)\s*:?$")
_RE_ABRE_COM_A_MATRICULA = re.compile(r"^(?:\(?(?:\d{1,2}|[a-z])\s*[.):-]\s*)?(?:imovel\s+(?:objeto\s+)?d[ae]\s+)?$")


def _mencoes_do_texto(linhas: list[_Linha], plano: str) -> tuple[list[tuple[int, list[str]]], list[tuple[int, list[str]]]]:
    """As menções a matrícula do texto corrido, com as que só as linhas permitem reconhecer.

    "Matrícula nº X", aberta numa linha depois de "Confrontante: matrícula nº Y", começa outro
    imóvel e não é mais um vizinho. Se a linha está numa lista sob o título "CONFRONTANTES", não dá
    para saber: essas menções vão na segunda lista.
    """
    de_divisa: list[tuple[int, list[str]]] = []
    mencoes = _mencoes_de_matricula(plano, de_divisa)
    em_lista: list[tuple[int, list[str]]] = []
    if not de_divisa:
        return mencoes, em_lista
    com_texto = [l for l in linhas if l.ini >= 0]
    inicios = [l.ini for l in com_texto]
    lista_ate, ultima = -1, 0  # última linha da lista sob o título, e o número dela
    for pos, numeros in de_divisa:
        j = max(0, bisect_right(inicios, pos) - 1)
        linha, antes = com_texto[j], com_texto[j - 1] if j else None
        ordem = re.match(r"\(?(\d{1,2})\s*[.):-]", linha.n)
        if antes is not None and (_RE_SO_TITULO_DE_DIVISAS.match(antes.n) or (
                j - 1 == lista_ate and not (ordem and ultima and int(ordem.group(1)) <= ultima))):  # numeração que volta é de outra lista
            lista_ate, ultima = j, int(ordem.group(1)) if ordem else 0
            sob_titulo = True
        else:
            sob_titulo = j == lista_ate
        if not _RE_ABRE_COM_A_MATRICULA.match(linha.n[:pos - linha.ini]) or not linha.texto.lstrip(" (0123456789.)-")[:1].isupper():
            continue
        if sob_titulo:
            em_lista.append((pos, numeros))
        elif antes is None or re.search(r"[.!?]\s*$", antes.n) or (len(antes.n) < 60 and re.search(r"(?:\d|\bha|\))\s*$", antes.n)):
            mencoes.append((pos, numeros))
    return sorted(mencoes), em_lista


def _dados_da_mencao(plano: str, linhas: list[_Linha], i: int, k: int, mencoes: list[tuple[int, list[str]]]) -> tuple[set, set]:
    """Áreas e valores que a frase da menção ``k`` (na linha ``i``) dá ao imóvel dela."""
    pos = mencoes[k][0]
    fim = min(pos + ALCANCE_DO_DADO, mencoes[k + 1][0] if k + 1 < len(mencoes) else len(plano))
    if len(linhas[i].n) <= 70 and _RE_LINHA_DE_APRESENTACAO.match(linhas[i].n):
        pass  # ficha do imóvel: a área e o valor vêm nas linhas seguintes
    else:
        ponto = _RE_PONTO_FINAL.search(plano, pos, fim)
        fim = ponto.start() if ponto else fim
    texto = plano[pos:fim]
    antes = _antes_na_frase(plano, pos)
    if k == 0 or mencoes[k - 1][0] < pos - len(antes):
        texto = antes + " " + texto
    return set(_areas_em(texto)) | {m.group(0) for m in _RE_ALQUEIRES.finditer(texto)}, set(_valores_em(texto))


def _por_matriculas(doc: DocumentoLido, linhas: list[_Linha], plano: str, alvo: Optional[Alvo]) -> Optional[Recorte]:
    com_texto = [i for i, l in enumerate(linhas) if l.ini >= 0]
    inicios = [linhas[i].ini for i in com_texto]
    citadas, em_lista = _mencoes_do_texto(linhas, plano) if com_texto else ([], [])
    mencoes = [(_linha_da_posicao(linhas, inicios, com_texto, pos), numeros) for pos, numeros in citadas]
    contagem = Counter(numero for _, numeros in mencoes for numero in numeros)
    do_alvo = alvo.matriculas if alvo else frozenset()
    proprias = sum(contagem[numero] for numero in do_alvo)
    minimo = max(MENCOES_DE_OUTRO_IMOVEL, -(-proprias // 2))
    frequentes = {numero for numero, vezes in contagem.items() if numero not in do_alvo and vezes >= minimo}
    outras: set = set()  # imóvel tratado tem área ou valor próprio; a matrícula só citada, não
    com_valor: set = set()
    for k, (i, numeros) in enumerate(mencoes):
        if frequentes & set(numeros) - com_valor and not do_alvo & set(numeros):
            areas, valores = _dados_da_mencao(plano, linhas, i, k, citadas)
            valores = _alheios(valores, alvo.valores if alvo else ())
            if valores or _alheios(areas, [alvo.area_ha] if alvo else []):
                outras |= frequentes & set(numeros)
            if valores:
                com_valor |= frequentes & set(numeros)
    tratados = len(outras) + (1 if proprias else 0)
    if tratados < 2:
        return None
    if not proprias:
        return Recorte(itens=tratados, varios=True)

    tipo_da_linha: dict[int, str] = {}
    for i, numeros in mencoes:
        tipos = {("T" if numero in do_alvo else "O") for numero in numeros if numero in do_alvo or numero in outras}
        if not tipos:
            continue  # referência passageira a outra matrícula: não muda de quem é o trecho
        novo = tipos.pop() if len(tipos) == 1 else "M"
        tipo_da_linha[i] = novo if tipo_da_linha.get(i, novo) == novo else "M"
    for pos, numeros in em_lista:  # confrontante, ou o começo do outro imóvel: dali em diante não se sabe de quem é
        if (do_alvo | outras) & set(numeros):
            tipo_da_linha.setdefault(_linha_da_posicao(linhas, inicios, com_texto, pos), "M")

    # quem só tem área pode ser um vizinho de cerca: o trecho dele acaba onde se volta a falar de "o imóvel"
    incertas = {i for i, numeros in mencoes if outras & set(numeros) and not com_valor & set(numeros)}
    estado = _zonas(linhas, tipo_da_linha, incertas)
    nomes = ", ".join(_com_pontos(numero) for numero in sorted(do_alvo & set(contagem), key=int))
    # a frase que fala de todos os imóveis vale para o do anúncio, mesmo no trecho de outro
    citacoes = _Citacoes(_Serie("imovel", []))
    frases = _frases(linhas, set())
    tipos_das_mencoes = [(i, pos - linhas[i].ini, "T" if do_alvo & set(numeros) else "O")
                         for (i, numeros), (pos, _) in zip(mencoes, citadas) if (do_alvo | outras) & set(numeros)]
    mudancas = _frases_nas_zonas(linhas, frases, tipos_das_mencoes, estado)
    for frase in frases:
        if estado[frase.partes[0][0]] == "O" and citacoes.ler(frase.n)[1]:
            for i, a, b in frase.partes:
                mudancas.setdefault(i, []).append((a, b, ""))
    return Recorte(
        modo="matriculas", itens=tratados, escolhido=f"matrícula {nomes}", varios=True,
        geral=_montar(doc, linhas, _textos_de(linhas, estado, mudancas, ("T", ""))),
        proprio=_montar(doc, linhas, _textos_de(linhas, estado, mudancas, ("T",), borda=False)),
    )


_RE_OUTRO_SUJEITO = re.compile(r"^(?:ja\s+)?[oa]\s+(?:primeir|segund|terceir|quart|quint|outr|ultim)[oa]\s+(?:imovel|area|gleba|propriedade|sitio|bem)\b")
_RE_VOLTA_AO_IMOVEL = re.compile(
    r"^(?:(?:o|este|referido|o\s+referido)\s+imovel\b|(?:d[aeo]s?\s+)?(?:onus|gravames|avaliacao|valor|ocupacao|situacao|posse|debitos|"
    r"benfeitorias|lances?|comissao|a\s+comissao)\b[^.:]{0,40}(?::|\s-))")
_RE_DADO_COM_ROTULO = re.compile(
    r"^(?:area|avaliac\w+|valor|ccir|cib|car|nirf|benfeitorias?|confrontac\w+|localizac\w+|denominac\w+|proprietari[oa]s?)\b[^.:]{0,30}:")


def _zonas(linhas: list[_Linha], tipo_da_linha: dict[int, str], incertas: Iterable = ()) -> list[str]:
    """Estende cada menção às linhas vizinhas: "T" do alvo, "O" de outro imóvel, "" o que não se sabe de quem é.

    O trecho acaba na página, em título novo ou no limite de linhas. Entre a menção a um imóvel e a
    seguinte ao outro, só a frase da menção tem dono certo: o laudo pode descrever o segundo imóvel
    antes de dar a matrícula dele. Exceção: se a menção ao alvo abre a descrição dele ("Imóvel da
    matrícula nº X: gleba..."), é do outro imóvel o que vem antes sob rótulo de descrição
    ("Benfeitorias: ...") ou no mesmo parágrafo da menção a ele, fechado por linha vazia.
    ``incertas``: linhas que citam o outro imóvel sem certeza de que o documento trate dele.
    """
    def abre_a_descricao(linha: _Linha) -> bool:
        return bool(re.search(r"\bmat[a-z.]*[^:]{0,40}:", linha.n)) or _em_caixa_alta(linha.texto, len(linha.texto))

    espacado, incertas = _espacado(linhas), set(incertas)
    seguinte = [""] * len(linhas)  # tipo da próxima menção na mesma página ("t": a que abre a descrição do alvo)
    fechado = [False] * len(linhas)  # há linha vazia entre esta e a próxima menção
    proxima, com_vazia = "", False
    for i in range(len(linhas) - 1, -1, -1):
        if i + 1 < len(linhas) and linhas[i].pagina != linhas[i + 1].pagina:
            proxima, com_vazia = "", False
        seguinte[i], fechado[i] = proxima, com_vazia
        com_vazia = com_vazia or not linhas[i].n
        if i in tipo_da_linha:
            proxima, com_vazia = tipo_da_linha[i], False
            if proxima == "T" and abre_a_descricao(linhas[i]):
                proxima = "t"

    estado = [""] * len(linhas)
    titulos: set[int] = set()
    zona, conta, na_frase, vazia, incerta = "", 0, False, False, False
    antes: Optional[_Linha] = None
    for i, linha in enumerate(linhas):
        if i and linha.pagina != linhas[i - 1].pagina:
            zona, antes = "", None  # o trecho não atravessa a página
        if not linha.n:
            vazia = True
            continue
        if linha.borda:
            estado[i] = "O" if zona == "O" else ""
            continue
        tipo = tipo_da_linha.get(i)
        titulo = not tipo and _e_titulo_novo(linha, antes)
        if titulo:
            titulos.add(i)
        if tipo == "M":
            zona = ""  # a linha cita os dois imóveis: cada frase tem o seu dono (_frases_nas_zonas)
        elif tipo:
            zona, conta, incerta = tipo, 0, i in incertas
        elif zona:
            conta += 1
            da_descricao = _RE_SUBTITULO_DA_DESCRICAO.match(linha.n)
            outro_dono = seguinte[i] in ("T", "t") if zona == "O" else seguinte[i] == "O"
            paragrafo = seguinte[i] == "t" and not espacado and not vazia and fechado[i]
            if (conta > LINHAS_DO_TRECHO
                    or (titulo and not (zona == "O" and da_descricao))
                    or _RE_OUTRO_SUJEITO.match(linha.n)
                    or (zona == "O" and incerta and _RE_VOLTA_AO_IMOVEL.match(linha.n))
                    or (outro_dono and not na_frase and not (zona == "O" and seguinte[i] == "t" and (paragrafo or da_descricao)))
                    or (zona == "O" and outro_dono and vazia and not espacado)):
                zona = ""
        estado[i] = zona
        na_frase = not re.search(r"[.;!?]\s*$", linha.n)
        antes, vazia = linha, False

    # a frase da menção pode ter começado nas linhas de cima
    for i in sorted(k for k, tipo in tipo_da_linha.items() if tipo in ("T", "O")):
        for j in range(i - 1, max(-1, i - 1 - LINHAS_ANTES_DA_MENCAO), -1):
            anterior = linhas[j]
            if (anterior.pagina != linhas[i].pagina or anterior.borda or not anterior.n or estado[j]
                    or j in tipo_da_linha or _RE_FIM_DE_FRASE.search(anterior.texto)):
                break
            estado[j] = tipo_da_linha[i]
            if j in titulos:
                break
    return estado


def _frases_nas_zonas(linhas: list[_Linha], frases: list[_Frase], mencoes: list[tuple[int, int, str]],
                      estado: list[str]) -> dict[int, list[tuple[int, int, str]]]:
    """Na linha com mais de uma frase, só a frase que cita a matrícula (e o dado com rótulo que a segue) tem dono certo.

    ``mencoes``: ``(linha, posição no texto normalizado da linha, "T" ou "O")``, em ordem. Sem outro
    imóvel citado na página antes ou depois, o resto da linha continua com o dono dela.
    """
    pedacos: dict[int, list[tuple[int, int, bool]]] = {}   # linha: (início, fim, continua a frase da linha de cima)
    for frase in frases:
        for ordem, (i, a, b) in enumerate(frase.partes):
            pedacos.setdefault(i, []).append((a, b, ordem > 0))
    na_linha: dict[int, list[tuple[int, str]]] = {}
    for i, pos, tipo in mencoes:
        na_linha.setdefault(i, []).append((pos, tipo))

    depois: dict[int, str] = {}  # a próxima menção da página, depois de cada linha
    proxima = ""
    for i in range(len(linhas) - 1, -1, -1):
        if i + 1 < len(linhas) and linhas[i].pagina != linhas[i + 1].pagina:
            proxima = ""
        depois[i] = proxima
        if i in na_linha:
            proxima = na_linha[i][0][1]

    mudancas: dict[int, list[tuple[int, int, str]]] = {}
    ultima, carrega = "", ""
    for i, linha in enumerate(linhas):
        if i and linha.pagina != linhas[i - 1].pagina:
            ultima = ""
        partes = pedacos.get(i, [])
        citam = na_linha.get(i, [])
        if len(partes) < 2:
            ultima = citam[-1][1] if citam else ultima
            carrega = estado[i] if partes else carrega
            continue
        vistas = 0
        for a, b, continua in partes:
            ate = len(" ".join(linha.p[:b].split()))
            tipos = []
            while vistas < len(citam) and citam[vistas][0] < ate:
                tipos.append(citam[vistas][1])
                vistas += 1
            seguinte = citam[vistas][1] if vistas < len(citam) else depois[i]
            if tipos:
                novo = tipos[0] if len(set(tipos)) == 1 else ""
                ultima = tipos[-1]
            elif continua:
                novo = carrega
            elif ultima and ultima == seguinte or _RE_DADO_COM_ROTULO.match(linha.p[a:b].strip()):
                novo = ultima
            elif seguinte:
                novo = ""
            else:
                novo = estado[i] or (ultima if citam else "")
            carrega = novo
            if novo != estado[i]:
                mudancas.setdefault(i, []).append((a, b, novo))
    return mudancas


def _alheios(vistos: Iterable, do_alvo: Iterable) -> set:
    """Os números que não são os do anúncio."""
    conhecidos = [v for v in do_alvo if v]
    return {x for x in vistos if isinstance(x, str) or not any(abs(x - v) <= 0.005 * v for v in conhecidos)}


_RE_PRECO_DO_IMOVEL = re.compile(
    r"\b(?:avalia\w+|lances?|valor\s+(?:de\s+mercado|do\s+imovel|minimo)|preco)\b[^$]{0,80}$|"
    r"\bvalor\s*(?::|de)?\s*$|\b(?:por|pel[oa]\s+(?:valor|preco|quantia)\s+de)\s*$")
_RE_MARCADOR = r"^(?:\(?(?:[a-z]|\d{1,2}|[ivx]{1,4})\s*[).:-]+\s*|[-•▪●*]\s*)"
_RE_APRESENTA_IMOVEL = re.compile(
    rf"(?:{_RE_MARCADOR})?(?:um[a]?\s+)?(?:imovel|sitio|fazenda|chacara|gleba|terreno|area|propriedade|estancia|haras|matricula)\b")
_RE_SO_REFERENCIA = re.compile(  # a matrícula da reserva compensada ou da servidão não é a de um imóvel à venda
    r"\b(?:reserva\s+legal|compensa\w+|servid\w+|unifica\w+|remembra\w+|fusao|vizinh\w+|acesso\s+pel[oa])\b")


_RE_LINHA_DE_TABELA = re.compile(r"^(?:(?:lote|item|bem)?\s*\d{1,2}\s+)?(\d{1,3}\.\d{3}|\d{4,6})\s+(?!ha\b|hectares?\b|m2\b|metros\b)")
_BEM_COM_NOME = rf"(?:imovel|{_BEM_A_VENDA})\b[^.;:]{{0,40}}[,(]\s*(?:objeto\s+d[ae]\s+)?$"
_RE_BEM_COM_NOME = re.compile(rf"\b{_BEM_COM_NOME}")
_RE_MAIS_UM_BEM = re.compile(rf"[,;)]\s*(?:e\s+)?(?:[oa]\s+)?{_BEM_COM_NOME}")


def _matriculas_em_tabela(linhas: list[_Linha]) -> set:
    """Matrículas que abrem linhas de uma tabela de imóveis, cada uma com a área e o valor."""
    achadas = (m.group(1).replace(".", "") for l in linhas if "$" in l.n and not l.borda
               for m in [_RE_LINHA_DE_TABELA.match(l.n)] if m and _tem_area(l.n))
    return set(achadas)


def _outros_imoveis(linhas: list[_Linha], plano: str, alvo: Alvo) -> int:
    """Quantas outras matrículas têm área e preço próprios num texto que também cita a do anúncio.

    Rede de segurança para o documento de vários imóveis cujos títulos não foram reconhecidos. Exige
    as duas coisas, diferentes das do anúncio, para não tomar por outro imóvel o confrontante nem a
    matrícula citada de passagem. O preço fora da frase da menção só conta se a frase apresenta o
    imóvel ("Sítio tal, matrícula nº X...") ou se a matrícula do anúncio só vem depois. Basta a área
    se as duas matrículas são apresentadas do mesmo modo: cada uma no começo de uma linha, ou lado a
    lado na mesma frase. Na tabela de imóveis, a matrícula abre a linha, sem a palavra "matrícula".
    """
    em_tabela = _matriculas_em_tabela(linhas)
    if alvo.matriculas & em_tabela and em_tabela - alvo.matriculas:
        return len(em_tabela - alvo.matriculas)
    mencoes, _ = _mencoes_do_texto(linhas, plano)
    do_alvo = [k for k, (_, numeros) in enumerate(mencoes) if alvo.matriculas & set(numeros)]
    if not do_alvo:
        return 0
    com_texto = [l for l in linhas if l.ini >= 0]
    inicios = [l.ini for l in com_texto]

    def abertura(pos: int) -> str:
        """O marcador e a primeira palavra da linha em que a menção está (ou da de cima), se apresentam um imóvel."""
        j = max(0, bisect_right(inicios, pos) - 1)
        if j and not _RE_APRESENTA_IMOVEL.match(com_texto[j].n) and not _RE_FIM_DE_FRASE.search(com_texto[j - 1].n):
            j -= 1
        m = _RE_APRESENTA_IMOVEL.match(com_texto[j].n)
        return m.group(0) if m else ""

    # "o Sítio A (matrícula X, ...) e o Sítio B (matrícula Y, ...)", na mesma frase
    lado_a_lado: set[int] = set()
    for k in range(1, len(mencoes)):
        (um, _), (dois, _) = mencoes[k - 1], mencoes[k]
        antes = _antes_na_frase(plano, dois, 400)
        if (dois - len(antes) < um and _RE_MAIS_UM_BEM.search(plano, um, dois) and _RE_BEM_COM_NOME.search(_antes_na_frase(plano, um))):
            lado_a_lado |= {k - 1, k}

    dados: dict[str, tuple[set, set]] = {}
    apresentados: set = set()
    for k, (pos, numeros) in enumerate(mencoes):
        antes = _antes_na_frase(plano, pos)
        dono = "alvo" if k in do_alvo else numeros[0] if numeros else ""
        if dono != "alvo" and _RE_SO_REFERENCIA.search(antes):
            continue
        fim = mencoes[k + 1][0] if k + 1 < len(mencoes) else len(plano)
        inicio = pos - len(antes) if k == 0 or mencoes[k - 1][0] < pos - len(antes) else pos
        texto = plano[inicio:min(fim, pos + 1500)]
        if abertura(pos) or k in lado_a_lado:
            apresentados.add(dono)
        elif dono != "alvo" and k > do_alvo[-1]:
            ponto = _RE_PONTO_FINAL.search(texto, pos - inicio)
            texto = texto[:ponto.start()] if ponto else texto
        areas = set(_areas_em(texto)) | {m.group(0) for m in _RE_ALQUEIRES.finditer(texto)}
        valores = {valor for m in _txt._RE_VALOR_COM_CIFRAO.finditer(texto)
                   if _RE_PRECO_DO_IMOVEL.search(texto[max(0, m.start() - 110):m.start()])
                   for valor in [_txt.parse_brl(m.group(0))] if valor}
        guardados = dados.setdefault(dono, (set(), set()))
        guardados[0].update(areas)
        guardados[1].update(valores)
    areas_do_alvo, valores_do_alvo = dados.pop("alvo")
    areas_em_texto = {a for a in areas_do_alvo if isinstance(a, str)}
    conhecidas = [alvo.area_ha, *(a for a in areas_do_alvo if a not in areas_em_texto)]
    return sum(1 for dono, (areas, valores) in dados.items()
               if _alheios(areas, conhecidas) - areas_em_texto
               and (_alheios(valores, [*alvo.valores, *valores_do_alvo])
                    or (areas_do_alvo and "alvo" in apresentados and dono in apresentados)))


# --------------------------------------------------------------------------- #
# Várias certidões de matrícula no mesmo arquivo
# --------------------------------------------------------------------------- #

_RE_TITULO_DE_CERTIDAO = re.compile(  # com ou sem o cabeçalho do cartório na mesma linha
    r"^\W*(?P<topo>(?:(?:livro\s+(?:n[º°o.]*\s*)?0?2\b|registro\s+geral|certidao(?:\s+de\s+inteiro\s+teor)?(?:\s+d[ae])?|cnm\s*:?\s*[\d.\-]+|"
    r"(?:ficha|folhas?|fls?\.?)\s*(?:n[º°o.]*\s*)?\d{1,4}\b|comarca\s+d[aeo]\s[a-z' ]{3,40}?(?=\s*[-|])|"
    r"(?:\d{1,2}\s?[ºo]?\s+)?(?:(?:oficial|cartorio|oficio|servico)\s+d[eo]\s+)?registro\s+de\s+imoveis(?:\s+d[aeo]\s[a-z' ]{3,40}?)?(?=\s*[-|])"
    r")\W*)*)"
    rf"matricula\s*(?:n[º°o.]*\s*)?[:\-]?\s*(?P<n>{_txt._NUM_MATRICULA})(?![\d/])(?P<resto>.*)$")
_RE_RESTO_DE_TITULO = re.compile(
    r"^\W*(?:$|(?:ficha|folhas?|fls?|livro|registro\s+geral|data\b|verso|frente|cnm|cns|d[oe]\s+(?:livro|registro|oficial|cartorio|\d)|"
    r"(?:\d[ºo]?\s+)?(?:oficial|oficio|cartorio)|em\s+\d|\d))")
_RE_ROTULO_DA_MATRICULA = re.compile(r"^\W*matricula(?:\s*n[º°o.]*)?(?:\W+(?:ficha|folha|livro|data)\b.*)?\W*$")
_RE_NUMERO_SOZINHO = re.compile(rf"^\W*(?P<n>{_txt._NUM_MATRICULA})(?:\s+(?:f|v|frente|verso|\d{{1,4}})?\W*|\W*)$")
_RE_ATO_NO_COMECO = re.compile(r"^(?:r|av)\s*[.\-]\s*0*(?P<n>\d{1,3})(?:\s*[/\-]\s*(?:m[.\s\-]*)?(?P<mat>\d[\d.]*\d))?(?!\d)")
_RE_ABERTURA_DE_MATRICULA = re.compile(
    r"^\W*(?:(?:identificacao\s+d[oa]\s+|descricao\s+d[oa]\s+)?imovel\b|proprietari[oa]s?\b|registro\s+anterior\b|titulo\s+aquisitivo\b|"
    r"(?:um[a]?\s+)?(?:gleba|sitio|fazenda|terreno|chacara|area\s+de\s+terras?)\b)")
_RE_TOPO_DE_FICHA = re.compile(
    r"\blivro\s+(?:n[º°o.]*\s*)?0?2\b|\bregistro\s+(?:geral|de\s+imoveis)\b|\boficial\s+de\s+registro\b|\bcartorio\b|^\W*comarca\b|"
    r"^\W*cn[ms]\b|\brepublica\s+federativa\b|^\W*certidao\b|^\W*estado\s+de\b")


# o dono e a origem só aparecem na abertura de uma matrícula, e não na lista das que um ato abriu
_RE_ABERTURA_COMPLETA = re.compile(r"^\W*(?:proprietari[oa]s?|registro\s+anterior|titulo\s+aquisitivo)\b")
# o ato que cita outras matrículas: as que abriu, a de origem, a da reserva compensada
_RE_ATO_CITA_MATRICULA = re.compile(
    r"\b(?:transport\w+|transpost\w+|anterior\w*|origem|desmembr\w+|desdobr\w+|divid\w+|divisao|destac\w+|destaque|unific\w+|remembr\w+|fusao|"
    r"compens\w+|abert\w+|abertura|abrindo\w*|abriu|abriram|encerr\w+|servid\w+|reserva|registro\s+proprio|matriculas?\s+(?:a\s+seguir|seguintes?|abaixo))\b")


def _trechos_das_certidoes(linhas: list[_Linha]) -> tuple[list[tuple[str, int, int]], set]:
    """``(matrícula, primeira linha, fim)`` de cada certidão do arquivo, e as de divisão duvidosa.

    O número fica vazio se não foi reconhecido. Abre outra certidão o título com outro número seguido
    da descrição do imóvel ou de atos numerados de novo desde o começo. Se a numeração dos atos
    continua a de antes, a matrícula foi só citada num ato (desmembramento, reserva compensada).
    """
    visiveis = [i for i, l in enumerate(linhas) if l.n]
    acima = {i: linhas[visiveis[k - 1]].n if k else "" for k, i in enumerate(visiveis)}
    titulos: list[tuple[int, str, bool, bool]] = []  # (linha, número, com o cabeçalho do cartório, com a ficha ou no alto da página)
    atos: list[tuple[int, int, str]] = []            # (linha, número do ato, matrícula dita nele)
    aberturas: list[int] = []                        # linhas que começam a descrever um imóvel ("IMÓVEL: ...")
    completas: list[int] = []
    for k, i in enumerate(visiveis):
        n, antes = linhas[i].n, acima[i]
        ato = _RE_ATO_NO_COMECO.match(n)
        if ato and not _RE_PEDE_CONTINUACAO.search(antes) and not re.search(r"\b(?:ato|registro|averbacao)\s*$", antes):
            dita = (ato.group("mat") or "").replace(".", "").lstrip("0")
            atos.append((i, int(ato.group("n")), dita if len(dita) >= 3 else ""))
        if not re.sub(r"^[\W\dºª_]+", "", linhas[i].texto)[:1].isupper():
            continue
        if _RE_ABERTURA_DE_MATRICULA.match(n):
            aberturas.append(i)
            if _RE_ABERTURA_COMPLETA.match(n):
                completas.append(i)
        if _RE_PEDE_CONTINUACAO.search(antes) or re.search(r"(?::|\banterior|\borigem)\s*$", antes):
            continue
        m = _RE_TITULO_DE_CERTIDAO.match(n)
        numero, ficha = "", False
        if m and _RE_RESTO_DE_TITULO.match(m.group("resto")):
            numero, ficha = m.group("n"), bool(re.search(r"\b(?:ficha|livro)\b", n))
        elif _RE_ROTULO_DA_MATRICULA.match(n) and k + 1 < len(visiveis) and (abaixo := _RE_NUMERO_SOZINHO.match(linhas[visiveis[k + 1]].n)):
            numero, ficha = abaixo.group("n"), bool(re.search(r"\b(?:ficha|folha)\b", n))
        if numero and _txt._numero_plausivel(numero):
            topo = bool(m and m.group("topo")) or (len(antes) <= 120 and bool(_RE_TOPO_DE_FICHA.search(antes)) and not _RE_FIM_DE_FRASE.search(antes))
            ficha = ficha or not k or linhas[visiveis[k - 1]].pagina != linhas[i].pagina
            titulos.append((i, numero.replace(".", "").lstrip("0"), topo, ficha))
    linhas_dos_atos = [i for i, _, _ in atos]

    def primeira(onde: list[int], ini: int, fim: int) -> Optional[int]:
        k = bisect_left(onde, ini)
        return onde[k] if k < len(onde) and onde[k] < fim else None

    def texto_antes(i: int, desde: int) -> str:
        return " ".join(linhas[j].n for j in range(max(desde, i - 8), i))

    fins = [len(linhas)] * len(titulos)  # onde está o título seguinte de outro número
    for k in range(len(titulos) - 2, -1, -1):
        fins[k] = titulos[k + 1][0] if titulos[k + 1][1] != titulos[k][1] else fins[k + 1]
    do_numero: dict[str, list[int]] = {}
    for i, numero, _, _ in titulos:
        do_numero.setdefault(numero, []).append(i)

    trechos: list[tuple[str, int, int]] = []
    duvidosas: set = set()
    conhecidas: dict[str, int] = {}  # o último ato lido de cada matrícula
    for k, (i, numero, topo, ficha) in enumerate(titulos):
        fim = fins[k]
        if trechos and trechos[-1][0] == numero:
            trechos[-1] = (numero, trechos[-1][1], fim)
            continue
        if trechos:
            atual, desde, _ = trechos[-1]
            a = bisect_left(linhas_dos_atos, i)
            # o último ato da certidão em curso, o primeiro sob o título e o próximo do arquivo (até voltar o título dela)
            ultimo = next((j for j in range(a - 1, -1, -1) if atos[j][0] < desde or atos[j][2] in ("", atual)), -1)
            ultimo = ultimo if ultimo >= 0 and atos[ultimo][0] >= desde else -1
            primeiro = atos[a] if a < len(atos) and atos[a][0] < fim else None
            volta = primeira(do_numero[atual], i, len(linhas))
            proximo = atos[a] if a < len(atos) and (volta is None or atos[a][0] < volta) else None
            limite = primeiro[0] if primeiro else fim
            descreve, completa = (primeira(onde, i + 1, limite) is not None for onde in (aberturas, completas))
            cita = bool(_RE_ATO_CITA_MATRICULA.search(texto_antes(i, atos[ultimo][0] if ultimo >= 0 else desde)))
            continua = bool(proximo) and (proximo[2] == atual or proximo[2] != numero and ultimo >= 0 and proximo[1] > atos[ultimo][1])
            recomeca = bool(primeiro) and not continua
            if primeiro and primeiro[2] == numero:
                abre, duvida = True, False  # "R.1/33.333", sob o título da 33.333
            elif continua:
                # ficha seguinte de matrícula já aberta (os atos seguem os dela), ou certidão sem os primeiros atos
                segue = numero in conhecidas and proximo[1] > conhecidas[numero]
                abre, duvida = segue and (topo or ficha) or topo and descreve, not (segue and topo)
            elif recomeca:
                firme = topo or ficha or completa or numero in conhecidas
                abre, duvida = firme or descreve or not cita, not firme
            else:  # acabaram os atos, ou os que vêm são de outra certidão
                abre, duvida = numero in conhecidas or completa or descreve and (topo or ficha or not cita), False
            if ultimo < 0 and abre and not (topo or ficha) and primeira(completas, desde, i) is None:
                # a certidão em curso ainda nem disse o dono: o título pode ser parte da descrição dela
                abre, duvida = not cita, True
            if not abre:
                trechos[-1] = (atual, desde, fim)
                continue
            if duvida:
                duvidosas |= {atual, numero}
            # o cabeçalho do cartório, logo acima do título, já é da certidão seguinte
            inicio = i
            while inicio > desde + 1 and linhas[inicio - 1].pagina == linhas[i].pagina and (
                    not linhas[inicio - 1].n or _RE_TOPO_DE_FICHA.search(linhas[inicio - 1].n) and len(linhas[inicio - 1].n) <= 120):
                inicio -= 1
            trechos[-1] = (atual, desde, inicio)
            conhecidas[atual] = atos[ultimo][1] if ultimo >= 0 else 0
            i = inicio
        trechos.append((numero, i, fim))
    if len({n for n, _, _ in trechos}) > 1:
        return trechos, duvidosas

    # sem outro título: os atos dizem de que matrícula são ("R.1/22.222"), ou a numeração recomeça depois de
    # outra descrição de imóvel (a lista de atos no fim da certidão não tem descrição)
    cortes: list[int] = []
    da_vez, vistos = trechos[0][0] if trechos else "", set()
    alheio = False  # ato de outra matrícula transcrito num ato desta ("TRANSPORTE de ônus da matrícula anterior")
    numerado = 0
    ultimo_da = {dita: k for k, (_, _, dita) in enumerate(atos) if dita}
    for k, (i, numero, dita) in enumerate(atos):
        texto = linhas[i].n[:80]
        outra = bool(dita and da_vez) and dita != da_vez
        if k and numero <= numerado and texto not in vistos and not (alheio and not dita and numero != 1):
            desde = primeira(aberturas, atos[k - 1][0] + 1, i)
            # a numeração desta volta adiante, ou o ato de cima diz que cita a outra
            transcrito = outra and desde is None and (
                ultimo_da.get(da_vez, -1) > k or bool(_RE_ATO_CITA_MATRICULA.search(texto_antes(i, atos[k - 1][0]))) or alheio)
            if transcrito:
                alheio = True
                vistos.add(texto)
                continue
            if outra or (numero == 1 and desde is not None and dita != (da_vez or None)):
                cortes.append(i if desde is None else desde)
        vistos.add(texto)
        alheio, numerado = False, numero
        da_vez = dita or da_vez
    if not cortes:
        return [], set()
    limites = [0, *cortes, len(linhas)]
    return [("", a, b) for a, b in zip(limites, limites[1:])], set()


def recortar_certidoes(doc: DocumentoLido, alvo: Optional[Alvo]) -> Recorte:
    """Separa a certidão da matrícula do anúncio num arquivo que traz as de mais de uma.

    Reconhecida a do anúncio, ``proprio`` traz só ela (modo "certidao"). Sem correspondência, ou com
    mais de uma no anúncio, ``certidoes`` traz cada uma em separado, para que os atos não se misturem.
    """
    try:
        linhas, _ = _linhas(doc)
        trechos, duvidosas = _trechos_das_certidoes(linhas)
        if not trechos:
            return Recorte()

        def so_com(intervalos: list[tuple[int, int]]) -> DocumentoLido:
            return _montar(doc, linhas, [l.texto if any(a <= i < b for a, b in intervalos) else "" for i, l in enumerate(linhas)])

        grupos: dict[Any, list[tuple[int, int]]] = {}
        for k, (numero, a, b) in enumerate(trechos):
            grupos.setdefault(numero or k, []).append((a, b))
        escolhidas = [n for n in grupos if alvo is not None and n in alvo.matriculas]
        if not escolhidas and alvo is not None and not alvo.matriculas and not alvo.vazio:
            # o anúncio não diz a matrícula: a área e os códigos rurais podem dizer
            notas = sorted(((_pontos(alvo, " ".join(linhas[i].n for a, b in partes for i in range(a, b)), set()), str(n), n)
                            for n, partes in grupos.items()), reverse=True)
            if isinstance(notas[0][2], str) and notas[0][0] >= PONTOS_MINIMOS and notas[0][0] - notas[1][0] >= FOLGA_ENTRE_ITENS:
                escolhidas = [notas[0][2]]
        if set(escolhidas) & duvidosas:  # não se sabe onde a do anúncio acaba: nada do arquivo pode ficar de fora
            return Recorte(itens=len(grupos), varios=True, certidoes=[so_com(partes) for partes in grupos.values()])
        if len(escolhidas) == 1:
            capa = [(0, trechos[0][1])]  # o que vem antes do primeiro título, se não cita outra matrícula
            citadas = {x for _, ns in _mencoes_de_matricula(" ".join(l.n for l in linhas[:trechos[0][1]] if l.n)) for x in ns}
            return Recorte(
                modo="certidao", itens=len(grupos), escolhido=f"registro da matrícula {_com_pontos(escolhidas[0])}", varios=True,
                proprio=so_com(grupos[escolhidas[0]] + (capa if not citadas - set(escolhidas) else [])))
        return Recorte(itens=len(grupos), varios=True, conjunto=bool(escolhidas),
                       certidoes=[so_com(grupos[n]) for n in (escolhidas or grupos)])
    except Exception:  # documento estranho: segue sem recorte
        return Recorte()


# --------------------------------------------------------------------------- #
# O que é de outro imóvel num documento de um imóvel só (quem lê é o extrair.py)
# --------------------------------------------------------------------------- #

_RE_ALGUMA_AREA = re.compile(
    r"(?<![\d.,])\d[\d.]*(?:,\d+)*\s*(?:\([^)]{1,60}\)\s*)?(?:has?\b|hectares?\b|m2\b|metros\s+quadrados|alqueires?\b)")
# a matrícula da reserva compensada, da servidão, das que foram unificadas
_RE_MATRICULA_DE_PASSAGEM = re.compile(r"\b(?:compensad\w+|servid\w+|acesso|unifica\w+|remembra\w+|fusao)\b[^.,;:]{0,45}$")
# a que foi aberta: é a do imóvel descrito, salvo se nasceu do pedaço que saiu dele
_RE_MATRICULA_ABERTA = re.compile(
    r"\b(?:passou|passando|passaram)\s+a\s+(?:constituir|formar|integrar|ser)\b[^.;:]{0,40}$|"
    r"\b(?:constituindo|originou|originando|dando\s+origem|deu\s+origem|descerrad\w+|abert(?:as?|ura\s+d[ae]))\b[^.;:]{0,30}$")
_RE_SAIU_UM_PEDACO = re.compile(  # "foi destacada a área de 3 ha", "destaque de parte"; não "sítio desmembrado da matrícula X"
    r"\b(?:(?:foi|foram|houve|sendo|ser)\s+(?:o\s+|a\s+)?(?:desmembra|destaca|destaque|desapropria|vendid|alienad)\w*(?!\s+d[aeo]s?\s+(?:matricula|imovel))|"
    r"(?:desmembramento|destaque|venda|alienacao)\s+de\s+(?:parte|area|gleba|porcao|um[a]?|\d)|"
    r"(?:parte|area|gleba|porcao|parcela)\s+(?:desmembrada|destacada|vendida|alienada|desapropriada)(?!\s+d[aeo]s?\s+(?:matricula|imovel)))")
# dali em diante a frase volta a falar do imóvel descrito
_RE_VOLTA_AO_DESCRITO = re.compile(
    r"\b(?:encerra(?:ndo|m)?|perfaz\w*|totaliza\w*|somando|contendo|ficando|resta(?:ndo|m|ram|ou)?|remanesc\w+|"
    r"passa(?:ndo|ou)?\s+a\s+(?:ter|contar|possuir)|area\s+(?:do\s+imovel|da\s+propriedade|atual|avalianda|penhorada|leiloada|superficial)|"
    r"(?<!com )(?<!com o )(?:o|este|presente|referido)\s+imovel\b(?!\s+(?:confront|confin|vizinh|lindeir|d[aeo]s?\b|pertencente))|"
    r"ate\s+o\s+(?:marco|ponto|vertice)|ponto\s+(?:inicial|de\s+partida)|imovel\s+(?:avaliando|penhorado|leiloado|ora)|atualmente|hoje)\b")
# o que se confronta e não tem dono nem matrícula: a medida que vem depois não é dele
_RE_DIVISA_SEM_DONO = re.compile(
    r"\b(?:estradas?|rodovias?|ruas?|avenidas?|vias?|rios?|corregos?|ribeir(?:ao|oes)|riachos?|represas?|lagos?|nascentes?|ferrovias?|municipios?|"
    r"estado|cercas?|muros?|aguas?|mata\s+ciliar|servidao)\b[^;]*$")
_RE_MAIS_UMA_MATRICULA = re.compile(r"(?:,|\be)\s+(?:[ao]\s+)?(?:n[º°o.]*\s*)?(?:\d{1,3}\.\d{3}|\d{4,6})\b(?!\s*(?:ha|hectares?|m2)\b)")
_RE_VIZINHO_DE = re.compile(r"(?:vizinh|contigu|adjacent|limitrof)\w+\Z")  # "sítio vizinho ao parque": o sítio é o imóvel; "o sítio vizinho, de 10 ha", não
_RE_CONTRA_QUEM = re.compile(r"\s+(?:ao?s?|d[aeo]s?|com)\b")
_RE_ABRE_COM_ROTULO_DO_BEM = re.compile(rf"^\W*(?:\d[\d.]*\s*[-.)]\s*)?(?:imovel|bem|objeto|descricao|{_BEM_A_VENDA})\b[^:]{{0,30}}:")
_NOME_DA_LISTA = r"(?:confronta(?:ntes?|coes|cao)|confrs?\.?|confinantes?|divisas|lindeir[oa]s?|vizinh[oa]s?|contigu[oa]s?|adjacentes?|limitrofes?)"
_RE_ABRE_DIVISAS = re.compile(
    rf"^\W*(?:\d[\d.]*\s*[-.)]?\s*)?(?:d[aeo]s?\s+)?(?:(?:imove(?:l|is)|propriedades?|areas?|glebas?)\s+(?=\w*(?:\s+(?:n[º°o.]*\s*)?\d+)?\s*[:-]))?{_NOME_DA_LISTA}"
    r"(?:\s+(?:d[oa]\s+)?(?:imovel|n[º°o.]*\s*\d+|\d+)|\s+(?:(?:ao?|pel[oa]|d[oa]|n[oa]s?)\s+)?(?:lado\s+|face\s+)?"
    r"(?:norte|sul|leste|oeste|nordeste|noroeste|sudeste|sudoeste|nascente|poente|fundos?|frente|direit[oa]|esquerd[oa]))?\s*(?:[:-]|$)")
_RE_ABRE_ORIGEM = re.compile(
    r"^\W*(?:matricula|registro|transcricao|titulo|imovel|area|gleba)?s?\s*(?:anterior\w*|(?:de\s+)?origem)\s*(?:n[º°o.]*\s*[\d.]+\s*)?[:,-]")
_RE_ITEM_DE_DIVISA = re.compile(
    r"^\W*(?:\d{1,2}\s*[ºª]?\s*[.)-]|[a-z]\s*[.)]|[-•▪●*]|(?:e\s+)?(?:ao?s?|pel[oa]s?|n[oa]s?|d[oa])?\s*(?:lado\s+|face\s+)?"
    r"(?:norte|sul|leste|oeste|nordeste|noroeste|sudeste|sudoeste|nascente|poente|fundos?|frente|direit[oa]|esquerd[oa])\b|(?:e\s+)?com\s)")
_RE_SAI_DAS_DIVISAS = re.compile(
    r"^\W*(?:\d{1,2}\s*[.)-]\s*|[a-z]\s*[.)]\s*)?(?:d[aeo]s?\s+)?(?:area\b|matricula\b|avalia|valor|preco|onus|gravame|ocupa|lotes?\b|descri|"
    r"benfeitoria|leil|lance|localiza|cadastro|ccir|incra|imovel\s*(?::|rural|objeto\s*:|avali|penhor)|objeto\b|conclus)")
# "matrícula anterior nº X", "imóvel de origem", "área maior": o que se mede a seguir é o todo de que o imóvel saiu
_RE_MARCA_DE_ORIGEM = re.compile(
    r"\b(?:matricula|registro|transcricao|titulo|imovel|area|gleba|sitio|fazenda|propriedade|porcao)\s+(?:anterior|de\s+origem|originari[oa]|"
    r"primitiv[oa]|mae|maior|original)\b|\b(?:desmembrad|destacad)[oa]\s+d[aeo]\s+(?:um[a]?\s+)?(?:area|imovel|sitio|fazenda|gleba|propriedade|terras)\b|"
    r"\b(?:havid|oriund|originad|originari|provenient|provind|desmembrad|destacad|extraid)\w+\s+d[ae]s?\s+transcric(?:ao|oes)\b\D{0,15}\d[\d.]*")
_RE_PEDACO_QUE_SAIU = re.compile(
    r"\b(?:foi|foram|houve|sendo)\s+(?:o\s+)?(?:desmembra\w+|destaca\w+|destaque|desapropria\w+|vendid[oa]|alienad[oa])\b[^.;]{0,60}$")
_RE_COM_AREA = re.compile(r"\bcom\s+(?:[ao]\s+)?(?:area|superficie)\b[^,;]{0,40}$")
_RE_MESMA_MEDIDA = re.compile(  # "20 alqueires paulistas (48,40 ha)"
    r"(?:\s+(?:paulista|mineiro|goiano|baiano|geometrico)s?\b)?\s*(?:\([^)\d]{1,80}\)\s*)?"
    r"(?:\(|,?\s*(?:ou(?:\s+seja)?|equivalentes?\s+a|correspondentes?\s+a|iguais\s+a|=)\s*,?)\s*$")
ALCANCE_DA_MEDIDA = 400  # até onde, antes da medida, se procura de quem ela é


@dataclass
class DadosDeOutro:
    """O que o texto corrido cita de outro imóvel (confrontante, matrícula de origem, pedaço vendido).

    ``matriculas``: posição da menção e de quem ela é: "" (do imóvel descrito), "vizinho", "origem",
    "passagem", "lista" (linha de lista de confrontantes que também pode abrir outro imóvel),
    "provavel" (a do vizinho, ao que parece) ou "duvida" (depois de uma divisa, sem certeza). ``areas`` e ``areas_em_duvida``: intervalos das
    medidas que não são, ou podem não ser, as do imóvel. ``fichas``: frases que só falam do outro.
    """

    matriculas: dict[int, str] = field(default_factory=dict)
    areas: list[tuple[int, int, str]] = field(default_factory=list)   # (início, fim, "vizinho" ou "origem")
    areas_em_duvida: list[tuple[int, int]] = field(default_factory=list)
    fichas: list[tuple[int, int]] = field(default_factory=list)


def _divisas_em(n: str) -> list[re.Match[str]]:
    so_localiza = [m.span() for m in _RE_SO_LOCALIZA.finditer(n)]
    return sorted((m for padrao in (_RE_CONFRONTO, _RE_LADO_DA_DIVISA) for m in padrao.finditer(n)
                   if not any(a <= m.start() < b for a, b in so_localiza)), key=lambda m: m.end())


_RE_DIRETO_A_MATRICULA = re.compile(r"(?:^|\b(?:com|d[ao])\s|:)\s*(?:[oa]\s+)?(?:imovel\s+(?:rural\s+)?(?:objeto\s+)?d[ae]\s+|imovel\s+)?$")


def _quem_confronta(n: str, pos: int) -> str:
    """De quem é a matrícula que vem depois de uma divisa: "vizinho", "provavel" ou "duvida".

    "Confrontando com a matrícula X" é a do vizinho; "confrontando com Fulano, matrícula X" deve ser;
    em "confrontando com a estrada municipal, matrícula X" ela é mais provavelmente a do imóvel.
    """
    antes = _antes_na_frase(n, pos)
    divisas = _divisas_em(antes)
    meio = antes[divisas[-1].end():] if divisas else antes
    # "com terras de Fulano e com a estrada municipal": só conta o último dos confrontantes
    meio = re.split(r"\be\s+(?=(?:com|ao?s?|pel[oa]s?|por)\b)", meio)[-1]
    if _RE_VOLTA_AO_DESCRITO.search(meio) or len(meio) > 150:
        return "duvida"
    if _RE_DIRETO_A_MATRICULA.search(meio):
        # "com Beltrano, do lado esquerdo, matrícula X" pode ser a do imóvel
        return "provavel" if divisas and not meio.strip() and divisas[-1].group(0).endswith(",") else "vizinho"
    desde = antes[divisas[-1].start():] if divisas else antes
    medida = _RE_ALGUMA_AREA.search(desde)
    if medida and re.search(r"(?:,|\s-)\s*(?:com|(?:a\s+)?area|medindo|contendo)\b[^,;]*$", desde[:medida.start()]):
        return "duvida"  # "confrontando com Fulano, com área de 4,84 ha, matrícula X"
    if _RE_TERRAS_DE_ALGUEM.search(meio):
        return "vizinho"
    if re.search(rf"\b{_BEM_A_VENDA}\b", meio):
        return "provavel"  # "confrontando com o Sítio Modelo (matrícula X)"
    return "duvida" if not divisas or _RE_DIVISA_SEM_DONO.search(meio) else "provavel"


def dados_de_outro_imovel(n: str, orig: str, inicios: list[int], frases: list[tuple[int, int]]) -> DadosDeOutro:
    """Separa, no texto corrido ``n``, a matrícula e a área do confrontante e do imóvel de origem das do imóvel.

    ``inicios``: onde começa cada linha; ``frases``: os intervalos das frases.
    """
    saida = DadosDeOutro()
    fins = inicios[1:] + [len(n) + 1]
    linhas = [_Linha(0, i, orig[a:b - 1], n[a:b - 1], False, a) for i, (a, b) in enumerate(zip(inicios, fins)) if n[a:b - 1].strip()]
    quebras = _quebras_sem_ponto(linhas)
    if quebras:  # a quebra de linha vale como ponto final
        letras = list(n)
        for a in quebras:
            letras[a - 1] = "\n"
        n = "".join(letras)
        frases = [(a, b) for ini, fim in frases for cortes in [[ini, *(q for q in quebras if ini < q < fim), fim]]
                  for a, b in zip(cortes, cortes[1:])]
    de_divisa: list[tuple[int, list[str]]] = []
    _mencoes_de_matricula(n, de_divisa)
    mencoes, em_lista = _mencoes_do_texto(linhas, n)
    do_descrito, na_lista, na_divisa = ({pos for pos, _ in grupo} for grupo in (mencoes, em_lista, de_divisa))

    titulos = {l.ini for l in linhas if _RE_SO_TITULO_DE_DIVISAS.match(l.n)}
    abertas = [False] * len(frases)  # a frase é de uma lista de confrontantes, ou da matrícula de origem
    em_divisas = False
    for k, (ini, fim) in enumerate(frases):
        frase = n[ini:fim]
        if _RE_ABRE_DIVISAS.match(frase) or ini in titulos:
            em_divisas = abertas[k] = True
        elif em_divisas and _RE_ITEM_DE_DIVISA.match(frase) and not _RE_SAI_DAS_DIVISAS.match(frase):
            abertas[k] = True
        else:
            em_divisas = False
            abertas[k] = bool(_RE_ABRE_ORIGEM.match(frase))

    comecos = [ini for ini, _ in frases]
    fim_da_mencao: dict[int, int] = {}
    for m in _txt._RE_MATRICULA.finditer(n):
        pos = m.start()
        if _txt._e_matricula_de_leiloeiro(n, m) or not _txt._numero_plausivel(m.group("n1")):
            continue
        fim_da_mencao[pos] = fim = _txt._lista_de_numeros(n, m)[1]
        k = max(0, bisect_right(comecos, pos) - 1)
        aberta, na_frase = bool(frases) and abertas[k], n[max(frases[k][0] if frases else 0, pos - ALCANCE_DA_MEDIDA):pos]
        na_linha = n[inicios[max(0, bisect_right(inicios, pos) - 1)]:pos]
        if _e_matricula_de_origem(n, pos):
            dono = "provavel" if _RE_ORIGEM_PROVAVEL.search(_antes_na_frase(n, pos, 60)) else "origem"
        elif pos in na_lista:
            dono = "lista"
        elif pos in do_descrito and aberta and not (_RE_ABRE_COM_A_MATRICULA.match(na_linha) or _RE_VOLTA_AO_DESCRITO.search(na_frase)
                                                    or _RE_PROPRIA_DEPOIS_DA_DIVISA.search(na_frase + n[pos:pos + 10])):
            dono = "lista"
        elif pos in do_descrito:
            antes = _antes_na_frase(n, pos, 90)
            if re.search(r"\bpresente\s+$", antes):
                dono = ""
            elif _RE_MATRICULA_DE_PASSAGEM.search(antes):
                dono = "passagem"
            elif _RE_MATRICULA_ABERTA.search(antes):
                dono = "passagem" if _RE_SAIU_UM_PEDACO.search(_antes_na_frase(n, pos)) else "duvida"
            else:
                dono = ""
        elif pos in na_divisa and not aberta and not _divisas_em(na_frase) and (
                _RE_ABRE_COM_ROTULO_DO_BEM.match(na_frase) or not na_frase and re.match(r"matricula[^:\d]{0,12}:", n[pos:pos + 30])):
            dono = ""  # "Imóvel: matrícula X", na linha abaixo da do confrontante
        elif pos in na_divisa:
            dono = "vizinho" if aberta or _RE_VIZINHO_DEPOIS.match(n, fim) else _quem_confronta(n, pos)
        else:
            dono = ""
        saida.matriculas[pos] = dono

    posicoes = sorted(saida.matriculas)
    anterior = ""  # de quem é a última matrícula citada antes da frase
    for k, (ini, fim) in enumerate(frases):
        frase = n[ini:fim]
        citadas = [(pos - ini, fim_da_mencao[pos] - ini, saida.matriculas[pos])
                   for pos in posicoes[bisect_left(posicoes, ini):bisect_left(posicoes, fim)]]
        medidas = list(_RE_ALGUMA_AREA.finditer(frase))
        if medidas:
            _medidas_de_outro(frase, ini, abertas[k], citadas, medidas, saida, anterior)
        if abertas[k] and not any(dono in ("", "duvida", "provavel") for _, _, dono in citadas) and not _RE_VOLTA_AO_DESCRITO.search(frase):
            saida.fichas.append((ini, fim))
        if citadas:
            anterior = citadas[-1][2]
        elif abertas[k]:
            anterior = "vizinho"
        elif not re.match(r"\W*area\b", frase):
            anterior = ""
    return saida


def _quebras_sem_ponto(linhas: list[_Linha]) -> list[int]:
    """Onde começa a linha que apresenta um imóvel logo abaixo de um dado sem ponto final ("...com 10,00 ha").

    Sob o título "CONFRONTANTES" a linha sem número é mais um vizinho, salvo depois de itens numerados.
    """
    quebras = []
    sob_titulo = numerada = False
    for antes, linha in zip(linhas, linhas[1:]):
        if _RE_SO_TITULO_DE_DIVISAS.match(antes.n):
            sob_titulo, numerada = True, False
        if _RE_SO_TITULO_DE_DIVISAS.match(linha.n) and linha.texto[:1].isupper():
            quebras.append(linha.ini)  # o título da lista não continua a linha de cima
            continue
        da_lista = bool(_RE_ITEM_DE_DIVISA.match(linha.n))
        if da_lista:
            numerada = True
        elif (_RE_APRESENTA_IMOVEL.match(linha.n) and linha.texto[:1].isupper() and re.search(r"(?:\d|\bha|\bhectares?|\))$", antes.n)
                and (not sob_titulo or numerada or linha.n.startswith("imovel"))):
            quebras.append(linha.ini)
            sob_titulo = False
    return quebras


def _medidas_de_outro(frase: str, ini: int, aberta: bool, citadas: list[tuple[int, int, str]],
                      medidas: list[re.Match[str]], saida: DadosDeOutro, anterior: str) -> None:
    """Distribui as medidas de uma frase: as que são de outro imóvel vão para ``saida``."""
    marcas = sorted([(m.end(), m.start(), False) for m in _divisas_em(frase)]
                    + [(m.end(), m.start(), True) for m in _RE_MARCA_DE_ORIGEM.finditer(frase)])
    fins, comecos = [c[1] for c in citadas], [c[0] for c in citadas]
    fim_da_ultima, dono_da_ultima = -1, ""  # a medida anterior e de quem ela é
    for m in medidas:
        pos, dono = m.start(), ""
        ultima = citadas[bisect_right(fins, pos) - 1] if fins and fins[0] <= pos else None
        seguinte = bisect_left(comecos, m.end())
        depois = citadas[seguinte] if seguinte < len(citadas) else None
        fim_da_marca, marca, de_origem = marcas[bisect_right(marcas, (pos, len(frase), True)) - 1] if marcas and marcas[0][0] <= pos else (-1, 0, False)
        perto = frase[max(0, pos - ALCANCE_DA_MEDIDA):pos]
        if fim_da_ultima >= 0 and _RE_MESMA_MEDIDA.match(frase[fim_da_ultima:pos]):
            dono = dono_da_ultima  # "10,00 ha (4,13 alqueires)"
        elif dono_da_ultima and _RE_MAIS_UMA_MATRICULA.search(frase[fim_da_ultima:pos]) and not _RE_VOLTA_AO_DESCRITO.search(frase[fim_da_ultima:pos]):
            dono = dono_da_ultima  # "matrículas 11.111, com 2,00 ha, e 33.333, com 2,84 ha"
        elif aberta:
            if not _RE_VOLTA_AO_DESCRITO.search(perto) and not (ultima and ultima[2] == ""):
                # "Confrontações: Fulano, Beltrano e a estrada, com área de 4,84 ha"
                solta = not ultima and re.match(r"^\W*(?:\d[\d.]*\s*[-.)]?\s*)?(?:confrontac|divisas|confrontantes|confinantes)", frase)
                dono = "duvida" if solta and "," in perto and _RE_COM_AREA.search(perto) else "vizinho"
        elif ultima and ultima[1] >= fim_da_marca:
            # a primeira medida depois da matrícula do outro é dele
            _, fim, de = ultima
            if de not in ("", "duvida") and fim_da_ultima < fim and not _RE_VOLTA_AO_DESCRITO.search(frase[fim:pos]):
                dono = {"origem": "origem", "provavel": "duvida"}.get(de, "vizinho")
                if de == "origem" and re.search(r",\s*(?:com|medindo|contendo|e\s+(?:com|tem|mede))\b", frase[fim:pos]) and \
                        not _RE_MARCA_DE_ORIGEM.search(frase[:fim]):
                    dono = "duvida"  # "sítio desmembrado da matrícula X, com área de 4,84 ha": pode ser a do sítio
        elif fim_da_ultima < fim_da_marca:
            entre, texto_da_marca = frase[fim_da_marca:pos], frase[marca:fim_da_marca]
            if _RE_VOLTA_AO_DESCRITO.search(entre) or len(entre) > 150:
                pass
            elif de_origem:
                # "área original de 10 ha" pode ser a única; "desmembrada da fazenda X, com área de 4,84 ha" é a da gleba
                do_que_saiu = texto_da_marca.startswith("de") or "transcric" in texto_da_marca
                incerta = "original" in texto_da_marca or do_que_saiu and _RE_COM_AREA.search(entre)
                dono = "" if len(entre) > 60 else "duvida" if incerta else "origem"
            elif not _RE_DIVISA_SEM_DONO.search(frase[marca:pos]) or _RE_TERRAS_DE_ALGUEM.search(entre):
                # "o imóvel vizinho, com área de 10 ha" é do vizinho; "confrontando com Fulano, com 4,84 ha" pode não ser
                do_lado = _RE_VIZINHO_DE.search(texto_da_marca) and not _RE_CONTRA_QUEM.match(entre)
                dono = "vizinho" if do_lado or not ("," in entre or _RE_COM_AREA.search(entre)) else "duvida"
        if not dono and depois and depois[2] in ("origem", "vizinho", "passagem") and _RE_PEDACO_QUE_SAIU.search(perto):
            dono = "vizinho"  # "foi destacada a área de 3 ha, que passou a constituir a matrícula X"
        if not dono and not citadas and anterior in ("vizinho", "lista", "origem") and not _RE_VOLTA_AO_DESCRITO.search(perto) and re.match(r"\W*area\b[^:]{0,20}:\s*$", frase[:min(pos, 60)]):
            dono = "duvida"  # "Confrontante: matrícula X", e "Área:" na linha de baixo
        if dono == "duvida":
            saida.areas_em_duvida.append((ini + pos, ini + m.end()))
        elif dono:
            saida.areas.append((ini + pos, ini + m.end(), dono))
        fim_da_ultima, dono_da_ultima = m.end(), dono


# --------------------------------------------------------------------------- #
# Fichas de pesquisa de mercado do laudo
# --------------------------------------------------------------------------- #

_NOME_DE_AMOSTRA = (r"(?:amostra|elemento(?:\s+(?:comparativo|amostral|de\s+pesquisa))?|paradigma|comparativo|dado|oferta|pesquisa|"
                    r"ficha(?:\s+de\s+pesquisa)?|"
                    r"imovel\s+(?:comparativo|pesquisado|ofertado))")
_NUMERO_DE_AMOSTRA = r"\s+(?:n[º°o.]*\s*)?0*\d{1,3}"
_RE_OFERTA = re.compile(
    r"^oferta\s*:\s*r\s?\$|\b(?:em\s+oferta|a\s+venda|(?:ofertad|anunciad|oferecid)[oa](?:\s+a\s+venda)?)\s+(?:por|a)\s+r\s?\$|"
    r"\b(?:valor|preco)\s+(?:de\s+oferta|ofertado|pedido)\s*:?\s*r\s?\$"
)
_RE_AMOSTRA = re.compile(rf"^{_NOME_DE_AMOSTRA}{_NUMERO_DE_AMOSTRA}\s*(?:$|(?:[-:.)]\s*|(?={_BEM_A_VENDA}\b))(?P<resto>.*)$)")
# sob título de pesquisa, qualquer lista numerada ou com marcador que dê bem e preço é de amostras
_RE_TITULO_DE_PESQUISA = re.compile(
    r"^(?:(?:\d[\d.]*|[ivx]+)\s*[-.)\u2013\u2014]?\s*)?(?:d[aeo]s?\s+)?(?:"
    r"(?:pesquisas?|coleta)(?:\s+(?:imobiliaria|d[aeo]s?\s+(?:dados|mercado|precos|valores|campo|imoveis|ofertas|amostras|elementos))\b.{0,40})?|"
    r"(?:amostras?|ofertas?)(?:\s+(?:de|coletad|pesquisad|d[ao]\s+mercado)\w*\b.{0,40})?|"
    r"(?:dados|elementos?|imoveis)\s+(?:de\s+(?:mercado|pesquisa)|amostra|comparativ|pesquisad|coletad|ofertad)\w*\b.{0,40})\s*:?$")
_RE_LINHA_DE_LISTA = re.compile(
    r"^(?:\(?(?:(?:ref|n[º°o]|imovel|item|[a-z])?[.\s]*\d{1,3}|[a-z])\s?[ªº°]?\s*"
    r"(?:amostra|elemento|oferta)?\s*[-).:\u2013\u2014]|[-•▪●*])\s*(?=[a-z])")
_RE_PAGINA_DE_AMOSTRA = re.compile(  # "Fotos da amostra 02", "AMOSTRA 2 (continuação)", "Fotos"
    rf"^{_NOME_DE_AMOSTRA}{_NUMERO_DE_AMOSTRA}\b|^[^.:]{{0,50}}\bd[aeo]s?\s+{_NOME_DE_AMOSTRA}s?(?:{_NUMERO_DE_AMOSTRA})?\b|"
    r"^(?:fotos?|fotografias|imagens)\s*(?:\d{1,3}\s*)?$")
# o que descreve um imóvel ou um anúncio; a tabela de homogeneização só tem fatores e números
_RE_DESCREVE_AMOSTRA = re.compile(
    r"\b(?:ofert\w+|anuncia\w+|a\s+venda|fazendas?|sitios?|chacaras?|glebas?|terrenos?|propriedades?|imoveis|imovel|pastage\w+|"
    r"imobiliaria|corretor\w*|telefone|contato|hectares?|alqueires?|arrendad\w+|ocupad\w+)\b"
)
_RE_HOMOGENEIZACAO = re.compile(r"\b(?:homogeneiz\w+|tratamento\s+(?:dos\s+dados|por\s+fatores|estatistico)|saneamento|fator(?:es)?\s+\w*\s*\d)")
_RE_ANEXO = re.compile(r"^anexo\s+(?:[ivxlc]+|\d{1,2})\b")
_RE_ANEXO_DE_FICHAS = re.compile(
    r"^anexo\s+(?:[ivxlc]+|\d{1,2})\s*[-\u2013\u2014:.]?\s*(?:fichas?\s+d[ae]s?\s+pesquisas?|pesquisas?\s+de\s+(?:mercado|precos|"
    r"valores|campo)|elementos?\s+(?:comparativos?|amostrais|de\s+pesquisa|pesquisados)|amostras?\b|dados\s+de\s+mercado)"
)
# títulos das partes do laudo que tratam do imóvel avaliado ou do resultado
_RE_SECAO_DO_LAUDO = re.compile(
    r"^(?:(?:\d[\d.]*|[ivx]+)\s*[-.)\u2013\u2014]?\s*)?(?:d[aeo]s?\s+)?(?:conclus\w+|resultados?\b|encerramento|considerac\w+\s+finais|parecer|"
    r"resumo|sintese|quesitos|respostas?\s+aos|vistoria|diagnostico|ocupacao|situacao|homogeneizac\w+|tratamento|calculos?|metodologia|"
    r"(?:determinacao|definicao|formacao|calculo)\s+do\s+valor|valor(?:es)?\s+(?:de\s+mercado|final|total|do\s+imovel|do\s+bem|da\s+avaliacao|"
    r"de\s+avaliacao|adotado|arbitrado|apurado|atribuido|de\s+liquidacao)|avaliac\w+(?:\s+(?:do|final|total)\b.*)?$|imovel\s+avali|"
    r"caracterizacao|descricao\s+do\s+(?:imovel|bem)|laudo\b)"
)
_RE_AVALIANDO = re.compile(r"\bavaliandos?\b|\bimovel\s+(?:objeto|avaliado|periciado|penhorado)\b|\bbem\s+(?:avaliado|periciado|penhorado)\b")
# "a 5 km do avaliando", "semelhante ao avaliando": é a ficha comparando a amostra, e não falando do imóvel
_RE_COMPARA_COM_O_AVALIANDO = re.compile(
    r"\b(?:distan\w+|semelhan\w+|similar\w*|superior\w*|inferior\w*|compar\w+|proxim\w+|km|em\s+relacao)\b[^.;]{0,60}\bavaliandos?\b"
)
_RE_CONCLUI = re.compile(r"\batribui(?:u|ndo)?-se\b|\bconclu\w+-se\b|"
    r"\b(?:diante|ante|em\s+face)\s+(?:do|o|ao)\s+exposto\b|\barbitr(?:a|ou|amos)(?:-se)?\b")
# fora de ficha, "o imóvel" é o avaliado
_RE_FALA_DO_IMOVEL_AVALIADO = re.compile(
    r"(?:^|[^a-z])(?:[oa]|ao|est[ea]|neste|deste)\s+(?:(?:referid|citad|present)[oe]\s+)?(?:imovel|propriedade)\b|\bvalor\s+de\s+mercado\b")
_RE_ABRE_DESCRICAO_DE_AMOSTRA = re.compile(rf"^(?:{_RE_MARCADOR[1:]}(?:imovel|{_BEM_A_VENDA})|(?:um[a]?\s+|outr[oa]\s+)?{_BEM_A_VENDA})\b(?!\s+avali)")
_RE_SEGUE_A_AMOSTRA = re.compile(
    r"^(?:fontes?|contatos?|telefones?|tel|imobiliaria|informantes?|anunciantes?|corretor\w*|link|site|(?:des)?ocupad[oa]|arrendad[oa]|possui|com)\b")


def _fala_do_avaliando(n: str, matriculas: set) -> bool:
    """A linha trata do imóvel avaliado (por esse nome ou pela matrícula), conclui, ou abre uma seção sobre ele?"""
    if len(n) <= 80 and _RE_SECAO_DO_LAUDO.match(n):
        return True
    if _RE_AVALIANDO.search(_RE_COMPARA_COM_O_AVALIANDO.sub(" ", n)) or _RE_CONCLUI.search(n):
        return True
    return any(matriculas & set(numeros) for _, numeros in _mencoes_de_matricula(n))


def _lista_da_pesquisa(linhas: list[_Linha], matriculas: set) -> list[int]:
    """Linhas que abrem cada amostra de uma lista sob título de pesquisa de mercado ("1) Fazenda..., R$ ...")."""
    cheias = [k for k, l in enumerate(linhas) if l.n and not l.borda]
    titulo = next((ordem for ordem, k in enumerate(cheias) if _RE_TITULO_DE_PESQUISA.match(linhas[k].n)), None)
    if titulo is None:
        return []
    secao: list[int] = []
    for anterior, k in zip(cheias[titulo:], cheias[titulo + 1:]):
        if _fala_do_avaliando(linhas[k].n, matriculas) or _e_titulo_novo(linhas[k], linhas[anterior]):
            break
        secao.append(k)
    abre = [ordem for ordem, k in enumerate(secao) if _RE_LINHA_DE_LISTA.match(linhas[k].n)]
    itens = []
    for a, b in zip(abre, abre[1:] + [len(secao)]):
        texto = " ".join(linhas[k].n for k in secao[a:min(b, a + 12)])
        if "$" in texto and re.search(rf"\b(?:{_BEM_A_VENDA}|imovel)\b", texto):
            itens.append(secao[a])
    return itens if len(itens) >= 2 and len(itens) == len(abre) else []


def _saidas_das_fichas(linhas: list[_Linha], matriculas: set) -> dict[int, list[tuple[int, int]]]:
    """Trechos, por posição na lista de linhas de uma página, que descrevem as amostras.

    Cada amostra vai do título dela ("AMOSTRA 2", "OFERTA: R$ ...") até o título seguinte. A última
    acaba na linha vazia, em título, na linha que fala do imóvel avaliado ou ao chegar ao tamanho das
    anteriores. A oferta contada em frase corrida ("em oferta por R$ ...") sai com as frases que
    descrevem o bem oferecido, e não com o parágrafo.
    """
    cheias = [k for k, l in enumerate(linhas) if l.n and not l.borda]
    abre = []
    for k in cheias:
        m = _RE_AMOSTRA.match(linhas[k].n)
        if m and (not m.group("resto") or _RE_DESCREVE_AMOSTRA.search(m.group("resto"))):
            abre.append(k)
    if len(abre) < 2:
        ofertas = [k for k in cheias if re.match(r"^oferta\s*:\s*r\s?\$", linhas[k].n)]
        abre = ofertas if len(ofertas) >= 2 else _lista_da_pesquisa(linhas, matriculas) or abre
    saidas: dict[int, list[tuple[int, int]]] = {}
    espacado = _espacado(linhas)

    def continua(k: int, anterior: int) -> bool:
        return (linhas[k].texto.lstrip()[:1].islower() or bool(_RE_PEDE_CONTINUACAO.search(linhas[anterior].n))
                or bool(_RE_SEGUE_A_AMOSTRA.match(linhas[k].n)))

    if abre:
        cortes = [bisect_left(cheias, k) for k in abre] + [len(cheias)]
        trechos = [cheias[a:b] for a, b in zip(cortes, cortes[1:])]
        if len(trechos) > 1:
            maior = max(len(t) for t in trechos[:-1])
        else:  # uma só: vai até a linha da oferta
            maior = next((ordem + 1 for ordem, k in enumerate(trechos[0][:12]) if _RE_OFERTA.search(linhas[k].n)), 1)
        com_vazia = any(b - a > 1 for t in trechos[:-1] for a, b in zip(t, t[1:]))
        com_imovel = any(_RE_FALA_DO_IMOVEL_AVALIADO.search(linhas[k].n) for t in trechos[:-1] for k in t)
        for t in trechos:
            ultimo = t is trechos[-1]
            for ordem, k in enumerate(t):
                if ordem and _fala_do_avaliando(linhas[k].n, matriculas):
                    break
                if ordem and ultimo and ((ordem >= maior and not continua(k, t[ordem - 1]))
                                         or (k - t[ordem - 1] > 1 and not com_vazia and not espacado)
                                         or (not com_imovel and _RE_FALA_DO_IMOVEL_AVALIADO.search(linhas[k].n))
                                         or _e_titulo_novo(linhas[k], linhas[t[ordem - 1]])):
                    break
                saidas[k] = [(0, len(linhas[k].texto))]
    if re.search(r"r\s?\$", " ".join(linhas[k].n for k in cheias if k not in saidas)):
        for i, a, b in _frases_de_oferta(linhas, set(saidas), espacado, matriculas):
            saidas.setdefault(i, []).append((a, b))
    return saidas


def _frases_de_oferta(linhas: list[_Linha], ja_fora: set, espacado: bool, matriculas: set) -> list[tuple[int, int, int]]:
    """As frases com uma oferta, e as vizinhas que descrevem o bem oferecido."""
    linhas = [replace(l, n="") if l.n and _e_titulo_novo(l, None) else l for l in linhas]  # o título fica, e separa
    frases = [f for f in _frases(linhas, set()) if f.partes[0][0] not in ja_fora]
    saem: set[int] = set()
    for k, frase in enumerate(frases):
        oferta = _RE_OFERTA.search(frase.n)
        if not oferta or _fala_do_avaliando(frase.n, matriculas):
            continue
        antes = frase.n[:oferta.start()]
        bem = re.search(rf"\b{_BEM_A_VENDA}\b", antes)
        imovel = _RE_FALA_DO_IMOVEL_AVALIADO.search(antes)
        if imovel and (imovel.start() < bem.start() if bem else not (k and _RE_ABRE_DESCRICAO_DE_AMOSTRA.match(frases[k - 1].n))):
            continue  # "o imóvel fica perto de sítio em oferta por...", "o imóvel já foi anunciado por...": é do avaliado
        inicio = k
        if not bem:
            for j in range(k - 1, max(-1, k - 9), -1):
                de_cima = frases[j]
                salto = frases[j + 1].partes[0][0] - de_cima.partes[-1][0]
                if (j in saem or (salto > 1 and not espacado) or _RE_OFERTA.search(de_cima.n) or _fala_do_avaliando(de_cima.n, matriculas)
                        or _RE_FALA_DO_IMOVEL_AVALIADO.search(de_cima.n)):
                    break
                if _RE_ABRE_DESCRICAO_DE_AMOSTRA.match(de_cima.n):
                    inicio = j
                    break
                if inicio == j + 1 and not _RE_FIM_DE_FRASE.search(de_cima.n):
                    inicio = j  # linha sem ponto, logo acima de "Oferta: R$"
        saem.update(range(inicio, k + 1))
        for j in range(k + 1, len(frases)):  # "Fonte: imobiliária.", na mesma linha
            if frases[j].partes[0][0] != frase.partes[-1][0] or not _RE_SEGUE_A_AMOSTRA.match(frases[j].n):
                break
            saem.add(j)
    return [parte for k in sorted(saem) for parte in frases[k].partes]


def sem_fichas_de_pesquisa(doc: Optional[DocumentoLido]) -> tuple[Optional[DocumentoLido], list[int]]:
    """Laudo sem as fichas de pesquisa de mercado, e as páginas de que elas saíram (a partir de 1).

    As fichas ("AMOSTRA 03", "ELEMENTO 2", "OFERTA: R$ ...", "em oferta por R$ ...") descrevem os
    imóveis usados na comparação: dizem que um deles está arrendado ou ocupado, ou têm outra área,
    e isso não é o imóvel avaliado. Saem as páginas da primeira à última ficha, mais a continuação
    da última; o anexo que se anuncia como de fichas sai inteiro. Da página que também trata do
    imóvel avaliado (conclusão, valor, ou que o cita) saem só os trechos das amostras.
    """
    if doc is None or doc.erro or not doc.paginas:
        return doc, []
    try:
        return _tirar_fichas(doc)
    except Exception:  # documento estranho: segue inteiro
        return doc, []


def _sem_trechos(texto: str, trechos: list[tuple[int, int]]) -> str:
    letras = list(texto)
    for a, b in trechos:
        letras[a:b] = " " * (min(b, len(letras)) - a)
    return "".join(letras).strip()


def _tirar_fichas(doc: DocumentoLido) -> tuple[DocumentoLido, list[int]]:
    todas: list[list[_Linha]] = [[] for _ in doc.paginas]
    for linha in _linhas(doc)[0]:
        todas[linha.pagina].append(replace(linha, indice=len(todas[linha.pagina])))
    por_pagina = [[l.n for l in linhas if l.n and not l.borda] for linhas in todas]  # sem cabeçalho nem rodapé repetidos

    def e_ficha(linhas: list[str]) -> bool:
        if any(_RE_OFERTA.search(n) for n in linhas):
            return True
        corpo = [n for n in linhas if not _RE_AMOSTRA.match(n)]
        restos = [m.group("resto") or "" for n in linhas for m in [_RE_AMOSTRA.match(n)] if m]
        if len(corpo) == len(linhas) or any(_RE_HOMOGENEIZACAO.search(n) for n in corpo):
            return False
        return any(_RE_DESCREVE_AMOSTRA.search(n) for n in corpo + restos)

    com_ficha = [p for p, linhas in enumerate(por_pagina) if e_ficha(linhas) or _lista_da_pesquisa(todas[p], set())]
    if not com_ficha:
        return doc, []
    antes_das_fichas = " ".join(n for linhas in por_pagina[:com_ficha[0]] for n in linhas)
    matriculas = {d for _, numeros in _mencoes_de_matricula(antes_das_fichas) for d in numeros}
    do_avaliando = {p for p, linhas in enumerate(por_pagina) if any(_fala_do_avaliando(n, matriculas) for n in linhas)}
    saidas = {p: _saidas_das_fichas(todas[p], matriculas) for p in com_ficha}

    def fala_do_imovel(p: int) -> bool:
        """A página, fora das fichas, fala de "o imóvel"? Na que tem título de amostra, "o imóvel" é a amostra."""
        if any(_RE_PAGINA_DE_AMOSTRA.match(n) for n in por_pagina[p]):
            return False
        sobra = [_sem_trechos(l.p, saidas.get(p, {}).get(k, [])) for k, l in enumerate(todas[p]) if l.n and not l.borda]
        return any(_RE_FALA_DO_IMOVEL_AVALIADO.search(" ".join(n.split())) for n in sobra)

    fora: set[int] = set()
    if len(doc.paginas) >= 3:
        nas_fichas, no_anexo = _paginas_de_fichas(por_pagina, com_ficha)
        fora = ({p for p in nas_fichas - no_anexo if not fala_do_imovel(p)} | no_anexo) - do_avaliando
        if len(fora) >= len(doc.paginas) - 1:
            return doc, []  # quase tudo sairia: o documento não é um laudo comum
    paginas = ["" if p in fora else pagina for p, pagina in enumerate(doc.paginas)]
    em_parte = []
    for p in com_ficha:
        if p not in fora and saidas[p]:
            paginas[p] = "\n".join(_sem_trechos(l.texto, saidas[p][k]) if k in saidas[p] else l.texto for k, l in enumerate(todas[p]))
            em_parte.append(p)
    if not fora and not em_parte:
        return doc, []
    novo = DocumentoLido(paginas=paginas, total_paginas=doc.total_paginas, digitalizado=doc.digitalizado, erro=doc.erro,
                         paginas_sem_texto=list(doc.paginas_sem_texto), avisos=list(doc.avisos))
    return novo, [p + 1 for p in sorted(fora | set(em_parte))]


def _paginas_de_fichas(por_pagina: list[list[str]], com_ficha: list[int]) -> tuple[set[int], set[int]]:
    """Páginas que só têm fichas (da primeira à última, e a continuação desta) e as do anexo de fichas."""
    nas_fichas: set[int] = set()
    no_anexo: set[int] = set()
    com_anexo = {p for p, linhas in enumerate(por_pagina) if any(_RE_ANEXO.match(n) for n in linhas[:6])}
    de_fichas = [p for p in sorted(com_anexo) if any(_RE_ANEXO_DE_FICHAS.match(n) for n in por_pagina[p][:6])]
    if len(com_ficha) >= 2 and max(b - a for a, b in zip(com_ficha, com_ficha[1:])) <= 3:
        def de_amostra(p: int) -> bool:
            return any(_RE_PAGINA_DE_AMOSTRA.match(n) for n in por_pagina[p])

        passo = min(b - a for a, b in zip(com_ficha, com_ficha[1:]))
        rotuladas = any(de_amostra(p) for p in range(com_ficha[0], com_ficha[-1]) if p not in com_ficha)
        fim = com_ficha[-1]
        for _ in range(passo - 1):  # a última ficha ocupa tantas páginas quanto as outras, se a seguinte for como as do meio
            if fim + 1 >= len(por_pagina) or fim + 1 in com_anexo:
                break
            if not de_amostra(fim + 1) and (rotuladas or any("r$" in n.replace(" ", "") for n in por_pagina[fim + 1])):
                break
            fim += 1
        nas_fichas.update(range(com_ficha[0], fim + 1))
    for inicio in de_fichas:  # do título do anexo até o anexo seguinte (ou o fim do documento)
        fim = next((p for p in sorted(com_anexo) if p > inicio and p not in de_fichas), len(por_pagina))
        if any(inicio <= p < fim for p in com_ficha):
            no_anexo.update(range(inicio, fim))
    return nas_fichas, no_anexo


def recortar(doc: Optional[DocumentoLido], alvo: Optional[Alvo]) -> Recorte:
    """Separa o que é do imóvel do anúncio. Nunca lança exceção por causa do conteúdo."""
    if doc is None or doc.erro or not doc.paginas:
        return Recorte()
    try:
        linhas, plano = _linhas(doc)
        recorte = _por_itens(doc, linhas, alvo)
        if recorte is not None and not recorte.partes:
            return recorte
        separado = _por_matriculas(doc, linhas, plano, alvo)
        if separado is None and alvo is not None and alvo.matriculas:
            outros = _outros_imoveis(linhas, plano, alvo)
            separado = Recorte(itens=outros + 1, varios=True) if outros else None
        return separado or recorte or Recorte()
    except Exception:  # documento estranho: segue sem recorte
        return Recorte()
