"""Decide se um anúncio é de imóvel rural e de que tipo.

São somados indícios rurais e urbanos do título, da descrição, da categoria da fonte e da área.
Antes disso são apagadas as palavras que só parecem rurais: nomes de bairro e de rua
("Chácara Klabin", "Rua Fazenda Velha"), a Fazenda Pública e o "sítio eletrônico" dos editais.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .texto import limpar, parse_area, sem_acento


@dataclass
class Classificacao:
    tipo: Optional[str]                  # um de modelo.TIPOS; None = claramente não é rural
    confianca: float                     # quão seguro é que se trata de imóvel rural (0 a 1)
    motivos: list[str] = field(default_factory=list)


def e_rural(c: Classificacao) -> bool:
    return c.tipo is not None and c.tipo != "terreno" and c.confianca >= 0.5


_ABREVIACOES = (
    (r"\bfaz\.\s*", "fazenda "),
    (r"\bsit\.\s*", "sitio "),
    (r"\b(?:chac|chc)\.\s*", "chacara "),
    (r"\bapto?\b\.?\s*", "apartamento "),
    (r"\bjd\b\.?\s*", "jardim "),
    (r"\bpq\b\.?\s*", "parque "),
    (r"\bimov\.\s*", "imovel "),
    (r"\br\.\s+(?=[a-z])", "rua "),
    (r"\bav\b\.?\s*", "avenida "),
)

# Sentidos que não têm relação com imóvel rural: são apagados sempre.
_FALSOS_AMIGOS = re.compile(
    r"\bfazendas?\s+(?:publicas?|nacional|estadual|municipal|do\s+estado|do\s+municipio|da\s+uniao)\b"
    r"|\b(?:vara|secretaria|ministerio|juizado)s?\s+(?:\w+\s+){0,2}?da\s+fazenda\b"
    r"|\bsitio\s+(?:eletronico|virtual|oficial|(?:n|d)a\s+(?:internet|rede)|d[oa]\s+(?:leiloeir[oa]|tribunal|gestora?)|www|http)"
    r"|\bno\s+sitio\s*:?\s*(?=www|http)"
    r"|\bestancia\s+(?:turistica|balnearia|hidromineral|climatica)\b"
    r"|\bgranja\s+(?:viana|julieta)\b"
)

_PALAVRA_RURAL = r"(?:chacaras?|sitios?|fazendas?|fazendinha|haras|estancias?|ranchos?|granjas?|eucaliptos?|curral|pomar)"
# palavra rural usada como nome de bairro, rua ou loteamento
_TOPONIMO = re.compile(
    r"\b(bairro|vila|jardim|parque|residencial|loteamento|condominio|rua|avenida|alameda|travessa|praca|"
    r"estrada|rodovia|edificio|distrito)"
    r"(\s+(?:(?:d[aeo]s?|municipal|vicinal|residencial)\s+)*)" + _PALAVRA_RURAL + r"\b"
)
_LUGAR = re.compile(rf"\b((?:lugar|loteamento|bairro)\s+denominad[oa])\s+{_PALAVRA_RURAL}\b")
# No endereço informado pela fonte, "Chácara X" ou "Sítio Y" é nome de lugar.
_RE_ENDERECO = re.compile(r"\bendereco:.*?(?=\barea\s+(?:do|construida)|\bmodalidade|\baceita\b|$)")
_RE_USO_URBANO = re.compile(r"\b(?:clube|estadio|quadras?\s+society|incorporacao\s+imobiliaria)\b")
_LOTEAMENTO_DE_CHACARAS = re.compile(
    r"\b(?:condominio|loteamento)\s+(?:(?:de|das)\s+)?(?:chacaras|sitios)\b|\bchacaras?\s+de\s+recreio\b"
)
# bairros urbanos conhecidos, apagados quando o anúncio é de imóvel urbano
_BAIRROS_CONHECIDOS = re.compile(
    r"\bchacaras?\s+(?:santo\s+antonio|klabin|flora|inglesa|belenzinho|urbana)\b|\bsitio\s+cercado\b|"
    r"\bfazenda\s+(?:rio\s+grande|morumbi)\b"
)

_URBANO_ABSOLUTO = (
    r"apartamentos?|flat|kitnet|quitinete|^cobertura|cobertura\s+duplex|salas?\s+comercia(?:l|is)|"
    r"conjunto\s+comercial|salas?(?=\s+(?:n\W|\d))|^salas?|lojas?|ponto\s+comercial|"
    r"vagas?\s+de\s+garagem|^vagas?|box\s+de\s+garagem|jazigo"
)
_URBANO_CONSTRUCAO = (
    r"casas?(?!\s+(?:sede|de\s+caseiro|do\s+caseiro))|sobrado|predio|edificio|galpao|galpoes|barracao|"
    r"imovel\s+(?:urbano|residencial|comercial|industrial)|(?:terreno|lote|area)\s+(?:urban[oa]|industrial|comercial)|"
    r"area\s+(?:logistica|institucional)|logistica"
)
_RE_OBJETO_URBANO = re.compile(rf"\b(?:(?P<abs>{_URBANO_ABSOLUTO})|(?P<con>{_URBANO_CONSTRUCAO}))\b")

# tipo -> palavras que o indicam (estância e granja contam como sítio; rancho como chácara)
_TIPOS_POR_PALAVRA = (
    ("fazenda", r"fazendas?"),
    ("haras", r"haras"),
    ("sitio", r"sitios?|estancias?|granjas?"),
    ("chacara", r"chacaras?|ranchos?"),
)
_RE_TIPO = re.compile("|".join(rf"\b(?P<{t}>{p})\b" for t, p in _TIPOS_POR_PALAVRA))
# "situado na Fazenda X", "destacado do Sítio Y": referência de lugar, não o que está à venda
_RE_REFERENCIA = re.compile(
    r"(?:\b(?:na|no|nas|nos)|\b(?:destacad|desmembrad)[oa]s?\s+d[aeo]s?|\bbairro(?:\s+d[aeo]s?)?|"
    r"\bconfront\w+(?:\s+com)?(?:\s+[ao])?|\bdivisa\s+com(?:\s+[ao])?)\s+$"
)

_RE_FRASE_RURAL = re.compile(
    r"\b(?:(?:imovel|imoveis|propriedade|area|terreno|lote|gleba|predio)\s+rura(?:l|is)|"
    r"(?:zona|bairro)\s+rural|terra\s+nua)\b"
)
_RE_TERRAS = re.compile(r"\b(?:gleba|area|parte)s?\s+de\s+terras?\b")
_RE_CADASTRO = re.compile(r"\b(?:incra|ccir|itr|nirf|cadastro\s+ambiental\s+rural)\b|\bsp-\d{7}-[0-9a-f.]{32}")
_RE_MEDIDA_RURAL = re.compile(r"\b(?:hectares?|alqueires?)\b")
_RE_AGRO = re.compile(
    r"\b(pasto|pastage[mn]s?|lavouras?|cafezal|canavial|cana-de-acucar|eucaliptos?|curral|currais|"
    r"casa\s+sede|casa\s+de\s+caseiro|pomar|nascentes?|acudes?|plantio|mata\s+nativa|reserva\s+legal|"
    r"mangueirao|tulha|terreirao|baias|piquetes)\b"
)
_RE_ESTRADA = re.compile(r"\b(?:estrada\s+(?:municipal|vicinal|rural|de\s+terra)|estr\.\s*mun|km\s*\d+|quilometro\s+\d+)")
_RE_URBANO_EXPLICITO = re.compile(
    r"\b(?:(?:terreno|lote|imovel|predio|area)\s+urban[oa]|(?:zona|perimetro)\s+urban[oa]|conjunto\s+habitacional)\b"
)
_RE_QUADRA_LOTE = re.compile(r"\bquadra\b.{0,60}\blote\b|\blote\b.{0,60}\bquadra\b")
_RE_BAIRRO_URBANO = re.compile(r"\b(?:jardim|vila|parque|residencial|cohab|condominio\s+edificio)\s+\w+")
_RE_IPTU = re.compile(r"\biptu\b")

_RE_OBJETO_TERRENO = re.compile(r"^.{0,40}?\b(?:terrenos?|lotes?)\b")
_RE_LOTE_DE_CIDADE = re.compile(
    r"\b(?:quadra|loteamento|nesta\s+cidade|frente\s+para\s+a\s+(?:rua|avenida|av))\b"
)
_CATEGORIA_RURAL = re.compile(r"rura|fazenda|sitio|chacara|haras|gleba|agro")
_CATEGORIA_URBANA = re.compile(r"apartamento|casa|comercia|loja|sala|vaga|garagem|galpa|industri|predio|residencia|urban")


# Endereço ou bairro com cara de loteamento urbano: o lote pode ser rural só no nome da categoria.
CONFIANCA_EM_LOTEAMENTO = 0.55
_RE_NOME_DE_RUA = re.compile(
    r"\b(?:rua|avenida|estrada|rodovia|alameda|travessa|praca|viela|largo)\s+(?:d[aeo]s?\s+)?"
    r"(?:residencial|loteamento|jardim|vila)\b"
)
_RE_LUGAR_URBANO = re.compile(
    r"\b(?:quadra|qd)\b.{0,30}\b(?:lote|lt)\b|\b(?:lote|lt)\b.{0,30}\b(?:quadra|qd)\b|\bloteamento\b|"
    r"\bresidencial\b|\b(?:conjunto|conj\.?|cj\.?)\s+hab(?:itacional|\b)|\bdistrito\s+industrial\b|"
    r"\b(?:jardim|vila|vl\.?)\s+[a-z]"
)
_RE_LOTEAMENTO_NO_TEXTO = re.compile(
    r"\bloteamento\b|\bquadra\b.{0,30}\blote\b|\blote\b.{0,30}\bquadra\b"
)
# o próprio anúncio diz que é rural ("chácara urbana" não diz)
_RE_DIZ_RURAL = re.compile(
    r"\b(?:zona|imovel|imoveis|propriedade|bairro|gleba|terreno|lote)\s+rura(?:l|is)\b|"
    r"\b(?:sitios?|chacaras?|fazendas?|haras)\b(?!\s+urban[oa])|\bestrada\s+(?:municipal|vicinal|rural)\b"
)
_RE_ENDERECO_RURAL = re.compile(r"\b(?:zona|area|bairro)\s+rural\b|\bestrada\s+(?:municipal|vicinal|rural)\b")


_ACENTOS = {
    "area": "área", "logistica": "logística", "imovel": "imóvel", "predio": "prédio", "edificio": "edifício",
    "galpao": "galpão", "galpoes": "galpões", "barracao": "barracão",
}


def _com_acentos(trecho: str) -> str:
    return " ".join(_ACENTOS.get(p, p) for p in trecho.split())


def _normalizar(texto: Any) -> str:
    n = sem_acento(limpar(texto))
    for padrao, troca in _ABREVIACOES:
        n = re.sub(padrao, troca, n)
    return _FALSOS_AMIGOS.sub(" ", n)


def _sem_toponimos(n: str) -> str:
    return _TOPONIMO.sub(r"\1\2toponimo", n)


def _tipos_citados(n: str) -> tuple[list[str], list[str]]:
    """(tipos do que está à venda, tipos citados só como referência de lugar)."""
    diretos: list[str] = []
    referencias: list[str] = []
    for m in _RE_TIPO.finditer(n):
        destino = referencias if _RE_REFERENCIA.search(n[max(0, m.start() - 30):m.start()]) else diretos
        destino.append(m.lastgroup or "")
    return diretos, referencias


def _prioritario(tipos: list[str]) -> Optional[str]:
    return next((t for t, _ in _TIPOS_POR_PALAVRA if t in tipos), None)


def _primeiro_objeto_urbano(n: str) -> Optional[tuple[str, str]]:
    """Se o texto apresenta primeiro um imóvel urbano: ("abs" ou "con", palavra)."""
    u = _RE_OBJETO_URBANO.search(n)
    if not u:
        return None
    rurais = [m.start() for r in (_RE_TIPO, _RE_FRASE_RURAL, _RE_TERRAS) if (m := r.search(n))]
    if rurais and min(rurais) <= u.start():
        return None
    return ("abs" if u.group("abs") else "con", u.group(0))


def _lugar_urbano(titulo: str, descricao: str, bairro: Optional[str], endereco: Optional[str]) -> bool:
    """O endereço ou o bairro é de loteamento urbano, e o texto do anúncio não diz que o imóvel é rural.

    Sem endereço nem bairro, vale o loteamento citado no próprio texto.
    """
    texto = f"{_normalizar(titulo)} . {_normalizar(descricao)}"
    campos = [c for c in (_normalizar(bairro), _normalizar(endereco)) if c]
    for campo in campos:  # as listas repetem o bairro e a rua na descrição: não são o que o anúncio afirma
        texto = texto.replace(campo.strip(" .,"), " ")
    if _RE_DIZ_RURAL.search(_sem_toponimos(texto)):
        return False
    if not campos:
        return bool(_RE_LOTEAMENTO_NO_TEXTO.search(texto))
    lugar = " , ".join(campos)
    return bool(not _RE_ENDERECO_RURAL.search(lugar)
                and _RE_LUGAR_URBANO.search(_RE_NOME_DE_RUA.sub(" ", lugar)))


def classificar(
    titulo: str,
    descricao: str = "",
    categoria_fonte: Optional[str] = None,
    area_ha: Optional[float] = None,
    *,
    bairro: Optional[str] = None,
    endereco: Optional[str] = None,
) -> Classificacao:
    """Tipo do imóvel e confiança de que é rural; loteamento urbano no endereço baixa a confiança."""
    resultado = _pelo_texto(titulo, descricao, categoria_fonte, area_ha)
    if (resultado.tipo is not None and resultado.confianca > CONFIANCA_EM_LOTEAMENTO
            and _lugar_urbano(titulo, descricao, bairro, endereco)):
        resultado.confianca = CONFIANCA_EM_LOTEAMENTO
        resultado.motivos.append("endereço ou bairro de loteamento urbano")
    return resultado


def _pelo_texto(titulo: str, descricao: str, categoria_fonte: Optional[str],
                area_ha: Optional[float]) -> Classificacao:
    t_bruto, d_bruto = _normalizar(titulo), _normalizar(descricao)
    categoria = sem_acento(categoria_fonte or "")
    # "Gleba Urbana" não é categoria rural, apesar da palavra "gleba".
    categoria_urbanizada = bool(re.search(r"\burban[ao]", categoria))
    cat_rural = not categoria_urbanizada and bool(_CATEGORIA_RURAL.search(categoria))
    cat_terreno = bool(re.search(r"\bterrenos?\b|\blotes?\b", categoria))
    cat_urbana = not cat_rural and bool(_CATEGORIA_URBANA.search(categoria))

    loteamento_chacaras = bool(_LOTEAMENTO_DE_CHACARAS.search(f"{t_bruto} . {d_bruto}"))
    t, d = _sem_toponimos(t_bruto), _sem_toponimos(d_bruto)
    if cat_urbana or _RE_OBJETO_URBANO.search(t) or _RE_OBJETO_URBANO.search(d[:200]):
        t, d = _BAIRROS_CONHECIDOS.sub("toponimo", t), _BAIRROS_CONHECIDOS.sub("toponimo", d)
    if _RE_OBJETO_TERRENO.search(t):
        # num anúncio de terreno, "lugar denominado Chácara X" é nome de lugar
        t, d = _LUGAR.sub(r"\1 toponimo", t), _LUGAR.sub(r"\1 toponimo", d)
        t = re.sub(r"\bchacaras\b|\bestancia\s+(?=[a-z])", "toponimo ", t)  # nomes de loteamento
    if cat_terreno or categoria_urbanizada:
        d = _RE_ENDERECO.sub(lambda m: re.sub(_PALAVRA_RURAL, "toponimo", m.group(0)), d)
    tudo = f"{t} . {d}"

    # O que está à venda: o título manda; se ele não disser, o começo da descrição.
    objeto = _primeiro_objeto_urbano(t)
    if objeto is None and not (_RE_TIPO.search(t) or _RE_FRASE_RURAL.search(t) or _RE_TERRAS.search(t)):
        objeto = _primeiro_objeto_urbano(d[:200])
    if objeto and objeto[0] == "abs":
        return Classificacao(None, 0.02, [f"o anúncio é de imóvel urbano ({_com_acentos(objeto[1])})"])

    lida = parse_area(limpar(titulo)) or parse_area(limpar(descricao))
    area = area_ha if area_ha is not None else (lida.ha if lida else None)

    if categoria_urbanizada:  # no máximo um terreno com indício fraco
        if area is not None and area >= 0.5:
            return Classificacao("terreno", 0.4, [f"a fonte classifica como '{categoria_fonte}'"])
        return Classificacao(None, 0.1, [f"a fonte classifica como '{categoria_fonte}'"])

    rural = urbano = 0.0
    forte = False  # há indício que não depende só de um nome
    motivos: list[str] = []

    def soma_rural(pontos: float, motivo: str) -> None:
        nonlocal rural
        rural += pontos
        motivos.append(motivo)

    def soma_urbano(pontos: float, motivo: str) -> None:
        nonlocal urbano
        urbano += pontos
        motivos.append(motivo)

    diretos_t, ref_t = _tipos_citados(t)
    diretos_d, ref_d = _tipos_citados(d)
    if diretos_t:
        soma_rural(3.0, "tipo rural no título")
    elif diretos_d:
        soma_rural(1.5, "tipo rural na descrição")
    elif ref_t or ref_d:
        soma_rural(1.0, "menção a fazenda ou sítio como referência de local")

    if _RE_FRASE_RURAL.search(t):
        soma_rural(3.0, "o título declara imóvel ou zona rural")
        forte = True
    elif _RE_FRASE_RURAL.search(d):
        soma_rural(2.0, "a descrição declara imóvel ou zona rural")
        forte = True
    if _RE_TERRAS.search(tudo):
        soma_rural(1.0, "gleba ou área de terras")
    if (lida and lida.unidade.startswith(("ha", "alq"))) or _RE_MEDIDA_RURAL.search(tudo):
        soma_rural(2.0, "área em hectares ou alqueires")
        forte = True
    if _RE_CADASTRO.search(tudo):
        soma_rural(2.0, "cadastro rural (INCRA, CCIR, ITR ou CAR)")
        forte = True
    agro = {m.group(1) for m in _RE_AGRO.finditer(tudo)}
    if agro:
        soma_rural(min(len(agro), 3) * 0.8, "benfeitorias ou uso agropecuário: " + ", ".join(sorted(agro)[:4]))
        forte = forte or len(agro) >= 2
    estrada = bool(_RE_ESTRADA.search(tudo))
    if estrada:
        soma_rural(0.8, "acesso por estrada municipal, vicinal ou quilômetro de rodovia")
    if cat_rural:
        soma_rural(3.0, f"a fonte classifica como '{categoria_fonte}'")
        forte = True

    if objeto:
        soma_urbano(3.0, f"o anúncio apresenta {_com_acentos(objeto[1])}")
    if _RE_URBANO_EXPLICITO.search(t):
        soma_urbano(3.0, "o título declara imóvel ou zona urbana")
    elif _RE_URBANO_EXPLICITO.search(d):
        soma_urbano(2.0, "a descrição declara imóvel ou zona urbana")
    quadra = bool(_RE_QUADRA_LOTE.search(tudo))
    if quadra:
        soma_urbano(1.0, "quadra e lote de loteamento")
    # os nomes de bairro são procurados no texto ainda com os topônimos
    if _RE_BAIRRO_URBANO.search(f"{t_bruto} . {d_bruto}"):
        soma_urbano(1.0, "bairro com feição urbana (jardim, vila, parque, residencial)")
    if _RE_IPTU.search(tudo):
        soma_urbano(1.0, "menção a IPTU")
    if cat_urbana:
        soma_urbano(3.5, f"a fonte classifica como '{categoria_fonte}'")

    sem_marca_urbana = urbano == 0
    forte_alem_da_area = forte
    if area is not None:
        if area >= 2:
            soma_rural(2.0, "área de 2 ha ou mais")
            forte = True
        elif area >= 0.5:
            soma_rural(1.0, "área entre 0,5 e 2 ha")
            forte = forte or sem_marca_urbana
        elif area < 0.05:
            soma_urbano(1.5, "área menor que 500 m²")

    confianca = round(min(0.98, max(0.05, 0.5 + 0.1 * (rural - urbano))), 2)
    tipo = _prioritario(diretos_t) or _prioritario(diretos_d)

    # Lote de loteamento: "Fazenda" ou "Chácara" na descrição é só o nome do lugar.
    e_lote = (
        objeto is None and not diretos_t and not cat_rural and not _RE_FRASE_RURAL.search(t)
        and bool(_RE_OBJETO_TERRENO.search(t) or _RE_OBJETO_TERRENO.search(d[:80]))
    )
    if e_lote and (area is None or area < 0.2) and (
        _RE_LOTE_DE_CIDADE.search(tudo) or _RE_BAIRRO_URBANO.search(d_bruto)
    ):
        if loteamento_chacaras or estrada or _RE_FRASE_RURAL.search(tudo):
            return Classificacao("terreno", 0.4, motivos + ["lote de loteamento com indício rural fraco"])
        return Classificacao(None, min(confianca, 0.3), motivos + ["lote de loteamento urbano"])
    if e_lote and quadra and not forte_alem_da_area:
        return Classificacao("terreno", 0.4, motivos + ["lote em quadra de loteamento"])

    logistica = objeto is not None and ("logistica" in objeto[1] or "industrial" in objeto[1])
    if logistica and not (diretos_t or diretos_d or _RE_FRASE_RURAL.search(tudo)):
        return Classificacao(None, min(confianca, 0.3), motivos)  # hectares não bastam para área industrial
    if objeto:  # casa, prédio, galpão: só é rural com indício concreto
        if not forte or urbano >= rural:
            return Classificacao(None, min(confianca, 0.3), motivos)
    elif urbano >= rural + (2.0 if diretos_t else 0.5) or (not diretos_t and cat_urbana and not forte):
        return Classificacao(None, min(confianca, 0.3), motivos)

    if tipo:
        return Classificacao(tipo, max(confianca, 0.3), motivos)

    generico_rural = bool(_RE_FRASE_RURAL.search(tudo) or _RE_TERRAS.search(tudo))
    apoio = forte or generico_rural or cat_rural or (estrada and (area is None or area >= 0.1))
    so_area = not (forte_alem_da_area or generico_rural or cat_rural or estrada)
    if so_area and not sem_marca_urbana:  # terreno grande em bairro urbano: tamanho não basta
        if area is not None and area >= 2:
            return Classificacao("terreno", 0.4, motivos)
        apoio = False
    # Só o tamanho não faz de um terreno (ou de um clube, estádio...) um imóvel rural.
    if so_area and area is not None and area >= 0.5 and (cat_terreno or _RE_USO_URBANO.search(t)):
        return Classificacao("terreno", 0.4, motivos + ["terreno sem outro indício rural além da área"])
    if apoio and rural > urbano:
        tipo = _prioritario(ref_t + ref_d) if not (generico_rural or re.search(r"\b(?:gleba|terreno|area)\b", t)) else None
        if tipo is None:
            tipo = "gleba" if re.search(r"\bgleba\b", t) or (
                re.search(r"\bgleba\b", d) and not re.search(r"\b(?:imovel|propriedade)\s+rural\b", t)
            ) else "area_rural"
        return Classificacao(tipo, max(confianca, 0.55), motivos)

    if (ref_t or ref_d) and sem_marca_urbana and re.search(r"\b(?:terreno|lote|gleba|area|imovel)\b", tudo):
        return Classificacao("terreno", 0.4, motivos)
    fraco = estrada or bool(agro) or loteamento_chacaras or (area is not None and area >= 0.1 and sem_marca_urbana) \
        or bool(re.search(r"\brural\b", tudo))
    if fraco and re.search(r"\b(?:terrenos?|lotes?|area|gleba|imovel|chacaras)\b", f"{t_bruto} . {d_bruto}"):
        if loteamento_chacaras:
            motivos.append("lote em loteamento ou condomínio de chácaras")
        return Classificacao("terreno", 0.4, motivos or ["terreno com indício rural fraco (área ou menção a rural)"])
    return Classificacao(None, min(confianca, 0.3), motivos or ["sem indício de imóvel rural"])
