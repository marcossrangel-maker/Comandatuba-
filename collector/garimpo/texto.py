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
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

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
_ESTAR = r"(?:(?:se\s+)?(?:esta|estao|encontra(?:-se)?|encontram(?:-se)?|acha(?:-se)?|consta(?:\s+como)?|permanece|segue|foi|e)\s+)"
_QUEM_PAGA = r"(?:arrematante|comprador(?:a)?|adquirente|licitante|proponente)"
_REGRAS_OCUPACAO: tuple[tuple[str, Optional[str], int], ...] = (
    # formulações que não afirmam nada
    (r"\b(?:des)?ocupad[oa]s?\s*(?:ou|/|e/ou)\s*(?:nao|(?:des)?ocupad[oa]s?)\b", None, 0),
    # negações
    (rf"\bnao\s+{_ESTAR}?(?:mais\s+)?ocupad[oa]s?\b", "desocupado", 3),
    (rf"\bnao\s+{_ESTAR}?(?:mais\s+)?desocupad[oa]s?\b", "ocupado", 3),
    (r"\b(?:sem|nao\s+(?:ha|possui|tem)|nao\s+existem?|inexist\w+|livre\s+de)\s+(?:ocupantes?|ocupacao|moradores|invasores|posseiros)\b",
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
    (r"\b(?:na|em|sob\s+a)\s+posse\s+(?:direta\s+)?de\s+terceiros?\b", "ocupado", 3),
    (r"\b(?:ha|existem?|possui|com)\s+(?:ocupantes?|moradores|invasores|posseiros)\b", "ocupado", 3),
    (r"\bocupacao\s+(?:irregular|por\s+terceiros?|indevida)\b", "ocupado", 3),
    (r"\bocupad[oa]s?\b", "ocupado", 2),
    (r"\b(?:invadid[oa]s?|habitad[oa]s?|locad[oa]s?|alugad[oa]s?|arrendad[oa]s?)\b", "ocupado", 2),
    (rf"\bdesocupacao\b[^.;]{{0,80}}?\b(?:por\s+conta|a\s+cargo|responsabilidade|expensas|onus)\b[^.;]{{0,30}}?\b{_QUEM_PAGA}\b",
     "ocupado", 1),
    (rf"\b(?:a\s+cargo|por\s+conta|responsabilidade)\s+d[oa]\s+{_QUEM_PAGA}\b[^.;]{{0,120}}?\bdesocupacao\b", "ocupado", 1),
)
_REGRAS_OCUPACAO_COMPILADAS = tuple((re.compile(p), estado, forca) for p, estado, forca in _REGRAS_OCUPACAO)
_RE_CONDICIONAL = re.compile(
    r"\b(?:caso|se|quando|eventual(?:mente)?|na\s+hipotese|havendo|estando|esteja|estiver|estejam|"
    r"ainda\s+que|mesmo\s+que|porventura|acaso|independentemente|seja|sejam|possivel|eventuais)\b"
)


def detectar_ocupacao(texto: Any) -> Optional[str]:
    """Diz se o texto declara o imóvel "ocupado" ou "desocupado" (``None`` se não declara).

    Entende negações ("não se encontra ocupado" é desocupado) e ignora frases condicionais
    ("caso o imóvel esteja ocupado..."). Quando há afirmações nos dois sentidos, vale a mais
    explícita sobre o imóvel; em empate, ``None``.
    """
    if not texto:
        return None
    n = sem_acento(texto)
    forca = {"ocupado": 0, "desocupado": 0}
    usados: list[tuple[int, int]] = []
    for padrao, estado, peso in _REGRAS_OCUPACAO_COMPILADAS:
        for m in padrao.finditer(n):
            if any(m.start() < fim and inicio < m.end() for inicio, fim in usados):
                continue
            usados.append(m.span())
            if estado is None:
                continue
            inicio_frase = max(n.rfind(".", 0, m.start()), n.rfind(";", 0, m.start()), n.rfind(":", 0, m.start())) + 1
            if _RE_CONDICIONAL.search(n[max(inicio_frase, m.start() - 60):m.start()]):
                continue
            forca[estado] = max(forca[estado], peso)
    if forca["ocupado"] == forca["desocupado"]:
        return None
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
