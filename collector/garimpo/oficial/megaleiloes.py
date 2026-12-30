"""Leitor da página de lote da Mega Leilões (www.megaleiloes.com.br).

O que a página traz e onde (conferido em páginas reais de lote aberto, em breve e finalizado):

- ``<body class="page-detail page-batch-J000000 open">``: é o que marca a página de lote. A última classe é
  o estado do lote para o próprio site: ``open``, ``waiting`` ou ``finalized``.
- quadro ``summary-info``: o rótulo de situação (``instance-text``: "Aberto para lances", "Em breve",
  "Finalizado"), o "Último Lance" ("Faça sua oferta!", um valor ou "Não arrematado") e as datas do lote
  (``instance``, com ``passed`` na que já passou), cada uma com rótulo ("1ª Praça:"), data e lance mínimo.
  Lote de data única traz "Início:" (abertura dos lances, que não é praça) e "Data:" (o encerramento).
- aba ``tab-description``: a descrição do lote. As abas de regras e de condições de pagamento, o aviso
  geral do topo e o texto do termo de habilitação são genéricos e ficam de fora.
- bloco ``downloads``: edital, laudo e matrícula do lote (``btn-download``).
- ``related-batches`` ("Veja outros lotes neste leilão"): cartões de OUTROS lotes, com as mesmas classes de
  data e de situação. Por isso tudo é lido de dentro do quadro do lote, nunca da página inteira.

Lote finalizado: a página do lote diz "Finalizado" e, quando ninguém deu lance, "Não arrematado". Com lance,
ela mostra o valor do último lance mas não escreve "Arrematado" (só o cartão da lista de leilões
realizados escreve): o leitor devolve ``encerrado`` e o lance em ``lance_atual``. Não foi vista página de
lote suspenso ou cancelado: um rótulo desses é lido pelo mapa comum de rótulos.

Venda direta: a página não tem quadro de datas nem rótulo de situação, só "Imóvel à Venda". O estado vem
da classe do ``body``; o valor só é lido quando a descrição traz uma linha "VALOR DE VENDA: R$ ...".
"""
from __future__ import annotations

import re
from typing import Optional

from ..texto import limpar, sem_acento
from .base import (SITUACOES_ABERTAS, DocumentoOficial, PaginaIlegivel, PaginaOficial, PracaOficial, data_hora,
                   descricao_limpa, documento, processo_cnj, reais, sem_repetir, situacao_do_rotulo,
                   texto_visivel)

_ESTADOS = ("open", "waiting", "finalized", "proposal")
_SITUACAO_DO_ROTULO = {"aberto para lances": "aberto", "em breve": "em_breve", "finalizado": "encerrado"}
_MODALIDADES = {"venda": "Venda Direta"}

AVISO_SEM_SITUACAO = "A página não deixa clara a situação do lote."
AVISO_SITUACAO_CONTRADITORIA = "A página traz sinais contraditórios sobre a situação do lote."
AVISO_SEM_DATAS = "A página não mostra as datas do leilão."
AVISO_SEM_VALOR_DE_VENDA = "A página não mostra o valor de venda."
AVISO_SEM_DESCRICAO = "A página não traz a descrição do lote."

_RE_RUIDO = re.compile(r"<!--.*?-->|<(script|style|noscript)\b.*?</\1\s*>", re.S | re.I)
_RE_BODY = re.compile(r"<body\b[^>]*\bclass\s*=\s*[\"']([^\"']*)[\"']", re.I)
_RE_DIV = re.compile(r"<(/?)div\b[^>]*>", re.I)
_RE_REAIS = re.compile(r"R\$\s*\d{1,3}(?:\.\d{3})*,\d{2}")
_RE_ROTULO_E_DATA = re.compile(r"<b\b[^>]*>(.*?)</b>([^<]*)", re.S | re.I)
_RE_VALOR_DA_DATA = re.compile(
    r"<span\b[^>]*\bclass\s*=\s*\"(?:[^\"]*\s)?card-instance-value(?:\s[^\"]*)?\"[^>]*>(.*?)</span>", re.S | re.I)
_RE_LINK = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
_RE_HREF = re.compile(r"\bhref\s*=\s*[\"']([^\"']*)[\"']", re.I)
_RE_BOTAO_DE_DOCUMENTO = re.compile(r"\bclass\s*=\s*\"(?:[^\"]*\s)?btn-download(?:\s[^\"]*)?\"", re.I)
_RE_ABA_DESCRICAO = re.compile(r"<div\b[^>]*\bid\s*=\s*[\"']tab-description[\"'][^>]*>", re.I)
_RE_DESCRICAO_DA_VENDA = re.compile(
    r"<div\b[^>]*\bclass\s*=\s*\"section-header\"[^>]*>\s*Descri[^<]{0,6}\s*</div>\s*(<div\b[^>]*>)", re.I)
# Expressões aplicadas ao texto sem acentos e em minúsculas.
_RE_ORDINAL = re.compile(r"(\d+)\s*[ªºao°]?\.?\s*(?:praca|leilao)")
_RE_ABERTURA = re.compile(r"^(?:inicio|abertura)\b")
_RE_SECAO_GERAL = re.compile(r"^condicoes gerais\b")
_RE_LINHA_DE_VALOR = re.compile(r"^(valor de venda|avaliacao)\s*:\s*(r\$\s*\d{1,3}(?:\.\d{3})*,\d{2})$")


def _abre(classe: str) -> re.Pattern[str]:
    """Expressão do ``<div>`` que tem ``classe`` entre as suas classes (a palavra inteira); o grupo 1 traz todas."""
    return re.compile(
        rf"<div\b[^>]*\bclass\s*=\s*\"((?:[^\"]*\s)?{re.escape(classe)}(?:\s[^\"]*)?)\"[^>]*>", re.I)


_RE_QUADRO = _abre("summary-info")
_RE_SITUACAO = _abre("instance-text")
_RE_ULTIMO_LANCE = _abre("last-bid")
_RE_DATA_DO_LOTE = _abre("instance")
_RE_VALOR = _abre("value")
_RE_CABECALHO = _abre("header")
_RE_PRECO = _abre("price")
_RE_MODALIDADE = _abre("batch-type")
_RE_PROCESSO = _abre("process-number")
_RE_AVALIACAO = _abre("rating-value")
_RE_DOCUMENTOS = _abre("downloads")
_RE_CONTEUDO = _abre("content")


def _miolo(pagina: str, abertura: int) -> str:
    """O conteúdo do ``<div>`` que abre em ``abertura``, até o fechamento que lhe corresponde."""
    nivel, comeco = 0, -1
    for m in _RE_DIV.finditer(pagina, abertura):
        if m.group(1):
            nivel -= 1
            if nivel <= 0:
                return pagina[comeco:m.start()] if comeco >= 0 else ""
        else:
            if nivel == 0:
                comeco = m.end()
            nivel += 1
    return pagina[comeco:] if comeco >= 0 else ""


def _bloco(pagina: str, padrao: re.Pattern[str]) -> str:
    """O conteúdo do primeiro ``<div>`` que casa com ``padrao`` ("" se não houver)."""
    m = padrao.search(pagina)
    return _miolo(pagina, m.start()) if m else ""


def _texto(trecho: str) -> str:
    return texto_visivel(trecho)


def _chave(texto: str) -> str:
    return re.sub(r"\s+", " ", sem_acento(texto)).strip().lower()


def _pracas(quadro: str) -> tuple[list[PracaOficial], bool]:
    """``(datas do lote na ordem da página, se o site marca todas como passadas)``.

    "Início" é a abertura dos lances e não entra. O número vem do ordinal do rótulo ("2ª Praça",
    "1º Leilão"); a data única ("Data") fica com 0.
    """
    pracas: list[PracaOficial] = []
    passadas: list[bool] = []
    for m in _RE_DATA_DO_LOTE.finditer(quadro):
        passadas.append("passed" in m.group(1).split())
        trecho = _miolo(quadro, m.start())
        valor = _RE_VALOR_DA_DATA.search(trecho)
        lance = reais(_texto(valor.group(1))) if valor else None
        for rotulo_bruto, depois in _RE_ROTULO_E_DATA.findall(trecho):
            rotulo = _texto(rotulo_bruto).rstrip(": ").strip()
            data = data_hora(_texto(depois))
            if not rotulo or data is None or _RE_ABERTURA.match(_chave(rotulo)):
                continue
            ordinal = _RE_ORDINAL.search(_chave(rotulo))
            # "Data" é só o nome do campo, não o nome da praça: o rótulo fica vazio e vale o nome comum.
            pracas.append(PracaOficial(n=int(ordinal.group(1)) if ordinal else 0, data=data, lance_min=lance,
                                       rotulo="" if _chave(rotulo) == "data" else limpar(rotulo, 40)))
    return pracas, bool(passadas) and all(passadas)


def _situacao(estado: str, rotulo: str, ultimo: str, cabecalho: str, preco: str,
              todas_passadas: bool) -> tuple[Optional[str], str, Optional[str]]:
    """``(situação, rótulo como está na página, aviso)``. Na dúvida, a situação fica ``None``."""
    if rotulo:
        situacao = _SITUACAO_DO_ROTULO.get(_chave(rotulo)) or situacao_do_rotulo(rotulo)
        if situacao is None:
            return None, rotulo, AVISO_SEM_SITUACAO
        if situacao in SITUACOES_ABERTAS:
            fechado_no_cabecalho = situacao_do_rotulo(cabecalho) not in (None, *SITUACOES_ABERTAS)
            if estado == "finalized" or fechado_no_cabecalho or todas_passadas:
                return None, rotulo, AVISO_SITUACAO_CONTRADITORIA
            return situacao, rotulo, None
        desfecho = situacao_do_rotulo(ultimo)
        if situacao == "encerrado" and desfecho in ("sem_lance", "arrematado"):
            return desfecho, ultimo, None
        return situacao, rotulo, None
    # Venda direta: a página não tem rótulo de situação; vale o estado que o site põe no body.
    if estado == "finalized":
        return "encerrado", "", None
    if estado == "open" and "venda" in _chave(preco):
        return "aberto", preco, None
    return None, "", AVISO_SEM_SITUACAO


def _descricao(corpo: str) -> list[str]:
    """As linhas da descrição do lote, sem o que vier depois de um título de condições gerais."""
    aba = _bloco(corpo, _RE_ABA_DESCRICAO)
    if aba:
        trecho = _bloco(aba, _RE_CONTEUDO) or aba
    else:
        m = _RE_DESCRICAO_DA_VENDA.search(corpo)
        trecho = _miolo(corpo, m.start(1)) if m else ""
    linhas: list[str] = []
    for linha in texto_visivel(trecho, linhas=True).split("\n"):
        if not linha.strip():
            continue
        if _RE_SECAO_GERAL.match(_chave(linha)):
            break
        linhas.append(linha.strip())
    return linhas


def _valores_da_venda(linhas: list[str]) -> tuple[Optional[float], Optional[float]]:
    """``(valor de venda, avaliação)`` das linhas "VALOR DE VENDA: R$ ..." e "AVALIAÇÃO: R$ ..." da descrição.

    Só vale quando há exatamente uma linha de cada: com mais de uma, a página fala de mais de um bem.
    """
    achados: dict[str, list[float]] = {"valor de venda": [], "avaliacao": []}
    for linha in linhas:
        m = _RE_LINHA_DE_VALOR.match(_chave(linha))
        valor = reais(m.group(2)) if m else None
        if m and valor:
            achados[m.group(1)].append(valor)
    venda, avaliacao = achados["valor de venda"], achados["avaliacao"]
    return (venda[0] if len(venda) == 1 else None), (avaliacao[0] if len(avaliacao) == 1 else None)


def _documentos(corpo: str, url: str) -> list[DocumentoOficial]:
    documentos: list[DocumentoOficial] = []
    for atributos, rotulo in _RE_LINK.findall(_bloco(corpo, _RE_DOCUMENTOS)):
        href = _RE_HREF.search(atributos)
        if not href or not _RE_BOTAO_DE_DOCUMENTO.search(atributos):
            continue
        doc = documento(rotulo, href.group(1), url)
        if doc is not None:
            documentos.append(doc)
    return sem_repetir(documentos)


class _Leitor:
    nome = "Mega Leilões"
    hosts = ("www.megaleiloes.com.br", "megaleiloes.com.br")

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        corpo = _RE_RUIDO.sub(" ", pagina or "")
        m = _RE_BODY.search(corpo)
        classes = m.group(1).split() if m else []
        if "page-detail" not in classes or not any(c.startswith("page-batch-") for c in classes):
            raise PaginaIlegivel("não é página de lote (o body não traz page-detail e page-batch)")
        mq = _RE_QUADRO.search(corpo)
        if mq is None:
            raise PaginaIlegivel("página de lote sem o quadro do lote (summary-info)")
        quadro = _miolo(corpo, mq.start())
        estado = next((c for c in classes if c in _ESTADOS), "")

        pracas, todas_passadas = _pracas(quadro)
        rotulo = limpar(_texto(_bloco(quadro, _RE_SITUACAO)), 60)
        ultimo = limpar(_texto(_bloco(_bloco(quadro, _RE_ULTIMO_LANCE), _RE_VALOR)), 60)
        caixa_do_preco = _bloco(corpo, _RE_PRECO)
        cabecalho = limpar(_texto(_bloco(caixa_do_preco, _RE_CABECALHO)), 60)
        preco = limpar(_texto(_bloco(caixa_do_preco, _RE_VALOR)), 60)
        situacao, situacao_texto, aviso = _situacao(estado, rotulo, ultimo, cabecalho, preco, todas_passadas)
        avisos = [aviso] if aviso else []

        modalidade = limpar(_texto(_bloco(corpo, _RE_MODALIDADE)), 40)
        modalidade = _MODALIDADES.get(_chave(modalidade), modalidade)
        linhas = _descricao(corpo)
        avaliado = _RE_REAIS.search(_texto(_bloco(corpo, _RE_AVALIACAO)))
        avaliacao = reais(avaliado.group(0)) if avaliado else None
        a_venda = situacao is None or situacao in SITUACOES_ABERTAS  # em lote fechado, data ou valor não faz falta
        if not pracas and modalidade == "Venda Direta":
            venda, avaliacao_da_venda = _valores_da_venda(linhas)
            avaliacao = avaliacao or avaliacao_da_venda
            if venda:
                pracas.append(PracaOficial(n=0, data=None, lance_min=venda, rotulo="Valor de venda"))
            elif a_venda:
                avisos.append(AVISO_SEM_VALOR_DE_VENDA)
        elif not pracas and a_venda:
            avisos.append(AVISO_SEM_DATAS)
        if not linhas:
            avisos.append(AVISO_SEM_DESCRICAO)

        lance = _RE_REAIS.search(ultimo)
        return PaginaOficial(
            site=self.nome,
            situacao=situacao,
            situacao_texto=situacao_texto,
            modalidade_texto=modalidade,
            pracas=pracas,
            lance_atual=reais(lance.group(0)) if lance else None,
            avaliacao=avaliacao,
            processo=processo_cnj(_texto(_bloco(corpo, _RE_PROCESSO))),
            descricao=descricao_limpa(" ".join(linhas)),
            documentos=_documentos(corpo, url),
            avisos=avisos,
        )


LEITOR = _Leitor()
