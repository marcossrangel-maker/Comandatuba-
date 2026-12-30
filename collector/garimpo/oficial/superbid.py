"""Leitor da página oficial de lote da Superbid (``www.superbid.net``).

A página é montada em Next.js e traz os dados do lote em ``<script id="__NEXT_DATA__">``, no caminho
``props.pageProps.offerDetails.offers[0]``. O leitor só usa esse objeto e, para o edital, o evento do
próprio lote (``eventDetails.events[0]``). O HTML visível, a vitrine de outros eventos
(``liveEvents``), o dicionário de traduções e os textos de ajuda ("Vendido por", perguntas
frequentes) não são lidos: é lá que moram as palavras de outros lotes.

Como o site organiza os dados (conferido em páginas reais):

- cada praça de um leilão judicial é uma oferta, com endereço próprio. As datas e os lances de todas
  as praças do lote vêm em ``eventPipeline.stages``; a praça da página é a etapa cujo ``eventId`` é o
  do leilão da oferta (``auction.id``);
- ``price`` pode ser o preço de compra imediata (``offerDetail.directSaleValue``). O lance mínimo é
  o ``initialBidValue``, que a página mostra como "Lance inicial";
- em "Tomada de preço" o ``endDate`` é o fim da oferta;
- ``currentTimestamp`` é a hora do servidor quando a página foi montada. É com ela que o leitor sabe
  se uma data já passou: ele não consulta o relógio da máquina;
- a situação vem em ``statusId`` e nas marcas de ``offerStatus``. Oferta aberta: ``statusId`` 1 com
  ``giveYourBid`` (leilão) ou ``available`` (tomada de preço). Oferta fechada: ``closed``
  ("Encerrado"), ``closedToBids`` ("Fechado para lances") ou ``statusId`` 3, 6 ou 80, sempre com a
  data de encerramento já passada. ``stabbed`` é "Sustado". ``sold`` ("Vendido") e ``removed``
  ("Retirado do evento") seguem o nome da marca e o dicionário do site: não apareceram nas páginas
  conferidas.

Uma praça fechada não quer dizer lote fechado: a 1ª praça encerra e o lote segue na 2ª, em outra
página. Nesse caso a situação fica vazia e as praças mostram a data que ainda vem.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urlsplit

from ..texto import limpar, sem_acento
from .base import (DocumentoOficial, PaginaIlegivel, PaginaNaoEncontrada, PaginaOficial, PracaOficial, data_iso,
                   descricao_limpa, documento, json_embutido, processo_cnj, reais, sem_repetir)

_ABERTA = 1
_FECHADAS = (3, 6, 80)
_MARCAS_DE_ABERTA = ("giveYourBid", "available", "makeYourProposal")
# marca de ``offerStatus``, situação, rótulo que o site mostra
_MARCAS_FINAIS = (
    ("removed", "cancelado", "Retirado do evento"),
    ("stabbed", "suspenso", "Sustado"),
    ("sold", "arrematado", "Vendido"),
)
_MARCAS_INCERTAS = (("subjudice", "sub judice"), ("reserved", "reservado"))
_NOME_DO_TIPO = {"edital": "Edital", "matricula": "Matrícula", "laudo": "Laudo de avaliação",
                 "certidao": "Certidão", "processo": "Peça do processo"}
_RE_ID_NO_ENDERECO = re.compile(r"-(\d+)/?$")
_RE_EXTENSAO = re.compile(r"(?:\.(?:pdf|docx?|xlsx?|jpe?g|png|zip))+$", re.I)
_RE_IMAGEM = re.compile(r"\.(?:jpe?g|png|gif|webp|bmp)$", re.I)
# Nomes de arquivo chegam sem acento ou com a acentuação corrompida ("matrcula", "matr?cula").
_RE_MATRICULA = re.compile(r"matr.{0,8}cula", re.I | re.S)
_RE_AVALIACAO = re.compile(r"\bavalia", re.I)
_RE_NOME_CORROMPIDO = re.compile(r"[\x80-\x9f\ufffd?]|[ÃÂ][\u0080-\u00bf]")

AVISO_SEM_SITUACAO = "A página não deixa clara a situação do lote."
AVISO_ABERTO_COM_DATA_PASSADA = "A página marca o lote como aberto, mas a data de encerramento já passou."
AVISO_PRACA_FECHADA = "Esta página é de uma praça já fechada; a outra praça do lote corre em outra página do site."
AVISO_PRACAS_SEM_LIGACAO = ("A página lista praças que não foi possível ligar a este lote: "
                            "só a data da própria oferta foi lida.")
AVISO_SEM_DATA_NEM_LANCE = "A página não traz a data de encerramento nem o lance mínimo."
AVISO_SEM_EDITAL = "A página não traz o edital do leilão."


def _dic(valor: Any) -> dict:
    return valor if isinstance(valor, dict) else {}


def _lista(valor: Any) -> list:
    return valor if isinstance(valor, list) else []


def _oferta(pagina: str, url: str) -> tuple[dict, dict]:
    """``(oferta, pageProps)`` da página; :class:`PaginaIlegivel` se ela não for a página do lote."""
    props: dict = {}
    rota = ""
    for dados in json_embutido(pagina, ident="__NEXT_DATA__"):
        rota = str(_dic(dados).get("page") or "")
        props = _dic(_dic(_dic(dados).get("props")).get("pageProps"))
        if props:
            break
    if rota == "/404":  # o site responde 200 com a sua página de "não encontrado"
        raise PaginaNaoEncontrada('o site devolveu a página de "não encontrado"')
    if not props:
        raise PaginaIlegivel("sem os dados da página (__NEXT_DATA__)")
    ofertas = [o for o in _lista(_dic(props.get("offerDetails")).get("offers"))
               if isinstance(o, dict) and o.get("id")]
    if not ofertas:
        raise PaginaIlegivel("a página não traz os dados de um lote")
    no_endereco = _RE_ID_NO_ENDERECO.search(urlsplit(url or "").path)
    if no_endereco:
        ofertas = [o for o in ofertas if str(o.get("id")) == no_endereco.group(1)]
        if not ofertas:
            raise PaginaIlegivel("os dados da página são de outro lote")
    elif len(ofertas) != 1:
        raise PaginaIlegivel("a página traz mais de um lote")
    return ofertas[0], props


def _etapas(oferta: dict, leilao: dict) -> list[dict]:
    """As praças do lote, na ordem do site (vazio quando o lote tem uma data só)."""
    for origem in (oferta, leilao):
        etapas = [e for e in _lista(_dic(origem.get("eventPipeline")).get("stages")) if isinstance(e, dict)]
        if len(etapas) >= 2:
            return etapas
    return []


def _rotulo_da_etapa(etapa: dict, posicao: int) -> str:
    if etapa.get("isJudicialDirectSale") is True:
        return "Venda Direta"
    if etapa.get("isAfterMarket") is True:
        return "Pós-leilão"
    return f"{posicao}ª praça"


def _eh_tomada_de_preco(leilao: dict) -> bool:
    return sem_acento(leilao.get("modalityDesc")).startswith("tomada de preco")


def _pracas(oferta: dict, leilao: dict, etapas: list[dict]) -> tuple[list[PracaOficial], list[str]]:
    """``(praças, avisos)``. A praça da página usa a data e o lance da própria oferta."""
    detalhe = _dic(oferta.get("offerDetail"))
    aberta = oferta.get("statusId") == _ABERTA
    fim_da_oferta = data_iso(oferta.get("endDate"))
    lance_da_oferta = reais(detalhe.get("initialBidValue")) or reais(detalhe.get("currentMinBid"))

    proprias = [e for e in etapas if leilao.get("id") is not None and e.get("eventId") == leilao.get("id")]
    if etapas and len(proprias) == 1:
        pracas = []
        for posicao, etapa in enumerate(etapas, start=1):
            data = data_iso(etapa.get("endDate"))
            lance = reais(etapa.get("initialBidValue"))
            if etapa is proprias[0]:
                # Aberta, vale o encerramento do próprio lote (os lotes de um leilão fecham em sequência).
                # Fechada, o endDate da oferta é a hora em que ela saiu do ar: vale a data marcada da praça.
                data = (fim_da_oferta or data) if aberta else (data or fim_da_oferta)
                lance = lance or lance_da_oferta
            rotulo = _rotulo_da_etapa(etapa, posicao)
            pracas.append(PracaOficial(n=posicao, data=data, lance_min=lance, rotulo=rotulo))
        return pracas, []

    avisos = [AVISO_PRACAS_SEM_LIGACAO] if etapas else []
    fim_do_leilao = data_iso(leilao.get("endDate"))
    data = (fim_da_oferta or fim_do_leilao) if aberta else (fim_do_leilao or fim_da_oferta)
    if data is None and lance_da_oferta is None:
        return [], avisos + [AVISO_SEM_DATA_NEM_LANCE]
    rotulo = "Encerramento da oferta" if _eh_tomada_de_preco(leilao) else "Praça única"
    return [PracaOficial(n=0, data=data, lance_min=lance_da_oferta, rotulo=rotulo)], avisos


def _situacao(oferta: dict, leilao: dict, etapas: list[dict],
              agora: Optional[datetime]) -> tuple[Optional[str], str, list[str]]:
    """``(situação, rótulo do site, avisos)`` a partir das marcas da própria oferta."""
    estado = _dic(oferta.get("offerStatus"))
    codigo = oferta.get("statusId")
    fim = data_iso(oferta.get("endDate"))
    marcada_aberta = codigo == _ABERTA and any(estado.get(m) is True for m in _MARCAS_DE_ABERTA)

    for marca, situacao, rotulo in _MARCAS_FINAIS:
        if estado.get(marca) is True:
            if marcada_aberta:
                return None, "", [f'A página marca o lote como "{rotulo}" e, ao mesmo tempo, como aberto.']
            return situacao, rotulo, []
    for marca, nome in _MARCAS_INCERTAS:
        if estado.get(marca) is True:
            return None, "", [f"A página marca o lote como {nome}: confira no site se ele ainda está à venda."]

    if marcada_aberta:
        if agora and fim and fim < agora:
            return None, "", [AVISO_ABERTO_COM_DATA_PASSADA]
        return "aberto", "", []

    fechada = estado.get("closed") is True or estado.get("closedToBids") is True or codigo in _FECHADAS
    if fechada and agora and fim and fim < agora:
        outras = [data_iso(e.get("endDate")) for e in etapas if e.get("eventId") != leilao.get("id")]
        if any(d and d > agora for d in outras):
            return None, "", [AVISO_PRACA_FECHADA]
        return "encerrado", "Fechado para lances" if estado.get("closedToBids") is True else "Encerrado", []
    return None, "", [AVISO_SEM_SITUACAO]


def _modalidade(leilao: dict) -> str:
    nome = limpar(leilao.get("modalityDesc"), 40)
    if leilao.get("isJudicialDirectSale") is True:
        return "Venda Direta"
    if leilao.get("isAfterMarket") is True:
        return "Pós-leilão"
    judicial = any(sem_acento(_dic(s).get("subMarketplaceDesc")) == "judicial"
                   for s in _lista(leilao.get("subMarketplaces")))
    if judicial and sem_acento(nome) == "leilao":
        return "Leilão judicial"
    return nome


def _descricao(produto: dict) -> str:
    """Título, descrição detalhada e características preenchidas do lote (nada do evento nem das partes)."""
    titulo = limpar(produto.get("shortDesc"), 300)
    corpo = limpar(produto.get("detailedDescription"))
    partes = []
    if titulo and sem_acento(titulo) not in sem_acento(corpo[:len(titulo) + 200]):
        partes.append(titulo if titulo.endswith((".", "!", "?")) else titulo + ".")
    if corpo:
        partes.append(corpo)
    for grupo in _lista(_dic(produto.get("template")).get("groups")):
        for campo in _lista(_dic(grupo).get("properties")):
            campo = _dic(campo)
            valor = campo.get("value")
            # Os campos numéricos vêm sem unidade ("Área Total: 2543.4"): ficam de fora.
            if campo.get("type") == "number" or not isinstance(valor, str):
                continue
            nome, valor = limpar(campo.get("title"), 80), limpar(valor, 400)
            if nome and valor:
                partes.append(f"{nome}: {valor}" + ("" if valor.endswith(".") else "."))
    return descricao_limpa("\n".join(partes))


def _anexo(anexo: dict, url: str) -> Optional[DocumentoOficial]:
    endereco = anexo.get("link")
    if not isinstance(endereco, str) or not endereco.strip():
        return None
    nome = str(anexo.get("originalFileName") or anexo.get("fileName") or "").replace("\\", "/").rsplit("/", 1)[-1]
    nome = _RE_EXTENSAO.sub("", nome.strip())
    doc = documento(nome or "Anexo", endereco, url)
    if doc is None:
        return None
    if doc.tipo == "outro":
        if _RE_MATRICULA.search(nome):
            doc.tipo = "matricula"
        elif "/laudo/" in urlsplit(doc.url).path.lower() or _RE_AVALIACAO.search(nome):
            doc.tipo = "laudo"
    imagem = (str(anexo.get("contentType") or "").lower().startswith("image/")
              or _RE_IMAGEM.search(urlsplit(doc.url).path))
    if imagem and doc.tipo == "outro":
        return None  # foto do bem, não documento
    if _RE_NOME_CORROMPIDO.search(nome) and doc.tipo in _NOME_DO_TIPO:
        doc.titulo = _NOME_DO_TIPO[doc.tipo]
    return doc


def _documentos(produto: dict, leilao: dict, props: dict, url: str) -> list[DocumentoOficial]:
    documentos = []
    eventos = _lista(_dic(props.get("eventDetails")).get("events"))
    evento = _dic(eventos[0]) if eventos else {}
    endereco = evento.get("officialNoticeUrl")
    # O edital só vale quando o evento da página é o leilão deste lote.
    if evento.get("id") is not None and evento.get("id") == leilao.get("id") and isinstance(endereco, str) and endereco:
        edital = documento("Edital", endereco, url)
        if edital is not None:
            edital.tipo = "edital"
            documentos.append(edital)
    for anexo in _lista(produto.get("attachments")):
        doc = _anexo(_dic(anexo), url)
        if doc is not None:
            documentos.append(doc)
    return sem_repetir(documentos)


class _Leitor:
    nome = "Superbid"
    hosts = ("www.superbid.net",)

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        oferta, props = _oferta(pagina, url)
        leilao = _dic(oferta.get("auction"))
        produto = _dic(oferta.get("product"))
        detalhe = _dic(oferta.get("offerDetail"))
        etapas = _etapas(oferta, leilao)
        agora = data_iso(oferta.get("currentTimestamp"))

        situacao, situacao_texto, avisos = _situacao(oferta, leilao, etapas, agora)
        pracas, avisos_das_pracas = _pracas(oferta, leilao, etapas)
        avisos += avisos_das_pracas

        lance_atual = None
        lances = oferta.get("totalBids")
        houve_lance = oferta.get("hasBids") is True or (
            isinstance(lances, int) and not isinstance(lances, bool) and lances > 0)
        if houve_lance and oferta.get("hidePrices") is not True:  # em lote fechado o site esconde o valor
            lance_atual = reais(detalhe.get("currentMaxBid"))

        documentos = _documentos(produto, leilao, props, url)
        sem_edital = not _eh_tomada_de_preco(leilao) and not any(d.tipo == "edital" for d in documentos)

        return PaginaOficial(
            site=self.nome,
            situacao=situacao,
            situacao_texto=situacao_texto,
            modalidade_texto=_modalidade(leilao),
            pracas=pracas,
            lance_atual=lance_atual,
            compre_ja=reais(detalhe.get("directSaleValue")),
            processo=processo_cnj(_dic(produto.get("judicial")).get("processNumber")),
            descricao=_descricao(produto),
            documentos=documentos,
            avisos=avisos,
            notas=[AVISO_SEM_EDITAL] if sem_edital else [],
        )


LEITOR = _Leitor()
