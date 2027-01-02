"""Terceira rodada da leitura de sinais: os alarmes falsos que a segunda revisão achou, e as vizinhas que têm de acender.

Casos sintéticos, com nomes fictícios. Cada lista traz, ao lado das palavras que o código conhece, outras que ele não
conhece: o que decide é a forma da frase (a enumeração do uso, a célula ao lado do rótulo, o título dito a seguir).
"""
import pytest

from garimpo.dd.extrair import extrair
from garimpo.dd.pdf import ler_texto
from test_dd_motor import EDITAL_LIMPO, documento, imovel, por_id, rodar, semaforo
from test_dd_residuais_gravames import analise
from test_verif3_sinais import SITIO, coletor, do_anuncio

# "usufruto" no sentido comum, numa enumeração do que se faz no imóvel, mesmo com "matrícula" ou "registrada" na frase
USUFRUTO_DE_LAZER = [
    "Linda chácara para descanso, usufruto e lazer, com matrícula própria.",
    "Sítio com matrícula 12.345, área de lazer, usufruto e descanso.",
    "Chácara registrada, ideal para lazer, usufruto e descanso da família.",
    "Imóvel com matrícula e escritura, perfeito para moradia, usufruto e investimento.",
    "Sem ônus e com matrícula, próprio para lazer, usufruto e descanso.",
    "Casa averbada, área de lazer, usufruto e descanso.",
    "Sítio registrado, ótimo para pescaria, usufruto e churrasco.",
    "Chácara com matrícula, destinada a cavalgadas, usufruto e contemplação.",
    "Propriedade averbada, espaço de convívio, usufruto e sossego.",
    "Ideal para veraneio, usufruto e eventos, com matrícula individualizada.",
]
# o usufruto do rol de ônus: o rótulo, o gravame vizinho ou o ato dizem que é o direito real
USUFRUTO_NO_ROL = [
    "Ônus: usufruto.",
    "Ônus: penhora, usufruto e hipoteca.",
    "Matrícula com penhora, usufruto e hipoteca.",
    "Ônus: usufruto e moradia em favor de Maria da Silva Fictícia.",
    "Gravames: usufruto, lazer não há.",
    "Consta direito de moradia, usufruto e habitação em favor da genitora.",
    "Averbação para constar penhora, usufruto e hipoteca.",
    "Consta usufruto vitalício registrado no R.4, área de lazer e descanso.",
    "Usufruto: vitalício, em favor de Maria da Silva Fictícia.",
    "Usufruto (R.4)",
    "Usufruto - R.4.",
]
# o campo respondido com a negativa ou deixado em branco, também na tabela e entre parênteses
CAMPO_NEGADO = [
    "Usufruto | Não",
    "Usufruto | Não há",
    "Usufruto | Nada consta",
    "Usufruto | Inexistente",
    "Usufruto | N/A",
    "Usufruto | -",
    "Usufruto (não)",
    "Usufruto (nada consta)",
    "Usufruto: N/A",
    "Usufruto: -",
    "Hipoteca | Não | Usufruto | Não | Penhora | Sim",
    "Penhoras | Não | Usufruto | Não | Arrendamento | Não",
    "Indisponibilidade | Não | Usufruto | Não",
    "Usufruto: 0",
    "Usufruto: livre.",
    "Usufruto: isento",
]
# o campo que não diz se há, e o usufruto solto numa enumeração sem rótulo de ônus, gravame vizinho, ato nem titular
USUFRUTO_A_CONFIRMAR = [
    "Usufruto: não informado",
    "Usufruto: a verificar",
    "Usufruto: sem informação",
    "Usufruto (não consultado)",
    "Sítio com matrícula, cavalgadas, usufruto e trilhas.",
    "Chácara registrada, pescaria, usufruto e churrasco garantidos.",
]
# o mesmo lugar na frase, com o que faz dele um gravame
USUFRUTO_AFIRMADO_NO_ROL = [
    "Sítio com matrícula, penhora, usufruto e trilhas.",
    "Sítio com matrícula, cavalgadas, usufruto e trilhas, conforme R.4.",
    "Chácara registrada, pescaria, usufruto e churrasco em favor de Maria da Silva Fictícia.",
    "Usufruto: 0,5 do imóvel em favor da mãe do executado.",
]
# o campo afirmado, ou a negativa que fala de outra coisa
CAMPO_AFIRMADO = [
    "Usufruto | Sim",
    "Usufruto | Sim | Hipoteca | Não",
    "Usufruto | vitalício",
    "Usufruto | Não foi cancelado",
    "Usufruto | Não consta cancelamento",
    "Usufruto (não cancelado)",
    "Usufruto: R.4, em favor da mãe do executado.",
]
# na tabela, o "não" que responde a outra coluna: a análise continua a acusar
TABELA_EM_QUE_O_NAO_E_DE_OUTRA_COLUNA = [
    "R.4 | Usufruto | Não",
    "Gravame | Cancelado? | Usufruto | Não",
    "Gravame | Baixa | Usufruto | Inexistente",
    "Usufruto | Não | vitalício, em favor de Maria da Silva Fictícia",
    "Usufruto vitalício em favor da mãe do executado | Não",
]
POSSE_COM_TITULO_A_SEGUIR = [
    "Imóvel de posse. Matrícula nº 12.345 do Registro de Imóveis de Atibaia, em nome do executado.",
    "Imóvel rural de posse. Matrícula 12.345, com escritura registrada.",
    "Terreno de posse. Escritura pública lavrada em 2010.",
]
POSSE_SEM_TITULO = [
    "Imóvel de posse.",
    "Imóvel de posse. Não há matrícula.",
    "Imóvel de posse. Matrícula inexistente.",
    "Imóvel de posse. Matrícula em nome de terceiro, sem registro da cessão.",
    "Imóvel de posse. Matrícula da área maior nº 5.000, em nome de terceiro.",
    "Imóvel de posse. O executado não tem escritura.",
    "Imóvel de posse. Escritura de cessão de direitos possessórios lavrada em 2010.",
    "Imóvel de posse, com contrato de gaveta. Área de 5 hectares.",
]


@pytest.mark.parametrize("texto", USUFRUTO_DE_LAZER + CAMPO_NEGADO)
def test_usufruto_que_nao_e_gravame_fica_calado_nas_tres_leituras(texto):
    assert "nua_propriedade" not in coletor(SITIO + texto)
    assert "nua_propriedade" not in por_id(do_anuncio(SITIO + texto))
    assert "nua_propriedade" not in por_id(analise(edital=texto))


@pytest.mark.parametrize("texto", USUFRUTO_DE_LAZER)
def test_lazer_com_usufruto_nao_tira_o_imovel_limpo_do_verde(texto):
    assert semaforo(do_anuncio(SITIO + texto, coletor(SITIO + texto))) == "verde"


@pytest.mark.parametrize("texto", USUFRUTO_NO_ROL + CAMPO_AFIRMADO)
def test_usufruto_do_rol_acende_nas_tres_leituras(texto):
    assert "nua_propriedade" in coletor(SITIO + texto)
    assert "nua_propriedade" in por_id(do_anuncio(SITIO + texto))
    assert "nua_propriedade" in por_id(analise(edital=texto))


@pytest.mark.parametrize("texto", TABELA_EM_QUE_O_NAO_E_DE_OUTRA_COLUNA)
def test_nao_de_outra_coluna_nao_cala_o_usufruto_na_analise(texto):
    assert "nua_propriedade" in por_id(do_anuncio(SITIO + texto))
    assert "nua_propriedade" in por_id(analise(edital=texto))


@pytest.mark.parametrize("texto", POSSE_COM_TITULO_A_SEGUIR)
def test_posse_com_o_titulo_na_frase_seguinte_sai_a_confirmar(texto):
    assert "direitos_possessorios" in coletor(SITIO + texto)
    for r in (do_anuncio(SITIO + texto), analise(edital=texto)):
        assert por_id(r)["direitos_possessorios"]["titulo"].startswith("A confirmar:")


@pytest.mark.parametrize("texto", POSSE_SEM_TITULO)
def test_posse_sem_titulo_a_seguir_e_afirmada(texto):
    assert "direitos_possessorios" in coletor(SITIO + texto)
    for r in (do_anuncio(SITIO + texto), analise(edital=texto)):
        assert not por_id(r)["direitos_possessorios"]["titulo"].startswith("A confirmar:")


def _certeza_no_edital(texto):
    return extrair(ler_texto(EDITAL_LIMPO + "\n" + texto + "\n"), "edital").certeza_sinais.get("nua_propriedade")


def _titulo_so_com_o_edital(texto):
    """Sem a matrícula ao lado: com ela, todo usufruto que só o edital diz já sai "A confirmar:"."""
    return por_id(rodar(imovel(), docs=[documento("edital", EDITAL_LIMPO + "\n" + texto + "\n")]))["nua_propriedade"]["titulo"]


@pytest.mark.parametrize("texto", USUFRUTO_A_CONFIRMAR)
def test_usufruto_que_admite_outra_leitura_sai_a_confirmar(texto):
    assert "nua_propriedade" in coletor(SITIO + texto)
    assert _certeza_no_edital(texto) == "baixa"
    assert _titulo_so_com_o_edital(texto).startswith("A confirmar:")


@pytest.mark.parametrize("texto", USUFRUTO_AFIRMADO_NO_ROL)
def test_usufruto_com_gravame_vizinho_ato_ou_titular_e_afirmado(texto):
    assert "nua_propriedade" in coletor(SITIO + texto)
    assert _certeza_no_edital(texto) == "alta"
    assert not _titulo_so_com_o_edital(texto).startswith("A confirmar:")


# a cláusula de praxe da venda extrajudicial: a hipótese ("eventuais", "havendo", "caso existam") abre uma enumeração longa,
# e a fórmula que põe tudo por conta do comprador só vem no fim, junto de outro item da lista
DEBITOS_EVENTUAIS_DO_COMPRADOR = [
    "Eventuais débitos de IPTU, taxas de condomínio, tarifas e encargos de serviços públicos, bem como quaisquer tributos, "
    "multas, encargos legais, custos de desocupação e regularizações, correrão integralmente por conta do arrematante, "
    "sem direito a reembolso.",
    "Eventuais débitos de IPTU, taxas de condomínio, tarifas e encargos de serviços públicos, bem como quaisquer tributos, "
    "multas, encargos legais, custos de desocupação, regularizações urbanísticas, fiscais, ambientais, registrárias e todas "
    "as demais providências necessárias à plena regularização do imóvel, correrão integralmente por conta do arrematante, "
    "sem direito a reembolso.",
    "Eventuais débitos de ITR, contribuições, taxas e tarifas de serviços públicos, bem como quaisquer tributos e multas "
    "incidentes sobre o imóvel, ficarão a cargo do comprador.",
    "Havendo débitos de condomínio, energia e água, bem como tributos e multas de qualquer natureza, serão eles de "
    "responsabilidade exclusiva do arrematante.",
    "Caso existam débitos de IPTU, taxas municipais e contribuições de melhoria, assim como quaisquer tributos em atraso, "
    "correrão por conta do adquirente.",
    "Eventuais débitos de IPTU e ITR, taxas, contribuições, tarifas de água, esgoto e energia elétrica, bem como quaisquer "
    "tributos, multas e encargos, ainda que anteriores à arrematação, serão de responsabilidade do arrematante.",
]
# a mesma enumeração, quando o débito não fica com o comprador
DEBITOS_EVENTUAIS_DE_OUTRO = [
    "Eventuais débitos de IPTU, taxas de condomínio e quaisquer tributos sub-rogam-se no preço da arrematação, nos termos "
    "do art. 130, parágrafo único, do CTN.",
    "Havendo débitos de IPTU, taxas e tributos, estes serão pagos com o produto da arrematação.",
    "Eventuais débitos de condomínio, tributos e multas anteriores à arrematação serão de responsabilidade do vendedor.",
    "Eventuais débitos de IPTU, taxas e tributos serão quitados pelo banco vendedor até a data da escritura, sem ônus para "
    "o arrematante.",
    "A verificação de eventuais débitos de IPTU, taxas, tributos e multas é de responsabilidade do arrematante.",
]


@pytest.mark.parametrize("texto", DEBITOS_EVENTUAIS_DO_COMPRADOR)
def test_debitos_eventuais_por_conta_do_comprador_saem_a_confirmar(texto):
    """Sem o piso: a leitura atual, sozinha, não pode perder a cláusula no meio da enumeração."""
    assert "debitos_arrematante" in coletor(SITIO + texto)
    assert extrair(ler_texto(EDITAL_LIMPO + "\n" + texto + "\n"), "edital").certeza_sinais.get("debitos_arrematante") == "baixa"
    for r in (do_anuncio(SITIO + texto), rodar(imovel(), docs=[documento("edital", EDITAL_LIMPO + "\n" + texto + "\n")])):
        assert por_id(r)["debitos_arrematante"]["titulo"].startswith("A confirmar:")


@pytest.mark.parametrize("texto", DEBITOS_EVENTUAIS_DE_OUTRO)
def test_debitos_eventuais_que_nao_ficam_com_o_comprador_nao_acendem(texto):
    assert "debitos_arrematante" not in coletor(SITIO + texto)
    assert "debitos_arrematante" not in por_id(do_anuncio(SITIO + texto))
    assert "debitos_arrematante" not in por_id(rodar(imovel(), docs=[documento("edital", EDITAL_LIMPO + "\n" + texto + "\n")]))
