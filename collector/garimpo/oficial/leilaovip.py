"""Leitor da página de anúncio do Leilão VIP (www.leilaovip.com.br).

O que a página traz e onde (conferido em páginas reais de leilão judicial, extrajudicial e venda direta):

- selo de situação do lote: ``div.detan-situation``, com o estado na classe (``anuncio-AbertoParaOfertas``)
  e no atributo ``data-bind-situacaoClass``. O nome que a pessoa lê fica no campo "Status:". Os estados
  são os do próprio site (a folha de estilo lista todos): AbertoParaOfertas, EmDisputa, DouLheDues,
  EmBreve, Vendido, VendidoVendaDireta, SemOfertas, Suspenso, Cancelado, Retirado, EmAnalise e outros;
- faixas escondidas: "Leilão Encerrado", "Vendido por Compre Já" e "Compre Já R$ 0,00" estão em TODA
  página, com a classe ``d-none``. Só valem quando aparecem sem ela;
- quadro ``div.an-desc``: pares de rótulo (``an-descitm``) e valores (``an-descitm-fll``). Leilão
  judicial traz "1º Leilão" e "2º Leilão", cada um com data e valor; leilão único traz "Data" (data e
  valor) e, às vezes, "Remanescente Até:" (só a data); venda direta traz "Venda Direta" (só o valor).
  O mesmo quadro informa a ocupação ("Situação": "Ocupado" ou "Desocupado");
- caixa de lance: "Inicial: 1.000,00" enquanto ninguém ofertou e "Valor Atual" depois da primeira oferta;
- ``a.an-document``: edital, matrícula e laudo do lote;
- ``div.an-description``: endereço, processo e o texto do anúncio (``an-obs``). As "Notas" do comitente e
  o quadro de orientações que vêm depois são regras gerais e ficam de fora.

O prazo "Remanescente Até" não tem valor próprio no quadro: vale o valor inicial do lote, que a caixa de
lance mostra. Venda direta não tem data: o leitor devolve o valor em uma linha sem data.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from bs4 import BeautifulSoup

from ..texto import limpar, sem_acento
from .base import (DocumentoOficial, PaginaIlegivel, PaginaOficial, PracaOficial, data_hora, descricao_limpa,
                   documento, processo_cnj, reais, sem_repetir, texto_visivel)

# Estado do lote para o próprio site (sem maiúsculas) e a situação correspondente. O que fica de fora
# (NaoAbertoParaOfertas, Indisponivel, Negado, Repasse) não diz se o lote ainda está à venda.
_SITUACAO_POR_ESTADO = {
    "abertoparaofertas": "aberto", "emdisputa": "aberto", "doulhedues": "aberto",
    "embreve": "em_breve",
    "vendido": "arrematado", "vendidovendadireta": "arrematado",
    "semofertas": "sem_lance",
    "suspenso": "suspenso",
    "cancelado": "cancelado", "retirado": "cancelado",
    "emanalise": "encerrado",
}
_ABERTAS = ("aberto", "em_breve")
_RE_ID_DO_ANUNCIO = re.compile(r"/evento/anuncio/[^/?#\s\"']*?-(\d+)/?(?:[?#]|$)")
_RE_ORDINAL = re.compile(r"^(\d+)\s*[ºo°ª]?\.?\s*(?:leilao|praca)\b")
_RE_VALOR = re.compile(r"\d[\d.]*,\d{2}")
_RE_DATA = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")
AVISO_SEM_SITUACAO = "A página do leiloeiro não deixa clara a situação do lote."
AVISO_SEM_PRACAS = "A página do leiloeiro não mostra data nem valor para o lote."
AVISO_SEM_DESCRICAO = "A página do leiloeiro não traz a descrição do lote."


def _texto(no: Any) -> str:
    return limpar(no.get_text(" "), 400) if no is not None else ""


def _chave(texto: str) -> str:
    return sem_acento(texto).strip(" :.")


def _visivel(no: Any) -> bool:
    """O bloco aparece na tela? O site esconde com a classe ``d-none``, no bloco ou em quem o contém."""
    while no is not None and getattr(no, "name", None):
        if "d-none" in (no.get("class") or []):
            return False
        no = no.parent
    return True


def _id_do_anuncio(endereco: str) -> Optional[str]:
    m = _RE_ID_DO_ANUNCIO.search(endereco or "")
    return m.group(1) if m else None


def _campos(sopa: BeautifulSoup) -> dict[str, str]:
    """Campos do cabeçalho do lote ("Status:", "Tipo de Leilão:"), pelo rótulo sem acento."""
    campos: dict[str, str] = {}
    for rotulo in sopa.select("span.an-inflabel"):
        valor = rotulo.find_next_sibling()
        if valor is not None and "an-inffill" in (valor.get("class") or []):
            campos.setdefault(_chave(_texto(rotulo)), _texto(valor))
    return campos


def _quadro(sopa: BeautifulSoup) -> list[tuple[str, list[str]]]:
    """O quadro de datas e atributos: ``(rótulo, valores)`` na ordem da página."""
    linhas: list[tuple[str, list[str]]] = []
    quadro = sopa.select_one("div.an-desc")
    if quadro is None:
        return linhas
    for item in quadro.find_all("span", recursive=False):
        classes = item.get("class") or []
        if "an-descitm" in classes:
            linhas.append((_texto(item), []))
        elif linhas and any(c.startswith("an-descitm-fll") for c in classes):
            linhas[-1][1].append(_texto(item))
    return linhas


def _data_e_valor(valores: list[str]) -> tuple[Any, Optional[float]]:
    quando = next((data_hora(v) for v in valores if _RE_DATA.search(v)), None)
    valor = next((reais(v) for v in valores if "R$" in v), None)
    return quando, valor


def _caixa_de_lance(sopa: BeautifulSoup) -> tuple[Optional[float], Optional[float]]:
    """``(valor inicial, lance atual)``: a caixa mostra um ou outro, e o rótulo diz qual."""
    rotulo = sopa.select_one("[data-bind-ofertainicialouatual]")
    numero = sopa.select_one("[data-bind-valoratual]")
    m = _RE_VALOR.search(_texto(numero))
    valor = reais(m.group(0)) if m else None
    chave = _chave(_texto(rotulo))
    if valor is None or not chave:
        return None, None
    if "atual" in chave:
        return None, valor
    return (valor, None) if "inicial" in chave else (None, None)


def _pracas(quadro: list[tuple[str, list[str]]], inicial: Optional[float]) -> tuple[list[PracaOficial], list[str]]:
    """As datas do lote e os rótulos com data que o leitor não conhece."""
    unico = any(_chave(rotulo) == "leilao unico" for rotulo, _ in quadro)
    remanescente = any(_chave(rotulo).startswith("remanescente") for rotulo, _ in quadro)
    pracas: list[PracaOficial] = []
    estranhos: list[str] = []
    for rotulo, valores in quadro:
        chave = _chave(rotulo)
        quando, valor = _data_e_valor(valores)
        ordinal = _RE_ORDINAL.match(chave)
        if ordinal and (quando or valor):
            pracas.append(PracaOficial(n=int(ordinal.group(1)), data=quando, lance_min=valor, rotulo=rotulo))
        elif chave == "data" and (quando or valor):
            pracas.append(PracaOficial(n=1 if remanescente else 0, data=quando, lance_min=valor,
                                       rotulo="Leilão Único" if unico else rotulo))
        elif chave.startswith("remanescente") and quando:
            pracas.append(PracaOficial(n=0, data=quando, lance_min=valor or inicial, rotulo="Remanescente até"))
        elif chave == "venda direta" and valor:
            pracas.append(PracaOficial(n=0, data=quando, lance_min=valor, rotulo=rotulo))
        elif quando and chave not in ("lote", "categoria", "situacao"):
            estranhos.append(rotulo)
    return pracas, estranhos


def _situacao(sopa: BeautifulSoup) -> tuple[Optional[str], str]:
    """``(situação, estado do lote como o site escreve)``."""
    selo = sopa.select_one("div.detan-situation") or sopa.select_one("[data-bind-situacaoclass]")
    estado = ""
    if selo is not None:
        estado = (selo.get("data-bind-situacaoclass") or "").strip()
        if not estado:
            estado = next((c[len("anuncio-"):] for c in selo.get("class") or [] if c.startswith("anuncio-")), "")
    situacao = _SITUACAO_POR_ESTADO.get(estado.lower())

    def faixa(atributo: str) -> bool:
        return any(_visivel(no) for no in sopa.select(f"[{atributo}]"))

    if situacao is None or situacao in _ABERTAS:
        # as faixas do leilão valem mais que um selo de lote aberto: é o que a pessoa vê no topo da página
        if faixa("data-bind-vendidoporcompreja"):
            situacao = "arrematado"
        elif faixa("data-bind-eventocancelado"):
            situacao = "cancelado"
        elif faixa("data-bind-eventoencerrado"):
            situacao = "encerrado"
    return situacao, estado


def _ocupacao(quadro: list[tuple[str, list[str]]]) -> str:
    for rotulo, valores in quadro:
        if _chave(rotulo) == "situacao" and valores and "ocupad" in sem_acento(valores[0]):
            return f"{rotulo.strip(' :')}: {valores[0]}"
    return ""


def _frase(texto: str) -> str:
    texto = texto.strip()
    return texto if not texto or texto[-1] in ".!?;:" else texto + "."


def _descricao(sopa: BeautifulSoup, ocupacao: str) -> str:
    """Endereço, ocupação e o texto do anúncio; nunca as notas gerais nem o quadro de orientações."""
    caixa = sopa.select_one("div.an-description")
    if caixa is None:
        return ""
    partes = [_frase(_texto(caixa.select_one("span.an-end"))), _frase(_texto(caixa.select_one("span.an-cty"))),
              _frase(ocupacao)]
    anuncio = caixa.select_one("span.an-obs")
    if anuncio is not None:
        partes.append(texto_visivel(str(anuncio), linhas=True))
    return descricao_limpa("\n".join(p for p in partes if p))


def _documentos(sopa: BeautifulSoup, url: str) -> list[DocumentoOficial]:
    achados: list[DocumentoOficial] = []
    for link in sopa.select("a.an-document"):
        doc = documento(_texto(link), link.get("href") or "", url)
        if doc is not None:
            achados.append(doc)
    return sem_repetir(achados)


def _compre_ja(sopa: BeautifulSoup) -> Optional[float]:
    for bloco in sopa.select("[data-bind-compreja]"):
        if not _visivel(bloco):
            continue
        m = _RE_VALOR.search(_texto(bloco.select_one("[data-bind-valorcompreja]")))
        if m:
            return reais(m.group(0))
    return None


class _Leitor:
    nome = "Leilão VIP"
    hosts = ("www.leilaovip.com.br", "leilaovip.com.br")

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        sopa = BeautifulSoup(pagina or "", "lxml")
        if sopa.select_one("div.an-desc") is None and sopa.select_one("div.an-description") is None:
            raise PaginaIlegivel("a página não é de um anúncio de lote")
        proprio = sopa.select_one('meta[name="og:url"], meta[property="og:url"]')
        pedido, devolvido = _id_do_anuncio(url), _id_do_anuncio(proprio.get("content") or "" if proprio else "")
        if pedido and devolvido and pedido != devolvido:
            raise PaginaIlegivel("a página devolvida é de outro anúncio")

        campos = _campos(sopa)
        quadro = _quadro(sopa)
        inicial, lance_atual = _caixa_de_lance(sopa)
        pracas, estranhos = _pracas(quadro, inicial)
        situacao, estado = _situacao(sopa)
        avisos: list[str] = []
        if situacao is None:
            avisos.append(AVISO_SEM_SITUACAO)
        if not pracas:
            avisos.append(AVISO_SEM_PRACAS)
        if estranhos:
            avisos.append(f"A página do leiloeiro traz uma data que não foi reconhecida: {estranhos[0]}.")

        descricao = _descricao(sopa, _ocupacao(quadro))
        if not descricao:
            avisos.append(AVISO_SEM_DESCRICAO)
        avaliacao = next((reais(v) for rotulo, valores in quadro if _chave(rotulo).startswith("avaliac")
                          for v in valores if "R$" in v), None)

        return PaginaOficial(
            site=self.nome,
            situacao=situacao,
            situacao_texto=limpar(campos.get("status") or _texto(sopa.select_one("div.detan-situation")) or estado, 60),
            modalidade_texto=limpar(campos.get("tipo de leilao") or campos.get("tipo de evento"), 40),
            pracas=pracas,
            lance_atual=lance_atual,
            compre_ja=_compre_ja(sopa),
            avaliacao=avaliacao,
            processo=processo_cnj(_texto(sopa.select_one("div.an-description span.an-pro"))),
            descricao=descricao,
            documentos=_documentos(sopa, url),
            avisos=avisos,
        )


LEITOR = _Leitor()
