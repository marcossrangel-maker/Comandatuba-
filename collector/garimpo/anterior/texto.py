# CÓPIA CONGELADA. Não edite: este arquivo é a leitura de risco como estava no commit 39ced84 (garimpo/texto.py),
# guardada para servir de piso de segurança (veja garimpo/piso.py). Só os imports e o caminho dos dados foram
# ajustados para a nova pasta. Correções de leitura vão em garimpo/texto.py, nunca aqui.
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

from ..modelo import BRT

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
        from .. import municipios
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
_HA_OCUPACAO = (rf"(?:ha|havia|houve|existem?|existiam?|ocorreu|possui|tem|com|constam?|sofr(?:e|eu)(?:\s+com)?|"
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
_RESSALVA_VAZIA = (r"\s*(?:(?:por|pel[oa]s?|[oa]s?|em|de|d[oa]s?|n[oa]s?)\s+)?(?:(?:melhor|eventua\w+|as|os|expressa)\s+)?(?:de\s+)?"
                   r"(?:engano|erro|juizo|informac|disposic|prova\b|provas\b|determinac|previs|estipul|ordem|decis|acordo|casos?\b|hipotese|"
                   r"condomin|tribut|impost|despes|debit|taxa|iptu|itr\b|comissao|custas|anima(?:l|is)\b|gado|semovent|moveis|entulh|"
                   r"objeto|maquin|conta\b|cautel|precauc|seguranca|forca\b|lei\b|motivo|raz(?:ao|oes)\b)")
_SEM_RESSALVA = (r"(?!\s+(?:apenas|somente|so|exclusivamente|unicamente)\b)"
                 rf"(?![^.;,]{{0,60}},?[^.;,\w]*(?:com\s+)?{_RESSALVA}(?!{_RESSALVA_VAZIA}))"
                 rf"(?![^.;]{{0,120}}?{_RESSALVA}\s*(?![oa]s\s+d)(?:\w+\s+){{0,3}}?(?:{_QUEM_OCUPA}|(?:{_GENTE}|{_BENS}|proprietari[oa]s?|devedor(?:a|es)?|sede)\b))"
                 # "não há posseiros, mas o imóvel está ocupado pelo executado"
                 r"(?![^.;]{0,120}?\b(?:mas|porem|contudo|entretanto|todavia)\s+(?:(?!(?:nao|sem|nem|nenhuma?|vizinh\w*|lindeir\w*)\b)[\w-]+\s+){0,8}?"
                 rf"(?:ocupad[oa]s?|ocupacao|{_GENTE})\b)")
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
                r"declarad\w+)\b)")
_CAIXA_VAZIA, _CAIXA_MARCADA = r"[(\[]\s*[)\]]", r"[(\[]\s*x\s*[)\]]"

_REGRAS_OCUPACAO: tuple[tuple[str, Optional[str], int], ...] = (
    # formulações que não afirmam nada
    (r"\b(?:des)?ocupad[oa]s?\s*(?:ou|/|e/ou)\s*(?:nao|(?:des)?ocupad[oa]s?)\b", None, 0),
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
     r"\bsem\s+ocupacao\s+(?:definida|fixa|remunerada|licita)\b", None, 0),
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
    return bool(uso) and not _RE_USO_DE_ALGUEM.search(re.match(r"[^.;]{0,160}", depois).group(0), uso.end())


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
    rf"(?P<com>com|tem|possui|possuem))\s+(?:a\s+)?(?:(?:presenca|existencia)\s+de\s+)?{_QUANTA_GENTE}"
    r"(?:(?P<firme>familias?|pessoas|gente|terceir[oa]s?|estranhos)|(?P<do_campo>inquilin[oa]s?|locatari[oa]s?|arrendatari[oa]s?|comodatari[oa]s?|"
    r"meeir[oa]s?|parceir[oa]s?\s+agricolas?|caseir[oa]s?)|funcionari[oa]s?|empregad[oa]s?|trabalhador(?:a|es)?)\b"
    r"(?!\s+(?:\w+\s+)?(?:interessad|prejudicad|garantidor|cadastrad|habilitad|alhei|de\s+boa))")

_RE_VERBO_NEGADO = re.compile(
    r"\b(?:nao|nunca|jamais|nem|tampouco)\s+(?!(?:so|somente|apenas|obstante|nega\w*|negou|contest\w+|impugn\w+|discut\w+)\b)(?:[\w-]+\s+){0,2}$|\b(?:deixou|deixaram)\s+de\s+(?:\w+\s+)?$|"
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
    r"devido\s+a|(?:pelo|o|do|ao)\s+fato\s+de|tendo\s+em\s+vista|haja\s+vista|visto|dado|alem\s+de|nao\s+neg\w+|(?<!responsavel )por(?=\s+(?:\w+\s+){0,3}$))\b[^,;]*$")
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
    rf"\b(?:(?:{_ESTADO_DO_BEM}\s*,?\s*(?:e/ou|ou|/)\s*nao\b(?!\s+(?:foi|foram|esta|estao|ha|se|tem|possui)\b)|ou\s+nao\s+(?:\w+mente\s+)?{_ESTADO_DO_BEM}|"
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
    rf"\b(?:(?P<uso>uso|utilizacao|destinacao|situacao|(?:estado|condicao)\s+de\s+uso)|(?P<posse>posse|possuidor(?:a|es)?)|ocupac(?:ao|oes)|ocupantes?|moradores|(?P<casa>{_CASA}(?:\s+\w+){{0,4}}?))"
    rf"(?:\s+(?:atua(?:l|is)|direta|d[oa]\s+(?:imovel|bem|casa)))*\s*(?:\(s\)\s*)?:\s*(?P<moradia>(?:utilizad[oa]\s+(?:como|para)\s+)?{_SUA_MORADIA}\s+(?:\w+\s+)?(?=d[eoa]s?\s|pel[oa]s?\s)|"
    rf"(?:(?:onde|nela|ali|hoje|atualmente)\s+)?(?:resid(?:e|em|indo)|mora[m]?|vive[m]?|ocupad[oa]|habitad[oa])\s+)?(?:(?:com|por|d[eoa]s?|pel[oa]s?)\s+)?"
    rf"(?P<quem>{_QUANTA_GENTE}(?P<nome>{_TERCEIRO}|{_DO_DONO}))\b")


def _le_campo(frase: str, m: re.Match[str]) -> Optional[str]:
    nome, mora = m.group("nome"), m.group("moradia")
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
    rf"(?P<aposto>(?<=,\s)(?:(?:atual|atuais)\s+)?morador(?:a|as|es)?\s+))(?:d|n)(?:[oa]s?|est[ea]|ess[ea])\s+"
    rf"{_REFERIDO_BEM}(?P<bem>{_BEM_OU_CASA}|local)\b")
# "acompanhada pela moradora do imóvel", "segundo o morador do imóvel": alguém que esteve presente ou foi ouvido, e não o ocupante
# em tese da cláusula ("a intimação dos ocupantes do imóvel", "caso os moradores do imóvel não saiam")
_RE_MORADOR_OUVIDO = re.compile(
    r"\b(?:(?:acompanh\w+|recebid[oa]s?|recebeu|receberam|atendid[oa]s?|atendeu|atenderam|presencas?|companhia|informad[oa]s?|entrevist\w+|"
    r"autorizad[oa]s?|franquead[oa]s?|ouvid[oa]s?|encontr(?:ou|aram|amos|ad[oa]s?)|"
    r"(?:estav\w+|esteve|estiveram|fez-se|fizeram-se|achav\w+(?:-se)?|encontrav\w+(?:-se)?)\s+presentes?|"
    r"(?:informac(?:ao|oes)|relatos?|declarac(?:ao|oes)|esclareciment\w+)\s+(?:\w+\s+)?(?:d|pel))\b[^;.:]*|(?:segundo|conforme)\b[^;.:,]{0,50})$")
# "a visitação depende de autorização dos ocupantes do imóvel" supõe que eles existem, sem que ninguém os tenha visto
_RE_MORADOR_SUPOSTO = re.compile(r"\b(?:autorizac(?:ao|oes)|anuencia|consentimento|permissao|contato|agendamento|aviso)\b[^;.:]{0,60}$")
# quem o aposto ", morador do imóvel" descreve é gente: o tratamento, o parentesco ou o papel no processo
_RE_GENTE_ANTES_DO_APOSTO = re.compile(
    r"\b(?:sra?|srs|sras|dra?|senhor(?:a|es|as)?|dona|espos[oa]|marido|companheir[oa]|filh[oa]s?|mae|pai|irma[os]?|genro|nora|sogr[oa]|caseir[oa]s?|"
    r"executad[oa]s?|requerid[oa]s?|reu|res|reus|devedor(?:a|es|as)?|proprietari[oa]s?|inquilin[oa]s?|funcionari[oa]s?)\b[^;.:]{0,70}$")
_RE_MORADOR_EM_TESE = re.compile(
    r"\b(?:caso|eventua\w+|sera[o]?|seja[m]?|devera[o]?|deve[m]?|podera[o]?|intim\w+|notific\w+|cientific\w+|citac\w+|desocup\w+|despej\w+|imiss\w+|"
    r"remoc\w+|retirada)\b")
_RE_MORADOR_RELATA = re.compile(
    r"\s*,?\s*(?:[^,;]{1,60},\s*)?(?:(?:nao\s+)?(?:inform|declar|relat|afirm|permit|franque|recus|acompanh|receb|atend|autoriz|neg|impedi|assin|confirm|aleg)"
    r"(?:ou|aram|iu|iram|eu|eram)|diss(?:e|eram))\b")


def _le_morador(frase: str, m: re.Match[str]) -> Optional[str]:
    onde = _qual_bem(frase, *m.span("bem"))
    if m.group("aposto") is not None:
        # "Fulano de Tal, morador do imóvel, informou ...": o aposto de alguém que o texto nomeia
        antes = frase[max(0, m.start() - 140):m.start()]
        gente = _RE_GENTE_ANTES_DO_APOSTO.search(antes) or _RE_MORADOR_OUVIDO.search(antes) or _RE_MORADOR_RELATA.match(frase, m.end())
        if not gente or _RE_MORADOR_EM_TESE.search(antes[-80:]) or re.match(r"\s*,?\s*(?:nao|ainda\s+nao)\s+(?:identificad|localizad|encontrad)", frase[m.end():]):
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
    if condicoes or _RE_GENTE_QUALQUER.search(antes) or _RE_TALVEZ.search(antes) or _RE_SO_ALEGADO.search(antes) or _RE_OCUPACAO_RESOLVIDA.match(depois) or _RE_DESMENTIDO.match(depois):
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


_RE_ATE_A_INTERROGACAO = re.compile(r"[^.;!?|\u2022]*\?")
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
    usados: list[tuple[int, int]] = []
    for padrao, estado, peso in _REGRAS_OCUPACAO_COMPILADAS:
        for m in padrao.finditer(n):
            if any(m.start() < fim and inicio < m.end() for inicio, fim in usados):
                continue
            usados.append(m.span())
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
            inicio_frase = max(n.rfind(".", 0, m.start()), n.rfind(";", 0, m.start()), n.rfind(":", 0, m.start())) + 1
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
                    if m.start() == termo.start() and _RE_CLAUSULA_DEPOIS.match(depois) or _RE_OCUPACAO_RESOLVIDA.match(depois):
                        forca["a confirmar"] = 1
                        continue
            forca[estado] = max(forca[estado], peso)
    return forca


def detectar_ocupacao(texto: Any) -> Optional[str]:
    """Diz se o texto declara o imóvel "ocupado" ou "desocupado" (``None`` se não declara).

    Entende negações ("não se encontra ocupado" é desocupado) e ignora frases condicionais
    ("caso o imóvel esteja ocupado...") e o que fala do vizinho, do bairro ou do uso do solo. Quando há
    afirmações nos dois sentidos, vale a mais explícita sobre o imóvel; em empate, ``None``.
    """
    if not texto:
        return None
    forca = forcas_da_ocupacao(sem_acento(texto))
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
