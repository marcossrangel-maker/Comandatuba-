"""Próxima praça, busca salva (filtro) e ordenações: contrato de dados, seções 1 e 2.

As regras aqui precisam dar o mesmo resultado que o app (``app/js/dominio/imovel.js`` e
``app/js/dominio/filtros.js``). Os vetores compartilhados ficam em
``collector/tests/vetores_filtros.json``.

Todas as funções trabalham sobre o imóvel na forma JSON (``dict``); um :class:`Imovel`
também é aceito e convertido com ``para_dict()``. Dado ausente ou ilegível vira ``None``:
nenhuma função aqui inventa valor. Data sem fuso é lida como horário de Brasília.

Detalhes que o contrato não fixa e que seguem o app:

- um valor de filtro com tipo errado (ex.: ``preco_max`` como texto) vale como ausente;
- termo de texto em branco é ignorado;
- o deságio em empate (x,5) arredonda para o inteiro par, como ``round()``;
- em ``dias_ate_leilao_max``, imóvel sem próxima praça com data segue
  ``incluir_incompletos``, inclusive o encerrado (que só chega a essa regra com
  ``incluir_encerrados``);
- critério de ordenação desconhecido vale como ``relevancia``;
- o prazo (``dias_ate_leilao_max``) e a ordenação por data contam pela data mais próxima entre
  a próxima praça e a de outro anúncio do mesmo imóvel, quando o registro traz
  ``data_divergente`` ainda válida: é a mesma data que as telas do app mostram.

:func:`data_divergente` não é filtro: compara as datas dos outros anúncios do mesmo imóvel com a
próxima praça (usada pelo coletor, pelo relatório e pelo widget).
"""
from __future__ import annotations

import math
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Optional, Union

from .deduplicar import nome_do_site
from .modelo import BRT, Imovel, de_iso, iso

__all__ = [
    "OCUPACOES_FILTRO",
    "CRITERIOS_ORDENACAO",
    "filtro_padrao",
    "normalizar_filtro",
    "proxima_praca",
    "lance_vigente",
    "desagio_pct",
    "preco_ha",
    "data_divergente",
    "passa",
    "ordenar",
]

OCUPACOES_FILTRO = ("qualquer", "desocupado", "nao_ocupado")

CRITERIOS_ORDENACAO = (
    "relevancia",
    "data",
    "preco_asc",
    "preco_desc",
    "preco_ha",
    "desagio",
    "novos",
    "distancia",
)

_SEGUNDOS_DIA = 86400

_CAMPOS_TEXTO = (
    "tipos",
    "modalidades",
    "mesorregioes",
    "excluir_sinais",
    "texto_inclui",
    "texto_exclui",
)
_CAMPOS_NUMERO = (
    "preco_min",
    "preco_max",
    "area_min_ha",
    "area_max_ha",
    "dist_max_km",
    "desagio_min_pct",
    "dias_ate_leilao_max",
    "nota_min",
)

ImovelOuDict = Union[Mapping[str, Any], Imovel]


def filtro_padrao() -> dict:
    """Busca sem nenhuma restrição além das regras padrão (sem terrenos, sem encerrados).

    Cada chamada devolve um dicionário novo. ``id`` e ``nome`` ficam a cargo de quem salva.
    """
    return {
        "ativo": True,
        "notificar": True,
        "tipos": [],
        "modalidades": [],
        "preco_min": None,
        "preco_max": None,
        "area_min_ha": None,
        "area_max_ha": None,
        "dist_max_km": None,
        "mesorregioes": [],
        "municipios": [],
        "desagio_min_pct": None,
        "dias_ate_leilao_max": None,
        "ocupacao": "qualquer",
        "com_construcao": None,
        "nota_min": None,
        "excluir_sinais": [],
        "texto_inclui": [],
        "texto_exclui": [],
        "incluir_incompletos": True,
        "incluir_encerrados": False,
    }


# --------------------------------------------------------------------------- #
# Leitura tolerante dos valores
# --------------------------------------------------------------------------- #


def _como_dict(imovel: ImovelOuDict) -> Mapping[str, Any]:
    if isinstance(imovel, Imovel):
        return imovel.para_dict()
    if isinstance(imovel, Mapping):
        return imovel
    raise TypeError(f"imóvel deve ser dict ou Imovel, não {type(imovel).__name__}")


def _numero(valor: Any) -> Optional[float]:
    """O próprio número, se for finito; ``None`` para qualquer outra coisa (inclusive bool)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return valor if math.isfinite(valor) else None


def _data(texto: Any) -> Optional[datetime]:
    if not isinstance(texto, str):
        return None
    try:
        return de_iso(texto.strip())
    except ValueError:
        return None


def _com_fuso(agora: datetime) -> datetime:
    return agora if agora.tzinfo else agora.replace(tzinfo=BRT)


def _sem_acento(texto: str) -> str:
    """Mesma normalização do ``semAcento`` do app (não mexe nos espaços)."""
    decomposto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in decomposto if not "\u0300" <= c <= "\u036f").lower()


def _lista_de_textos(valor: Any) -> list[str]:
    if not isinstance(valor, (list, tuple)):
        return []
    limpos = (item.strip() for item in valor if isinstance(item, str))
    return list(dict.fromkeys(item for item in limpos if item))


def _codigo_ibge(valor: Any) -> Optional[int]:
    if isinstance(valor, str):
        texto = valor.strip()
        return int(texto) if texto.isascii() and texto.isdigit() else None
    numero = _numero(valor)
    if numero is None or numero != int(numero):
        return None
    return int(numero)


def normalizar_filtro(filtro: Optional[Mapping[str, Any]]) -> dict:
    """Devolve o filtro completo e com tipos corretos, sem alterar o recebido.

    Chaves desconhecidas são descartadas e chaves ausentes recebem o padrão do contrato.
    """
    if filtro is None:
        filtro = {}
    elif not isinstance(filtro, Mapping):
        raise TypeError(f"filtro deve ser um dict, não {type(filtro).__name__}")

    f = filtro_padrao()
    f["ativo"] = filtro.get("ativo") is not False
    f["notificar"] = filtro.get("notificar") is not False
    for campo in _CAMPOS_TEXTO:
        f[campo] = _lista_de_textos(filtro.get(campo))
    for campo in _CAMPOS_NUMERO:
        f[campo] = _numero(filtro.get(campo))

    municipios = filtro.get("municipios")
    if isinstance(municipios, (list, tuple)):
        codigos = (_codigo_ibge(item) for item in municipios)
        f["municipios"] = list(dict.fromkeys(c for c in codigos if c is not None))

    ocupacao = filtro.get("ocupacao")
    f["ocupacao"] = ocupacao if ocupacao in OCUPACOES_FILTRO else "qualquer"
    construcao = filtro.get("com_construcao")
    f["com_construcao"] = construcao if isinstance(construcao, bool) else None
    f["incluir_incompletos"] = filtro.get("incluir_incompletos") is not False
    f["incluir_encerrados"] = filtro.get("incluir_encerrados") is True
    return f


# --------------------------------------------------------------------------- #
# Seção 1: próxima praça, lance vigente e derivados
# --------------------------------------------------------------------------- #


def _pracas(imovel: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    lista = imovel.get("pracas")
    if not isinstance(lista, (list, tuple)):
        return []
    return [p for p in lista if isinstance(p, Mapping)]


def _ordem_da_praca(praca: Mapping[str, Any]) -> float:
    n = _numero(praca.get("n"))
    return math.inf if n is None else n


def _proxima(imovel: Mapping[str, Any], agora: datetime) -> Optional[Mapping[str, Any]]:
    futuras: list[tuple[datetime, float, int, Mapping[str, Any]]] = []
    sem_data: list[Mapping[str, Any]] = []
    for posicao, praca in enumerate(_pracas(imovel)):
        quando = _data(praca.get("data"))
        if quando is None:
            sem_data.append(praca)
        elif quando >= agora:
            futuras.append((quando, _ordem_da_praca(praca), posicao, praca))
    if futuras:
        return min(futuras, key=lambda item: item[:3])[3]
    return min(sem_data, key=_ordem_da_praca, default=None)


def _quando_proxima(imovel: Mapping[str, Any], agora: datetime) -> Optional[datetime]:
    proxima = _proxima(imovel, agora)
    return _data(proxima.get("data")) if proxima is not None else None


def _quando_efetiva(imovel: Mapping[str, Any], agora: datetime) -> Optional[datetime]:
    """Data que vale para ordenar e para o filtro de prazo (mesma regra do ``proximaDataEfetiva`` do app).

    É a mais próxima entre a próxima praça e a de outro anúncio do mesmo imóvel, já gravada em
    ``data_divergente``. A outra data só vale se ainda não passou (sem horário, vale até o fim do
    dia) e se cai em dia de calendário anterior ao da próxima praça.
    """
    principal = _quando_proxima(imovel, agora)
    outra = imovel.get("data_divergente")
    if principal is None or not isinstance(outra, Mapping):
        return principal
    texto = outra.get("data")
    quando = _data(texto)
    if quando is None:
        return principal
    if len(texto.strip()) > 10:
        passou = quando < agora
    else:
        passou = quando.astimezone(BRT).date() < agora.astimezone(BRT).date()
    if passou or quando.astimezone(BRT).date() >= principal.astimezone(BRT).date():
        return principal
    return quando


def proxima_praca(imovel: ImovelOuDict, agora: datetime) -> Optional[dict]:
    """Próxima praça (regras 1 a 3), ou ``None``.

    1. Entre as praças com data ``>= agora``, a de menor data.
    2. Sem praça futura, a de menor ``n`` entre as praças sem data.
    3. Todas com data e todas passadas: ``None`` (leilão encerrado).

    Imóvel sem praças também devolve ``None``.
    """
    praca = _proxima(_como_dict(imovel), _com_fuso(agora))
    return dict(praca) if praca is not None else None


def lance_vigente(imovel: ImovelOuDict, agora: datetime) -> Optional[float]:
    """Lance mínimo vigente (regra 4).

    O da próxima praça; se ela não tiver valor (ou não houver próxima), o menor conhecido
    entre as praças. Só quando não há praça nenhuma vale o ``lance_min`` do imóvel.
    """
    dados = _como_dict(imovel)
    pracas = _pracas(dados)
    if not pracas:
        return _numero(dados.get("lance_min"))

    proxima = _proxima(dados, _com_fuso(agora))
    if proxima is not None:
        valor = _numero(proxima.get("lance_min"))
        if valor is not None:
            return valor
    conhecidos = (_numero(p.get("lance_min")) for p in pracas)
    return min((v for v in conhecidos if v is not None), default=None)


def desagio_pct(imovel: ImovelOuDict, agora: datetime) -> Optional[int]:
    """Deságio sobre a avaliação em pontos percentuais inteiros (regra 5).

    Negativo quando o lance está acima da avaliação.
    """
    dados = _como_dict(imovel)
    lance = lance_vigente(dados, agora)
    avaliacao = _numero(dados.get("avaliacao"))
    if lance is None or avaliacao is None or avaliacao <= 0:
        return None
    return round((1 - lance / avaliacao) * 100)


def preco_ha(imovel: ImovelOuDict, agora: datetime) -> Optional[float]:
    """Lance vigente por hectare (regra 6)."""
    dados = _como_dict(imovel)
    lance = lance_vigente(dados, agora)
    area = _numero(dados.get("area_ha"))
    if lance is None or area is None or area <= 0:
        return None
    return lance / area


def data_divergente(imovel: ImovelOuDict, agora: datetime) -> Optional[dict]:
    """Outro anúncio do mesmo imóvel com leilão antes da próxima praça do registro principal.

    Vale a data futura mais próxima em ``outras_fontes`` cujo dia de calendário (horário de
    Brasília) seja anterior ao da próxima praça. Sem próxima praça com data, não há o que comparar.
    """
    dados = _como_dict(imovel)
    agora = _com_fuso(agora)
    principal = _quando_proxima(dados, agora)
    if principal is None:
        return None
    outras = dados.get("outras_fontes")
    achados: list[tuple[datetime, str, Optional[float]]] = []
    for outra in outras if isinstance(outras, (list, tuple)) else ():
        if not isinstance(outra, Mapping):
            continue
        quando, url = _data(outra.get("proxima_data")), outra.get("url")
        if quando is None or not isinstance(url, str) or not url or quando < agora:
            continue
        if quando.astimezone(BRT).date() < principal.astimezone(BRT).date():
            achados.append((quando, url, _numero(outra.get("lance_min"))))
    if not achados:
        return None
    quando, url, lance = min(achados, key=lambda a: a[:2])
    return {"data": iso(quando), "fonte": nome_do_site(url), "url": url, "lance_min": lance}


# --------------------------------------------------------------------------- #
# Seção 2: busca salva
# --------------------------------------------------------------------------- #


def _cabe(
    valor: Optional[float],
    minimo: Optional[float],
    maximo: Optional[float],
    incompletos: bool,
) -> bool:
    """Restrição numérica com limites inclusivos; dado ausente segue ``incluir_incompletos``."""
    if minimo is None and maximo is None:
        return True
    if valor is None:
        return incompletos
    if minimo is not None and valor < minimo:
        return False
    return maximo is None or valor <= maximo


def _passa_local(dados: Mapping[str, Any], f: dict) -> bool:
    """Basta estar em um dos conjuntos preenchidos (mesorregiões ou municípios)."""
    if not f["mesorregioes"] and not f["municipios"]:
        return True
    if dados.get("mesorregiao") in f["mesorregioes"]:
        return True
    return _codigo_ibge(dados.get("ibge")) in f["municipios"]


def _passa_situacao(dados: Mapping[str, Any], agora: datetime) -> bool:
    """Aberto e com próxima praça, ou aberto e sem nenhuma praça cadastrada."""
    if (dados.get("status") or "aberto") != "aberto":
        return False
    return not _pracas(dados) or _proxima(dados, agora) is not None


def _passa_prazo(dados: Mapping[str, Any], maximo: float, incompletos: bool, agora: datetime) -> bool:
    quando = _quando_efetiva(dados, agora)
    if quando is None:
        return incompletos
    return (quando - agora).total_seconds() / _SEGUNDOS_DIA <= maximo


def _passa_ocupacao(ocupacao: Any, modo: str) -> bool:
    if modo == "desocupado":
        return ocupacao == "desocupado"
    if modo == "nao_ocupado":
        return ocupacao in (None, "", "desocupado")
    return True


def _passa_texto(dados: Mapping[str, Any], inclui: list[str], exclui: list[str]) -> bool:
    if not inclui and not exclui:
        return True
    partes = (dados.get(c) for c in ("titulo", "descricao", "municipio", "bairro"))
    palheiro = _sem_acento(" ".join(p for p in partes if isinstance(p, str) and p))
    # Termo que some na normalização (só acentos soltos) é ignorado, como o termo em branco.
    if any(termo not in palheiro for termo in map(_sem_acento, inclui) if termo):
        return False
    return not any(termo in palheiro for termo in map(_sem_acento, exclui) if termo)


def passa(imovel: ImovelOuDict, filtro: Optional[Mapping[str, Any]], agora: datetime) -> bool:
    """Diz se o imóvel atende a todas as regras da busca salva.

    ``ativo`` e ``notificar`` não são critérios: cabe a quem chama decidir quais buscas usar.
    """
    dados = _como_dict(imovel)
    f = normalizar_filtro(filtro)
    agora = _com_fuso(agora)
    incompletos = f["incluir_incompletos"]

    tipo = dados.get("tipo") or "area_rural"
    if f["tipos"]:
        if tipo not in f["tipos"]:
            return False
    elif tipo == "terreno":
        return False

    if f["modalidades"] and (dados.get("modalidade") or "outro") not in f["modalidades"]:
        return False
    if not _passa_local(dados, f):
        return False
    if not f["incluir_encerrados"] and not _passa_situacao(dados, agora):
        return False

    if f["preco_min"] is not None or f["preco_max"] is not None:
        if not _cabe(lance_vigente(dados, agora), f["preco_min"], f["preco_max"], incompletos):
            return False
    if not _cabe(_numero(dados.get("area_ha")), f["area_min_ha"], f["area_max_ha"], incompletos):
        return False
    if not _cabe(_numero(dados.get("dist_capital_km")), None, f["dist_max_km"], incompletos):
        return False
    if f["desagio_min_pct"] is not None:
        if not _cabe(desagio_pct(dados, agora), f["desagio_min_pct"], None, incompletos):
            return False
    if not _cabe(_numero(dados.get("nota")), f["nota_min"], None, incompletos):
        return False
    if f["dias_ate_leilao_max"] is not None:
        if not _passa_prazo(dados, f["dias_ate_leilao_max"], incompletos, agora):
            return False

    if not _passa_ocupacao(dados.get("ocupacao"), f["ocupacao"]):
        return False
    if f["com_construcao"] is not None:
        construida = _numero(dados.get("area_construida_m2"))
        tem = (construida is not None and construida > 0) or dados.get("tem_construcao") is True
        if tem != f["com_construcao"]:
            return False

    sinais = dados.get("sinais")
    if isinstance(sinais, (list, tuple)) and any(s in f["excluir_sinais"] for s in sinais):
        return False

    return _passa_texto(dados, f["texto_inclui"], f["texto_exclui"])


# --------------------------------------------------------------------------- #
# Ordenações
# --------------------------------------------------------------------------- #


def _instante(quando: Optional[datetime]) -> Optional[float]:
    return quando.timestamp() if quando is not None else None


def _chave(valor: Optional[float], decrescente: bool = False) -> tuple[bool, float]:
    """Ausentes vão para o fim nos dois sentidos."""
    if valor is None:
        return (True, 0)
    return (False, -valor if decrescente else valor)


def _chaves(dados: Mapping[str, Any], criterio: str, agora: datetime) -> tuple:
    if criterio == "data":
        return (_chave(_instante(_quando_efetiva(dados, agora))),)
    if criterio in ("preco_asc", "preco_desc"):
        return (_chave(lance_vigente(dados, agora), criterio == "preco_desc"),)
    if criterio == "preco_ha":
        return (_chave(preco_ha(dados, agora)),)
    if criterio == "desagio":
        return (_chave(desagio_pct(dados, agora), True),)
    if criterio == "novos":
        return (_chave(_instante(_data(dados.get("primeira_vez"))), True),)
    if criterio == "distancia":
        return (_chave(_numero(dados.get("dist_capital_km"))),)
    return (
        _chave(_numero(dados.get("nota")), True),
        _chave(_instante(_quando_efetiva(dados, agora))),
    )


def ordenar(imoveis: Iterable[ImovelOuDict], criterio: str, agora: datetime) -> list[dict]:
    """Nova lista ordenada pelo critério (ver ``CRITERIOS_ORDENACAO``), sem alterar a recebida.

    Valores ausentes vão para o fim em qualquer critério e o desempate é por ``id``.
    """
    agora = _com_fuso(agora)
    itens = [_como_dict(i) for i in imoveis]
    itens.sort(key=lambda d: (_chaves(d, criterio, agora), str(d.get("id") or "")))
    return itens
