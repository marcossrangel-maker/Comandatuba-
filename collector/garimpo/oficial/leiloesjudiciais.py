"""Leitor da página de lote do Leilões Judiciais (www.leiloesjudiciais.com.br).

A página é feita com Nuxt e traz, no bloco ``__NUXT_DATA__``, os mesmos dados que desenha na tela: o
leilão (com a agenda de etapas) e o lote (descrição, valores, situação e anexos). O leitor tira desse
bloco o que a tela não tem por extenso (a hora exata de cada etapa, qual delas está em curso, o
endereço dos anexos) e, da caixa de valores da própria tela, o que a pessoa lê: a situação do lote, a
avaliação e o lance mínimo.

Particularidades do site:

- a agenda mistura etapas de nomes diferentes ("1º Encerramento", "2º Encerramento", "1º Ciclo"...),
  inclusive as que já passaram; a página só dá valor para a etapa em curso ("Lance mínimo atual") e,
  às vezes, para a seguinte ("L.Mín (Próxima Etapa)"). As demais ficam sem valor;
- a situação que vale é a do lote ("Excluido" em um leilão "Aberto para Lances"), não a do leilão;
- os anexos do lote são botões sem endereço na tela: o endereço só existe no bloco de dados. Os anexos
  do leilão (modelo de proposta, contrato de adesão) não são do lote e ficam de fora;
- o número do processo vem na descrição, sempre anunciado por "Proc.". Outro número de processo citado
  no texto (uma ação que pesa sobre o imóvel, por exemplo) não é o processo do leilão.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..modelo import BRT
from ..texto import limpar, sem_acento
from .base import (DocumentoOficial, PaginaIlegivel, PaginaOficial, PracaOficial, data_hora, descricao_limpa,
                   documento, json_embutido, processo_cnj, reais, sem_repetir, situacao_do_rotulo, texto_visivel)

# Envelopes que o Nuxt põe em volta dos dados: só o conteúdo interessa.
_ENVELOPES = frozenset({"Reactive", "ShallowReactive", "Ref", "ShallowRef", "EmptyRef", "EmptyShallowRef"})
_NIVEL_MAXIMO = 40
_RE_ENDERECO = re.compile(r"/lote/(\d+)/(\d+)")
_RE_INSTANTE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2})?(?:\.\d+)?\s*(?:([+-])(\d{2})(?::?(\d{2}))?)?$")
_RE_VALOR = re.compile(r"R\$\s*\d[\d.]*(?:,\d{1,2})?")
_RE_PROCESSO = re.compile(
    r"\bproc(?:esso)?\b\.?\s*(?:n\s*[.ºo°]*\s*)?:?\s*(\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4})(?!\d)", re.I)
_FECHADAS = ("encerrado", "arrematado", "sem_lance", "suspenso", "cancelado")
# A cor que o site dá ao rótulo do lote, para os rótulos que a lista geral não conhece.
_SITUACAO_POR_CLASSE = {
    "status-aberto-para-lances": "aberto", "status-pregao": "aberto",
    "status-aguardando": "em_breve", "status-loteamento": "em_breve",
    "status-vendido": "arrematado", "status-finalizado": "encerrado", "status-cancelado": "cancelado",
}
AVISO_SEM_DATAS = "A página do leiloeiro não mostra as datas do leilão."
AVISO_SEM_LANCE = "A página do leiloeiro não mostra o lance mínimo do lote."
AVISO_SEM_ETAPA = "A página do leiloeiro não deixa claro a qual data o lance mínimo se refere."
AVISO_SEM_SITUACAO = "A página do leiloeiro não deixa clara a situação do lote."
AVISO_SEM_DOCUMENTOS = "A página do leiloeiro não traz documentos do lote."


def _desdobrar(plano: list) -> Any:
    """Refaz a árvore do bloco de dados do Nuxt.

    O bloco é uma lista plana: o item 0 é a raiz e, dentro de dicionários e listas, cada inteiro é a
    posição de outro item (negativo quer dizer vazio). Uma lista que começa por um texto é um envelope
    ("Reactive", "Ref") ou um tipo especial ("Date", "Set").
    """
    prontos: dict[int, Any] = {}

    def no(posicao: Any, nivel: int) -> Any:
        if isinstance(posicao, bool) or not isinstance(posicao, int):
            return None
        if not 0 <= posicao < len(plano) or nivel > _NIVEL_MAXIMO:
            return None
        if posicao in prontos:
            return prontos[posicao]
        item = plano[posicao]
        saida: Any
        if isinstance(item, dict):
            saida = prontos[posicao] = {}
            for chave, alvo in item.items():
                saida[chave] = no(alvo, nivel + 1)
        elif isinstance(item, list) and item and isinstance(item[0], str):
            prontos[posicao] = None  # um envelope que aponte para si mesmo não prende a leitura
            saida = None
            if item[0] in _ENVELOPES and len(item) > 1:
                saida = no(item[1], nivel + 1)
            elif item[0] == "Date" and len(item) > 1 and isinstance(item[1], str):
                saida = item[1]
            prontos[posicao] = saida
        elif isinstance(item, list):
            saida = prontos[posicao] = []
            for alvo in item:
                saida.append(no(alvo, nivel + 1))
        else:
            saida = prontos[posicao] = item
        return saida

    return no(0, 0)


def _dados_da_pagina(pagina: str) -> dict:
    for plano in json_embutido(pagina, ident="__NUXT_DATA__"):
        if isinstance(plano, list) and plano:
            arvore = _desdobrar(plano)
            dados = arvore.get("data") if isinstance(arvore, dict) else None
            if isinstance(dados, dict):
                return dados
    raise PaginaIlegivel("sem o bloco de dados da página")


def _inteiro(valor: Any) -> Optional[int]:
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    return int(valor) if isinstance(valor, str) and valor.strip().isdigit() else None


def _lote_e_leilao(dados: dict, url: str) -> tuple[dict, dict]:
    """Os dados do lote da página e os do leilão dele. A página de um leilão (lista de lotes) não serve."""
    lotes = [v["lote"] for chave, v in dados.items()
             if chave.startswith("dadosLotes-") and isinstance(v, dict) and isinstance(v.get("lote"), dict)]
    if not lotes:
        raise PaginaIlegivel("a página não é de um lote")
    m = _RE_ENDERECO.search(urlsplit(url or "").path)
    if m:  # o site troca o leilão de um lote que volta à venda, mas o número do lote continua o mesmo
        lotes = [lote for lote in lotes if _inteiro(lote.get("lote_id")) == int(m.group(2))]
        if not lotes:
            raise PaginaIlegivel("a página devolvida é de outro lote")
    lote = lotes[0]
    leilao = dados.get(f"dadosLeilao-{lote.get('leilao_id')}")
    if not isinstance(leilao, dict):
        outros = [v for chave, v in dados.items() if chave.startswith("dadosLeilao-") and isinstance(v, dict)]
        leilao = outros[0] if len(outros) == 1 else {}
    return lote, leilao


def _instante(texto: Any) -> Optional[datetime]:
    """Data e hora de um campo de dados ("2027-01-04 16:00:00-03"), no horário de Brasília."""
    m = _RE_INSTANTE.match(str(texto or "").strip())
    if not m:
        return None
    fuso = BRT
    if m.group(6):
        desvio = timedelta(hours=int(m.group(7)), minutes=int(m.group(8) or 0))
        fuso = timezone(desvio if m.group(6) == "+" else -desvio)
    try:
        quando = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)),
                          tzinfo=fuso)
    except ValueError:
        return None
    return quando.astimezone(BRT)


def _etapas(leilao: dict) -> list[tuple[datetime, str]]:
    """A agenda do leilão em ordem de data: ``(quando, nome como o site mostra)``."""
    brutas: list[tuple[datetime, str, Any]] = []
    for item in leilao.get("datas") or []:
        if not isinstance(item, dict):
            continue
        quando = _instante(item.get("dt")) or data_hora(item.get("dt_formatado"))
        if quando is not None:
            brutas.append((quando, limpar(item.get("status_rotulo_nm"), 30), item.get("nu_ordemrotulo")))
    brutas.sort(key=lambda etapa: etapa[0])
    vezes = Counter(nome for _, nome, _ in brutas)
    etapas: list[tuple[datetime, str]] = []
    for quando, nome, ordem in brutas:
        # como na tela: o número só aparece quando o nome se repete ("1º Ciclo", "2º Ciclo")
        rotulo = f"{ordem}º {nome}" if nome and vezes[nome] > 1 and _inteiro(ordem) else nome
        if (quando, rotulo) not in etapas:
            etapas.append((quando, rotulo))
    return etapas


def _etapa_em_curso(etapas: list[tuple[datetime, str]], leilao: dict) -> Optional[int]:
    """Posição, na agenda, da etapa que o site dá como a data atual do leilão."""
    if len(etapas) == 1:
        return 0
    atual = _instante(leilao.get("dt"))
    if atual is None:
        return None
    return next((i for i, (quando, _) in enumerate(etapas) if abs((quando - atual).total_seconds()) < 60), None)


def _valor_do_bloco(bloco: Any) -> Optional[float]:
    m = _RE_VALOR.search(bloco.get_text(" ")) if bloco is not None else None
    return reais(m.group(0)) if m else None


def _caixa_da_tela(pagina: str) -> Optional[dict[str, Any]]:
    """O que a caixa de valores do lote afirma na tela; ``None`` quando a caixa não está na página."""
    inicio = pagina.find('class="base-infos-lance"')
    if inicio < 0:
        return None
    fim = pagina.find('class="forma-pagamento-lote"', inicio)
    trecho = pagina[pagina.rfind("<", 0, inicio):fim if fim > 0 else inicio + 30_000]
    sopa = BeautifulSoup(trecho, "lxml")
    caixa: dict[str, Any] = {"rotulo": "", "classes": [], "avaliacao": None, "minimo": None, "proxima": None}
    marca = sopa.select_one(".status__lote")
    if marca is not None:
        caixa["rotulo"] = limpar(marca.get_text(" "), 60)
        caixa["classes"] = [c for c in marca.get("class") or [] if c.startswith("status-")]
    avaliacao = sopa.select_one("div.vl-avaliacao")
    if avaliacao is not None and "avalia" in sem_acento(avaliacao.get_text(" ")):
        caixa["avaliacao"] = _valor_do_bloco(avaliacao)
    for bloco in sopa.select("div.lance-minimo"):
        rotulo = sem_acento(bloco.get_text(" "))
        if "base_desconto_segundoleilao" in (bloco.get("class") or []) or "proxima etapa" in rotulo:
            caixa["proxima"] = caixa["proxima"] or _valor_do_bloco(bloco)
        elif "lance minimo" in rotulo:
            caixa["minimo"] = caixa["minimo"] or _valor_do_bloco(bloco)
    return caixa


def _valores(lote: dict, caixa: Optional[dict[str, Any]]) -> tuple[Optional[float], Optional[float], Optional[float]]:
    """``(avaliação, lance mínimo da etapa em curso, lance mínimo da etapa seguinte)``."""
    if caixa is not None:
        return caixa["avaliacao"], caixa["minimo"], caixa["proxima"]
    avaliacao = reais(lote.get("vl_lanceminimo")) if lote.get("bn_exibeavaliacao") is not False else None
    minimo = reais(lote.get("vl_lanceinicial"))
    proxima = reais(lote.get("vl_lanceinicialsegundoleilao"))
    if proxima is not None and minimo is not None and abs(proxima - minimo) < 0.01:
        proxima = None  # a tela só mostra o valor da etapa seguinte quando ele é outro
    return avaliacao, minimo, proxima


def _pracas(etapas: list[tuple[datetime, str]], em_curso: Optional[int], minimo: Optional[float],
            proxima: Optional[float]) -> list[PracaOficial]:
    pracas: list[PracaOficial] = []
    for i, (quando, rotulo) in enumerate(etapas):
        lance = None
        if em_curso is not None:
            lance = minimo if i == em_curso else proxima if i == em_curso + 1 else None
        pracas.append(PracaOficial(n=0 if len(etapas) == 1 else i + 1, data=quando, lance_min=lance, rotulo=rotulo))
    return pracas


def _situacao(rotulo: str, classes: list[str]) -> Optional[str]:
    """Situação a partir do rótulo do lote e, sem rótulo conhecido, da cor que o site dá a ele."""
    n = sem_acento(rotulo)
    if not n:
        return None
    if "exclu" in n:
        return "cancelado"
    if "loteamento" in n:
        return "em_breve"
    if any(duvida in n for duvida in ("condicional", "repasse", "indisponivel", "nao aberto", "nao disponivel")):
        return None
    lida = situacao_do_rotulo(rotulo)
    if lida:
        return lida
    return next((_SITUACAO_POR_CLASSE[c] for c in classes if c in _SITUACAO_POR_CLASSE), None)


def _processo(descricao: str) -> Optional[str]:
    """O processo do leilão: o número que a descrição anuncia com "Proc."."""
    m = _RE_PROCESSO.search(descricao)
    return processo_cnj(m.group(1)) if m else None


def _documentos(lote: dict, url: str) -> list[DocumentoOficial]:
    achados: list[DocumentoOficial] = []
    for anexo in lote.get("anexos") or []:
        if not isinstance(anexo, dict):
            continue
        endereco = str(anexo.get("nm_path_completo") or "").strip()
        if not endereco:
            continue
        doc = documento(str(anexo.get("nm") or "").strip(" .,;:"), endereco, url)
        if doc is not None:
            achados.append(doc)
    return sem_repetir(achados)


class _Leitor:
    nome = "Leilões Judiciais"
    hosts = ("www.leiloesjudiciais.com.br", "leiloesjudiciais.com.br")

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        lote, leilao = _lote_e_leilao(_dados_da_pagina(pagina), url)
        caixa = _caixa_da_tela(pagina)
        avisos: list[str] = []

        etapas = _etapas(leilao)
        avaliacao, minimo, proxima = _valores(lote, caixa)
        em_curso = _etapa_em_curso(etapas, leilao)
        pracas = _pracas(etapas, em_curso, minimo, proxima)
        if not etapas:
            avisos.append(AVISO_SEM_DATAS)
        elif minimo is None:
            avisos.append(AVISO_SEM_LANCE)
        elif em_curso is None:
            avisos.append(AVISO_SEM_ETAPA)

        rotulo = caixa["rotulo"] if caixa and caixa["rotulo"] else limpar(lote.get("nm_statuslote"), 60)
        situacao = _situacao(rotulo, caixa["classes"] if caixa else [])
        do_leilao = limpar(leilao.get("nm_statusmontagem"), 60)
        if situacao in ("aberto", "em_breve") and _situacao(do_leilao, []) in _FECHADAS:
            # lote com cara de aberto em leilão dado por fechado: a página se contradiz
            avisos.append(f"O lote aparece como \"{rotulo}\" em um leilão marcado como \"{do_leilao}\". "
                          "Confira no site.")
            situacao = None
        elif situacao is None:
            avisos.append(AVISO_SEM_SITUACAO)

        bruta = lote.get("nm_descricao")
        descricao = descricao_limpa(texto_visivel(bruta, linhas=True)) if isinstance(bruta, str) else ""
        documentos = _documentos(lote, url)
        notas = [] if documentos else [AVISO_SEM_DOCUMENTOS]

        return PaginaOficial(
            site=self.nome,
            situacao=situacao,
            situacao_texto=rotulo,
            modalidade_texto=limpar(leilao.get("nm_status") or leilao.get("nm_statusleilao"), 40),
            pracas=pracas,
            lance_atual=reais(lote.get("vl_lance")),
            avaliacao=avaliacao,
            processo=_processo(descricao),
            descricao=descricao,
            documentos=documentos,
            avisos=avisos,
            notas=notas,
        )


LEITOR = _Leitor()
