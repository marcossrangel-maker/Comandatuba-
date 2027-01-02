"""Piso de segurança nos casos em que as duas leituras já divergiram.

``piso_divergencias.json`` traz frases sintéticas que a leitura anterior lia como risco e que alguma versão da
leitura atual calou durante a terceira verificação (desconstituição de penhora que caiu depois, "Multa ambiental:
não paga", "Valor de 50% do imóvel", pergunta sobre o imóvel desocupado respondida "não", o cancelamento de um gravame
ao lado de outro que continua, e outras), cada uma com o
que a leitura anterior acusava: os sinais do anúncio, os sinais, os ônus e a ocupação lidos em cada tipo de
documento, e o semáforo e os achados de risco da análise.

Os testes não fixam o que a leitura atual diz sozinha (ela pode acertar ou errar cada caso). Fixam o que o piso
garante com as duas leituras juntas: nenhum risco dessa tabela some, nenhum vira leitura em tese, nenhum gravame sai
da lista, o imóvel não é dado por desocupado sem o acordo das duas e o semáforo não melhora.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from garimpo import enriquecer, texto
from garimpo.dd import extrair as ext
from garimpo.dd.pdf import ler_texto

from test_dd_motor import EDITAL_LIMPO, MATRICULA_LIMPA, documento, imovel, rodar

pytestmark = pytest.mark.com_piso

CASOS = json.loads(Path(__file__).with_name("piso_divergencias.json").read_text(encoding="utf-8"))
TIPOS = ("edital", "matricula", "laudo")
CAMADAS = ("anuncio", "edital", "matricula")
_GRAVIDADE = {"atencao": 1, "critico": 2}
_SEMAFORO = {"verde": 0, "amarelo": 1, "vermelho": 2}
_ATO = re.compile(r"\b(?:R|Av)\.\d+")


def _casos(filtro=lambda caso: True):
    return [pytest.param(caso, id=caso["id"]) for caso in CASOS if filtro(caso)]


def _por_camada(chave, filtro):
    return [pytest.param(caso, nome, id=f"{caso['id']}-{nome}")
            for caso in CASOS for nome, parte in caso[chave].items() if filtro(parte)]


def _chave_do_onus(frase: str) -> tuple[str, frozenset[str]]:
    return frase.split(" (")[0].strip().lower(), frozenset(_ATO.findall(frase))


def _onus_que_faltam(listados: list[str], esperados: list[str]) -> list[str]:
    """Ônus esperados que a lista não traz: vale o mesmo ato, ou a menção sem ato coberta por gravame do mesmo tipo."""
    chaves = [_chave_do_onus(f) for f in listados]
    faltam = []
    for frase in esperados:
        rotulo, atos = _chave_do_onus(frase)
        mesmos = [a for r, a in chaves if r == rotulo]
        if not (any(atos & a for a in mesmos) or (not atos and mesmos)):
            faltam.append(frase)
    return faltam


def test_a_tabela_tem_casos_de_todas_as_frentes():
    assert len(CASOS) >= 140
    assert len({caso["id"] for caso in CASOS}) == len(CASOS)
    prefixos = {caso["id"].rstrip("abcdefghijklmnopx") for caso in CASOS}
    assert {"N1", "N3", "N5", "N7", "M2", "R3-1", "R3-3", "R3-7", "R4-1", "R4-2", "R4-4"} <= prefixos
    # as regressões que a segunda revisão de gravames e sinais achou (o cancelamento que alcança outro gravame, a decisão
    # recorrida, o usufruto ao lado de gravame cancelado, o arrendamento em andamento, a chácara em loteamento)
    assert {"P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"} <= prefixos


@pytest.mark.parametrize("caso", _casos(lambda c: c.get("coletor")))
def test_o_anuncio_mantem_os_sinais_da_leitura_anterior(caso):
    lidos = enriquecer.detectar_sinais("", caso["texto"], None)
    assert not [s for s in caso["coletor"] if s not in lidos], lidos


@pytest.mark.parametrize("caso", _casos(lambda c: c["ocupacao"] != "desocupado"))
def test_o_anuncio_nao_da_por_desocupado_o_que_a_leitura_anterior_nao_dava(caso):
    lida = texto.detectar_ocupacao(caso["texto"])
    if caso["ocupacao"] == "ocupado":
        assert lida == "ocupado"
    else:
        assert lida != "desocupado"


@pytest.mark.parametrize("caso, tipo", _por_camada("extracao", lambda parte: True))
def test_o_documento_mantem_sinais_onus_e_ocupacao(caso, tipo):
    esperado = caso["extracao"][tipo]
    ex = ext.extrair(ler_texto(caso["texto"]), tipo)
    for sinal, certeza in esperado.get("sinais", {}).items():
        assert sinal in ex.sinais, (sinal, sorted(ex.sinais))
        if certeza != "tese":
            assert ex.certeza_sinais.get(sinal, "baixa") != "tese", sinal
    assert not _onus_que_faltam(ex.fatos.get("onus") or [], esperado.get("onus", []))
    if esperado["ocupacao"] != "desocupado":
        assert ex.fatos.get("ocupacao") != "desocupado"


def _analise(caso, camada):
    frase = caso["texto"]
    if camada == "anuncio":
        ocupacao = texto.detectar_ocupacao(frase)
        sinais = list(enriquecer.detectar_sinais("", frase, None)) + (["ocupado"] if ocupacao == "ocupado" else [])
        return rodar(imovel(descricao=frase, sinais=sinais, **({"ocupacao": ocupacao} if ocupacao else {})), docs=[])
    if camada == "edital":
        return rodar(imovel(), docs=[documento("edital", EDITAL_LIMPO + "\n" + frase)])
    return rodar(imovel(), docs=[documento("edital", EDITAL_LIMPO), documento("matricula", MATRICULA_LIMPA + "\n" + frase)])


@pytest.mark.parametrize("caso, camada", _por_camada("analise", lambda parte: parte["achados"] or parte["semaforo"] == "vermelho"))
def test_a_analise_nao_perde_achado_nem_melhora_o_semaforo(caso, camada):
    esperado = caso["analise"][camada]
    resultado = _analise(caso, camada)
    gravidades = {a["id"]: a["gravidade"] for a in resultado["achados"]}
    for achado, gravidade in esperado["achados"].items():
        assert achado in gravidades, (achado, sorted(gravidades))
        assert _GRAVIDADE.get(gravidades[achado], 0) >= _GRAVIDADE[gravidade], (achado, gravidades[achado])
    assert _SEMAFORO[resultado["parecer"]["semaforo"]] >= _SEMAFORO[esperado["semaforo"]]
    assert "favoravel_desocupado" not in gravidades or esperado["achados"].get("ocupado") is None


def test_sem_o_piso_a_tabela_nao_e_garantida(monkeypatch):
    """O piso é o que sustenta a tabela: desligado, o teste de extração usa só a leitura atual, sem a anterior."""
    from garimpo import piso

    chamadas = []
    monkeypatch.setattr(piso, "unir", lambda nova, antiga: chamadas.append(1) or [])
    ext.extrair(ler_texto(CASOS[0]["texto"]), "matricula")
    assert chamadas, "com o piso ligado a leitura anterior é consultada"
    chamadas.clear()
    monkeypatch.setattr(piso, "ATIVO", False)
    ext.extrair(ler_texto(CASOS[0]["texto"]), "matricula")
    assert not chamadas
