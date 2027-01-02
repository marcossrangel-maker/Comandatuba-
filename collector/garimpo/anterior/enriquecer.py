# CÓPIA CONGELADA. Não edite: este arquivo é a leitura de risco como estava no commit 39ced84 (garimpo/enriquecer.py),
# guardada para servir de piso de segurança (veja garimpo/piso.py). Só os imports e o caminho dos dados foram
# ajustados para a nova pasta. Correções de leitura vão em garimpo/enriquecer.py, nunca aqui.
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

from .. import municipios
from ..classificar import classificar
from ..deduplicar import nome_do_site
from ..filtros import data_divergente
from ..modelo import (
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
    UFS,
    area_decimal,
    detectar_ocupacao,
    extrair_car,
    extrair_ccir,
    extrair_cib,
    extrair_matricula,
    extrair_processo,
    limpar,
    mascarar_documentos,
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
    "justica_do_leilao",
    "lance_divergente",
    "trecho_da_construcao",
    "trechos_dos_sinais",
    "calcular_nota",
    "carregar_fmp",
    "PESOS_PADRAO",
    "AVISO_NOTA",
]

_log = logging.getLogger(__name__)

DESCRICAO_MAX = 1500
TITULO_MAX = 200
ARQUIVO_FMP = Path(__file__).parent.with_name("dados") / "fmp_sp.json"
DIST_MAX_COORDENADA_KM = 100  # coordenada da fonte mais longe que isso da sede é descartada
TRECHO_MAX = 200
ORACAO_MIN = 40  # oração mais curta que isso não dá contexto a quem lê o trecho
_TRECHO_OCUPADO_DA_FONTE = "Campo de ocupação informado pela fonte: ocupado"
_TRECHO_SEM_ORIGEM = "Sinal registrado em coleta anterior; o trecho não está no texto guardado do anúncio"

AVISO_NOTA = (
    "A nota é apenas um auxílio de triagem, calculado sobre o texto do anúncio. "
    "Não é recomendação de compra e não substitui a análise do edital e da matrícula."
)

PESOS_PADRAO: dict[str, float] = {
    # A nota mede a aderência ao objetivo (casa de campo), a oportunidade e os riscos visíveis.
    "base": 40,
    # tipo do imóvel
    "tipo_sitio_chacara": 10,
    "tipo_haras": 6,
    "tipo_rural_generico": 3,      # fazenda, gleba ou área rural
    "tipo_terreno": -8,            # terreno sem característica rural clara
    "classificacao_incerta": -5,   # outros tipos com confiança de ser rural abaixo de 0,75
    "classificacao_fraca": -10,    # e abaixo de 0,6 (endereço de loteamento urbano, por exemplo)
    # deságio: pontos por ponto percentual abaixo da avaliação, com teto
    "desagio_por_ponto": 0.3,
    "desagio_max": 15,
    # distância em linha reta da capital
    "dist_abaixo_25": -6,
    "dist_ate_120": 12,
    "dist_ate_180": 8,
    "dist_ate_250": 4,
    "dist_acima_350": -5,
    # área
    "area_abaixo_01": -10,
    "area_abaixo_02": -5,
    "area_02_a_05": 4,
    "area_05_a_20": 8,
    "area_20_a_50": 4,
    "area_acima_100": -5,
    "area_acima_300": -10,
    "area_desconhecida": -4,
    # preço e data
    "sem_preco": -12,
    "sem_data": -5,                # leilão aberto sem data de praça informada
    "preco_acima_10mi": -6,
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
    "condominio_rural": -5,
    "arrendamento": -6,
    "debitos_arrematante": -6,
    "recurso_pendente": -6,
    "sem_matricula": -15,
    "maior_area": -8,
    "indisponibilidade": -3,
    "penhoras_multiplas": -3,
}

PRECO_DE_GRANDE_PROPRIEDADE = 10_000_000.0
DIFERENCA_DE_LANCE = 0.005  # abaixo disto, dois anúncios têm o mesmo lance mínimo (arredondamento)
CONFIANCA_RURAL_BAIXA = 0.6  # o app escreve "Rural a confirmar" abaixo disto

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
    "recurso_pendente": "há menção a recurso, embargos ou ação judicial pendente",
    "sem_matricula": "o anúncio informa que o imóvel não tem matrícula",
    "penhoras_multiplas": "o anúncio menciona várias penhoras, hipoteca ou outros credores",
    "indisponibilidade": "o anúncio menciona indisponibilidade de bens",
    "maior_area": "o anúncio indica que o lote é parte de área maior",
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
# parte ideal que foi alugada ou arrendada (ato da matrícula), não vendida
_RE_FRACAO_LOCADA = _re(r"\b(?:loc(?:ou|aram|ad[oa]s?|acao)|alug(?:ou|aram|ad[oa]s?|uel)|arrend(?:ou|aram|ad[oa]s?|amento))\b[^.;]{0,40}$")
# fração que acompanha o lote inteiro (áreas verdes, de lazer ou vias do loteamento)
_RE_FRACAO_ACESSORIA = _re(
    r"\s+(?:sobre|n[oa]s?|d[oa]s?|em)\s+(?:(?:[oa]s?|\d+|um[a]?|du[a]s|dois|tres|quatro|cinco|seis)\s+)?"
    r"(?:areas?\s+(?:verdes?|de\s+lazer|institucion\w+|de\s+preservacao|de\s+uso\s+comum)|sistemas?\s+de\s+lazer|"
    r"vias?\s+(?:de\s+)?(?:acesso|circulacao)|ruas?\s+intern\w+)\b"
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
# "IPTU" e "ITR" citados como cadastro ("lançadas no IPTU"), não como dívida
_RE_DEBITO_COMO_CADASTRO = _re(r"\b(?:lancad|cadastrad|inscrit|averbad|constante|registrad)\w*\s+(?:n[oa]s?|d[oa]s?|pel[oa]s?|junto\s+a[o]?)\s+$")
# o que cabe ao comprador é só verificar, pesquisar ou apurar
_VERIFICAR = r"(?:verific\w+|pesquis\w+|consult\w+|apur\w+|averigu\w+|levantamento|conferencia|conferir|certificar\w*)"
_RE_SO_VERIFICAR_DEPOIS = _re(rf"\s*,?\s*(?:(?:a|o|de|em|por)\s+)?(?:previa\s+)?{_VERIFICAR}\b")
_RE_SO_VERIFICAR_ANTES = _re(rf"\b{_VERIFICAR}\s+(?:(?:previa|junto|perante)\s+)?(?:(?:d[aeo]s?|sobre|quanto\s+a(?:os)?)\s+)?(?:(?:a\s+)?existencia\s+de\s+)?(?:eventuais\s+|possiveis\s+)?$")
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
# "o imóvel sub judice" (linguagem de laudo: o bem de que trata o processo), sem falar de recurso
_RE_BEM_SUB_JUDICE = _re(r"\b(?:imove(?:l|is)|bem|bens|area|gleba|propriedade|terreno|lote|sitio|fazenda|chacara|objeto)\s+$")
# "recursos" no sentido de dinheiro
_RE_RECURSO_DINHEIRO = _re(r"\brecursos?\s+(?:propri|d[oe]\s+fgts|financeir)")

# ação judicial que ainda pode atingir o imóvel (acende o mesmo sinal dos recursos)
_JUDICIAL = r"\bac(?:ao|oes)\s+judicia(?:l|is)\b"
_ANDAMENTO = r"(?:em\s+(?:curso|andamento|tramite|tramitacao)|pendentes?|tramitando|sub[\s-]?judice)\b"
_SOBRE_O_BEM = (
    r"(?:ligad|relacionad|vinculad|referente|relativ|sobre\b|envolvendo|que\s+envolve|acerca|discutindo)\w*"
    rf"[^.;]{{0,30}}?\b(?:{_BEM}|area|matricula|lote)\b"
)
_RE_ACAO = _re(
    r"\bac(?:ao|oes)\s+(?:judicia(?:l|is)\s+)?(?:anulatorias?|re(?:i|in)vindicatorias?|"
    r"de\s+(?:usucapiao|anulacao|reivindicacao))\b|"
    r"\bembargos\s+(?:de|do)\s+terceiros?\b|"
    # o ponto do número do processo ("4001389-94.2026.8.26.0048") não separa as duas partes
    rf"{_JUDICIAL}(?:(?!\bleilao\b)(?:[^.;]|\.(?=\d)|(?<=\bproc)\.|(?<=\bn)\.)){{0,100}}?(?<![a-z]){_ANDAMENTO}|"
    rf"{_JUDICIAL}(?:\s+\w+){{0,3}}?\s+{_SOBRE_O_BEM}|"
    rf"\bpendentes?\s+(?:de\s+)?{_JUDICIAL}|"
    rf"\bac(?:ao|oes)\s+{_ANDAMENTO}[^.;]{{0,30}}?\b(?:sobre|envolvendo|referente\s+a|relativa\s+a)o?\s+(?:o\s+)?{_BEM}\b"
)
# antes da menção: ação que o comprador terá de propor, ou a própria ação do leilão
_RE_ACAO_DESCARTAR_ANTES = _re(
    # "deverá ter ciência da ação em trâmite" afirma a ação: só valem os verbos de quem vai propor
    r"\b(?:(?:ingressar\s+com|propor|ajuizar|promover|mediante|por\s+meio\s+de|atraves\s+de|"
    r"(?:podera\w*|devera\w*)\s+ser)\b[^,.;]{0,50}|"
    r"prazo\s+(?:para|de|dos?)\b[^.;]{0,40}|"
    r"(?:decorr\w+|oriund\w+|extraid\w+|expedid\w+|nos\s+autos)\s+(?:d[aeo]s?\s+|de\s+)?)$"
)
# depois da menção: anulação da própria arrematação (regra do leilão) e texto de lei
_RE_ACAO_DESCARTAR_DEPOIS = _re(
    r"\s*(?:(?:d[aeo]|contra\s+a)\s+arrematacao\b|,?\s*(?:poderao|deverao|podem|devem)\s+ser\b|"
    r"[^.;]{0,30}?\bart(?:igo)?\.?\s*(?:675|903)\b)"
)
# processo já encerrado em definitivo
_RE_ACAO_ENCERRADA = _re(r"[^.;]{0,60}?\b(?:extint[oa]s?|arquivad[oa]s?|transitad[oa]s?\s+em\s+julgado|transito\s+em\s+julgado)\b")

# indisponibilidade de bens decretada ou averbada (acende o sinal das penhoras)
_INDISP = r"indisponibilidades?\b"
_RE_PALAVRA_INDISP = _re(_INDISP)
_RE_INDISPONIBILIDADE = _re(
    rf"\b{_INDISP}\s+(?:(?:judicial|judiciais)\s+)?(?:d(?:e|os)\s+(?:todos\s+os\s+)?(?:seus\s+)?bens\b|"
    rf"(?:d[eo]s?|sobre\s+[oa]s?)\s+{_REFERIDO}(?:{_BEM}|matriculas?)\b)|"
    rf"\b{_INDISP}[^.;,]{{0,30}}?\b(?:na|nas|da)\s+{_REFERIDO}matriculas?\b|"
    rf"\b{_INDISP}\s+(?:averbad|registrad|decretad|anotad|determinad|lancad|prenotad)\w*|"
    rf"\b(?:averbac(?:ao|oes)|averbad[oa]s?|registro|registrad[oa]s?|decretacao|decretad[oa]s?|anotacao|anotad[oa]s?|ordens?|ordem|"
    rf"determinacao|determinad[oa]s?|lancad[oa]s?|prenotad[oa]s?)\s+(?:(?:de|da|a|uma)\s+)?{_INDISP}|"
    # "indisponibilidade, conforme Av.18 da matrícula": o ato da matrícula vem depois da palavra
    rf"\b{_INDISP}\s*[,:(\-]?\s*(?:(?:conforme|objeto|constante|averbad[oa]s?|registrad[oa]s?|lancad[oa]s?)\s+)?(?:(?:sob|n[ao]s?|d[ao]s?)\s+)?"
    rf"(?:[ao]s?\s+)?(?:av|r)\s*[.\-]?\s*\d{{1,3}}\b(?!\s+de\s+(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\b)|"
    rf"\b(?:consta\w*|ha|existe\w*|existencia\s+de|pesa\w*|recai\w*|possui|com)\s+"
    rf"(?:(?:sobre\s+o\s+(?:imovel|bem)|na\s+matricula)\s+)?(?:(?:a|as|uma|varias|diversas)\s+)?{_INDISP}|"
    rf"\b(?:av|r)\s*[.\-]?\s*\d{{1,3}}\b[^.;]{{0,40}}?\b{_INDISP}|"
    rf"\bmatriculas?\b[^.;]{{0,60}}?\b{_INDISP}"
)
# indisponibilidade de outra natureza, cadastro do CNJ, consulta a fazer ou restrição ao participante
_RE_INDISP_DE_OUTRA_COISA = _re(
    r"indisponibilidades?\s+(?:(?:tecnica|temporaria|momentanea)\s+)?(?:(?:d[eoa]s?|n[oa]s?)\s+)?"
    r"(?:sistema|site|internet|conexao|energia|agua|plataforma|portal|sinal|acesso|informac\w+|visita\w*|"
    r"agendamento|fotos?|servico|rede|pagina|datas?)\b|"
    r"indisponibilidades?\s+(?:d(?:e|os)\s+bens\s+)?(?:(?:em\s+nome\s+)?d[oa]|contra\s+[oa])\s+(?:arrematante|licitante|comprador|interessado)\b|"
    r"indisponibilidades?[^.;,]{0,30}?\b(?:para|a)\s+visita"
)
_RE_INDISP_DESCARTAR_ANTES = _re(
    r"\b(?:central\s+(?:nacional\s+)?(?:de\s+)?|certidao\s+negativa\s+(?:de\s+)?|"
    r"(?:consultar|verificar|pesquisar|apurar)\b[^,.;]{0,40})$"
)
_RE_INDISP_EXTINTA = _re(
    r"(?:(?!\b(?:sera|serao|ser|dever\w*|ate|penhoras?|hipotecas?)\b)(?:[^.;,]|(?<=\bav)\.|\.(?=\d))){0,60}?"
    r"\b(?:cancelad|levantad|revogad|baixad|extint)[oa]s?\b"
)
_RE_PARTICIPACAO_VEDADA = _re(
    r"\b(?:nao\s+(?:podera\w*|sera\w*\s+(?:admitid|aceit)\w*)|impedid\w+|vedad\w+|proibid\w+)\b[^.;]{0,80}?\b(?:particip|arremat|ofert|habilit|lance)\w*|"
    r"\b(?:particip|arremat|ofert|habilit)\w*[^.;]{0,80}?\b(?:nao\s+podera\w*|vedad\w+|proibid\w+)\b"
)

# proteções comuns a indisponibilidade e ações
# nova afirmação que encerra a negação anterior ("sem benfeitorias e consta indisponibilidade")
_RE_NOVA_AFIRMACAO = _re(r"(?:,|\be)\s*(?:consta\w*|existe\w*|ha|pesa\w*|recai\w*|com|possui\w*|tem)\b")
_RE_NADA_CONSTA = _re(r"\bnada\s+consta\b|\bnao\s+(?:pesa\w*|se\s+encontra\w*)")
# negação depois da menção ("indisponibilidade de bens: nada consta")
_RE_NEGADO_DEPOIS = _re(
    r"(?:\s+de\s+bens)?\s*(?:[:\-]\s*(?:nao\b|nada\b|nenhum\w*|inexist\w+|negativ\w+)|"
    r"[^.;,]{0,30}?\b(?:nao\s+(?:consta\w*|ha\b|existe\w*)|inexistentes?)\b)"
)
# hipótese posta depois da menção ("ações pendentes, se houver")
_RE_HIPOTESE_DEPOIS = _re(
    r"[^.;,]{0,30}?,?\s*(?:(?:se|caso)\s+(?:houver|haja|exist\w+)|porventura|que\s+(?:venham?|vierem|possam?)\b)"
)
# "se encontra" não é hipótese
_RE_SE_PRONOME = _re(r"\bse\s+(?:encontra|acha|verifica|situa)\w*")

# lote que é parte de um todo: em área maior, a desmembrar ou sem matrícula própria
_TODO = r"(?:area|gleba|imovel|terreno|porcao|propriedade)(?:\s+de\s+terras?)?"
_DE_UM = r"(?:(?:uma|um|outr[oa])\s+)?"
# "na maior área do imóvel há pasto" é a maior parte, não um todo maior
_NAO_E_PARTE = (
    r"(?!\s+(?:que\b|do\s+que\b|d[eo]\s+(?:mata|pasto|pastage\w+|cana|preservacao|reserva|varzea|cultura|plantio|lavoura|"
    r"vegetacao)|do\s+(?:imovel|terreno|lote)\b|da\s+(?:propriedade|gleba|fazenda)\b))"
)
_RE_MAIOR_AREA = _re(
    rf"\b(?:destacad|desmembrad|extraid)[oa]s?\s+d[ea]\s+{_DE_UM}(?:maior\s+(?:area|porcao|gleba)|{_TODO}\s+maior)\b|"
    rf"\b(?:em|de|da)\s+{_DE_UM}maior\s+(?:area|porcao|gleba)\b{_NAO_E_PARTE}|"
    rf"\b(?:em|de|da|na|numa|num|dentro\s+de|parte\s+d[eao])\s+{_DE_UM}{_TODO}\s+maior\b(?!\s+(?:que|do\s+que)\b)|"
    r"\ba\s+(?:ser\s+)?desmembra(?:r|d[oa]s?)\b|\bpendente\s+de\s+desmembramento\b|\bdesmembramento\s+pendente\b|"
    r"\b(?:ainda\s+)?nao\s+(?:(?:foi|esta|se\s+encontra)\s+)?desmembrad[oa]s?\b|"
    r"\b(?:sem|nao\s+(?:possui|tem|ha))\s+matricula\s+(?:propria|individualizada|autonoma|especifica|desmembrada)\b|"
    r"\bmatricula\s+(?:ainda\s+)?nao\s+individualizada\b"
)
# negação logo antes ("não faz parte de área maior")
_RE_MAIOR_AREA_NEGADA = _re(r"\b(?:nao|sem|nem|nunca|nenhum\w*|inexist\w+)\b(?:\s+(?!e\b|mas\b)[\w-]+){0,3}\s+$")
# desmembramento como possibilidade de negócio, não como pendência
_RE_DESMEMBRAR_POSSIVEL = _re(
    r"\b(?:apt[oa]|ideal|potencial|possibilidade|opcao|viavel|passivel|pode\w*|podendo|permit\w+)\s+(?:(?:para|de)\s+)?$"
)

# cada menção a penhora
_RE_PENHORA = _re(r"\bpenhoras?\b")
# várias penhoras declaradas de forma expressa
_RE_PENHORAS_DECLARADAS = _re(
    r"\b(?:diversas|varias|multiplas|inumeras|tres|quatro|cinco|seis|outras\s+(?:duas|tres|quatro))\s+penhoras\b|"
    r"(?<![\d.,/])(?:[3-9]|[1-9]\d)\s+penhoras\b"
)
# hipoteca ou outros credores afirmados (a citação do "credor hipotecário" no edital não basta)
_RE_GRAVAME_DE_TERCEIRO = _re(
    r"\b(?:consta\w*|ha|existe\w*|possui|registrad[oa]s?|averbad[oa]s?|com)\s+"
    r"(?:(?:uma|duas|a|as|na\s+matricula|o\s+registro\s+de|registro\s+de|averbacao\s+de)\s+)*hipotecas?\b|"
    r"\bhipotecas?\s+(?:registrad\w|averbad\w|em\s+favor|a\s+favor|constituid\w|cedular|de\s+(?:primeiro|segundo|1|2))|"
    r"\bimovel\s+(?:(?:esta|encontra-se|se\s+encontra)\s+)?hipotecado\b|"
    r"\b(?:consta\w*|ha|existe\w*)\s+(?:outros|diversos|varios)\s+credores\b"
)
_RE_GRAVAME_EXTINTO = _re(r"[^.;]{0,60}?\b(?:cancelad|baixad|extint|quitad|levantad|liberad)[oa]s?\b")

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

# Construção no imóvel. "generica" (benfeitorias) pode ser cerca ou pasto: sozinha não afirma que há
# construção, mas negada ("sem benfeitorias") diz que não há. "prédio" fica de fora: no registro,
# "prédio rústico" é a própria terra.
_OUTRAS_OBRAS = (
    r"moradias?|sobrados?|ediculas?|galp(?:ao|oes)|barrac(?:ao|oes)|alojamentos?|estabulos?|celeiros?|paiol|"
    r"tulhas?|aviarios?|pocilgas?|cocheiras?"
)
_OBRA_GERAL = r"edificac(?:ao|oes)|edificad[oa]s?|construc(?:ao|oes)(?!\s+(?:civil|ou\s+dado)\b)"
_RE_OBRA = _re(
    rf"(?P<generica>\bbenfeitorias?\b(?!\s+(?:nao\s+)?reprodutiv))|(?P<geral>\b(?:{_OBRA_GERAL}))|"
    rf"{_RE_BENFEITORIA.pattern}|\b(?:{_OUTRAS_OBRAS})\b|(?:\barea|m2|m²)\s+construid[oa]s?\b|"
    r"\bconstruid[oa]s?\s+(?:de|em|com)\s+(?:alvenaria|tijolos?|madeira|blocos?)\b"
)
# nomes de obra que podem vir enumerados numa só negação ("sem casa, galpão ou construções")
_OBRAS_ENUMERADAS = (
    r"casas?(?:[\s-]sede)?|sede|residencias?|benfeitorias?|edificac(?:ao|oes)|construc(?:ao|oes)|" + _OUTRAS_OBRAS
)
_RE_OBRA_NEGADA_ANTES = _re(
    r"\bs/\s*$|\b(?:sem|s/|nao(?:\s+(?:ha|havendo|possui\w*|tem|existe\w*|consta\w*|contem|conta\s+com|foi|foram|esta|sao|e))?|"
    r"livres?\s+de|desprovid[oa]s?\s+de|isent[oa]s?\s+de|ausencia\s+de|inexist\w+(?:\s+de)?|nenhum[a]?)"
    r"(?:\s+(?:qualquer|quaisquer|de|a|o|as|os|um|uma|nenhum[a]?|outras?|tipos?|especie|edificad[oa]s?|construid[oa]s?|"
    r"encontrad[oa]s?|realizad[oa]s?|no\s+(?:local|imovel|terreno)|na\s+area))*"
    rf"\s+(?:(?:{_OBRAS_ENUMERADAS})(?:\s*,\s*|\s+(?:ou|e|nem)\s+(?:de\s+)?))*$"
)
_RE_OBRA_NEGADA_DEPOIS = _re(
    r"(?:\s+construid[oa]s?)?\s*\.?\s*[:\-]?\s*(?:(?:nao\s+(?:ha|consta\w*|existe\w*|possui)\b(?!\s+(?:averbac|registro|informac)))|"
    r"nenhum\w*|inexist\w+|demolid[oa]s?\b|0(?:[.,]0+)?\s*m)"
)
# existe ou não, o texto não diz ("área construída: não informada")
_RE_OBRA_SEM_DADO = _re(r"(?:\s+construid[oa]s?)?\s*[:\-]?\s*(?:nao\s+(?:informad|declarad|apurad)|a\s+(?:verificar|apurar))")
# a negação é do registro, não da obra ("sem construção averbada")
_RE_OBRA_NAO_REGISTRADA = _re(
    r"(?:\s+(?:construid[oa]s?|edificad[oa]s?))?\s*(?:\([^)]*\)\s*)?(?:averbad|registrad|regulariz|na\s+matricula|no\s+registro)"
)
# obra que ainda não existe: finalidade, possibilidade ou insumo ("ideal para sua casa de campo")
_RE_OBRA_POTENCIAL = _re(
    r"\b(?:(?:para|a|de)\s+(?:a\s+)?(?:construcao|construir|edificacao|edificar|erguer|implantacao|implantar)(?:\s+(?:de|da|do))?|"
    r"(?:ideal|otim[oa]|excelente|perfeit[oa]|propici[oa]|apt[oa]|opcao|possibilidade|potencial|viavel|vocacao)\s+(?:para|de)"
    r"(?:\s+(?:ter|fazer|construir|montar))?|"
    r"(?:proibicao|proibid[oa]|vedacao|vedad[oa]|impedimento|restric(?:ao|oes))(?:\s+(?:de|da|a|para|quanto\s+a))?|"
    r"(?:pode(?:ra|ndo|m)?|permite\w*|permitid[oa]s?|autoriz\w+|projeto|alvara|licenca|materia(?:l|is))"
    r"(?:\s+(?:ser|de|para|a))?(?:\s+(?:construir|edificar|construcao|edificacao|erguer))?|construir|edificar|erguer)"
    r"(?:\s+(?:de|um|uma|o|a|os|as|sua|seu|suas|seus|nova|novo|futura|futuro))*\s+$"
)
# "bairro Casa Grande", "estrada do Galpão": nome de lugar
_RE_OBRA_EM_NOME_DE_LUGAR = _re(
    r"\b(?:rua|avenida|av\.?|alameda|travessa|praca|estrada|rodovia|bairro|jardim|vila|parque|loteamento|distrito|"
    r"fazenda|sitio|estancia|recanto|denominad[oa](?:\s+(?:fazenda|sitio|chacara|estancia))?)(?:\s+(?:d[aeo]s?))?\s+$"
)
_RE_TERRA_NUA = _re(r"\bterra\s+nua\b(?!\s*(?:tributavel|avaliad|[:\-]?\s*r\$))")
# "valor da terra nua" é conceito de avaliação e de ITR, não a descrição do imóvel
_RE_VALOR_DA_TERRA_NUA = _re(r"(?:valor(?:es)?|preco|avaliacao|vtn)\s*[-:(]?\s*(?:venal\s+)?(?:d[aeo]\s+)?$")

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


def _vaos(texto: str) -> Iterator[tuple[int, int, int]]:
    """``(início, fim, fim com a pontuação)`` de cada frase; vale para o texto original e o normalizado."""
    inicio = 0
    for m in _RE_FIM_FRASE.finditer(texto):
        if m.group(0) == ".":
            anterior = re.search(r"([\wº]+)$", texto[inicio:m.start()])
            if anterior and sem_acento(anterior.group(1)) in _ABREVIATURAS:
                continue
        yield inicio, m.start(), m.end()
        inicio = m.end()
    yield inicio, len(texto), len(texto)


def _frases(n: str) -> list[str]:
    frases = (n[a:b].strip() for a, b, _ in _vaos(n))
    return [f for f in frases if f]


def _frases_com_original(*textos: str) -> list[tuple[str, str]]:
    """``(frase como o anúncio escreveu, frase normalizada)``, para recortar o trecho de um sinal."""
    pares = []
    for texto in textos:
        for a, b, c in _vaos(texto or ""):
            norma = _normalizar(texto[a:b]).strip()
            if norma:
                original = texto[a:c].strip()
                pares.append((original[:-1].rstrip() if original.endswith(("|", "•")) else original, norma))
    return pares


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


# "se" reflexivo no indicativo ("o imóvel se encontra arrendado"): não abre hipótese
_RE_SE_REFLEXIVO = _re(r"\bse\s+(?:encontra|acha|situa|verifica)(?:m|va|vam)?\b")


def _hipotetico(frase: str, posicao: int, janela: int = 80) -> bool:
    antes = _RE_SE_REFLEXIVO.sub(" ", frase[max(0, posicao - janela):posicao])
    return bool(_RE_HIPOTESE.search(antes))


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
            if _RE_FRACAO_LOCADA.search(antes) or _RE_FRACAO_ACESSORIA.match(frase, m.end()):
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
    if atribuicao and _RE_SO_VERIFICAR_DEPOIS.match(oracao, atribuicao.end()):
        return False  # "é de responsabilidade do arrematante a verificação dos débitos"
    achados = [m for m in _RE_DEBITO.finditer(alvo)
               if not _RE_DEBITO_COMO_CADASTRO.search(alvo[max(0, m.start() - 40):m.start()])]
    # "a verificação de eventuais débitos de IPTU é de responsabilidade do arrematante"
    if not arca and any(_RE_SO_VERIFICAR_ANTES.search(alvo[max(0, m.start() - 60):m.start()]) for m in achados):
        return False
    debitos = [m.group(0) for m in achados]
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


def _desmentida(frase: str, inicio: int, fim: int) -> bool:
    """A menção está negada, é só hipótese ou fórmula genérica.

    A negação atravessa enumerações ("livre de penhoras, hipotecas e indisponibilidades"), mas
    acaba quando começa outra afirmação.
    """
    antes = frase[max(0, inicio - 100):inicio]
    cortes = list(_RE_NOVA_AFIRMACAO.finditer(antes))
    if cortes:
        antes = antes[cortes[-1].start():]
    if _negado(antes, len(antes), 100, lista=True) or _RE_NADA_CONSTA.search(antes):
        return True
    anterior = _RE_SE_PRONOME.sub(" ", frase[:inicio])
    if _hipotetico(anterior, len(anterior)):
        return True
    return bool(_RE_NEGADO_DEPOIS.match(frase, fim) or _RE_HIPOTESE_DEPOIS.match(frase, fim))


def _indisponibilidade(frases: list[str]) -> bool:
    for frase in frases:
        if _RE_PARTICIPACAO_VEDADA.search(frase):
            continue
        for m in _RE_INDISPONIBILIDADE.finditer(frase):
            palavra = frase.index("indisponibilidade", m.start())
            fim = _RE_PALAVRA_INDISP.match(frase, palavra).end()
            if (_RE_INDISP_DE_OUTRA_COISA.match(frase, palavra)
                    or _RE_INDISP_DESCARTAR_ANTES.search(frase[:palavra])
                    or _RE_INDISP_EXTINTA.match(frase, fim)):
                continue
            # a negação pode estar antes do verbo ("não consta indisponibilidade")
            if not _desmentida(frase, palavra, max(fim, m.end())):
                return True
    return False


def _acao_pendente(frases: list[str]) -> bool:
    for frase in frases:
        for m in _RE_ACAO.finditer(frase):
            if (_RE_ACAO_DESCARTAR_ANTES.search(frase[:m.start()])
                    or _RE_ACAO_DESCARTAR_DEPOIS.match(frase, m.end())
                    or _RE_ACAO_ENCERRADA.match(frase, m.end())):
                continue
            if not _desmentida(frase, m.start(), m.end()):
                return True
    return False


def _maior_area(frases: list[str]) -> bool:
    for frase, m in ((f, m) for f in frases for m in _RE_MAIOR_AREA.finditer(f)):
        antes = frase[:m.start()]
        if _hipotetico(frase, m.start()) or _RE_HIPOTESE_DEPOIS.match(frase, m.end()):
            continue
        if _RE_MAIOR_AREA_NEGADA.search(antes) or re.search(r"\banterior(?:es|mente)?\s*$", antes):
            continue  # "inscrição anterior em área maior": o cadastro atual já é do lote
        if "desmembra" in m.group(0) and _RE_DESMEMBRAR_POSSIVEL.search(antes):
            continue
        return True
    return False


def _penhoras_multiplas(frases: list[str]) -> bool:
    """Várias penhoras, hipoteca ou outros credores. A indisponibilidade tem sinal próprio."""
    if any(True for _ in _afirmacoes(frases, _RE_PENHORAS_DECLARADAS, lista=True)):
        return True
    for frase in frases:
        for m in _RE_GRAVAME_DE_TERCEIRO.finditer(frase):
            # a negação se mede do substantivo: em "não há hipoteca", o verbo faz parte do achado
            palavra = m.start() + max(m.group(0).find("hipotec"), m.group(0).find("credores"), 0)
            if not (_negado(frase, palavra, lista=True) or _hipotetico(frase, m.start())
                    or _RE_GRAVAME_EXTINTO.match(frase, m.end())):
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
    if _acao_pendente(frases):
        return True
    for frase in frases:
        for m in _RE_RECURSO.finditer(frase):
            if _RE_RECURSO_DINHEIRO.match(m.group(0)):
                continue
            if m.group(0).startswith("sub") and _RE_BEM_SUB_JUDICE.search(frase[max(0, m.start() - 20):m.start()]):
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
    "indisponibilidade": _indisponibilidade,
    "maior_area": _maior_area,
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
# Origem de cada sinal (o trecho que o app mostra)
# --------------------------------------------------------------------------- #

# termo em torno do qual a frase longa é recortada
_ANCORAS: dict[str, tuple[re.Pattern[str], ...]] = {
    "fracao_ideal": (_RE_FRACAO_TERMO, _RE_FRACAO_PERCENTUAL, _RE_FRACAO_ORDINARIA, _RE_FRACAO_DECLARADA),
    "direitos_possessorios": (_RE_DIREITOS, _RE_CESSAO, _RE_POSSE),
    "nua_propriedade": (_RE_NUA, _RE_USUFRUTO),
    "maior_area": (_RE_MAIOR_AREA,),
    "ocupado": (_re(
        r"(?<!des)ocupad\w+|\binvadid\w+|\binvas(?:ao|oes)\b|\bposseir\w+|(?<!des)ocupac(?:ao|oes)\b|\bocupa(?:m|ndo)?\b|\bocupantes?\b|\bmorador\w*|\bhabitad\w+|"
        r"\bresid(?:e|em|indo|ir)\b|\b(?:moram|morando|morar|habitam?|vivem?|permanecem?)\b|(?<!\bde\s)(?<!\bem\s)(?<!\ba\s)mora\b|"
        r"\b(?:moradia|residencia)\s+(?:aos?|as?|d[ao]s?|pel[ao]s?)\b|\bposse\s+(?:\w+\s+)?d[aeo]s?\b|\b(?:inquilin|locatari|arrendatari)\w+|"
        r"(?<!casa de )\bcaseir\w+|\bfamilias\b|\b(?:locad|alugad|arrendad)[oa]s?\b|\bexplorad[oa]s?\b|\bexploram?\b|\bcultivad[oa]s?\b|\bcultivam?\b|"
        r"\bposse(?:\s+atual)?\s*:|\bposse\s+(?=d[oa]\s+\w+\s+(?:e|esta|pertence)\b)|\bem\s+poder\s+d|\babriga[m]?\b|\bcomodato\b|\binvad(?:iram|iu|em)\b|\b(?:instalad|acampad|alojad|tomad)[oa]s?\b|"
        r"\binstal(?:ou|aram)-se\b|\b(?:moradia|residencia)\s+n[oa]s?\b|\b(?:sua|como)\s+(?:moradia|residencia)\b|\bmoradia\s+para\b|\bresidi(?:a|am)\b|\bresidentes?\s+n[oa]\b|\b(?:ha|havia|existem?|com|tem|possui|encontrad[oa]s?)\s+(?:\w+\s+){0,3}?"
        r"(?:pessoas|gente|familia|terceiros|meeir\w+|parceir\w+|comodatari\w+|funcionari\w+)\b|\b(?:residir|residam?|habitar|habitando|ocupar(?:em)?|ocupem?)\b|\bquem\b"),),
    "arrendamento": (_RE_ARRENDAMENTO,),
    "sem_matricula": (_RE_SEM_MATRICULA,),
    "debitos_arrematante": (_RE_ATRIBUICAO, _RE_COMPRADOR_ARCA, _RE_DEBITO),
    "passivo_ambiental": (_RE_AMBIENTAL, _RE_ORGAO_AMBIENTAL),
    "sem_georreferenciamento": (_RE_SEM_GEO,),
    "indisponibilidade": (_RE_INDISPONIBILIDADE,),
    "penhoras_multiplas": (_RE_PENHORAS_DECLARADAS, _RE_GRAVAME_DE_TERCEIRO, _RE_PENHORA),
    "recurso_pendente": (_RE_ACAO, _RE_RECURSO),
    "condominio_rural": (_RE_CONDOMINIO_CHACARAS, _RE_LOTE_DE_LOTEAMENTO, _RE_FRACAO_EM_CONDOMINIO),
}


def _ancora(sinal: str, frase: str) -> Optional[int]:
    achados = [m.start() for padrao in _ANCORAS.get(sinal, ()) if (m := padrao.search(frase))]
    return min(achados) if achados else None


def _ancoras(sinal: str, frase: str) -> list[int]:
    """Posições, em ordem, de tudo o que os padrões do sinal acham na frase."""
    return sorted({m.start() for padrao in _ANCORAS.get(sinal, ()) for m in padrao.finditer(frase)})


def _aciona(sinal: str, original: str, frase: str, tipo: Optional[str]) -> bool:
    """A frase, sozinha, dispara o sinal."""
    if sinal == "ocupado":
        return detectar_ocupacao(original) == "ocupado"
    if sinal == "passivo_ambiental":
        return _passivo_ambiental([frase], original)
    if sinal == "condominio_rural":
        return _condominio_rural([frase], tipo)
    if sinal == "sem_matricula":
        return _sem_matricula([frase])
    detector = _DETECTORES.get(sinal)
    return bool(detector and detector([frase]))


# onde uma frase longa muda de assunto: ponto e vírgula, ponto, barra, marcador de lista e os rótulos
# que as fontes emendam sem pontuação ("... conservação Alertas da fonte: ...")
_RE_LIMITE_DE_ORACAO = re.compile(
    r"\s*;\s*|(?P<ponto>\.)\s+|\s*[|\u2022\u25aa\u25cf\u25e6\u25ba]\s*|\s+[-\u2013\u2014]\s+(?=[A-ZÀ-Ý][\wÀ-ÿ]{2})|"
    r"\s+(?=\(?(?i:obs|observaç(?:ão|ões)|alertas? da fonte|atenção|importante|ônus|gravames|ocupação|benfeitorias)\.?\s?:)"
)


def _oracao(frase: str, posicao: int) -> tuple[int, int]:
    """Início e fim da oração que contém ``posicao``."""
    inicio, fim = 0, len(frase)
    for m in _RE_LIMITE_DE_ORACAO.finditer(frase):
        if m.group("ponto"):
            anterior = re.search(r"([\wº]+)$", frase[:m.start()])
            if anterior and sem_acento(anterior.group(1)) in _ABREVIATURAS:
                continue
        if m.end() <= posicao:
            inicio = m.end()
        elif m.start() > posicao:
            fim = m.start()
            break
    return inicio, fim


def _recorte(frase: str, posicao: int, por_oracao: bool = True) -> str:
    """A frase inteira ou, se longa, a oração em volta de ``posicao``, com reticências onde houve corte.

    Oração que não cabe é recortada em volta de ``posicao``; a que é curta demais para dar contexto
    leva junto o que há em volta, dentro do limite. Sem ``por_oracao``, o recorte é só a janela em volta
    de ``posicao``, sem olhar onde a frase muda de assunto.
    """
    if len(frase) <= TRECHO_MAX:
        return frase
    util = TRECHO_MAX - 6  # reticências nas duas pontas
    a, b = _oracao(frase, posicao) if por_oracao else (0, len(frase))
    if b - a < ORACAO_MIN:
        a, b = 0, len(frase)
    inicio, fim = a, b
    if b - a > util:
        inicio = max(a, min(posicao - 60, b - util))
        if inicio > a and not frase[inicio - 1].isspace():
            espaco = frase.find(" ", inicio, max(inicio, posicao))
            inicio = espaco + 1 if espaco >= 0 else inicio
        fim = min(b, inicio + util)
        if fim < b and not frase[fim].isspace():
            espaco = frase.rfind(" ", inicio, fim)
            fim = espaco if espaco > posicao else fim
    trecho = frase[inicio:fim].strip(" ,;:-(/")
    if fim < len(frase):
        trecho = trecho.rstrip(" ,;:-(/.\u2026") + "..."
    return ("..." if inicio else "") + trecho


def _sustenta(sinal: str, trecho: str, tipo: Optional[str]) -> bool:
    """O trecho recortado, sozinho, ainda acende o sinal?"""
    nucleo = trecho.strip(" .\u2026")
    return bool(nucleo) and _aciona(sinal, nucleo, _normalizar(nucleo).strip(), tipo)


def _recorte_que_sustenta(sinal: str, original: str, frase: str, tipo: Optional[str]) -> str:
    """Recorte de uma frase que acende o sinal, de modo que o trecho mostrado ainda o justifique.

    Em frase longa, o corte por oração pode cair numa oração vizinha: a âncora é o primeiro termo de
    qualquer padrão do sinal, não necessariamente o que o acendeu. Por isso cada recorte é conferido:
    por oração em volta de cada âncora e, se nenhum servir, por janela em volta de cada uma. Sem nenhum
    que sirva, fica a janela em volta da primeira âncora.
    """
    posicoes = _ancoras(sinal, frase)[:8] or [0]
    if len(original) <= TRECHO_MAX:
        return _recorte(original, posicoes[0])
    for por_oracao in (True, False):
        for posicao in posicoes:
            trecho = _recorte(original, posicao, por_oracao)
            if _sustenta(sinal, trecho, tipo):
                return trecho
    return _recorte(original, posicoes[0], por_oracao=False)


# na falta de frase que acenda o sinal sozinha, a primeira menção. Na ocupação só valem os termos que a nomeiam: os
# verbos de moradia e de posse servem para recortar a frase que já acendeu o sinal, e soltos apontariam frases que
# falam de outra coisa ("de quem da rua olha para o imóvel")
_ANCORAS_DE_MENCAO: dict[str, tuple[re.Pattern[str], ...]] = {
    "ocupado": (_re(r"(?<!des)ocupad\w+|\binvadid\w+|\binvas(?:ao|oes)\b|\bposseir\w+"),),
}


def _trecho_do_texto(sinal: str, frases: list[tuple[str, str]], tipo: Optional[str]) -> Optional[str]:
    for original, frase in frases:
        if _aciona(sinal, original, frase, tipo):
            return _recorte_que_sustenta(sinal, original, frase, tipo)
    # sinais que só saem do conjunto (várias penhoras em frases separadas): a primeira menção
    padroes = _ANCORAS_DE_MENCAO.get(sinal) or _ANCORAS.get(sinal, ())
    for original, frase in frases:
        achados = [m.start() for padrao in padroes if (m := padrao.search(frase))]
        if achados and not _negado(frase, min(achados)):
            return _recorte(original, min(achados))
    return None


def trechos_dos_sinais(sinais: list[str], titulo: str, descricao: str = "",
                       tipo: Optional[str] = None) -> dict[str, str]:
    """``{sinal: trecho do anúncio}`` para os sinais que o título ou a descrição explicam."""
    frases = _frases_com_original(titulo, descricao)
    achados = ((s, _trecho_do_texto(s, frases, tipo)) for s in sinais)
    return {s: trecho for s, trecho in achados if trecho}


def _reais(valor: float) -> str:
    return f"R$ {_numero_br(valor, 0 if abs(valor - round(valor)) < 0.005 else 2)}"


def _mascarar_trechos(imovel: Imovel) -> None:
    """Apaga os dígitos de CPF, CNPJ e RG dos trechos já guardados (registros antigos)."""
    if imovel.sinais_trechos:
        imovel.sinais_trechos = {
            sinal: mascarar_documentos(trecho) if isinstance(trecho, str) else trecho
            for sinal, trecho in imovel.sinais_trechos.items()
        }
    if isinstance(imovel.construcao_trecho, str):
        imovel.construcao_trecho = mascarar_documentos(imovel.construcao_trecho)


def _preencher_trechos(imovel: Imovel, titulo: str, descricao: str, fmp: Optional[Mapping[int, float]],
                       *, ocupacao_da_fonte: bool = False, texto_inteiro: bool = False) -> None:
    """Uma origem para cada sinal do imóvel, e só para eles.

    Com ``texto_inteiro`` (coleta), o texto lido agora manda; sem ele (registro antigo, com a
    descrição já cortada), vale o trecho guardado.
    """
    do_texto = trechos_dos_sinais(imovel.sinais, titulo, descricao, imovel.tipo)
    guardados = imovel.sinais_trechos
    trechos: dict[str, str] = {}
    for sinal in imovel.sinais:
        antigo, novo = guardados.get(sinal), do_texto.get(sinal)
        if antigo == _TRECHO_SEM_ORIGEM:
            antigo = None
        escolhido = (novo or antigo) if texto_inteiro else (antigo or novo)
        if sinal == "preco_vil_risco":  # calculados: sempre refeitos com os valores atuais
            percentual = math.floor(100 * imovel.lance_min / imovel.avaliacao + 1e-9)
            escolhido = (f"Lance mínimo de {_reais(imovel.lance_min)} é {percentual}% da avaliação "
                         f"de {_reais(imovel.avaliacao)}")
        elif sinal == "area_abaixo_fmp":
            tabela = carregar_fmp(ARQUIVO_FMP) if fmp is None else fmp
            minimo = tabela[imovel.ibge]
            area = _numero_br(imovel.area_ha, 4 if imovel.area_ha < 0.01 else 2)
            escolhido = (f"Área de {area} ha, abaixo da fração mínima de parcelamento de "
                         f"{_numero_br(minimo, 2)} ha do município")
        elif sinal == "ocupado" and (ocupacao_da_fonte or not escolhido):
            escolhido = _TRECHO_OCUPADO_DA_FONTE
        trechos[sinal] = escolhido or _TRECHO_SEM_ORIGEM
    imovel.sinais_trechos = trechos


# --------------------------------------------------------------------------- #
# Ramo e tribunal do leilão judicial
# --------------------------------------------------------------------------- #

# ordem dos tribunais estaduais no número CNJ (campo TR, de 01 a 27)
_UF_POR_TR = ("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SE SP TO").split()
_ESTADOS = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE",
    "espirito santo": "ES", "goias": "GO", "maranhao": "MA", "mato grosso do sul": "MS", "mato grosso": "MT",
    "minas gerais": "MG", "paraiba": "PB", "parana": "PR", "para": "PA", "pernambuco": "PE", "piaui": "PI",
    "rio de janeiro": "RJ", "rio grande do norte": "RN", "rio grande do sul": "RS", "rondonia": "RO",
    "roraima": "RR", "santa catarina": "SC", "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO",
}
_RE_RAMO_TRABALHO = _re(
    r"\bvaras?\s+do\s+trabalho\b|\bjustica\s+do\s+trabalho\b|\btribunal\s+regional\s+do\s+trabalho\b|\btrt(?![a-z])"
)
_RE_RAMO_FEDERAL = _re(
    r"\bjustica\s+federal\b|\bvaras?\s+(?:[\wº°ª]+\s+){0,2}federal\b|\btribunal\s+regional\s+federal\b|\btrf(?![a-z])|"
    r"\bjuizado\s+especial\s+federal\b|\b(?:sub)?secao\s+judiciaria\b"
)
_RE_RAMO_ESTADUAL = _re(
    r"\bvaras?\s+(?:civel|civeis|judicial|unica|da\s+familia|de\s+familia|da\s+fazenda\s+publica|de\s+falencias)\b|"
    r"\btribunal\s+de\s+justica\b|\bjustica\s+estadual\b|\bforos?\s+(?:d[aeo]\b|central\b|regional\b)|"
    r"\btj(?:sp)?\b|\bjuizado\s+especial(?:\s+civel)?\b"
)
_REGIAO = r"(\d{1,2})\s*(?:ª|º|°|a\.?)?\s*regiao"
_RE_TRT = _re(rf"\btrt[\s-]*(?:da\s+)?(\d{{1,2}})(?!\d)|\btribunal\s+regional\s+do\s+trabalho\s+da\s+{_REGIAO}")
_RE_TRF = _re(rf"\btrf[\s-]*(?:da\s+)?(\d)(?!\d)|\btribunal\s+regional\s+federal\s+da\s+{_REGIAO}")
_RE_TJ_DO_ESTADO = _re(
    r"\btribunal\s+de\s+justica\s+(?:d[eoa]\s+)?(?:estado\s+(?:d[eoa]\s+)?)?("
    + "|".join(sorted(_ESTADOS, key=len, reverse=True)) + r")\b"
)
_RE_EM_SP = _re(r"(?:/|-)\s*sp\s*\)?\s*$|(?:/|-)\s*sao\s+paulo\s*$")

# Tribunal do trabalho pela sede da vara. O TRT da 2ª Região informa jurisdição sobre a capital e
# as regiões de Guarulhos, Osasco, ABC paulista e Baixada Santista, 46 municípios (página "Quem
# somos" do tribunal, vista em resultado de busca em 30/12/2026, sem abrir a página). O TRT da 15ª
# Região, com sede em Campinas, ficou com a área do estado não abrangida pela 2ª Região
# (Lei 7.520/1986, art. 1º). A primeira lista foi montada de memória e é conservadora de propósito:
# por isso existe a zona de dúvida, em que o tribunal fica em branco.
_SEDES_TRT2 = (
    "São Paulo", "Arujá", "Barueri", "Caieiras", "Cajamar", "Carapicuíba", "Cotia", "Cubatão", "Diadema",
    "Embu das Artes", "Ferraz de Vasconcelos", "Franco da Rocha", "Guarujá", "Guarulhos",
    "Itapecerica da Serra", "Itapevi", "Itaquaquecetuba", "Jandira", "Mauá", "Mogi das Cruzes", "Osasco",
    "Poá", "Praia Grande", "Ribeirão Pires", "Santana de Parnaíba", "Santo André", "Santos",
    "São Bernardo do Campo", "São Caetano do Sul", "São Vicente", "Suzano", "Taboão da Serra",
)
_SEDES_EM_DUVIDA = (
    "Biritiba-Mirim", "Embu-Guaçu", "Francisco Morato", "Guararema", "Juquitiba", "Mairiporã",
    "Pirapora do Bom Jesus", "Rio Grande da Serra", "Salesópolis", "Santa Isabel", "São Lourenço da Serra",
    "Vargem Grande Paulista", "Bertioga", "Itanhaém", "Mongaguá", "Peruíbe",
)
_RE_VARA_COM_SEDE = _re(r"\bvaras?\s+do\s+trabalho\s+d[eoa]\s+")
_RE_SEDE_EM_SP = _re(r"([^/(),;:\d]{3,60}?)\s*(?:[/-]\s*sp\b|\(\s*sp\s*\))")


@lru_cache(maxsize=1)
def _trt_por_ibge() -> Mapping[int, Optional[str]]:
    """Só as sedes das duas listas; as demais do estado são da 15ª Região."""
    listas = ((_SEDES_TRT2, "TRT2"), (_SEDES_EM_DUVIDA, None))
    return {municipios.achar(nome)["ibge"]: trt for nomes, trt in listas for nome in nomes}


def _trt_pela_sede(texto: str) -> Optional[str]:
    """Tribunal da vara com sede declarada em São Paulo ("Vara do Trabalho de <município>/SP").

    ``texto`` sem acento e em minúsculas. Basta uma vara citada com sede desconhecida, de outro
    estado ou na zona de dúvida, ou varas de tribunais diferentes, para a resposta ser ``None``.
    """
    achados: set[Optional[str]] = set()
    for vara in _RE_VARA_COM_SEDE.finditer(texto):
        m = _RE_SEDE_EM_SP.match(texto, vara.end())
        sede = municipios.achar(m.group(1)) if m else None
        achados.add(_trt_por_ibge().get(sede["ibge"], "TRT15") if sede else None)
    return achados.pop() if len(achados) == 1 else None


def justica_do_leilao(processo: Optional[str], origem: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """``(ramo, tribunal)`` pelo número CNJ ou, sem ele, pelo texto do comitente.

    Sem indício seguro, ``None``: o tribunal só sai do texto quando é dito ou quando a vara tem
    sede declarada em São Paulo. Como há dois tribunais do trabalho no estado, na vara do trabalho
    é o município da sede que decide (``_trt_pela_sede``).
    """
    cnj = formatar_cnj(processo)
    if cnj:
        justica, tr = cnj.split(".")[2], int(cnj.split(".")[3])
        if justica == "8":
            uf = _UF_POR_TR[tr - 1] if 1 <= tr <= len(_UF_POR_TR) else None
            return "estadual", None if uf is None else "TJDFT" if uf == "DF" else f"TJ{uf}"
        if justica == "5":
            return "trabalho", f"TRT{tr}" if 1 <= tr <= 24 else None
        if justica == "4":
            return "federal", f"TRF{tr}" if 1 <= tr <= 6 else None
        return None, None

    texto = sem_acento(origem).translate(_TRACOS)
    if _RE_RAMO_TRABALHO.search(texto):
        m = _RE_TRT.search(texto)
        if not m:
            return "trabalho", _trt_pela_sede(texto)
        numero = int(m.group(1) or m.group(2))
        return "trabalho", f"TRT{numero}" if 1 <= numero <= 24 else None
    if _RE_RAMO_FEDERAL.search(texto):
        m = _RE_TRF.search(texto)
        numero = int(m.group(1) or m.group(2)) if m else 0
        if not numero and _RE_EM_SP.search(texto):
            numero = 3
        return "federal", f"TRF{numero}" if 1 <= numero <= 6 else None
    if _RE_RAMO_ESTADUAL.search(texto):
        m = _RE_TJ_DO_ESTADO.search(texto)
        if m:
            return "estadual", f"TJ{_ESTADOS[m.group(1)]}"
        return "estadual", "TJSP" if re.search(r"\btjsp\b", texto) or _RE_EM_SP.search(texto) else None
    return None, None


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
    # Lote que o próprio site dá por encerrado não reabre por ainda ter praça com data futura.
    fechado_no_site = (isinstance(imovel.oficial, dict) and imovel.oficial.get("lido") is True
                       and imovel.oficial.get("situacao") in ("encerrado", "sem_lance")
                       and status in ("encerrado", "sem_lance"))
    if status not in ("suspenso", "cancelado", "arrematado", "removido") and not fechado_no_site:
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


def _obra_na_frase(frase: str) -> tuple[Optional[int], bool]:
    """Posição da primeira obra que a frase afirma (``None`` se nenhuma) e se a frase nega construção."""
    negada = False
    for m in _RE_OBRA.finditer(frase):
        antes, fim = frase[:m.start()], m.end()
        if (_hipotetico(frase, m.start()) or _RE_HIPOTESE_DEPOIS.match(frase, fim)
                or _RE_OBRA_SEM_DADO.match(frase, fim) or _RE_OBRA_POTENCIAL.search(antes)
                or _RE_BENFEITORIA_DE_TERCEIRO.search(antes) or _RE_OBRA_EM_NOME_DE_LUGAR.search(antes)):
            continue
        geral = bool(m.group("generica") or m.group("geral"))
        if _RE_OBRA_NEGADA_ANTES.search(antes) or _RE_OBRA_NEGADA_DEPOIS.match(frase, fim):
            # "sem casa" não diz que não há galpão: só a negação geral vale como "sem construção"
            negada = negada or (geral and not _RE_OBRA_NAO_REGISTRADA.match(frase, fim))
            continue
        if m.group("generica"):
            continue
        return m.start(), negada
    for m in _RE_TERRA_NUA.finditer(frase):
        antes = frase[:m.start()]
        if not (_RE_VALOR_DA_TERRA_NUA.search(antes) or _negado(frase, m.start()) or _hipotetico(frase, m.start())):
            negada = True
    return None, negada


def _construcao(frases: list[str]) -> Optional[bool]:
    """``True`` se o texto menciona construção, ``False`` se a nega expressamente, ``None`` se não diz.

    É o teste único de ``tem_construcao`` e do fator "benfeitorias" da nota.
    """
    negada = False
    for frase in frases:
        posicao, nega = _obra_na_frase(frase)
        if posicao is not None:
            return True
        negada = negada or nega
    return False if negada else None


def trecho_da_construcao(titulo: str, descricao: str = "") -> Optional[str]:
    """A frase do anúncio que afirma a casa ou outra construção, pelo mesmo teste de ``tem_construcao``."""
    for original, frase in _frases_com_original(titulo, descricao):
        posicao, _ = _obra_na_frase(frase)
        if posicao is not None:
            return _recorte(original, posicao).rstrip(" ;")
    return None


def _definir_construcao(imovel: Imovel, titulo: str, descricao: str, *, texto_inteiro: bool = False) -> None:
    """Grava ``tem_construcao`` e ``construcao_trecho``.

    O já apurado num texto maior que o guardado não se perde. O trecho segue a política dos sinais:
    com ``texto_inteiro`` (coleta) manda o lido agora; sem ele, o guardado. Construção conhecida só
    pela área construída não tem trecho.
    """
    frases = _frases(_normalizar(titulo, descricao))
    lida = _construcao(frases)
    if (_positivo(imovel.area_construida_m2) or imovel.tem_construcao is True or lida is True
            or any(f.get("fator") == "benfeitorias" for f in imovel.nota_fatores)):
        imovel.tem_construcao = True
        antigo, novo = _opcional(imovel.construcao_trecho), trecho_da_construcao(titulo, descricao)
        imovel.construcao_trecho = (novo or antigo) if texto_inteiro else (antigo or novo)
    else:
        imovel.construcao_trecho = None
        if lida is False:
            imovel.tem_construcao = False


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

    Mede a aderência ao objetivo de quem usa o app (um sítio ou chácara para casa de campo, a
    uma distância que permita ir e voltar no fim de semana), a oportunidade (deságio) e os
    riscos que o próprio anúncio deixa ver. Não considera orçamento: preço é filtro do app.

    Benfeitorias e atributos naturais são lidos do título e da descrição; os dois argumentos
    os afirmam quando já foram apurados num texto maior que o guardado.
    """
    p = _pesos(pesos)
    fatores: list[dict] = []

    def somar(fator: str, pontos: float, explicacao: str) -> None:
        inteiro = _arredondar(pontos)
        if inteiro:
            fatores.append({"fator": fator, "pontos": inteiro, "texto": explicacao})

    em_loteamento = "condominio_rural" in imovel.sinais
    rural_incerto = imovel.tipo != "terreno" and 0 < imovel.confianca_rural < 0.75
    if imovel.tipo in ("sitio", "chacara"):
        somar("tipo", p["tipo_sitio_chacara"], "sítio ou chácara, o perfil de casa de campo")
    elif imovel.tipo == "haras":
        somar("tipo", p["tipo_haras"], "haras")
    elif imovel.tipo == "terreno":
        if not em_loteamento:  # lote em loteamento de chácaras já tem o seu próprio alerta
            somar("tipo", p["tipo_terreno"], "terreno sem característica rural clara")
    elif not rural_incerto:  # não se soma "imóvel rural" a quem talvez não seja
        somar("tipo", p["tipo_rural_generico"], "imóvel rural")
    if rural_incerto:
        fraca = imovel.confianca_rural < CONFIANCA_RURAL_BAIXA
        somar("classificacao", p["classificacao_fraca" if fraca else "classificacao_incerta"],
              "não é certo que seja imóvel rural")

    if imovel.desagio_pct is not None and imovel.desagio_pct > 0:
        somar("desagio", min(imovel.desagio_pct * p["desagio_por_ponto"], p["desagio_max"]),
              f"{_arredondar(imovel.desagio_pct)}% abaixo da avaliação")

    km = imovel.dist_capital_km
    if km is not None:
        faixa = ("dist_abaixo_25" if km < 25 else "dist_ate_120" if km <= 120
                 else "dist_ate_180" if km <= 180 else "dist_ate_250" if km <= 250
                 else "dist_acima_350" if km > 350 else None)
        if faixa:
            somar("distancia", p[faixa], f"a {_numero_br(km, 0)} km de São Paulo (linha reta)")

    ha = imovel.area_ha
    if ha is None:
        somar("area", p["area_desconhecida"], "área não informada")
    else:
        faixa = ("area_abaixo_01" if ha < 0.1 else "area_abaixo_02" if ha < 0.2
                 else "area_02_a_05" if ha < 0.5 else "area_05_a_20" if ha <= 20
                 else "area_20_a_50" if ha <= 50 else "area_acima_300" if ha > 300
                 else "area_acima_100" if ha > 100 else None)
        if faixa:
            somar("area", p[faixa], f"área de {_numero_br(ha, 2 if ha < 1 else 1)} ha")

    if imovel.lance_min is None:
        somar("preco", p["sem_preco"], "o anúncio não informa o preço")
    elif imovel.lance_min > PRECO_DE_GRANDE_PROPRIEDADE:
        somar("preco", p["preco_acima_10mi"], "valor acima de R$ 10 milhões")
    if (imovel.status == "aberto" and imovel.modalidade in ("judicial", "extrajudicial")
            and not imovel.proxima_data and not any(q.data for q in imovel.pracas)):
        somar("data", p["sem_data"], "o anúncio não informa a data do leilão")

    frases = _frases(_normalizar(imovel.titulo, imovel.descricao))
    if (benfeitorias or imovel.tem_construcao is True or (imovel.area_construida_m2 or 0) > 0
            or (imovel.tem_construcao is None and _construcao(frases) is True)):
        somar("benfeitorias", p["benfeitorias"], "há menção a casa, galpão ou outra construção")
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
        sinais_trechos=dict(imovel.sinais_trechos),
        nota_fatores=[dict(f) for f in imovel.nota_fatores],
        oficial=dict(imovel.oficial) if isinstance(imovel.oficial, dict) else None,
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
    if imovel.area_texto:
        escrita = parse_area(imovel.area_texto)
        imovel.area_texto = area_decimal(imovel.area_texto)
        if ha and escrita and escrita.centiares and abs(escrita.ha - ha) <= 0.02 * ha:
            ha = escrita.ha
    lida = parse_area(texto) if ha is None or not imovel.area_texto else None
    if ha is None:
        ha = lida.ha if lida else None
        if lida:
            imovel.area_texto = lida.texto
    elif not imovel.area_texto and lida and abs(lida.ha - ha) <= 0.02 * ha:
        imovel.area_texto = lida.texto
        if lida.centiares:  # "13,91,10 hectares" é a medida exata; o campo da fonte vem arredondado
            ha = lida.ha
    imovel.area_ha = ha
    imovel.area_construida_m2 = _positivo(imovel.area_construida_m2) or parse_area_construida(texto)


# "RI local", "CRI", "Cartório local": não dizem qual é o cartório
_RE_CARTORIO_VAZIO = _re(
    r"(?:(?:oficial|cartorio|serventia|oficio)(?:\s+d[eo])?\s*)?"
    r"(?:c\.?\s?r\.?\s?i\.?|r\.?\s?g?\.?\s?i\.?|s\.?r\.?i\.?|registro(?:\s+geral)?\s+(?:de\s+)?imoveis|registro\s+imobiliario)?"
    r"(?:\s*(?:local|competente|respectivo|(?:d[aeo]|dest[ae])\s+(?:comarca|municipio|cidade|localidade)))?\s*\.?"
)


def _cartorio_util(valor: Any) -> Optional[str]:
    cartorio = _opcional(valor)
    return None if cartorio is None or _RE_CARTORIO_VAZIO.fullmatch(sem_acento(cartorio)) else cartorio


def _preencher_registro(imovel: Imovel, texto: str) -> None:
    imovel.processo = formatar_cnj(imovel.processo) or extrair_processo(texto)

    numero, cartorio = extrair_matricula(texto)
    informada = _opcional(imovel.matricula)
    if informada and re.fullmatch(r"\d[\d.]*", informada):
        informada = informada.replace(".", "")
    imovel.matricula = informada or numero
    imovel.cartorio = _cartorio_util(imovel.cartorio)
    if not imovel.cartorio and imovel.matricula and (numero is None or numero == imovel.matricula):
        imovel.cartorio = _cartorio_util(cartorio)

    imovel.car = _opcional(imovel.car) or extrair_car(texto)
    imovel.ccir = _opcional(imovel.ccir) or extrair_ccir(texto)
    imovel.cib = _opcional(imovel.cib) or extrair_cib(texto)

    ocupacao = sem_acento(imovel.ocupacao)
    imovel.ocupacao = ocupacao if ocupacao in OCUPACAO else detectar_ocupacao(texto)


# --------------------------------------------------------------------------- #
# Interface
# --------------------------------------------------------------------------- #

def lance_divergente(imovel: Imovel, agora: datetime) -> Optional[dict]:
    """Outro anúncio do mesmo imóvel, para o mesmo dia (ou sem data), com lance mínimo menor.

    Exige diferença de pelo menos 0,5% e guarda o menor lance. O valor de outra praça do próprio
    registro não conta: muitos sites mostram logo o lance da 2ª praça.
    """
    principal = imovel.lance_min
    if not principal:
        return None
    dia = de_iso(imovel.proxima_data).astimezone(BRT).date() if imovel.proxima_data else None
    proprios = [p.lance_min for p in imovel.pracas if p.lance_min]
    achados: list[tuple[float, str, Optional[str]]] = []
    for outra in imovel.outras_fontes:
        lance, url = _positivo(outra.get("lance_min")), outra.get("url")
        if lance is None or not isinstance(url, str) or not url or lance > principal * (1 - DIFERENCA_DE_LANCE):
            continue
        if any(abs(lance - p) < DIFERENCA_DE_LANCE * p for p in proprios):
            continue
        quando = _data_de_praca(outra.get("proxima_data"))
        if quando is not None and (quando < agora or dia is not None and quando.astimezone(BRT).date() != dia):
            continue
        achados.append((lance, url, iso(quando)))
    if not achados:
        return None
    lance, url, data = min(achados, key=lambda a: (a[0], a[2] or "9", a[1]))
    return {"lance_min": lance, "fonte": nome_do_site(url), "url": url, "data": data}


def _derivar_do_registro(imovel: Imovel, agora: datetime) -> None:
    """Ramo, tribunal, data e lance divergentes: saem só dos campos e são sempre refeitos."""
    imovel.ramo = imovel.tribunal = None
    if imovel.modalidade == "judicial":
        imovel.ramo, imovel.tribunal = justica_do_leilao(imovel.processo, imovel.origem)
    imovel.data_divergente = data_divergente(imovel, agora)
    imovel.lance_divergente = lance_divergente(imovel, agora)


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
    for campo in ("titulo", "descricao", "endereco"):  # registros antigos podem ter escapes
        if getattr(novo, campo):
            # e podem ter sido guardados antes de os documentos pessoais serem apagados
            setattr(novo, campo, mascarar_documentos(limpar(getattr(novo, campo))))
    _mascarar_trechos(novo)
    novo.cartorio = _cartorio_util(novo.cartorio)
    _calcular_leilao(novo, agora)

    # sinais que passaram a existir depois que o registro foi lido, apurados no texto guardado
    frases = _frases(_normalizar(novo.titulo, novo.descricao))
    sinais = set(novo.sinais)
    if _indisponibilidade(frases):
        if "indisponibilidade" not in sinais and not _penhoras_multiplas(frases):
            sinais.discard("penhoras_multiplas")  # antes a indisponibilidade acendia este
        sinais.add("indisponibilidade")
    if _maior_area(frases):
        sinais.add("maior_area")
    novo.sinais = _sinais_derivados(novo, sinais, fmp)

    _definir_construcao(novo, novo.titulo, novo.descricao)
    _derivar_do_registro(novo, agora)
    _preencher_trechos(novo, novo.titulo, novo.descricao, fmp)
    _pontuar(novo, pesos)
    return novo


def _pontuar(imovel: Imovel, pesos: Optional[Mapping[str, float]], frases: Optional[list[str]] = None) -> None:
    """Grava nota e fatores; o que já foi lido do texto inteiro não se perde com o corte."""
    anteriores = {f.get("fator") for f in imovel.nota_fatores}
    imovel.nota, imovel.nota_fatores = calcular_nota(
        imovel,
        pesos,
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

    # 1. textos (os dados são lidos da descrição inteira; o corte é só do que se guarda).
    #    CPF, CNPJ e RG que venham no anúncio têm os dígitos apagados antes de qualquer uso:
    #    nenhum documento pessoal é guardado na base, nem nos trechos que explicam os alertas.
    descricao = mascarar_documentos(limpar(novo.descricao))
    titulo = mascarar_documentos(limpar(novo.titulo, TITULO_MAX))
    ocupacao_da_fonte = sem_acento(novo.ocupacao) == "ocupado"
    novo.url = str(novo.url or "").strip()
    for campo in ("bairro", "endereco", "leiloeiro", "origem", "area_texto"):
        setattr(novo, campo, _opcional(getattr(novo, campo), 300))
    if novo.endereco:
        novo.endereco = mascarar_documentos(novo.endereco)
    _mascarar_trechos(novo)
    completo = ". ".join(t.rstrip(" .") for t in (titulo, descricao) if t)
    # "13,91,10 hectares" (hectare, are e centiare) sai decimal; a descrição fica como no anúncio
    titulo = area_decimal(titulo)

    # 2. local
    if not _localizar(novo, ". ".join(t for t in (completo, novo.endereco) if t)):
        return None

    # 3. dados do texto
    _preencher_area(novo, completo)
    _preencher_registro(novo, completo)

    # 4. classificação (um registro já classificado, relido sem a categoria da fonte, a mantém)
    if not (novo.categoria_fonte is None and novo.confianca_rural > 0):
        resultado = classificar(titulo, descricao, novo.categoria_fonte, novo.area_ha,
                                bairro=novo.bairro, endereco=novo.endereco)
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
    _preencher_trechos(novo, titulo, descricao, fmp, ocupacao_da_fonte=ocupacao_da_fonte, texto_inteiro=True)

    # 7. construção, justiça e data divergente
    frases = _frases(_normalizar(titulo, descricao))
    _definir_construcao(novo, titulo, descricao, texto_inteiro=True)
    _derivar_do_registro(novo, agora)

    # 8. nota
    _pontuar(novo, pesos, frases)
    return novo
