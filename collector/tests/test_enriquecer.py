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
from garimpo.texto import mascarar_documentos, tem_documento_pessoal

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
    assert "preco_vil_risco" in depois.sinais and fatores(depois)["desagio"] == 15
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
        "(25%) Imóvel Rural, Estância Modelo.",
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
        "tipo": 10, "desagio": 15, "distancia": 12, "area": 8, "benfeitorias": 6,
        "atributos_naturais": 4, "matricula": 3, "edital": 2,
    }
    assert r.nota == 100  # 40 + 60: só o imóvel ideal chega ao teto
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


@pytest.mark.parametrize("km,pontos", [
    (2, -6), (24, -6), (25, 12), (120, 12), (121, 8), (180, 8), (181, 4), (250, 4), (251, None),
    (350, None), (351, -5), (None, None),
])
def test_faixas_de_distancia(km, pontos):
    _, lista = calcular_nota(imovel(dist_capital_km=km))
    assert {f["fator"]: f["pontos"] for f in lista}.get("distancia") == pontos


@pytest.mark.parametrize("ha,pontos", [
    (0.05, -10), (0.1, -5), (0.19, -5), (0.2, 4), (0.3, 4), (0.5, 8), (20, 8), (21, 4), (50, 4),
    (51, None), (100, None), (101, -5), (300, -5), (301, -10), (None, -4),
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
    assert not {"benfeitorias", "atributos_naturais"} & {f["fator"] for f in lista}


def test_pesos_configuraveis():
    r = enriquecer(imovel(area_ha=5.0), AGORA, {"dist_ate_120": 0, "area_05_a_20": 1}, fmp={})
    assert "distancia" not in fatores(r) and fatores(r)["area"] == 1
    assert PESOS_PADRAO["dist_ate_120"] == 12
    with pytest.raises(ValueError, match="inexistente"):
        calcular_nota(imovel(), {"inexistente": 1})


def _fator(lista, nome):
    return {f["fator"]: f["pontos"] for f in lista}.get(nome)


@pytest.mark.parametrize("campos,pontos", [
    (dict(tipo="sitio"), 10), (dict(tipo="chacara"), 10), (dict(tipo="haras"), 6),
    (dict(tipo="fazenda"), 3), (dict(tipo="gleba"), 3), (dict(tipo="area_rural"), 3),
    (dict(tipo="terreno"), -8),
    # lote em loteamento de chácaras: vale o alerta próprio, sem o desconto de terreno
    (dict(tipo="terreno", sinais=["condominio_rural"]), None),
])
def test_tipo_do_imovel_pesa_na_nota(campos, pontos):
    _, lista = calcular_nota(imovel(**campos))
    assert _fator(lista, "tipo") == pontos


def test_classificacao_incerta_so_desconta_fora_dos_terrenos():
    assert _fator(calcular_nota(imovel(tipo="sitio", confianca_rural=0.7))[1], "classificacao") == -5
    assert _fator(calcular_nota(imovel(tipo="sitio", confianca_rural=0.98))[1], "classificacao") is None
    assert _fator(calcular_nota(imovel(tipo="terreno", confianca_rural=0.4))[1], "classificacao") is None


def test_preco_e_data_ausentes_descontam():
    sem_nada = imovel(modalidade="judicial")
    _, lista = calcular_nota(sem_nada)
    assert _fator(lista, "preco") == -12 and _fator(lista, "data") == -5
    completo = imovel(modalidade="judicial", lance_min=500000.0, proxima_data="2027-02-10T14:00:00-03:00")
    _, lista = calcular_nota(completo)
    assert _fator(lista, "preco") is None and _fator(lista, "data") is None
    # venda direta não tem praça; leilão já encerrado não é punido pela falta de data futura
    assert _fator(calcular_nota(imovel(modalidade="venda_direta"))[1], "data") is None
    assert _fator(calcular_nota(imovel(modalidade="judicial", status="encerrado"))[1], "data") is None
    passado = imovel(modalidade="judicial", pracas=[Praca(1, "2026-01-10T14:00:00-03:00", 1.0)])
    assert _fator(calcular_nota(passado)[1], "data") is None
    assert _fator(calcular_nota(imovel(lance_min=10_000_000.01))[1], "preco") == -6
    assert _fator(calcular_nota(imovel(lance_min=10_000_000.0))[1], "preco") is None


def test_nota_nao_premia_o_que_nao_serve_para_casa_de_campo():
    """Casos reais que antes ficavam perto de 100."""
    terreno_na_capital = imovel(tipo="terreno", confianca_rural=0.4, dist_capital_km=2, area_ha=1.2,
                                lance_min=37_000_000.0, avaliacao=74_000_000.0, desagio_pct=50,
                                matricula="1", proxima_data="2027-02-10T14:00:00-03:00",
                                modalidade="judicial")
    sitio_perto = imovel(tipo="sitio", confianca_rural=0.98, dist_capital_km=70, area_ha=4.8,
                         lance_min=600_000.0, avaliacao=1_000_000.0, desagio_pct=40, matricula="2",
                         proxima_data="2027-02-10T14:00:00-03:00", modalidade="judicial")
    nota_terreno, _ = calcular_nota(terreno_na_capital)
    nota_sitio, _ = calcular_nota(sitio_perto)
    assert nota_terreno <= 50 < 80 <= nota_sitio


# ----- indisponibilidade e ações sobre o imóvel --------------------------------
_FRASES_QUE_ACENDEM = [
    ("recurso_pendente",
     'O comprador deverá ter ciência da ação judicial em trâmite.'),
    ("recurso_pendente",
     'Caberá ao arrematante acompanhar a ação judicial em curso.'),
    ("recurso_pendente",
     'Ação judicial - proc. 1000000-00.2026.8.26.0100em trâmite na Vara Cível.'),
    ("recurso_pendente",
     'Ciência da ação judicial, processo nº 1000000-00.2026.8.26.0100 em trâmite perante a 3ª Vara.'),
    ("recurso_pendente",
     'a. Ocupado b. Ação judicial - indenizatória - proc. nº 1000000-00.2026.8.26.0100 em trâmite na Vara Cível.'),
    # fórmula dos anúncios da Caixa: antes não acendia (uma só penhora), mas cita a averbação
    ("indisponibilidade",
     'Imóvel com gravame/penhora/indisponibilidade averbada na matrícula.'),
    ("indisponibilidade",
     'Alertas da fonte: Consta indisponibilidade na matrícula.'),
    ("indisponibilidade",
     'Alertas da fonte: Descrição cita "sem benfeitorias": pode ser só terreno; Consta indisponibilidade na matrícula.'),
    ("indisponibilidade",
     'Há indisponibilidade de bens averbada.'),
    ("indisponibilidade",
     'Av.7 - Indisponibilidade dos bens do executado.'),
    ("indisponibilidade",
     'R.5/12.345: penhora; Av.6: indisponibilidade decretada pelo juízo.'),
    ("indisponibilidade",
     'Averbação de indisponibilidade na matrícula do imóvel.'),
    ("indisponibilidade",
     'Constam na matrícula hipoteca, penhora e indisponibilidade.'),
    ("indisponibilidade",
     'Consta na matrícula a indisponibilidade dos bens.'),
    ("indisponibilidade",
     'Imóvel com indisponibilidade averbada.'),
    ("indisponibilidade",
     'O imóvel encontra-se com indisponibilidade de bens.'),
    ("indisponibilidade",
     'O imóvel se encontra com indisponibilidade.'),
    ("indisponibilidade",
     'Caberá ao arrematante providenciar a baixa da indisponibilidade de bens.'),
    ("indisponibilidade",
     'As indisponibilidades averbadas serão canceladas após a arrematação.'),
    ("indisponibilidade",
     'Não há penhoras, mas consta indisponibilidade de bens.'),
    ("indisponibilidade",
     'Imóvel sem benfeitorias e consta indisponibilidade de bens.'),
    ("indisponibilidade",
     'Há várias indisponibilidades sobre o imóvel.'),
    ("indisponibilidade",
     'Existem indisponibilidades na matrícula.'),
    ("indisponibilidade",
     'Indisponibilidade de bens do proprietário averbada sob o n. 9.'),
    ("recurso_pendente",
     'Alertas da fonte: Existe ação judicial ligada ao imóvel.'),
    ("recurso_pendente",
     'Observação: Existência de discussão em ação de usucapião acerca da alegação de que parte do imóvel corresponderia a terreno de marinha, questão que poderá acarretar eventuais ônus.'),
    ("recurso_pendente",
     'Há ação anulatória em trâmite.'),
    ("recurso_pendente",
     'Pende ação reivindicatória sobre a gleba.'),
    ("recurso_pendente",
     'Foram opostos embargos de terceiro (proc. n. 100).'),
    ("recurso_pendente",
     'Consta ação judicial em andamento sobre o imóvel.'),
    ("recurso_pendente",
     'Existem ações judiciais pendentes.'),
    ("recurso_pendente",
     'Imóvel objeto de ação judicial em curso.'),
    ("recurso_pendente",
     'Há ação em andamento envolvendo o imóvel.'),
    ("recurso_pendente",
     'Há ações judiciais relacionadas à área.'),
    ("recurso_pendente",
     'Ação de usucapião proposta por terceiro.'),
    ("recurso_pendente",
     'Ação judicial que se encontra em andamento.'),
    ("recurso_pendente",
     'Pendente ação judicial.'),
    ("recurso_pendente",
     'Não há penhoras, mas há ação anulatória em curso.'),
]


_FRASES_QUE_NAO_ACENDEM = [
    ("indisponibilidade",
     'Não há indisponibilidade de bens.'),
    ("indisponibilidade",
     'Não consta indisponibilidade na matrícula.'),
    ("indisponibilidade",
     'Inexistência de indisponibilidade averbada.'),
    ("indisponibilidade",
     'Livre de ônus, penhoras e indisponibilidades na matrícula.'),
    ("indisponibilidade",
     'Sem indisponibilidade de bens.'),
    ("indisponibilidade",
     'Não há penhoras, hipotecas ou indisponibilidade de bens.'),
    ("indisponibilidade",
     'Não foi averbada indisponibilidade.'),
    ("indisponibilidade",
     'Indisponibilidade de bens: nada consta.'),
    ("indisponibilidade",
     'Indisponibilidade de bens: não há.'),
    ("indisponibilidade",
     'Nada consta quanto à indisponibilidade de bens.'),
    ("indisponibilidade",
     'Eventuais indisponibilidades de bens serão resolvidas pelo juízo.'),
    ("indisponibilidade",
     'Caso haja indisponibilidade de bens, o arrematante será informado.'),
    ("indisponibilidade",
     'Indisponibilidades na matrícula, se houver, serão baixadas.'),
    ("indisponibilidade",
     'O leiloeiro não responde por indisponibilidade do sistema ou da internet.'),
    ("indisponibilidade",
     'Não nos responsabilizamos em caso de indisponibilidade de energia.'),
    ("indisponibilidade",
     'Há indisponibilidade do sistema aos domingos.'),
    ("indisponibilidade",
     'Consulta à Central Nacional de Indisponibilidade de Bens.'),
    ("indisponibilidade",
     'Não poderão participar do leilão pessoas com indisponibilidade de bens.'),
    ("indisponibilidade",
     'Consta indisponibilidade cancelada pela Av.9.'),
    ("indisponibilidade",
     'A indisponibilidade de bens averbada na Av.5 foi levantada.'),
    ("indisponibilidade",
     'O imóvel tem indisponibilidade para visitação.'),
    ("indisponibilidade",
     'Certidão negativa de indisponibilidade de bens.'),
    ("recurso_pendente",
     'Não há ação judicial em andamento sobre o imóvel.'),
    ("recurso_pendente",
     'Inexistência de ações judiciais pendentes.'),
    ("recurso_pendente",
     'Livre de ônus e de ações judiciais relacionadas ao imóvel.'),
    ("recurso_pendente",
     'Eventuais ações judiciais em curso são de responsabilidade do arrematante.'),
    ("recurso_pendente",
     'Ações judiciais pendentes, se houver, correrão por conta do comprador.'),
    ("recurso_pendente",
     'O arrematante assume ações judiciais que venham a ser ligadas ao imóvel.'),
    ("recurso_pendente",
     'Não consta nos autos ação anulatória.'),
    ("recurso_pendente",
     'Não existem embargos de terceiro.'),
    ("recurso_pendente",
     'O arrematante deverá ingressar com ação reivindicatória.'),
    ("recurso_pendente",
     'Caberá ao arrematante propor ação de usucapião.'),
    ("recurso_pendente",
     'A ação anulatória da arrematação deverá ser proposta em autos próprios.'),
    ("recurso_pendente",
     'A invalidação poderá ser pleiteada por ação anulatória.'),
    ("recurso_pendente",
     'O prazo para embargos de terceiro é de cinco dias.'),
    ("recurso_pendente",
     'Embargos de terceiro poderão ser opostos (art. 675 do CPC).'),
    ("recurso_pendente",
     'Ação de usucapião extinta.'),
    ("recurso_pendente",
     'Leilão decorrente de ação judicial em andamento.'),
    ("recurso_pendente",
     'Venda oriunda de ação judicial de cobrança.'),
    ("recurso_pendente",
     'Há ação judicial.'),
]


@pytest.mark.parametrize("sinal,frase", _FRASES_QUE_ACENDEM)
def test_indisponibilidade_e_acao_acendem_o_sinal(sinal, frase):
    assert sinal in detectar_sinais("Sítio em Atibaia", frase)


@pytest.mark.parametrize("sinal,frase", _FRASES_QUE_NAO_ACENDEM)
def test_indisponibilidade_e_acao_negadas_ou_genericas_nao_acendem(sinal, frase):
    assert sinal not in detectar_sinais("Sítio em Atibaia", frase)


@pytest.mark.parametrize("frase, esperado", [
    ("O imóvel se encontra arrendado.", ["arrendamento"]),
    ("Os lotes se acham arrendados para pastagem.", ["arrendamento"]),
    ("Caso o imóvel se encontre arrendado, caberá ao arrematante respeitar o contrato.", []),
    ("Se o imóvel estiver arrendado, o arrematante assume o contrato.", []),
])
def test_se_reflexivo_nao_vira_hipotese(frase, esperado):
    assert sorted(mod.detectar_sinais(frase)) == esperado


# ----- documentos pessoais nunca ficam guardados ---------------------------------------------

_CPF = "123.456.789-09"
_CNPJ = "12.345.678/0001-95"


def _com_documentos():
    return imovel(
        titulo="Sítio Santa Rita, executado portador do CPF 123.456.789-09",
        descricao=("Sítio com 12 hectares em Atibaia/SP, matrícula 4.321 do CRI de Atibaia. "
                   "Imóvel ocupado pelo executado Fulano de Tal, CPF nº 123.456.789-09 e RG 12.345.678-9. "
                   "Consta penhora em favor de Empresa Exemplo Ltda, CNPJ 12.345.678/0001-95. "
                   "CCIR 638.012.004.561-8."),
        endereco="Estrada Municipal, km 3 (CPF 123.456.789-09)",
    )


def _textos_guardados(imovel):
    return [imovel.titulo, imovel.descricao, imovel.endereco or "", imovel.construcao_trecho or "",
            *imovel.sinais_trechos.values()]


def test_cpf_cnpj_e_rg_do_anuncio_nao_ficam_guardados():
    lido = enriquecer(_com_documentos(), AGORA, fmp={})
    assert lido is not None
    for texto in _textos_guardados(lido):
        assert _CPF not in texto and _CNPJ not in texto and "12.345.678-9" not in texto
        assert not tem_documento_pessoal(texto)
    assert "***.***.***-**" in lido.descricao
    # o que não é documento pessoal continua legível, e o imóvel é lido do mesmo jeito
    assert "638.012.004.561-8" in lido.descricao
    assert lido.matricula == "4321" or lido.matricula == "4.321"
    assert lido.area_ha == 12
    assert "ocupado" in lido.sinais
    assert _CPF not in lido.sinais_trechos["ocupado"]


def test_registro_antigo_tem_os_documentos_apagados_no_recalculo():
    antigo = enriquecer(_com_documentos(), AGORA, fmp={})
    # como se tivesse sido guardado antes de a máscara existir
    antigo.descricao = antigo.descricao.replace("***.***.***-**", _CPF)
    antigo.sinais_trechos = {s: t.replace("***.***.***-**", _CPF) for s, t in antigo.sinais_trechos.items()}
    antigo.construcao_trecho = "Casa do caseiro, CPF 123.456.789-09"
    assert any(tem_documento_pessoal(t) for t in _textos_guardados(antigo))
    refeito = recalcular_derivados(antigo, AGORA, fmp={})
    assert not any(tem_documento_pessoal(t) for t in _textos_guardados(refeito))
    assert len(refeito.descricao) == len(antigo.descricao)


def test_mascara_e_idempotente_e_poupa_numeros_do_imovel():
    texto = ("CPF 123.456.789-09, CNPJ 12.345.678/0001-95, processo 0005352-33.1999.8.26.0564, "
             "CCIR 638.012.004.561-8, área de 123.456,78 m², avaliação de R$ 1.234.567,89, "
             "matrícula 12.345, CIB 1.234.567-8, telefone (11) 3333-4444")
    uma = mascarar_documentos(texto)
    assert mascarar_documentos(uma) == uma and len(uma) == len(texto)
    assert _CPF not in uma and _CNPJ not in uma
    for mantido in ("0005352-33.1999.8.26.0564", "638.012.004.561-8", "123.456,78", "1.234.567,89",
                    "12.345", "1.234.567-8", "3333-4444"):
        assert mantido in uma
    assert not tem_documento_pessoal(uma) and tem_documento_pessoal(texto)
    assert not tem_documento_pessoal(None) and not tem_documento_pessoal(12)


# ----- frases de edital e de matrícula que apareceram com a leitura completa das páginas -----

@pytest.mark.parametrize("sinal, esperado, frase", [
    # parte ideal alugada (ato da matrícula) e fração que acompanha o lote inteiro não são venda de fração
    ("fracao_ideal", False, "Consta no R.11 desta matrícula que a ASSOCIAÇÃO EXEMPLO locou parte ideal "
                            "correspondente a 6.149m2 do imóvel desta matrícula a EMPRESA EXEMPLO LTDA."),
    ("fracao_ideal", False, "Lote 4 da quadra Q com área total de 7.500m² de forma conjunta indivisível com a "
                            "respectiva fração ideal sobre 6 áreas verdes em condomínio do Loteamento Exemplo."),
    ("fracao_ideal", True, "Uma parte ideal correspondente a metade de uma propriedade agrícola desmembrada "
                           "da Fazenda Brejo, designada por gleba 3-A."),
    ("fracao_ideal", True, "Parte ideal de 25% do imóvel rural arrendado a terceiros."),
    # "IPTU" como cadastro e responsabilidade de apenas verificar não atribuem dívida
    ("debitos_arrematante", False, "Eventuais divergências de área apuradas no local, independentemente de já "
                                   "terem sido lançadas no IPTU e/ou averbadas no RI ou não, correrão por conta "
                                   "exclusiva do comprador."),
    ("debitos_arrematante", False, "DÉBITOS FISCAIS: Não foi possível apurar a existência de débitos fiscais, sendo "
                                   "de responsabilidade do arrematante a verificação perante os órgãos competentes."),
    ("debitos_arrematante", False, "É de responsabilidade do arrematante a pesquisa de débitos de IPTU junto à Prefeitura."),
    ("debitos_arrematante", False, "A verificação de eventuais débitos de IPTU é de responsabilidade do arrematante."),
    ("debitos_arrematante", True, "Eventuais débitos de IPTU e taxas de condomínio serão de responsabilidade do arrematante."),
    ("debitos_arrematante", True, "O arrematante arcará com os débitos de IPTU, cabendo a ele verificar os valores na Prefeitura."),
    ("debitos_arrematante", True, "Débitos de IPTU: R$ 5.000,00 (apurado em consulta à Prefeitura), de responsabilidade do arrematante."),
    # "imóvel sub judice" de laudo de avaliação é o bem de que o processo trata
    ("recurso_pendente", False, "O imóvel sub-judice encontra-se localizado na zona rural, distante 03 km do centro urbano."),
    ("recurso_pendente", False, "A área sub judice possui topografia plana e solo de boa qualidade."),
    ("recurso_pendente", True, "A arrematação está sub judice, em razão de agravo interposto pelo executado."),
    ("recurso_pendente", True, "O imóvel encontra-se sub judice."),
    # cadastro anterior em área maior: o atual já é do lote
    ("maior_area", False, "Inscrição da Prefeitura: 23251.21.20.0201.00.000 (anterior em área maior: 23251.21.20.0001.00.000)."),
    ("maior_area", True, "Imóvel cadastrado (em maior área) no INCRA sob o nº 641.065.013.609-3."),
])
def test_frases_de_edital_lidas_na_pagina_inteira(sinal, esperado, frase):
    assert (sinal in detectar_sinais("Sítio em Atibaia", frase, "sitio")) is esperado
