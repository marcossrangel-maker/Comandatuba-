"""Tipos e utilitários dos leitores de página oficial (a página do lote no site do leiloeiro).

Cada leitor recebe o HTML de uma página de lote e devolve uma :class:`PaginaOficial` só com o que a
página afirma. O que não estiver claro fica vazio: um leitor nunca adivinha. Quando a página não tem
a cara de uma página de lote (o site mudou, veio uma tela de erro), o leitor levanta
:class:`PaginaIlegivel`, e o coletor mantém os dados que já tinha.
"""
from __future__ import annotations

import html as _html
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterator, Optional, Protocol
from urllib.parse import urljoin, urlsplit

from ..modelo import BRT, formatar_cnj
from ..texto import limpar, parse_brl, sem_acento

# Situação do lote como o site mostra. "em_breve": publicado, ainda não aceita lances.
SITUACOES = ("aberto", "em_breve", "encerrado", "arrematado", "sem_lance", "suspenso", "cancelado")
SITUACOES_ABERTAS = ("aberto", "em_breve")
TIPOS_DE_DOCUMENTO = ("edital", "matricula", "laudo", "certidao", "processo", "outro")
DESCRICAO_OFICIAL_MAX = 20_000
MAX_DOCUMENTOS = 8


class PaginaIlegivel(Exception):
    """A página não foi reconhecida como página de lote (o motivo é para o registro da coleta)."""


class PaginaNaoEncontrada(PaginaIlegivel):
    """O site respondeu com a sua página de "não encontrado" no lugar do lote, sem o código HTTP 404.

    Sozinha, não prova que o lote saiu do ar: há site que devolve essa mesma página para qualquer
    endereço quando limita as consultas. A etapa confirma relendo um lote que acabou de ler.
    """


@dataclass
class PracaOficial:
    n: int                              # 1, 2, 3...; 0 = encerramento único ou prazo de propostas
    data: Optional[datetime] = None     # com fuso de Brasília
    lance_min: Optional[float] = None
    rotulo: str = ""                    # como o site chama: "1ª Praça", "2º Ciclo", "Prazo para propostas"


@dataclass
class DocumentoOficial:
    tipo: str                           # um de TIPOS_DE_DOCUMENTO
    url: str                            # https, absoluta
    titulo: str = ""                    # o rótulo do link na página


@dataclass
class PaginaOficial:
    site: str                                   # nome do site, para exibir ("Mega Leilões")
    situacao: Optional[str] = None              # um de SITUACOES; None se a página não deixa claro
    situacao_texto: str = ""                    # o rótulo como está na página, até 60 caracteres
    modalidade_texto: str = ""                  # "Judicial", "Extrajudicial", "Venda direta", "Tomada de preço"...
    pracas: list[PracaOficial] = field(default_factory=list)
    lance_atual: Optional[float] = None         # maior lance já dado, quando a página mostra
    compre_ja: Optional[float] = None           # preço de compra imediata, quando há e difere do lance mínimo
    avaliacao: Optional[float] = None
    processo: Optional[str] = None              # número CNJ formatado
    descricao: str = ""                         # só a descrição DESTE lote (nunca menus, rodapé ou outros lotes)
    documentos: list[DocumentoOficial] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)   # o que o leitor esperava achar e não achou
    # o que vale saber e não põe a leitura em dúvida: documentos que pedem cadastro, lance em outro sistema
    notas: list[str] = field(default_factory=list)


class Leitor(Protocol):
    """Um leitor por site. ``hosts`` em minúsculas, como em ``urlsplit(url).netloc``."""

    nome: str
    hosts: tuple[str, ...]

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        """Lê o HTML de uma página de lote. Levanta :class:`PaginaIlegivel` se não reconhecer a página."""


# ----- texto ------------------------------------------------------------------

_RE_INVISIVEL = re.compile(r"<(script|style|noscript|template|svg)\b.*?</\1\s*>", re.S | re.I)
_RE_COMENTARIO = re.compile(r"<!--.*?-->", re.S)
_RE_QUEBRA = re.compile(r"<(?:br|/p|/div|/li|/tr|/h[1-6]|/section|/article|/td|/th|/dd|/dt)\b[^>]*>", re.I)
_RE_TAG = re.compile(r"<[^>]+>")
_RE_ESPACOS = re.compile(r"[ \t\r\f\v\u00a0]+")
_RE_LINHAS = re.compile(r"\s*\n\s*")


def texto_visivel(pagina: str, *, linhas: bool = False) -> str:
    """O texto que a pessoa lê na página, sem scripts nem estilos. Com ``linhas``, mantém as quebras."""
    t = _RE_COMENTARIO.sub(" ", _RE_INVISIVEL.sub(" ", pagina))
    if linhas:
        t = _RE_QUEBRA.sub("\n", t)
    t = _html.unescape(_RE_TAG.sub(" ", t))
    if linhas:
        return _RE_LINHAS.sub("\n", _RE_ESPACOS.sub(" ", t)).strip()
    return re.sub(r"\s+", " ", t).strip()


def recorte(texto: str, inicio: str, fim: str = "", limite: int = DESCRICAO_OFICIAL_MAX) -> str:
    """O trecho entre a primeira ocorrência de ``inicio`` e a de ``fim`` que vier depois ("" se não achar)."""
    a = texto.find(inicio)
    if a < 0:
        return ""
    a += len(inicio)
    b = texto.find(fim, a) if fim else -1
    return texto[a:b if b >= 0 else a + limite][:limite].strip()


def descricao_limpa(texto: str) -> str:
    return limpar(texto, DESCRICAO_OFICIAL_MAX)


# ----- dados embutidos ----------------------------------------------------------

_RE_JSON_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)


def json_embutido(pagina: str, *, ident: str = "", tipo: str = "") -> Iterator[Any]:
    """Objetos JSON de ``<script id=... type=...>`` (``__NEXT_DATA__``, ``application/ld+json``)."""
    for atributos, corpo in _RE_JSON_SCRIPT.findall(pagina):
        if ident and not re.search(r"\bid\s*=\s*[\"']?" + re.escape(ident) + r"\b", atributos, re.I):
            continue
        if tipo and tipo.lower() not in atributos.lower():
            continue
        try:
            yield json.loads(corpo.strip())
        except ValueError:
            continue


# ----- datas, valores e processo -------------------------------------------------

_RE_DATA_HORA = re.compile(
    r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})(?!\d)"
    r"(?:\s*(?:,|-|–|às|as|a partir das|ás)?\s*(\d{1,2})\s*(?::|h)\s*(\d{2})?(?!\d))?", re.I)
_RE_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?")


def data_hora(texto: Any) -> Optional[datetime]:
    """Primeira data ``dd/mm/aaaa`` (ou ``dd/mm/aa``) do texto, com a hora se vier junto, em Brasília.

    Sem hora, vale 23:59 daquele dia (a mesma convenção do coletor). Datas impossíveis devolvem ``None``.
    """
    m = _RE_DATA_HORA.search(str(texto or ""))
    if not m:
        return None
    dia, mes, ano = int(m.group(1)), int(m.group(2)), int(m.group(3))
    ano += 2000 if ano < 100 else 0
    hora, minuto = (int(m.group(4)), int(m.group(5) or 0)) if m.group(4) is not None else (23, 59)
    try:
        return datetime(ano, mes, dia, hora, minuto, tzinfo=BRT)
    except ValueError:
        return None


def data_iso(texto: Any) -> Optional[datetime]:
    """``2026-12-31 10:00:00`` ou ``2026-12-31T10:00`` de um campo de dados, como horário de Brasília."""
    m = _RE_ISO.match(str(texto or "").strip())
    if not m:
        return None
    ano, mes, dia = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hora, minuto = (int(m.group(4)), int(m.group(5))) if m.group(4) is not None else (23, 59)
    try:
        return datetime(ano, mes, dia, hora, minuto, tzinfo=BRT)
    except ValueError:
        return None


def reais(texto: Any) -> Optional[float]:
    """Valor positivo em reais de ``R$ 1.234,56``, ``1234.56`` ou número; ``None`` se não houver."""
    if isinstance(texto, bool) or texto is None:
        return None
    if isinstance(texto, (int, float)):
        return float(texto) if texto > 0 else None
    valor = parse_brl(texto)
    return valor if valor and valor > 0 else None


def processo_cnj(texto: Any) -> Optional[str]:
    return formatar_cnj(str(texto or ""))


# ----- documentos ------------------------------------------------------------------

_TIPO_POR_PALAVRA = (
    ("matricula", ("matricula", "certidao de inteiro teor", "certidao do imovel")),
    ("laudo", ("laudo", "avaliacao")),
    ("edital", ("edital",)),
    ("certidao", ("certidao",)),
    ("processo", ("processo", "decisao", "despacho", "sentenca", "auto de penhora", "termo de penhora")),
)
_RE_INSTITUCIONAL = re.compile(
    r"privacidade|cookies|termos de uso|igualdade salarial|transparencia|regulamento|condicoes gerais|"
    r"como participar|manual|cartilha|modelo de", re.I)


def tipo_de_documento(rotulo: str, url: str = "") -> str:
    """``edital``, ``matricula``, ``laudo``... pelo rótulo do link (ou, na falta, pelo nome do arquivo)."""
    for origem in (rotulo, urlsplit(url).path.rsplit("/", 1)[-1]):
        n = sem_acento(origem or "").lower().replace("_", " ").replace("-", " ")
        for tipo, palavras in _TIPO_POR_PALAVRA:
            if any(p in n for p in palavras):
                return tipo
    return "outro"


def documento(rotulo: str, url: str, base: str) -> Optional[DocumentoOficial]:
    """Monta um documento do lote; ``None`` para link vazio, não https ou institucional (política, termos)."""
    rotulo = limpar(_html.unescape(_RE_TAG.sub(" ", rotulo or "")), 80)
    absoluta = urljoin(base, _html.unescape((url or "").strip()))
    partes = urlsplit(absoluta)
    if partes.scheme != "https" or not partes.netloc:
        return None
    caminho = re.sub(r"[-_+/.]|%20", " ", sem_acento(partes.path))
    if _RE_INSTITUCIONAL.search(sem_acento(rotulo)) or _RE_INSTITUCIONAL.search(caminho):
        return None
    return DocumentoOficial(tipo=tipo_de_documento(rotulo, absoluta), url=absoluta, titulo=rotulo)


def sem_repetir(documentos: list[DocumentoOficial]) -> list[DocumentoOficial]:
    """Sem URL repetida, edital, matrícula e laudo primeiro, no máximo :data:`MAX_DOCUMENTOS`."""
    ordem = {"edital": 0, "matricula": 1, "laudo": 2}
    vistos: dict[str, DocumentoOficial] = {}
    for d in documentos:
        vistos.setdefault(d.url, d)
    return sorted(vistos.values(), key=lambda d: ordem.get(d.tipo, 3))[:MAX_DOCUMENTOS]


# ----- situação ----------------------------------------------------------------------

# A ordem importa: "não vendido" e "não arrematado" precisam ser vistos antes de "vendido" e "arrematado",
# e "aguardando homologação" (disputa encerrada) antes de "aguardando" (ainda não começou).
_SITUACAO_POR_ROTULO = (
    ("suspenso", ("suspens", "sustad", "sobrestad")),
    ("cancelado", ("cancelad", "retirad", "prejudicad", "anulad")),
    ("sem_lance", ("sem licitante", "sem lance", "desert", "negativ", "nao vendid", "nao arrematad",
                   "sem arrematacao")),
    ("arrematado", ("arrematad", "vendid")),
    ("encerrado", ("encerrad", "finalizad", "realizad", "fechad", "concluid", "aguardando homolog",
                   "aguardando aprov", "aguardando pagamento", "em homologacao")),
    ("em_breve", ("em breve", "aguardando", "futuro", "nao iniciad", "abre em", "inicia em")),
    ("aberto", ("aberto", "em andamento", "disponivel", "receb", "em pregao")),
)


def situacao_do_rotulo(rotulo: str) -> Optional[str]:
    """Traduz o rótulo de situação do site ("Aberto para lances", "Arrematado") para :data:`SITUACOES`.

    Use só com o rótulo de situação do próprio lote, nunca com um texto longo: as palavras são comuns.
    """
    n = sem_acento(rotulo or "").lower()
    if not n.strip() or len(n) > 80:
        return None
    for situacao, palavras in _SITUACAO_POR_ROTULO:
        if any(p in n for p in palavras):
            return situacao
    return None
