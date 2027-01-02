"""Leitura de texto de anúncios e editais de leilão.

Funções puras (sem rede, sem estado) que transformam o que os sites escrevem em
dados do contrato: valores em reais, áreas em hectares, datas no fuso de Brasília,
número do processo, matrícula, códigos rurais (CAR, CCIR, CIB/NIRF) e ocupação.

Regra geral: quando o texto é ambíguo ou não traz o dado, a função devolve ``None``.
Nenhuma função aqui adivinha valor.
"""
from __future__ import annotations

import html
import math
import re
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

from . import piso as _piso
from .modelo import BRT

__all__ = [
    "sem_acento",
    "limpar",
    "parse_brl",
    "parse_numero_br",
    "AreaLida",
    "parse_area",
    "area_decimal",
    "parse_area_construida",
    "parse_data_hora",
    "cnj_valido",
    "extrair_processo",
    "extrair_matricula",
    "extrair_car",
    "extrair_ccir",
    "extrair_cib",
    "detectar_ocupacao",
    "mascarar_documentos",
    "tem_documento_pessoal",
    "HA_POR_ALQUEIRE_PAULISTA",
    "HA_POR_ALQUEIRE_MINEIRO",
]

# Conversões de área (1 alqueire paulista = 24.200 m²; mineiro ou goiano = 48.400 m²)
HA_POR_ALQUEIRE_PAULISTA = 2.42
HA_POR_ALQUEIRE_MINEIRO = 4.84
AREA_MIN_HA = 0.005
AREA_MAX_HA = 200_000.0

UFS = (
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
)

_RE_ESPACOS = re.compile(r"\s+")


# --------------------------------------------------------------------------- #
# Normalização
# --------------------------------------------------------------------------- #

def sem_acento(s: Any) -> str:
    """Minúsculas, sem acentos e com espaços colapsados (mesma ideia do ``semAcento`` do app)."""
    if s is None:
        return ""
    decomposto = unicodedata.normalize("NFD", str(s))
    limpo = "".join(ch for ch in decomposto if not unicodedata.combining(ch))
    return _RE_ESPACOS.sub(" ", limpo.lower()).strip()


def _com_as_linhas(s: Any, minusculas: bool = True) -> str:
    """Como ``sem_acento``, mas guarda a quebra de linha, que separa o rótulo da resposta na tabela extraída em linhas."""
    decomposto = unicodedata.normalize("NFD", "\n".join(linha for bruta in str(s).splitlines() if (linha := _RE_ESPACOS.sub(" ", bruta).strip())))
    limpo = "".join(ch for ch in decomposto if not unicodedata.combining(ch))
    return limpo.lower() if minusculas else limpo


_RE_BLOCO_INVISIVEL = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_RE_COMENTARIO = re.compile(r"<!--.*?-->", re.S)
_RE_TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
_RE_INVISIVEIS = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_RE_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# escapes que sobraram de uma serialização malfeita na fonte: \' vira ', \n vira espaço
_RE_ESCAPE_QUEBRA = re.compile(r"\\[nrt](?![a-zà-ÿ])")
_RE_ESCAPE = re.compile(r"""\\+(["'/])""")


def limpar(texto: Any, limite: Optional[int] = None) -> str:
    """Tira HTML, entidades e escapes de barra invertida, colapsa espaços e, se ``limite`` for dado,
    corta em fim de palavra.

    O resultado cortado termina em "..." e nunca passa de ``limite`` caracteres.
    """
    if texto is None:
        return ""
    s = str(texto)
    for _ in range(3):
        s = _RE_BLOCO_INVISIVEL.sub(" ", s)
        s = _RE_COMENTARIO.sub(" ", s)
        s = _RE_TAG.sub(" ", s)
        novo = html.unescape(s)
        if novo == s:
            break
        s = novo
    s = _RE_INVISIVEIS.sub("", s)
    s = _RE_CONTROLE.sub(" ", s)
    if "\\" in s:
        s = _RE_ESCAPE.sub(r"\1", _RE_ESCAPE_QUEBRA.sub(" ", s))
    s = _RE_ESPACOS.sub(" ", s).strip()
    if limite is not None and len(s) > limite:
        s = _cortar(s, max(0, int(limite)))
    return s


def _cortar(s: str, limite: int) -> str:
    if limite <= 3:
        return s[:limite]
    util = limite - 3
    corte = s[:util]
    if not s[util].isspace():
        espaco = corte.rfind(" ")
        if espaco > 0:
            corte = corte[:espaco]
    corte = corte.rstrip(" ,;:-\u2013(/")
    return corte + "..."


_MAPA_POSICIONAL = {
    "\u00a0": " ", "\u2007": " ", "\u202f": " ", "\u2009": " ", "\u200a": " ", "\u3000": " ",
    "\t": " ", "\n": " ", "\r": " ", "\x0b": " ", "\x0c": " ",
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"',
    "\u2018": "'", "\u2019": "'", "\u00b4": "'", "`": "'",
    "\u00b0": "\u00ba",  # sinal de grau usado no lugar do ordinal
    "\u00b2": "2",
    "\u200b": " ", "\ufeff": " ",
}


def _posicional(texto: Any) -> tuple[str, str]:
    """Devolve ``(original, normalizado)`` com o MESMO comprimento.

    O normalizado fica em minúsculas, sem acentos, com travessões e aspas unificados e
    "²" trocado por "2". Como cada caractere ocupa a mesma posição nos dois textos, um
    trecho achado no normalizado pode ser recortado do original.
    """
    original = unicodedata.normalize("NFC", "" if texto is None else str(texto))
    saida: list[str] = []
    for ch in original:
        if ch < "\x80":
            saida.append(" " if ch in "\t\n\r\x0b\x0c" else ch.lower())
            continue
        mapeado = _MAPA_POSICIONAL.get(ch)
        if mapeado is not None:
            saida.append(mapeado)
            continue
        base = "".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c)).lower()
        saida.append(base[0] if base else " ")
    return original, "".join(saida)


# --------------------------------------------------------------------------- #
# Números e valores
# --------------------------------------------------------------------------- #

_TOKEN_NUMERO = r"\d[\d.,]*\d|\d"
_RE_GRUPOS_PONTO = re.compile(r"\d{1,3}(?:\.\d{3})+")
_RE_GRUPOS_VIRGULA = re.compile(r"\d{1,3}(?:,\d{3})+")


def _interpretar_numero(cru: str) -> Optional[Decimal]:
    """Aplica as regras brasileiras de separadores a um token de dígitos, pontos e vírgulas."""
    s = cru.strip().strip(".,")
    if not s or not s[0].isdigit():
        return None
    tem_ponto, tem_virgula = "." in s, "," in s
    try:
        if tem_ponto and tem_virgula:
            ultimo = max(s.rfind("."), s.rfind(","))
            decimal, milhar = s[ultimo], ("," if s[ultimo] == "." else ".")
            inteiro, fracao = s[:ultimo], s[ultimo + 1:]
            if decimal in inteiro or not fracao.isdigit():
                return None
            grupos = _RE_GRUPOS_PONTO if milhar == "." else _RE_GRUPOS_VIRGULA
            if not grupos.fullmatch(inteiro):
                return None
            return Decimal(inteiro.replace(milhar, "") + "." + fracao)
        if tem_virgula:
            if s.count(",") == 1:
                inteiro, fracao = s.split(",")
                return Decimal(inteiro + "." + fracao)
            if _RE_GRUPOS_VIRGULA.fullmatch(s):
                return Decimal(s.replace(",", ""))
            return None
        if tem_ponto:
            if s.count(".") > 1:
                if _RE_GRUPOS_PONTO.fullmatch(s):
                    return Decimal(s.replace(".", ""))
                return None
            inteiro, fracao = s.split(".")
            if len(fracao) == 3 and 1 <= len(inteiro) <= 3 and inteiro.strip("0"):
                return Decimal(inteiro + fracao)  # "1.500" é milhar
            return Decimal(inteiro + "." + fracao)  # "750000.00", "1.5"
        return Decimal(s)
    except InvalidOperation:
        return None


def _para_float(valor: Any) -> Optional[float]:
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float, Decimal)):
        try:
            f = float(valor)
        except (OverflowError, ValueError):
            return None
        return f if math.isfinite(f) else None
    return None


_RE_NUMERO_SOLTO = re.compile(rf"(?<!\d)(?<!\d[.,])({_TOKEN_NUMERO})")


def parse_numero_br(s: Any) -> Optional[float]:
    """Lê o primeiro número do texto com as regras brasileiras de separadores.

    "1.234,5" -> 1234.5; "1.500" -> 1500.0; "750000.00" -> 750000.0; "1,234" -> 1.234.
    Aceita zero e número negativo (sinal colado ao número). Sem número legível, ``None``.
    """
    if isinstance(s, (int, float, Decimal)) and not isinstance(s, bool):
        return _para_float(s)
    if s is None or isinstance(s, bool):
        return None
    _, n = _posicional(s)
    m = _RE_NUMERO_SOLTO.search(n)
    if not m:
        return None
    valor = _interpretar_numero(m.group(1))
    if valor is None:
        return None
    i = m.start(1)
    negativo = i > 0 and n[i - 1] == "-" and (i == 1 or n[i - 2] in " ($:=")
    return float(-valor if negativo else valor)


_SEM_VALOR = {
    "", "-", "--", "---", "a consultar", "sob consulta", "consultar", "consulte", "consulte-nos",
    "nao informado", "nao informada", "nao disponivel", "indisponivel", "a definir", "a combinar",
    "n/d", "nd", "n/a", "s/v", "null", "none", "nan", "undefined",
}
_MULTIPLICADORES = {
    "mil": Decimal(1_000), "k": Decimal(1_000),
    "mi": Decimal(1_000_000), "mm": Decimal(1_000_000),
    "milhao": Decimal(1_000_000), "milhoes": Decimal(1_000_000),
    "bi": Decimal(1_000_000_000), "bilhao": Decimal(1_000_000_000), "bilhoes": Decimal(1_000_000_000),
}
_VALOR = (
    rf"(?P<num>{_TOKEN_NUMERO})"
    r"(?:\s*(?P<mult>milhoes|milhao|mil|mi|mm|bilhoes|bilhao|bi|k)\b)?"
    rf"(?:\s+e\s+(?P<num2>{_TOKEN_NUMERO})\s*mil\b)?"
)
_RE_VALOR_COM_CIFRAO = re.compile(r"(?P<neg0>-\s*)?r\s?\$\s*(?P<neg>-\s*)?" + _VALOR)
_RE_VALOR_PURO = re.compile(
    r"(?:[^\d:=]*[:=]\s*)?(?:brl\s*)?(?P<neg>-\s*)?" + _VALOR
    + r"\s*(?:de\s+)?(?:reais|real)?\s*(?:\([^)]*\))?[\s.;,]*"
)


def parse_brl(s: Any) -> Optional[float]:
    """Converte um valor em reais para ``float``.

    Aceita "R$ 1.234.567,89", "1.234.567", "R$ 750 mil", "1,5 mi", "2 milhões" e números
    já convertidos. Textos sem valor ("A consultar", "-"), zero e negativos viram ``None``.
    Sem "R$", o texto precisa ser só o valor (com rótulo opcional antes de dois-pontos).
    """
    if isinstance(s, (int, float, Decimal)) and not isinstance(s, bool):
        f = _para_float(s)
        return f if f is not None and f > 0 else None
    if s is None or isinstance(s, bool):
        return None
    n = sem_acento(s)
    if n in _SEM_VALOR:
        return None
    m = _RE_VALOR_COM_CIFRAO.search(n)
    if m is None:
        if "$" in n:
            return None  # outra moeda (US$) ou cifrão sem número
        m = _RE_VALOR_PURO.fullmatch(n)
        if m is None:
            return None
    if m.group("neg") or m.groupdict().get("neg0"):
        return None
    valor = _interpretar_numero(m.group("num"))
    if valor is None:
        return None
    mult = m.group("mult")
    if mult:
        valor *= _MULTIPLICADORES[mult]
        if m.group("num2") and _MULTIPLICADORES[mult] >= 1_000_000:
            resto = _interpretar_numero(m.group("num2"))
            if resto is None:
                return None
            valor += resto * 1000
    f = float(valor)
    return f if math.isfinite(f) and f > 0 else None


# --------------------------------------------------------------------------- #
# Áreas
# --------------------------------------------------------------------------- #

@dataclass
class AreaLida:
    """Área de terra lida de um texto."""

    ha: float       # área em hectares
    texto: str      # trecho original ("5 alqueires paulistas", "12,1 ha"); "13,91,10 ha" sai decimal
    unidade: str    # "ha", "m2" ou "alqueire"
    centiares: bool = False  # escrita em hectare, are e centiare: é a medida exata do registro


_UNIDADE_HA = r"(?:hectares?\b|hect\b\.?|has?\b)"
_UNIDADE_M2 = r"(?:m(?:ts?|etros?)?\.?\s?2\b(?![.,]\d)|m(?:ts?|etros?)?\.?\s*quadrados?\b)"
_UNIDADE_ALQ = r"(?:alqueir(?:es|e)\b|alqs?\b\.?)"
_RE_AREA = re.compile(
    rf"(?<!\w)(?<!\d[.,/])(?P<num>{_TOKEN_NUMERO})"
    r"\s*(?:\((?P<extenso>[^()\d]{2,90})\)\s*)?"
    r"(?:(?P<mult>mil|milhao|milhoes)\s+(?:de\s+)?)?"
    rf"(?P<un>(?P<ha>{_UNIDADE_HA})|(?P<m2>{_UNIDADE_M2})|(?P<alq>{_UNIDADE_ALQ}))"
)
_RE_INCRA = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d+)[.,](\d{2})[.,](\d{2})")
# "13,91,10 hectares": 13 hectares, 91 ares e 10 centiares
_RE_AREA_HA_A_CA = re.compile(rf"(?<!\w)(?<!\d[.,/]){_RE_INCRA.pattern}(?=\s*(?:\([^()\d]{{2,90}}\)\s*)?{_UNIDADE_HA})", re.I)
_RE_ARES = re.compile(
    r"\s*,?\s*(?:e\s+)?(\d{1,2})\s*(?:(?P<ares>ares?\b)|a\b)\s*,?\s*(?:e\s+)?(?:(\d{1,2})\s*(?:centiares?\b|ca\b))?"
)
_RE_QUALIF_ALQ = re.compile(r"[\s-]*(paulistas?|mineiros?|goianos?|geometricos?|baianos?|do\s+norte|nortistas?)\b")
_RE_HA_ACENTUADO_OK = re.compile(r"\s*(?:$|[,.;:)\]]|-|de\b|em\b|com\b|e\b|ou\b|aprox|mais\b|no\b|na\b)")
_RE_MEIO_ALQ = re.compile(r"(?<!\w)(?P<num>meio)\s+(?P<un>(?P<alq>alqueire)\b)")

_CONSTRUCOES = (
    r"casas?(?:[\s-]sede)?|sede|residencias?|moradias?|sobrados?|edicula|galpao|galpoes|barracao|barracoes|"
    r"predios?|edificac(?:ao|oes)|construc(?:ao|oes)|benfeitorias?|salao|saloes|escritorio|deposito|"
    r"garagem|alojamentos?|estabulo|cocheiras?|celeiro|paiol|tulha|capela|quiosque|aviarios?|pocilga|"
    r"apartamentos?|apto|lojas?|salas?|armazem|armazens|cobertura|varanda|area\s+de\s+lazer|churrasqueira|"
    r"piscina|granja|oficina|refeitorio|lavanderia|vestiario|guarita|portaria"
)
_TERRAS_FORTES = r"terrenos?|lotes?\s+de\s+terrenos?|lotes?|terras|quinhao|fracao\s+ideal|parte\s+ideal"
_TERRAS_RURAIS = (
    r"sitios?|fazendas?|chacaras?|glebas?|haras|estancia|rancho|imove(?:l|is)|propriedades?|areas?|"
    r"quinhoes|partes?"
)
_RE_SUBST = re.compile(
    rf"\b(?:(?P<c>{_CONSTRUCOES})|(?P<tf>{_TERRAS_FORTES})|(?P<tr>{_TERRAS_RURAIS}))\b"
)
_CONECTIVOS = (
    r"(?:\s|[:=,\"'(]|-|\ba\b|\bo\b|\bde\b|\bdo\b|\bda\b|\be\b|\bem\b|\bcom\b|\bc/|\bsua\b|\bseu\b|\buma?\b|"
    r"\bigual\b|\bcerca\b|\bmais\s+ou\s+menos\b|\baprox(?:imad[ao]s?|imadamente|\.)?|\bestimad[ao]\b|"
    r"\btotal\b|\btotaliza(?:ndo)?\b|\bperfaz(?:endo)?\b|\bmed(?:e|em|indo)\b|\bpossu(?:i|indo)\b|"
    r"\b(?:tem|tendo)\b|\bcontendo\b|\bencerra(?:ndo)?\b|\bsendo\b|\bsuperficial\b|\boriginal\b|\breal\b)*"
)
_ROTULO_CONSTRUIDA = (
    r"(?:area|a\.)\s*(?:total\s+)?(?:construid[ao]|edificad[ao]|util|privativ[ao]|cobert[ao]|comum|predial|"
    r"de\s+construc(?:ao|oes)|da\s+construc(?:ao|oes)|das\s+construc(?:ao|oes)|das\s+benfeitorias|"
    r"de\s+garage(?:m|ns)|de\s+divisao)(?:\s+(?:total|averbad[ao]|estimad[ao]|aproximad[ao]|de))*"
    r"|a\.\s?c\.?|construc(?:ao|oes)|edificac(?:ao|oes)|benfeitorias?"
)
_ROTULO_TERRA = (
    r"area\s+(?:total|superficial|territorial|global|real|registrada|titulada|medida|remanescente|bruta|"
    r"georreferenciada|rural|de\s+terras?|d[eo]\s+terreno|terreno|do\s+imovel|do\s+lote|da\s+gleba|"
    r"da\s+propriedade|da\s+matricula)(?:\s+(?:total|de\s+terras?))?"
    r"|a\.\s?t\.?|superficie|extensao(?:\s+superficial)?"
)
_RE_ROTULO_CONSTRUIDA_FIM = re.compile(rf"(?:^|[^a-z])(?P<r>{_ROTULO_CONSTRUIDA}){_CONECTIVOS}$")
_RE_ROTULO_TERRA_FIM = re.compile(rf"(?:^|[^a-z])(?P<r>{_ROTULO_TERRA}){_CONECTIVOS}$")
_RE_ROTULO_AREA_FIM = re.compile(rf"(?:^|[^a-z])(?P<r>areas?){_CONECTIVOS}$")
_RE_VERBO_FIM = re.compile(
    rf"\b(?P<v>totaliza(?:ndo)?|perfaz(?:endo)?|med(?:e|em|indo)|encerra(?:ndo)?){_CONECTIVOS}$"
)
_RE_DIREITA_CONSTRUIDA = re.compile(
    # "125 m2 (área construída)": o parêntese traz só o qualificativo, sem outro número
    r"\s*\(\s*(?:de\s+)?(?:area\s+)?(?:total\s+)?(?:construid[ao]s?|edificad[ao]s?|de\s+construc(?:ao|oes)|"
    r"uteis|util|privativ[ao]s?|cobert[ao]s?)\s*\)|"
    r"\s*(?:\([^)]{0,40}\)\s*)?(?:de\s+|em\s+)?(?:area\s+)?(?:total\s+)?(?:construid[ao]s?|edificad[ao]s?|"
    r"de\s+construc(?:ao|oes)|uteis|util|privativ[ao]s?|cobert[ao]s?|de\s+area\s+comum|de\s+benfeitorias)\b"
)
_RE_DIREITA_TERRA = re.compile(
    r"\s*(?:\([^)]{0,40}\)\s*)?(?:de\s+)?(?:area\s+(?:d[eo]\s+)?terreno|terreno\b|terras?\b|area\s+total\b|"
    r"area\s+superficial\b)"
)
_RE_DIREITA_PARCIAL = re.compile(
    r"\s*(?:\([^)]{0,40}\)\s*)?(?:de|em|com|sao|destinad[ao]s?\s+a|ocupad[ao]s?\s+(?:com|por))\s+"
    r"(?:pasto|pastagens?|mata|matas|reserva|app\b|preservacao|cana|eucalipto|lavoura|culturas?|cafe|"
    r"plantio|varzea|cerrado|capoeira|brejo|reflorestamento|servidao)"
    r"|\s*,?\s*d[ae]\s+area\s+de\s+(?:reserva|preservacao)"
)
_RE_ESQUERDA_PARCIAL = re.compile(
    r"\b(?:reserva\s+(?:legal|florestal)|preservacao\s+permanente|app|servidao|faixa\s+de\s+dominio|"
    r"sobre\s+as?\s+areas?|area\s+de\s+(?:pasto|pastagens?|mata|cana|lavoura|eucalipto|varzea))"
    rf"{_CONECTIVOS}$"
)
_RE_ESQUERDA_MAIOR = re.compile(
    r"\b(?:area|imovel|gleba|todo|porcao)\s+maior\b|\bdo\s+todo\b|\barea\s+(?:total\s+)?original\b|\bmaior\s+area\b"
)
_RE_EQUIVALENCIA_FIM = re.compile(
    r"(?:\bou(?:\s+seja)?|\bequivalentes?(?:\s+a)?|\bcorrespondentes?(?:\s+a)?|\biguais?\s+a|\bisto\s+e|=|\()"
    r"[\s,:]*(?:aprox(?:imadamente|\.)?\s*)?$"
)
_ABREVIATURAS = {
    "aprox", "apr", "mat", "matr", "proc", "obs", "art", "fls", "fl", "av", "ltda", "cia", "num", "tel",
    "cep", "lot", "res", "jd", "vl", "pq", "faz", "sit", "chac", "dr", "dra", "sr", "sra", "eng", "prof",
    "cel", "gal", "pres", "sto", "sta", "km", "min", "max", "inc", "reg", "cart", "of", "cap", "pag", "vol",
    "ref", "cod", "doc", "insc", "cad", "mun", "est", "fed", "ind", "hab", "dorm", "coz", "gar", "apto",
    "ap", "bl", "qd", "lt", "cj", "sl", "lj", "pav", "terr", "constr", "rod", "estr", "tv", "al", "ha",
    "has", "alq", "alqs", "hect", "mts", "mt", "tot", "priv", "aprx", "ident", "cont", "prop", "rua",
}
_RE_FRONTEIRA = re.compile(r";|\||\s-\s|\.\s+(?=\S)|\((?!s\))|(?<!\(s)\)")
_RE_SO_CONECTIVOS = re.compile(_CONECTIVOS)


def _inicio_do_trecho(n: str, minimo: int, fim: int) -> int:
    """Posição onde começa a frase (ou segmento) que termina em ``fim``, nunca antes de ``minimo``."""
    inicio = minimo
    for m in _RE_FRONTEIRA.finditer(n, minimo, fim):
        marca = m.group(0)
        if marca.startswith("."):
            antes = re.search(r"([a-z]+)$", n[minimo:m.start()])
            if antes is not None:
                palavra = antes.group(1)
                if len(palavra) <= 2 or palavra in _ABREVIATURAS:
                    continue  # abreviatura ("aprox. 97 m²"), não fim de frase
        elif "-" in marca and _RE_SO_CONECTIVOS.fullmatch(n, m.end(), fim):
            continue  # "Construção - 200 m²": o traço liga o rótulo ao número
        inicio = m.end()
    return inicio


@dataclass
class _Candidato:
    inicio: int
    fim: int
    unidade: str            # ha | m2 | alqueire
    ha: float
    m2: float
    texto: str
    classe: str = "indef"   # terra | construida | indef
    pontos: float = 0.0
    total: bool = False     # rótulo de área construída total
    fraca: bool = False     # área útil, privativa ou comum (não é "construída" em sentido estrito)
    construcao: Optional[str] = None
    parcial: bool = False
    centiares: bool = False


def _candidatos_de_area(texto: Any) -> list[_Candidato]:
    original, n = _posicional(texto)
    achados: list[_Candidato] = []
    encontros = sorted(
        list(_RE_AREA.finditer(n)) + list(_RE_MEIO_ALQ.finditer(n)), key=lambda m: m.start()
    )
    fim_anterior = 0
    for m in encontros:
        if m.start() < fim_anterior:
            continue
        cand = _montar_candidato(original, n, m)
        if cand is None:
            continue
        _classificar_candidato(n, cand, fim_anterior)
        achados.append(cand)
        fim_anterior = cand.fim
    return achados


def area_decimal(texto: str) -> str:
    """Troca hectare, are e centiare pela forma decimal: "13,91,10 hectares" vira "13,9110 hectares"."""
    def decimal(m: re.Match[str]) -> str:
        return f"{m.group(1).lstrip('0') or '0'},{m.group(2)}{m.group(3)}"

    return _RE_AREA_HA_A_CA.sub(decimal, texto)


def _montar_candidato(original: str, n: str, m: re.Match[str]) -> Optional[_Candidato]:
    cru = m.group("num")
    fim = m.end()
    grupos = m.groupdict()
    if grupos.get("ha"):
        unidade = "ha"
    elif grupos.get("m2"):
        unidade = "m2"
    else:
        unidade = "alqueire"

    if unidade == "ha":
        trecho_unidade = original[m.start("un"):m.end("un")]
        if "\u00e1" in trecho_unidade.lower():  # "há" pode ser o verbo haver
            if not _RE_HA_ACENTUADO_OK.match(n, fim):
                return None

    valor: Optional[Decimal]
    if cru == "meio":
        valor = Decimal("0.5")
    else:
        incra = _RE_INCRA.fullmatch(cru) if unidade == "ha" else None
        if incra:
            hectares = Decimal(incra.group(1).replace(".", ""))
            valor = hectares + Decimal(incra.group(2)) / 100 + Decimal(incra.group(3)) / 10000
        else:
            valor = _interpretar_numero(cru)
    if valor is None:
        return None
    mult = grupos.get("mult")
    if mult:
        valor *= Decimal(1000) if mult == "mil" else Decimal(1_000_000)

    if unidade == "ha":
        ares = _RE_ARES.match(n, fim)
        if ares and (ares.group("ares") or ares.group(3)):
            valor += Decimal(ares.group(1)) / 100
            if ares.group(3):
                valor += Decimal(ares.group(3)) / 10000
            fim = ares.end()
        ha = float(valor)
    elif unidade == "m2":
        ha = float(valor) / 10000.0
    else:
        fator = HA_POR_ALQUEIRE_PAULISTA
        qualif = _RE_QUALIF_ALQ.match(n, fim)
        if qualif:
            palavra = qualif.group(1)
            if palavra.startswith(("mineiro", "goiano", "geometrico")):
                fator = HA_POR_ALQUEIRE_MINEIRO
            elif not palavra.startswith("paulista"):
                return None  # alqueire de outra região: medida não tratada
            fim = qualif.end()
        ha = float(valor * Decimal(str(fator)))
    if ha <= 0:
        return None
    if "$" in n[max(0, m.start("num") - 4):m.start("num")]:
        return None  # "R$ 1.200,00 m²" é preço, não área
    trecho = _RE_ESPACOS.sub(" ", original[m.start("num"):fim]).strip().rstrip(".,;")
    return _Candidato(
        inicio=m.start("num"), fim=fim, unidade=unidade, ha=round(ha, 6), m2=round(ha * 10000.0, 4),
        texto=area_decimal(trecho) if unidade == "ha" else trecho,
        centiares=unidade == "ha" and _RE_AREA_HA_A_CA.search(trecho) is not None,
    )


def _classificar_candidato(n: str, cand: _Candidato, fim_anterior: int) -> None:
    minimo = max(fim_anterior, cand.inicio - 160)
    inicio = _inicio_do_trecho(n, minimo, cand.inicio)
    esquerda = n[inicio:cand.inicio]
    direita = n[cand.fim:cand.fim + 60]

    rot_c = _RE_ROTULO_CONSTRUIDA_FIM.search(esquerda)
    rot_t = _RE_ROTULO_TERRA_FIM.search(esquerda)
    dir_c = _RE_DIREITA_CONSTRUIDA.match(direita)
    dir_t = _RE_DIREITA_TERRA.match(direita)
    so_terra = cand.unidade != "m2"  # hectare e alqueire nunca medem construção

    classe, pontos = "indef", 0.0
    if dir_c and not so_terra:
        classe = "construida"
        rotulo = dir_c.group(0)
        cand.total = "total" in rotulo or bool(re.search(r"totaliza(?:ndo)?[^.;]{0,25}$", esquerda))
        cand.fraca = bool(re.search(r"ute?is|util|privativ|comum", rotulo))
    elif rot_c and not so_terra and not (rot_t and rot_t.start("r") > rot_c.start("r")):
        classe = "construida"
        rotulo = rot_c.group("r")
        cand.total = "total" in esquerda[rot_c.start("r"):] or bool(
            re.search(r"total\s+(?:de\s+)?$", esquerda[:rot_c.start("r")])
        )
        cand.fraca = bool(re.search(r"util|privativ|comum|garage|divisao", rotulo))
    elif rot_t or dir_t:
        classe, pontos = "terra", 3.0
    else:
        classe, pontos = _por_substantivo(esquerda, so_terra)

    if classe == "construida":
        antes_do_rotulo = esquerda[:rot_c.start("r")] if (rot_c and not dir_c) else esquerda
        subst = _substantivo_ligado(antes_do_rotulo)
        if subst and subst[0] == "c" and subst[2] == "ligado":
            cand.construcao = subst[1]
    if so_terra and classe != "terra":
        classe, pontos = "terra", max(pontos, 0.5)
    if classe == "terra":
        if _RE_DIREITA_PARCIAL.match(direita) or _RE_ESQUERDA_PARCIAL.search(esquerda):
            cand.parcial = True
            pontos = min(pontos, 0.4)
        elif _RE_ESQUERDA_MAIOR.search(esquerda[-70:]):
            cand.parcial = True
            pontos = min(pontos, 0.6)
    cand.classe, cand.pontos = classe, pontos


def _substantivo_ligado(esquerda: str) -> Optional[tuple[str, str, str]]:
    """Substantivo a que o número se refere: ``(grupo, palavra, modo)`` ou ``None``.

    ``grupo`` é "c" (construção), "tf" (terreno, lote) ou "tr" (sítio, gleba, imóvel).
    ``modo`` é "ligado" quando o número vem preso ao substantivo ("casa com 180 m²") e
    "cabeca" quando o número é um item solto da frase e vale o primeiro substantivo dela.
    """
    ocorrencias = list(_RE_SUBST.finditer(esquerda))
    if not ocorrencias:
        return None

    def grupo(m: re.Match[str]) -> str:
        return "c" if m.group("c") else ("tf" if m.group("tf") else "tr")

    ultimo = ocorrencias[-1]
    resto = esquerda[ultimo.end():]
    item_solto = re.search(r"(?:^|[\s,])e\s+(?:(?:com|c/|de|a|o|area|cerca|aproximadamente)\s+)*$", resto)
    if not item_solto:
        return grupo(ultimo), ultimo.group(0), "ligado"
    primeiro = ocorrencias[0]
    return grupo(primeiro), primeiro.group(0), "cabeca"


def _por_substantivo(esquerda: str, so_terra: bool) -> tuple[str, float]:
    rot_area = _RE_ROTULO_AREA_FIM.search(esquerda)
    verbo = _RE_VERBO_FIM.search(esquerda)
    base = esquerda[:rot_area.start("r")] if rot_area else esquerda
    subst = _substantivo_ligado(base)
    if subst and subst[0] == "c" and not so_terra:
        if rot_area and subst[2] == "cabeca":
            return "terra", 2.0  # "casa, piscina e área de 5.000 m²"
        return "construida", 0.0
    if rot_area:
        return "terra", 3.0 if subst and subst[0] == "tf" and subst[2] == "ligado" else 2.0
    if subst and subst[0] != "c":
        if subst[2] == "ligado":
            if subst[1].startswith(("fracao", "parte ideal", "quinhao")):
                return "terra", 3.5
            return "terra", 3.0 if subst[0] == "tf" else 1.5
        return "terra", 1.0
    if verbo:
        return "terra", 3.0 if verbo.group("v").startswith("totaliza") else 2.0
    if re.search(r"(?:\bcom|\bc/)\s*(?:(?:a|o|cerca\s+de|aproximadamente)\s+)*$", esquerda):
        return "terra", 1.0
    return "indef", 0.0


def _dentro_da_faixa(ha: float) -> bool:
    return AREA_MIN_HA <= ha <= AREA_MAX_HA


def parse_area(texto: Any) -> Optional[AreaLida]:
    """Lê a área de TERRA (em hectares) de um título ou descrição.

    Entende hectares, m², alqueires (paulista por padrão; mineiro ou goiano quando dito) e a
    notação do INCRA "12.34.56 ha" (hectares, ares e centiares). Havendo várias áreas, fica
    com a que o texto apresenta como área do terreno e ignora áreas construídas. Se a mesma
    área vier em alqueires e em hectares, vale a de hectares. Fora de 0,005 a 200.000 ha
    devolve ``None``.
    """
    if texto is None:
        return None
    todos = _candidatos_de_area(texto)
    terras = [c for c in todos if c.classe != "construida" and _dentro_da_faixa(c.ha)]
    if not terras:
        return None
    melhor = min(terras, key=lambda c: (-c.pontos, c.inicio))
    if melhor.unidade != "ha":
        melhor = _preferir_hectares(texto, melhor, terras)
    return AreaLida(ha=round(melhor.ha, 4), texto=melhor.texto, unidade=melhor.unidade,
                    centiares=melhor.centiares)


def _preferir_hectares(texto: Any, melhor: _Candidato, terras: list[_Candidato]) -> _Candidato:
    """Troca a leitura em alqueires (ou m²) pela mesma área escrita em hectares, se existir."""
    _, n = _posicional(texto)
    em_ha = [c for c in terras if c.unidade == "ha" and c is not melhor]
    if not em_ha:
        return melhor
    referencias = [melhor.ha]
    if melhor.unidade == "alqueire":
        referencias.append(melhor.ha * HA_POR_ALQUEIRE_MINEIRO / HA_POR_ALQUEIRE_PAULISTA)
    coerentes = [c for c in em_ha if any(abs(c.ha - r) <= 0.06 * r for r in referencias)]
    if coerentes:
        return min(coerentes, key=lambda c: abs(c.inicio - melhor.inicio))
    if melhor.unidade == "alqueire":
        for c in em_ha:  # "4 alqueires, mais 4.079 m², ou 10,08,79 ha"
            if c.parcial or not 0 < c.inicio - melhor.fim <= 70:
                continue
            if _RE_EQUIVALENCIA_FIM.search(n[melhor.fim:c.inicio]) and c.ha >= melhor.ha * 0.5:
                return c
        for c in em_ha:  # "24,20 ha (10 alqueires)"
            if c.parcial or not 0 < melhor.inicio - c.fim <= 40:
                continue
            if _RE_EQUIVALENCIA_FIM.search(n[c.fim:melhor.inicio]):
                return c
    return melhor


def parse_area_construida(texto: Any) -> Optional[float]:
    """Área construída em m², ou ``None`` se o texto não informar.

    Com várias medidas: vale a rotulada como total; se cada medida pertence a uma construção
    diferente ("casa com 250 m², galpão com 400 m²") e não há total, soma; nos demais casos,
    a maior.
    """
    if texto is None:
        return None
    construidas = [
        c for c in _candidatos_de_area(texto)
        if c.classe == "construida" and c.unidade == "m2" and 1.0 <= c.m2 <= 1_000_000.0
    ]
    fortes = [c for c in construidas if not c.fraca]
    escolhidas = fortes or construidas
    if not escolhidas:
        return None
    totais = [c for c in escolhidas if c.total]
    if totais:
        return round(totais[0].m2, 2)
    if len(escolhidas) == 1:
        return round(escolhidas[0].m2, 2)
    if all(c.construcao for c in escolhidas):
        vistos: set[tuple[str, float]] = set()
        soma = 0.0
        for c in escolhidas:
            chave = (c.construcao or "", c.m2)
            if chave in vistos:
                continue
            vistos.add(chave)
            soma += c.m2
        return round(soma, 2)
    return round(max(c.m2 for c in escolhidas), 2)


# --------------------------------------------------------------------------- #
# Datas e horas
# --------------------------------------------------------------------------- #

_MESES = {
    "janeiro": 1, "jan": 1, "fevereiro": 2, "fev": 2, "marco": 3, "mar": 3, "abril": 4, "abr": 4,
    "maio": 5, "mai": 5, "junho": 6, "jun": 6, "julho": 7, "jul": 7, "agosto": 8, "ago": 8,
    "setembro": 9, "set": 9, "outubro": 10, "out": 10, "novembro": 11, "nov": 11,
    "dezembro": 12, "dez": 12,
}
_ALT_MESES = "|".join(sorted(_MESES, key=len, reverse=True))
_RE_DATA_ISO = re.compile(
    r"(?<![\d-])(?P<a>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})"
    r"(?:(?:t|\s+)(?P<h>\d{1,2}):(?P<mi>\d{2})(?::(?P<s>\d{2})(?:[.,]\d+)?)?"
    r"\s*(?P<tz>z\b|[+-]\d{2}(?::?\d{2})?)?)?(?![\d])"
)
_RE_DATA_NUM = re.compile(
    r"(?<![\d/.])(?<!\d-)(?P<d>\d{1,2})(?P<sep>[/.-])(?P<m>\d{1,2})(?P=sep)(?P<a>\d{4}|\d{2})"
    r"(?!\d)(?!\s*(?:has?|hectares?)\b)"
)
_RE_DATA_AMD = re.compile(r"(?<![\d/])(?P<a>\d{4})/(?P<m>\d{1,2})/(?P<d>\d{1,2})(?![\d/])")
_RE_DATA_EXTENSO = re.compile(
    rf"(?<![\d/.,-])(?P<d>\d{{1,2}})\s?\u00ba?\s*(?:de\s+|/|-|\s)\s*(?P<mes>{_ALT_MESES})\b\.?"
    r"\s*(?:(?:de\s+|,\s*|\s)\s*(?P<a>\d{4})|[/-]\s*(?P<a2>\d{4}|\d{2}))(?!\d)"
)
_RE_LOGRADOURO_ANTES = re.compile(r"\b(?:rua|r\.|avenida|av\.?|praca|travessa|alameda|largo|viela)\s+$")
_HORA = (
    r"(?P<h>\d{1,2})\s*"
    r"(?::\s*(?P<m1>\d{2})(?::(?P<s>\d{2}))?"
    r"|h(?P<m2>\d{2})(?!\d)"
    r"|h(?:oras?|rs?|s)?\b(?:\s*(?:e\s+)?(?P<m3>\d{1,2})\s*min(?:utos?)?\b)?)"
)
_DIA_DA_SEMANA = r"(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?"
_RE_HORA_DEPOIS = re.compile(
    rf"\s*(?:[,(-]?\s*{_DIA_DA_SEMANA}\s*[,)]?\s*)?[,;|]?\s*-?\s*\(?\s*"
    r"(?:(?:a\s+partir\s+d?as?|com\s+inicio\s+as?|ate\s+as?|as|a|,|hora(?:rio)?\s*:?|inicio\s*:?)\s+)?" + _HORA
)
_RE_HORA_ANTES = re.compile(
    _HORA + r"\s*(?:min(?:utos?)?\b|m\b|h(?:oras?|s)?\b)?\s*,?\s*(?:do\s+dia|no\s+dia|de|em|dia|-)?\s*$"
)


def _ano(texto: str) -> int:
    ano = int(texto)
    return 2000 + ano if len(texto) == 2 else ano


def _hora_valida(m: re.Match[str]) -> Optional[tuple[int, int, int]]:
    hora = int(m.group("h"))
    minuto = int(m.group("m1") or m.group("m2") or m.group("m3") or 0)
    segundo = int(m.group("s") or 0)
    if hora > 23 or minuto > 59 or segundo > 59:
        return None
    return hora, minuto, segundo


def _fuso(tz: Optional[str]) -> timezone:
    if not tz:
        return BRT
    if tz == "z":
        return timezone.utc
    sinal = -1 if tz[0] == "-" else 1
    digitos = tz[1:].replace(":", "")
    horas, minutos = int(digitos[:2]), int(digitos[2:4] or 0)
    if horas > 14 or minutos not in (0, 15, 30, 45):
        return BRT  # não é deslocamento de fuso (ex.: faixa "14:00-16:00")
    return timezone(sinal * timedelta(hours=horas, minutes=minutos))


def parse_data_hora(texto: Any) -> Optional[datetime]:
    """Lê data e hora de leilão e devolve ``datetime`` no fuso de Brasília.

    Entende "15/01/2027 14:00", "15/01/2027 às 14h30", "15.01.2027", "15/jan/2027 10h",
    "15 de janeiro de 2027, às 14:30 horas" e ISO 8601 (com "Z" ou deslocamento, convertido).
    Data sem hora recebe 23:59 (convenção do projeto para hora não informada). Data ou hora
    inválida devolve ``None``. Ano com dois dígitos é 20xx. Nunca troca dia por mês.
    """
    if texto is None or isinstance(texto, bool):
        return None
    if isinstance(texto, datetime):
        dt = texto if texto.tzinfo else texto.replace(tzinfo=BRT)
        return dt.astimezone(BRT)
    if isinstance(texto, date):
        return datetime(texto.year, texto.month, texto.day, 23, 59, tzinfo=BRT)
    _, n = _posicional(texto)
    encontros: list[tuple[int, str, re.Match[str]]] = []
    for tipo, padrao in (
        ("iso", _RE_DATA_ISO), ("num", _RE_DATA_NUM), ("amd", _RE_DATA_AMD), ("ext", _RE_DATA_EXTENSO),
    ):
        encontros.extend((m.start(), tipo, m) for m in padrao.finditer(n))
    encontros.sort(key=lambda e: e[0])
    ocupado_ate = -1
    for inicio, tipo, m in encontros:
        if inicio < ocupado_ate:
            continue
        ocupado_ate = m.end()
        lido = _montar_data(n, tipo, m)
        if lido is _NAO_E_DATA:
            continue
        if lido is _DATA_INVALIDA:
            return None
        return lido  # type: ignore[return-value]
    return None


_NAO_E_DATA = object()     # o trecho só parece data (mês 34, nome de rua "13 de Maio")
_DATA_INVALIDA = object()  # é uma data, mas não existe (31/02) ou tem hora impossível


def _montar_data(n: str, tipo: str, m: re.Match[str]) -> Any:
    if tipo == "ext":
        if _RE_LOGRADOURO_ANTES.search(n[max(0, m.start() - 14):m.start()]):
            return _NAO_E_DATA
        ano = _ano(m.group("a") or m.group("a2"))
        mes = _MESES[m.group("mes")]
    else:
        ano = _ano(m.group("a"))
        mes = int(m.group("m"))
    dia = int(m.group("d"))
    if not (1 <= mes <= 12 and 1 <= dia <= 31 and 1900 <= ano <= 2100):
        return _NAO_E_DATA
    try:
        base = date(ano, mes, dia)
    except ValueError:
        return _DATA_INVALIDA

    fuso = BRT
    hms: Optional[tuple[int, int, int]] = None
    tem_hora = False
    if tipo == "iso" and m.group("h") is not None:
        tem_hora = True
        hora, minuto, segundo = int(m.group("h")), int(m.group("mi")), int(m.group("s") or 0)
        hms = (hora, minuto, segundo) if hora <= 23 and minuto <= 59 and segundo <= 59 else None
        fuso = _fuso(m.group("tz"))
    else:
        depois = _RE_HORA_DEPOIS.match(n, m.end())
        if depois:
            tem_hora = True
            hms = _hora_valida(depois)
        else:
            antes = _RE_HORA_ANTES.search(n[max(0, m.start() - 40):m.start()])
            if antes:
                tem_hora = True
                hms = _hora_valida(antes)
    if tem_hora and hms is None:
        return _DATA_INVALIDA
    if hms is None:
        hms = (23, 59, 0)
    dt = datetime(base.year, base.month, base.day, hms[0], hms[1], hms[2], tzinfo=fuso)
    return dt.astimezone(BRT)


# --------------------------------------------------------------------------- #
# Processo (numeração única do CNJ)
# --------------------------------------------------------------------------- #

_CNJ_FLEX = r"(\d{7})\s?[-.]?\s?(\d{2})\s?\.?\s?(\d{4})\s?\.?\s?(\d)\s?\.?\s?(\d{2})\s?\.?\s?(\d{4})"
_RE_CNJ_INTEIRO = re.compile(r"\s*" + _CNJ_FLEX + r"\s*")
_RE_CNJ_FLEX = re.compile(r"(?<!\d)" + _CNJ_FLEX + r"(?!\d)")
_RE_CNJ_PONTUADO = re.compile(r"(?<![\d.-])(\d{7})-(\d{2})\.(\d{4})\.(\d)\.(\d{2})\.(\d{4})(?!\d)")
_RE_CNJ_CURTO = re.compile(r"(?<![\d.-])(\d{1,6})-(\d{2})\.(\d{4})\.(\d)\.(\d{2})\.(\d{4})(?!\d)")


def _digito_cnj_confere(n: str, dd: str, aaaa: str, j: str, tr: str, oooo: str) -> bool:
    return int(n + aaaa + j + tr + oooo + dd) % 97 == 1


def cnj_valido(numero: Any) -> bool:
    """Confere os dígitos verificadores de um número de processo (módulo 97, base 10).

    Aceita o número com ou sem pontuação. Com N = sequencial, DD = dígitos, A = ano,
    J = segmento, TR = tribunal e O = origem, é válido quando
    ``int(N + A + J + TR + O + DD) % 97 == 1`` (Resolução CNJ 65/2008).
    """
    if numero is None:
        return False
    _, n = _posicional(numero)
    m = _RE_CNJ_INTEIRO.fullmatch(n)
    return bool(m) and _digito_cnj_confere(*m.groups())


def _formatar_cnj(grupos: Iterable[str]) -> str:
    n, dd, aaaa, j, tr, oooo = grupos
    return f"{n}-{dd}.{aaaa}.{j}.{tr}.{oooo}"


def extrair_processo(texto: Any) -> Optional[str]:
    """Primeiro número de processo VÁLIDO do texto, no formato NNNNNNN-DD.AAAA.J.TR.OOOO.

    Se nenhum confere os dígitos mas algum está escrito com a pontuação completa, devolve
    esse (alguns sites trazem erro de digitação). Sem nada parecido, ``None``.
    """
    if not texto:
        return None
    _, n = _posicional(texto)
    for m in _RE_CNJ_FLEX.finditer(n):
        if _digito_cnj_confere(*m.groups()):
            return _formatar_cnj(m.groups())
    for m in _RE_CNJ_CURTO.finditer(n):  # sequencial escrito sem os zeros à esquerda
        grupos = (m.group(1).zfill(7),) + m.groups()[1:]
        if _digito_cnj_confere(*grupos):
            return _formatar_cnj(grupos)
    m = _RE_CNJ_PONTUADO.search(n)
    return _formatar_cnj(m.groups()) if m else None


# --------------------------------------------------------------------------- #
# Matrícula e cartório
# --------------------------------------------------------------------------- #

_NUM_MATRICULA = r"\d{1,3}(?:\.\d{3})+|\d+"
_NUMERO_ABREV = r"(?:numeros?|num\.?|nrs?\.?|n\s?\u00bas?\.?|n\.\s?\u00ba?s?\.?|n\s?os?\b\.?|n\.)"
_LIGA_MATRICULA = (
    rf"(?:\s|:|-|=|\#|\(s\)|\bimobiliaria\b|\bdo\s+imovel\b|\bde\b|\bsob\b|\bo\b|\bos\b|\ba\b|\bas\b|{_NUMERO_ABREV})*"
)
_RE_MATRICULA = re.compile(
    rf"\b(?P<chave>matriculad[oa]s?|matriculas?|matrs?\.|mats?\.)(?P<liga>{_LIGA_MATRICULA})"
    rf"(?P<n1>{_NUM_MATRICULA})(?!\s?[\u00ba\u00aa%])"
)
_RE_TRANSCRICAO = re.compile(
    rf"\b(?P<chave>transcric(?:ao|oes))(?P<liga>{_LIGA_MATRICULA})(?P<n1>{_NUM_MATRICULA})(?!\s?[\u00ba\u00aa%])"
)
_RE_MAIS_NUMEROS = re.compile(
    rf"\s*(?P<sep>,|;|/|\be\b)\s*(?:{_NUMERO_ABREV}\s*)?(?P<n>{_NUM_MATRICULA})(?![\d.]*\s?[\u00ba\u00aa%])(?!\s*/\s*\d)"
)
_TIPO_CARTORIO = (
    r"(?:cartorio|oficial|oficio|servico|serventia|circunscricao|delegacia)\s+(?:d[eo]\s+)?"
    r"(?:registro\s+(?:geral\s+)?(?:de\s+)?imoveis|imobiliari[oa])"
    r"|registro\s+(?:geral\s+)?(?:de\s+)?imoveis"
    r"|c\.?\s?r\.?\s?i\b\.?|s\.?r\.?i\b\.?|o\.?r\.?i\b\.?|r\.?i\b\.?"
)
_ORDINAIS_EXTENSO = {
    "primeiro": 1, "segundo": 2, "terceiro": 3, "quarto": 4, "quinto": 5, "sexto": 6, "setimo": 7,
    "oitavo": 8, "nono": 9, "decimo": 10,
}
_ALT_ORDINAIS = "|".join(k[:-1] + "[oa]" for k in _ORDINAIS_EXTENSO)
_RE_CARTORIO = re.compile(
    rf"(?:(?<![\d.,])(?P<ord>\d{{1,2}})\s?\.?[\u00ba\u00aaoa]\.?\s*|(?P<ordx>(?:{_ALT_ORDINAIS})(?:\s+(?:{_ALT_ORDINAIS}))?)\s+)?"
    rf"(?<![a-z])(?P<tipo>{_TIPO_CARTORIO})"
)
_RE_REGISTRO_SOB_NUMERO = re.compile(
    rf"(?<![a-z])(?:{_TIPO_CARTORIO})(?:\s+(?:local|competente|desta\s+comarca|da\s+comarca))?"
    rf"(?:\s+d[eoa]\s+[^,.;()\d]{{2,40}}?)?\s*,?\s*(?:sob\s+)?(?:o\s+)?{_NUMERO_ABREV}\s*(?P<n1>{_NUM_MATRICULA})"
    r"(?!\s?[\u00ba\u00aa%])"
)
_RE_NUMERO_NO_REGISTRO = re.compile(
    rf"\s*(?:{_NUMERO_ABREV}\s*)?(?P<n1>{_NUM_MATRICULA})\s+(?:do|no|da|na|junto\s+ao|perante\s+o)\s+"
    rf"(?:\d{{1,2}}\s?\.?[\u00ba\u00aaoa]\.?\s*)?(?:{_TIPO_CARTORIO})"
)
_RE_SO_NUMERO = re.compile(rf"\s*(?:{_NUMERO_ABREV}\s*)?(?P<n1>{_NUM_MATRICULA})\s*\.?\s*")
_RE_CNM = re.compile(r"\bcnm\b[^\d]{0,12}(\d{6})\.?(\d)\.?(\d{7})-?(\d{2})(?!\d)")
_RE_CONTEXTO_LEILOEIRO = re.compile(r"jucesp|junta\s+comercial|leiloeir[oa]\s+(?:oficial|public[oa])")
_RE_CONTEXTO_IMOVEL = re.compile(
    r"imove(?:l|is)|registro\s+de|\bcri\b|\bri\b|objeto|terreno|lote|gleba|sitio|fazenda|chacara|\barea\b"
)
_PARADAS_CIDADE = {
    "sob", "matricula", "matriculas", "matriculado", "matriculada", "livro", "ficha", "folha", "folhas",
    "fls", "conforme", "com", "sendo", "onde", "em", "no", "na", "nos", "nas", "ao", "aos", "que", "cuja",
    "cujo", "estado", "comarca", "sp", "inscrito", "inscrita", "cadastrado", "cadastrada", "registrado",
    "registrada", "numero", "n", "transcricao", "av", "r", "e", "imovel", "objeto", "contribuinte", "local",
    "desta", "deste", "nesta", "neste", "cep", "titulos", "anexos", "proc", "processo", "consta",
}


def _so_digitos(numero: str) -> str:
    return numero.replace(".", "")


def _numero_plausivel(numero: str) -> bool:
    d = _so_digitos(numero)
    return 1 <= len(d) <= 7 and int(d) > 0


def _lista_de_numeros(n: str, m: re.Match[str]) -> tuple[list[str], int]:
    """Números da matrícula a partir do primeiro achado, seguindo "e", "/" e vírgulas."""
    numeros = [_so_digitos(m.group("n1"))]
    fim = m.end("n1")
    plural = bool(re.search(r"s\.?$|\(s\)|s\b", m.group("chave") + " " + m.group("liga")))
    while True:
        mais = _RE_MAIS_NUMEROS.match(n, fim)
        if not mais:
            break
        numero = mais.group("n")
        separador = mais.group("sep")
        if separador in (",", ";") and not plural:
            break
        if not plural and not ("." in numero or len(numero) >= 3):
            break
        if not _numero_plausivel(numero):
            break
        numeros.append(_so_digitos(numero))
        fim = mais.end("n")
    vistos: list[str] = []
    for numero in numeros:
        if numero not in vistos:
            vistos.append(numero)
    return vistos, fim


def _e_matricula_de_leiloeiro(n: str, m: re.Match[str]) -> bool:
    antes = n[max(0, m.start() - 70):m.start()]
    depois = n[m.end():m.end() + 30]
    if re.search(r"jucesp|junta\s+comercial", depois) or re.search(r"jucesp|junta\s+comercial", antes[-35:]):
        return True
    if _RE_CONTEXTO_LEILOEIRO.search(antes) and not _RE_CONTEXTO_IMOVEL.search(antes):
        return True
    return False


def _titulo(nome: str) -> str:
    minusculas = {"de", "do", "da", "dos", "das", "e"}
    partes = []
    for i, palavra in enumerate(nome.split()):
        baixa = palavra.lower()
        if i and baixa in minusculas:
            partes.append(baixa)
        elif baixa.startswith("d'") and len(baixa) > 2:
            partes.append("d'" + baixa[2:].capitalize())
        else:
            partes.append("-".join(p.capitalize() for p in palavra.split("-")))
    return " ".join(partes)


def _cidade_do_cartorio(original: str, n: str, pos: int) -> Optional[str]:
    """Nome da cidade que segue a menção ao cartório, a partir de ``pos`` no texto."""
    resto_n = n[pos:pos + 110]
    intro = re.match(
        r"(?:\s*(?:,\s*)?(?:e\s+anexos|(?:de\s+)?titulos\s+e\s+documentos(?:\s+e\s+civil\s+d[ea]s?\s+pessoas?\s+juridicas?)?"
        r"|e\s+civil\s+d[ea]s?\s+pessoas?\s+juridicas?))*"
        r"\s*(?:(?:d[eoa]s?|desta|na|no|em)\s+(?:comarca|cidade|municipio|circunscricao)(?:\s+e\s+(?:comarca|municipio))?\s+(?:d[eoa]s?\s+)?"
        r"|d[eoa]s?\s+|em\s+|\s*[-/:]\s*|\s+)",
        resto_n,
    )
    if not intro:
        return None
    inicio = pos + intro.end()
    cauda_n = n[inicio:inicio + 70]
    if re.match(r"(?:local|desta\s+comarca|desta\s+cidade|competente)\b", cauda_n):
        return "local"
    if re.match(r"capital\b", cauda_n):
        return "da Capital"
    palavras = list(re.finditer(r"[a-z]+(?:'[a-z]+)?(?:-[a-z]+)*", cauda_n))
    if not palavras:
        return None
    limite = 0
    for i, p in enumerate(palavras[:7]):
        if i:
            entre = cauda_n[palavras[i - 1].end():p.start()]
            if not re.fullmatch(r"[\s'.-]*", entre):
                break
            # ponto só une palavras depois de abreviatura ("S. José"); senão é fim de frase
            if "." in entre and palavras[i - 1].group(0) not in ("s", "sto", "sta", "n", "pres", "dr", "cel"):
                break
        limite = i + 1
    palavras = palavras[:limite]
    try:
        from . import municipios
    except ImportError:  # pragma: no cover - o pacote sempre traz o módulo
        municipios = None  # type: ignore[assignment]
    if municipios is not None:
        for qtd in range(len(palavras), 0, -1):
            trecho = original[inicio + palavras[0].start():inicio + palavras[qtd - 1].end()]
            achado = municipios.achar(trecho)
            if achado:
                return "de " + achado["nome"]
    aceitas: list[re.Match[str]] = []
    for p in palavras:
        palavra_n = p.group(0)
        palavra_o = original[inicio + p.start():inicio + p.end()]
        if palavra_n in ("de", "do", "da", "dos", "das") and aceitas:
            aceitas.append(p)
            continue
        if palavra_n in _PARADAS_CIDADE or not palavra_o[:1].isupper():
            break
        aceitas.append(p)
    while aceitas and aceitas[-1].group(0) in ("de", "do", "da", "dos", "das"):
        aceitas.pop()
    if not aceitas:
        return None
    nome = original[inicio + aceitas[0].start():inicio + aceitas[-1].end()]
    return "de " + (_titulo(nome) if nome.isupper() else nome)


def _ordinal_do_cartorio(m: re.Match[str]) -> Optional[int]:
    if m.group("ord"):
        return int(m.group("ord"))
    extenso = m.group("ordx")
    if not extenso:
        return None
    total = 0
    for palavra in extenso.split():
        total += _ORDINAIS_EXTENSO.get(palavra[:-1] + "o", 0)
    return total or None


def _cartorios(original: str, n: str) -> list[tuple[int, str]]:
    achados: list[tuple[int, str]] = []
    for m in _RE_CARTORIO.finditer(n):
        tipo = m.group("tipo")
        sigla_curta = re.fullmatch(r"r\.?i\b\.?", tipo) is not None
        ordinal = _ordinal_do_cartorio(m)
        cidade = _cidade_do_cartorio(original, n, m.end())
        if cidade is None:
            # "CRI sob nº 40.204 de Avaré/SP": a cidade vem depois do número
            depois = re.match(
                rf"(?:\s+local)?\s*,?\s*(?:sob\s+)?(?:o\s+)?{_NUMERO_ABREV}\s*(?:{_NUM_MATRICULA})(?=\s+d[eoa]\s)", n[m.end():m.end() + 40]
            )
            if depois:
                cidade = _cidade_do_cartorio(original, n, m.end() + depois.end())
        if sigla_curta:
            trecho = original[m.start("tipo"):m.end("tipo")]
            if not trecho.replace(".", "").strip().isupper() or (ordinal is None and cidade is None):
                continue
        if cidade is None and ordinal is None:
            continue
        prefixo = f"{ordinal}\u00ba RI" if ordinal else "RI"
        achados.append((m.start(), f"{prefixo} {cidade}" if cidade else prefixo))
    return achados


def extrair_matricula(texto: Any) -> tuple[Optional[str], Optional[str]]:
    """Devolve ``(numero, cartorio)`` da matrícula citada no texto.

    O número vem sem ponto de milhar; várias matrículas vêm separadas por vírgula
    ("1234, 1235"); transcrição vem como "transcrição 4567". O cartório vem em forma
    curta: "1º RI de Atibaia", "RI de Bragança Paulista", "RI local". Matrícula de
    leiloeiro na Junta Comercial é ignorada.
    """
    if not texto:
        return None, None
    original, n = _posicional(texto)
    numero: Optional[str] = None
    posicao: Optional[int] = None

    for m in _RE_MATRICULA.finditer(n):
        if _e_matricula_de_leiloeiro(n, m) or not _numero_plausivel(m.group("n1")):
            continue
        numeros, _ = _lista_de_numeros(n, m)
        numero, posicao = ", ".join(numeros), m.start()
        break
    if numero is None:
        for padrao in (_RE_REGISTRO_SOB_NUMERO,):
            m = padrao.search(n)
            if m and _numero_plausivel(m.group("n1")):
                numero, posicao = _so_digitos(m.group("n1")), m.start()
    if numero is None:
        m = _RE_NUMERO_NO_REGISTRO.match(n) or _RE_SO_NUMERO.fullmatch(n)
        if m and _numero_plausivel(m.group("n1")):
            numero, posicao = _so_digitos(m.group("n1")), m.start("n1")
    if numero is None:
        m = _RE_CNM.search(n)
        if m and m.group(2) == "2" and int(m.group(3)) > 0:  # livro 2: registro geral
            numero, posicao = str(int(m.group(3))), m.start()
    if numero is None:
        m = _RE_TRANSCRICAO.search(n)
        if m and _numero_plausivel(m.group("n1")):
            numeros, _ = _lista_de_numeros(n, m)
            numero, posicao = "transcri\u00e7\u00e3o " + ", ".join(numeros), m.start()

    cartorio: Optional[str] = None
    cartorios = _cartorios(original, n)
    if cartorios:
        if posicao is None:
            cartorio = cartorios[0][1]
        else:
            # o cartório vem quase sempre logo depois do número; em empate, o que vem depois
            cartorio = min(
                cartorios, key=lambda c: (abs(c[0] - posicao) if c[0] >= posicao else abs(c[0] - posicao) * 1.5)
            )[1]
    return numero, cartorio


# --------------------------------------------------------------------------- #
# Códigos rurais: CAR, CCIR (INCRA) e CIB/NIRF
# --------------------------------------------------------------------------- #

_RE_CAR = re.compile(
    r"(?<![a-z0-9])(?P<uf>[a-z]{2})\s?-\s?(?P<ibge>\d{7})\s?-\s?(?P<hex>(?:[0-9a-f]{4}[\s.]?){7}[0-9a-f]{4})(?![0-9a-z])"
)


def extrair_car(texto: Any) -> Optional[str]:
    """Código do CAR no formato "SP-3504107-" + 32 hexadecimais (maiúsculo, sem pontos)."""
    if not texto:
        return None
    _, n = _posicional(texto)
    for m in _RE_CAR.finditer(n):
        uf = m.group("uf").upper()
        if uf not in UFS:
            continue
        hexa = re.sub(r"[\s.]", "", m.group("hex")).upper()
        if len(hexa) == 32:
            return f"{uf}-{m.group('ibge')}-{hexa}"
    return None


_RE_CHAVE_CCIR = re.compile(r"\b(?:incra|ccir|sncr|codigo\s+do\s+imovel(?:\s+rural)?)\b")
_RE_NUM_CCIR = re.compile(
    r"(?<![\d.,/-])(\d{3})\.?(\d{3})\.?(\d{3})\.?(\d{3})(?:\s?[-/]\s?|\.)?(\d)(?![\d])(?![.,/-]\d)"
)


def _distancia(a: tuple[int, int], b: tuple[int, int]) -> int:
    if a[1] <= b[0]:
        return b[0] - a[1]
    if b[1] <= a[0]:
        return a[0] - b[1]
    return 0


def extrair_ccir(texto: Any) -> Optional[str]:
    """Código do imóvel rural no INCRA (13 dígitos), como "000.000.000.000-0".

    Só vale quando aparece a até uns 60 caracteres de "INCRA", "CCIR" ou "código do imóvel".
    """
    if not texto:
        return None
    _, n = _posicional(texto)
    chaves = [m.span() for m in _RE_CHAVE_CCIR.finditer(n)]
    if not chaves:
        return None
    melhor: Optional[tuple[int, int, re.Match[str]]] = None
    for m in _RE_NUM_CCIR.finditer(n):
        dist = min(_distancia(m.span(), c) for c in chaves)
        if dist > 60:
            continue
        if melhor is None or (dist, m.start()) < (melhor[0], melhor[1]):
            melhor = (dist, m.start(), m)
    if melhor is None:
        return None
    a, b, c, d, dv = melhor[2].groups()
    return f"{a}.{b}.{c}.{d}-{dv}"


_RE_CHAVE_CIB = re.compile(r"\b(?:nirf|cib|itr|cafir|receita\s+federal)\b")
_RE_NUM_CIB = re.compile(
    r"(?<![\w.,/-])(?:"
    r"(?P<f1>[0-9a-z]\.[0-9a-z]{3}\.[0-9a-z]{3}-[0-9a-z])"
    r"|(?P<f2>[0-9a-z]{7}-[0-9a-z])"
    r"|(?P<f3>[0-9a-z]{8})"
    r")(?![\w])(?![.,/-]\w)"
)


def _parece_data_compacta(digitos: str) -> bool:
    for formato in ("%d%m%Y", "%Y%m%d"):
        try:
            lido = datetime.strptime(digitos, formato)
        except ValueError:
            continue
        if 1950 <= lido.year <= 2100:
            return True
    return False


def extrair_cib(texto: Any) -> Optional[str]:
    """CIB ou NIRF (8 caracteres; NIRF clássico "0.000.000-0"), como está escrito no texto.

    Só vale quando aparece a até uns 60 caracteres de "NIRF", "CIB", "ITR" ou
    "Receita Federal".
    """
    if not texto:
        return None
    original, n = _posicional(texto)
    chaves = [m.span() for m in _RE_CHAVE_CIB.finditer(n)]
    if not chaves:
        return None
    melhor: Optional[tuple[float, int, re.Match[str]]] = None
    for m in _RE_NUM_CIB.finditer(n):
        bruto = original[m.start():m.end()]
        nucleo = re.sub(r"[.-]", "", bruto)
        digitos = sum(ch.isdigit() for ch in nucleo)
        if nucleo.isdigit():
            if m.group("f3") and _parece_data_compacta(nucleo):
                continue
        else:
            # CIB alfanumérico: maiúsculo, com pelo menos dois dígitos
            if nucleo != nucleo.upper() or digitos < 2:
                continue
        if n[max(0, m.start() - 4):m.start()].rstrip().endswith("$"):
            continue
        melhor_dist: Optional[float] = None
        for c in chaves:
            dist = float(_distancia(m.span(), c))
            if dist > 60:
                continue
            if m.start() < c[0]:
                dist += 30.5  # o código costuma vir depois da palavra-chave
            if melhor_dist is None or dist < melhor_dist:
                melhor_dist = dist
        if melhor_dist is None:
            continue
        if melhor is None or (melhor_dist, m.start()) < (melhor[0], melhor[1]):
            melhor = (melhor_dist, m.start(), m)
    if melhor is None:
        return None
    return original[melhor[2].start():melhor[2].end()].strip()


# --------------------------------------------------------------------------- #
# Ocupação
# --------------------------------------------------------------------------- #

_BEM = r"(?:imove(?:l|is)|bem|bens|casa|terreno|lote|sitio|chacara|fazenda|area|apartamento|gleba|propriedade|predio|unidade)"
_BENS = (r"(?:imove(?:l|is)|bem|bens|casas?|terrenos?|lotes?|sitios?|chacaras?|fazendas?|areas?|apartamentos?|glebas?|"
         r"propriedades?|predios?|unidades?)")
_ESTAR = r"(?:(?:se\s+)?(?:esta|estao|encontra(?:-se)?|encontram(?:-se)?|acha(?:-se)?|consta(?:\s+como)?|permanece|segue|foi|e)\s+)"
# depois do "não" e do "nenhum", o passado também nega; "estava ocupado", sozinho, continua com o peso menor
_ESTAR_NEGADO = (r"(?:(?:se\s+)?(?:esta(?:o|vam?)?|esteve|estiveram|encontra(?:m|vam?)?(?:-se)?|acha(?:m|vam?)?(?:-se)?|constam?(?:\s+como)?|"
                 r"permanecem?|seguem?|foi|foram|e|sao|eram?|vem\s+sendo)\s+)")
_HOJE = r"(?:(?:mais|atualmente|hoje|no\s+momento)\s+)?"
_QUEM_PAGA = r"(?:arrematante|comprador(?:a)?|adquirente|licitante|proponente)"
_TOMADO = r"(?:invadid|habitad|locad|alugad|arrendad)[oa]s?"
# "não está locado, arrendado nem ocupado"; em "não está locado, ocupado por posseiros", a vírgula fecha a negação
_NEM_OCUPADO = (rf"(?:(?:(?:{_TOMADO}\s*,?\s*(?:(?:nem|ou)\s+)?)*{_TOMADO}\s*,?\s+(?:nem|ou)\s+)?ocupad[oa]s?\b|"
                rf"(?:{_TOMADO}\s*,\s*)+ocupad[oa]s?\b(?=\s*,?\s+(?:nem|ou)\b))")
_NAO = rf"\b(?:nao|nunca|jamais)\s+{_ESTAR_NEGADO}?{_HOJE}"
# "nenhum dos lotes penhorados está ..."; em "nenhum lote possui licença e ocupado está o lote 2", o verbo é outro
_OUTRO_VERBO = (r"(?:possu(?:i|em|ia|iam)|tem|tinham?|teve|tiveram|ha|havia|houve|receb\w+|apresent\w+|disp(?:oe|unha)m?|inclu(?:i|em)|abrang\w+|"
                r"contam?|contem|pod(?:em?|era|erao|ia)|dev(?:em?|era|erao|eria)|sofr(?:e|em|eu)|serao?|interessa(?:m|ram)?|\w{3,}(?:ou|aram|eram|iram))")
_NENHUM_BEM = (rf"\bnenhum[a]?\s+(?:(?:d[oa]s|dess[ea]s|dest[ea]s)\s+(?:\w+\s+){{0,2}}?)?(?:{_BENS}|deles|delas)\s+"
               rf"(?:(?!(?:e|que|mas|pois|por|porque|foi|foram|o|os|as|{_OUTRO_VERBO})\b)(?:\w+|\d[\d.]*\d)\s+){{0,6}}?")
_NENHUM = rf"{_NENHUM_BEM}{_ESTAR_NEGADO}?{_HOJE}"
_GENTE = r"(?:ocupantes?|morador(?:es)?|invasor(?:es)?|posseiros?)"
_CONSTATAR = r"(?:constat|verific|apur|certific|identific|observ|localiz|encontr|registr)"
# "há", "constatou-se", "foi constatada", "é objeto de": o que afirma (ou, com o "não", nega) a ocupação
_HA_OCUPACAO = (rf"(?:ha|havia|houve|existem?|existiam?|ocorreu|possui|tem|com|c/|constam?|sofr(?:e|eu)(?:\s+com)?|"
                rf"(?:objeto|alvo|vitima)\s+de|{_CONSTATAR}(?:a|am|ou|aram)(?:-se)?|{_CONSTATAR}ad[oa]s?)")
_ARTIGO = r"(?:(?:a|as|uma?|algum|alguma|qualquer|quaisquer|nenhuma|nenhum)\s+)?"
_PRESENCA = r"(?:(?:presenca|existencia|ocorrencia)\s+de\s+)?"
# "dois posseiros", "a presença de uma família de posseiros": quantos são só importa quando se afirma
_QUANTOS = (r"(?:(?:cerca\s+de|aproximadamente|pelo\s+menos|mais\s+de)\s+)?(?:(?:a|as|uma?|alg(?:um|uma|uns|umas)|vari[oa]s|divers[oa]s|muit[oa]s|(?<!com )outr[oa]s?|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|"
            r"dez|\d{1,3}|qualquer|quaisquer)\s+)?")
_PRESENCA_DE_QUANTOS = rf"{_QUANTOS}(?:(?:presenca|existencia|ocorrencia)\s+de\s+{_QUANTOS})?(?:(?:familias?|grupos?|dezenas?)\s+de\s+)?"
_QUEM_OCUPA = (r"(?:terceir[oa]s?|posseir[oa]s?|invasor(?:es)?|famili(?:as?|ares)|sem[\s-]terras?|integrantes|moradores|"
               r"executad[oa]s?|arrendatari[oa]s?|inquilin[oa]s?|locatari[oa]s?|caseir[oa]s?|herdeir[oa]s?|pessoas)\b")
_POR_ALGUEM = rf"\s+(?:\w+\s+){{0,3}}?(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_QUEM_OCUPA}"
# "não está ocupado por terceiros, mas pelo executado" e "nenhum está ocupado, exceto o lote 3" não negam tudo; "salvo engano" e
# "exceto animais" não ressalvam ninguém, e a ressalva de outra oração só conta se falar de alguém ou de um bem
_RESSALVA = (r"\b(?:exceto|salvo|excecao(?:\s+d[eoa]s?)?|excetuad[oa]s?|a\s+nao\s+ser|senao|alem\s+d[eoa]s?|"
             r"(?:mas\s+(?:sim\s+)?|e\s+sim\s+)(?=(?:por|pel[oa]s?)\b))")
_RESSALVA_VAZIA = (r"\s*(?:(?:por|pel[oa]s?|[oa]s?|em|de|d[oa]s?|n[oa]s?)\s+)?(?:(?:melhor|eventua\w+|as|os|expressa|algu\w+|uns|umas|pouc[oa]s|divers[oa]s|vari[oa]s)\s+)?(?:de\s+)?"
                   r"(?:engano|erro|juizo|cabecas?\b|informac|disposic|prova\b|provas\b|determinac|previs|estipul|ordem|decis|acordo|casos?\b|hipotese|"
                   r"condomin|tribut|impost|despes|debit|taxa|iptu|itr\b|comissao|custas|anima(?:l|is)\b|gado|semovent|moveis|mobilia|utensili|pertences|entulh|"
                   r"objeto|maquin|conta\b|cautel|precauc|seguranca|forca\b|lei\b|motivo|raz(?:ao|oes)\b)")
_SEM_RESSALVA = (r"(?!\s+(?:apenas|somente|so|exclusivamente|unicamente)\b)"
                 rf"(?![^.;,]{{0,60}},?[^.;,\w]*(?:com\s+)?{_RESSALVA}(?!{_RESSALVA_VAZIA}))"
                 rf"(?![^.;]{{0,120}}?{_RESSALVA}\s*(?![oa]s\s+d)(?:\w+\s+){{0,3}}?(?:{_QUEM_OCUPA}|(?:{_GENTE}|{_BENS}|proprietari[oa]s?|devedor(?:a|es)?|sede)\b))"
                 # "não há posseiros, mas o imóvel está ocupado pelo executado"
                 r"(?![^.;]{0,120}?\b(?:mas|porem|contudo|entretanto|todavia)\s+(?:(?!(?:nao|sem|nem|nenhuma?|vizinh\w*|lindeir\w*)\b)[\w-]+\s+){0,8}?"
                 rf"(?:(?:ocupad[oa]s?|ocupacao|{_GENTE})\b|(?:arrendad|alugad|locad|invadid|habitad)[oa]s?\s+(?:por|pel[oa]s?|para|aos?|a)\b))")
# "nenhum ocupante foi encontrado no imóvel" nega; "nenhum ocupante se identificou ao oficial" supõe que há ocupantes
_NINGUEM_LA = (r"(?=(?:\s+(?:irregular(?:es)?|ilega(?:l|is)|clandestin[oa]s?|indevid[oa]s?|atua(?:l|is)|penhorad[oa]s?|avaliand[oa]s?|"
               r"(?:de|em|por|[nd][oa]s?|pel[oa]s?)\s+\w+)){0,4}\s*(?:[.;,:)]|$|\b(?:conforme|segundo|consoante|ha|havia|houve|existem?|existia|resid\w+|mora|habita|permanec\w+)\b|"
               rf"(?:se\s+(?!identific){_CONSTATAR}ou|(?:foi|foram|restou)\s+(?:{_CONSTATAR}ad|vist|avistad)[oa]s?)\b"
               r"(?!\s+(?:pel[oa]\s+(?:nome|documento|cpf)|como|com|nominal\w*|para|em\s+casa)\b)))")
_NAO_HA = rf"(?:sem|nao\s+(?:se\s+)?(?:(?:foi|foram)\s+)?{_HA_OCUPACAO}|inexist\w+|livres?\s+de)"
# a matrícula não diz quem está no imóvel
_NA_MATRICULA = r"(?:n[oa]|junto\s+[ao]o?)\s+(?:(?:propri|referid|respectiv|dit)[oa]\s+|certidao\s+d[ae]\s+)?(?:matricula|transcricao|registro|cartorio)\b"
_REGISTRADA = r"(?:registrad|averbad|anotad|inscrit|lancad)[oa]s?\b"
# estado "a confirmar": a frase supõe gente no imóvel ou fala de ocupação que pode ter acabado, sem afirmar. Só o motor de
# análise usa; para o anúncio, é como não dizer nada
# resposta que não responde: "Imóvel ocupado: não informado", "O imóvel está ocupado? Prejudicado."
_EM_BRANCO = (r"(?:nao\s+(?:informad\w+|consta\w*|verificad\w+|identificad\w+|apurad\w+|se\s+sabe|foi\s+possivel|ha\s+informac\w+|disponivel|declarad\w+|"
              r"se\s+aplica)|sem\s+informac\w+|nada\s+consta|n/\s?[acid]\b|a\s+(?:verificar|confirmar|apurar|definir)\b|verificar\b|consultar\b|"
              r"desconhecid\w+|ignorad\w+|prejudicad\w+)")

# "Imóvel ocupado: não" responde o campo; "não informado" e "não há ..." não respondem
CAMPO_NEGADO = (r"nao\b(?!\s+(?:se|ha|foi|e|esta|estao|houve|obstante|informad\w+|consta\w*|verificad\w+|identificad\w+|apurad\w+|disponivel|"
                r"declarad\w+|\w+[ai]ve(?:l|is))\b)")
_CAIXA_VAZIA, _CAIXA_MARCADA = r"[(\[]\s*[)\]]", r"[(\[]\s*x\s*[)\]]"

_REGRAS_OCUPACAO: tuple[tuple[str, Optional[str], int], ...] = (
    # formulações que não afirmam nada
    (r"\b(?:des)?ocupad[oa]s?\s*(?:(?:ou|e/ou)\s*nao|/\s*nao(?=\s*(?:$|[^\w\s]|(?:esta\s+)?(?:des)?ocupad))|(?:ou|/|e/ou)\s*(?:des)?ocupad[oa]s?)\b", None, 0),
    # o campo em branco ("Imóvel ocupado: não informado"), o título seguido de hipótese ("IMÓVEL OCUPADO: caso esteja ...") e o campo
    # respondido ("Imóvel ocupado: não")
    (rf"\b(?:(?:des)?ocupad[oa]s?|ocupacao|ocupantes?)\s*:\s*(?:{_EM_BRANCO}|caso\b|se\b|na\s+hipotese\b|em\s+caso\b|quando\b|havendo\b|eventual\w*|estando\b)",
     None, 0),
    (rf"\b(?:ocupad[oa]s?|ocupacao|ocupantes?)\s*:\s*{CAMPO_NEGADO}", "desocupado", 3),
    (rf"\bdesocupad[oa]s?\s*:\s*{CAMPO_NEGADO}", "ocupado", 3),
    # formulário de marcar: "Imóvel ocupado: ( ) sim (x) não", "( ) ocupado (x) desocupado"
    (rf"\b(?:des)?ocupad[oa]s?\s*[:?]?\s*(?:{_CAIXA_VAZIA}\s*sim\s*{_CAIXA_VAZIA}|{_CAIXA_MARCADA}\s*sim\s*{_CAIXA_MARCADA})\s*nao\b", None, 0),
    (rf"\bocupad[oa]s?\s*[:?]?\s*{_CAIXA_MARCADA}\s*sim\s*{_CAIXA_VAZIA}\s*nao\b", "ocupado", 3),
    (rf"\bocupad[oa]s?\s*[:?]?\s*{_CAIXA_VAZIA}\s*sim\s*{_CAIXA_MARCADA}\s*nao\b", "desocupado", 3),
    (rf"\bdesocupad[oa]s?\s*[:?]?\s*{_CAIXA_MARCADA}\s*sim\s*{_CAIXA_VAZIA}\s*nao\b", "desocupado", 3),
    (rf"\bdesocupad[oa]s?\s*[:?]?\s*{_CAIXA_VAZIA}\s*sim\s*{_CAIXA_MARCADA}\s*nao\b", "ocupado", 3),
    (rf"{_CAIXA_VAZIA}\s*(?:des)?ocupad[oa]s?\b", None, 0),
    # "ocupação" que não é a do imóvel por alguém: a do solo, a taxa, a profissão
    (rf"\bocupacao\s+(?:agricola|agropecuaria|pecuaria|rural|urbana|economica|predominante(?:mente)?|antropica|populacional)\b"
     rf"(?!\s+(?:por|pel[oa]s?)\b|{_POR_ALGUEM}|\s+(?:irregular|ilegal|clandestina|indevida)\b)|"
     r"\b(?:taxas?|indices?|coeficientes?)\s+(?:mensa(?:l|is)\s+)?de\s+ocupacao\b|\bocupacao\s+(?:do\s+solo|profissional)\b|"
     r"\binvas(?:ao|oes)\s+(?:de|d[oa]s?|por)\s+(?:especies|plantas|ervas|mato|capim|braquiaria|gado|animais|pragas|domicilio|privacidade)\b|"
     r"\binvas(?:ao|oes)\s+(?:parcial\s+)?d[eoa]s?\s+(?:ruas?|avenida|estradas?|rodovia|vias?|viela|calcadas?|passeio|recuos?|servidao|logradouros?|"
     r"faixas?\s+(?:de\s+(?:dominio|rolamento)|non\s+aedificandi|nao\s+edificave(?:l|is)))\b|"
     r"\bsem\s+ocupacao\s+(?:definida|fixa|remunerada|licita|comercial|industrial)\b", None, 0),
    (rf"\bocupacao\s+(?:(?:(?!nao\b)\w+\s+)?(?:maxima|minima|media|permitida|admitida|prevista|projetada)\b|(?:\w+\s+)?de\s+(?:ate\s+)?\d+(?:[.,]\d+)?\s*(?:%|por\s+cento)|"
     rf"de\s+(?:baixa|media|alta)\s+densidade\b)(?!\s+(?:por|pel[oa]s?)\b|{_POR_ALGUEM})", None, 0),
    # "não há notícia de ocupação" e "não foi verificada a ocupação" não dizem como o imóvel está
    (r"\b(?:nao\s+(?:ha|constam?|existem?)|sem|inexist\w+)\s+(?:qualquer\s+|quaisquer\s+)?(?:noticias?|informac(?:ao|oes)|registros?|averbac(?:ao|oes)|"
     r"indicios?|sinais|relatos?|dados)\s+(?:de|sobre|quanto\s+a|acerca\s+d[ae])\s+"
     rf"(?!as?\s+ocupac\w+\s+(?:\w+\s+){{0,3}}?(?:por|pel[oa]s?)\b){_ARTIGO}{_PRESENCA}(?:ocupac(?:ao|oes)|invas(?:ao|oes)|{_GENTE})\b",
     None, 0),
    (r"\bnao\s+(?:se\s+)?(?:foi\s+)?(?:verific|apur|identific|inform|certific|const)(?:ou|ad[oa]|a)\s+a\s+ocupacao\b", None, 0),
    (rf"\b{_NAO_HA},?\s+{_NA_MATRICULA}(?:\s+(?:n\S{{0,2}}\s*)?\d[\d.]*)?,?\s+{_ARTIGO}{_PRESENCA}(?:ocupac(?:ao|oes)|invas(?:ao|oes)|{_GENTE})\b", None, 0),
    (rf"\b(?:{_NAO_HA}\s+{_ARTIGO}|nenhuma\s+)ocupac(?:ao|oes)(?:\s+(?:por|de|pel[oa]s?)\s+\w+)?\s+(?:(?:\w+\s+)?{_REGISTRADA}|{_NA_MATRICULA})", None, 0),
    (r"\bnenhuma\s+ocupac(?:ao|oes)\s+(?:\w+\s+){0,3}?(?:sera|podera|devera|pode|deve|e\s+(?:permitid|admitid|tolerad)[oa])\b", None, 0),
    # negar a invasão ou a locação não diz que o imóvel está vazio
    (rf"\b(?:{_NAO_HA}|nenhuma)\s+{_ARTIGO}{_PRESENCA}invas(?:ao|oes)\b", None, 0),
    # "não fomos recebidos por nenhum morador" não diz que não há
    (r"\bnao\s+(?:fomos|fui|foi|foram)\s+(?:\w+\s+)?(?:recebid|atendid)[oa]s?\s+por\s+(?:nenhum|qualquer|algum|alguem)\w*(?:\s+\w+)?", None, 0),
    # negar a benfeitoria ocupada também não
    (rf"{_NENHUM_BEM}(?:possu(?:i|em|ia|iam)|tem|apresent\w+|conta\s+com)\s+(?:(?!(?:e|que|mas|pois|porque)\b)\w+\s+){{1,4}}?ocupad[oa]s?\b", None, 0),
    # "não há ocupantes com título" e "nenhum lote ocupado por posseiros foi vendido" supõem que há
    (rf"\b{_NAO_HA}\s+{_ARTIGO}{_PRESENCA}(?:(?:outr[oa]s?|mais)\s+{_GENTE}\b|(?:{_GENTE}|ocupac(?:ao|oes))\s+(?:\w+\s+)?"
     r"(?:com\s+(?:\w+\s+)?(?:titulo|contrato|documento|autorizacao|registro)|regular(?:es)?\b|regularizad|autorizad|legitim|cadastrad|habilitad|titulad))",
     "a confirmar", 1),
    (rf"(?!\bnenhuma?\b[^.;,]{{0,120}}?\b(?:esta(?:o|vam?)?|encontra\w*|acha\w*)(?:-se)?\s+(?:\w+\s+){{0,3}}?ocupad){_NENHUM_BEM}(?:e\s+)?ocupad[oa]s?\b(?=[^.;,]{{0,100}}?\b(?:foi|foram|{_OUTRO_VERBO})\s+(?!{_CONSTATAR}))", "a confirmar", 1),
    # negações
    (rf"(?:{_NAO}|{_NENHUM}){_NEM_OCUPADO}{_SEM_RESSALVA}", "desocupado", 3),
    (rf"(?:{_NAO}|{_NENHUM}){_TOMADO}\b", None, 0),
    (rf"{_NAO}(?:na|em|sob\s+a)\s+posse\s+(?:direta\s+)?de\s+terceiros?\b(?!\s*,?\s+(?:mas|e\s+sim)\b)", None, 0),
    (rf"(?:{_NAO}(?:(?:totalmente|completamente|inteiramente)\s+)?|{_NENHUM}|\bnem\s+tod[oa]s\s+[oa]s\s+(?:\w+\s+){{1,3}}?{_ESTAR_NEGADO})"
     r"desocupad[oa]s?\b", "ocupado", 3),
    (rf"\b{_NAO_HA}(?:,?\s+n[oa]\s+\w+,?)?\s+{_ARTIGO}{_PRESENCA}(?:{_GENTE}|ocupac(?:ao|oes))\b{_SEM_RESSALVA}", "desocupado", 3),
    (rf"\bnenhuma?\s+(?:{_GENTE}|ocupac(?:ao|oes))\b{_NINGUEM_LA}{_SEM_RESSALVA}", "desocupado", 3),
    (rf"\bnenhuma?\s+(?:d[oa]s\s+)?(?:{_GENTE}|ocupac(?:ao|oes))\b(?:(?<!morador)|(?!\s+d[oa]\s+(?:local|regiao|bairro|cidade|vizinhanca)\b))",
     "a confirmar", 1),
    # "não há arrendamento, benfeitoria ou ocupação"; "não há contrato de arrendamento ou ocupação" fala só do contrato
    (r"\b(?:sem|nao\s+(?:ha|existem?|possui|tem)|inexist\w+)\s+"
     r"(?:(?:(?!(?:com|ha|mas|que|esta|estao|possui|tem|existem?)\b)\w+,?\s+){1,8}?nem|"
     r"(?:(?!(?:com|ha|mas|que|esta|estao|possui|tem|existem?|contratos?|registros?|averbac\w+|titulos?|documentos?|autorizac\w+|clausulas?|"
     r"previs\w+|ac(?:ao|oes)|processos?)\b)\w+,?\s+){1,8}?ou)\s+"
     rf"{_ARTIGO}(?:{_GENTE}|ocupacao)\b(?!\s+(?:\w+\s+)?{_REGISTRADA}){_SEM_RESSALVA}", "desocupado", 3),
    (rf"\b{_CONSTATAR}(?:ou(?:-se)?|ad[oa])\s+(?:a\s+)?(?:(?:ausencia|inexistencia)\s+de\s+(?:{_GENTE}|ocupacao)|desocupacao)\b",
     "desocupado", 3),
    # desocupado
    (rf"\b{_BEM}\s+{_ESTAR}?(?:atualmente\s+)?(?:livre\s+e\s+)?desocupad[oa]s?\b", "desocupado", 3),
    (r"\blivres?\s+(?:e\s+desembaracad[oa]s?\s+)?de\s+pessoas\s+e\s+(?:de\s+)?coisas\b", "desocupado", 3),
    (rf"\b{_BEM}\s+{_ESTAR}?(?:atualmente\s+)?(?:vag[oa]s?|vazi[oa]s?|desabitad[oa]s?)\b", "desocupado", 3),
    (r"\b(?:situacao|ocupacao|status|estado\s+de\s+ocupacao)\s*:?\s*desocupad[oa]\b", "desocupado", 3),
    (r"\bdesocupad[oa]s?\b", "desocupado", 2),
    (r"\b(?:desabitad[oa]s?|posse\s+livre)\b", "desocupado", 2),
    # ocupado
    (rf"\b{_BEM}\s+{_ESTAR}?(?:atualmente\s+)?ocupad[oa]s?\b", "ocupado", 3),
    (r"\bocupad[oa]s?\s+(?:pel[oa]s?|por)\b", "ocupado", 3),
    (r"\b(?:situacao|ocupacao|status|estado\s+de\s+ocupacao)\s*:?\s*ocupad[oa]\b", "ocupado", 3),
    (r"\bpod(?:e|em|era|erao|eria|eriam)\s+(?:\w+\s+)?(?:estar|encontrar(?:-se)?)\s+(?:na|em|sob\s+a)\s+posse\s+(?:direta\s+)?de\s+terceiros?\b", None, 0),
    (r"\b(?:na|em|sob\s+a)\s+posse\s+(?:direta\s+)?de\s+terceiros?\b", "ocupado", 3),
    (rf"\b{_HA_OCUPACAO}\s+{_PRESENCA_DE_QUANTOS}(?:{_GENTE}|ocupac(?:ao|oes)|invas(?:ao|oes))\b", "ocupado", 3),
    (r"\bocupacao\s+(?:irregular|por\s+terceiros?|indevida)\b", "ocupado", 3),
    (rf"\b(?:ocupac(?:ao|oes)|invas(?:ao|oes)){_POR_ALGUEM}", "ocupado", 3),
    # "a ocupação do imóvel é exercida por terceiros": o particípio afasta o "por" da palavra
    (rf"\b(?:ocupac(?:ao|oes)|invas(?:ao|oes))\s+(?:(?!(?:nao|nunca|jamais|nem|sera|seria|podera|deve\w*|caso|se)\b)\w+\s+){{0,5}}?"
     rf"(?:exercid|mantid|feit|realizad|promovid|praticad)[oa]s?\s+(?:\w+mente\s+)?(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_QUEM_OCUPA}", "ocupado", 3),
    (r"\b(?:ocupac(?:ao|oes)|invas(?:ao|oes))\s+d[eao]s?\s+(?:terceiros?|posseiros?|invasor(?:es)?|familias|sem[\s-]terras?)\b",
     "ocupado", 3),
    # "situação: executado revel" é do processo
    (rf"\bocupacao\s*:\s*{_QUEM_OCUPA}|\bsituacao\s*:\s*(?:posseir[oa]s?|invasor(?:es)?|inquilin[oa]s?|caseir[oa]s?)\b", "ocupado", 3),
    (r"\bocupad[oa]s?\b", "ocupado", 2),
    (rf"\b{_TOMADO}\b", "ocupado", 2),
    (rf"\bdesocupacao\b[^.;]{{0,80}}?\b(?:por\s+conta|a\s+cargo|responsabilidade|expensas|onus)\b[^.;]{{0,30}}?\b{_QUEM_PAGA}\b",
     "ocupado", 1),
    (rf"\b(?:a\s+cargo|por\s+conta|responsabilidade)\s+d[oa]\s+{_QUEM_PAGA}\b[^.;]{{0,120}}?\bdesocupacao\b", "ocupado", 1),
)
_REGRAS_OCUPACAO_COMPILADAS = tuple((re.compile(p), estado, forca) for p, estado, forca in _REGRAS_OCUPACAO)
# o "-se" de "encontra-se" e de "constatou-se" e o "se" de "se encontra ocupado" não são o da condição
_RE_CONDICIONAL = re.compile(
    r"\b(?:caso|quando(?!\s+d[aeo]\s+(?:\w+\s+)?(?:vistoria|visita|diligencia|constatacao|inspecao|pericia|avaliacao)\b)|"
    r"eventual(?:mente)?|na\s+hipotese|havendo|estando|esteja|estiver|estejam|"
    r"ainda\s+que|mesmo\s+que|porventura|acaso|independentemente|seja|sejam|possivel|eventuais)\b|"
    r"(?<![-\w])se\b(?!\s+(?:tratando\b|(?:encontra|acha)(?:m|vam?)?(?![-\w])|(?:constat|verific|apur|identific)ou\b))|"
    r"\b(?:verificar|conferir|saber|apurar|inform\w+|consta|sabe)\s+se\b|"
    r"\btratando(?:-?\s?se)?\s+d[eoa]s?\b[^,;]*$"
)
# "não consta que o imóvel está ocupado" não diz como ele está; "... que o imóvel ocupado por posseiros tenha ..." diz
_RE_SEM_PROVA = re.compile(
    rf"\bnao\s+(?:se\s+|foi\s+|ficou\s+)?(?:const|comprov|{_CONSTATAR})\w*\s+que\b[^,;]*$|"
    r"\b(?:nao\s+(?:ha|existem?)|sem|inexist\w+)\s+(?:\w+\s+)?(?:noticias?|informac\w+|provas?|indicios?|registros?)\s+de\s+que\b[^,;]*$"
)
# "constatada a ocupação do imóvel, a desocupação caberá ao arrematante" é condição, como "estando o imóvel ocupado, ..."; com
# "constatado que", data, oficial ou o desfecho no passado, é fato
RE_CONSTATADA_COMO_CONDICAO = re.compile(
    rf"(?:^|(?<=[.;:]))\s*(?:{_CONSTATAR}(?:ad[oa]s?(?!(?:\s+(?:pel[oa]|n[oa]|em|por)\s+[^,.;]{{1,60}}?)?\s+que\b)|ando(?:-se)?)|existindo|ocorrendo)\b"
    r"(?![^,.;]*(?:\d/\d|\bem\s+(?:\w+\s+(?:de\s+)?){0,3}(?:19|20)\d\d\b|\bpel[oa]\s+(?:\w+\s+)?(?:oficial|perit[oa]|avaliador)|"
    r"\bna\s+(?:vistoria|diligencia|visita)\b))"
    r"(?=[^,.;]*\b(?:ocupa|invas|invad|posseir)[^,.;]*,\s+(?:(?:a|as|o|os|sua)\s+)?"
    rf"(?:desocupac|imiss|providenc|despes|cust|caber|sera|devera|ficara|correra|{_QUEM_PAGA})"
    r"(?![^,.;]*\b(?:foi|foram|ficou|ficaram|restou|restaram|(?:esta|estao)\s+(?:em\b|send|suspens|pendent))))"
)
# "o acesso é bom, estando o imóvel ocupado pelo executado" afirma; "Estando o imóvel ocupado, ..." é condição
_RE_ESTANDO_AFIRMADO = re.compile(
    r"(?<=[a-z0-9)], )(?<!\be, )estando(?=\s+[^,;:.]{0,60}?\bocupad[oa]s?\s+(?:\w+\s+){0,2}?(?:por|pel[oa]s?)\b)")
# quem só manda conferir, fala do que pode haver, proíbe a ocupação ou diz que não responde por ela não a afirma
_RE_OCUPACAO_A_CONFERIR = re.compile(
    rf"\b(?:{_CONSTATAR}ar|conferir|averiguar|pode(?:ra|rao|m)?\s+(?:haver|existir|ocorrer)|riscos?\s+de|(?:ausencia|inexistencia)\s+de|"
    r"nao\s+(?:se\s+)?(?:respond\w+|responsabiliz\w+|e\s+responsavel|sao\s+responsaveis)\s+(?:por|pel[oa]s?)|proibid[oa]s?|proibe\w*|vedad[oa]s?|"
    r"(?<!conseguiu )(?<!conseguiram )(?<!logrou )(?:impedir|evitar|coibir|prevenir)|(?:seguro|protecao|prevencao)\s+contra)\s+"
    rf"{_ARTIGO}{_PRESENCA}$|\b(?:qualquer|quaisquer)\s+{_PRESENCA}$")
# "o executado tem ocupação de lavrador" é a profissão; "imóvel com ocupação de agricultor", não
_RE_PROFISSAO = re.compile(
    rf"\s+de\s+(?!{_QUEM_OCUPA}|(?:{_GENTE}|parceir[oa]|meeir[oa]|comodatari[oa]|usufrutuari[oa]|proprietari[oa]|possuidora?|companheir[oa]|"
    r"devedora?|parente|gente)\b)(?:\w+(?:[dts]ora?|eir[oa]|ista|ari[oa]|ante|ente|logo)|medic[oa]|advogad[oa]|aposentad[oa]|domestica|"
    r"autonom[oa]|militar)\b")
_RE_BEM_COM = re.compile(rf"\b{_BENS}(?:\s+\w+){{0,2}}?\s+(?:com|tem|possui|(?:objeto|alvo)\s+de)\s+(?:a|uma)?\s*$")
_RE_SE_HOUVER = re.compile(r"[^.;:]{0,60}?\b(?:se|caso)\s+(?:houver|haja|existir|exista|existentes?|for\s+o\s+caso)\s*(?:[.,;)]|$)")
# "a invasão do imóvel por terceiros não é motivo para desistência" é cláusula, mas pode falar de invasão que houve
_RE_CLAUSULA_DEPOIS = re.compile(
    r"[^.;,]{0,80}?\bnao\s+(?:(?:e|sera|constitui\w*|configura\w*)\s+(?:\w+\s+)?(?:motivo|causa|justificativa|fundamento|razao|vicio|evicao)|"
    r"(?:enseja|implica|gera|autoriza|exime|isenta|desobriga|acarreta|dara)\w*|da\s+direito)\b")
# "houve invasão por posseiros, já retirados"
_RE_OCUPACAO_RESOLVIDA = re.compile(
    r"(?![^.;]*\b(?:volt(?:ou|aram)|retorn|novamente|reocup|reinvad|continua|permanece|parte|parcial|algu|dever|determin))"
    rf"(?![^.;]*\b(?:e|mas|enquanto)\s+[oa]s?\s+{_BENS}\b[^.;]*\b(?:ja|sido)\b)"
    r"[^.;]{0,120}?\b(?:ja|posteriormente|depois|sido)\s+(?:(?!(?:de|nao|as?|sendo|ser\w*)\b)\w+\s+){0,2}?(?:retirad|removid|desocupad|despejad|"
    rf"expuls|sanad|resolvid|encerrad|cessad|saiu|sairam|deixaram)\w*\b(?!\s+(?:[oa]s?\s+)?{_BENS}\b)")


def _ocupacao_resolvida(depois: str) -> bool:
    """"... por posseiros, já retirados"; em "... e não há notícia de que tenham sido retirados", não se resolveu."""
    m = _RE_OCUPACAO_RESOLVIDA.match(depois)
    return bool(m) and not re.search(r"\b(?:nao|nunca|jamais|nem|sem|nenhum\w*|ninguem)\b[^,;]*$", m.group(0))


# -- de quem é a ocupação: do imóvel, do vizinho, do bairro ou do uso do solo --
_LUGAR = r"(?:regiao|entorno|vizinhanca|arredores|bairro|redondezas?|circunvizinhanca|municipio|cidade)\b"
_AO_LADO = r"(?:vizinh[oa]s?|lindeir[oa]s?|limitrofes?|confinantes?|confrontantes?)\b"
_DO_LEILAO = r"(?:avalia[dn]|penhorad|leiload|arrematad|periciad|vistoriad)"
# "imóvel vizinho ao parque" pode ser o próprio; "imóvel sem vizinhos" também
_RE_BEM_AO_LADO = re.compile(
    rf"\b{_BENS}\s+(?:(?!(?:e|sao|esta|estao|fica|ficam|com|sem|em|tem|possui|entre|para|por|pel[oa]s?)\b)\w+\s+)?{_AO_LADO}"
    rf"(?!\s+(?:a|ao|aos|as|da|do|de|com)\s+(?!(?:{_BENS}\s+)?{_DO_LEILAO}|lado\b|norte\b|sul\b|leste\b|oeste\b|direita\b|esquerda\b|"
    r"montante\b|jusante\b|fundos?\b))")
_RE_VIZINHO_DE = re.compile(
    rf"\b(?:{_AO_LADO}\s+(?:a|ao|de|do|da|com)|(?:confront\w+|divisas?|limita(?:-se)?)\s+com)\s+(?:(?:um|uma|o|a|outr[oa])\s+)?{_BENS}\s*$")
_RE_LUGAR_NO_COMECO = re.compile(rf"\W*(?:n?[oa]s?\s+)?(?:tod[oa]\s+[oa]\s+)?(?P<lugar>{_LUGAR})(?P<entre>[^,;:]*)$")
_RE_VERBO_DO_LUGAR = re.compile(rf"\b(?:{_ESTAR_NEGADO}|{_HA_OCUPACAO}\b)")
_RE_LUGAR_COLADO = re.compile(rf"\b(?P<lugar>{_LUGAR})(?P<aposto>\s+\w+\s*,)?\s*$")
_RE_POR_CONSTRUCOES = re.compile(
    r"\s+(?:\w+\s+)?por\s+(?:\w+\s+)?(?:casas|chacaras|sitios|predios|residencias|industrias|condominios|propriedades)\b")
_RE_LUGAR_FEMININO = re.compile(r"regiao|vizinhanca|redondeza|circunvizinhanca|cidade")
_DO_VIZINHO = rf"(?:\s+(?!(?:pel[oa]s?|por|com|e|ao?)\b)\w+)?\s+{_AO_LADO}"
_RE_OCUPACAO_EM_OUTRO_LUGAR = re.compile(
    rf"(?P<entre>[^.;,]{{0,60}}?)\b(?P<prep>n|d)[oa]s?\s+(?:(?P<lugar>{_LUGAR})|{_BENS}{_DO_VIZINHO}|{_AO_LADO}|"
    r"faixas?\s+de\s+dominio|calcadas?\b|vias?\s+publicas?|logradouros?\b)")
# "no Bairro Tal" e "no município de Tal" são o endereço do imóvel; "no bairro" e "no bairro vizinho", não
_RE_LUGAR_COM_NOME = re.compile(
    r"(?:bairro|municipio|cidade)\s+(?:d[eoa]s?\s+)?(?!(?:vizinh|proxim|inteir|tod[oa]|tranquil|residencia|inclus|conform|segund|popul)|"
    rf"(?:e|esta|tem|ha|havia|houve|com|que|em|n[oa]s?|por|pel[oa]s?|foi|foram|sao|nao|onde|possui|existem?|sofre|rural|nobre|{_BENS})\b)\w{{2,}}")
# a frase diz que é no próprio imóvel: "posseiros no bairro e dentro do imóvel", "ocupação por posseiros da gleba penhorada"
_BEM_PROPRIO = rf"{_BENS}\b(?!{_DO_VIZINHO}|\s+(?:publica|verde|comum|central|urbana|de\s+(?:preservacao|divisa|\d\S*))s?\b)"
_RE_NO_PROPRIO_IMOVEL = re.compile(
    rf"[^.;]{{0,120}}?\b(?:(?<!nao )n[oa]s?|(?:dentro|interior|em\s+parte)\s+d[oa]s?)\s+(?:{_BEM_PROPRIO}|local\b)|"
    rf"(?:\s+(?!{_LUGAR}|{_AO_LADO}|(?:lado|margens?|proxim\w+|perto|frente|fora|divisas?|fundos|beira|acesso|entrada|faixas?|calcadas?|vias?|estradas?|"
    rf"ruas?|logradouros?)\b)\w+){{0,4}}\s+d[oa]s?\s+{_BEM_PROPRIO}")
# "posseiros, segundo informações colhidas na vizinhança", "invasores oriundos do bairro": a fonte ou a origem, e não o lugar
_RE_FONTE_OU_ORIGEM = re.compile(
    r"\b(?:conforme|segundo|consoante|acordo|base|relat\w*|inform\w*|declar\w*|depoiment\w*|oriund\w*|proveni\w*|vind[oa]s?|origin\w*)\b")
_RE_TERMO_TOMADO = re.compile(rf"\b(?:(?:des)?ocupad[oa]s?|{_TOMADO}|ocupac\w+|invas\w+|{_GENTE})\b")
_USO = (r"(?:(?:um|uma|o|a|os|as|sua|seu)\s+)?(?:pastage|pasto|lavoura|cultur|plantac|plantio|vegetac|mata\b|matas\b|mato\b|"
        r"capim|braquiaria|floresta|eucalipt|cana\b|cafe\b|citr|laranja|soja|milho|reflorest|benfeitoria|construc|edificac|capoeira|brejo|varzea|"
        r"represa|lago|acude|gramine)")
_RE_USO_DO_SOLO = re.compile(
    r"\s+(?:(?:em\s+sua\s+(?:maioria|maior\s+parte|totalidade)|\w+mente|quase\s+tod[ao])\s+)?(?:d[oa]\s+\w+\s+)?(?:por|com)\s+" + _USO)
# quem usa o solo: "cana da Usina Tal", "soja por Fulano", "edificação onde funciona a Cooperativa Tal"
_EMPRESA = r"(?:usina|cooperativa|empresa|associacao|agropecuaria|destilaria|construtora)"
RE_ONDE_ALGUEM_ESTA = re.compile(
    rf"\bonde\s+(?:residem?|moram?|vivem?|(?:funciona|opera)\s+(?:a|o|uma?)\s+(?:{_EMPRESA}|escola|igreja|comercio|loja|oficina|restaurante))\b")
_RE_USO_DE_ALGUEM = re.compile(
    rf"\b(?:{_QUEM_OCUPA}|proprietari|parceir|arrendad|sra?\b|ltda\b|eireli\b|s/a\b|(?:d|pel)[oa]s?\s+{_EMPRESA}\b)|{RE_ONDE_ALGUEM_ESTA.pattern}|"
    r"(?<!formad[oa]\s)(?<!compost[oa]\s)(?<!constituid[oa]\s)(?<!cercad[oa]\s)(?<!coberta\s)\bpor\s+"
    rf"(?!{_USO}|(?:\w+\s+)?{_USO}|(?:cento|cerca|volta|aproximad\w+|tod[oa]s?|quase|conta|forca|meio|parte|ser|serem|estar|nao|falta|ocasiao|ora|mais|"
    r"menos|outr[oa]s?|arvores|cercas?|\d\S*)\b)\w")


def volta_ao_imovel(antes_do_vizinho: str, entre: str) -> bool:
    """Depois de citar o imóvel vizinho, a frase voltou a falar do próprio?

    "O imóvel vizinho é tranquilo e o penhorado está ...", "o imóvel confronta com fazenda vizinha e foi ..." e
    "o dono do imóvel vizinho informou que há ...".
    """
    return bool(
        re.search(r"\b(?:inform|relat|declar|afirm|diss|cont|confirm|esclarec)\w*\s+que\b", entre)
        or re.search(rf"\be\s+[oa]s?\s+{_DO_LEILAO}", entre)
        or re.search(r"\be\s+(?:se\s+)?(?:foi|esta|encontra|acha|permanece|segue)\b", entre)
        and re.search(rf"\b{_BENS}\b.*\b(?:com|por|pel[oa]s?|ao?s?|n[oa]s?|(?:lado|perto|proxim[oa]|divisa)\s+d[eoa])\s+(?:(?:um|uma|o|a)\s+)?$", antes_do_vizinho))


def _sujeito_ao_lado(antes: str) -> bool:
    """O que vem antes do termo de ocupação tem por sujeito o imóvel vizinho?"""
    if _RE_VIZINHO_DE.search(antes):
        return True
    mencoes = list(_RE_BEM_AO_LADO.finditer(antes))
    if not mencoes:
        return False
    vizinho, entre = mencoes[-1], antes[mencoes[-1].end():]
    if re.search(rf"[;:]|\b{_BENS}\b|(?<!\bdo )(?<!\bda )\bavalia[dn]", entre) or "," in entre and entre.strip() != ",":
        return False
    if volta_ao_imovel(antes[:vizinho.start()], entre):
        return False
    # "o imóvel e a área vizinha estão ocupados": o sujeito são os dois
    return not (re.search(r"\b(?:estao|sao|encontram|foram)\b", entre)
                and re.search(rf"\b{_BENS}(?:\s+\w+)?\s+e\s+(?:[oa]s?\s+)?$", antes[:vizinho.start()]))


def _lugar_como_sujeito(antes: str) -> Optional[re.Match[str]]:
    """"A região é ocupada ..." e "na região há ocupação ...": a frase começa pelo bairro ou pela vizinhança."""
    m = _RE_LUGAR_NO_COMECO.match(antes)
    if not m or not _RE_VERBO_DO_LUGAR.search(m.group("entre")):
        return None  # "Bairro Tal Ocupado", de ficha sem pontuação, é o endereço seguido da situação
    if re.match(r"\W*n[oa]\s", antes) and _RE_LUGAR_COM_NOME.match(antes, m.start("lugar")):
        return None  # "no Bairro Tal foi constatada a ocupação por posseiros": também é o endereço
    # "a região é servida por asfalto e há posseiros": a segunda oração já não é da região
    if not re.match(r"\W*n[oa]\s", antes) and re.search(
            rf"\be\s+(?:ha|havia|houve|existem?|(?:foi|foram)\s+{_CONSTATAR}\w+|{_CONSTATAR}ou(?:-se)?)\b", m.group("entre")):
        return None
    # "a região do imóvel é ocupada" ainda é a região; "a região é boa e o imóvel está ocupado", não
    entre = re.sub(rf"\bd[oa]s?\s+(?:\w+\s+)?{_BENS}\b", " ", m.group("entre"))
    return None if re.search(rf"\b{_BENS}\b", entre) else m


def _do_genero(lugar: str, termo: str) -> bool:
    return bool(_RE_LUGAR_FEMININO.match(lugar)) == (termo.rstrip("s")[-1] == "a")


def lugar_ocupado(termo: str, antes: str, depois: str) -> bool:
    """"Sítio em região ocupada por famílias": o bairro ou a região, colado no termo, é que está ocupado?"""
    m = _RE_LUGAR_COLADO.search(antes)
    if not m or not _do_genero(m.group("lugar"), termo) or m.group("aposto") and not _RE_POR_CONSTRUCOES.match(depois):
        return False
    # "fazenda na região ocupada por posseiros" pode ser a fazenda
    return not re.match(rf"\s+(?:\w+\s+)?(?:pel[oa]s?\b|por\s+(?:\w+\s+)?(?!famili|pessoas|moradores){_QUEM_OCUPA})", depois)


def _ocupado_por_uso(depois: str) -> bool:
    """"Por pastagem" é o uso do solo; "por lavoura explorada por terceiros" ainda é ocupação."""
    uso = _RE_USO_DO_SOLO.match(depois)
    return bool(uso) and not _RE_USO_DE_ALGUEM.search(re.match(r"[^.;]{0,160}", depois).group(0), uso.end()) and not re.match(r"[^.;]{0,80}?\bsem\s+(?:\w+\s+)?(?:autoriza|licenca|alvara|permiss|anuencia)", depois[uso.end():]) and not obra_de_alguem(depois)


def ocupacao_de_outra_coisa(termo: str, antes: str, depois: str) -> bool:
    """A "ocupação", a "invasão" ou os "posseiros" da frase são do vizinho, da região, da faixa de domínio ou do solo?"""
    if _ocupado_por_uso(depois) or _sujeito_ao_lado(antes):
        return True
    if _RE_NO_PROPRIO_IMOVEL.match(depois):
        return False
    if _lugar_como_sujeito(antes) or _RE_POR_CONSTRUCOES.match(depois) and not re.search(_QUEM_OCUPA, depois[:80]):
        return True
    m = _RE_OCUPACAO_EM_OUTRO_LUGAR.match(depois)
    # "ocupação por chácaras na região": as chácaras são o uso, e não o imóvel do leilão
    if not m or re.search(rf"\b{_BENS}\b", _RE_POR_CONSTRUCOES.sub(" ", m.group("entre"))) or _RE_FONTE_OU_ORIGEM.search(m.group("entre")):
        return False
    if not m.group("lugar"):
        return True
    # "moradores da cidade" e "ocupação por famílias da região": de onde vem quem ocupa
    if m.group("prep") == "d" and (re.match(_GENTE, termo) or re.search(r"\b(?:por|pel[oa]s?)\b", m.group("entre"))):
        return False
    # "sítio com posseiros no bairro" e "há moradores no Bairro Tal": o bairro é o endereço
    return not re.search(rf"\b{_BENS}\b", antes) and not _RE_LUGAR_COM_NOME.match(depois, m.start("lugar"))


def _nao_e_do_imovel(termo: str, antes: str, depois: str) -> bool:
    """O termo de ocupação fala do vizinho, do bairro ou do uso do solo, e não do imóvel anunciado?"""
    if not termo.rstrip("s").endswith(("ado", "ada", "ido", "ida")):
        return ocupacao_de_outra_coisa(termo, antes, depois)
    if not termo.startswith("des") and _ocupado_por_uso(depois) or _sujeito_ao_lado(antes) or lugar_ocupado(termo, antes, depois):
        return True
    lugar = _lugar_como_sujeito(antes)
    # "ocupado pelo executado" nunca é do bairro
    return bool(lugar) and _do_genero(lugar.group("lugar"), termo) and not re.match(r"\s+(?:\w+\s+)?pel[oa]s?\b", depois)


# -- moradia e posse ditas com verbo: "o executado reside no imóvel", "posseiros ocupam a área" --
# quem pode morar no imóvel ou ocupá-lo; o arrematante e o interessado ficam de fora
_TERCEIRO = (r"(?:terceir[oa]s?|estranh[oa]s|posseir[oa]s?|invasor(?:a|es)?|ocupantes?|morador(?:a|es)?|sem[\s-]terras?|assentad[oa]s?|acampad[oa]s?|"
             r"inquilin[oa]s?|locatari[oa]s?|arrendatari[oa]s?|comodatari[oa]s?|usufrutuari[oa]s?|meeir[oa]s?|parceir[oa]s?|caseir[oa]s?|agregad[oa]s?|"
             r"(?:com)?promissari[oa]s?(?:\s+comprador(?:a|es)?)?|promitentes?[\s-]+comprador(?:a|es)?|comprador(?:a|es)?\s+(?:anterior(?:es)?|primitiv[oa]s?|"
             r"por\s+contrato|de\s+gaveta)|cessionari[oa]s?(?!\s+d[eo]s?\s+credito)|colonos?|familias?|familiares|pessoas|gente|alguem|integrantes|grupos?|comunidade|indigenas?|quilombolas?|vizinh[oa]s?|confrontantes?)")
_DO_DONO = (r"(?:(?:ex-?\s?)?(?:executad[oa]s?|devedor(?:a|es)?|requerid[oa]s?|reus?|re|(?:co-?\s?)?proprietari[oa]s?|possuidor(?:a|es)?|detentor(?:a|es)?|"
            r"vendedor(?:a|es)?|fiduciantes?|mutuari[oa]s?|don[oa]s?|titular(?:es)?|condomin[oa]s?|depositari[oa]s?|exequentes?|autor(?:a|es)?|credor(?:a|es)?|"
            r"espos[oa]|marido|mulher|conjuges?|companheir[oa]|genitor(?:a|es)?|pais?|mae|filh[oa]s?|irma[os]?s?|net[oa]s?|avos?|ti[oa]s?|primos?|"
            r"sobrinh[oa]s?|genro|nora|sogr[oa]s?|enteados?|cunhad[oa]s?|parentes?|herdeir[oa]s?|viuv[oa]|casal)|funcionari[oa]s?|empregad[oa]s?|"
            r"trabalhador(?:a|es)?|lavrador(?:a|es)?|agricultor(?:a|es)?|zelador(?:a|es)?|vigias?|vigilantes?|senhor(?:a|es)?|sra?|srs|homem|homens|mulheres|"
            r"idos[oa]s?|criancas?)")
_GENTE_DE_FORA = r"(?:arrematantes?|adquirentes?|comprador(?:a|es)?(?!\s+(?:anterior|primitiv|por\s+contrato|de\s+gaveta))|licitantes?|proponentes?|interessad[oa]s?|visitantes?|voce|leiloeir[oa]s?|perit[oa]s?)"
_PARENTE = (r"(?:pais?|mae|filh[oa]s?|irma[os]?s?|avos?|sogr[oa]s?|genro|nora|parentes?|amig[oa]s?|companheir[oa]|patr(?:ao|oa)|empregador\w*|terceir[oa]s?|"
            r"vizinh[oa]s?|confrontantes?)")
_CASA = (r"(?:casas?|sede|ediculas?|residencias?|moradias?|construc(?:ao|oes)|edificac(?:ao|oes)|benfeitorias?|barrac(?:ao|oes|os?)|galp(?:ao|oes)|ranchos?|"
         r"comodos?|alojamentos?)")
_BEM_OU_CASA = rf"(?:{_BENS}|{_CASA})"
# o que ocupa espaço sem ser gente ("a reserva legal ocupa ...")
_COISA = (rf"(?:{_BEM_OU_CASA}|reservas?|app|pastage(?:m|ns)|pastos?|pomar(?:es)?|lavouras?|culturas?|plantac(?:ao|oes)|plantios?|vegetac(?:ao|oes)|florestas?|"
          r"matas?|mato|capim|braquiaria|eucaliptos?|cana(?:vial|viais)?|cafe(?:zal|zais)?|citros|laranja(?:l|is)?|soja|milho|horta|reflorestamento|capoeira|"
          r"brejo|varzea|represas?|barrage(?:m|ns)|reservatorios?|tanques?|lagos?|lagoas?|acudes?|rios?|corregos?|nascentes?|estradas?|ruas?|rodovia|"
          r"servid(?:ao|oes)|faixas?|redes?|linhas?|torres?|piscinas?|curra(?:l|is)|jardi(?:m|ns)|projeto|loteamento|condominio|equipamentos?|maquin\w+|"
          r"moveis|anima(?:l|is)|gado)")
_RE_SUJEITO = re.compile(rf"\b(?:(?P<fora>{_GENTE_DE_FORA})|(?P<dono>{_DO_DONO})|(?P<terceiro>{_TERCEIRO})|(?P<empresa>{_EMPRESA}|igreja|movimento)|"
                         rf"(?P<coisa>{_COISA}))\b")
# "do executado", "pelos posseiros", "no imóvel" são complemento; em "um dos executados" e "grupo de posseiros", é o sujeito
_RE_COMPLEMENTO = re.compile(
    r"(?<!\bum )(?<!\buma )(?<!\bdois )(?<!\bduas )(?<!\btres )(?<!\bparte )(?<!\bmaioria )(?<!\bdezenas )(?<!\balguns )(?<!\balgumas )(?<!\bcerca )(?<!\bmais )"
    r"\b(?:d[eoa]s?|n[oa]s?|em|pel[oa]s?|por|aos?|com|para|contra|sobre|entre|segundo|conforme|consoante|junto)\s+"
    r"(?:(?:um|uma|os?|as?|seus?|suas?|tres|\d+)\s+)?(?:(?:atua(?:l|is)|propri[oa]s?|referid[oa]s?|mesm[oa]s?|supost[oa]s?|antig[oa]s?|senhor|sr)\s+)?$")
_QUANTA_GENTE = (r"(?:(?:apenas|somente|tambem|atualmente|hoje|so)\s+)?(?:(?:cerca\s+de|aproximadamente|pelo\s+menos|ao\s+menos|mais\s+de)\s+)?"
                 r"(?:(?:os?|as?|uma?|uns|umas|alg(?:um|uma|uns|umas)|vari[oa]s|divers[oa]s|muit[oa]s|outr[oa]s?|dois|duas|tres|quatro|cinco|seis|sete|oito|"
                 r"nove|dez|doze|vinte|\d{1,3}|seus?|suas?|ess[ea]s?|est[ea]s?)\s+){0,2}(?:(?:atua(?:l|is)|propri[oa]s?|referid[oa]s?|supost[oa]s?|"
                 r"antig[oa]s?)\s+)?")
_RE_GENTE_A_SEGUIR = re.compile(
    rf"\s*,?\s*{_QUANTA_GENTE}(?:(?P<fora>{_GENTE_DE_FORA})|(?P<dono>{_DO_DONO})|(?P<terceiro>{_TERCEIRO})|(?P<empresa>{_EMPRESA}|igreja|movimento))\b")
_RE_NAO_E_GENTE = re.compile(
    r"\b(?:anima(?:l|is)|gado|aves?|peixes?|especies?|fauna|bois|vacas|bovinos|cavalos|macacos?|abelhas|controversia|questao|problemas?|interesse|valor|"
    r"roedores|passaros|insetos|importancia|diferenca|dificuldade|riscos?|divergencia|ponto|razao|motivo|fundamento|merito|vantagem|potencial|atrativo|diferencial)\b")

# o lugar: o imóvel do leilão ou uma construção dele
_REFERIDO_BEM = (r"(?:(?:referid|presente|mesm|propri|dit|citad|mencionad|respectiv|aludid|supracitad|antig|pequen|unic|principa|simple|primeir|"
                 r"segund)\w*\s+)?")
_RE_NO_LUGAR = re.compile(
    rf"\b(?:(?:n[oa]s?|nest[ea]s?|ness[ea]s?|naquel[ea]s?|(?:dentro|interior|parte|fundos|{_CASA}(?:\s+existentes?)?)\s+[dn][oa]s?|"
    rf"em\s+(?:(?:uma?|outr[oa]|duas|dois|tres|algu(?:mas|ns)|cada\s+uma?)\s+d[oa]s|amb[oa]s\s+[oa]s))\s+{_REFERIDO_BEM}"
    rf"(?P<bem>{_BEM_OU_CASA}|loca(?:l|is)|terras|lugar(?!\s+d)|endereco\s+d[oa]\s+(?:imovel|bem|propriedade))|"
    r"(?P<pronome>nel[ea]s?|ali|la|aqui|onde|em\s+que|n[oa]s?\s+qua(?:l|is)|"
    r"na\s+(?:primeir|segund|terceir|quart|outr)a(?=\s+(?:delas\s+)?(?:resid|mora|vive|habita))))\b")
# "no imóvel vizinho", "no lote ao lado", "na casa de sua mãe", "na sede da comarca", "na área central", "no local indicado na inicial"
_RE_OUTRO_BEM = re.compile(
    rf"\w+(?:{_DO_VIZINHO}|\s+(?:(?:ao|d[oa])\s+lado|em\s+frente|d[ae]\s+(?:frente|esquina)|proxim[oa]|divers[oa]|distint[oa]|contigu[oa]|alhei[oa])\b|"
    rf"\s+(?:(?:de\s+propriedade\s+)?d[eoa]s?\s+)(?:(?:seus?|suas?|outr[oa]|uma?)\s+)?{_PARENTE}\b|\s+d[eoa]\s+(?:saude|repouso|detencao|comarca|municipio|"
    rf"empresa)\b)|"
    rf"(?:casas?|apartamentos?)\s+(?:n\S{{0,2}}\s*)?\d+\w?\s*,?\s+(?:d[oa]|n[oa])\s+(?:rua|av|avenida|alameda|travessa|edificio|condominio|residencial|bloco|"
    r"conjunto|quadra|vila)\b|terras\s+(?:publica|devoluta|indigena|da\s+uniao)|"
    r"areas?\s+(?:publicas?|verdes?|comu(?:m|ns)|centra(?:l|is)|nobres?|de\s+(?:preservacao|divisa|risco|servidao)|(?:urbanas?|rura(?:l|"
    r"is))(?!\s+(?:penhorad|avalia|objeto|leiload|em\s+(?:questao|tela))))|bens\s+moveis|loca(?:l|is)\s+(?:indicad|informad|declinad|divers|incert|"
    r"de\s+trabalho)")
# "no imóvel da Rua Tal" pode ser o do leilão ou a casa de quem é qualificado
_RE_COM_ENDERECO = re.compile(
    r"\s*,?\s*(?:de\s+(?:sua|seu)\s+propriedade\s*,?\s*)?(?:(?:situad|localizad|sit)[oa]s?\s|n[oa]\s+(?:cidade|centro)\b|\(?(?:n?a|d?a)\s+(?:rua|avenida|av|alameda|travessa)\b|em\s+(?!questao|tela|analise|litigio|comento|leilao|"
    r"diligencia|vistoria|visita|cumprimento|data\b|estado\b|seguida|parte\b|decorrencia|funcao|que\b|casa\b|bo[ma]|otim|pessim|precari|regular|companhia|conjunto|comum|carater|regime|condic|uniao|razao|face|virtude|\w+ndo\b|\d)\w)")
# "no Sítio Exemplo" também; "no sítio com a família" e "no sítio penhorado" são o do leilão
_RE_SEM_NOME_PROPRIO = re.compile(
    r"\s*(?:$|[^\w\s])|\s+(?:com|ha|desde|e|que|uma?|[oa]s?|dois|duas|tres|quatro|cinco|cerca|mais|pelo|aproximadamente|varias|divers[oa]s|algu\w+|apenas|"
    r"somente|so|atualmente|hoje|ainda|sozinh[oa]|junt\w+|acompanhad\w+|onde|como|por|para|sem|seus?|suas?|famil\w+|pessoas|terceiros|posseiros|invasores|"
    r"moradores|resid\w+|mora\w*|habit\w+|viv\w+|ocup\w+|permanec\w+|nao|existe\w*|inclusive|enquanto|conforme|segundo|pel[oa]s?)\b|\s+(?:constat|verific|encontr|foi\b|foram\b|penhorad|"
    r"avalia[dn]|leiload|periciad|vistoriad|arrematad|descrit|objeto|matriculad|em\s+(?:questao|tela|analise|leilao|comento)|d[oa]s?\s+(?:executad|devedor|"
    r"requerid|presente|leilao|matricula))")
_RE_OUTRO_ENDERECO = re.compile(
    r"\b(?:em\s+(?!(?:questao|tela|analise|leilao|companhia|conjunto|comum|carater|regime|condic\w+|uniao|razao|face|virtude|comodato|arrendamento|locacao|"
    r"parceria|garantia|favor|alvenaria|madeira|construcao|bom|boas?|pessim\w+|otim\w+|regula\w+|mau|mas|estado|ruinas?|parte|uma?|duas|dois|tres|seu|sua|"
    r"area|tod[oa]s?|que|casas?|situac\w+|meio|torno|geral|nome|\d+)\b)\w|(?:rua|avenida|cidade|municipio|comarca|exterior|bairro|distrito|vila)\b)")
# verbo ou conjunção que muda de oração entre o verbo e o lugar
_RE_OUTRA_ORACAO = re.compile(
    r"\b(?:mas|porem|contudo|enquanto|embora|cuj[oa]s?|quando|foi|foram|esta|estao|possu(?:i|em)|tem|ha(?!\s+(?:anos|mais|cerca|muit|varios|poucos|algum|"
    r"tempo|decadas|meses|\w+\s+(?:anos|meses)))|existem?|que|nao|sera|serao|devera\w*|podera\w*|proxim[oa]|perto|vizinh[oa]|e\s+(?:n[oa]s?|nel[ea]|ali|"
    r"onde))\b")
_RE_OUTRA_ORACAO_ANTES = re.compile(
    rf"\b(?:mas|porem|contudo|enquanto|embora|cuj[oa]s?|possu(?:i|em)|tem|ha|existem?|sera|serao|devera\w*|podera\w*|proxim[oa]|perto|"
    rf"(?:esta|estao|foi|foram)(?!\s*$|\s+(?:\w+\s+)?{_CONSTATAR})|e\s+(?=(?:[oa]s?|uma?|se|so)\b)(?!{_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})\b))\b")
_RE_VERBO_A_SEGUIR = re.compile(
    r"\s*,?\s*(?:ha|havia|existe\w*|foi|foram|esta|estao|e|sao|nao|se|encontra\w*|resid\w+|mora[mn]?|permanece\w*|possui|tem|funciona|constat\w+|verific\w+)\b")

_MORADIA = r"(?:moradia|residencia|habitacao|domicilio|lar|morada|abrigo)"
_SUA_MORADIA = rf"(?:(?:a|sua|seu|unica|atual|propria|habitual|local\s+de)\s+){{0,3}}{_MORADIA}"
# "em mora", "a mora do devedor", "juros de mora": atraso no pagamento
_MORA = ("".join(rf"(?<!\b{p}\s)" for p in ("a", "da", "de", "em", "na", "sua", "com", "sem", "pela", "ou", "juros", "juros e", "multa e", "purgar"))
         + r"mora(?!\s+d[oae]\b)")
_DIZ_OU_PASSA_A = (r"(?:(?:declar|inform|afirm|aleg|relat|confirm|diss)\w*(?:\s+ainda)?|(?:continua[m]?|pass(?:ou|aram)|volt(?:ou|aram)|veio|vieram)\s+a|foi|"
                   r"foram|vieram|cheg(?:ou|aram)\s+a)\s+")
_RE_MORA = re.compile(
    rf"\b(?:residem?|residindo|{_MORA}|moram|morando|habita[m]?(?!-)|habitando|vive[m]?|vivendo|{_DIZ_OU_PASSA_A}(?:residir|morar|viver|habitar)|"
    r"(?P<dado>residir(?:em)?|morar(?:em)?|habitar(?:em)?|viver(?:em)?|residam?|more[m]?|habite[m]?(?!-)|viva[m]?)|"
    rf"(?:fixou|fixaram|estabeleceu|estabeleceram|instalou)\s+{_SUA_MORADIA}|(?P<tem>mantem|possui|possuem|tem)\s+{_SUA_MORADIA}|(?P<residente>residentes?)|"
    rf"(?:fixou|fixaram|estabeleceu|estabeleceram|mantem|tem)(?=\s+n[oa]s?\s+[^,;.]{{1,50}}?\s(?:sua|seu)\s+(?:\w+\s+)?{_MORADIA}\b)|"
    r"(?P<passado>residi(?:a|am|u|ram)|mora(?:va|vam|ram)|morou|habita(?:va|vam|ram)|habitou|vivi(?:a|am)|viveu|viveram))\b")
_RE_FICA = re.compile(
    r"\b(?:permanece[m]?|(?:(?P<passado>permaneci(?:a|am)|permaneceu|estava[m]?|encontrava[m]?(?:-se)?)|continua[m]?|encontra[m]?(?:-se)?|esta|estao|"
    r"(?:foi|foram)\s+(?:encontrad|localizad)[oa]s?)"
    rf"(?=\s+(?:\w+mente\s+|ainda\s+)?(?:(?:n[oa]s?|nest[ea]|ali|nel[ea])\b|(?P<gente>{_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})\b))))(?![\w-])")
_RE_OCUPA = re.compile(
    rf"\b(?:ocupa[m]?|ocupando|habita[m]?(?!-)|habitando|{_DIZ_OU_PASSA_A}(?:ocupar|habitar)|(?P<dado>(?:ocup|habit)ar(?:em)?|ocupe[m]?|habite[m]?(?!-))|"
    rf"(?P<invade>invad(?:iram|iu|em?|indo))|(?P<explora>explora[m]?|explorando|cultiva[m]?|cultivando|(?P<usa>utiliza[m]?|utilizando|usa[m]?|"
    rf"usando))|(?P<passado>(?:ocup|habit)(?:ava|avam|aram|ou)))\b")
_RE_SERVE_DE_CASA = re.compile(
    rf"\b(?:(?:(?P<passado>servi(?:a|am|u))|serve[m]?|servindo|(?P<dado>servir(?:em)?|sirvam?))\s+(?:atualmente\s+|ainda\s+)?(?:de|como|para|a)\s+{_SUA_MORADIA}|"
    rf"(?:utilizad|usad|(?P<destinado>destinad))[oa]s?\s+(?:(?P<por>pel[oa]s?\s+[^,;.]{{1,60}}?)\s+)?(?:\w+mente\s+)?(?:como|para|"
    rf"a)\s+(?:fins\s+de\s+)?{_SUA_MORADIA}|(?P<e>e|sao|sendo|ser|constitu(?:i|em|indo)|trata(?:-se)?\s+d[ea])\s+(?:tambem\s+|atualmente\s+|"
    rf"hoje\s+)?{_SUA_MORADIA}(?=\s+(?:\w+\s+)?d[eoa]s?\b)|"
    r"(?P<abriga>abriga[m]?|abrigando))\b")
_RE_USA_COMO_CASA = re.compile(
    rf"\b(?:utiliza[m]?|usa[m]?|utilizando|usando|faz(?:em)?)\s+(?:(?:d?[oa]|d?est[ea])\s+{_REFERIDO_BEM}(?:{_BEM_OU_CASA}|local)\b(?P<qual>[^,;.]{{0,40}}?)\s(?:como|"
    rf"para|a|sua)\s+{_SUA_MORADIA}|(?:como|para)\s+{_SUA_MORADIA}\s+[oa]\s+{_REFERIDO_BEM}(?:{_BEM_OU_CASA}|local))\b")
_COMO_E_A_POSSE = r"(?:(?:direta|precaria|indireta|mansa|exclusiva|plena|e|pacifica|atual|irregular|ininterrupta)\s+){0,4}"
_RE_TEM_A_POSSE = re.compile(
    rf"\b(?:(?P<na>(?:(?:na|em|sob\s+a|com\s+a)\s+posse\s+{_COMO_E_A_POSSE}|em\s+poder\s+)d[eoa]s?)|(?P<tem>detem|exercem?|mantem|possuem?|tem|"
    rf"possui)\s+a\s+posse\s+{_COMO_E_A_POSSE}(?:d[oa]s?|sobre\s+[oa]s?)|"
    rf"posse\s+(?:\w+\s+)?d[oa]s?\s+{_REFERIDO_BEM}{_BEM_OU_CASA}\s+(?:\w+mente\s+)?(?:(?:e|sao)\s+d[eoa]s?|pertence\s+(?:aos?|as?))|"
    r"posse\s+(?:[^,;.]{1,50}?\s)??(?:exercida|mantida|detida|esta|encontra-se|permanece|continua)\s+(?:\w+mente\s+)?(?:por|pel[oa]s?|com))\b")
_RE_EXPLORADO_POR = re.compile(rf"\b{_BENS}(?:\s+\w+){{0,4}}?\s+(?:(?P<usado>utilizad|usad)|explorad|cultivad|tomad)[oa]s?\s+(?:\w+\s+){{0,2}}?(?:por|pel[oa]s?)\b")
_RE_HA_GENTE = re.compile(
    rf"\b(?:(?:ha|havia|existem?|existiam?|mantem|mantinha|{_CONSTATAR}(?:ou|aram|ad[oa]s?)(?:-se)?)(?P<la>\s*,?\s*n[oa]s?\s+(?:\w+\s+){{0,2}}?\w+,?(?=\s))?|"
    rf"(?P<com>com|c/|tem|possui|possuem))\s+(?:a\s+)?(?:(?:presenca|existencia)\s+de\s+)?{_QUANTA_GENTE}"
    r"(?:(?P<firme>familias?|pessoas|gente|terceir[oa]s?|estranhos)|(?P<do_campo>inquilin[oa]s?|locatari[oa]s?|arrendatari[oa]s?|comodatari[oa]s?|"
    r"meeir[oa]s?|parceir[oa]s?\s+agricolas?|caseir[oa]s?)|funcionari[oa]s?|empregad[oa]s?|trabalhador(?:a|es)?)\b"
    r"(?!\s+(?:\w+\s+)?(?:interessad|prejudicad|garantidor|cadastrad|habilitad|alhei|de\s+boa))")

_RE_VERBO_NEGADO = re.compile(
    r"\b(?:nao|nunca|jamais|nem|tampouco)\s+(?!(?:so|somente|apenas|obstante|nega\w*|negou|contest\w+|impugn\w+|discut\w+|deix(?:ou|aram)\s+de)\b)(?:[\w-]+\s+){0,2}$|(?<!\bnao )(?<!\bnunca )(?<!\bjamais )\b(?:deixou|deixaram)\s+de\s+(?:\w+\s+)?$|"
    r"\b(?:ninguem|nenhuma?|nem)\b(?:(?!\b(?:mas|pois|porque|e\s+[oa]s?)\b)[^,;])*$|\bsem\s+que\b[^,;]*$|"
    rf"\bnao\s+(?:possu\w+|tem|ha|existe\w*|(?:foi|foram)\s+\w+)\s+(?:\w+\s+)?{_BENS}\s+(?:onde|em\s+que|n[oa]s?\s+qua(?:l|is))\s+(?:\w+\s+){{0,3}}$")
_RE_NADA_HA = re.compile(
    r"\b(?:nao|sem|inexist\w+|ausencia)\b(?!\s+(?:obstante|so|somente|apenas)\b)(?:(?!\b(?:mas|porem|e)\s+(?:ha|existem?|foi|"
    r"foram)\b)[^,;])*(?<!\be )(?<!\bmas )$")
_RE_RESSALVA_DE_GENTE = re.compile(
    rf"[^.;]{{0,80}}?\b(?:exceto|salvo|a\s+nao\s+ser|senao|alem\s+d[eoa]s?|(?:mas|e)\s+sim|mas(?=[^,.;]{{1,50}}(?:[.;]|"
    rf"$)))\s*(?:por\s+)?{_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})\b"
    r"(?![^.;]*\bnao\b)")
# "não há prova de que o executado reside" e "não se sabe se" não dizem nem que sim nem que não
_RE_SEM_CERTEZA = re.compile(
    rf"\b(?:nao|sem|inexist\w+|nem)\s+(?:\w+\s+){{0,3}}?(?:inform(?:ac\w+|ou|aram)|declar(?:ou|aram)|noticias?|provas?|provou|indicios?|elementos?|evidencias?|certeza|registros?|const\w*|"
    rf"comprov\w*|sabe|soube\w*|demonstr\w*|afirm\w+|confirm\w*|{_CONSTATAR}\w*)\s+(?:\w+\s+){{0,3}}?(?:que|quem|se)\b[^,;]*$")
_RE_QUEM_MORA = re.compile(r"\b(?:quem|aquel\w+\s+que|qualquer\b[^,;]*|tod[oa]s\s+(?:[oa]s\s+)?que|(?:d|pel)?[oa]s\s+que)\s+(?:[\w-]+\s+){0,3}$")
_RE_E_ALGUEM = re.compile(rf"[^,.;]{{0,60}}?\b(?:e|sao|era)\s+{_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})\b")
_RE_SE_ANTES = re.compile(
    rf"(?<![-\w])(?:(?<!\bno )(?<!\bneste )(?<!\bnesse )(?<!\bem )caso|se(?!\s+(?:trata|encontra|acha|sabe|{_CONSTATAR}|\w{{3,}}(?:ou|eu|iu|aram|eram|iram)\b))|"
    rf"eventua(?:l|is)|eventualmente|"
    r"porventura|acaso|havendo|na\s+hipotese|em\s+caso\s+de|ainda\s+que|mesmo\s+que|independentemente|possive(?:l|is)|sempre\s+que|"
    r"(?<!\bdesde )quando(?!\s+d[aeo]\b|[^,;]{0,60}\b\w{3,}(?:ou|eu|iu|aram|eram|iram)\b))(?![-\w])")
_RE_TALVEZ = re.compile(
    r"\b(?:possivelmente|provavelmente|aparentemente|supostamente|talvez|parece\w*|indicios?|suspeita\w*|presum\w+|acredita\w*|"
    r"(?<!\bem se )tratando(?:-se)?)\b")
# "a casa onde mora o executado", "o imóvel ocupado por posseiros", "os posseiros que ocupam a área", com artigo, dão a ocupação como certa:
# a negação ou a dúvida que vem antes é de outra coisa ("não houve acesso à casa onde ...", "não há prova de que o imóvel ocupado por ...")
_O = r"(?:[oa]s?|d[oa]s?|n[oa]s?|aos?|pel[oa]s?|(?:[dn])?(?:est|ess)[ea]s?)"
_RE_LUGAR_CERTO_ANTES = re.compile(
    rf"\b{_O}\s+{_REFERIDO_BEM}(?:(?:{_BEM_OU_CASA}|local)(?:\s+(?!(?:que|e|esta|nao)\b)\w+){{0,2}}?\s*,?\s+(?:onde|em\s+que|n[oa]s?\s+qua(?:l|is)|(?P<que>que))|"
    rf"(?P<alguem>{_TERCEIRO}|{_DO_DONO})\s*,?\s+que)\s+(?:(?!(?:nao|nunca|nem|ja|sequer|se)\b)[\w-]+\s+){{0,5}}$")
_RE_OCUPADO_CERTO = re.compile(
    rf"\b{_O}\s+{_REFERIDO_BEM}(?:{_BEM_OU_CASA}(?:\s+(?!(?:que|e|se|nao|esta\w*|estej\w+|encontr\w+|ach\w+|sejam?|sao|foi|foram|sido|permane\w+|tem|tenha\w*|possu\w+)\b)[\w.,]+(?:ad[oa]s?\s+e)?){{0,4}}?\s+(?:ocupad[oa]s?\b|(?:alugad|locad|arrendad|invadid|"
    rf"habitad)[oa]s?\s+(?:aos?|as?|por|pel[oa]s?)\b|(?:onde|em\s+que|n[oa]s?\s+qua(?:l|is))\s+(?:resid|mora[mn]?\b|vive|habita))|"
    rf"(?:{_TERCEIRO}|{_DO_DONO})\s*,?\s+que\s+(?:resid|mora[mn]?\b|habita|ocupa))")
# a dúvida é sobre a própria ocupação ("... de que o imóvel está ocupado", "... de que há posseiros"); em "... de que a ocupação por
# posseiros tenha cessado" e "... de que o imóvel penhorado e ocupado por terceiros tenha contrato", não
_RE_E_O_QUE_SE_DUVIDA = re.compile(
    rf"\b(?:esta(?:o|va|vam)?|esteja[m]?|encontr\w+(?:-se)?|ach\w+(?:-se)?|sejam?|sao|eram?|foi|foram|sido|permane\w+|segue\w*|consta\w*|(?<!\d )ha|haja|havia|havido|houve\w*|exist\w+|ocorr\w+|"
    rf"sofr\w+|tenham?|possu\w+|{_BENS}\s+e)\s+(?:{_CONSTATAR}\w+\s+)?(?:\w+mente\s+|ainda\s+|hoje\s+)?{_PRESENCA_DE_QUANTOS}$")
# "não há registro de que o arrendatário tenha saído e o imóvel está ocupado": depois do "e", já é outra afirmação
_RE_OUTRA_AFIRMACAO = re.compile(rf"\b(?:tenham?|hajam?|sejam?|fossem?)\b[^,;]*\be\s+[oa]s?\s+{_BENS}\s+(?:se\s+)?(?:esta|encontra|acha|permanece|segue|continua)")
# "não se sabe há quanto tempo ocupam", "apurar a que título ocupa": o que se ignora é o resto
_RE_IGNORA_O_RESTO = re.compile(
    r"\b(?:a\s+que\s+titulo|(?:ha|por)\s+quanto\s+tempo|desde\s+(?:quando|que\s+\w+)|(?:em|sob)\s+que\s+(?:condic\w+|titulo|regime)|por\s+que\s+(?:motivo|razao))\s+(?:(?!\b(?:nao|ninguem)\b)[^,;]){0,80}$")
# "embora o executado resida no imóvel", "por residir no imóvel": o infinitivo e o subjuntivo que contam um fato
_RE_DADO_POR_CERTO = re.compile(
    r"\b(?:apesar\s+d[eo]|a\s+despeito\s+d[eo]|embora|conquanto|(?:nao|in)\s*obstante|em\s+que\s+pese|malgrado|(?:em|por)\s+(?:razao|virtude|causa|forca|conta)\s+d[eo]|"
    r"devido\s+a|(?:nao|nunca|jamais)\s+deix(?:ou|aram)\s+de|(?:pelo|o|do|ao)\s+fato\s+de|tendo\s+em\s+vista|haja\s+vista|visto|dado|alem\s+de|nao\s+neg\w+|(?<!responsavel )por(?=\s+(?:\w+\s+){0,3}$))\b[^,;]*$")
# "pode haver pessoas residindo", "pode estar na posse de terceiros": cláusula de ciência; com o nome de quem, é pergunta
_RE_PODE = re.compile(
    r"\bpod(?:e|em|era|erao|eria|eriam)\s+(?:\w+\s+)?(?:estar|(?:se\s+)?encontrar(?:-se)?|haver|existir|permanecer)\s+(?:[\w-]+\s+){0,5}$")
_RE_GENTE_GENERICA = re.compile(r"(?:terceir|pessoas|ocupante|morador|familias|alguem|gente|estranh)")
# "estando o executado residindo no imóvel, a desocupação caberá ao arrematante": condição, mas diz quem
_RE_CONDICAO_NO_COMECO = re.compile(rf"^\W*(?:estando|encontrando-se|achando-se|existindo|permanecendo|{_CONSTATAR}ad[oa]\s+que)\b[^,;]*$")
_RE_CONSEQUENCIA = re.compile(
    rf"(?!.*\b(?:foi|foram|ficou|restou|vistoria|diligencia|oficial)\b)[^,;]*,\s+[^;]*\b(?:desocupacao|sera|serao|caber[a]o?|correra|ficara|devera|deverao|podera|{_QUEM_PAGA})\b")
# "comprovar que reside", "rejeitada a alegação de que reside", "nega que reside", "..., o que foi afastado": há versão, e não fato
_RE_SO_ALEGADO = re.compile(
    r"\b(?<!logrou )(?<!conseguiu )(?:compro(?:var|ve)|prov(?:ar|e)|demonstr(?:ar|e))[m]?\s+(?:\w+\s+)?que\s+[^,;]*$|(?<!\bnao )\bneg(?:a|am|ou|aram)\s+(?:\w+\s+){0,2}?que\s+[^,;]*$|"
    r"\b(?:rejeit|afast|refut|desacolh|repel|inveridic|(?:nao\s+)(?:foi\s+)?(?:acolh|comprov|prov))\w*\s+[^,;]{0,30}\b(?:alegac|tese|argument|afirmac|versao)\w*\s+(?:\w+\s+){0,4}?de\s+"
    r"(?:que\s+)?[^,;]*$")
_RE_DESMENTIDO = re.compile(
    r"[^.;]{0,60}?,?\s+(?:o\s+que|alegacao\s+que|versao\s+que|tese\s+que|fato\s+que|mas|porem)\s+(?:nao\s+(?:(?:foi|ficou|restou|se)\s+)?(?:comprov|prov|demonstr|confirm|acolh|aceit|procede)\w*|nao\s+(?:e\s+verdade|ha\s+prova)|(?:foi|restou)\s+"
    r"(?:afastad|rejeitad|refutad|desmentid|negad)\w*)")
# a lei e o conceito não falam deste imóvel ("bem de família é o imóvel utilizado como residência pela família")
_RE_EM_TESE = re.compile(r"\bconsidera(?:m)?(?:-se|\s+se)\b(?!\s+(?:\w*provad|demonstrad|ocupad|cert))|\bentende-se\b|\bou\s+(?:pel|d)a\s+entidade\s+familiar\b|\bbem\s+de\s+familia\s+e\s+(?:[oa]|aquele|todo|um)\b")
_RE_PARTE_DO_CASO = re.compile(r"\b(?:executad|devedor|requerid|reus?\b|re\b|caseir|posseir|inquilin|locatari|arrendatari|invasor)")
# "o executado é quem reside no imóvel", "é o executado quem ocupa", "constatei que quem mora no imóvel é Fulano": responde, e não pergunta
_RE_E_QUEM = re.compile(
    rf"(?:^\W*|[,;]\s*|\bque\s+)(?:[oa]s?\s+)?(?:{_TERCEIRO}|{_DO_DONO})(?:\s+(?!(?:e|que)\b)\w+){{0,3}}?\s+(?:e|sao|era|eram)\s+quem\s+(?:[\w-]+\s+){{0,3}}$|"
    rf"\b(?:e|sao|era|eram)\s+{_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})(?:\s+(?!e\b)\w+){{0,3}}?\s+quem\s+(?:[\w-]+\s+){{0,3}}$")
_RE_RELATA_QUEM = re.compile(rf"\b(?:{_CONSTATAR}|inform|declar|relat|diss|afirm|consta)\w*\s+(?:\w+\s+){{0,3}}?que\s+quem\s+(?:[\w-]+\s+){{0,3}}$")
# "a retirada das pessoas que ocupam o imóvel"; em "há pessoas que ocupam", afirma
_RE_GENTE_QUALQUER = re.compile(
    rf"^(?!.*\b(?:ha|havia|existem?|{_CONSTATAR}\w*)\b).*\b(?:pessoas|terceiros?|ocupantes?|moradores|familias)\s+(?:\w+\s+)?que\s+$|\bquant[oa]s\s+[^,;]*$|\b(?:ficara|permanecera|"
    rf"(?:sera|ficara)\s+\w+)\s+$")
# "enquanto permanecer na posse do imóvel", "poderá ficar": cláusula, e não a situação de hoje
_RE_ENQUANTO = re.compile(r"\b(?:permanecer|estiver|ficar|continuar|mantiver|manter|restar)(?:em)?\s+$")
# a diligência conta no passado o que viu ("constatou que o executado residia no local"); "até 2019" é passado mesmo
_RE_VISTO = re.compile(rf"\b(?:{_CONSTATAR}\w*|vistoria|diligencia|visita|inspecao)\b")
_RE_ACABOU = re.compile(r"\b(?:ate|antigamente|outrora|antes|anteriormente|epoca|falec\w+|mud(?:ou|aram)\w*|saiu|sairam|(?:em|de)\s+(?:19|20)\d\d)\b")
_RE_SEM_POSSE_AINDA = re.compile(r"\b(?:imiss\w*|imit\w+|invest\w+|reintegr\w+|manutenc\w+|entr(?:ar|ara|arao|ada|ou)|direitos?)\s+(?:[\w-]+\s+){0,3}$")
_RE_COMODOS = re.compile(r"(?:\s+\w+){0,4}?\s+(?:com|de|em|medindo)\s+(?:(?:\w+\s+){0,2}?(?:quartos?|comodos?|dormitorios?|salas?)|\d|alvenaria|madeira)\b")
_RE_DONO_DA_CASA = re.compile(
    rf"(?:\s+(?:propria|habitual|permanente|unica|familiar|atual|e\s+{_MORADIA})){{0,2}}\s*(?:(?:aos?|as|d[oa]s?|pel[oa]s?|para\s+[oa]s?|a)\s+"
    rf"(?:(?:atua(?:l|is)|propri[oa]|sua|seu)\s+)?(?:{_TERCEIRO}|{_DO_DONO})|(?:de|a|por|para)\s+"
    rf"(?:(?!{_TERCEIRO}\b|{_DO_DONO}\b){_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})|familias|pessoas|terceiros|invasores|posseiros))\b")
# benfeitoria descrita pelo uso: "casa 2 utilizada como residência do caseiro, com 60 m²", "..., casa do caseiro e galpão"
_RE_BENFEITORIA_DESCRITA = re.compile(rf"\s*[,(]\s*(?:(?:com|de|em|medindo|area|contendo)\s+[^.;]{{0,40}}?(?:\d|quartos?|comodos?|dormitorios?|salas?|alvenaria|madeira)|{_CASA}\b|"
                                      r"curra(?:l|is)|piscina|pomar|paiol)")
_RE_DE_LAZER = re.compile(r"\s+(?:\w+\s+)?(?:aos?|para|de)\s+(?:gado|anima|aves|temporad|veraneio|lazer|baix|alt|famil|pessoas)")
_RE_GENTE_NAO_IDENTIFICADA = re.compile(
    rf"\b(?:identificar|qualificar|intimar|citar|contatar|entrevistar|notificar)\s+(?:todos\s+)?[oa]s?\s+(?:{_GENTE}|caseir[oa])\b|"
    r"\b(?:identificar|apurar|precisar|saber|verificar|determinar|certificar|informar)\s+quem\s+(?:resid|mora|habita|vive|ocupa|esta)")
_RE_RESPOSTA = re.compile(r"\?\s*(?:r\w*\s*[.:]\s*)?(?:(?P<sim>sim\b)|(?P<nao>nao\b))?")
_RE_ABREVIATURA = re.compile(r"\b(sra?|srs|dra?|exm[oa]|n|nr|art|av|mat|matr|fls?|proc|adv|dep)\.(?=\s)")
_RE_VOLTA_AO_LUGAR = re.compile(r"\b(?:nel[ea]s?|ali|na\s+(?:primeir|segund|terceir|quart|outr)a)\b")
_RE_FIM_DE_FRASE = re.compile(r"[;:?!|\u2022]|\.(?=\s|$)")

# "não foi possível vistoriar o imóvel, que está ocupado" relata um fato, e não abre hipótese; "não foi possível verificar a
# ocupação" não diz nada, até a vírgula ou o "pois"
_NAO_FOI_POSSIVEL = (r"\bnao\s+(?:(?:lhe|me|nos|se)\s+)?(?:(?:foi|e|era|sera|ser|sendo|tendo\s+sido|restou|ficou|(?:fez|mostrou|"
                     r"tornou)(?:-se)?)\s+)?(?:mais\s+)?possivel\b"
                     r"(?![^,;.]{0,40}\s(?:de\s+|em\s+|a\s+)?imoveis\s+ocupados)")  # "não é possível visitar imóveis ocupados": regra do banco
# o que não se conseguiu verificar é a própria ocupação; em "verificar o interior do imóvel ocupado pelo executado", não
_A_OCUPACAO = (rf"(?:(?:,|n[oa]\s+(?:local|imovel)|in\s+loco|com\s+\w+|ao\s+certo)\s+){{0,2}}(?:se\b|que\b|(?:sobre\s+|quanto\s+)?(?:[oa]s?\s+)?(?:(?:atual|real|eventual|eventuais|efetiv[oa]|"
               rf"possivel|exat[oa]|propri[oa]|regular)\s+)?(?:(?:presenca|existencia|ausencia|ocorrencia|informac\w+|noticias?|alegac\w+|relatos?|afirmac\w+|posse|{_GENTE}|pessoas|quem)\b|ocupac|"
               r"desocupac|invas(?:ao|oes)|(?:estado|situacao|status|condic\w+)\s+(?:atual\s+)?(?:de\s+)?(?:ocupac|posse)))")
_RE_NAO_FOI_POSSIVEL = re.compile(
    rf"{_NAO_FOI_POSSIVEL}(?:\s+(?:a\s+)?(?:se\s+)?(?:{_CONSTATAR}|confirm|afirm|saber|aferi|precis|determin|averigu|dizer|inform|atest|assegur|garant|"
    rf"conferi|esclarec|comprov|apura)\w*\s+(?={_A_OCUPACAO})"
    r"(?:[^,;.]|(?<=\bsr)\.|(?<=\bsra)\.|\.(?=\d)){0,300}?"
    r"(?:(?:,(?!\s*(?:pois|porque|porquanto|ja|uma|visto|dado|tendo|e|mas|que)\b)[^,;.]{1,60}){1,4},\s*(?:resid|mora|habit|viv|ocup|esta|"
    r"encontra)[^,;.]{0,200}?)?(?=[,;]|(?<!\bsr)(?<!\bsra)\.(?=\s|$)|$|\b(?:pois|porque|porquanto|ja\s+que|uma\s+vez\s+que|visto\s+que|dado\s+que|"
    r"tendo\s+em\s+vista|por\s+(?:estar|se\s+encontrar|encontrar-se))\b))?")
# "livre ou não de ocupantes", "esteja ou não ocupado", "com ou sem ocupantes": cláusula de praxe, que não afirma nada
_ESTADO_DO_BEM = (r"(?:livres?|vag[oa]s?|vazi[oa]s?|(?:des)?ocupad[oa]s?|desembaracad[oa]s?|(?:des)?habitad[oa]s?|invadid[oa]s?|locad[oa]s?|alugad[oa]s?|"
                  r"arrendad[oa]s?)")
_DE_QUEM = rf"(?:pessoas?|coisas|bens|moveis|{_GENTE}|terceiros|inquilinos?|locatarios?)"
_RE_TANTO_FAZ = re.compile(
    rf"\b(?:(?:{_ESTADO_DO_BEM}\s*,?\s*(?:(?:e/ou|ou)\s*nao\b(?!\s+(?:foi|foram|esta|estao|ha|se|tem|possui)\b)|/\s*nao\b(?=\s*(?:$|[^\w\s]|(?:de|por|{_ESTADO_DO_BEM})\b)))|ou\s+nao\s+(?:\w+mente\s+)?{_ESTADO_DO_BEM}|"
    rf"(?:livres?|desocupad[oa]s?)\s+ou\s+ocupad[oa]s?|ocupad[oa]s?\s+ou\s+(?:livres?|desocupad[oa]s?))(?:,?\s+(?:de|por)\s+{_DE_QUEM}(?:\s*(?:,|e/ou|e|"
    rf"ou)\s+(?:de\s+)?{_DE_QUEM})*)?|livres?\s+de\s+{_DE_QUEM}(?:\s*(?:,|e)\s+(?:de\s+)?{_DE_QUEM})*\s+ou\s+nao|com\s+ou\s+sem\s+(?:{_DE_QUEM}|ocupac\w+))\b")
_TANTO_FAZ = "\x1f"


def _apagar_o_impossivel(m: re.Match[str]) -> str:
    """Apaga "não foi possível verificar se ...", menos o que a frase dá como certo ("... se o imóvel ocupado pelo executado tem água")."""
    certo = _RE_OCUPADO_CERTO.search(m.group(0))
    fim = certo.start() if certo else len(m.group(0))
    return "x" * (fim - 1) + " " + m.group(0)[fim:] if certo else "x" * fim


def sem_formulas(n: str) -> str:
    """O texto (minúsculo, sem acento) sem o "não foi possível" que relata um fato e sem o "livre ou não de ocupantes".

    As posições não mudam.
    """
    n = _RE_NAO_FOI_POSSIVEL.sub(_apagar_o_impossivel, n)
    return _RE_TANTO_FAZ.sub(lambda m: _TANTO_FAZ * len(m.group(0)), n)


def _qual_bem(frase: str, ini: int, fim: int) -> Optional[str]:
    """O bem citado em ``frase[ini:fim]`` é o do leilão ("ocupado"), pode ser ("a confirmar") ou é outro (``None``)?"""
    nome, depois = frase[ini:fim], frase[fim:]
    if _RE_OUTRO_BEM.match(frase, ini) or nome == "sede" and re.match(rf"\s+d[aeo]\s+(?!{_BENS}\b)", depois):
        return None
    if not nome.startswith("loca") and (_RE_COM_ENDERECO.match(depois) or re.match(r"\s+(?:n\S{0,2}\s*)?\d", depois)):
        return "a confirmar"
    return "a confirmar" if re.fullmatch(r"sitios?|fazendas?|chacaras?|lotes?", nome) and not _RE_SEM_NOME_PROPRIO.match(depois) else "ocupado"


def _bem_da_oracao(antes: str) -> Optional[re.Match[str]]:
    """O último bem citado, se não é "outro imóvel" nem o do vizinho."""
    bens = list(re.finditer(rf"\b(?:{_BEM_OU_CASA}|local)\b", antes))
    if not bens or _sujeito_ao_lado(antes):
        return None
    ini, fim = bens[-1].span()
    alheio = _RE_VIZINHO_DE.search(antes[:fim]) or re.search(r"\b(?:outr[oa]s?|em)\s+$", antes[:ini]) or _RE_OUTRO_BEM.match(antes + " ", ini)
    return None if alheio else bens[-1]


def _lugar(frase: str, m: re.Match[str]) -> Optional[str]:
    if not m.group("pronome"):
        return _qual_bem(frase, *m.span("bem"))
    # "nele", "onde", "ali": vale o lugar que a frase citou por último
    antes = frase[:m.start()]
    if m.group("pronome") in ("ali", "la", "aqui") or m.group("pronome").startswith("nel"):
        if len(antes.split()) <= 1 and not re.search(rf"\b(?:{_BEM_OU_CASA}|{_LUGAR})\b", antes):
            return "ocupado"  # "Nele residem o executado e a família": o imóvel é o da frase anterior
        if not re.search(rf"\b(?:{_BEM_OU_CASA}|{_LUGAR}|local)\b", antes) and not _RE_OUTRO_ENDERECO.search(antes):
            return "a confirmar"  # "O executado reside nele"
    bem = _bem_da_oracao(antes)
    lugar = bem and re.search(rf"\b(?!municipio|cidade){_LUGAR}", antes[bem.end():])
    if not bem or lugar and not _RE_LUGAR_COM_NOME.match(antes, bem.end() + lugar.start()):
        return None
    return "a confirmar" if _RE_OUTRO_ENDERECO.search(antes, bem.end()) else "ocupado"


def _onde(frase: str, ini: int, fim: int) -> tuple[Optional[str], int]:
    """Onde está quem o verbo em ``frase[ini:fim]`` diz que mora, e onde termina essa menção ao lugar."""
    for m in _RE_NO_LUGAR.finditer(frase, fim, min(len(frase), fim + 180)):
        entre = frase[fim:m.start()]
        # "reside em Atibaia, onde ..." e "reside em Atibaia, no imóvel há apenas pasto": a oração já é outra
        if (_RE_OUTRA_ORACAO.search(entre) or (m.group("pronome") or "nel") not in ("ali", "la", "aqui", "nele", "nela", "neles", "nelas", "nel")
                or re.search(r"(?:,|\be)\s*$", entre) and _RE_VERBO_A_SEGUIR.match(frase, m.end())):
            break
        lugar = _lugar(frase, m)
        return ("a confirmar" if lugar and _RE_OUTRO_ENDERECO.search(entre) else lugar), m.end()
    # "no imóvel reside o caseiro"; se depois do verbo vem outro endereço, vale ele
    if re.match(rf"\s*(?:\w+\s+){{0,2}}?{_RE_OUTRO_ENDERECO.pattern}", re.match(r"[^,;]*", frase[fim:fim + 120]).group(0)):
        return None, fim
    for m in reversed(list(_RE_NO_LUGAR.finditer(frase, max(0, ini - 160), ini))):
        if not _RE_OUTRA_ORACAO_ANTES.search(frase[m.end():ini]):
            lugar = _lugar(frase, m)
            # "foi localizado na casa onde reside, em Atibaia"
            longe = lugar and m.group("pronome") and re.match(rf"\s*,\s*(?:n[oa]\s+)?{_RE_OUTRO_ENDERECO.pattern}", frase[fim:])
            return ("a confirmar" if longe else lugar), fim
        if not m.group("pronome"):
            break
    return None, fim


def _quem(antes: str, depois: str = "") -> tuple[str, str]:
    """O sujeito do verbo ("dono", "terceiro", "empresa", "coisa" ou "fora") e a palavra que o nomeia; vazios se não se acha."""
    a_seguir = _RE_GENTE_A_SEGUIR.match(re.sub(r"^\s+(?:penhorad|avalia|existente|rural|sede)\w*\b", "", depois))
    if a_seguir and re.search(r"\b(?:onde|em\s+que|n[oa]s?\s+qua(?:l|is))\s+(?:\w+mente\s+|ainda\s+|hoje\s+)?$", antes):
        return a_seguir.lastgroup, a_seguir.group(a_seguir.lastgroup)  # "o perito não entrou na casa onde mora o caseiro"
    for m in reversed(list(_RE_SUJEITO.finditer(antes))):
        if re.fullmatch(r"[^,;]{0,60},\s*(?:[^,;]{1,60},\s*)?(?:o\s+qua(?:l|is)|que)\s+(?:\w+\s+){0,2}|\s+que\s+", antes[m.end():]):
            return m.lastgroup, m.group(0)  # "pertence ao executado, que o ocupa"
        if not _RE_COMPLEMENTO.search(antes[:m.start()]):
            if m.lastgroup == "coisa" and a_seguir:
                break  # "no imóvel há casa em que mora o caseiro"
            return m.lastgroup, m.group(0)
    return (a_seguir.lastgroup, a_seguir.group(a_seguir.lastgroup)) if a_seguir else ("", "")


_RE_VIZINHO = re.compile(r"vizinh|confrontante")
_RE_VIZINHO_RELATA = re.compile(r"\bvizinh\w+\s[^;]{0,120}\be\s+que\s+(?:\w+\s+){0,2}$")


def _le_mora(frase: str, m: re.Match[str]) -> Optional[str]:
    onde, fim = _onde(frase, *m.span())
    if not onde or m.group("dado") and not _RE_DADO_POR_CERTO.search(frase[:m.start()]):
        return None
    quem, palavra = _quem(frase[:m.start()], frase[m.end():])
    if quem in ("", "coisa") and fim > m.end():  # "mora no imóvel um caseiro"
        quem, palavra = _quem("", frase[fim:])
    # "o vizinho informou que reside no local há anos e que ...": o local é a vizinhança; em "... que no local mora um caseiro", não
    if _RE_VIZINHO.match(palavra) or fim > m.end() and _RE_VIZINHO_RELATA.search(frase[:m.start()]):
        outro = next((q for q in (_quem("", frase[fim:]), _quem("", frase[m.end():])) if q[0] and not _RE_VIZINHO.match(q[1])), None)
        if outro:
            quem, palavra = outro
        elif fim > m.end() or _RE_GENTE_A_SEGUIR.match(frase, m.end()):
            lugar = frase[m.end():fim] or frase[max(0, m.start() - 30):m.start()]
            return None if re.search(r"\b(?:local|lugar|ali|la)\b", lugar) or re.match(r"\s+del[ea]s?\b", frase[fim:]) else "a confirmar"
    if quem == "fora" or onde == "a confirmar" and re.match(r"exequente|credor|autor", palavra):
        return None
    if quem not in ("dono", "terceiro"):
        # "a controvérsia reside", "vivem aves no local"; "a fazenda possui residência no ..." é benfeitoria
        if m.group("tem") or _RE_NAO_E_GENTE.search(frase[max(0, m.start() - 50):m.end() + 60]):
            return None
    if m.group("residente"):  # qualificação da parte: só se o lugar é dito sem nome
        return onde if onde == "ocupado" and fim > m.end() else None
    return "a confirmar" if m.group(0).startswith("viv") and re.match(r"\s+d[eoa]s?\b", frase[m.end():]) else onde


def _le_fica(frase: str, m: re.Match[str]) -> Optional[str]:
    onde, fim = _onde(frase, *m.span())
    quem, palavra = _quem(frase[:m.start()], frase[fim:])
    if not onde or quem not in ("dono", "terceiro") or re.match(r"vizinh|confrontante", palavra):
        return None
    if m.group("gente") and not re.match(r"\s+(?:\w+mente\s+|ainda\s+)?(?:n[oa]s?|nest[ea]|ali|nel[ea])\b", frase[m.end():]) and not re.search(
            rf"\b(?:{_BEM_OU_CASA}|local|ali|nel[ea])\s+(?:\w+mente\s+)?$", frase[:m.start()]):
        return None  # "no imóvel está o caseiro"; em "está o executado intimado", não
    firme = (re.match(r"perman|continua", m.group(0)) or quem == "terceiro" and not re.match(r"pessoas|terceir", palavra)
             or re.search(r"\b(?:ha\s+(?:mais|cerca|muitos|varios|\w+\s+anos)|desde)\b", frase[m.end():]))
    return onde if firme else "a confirmar"  # "o executado foi encontrado no imóvel"


# "irregularmente", "sem oposição", "de forma mansa e pacífica", "há dez anos": entre o verbo e o que se ocupa
_DE_QUE_MODO = (r"(?:(?:\s*,)?\s*\b(?:\w+mente|hoje|ainda|tambem|apenas|somente|so|ja|de\s+(?:fato|boa[\s-]fe|(?:forma|maneira|modo)\s+\w+(?:\s*(?:,|\be)\s+(?!(?:[oa]s?|uma?|apenas|somente|cerca)\s)\w+(?:[ao]s?|e|l))*)|"
                r"(?:com|sem)\s+(?:\w+\s+){0,2}?(?:oposicao|titulo|autorizacao|contrato|permissao|animo\s+de\s+don[oa]|familia|familiares|filhos|interrupcao|qualquer\s+\w+)|a\s+titulo\s+(?:de\s+)?\w+|"
                r"n[oa]\s+(?:imovel|local)|ha\s+(?:\w+\s+){0,3}?(?:anos|meses|decadas|tempo)|desde\s+(?:\w+\s+(?:de\s+)?)?\d+)(?=[\s,])\s*,?)")
_QUANTO = r"(?:(?:cerca|mais|menos|pouco\s+mais|aproximadamente|quase)\s+(?:de\s+)?)?\d[\d.,]*\s*(?:%|por\s+cento|(?:ha|hectares?|alqueires?|m2|metros\s+quadrados)\b)(?:\s*\([^()]{1,80}\))?"
_PARTE = (rf"(?:(?:(?:uma?|[oa]s?|tod[oa]\s+[oa]|sua|seu|outra)\s+)?(?:(?:maior|menor|boa|grande|pequen[oa]|significativa|consideravel)\s+)?"
          r"(?:parte|metade|porcao|faixa|fracao|parcela|trecho|pedaco|quinhao|fundos?|frente|extensao|totalidade|integralidade|interior|lateral|canto|terco|lado)"
          rf"(?:\s+d[aeo]s?\s+(?:frente|tras|baixo|cima|fundos|meio|lado)|\s+(?!(?:d[eoa]s?|com)\b)\w+){{0,2}}?(?:\s+(?:de|com)\s+{_QUANTO})?|{_QUANTO}(?:\s+de\s+terras?)?|(?:uma?|outr[oa]|duas|dois|tres|algu(?:mas|ns))(?=\s+d[oa]s\s))")
_RE_OBJETO = re.compile(
    rf"{_DE_QUE_MODO}{{0,3}}\s*(?P<parte>{_PARTE}\s+d[oa]s?\s+)?"
    rf"(?:(?:tod[oa]s?\s+)?[oa]s?|est[ea]|ess[ea]|uma?|duas)?\s*{_REFERIDO_BEM}(?P<bem>{_BEM_OU_CASA}|loca(?:l|is)|(?<=\b[oa]\s)lugar(?!\s+(?:d|que|em))|(?<=\ba\s)terra|(?<=\bas\s)terras)\b")
# "posseiros ocupam cerca de 5 hectares"
_RE_SO_A_PARTE = re.compile(rf"{_DE_QUE_MODO}{{0,3}}\s*{_PARTE}\s*(?:$|[.,;)]|(?:ha|desde|com|sem)\s)")


def _le_ocupa(frase: str, m: re.Match[str]) -> Optional[str]:
    antes, objeto = frase[:m.start()], _RE_OBJETO.match(frase, m.end())
    quem, palavra = _quem(antes, frase[objeto.end():] if objeto else "")
    if objeto and not quem and (alguem := re.search(r"\bquem\s+(?:[\w-]+\s+){0,3}$", antes) and _RE_E_ALGUEM.match(frase, objeto.end())):
        quem = alguem.lastgroup or "dono"  # "quem ocupa o imóvel é o caseiro"
    if m.group("dado") and not _RE_DADO_POR_CERTO.search(antes) or not quem and _RE_NAO_E_GENTE.search(frase[max(0, m.start() - 50):m.end() + 60]):
        return None
    if objeto:
        alvo = _qual_bem(frase, *objeto.span("bem"))
        if alvo == "a confirmar" and re.search(r"\buma?\s+\w+$|^\s*(?!imovel)\w+$", objeto.group(0)):
            return None  # "ocupa uma casa em Atibaia"
    elif re.search(r"\b(?:que|nao|es|os|as)\s+[oa]s?\s+$", antes) or re.search(rf"\b{_BEM_OU_CASA}\b[^,;]{{0,60}},?\s*\bque\s+[^,;]{{0,60}}$", antes):
        bem = _bem_da_oracao(antes)
        alvo = "ocupado" if bem else None  # "que o ocupa", "o imóvel que o executado ocupa"
        if quem == "coisa" and bem and re.fullmatch(r"\s+que\s+", antes[bem.end():]) and re.match(r"\s*(?:$|[.,;)]|(?:ha|desde|com|atualmente|hoje)\b)", frase[m.end():]):
            quem, palavra = _quem(antes[:bem.start()])  # "o executado não quis sair do imóvel que ocupa"
    elif quem in ("dono", "terceiro") and not m.group("explora") and not re.match(r"credor|exequente|autor", palavra) and _RE_SO_A_PARTE.match(frase, m.end()):
        alvo = "a confirmar"  # "posseiros ocupam cerca de 5 hectares"
    elif m.group("explora") and not m.group("usa") and quem in ("dono", "terceiro"):
        alvo = _onde(frase, *m.span())[0]  # "o parceiro explora cana na área"
    else:
        return None
    if not alvo or quem in ("fora", "coisa"):
        return None
    if not quem:  # "Fulano Ficticio ocupa o imóvel": só se sabe que não é lavoura nem construção
        inteiro = objeto and not objeto.group("parte") and re.fullmatch(r"imovel|propriedade|bem|sitio|fazenda|chacara|casa", objeto.group("bem"))
        return "a confirmar" if inteiro and not m.group("explora") and not m.group("invade") else None
    if m.group("invade") and (_RE_VIZINHO.match(palavra) or _RE_ACABOU.search(frase) or re.search(r"reintegr|retirad|expuls|despej", frase)):
        return "a confirmar"  # "invadiram em 2015"; "a cerca do vizinho invade a área"
    # quem explora a terra sendo dono pode não estar nela
    return "a confirmar" if m.group("usa") or m.group("explora") and quem != "terceiro" else alvo


def _le_serve_de_casa(frase: str, m: re.Match[str]) -> Optional[str]:
    """O imóvel como moradia de alguém; "serve de residência para caseiro", sem o artigo, é o uso da benfeitoria."""
    bem, depois = _bem_da_oracao(frase[:m.start()]), frase[m.end():]
    dono = _RE_DONO_DA_CASA.match(depois)
    if m.group("dado") and not (dono and _RE_DADO_POR_CERTO.search(frase[:m.start()])):
        return None
    if m.group("abriga"):
        gente = _RE_GENTE_A_SEGUIR.match(depois)
        if not bem or not gente or gente.lastgroup not in ("dono", "terceiro"):
            return None
        # "abriga a família toda" é o tamanho da casa; "abriga dez pessoas" pode ser
        if re.search(r"\bfamilia$", gente.group(0)) and re.match(r"\s+(?!d[eoa]s?\b|que\b|ha\b|desde\b|composta|e\b|em\b|n[oa]\b)\w", depois[gente.end():]):
            return None
        return "a confirmar" if re.search(r"\b(?:a\s+familia|pessoas)$", gente.group(0)) and not re.match(r"\s+d[oa]s?\b", depois[gente.end():]) else "ocupado"
    if m.group("por"):
        if not bem or _quem("", " " + re.sub(r"^pel[oa]s?\s+", "", m.group("por")))[0] not in ("dono", "terceiro"):
            return None
        return "a confirmar" if re.fullmatch(_CASA, bem.group(0)) and _RE_BENFEITORIA_DESCRITA.match(depois) else "ocupado"
    if dono:
        descrita = bem and re.fullmatch(_CASA, bem.group(0)) and _RE_BENFEITORIA_DESCRITA.match(depois, dono.end())
        certo = bem and not descrita and "impenhor" not in frase and not m.group("destinado") and not (m.group("e") and _RE_COMODOS.match(depois, dono.end()))
        return "ocupado" if certo else "a confirmar" if bem or m.group(0).startswith("trata") else None
    if m.group("e") or m.group("destinado") or not bem or _RE_DE_LAZER.match(depois):
        return None
    if re.match(r"serve\w*\s+(?:para|a)\b", m.group(0)):
        return None  # "serve para moradia ou lazer"
    # "o imóvel é utilizado como residência": não diz por quem; da casa, é a descrição
    return "a confirmar" if re.fullmatch(r"imovel|imoveis|propriedade|bem", bem.group(0)) else None


def _le_usa_como_casa(frase: str, m: re.Match[str]) -> Optional[str]:
    return None if _quem(frase[:m.start()])[0] in ("fora", "coisa") else "ocupado"


# "as chaves do imóvel estão ...", "o trator penhorado no imóvel está ...", "..., e as chaves estão ...": o sujeito é a coisa
_MOVEL = (r"(?:chaves?|document\w+|escrituras?|contratos?|titulos?|certid\w+|veiculos?|automove(?:l|is)|trator(?:es)?|maquin\w+|equipamentos?|implementos?|ferramentas?|gado|semoventes?|"
          r"anima(?:l|is)|bois|vacas|bovinos|cavalos|(?:bens\s+)?moveis|safra|colheita|frutos|aluguel|alugueis|rendas?|valor(?:es)?|objetos?|materia(?:l|is)|madeira|autos|laudo|copias?|"
          r"motor|bomba)")
_RE_COISA_DO_BEM = re.compile(
    rf"(?:^\W*|[,;]\s*|\b(?:que|e|mas)\s+)(?:tod[oa]s\s+)?(?:[oa]s?\s+)?{_MOVEL}\b(?:[^,;]{{0,60}}?\s(?:[dn][oa]s?|que\s+guarnecem\s+[oa]s?)\s+{_REFERIDO_BEM}{_BEM_OU_CASA}\b"
    rf"(?:\s+e\s+d[oa]s?\s+{_BEM_OU_CASA}\b)?|)(?:\s+(?!(?:e|mas|porque|pois|que|com)\b)\w+){{0,4}}?\s+(?:(?:esta|estao|encontra\w*|permanece\w*|fic\w+|segue\w*|continua\w*)(?:-se)?\s+)?(?:\w+mente\s+)?$")


def _e_coisa(antes: str) -> bool:
    """O sujeito é uma coisa ligada ao imóvel, e não ele? Em "o imóvel e os móveis estão ...", são os dois."""
    m = _RE_COISA_DO_BEM.search(antes)
    return bool(m) and not re.search(rf"\b{_BEM_OU_CASA}(?:\s+\w+)?\s*$", antes[:m.start()] if antes[m.start():].startswith("e ") else "")


def _le_posse(frase: str, m: re.Match[str]) -> Optional[str]:
    antes, depois = frase[:m.start()], frase[m.end():]
    # na alienação fiduciária, o contrato já deixa a posse direta com o fiduciante
    certeza = "a confirmar" if "fiduciante" in frase else "ocupado"
    # a posse do credor que vende não é a de um ocupante; e as chaves na posse do executado não são o imóvel
    gente = _RE_GENTE_A_SEGUIR.match(depois)
    do_credor = re.compile(r"credor|exequente|fiduciari")
    if re.search(r"\bindireta\b", m.group(0)) or do_credor.match(_quem(antes)[1]) or gente and do_credor.match(gente.group(gente.lastgroup)):
        # "na posse do credor e de posseiros"
        outro = gente and re.match(rf"\s+e\s+(?:d[eoa]s?\s+)?(?={_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})\b)", depois[gente.end():])
        return certeza if outro and m.group("na") and _bem_da_oracao(antes) and not _RE_SEM_POSSE_AINDA.search(antes) else None
    bem = re.match(rf"\s+{_REFERIDO_BEM}{_BEM_OU_CASA}\b", depois)
    if not m.group("tem") and not bem and _e_coisa(antes):
        return None
    if m.group("tem") or m.group("na") and bem:  # "o executado detém a posse do imóvel", "está na posse do imóvel"
        if not bem or _quem(antes)[0] not in ("dono", "terceiro") or _RE_SEM_POSSE_AINDA.search(antes):
            return None
        return "a confirmar" if re.match(r"tem|possu|mantem", m.group(0)) else certeza
    if not gente or gente.lastgroup == "fora" or m.group("na") and (not _bem_da_oracao(antes) or _RE_SEM_POSSE_AINDA.search(antes)):
        return None
    return certeza if gente.lastgroup in ("dono", "terceiro") else "a confirmar"


def _le_explorado(frase: str, m: re.Match[str]) -> Optional[str]:
    gente = _RE_GENTE_A_SEGUIR.match(frase, m.end())
    if not gente or gente.lastgroup == "fora" or _do_lado(frase, m) or _sujeito_ao_lado(frase[:m.end()]):
        return None
    return "ocupado" if gente.lastgroup == "terceiro" and not m.group("usado") else "a confirmar"


def _le_ha_gente(frase: str, m: re.Match[str]) -> Optional[str]:
    antes, depois = frase[:m.start()], frase[m.end():]
    if m.group("com"):  # "sítio com caseiro"; "o executado tem família" não fala do imóvel
        do_bem = re.search(rf"\b{_BENS}(?:\s+\w+){{0,2}}?\s+$", antes) and not _e_coisa(antes) and _bem_da_oracao(antes)
        return "ocupado" if do_bem and (m.group("do_campo") or re.search(r"(?:familias|pessoas)$", m.group(0))) else None
    la = m.group("la") and _RE_NO_LUGAR.search(frase, *m.span("la"))
    onde = _lugar(frase, la) if la else _onde(frase, *m.span())[0]
    if onde:
        return onde if m.group("do_campo") or m.group("firme") else "a confirmar"  # "há funcionário no imóvel"
    fora = re.search(r"\b(?:n[oa]s?|em|aos?|proxim\w+|perto|vizinh\w*|lindeir\w*)\s", depois) or _lugar_como_sujeito(antes)
    return "a confirmar" if m.group("do_campo") and not fora else None


# "famílias acampadas no imóvel", "posseiros instalaram-se na área"
_RE_INSTALADO = re.compile(
    r"\b(?:instal(?:ou|aram)-se|se\s+instal(?:ou|aram)|(?:instalad|acampad|alojad|abrigad|assentad)[oa]s?|acampa[m]?|acamparam)(?=\s+(?:\w+\s+){0,4}?(?:n[oa]s?|nest[ea]|ali|nel[ea])\b|"
    rf"\s+{_QUANTA_GENTE}(?:{_TERCEIRO}|{_DO_DONO})\b)")


def _le_instalado(frase: str, m: re.Match[str]) -> Optional[str]:
    onde, fim = _onde(frase, *m.span())
    quem = _quem(frase[:m.start()], frase[fim:])[0] if onde else ""
    return onde if quem in ("dono", "terceiro") else "a confirmar" if quem == "empresa" else None


# "o imóvel está cedido em comodato ao irmão", "cedeu a casa em comodato"
_RE_CEDIDO = re.compile(
    rf"\b(?:{_BEM_OU_CASA}(?:\s+(?!n[oa]s?\b)\w+){{0,4}}?\s+(?:cedid|emprestad|dad|entregue)[oa]?s?|(?:cede[mu]?|cederam|emprest(?:a|ou)|deu)\s+[oa]s?\s+{_REFERIDO_BEM}{_BEM_OU_CASA})"
    r"(?:\s+\w+){0,2}?\s+em\s+comodato\b")


def _do_lado(frase: str, m: re.Match[str]) -> bool:
    """O último bem citado no trecho é o do vizinho ("o imóvel é vizinho do sítio explorado por ...")?"""
    for bem in reversed(list(re.finditer(rf"\b{_BEM_OU_CASA}\b", m.group(0)))):
        return bool(_RE_OUTRO_BEM.match(frase, m.start() + bem.start()) or _sujeito_ao_lado(frase[:m.start() + bem.end()]))
    return False


def _le_cedido(frase: str, m: re.Match[str]) -> Optional[str]:
    gente = _RE_GENTE_A_SEGUIR.match(re.sub(r"^\s+(?:\w+mente\s+)?(?:para|aos?|a)\b", "", frase[m.end():]))
    if gente and gente.lastgroup == "fora" or _do_lado(frase, m) or _sujeito_ao_lado(frase[:m.end()]):
        return None
    return "ocupado" if gente and gente.lastgroup in ("dono", "terceiro") and re.search(r"\b(?:esta|encontra)\b", m.group(0)) else "a confirmar"


# campo de laudo: "Ocupação: moradia do executado", "Posse atual: executado", "Ocupantes: o executado e família", "Casa 1: mora o executado"
_RE_CAMPO = re.compile(
    rf"\b(?:(?P<uso>uso|utilizacao|destinacao|situacao|(?:estado|condicao)\s+de\s+uso)|(?P<posse>posse|possuidor(?:a|es)?)|ocupac(?:ao|oes)|ocupantes?|morador(?:es)?|(?P<casa>{_CASA}(?:\s+\w+){{0,4}}?))"
    rf"(?:\s+(?:atua(?:l|is)|direta|d[oa]\s+(?:imovel|bem|casa)))*\s*(?:\(s\)\s*)?:\s*(?P<moradia>(?:utilizad[oa]\s+(?:como|para)\s+)?{_SUA_MORADIA}\s+(?:\w+\s+)?(?=d[eoa]s?\s|pel[oa]s?\s)|"
    rf"(?:(?:onde|nela|ali|hoje|atualmente)\s+)?(?:resid(?:e|em|indo)|mora[m]?|vive[m]?|ocupad[oa]|habitad[oa])\s+)?(?:(?:com|por|d[eoa]s?|pel[oa]s?)\s+)?"
    rf"(?P<quem>{_QUANTA_GENTE}(?P<nome>{_TERCEIRO}|{_DO_DONO}))\b")


def _le_campo(frase: str, m: re.Match[str]) -> Optional[str]:
    nome, mora = m.group("nome"), m.group("moradia")
    if _RE_QUANTOS_CABEM.search(frase[:m.start()].replace(";", ":")):
        return None  # "Capacidade de ocupação: 8 pessoas"
    if re.match(r"credor|exequente", nome) or m.group("casa") and re.search(rf"\s{_AO_LADO}", m.group("casa")):
        return None
    if m.group("casa") and mora and re.search(r"\sd[eoa]s?\s$|\spel[oa]s?\s$|^(?:utiliz\w+\s+\w+\s+)?(?:\w+\s+)*" + _MORADIA, mora):
        return None  # "benfeitorias: residência do caseiro, galpão"
    if not mora and (m.group("uso") or m.group("casa") or _RE_OFICIO.match(nome) and not m.group("posse")):
        return None  # "situação: executado revel" é do processo; "ocupação: lavrador", a profissão
    if re.search(rf"\b(?:sera|serao|devera\w*|cabera|podera\w*|caso|se|quando|{_QUEM_PAGA})\b", frase[m.end():]):
        return None if _RE_GENTE_GENERICA.match(nome) else "a confirmar"  # título de cláusula
    if m.group("posse") and re.match(r"proprietari|titular|possuidor|vendedor|don[oa]", nome):
        return "a confirmar"
    return "a confirmar" if m.group("casa") and _RE_BENFEITORIA_DESCRITA.match(frase, m.end()) else "ocupado"


_RE_OFICIO = re.compile(r"funcionari|empregad|trabalhador|lavrador|agricultor|zelador|vigi|vendedor|autor|sr|senhor|homem|homens|mulher|idos|crianc|titular|parceir|tio|tia")
# "identificou-se como moradora do imóvel", "o ocupante do imóvel informou que ..."
_RE_MORADOR_DO_IMOVEL = re.compile(
    rf"\b(?:(?:(?:como|sou|ser|(?:qualidade|condicao)\s+de)\s+(?:(?:[oa]|uma?|atua(?:l|is))\s+)?)(?:morador(?:a|es)?|ocupantes?|posseir[oa]s?|caseir[oa]|inquilin[oa]|locatari[oa]|arrendatari[oa]|(?P<possuidor>possuidor(?:a|es)?))\s+|"
    rf"(?P<artigo>(?P<contraido>d|pel|n)?[oa]s?|(?P<ao>aos?))\s+(?:(?:atual|atuais)\s+)?(?:morador(?:a|as|es)?|ocupantes?)\s+|"
    rf"(?P<aposto>(?:(?<=,\s)|(?<=\()|(?<=\se\s)|(?<=\s-\s))(?:(?:atual|atuais)\s+)?(?:morador(?:a|as|es)?|ocupantes?)\s+))(?:d|n)(?:[oa]s?|est[ea]|ess[ea])\s+"
    rf"{_REFERIDO_BEM}(?P<bem>{_BEM_OU_CASA}|local)\b")
# "acompanhada pela moradora do imóvel", "segundo o morador do imóvel": alguém que esteve presente ou foi ouvido, e não o ocupante
# em tese da cláusula ("a intimação dos ocupantes do imóvel", "caso os moradores do imóvel não saiam")
_RE_MORADOR_OUVIDO = re.compile(
    r"\b(?:(?:acompanh\w+|recebid[oa]s?|recebeu|receberam|atendid[oa]s?|atendeu|atenderam|presencas?|companhia|informad[oa]s?|entrevist\w+|"
    r"autorizad[oa]s?|franquead[oa]s?|ouvid[oa]s?|participa(?:ram|ou)|comparec(?:eu|eram)|(?<!entrar\s)(?<!entre\s)em\s+(?:contato|conversa|reuniao|entrevista)\s+com|convers(?:ou|aram|amos|ei)\s+com|encontr(?:ou|aram|amos|ad[oa]s?)|"
    r"(?:estav\w+|esteve|estiveram|fez-se|fizeram-se|achav\w+(?:-se)?|encontrav\w+(?:-se)?)\s+presentes?|"
    r"(?:informac(?:ao|oes)|relatos?|declarac(?:ao|oes)|esclareciment\w+)\s+(?:\w+\s+)?(?:d|pel))\b[^;.:]*|(?:segundo|conforme|consoante|de\s+acordo\s+com)\b[^;.:,]{0,50}|"
    r"\b(?:informac(?:ao|oes)|relatos?|declarac(?:ao|oes)|esclareciment\w+)\s+(?:\w+\s+)?(?:obtid|colhid|prestad|fornecid|dad)[oa]s?\s+(?:com\s+|junto\s+)?)$")
# "a visitação depende de autorização dos ocupantes do imóvel" supõe que eles existem, sem que ninguém os tenha visto
_RE_MORADOR_SUPOSTO = re.compile(r"\b(?:autorizac(?:ao|oes)|anuencia|consentimento|permissao|contato|agendamento|aviso)\b[^;.:]{0,60}$")
# quem o aposto ", morador do imóvel" descreve é gente: o tratamento, o parentesco ou o papel no processo
_RE_GENTE_ANTES_DO_APOSTO = re.compile(
    r"\b(?:sra?|srs|sras|dra?|senhor(?:a|es|as)?|dona|espos[oa]|marido|companheir[oa]|filh[oa]s?|mae|pai|irma[os]?|genro|nora|sogr[oa]|caseir[oa]s?|"
    r"executad[oa]s?|requerid[oa]s?|reu|res|reus|devedor(?:a|es|as)?|proprietari[oa]s?|inquilin[oa]s?|funcionari[oa]s?)\b[^;.:]{0,70}$")
_RE_MORADOR_EM_TESE = re.compile(
    r"\b(?:caso|eventua\w+|sera[o]?|seja[m]?|devera[o]?|deve[m]?|podera[o]?|intim\w+|notifi[cq]\w+|cientifi[cq]\w+|citac\w+|cite[m]?|dar\s+ciencia|de-se\s+ciencia|desocup\w+|despej\w+|imiss\w+|"
    r"remoc\w+|retirada)\b")
_RE_MORADOR_RELATA = re.compile(
    r"\s*,?\s*(?:[^,;]{1,60},\s*)?(?:(?:nao\s+)?(?:inform|declar|relat|afirm|permit|franque|recus|acompanh|receb|atend|autoriz|neg|impedi|assin|confirm|aleg)"
    r"(?:ou|aram|iu|iram|eu|eram)|diss(?:e|eram))\b")


# "o executado e ocupantes do imóvel serão intimados": a intimação de praxe não diz que há ocupantes
_INTIMACAO_DE_PRAXE = r"(?:ser(?:a|ao)|fica(?:m|rao|ra)?|sejam?|dev(?:e|em|era|erao)(?:\s+ser)?)\s+(?:\w+\s+){0,2}?(?:intimad|cientificad|citad|notificad|avisad|comunicad|convocad)"
_RE_INTIMACAO_DEPOIS = re.compile(rf"[^.;]{{0,100}}?\b{_INTIMACAO_DE_PRAXE}")


def _le_morador(frase: str, m: re.Match[str]) -> Optional[str]:
    onde = _qual_bem(frase, *m.span("bem"))
    if m.group("aposto") is not None:
        # "Fulano de Tal, morador do imóvel, informou ...": o aposto de alguém que o texto nomeia
        antes = frase[max(0, m.start() - 140):m.start()]
        gente = _RE_GENTE_ANTES_DO_APOSTO.search(antes) or _RE_MORADOR_OUVIDO.search(antes) or _RE_MORADOR_RELATA.match(frase, m.end())
        if not gente or _RE_MORADOR_EM_TESE.search(antes[-80:]) or re.search(r"\se\s$", antes) and _RE_INTIMACAO_DEPOIS.match(frase, m.end()) or re.match(r"\s*,?\s*(?:nao|ainda\s+nao)\s+(?:identificad|localizad|encontrad)", frase[m.end():]):
            return None
        return "a confirmar" if onde and m.group("bem") == "local" else onde
    if m.group("artigo"):
        antes = frase[max(0, m.start() - 140):m.start()]
        ouvido, depois = _RE_MORADOR_OUVIDO.search(antes), frase[m.end():m.end() + 60]
        if ouvido and not _RE_MORADOR_EM_TESE.search(antes, ouvido.start()):
            # "sem a presença dos moradores do imóvel" supõe que eles existem, sem que ninguém os tenha visto; "xxxx" é o "não foi possível"
            negado = re.search(r"(?:\b(?:nao|sem|nenhum\w*|impossivel)\b|x{8,})[^,;]{0,40}$", antes[:ouvido.end()])
            return "a confirmar" if onde and (negado or m.group("bem") == "local" or _RE_MORADOR_EM_TESE.search(depois)) else onde
        suposto = _RE_MORADOR_SUPOSTO.search(antes)
        if suposto and not _RE_MORADOR_EM_TESE.search(antes, suposto.start()) and not _RE_MORADOR_EM_TESE.search(depois):
            return "a confirmar" if onde else None
        if m.group("contraido") or m.group("ao") or not _RE_MORADOR_RELATA.match(frase, m.end()):
            return None  # "o ocupante do imóvel será intimado"
    return "a confirmar" if onde and (m.group("possuidor") or m.group("bem") == "local") else onde


# "Imóvel rural, moradia do executado"
_RE_MORADIA_DE = re.compile(rf"\b{_BENS}(?:\s+(?!(?:com|possui|tem|ha|contendo|sem|e|que|n[oa]s?)\b)\w+){{0,5}}?\s*,\s*(?:(?:atual|unica)\s+)?{_MORADIA}\s+(?=d[eoa]s?\s+(?:{_QUANTA_GENTE})(?:{_TERCEIRO}|{_DO_DONO})\b)")


def _le_moradia_de(frase: str, m: re.Match[str]) -> Optional[str]:
    lista = re.search(r"\b(?:com|possui|ha|tem|contendo|benfeitorias?|construc\w+)\b", frase[:m.start()]) or _RE_COMODOS.match(frase, m.end()) or _RE_BENFEITORIA_DESCRITA.search(frase, m.end())
    return None if lista or _do_lado(frase, m) else "a confirmar"


_LEITURAS_DE_MORADIA = (
    (_RE_MORA, _le_mora), (_RE_FICA, _le_fica), (_RE_OCUPA, _le_ocupa), (_RE_SERVE_DE_CASA, _le_serve_de_casa), (_RE_USA_COMO_CASA, _le_usa_como_casa),
    (_RE_TEM_A_POSSE, _le_posse), (_RE_EXPLORADO_POR, _le_explorado), (_RE_HA_GENTE, _le_ha_gente), (_RE_INSTALADO, _le_instalado), (_RE_CEDIDO, _le_cedido),
    (_RE_CAMPO, _le_campo), (_RE_MORADOR_DO_IMOVEL, _le_morador), (_RE_MORADIA_DE, _le_moradia_de))


def _dado_como_certo(frase: str, m: re.Match[str]) -> bool:
    """O verbo está numa oração que dá a moradia como certa ("... à casa onde mora o executado"), e a negação de antes é de outra coisa?"""
    certo = _RE_LUGAR_CERTO_ANTES.search(frase[:m.start()])
    if certo and certo.group("que") and m.re is not _RE_OCUPA:
        return False  # "não se vê no imóvel que o executado resida"
    # "não comprovou o executado que reside no imóvel": o "que" é o do verbo
    relata = certo and certo.group("alguem") and re.search(
        r"\b(?:constat|verific|apur|certific|comprov|prov|demonstr|inform|declar|diss|aleg|afirm|esclarec|sab|confirm|consta)\w*\s+(?:\w+\s+)?$", frase[:certo.start()])
    return bool(certo) and not relata


def _ponderar(frase: str, m: re.Match[str], estado: str) -> Optional[str]:
    """Negação, hipótese, dúvida e passado em volta do verbo que diz quem mora no imóvel."""
    antes, depois = frase[:m.start()], frase[m.end():]
    if re.search(r"\b(?:nao|nunca)\b", m.group(0)):
        return estado if _RE_RESSALVA_DE_GENTE.match(depois) else None
    if not _dado_como_certo(frase, m):
        ignora = _RE_IGNORA_O_RESTO.search(antes)
        if _RE_VERBO_NEGADO.search(antes) and not ignora or (m.re in (_RE_HA_GENTE, _RE_INSTALADO) or re.search(r"ndo$", m.group(0))) and _RE_NADA_HA.search(antes):
            return estado if _RE_RESSALVA_DE_GENTE.match(depois) else None  # "ninguém mora no imóvel, exceto o caseiro"
        if re.search(r",\s*$", antes) and (_RE_SEM_CERTEZA.search(sem_aparte := antes[:antes.find(",")] + " ") or _RE_VERBO_NEGADO.search(sem_aparte)):
            return "a confirmar"  # "não há prova de que o executado, segundo o oficial, reside ..."
        if _RE_SEM_CERTEZA.search(antes) and not ignora:
            return None
        if re.match(r"\W*quem\s+(?:\w+\s+){0,2}$", antes) and not _RE_E_ALGUEM.match(depois) and re.search(r"\b(?:e|sao)\s+(?:\w+\s+){1,3}\w+\W*$", depois):
            return "a confirmar" if not re.search(r"\be\s+(?:a\s+que|se|em|desde|qual|como|por|ha|quando|quant\w+)\b", depois) else None  # "quem reside no imóvel é Fulano de Tal"
        if _RE_QUEM_MORA.search(antes) and not (_RE_E_QUEM.search(antes) and not re.search(r"\b(?:foram|serao|sejam|deverao)\b", depois) or _RE_E_ALGUEM.match(depois)
                                                or _RE_RELATA_QUEM.search(antes) and re.search(r"\b(?:e|sao|era|eram)\s+\w", depois)):
            return None  # "certificar quem reside no imóvel"; "quem reside no imóvel é o caseiro" afirma
    if _RE_SE_HOUVER.match(depois):
        return None
    condicoes = list(_RE_SE_ANTES.finditer(antes))
    if condicoes and not re.search(r"[,;]", antes[condicoes[-1].end():]):
        return None
    if _RE_ENQUANTO.search(antes) or _RE_EM_TESE.search(frase) and not _RE_PARTE_DO_CASO.search(frase):
        return None
    if _RE_PODE.search(antes):
        return "a confirmar" if _RE_PARTE_DO_CASO.search(frase) or not _RE_GENTE_GENERICA.search(frase) else None
    if condicoes or _RE_GENTE_QUALQUER.search(antes) or _RE_TALVEZ.search(antes) or _RE_SO_ALEGADO.search(antes) or _ocupacao_resolvida(depois) or _RE_DESMENTIDO.match(depois):
        return "a confirmar"
    comeco = antes if _RE_CONDICAO_NO_COMECO.match(antes) else m.group(0).endswith("ndo") and not antes.strip()
    if comeco and _RE_CONSEQUENCIA.match(antes[antes.rfind(",") + 1:] + m.group(0) + depois):
        return "a confirmar"
    if m.groupdict().get("passado") and not (re.search(r"[iv]am?$", m.group(0).split()[0]) and _RE_VISTO.search(antes) and not _RE_ACABOU.search(frase)):
        return "a confirmar"
    return estado


_RE_DA_MATRICULA = re.compile(rf"\b{_BENS}\s+(?:(?:d[ao]|objeto|matriculad[oa]|sob|n[oa])\s+){{1,3}}(?:matricula\s+)?(?:sob\s+)?(?:o\s+)?(?:n\S{{0,2}}\s*)?(?P<n>\d[\d.]{{2,}})")
_RE_NUMERO_DE_MATRICULA = re.compile(r"\bmatriculas?\s+(?:\w+\s+)?(?:n\S{0,2}\s*)?(\d[\d.]{2,})")


def _de_outra_matricula(frase: str, documento: str) -> bool:
    """"Reside no imóvel da matrícula nº 99.999", num texto que só aí cita esse número e cita o de outra."""
    citada = "matricul" in frase and _RE_DA_MATRICULA.search(frase)
    if not citada:
        return False
    numeros = [x.replace(".", "") for x in _RE_NUMERO_DE_MATRICULA.findall(documento)]
    numero = citada.group("n").replace(".", "")
    return numeros.count(numero) < 2 and any(x != numero for x in numeros)


def moradia_declarada(n: str, documento: str = "") -> list[tuple[int, str]]:
    """O que o texto (minúsculo, sem acento) diz com verbo de moradia ou de posse: ``(posição, estado)``.

    Estado "ocupado" quando afirma que alguém mora no imóvel, ou o ocupa ("o executado reside no imóvel", "posseiros ocupam a
    área", "serve de moradia ao caseiro"); "a confirmar" quando supõe, conta do passado ou não deixa claro se o lugar é o imóvel.
    ``documento`` é o texto inteiro de que ``n`` é parte, para reconhecer o imóvel de outra matrícula.
    """
    achados = [(m.start(), "a confirmar") for m in _RE_GENTE_NAO_IDENTIFICADA.finditer(n)
               if re.search(rf"{_NAO_FOI_POSSIVEL}\s+$", n[max(0, m.start() - 60):m.start()])]
    n = _RE_ABREVIATURA.sub(r"\1 ", sem_formulas(n))
    fins = [m.start() for m in _RE_FIM_DE_FRASE.finditer(n)]
    afirmadas: set[int] = set()  # frases que já afirmaram: nada muda com o que vem depois nelas
    for padrao, ler in _LEITURAS_DE_MORADIA:
        lidas: dict[tuple[str, int], Optional[str]] = {}  # o mesmo trecho repetido é lido uma vez só
        for verbo in padrao.finditer(n):
            i = bisect_left(fins, verbo.start())
            if i in afirmadas:
                continue
            comeco = fins[i - 1] + 1 if i else 0
            # "... duas casas: na primeira reside o executado": o lugar está antes dos dois-pontos
            if i and n[fins[i - 1]] == ":" and _RE_VOLTA_AO_LUGAR.search(n, comeco, verbo.end()):
                comeco = fins[i - 2] + 1 if i > 1 else 0
            ini = max(verbo.start() - 250, comeco)
            fim = min(verbo.end() + 200, next((f for f in fins[i:i + 3] if f >= verbo.end()), len(n)))
            frase = n[ini:verbo.start()].replace(":", ";") + n[verbo.start():fim]
            onde = verbo.start() - ini
            if (frase, onde) not in lidas:
                m = padrao.search(frase, onde)
                estado = ler(frase, m) if m and m.start() == onde else None
                lidas[frase, onde] = estado and _ponderar(frase, m, estado)
            estado = lidas[frase, onde]
            resposta = _RE_RESPOSTA.match(n, fim) if estado else None
            if resposta and not resposta.group("sim"):  # "O executado reside no imóvel?"
                estado = None if resposta.group("nao") else "a confirmar"
            if estado == "ocupado" and _de_outra_matricula(frase, documento or n):
                estado = "a confirmar"
            if estado:
                achados.append((verbo.start(), estado))
                if estado == "ocupado":
                    afirmadas.add(i)
    return sorted(achados)


# -- pergunta, campo e formulário de marcar: o que vale é a resposta --
# os três são lidos antes do texto corrido. O que foi lido sai do texto (as posições não mudam), para o rótulo "Imóvel desocupado" e a
# pergunta "O imóvel está ocupado?" não passarem por afirmação
_FORA = "\ue000"  # nem palavra nem espaço: o que sobra dos dois lados não se junta
_VAZIO = (r"(?:desocupad[oa]s?|desabitad[oa]s?|vazi[oa]s?|vag[oa]s?(?!\s+(?:de|para)\s+(?:\w+\s+)?(?:garage|carro|auto|veicul|estacion))|livres?\s+(?:e\s+desembaracad[oa]s?\s+)?de\s+(?:quaisquer\s+|qualquer\s+)?"
          r"(?:pessoas|ocupantes|ocupac(?:ao|oes)|moradores|invasores|posseiros)(?:\s+e\s+(?:de\s+)?(?:coisas|bens))?)")
_RE_ASSUNTO = re.compile(
    rf"\b(?:(?P<vazio>{_VAZIO})|(?P<ocupado>ocupad[oa]s?|ocupac(?:ao|oes)|ocupantes?|morador(?:es)?|habitad[oa]s?)|"
    r"(?P<tomado>invas(?:ao|oes)|invadid[oa]s?|invasor(?:es)?|posseir[oa]s?|(?:locad|alugad|arrendad)[oa]s?))\b")
# "ocupado por terceiros? Não." nega os terceiros; em "ocupado? por quem?", o "por" é da pergunta
_RE_ASSUNTO_COM_QUEM = re.compile(r"\b(?:por|pel[oa]s?)\s+(?!quem\b|qual\b|quais\b|que\b|alguem\b)\w|\b(?:irregular|indevid|clandestin|ilega)")
_RE_ASSUNTO_ALHEIO = re.compile(r"\bocupac(?:ao|oes)\s+(?:do\s+solo|profissional)\b|\b(?:taxa|indice|coeficiente|uso\s+e)\s+(?:de\s+)?ocupacao\b")
# "quem ocupa o imóvel?", "por quem é ocupado?", "quem são os ocupantes?"
_RE_PERGUNTA_QUEM = re.compile(
    r"\bquem\s+(?:\w+\s+){0,2}?(?:ocup|resid|mora\b|moram\b|habit|viv|explor|det[ei]m\s+a\s+posse|esta\s+na\s+posse)|"
    rf"\bquem\s+(?:e|sao|seriam?)\s+[oa]s?\s+(?:(?:atua(?:l|is)|eventuais)\s+)?{_GENTE}|\bpor\s+quem\s+[^?.;]{{0,40}}?\b(?:ocupad|habitad|explorad)|"
    rf"\bqua(?:l|is)\s+(?:sao\s+|e\s+)?[oa]s?\s+(?:atua(?:l|is)\s+)?{_GENTE}")
# a pergunta que vem colada na primeira: "Por quem?", "Em caso positivo, a que título?"
_MAIS_PERGUNTA = (r"(?:\s*(?:e\s+)?(?:por\s+quem|a\s+que\s+titulo|desde\s+quando|(?:em\s+)?caso\s+(?:positivo|afirmativo)|se\s+(?:sim|positiv\w+|afirmativ\w+|"
                  r"ocupado|houver)|quem|quantas\s+pessoas|ha\s+quanto\s+tempo|em\s+que\s+condic\w+|sob\s+que\s+titulo|qual\s+o\s+titulo|sendo\s+positiv\w+|"
                  r"sendo\s+afirmativ\w+)\b[^?.\n|]{0,120}[?.])*")
# "Resposta:", "R.:", "Resp.:", "RESPOSTA - SIM", "Resposta do perito:", "O perito responde que"
_ROTULO_DE_RESPOSTA = (r"(?:\br(?:esp(?:osta)?)?(?:\s+(?:d[oa]|aos?|a)\s+(?:\w+\s+){0,2}?\w+)?(?:\s+(?:n\S{0,2}\s*)?\d{1,3})?\s*(?:[.:)]+|-)[\s.:-]*|"
                       r"\bresposta\s+(?=(?:sim|nao)\b)|\br\w{0,8}\s*[.:]\s*|"
                       r"\b(?:[oa]\s+)?(?:sr\S?\s+)?perit[oa]\s+(?:respond|inform|afirm|esclarec)\w+\s+que\s+)")
_ANTES_DA_RESPOSTA = (r"(?P<antes>(?:atualmente|hoje|presentemente|de\s+fato|efetivamente|(?P<duvida>aparentemente|ao\s+que\s+(?:tudo\s+)?(?:consta|indica|parece)|"
                      r"pelo\s+que|segundo|conforme|de\s+acordo)|(?:no|ate\s+o|neste)\s+(?:presente\s+)?momento|na\s+(?:data|vistoria|diligencia|visita)|por\s+ocasiao|"
                      r"quando\s+d[ao])\b[^.;?!\n|:]{0,60}?[\s,]+)?")
_FIM_DO_CAMPO = r"(?=\s*(?:$|[.,;:|)\]\n(\[/]|[-\u2013]\s))"
_RE_RESPONDE = re.compile(
    rf"{_ANTES_DA_RESPOSTA}(?:(?P<sim>(?:sim|com\s+certeza|positiv[oa]|afirmativ[oa]|parcial(?:mente)?|em\s+parte)\b|(?:s|esta|encontra-se){_FIM_DO_CAMPO})|"
    rf"(?:ainda\s+(?=nao\b))?(?P<nao>nao(?:\s+(?:ha|existem?|esta|estao|se\s+encontra|encontra-se|possui|tem|houve|mais))?{_FIM_DO_CAMPO}|(?:nao|negativ[oa])\b|n{_FIM_DO_CAMPO}))")
# o "não" que abre outra oração ("não houve acesso", "não sei informar", "não definida") não é a resposta; o que ela diz é lido à parte
_RE_NAO_DE_OUTRA_ORACAO = re.compile(
    r"\s+(?:(?:se|me|nos|lhe|ha|havia|houve|e|era|foi|foram|esta|estao|estava|estavam|sera|serao|sei|sabe\w*|soub\w+|tem|tenho|temos|teve|tiv\w+|"
    r"pod\w+|pud\w+|consegu\w+|const\w+|existe\w*|encontr\w+|localiz\w+|dispo\w+|obtiv\w+|fic\w+|rest\w+|obstante|disponive(?:l|is)|aplicave(?:l|is)|conclusiv\w+|"
    r"clar[oa]|permit\w+|aceit\w+|dev\w+|da|deu|cabe\w*|possu\w+|ainda|sendo|tendo|havendo)\b|(?!(?:estado|lado|validade|cidade|unidade|saldo|mercado)\b)"
    r"\w+(?:(?:ad|id|vist|feit|post)[oa]s?|ou|aram|eram|iram|ei|amos|emos|imos|[ai]vel|[ai]veis|ando|endo|indo|a\s+ser)\b)")
# "Imóvel ocupado: não financiável": o "não" é de outra qualidade do imóvel, e o rótulo continua valendo
_RE_NAO_E_OUTRA_QUALIDADE = re.compile(r"nao[ \t]+(?!(?:disponive|aplicave|verificave|possive|localizave|identificave|acessive)(?:l|is)\b)\w+[ai]ve(?:l|is)\b")
# depois do "não", sem pontuação, o campo seguinte: "Ocupado: Não Matrícula: 12.345"
_RE_OUTRO_CAMPO = re.compile(
    r"\s+(?:(?:matriculas?|areas?|valor|lances?|lotes?|cidade|municipio|uf|endereco|processo|tipo|situacao|data|leilao|avaliacao|financiamento|aceita|fgts|quesito|"
    r"comarca|vara|bairro|cep|cartorio|praca|descricao|observac\w+|obs|n\S{0,2})\b|\d|(?:[\w./]+\s+){0,3}[\w./()]+\s*:)")
# o mesmo, quando nem os dois-pontos ligam o "não" ao rótulo: só nome de campo que não se nega ("não financiável", "não aceita visita",
# "não 100% quitado" falam de outra coisa)
_RE_CAMPO_SEGUINTE = re.compile(
    r"\s+(?:matriculas?|areas?|valor|lances?|lotes?|cidade|municipio|uf|endereco|processo|tipo|situacao|data|leilao|avaliacao|quesito|comarca|vara|bairro|cep|cartorio|"
    r"praca|descricao|observac\w+|obs|(?:financiamento|fgts|debitos?|onus)\s*:)(?!\w)")
_RE_SEM_INFORMACAO = re.compile(
    r"\bnao\s+(?:houve|foi\s+possivel|se\s+(?:sabe|pode)|ha\s+(?:como|elementos?|informac|dados)|tiv|consegu|pud|sei|soub|temos|tenho)|\bsem\s+(?:acesso|informac|condic|elementos)|"
    r"\bmas\s+nao\s+(?:entr|vi\b|verific|confirm|vistori|visit)|\bprejudicad|\bimpossi(?:vel|bilidade)")
_ALGUEM = rf"(?:{_TERCEIRO}|{_DO_DONO})\b"
_RE_ALGUEM_OU_BEM = re.compile(rf"\b(?:{_ALGUEM}|{_BEM_OU_CASA}\b|ocupad|{_TOMADO}|resid|mora[mn]?\b|habit|parte\b|area\b|pel[oa]s?\b|por\b)")
_RE_GENTE_NA_RESSALVA = re.compile(rf"\b(?:{_ALGUEM}|ocupad|{_TOMADO}|residem?|moram?\b|habitam?\b|acampa|ocupacao|{_GENTE})")
_RE_NAO_E_POR_QUEM = re.compile(r"\b(?:mas|porem|e\s+sim|sendo|e)\s+(?:sim\s+)?(?:por|pel[oa]s?)\s")
_RE_ESTA_TOMADO = re.compile(rf"\b(?:ocupad[oa]s?|{_TOMADO}|residem?|moram?|habitam?|dormem?|vivem?)\b")
_RE_MAS = re.compile(r"\b(?:mas|porem|contudo|entretanto|todavia|embora|no\s+entanto|apesar|havendo|existindo|ha|existem?)\b")
_RE_SO_ISTO = re.compile(r"(?:apenas|somente|so|unicamente|exclusivamente|tao\s+somente)\b")


# o que pode vir colado no "não" que responde: quem, onde, quando, a ressalva, outro campo. Outra palavra ("não recebi", "não fui", "não vi")
# faz do "não" o começo de outra oração
_RE_SEGUE_A_RESPOSTA = re.compile(
    rf"\s*(?:$|[^\w\s]|\d|(?:por|pel[oa]s?|exceto|salvo|ressalv\w*|afora|fora|tirando|exclu\w+|apenas|somente|so|unicamente|exclusivamente|mas|porem|contudo|todavia|entretanto|e\s+sim|embora|"
    rf"atualmente|hoje|presentemente|mais|no\s+momento|n[oa]s?|nest[ea]|ness[ea]|ate|em|desde|quando|conforme|segundo|d[eoa]|com\s+(?:ressalva|excecao)|pois|porque|ja\s+que|"
    rf"(?:total|integral|completa|inteira|plena|parcial|aparente|provavel|possivel)mente|tod[oa]|[oa]s?\s+(?:{_BENS}|{_CASA}|local)|{_BENS}|vazi[oa]|vag[oa]|livre|desocupad[oa]|desabitad[oa]|fechad[oa]|abandonad[oa]|"
    rf"ninguem|nenhum\w*|sem|sr\S*|excelencia|senhor\w*|sim|nao|resposta|quesito)\b)")


def _nao_abre_outra_oracao(n: str, responde: re.Match[str], original: str = "") -> bool:
    """O "não" achado por ``_RE_RESPONDE`` é o começo de "não houve acesso", "não informado", "não recebi", e não a resposta?"""
    trecho = n[responde.start("nao"):responde.start("nao") + 60]
    if re.match(r"nao\s+(?:ha|havia|existe|mora|reside|vive)\s+(?:mais\s+)?ninguem\b", trecho):
        return False
    if re.match(_EM_BRANCO, trecho):
        return True
    if re.match(r"nao[ \t]*\n", trecho):  # sozinho na linha, o "não" responde, salvo se a linha de baixo continua a frase
        return bool(_RE_SEM_INFORMACAO.match(trecho)) or _continua_embaixo(n, responde.end(), original)
    if responde.group("nao") != "nao":
        return False
    if _RE_NAO_DE_OUTRA_ORACAO.match(n, responde.end()):
        return True
    return not (_RE_SEGUE_A_RESPOSTA.match(n, responde.end()) or _RE_OUTRO_CAMPO.match(n, responde.end()) or original and re.match(r"\s+[A-Z\u00c0-\u00dd]", original[responde.end():responde.end() + 20]))


_RE_LINHA_DE_BAIXO = re.compile(r"[ \t]*\n(?P<vazia>[ \t]*\n)?\s*(?P<linha>[^\n]*)(?:\n\s*(?P<outra>[^\n]*))?")
# a linha de baixo que já é outro campo: nome de campo, número de item, ou rótulo com a própria resposta
_RE_LINHA_DE_CAMPO = re.compile(
    r"(?:\W|\d|(?:matriculas?|areas?|valor|lances?|lotes?|cidade|municipio|uf|estado|endereco|processo|tipo|situacao|data|leilao|avaliacao|financiamento|fgts|quesito|comarca|vara|bairro|cep|cartorio|praca|"
    r"descricao|observac\w+|obs|debitos?|onus|penhoras?|matricula|benfeitorias?|edital|modalidade|comitente|leiloeir[oa]|car|ccir|itr|iptu|nirf|"
    rf"(?:[oa]s?\s+)?{_BENS})\b|[^\n]*[:|?]|[^\n]*\b(?:sim|nao)\W*$)")
_RE_SO_RESPOSTA = re.compile(r"(?:sim|nao|s|n|r\$.*|\d.*)\W*$")


def _continua_embaixo(n: str, pos: int, original: str = "", sem_rotulo: bool = False) -> bool:
    """O "não" que fecha a linha é o começo do que está na linha de baixo ("Não<linha>serão aceitas visitas")?

    Com maiúsculas e minúsculas, a linha de baixo que começa por minúscula continua a frase. Em texto todo em maiúsculas não há esse
    sinal: ``sem_rotulo`` pede que a linha de baixo seja reconhecida como outro campo, e na dúvida o "não" não responde.
    """
    m = _RE_LINHA_DE_BAIXO.match(n, pos)
    if not m or m.group("vazia") is not None or not m.group("linha").strip():
        return False
    linha, outra = m.group("linha").strip(), (m.group("outra") or "").strip()
    if _RE_NAO_QUEBRADO.match(n, pos):
        return True
    if not original:
        return False
    de_cima, desta = original[max(0, pos - 3):pos], original[m.start("linha"):m.end("linha")].strip()
    if desta[:1].islower():
        return not (_RE_SO_RESPOSTA.match(outra) or re.match(r"[^\n]{0,40}(?::|\b(?:sim|nao)\W*$)", linha))
    return sem_rotulo and de_cima.isupper() and desta.isupper() and not (_RE_LINHA_DE_CAMPO.match(linha) or _RE_SO_RESPOSTA.match(outra))


# "Não. Exceto pelo caseiro", "Não, afora o caseiro", "Não, com ressalva do caseiro"
_RESSALVA_DA_RESPOSTA = (
    rf"(?:{_RESSALVA}|\b(?:ressalvad[oa]s?|ressalvando(?:-se)?|com\s+(?:a\s+)?ressalva|afora|fora(?=\s+(?:[oa]s?|uma?|pel[oa])\s)|tirando|excluid[oa]s?|excluindo(?:-se)?|excetuando(?:-se)?|descontad[oa]s?|"
    r"com\s+(?:a\s+)?excecao|a\s+excecao|desconsiderad[oa]s?)\b)")
_RE_RESSALVA_A_SEGUIR = re.compile(
    rf"(?:\s*[.;]+|[ \t]*\n|\s*\u2026)\s*(?={_RESSALVA_DA_RESPOSTA}|(?:aparentemente|provavelmente|possivelmente|ao\s+que|apenas|somente|mas|porem|contudo|entretanto|todavia|no\s+entanto)\b|(?:ha|existem?|havia)\s*,?\s*(?:porem|contudo|entretanto|todavia|no\s+entanto|apenas|somente)\b)")
# "Não, aparentemente", "Não, ao que parece"
_RE_DUVIDA_NO_FIM = re.compile(
    r"[^,.;]{0,30}?,?\s*\b(?:aparentemente|provavelmente|possivelmente|supostamente|talvez|ao\s+que\s+(?:tudo\s+)?(?:parece|consta|indica)|pelo\s+que\s+(?:consta|parece|se)|parece\b|"
    r"em\s+tese|em\s+principio|cre(?:io|mos)|acredit\w+|presum\w+|sem\s+(?:certeza|confirmac\w+)|(?:segundo|conforme)\s+(?:\w+\s+)?(?:vizinh|relat|terceir|boat))")


def _resto_da_resposta(n: str, pos: int) -> str:
    """O que a resposta ainda diz depois do "sim" ou do "não": vai até o fim da oração ou da linha em que o "não" ficou sozinho.

    A ressalva que abre a frase seguinte ("Não. Exceto pelo caseiro") ainda é da resposta.
    """
    ressalva = _RE_RESSALVA_A_SEGUIR.match(n, pos)
    if ressalva:
        pos = ressalva.end()
    elif re.match(r"[ \t]*\n", n[pos:pos + 20]):
        return ""
    return re.match(r"(?:[^.;?!|]|\.(?=\S)){0,200}", n[pos:pos + 200]).group(0).replace("\n", " ").lstrip(" ,:-\u2013()")


def _pela_resposta(assunto: str, sim: bool, resto: str) -> Optional[str]:
    """O que o "sim" ou o "não", com a ressalva que o segue, diz do imóvel. ``assunto``: "ocupado", "vazio" ou "tomado"."""
    ressalva = re.search(rf"(?:^|(?<=[\s,])){_RESSALVA_DA_RESPOSTA}(?P<vazia>{_RESSALVA_VAZIA})?(?P<quem>.*)", resto, re.S)
    if ressalva and ressalva.group("vazia") is not None:  # "não, exceto por alguns móveis velhos" não aponta ninguém; "... do executado", sim
        if not sim and assunto == "ocupado" and re.search(rf"\b{_ALGUEM}", ressalva.group("quem")[:60]):
            return "a confirmar"
        ressalva = None
    if sim and assunto != "vazio":
        if re.search(r"\bcontrat|\bvigen", resto) is None and re.search(r"\b(?:ate\s+(?:\w+\s+de\s+)?(?:19|20)\d\d|no\s+passado|ja\s+(?:retirad|removid|desocup|sai)\w*)", resto):
            return "a confirmar"
        if _ocupado_por_uso(" " + resto):
            return "duvidoso"  # "sim, com pastagem"
        return "ocupado"
    if _RE_SEM_INFORMACAO.search(resto):
        return None
    mas = _RE_MAS.search(resto)
    com_gente = mas and _RE_GENTE_NA_RESSALVA.search(resto, mas.end())
    com_gente = com_gente and not re.search(r"\b(?:nao|sem|nem|nenhum\w*|ninguem)\b", resto[mas.start():com_gente.start()])
    if sim and re.match(r"parcial|em\s+parte", resto):
        return "a confirmar"
    if sim:  # "Desocupado: sim, exceto a casa do caseiro"
        return "a confirmar" if ressalva or com_gente else None if _RE_DUVIDA_NO_FIM.match(resto) else "desocupado"
    if assunto == "vazio":
        return "ocupado"
    if re.match(r"(?:total|integral|completa|inteira|plena)mente\b|(?:de|por|em)\s+(?:todo|completo|sua\s+totalidade)\b|tod[oa]\b", resto):
        return "a confirmar"  # "não totalmente"
    if re.match(r"(?:por|pel[oa]s?)\b", resto):  # "não pelo executado, mas por terceiros"
        return "ocupado" if _RE_NAO_E_POR_QUEM.search(resto) else None
    if ressalva:
        return "ocupado" if _RE_ALGUEM_OU_BEM.search(ressalva.group("quem")[:100]) or re.search(r"\b(?:mas|sim)\b", ressalva.group(0)[:10]) else "a confirmar"
    if _RE_SO_ISTO.match(resto):  # "não, apenas pelo caseiro"; "não, apenas pasto" não diz quem há
        if re.search(rf"\b(?:{_ALGUEM}|(?:por|pel[oa]s?)\s)", resto[:100]):
            return "ocupado"
        return "a confirmar" if re.search(rf"\b{_BEM_OU_CASA}\b", resto[:60]) else None  # "não, somente a casa dos fundos"
    if com_gente:
        return "a confirmar"  # "não, mas o caseiro dorme no local"; se a oração afirma por si, a leitura do texto corrido diz
    tomado = _RE_ESTA_TOMADO.search(resto)
    if tomado and not re.search(r"\b(?:nao|sem|nem|nenhum\w*|ninguem|nunca)\b[^,;]*$", resto[:tomado.start()]):
        return "a confirmar"  # "não, está arrendado"
    # "não, os ocupantes são os próprios executados": a resposta ainda fala de gente, e não a nega
    gente = re.search(rf"\b(?:{_GENTE}|{_ALGUEM})", resto)
    if gente and not re.search(r"\b(?:nao|sem|nem|nenhum\w*|ninguem|nunca|ausencia|inexist\w+)\b[^,;]*$", resto[:gente.start()]) and not _terminou("," + resto) and not re.match(
            r"(?:conforme|segundo|de\s+acordo)\b", resto) and not re.match(r"[^,;]{0,40}?\s(?:nao|ja|saiu|sairam|mudou|mudaram|deixou|deixaram|desocupou|desocuparam|(?:foi|foram)\s+(?:retirad|removid|despejad))\b", resto[gente.end():]):
        return "a confirmar"
    return None if assunto == "tomado" or _RE_DUVIDA_NO_FIM.match(resto) else "desocupado"


def _assunto(rotulo: str) -> tuple[Optional[str], Optional[re.Match[str]]]:
    """De que trata a pergunta ou o rótulo: "ocupado", "vazio", "tomado" (negar não diz que está vazio), "ambos" ou "fora" (é do vizinho)."""
    achados = list(_RE_ASSUNTO.finditer(rotulo))
    if not achados or _RE_ASSUNTO_ALHEIO.search(rotulo):
        return None, None
    m = achados[0] if len(achados) == 1 else next((a for a in achados if a.lastgroup != "tomado"), achados[0])
    tipos = {a.lastgroup for a in achados}
    antes, depois = rotulo[:m.start()], rotulo[m.end():].rstrip(" ?:")
    if _nao_e_do_imovel(m.group(0), antes, depois) or m.lastgroup == "ocupado" and _por_construcao(depois):
        return "fora", m
    if {"vazio", "ocupado"} <= tipos and m.lastgroup == "vazio" and not any(
            a.lastgroup != "vazio" and not re.search(r"\b(?:sem|nem|nao\s+ha|livre\s+de)\s+(?:\w+\s+)?$", rotulo[:a.start()]) for a in achados):
        return "vazio", achados[-1] if achados[-1].lastgroup == "vazio" else m  # "desocupado e sem moradores?"
    if {"vazio", "ocupado"} <= tipos:
        return "ambos", m
    if m.lastgroup == "ocupado" and (_RE_ASSUNTO_COM_QUEM.search(rotulo, m.start()) or re.search(r"\b(?:foi|foram|possu\w+|tem|sera)\s+\w", depois)):
        return "tomado", m
    return m.lastgroup, m


# entre "Imóvel ocupado" e a resposta, outro nome de campo ou outra pergunta: a resposta é dele ("Imóvel ocupado - Aceita FGTS? Não")
_RE_NOME_DE_OUTRO_CAMPO = re.compile(
    r"(?<!\bou)(?<!\bpor)(?<!\bpel[oa])(?<!\bpel[oa]s)\s(?P<campo>(?:aceit|permit|financ|parcel|debit|divida|hipotec|gravam|georref|restric|ambienta|regulariz|escritur|documentac|averba|benfeitor|tribut|licenc|licenciad|outorg|"
    r"visitac|quitad)\w*|visitas?\s+\w+|(?:possui|possuem|tem|ha|existem?|havendo|qual|quais|quanto|fgts|onus|penhoras?|energia|agua|luz|esgoto|internet|iptu|itr|condominio|car|ccir|vagas?|"
    r"garage(?:m|ns)|piscina|sede|acesso|posso|podemos|consigo|devo|preciso|quero|e\s+possivel|da\s+para|poco|taxas?|multas?|comissao|desconto|propostas?|lances?|matriculas?|reserva|nascente|cercad[oa]|a\s+vista|pode(?:-se)?)\b)(?!\s+(?:\w+\s+){0,2}?(?:ocup|morad|invas|posseir|terceir))")
_RE_QUANDO_FOI_VISTO = re.compile(r"\b(?:na|no|ate|a|quando|por|em)\s+(?:(?:a|o|d[aoe]|data|dia|ato|auto|epoca|tempo|momento|ocasiao|atual|ultima|presente|lavratura)\s+){0,5}(?:vistoria|visita|diligencia|avaliacao|penhora|pericia|leilao|constatacao|citacao|intimacao|arrematacao|imissao|matricula)\b")
_RE_SEPARA_CAMPOS = re.compile(r"\s*(?:[,;|(/]|\s[-\u2013]\s|(?<=\s)com\s|(?<=\s)e\s+com\s)")
_RE_MESMA_PERGUNTA = re.compile(
    rf"[\s,;|(/-]*(?:(?:(?:por|pel[oa]s?|com\s+ou\s+sem|ainda\s+que|mesmo\s+que|inclusive|seja|a\s+qualquer|a\s+que|se|caso|atualmente|hoje|sim|nao|no\s+momento|marc\w+|assinal\w+)\b|"
    rf"[^,;|]{{0,40}}?{_RE_ASSUNTO.pattern.replace('?P<vazio>', '?:').replace('?P<ocupado>', '?:').replace('?P<tomado>', '?:')})|[\s?:.)-]*$)")
_RE_PERGUNTA_COM_VERBO = re.compile(r"\b(?:esta|estao|encontra[m]?|acha[m]?|ha|havia|existem?|possui|tem|foi|foram|e|estava)(?:-se)?\s+(?:\w+\s+){0,4}$|(?<![-\w])se\s")

# o verbo que faz do trecho uma oração, e não um título: qualquer forma de estar, ficar ou permanecer, o futuro, e quem encontrou, deixou ou entregou
_RE_VERBO_NA_PERGUNTA = re.compile(
    r"\b(?:estava[m]?|estiveram|esteve|encontrava[m]?|achava[m]?|permanec\w+|continu(?:a|am|ou|aram|ava|avam)|fic(?:a|am|ou|aram|ara|arao|ava|avam)|segu(?:e|em|iu|iram|ia|iam)|mant(?:em|eve|iveram|inha|inham)|rest(?:a|ou|aram)|"
    r"sera|serao|seria|era|eram|sao|vai|vao|trata|encontr(?:ou|aram)|ach(?:ou|aram)|deix(?:a|ou|aram)|entreg\w+|devolv\w+|receb\w+|restitu\w+|vend(?:e|em|eu|ido|ida|idos|idas)|constat\w+|verific\w+|confirm\w+|inform\w+|diz|dizem|"
    r"atest\w+|certific\w+|declar\w+|afirm\w+|relat\w+|consta|constou)\b")


# o que pode vir entre "Imóvel ocupado" e a resposta sem mudar de campo: por quem, quando, a que título. Outra palavra é nome de outro campo
# ("Imóvel ocupado Poço artesiano ( ) Sim (x) Não")
_RE_AINDA_O_MESMO_CAMPO = re.compile(
    rf"(?:[\s,;:?.()/|*_\u2013-]|(?:{_ALGUEM}|{_BENS}|{_GENTE}|{_RE_ASSUNTO.pattern.replace('?P<vazio>', '?:').replace('?P<ocupado>', '?:').replace('?P<tomado>', '?:')}|x+|[a-z]+mente|atua(?:l|is)|hoje|agora|"
    r"irregular(?:es)?|(?<=ocupacao )regular|(?<=ocupantes )regulares|[oa]s?|uma?s?|outr\w+|algum\w*|alguem|quem|que|qua(?:l|is)(?:quer)?|(?:(?<=que )|(?<=qual )|(?<= a )|(?<=com )|(?<=sem ))titulos?|por|pel[oa]s?|d[eoa]s?|n[oa]s?|em|a[os]?|ao|com|sem|sob|e|ou|e/ou|se|caso|ainda|mesmo|seja|esteja|inclusive|(?:(?<=com )|(?<=sem )|(?<=por )|(?<= ou )|(?<=de ))(?:contratos?|autorizac\w+|posse|uso)|"
    r"total|parcial|parte|momento|data|presente|sim|nao|quesito|resposta|resp|r|marque|marcar|assinale|assinalar|informar|informe|opcao|sr|sra|senhor\w*|seu|sua|seus|suas|propri\w+|antig\w+|ex|atuais)(?![\w]))*")


# quando, onde, de quê e segundo quem: o que segue "desocupado" e ainda é da mesma pergunta ("no ato da penhora", "após a reintegração de posse",
# "de pessoas e coisas", "há mais de um ano")
_RE_COMPLEMENTO_DO_VAZIO = re.compile(
    r"[\s,;:(/|\u2013-]*(?:a\s+epoca|ao\s+tempo|a[os]?|aos|n[oa]s?|nest[ea]|ness[ea]|em|de|d[oa]s?|d?est[ea]|desde|ate|apos|antes|durante|depois|quando|enquanto|logo|ainda|ja|hoje|agora|por|pel[oa]s?|conforme|"
    r"segundo|consoante|mediante|perante|sob|com|sem|e|ou|para|mesmo|livre|limpo|pronto|inclusive|tal\s+como|como|\w+mente|quest\w+|"
    r"ha\s+(?:\d|mais|menos|cerca|muit|algu|pouc|quant|tempo|(?:\w+\s+){0,2}(?:anos?|mes|meses|dias|semanas|decadas?)\b))\b")
# verbo ou nome de campo que abre outra pergunta ("aceita FGTS", "há débitos", "posso visitar", "o banco desocupa")
_RE_ABRE_OUTRA_PERGUNTA = re.compile(
    r"[\s,;:(/|\u2013-]*(?:[oa]s?\s+(?:\w+\s+){1,3}?(?:esta|e|tem|possui|desocup\w+|entrega|garante|fica|pode|sera|vai|paga|arca|aceita|permite|financia|faz|cobra)\b|e\s+(?:possivel|permitid|financi|parcel|regular)\w*|sera|esta|foi|(?:aceit|permit|financ|parcel|inclu|precis|necessit|vend|pag|cobr)\w*)\b")
# "Imóvel desocupado, com energia elétrica? Não": depois da vírgula, o que o imóvel tem
_RE_COM_O_QUE_TEM = re.compile(r"\s*[,;|]\s*(?:com|e)\s+(?:energia|agua|luz|rede|poco|acude|piscina|curral|casa|sede|escritura|matricula|registro|cercas?|garagem|acesso|internet|pomar|pasto|benfeitorias?)\b")


def _segue_o_vazio(rotulo: str, termo: re.Match[str]) -> Optional[int]:
    """Em "Imóvel desocupado - Aceita FGTS", onde começa a outra pergunta; ``None`` se tudo é a mesma; -1 se não se sabe.

    "Desocupado" nunca nasce do "não" que responde a pergunta que usa a palavra: só sai da pergunta o que se reconhece como outra.
    """
    desde = termo.end()
    entre = rotulo[desde:]
    if not re.search(r"\w\w", entre):
        return None
    com_verbo = _RE_PERGUNTA_COM_VERBO.search(rotulo[:termo.start()]) or _RE_VERBO_NA_PERGUNTA.search(rotulo[:termo.start()])
    for m in re.finditer(r"\s*[,;|(/\n]\s*|\s[-\u2013]\s", entre):
        resto = entre[m.start():]
        if re.search(r"\w\w", resto) and (_RE_ABRE_OUTRA_PERGUNTA.match(resto) or not com_verbo and _RE_COM_O_QUE_TEM.match(resto) or _RE_NOME_DE_OUTRO_CAMPO.match(" " + resto.lstrip(" ,;:|(/\n-\u2013")) or (
                not com_verbo and not re.match(r"\s*,", resto) and not _RE_COMPLEMENTO_DO_VAZIO.match(resto))):
            return desde + m.start()
    if com_verbo or _RE_COMPLEMENTO_DO_VAZIO.match(entre):
        return None
    campo = _RE_NOME_DE_OUTRO_CAMPO.search(entre)
    return desde + campo.start() if campo else -1


def _sem_saber_de_quem_e(sim: bool) -> Optional[str]:
    """"Imóvel desocupado Churrasqueira? Não": não se sabe se o "não" é do "desocupado"; na dúvida, não se cala."""
    return None if sim else "entrega negada"


def _onde_comeca_outro_campo(rotulo: str) -> Optional[int]:
    """Posição, no rótulo ou na pergunta, em que a menção à ocupação acaba e outro campo começa ("Imóvel ocupado - Aceita FGTS").

    ``rotulo`` com as quebras de linha; -1 se o que segue "desocupado" não se reconhece.
    """
    termos = list(_RE_ASSUNTO.finditer(rotulo))
    if not termos:
        return None
    desde = termos[-1].end()
    if termos[-1].lastgroup == "vazio":
        return _segue_o_vazio(rotulo, termos[-1])
    rotulo = rotulo.replace("\n", " ")
    entre = _RE_QUANDO_FOI_VISTO.sub(lambda m: "x" * len(m.group(0)), rotulo[desde:])
    campo = _RE_NOME_DE_OUTRO_CAMPO.search(entre)
    com_verbo = _RE_PERGUNTA_COM_VERBO.search(rotulo[:termos[-1].start()]) or _RE_VERBO_NA_PERGUNTA.search(rotulo[:termos[-1].start()])
    separa = None if com_verbo else _RE_SEPARA_CAMPOS.search(entre)
    if com_verbo and (virgula := re.search(r"[,;]\s*(?=\w)", entre)):  # "O imóvel está ocupado, o banco desocupa? Não"
        mesmo = _RE_AINDA_O_MESMO_CAMPO.match(entre, virgula.start()).end()
        if re.match(r"\w", entre[mesmo:]) and not re.search(r"\b(?:por|pel[oa]s?|na|no)\b", entre[virgula.start():mesmo]) and not re.search(r"\b(?:por|pel[oa]s?)\b[^,;]*,$", entre[:virgula.end()].rstrip()):
            separa = virgula
    if separa and (_RE_MESMA_PERGUNTA.match(entre, separa.start()) or not re.search(r"\w\w", entre[separa.end():])):
        separa = None
    if campo or separa:
        return desde + min(x.start() for x in (campo, separa) if x)
    if not com_verbo:
        mesmo = _RE_AINDA_O_MESMO_CAMPO.match(entre).end()
        # "ocupado por José da Silva": o nome não está em lista nenhuma
        if re.match(r"\w\w", entre[mesmo:]) and not re.search(r"\b(?:por|pel[oa]s?)\s+(?:(?:[oa]|sr|sra|senhor\w*)[\s.]+)*$", entre[:mesmo]):
            return desde + mesmo - 1
    return None


_RE_MENCAO_REPETIDA = re.compile(rf"\s*(?:[,;|]|\s[-\u2013]\s)\s*(?=(?:[oa]s?\s+)?{_BENS}\s+(?:\S+\s+){{0,3}}?(?:(?:des)?ocupad|(?:des)?habitad|invadid|vazi|vag[oa])|(?:des)?ocupad)")


# a pergunta principal é outra, e o "ocupado" vem como hipótese ou adjunto: "Posso desistir se o imóvel estiver ocupado?", "O leiloeiro sabe se
# está ocupado?", "Posso visitar imóvel ocupado?"
_RE_PEDE_INFORMACAO = re.compile(r"\b(?:informe[m]?|informar|diga[m]?|dizer|esclare[cs]\w+|respond\w+|queira[m]?|verifique[m]?|verificar|constatar|apur(?:ar|e)|indi(?:que|car)|saber|descrev\w+|favor|quesitos?)\b")
_RE_PODE_INFORMAR = re.compile(r"\b(?:sabe[m]?|pode[m]?|poderia[m]?|consegue[m]?|tem\s+como|ha\s+como|da\s+para|(?:e|foi)\s+possivel|consegui\w+|pude|pudemos|entrou)\b")
_RE_SOB_SE = re.compile(r"(?<![-\w])(?:se(?!\s+(?:encontra|acha|mante|mant)\w*(?![-\w]))|caso|quando(?!\s+d[aeo]s?\b)|enquanto|sempre\s+que|ainda\s+que|mesmo\s+que|mesmo(?!\s+(?:apos|depois|antes|durante|diante|com|sem)\b)|na\s+hipotese|em\s+caso|havendo|(?<!vem )(?<!vinha )(?<!esta )(?<!estava )sendo|estando)\b")
_RE_SUPOE = re.compile(r"\b(?:estiver(?:em)?|houver(?:em)?|for(?:em)?|encontrar(?:em)?(?:-se)?|achar(?:em)?(?:-se)?)\b")
_RE_PERGUNTA_QUE = re.compile(r"(?P<principal>[^,;]*?)(?<!\w)(?<!\bem\s)(?<!\bdesde\s)(?<!\bpor\s)(?<!\bpara\s)que\s+[^,;]*$")
_RE_PERGUNTA_ALHEIA = re.compile(r"^\W*(?:\w+\s*[.):-]+\s*)?(?:e\s+)?(?:eu\s+)?(?:posso|podemos|pode(?:-se|m)?|poder(?:ei|ia|emos)|consigo|devo|preciso|quero|e\s+(?:possivel|permitid[oa]|seguro|melhor)|vale|compensa|da\s+para|aceita[m]?|permite[m]?|financia[m]?|por\s+que|quanto(?!\s+a[os]?\b)|como\s+(?:faco|faz|posso|podemos|funciona|proced\w+))\b")
_ESTADO_NA_PERGUNTA = (r"(?:esta|estao|estava[m]?|encontra[m]?-se|encontrava[m]?-se|se\s+encontra\w*|acha[m]?-se|achava[m]?-se|e|sao|ha|havia|existe[m]?|foi|foram|permanec\w+|continu\w+|segue[m]?|ficou|ficaram|"
                       r"trata(?:-se)?(?:\s+d[eo])?)")
# "Recebo desconto em imóvel ocupado?", "O leiloeiro desocupa imóvel ocupado?": "imóvel ocupado" é o complemento de outra pergunta
_RE_BEM_COMO_COMPLEMENTO = re.compile(
    rf"(?:^|[,;:.])\s*(?:\w{{1,2}}[.)]\s*)?(?!(?:o|a|os|as|est[ea]|ess[ea]|se|quanto|sobre|atualmente|hoje|quesito|lote|situacao|tipo)\b|{_ESTADO_NA_PERGUNTA}\s+(?:[oa]s?\s+)?{_REFERIDO_BEM}{_BENS}\b)\w+(?:\s+(?!{_ESTADO_NA_PERGUNTA}\b)[\w-]+){{0,8}}?\s+(?:(?:[oa]s?|uma?|d[eoa]s?|em|n[oa]s?|a[o]s?|com|por)\s+){{0,2}}{_BENS}\s+$|"
    rf"(?:^|[,;:.])\s*(?:[oa]s?)\s+(?!{_BENS})\w+(?:\s+(?!{_ESTADO_NA_PERGUNTA}\b)[\w-]+){{1,8}}?\s+(?:(?:[oa]s?|uma?|d[eoa]s?|em|n[oa]s?|a[o]s?|com|por)\s+){{0,2}}{_BENS}\s+$")
_RE_E_VERDADE_QUE = re.compile(r"\b(?:e\s+(?:verdade\w*|cert[oa]|corret[oa]|fato)|procede\w*)\b")
# "O oficial encontrou o imóvel ocupado?", "O executado deixou o imóvel desocupado?": com outro sujeito, a pergunta é do estado do imóvel
_RE_QUEM_VIU = re.compile(r"\b(?:encontr(?:ou|aram|ado|ada)|ach(?:ou|aram|ado|ada)|viu|viram|(?:foi|foram)\s+vist[oa]s?|constat\w+|verific\w+|confirm\w+|atest\w+|certific\w+|apur\w+|localiz\w+|observ\w+|avist\w+|comprov\w+)\b")
_RE_QUEM_DEIXOU = re.compile(r"\b(?:deix(?:ou|aram)|entreg(?:ou|aram)|devolv(?:eu|eram)|restitu(?:iu|iram)|mant(?:em|eve|inha|iveram)|conserv\w+|receb(?:eu|eram)|(?:foi|foram)\s+(?:\w+\s+)?(?:entregue|devolvid|restituid|recebid|deixad)\w*)\b")
_RE_QUEM_DISSE = re.compile(r"\b(?:diz|dizem|disse\w*|inform\w+|declar\w+|afirm\w+|relat\w+|menciona\w*|indica\w*|aponta\w*|registr\w+|consta\w*|conclu\w+|consider\w+|sabe|sabem|acredit\w+|assevera\w*|narra\w*|alega\w*|noticia\w*|descrev\w+|reconhec\w+|admit\w+)\b")
_RE_SERA_ENTREGUE = re.compile(r"\b(?:sera|serao|vai|vao|fica|ficam|ficara|ficarao|entreg\w+|receb\w+|devolv\w+|vend\w+|oferec\w+|compr(?:o|a|am|amos|ar|ara)\b|arremat(?:o|ar)\b|assum\w+)\b")
_RE_GARANTE = re.compile(r"\b(?:garant\w*|assegur\w+|certeza|promet\w+|comprome\w+|seguro)\b")
# a desocupação como exigência: "precisa estar desocupado para financiar?"
_RE_EXIGE = re.compile(r"\b(?:precis\w+|necess\w+|dev(?:e|em|era|erao|eria)\b|tem\s+(?:de|que)|exig\w+|obrig\w+|import\w+|problema|(?<!que\s)(?:condicao|condiciona\w*)|requisit\w+|conv[eé]m)\b")
_RE_COM_ARTIGO = re.compile(rf"\b(?:[oa]s?|est[ea]s?|ess[ea]s?|seu|sua)\s+{_REFERIDO_BEM}{_BENS}\s+(?:\w+mente\s+)?$")
# o que não é de hoje: o "não" a "esteve ocupado após a penhora?" não diz que o imóvel está vazio
_RE_FORA_DE_HOJE = re.compile(
    r"\b(?:esteve|estiveram|permaneceu|permaneceram|ficou|ficaram|manteve|restou|continuou|sera|serao|vai|apos|depois|antes|anteriormente|desde|em\s+(?:\w+\s+de\s+)?(?:19|20)\d\d|penhora|intimac\w+|citac\w+|reintegr\w+|imiss\w+|"
    r"arrematac\w+|leilao|entrega)\b|\bdurante\b(?!\s+(?:a|toda\s+a)\s+(?:vistoria|diligencia|visita|pericia))|\bate\b(?!\s+(?:[oa]\s+)?(?:presente|momento|hoje|data))")


def _natureza_da_pergunta(pergunta: str, termo: re.Match[str]) -> str:
    """O que a pergunta quer saber. Só as diretas podem dizer que o imóvel está vazio; ver ``_decidir``.

    "direta" (o estado do imóvel), "viu" e "deixou" (o estado, com outro sujeito: "o oficial encontrou", "o executado entregou"), "disse" ("o edital
    informa que"), "entrega" (o que será), "incerta" ("sabe informar se"), "garantia", "supoe" (o "ocupado" é complemento de outra pergunta, com artigo)
    e "alheia" (a pergunta é outra).
    """
    antes, depois = pergunta[:termo.start()], pergunta[termo.end():]
    vazio = termo.lastgroup == "vazio"
    pede = _RE_PEDE_INFORMACAO.search(antes)
    if pede:
        return "incerta" if _RE_PODE_INFORMAR.search(antes[:pede.start()]) else "direta"
    se = _RE_SOB_SE.search(antes)
    if se and (re.search(r"\w{2}", antes[:se.start()]) or se.group(0) != "se" or _RE_SUPOE.search(antes, se.end())) or re.match(r"\s*(?:,\s*)?quando\W*$", depois):
        return "alheia"
    que = _RE_PERGUNTA_QUE.search(antes)
    principal = que.group("principal") if que else ""
    if re.search(r"\w{2}", principal):
        if _RE_E_VERDADE_QUE.search(principal) and not re.search(r"\b(?:afirm(?!ar\b)|diz(?!er\b))", principal):
            return "direta"
        if _RE_GARANTE.search(principal):
            return "garantia"
        if _RE_QUEM_VIU.search(principal):
            return "viu"
        if _RE_QUEM_DISSE.search(principal) or _RE_E_VERDADE_QUE.search(principal):
            return "disse"
        return "alheia" if _RE_EXIGE.search(principal) or _RE_PERGUNTA_ALHEIA.match(antes) else "supoe"
    if _RE_GARANTE.search(antes):
        return "garantia"
    if _RE_PERGUNTA_ALHEIA.match(antes) or vazio and _RE_EXIGE.search(antes):
        return "alheia"
    complemento = _RE_BEM_COMO_COMPLEMENTO.search(antes)
    if _RE_QUEM_VIU.search(antes):
        return "viu"
    if _RE_QUEM_DEIXOU.search(antes):
        return "deixou"
    if _RE_SERA_ENTREGUE.search(antes) and (vazio or not complemento or _RE_COM_ARTIGO.search(antes)):
        return "entrega"
    if complemento:
        return "supoe" if _RE_COM_ARTIGO.search(antes) and not re.search(r"\b(?:d|n|a|pel)[oa]s?\s+(?:\w+\s+)?\w+\s+$", antes) else "alheia"
    return "direta"


_RE_MANDOU_DESOCUPAR = re.compile(r"\b(?:intimad|notificad|condenad|compelid|citad)[oa]s?\s+(?:a|para)\b")


def _decidir(pergunta: str, assunto: Optional[str], termo: Optional[re.Match[str]], sim: bool, resto: str, duvida: bool = False) -> Optional[str]:
    """O que a pergunta (o quesito, o rótulo ou o formulário) e a resposta dizem do imóvel. É o único lugar em que isso se decide.

    Risco perguntado e "sim": ocupado. "Desocupado" perguntado e "não": ocupado, ou "entrega negada" quando se fala da entrega futura ou do que um
    papel diz (conta como duvidoso, e ainda tira a base do "desocupado" dito noutro ponto); nunca desocupado. "Desocupado" só sai da pergunta direta e de hoje. Pergunta de outro assunto não diz nada.
    """
    if assunto not in ("ocupado", "vazio", "tomado") or termo is None:
        return None
    natureza = _natureza_da_pergunta(pergunta, termo)
    if assunto == "vazio" and natureza in ("direta", "entrega", "alheia") and _RE_MANDOU_DESOCUPAR.search(pergunta[:termo.start()]):
        return "a confirmar"  # "o executado foi intimado a deixar o imóvel desocupado?": quem recebeu a ordem está ou estava lá
    if natureza == "alheia" or natureza == "garantia" and (sim or assunto != "vazio") or natureza == "incerta" and not sim:
        return None
    # "ocupado pelo executado? Não, por terceiros": a resposta nega a pessoa e aponta outra
    outro = re.match(rf"(?:mas\s+)?(?:sim\s+)?(?:por|pel[oa]s?)\s+(?:\w+\s+)?(?P<quem>{_ALGUEM})", resto)
    if outro and not sim and assunto != "vazio" and re.search(r"\b(?:por|pel[oa]s?)\s", pergunta[termo.end():]) and outro.group("quem") not in pergunta:
        return "ocupado"
    estado = _pela_resposta(assunto, sim, resto)
    if natureza == "garantia":  # ninguém garante que esteja vazio; se o que não se garante é a entrega, conta como a promessa negada
        return None if not estado or estado == "desocupado" else "entrega negada" if _RE_SERA_ENTREGUE.search(pergunta[:termo.start()]) or re.search(r"\bentrega\b", pergunta) else "a confirmar"
    if estado == "desocupado":
        sem_o_termo = pergunta[:termo.start()] + " " + pergunta[termo.end():]
        return estado if natureza in ("direta", "viu") and not (natureza == "viu" and assunto != "vazio") and not duvida and not _RE_FORA_DE_HOJE.search(sem_o_termo) else None
    if assunto == "vazio" and not sim and estado == "ocupado" and natureza in ("entrega", "disse", "supoe"):
        return "entrega negada"
    if natureza == "supoe" and estado:
        return "duvidoso" if sim else None
    return estado


# "Posso visitar o imóvel, que está ocupado pelo executado?", "Qual o prazo para desocupar o imóvel ocupado pelo executado?": a pergunta é outra,
# e dá a ocupação por certa
_RE_DA_POR_CERTO = re.compile(rf"(?:,\s*(?:que|o\s+qual|a\s+qual)|\b(?:ja\s+que|pois|porque|visto\s+que|uma\s+vez\s+que|dado\s+que|como))\s+(?:[oa]s?\s+)?(?:{_BENS}\s+)?(?:se\s+)?(?:esta|encontra(?:-se)?|segue|continua|permanece)\s+(?:\w+\s+)?$")
_RE_O_BEM = re.compile(rf"\b(?:[oa]s?|d[oa]s?|n[oa]s?|aos?|pel[oa]s?)\s+{_BENS}\s+$")


def _pergunta_supoe_ocupado(pergunta: str, termo: re.Match[str]) -> bool:
    antes = pergunta[:termo.start()]
    if termo.lastgroup == "vazio" or _RE_SOB_SE.search(antes) and not re.fullmatch(r"\W*mesmo\s+", antes):
        return False
    if re.fullmatch(r"\W*mesmo\s+(?:estando\s+)?", antes) and re.match(r"\s*,?\s*(?:[oa]\s+\w+\s+)?(?:sera|serao|vai|esta|e\b)", pergunta[termo.end():]):
        return True  # "Mesmo ocupado, será vendido?"
    return bool(_RE_DA_POR_CERTO.search(antes) or _RE_O_BEM.search(antes) and re.match(rf"\s+(?:\w+\s+)?(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_ALGUEM}", pergunta[termo.end():]))


def _so_a_ultima_mencao(rotulo: str) -> int:
    """Em "IMÓVEL OCUPADO - Ocupado: ( ) Sim (x) Não", onde começa o rótulo da resposta: o que vem antes é outra afirmação."""
    primeiro = _RE_ASSUNTO.search(rotulo)
    if not primeiro or _RE_PERGUNTA_COM_VERBO.search(rotulo[:primeiro.start()]) and "ocupad" not in primeiro.group(0):
        return 0
    repetida = list(_RE_MENCAO_REPETIDA.finditer(rotulo, primeiro.end()))
    return repetida[-1].end() if repetida else 0


_CAIXA = (r"(?P<vazia>[(\[]\s*_*\s*[)\]]|[\u2610\u25a1\u25a2\u25cb\u2b1c]\ufe0f?|(?<![\w_])_{2,}(?![\w_]))|"
          r"(?P<marcada>[(\[]\s*_?[x\u00d7\u2022\u2713-\u2718]_?\s*[)\]]|[\u2611\u2612\u2705\u2713-\u2718\u22a0]\ufe0f?|(?<![\w_])_+x_+(?![\w_]))|"
          r"(?P<cheia>[\u25a0\u25cf])")
_RE_CAIXA = re.compile(_CAIXA)
_OPCAO = (rf"(?:(?P<sim>sim|s)|(?P<nao>nao|n)(?!\s+(?:esta\s+)?(?:(?:ocupad|habitad)\w*|{_VAZIO})(?!\s*[:?\w]))|(?:(?:o\s+)?{_BENS}\s+)?(?:esta\s+)?(?:(?P<nao_vazio>nao\s+(?:esta\s+)?{_VAZIO}(?!\s*[:?]))|(?P<vazio>{_VAZIO}|nao\s+(?:esta\s+)?ocupad[oa]s?(?!\s*[:?]))|"
          rf"(?P<ocupado>ocupad[oa]s?|{_TOMADO}|(?:com\s+)?(?:{_GENTE})))|(?P<quem>{_ALGUEM})|(?P<ninguem>ninguem|nenhum))(?![\w])")
_RE_OPCAO_DEPOIS = re.compile(rf"\s*[-:]?\s*{_OPCAO}")
_RE_OPCAO_ANTES = re.compile(rf"(?<![\w]){_OPCAO}(?:\s+(?:por|pel[oa]s?)\s+\w+)?\s*[-:]?\s*$")


def _opcao(m: Optional[re.Match[str]]) -> Optional[str]:
    return {"nao_vazio": "ocupado"}.get(m.lastgroup, m.lastgroup) if m else None


def _ler_formularios(n: str) -> list[tuple[int, int, int, int, Optional[str]]]:
    """Formulário de marcar, com a caixa antes ou depois da palavra: ``(início, fim, começo e fim da evidência, estado)``."""
    caixas = list(_RE_CAIXA.finditer(n))
    lidos: list[tuple[int, int, int, int, Optional[str]]] = []
    i = 0
    while i < len(caixas):
        # o grupo: caixas próximas, sem outro rótulo nem outra pergunta no meio
        j = i + 1
        while j < len(caixas) and j - i < 12 and caixas[j].start() - caixas[j - 1].end() <= 100 and not re.search(r"[:?;|]|\.\s", n[caixas[j - 1].end():caixas[j].start()]):
            j += 1
        desde = caixas[i - 1].end() if i else 0
        grupo, i = caixas[i:j], j
        if any(c.lastgroup == "cheia" for c in grupo) and not any(c.lastgroup == "vazia" for c in grupo):
            continue  # "■" e "●" sozinhos são marcadores de lista
        antes = n[max(0, grupo[0].start() - 200):grupo[0].start()]
        colada = _RE_OPCAO_ANTES.search(antes[-60:])
        # a última opção vai até o traço ou a vírgula que abre outra frase ("( ) desocupado, o executado reside no imóvel"), salvo se ele abre a ressalva ("(x) Não - exceto o caseiro")
        segue = re.match(rf"(?:(?!\s[-\u2013]\s(?!\s*(?:{_RESSALVA_DA_RESPOSTA}|mas\b|apenas\b|somente\b)))(?!,\s+(?:[oa]s?\s+)?(?:{_BENS}|{_ALGUEM})\b)[^\n.;|]){{0,80}}", n[grupo[-1].end():grupo[-1].end() + 120]).group(0)
        depois_da_palavra = bool(colada) and (_opcao(colada) in ("sim", "nao") or not _RE_OPCAO_DEPOIS.match(segue))
        opcoes: list[tuple[Optional[str], bool, int, int]] = []  # classe, marcada, começo e fim do texto da opção
        for k, c in enumerate(grupo):
            if depois_da_palavra:
                ini = grupo[k - 1].end() if k else c.start() - len(antes[-60:]) + colada.start()
                m = _RE_OPCAO_ANTES.search(n[ini:c.start()])
                opcoes.append((_opcao(m), c.lastgroup != "vazia", ini, c.end()))
            else:
                fim = grupo[k + 1].start() if k + 1 < len(grupo) else c.end() + len(segue)
                m = _RE_OPCAO_DEPOIS.match(n, c.end(), fim)
                opcoes.append((_opcao(m), c.lastgroup != "vazia", c.end(), fim))
        # "Ocupado ( ) Sim (x) Não  Energia (x) Sim ( ) Não": a resposta que se repete já é de outro campo
        vistas: set[str] = set()
        for k, (classe, *_) in enumerate(opcoes):
            if classe in ("sim", "nao") and classe in vistas:
                i -= len(grupo) - k
                opcoes, grupo = opcoes[:k], grupo[:k]
                if not depois_da_palavra:  # o rótulo do campo seguinte ficou no texto da última opção
                    a, b = opcoes[-1][2], opcoes[-1][3]
                    opcoes[-1] = opcoes[-1][:3] + (a + len(re.match(r"\s*\S+", n[a:b]).group(0)),)
                break
            vistas.add(classe or "")
        # "Ocupação: ( ) Proprietário (x) Inquilino ( ) Vazio": só com esse rótulo a pessoa assinalada é quem ocupa
        if any(o[0] in ("quem", "ninguem") for o in opcoes):
            da_ocupacao = re.search(r"(?:\bocupac(?:ao|oes)(?:\s+(?:atual|d[oa]\s+\w+))?|\bocupad[oa]s?\s+(?:por|pel[oa]s?)|\bocupantes?)\s*[:?-]?\s*$", n[max(desde, grupo[0].start() - 80):min(grupo[0].start(), opcoes[0][2])])
            sem_rotulo = not re.search(r":\s*$", n[max(desde, grupo[0].start() - 80):min(grupo[0].start(), opcoes[0][2])])
            da_ocupacao = da_ocupacao or sem_rotulo and any(o[0] in ("vazio", "ocupado") for o in opcoes)
            opcoes = [({"quem": "ocupado", "ninguem": "ninguem"}[o[0]] if da_ocupacao else None,) + o[1:] if o[0] in ("quem", "ninguem") else o for o in opcoes]
        classes = {o[0] for o in opcoes}
        if not classes & {"sim", "nao", "ocupado", "vazio"}:
            continue
        comeco, fim = min(grupo[0].start(), opcoes[0][2]), max(grupo[-1].end(), opcoes[-1][3])
        if "ninguem" in classes:  # "Ocupado por: ( ) executado (x) ninguém": o rótulo sai com a resposta
            comeco -= len(re.search(r"(?:\bocupad[oa]s?\s+(?:por|pel[oa]s?)\s*[:?-]?\s*)?$", n[max(desde, comeco - 40):comeco]).group(0))
        assunto, termo, rotulo = None, None, ""
        if classes & {"sim", "nao"}:
            rotulo = re.search(r"(?:[^.;|!?\n]|\.(?=\S)){0,160}[?:\s-]*$", n[max(desde, comeco - 200):comeco]).group(0)
            rotulo = rotulo[_onde_comeca_a_pergunta(rotulo, 0, len(rotulo), ""):]
            rotulo = rotulo[_so_a_ultima_mencao(rotulo):]
            assunto, termo = _assunto(rotulo)
            outro = _onde_comeca_outro_campo(rotulo)
            if not assunto or outro is not None and outro >= 0:
                continue
            sem_saber = outro == -1
            comeco -= len(rotulo.lstrip())
        estados = set()
        for classe, marcada, a, b in opcoes:
            if not marcada or not classe:
                continue
            texto = n[a:b] if not depois_da_palavra else ""
            if classe in ("sim", "nao"):
                resto = re.sub(r"^\W*(?:sim|nao|s|n)\b[\s,]*", "", texto)
                estados.add(_sem_saber_de_quem_e(classe == "sim") if sem_saber else _decidir(rotulo, assunto, termo, classe == "sim", resto))
            elif classe == "ninguem":
                estados.add(None)
            elif classe == "ocupado":
                palavra = _RE_ASSUNTO.search(texto)
                estados.add(None if palavra and _por_construcao(texto[palavra.end():]) else "ocupado")
            else:
                estados.add("desocupado")
        estado = estados.pop() if len(estados) == 1 else "a confirmar" if estados - {None, "desocupado"} else None
        lidos.append((comeco, fim, comeco, fim, estado))
    return lidos


# a resposta que já traz quem ocupa: "Quem ocupa o imóvel? Resposta: O executado e sua família"
_RE_RESPONDE_QUEM = re.compile(rf"\s*(?:(?:e|esta|sao)\s+)?(?:ocupad[oa]s?\s+)?(?:(?:por|pel[oa]s?)\s+)?{_QUANTA_GENTE}{_ALGUEM}")
_RE_NINGUEM_RESPONDE = re.compile(r"\s*(?:(?:atualmente|hoje|no\s+momento|aparentemente)\s*,?\s+)?(?:ninguem|nenhum|nao\b|nada|vide|ver\b|conforme|desconhec|ignorad|prejudic|sem\b|item|quesito|a\s+(?:verificar|apurar)|n/)")
# "Quem ocupa? Está abandonado": não diz quem; o que a resposta conta do imóvel é lido no texto corrido
_RE_DIZ_COMO_ESTA = re.compile(rf"\s*(?:(?:atualmente|hoje|no\s+momento)\s*,?\s+)?(?:(?:[oa]\s+)?{_BENS}\s+)?(?:(?:se\s+)?(?:esta|encontra(?:-se)?|acha(?:-se)?|permanece|segue|e|foi|serve|destina-se)\s+(?!(?:[oa]s?|uma?|seu|sua)\s)\w|(?:abandonad|fechad|vazi|desocupad|desabitad)[oa]\b)")
_RE_SE_OU_QUEM = re.compile(rf"(?<![-\w])(?:se|quem)\s[^.?;!|]{{5,200}}(?P<fim>[.;:])\s*(?={_MAIS_PERGUNTA}\s*(?P<rotulo>{_ROTULO_DE_RESPOSTA})|(?<=:\s)(?:sim|nao)\b)")
_RE_FIM_DA_ANTERIOR = re.compile(r"[?!;|]|\.(?=\s)")
_RE_MORA_NA_PERGUNTA = re.compile(r"\b(?:resid|mora[mn]?\b|habita|vive|ocupa[m]?\b|inquilin|arrendatari|locatari|caseir|terceiros|familia)")


# "Imóvel ocupado", numa linha, e "Aceita financiamento? Não" na seguinte: a pergunta é outra
_RE_OUTRA_PERGUNTA = re.compile(
    rf"{_RE_ASSUNTO.pattern}(?:\s+(?:por|pel[oa]s?)\s+\w+)?(?P<corte>\s)(?:\s*(?:aceita|permite|possui|qual|quais|financi|fgts|quanto)|(?<=\n)\s*(?:\d+\s*[.)-]\s*)?"
    r"(?:tem|ha|existe\w*|pode|esta|[oa]s?\s+\w|como|quando|onde|vaga|consta|precisa))\b")


_RE_JA_DISSE = re.compile(rf"{_RE_ASSUNTO.pattern}|{_RE_MORA_NA_PERGUNTA.pattern}")
_RE_PERGUNTA_COMECA = re.compile(
    rf"(?P<linha>\n)\s*(?!(?:ou|e|por|pel[oa]s?|com|sem|de|d[oa])\b)|,\s*(?:mas\s+|e\s+|porem\s+)?(?=(?:ha|havia|existem?|posso|podemos|consigo|[oa]s?\s+(?:\w+\s+){{1,3}}?(?:se\s+)?(?:esta|encontra|sabe|informa|desocupa|garante|pode))\b)")


# "IMÓVEL OCUPADO PELO EXECUTADO - Será entregue desocupado?", "Imóvel ocupado, será entregue vazio?", "O imóvel está ocupado e será entregue livre de
# ocupantes?": a segunda oração, com o próprio verbo, é que pergunta
_RE_SEGUNDA_ORACAO = re.compile(
    r"(?:\s[-\u2013]\s*|\s*[|/(:]\s*|\s*,\s*(?:(?:e|mas|porem)\s+)?|\s(?P<e>e|mas|porem)\s+)(?!(?:por|pel[oa]s?|quem|qua(?:l|is)|a\s+que|desde|caso|se|ou|com|sem|em|n[oa]s?|d[eoa]s?|e)\b)(?=\w)")


_RE_OUTRO_TRECHO = re.compile(r"(?:\n\s*(?:\d{1,2}\s*[.)-]+\s*)?|\s[-\u2013]\s+|\s*\|\s*)(?!(?:ou|e|por|pel[oa]s?|com|sem|de|d[oa])\b)(?=\w)")
_RE_ORACAO_COM_TERMO = re.compile(
    rf"\b(?:foi|foram|esta|estao|estava[m]?|encontra[m]?(?:-se)?|acha(?:-se)?|permanece[m]?|segue|continua[m]?)\s+(?:\w+\s+){{0,2}}?{_RE_ASSUNTO.pattern.replace('?P<vazio>', '?:').replace('?P<ocupado>', '?:').replace('?P<tomado>', '?:')}|"
    r"\b(?:reside[m]?|mora[m]?|vive[m]?)\s+(?:n[oa]|ali|la)\b")


def _onde_comeca_a_pergunta(n: str, ini: int, pos: int, original: str) -> int:
    """Em "O imóvel está ocupado pelo executado<linha>Posso desistir se estiver ocupado?", a pergunta começa na segunda linha: a de cima já afirmou."""
    primeiro = _RE_JA_DISSE.search(n, ini, pos)
    if not primeiro:
        return ini
    for m in _RE_SEGUNDA_ORACAO.finditer(n, primeiro.end(), pos):
        termo = _RE_ASSUNTO.search(n, m.end(), pos)
        if not termo:
            break
        if (_RE_VERBO_NA_PERGUNTA.search(n, m.end(), termo.start()) or _RE_PERGUNTA_COM_VERBO.search(n[m.end():termo.start()])) and not (m.group("e") and (termo.lastgroup != "vazio" or _RE_ASSUNTO.match(primeiro.group(0)) and re.fullmatch(_VAZIO, primeiro.group(0)))):
            return m.end()
    for m in _RE_PERGUNTA_COMECA.finditer(n, primeiro.end(), pos):
        if m.group("linha") and not (original and original[m.end():m.end() + 1].isupper()):
            continue
        if _RE_JA_DISSE.search(n, m.end(), pos):
            return m.end()
    for m in _RE_OUTRO_TRECHO.finditer(n, primeiro.end(), pos):
        # "O imóvel foi invadido por terceiros - Ocupado? Não": o trecho de cima é uma oração inteira
        if _RE_ORACAO_COM_TERMO.search(n, ini, m.start()) and _RE_ASSUNTO.search(n, m.end(), pos):
            return m.end()
    return ini


def _ler_perguntas(n: str, original: str = "") -> tuple[list[tuple[int, int, int, int, Optional[str]]], str]:
    """Quesito direto ("O imóvel está ocupado? Por quem? Resposta: Sim") ou indireto ("informar se está ocupado. Resposta: Sim").

    Devolve o que leu e o texto com a pergunta de moradia ("O executado reside no imóvel?") encostada na resposta.
    """
    lidos: list[tuple[int, int, int, int, Optional[str]]] = []
    fins = sorted([(m.start(), False) for m in re.finditer(r"\?", n)] + [(m.start("fim"), True) for m in _RE_SE_OU_QUEM.finditer(n)])
    troca: list[tuple[int, int, str]] = []
    feito = 0
    for pos, indireta in fins:
        if pos < feito:
            continue
        janela = n[max(feito, pos - 260):pos]
        cortes = list(_RE_FIM_DA_ANTERIOR.finditer(janela))
        ini = pos - len(janela) + (cortes[-1].end() if cortes else 0)
        ini = _onde_comeca_a_pergunta(n, ini, pos, original)
        for outra in _RE_OUTRA_PERGUNTA.finditer(n[ini:pos]):
            corte = ini + outra.start("corte")
            troca.append((corte, corte + 1, ";"))
            ini = corte + 1
            break
        ini += _so_a_ultima_mencao(n[ini:pos])
        por_quem = re.search(r"(?:\s[-\u2013]\s|[|,]\s*)(?=(?:por\s+quem|quem|a\s+que\s+titulo)\b)", n[ini:pos])
        if por_quem and _RE_JA_DISSE.search(n, ini, ini + por_quem.start()) and not re.search(_VAZIO, n[ini:ini + por_quem.start()]):  # "O executado reside no imóvel - Por quem está ocupado o imóvel?"
            ini += por_quem.end()
        primeiro = _RE_ASSUNTO.search(n, ini, pos)
        suposto = primeiro and _natureza_da_pergunta(n[ini:pos].replace("\n", " "), _RE_ASSUNTO.search(n[ini:pos].replace("\n", " "))) == "alheia"  # "Mesmo ocupado, posso visitar?"
        outro = None if indireta or suposto else _onde_comeca_outro_campo(n[ini:pos])
        if outro is not None and outro >= 0:
            troca.append((ini + outro, ini + outro + 1, ";"))
            ini += outro + 1
        pergunta = n[ini:pos].replace("\n", " ")
        segue = re.compile(rf"{_MAIS_PERGUNTA}\s*(?P<rotulo>{_ROTULO_DE_RESPOSTA})?\s*").match(n, pos + 1)
        quem = _RE_PERGUNTA_QUEM.search(pergunta)
        assunto, termo = _assunto(pergunta)
        sem_saber = bool(termo and not quem and assunto == "vazio" and outro == -1)
        alheia = bool(termo and not quem and assunto != "fora" and not sem_saber and _natureza_da_pergunta(pergunta, termo) == "alheia")
        supoe = bool(termo and not quem and _natureza_da_pergunta(pergunta, termo) in ("alheia", "supoe") and _pergunta_supoe_ocupado(pergunta, termo))
        if alheia:
            assunto = "fora"
        if quem and re.search(rf"\b{_AO_LADO}", pergunta):
            continue
        if not assunto and not quem:
            # a leitura da moradia já lê "O executado reside no imóvel? Sim": tira o que separa a pergunta da resposta
            responde = _RE_RESPONDE.match(n, segue.end()) if _RE_MORA_NA_PERGUNTA.search(pergunta) else None
            if responde and (segue.end() > pos + 2 or responde.group("antes") or indireta or not responde.group("sim" if responde.group("sim") else "nao").startswith(("sim", "nao"))):
                sim = responde.start("sim") if responde.group("sim") else responde.start("nao")
                troca.append((pos, responde.end(), ("?" + " " * (sim - pos - 1) + ("sim" if responde.group("sim") else "nao")).ljust(responde.end() - pos)[:responde.end() - pos]))
                if indireta:
                    se = re.search(r"(?<![-\w])se\s", n[ini:pos])
                    troca.append((ini, ini + se.end(), " " * se.end()) if se else (ini, ini, ""))
                feito = responde.end()
            continue
        comeco = ini + len(n[ini:pos]) - len(n[ini:pos].lstrip())
        responde, fim = _RE_RESPONDE.match(n, segue.end()), segue.end()
        # anúncio sem pontuação: o "ocupado" que ficou longe da interrogação não é da pergunta
        if termo and not quem and len(pergunta) - termo.end() > (120 if responde else 60):
            continue
        estado = None
        talvez = assunto == "vazio" and not sem_saber and re.match(r"\s*(?:nao\s+necessariamente|nem\s+sempre)\b", n[segue.end():segue.end() + 60])
        certo = re.match(r"\s*nao\s+(?:ha|resta[m]?|existe[m]?|tenho)\s+(?:\w+\s+)?duvidas?\b(?!\s*,?\s*(?:de\s+)?que\s+(?:nao|(?:\w+\s+){0,3}(?:vazi|desocup|vag|livre)))", n[segue.end():segue.end() + 120])
        if talvez:  # "O arrematante recebe o imóvel desocupado? Não necessariamente"
            estado, fim = _decidir(pergunta, assunto, termo, False, "") and "entrega negada", segue.end() + talvez.end()
        elif certo and assunto in ("ocupado", "vazio", "tomado"):  # "O imóvel está ocupado? Não há dúvida que sim"
            estado, fim = _decidir(pergunta, assunto, termo, True, ""), segue.end() + certo.end()
        elif responde and (responde.group("sim") or responde.group("nao")):
            sim = bool(responde.group("sim"))
            if sim or not _nao_abre_outra_oracao(n, responde, original):
                resto = _resto_da_resposta(n, responde.start("sim") if re.match(r"parcial|em\s", responde.group("sim") or "") else responde.end())
                if quem and assunto in (None, "ocupado", "tomado") and not re.search(r"\b(?:esta|encontra|ha|existem?)\b", pergunta[:quem.start()]):
                    estado = None  # "Quem ocupa o imóvel? Não sei"
                elif sem_saber:
                    estado = _sem_saber_de_quem_e(sim)
                else:
                    estado = _decidir(pergunta, assunto, termo, sim, resto, bool(responde.group("duvida")))  # "aparentemente, não"
                fim = responde.end()
            else:
                fim = responde.start("nao")
        elif assunto != "fora" and (quem or assunto in ("ocupado", "tomado")):
            gente = _RE_RESPONDE_QUEM.match(n, segue.end())
            if gente and (quem or re.search(r"\bpor\s+quem\W*$", pergunta) or re.match(r"\s*(?:ocupad[oa]s?\s+)?(?:por|pel[oa]s?)\b", gente.group(0))) and not re.match(r"\s+(?:nao|ja|inform|diss|declar|aleg)", n[gente.end():]):
                estado, fim = "ocupado", gente.end()
            elif quem and segue.group("rotulo") and re.match(r"[a-z]", n[segue.end():]) and not _RE_NINGUEM_RESPONDE.match(n, segue.end()) and not _RE_DIZ_COMO_ESTA.match(n, segue.end()):
                estado = "a confirmar"  # "Quem ocupa o imóvel? Resposta: Fulano de Tal"
        elif assunto == "ambos":  # "ocupado ou vago? Vago"
            qual = re.compile(rf"\s*(?:(?:[oa]\s+)?{_BENS}\s+)?(?:(?:se\s+)?(?:esta|encontra(?:-se)?)\s+)?(?:(?P<vazio>{_VAZIO})|(?P<ocupado>ocupad[oa]s?|{_TOMADO}))(?!\w)").match(n, segue.end())
            if qual and not re.match(r"\s+(?:ou|e/ou)\b", n[qual.end():]):
                estado, fim = {"vazio": "desocupado"}.get(qual.lastgroup, "ocupado"), qual.end()
        if supoe:
            estado = "duvidoso"
        cauda = len(re.match(r"(?:[^.;?!|]|\.(?=\S)){0,160}", n[fim:fim + 160]).group(0)) if estado else 0
        lidos.append((comeco, fim, comeco, fim + cauda, estado))
        feito = fim
    for a, b, novo in troca:  # as posições não mudam
        n = n[:a] + novo + n[b:]
    return lidos, n


# "Imóvel ocupado: não", "Livre de ocupantes: não", "Há invasão: não"; sem os dois-pontos, o rótulo tem de abrir a linha ou a célula
_RE_ROTULO_RESPONDIDO = re.compile(
    rf"(?P<termo>{_RE_ASSUNTO.pattern})(?P<meio>(?:\s*\(s\))?(?:\s+(?:atua(?:l|is)|irregular|no\s+imovel|d[oa]\s+imovel|(?:por|pel[oa]s?)\s+\w+))?)\s*:\s*(?:[-\u2013]\s*)?")
_RE_ROTULO_SEM_DOIS_PONTOS = re.compile(
    rf"(?:^|(?<=[\n|;(])|(?<=\.\s)|(?<=\s-\s))\s*(?:(?:o\s+)?{_BENS}\s+)?(?:(?:se\s+)?(?:esta|encontra-se|encontra)\s+)?(?P<termo>{_RE_ASSUNTO.pattern})(?P<meio>)"
    r"(?P<separa>\s*(?:\n|\||[-\u2013/(=]|\.{2,})[\s|]*|\s+)(?=(?:sim|nao)\b)")
# "Imóvel desocupado no ato da penhora: Não", "Livre de ocupantes após a reintegração - Não"
_RE_VAZIO_COM_COMPLEMENTO = re.compile(
    rf"\b(?P<termo>{_VAZIO})(?P<meio>\s*(?=\w){_RE_COMPLEMENTO_DO_VAZIO.pattern}[^.,;:?!|\n(\u2013-]{{0,70}}?)\s*(?::|\n|\||[-\u2013(])\s*(?=nao\b)")
# "Imóvel desocupado | Não informado", "Ocupado\nA verificar": a célula inteira diz que não se sabe
_RE_ROTULO_SEM_INFORMACAO = re.compile(
    rf"(?:^|(?<=[\n|;])|(?<=\.\s)|(?<=\s-\s))\s*(?:(?:o\s+)?{_BENS}\s+(?:esta\s+)?)?(?P<termo>{_RE_ASSUNTO.pattern})\s*(?:\n|\||[-\u2013=/(])[\s|]*(?!n(?:ada|ao|ihil)\s+consta|n/\s?c\b){_EM_BRANCO}[ \t]*(?=$|[\n.,;|)])")


_RE_CAMPO_COM_TRACO = re.compile(r"\s*:\s*(?:[-\u2013]+\s*(?:$|[\n|;])|\||$)")
_RE_CAMPO_VAZIO = re.compile(rf"{_RE_CAMPO_COM_TRACO.pattern}|\s*:\s*(?:\n\s*(?:\w+\s+){{0,3}}\w+\s*:|previs|prazo|em\s+(?:\d|andamento|curso|processo|tramit)|ainda\s+a\b|ate\b|apos\b|aguard|{_EM_BRANCO})")


# "Imóvel ocupado - Não<quebra de linha>financiável": o "não" é da palavra de baixo, e não a resposta da célula
_RE_NAO_QUEBRADO = re.compile(r"[ \t]*\n[ \t]*(?:\w+[ai]ve(?:l|is)|aceita|permite|admite|financiad|parcelad|visitad|vistoriad|averbad|edificad|possui|ha|consta)\w*\b[^\n:?|]*(?<!\bsim)(?<!\bnao)(?:$|\n(?!\s*(?:sim|nao)\b))")


def _ler_campos(n: str, original: str = "") -> list[tuple[int, int, int, int, Optional[str]]]:
    lidos: list[tuple[int, int, int, int, Optional[str]]] = [(m.start("termo"), m.end(), m.start("termo"), m.end(), None) for m in _RE_ROTULO_SEM_INFORMACAO.finditer(n)]
    for padrao in (_RE_ROTULO_RESPONDIDO, _RE_ROTULO_SEM_DOIS_PONTOS, _RE_VAZIO_COM_COMPLEMENTO):
        for m in padrao.finditer(n):
            responde = _RE_RESPONDE.match(n, m.end())
            comeco = max(n.rfind(c, max(0, m.start("termo") - 120), m.start("termo")) for c in "\n.;|?") + 1
            comeco = max(comeco, m.start("termo") - 120, 0)
            rotulo = n[comeco:m.end("meio")]
            assunto, termo = _assunto(rotulo)
            # "Entrega imediata, desocupado: sim", "IMÓVEL OCUPADO - será entregue desocupado: não": o rótulo é o último trecho
            ultimo = rotulo[max((c.end() for c in re.finditer(r"[,:(/]\s*|\s[-\u2013]\s", rotulo[:m.start("termo") - comeco])), default=0):]
            if assunto == "ambos":
                assunto, termo = _assunto(ultimo)
            if assunto and not responde and padrao is _RE_ROTULO_RESPONDIDO and (_RE_CAMPO_VAZIO if assunto == "vazio" else _RE_CAMPO_COM_TRACO).match(n, m.end("meio")):
                lidos.append((m.start("termo"), m.end(), m.start("termo"), m.end(), None))  # "Desocupado: -", "Desocupado: previsão em 60 dias"
            if not responde or not assunto:
                continue
            nao = responde.group("nao")
            if padrao is _RE_VAZIO_COM_COMPLEMENTO and (_nao_abre_outra_oracao(n, responde, original) or _continua_embaixo(n, responde.end(), original, True)):
                continue
            if nao and _RE_NAO_E_OUTRA_QUALIDADE.match(n, responde.start("nao")):
                if padrao is _RE_ROTULO_RESPONDIDO and assunto in ("ocupado", "vazio"):
                    lidos.append((m.start("termo"), responde.start("nao"), comeco + len(rotulo) - len(rotulo.lstrip()), responde.end(), "ocupado" if assunto == "ocupado" else "desocupado"))
                continue
            if nao and _continua_embaixo(n, responde.end(), original, padrao is _RE_ROTULO_SEM_DOIS_PONTOS):
                # o "não" é da frase que segue na linha de baixo, e o rótulo continua afirmando
                lidos.append((responde.start("nao"), responde.end("nao"), responde.start("nao"), responde.end("nao"), None))
                continue
            if nao and _nao_abre_outra_oracao(n, responde, original):
                # "Imóvel ocupado: não foi possível verificar": o rótulo não afirma, e a oração é lida à parte
                titulo = assunto in ("ocupado", "tomado") and re.match(r"nao\s+(?:se\s+)?(?:aceit|permit|(?:sera|serao|e|sao)\s+(?:\w+\s+)?(?:permit|aceit|admit|possivel|autoriz|realiz)|acompanh|averb|inclu|financ|ha\s+(?:visit|debit|divid)|possui|visit)", n[responde.start("nao"):])
                if padrao is _RE_ROTULO_RESPONDIDO:  # "Imóvel ocupado: não será permitida visita" é título, e afirma
                    lidos.append((m.start("termo"), responde.start("nao"), m.start("termo"), responde.end(), "ocupado" if titulo else None))
                continue
            if nao and nao not in ("nao", "n") and nao.startswith("nao") and assunto != "vazio":
                continue  # "Ocupantes: não há": é o que diz a oração, sem dizer de onde
            limpo = re.match(rf"{_FIM_DO_CAMPO}", n[responde.end():]) or _RE_OUTRO_CAMPO.match(n, responde.end()) or re.match(r"\s+(?:por|pel[oa]s?|exceto|salvo|apenas|somente)\b", n[responde.end():])
            if padrao is _RE_ROTULO_SEM_DOIS_PONTOS and not re.match(r"[ \t]*(?:$|[\n.,;|)])", n[responde.end():]) and not _RE_CAMPO_SEGUINTE.match(n, responde.end()):
                continue
            resto = _resto_da_resposta(n, responde.start("sim") if re.match(r"parcial|em\s", responde.group("sim") or "") else responde.end())
            estado = _decidir(ultimo, assunto, _RE_ASSUNTO.search(ultimo), not nao, resto)
            if (not limpo or responde.group("duvida")) and estado == "desocupado":
                estado = None
            lidos.append((m.start("termo"), responde.end(), comeco + len(rotulo) - len(rotulo.lstrip()), responde.end(), estado))
    return lidos


# -- o que cita "ocupado" ou "desocupado" sem dizer como o imóvel está hoje --
# construção, lavoura e mata "ocupam" a área sem que haja gente nela ("área ocupada pelas benfeitorias", "ocupado por uma casa sede e um galpão")
_CONSTRUCAO_OU_USO = (
    r"(?:benfeitorias?|construc(?:ao|oes)|edificac(?:ao|oes)|casas?|sede|residencias?|galp(?:ao|oes)|barrac(?:ao|oes|os?)|ediculas?|curra(?:l|is)|pomar(?:es)?|hortas?|matas?|mato|"
    r"acudes?|represas?|lagos?|lagoas?|tanques?|estradas?|ruas?|rodovias?|ferrovias?|servid(?:ao|oes)|faixas?|redes?|linhas?\s+de\s+transmissao|torres?|piscinas?|quadras?|jardi(?:m|ns)|"
    r"reservas?|app|areas?\s+de\s+preservacao|past(?:o|os|agem|agens)|lavouras?|culturas?|plantac(?:ao|oes)|plantios?|cana|canavia(?:l|is)|cafe|cafeza(?:l|is)|eucaliptos?|eucalipta(?:l|is)|soja|"
    r"milho|citros|laranjas?|laranja(?:l|is)|laranjeiras?|braquiarias?|capim|vegetac(?:ao|oes)|florestas?|reflorestamentos?|capoeiras?|brejos?|varzeas?|nascentes?|corregos?|rios?|"
    r"afloramentos?|barrage(?:m|ns)|reservatorios?|gramados?|gramineas?|instalac(?:ao|oes)|tulhas?|paio(?:l|is)|estufas?|viveiros?|granjas?|estabulos?|cocheiras?|silos?|aviarios?|"
    r"chiqueiros?|pocilgas?|garage(?:m|ns))\b")
# entre o "por" e a construção só cabe o que a mede ou a descreve: "por José Rios" é gente
_DESCREVE_A_CONSTRUCAO = (r"(?:uma?|uns|umas|[oa]s?|sua|seu|suas|seus|dois|duas|tres|quatro|cinco|seis|divers[oa]s|vari[oa]s|algu(?:m|ns|mas?)|muit[oa]s|outr[oa]s?|\d{1,2}|antig[oa]s?|velh[oa]s?|nov[oa]s?|"
                          r"pequen[oa]s?|grandes?|extens[oa]s?|simples|precari[oa]s?|dens[oa]s?|exist\w+|referid[oa]s?|mesm[oa]s?|principa(?:l|is)|respectiv[oa]s?|tal|tais|demais|parte\s+d[oa]s?|area\s+de)")
_RE_POR_CONSTRUCAO_OU_USO = re.compile(
    r"\s+(?:(?:\w+mente|em\s+(?:sua\s+)?(?:parte|maior\s+parte|maioria|quase\s+totalidade|totalidade))\s+)?(?:por|pel[oa]s?|com)\s+"
    rf"(?:{_DESCREVE_A_CONSTRUCAO}\s+){{0,2}}(?P<obra>{_CONSTRUCAO_OU_USO})")
_RE_TIPO_DE_CASA = re.compile(r"\bcasas?\s+(?:de|para|do)\s+(?:caseir|empregad|funcionari|colon|hospede)\w*")
_RE_CASA_DELES = re.compile(r"\bcasas?\s+(?:de|para|do)\s+(?:caseir|empregad|funcionari|colon)\w*")
# "pela casa de apoio", "pela sede do sindicato", "pela residência da viúva": a casa é de alguém, e não a construção
_RE_CASA_DE_ALGUEM = re.compile(
    r"\s+(?:d[oa]s?\s+(?!(?:fazenda|sitio|chacara|imovel|propriedade|sede|area|campo)\b)\w|de\s+(?!(?:alvenaria|madeira|campo|sede|morada|moradia|veraneio|maquinas?|ferramentas?|forca|bombas?|"
    r"tijolos?|pau|taipa|adobe|barro|placas?|lona|lazer|apoio\s+(?:d[oa]|a)\b|racao|queijo|farinha|vegetac\w+|aproximad\w+|cerca|bom|boa|medio|alto|baixo|dois|duas|tres|uma?|\d\S*|\w*caseir\w*)\b)\w)")
# com inicial maiúscula no texto original, é nome próprio ("por Ana Torres", "pela Casa Exemplar"); estas continuam sendo uso do solo
_RE_NOME_PROPRIO_A_SEGUIR = re.compile(
    r"\s+(?:[a-z\u00e0-\u00ff]+\s+){0,2}?(?:por|pel[oa]s?)\s+(?:(?:[oa]s?|sr\S*|sra\S*|dona?|uma?)\s+)?"
    r"(?!(?:Reserva\s+Legal|APPs?\b|[\u00c1A]reas?\s+de\s+[Pp]reserva|Mata\s+(?:Atl|Cil|Nat)|Rodovia|Ferrovia|Estrada\s+(?:Municipal|Estadual|Vicinal|de\s)))[A-Z\u00c0-\u00dd][\w.]*")
# "rede de supermercados", "GRANJA EXEMPLAR": a palavra é nome de empresa quando o que a segue não a descreve como obra ou uso
_RE_OBRA_QUE_E_EMPRESA = re.compile(
    r"(?:redes?(?!\s+(?:de\s+)?(?:energia|eletric|agua|esgoto|distribuic|transmiss|alta|baixa|media|drenagem|gas\b|irrigac|adutora|pluvia))|"
    r"(?:granjas?|estufas?|viveiros?|casas?|torres?|tanques?|reservas?|estabulos?|haras)(?=\s+[a-z]))")
_RE_DESCREVE_A_OBRA = re.compile(
    rf"\s*(?:$|[^\w\s]|(?:e|ou|com|sem|em|n[oa]s?|a|ao|que|conforme|segundo|para|d[eoa]s?|onde|cuj[oa]s?|foi|foram|esta|estao|e|sao|soma\w*|mede\w*|totaliza\w*|ja|nao|sim|legal|sede|simples|existentes?|antig\w+|velh\w+|nov\w+|"
    rf"pequen\w+|grandes?|ambienta(?:l|is)|florest\w+|nativ\w+|naturai?s?|artificia\w+|\w+d[oa]s?|\w+ve(?:l|is)|\w+ic[oa]s?|\w+mente|\d\S*|{_CONSTRUCAO_OU_USO})\b)")
# no texto com maiúsculas e minúsculas, o nome próprio pode vir adiante: "pela rede de supermercados Exemplar", "plantação de cana da Usina Exemplar"
_RE_NOME_ADIANTE = re.compile(
    r"[^.;,\n(]{0,60}?\s(?:d[oa]s?\s+(?:[a-z\u00e0-\u00ff]+\s+)?|(?<=dos\s)|(?<=\w\s))(?!(?:Reserva|Legal|APPs?|Mata|Atl|Cil|Nativa|Preserv|Permanente|Rodovia|Estrada|Rio\b|C[o\u00f3]rrego|Ribeir|SP\b|Brach|Braqui|Tifton|Momba|Panicum|"
    r"Eucalyptus|Pinus|Napier|[\u00c1A]rea|Norte|Sul|Leste|Oeste|HA\b|M2))[A-Z\u00c0-\u00dd][a-z\u00e0-\u00ff]{2,}")
_RE_MEDIDA_DA_AREA = re.compile(r"\s*(?:\([^()]{1,20}\)\s*)?(?::|=|\.{2,}|-|d?e(?:\s+de)?|com|totaliza|soma|corresponde\s+a)?\s*(?:cerca\s+de\s+|aproximadamente\s+)?\d")
# depois da medida, por quem a área está ocupada: "5 ha, pelo MST", "4 ha (MST)"
_RE_MEDIDA_E_QUEM = re.compile(r"(?:[^.;\n|]|\.(?=\d)){0,160}?\b(?:por|pel[oa]s?)\s+(?!(?:cento|volta|cerca|hectare|ha\b|alqueire|levantamento|medic|estimativa|georref|aproximad))")
_RE_SIGLA_OU_NOME = re.compile(r"[^;\n|]{0,60}?\d\S*\s*[^\W\d]{0,10}\s*(?:\(|,|[-\u2013\u2014])\s*(?!(?:HA|M2|M|ALQ\w*|APPs?|RL|Matr\w*|Sendo|SENDO|Conforme|CONFORME)\b)[A-Z\u00c0-\u00dd][\w.]*(?:\s+[\w.]+){0,5}\s*(?:[).,;]|$)")


# a frase que fala de gente, de uso em curso ou de quem ergueu a obra não é só de construção: "por uma casa, cujo morador não quis se identificar",
# "por casas de um assentamento", "por galpão onde funciona oficina", "por uma casa em uso"
_RE_GENTE_OU_USO = re.compile(
    rf"\b(?:{_ALGUEM}|{_GENTE}|habitad|habita[m]?\b|em\s+uso|usad[oa]|utilizad|explorad|alugad|alugue|arrenda|locad[oa]|locac|comodat|parceri|cedid|emprestad|assentament|acampament|ocupac|(?:na|sob)\s+(?:a\s+)?posse|invas|invad|"
    r"mora[m]?\b|morand|resid(?:e|em|ia|iam|indo)\b|vive[m]?\b|funciona|opera[m]?\b|irregular|clandestin|"
    r"empresas?\b|igrejas?\b|sindicat|associac|cooperativa|comunidade|movimento\b|entidade|comunitari|oficina|loja|comerci|restaurante|escola|construtora|transportadora|(?<!\bda )usina\s+(?:explora|cultiva))")
_RE_SEM_AUTORIZACAO = re.compile(r"\bsem\s+(?:\w+\s+)?(?:autoriza|permiss|anuencia|consentiment|licenca|alvara)|\b(?:erguid|levantad|construid|edificad|feit|instalad|mantid|plantad|cultivad)[oa]s?\s+(?:pel[oa]s?|por)\s")
# quem informou não é quem usa, salvo se for o morador: "por pastagem, conforme informou o executado"
_RE_QUEM_INFORMOU = re.compile(r",?\s*\b(?:conforme|segundo|consoante|de\s+acordo\s+com)\b(?:(?!\b(?:morador|ocupante|caseir|inquilin|arrendatari))[^,;])*")
_RE_NEGA_O_USO = re.compile(rf"\b(?:nao|sem|nem|fora\s+de|nenhum\w*)\s+(?:\w+\s+){{0,2}}?{_RE_GENTE_OU_USO.pattern[2:]}\w*|\b(?:confront\w+|divisa\w*|proxim[oa]s?|vizinh[oa]s?)\s+(?:com|a|ao|de|do|da)\s[^,]*")
# a obra é "da" ou "de um" alguém que não o próprio imóvel
_RE_OBRA_DE_ALGUEM = re.compile(
    rf"(?:\s+(?!(?:e|com|em|que|n[oa]s?|a[os]?|aos|por|pel[oa]s?|proxim\w+|junto|ate|para|entre|sob|sobre|desde|dentro|dest\w+|nest\w+|objeto|conforme|segundo|parte|area|extensao|cerca)\b)[a-z]+){{0,3}}?\s+(?:d[oa]s?|de\s+(?:um|uma|outr[oa]s?))\s+(?!(?:propri[oa]|mesm[oa]|{_BENS}|sede|campo|tipo|especie|genero|variedade|cultura|solo|regiao|lado|norte|sul|leste|oeste|entrada|seculo|decada|ano|"
    rf"epoca|lazer|padrao|total|imovel|pavimento|andar|quarto|{_CONSTRUCAO_OU_USO})\b)\w")
_RE_OBRA_ERGUIDA = re.compile(r"(?:benfeitoria|construc|edificac|casa|sede|residencia|galp|barrac|edicula|instalac|lavoura|plantac|cultura|cana|pasto|granja|estufa|silo|pomar|curra|viveiro|torre|past|eucalip|reflorest)")


def _fala_de_gente_ou_uso(cauda: str) -> bool:
    cauda = _RE_QUEM_INFORMOU.sub(" ", cauda)
    return bool(_RE_SEM_AUTORIZACAO.search(cauda) or _RE_GENTE_OU_USO.search(_RE_NEGA_O_USO.sub(" ", cauda)))


def _so_a_casa_deles(depois: str) -> bool:
    """"Por uma casa de funcionários da fazenda": sem outra construção na lista, quem ocupa são eles. "Uma casa sede, uma casa de caseiro e um curral" descreve."""
    casa = _RE_CASA_DELES.search(depois)
    return bool(casa) and not re.search(rf"\b{_CONSTRUCAO_OU_USO}", depois[:casa.start()] + " " + depois[casa.end():])


def _diz_quem_ocupa_a_area(depois: str, original: str) -> bool:
    por = _RE_MEDIDA_E_QUEM.match(depois)
    if por and not _por_construcao(" por " + depois[por.end():], " por " + original[por.end():] if original else ""):
        return True
    return bool(_RE_GENTE_NA_RESSALVA.search(depois[:100]) or _RE_SIGLA_OU_NOME.match(original))



def _por_construcao(depois: str, original: str = "") -> bool:
    """"Ocupado por" casa, benfeitoria, lavoura ou mata, sem que a frase diga de quem. ``original``: o mesmo trecho, com as maiúsculas."""
    depois = re.match(r"[^.;?\n]{0,200}", depois).group(0)
    uso = _RE_POR_CONSTRUCAO_OU_USO.match(_RE_TIPO_DE_CASA.sub(lambda m: "casa".ljust(len(m.group(0))), depois))
    if not uso or _so_a_casa_deles(depois) or _RE_NOME_PROPRIO_A_SEGUIR.match(original):
        return False
    if re.match(r"(?:\s+d[eoa]s?\s+\w+)?\s+(?:irregular|clandestin|invadid|precari|em\s+(?:plen[oa]\s+)?(?:atividade|funcionamento|operacao)|habitad)", depois[uso.end():]) or re.match(r"barrac[oa]?s?\b", uso.group("obra")):
        return False  # "por construções irregulares", "por 12 barracos", "por granja em atividade": há quem as use
    if original[:uso.end()].isupper() and re.match(r"(?:torres|rios|lagos|laranjeiras)$", uso.group("obra")) and not re.match(r"\s*\w", depois[uso.end():]):
        return False  # "OCUPADO POR TORRES": em maiúsculas, não se sabe se é obra ou sobrenome
    empresa = _RE_OBRA_QUE_E_EMPRESA.match(uso.group("obra") + depois[uso.end():])
    if empresa and (empresa.group(0).startswith("rede") and re.match(r"\s*\w", depois[uso.end():]) or not _RE_DESCREVE_A_OBRA.match(depois, uso.end())):
        return False
    if original and not original[:uso.end()].isupper() and _RE_NOME_ADIANTE.match(original, uso.end("obra") - 1):
        return False
    if re.match(r"casa|sede|residencia|barrac|edicula", uso.group("obra")) and _RE_CASA_DE_ALGUEM.match(depois, uso.end()) and not _RE_TIPO_DE_CASA.match(depois, uso.start("obra")):
        return False
    sem_o_tipo = _RE_TIPO_DE_CASA.sub(lambda m: " " * len(m.group(0)), depois)
    if _fala_de_gente_ou_uso(sem_o_tipo[uso.end():]) or _RE_OBRA_ERGUIDA.match(uso.group("obra")) and _RE_OBRA_DE_ALGUEM.match(sem_o_tipo, uso.end()):
        return False
    return not _RE_USO_DE_ALGUEM.search(sem_o_tipo, uso.end())


def obra_de_alguem(depois: str) -> bool:
    """"Ocupado por pastagem do vizinho", "por cana em parceria agrícola", "por lavoura sob os cuidados do meeiro": há gente."""
    depois = re.match(r"[^.;?\n]{0,200}", depois).group(0)
    deles = _so_a_casa_deles(depois)
    depois = _RE_TIPO_DE_CASA.sub(lambda m: "casa".ljust(len(m.group(0))), depois)
    obra = _RE_POR_CONSTRUCAO_OU_USO.match(depois)
    if obra and deles:
        return True
    if obra and re.search(r"\bcom\s", obra.group(0)) and re.match(rf"\s+(?:por|pel[oa]s?)\s+(?!(?:volta|cerca|meio|tod[oa]|parte|aproximad\w+|sementeira|\d\S*|{_CONSTRUCAO_OU_USO})\b)\w", depois[obra.end():]):
        return True  # "ocupada com soja por Fulano"
    return bool(obra) and (_fala_de_gente_ou_uso(depois[obra.end():]) or bool(_RE_OBRA_ERGUIDA.match(obra.group("obra")) and _RE_OBRA_DE_ALGUEM.match(depois, obra.end())))


# "confronta com terras ocupadas por Fulano", "ao norte, com gleba ocupada por posseiros": é o imóvel do confrontante. O que cala é
# a confrontação ligada ao próprio termo; em "divisa com rio, imóvel ocupado" e "ao norte do município, com casa ocupada", a frase já voltou
_TERRA_VIZINHA = rf"(?:(?:uma?|as|os|a|o|outr[oa]s?)\s+)?(?!casas?\b)(?:terras|{_BENS}|posses?|quinh(?:ao|oes))(?:\s+(?!(?:e|esta|estao|que|com|de|em)\b)\w+)?\s+$"
_PONTO_CARDEAL = r"(?:norte|sul|leste|oeste|nascente|poente|nordeste|sudeste|noroeste|sudoeste|direit[oa]|esquerd[oa])"
_CONFRONTA = r"(?:confront(?:a|am|ando|ante|ac(?:ao|oes))|confin(?:a|am|ando)|divisas?|divid(?:e|em|indo)|limit(?:a|am|ando)(?:-se)?|limites?)"
_RE_TERRA_DO_CONFRONTANTE = re.compile(
    rf"(?:\b{_CONFRONTA}(?:\s+(?:ainda|tambem|a[oi]s?|pel[oa]s?|n[oa]s?|lado|face|fundos|{_PONTO_CARDEAL}|e)){{0,5}}\s*,?\s+com\s+|"
    rf"(?:^|[;:.]|\b{_CONFRONTA}\b[^;.]{{0,160}}?[,\s]e?)\s*(?:e\s+)?(?:(?:ao|pelo|a|na)\s+(?:lado\s+|face\s+)?{_PONTO_CARDEAL}|(?:aos|pelos|nos)\s+fundos|(?:d?o\s+)?(?:marco|vertice|ponto)\s+\w+)\s*,?\s+com\s+)"
    rf"{_TERRA_VIZINHA}")
# na lista de confrontantes, "terras" e "posse" são sempre de outro: "confronta com terras de Fulano, terras ocupadas por posseiros e o córrego"
_RE_TERRAS_NA_LISTA = re.compile(rf"\b(?:confront(?:a|am|ando)|limit(?:a|am|ando)(?:-se)?)\b(?:(?!\b{_BENS}\b)[^.;:])*\scom\s(?:(?!\b{_BENS}\b)[^.;:])*(?:,|\se)\s+(?:com\s+)?(?:as\s+)?(?:terras|posses?|quinh(?:ao|oes))\s+$")
# "... área ocupada por posseiros dentro do próprio imóvel", "as terras ocupadas por posseiros somam 3 ha": a frase voltou ao imóvel
_RE_VOLTA_DO_CONFRONTANTE = re.compile(
    r"[^.;]{0,160}?\b(?:dentro|interior|internamente|(?:d|n)[oa]\s+propri[oa]\s+(?:imovel|sitio|fazenda|chacara|propriedade|area)|(?:ha|hectares?|alqueires?|%|m2|m\u00b2|parte)\s+d[oa]\s+(?:imovel|sitio|fazenda|chacara|propriedade|area\s+total)|"
    r"(?:imovel|sitio|fazenda|chacara)\s+(?:avaliand|penhorad|leiload|periciad|vistoriad)\w*)\b|"
    r"(?:(?!\b(?:onde|ate|que|segue|dai)\b)[^.;,]){0,80}?\s(?:soma[m]?|totaliza[m]?|corresponde[m]?|abrange[m]?|representa[m]?|esta|estao|sao|precisa[m]?|devera[o]?|deve[m]?|sera|serao)\b")
# "não procede a informação de que o imóvel está desocupado"; "..., o que não é verdade"
# onde começa outra oração: depois destas palavras o sujeito já pode ser outro, e o gatilho de antes não alcança o termo
_OUTRA_ORACAO = (r"(?:e|ou|mas|porem|contudo|todavia|entretanto|enquanto|pois|porque|porquanto|embora|apesar|ja|visto|sendo|estando|tendo|havendo|quando|se|caso|onde|cuj[oa]s?|que|qual|ha|tem|possui|"
                 r"foi|foram|houve|teve|ocorr\w+|realiz\w+|impossibilit\w+)")
_MESMA_ORACAO = rf"(?:(?!{_OUTRA_ORACAO}\b)[\w/-]+\s+)"
_QUE_ESTA = (rf"que\s+{_MESMA_ORACAO}{{0,6}}(?:se\s+)?(?:esta|estao|estava[m]?|estej\w+|estivess\w+|estaria[m]?|encontr\w+(?:-se)?|ach\w+(?:-se)?|foi|foram|fo(?:sse|ssem)|seja[m]?|e|sao|era[m]?|continu\w+|permane\w+)\s+"
             r"(?:(?!(?:e|que|no|na|em|o|a)\b)\w+\s+){0,2}$")
_RE_E_FALSO_QUE_ESTA = re.compile(
    rf"(?:\bnao\s+(?:procede\w*|corresponde\w*|condiz\w*|reflete\w*|confere\w*|e\s+(?:verdade\w*|corret[oa]|cert[oa]|exat[oa]|veridic[oa]|fato))|\b(?:e|sao|era|foi)\s+(?:\w+mente\s+)?(?:fals[oa]s?|inveridic[oa]s?|inexat[oa]s?|"
    rf"incorret[oa]s?|errad[oa]s?|erronea|improcedentes?|equivocad[oa]s?)|\binverdade|\bdesment\w+|(?<!\bnao )\bneg(?:a|am|ou|aram))\s+{_MESMA_ORACAO}{{0,8}}{_QUE_ESTA}|"
    rf"\b(?:erronea|equivocada|falsa|incorreta|indevida|inveridica)mente\s+{_MESMA_ORACAO}{{0,5}}$")
_RE_VERSAO_DE_QUE_ESTA = re.compile(rf"\b(?:informac|alegac|noticia|declarac|afirmac|relato|versao|assertiva)\w*\s+{_MESMA_ORACAO}{{0,4}}de\s+{_QUE_ESTA}")
_RE_A_VERSAO_E_FALSA = re.compile(
    rf"\s+{_MESMA_ORACAO}{{0,8}}?(?:nao\s+(?:procede|e\s+verd|corresponde|condiz|confere|se\s+confirm|restou\s+(?:comprov|confirm|provad))|(?:e|sao)\s+(?:fals|inveridic|inexat|incorret|improced))")
# "..., e o imóvel está desocupado": a oração afirma por si, e o desmentido ou a dúvida de antes é de outra coisa
_RE_AFIRMA_POR_SI = re.compile(
    rf"(?:[,;:]|\b(?:e|mas|porem|contudo|todavia|entretanto|pois|porque|porquanto|enquanto|sendo\s+que|ja\s+que|uma\s+vez\s+que|visto\s+que))\s+(?=(?:[oa]s?\s+|est[ea]\s+|ess[ea]\s+)?{_REFERIDO_BEM}(?:{_BENS}|{_CASA})\b"
    rf"(?:\s+(?!{_OUTRA_ORACAO}\b)\w+){{0,4}}?\s+(?:se\s+)?(?:esta|encontra(?:-se)?|acha(?:-se)?|permanece|segue|continua)\s+(?:\w+\s+){{0,2}}$)")
_RE_E_FALSO_QUE = re.compile(
    r"(?:\bnao\s+(?:procede\w*|corresponde\w*|condiz\w*|reflete\w*|confere\w*|e\s+(?:verdade\w*|corret[oa]|cert[oa]|exat[oa]|veridic[oa]|fato))|\b(?:e|sao|era|foi)\s+(?:\w+mente\s+)?(?:fals[oa]s?|inveridic[oa]s?|inexat[oa]s?|"
    r"incorret[oa]s?|errad[oa]s?|erronea|improcedentes?|equivocad[oa]s?)|\b(?:erronea|equivocada|falsa|incorreta|indevida|inveridica)mente\b|\binverdade|\bdesment\w+|(?<!\bnao )\bneg(?:a|am|ou|aram)\s+(?:\w+\s+){0,2}?que)\b[^,;:]*$")
_RE_VERSAO_DE_QUE = re.compile(r"\b(?:informac|alegac|noticia|declarac|afirmac|relato|versao|assertiva)\w*\s+(?:\w+\s+){0,4}?de\s+que\b[^,;:]*$")
# "..., o que não corresponde à realidade", "..., mas o oficial constatou o contrário"
_RE_DESMENTIDO_A_SEGUIR = re.compile(
    r"[^.;]{0,80}?,?\s+(?:(?:o\s+que|o\s+qual|fato\s+(?:este\s+)?que|informacao\s+(?:esta\s+)?que|mas\s+(?:isso|isto|tal)|porem\s+(?:isso|isto|tal)|todavia)\s+(?:\w+\s+){0,2}?nao\s+(?:procede|e\s+(?:verd|corret|exat)|corresponde|"
    r"condiz|confere|reflete|se\s+(?:confirm|verific))|(?:mas|porem|contudo|todavia|entretanto|enquanto)\b[^.;]{0,80}?\b(?:o\s+contrario|o\s+oposto|situacao\s+divers|realidade\s+divers))")
_RE_E_FALSO_DEPOIS = re.compile(r"[^.;]{0,80}?\b(?:nao\s+(?:procede|e\s+verd|corresponde|condiz|confere|se\s+confirm|foi\s+confirm|restou)|(?:e|sao)\s+(?:fals|inveridic|inexat|incorret|improced))")
_RE_SEM_GARANTIA = re.compile(
    r"\b(?:nao\s+(?:se\s+)?(?:(?:ha|existe)\s+(?:qualquer\s+|nenhuma\s+)?(?:garantia|certeza|confirmac\w+)|(?:pode\s+)?(?:garant|assegur|atest|certific|responsabiliz|promet|confirm|afirm)\w+)|"
    r"sem\s+(?:garantia|certeza|confirmac\w+))\b[^,;:]*$")
_RE_EM_DUVIDA = re.compile(r"(?<!nao ha )(?<!nao resta )(?<!nao restam )(?<!sem )\bduvidas?\b[^,;]*$|\baparent\w+\b[^,;]*$|\b(?:aleg|sustent)(?:a|am|ou|aram)\s+(?:\w+\s+){0,2}?que\b[^,;]*$|"
                           r"\bninguem\s+\w+\s+que\b[^,;]*$")
_RE_VAZIO_NO_PASSADO = re.compile(r"\b(?:esteve|estiveram|antes|anteriormente|outrora|estaria[m]?)\s+(?:\w+\s+){0,2}?$|\bem\s+(?:tese|principio)\s*,?\s+$")
# "foi desocupado em 2019 e novamente invadido em 2021": quem entrou depois é lido à parte
_RE_TOMADO_DE_NOVO = re.compile(
    r"[^.;]{0,100}?\b(?:(?:novamente|depois|posteriormente|em\s+seguida|logo|e|mas|porem|sendo|tendo\s+sido|foi|foram|quando|volt(?:ou|aram|ando)\s+a\s+ser|pass(?:ou|aram|ando)\s+a\s+ser)\s+(?:\w+\s+)?(?:(?:re)?invadid|ocupad)[oa]s?\b|reocupad|reinvadid|"
    r"(?:re)?invadi(?:u|ram)\b|reocup(?:ou|aram)\b)")
_RE_NAO_FOI_TOMADO = re.compile(r"\b(?:nao|nunca|jamais|nem|sem)\s+(?:\w+\s+){0,4}$")
# "está desocupado, com exceção da casa do caseiro", "... mas há um caseiro", "... e na outra mora o caseiro"
_RE_MENOS_ALGUEM = re.compile(
    rf"[^.;]{{0,80}}?(?:{_RESSALVA_DA_RESPOSTA}(?!{_RESSALVA_VAZIA})[^.;]{{0,60}}?\b(?:{_ALGUEM}|{_BEM_OU_CASA}\b)|"
    rf"\b(?:mas|porem|contudo|entretanto|todavia|embora|e)\b(?P<ate>[^.;]{{0,60}}?)\b(?:(?:ha|existem?|permanecem?|reside[m]?|mora[m]?|vive[m]?|habita[m]?|dorme[m]?)\s+(?:[^.;,]{{0,30}}?\s)?{_ALGUEM}|"
    rf"(?:usad|utilizad|explorad|cultivad|cuidad)[oa]s?\s+(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_ALGUEM})|"
    rf"\b(?:mas|porem|contudo|entretanto|todavia|embora|e|apenas|somente|so)\b(?P<ate2>[^.;]{{0,40}}?)\b(?!vizinh|confront|autor|credor|exequente){_ALGUEM}(?:\s+(?!nao\b|nunca\b)\w+){{0,3}}?\s+(?:retorn|voltou|voltaram|permanec|continua|resid|mora|ocupa|dorm|mantem)"
    r"(?!\w*\s+(?:em\b|fora\b|com\b|n[oa]s?\s+(?:cidade|municipio|rua|bairro|endereco|capital|exterior|avenida)\b))|"
    rf",\s+(?P<ate3>(?:\w+\s+)?)(?:havendo|permanecendo|ficando|restando|existindo|residindo|morando)\s+(?:(?!nao\b|sem\b|nenhum)\w+\s+){{0,4}}?{_ALGUEM})")
_RE_TOMADO_DEPOIS = re.compile(r"[^.;]{0,80}?\b(?:(?:re)?invadi|ocupad|ocupou|ocuparam|reocup|ate\s+(?:\w+\s+de\s+)?(?:19|20)\d\d)")
# o verbo no presente ou no passado, colado no termo, diz como o imóvel está; o dever, a promessa e a ordem, como ele deve ficar
_RE_ESTADO_DITO = re.compile(
    r"\b(?:esta|estao|encontra(?:m)?(?:-se)?|acha(?:m)?(?:-se)?|permanecem?|seguem?|continuam?|constam?(?:\s+como)?|foi|foram|restou)\s+(?:(?!(?:ser|sendo)\b)\w+\s+){0,2}$")
_RE_A_DESOCUPAR = re.compile(
    r"\b(?P<modo>dev(?:e|em|era|erao|eria|eriam|endo)|tera|terao|te(?:m|ndo|ria)\s+(?:de|que)|precisam?|necessitam?|sera|serao|seria|seriam|ha\s+de|a\s+ser|para\s+ser|ser|estar(?:a|ao)|ficar(?:a|ao)|fiquem?|permaneca[m]?|entreg(?:a|am|ar|ara|arao|aria|ue|uem|ando)|"
    r"devolv(?:e|em|er|era|erao|a|am)|restitu(?:i|ir|ira)|comprom\w+|obrig\w+|promet\w+|ficar|recebera|deixar|deixara)\b"
    rf"(?P<entre>(?:\s+(?!(?:e|mas)\s+[oa]s?\s+{_BENS}\b)[\w-]+){{0,8}}?)\s+$")
_RE_NAO_ANTES = re.compile(r"\bnao\s+(?:(?:se|lhe)\s+)?$")
# "imóveis ocupados não poderão ser visitados", "a visita a imóvel ocupado depende de ...": a cláusula é de qualquer imóvel. O título
# "Imóveis ocupados, desocupação por conta do arrematante", o numeral ("2 imóveis ocupados") e o artigo ("visita ao imóvel ocupado") falam destes
_PROVIDENCIA_COM = (r"(?:visita\w*|visto?ri\w*|compras?|aquisic\w+|arremata\w+|riscos?|despes\w+|custos?|desocupac\w+|imiss\w+|entrega|respons\w+|respond\w+|reclam\w+|regras?|politica|"
                    r"condic\w+|procediment\w+)")
_QUANTOS_BENS = r"(?:\d+|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|amb[oa]s(?:\s+[oa]s)?|tod[oa]s(?:\s+[oa]s)?|[oa]s\s+(?:dois|duas|tres|quatro|\d+)|est[ea]s|ess[ea]s|[oa]s\s+referid[oa]s)"
_RE_IMOVEIS_EM_GERAL = re.compile(rf"(?<!\w)(?P<de>(?:[dn]?[oa]s|pel[oa]s|aos|de|em|para|a|por|sobre|com)\s+)?\b(?:imoveis|bens|unidades)\s+$")
_RE_ESTES_IMOVEIS = re.compile(rf"(?<!\w){_QUANTOS_BENS}\s+(?:\w+\s+)?(?:imoveis|bens|unidades)\s+$")
_RE_IMOVEL_EM_GERAL = re.compile(
    rf"\b{_PROVIDENCIA_COM}\b(?!\s+(?:\w+\s+)?(?:realizad|efetuad|feit))(?:(?!\b{_BENS}\b)[^.;,:]){{0,40}}?\s(?:de|a|em|por|para)\s+(?:um\s+|qualquer\s+|eventua\w+\s+)?(?:imove(?:l|is)|bem|bens)\s+$")
_RE_REGRA_DE_TODOS = re.compile(  # colada no termo e no plural: com a vírgula ("Imóveis ocupados, cabe ao arrematante ...") é o título do anúncio
    r"\s+(?:(?:nao|so|somente|apenas|tambem)\s+)?(?:pod(?:em|erao|eriam)|dev(?:em|erao|eriam)|serao|terao|seguem|seguirao|dependem|dependerao|exigem|exigirao|precisam|necessitam|cabem|ficam|ficarao|corre(?:m|rao)|obedecem|sujeitam|permitem|"
    r"sao\s+(?:de|por|permitid|vedad|proibid|visit|vendid|entreg|d[oa]\s+(?:arremat|compr)))\b|\s+sao\s+(?:permitid|vedad|proibid|visit|vendid|entreg)")
# o que faz de "a visita a imóvel ocupado ..." uma regra; "vistoria de imóvel ocupado" e "arrematação de imóvel ocupado, desocupação por conta do
# comprador" contam o que houve ou anunciam o imóvel
_RE_REGRA_A_SEGUIR = re.compile(
    r"\s+(?:(?:nao|so|somente|apenas|tambem)\s+)?(?:(?:e|sao|sera|serao|esta|estara|fica|ficam|ficara|ficarao)\s+(?:\w+\s+)?(?:permitid|vedad|proibid|admitid|autorizad|sujeit|condicionad|a\s+cargo|por\s+conta|de\s+(?:inteira|exclusiva|respons)|"
    r"d[oa]\s+(?:arremat|compr|adquir))|depend|exig|requer|precis|necess|corre(?:m|ra|rao)?\b|cab(?:e|em|era|erao)\b|segue[m]?\b|seguira|obedec|sujeit|pode(?:m|ra|rao)?\b|deve(?:m|ra|rao)?\b|permit|implica)")
_RE_REGRA_ANTES = re.compile(
    r"\b(?:nao\s+(?:e|sera|sao|serao)\s+(?:permitid|admitid|possive|autorizad)|e\s+(?:vedad|proibid|permitid)|vedad|proibid|proibe|assum\w+|riscos?|regras?|politica|condic\w+|procediment\w+|responsab|respond|nao\s+(?:se\s+)?(?:permit|admit|aceit|realiz|autoriz)|nao\s+(?:ha|havera)\s+visit)")
_RE_REGRA_DA_DESOCUPACAO = re.compile(r"\s*[,:]?\s*(?:(?:[ao]s?\s+)?(?:desocupac|visita|despes|provid|chaves|entrega|arremat|compr|adquir|imiss|responsab)|cabendo|cab(?:e|era)|pod|dev|sera|correr)")
# "não será aceita desistência por estar ocupado", "não poderá alegar que está ocupado": o que se nega é o direito de quem compra
_DIREITO_DE_QUEM_COMPRA = (r"(?:desist\w+|reclam\w+|abatiment\w+|desconto\w*|indeniz\w+|restitui\w+|devoluc\w+|devolv\w+|evicc\w+|vicios?|ressarc\w+|reembols\w+|cancelament\w+|anula\w+|nulidade|rescis\w+|"
                           r"alega\w*|aleguem?|invocar?|arrepend\w+|questiona\w+|impugna\w+|recus\w+|reduc\w+(?!\s+d[oa]\s+(?:valor\s+d[ea]\s+)?avaliac)|direitos?(?!\s+a[os]?\s+(?:\w+\s+)?(?:prazo|recurso|defesa|moradia|retencao|permanenc))|pretext\w+|desfaz\w+)")
_POR_ESTAR = r"(?:por|em\s+(?:razao|virtude|funcao|decorrencia|face)\s+d[eo]|por\s+(?:causa|forca|conta|motivo)\s+d[eo]|devido\s+ao?|com\s+(?:base|fundamento)\s+em|sob\s+\w+(?:\s+\w+)?\s+de|motivad[oa]s?\s+por|a\s+pretexto\s+de|pel[oa]|de|n[oa]|a[o]?|o|que)"
_RE_NEGA_O_DIREITO_ANTES = re.compile(
    rf"\b(?:(?:nao|nem|nunca|jamais|tampouco)\s+(?:(?:se|lhe|mais)\s+)?(?:sera|serao|seja\w*|cab\w+|havera|ha\b|pod\w+|dev\w+|admit\w+|aceit\w+|assist\w+|tera|terao|e\s+(?:admit|aceit|permit|motiv|possiv)\w*|sao\s+(?:admit|aceit|permit)\w*|dara|da\b|"
    rf"ensej\w+|gera(?:ra)?\b|justific(?:a|am|ara|arao|aria)\b|autoriz(?:a|am|ara|arao|aria)\b|constitu(?:i|ira)\b|configur(?:a|ara)\b)|(?:e|fica|sera)\s+vedad[oa]s?|vedad[oa]s?|nenhum\w*|sem\s+(?:qualquer\s+)?direito|renunci\w+)\b"
    rf"(?:\s+(?!{_OUTRA_ORACAO}\b)[\w/-]+){{0,10}}?\s+{_DIREITO_DE_QUEM_COMPRA}\b(?!\s+d[ao]s?\s+(?:chaves?|posse|visita|vistoria))(?:\s+(?!{_OUTRA_ORACAO}\b|{_BENS}\b)[\w/-]+){{0,10}}?\s+{_POR_ESTAR}\s+(?:(?:pelo\s+|o\s+|do\s+)?fato\s+d[eo]\s+)?(?:(?:[oa]s?\s+)?{_BENS}\s+)?$|"
    rf"\b(?:isent\w+|exim\w+|nao\s+(?:se\s+)?respon\w+)(?:\s+(?:de\s+)?(?:(?:qualquer|toda|inteira)\s+)?respons\w+)?(?:\s+(?:[oa]\s+)?(?:leiloeir[oa]|vendedor[a]?|comitente|banco|credor[a]?|exequente))?\s+(?:por|pelo\s+fato\s+de|em\s+(?:razao|virtude)\s+d[eo])\s+(?:(?:o\s+)?fato\s+de\s+)?(?:(?:[oa]s?\s+)?{_BENS}\s+)?$")
# "estar o imóvel ocupado não é motivo de desistência", "o fato de estar ocupado não exime o arrematante": o verbo no presente ou no futuro e o
# direito de quem compra. "Não impediu a avaliação", "não invalida o laudo" e "apesar de estar ocupado" relatam um fato
_DO_ARREMATANTE = (rf"(?:{_QUEM_PAGA}|{_DIREITO_DE_QUEM_COMPRA}|arremata\w+|leil\w+|venda|alienac\w+|pagamento|obrigac\w+|lances?|negocio|compra|responsab\w+|evicc\w+|imissao)\b")
_RE_NEGA_O_DIREITO_DEPOIS = re.compile(
    rf"(?:\s+(?!{_OUTRA_ORACAO}\b)[\w/-]+){{0,12}}?\s*,?\s*\bnao\s+(?:(?:lhe|se)\s+)?(?:(?:e|sera|constitui|constituira|configura|configurara|serve|servira|servindo)\s+(?:de\s+|como\s+|por\s+)?(?:\w+\s+)?(?:motiv|causa|justific|fundament|raz(?:ao|oes)|vicio|evicc|obice|impediment|desculpa|pretext)\w*(?!\s+(?:para|d[eoa])\s+(?:[oa]\s+)?(?:vistoria|avaliac|visita|pericia|diligencia|laudo))|"
    rf"(?:exime|eximira|isenta|isentara|desobriga|desobrigara)\b|(?:autoriza|autorizara|enseja|ensejara|justifica|justificara|implica|implicara|impede|impedira|anula|anulara|invalida|invalidara|afasta|afastara)\b(?:\s+(?!{_OUTRA_ORACAO}\b)[\w/-]+){{0,3}}?\s+{_DO_ARREMATANTE}|"
    r"gera(?:ra|ndo)?\s+(?:\w+\s+)?(?:direito|abatim|indeniz|desist|respons|evicc)\w*|(?:da|dara|dando|confere|conferira|assegura)\s+(?:\w+\s+)?direito|sera\s+(?:aceit|admitid)\w*|podera\s+ser\s+(?:alegad|invocad|motiv|usad)\w*)")
# a própria frase conta que se viu a ocupação: "..., como de fato está", "..., conforme certidão do oficial"
_RE_E_FATO = re.compile(
    r"\b(?:de\s+fato|efetivamente|como\s+(?:esta|consta|se\s+v|verific|constat|certific)\w*|(?:conforme|segundo|consoante)\s+(?:[oa]\s+)?(?:certid|auto\b|laudo|constat|verific|certific|relat|fotos?\b|oficial|perit|avaliador|vizinh)\w*|"
    r"(?:constatad|verificad|certificad|confirmad)[oa])(?!\w)|\bque\s+(?:se\s+)?(?:constat|verific|certific|confirm)")
# depois do que se excluiu, o texto diz que alguém ocupa: "..., pois quem o ocupa é o executado", "...; hoje o ocupa o arrendatário"
_RE_ALGUEM_OCUPA = re.compile(r"[^.?!]{0,160}?\b(?:(?:quem|hoje|que|atualmente|agora)\s+(?:[oa]s?\s+)?(?:ocupa[m]?|habita[m]?|reside[m]?|mora[m]?)\b|ocupantes?\s+(?:atua\w+\s+)?(?:e|sao)\b|(?:mas|e)\s+sim\s+(?:por|pel[oa]s?)\b|(?:ali|la|nele|nela|local|imovel)\s+(?:reside[m]?|mora[m]?|vive[m]?)\b)")
_RE_APESAR_DE = re.compile(r"\b(?:apesar|embora|despeito|obstante|pese|mesmo|malgrado)\b[^,;]*$")
# "por estar ocupado", no começo da oração, é a causa do que vem depois, e vale como fato
_RE_POR_CAUSA_DE = re.compile(r"(?:\bpor|\b(?:em\s+(?:razao|virtude|funcao|decorrencia|face)|por\s+(?:causa|forca|conta|motivo)|devido|visto|haja\s+vista|motivo|causa|razao)(?:\s+(?:de|a|d[oa]|ao|pel[oa]))?\s*:?|\bpel[oa])\s*(?:(?:(?:o|ao|do|pelo)\s+)?(?:fato|circunstancia)\s+(?:de|do)\s+)?(?:(?:[oa]s?\s+)?" + _BENS + r"\s+)?$")
_RE_RISCO_DE = re.compile(rf"\b(?:riscos?|possibilidade|hipotese|eventualidade|probabilidade|chance)\b(?:[^.;:]{{0,40}}?\b(?:o|a|os|as))?\s+(?:de|da|do)\s+(?:(?:[oa]s?\s+)?{_BENS}\s+)?$")
_RE_DESCONHECE = re.compile(r"\b(?:desconhec\w+|ignorancia|alegac\w+|risco)\b[^,;]*\bque\b[^,;]*$")
# "o risco de o imóvel estar ocupado", "estar o imóvel ocupado não é motivo"
_RE_ESTAR_OCUPADO = re.compile(
    rf"\b(?:estar|estarem|encontrar(?:em)?(?:-se)?|achar(?:em)?(?:-se)?|permanecer(?:em)?|ser|serem|ficar(?:em)?)\s+(?:[oa]s?\s+)?(?:{_BENS}\s+)?(?:\w+\s+){{0,2}}?$")
_RE_RELATA_ESTAR = re.compile(
    rf"\b(?:{_CONSTATAR}|inform|declar|relat|afirm|diss|consta|confess|reconhec|esclarec|respond|pod(?:e|em|era|erao|eria|endo)\b)\w*\s+(?:[oa]s?\s+)?(?:{_BENS}\s+)?(?:\w+\s+)?$")
# passado: "esteve ocupado até 2020", "era ocupado por posseiros, já retirados", "antes ocupado por posseiros"
_COMO_ESTEVE = r"(?:\w+mente|sempre|ja|tambem|tod[oa]|sido|novamente|antes|outrora)"
_RE_PASSADO = re.compile(  # entre o verbo e o termo só cabe advérbio: em "o oficial esteve no imóvel ocupado", quem esteve foi o oficial
    r"\b(?:(?P<acabado>(?:esteve|estiveram)|(?:havia|tinha|teria|tendo|ter)\s+sido|(?P<evento>ja\s+(?:foi|foram)))|(?P<era>era|eram)|(?P<estava>estava[m]?|encontrava[m]?(?:-se)?|achava[m]?(?:-se)?)|(?P<foi>foi|foram))"
    rf"\s+(?:{_COMO_ESTEVE}\s+){{0,2}}$|"
    # a data é da ocupação só quando vem colada no termo e no imóvel: "IPTU pago até 2025, ocupado" fala do imposto
    rf"(?:^\W*|(?<!\bd[oa]\s)\b{_BENS}\s*,?\s+|[,(]\s*|\be\s+)(?P<adverbio>(?:antes|anteriormente|outrora|antigamente|no\s+passado|ate\s+entao)\s+)$|"
    rf"(?:^\W*|(?<!\bd[oa]\s)\b{_BENS}\s*,?\s+)(?P<prazo>ate\s+(?:\w+\s+de\s+)?(?:19|20)\d\d\s+)$")
_RE_AINDA = re.compile(
    r"\b(?:continua\w*|permanec\w*|ainda(?!\s+que)|sempre|desde|(?:voltou|voltaram|novamente|reocup\w+|reinvad\w+)|ate\s+(?:hoje|agora|[oa]s?\s+(?:presente|momento|data|dias?))|"
    r"(?:hoje|agora|atualmente)\s+(?:por|pel[oa]s?))\b")
# o fim da ocupação só conta quando a própria oração o dá por acontecido, com o mesmo sujeito: "já retirados", "que saíram em 2019", "hoje
# está vazio". "Não foram retirados", "a serem retirados", "que deixou o oficial entrar", "e a piscina está vazia" e "contrato até 2029", não
_ATE_O_ANO = r"\bate\s+(?:(?:o\s+ano\s+de|meados\s+de|[a-z]+\s+de|\d{1,2}/|\d{1,2}/\d{1,2}/)\s*)?(?:19|20)\d\d\b"
_RE_FIM_DA_OCUPACAO = re.compile(
    r"\b(?:(?P<retirado>(?:retirad|removid|despejad|expuls)[oa]s?)|(?P<retomado>(?:reintegrad|retomad|recuperad|devolvid|desocupad|restituid)[oa]s?)|(?P<saiu>saiu|sairam|mudou(?:-se)?|mudaram(?:-se)?|deixou|deixaram|"
    r"desocupou|desocuparam)|(?P<vazio>livres?|vazi[oa]s?|vag[oa]s?|abandonad[oa]s?|fechad[oa]s?|desabitad[oa]s?|sem\s+(?:uso|ocupac\w+|ocupantes?|morador\w*))|"
    r"(?P<prazo>ate\s+(?:(?:o\s+ano\s+de|meados\s+de|[a-z]+\s+de|\d{1,2}/|\d{1,2}/\d{1,2}/)\s*)?(?P<ano>(?:19|20)\d\d)|(?:entre\s+(?:19|20)\d\d\s+e|de\s+(?:19|20)\d\d\s+a)\s+(?P<ano2>(?:19|20)\d\d))|(?P<passado>no\s+passado))\b")
_RE_OUTRA_ORACAO_DA_FRASE = re.compile(r"[,:]|\b(?:e|mas|porem|contudo|todavia|enquanto|pois|porque)\b")
_RE_NAO_ACONTECEU = re.compile(
    r"\b(?:nao|nunca|jamais|nem|sem|nenhum\w*|ninguem|ainda|ser|serem|sera|serao|seria\w*|seja\w*|dev\w+|recus\w+|resist\w+|neg(?:a|am|ou|aram)|aguard\w+|pende\w+|determin\w+|orden\w+|mandado|prazo|a\s+fim|poder\w*|pretend\w+|"
    r"quer\w*|visando|para|depois\s+que|apos|desde\s+que|assim\s+que|logo\s+que|ac(?:ao|oes)|pedid\w*|requer\w*|liminar|promet\w+|comprom\w+|caso|se\s+for\w*|quando\s+for\w*)\b")
_RE_SO_LIGACAO = re.compile(
    rf"\W*(?:(?:que|[oa]s?|qua(?:l|is)|hoje|atualmente|agora|ja|posteriormente|depois|logo|entao|finalmente|recentemente|estando|tendo|havendo|sido|foi|foram|esta|estao|estava|encontra|encontrando|encontrava|acha|ficou|ficaram|permanece|se|est[ea]s?|ess[ea]s?|el[ea]s?|"
    rf"mesm[oa]s?|tod[oa]s|amb[oa]s|voluntariamente|espontaneamente|amigavelmente|em|(?:19|20)\d\d|ano|apos|inclusive|sendo|no|na|data|momento|porem|com|totalmente|completamente|[a-z]+mente|(?!casas?\b){_BENS})\b\W*)*$")
_RE_CONTRATO = re.compile(r"\b(?:contrat|prazo|vigen|vencim|venc|locac|arrendament|comodat|parceri|alugue|validade|termo)\w*")
_LUGAR_DE_ONDE_SAIU = r"(?:imovel|local|area|posse|propriedade|sitio|fazenda|chacara|terreno|gleba|lote|bem|la|ali)"
_FIM_OU_QUANDO = r"(?=\s*(?:$|[.,;)]|\s(?:em\s+(?:\w+\s+(?:de\s+)?)?(?:19|20)\d\d(?!\s+(?:[oa]s?|uma?|parte|seu|sua)\s)|em\s+\d{1,2}[/\s]|no\s+ano|ha\s|apos\b|antes\b|depois\b|voluntari|espontan|amigavel|recente|definitiv|e\b|durante\b|por\b|com\s+(?:a|o)\b)))"
_RE_SAIU_MESMO = {
    "saiu": re.compile(rf"(?:\s+d(?:e|[oa]|est[ea]|ess[ea])\s+{_LUGAR_DE_ONDE_SAIU}|\s+dali)?{_FIM_OU_QUANDO}"),
    "mudou": re.compile(rf"(?:\s+d(?:e|[oa])\s+{_LUGAR_DE_ONDE_SAIU}\b|\s+dali\b|\s+(?:para|a)\s+(?:outr|(?:a\s+)?(?:cidade|capital)|sua)[^,.;]{{0,40}})?{_FIM_OU_QUANDO}"),
    "deixou": re.compile(rf"\s+[oa]\s+{_LUGAR_DE_ONDE_SAIU}{_FIM_OU_QUANDO}"),
    "desocupou": re.compile(rf"(?:\s+[oa]\s+(?:referid[oa]\s+)?{_LUGAR_DE_ONDE_SAIU})?{_FIM_OU_QUANDO}"),
}
# "até 2018 o imóvel era ocupado", "anteriormente era ocupado"
_RE_JA_ERA_PASSADO = re.compile(rf"\b(?:antes|anteriormente|outrora|antigamente|no\s+passado)\b|{_ATE_O_ANO}")
_RE_NAO_TERMINOU = re.compile(r"\b(?:nao|nunca|jamais)\s+(?:\w+\s+){0,3}?(?:retirad|removid|despejad|expuls|reintegrad|retomad|recuperad|devolvid|desocup|sai|deix|mud)")
# "durante toda a diligência", "em todas as visitas": o passado é o da vistoria
_RE_VISTO_DURANTE = re.compile(r"\b(?:durante|em|n[oa]s?|por\s+ocasiao|quando)\s+(?:\w+\s+){0,4}?(?:vistorias?|visitas?|diligencias?|inspec(?:ao|oes)|pericias?)\b")


# depois do fim, alguém voltou ou outro entrou: "até 2018, retornando eles em 2021", "até 2020, quando posseiros entraram na área"
_RE_ENTROU_OUTRO = re.compile(
    r"\b(?:retorn\w+|regress\w+|volt(?:ou|aram|ando|a|am)|entr(?:ou|aram|ando|ada)|(?:re)?ocup\w+|(?:re)?inva[ds]\w+|nov[oa]s?|outr[oa]s?|permane\w+|continu\w+|ainda|cab(?:e|endo|era)|desocupac\w+|ingress\w+|assum\w+|instal\w+|sucedid\w+|substitu\w+|"
    r"mandado|cumprimento|aguard\w+|pende\w+|tramit\w+|em\s+curso|em\s+andamento)\b")
_RE_SO_CIRCUNSTANCIA = re.compile(r"\W*(?:em|n[oa]s?|d[eoa]s?|por|pel[oa]s?|conforme|segundo|ha|apos|para|a[os]?|mediante|\w+mente|\d\S*|hoje|agora|ja|todos|tod[oa]|inclusive|sem\s+(?:uso|ocupac\w+))\b")
# nada além de quem e de quando: "esteve ocupado por posseiros em 2015"
_RE_SO_QUEM_E_QUANDO = re.compile(
    rf"(?:\s+\w+mente)?(?:\s+(?:por|pel[oa]s?)\s+(?!ocasiao\b)(?:(?!{_OUTRA_ORACAO}\b|(?:durante|em|n[oa]s?|cab\w+)\b)[\w-]+\s*){{1,6}})?(?:\s*(?:em|no\s+ano\s+de)\s+(?:\w+\s+de\s+)?(?:19|20)\d\d)?\s*$")


def _ja_passou(ano: str) -> bool:
    return int(ano) < date.today().year


def _terminou(depois: str) -> bool:
    """O que segue "foi ocupado", "estava ocupado" diz que a ocupação acabou, sem que ninguém tenha entrado depois? Na dúvida, não."""
    fim = _onde_terminou(depois)
    if fim is None:
        return False
    cauda = re.sub(r"^\s*(?:[oa]|aos?|ao)\s+(?:antig[oa]\s+)?(?:autor[a]?|proprietari[oa]s?|exequente|banco|credor[a]?|don[oa])\b", " ", re.split(r"[.;]", depois[fim:])[0])
    if _RE_ENTROU_OUTRO.search(cauda):
        return False
    # "..., mas o executado retomou a moradia": o que vem depois do fim ou repete o fim, ou só diz quando, como e por quem
    for parte in re.split(r",|\b(?:e|mas|porem|quando|que|enquanto|pois)\b", cauda):
        if parte.strip() and not _RE_FIM_DA_OCUPACAO.search(parte) and not (_RE_SO_CIRCUNSTANCIA.match(parte) and not re.search(rf"\b{_ALGUEM}", parte)):
            return False
    return True


def _onde_terminou(depois: str) -> Optional[int]:
    for m in _RE_FIM_DA_OCUPACAO.finditer(depois):
        cortes = list(_RE_OUTRA_ORACAO_DA_FRASE.finditer(depois, 0, m.start()))
        primeira = not cortes
        oracao = depois[cortes[-1].end() if cortes else 0:m.start()]
        if _RE_NAO_ACONTECEU.search(oracao):
            continue
        quem = re.search(r"\b(?:que|qua(?:l|is))\b(?!.*\b(?:que|qua(?:l|is))\b)", oracao)
        if quem:  # "por posseiros que saíram em 2019"
            oracao, primeira = oracao[quem.start():], False
        gente = re.match(r"[^,:]*", depois).group(0)
        # "..., e os posseiros já saíram": o mesmo de quem a frase fala
        resto = re.sub(rf"\b(?:{_ALGUEM})", lambda g: " " if g.group(0)[:5] in gente else g.group(0), oracao)
        sujeito = primeira or bool(_RE_SO_LIGACAO.match(resto))
        segue = depois[m.end():]
        if m.group("prazo"):
            # "até 2020 e depois por terceiros": só um ocupante saiu
            if re.match(r"\s*,?\s+(?:e|quando|depois|apos|passando|sendo)\b[^.;]{0,40}?\b(?:por|pel[oa]s?)\s", segue):
                return None
            if _ja_passou(m.group("ano") or m.group("ano2")) and sujeito and not _RE_CONTRATO.search(oracao):
                return m.end()
        elif m.group("passado"):
            if sujeito:
                return m.end()
        elif m.group("retirado"):
            marcado = re.search(r"\b(?:ja|foi|foram|sido|posteriormente|depois|todos|logo|recentemente|hoje)\s+(?:\w+\s+){0,2}$", oracao)
            if sujeito and (marcado or not oracao.strip() and re.match(r"\s+(?:em|pel[oa]|por|apos|ha)\b", segue)) and not re.match(r"\s+(?:de|d[oa]s?)\s+(?:outr\w*|areas?|sua|seu|uma?)\b", segue):
                return m.end()
        elif m.group("retomado"):
            marcado = re.search(r"\b(?:ja|foi|foram|sido|posteriormente|depois|hoje|atualmente|agora|recentemente|estando|esta|encontra)\b", oracao)
            dono = re.sub(r"\b(?:autor[a]?|(?:antig[oa]\s+)?proprietari[oa]s?|exequente|banco|credor[a]?|fiduciari[oa])\b", " ", resto) if m.group("retomado").startswith("reintegrad") else resto
            if (marcado or not oracao.strip() and re.match(r"\s+(?:em|pel[oa]|por|apos|ha)\b", segue)) and not primeira and _RE_SO_LIGACAO.match(dono) or primeira and marcado and re.search(r"\bja\s+$", oracao):
                return m.end()
        elif m.group("vazio"):
            if not primeira and _RE_SO_LIGACAO.match(resto) and re.search(r"\b(?:hoje|atualmente|agora|estando|esta|encontra|encontrando|ficou|permanece)\b", resto):
                return m.end()
        elif not primeira and _RE_SO_LIGACAO.match(resto):
            verbo = m.group("saiu")
            qual = "saiu" if verbo.startswith("sa") else "mudou" if verbo.startswith("mud") else "deixou" if verbo.startswith("dei") else "desocupou"
            saiu = _RE_SAIU_MESMO[qual].match(segue)
            if saiu:
                return m.end() + saiu.end()
    return None


# "já retirados do lote 2", "retirados em parte": a saída não foi de todos, nem do imóvel inteiro
_RE_SAIDA_EM_PARTE = re.compile(
    rf"\b(?:em\s+(?:sua\s+)?(?:parte|maioria|maior\s+parte)|parcial\w*|(?:a\s+)?(?:maior|maior\s+)?parte\s+d|maioria|quase|metade|alguns|algumas|exceto|salvo|menos|excecao|apenas|somente|d[oa]s?\s+(?:lotes?\s+(?:n\S*\s+)?\d|lote\s+[a-z]\b|glebas?\s+(?:\d|[a-z]\b)|"
    rf"quadra|casas?\b|sede|galp|areas?\s+(?:de|d[oa]|comum|invadida|verde)|(?:outr[oa]|primeir[oa]|segund[oa])\s|(?:parte|porcao|faixa|metade|fracao|setor|talhao|margem|beira)\b))")
# no período seguinte, quem ficou ou quem está lá hoje: "Parte deles permanece no local", "O atual ocupante é o caseiro"
_MORA_OU_OCUPA = r"(?:mora[m]?|reside[m]?|vive[m]?|ocupa[m]?|habita[m]?|explora[m]?|cultiva[m]?|utiliza[m]?|usa[m]?|planta[m]?|cria[m]?|detem|detêm)"
_RE_QUEM_ESTA_HOJE = re.compile(
    rf"\b(?:atua(?:l|is)\s+(?:ocupante|morador|possuidor|posseiro)|(?:ocupante|morador|possuidor|posseiro)\w*\s+atua(?:l|is)\b|"
    rf"(?:hoje|atualmente|agora|ainda|la|ali|nele|nela|no\s+(?:local|imovel)|na\s+(?:area|propriedade|sede|casa))\b[^.;]{{0,60}}?\b(?:{_MORA_OU_OCUPA}|(?:esta|estao|ha|permanece[m]?|continua[m]?)\s+(?:\w+\s+){{0,2}}?{_ALGUEM})\b|"
    rf"(?:hoje|atualmente|agora|ainda)\b[^.;]{{0,40}}?\b(?:usad|utilizad|ocupad|habitad|explorad|cultivad|cuidad)[oa]s?\s+(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_ALGUEM}|\bquem\s+(?:[oa]s?\s+)?{_MORA_OU_OCUPA}\b(?!\s*\?)|"
    rf"\b(?:{_ALGUEM}|(?:parte|algu(?:m|ns|mas?)|um|uma|dois|duas|tres|outr[oa]s?|restantes?|demais|el[ea]s?)\b(?:\s+d(?:el[ea]s|[oa]s?\s+\w+))?)\s+(?:\w+\s+){{0,3}}?(?:permanec(?:e|em|eu|eram)|continu(?:a|am|ou|aram)|ainda|fic(?:ou|aram)|segue[m]?|voltou|voltaram|retorn(?:ou|aram)|"
    rf"resist\w+|recus\w+|{_MORA_OU_OCUPA})\b)")
_RE_NINGUEM_FICOU = re.compile(r"\b(?:nao|ninguem|nenhum\w*|sem|nunca|nem|arremat\w+|se|caso|quando|vizinh\w+)\b")


def _ficou_alguem(depois: str, seguinte: str) -> bool:
    """A ocupação que a frase dá por acabada acabou só em parte, ou o que vem a seguir diz quem está lá?"""
    return bool(_RE_SAIDA_EM_PARTE.search(depois)) or _segue_quem_esta(seguinte)


def _segue_quem_esta(seguinte: str) -> bool:
    return any(_RE_QUEM_ESTA_HOJE.search(frase) and not _RE_NINGUEM_FICOU.search(frase) for frase in re.split(r"[.;!?]\s", seguinte)[:4])


# a casa do caseiro, o galpão e o curral vazios não dizem que o imóvel está vazio
_SO_UMA_PARTE = (r"(?:casas?\s+(?:d[eo]s?|para|d[oa]s)\s+(?:caseir|empregad|funcionari|colon|hospede|fundos|zelador|visit)\w*|casa\s+(?:secundaria|menor|dois|2|ii|anexa|de\s+(?:tras|baixo|cima))|"
                 r"segunda\s+casa|edicula|galp(?:ao|oes)|barrac(?:ao|oes)|curra(?:l|is)|piscinas?|silos?|tulha|paiol|deposito|garage(?:m|ns)|estabulo|cocheiras?|baias?|granja|aviarios?|tanques?|"
                 r"alojamentos?|areas?\s+de\s+(?:reserva|preservacao)|reserva\s+legal|app)")
_RE_PARTE_COMO_SUJEITO = re.compile(
    rf"(?P<antes>.*)\b{_SO_UMA_PARTE}\b(?P<entre>(?:(?!\b{_BENS}\b|\b(?:e|mas|sede)\b|[,;])[^.]){{0,60}})$", re.S)
_RE_SO_NESSA_PARTE = re.compile(
    rf"\b{_NAO_HA}\s+{_ARTIGO}{_PRESENCA}(?P<termo>{_GENTE}|ocupac(?:ao|oes))\s+(?:n[oa]s?|em)\s+(?:\w+\s+)?{_SO_UMA_PARTE}\b(?!\s*,?\s+(?:nem|e|ou)\b)")

_RE_TERMO_A_PESAR = re.compile(
    rf"\b(?:(?P<vazio>{_VAZIO}|livres?\s+de\s+coisas)|(?P<ocupado>ocupad[oa]s?|{_TOMADO})|(?P<posse>(?:na|em|sob\s+a)\s+posse)(?=\s+(?:\w+\s+){{0,2}}?d))(?!\w)")
_RE_CONTRARIADO_ADIANTE = re.compile(
    rf"[^.;]{{0,80}};\s*(?:(?!\b(?:nao|sem|nenhum\w*|ninguem)\b)[^.;]){{0,60}}\b(?:porem|contudo|mas|todavia|entretanto)\b(?:(?!\b(?:nao|sem|nenhum\w*|ninguem|vizinh\w*)\b)[^.;]){{0,60}}?\b(?:{_TERCEIRO}|{_DO_DONO})\s+(?:\w+\s+)?(?:resid|mora|ocupa|habita|viv)")
_RE_FIM_DO_PERIODO = re.compile(r"[;?!|\u2022]|\.(?=\s|$)")


def _sob_condicao(antes: str) -> bool:
    return bool(_RE_CONDICIONAL.search(antes[-120:]) or _RE_SE_ANTES.search(antes))


_RE_NEGA_O_MODO = re.compile(
    r"\s+(?:(?:por|pel[oa]s?)\s+(?:\w+\s+){1,3}?)?(?:apenas|somente|so|exclusivamente|unicamente|(?:irregular|indevida|clandestina|ilegal|ilicita|gratuita|precaria|ilegitima|injusta|violenta|recente)\w*|(?:de|por)\s+(?:forma|maneira|modo|ma[\s-]fe|favor)|sem\s+(?:\w+\s+)?(?:contrato|titulo|"
    r"autoriz\w+|pagamento|anuencia|consentimento|permissao|causa|direito)|a\s+titulo|em\s+(?:comodato|regime)|ha\s+(?:mais|menos|\d)|desde)\b")
_RE_NEGA_A_PESSOA = re.compile(
    r"\s+(?:por|pel[oa]s?)\s[^,;]{1,80}?(?:[,;]|\s(?:mas|e\s+sim|pois|porque|ja\s+que|uma\s+vez\s+que))(?:(?!\b(?:nao|ninguem|nem|sem|nenhum\w*|desocupad[oa]|vazi[oa]|vag[oa])\b)[^;]){0,80}?"
    r"\b(?:ocupa\w*|quem|contrato|arrend\w+|locatari\w+|inquilin\w+|comodat\w+|mora[m]?|reside[m]?|vive[m]?|sim\s+(?:por|pel[oa]s?)|usa[m]?|explora[m]?|trata(?:r|ndo)?-se|parceir\w+|outr[oa]s?|tambem)\b")


def _clausula_geral(antes: str, depois: str) -> Optional[str]:
    """"Imóveis ocupados não poderão ser visitados" não fala deste imóvel: "" se é regra para qualquer um, "a confirmar" em "os imóveis ocupados ...", ``None`` se não é cláusula."""
    if re.match(r"\s+(?:\w+\s+)?(?:por|pel[oa]s?)\s", depois) and (_RE_PARTE_DO_CASO.search(depois[:60]) or re.search(rf"\s(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_ALGUEM}", depois[:60])
                                                              and not _RE_REGRA_DE_TODOS.search(depois[:120])):
        return None
    if _RE_IMOVEL_EM_GERAL.search(antes[-120:]):
        # "Arrematação de imóvel ocupado: desocupação por conta do comprador" é título
        if not re.match(r"\s*:", depois) and (_RE_REGRA_A_SEGUIR.match(depois) or _RE_REGRA_ANTES.search(re.split(r"[,;:]", antes)[-1])):
            return ""
    plural = _RE_IMOVEIS_EM_GERAL.search(antes)
    if not plural or _RE_ESTES_IMOVEIS.search(antes):
        return None
    de = plural.group("de") or ""
    if not (_RE_REGRA_DE_TODOS.match(depois) or de and not re.match(r"(?:[oa]s|com)\b", de) and (_RE_REGRA_DA_DESOCUPACAO.match(depois) or _RE_REGRA_A_SEGUIR.match(depois))):
        return None  # "Imóveis ocupados, desocupação por conta do arrematante" é o título do anúncio
    return "a confirmar" if re.match(r"[oa]s\b", de) else ""


# o "não" que governa o "desocupado" por um verbo de estado, de achado ou de entrega, com o imóvel por sujeito ou objeto
_RE_NAO_FICOU_VAZIO = re.compile(
    r"\b(?:nao|nunca|jamais|tampouco)\s+(?:(?:se|lhe|[oa]s?|me|nos|mais|ainda|foi|foram|tinha|havia|sido|ter|tendo|vem|sendo|\w+mente)\s+){0,3}?"
    r"(?:permanec|encontr|ach(?:ou|amos|aram|ei|ad)|entreg(?:ou|ue|aram|amos|uei|a\b|am\b)|devolv|deix(?:ou|aram|amos|ad)|mant[eié]|continu|restitu|constat|verific|receb|segu(?:e|iu)|conserv|localiz|viu|vimos|vist[oa]|torn|comprov|confirm|atest|certific|apresent)\w*(?:-se)?"
    rf"(?:\s+(?:[oa]s?|uma?|est[ea]s?|ess[ea]s?|seu|sua|mais|ainda|como|estar|ser|estando|sendo|que|esta|estava|estivesse|esteja|encontra|encontrava|se|inteiramente|\w+mente|{_REFERIDO_BEM}{_BENS}|{_CASA}))*\s+$")

_RE_SO_UM_TRECHO = re.compile(
    rf"\b(?:(?:parte|porcao|metade|trecho|ala)\s+(?:frontal|superior|inferior|lateral|central|maior|menor|restante|d[aeo]s?\s+(?:frente|fundos?|tras|cima|baixo|{_REFERIDO_BEM}{_BENS}))|"
    rf"(?:pavimento|andar|piso)\s+(?:superior|inferior|terreo|de\s+(?:cima|baixo)))\s+(?:(?!\b(?:e|mas)\b)[^.,;:]){{0,30}}$")


def _vazio_que_nao_vale(termo: str, antes: str, depois: str) -> Optional[str]:
    """O "desocupado" que não é a situação de hoje: o estado que a frase dá, "" se não diz nada, ``None`` se afirma que está vazio."""
    por_si = _RE_AFIRMA_POR_SI.search(antes)
    # "não é verdade que a dívida foi paga e o imóvel está desocupado": o "que" pode alcançar as duas orações, e na dúvida não se dá por vazio
    if por_si and not _sob_condicao(antes) and not re.search(r"\bque\b[^,;:]*$", antes[:por_si.start()]):
        antes = antes[por_si.end():]
    negado = re.search(rf"\b(?:nao|nunca|jamais|tampouco)\s+(?:mais\s+)?(?:{_ESTAR_NEGADO}|(?:esta|estao|encontra(?:-se)?),[^,.;]{{1,30}},\s+)?(?:\w+mente\s+)?{_HOJE}$", antes)
    tambem = not negado and re.search(rf"\bnao\s+{_ESTAR_NEGADO}(?!ocupad|habitad)[^,;]{{0,40}}?,?\s+(?:nem|ou|e)\s+$", antes)
    if negado or tambem:
        if _sob_condicao(antes) or _RE_SEM_CERTEZA.search(antes):
            return ""
        if termo.startswith("desabitad") or tambem and termo.startswith("desocupad"):
            return "ocupado"
        if termo.startswith("desocupad"):
            # "não está desocupado": a leitura do texto corrido já diz ocupado, salvo se há palavras no meio ("não está, de fato, ...")
            return "ocupado" if re.search(r",|mente\s|\bnao\s+mais\s", negado.group(0) if negado else "") else None
        # "o silo não está vazio" não fala do imóvel; "livre de pessoas" e o imóvel "não está vazio" supõem gente ou coisas nele
        return "a confirmar" if termo.startswith("livre") or re.search(rf"\b{_BENS}\s+(?:\w+\s+){{0,3}}?nao\b", antes) else ""
    if re.search(rf"\bocupad[oa]s?\s+(?:por|pel[oa]s?)\s+(?:\w+\s+){{0,2}}?{_CASA}\s+(?:\w+\s+){{0,2}}?$", antes):
        return "a confirmar"  # "ocupado por uma casa desabitada": vazia está a casa
    if re.search(r"\b(?:supoe(?:-se)?|presume(?:-se)?|supost\w+|ao\s+que\s+(?:consta|parece|tudo\s+indica)|acham?\s+que|acredit\w+|imagin\w+)\b[^;]{0,60}$", antes):
        return ""  # "supõe-se que o imóvel está desocupado"
    if nao_ficou := _RE_NAO_FICOU_VAZIO.search(antes):
        if _sob_condicao(re.sub(r"\b(nao|nunca|jamais)\s+se\b", r"\1", antes)):
            return ""
        # "o banco não entrega o imóvel desocupado" é a regra do vendedor; os outros contam como o imóvel foi achado ou deixado
        return "a confirmar" if re.search(r"(?<!\bfoi\s)(?<!\bforam\s)\bentreg(?:a|am|amos|ue)\b", nao_ficou.group(0)) else "duvidoso"  # "não permaneceu desocupado", "o oficial não encontrou o imóvel desocupado"
    if re.search(r"\bnao\s+(?:pod|dev)\w+\s+ser\s+(?:\w+\s+)?(?:considerad|tid|dad|reputad)[oa]s?\s+(?:como\s+|por\s+)?$", antes):
        return "a confirmar"
    if _RE_E_FALSO_QUE.search(antes) or _RE_VERSAO_DE_QUE.search(antes) and _RE_E_FALSO_DEPOIS.match(depois):
        return "" if _RE_SE_ANTES.search(antes) else "a confirmar"  # "não é verdade que o imóvel esteja desocupado"
    if re.search(r"\bnao\s+(?:ficou|ficaram|restou)\s+(?:\w+mente\s+)?$|\bdeix(?:ou|aram)\s+de\s+(?:estar|ser|ficar)\s+(?:\w+\s+)?$|\b(?:parcialmente|quase(?:\s+tod[oa])?|em\s+parte)\s+$", antes) or re.match(r"\s+(?:(?:apenas|somente|so)\s+)?(?:em\s+parte|parcialmente)\b", depois):
        return "a confirmar"  # "deixou de estar desocupado", "está parcialmente desocupado"
    if re.match(r"\s*[(,;\u2013-]\s*(?:(?:informacao|situacao|dado)\s+)?(?:ainda\s+)?(?:nao\s+(?:foi\s+)?(?:confirmad|verificad|conferid)|a\s+(?:confirmar|verificar|conferir)|sem\s+(?:garantia|confirmac)|sujeit\w+\s+a\s+(?:confirmac|verificac))", depois):
        return ""  # "desocupado (não confirmado)"
    if _RE_DESMENTIDO_A_SEGUIR.match(depois):
        return "" if _sob_condicao(antes) else "a confirmar"
    de_novo = _RE_TOMADO_DE_NOVO.match(depois)
    if de_novo and not _RE_NAO_FOI_TOMADO.search(re.split(r"\b(?:(?:re)?invadi|ocupad|reocup)", de_novo.group(0))[0]) and not re.search(rf"\b(?:{_BENS}|{_CASA})\b", de_novo.group(0)) and re.search(r"\b(?:foi|foram|estava|estavam|esteve|sido|era|encontrava(?:-se)?)\s+(?:\w+\s+)?$", antes):
        if _sob_condicao(antes):
            return ""
        return "a confirmar" if re.search(r"\b(?:desocup|retirad|removid|despejad|expuls|retomad|reintegrad)", depois[de_novo.end():]) else "ocupado"
    if re.match(r"\s*,?\s*(?:mas|porem|contudo|todavia|entretanto)\s+(?:ja\s+|depois\s+)?(?:foi|fora|acabou)\s+(?:sendo\s+)?(?:re)?(?:invadid|ocupad)", depois):
        return "a confirmar"  # "está desocupado, mas foi invadido em 2023": as duas coisas não valem para o mesmo dia
    menos = _RE_MENOS_ALGUEM.match(depois)
    if menos and not re.search(r"\b(?:nao|nem|sem|nenhum\w*|ninguem|vizinh\w*)\b", (menos.group("ate") or "") + (menos.group("ate2") or "") + (menos.group("ate3") or "")) and not re.search(rf"\b(?:ocupad[oa]s?|{_TOMADO})\b", re.match(r"[^.;]*", depois).group(0)):
        # "..., mas o caseiro reside no local" já é lido como ocupação, e os dois estados se contradizem
        if not any(estado == "ocupado" for _, estado in moradia_declarada("o imovel" + re.match(r"[^.;]*", depois).group(0))):
            return "a confirmar"
    # nem a dúvida, nem a versão da parte, nem o que já passou dão o imóvel por vazio hoje
    if (_RE_SEM_GARANTIA.search(antes) or _RE_SEM_CERTEZA.search(antes) or _RE_TALVEZ.search(antes) or _RE_EM_DUVIDA.search(antes) or _RE_DESMENTIDO.match(depois)
            or _RE_VAZIO_NO_PASSADO.search(antes) or re.search(r"\b(?:estava|encontrava)[m]?(?:-se)?\s+(?:\w+\s+)?$", antes) and _RE_TOMADO_DEPOIS.match(depois)):
        return ""
    if _clausula_geral(antes, depois) is not None or _RE_IMOVEIS_EM_GERAL.search(antes) and not _RE_ESTES_IMOVEIS.search(antes) and re.match(r"\s*:", depois):
        return ""
    entrega = re.search(rf"\bentrega\s+d[oa]s?\s+{_BENS}\s+$", antes)
    if entrega:  # "não há entrega do imóvel desocupado"
        return "a confirmar" if re.search(r"\b(?:nao|sem)\b[^,;:]{0,40}$", antes[:entrega.start()]) and not _sob_condicao(antes) else ""
    geral = _RE_IMOVEIS_EM_GERAL.search(antes)
    if geral and geral.group("de") and not _RE_ESTES_IMOVEIS.search(antes) and not re.search(r"\btratam?-se\s+$", antes[:geral.start("de")]):
        return ""  # "Visitas somente em imóveis desocupados": o plural regido é a regra, não o estado deste imóvel
    if _RE_SO_UM_TRECHO.search(antes):
        return ""  # "A parte frontal está desocupada", "Parte do imóvel está desocupada": vazio está só o trecho
    parte = _RE_PARTE_COMO_SUJEITO.match(antes)
    if parte and not re.search(rf"\b{_BENS}\b[^.;]{{0,40}}\be\s+(?:[oa]s?\s+)?$", parte.group("antes")):
        return ""
    if _RE_ESTADO_DITO.search(antes):
        return None
    if re.search(r"\bareas?\s+$", antes) and _RE_MEDIDA_DA_AREA.match(depois):
        return ""  # "Área desocupada: 2 ha"
    dever = _RE_A_DESOCUPAR.search(antes[max(antes.rfind(c) for c in ",;:") + 1:])
    if not dever:
        return None
    # "será levado a leilão sítio desocupado", "por ser imóvel desocupado": o futuro é o do leilão, e o imóvel já está vazio
    if re.search(rf"\b(?:leiload|vendid|alienad|ofertad|oferecid|apregoad|anunciad|praceado|levad[oa]s?\s+a\s+(?:leilao|hasta|praca)|(?:ir|vai|va[oi])\s+a\s+(?:leilao|hasta|praca))\w*\b(?:\s+\w+)*?\s+{_BENS}\b", dever.group("entre")):
        return None
    if re.match(r"ser\b", dever.group("modo")) and re.search(r"\bpor\s+$", antes[:max(antes.rfind(c) for c in ",;:") + 1 + dever.start("modo")]) and re.match(rf"\s+(?:uma?\s+)?{_BENS}\b", dever.group("entre")):
        return None
    # quem tem de desocupar ainda está lá; "será entregue desocupado" é promessa, e não diz como está
    nega = _RE_NAO_ANTES.search(antes[max(antes.rfind(c) for c in ",;:") + 1:][:dever.start("modo")])
    de_desocupar = termo.startswith("desocupad") and re.fullmatch(r"(?:\s+(?:ser|de\s+ser|que\s+ser|\w+mente|imediat\w+))*\s*", dever.group("entre")) and re.match(
        r"dev|ter|te[mn]|precis|necess|ser|ha\b|a\s", dever.group("modo"))
    return "a confirmar" if (nega or de_desocupar) and not _sob_condicao(antes) else ""


_RE_ALGUNS_PODEM_ESTAR = re.compile(
    rf"(?:^|[,;:?!.\u2013\ue000-]|\b(?:e|que|pois|porque|mas)\b)\s*(?:(?:alguns|algumas|muit[oa]s|cert[oa]s|divers[oa]s|vari[oa]s|determinad[oa]s|[oa]s|nossos|outros|todos\s+os|parte\s+dos)\s+)?(?:imoveis|bens(?:\s+imoveis)?|unidades)\b"
    rf"(?:\s+(?!(?:{_OUTRA_ORACAO}|penhorad\w*|leiload\w*|avalia\w+|constrit\w*|arrecadad\w*|periciad\w*|vistoriad\w*|descrit\w*|relacionad\w*|objeto\w*|d?est[ea]s?|nest[ea]s?|abaixo|acima|supra\w*|lotes?|matriculas?|edital|referid\w*|mencionad\w*|"
    rf"citad\w*|presentes?|dois|duas|tres|\d+)\b)[\w-]+){{0,7}}?\s+(?P<podem>(?:podem|poderao|poderiam)\s+(?:(?:se|ainda|vir\s+a|eventualmente|tambem)\s+)*(?:estar|encontrar(?:-se)?|achar(?:-se)?|ser|ficar)\s+(?:(?:ainda|\w+mente)\s+)?)$")


_RE_O_MORADOR_A_SEGUIR = re.compile(
    r"\b(?:[oa]|uma?|seu|sua)\s+(?:atual\s+)?(?:morador[a]?|ocupante|inquilin[oa]|caseir[oa]|arrendatari[oa]|posseir[oa])\b(?!\s+(?:devera|tera|sera|vizinh|anterior))|"
    r"\b(?:[oa]s|seus|suas|dois|duas|tres)\s+(?:moradores|ocupantes|inquilin[oa]s|posseir[oa]s|famili[a]s)\s+(?:nao\s+|ali\s+)?(?:sao\b|estao\b|estavam\b|aleg|inform|resid|mora|vive|pagam|\w+ram\b)")

# o uso em curso dito na frase seguinte: "ocupado por um galpão. Ali funciona uma oficina", "A empresa funciona no local"
_LA = r"(?:ali|la|no\s+local|nel[ea]s?|nest[ea]s?|ness[ea]s?|n[oa]\s+mesm[oa]|(?:em\s+uma|numa|em\s+um|num)\s+del[ea]s|n[oa]s?\s+(?:imovel|galpao|galpoes|casas?|predio|terreno|area|barracao))"
_USA = r"(?:funciona[m]?|opera[m]?|atua[m]?|trabalha[m]?|explora[m]?|exerce[m]?|mante[m]?|esta[o]?\s+instalad\w+|encontra[m]?-se\s+instalad\w+|instalou-se|instalaram-se)"
_RE_O_USO_A_SEGUIR = re.compile(
    rf"\b{_LA}\b[^.;!?]{{0,60}}?\b{_USA}\b|\b{_USA}\s+(?:\w+\s+){{0,3}}?{_LA}\b|\bpaga[m]?\s+(?:o\s+)?alugu\w+|\balugu\w+\s+(?:e\s+)?pag[oa]\b")


def _ocupado_que_nao_vale(termo: str, antes: str, depois: str, original: str = "", seguinte: str = "") -> Optional[str]:
    """O "ocupado" que não é a situação de hoje deste imóvel: "a confirmar", "" se não diz nada, ``None`` se afirma.

    "causa": a ocupação é dada como a razão de outra coisa, e vale como fato. "duvidoso": a frase fala de gente no imóvel e não está
    claro que não valha para hoje; no anúncio, que não tem o grau "a confirmar", conta como ocupado.
    """
    if termo.startswith("ocupad"):
        if re.search(r"\bareas?\s+(?:(?:total|util|efetivamente|atualmente|construida\s+e)\s+)?$", antes) and _RE_MEDIDA_DA_AREA.match(depois) and not _diz_quem_ocupa_a_area(depois, original):
            return ""  # "Área ocupada: 12 ha"
        if _por_construcao(depois, original):
            # "ocupado por uma casa. O morador não quis se identificar", "ocupado por um galpão. Ali funciona uma oficina"
            return "duvidoso" if _RE_O_MORADOR_A_SEGUIR.search(seguinte) or _RE_O_USO_A_SEGUIR.search(seguinte[:240]) else ""
        if re.search(r"\bnao\s+(?:se\s+)?(?:esta|estava|encontra(?:-se)?|encontrava(?:-se)?|acha(?:-se)?)\s+(?:\w+mente\s+)?$", antes):
            # "não está ocupado irregularmente", "não está ocupado pelo executado": nega-se o modo ou a pessoa
            if _RE_NEGA_O_MODO.match(depois) and not re.match(r"\s+(?:desde|ha|apenas|somente|so|exclusivamente|unicamente|(?:por|pel[oa]s?)\s+(?:ninguem|qualquer|quem))\b", depois):
                return "" if _sob_condicao(antes) else "duvidoso"
            if re.match(r"\s+(?:por|pel[oa]s?)\s+(?!(?:ninguem|alguem|nenhum\w*|qualquer|quaisquer|quem|pessoas?)\b)", depois) and not re.match(r"[^.;]*?\b(?:nem|mas|sim|porem|ou|tampouco|ninguem|ha|desde|ate)\b", depois):
                return "" if _sob_condicao(antes) else "a confirmar"
    if (_RE_TERRA_DO_CONFRONTANTE.search(antes) or _RE_TERRAS_NA_LISTA.search(antes)) and not _RE_VOLTA_DO_CONFRONTANTE.match(depois):
        return ""
    if (geral := _clausula_geral(antes, depois)) is not None:
        return geral
    if _RE_ALGUNS_PODEM_ESTAR.search(antes) and not _RE_ESTES_IMOVEIS.search(antes) and not re.match(r"[^.;]{0,80}?\bpel[oa]s?\s+(?:\w+\s+)?(?:executad|devedor|requerid|reus?\b|re\b|caseir)", depois):
        return ""  # "Alguns imóveis podem estar ocupados": afirmação geral, de guia
    quem = "duvidoso" if _RE_PARTE_DO_CASO.search(depois[:80]) or re.search(r"\b(?:por|pel[oa])\s+(?:\w+\s+)?(?:comodatari|meeir|filh[oa]|irma|herdeir|espos|sobrinh|parceir|genro)", depois[:80]) else ""
    if re.search(r"\b(?:recus\w+|resist\w+|neg(?:a|am|ou|aram)(?:-se)?)\s+a\s+(?:sair|desocupar|deixar|entregar)", depois) and not _sob_condicao(antes):
        return None  # "o risco é o de o imóvel estar ocupado pelo executado, que se recusa a sair"
    if _RE_E_FATO.search(depois) and not _sob_condicao(antes):
        quem = "duvidoso"  # "o risco de o imóvel estar ocupado, como de fato está"
    estar = _RE_ESTAR_OCUPADO.search(antes)
    if estar and not _RE_RELATA_ESTAR.search(antes[:estar.start()]):
        ate_aqui = antes[:estar.start()]
        if _RE_RISCO_DE.search(ate_aqui) and not re.search(r"\b(?:se\s+confirm|confirm(?:ou|ad)|se\s+concretiz|concretiz(?:ou|ad)|foi\s+constatad)", depois) or _RE_NEGA_O_DIREITO_ANTES.search(ate_aqui) and not _RE_PARTE_DO_CASO.search(re.split(r"[,;:]", ate_aqui)[-1]) or (
                _RE_NEGA_O_DIREITO_DEPOIS.match(depois) and not _RE_POR_CAUSA_DE.search(ate_aqui) and not _RE_APESAR_DE.search(ate_aqui)):
            return quem
        if _RE_POR_CAUSA_DE.search(ate_aqui) and not _sob_condicao(ate_aqui):
            return "causa"  # "não pode ser vistoriado por estar ocupado"
    if _RE_E_FALSO_QUE_ESTA.search(antes) or _RE_VERSAO_DE_QUE_ESTA.search(antes) and _RE_A_VERSAO_E_FALSA.match(depois):
        # "não procede que esteja ocupado irregularmente, pois o arrendatário tem contrato": nega-se o modo ou a pessoa, e não a ocupação
        so_o_modo = _RE_NEGA_O_MODO.match(depois) or _RE_NEGA_A_PESSOA.match(depois) or re.match(r"\s+(?:por|pel[oa]s?)\s", depois) and _segue_quem_esta(seguinte)
        if so_o_modo and not _sob_condicao(re.sub(r"\b(?:esteja[m]?|estivesse[m]?)\b", "esta", antes)):
            return "duvidoso"
        return "" if _sob_condicao(antes) else "a confirmar"
    if _RE_DESCONHECE.search(antes) and (re.search(r"\b(?:nao|nem|vedad[oa]|nenhum\w*)\b[^,;]*$", antes) or _RE_NEGA_O_DIREITO_DEPOIS.match(depois)):
        return "duvidoso"
    passado = _RE_PASSADO.search(antes)
    if not passado or re.search(r"\b(?:nao|nunca|jamais|nem|nenhum\w*)\b[^,;]*$", antes) or _RE_AINDA.search(depois) or _RE_AINDA.search(antes[-60:]):
        return None
    depois = re.split(rf"\b(?:e|mas|enquanto)\s+[oa]s?\s+{_BENS}\b(?!\s+(?:foi|ja|hoje|esta|encontra))", depois)[0]  # "o lote 1 foi invadido e o lote 2 já foi desocupado"
    em_tese = _sob_condicao(antes)
    if passado.group("prazo"):
        if not _ja_passou(re.search(r"(?:19|20)\d\d", passado.group("prazo")).group(0)):
            return None
        acabou = (_RE_SO_QUEM_E_QUANDO.match(depois) or _terminou(depois)) and not _ficou_alguem(depois, seguinte)
        return "" if em_tese else "a confirmar" if acabou else "duvidoso"
    if _terminou(depois):
        return "" if em_tese else "duvidoso" if _ficou_alguem(depois, seguinte) else "a confirmar"
    if passado.group("foi") or passado.group("estava"):
        return None
    if passado.group("era") and _RE_VISTO.search(antes):
        return None  # "constatou-se que o imóvel era ocupado pelo executado": a diligência conta no passado o que viu
    # "esteve ocupado durante toda a diligência", "já foi arrendado até 2030", "que não saíram"
    if _RE_VISTO_DURANTE.search(antes + " " + depois) or _RE_NAO_TERMINOU.search(depois) or any(not _ja_passou(a) for a in re.findall(r"\bate\s[^,;.]{0,20}?((?:19|20)\d\d)", depois)):
        return None
    if re.search(r"\btendo\s+sido\s+(?:\w+\s+)?$", antes):
        return None  # "tendo sido ocupado por posseiros, não pôde ser vistoriado"
    if em_tese:
        return ""
    # sem o fim dito, só vale como passado o que não traz mais nada ("esteve ocupado por posseiros", "até 2018 era ocupado"). "Já foi invadido",
    # "era ocupado na data da penhora" e "esteve ocupado, cabendo ao arrematante a desocupação": pode haver gente ainda
    encerrado = re.search(r"\b(?:esteve|estiveram)\s+(?:\w+\s+)?$", antes) or passado.group("era") and _RE_JA_ERA_PASSADO.search(re.split(r"[;:]", antes)[-1])
    return "a confirmar" if encerrado and _RE_SO_QUEM_E_QUANDO.match(depois) and not _ficou_alguem(depois, seguinte) else "duvidoso"


# "O executado ainda não desocupou o imóvel", "recusa-se a sair do imóvel": quem não saiu ainda está lá
_O_IMOVEL_DE_ONDE_SAI = (r"\s+(?:voluntariamente\s+|espontaneamente\s+|amigavelmente\s+)?"
         rf"(?:d?[oa]s?\s+|d?est[ea]\s+|d?ess[ea]\s+)?{_REFERIDO_BEM}{_BENS}\b(?!\s+(?:em|a|como)\s+(?:garantia|penhora|hipoteca|pagamento))")
_SAIR = rf"(?:desocupar|sair|deixar|entregar|abandonar){_O_IMOVEL_DE_ONDE_SAI}"
_SAIU = rf"(?:desocup(?:ou|aram)|saiu|sairam|deix(?:ou|aram)|entreg(?:ou|aram)){_O_IMOVEL_DE_ONDE_SAI}"
_RE_NAO_SAIU = re.compile(
    rf"\b(?P<quem>{_TERCEIRO}|{_DO_DONO})\b(?P<entre>[^.;?!]{{0,80}}?)\s(?:(?:(?:se\s+)?(?:recus|neg|resist|opo|opus)\w+(?:-se)?\s+(?:\w+mente\s+)?(?:a|em)\s+|(?:ainda\s+)?nao\s+(?:quis|quer|aceitou|pretende)\s+){_SAIR}|(?:ainda\s+)?nao\s+{_SAIU}|"
    rf"(?:resist|opo|opus|recus|neg)\w*(?:-se)?\s+(?:a\s+)?desocupacao\b|(?:foi|foram)\s+(?:intimad|notificad)[oa]s?\s+(?:a|para)\s+{_SAIR})")
_RE_NAO_E_RECUSA = re.compile(r"\s+(?:por\s+(?:menos|valor|preco|quantia)|sem\s+(?:uso|cuidado|manutencao|vigia|cultiv)|abandonad|vazi|a\s+preco|em\s+garantia)")
# "Recusa-se o executado a desocupar o imóvel"
_RE_RECUSA_SE = re.compile(rf"\b(?:recus|neg|resist|opo|opus)\w*-se\s+(?:\w+mente\s+)?(?:[oa]s?\s+)?(?:{_TERCEIRO}|{_DO_DONO})\s+(?:a|em)\s+{_SAIR}")
_RE_PRAZO_PARA_SAIR = re.compile(rf"\b(?:concedid|deferid|fixad|dad|assinalad)[oa]\s+(?:o\s+)?prazo\b[^.;]{{0,60}}?\b(?:{_TERCEIRO}|{_DO_DONO})\s+{_SAIR}|"
                                 r"\bmandado\s+de\s+(?:desocupacao|imissao\s+na\s+posse)\s+(?:\w+\s+){0,2}?(?:ainda\s+nao|nao)\s+(?:foi\s+)?cumprid")
# "Ocupantes: 04 (quatro) pessoas", "Número de moradores: 3"
_RE_CONTAGEM_POR_EXTENSO = re.compile(
    rf"\b{_GENTE}(?:\s*\(\w+\))?\s*:\s*{_QUANTA_GENTE}(?:adult[oa]s?|criancas?|casal|familias?|pessoas?|homens?|mulher(?:es)?)\b")
# "Presentes: a) o perito; b) o assistente técnico; c) a moradora do imóvel"
_RE_LISTA_DE_PRESENTES = re.compile(
    rf"\bpresentes?\b(?!\s+(?:[oa]s\s+)?(?:requisit|pressupost|condic|element|hipotes))(?:(?!\b(?:caso|se|sera|serao|deverao|sem|nao)\b)[^.?!]){{0,240}}?(?:[;:,]|\be\b|(?<=presente)|(?<=presentes))\s*(?:\w\)\s*)?(?:e\s+)?\b[oa]s?\s+(?:morador(?:a|as|es)?|ocupantes?)\s+d[oa]s?\s+"
    rf"{_REFERIDO_BEM}{_BENS}\b(?!{_DO_VIZINHO})(?![^.;]{{0,100}}?\b{_INTIMACAO_DE_PRAXE})")
_RE_CONTAGEM = re.compile(rf"\b{_GENTE}(?:\s*\(\w+\))?(?:\s+(?:atua(?:l|is)|(?:n|d)[oa]\s+(?:{_BENS}|local)))?\s*(?::|=|-)\s*(?P<n>\d{{1,3}})(?![\d.,/]*\d)(?!\s*(?:%|ha\b|m2|[.)]\s*\w|(?:\w+\s+)?(?:dormitorio|quarto|comodo|suite|vaga|casa|unidade)))")
# "capacidade máxima de moradores: 12", "média de ocupantes: 3", "alojamento para moradores: 2": quantos cabem, e não quantos há
_RE_QUANTOS_CABEM = re.compile(
    r"\b(?:(?:capacidade|limite|lotacao|previsao|media|maximo|minimo|alojamentos?|acomodac(?:ao|oes))(?:\s+(?:maxim|minim|medi|ideal|previst|permitid|estimad|total)\w*)?|"
    r"(?:numero|quantidade|total)\s+(?:maxim|minim|medi|ideal|previst|permitid|estimad|limite)\w*)\s*(?:de|para|:)?\s*$")
# "Há um acampamento de trabalhadores sem terra no imóvel"
_RE_ACAMPAMENTO = re.compile(
    rf"\b(?:{_HA_OCUPACAO}|abriga|sedia|existencia\s+de|(?:mont|instal)(?:ou|aram))\s+{_QUANTOS}(?:\w+\s+)?(?:acampamentos?|assentamentos?)\b(?!\s+(?:\w+\s+)?(?:de\s+(?:pesca|lazer|ferias|escoteir|verao|turis|camping|piso|pedra|tijol|ceramic|azulej|revestiment|bloco|tub|trilho|"
    rf"porcelanat|madeira|base|telha|esquadria|porta|janela)|turistic|escolar|recreativ|irregular\s+d[oe]\s+(?:piso|ceramic)|d[oa]s?\s+(?:piso|ceramic|pedra|tubul)))(?P<depois>[^.;?!]{{0,120}})")
# "Sítio ocup. por terceiros", "ocupado p/ executado"
_RE_OCUPADO_ABREVIADO = re.compile(rf"\b(?:ocup\.\s*(?:p/\s*|(?:por|pel[oa]s?)\s+)|ocupad[oa]s?\s+p/\s*)(?:\w+\s+)?{_ALGUEM}")
_RE_OCUPACAO_DE_QUEM = re.compile(rf"\bocupac(?:ao|oes)\s*:\s*(?:\w+\s+)?(?:irregular|clandestina|indevida|ilegal|precaria|consentida)\w*\s+(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_ALGUEM}")
_RE_NEGA_ANTES = re.compile(r"\b(?:nao|sem|nunca|jamais|nem|nenhum\w*|inexist\w+|ausencia)\b[^,;]*$")


# "não se admite visita, pois o imóvel está ocupado": o "se" não é o da condição
_RE_NAO_SE_ADMITE = re.compile(r"(?<=\bnao )se(?=\s+(?:admit|permit|aceit|realiz|autoriz|agend|recomend)\w+)|(?<![-\w])se(?=\s+dev(?:e|eu)\s+(?:aos?|a)\b)|"
                               r"(?<=\bnao )se(?=\s+sabe\s+(?:por\s+quem|quem|ha\s+quanto|desde|a\s+que|por\s+que)\b)|"
                               r"(?<=\bnao )se(?=\s+(?:responsabiliz|compromet|obrig|aplic|cobr|inclu|trat|respond|oferec|promet|discut)\w+)|"
                               # "até 2020, quando foi invadido": conta o que houve
                               r"\bquando(?=\s+(?:(?:[oa]s?\s+)?\w+\s+)?(?:foi|foram|pass(?:ou|aram)\s+a|volt(?:ou|aram)\s+a|houve)\b)")
# "Lá estando, constatei que o imóvel está ocupado": quem estava lá era o oficial, e não há condição nenhuma
_RE_ESTANDO_NO_LOCAL = re.compile(
    rf"\b(?P<um>(?:la|ali|aqui|aí|n[oa]\s+(?:referid[oa]\s+|citad[oa]\s+|mesm[oa]\s+)?(?:local|endereco|{_BENS}))\s*,?\s+)estando\b(?!\s+(?:[oa]s?\s+)?(?:{_BENS}|{_ALGUEM}|ocupad|desocupad|vazi|invadid))|"
    rf"\bestando\b(?=\s+(?:eu\s+|este\s+\w+\s+)?(?:la|ali|(?:present\w+\s+)?n[oa]\s+(?:\w+\s+)?(?:local|endereco|diligencia|{_BENS}))\b[^.;]{{0,80}}?\b(?:constat|verifi[cq]|encontr|depar|observ|certifi[cq]|fui|fomos|vi\b|apur|notei)\w*)")
# "não há direito de preferência e o imóvel está ocupado": a segunda oração afirma por si, e a negação ou o "se" da primeira não a alcança
_RE_ORACAO_QUE_AFIRMA = re.compile(
    rf"\s(?=(?:e|mas|porem|contudo|todavia|entretanto|pois|porque|porquanto)\s+(?:[oa]s?|est[ea]|ess[ea])\s+{_REFERIDO_BEM}{_BENS}\b(?:\s+(?!{_OUTRA_ORACAO}\b)\w+){{0,3}}?\s+(?:se\s+)?(?:esta|encontra(?:-se)?|acha(?:-se)?|permanece|segue|continua)\s+"
    rf"(?:\w+mente\s+|ainda\s+|hoje\s+)?(?:ocupad|invadid|habitad|alugad|arrendad|locad)[oa]\b(?!\s*[:?])|"
    rf"(?:e|mas|porem|pois|porque)\s+(?:[oa]\s+)?{_BENS}\s+(?:ocupad|invadid)[oa]\s+(?:por|pel[oa]s?)\s+(?:\w+\s+)?{_ALGUEM}|"
    rf"(?:e|mas|porem|contudo|todavia|entretanto|pois)\s+(?:est[ea]|o\s+presente)\s+(?:{_BENS}\s+)?(?:se\s+)?(?:esta|encontra(?:-se)?|acha(?:-se)?|permanece|segue|continua)\s+(?:\w+mente\s+|ainda\s+|hoje\s+)?(?:ocupad|invadid|habitad|alugad|arrendad|locad)[oa]\b(?!\s*[:?]))")
_RE_ACABA_EM_IMOVEIS_OCUPADOS = re.compile(r"\b(?:imoveis|bens|unidades)\s+(?:\w+\s+){0,3}?ocupad[oa]s\s*,?\s*$")
# "imóveis desocupados podem ser visitados", "não há garantia de que o imóvel esteja desocupado": nada dizem do próprio imóvel
_RE_NAO_AFIRMA_VAZIO = re.compile(rf"\s*(?:(?:os\s+)?(?:imoveis|bens|lotes)\s+{_VAZIO}|(?:nao\s+ha|nao\s+se\s+da|sem)\s+(?:garantia|certeza|confirmacao|prova|informacao)\s+de\s+que)\b")
_RE_NEGA_A_OCUPACAO = re.compile(rf"\b(?:nao|sem|nem|nenhum\w*|ninguem|inexist\w+|livres?)\b[^,;]{{0,60}}?{_RE_ASSUNTO.pattern.replace('?P<vazio>', '?:').replace('?P<ocupado>', '?:').replace('?P<tomado>', '?:')}|{_VAZIO}")
# "embora o imóvel esteja ocupado": o subjuntivo da concessão conta um fato
_RE_EMBORA_ESTEJA = re.compile(rf"(\b(?:embora|conquanto)\s+(?:(?:[oa]s?|est[ea])\s+{_BENS}\s+)?(?:\w+\s+)?)esteja(?=\s+(?:\w+\s+)?(?:ocupad|invadid))")
_RE_TEM_ASSUNTO = re.compile(r"ocup|abitad|vazi|\bvag[oa]|\blivre|inva[sd]|posse|morador|\bmora|resid|locad|alugad|arrendad|acampament|assentament|\bdesoc|\bsai|entreg|deix")


def _apagar_trechos(n: str, trechos: Iterable[tuple[int, int]]) -> str:
    """O texto com os trechos trocados por ``_FORA``, sem mudar as posições."""
    pedacos, pos = [], 0
    for a, b in sorted(trechos):
        if b > pos:
            a = max(a, pos)
            pedacos += [n[pos:a], _FORA * (b - a)]
            pos = b
    return "".join(pedacos) + n[pos:]


# "O atual ocupante é o caseiro"
_RE_ATUAL_OCUPANTE_E = re.compile(rf"\b(?:atua(?:l|is)\s+(?:ocupante|morador)\w*|(?:ocupante|morador)\w*\s+atua(?:l|is))\s+(?:d[oa]s?\s+{_REFERIDO_BEM}{_BENS}\s+)?(?:e|sao)\s+(?:[oa]s?\s+|uma?\s+)?(?:\w+\s+)?{_ALGUEM}(?![^.;]{{0,20}}\?)")
# "O ocupante é o executado.", "Os ocupantes são parentes do executado.": sem o acento, "e" também é a conjunção; por isso a frase tem de acabar ali
_RE_O_OCUPANTE_E = re.compile(
    rf"(?:^|(?<=[.;:!?\n]))\s*(?:[oa]\s+(?:ocupante|morador[a]?)\s+(?:d[oa]s?\s+{_REFERIDO_BEM}{_BENS}\s+)?e\s+(?:[oa]s?\s+|uma?\s+)?(?:\w+\s+)?{_ALGUEM}(?:\s+d[oa]s?\s+{_ALGUEM})?"
    rf"(?:\s+e\s+(?:su?[ae]s?|seus?)\s+\w+)?\s*(?:[.;!]|$)|[oa]s\s+(?:ocupantes|morador[ae]s)\s+(?:d[oa]s?\s+{_REFERIDO_BEM}{_BENS}\s+)?sao\s+(?:[oa]s?\s+|uma?\s+)?(?:\w+\s+)?{_ALGUEM})")
_RE_DESOCUPOU_PERGUNTADO = re.compile(rf"\b(?:{_TERCEIRO}|{_DO_DONO})\b[^.;?!]{{0,60}}?\s{_SAIU}[^.;?!]{{0,40}}\?")


def _nao_abre_outra_oracao_simples(n: str, pos: int) -> bool:
    """Em "...? Não há informação", o "não" é de outra oração."""
    return not re.match(rf"\s*(?:{_ROTULO_DE_RESPOSTA})?\s*(?:ainda\s+)?nao\s*(?:$|[.,;!|)\n]|ainda\b|ate\s)", n[pos:pos + 80])


# "Imóveis ocupados não poderão ser visitados, como é o caso deste, ocupado pelo executado"
_RE_E_O_CASO_DESTE = re.compile(rf"(?<!\bnao )\be\s+o\s+caso\s+(?:dest[ea]|d[oa]\s+present[ea])(?:\s+{_BENS})?\s*,?\s+(?:que\s+(?:se\s+)?(?:esta|encontra(?:-se)?)\s+)?(?:ocupad|invadid)[oa]\b(?!\s*\?)")


def _afirmacoes_avulsas(n: str) -> list[tuple[int, str]]:
    """Gente no imóvel dita por número, por abreviatura, por acampamento ou pela recusa em sair."""
    def antes(pos: int) -> str:
        janela = n[max(0, pos - 200):pos]
        cortes = list(_RE_FIM_DO_PERIODO.finditer(janela))
        return janela[cortes[-1].end():] if cortes else janela

    achados = []
    for m in _RE_CONTAGEM.finditer(n):
        if int(m.group("n")) and not _RE_QUANTOS_CABEM.search(antes(m.start())) and not _RE_ASSUNTO_ALHEIO.search(antes(m.start())) and not re.search(rf"\b{_LUGAR}", antes(m.start())):
            achados.append((m.start(), "ocupado"))
    for padrao in (_RE_CONTAGEM_POR_EXTENSO, _RE_LISTA_DE_PRESENTES, _RE_OCUPADO_ABREVIADO, _RE_OCUPACAO_DE_QUEM, _RE_ACAMPAMENTO):
        for m in padrao.finditer(n):
            a = antes(m.start())
            if _RE_NEGA_ANTES.search(a) or _sob_condicao(a) or _sujeito_ao_lado(a) or padrao is _RE_CONTAGEM_POR_EXTENSO and _RE_QUANTOS_CABEM.search(a):
                continue
            if padrao is _RE_ACAMPAMENTO:
                la, longe = _RE_NO_LUGAR.search(m.group("depois")), re.search(rf"\b(?:vizinh|lindeir|proxim|perto|regiao|municipio|{_AO_LADO})", m.group("depois"))
                do_bem = re.search(rf"\b{_BENS}\s+(?:\w+\s+)?$", a)
                if longe or not (la and _lugar(m.group("depois"), la) or do_bem) or re.search(r"\b(?:divisas?|vizinh\w*|margens|entorno|frente|lado|perto|proxim\w+|limites?)\s+(?:d[oae]s?|ao?|com)\s+(?:\w+\s+){0,2}$", a):
                    continue
                # "já houve acampamento no imóvel, encerrado em 2015"
                if re.match(r"hou?v|existi", m.group(0)) and (_terminou(m.group("depois")) or re.search(r"\bja\s+$", a) or re.search(r"\b(?:encerrad|desfeit|desmontad|desmobilizad|extint)", m.group("depois"))):
                    achados.append((m.start(), "a confirmar"))
                    continue
            achados.append((m.start(), "ocupado"))
    for m in _RE_DESOCUPOU_PERGUNTADO.finditer(n):  # "O executado desocupou o imóvel? Não."
        if not _sob_condicao(antes(m.start())) and resposta_da_pergunta(n, m.end() - 1) == "nao" and not _nao_abre_outra_oracao_simples(n, m.end()):
            achados.append((m.start(), "duvidoso"))
    for m in re.finditer(rf"\b{_BENS}\s+(?:se\s+)?(?:esta|encontra(?:-se)?|acha(?:-se)?)\s+(?:\w+mente\s+)?livre(?:\s+e\s+desimpedid[oa])?\s*\?", n):
        if not _sob_condicao(antes(m.start())) and resposta_da_pergunta(n, m.end() - 1) == "nao" and not _nao_abre_outra_oracao_simples(n, m.end()):
            achados.append((m.start(), "a confirmar"))  # "O imóvel está livre? Não": de gente ou de ônus, não se sabe
    for m in (*_RE_ATUAL_OCUPANTE_E.finditer(n), *_RE_O_OCUPANTE_E.finditer(n)):
        if not _sob_condicao(antes(m.start())) and not _sujeito_ao_lado(antes(m.start())):
            achados.append((m.start(), "ocupado"))
    for m in _RE_E_O_CASO_DESTE.finditer(n):
        achados.append((m.start(), "ocupado"))
    for padrao in (_RE_NAO_SAIU, _RE_RECUSA_SE, _RE_PRAZO_PARA_SAIR):
        for m in padrao.finditer(n):
            if padrao is _RE_NAO_SAIU and _RE_NAO_E_RECUSA.match(n, m.end()) or re.match(r"vendedor", m.groupdict().get("quem") or ""):
                continue  # "o proprietário não quis entregar o imóvel por preço vil"
            a = antes(m.start()) + (m.group("entre") if padrao is _RE_NAO_SAIU else "")
            if not (_sob_condicao(a) or re.search(r"\b(?:caso|se(?!\s+(?:recus|neg|op))|arrematante)\b(?<!-se)", m.group(0)) or _RE_NEGA_ANTES.search(antes(m.start()))):
                achados.append((m.start(), "a confirmar"))
    return achados


# a linha que começa por "Imóvel", "O imóvel" ou "O executado", com maiúscula, é outra frase, ainda que a de cima não tenha ponto
_RE_LINHA_NOVA = re.compile(rf"(?<![,:\-\u2013/(])\n(?=(?:[oa]s?\s+)?(?:{_BENS}|{_ALGUEM}|fato|riscos?|arrematante|comprador|adquirente|leiloeir[oa]|posso|est[ea]\s+(?:esta|(?:se\s+)?encontra(?:-se)?))\b)")
# "Caso esteja ocupado, a desocupação caberá ao arrematante - O imóvel está ocupado pelo executado": o traço separa a regra do fato
_RE_TRACO_E_FATO = re.compile(
    rf"(?<=\s)[-\u2013](?=\s+(?:(?:[oa]|est[ea]|ess[ea])\s+)?(?:{_REFERIDO_BEM}{_BENS}\s+(?:\w+\s+)?(?:(?:se\s+)?(?:esta|encontra(?:-se)?|acha(?:-se)?)\s+(?:\w+\s+)?(?:ocupad|invadid)|(?:ocupad|invadid)[oa]\s+(?:por|pel[oa]s?)\s)|(?:esta|encontra-se)\s+(?:ocupad|invadid)))")
_RE_E_REGRA = re.compile(r"(?<![-\w])(?:caso|se|quando|pode[m]?|podera[o]?|deve[m]?|devera[o]?|cabera|sera|serao|permitid|vedad|proibid|nao\s+ha|podem)\b")
_RE_LINHA_INACABADA = re.compile(r"(?:^|\W)(?:[oa]s?|a[os]{1,2}|d[eoa]s?|n[oa]s?|em|um|uma|que|e|ou|se|com|sem|por|pel[oa]s?|para|dit[oa]s?|referid[oa]s?|presente|ess[ea]|est[ea]|sobre|entre|outro|outra|seu|sua|cujo|cuja)$")


def _separar_as_linhas(n: str, original: str) -> str:
    n = _RE_TRACO_E_FATO.sub(lambda m: ";" if original[m.end():m.end() + 4].lstrip()[:1].isupper() and _RE_E_REGRA.search(re.split(r"[.;?!]", n[max(0, m.start() - 200):m.start()])[-1]) else m.group(0), n)
    return _RE_LINHA_NOVA.sub(lambda m: ";" if original[m.end()].isupper() and not _RE_LINHA_INACABADA.search(n[max(0, m.start() - 12):m.start()]) else "\n", n)


# a resposta que diz, ela mesma, que não há ninguém: "Não, não há moradores", "Resposta: Inexistem ocupantes"
_RE_RESPOSTA_QUE_ESVAZIA = re.compile(rf"[?:][^?]*?(?:\bnao\s+(?:ha|existe[m]?|(?:se\s+)?(?:esta|encontra))\s+(?:\w+\s+)?(?:{_GENTE}|ocupad|habitad)|\binexist\w+\s+(?:\w+\s+)?{_GENTE}|(?<!\w){_VAZIO}|\bem\s+outr[oa]\b)")


def ocupacao_respondida(n: str, original: str = "") -> tuple[list[tuple[int, int, str]], str]:
    """Lê o que só se entende junto (pergunta, campo e formulário de marcar) e tira do texto o que não diz como o imóvel está.

    ``n`` em minúsculas, sem acento, com as quebras de linha. Devolve ``(começo, fim, estado)`` de cada achado e o texto, com as mesmas
    posições e sem quebras, em que já não aparecem o rótulo respondido, o passado encerrado, a cláusula geral, a promessa de
    desocupar, a confrontação e a área ocupada por construção. Estados: os de sempre e "duvidoso" (a confirmar na análise; no anúncio,
    que não tem esse grau, ocupado), "em duvida" (como "a confirmar") e "entrega negada" (como "duvidoso"): os dois últimos ainda calam o
    "desocupado" dito noutro ponto. ``original``: o mesmo texto, nas mesmas posições, com as maiúsculas, para distinguir "ocupado por Ana Torres" de "ocupado por torres".
    """
    if len(original) != len(n):
        original = ""
    n = n.replace("\u2014", "\u2013")  # o travessão vale como o traço
    if not _RE_TEM_ASSUNTO.search(n):
        return [], n.replace("\n", " ")
    if original:
        n = _separar_as_linhas(n, original)
    achados: list[tuple[int, int, str]] = []

    def anotar(lidos: list[tuple[int, int, int, int, Optional[str]]], caixa: bool = False) -> str:
        for a, b, de, ate, estado in lidos:
            if estado:
                if estado == "a confirmar" and not caixa and not _RE_RESPOSTA_QUE_ESVAZIA.search(n, a, ate):
                    estado = "em duvida"  # "Não. Há contudo um caseiro": cala o "desocupado" dito noutro ponto
                achados.append((de, ate, estado))
        return _apagar_trechos(n, [(a, b) for a, b, *_ in lidos])

    n = anotar(_ler_formularios(n), caixa=True)
    perguntas, n = _ler_perguntas(n, original)
    n = anotar(perguntas)
    n = anotar(_ler_campos(n, original))
    corrido = _RE_NAO_SE_ADMITE.sub(lambda m: " " * len(m.group(0)), n.replace("\n", " "))
    corrido = _RE_ESTANDO_NO_LOCAL.sub(lambda m: (m.group("um") or "").ljust(len(m.group(0))), corrido)
    n = _RE_TANTO_FAZ.sub(lambda m: _FORA * len(m.group(0)), _RE_ABREVIATURA.sub(r"\1 ", corrido))
    corrido, n = (_RE_EMBORA_ESTEJA.sub(r"\1esta  ", t) for t in (corrido, n))
    cortadas: list[int] = []
    for m in _RE_ORACAO_QUE_AFIRMA.finditer(n):
        desde = max(0, m.start() - 300, (cortadas[-1] + 1) if cortadas else 0, *(n.rfind(c, max(0, m.start() - 300), m.start()) + 1 for c in ".;:?!"))
        primeira = n[desde:m.start()]
        # "não há posseiros, mas o imóvel está ocupado pelo executado": as duas orações são da ocupação, e uma ressalva a outra
        regra = _RE_ACABA_EM_IMOVEIS_OCUPADOS.search(primeira) and not re.search(r"\b(?:se|caso|quando)\b", primeira)
        partes = primeira.rstrip(" ,").split(",")
        if len(partes) > 1 and len(partes[-1].split()) > 2 and not _sob_condicao(partes[-1]) and not _RE_NEGA_A_OCUPACAO.search(partes[-1]):
            regra = True  # "Caso esteja ocupado, a desocupação é do comprador, mas o imóvel está ocupado pelo executado"
        if _RE_NAO_AFIRMA_VAZIO.match(primeira) and not re.search(r"\b(?:se|caso|quando)\b", primeira):
            regra = True
        if (regra or not _sob_condicao(primeira)) and (regra or _RE_NAO_AFIRMA_VAZIO.match(primeira) or not _RE_NEGA_A_OCUPACAO.search(primeira)) and corrido[m.start()] == " ":
            cortadas.append(m.start())
    if cortadas:
        corrido, n = ("".join(t[a:b] + ";" for a, b in zip([0] + [c + 1 for c in cortadas], cortadas)) + t[cortadas[-1] + 1:] for t in (corrido, n))
    tirar: list[tuple[int, int]] = []
    fins = [m.start() for m in _RE_FIM_DO_PERIODO.finditer(n)]
    for m in _RE_SO_NESSA_PARTE.finditer(n):  # "não há moradores na casa de caseiro"
        tirar.append(m.span())
    # "Imóveis ocupados: a desocupação é do comprador. Imóveis desocupados: entrega após o registro": as duas regras do vendedor
    dois_titulos = bool(re.search(r"\bimoveis\s+ocupados\s*:", n) and re.search(r"\bimoveis\s+desocupados\s*:", n))
    for m in _RE_TERMO_A_PESAR.finditer(n):
        i = bisect_left(fins, m.start())
        ini, fim = max(fins[i - 1] + 1 if i else 0, m.start() - 240), min(fins[i] if i < len(fins) else len(n), m.end() + 200)
        termo, antes, depois = m.group(0), n[ini:m.start()], n[m.end():fim]
        if i < len(fins) and fins[i] == fim and n[fim] == "?":
            continue
        if dois_titulos and re.search(r"\bimoveis\s+$", antes) and re.match(r"\s*:", depois):
            tirar.append((m.start(), fim))
            continue
        if m.lastgroup == "vazio" and _RE_CONTRARIADO_ADIANTE.match(n, m.end()):  # "desocupado conforme o edital; a vistoria, porém, encontrou ..."
            estado = "a confirmar"
        elif m.lastgroup == "vazio":
            estado = _vazio_que_nao_vale(termo, antes, depois)
            if re.search(r"\b(?:nao|nunca|jamais|fals\w+|inverdad\w+|inverid\w+|neg(?:a|ou|am|aram))\b", antes):  # o "desocupado" que a frase nega tira a base do que se disse noutro ponto
                estado = {"a confirmar": "em duvida", "duvidoso": "entrega negada"}.get(estado or "", estado)
        elif m.lastgroup == "posse":
            estado = _ocupado_que_nao_vale(termo, antes, depois) if re.search(r"\b(?:esteve|estiveram)\s+(?:\w+\s+)?$", antes) else None
        else:
            estado = _ocupado_que_nao_vale(termo, antes, depois, original[m.end():m.end() + 80], n[fim:fim + 260])
        if estado is None:
            continue
        if m.lastgroup == "ocupado" and estado in ("", "a confirmar") and (ocupa := _RE_ALGUEM_OCUPA.match(n, m.end())) and not re.search(r"\b(?:nao|ninguem|nunca|nem)\b[^,;]*$|\b(?:confront|vizinh|divis)\w*", ocupa.group(0)):
            estado = "duvidoso"
        if estado == "causa":  # o fato já é lido no texto corrido, e isto só o garante onde o "pode" da frase o faria parecer hipótese
            if not _nao_e_do_imovel(termo, antes, depois):
                achados.append((m.start(), m.end(), "duvidoso"))
            continue
        # "por lavoura de café. O caseiro franqueou a entrada": o uso do solo não cala quem a frase seguinte mostra
        com_morador = estado == "duvidoso" and m.lastgroup == "ocupado" and _por_construcao(depois, original[m.end():m.end() + 80]) and not _sujeito_ao_lado(antes)
        if estado and (com_morador or not _nao_e_do_imovel(termo, antes, depois)):
            achados.append((m.start(), m.end(), estado))
        falso = (_RE_E_FALSO_QUE if m.lastgroup == "vazio" else _RE_E_FALSO_QUE_ESTA).search(antes)  # sai a oração inteira: "não é verdade que o imóvel esteja vazio, pois está ocupado"
        tirar.append((ini + falso.start() if falso else m.start(), m.end()))
        podem = m.lastgroup == "ocupado" and estado == "" and _RE_ALGUNS_PODEM_ESTAR.search(antes)
        if podem:
            tirar.append((ini + podem.start("podem"), m.end()))
        if m.lastgroup == "ocupado" and _clausula_geral(antes, depois) is not None:  # "para imóveis ocupados, a desocupação é por conta do comprador"
            tirar += [d.span() for d in re.compile(r"\bdesocupac\w+").finditer(n, ini, fim)]
            # "..., e este está ocupado pelo executado": o "não poderão" da regra não faz hipótese da oração seguinte
            regra = _RE_PREDICADO_DA_REGRA.match(n, m.end(), fim)
            if regra and not _RE_ASSUNTO.search(regra.group(0)):
                tirar.append(regra.span())
    achados += [(pos, pos, estado) for pos, estado in _afirmacoes_avulsas(n)]
    return sorted(achados), _apagar_trechos(corrido, tirar)


_RE_PREDICADO_DA_REGRA = re.compile(rf"(?:(?!\s[-\u2013]\s|\s(?:e|mas|porem|contudo|todavia)\s+(?:[oa]s?|est[ea]s?|ess[ea]s?|{_BENS})\b)[^,;:|])+")
_RE_ATE_A_INTERROGACAO = re.compile(r"[^.;!?|\u2022]{0,400}\?")
_RE_RESPOSTA_EM_BRANCO = re.compile(rf"\?\s*(?:r\w*\s*[.:]\s*)?{_EM_BRANCO}")
# "ocupado por terceiros? Não." nega os terceiros, e não a ocupação
_RE_PERGUNTA_COM_QUEM = re.compile(r"\b(?:por|pel[oa]s?)\s+\w|\b(?:irregular|indevid|clandestin|ilega)")


def resposta_da_pergunta(n: str, pos: int) -> Optional[str]:
    """O que responde a pergunta que termina em ``n[pos] == "?"``: "sim", "nao" ou ``None`` (em branco, ou outra coisa)."""
    m = _RE_RESPOSTA.match(n, pos)
    if not m or _RE_RESPOSTA_EM_BRANCO.match(n, pos):
        return None
    return "sim" if m.group("sim") else "nao" if m.group("nao") else None


def forcas_da_ocupacao(n: str, sujeito_conferido: bool = False) -> dict[str, int]:
    """Força com que o texto (minúsculo, sem acento) afirma cada estado; 0 quando não afirma.

    "a confirmar" conta à parte a frase que supõe a ocupação, ou fala de uma que pode ter acabado, sem afirmá-la.
    Com ``sujeito_conferido``, quem chama já tirou o que fala do vizinho, do bairro e do uso do solo, e lê à parte a
    ocupação dita com verbo de moradia (``moradia_declarada``).
    """
    forca = {"ocupado": 0, "desocupado": 0, "a confirmar": 0}
    if not sujeito_conferido:
        for _, estado in moradia_declarada(n):
            forca[estado] = 3 if estado == "ocupado" else 1
    n = sem_formulas(n)
    n = _RE_ESTANDO_AFIRMADO.sub("esta", RE_CONSTATADA_COMO_CONDICAO.sub(" caso", n))
    usados = bytearray(len(n))  # posições já lidas por uma regra anterior
    for padrao, estado, peso in _REGRAS_OCUPACAO_COMPILADAS:
        for m in padrao.finditer(n):
            if 1 in usados[m.start():m.end()]:
                continue
            usados[m.start():m.end()] = b"\x01" * (m.end() - m.start())
            if estado is None:
                continue
            # "O imóvel está ocupado? Não.": a pergunta vale pelo que a resposta diz
            pergunta = _RE_ATE_A_INTERROGACAO.match(n, m.end())
            if pergunta:
                resposta = resposta_da_pergunta(n, pergunta.end() - 1)
                if not resposta or estado not in ("ocupado", "desocupado"):
                    continue
                if resposta == "nao":
                    if peso < 2 or estado == "ocupado" and _RE_PERGUNTA_COM_QUEM.search(n, m.start(), pergunta.end()):
                        continue
                    estado = "desocupado" if estado == "ocupado" else "ocupado"
            inicio_frase = max(n.rfind(c, max(0, m.start() - 301), m.start()) for c in ".;:") + 1
            contexto = n[max(inicio_frase, m.start() - 60):m.start()]
            if _RE_CONDICIONAL.search(contexto):
                continue
            termo, duvida = _RE_TERMO_TOMADO.search(n, m.start(), m.end()), _RE_SEM_PROVA.search(contexto)
            if duvida and not _RE_OUTRA_AFIRMACAO.search(contexto[duvida.start():] + m.group(0)) and _RE_E_O_QUE_SE_DUVIDA.search(
                    contexto[duvida.start():] + n[m.start():termo.start() if termo else m.start()]):
                continue
            # "livre ou não de ocupantes, correndo a desocupação por conta do arrematante": a cláusula inteira é de praxe
            if peso == 1 and estado == "ocupado" and _TANTO_FAZ in re.match(r"[^.;]*", n[max(inicio_frase, m.start() - 300):m.end() + 200]).group(0):
                continue
            if termo:
                antes, depois = n[max(inicio_frase, termo.start() - 300):termo.start()], n[termo.end():termo.end() + 200]
                if not sujeito_conferido and _nao_e_do_imovel(termo.group(0), antes, depois):
                    continue
                if estado == "ocupado" and _RE_OCUPACAO_A_CONFERIR.search(antes):
                    continue
                if estado == "ocupado" and re.match(rf"ocupac|invas|invad|{_GENTE}", termo.group(0)):
                    if _RE_SE_HOUVER.match(depois) or _RE_PROFISSAO.match(depois) and termo.group(0) == "ocupacao" and not _RE_BEM_COM.search(antes):
                        continue
                    if m.start() == termo.start() and _RE_CLAUSULA_DEPOIS.match(depois) or _ocupacao_resolvida(depois) and not _RE_SAIDA_EM_PARTE.search(re.match(r"[^.;]*", depois).group(0)):
                        forca["a confirmar"] = 1
                        continue
            forca[estado] = max(forca[estado], peso)
    return forca


TIRA_A_BASE_DO_VAZIO = ("entrega negada", "em duvida")


def detectar_ocupacao(texto: Any) -> Optional[str]:
    """Diz se o texto declara o imóvel "ocupado" ou "desocupado" (``None`` se não declara).

    É a leitura de :func:`ocupacao_lida` depois do piso de segurança (``garimpo.piso``): "ocupado" vale se esta
    leitura ou a anterior o afirmam; "desocupado", só se as duas concordam.
    """
    return _piso.ocupacao_do_anuncio(ocupacao_lida(texto), texto)


def ocupacao_lida(texto: Any) -> Optional[str]:
    """A leitura deste módulo, sem o piso: "ocupado", "desocupado" ou ``None``.

    Entende negações ("não se encontra ocupado" é desocupado) e ignora frases condicionais
    ("caso o imóvel esteja ocupado...") e o que fala do vizinho, do bairro ou do uso do solo. Quando há
    afirmações nos dois sentidos, vale a mais explícita sobre o imóvel; em empate, ``None``.
    """
    if not texto:
        return None
    respondidos, n = ocupacao_respondida(_com_as_linhas(texto), _com_as_linhas(texto, minusculas=False))
    forca = forcas_da_ocupacao(n)
    if not any(estado == "desocupado" for _, _, estado in respondidos):
        forca["ocupado"] = max(forca["ocupado"], 2 if any(estado in ("duvidoso", "entrega negada") for _, _, estado in respondidos) else 0)
    for _, _, estado in respondidos:
        if estado in ("duvidoso", "entrega negada"):
            continue
        forca["a confirmar" if estado == "em duvida" else estado] = 3 if estado in ("ocupado", "desocupado") else 1
    if forca["ocupado"] > 1 and any(estado == "desocupado" for _, _, estado in respondidos):
        return "ocupado"  # "O imóvel está ocupado? Não. Está invadido por posseiros": a resposta e o texto se contradizem, e fica o risco
    if forca["ocupado"] == forca["desocupado"] or forca["desocupado"] and any(estado in TIRA_A_BASE_DO_VAZIO for _, _, estado in respondidos):
        return None  # "Está desocupado. Será entregue desocupado? Não"
    return "ocupado" if forca["ocupado"] > forca["desocupado"] else "desocupado"


# --------------------------------------------------------------------------- #
# Dados pessoais
# --------------------------------------------------------------------------- #

_RE_CPF = re.compile(r"(?<![\d./-])\d{3}[. ]\d{3}[. ]\d{3}[-. /]\d{2}(?![\d])(?![.,/-]\d)")
_RE_CNPJ = re.compile(r"(?<![\d./-])\d{2}[. ]?\d{3}[. ]?\d{3} ?/ ?\d{4} ?-? ?\d{2}(?!\d)")
_RE_DOC_ROTULADO = re.compile(
    r"(?i)\b(?:cpf|cnpj|c\.p\.f\.?|c\.n\.p\.j\.?|cic)(?:\s*/\s*m[fe])?(?:\s*\(\s*m[fe]\s*\))?"
    r"\s*(?:sob\s+)?(?:o\s+)?(?:n[º°o.]*\s*)?[:\-]?\s*(\d[\d./\- ]{7,20}\d)"
)
_RE_RG = re.compile(
    r"(?i)\b(?:rg|r\.g\.|c[ée]dula\s+de\s+identidade|identidade)(?:\s*/?\s*ssp\s*/?\s*[a-z]{2})?"
    r"\s*(?:n[º°o.]*\s*)?[:\-]?\s*(\d[\d.\-/ ]{4,14}[\dxX])"
)


def _apagar_digitos(trecho: str) -> str:
    return re.sub(r"[0-9xX]", "*", trecho)


def _mascarar_uma_vez(texto: str) -> str:
    for padrao in (_RE_CNPJ, _RE_CPF):
        texto = padrao.sub(lambda m: _apagar_digitos(m.group(0)), texto)
    for padrao in (_RE_DOC_ROTULADO, _RE_RG):
        texto = padrao.sub(
            lambda m: m.group(0)[: m.start(1) - m.start(0)] + _apagar_digitos(m.group(1)), texto
        )
    return texto


def mascarar_documentos(texto: str) -> str:
    """Troca os dígitos de CPF, CNPJ e RG por ``*``, sem mudar o comprimento do texto.

    Aplicar de novo ao resultado não muda nada: quem confere um texto guardado pode comparar
    ``mascarar_documentos(t) == t`` (é o que o validador faz).
    """
    for _ in range(4):  # um número colado em outro só aparece depois que o primeiro é apagado
        novo = _mascarar_uma_vez(texto)
        if novo == texto:
            break
        texto = novo
    return texto


def tem_documento_pessoal(texto: object) -> bool:
    """O texto ainda traz CPF, CNPJ ou RG com os dígitos à mostra?"""
    return isinstance(texto, str) and mascarar_documentos(texto) != texto
