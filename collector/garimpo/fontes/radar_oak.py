"""Radar de leilões Oak, conjunto de dados aberto publicado por terceiros no GitHub.

Origem: repositório ``Oak-Accountant/leiloes-radar-site`` (sem licença declarada). Os dados
vêm embutidos no ``index.html``, numa linha ``const D = {...};``, com cada imóvel escrito
como uma lista posicional de 29 colunas; os nomes das colunas estão no ``const C`` que vem
logo depois. Dinheiro em centavos, área em m² (texto), datas ISO locais sem fuso.

O adaptador aproveita só os anúncios de SP com indício rural, mantém em ``url`` o endereço do
anúncio original no site do leiloeiro e ignora as linhas da Caixa, que aqui vêm sem data e
são cobertas pelo adaptador próprio da Caixa. Se o mapa de colunas mudar, a coleta falha com
erro explícito em vez de adivinhar.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any, Callable, Iterator, Optional
from urllib.parse import urlsplit

from ..modelo import Documento, Imovel, Praca, agora, fazer_id, iso
from ..rede import Cliente
from ..texto import limpar, parse_area, parse_data_hora, sem_acento
from .base import Fonte, registrar

URL_RADAR = "https://raw.githubusercontent.com/Oak-Accountant/leiloes-radar-site/main/index.html"

IDADE_AVISO_DIAS = 10
IDADE_RECUSA_DIAS = 30          # a coleta do radar é irregular, com intervalos de até 17 dias
AREA_GRANDE_HA = 0.5            # área de terra a partir da qual o anúncio entra na triagem
AREA_RURAL_MINIMA_M2 = 1_000.0  # abaixo disso, área de imóvel rural na coluna é erro de leitura

COLUNAS = frozenset((
    "fonte", "url", "titulo", "tipo", "modalidade", "uf", "cidade", "bairro", "endereco", "area",
    "quartos", "aval", "lance1", "lance2", "minimo", "desc", "data1", "data2", "fgts", "fin",
    "ocupado", "edital", "comitente", "visto", "parc", "nparc", "entrada", "cat", "mun",
))

# código: (nome do site, domínio próprio do leiloeiro; None quando é portal de vários)
_SITES = {
    "zuk": ("Portal Zuk", "portalzuk.com.br"),
    "mega": ("Mega Leilões", "megaleiloes.com.br"),
    "lj": ("Leilões Judiciais", None),
    "lance": ("Grupo Lance", "grupolance.com.br"),
    "frazao": ("Frazão Leilões", "frazaoleiloes.com.br"),
    "biasi": ("Biasi Leilões", "biasileiloes.com.br"),
}
_CATEGORIAS = {"judicial": "judicial", "extrajudicial": "extrajudicial", "direta": "venda_direta"}
_TIPOS_FORA = frozenset({"apartamento", "vaga de garagem"})

_RE_INICIO_D = re.compile(r"^[ \t]*const D = (?=\{)", re.MULTILINE)
_RE_TOKEN_JSON = re.compile(r'"(?:[^"\\\n]|\\.)*"|[{}"]')
_RE_MAPA_COLUNAS = re.compile(r'^[ \t]*const C = \[((?:\s*"[a-z0-9_]+"\s*,?)+)\s*\];', re.MULTILINE)
_RE_AREA = re.compile(r"\d+(?:\.\d+)?")
_RE_PALAVRA_RURAL = re.compile(
    r"\b(?:sitios?|chacaras?|fazendas?|glebas?|haras|estancias?|ranchos?|granjas?|rural|rurais|"
    r"hectares?|alqueires?)\b"
)
_RE_LOCAL_RURAL = re.compile(r"\b(?:zona|area|bairro) rural\b")


class ErroRadarOak(ValueError):
    """O conteúdo publicado não pode ser aceito (formato mudou ou dados velhos)."""


# --------------------------------------------------------------------------- #
# Extração
# --------------------------------------------------------------------------- #

def _fim_do_objeto(html: str, inicio: int) -> int:
    """Posição seguinte à chave que fecha o objeto iniciado em ``inicio``."""
    nivel = 0
    for m in _RE_TOKEN_JSON.finditer(html, inicio):
        token = m.group()
        if token == "{":
            nivel += 1
        elif token == "}":
            nivel -= 1
            if nivel == 0:
                return m.end()
        elif token == '"':  # aspas sem par: texto interrompido
            break
    raise ErroRadarOak("o objeto 'const D' está incompleto (arquivo truncado?)")


def extrair_dados(html: str) -> tuple[list[str], dict]:
    """``(nomes das colunas, objeto D)``, ou :class:`ErroRadarOak` se o formato mudou."""
    inicio = _RE_INICIO_D.search(html)
    if not inicio:
        raise ErroRadarOak("linha 'const D = {' não encontrada: o formato da página mudou")
    fim = _fim_do_objeto(html, inicio.end())
    try:
        dados = json.loads(html[inicio.end():fim])
    except ValueError as erro:
        raise ErroRadarOak(f"o objeto 'const D' não é JSON válido: {erro}") from erro

    mapa = _RE_MAPA_COLUNAS.search(html, fim)
    if not mapa:
        raise ErroRadarOak("mapa de colunas 'const C = [...]' não encontrado após os dados")
    colunas = re.findall(r'"([a-z0-9_]+)"', mapa.group(1))
    faltam, novas = sorted(COLUNAS - set(colunas)), sorted(set(colunas) - COLUNAS)
    if faltam or novas or len(colunas) != len(COLUNAS):
        raise ErroRadarOak(
            f"mapa de colunas mudou (faltam: {', '.join(faltam) or 'nenhuma'}; "
            f"desconhecidas: {', '.join(novas) or 'nenhuma'}; total: {len(colunas)})")
    if not isinstance(dados.get("imoveis"), list):
        raise ErroRadarOak("a chave 'imoveis' não é uma lista")
    return colunas, dados


def _data_dos_dados(dados: dict, colunas: list[str]) -> datetime:
    """``gerado_em``; na falta dele, o ``visto`` mais recente."""
    data = parse_data_hora(dados.get("gerado_em"))
    if data:
        return data
    posicao = colunas.index("visto")
    vistos = [parse_data_hora(linha[posicao]) for linha in dados["imoveis"]
              if isinstance(linha, list) and len(linha) == len(colunas)
              and isinstance(linha[posicao], str)]
    recentes = [v for v in vistos if v]
    if not recentes:
        raise ErroRadarOak("sem 'gerado_em' nem 'visto': não dá para saber a idade dos dados")
    return max(recentes)


# --------------------------------------------------------------------------- #
# Campos
# --------------------------------------------------------------------------- #

def _reais(valor: Any) -> Optional[float]:
    """Centavos (inteiro) para reais. Outro formato é defeito do registro."""
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise ValueError(f"valor em centavos inválido: {valor!r}")
    return valor / 100 if valor else None


def _data(valor: Any) -> Optional[str]:
    return iso(parse_data_hora(valor)) if isinstance(valor, str) else None


def _sim_nao(valor: Any) -> Optional[bool]:
    return {1: True, 0: False}.get(valor) if isinstance(valor, int) else None


def _texto(valor: Any) -> Optional[str]:
    return (limpar(valor, 300) or None) if isinstance(valor, str) else None


def _area(linha: dict) -> tuple[Optional[float], Optional[str]]:
    """``(hectares, texto)``. O título manda: a coluna às vezes erra o separador de milhar."""
    lida = parse_area(_texto(linha["titulo"]))
    if lida:
        return lida.ha, lida.texto
    bruta = linha["area"]
    if not isinstance(bruta, str) or not _RE_AREA.fullmatch(bruta):
        return None, None
    m2 = float(bruta)
    tipo = sem_acento(linha["tipo"])
    # Em casa, galpão etc. a coluna pode ser a área construída: só vale se for muito grande.
    plausivel = (m2 >= AREA_GRANDE_HA * 10_000
                 or (tipo == "rural" and m2 >= AREA_RURAL_MINIMA_M2)
                 or (tipo == "terreno" and m2 > 0))
    if not plausivel:
        return None, None
    return round(m2 / 10_000, 4), f"{m2:,.0f} m²".replace(",", ".")


def candidato_rural(linha: dict) -> bool:
    """Triagem larga; a classificação definitiva é do enriquecimento."""
    tipo = sem_acento(linha["tipo"])
    if tipo in _TIPOS_FORA:
        return False
    if tipo == "rural" or _RE_PALAVRA_RURAL.search(sem_acento(linha["titulo"])):
        return True
    local = f"{sem_acento(linha['bairro'])} | {sem_acento(linha['endereco'])}"
    if _RE_LOCAL_RURAL.search(local):
        return True
    ha, _ = _area(linha)
    return ha is not None and ha >= AREA_GRANDE_HA


def _modalidade(linha: dict) -> str:
    if linha["cat"] in _CATEGORIAS:
        return _CATEGORIAS[linha["cat"]]
    texto = sem_acento(linha["modalidade"])
    for prefixo, modalidade in (("extrajudicial", "extrajudicial"), ("judicial", "judicial"),
                                ("venda", "venda_direta"), ("licitacao", "licitacao")):
        if texto.startswith(prefixo):
            return modalidade
    return "outro"


def _pracas(linha: dict) -> list[Praca]:
    pracas = []
    for n in (1, 2):
        data, lance = _data(linha[f"data{n}"]), _reais(linha[f"lance{n}"])
        if data or lance:
            pracas.append(Praca(n=n, data=data, lance_min=lance))
    return pracas


def _descrever(linha: dict, site: str, repetidos: int) -> str:
    partes = [f"Anúncio do site {site}, reunido por um radar de leilões de terceiros"]
    if _texto(linha["modalidade"]):
        partes.append(f"Modalidade: {_texto(linha['modalidade'])}")
    local = _texto(linha["endereco"]) or ""
    bairro = _texto(linha["bairro"])
    if bairro:
        local = f"{local}, bairro {bairro}" if local else f"bairro {bairro}"
    if local:
        partes.append(f"Endereço: {local}")
    parcelamento = _sim_nao(linha["parc"])
    if parcelamento is not None:
        frase = f"Aceita parcelamento, segundo o radar: {'Sim' if parcelamento else 'Não'}"
        if parcelamento and isinstance(linha["nparc"], int) and isinstance(linha["entrada"], int):
            frase += f" (até {linha['nparc']} parcelas, entrada de {linha['entrada']}%)"
        partes.append(frase)
    financiamento = _sim_nao(linha["fin"])
    if financiamento is not None:
        partes.append(f"Aceita financiamento, segundo o radar: {'Sim' if financiamento else 'Não'}")
    if linha["aval"] is None:
        partes.append("O radar não traz o valor de avaliação deste anúncio")
    if repetidos:
        partes.append(
            f"Há mais {repetidos} anúncio(s) com o mesmo título, valores e datas, listado(s) "
            "em outras fontes; confira se é o mesmo bem")
    partes.append("Confira valores e datas no anúncio original e no edital")
    return ". ".join(p.rstrip(". ") for p in partes) + "."


def _titulo_limpo(titulo):
    """Conserta o título de anúncios sem tipo ("em leilão - Rua X - ... - Outros Comitentes")."""
    if not titulo:
        return titulo
    titulo = re.sub(r"\s*-\s*Outros Comitentes\s*$", "", titulo)
    return "Imóvel " + titulo if titulo.startswith("em leilão") else titulo


def para_imovel(linha: dict, repetidas: tuple[str, ...] = ()) -> Imovel:
    """Converte uma linha em candidato. ``repetidas``: URLs de anúncios idênticos."""
    url = linha["url"]
    titulo = _titulo_limpo(_texto(linha["titulo"]))
    if not isinstance(url, str) or not re.match(r"https?://[^\s/]+/\S*$", url) or not titulo:
        raise ValueError("registro sem URL ou título aproveitável")

    codigo = str(linha["fonte"])
    site, dominio = _SITES.get(codigo, (codigo, None))
    anfitriao = urlsplit(url).hostname or ""
    proprio = dominio and (anfitriao == dominio or anfitriao.endswith("." + dominio))

    pracas = _pracas(linha)
    minimo = _reais(linha["minimo"])
    if not pracas and minimo:
        pracas = [Praca(n=1, data=None, lance_min=minimo)]

    docs = []
    edital = linha["edital"]
    if isinstance(edital, str) and edital.startswith(("https://", "http://")):
        temporario = "Expires=" in edital and "Signature=" in edital
        docs.append(Documento(
            tipo="edital", url=edital,
            titulo="Edital (link temporário, pode ter expirado)" if temporario else "Edital"))

    area_ha, area_texto = _area(linha)
    chave = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    return Imovel(
        id=fazer_id(RadarOak.id, f"{codigo}-{chave}"),
        fonte=RadarOak.id,
        url=url,
        titulo=titulo,
        descricao=_descrever(linha, site, len(repetidas)),
        municipio=_texto(linha["cidade"]),
        bairro=_texto(linha["bairro"]),
        endereco=_texto(linha["endereco"]),
        area_ha=area_ha,
        area_texto=area_texto,
        modalidade=_modalidade(linha),
        origem=_texto(linha["comitente"]),
        leiloeiro=site if proprio else None,
        avaliacao=_reais(linha["aval"]),
        pracas=pracas,
        lance_min=minimo,
        aceita_parcelamento=_sim_nao(linha["parc"]),
        aceita_financiamento=_sim_nao(linha["fin"]),
        ocupacao={True: "ocupado", False: "desocupado"}.get(_sim_nao(linha["ocupado"])),
        docs=docs,
        outras_fontes=[{"fonte": RadarOak.id, "url": u} for u in repetidas],
        categoria_fonte=_texto(linha["tipo"]),
    )


def _chave_repetido(linha: dict) -> str:
    """Anúncios iguais em tudo que importa (a rede de leiloeiros replica o mesmo lote)."""
    if not (linha["comitente"] and linha["aval"] and linha["data1"]):
        return str(linha["url"])  # sem base para afirmar que são iguais
    campos = ("fonte", "titulo", "cidade", "bairro", "endereco", "area", "comitente", "aval",
              "lance1", "lance2", "data1", "data2")
    return json.dumps([linha[c] for c in campos], ensure_ascii=False)


@registrar
class RadarOak(Fonte):
    id = "radar-oak"
    nome = "Radar de leilões Oak (GitHub)"
    url_base = "https://github.com/Oak-Accountant/leiloes-radar-site"
    prioridade = 85
    modalidades = ("judicial", "extrajudicial", "venda_direta")

    def __init__(self, relogio: Callable[[], datetime] = agora):
        self.relogio = relogio
        self.aviso: Optional[str] = None
        self.ignorados = 0

    def coletar(self, cliente: Cliente) -> Iterator[Imovel]:
        self.aviso, self.ignorados = None, 0
        colunas, dados = extrair_dados(cliente.get_texto(URL_RADAR, codificacao="utf-8"))

        data = _data_dos_dados(dados, colunas)
        idade = (self.relogio().date() - data.date()).days
        if idade > IDADE_RECUSA_DIAS:
            raise ErroRadarOak(
                f"dados desatualizados: gerados em {data:%d/%m/%Y}, há {idade} dias "
                f"(limite de {IDADE_RECUSA_DIAS})")
        avisos = []
        if idade > IDADE_AVISO_DIAS:
            avisos.append(f"dados gerados há {idade} dias ({data:%d/%m/%Y})")

        grupos: dict[str, list[dict]] = {}
        total_sp = 0
        for valores in dados["imoveis"]:
            if not isinstance(valores, list) or len(valores) != len(colunas):
                self.ignorados += 1
                continue
            linha = dict(zip(colunas, valores))
            if linha["uf"] != "SP" or linha["fonte"] == "caixa":
                continue
            total_sp += 1
            try:
                if candidato_rural(linha):
                    grupos.setdefault(_chave_repetido(linha), []).append(linha)
            except Exception:  # um registro estranho não derruba a fonte
                self.ignorados += 1

        produzidos = falhas = 0
        for grupo in grupos.values():
            grupo.sort(key=lambda item: str(item["url"]))
            try:
                imovel = para_imovel(grupo[0], tuple(str(o["url"]) for o in grupo[1:]))
            except Exception:
                self.ignorados += 1
                falhas += 1
                continue
            produzidos += 1
            yield imovel

        # Muitos registros ruins indicam mudança de formato, não defeitos isolados.
        if self.ignorados > max(5, int(0.05 * (total_sp + self.ignorados))) or (
                falhas > 1 and not produzidos):
            raise ErroRadarOak(f"{self.ignorados} registros fora do padrão: o formato mudou?")
        if self.ignorados:
            avisos.append(f"{self.ignorados} registro(s) descartado(s) por defeito")
        self.aviso = "; ".join(avisos) or None
