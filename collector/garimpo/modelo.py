"""Modelo de dados do Garimpo Rural (contrato entre coletor, app, widget e due diligence).

Tudo o que o coletor publica em ``data/`` segue as estruturas abaixo. O app e o
widget leem esses arquivos; qualquer mudança aqui precisa ser refletida em
``app/js/dominio/`` e em ``docs/contrato-de-dados.md``.

Convenções:
- Datas e horas em ISO 8601 com fuso de Brasília (``-03:00``).
- Valores em reais (float). Áreas em hectares (``area_ha``) e m² (construída).
- ``id`` estável entre coletas: ``<fonte>-<identificador na fonte>``, apenas ``[a-z0-9-]``.
- Campos desconhecidos ficam ``None`` (nunca texto do tipo "não informado").
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

VERSAO_ESQUEMA = 1
BRT = timezone(timedelta(hours=-3), "BRT")

# Tipos de imóvel reconhecidos (ordem = prioridade na classificação)
TIPOS = (
    "fazenda",
    "sitio",
    "chacara",
    "haras",
    "gleba",
    "area_rural",   # "imóvel rural", "área de terras", "propriedade rural" sem tipo mais específico
    "terreno",      # terreno ou lote com indício rural fraco (fica fora dos filtros padrão)
)
TIPO_ROTULO = {
    "fazenda": "Fazenda",
    "sitio": "Sítio",
    "chacara": "Chácara",
    "haras": "Haras",
    "gleba": "Gleba",
    "area_rural": "Área rural",
    "terreno": "Terreno",
}

MODALIDADES = ("judicial", "extrajudicial", "venda_direta", "licitacao", "outro")
MODALIDADE_ROTULO = {
    "judicial": "Leilão judicial",
    "extrajudicial": "Leilão extrajudicial",
    "venda_direta": "Venda direta",
    "licitacao": "Licitação",
    "outro": "Outra modalidade",
}

STATUS = ("aberto", "suspenso", "encerrado", "arrematado", "sem_lance", "cancelado", "removido")
OCUPACAO = ("ocupado", "desocupado")  # None = não informado
RAMOS = ("estadual", "trabalho", "federal")  # ramo da Justiça do leilão judicial; None = não informado

# Sinais rápidos de atenção (nível 0), calculados a partir do texto do anúncio.
# A explicação de cada um, com base legal, fica em garimpo/dd/regras.py.
SINAIS = (
    "fracao_ideal",          # venda de parte ideal / quota / percentual do imóvel
    "direitos_possessorios", # venda de posse ou de direitos, não da propriedade
    "nua_propriedade",       # usufruto reservado a terceiro
    "maior_area",            # o lote é descrito como parte de área maior (a desmembrar)
    "ocupado",               # ocupação declarada
    "arrendamento",          # arrendamento ou parceria rural mencionados
    "area_abaixo_fmp",       # área menor que a fração mínima de parcelamento do município
    "sem_matricula",         # anúncio não informa matrícula
    "debitos_arrematante",   # edital atribui débitos ao arrematante
    "passivo_ambiental",     # menção a embargo, autuação, APP ou reserva legal irregular
    "sem_georreferenciamento",
    "indisponibilidade",     # indisponibilidade de bens mencionada
    "penhoras_multiplas",    # várias penhoras (indisponibilidade tem sinal próprio)
    "recurso_pendente",      # recurso, embargos, agravo ou ação sobre o imóvel pendente
    "preco_vil_risco",       # lance mínimo abaixo de 50% da avaliação em leilão judicial
    "condominio_rural",      # lote em "condomínio" ou "loteamento" de chácaras (parcelamento a verificar)
)

_RE_ID = re.compile(r"[^a-z0-9]+")
_RE_CNJ = re.compile(r"(\d{7})-?(\d{2})\.?(\d{4})\.?(\d)\.?(\d{2})\.?(\d{4})")


def fazer_id(fonte: str, id_na_fonte: Any) -> str:
    """Monta o id estável ``fonte-identificador`` só com ``[a-z0-9-]``."""
    bruto = f"{fonte}-{id_na_fonte}".lower()
    return _RE_ID.sub("-", bruto).strip("-")


def formatar_cnj(texto: Optional[str]) -> Optional[str]:
    """Normaliza um número de processo para NNNNNNN-DD.AAAA.J.TR.OOOO (ou None)."""
    if not texto:
        return None
    m = _RE_CNJ.search(texto)
    if not m:
        return None
    n, dd, aaaa, j, tr, oooo = m.groups()
    return f"{n}-{dd}.{aaaa}.{j}.{tr}.{oooo}"


def agora() -> datetime:
    return datetime.now(BRT).replace(microsecond=0)


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BRT)
    return dt.astimezone(BRT).replace(microsecond=0).isoformat()


def de_iso(texto: Optional[str]) -> Optional[datetime]:
    if not texto:
        return None
    dt = datetime.fromisoformat(texto)
    return dt if dt.tzinfo else dt.replace(tzinfo=BRT)


@dataclass
class Praca:
    """Uma data de leilão (praça) ou o encerramento de uma venda online."""

    n: int                               # 1 = 1ª praça/leilão, 2 = 2ª; 0 = encerramento único
    data: Optional[str] = None           # ISO 8601; None se a fonte não informa
    lance_min: Optional[float] = None    # lance mínimo desta praça

    def quando(self) -> Optional[datetime]:
        return de_iso(self.data)


@dataclass
class Documento:
    tipo: str     # edital | matricula | laudo | certidao | processo | outro
    url: str
    titulo: Optional[str] = None


@dataclass
class Imovel:
    # Identidade e origem
    id: str
    fonte: str                            # id do adaptador (ex.: "caixa", "megaleiloes")
    url: str                              # página do lote na fonte (onde se dá o lance)
    titulo: str
    descricao: str = ""                   # texto do anúncio, limpo, até ~1500 caracteres

    # Classificação
    tipo: str = "area_rural"              # um de TIPOS
    confianca_rural: float = 0.0          # 0 a 1: quão seguro é que se trata de imóvel rural

    # Localização
    uf: str = "SP"
    municipio: Optional[str] = None       # nome oficial (IBGE)
    ibge: Optional[int] = None
    bairro: Optional[str] = None
    endereco: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    geo_precisao: Optional[str] = None    # "municipio" | "endereco" | "imovel"
    dist_capital_km: Optional[int] = None # linha reta da Praça da Sé à sede do município
    mesorregiao: Optional[str] = None

    # Dimensões
    area_ha: Optional[float] = None
    area_texto: Optional[str] = None      # como a fonte escreveu ("5 alqueires", "12,1 ha")
    area_construida_m2: Optional[float] = None
    # True: o anúncio menciona construção (ou há área construída); False: nega expressamente.
    tem_construcao: Optional[bool] = None
    # Frase do título ou da descrição que afirma a construção, até 200 caracteres.
    construcao_trecho: Optional[str] = None

    # Leilão
    modalidade: str = "outro"             # um de MODALIDADES
    origem: Optional[str] = None          # comitente: vara/tribunal, banco, órgão
    leiloeiro: Optional[str] = None
    processo: Optional[str] = None        # número CNJ formatado
    ramo: Optional[str] = None            # um de RAMOS; só em leilão judicial
    tribunal: Optional[str] = None        # sigla ("TJSP", "TRT15", "TRF3"); só em leilão judicial
    avaliacao: Optional[float] = None
    pracas: list[Praca] = field(default_factory=list)
    lance_atual: Optional[float] = None   # maior lance já dado, quando a fonte mostra
    aceita_parcelamento: Optional[bool] = None
    aceita_financiamento: Optional[bool] = None
    ocupacao: Optional[str] = None        # um de OCUPACAO ou None

    # Registro
    matricula: Optional[str] = None
    cartorio: Optional[str] = None
    car: Optional[str] = None             # código do CAR, se citado
    ccir: Optional[str] = None            # código do imóvel no INCRA / CCIR, se citado
    cib: Optional[str] = None             # CIB / NIRF, se citado

    # Mídia e documentos
    fotos: list[str] = field(default_factory=list)
    docs: list[Documento] = field(default_factory=list)

    # Situação e histórico (preenchidos pelo repositório de dados)
    status: str = "aberto"                # um de STATUS
    primeira_vez: Optional[str] = None    # data (AAAA-MM-DD) em que apareceu pela primeira vez
    visto_em: Optional[str] = None        # última coleta em que estava na fonte
    atualizado_em: Optional[str] = None   # última coleta em que algum campo relevante mudou
    # Outros anúncios do mesmo imóvel: [{"fonte", "url", "id"?, "lance_min"?, "proxima_data"?, "processo"?}]
    outras_fontes: list[dict] = field(default_factory=list)
    # Ids de outros registros da mesma matrícula no mesmo município (outra venda do mesmo bem).
    relacionados: list[str] = field(default_factory=list)

    # Derivados (preenchidos por garimpo.enriquecer)
    proxima_data: Optional[str] = None    # próxima praça futura no momento da coleta
    lance_min: Optional[float] = None     # lance mínimo da próxima praça (ou o menor conhecido)
    desagio_pct: Optional[float] = None   # (1 - lance_min/avaliacao) * 100
    preco_ha: Optional[float] = None
    sinais: list[str] = field(default_factory=list)          # subconjunto de SINAIS
    # {sinal: origem em até 200 caracteres}: trecho do anúncio, campo da fonte ou cálculo.
    sinais_trechos: dict[str, str] = field(default_factory=dict)
    # {"data", "fonte", "url", "lance_min"}: outro anúncio do mesmo imóvel com leilão antes.
    data_divergente: Optional[dict] = None
    # {"lance_min", "fonte", "url", "data"}: outro anúncio do mesmo imóvel, para a mesma data, com lance menor.
    lance_divergente: Optional[dict] = None
    nota: Optional[int] = None                                # 0 a 100
    nota_fatores: list[dict] = field(default_factory=list)   # [{"fator":..., "pontos":..., "texto":...}]

    # Conferência na página oficial do lote (garimpo.oficial), quando a coleta teve acesso ao site:
    # {"em", "site", "lido", "motivo"?, "metodo"?, "confere"?, "situacao"?, "situacao_texto"?, "modalidade"?,
    #  "compre_ja"?, "corrigido"?: [{"campo", "de", "para"}], "rotulos"?, "avisos"?}
    oficial: Optional[dict] = None

    # Uso interno da coleta (não é publicado): categoria que a fonte atribuiu ao anúncio
    # ("Rural", "Imóveis Rurais", "Terrenos"...). Serve de pista para a classificação.
    categoria_fonte: Optional[str] = None

    def para_dict(self) -> dict:
        d = asdict(self)
        d.pop("categoria_fonte", None)
        return {k: v for k, v in d.items() if v not in (None, [], "", {})}

    @staticmethod
    def de_dict(d: dict) -> "Imovel":
        dados = dict(d)
        dados["pracas"] = [Praca(**p) for p in dados.get("pracas", [])]
        dados["docs"] = [Documento(**x) for x in dados.get("docs", [])]
        conhecidos = {f for f in Imovel.__dataclass_fields__}
        return Imovel(**{k: v for k, v in dados.items() if k in conhecidos})


@dataclass
class SaudeFonte:
    """Resultado da coleta de uma fonte (vai para data/meta.json)."""

    id: str
    nome: str
    ok: bool
    itens: int = 0                 # imóveis rurais em SP aproveitados
    brutos: int = 0                # registros lidos antes dos filtros
    erro: Optional[str] = None
    coletado_em: Optional[str] = None
    duracao_s: Optional[float] = None
    aviso: Optional[str] = None    # ex.: "0 itens: layout pode ter mudado"


@dataclass
class Mudanca:
    """Evento do histórico (data/mudancas.json)."""

    quando: str
    id: str
    tipo: str                      # novo | preco | data | status | removido | voltou
    titulo: str
    municipio: Optional[str] = None
    de: Any = None
    para: Any = None
