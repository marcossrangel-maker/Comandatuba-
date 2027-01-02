"""De quem é cada gravame, terceira passada: as famílias achadas pela verificação independente da segunda.

Primeiro o que escondia o gravame de outro credor, depois o que dava alerta sem haver outro credor, o tempo de
leitura e o trecho que o coletor mostra. Ao lado de cada caso corrigido vão vizinhos que já funcionavam. Documentos
sintéticos, com nomes fictícios e números de processo válidos.

O esperado segue ``ACEITA``: "alta" (afirma), "baixa" (sai como "A confirmar:") ou nenhum. "baixa+" aceita "baixa" ou
"alta" (o que importa é não calar); "baixa-" aceita nenhum ou "baixa" (o que importa é não afirmar).
"""
import time

import pytest

from garimpo.enriquecer import detectar_sinais, trechos_dos_sinais
from test_dd_motor import EDITAL_LIMPO, PROCESSO, documento, imovel, rodar
from test_dd_residuais_gravames import OUTRO
from test_dd_residuais_gravames_2 import LAUDO, NATUREZA, SITIO, com_cabecalho, confere, da_matricula, do_anuncio, do_edital


def do_laudo(texto):
    return rodar(imovel(processo=PROCESSO), docs=[documento("edital", EDITAL_LIMPO), documento("laudo", LAUDO + texto + "\n")])


ONDE = {"matricula": da_matricula, "edital": do_edital, "anuncio": do_anuncio, "laudo": do_laudo}
DE_OUTRO = f"PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar"
DO_EXEQUENTE = f"PENHORA, processo nº {PROCESSO}, exequente Banco Exemplo S.A."


def onus(resultado):
    return resultado["fatos"].get("onus") or []


# --------------------------------------------------------------------------- #
# O que escondia o gravame de outro credor
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("matricula, esperado", [
    # a certidão do juízo é o título do ato
    (f"Av.5 - PENHORA. Conforme certidão expedida em 10/03/2024 pela 3ª Vara Cível de Campinas, processo nº {OUTRO}, exequente "
     "Cooperativa Exemplar, foi penhorado o imóvel.", "alta"),
    (f"Av.5/12.345 - PENHORA - Nos termos da certidão extraída dos autos nº {OUTRO}, EXEQUENTE: COOPERATIVA EXEMPLAR; EXECUTADO: "
     "FULANO FICTICIO PEREIRA.", "alta"),
    ("Av.5 - PENHORA. Conforme certidão expedida pela 2ª Vara do Trabalho de Jundiaí, foi penhorado o imóvel.", "alta"),
    (f"Av.5/12.345 - TÍTULO: PENHORA. FORMA DO TÍTULO: Certidão expedida em 10/03/2024. JUÍZO: 3ª Vara Cível de Campinas. PROCESSO: "
     f"{OUTRO}. CREDOR: Cooperativa Exemplar.", "alta"),
    (f"Av.5 - PENHORA, processo nº {PROCESSO}.\nAv.6 - PENHORA. Conforme certidão expedida em 10/03/2024, exequente Banco Exemplo "
     f"S.A., processo nº {PROCESSO}.", None),
    (f"Av.5 - CASAMENTO, conforme certidão expedida pelo Registro Civil.\nAv.6 - {DE_OUTRO}.", "alta"),
    # o fecho da certidão do cartório continua fora do ato
    ("Av.5 - PENHORA em favor de Banco Exemplo S.A.\nCertidão expedida em 10/03/2024 a pedido de Cooperativa Exemplar.", None),
    (f"Av.5 - {DE_OUTRO}.\nCERTIFICO que a presente certidão foi expedida para instruir o processo nº {PROCESSO}.", "alta"),
    (f"Av.5 - PENHORA, processo nº {PROCESSO}. O referido é verdade e dou fé. Pedido nº {OUTRO}, de Cooperativa Exemplar.", None),
])
def test_certidao_do_juizo_nao_e_fecho(matricula, esperado):
    confere(da_matricula(matricula), esperado)


@pytest.mark.parametrize("onde, texto, esperado", [
    ("matricula", "R.3 - CÉDULA RURAL PIGNORATÍCIA E HIPOTECÁRIA nº 40/00123-4. Emitente: Fulano Ficticio Pereira. Credor: Banco "
     "Outro S.A. Valor: R$ 200.000,00.", "alta"),
    ("matricula", "R.3 - CÉDULA DE PRODUTO RURAL com garantia hipotecária em favor de Banco Outro S.A.", "alta"),
    ("matricula", "R.3 - CÉDULA RURAL PIGNORATÍCIA em favor de Banco Outro S.A.", None),
    ("edital", "Ônus: R.4 - Cédula Rural Hipotecária, credor Banco Outro S.A.", "alta"),
    ("edital", "Sobre o imóvel recai ônus hipotecário em favor do Banco Outro S.A.", "alta"),
    ("edital", "O imóvel é dado em garantia hipotecária ao Banco Outro S.A.", "alta"),
    ("edital", "Ônus: R.3 - Cédula Rural Pignoratícia em favor do Banco Outro S.A.", None),
    ("edital", "Ônus: R.3 - Cédula Rural Pignoratícia e Hipotecária em favor do Banco Exemplo S.A.", None),
    ("laudo", "Na matrícula consta cédula rural pignoratícia e hipotecária, R.3, em favor do Banco Outro S.A.", "alta"),
    ("anuncio", "Ônus: R.3 - Cédula Rural Pignoratícia e Hipotecária em favor do Banco Outro S.A.", "alta"),
    # a garantia do próprio lance e o crédito oferecido ao comprador não são gravame
    ("edital", "Leilão aceita financiamento com garantia hipotecária.", None),
    ("edital", "O pagamento poderá ser parcelado, com garantia hipotecária sobre o imóvel.", None),
    ("edital", "O arrematante poderá usar crédito hipotecário do Banco Outro S.A.", None),
    ("edital", "Execução hipotecária movida por Banco Exemplo S.A. contra Fulano.", None),
])
def test_hipoteca_dita_pelo_adjetivo(onde, texto, esperado):
    resultado = ONDE[onde](texto)
    confere(resultado, esperado)
    if onde == "anuncio":
        return  # a lista de ônus sai dos documentos
    assert any(o.startswith("Hipoteca") for o in onus(resultado)) == (esperado == "alta" or "Hipotecária em favor do Banco Exemplo" in texto)


HIPOTECA_E_PENHORA = f"R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.5 - {DE_OUTRO}.\n"


@pytest.mark.parametrize("matricula", [
    HIPOTECA_E_PENHORA + "Av.6 - CANCELAMENTO. Fica cancelada a hipoteca do R.3. Permanece a penhora averbada na Av.5.",
    HIPOTECA_E_PENHORA + "Av.6 - CANCELAMENTO DE HIPOTECA. Cancelado o R.3, com anuência da credora da Av.5.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - INDEFERIDO o pedido de cancelamento da penhora da Av.5.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - CANCELAMENTO DA INDISPONIBILIDADE referida na Av.4. A penhora da Av.5 permanece em vigor.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - CANCELAMENTO DE HIPOTECA. Cancelada a hipoteca registrada sob nº 2, mantida a penhora averbada sob nº 5.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - Pedido de desconstituição da penhora da Av.5.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - DECLARADA SEM EFEITO a venda do R.4, permanecendo a penhora da Av.5.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - CANCELAMENTO da penhora da Av.3.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - CANCELAMENTO DE PENHORA. Processo nº {PROCESSO}, exequente Banco Exemplo S.A.",
    f"Av.5 - {DE_OUTRO}.\nAv.6 - CANCELAMENTO da Av.5.\nAv.7 - Fica sem efeito o cancelamento da Av.6, restabelecida a penhora da Av.5.",
    "R.3 - HIPOTECA em favor de Banco Outro S.A.\nAv.4 - CANCELAMENTO PARCIAL da hipoteca do R.3.",
])
def test_cancelamento_so_tira_o_ato_que_alcanca(matricula):
    confere(da_matricula(matricula), "alta")


@pytest.mark.parametrize("edital, esperado", [
    (f"Penhoras: Av.05 - Proc. {PROCESSO}; Av.06 - Proc. {OUTRO}", "alta"),
    (f"Penhoras averbadas: Av.5, autos nº {PROCESSO}, exequente Banco Exemplo S.A.; Av.6, autos nº {OUTRO}, exequente Cooperativa "
     "Exemplar.", "alta"),
    ("Penhoras: Av.05 - destes autos; Av.06 - 2ª Vara do Trabalho de Jundiaí.", "alta"),
    ("PENHORAS: a) Banco Exemplo S.A. (Av.5); b) Cooperativa Exemplar (Av.6).", "baixa+"),
    (f"Penhoras:\nAv.05 - Proc. {OUTRO} - Cooperativa Exemplar", "alta"),
    (f"PENHORAS\nAv.5 - processo {PROCESSO}\nAv.6 - processo {OUTRO}\nAv.7 - construção de casa", "alta"),
    (f"Penhoras:\n1. Processo {PROCESSO}\n2. Processo {OUTRO}", "alta"),
    (f"Penhora averbada na Av.5 por este processo e na Av.6 pelo processo nº {OUTRO}.", "alta"),
    ("HIPOTECAS\nR.3 - Banco Exemplo S.A.\nR.4 - Banco Outro S.A.", "alta"),
    ("Penhoras: Av.5 cancelada; Av.6 vigente, em favor de Cooperativa Exemplar.", "baixa+"),
    (f"Penhoras: Av.5 - processo {PROCESSO}; Av.6 - processo {OUTRO}, cancelada pela Av.9.", None),
    # o que se diz do último ato vale para os que só foram citados antes dele
    ("Hipotecas: R.3, R.4 e R.5 em favor do Banco Exemplo S.A.", None),
    ("Hipotecas: R.3, R.4 e R.5 em favor do Banco Outro S.A.", "alta"),
    ("Penhoras: Av.5 em favor do Banco Exemplo S.A.; Av.6 e Av.7 em favor de Cooperativa Exemplar.", "baixa+"),
    (f"Penhoras: Av.5, Av.6 (processo {OUTRO}).", "alta"),
    # o rótulo do processo, os campos da ficha e as cláusulas numeradas não são itens do rol
    ("Ônus: Av.5 - PENHORA destes autos; Av.6 - construção; Av.7 - casamento do proprietário.", None),
    (f"Ônus: Penhora: Av.5 destes autos; Avaliação: R$ 100.000,00; Processo: {PROCESSO}; Juízo: 1ª Vara Cível.", None),
    (f"PENHORA\nProcesso nº {PROCESSO}\nExequente: Banco Exemplo S.A.\nExecutado: Fulano Ficticio Pereira", None),
    ("Da penhora: 1) O imóvel foi penhorado em favor do exequente; 2) o credor deverá ser intimado.", None),
    ("Penhora: 1) sítio de 12 hectares; 2) benfeitorias.", None),
    ("Penhora: Av.5, destes autos, retificada na Av.6.", None),
])
def test_rol_com_um_rotulo_so(edital, esperado):
    confere(do_edital(edital), esperado)


@pytest.mark.parametrize("matricula, esperado", [
    (f"Av.5 - PENHORA. Selo digital 1234. Processo nº {OUTRO}.", "alta"),
    (f"Av.5 - PENHORA. Emolumentos: isento (justiça gratuita). Processo nº {OUTRO}, 2ª Vara do Trabalho de Jundiaí.", "alta"),
    ("Av.5 - PENHORA. Prenotação nº 12.345 de 10/01/2024. Emolumentos: R$ 100,00. Conforme ofício da 2ª Vara do Trabalho de "
     "Jundiaí.", "alta"),
    ("Av.5 - PENHORA. Emolumentos: R$ 100,00. Execução movida por Cooperativa Exemplar.", "baixa+"),
    (f"Av.5/12.345 - Selo digital 123456ABC. PENHORA. Autos nº {OUTRO}.", "alta"),
    # as custas e o pedido da certidão não dão credor
    (f"Av.5 - PENHORA, processo nº {PROCESSO}. Emolumentos R$ 10,00 em favor do Estado. CERTIFICO que a presente, pedido nº {OUTRO}, "
     "requerida por Cooperativa Exemplar.", None),
    ("Av.5 - PENHORA em favor de Banco Exemplo S.A. Custas recolhidas em favor do Estado. Emolumentos: 10. Protocolo 1234.", None),
])
def test_custas_no_meio_do_ato_nao_escondem_o_processo(matricula, esperado):
    confere(da_matricula(matricula), esperado)


@pytest.mark.parametrize("onde, texto, esperado", [
    ("edital", "O imóvel possui penhora anterior à deste processo.", "baixa+"),
    ("edital", "Av.4 - PENHORA, diversa da destes autos.", "baixa+"),
    ("edital", "Há penhora averbada além da destes autos.", "baixa+"),
    ("edital", "Existe penhora de terceiro credor sobre o imóvel, além da destes autos.", "baixa+"),
    ("edital", "Além da penhora destes autos, consta a da Av.6.", "baixa+"),
    ("edital", "Penhora com preferência sobre a destes autos, em favor da Fazenda Nacional.", "baixa+"),
    ("laudo", "Consta penhora posterior à destes autos.", "baixa+"),
    # a comparação com outro fato, e a que nega o outro gravame
    ("edital", "Não consta outra penhora além da destes autos.", None),
    ("edital", "Inexiste penhora anterior à destes autos.", None),
    ("edital", "A hipoteca do R.3 em favor do exequente é anterior à penhora destes autos.", None),
    ("edital", "Após a penhora nestes autos, foi designado leilão.", None),
    ("edital", "A avaliação é posterior à penhora realizada nestes autos.", None),
])
def test_destes_autos_como_termo_de_comparacao(onde, texto, esperado):
    confere(ONDE[onde](texto), esperado)


@pytest.mark.parametrize("edital, esperado", [
    ("Credor hipotecário: Banco Outro S.A., hipoteca registrada no R.3.", "alta"),
    ("Ônus: R.3 - credor hipotecário Banco Outro S.A.", "alta"),
    ("Ônus: R.4 - Cédula de Crédito Bancário garantida por hipoteca, credor Cooperativa Exemplar.", "alta"),
    (f"Credores com penhora averbada: Cooperativa Exemplar (processo nº {OUTRO}).", "baixa+"),
    ("Terceiro interessado: Cooperativa Exemplar (credora com penhora averbada na Av.6).", "baixa+"),
    ("Fica intimado o credor hipotecário Banco Outro S.A.", "baixa+"),
    # a praxe da intimação, sem nome
    ("Fica intimado o credor hipotecário, se houver.", None),
    ("Ficam intimados os credores hipotecários e fiduciários eventualmente existentes.", None),
    ("Serão intimados o cônjuge, os credores com penhora averbada e o credor hipotecário.", None),
    ("Credor hipotecário: não há.", None),
    ("Credor hipotecário: Banco Exemplo S.A.", None),
])
def test_credor_nomeado_nao_e_praxe(edital, esperado):
    confere(do_edital(edital), esperado)


@pytest.mark.parametrize("matricula, esperado", [
    (f"Av.5 - PREMONITÓRIA. Execução nº {OUTRO}, exequente Cooperativa Exemplar.", "alta"),
    (f"Av.5 - CERTIDÃO PREMONITÓRIA. Processo nº {OUTRO}, exequente Cooperativa Exemplar.", "alta"),
    (f"Av.5 - EXECUÇÃO DE TÍTULO EXTRAJUDICIAL nº {OUTRO}, da 3ª Vara Cível de Campinas, movida por Cooperativa Exemplar contra o "
     "proprietário.", "alta"),
    (f"Av.5 - AÇÃO REIPERSECUTÓRIA. Processo nº {OUTRO}, autora Maria da Silva Fictícia.", "baixa+"),
    (f"Av.5 - PREMONITÓRIA. Exequente Banco Exemplo S.A., processo nº {PROCESSO}.", None),
    # a execução que só explica o ato
    ("R.5 - VENDA E COMPRA. Execução da obra por conta do comprador.", None),
    ("Av.5 - CONSTRUÇÃO. Averba-se a construção de casa, com execução de muro.", None),
    (f"R.3 - ARREMATAÇÃO. Extraída da execução nº {OUTRO} movida por Cooperativa Exemplar.", None),
    ("Av.4 - ACORDO em ação de execução. Averba-se retificação do nome.", None),
])
def test_acao_averbada_com_outro_titulo(matricula, esperado):
    resultado = da_matricula(matricula)
    confere(resultado, esperado)
    assert any("ção de ação" in o for o in onus(resultado)) == (esperado is not None or "PREMONITÓRIA" in matricula)


@pytest.mark.parametrize("exequente, credor, processo, esperado", [
    ("Condomínio Exemplar Bloco A", "Condomínio Exemplar Bloco B", OUTRO, "alta"),
    ("Condomínio Exemplar Bloco A", "Condomínio Exemplar Bloco B", "", "baixa+"),
    ("Condomínio Exemplar Torre 1", "Condomínio Exemplar Torre 2", "", "baixa+"),
    ("Condomínio Exemplar Quadra 5", "Condomínio Exemplar Quadra 7", OUTRO, "alta"),
    ("Associação Exemplar Fase 1", "Associação Exemplar Fase 2", "", "baixa+"),
    ("Condomínio Exemplar I", "Condomínio Exemplar V", OUTRO, "alta"),
    ("Condomínio Exemplar Bloco A", "Condomínio Exemplar, Bloco A", "", None),
    ("Condomínio Exemplar Torre 1", "Condomínio Exemplar Torre 01", OUTRO, None),
    ("Condomínio Exemplar Torre 1", "Condomínio Exemplar Torre 1", "", None),
])
def test_letra_ou_numero_distingue_o_credor(exequente, credor, processo, esperado):
    numero = f", processo nº {processo}" if processo else ""
    confere(com_cabecalho(NATUREZA, f"Av.5 - PENHORA em favor de {credor}{numero}.", exequente=exequente), esperado)


@pytest.mark.parametrize("edital, esperado", [
    (f"O imóvel foi arrestado nos autos nº {OUTRO}.", "baixa+"),
    (f"O gado do executado foi arrestado nos autos nº {OUTRO}.", None),
    (f"Foram arrestados veículos nos autos nº {OUTRO}.", None),
])
def test_imovel_arrestado_em_outro_processo(edital, esperado):
    confere(do_edital(edital), esperado)


# --------------------------------------------------------------------------- #
# O alerta sem outro credor
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("onde, texto", [
    ("laudo", "Quesito 5: Existe hipoteca sobre o imóvel? Resposta: Não."),
    ("edital", "Existem outras penhoras? Não."),
    ("edital", "Outras penhoras: não há."),
    ("edital", "Outras penhoras: nada consta."),
    ("edital", "Hipoteca: não."),
    ("edital", "Indisponibilidade: não."),
    ("edital", "Hipoteca, penhora ou arresto: não."),
    ("anuncio", "Hipoteca: não. Usufruto: não. Indisponibilidade: não."),
    ("anuncio", "Há hipoteca sobre o imóvel? Não."),
])
def test_resposta_negativa_nao_afirma_gravame(onde, texto):
    resultado = ONDE[onde](texto)
    confere(resultado, None)
    assert onus(resultado) == []


def test_pergunta_negada_nao_entra_nos_onus():
    assert onus(do_anuncio("Há indisponibilidade averbada? Não.")) == []


@pytest.mark.parametrize("edital, esperado", [
    ("Há hipoteca? Sim, R.3 em favor de Banco Outro S.A.", "alta"),
    ("Há hipoteca sobre o imóvel? Consta hipoteca no R.3 em favor de Banco Outro S.A.", "alta"),
    ("Há hipoteca sobre o imóvel? Não foi possível verificar.", "baixa"),
    ("Hipoteca: não quitada, R.3, em favor de Banco Outro S.A.", "alta"),
    ("Hipoteca: não baixada.", "alta"),
    ("Penhoras: não há outras além da Av.6, em favor de Cooperativa Exemplar.", "baixa+"),
])
def test_resposta_que_nao_nega_continua_valendo(edital, esperado):
    confere(do_edital(edital), esperado)


@pytest.mark.parametrize("edital, esperado", [
    ("Hipoteca: R.3, credor Banco Exemplo S.A.", None),
    ("Ônus: R.3 hipoteca (Banco Exemplo S.A.) e Av.5 penhora destes autos.", None),
    ("Ônus: Av.3 - penhora em favor do exequente; Av.4 - premonitória do exequente.", None),
    ("As hipotecas, penhoras e arrestos extinguem-se com a arrematação.", None),
    ("Ônus: R.3 hipoteca (Banco Exemplo S.A. e Banco Outro S.A.).", "alta"),
    ("Ônus: R.3 hipoteca, ciente o exequente Banco Exemplo S.A.", "alta"),
    ("Hipoteca: R.3, credor Banco Outro S.A.", "alta"),
    ("Há hipoteca em favor do Banco Outro S.A., que se extingue com a arrematação.", "alta"),
])
def test_credor_colado_a_hipoteca(edital, esperado):
    confere(do_edital(edital), esperado)


@pytest.mark.parametrize("exequente, ato", [
    ("Banco Exemplo S.A.", "R.3 - HIPOTECA em favor de BANCO EXEMPLO SA."),
    ("Banco Exemplo S.A.", f"Av.5 - PENHORA em favor de Banco Exemplo SA, processo nº {OUTRO}."),
    ("Banco Exemplo Sociedade Anônima", "Av.5 - PENHORA em favor de BANCO EXEMPLO S/A."),
    ("Agro Exemplar Ltda.", f"Av.5 - PENHORA em favor de Agro Exemplar Limitada, processo nº {OUTRO}."),
    ("Agro Exemplar LTDA-ME", "Av.5 - PENHORA em favor de Agro Exemplar Limitada."),
    ("Banco Exemplo S.A.", "Av.5 - PENHORA em favor do Banco Exemplo S/A, agência 0001."),
])
def test_forma_societaria_nao_muda_o_credor(exequente, ato):
    resultado = com_cabecalho(NATUREZA, ato, exequente=exequente)
    confere(resultado, None)
    assert "em favor do exequente" in onus(resultado)[0]


DUAS = f"Av.5 - {DO_EXEQUENTE}\nAv.6 - {DE_OUTRO}.\n"


@pytest.mark.parametrize("onde, texto", [
    ("matricula", DUAS + f"Av.7 - CANCELAMENTO DE PENHORA, processo nº {OUTRO}."),
    ("matricula", DUAS + "Av.7/12.345 - CANCELAMENTO. Fica cancelada a AV-06/12.345."),
    ("matricula", DUAS + "Av.7 - CANCELAMENTO da penhora averbada sob nº 6."),
    ("matricula", DUAS + "Av.7 - CANCELAMENTO. Procedo ao cancelamento da averbação seis (6)."),
    ("matricula", DUAS + "Av.7 - DESCONSTITUIÇÃO DE PENHORA. Fica desconstituída a penhora da Av.6."),
    ("matricula", DUAS + "Av.7 - CANCELAMENTO das averbações nºs 5 e 6."),
    ("matricula", "R.1 - HIPOTECA em favor de Banco Exemplo S.A.\nR.2 - HIPOTECA em favor de Banco Outro S.A.\n"
     "Av.3 - CANCELAMENTO DE HIPOTECA. Credor: Banco Outro S.A."),
    ("edital", "Ônus: R.3 - HIPOTECA em favor de Banco Outro S.A.; Av.4 - cancelamento da hipoteca do R.3."),
    ("edital", "Ônus: R.3 - HIPOTECA em favor de Banco Outro S.A., cancelada conforme Av.4."),
    ("edital", f"Ônus: Av.3 - {DE_OUTRO}, cancelada pela Av.4."),
    ("edital", "R.3 - HIPOTECA em favor de Banco Outro S.A. (CANCELADA pela Av.4)."),
    ("anuncio", "Hipoteca quitada."),
    ("anuncio", "Consta hipoteca na R.5, cancelada pela Av.9."),
    ("anuncio", "A Av.9 cancelou a hipoteca registrada no R.5."),
    ("anuncio", "Hipoteca cedular em favor de Cooperativa Exemplar, já cancelada."),
    ("anuncio", "Hipoteca em favor de Banco Exemplar, quitada e baixada."),
])
def test_gravame_cancelado_sai_da_lista(onde, texto):
    confere(ONDE[onde](texto), None)


@pytest.mark.parametrize("onde, texto, esperado", [
    ("matricula", "R.1 - HIPOTECA em favor de Banco Exemplo S.A.\nR.2 - HIPOTECA em favor de Banco Outro S.A.\n"
     "Av.3 - CANCELAMENTO DE HIPOTECA. Credor: Banco Exemplo S.A.", "alta"),
    ("matricula", f"Av.5 - {DE_OUTRO}.\nAv.6 - PENHORA em favor de Banco Outro S.A.\nAv.7 - CANCELAMENTO da averbação nº 5, de 6 de maio "
     "de 2020.", "baixa+"),
    ("edital", "Ônus: R.3 - hipoteca em favor de Banco Outro S.A., que será cancelada com a arrematação.", "alta"),
    ("edital", f"Ônus: Av.1 - hipoteca cancelada, Av.2 - {DE_OUTRO}.", "alta"),
    ("edital", f"Ônus: Av.1 - penhora cancelada; Av.2 - {DE_OUTRO}.", "alta"),
    ("anuncio", "Hipoteca do R.3 não foi cancelada.", "alta"),
    ("anuncio", "Hipoteca do R.3 pendente de cancelamento.", "alta"),
    ("anuncio", "Hipoteca do R.3, com pedido de cancelamento negado.", "alta"),
    ("anuncio", "Consta penhora da Av.5 já baixada e hipoteca R.3 em favor de Banco Outro S.A.", "alta"),
    ("anuncio", "As penhoras da Av.5 e da Av.6 foram canceladas, restando a hipoteca do R.3 em favor de Banco Outro S.A.", "alta"),
    ("anuncio", "Todos os ônus foram baixados, exceto a hipoteca do R.3 em favor de Banco Outro S.A.", "alta"),
])
def test_cancelamento_futuro_negado_ou_de_outro_ato_nao_cala(onde, texto, esperado):
    confere(ONDE[onde](texto), esperado)


@pytest.mark.parametrize("onde, texto, esperado", [
    ("matricula", "R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.4 - ADITIVO à hipoteca do R.3: prorrogado o vencimento.", None),
    ("matricula", "R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.4 - RETIFICAÇÃO da hipoteca do R.3.", None),
    ("matricula", f"Av.5 - PENHORA, processo nº {PROCESSO}.\nAv.6 - SUBSTITUIÇÃO DE DEPOSITÁRIO da penhora da Av.5.", None),
    ("matricula", f"Av.5 - {DO_EXEQUENTE}\nAv.6 - AMPLIAÇÃO DA PENHORA da Av.5.", None),
    ("edital", "Ônus: R.3 - hipoteca em favor do Banco Exemplo S.A.; Av.4 - aditivo da hipoteca do R.3; Av.5 - penhora exequenda.", None),
    # a cessão do crédito: o de outro que passa ao exequente, e o do exequente que passa a outro
    ("matricula", "R.3 - HIPOTECA em favor de Banco Outro S.A.\nAv.4 - CESSÃO. Banco Outro S.A. cedeu o crédito do R.3 a Banco Exemplo "
     "S.A.", "baixa-"),
    ("matricula", "R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.4 - CESSÃO. Banco Exemplo S.A. cedeu o crédito do R.3 a Banco "
     "Outro S.A.", "baixa+"),
    # o que se altera é de outro credor, ou o ato traz gravame novo
    ("matricula", "R.3 - HIPOTECA em favor de Banco Outro S.A.\nAv.4 - ADITIVO à hipoteca do R.3.", "alta"),
    ("matricula", "R.3 - HIPOTECA em favor de Banco Outro S.A.\nAv.4 - CESSÃO. Banco Outro S.A. cedeu o crédito do R.3 a Cooperativa "
     "Exemplar.", "alta"),
    ("matricula", "R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.4 - ADITIVO. Banco Outro S.A. passa a ser credor de nova hipoteca, "
     "permanecendo a do R.3.", "alta"),
    ("matricula", f"Av.5 - {DO_EXEQUENTE}\nAv.6 - RETIFICAÇÃO. A penhora da Av.5 é do processo nº {OUTRO}, de Cooperativa Exemplar.", "alta"),
    ("matricula", "Av.6 - PRORROGAÇÃO da hipoteca do R.2, em favor de Banco Outro S.A.", "alta"),
])
def test_ato_que_altera_segue_o_gravame_alterado(onde, texto, esperado):
    confere(ONDE[onde](texto), esperado)


# --------------------------------------------------------------------------- #
# Tempo de leitura
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("onde, montar", [
    ("edital", lambda n: "Ônus: " + ", ".join(f"Av.{1 + i % 99} penhora em favor de Cooperativa Exemplar" for i in range(n)) + "."),
    ("edital", lambda n: "ONUS " + " ".join(f"AV {1 + i % 99} PENHORA {OUTRO} COOPERATIVA EXEMPLAR CAMPINAS" for i in range(n))),
    ("edital", lambda n: "ÔNUS: " + " | ".join(f"Av.{1 + i % 99} | Penhora | {OUTRO} | Cooperativa Exemplar" for i in range(n))),
    ("edital", lambda n: "Ônus: " + " ".join("penhora do banco exemplar e hipoteca" for _ in range(n)) + "."),
    ("anuncio", lambda n: "".join(f"Av.{1 + i % 99} - Penhora - Cooperativa Exemplar\n" for i in range(n))),
])
def test_rol_numa_frase_so_le_em_tempo_proporcional(onde, montar):
    def segundos(n):
        medidas = []
        for _ in range(2):
            inicio = time.perf_counter()
            confere(ONDE[onde](montar(n)), "alta")
            medidas.append(time.perf_counter() - inicio)
        return min(medidas)

    assert segundos(1600) < 8 * max(segundos(400), 0.05)  # proporcional daria 4 vezes; quadrático, 16


def test_gravame_no_fim_do_rol_longo_nao_se_perde():
    rol = "Ônus: " + ", ".join(f"Av.{i} penhora destes autos" for i in range(1, 99)) + f", Av.99 penhora do processo nº {OUTRO}."
    resultado = do_edital(rol)
    confere(resultado, "alta")
    assert any("Av.99" in o for o in onus(resultado))


# --------------------------------------------------------------------------- #
# Coletor
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("texto, acende", [
    ("Consta hipoteca na R.5, cancelada pela Av.9.", False),
    ("Cancelada a hipoteca registrada no R.5.", False),
    ("A Av.9 cancelou a hipoteca registrada no R.5.", False),
    ("Consta hipoteca na R.5 e penhora na Av.6, ambas canceladas.", False),
    ("Há hipoteca sobre o imóvel? Não.", False),
    ("Hipoteca registrada: não.", False),
    ("Cédula Rural Pignoratícia em favor do Banco Outro S.A.", False),
    ("O lance parcelado terá garantia hipotecária em favor do exequente.", False),
    ("Cédula Rural Pignoratícia e Hipotecária em favor do Banco Outro S.A., R.3.", True),
    ("Garantia hipotecária em favor do Banco Outro S.A.", True),
    ("Há hipoteca sobre o imóvel? Sim.", True),
    ("Consta hipoteca na R.5, que será baixada após a arrematação.", True),
    ("Hipoteca registrada no R.5, ainda não cancelada.", True),
    ("Pendente o cancelamento da hipoteca registrada no R.5.", True),
    ("Consta hipoteca na R.5 e a penhora da Av.6 foi cancelada.", True),
    ("Consta hipoteca. Não há débitos de ITR.", True),
])
def test_coletor_hipoteca(texto, acende):
    assert ("penhoras_multiplas" in detectar_sinais("Sítio em Atibaia", SITIO + texto, "sitio")) is acende


@pytest.mark.parametrize("texto, trecho", [
    ("Penhora destes autos na Av.2. Penhora trabalhista. Penhora fiscal. Penhora do condomínio.", "Penhora trabalhista."),
    ("Caso haja penhora, será baixada. Penhora na Av.3. Penhora na Av.4. Penhora na Av.5.", "Penhora na Av.3."),
    ("O auto de penhora foi lavrado em 2023. Penhora na Av.3. Penhora na Av.4. Penhora na Av.5.", "Penhora na Av.3."),
    ("Penhora na Av.3. Penhora na Av.4. Penhora na Av.5.", "Penhora na Av.3."),
])
def test_coletor_mostra_uma_das_penhoras_contadas(texto, trecho):
    assert "penhoras_multiplas" in detectar_sinais("Sítio em Atibaia", SITIO + texto, "sitio")
    assert trechos_dos_sinais(["penhoras_multiplas"], "Sítio em Atibaia", SITIO + texto, "sitio") == {"penhoras_multiplas": trecho}


def test_coletor_le_lista_longa_em_tempo_proporcional():
    def segundos(n):
        texto = "".join(f"Av.{1 + i % 99} - Penhora - Cooperativa Exemplar\n" for i in range(n))
        inicio = time.perf_counter()
        assert "penhoras_multiplas" in detectar_sinais("Sítio", texto, "sitio")
        return time.perf_counter() - inicio

    assert segundos(6400) < 8 * max(segundos(1600), 0.05)


# --------------------------------------------------------------------------- #
# O cancelamento só vale quando o texto o afirma, sobre aquele ato
# --------------------------------------------------------------------------- #

PENHORA_DE_OUTRO = f"Av.5 - {DE_OUTRO}.\n"


@pytest.mark.parametrize("segundo", [
    # negado, rejeitado, só pedido
    "Embargos de terceiro visando à desconstituição da penhora da Av.5, rejeitados.",
    "Averba-se que não foi declarada insubsistente a penhora da Av.5.",
    "Averba-se que não foi tornada sem efeito a penhora da Av.5.",
    "Ação de desconstituição da penhora da Av.5, em andamento.",
    "AJUIZAMENTO DE AÇÃO para cancelamento da penhora da Av.5.",
    "Averba-se a improcedência dos embargos que visavam o cancelamento da penhora da Av.5.",
    "Agravo contra o cancelamento da penhora da Av.5: provido, mantida a penhora.",
    "Devolvido sem cumprimento o mandado de cancelamento da penhora da Av.5.",
    "Protocolado pedido de baixa da penhora da Av.5.",
    "Requerimento de levantamento da penhora da Av.5, em análise.",
    # a decisão que cancelava é que caiu
    "Revogada a decisão que cancelou a penhora da Av.5.",
    "Reformada a decisão que determinara o cancelamento da penhora da Av.5.",
    "Fica sem efeito o cancelamento da penhora da Av.5.",
    # o que se desfez foi outra coisa
    "Revogada a nomeação do depositário da penhora da Av.5.",
    "Revogada a suspensão da penhora da Av.5.",
    "RETIFICAÇÃO. Cancela-se a expressão equivocada constante da Av.5.",
])
def test_pedido_negativa_ou_outra_coisa_nao_cancelam_a_penhora(segundo):
    r = da_matricula(f"{PENHORA_DE_OUTRO}Av.6 - {segundo}")
    confere(r, "alta")
    assert any(o.startswith("Penhora (Av.5") for o in onus(r))


@pytest.mark.parametrize("segundo", [
    "DESCONSTITUIÇÃO DE PENHORA. Fica desconstituída a penhora da Av.5.",
    "Averba-se que a penhora da Av.5 foi declarada insubsistente.",
    "Por ofício de 01/02/2024, foi tornada sem efeito a penhora da Av.5.",
    "Revogada a penhora da Av.5.",
    "CANCELAMENTO DA PENHORA da Av.5.",
    "LEVANTAMENTO. Fica levantada a penhora averbada sob nº 5.",
])
def test_o_cancelamento_afirmado_tira_a_penhora(segundo):
    r = da_matricula(f"{PENHORA_DE_OUTRO}Av.6 - {segundo}")
    confere(r, None)
    assert not any("Penhora" in o for o in onus(r))


def test_embargos_rejeitados_no_edital_nao_tiram_a_penhora():
    confere(do_edital(f"Penhora do processo {OUTRO} na Av.5. Embargos de terceiro para desconstituição da penhora da Av.5 foram rejeitados."),
            "alta")


def test_indisponibilidade_nao_declarada_sem_efeito_continua():
    r = da_matricula(f"Av.7 - INDISPONIBILIDADE de bens, processo {OUTRO}.\nAv.8 - Não foi declarada sem efeito a indisponibilidade da Av.7.")
    assert "indisponibilidade" in {a["id"] for a in r["achados"]}
    r = da_matricula(f"Av.7 - INDISPONIBILIDADE de bens, processo {OUTRO}.\nAv.8 - Foi declarada sem efeito a indisponibilidade da Av.7.")
    assert "indisponibilidade" not in {a["id"] for a in r["achados"]}


@pytest.mark.parametrize("onde", ["edital", "anuncio", "laudo"])
@pytest.mark.parametrize("texto, esperado", [
    # quitada, mas o registro continua na matrícula, ou a quitação é só alegada
    ("Hipoteca do R.3 em favor do Banco Outro S.A., quitada, pendente de baixa.", "baixa+"),
    ("Hipoteca quitada, mas não baixada.", "baixa+"),
    ("Hipoteca já quitada, aguardando baixa.", "baixa+"),
    ("Hipoteca do R.3 já quitada, faltando apenas a baixa.", "baixa+"),
    ("Hipoteca cedular (R.3), já quitada, cabendo ao arrematante a baixa.", "baixa+"),
    ("O executado alega que a hipoteca do R.3 está quitada.", "baixa+"),
    ("Hipoteca registrada no R.3, quitada segundo informa o executado.", "baixa+"),
    ("Há hipoteca quitada e não baixada no R.3.", "baixa+"),
    ("Não consta cancelamento da hipoteca do R.3 em favor do Banco Outro S.A.", "baixa+"),
    # o texto dá a hipoteca por acabada
    ("Hipoteca quitada.", None),
    ("Hipoteca em favor de Banco Outro S.A., quitada e baixada.", None),
    ("Hipoteca registrada no R.5, cancelada na Av.9.", None),
])
def test_hipoteca_quitada_so_some_quando_nada_diz_que_a_baixa_falta(onde, texto, esperado):
    confere(ONDE[onde](texto), esperado)


# --------------------------------------------------------------------------- #
# A resposta vale para o que a pergunta pergunta
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("onde", ["edital", "laudo"])
@pytest.mark.parametrize("texto, esperado", [
    ("As hipotecas foram quitadas? Não.", "baixa+"),
    ("A hipoteca do R.3 foi cancelada? Não.", "baixa+"),
    ("A penhora da Av.6, da Cooperativa Exemplar, foi baixada? Não.", "baixa+"),
    ("O imóvel está livre de hipoteca? Não.", "baixa+"),
    ("O imóvel está livre de penhoras de terceiros? Não, há a da Av.6, da Cooperativa Exemplar.", "baixa+"),
    ("Há hipoteca no imóvel? Não consta baixa da hipoteca do R.3.", "baixa+"),
    ("Existe hipoteca sobre o imóvel? Não há cancelamento da hipoteca do R.3, em favor do Banco Outro S.A.", "baixa+"),
    ("Há hipoteca? Resposta: Prejudicado, pois a matrícula não foi apresentada.", "baixa"),
    ("Existe hipoteca sobre o imóvel? Não.", None),
    ("O imóvel possui outras penhoras? Resposta do perito: não.", None),
    ("Há hipoteca? Perito: não há.", None),
    ("Há hipoteca? O perito responde que não.", None),
    ("Há outras penhoras? Resposta: nenhuma, além da destes autos.", None),
])
def test_a_resposta_nao_vale_para_o_que_se_perguntou(onde, texto, esperado):
    confere(ONDE[onde](texto), esperado)


@pytest.mark.parametrize("texto, acende", [
    ("As hipotecas foram quitadas? Não.", True),
    ("O imóvel está livre de hipoteca? Não.", True),
    ("Consta hipoteca quitada, mas não baixada.", True),
    ("Há hipoteca quitada, pendente de baixa.", True),
    ("Há hipoteca sobre o imóvel? Não.", False),
    ("Hipoteca quitada.", False),
    ("Hipoteca cancelada pela Av.9.", False),
])
def test_coletor_le_a_baixa_como_a_analise(texto, acende):
    assert ("penhoras_multiplas" in detectar_sinais("Sítio", texto, "sitio")) is acende


# --------------------------------------------------------------------------- #
# O crédito do exequente que passa a outro credor
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("matricula, esperado", [
    ("Av.5 - PENHORA em favor de Banco Exemplo S.A.\nAv.6 - CESSÃO. O crédito da penhora da Av.5 foi cedido à Cooperativa Exemplar.", "baixa+"),
    ("Av.5 - PENHORA em favor de Banco Exemplo S.A.\nAv.6 - SUB-ROGAÇÃO. A Cooperativa Exemplar sub-rogou-se no crédito da penhora da Av.5.",
     "baixa+"),
    ("Av.5 - PENHORA em favor de Banco Exemplo S.A.\nAv.6 - TRANSFERÊNCIA da penhora da Av.5 para a Cooperativa Exemplar.", "baixa+"),
    ("R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.4 - ADITIVO ao R.3: a hipoteca passa a garantir também dívida com a "
     "Cooperativa Exemplar.", "baixa+"),
    # o exequente continua o credor
    ("R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.4 - ADITIVO à hipoteca do R.3: prorrogado o vencimento.", None),
    ("R.3 - HIPOTECA em favor de Banco Exemplo S.A.\nAv.4 - RETIFICAÇÃO da hipoteca do R.3.", None),
])
def test_cessao_do_credito_a_outro_sai_a_confirmar(matricula, esperado):
    confere(da_matricula(matricula), esperado)


# --------------------------------------------------------------------------- #
# A penhora destes autos ao lado de outra, e o rol com os itens na linha de baixo
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("texto, esperado", [
    ("Há duas penhoras: a deste processo e a da Av.6, da Cooperativa Exemplar.", "baixa+"),
    ("Existem a penhora destes autos e a da Av.6.", "baixa+"),
    ("Sobre o imóvel recaem a penhora destes autos e mais uma constrição, na Av.6.", "baixa+"),
    ("Afora a penhora destes autos, pende sobre o bem a da Av.6.", "baixa+"),
    (f"Penhora destes autos, anterior à do processo {OUTRO}.", "alta"),
    ("Há penhora em autos diversos destes.", "baixa+"),
    (f"Penhoras (Av.5 e Av.6), sendo a primeira destes autos e a segunda do processo {OUTRO}.", "alta"),
    ("A penhora destes autos foi averbada na Av.6.", None),
    ("Penhora: a destes autos, Av.6.", None),
])
def test_a_de_outro_ato_nao_vira_a_deste_processo(texto, esperado):
    r = do_edital(texto)
    confere(r, esperado)
    assert esperado is None or not any("Av.6" in o and "a deste processo" in o for o in onus(r))


@pytest.mark.parametrize("edital, esperado", [
    (f"PENHORAS\nAv.4 - Proc. {OUTRO}, Av.5 - Proc. {PROCESSO}.", "alta"),
    (f"PENHORAS:\nAv.5 - Proc. {PROCESSO}, Av.6 - Proc. {OUTRO}", "alta"),
    (f"Penhoras:\nAv.5 (proc. {PROCESSO}) e Av.6 (proc. {OUTRO})", "alta"),
    (f"PENHORAS\nAv.4 - Proc. {OUTRO} | Av.5 - Proc. {PROCESSO}", "alta"),
    (f"PENHORAS\nAv.5 - Proc. {PROCESSO}", None),
    (f"PENHORAS\nAv.5 - Proc. {PROCESSO}, Av.6 - construção de casa.", None),
])
def test_rol_com_os_atos_juntos_na_linha_seguinte(edital, esperado):
    confere(do_edital(edital), esperado)


@pytest.mark.parametrize("matricula, esperado", [
    ("Av.5 - EXECUÇÃO DE DESMEMBRAMENTO. Averba-se o desmembramento.", None),
    ("Av.5 - EXECUÇÃO DE PLANO DE MANEJO florestal.", None),
    ("Av.5 - AÇÃO JUDICIAL. Em cumprimento à sentença da ação de retificação de área, averba-se a nova descrição.", "baixa-"),
    (f"Av.5 - EXECUÇÃO DE TÍTULO EXTRAJUDICIAL nº {OUTRO}, movida por Cooperativa Exemplar contra o proprietário.", "alta"),
])
def test_execucao_de_obra_ou_de_plano_nao_e_acao_de_credor(matricula, esperado):
    confere(da_matricula(matricula), esperado)


@pytest.mark.parametrize("texto, esperado", [
    ("Consta penhora em grau anterior à penhora realizada nestes autos.", "baixa+"),
    ("Há penhora averbada antes da penhora destes autos.", "baixa+"),
    ("A penhora realizada nestes autos foi averbada na Av.5.", None),
    ("Av.6 - penhora referente a outro processo que não este.", "baixa+"),
    ("Penhora: Av.6, Cooperativa Exemplar.", "baixa+"),
    ("Penhora: não levantada, Av.6, Cooperativa Exemplar.", "baixa+"),
    ("Penhora: Av.6, Banco Exemplo S.A.", None),
    ("Penhora: Av.6, Fulano Ficticio Pereira.", "baixa-"),  # pode ser o executado
    ("Banco Outro S.A., na qualidade de credor hipotecário (R.3), será intimado.", "baixa+"),
    ("Banco Exemplo S.A., na qualidade de credor hipotecário (R.3), será intimado.", None),
])
def test_credor_ou_processo_dito_de_outro_modo(texto, esperado):
    confere(do_edital(texto), esperado)


def test_credito_de_outro_que_passa_ao_exequente_nao_fica_afirmado():
    confere(da_matricula(f"{PENHORA_DE_OUTRO}Av.6 - SUBSTITUIÇÃO DO CREDOR. Em virtude de cessão, o credor da penhora da Av.5 passou a ser "
                         "Banco Exemplo S.A."), "baixa-")


# --------------------------------------------------------------------------- #
# Terceira passada: cancelamento que caiu, é provisório, parcial ou pende de recurso; negação de outra coisa; quem não sabe
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("onde, texto, esperado", [
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Declarada insubsistente a penhora da Av.5, "
                  "decisão posteriormente reformada pelo Tribunal."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5 por "
                  "sentença depois cassada pelo Tribunal de Justiça."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5 sobre a "
                  "meação da cônjuge, mantida no restante."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5 no que toca "
                  "à meação da cônjuge."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Sentença que desconstituiu a penhora da "
                  "Av.5, sujeita a recurso com efeito suspensivo."), "baixa+"),
    ("edital", f"Penhora da Av.5, processo nº {OUTRO}, desconstituída em primeiro grau e restabelecida pelo Tribunal.", "baixa+"),
    ("edital", "Penhora da Av.5 em favor de Cooperativa Exemplar, desconstituída por sentença da qual pende apelação.", "baixa+"),
    ("edital", "Penhora da Av.5 em favor de Cooperativa Exemplar, declarada insubsistente por decisão posteriormente reformada.", "baixa+"),
    ("edital", "Não localizado o devedor, houve penhora do imóvel na Av.6 em favor de Cooperativa Exemplar.", "baixa+"),
    ("edital", "O imóvel não apresenta benfeitorias, penhora na Av.6 em favor de Cooperativa Exemplar.", "baixa+"),
    ("edital", "O executado não apresentou defesa, hipoteca do R.3 em favor do Banco Outro S.A.", "baixa+"),
    ("edital", "Matrícula que não registra construção, hipoteca no R.3 em favor do Banco Outro S.A.", "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Declarada insubsistente a penhora da Av.5, "
                  "por decisão ainda não transitada em julgado."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5 em primeira "
                  "instância, com recurso da exequente."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5 quanto à "
                  "fração de 50% da cônjuge."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituição da penhora da Av.5 em "
                  "relação à meação da cônjuge."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Insubsistente a penhora da Av.5 quanto à "
                  "gleba B."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5, decisão "
                  "anulada pelo STJ."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Por liminar, fica provisoriamente sem efeito "
                  "a penhora da Av.5."), "baixa+"),
    ("edital", "A penhora da Av.5, em favor de Cooperativa Exemplar, foi declarada insubsistente, mas o acórdão reformou a sentença.", "baixa+"),
    ("edital", "A hipoteca do R.3, em favor do Banco Outro S.A., foi declarada sem efeito por sentença depois cassada.", "baixa+"),
    ("edital", "Existem outras penhoras? Não se pode afirmar; a matrícula não foi juntada.", "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Revogada a penhora da Av.5 por decisão "
                  "posteriormente reformada em agravo."), "baixa+"),
    ("matricula", ("R.3 - HIPOTECA em favor do Banco Outro S.A.\nAv.4 - Declarada sem efeito a hipoteca do R.3, decisão depois cassada pelo "
                  "Tribunal."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5 por decisão "
                  "posteriormente reformada."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5.\nAv.7 - "
                  "Por acórdão do Tribunal, volta a vigorar a penhora da Av.5."), "baixa+"),
    ("edital", "Penhora da Av.5 em favor de Cooperativa Exemplar, tornada sem efeito por decisão revogada.", "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5, sentença "
                  "reformada pelo acórdão de fls. 200."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Por tutela de urgência, fica sem efeito a "
                  "penhora da Av.5 até o julgamento dos embargos de terceiro."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5 até o "
                  "trânsito em julgado da sentença."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO. Fica cancelada a penhora da "
                  "Av.5 quanto à gleba B."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5. Decisão "
                  "reformada pelo Tribunal."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Levantada a penhora da Av.5, em cumprimento "
                  "a decisão liminar."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5 enquanto "
                  "pendente o agravo."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Por sentença não transitada em julgado, foi "
                  "cancelada a penhora da Av.5."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Por sentença depois anulada, foi cancelada a "
                  "penhora da Av.5."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Baixada a penhora da Av.5, da qual a "
                  "exequente recorreu."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5, mas o Tribunal "
                  "cassou a decisão."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5, decisão que o "
                  "STJ reverteu."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5 unicamente em "
                  "relação à coproprietária."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5, subsistindo "
                  "sobre a metade do executado."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelamento da penhora da Av.5, em caráter "
                  "precário."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5.\nAv.7 - Voltou "
                  "a viger a penhora da Av.5."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5.\nAv.7 - A "
                  "penhora da Av.5 foi restaurada por acórdão."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5, com "
                  "apelação recebida no duplo efeito."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5. Houve "
                  "recurso da exequente."), "baixa+"),
    ("edital", "A hipoteca do R.3, em favor do Banco Outro S.A., foi cancelada. A decisão foi reformada pelo Tribunal.", "baixa+"),
    ("edital", "A hipoteca do R.3, em favor do Banco Outro S.A., foi cancelada pela Av.9, cancelamento depois anulado.", "baixa+"),
    ("edital", "A hipoteca do R.3, em favor do Banco Outro S.A., foi baixada por liminar.", "baixa+"),
    ("edital", "Hipoteca do R.3 em favor do Banco Outro S.A., cancelada somente quanto ao lote 2.", "baixa+"),
    ("anuncio", "Hipoteca do R.3 em favor do Banco Outro S.A., cancelada por decisão depois cassada.", "baixa+"),
    ("anuncio", "Hipoteca do R.3 em favor do Banco Outro S.A., baixada provisoriamente.", "baixa+"),
    ("matricula", "R.3 - HIPOTECA em favor do Banco Outro S.A.\nAv.4 - CANCELAMENTO PARCIAL. Liberada a gleba B da hipoteca do R.3.", "baixa+"),
    ("matricula", "R.3 - HIPOTECA em favor do Banco Outro S.A.\nAv.4 - Baixa da hipoteca do R.3 tornada sem efeito pelo Tribunal.", "baixa+"),
    ("edital", "O executado não compareceu, penhora na Av.6 em favor de Cooperativa Exemplar.", "baixa+"),
    ("edital", "O oficial não encontrou o devedor, e há hipoteca do R.3 em favor do Banco Outro S.A.", "baixa+"),
    ("edital", "Existem outras penhoras? Não sei informar.", "baixa+"),
    ("edital", "Existem outras penhoras? Não tivemos acesso à matrícula.", "baixa+"),
    ("edital", "Há hipoteca registrada? Não foi juntada a matrícula.", "baixa+"),
    ("edital", "Há hipoteca registrada? A verificar.", "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5, por decisão "
                  "ainda sujeita a recurso."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - LEVANTAMENTO da penhora da Av.5 em relação a "
                  "um dos imóveis."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5.\nAv.7 - A "
                  "averbação 6 foi cancelada por erro."), "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5.\nAv.7 - "
                  "Nulidade do cancelamento da Av.6, revigorando-se a penhora."), "baixa+"),
    ("edital", "A hipoteca do R.3 em favor do Banco Outro S.A. foi cancelada, mas o cancelamento foi anulado.", "baixa+"),
    ("edital", "Cancelada a penhora da Av.6, da Cooperativa Exemplar, mas a decisão foi cassada.", "baixa+"),
    ("edital", "Cancelada a penhora da Av.6, da Cooperativa Exemplar, por tutela de urgência.", "baixa+"),
    ("edital", "Existe hipoteca sobre o imóvel? Resposta: Prejudicado.", "baixa+"),
    ("edital", "Existem outras penhoras? Prejudicada.", "baixa+"),
    ("edital", "Há hipoteca? Prejudicado, pois não há dados na matrícula.", "baixa+"),
    ("edital", "As hipotecas foram quitadas? Prejudicado.", "baixa+"),
    ("edital", "Hipoteca do R.3 em favor do Banco Outro S.A. As hipotecas foram quitadas? Prejudicado.", "baixa+"),
    ("edital", "Hipoteca: prejudicado.", "baixa+"),
    ("edital", "As hipotecas foram quitadas? Não sei informar.", "baixa+"),
    ("edital", "A hipoteca do R.3 foi cancelada? Não localizei a averbação.", "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5.\nAv.7 - "
                  "CANCELAMENTO da Av.6."), "baixa+"),
    ("edital", "O executado não apresentou a quitação da hipoteca do R.3 em favor do Banco Outro S.A.", "baixa+"),
    ("edital", "Não consta a data da hipoteca do R.3 em favor do Banco Outro S.A.", "baixa+"),
    ("edital", "Não se identificou o saldo da hipoteca do R.3, credor Banco Outro S.A.", "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5, com efeito "
                  "suspensivo concedido ao recurso da exequente."), "baixa+"),
    ("matricula", f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO PROVISÓRIO da penhora da Av.5.", "baixa+"),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - O pedido de cancelamento da penhora da Av.5 "
                  "está em análise."), "baixa+"),
    ("matricula", (f"Av.5 - INDISPONIBILIDADE, processo nº {OUTRO}.\nAv.6 - PENHORA, processo nº {OUTRO}, exequente Cooperativa "
                  "Exemplar.\nAv.7 - CANCELAMENTO da indisponibilidade da Av.5."), "baixa+"),
    ("edital", "Sem comprovação da quitação da hipoteca do R.3 em favor do Banco Outro S.A.", "baixa+"),
])
def test_o_gravame_fica_quando_o_cancelamento_nao_e_certo(onde, texto, esperado):
    confere(ONDE[onde](texto), esperado)


@pytest.mark.parametrize("onde, texto, esperado", [
    ("edital", "Certidão premonitória do exequente averbada na Av.4, convertida na penhora da Av.6.", None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5 por acórdão que "
                  "reformou a sentença."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Por sentença da 2ª Vara Cível, transitada em "
                  "julgado em 10/03/2024, foi cancelada a penhora da Av.5."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5, pois a sentença "
                  "exequenda foi anulada."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5, em razão da "
                  "procedência dos embargos de terceiro opostos por Fulano Ficticio Pereira."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5 por sentença "
                  "confirmada pelo Tribunal, recurso desprovido."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO DE PENHORA. Por mandado "
                  "expedido em 10/03/2024 pela 2ª Vara Cível, procede-se ao cancelamento da penhora da Av.5, ficando o imóvel livre."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5, tendo sido "
                  "extinta a execução, com trânsito em julgado."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar, sobre a parte ideal de 50% do imóvel.\nAv.6 - "
                  "Cancelada a penhora da Av.5 sobre a parte ideal de 50% do imóvel."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Cancelada a penhora da Av.5, que recaía "
                  "sobre a parte ideal de 50% do imóvel."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Desconstituída a penhora da Av.5, "
                  "restabelecida a propriedade plena."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Tornada sem efeito a penhora da Av.5, "
                  "conforme ofício da 3ª Vara Cível, no agravo de instrumento provido."), None),
    ("edital", "Hipoteca do R.3 em favor do Banco Outro S.A., cancelada pela Av.9 por sentença transitada em julgado.", None),
    ("edital", "Cancelada a hipoteca do R.3 pela Av.9, e restabelecido o acesso pela estrada municipal.", None),
    ("anuncio", "Hipoteca do R.3 em favor do Banco Outro S.A., baixada pela Av.9 em definitivo.", None),
    ("edital", "A matrícula não apresenta hipotecas, arrestos nem outras penhoras.", None),
    ("edital", "Não se localizou nenhuma hipoteca averbada na matrícula.", None),
    ("edital", "Há hipoteca registrada? Não se localizou.", None),
    ("edital", "Há hipoteca registrada? Não, senhor.", None),
    ("edital", "Existem outras penhoras? Não foram localizadas.", None),
    ("edital", "Existem outras penhoras? Não existem.", None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5, por decisão "
                  "transitada em julgado."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5, nos termos "
                  "do mandado expedido em 10/03/2024, pela 3ª Vara Cível de Campinas."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5, em razão do "
                  "provimento do recurso do executado."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - Fica cancelada a penhora da Av.5, tendo em "
                  "vista o acordo homologado."), None),
    ("matricula", ("R.3 - HIPOTECA em favor de Banco Outro S.A.\nAv.4 - CANCELAMENTO DE HIPOTECA. Autorizado pelo credor, fica cancelada a "
                  "hipoteca do R.3."), None),
    ("edital", "A hipoteca do R.3 foi cancelada, conforme Av.9, e o imóvel está livre de ônus.", None),
    ("edital", "Cancelada a penhora da Av.6, da Cooperativa Exemplar, por sentença definitiva.", None),
    ("edital", "Há hipoteca? Prejudicado, pois não há hipoteca.", None),
    ("edital", "Há hipoteca? Não. Em caso positivo, a hipoteca foi registrada? Prejudicado.", None),
    ("edital", "5) Há hipoteca? Não. 6) Qual o credor da hipoteca? Prejudicado.", None),
    ("edital", "Há hipoteca? Prejudicado, por inexistir.", None),
    ("edital", "A hipoteca do R.3 foi cancelada? Sim.", None),
    ("edital", "A hipoteca do R.3 em favor do Banco Outro S.A. foi cancelada. Há outras penhoras? Não.", None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO da penhora da Av.5.\nAv.7 - "
                  "CONSTRUÇÃO. Edificada casa de 100 m²."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - INDISPONIBILIDADE.\nAv.7 - CANCELAMENTO da "
                  "Av.5.\nAv.8 - CANCELAMENTO da Av.6."), None),
    ("edital", "Não constam na matrícula hipotecas nem penhoras de terceiros.", None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO DE PENHORA. Procede-se ao "
                  "cancelamento da penhora da Av.5, conforme ofício da 3ª Vara Cível de Campinas. Emolumentos: R$ 100,00."), None),
    ("matricula", (f"Av.5 - PENHORA, processo nº {OUTRO}, exequente Cooperativa Exemplar.\nAv.6 - CANCELAMENTO. Em cumprimento à decisão "
                  "proferida no agravo de instrumento, fica cancelada a penhora da Av.5."), None),
    ("edital", "Não há valor, credor ou registro de hipoteca.", None),
    ("edital", "Não há notícia de hipoteca na matrícula.", None),
    ("edital", "Não se localizaram hipotecas ou penhoras de terceiros.", None),
])
def test_cancelamento_certo_e_resposta_negativa_continuam_valendo(onde, texto, esperado):
    confere(ONDE[onde](texto), esperado)
