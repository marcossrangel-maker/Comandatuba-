"""De quem é cada gravame: a penhora de outro processo ou de outro credor não passa pela do leilão.

Documentos sintéticos. O edital dá o processo e o exequente do leilão; a matrícula é lida com esse contexto.
"""
import pytest

from garimpo.dd.extrair import Leilao, extrair
from garimpo.dd.pdf import ler_texto
from test_dd_datajud import cnj
from test_dd_motor import CABECA, EDITAL_LIMPO, MATRICULA_LIMPA, PRACAS, PROCESSO, documento, imovel, por_id, rodar, semaforo

OUTRO = cnj(sequencial="1005678", ano="2023", origem="0048")
TRABALHISTA = cnj(sequencial="0010234", ano="2022", jtr="515", origem="0012")
SEGUNDO_GRAU = cnj(sequencial="2012345", ano="2025", origem="0000")
IMOVEL = """LOTE ÚNICO: Sítio Santa Luzia, com área total de 12 hectares, objeto da matrícula nº 12.345 do Registro de Imóveis de Atibaia.
Avaliação: R$ 1.500.000,00 em 10/03/2026.
"""


def analise(edital="", matricula="", im=None, so_matricula=False, **kwargs):
    docs = [] if so_matricula else [documento("edital", EDITAL_LIMPO + edital + "\n")]
    docs.append(documento("matricula", MATRICULA_LIMPA + matricula + "\n"))
    return rodar(im or imovel(), docs=docs, **kwargs)


def outros_credores(r):
    """None, "alta" (o achado afirma) ou "baixa" (o achado sai como "A confirmar:")."""
    achado = por_id(r).get("penhoras_multiplas")
    if achado is None:
        return None
    return "baixa" if achado["titulo"].startswith("A confirmar:") else "alta"


# --------------------------------------------------------------------------- #
# Matrícula lida com o processo e o exequente do edital
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("ato, esperado", [
    # o número de outro processo decide
    (f"Av.2 - PENHORA em favor de Cooperativa Exemplar, processo nº {OUTRO}.", "alta"),
    (f"AV.02/12.345 - PENHORA. Extraída dos autos nº {OUTRO}, da 3ª Vara Cível de Campinas.", "alta"),
    (f"Av.4 - SEQUESTRO do imóvel, processo nº {OUTRO}.", "alta"),
    (f"Av.4 - ARRESTO, processo nº {OUTRO}.", "alta"),
    (f"Av.7 - AÇÃO DE EXECUÇÃO. Fica averbada a existência da execução nº {OUTRO}, movida por Cooperativa Exemplar.", "alta"),
    (f"Av.5 - PENHORA, processo nº {PROCESSO}.\nAv.6 - PENHORA, processo nº {OUTRO}.", "alta"),
    (f"Av.5 - PENHORA, processo nº {PROCESSO}.\nAv.6 - PENHORA em favor de Cooperativa Exemplar.", "alta"),
    # sem número: o credor de outro nome pode ser o mesmo crédito cedido, e o arresto pode ser o do processo
    ("Av.5 - PENHORA em favor de Cooperativa Exemplar.", "baixa"),
    ("Av.5 - PENHORA. Exequente: Cooperativa Exemplar.", "baixa"),
    ("Av.5 - PENHORA requerida por Agro Fictícia Ltda.", "baixa"),
    ("Av.4 - ARRESTO do imóvel.", "baixa"),
    ("Av.4 - SEQUESTRO do imóvel.", "baixa"),
    # a penhora, o arresto e a ação do próprio processo não são outros credores
    (f"Av.5 - PENHORA. Processo nº {PROCESSO}, exequente Banco Exemplo S.A.", None),
    (f"Av.5 - ARRESTO, processo nº {PROCESSO}.", None),
    (f"Av.4 - ARRESTO, processo nº {PROCESSO}.\nAv.5 - PENHORA, por conversão do arresto da Av.4, processo nº {PROCESSO}.", None),
    (f"Av.3 - AVERBAÇÃO PREMONITÓRIA. Fica averbada a existência da execução nº {PROCESSO}.\nAv.5 - PENHORA, processo nº {PROCESSO}.", None),
    (f"Av.5 - PENHORA, processo nº {PROCESSO}, mantida pelo agravo de instrumento nº {SEGUNDO_GRAU}.", None),
    ("Av.5 - PENHORA. Exequente: Banco Exemplo S.A.", None),
    ("Av.5 - PENHORA em favor do Banco Exemplo.", None),
    ("Av.5 - PENHORA do imóvel.", None),
    # o mesmo credor com outro número pode ser o processo de origem ou o cumprimento de sentença: o número não decide
    (f"Av.5 - PENHORA. Processo nº {OUTRO}, exequente Banco Exemplo S.A.", None),
    (f"Av.5 - PENHORA. Cumprimento de sentença nº {OUTRO}, movido por Banco Exemplo S.A. contra Fulano Ficticio.", None),
    # o número da carta precatória, dos embargos e do incidente é desdobramento, e não diz de quem é a penhora
    (f"Av.5 - PENHORA. Extraída dos autos da carta precatória nº {OUTRO}.", None),
    (f"Av.5 - PENHORA, processo nº {PROCESSO}, cumprida pela carta precatória nº {OUTRO}.", None),
    (f"Av.5 - PENHORA do imóvel, conforme incidente nº {OUTRO}.", None),
    # mas a execução e o cumprimento de sentença de outro credor são de outro processo
    (f"Av.5 - PENHORA. Cumprimento de sentença nº {OUTRO}, movido por Cooperativa Exemplar.", "alta"),
    (f"Av.5 - PENHORA. Carta precatória nº {TRABALHISTA}, extraída do processo nº {OUTRO}.", "alta"),
    # protesto contra alienação de bens: aviso de que alguém alega crédito contra o dono, a confirmar
    ("Av.6 - PROTESTO CONTRA ALIENAÇÃO DE BENS, por determinação judicial.", "baixa"),
])
def test_matricula_lida_com_o_processo_do_edital(ato, esperado):
    r = analise(matricula=ato)
    assert outros_credores(r) == esperado, r["fatos"].get("onus")
    assert semaforo(r) == ("verde" if esperado is None else "amarelo")


def test_numero_dos_embargos_nao_faz_da_penhora_a_de_outro_credor():
    # os embargos geram o aviso próprio de ação pendente, mas o número deles não diz de quem é a penhora
    r = analise(matricula=f"Av.5 - PENHORA do imóvel, mantida nos embargos de terceiro nº {OUTRO}.")
    assert outros_credores(r) is None and "recurso_pendente" in por_id(r)


def test_a_penhora_do_proprio_processo_sai_marcada_na_lista_de_onus():
    r = analise(matricula=f"Av.5 - PENHORA, processo nº {PROCESSO}.\nAv.6 - PENHORA, processo nº {OUTRO}.")
    assert r["fatos"]["onus"] == [f"Penhora (Av.5, processo {PROCESSO}, a deste processo)", f"Penhora (Av.6, processo {OUTRO})"]
    achado = por_id(r)["penhoras_multiplas"]
    assert achado["gravidade"] == "atencao" and achado["evidencias"]
    assert any("Av.6" in e["trecho"] for e in achado["evidencias"])


def test_sem_edital_vale_o_processo_do_anuncio_ou_do_pedido():
    ato = f"Av.5 - PENHORA, processo nº {OUTRO}."
    # o anúncio traz o número do processo do leilão
    assert outros_credores(analise(matricula=ato, so_matricula=True, im=imovel(processo=PROCESSO))) == "alta"
    assert outros_credores(analise(matricula=ato, so_matricula=True, im=imovel(processo=OUTRO))) is None
    # sem número no anúncio, vale o que quem pediu a análise informou
    assert outros_credores(analise(matricula=ato, so_matricula=True, pedido={"processo_informado": PROCESSO})) == "alta"
    assert outros_credores(analise(matricula=ato, so_matricula=True, pedido={"processo_informado": OUTRO})) is None
    # o número do pedido não vale contra o do anúncio
    r = analise(matricula=ato, so_matricula=True, im=imovel(processo=OUTRO), pedido={"processo_informado": PROCESSO})
    assert outros_credores(r) is None
    # sem saber qual é o processo do leilão, a única penhora continua presumida a dele
    assert outros_credores(analise(matricula=ato, so_matricula=True)) is None


def test_o_contexto_nao_muda_os_fatos_nem_vaza_o_nome_do_exequente():
    sem = extrair(ler_texto(MATRICULA_LIMPA + "Av.5 - PENHORA em favor de Cooperativa Exemplar.\n"), "matricula")
    com = extrair(ler_texto(MATRICULA_LIMPA + "Av.5 - PENHORA em favor de Cooperativa Exemplar.\n"), "matricula",
                  leilao=Leilao(frozenset({PROCESSO}), "Banco Exemplo S.A."))
    assert "penhoras_multiplas" not in sem.sinais and com.certeza_sinais["penhoras_multiplas"] == "baixa"
    assert sem.fatos == com.fatos and "exequente" not in com.fatos
    assert "Banco Exemplo" not in str(com.fatos) + str(com.evidencias) + str(com.evidencias_sinais) + str(com.avisos)


# --------------------------------------------------------------------------- #
# Edital
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("trecho, esperado", [
    (f"Ônus: AV.2 - PENHORA, processo nº {OUTRO}.", "alta"),
    (f"Consta penhora nos autos nº {OUTRO}.", "alta"),
    (f"Ônus: AV.2 - PENHORA extraída destes autos; AV.3 - PENHORA, processo nº {OUTRO}.", "alta"),
    (f"AV.3 - ARRESTO em favor de Cooperativa Exemplar, processo nº {OUTRO}.", "alta"),
    ("Há penhora trabalhista sobre o imóvel.", "alta"),
    ("Consta penhora da Justiça do Trabalho.", "alta"),
    ("Ônus: AV.2 - PENHORA destes autos. Há ainda penhora trabalhista sobre o imóvel.", "alta"),
    ("Ônus: AV.2 - PENHORA destes autos. Consta também penhora sobre o imóvel.", "alta"),
    ("Consta penhora em execução fiscal movida pela Fazenda Nacional.", "alta"),
    ("Sobre o imóvel pesam duas penhoras.", "alta"),
    ("O imóvel possui 2 penhoras.", "alta"),
    # um credor de outro nome, sem a penhora do processo identificada, e o arresto sozinho: a confirmar
    ("Ônus: AV.2 - PENHORA em favor de Cooperativa Exemplar.", "baixa"),
    ("Ônus: consta penhora em favor de Agro Fictícia Ltda.", "baixa"),
    ("AV.3 - ARRESTO em favor de Cooperativa Exemplar.", "baixa"),
    ("Consta arresto do imóvel.", "baixa"),
    ("Constam penhoras sobre o imóvel.", "baixa"),
    # o que é do próprio processo, a praxe e a negação não são outros credores
    (f"Ônus: AV.2 - PENHORA, processo nº {PROCESSO}.", None),
    ("Ônus: AV.2 - PENHORA em favor do Banco Exemplo S.A.", None),
    ("Ônus: AV.2 - PENHORA destes autos.", None),
    (f"Ônus: AV.2 - PENHORA destes autos, cumprida por carta precatória nº {OUTRO}.", None),
    ("Sobre o imóvel pesam duas penhoras, ambas destes autos.", None),
    ("Não constam penhoras, arrestos ou sequestros sobre o imóvel.", None),
    ("Não há outra penhora sobre o imóvel.", None),
    ("As penhoras e os demais ônus serão cancelados após a arrematação.", None),
    ("Ainda que haja penhora anterior, o arrematante recebe o imóvel livre.", None),
    # a penhora dita pelo verbo só conta quando a oração a dá a outro credor
    ("Ônus: AV.5 - PENHORA exequenda. O imóvel foi também penhorado em outro processo.", "alta"),
    ("O imóvel encontra-se penhorado em outra execução.", "alta"),
    (f"O imóvel foi penhorado também nos autos nº {OUTRO}.", "alta"),
    ("O imóvel está penhorado na Justiça do Trabalho.", "alta"),
    ("O imóvel também foi penhorado na execução movida por Cooperativa Exemplar.", "baixa"),
    ("O imóvel encontra-se penhorado nestes autos.", None),
    ("O imóvel penhorado pertence à executada Agro Fictícia Ltda.", None),
    ("O imóvel penhorado confronta com terras do Banco Outro S.A.", None),
    (f"O imóvel foi penhorado nos autos nº {PROCESSO}.", None),
    ("O imóvel não foi penhorado em outro processo.", None),
    ("Caso o imóvel venha a ser penhorado em outro processo, o juízo será comunicado.", None),
    # o substantivo com "outro processo", "outro juízo" ou "outro credor"
    ("Consta penhora em outro processo.", "alta"),
    ("Há penhora determinada por outro juízo.", "alta"),
    ("Ônus: AV.2 - PENHORA destes autos, sem prejuízo de outros credores.", None),
    # o ato seguinte não é o da penhora citada antes dele
    ("Consta penhora em favor de Cooperativa Exemplar, Av.7 - PENHORA destes autos.", "alta"),
    ("Ônus: penhora destes autos, Av.3 - protesto contra alienação de bens.", "baixa"),
    # o mesmo credor com outro número: o número não decide
    (f"Ônus: AV.2 - PENHORA em favor do Banco Exemplo S.A., processo nº {OUTRO}.", None),
    (f"Ônus: AV.2 - PENHORA destes autos; AV.4 - penhora mantida nos embargos de terceiro nº {OUTRO}.", "alta"),
])
def test_gravame_de_outro_credor_no_edital(trecho, esperado):
    r = analise(edital=trecho)
    assert outros_credores(r) == esperado, r["fatos"].get("onus")
    assert semaforo(r) == ("verde" if esperado is None else "amarelo")


@pytest.mark.parametrize("onde, texto, onus, esperado", [
    # o banco que executa a própria hipoteca não é outro credor
    ("edital", "Ônus: R.3 - HIPOTECA em favor do Banco Exemplo S.A.", ["Hipoteca (R.3, em favor do exequente)"], None),
    ("edital", "Ônus: R.3 - HIPOTECA em favor do Banco Exemplo S.A.; Av.5 - PENHORA exequenda.",
     ["Hipoteca (R.3, em favor do exequente)", "Penhora (Av.5, a deste processo)"], None),
    ("matricula", "R.3 - HIPOTECA em favor de Banco Exemplo S.A., para garantia de cédula rural.",
     ["Hipoteca (R.3, em favor do exequente)"], None),
    ("matricula", "R.3 - HIPOTECA CEDULAR de primeiro grau. Credor: BANCO EXEMPLO S/A. Devedor: Fulano Ficticio Pereira.",
     ["Hipoteca (R.3, em favor do exequente)"], None),
    # a de outro banco continua sendo de outro credor
    ("edital", "Ônus: R.3 - HIPOTECA em favor de Banco Outro S.A.", ["Hipoteca (R.3)"], "alta"),
    ("matricula", "R.3 - HIPOTECA em favor de Banco Outro S.A.", ["Hipoteca (R.3)"], "alta"),
    ("matricula", "R.3 - HIPOTECA CEDULAR. Credor: Banco Exemplar do Interior S.A. Devedor: Fulano Ficticio Pereira.", ["Hipoteca (R.3)"], "alta"),
    # sem o credor dito por uma das fórmulas, a hipoteca continua sem dono
    ("matricula", "R.3 - HIPOTECA do imóvel, conforme cédula rural.", ["Hipoteca (R.3)"], "alta"),
])
def test_hipoteca_do_proprio_exequente_nao_e_outro_credor(onde, texto, onus, esperado):
    r = analise(**{onde: texto})
    assert r["fatos"]["onus"] == onus
    assert outros_credores(r) == esperado and semaforo(r) == ("verde" if esperado is None else "amarelo")


def test_hipoteca_sem_exequente_conhecido_continua_sendo_de_outro_credor():
    r = analise(matricula="R.3 - HIPOTECA em favor de Banco Exemplo S.A.", so_matricula=True, im=imovel(processo=PROCESSO))
    assert r["fatos"]["onus"] == ["Hipoteca (R.3)"] and outros_credores(r) == "alta"


def test_o_ato_seguinte_nao_e_tomado_como_o_da_penhora_anterior():
    r = analise(edital="Ônus: penhora destes autos, Av.3 - protesto contra alienação de bens.")
    assert r["fatos"]["onus"] == ["Penhora (a deste processo)", "Protesto contra alienação de bens (Av.3)"]
    r = analise(edital="Consta penhora em favor de Cooperativa Exemplar, Av.7 - PENHORA destes autos.")
    assert r["fatos"]["onus"] == ["Penhora", "Penhora (Av.7, a deste processo)"]
    # o ato que vem depois da menção continua sendo o dela
    r = analise(edital="Ônus: penhora destes autos (Av.5) e hipoteca registrada no R.3 em favor do Banco Outro S.A.")
    assert r["fatos"]["onus"] == ["Hipoteca (R.3)", "Penhora (Av.5, a deste processo)"]


def test_penhoras_no_plural_com_varios_bens_nao_afirmam_outro_credor():
    # uma penhora por imóvel, no mesmo processo
    ex = extrair(ler_texto(CABECA + "Constam penhoras sobre os imóveis das matrículas nº 12.345 e nº 12.346.\n" + PRACAS), "edital")
    assert "penhoras_multiplas" not in ex.sinais


def test_ramo_do_gravame_so_e_de_outro_quando_o_leilao_nao_e_daquele_ramo():
    trabalhista = (f"EDITAL DE LEILÃO JUDICIAL ELETRÔNICO\n2ª Vara do Trabalho de Jundiaí. Processo nº {TRABALHISTA}. "
                   "Reclamação trabalhista.\nExequente: Fulano Ficticio Pereira. Executado: Empresa Fictícia Ltda.\n")
    ex = extrair(ler_texto(trabalhista + IMOVEL + "Consta penhora trabalhista sobre o imóvel.\n" + PRACAS), "edital")
    assert ex.fatos["processo"] == TRABALHISTA and "penhoras_multiplas" not in ex.sinais
    fiscal = CABECA.replace("Cumprimento de sentença", "Execução fiscal").replace("Banco Exemplo S.A.", "Fazenda Nacional")
    ex = extrair(ler_texto(fiscal + IMOVEL + "Consta penhora em execução fiscal sobre o imóvel.\n" + PRACAS), "edital")
    assert "penhoras_multiplas" not in ex.sinais
    # no leilão cível, a penhora fiscal é de outro credor
    ex = extrair(ler_texto(CABECA + IMOVEL + "Consta penhora em execução fiscal sobre o imóvel.\n" + PRACAS), "edital")
    assert ex.certeza_sinais.get("penhoras_multiplas") == "alta"
    # sem saber o que é o processo do leilão, o ramo não decide nada
    ex = extrair(ler_texto("EDITAL DE LEILÃO\n" + IMOVEL + "Consta penhora trabalhista sobre o imóvel.\n" + PRACAS), "edital")
    assert "penhoras_multiplas" not in ex.sinais


# --------------------------------------------------------------------------- #
# Texto do anúncio
# --------------------------------------------------------------------------- #

def test_anuncio_que_cita_penhora_de_outro_processo_gera_o_achado_sem_sinal_do_coletor():
    descricao = (f"Sítio de 12 hectares em Atibaia. Processo nº {PROCESSO}. Ônus: Av.5 - PENHORA exequenda; "
                 f"Av.6 - PENHORA, processo nº {OUTRO}. Visitação mediante agendamento com o leiloeiro.")
    r = rodar(imovel(descricao=descricao, processo=PROCESSO, sinais=[]))
    achado = por_id(r)["penhoras_multiplas"]
    assert not achado["titulo"].startswith("A confirmar:") and semaforo(r) == "amarelo"
    assert any(e.get("fonte") == "Anúncio" for e in achado["evidencias"])
    # o anúncio que só cita a penhora do próprio processo continua sem achado
    limpa = f"Sítio de 12 hectares em Atibaia. Processo nº {PROCESSO}. Ônus: Av.5 - PENHORA exequenda. Visitação mediante agendamento."
    assert "penhoras_multiplas" not in por_id(rodar(imovel(descricao=limpa, processo=PROCESSO, sinais=[])))
