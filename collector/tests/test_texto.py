"""Testes de garimpo.texto (leitura de valores, áreas, datas e registros)."""
from __future__ import annotations

from datetime import datetime

import pytest

from garimpo import texto as tx
from garimpo.modelo import BRT
from garimpo.texto import area_decimal, parse_area


@pytest.mark.parametrize("entrada,esperado", [
    ("Sítio  São\tJosé \n", "sitio sao jose"),
    ("CHÁCARA", "chacara"),
    ("Matrícula nº 1", None),
    ("", ""),
    (None, ""),
    ("Açaí à Beça", "acai a beca"),
])
def test_sem_acento(entrada, esperado):
    saida = tx.sem_acento(entrada)
    if esperado is None:
        assert saida.startswith("matricula n")
    else:
        assert saida == esperado


@pytest.mark.parametrize("entrada,limite,esperado", [
    ("<p>Sítio &amp; casa</p>", None, "Sítio & casa"),
    ("linha 1<br>linha 2", None, "linha 1 linha 2"),
    ("  muitos    espaços \n\n aqui ", None, "muitos espaços aqui"),
    ("R$&nbsp;100", None, "R$ 100"),
    ("<script>alert(1)</script>Terra", None, "Terra"),
    ("área < 5 ha e > 2 ha", None, "área < 5 ha e > 2 ha"),
    ("uma frase bem comprida para cortar", 16, "uma frase bem..."),
    ("curta", 50, "curta"),
    (None, None, ""),
])
def test_limpar(entrada, limite, esperado):
    assert tx.limpar(entrada, limite) == esperado


@pytest.mark.parametrize("entrada,esperado", [
    ("R$ 1.234.567,89", 1234567.89),
    ("1.234.567", 1234567.0),
    ("R$ 750 mil", 750000.0),
    ("R$ 1,5 milhao", 1500000.0),
    ("R$ 1,5 milhão", 1500000.0),
    ("1,5 mi", 1500000.0),
    ("2 milhoes", 2000000.0),
    ("2 milhões", 2000000.0),
    ("750000.00", 750000.0),
    ("750000.5", 750000.5),
    ("1.500", 1500.0),
    ("1,234", 1.234),
    (1500, 1500.0),
    (99.9, 99.9),
    ("  R$   98.000,00  ", 98000.0),
    ("R$98.000,00", 98000.0),
    ("r$ 320 MIL", 320000.0),
    ("Lance mínimo: R$ 450.000,00", 450000.0),
    ("R$ 1.200.000,00 (um milhão e duzentos mil reais)", 1200000.0),
    ("", None),
    ("-", None),
    ("A consultar", None),
    ("Sob consulta", None),
    (None, None),
    ("0", None),
    ("R$ 0,00", None),
    ("-100", None),
    ("R$ -100,00", None),
    (-5, None),
    (0, None),
    (float("nan"), None),
    (True, None),
])
def test_parse_brl(entrada, esperado):
    assert tx.parse_brl(entrada) == (pytest.approx(esperado) if esperado is not None else None)


@pytest.mark.parametrize("entrada,esperado", [
    ("12,5", 12.5),
    ("1.234,56", 1234.56),
    ("1.500", 1500.0),
    ("12.34", 12.34),
    ("1.234.567", 1234567.0),
    ("2,42", 2.42),
    (" 48.400 ", 48400.0),
    (7, 7.0),
    ("abc", None),
    ("", None),
    (None, None),
    ("0", 0.0),        # ao contrário de parse_brl, zero e negativo são aceitos
    ("-3,5", -3.5),
])
def test_parse_numero_br(entrada, esperado):
    assert tx.parse_numero_br(entrada) == (pytest.approx(esperado) if esperado is not None else None)


@pytest.mark.parametrize("entrada,ha,unidade", [
    ("Sítio com 12,5 ha", 12.5, "ha"),
    ("ÁREA TOTAL DE 3,0 HECTARES", 3.0, "ha"),
    ("area total: 5 ha.", 5.0, "ha"),
    ("gleba de 10has no bairro", 10.0, "ha"),
    ("chácara de 1.000 m²", 0.1, "m2"),
    ("terreno com 2500m2", 0.25, "m2"),
    ("área do terreno: 5.000,00 m 2", 0.5, "m2"),
    ("com área de 20.000 metros quadrados", 2.0, "m2"),
    ("FAZENDA COM 10 ALQUEIRES", 24.2, "alq"),
    ("sítio de 2,5 alqueires paulistas", 6.05, "alq"),
    ("fazenda com 3 alqueires mineiros", 14.52, "alq"),
    ("área de 2 alqueires goianos", 9.68, "alq"),
    ("chácara com 1 alq.", 2.42, "alq"),
    ("imóvel rural com área de 12.34.56 ha", 12.3456, "ha"),
    ("com a área de 12,34,56 ha", 12.3456, "ha"),
    ("uma área de terras com 5 alqueires, ou seja, 12,10 hectares", 12.1, "ha"),
    ("área de 12,10 ha (5 alqueires)", 12.1, "ha"),
    ("área construída de 250 m², em terreno com área de 5.000 m²", 0.5, "m2"),
    ("casa sede com 180m² e área total de 4,84 hectares", 4.84, "ha"),
    ("área de terras medindo 48.400,00m²", 4.84, "m2"),
    ("Um imóvel rural, denominado Sítio Boa Vista, situado no bairro dos Pires, neste município e comarca "
     "de Atibaia, com a área de 7,2600 hectares, contendo uma casa de morada com 90,00 m², um curral e "
     "demais benfeitorias, cadastrado no INCRA sob nº 000.000.000.000-0", 7.26, "ha"),
    ("benfeitorias com 300 m2 e área superficial de 2,5 ha", 2.5, "ha"),
])
def test_parse_area(entrada, ha, unidade):
    r = tx.parse_area(entrada)
    assert r is not None, entrada
    assert r.ha == pytest.approx(ha, rel=1e-4)
    assert r.unidade.startswith(unidade)
    assert r.texto and r.texto.strip()


@pytest.mark.parametrize("entrada", [
    "",
    None,
    "Sítio em Atibaia",
    "área construída de 250 m²",
    "casa com área útil de 80 m2",
    "apartamento com área privativa de 65,00 m²",
    "terreno de 10 m²",                # abaixo da faixa
    "fazenda com 500.000 hectares",    # acima da faixa
    "distante 5 km do centro",
    "há 2 anos sem uso",
    "R$ 500.000,00",
])
def test_parse_area_sem_resultado(entrada):
    assert tx.parse_area(entrada) is None


@pytest.mark.parametrize("entrada,esperado", [
    ("área construída de 180,00 m2", 180.0),
    ("casa sede com 250m²", 250.0),
    ("construção de 320 m²", 320.0),
    ("AREA CONSTRUIDA: 95,50 M2", 95.5),
    ("área edificada de 1.200,00 metros quadrados", 1200.0),
    ("área construída total de 400 m², sendo casa com 250 m² e galpão com 150 m²", 400.0),
    ("casa com 150 m² e um galpão com 100 m²", 250.0),
    ("terreno de 5.000 m² com área construída de 120 m²", 120.0),
    ("terreno de 5.000 m²", None),
    ("sítio com 3 alqueires", None),
    ("", None),
    (None, None),
])
def test_parse_area_construida(entrada, esperado):
    assert tx.parse_area_construida(entrada) == (pytest.approx(esperado) if esperado is not None else None)


def _dt(a, m, d, h=23, mi=59, s=0):
    return datetime(a, m, d, h, mi, s, tzinfo=BRT)


@pytest.mark.parametrize("entrada,esperado", [
    ("15/01/2027 14:00", _dt(2027, 1, 15, 14, 0)),
    ("15/01/2027 as 14h", _dt(2027, 1, 15, 14, 0)),
    ("15/01/2027 às 14h30", _dt(2027, 1, 15, 14, 30)),
    ("15/01/27 - 14h30min", _dt(2027, 1, 15, 14, 30)),
    ("15.01.2027 14:00", _dt(2027, 1, 15, 14, 0)),
    ("2027-01-15T14:00:00", _dt(2027, 1, 15, 14, 0)),
    ("2027-01-15T14:00:00-03:00", _dt(2027, 1, 15, 14, 0)),
    ("2027-01-15 14:00:00", _dt(2027, 1, 15, 14, 0)),
    ("2027-01-15T17:00:00Z", _dt(2027, 1, 15, 14, 0)),
    ("2027-01-15T17:00:00.000Z", _dt(2027, 1, 15, 14, 0)),
    ("15 de janeiro de 2027, às 14:30 horas", _dt(2027, 1, 15, 14, 30)),
    ("15/jan/2027 10h", _dt(2027, 1, 15, 10, 0)),
    ("1º de março de 2027", _dt(2027, 3, 1)),
    ("15/01/2027", _dt(2027, 1, 15)),
    ("2027-01-15", _dt(2027, 1, 15)),
    ("  1ª PRAÇA:   15/01/2027   ÀS   14H00  ", _dt(2027, 1, 15, 14, 0)),
    ("2a praca 05/02/2027 as 15:00hs", _dt(2027, 2, 5, 15, 0)),
    ("Encerramento: 15/01/2027, sexta-feira, a partir das 13 horas", _dt(2027, 1, 15, 13, 0)),
    ("às 14h do dia 15/01/2027", _dt(2027, 1, 15, 14, 0)),
    ("31/02/2027 14:00", None),
    ("15/13/2027", None),
    ("15/01/2027 27:00", None),
    ("sem data", None),
    ("", None),
    (None, None),
    ("Rua 15 de Novembro, 200", None),
])
def test_parse_data_hora(entrada, esperado):
    saida = tx.parse_data_hora(entrada)
    assert saida == esperado
    if esperado is not None:
        assert saida.utcoffset() == BRT.utcoffset(None)


def _cnj(n, aaaa, j, tr, o):
    dd = 98 - int(f"{n}{aaaa}{j}{tr}{o}00") % 97
    return f"{n}-{dd:02d}.{aaaa}.{j}.{tr}.{o}"


VALIDO = _cnj("1001234", "2023", "8", "26", "0048")
VALIDO2 = _cnj("0004567", "2019", "8", "26", "0100")
_DD = int(VALIDO[8:10])
INVALIDO = VALIDO[:8] + f"{(_DD % 97) + 1:02d}" + VALIDO[10:]
SEM_PONTO = VALIDO.replace("-", "").replace(".", "")


@pytest.mark.parametrize("numero,esperado", [
    (VALIDO, True),
    (VALIDO2, True),
    (SEM_PONTO, True),
    (INVALIDO, False),
    ("123", False),
    ("", False),
    (None, False),
])
def test_cnj_valido(numero, esperado):
    assert tx.cnj_valido(numero) is esperado


@pytest.mark.parametrize("entrada,esperado", [
    (f"Processo nº {VALIDO} da 2ª Vara", VALIDO),
    (f"PROCESSO: {SEM_PONTO}", VALIDO),
    (f"autos {INVALIDO} e apenso {VALIDO2}", VALIDO2),
    (f"autos {INVALIDO}", INVALIDO),
    (f"{VALIDO}.", VALIDO),
    ("matrícula 12.345", None),
    ("código 123456789012345678901234", None),
    ("", None),
    (None, None),
])
def test_extrair_processo(entrada, esperado):
    assert tx.extrair_processo(entrada) == esperado


@pytest.mark.parametrize("entrada,numero,cartorio", [
    ("matrícula nº 12.345 do 1º Cartório de Registro de Imóveis de Atibaia", "12345", "1º RI de Atibaia"),
    ("matricula n. 12345 do CRI de Atibaia", "12345", "RI de Atibaia"),
    ("matriculado sob o nº 12.345 no Registro de Imóveis de Bragança Paulista.", "12345", "RI de Bragança Paulista"),
    ("Matrícula: 12345", "12345", None),
    ("matrículas nºs 1.234 e 1.235 do 1º RI de Sorocaba", "1234, 1235", "1º RI de Sorocaba"),
    ("transcrição nº 4.567", "transcrição 4567", None),
    ("objeto da matrícula nº 98.765 do 2º Oficial de Registro de Imóveis da Comarca de Campinas, com área",
     "98765", "2º RI de Campinas"),
    ("MATRICULA 5.555 DO CARTORIO DE REGISTRO DE IMOVEIS DE SAO ROQUE/SP", "5555", "RI de São Roque"),
    ("Matrícula nº 777 do Registro de Imóveis da Comarca de Itu - SP", "777", "RI de Itu"),
    ("Matrícula(s): 28.901 / 28.902. Cartório: 1º CRI DE PARAGUACU PAULISTA. CCIR: 00000000191.",
     "28901, 28902", "1º RI de Paraguaçu Paulista"),
    ("Leiloeiro oficial matrícula JUCESP nº 844", None, None),
    ("sem número de registro", None, None),
    ("", None, None),
    (None, None, None),
])
def test_extrair_matricula(entrada, numero, cartorio):
    n, c = tx.extrair_matricula(entrada)
    assert n == numero
    if cartorio == "RI de São Roque":
        # sem acento na origem o nome pode voltar como veio
        assert tx.sem_acento(c) == tx.sem_acento(cartorio)
    else:
        assert c == cartorio


HEXA = "0123456789ABCDEF0123456789ABCDEF"
CAR = f"SP-3504107-{HEXA}"


@pytest.mark.parametrize("entrada,esperado", [
    (f"CAR: {CAR}", CAR),
    (f"CAR {CAR.lower()}.", CAR),
    ("registro SP-3504107-0123.4567.89AB.CDEF.0123.4567.89AB.CDEF no CAR", CAR),
    (f"SP-3504107-{HEXA[:30]}", None),
    (f"SP-3504107-{HEXA}AA", None),
    ("sem CAR", None),
    (None, None),
])
def test_extrair_car(entrada, esperado):
    assert tx.extrair_car(entrada) == esperado


@pytest.mark.parametrize("entrada,esperado", [
    ("cadastrado no INCRA sob nº 950.084.123.456-7", "950.084.123.456-7"),
    ("CCIR 9500841234567", "950.084.123.456-7"),
    ("código do imóvel rural: 950.084.123.456-7", "950.084.123.456-7"),
    ("950.084.123.456-7 (INCRA)", "950.084.123.456-7"),
    ("telefone 950.084.123.456-7", None),
    ("INCRA " + "x " * 60 + "950.084.123.456-7", None),
    ("cadastrado no INCRA", None),
    (None, None),
])
def test_extrair_ccir(entrada, esperado):
    assert tx.extrair_ccir(entrada) == esperado


@pytest.mark.parametrize("entrada,esperado", [
    ("NIRF 1.234.567-8", "1.234.567-8"),
    ("cadastrado na Receita Federal sob nº 1.234.567-8", "1.234.567-8"),
    ("ITR: 1.234.567-8.", "1.234.567-8"),
    ("CIB nº A1B2C3D-4", "A1B2C3D-4"),
    ("número 1.234.567-8", None),
    ("ITR dos exercícios de 2019 a 2023", None),
    ("", None),
    (None, None),
])
def test_extrair_cib(entrada, esperado):
    assert tx.extrair_cib(entrada) == esperado


@pytest.mark.parametrize("entrada,esperado", [
    ("Imóvel ocupado.", "ocupado"),
    ("IMOVEL OCUPADO", "ocupado"),
    ("ocupado pelo executado", "ocupado"),
    ("desocupação por conta do arrematante", "ocupado"),
    ("A desocupação do imóvel ficará a cargo do comprador", "ocupado"),
    ("imóvel na posse de terceiros", "ocupado"),
    ("Imóvel desocupado", "desocupado"),
    ("livre de pessoas e coisas", "desocupado"),
    ("imóvel vago", "desocupado"),
    ("o bem não se encontra ocupado", "desocupado"),
    ("o imóvel não está desocupado", "ocupado"),
    ("Status: Ocupado", "ocupado"),
    ("Situação: Desocupado", "desocupado"),
    ("Sítio com casa e pomar", None),
    ("caso o imóvel esteja ocupado, o arrematante providenciará a desocupação", None),
    ("", None),
    (None, None),
])
def test_detectar_ocupacao(entrada, esperado):
    assert tx.detectar_ocupacao(entrada) == esperado


@pytest.mark.parametrize("frase, esperado", [
    ("O imóvel não possui ocupantes.", "desocupado"),
    ("O imóvel não tem moradores.", "desocupado"),
    ("Não há ocupantes no local.", "desocupado"),
    ("O imóvel possui ocupantes.", "ocupado"),
])
def test_ocupacao_negada_com_possui_e_tem(frase, esperado):
    assert tx.detectar_ocupacao(frase) == esperado


@pytest.mark.parametrize("texto, ha, escrito", [
    ("Sítio c/ 21,07,30 hectares", 21.073, "21,0730 hectares"),
    ("Chácara com 04,05,00 hectares", 4.05, "4,0500 hectares"),
    ("Área de 8.12.34 ha", 8.1234, "8,1234 ha"),
    ("Gleba com 15.94,00 has", 15.94, "15,9400 has"),
    ("Fazenda com 1.234,56,78 hectares", 1234.5678, "1.234,5678 hectares"),
    ("Área de 00,50,00 ha", 0.5, "0,5000 ha"),
])
def test_hectare_are_e_centiare_sai_em_decimal(texto, ha, escrito):
    lida = parse_area(texto)
    assert (lida.ha, lida.texto, lida.unidade, lida.centiares) == (ha, escrito, "ha", True)
    assert area_decimal(texto).endswith(escrito)


@pytest.mark.parametrize("texto", ["12,1 ha", "1.234,56 hectares", "5 alqueires", "Lote 21,07,30", "125.000,00 m²"])
def test_area_decimal_nao_toca_no_resto(texto):
    assert area_decimal(texto) == texto
