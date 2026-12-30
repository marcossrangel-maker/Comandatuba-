"""Campos apurados do anúncio: construção, justiça, origem dos sinais, data divergente e limpeza."""
from datetime import datetime, timedelta

import pytest

from garimpo import enriquecer as mod
from garimpo import municipios
from garimpo.cli import _validar_apurados
from garimpo.deduplicar import deduplicar, nome_do_site
from garimpo.enriquecer import (
    TRECHO_MAX,
    detectar_sinais,
    enriquecer,
    justica_do_leilao,
    recalcular_derivados,
    trechos_dos_sinais,
)
from garimpo.filtros import data_divergente
from garimpo.modelo import BRT, SINAIS, Imovel, Praca
from garimpo.texto import limpar, parse_area_construida

AGORA = datetime(2026, 12, 29, 7, 0, tzinfo=BRT)


def imovel(**campos) -> Imovel:
    base = dict(
        id="teste-1",
        fonte="teste",
        url="https://exemplo.test/lote/1",
        titulo="Sítio em Atibaia/SP com 5 hectares",
        descricao="Sítio situado no município de Atibaia.",
        municipio="Atibaia",
    )
    base.update(campos)
    return Imovel(**base)


def pronto(**campos) -> Imovel:
    r = enriquecer(imovel(**campos), AGORA, fmp={})
    assert r is not None
    return r


def fatores(r: Imovel) -> dict:
    return {f["fator"]: f["pontos"] for f in r.nota_fatores}


def _frases(texto: str) -> list[str]:
    return mod._frases(mod._normalizar(texto))


# ----- 1. tem_construcao --------------------------------------------------------

@pytest.mark.parametrize("texto", [
    "Sítio com casa e um rancho.",
    "Contém casa-sede e curral.",
    "Há um galpão de 200 metros.",
    "Barracão em alvenaria.",
    "Edificação c/ 481,79m².",
    "Terreno com área construída de 90 m².",
    "Imóvel com construção não averbada na matrícula.",
    "Praticamente em terra nua, possuindo apenas uma pequena casa.",
    "Sem benfeitorias averbadas, mas há uma casa.",
])
def test_construcao_mencionada(texto):
    assert mod._construcao(_frases(texto)) is True


@pytest.mark.parametrize("texto", [
    "Imóvel rural sem benfeitorias.",
    "Terreno s/ benfeitorias.",
    "Área de terras sem construção.",
    "Terra nua.",
    "Gleba em terra nua.",
    "Não há benfeitorias.",
    "Lote não edificado.",
    "Imóvel sem benfeitorias, com proibição de construção no local.",
])
def test_construcao_negada(texto):
    assert mod._construcao(_frases(texto)) is False


@pytest.mark.parametrize("texto", [
    "Sítio de 5 hectares.",
    "Terreno com benfeitorias.",  # benfeitoria pode ser cerca ou pasto
    "Ideal para construir sua casa de campo.",
    "Excelente para construção de galpão.",
    "Se houver construção, será regularizada pelo comprador.",
    "Fazenda Sobrado, com terras de cerrado.",
    "Sítio no bairro Casa Grande.",
    "Imóvel na comarca de Casa Branca.",
    "Leiloeiro com sede na Rua Um.",
    "Área construída: não informada.",
    "Valor da terra nua: R$ 100.000,00.",
    "Sem construção averbada na matrícula.",
    "Há construção ou dado não averbado na matrícula.",
])
def test_construcao_sem_indicio(texto):
    assert mod._construcao(_frases(texto)) is None


def test_campo_fator_e_area_construida_andam_juntos():
    com = pronto(descricao="Sítio com casa sede.")
    assert com.tem_construcao is True and "benfeitorias" in fatores(com)
    sem = pronto(descricao="Sítio sem benfeitorias.")
    assert sem.tem_construcao is False and "benfeitorias" not in fatores(sem)
    mudo = pronto()
    assert mudo.tem_construcao is None and "tem_construcao" not in mudo.para_dict()
    so_area = pronto(area_construida_m2=80)
    assert so_area.tem_construcao is True
    # o que foi lido do texto inteiro não se perde quando a descrição guardada já foi cortada
    cortado = recalcular_derivados(imovel(descricao="Sítio.", tem_construcao=True), AGORA, fmp={})
    assert cortado.tem_construcao is True and "benfeitorias" in fatores(cortado)


# ----- 2. área construída -------------------------------------------------------

@pytest.mark.parametrize("texto, area", [
    ("Chácara 125 m² (área construída) em Terreno de 1.040 m²", 125),
    ("Imóvel 300m² (construída)", 300),
    ("casa de 180 m2", 180),
    ("área construída de 250,00 m2", 250),
    ("com 320m2 de construção", 320),
    ("Terreno 1.040 m² (área do terreno) 125 m² (área construída)", 125),
    ("Terreno de 1.000 m² (área construída: 200 m²)", 200),
])
def test_area_construida_no_texto(texto, area):
    assert parse_area_construida(texto) == area


def test_area_do_terreno_nao_vira_construida():
    r = pronto(titulo="Chácara 125 m² (área construída) em Terreno de 1.040 m²", descricao="")
    assert r.area_construida_m2 == 125 and r.area_ha == pytest.approx(0.104)
    assert parse_area_construida("Terreno de 5.000 m²") is None


# ----- 3. ramo e tribunal -------------------------------------------------------

@pytest.mark.parametrize("processo, origem, esperado", [
    ("0000123-45.2014.5.15.0001", None, ("trabalho", "TRT15")),
    ("1000123-45.2020.5.02.0001", None, ("trabalho", "TRT2")),
    ("0000456-78.2020.8.26.0001", "Vara do Trabalho", ("estadual", "TJSP")),  # o número manda
    ("0000456-78.2020.8.16.0001", None, ("estadual", "TJPR")),
    ("5000123-45.2020.4.03.6100", None, ("federal", "TRF3")),
    (None, "Tribunal Regional do Trabalho da 15ª Região", ("trabalho", "TRT15")),
    (None, "10ª Vara do Trabalho de São Paulo/SP", ("trabalho", "TRT2")),
    (None, "2ª Vara Federal de Campinas/SP", ("federal", "TRF3")),
    (None, "Justiça Federal", ("federal", None)),
    (None, "3ª Vara Cível do Foro de Atibaia/SP", ("estadual", "TJSP")),
    (None, "Tribunal de Justiça do Estado de São Paulo", ("estadual", "TJSP")),
    (None, "Tribunal de Justica do Parana", ("estadual", "TJPR")),
    (None, "1ª Vara Cível", ("estadual", None)),
    (None, "Caixa Econômica Federal", (None, None)),
    (None, "Banco Santander", (None, None)),
    (None, None, (None, None)),
])
def test_justica_do_leilao(processo, origem, esperado):
    assert justica_do_leilao(processo, origem) == esperado


@pytest.mark.parametrize("origem, tribunal", [
    # sede na lista da 2ª Região
    ("3ª Vara do Trabalho de Santos/SP", "TRT2"),
    ("1ª VARA DO TRABALHO DE SANTO ANDRE - SP", "TRT2"),
    ("1ª e 2ª Varas do Trabalho de Mogi das Cruzes (SP)", "TRT2"),
    ("Vara do Trabalho de Embu / SP", "TRT2"),
    ("Vara do Trabalho de Poá \u2013 SP, leilão unificado", "TRT2"),
    # zona de dúvida
    ("Vara do Trabalho de Mairiporã/SP", None),
    ("Vara do Trabalho de Embu-Guaçu/SP", None),
    ("VARA DO TRABALHO DE ITANHAEM - SP", None),
    # demais municípios do estado
    ("Vara do Trabalho de Atibaia/SP", "TRT15"),
    ("2ª VARA DO TRABALHO DE JUNDIAI-SP", "TRT15"),
    ("1ª e 2ª Varas do Trabalho de São José dos Campos (SP)", "TRT15"),
    ("Vara do Trabalho de Santa Bárbara d'Oeste - SP", "TRT15"),
    ("Vara do Trabalho da Comarca de Registro/SP", "TRT15"),
    # sem SP explícito, outro estado, sede não reconhecida
    ("Vara do Trabalho de São Paulo", None),
    ("Vara do Trabalho de Campinas", None),
    ("Vara do Trabalho/SP", None),
    ("1ª Vara do Trabalho de Goiânia/GO", None),
    ("1ª Vara do Trabalho de Goiânia/GO, imóvel em Campinas/SP", None),
    ("Vara do Trabalho de Cidade Inventada/SP", None),
    ("Varas do Trabalho do Estado de São Paulo/SP", None),
    # mais de uma sede
    ("Vara do Trabalho de Santos/SP e Vara do Trabalho de Cubatão/SP", "TRT2"),
    ("Vara do Trabalho de Santos/SP e Vara do Trabalho de Campinas/SP", None),
    ("Vara do Trabalho de Santos/SP e Vara do Trabalho de Bertioga/SP", None),
    ("Varas do Trabalho de Santos e Campinas/SP", None),
    # a região dita no texto manda sobre a sede
    ("Vara do Trabalho de Mairiporã/SP, TRT 15ª Região", "TRT15"),
])
def test_tribunal_do_trabalho_pela_sede_da_vara(origem, tribunal):
    assert justica_do_leilao(None, origem) == ("trabalho", tribunal)


def test_numero_cnj_manda_sobre_a_sede_da_vara():
    assert justica_do_leilao("0000123-45.2014.5.15.0001", "Vara do Trabalho de Santos/SP") == ("trabalho", "TRT15")


def test_listas_de_sedes_batem_com_a_tabela_de_municipios():
    nomes = {m["nome"] for m in municipios.todos()}
    listados = mod._SEDES_TRT2 + mod._SEDES_EM_DUVIDA
    assert {municipios.achar(n)["nome"] for n in listados} <= nomes
    assert len(mod._trt_por_ibge()) == len(listados) == 48


def test_justica_so_no_leilao_judicial():
    judicial = pronto(modalidade="judicial", origem="Vara do Trabalho de Atibaia")
    assert (judicial.ramo, judicial.tribunal) == ("trabalho", None)
    outro = pronto(modalidade="extrajudicial", origem="Vara do Trabalho de Atibaia")
    assert (outro.ramo, outro.tribunal) == (None, None)


# ----- 4. origem dos sinais -----------------------------------------------------

def test_trecho_e_o_texto_do_anuncio_com_acentos():
    r = pronto(descricao="Sítio em Atibaia. Há usufruto vitalício sobre o imóvel. Aceita parcelamento.")
    assert r.sinais_trechos == {"nua_propriedade": "Há usufruto vitalício sobre o imóvel."}


def test_trecho_longo_e_cortado_em_volta_do_termo():
    frase = "Lote " + "com pasto formado e cerca, " * 20 + "com indisponibilidade averbada, " + "junto ao rio " * 20
    trecho = trechos_dos_sinais(["indisponibilidade"], frase)["indisponibilidade"]
    assert len(trecho) <= TRECHO_MAX and "indisponibilidade" in trecho
    assert trecho.startswith("...") and trecho.endswith("...")


def test_trecho_de_campo_da_fonte_e_de_calculo():
    r = enriquecer(imovel(ocupacao="ocupado", modalidade="judicial", avaliacao=15_000_000,
                          area_ha=0.1, pracas=[Praca(1, "2027-02-01T16:00:00-03:00", 4_500_000)]),
                   AGORA, fmp={3504107: 2.0})
    assert r.sinais_trechos == {
        "ocupado": "Campo de ocupação informado pela fonte: ocupado",
        "preco_vil_risco": "Lance mínimo de R$ 4.500.000 é 30% da avaliação de R$ 15.000.000",
        "area_abaixo_fmp": "Área de 0,10 ha, abaixo da fração mínima de parcelamento de 2 ha do município",
    }


def test_todo_sinal_tem_trecho_e_so_eles():
    r = pronto(descricao="Sítio invadido. Há usufruto. Imóvel destacado de área maior. Consta indisponibilidade.")
    assert r.sinais and set(r.sinais_trechos) == set(r.sinais)
    # registro antigo, sem trecho e sem o texto que o explica: o app fica sabendo disso
    velho = recalcular_derivados(imovel(sinais=["arrendamento"]), AGORA, fmp={})
    assert velho.sinais_trechos["arrendamento"].startswith("Sinal registrado em coleta anterior")


def test_recalcular_separa_indisponibilidade_de_penhoras():
    velho = imovel(descricao="Alertas da fonte: Consta indisponibilidade na matrícula.", sinais=["penhoras_multiplas"])
    assert recalcular_derivados(velho, AGORA, fmp={}).sinais == ["indisponibilidade"]


# ----- 5. data divergente -------------------------------------------------------

def _duas(dias_principal, dias_outro, **outra) -> Imovel:
    quando = lambda dias: (AGORA + timedelta(days=dias)).isoformat()
    dados = {"fonte": "f", "url": "https://www.superbid.net/oferta/x", "proxima_data": quando(dias_outro)}
    dados.update(outra)
    return imovel(pracas=[Praca(1, quando(dias_principal), 100_000)], outras_fontes=[dados])


def test_data_divergente_guarda_o_outro_anuncio():
    r = enriquecer(_duas(30, 2, lance_min=90_000), AGORA, fmp={})
    assert r.data_divergente == {"data": "2026-12-31T07:00:00-03:00", "fonte": "Superbid",
                                 "url": "https://www.superbid.net/oferta/x", "lance_min": 90_000}


@pytest.mark.parametrize("principal, outro", [(30, 30), (30, 40), (30, -1), (2, 2.3)])
def test_data_divergente_so_dia_futuro_e_anterior(principal, outro):
    assert data_divergente(_duas(principal, outro), AGORA) is None


def test_data_divergente_escolhe_a_mais_proxima_e_exige_principal():
    r = _duas(30, 20)
    r.outras_fontes.append({"url": "https://leilao.exemplo.test/2", "proxima_data": "2027-01-05T10:00:00-03:00"})
    achado = data_divergente(r, AGORA)
    assert (achado["data"], achado["fonte"], achado["lance_min"]) == ("2027-01-05T10:00:00-03:00",
                                                                     "leilao.exemplo.test", None)
    sem_data = imovel(outras_fontes=r.outras_fontes)
    assert data_divergente(sem_data, AGORA) is None
    assert nome_do_site("https://www.megaleiloes.com.br/x") == "Mega Leilões"


# ----- 6. indisponibilidade e área maior ----------------------------------------

@pytest.mark.parametrize("frase", [
    "Imóvel cadastrado (em maior área) no INCRA.",
    "Gleba destacada de área maior.",
    "Sítio desmembrado de uma área maior.",
    "Parte de gleba maior.",
    "Lote a desmembrar.",
    "Gleba a ser desmembrada.",
    "Imóvel sem matrícula individualizada.",
    "Parte ideal de imóvel rural, integrante de área maior.",
])
def test_maior_area(frase):
    assert mod._maior_area(_frases(frase)) is True
    assert "maior_area" in detectar_sinais("Sítio em Atibaia", frase)


@pytest.mark.parametrize("frase", [
    "A maior área do sítio é de mata.",
    "Sítio com área maior que a média.",
    "Gleba que pode ser desmembrada em chácaras.",
    "Área apta a desmembrar.",
    "O imóvel não faz parte de área maior.",
    "Caso o lote esteja em área maior, caberá ao arrematante desmembrar.",
    "Na maior área do imóvel há pasto.",
])
def test_maior_area_negada_hipotetica_ou_de_outra_coisa(frase):
    assert mod._maior_area(_frases(frase)) is False


@pytest.mark.parametrize("frase", [
    "Consta hipoteca na matrícula.",
    "Hipoteca em favor do banco.",
    "O imóvel está hipotecado.",
    "Há outros credores habilitados.",
])
def test_penhoras_multiplas_cobre_hipoteca_e_outros_credores(frase):
    assert "penhoras_multiplas" in detectar_sinais("Sítio", frase)


@pytest.mark.parametrize("frase", [
    "Livre de penhoras e hipotecas.",
    "Não há hipoteca registrada.",
    "Consta hipoteca cancelada pela Av.5.",
    "Os credores hipotecários serão intimados.",
    "Caso haja hipoteca, será baixada.",
    "Consta indisponibilidade na matrícula.",
])
def test_penhoras_multiplas_sem_gravame_afirmado(frase):
    assert "penhoras_multiplas" not in detectar_sinais("Sítio", frase)


def test_sinais_novos_pesam_na_nota_com_texto_do_anuncio():
    assert {"indisponibilidade", "maior_area"} <= set(SINAIS)
    r = pronto(descricao="Sítio em maior área. Consta indisponibilidade.")
    pesos = fatores(r)
    assert pesos["maior_area"] == -8 and pesos["indisponibilidade"] == -3 and "penhoras_multiplas" not in pesos
    textos = {f["fator"]: f["texto"] for f in r.nota_fatores}
    assert textos["maior_area"].startswith("o anúncio indica")
    assert textos["indisponibilidade"].startswith("o anúncio menciona")


# ----- nota sem contradição -----------------------------------------------------

def test_classificacao_incerta_nao_soma_bonus_de_imovel_rural():
    incerto = mod.calcular_nota(imovel(tipo="area_rural", confianca_rural=0.6))[1]
    assert {f["fator"] for f in incerto} & {"tipo", "classificacao"} == {"classificacao"}
    certo = mod.calcular_nota(imovel(tipo="area_rural", confianca_rural=0.9))[1]
    assert {f["fator"] for f in certo} & {"tipo", "classificacao"} == {"tipo"}


# ----- 7. cartório e barras invertidas ------------------------------------------

@pytest.mark.parametrize("valor", ["RI local", "CRI", "CRI local", "Cartório local", "Registro de Imóveis local",
                                   "Cartório de Registro de Imóveis competente"])
def test_cartorio_vazio_vira_nulo(valor):
    assert pronto(cartorio=valor).cartorio is None


@pytest.mark.parametrize("valor", ["1º RI local", "RI de Atibaia", "2º CRI de Jundiaí"])
def test_cartorio_informativo_fica(valor):
    assert pronto(cartorio=valor).cartorio == valor


def test_barras_invertidas_saem_dos_textos():
    assert limpar("Rua Primo Dal\\'Bo, \\\"sede\\\"\\nObs") == "Rua Primo Dal'Bo, \"sede\" Obs"
    assert limpar("km 183\\145") == "km 183\\145"  # barra que não é escape fica
    r = recalcular_derivados(imovel(endereco="Rua Dal\\'Bo, 1"), AGORA, fmp={})
    assert r.endereco == "Rua Dal'Bo, 1"


# ----- fusão de anúncios e validação --------------------------------------------

def test_fusao_leva_construcao_e_trechos():
    a = pronto(id="a", matricula="1234", cartorio="RI de Atibaia", descricao="Sítio sem benfeitorias.")
    b = pronto(id="b", fonte="outra", url="https://outro.example.test/lote/2", matricula="1234", cartorio="RI de Atibaia",
               descricao="Sítio com casa sede. Consta indisponibilidade.")
    (unico,) = deduplicar([a, b], {})
    assert unico.tem_construcao is True
    assert unico.sinais_trechos["indisponibilidade"] == "Consta indisponibilidade."


def test_validacao_dos_campos_novos():
    bom = pronto(modalidade="judicial", origem="Vara do Trabalho", descricao="Sítio em maior área.").para_dict()
    assert _validar_apurados(bom, bom["sinais"]) == []
    ruim = {"modalidade": "online", "tem_construcao": "sim", "ramo": "civil", "tribunal": "STJ",
            "sinais_trechos": {"ocupado": "x" * (TRECHO_MAX + 1)}, "data_divergente": {"data": "31/12"}}
    assert len(_validar_apurados(ruim, [])) == 6


# ----- 7. lance divergente e área em hectare, are e centiare --------------------

def _mesmo_dia(lance, dias=30, **outra) -> Imovel:
    r = _duas(30, dias, lance_min=lance, **outra)
    r.pracas = [Praca(1, r.pracas[0].data, 100_000), Praca(2, "2027-02-20T07:00:00-03:00", 60_000)]
    return r


def test_lance_divergente_guarda_o_menor_do_mesmo_dia_ou_sem_data():
    r = _mesmo_dia(98_000)
    r.outras_fontes += [
        {"url": "https://a.exemplo.test/1", "lance_min": 97_000, "proxima_data": None},
        {"url": "https://a.exemplo.test/2", "lance_min": 90_000, "proxima_data": "2027-02-05T07:00:00-03:00"},  # outro dia
    ]
    r = enriquecer(r, AGORA, fmp={})
    assert r.lance_divergente == {"lance_min": 97_000, "fonte": "a.exemplo.test",
                                  "url": "https://a.exemplo.test/1", "data": None}
    assert recalcular_derivados(r, AGORA, fmp={}).lance_divergente == r.lance_divergente
    r.outras_fontes = r.outras_fontes[:1]
    refeito = recalcular_derivados(r, AGORA, fmp={}).lance_divergente
    assert (refeito["lance_min"], refeito["fonte"], refeito["data"]) == (98_000, "Superbid", "2027-01-28T07:00:00-03:00")


@pytest.mark.parametrize("outro", [
    _mesmo_dia(99_600),                 # menos de 0,5%
    _mesmo_dia(100_000),
    _mesmo_dia(130_000),
    _mesmo_dia(60_000),                 # é o lance da 2ª praça do próprio registro
    _mesmo_dia(98_000, dias=20),        # outra data: é caso de data_divergente
    _mesmo_dia(98_000, dias=-1),
    _mesmo_dia(None),
    _mesmo_dia(98_000, url=""),
])
def test_lance_divergente_nao_existe(outro):
    assert enriquecer(outro, AGORA, fmp={}).lance_divergente is None


def test_validacao_do_lance_divergente_e_das_outras_fontes():
    bom = enriquecer(_mesmo_dia(98_000, processo="1000000-00.2025.8.26.0100"), AGORA, fmp={}).para_dict()
    assert bom["lance_divergente"]["lance_min"] == 98_000 and _validar_apurados(bom, bom.get("sinais", [])) == []
    for campo, valor in (("lance_min", 0), ("data", "31/12"), ("url", "x"), ("fonte", ""), ("lance_min", 100_000)):
        ruim = {**bom, "lance_divergente": {**bom["lance_divergente"], campo: valor}}
        assert len(_validar_apurados(ruim, bom.get("sinais", []))) == 1, (campo, valor)
    for campo, valor in (("url", None), ("lance_min", "10"), ("proxima_data", "31/12"), ("processo", "123")):
        ruim = {**bom, "outras_fontes": [{**bom["outras_fontes"][0], campo: valor}]}
        assert len(_validar_apurados(ruim, bom.get("sinais", []))) == 1, (campo, valor)


def test_area_em_centiares_vale_mais_que_o_campo_arredondado_da_fonte():
    r = pronto(titulo="Sítio c/ 21,07,30 hectares", descricao="Sítio com 21,07,30 hectares em Atibaia/SP.", area_ha=21.0)
    assert (r.area_ha, r.area_texto, r.titulo) == (21.073, "21,0730 hectares", "Sítio c/ 21,0730 hectares")
    assert "21,07,30" in r.descricao  # a descrição fica como o anúncio escreveu
    r = pronto(area_ha=5.0, area_texto="05,03,00 hectares")
    assert (r.area_ha, r.area_texto) == (5.03, "5,0300 hectares")


def test_confianca_baixa_pesa_mais_na_nota():
    gleba = dict(titulo="Gleba com 13.000 m²", descricao="", categoria_fonte="Gleba")
    certa, incerta = pronto(**gleba), pronto(**gleba, bairro="Residencial Exemplo", endereco="Rua Fictícia, Qd A, Lt 1")
    assert (incerta.confianca_rural, fatores(incerta)["classificacao"]) == (0.55, -10)
    assert "classificacao" not in fatores(certa) and "tipo" not in fatores(incerta)
