"""O que os anúncios reais mostraram depois da segunda passada: casos sintéticos, com nomes fictícios.

A indisponibilidade dita como ato da matrícula ("foi determinada a indisponibilidade dos bens de...") passava sem
sinal no coletor e sem achado na análise; a análise só aproveitava da releitura do texto do anúncio o sinal das
penhoras; e o trecho mostrado para a ocupação podia apontar uma frase que fala de outra coisa.
"""
import pytest

from garimpo.enriquecer import detectar_sinais, trechos_dos_sinais
from garimpo.texto import detectar_ocupacao
from test_dd_motor import PROCESSO, imovel, por_id, rodar, semaforo
from test_dd_residuais_gravames import OUTRO, analise

SITIO = "Sítio de 12 hectares em Atibaia, com casa sede e pomar. "
DETERMINADA = (f"Consta na Av.06 desta matrícula que nos autos do Processo nº {OUTRO}, foi determinada a indisponibilidade dos bens de "
               "Fulano Ficticio Pereira.")


def sinais_do_coletor(texto):
    return detectar_sinais("Sítio em Atibaia", texto, "sitio")


@pytest.mark.parametrize("texto", [
    DETERMINADA,
    "Foi determinada a indisponibilidade dos bens do executado.",
    "Por determinação judicial, lançada indisponibilidade na matrícula.",
    "ÔNUS: INDISPONIBILIDADE, conforme Av.18 da matrícula 2.381 e Av. 05, 08 e 09 da matrícula 21.833.",
    "Ônus: indisponibilidade (Av.7) e penhora (Av.8).",
    "Ônus: Indisponibilidade - Av.7.",
    "Indisponibilidade averbada sob o R.4.",
    "Prenotada a indisponibilidade de todos os seus bens.",
])
def test_coletor_le_a_indisponibilidade_dita_como_ato_da_matricula(texto):
    assert "indisponibilidade" in sinais_do_coletor(texto)


@pytest.mark.parametrize("texto", [
    "Não consta indisponibilidade dos bens do executado.",
    "O arrematante declara não haver indisponibilidade dos bens do arrematante.",
    "Cabe ao interessado verificar eventual indisponibilidade dos bens.",
    "Em caso de indisponibilidade do sistema, o leilão será retomado na Av. 9 de Julho, 100.",
    "Em caso de indisponibilidade, R. 15 de Novembro, 200, é o endereço do leiloeiro.",
    "A indisponibilidade da Av.7 foi cancelada pela Av.9.",
    "Indisponibilidade de visitação: Av. 3 bloqueada por obras.",
    "Sítio com 12 hectares, livre de penhoras, hipotecas e indisponibilidade dos bens.",
])
def test_coletor_nao_acusa_indisponibilidade_negada_ou_de_outra_coisa(texto):
    assert "indisponibilidade" not in sinais_do_coletor(texto)


@pytest.mark.parametrize("texto", [
    DETERMINADA,
    "ÔNUS: INDISPONIBILIDADE, conforme Av.18 da matrícula 12.345.",
])
def test_analise_acusa_a_indisponibilidade_do_texto_do_anuncio_sem_o_sinal_do_coletor(texto):
    r = rodar(imovel(processo=PROCESSO, sinais=[], descricao=SITIO + texto))
    achado = por_id(r)["indisponibilidade"]
    assert achado["gravidade"] == "atencao" and achado["o_que_vimos"].startswith("O anúncio menciona") and semaforo(r) == "amarelo"
    assert [e for e in achado["evidencias"] if "indisponibilidade" in e["trecho"].lower()]


def test_analise_nao_repete_o_sinal_que_o_coletor_ja_marcou():
    r = rodar(imovel(processo=PROCESSO, sinais=["indisponibilidade"], descricao=SITIO + DETERMINADA))
    assert [a["id"] for a in r["achados"]].count("indisponibilidade") == 1


def test_analise_aproveita_da_releitura_o_sinal_que_o_coletor_nao_marcou():
    # lista de sinais antiga ou incompleta: o texto do anúncio manda
    r = rodar(imovel(processo=PROCESSO, sinais=[], descricao=SITIO + "Alertas da fonte: Venda de direitos sobre o imóvel."))
    assert por_id(r)["direitos_possessorios"]["gravidade"] == "critico" and semaforo(r) == "vermelho"


@pytest.mark.parametrize("texto", [
    "Não consta indisponibilidade dos bens do executado.",
    "Cabe ao interessado verificar eventual indisponibilidade dos bens.",
    "Imóvel livre de penhoras, hipotecas e indisponibilidades.",
])
def test_analise_nao_acusa_o_que_o_texto_do_anuncio_nega(texto):
    r = rodar(imovel(processo=PROCESSO, sinais=[], descricao=SITIO + texto))
    assert "indisponibilidade" not in por_id(r)


# --------------------------------------------------------------------------- #
# Ocupação
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("texto, esperado", [
    ("A ocupação do imóvel é exercida por terceiros.", "ocupado"),
    ("A ocupação do imóvel é exercida pelo executado.", "ocupado"),
    ("A ocupação do imóvel vem sendo exercida por terceiros.", "ocupado"),
    ("A ocupação do sítio é mantida irregularmente por posseiros.", "ocupado"),
    ("A invasão da área foi promovida por integrantes de movimento social.", "ocupado"),
    ("A ocupação do imóvel não é exercida por ninguém.", None),
    ("A ocupação do imóvel não é exercida pelo executado.", None),
    ("A ocupação do imóvel será exercida pelo arrematante após a imissão na posse.", None),
    ("Caso a ocupação do imóvel seja exercida por terceiros, a desocupação caberá ao arrematante.", None),
    ("A ocupação do solo é de 30% do terreno.", None),
])
def test_ocupacao_exercida_por_alguem(texto, esperado):
    assert detectar_ocupacao(texto) == esperado
    assert analise(edital=texto)["fatos"].get("ocupacao") == esperado


@pytest.mark.parametrize("texto", [
    "Terreno de frente para a Rua 1, do lado direito de quem da rua olha para o imóvel, confrontando com o lote 6.",
    "Excelente oportunidade para quem busca espaço no interior paulista.",
    "Casa de moradia para trabalhadores rurais, currais e terreiro.",
    "Área explorada: 1,0 ha.",
    "Ocupação: Desocupado. Matrícula nº 12.345.",
])
def test_trecho_de_ocupacao_nao_aponta_frase_que_fala_de_outra_coisa(texto):
    # o sinal veio de outro lugar (campo da fonte, coleta anterior): sem frase que o diga, não há trecho do texto
    assert detectar_ocupacao(texto) != "ocupado" and "ocupado" not in trechos_dos_sinais(["ocupado"], "Sítio à venda", texto)


def test_trecho_de_ocupacao_mostra_a_frase_que_a_diz():
    texto = "Terreno de frente para a Rua 1, de quem da rua olha para o imóvel. O caseiro reside no imóvel com a família."
    assert "reside no imóvel" in trechos_dos_sinais(["ocupado"], "Sítio à venda", texto)["ocupado"]
