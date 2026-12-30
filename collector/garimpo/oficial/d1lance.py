"""Leitor da página de lote da D1 Lance (d1lance.com.br).

O que a página traz e onde (conferido em páginas reais de lote aguardando início, em venda direta,
arrematado, encerrado sem lances, encerrado com propostas em análise e suspenso):

- cartão do lote (``div.card``), repetido na coluna e na lateral. Dentro dele o bloco
  ``contador_horas_lote`` traz, em atributos, o número do lote (``data-loteid``), o estado
  (``data-statuslote``: AGUARDANDO_INICIO, INICIADO, ARREMATADO, ENCERRADO, SUSPENSO) e as praças
  (``data-pracas``: nome, valor, início e término). O cartão repete o estado em uma classe
  (``aguardando``, ``aberto``, ``arrematado``, ``finalizado``, ``suspenso``) e mostra as mesmas praças por
  extenso ("1º Leilão", "2º Leilão", "Leilão Único"). A data de cada praça é o término dela;
- a página traz cartões de OUTROS lotes ("Você também pode gostar"), com os mesmos atributos. Por isso
  o cartão é escolhido pelo número do lote, que vem do endereço;
- lote encerrado sem lance mostra "Leilão sem lances"; se a venda segue por proposta, um quadro ao lado
  do cartão diz "Propostas em análise", e aí o lote ainda pode ser vendido;
- venda direta: o cartão mostra "Valor sugerido" e "Propostas até", sem linhas de leilão;
- "Descrição": texto do lote em seções ("O que está à venda", "Pontos de atenção", "Descrição da
  matrícula"). O que vem de "Avisos importantes" em diante é regra geral e fica de fora;
- "Informações": número do processo, comarca e partes;
- "Documentos": botões sem endereço (o arquivo é entregue por um programa do site). Sem link direto, o
  leitor não devolve documentos.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..texto import limpar, sem_acento
from .base import (PaginaIlegivel, PaginaOficial, PracaOficial, data_iso, descricao_limpa, processo_cnj, reais,
                   texto_visivel)

# Estado do lote no atributo do site, a classe que o cartão recebe nesse estado e a situação.
_ESTADOS = {
    "AGUARDANDO_INICIO": ("aguardando", "em_breve"),
    "INICIADO": ("aberto", "aberto"),
    "ARREMATADO": ("arrematado", "arrematado"),
    "ENCERRADO": ("finalizado", "encerrado"),
    "SUSPENSO": ("suspenso", "suspenso"),
}
_CLASSES_DE_ESTADO = frozenset(classe for classe, _ in _ESTADOS.values())
_ORDEM = {"primeira": 1, "segunda": 2, "terceira": 3, "quarta": 4}
_RE_ID_DO_LOTE = re.compile(r"/lote/(?:[^/?#]+/)?(\d+)/?$")
_RE_ROTULO_DE_PRACA = re.compile(r"^(?:\d+\s*[ºª°o]?\s*(?:leilao|praca)|leilao unico|praca unica)$")
_RE_AVALIACAO = re.compile(r"^avaliacao\s*:\s*(r\$\s*\d[\d.]*(?:,\d{1,2})?)")
_RE_LANCE_DADO = re.compile(r"lance atual|maior lance|ultimo lance")
# Onde começam as regras gerais dentro da descrição (texto sem acento, em minúsculas).
_FIM_DA_DESCRICAO = ("avisos importantes", "como funciona esta venda direta",
                     "aquele que tentar fraudar a arrematacao")
AVISO_SEM_SITUACAO = "A página do leiloeiro não deixa clara a situação do lote."
AVISO_SITUACAO_CONTRADITORIA = "A página do leiloeiro traz sinais contraditórios sobre a situação do lote."
AVISO_SEM_PRACAS = "A página do leiloeiro não mostra as datas do leilão."
AVISO_SEM_DESCRICAO = "A página do leiloeiro não traz a descrição do lote."
AVISO_DOCUMENTOS_SEM_LINK = "A página do leiloeiro lista os documentos do lote, mas sem link direto para eles."


def _texto(no: Any, limite: int = 200) -> str:
    return limpar(no.get_text(" "), limite) if no is not None else ""


def _id_do_lote(endereco: str) -> Optional[str]:
    m = _RE_ID_DO_LOTE.search(urlsplit(endereco or "").path)
    return m.group(1) if m else None


def _cartao_do_lote(sopa: BeautifulSoup, url: str) -> tuple[Any, Any]:
    """O bloco de dados do lote da página e o cartão que o contém."""
    canonico = sopa.select_one('link[rel="canonical"]')
    pedido, devolvido = _id_do_lote(url), _id_do_lote(canonico.get("href") or "" if canonico else "")
    if pedido and devolvido and pedido != devolvido:
        raise PaginaIlegivel("a página devolvida é de outro lote")
    lote = pedido or devolvido
    if not lote:
        raise PaginaIlegivel("o endereço não traz o número do lote")
    for dados in sopa.select("div.contador_horas_lote"):
        cartao = dados.find_parent("div", class_="card")
        if dados.get("data-loteid") == lote and cartao is not None:
            return dados, cartao
    raise PaginaIlegivel("a página não traz o cartão do lote")


def _rotulos(cartao: Any, quantas: int) -> list[str]:
    """Os nomes que o cartão dá às praças; lista vazia quando não há um nome para cada uma."""
    nomes = [_texto(no, 40) for no in cartao.find_all("strong")
             if _RE_ROTULO_DE_PRACA.match(sem_acento(_texto(no, 40)))]
    if len(nomes) == quantas:
        return nomes
    caixa = cartao.select_one("div.vd-caixa")
    if quantas == 1 and caixa is not None and "propostas ate" in sem_acento(_texto(caixa, 400)):
        return ["Propostas até"]
    return []


def _pracas(dados: Any, cartao: Any) -> list[PracaOficial]:
    try:
        brutas = json.loads(dados.get("data-pracas") or "[]")
    except ValueError:
        return []
    brutas = [p for p in brutas if isinstance(p, dict)] if isinstance(brutas, list) else []
    rotulos = _rotulos(cartao, len(brutas))
    pracas: list[PracaOficial] = []
    for i, bruta in enumerate(brutas):
        quando = data_iso(bruta.get("termino"))  # hora e minuto, como a tela mostra
        valor = reais(bruta.get("valor"))
        if quando is None and valor is None:
            continue
        n = 0 if len(brutas) == 1 else _ORDEM.get(str(bruta.get("nome") or "").strip().lower(), i + 1)
        pracas.append(PracaOficial(n=n, data=quando, lance_min=valor, rotulo=rotulos[i] if rotulos else ""))
    return pracas


def _rotulo_do_valor(cartao: Any) -> str:
    """O texto que acompanha o valor no cartão: "Lance inicial:", "Leilão sem lances"."""
    valor = cartao.select_one("strong.valor_para_lance_no_card")
    rotulo = valor.parent.find_previous_sibling("span") if valor is not None and valor.parent is not None else None
    return _texto(rotulo, 60)


def _situacao(dados: Any, cartao: Any) -> tuple[Optional[str], str, Optional[str]]:
    """``(situação, rótulo como a página escreve, aviso)``."""
    estado = (dados.get("data-statuslote") or "").strip().upper()
    cronometro = _texto(cartao.select_one("span.titulo_cronometro"), 60).strip(" :")
    do_cartao = [c for c in cartao.get("class") or [] if c in _CLASSES_DE_ESTADO]
    if estado not in _ESTADOS:
        return None, cronometro or estado.replace("_", " ").capitalize(), AVISO_SEM_SITUACAO
    classe, situacao = _ESTADOS[estado]
    if do_cartao and classe not in do_cartao:
        return None, cronometro, AVISO_SITUACAO_CONTRADITORIA
    rotulo = cronometro
    if situacao == "arrematado":
        resultado = cartao.select_one("div.resultado-arrematado")
        primeira = resultado.find(["span", "div"]) if resultado is not None else None
        rotulo = _texto(primeira, 60) or rotulo
    elif situacao == "encerrado":
        coluna = cartao.parent if cartao.parent is not None else cartao
        propostas = _texto(coluna.select_one("div.ppe-caixa .ppe-texto"), 60)
        sem_lances = _rotulo_do_valor(cartao)
        if propostas:
            rotulo = propostas  # sem lance, mas a venda segue por proposta: o lote ainda pode sair
        elif "sem lance" in sem_acento(sem_lances):
            situacao, rotulo = "sem_lance", sem_lances.strip(" :")
    return situacao, rotulo, None


def _lance_atual(dados: Any, cartao: Any) -> Optional[float]:
    """O maior lance, só quando o cartão diz com todas as letras que o valor mostrado é um lance dado."""
    try:
        lances = int(dados.get("data-quantidadelances") or 0)
    except ValueError:
        lances = 0
    if lances <= 0 or not _RE_LANCE_DADO.search(sem_acento(_rotulo_do_valor(cartao))):
        return None
    return reais(_texto(cartao.select_one("strong.valor_para_lance_no_card"), 40))


def _secao(sopa: BeautifulSoup, titulo: str) -> Any:
    """A seção recolhível da página ("Descrição", "Informações", "Documentos") pelo título."""
    for secao in sopa.find_all("details"):
        if sem_acento(_texto(secao.find("summary"), 60)) == titulo:
            return secao
    return None


def _linhas_da_descricao(sopa: BeautifulSoup) -> list[str]:
    secao = _secao(sopa, "descricao")
    editor = (secao or sopa).select_one("div.conteudo-editor")
    if editor is None:
        return []
    linhas: list[str] = []
    for linha in texto_visivel(str(editor), linhas=True).split("\n"):
        chave = sem_acento(linha).lstrip("-• ").strip()
        if chave.startswith(_FIM_DA_DESCRICAO):
            break
        if linha.strip():
            linhas.append(linha.strip())
    return linhas


def _informacoes(sopa: BeautifulSoup) -> dict[str, str]:
    campos: dict[str, str] = {}
    secao = _secao(sopa, "informacoes")
    for item in secao.find_all("li") if secao is not None else []:
        rotulo = item.find("span")
        valor = item.find("strong")
        if rotulo is not None and valor is not None:
            campos.setdefault(sem_acento(_texto(rotulo, 60)).strip(" :"), _texto(valor, 400))
    return campos


class _Leitor:
    nome = "D1 Lance"
    hosts = ("d1lance.com.br", "www.d1lance.com.br")

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        sopa = BeautifulSoup(pagina or "", "lxml")
        dados, cartao = _cartao_do_lote(sopa, url)
        avisos: list[str] = []
        notas: list[str] = []

        situacao, rotulo, aviso = _situacao(dados, cartao)
        if aviso:
            avisos.append(aviso)
        pracas = _pracas(dados, cartao)
        if not pracas:
            avisos.append(AVISO_SEM_PRACAS)

        linhas = _linhas_da_descricao(sopa)
        if not linhas:
            avisos.append(AVISO_SEM_DESCRICAO)
        avaliada = next((m.group(1) for m in map(_RE_AVALIACAO.match, map(sem_acento, linhas)) if m), None)
        secao = _secao(sopa, "documentos")
        if secao is not None and secao.select_one("a.download_documento_lote") is not None:
            notas.append(AVISO_DOCUMENTOS_SEM_LINK)

        return PaginaOficial(
            site=self.nome,
            situacao=situacao,
            situacao_texto=rotulo,
            modalidade_texto=_texto(cartao.select_one("span.text-\\[10px\\]"), 40).title(),
            pracas=pracas,
            lance_atual=_lance_atual(dados, cartao),
            avaliacao=reais(avaliada) if avaliada else None,
            processo=processo_cnj(_informacoes(sopa).get("numero do processo")),
            descricao=descricao_limpa("\n".join(linhas)),
            avisos=avisos,
            notas=notas,
        )


LEITOR = _Leitor()
