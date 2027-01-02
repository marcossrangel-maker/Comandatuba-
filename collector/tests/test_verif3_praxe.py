"""Cláusula de praxe de baixa de gravames: não afirma indisponibilidade.

Muitos editais trazem a cláusula geral de que o juízo mandará cancelar "penhoras, arrestos, hipotecas e
indisponibilidades que recaiam sobre o bem". Ela não diz que há indisponibilidade na matrícula. O sinal só acende
quando a frase prende a lista a um gravame certo: o ato, o processo, o registro feito ("averbadas na matrícula"),
a contagem, o verbo que afirma ("constam", "há", "pesam") ou a palavra sozinha, fora da lista.
"""

from __future__ import annotations

import pytest

from garimpo import enriquecer
from garimpo.dd import extrair as ext
from garimpo.dd.pdf import ler_texto

from test_dd_motor import EDITAL_LIMPO, documento, imovel, por_id, rodar, semaforo

PRAXE = [
    "Após a expedição da carta de arrematação, o MM. Juízo determinará a baixa/cancelamento de penhoras, arrestos, "
    "hipotecas e indisponibilidades que recaiam sobre o(s) bem(ns) (art. 320-G do Prov. 188/24-CNJ).",
    "Com a arrematação, o juízo ordenará o cancelamento das penhoras, hipotecas e indisponibilidades que "
    "eventualmente recaiam sobre o imóvel.",
    "A arrematação será livre de ônus: o juízo determinará a baixa de penhoras e indisponibilidades, nos termos do "
    "art. 320-G do Provimento 149 do CNJ.",
    "O juízo determinará o cancelamento das penhoras e indisponibilidades existentes sobre o imóvel, conforme matrícula.",
    "Será expedido mandado para cancelamento das penhoras e das indisponibilidades que pesam sobre o imóvel.",
    "Será expedido mandado de cancelamento de penhoras, hipotecas e indisponibilidades porventura existentes.",
    "Serão canceladas as penhoras, hipotecas e indisponibilidades que recaiam sobre o imóvel.",
    "A carta de arrematação servirá para o cancelamento de penhoras, arrestos, hipotecas e indisponibilidades.",
    "Eventuais penhoras, arrestos e indisponibilidades serão canceladas após a expedição da carta de arrematação.",
    "Eventuais penhoras, hipotecas e indisponibilidades que recaiam sobre o imóvel serão canceladas com a carta de "
    "arrematação.",
    "Os ônus, penhoras, hipotecas e indisponibilidades serão cancelados por ordem do juízo da execução.",
    "Após a arrematação, as penhoras, hipotecas e indisponibilidades serão levantadas, cabendo ao arrematante as "
    "custas do cartório.",
    "Caberá ao arrematante requerer a baixa de penhoras, hipotecas e indisponibilidades.",
    "Caberá ao arrematante requerer a baixa das penhoras, hipotecas e indisponibilidades.",
    "Ficará a cargo do arrematante a baixa de eventuais penhoras, hipotecas e indisponibilidades.",
    "Caberá ao arrematante providenciar o cancelamento de quaisquer penhoras, arrestos e indisponibilidades.",
    "Baixa de penhoras, hipotecas e indisponibilidades: por conta do arrematante.",
]

GRAVAME_CERTO = [
    "Será determinado o cancelamento da indisponibilidade averbada na Av.7 da matrícula.",
    "O juízo determinará o cancelamento das indisponibilidades que recaem sobre o imóvel.",
    "As indisponibilidades serão baixadas pelo juízo após a arrematação.",
    "O juízo determinará o cancelamento das três indisponibilidades averbadas na matrícula.",
    "O arrematante arcará com os custos de baixa das indisponibilidades averbadas na matrícula.",
    "O arrematante deverá requerer a baixa das penhoras e indisponibilidades averbadas na matrícula.",
    "Caberá ao arrematante requerer a baixa de penhoras, hipotecas e indisponibilidades averbadas na matrícula.",
    "O juízo determinará a baixa das penhoras e indisponibilidades das Av.5 e Av.7.",
    "O juízo determinará o cancelamento das penhoras, hipotecas e indisponibilidades, inclusive a da Av.7.",
    "As penhoras e as duas indisponibilidades serão canceladas após a arrematação.",
    "As penhoras e indisponibilidades acima serão canceladas pelo juízo.",
    "As penhoras e indisponibilidades que constam da matrícula serão canceladas.",
    "Há penhoras e indisponibilidades averbadas, que serão canceladas após a arrematação.",
    "Constam penhoras, hipotecas e indisponibilidades na matrícula, cuja baixa o juízo determinará.",
    "O imóvel possui indisponibilidades, cuja baixa será determinada pelo juízo.",
    "O cancelamento das indisponibilidades decretadas nos processos 1005678-29.2023.8.26.0048 e outros será "
    "requerido pelo arrematante.",
    "Sobre o imóvel pesam penhoras e indisponibilidades.",
    "Matrícula com penhoras, hipotecas e indisponibilidades.",
    "Consta indisponibilidade averbada na Av.7 da matrícula. O MM. Juízo determinará a baixa das penhoras, "
    "hipotecas e indisponibilidades que recaiam sobre o bem.",
]


def _no_anuncio(frase: str) -> bool:
    return "indisponibilidade" in enriquecer.detectar_sinais("", frase, None)


def _no_edital(frase: str) -> bool:
    return "indisponibilidade" in ext.extrair(ler_texto(frase), "edital").sinais


@pytest.mark.parametrize("frase", PRAXE)
def test_a_clausula_de_praxe_nao_acusa_indisponibilidade(frase):
    assert not _no_anuncio(frase)
    assert not _no_edital(frase)
    analise = rodar(imovel(descricao=frase), docs=[documento("edital", EDITAL_LIMPO + "\n" + frase)])
    assert "indisponibilidade" not in por_id(analise)


@pytest.mark.parametrize("frase", GRAVAME_CERTO)
def test_a_lista_presa_a_um_gravame_certo_continua_acusando(frase):
    assert _no_anuncio(frase)
    assert _no_edital(frase)


def test_a_clausula_de_praxe_nao_tira_o_imovel_do_verde_por_indisponibilidade():
    com = rodar(imovel(descricao=PRAXE[0], sinais=enriquecer.detectar_sinais("", PRAXE[0], None)), docs=[])
    sem = rodar(imovel(), docs=[])
    assert semaforo(com) == semaforo(sem)
    assert "indisponibilidade" not in por_id(com)


# a leitura anterior acusava estas duas no edital: com o piso, voltam como "A confirmar" (custo declarado do piso)
ANTERIOR_ACUSAVA = {
    "Serão canceladas as penhoras, hipotecas e indisponibilidades que recaiam sobre o imóvel.",
    "Caberá ao arrematante providenciar o cancelamento de quaisquer penhoras, arrestos e indisponibilidades.",
}


@pytest.mark.com_piso
@pytest.mark.parametrize("frase", [f for f in PRAXE if f not in ANTERIOR_ACUSAVA])
def test_com_o_piso_a_clausula_de_praxe_continua_sem_alarme(frase):
    """A leitura anterior também não acusava a cláusula: o piso não a traz de volta."""
    assert not _no_anuncio(frase)
    assert not _no_edital(frase)


@pytest.mark.com_piso
@pytest.mark.parametrize("frase", sorted(ANTERIOR_ACUSAVA))
def test_com_o_piso_o_que_a_leitura_anterior_acusava_fica_a_confirmar(frase):
    assert not _no_anuncio(frase)
    lido = ext.extrair(ler_texto(frase), "edital")
    assert lido.certeza_sinais.get("indisponibilidade") == "baixa"
    analise = rodar(imovel(), docs=[documento("edital", EDITAL_LIMPO + "\n" + frase)])
    assert por_id(analise)["indisponibilidade"]["titulo"].startswith("A confirmar:")
