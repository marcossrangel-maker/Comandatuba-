"""Leitor da página de lote do Grupo Lance (www.grupolance.com.br).

O que a página traz e onde (conferido em páginas reais de lote em breve, aberto, em segunda praça e finalizado):

- ``<body class="page-auction-batch page-auction-batch-00000">``: é o que marca a página de lote.
- quadro do lote, que começa em ``product-info``: o tipo ("Judicial"), o selo de situação
  (``<span class="card-status waiting">Em breve</span>``; as classes do site são ``open``, ``waiting``,
  ``finalized`` e ``halted``), "Valor atual", "Valor de avaliação", as datas (``product-instance``, com
  "Encerramento 1ª praça", a data e o valor inicial; ``done`` marca a praça que já passou), os documentos
  e as "Informações Adicionais" (processo).
- "Descrição do lote": o texto do lote. Nos lotes da Procuradoria da Fazenda (sistema Comprei) o mesmo
  campo traz, além do bem, seções inteiras de regras gerais e de dúvidas frequentes, que ficam de fora.
- "Veja também" e "Outros lotes neste leilão": cartões de OUTROS lotes, com datas, valores e selos de
  situação. Por isso tudo é lido de dentro do quadro do lote, nunca da página inteira.

Documentos: o edital e a cópia do processo têm link direto. Auto de avaliação, matrícula e análise
processual só são entregues a quem entra com a conta do site (o link abre a tela de login); o leitor os
lista com o endereço de destino e avisa disso no título, e a etapa de download decide o que fazer.

Lote finalizado: o selo diz "Finalizado" e a página não diz se houve arrematação (nos lotes da
Procuradoria os lances nem são dados neste site). O leitor devolve ``encerrado`` e, se houve lance aqui,
o valor em ``lance_atual``. Não foi vista nenhuma página com o selo ``halted``: pela classe o leitor a
trata como ``suspenso``, salvo se o texto do selo disser outra coisa.
"""
from __future__ import annotations

import base64
import re
from typing import Optional

from ..texto import limpar, sem_acento
from .base import (SITUACOES_ABERTAS, DocumentoOficial, PaginaIlegivel, PaginaOficial, PracaOficial, data_hora,
                   descricao_limpa, documento, processo_cnj, reais, sem_repetir, situacao_do_rotulo,
                   texto_visivel)

ENDERECO_DO_SITE = "https://www.grupolance.com.br/"
NOTA_DE_LOGIN = "(o site pede login)"
_SITUACAO_DA_CLASSE = {"open": "aberto", "waiting": "em_breve", "finalized": "encerrado", "halted": "suspenso"}
_SITUACAO_DO_ROTULO = {"faca seu lance": "aberto", "em breve": "em_breve", "finalizado": "encerrado"}

AVISO_SEM_SITUACAO = "A página não deixa clara a situação do lote."
AVISO_SITUACAO_CONTRADITORIA = "A página traz sinais contraditórios sobre a situação do lote."
AVISO_SEM_DATAS = "A página não mostra as datas do leilão."
AVISO_SEM_DESCRICAO = "A página não traz a descrição do lote."
AVISO_LANCE_EM_OUTRO_SITE = "A página manda dar o lance no sistema Comprei, da Procuradoria da Fazenda, e não neste site."

_RE_RUIDO = re.compile(r"<!--.*?-->|<(script|style|noscript)\b.*?</\1\s*>", re.S | re.I)
_RE_BODY = re.compile(r"<body\b[^>]*\bclass\s*=\s*[\"']([^\"']*)[\"']", re.I)
_RE_DIV = re.compile(r"<(/?)div\b[^>]*>", re.I)
_RE_REAIS = re.compile(r"R\$\s*\d{1,3}(?:\.\d{3})*,\d{2}")
_RE_FIM_DO_QUADRO = re.compile(r"<section\b[^>]*\b(?:related|nearby)-batches-wrapper\b|<footer\b", re.I)
_RE_SELO = re.compile(
    r"<span\b[^>]*\bclass\s*=\s*\"((?:[^\"]*\s)?card-status(?:\s[^\"]*)?)\"[^>]*>(.*?)</span>", re.S | re.I)
_RE_TIPO = re.compile(
    r"<span\b[^>]*\bclass\s*=\s*\"(?:[^\"]*\s)?product-card-type(?:\s[^\"]*)?\"[^>]*>(.*?)</span>", re.S | re.I)
_RE_FAIXA = re.compile(
    r"<div\b[^>]*\bclass\s*=\s*\"(?:[^\"]*\s)?text-danger(?:\s[^\"]*)?\"[^>]*>(.*?)</div>", re.S | re.I)
_RE_LANCES = re.compile(r"\btitle\s*=\s*\"Lances\"[^>]*>\s*</i>\s*(\d+)", re.I)
_RE_ROTULO_E_VALOR = re.compile(r"^(.*?)(<span\b.*)$", re.S | re.I)
_RE_DEFASAGEM = re.compile(r"<div\b[^>]*\bcard-defasagem\b[^>]*>.*?</div>", re.S | re.I)
_RE_QUEBRA = re.compile(r"<br\b[^>]*>", re.I)
_RE_FORTE = re.compile(r"<strong\b[^>]*>(.*?)</strong>", re.S | re.I)
_RE_LINK = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
_RE_HREF = re.compile(r"\bhref\s*=\s*[\"']([^\"']*)[\"']", re.I)
_RE_DESTINO = re.compile(r"\bdata-url\s*=\s*[\"']([^\"']*)[\"']", re.I)
_RE_CAMINHO_DE_DOCUMENTO = re.compile(r"/lote/baixar-documento/\d+/\w+")
_RE_DESCRICAO = re.compile(r"<h2\b[^>]*>\s*Descri[^<]{0,6}\s+do\s+lote\s*</h2>\s*(<div\b[^>]*>)", re.I)
_RE_ENCERRAMENTO = re.compile(r"^Encerramento\s+(?=\d)", re.I)
_RE_COMPREI = re.compile(r"\bcomprei\.pgfn\.gov\.br\b", re.I)
# Expressões aplicadas ao texto sem acentos e em minúsculas.
_RE_ORDINAL = re.compile(r"(\d+)\s*[ªºao°]?\.?\s*(?:praca|leilao)")
_RE_SECAO_GERAL = re.compile(
    r"^(?:atencao\b.{0,12}leia atentamente|o que e o comprei|como funciona a compra|condicoes gerais\b|"
    r"duvidas frequentes|mais informacoes|procedimento para ofertar)")
_RE_SECAO_DO_LOTE = re.compile(r"^(?:descricao|onus)\b")


def _abre(classe: str) -> re.Pattern[str]:
    """Expressão do ``<div>`` que tem ``classe`` entre as suas classes (a palavra inteira); o grupo 1 traz todas."""
    return re.compile(
        rf"<div\b[^>]*\bclass\s*=\s*\"((?:[^\"]*\s)?{re.escape(classe)}(?:\s[^\"]*)?)\"[^>]*>", re.I)


_RE_QUADRO = _abre("product-info")
_RE_DETALHE = _abre("product-detail")
_RE_DATA_DO_LOTE = _abre("product-instance")
_RE_DOCUMENTOS = _abre("documents")
_RE_ADICIONAIS = _abre("additional-info")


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


def _valor(trecho: str) -> Optional[float]:
    m = _RE_REAIS.search(_texto(trecho))
    return reais(m.group(0)) if m else None


def _detalhes(trecho: str) -> dict[str, str]:
    """Os pares "rótulo, valor" do quadro (``product-detail``): rótulo sem acento, valor ainda em HTML."""
    detalhes: dict[str, str] = {}
    for m in _RE_DETALHE.finditer(trecho):
        if "product-instance" in m.group(1).split():
            continue
        par = _RE_ROTULO_E_VALOR.match(_miolo(trecho, m.start()))
        if par and _chave(_texto(par.group(1))):
            detalhes.setdefault(_chave(_texto(par.group(1))), par.group(2))
    return detalhes


def _pracas(quadro: str) -> tuple[list[PracaOficial], bool]:
    """``(datas do lote na ordem da página, se o site marca todas como passadas)``.

    A data de cada praça é a do seu encerramento. O número vem do ordinal do rótulo; a data única
    ("Encerramento do leilão") fica com 0.
    """
    pracas: list[PracaOficial] = []
    passadas: list[bool] = []
    for m in _RE_DATA_DO_LOTE.finditer(quadro):
        passadas.append("done" in m.group(1).split())
        trecho = _RE_DEFASAGEM.sub(" ", _miolo(quadro, m.start()))
        forte = _RE_FORTE.search(trecho)
        data = data_hora(_texto(forte.group(1))) if forte else None
        if data is None:
            continue
        rotulo = _texto(_RE_QUEBRA.split(trecho, maxsplit=1)[0])
        ordinal = _RE_ORDINAL.search(_chave(rotulo))
        pracas.append(PracaOficial(n=int(ordinal.group(1)) if ordinal else 0, data=data,
                                   lance_min=_valor(trecho[forte.end():]),
                                   rotulo=limpar(_RE_ENCERRAMENTO.sub("", rotulo), 40)))
    return pracas, bool(passadas) and all(passadas)


def _situacao(classes: list[str], rotulo: str, faixa: str,
              todas_passadas: bool) -> tuple[Optional[str], Optional[str]]:
    """``(situação, aviso)`` pelo selo do lote. Sinais que se desmentem deixam a situação vazia."""
    pela_classe = next((_SITUACAO_DA_CLASSE[c] for c in classes if c in _SITUACAO_DA_CLASSE), None)
    pelo_rotulo = (_SITUACAO_DO_ROTULO.get(_chave(rotulo)) or situacao_do_rotulo(rotulo)) if rotulo else None
    if pela_classe is None and pelo_rotulo is None:
        return None, AVISO_SEM_SITUACAO
    if len({s in SITUACOES_ABERTAS for s in (pela_classe, pelo_rotulo) if s is not None}) > 1:
        return None, AVISO_SITUACAO_CONTRADITORIA
    situacao = pelo_rotulo or pela_classe
    if situacao in SITUACOES_ABERTAS:
        # A faixa vermelha ("Finalizado") toma o lugar da contagem regressiva quando o lote fecha.
        if situacao_do_rotulo(faixa) not in (None, *SITUACOES_ABERTAS) or todas_passadas:
            return None, AVISO_SITUACAO_CONTRADITORIA
    return situacao, None


def _descricao(trecho: str) -> list[str]:
    """As linhas da descrição que falam do lote, sem as seções de regras gerais do mesmo campo."""
    linhas: list[str] = []
    geral = False
    for linha in texto_visivel(trecho, linhas=True).split("\n"):
        chave = _chave(linha)
        if not chave:
            continue
        if _RE_SECAO_GERAL.match(chave):
            geral = True
        elif geral and _RE_SECAO_DO_LOTE.match(chave):
            geral = False
        if not geral:
            linhas.append(linha.strip())
    return linhas


def _caminho_reservado(codigo: str) -> str:
    """O caminho que o link com login guarda em base64 ("" se não for um documento do lote)."""
    try:
        caminho = base64.b64decode(codigo, validate=True).decode("ascii")
    except ValueError:
        return ""
    return caminho if _RE_CAMINHO_DE_DOCUMENTO.fullmatch(caminho) else ""


def _documentos(quadro: str, url: str) -> list[DocumentoOficial]:
    documentos: list[DocumentoOficial] = []
    for atributos, rotulo in _RE_LINK.findall(_bloco(quadro, _RE_DOCUMENTOS)):
        reservado = _RE_DESTINO.search(atributos)
        href = _RE_HREF.search(atributos)
        if reservado:
            caminho = _caminho_reservado(reservado.group(1))
            doc = documento(f"{_texto(rotulo)} {NOTA_DE_LOGIN}", caminho, url) if caminho else None
        else:
            doc = documento(rotulo, href.group(1), url) if href and not href.group(1).startswith("#") else None
        if doc is not None:
            documentos.append(doc)
    return sem_repetir(documentos)


class _Leitor:
    nome = "Grupo Lance"
    hosts = ("www.grupolance.com.br", "grupolance.com.br")

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        corpo = _RE_RUIDO.sub(" ", pagina or "")
        m = _RE_BODY.search(corpo)
        if m is None or "page-auction-batch" not in m.group(1).split():
            raise PaginaIlegivel("não é página de lote (o body não traz page-auction-batch)")
        inicio = _RE_QUADRO.search(corpo)
        if inicio is None:
            raise PaginaIlegivel("página de lote sem o quadro do lote (product-info)")
        fim = _RE_FIM_DO_QUADRO.search(corpo, inicio.end())
        quadro = corpo[inicio.start():fim.start() if fim else len(corpo)]
        cabeca = _miolo(quadro, 0)
        documentos = _RE_DOCUMENTOS.search(quadro)
        topo = quadro[:documentos.start()] if documentos else quadro

        pracas, todas_passadas = _pracas(topo)
        selo = _RE_SELO.search(cabeca)
        rotulo = limpar(_texto(selo.group(2)), 60) if selo else ""
        faixa = _RE_FAIXA.search(topo)
        situacao, aviso = _situacao(selo.group(1).split() if selo else [], rotulo,
                                    limpar(_texto(faixa.group(1)), 60) if faixa else "", todas_passadas)
        avisos = [aviso] if aviso else []
        if not pracas and (situacao is None or situacao in SITUACOES_ABERTAS):
            avisos.append(AVISO_SEM_DATAS)

        md = _RE_DESCRICAO.search(corpo)
        campo = _miolo(corpo, md.start(1)) if md else ""
        linhas = _descricao(campo)
        if not linhas:
            avisos.append(AVISO_SEM_DESCRICAO)
        notas = [AVISO_LANCE_EM_OUTRO_SITE] if _RE_COMPREI.search(_texto(campo)) else []

        detalhes = _detalhes(topo)
        lances = _RE_LANCES.search(topo)
        atual = detalhes.get("valor atual", "")
        houve_lance = (lances is not None and int(lances.group(1)) > 0) or "fa-gavel" in atual
        tipo = _RE_TIPO.search(cabeca)
        processo = _detalhes(_bloco(quadro, _RE_ADICIONAIS)).get("processo", "")

        return PaginaOficial(
            site=self.nome,
            situacao=situacao,
            situacao_texto=rotulo,
            modalidade_texto=limpar(_texto(tipo.group(1)), 40) if tipo else "",
            pracas=pracas,
            lance_atual=_valor(atual) if houve_lance else None,
            avaliacao=_valor(detalhes.get("valor de avaliacao", "")),
            processo=processo_cnj(_texto(processo)),
            descricao=descricao_limpa(" ".join(linhas)),
            documentos=_documentos(quadro, url or ENDERECO_DO_SITE),
            avisos=avisos,
            notas=notas,
        )


LEITOR = _Leitor()
