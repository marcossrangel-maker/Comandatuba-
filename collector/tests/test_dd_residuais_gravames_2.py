"""De quem é cada gravame, segunda passada: os casos achados pela verificação independente da primeira.

Duas frentes. Na primeira, gravames de outro credor que passavam em silêncio; na segunda, textos que davam
alerta sem haver outro credor. Documentos sintéticos, com nomes fictícios e números de processo válidos.

O esperado é o que o achado "outros gravames" diz: "alta" (afirma), "baixa" (sai como "A confirmar:") ou
nenhum. "baixa+" aceita "baixa" ou "alta" (o que importa é não calar); "baixa-" aceita nenhum ou "baixa" (o
que importa é não afirmar).
"""
import time

import pytest

from test_dd_datajud import cnj
from test_dd_motor import EDITAL_LIMPO, MATRICULA_LIMPA, PROCESSO, documento, imovel, rodar
from test_dd_residuais_gravames import OUTRO, TRABALHISTA, analise, outros_credores

TERCEIRO = cnj(sequencial="1009999", ano="2021", origem="0114")
FEDERAL = cnj(sequencial="5001234", ano="2022", jtr="403", origem="6105")
SITIO = "Sítio de 12 hectares em Atibaia, com casa sede e pomar. "
NATUREZA = "Cumprimento de sentença."
LAUDO = (f"LAUDO DE AVALIAÇÃO\nProcesso nº {PROCESSO}\n1ª Vara Cível da Comarca de Atibaia\n"
         "Imóvel: Sítio Santa Luzia, com área de 12 hectares, matrícula nº 12.345 do Registro de Imóveis de Atibaia.\n"
         "Valor da avaliação: R$ 1.500.000,00 em 10/03/2026.\nO imóvel foi vistoriado.\n")
ACEITA = {"alta": ("alta",), "baixa": ("baixa",), "baixa+": ("baixa", "alta"), "baixa-": (None, "baixa"), None: (None,)}


def confere(resultado, esperado):
    assert outros_credores(resultado) in ACEITA[esperado]


def do_edital(texto):
    return analise(edital=texto)


def da_matricula(texto):
    return analise(matricula=texto)


def do_anuncio(texto):
    """Só o anúncio, que traz o número do processo do leilão; os documentos são os limpos."""
    return rodar(imovel(processo=PROCESSO, sinais=[], descricao=SITIO + texto))


def com_cabecalho(troca, matricula="", extra="", de=NATUREZA, exequente=None):
    """Edital com a natureza (ou outro trecho do cabeçalho) trocada e, se for o caso, outro exequente."""
    edital = EDITAL_LIMPO.replace(de, troca)
    if exequente:
        edital = edital.replace("Banco Exemplo S.A.", exequente)
    docs = [documento("edital", edital + extra + "\n")]
    if matricula is not None:
        docs.append(documento("matricula", MATRICULA_LIMPA + matricula + "\n"))
    return rodar(imovel(), docs=docs)


# --------------------------------------------------------------------------- #
# Primeira frente: o gravame de outro credor não pode passar em silêncio
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("matricula", [
    # o número do leilão no fecho da certidão, ou em outro ponto do ato, não é o do ato
    f"Av.5 - PENHORA, processo nº {PROCESSO}.\nAv.6 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\n"
    f"CERTIFICO E DOU FÉ. Pedido de certidão referente ao processo nº {PROCESSO}.",
    f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nCERTIFICO que a presente certidão foi expedida "
    f"para instruir os autos do processo nº {PROCESSO}, da 1ª Vara Cível de Atibaia.",
    f"Av.6 - PENHORA, processo nº {OUTRO}. Consta ainda a penhora da Av.5, extraída do processo nº {PROCESSO}.",
    f"Av.6 - PENHORA. Processo nº {OUTRO}, movido por Cooperativa Exemplar. Valor: R$ 10.000,00. "
    f"Comunicada ao juízo do processo nº {PROCESSO}.",
    f"Av.5 - PENHORA, processo nº {PROCESSO}, exequente Banco Exemplo S.A.\nAv.6 - PENHORA, processo nº {OUTRO}. "
    f"A penhora da Av.5, do processo nº {PROCESSO}, tem preferência.",
    # o desdobramento dito longe do número não faz dele o número de um incidente
    f"Av.5 - PENHORA. Incidente de cumprimento de sentença nº {OUTRO}, da 3ª Vara Cível de Campinas.",
    f"Av.5 - PENHORA. Em razão do incidente de desconsideração, na execução nº {OUTRO}.",
    f"Av.5 - PENHORA. Rejeitados os embargos à execução nos autos nº {OUTRO}, da 3ª Vara Cível de Campinas.",
    f"Av.5 - PENHORA. Extraída do incidente de cumprimento de sentença, autos nº {OUTRO}, exequente Cooperativa Exemplar.",
    f"Av.5 - PENHORA. Julgado o recurso, prosseguiu a execução no processo nº {OUTRO}, movida por Cooperativa Exemplar.",
    # a averbação da execução (CPC, art. 828), a constrição judicial e a penhora dita só pelo verbo
    f"Av.5 - Nos termos do art. 828 do CPC, averba-se que foi admitida a execução nº {OUTRO}, movida por Cooperativa "
    "Exemplar contra o proprietário.",
    f"Av.5 - AVERBAÇÃO (art. 828 do CPC). Conforme certidão expedida nos autos nº {OUTRO}, foi distribuída ação de "
    "execução de título extrajudicial movida por Cooperativa Exemplar.",
    f"Av.5 - EXECUÇÃO. Averba-se, na forma do art. 828 do CPC, a execução de título extrajudicial nº {OUTRO}, exequente "
    "Cooperativa Exemplar.",
    f"Av.5 - Certidão do art. 615-A do CPC: ajuizada execução por Cooperativa Exemplar, processo nº {OUTRO}.",
    f"Av.5 - DISTRIBUIÇÃO DE AÇÃO. Processo nº {OUTRO}, ação de execução movida por Cooperativa Exemplar.",
    f"Av.5 - Pelo mandado expedido nos autos nº {OUTRO}, o imóvel desta matrícula foi penhorado em favor de Cooperativa "
    "Exemplar.",
    f"Av.5 - CONSTRIÇÃO JUDICIAL. Processo nº {OUTRO}, movido por Cooperativa Exemplar.",
    # o cancelamento de outro ato não tira este; o ato com dois tipos conta a constrição
    f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO DA PENHORA da Av.3.",
    f"Av.5 - INDISPONIBILIDADE E PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.",
    f"Av.5 - Sobre os direitos decorrentes da alienação fiduciária foi averbada PENHORA, processo nº {OUTRO}, exequente "
    "Cooperativa Exemplar.",
    # sem número no padrão do CNJ, decide o juízo trabalhista
    "Av.5 - PENHORA expedida pela 2ª Vara do Trabalho de Jundiaí.",
    "Av.5 - PENHORA. Extraída dos autos da reclamação trabalhista nº 1234/2015, da 2ª Vara do Trabalho de Jundiaí.",
])
def test_matricula_afirma_o_gravame_de_outro_processo(matricula):
    confere(da_matricula(matricula), "alta")


@pytest.mark.parametrize("matricula", [
    # sem número no padrão do CNJ: a vara de outra cidade, ou o credor dito fora do rótulo
    "Av.5 - PENHORA. Execução fiscal nº 1234/2018, da Vara da Fazenda Pública de Campinas.",
    "Av.4 - PENHORA. Autos nº 1234/2009, da 2ª Vara Cível de Campinas.",
    "Av.5 - PENHORA. Por ofício da 4ª Vara Cível da Comarca de Campinas, procede-se à penhora do imóvel.",
    "Av.5 - PENHORA. Nos autos da execução em que Cooperativa Exemplar move contra Fulano Ficticio Pereira, foi penhorado "
    "o imóvel.",
    # o nome que contém o do exequente pode ser o de outra empresa do grupo
    f"Av.5 - PENHORA. Processo nº {OUTRO}, exequente Banco Exemplo do Nordeste S.A.",
    "Av.5 - PENHORA em favor de Banco Exemplo Leasing S.A. Arrendamento Mercantil.",
])
def test_matricula_nao_cala_o_gravame_que_pode_ser_de_outro(matricula):
    confere(da_matricula(matricula), "baixa+")


@pytest.mark.parametrize("edital, esperado", [
    # o processo, o juízo ou o credor ditos antes da palavra "penhora"
    (f"No processo nº {OUTRO}, da 3ª Vara Cível de Campinas, foi deferida a penhora do imóvel, averbada sob nº 6.", "alta"),
    (f"Ônus: processo nº {OUTRO} - penhora averbada sob Av.6.", "alta"),
    ("Por ordem da 2ª Vara do Trabalho de Jundiaí, foi averbada penhora na Av.6 da matrícula.", "alta"),
    (f"Nos autos nº {OUTRO}, em trâmite na 3ª Vara Cível de Campinas, o imóvel foi penhorado por Cooperativa Exemplar.", "alta"),
    ("Cooperativa Exemplar possui penhora averbada na Av.6 da matrícula.", "baixa"),
    (f"ÔNUS:\nAv.6  {OUTRO}  Cooperativa Exemplar  Penhora", "alta"),
    # uma menção com dois processos ou dois credores
    (f"Ônus: penhoras averbadas nos processos nº {PROCESSO} e nº {OUTRO}.", "alta"),
    (f"AV.5 e AV.6 - PENHORAS, processos nº {PROCESSO} e nº {OUTRO}, respectivamente.", "alta"),
    (f"Ônus: AV.5 - PENHORA, processos nº {PROCESSO} e nº {OUTRO}.", "alta"),
    ("Ônus: PENHORA em favor do Banco Exemplo S.A. e de Cooperativa Exemplar.", "baixa+"),
    ("Ônus: penhoras das Av.5, Av.6 e Av.7.", "baixa+"),
    # a averbação da execução e a constrição judicial
    (f"Ônus: AV.3 - averbação nos termos do art. 828 do CPC, processo nº {OUTRO}, exequente Cooperativa Exemplar.", "alta"),
    (f"Sobre o imóvel recai constrição judicial determinada no feito nº {OUTRO}.", "alta"),
    # sem número inteiro: a vara de outra cidade
    ("Ônus: Av.6 - PENHORA expedida pela 4ª Vara Cível da Comarca de Campinas.", "baixa+"),
    ("Ônus: AV.6 - PENHORA, processo nº 1005678-29.2023, 3ª Vara Cível de Campinas.", "baixa+"),
    ("Ônus: AV.6 - PENHORA em favor de Banco Exemplo Leasing S.A.", "baixa+"),
    # tabela com barra vertical: a linha inteira é uma menção
    (f"ÔNUS:\nAv.5 | Penhora | {PROCESSO} | Banco Exemplo S.A.\nAv.6 | Penhora | {OUTRO} | Cooperativa Exemplar", "alta"),
    (f"ÔNUS:\nAv.6 | 11/02/2024 | Penhora | {OUTRO} | Cooperativa Exemplar", "alta"),
    ("ÔNUS:\nAv.5 | Penhora | Exequenda\nAv.6 | Penhora | 2ª Vara do Trabalho de Jundiaí", "alta"),
    # lista com parênteses: a marca da primeira penhora não passa para a segunda
    ("Ônus: Av.5 (penhora exequenda), Av.6 (penhora).", "alta"),
    ("Ônus: Av.5 (penhora destes autos), Av.6 (penhora em favor de Cooperativa Exemplar).", "alta"),
    (f"Ônus: constam da matrícula: Av.5 (penhora exequenda), Av.6 (penhora - proc. {OUTRO}).", "alta"),
    # a ação de outro credor averbada, dita como distribuição
    ("Ônus: Av.5 - Distribuição de ação de execução movida por Cooperativa Exemplar.", "baixa+"),
    (f"Ônus: Av.5 - Distribuição de ação, processo nº {OUTRO}, movida por Cooperativa Exemplar.", "alta"),
    ("Ônus: Av.11 Distribuição de Ação: outros autos.", "baixa+"),
])
def test_edital_nao_cala_o_gravame_de_outro(edital, esperado):
    confere(do_edital(edital), esperado)


@pytest.mark.parametrize("anuncio, esperado", [
    (f"Consta penhora nos autos nº {OUTRO}.", "alta"),
    (f"Ônus: Av.6 - PENHORA em favor de Cooperativa Exemplar, processo nº {OUTRO}.", "alta"),
    (f"Existe penhora averbada na matrícula, oriunda do processo {OUTRO}.", "alta"),
    (f"Av.6 - ARRESTO, processo nº {OUTRO}.", "alta"),
    ("Penhoras averbadas em favor de Cooperativa Exemplar e Banco Exemplo S.A.", "baixa+"),
    # o número que está na linha do gravame não é o processo do anúncio
    (f"ÔNUS:\nAv.6 | 11/02/2024 | Penhora | {OUTRO} | Cooperativa Exemplar", "alta"),
])
def test_texto_do_anuncio_nao_cala_o_gravame_de_outro(anuncio, esperado):
    confere(do_anuncio(anuncio), esperado)


@pytest.mark.parametrize("laudo, esperado", [
    (f"Av.6 - PENHORA, processo nº {OUTRO}, em favor de Cooperativa Exemplar.\n", "alta"),
    (f"Consta penhora nos autos nº {OUTRO}.\n", "alta"),
    ("Na matrícula consta penhora trabalhista.\n", "alta"),
    ("Na matrícula consta penhora em favor de Cooperativa Exemplar.\n", "baixa"),
])
def test_laudo_tambem_diz_de_quem_e_a_penhora(laudo, esperado):
    confere(rodar(imovel(processo=PROCESSO), docs=[documento("edital", EDITAL_LIMPO), documento("laudo", LAUDO + laudo)]), esperado)


def test_certidao_entregue_como_outro_documento_e_lida_com_o_processo_do_edital():
    certidao = documento("outro", MATRICULA_LIMPA + f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\n")
    confere(rodar(imovel(processo=PROCESSO), docs=[documento("edital", EDITAL_LIMPO), certidao]), "alta")


def test_edital_sem_numero_usa_o_processo_do_anuncio():
    edital = EDITAL_LIMPO.replace(f"Processo nº {PROCESSO}. ", "") + f"Consta penhora oriunda do processo nº {OUTRO}.\n"
    confere(rodar(imovel(processo=PROCESSO), docs=[documento("edital", edital)]), "alta")


def test_documento_de_outra_execucao_nao_faz_da_penhora_dela_a_do_leilao():
    matricula = documento("matricula", MATRICULA_LIMPA + f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\n")
    do_leilao = documento("edital", EDITAL_LIMPO)
    de_outra = documento("edital", EDITAL_LIMPO.replace(PROCESSO, OUTRO).replace("Banco Exemplo S.A.", "Cooperativa Exemplar"))
    laudo_de_outra = documento("laudo", LAUDO.replace(PROCESSO, OUTRO))
    for docs in ([do_leilao, de_outra, matricula], [de_outra, do_leilao, matricula], [do_leilao, matricula, laudo_de_outra]):
        confere(rodar(imovel(processo=PROCESSO), docs=docs), "baixa+")


def test_exequente_lido_do_proprio_gravame_nao_o_torna_do_exequente():
    # sem o exequente no cabeçalho, "ação movida por X" é o credor do gravame, e não o exequente do leilão
    edital = EDITAL_LIMPO.replace("Exequente: Banco Exemplo S.A.. ", "")
    assert "Exequente" not in edital
    resultado = rodar(imovel(processo=PROCESSO), docs=[documento(
        "edital", edital + "Consta da matrícula a existência da ação movida por Cooperativa Exemplar.\n")])
    confere(resultado, "baixa+")
    assert resultado["fatos"]["onus"] == ["Averbação de ação"]


@pytest.mark.parametrize("exequente, matricula", [
    # o sobrenome em comum não faz de duas pessoas a mesma
    ("João da Silva Inventado", "Av.5 - PENHORA em favor de Maria da Silva Fictícia."),
    ("João da Silva Inventado e Maria da Silva Fictícia", "Av.5 - PENHORA em favor de Pedro da Silva Inventado."),
    ("Comércio e Indústria Exemplar Ltda.", "Av.5 - PENHORA em favor de Indústria Exemplar Ltda."),
])
def test_nome_parecido_com_o_do_exequente_fica_a_confirmar(exequente, matricula):
    confere(com_cabecalho(NATUREZA, matricula, exequente=exequente), "baixa")


# --------------------------------------------------------------------------- #
# Segunda frente: sem outro credor, não pode haver alerta
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("matricula", [
    f"Av.5 - PENHORA, processo nº {PROCESSO}, exequente Banco Exemplo S.A.\n"
    f"CERTIFICO E DOU FÉ. Pedido de certidão referente ao processo nº {PROCESSO}.",
    "Av.5 - PENHORA expedida pela 1ª Vara Cível de Atibaia.",
    f"Av.5 - PENHORA, processo nº {PROCESSO}, exequente Banco Exemplo S.A. (atual denominação de Banco Exemplo Brasil S.A.).",
    # o exequente nomeado fora das fórmulas
    f"Av.5 - PENHORA. Nos autos nº {OUTRO}, que Banco Exemplo S.A. move contra Fulano Ficticio Pereira, foi penhorado o imóvel.",
    f"Av.5 - PENHORA. Nos autos nº {OUTRO}, tendo como partes BANCO EXEMPLO S.A. (exequente) e Fulano Ficticio Pereira "
    "(executado).",
    f"Av.5 - PENHORA. Processo nº {OUTRO}, 1ª Vara Cível de Atibaia. Banco Exemplo S.A. x Fulano Ficticio Pereira.",
    f"Av.5 - PENHORA. Processo nº {OUTRO}, ação movida contra Fulano Ficticio Pereira por Banco Exemplo S.A.",
    # as custas no meio do ato não escondem o exequente dito depois delas
    f"Av.5 - PENHORA. Processo nº {OUTRO}. Emolumentos recolhidos em favor do Estado. Exequente: Banco Exemplo S.A.",
    "Av.5 - PENHORA. Emolumentos recolhidos em favor do Estado. Exequente: Banco Exemplo S.A.",
    # quem aparece no ato sem ser o credor
    "Av.5 - PENHORA. Requerente: Oficial de Justiça da Comarca. Exequente: Banco Exemplo S.A.",
    "Av.5 - PENHORA em favor do Sr. Beltrano Ficticio, como depositário fiel; exequente Banco Exemplo S.A.",
    f"Av.5 - PENHORA. Extraída dos autos nº {OUTRO} (carta precatória), deprecante o juízo da 1ª Vara Cível de Atibaia.",
    # a fórmula que não dá nome a ninguém
    "Av.5 - PENHORA em favor do exequente acima qualificado.",
    "Av.5 - PENHORA em favor do credor já qualificado na Av.3.",
    "Av.5 - PENHORA. Exequente: já qualificado na Av.3.",
    "Av.5 - PENHORA requerida por seu advogado.",
    "Av.5 - PENHORA. Por determinação do juízo, a requerimento do oficial da 1ª Vara Cível de Atibaia, fica penhorado o imóvel.",
    "Av.5 - PENHORA. Exequente: CNPJ 11.111.111/0001-11, Banco Exemplo S.A.",
    # a averbação da execução do próprio exequente
    "Av.4 - AVERBAÇÃO DE EXECUÇÃO. Fica averbada a distribuição da execução movida por Banco Exemplo S.A. contra Fulano "
    "Ficticio Pereira.\nAv.5 - PENHORA. Exequente: Banco Exemplo S.A.",
    f"Av.4 - AVERBAÇÃO DE EXECUÇÃO (art. 828 do CPC). Distribuição da execução nº {OUTRO}, movida por Banco Exemplo S.A.\n"
    f"Av.5 - PENHORA, processo nº {PROCESSO}. Exequente: Banco Exemplo S.A.",
])
def test_matricula_sem_outro_credor_nao_acusa(matricula):
    confere(da_matricula(matricula), None)


@pytest.mark.parametrize("matricula", [
    # a segunda averbação do próprio exequente: reforço, outro número, carta precatória, arresto
    f"Av.5 - PENHORA, processo nº {PROCESSO}, exequente Banco Exemplo S.A. Imóvel cadastrado no INCRA. Selo digital.\n"
    "Av.6 - PENHORA. Ampliação da penhora da Av.5 para 100% do imóvel, exequente Banco Exemplo S.A.",
    f"Av.5 - PENHORA, processo nº {PROCESSO}, exequente Banco Exemplo S.A.\n"
    f"Av.6 - PENHORA, processo nº {OUTRO}, exequente Banco Exemplo S.A.",
    f"Av.5 - PENHORA, processo nº {PROCESSO}, exequente Banco Exemplo S.A.\n"
    f"Av.6 - PENHORA. Extraída da carta precatória nº {OUTRO}, exequente Banco Exemplo S.A.",
    f"Av.4 - ARRESTO. Exequente: Banco Exemplo S.A.\nAv.5 - PENHORA, processo nº {PROCESSO}. Exequente: Banco Exemplo S.A.",
])
def test_segunda_averbacao_do_proprio_exequente_nao_e_afirmada_como_de_outro(matricula):
    confere(da_matricula(matricula), "baixa-")


@pytest.mark.parametrize("troca, matricula", [
    # o edital liga o outro número ao processo do leilão: principal, origem da carta, numeração antiga, apensos
    (f"{NATUREZA} Processo principal nº {OUTRO}.", f"Av.5 - PENHORA. Extraída dos autos nº {OUTRO}, da 1ª Vara Cível de Atibaia."),
    (f"Carta precatória extraída do processo nº {OUTRO} da 2ª Vara Cível de Campinas.",
     f"Av.5 - PENHORA. Extraída dos autos nº {OUTRO}, da 2ª Vara Cível de Campinas."),
    (f"Cumprimento de sentença (numeração antiga {OUTRO}).", f"Av.5 - PENHORA. Processo nº {OUTRO}."),
    (f"{NATUREZA} Apensos: {OUTRO} e {TERCEIRO}.", f"Av.5 - PENHORA. Processo nº {OUTRO}."),
])
def test_numero_que_o_edital_liga_ao_processo_nao_e_de_outro(troca, matricula):
    confere(com_cabecalho(troca, matricula), "baixa-")


@pytest.mark.parametrize("exequente, matricula, esperado", [
    # o mesmo credor escrito de outro jeito: a sigla, o órgão que o representa, a abreviatura
    ("União Federal", f"Av.5 - PENHORA. Execução fiscal nº {FEDERAL}, exequente: Fazenda Nacional.", None),
    ("Caixa Econômica Federal", f"Av.5 - PENHORA. Execução nº {FEDERAL}, exequente: CEF.", None),
    ("Fazenda Nacional", "Av.5 - PENHORA em favor da União.", None),
    ("Caixa Econômica Federal", "Av.5 - PENHORA em favor da CEF.", None),
    ("FIDC Exemplar Não Padronizados",
     "Av.5 - PENHORA. Exequente: Fundo de Investimento em Direitos Creditórios Exemplar Não Padronizados.", None),
    ("Condomínio Residencial Exemplar", "Av.5 - PENHORA em favor do Cond. Res. Exemplar.", None),
    ("Cooperativa de Crédito de Livre Admissão Exemplar - SICEX", "Av.5 - PENHORA em favor de SICEX - Cooperativa Exemplar.", "baixa-"),
    ("Banco Exemplo S.A., sucessor do Banco Antigo S.A.", "Av.5 - PENHORA em favor do Banco Antigo S.A.", "baixa-"),
    # mais de um exequente, e o espólio no lugar da parte
    ("João da Silva Inventado e Maria da Silva Fictícia", "Av.5 - PENHORA em favor de Maria da Silva Fictícia.", None),
    ("Banco Exemplo S.A. e Cooperativa Exemplar", "Av.5 - PENHORA. Exequente: Cooperativa Exemplar.", None),
    ("Fulano Inventado de Souza e sua mulher Beltrana Inventada de Souza", "Av.5 - PENHORA em favor de Beltrana Inventada de Souza.", None),
    ("Espólio de João da Silva Inventado", "Av.5 - PENHORA. Exequente: João da Silva Inventado.", None),
    ("João da Silva Inventado", "Av.5 - PENHORA em favor do Espólio de João da Silva Inventado.", None),
])
def test_mesmo_credor_escrito_de_outro_jeito(exequente, matricula, esperado):
    confere(com_cabecalho(NATUREZA, matricula, exequente=exequente), esperado)


@pytest.mark.parametrize("edital", [
    f"Ônus: Av.5 - PENHORA exequenda, processo nº {PROCESSO}.",
    "Ônus: Av.5 (penhora exequenda).",
    "Ônus: AV.6 - PENHORA em favor do Banco Exemplo S/A.",
    "Ônus: AV.2 - PENHORA em favor do Bco. Exemplo S.A.",
    # o número que o próprio edital liga ao processo do leilão
    f"O imóvel foi penhorado nos autos nº {OUTRO} (processo principal), dando origem ao presente cumprimento de sentença.",
    f"Penhora do imóvel às fls. 120 dos autos principais nº {OUTRO}.",
    f"Processo de origem nº {OUTRO}. Consta na Av.5 penhora do imóvel, processo nº {OUTRO}.",
    f"Imóvel penhorado às fls. 50 (autos físicos nº {OUTRO}, digitalizados sob o número acima).",
    # o ramo dito perto, mas sobre outra coisa
    "Imóvel penhorado, situado na Rua Ficticia, em frente ao Fórum e à 1ª Vara do Trabalho de Atibaia.",
    "O imóvel penhorado localiza-se no município, próximo à antiga sede da Justiça do Trabalho.",
    "O imóvel penhorado está situado na estrada da Fazenda do Estado, próximo à Vara do Trabalho.",
    "Av.5 - PENHORA, respeitada a preferência dos créditos trabalhistas.",
    "Registre-se que a penhora não afasta a preferência dos créditos de execução fiscal.",
    # "em outro processo" dito de outros bens ou de outro ato
    "Também foram penhorados os veículos do executado em outro processo.",
    "Foram também penhorados os veículos de placa ABC1D23 em outra execução do mesmo credor.",
    "Foram penhorados, em outro processo, os semoventes do executado.",
    "Penhorado o imóvel, o executado opôs embargos, rejeitados, e interpôs recurso em outro processo.",
    # a fórmula que não dá nome a ninguém
    "Ônus: Av.5 - PENHORA em favor do autor desta ação.",
    "Ônus: Av.5 - PENHORA em favor da parte credora.",
    "Ônus: Av.5 - PENHORA em favor da própria credora.",
    "Consta penhora a requerimento do banco exequente.",
    "Imóvel penhorado em favor da instituição financeira exequente.",
    "O imóvel foi penhorado a requerimento da credora.",
    "Consta penhora em favor do Condomínio Exemplar, ora exequente.",
    # o plural que o texto dá ao próprio processo, a descrição genérica e a cláusula de limpeza
    "Há duas penhoras averbadas, ambas do mesmo processo, objeto deste leilão.",
    "Consta na matrícula duas penhoras em favor do Banco Exemplo S.A., uma delas em reforço.",
    "O arrematante do imóvel com penhoras averbadas deve requerer ao juízo o cancelamento.",
    "Constam penhoras sobre as duas fazendas.",
    "As penhoras em outros processos serão canceladas por ofício do juízo.",
    "O arrematante não responde por penhoras em outros processos, que serão baixadas pelo juízo.",
    # "ainda", "também" e "nova" na narrativa da própria penhora
    "Determinou-se, ainda, a penhora do imóvel, da qual o executado foi intimado.",
    "O juízo deferiu também a penhora do imóvel da matrícula nº 12.345.",
    "Deferida nova penhora do imóvel, cancelada a anterior.",
    "O valor da segunda penhora do imóvel foi fixado nos autos em razão da nova avaliação.",
    # o gravame que o rol dá ao próprio processo
    "Ônus: Av.11 Distribuição de Ação: Estes autos.",
    "Ônus: Av.11 - Distribuição de ação: estes autos. Av.12 - Penhora: estes autos.",
    "Ônus: Av.5 - PENHORA do processo em epígrafe.",
    "Ônus: Av.5 - PENHORA referente aos autos supramencionados.",
    "Ônus: Av.5 - Averbação premonitória da execução acima mencionada.",
])
def test_edital_sem_outro_credor_nao_acusa(edital):
    confere(do_edital(edital), None)


def test_ha_penhoras_a_serem_canceladas_fica_no_maximo_a_confirmar():
    # "há penhoras" afirma que existe mais de uma: o "A confirmar:" é defensável, a afirmação não
    confere(do_edital("Há penhoras a serem canceladas após a expedição da carta de arrematação."), "baixa-")


def test_gravame_do_rol_dito_destes_autos_leva_a_marca():
    resultado = do_edital("Ônus: Av.11 Distribuição de Ação: Estes autos.")
    assert resultado["fatos"]["onus"] == ["Averbação de ação (Av.11, a deste processo)"]


@pytest.mark.parametrize("anuncio", [
    f"Consta penhora nos autos nº {PROCESSO}.",
    "Imóvel com penhoras e dívidas quitadas pelo leilão.",
])
def test_texto_do_anuncio_sem_outro_credor_nao_acusa(anuncio):
    confere(do_anuncio(anuncio), None)


def test_anuncio_sem_processo_conhecido_nao_afirma_outro_processo():
    confere(rodar(imovel(sinais=[], descricao=SITIO + f"Consta penhora nos autos nº {OUTRO}."), docs=[]), None)


def test_mesmo_credor_dito_de_outro_jeito_no_edital():
    resultado = com_cabecalho("Execução de título extrajudicial.", None, extra="Consta penhora em favor da Fazenda Nacional.",
                              exequente="União Federal")
    confere(resultado, None)


@pytest.mark.parametrize("vara, exequente, natureza, frase", [
    ("1ª Vara das Execuções Fiscais da Comarca de Atibaia", "Conselho Regional Exemplar", "",
     "Consta penhora em execução fiscal sobre o imóvel."),
    ("Serviço de Anexo Fiscal da Comarca de Atibaia", "Autarquia Exemplar de Água e Esgoto", "",
     "Imóvel penhorado em execução fiscal."),
    ("Vara Única da Comarca de Atibaia", "Banco Exemplo S.A.", f"Carta precatória extraída da reclamação trabalhista nº {TRABALHISTA}.",
     "Consta penhora trabalhista sobre o imóvel."),
])
def test_no_leilao_fiscal_ou_trabalhista_o_ramo_nao_e_de_outro(vara, exequente, natureza, frase):
    edital = EDITAL_LIMPO.replace("1ª Vara Cível da Comarca de Atibaia", vara).replace("Banco Exemplo S.A.", exequente)
    edital = edital.replace(NATUREZA, natureza) if natureza else edital.replace(" " + NATUREZA, "")
    confere(rodar(imovel(), docs=[documento("edital", edital + frase + "\n"), documento("matricula", MATRICULA_LIMPA)]), None)


@pytest.mark.parametrize("processo", [123, ["a"]])
def test_numero_de_processo_estranho_no_anuncio_nao_quebra(processo):
    outros_credores(rodar(imovel(processo=processo)))


# --------------------------------------------------------------------------- #
# O tempo continua proporcional ao tamanho do texto
# --------------------------------------------------------------------------- #

def _rol_de_bens(n):
    itens = ", ".join(f"item {i} veículo de placa ABC{i} penhorado em {1 + i % 28}/03/2025 avaliado em R$ 10.000" for i in range(n))
    return "RELAÇÃO DE BENS: " + itens + "."


def _penhorado_pelo_juizo(n):
    return "O imóvel foi " + ", ".join(["penhorado pelo juízo desta comarca"] * n) + "."


def _penhorado_nos_autos(n):
    return "O imóvel foi " + " e ".join(
        f"penhorado nos autos nº {cnj(sequencial=str(1000000 + i), ano='2020', origem='0100')} de outro juízo" for i in range(n)) + "."


@pytest.mark.parametrize("texto", [_rol_de_bens, _penhorado_pelo_juizo, _penhorado_nos_autos])
def test_continua_proporcional_o_tempo_de_muitas_mencoes(texto):
    def segundos(n):
        medidas = []
        for _ in range(2):
            inicio = time.perf_counter()
            do_edital(texto(n))
            medidas.append(time.perf_counter() - inicio)
        return min(medidas)

    assert segundos(1200) < 8 * max(segundos(300), 0.05)  # proporcional daria 4 vezes
