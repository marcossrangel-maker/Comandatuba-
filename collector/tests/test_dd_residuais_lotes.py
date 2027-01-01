"""Dado de outro imóvel que virava o do anúncio, ou dado próprio que se perdia (textos fictícios).

Os testes ``test_continua_*`` (e ``test_continuam_*``) guardam o que já estava certo; os outros falham no código anterior.
"""
import time

import pytest

from garimpo.dd.extrair import extrair
from garimpo.dd.pdf import ler_texto
from garimpo.dd.recorte import Alvo, recortar
from test_dd_motor import conferir_contrato, documento, imovel, por_id, rodar, semaforo

ALVO = Alvo(matriculas=frozenset({"22222"}), area_ha=4.84)
CABECAS = {"edital": "EDITAL DE LEILÃO\n", "laudo": "LAUDO DE AVALIAÇÃO DE IMÓVEL RURAL\n",
           "matricula": "REGISTRO GERAL - LIVRO Nº 2\n"}


def ler(texto, alvo=None, tipo="edital"):
    return extrair(ler_texto(CABECAS[tipo] + texto), tipo, alvo=alvo)


def confere(ex, matricula="22222", area=4.84):
    assert (ex.fatos.get("matricula"), ex.fatos.get("area_ha"), ex.incerto) == (matricula, area, False)


# --------------------------------------------------------------------------- #
# 1. Confrontante, imóvel de origem e matrícula citada de passagem
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("tipo", ["edital", "laudo", "matricula"])
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_confrontante_num_documento_de_um_imovel_so(tipo, alvo):
    ex = ler("Imóvel: Sítio. Área: 4,84 ha.\nConfrontante: matrícula nº 33.333, com 10,00 ha.\nMatrícula nº 22.222.\n", alvo, tipo)
    confere(ex)
    assert not any("mais de uma matrícula" in a for a in ex.avisos)


DO_VIZINHO = [
    "Confrontante: matrícula nº 33.333, com 10,00 ha.",
    "Confrontante: matrícula nº 33.333, com área de 10,00 ha",  # sem ponto final
    "Confinante: matrícula nº 33.333, com área de 10,00 ha.",
    "Imóvel lindeiro: matrícula nº 33.333, com área de 10,00 ha.",
    "Vizinho: Sítio do Vale, matrícula nº 33.333, área de 10,00 ha.",
    "O imóvel vizinho, da matrícula nº 33.333, tem área de 10,00 ha.",
    "A matrícula nº 33.333, do imóvel vizinho, tem área de 10,00 ha.",
    "A matrícula nº 33.333, confrontante, possui área de 10,00 ha.",
    "O imóvel confronta com o imóvel da matrícula nº 33.333, com área total de 10,00 ha.",
    "O sítio confina com o imóvel da matrícula nº 33.333, com 10,00 ha.",
    "Faz divisa com a matrícula nº 33.333, de 10,00 ha.",
    "Confrontando ao norte com a matrícula 33.333, de 10 ha, e ao sul com a estrada municipal.",
    "Do lado esquerdo, o imóvel da matrícula nº 33.333, com área total de 10,00 ha.",
    "Limita-se ao norte com terras de Fulano Ficticio Pereira, matrícula nº 33.333, com a área de 10,00 ha.",
    "Confrontantes: Fulano Ficticio Pereira (matrícula nº 33.333, 10,00 ha) e a estrada municipal.",
    "CONFRONTANTES: 1) Sítio do Vale, matrícula 33.333 (10 ha); 2) Fazenda Beta, matrícula 44.444 (20 ha); 3) Sítio Gama, com 30 ha.",
    "CONFRONTANTES:\n1) Sítio do Vale, matrícula 33.333 (10 ha)\n2) Sítio Gama, matrícula 44.444 (20 ha)",
    "CONFRONTANTES:\n1) imóvel da matrícula 33.333, com área de 10 ha.\n2) imóvel da matrícula 44.444, com área de 20 ha.",
    "Confrontante norte: matrícula 33.333\nÁrea do confrontante: 10,00 ha",
    "Confrontante: matrícula nº 33.333, com 10,00 ha (4,13 alqueires).",
]


@pytest.mark.parametrize("vizinho", DO_VIZINHO)
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_dado_do_confrontante_dito_antes_do_dado_do_imovel(vizinho, alvo):
    for proprio in ("Imóvel: Sítio Outono. Área: 4,84 ha. Matrícula nº 22.222.\n", "Matrícula nº 22.222\nÁrea: 4,84 ha\n",
                    "Imóvel rural da matrícula nº 22.222, com 4,84 ha.\n"):
        for tipo in CABECAS:
            confere(ler(vizinho + "\n" + proprio, alvo, tipo))
            confere(ler(proprio + vizinho + "\n", alvo, tipo))


@pytest.mark.parametrize("vizinho, proprio", [
    ("O imóvel vizinho, com área de 10,00 ha, é uma fazenda.", "Sítio de 4,84 ha, matrícula nº 22.222."),
    ("Confrontante: Fulano Ficticio Pereira, com área de 10,00 ha.", "Sítio de 4,84 ha, matrícula nº 22.222."),
    ("O imóvel confronta com área arrendada, de 30,00 ha.", "Sítio de 4,84 ha, matrícula nº 22.222."),
])
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_area_do_vizinho_sem_matricula(vizinho, proprio, alvo):
    confere(ler(f"{vizinho}\n{proprio}\n", alvo))


@pytest.mark.parametrize("frase", [
    "Sítio que confronta com a matrícula nº 33.333, de 10 ha, encerrando a área de 4,84 ha, objeto da matrícula nº 22.222.",
    "Inicia no marco 1, segue confrontando com a Fazenda Beta (matrícula nº 33.333) até o marco 1, perfazendo a área de 4,84 ha. Matrícula nº 22.222.",
    "Sítio com área de 4,84 ha, matrícula nº 22.222, que confronta com o imóvel da matrícula nº 33.333, com área total de 10,00 ha.",
])
def test_vizinho_e_imovel_na_mesma_frase(frase):
    for alvo in (None, ALVO):
        confere(ler(frase + "\n", alvo))


@pytest.mark.parametrize("origem", [
    "Imóvel desmembrado da matrícula nº 11.111, com área de 50,00 ha.",
    "Matrícula anterior: 11.111, com área total de 50,00 ha.",
    "Matrícula anterior nº 11.111, com área de 50,00 ha.",
    "Imóvel de origem: Fazenda Velha, com área de 50,00 ha, matrícula nº 11.111.",
    "Imóvel de origem com área de 50,00 ha.",
    "REGISTRO ANTERIOR: Matrícula nº 11.111, com área de 50,00 ha.",
    "Reserva legal compensada no imóvel da matrícula nº 55.555, com área de 9,00 ha.",
    "Imóvel resultante da unificação das matrículas nº 11.111, com área de 2,00 ha, e 33.333, com área de 2,84 ha.",
])
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_imovel_de_origem_e_matricula_de_passagem(origem, alvo):
    for tipo in CABECAS:
        confere(ler(origem + "\nMatrícula nº 22.222. Área: 4,84 ha.\n", alvo, tipo))


@pytest.mark.parametrize("texto", [
    "Sítio da matrícula nº 22.222, com área original de 10,00 ha, remanescente de 4,84 ha.\n",
    "Sítio da matrícula nº 22.222. Área original: 10,00 ha. Área remanescente: 4,84 ha.\n",
    "Sítio, matrícula nº 22.222, do qual foi destacada a área de 3,00 ha, que passou a constituir a matrícula nº 44.444, restando 4,84 ha.\n",
])
def test_area_remanescente_vale_mais_que_a_original(texto):
    for alvo in (None, ALVO):
        confere(ler(texto, alvo))


def test_remanescente_averbado_na_matricula():
    base = "MATRÍCULA Nº 22.222\nIMÓVEL: Gleba com a área de 10,00 ha.\nR.1 - Em 10/01/2010. VENDA E COMPRA.\nAv.2 - Em 10/01/2015. DESMEMBRAMENTO. "
    for averbacao in ("Foi desmembrada a área de 5,16 ha, que passou a constituir a matrícula nº 44.444, remanescendo a área de 4,84 ha.\n",
                      "A área do imóvel passa a ser de 4,84 ha, confrontando com a matrícula nº 33.333, de 10,00 ha.\n"):
        confere(ler(base + averbacao, None, "matricula"))


def test_sem_dado_proprio_o_do_vizinho_nao_ocupa_o_lugar():
    for texto in ("Posse de um sítio, imóvel sem matrícula. Confrontante: matrícula nº 33.333, com 10,00 ha.\n",
                  "Posse rural, imóvel sem matrícula. Reserva legal compensada no imóvel da matrícula nº 55.555, com 9,00 ha.\n"):
        ex = ler(texto)
        confere(ex, None, None)
        assert ex.certeza_sinais["sem_matricula"] == "alta"  # a matrícula do vizinho escondia o risco
        assert any("não foi identificada" in a for a in ex.avisos)


def test_ccir_e_cartorio_do_vizinho():
    ex = ler("Confrontante: matrícula nº 33.333 do Registro de Imóveis de Itu, CCIR 111.222.333.444-5, com 10,00 ha.\n"
             "Matrícula nº 22.222 do Registro de Imóveis de Atibaia, CCIR 555.666.777.888-9, com 4,84 ha.\n")
    confere(ex)
    assert "Atibaia" in ex.fatos["cartorio"] and ex.fatos["ccir"].startswith("555")


@pytest.mark.parametrize("texto", [
    "Sítio confrontando com a estrada municipal, matrícula nº 22.222, com área de 4,84 ha.\n",
    "Sítio na divisa com Bragança Paulista, matrícula nº 22.222, com 4,84 ha.\n",
    "Sítio no município vizinho de Itu, matrícula nº 22.222, com 4,84 ha.\n",
    "Sítio confrontando com Fulano Ficticio e Beltrano Inventado, com área de 4,84 ha, matrícula nº 22.222.\n",
    "Sítio confrontando com Fulano Ficticio e Beltrano Inventado, matrícula nº 22.222, com 4,84 ha.\n",
    "Sítio confrontando com Fulano Ficticio, com área de 4,84 ha. Matrícula nº 22.222. Pastagem de 3,00 ha.\n",
    "Sítio vizinho do Haras Exemplo, com 4,84 ha, matrícula nº 22.222.\n",
    "Matrícula nº 22.222.\nConfrontações: inicia na estrada, segue até o córrego e volta ao ponto inicial, com área de 4,84 ha.\n",
    "Sítio com 4,84 ha, parte de área maior de 50,00 ha, matrícula nº 22.222.\n",
    "Área de 4,84 ha a ser desmembrada da matrícula nº 22.222, que tem 50,00 ha.\n",
    "Foi aberta a presente matrícula nº 22.222, com 4,84 ha.\n",
])
def test_continua_valendo_o_dado_do_imovel_que_so_cita_a_divisa(texto):
    for alvo in (None, ALVO):
        confere(ler(texto, alvo))


def test_continua_a_divergencia_quando_o_documento_e_de_outro_imovel():
    # a matrícula do anúncio só aparece como a do vizinho: o documento não é do imóvel, e isso não pode sumir
    confere(ler("Imóvel da matrícula nº 33.333, com 10,00 ha. Confrontante: matrícula nº 22.222, com 4,84 ha.\n", ALVO), "33333", 10.0)


def test_quatro_confrontantes_nao_sao_um_catalogo_de_imoveis():
    ex = ler("Imóvel da matrícula nº 22.222, com 4,84 ha.\nAo norte com a matrícula nº 33.333, ao sul com a matrícula nº 44.444, a leste com a "
             "matrícula nº 55.555, a oeste com a matrícula nº 66.666.\nO imóvel está ocupado pelo executado.\n")
    confere(ex)
    assert ex.certeza_sinais == {"ocupado": "alta"}


# --------------------------------------------------------------------------- #
# 2. Um imóvel só, formado por lotes, glebas, áreas ou quinhões
# --------------------------------------------------------------------------- #

FIM = "O imóvel está ocupado pelo executado.\nAvaliação: R$ 400.000,00.\n"


@pytest.mark.parametrize("texto", [
    "Imóvel rural com área total de 4,84 ha, matrícula nº 22.222, formado pelos lotes abaixo:\nLote 1 - 2,00 ha\nLote 2 - 2,84 ha\n" + FIM,
    "Vai a leilão o sítio de 4,84 ha, matrícula nº 22.222, composto de:\nLote 1 - Imóvel com área total de 2,00 ha\n"
    "Lote 2 - Imóvel com área total de 2,84 ha\n" + FIM,
    "Imóvel rural com área total de 4,84 ha, formado pelos lotes abaixo:\nLote 1 - 2,00 ha\nLote 2 - 2,84 ha\nMatrícula nº 22.222.\n" + FIM,
    "Imóvel rural com área total de 4,84 ha, matrícula nº 22.222, composto pelos lotes:\nLote 1 - pastagem\nLote 2 - mata\n" + FIM,
])
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_lotes_que_formam_um_imovel_so(texto, alvo):
    ex = ler(texto, alvo)
    confere(ex)
    assert ex.certeza_sinais == {"ocupado": "alta"} and ex.fatos["avaliacao"] == 400000.0 and ex.fatos["ocupacao"] == "ocupado"
    assert not any("vários lotes" in a for a in ex.avisos)


@pytest.mark.parametrize("partes", [
    "formado pelas glebas A e B:\nGleba A - com área de 2,00 ha\nGleba B - com área de 2,84 ha\n",
    "dividido nos quinhões:\nQuinhão 1 - com área de 2,00 ha\nQuinhão 2 - com área de 2,84 ha\n",
])
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_area_da_parte_nao_e_a_do_imovel(partes, alvo):
    ex = ler("Imóvel rural da matrícula nº 22.222, com 4,84 ha, " + partes + FIM, alvo)
    confere(ex)
    assert ex.certeza_sinais["ocupado"] == "alta"
    # sem a medida do todo, a de uma das partes não serve
    ex = ler("Imóvel rural da matrícula nº 22.222, " + partes + FIM, alvo)
    confere(ex, area=None)
    assert any("área de cada parte" in a for a in ex.avisos)


def test_continua_um_imovel_so_o_formado_por_areas_numeradas():
    for partes in ("composto pelas áreas 1 e 2:\nÁrea 1 - 2,00 ha\nÁrea 2 - 2,84 ha\n", "composto da Gleba A, com 2,00 ha, e da Gleba B, com 2,84 ha.\n"):
        confere(ler("Imóvel rural da matrícula nº 22.222, com 4,84 ha, " + partes + FIM))


@pytest.mark.parametrize("texto", [
    "Lote 1 - Matrícula nº 11.111, 2,00 ha, avaliado em R$ 100.000,00\nLote 2 - Matrícula nº 33.333, 2,84 ha, avaliado em R$ 200.000,00\n",
    "Sítio de 4,84 ha, matrícula nº 22.222, constituído dos lotes 1 e 2:\nLote 1 - 2,00 ha, avaliado em R$ 100.000,00\n"
    "Lote 2 - 2,84 ha, avaliado em R$ 200.000,00\n",
    "A Fazenda, com 4,84 ha, matrícula nº 22.222, foi dividida para fins de leilão nos lotes abaixo:\nLote 1 - 2,00 ha\nLote 2 - 2,84 ha\n",
    "Serão leiloados os lotes resultantes do Sítio de 4,84 ha, matrícula nº 22.222, lotes vendidos separadamente:\nLote 1 - 2,00 ha\nLote 2 - 2,84 ha\n",
    "Lote 1 - Sítio A, 2,00 ha\nLote 2 - Sítio B, 2,84 ha\n",
])
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_continuam_varios_lotes_os_que_se_vendem_separados(texto, alvo):
    ex = ler(texto + "O imóvel está ocupado pelo executado.\n", alvo)
    assert ex.incerto and not {"matricula", "area_ha", "avaliacao", "ocupacao"} & set(ex.fatos)
    assert ex.certeza_sinais == {"ocupado": "baixa"} and any("vários lotes" in a for a in ex.avisos)


def test_continua_incerto_o_anuncio_com_a_area_de_um_dos_lotes():
    texto = "Imóvel com área total de 4,84 ha, matrícula nº 22.222, formado pelos lotes:\nLote 1 - 2,00 ha\nLote 2 - 2,84 ha\n" + FIM
    assert ler(texto, Alvo(area_ha=2.84)).incerto


def test_recorte_diz_que_os_lotes_sao_partes():
    texto = "Imóvel com área total de 4,84 ha, matrícula nº 22.222, formado pelos lotes:\nLote 1 - 2,00 ha\nLote 2 - 2,84 ha\n" + FIM
    r = recortar(ler_texto(texto), ALVO)
    assert r.partes and not r.varios and r.modo == ""


# --------------------------------------------------------------------------- #
# 3. Duas certidões de matrícula no mesmo arquivo
# --------------------------------------------------------------------------- #

def certidao(numero, area, atos, anterior="", titulo="MATRÍCULA Nº {}     FICHA 01"):
    return (f"REGISTRO DE IMÓVEIS DE ATIBAIA - LIVRO Nº 2 - REGISTRO GERAL\n{titulo.format(numero)}\n"
            f"IMÓVEL: Gleba de terras com área de {area} ha, em Atibaia.\n{anterior}PROPRIETÁRIO: Fulano Ficticio Pereira.\n"
            f"R.1 - Em 10/01/2010. VENDA E COMPRA. O proprietário adquiriu o imóvel {numero}.\nAv.2 - Em 10/02/2012. Cadastro no INCRA.\n" + atos)


PENHORA = "R.3 - Em 10/03/2015. PENHORA em favor do Banco Exemplo S.A.\n"
HIPOTECA = "R.3 - Em 10/03/2016. HIPOTECA em favor da Cooperativa Exemplar.\nAv.4 - Em 10/04/2016. INDISPONIBILIDADE de bens do proprietário.\n"
PROPRIA, OUTRA = certidao("22.222", "4,84", PENHORA), certidao("33.333", "10,00", HIPOTECA)


def ler_certidoes(texto, alvo=None):
    return extrair(ler_texto(texto), "matricula", alvo=alvo)


@pytest.mark.parametrize("arquivo", [
    PROPRIA + OUTRA, OUTRA + PROPRIA, PROPRIA + "\f" + OUTRA, OUTRA + "\f" + PROPRIA,
    # a certidão do imóvel e a da matrícula de que ele saiu
    certidao("33.333", "50,00", HIPOTECA) + "\f" + certidao("22.222", "4,84", PENHORA, "REGISTRO ANTERIOR: Matrícula nº 33.333, deste Registro.\n"),
    # o número vem na linha de baixo, no quadro do alto da ficha
    certidao("33.333", "10,00", HIPOTECA, titulo="MATRÍCULA      FICHA\n{}      01") + certidao("22.222", "4,84", PENHORA, titulo="MATRÍCULA      FICHA\n{}      01"),
    "CERTIDÃO\nSeguem as matrículas nº 33.333 e 22.222.\n" + OUTRA + PROPRIA,
])
def test_so_a_certidao_da_matricula_do_anuncio_e_lida(arquivo):
    for alvo in (ALVO, Alvo(area_ha=4.84)):  # sem a matrícula no anúncio, a área identifica
        ex = ler_certidoes(arquivo, alvo)
        confere(ex)
        assert ex.reconhecido and ex.fatos["onus"] == ["Penhora (R.3)"] and not ex.sinais
        assert (ex.itens, ex.trecho) == (2, "registro da matrícula 22.222")
        assert any("2 matrículas" in a for a in ex.avisos)


def test_fichas_intercaladas_de_duas_matriculas():
    def segunda(numero, ato):
        return f"REGISTRO DE IMÓVEIS DE ATIBAIA - LIVRO Nº 2 - REGISTRO GERAL\nMATRÍCULA Nº {numero}     FICHA 02\n{ato}"

    arquivo = "\f".join([OUTRA, PROPRIA, segunda("33.333", "R.5 - Em 11/04/2017. ARRENDAMENTO do imóvel a terceiros.\n"),
                         segunda("22.222", "Av.4 - Em 10/04/2018. INDISPONIBILIDADE de bens do proprietário.\n")])
    ex = ler_certidoes(arquivo, ALVO)
    confere(ex)
    assert ex.fatos["onus"] == ["Penhora (R.3)", "Indisponibilidade (Av.4)"] and ex.certeza_sinais == {"indisponibilidade": "alta"}


SEM_TITULO = ("Certidão de matrícula.\n" + PROPRIA + OUTRA).replace("MATRÍCULA Nº 22.222     FICHA 01\n", "").replace("MATRÍCULA Nº 33.333     FICHA 01\n", "")


@pytest.mark.parametrize("arquivo, alvo", [
    (PROPRIA + OUTRA, None), (PROPRIA + OUTRA, Alvo()), (PROPRIA + OUTRA, Alvo(matriculas=frozenset({"77777"}), area_ha=4.84)),
    (OUTRA + "\f" + PROPRIA, None), (SEM_TITULO, ALVO),
])
def test_sem_saber_qual_e_a_certidao_nada_e_afirmado(arquivo, alvo):
    ex = ler_certidoes(arquivo, alvo)
    assert ex.incerto and ex.itens == 2 and ex.reconhecido
    assert not {"matricula", "area_ha", "onus", "cartorio"} & set(ex.fatos)
    # o risco que só a segunda certidão traz não some
    assert ex.certeza_sinais["indisponibilidade"] == "baixa" and set(ex.certeza_sinais.values()) == {"baixa"}
    assert any("mais de uma matrícula" in a for a in ex.avisos)


def test_anuncio_que_reune_as_duas_matriculas():
    ex = ler_certidoes(PROPRIA + OUTRA + certidao("44.444", "20,00", "R.3 - Em 10/03/2016. ARRENDAMENTO do imóvel a terceiros.\n"),
                       Alvo(matriculas=frozenset({"22222", "33333"})))
    assert ex.incerto and "onus" not in ex.fatos and ex.certeza_sinais["indisponibilidade"] == "baixa"
    assert "arrendamento" not in ex.sinais  # é da terceira, que o anúncio não reúne


@pytest.mark.parametrize("arquivo", [
    PROPRIA,
    PROPRIA + "\f" + PROPRIA,  # a mesma certidão duas vezes
    PROPRIA + "\fREGISTRO GERAL\nMATRÍCULA Nº 22.222     FICHA 02\nAv.4 - Em 10/04/2016. Cadastro atualizado.\n",
    # outra matrícula citada no começo de uma linha não abre outra certidão
    PROPRIA + "Av.4 - Em 10/04/2016. Unificação cancelada.\nMatrícula nº 33.333.\nAv.5 - Em 10/05/2016. Cadastro atualizado.\n",
    certidao("22.222", "4,84", PENHORA, "Registro anterior\nMatrícula nº 11.111\n"),
    PROPRIA + "RESUMO DOS ATOS\nR.1 - VENDA E COMPRA\nAv.2 - CADASTRO\nR.3 - PENHORA\n",
])
def test_continua_inteira_a_certidao_de_uma_matricula_so(arquivo):
    for alvo in (None, ALVO, Alvo(matriculas=frozenset({"77777"}))):
        ex = ler_certidoes(arquivo, alvo)
        confere(ex)
        assert ex.fatos["onus"] == ["Penhora (R.3)"] and ex.trecho == ""


# --------------------------------------------------------------------------- #
# O motor inteiro
# --------------------------------------------------------------------------- #

def test_motor_com_duas_certidoes():
    def analisar(matricula):
        im = imovel(matricula=matricula, area_ha=4.84, avaliacao=None, lance_min=None, pracas=[], descricao="Sítio Outono, com 4,84 ha em Atibaia.")
        r = rodar(im, docs=[documento("matricula", OUTRA + PROPRIA)], consulta=None)
        conferir_contrato(r)
        return r

    r = analisar("22.222")
    assert r["fatos"]["matricula"] == "22222" and r["fatos"]["area_ha"] == 4.84
    assert "O arquivo traz 2 matrículas: foi lido só o registro da matrícula 22.222" in r["documentos"][0]["obs"]
    assert "cláusulas gerais" not in r["documentos"][0]["obs"]
    assert not {"indisponibilidade", "divergencia_matricula", "divergencia_area"} & set(por_id(r))
    r = analisar("77.777")
    assert por_id(r)["indisponibilidade"]["titulo"].startswith("A confirmar:") and semaforo(r) != "verde"
    assert any("mais de uma matrícula" in limite for limite in r["limites"])


# --------------------------------------------------------------------------- #
# Revisão: o que a separação não pode cortar nem descartar
# --------------------------------------------------------------------------- #

COMUM = (" O leilão será realizado por meio eletrônico, na forma da lei, com os lances ofertados no portal do leiloeiro, e o edital ficará "
         "afixado no local de costume, para que chegue ao conhecimento de todos os interessados.\n")
ABERTURA = ("REGISTRO DE IMÓVEIS DE ATIBAIA - LIVRO Nº 2 - REGISTRO GERAL\nMATRÍCULA Nº 22.222     FICHA 01\n"
            "IMÓVEL: Gleba de terras com área de 4,84 ha, em Atibaia.\nPROPRIETÁRIO: Fulano Ficticio Pereira.\n")
VENDA, PENHORA_2 = "R.1 - Em 10/01/2010. VENDA E COMPRA.\n", "R.2 - Em 10/03/2015. PENHORA em favor do Banco Exemplo S.A.\n"


def indisponivel(n):
    return f"Av.{n} - Em 11/05/2016. INDISPONIBILIDADE de bens do proprietário.\n"


def achados_do_motor(texto, tipo="edital", matricula="22.222"):
    im = imovel(matricula=matricula, area_ha=4.84, avaliacao=None, lance_min=None, pracas=[], descricao="Sítio Outono, com 4,84 ha em Atibaia.")
    r = rodar(im, docs=[documento(tipo, (CABECAS[tipo] if tipo != "matricula" else "") + texto)], consulta=None)
    conferir_contrato(r)
    return por_id(r)


@pytest.mark.parametrize("ato, onus", [
    # o desmembramento lista as matrículas que abriu, e a numeração continua
    (VENDA + PENHORA_2 + "Av.3 - Em 10/05/2016. DESMEMBRAMENTO. O imóvel foi dividido, abrindo-se as matrículas a seguir.\nMatrícula nº 44.444\n"
     "Gleba A, com área de 2,00 ha.\nMatrícula nº 55.555\nGleba B, com área de 2,84 ha.\n" + indisponivel(4)
     + "R.5 - Em 12/05/2016. ALIENAÇÃO FIDUCIÁRIA em favor do Banco Exemplo S.A.\n",
     ["Penhora (R.2)", "Indisponibilidade (Av.4)", "Alienação fiduciária (R.5)"]),
    (VENDA + PENHORA_2 + "Av.3 - Em 10/05/2016. DESTAQUE de parte do imóvel, que passou a ter registro próprio.\nMatrícula nº 44.444\n"
     "Imóvel: Gleba A, com área de 2,00 ha.\n" + indisponivel(4), ["Penhora (R.2)", "Indisponibilidade (Av.4)"]),
    (VENDA + PENHORA_2 + "Av.3 - Em 10/05/2016. Abertas as matrículas a seguir.\fMatrícula nº 44.444, ficha 01\nGleba A, com área de 2,00 ha.\n"
     + indisponivel(4), ["Penhora (R.2)", "Indisponibilidade (Av.4)"]),
    # a reserva compensada em outro imóvel
    ("Av.1 - Em 10/01/2010. RESERVA LEGAL compensada em outro imóvel, a saber.\nMatrícula nº 33.333\nGleba com área de 9,00 ha, em Itu.\n"
     + PENHORA_2 + indisponivel(3), ["Penhora (R.2)", "Indisponibilidade (Av.3)"]),
    # atos transportados da matrícula anterior
    ("Av.1/22.222 - Em 10/01/2010. TRANSPORTE de ônus da matrícula anterior.\nR.1/11.111 - HIPOTECA em favor do Banco Exemplo S.A.\n"
     "R.2/22.222 - Em 10/03/2015. PENHORA em favor da Cooperativa Exemplar.\nAv.3/22.222 - INDISPONIBILIDADE de bens do proprietário.\n",
     ["Hipoteca (Av.1)", "Penhora (R.2)", "Indisponibilidade (Av.3)"]),
    ("Av.1 - Em 10/01/2010. TRANSPORTE dos ônus da matrícula anterior.\nMatrícula nº 11.111\nR.1 - HIPOTECA em favor do Banco Exemplo S.A.\n"
     + PENHORA_2 + indisponivel(3), ["Hipoteca (Av.1)", "Penhora (R.2)", "Indisponibilidade (Av.3)"]),
])
def test_continua_inteira_a_certidao_com_ato_que_cita_outra_matricula(ato, onus):
    for alvo in (None, ALVO, Alvo(area_ha=4.84)):
        ex = ler_certidoes(ABERTURA + ato, alvo)
        confere(ex)
        assert ex.fatos["onus"] == onus and ex.certeza_sinais["indisponibilidade"] == "alta" and ex.trecho == ""
    for matricula in ("22.222", None):
        assert not achados_do_motor(ABERTURA + ato, "matricula", matricula)["indisponibilidade"]["titulo"].startswith("A confirmar:")


def test_continua_uma_so_a_certidao_que_acaba_no_desmembramento():
    ato = "Av.3 - Em 10/05/2016. DESMEMBRAMENTO. Foram abertas as matrículas a seguir.\nMatrícula nº 44.444\nGleba A, com área de 2,00 ha.\n"
    ex = ler_certidoes(ABERTURA + VENDA + PENHORA_2 + ato)
    confere(ex)
    assert ex.fatos["onus"] == ["Penhora (R.2)"]


def test_certidao_citada_num_ato_de_outra_do_mesmo_arquivo():
    # a 33.333 tem certidão própria e é citada num ato da 22.222: os atos que vêm depois são da 22.222
    ato = "Av.3 - Em 1/1/2016. RESERVA LEGAL compensada.\nMatrícula nº 33.333\nGleba com 10,00 ha.\n" + indisponivel(4)
    ex = ler_certidoes(OUTRA + ABERTURA + VENDA + PENHORA_2 + ato, ALVO)
    confere(ex)
    assert ex.fatos["onus"] == ["Penhora (R.2)", "Indisponibilidade (Av.4)"]


@pytest.mark.parametrize("segunda", [
    # não se sabe se os atos numerados de novo são da outra matrícula ou transcrição dela
    "MATRÍCULA Nº 33.333\nR.1 - Em 10/01/2011. VENDA.\nR.2 - Em 10/03/2016. HIPOTECA em favor da Cooperativa Exemplar.\n" + indisponivel(3),
    # certidão sem os primeiros atos
    "REGISTRO DE IMÓVEIS DE ATIBAIA - LIVRO Nº 2 - REGISTRO GERAL\nMATRÍCULA Nº 33.333     FICHA 01\nIMÓVEL: Gleba com 10,00 ha.\n" + indisponivel(3),
])
def test_divisao_duvidosa_das_certidoes_nao_esconde_ato(segunda):
    ex = ler_certidoes(ABERTURA + VENDA + PENHORA_2 + segunda, ALVO)
    assert ex.incerto and "onus" not in ex.fatos and ex.certeza_sinais["indisponibilidade"] == "baixa"


@pytest.mark.parametrize("titulo", [
    "REGISTRO DE IMÓVEIS DE ATIBAIA - LIVRO Nº 2 - MATRÍCULA Nº {}     FICHA 01", "REGISTRO DE IMÓVEIS DE ATIBAIA - MATRÍCULA Nº {}     FICHA 01",
    "FICHA 01   MATRÍCULA Nº {}", "1º OFICIAL DE REGISTRO DE IMÓVEIS DE ATIBAIA - MATRÍCULA Nº {}", "COMARCA DE ATIBAIA - REGISTRO GERAL - MATRÍCULA Nº {}",
])
def test_titulo_da_certidao_depois_do_cabecalho_na_mesma_linha(titulo):
    def uma(numero, area, dono, atos):
        return f"{titulo.format(numero)}\nIMÓVEL: Gleba com área de {area} ha, em Atibaia.\nPROPRIETÁRIO: {dono}.\n{VENDA}{atos}"

    propria = uma("22.222", "4,84", "Fulano Ficticio Pereira", PENHORA_2)
    outra = uma("33.333", "10,00", "Beltrano Inventado", "R.2 - Em 10/03/2016. HIPOTECA em favor da Cooperativa Exemplar.\n" + indisponivel(3))
    for arquivo in (propria + outra, outra + propria):
        ex = ler_certidoes(arquivo, ALVO)
        confere(ex)
        assert ex.fatos["onus"] == ["Penhora (R.2)"] and not ex.sinais
        assert ler_certidoes(arquivo).incerto


@pytest.mark.parametrize("texto, area", [
    ("IMÓVEL: Lote nº 12 da Colônia Exemplar, com área de 2,00 ha, confrontando com o Lote nº 13, com área de 7,00 ha. Matrícula nº 22.222.", 2.0),
    ("O loteamento é dividido em lotes. Lote 12, com 2,00 ha, confronta com o Lote 13, com 7,00 ha. Matrícula nº 22.222.", 2.0),
    ("Lote 12, com 4,84 ha, confronta com o Lote 11, de 5,00 ha, e com o Lote 13, de 6,00 ha. Matrícula 22.222.", 4.84),
    ("O avaliando é o Quinhão 3, com área de 4,84 ha, matrícula nº 22.222. O Quinhão 4, com área de 6,00 ha, é de terceiros.", 4.84),
    ("Gleba A, com área de 4,84 ha, matrícula nº 22.222. A Gleba B, com área de 9,00 ha, não integra o leilão.", 4.84),
    ("Parte 1 - Descrição do imóvel: sítio com 4,84 ha, matrícula nº 22.222.\nParte 2 - Benfeitorias: casa com 120 m².", 4.84),
    ("Área A - terreno com 4,84 ha. Área B - casa sede com 200 m². Matrícula nº 22.222.", 4.84),
    ("Parte I - Do imóvel. Área de 4,84 ha, matrícula nº 22.222.\nParte II - Das condições. Edificação de 200 m².", 4.84),
])
def test_continua_a_area_do_imovel_que_e_um_lote_ou_gleba(texto, area):
    for alvo in (None, ALVO):
        for tipo in ("edital", "laudo"):
            confere(ler(texto + COMUM, alvo, tipo), area=area)
    assert ("divergencia_area" in achados_do_motor(texto + COMUM)) == (area != 4.84)


def test_parte_que_fica_fora_do_leilao():
    for fora in ("O Quinhão 4, com área de 6,00 ha, é de terceiros.", "A Gleba B, com área de 9,00 ha, não integra o leilão."):
        for alvo in (None, ALVO):
            confere(ler(f"{fora}\nMatrícula nº 22.222. Área de 4,84 ha." + COMUM, alvo))


@pytest.mark.parametrize("texto", [
    "Matrícula nº 22.222, oriunda da matrícula nº 11.111, com área de {} ha.",
    "IMÓVEL: sítio da matrícula nº 22.222, oriunda da matrícula nº 11.111, com área de {} ha.",
    "IMÓVEL: sítio para o qual foi aberta a matrícula nº 22.222, com área de {} ha.",
    "Foi aberta a matrícula nº 22.222, com {} ha.",
    "Sítio Boa Hora, desmembrado da matrícula nº 11.111, constituindo hoje a matrícula nº 22.222, com área de {} ha.",
    "Imóvel com matrícula anterior nº 11.111, atual matrícula nº 22.222, com área de {} ha.",
])
def test_continua_a_area_dita_junto_da_matricula_atual(texto):
    for alvo in (None, ALVO):
        confere(ler(texto.format("4,84") + COMUM, alvo))
    assert "divergencia_area" in achados_do_motor(texto.format("2,00") + COMUM)


def test_continua_a_divergencia_da_matricula_atual():
    for texto in ("IMÓVEL: sítio de matrícula anterior nº 11.111, atual matrícula nº 77.777, com área de 2,00 ha.",
                  "IMÓVEL: gleba de terras que confronta pela frente com a estrada municipal, pelos fundos com Fulano Ficticio e pelos lados com "
                  "Beltrano Inventado, área 2,00 ha, matrícula 77.777."):
        assert {"divergencia_matricula", "divergencia_area"} <= set(achados_do_motor(texto + COMUM))
        confere(ler(texto + COMUM), "77777", 2.0)


@pytest.mark.parametrize("texto", [
    ("IMÓVEL: Uma gleba de terras que confronta pela frente com a estrada municipal, pelos fundos com Fulano Ficticio, do lado direito com "
     "Beltrano Inventado e do lado esquerdo com Cicrano Imaginario, área 4,84 ha, matrícula 22.222 do CRI de Atibaia."),
    "Um sítio, confrontando com propriedade de Fulano Ficticio Pereira e com a estrada municipal - matrícula nº 22.222 - área de 4,84 ha.",
    "Um sítio, confrontando com a Fazenda Exemplar e o Sítio Modelo (matrícula nº 22.222, com 4,84 ha).",
    "Sítio de 4,84 ha confrontando com Fulano Ficticio, do lado direito, com Beltrano Inventado, do lado esquerdo, matrícula 22.222.",
    "Sítio contíguo ao Parque Exemplar, com 4,84 ha, matrícula nº 22.222.",
])
def test_continua_o_dado_que_vem_depois_das_divisas(texto):
    for alvo in (None, ALVO):
        ex = ler(texto + COMUM, alvo)
        confere(ex)
        assert "CRI de Atibaia" not in texto or "Atibaia" in ex.fatos["cartorio"]


def test_dado_ambiguo_e_unico_sai_com_aviso():
    texto = "Um sítio, confrontando com a Fazenda Exemplar e o Sítio Modelo (matrícula nº 22.222, com 4,84 ha)." + COMUM
    avisos = " ".join(ler(texto).avisos)
    assert "matrícula lida pode ser a de outro imóvel" in avisos and "medida de área vem junto" in avisos
    assert not ler(texto, ALVO).avisos  # são os do anúncio


@pytest.mark.parametrize("texto", [
    "Imóvel sem matrícula própria até 2010, quando foi aberta a matrícula nº 22.222. Área de 4,84 ha.",
    "Sítio de 4,84 ha confrontando com Fulano Ficticio, matrícula nº 22.222. Construções sem matrícula própria.",
])
def test_continua_sem_alerta_falso_de_imovel_sem_matricula(texto):
    ex = ler(texto + COMUM)
    confere(ex)
    assert "sem_matricula" not in ex.sinais and "sem_matricula" not in achados_do_motor(texto + COMUM, matricula=None)


def test_posse_sem_matricula_que_confronta_com_imovel_matriculado():
    ex = ler("Posse rural, imóvel sem matrícula, confrontando com Fulano Ficticio, matrícula nº 33.333.\n")
    assert "matricula" not in ex.fatos and ex.certeza_sinais["sem_matricula"] == "alta"


FORMADO = "Imóvel com área total de 4,84 ha, matrícula nº 22.222, constituído pelos lotes abaixo{}:\n" + (
    "Lote 1 - 2,00 ha\nLote 2 - 2,84 ha\nO imóvel está ocupado pelo executado.\n")


@pytest.mark.parametrize("texto", [
    FORMADO.format("") + "Cada lote será vendido separadamente, em sequência.\n",
    FORMADO.format(", podendo o interessado arrematar um ou mais"),
    FORMADO.format("") + "Os lotes serão apregoados um a um.\n",
    FORMADO.format("") + "Será aceito lance por lote.\n",
    FORMADO.format("") + "A arrematação de um dos lotes não obriga à do outro.\n",
])
def test_continuam_varios_lotes_quando_a_venda_em_separado_vem_depois(texto):
    for alvo in (None, ALVO):
        ex = ler(texto, alvo)
        assert ex.incerto and ex.certeza_sinais == {"ocupado": "baixa"} and any("vários lotes" in a for a in ex.avisos)


@pytest.mark.parametrize("regra", ["Os lotes não serão vendidos separadamente.\n", "É vedada a venda de cada lote em separado.\n",
                                   "Os lotes serão vendidos em conjunto.\n", "O leilão terá duas praças, separadas por vinte dias.\n"])
def test_lotes_que_nao_se_vendem_separados_sao_um_imovel_so(regra):
    for alvo in (None, ALVO):
        ex = ler(FORMADO.format("") + regra, alvo)
        confere(ex)
        assert ex.certeza_sinais == {"ocupado": "alta"}


@pytest.mark.parametrize("frase", [
    "O imóvel contíguo, da matrícula nº 33.333, tem 10,00 ha.", "Ao lado do imóvel da matrícula nº 33.333, com 10,00 ha.",
    "Divide com o imóvel da matrícula nº 33.333, com 10,00 ha.", "Confr.: matrícula nº 33.333, 10,00 ha.", "Confr. matrícula nº 33.333, com 10,00 ha.",
    "Separado por cerca da Fazenda Exemplar, de matrícula nº 33.333, com área de 10,00 ha.", "Imóvel contíguo: matrícula nº 33.333, com 10,00 ha.",
    "Gleba adjacente, matrícula nº 33.333, com área de 10,00 ha.", "Propriedade limítrofe da matrícula nº 33.333, com 10,00 ha.",
    "Confrontante ao sul: Fazenda Beta, com 20 alqueires paulistas (48,40 ha), matrícula nº 33.333.",
    "Confrontante: Fazenda Beta, com 48,40 ha (quarenta e oito hectares e quarenta ares), ou 20 alqueires paulistas, matrícula 33.333.",
    "O sítio faz fundos com o imóvel da matrícula nº 33.333, com 10,00 ha.", "Sítio rodeado pela Fazenda Beta, matrícula nº 33.333, com 10,00 ha.",
    "Do outro lado da estrada fica o imóvel da matrícula nº 33.333, com 10,00 ha.",
    # o imóvel de que este saiu
    "Originário da matrícula nº 11.111, com área de 50,00 ha.", "O imóvel fazia parte da matrícula nº 11.111, com 50,00 ha.",
    "Imóvel proveniente da matrícula nº 11.111, com área de 50,00 ha.", "Gleba extraída da matrícula nº 11.111, de 50,00 ha.",
    "Imóvel havido da transcrição nº 11.111, com área de 50,00 ha.",
    "Foi destacada a área de 10,00 ha, aberta a matrícula nº 33.333.",
])
@pytest.mark.parametrize("alvo", [None, ALVO])
def test_outras_redacoes_de_vizinho_e_de_origem(frase, alvo):
    for tipo in CABECAS:
        confere(ler(f"{frase}\nMatrícula nº 22.222. Área de 4,84 ha." + COMUM, alvo, tipo))
        confere(ler(f"Matrícula nº 22.222. Área de 4,84 ha.\n{frase}" + COMUM, alvo, tipo))


@pytest.mark.parametrize("texto", ["Matrícula atual: 22.222. Matrícula anterior: 33.333. Área: 4,84 ha.\n",
                                   "Matrícula anterior: 33.333\nMatrícula atual: 22.222\nÁrea: 4,84 ha\n"])
def test_matricula_atual_com_rotulo(texto):
    confere(ler(texto))


def test_continua_o_contiguo_com_avaliacao_propria_sendo_outro_imovel():
    texto = ("Sítio Outono, matrícula nº 22.222, com 4,84 ha, avaliado em R$ 400.000,00.\n"
             "Gleba contígua ao sítio, matrícula nº 33.333, com 10,00 ha, avaliada em R$ 900.000,00.\n")
    assert ler(texto, ALVO).incerto


def test_tabela_de_confrontantes_do_laudo():
    for alvo in (None, ALVO):
        confere(ler("Matrícula 22.222\nÁrea total (ha) 4,84\nConfrontantes\nNorte Fulano Ficticio matrícula 33.333 10,00 ha\n"
                    "Sul Beltrano Inventado matrícula 44.444 20,00 ha\n", alvo, "laudo"), area=None)


@pytest.mark.parametrize("ato", ["A cultura de eucalipto passa a ser de 2,00 ha.", "A área de pastagem do imóvel passa a ser de 2,00 ha.",
                                 "A área construída passa a ser de 120 m²."])
def test_continua_a_area_que_a_cultura_ou_a_casa_nao_muda(ato):
    for alvo in (None, ALVO):
        confere(ler_certidoes(ABERTURA + VENDA + PENHORA_2 + f"Av.3 - Em 10/05/2016. {ato}\n", alvo))


@pytest.mark.parametrize("ato, area", [
    ("A reserva legal passa a ter a área de 1,00 ha.", 4.84),
    ("A reserva legal foi mantida, e a área passa a ser de 4,50 ha.", 4.5), ("Desapropriada a faixa de 0,34 ha, remanescendo 4,50 ha.", 4.5),
])
def test_so_a_mudanca_de_area_do_imovel_vale(ato, area):
    for alvo in (None, ALVO):
        confere(ler_certidoes(ABERTURA + VENDA + PENHORA_2 + f"Av.3 - Em 10/05/2016. {ato}\n", alvo), area=area)


def test_continua_o_ccir_dito_no_fim_das_confrontacoes():
    for alvo in (None, ALVO):
        ex = ler("Imóvel da matrícula nº 22.222, com 4,84 ha.\nConfrontações: ao norte com Fulano Ficticio, ao sul com a estrada, "
                 "CCIR 555.666.777.888-9." + COMUM, alvo)
        confere(ex)
        assert ex.fatos["ccir"].startswith("555")


def test_ccir_do_confrontante_nao_e_o_do_imovel():
    ex = ler("Imóvel da matrícula nº 22.222, com 4,84 ha.\nConfrontante: matrícula nº 33.333, CCIR 111.222.333.444-5." + COMUM)
    assert "ccir" not in ex.fatos


def test_continua_proporcional_o_tempo_de_muitos_titulos():
    def segundos(n):
        doc = ler_texto(ABERTURA + "".join(f"Av.{i} - Em 10/01/2010. Servidão do imóvel vizinho.\nMATRÍCULA Nº {30000 + i}\n" for i in range(1, n + 1)))
        medidas = []
        for _ in range(2):
            inicio = time.perf_counter()
            extrair(doc, "matricula")
            medidas.append(time.perf_counter() - inicio)
        return min(medidas)

    assert segundos(3000) < 8 * max(segundos(750), 0.05)  # proporcional daria 4 vezes
