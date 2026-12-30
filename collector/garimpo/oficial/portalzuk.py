"""Leitor da página oficial de lote do Portal Zuk (``www.portalzuk.com.br``).

A página vem pronta do servidor. O que é do lote fica entre ``property-main-content`` e
``property-more`` ("Veja também", com cartões de outros lotes). Depois vêm os modais: o histórico de
alterações, com versões antigas do texto, e formulários com valores de exemplo. O leitor só olha o
miolo e, dentro dele, só os blocos que conhece (conferidos em páginas reais):

- ``card-action``, o quadro do leilão: "Encerra em ...", a lista de datas (``card-action-items``, com
  "1º Leilão" e "2º Leilão" ou uma linha só, "Data") e a situação. Lote aberto tem o botão
  "Participar do leilão". Lote fechado troca o botão por "Este leilão já foi encerrado." e, se foi
  vendido, "Este lote já foi vendido.". Há ainda o lote cujo leilão terminou e que segue recebendo
  propostas ("Este leilão já foi encerrado, mas ainda aceita propostas"): ele continua à venda;
- o mesmo quadro, na venda por proposta, é um formulário ("Envio de Proposta") com o valor de
  avaliação e o menor valor que o formulário aceita;
- ``box-action``: "Maior lance até agora";
- ``property-info``: "Descrição do imóvel" (com a matrícula e o processo) e "Observações";
- ``property-documents-item``: os documentos. Os que pedem cadastro no site vêm sem endereço.

A página não diz a hora em que foi montada: a situação sai só dos rótulos e botões do quadro.
"""
from __future__ import annotations

import html as _html
import re
from typing import Optional

from ..texto import limpar, sem_acento
from .base import (DocumentoOficial, PaginaIlegivel, PaginaOficial, PracaOficial, data_hora, descricao_limpa,
                   documento, processo_cnj, reais, sem_repetir, situacao_do_rotulo, texto_visivel)

_INICIO = 'class="property-main-content"'
# O que vier primeiro encerra o miolo: outros lotes, histórico de alterações, modais, rodapé.
_FINS = ('class="property-more"', 'class="atualizacao', 'id="modalLogin"', "<footer")
_FINS_DO_QUADRO = ('class="property-featured-items"', 'class="property-status', '<h3 class="property-info-title"')

_RE_QUADRO = re.compile(r'<div class="card-action(?:\s[^"]*)?"', re.I)
_RE_TITULO_DO_QUADRO = re.compile(r'<div class="card-action-header-title"[^>]*>(.*?)</div>', re.S | re.I)
_RE_DICA = re.compile(r'<span class="tooltip-text"[^>]*>(.*?)</span>', re.S | re.I)
_RE_LISTA = re.compile(r'<ul class="card-action-items"[^>]*>(.*?)</ul>', re.S | re.I)
_RE_ITEM_TEXTO = re.compile(r'<span class="card-action-item-text[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
_RE_ITEM_DATA = re.compile(r'<span class="card-action-item-date[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
_RE_FECHADO = re.compile(r'<span class="card-action-closed-label[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
_RE_FECHADO_COM_PROPOSTA = re.compile(r'<span class="card-action-closed-bids-label[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
_RE_MAIOR_LANCE = re.compile(r'id="maior-lance-vlr"[^>]*>(.*?)</span>', re.S | re.I)
_RE_VALOR = re.compile(r"R\$\s*(\d[\d.]*(?:,\d{1,2})?)")
_RE_NUMERO_DO_LEILAO = re.compile(r"(\d+)\s*[ºª°oa]?\.?\s*(?:leil[ãa]o|pra[çc]a)", re.I)
_RE_DICA_DO_ENCERRAMENTO = re.compile(
    r"em\s+(?:(\d+)\s*[ºª°o]\s*)?leil[ãa]o\s+pelo\s+valor\s+de\s+R\$\s*(\d[\d.]*(?:,\d{1,2})?)", re.I)
_RE_AVALIACAO = re.compile(r"valor\s+d[ae]\s+avalia[çc][ãa]o\s*:?\s*R\$\s*(\d[\d.]*(?:,\d{1,2})?)", re.I)
_RE_MINIMO_DA_PROPOSTA = (
    re.compile(r'<input\b[^>]*\bname="vlr_min_prop"[^>]*\bvalue="([^"]*)"', re.I),
    re.compile(r'<input\b[^>]*\bvalue="([^"]*)"[^>]*\bname="vlr_min_prop"', re.I),
    re.compile(r'<input\b[^>]*\bid="proposta"[^>]*\bdata-min="([^"]*)"', re.I),
    re.compile(r'<input\b[^>]*\bdata-min="([^"]*)"[^>]*\bid="proposta"', re.I),
)
_RE_COMITENTE = re.compile(r'href="https://www\.portalzuk\.com\.br/leilao-de-imoveis/v/([a-z0-9-]+)', re.I)
_RE_H1 = re.compile(r'<h1 class="title"[^>]*>(.*?)</h1>', re.S | re.I)
_RE_SECAO = re.compile(r'<h3 class="property-info-title"[^>]*>(.*?)</h3>', re.S | re.I)
_RE_PARAGRAFO = re.compile(r'<p class="property-hide-show"[^>]*>(.*?)</p>', re.S | re.I)
_RE_VER_MAIS = re.compile(r'<a\b[^>]*class="btn-oculta-mostra"[^>]*>.*?</a>', re.S | re.I)
_RE_MATRICULA = re.compile(r'<p\b[^>]*\bid="itens_matricula"[^>]*>(.*?)</p>', re.S | re.I)
_RE_PROCESSO = re.compile(r'<p\b[^>]*\bid="itens_processo"[^>]*>(.*?)</p>', re.S | re.I)
_RE_DESTAQUE = re.compile(r'<span class="property-featured-item-label"[^>]*>(.*?)</span>\s*'
                          r'<span\s+class="property-featured-item-value"[^>]*>(.*?)</span>', re.S | re.I)
_RE_OCUPACAO = re.compile(r'<span class="property-status-title"[^>]*>(.*?)</span>', re.S | re.I)
_RE_DOCUMENTO = re.compile(r'<a\b([^>]*\bclass="property-documents-item[^"]*"[^>]*)>(.*?)</a>', re.S | re.I)
_RE_ROTULO_DO_DOCUMENTO = re.compile(r'<span class="property-documents-item-label"[^>]*>(.*?)</span>', re.S | re.I)
_RE_HREF = re.compile(r'\bhref\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', re.I)
# Notas iguais em todo lote judicial do site (tese do STJ, provimento do CNJ): regra geral, não descrição.
_RE_NOTAS_GERAIS = re.compile(r"(?:^|\n)\s*NOTAS:\s*\n(?=[\s\S]{0,300}?(?:TEMA\s+[\d.]+/\d{4}|PROVIMENTO\s+CNJ))")

_TEXTO_DA_PROPOSTA = "Envio de Proposta"
_AVISO_SEM_QUADRO = "A página não traz o quadro do leilão: data, valor e situação não foram lidos."
_AVISO_PROPOSTAS = ("O leilão terminou e o lote segue recebendo propostas. A página não diz o valor mínimo "
                    "delas: o valor mostrado é o lance do leilão.")


def _texto(trecho: str) -> str:
    return texto_visivel(trecho or "")


def _frase(texto: str) -> str:
    return texto if texto.endswith((".", "!", "?")) else texto + "."


def _rotulo(trecho: str) -> str:
    """Rótulo curto da página, sem o espaço que sobra antes da pontuação quando há negrito no meio."""
    return limpar(re.sub(r"\s+([,.;:!?])", r"\1", _texto(trecho)), 80)


def _miolo(pagina: str) -> str:
    a = pagina.find(_INICIO)
    if a < 0:
        raise PaginaIlegivel("sem o bloco do lote (property-main-content)")
    fins = [p for p in (pagina.find(marca, a) for marca in _FINS) if p > 0]
    return pagina[a:min(fins)] if fins else pagina[a:]


def _quadro(miolo: str) -> str:
    """O quadro do leilão (``card-action`` e ``box-action``), sem o resto da página."""
    m = _RE_QUADRO.search(miolo)
    if not m:
        return ""
    fins = [p for p in (miolo.find(marca, m.start()) for marca in _FINS_DO_QUADRO) if p > 0]
    return miolo[m.start():min(fins)] if fins else miolo[m.start():]


def _secoes(miolo: str) -> dict[str, str]:
    """``{título sem acento: HTML da seção}`` das seções ``property-info`` do lote."""
    secoes: dict[str, str] = {}
    marcas = list(_RE_SECAO.finditer(miolo))
    for i, m in enumerate(marcas):
        fim = marcas[i + 1].start() if i + 1 < len(marcas) else len(miolo)
        secoes.setdefault(sem_acento(_texto(m.group(1))), miolo[m.end():fim])
    return secoes


def _secao(secoes: dict[str, str], comeco: str) -> str:
    return next((corpo for titulo, corpo in secoes.items() if titulo.startswith(comeco)), "")


def _paragrafo(secao: str) -> str:
    """O texto da seção com as quebras de linha, inclusive a parte que a página esconde atrás de "Ver mais"."""
    m = _RE_PARAGRAFO.search(secao)
    return texto_visivel(_RE_VER_MAIS.sub(" ", m.group(1)), linhas=True) if m else ""


def _linhas_de_data(quadro: str) -> list[tuple[str, str, Optional[float]]]:
    """``(rótulo, texto da data, valor)`` de cada linha da lista de datas do quadro."""
    lista = _RE_LISTA.search(quadro)
    linhas = []
    for item in re.split(r"<li\b", lista.group(1), flags=re.I)[1:] if lista else []:
        data = _RE_ITEM_DATA.search(item)
        if not data:
            continue  # a primeira linha só diz "Lance mínimo:" ou "Lance inicial:"
        rotulo = _RE_ITEM_TEXTO.search(item)
        valor = _RE_VALOR.search(_texto(item[data.end():]))
        linhas.append((_texto(rotulo.group(1)) if rotulo else "", _texto(data.group(1)),
                       reais(valor.group(1)) if valor else None))
    return linhas


def _pracas(quadro: str) -> list[PracaOficial]:
    linhas = _linhas_de_data(quadro)
    pracas = []
    for posicao, (rotulo, quando, valor) in enumerate(linhas, start=1):
        numero = _RE_NUMERO_DO_LEILAO.search(rotulo)
        if numero:
            n = int(numero.group(1))
        elif len(linhas) == 1:
            n = 0
        else:
            n = posicao
        if sem_acento(rotulo) in ("", "data"):  # "Data" é o cabeçalho da linha, não o nome do leilão
            rotulo = "Leilão"
        pracas.append(PracaOficial(n=n, data=data_hora(quando), lance_min=valor, rotulo=limpar(rotulo, 40)))
    if pracas:
        return pracas

    # Lote vendido: a lista some e ficam "Encerra em ..." e a dica "Em 2º leilão pelo valor de R$ ...".
    titulo = _RE_TITULO_DO_QUADRO.search(quadro)
    titulo = _texto(titulo.group(1)) if titulo else ""
    if not sem_acento(titulo).startswith("encerra"):
        return []
    dica = _RE_DICA.search(quadro)
    dica = _RE_DICA_DO_ENCERRAMENTO.search(_texto(dica.group(1))) if dica else None
    data = data_hora(titulo)
    if data is None and dica is None:
        return []
    n = int(dica.group(1)) if dica and dica.group(1) else 0
    return [PracaOficial(n=n, data=data, lance_min=reais(dica.group(2)) if dica else None,
                         rotulo=f"{n}º Leilão" if n else "Leilão")]


def _minimo_da_proposta(quadro: str) -> tuple[Optional[float], bool]:
    """``(menor valor que o formulário de proposta aceita, os campos discordam?)``."""
    valores = {v for v in (reais(m.group(1)) for padrao in _RE_MINIMO_DA_PROPOSTA for m in padrao.finditer(quadro))
               if v is not None}
    return (valores.pop(), False) if len(valores) == 1 else (None, bool(valores))


def _situacao(quadro: str, por_proposta: bool) -> tuple[Optional[str], str, bool]:
    """``(situação, rótulo da página, o lote segue recebendo propostas?)`` pelos rótulos do quadro."""
    fechados = [_rotulo(t) for t in _RE_FECHADO.findall(quadro)]
    com_proposta = [_rotulo(t) for t in _RE_FECHADO_COM_PROPOSTA.findall(quadro)]
    com_proposta += [t for t in fechados if "aceita proposta" in sem_acento(t)]
    fechados = [t for t in fechados if t and "aceita proposta" not in sem_acento(t)]

    lidos = [(situacao_do_rotulo(t), t) for t in fechados]
    finais = [(s, t) for s, t in lidos if s in ("suspenso", "cancelado", "sem_lance", "arrematado")]
    if len({s for s, _ in finais}) > 1:
        return None, "", False
    if finais:
        return finais[0][0], finais[0][1], False
    if com_proposta and com_proposta[0]:
        return "aberto", com_proposta[0], True
    encerrados = [t for s, t in lidos if s == "encerrado"]
    if encerrados:
        return "encerrado", encerrados[0], False
    if fechados:
        return None, "", False  # rótulo de lote fechado que o leitor não conhece
    if por_proposta:
        return "aberto", _TEXTO_DA_PROPOSTA, False
    if re.search(r'\bid="btn_participar"', quadro, re.I):
        return "aberto", "", False
    return None, "", False


def _modalidade(miolo: str, quadro: str, por_proposta: bool, tem_datas: bool) -> str:
    if por_proposta:
        return _TEXTO_DA_PROPOSTA
    comitente = _RE_COMITENTE.search(quadro)
    partes = comitente.group(1).lower().split("-") if comitente else []
    if "extrajudicial" in partes:
        return "Leilão extrajudicial"
    if "judicial" in partes:
        return "Leilão judicial"
    h1 = _RE_H1.search(miolo)
    if tem_datas or (h1 and sem_acento(_texto(h1.group(1))).endswith("em leilao")):
        return "Leilão"
    return ""


def _descricao(miolo: str, secoes: dict[str, str]) -> str:
    """Descrição, matrícula, processo, metragens, ocupação e observações do lote, nesta ordem."""
    da_descricao = _secao(secoes, "descricao")
    partes = [_paragrafo(da_descricao)]
    matricula = _RE_MATRICULA.search(da_descricao)
    if matricula and _texto(matricula.group(1)):
        partes.append(_frase("Matrícula do imóvel: " + _texto(matricula.group(1))))
    processo = _RE_PROCESSO.search(da_descricao)
    if processo and _texto(processo.group(1)):
        partes.append(_frase("Processo: " + _texto(processo.group(1))))
    for rotulo, valor in _RE_DESTAQUE.findall(miolo):
        if _texto(rotulo) and _texto(valor):
            partes.append(_frase(f"{_texto(rotulo)}: {_texto(valor)}"))
    ocupacao = _RE_OCUPACAO.search(miolo)
    if ocupacao and _texto(ocupacao.group(1)):
        partes.append(_frase(_texto(ocupacao.group(1))))
    observacoes = _paragrafo(_secao(secoes, "observac"))
    gerais = _RE_NOTAS_GERAIS.search(observacoes)
    if gerais:
        observacoes = observacoes[:gerais.start()]
    if observacoes.strip():
        partes.append("Observações: " + observacoes.strip())
    return descricao_limpa("\n".join(p for p in partes if p))


def _documentos(miolo: str, url: str) -> tuple[list[DocumentoOficial], list[str]]:
    """``(documentos com endereço, rótulos dos que só abrem com cadastro)``."""
    documentos, com_cadastro = [], []
    for atributos, corpo in _RE_DOCUMENTO.findall(miolo):
        rotulo = _RE_ROTULO_DO_DOCUMENTO.search(corpo)
        rotulo = limpar(_texto(rotulo.group(1) if rotulo else corpo), 80)
        href = _RE_HREF.search(atributos)
        endereco = _html.unescape((href.group(1) or href.group(2) or "") if href else "").strip()
        if not endereco or endereco.startswith(("#", "javascript:")):
            if rotulo:
                com_cadastro.append(rotulo)
            continue
        doc = documento(rotulo, endereco, url)
        if doc is not None:
            documentos.append(doc)
    return sem_repetir(documentos), com_cadastro


class _Leitor:
    nome = "Portal Zuk"
    hosts = ("www.portalzuk.com.br",)

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        miolo = _miolo(pagina)
        quadro = _quadro(miolo)
        secoes = _secoes(miolo)
        if not quadro and not _secao(secoes, "descricao"):
            raise PaginaIlegivel("sem o quadro do leilão e sem a descrição do lote")

        avisos: list[str] = []
        por_proposta = bool(re.search(r'\bid="formulario_proposta_venda"', quadro, re.I))
        pracas = _pracas(quadro)
        situacao, situacao_texto, aceita_propostas = _situacao(quadro, por_proposta)
        if not quadro:
            avisos.append(_AVISO_SEM_QUADRO)
        elif situacao is None:
            avisos.append("A página não deixa clara a situação do lote.")

        avaliacao = None
        if por_proposta:
            achada = _RE_AVALIACAO.search(_texto(quadro))
            avaliacao = reais(achada.group(1)) if achada else None
            minimo, discordam = _minimo_da_proposta(quadro)
            if minimo is not None:
                pracas.append(PracaOficial(n=0, data=None, lance_min=minimo, rotulo=_TEXTO_DA_PROPOSTA))
            else:
                avisos.append("O formulário de proposta traz valores mínimos diferentes: nenhum foi usado." if discordam
                              else "A página não informa o valor mínimo da proposta.")
        elif aceita_propostas:
            valores = [p.lance_min for p in pracas if p.lance_min is not None]
            if valores:
                if len(pracas) == 1 and pracas[0].n == 0:
                    pracas[0].n = 1
                pracas.append(PracaOficial(n=0, data=None, lance_min=valores[-1], rotulo="Propostas"))
                avisos.append(_AVISO_PROPOSTAS)
        elif quadro and not pracas:
            avisos.append("A página não traz a data nem o valor do leilão.")

        maior = _RE_MAIOR_LANCE.search(quadro)
        processo = _RE_PROCESSO.search(_secao(secoes, "descricao"))
        descricao = _descricao(miolo, secoes)
        if not descricao:
            avisos.append("A página não traz a descrição do imóvel.")
        documentos, com_cadastro = _documentos(miolo, url)
        notas: list[str] = []
        if com_cadastro:
            notas.append(limpar("Só abrem com cadastro no site: " + ", ".join(dict.fromkeys(com_cadastro)) + ".", 160))
        if not por_proposta and not any(d.tipo == "edital" for d in documentos):
            notas.append("A página não traz o edital do leilão.")

        return PaginaOficial(
            site=self.nome,
            situacao=situacao,
            situacao_texto=situacao_texto,
            modalidade_texto=_modalidade(miolo, quadro, por_proposta, bool(pracas)),
            pracas=pracas,
            lance_atual=reais(_texto(maior.group(1))) if maior else None,
            avaliacao=avaliacao,
            processo=processo_cnj(_texto(processo.group(1))) if processo else None,
            descricao=descricao,
            documentos=documentos,
            avisos=avisos,
            notas=notas,
        )


LEITOR = _Leitor()
