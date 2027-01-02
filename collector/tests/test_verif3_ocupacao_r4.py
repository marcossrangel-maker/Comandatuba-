"""Conferência final da leitura de ocupação: pergunta que abre com a circunstância e uso dito na frase seguinte.

"Quando da vistoria, o imóvel estava ocupado? Sim." é quesito corrente de laudo e de auto de constatação: "quando
da", "quanto a" e "mesmo após" dizem o tempo ou o assunto, e a pergunta continua sendo sobre a ocupação. Já
"Quando o imóvel está ocupado, posso visitar?" põe a ocupação como condição de outra pergunta.

"Ocupado por um galpão" é construção; deixa de ser quando a frase seguinte diz que alguém usa o lugar ("Ali
funciona uma oficina"): o anúncio fica ocupado e a análise sai "A confirmar:".

"Desocupado" só sai de afirmação clara, atual e do próprio imóvel. Não sai da regra dita no plural ("Visitas
somente em imóveis desocupados") nem do trecho ("A parte frontal está desocupada"). "O ocupante é o executado."
afirma a ocupação, também depois de "Não há posseiros no imóvel.".
"""

from __future__ import annotations

import pytest

from garimpo import texto
from garimpo.dd import extrair as ext
from garimpo.dd.pdf import ler_texto

from test_residuais_ocupacao_ouvida import da_analise

CIRCUNSTANCIA_COM_OCUPACAO = [
    "Quando da vistoria, o imóvel estava ocupado? Sim.",
    "Quando da diligência, o oficial de justiça encontrou o bem ocupado? Resposta: Sim, pela esposa do executado.",
    "Quando da vistoria havia moradores no imóvel? Resposta: Sim, o executado e dois filhos.",
    "Quando da diligência, a área estava invadida? Sim.",
    "Quando da vistoria, o imóvel estava desocupado? Não.",
    "Quanto à posse: o imóvel está ocupado? Sim, pelo réu.",
    "Mesmo após a intimação, o imóvel continua ocupado? Sim.",
    "Mesmo após o leilão, o imóvel está desocupado? Não.",
]

CIRCUNSTANCIA_COM_IMOVEL_VAZIO = [
    "Quando da vistoria, o imóvel estava ocupado? Não.",
    "Quando da vistoria, o imóvel estava desocupado? Sim.",
]

OCUPACAO_COMO_CONDICAO = [
    "Quando o imóvel está ocupado, posso visitar? Não.",
    "Mesmo ocupado, posso visitar? Não.",
    "Quanto custa desocupar um imóvel ocupado? Depende.",
    "Quando o imóvel está ocupado, quem paga a desocupação? O arrematante.",
    "Mesmo que o imóvel esteja ocupado, posso dar lance? Sim.",
]

USO_NA_FRASE_SEGUINTE = [
    "O terreno é ocupado por um galpão. Ali funciona uma oficina mecânica.",
    "Terreno ocupado por um galpão; ali funciona uma marcenaria.",
    "Terreno ocupado por galpão. No local opera uma transportadora.",
    "O terreno é ocupado por um galpão industrial. A empresa Exemplar Metais Ltda. funciona no local.",
    "O terreno é ocupado por um galpão. A empresa que ali funciona paga aluguel ao executado.",
    "O terreno é ocupado por duas casas. Em uma delas funciona uma mercearia.",
]

SO_CONSTRUCAO = [
    "O terreno é ocupado por um galpão. O portão é de ferro.",
    "Terreno ocupado por uma casa sede e um galpão. A bomba do poço funciona normalmente.",
    "Área ocupada por pastagem. O acesso é por estrada de terra.",
]


def _no_laudo(frase: str):
    return ext.extrair(ler_texto(frase), "laudo")


@pytest.mark.parametrize("frase", CIRCUNSTANCIA_COM_OCUPACAO)
def test_pergunta_que_abre_com_a_circunstancia_e_respondida_com_ocupacao(frase):
    assert texto.detectar_ocupacao(frase) == "ocupado"
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") == "ocupado"
    assert "ocupado" in lido.sinais
    assert da_analise(frase, "laudo") == "ocupado"


@pytest.mark.parametrize("frase", CIRCUNSTANCIA_COM_IMOVEL_VAZIO)
def test_pergunta_que_abre_com_a_circunstancia_e_respondida_com_imovel_vazio(frase):
    assert texto.detectar_ocupacao(frase) == "desocupado"
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") == "desocupado"
    assert "ocupado" not in lido.sinais
    assert da_analise(frase, "laudo") == "desocupado"


@pytest.mark.parametrize("frase", OCUPACAO_COMO_CONDICAO)
def test_a_ocupacao_como_condicao_de_outra_pergunta_nao_diz_nada(frase):
    assert texto.detectar_ocupacao(frase) is None
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") is None
    assert "ocupado" not in lido.sinais
    assert da_analise(frase, "laudo") is None


@pytest.mark.parametrize("frase", USO_NA_FRASE_SEGUINTE)
def test_o_uso_dito_na_frase_seguinte_nao_deixa_a_construcao_calar(frase):
    assert texto.detectar_ocupacao(frase) == "ocupado"
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") != "desocupado"
    assert lido.certeza_sinais.get("ocupado") == "baixa"
    assert da_analise(frase, "laudo") == "a confirmar"


@pytest.mark.parametrize("frase", SO_CONSTRUCAO)
def test_a_construcao_sem_uso_dito_continua_sem_dizer_nada(frase):
    assert texto.detectar_ocupacao(frase) is None
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") is None
    assert "ocupado" not in lido.sinais
    assert da_analise(frase, "laudo") is None


REGRA_NO_PLURAL = [
    "Visitas somente em imóveis desocupados.",
    "Visitação permitida apenas para imóveis desocupados.",
    "Financiamento apenas para imóveis desocupados.",
    "Venda de imóveis desocupados.",
    "Somente imóveis desocupados podem ser visitados.",
]

SO_UM_TRECHO = [
    "A parte frontal está desocupada.",
    "A parte dos fundos está desocupada.",
    "Parte do imóvel está desocupada.",
    "O pavimento superior está desocupado.",
]

O_IMOVEL_VAZIO = [
    "Imóvel desocupado. Visitação mediante agendamento.",
    "Os imóveis estão desocupados.",
    "Todos os imóveis deste lote estão desocupados.",
    "Trata-se de imóveis desocupados.",
    "O imóvel está desocupado.",
]

O_OCUPANTE_DITO = [
    "O ocupante é o executado.",
    "Os ocupantes são o executado e sua família.",
    "Não há invasão. O ocupante do imóvel é o devedor.",
    "Visitas somente em imóveis desocupados; este encontra-se ocupado.",
]

O_OCUPANTE_DEPOIS_DE_NAO_HA_POSSEIROS = [
    "Não há posseiros no imóvel. O ocupante é o executado.",
    "Não há posseiros no imóvel. Os ocupantes são parentes do executado.",
    "Não há invasores. A ocupante é a ex-esposa do executado.",
]

O_OCUPANTE_QUE_NAO_AFIRMA = [
    "O ocupante do imóvel vizinho é o executado.",
    "Se o ocupante é o executado, a desocupação segue o art. 901 do CPC.",
    "O ocupante é responsável pelas despesas de desocupação.",
    "O ocupante será intimado para desocupar.",
    "Foram intimados o ocupante e o executado, na forma do art. 889 do CPC.",
]


@pytest.mark.parametrize("frase", REGRA_NO_PLURAL + SO_UM_TRECHO)
def test_a_regra_no_plural_e_o_trecho_nao_dao_o_imovel_por_vazio(frase):
    assert texto.detectar_ocupacao(frase) is None
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") is None
    assert "ocupado" not in lido.sinais
    assert da_analise(frase, "laudo") is None


@pytest.mark.parametrize("frase", O_IMOVEL_VAZIO)
def test_a_afirmacao_clara_continua_dando_o_imovel_por_vazio(frase):
    assert texto.detectar_ocupacao(frase) == "desocupado"
    assert _no_laudo(frase).fatos.get("ocupacao") == "desocupado"
    assert da_analise(frase, "laudo") == "desocupado"


@pytest.mark.parametrize("frase", O_OCUPANTE_DITO)
def test_o_ocupante_dito_afirma_a_ocupacao(frase):
    assert texto.detectar_ocupacao(frase) == "ocupado"
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") == "ocupado"
    assert da_analise(frase, "laudo") == "ocupado"


@pytest.mark.parametrize("frase", O_OCUPANTE_DEPOIS_DE_NAO_HA_POSSEIROS)
def test_o_ocupante_dito_depois_de_nao_ha_posseiros_nao_deixa_o_imovel_vazio(frase):
    assert texto.detectar_ocupacao(frase) is None
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") is None
    assert lido.certeza_sinais.get("ocupado") == "baixa"
    assert da_analise(frase, "laudo") == "a confirmar"


@pytest.mark.parametrize("frase", O_OCUPANTE_QUE_NAO_AFIRMA)
def test_o_ocupante_citado_sem_afirmacao_nao_diz_nada(frase):
    assert texto.detectar_ocupacao(frase) is None
    lido = _no_laudo(frase)
    assert lido.fatos.get("ocupacao") is None
    assert "ocupado" not in lido.sinais
