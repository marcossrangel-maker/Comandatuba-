"""Ocupação dita por quem o perito ouviu, pelo título "IMÓVEL OCUPADO:", pelo campo respondido e pela pergunta do quesito.

Casos vistos ao conferir a análise com documentos reais (um laudo que cita "a moradora do imóvel" entre os presentes
à vistoria) e ao sondar as formas vizinhas. Todos os textos são inventados.
"""
from __future__ import annotations

import pytest

from garimpo.dd.extrair import extrair
from garimpo.dd.pdf import ler_texto
from garimpo.texto import detectar_ocupacao
from test_dd_motor import EDITAL_LIMPO, PROCESSO, documento, imovel, por_id, rodar, semaforo
from test_dd_residuais_gravames_2 import LAUDO

CABECA = f"EDITAL DE LEILÃO\nProcesso nº {PROCESSO}\nImóvel rural, matrícula nº 22.222.\n"


def da_analise(frase: str, tipo: str):
    """Como a análise lê a frase no edital ou no laudo: "ocupado", "desocupado", "a confirmar" ou ``None``."""
    docs = [documento("edital", EDITAL_LIMPO + (frase if tipo == "edital" else "") + "\n")]
    if tipo == "laudo":
        docs.append(documento("laudo", LAUDO + frase + "\n"))
    r = rodar(imovel(processo=PROCESSO), docs=docs)
    achado = por_id(r).get("ocupado")
    if r["fatos"].get("ocupacao"):
        assert (achado is not None) == (r["fatos"]["ocupacao"] == "ocupado")
        return r["fatos"]["ocupacao"]
    if achado:
        assert achado["titulo"].startswith("A confirmar:") and achado["gravidade"] == "atencao" and semaforo(r) == "amarelo"
        return "a confirmar"
    return None


# (frase, o que o coletor lê no anúncio, o que a análise lê no documento)
CASOS = [
    # quem esteve na vistoria, ou foi ouvido, é morador do imóvel
    ("A vistoria foi acompanhada pelo advogado do autor e pela moradora do imóvel e esposa do requerido, Sra. Maria da Silva Fictícia.", "ocupado", "ocupado"),
    ("A vistoria foi realizada na presença do assistente técnico do autor e da moradora do imóvel e esposa do requerido.", "ocupado", "ocupado"),
    ("Fomos recebidos pelo morador do imóvel, Sr. Fulano Ficticio Pereira.", "ocupado", "ocupado"),
    ("O perito foi recebido pela moradora do imóvel.", "ocupado", "ocupado"),
    ("Segundo o morador do imóvel, a casa foi reformada em 2020.", "ocupado", "ocupado"),
    ("Conforme informações prestadas pelos moradores do imóvel, a nascente seca no inverno.", "ocupado", "ocupado"),
    ("Estava presente a moradora do imóvel.", "ocupado", "ocupado"),
    ("O perito fez-se acompanhar pela moradora do imóvel.", "ocupado", "ocupado"),
    ("O acesso foi franqueado pelos ocupantes do imóvel.", "ocupado", "ocupado"),
    # o aposto de alguém que o texto nomeia
    ("Fomos atendidos pela Sra. Maria da Silva Fictícia, moradora do imóvel.", "ocupado", "ocupado"),
    ("O Sr. Fulano Ficticio Pereira, morador do imóvel, informou que a água vem de poço.", "ocupado", "ocupado"),
    ("Maria da Silva Fictícia, moradora do imóvel, declarou que a casa tem três quartos.", "ocupado", "ocupado"),
    ("Fomos atendidos pela esposa do executado, moradora do imóvel.", "ocupado", "ocupado"),
    ("O imóvel possui casa sede, morador do imóvel não identificado.", None, None),
    ("A casa, moradora do imóvel há anos, é de alvenaria.", None, None),
    # supõe que há moradores, sem que ninguém os tenha visto
    ("Não foi possível contato com os moradores do imóvel.", None, "a confirmar"),
    ("A vistoria ocorreu sem a presença dos moradores do imóvel.", None, "a confirmar"),
    ("A visitação depende de autorização dos ocupantes do imóvel.", None, "a confirmar"),
    ("Visitas mediante contato com os moradores do imóvel.", None, "a confirmar"),
    ("Fomos recebidos pelos moradores do local.", None, "a confirmar"),
    # não é o morador deste imóvel, ou é o ocupante em tese da cláusula
    ("Os moradores do bairro informaram que o imóvel está vazio.", "desocupado", "desocupado"),
    ("Não há moradores no imóvel.", "desocupado", "desocupado"),
    ("Segundo moradores da região, o imóvel está abandonado.", None, None),
    ("O antigo morador do imóvel informou que se mudou em 2019.", None, None),
    ("O ex-morador do imóvel informou que a casa está vazia.", "desocupado", "desocupado"),
    ("Será expedido mandado para intimação dos ocupantes do imóvel.", None, None),
    ("Caso não haja acordo, os moradores do imóvel serão notificados, conforme decisão.", None, None),
    ("Conforme o edital, a desocupação caberá ao arrematante, intimando-se os ocupantes do imóvel.", None, None),
    ("A vistoria foi acompanhada pelos moradores do imóvel vizinho.", None, None),
    ("Fomos recebidos pelo Sr. Fulano Ficticio Pereira, morador do imóvel vizinho.", None, None),
    ("Segundo o morador do sítio ao lado, o imóvel está fechado há anos.", None, None),
    ("A vistoria será acompanhada pelos ocupantes do imóvel, se houver.", None, None),
    ("Eventual acompanhamento pelos moradores do imóvel não impede a vistoria.", None, None),
    # o título "IMÓVEL OCUPADO:" seguido só da providência: o anúncio diz ocupado; no documento, sai a confirmar
    ("IMÓVEL OCUPADO: A desocupação do imóvel será realizada mediante expedição de Mandado de Imissão na Posse, que será expedido pelo Juízo.", "ocupado", "a confirmar"),
    ("IMÓVEL OCUPADO: desocupação por conta do arrematante.", "ocupado", "a confirmar"),
    ("Imóvel ocupado: desocupação por conta do comprador.", "ocupado", "a confirmar"),
    ("IMÓVEL OCUPADO: as providências para imissão na posse serão do comprador.", "ocupado", "a confirmar"),
    ("Situação: imóvel ocupado: a desocupação correrá por conta do arrematante.", "ocupado", "ocupado"),
    ("IMÓVEL OCUPADO: caso o imóvel esteja ocupado, a desocupação caberá ao arrematante.", None, None),
    ("Caso conste IMÓVEL OCUPADO: desocupação por conta do arrematante.", "ocupado", None),
    ("IMÓVEL OCUPADO: sim.", "ocupado", "ocupado"),
    ("Imóvel ocupado: sim, pelo caseiro.", "ocupado", "ocupado"),
    ("IMÓVEL OCUPADO: residem no local o executado e sua família.", "ocupado", "ocupado"),
    ("Imóvel ocupado. Desocupação por conta do adquirente.", "ocupado", "ocupado"),
    ("O imóvel não está ocupado: não há moradores.", "desocupado", "desocupado"),
    # o campo respondido e o campo em branco
    ("IMÓVEL OCUPADO: não.", "desocupado", "desocupado"),
    ("Imóvel ocupado: Não", "desocupado", "desocupado"),
    ("Ocupação: não.", "desocupado", "desocupado"),
    ("Desocupado: não.", "ocupado", "ocupado"),
    ("IMÓVEL OCUPADO: não informado.", None, None),
    ("Imóvel ocupado: não consta.", None, None),
    ("Imóvel ocupado: a verificar.", None, None),
    ("Ocupação: não informada.", None, None),
    ("IMÓVEL OCUPADO: não há informações nos autos.", None, None),
    # formulário de marcar
    ("Imóvel ocupado: ( ) sim (x) não", "desocupado", "desocupado"),
    ("Imóvel ocupado: (x) sim ( ) não", "ocupado", "ocupado"),
    ("Imóvel ocupado: ( ) sim ( ) não", None, None),
    ("Situação do imóvel: ( ) ocupado (x) desocupado", "desocupado", "desocupado"),
    ("Situação do imóvel: (x) ocupado ( ) desocupado", "ocupado", "ocupado"),
    # a pergunta do quesito vale pelo que a resposta diz
    ("Ocupado? Não.", "desocupado", "desocupado"),
    ("O imóvel está ocupado? Não.", "desocupado", "desocupado"),
    ("O imóvel encontra-se ocupado? Resposta: Não.", "desocupado", "desocupado"),
    ("O imóvel está ocupado? Sim, pelo executado.", "ocupado", "ocupado"),
    ("Quesito 3: O imóvel está ocupado? Resposta: Sim.", "ocupado", "ocupado"),
    ("O imóvel está ocupado? R: Não, está vazio.", "desocupado", "desocupado"),
    ("Imóvel ocupado?", None, None),
    ("O imóvel está ocupado? Prejudicado.", None, None),
    ("O imóvel está ocupado? Não informado.", None, None),
    ("O imóvel está ocupado por terceiros? Não.", None, None),
    ("Há moradores no imóvel? Não.", "desocupado", "desocupado"),
    ("Há moradores no imóvel? Sim, o caseiro.", "ocupado", "ocupado"),
    ("O imóvel está desocupado? Sim.", "desocupado", "desocupado"),
    ("O imóvel está desocupado? Não, reside no local o executado.", "ocupado", "ocupado"),
    ("O executado reside no imóvel? Não.", None, None),
    ("O executado reside no imóvel? Sim.", "ocupado", "ocupado"),
]


@pytest.mark.parametrize("frase, esperado", [(f, c) for f, c, _ in CASOS])
def test_coletor_le_a_ocupacao_do_anuncio(frase, esperado):
    assert detectar_ocupacao(frase) == esperado


@pytest.mark.parametrize("frase, esperado", [(f, a) for f, _, a in CASOS])
@pytest.mark.parametrize("tipo", ["edital", "laudo"])
def test_analise_le_a_ocupacao_do_documento(tipo, frase, esperado):
    assert da_analise(frase, tipo) == esperado


@pytest.mark.parametrize("frase", [
    "IMÓVEL OCUPADO: desocupação por conta do arrematante.",
    "IMÓVEL OCUPADO: as providências para imissão na posse serão do comprador.",
    "IMÓVEL OCUPADO: A desocupação do imóvel será realizada mediante mandado de imissão na posse.",
])
def test_titulo_isolado_seguido_da_providencia_sai_a_confirmar(frase):
    ex = extrair(ler_texto(CABECA + frase), "edital")
    assert "ocupacao" not in ex.fatos and ex.certeza_sinais.get("ocupado") == "baixa"
    assert "OCUPADO" in ex.evidencias_sinais["ocupado"][0].trecho


MODELO = CABECA + """ÔNUS: Eventuais constantes na matrícula imobiliária.
HIPOTECA: Eventual gravame de hipoteca extingue-se com a arrematação.
MEAÇÃO: A quota-parte do coproprietário recairá sobre o produto da alienação do bem.
IMÓVEL OCUPADO: A desocupação do imóvel será realizada mediante expedição de mandado de imissão na posse.
COMISSÃO: A comissão do leiloeiro é de 5% sobre o valor da arrematação.
"""


def test_titulo_numa_serie_de_titulos_de_clausula_e_praxe():
    ex = extrair(ler_texto(MODELO), "edital")
    assert "ocupacao" not in ex.fatos and "ocupado" not in ex.sinais and "ocupado" not in ex.certeza_sinais
    assert any("desocupação por cláusula geral" in a for a in ex.avisos)


def test_no_modelo_de_clausulas_a_afirmacao_do_laudo_continua_valendo():
    laudo = LAUDO + "A vistoria foi acompanhada pela moradora do imóvel e esposa do requerido.\n"
    r = rodar(imovel(processo=PROCESSO), docs=[documento("edital", MODELO), documento("laudo", laudo)])
    achado = por_id(r)["ocupado"]
    assert r["fatos"]["ocupacao"] == "ocupado" and not achado["titulo"].startswith("A confirmar:")
    assert any("moradora do imóvel" in e["trecho"] for e in achado["evidencias"])


def test_titulo_em_minusculas_no_modelo_nao_e_titulo_de_clausula():
    ex = extrair(ler_texto(MODELO.replace("IMÓVEL OCUPADO: A desocupação do imóvel será realizada mediante expedição de mandado de imissão na posse.",
                                          "Imóvel ocupado: desocupação por conta do comprador.")), "edital")
    assert ex.certeza_sinais.get("ocupado") == "baixa"
