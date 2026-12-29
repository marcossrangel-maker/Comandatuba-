"""Enriquecimento dos anúncios: local, dados do texto, leilão, sinais de atenção e nota.

Entrada: um :class:`~garimpo.modelo.Imovel` como o adaptador da fonte o montou.
Saída: uma cópia completada, ou ``None`` quando o anúncio está fora do escopo (fora de São
Paulo, município não identificado ou imóvel que não é rural). A entrada nunca é alterada.

Os sinais e a nota saem apenas do texto do anúncio. Servem para triagem: um sinal ausente
não significa que o problema não exista, e a nota não é recomendação de compra.
"""
from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

from . import municipios
from .classificar import classificar
from .modelo import (
    BRT,
    OCUPACAO,
    SINAIS,
    STATUS,
    TIPO_ROTULO,
    Imovel,
    Praca,
    de_iso,
    formatar_cnj,
    iso,
)
from .texto import (
    AREA_MAX_HA,
    AREA_MIN_HA,
    detectar_ocupacao,
    extrair_car,
    extrair_ccir,
    extrair_cib,
    extrair_matricula,
    extrair_processo,
    limpar,
    parse_area,
    parse_area_construida,
    parse_data_hora,
    sem_acento,
)

__all__ = [
    "enriquecer",
    "recalcular_derivados",
    "proxima_praca",
    "detectar_sinais",
    "calcular_nota",
    "carregar_fmp",
    "PESOS_PADRAO",
    "AVISO_NOTA",
]

_log = logging.getLogger(__name__)

DESCRICAO_MAX = 1500
TITULO_MAX = 200
ARQUIVO_FMP = Path(__file__).with_name("dados") / "fmp_sp.json"
DIST_MAX_COORDENADA_KM = 100  # coordenada da fonte mais longe que isso da sede é descartada

AVISO_NOTA = (
    "A nota é apenas um auxílio de triagem, calculado sobre o texto do anúncio. "
    "Não é recomendação de compra e não substitui a análise do edital e da matrícula."
)

PESOS_PADRAO: dict[str, float] = {
    "base": 50,
    # deságio: pontos por ponto percentual abaixo da avaliação, com teto
    "desagio_por_ponto": 0.5,
    "desagio_max": 25,
    # distância em linha reta da capital
    "dist_ate_100": 12,
    "dist_ate_150": 8,
    "dist_ate_200": 4,
    "dist_acima_300": -5,
    # área
    "area_05_a_20": 8,
    "area_20_a_50": 4,
    "area_abaixo_02": -5,
    "area_acima_200": -5,
    # atributos e documentação
    "benfeitorias": 6,
    "atributos_naturais": 4,
    "matricula": 3,
    "edital": 2,
    # sinais de atenção
    "direitos_possessorios": -35,
    "fracao_ideal": -30,
    "nua_propriedade": -30,
    "area_abaixo_fmp": -12,
    "passivo_ambiental": -10,
    "ocupado": -8,
    "condominio_rural": -8,
    "arrendamento": -6,
    "debitos_arrematante": -6,
    "recurso_pendente": -6,
    "sem_matricula": -15,
    "penhoras_multiplas": -3,
}

_TEXTO_SINAL = {
    "direitos_possessorios": "o anúncio indica venda de posse ou de direitos, não da propriedade",
    "fracao_ideal": "o anúncio indica venda de parte ideal do imóvel",
    "nua_propriedade": "o anúncio indica nua-propriedade ou usufruto de terceiro",
    "area_abaixo_fmp": "área menor que a fração mínima de parcelamento do município",
    "passivo_ambiental": "há menção a autuação, embargo ou passivo ambiental",
    "ocupado": "imóvel declarado como ocupado",
    "condominio_rural": "lote em condomínio ou loteamento de chácaras (parcelamento a verificar)",
    "arrendamento": "há menção a arrendamento, parceria ou comodato",
    "debitos_arrematante": "o anúncio atribui débitos ao comprador",
    "recurso_pendente": "há menção a recurso ou embargos pendentes",
    "sem_matricula": "o anúncio informa que o imóvel não tem matrícula",
    "penhoras_multiplas": "há várias penhoras mencionadas",
}


# --------------------------------------------------------------------------- #
# Expressões dos sinais (aplicadas a texto minúsculo, sem acentos)
# --------------------------------------------------------------------------- #

def _re(padrao: str) -> re.Pattern[str]:
    return re.compile(padrao)


# nome do bem a que uma fração ou um direito pode se referir
_BEM = r"(?:imove(?:l|is)|bem|sitio|fazenda|chacara|gleba|propriedade|terreno)"
# adjetivo remissivo entre o artigo e o bem ("do referido imóvel")
_REFERIDO = r"(?:(?:referid|descrit|mencionad|citad|supracitad|penhorad|mesm)\w+\s+)?"
# quem compra
_COMPRADOR = r"(?:arrematante|comprador|adquirente|licitante\s+vencedor)"

# fim de frase (o ponto de abreviatura é tratado em _frases)
_RE_FIM_FRASE = _re(r"[.!?;]+(?=\s|$)|[|•]")
# abreviaturas cujo ponto não encerra a frase
_ABREVIATURAS = frozenset(
    "art arts n no nº fls fl av r sr sra dr dra inc par mat matr proc aprox cc cpc ltda jd pq vl "
    "sta sto num obs cf rod estr".split()
)
# negação que desfaz o que vem depois ("livre de penhoras", "não consta recurso")
_RE_NEGACAO = _re(
    r"\b(?:nao\s+(?:ha\b|havendo|consta\w*|existe\w*|possui\w*|tem\b|se\s+trata|se\s+verific\w+|foi\b|foram\b|"
    r"incide\w*|recai\w*)|sem(?!\s+prejuizo)\b|livres?(?:\s+e\s+desembaracad\w+)?\s+de\b|desembaracad\w+\s+de\b|"
    r"isent\w+\s+de\b|inexist\w+|nenhum\w*|ausencia\s+de\b)"
)
# ponto em que a negação anterior deixa de valer
_RE_FIM_NEGACAO = _re(r"\b(?:mas|porem|contudo|entretanto|todavia)\b|,\s*(?:com|possui\w*|tem|conta|apresenta|ha)\b")
# hipótese ou fórmula genérica ("eventuais", "caso haja"), que não afirma nada sobre o imóvel
_RE_HIPOTESE = _re(
    r"(?<![-\w])(?:caso|se(?!\s+trata)|quando|eventual\w*|eventuais|possive(?:l|is)|porventura|acaso|"
    r"na\s+hipotese|havendo|ainda\s+que|mesmo\s+que|(?<!ou )seja\w*|esteja\w*|estiver\w*)(?![-\w])"
)

# "fração ideal", "parte ideal", "metade ideal" e "quota-parte"
_RE_FRACAO_TERMO = _re(
    r"\b(?:frac(?:ao|oes)\s+(?:ideal|ideais)|partes?\s+(?:ideal|ideais)|metade\s+ideal|(?P<quota>(?:quota|cota)s?[\s-]+partes?))\b"
)
# percentual menor que 100 do próprio bem ("50% (cinquenta por cento) do imóvel")
_RE_FRACAO_PERCENTUAL = _re(
    rf"(?<![\d,.])\d{{1,2}}(?:[.,]\d+)?\s*(?:%|por\s+cento)\s*(?:\([^)]*\)\s*)?(?:d[oa]|sobre\s+[oa])\s+{_REFERIDO}"
    rf"(?:{_BEM}|nua[\s-]+propriedade)\b"
)
# "fração de 5%" e percentual que abre o título ("(25%) Imóvel Rural")
_RE_FRACAO_DECLARADA = _re(
    rf"\bfrac(?:ao|oes)\s+(?:de|correspondente\s+a|equivalente\s+a)\s+\d{{1,2}}(?:[.,]\d+)?\s*%|"
    rf"^\(?\s*\d{{1,2}}(?:[.,]\d+)?\s*%\s*\)?\s*(?:-\s*)?(?:{_BEM}|nua[\s-]+propriedade)\b"
)
# fração ordinária do próprio bem ("1/3 do imóvel", "metade do sítio")
_RE_FRACAO_ORDINARIA = _re(
    rf"(?:(?<![\d/])(?P<num>\d{{1,2}})\s*/\s*(?P<den>\d{{1,3}})(?![\d/])(?:\s*avos)?|\b(?:metade|um\s+terco|dois\s+tercos|um\s+quarto|um\s+quinto|um\s+sexto))"
    rf"\s*(?:\([^)]*\)\s*)?(?:d[oa]|sobre\s+[oa])\s+{_REFERIDO}{_BEM}\b"
)
# fração ideal de condomínio edilício (apartamento), que não é venda de parte do imóvel
_RE_CONDOMINIO_EDILICIO = _re(
    r"\bcoisas\s+(?:e\s+\w+\s+)?(?:de\s+(?:uso\s+)?(?:e\s+propriedade\s+)?)?comu(?:m|ns)\b|"
    r"\b(?:areas?|partes?)\s+(?:de\s+uso\s+)?comu(?:m|ns)\b|\bedificio\b|\bunidade\s+autonoma\b|\bapartamento\b|\bvaga\s+de\s+garagem\b|"
    r"\bno\s+respectivo\s+terreno\b|\b(?:no|do)\s+terreno\s+de\s+\d+[.,]\d+\s*%"
)
# quota do cônjuge ou coproprietário paga com o produto da venda (vende-se o imóvel inteiro)
_RE_QUOTA_NO_PRECO = _re(r"\bproduto\s+d[ae]\s+(?:alienacao|arrematacao|venda)\b|\bsobre\s+o\s+produto\b|\bart(?:igo)?\.?\s*843\b")
# "quota-parte" de despesas ou dívidas, não do imóvel
_RE_QUOTA_DE_DESPESA = _re(r"\s*(?:\w+\s+)?(?:d[ao]s?\s+|de\s+|no\s+|nas?\s+)(?:despesas?|taxas?|rateio|debitos?|dividas?|custas|condomini\w+)\b")
# contexto antes da fração que mostra outra coisa (reserva legal, entrada, comissão...)
_RE_PERCENTUAL_ANTES = _re(
    r"\b(?:reserva\s+(?:legal|florestal)|matas?|app|preservacao|pastage\w+|entrada|sinal|comissao|multa|desconto|"
    r"financ\w+|parcel\w+|caucao)\b[^,:]{0,45}$"
)
# contexto depois da fração que mostra uso do solo ("20% do imóvel é de mata")
_RE_PERCENTUAL_DEPOIS = _re(
    r"\s*,?\s*(?:(?:e|esta|sao|encontra-se)\s+)?(?:compost|cobert|formad|ocupad[oa]\s+(?:por|com)|destinad|plantad|"
    r"preservad|mecaniza|aproveitav|de\s+(?:mata|reserva|pasto|pastage)|com\s+(?:mata|pasto|pastage|cana|eucalipto))"
)

# venda de posse ou de direitos aquisitivos, hereditários ou do devedor fiduciante
_RE_DIREITOS = _re(
    r"\bdireitos?\s+possessorios?\b|\bdireitos?\s+de\s+posse\b|\bdireitos?\s+hereditarios?\b|\bdireitos?\s+aquisitivos?\b|"
    r"\bdireitos\s+(?:d[eoa]s?\s+)?(?:compromissari[oa]|promitente|promissari[oa])[\s-]+(?:comprador|vendedor|adquirente)\w*|"
    r"\bdireitos\s+decorrentes\s+d[aeo]s?\s+(?:contrato|compromisso|promessa|instrumento|alienacao|cessao|escritura)\b|"
    r"\bleilao\s+d[eo]s?\s+direitos\b|\(\s*direitos\s*\)|"
    r"\bdireitos\s*(?:\([^)]{0,30}\)\s*)?d[oe]\s+contrato\s+de\s+alienacao\b|"
    r"^direitos(?=$|\s*[-:]|\s+e\s+frac)|^direitos\s+d[oa]\s+(?:imovel|lote|chacara|sitio|apartamento|gleba|terreno)\b|"
    r"\bdireitos\s+(?:d[oea]s?\s+)?(?:devedor\w*[\s-]+)?fiduciantes?\b|"
    r"\bdireitos\s+(?:(?:que|o|a|os|as|d[oa]s?|executad[oa]s?|devedor\w*|possu\w+|detem|tem|pertencentes?|aos?|"
    rf"titularidade|de)\s+){{0,8}}sobre\s+(?:(?:o|um|os|uma|a|as)\s+)?{_REFERIDO}(?:{_BEM}|lote|area|casa|apartamento|predio)\b"
    r"(?!\s+(?:de\s+uso\s+)?comu)"
)
# cessão de direitos
_RE_CESSAO = _re(r"\bcess(?:ao|oes)\s+de\s+direitos\b")
# cláusula que proíbe ceder os direitos da arrematação (regra do leilão, não do imóvel)
_RE_CESSAO_VEDADA = _re(
    r"\b(?:vedad\w+|proibid\w+|nao\s+(?:e|sera|serao|sao)\s+(?:permitid|admitid|aceit)\w+)\b|"
    r"\bcessao\s+de\s+direitos\s+(?:d[ae]\s+|sobre\s+a\s+)?arrematacao\b"
)
# "posse do imóvel" só quando é o que se vende ("imissão na posse" não conta)
_RE_POSSE = _re(
    r"\b(?:venda|leilao|alienacao|arrematacao|penhora|cessao|objeto)\s*(?:d[aeo]s?\s+|:\s*)(?:a\s+)?posse\b(?!\s+direta)|"
    r"\b(?:apenas|somente|tao[\s-]somente|mera|simples)\s+(?:a\s+|da\s+|de\s+)?posse\b(?!\s+direta)|"
    rf"\bposse\s+(?:d[eo]|sobre)\s+(?:o\s+|um\s+)?{_BEM}\s+(?:rural\s+)?sem\s+(?:titulo|escritura|matricula|registro)\b"
)

# nua-propriedade ou nu-proprietário
_RE_NUA = _re(r"\bnua?[\s-]+propriedade\b|\bnu[\s-]+proprietari[oa]s?\b")
# usufruto reservado ou instituído em favor de alguém (não o uso comum da palavra)
_RE_USUFRUTO = _re(
    r"\b(?:reserva\w*|institui\w+|constitui\w+|gravad\w+\s+(?:com|de|por)|onerad\w+\s+(?:com|por)|clausula\s+de|"
    r"sujeit\w+\s+ao?)\s+(?:(?:o|a|de|do|um)\s+){0,2}(?:direito\s+(?:real\s+)?de\s+)?usufruto\b|"
    r"\busufruto\s+(?:vitalicio|temporario|reservado|instituido|constituido|registrado|averbado|em\s+(?:favor|nome)|"
    r"a\s+favor|pertencente)|\busufrutuari[oa]s?\b"
)
# usufruto já extinto, cancelado ou renunciado
_RE_USUFRUTO_EXTINTO = _re(
    r"\busufruto\b(?:(?!\bsera\b|\bserao\b|\bate\b)[^.;]){0,60}?\b(?:extint|cancelad|baixad|renunciad)\w*|"
    r"\b(?:extincao|extint[oa]|cancelamento|cancelad[oa]|baixa|renuncia)\s+(?:(?:d[eoa]|ao?)\s+)?(?:referid[oa]\s+|o\s+)?usufruto\b|"
    r"\b(?:livre\s+de|sem)\s+(?:qualquer\s+)?usufruto\b"
)

# arrendamento, parceria rural ou comodato
_RE_ARRENDAMENTO = _re(
    r"\b(?:sub)?arrendad[oa]s?\b|\barrendamentos?\b(?!\s+(?:mercantil|residencial))|\barrendatari[oa]s?\b|"
    r"\bparceria\s+(?:agricola|rural|pecuaria|agropecuaria)\b|\bcontratos?\s+de\s+parceria\b|\bcomodat(?:o|ari[oa])s?\b"
)
# arrendamento apenas como possibilidade de uso ("ideal para arrendamento")
_RE_ARRENDAMENTO_POTENCIAL = _re(
    r"\b(?:ideal|otim[oa]|excelente|potencial|possibilidade|apt[oa]|opcao|pode\s+ser|podendo\s+ser|vocacao|bom|boa)\s+"
    r"(?:(?:para|a|de|o|ser)\s+){0,2}$"
)

# termo que indica débito do imóvel (despesas de transferência não contam)
_RE_DEBITO = _re(
    r"\b(?:debitos?|dividas?|iptu|itr|tributos?|condomini(?:al|ais)|(?:despesas?|taxas?|cotas?|quotas?)\s+(?:de\s+|do\s+)?condomini\w+)\b|"
    r"\bcondominio\s*:"
)
# atribuição ao comprador ("por conta do arrematante", "sob responsabilidade do comprador")
_RE_ATRIBUICAO = _re(
    r"\b(?:por\s+conta|a\s+cargo|as\s+expensas|(?:sob|de)\s+(?:a\s+)?(?:(?:inteira|exclusiva|total|unica)\s+)?responsabilidade)\s+"
    r"(?:(?:exclusiva|unica|total|inteira)\s+)?(?:e\s+risco\s+)?(?:d[oa](?:\(a\))?|de)\s+(?:(?:futur[oa]|nov[oa])\s+)?"
    rf"{_COMPRADOR}|"
    rf"\bresponsabilidade\b[^.;]{{0,80}}?\bsera\s+d[oa]\s+{_COMPRADOR}|"
    rf"\b(?:cabe|cabera|caberao|cabendo|compete|competira)\s+ao?\s+{_COMPRADOR}(?!\s+(?:verificar|pesquisar|consultar|apurar|certificar|se\s+informar|informar))"
)
# o comprador como sujeito ("o arrematante arcará com os débitos")
_RE_COMPRADOR_ARCA = _re(
    rf"\b{_COMPRADOR}(?:\(a\))?\s+(?:arcar\w+|respondera|respondem|assumir\w+|pagara|quitara|suportara|"
    r"(?:devera|ficara)\s+(?:arcar|quitar|pagar|assumir|suportar|responder|responsavel)|(?:e|sera)\s+(?:o\s+)?responsavel)\b"
)
# divisão de uma frase em orações que tratam de assuntos diferentes
_RE_ORACAO = _re(
    r",\s*(?=(?:ficando|cabendo|correndo|sendo\s+que|devendo|enquanto|ja|mas|porem)\b)|"
    r"\s+(?:enquanto|mas|porem)\s+|\s+e\s+(?=(?:o|a)\s+(?:arrematante|comprador|adquirente)\b)"
)
# pronome que retoma o débito citado na oração anterior
_RE_RETOMADA = _re(r"\b(?:estes?|estas|esses?|essas|os\s+mesmos|as\s+mesmas|tais|referidos?|ambos)\b")
# negação específica de débitos
_RE_DEBITO_NEGADO = _re(
    r"\bnao\s+(?:sera\w*|e|sao|ficara\w*|estara\w*|correra\w*|cabera\w*|ha|havera\w*|existe\w*|respondera\w*|arcara\w*|recaira\w*)\b|"
    r"\bnenhum\w*|\bsem\s+(?:quaisquer\s+)?(?:debitos?|dividas?|onus)\b|\blivres?(?:\s+e\s+desembaracad\w+)?\s+de\b|\bisent\w+|\binexist\w+"
)
# exceção que retira algo da atribuição ("exceto débitos de IPTU")
_RE_EXCECAO = _re(r"\b(?:exceto|salvo|a\s+excecao|com\s+excecao|excetuad\w+|ressalvad\w+|excluid\w+|excluind\w+)\b.*")
# ressalva de praxe que não muda a atribuição
_RE_RESSALVA_DE_PRAXE = _re(
    r"\b(?:salvo|ressalvad\w+)\s+(?:se\s+)?(?:(?:a|as)\s+)?(?:disposic|determinac|estipulac)\w+\s+(?:judicial\s+)?(?:em\s+contrario|divers\w+)(?:\s+no\s+edital)?"
)
# exceção que livra o comprador justamente das dívidas antigas
_RE_EXCECAO_DAS_ANTIGAS = _re(r"\banterior\w*|\bsub[\s-]?rog\w+|\bvencid\w+|\bpreco\b|\bproduto\b")
# tributos futuros, que são sempre de quem compra
_RE_DEBITO_FUTURO = _re(
    r"\ba\s+partir\s+d|\b(?:apos|depois\s+d)\w*\s+(?:a\s+)?(?:data|arrematacao|imissao|assinatura|alienacao|compra)|"
    r"\bposterior\w*|\bfutur[oa]s\b|\bvincend\w+|\bvenham\s+a\s+(?:vencer|incidir)"
)
# dívidas antigas (prevalecem sobre a ressalva de tributos futuros)
_RE_DEBITO_ANTIGO = _re(r"\banterior\w*|\bvencid\w+|\batrasad\w+|\bem\s+atraso\b|\bexistentes?\b|\bpendentes?\b|\bem\s+aberto\b")
# tributos da própria transferência, que não são dívida
_RE_TRIBUTO_DE_TRANSFERENCIA = _re(r"\btransferencia\b|\btransmissao\b|\bregistro\b|\bitbi\b")

# dano, autuação ou embargo ambiental
_RE_AMBIENTAL = _re(
    r"\bembargos?\s+ambienta(?:l|is)\b|\barea\s+embargada\b|"
    r"\bembargad[oa]s?\s+pel[oa]\s+(?:ibama|cetesb|policia\s+(?:militar\s+)?ambiental|orgao\s+ambiental)\b|"
    r"\bautos?\s+de\s+infracao\s+ambienta(?:l|is)\b|\binfrac(?:ao|oes)\s+ambienta(?:l|is)\b|\bmultas?\s+ambienta(?:l|is)\b|"
    r"\bpassivos?\s+ambienta(?:l|is)\b|\brecuperacao\s+d[ea]s?\s+areas?\s+degradadas?\b|\bdesmatamento\b|"
    r"\btermo\s+de\s+ajustamento\s+de\s+conduta\b"
)
# órgão ambiental, que só conta junto de autuação, multa ou embargo
_RE_ORGAO_AMBIENTAL = _re(r"\b(?:ibama|cetesb)\b")
# ato de fiscalização
_RE_AUTUACAO = _re(r"\b(?:autuac\w+|autuad[oa]s?|autos?\s+de\s+infracao|multas?|embargos?|embargad[oa]s?|infrac\w+)\b")
# desmatamento citado como algo a evitar
_RE_AMBIENTAL_PREVENCAO = _re(r"\b(?:proibid\w+|vedad\w+|contra|combate|prevencao|evitar|protecao)\b[^,]{0,25}$")
# "TAC" em maiúsculas (procurado no texto original); tarifa bancária não conta
_RE_TAC = _re(r"\bTAC\b(?!\s*[(-]?\s*(?:[Tt]axa|[Tt]arifa))")

# falta de georreferenciamento ou georreferenciamento deixado para o comprador
_GEO = r"geo[\s-]?r{1,2}eferenci"
_RE_SEM_GEO = _re(
    rf"\bnao\s+(?:(?:esta|e|foi|se\s+encontra|encontra-se)\s+)?(?:(?:devidamente|ainda)\s+)?{_GEO}ad[oa]s?\b|"
    rf"\b(?:nao\s+(?:possui|ha|tem|consta|foi\s+(?:realizado|feito|efetuado))\s+(?:o\s+)?|sem\s+(?:o\s+)?|"
    rf"(?:falta|ausencia)\s+de\s+|pendente\s+(?:de|o)\s+){_GEO}amento\b|"
    rf"\b{_GEO}amento\s+(?:(?:esta|encontra-se)\s+)?pendente\b|"
    rf"\b{_GEO}amento\b[^.;]{{0,60}}?\b(?:por\s+conta|a\s+cargo|responsabilidade|as\s+expensas)\b[^.;]{{0,30}}?\b{_COMPRADOR}\b|"
    rf"\b{_COMPRADOR}\s+(?:devera|sera\s+responsavel|arcara)\b[^.;]{{0,50}}?\b{_GEO}amento\b"
)
# cláusula condicional sobre georreferenciamento (texto padrão de edital)
_RE_GEO_CONDICIONAL = _re(r"\b(?:quando|caso|se\s+for|se\s+necessario|se\s+exigid\w+|se\s+houver|na\s+hipotese)\b")

# recurso, agravo ou embargos ainda não julgados
_RE_RECURSO = _re(
    r"\brecursos?\s+(?:\w+\s+){0,2}?pendentes?\b(?!\s+de\s+(?:liberacao|pagamento))|\bpendentes?\s+de\s+julgamento\b|"
    r"\bsub[\s-]?judice\b|\bagravo\s+de\s+instrumento\b[^.;]{0,80}?\bpendente|\bpendente[^.;]{0,60}?\bagravo\s+de\s+instrumento\b|"
    r"\bembargos\b[^.;]{0,60}?\bpendentes?\b|\bpendem?\s+(?:de\s+julgamento\s+)?(?:os?\s+)?(?:recursos?|agravo|embargos|apelacao)\b"
)
# "recursos" no sentido de dinheiro
_RE_RECURSO_DINHEIRO = _re(r"\brecursos?\s+(?:propri|d[oe]\s+fgts|financeir)")

# cada menção a penhora
_RE_PENHORA = _re(r"\bpenhoras?\b")
# várias penhoras declaradas de forma expressa
_RE_PENHORAS_DECLARADAS = _re(
    r"\b(?:diversas|varias|multiplas|inumeras|tres|quatro|cinco|seis|outras\s+(?:duas|tres|quatro))\s+penhoras\b|"
    r"(?<![\d.,/])(?:[3-9]|[1-9]\d)\s+penhoras\b"
)
# penhora do próprio processo do leilão: peças processuais antes da palavra
_RE_PENHORA_PECA = _re(r"\b(?:auto|termo|laudo|intimacao|mandado|conversao\s+em|reducao\s+a\s+termo\s+da)\s+(?:(?:de|da)\s+)?$")
# penhora do próprio processo do leilão: qualificação depois da palavra
_RE_PENHORA_PROPRIA = _re(
    r"\s*,?\s*(?:exequenda|on[\s-]?line|destes?\b|desta\b|nestes\b|nesta\b|nos\s+presentes\s+autos|no\s+rosto|da\s+presente)"
)
# número do ato na matrícula antes da penhora ("Av.5", "R-12")
_RE_ATO_MATRICULA = _re(r"\b(?:r|av)\s*[.\-]?\s*(\d{1,3})\b[^.;]{0,30}$")

# parcelamento em chácaras ou sítios
_RE_CONDOMINIO_CHACARAS = _re(
    r"\b(?:condominio|loteamento)\s+(?:(?:fechado|rural|residencial)\s+)?(?:de|das)\s+(?:chacaras|sitios)\b|\bchacaras?\s+de\s+recreio\b"
)
# lote numerado de loteamento (só conta para chácara)
_RE_LOTE_DE_LOTEAMENTO = _re(
    r"\blote\s*(?:(?:n|nº|no|numero)\s*[.ºo]*\s*)?[\w-]{1,6}\s*,?\s*(?:(?:da\s+)?quadra\s*[\w-]{1,4}\s*,?\s*)?do\s+loteamento\b"
)
# fração de um todo mantido em condomínio
_RE_FRACAO_EM_CONDOMINIO = _re(r"\bfrac(?:ao|oes)\b[^.;]{0,60}?\bem\s+condominio\b(?!\s+(?:edilicio|edificio))")

# declaração de que o imóvel não tem matrícula
_RE_SEM_MATRICULA = _re(
    r"\bsem\s+matricula\b|\bnao\s+(?:possui|tem|ha|consta)\s+(?:(?:registro\s+de|numero\s+de)\s+)?matricula\b|"
    r"\bimovel\s+(?:\w+\s+)?nao\s+(?:(?:esta|foi|e)\s+)?(?:registrado|matriculado)\b(?!\s+(?:no|na|junto\s+ao)\s+(?:car|sigef|incra|ccir|prefeitura))|"
    r"\bimovel\s+sem\s+registro\b|\bnao\s+(?:(?:esta|e|foi)\s+)?matriculado\s+(?:no|em)\s+(?:cartorio|registro)\b"
)
# matrícula do leiloeiro na Junta Comercial
_RE_MATRICULA_DE_LEILOEIRO = _re(r"\b(?:leiloeir[oa]|junta\s+comercial|jucesp)\b")

# construção de moradia ("Casa Branca", "sede da comarca" e "residencial" não contam)
_RE_BENFEITORIA = _re(
    r"\bcasas?(?:[\s-]sede)?\b(?!\s+(?:branca\b|de\s+leilo|de\s+agricultura|da\s+(?:lavoura|agricultura|moeda)))|"
    r"(?<!com )\bsede\b(?!\s+(?:d[oae]\s+(?:comarca|municipio|distrito|empresa|leiloeiro|juizo|forum|vara|cidade|prefeitura|"
    r"companhia|sindicato|associacao|banco)|em\s|na\s|no\s|social\b))|"
    r"(?<!comprovante de )\bresidencias?\b"
)
# trecho em que "casa" ou "sede" é de terceiro, não do imóvel
_RE_BENFEITORIA_DE_TERCEIRO = _re(r"\b(?:comarca|municipio|cidade|leiloeir[oa])\s+(?:de|d[ao])\s+$")

# palavras que, antes de "rio", "mata", "lago" etc., fazem delas nome de lugar ou de rua
_RE_NOME_DE_LUGAR = _re(
    r"\b(?:rua|avenida|av\.?|alameda|travessa|praca|estrada|rodovia|bairro|jardim|vila|parque|residencial|loteamento|"
    r"condominio|recanto|vale|chale|estancia|sitio|chacara|fazenda|distrito|edificio|lugar\s+denominado|denominad[oa])"
    r"(?:\s+(?:municipal|vicinal))?(?:\s+(?:d[aeo]s?))?\s+$"
)
# água, mata ou pomar no imóvel
_RE_NATUREZA = _re(
    r"(?P<nascente>\bnascentes?\b)|\brepresas?\b|\blagos?\b(?!\s+azul)|\bcorregos?\b|\bcachoeiras?\b(?!\s+(?:paulista|de\s+emas))|"
    r"\bmatas?\b(?!\s+de\s+sao)|\bpomar(?:es)?\b|\briachos?\b|\bribeirao\b(?!\s+(?:preto|pires|bonito|branco|corrente|do\s+sul|dos\s+indios|grande))|"
    r"(?:\b(?:margens?|beira|frente\s+para|divisa\s+com|banhad[oa]\s+pel[oa]|cortad[oa]\s+pel[oa]|acesso\s+ao)\s+(?:(?:do|o|um|de\s+um)\s+)?)rio\b"
    r"(?!\s+(?:de\s+janeiro|claro|preto|grande\s+da|das\s+pedras))|"
    r"\b(?:com|possui|tem)\s+(?:um\s+)?rio\b(?!\s+(?:de\s+janeiro|claro|preto|grande|das\s+pedras))"
)
# "nascente" como ponto cardeal (leste)
_RE_NASCENTE_CARDEAL = _re(r"\b(?:ao|face|sol|lado|sentido|para\s+o|pelo|no)\s+$")


# --------------------------------------------------------------------------- #
# Leitura das frases
# --------------------------------------------------------------------------- #

_TRACOS = {ord(c): "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"}


def _normalizar(*textos: str) -> str:
    return " . ".join(sem_acento(t).translate(_TRACOS) for t in textos if t)


def _frases(n: str) -> list[str]:
    frases, inicio = [], 0
    for m in _RE_FIM_FRASE.finditer(n):
        if m.group(0) == ".":
            anterior = re.search(r"([a-z0-9º]+)$", n[inicio:m.start()])
            if anterior and anterior.group(1) in _ABREVIATURAS:
                continue
        frases.append(n[inicio:m.start()].strip())
        inicio = m.end()
    frases.append(n[inicio:].strip())
    return [f for f in frases if f]


def _negado(frase: str, posicao: int, janela: int = 70, lista: bool = False) -> bool:
    """Há negação antes de ``posicao``? Com ``lista``, ela atravessa as vírgulas de uma enumeração.

    Fora das enumerações de ônus, a vírgula encerra a negação: em "sem benfeitorias, fração
    ideal de 50%", a fração continua afirmada.
    """
    antes = frase[max(0, posicao - janela):posicao]
    if not lista:
        antes = antes[antes.rfind(",") + 1:]
    cortes = list(_RE_FIM_NEGACAO.finditer(antes))
    if cortes:
        antes = antes[cortes[-1].end():]
    return bool(_RE_NEGACAO.search(antes))


def _hipotetico(frase: str, posicao: int, janela: int = 80) -> bool:
    return bool(_RE_HIPOTESE.search(frase[max(0, posicao - janela):posicao]))


def _afirmacoes(
    frases: list[str], padrao: re.Pattern[str], lista: bool = False
) -> Iterator[tuple[str, re.Match[str]]]:
    """Ocorrências do padrão que não estão negadas nem postas como hipótese."""
    for frase in frases:
        for m in padrao.finditer(frase):
            if not _negado(frase, m.start(), lista=lista) and not _hipotetico(frase, m.start()):
                yield frase, m


# --------------------------------------------------------------------------- #
# Um detector por sinal
# --------------------------------------------------------------------------- #

def _fracao_ideal(frases: list[str]) -> bool:
    for frase in frases:
        for m in _RE_FRACAO_TERMO.finditer(frase):
            antes = frase[max(0, m.start() - 70):m.start()]
            if _negado(frase, m.start()) or re.search(r"\be\s+nao\s+(?:apenas\s+|somente\s+)?(?:(?:a|de|uma)\s+)?$", antes):
                continue
            if _RE_CONDOMINIO_EDILICIO.search(frase):
                continue
            if m.group("quota") and (_RE_QUOTA_NO_PRECO.search(frase) or _RE_QUOTA_DE_DESPESA.match(frase, m.end())):
                continue
            return True
        for padrao in (_RE_FRACAO_PERCENTUAL, _RE_FRACAO_ORDINARIA, _RE_FRACAO_DECLARADA):
            for m in padrao.finditer(frase):
                partes = m.groupdict()
                if partes.get("num") and not 0 < int(partes["num"]) < int(partes["den"]) <= 100:
                    continue
                antes = frase[max(0, m.start() - 70):m.start()]
                if _negado(frase, m.start()) or _RE_PERCENTUAL_ANTES.search(antes):
                    continue
                if _RE_PERCENTUAL_DEPOIS.match(frase, m.end()) or _RE_CONDOMINIO_EDILICIO.search(frase):
                    continue
                return True
    return False


def _direitos_possessorios(frases: list[str]) -> bool:
    for frase, m in _afirmacoes(frases, _RE_DIREITOS):
        if "preferencia" not in frase[max(0, m.start() - 20):m.end()]:
            return True
    for frase, _ in _afirmacoes(frases, _RE_CESSAO):
        if not _RE_CESSAO_VEDADA.search(frase):
            return True
    return any(True for _ in _afirmacoes(frases, _RE_POSSE))


def _nua_propriedade(frases: list[str]) -> bool:
    if any(_RE_USUFRUTO_EXTINTO.search(f) for f in frases):
        return False
    return any(True for padrao in (_RE_NUA, _RE_USUFRUTO) for _ in _afirmacoes(frases, padrao))


def _arrendamento(frases: list[str]) -> bool:
    for frase, m in _afirmacoes(frases, _RE_ARRENDAMENTO):
        if not _RE_ARRENDAMENTO_POTENCIAL.search(frase[:m.start()]):
            return True
    return False


def _oracao_atribui_debito(oracao: str, anterior: str) -> bool:
    arca = _RE_COMPRADOR_ARCA.search(oracao)
    atribuicao = _RE_ATRIBUICAO.search(oracao)
    if atribuicao:
        alvo = oracao
        # "..., ficando a cargo do arrematante" e "ficando estes por conta" retomam o débito anterior
        retoma = _RE_RETOMADA.search(oracao) or (
            not oracao[atribuicao.end():].strip(" ,)") and "sub-rog" not in anterior and "subrog" not in anterior
        )
        if not _RE_DEBITO.search(alvo) and retoma:
            alvo = f"{anterior} {oracao}"
    elif arca:
        alvo = oracao[arca.end():]  # o débito precisa ser o objeto do verbo
    else:
        return False
    debitos = [m.group(0) for m in _RE_DEBITO.finditer(alvo)]
    if not debitos or _RE_DEBITO_NEGADO.search(oracao):
        return False
    if all(d.startswith("tributo") for d in debitos) and _RE_TRIBUTO_DE_TRANSFERENCIA.search(oracao):
        return False
    return not (_RE_DEBITO_FUTURO.search(oracao) and not _RE_DEBITO_ANTIGO.search(oracao))


def _debitos_arrematante(frases: list[str]) -> bool:
    for frase in frases:
        frase = _RE_RESSALVA_DE_PRAXE.sub(" ", frase)
        excecao = _RE_EXCECAO.search(frase)
        if excecao:
            if _RE_EXCECAO_DAS_ANTIGAS.search(excecao.group(0)):
                continue  # na dúvida, não marca
            frase = frase[:excecao.start()]
        anterior = ""
        for oracao in _RE_ORACAO.split(frase):
            if _oracao_atribui_debito(oracao, anterior):
                return True
            anterior = oracao
    return False


def _passivo_ambiental(frases: list[str], original: str) -> bool:
    for frase, m in _afirmacoes(frases, _RE_AMBIENTAL, lista=True):
        if m.group(0) == "desmatamento" and _RE_AMBIENTAL_PREVENCAO.search(frase[:m.start()]):
            continue
        return True
    for frase, m in _afirmacoes(frases, _RE_ORGAO_AMBIENTAL, lista=True):
        if any(not _negado(frase, a.start()) for a in _RE_AUTUACAO.finditer(frase)):
            return True
    for m in _RE_TAC.finditer(original):
        trecho = sem_acento(original[max(0, m.start() - 70):m.start()])
        if not _RE_NEGACAO.search(trecho) and not _RE_HIPOTESE.search(trecho):
            return True
    return False


def _sem_georreferenciamento(frases: list[str]) -> bool:
    for frase in frases:
        for m in _RE_SEM_GEO.finditer(frase):
            if not _RE_GEO_CONDICIONAL.search(frase) and not _hipotetico(frase, m.start()):
                return True
    return False


def _penhoras_multiplas(frases: list[str]) -> bool:
    if any(True for _ in _afirmacoes(frases, _RE_PENHORAS_DECLARADAS, lista=True)):
        return True
    atos: set[str] = set()
    avulsas = 0
    for frase, m in _afirmacoes(frases, _RE_PENHORA, lista=True):
        antes = frase[:m.start()]
        if _RE_PENHORA_PECA.search(antes) or _RE_PENHORA_PROPRIA.match(frase, m.end()):
            continue
        ato = _RE_ATO_MATRICULA.search(antes)
        if ato:
            atos.add(ato.group(1))
        else:
            avulsas += 1
    return len(atos) + avulsas >= 3


def _recurso_pendente(frases: list[str]) -> bool:
    for frase in frases:
        for m in _RE_RECURSO.finditer(frase):
            if _RE_RECURSO_DINHEIRO.match(m.group(0)):
                continue
            # a negação pode estar longe ("não consta recurso ou causa pendente de julgamento")
            if _negado(frase, m.start(), 100, lista=True) or _negado(frase, m.end(), len(m.group(0)), lista=True):
                continue
            if not _hipotetico(frase, m.start()):
                return True
    return False


def _condominio_rural(frases: list[str], tipo: Optional[str]) -> bool:
    if any(True for _ in _afirmacoes(frases, _RE_CONDOMINIO_CHACARAS)):
        return True
    if tipo == "chacara" and any(True for _ in _afirmacoes(frases, _RE_LOTE_DE_LOTEAMENTO)):
        return True
    return any(
        not _RE_CONDOMINIO_EDILICIO.search(frase) for frase, _ in _afirmacoes(frases, _RE_FRACAO_EM_CONDOMINIO)
    )


def _sem_matricula(frases: list[str]) -> bool:
    for frase in frases:
        if _RE_MATRICULA_DE_LEILOEIRO.search(frase):
            continue
        for m in _RE_SEM_MATRICULA.finditer(frase):
            if not _hipotetico(frase, m.start()):
                return True
    return False


_DETECTORES: dict[str, Callable[[list[str]], bool]] = {
    "fracao_ideal": _fracao_ideal,
    "direitos_possessorios": _direitos_possessorios,
    "nua_propriedade": _nua_propriedade,
    "arrendamento": _arrendamento,
    "debitos_arrematante": _debitos_arrematante,
    "sem_georreferenciamento": _sem_georreferenciamento,
    "penhoras_multiplas": _penhoras_multiplas,
    "recurso_pendente": _recurso_pendente,
}

# sinais recalculados a partir dos campos do imóvel, nunca herdados de uma leitura anterior
_SINAIS_DERIVADOS = frozenset({"ocupado", "preco_vil_risco", "area_abaixo_fmp"})


def detectar_sinais(titulo: str, descricao: str = "", tipo: Optional[str] = None) -> list[str]:
    """Sinais de atenção que saem só do texto (na ordem de ``modelo.SINAIS``).

    Não inclui ``ocupado``, ``preco_vil_risco`` nem ``area_abaixo_fmp``, que dependem de
    campos do imóvel. ``sem_matricula`` aqui só diz que o texto declara a falta.
    """
    original = " . ".join(t for t in (titulo, descricao) if t)
    frases = _frases(_normalizar(titulo, descricao))
    achados = {nome for nome, detector in _DETECTORES.items() if detector(frases)}
    if _passivo_ambiental(frases, original):
        achados.add("passivo_ambiental")
    if _condominio_rural(frases, tipo):
        achados.add("condominio_rural")
    if _sem_matricula(frases):
        achados.add("sem_matricula")
    return [s for s in SINAIS if s in achados]


# --------------------------------------------------------------------------- #
# Fração mínima de parcelamento
# --------------------------------------------------------------------------- #

@lru_cache(maxsize=8)
def carregar_fmp(caminho: Path = ARQUIVO_FMP) -> Mapping[int, float]:
    """Lê ``{"<ibge>": {"fmp_ha": número}}``. Sem o arquivo, o sinal fica desligado.

    Arquivo ilegível também desliga o sinal, com aviso no log.
    """
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
        itens = dados.items()
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as erro:
        _log.warning("Tabela de fração mínima de parcelamento ilegível (%s): %s", caminho, erro)
        return {}
    tabela: dict[int, float] = {}
    for chave, valor in itens:
        fmp = valor.get("fmp_ha") if isinstance(valor, dict) else None
        if str(chave).isdigit() and isinstance(fmp, (int, float)) and fmp > 0:
            tabela[int(chave)] = float(fmp)
    return tabela


# --------------------------------------------------------------------------- #
# Leilão
# --------------------------------------------------------------------------- #

def _positivo(valor: Any) -> Optional[float]:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return float(valor) if math.isfinite(valor) and valor > 0 else None


def _arredondar(valor: float) -> int:
    """Arredonda meio para cima (pontos da nota e distância)."""
    return math.floor(valor + 0.5)


def _data_de_praca(texto: Any) -> Optional[datetime]:
    if not texto:
        return None
    if isinstance(texto, str) and "T" in texto:
        try:
            return de_iso(texto)
        except ValueError:
            pass
    return parse_data_hora(texto)  # data sem hora vale até 23:59


def _ordenar_pracas(pracas: list[Praca]) -> list[Praca]:
    vistas: dict[tuple, Praca] = {}
    for p in pracas:
        nova = Praca(n=p.n, data=iso(_data_de_praca(p.data)), lance_min=_positivo(p.lance_min))
        vistas.setdefault((nova.n, nova.data, nova.lance_min), nova)
    return sorted(vistas.values(), key=lambda p: (p.data is None, p.quando() or datetime.max.replace(tzinfo=BRT), p.n))


def proxima_praca(pracas: list[Praca], agora: datetime) -> Optional[Praca]:
    """Próxima praça pela regra única do contrato de dados (``None`` se não houver)."""
    futuras = [p for p in pracas if p.data and p.quando() >= agora]
    if futuras:
        return min(futuras, key=lambda p: (p.quando(), p.n))
    sem_data = [p for p in pracas if not p.data]
    return min(sem_data, key=lambda p: p.n) if sem_data else None


def _calcular_leilao(imovel: Imovel, agora: datetime) -> None:
    imovel.pracas = _ordenar_pracas(imovel.pracas)
    imovel.avaliacao = _positivo(imovel.avaliacao)
    imovel.lance_atual = _positivo(imovel.lance_atual)
    proxima = proxima_praca(imovel.pracas, agora)
    imovel.proxima_data = proxima.data if proxima else None

    conhecidos = [p.lance_min for p in imovel.pracas if p.lance_min is not None]
    if proxima and proxima.lance_min is not None:
        imovel.lance_min = proxima.lance_min
    elif conhecidos:
        imovel.lance_min = min(conhecidos)
    else:
        imovel.lance_min = _positivo(imovel.lance_min)

    imovel.desagio_pct = None
    if imovel.lance_min and imovel.avaliacao:
        # empate vai para o par, como em garimpo.filtros e no app (desagioPct)
        imovel.desagio_pct = round((1 - imovel.lance_min / imovel.avaliacao) * 100)
    imovel.preco_ha = None
    if imovel.lance_min and imovel.area_ha:
        imovel.preco_ha = round(imovel.lance_min / imovel.area_ha, 2)

    status = sem_acento(imovel.status).replace(" ", "_")
    status = status if status in STATUS else "aberto"
    if status not in ("suspenso", "cancelado", "arrematado", "removido"):
        if not imovel.pracas:
            status = status if status in ("encerrado", "sem_lance") else "aberto"
        elif proxima:
            status = "aberto"
        else:
            status = "sem_lance" if status == "sem_lance" else "encerrado"
    imovel.status = status


# --------------------------------------------------------------------------- #
# Nota
# --------------------------------------------------------------------------- #

def _numero_br(valor: float, casas: int = 1) -> str:
    texto = f"{valor:,.{casas}f}".replace(",", "#").replace(".", ",").replace("#", ".")
    return texto[: -(casas + 1)] if casas and texto.endswith("," + "0" * casas) else texto


def _afirma(frases: list[str], padrao: re.Pattern[str], descartar: Callable[[str, re.Match[str]], bool]) -> bool:
    return any(not descartar(f, m) for f, m in _afirmacoes(frases, padrao))


def _tem_benfeitoria(frases: list[str]) -> bool:
    return _afirma(frases, _RE_BENFEITORIA, lambda f, m: bool(_RE_BENFEITORIA_DE_TERCEIRO.search(f[:m.start()])))


def _tem_natureza(frases: list[str]) -> bool:
    def descartar(frase: str, m: re.Match[str]) -> bool:
        antes = frase[:m.start()]
        if m.group("nascente") and _RE_NASCENTE_CARDEAL.search(antes):
            return True
        return bool(_RE_NOME_DE_LUGAR.search(antes))

    return _afirma(frases, _RE_NATUREZA, descartar)


def _pesos(pesos: Optional[Mapping[str, float]]) -> dict[str, float]:
    desconhecidos = set(pesos or ()) - set(PESOS_PADRAO)
    if desconhecidos:
        raise ValueError(f"Pesos desconhecidos: {', '.join(sorted(desconhecidos))}")
    return {**PESOS_PADRAO, **(pesos or {})}


def calcular_nota(
    imovel: Imovel,
    pesos: Optional[Mapping[str, float]] = None,
    *,
    benfeitorias: bool = False,
    atributos_naturais: bool = False,
) -> tuple[int, list[dict]]:
    """Nota de triagem (0 a 100) e os fatores que a compõem, do maior para o menor.

    Benfeitorias e atributos naturais são lidos do título e da descrição; os dois argumentos
    os afirmam quando já foram apurados num texto maior que o guardado.
    """
    p = _pesos(pesos)
    fatores: list[dict] = []

    def somar(fator: str, pontos: float, explicacao: str) -> None:
        inteiro = _arredondar(pontos)
        if inteiro:
            fatores.append({"fator": fator, "pontos": inteiro, "texto": explicacao})

    if imovel.desagio_pct is not None and imovel.desagio_pct > 0:
        somar("desagio", min(imovel.desagio_pct * p["desagio_por_ponto"], p["desagio_max"]),
              f"{_arredondar(imovel.desagio_pct)}% abaixo da avaliação")

    km = imovel.dist_capital_km
    if km is not None:
        faixa = ("dist_ate_100" if km <= 100 else "dist_ate_150" if km <= 150
                 else "dist_ate_200" if km <= 200 else "dist_acima_300" if km > 300 else None)
        if faixa:
            somar("distancia", p[faixa], f"a {_numero_br(km, 0)} km de São Paulo (linha reta)")

    ha = imovel.area_ha
    if ha is not None:
        faixa = ("area_abaixo_02" if ha < 0.2 else "area_05_a_20" if 0.5 <= ha <= 20
                 else "area_20_a_50" if 20 < ha <= 50 else "area_acima_200" if ha > 200 else None)
        if faixa:
            somar("area", p[faixa], f"área de {_numero_br(ha, 2 if ha < 1 else 1)} ha")

    frases = _frases(_normalizar(imovel.titulo, imovel.descricao))
    if benfeitorias or (imovel.area_construida_m2 or 0) > 0 or _tem_benfeitoria(frases):
        somar("benfeitorias", p["benfeitorias"], "há menção a casa, sede ou área construída")
    if atributos_naturais or _tem_natureza(frases):
        somar("atributos_naturais", p["atributos_naturais"], "há menção a água, mata ou pomar")
    if imovel.matricula:
        somar("matricula", p["matricula"], "matrícula identificada")
    if any(d.tipo == "edital" for d in imovel.docs):
        somar("edital", p["edital"], "edital disponível")

    for sinal in imovel.sinais:
        if sinal in _TEXTO_SINAL:
            somar(sinal, p[sinal], _TEXTO_SINAL[sinal])

    nota = _arredondar(p["base"] + sum(f["pontos"] for f in fatores))
    fatores.sort(key=lambda f: (-abs(f["pontos"]), f["fator"]))
    return max(0, min(100, nota)), fatores


def _sinais_derivados(imovel: Imovel, sinais: set[str], fmp: Optional[Mapping[int, float]]) -> list[str]:
    """Junta aos sinais de texto os que dependem dos campos do imóvel."""
    sinais = sinais - {"ocupado", "preco_vil_risco", "area_abaixo_fmp"}
    if imovel.ocupacao == "ocupado":
        sinais.add("ocupado")
    if imovel.modalidade == "judicial" and imovel.lance_min and imovel.avaliacao:
        if imovel.lance_min < 0.5 * imovel.avaliacao:
            sinais.add("preco_vil_risco")
    tabela = carregar_fmp(ARQUIVO_FMP) if fmp is None else fmp
    minimo = tabela.get(imovel.ibge) if imovel.ibge is not None else None
    if minimo and imovel.area_ha and imovel.area_ha < minimo:
        sinais.add("area_abaixo_fmp")
    if imovel.matricula:
        sinais.discard("sem_matricula")
    return [s for s in SINAIS if s in sinais]


# --------------------------------------------------------------------------- #
# Preenchimento dos campos
# --------------------------------------------------------------------------- #

def _opcional(valor: Any, limite: Optional[int] = None) -> Optional[str]:
    return limpar(valor, limite) or None


def _copiar(imovel: Imovel) -> Imovel:
    return replace(
        imovel,
        pracas=[replace(p) for p in imovel.pracas],
        docs=[replace(d) for d in imovel.docs],
        fotos=list(imovel.fotos),
        outras_fontes=[dict(o) for o in imovel.outras_fontes],
        sinais=list(imovel.sinais),
        nota_fatores=[dict(f) for f in imovel.nota_fatores],
    )


_OUTRAS_UFS = frozenset("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SE TO".split())


def _localizar(imovel: Imovel, texto_de_local: str) -> bool:
    """Preenche município, coordenadas e distância. ``False`` se não for possível situar em SP."""
    if sem_acento(imovel.uf) not in ("", "sp", "sao paulo"):
        return False
    municipio = municipios.achar(imovel.municipio) if imovel.municipio else None
    if municipio is None:
        outra_uf = re.search(r"[/(,-]\s*([a-z]{2})\s*\)?$", sem_acento(imovel.municipio))
        if outra_uf and outra_uf.group(1).upper() in _OUTRAS_UFS:
            return False
        municipio = municipios.achar_em_texto(texto_de_local)
    if municipio is None:
        return False

    imovel.uf = "SP"
    imovel.municipio = municipio["nome"]
    imovel.ibge = int(municipio["ibge"])
    imovel.dist_capital_km = _arredondar(municipio["dist_capital_km"])
    imovel.mesorregiao = municipio["mesorregiao"]

    proprias = (
        isinstance(imovel.lat, (int, float)) and isinstance(imovel.lon, (int, float))
        and imovel.geo_precisao != "municipio"
        and municipios.distancia_km(imovel.lat, imovel.lon, municipio["lat"], municipio["lon"]) <= DIST_MAX_COORDENADA_KM
    )
    if not proprias:
        imovel.lat, imovel.lon = municipio["lat"], municipio["lon"]
        imovel.geo_precisao = "municipio"
    return True


def _preencher_area(imovel: Imovel, texto: str) -> None:
    ha = _positivo(imovel.area_ha)
    if ha is not None and not AREA_MIN_HA <= ha <= AREA_MAX_HA:
        ha = None
    lida = parse_area(texto) if ha is None or not imovel.area_texto else None
    if ha is None:
        ha = lida.ha if lida else None
        if lida:
            imovel.area_texto = lida.texto
    elif not imovel.area_texto and lida and abs(lida.ha - ha) <= 0.02 * ha:
        imovel.area_texto = lida.texto
    imovel.area_ha = ha
    imovel.area_construida_m2 = _positivo(imovel.area_construida_m2) or parse_area_construida(texto)


def _preencher_registro(imovel: Imovel, texto: str) -> None:
    imovel.processo = formatar_cnj(imovel.processo) or extrair_processo(texto)

    numero, cartorio = extrair_matricula(texto)
    informada = _opcional(imovel.matricula)
    if informada and re.fullmatch(r"\d[\d.]*", informada):
        informada = informada.replace(".", "")
    imovel.matricula = informada or numero
    imovel.cartorio = _opcional(imovel.cartorio)
    if not imovel.cartorio and imovel.matricula and (numero is None or numero == imovel.matricula):
        imovel.cartorio = cartorio

    imovel.car = _opcional(imovel.car) or extrair_car(texto)
    imovel.ccir = _opcional(imovel.ccir) or extrair_ccir(texto)
    imovel.cib = _opcional(imovel.cib) or extrair_cib(texto)

    ocupacao = sem_acento(imovel.ocupacao)
    imovel.ocupacao = ocupacao if ocupacao in OCUPACAO else detectar_ocupacao(texto)


# --------------------------------------------------------------------------- #
# Interface
# --------------------------------------------------------------------------- #

def recalcular_derivados(
    imovel: Imovel,
    agora: datetime,
    pesos: Optional[Mapping[str, float]] = None,
    *,
    fmp: Optional[Mapping[int, float]] = None,
) -> Imovel:
    """Recalcula o que depende do relógio e dos valores, sem reler nem reclassificar o anúncio.

    Serve para registros já publicados que são levados de uma coleta para a outra: praças,
    próxima data, lance, deságio, preço por hectare, status, sinais derivados e nota.
    Status ``suspenso``, ``cancelado``, ``arrematado`` e ``removido`` são mantidos.
    Devolve uma cópia.
    """
    agora = agora if agora.tzinfo else agora.replace(tzinfo=BRT)
    novo = _copiar(imovel)
    _calcular_leilao(novo, agora)
    novo.sinais = _sinais_derivados(novo, set(novo.sinais), fmp)
    _pontuar(novo, pesos)
    return novo


def _pontuar(imovel: Imovel, pesos: Optional[Mapping[str, float]], frases: Optional[list[str]] = None) -> None:
    """Grava nota e fatores; o que já foi lido do texto inteiro não se perde com o corte."""
    anteriores = {f.get("fator") for f in imovel.nota_fatores}
    imovel.nota, imovel.nota_fatores = calcular_nota(
        imovel,
        pesos,
        benfeitorias="benfeitorias" in anteriores or bool(frases) and _tem_benfeitoria(frases),
        atributos_naturais="atributos_naturais" in anteriores or bool(frases) and _tem_natureza(frases),
    )


def enriquecer(
    imovel: Imovel,
    agora: datetime,
    pesos: Optional[Mapping[str, float]] = None,
    *,
    fmp: Optional[Mapping[int, float]] = None,
) -> Optional[Imovel]:
    """Completa um anúncio recém-coletado; ``None`` se estiver fora do escopo.

    ``pesos`` substitui itens de :data:`PESOS_PADRAO`; ``fmp`` substitui a tabela lida de
    ``dados/fmp_sp.json`` (``{ibge: hectares}``).
    """
    agora = agora if agora.tzinfo else agora.replace(tzinfo=BRT)
    novo = _copiar(imovel)

    # 1. textos (os dados são lidos da descrição inteira; o corte é só do que se guarda)
    descricao = limpar(novo.descricao)
    titulo = limpar(novo.titulo, TITULO_MAX)
    novo.url = str(novo.url or "").strip()
    for campo in ("bairro", "endereco", "leiloeiro", "origem", "area_texto"):
        setattr(novo, campo, _opcional(getattr(novo, campo), 300))
    completo = ". ".join(t.rstrip(" .") for t in (titulo, descricao) if t)

    # 2. local
    if not _localizar(novo, ". ".join(t for t in (completo, novo.endereco) if t)):
        return None

    # 3. dados do texto
    _preencher_area(novo, completo)
    _preencher_registro(novo, completo)

    # 4. classificação (um registro já classificado, relido sem a categoria da fonte, a mantém)
    if not (novo.categoria_fonte is None and novo.confianca_rural > 0):
        resultado = classificar(titulo, descricao, novo.categoria_fonte, novo.area_ha)
        if resultado.tipo is None:
            return None
        novo.tipo, novo.confianca_rural = resultado.tipo, resultado.confianca
    novo.titulo = titulo or f"{TIPO_ROTULO.get(novo.tipo, 'Imóvel rural')} em {novo.municipio}"
    novo.descricao = limpar(descricao, DESCRICAO_MAX)

    # 5. leilão
    _calcular_leilao(novo, agora)

    # 6. sinais (os já presentes, informados pela fonte ou lidos antes do corte, são mantidos)
    anteriores = {s for s in novo.sinais if s in SINAIS and s not in _SINAIS_DERIVADOS}
    sinais = anteriores | set(detectar_sinais(titulo, descricao, novo.tipo))
    novo.sinais = _sinais_derivados(novo, sinais, fmp)

    # 7. nota
    _pontuar(novo, pesos, _frases(_normalizar(titulo, descricao)))
    return novo
