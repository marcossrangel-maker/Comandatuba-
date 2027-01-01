"""Motor inteiro sobre edital e matrícula limpos, acrescidos de uma frase de risco: o risco não pode sair verde."""
import pytest

from garimpo.dd.extrair import extrair
from garimpo.dd.pdf import ler_texto
from test_dd_motor import EDITAL_LIMPO, MATRICULA_LIMPA, PROCESSO, documento, imovel, por_id, rodar, semaforo


def analisar(edital="", matricula="", laudo="", **extra):
    docs = [documento("edital", EDITAL_LIMPO + edital + "\n"), documento("matricula", MATRICULA_LIMPA + matricula + "\n")]
    if laudo:
        docs.append(documento("laudo", "LAUDO DE AVALIAÇÃO\nO imóvel da matrícula nº 12.345 foi vistoriado pelo perito. " + laudo + "\n"))
    return rodar(imovel(**extra), docs=docs)


@pytest.mark.parametrize("onde, frase, achado", [
    ("edital", "O leilão tem por objeto a parte ideal de 50% do imóvel, e o coproprietário terá preferência na arrematação, "
               "nos termos do art. 843, § 1º, do CPC.", "fracao_ideal"),
    ("edital", "Será leiloada a parte ideal do executado no imóvel, nos termos do art. 843 do CPC.", "fracao_ideal"),
    ("edital", "Será leiloada a parte ideal de 50% do imóvel pertencente ao executado, sendo assegurada aos coproprietários a "
               "preferência na arrematação (art. 843, § 1º, do CPC).", "fracao_ideal"),
    ("edital", "Tratando-se de fração ideal de 50% do imóvel, o arrematante passará a ser condômino.", "fracao_ideal"),
    ("edital", "São leiloados os direitos possessórios do executado sobre o sítio, e o arrematante deverá buscar a regularização "
               "pela usucapião (art. 1.238 do Código Civil).", "direitos_possessorios"),
    ("matricula", f"Av.2 - PENHORA da parte ideal pertencente ao executado, processo nº {PROCESSO}.", "fracao_ideal"),
])
def test_venda_de_parte_ou_de_posse_e_critica(onde, frase, achado):
    r = analisar(**{onde: frase})
    assert semaforo(r) == "vermelho"
    assert por_id(r)[achado]["gravidade"] == "critico"


@pytest.mark.parametrize("onde, frase", [
    ("edital", "Consta hipoteca em favor do Banco Inventado S.A., cujo crédito prefere ao da presente execução."),
    ("edital", "HIPOTECA: em favor do Banco Inventado S.A., R.3, credor hipotecário já intimado."),
    ("edital", "Constam penhoras em favor da Fazenda Nacional e da Prefeitura, além da penhora destes autos."),
    ("edital", "Consta penhora destes autos e, na Av.7, arresto expedido pela 3ª Vara Cível de Salto."),
    ("edital", "O imóvel situado no município de Atibaia está ocupado por terceiros."),
    ("edital", "IMÓVEL OCUPADO: residem no local o executado e sua família."),
    ("edital", "Quando da vistoria o imóvel estava ocupado pelo executado."),
    ("edital", "Tratando-se de imóvel rural, consta usufruto em favor de Maria Inventada."),
    ("laudo", "Constatou-se desmatamento de mata nativa sem autorização do órgão competente."),
])
def test_risco_afirmado_tira_o_verde(onde, frase):
    assert semaforo(analisar(**{onde: frase})) != "verde"


@pytest.mark.parametrize("onde, frase", [
    ("edital", "O débito será corrigido desde o ajuizamento da ação."),
    ("edital", "Os executados ficam cientes da existência da ação e do leilão."),
    ("edital", "O imóvel será leiloado por inteiro, e a quota-parte do coproprietário recairá sobre o produto da alienação "
               "(art. 843 do CPC)."),
    ("edital", "Tratando-se de penhora de bem indivisível, o coproprietário terá preferência na arrematação."),
    ("edital", "O arrematante providenciará o cancelamento das penhoras, arrestos e hipotecas."),
    ("laudo", "O imóvel vizinho tem 70% de sua área coberta por vegetação nativa."),
    ("laudo", "A região é ocupada por pequenas propriedades rurais."),
])
def test_praxe_e_dado_de_outro_imovel_nao_tiram_o_verde(onde, frase):
    assert semaforo(analisar(**{onde: frase})) == "verde"


def test_valor_atualizado_da_divida_nao_muda_a_avaliacao():
    r = analisar("Valor atualizado da dívida: R$ 2.200.000,00.")
    assert r["fatos"]["avaliacao"] == 1500000.0
    assert semaforo(r) == "verde"


def test_arresto_de_outro_credor_aparece_nos_onus_e_mantem_o_alerta():
    r = analisar("Av.2 - PENHORA destes autos; Av.3 - ARRESTO em favor de Outro Credor Ltda.", sinais=["penhoras_multiplas"])
    assert r["fatos"]["onus"] == ["Penhora (Av.2, a deste processo)", "Arresto (Av.3)"]
    assert "penhoras_multiplas" in por_id(r) and semaforo(r) != "verde"


@pytest.mark.parametrize("frase", [
    "A arrematação da parte ideal de 50% do imóvel observará o disposto no art. 843 do CPC.",
    "Quem arrematar a parte ideal de 50% do imóvel será condômino, observado o art. 843 do CPC.",
    "A avaliação de 50% do imóvel, parte do executado, é de R$ 750.000,00, art. 843 do CPC.",
    "Arrematar-se-á a parte ideal de 50% do imóvel, art. 843 do CPC.",
    "Com a arrematação de 50% do imóvel, o arrematante será condômino, art. 843 do CPC.",
    "Lances sobre a parte ideal de 50% do imóvel, observado o art. 843 do CPC.",
    "Alienação em leilão da parte do executado, equivalente a 50% do imóvel, com direito de preferência do coproprietário "
    "(art. 843, § 1º, do CPC).",
    "Percentual leiloado: 50% do imóvel, com preferência ao coproprietário, art. 843 do CPC.",
    "Parte penhorada: 1/3 do imóvel, com preferência ao coproprietário, art. 843 do CPC.",
    "Do imóvel da matrícula 12.345 será alienada judicialmente, com base no art. 843 do CPC, a fração ideal de 50%.",
    "O bem levado à hasta pública consiste em 1/6 do imóvel da matrícula 12.345, devendo ser observado o direito de preferência "
    "do art. 843 do CPC.",
])
def test_venda_da_fracao_com_o_artigo_843_continua_critica(frase):
    r = analisar(frase)
    assert semaforo(r) == "vermelho"
    assert por_id(r)["fracao_ideal"]["gravidade"] == "critico"


@pytest.mark.parametrize("frase", [
    "O coproprietário poderá adquirir a parte ideal penhorada, em igualdade de condições (art. 843, § 1º, do CPC).",
    "O condômino poderá arrematar a fração ideal penhorada com preferência, art. 843, § 1º, do CPC.",
    "Recaindo a penhora sobre parte ideal, o coproprietário terá preferência, art. 843, § 1º, do CPC.",
    "A penhora recaiu sobre a parte ideal de 50% do executado, mas o imóvel será alienado por inteiro, por ser indivisível "
    "(art. 843 do CPC).",
    "Tendo em vista que a penhora recaiu sobre a parte ideal do executado, mas o bem é indivisível, o leilão será da totalidade "
    "do imóvel, art. 843 do CPC.",
    "Embora penhorada apenas a parte ideal do executado, vai a leilão o imóvel todo, art. 843 do CPC.",
])
def test_preferencia_do_coproprietario_e_venda_por_inteiro_nao_sao_criticas(frase):
    assert not [a for a in analisar(frase)["achados"] if a["gravidade"] == "critico"]


@pytest.mark.parametrize("frase, achado", [
    ("Tratando-se de fração ideal, o arrematante adquirirá 50% do imóvel em condomínio com terceiros.", "fracao_ideal"),
    ("Tratando-se de parte ideal, o leilão recairá sobre a parte ideal de 50% do imóvel.", "fracao_ideal"),
    ("Tratando-se de direitos possessórios, serão leiloados os direitos possessórios do executado sobre a gleba.",
     "direitos_possessorios"),
    ("Tratando-se de nua-propriedade, o usufruto vitalício de Maria Inventada permanecerá até sua morte.", "nua_propriedade"),
    ("Tratando-se de imóvel ocupado, informa-se que o sítio está ocupado pelo executado e sua família.", "ocupado"),
])
def test_o_que_se_afirma_depois_da_hipotese_sobre_o_mesmo_tema_aparece(frase, achado):
    r = analisar(frase)
    assert por_id(r)[achado]["gravidade"] in ("critico", "atencao")
    assert semaforo(r) != "verde"


@pytest.mark.parametrize("frase", [
    "O imóvel possui reserva legal averbada de 20% e cerca de 85% de sua área é coberta por vegetação nativa.",
    "Além da área de preservação permanente, há 70% de vegetação nativa no imóvel.",
    "O imóvel, no Estado de São Paulo, tem 80% de mata nativa.",
    "Há licença vencida para o desmatamento realizado na gleba.",
    "O desmatamento de 2 hectares necessitava de autorização, que não foi obtida.",
    "A autorização de desmatamento foi cassada e a área já estava limpa.",
])
def test_restricao_ambiental_do_proprio_imovel_no_laudo_tira_o_verde(frase):
    r = analisar(laudo=frase)
    # a vegetação nativa em grande parte da área tem regra própria; o desmatamento segue no passivo ambiental
    regra = "vegetacao_nativa" if "nativa" in frase else "passivo_ambiental"
    assert regra in por_id(r) and semaforo(r) == "amarelo"


@pytest.mark.parametrize("frase", [
    "O imóvel vizinho ao avaliando tem 70% de vegetação nativa.",
    "A propriedade vizinha ao norte tem 90% de mata nativa.",
    "O imóvel vizinho ao avaliando está ocupado por posseiros.",
    "O sítio lindeiro ao norte encontra-se ocupado por terceiros.",
    "O bairro, de padrão médio, é ocupado por famílias de renda média.",
    "A vizinhança é ocupada por famílias de classe média.",
])
def test_vegetacao_e_ocupacao_do_vizinho_nao_tiram_o_verde(frase):
    assert semaforo(analisar(laudo=frase)) == "verde"


@pytest.mark.parametrize("frase", [
    "A região é de fácil acesso e o imóvel está ocupado.",
    "O bairro é servido por ônibus e o sítio está ocupado, segundo o oficial.",
])
def test_imovel_ocupado_em_frase_que_comeca_pela_regiao(frase):
    r = analisar(frase)
    assert r["fatos"]["ocupacao"] == "ocupado" and semaforo(r) == "amarelo"


def test_arrematante_da_parte_ideal_torna_o_risco_critico():
    r = analisar("O arrematante da parte ideal de 50% do imóvel tornar-se-á condômino dos demais proprietários, art. 843 do CPC.")
    assert por_id(r)["fracao_ideal"]["gravidade"] == "critico" and semaforo(r) == "vermelho"


@pytest.mark.parametrize("frase", [
    "A penhora de 50% do imóvel, parte do executado, não impede a alienação do bem na sua totalidade (art. 843 do CPC).",
    "O arrematante da parte ideal respeitará a preferência do coproprietário, art. 843 do CPC.",
])
def test_bem_vendido_na_totalidade_e_regra_para_o_arrematante_nao_sao_criticos(frase):
    assert not [a for a in analisar(frase)["achados"] if a["gravidade"] == "critico"]


@pytest.mark.parametrize("frase, cor", [
    ("O imóvel lindeiro à direita do avaliando encontra-se ocupado por terceiros.", "verde"),
    ("O imóvel vizinho, ocupado por invasores, não interfere no avaliando.", "verde"),
    ("Ao contrário do imóvel vizinho, que está desocupado, o avaliando está ocupado por terceiros.", "amarelo"),
    ("O imóvel, vizinho ao parque municipal, está ocupado por terceiros.", "amarelo"),
])
def test_ocupacao_do_imovel_lindeiro_nao_e_a_do_avaliando(frase, cor):
    assert semaforo(analisar(laudo=frase)) == cor


@pytest.mark.parametrize("frase, cor", [
    ("A vizinhança é tranquila, estando o imóvel ocupado pelo executado.", "amarelo"),
    ("Estando o imóvel ocupado por terceiros, a desocupação caberá ao arrematante.", "verde"),
])
def test_estando_ocupado_afirma_no_fim_da_frase_e_supoe_no_comeco(frase, cor):
    assert semaforo(analisar(frase)) == cor


@pytest.mark.parametrize("frase, pendencia", [
    # o laudo fala do que custaria desmatar: é custo futuro, não infração
    ("Fd: Fator de depreciação em função de toda a área do imóvel ser composta por vegetação nativa, cujos os custos "
     "e processos para desmatamento deverão ser computados.", False),
    ("Os custos e os procedimentos para o desmatamento deverão ser considerados pelo interessado.", False),
    ("Os custos para desmatamento deverão ser computados.", False),
    # a dupla "custos e ..." não esconde o desmatamento que houve nem o processo que já existe
    ("Há custos e houve desmatamento irregular na gleba.", True),
    ("O imóvel tem custos e processos por desmatamento ilegal.", True),
    ("Há processo administrativo por desmatamento na área.", True),
    ("Há custos e processos para desmatamento realizado sem licença.", True),
])
def test_custos_e_processos_para_desmatar_nao_sao_pendencia_ambiental(frase, pendencia):
    texto = ("LAUDO DE AVALIAÇÃO\n\nImóvel rural com área de 10,00 ha, matrícula nº 12.345.\n\n" + frase
             + "\n\nValor da avaliação: R$ 100.000,00.")
    assert ("passivo_ambiental" in extrair(ler_texto(texto), "laudo").sinais) is pendencia
