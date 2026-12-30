"""Testes de garimpo.classificar, com um conjunto rotulado de anúncios."""
from __future__ import annotations

import pytest

from garimpo.classificar import Classificacao, classificar, e_rural
from garimpo.modelo import TIPOS

# (título, descrição, tipo esperado)
FAZENDAS = [
    ("Fazenda com 155,7181 hectares em Mirandópolis/SP", "", "fazenda"),
    ("FAZENDA SANTA RITA - 320 HA", "PASTAGEM, CURRAL E CASA SEDE", "fazenda"),
    ("FAZENDA NO MUNICIPIO DE ITAPEVA", "", "fazenda"),
    ("Faz. Boa Vista, 48 alqueires", "", "fazenda"),
    ("faz. sao joao com canavial", "", "fazenda"),
    ("50% da Fazenda Primavera", "Imóvel cadastrado no INCRA, com área de 200 ha.", "fazenda"),
    ("Parte ideal de fazenda", "lavoura de café e eucalipto", "fazenda"),
    ("Imóvel Rural", "Imóvel rural denominado Fazenda Paraíso, com 90 hectares.", "fazenda"),
    ("Fazenda Cachoeira - Gleba 1 - Bairro dos Mineiros", "área de 214,5994ha", "fazenda"),
    ("Fazendas em Avaré", "", "fazenda"),
    ("Fazenda com haras e 2 casas", "", "fazenda"),
    ("Lote 3 - Fazenda Três Irmãos", "Matrícula 123. Zona rural.", "fazenda"),
]
SITIOS = [
    ("Sítio com 12,10 hectares", "", "sitio"),
    ("SITIO EM SOCORRO/SP COM NASCENTE", "", "sitio"),
    ("Sít. Santo Antônio, 3 alqueires", "", "sitio"),
    ("sitio boa esperanca", "casa de morada, curral e pomar", "sitio"),
    ("Chácara / Sítio", "", "sitio"),
    ("Parte ideal sobre Sítio c/ 27,40 hectares", "", "sitio"),
    ("Sítio no bairro dos Pires", "", "sitio"),
    ("Imóvel rural em Atibaia", "denominado Sítio Recanto, com 5 ha", "sitio"),
    ("Gleba de terras com 4,33ha denominada Sítio São Sebastião", "", "sitio"),
    ("Estância Aurora - imóvel rural", "", "sitio"),
    ("Granja com 3 galpões em Bastos", "zona rural", "sitio"),
    ("TERRENO RURAL - SITIO PALMEIRINHA COM ÁREA TOTAL DE 6,09Ha", "", "sitio"),
    ("Sítio na Fazenda Velha", "", "sitio"),
]
CHACARAS = [
    ("Chácara 620 m² em Terreno de 1.340 m²", "", "chacara"),
    ("CHACARA EM IBIUNA COM PISCINA", "", "chacara"),
    ("Chác. Santa Luzia - 2.000 m²", "", "chacara"),
    ("Chácara c/ 9,9353 hectares", "", "chacara"),
    ("Chácara com 1.257m² no distrito de Artemis", "", "chacara"),
    ("(10%) Chácara, A.T. 1.530m² (Direitos)", "", "chacara"),
    ("Chácara de recreio em Itatiba", "", "chacara"),
    ("Chácara no Jardim das Flores, Atibaia", "pomar e nascente", "chacara"),
    ("Rancho à beira do rio Paraná", "", "chacara"),
    ("Imóvel em Piracaia", "uma chácara com casa de caseiro e pomar", "chacara"),
    ("Chácara, A.T. 10.177m², A.C. 522m²", "", "chacara"),
    ("Lote com chácara de 5.000 m²", "Estrada Municipal, zona rural", "chacara"),
    ("Imóvel em Ibiúna", "chácara de 3.000 m² com residência de 2 salas e cobertura de telhas", "chacara"),
]
HARAS = [
    ("Haras completo com baias e piquetes", "", "haras"),
    ("HARAS EM PORTO FELIZ - 12 HA", "", "haras"),
    ("Imóvel rural - Haras Bela Vista", "", "haras"),
]
GLEBAS = [
    ("Gleba de terras com 13,56 ha", "", "gleba"),
    ("GLEBA DE TERRAS NO MUNICIPIO DE MARACAI", "", "gleba"),
    ("Gleba rural com 25 alqueires", "", "gleba"),
    ("Gleba B", "situada na zona rural de Cunha", "gleba"),
    ("Gleba destacada do Sítio São Sebastião, com 6,2767ha", "", "gleba"),
]
AREAS = [
    ("Imóvel Rural", "", "area_rural"),
    ("(50%) Imóvel Rural", "", "area_rural"),
    ("Área rural com benfeitorias - 11,43ha", "", "area_rural"),
    ("PROPRIEDADE RURAL EM CAPAO BONITO", "", "area_rural"),
    ("Área de terras com 48.400 m²", "", "area_rural"),
    ("Direitos sobre Área 14 ha", "", "area_rural"),
    ("Terreno", "constante de um imóvel rural, com a área de 6,0759 ha", "area_rural"),
    ("Terreno em zona rural", "", "area_rural"),
    ("Área com 3 alqueires", "", "area_rural"),
    ("Terreno", "acesso pela estrada vicinal, km 4", "area_rural"),
    ("Imóvel rural situado na Fazenda Talhado", "", "area_rural"),
    ("Casa em zona rural com 3 hectares", "", "area_rural"),
]
TERRENOS_FRACOS = [
    ("Lote em condomínio de chácaras", "", "terreno"),
    ("Terreno de 1.500 m²", "", "terreno"),
    ("Terreno no Loteamento Chácaras de Recreio Primavera", "", "terreno"),
    ("Terreno c/ 500m²", "parte da Chácara nº 6, da quadra nº 4, Loteamento Chácaras São Pedro, Rua Dois", "terreno"),
    ("Terreno com 1.200 m² - Chácaras de Recreio Floresta", "", "terreno"),
    ("Terreno com 3.200 m² - Estância Modelo", "", "terreno"),
    ("Terreno com 31.000 m² - Jd. das Palmeiras", "", "terreno"),
    ("Lote de Terreno", "lote 7 da quadra B do loteamento denominado Fazenda Modelo, zona rural desta cidade",
     "terreno"),
]
URBANOS = [
    ("Apartamento no bairro Chácara Klabin", "", None),
    ("Casa na Vila Fazendinha", "", None),
    ("Terreno no Jardim Sítio do Morro", "", None),
    ("Apartamento Chácara Santo Antônio, 2 dormitórios", "", None),
    ("Casa no Sítio Cercado", "", None),
    ("Imóvel na Fazenda Rio Grande", "apartamento com 60 m²", None),
    ("Casa na Rua Fazenda Velha, 30", "", None),
    ("Terreno na Rua Fazenda Santa Cruz", "", None),
    ("Apartamento 45 m² - Jardim Europa", "", None),
    ("APTO 12 BLOCO B", "", None),
    ("Sala comercial no Centro", "", None),
    ("Loja em shopping", "", None),
    ("Galpão industrial em Guarulhos", "", None),
    ("Barracão industrial com 2.000 m²", "", None),
    ("Prédio comercial", "", None),
    ("Edifício no centro de Santos", "", None),
    ("Vaga de garagem", "", None),
    ("Lote urbano de 250 m²", "", None),
    ("Terreno urbano", "", None),
    ("Lote 12 da Quadra B do Jardim São Paulo", "", None),
    ("Casa em conjunto habitacional", "", None),
    ("Casa no Parque Residencial das Acácias", "", None),
    ("Sobrado na Vila Mariana", "IPTU em atraso", None),
    ("Terreno", "", None),
    ("Terreno de 200 m²", "", None),
    ("Terreno na Vila Nova", "Débitos de IPTU", None),
    ("Imóvel residencial", "área construída de 145,97m²", None),
    ("Imóvel Urbano com área total de 1.012,50m²", "", None),
    ("Casa", "Ação movida pela Fazenda Pública do Município", None),
    ("Imóvel", "Vara da Fazenda Pública. Lances no sítio eletrônico do leiloeiro.", None),
    ("Terreno", "Exequente: Fazenda Nacional. Edital no sítio www.exemplo.com.br", None),
    ("Imóvel na Estância Turística de Itu", "", None),
    ("Casa na Granja Viana", "", None),
    ("Casa no Jardim dos Eucaliptos", "", None),
    ("Casa de 3 dormitórios com pomar", "", None),
    ("Mega Área Logística/Industrial 88,64 Hectares", "", None),
    ("Veículo utilitário", "", None),
    ("Flat mobiliado", "", None),
    ("Cobertura no Centro", "", None),
    ("Salas 12 e 13 do 4º andar", "", None),
    ("Lote 7", "APARTAMENTO Nº 109 do bloco 1-A", None),
    ("Terreno c/ 340,65m²", "lote 13-D, frente para a Avenida Um, loteamento Alfa, denominado Fazenda Velha", None),
    ("Lote de Terreno", "um terreno situado nesta cidade, no Jardim Novo, Chácara Bela, frente para a Rua Um", None),
    ("Imóvel Residencial", "direitos de uma gleba de terras na zona urbana da cidade, com 258 m²", None),
]

RURAIS = FAZENDAS + SITIOS + CHACARAS + HARAS + GLEBAS + AREAS
CORPUS = RURAIS + TERRENOS_FRACOS + URBANOS


def test_tamanho_do_corpus():
    assert len(CORPUS) >= 90
    assert min(len(FAZENDAS), len(SITIOS), len(CHACARAS)) >= 10
    assert len(URBANOS) >= 35


@pytest.mark.parametrize("titulo,descricao,tipo", CORPUS, ids=[c[0] for c in CORPUS])
def test_corpus(titulo, descricao, tipo):
    c = classificar(titulo, descricao)
    assert c.tipo == tipo, c
    assert c.tipo is None or c.tipo in TIPOS
    assert 0 <= c.confianca <= 1
    assert c.motivos


@pytest.mark.parametrize("titulo,descricao,tipo", RURAIS, ids=[c[0] for c in RURAIS])
def test_rurais_passam_no_filtro(titulo, descricao, tipo):
    assert e_rural(classificar(titulo, descricao))


@pytest.mark.parametrize("titulo,descricao,tipo", TERRENOS_FRACOS + URBANOS,
                         ids=[c[0] for c in TERRENOS_FRACOS + URBANOS])
def test_urbanos_e_fracos_nao_passam(titulo, descricao, tipo):
    assert not e_rural(classificar(titulo, descricao))


@pytest.mark.parametrize("categoria", ["Imóveis Rurais", "Rural", "Fazendas", "Sítios e Chácaras"])
def test_categoria_rural_sustenta_terreno(categoria):
    assert classificar("Terreno").tipo is None
    c = classificar("Terreno", categoria_fonte=categoria)
    assert c.tipo == "area_rural" and e_rural(c)


def test_categoria_rural_aumenta_confianca():
    sem = classificar("Chácara em Ibiúna", "no Jardim das Flores")
    com = classificar("Chácara em Ibiúna", "no Jardim das Flores", categoria_fonte="Rural")
    assert com.confianca > sem.confianca


def test_categoria_urbana():
    assert classificar("Imóvel em Cotia", "chácara", categoria_fonte="Apartamentos").tipo is None
    sem = classificar("Chácara em Ibiúna")
    com = classificar("Chácara em Ibiúna", categoria_fonte="Casas")
    assert com.confianca < sem.confianca
    assert classificar("Terreno", categoria_fonte="Terrenos").tipo is None


def test_area():
    assert classificar("Terreno", area_ha=0.02).tipo is None
    assert classificar("Terreno", area_ha=0.2).tipo == "terreno"
    assert classificar("Terreno", area_ha=1.0).tipo == "area_rural"
    assert classificar("Terreno", area_ha=20.0).confianca > classificar("Terreno", area_ha=1.0).confianca
    assert classificar("Terreno no Jardim Primavera", area_ha=0.6).tipo is None


def test_entradas_vazias():
    c = classificar("", "", None, None)
    assert c.tipo is None and not e_rural(c)
    assert classificar(None, None).tipo is None  # type: ignore[arg-type]


def test_e_rural():
    assert not e_rural(Classificacao(None, 0.9))
    assert not e_rural(Classificacao("terreno", 0.9))
    assert not e_rural(Classificacao("sitio", 0.4))
    assert e_rural(Classificacao("sitio", 0.5))


@pytest.mark.parametrize("bairro, endereco", [
    ("RESIDENCIAL E COMERCIAL EXEMPLO", "AVENIDA FICTICIA, N. 00, Qd A, Lt 01"),
    (None, "Rua Fictícia, lote 7, quadra B"),
    ("Vila Exemplo", None),
    ("Jd. Exemplo", "Rua Fictícia, 10"),
    ("Loteamento Exemplo", None),
    ("Distrito Industrial", None),
    ("Conjunto Habitacional Exemplo", None),
])
def test_endereco_de_loteamento_urbano_deixa_o_rural_a_confirmar(bairro, endereco):
    descricao = f"Tipo na lista: Gleba. Área do terreno: 13.000,00 m². Endereço: {endereco}, bairro {bairro}."
    sem = classificar("Gleba em Atibaia", "", "Gleba", 1.3)
    com = classificar("Gleba em Atibaia", descricao, "Gleba", 1.3, bairro=bairro, endereco=endereco)
    assert sem.confianca >= 0.6 and com.confianca == 0.55 and com.tipo == sem.tipo and e_rural(com)


@pytest.mark.parametrize("titulo, descricao, bairro, endereco", [
    ("Sítio com 5 hectares", "", "Jardim Exemplo", None),
    ("Chácara com casa", "", "Vila Exemplo", "Rua Fictícia, 10"),
    ("Gleba com 13.000 m²", "Imóvel em zona rural.", "Residencial Exemplo", None),
    ("Gleba com 13.000 m²", "Acesso pela estrada municipal.", "Vila Exemplo", None),
    ("Gleba com 13.000 m²", "", "Jardim Exemplo", "Estrada Municipal do Exemplo, s/n"),
    ("Gleba com 13.000 m²", "", "Bairro do Portão", "Estrada da Vila Exemplo, 517"),  # nome da estrada
    ("Gleba com 13.000 m²", "", "Centro", None),
])
def test_quem_diz_que_e_rural_nao_perde_confianca(titulo, descricao, bairro, endereco):
    antes = classificar(titulo, descricao, "Gleba", 1.3)
    assert classificar(titulo, descricao, "Gleba", 1.3, bairro=bairro, endereco=endereco) == antes
    assert antes.confianca >= 0.6


def test_nome_rural_do_bairro_e_chacara_urbana_nao_dizem_que_o_imovel_e_rural():
    c = classificar("Gleba em Atibaia", "Endereço: Rua Fictícia, Qd B, Lt 2, bairro Sítio de Recreio Exemplo.", "Gleba", 1.3,
                    bairro="Sítio de Recreio Exemplo", endereco="Rua Fictícia, Qd B, Lt 2")
    assert c.confianca == 0.55
    assert classificar("Chácara urbana no centro", "", None, None, endereco="Rua Fictícia, 5, Jardim Exemplo").confianca == 0.55


def test_sem_endereco_vale_o_loteamento_citado_no_texto():
    texto = "Área de terras com 13.000 m², nesta cidade, no loteamento denominado Exemplo"
    assert classificar(texto, "", "Gleba", 1.3).confianca == 0.55
