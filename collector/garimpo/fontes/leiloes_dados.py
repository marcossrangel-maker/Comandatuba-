"""Adaptador da base aberta "leiloes-dados", publicada no GitHub por terceiros (sem licença).

Uso apenas para consulta pessoal: a origem fica marcada em ``fonte`` e ``url`` aponta sempre para
o anúncio ORIGINAL no site do leiloeiro ou da Caixa. Os dados não devem ser republicados.

A base tem dois blocos para São Paulo: ``itens`` (anúncios de leiloeiros) e ``cx`` (imóveis da
Caixa). O adaptador só converte os registros em candidatos, com um pré-filtro largo para não
levar adiante o que claramente não é rural. Classificação, sinais, nota e localização ficam com
:func:`garimpo.enriquecer.enriquecer`.

Frescor: com mais de :data:`DIAS_PARA_AVISO` dias a coleta segue, com aviso em :attr:`aviso`;
com mais de :data:`DIAS_PARA_RECUSA` dias (ou sem data) a base é recusada, para que anúncios
velhos não se passem por atuais.
"""
from __future__ import annotations

import hashlib
import math
import re
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterator, Optional
from urllib.parse import urlsplit

from ..modelo import BRT, Documento, Imovel, Praca, agora, de_iso, fazer_id, formatar_cnj, iso
from ..rede import Cliente
from ..texto import extrair_matricula, parse_area, parse_area_construida, sem_acento
from .base import Fonte, registrar

URL_REPOSITORIO = "https://github.com/alissonlimasantos8-dotcom/leiloes-dados"
URL_BRUTA = "https://raw.githubusercontent.com/alissonlimasantos8-dotcom/leiloes-dados/main/"
URL_IDX = URL_BRUTA + "app/idx.json"
URL_SP = URL_BRUTA + "app/uf/SP.json"
URL_GRADE = URL_BRUTA + "fotos/f{n}.webp"
URL_CAIXA = "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel={n}"

FOTOS_POR_GRADE = 40
DIAS_PARA_AVISO = 4
DIAS_PARA_RECUSA = 30
DIAS_PARA_AVISO_CAIXA = 30
AREA_MINIMA_M2 = 5000

_MODALIDADES = {"judicial": "judicial", "extrajudicial": "extrajudicial", "venda direta": "venda_direta"}
_OCUPACAO = {"O": "ocupado", "D": "desocupado"}
_TIPOS_DE_DOCUMENTO = {"edital": "edital", "edital de venda": "edital", "matricula": "matricula",
                       "avaliacao": "laudo"}  # o modelo chama o documento de avaliação de "laudo"
# Alertas da base reescritos, sem mudar o sentido, para os termos que a detecção de sinais reconhece.
_ALERTAS_REESCRITOS = {
    "Só uma parte (fração) do imóvel está à venda": "Só uma parte (fração ideal) do imóvel está à venda",
    "Venda de direitos, não da propriedade plena": "Venda de direitos sobre o imóvel, não da propriedade plena",
}
_CATEGORIAS_URBANAS = frozenset({"apartamento", "vaga de garagem", "comercial", "galpao e industria"})
_CATEGORIAS_DUVIDOSAS = frozenset({"rural", "outros", ""})

# Expressões aplicadas ao texto já sem acentos e em minúsculas.
_RE_FALSOS_AMIGOS = re.compile(
    r"\bfazendas?\s+(?:publica|estadual|nacional|municipal|do\s+estado|federal)\b"
    r"|\bsitios?\s+(?:eletronico|da\s+internet|www)\w*")
_PALAVRAS_DE_PROPRIEDADE = r"chacaras?|sitios?|fazendas?|fazendinha|haras|glebas?"
_PALAVRAS_DE_CAMPO = (r"(?:imove(?:l|is)|zona|area|propriedade)\s+rura(?:l|is)|hectares?|alqueires?")
_RE_RURAL = re.compile(
    rf"\b(?:{_PALAVRAS_DE_PROPRIEDADE}|{_PALAVRAS_DE_CAMPO}|rura(?:l|is)|estancias?|ranchos?|granjas?"
    r"|incra|ccir|itr|terras|estrada|pastagem|pasto|curral|pomar|cafezal|canavial|eucaliptos?|km\s*\d+)\b"
    r"|\d\s*ha\b")
_RE_RURAL_FORTE_TITULO = re.compile(
    rf"\b(?:{_PALAVRAS_DE_PROPRIEDADE}|{_PALAVRAS_DE_CAMPO}|rura(?:l|is))\b|\d\s*ha\b")
_RE_RURAL_FORTE_DESCRICAO = re.compile(rf"\b(?:{_PALAVRAS_DE_CAMPO})\b")

_RE_SEM_PARCELAMENTO = re.compile(
    r"\bnao\s+(?:admite|aceita|permite|havera|sera\s+(?:admitid|aceit|permitid)\w+)\s+(?:o\s+)?"
    r"(?:pagamento\s+)?parcel|\bsem\s+(?:possibilidade\s+de\s+)?parcelamento"
    r"|\b100%\s+de\s+entrada\s*\+\s*ate\s+1x\b")
_RE_PARCELAMENTO = re.compile(r"\bparcel(?:a|as|ado|ada|amento|avel)\b|\b(?:[2-9]|\d{2,3})x\b")
_RE_SOMENTE_A_VISTA = re.compile(r"\b(?:somente|apenas)\s+a\s+vista\b")
_RE_SEM_FINANCIAMENTO = re.compile(
    r"\b(?:nao\s+(?:admite|aceita|permite)|nao\s+(?:e\s+)?passivel\s+de|sem(?:\s+possibilidade\s+de)?)\b"
    r"[^.;]{0,40}?\bfinanciament")
_RE_FINANCIAMENTO = re.compile(r"\bfinanci(?:amento|ad[oa]|avel)\b")


class ErroDeDados(Exception):
    """A base foi lida, mas está fora do formato esperado ou velha demais para ser usada."""


def sem_cache(cliente: Any) -> dict:
    """Parâmetros que impedem o cliente de reaproveitar uma resposta guardada em disco.

    Índice, dados e grades precisam ser da mesma coleta: os índices das fotos são renumerados
    a cada atualização da base.
    """
    if getattr(cliente, "cache_dir", None) is None:
        return {}
    return {"params": {"sem_cache": str(time.time_ns())}}


def _texto(valor: Any) -> Optional[str]:
    if not isinstance(valor, str):
        return None
    return " ".join(valor.split()) or None


def _numero(valor: Any) -> Optional[float]:
    """Número finito e positivo, ou ``None``."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return float(valor) if math.isfinite(valor) and valor > 0 else None


def _data(valor: Any) -> Optional[str]:
    """``AAAA-MM-DDTHH:MM`` (hora de Brasília) em ISO 8601 com fuso. Sem hora, ``None``."""
    if not isinstance(valor, str) or "T" not in valor:
        return None
    try:
        return iso(datetime.fromisoformat(valor.strip()))
    except ValueError:
        return None


def _url(valor: Any) -> Optional[str]:
    if not isinstance(valor, str):
        return None
    valor = valor.strip()
    partes = urlsplit(valor)
    if partes.scheme not in ("http", "https") or not partes.netloc or any(c.isspace() for c in valor):
        return None
    return valor


def _resumo(texto: str, tamanho: int) -> str:
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:tamanho]


def id_de_anuncio(url: str) -> str:
    """Id estável a partir da URL do anúncio: host e número do lote, ou um resumo da URL."""
    partes = urlsplit(url)
    host = partes.netloc.lower().removeprefix("www.")
    segmentos = [s for s in partes.path.split("/") if s]
    ultimo = segmentos[-1] if segmentos else ""
    numero = None
    if not partes.query and not partes.fragment:
        if re.fullmatch(r"\d+(?:-\d+)*", ultimo):
            numero = ultimo
        else:
            achado = re.search(r"-x?(\d{4,})$", ultimo)
            numero = achado.group(1) if achado else None
    return fazer_id("ld", f"{host}-{numero or _resumo(url, 12)}")


def _foto(indice: Any) -> list[str]:
    if isinstance(indice, bool) or not isinstance(indice, int) or indice < 0:
        return []
    grade, posicao = divmod(indice, FOTOS_POR_GRADE)
    return [f"{URL_GRADE.format(n=grade)}#p={posicao}"]


def _pracas(item: dict) -> list[Praca]:
    pracas: list[Praca] = []
    for n, par in enumerate(item.get("p") or [], start=1):
        data, valor = _data(par[0]), _numero(par[1])
        if data is not None or valor is not None:
            pracas.append(Praca(n=n, data=data, lance_min=valor))
    segundo = _numero(item.get("l2"))
    if segundo is not None and len(item.get("p") or []) == 1:
        pracas.append(Praca(n=2, data=None, lance_min=segundo))
    return pracas


def _documentos(valor: Any) -> list[Documento]:
    docs: list[Documento] = []
    for par in valor if isinstance(valor, list) else []:
        if not isinstance(par, list) or len(par) < 2 or _url(par[1]) is None:
            continue
        rotulo = _texto(par[0])
        docs.append(Documento(_TIPOS_DE_DOCUMENTO.get(sem_acento(rotulo), "outro"), _url(par[1]), rotulo))
    return docs


def _condicoes_de_pagamento(texto: Any) -> tuple[Optional[bool], Optional[bool]]:
    """``(aceita_parcelamento, aceita_financiamento)``; ``None`` quando o texto não permite dizer."""
    n = sem_acento(texto)
    parcelamento = financiamento = None
    if _RE_SEM_PARCELAMENTO.search(n):
        parcelamento = False
    elif _RE_PARCELAMENTO.search(n):
        parcelamento = True
    elif _RE_SOMENTE_A_VISTA.search(n):
        parcelamento = False
    if _RE_SEM_FINANCIAMENTO.search(n):
        financiamento = False
    elif _RE_FINANCIAMENTO.search(n):
        financiamento = True
    return parcelamento, financiamento


def _area_de_terreno_ha(item: dict, titulo: str, descricao: str) -> Optional[float]:
    """Área informada pela fonte, só quando o texto não traz outra.

    O campo ``ha`` erra em áreas escritas como hectares, ares e centiares ("02,91,26 ha" vira
    91,26) e ``at`` às vezes traz a área construída. Por isso o texto tem a preferência: havendo
    nele uma área de terra diferente, fica ``None`` e o enriquecimento lê o texto.
    """
    lida = parse_area(f"{titulo}. {descricao}" if descricao else titulo)
    ha = _numero(item.get("ha"))
    if lida is not None:
        return ha if ha is not None and abs(ha - lida.ha) <= 0.02 * lida.ha else None
    if ha is not None:
        return ha
    terreno = _numero(item.get("at"))
    if terreno is None:
        return None
    for construida in (_numero(item.get("ac")), parse_area_construida(f"{titulo}. {descricao}")):
        # terreno igual à área construída é sinal de campo trocado, salvo em áreas grandes
        if construida is not None and terreno < AREA_MINIMA_M2 and abs(terreno - construida) <= 0.02 * construida:
            return None
    return round(terreno / 10000, 4)


def _area_construida(item: dict, titulo: str, descricao: str) -> Optional[float]:
    """Campo ``ac`` da fonte, descartado quando só repete a área do terreno.

    Em vários anúncios ``ac`` traz a área da terra ("Terreno com 400.000 m²" com 400.000 m²
    "construídos"). Sem o texto confirmando a construção, o dado fica em branco.
    """
    construida = _numero(item.get("ac"))
    if construida is None:
        return None
    texto = f"{titulo}. {descricao}" if descricao else titulo
    if parse_area_construida(texto) is not None:
        return construida
    lida = parse_area(texto)
    terrenos = (_numero(item.get("at")), (_numero(item.get("ha")) or 0) * 10000,
                lida.ha * 10000 if lida else None)
    if any(t and abs(t - construida) <= 0.02 * construida for t in terrenos):
        return None
    return construida


def _plausivel(item: dict) -> bool:
    """Pré-filtro largo dos anúncios de leiloeiros. Na dúvida, ``True``."""
    categoria = sem_acento(item.get("k"))
    titulo = _RE_FALSOS_AMIGOS.sub(" ", sem_acento(item.get("t")))
    descricao = _RE_FALSOS_AMIGOS.sub(" ", sem_acento(item.get("d")))
    if categoria in _CATEGORIAS_URBANAS:
        return bool(_RE_RURAL_FORTE_TITULO.search(titulo) or _RE_RURAL_FORTE_DESCRICAO.search(descricao))
    if categoria in _CATEGORIAS_DUVIDOSAS:
        return True
    local = sem_acento(f"{item.get('b') or ''} . {item.get('end') or ''}")
    if _RE_RURAL.search(f"{titulo} . {descricao} . {local}"):
        return True
    if (_numero(item.get("at")) or 0) >= AREA_MINIMA_M2:
        return True
    if (_numero(item.get("ha")) or 0) * 10000 >= AREA_MINIMA_M2:
        return True
    lida = parse_area(f"{item.get('t') or ''}. {item.get('d') or ''}")
    return lida is not None and lida.ha * 10000 >= AREA_MINIMA_M2


def _plausivel_caixa(item: dict) -> bool:
    categoria = sem_acento(item.get("k"))
    if categoria in _CATEGORIAS_DUVIDOSAS:
        return True
    if categoria in _CATEGORIAS_URBANAS:
        return False
    if (_numero(item.get("at")) or 0) >= AREA_MINIMA_M2:
        return True
    local = _RE_FALSOS_AMIGOS.sub(" ", sem_acento(f"{item.get('b') or ''} . {item.get('r') or ''}"))
    return bool(_RE_RURAL.search(local))


def _com_site(leiloeiro: Optional[str], site: Optional[str]) -> Optional[str]:
    return " - ".join(p for p in (leiloeiro, site) if p) or None


def _area_br(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


@registrar
class LeiloesDados(Fonte):
    """Base aberta de leilões de imóveis (leiloeiros e Caixa), recorte de São Paulo."""

    id = "leiloes-dados"
    nome = "Base aberta Imóveis em Leilão (GitHub)"
    url_base = URL_REPOSITORIO
    prioridade = 80  # um adaptador direto do mesmo site fica com o registro principal
    modalidades = ("judicial", "extrajudicial", "venda_direta", "licitacao", "outro")

    def __init__(self, relogio: Callable[[], datetime] = agora) -> None:
        self._relogio = relogio
        self.aviso: Optional[str] = None
        self.ignorados = 0                       # registros inválidos pulados na última coleta
        self.coleta_vista: Optional[str] = None  # campo "coleta" do índice na última coleta
        self.cliente_da_coleta: Optional[Cliente] = None

    # ----- coleta -----------------------------------------------------------

    def coletar(self, cliente: Cliente) -> Iterator[Imovel]:
        self.aviso, self.ignorados, self.coleta_vista, self.cliente_da_coleta = None, 0, None, None
        indice = cliente.get_json(URL_IDX, **sem_cache(cliente))
        avisos = self._conferir_frescor(indice)
        dados = cliente.get_json(URL_SP, **sem_cache(cliente))
        itens, editais, caixa, diretas = self._conferir_formato(dados)
        self.coleta_vista, self.cliente_da_coleta = indice["coleta"], cliente

        anuncios = self._converter(itens, _plausivel, self._anuncio)
        self._desfazer_colisoes(anuncios)
        anuncios += self._converter(caixa, _plausivel_caixa, lambda i: self._caixa(i, editais))
        anuncios += self._converter(diretas, _plausivel_caixa, lambda i: self._caixa(i, None))

        lidos = len(itens) + len(caixa) + len(diretas)
        if self.ignorados * 2 > lidos:
            raise ErroDeDados(f"{self.ignorados} de {lidos} registros fora do formato esperado")
        if self.ignorados:
            avisos.append(f"{self.ignorados} registro(s) fora do formato ignorado(s)")
        self.aviso = "; ".join(avisos) or None
        yield from anuncios

    def mesma_coleta(self, cliente: Cliente) -> bool:
        """``True`` só se o índice ainda mostra a coleta lida por :meth:`coletar`. Não levanta erro."""
        if self.coleta_vista is None:
            return False
        try:
            return cliente.get_json(URL_IDX, **sem_cache(cliente)).get("coleta") == self.coleta_vista
        except Exception:  # sem confirmação, as fotos não são recortadas
            return False

    # ----- validação --------------------------------------------------------

    def _conferir_frescor(self, indice: Any) -> list[str]:
        coleta = indice.get("coleta") if isinstance(indice, dict) else None
        try:
            quando = de_iso(coleta) if isinstance(coleta, str) else None
        except ValueError:
            quando = None
        if quando is None:
            raise ErroDeDados("índice da base sem a data da coleta")
        hoje = self._relogio()
        hoje = hoje if hoje.tzinfo else hoje.replace(tzinfo=BRT)
        idade = hoje - quando
        dia = quando.astimezone(BRT).strftime("%d/%m/%Y")
        if idade > timedelta(days=DIAS_PARA_RECUSA):
            raise ErroDeDados(f"base parada desde {dia} (mais de {DIAS_PARA_RECUSA} dias), recusada")
        avisos = []
        if idade > timedelta(days=DIAS_PARA_AVISO):
            avisos.append(f"base desatualizada: última coleta em {dia}")
        try:
            lista = date.fromisoformat(str(indice.get("caixa")))
        except ValueError:
            avisos.append("índice sem a data da lista da Caixa")
        else:
            if (hoje.astimezone(BRT).date() - lista).days > DIAS_PARA_AVISO_CAIXA:
                avisos.append(f"lista da Caixa de {lista:%d/%m/%Y}")
        return avisos

    @staticmethod
    def _conferir_formato(dados: Any) -> tuple[list, dict, list, list]:
        if not isinstance(dados, dict) or not isinstance(dados.get("itens"), list):
            raise ErroDeDados("arquivo de SP sem a lista 'itens'")
        cx = dados.get("cx")
        if not isinstance(cx, dict) or not isinstance(cx.get("itens"), list) or not isinstance(cx.get("vd"), list):
            raise ErroDeDados("arquivo de SP sem o bloco 'cx' (itens e vd)")
        editais = cx.get("ed")
        try:
            editais = dict(editais)  # objeto ou lista de pares [nome, dados]
        except (TypeError, ValueError):
            raise ErroDeDados("arquivo de SP com os editais da Caixa em formato desconhecido") from None
        return dados["itens"], editais, cx["itens"], cx["vd"]

    # ----- conversão --------------------------------------------------------

    def _converter(self, itens: list, plausivel: Callable[[dict], bool],
                   converter: Callable[[dict], Optional[Imovel]]) -> list[Imovel]:
        saida = []
        for item in itens:
            try:
                uf = item.get("uf")
                if uf not in (None, "", "SP") or not plausivel(item):
                    continue
                saida.append(converter(item))
            except Exception:  # um registro estranho não derruba a fonte
                self.ignorados += 1
        return saida

    @staticmethod
    def _desfazer_colisoes(anuncios: list[Imovel]) -> None:
        """URLs diferentes com o mesmo número de lote no mesmo host não podem dividir o id."""
        por_id: dict[str, list[Imovel]] = defaultdict(list)
        for imovel in anuncios:
            por_id[imovel.id].append(imovel)
        for grupo in por_id.values():
            if len({i.url for i in grupo}) > 1:
                for imovel in grupo:
                    imovel.id = f"{imovel.id}-{_resumo(imovel.url, 6)}"

    def _anuncio(self, item: dict) -> Imovel:
        url, titulo = _url(item.get("u")), _texto(item.get("t"))
        if url is None or titulo is None:
            raise ValueError("anúncio sem URL ou sem título")
        descricao = _texto(item.get("d")) or ""
        area_ha = _area_de_terreno_ha(item, titulo, descricao)
        alertas = [a.rstrip(" .;") for a in map(_texto, item.get("fl") or []) if a]
        alertas = [_ALERTAS_REESCRITOS.get(a, a) for a in alertas]
        if alertas:
            descricao = f"{descricao} Alertas da fonte: {'; '.join(alertas)}.".strip()

        modalidade = _MODALIDADES.get(sem_acento(item.get("m")))
        if modalidade is None:
            modalidade = "venda_direta" if item.get("vd") == 1 else "outro"
        pracas = _pracas(item)
        leiloeiro, site = _texto(item.get("lei")), _texto(item.get("site"))

        matricula, cartorio = _texto(item.get("mat")), None
        if matricula:
            matricula = matricula.rstrip(" .")
            if not re.fullmatch(r"\d[\d.]*", matricula):
                matricula, cartorio = extrair_matricula(f"Matrícula {matricula}")

        parcelamento, financiamento = _condicoes_de_pagamento(item.get("pay"))
        return Imovel(
            id=id_de_anuncio(url),
            fonte=self.id,
            url=url,
            titulo=titulo,
            descricao=descricao,
            uf="SP",
            municipio=_texto(item.get("c")),
            bairro=_texto(item.get("b")),
            endereco=_texto(item.get("end")),
            area_ha=area_ha,
            area_construida_m2=_area_construida(item, titulo, descricao),
            modalidade=modalidade,
            origem=_texto(item.get("com")) or _texto(item.get("vara")),
            leiloeiro=_com_site(leiloeiro, site),
            processo=formatar_cnj(_texto(item.get("proc"))),
            avaliacao=_numero(item.get("av")),
            pracas=pracas,
            lance_min=None if pracas else _numero(item.get("pr")),
            aceita_parcelamento=parcelamento,
            aceita_financiamento=financiamento,
            ocupacao=_OCUPACAO.get(item.get("oc")),
            matricula=matricula,
            cartorio=cartorio,
            fotos=_foto(item.get("f")),
            docs=_documentos(item.get("docs")),
            categoria_fonte=_texto(item.get("k")),
        )

    def _caixa(self, item: dict, editais: Optional[dict]) -> Imovel:
        """``editais`` é ``None`` para a venda direta (bloco ``vd``)."""
        numero = str(item.get("n") or "").strip()
        if not re.fullmatch(r"\d{1,13}", numero):
            raise ValueError("imóvel da Caixa sem número válido")
        numero = numero.zfill(13)
        categoria, municipio = _texto(item.get("k")), _texto(item.get("c"))
        bairro, endereco = _texto(item.get("b")), _texto(item.get("r"))
        terreno, construida = _numero(item.get("at")), _numero(item.get("ac"))

        leiloeiro, docs, pracas, nome_edital, preco = None, [], [], None, None
        if editais is None:
            modalidade, preco = "venda_direta", _numero(item.get("pr"))
        else:
            nome_edital = _texto(item.get("e"))
            edital = editais.get(item.get("e")) or {}
            normalizado = sem_acento(nome_edital)
            modalidade = ("licitacao" if normalizado.startswith("licitacao")
                          else "extrajudicial" if normalizado.startswith("leilao") else "outro")
            datas, valores = edital.get("d") or [], item.get("v$") or []
            for posicao in range(max(len(datas), len(valores))):
                data = _data(datas[posicao]) if posicao < len(datas) else None
                valor = _numero(valores[posicao]) if posicao < len(valores) else None
                if data is None and valor is None:
                    continue
                unica = modalidade == "licitacao" and max(len(datas), len(valores)) == 1
                pracas.append(Praca(n=0 if unica else posicao + 1, data=data, lance_min=valor))
            leiloeiro = _com_site(_texto(edital.get("lei")), _texto(edital.get("site")))
            if _url(edital.get("doc")):
                docs.append(Documento("edital", _url(edital["doc"]), nome_edital))

        if sem_acento(categoria) == "rural":
            titulo = "Imóvel rural da Caixa"
        else:
            titulo = f"{categoria or 'Imóvel'} da Caixa"
        if municipio:
            titulo += f" em {municipio}/SP"
        partes = ["Imóvel ofertado pela Caixa Econômica Federal"]
        if categoria:
            partes.append(f"Tipo informado pela fonte: {categoria}")
        # Bairro e rua já têm campos próprios. Entram no texto só em terreno grande (ou sem área),
        # porque "Jardim das Chácaras" num lote de 300 m² seria lido como indício rural.
        if terreno is None or terreno >= AREA_MINIMA_M2:
            if bairro:
                partes.append(f"Bairro: {bairro}")
            if endereco:
                partes.append(f"Endereço: {endereco.rstrip(' .')}")
        if terreno:
            partes.append(f"Área do terreno: {_area_br(terreno)} m²")
        if construida:
            partes.append(f"Área construída: {_area_br(construida)} m²")
        if nome_edital:
            partes.append(nome_edital)

        return Imovel(
            id=fazer_id("ld-caixa", numero),
            fonte=self.id,
            url=URL_CAIXA.format(n=numero),
            titulo=titulo,
            descricao=". ".join(partes) + ".",
            uf="SP",
            municipio=municipio,
            bairro=bairro,
            endereco=endereco,
            area_ha=round(terreno / 10000, 4) if terreno else None,
            area_construida_m2=construida,
            modalidade=modalidade,
            origem="Caixa Econômica Federal",
            leiloeiro=leiloeiro,
            avaliacao=_numero(item.get("av")),
            pracas=pracas,
            lance_min=preco,
            ocupacao=_OCUPACAO.get(item.get("mo")),
            fotos=_foto(item.get("f")),
            docs=docs,
            categoria_fonte=categoria,
        )
