"""Testes de garimpo.municipios."""
from __future__ import annotations

import pytest

from garimpo import municipios as mu
from garimpo.texto import sem_acento


def test_carga():
    todos = mu.todos()
    assert len(todos) == 645
    assert mu.por_ibge(todos[0]["ibge"]) == todos[0]
    assert mu.por_ibge(str(todos[0]["ibge"]))["nome"] == todos[0]["nome"]
    assert mu.por_ibge(1) is None
    assert mu.por_ibge(None) is None
    assert len(mu.mesorregioes()) == 15


def test_copias_nao_contaminam_a_base():
    mu.todos()[0]["nome"] = "x"
    assert mu.todos()[0]["nome"] != "x"


@pytest.mark.parametrize("forma", [
    lambda n: n,
    lambda n: sem_acento(n).upper(),
    lambda n: f"{n}/SP",
    lambda n: f"{n} - SP",
    lambda n: f"{n} (SP)",
])
def test_todos_os_nomes_oficiais_resolvem(forma):
    falhas = [r["nome"] for r in mu.todos() if (mu.achar(forma(r["nome"])) or {}).get("ibge") != r["ibge"]]
    assert falhas == []


@pytest.mark.parametrize("entrada,esperado", [
    ("Moji Mirim", "Mogi Mirim"),
    ("Mogi-Mirim", "Mogi Mirim"),
    ("MOJI GUACU", "Mogi Guaçu"),
    ("Mogi Guacu", "Mogi Guaçu"),
    ("Embu", "Embu das Artes"),
    ("Embu Guaçu", "Embu-Guaçu"),
    ("Sao Luis do Paraitinga", "São Luiz do Paraitinga"),
    ("Brodosqui", "Brodowski"),
    ("Ipaucu", "Ipaussu"),
    ("Santa Barbara do Oeste", "Santa Bárbara d'Oeste"),
    ("Santa Barbara D Oeste", "Santa Bárbara d'Oeste"),
    ("Estrela dOeste", "Estrela d'Oeste"),
    ("ESTRELA D’OESTE", "Estrela d'Oeste"),
    ("Florinia", "Florínia"),
    ("Florinea", "Florínia"),
    ("Luis Antonio", "Luís Antônio"),
    ("Biritiba-Mirim", "Biritiba-Mirim"),
    ("Biritiba Mirim", "Biritiba-Mirim"),
    ("Itaoca", "Itaóca"),
    ("Sao Joao do Pau d'Alho", "São João do Pau d'Alho"),
    ("S. José dos Campos", "São José dos Campos"),
    ("S José do Rio Preto", "São José do Rio Preto"),
    ("Sta Isabel", "Santa Isabel"),
    ("Sto. Antonio do Pinhal", "Santo Antônio do Pinhal"),
    ("S. Bernardo do Campo", "São Bernardo do Campo"),
    ("SP - Atibaia", "Atibaia"),
    ("Atibaia, SP", "Atibaia"),
    ("Atibaia-SP", "Atibaia"),
    ("  atibaia / sp. ", "Atibaia"),
    ("Município de Atibaia", "Atibaia"),
    ("Comarca de Itu/SP", "Itu"),
    ("Atibaia - São Paulo", "Atibaia"),
    ("São Paulo/SP", "São Paulo"),
    ("Pindamonhagaba", "Pindamonhangaba"),     # uma letra a menos, nome longo
    ("Bragança Paulsta", "Bragança Paulista"),
])
def test_achar(entrada, esperado):
    assert mu.achar(entrada)["nome"] == esperado


@pytest.mark.parametrize("entrada", [
    "Extrema/MG", "Palmital - PR", "Cruzeiro, RJ", "Santos (BA)", "Bonito-MS",
    "Curitiba", "Belo Horizonte", "Itapiranga", "Itu Novo", "Lin", "Salta", "S. Pedro do Nada",
    "", "SP", None, 123,
])
def test_achar_recusa(entrada):
    assert mu.achar(entrada) is None


@pytest.mark.parametrize("texto,esperado", [
    ("Sítio localizado em Atibaia, com 2 ha", "Atibaia"),
    ("Chácara em Ibiúna/SP com casa", "Ibiúna"),
    ("FAZENDA NO MUNICIPIO DE SAO MIGUEL ARCANJO", "São Miguel Arcanjo"),
    ("Gleba situada no município e comarca de Bragança Paulista, deste Estado", "Bragança Paulista"),
    ("zona rural de Cunha, próximo ao rio", "Cunha"),
    ("Sítio no bairro dos Pires, Piracaia.", "Piracaia"),
    ("Imóvel rural - São José do Rio Preto - SP", "São José do Rio Preto"),
    ("Chácara, Santa Bárbara d'Oeste-SP", "Santa Bárbara d'Oeste"),
    ("Área no município de Juquitiba, comarca de Itapecerica da Serra/SP", "Juquitiba"),
    ("Comarca de Atibaia. Terreno situado em Bom Jesus dos Perdões", "Bom Jesus dos Perdões"),
    ("objeto da matrícula do Cartório de Registro de Imóveis de Itu/SP, imóvel em Cabreúva/SP", "Cabreúva"),
    ("Leiloeiro com escritório em São Paulo/SP. Sítio em Socorro/SP.", "Socorro"),
    ("Sítio em Registro/SP", "Registro"),
    ("imóvel situado em Lins", "Lins"),
    ("Chácara - Salto/SP", "Salto"),
    ("cidade de Cruzeiro", "Cruzeiro"),
    ("comarca de Santos", "Santos"),
    ("Fazenda em Pedreira, Estado de São Paulo", "Pedreira"),
    ("distrito de Artemis - Piracicaba/SP", "Piracicaba"),
    ("Rua Santos, 10, bairro Centro, Itatiba", "Itatiba"),
    ("imóvel no município de Moji Mirim", "Mogi Mirim"),
    ("município de HortolândiaSP, da comarca de Sumaré-SP", "Hortolândia"),
    ("Registro de Imóveis da comarca de Itu", "Itu"),
])
def test_achar_em_texto(texto, esperado):
    r = mu.achar_em_texto(texto)
    assert r is not None, texto
    assert r["nome"] == esperado


@pytest.mark.parametrize("texto", [
    "Matrícula no Cartório de Registro de Imóveis",
    "Oficial de Registro de Imóveis competente",
    "Sítio Palmital, com pasto e curral",
    "Fazenda Santos Reis",
    "terreno com salto de água e barra de ferro",
    "Rancho Paraíso, com vista para a colina e o planalto",
    "Pedreira desativada nos fundos, areias e pontal",
    "Socorro financeiro ao executado; cruzeiro do sul",
    "Lins e Silva Advogados",
    "Sítio no município de Extrema/MG",
    "Fazenda em Palmital - PR",
    "Rua Cruzeiro - SP 250 km",
    "Matrícula 8310 do 1º CRI de Bragança Paulista/SP.",
    "em trâmite na Vara Cível de São Paulo/SP",
    "Leiloeiro com escritório em Campinas/SP",
    "",
    None,
])
def test_achar_em_texto_armadilhas(texto):
    assert mu.achar_em_texto(texto) is None


def test_distancia():
    assert mu.distancia_km(-23.55, -46.63, -23.55, -46.63) == 0
    campinas = mu.achar("Campinas")
    d = mu.distancia_km(-23.5505, -46.6333, campinas["lat"], campinas["lon"])
    assert 75 < d < 95
    assert mu.distancia_km(0, 0, 0, 1) == pytest.approx(111.19, abs=0.1)


@pytest.mark.parametrize("texto, esperado", [
    ("Sítio, situado na Fazenda Exemplo, Jarinu/SP. CRI n.º 1.234 de Atibaia/SP.", "Jarinu"),
    ("Sítio situado à Estrada Municipal, Socorro/SP. CRI local", "Socorro"),
    ("Imóvel no município de Bofete, comarca de Porangaba/SP", "Bofete"),
    ("Gleba localizada em Atibaia, com 2 ha", "Atibaia"),
    ("Área situada na Rua Atibaia, Campinas/SP", "Campinas"),
    ("Sítio localizado em Embu-Guaçu/SP", "Embu-Guaçu"),
    ("Matrícula 1.234 do CRI de Bauru/SP", None),
    ("Leilão da comarca de Bauru/SP. Sítio com casa.", None),
    ("Cartório do município de Bauru/SP", None),
    ("Situado em Atibaia/SP, localizado no bairro do Portão, Jarinu/SP", None),
    ("Situado no bairro da Serra. Vara Cível de Bauru/SP", None),
    ("Sítio situado em Bauru/MG", None),
    ("", None),
    (None, None),
])
def test_da_localizacao(texto, esperado):
    achado = mu.da_localizacao(texto)
    assert (achado and achado["nome"]) == esperado
