"""Testes do enriquecimento: local, dados do texto, leilão, sinais e nota."""
import json
from datetime import datetime

import pytest

from garimpo import enriquecer as mod
from garimpo import municipios
from garimpo.enriquecer import (
    PESOS_PADRAO,
    calcular_nota,
    carregar_fmp,
    detectar_sinais,
    enriquecer,
    recalcular_derivados,
)
from garimpo.modelo import BRT, SINAIS, Documento, Imovel, Praca

AGORA = datetime(2026, 12, 29, 7, 0, tzinfo=BRT)
ATIBAIA = municipios.achar("Atibaia")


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


# --------------------------------------------------------------------------- #
# Texto, local e escopo
# --------------------------------------------------------------------------- #

def test_limpa_textos_e_corta_descricao():
    r = pronto(titulo="  <b>Sítio</b>&nbsp;Boa Vista  ", descricao="<p>Imóvel rural.</p> " + "palavra " * 400, bairro="  ")
    assert r.titulo == "Sítio Boa Vista"
    assert "<" not in r.descricao and len(r.descricao) <= 1500
    assert r.bairro is None


def test_dados_alem_do_corte_sao_lidos():
    longa = "Imóvel rural em Atibaia. " + "texto neutro " * 200 + ". Matrícula nº 12.345. Há recurso pendente de julgamento."
    r = pronto(descricao=longa)
    assert r.matricula == "12345"
    assert "recurso_pendente" in r.sinais


def test_municipio_oficial_coordenadas_e_distancia():
    r = pronto(municipio="atibaia - sp")
    assert (r.municipio, r.ibge, r.uf) == ("Atibaia", ATIBAIA["ibge"], "SP")
    assert (r.lat, r.lon, r.geo_precisao) == (ATIBAIA["lat"], ATIBAIA["lon"], "municipio")
    assert r.dist_capital_km == round(ATIBAIA["dist_capital_km"])
    assert r.mesorregiao == ATIBAIA["mesorregiao"]


def test_municipio_achado_no_texto():
    r = pronto(municipio=None, titulo="Sítio com 5 ha", descricao="Imóvel rural localizado no município de Atibaia/SP.")
    assert r.municipio == "Atibaia"


def test_coordenada_da_fonte_e_mantida_e_absurda_e_trocada():
    r = pronto(lat=ATIBAIA["lat"] + 0.02, lon=ATIBAIA["lon"], geo_precisao="imovel")
    assert r.lat == ATIBAIA["lat"] + 0.02 and r.geo_precisao == "imovel"
    r = pronto(lat=0.0, lon=0.0, geo_precisao="imovel")
    assert r.lat == ATIBAIA["lat"] and r.geo_precisao == "municipio"


@pytest.mark.parametrize("campos", [
    {"uf": "MG"},
    {"municipio": "Extrema/MG", "descricao": "Sítio próximo ao município de Atibaia."},
    {"municipio": None, "titulo": "Sítio com 5 ha", "descricao": "Belo sítio com pomar."},
])
def test_fora_do_escopo(campos):
    assert enriquecer(imovel(**campos), AGORA, fmp={}) is None


def test_urbano_e_descartado():
    r = enriquecer(imovel(titulo="Apartamento de 60 m² em Atibaia", descricao="Apartamento no centro."), AGORA, fmp={})
    assert r is None


def test_terreno_e_mantido():
    r = pronto(titulo="Lote 5 da quadra B em Atibaia", descricao="Lote em loteamento de chácaras.")
    assert r.tipo == "terreno"


def test_entrada_nao_e_alterada():
    original = imovel(pracas=[Praca(1, "2027-01-15T14:00:00-03:00", 100.0)])
    antes = original.para_dict()
    enriquecer(original, AGORA, fmp={})
    assert original.para_dict() == antes


def test_preenche_campos_do_texto():
    r = pronto(
        descricao="Imóvel rural com área de 12,1 hectares e casa sede de 180 m² de área construída. "
                  "Matrícula nº 45.678 do CRI de Atibaia. Processo 1000123-25.2024.8.26.0048. Imóvel desocupado.",
        titulo="Sítio em Atibaia",
    )
    assert r.area_ha == 12.1 and "12,1" in r.area_texto
    assert r.area_construida_m2 == 180
    assert r.matricula == "45678" and "Atibaia" in r.cartorio
    assert r.processo and r.processo.startswith("1000123-")
    assert r.ocupacao == "desocupado"


def test_dado_da_fonte_prevalece_e_ausente_fica_none():
    r = pronto(area_ha=7.5, matricula="1.234", ocupacao="Ocupado")
    assert (r.area_ha, r.matricula, r.ocupacao) == (7.5, "1234", "ocupado")
    r = pronto(titulo="Sítio em Atibaia", descricao="Sítio.")
    assert r.area_ha is None and r.preco_ha is None and r.processo is None
    assert r.matricula is None and r.ocupacao is None and r.desagio_pct is None


# --------------------------------------------------------------------------- #
# Leilão
# --------------------------------------------------------------------------- #

def test_proxima_praca_e_derivados():
    r = pronto(avaliacao=1_000_000.0, pracas=[
        Praca(2, "2027-02-01T14:00:00-03:00", 500_000.0),
        Praca(1, "2026-12-01T14:00:00-03:00", 1_000_000.0),
    ])
    assert [p.n for p in r.pracas] == [1, 2]
    assert r.proxima_data == "2027-02-01T14:00:00-03:00"
    assert (r.lance_min, r.desagio_pct, r.preco_ha, r.status) == (500_000.0, 50, 100_000.0, "aberto")


def test_proxima_sem_valor_usa_menor_conhecido():
    r = pronto(pracas=[Praca(1, "2026-12-01T14:00:00-03:00", 800.0), Praca(2, "2027-02-01T14:00:00-03:00", None)])
    assert r.lance_min == 800.0


def test_praca_sem_data_e_desagio_negativo():
    r = pronto(avaliacao=100.0, pracas=[Praca(1, "2026-12-01T10:00:00-03:00", 90.0), Praca(2, None, 125.0)])
    assert r.proxima_data is None and r.lance_min == 125.0
    assert r.desagio_pct == -25 and r.status == "aberto"
    assert "desagio" not in fatores(r)


def test_data_sem_hora_vale_ate_o_fim_do_dia():
    r = pronto(pracas=[Praca(0, "2026-12-29", 100.0)])
    assert r.proxima_data == "2026-12-29T23:59:00-03:00"


def test_sem_pracas_usa_lance_do_imovel():
    r = pronto(lance_min=250_000.0, avaliacao=0.0)
    assert r.lance_min == 250_000.0 and r.avaliacao is None and r.status == "aberto"


@pytest.mark.parametrize("informado,esperado", [
    ("aberto", "encerrado"), ("suspenso", "suspenso"), ("cancelado", "cancelado"),
    ("arrematado", "arrematado"), ("sem_lance", "sem_lance"),
])
def test_status_com_pracas_vencidas(informado, esperado):
    r = pronto(status=informado, pracas=[Praca(1, "2026-12-01T14:00:00-03:00", 10.0)])
    assert r.status == esperado and r.proxima_data is None and r.lance_min == 10.0


def test_recalcular_derivados_avanca_o_relogio():
    r = pronto(avaliacao=1000.0, modalidade="judicial", pracas=[
        Praca(1, "2027-01-10T14:00:00-03:00", 800.0), Praca(2, "2027-02-01T14:00:00-03:00", 400.0),
    ])
    assert r.lance_min == 800.0 and "preco_vil_risco" not in r.sinais
    depois = recalcular_derivados(r, datetime(2027, 1, 11, tzinfo=BRT), fmp={})
    assert depois.lance_min == 400.0 and depois.desagio_pct == 60
    assert "preco_vil_risco" in depois.sinais and fatores(depois)["desagio"] == 25
    assert recalcular_derivados(r, datetime(2027, 3, 1, tzinfo=BRT), fmp={}).status == "encerrado"


def test_reenriquecer_nao_muda_nem_perde_dados():
    longa = "Sítio com casa. " + "texto neutro " * 200 + ". Há nascente. Há recurso pendente de julgamento."
    r = pronto(descricao=longa, categoria_fonte="Rural",
               pracas=[Praca(1, "2027-01-10T14:00:00-03:00", 800.0)], avaliacao=1000.0)
    publicado = Imovel.de_dict(r.para_dict())
    assert enriquecer(publicado, AGORA, fmp={}).para_dict() == r.para_dict()
    assert recalcular_derivados(publicado, AGORA, fmp={}).para_dict() == r.para_dict()


# --------------------------------------------------------------------------- #
# Sinais
# --------------------------------------------------------------------------- #

POSITIVOS = {
    "fracao_ideal": [
        "Leilão de parte ideal do sítio.",
        "Fração ideal de 25% da gleba.",
        "Venda de 50% (cinquenta por cento) do imóvel rural.",
        "Correspondente a 1/3 do imóvel.",
        "Percentual de 25% do imóvel.",
        "Metade ideal pertencente ao executado.",
        "Penhora da quota-parte do executado na fazenda.",
        "Cota parte de 1/6 do sítio.",
        "Metade do imóvel.",
        "Imóvel sem benfeitorias, fração ideal de 50% do imóvel.",
        "20% (vinte por cento) da nua propriedade do imóvel.",
        "Fração de 5% pertencente ao executado de um lote de terras.",
        "(25%) Imóvel Rural, Estância Ramos.",
    ],
    "direitos_possessorios": [
        "Direitos possessórios sobre uma gleba.",
        "Leilão dos direitos de posse.",
        "Venda somente da posse do imóvel.",
        "Posse do imóvel sem escritura.",
        "Direitos hereditários.",
        "Cessão de direitos registrada em instrumento particular.",
        "Os direitos que o executado possui sobre o imóvel.",
        "Direitos de compromissário comprador.",
        "Penhora dos direitos aquisitivos.",
        "Leilão dos direitos do devedor fiduciante.",
        "Direitos do compromissário comprador.",
        "Direitos decorrentes da promessa de compra e venda.",
        "Direitos sobre chácara de 2 ha.",
        "DIREITOS - 33% - Chácara.",
        "DIREITOS | Sítio em Atibaia.",
    ],
    "nua_propriedade": [
        "Leilão da nua-propriedade do sítio.",
        "Imóvel com reserva de usufruto vitalício.",
        "Usufruto em favor de Maria de Souza.",
        "Usufruto vitalício que somente será extinto com a morte da usufrutuária.",
    ],
    "arrendamento": [
        "Área arrendada para plantio de cana.",
        "Há contrato de parceria agrícola em vigor.",
        "Imóvel objeto de comodato.",
        "Existe arrendamento até 2028.",
    ],
    "debitos_arrematante": [
        "Os débitos de IPTU correrão por conta do arrematante.",
        "ITR em atraso ficará a cargo do comprador.",
        "As dívidas de condomínio são de responsabilidade do adquirente.",
        "Tributos: Sob responsabilidade do comprador.",
        "Os débitos condominiais, de natureza propter rem, ficarão a cargo do arrematante.",
        "Há débitos de IPTU, ficando a cargo do arrematante.",
        "Condomínio: sob responsabilidade do comprador.",
        "O arrematante arcará com eventuais débitos de IPTU.",
        "Caberá ao arrematante o pagamento dos débitos existentes.",
        "Há débitos de ITR, ficando estes por conta do arrematante.",
        "Salvo disposição em contrário, os débitos de IPTU serão de responsabilidade do arrematante.",
    ],
    "passivo_ambiental": [
        "Consta embargo ambiental.",
        "Há área embargada.",
        "Auto de infração ambiental lavrado em 2020.",
        "Multa aplicada pelo IBAMA.",
        "Autuação da CETESB averbada.",
        "Firmado TAC com o Ministério Público.",
        "Obrigação de recuperação de área degradada.",
        "Proprietário autuado por desmatamento.",
    ],
    "sem_georreferenciamento": [
        "Imóvel não georreferenciado.",
        "Área sem georreferenciamento.",
        "Georreferenciamento pendente.",
        "Georreferenciamento por conta do arrematante.",
        "O imóvel não possui georeferenciamento.",
    ],
    "penhoras_multiplas": [
        "Constam diversas penhoras.",
        "Av.3 penhora do Banco X; Av.5 penhora da Fazenda Nacional; R.8 penhora trabalhista.",
        "Há penhora na 1ª Vara, penhora na 2ª Vara e penhora fiscal.",
    ],
    "recurso_pendente": [
        "Há recurso pendente de julgamento.",
        "Agravo de instrumento ainda pendente.",
        "Embargos de terceiro pendentes.",
        "O bem encontra-se sub judice.",
    ],
    "condominio_rural": [
        "Lote em condomínio de chácaras.",
        "Loteamento de chácaras Recanto.",
        "Chácaras de recreio.",
        "Fração de terras mantida em condomínio com outros proprietários.",
    ],
    "sem_matricula": [
        "Imóvel sem matrícula.",
        "O imóvel não possui matrícula.",
        "Imóvel rural não registrado.",
    ],
}

NEGATIVOS = {
    "fracao_ideal": [
        "Apartamento com a fração ideal de 1,7857% no terreno e coisas de uso comum do edifício.",
        "Unidade com fração ideal nas áreas comuns.",
        "A totalidade do imóvel, e não apenas parte ideal.",
        "Resguardada a quota-parte do cônjuge sobre o produto da arrematação.",
        "Rateio da cota parte das despesas do condomínio.",
        "Reserva legal correspondente a 20% do imóvel.",
        "20% do imóvel é composto por mata nativa.",
        "Sinal de 25% do valor do lance.",
        "Lance mínimo de 50% da avaliação.",
        "Venda de 100% do imóvel.",
        "Fração ideal equivalente a 2,632670% no respectivo terreno.",
        "Financiamento de até 80% do imóvel.",
    ],
    "direitos_possessorios": [
        "O arrematante será imitido na posse do imóvel.",
        "As despesas com a imissão na posse do imóvel correm por conta do comprador.",
        "A posse do imóvel será transferida após o registro.",
        "É vedada a cessão de direitos da arrematação.",
        "Assegurado ao fiduciante o direito de preferência.",
        "Não se trata de direitos possessórios.",
        "Sítio na Rua dos Direitos Humanos.",
        "Com os direitos sobre a área de uso comum.",
    ],
    "nua_propriedade": [
        "Usufruto extinto.",
        "Averbada a extinção do usufruto. Antes havia reserva de usufruto vitalício.",
        "Imóvel livre de usufruto.",
        "Área de lazer para o usufruto de toda a família.",
    ],
    "arrendamento": [
        "Ótimo para arrendamento.",
        "Terra com potencial de arrendamento.",
        "Não há contrato de arrendamento.",
        "Programa de Arrendamento Residencial.",
        "Operação de arrendamento mercantil.",
        "Intimem-se eventuais arrendatários.",
    ],
    "debitos_arrematante": [
        "Não há débitos a cargo do arrematante.",
        "Os débitos de IPTU não serão de responsabilidade do arrematante.",
        "Os débitos de IPTU sub-rogam-se no preço, ficando por conta do arrematante as despesas de transferência.",
        "Correrão por conta do arrematante as despesas de transferência, exceto débitos de IPTU e demais taxas e impostos.",
        "Débitos de IPTU a cargo do arrematante, salvo os anteriores, que se sub-rogam no preço.",
        "Os impostos, inclusive IPTU, a partir da arrematação, ficarão a cargo do arrematante.",
        "Imóvel com gravame/penhora/indisponibilidade averbada na matrícula. Regularização por conta do adquirente.",
        "Caberá ao arrematante verificar a existência de débitos.",
        "Tributos incidentes sobre a transferência por conta do comprador.",
        "Os débitos fiscais serão sub-rogados no preço e o arrematante arcará com a comissão.",
    ],
    "passivo_ambiental": [
        "Não consta embargo ambiental.",
        "Área sem passivo ambiental.",
        "Cabe ao arrematante verificar eventuais passivos ambientais.",
        "É proibido o desmatamento.",
        "Imóvel inscrito no CAR, conforme orientação da CETESB.",
        "Opostos embargos à execução.",
    ],
    "sem_georreferenciamento": [
        "Imóvel georreferenciado e certificado.",
        "Caso o imóvel não esteja georreferenciado, o adquirente deverá providenciar.",
        "O georreferenciamento, quando exigido, correrá por conta do arrematante.",
    ],
    "penhoras_multiplas": [
        "Imóvel livre de penhoras.",
        "Livre de penhora, de outra penhora ou de qualquer penhora.",
        "Av.03, a penhora exequenda.",
        "Auto de penhora às fls. 10. Laudo de penhora juntado. A penhora exequenda foi averbada.",
        "Sem penhora, sem penhora e sem penhora.",
        "Imóvel com gravame/penhora/indisponibilidade averbada na matrícula.",
    ],
    "recurso_pendente": [
        "Dos autos não consta recursos ou causa pendente de julgamento.",
        "Não há recurso pendente de julgamento.",
        "Pagamento com recursos próprios ou recursos do FGTS.",
        "Inexiste agravo de instrumento pendente.",
    ],
    "condominio_rural": [
        "O exequente é o Condomínio Edifício Central.",
        "Sítio no bairro das Chácaras.",
        "Fração ideal de um edifício em condomínio edilício.",
    ],
    "sem_matricula": [
        "Leiloeiro matriculado na Junta Comercial.",
        "Matrícula nº 123.",
        "Caso o imóvel não possua matrícula, o comprador deverá regularizar.",
        "Imóvel rural não registrado no CAR.",
    ],
}


@pytest.mark.parametrize("sinal,frase", [(s, f) for s, fs in POSITIVOS.items() for f in fs])
def test_sinal_positivo(sinal, frase):
    assert sinal in detectar_sinais("Sítio", frase, "sitio")


@pytest.mark.parametrize("sinal,frase", [(s, f) for s, fs in NEGATIVOS.items() for f in fs])
def test_sinal_negativo(sinal, frase):
    assert sinal not in detectar_sinais("Sítio", frase, "sitio")


def test_negacao_atravessa_virgulas_so_na_enumeracao_de_onus():
    texto = "Livre de dívidas, recurso pendente ou embargo ambiental."
    assert detectar_sinais("Sítio", texto, "sitio") == []


def test_formulas_de_edital_nao_geram_sinal():
    texto = (
        "O edital será publicado no sítio do leiloeiro www.exemplo.test. Ficam intimados eventuais ocupantes do imóvel. "
        "O imóvel será vendido no estado de ocupação e conservação em que se encontra. "
        "Dos autos não consta recursos ou causa pendente de julgamento."
    )
    assert detectar_sinais("Sítio", texto, "sitio") == []


def test_lote_de_loteamento_so_conta_para_chacara():
    frase = "Lote nº 12 da quadra B do loteamento Santa Fé."
    assert "condominio_rural" in detectar_sinais("Chácara", frase, "chacara")
    assert "condominio_rural" not in detectar_sinais("Sítio", frase, "sitio")


def test_ocupado_segue_o_detector_de_texto():
    assert "ocupado" in pronto(descricao="Sítio. O imóvel encontra-se ocupado.").sinais
    assert "ocupado" not in pronto(descricao="Sítio. Intimados eventuais ocupantes.").sinais


def test_preco_vil_so_em_judicial_e_abaixo_da_metade():
    def sinais(modalidade, lance):
        return pronto(modalidade=modalidade, avaliacao=1000.0, pracas=[Praca(2, None, lance)]).sinais

    assert "preco_vil_risco" in sinais("judicial", 499.0)
    assert "preco_vil_risco" not in sinais("judicial", 500.0)
    assert "preco_vil_risco" not in sinais("extrajudicial", 100.0)


def test_sem_matricula_nunca_por_omissao_nem_com_matricula():
    assert "sem_matricula" not in pronto().sinais
    assert "sem_matricula" not in pronto(matricula="99", descricao="Sítio. Benfeitoria sem matrícula.").sinais


def test_area_abaixo_fmp(tmp_path):
    arquivo = tmp_path / "fmp.json"
    arquivo.write_text(json.dumps({str(ATIBAIA["ibge"]): {"fmp_ha": 6}}), encoding="utf-8")
    tabela = carregar_fmp(arquivo)
    assert "area_abaixo_fmp" in enriquecer(imovel(), AGORA, fmp=tabela).sinais
    assert "area_abaixo_fmp" not in enriquecer(imovel(area_ha=6.0), AGORA, fmp=tabela).sinais


def test_fmp_lida_do_arquivo_padrao_e_ausencia_desliga(tmp_path, monkeypatch):
    arquivo = tmp_path / "fmp_sp.json"
    monkeypatch.setattr(mod, "ARQUIVO_FMP", arquivo)
    carregar_fmp.cache_clear()
    assert "area_abaixo_fmp" not in enriquecer(imovel(), AGORA).sinais
    arquivo.write_text(json.dumps({str(ATIBAIA["ibge"]): {"fmp_ha": 6}}), encoding="utf-8")
    carregar_fmp.cache_clear()
    assert "area_abaixo_fmp" in enriquecer(imovel(), AGORA).sinais
    carregar_fmp.cache_clear()


def test_fmp_ilegivel_desliga_com_aviso(tmp_path, caplog):
    arquivo = tmp_path / "ruim.json"
    arquivo.write_text("{", encoding="utf-8")
    assert carregar_fmp(arquivo) == {}
    assert "ilegível" in caplog.text


def test_sinais_na_ordem_do_modelo():
    r = pronto(descricao="Sítio. Parte ideal. Direitos possessórios. O imóvel encontra-se ocupado.")
    assert r.sinais == [s for s in SINAIS if s in r.sinais]
    assert {"fracao_ideal", "direitos_possessorios", "ocupado"} <= set(r.sinais)


# --------------------------------------------------------------------------- #
# Nota
# --------------------------------------------------------------------------- #

def test_nota_com_fatores_positivos():
    r = pronto(
        area_ha=5.0, matricula="123", docs=[Documento("edital", "https://exemplo.test/e.pdf")],
        descricao="Sítio com casa sede, nascente e pomar.", avaliacao=1000.0, pracas=[Praca(1, None, 500.0)],
    )
    assert fatores(r) == {
        "desagio": 25, "distancia": 12, "area": 8, "benfeitorias": 6, "atributos_naturais": 4,
        "matricula": 3, "edital": 2,
    }
    assert r.nota == 100  # 50 + 60, limitada a 100
    textos = {f["fator"]: f["texto"] for f in r.nota_fatores}
    assert textos["desagio"] == "50% abaixo da avaliação"
    assert textos["distancia"].startswith(f"a {r.dist_capital_km} km de São Paulo")
    absolutos = [abs(f["pontos"]) for f in r.nota_fatores]
    assert absolutos == sorted(absolutos, reverse=True)


def test_nota_com_sinais_negativos_e_piso_zero():
    r = pronto(descricao="Sítio. Direitos possessórios de parte ideal, com reserva de usufruto. Imóvel sem matrícula.")
    f = fatores(r)
    assert (f["direitos_possessorios"], f["fracao_ideal"], f["nua_propriedade"], f["sem_matricula"]) == (-35, -30, -30, -15)
    assert r.nota == 0
    assert r.nota_fatores[0]["fator"] == "direitos_possessorios"


@pytest.mark.parametrize("km,pontos", [(100, 12), (150, 8), (200, 4), (250, None), (300, None), (301, -5), (None, None)])
def test_faixas_de_distancia(km, pontos):
    _, lista = calcular_nota(imovel(dist_capital_km=km))
    assert {f["fator"]: f["pontos"] for f in lista}.get("distancia") == pontos


@pytest.mark.parametrize("ha,pontos", [
    (0.1, -5), (0.3, None), (0.5, 8), (20, 8), (21, 4), (50, 4), (100, None), (201, -5), (None, None),
])
def test_faixas_de_area(ha, pontos):
    _, lista = calcular_nota(imovel(area_ha=ha))
    assert {f["fator"]: f["pontos"] for f in lista}.get("area") == pontos


@pytest.mark.parametrize("frase", [
    "Comarca de Casa Branca.", "A 5 km da sede do município.", "Bairro da Represa.", "Estrada do Córrego.",
    "Divisa ao nascente com João.", "Sítio em Rio Claro.", "Loteamento residencial.", "Sem casa e sem benfeitorias.",
    "Leiloeiro com sede na Rua X.",
])
def test_nomes_de_lugar_nao_pontuam(frase):
    _, lista = calcular_nota(imovel(titulo="Sítio", descricao=frase))
    assert lista == []


def test_pesos_configuraveis():
    r = enriquecer(imovel(), AGORA, {"dist_ate_100": 0, "area_05_a_20": 1}, fmp={})
    assert "distancia" not in fatores(r) and fatores(r)["area"] == 1
    assert PESOS_PADRAO["dist_ate_100"] == 12
    with pytest.raises(ValueError, match="inexistente"):
        calcular_nota(imovel(), {"inexistente": 1})
