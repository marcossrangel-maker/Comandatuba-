"""Consulta aos municípios paulistas (tabela ``dados/municipios_sp.json``).

A regra principal é nunca atribuir um anúncio à cidade errada: só há correspondência por nome
normalizado, por apelido da tabela explícita ou, em nomes longos, por um único caractere de
diferença com um só candidato possível. Na dúvida, a resposta é ``None``.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from .texto import sem_acento

ARQUIVO = Path(__file__).with_name("dados") / "municipios_sp.json"
RAIO_TERRA_KM = 6371.0088

# grafias antigas ou populares -> nome oficial da tabela
APELIDOS = {
    "Moji Mirim": "Mogi Mirim",
    "Mogimirim": "Mogi Mirim",
    "Moji Guaçu": "Mogi Guaçu",
    "Mogiguaçu": "Mogi Guaçu",
    "Moji das Cruzes": "Mogi das Cruzes",
    "Embu": "Embu das Artes",
    "São Luís do Paraitinga": "São Luiz do Paraitinga",
    "Brodosqui": "Brodowski",
    "Brodósqui": "Brodowski",
    "Ipauçu": "Ipaussu",
    "Florínea": "Florínia",
    "Ilha Bela": "Ilhabela",
    "Santa Rosa do Viterbo": "Santa Rosa de Viterbo",
    "Santana do Parnaíba": "Santana de Parnaíba",
    "Piraçununga": "Pirassununga",
    "Sud Menucci": "Sud Mennucci",
    "S. J. do Rio Preto": "São José do Rio Preto",
    "S. J. Rio Preto": "São José do Rio Preto",
    "SJ do Rio Preto": "São José do Rio Preto",
    "S. J. dos Campos": "São José dos Campos",
    "SJ dos Campos": "São José dos Campos",
    "S. J. do Rio Pardo": "São José do Rio Pardo",
    "S. J. da Boa Vista": "São João da Boa Vista",
}

_OUTRAS_UFS = frozenset(
    "ac al am ap ba ce df es go ma mg ms mt pa pb pe pi pr rj rn ro rr rs sc se to".split()
)


def _chave(nome: str) -> str:
    """Forma canônica de comparação: sem acentos, hífens, apóstrofos e pontos."""
    s = sem_acento(nome)
    s = re.sub(r"['’‘´`]", " ", s)
    s = re.sub(r"[-\u2013.]", " ", s)
    s = " ".join(s.split())
    # "d'Oeste", "D Oeste", "do Oeste" e "dOeste" são a mesma coisa
    return re.sub(r"\bd[o]?\s*(oeste|alho)\b", r"d\1", s)


@lru_cache(maxsize=1)
def _base() -> tuple[tuple[dict, ...], dict[int, dict], dict[str, dict]]:
    with ARQUIVO.open(encoding="utf-8") as f:
        registros = tuple(json.load(f))
    por_codigo = {int(r["ibge"]): r for r in registros}
    por_nome = {_chave(r["nome"]): r for r in registros}
    for apelido, oficial in APELIDOS.items():
        alvo = por_nome.get(_chave(oficial))
        if alvo is not None:
            por_nome.setdefault(_chave(apelido), alvo)
    return registros, por_codigo, por_nome


def todos() -> list[dict]:
    """Os 645 municípios (cópias, para que quem chama possa alterar à vontade)."""
    return [dict(r) for r in _base()[0]]


def por_ibge(codigo: Any) -> Optional[dict]:
    try:
        r = _base()[1].get(int(codigo))
    except (TypeError, ValueError):
        return None
    return dict(r) if r else None


def mesorregioes() -> list[str]:
    return sorted({r["mesorregiao"] for r in _base()[0]}, key=sem_acento)


_ABREVIADOS = {
    "s": ("sao", "santo", "santa"),
    "sto": ("santo",),
    "sta": ("santa",),
    "pres": ("presidente",),
    "eng": ("engenheiro",),
}


def _exato(chave: str) -> Optional[dict]:
    """Busca por nome ou apelido, expandindo abreviaturas. Ambiguidade vira ``None``."""
    por_nome = _base()[2]
    if chave in por_nome:
        return por_nome[chave]
    formas = [""]
    mudou = False
    for token in chave.split():
        opcoes = _ABREVIADOS.get(token, (token,))
        mudou = mudou or token in _ABREVIADOS
        formas = [f"{f} {o}".strip() for f in formas for o in opcoes][:27]
    if not mudou:
        return None
    achados = {por_nome[f]["ibge"]: por_nome[f] for f in formas if f in por_nome}
    return next(iter(achados.values())) if len(achados) == 1 else None


def _um_caractere(a: str, b: str) -> bool:
    """Verdadeiro se ``a`` e ``b`` diferem por uma troca, inserção ou remoção."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:]
    return a[i:] == b[i + 1:]


def _aproximado(chave: str) -> Optional[dict]:
    # Só nomes longos: nomes curtos de outros estados ficam a uma letra de cidades paulistas.
    if len(chave) < 10 or (" " not in chave and len(chave) < 12):
        return None
    achados = [r for r in _base()[0] if _um_caractere(chave, _chave(r["nome"]))]
    return achados[0] if len(achados) == 1 else None


_RE_PREFIXO = re.compile(
    r"^(?:(?:no|na|em)\s+)?(?:(?:municipio|cidade|comarca)(?:\s+e\s+(?:municipio|comarca))?\s+(?:de|da|do)\s+|"
    r"sp\s*[-/:,]\s*)"
)
_RE_SUFIXO_SP = re.compile(
    r"(?:\s*[-/,\u2013|]\s*|\s*\(\s*|\s+)(?:sp|s\.\s?p\.?|estado\s+de\s+sao\s+paulo)\s*\)?$"
    r"|\s*[-/,(\u2013|]\s*(?:sao\s+paulo|brasil)\s*\)?$"
)
_RE_SUFIXO_UF = re.compile(r"(?:\s*[/,(\u2013|]\s*|\s+-\s*|-(?=[a-z]{2}\)?$))([a-z]{2})\s*\)?$")


def achar(nome: Any) -> Optional[dict]:
    """Resolve o campo "município" como os sites o escrevem. Fora de SP ou desconhecido: ``None``."""
    if not isinstance(nome, str):
        return None
    s = sem_acento(nome).strip(" .,;:-/|")
    anterior = None
    while s and s != anterior:
        anterior = s
        uf = _RE_SUFIXO_UF.search(s)
        if uf and uf.group(1) in _OUTRAS_UFS:
            return None
        s = _RE_SUFIXO_SP.sub("", s).strip(" .,;:-/|(")
        s = _RE_PREFIXO.sub("", s).strip(" .,;:-/|")
    chave = _chave(s)
    if not chave:
        return None
    r = _exato(chave) or _aproximado(chave)
    return dict(r) if r else None


# --------------------------------------------------------------------------- #
# Município citado em texto livre
# --------------------------------------------------------------------------- #

_RE_PALAVRA = re.compile(r"[^\W\d_]+(?:['’´`][^\W\d_]+)?")
_MAX_PALAVRAS = 7
_LOGRADOUROS = frozenset("rua r avenida av praca travessa alameda rodovia rod estrada largo viela".split())
_ABREV_COM_PONTO = frozenset("s sto sta j pres eng".split())

# força da menção: quanto maior, mais segura como localização do imóvel
_FORTE, _MEDIA, _FRACA = 3, 2, 1

_RE_ANTES_FORTE = re.compile(
    r"\b(?:municipio(?:\s+e\s+(?:comarca|distrito))?\s+d[eoa]|cidade(?:\s+e\s+(?:comarca|municipio))?\s+d[eoa]|"
    r"comarca\s+e\s+municipio\s+d[eoa]|(?:situad|localizad)[oa]s?\s+em|zona\s+rural\s+d[eoa])\s*:?\s*"
)
_RE_ANTES_COMARCA = re.compile(r"\bcomarca\s+d[eoa]\s*:?\s*")
_SEPARADOR_SP = r"(?:\s*[-/,\u2013|]\s*|\s*\(\s*)"
_RE_DEPOIS_SP = re.compile(
    _SEPARADOR_SP + r"(?:sp\b(?!\s*-?\s*\d)|s\.p\.|estado\s+de\s+sao\s+paulo\b)"
)
_RE_DEPOIS_OUTRA_UF = re.compile(
    r"(?:\s*[/(]\s*|\s*[-\u2013,]\s*)(?:" + "|".join(sorted(_OUTRAS_UFS - {"se", "to", "am", "pa"})) + r")\b"
    r"|\s*[/(]\s*(?:se|to|am|pa)\b"
)
_RE_BAIRRO = re.compile(r"\bbairro\b[^,;.\n]{1,60},\s*")
_RE_FIM_DE_CAMPO = re.compile(r"\s*(?:$|[,.;/()|\u2013-])")
_RE_REGISTRAL = re.compile(
    r"\b(?:cartorio|registro\s+de\s+imoveis|cri|oficial|vara|foro|forum|tribunal|tabeliao|"
    r"leiloeir[oa]|escritorio|juizo)\b"
    # a menção ao cartório deixa de valer quando o texto volta a falar do imóvel
    r"(?:(?!\b(?:imovel|situad[oa]|localizad[oa]|sitio|chacara|fazenda|terreno|gleba)\b)[^;.\n]){0,50}$"
)


def _espelho(texto: str) -> str:
    """Minúsculas sem acento com o mesmo comprimento do original (posições coincidem)."""
    saida = []
    for c in texto:
        s = sem_acento(c)
        saida.append(s if len(s) == 1 else (" " if c.isspace() else c))
    return "".join(saida)


def _pode_unir(n: str, a: re.Match[str], b: re.Match[str]) -> bool:
    entre = n[a.end():b.start()]
    if re.fullmatch(r"[ \t\n'’-]+", entre):
        return True
    return a.group(0).lower() in _ABREV_COM_PONTO and re.fullmatch(r"\.\s*", entre) is not None


def _sequencias(n: str) -> list[tuple[int, int, dict]]:
    """Todos os trechos do texto que são nome (ou apelido) de município: (início, fim, registro)."""
    palavras = list(_RE_PALAVRA.finditer(n))
    saida = []
    for i, primeira in enumerate(palavras):
        for j in range(i, min(i + _MAX_PALAVRAS, len(palavras))):
            if j > i and not _pode_unir(n, palavras[j - 1], palavras[j]):
                break
            registro = _exato(_chave(n[primeira.start():palavras[j].end()]))
            if registro:
                saida.append((primeira.start(), palavras[j].end(), registro))
    return saida


def achar_em_texto(texto: Any) -> Optional[dict]:
    """Município onde está o imóvel, segundo um texto livre; só em contexto explícito de local.

    "Município de", "situado em" e semelhantes prevalecem sobre "X/SP", que prevalece sobre
    "comarca de". "X/SP" que apenas localiza cartório, vara ou leiloeiro é ignorado.
    """
    if not isinstance(texto, str) or not texto.strip():
        return None
    n = _espelho(re.sub(r"(?<=[a-zà-ÿ])(SP)\b", r"/\1", texto))  # "HortolândiaSP"
    trechos = _sequencias(n)
    if not trechos:
        return None
    fim_forte = {m.end() for m in _RE_ANTES_FORTE.finditer(n)}
    fim_comarca = {m.end() for m in _RE_ANTES_COMARCA.finditer(n)}
    fim_bairro = {m.end() for m in _RE_BAIRRO.finditer(n)}

    candidatos: list[tuple[int, int, int, dict]] = []  # (força, início, fim, registro)
    for ini, fim, registro in trechos:
        anteriores = re.findall(r"[a-z]+", n[max(0, ini - 14):ini])
        if anteriores and anteriores[-1] in _LOGRADOUROS:
            continue
        if registro["nome"] == "Registro" and re.match(r"\s+de\s+imoveis", n[fim:]):
            continue
        if _RE_DEPOIS_OUTRA_UF.match(n, fim):
            continue
        forca = 0
        if ini in fim_forte:
            forca = _FORTE
        elif ini in fim_comarca:
            forca = _FRACA
        elif _RE_DEPOIS_SP.match(n, fim):
            # a cidade do cartório, da vara ou do leiloeiro não diz onde fica o imóvel
            forca = 0 if _RE_REGISTRAL.search(n[max(0, ini - 70):ini]) else _MEDIA
        elif ini in fim_bairro and _RE_FIM_DE_CAMPO.match(n, fim):
            forca = _MEDIA
        if forca:
            candidatos.append((forca, ini, fim, registro))
    if not candidatos:
        return None
    # descarta menções contidas em outra maior ("Embu" dentro de "Embu-Guaçu")
    maximos = [
        c for c in candidatos
        if not any(d[1] <= c[1] and c[2] <= d[2] and d[2] - d[1] > c[2] - c[1] for d in candidatos)
    ]
    melhor = min(maximos, key=lambda c: (-c[0], c[1]))
    return dict(melhor[3])


_RE_LOCALIZACAO = re.compile(r"\b(?:situad|localizad)[oa]s?\b|\bmunicipio\s+d[eoa]\b")
# onde o trecho deixa de falar do lugar do imóvel: outra frase ou a parte do registro e do processo
_RE_FIM_DA_LOCALIZACAO = re.compile(
    r"[;|]|(?<!\b[a-z])(?<!\b[a-z]{2})(?<!\bestr)(?<!\bmun)(?<!\bfaz)\.\s|"
    r"\b(?:cartorio|registro\s+de\s+imoveis|cri|oficial|matriculas?|comarca|vara|foro|forum|processo|proc|"
    r"confront\w*|divis\w*|leiloeir[oa])\b"
)
_ALCANCE_DA_LOCALIZACAO = 200


def da_localizacao(texto: Any) -> Optional[dict]:
    """Município que o texto liga à localização do imóvel, ou ``None`` se não disser ou se disser dois.

    Só valem "situado em", "localizado em" e "no município de", com a cidade logo depois da preposição ou
    seguida de "/SP". A cidade do cartório, da comarca, da vara e do leiloeiro não conta.
    """
    if not isinstance(texto, str) or not texto.strip():
        return None
    n = _espelho(re.sub(r"(?<=[a-zà-ÿ])(SP)\b", r"/\1", texto))
    trechos = _sequencias(n)
    trechos = [t for t in trechos  # "Embu" dentro de "Embu-Guaçu" não conta
               if not any(o[0] <= t[0] and t[1] <= o[1] and o[1] - o[0] > t[1] - t[0] for o in trechos)]
    diretos = {m.end() for m in _RE_ANTES_FORTE.finditer(n)}
    achados: dict[int, dict] = {}
    for m in _RE_LOCALIZACAO.finditer(n):
        if m.group(0).startswith("municipio") and _RE_REGISTRAL.search(n[max(0, m.start() - 70):m.start()]):
            continue
        corte = _RE_FIM_DA_LOCALIZACAO.search(n, m.end(), m.end() + _ALCANCE_DA_LOCALIZACAO)
        limite = corte.start() if corte else min(len(n), m.end() + _ALCANCE_DA_LOCALIZACAO)
        for ini, fim, registro in trechos:
            if not (m.end() <= ini and fim <= limite) or _RE_DEPOIS_OUTRA_UF.match(n, fim):
                continue
            anteriores = re.findall(r"[a-z]+", n[max(0, ini - 14):ini])
            if anteriores and anteriores[-1] in _LOGRADOUROS:
                continue
            if ini in diretos or _RE_DEPOIS_SP.match(n, fim):
                achados[int(registro["ibge"])] = registro
    return dict(next(iter(achados.values()))) if len(achados) == 1 else None


def distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância em linha reta entre dois pontos (fórmula de haversine)."""
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = f2 - f1, math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * RAIO_TERRA_KM * math.asin(min(1.0, math.sqrt(a)))
