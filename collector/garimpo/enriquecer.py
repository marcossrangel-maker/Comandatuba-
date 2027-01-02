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
from itertools import islice
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

from . import municipios
from . import piso as _piso
from .classificar import classificar
from .deduplicar import nome_do_site
from .filtros import data_divergente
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
ARQUIVO_FMP = Path(__file__).with_name("dados") / "fmp_sp.json"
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
# "não se identificou contrato de arrendamento": só até a vírgula; as enumerações de ônus têm regra própria (`nada_consta`)
_RE_NAO_SE_ACHOU = _re(r"\bnao\s+se\s+(?:constat|identific|localiz|encontr|apur|detect)(?:ou|aram)\b")
# o que se nega é o fim, o pagamento ou um dado do gravame, que por isso mesmo existe: "não há notícia do término do arrendamento",
# "não há comprovante de pagamento da multa ambiental", "não foi cumprido o termo", "não consta a data da hipoteca"
_FIM_OU_DADO = (r"(?:baixa|cancelamento|levantamento|extincao|termino|encerramento|rescisao|quitacao|pagamento|cumprimento|data|prazo|valor|saldo)")
_RE_NEGA_O_FIM = _re(
    r"\b(?:nao\s+(?:ha|havendo|houve|consta\w*|existe\w*|(?:foi|foram)\s+(?:apresentad|localizad|encontrad|juntad|identificad|informad|comprovad)[oa]s?|se\s+\w+)|sem)\s+"
    rf"(?:(?:[oa]s?|qualquer|nenhum\w*|noticias?|informac(?:ao|oes)|comprovantes?|comprovacao|prova|certidao|averbacao|documentos?|registro|d[aeo]s?)\s+){{0,4}}?{_FIM_OU_DADO}\s+d[aeo]s?\b|"
    r"\bnao\s+(?:foi|foram)\s+(?:pag|quitad|cumprid|cancelad|baixad|extint|rescindid|encerrad|levantad|sanad|regularizad)[oa]s?\s+[oa]s?\b"
)
# ponto em que a negação anterior deixa de valer
_RE_FIM_NEGACAO = _re(
    # "o devedor não foi encontrado, motivo pelo qual se averbou ...": começa outra oração, com verbo próprio
    r",\s*(?:(?:motivo|razao)\s+pel[oa]|pel[oa]\s+(?:que|qual)|de\s+modo\s+que|(?:sendo|tendo\s+sido|foi|foram|houve)\s+(?:entao\s+|assim\s+)?(?:[oa]s?\s+)?(?:averbad|registrad|decretad|determinad|deferid|penhorad|constitu|penhor|arrest|indispon)|"
    r"(?:averb|registr|decret|determin|penhor)(?:ou|aram)\b|(?:teve|tiveram|sofreu|sofreram)\b)|"
    r"\b(?:mas|porem|contudo|entretanto|todavia)\b|,\s*(?:com|possui\w*|tem|conta|apresenta|ha)\b|"
    # "não há hipoteca e o imóvel está arrendado": sujeito e verbo novos abrem outra afirmação
    r"\be\s+[oa]\s+(?:imovel|bem|sitio|fazenda|chacara|gleba|area|propriedade)\s+(?:(?:se\s+)?(?:esta|encontra|acha)\b(?:-se)?|foi|e|possui|tem)\b"
)
# hipótese ou fórmula genérica ("eventuais", "caso haja"), que não afirma nada sobre o imóvel
_RE_HIPOTESE = _re(
    r"(?<![-\w])(?:caso|se(?!\s+trata)|quando|eventual\w*|eventuais|possive(?:l|is)|porventura|acaso|"
    r"na\s+hipotese|havendo|ainda\s+que|mesmo\s+que|(?<!ou )seja\w*|esteja\w*|estiver\w*)(?![-\w])"
)

# ponto em que a hipótese deixa de valer ("em caso de X o leilão prossegue, e consta Y", "eventuais X, mas há Y")
_RE_FIM_HIPOTESE = _re(r"\b(?:mas|porem|contudo|entretanto|todavia|e)\s+(?:ainda\s+|tambem\s+)?(?:consta[m]?|existem?|ha|pesa[m]?|recai|recaem)\b")

# "fração ideal", "parte ideal", "metade ideal" e "quota-parte"
_RE_FRACAO_TERMO = _re(
    r"\b(?:frac(?:ao|oes)\s+(?:ideal|ideais)|partes?\s+(?:ideal|ideais)|metade\s+ideal|(?P<quota>(?:quota|cota)s?[\s-]+partes?))\b"
)
# percentual menor que 100 do próprio bem ("50% (cinquenta por cento) do imóvel")
_RE_FRACAO_PERCENTUAL = _re(
    rf"(?<![\d,.])\d{{1,2}}(?:[.,]\d+)?\s*(?:%|por\s+cento)\s*(?:\([^)]*\)\s*)?(?:d[oa]|sobre\s+[oa])\s+{_REFERIDO}"
    rf"(?:{_BEM}|area\s+de\s+terras?|nua[\s-]+propriedade)\b"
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

# o que, antes da fração, a faz objeto da venda ou da titularidade ("leilão de 50% do imóvel")
_RE_VENDA_DA_FRACAO = _re(
    r"\b(?:leila|leilo|penhor|vend|alien|constri|arrest|arrematac|transmi|doac|doad|adquir|hipotec|arrend|particip|copropr|co-propr|"
    r"titular|proprietari|propriedade|executad|devedor|condomin|pertenc|direito|quinhao|meacao)\w*|\b(?:hasta|partes?|quotas?|cotas?|frac(?:ao|oes)|usufruto|objeto)\b"
)
# o mesmo, colado à fração: aí o que o texto diz depois ("com pasto formado") descreve o imóvel, e não a fração
_RE_VENDA_COLADA_A_FRACAO = _re(
    rf"(?:{_RE_VENDA_DA_FRACAO.pattern})(?:\s+(?:judicial|ideal|ideais|publica|d[aeo]s?|sobre|correspondentes?|equivalentes?|referentes?|a|ao|apenas|somente|"
    r"recai\w*|incid\w*|e|sera))*\s*$|\b(?:lances?|valor|preco)\s+(?:(?:minim|inicia)\w+\s+)?para\s*$"
)
# o que, colado antes da fração, mostra que ela mede o uso do solo ("a casa ocupa 1/3 do terreno", "irrigação em 60% da
# fazenda"). Entre a palavra e a fração só cabe ligação: em "a casa construída e 50% do imóvel" as duas coisas vão a leilão
_LIGA_A_MEDIDA = (
    r"(?:\s*\(|\s+(?:em|de|d[oa]s?|cerca|aproximadamente|aprox\.?|quase|uns|os|as?|o|por|n[oa]s?|sobre|mais|menos|ate|torno|volta|equivale\w*|correspond\w*|represent\w*|"
    r"compreend\w*|abrang\w*|cobr\w+|ocup\w*|perfaz\w*|esta|estao|sao|apenas|somente|total\w*|natural|nativa|formad[oa]|plantad[oa])\b)*\s*$"
)
_RE_FRACAO_DO_SOLO = _re(
    r"\b(?:taxa\s+de\s+ocupacao|energia|planicie|(?:de|a)clive|cana(?:\s+de\s+acucar)?|topografia|relevo|varzea|brejo|solo|"
    r"(?:ocupa|abastec|irriga|past|lavoura|eucalipt|cultiv|plant|mecaniz|cercad|"
    rf"constru|edific|permeab|vegeta|alaga|aproveit|utiliz|cort[ao]|atravess|banh|pomar)\w*|plan[oa]s?|cafe\w*|reserva|mata)\b{_LIGA_A_MEDIDA}"
)
# ... ou o preço e o pagamento ("lance mínimo de 50% do bem", "entrada de 25% do imóvel")
# "valor de 50% do imóvel: R$ 150.000,00" é o preço da parte vendida; só mede o preço o valor que se compara ("não inferior a
# 50% do bem", "valor mínimo de 50%")
_RE_FRACAO_DO_PRECO = _re(
    r"\b(?:lances?|desagio|abatimento|arras|saldo|restante|entrada|pagament\w*|pagar\w*|pague|quit\w+|deposit\w+|recolh\w+|adiant\w+|"
    r"(?:valor|preco)(?=[\s\w:]*?\b(?:minim|vil|inferior|superior|acima|abaixo|menor|maior|igual|correspond|equival|a\s+partir)))"
    r"(?:[\s:]+(?:minim\w+|inicia\w+|vil|nao|ser|poder\w*|dever\w*|fica\w*|corresponde\w*|inferior|superior|acima|abaixo|menor|maior|igual|partir|de|d[oa]|a|ao|em|sera|e|for|no|na|correspond\w*|equival\w*|"
    r"os|o|restantes?|total|ato|segund[oa]|primeir[oa]|praca|leilao|que|aos?)\b)*[\s:]*$"
)
# "lance mínimo de 50% do imóvel: R$ 250.000,00": o preço dado à fração tanto pode ser o da parte à venda quanto metade da
# avaliação do todo, e sai "A confirmar:"
_RE_PRECO_DA_FRACAO = _re(r"(?:\s+(?:rural|matriculad[oa]|sob|n[º°o.]*|descrit[oa]|acima|penhorad[oa]|objeto|da|matricula|[\d.]+)\b)*\s*(?:[:=\-(]|,?\s*(?:e|sera|no\s+valor|em)\s+(?:de\s+)?)\s*r\$")
# "Bem: 1/3 do imóvel com pastagem": o rótulo diz que a parte é o que se vende
_RE_ROTULO_DO_BEM = _re(r"(?:^|[\s|(])(?:bem|bens|objeto|lote(?:\s+[\w-]{1,6})?)(?:\s+(?:a\s+ser(?:em)?|d[oa]|objeto|levad[oa]|submetid[oa]|em)\s+\w+){0,2}\s*[:\-]\s*$")
# "em 60% da fazenda" e "cerca de 30% do terreno" medem o terreno: ninguém vende "cerca de" uma parte
_RE_FRACAO_APROXIMADA = _re(
    r"\b(?:em|cerca\s+de|aproximadamente|aprox\.?|quase|mais\s+de|menos\s+de|em\s+torno\s+de|por\s+volta\s+de)\s+(?:os\s+)?$"
)
# "leilão do pasto correspondente a 50% do imóvel": o que se vende é o pasto, que é essa parte do imóvel
_RE_VENDA_DO_QUE_CORRESPONDE = _re(
    r"\b(?:leilao|venda|penhora|alienacao|arrematacao|hasta)\s+(?:judicial\s+)?d[aeo]s?\s+(?:\w+\s+){1,3}(?:correspondente|equivalente|referente|relativ[oa])s?\s+a\s*$"
)
# "metade do sítio é plana", "30% do terreno em declive": o que vem depois é o relevo ou o uso do solo
_RE_FRACAO_DESCRITA_DEPOIS = _re(
    r"\s+(?:(?:e|sao|esta|estao|era|fica|encontra-se|possui|tem|apresenta)\s+(?:(?:tod[oa]|totalmente|quase|area\s+de|compost[oa]\s+(?:de|por)|"
    r"formad[oa]\s+(?:de|por)|em|de|com|por|terreno|terra|topografia|relevo|solo|bastante|bem|praticamente)\s+){0,3}|(?:em|de)\s+(?:area\s+de\s+)?)"
    r"(?:matas?|past(?:o|os|agem|agens)|plan[oa]s?|(?:de|a)clive|montanh\w*|varzea|nativ\w*|vegeta\w*|lavoura\w*|cana\w*|cafe\w*|eucalip\w*|pinus|"
    r"laranj\w*|agricult\w*|mecaniz\w*|irrigad\w*|aproveit\w*|reserva|app|brejo\w*|morro\w*|ondulad\w*|acidentad\w*|cultiv\w*|plantad\w*|"
    r"gramad\w*|arborizad\w*|pomar\w*|capoeira|cerrado|produtiv\w*|improdutiv\w*|alaga\w*|inclinad\w*|ingreme\w*|preservad\w*|florest\w*)\b"
)
# ainda assim, a fração que o texto diz vendida, penhorada ou de alguém é a que vai a leilão
_RE_FRACAO_VENDIDA_DEPOIS = _re(
    r"[^;]{0,100}?\b(?:penhorad|leiload|alienad|vendid|ofertad|pertenc|executad|(?:vai|vao|ira|irao|levad[oa]s?)\s+a\s+(?:leilao|hasta|praca)|(?:a\s+)?outra\s+(?:metade|parte)|"
    r"(?:os\s+)?demais\s+(?:proprietari|condomin|copropriet))")
# "25% do imóvel à vista e o saldo em 30 parcelas"
_RE_FRACAO_DO_PAGAMENTO = _re(r"\s+(?:a\s+vista|no\s+ato|de\s+entrada)\b[^.;]{0,40}?\b(?:saldo|restante|parcel)")
# "os titulares de parte ideal", "condôminos com fração ideal": quem a cláusula manda intimar
_RE_TITULAR_DA_PARTE = _re(
    r"\b(?:titular|co-?proprietari|condomin|proprietari|detentor|possuidor|don[oa])\w*\s+(?:(?:d[aeo]s?|com|em)\s+)?"
    r"(?:(?:as?|suas?|respectiv\w+|qualquer|outras?|demais|eventuais)\s+)?$"
)
_RE_FRACAO_COM_MEDIDA = _re(r"[^.;,]{0,30}?(?:\d\s*%|\d\s*/\s*\d|\bmetade\b)")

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
    r"\b(?:leilao|venda|alienacao|penhora)\s+(?:recai\w*|incid\w+)\s+(?:\w+\s+)?sobre\s+(?:a\s+)?posse\b(?!\s+direta)|"
    # "imóvel de posse, com contrato de gaveta": a posse é o que existe; "em posse do executado" é ocupação
    # só quando a oração para em "posse", mede a área ou diz que falta o título: "de posse regular", "de posse definitiva" e qualquer
    # outro adjetivo gabam a posse de quem é dono, salvo a "mansa e pacífica", que é a da usucapião. O domínio afirmado depois afasta
    r"\b(?:imovel|area|terreno|sitio|chacara|gleba)\s+(?:rural\s+)?de\s+posse\b"
    r"(?=\s*(?:$|[,.;:()|/\-])|\s+(?:de\s+\d|sem|ainda|nao|ha\s+(?:mais\s+de\s+)?\w+\s+anos|mansa|pacifica|antiga|velha|apenas|somente|em|n[oa]|situad\w+|localizad\w+|com\s+(?:(?:area\s+(?:total\s+)?(?:de\s+)?|cerca\s+de\s+|aproximadamente\s+)*\d|casa|area|benfeit\w+|contrato|recibo|pomar|pasto|nascente))\b)"
    r"(?!(?:(?!\b(?:sem|nao|nem|falta\w*|ausencia|inexist\w*|pend\w*|aguard\w*|gaveta|regularizar|futur[oa]|usucap\w*|cessao|possessori\w*)\b)(?:[^.;]|\.(?=\d))){0,120}?\b(?:matriculad[oa]|matricula(?!\s+(?:mae|maior|da\s+area\s+maior))|escritur\w*(?!\s+(?:publica\s+)?d[eao]\s+(?:posse|cess|direit))|registrad\w*|dominio)\b)|"
    rf"\bvende(?:m)?-se\s+(?:a\s+)?posse\s+(?:d[aeo]s?|sobre)\s+(?:(?:um|uma|o|a)\s+)?{_BEM}\b|"
    r"\b(?:apenas|somente|tao[\s-]somente|mera|simples)\s+(?:a\s+|da\s+|de\s+)?posse\b(?!\s+direta)|"
    rf"\bposse\s+(?:d[eo]|sobre)\s+(?:o\s+|um\s+)?{_BEM}\s+(?:rural\s+)?sem\s+(?:titulo|escritura|matricula|registro)\b"
)

_RE_TITULO_A_SEGUIR = _re(
    r"\s*(?:(?:com|possui|tem|sob\s+a|objeto\s+da)\s+)?(?:matricula(?!\s+(?:mae|maior|da\s+area\s+maior))|matriculad[oa]|escritura(?!\s+(?:publica\s+)?d[eao]\s+(?:posse|cess|direit))|registrad[oa]|transcricao|dominio)\b"
    r"(?![^.;]{0,80}?\b(?:nao|sem|nem|inexist\w*|pend\w*|falta\w*|ausencia|aguard\w*|gaveta|regularizar|futur[oa]|usucap\w*)\b)")


def posse_com_titulo_a_seguir(frase: str, pos: int, seguinte: str) -> bool:
    """"Imóvel de posse. Matrícula nº 12.345 ...": a frase acaba em "de posse" e a seguinte abre com o título do imóvel. O texto
    diz as duas coisas, e a análise dá a venda de posse como "A confirmar:"."""
    m = _RE_POSSE.match(frase, pos)
    return bool(m) and m.group(0).endswith("de posse") and not frase[m.end():].strip(" .") and bool(_RE_TITULO_A_SEGUIR.match(seguinte))


# nua-propriedade ou nu-proprietário
_RE_NUA = _re(r"\bnua?[\s-]+propriedade\b|\bnu[\s-]+proprietari[oa]s?\b")
# usufruto reservado ou instituído em favor de alguém (não o uso comum da palavra)
_RE_USUFRUTO = _re(
    r"\b(?:reserva\w*|institui\w+|constitui\w+|gravad\w+\s+(?:com|de|por)|onerad\w+\s+(?:com|por)|clausula\s+de|"
    r"sujeit\w+\s+ao?)\s+(?:(?:o|a|de|do|um)\s+){0,2}(?:direito\s+(?:real\s+)?de\s+)?usufruto\b|"
    r"\busufruto\s+(?:vitalicio|temporario|reservado|instituido|constituido|registrado|averbado|em\s+(?:favor|nome)|"
    r"a\s+favor|pertencente)|\busufrutuari[oa]s?\b"
)
# usufruto dito sem "em favor" nem "registrado": no verbo que o afirma ou ressalva, no campo de ônus e no que se diz dele
# depois. O uso comum da palavra ("usufruto de lago", "usufruto de todos os moradores") fica fora
# O que vem depois de "usufruto de": com verbo de registro ("consta", "gravado", "reservado"), vale tudo o que não seja lazer ou uso
# comum; com verbo de qualquer texto ("com", "possui", "tem"), só a pessoa, o imóvel ou o ato. "Usufruto pleno da natureza" é o comum
_USUFRUTO_DE_LAZER = (
    r"(?!\s+(?:(?:pleno|total|comum|livre|coletiv[oa]|exclusiv[oa]|compartilhad[oa])\s+)?(?:d[aeo]s?|pel[oa]s?)\s+(?:(?:uma?|uns|toda|todo|todas|todos|sua|seu|[oa]s?)\s+)*"
    r"(?:lag|represa|acude|rio|riacho|corrego|piscina|natureza|clube|lazer|estrada|agua|nascente|cachoeira|praia|morador|(?:area|areas)\s+(?:comu[mn]|de\s+lazer|verde|socia)|"
    r"condomin|espaco|vista|paisag|parque|salao|infraestrutura|beneficio|campo|quadra|playground|churrasqueira|horta|poco|pomar|trilha|bosque|mata|tranquil|sossego|ar\b|visitante|hospede|"
    r"convidado|benfeitoria|estrutura|conforto|familias|todos|ambiente))"
)
# "usufruto total da natureza", "usufruto da piscina": o uso de uma comodidade, e não o direito real
_RE_USUFRUTO_DE_COMODIDADE = _re(rf"usufruto\b(?!{_USUFRUTO_DE_LAZER})")
_USUFRUTO_DE_ALGUEM = (
    r"(?!\s+(?:pleno|total|comum|livre|coletiv|exclusiv|compartilhad|gratuit|ilimitad))(?!\s+(?:d[aeo]s?|pel[oa]s?)\s+(?:(?:seus?|suas?|[oa]s?|uma?)\s+)*"
    r"(?!(?:executad|genitor|pais?\b|mae|av[oo]s?\b|doador|viuv|conjuge|terceir|proprietari\w*\s+(?:anterior|primitiv|falecid)|devedor|imove|be[mn]|propriedade|area\b(?!\s+(?:de\s+lazer|comum|verde|social))|"
    r"sitio|chacara|fazenda|gleba|terreno|metade|matricula|\d+(?:[.,]\d+)?\s*%|\d+\s*/\s*\d|(?:r|av)\.?\s*\d|parte\s+ideal|familia\s+d[eo]|sr|dona|don\b)))"
)
_RE_USUFRUTO_SECO = _re(
    r"\b(?:consta\w*|existencia\s+d[eo]|pesa\w*|recai\w*|incid\w+|subsist\w+|permanec\w+|remanesc\w+|onerad\w+|"
    r"gravad\w+|respeit\w+|ressalv\w+|mant(?:id|em|ev)\w*|prejuizo|cientes?|ciencia|sujeit\w+|gravames?|onus|registro|averbacao|reserv(?:ou|aram|ando|ad[oa]s?)|ha|existe\w*)\s+"
    r"(?:(?:para|si|a|se|mesm[oa]s?)\s+){0,3}"
    r"(?:(?:ainda|tambem|[oa]|um|ao|d[eo]|por|com|(?:sobre\s+)?[oa]\s+(?:imovel|bem)|na\s+matricula|direito(?:\s+real)?|registro|averbacao|clausula|gravame|onus|"
    rf"restricao)\s+){{0,4}}?usufruto\b{_USUFRUTO_DE_LAZER}|"
    r"\b(?:com|possui\w*|tem)\s+(?:(?:ainda|tambem|[oa]|um|d[eo]|registro|averbacao|clausula|gravame|onus|direito|restricao)\s+){0,4}?"
    rf"usufruto\b{_USUFRUTO_DE_ALGUEM}|"
    r"\busufruto\s+(?:vitalicio\s+)?(?:de|sobre)\s+(?:\d+(?:[.,]\d+)?\s*%|\d+\s*/\s*\d|metade)|"
    r"\busufruto\s+(?:(?:sobre\s+o\s+(?:imovel|bem)|d[oa]\s+(?:imovel|bem)|registrado\s+)?\s*(?:(?:ainda\s+)?nao\s+(?:(?:foi|esta|se\s+encontra)\s+)?(?:ainda\s+)?|a\s+ser\s+|por\s+|a\s+)"
    r"(?:cancela|extin|baixa)|"
    r"permanec\w+|subsist\w+|continu\w+|existente|vigente|em\s+vigor|ativo|constante|simultaneo|n[oa]\s+(?:matricula|r\b|av\b)|"
    r"d[eoa]s?\s+(?:seus?\s+|suas?\s+)?(?:executad|genitor|pais?\b|mae|av[oo]s?\b|doador|viuv|conjuge|terceir|proprietari\w*\s+(?:anterior|primitiv|falecid)|devedor|imovel|bem\b|r\.?\s*\d))|"
    # solto entre pontuação só vale no rol de ônus: "área de lazer, usufruto e descanso" é o uso comum da palavra
    r"(?P<solto>(?:^|[:;,|(]|\s-)\s*usufruto\s*(?:$|[:,;|()]|-\s|e\b))|"
    # o usufruto em segundo lugar no rol: "Ônus: penhora, hipoteca e usufruto", "Av.5 penhora e R.4 usufruto", "Ônus: R.4 usufruto"
    r"(?:\b(?:penhoras?|hipotecas?|arrestos?|servid(?:ao|oes)|indisponibilidades?|alienacao\s+fiduciaria|arrendamentos?|clausulas?\s+\w+)(?:\s*,|\s+e|\s*/)\s*(?:(?:de|o|um)\s+)?"
    r"(?:(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\s*[\-:]?\s*)?|[:;,]\s*(?:r|av)\s*[.\-]?\s*\d{1,3}\s*[\-:]?\s*)usufruto\b"
    rf"{_USUFRUTO_DE_LAZER}"
)
# "lazer, usufruto e descanso", "moradia, usufruto e investimento": ao lado de outra palavra de desfrute, é o uso comum da palavra
_DESFRUTE = (r"(?:lazer|descanso|recreio|veraneio|moradia|investimento|diversao|entretenimento|convivio|contemplacao|ferias|passeio|sossego|tranquilidade|"
             r"bem[\s-]estar|fi(?:m|ns)\s+de\s+semana|turismo|eventos?|festas?|temporada)")
_RE_DESFRUTE_ANTES = _re(rf"(?<!\bdireito\s)(?<!\bdireito\sde\s)(?<!\bdireito\sreal\sde\s)\b{_DESFRUTE}\s*(?:,|\be\b|/)\s*(?:(?:de|o|para|ao)\s+)?$")
_RE_DESFRUTE_DEPOIS = _re(rf"\s*(?:,|\be\b|/)?\s*(?:(?:de|o|para|ao)\s+)?{_DESFRUTE}\b")
_RE_ROL_DE_ONUS = _re(
    r"\b(?:onus|gravames?|restric(?:ao|oes)|penhoras?|hipotec\w+|arrestos?|sequestros?|servid(?:ao|oes)|indisponibilidades?|alienacao\s+fiduciaria|clausulas?|averb\w+|registr\w+|matricula|"
    r"inalienab\w+|impenhorab\w+|incomunicab\w+|nua[\s-]propriedade|doac\w+|doador\w*|habitacao|vitalici\w+)\b|(?<![a-z0-9])(?:r|av)\s*[.\-]\s*\d")
# "titular de usufruto, uso, habitação, enfiteuse, direito de superfície ...": a lista de direitos reais que o CPC (art. 889) e o
# Código Civil (art. 1.225) enumeram. Com o ato ou "em favor de" logo depois, o usufruto é o do imóvel
_RE_USUFRUTO_NA_LISTA_DA_LEI = _re(
    r"(?:\s*(?:,|/|\b(?:e|ou|e/ou)\b)\s*)+(?:(?:de|do|o|a|direitos?|real|reais)\s+)*(?:uso|habitacao|enfiteuse|superficie|servid(?:ao|oes)|concess(?:ao|oes))\b"
    r"(?=[^.;]{0,160}?\b(?:uso|habitacao|enfiteuse|superficie|concess(?:ao|oes)|laje)\b)(?![^.;]{0,160}?(?:\bem\s+favor\b|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d))"
)
_RE_LISTA_DA_LEI_ANTES = _re(r"\b(?:uso|habitacao|enfiteuse|superficie|concess(?:ao|oes))\b[^.;]{0,80}?(?:,|\b(?:e|ou)\b)\s*(?:(?:de|do|o)\s+)?$")
_RE_TITULAR_DO_DIREITO = _re(r"\btitular(?:es)?\s+(?:d[aeo]s?)?\s*:?\s*(?:direitos?\s+(?:reais|real)\s+(?:de\s+)?)?$")
# "não consta o cancelamento do usufruto", "pendente a baixa do usufruto": o que se nega é o fim dele
_RE_USUFRUTO_POR_CANCELAR = _re(
    r"\b(?:nao\s+(?:consta|ha|houve)|pendente|falta\w*|aguarda\w*|sem)\s+(?:(?:noticias?|comprovac(?:ao|oes)|comprovantes?|prova|informac(?:ao|oes))\s+d[aeo]\s+)?(?:(?:averbar|registrar|promover|requerer|providenciar)\s+)?(?:[oa]\s+)?"
    r"(?:cancelamento|baixa|extincao|averbacao\s+d[oa]\s+(?:cancelamento|baixa|extincao))\s+d[oe]\s+usufruto\b"
)
_RE_USUFRUTO_CONCRETO = _re(r"\s*,?\s*(?:(?:vitalicio|registrad[oa]|averbad[oa]|constituid[oa]|instituid[oa]|reservad[oa])\s+)*(?:em\s+favor|(?:(?:d?[oa]|n[oa]|sob\s+[oa])\s+)?(?:r|av)\s*[.\-]?\s*\d)")
# só a ressalva do usufruto, sem dizer de quem é nem em que ato está
_RE_USUFRUTO_RESSALVADO = _re(r"\b(?:respeit|ressalv|prejuizo)\w*\s+(?:\w+\s+){0,2}?usufruto\b(?!\s+(?:registrad|averbad|em\s+favor|vitalicio|d[aeo]s?\s))")
# "Usufruto: não há", "Arrendamento: inexistente": o campo respondido com a negativa
# Nega só quem responde "não" e para, ou diz que não há, não consta, não foi localizado. "Não paga", "não cumprido", "não há
# comprovante" e qualquer outra palavra depois do "não" falam do que já existe, e o sinal fica
_FECHA_O_CAMPO = (r"(?:\s+(?:nenhum\w*|qualquer|registrad\w+|averbad\w+|vigente|em\s+vigor|onus|gravames?|na\s+matricula|n[oa]\s+(?:imovel|bem|local|area|propriedade|momento)|sobre\s+o\s+(?:imovel|bem)|"
                  r"ate\s+(?:a\s+presente\s+data|o\s+momento)|neste\s+momento|para\s+o\s+imovel))*\s*(?:$|[.;,|)(/]|-\s)(?!\s*(?:salvo|exceto|apenas|somente|so\b|mas|porem|a\s+nao\s+ser|alem))")
_RESPONDE_QUE_NAO_HA = (
    r"(?:\(\s*\)\s*sim\s*\(\s*x\s*\)\s*nao|nao(?!\s+(?:averbad|registrad|vigente|em\s+vigor))(?:\s+(?:ha|havia|houve|consta\w*|existe\w*|possui\w*|tem|ocorre\w*|se\s+aplica|aplicavel|(?:(?:foi|foram|se)\s+)?(?:identific|localiz|encontr|constat|detect)\w+))?|"
    r"nada(?:\s+(?:consta|ha|a\s+(?:declarar|constar|registrar)))?|nenhum\w*|inexist\w+|negativ\w+)" + _FECHA_O_CAMPO)
# também o parêntese ("Usufruto (não)") e o campo em branco ou zerado ("Usufruto: N/A", "Usufruto: -", "Usufruto: 0", "Usufruto: livre")
_CAMPO_EM_BRANCO = r"(?:n\s*/\s*a|n\.\s*a\.?|-{1,3}|_{2,}|0(?![.,]?\d)|zero|livre|isent[oa])\s*(?:$|[.;,)])"
_RE_CAMPO_DO_SINAL_NEGADO = _re(
    r"(?:\s+(?:rural|agricola|registrad[oa]|averbad[oa]|(?:sobre|d[eo]|n[oa])\s+(?:[oa]\s+)?\w+)){0,2}\s*[:\-(]\s*(?:resposta\s*:\s*)?(?:" + _RESPONDE_QUE_NAO_HA + "|" + _CAMPO_EM_BRANCO + ")"
)
# usufruto já extinto, cancelado ou renunciado
_RE_USUFRUTO_EXTINTO = _re(
    # "o usufruto não foi cancelado", "a ser cancelado" e "não consta o cancelamento do usufruto" dizem que ele continua
    r"\busufruto\b(?:(?!\b(?:sera|serao|ser|ate|nao|deve\w*|pendente\w*|falta\w*|sem|aguard\w+|pedido|requer\w*)\b)(?:[^.;]|(?<=\bav)\.|(?<=\br)\.|\.(?=\d))){0,60}?\b(?:extint|cancelad|baixad|renunciad)\w*|"
    r"\b(?:extincao|extint[oa]|cancelamento|cancelad[oa]|baixa|renuncia)\s+(?:(?:d[eoa]|ao?)\s+)?(?:referid[oa]\s+|o\s+)?usufruto\b|"
    r"\b(?:livre\s+de|sem)\s+(?:qualquer\s+)?usufruto\b"
)
# o fim do usufruto que ainda não aconteceu: falta averbar, pediu-se, foi negado
_RE_FIM_POR_ACONTECER = _re(
    r"\b(?:nao|sem|falta\w*|pendente\w*|aguard\w+|pedidos?|requer\w*|acao|embargos|indefer\w*|negad\w*|rejeit\w*|visand\w*|sera|dever\w*|depend\w+|apos|ate)\b"
    r"[^.;,]{0,50}$"
)
# a cláusula que manda intimar "os coproprietários, usufrutuários, arrendatários, credores e demais interessados" é a
# fórmula do edital (CPC, art. 889) e não diz que exista um deles
_RE_INTIMA = _re(r"\b(?:intimad|intimac|intimar|cientificad|cientificac|cientificar|notificad|notificac|notificar)\w*|\bcientes?\b|\bciencia\b")
_RE_INTIMA_DEPOIS = _re(
    r"(?P<vao>[^;]{0,220}?)\b(?:sera|serao|foi|foram|fica|ficam|dev(?:e|em|era|erao)\s+ser)\s+(?:\w+\s+){0,2}?(?:intimad|cientificad|notificad)"
)
# a oração que afirma interrompe a cláusula ("intimado o executado de que há arrendatários no imóvel")
_RE_ROMPE_INTIMACAO = _re(
    r";|(?<!quem\s)(?<!que\s)\btem\b|\b(?:ha|existe\w*|possui|esta|estao|encontra-se|pesa\w*|recai\w*)\b|\bde\s+que\b|(?:,|\be)\s*(?:consta|constam|constando)\b"
)
# "fica o arrematante ciente do usufruto": a ciência é do próprio gravame
_RE_CIENTE_DO_GRAVAME = _re(r"\b(?:cientes?|ciencia|intimad[oa]s?)\s+(?:[oa]s?\s+(?!co-?propr|condomin|titular|proprietari|detentor)\w+\s+)?(?:d[aeo]s?|sobre|acerca\s+d[aeo]s?)\s+(?:\w+\s+){0,2}$")
_PESSOA_GENERICA = (
    r"(?:e|ou|[oa]s?|se|caso|quando|sera|serao|foi|foram|fica[m]?|ficar\w*|ficou|d[aeo]s?|n[oa]s?|em|que|com|ocupant\w*|credor\w*|terceir\w*|demais|eventua\w*|"
    r"porventura|acaso|bem|assim|inclusive|conforme|registrad\w*|averbad\w*|constant\w*|existent\w*|interessad\w*|locatari\w*|inquilin\w*|"
    r"co|coproprietari\w*|conjuge\w*|condomin\w*|senhori\w*|promit\w*|promiss\w*|compromiss\w*|fiduci\w*|hipotecari\w*|titular\w*|dev\w+|"
    r"acerca|sobre|para|por|pel[ao]s?|ja|nao|via|mediante|atraves|proprietari\w*|executad\w*|exequente\w*|uniao|estado|municipio|fazenda|"
    r"possuidor\w*|superfici\w*|enfiteut\w*|herdeir\w*|sucessor\w*|representant\w*|advogad\w*|parceir\w*|comodat\w*|arrend\w*|usufrut\w*|"
    r"nu|nua|meeir\w*|rura\w*|resident\w*|moradore\w*|garantidor\w*|fiador\w*|avalist\w*|outr[oa]s?|tod[oa]s?|art|nos|ate|ainda|tambem|uso|"
    r"habitacao|servidao|direito\w*|concession\w*|enfiteuse|foreir\w*)"
)
# "a usufrutuária Maria da Silva", "os usufrutuários (R.5)": a cláusula nomeia a pessoa ou o ato, e o direito existe
_RE_PESSOA_NOMEADA = _re(
    r"(?:\s+d[oa]\s+(?:imovel|bem|area|gleba))?(?:"
    r"[^.;,]{0,40}?(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\b(?!\s+de\s+[a-z])|\s*[,:(]?\s*(?:sr|sra)\b|"
    # "os usufrutuários, conforme R.3", "o arrendatário da área, que permanecerá até a colheita"
    r"[^.;,]{0,30},\s*(?:(?:conforme|segundo|nos\s+termos|constante|registrad|averbad|objeto)\w*[^.;]{0,60}?(?:(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\b(?!\s+de\s+[a-z])|\bcontrato\b)|"
    r"que\s+(?:permanec|resid|ocup|explor|cultiv|plant|mant|det[ec]m|mora|utiliz|tem\b|possu)\w*)|"
    rf"\s*(?P<virgula>[,:(]?)\s*(?!{_PESSOA_GENERICA}\b)[a-z]{{2,}}\s+(?:d[aeo]s?\s+)?(?!{_PESSOA_GENERICA}\b)[a-z]{{2,}})"
)

# "II - o usufrutuário", "titular de: usufruto, uso ou habitação": o item da lista de intimados, que a pontuação separou dela
_RE_ITEM_DE_PAPEIS = _re(
    r"(?:(?:[ivxl]+|\d{1,2}|[a-z])\s*[\-).]+\s*(?:e\s+)?(?:[oa]s?\s+)?|(?:e\s+)?[oa]s\s+|(?=(?:[oa]\s+)?titular))"
    r"(?=(?:[oa]\s+)?(?:titular|usufrutuari|arrendatari|comodatari|nu|eventua|co|demais))"
    rf"(?:{_PESSOA_GENERICA}(?:[\s,:/()\-]+|$))+$"
)

# arrendamento, parceria rural ou comodato
_RE_ARRENDAMENTO = _re(
    r"\b(?:sub)?arrendad[oa]s?\b|\barrendamentos?\b(?!\s+(?:mercantil|residencial))|\barrendatari[oa]s?\b|"
    r"\bparceria\s+(?:agricola|rural|pecuaria|agropecuaria)\b|\bcontratos?\s+de\s+parceria\b|\bcomodat(?:o|ari[oa])s?\b"
)
# arrendamento apenas como possibilidade de uso ("ideal para arrendamento")
_RE_ARRENDAMENTO_POTENCIAL = _re(
    r"\b(?:idea(?:l|is)|otim[oa]s?|excelentes?|potencial|possibilidade|apt[oa]s?|opcao|pode\s+ser|podendo\s+ser|vocacao|bom|bons|boas?)\s+"
    r"(?:(?:para|a|de|o|ser)\s+){0,2}$"
)
# com quem se contratou, por quanto: o arrendamento existe ("arrendamento com a usina", "pagando 40 toneladas por hectare")
_RE_ARRENDAMENTO_CONTRATADO = _re(
    r"\s+(?:(?:agricola|rural|de\s+(?:cana|soja|pasto|parte\s+da\s+area|terras?)|da\s+area)\s+)*(?:(?:com|para|a|pel[oa]|junto\s+a|em\s+favor\s+d[aeo])\s+(?:(?:[oa]|uma?)\s+)?(?:usina|cooperativa|empresa|"
    r"terceir|vizinho|produtor|agricultor|frigorific|haras|grupo|sr\b|companhia|agropecuaria|destilaria)|(?:rend|pag)(?:endo|ando|e\b|a\b)|(?:no\s+valor|a\s+razao)\s+de|r\$|\d)"
)
# o uso possível que rege o arrendamento: "possibilidade de arrendamento", "ideal para pecuária, lazer ou arrendamento"
# Entre a palavra que gaba ou oferece e o arrendamento só cabe o que continua a oferta ("vocação para", "gerar renda com",
# "busca de áreas para"). Palavra de fora da lista, vírgula ou artigo definido deixam o arrendamento afirmado
_OFERTA = (
    r"(?:perfil(?=\s+(?:para|de)\b)|serve[m]?(?=\s+(?:para|a|ao)\b)|demanda(?=\s+(?:por|de|para|n[oa]|d[oa])\b)|procura\w*|busca\w*(?!\s+e\s+apreensao)|interesse|interessad[oa]s?(?=\s+(?:em|n[oa])\b)|potencial|vocacao|aptidao|possibilidades?|alternativas?|permit(?:e|em|indo|ir|ira)|"
    r"pod(?:e|em|endo|era|erao)|viabili\w+|investidor\w*|opc(?:ao|oes)|oportunidades?|"
    r"(?:ideal|ideais|otim[oa]s?|excelentes?|bom|boa|boas|bons|perfeit[oa]s?|indicad[oa]s?|propici[oa]s?|adequad[oa]s?|apt[oa]s?)(?:\s+(?:areas?|terras?|opcao|opcoes|regiao|imovel|sitio|fazenda|solo|negocio))?(?=\s+(?:para|a)\b))"
)
_CONTINUA_A_OFERTA = (
    r"(?:de|d[oa]s?|para|em|por|a|ao|ser|seus?|suas?|n[oa]s?|e|ou|um|uma|via|mediante|atraves|que|quem|celebrar|firmar|fazer|novos?|futur[oa]s?|pecuaria|lazer|plantio|cultivo|moradia|agricultura|agropecuaria|turismo|"
    r"ecoturismo|locacao|venda|explorac(?:ao|oes)|explorar|uso|usar|utilizac(?:ao|oes)|utilizar|destinar|destinad[oa]|destinacao|objeto|investimentos?|investir|investidor(?:es)?|buscam?|gerar|geracao|ganhar|obter|ter|(?:renda|receita|ganho)s?(?:\s+com)?|"
    r"areas?|terras?|grande|forte|boa|boas|bom|regiao|local|mercado|soja|cana|cafe|pasto|pastagem|graos|gado|haras|criacao|animais|cavalos|hospedagem|integral|parcial|total|longo|curto|prazo|rural|agricola|negocios?|"
    r"implantar|implantac(?:ao|oes)|formar|formacao|construir|construcao|desenvolver|montar|loteamento|ambos)"
)
_RE_USO_POTENCIAL_DIRETO = _re(
    rf"\b{_OFERTA}(?:\s+{_CONTINUA_A_OFERTA}\b){{0,8}}?"
    # "potencial para pecuária, turismo rural ou arrendamento": a vírgula só cabe na enumeração que o "ou" fecha
    rf"(?:(?:\s+(?:de|para))?(?:\s+(?!com\b|ha\b|tem\b|possui\b|esta\b)[\w-]+){{1,4}}(?:,(?:\s+(?!com\b|ha\b|tem\b|possui\b|esta\b)[\w-]+){{1,3}}){{0,4}}\s+(?:ou|e/ou)(?:\s+(?:para|de|a))?)?"
    r"\s*(?<!\so)(?<!\bdo)(?<!\bao)(?<!\bno)(?<!\bos)(?<!\bdos)\s*$"
)
_RE_TERRA_DO_VIZINHO = _re(r"\b(?:vizinh|lindeir|confront|confinant|proxim|entorno|redondeza|(?:fazendas|sitios|propriedades|imoveis|produtores)\s+d[ao]\s+regiao)")
_TERRA = r"(?:terras?|areas?|imove(?:l|is)|propriedades?|sitios?|fazendas?|glebas?|lotes?|chacaras?|terrenos?)"
# o que a frase diz da terra do vizinho, da região ou do mercado, e não do imóvel
_RE_ARRENDAMENTO_ALHEIO = _re(
    rf"\b{_TERRA}\s+(?:(?:vizinh|lindeir|confrontant|confinant|proxim)\w*|(?:d[oa]|n[oa])\s+(?:entorno|regiao|redondezas?|vizinhanca))\s+(?:ao\s+imovel\s+)?"
    r"(?:(?!(?:aos?|as?|e|imovel|dest[ea]|sede)\b)[\w-]+\s+){0,3}$|"
    r"\b(?:vizinh|proxim|lindeir|confront)\w*\s+(?:\w+\s+){0,2}?(?:fazenda|sitio|bairro|estrada|terras?|areas?)\s+$"
)
_RE_REGIAO_DE_ARRENDAMENTO = _re(
    rf"\bregiao\s+(?:(?:com|onde|que|tem|tradicional|propicia|muito)\b(?:\s+(?:{_CONTINUA_A_OFERTA}|tem|se|faz|muit[oa]s?|bastante|grandes?|fortes?|procura|demanda|tradicao|tradicional|comum|frequente|habitual|pratica\w*|costume|predomin\w+)\b)*\s+|d[eo]\s+)(?:(?:comum|frequente|habitual|se\s+pratica|predomina)\s+o\s+)?$"
)
_RE_ARRENDAMENTO_ESTIMADO = _re(r"\s+(?:(?:rural|agricola|mensal|anual|de\s+(?:pasto|cana|soja|terras?))\s+)*(?:estimad|projetad|potencia(?:l|is)\b|possive(?:l|is)\b|pretendid)")
# prazo, ato ou vigência: o arrendamento existe, ainda que a frase gabe a terra ("ótimo arrendamento vigente até 2029")
_RE_ARRENDAMENTO_CONCRETO = _re(
    r"\bvigent\w*|\bvigencia\b|\bem\s+vigor\b|\bate\s+(?:[\w/]+\s+){0,4}?\d|\bregistrad|\baverbad|(?<![a-z0-9])(?:r|av)\.\s*\d|\batual(?:mente)?\b|"
    r"\bexistente\b|\bfirmad|\bem\s+curso\b|\bdesde\b|\b(?:mensal|anual)\s+(?:de|no\s+valor)\b"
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
    # "Dívidas de IPTU: responsabilidade do arrematante", "os débitos são responsabilidade do arrematante"
    rf"(?:[:(\-]\s*|\b(?:e|sao|sera|serao|fica|ficam|ficarao?)\s+)(?:(?:inteira|exclusiva|total|unica)\s+)?responsabilidade\s+(?:exclusiva\s+)?d[oa]\s+{_COMPRADOR}|"
    rf"\bresponsabilidade\b[^.;]{{0,80}}?\bsera\s+d[oa]\s+{_COMPRADOR}|:\s*(?:pel[oa]\s+|[oa]\s+)?{_COMPRADOR}\s*$|"
    # "os débitos de ITR são do arrematante", "os débitos de ITR, que serão do comprador"
    rf"\b(?:debitos?|dividas?)(?:\s+(?:d[aeo]s?|e|itr|iptu|condominio|tribut\w+|fisca(?:l|is)|anteriores|existentes|pendentes|vencid[oa]s|em\s+aberto|eventuais|do\s+imovel)\b){{0,8}}(?:\s*,\s*que)?\s+(?:sao|serao)\s+d[oa]\s+{_COMPRADOR}\b|"
    rf"(?P<sim>\b(?:e|mas)\s+sim\s+(?:d[oa]|pel[oa]|ao?)\s+{_COMPRADOR})|"
    rf"\b(?:cabe|cabera|caberao|cabendo|compete|competira)\s+ao?\s+{_COMPRADOR}(?!\s+(?:verificar|pesquisar|consultar|apurar|certificar|se\s+informar|informar))"
)
# o comprador como sujeito ("o arrematante arcará com os débitos")
_RE_COMPRADOR_ARCA = _re(
    rf"(?<!pelo\s)(?<!pela\s)\b{_COMPRADOR}(?:\(a\))?\s+(?:arcar\w+|respondera|respondem|assumir\w+|pagara|quitara|suportara|"
    r"(?:devera|ficara)\s+(?:arcar|quitar|pagar|assumir|suportar|responder|responsavel|(?:se\s+)?responsabilizar(?:-se)?)|(?:e|sera)\s+(?:o\s+)?responsavel|"
    r"(?P<hoje>assume|responde|paga|quita|suporta|(?:se\s+)?responsabiliza\w*(?:-se)?|responsavel))\b"
)
# no presente, o débito tem de ser o objeto do verbo ("paga os débitos", "responde por eventuais débitos") ou vir com o imóvel que
# o comprador assume; "o comprador paga o preço e os débitos são do vendedor" fala de outra oração
_RE_OBJETO_DIRETO = _re(
    r"\s+(?:(?:(?:integral|exclusiva|total|pessoal|direta)\w*|por|pel[oa]s?|com|a|o|as|os|tod[oa]s?|eventuais|quaisquer|qualquer|demais|outr[oa]s?|tambem|ainda|apenas|somente|so|pagamento|quitacao|d[oa]s?|de|valor|"
    r"(?:imovel|bem)\s+(?:\w+\s+){0,3}?com)\s+)*$")
_RE_SOMADO_AO_OBJETO = _re(r"(?:,|\be)\s*(?:(?:com|por|pel[oa]s?|os|as|eventuais|tod[oa]s|demais|tambem|ainda|mais)\s+)*$")
_RE_OUTRA_ORACAO = _re(
    r"\b(?:vendedor|banco|leiloeiro|comitente|exequente|credor|executad|devedor|juizo|proprietari|recebe|quita|obtem|tem\b|leva|fica|entrega|sub[\s-]?rog|apos|depois|mediante)\w*")
_RE_DEBITO_DE_OUTRO_DEPOIS = _re(
    r"[^,;]{0,50}?\b(?:sao|serao|estao|foram|ficam|ficarao|cabe\w*|corre\w*|sub[\s-]?rog\w*|(?:d[oa]s?|pel[oa]s?|a[oa]?)\s+(?:vendedor|banco|executad|comitente|devedor|juizo|leiloeiro|proprietari)\w*)\b")
_RE_DEBITO_JA_PAGO = _re(r"(?:(?!\b(?:nao|sem|a\s+serem?|por)\b)[^,;]){0,60}?\b(?:quitad|baixad|liquidad|zerad|regularizad|cancelad|pag[oa]s\b|em\s+dia\b)")

# o débito como sujeito da passiva ("serão assumidos pelo arrematante", "a ser pago pelo comprador")
_RE_PAGO_PELO_COMPRADOR = _re(
    r"\b(?:assumid|pag|quitad|suportad|arcad|custead|honrad|satisfeit|liquidad|absorvid|adimplid|regularizad|herdad)[oa]s?\s+(?:(?:integral|exclusiva|direta)mente\s+)?"
    rf"pel[oa](?:\(a\))?\s+(?:(?:futur[oa]|nov[oa])\s+)?{_COMPRADOR}"
)
_RE_SUB_ROGA = _re(r"\bsub[\s-]?rog")
# "cabendo ao arrematante quitá-los": o pronome é o débito da oração anterior
_RE_ARCA_COM_ELES = _re(r"\s+(?:quita|paga|assumi|suporta|regulariza|honra)-l[oa]s?\b")
_RE_DEBITO_EM_SEGUIDA = _re(rf"(?:\s*,?\s*(?:tod[oa]s|eventuais|[oa]s?|quaisquer|tais)\b)*\s+(?:{_RE_DEBITO.pattern})")
# entre o débito e o verbo, o que mostra que o pago pelo comprador é outra coisa ("sub-rogam-se no preço pago pelo arrematante")
_RE_PAGO_E_OUTRA_COISA_NO_PRECO = _re(r"\bsub[\s-]?rog|\b(?:preco|produto|valor|lance|montante|quantia)\b")
_RE_PAGO_E_OUTRA_COISA = _re(
    rf"{_RE_PAGO_E_OUTRA_COISA_NO_PRECO.pattern}|"
    r"(?:,|;|\be|\bsendo)\s+(?:sendo\s+)?(?:(?:a|o|as|os)\s+)(?:comiss|itbi|custas|emolument|registro|escritura|imposto\s+de\s+transm|saldo|sinal|caucao|ata)"
)
# o que o comprador pagar e lhe será devolvido não fica com ele
_RE_PAGO_E_DEVOLVIDO = _re(r"(?:(?!\b(?:sem|nao|nem|nenhum\w*|vedad\w*|renuncia\w*)\b)[^.;]){0,60}?\b(?:reembols|ressarc|abatid|deduzid|descontad|compensad|restitu)")
# divisão de uma frase em orações que tratam de assuntos diferentes
_RE_ORACAO = _re(
    r",\s*(?=(?:ficando|cabendo|correndo|sendo\s+que|devendo|enquanto|ja|mas|porem)\b)|"
    # "não há débitos de IPTU, e os débitos de ITR correm por conta do arrematante"
    r",\s*e\s+(?=(?:os|as|eventuais)\s+(?:debitos|dividas|tributos)\b)|"
    r"\s+(?:enquanto|mas|porem)\s+|\s+e\s+(?=(?:o|a)\s+(?:arrematante|comprador|adquirente)\b)"
)
# pronome que retoma o débito citado na oração anterior
_RE_RETOMADA = _re(r"\b(?:estes?|estas|esses?|essas|os\s+mesmos|as\s+mesmas|tais|referidos?|ambos)\b")
# o que se nega a quem já ficou com a dívida
_RECLAMACAO = r"(?:direito|reembols|ressarc|indeniz|reclam|abat|descont|compens|restitu|devoluc|regress|questiona|alega|pleite|alternativa|opc|recurs|exig|invoca|discut)"
# "nada devendo o banco ao arrematante": o que se nega é do banco
_SEM_OUTRA_PARTE = rf"(?:(?!\b{_COMPRADOR}|\b(?:banco|vendedor|leiloeir|comitente|exequente|credor|executad|juizo|proprietari))[^.;,])"
# negação específica de débitos
_RE_DEBITO_NEGADO = _re(
    r"\bnao\s+(?:sera\w*|e|sao|ficara\w*|estara\w*|correra\w*|cabera\w*|respondera\w*|arcara\w*|recaira\w*)\b|"
    # em "não há benfeitorias e os débitos correm por conta do arrematante", a negação é de outra coisa
    r"\bnao\s+(?:ha|havera\w*|existe\w*)\b(?!\s+(?:outr[oa]s\s+)?(?:penhoras?|hipotecas?|gravames?|benfeitorias?|construc\w+|ocupantes?|acoes|recursos?)\b[^.;]{0,40},\s*(?:os\s+|as\s+|eventuais\s+)?"
    r"(?:debito|divida|tribut|iptu|itr))(?!(?:(?!\b(?:debito|divida|tribut|responsab))[^.;]){0,60}?,?\s+e\s+(?:os|as|eventuais|tod[oa]s|quaisquer)\b)|"
    r"(?<!banco\s)(?<!vendedor\s)(?<!leiloeiro\s)(?<!comitente\s)(?<!exequente\s)\bnenhum\w*|\bsem\s+(?:quaisquer\s+)?(?:debitos?|dividas?)\b|\blivres?(?:\s+e\s+desembaracad\w+)?\s+de\b(?!\s+(?:quaisquer\s+|qualquer\s+)?(?:pessoas?|coisas?|ocupa\w+|morador\w+|benfeit\w+|onus|gravames?|penhoras?|hipotecas?)\b(?!\s*(?:,|/|\be\b|\bou\b|\bnem\b)\s*(?:de\s+|quaisquer\s+|outr\w+\s+)*(?:debito|divida|tribut)))|(?<!banco\s)(?<!vendedor\s)(?<!leiloeiro\s)(?<!comitente\s)(?<!exequente\s)\bisent\w+(?!\s+d[aeo]s?\s+(?:comiss|custas|itbi|taxa)|\s+(?:[oa]s?\s+)?(?:banco|vendedor|leiloeir|comitente|exequente|credor|juizo|proprietari))|\binexist\w+|"
    # "não sendo de responsabilidade do arrematante", "não restando dívidas a cargo dele", "nada cabendo ao arrematante"
    # quem fica sem a dívida tem de ser o comprador: "não sendo de responsabilidade do banco" a deixa com ele
    rf"\bnao\s+(?:sendo|ficando|correndo|estando)\b[^.;,]{{0,60}}?\b(?:responsab\w*|conta|cargo|expensas|encargo)\s+(?:\w+\s+)?d[oa]\s+(?:futur[oa]\s+)?{_COMPRADOR}|"
    # a negação é da dívida: "não cabendo ao arrematante reembolso" e "não devendo pleitear abatimento" a deixam com ele
    rf"\b(?:nao|nada)\s+(?:restando|cabendo|recaindo|havendo|remanescendo|sobrando|cabe|cabera|restara|deve|devera|devendo)\b"
    rf"(?!(?:(?!\b{_COMPRADOR})[^.;,]){{0,60}}?\b{_COMPRADOR}\b[^.;]{{0,30}}?\b{_RECLAMACAO}|(?:(?!\b{_COMPRADOR})[^.;,]){{0,60}}?\b{_RECLAMACAO}){_SEM_OUTRA_PARTE}{{0,60}}?\b{_COMPRADOR}|"
    rf"\bsem\s+(?:qualquer\s+)?(?:responsabilidade|encargo|onus)\s+(?:(?!banco|vendedor|leiloeir|comitente|exequente)\w+\s+){{0,2}}?{_COMPRADOR}"
)
# a negação que só diz que a dívida não sai do preço da venda, e por isso fica com quem compra
_RE_NAO_SAI_DO_PRECO = _re(
    r"\bnao\s+(?:(?:se|ha|havera|havendo|sera|serao|sendo|ocorre\w*|estao|sao)\s+){0,2}(?:sub[\s-]?rog\w*(?:-se)?|(?:pag|quitad|satisfeit|abatid|descontad)[oa]s?)\b"
    r"(?:\s+(?:n[oa]|com|d[oa]|sobre|pel[oa])\s+(?:o\s+)?(?:preco|produto|valor)\w*(?:\s+d[ae]\s+(?:venda|arrematacao|alienacao))?)?"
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
    r"(?<!reclamacao\s)(?<!cobranca\s)(?<!discussao\s)\bposterior\w*|\bfutur[oa]s\b|\bvincend\w+|\bvenham\s+a\s+(?:vencer|incidir)"
)
# "o ITR a vencer": só é futuro o débito que o texto qualifica assim por inteiro; "parcelas a vencer", "inclusive os a vencer" e
# "presentes e a vencer" trazem junto a dívida que já existe
_RE_DEBITO_A_VENCER = _re(rf"(?:{_RE_DEBITO.pattern})(?:\s+(?:d[aeo]s?|e|itr|iptu|condominio|tributos?|impostos?|municipais|estaduais|federais|fiscais|tributarios|ainda|que\s+estao)\b)*\s+a\s+(?:se\s+)?vencer(?:em)?\b")
_RE_NAO_SO_A_VENCER = _re(r"\binclusive\b|\bparcel|\btod[oa]s\b|\bpresentes\b|\batuais\b|\b(?:e|ou|como|quanto)\s+(?:os\s+|as\s+)?a\s+(?:se\s+)?vencer|\bacord|\bfinanciad|\bconfess")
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
    r"\bsupressao\s+(?:irregular|ilegal|clandestina|nao\s+autorizada)\s+d[aeo]\s+(?:vegetacao|mata|arvores)\b|"
    r"\bpassivos?\s+ambienta(?:l|is)\b|\brecuperacao\s+d[ea]s?\s+areas?\s+degradadas?\b|\bdesmatamento\b|"
    r"\btermo\s+de\s+ajustamento\s+de\s+conduta\b"
)
# órgão ambiental, que só conta junto de autuação, multa ou embargo
_RE_ORGAO_AMBIENTAL = _re(r"\b(?:ibama|cetesb)\b")
# ato de fiscalização
_RE_AUTUACAO = _re(r"\b(?:autuac\w+|autuad[oa]s?|autos?\s+de\s+infracao|multas?|embargos?|embargad[oa]s?|infrac\w+)\b")
# desmatamento citado como algo a evitar
_RE_AMBIENTAL_PREVENCAO = _re(r"\b(?:proibid\w+|vedad\w+|contra|combate|prevencao|evitar|protecao)\b[^,]{0,25}$")
# "não houve supressão irregular", "a vistoria não identificou indícios de desmatamento"; em "não foi identificado o autor do
# desmatamento" a negação é de outra coisa
_RE_AMBIENTAL_NEGADO = _re(
    r"\bnao\s+(?:se\s+|foi\s+|foram\s+)?(?:houve|ocorre\w*|identific\w+|constat\w+|verific\w+|encontr\w+|observ\w+|detect\w+|apur\w+|localiz\w+|registr\w+)"
    r"(?:\s+(?:[oa]s?|se|qualquer|quaisquer|nenhum\w*|indicios?|sinais|vestigios?|ocorrencia|existencia|focos?|areas?|de|no\s+(?:imovel|local)|na\s+(?:area|vistoria|gleba|propriedade)))*\s*$"
)
_RE_RECUPERACAO_NAO_FEITA = _re(
    r"\bnao\s+(?:se\s+|foi\s+|foram\s+|houve\s+|ha\s+)?(?:constat|verific|realiz|conclu|execut|promov|inici|comprov|efetu|efetiv|provid|cumpr)\w+\s+(?:a\s+|as\s+)?(?P<recuperacao>recuperacao\s+d[ea]s?\s+areas?\s+degradadas?)\b")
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
    r"\bapelac(?:ao|oes)\b[^.;]{0,60}?\bpendentes?\b|\b(?:recursos?|agravos?|apelac(?:ao|oes)|embargos)\b[^.;,]{0,60}?\bnao\s+(?:foi\s+|foram\s+)?julgad[oa]s?\b|"
    r"\baguarda\w*\s+(?:o\s+)?julgamento\s+d[eo]\s+(?:recursos?|agravos?|apelac(?:ao|oes)|embargos)\b|"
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
_RE_PALAVRA_INDISP = _re(r"\bindisponibilidades?\b")
# a mesma restrição dita pelo adjetivo ("o imóvel encontra-se indisponível", "bens do executado declarados
# indisponíveis"). O substantivo é o imóvel ou os bens, no mesmo número do adjetivo: "site indisponível", "fotos do
# imóvel indisponíveis" e "matrícula indisponível para consulta" não entram
_LIGA_AO_ADJETIVO = (
    r"(?:\s+(?:esta|estao|encontra[m]?-se|se\s+encontra[m]?|encontra[m]?|acha[m]?-se|foi|foram|torna[m]?-se|torn(?:ou|aram)-se|fic(?:a|am|ou|aram)|"
    r"permanece[m]?|continua[m]?|e|sao|ja|ainda|ora|judicialmente|totalmente|tornad[oa]s?|declarad[oa]s?|decretad[oa]s?|gravad[oa]s?|considerad[oa]s?|"
    r"averbad[oa]s?|como)){0,5}\s+"
)
_DONO_DOS_BENS = r"(?:\s+d[aeo]s?(?:\s+(?!(?:bens|imovel|imoveis)\b)[\w-]+){1,7}?)?"
_BENS = r"(?:bens(?:\s+(?:imoveis|e\s+direitos))?|imoveis|matriculas\s+gravadas|direitos)"
PADRAO_INDISPONIVEL = (
    rf"(?:^|[:;,]\s*|-\s+)indisponive(?:l|is)\s+[oa]s?\s+(?:{_BEM}|{_BENS}|patrimonio)\b|"
    rf"(?<!\bdo\s)(?<!\bda\s)(?<!\bao\s)(?<!\bno\s)(?<!\bna\s)\b(?:{_BEM}|area|lote|patrimonio)(?:\s+(?:rural|(?:objeto\s+)?d(?:[ao]|est[ae])\s+(?:leilao|matricula)|acima|supra))?"
    rf"{_LIGA_AO_ADJETIVO}indisponivel\b|"
    rf"\bpatrimonio{_DONO_DOS_BENS}{_LIGA_AO_ADJETIVO}indisponivel\b|"
    rf"\b{_BENS}{_DONO_DOS_BENS}{_LIGA_AO_ADJETIVO}indisponiveis\b|"
    rf"\b(?:tornad|declarad|decretad|gravad)[oa]s?\s+(?:como\s+)?indisponive(?:l|is)\s+(?:[oa]s?\s+)?(?:(?:referid|mesm|present)\w+\s+)?(?:{_BEM}|{_BENS}|area|patrimonio)\b|"
    rf"\b(?:torn|declar|decret)(?:ou|aram|ando)\s+(?:como\s+)?indisponive(?:l|is)\s+(?:[oa]s?\s+)?(?:{_BEM}|{_BENS}|area|patrimonio)\b"
)
_RE_INDISPONIVEL = _re(PADRAO_INDISPONIVEL)
# o bem que não se pode visitar, financiar ou consultar agora não está constrito
_RE_INDISPONIVEL_NO_MOMENTO = _re(
    r"\s*(?:,\s*)?(?:para\b|a\s+visita|no\s+(?:momento|site|portal|sistema|app)|na\s+(?:plataforma|pagina)|temporari|momentane|ate\s+(?:segunda|nova|novo|o\s+dia)|"
    r"em\s+noss[oa]|(?:aos?|as|n[oa]s?|durante|em)\s+(?:\w+\s+)?(?:segundas?|tercas?|quartas?|quintas?|sextas?|sabados?|domingos?|feriados?|fina(?:l|is)|fim|fins|periodo|noite|dias?)\b|por\s+(?:chuva|obra|manutenc|reforma))"
)
# "bens indisponíveis não podem ser arrematados": a regra, e não os bens de alguém
_RE_BENS_EM_GERAL = _re(r"(?:bens(?:\s+(?:imoveis|e\s+direitos))?|imoveis|direitos)\s+indisponiveis\s+(?:nao\s+)?(?:podem|poderao|serao|devem|sao)\b(?![^.;]{0,90}?(?:\bexecutad|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d))")
# o que mostra que a indisponibilidade é a decretada por um juízo ou averbada na matrícula
_RE_INDISP_DECRETADA = _re(
    r"(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\b(?!\s+de\s+[a-z])|\b(?:averba|registrad|decret|anotad|determin|prenotad|judicia|juizo|vara|cnib|execuc|executad|autos|"
    r"tribunal|justica|constri|bloque|penhor|arrest)|\bordem\b|\bprocesso\b|\d{7}-\d{2}"
)
# a de outra natureza: o que fica indisponível é o site, o documento, o financiamento, o horário
_OUTRA_COISA = (
    r"(?:sistema|site|internet|conexao|energia|agua|plataforma|portal|sinal|acesso|informac|visita|agendamento|agenda|fotos?|imagens|videos?|servico|rede|pagina|"
    r"datas?|edital|documento|copias?|certid|laudo|financiamento|credito|fundos|saldo|vagas?|transporte|onibus|horario|leiloeir|cartorio|atendimento|"
    r"telefon|dados|material|corretor|funcionari|equipe|estacionamento|chaves?|mao|insumo|maquin|consorcio|fgts)"
)
_RE_INDISP_DE_OUTRA_COISA = _re(
    r"indisponibilidades?\s+(?:(?:tecnica|eventual|total|parcial)\s+)?(?:(?:temporaria|momentanea)\s+)?(?:(?:d[eoa]s?|n[oa]s?|para(?:\s+[oa])?)\s+)?"
    rf"{_OUTRA_COISA}|"
    r"indisponibilidades?\s+(?:tecnica|temporaria|momentanea|no\s+momento)\b|"
    r"indisponibilidades?\s+(?:hidric|eletric|energetic)\w*|"
    r"indisponibilidades?\s+d[aeo]\s+(?:area\s+de\s+(?:lazer|servico|convivencia)|piscina|quadra|salao)\b|"
    # "em razão da indisponibilidade do proprietário, as visitas são às segundas": a agenda, e não os bens dele
    r"indisponibilidades?\s+d[oa]\s+(?:proprietari|morador|caseir|vendedor|responsavel)\w*\s*,?\s*(?:as?|para|nao\s+ha)?\s*(?:visita|agendament)|"
    r"indisponibilidades?\s+(?:d(?:e|os)\s+bens\s+)?(?:(?:em\s+nome\s+)?d[oa]|contra\s+[oa])\s+(?:arrematante|licitante|comprador|interessado)\b|"
    r"indisponibilidades?[^.;,]{0,30}?\b(?:para|a)\s+visita"
)
# "Fotos: indisponibilidade", "site com indisponibilidade": o dono está antes
_RE_OUTRA_COISA_ANTES = _re(rf"\b(?!certid|documento|copia|dados|material|informac|edital|laudo|cartorio){_OUTRA_COISA}\w*\s*(?::|(?:com|em|sofr\w+|apresent\w+|por)\s)\s*(?:a\s+)?$")
# o complemento de quem tem bens indisponíveis ("dos direitos do executado", "da fração ideal", "do patrimônio")
_RE_COMPLEMENTO = _re(
    r"indisponibilidades?\s+(?:(?:judicial|judiciais|geral|generica|total|cnib)\s+)*(?:d[eoa]s?|sobre|n[oa]s?)\s+(?:(?:[oa]s?|tod[oa]s?|seus?|suas?|referid\w+|mesm\w+|"
    r"presente|citad\w+|descrit\w+|penhorad\w+|eventuais)\s+){0,3}(?P<nome>[a-z]\w*)"
)
_RE_BENS_E_DIREITOS = _re(
    rf"(?:{_BEM}|bens|area|lotes?|matriculas?|direitos?|patrimonio|frac|partes?|metade|meacao|quota|cota|executad|devedor|proprietari|requerid|re[u]?s?|soci|"
    r"titular|conjuge|espolio|empresa|ativos|nua|propriedade|posse|\d)\w*"
)
_RE_INDISP_DESCARTAR_ANTES = _re(
    r"\b(?:central\s+(?:nacional\s+)?(?:de\s+)?|negativ[oa]s?\s+(?:de|para|quanto\s+a|em\s+relacao\s+a|sobre)\s+(?:(?:\w+,?\s+){0,4}?(?:e|ou|de)\s+)?(?:as?\s+)?|"
    r"(?:consultar|verificar|pesquisar|apurar)\b[^,.;]{0,40})$"
)
_RE_INDISP_EXTINTA = _re(
    r"(?:(?!\b(?:sera|serao|ser|dever\w*|ate|nao|penhoras?|hipotecas?)\b)(?:[^.;,]|(?<=\bav)\.|\.(?=\d))){0,60}?"
    r"(?:,\s*(?:mas|porem|contudo)?,?\s*(?:ja|posteriormente|depois|ora)\s+(?:foi\s+|foram\s+)?)?"
    r"\b(?P<feito>(?:cancelad|levantad|revogad|baixad|extint)[oa]s?)\b(?!\s+[oa]s?\s+(?!indisp)[a-z]{3})"
)
# antes da palavra, o ato que a desfaz: "cancelada a indisponibilidade da Av.7", "a Av.8 cancelou a indisponibilidade",
# "Av.9 - cancelamento da indisponibilidade"
_RE_INDISP_DESFEITA_ANTES = _re(
    r"\b(?:(?P<feito>(?:cancelad|baixad|revogad|levantad|extint|liberad|desconstituid)[oa]s?|cancel(?:ou|aram)|baix(?:ou|aram)|revog(?:ou|aram)|levant(?:ou|aram)|liber(?:ou|aram))|"
    r"(?P<nome>cancelamento|baixa|levantamento|revogacao|liberacao|extincao|desconstituicao))\s+"
    r"(?:(?:d?[aeo]s?|referidas?|averbac(?:ao|oes)|registros?|ordens?|ordem|penhoras?|hipotecas?|arrestos?|onus|gravames?|e|de)\s+|,\s*)*$"
)
# o substantivo só diz que já se desfez quando abre a oração, é o título do ato ou vem regido por quem o dá por feito
_RE_DESFAZIMENTO_FEITO = _re(
    r"(?:^|[:;(,|]|\s-|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}(?:/[\d.]+)?|\b(?:houve|ocorreu|deu-se|com|apos|averbad[oa]|registrad[oa]|averbac(?:ao|oes)\s+d[aeo]|"
    r"registro\s+d[aeo]|feit[oa]|efetivad[oa]|realizad[oa]|comprovad[oa]|averba-se|procede-se\s+ao?|em\s+razao\s+d[oa]|diante\s+d[oa]|ante))\s*(?:[oa]s?\s+)?$"
)
# o que ainda vai ser feito, ou cabe a alguém fazer, não desfez nada
_RE_DESFAZIMENTO_POR_FAZER = _re(
    r"\b(?:sera|serao|dever\w*|pendent\w*|aguard\w*|depend\w*|condicion\w*|a\s+cargo|por\s+conta|arrematante|comprador|adquirente|ainda|requer\w*|solicit\w*|"
    r"nao|cabe|cabera|incumb\w*|providenci\w*|promov\w*|pedidos?|indefer\w*|neg(?:ou|ad[oa])|em\s+(?:andamento|curso|tramite))\b"
)
_RE_INDISP_QUE_FICA = _re(
    r"\b(?:permanec|remanesc|subsist|manten|mantid|mantev|continua)\w*\s+(?:\w+\s+){0,3}?(?:[oa]s?\s+d[ao]s?\s+(?:av|r)\b|[oa]s?\s+(?:averbad|registrad|outra)|em\s+vigor|vigente)"
)
# "não consta o cancelamento da indisponibilidade": a negação é do cancelamento
_RE_DESFAZIMENTO_NEGADO = _re(
    r"\b(?:nao|sem|falta|pendente|aguard\w+|ausencia|inexist\w+|nenhum\w*)\b[^.;,]{0,50}?\b(?:cancelamento|baixa|levantamento|revogacao|liberacao|extincao)\s+"
    r"(?:(?:d?[aeo]s?|averbacao|registro|penhoras?|e)\s+)*$|"
    # "ainda não foi cancelada a indisponibilidade da Av.7"
    r"\bnao\s+(?:(?:foi|foram|esta|estao|houve|ha|se\s+encontra|ainda)\s+){1,3}(?:cancelad|baixad|levantad|revogad|liberad)[oa]s?\s+(?:(?:[oa]s?|penhoras?|e)\s+)*$"
)
# "serão canceladas as penhoras e indisponibilidades averbadas na matrícula": cláusula de limpeza, sem dizer de que ato
_RE_LIMPEZA_ANTES = _re(r"\b(?:sera|serao)\s+(?:\w+\s+){0,2}?(?:cancelad|baixad|levantad)[oa]s\s+(?:(?:[oa]s|tod[oa]s|eventuais|demais|penhoras|arrestos|hipotecas|onus|gravames|e)\s+|,\s*)*$")
_RE_ATO_OU_PROCESSO = _re(r"(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\b|\d{7}-\d{2}")
# Cláusula de praxe do edital: manda cancelar o que houver na matrícula e não diz que há indisponibilidade.
# "o juízo determinará a baixa de penhoras, arrestos, hipotecas e indisponibilidades que recaiam sobre o bem"
_RE_LIMPEZA_DE_PRAXE = _re(
    r"\b(?:(?:cancelad|baixad|levantad)[oa]s|(?:cancelamento|baixa|levantamento)(?:\s*/\s*(?:cancelamento|baixa|levantamento))?)\s+"
    r"(?:(?:d?[aeo]s?|de|tod[oa]s|eventuais|demais|quaisquer|outr[oa]s|penhoras|arrestos|sequestros|hipotecas|onus|gravames|constricoes|restricoes|e|ou)"
    r"(?:\s*,\s*|\s+))*$")
# "as penhoras, hipotecas e indisponibilidades serão canceladas com a expedição da carta"
_RE_LISTA_DE_GRAVAMES_ANTES = _re(
    r"\b(?:penhoras|arrestos|sequestros|hipotecas|onus|gravames|constricoes|restricoes)(?:\s*,\s*|\s+)"
    r"(?:(?:d?[aeo]s?|de|tod[oa]s|eventuais|demais|quaisquer|outr[oa]s|penhoras|arrestos|sequestros|hipotecas|onus|gravames|constricoes|restricoes|e|ou)(?:\s*,\s*|\s+))*$")
_RE_LIMPEZA_FUTURA_DEPOIS = _re(
    r"(?:\s+(?:que\s+)?(?:(?:eventualmente|porventura)\s+)?(?:recai\w*|exist\w*|incid\w*|grav\w*|pes\w*|houver)(?:\s+sobre\s+(?:\S+\s+){1,3}?)?)?"
    r"\s*,?\s*(?:sera|serao|deverao\s+ser|hao\s+de\s+ser)\s+(?:\w+\s+){0,2}?(?:cancelad|baixad|levantad)[oa]s\b")
_RE_GRAVAMES_NO_PLURAL = _re(r"\b(?:penhoras|arrestos|sequestros|hipotecas|onus|gravames|constricoes|restricoes)\b")
# o que prende a lista a um gravame certo: o ato, o processo, o registro feito, a contagem
_RE_GRAVAME_CERTO_DEPOIS = _re(
    r"\s+(?:ja\s+)?(?:averbad|registrad|inscrit|anotad|decretad|lancad|constantes?\s+d[ao]\s+(?:matricula|certidao)|"
    r"(?:que\s+)?const(?:a|am)\s+d[ao]\s+(?:matricula|certidao)|acima|abaixo|supra|retro|mencionad|referid|citad|descrit)")
_RE_GRAVAME_CONTADO_ANTES = _re(r"\b(?:\d+|duas|tres|quatro|cinco|seis|varias|diversas|ambas)\s+$")
_RE_PARTICIPACAO_VEDADA = _re(
    r"\b(?:nao\s+(?:podera\w*|sera\w*\s+(?:admitid|aceit)\w*)|impedid\w+|vedad\w+|proibid\w+)\b[^.;]{0,80}?\b(?:particip|arremat|ofert|habilit|lance)\w*|"
    r"\b(?:particip|arremat|ofert|habilit)\w*[^.;]{0,80}?\b(?:nao\s+podera\w*|vedad\w+|proibid\w+)\b"
)

# proteções comuns a indisponibilidade e ações
# nova afirmação que encerra a negação anterior ("sem benfeitorias e consta indisponibilidade")
_RE_NOVA_AFIRMACAO = _re(r"(?:,|\be)\s*(?:consta\w*|existe\w*|ha|pesa\w*|recai\w*|com|possui\w*|tem)\b")
# "não registra o cancelamento da penhora" nega o cancelamento, e não a penhora
# O que se nega tem de ser o próprio gravame: entre a negação e a menção só cabem artigo, qualificação e outros gravames da mesma
# lista. Em "o executado não apresentou defesa, e foi decretada a indisponibilidade" a negação é de outra coisa
_RE_NADA_CONSTA = _re(
    r"\b(?:nada\s+consta\w*|nao\s+(?:se\s+|foi\s+|foram\s+)?(?:pesa\w*|encontr\w+|localiz\w+|identific\w+|constat\w+|apur\w+|apresent\w+|registr\w+|ostent\w+|acus\w+|revel\w+|detect\w+|contem|traz|trouxe|"
    r"exib\w+|verific\w+|observ\w+|mencion\w+|indic\w+|apont\w+|informa\w*|cita\w*))"
    r"(?:\s*[,/(]|\s+(?:d?[aeo]s?|n[oa]s?|ou|nem|em|nenhum\w*|qualquer|quaisquer|outr[oa]s?|novas?|novos?|tipos?|existencia|presenca|quanto|inclusive|incluindo|tampouco|aos?|sobre|relac\w+|relativ\w+|referente|contra|nome|imovel|bem|bens|"
    r"matricula|registros?|averbac(?:ao|oes)|averbad[oa]s?|registrad[oa]s?|anotac(?:ao|oes)|ordem|ordens|onus|gravames?|restric(?:ao|oes)|constric(?:ao|oes)|judicia(?:l|is)|penhoras?|hipotecas?|arrestos?|"
    r"sequestros?|usufruto|servid(?:ao|oes)|alienac(?:ao|oes)|fiduciarias?|indisponibilidades?|acoes|debitos?|dividas?|executad[oa]|proprietari[oa]|ate|presente|data|momento|cnib|pesquisa|consulta)\b)*\s*$"
)
_RE_ATO_LOGO_DEPOIS = _re(r"\s*(?:\w+\s+){0,3}?[(]?(?:n[oa]\s+)?(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\b")


def nada_consta(frase: str, pos: int, fim: int) -> bool:
    """A frase diz que o gravame em ``[pos, fim)`` não foi encontrado? O que vem depois da vírgula com ato próprio ("não
    apresenta hipoteca, indisponibilidade na Av.7") não entra na negação."""
    antes = frase[max(0, pos - 180):pos]
    m = _RE_NADA_CONSTA.search(antes)
    return bool(m) and not ("," in m.group(0) and _RE_ATO_LOGO_DEPOIS.match(frase, fim))
# negação depois da menção ("indisponibilidade de bens: nada consta")
_RE_NEGADO_DEPOIS = _re(
    r"(?:\s+(?:de\s+bens|sobre\s+o\s+(?:imovel|bem)|d[oa]\s+(?:imovel|bem)|na\s+matricula|averbad[oa]s?|registrad[oa]s?)){0,2}\s*(?:[:\-]\s*(?:resposta\s*:\s*)?"
    + _RESPONDE_QUE_NAO_HA + r"|[^.;,]{0,30}?\b(?:nao\s+(?:consta\w*|ha\b|existe\w*)(?!\s+(?:\w+\s+){0,3}?(?:cancel|baix|levant|revog|extin|liber|renunc|quita))|inexistentes?)\b)"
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
# a hipoteca dita pelo adjetivo ("cédula rural pignoratícia e hipotecária", "garantia hipotecária"): a cédula só
# pignoratícia é penhor, e não gravame do imóvel
_HIPOTECA_ADJETIVA = (r"(?:(?:cedulas?|notas?)\s+(?:de\s+)?(?:[a-z/]+\s+(?:e\s+|e/ou\s+)?){0,7}?|(?:garantias?|onus|gravames?)\s+(?:real\s+)?)"
                      r"hipotecari[oa]s?\b")
_RE_GRAVAME_DE_TERCEIRO = _re(
    r"\b(?:consta\w*|ha|existe\w*|possui|registrad[oa]s?|averbad[oa]s?|com)\s+"
    r"(?:(?:uma|duas|a|as|na\s+matricula|o\s+registro\s+de|registro\s+de|averbacao\s+de)\s+)*hipotecas?\b|"
    r"\bhipotecas?\s+(?:registrad\w|averbad\w|em\s+favor|a\s+favor|constituid\w|cedular|de\s+(?:primeiro|segundo|1|2))|"
    r"\bimovel\s+(?:(?:esta|encontra-se|se\s+encontra)\s+)?hipotecado\b|"
    r"\b(?:consta\w*|ha|existe\w*)\s+(?:outros|diversos|varios)\s+credores\b|"
    rf"\b(?:consta\w*|ha|existe\w*)\s+(?:(?:uma|a|o|registro\s+de)\s+)?{_HIPOTECA_ADJETIVA}|"
    rf"\b{_HIPOTECA_ADJETIVA}[^.;]{{0,30}}?\b(?:registrad\w|averbad\w|em\s+favor|a\s+favor|(?:r|av)\s*[.\-]\s*\d)"
)
# a garantia do lance parcelado não é gravame que já exista
# "pagamento parcelado, com hipoteca do próprio bem": a garantia de quem compra (CPC, art. 895), e não gravame existente
_RE_PARCELADO_COM = _re(r"\b(?:parcel\w+|prestac\w+|saldo\b)[^.;]{0,80}?\b(?:com|por|mediante|garanti\w+\s+por)\s+(?:a\s+)?$")
_RE_HIPOTECA_DO_BEM_COMPRADO = _re(
    r"hipoteca\s+(?:judicial\s+)?(?:d[oe]|sobre\s+o)\s+(?:proprio\s+)?(?:bem|imovel)\b"
    r"(?![^.;]{0,80}?(?:\bem\s+favor\b|\bregistrad|\baverbad|\bexistente|\banterior|\bbanco\b|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d))"
)
_RE_GARANTIA_DO_PARCELAMENTO = _re(r"\b(?:parcel\w+|prestac\w+|saldo|arrematante|lance)\b")
# depois do gravame, o que o dá por extinto; o ponto de "R.5" não encerra a oração
_RE_GRAVAME_EXTINTO = _re(
    r"(?P<vao>(?:[^.;]|\.(?=\s?\d)){0,90}?)\b(?P<extinto>(?:cancelad|baixad|extint|quitad|levantad|liberad|resgatad)[oa]s?)\b")
# antes dele: "cancelada a hipoteca", "a Av.9 cancelou a hipoteca", "cancelamento da hipoteca"
_RE_EXTINGUE_ANTES = _re(
    r"\b(?P<extinto>(?:cancelad|baixad|extint|quitad|levantad|liberad)[oa]s?|cancel(?:ou|aram|amento)|baix(?:ou|aram|a)|quitacao|quitou|liberacao|liberou)\s+"
    r"(?:(?:d?[aeo]s?|referida|registro|averbacao)\s+)*$")
# a promessa e a negação não extinguem ("será baixada com a arrematação", "ainda não cancelada")
_RE_NAO_EXTINGUE = _re(
    r"\b(?:nao|nem|sem|sera|serao|ser|serem|devera|pend\w+|aguard\w+|falta\w*|pedidos?|requerimentos?|requer\w*|indefer\w+|eventual|apos|ate)\s+"
    r"(?:(?:foi|foram|esta|estao|ainda|ser|sido|haver|oportunamente|d[aeo]s?|o|a|que|seja|registro|judicialmente|devidamente)\s+)*$")
_RE_OUTRO_GRAVAME = _re(r"\b(?:penhoras?|arrestos?|sequestros?|hipotecas?|usufruto|indisponibilidades?|servid(?:ao|oes)|alienac(?:ao|oes))\b")
# "Hipoteca registrada: não consta", e a resposta à pergunta do quesito ("Há hipoteca? Não.")
_NAO_CONSTA = r"(?:resposta\s*[:\-]?\s*)?(?:nao|nada|nenhuma?|negativ[oa])(?:\s+(?:ha|consta\w*|existe\w*|possui|tem|registrad\w+|averbad\w+))*"
_RE_CAMPO_NEGADO = _re(rf"[^.;:]{{0,40}}:\s*{_NAO_CONSTA}\s*(?:$|[,|])")
_RE_RESPOSTA_NEGADA = _re(rf"{_NAO_CONSTA}$")
_RE_RESPONDE_NAO = _re(r"\W*(?:resposta\s*[:\-]?\s*)?(?:nao|nenhum[a]?)\b(?!\s+(?:foi\s+possivel|se\s+sabe|sei\b|sabe|soube|informad|dispo|temos|consegu|pude|ha\s+(?:como|informac)))")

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
# condomínio ou chácaras do entorno ("próximo a chácaras de recreio", "vizinho ao condomínio de chácaras X")
# a vírgula encerra o entorno ("próximo à rodovia, chácaras de recreio em condomínio fechado"), e as chácaras têm de vir regidas
# por ele ("vizinho a chácaras", "cercado por condomínios e chácaras")
_RE_CHACARAS_DO_ENTORNO = _re(
    r"\b(?:vizinh\w+|proxim\w+|perto|ao\s+lado|frente|divisa\w*|regiao|entorno|arredores|lindeir\w+|confront\w+|cercad\w+|rodead\w+)\s+"
    r"(?:(?!(?:n[oa]s?|em|dentro|situad\w*|localizad\w*|integra\w*|parte|pertenc\w*|lote)\b)[\w-]+\s+){0,4}?"
    r"(?:aos?|as?|d[aeo]s?|por|com|e|uma?|outr[oa]s?|vari[oa]s|divers[oa]s|demais|muit[oa]s|condominios?|loteamentos?|bairros?)\s+$"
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
# O gravame cancelado
# --------------------------------------------------------------------------- #

# só formas inequívocas: tirar da lista um ônus em vigor é o erro mais caro ("quitação" e "baixa"
# soltas aparecem em quem constitui a garantia e em nome de lugar)
_RE_CANCELA = re.compile(
    r"\b(?:cancelamento|cancelad[oa]s?|cancela-se|cancelo|baixa\s+d[aeo]s?|baixad[oa]s?|levantamento|levantad[oa]s?|"
    r"extincao(?!\s+d[eo]\s+condominio)|extint[oa]s?|liberacao\s+d[aeo]s?)\b"
)
# além delas, a desconstituição, a insubsistência, a revogação, o "sem efeito" e as formas do verbo
_RE_DESFAZ = re.compile(
    _RE_CANCELA.pattern + r"|\b(?:cancel(?:ou|aram)|baix(?:ou|aram)|desconstitu(?:ic(?:ao|oes)|id[oa]s?|iu)|insubsisten(?:tes?|cia)|"
    r"revog(?:ac(?:ao|oes)|ad[oa]s?|ou)|sem\s+efeito)\b")
# onde acaba o período, sem tomar por fim o ponto de "Av.5", de "S.A." e do número
_RE_FIM_DE_PERIODO = re.compile(r"(?<!\bav)(?<!\b[a-z])(?<!\bart)(?<!\bfls)(?<!\bproc)(?<!\bno)(?<!\bn[º°])\.(?=\s|$)|;")
_RE_CANCELAMENTO_COMO_NOME = re.compile(r"(?:cancelamento|levantamento|extincao|baixa\s|liberacao|desconstituic|revogac|insubsistencia)")
# Só desfaz o gravame o cancelamento que o texto AFIRMA, no passado e sobre o gravame. Por isso as três listas abaixo dizem
# o que vale, e não o que não vale: o objeto tem de ser o gravame, o registro ou o ato (a prenotação, a nomeação do
# depositário, a cláusula e a decisão que o próprio ato revoga não são), e o substantivo ("cancelamento", "baixa") tem de abrir
# a oração, como título, ou vir regido por quem o dá por feito. O pedido, a ação, os embargos, o recurso, o mandado e toda
# palavra desconhecida deixam o gravame na lista
_RE_ALVO_DO_CANCELAMENTO = re.compile(
    r"(?:\s*(?:(?:d?[aeo]s?|ao|total|integral|definitiv[oa]|judicial|referid[oa]s?|mencionad[oa]s?|citad[oa]s?|presentes?|respectiv[oa]s?|tod[oa]s?|"
    r"ambas|ambos|outr[oa]s|demais|diversas|eventuais|supra|\w+mente|ex\s+officio|de\s+oficio|objeto|constantes?|parcial)\b|[\"'(]))*\s*"
    r"(?P<alvo>(?:penhor|hipotec|arrest|sequestr|indisponi|usufruto|onus\b|gravame|constric|restric|registr|averbac|ato[s]?\b|cedula|garantia|"
    r"(?:alienac\w+|propriedade)\s+fiduciari|(?:execuc\w+|acao|acoes)\s+(?:\w+\s+){0,3}?averbad|servid|arrolament|protesto|premonit|bloqueio|inscric\w+\s+hipotec|(?:r|av)\s*[.\-]?\s*\d))")
# nada que se cancele vem depois: o objeto está antes ("a hipoteca do R.3, cancelada pela Av.9") ou noutra oração ("CANCELAMENTO. ...")
_RE_SEM_OBJETO_DEPOIS = re.compile(
    r"\s*(?:(?:\w+mente|ja|ora|hoje|tambem|parcial|total|integral|ex\s+officio|de\s+oficio)\s*)*(?:$|[.,;:)|\-\u2013(/\d]|(?:pel[oa]s?|conforme|consoante|segundo|n[oa]s?|sob|em|por|atraves|mediante|"
    r"desde|e|ou|ha|nos|nas|com|a\s+(?:pedido|requerimento)|ante|apos|quando|para|mas|porem|cf|vide|permanec\w+|restando|subsist\w+|ficando)\b)")
_RE_CAMPO_RESPONDIDO_NAO = re.compile(r"(?:\s+(?:na\s+matricula|no\s+registro|d[aeo]s?\s+\w+))?\s*[:\-\u2013(]\s*(?:resposta\s*:\s*)?(?:nao|nenhum\w*|negativ\w*|pendente)\b")
_RE_NOME_DADO_POR_FEITO = re.compile(
    r"(?:^[\W\d]*|[.;:|(]\s*|\s[-\u2013]\s*|,\s*|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}(?:\s?/\s?[\w.\-]+)?[\s:.\-\u2013]*|"
    r"\b(?:proced\w+(?:-se)?|faco|averb\w+(?:-se)?|registr\w+(?:-se)?|anot\w+(?:-se)?|consta(?:r|m|ndo|va)?|houve|ocorr(?:eu|ido)|deu-se|efetu\w+|efetiv\w+|"
    r"realiz\w+|feit[oa]|comprovad[oa]|com|teve|apos|ante|conforme|cancelamento|baixa|levantamento|desconstituicao|extincao|liberacao)"
    r"(?:\s+(?:constar|de|d[oa]|em|ao?|o|a|e|presente|seu|sua|para|diante|tambem|hoje|nesta\s+data|posterior|respectiv[oa]|total|integral))*)\s*$")
_RE_RECONHECIDO = re.compile(r"\b(?:declar|reconhec|decret|julg)\w+\s+(?:a\s+)?$")
# o que, na oração do verbo ou do particípio, tira dele a afirmação: a negação, o futuro, o pedido e o que só se alega
_RE_VERBO_SEM_EFEITO = re.compile(
    r"\b(?:nao(?!\s+obstante)|nem|nunca|jamais|sem(?!\s+(?:efeito|custas|onus))|sera|serao|ser|serem|seja|sejam|seria|seriam|estaria|estariam|teria|fosse|dever\w*|deve[m]?|"
    r"pode\w*|requer\w*|requeiram?|pede[m]?|pedidos?|pleite\w+|aleg\w+|sustenta\w*|pretend\w+|pretens\w+|suposta\w*|visand\w+|objetivand\w+|eventual\w*|caso|"
    r"indefer\w+|neg(?:ad[oa]s?|ou|ando)|rejeit\w+|deneg\w+|improced\w+|pend\w+|aguard\w+|falta\w*|depend\w+|ate)\b")
# "revogada a decisão que cancelou a penhora", "agravo contra a sentença que levantou a penhora"
_RE_DESFEITO_O_PROPRIO_CANCELAMENTO = re.compile(
    r"\b(?:revog|reform|cass|anul|suspen|sust|modific|afast|impugn|recorr|agrav|recurs|apelac|embarg|contra\b|nulidade|inefica|insubsist|improced|desprov|"
    r"sem\s+efeito)\w*\b[^;]{0,140}?\b(?:que|qual|ter|haver)\b[^;,]{0,50}$")
_RE_DESFEITA_A_DECISAO = re.compile(
    r"\b(?:decis(?:ao|oes)|sentenca|acordao|despacho|julgado|cancelamento|levantamento|baixa|desconstituicao|liberacao)\b(?:\s+(?!que\b)[\w./º°-]+){0,9}\s*$")
_RE_NOME_SEM_EFEITO = re.compile(
    r"(?:[^.;]|(?<=\bav)\.|(?<=\br)\.|\.(?=\d)){0,110}?\b(?:indeferid|negad[oa]s?\b|rejeitad|denegad|improced|desprovid|impugnad|suspens|sustad|pendent|devolvid|revogad|"
    r"prejudicad|sem\s+(?:efeito\b(?!\s+suspens)|cumprimento)|em\s+(?:analise|andamento|tramite|curso)\b|aguard\w+|(?:foi|sendo|esta|ora)\s+(?:requerid|solicitad|pleitead)|"
    r"a\s+cargo\b|por\s+conta\b|cab(?:e|era|endo)\b|sera\b|devera\b|nao\s+(?:foi\s+|se\s+)?(?:autoriz|admit|efetiv|deferid|acolh|conhec|cumprid|averb|registr|concretiz|ocorr|consum))")
_RE_PARTICIPIO_SEM_EFEITO = re.compile(
    r"(?:[^.;]|(?<=\bav)\.|(?<=\br)\.|\.(?=\d)){0,70}?\b(?:indeferid|negad[oa]s?\b|rejeitad|denegad|nao\s+(?:foi\s+)?(?:autoriz|admit|efetiv|deferid)|(?:apenas|somente)\s+(?:quanto|em\s+relacao|sobre|em\s+parte))")


# A decisão que cancelou pode ter caído depois, ser provisória, estar pendente de recurso ou só alcançar parte do gravame: em
# todos esses casos ele continua na lista. Procura-se na oração do cancelamento e no que a completa, sem passar para outro gravame.
_DECISAO = r"(?:decis(?:ao|oes)|sentencas?|acordao|julgado|despacho|ordem|mandado|cancelamento|levantamento|baixa|desconstituicao|revogacao)"
_CAIU = (r"(?:(?:reformad|cassad|anulad|revogad|revertid|rescindid|suspens|sustad|modificad|desfeit|invalidad|afastad|derrubad)[oa]s?|ineficaz(?:es)?|"
         r"(?:tornad|declarad)[oa]s?\s+(?:nul[oa]s?|insubsistentes?|sem\s+efeito|ineficaz(?:es)?))\b")
_DERRUBOU = r"(?:reformou|cassou|anulou|reverteu|suspendeu|sustou|modificou|restabeleceu|invalidou|derrubou)\b"
_DEPOIS_DISSO = r"(?:posteriormente|depois|mais\s+tarde|ulteriormente|em\s+seguida|apos|ja|hoje|ora|logo|entao|recentemente|mais\s+adiante)"
_RE_CAIU_DEPOIS = re.compile(
    rf"\b{_DECISAO}\b[^.;]{{0,60}}?\b{_DEPOIS_DISSO}\s+(?:foi\s+|veio\s+a\s+ser\s+)?{_CAIU}|"
    rf"\b{_DEPOIS_DISSO}\s*,?\s+(?:(?:foi|sendo|tendo\s+sido|veio\s+a\s+ser)\s+)?{_CAIU}|"
    rf"\b(?:mas|porem|contudo|todavia|entretanto|no\s+entanto|sobrevei\w+|sobreveio|posteriormente|depois)\b[^.;]{{0,70}}?\b{_DERRUBOU}|"
    rf"\b(?:mas|porem|contudo|todavia|entretanto|no\s+entanto)\b[^.;]{{0,70}}?\b{_DECISAO}\b[^.;]{{0,40}}?\b{_CAIU}")
_RE_CAIU = re.compile(
    rf"\b{_DECISAO}\b(?:\s+(?!que\b|exequend)[\w.º/-]+){{0,6}}?\s+{_CAIU}|\b{_DECISAO}\b[^.;,]{{0,40}},?\s+que\s+(?:(?:foi|veio\s+a\s+ser|acabou|restou|ja|teria\s+sido|se\s+encontra|esta)\s+)*{_CAIU}|"
    rf"(?<!\bem)\s+que\s+(?:[oa]\s+)?(?:\w+\s+){{1,4}}?{_DERRUBOU}|"
    rf"\b(?:tribunal|acordao|st[jf]|t[jr][a-z]{{0,3}}|turma|camara|corte|instancia|relator\w*|desembargador\w*)\b(?:\s+(?!que\b)[\w.-]+){{0,6}}?\s+{_DERRUBOU}|"
    rf"\b(?:reformad|cassad|anulad|revertid|rescindid)[oa]s?\s+(?:pel\w+\s+\w+\s+)?(?:[oa]\s+)?(?:sentenca|decisao|acordao|cancelamento)\b(?!\s+que\s+(?:[oa]\s+)?(?:mant|indefer|rejeit|neg|decret|determin|constitu))")
# a queda da decisão dita como a razão do cancelamento ("pois a sentença foi anulada") é a da dívida, e não a do cancelamento
_RE_RAZAO_ANTES = re.compile(
    r"\b(?:pois|porque|porquanto|(?:ja|vez|visto|posto|eis|dado)\s+que|haja\s+vista|tendo\s+em\s+vista|por\s+ter(?:em)?|em\s+(?:razao|virtude|face|decorrencia)\s+d[ao])\b[^,;]*$")
# o que voltou a valer é o gravame ("restabelecida a penhora", "restabelecida pelo Tribunal"), e não o acesso ou a propriedade plena
_RE_VOLTOU_A_VALER = re.compile(
    r"\b(?:restabelec|restaurad|revigor|repristin|reaverbad|reativad|ressurg)\w*\b(?!\s+(?:[oa]s?|su[ao]s?)\s+(?!(?:referid\w+\s+|mencionad\w+\s+)?(?:penhor|hipotec|arrest|sequestr|usufrut|indispon|onus|gravame|"
    r"constric|restric|averbac|registr|ato\b|servid|alienac|garantia|vig|efeito|eficac|valid)))|"
    r"\b(?:volt|torn|pass)\w+\s+(?:\w+\s+)?a\s+(?:vig|val|produz|subsist)\w+|\bretom\w+\s+(?:\w+\s+)?vig\w+|\bde\s+volta\s+(?:a|em)\s+vig\w+")
_LIMINAR = r"(?:liminar|tutela\s+(?:de\s+(?:urgencia|evidencia)|provisor\w+|antecipad\w+|cautelar|recursal)|antecipacao\s+d[ae]\s+tutela|(?:medida\s+)?cautelar)"
_RE_POR_LIMINAR = re.compile(
    r"(?P<verbo>\b(?:decretad|impost|averbad|registrad|constituid|ordenad|determinad|deferid|lavrad|efetivad|realizad|havid|oriund)[oa]s?\s+)?"
    r"\b(?:por|em|mediante|conforme|consoante|via|segundo|ante|nos\s+termos\s+d[aeo]|em\s+cumprimento\s+(?:a|de|d[ao]))\s+"
    rf"(?:(?:a|o|sede|carater|decisao|medida|ordem|forca|deferimento|concessao|virtude|razao|de|da|do|em)\s+){{0,6}}{_LIMINAR}\b")
_RE_PROVISORIO = re.compile(
    r"\b(?:liminar|provisoria|temporaria|cautelar|precaria)mente\b|\b(?:carater|titulo|forma|modo|cancelamento|levantamento|baixa|desconstituicao|liberacao)\s+(?:provisori|precari|temporari|liminar)\w*|"
    r"\bate\s+(?:(?:o|a|que|seja|sejam|ulterior|nova|final|posterior|eventual|decisao|sentenca|o\s+seu|seu|definitiv[oa]|o\s+final)\s+){0,5}(?:julg|transit|decis|delibera|sentenc|pronunciament|apreciac|analise|desfecho|resolu|solucao|decid)\w*|"
    r"\benquanto\s+(?:nao\b|pend\w+|perdur\w+|dur\w+|tramit\w+|se\s+(?:julg|discut)\w+)")
_RE_CONFIRMADA = re.compile(r"(?<!nao )\b(?:confirmad[oa]|tornad[oa]\s+definitiv[oa]|ratificad[oa]|convertid[oa]\s+em\s+definitiv[oa])\b")
_RE_SEM_TRANSITO = re.compile(
    r"\b(?:nao|nem|sem)\s+(?:(?:ainda|se|ter|haver|foi|houve|havia|o|esta|estar|ja|tenha|certificad[oa])\s+)*(?:transit\w+|definitiv[oa]\b)|\b(?:pend|aguard)\w+\s+(?:(?:de|do|o|a|da|ainda)\s+)*"
    r"(?:transito|julgamento|confirmac\w+|homologac\w+|reexame|decisao)\b")
_RECURSO = r"(?:recurso\b(?!\s+(?:propri|financeir))|apelac(?:ao|oes)\b|agravo\b|reexame\s+necessario|embargos\s+(?:de\s+(?:declarac|divergenc)|infringente)\w*)"
_RE_COM_RECURSO = re.compile(
    rf"\bsujeit[oa]s?\s+(?:ainda\s+)?a\s+(?:{_RECURSO}|reexame|confirmac|homologac|referend|revis)|"
    rf"(?<!nao )(?<!sem )\b(?:com|havendo|houve|ha|cabe|cabendo|existe|existindo|objeto\s+de|alvo\s+de|atacad[oa]\s+por|desafiad[oa]\s+por|pend\w+|em\s+grau\s+de|em\s+fase\s+de)\s+"
    rf"(?:(?:interposicao|ainda|novo|um|de|o|a|julgamento|eventual|tempestiv[oa])\s+)*{_RECURSO}|"
    rf"\b{_RECURSO}[^.;,]{{0,50}}?\b(?:pend\w+|em\s+(?:tramite|andamento|curso)|nao\s+(?:foi\s+)?julgad\w+|efeito\s+suspensivo|a\s+ser\s+julg\w+|aguard\w+)|"
    r"(?<!nao )\b(?:recorreu|apelou|agravou|recorreram|apelaram|agravaram)\b|\bem\s+(?:primeir[oa]|1\s*[aoºª°]?)\s*(?:grau|instancia)\b|\bsub\s+judice\b")
_RE_DEFINITIVA = re.compile(
    r"(?<!nao )\b(?:transitad[oa]s?\s+em|transitou\s+em|(?:com|apos|havendo|houve|certificad[oa]|certidao\s+d[eo])\s+(?:o\s+)?transito\s+em)\s+julgado|"
    r"\b(?:desprovid|improvid|nao\s+(?:foi\s+)?(?:provid|conhecid)|neg(?:ad[oa]|ou)\s+(?:se\s+)?(?:provimento|seguimento)|confirmad[oa]\s+(?:pel|em))")
_PARTE = (r"(?:(?:meacao|meacoes|partes?(?!\s+(?:autora|re\b|contraria|exequente|executada|credora|final|dispositiva))|frac(?:ao|oes)|metade|quinh(?:ao|oes)|quotas?|cotas?|conjuge|espos[oa]|viuv[oa]|meeir[oa]|coproprietari[oa]s?|"
          r"condomin[oa]s?|herdeir[oa]s?|benfeitorias?|unidades?|safras?|nua)\b|(?:areas?|glebas?|lotes?|quadras?)\b(?!\s+(?:total|toda|dest[ea]|desta|objeto|do\s+imovel|matriculad|em\s+questao|retro))|"
          r"(?:um|uma|dois|duas|tres|alguns|algumas)\s+d|\d+(?:[.,]\d+)?\s*%|\d+\s*/\s*\d+\b(?!/)|(?:um|dois|duas)\s+(?:terco|quarto|quinto)|\d+(?:[.,]\d+)?\s+(?:hectares|ha|alqueires)\b)")
_RE_SO_UMA_PARTE = re.compile(
    r"\bparcialmente\b|\bem\s+parte\b|\bmantid[oa]s?\s+(?:no\s+(?:restante|mais|resto)|n?os\s+demais|quanto|em\s+(?:favor|relacao|parte)|sobre|na\s+parte|para|a\s+parte|apenas|somente)(?![^,;]{0,25}(?:\b(?:r|av)\s*[.\-]?\s*\d|\batos?\b))|"
    r"\b(?:permanec|subsist|remanesc|persist|continu)\w*\s+(?:(?:em\s+vigor|valid[oa]|integr[oa]|a\s+constricao|o\s+gravame|o\s+onus)\s+)?(?:no\s+(?:restante|mais)|quanto|em\s+(?:favor|relacao)|sobre|na\s+parte|apenas|somente)(?![^,;]{0,25}(?:\b(?:r|av)\s*[.\-]?\s*\d|\batos?\b))|"
    r"\b(?:apenas|somente|so|unicamente|exclusivamente|tao[\s-]*so(?:mente)?|limitad[oa]|restrit[oa]|restringindo-se)\s+(?:quanto|em\s+(?:relacao|parte|favor)|com\s+relacao|sobre|no\s+(?:que|tocante)|na\s+parte|n[oa]s?\s+|para|a[os]?\s+)(?!\s*(?:imovel|bem)\b)")
_RE_SOBRE_UMA_PARTE = re.compile(
    r"(?P<verbo>\b(?:reca\w+|incid\w+|averbad\w+|registrad\w+|constituid\w+|havid\w+|existente\w*|lavrad\w+|efetivad\w+|efetuad\w+|realizad\w+|grava\w*|onera\w*)\s+)?"
    r"\b(?:quanto|(?:em|com)\s+relacao|relativamente|no\s+(?:que\s+(?:toca|tange|se\s+refere|diz\s+respeito|concerne|respeita)|tocante|concernente|atinente)|sobre)"
    rf"(?:\s+(?:aos?|as?|os?|sobre|n[ao]|quanto|uma?|respectiv[oa]|referid[oa]|propri[oa]|sua|seu|citad[oa]))*\s+{_PARTE}")
_RE_ENUMERA_GRAVAMES = re.compile(
    r"(?:\s*(?:(?:d?[aeo]s?|tod[oa]s|ambas|ambos|referid[oa]s?|sob|n[º°o.]*s?|numeros?|averbad\w+|registrad\w+|averbac\w+|registros?|objeto|constantes?|matriculas?|na|no|processo|"
    r"penhoras?|arrestos?|sequestros?|hipotecas?|usufruto|indisponibilidades?|servid(?:ao|oes)|alienac(?:ao|oes)|fiduciarias?|bens|(?:r|av)\s*[.\-]?\s*\d{1,3}(?:/[\d.]+)?)\b|[,(\")/]|\d[\d./-]*))*")
_RE_CONTINUA_NA_SEGUINTE = re.compile(
    rf"\.\s+(?:(?:a|o|tal|ess[ae]|est[ae]|referid[oa]|mencionad[oa]|contudo|porem|todavia|entretanto|no\s+entanto|posteriormente|depois|mas|houve|ha|pende\w*|v|egregi[oa]|e)\b\W*){{0,3}}(?:{_DECISAO}|tribunal|recurso|apelacao|agravo|st[jf]\b|t[jr]\w{{0,3}}\b|reformad|cassad|anulad|revogad|decid)")


def _oracao_do_cancelamento(n: str, m: re.Match[str]) -> str:
    """O que vem depois da palavra de cancelamento e ainda fala dele: o período, e o seguinte quando abre pela decisão."""
    limite = min(len(n), m.end() + 320)
    fecha = _RE_FIM_DE_PERIODO.search(n, m.end(), limite)
    if fecha and fecha.group(0) == "." and _RE_CONTINUA_NA_SEGUINTE.match(n, fecha.start()):
        fecha = _RE_FIM_DE_PERIODO.search(n, fecha.end(), limite)
    trecho = n[m.end():fecha.start() if fecha else limite]
    enumera = _RE_ENUMERA_GRAVAMES.match(trecho)
    outro = _RE_OUTRO_GRAVAME.search(trecho, enumera.end())
    nome = (_RE_OUTRO_GRAVAME.search(trecho, 0, enumera.end()) or _RE_OUTRO_GRAVAME.search(n, max(0, m.start() - 60), m.start()))
    if outro and not (nome and nome.group(0)[:6] == outro.group(0)[:6]):
        corte = max(trecho.rfind(x, 0, outro.start()) for x in (",", " e ", " mas "))
        trecho = trecho[:max(corte, 0)]
    return trecho


def duvida_do_cancelamento(n: str, m: re.Match[str]) -> str:
    """Por que o cancelamento dito em ``m`` não tira o gravame da lista, ou vazio quando o tira.

    "caiu": a decisão foi reformada, cassada, anulada ou revogada, ou o gravame voltou a valer; "provisorio": só até outra
    decisão; "recurso": ainda sem trânsito em julgado; "parcial": fica o resto; "fracao": só diz a parte de que trata.
    """
    depois = _oracao_do_cancelamento(n, m)
    antes = n[max(0, m.start() - 200):m.start()]
    antes = antes[max((x.end() for x in _RE_FIM_DE_PERIODO.finditer(antes)), default=0):]
    if _RE_CAIU_DEPOIS.search(depois):
        return "caiu"
    for trecho in (depois, antes):
        m2 = _RE_CAIU.search(trecho)
        if m2 and not _RE_RAZAO_ANTES.search(trecho[:m2.start()]):
            return "caiu"
    if re.search(rf"\b{_DECISAO}\b[^.;]{{0,60}}?\b{_DEPOIS_DISSO}\s+(?:foi\s+)?{_CAIU}", antes):
        return "caiu"
    if _RE_VOLTOU_A_VALER.search(depois):
        return "caiu"
    volta = _RE_VOLTOU_A_VALER.search(antes)
    if volta and len(_RE_OUTRO_GRAVAME.findall(antes, volta.start())) <= 1:
        return "caiu"
    for trecho in (depois, antes):
        if _RE_CONFIRMADA.search(depois) or _RE_CONFIRMADA.search(antes):
            break
        liminar = _RE_POR_LIMINAR.search(trecho)
        # "a indisponibilidade decretada por liminar" é o gravame; "o cancelamento determinado em liminar" é o cancelamento
        if liminar and not (liminar.group("verbo") and not (
                liminar.group("verbo").strip().endswith("o") and re.match(r"cancelamento|levantamento", m.group(0)))):
            return "provisorio"
        if _RE_PROVISORIO.search(trecho):
            return "provisorio"
    if _RE_SEM_TRANSITO.search(depois) or re.search(r"\b(?:nao|sem)\s+(?:ainda\s+)?transit\w+", antes):
        return "recurso"
    if _RE_COM_RECURSO.search(depois) and not _RE_DEFINITIVA.search(depois):
        return "recurso"
    if _RE_SO_UMA_PARTE.search(depois) or re.match(r"\s*parcial", depois) or re.search(r"\b(?:parcialmente|em\s+parte)\s+(?:\w+\s+)?$", antes):
        return "parcial"
    sobre = _RE_SOBRE_UMA_PARTE.search(depois)
    return "fracao" if sobre and not sobre.group("verbo") else ""


def decisao_que_caiu(frase: str) -> bool:
    """A frase que vem depois da que cancela diz que essa decisão caiu ("A decisão foi reformada pelo Tribunal.")?"""
    return bool(_RE_CONTINUA_NA_SEGUINTE.match(". " + frase.lstrip()) and (
        _RE_CAIU.search(frase) or _RE_CAIU_DEPOIS.search(frase) or _RE_VOLTOU_A_VALER.search(frase)))


def desfaz_mesmo(n: str, m: re.Match[str]) -> bool:
    """A palavra de cancelamento em ``m`` afirma que o gravame, o registro ou o ato foi desfeito, e por decisão que vale?"""
    return _diz_que_desfaz(n, m) and not duvida_do_cancelamento(n, m)


def _diz_que_desfaz(n: str, m: re.Match[str]) -> bool:
    """A palavra de cancelamento em ``m`` é dita do gravame, do registro ou do ato, no passado e sem negação?"""
    palavra = m.group(0)
    alvo = _RE_ALVO_DO_CANCELAMENTO.match(n, m.end())
    if _RE_CAMPO_RESPONDIDO_NAO.match(n, m.end()):
        return False  # "Hipoteca baixada: não"
    if not alvo and not _RE_SEM_OBJETO_DEPOIS.match(n, m.end()):
        return False
    antes = n[max(0, m.start() - 260):m.start()]
    antes = antes[max((x.end() for x in _RE_FIM_DE_PERIODO.finditer(antes)), default=0):]
    if _RE_CANCELAMENTO_COMO_NOME.match(palavra):
        feito = _RE_NOME_DADO_POR_FEITO.search(antes)
        regente = antes[:feito.start()] if feito else antes
        if not feito and re.match(r"desconst|insubsist", palavra):
            feito = _RE_RECONHECIDO.search(antes)
            regente = antes[:feito.start()] if feito else antes
        if not feito or _RE_VERBO_SEM_EFEITO.search(regente[regente.rfind(",") + 1:][-60:] + feito.group(0)):
            return False
        # a vírgula só abre a oração do cancelamento quando não continua o que veio antes ("ação de nulidade, cancelamento e ...")
        if feito.group(0).startswith(",") and re.search(r"\b(?:acao|acoes|embargos|agravo|recurso|pedido|requerimento)\b", regente):
            return False
        return not _RE_NOME_SEM_EFEITO.match(n, m.end())
    oracao = antes[max(antes.rfind(x) for x in ",;:") + 1:]
    if not alvo and _RE_DESFEITA_A_DECISAO.search(oracao):
        return False  # "por decisão revogada", "baixa da hipoteca tornada sem efeito"
    if _RE_VERBO_SEM_EFEITO.search(oracao) or _RE_PARTICIPIO_SEM_EFEITO.match(n, m.end()) or _RE_DESFEITO_O_PROPRIO_CANCELAMENTO.search(antes):
        return False
    if re.match(r"insubsist|sem\s", palavra):
        # o predicativo precisa de quem o declare ("foi declarada insubsistente", "fica sem efeito"), ou abre a oração com o gravame
        return bool(re.search(r"\b(?:fic(?:a|am|ou|aram|ando)|torn\w+|declar\w+|julg\w+|consider\w+)\b", oracao) or alvo and not oracao.strip(" -\u2013"))
    return True


# a dívida quitada com o registro ainda de pé, ou que alguém só diz quitada: a hipoteca fica, "A confirmar:"
_RE_QUITADO_SEGUNDO_ALGUEM = re.compile(
    r"\b(?:aleg|afirm|diz\b|dizem\b|inform|segundo|supost|estaria|teria|declar|sustent|noticia|parcial|nao\b|nem\b|sem\b|sera\b|serao\b|ser\b|seja\b|apos\b|quando\b|caso\b|"
    r"pend|aguard|falta|dever)\w*")
_RE_QUITADO_SEM_BAIXA = re.compile(
    r"(?:[^.;]|(?<=\bav)\.|(?<=\br)\.|\.(?=\d)){0,160}?\b(?:pend\w+|aguard\w+|falta\w*|embora|mas|porem|contudo|todavia|entretanto|ainda|parcial\w*|em\s+parte|segundo|"
    r"cab(?:e|era|endo)|por\s+conta|a\s+cargo|dever\w*|depend\w+|necessari\w+|requer\w*|providenci\w*|aleg\w+|inform\w+|afirm\w+|declar\w+|diz|"
    r"(?:a|por)\s+baixar|sem\s+(?:\w+\s+){0,2}?(?:baix|cancel|averb|registr|comprov|prova)\w*|"
    r"nao\s+(?:\w+\s+){0,3}?(?:baix|cancel|averb|registr|levant|comprov|consta|houve|ha\b)\w*)\b")


def quitacao_em_duvida(n: str, m: re.Match[str]) -> bool:
    """A quitação dita em ``m`` é só alegada, parcial ou futura, ou o próprio texto diz que falta a baixa?"""
    antes = n[max(0, m.start() - 110):m.start()]
    antes = antes[max((x.end() for x in _RE_FIM_DE_PERIODO.finditer(antes)), default=0):]
    if _RE_QUITADO_SEGUNDO_ALGUEM.search(antes):
        return True
    if _RE_CAMPO_RESPONDIDO_NAO.match(n, m.end()):
        return True
    sem_baixa = _RE_QUITADO_SEM_BAIXA.match(n, m.end())
    return bool(sem_baixa) and not any(desfaz_mesmo(n, d) for d in _RE_DESFAZ.finditer(n, m.end(), sem_baixa.end()))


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


@lru_cache(maxsize=512)
def na_frase(padrao: re.Pattern[str], frase: str) -> Optional[re.Match[str]]:
    """``padrao.search(frase)``, lido uma vez só: um texto sem ponto final é uma frase com milhares de menções."""
    return padrao.search(frase)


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
    antes = _RE_NEGA_O_FIM.sub(" ", antes)
    return bool(_RE_NEGACAO.search(antes) or _RE_NAO_SE_ACHOU.search(antes, antes.rfind(",") + 1))


# "se" reflexivo no indicativo ("o imóvel se encontra arrendado"): não abre hipótese
_RE_SE_REFLEXIVO = _re(r"\bse\s+(?:encontra|acha|situa|verifica|vende|leiloa|aliena|oferta|penhora|localiza)(?:m|va|vam)?\b|"
                       # "como não se localizaram outros bens", "pelo que se averbou": no passado, não há hipótese
                       r"\bse\s+\w{3,}(?:ou|aram|eu|eram|iu|iram)\b|\bnao\s+se\s+(?:localiz|encontr|identific|constat|apur)\w*")


def _hipotetico(frase: str, posicao: int, janela: int = 80) -> bool:
    antes = _RE_SE_REFLEXIVO.sub(" ", frase[max(0, posicao - janela):posicao])
    cortes = list(_RE_FIM_HIPOTESE.finditer(antes))
    if cortes:
        antes = antes[cortes[-1].end():]
    return bool(_RE_HIPOTESE.search(antes))


def _afirmacoes(
    frases: list[str], padrao: re.Pattern[str], lista: bool = False
) -> Iterator[tuple[str, re.Match[str]]]:
    """Ocorrências do padrão que não estão negadas nem postas como hipótese."""
    for frase in frases:
        for m in padrao.finditer(frase):
            if not _negado(frase, m.start(), lista=lista) and not _hipotetico(frase, m.start()):
                yield frase, m


# quem pergunta se o gravame foi baixado, ou se o imóvel está livre dele, e ouve "não" ficou sabendo que ele existe
_RE_PERGUNTA_PELA_BAIXA = _re(
    r"\b(?:baixad|quitad|cancelad|extint|levantad|rescindid|resolvid|liberad|revogad|desfeit|encerrad|sanad|resgatad|desconstituid|renunciad)[oa]s?\b|"
    r"\b(?:baixa|quitacao|cancelamento|levantamento|extincao|rescisao|liberacao)\b|\blivres?\s+(?:e\s+desembaracad\w+\s+)?d[aeo]s?\b|\bdesembaracad"
)
# "Há hipoteca não baixada?", "existe penhora pendente de baixa?": o "não" volta a negar o gravame
_RE_PERGUNTA_PELO_QUE_FICOU = _re(r"\b(?:nao|pend\w+|sem|falta\w*|aguard\w+|ainda)\b[^?]{0,30}?\b(?:baix|quit|cancel|levant|extin|liber)")
# "não consta baixa da hipoteca", "sem notícia do cancelamento das penhoras": o que se nega é o fim do gravame
_RE_NEGACAO_DA_BAIXA = _re(
    r"\b(?:nao|sem|nem|inexist\w+|ausencia|falta\w*|pendente\w*|nenhum\w*)\b[^.;:,]{0,60}?\b(?:baixa|cancelamento|quitacao|levantamento|liberacao|extincao|desconstituicao|resgate)\s+"
    r"(?:(?:d[aeo]s?|[oa]s?|registro|averbacao|penhoras?|hipotecas?|arrestos?|e|ou|referid\w+|eventua\w+|mencionad\w+)\s+)*$"
)


@lru_cache(maxsize=256)
def pergunta_pela_baixa(pergunta: str) -> bool:
    """A pergunta é se o gravame ou o direito já acabou ("As hipotecas foram quitadas?", "O imóvel está livre de hipoteca?")?"""
    return bool(_RE_PERGUNTA_PELA_BAIXA.search(pergunta)) and not _RE_PERGUNTA_PELO_QUE_FICOU.search(pergunta)


def negacao_da_baixa(frase: str, pos: int) -> bool:
    """O que se nega antes de ``pos`` é a baixa do gravame, e não o gravame?"""
    return bool(_RE_NEGACAO_DA_BAIXA.search(frase[max(0, pos - 140):pos]))


_RE_NEGACAO_VERBAL = _re(r"^(?:nao\b|livres?\b|desembaracad|isent)")


def negado_em_lista(frase: str, pos: int) -> bool:
    """"Não há penhora, arrendamento ou usufruto": a negação alcança todos os itens.

    Complementa :func:`_negado`, que de propósito para na vírgula.
    """
    antes = frase[max(0, pos - 150):pos]
    negacoes = list(_RE_NEGACAO.finditer(antes))
    if not negacoes:
        return False
    negacao = negacoes[-1]
    entre = antes[negacao.end():]
    if _RE_FIM_NEGACAO.search(entre) or re.search(r"\d|%|:|\b(?:fracao|parte\s+ideal)\b", entre):
        return False
    if not re.search(r"(?:,|\bou\b|\bnem\b|\be\b)\s*(?:de\s+|qualquer\s+)?$", entre):
        return False
    return bool(_RE_NEGACAO_VERBAL.match(negacao.group(0))) or bool(re.search(r"\b(?:ou|nem)\b", entre + frase[pos:pos + 80]))


# quem mais a cláusula de praxe manda intimar: sem outro papel na lista, "o arrendatário será intimado" fala de um certo.
# O executado e o exequente não contam, porque são partes do processo
_RE_OUTRO_PAPEL = _re(
    r"\b(?:co-?proprietari|condomin|credor|conjuge|companheir|usufrutuari|locatari|inquilin|arrendatari|comodatari|parceir|titular|senhori|enfiteu|superfici|promitente|promissari|"
    r"compromissari|ocupante|possuidor|terceir|interessad|uniao\b|estado\b|municipio|fiduciari|hipotecari|meeir|nu[\s-]proprietari|demais\b|eventua|porventura|herdeir|sucessor|"
    r"se\s+houver|se\s+for\s+o\s+caso|caso\s+(?:haja|exist)|quando\s+houver|acaso|art\b|artigo\b|qualquer|quaisquer|outros?\b)\w*"
)
_RE_OUTRO_PAPEL_DE_TERCEIRO = _re(
    r"\b(?:co-?proprietari|condomin|credor|locatari|inquilin|comodatari|parceir|titular|senhori|enfiteu|superfici|promitente|promissari|compromissari|ocupante|possuidor|terceir|interessad|"
    r"uniao\b|estado\b|municipio|fiduciari|hipotecari|demais\b|herdeir|sucessor)\w*")
_RE_NOME_DEPOIS_DO_PAPEL = _re(
    r"\b(?:co-?proprietari[oa]s?|condomin[oa]s?|titular(?:es)?|proprietari[oa]s?|detentor(?:a|es)?|possuidor(?:a|es)?|conjuge|meeir[oa]|herdeir[oa]s?|sr|sra)\.?\s*[,:(]?\s+"
    r"(?!(?:cuj|alhei|qualificad|indicad|mencionad|minoritari|remanescent|cadastrad|frac|parte|quota|cota|dess|dest|nest|deste|aquel|estranh|citad|referid|menor|maior|anterior|interven|ausent)\w*)"
    rf"(?!{_PESSOA_GENERICA}\b)[a-z]{{2,}}\s+(?:(?:d[aeo]s?|e)\s+)?(?!{_PESSOA_GENERICA}\b)[a-z]{{2,}}"
)


def _pessoa_chamada_pelo_nome(frase: str, pos: int) -> bool:
    """"a coproprietária Maria da Silva, titular de parte ideal": o nome vem entre o papel e a menção em ``pos``."""
    return bool(_RE_NOME_DEPOIS_DO_PAPEL.search(frase[max(0, pos - 160):pos]))


# quem a cláusula dá por existente sem chamar pelo nome: "a usufrutuária", "o arrendatário do imóvel", "na qualidade de
# nu-proprietários", "os coproprietários de parte ideal do imóvel", "foram intimados os arrendatários"
_RE_SE_HOUVER = _re(r"\b(?:se\s+(?:houver|for\s+o\s+caso|existente)|caso\s+(?:haja|exist)|quando\s+houver|eventua\w+|porventura|acaso|qualquer|quaisquer)\b|\bart(?:igo)?s?\b\.?\s*(?:889|799|804|n?\d)")
_RE_DO_IMOVEL_DEPOIS = _re(r"\s+(?:n?d?[oa]s?)\s+(?:referid[oa]\s+|penhorad[oa]\s+|citad[oa]\s+)?(?:imovel|bem\b(?!\s+indivis)|area|gleba|propriedade|sitio|fazenda|chacara|terreno|matricula)\b")
_RE_PARENTE_DEPOIS = _re(r"[^.;]{0,30}?,?\s*\b(?:genitor|mae\b|pai\b|pais\b|av[oa]s?\b|viuv|irma|filh|sogr|doador|na\s+qualidade|ocupante\s+d[oa]\b|residente|morador|que\s+(?:reside|ocupa|permanece))")
# "o arrendatário João,": um nome só, logo depois do papel no singular
_RE_NOME_SOLTO = _re(rf"\s+(?!{_PESSOA_GENERICA}\b|(?:rural|agricol|vitalici|legal|atual|qualificad|citad|referid|mencionad|acima|abaixo|nos|nas|para|por|sobre|at)\w*\b)[a-z]{{3,}}\s*(?:$|[,;)])")
_RE_FRACAO_QUE_EXISTE = _re(r"(?:\s+(?:remanescentes?|restantes?|pertencentes?|penhorad[oa]s?))|" + _RE_DO_IMOVEL_DEPOIS.pattern)


# lidos uma vez por frase (``na_frase``): o texto sem ponto final traz milhares de intimados na mesma frase
_RE_NU_PROPRIETARIO = _re(r"\bnu[\s-]+proprietari")
_RE_OUTRO_DIREITO_DA_LISTA = _re(r"\bproprietario\s+de\s+terreno|\benfiteu|\bsuperfici")


def _pessoa_que_existe(frase: str, inicio: int, fim: int) -> bool:
    """A cláusula de intimação trata a pessoa como certa? "Os credores, usufrutuários e demais interessados" é fórmula."""
    if na_frase(_RE_SE_HOUVER, frase):
        return False
    palavra, antes, depois = frase[inicio:fim], frase[max(0, inicio - 160):inicio], frase[fim:fim + 160]
    passado = bool(re.search(r"\b(?:foi|foram)\s+(?:\w+\s+)?(?:intimad|cientificad|notificad)", frase[max(0, inicio - 160):fim + 160]))
    if re.match(r"(?:frac|parte|metade|quota|cota)", palavra):
        titular = _RE_TITULAR_DA_PARTE.search(antes)
        regente = antes[:titular.start()] if titular else antes
        outros = _RE_OUTRO_PAPEL_DE_TERCEIRO.search(regente) or _RE_OUTRO_PAPEL_DE_TERCEIRO.search(depois)
        return bool(passado or not outros or _RE_FRACAO_QUE_EXISTE.match(depois) or re.search(r"\b(?:demais|outras|da|das)\s+$", antes))
    if len(frase) < 200 and _RE_ITEM_DE_PAPEIS.match(frase):  # "II - o usufrutuário": item da lista que o edital manda intimar
        return bool(_RE_DO_IMOVEL_DEPOIS.match(depois))
    com_artigo = re.search(r"(?<![a-z])(?:[oa]s?|pel[oa]s?|ao?s?|d[oa]s?)\s+$", antes)
    if (re.search(r"\bna\s+qualidade\s+de\s+$", antes) or com_artigo and (palavra.endswith("a") or passado or _RE_DO_IMOVEL_DEPOIS.match(depois))
            or _RE_PARENTE_DEPOIS.match(depois) or com_artigo and not palavra.endswith("s") and _RE_NOME_SOLTO.match(depois)):
        return True
    if (com_artigo and not palavra.endswith("s") and na_frase(_RE_NU_PROPRIETARIO, frase) and "usufrutuari" in frase
            and not na_frase(_RE_OUTRO_DIREITO_DA_LISTA, frase)):
        return True  # "o nu-proprietário e o usufrutuário": a fórmula da lei não traz o par
    # "o executado, seu cônjuge e o arrendatário": sem credor, condômino ou terceiro na lista, não é a enumeração da lei
    return not (_RE_OUTRO_PAPEL_DE_TERCEIRO.search(antes) or _RE_OUTRO_PAPEL_DE_TERCEIRO.search(depois))


def intimado_sem_nome(frase: str, inicio: int, fim: int) -> bool:
    """O direito só se conhece pela cláusula que manda intimar o titular, sem nome nem ato? Sai "A confirmar:"."""
    return _na_lista_de_intimados(frase, inicio, fim) and _pessoa_que_existe(frase, inicio, fim)


def _intimacao_de_praxe(frase: str, inicio: int, fim: int) -> bool:
    """O usufrutuário ou o arrendatário só aparece na lista de quem o edital manda intimar?

    A cláusula que dá o nome da pessoa ou o ato da matrícula ("a usufrutuária Maria da Silva", "os usufrutuários da
    R.5"), ou que a trata como certa ("o arrendatário do imóvel"), diz que o direito existe e não é de praxe.
    """
    return _na_lista_de_intimados(frase, inicio, fim) and not _pessoa_que_existe(frase, inicio, fim)


def _na_lista_de_intimados(frase: str, inicio: int, fim: int) -> bool:
    if len(frase) < 200 and _RE_ITEM_DE_PAPEIS.match(frase):
        return True
    antes = frase[max(0, inicio - 400):inicio]
    if _RE_CIENTE_DO_GRAVAME.search(antes[-60:]):
        return False
    intimam = list(_RE_INTIMA.finditer(antes))
    governa = bool(intimam) and not _RE_ROMPE_INTIMACAO.search(antes, intimam[-1].end())
    if not governa:
        m = _RE_INTIMA_DEPOIS.match(frase, fim)
        governa = bool(m) and not _RE_ROMPE_INTIMACAO.search(m.group("vao")) and not _RE_ROMPE_INTIMACAO.search(antes[-60:])
    if not governa or not (_RE_OUTRO_PAPEL.search(antes) or _RE_OUTRO_PAPEL.search(frase, fim, fim + 300)):
        return False
    nomeada = _RE_PESSOA_NOMEADA.match(frase, fim)
    # depois da vírgula, no plural, o que vem é o item seguinte da lista
    return not (nomeada and not (nomeada.group("virgula") == "," and frase[inicio:fim].endswith("s")))


# --------------------------------------------------------------------------- #
# Um leitor por sinal: a posição de cada menção que o afirma, ``(frase, posição)``
# --------------------------------------------------------------------------- #

Mencoes = Iterator[tuple[int, int]]


def _fracao_mede_outra_coisa(frase: str, m: re.Match[str]) -> bool:
    """"30% do terreno em declive", "lance mínimo de 50% do bem", "a casa ocupa 1/3 do terreno": não é a parte à venda.

    A medida tem de estar colada à fração, e cede ao que o texto diz da própria fração ("50% do imóvel penhorado",
    "metade do imóvel, com pastagem, será leiloada").
    """
    antes = frase[max(0, m.start() - 90):m.start()]
    antes = antes[max(antes.rfind(","), antes.rfind(";")) + 1:]
    if _RE_VENDA_COLADA_A_FRACAO.search(antes) or _RE_VENDA_DO_QUE_CORRESPONDE.search(antes):
        return False
    if _RE_FRACAO_DO_PAGAMENTO.match(frase, m.end()) or _RE_FRACAO_DO_SOLO.search(antes):
        return True
    if _RE_FRACAO_VENDIDA_DEPOIS.match(frase, m.end()):
        return False
    if _RE_ROTULO_DO_BEM.search(antes) and not re.match(r"\s+(?:e|esta|sao|em|de)\b", frase[m.end():m.end() + 8]):
        return False
    preco = _RE_FRACAO_DO_PRECO.search(antes)
    if preco and re.match(r"lance|valor|preco", preco.group(0)) and _RE_PRECO_DA_FRACAO.match(frase, m.end()):
        return False
    if preco and not re.search(r"\bda\s+$", antes):  # "preço mínimo da metade do imóvel"
        return True
    venda = _RE_VENDA_DA_FRACAO.search(antes)
    return bool(_RE_FRACAO_DESCRITA_DEPOIS.match(frase, m.end()) or not venda and _RE_FRACAO_APROXIMADA.search(antes))


def _le_fracao_ideal(frases: list[str]) -> Mencoes:
    for i, frase in enumerate(frases):
        if _RE_CONDOMINIO_EDILICIO.search(frase):
            continue
        for m in _RE_FRACAO_TERMO.finditer(frase):
            antes = frase[max(0, m.start() - 70):m.start()]
            if _negado(frase, m.start()) or re.search(r"\be\s+nao\s+(?:apenas\s+|somente\s+)?(?:(?:a|de|uma)\s+)?$", antes):
                continue
            if _RE_FRACAO_LOCADA.search(antes) or _RE_FRACAO_ACESSORIA.match(frase, m.end()):
                continue
            if m.group("quota") and (na_frase(_RE_QUOTA_NO_PRECO, frase) or _RE_QUOTA_DE_DESPESA.match(frase, m.end())):
                continue
            if (_RE_TITULAR_DA_PARTE.search(antes) and not _pessoa_chamada_pelo_nome(frase, m.start()) and not _RE_FRACAO_COM_MEDIDA.match(frase, m.end())
                    and _intimacao_de_praxe(frase, m.start(), m.end())):
                continue
            yield i, m.start()
        for padrao in (_RE_FRACAO_PERCENTUAL, _RE_FRACAO_ORDINARIA, _RE_FRACAO_DECLARADA):
            for m in padrao.finditer(frase):
                partes = m.groupdict()
                if partes.get("num") and not 0 < int(partes["num"]) < int(partes["den"]) <= 100:
                    continue
                antes = frase[max(0, m.start() - 70):m.start()]
                if _negado(frase, m.start()) or _RE_PERCENTUAL_ANTES.search(antes):
                    continue
                # "leilão de 50% do imóvel, formado por pasto": o que se descreve é o imóvel
                colada = padrao is not _RE_FRACAO_DECLARADA and (_RE_VENDA_COLADA_A_FRACAO.search(antes) or _RE_ROTULO_DO_BEM.search(antes)
                                                                 and not re.match(r"\s+(?:e|esta|sao|em|de)\b", frase[m.end():m.end() + 8]))
                if not colada and _RE_PERCENTUAL_DEPOIS.match(frase, m.end()) and not _RE_FRACAO_VENDIDA_DEPOIS.match(frase, m.end()):
                    continue
                if padrao is not _RE_FRACAO_DECLARADA and _fracao_mede_outra_coisa(frase, m):
                    continue
                yield i, m.start()


def _afirma_em(frases: list[str], padrao: re.Pattern[str]) -> Iterator[tuple[int, str, re.Match[str]]]:
    for i, frase in enumerate(frases):
        for _, m in _afirmacoes([frase], padrao):
            yield i, frase, m


def _le_direitos_possessorios(frases: list[str]) -> Mencoes:
    for i, frase, m in _afirma_em(frases, _RE_DIREITOS):
        if "preferencia" not in frase[max(0, m.start() - 20):m.end()]:
            yield i, m.start()
    for i, frase, m in _afirma_em(frases, _RE_CESSAO):
        if not na_frase(_RE_CESSAO_VEDADA, frase):
            yield i, m.start()
    for i, _, m in _afirma_em(frases, _RE_POSSE):
        yield i, m.start()


def _respondida_que_nao(frases: list[str], i: int) -> bool:
    return i + 1 < len(frases) and bool(_RE_RESPOSTA_NEGADA.match(frases[i + 1]))


def _baixa_perguntada(frases: list[str], i: int) -> bool:
    """"As hipotecas foram quitadas? Não.": quem pergunta pela baixa e ouve que não ficou sabendo que o gravame está de pé."""
    return pergunta_pela_baixa(frases[i]) and i + 1 < len(frases) and bool(_RE_RESPONDE_NAO.match(frases[i + 1]))


def _sem_resposta_negativa(frases: list[str], i: int) -> bool:
    """A frase seguinte não responde "Não" ao que esta pergunta ("Há usufruto sobre o imóvel? Não.")."""
    return not _respondida_que_nao(frases, i) or pergunta_pela_baixa(frases[i])


def _usufruto_extinto(frases: list[str]) -> bool:
    """O texto dá o usufruto por extinto? A extinção pedida, negada, por averbar ou só perguntada não conta."""
    for i, frase in enumerate(frases):
        for m in _RE_USUFRUTO_EXTINTO.finditer(frase):
            if m.group(0).startswith(("livre", "sem")):
                return not _baixa_perguntada(frases, i)
            if not (_RE_FIM_POR_ACONTECER.search(frase[max(0, m.start() - 70):m.start()]) or _baixa_perguntada(frases, i)
                    or re.match(r"[^.;]{0,40}?\b(?:indefer|negad|rejeit|pendente|nao\s+(?:foi|averb))", frase[m.end():m.end() + 60])
                    or _RE_CAMPO_DO_SINAL_NEGADO.match(frase, m.end()) or _fim_em_duvida(frases, i, m)):
                return True
    return False


def _fim_em_duvida(frases: list[str], i: int, m: re.Match[str]) -> bool:
    """O fim do usufruto dito em ``m`` foi revertido, é provisório, pende de recurso ou só alcança parte dele?"""
    return (any(duvida_do_cancelamento(frases[i], d) for d in _RE_DESFAZ.finditer(frases[i], m.start(), m.end()))
            or i + 1 < len(frases) and decisao_que_caiu(frases[i + 1]))


def _usufruto_na_lista_da_lei(frase: str, palavra: int, fim: int) -> bool:
    """O usufruto só está na enumeração dos direitos reais cujo titular se manda intimar?"""
    antes = frase[max(0, palavra - 160):palavra]
    if _RE_USUFRUTO_NA_LISTA_DA_LEI.match(frase, fim):
        return True
    if re.match(r"[^.;]{0,60}?(?:\bem\s+favor\b|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d|\b(?:registrad|averbad|vitalici|reservad|instituid))", frase[fim:fim + 90]):
        return False
    return bool(_RE_LISTA_DA_LEI_ANTES.search(antes) or _RE_TITULAR_DO_DIREITO.search(antes) and na_frase(_RE_INTIMA, frase))


def _le_nua_propriedade(frases: list[str]) -> Mencoes:
    if _usufruto_extinto(frases):
        return
    for padrao in (_RE_NUA, _RE_USUFRUTO):
        for i, frase, m in _afirma_em(frases, padrao):
            papel = re.match(r"(?:nu[\s-]+proprietari|usufrutuari)", m.group(0))
            if (_RE_HIPOTESE_DEPOIS.match(frase, m.end()) or _RE_CAMPO_DO_SINAL_NEGADO.match(frase, m.end())
                    or papel and _intimacao_de_praxe(frase, m.start(), m.end())):
                continue
            if _sem_resposta_negativa(frases, i):
                yield i, m.start()
    for i, frase in enumerate(frases):
        if "usufruto" not in frase:
            continue
        for m in _RE_USUFRUTO_POR_CANCELAR.finditer(frase):
            yield i, m.start()
        for m in _RE_USUFRUTO_EXTINTO.finditer(frase):  # "cancelado o usufruto por liminar": ele continua
            if not m.group(0).startswith(("livre", "sem")) and _fim_em_duvida(frases, i, m):
                yield i, m.start() + m.group(0).index("usufruto")
        if _baixa_perguntada(frases, i):
            yield i, frase.index("usufruto")  # "O usufruto foi extinto? Não."
        for m in _RE_USUFRUTO_SECO.finditer(frase):
            if m.group("solto") and not re.match(r"\s*usufruto\s*(?:$|[:|(\-])", m.group(0)) and not na_frase(_RE_ROL_DE_ONUS, frase):
                continue
            if m.group("solto") and _usufruto_de_desfrute(frase, frase.index("usufruto", m.start())):
                continue  # "para lazer, usufruto e descanso, com matrícula própria"
            palavra = frase.index("usufruto", m.start())
            fim = palavra + len("usufruto")
            # a negação se mede da palavra: em "não consta usufruto", o verbo faz parte do achado
            if (_desmentida(frase, palavra, fim) or _RE_CAMPO_DO_SINAL_NEGADO.match(frase, fim)
                    or _intimacao_de_praxe(frase, palavra, fim) or _usufruto_na_lista_da_lei(frase, palavra, fim)):
                continue
            if _sem_resposta_negativa(frases, i) and not (m.group("solto") and _rotulo_em_branco(frases, i)):
                yield i, palavra


# a célula ao lado do rótulo que só nega ou está em branco: "Usufruto | Inexistente", "Usufruto | N/A", "Usufruto | -"
_RE_CELULA_EM_BRANCO = _re(r"\W*(?:inexistente|negativ[oa]|nenhum[a]?|nada(?:\s+consta)?|n\s*/\s*a|-{1,3})\W*")
_RE_COLUNA_DA_BAIXA = _re(r"\b(?:cancel|baix|extin|quit|levant|liber|revog|vigen|vigor|ativ[oa]s?\b)\w*|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d")


def _rotulo_em_branco(frases: list[str], i: int) -> bool:
    """O rótulo está sozinho na célula, e a célula ao lado só nega ou está em branco? A coluna que pergunta pela baixa
    ("Cancelado?") e o ato na mesma linha ("R.4 | Usufruto | -") fazem da resposta outra coisa, e o sinal fica."""
    if frases[i].strip() != "usufruto" or i + 1 >= len(frases) or not _RE_CELULA_EM_BRANCO.fullmatch(frases[i + 1]):
        return False
    return not any(_RE_COLUNA_DA_BAIXA.search(f) for f in frases[max(0, i - 3):i])


# a enumeração que diz para que serve o imóvel: "para X, Y e", "área de X,", "destinado a X e"
_RE_ENUMERA_O_USO = _re(
    r"\b(?:para|(?:areas?|espacos?|loca(?:l|is)|opc(?:ao|oes)|ambientes?)\s+de|destinad[oa]s?\s+a[o]?)\s+(?:(?:[oa]|seu|sua)\s+)?"
    r"(?:[a-z]+(?:\s+[a-z]+)?\s*(?:,|\be\b)\s*){1,4}$")
_RE_GRAVAME_NA_LISTA = _re(r"\b(?:penhor|hipotec|arrest|sequestr|servid|indisponib|fiduci|clausul|onus|gravame|restric|garantia|constar|averb|registr)")


def _usufruto_de_desfrute(frase: str, palavra: int) -> bool:
    """"Lazer, usufruto e descanso": na enumeração ao lado de outra palavra de desfrute, é o uso comum da palavra. Depois do
    rótulo ("Ônus: usufruto e moradia") ou na célula da tabela, a palavra seguinte não a desfaz."""
    antes = frase[:palavra]
    if _RE_DESFRUTE_ANTES.search(antes):
        return True
    uso = _RE_ENUMERA_O_USO.search(antes[max(antes.rfind(":"), antes.rfind(";")) + 1:])
    if uso and not _RE_GRAVAME_NA_LISTA.search(uso.group(0)):
        return True  # "ideal para pescaria, usufruto e churrasco": a enumeração é a do que se faz no imóvel
    corrida = not antes.strip() or antes.rstrip().endswith(",")
    return corrida and bool(_RE_DESFRUTE_DEPOIS.match(frase, palavra + len("usufruto")))


def _arrendamento_possivel(frase: str, m: re.Match[str]) -> bool:
    """A frase fala da terra do vizinho, da região ou de um uso possível, e não de arrendamento do imóvel?"""
    antes = frase[max(0, m.start() - 160):m.start()]
    fim = frase.find(";", m.end(), m.end() + 100)
    contratado = _RE_ARRENDAMENTO_CONTRATADO.match(frase, m.end())
    # "terras da região de Atibaia com arrendamento para a usina": a região situa a terra, e o contrato é dela
    if contratado and re.search(r"\b(?:com|ha|tem|possui|sob|em|existe)\s+(?:um\s+|o\s+)?$", antes) and not _RE_TERRA_DO_VIZINHO.search(antes):
        return False
    if _RE_ARRENDAMENTO_ALHEIO.search(antes) and not re.match(r"[^.;]{0,40}?\bd[oa]\s+(?:referid\w+\s+)?imovel\b", frase[m.end():]):
        return True
    if _RE_ARRENDAMENTO_CONCRETO.search(frase, max(0, m.start() - 30), fim if fim >= 0 else m.end() + 100):
        return False
    regido = _RE_ARRENDAMENTO_POTENCIAL.search(antes)
    if regido:
        # "ótimo arrendamento com a Usina Exemplar" gaba o contrato; "ótimo para arrendamento" gaba a terra
        return not (contratado and re.fullmatch(r"(?:otim[oa]|excelente|bom|boa)s?\s+", regido.group(0)))
    if contratado and (not _RE_USO_POTENCIAL_DIRETO.search(antes) or re.search(r"\bcom\s+[ao]\s", contratado.group(0))):
        return False  # "opção de renda, arrendamento com usina pagando 40 toneladas por hectare"
    if not re.match(r"arrendamento|parceria|comodato", m.group(0)):
        return False  # "excelente fazenda arrendada a usina" e "o arrendatário" não são uso possível
    return bool(_RE_USO_POTENCIAL_DIRETO.search(antes) or _RE_REGIAO_DE_ARRENDAMENTO.search(antes)
                or _RE_ARRENDAMENTO_ESTIMADO.match(frase, m.end()))


def _le_arrendamento(frases: list[str]) -> Mencoes:
    for i, frase, m in _afirma_em(frases, _RE_ARRENDAMENTO):
        if (_arrendamento_possivel(frase, m) or _RE_HIPOTESE_DEPOIS.match(frase, m.end()) or nada_consta(frase, m.start(), m.end())
                or _RE_CAMPO_DO_SINAL_NEGADO.match(frase, m.end())):
            continue
        if re.match(r"(?:arrendatari|comodatari)", m.group(0)) and _intimacao_de_praxe(frase, m.start(), m.end()):
            continue
        if _sem_resposta_negativa(frases, i):
            yield i, m.start()


def _pago_pelo_comprador(oracao: str) -> Optional[int]:
    """Onde a oração diz que o débito citado nela será pago pelo comprador ("serão assumidos pelo arrematante")."""
    oracao = _RE_NAO_SAI_DO_PRECO.sub(_em_branco, oracao)
    for m in _RE_PAGO_PELO_COMPRADOR.finditer(oracao):
        # "serão pagos pelo arrematante os débitos de ITR em aberto"
        if (_RE_DEBITO_EM_SEGUIDA.match(oracao, m.end()) and not _RE_PAGO_E_OUTRA_COISA.search(oracao, 0, m.start())
                and not _RE_PAGO_E_DEVOLVIDO.match(oracao, m.end())):
            return m.start()
        debitos = [d for d in _RE_DEBITO.finditer(oracao, 0, m.start())
                   if not _RE_DEBITO_COMO_CADASTRO.search(oracao[max(0, d.start() - 40):d.start()])]
        entre = oracao[debitos[-1].end():m.start()] if debitos else ""
        # "os débitos de ITR e a comissão serão pagos pelo arrematante": o plural abrange os dois
        juntos = re.match(r"\w+os\b", m.group(0)) and not re.search(r"\bpel[oa]\b|\bsub[\s-]?rog|\bsendo\b", entre)
        if (debitos and not (_RE_PAGO_E_OUTRA_COISA_NO_PRECO if juntos else _RE_PAGO_E_OUTRA_COISA).search(entre)
                and not _RE_PAGO_E_DEVOLVIDO.match(oracao, m.end())):
            return m.start()
    return None


def _assume_hoje(oracao: str, pos: int) -> bool:
    """Depois do verbo no presente ("o arrematante paga", "assume", "responsável"), o objeto é o débito do imóvel?"""
    resto = oracao[pos:pos + 300]
    debito = _RE_DEBITO.search(resto)
    if not debito:
        return False
    entre = resto[:debito.start()]
    if _RE_DEBITO_JA_PAGO.match(resto, debito.end()):
        return False  # "assume o imóvel com os débitos de ITR quitados"
    if _RE_OBJETO_DIRETO.match(entre):
        return True
    return bool(_RE_SOMADO_AO_OBJETO.search(entre) and not _RE_OUTRA_ORACAO.search(entre) and not _RE_DEBITO_DE_OUTRO_DEPOIS.match(resto, debito.end()))


def _oracao_atribui_debito(oracao: str, anterior: str) -> Optional[int]:
    """Posição, na oração, da fórmula que põe o débito por conta do comprador; ``None`` se ela não o faz."""
    arca = next((m for m in islice(_RE_COMPRADOR_ARCA.finditer(oracao), 6) if not m.group("hoje") or _assume_hoje(oracao, m.end())), None)
    # "comissão por conta do arrematante, ..., e débitos de ITR por conta do arrematante": a fórmula junto do débito
    atribuicoes = list(islice(_RE_ATRIBUICAO.finditer(oracao), 8))
    junto = [m for m in atribuicoes if _RE_DEBITO.search(oracao, max(0, m.start() - 110), m.end() + 60)]
    atribuicao = (junto or atribuicoes or [None])[0]
    pago = None if atribuicao else _pago_pelo_comprador(oracao)
    if atribuicao:
        onde = atribuicao.start()
        alvo = oracao
        # "..., ficando a cargo do arrematante" e "ficando estes por conta" retomam o débito anterior
        retoma = _RE_RETOMADA.search(oracao) or _RE_ARCA_COM_ELES.match(oracao, atribuicao.end()) or (
            not oracao[atribuicao.end():].strip(" ,)") and "sub-rog" not in anterior and "subrog" not in anterior
        )
        if not _RE_DEBITO.search(alvo) and retoma:
            alvo = f"{anterior} {oracao}"
    elif pago is not None:
        onde = pago
        alvo = oracao
    elif arca:
        onde = arca.start()
        alvo = oracao[arca.end():]  # o débito precisa ser o objeto do verbo
        # "paga a comissão, e os débitos sub-rogam-se no preço": o débito é sujeito de outra oração
        primeiro = _RE_DEBITO.search(alvo)
        # "paga o lance e os débitos de ITR são quitados pelo juízo"
        if primeiro and re.search(r"\be\s+(?:os|as|eventuais)\s+$", alvo[:primeiro.start()]) and re.match(
                rf"[^.;,]{{0,50}}?\b(?:sao|serao|estao|foram|ficam|ficarao)\s+(?:\w+\s+)?(?:quitad|pag|satisfeit|abatid|descontad|sub[\s-]?rog)\w*(?![^.;]{{0,40}}?\b{_COMPRADOR})", alvo[primeiro.end():]):
            return None
        if primeiro and "," in alvo[:primeiro.start()] and _RE_SUB_ROGA.search(_RE_NAO_SAI_DO_PRECO.sub(" ", alvo)):
            return None
    else:
        return None
    if atribuicao and _RE_SO_VERIFICAR_DEPOIS.match(oracao, atribuicao.end()):
        return None  # "é de responsabilidade do arrematante a verificação dos débitos"
    achados = [m for m in _RE_DEBITO.finditer(alvo)
               if not _RE_DEBITO_COMO_CADASTRO.search(alvo[max(0, m.start() - 40):m.start()])]
    # "a verificação de eventuais débitos de IPTU é de responsabilidade do arrematante"
    if not arca and any(_RE_SO_VERIFICAR_ANTES.search(alvo[max(0, m.start() - 60):m.start()]) for m in achados):
        return None
    debitos = [m.group(0) for m in achados]
    # "não serão de responsabilidade do banco, e sim do arrematante": a negação é do outro
    e_dele = bool(atribuicao and atribuicao.group("sim"))
    if not debitos or not e_dele and _RE_DEBITO_NEGADO.search(_RE_NAO_SAI_DO_PRECO.sub(" ", oracao)):
        return None
    if all(d.startswith("tributo") for d in debitos) and _RE_TRIBUTO_DE_TRANSFERENCIA.search(oracao):
        return None
    if (_RE_DEBITO_FUTURO.search(oracao) or _RE_DEBITO_A_VENCER.search(oracao) and not _RE_NAO_SO_A_VENCER.search(f"{anterior} {oracao}")
            ) and not _RE_DEBITO_ANTIGO.search(oracao):
        return None
    return onde


def _em_branco(m: re.Match[str]) -> str:
    return " " * len(m.group(0))


def _le_debitos_arrematante(frases: list[str]) -> Mencoes:
    for i, frase in enumerate(frases):
        frase = _RE_RESSALVA_DE_PRAXE.sub(_em_branco, frase)
        excecao = _RE_EXCECAO.search(frase)
        if excecao:
            if _RE_EXCECAO_DAS_ANTIGAS.search(excecao.group(0)):
                continue  # na dúvida, não marca
            frase = frase[:excecao.start()]
        anterior, inicio = "", 0
        cortes = [(m.start(), m.end()) for m in _RE_ORACAO.finditer(frase)]
        for corte, proximo in cortes + [(len(frase), len(frase))]:
            oracao = frase[inicio:corte]
            onde = _oracao_atribui_debito(oracao, anterior)
            if onde is not None:
                # o débito citado logo antes abre o trecho; longe dele, vale a fórmula
                alvo = inicio + onde
                perto = [d.start() for d in _RE_DEBITO.finditer(frase, max(0, alvo - 110), alvo)]
                yield i, perto[0] if perto else alvo
            anterior, inicio = oracao, proximo


def _le_passivo_ambiental(frases: list[str], original: str) -> Mencoes:
    """``original`` é o texto das frases como foi escrito: "TAC" só vale em maiúsculas."""
    for i, frase in enumerate(frases):
        for _, m in _afirmacoes([frase], _RE_AMBIENTAL, lista=True):
            # "não houve a recuperação da área degradada", "recuperação: não iniciada" e "termo não cumprido" confirmam o dano
            dano = not m.group(0).startswith(("recupera", "termo"))
            if dano and _RE_AMBIENTAL_NEGADO.search(frase[max(0, m.start() - 110):m.start()]):
                continue
            if _RE_CAMPO_DO_SINAL_NEGADO.match(frase, m.end()) and (dano or not re.match(r"[^.;]{0,40}?\bnao\s+(?:houve|ocorre|(?:foi\s+|se\s+)?(?:constat|identific|detect|localiz|encontr))", frase[m.end():m.end() + 70])):
                continue
            if m.group(0).startswith("supress") and _RE_AMBIENTAL_PREVENCAO.search(frase[max(0, m.start() - 60):m.start()]):
                continue
            if m.group(0) == "desmatamento" and (_RE_AMBIENTAL_PREVENCAO.search(frase[max(0, m.start() - 60):m.start()])
                                                 or re.match(r"\s+zero\b", frase[m.end():m.end() + 8])):
                continue
            yield i, m.start()
        for m in _RE_RECUPERACAO_NAO_FEITA.finditer(frase):  # "não foi constatada a recuperação da área degradada"
            yield i, m.start("recuperacao")
        autuado = any(not _negado(frase, a.start()) for a in _RE_AUTUACAO.finditer(frase))
        for _, m in _afirmacoes([frase], _RE_ORGAO_AMBIENTAL, lista=True):
            if autuado:
                yield i, m.start()
    for m in _RE_TAC.finditer(original):
        trecho = sem_acento(original[max(0, m.start() - 70):m.start()])
        if not _RE_NEGACAO.search(trecho) and not _RE_HIPOTESE.search(trecho):
            yield 0, m.start() if len(frases) == 1 else 0


def _le_sem_georreferenciamento(frases: list[str]) -> Mencoes:
    for i, frase in enumerate(frases):
        for m in _RE_SEM_GEO.finditer(frase):
            if not na_frase(_RE_GEO_CONDICIONAL, frase) and not _hipotetico(frase, m.start()):
                yield i, m.start()


def _desmentida(frase: str, inicio: int, fim: int) -> bool:
    """A menção está negada, é só hipótese ou fórmula genérica.

    A negação atravessa enumerações ("livre de penhoras, hipotecas e indisponibilidades"), mas
    acaba quando começa outra afirmação.
    """
    antes = frase[max(0, inicio - 100):inicio]
    cortes = list(_RE_NOVA_AFIRMACAO.finditer(antes))
    if cortes:
        antes = antes[cortes[-1].start():]
    # "o executado não possui outros bens, indisponibilidade averbada na Av.7": o ato próprio depois da vírgula não é mais um negado
    com_ato = bool(re.search(r",\s*$", antes) and _RE_ATO_LOGO_DEPOIS.match(frase, fim))
    if not com_ato and _negado(antes, len(antes), 100, lista=True) or nada_consta(frase, inicio, fim):
        return True
    anterior = _RE_SE_PRONOME.sub(" ", frase[max(0, inicio - 300):inicio])
    if _hipotetico(anterior, len(anterior)):
        return True
    return bool(_RE_NEGADO_DEPOIS.match(frase, fim) or _RE_HIPOTESE_DEPOIS.match(frase, fim))


def _limpeza_de_praxe(frase: str, palavra: int, fim: int) -> bool:
    """A palavra, no plural, fecha a lista genérica de gravames que o edital manda cancelar?

    Vale para a lista regida pela baixa ("a baixa de penhoras, hipotecas e indisponibilidades") e para a lista
    que será cancelada ("as penhoras, hipotecas e indisponibilidades serão canceladas"). Não vale quando a frase
    prende a lista a um gravame certo: ato, processo, registro feito ("averbadas na matrícula") ou contagem.
    """
    if not frase[palavra:fim].endswith("s") or _RE_ATO_OU_PROCESSO.search(frase, fim) or _RE_GRAVAME_CERTO_DEPOIS.match(frase, fim):
        return False
    antes = frase[max(0, palavra - 160):palavra]
    if _RE_GRAVAME_CONTADO_ANTES.search(antes):
        return False
    m = _RE_LIMPEZA_DE_PRAXE.search(antes)
    if m and _RE_GRAVAMES_NO_PLURAL.search(m.group()):
        return True
    return bool(_RE_LISTA_DE_GRAVAMES_ANTES.search(antes)) and bool(_RE_LIMPEZA_FUTURA_DEPOIS.match(frase, fim))


def _indisponibilidade_desfeita(frase: str, palavra: int, fim: int) -> bool:
    """O texto dá a indisponibilidade por cancelada, antes ou depois da palavra? O que está por fazer não conta."""
    if _RE_INDISP_QUE_FICA.search(frase, fim, fim + 200):
        return False
    m = _RE_INDISP_EXTINTA.match(frase, fim)
    if m and _baixa_afirmada(frase, m.start("feito")):
        return True
    antes = frase[max(0, palavra - 160):palavra]
    m = _RE_INDISP_DESFEITA_ANTES.search(antes)
    if not m:
        return False
    regente = antes[max(0, m.start() - 40):m.start()]
    if _RE_LIMPEZA_ANTES.search(antes) and frase[palavra:fim].endswith("s") and not _RE_ATO_OU_PROCESSO.search(frase, fim):
        return True
    if not _baixa_afirmada(frase, max(0, palavra - 160) + m.start()):
        return False
    if m.group("feito"):
        return not _RE_DESFAZIMENTO_POR_FAZER.search(regente)
    return bool(_RE_DESFAZIMENTO_FEITO.search(regente)) and not (
        _RE_DESFAZIMENTO_POR_FAZER.search(regente) or _RE_DESFAZIMENTO_POR_FAZER.search(frase, fim, fim + 120))


def indisponibilidade_afirmada(frase: str, palavra: int, fim: int) -> bool:
    """A menção em ``[palavra, fim)``, pelo substantivo ou pelo adjetivo, diz que os bens estão indisponíveis?

    Ficam fora a indisponibilidade de outra coisa (site, edital, financiamento, horário), a cancelada, a negada, a
    posta como hipótese, a consulta ao cadastro e a restrição a quem participa do leilão.
    """
    if na_frase(_RE_PARTICIPACAO_VEDADA, frase):
        return False
    depois = frase[fim:fim + 160]
    if not _RE_PALAVRA_INDISP.match(frase, palavra):  # o adjetivo
        no_momento = _RE_INDISPONIVEL_NO_MOMENTO.match(frase, fim)
        if no_momento and re.match(r"\s*(?:,\s*)?para\s+(?:a\s+|sua\s+)?(?:venda|alienac|oneracao|transferencia|transmiss|negociac|comercializac|registro|qualquer)", frase[fim:fim + 50]):
            no_momento = not _RE_INDISP_DECRETADA.search(depois)  # "indisponível para venda por ordem judicial"
        if (no_momento or _RE_BENS_EM_GERAL.match(frase, palavra) or re.search(r"\bnao\b", frase[palavra:fim])
                or re.search(r"\bnao\s+(?:esta\w*\s+|se\s+\w+\s+|foi\s+|foram\s+)?(?:[oa]s?\s+)?$", frase[max(0, palavra - 40):palavra])
                or re.search(r"\b(?:quem|licitantes?|arrematantes?|interessados?)\b[^.;]{0,40}$", frase[max(0, palavra - 60):palavra])):
            return False
        extinta = _RE_INDISP_EXTINTA.match(frase, fim)
        return not (extinta and _baixa_afirmada(frase, extinta.start("feito")) or _desmentida(frase, palavra, fim))
    antes = frase[max(0, palavra - 160):palavra]
    averbada = re.match(r"[^.;]{0,60}?\b(?:averbad|decretad|cnib\b)", depois)
    if (_RE_INDISP_DE_OUTRA_COISA.match(frase, palavra) and not averbada or _RE_OUTRA_COISA_ANTES.search(antes) and not _RE_INDISP_DECRETADA.search(depois)
            or _RE_INDISP_DESCARTAR_ANTES.search(antes) and not _RE_ATO_OU_PROCESSO.search(depois)):
        return False
    complemento = _RE_COMPLEMENTO.match(frase, palavra)
    if complemento and not _RE_BENS_E_DIREITOS.match(complemento.group("nome")) and not _RE_INDISP_DECRETADA.search(antes[-60:] + "|" + depois):
        return False  # "indisponibilidade de transporte público": nada a liga a um juízo ou à matrícula
    if _RE_DESFAZIMENTO_NEGADO.search(antes):
        return True  # "não consta o cancelamento da indisponibilidade"
    if _limpeza_de_praxe(frase, palavra, fim):
        return False
    return not (_indisponibilidade_desfeita(frase, palavra, fim) or _desmentida(frase, palavra, fim))


def indisponivel_sem_dizer_por_que(frase: str, palavra: int, fim: int) -> bool:
    """"Imóvel indisponível.", sem juízo, ato ou processo: pode ser só a situação do anúncio."""
    return (frase.endswith("indisponivel", palavra, fim) and not na_frase(_RE_INDISP_DECRETADA, frase)
            and not re.search(r"\b(?:torn|declar)\w+\b", frase[palavra:fim]))


def _le_indisponibilidade(frases: list[str]) -> Mencoes:
    for i, frase in enumerate(frases):
        for padrao in (_RE_PALAVRA_INDISP, _RE_INDISPONIVEL):
            for m in padrao.finditer(frase):
                if _baixa_perguntada(frases, i) or indisponibilidade_afirmada(frase, m.start(), m.end()) and _sem_resposta_negativa(frases, i):
                    yield i, m.start()


def _le_acao_pendente(frases: list[str]) -> Mencoes:
    for i, frase in enumerate(frases):
        for m in _RE_ACAO.finditer(frase):
            if (_RE_ACAO_DESCARTAR_ANTES.search(frase[max(0, m.start() - 160):m.start()])
                    or _RE_ACAO_DESCARTAR_DEPOIS.match(frase, m.end())
                    or _RE_ACAO_ENCERRADA.match(frase, m.end())):
                continue
            if not _desmentida(frase, m.start(), m.end()):
                yield i, m.start()


def _le_maior_area(frases: list[str]) -> Mencoes:
    for i, frase, m in ((i, f, m) for i, f in enumerate(frases) for m in _RE_MAIOR_AREA.finditer(f)):
        antes = frase[max(0, m.start() - 160):m.start()]
        if _hipotetico(frase, m.start()) or _RE_HIPOTESE_DEPOIS.match(frase, m.end()):
            continue
        if _RE_MAIOR_AREA_NEGADA.search(antes) or re.search(r"\banterior(?:es|mente)?\s*$", antes):
            continue  # "inscrição anterior em área maior": o cadastro atual já é do lote
        if "desmembra" in m.group(0) and _RE_DESMEMBRAR_POSSIVEL.search(antes):
            continue
        yield i, m.start()


def hipoteca_do_parcelamento(frase: str, palavra: int) -> bool:
    """A hipoteca em ``palavra`` é a garantia do lance parcelado?"""
    return bool(_RE_HIPOTECA_DO_BEM_COMPRADO.match(frase, palavra)
                and _RE_PARCELADO_COM.search(frase[max(0, palavra - 160):palavra]))


def _penhoras_multiplas(frases: list[str]) -> bool:
    """Várias penhoras, hipoteca ou outros credores. A indisponibilidade tem sinal próprio."""
    if any(True for _ in _afirmacoes(frases, _RE_PENHORAS_DECLARADAS, lista=True)):
        return True
    for i, frase in enumerate(frases):  # "As hipotecas foram quitadas? Não.", "O imóvel está livre de hipoteca? Não."
        if re.search(r"\bhipotecas?\b", frase) and _baixa_perguntada(frases, i):
            return True
    for i, frase in enumerate(frases):
        for m in _RE_GRAVAME_DE_TERCEIRO.finditer(frase):
            # a negação se mede do substantivo: em "não há hipoteca", o verbo faz parte do achado
            palavra = m.start() + max(m.group(0).find("hipotec"), m.group(0).find("credores"), 0)
            adjetivo = (hipoteca_do_parcelamento(frase, palavra) or "hipotecari" in m.group(0)
                        and _RE_GARANTIA_DO_PARCELAMENTO.search(frase[max(0, m.start() - 160):m.start()]))
            if _baixa_perguntada(frases, i):
                return True  # "A hipoteca registrada no R.3 foi quitada? Não."
            if not (_negado(frase, palavra, lista=True) and not negacao_da_baixa(frase, palavra) or _hipotetico(frase, m.start()) or adjetivo
                    or _gravame_extinto(frase, palavra, m.end()) or _RE_CAMPO_NEGADO.match(frase, m.end())
                    or i + 1 < len(frases) and _RE_RESPOSTA_NEGADA.match(frases[i + 1])):
                return True
    atos: set[str] = set()
    avulsas = 0
    for _, _, ato in _penhoras_contadas(frases):
        if ato:
            atos.add(ato)
        else:
            avulsas += 1
    return len(atos) + avulsas >= 3


def _baixa_afirmada(frase: str, pos: int) -> bool:
    """A palavra em ``pos`` ("cancelada", "quitada", "baixa") afirma que o gravame acabou?"""
    quitado = re.compile(r"\b(?:quitad[oa]s?|resgatad[oa]s?|liberad[oa]s?|quitou|liberou|quitacao)\b").match(frase, pos)
    if quitado:
        return not quitacao_em_duvida(frase, quitado)
    m = _RE_DESFAZ.match(frase, pos)
    return bool(m) and desfaz_mesmo(frase, m)


def _gravame_extinto(frase: str, palavra: int, fim: int) -> bool:
    """O texto dá o gravame por cancelado ou quitado? Não contam a promessa de baixa, o pedido, a quitação sem o
    cancelamento do registro e o cancelamento de outro gravame."""
    desde = max(0, palavra - 90)
    m = _RE_EXTINGUE_ANTES.search(frase[desde:palavra])
    if m and not _RE_NAO_EXTINGUE.search(frase[desde:desde + m.start()]) and _baixa_afirmada(frase, desde + m.start("extinto")):
        return True
    m = _RE_GRAVAME_EXTINTO.match(frase, fim)
    if not m or _RE_NAO_EXTINGUE.search(frase[fim:m.start("extinto")]) or not _baixa_afirmada(frase, m.start("extinto")):
        return False
    return m.group("extinto").endswith("s") or not _RE_OUTRO_GRAVAME.search(m.group("vao"))


def _penhoras_contadas(frases: list[str]) -> Iterator[tuple[int, int, str]]:
    """As penhoras que contam para o sinal: ``(frase, posição, número do ato ou vazio)``.

    Ficam fora a negada, a hipotética, a peça do processo ("auto de penhora") e a do próprio processo do leilão.
    """
    for i, frase in enumerate(frases):
        for _, m in _afirmacoes([frase], _RE_PENHORA, lista=True):
            antes = frase[max(0, m.start() - 80):m.start()]
            if _RE_PENHORA_PECA.search(antes) or _RE_PENHORA_PROPRIA.match(frase, m.end()):
                continue
            ato = _RE_ATO_MATRICULA.search(antes)
            yield i, m.start(), ato.group(1) if ato else ""


def _le_recurso_pendente(frases: list[str]) -> Mencoes:
    yield from _le_acao_pendente(frases)
    for i, frase in enumerate(frases):
        for m in _RE_RECURSO.finditer(frase):
            if _RE_RECURSO_DINHEIRO.match(m.group(0)):
                continue
            if m.group(0).startswith("sub") and _RE_BEM_SUB_JUDICE.search(frase[max(0, m.start() - 20):m.start()]):
                continue
            # a negação pode estar longe ("não consta recurso ou causa pendente de julgamento")
            dentro = re.search(r"(?:\bainda\s+)?\bnao\s+(?:foi\s+|foram\s+)?julgad\w+$", m.group(0))  # este "não" é o do recurso em aberto
            if _negado(frase, m.start(), 100, lista=True) or _negado(frase, m.end() - len(dentro.group(0) if dentro else ""), len(m.group(0)), lista=True):
                continue
            if re.search(r"\bnao\s+(?:se\s+|mais\s+)?$", frase[max(0, m.start() - 12):m.start()]) or _RE_CAMPO_DO_SINAL_NEGADO.match(frase, m.end()):
                continue  # "não aguarda julgamento de recurso", "Recurso pendente: não há"
            if not _hipotetico(frase, m.start()) and _sem_resposta_negativa(frases, i):
                yield i, m.start()


def _chacaras_do_imovel(frase: str, m: re.Match[str]) -> bool:
    """O condomínio de chácaras é o do imóvel, e não o do entorno nem um projeto possível?"""
    antes = frase[max(0, m.start() - 160):m.start()]
    if _RE_CHACARAS_DO_ENTORNO.search(antes):
        return False
    # "excelente chácara de recreio" gaba o imóvel; "ideal para chácara de recreio" fala de um uso possível
    return not (_RE_USO_POTENCIAL_DIRETO.search(antes) or re.search(r"\b(?:projeto\s+(?:de|para)\s+|para\s+)?(?:implantar|implantacao\s+de)\s+(?:um\s+|o\s+)?$", antes)
                or re.search(r"\b(?:para|ser|de)\s+$", antes) and _RE_ARRENDAMENTO_POTENCIAL.search(antes))


def _le_condominio_rural(frases: list[str], tipo: Optional[str]) -> Mencoes:
    for i, frase, m in _afirma_em(frases, _RE_CONDOMINIO_CHACARAS):
        if _chacaras_do_imovel(frase, m):
            yield i, m.start()
    if tipo == "chacara":
        for i, _, m in _afirma_em(frases, _RE_LOTE_DE_LOTEAMENTO):
            yield i, m.start()
    for i, frase, m in _afirma_em(frases, _RE_FRACAO_EM_CONDOMINIO):
        if not na_frase(_RE_CONDOMINIO_EDILICIO, frase):
            yield i, m.start()


def _le_sem_matricula(frases: list[str]) -> Mencoes:
    for i, frase in enumerate(frases):
        if _RE_MATRICULA_DE_LEILOEIRO.search(frase):
            continue
        for m in _RE_SEM_MATRICULA.finditer(frase):
            if not _hipotetico(frase, m.start()):
                yield i, m.start()


_LEITORES: dict[str, Callable[[list[str]], Mencoes]] = {
    "fracao_ideal": _le_fracao_ideal,
    "direitos_possessorios": _le_direitos_possessorios,
    "nua_propriedade": _le_nua_propriedade,
    "arrendamento": _le_arrendamento,
    "debitos_arrematante": _le_debitos_arrematante,
    "sem_georreferenciamento": _le_sem_georreferenciamento,
    "recurso_pendente": _le_recurso_pendente,
    "indisponibilidade": _le_indisponibilidade,
    "maior_area": _le_maior_area,
    "sem_matricula": _le_sem_matricula,
}


def mencoes_do_sinal(sinal: str, frases: list[str], original: str = "", tipo: Optional[str] = None) -> Mencoes:
    """``(frase, posição)`` de cada menção que afirma o sinal (menos o das penhoras, que depende do conjunto)."""
    if sinal == "passivo_ambiental":
        return _le_passivo_ambiental(frases, original)
    if sinal == "condominio_rural":
        return _le_condominio_rural(frases, tipo)
    return _LEITORES[sinal](frases)


def a_confirmar(sinal: str, frase: str, pos: int) -> bool:
    """A menção em ``pos`` afirma o risco por um caminho que admite outra leitura: a análise a dá como "A confirmar:"."""
    if sinal == "fracao_ideal":
        termo = _RE_FRACAO_TERMO.match(frase, pos)
        if termo:
            return (bool(_RE_TITULAR_DA_PARTE.search(frase[max(0, pos - 70):pos])) and not _pessoa_chamada_pelo_nome(frase, pos)
                    and not _RE_FRACAO_COM_MEDIDA.match(frase, termo.end()) and intimado_sem_nome(frase, pos, termo.end()))
        m = _RE_FRACAO_PERCENTUAL.match(frase, pos) or _RE_FRACAO_ORDINARIA.match(frase, pos)
        antes = frase[max(0, pos - 90):pos]
        preco = m and _RE_FRACAO_DO_PRECO.search(antes[max(antes.rfind(","), antes.rfind(";")) + 1:])
        return bool(preco) and not re.search(r"\bda\s+$", antes) and not _RE_FRACAO_VENDIDA_DEPOIS.match(frase, m.end())
    if sinal == "nua_propriedade" and frase.startswith("usufruto", pos):
        # "não consta o cancelamento do usufruto", sem dizer de quem é nem em que ato está
        for m in _RE_USUFRUTO_POR_CANCELAR.finditer(frase, max(0, pos - 160)):
            if m.end() == pos + len("usufruto") and not _RE_USUFRUTO_CONCRETO.match(frase, m.end()):
                return True
        if _RE_CAMPO_SEM_RESPOSTA.match(frase, pos + len("usufruto")) or _usufruto_em_rol_fraco(frase, pos):
            return True
    if sinal in ("arrendamento", "nua_propriedade"):
        papel = _RE_PAPEL_INTIMADO.match(frase, pos)
        return bool(papel) and intimado_sem_nome(frase, pos, papel.end())
    return False


# "Usufruto: não informado", "Usufruto: a verificar": o campo não diz se há
_RE_CAMPO_SEM_RESPOSTA = _re(
    r"(?:\s+(?:sobre|d[eo]|n[oa])\s+(?:[oa]\s+)?\w+){0,2}\s*[:\-(]\s*(?:resposta\s*:\s*)?(?:nao\s+(?:(?:foi|consta|ha)\s+)?(?:informad|informac|declarad|verificad|consultad|apurad|pesquisad|possivel)|"
    r"sem\s+informac|a\s+(?:verificar|apurar|confirmar|conferir|consultar)|desconhecid|ignorad|nao\s+(?:se\s+)?sabe|\?)")
# o que faz do rol um rol de ônus: o rótulo, outro gravame, o ato, o titular. "Matrícula", "registrada" e "averbada" todo anúncio traz
_RE_ROL_FORTE = _re(
    r"\b(?:onus|gravames?|restric(?:ao|oes)|penhoras?|hipotec\w+|arrestos?|sequestros?|servid(?:ao|oes)|indisponibilidades?|alienacao\s+fiduciaria|clausulas?|"
    r"inalienab\w+|impenhorab\w+|incomunicab\w+|nua[\s-]propriedade|doac\w+|doador\w*|vitalici\w+|usufrutuari\w+|em\s+favor)\b|(?<![a-z0-9])(?:r|av)\s*[.\-]\s*\d")


def _usufruto_em_rol_fraco(frase: str, pos: int) -> bool:
    """"Sítio com matrícula, cavalgadas, usufruto e trilhas": solto no meio da enumeração, sem rótulo de ônus, gravame vizinho,
    ato nem titular na frase. Pode ser o direito real ou o uso comum da palavra."""
    return (frase[:pos].rstrip().endswith(",") and bool(re.match(r"\s*(?:,|e\b)", frase[pos + len("usufruto"):]))
            and not na_frase(_RE_ROL_FORTE, frase))


_RE_PAPEL_INTIMADO = _re(r"(?:nu[\s-]+proprietari|usufrutuari|arrendatari|comodatari)[oa]s?\b")


def _afirma_o_sinal(sinal: str, frases: list[str], original: str = "", tipo: Optional[str] = None) -> bool:
    if sinal == "penhoras_multiplas":
        return _penhoras_multiplas(frases)
    if sinal == "debitos_arrematante":  # o débito é sujeito de oração própria, e não item de lista negada
        return next(mencoes_do_sinal(sinal, frases), None) is not None
    return any(not negado_em_lista(frases[i], pos) for i, pos in mencoes_do_sinal(sinal, frases, original, tipo))


def _indisponibilidade(frases: list[str]) -> bool:
    return _afirma_o_sinal("indisponibilidade", frases)


def _maior_area(frases: list[str]) -> bool:
    return _afirma_o_sinal("maior_area", frases)


_SINAIS_DO_TEXTO = (*_LEITORES, "penhoras_multiplas", "passivo_ambiental", "condominio_rural")

# sinais recalculados a partir dos campos do imóvel, nunca herdados de uma leitura anterior
_SINAIS_DERIVADOS = frozenset({"ocupado", "preco_vil_risco", "area_abaixo_fmp"})


def detectar_sinais(titulo: str, descricao: str = "", tipo: Optional[str] = None) -> list[str]:
    """Sinais de atenção que saem só do texto (na ordem de ``modelo.SINAIS``).

    São os de :func:`sinais_lidos` mais os que só a leitura anterior acende (piso de segurança, ``garimpo.piso``).
    """
    return _piso.sinais_do_anuncio(sinais_lidos(titulo, descricao, tipo), titulo, descricao, tipo)


def sinais_lidos(titulo: str, descricao: str = "", tipo: Optional[str] = None) -> list[str]:
    """A leitura deste módulo, sem o piso (na ordem de ``modelo.SINAIS``).

    Não inclui ``ocupado``, ``preco_vil_risco`` nem ``area_abaixo_fmp``, que dependem de
    campos do imóvel. ``sem_matricula`` aqui só diz que o texto declara a falta.
    """
    original = " . ".join(t for t in (titulo, descricao) if t)
    frases = _frases(_normalizar(titulo, descricao))
    achados = {sinal for sinal in _SINAIS_DO_TEXTO if _afirma_o_sinal(sinal, frases, original, tipo)}
    return [s for s in SINAIS if s in achados]


# --------------------------------------------------------------------------- #
# Origem de cada sinal (o trecho que o app mostra)
# --------------------------------------------------------------------------- #

# termo em torno do qual a frase longa é recortada
_ANCORAS: dict[str, tuple[re.Pattern[str], ...]] = {
    "fracao_ideal": (_RE_FRACAO_TERMO, _RE_FRACAO_PERCENTUAL, _RE_FRACAO_ORDINARIA, _RE_FRACAO_DECLARADA),
    "direitos_possessorios": (_RE_DIREITOS, _RE_CESSAO, _RE_POSSE),
    "nua_propriedade": (_RE_NUA, _RE_USUFRUTO, _RE_USUFRUTO_SECO),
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
    "indisponibilidade": (_RE_PALAVRA_INDISP, _RE_INDISPONIVEL),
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
    return (sinal in _SINAIS_DO_TEXTO) and _afirma_o_sinal(sinal, [frase], original, tipo)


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
    fundam = [] if sinal in ("ocupado", "penhoras_multiplas") else list(islice(mencoes_do_sinal(sinal, [frase], original, tipo), 8))
    # primeiro as menções que fundaram o sinal; depois, tudo o que os padrões dele acham
    posicoes = list(dict.fromkeys([p for _, p in fundam] + _ancoras(sinal, frase)[:8])) or [0]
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
    if sinal == "penhoras_multiplas":
        # várias penhoras em frases separadas: a primeira das que a regra contou, e não a do próprio processo
        contada = next(_penhoras_contadas([frase for _, frase in frases]), None)
        if contada:
            return _recorte(frases[contada[0]][0], contada[1])
    # sinais que só saem do conjunto: a primeira menção
    padroes = _ANCORAS_DE_MENCAO.get(sinal) or _ANCORAS.get(sinal, ())
    for original, frase in frases:
        achados = [m.start() for padrao in padroes if (m := padrao.search(frase))]
        if achados and not _negado(frase, min(achados)):
            return _recorte(original, min(achados))
    return None


def trechos_dos_sinais(sinais: list[str], titulo: str, descricao: str = "",
                       tipo: Optional[str] = None) -> dict[str, str]:
    """``{sinal: trecho do anúncio}`` para os sinais que o título ou a descrição explicam.

    O sinal que só a leitura anterior acende (piso de segurança) fica com o trecho que ela aponta.
    """
    frases = _frases_com_original(titulo, descricao)
    achados = ((s, _trecho_do_texto(s, frases, tipo)) for s in sinais)
    trechos = {s: trecho for s, trecho in achados if trecho}
    return _piso.trechos_do_anuncio(trechos, sinais, titulo, descricao, tipo)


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
