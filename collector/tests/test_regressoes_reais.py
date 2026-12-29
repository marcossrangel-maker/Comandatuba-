"""Erros vistos na coleta real, reproduzidos com frases inventadas."""
from __future__ import annotations

import pytest

from garimpo.classificar import classificar, e_rural
from garimpo.enriquecer import detectar_sinais
from garimpo.fontes.leiloes_dados import _area_construida
from garimpo.fontes.radar_oak import _titulo_limpo
from garimpo.texto import parse_area


def test_area_de_reserva_legal_nao_e_a_area_do_imovel():
    texto = ("Gleba 1, com área de 30,5ha, mais uma parte ideal correspondente a 20% dos "
             "12.4000ha, da área de Reserva Legal")
    assert parse_area(texto).ha == 30.5


@pytest.mark.parametrize("titulo, descricao, area", [
    ("Terreno com 400.000,00 m² - Pedra Lisa", "", 40.0),
    ("Lote 21.000m²", "Próximo ao shopping.", 2.1),
    ("Terreno", "Estrada do Exemplo, s/n, Área Terreno 73.000m².", 7.3),
    ("Clube Esportivo 80.000 m² - Bairro Alto - Cidade Exemplo", "", 8.0),
])
def test_terreno_grande_sem_outro_indicio_fica_como_terreno(titulo, descricao, area):
    c = classificar(titulo, descricao, "Terreno", area)
    assert c.tipo == "terreno" and not e_rural(c)


def test_terreno_com_indicio_rural_continua_rural():
    c = classificar("Terreno", "Imóvel rural com 7 hectares, curral e pasto.", "Terreno", 7.0)
    assert e_rural(c)


def test_nome_de_loteamento_nao_vira_o_tipo():
    c = classificar("Lote de Terreno", "Lote 7 da quadra B do loteamento denominado Fazenda Modelo, "
                    "zona rural, com 5.000 m².", "Terreno")
    assert c.tipo != "fazenda"


def test_chacara_no_endereco_nao_vira_o_tipo():
    c = classificar("Terreno da Caixa em Cidade Exemplo/SP",
                    "Tipo informado pela fonte: Terreno. Endereço: RUA UM, AREA 03 DA CHACARA DO "
                    "RIACHO. Área do terreno: 5.000,00 m².", "Terreno", 0.5)
    assert c.tipo != "chacara"


def test_gleba_urbana_nunca_passa_de_terreno():
    c = classificar("Gleba Urbana em Cidade Exemplo, bairro Sitio de Recreio",
                    "Endereço: RUA DOIS. Área do terreno: 2.600,00 m².", "Gleba Urbana", 0.26)
    assert c.tipo is None
    c = classificar("Gleba Urbana em Cidade Exemplo", "", "Gleba Urbana", 1.6)
    assert c.tipo == "terreno"


@pytest.mark.parametrize("titulo, sinal", [
    ("12,00% nua-propriedade Fazenda 500ha", "fracao_ideal"),
    ("Imóvel Rural 9 ha - Leilão de Direitos", "direitos_possessorios"),
    ("(10%) Chácara, A.T. 1.700m² (Direitos)", "direitos_possessorios"),
    ("Direitos (liquidados) do contrato de alienação fiduciária da área 25", "direitos_possessorios"),
])
def test_sinais_que_escapavam(titulo, sinal):
    assert sinal in detectar_sinais(titulo)


def test_area_construida_que_repete_a_do_terreno_e_descartada():
    assert _area_construida({"ac": 8970}, "Terreno com 8.970,00 m²", "") is None
    assert _area_construida({"ac": 110, "at": 31110}, "Terreno com 31.110 m²", "") == 110
    assert _area_construida({"ac": 5000, "at": 5000}, "Sobrado", "Área construída de 5.000 m².") == 5000


def test_titulo_sem_tipo_do_radar():
    assert _titulo_limpo("em leilão - Rua Um, s/n - Exemplo/SP - Outros Comitentes") == (
        "Imóvel em leilão - Rua Um, s/n - Exemplo/SP")
