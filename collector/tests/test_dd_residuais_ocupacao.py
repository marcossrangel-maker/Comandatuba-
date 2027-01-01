"""Ocupação no motor de análise: casos residuais (substantivo, "nenhum", invasão e ressalva). Textos inventados."""

import pytest

from test_dd_extrair import ler_edital
from test_dd_motor import EDITAL_LIMPO, MATRICULA_LIMPA, documento, imovel, por_id, rodar


def achado(frase):
    r = rodar(imovel(), docs=[documento("edital", EDITAL_LIMPO + frase + "\n"), documento("matricula", MATRICULA_LIMPA)])
    return por_id(r).get("ocupado", {}).get("titulo"), r["fatos"].get("ocupacao")


# -- defeitos corrigidos -------------------------------------------------------- #

OCUPADO_QUE_SUMIA = [
    "Constatou-se ocupação por posseiros.",
    "Não há benfeitorias, mas há ocupação por posseiros.",
    "Constatou-se a ocupação do imóvel por posseiros.",
    "Constatada a ocupação do imóvel.",
    "Foi constatada a ocupação do imóvel por terceiros.",
    "Há ocupação no imóvel.",
    "Há ocupação por famílias no local.",
    "Há notícia de ocupação por posseiros.",
    "A ocupação do imóvel por terceiros impede a visita.",
    "Imóvel com ocupação de terceiros.",
    "Ocupação: inquilino.",
    "Estado de ocupação: ocupado.",
    "Verificou-se a presença de posseiros no imóvel.",
    "Foram encontrados posseiros no imóvel.",
    "Na visita se constatou que o imóvel está ocupado por posseiros.",
    "O imóvel é objeto de ocupação por posseiros.",
    "Há invasão no imóvel.",
    "O imóvel sofreu invasão.",
    "Constatou-se a invasão da área por integrantes de movimento.",
    # a negação que não nega tudo
    "Nenhum dos lotes está desocupado.",
    "Nem todos os lotes estão desocupados.",
    "O imóvel não está ocupado por terceiros, mas pelo executado.",
    "O imóvel não está ocupado apenas pelo executado.",
    "Não há ocupantes, salvo o caseiro.",
]


@pytest.mark.parametrize("frase", OCUPADO_QUE_SUMIA)
def test_ocupacao_afirmada_que_sumia(frase):
    assert achado(frase) == ("O imóvel consta como ocupado", "ocupado")


@pytest.mark.parametrize("frase", [
    "Nenhum dos imóveis está ocupado por terceiros.",
    "Nenhum imóvel está ocupado.",
    "Nenhum dos lotes encontra-se ocupado.",
    "Nenhum dos lotes se encontra ocupado por posseiros.",
    "Nenhuma das glebas acha-se ocupada por terceiros.",
    "Nenhum dos bens penhorados está ocupado.",
    "Nenhuma das fazendas da matrícula nº 1.234 encontra-se ocupada.",
    "Constatou-se que nenhum dos imóveis está ocupado.",
    "Os lotes não se acham ocupados.",
    "O imóvel não está atualmente ocupado.",
    "O imóvel nunca foi ocupado.",
    "O imóvel não está locado nem ocupado.",
    "Nenhuma ocupação irregular foi verificada.",
    "Nenhuma ocupação foi constatada.",
    "Não há qualquer ocupação no imóvel.",
    "Não foi constatada a ocupação do imóvel por terceiros.",
    "Não se constatou ocupação por posseiros.",
    "Inexiste qualquer ocupação no imóvel.",
    "Não há arrendamento, benfeitoria ou ocupação.",
    "Constatou-se ausência de ocupação.",
])
def test_ocupacao_negada_que_nao_era_lida_como_tal(frase):
    titulo, fato = achado(frase)
    assert titulo is None and fato == "desocupado"


@pytest.mark.parametrize("frase", [
    "O imóvel não foi invadido.",
    "O imóvel não está alugado.",
    "Não consta que o imóvel está ocupado.",
    "Não foi constatado que o imóvel está ocupado.",
    "Há posseiros no imóvel vizinho.",
    "Há ocupação irregular no imóvel vizinho.",
    "A região sofre com ocupação irregular.",
    "Terreno situado em região ocupada por famílias.",
    "O imóvel faz divisa com área invadida.",
    "Ocupação irregular da faixa de domínio do vizinho.",
    "A área foi invadida por mato.",
])
def test_alerta_falso_de_ocupacao(frase):
    assert achado(frase) == (None, None)


def test_sem_ocupacao_definida_e_a_profissao():
    assert achado("Executado: Fulano Ficticio Pereira, solteiro, sem ocupação definida.") == (None, None)


@pytest.mark.parametrize("frase", [
    "O imóvel está desocupado, mas a casa sede está ocupada por posseiros.",
    "O imóvel está ocupado pelo executado, e o lote ao fundo não está ocupado.",
])
def test_frase_que_afirma_os_dois_estados_sai_a_confirmar(frase):
    ex = ler_edital(frase)
    assert ex.certeza_sinais.get("ocupado") == "baixa" and "ocupacao" not in ex.fatos
    assert ex.evidencias_sinais["ocupado"] and any("pontos diferentes" in a for a in ex.avisos)
    assert achado(frase)[0].startswith("A confirmar:")


def test_ocupacao_constatada_como_condicao_sai_a_confirmar():
    frase = "Constatada a ocupação por terceiros, a desocupação caberá ao arrematante."
    ex = ler_edital(frase)
    assert ex.certeza_sinais.get("ocupado") == "baixa" and "ocupacao" not in ex.fatos


# -- têm de continuar como estão ------------------------------------------------ #

@pytest.mark.parametrize("frase", [
    "O imóvel encontra-se ocupado por posseiros.",
    "O imóvel rural encontra-se ocupado pelo executado.",
    "Os lotes encontram-se ocupados por posseiros.",
    "O sítio acha-se ocupado.",
    "A gleba está ocupada.",
    "O oficial de justiça certificou que o imóvel se encontra ocupado.",
    "A vizinhança é tranquila, estando o imóvel ocupado pelo executado.",
    "Imóvel invadido.",
    "Área invadida por integrantes de movimento.",
    "Ocupação irregular por terceiros.",
    "Nenhum dos lotes está ocupado, exceto o lote 3, que está ocupado por posseiros.",
    "Nenhum interessado visitou e o imóvel está ocupado pelo executado.",
    "Nenhum bem foi vendido por estar ocupado pelo executado.",
    "Nenhum lote foi arrematado, o lote 2 está ocupado por posseiros.",
    "Todos os lotes estão desocupados, salvo o lote 1, que está ocupado por posseiros.",
    "Não há informações sobre a ocupação por terceiros.",
    "Há ocupação irregular em parte da área.",
])
def test_ocupacao_que_ja_era_lida_continua(frase):
    assert achado(frase) == ("O imóvel consta como ocupado", "ocupado")


@pytest.mark.parametrize("frase", [
    "O imóvel não está ocupado.",
    "Imóvel desocupado.",
    "Não há ocupação.",
    "Inexiste ocupação.",
    "Imóvel livre de ocupação.",
    "Não constam ocupantes.",
    "Não há a presença de posseiros.",
])
def test_desocupado_que_ja_era_lido_continua(frase):
    assert achado(frase) == (None, "desocupado")


@pytest.mark.parametrize("frase", [
    "Estando o imóvel ocupado, a desocupação correrá por conta do arrematante.",
    "Caso o imóvel esteja ocupado, a desocupação caberá ao arrematante.",
    "Caso se constate ocupação por posseiros, caberá ao arrematante a imissão.",
    "Constatada a ocupação do imóvel, caberá ao arrematante promover a desocupação.",
    "Se ocupado, a desocupação caberá ao arrematante.",
    "Se houver ocupação, a desocupação caberá ao arrematante.",
    "Havendo ocupação por terceiros, caberá ao arrematante a imissão.",
    "Em caso de ocupação por posseiros, caberá ao arrematante a imissão.",
    "Eventual ocupação por posseiros será resolvida pelo arrematante.",
    "Poderá haver invasão.",
    "A desocupação do imóvel, se ocupado, cabe ao arrematante.",
    "Cabe ao interessado verificar a existência de ocupação por posseiros.",
    "A região é ocupada por famílias.",
    "O bairro é ocupado por chácaras.",
    "O imóvel vizinho está ocupado por posseiros.",
    "Há ocupação por posseiros no imóvel vizinho.",
    "Há invasão da faixa de domínio da rodovia.",
    "Há invasão de capim na área de cultivo.",
    "Uso e ocupação do solo conforme a lei municipal.",
    "Constatou-se ocupação do solo por pastagem.",
    "Há ocupação do imóvel por pastagens e lavouras.",
    "O imóvel tem ocupação agrícola.",
    "Será devida taxa de ocupação pelo devedor fiduciante.",
    "Ocupação do executado: lavrador.",
    "Não há informações sobre a ocupação do imóvel.",
    "Não foi verificada a ocupação do imóvel.",
    "Não há notícia de ocupação por posseiros.",
    "Não há invasão no imóvel.",
])
def test_o_que_nao_e_ocupacao_do_imovel_continua_de_fora(frase):
    assert achado(frase) == (None, None)


# -- achados da revisão e frases vizinhas --------------------------------------- #

# defeito no código de antes
@pytest.mark.parametrize("frase", [
    # a falta de título ou de registro não anula a ocupação afirmada
    "O imóvel está ocupado por posseiros. Não consta ocupação averbada na matrícula.",
    # a fonte da informação não é o lugar da ocupação
    "O dono do imóvel vizinho informou que há posseiros no imóvel.",
    "Há ocupação por posseiros, segundo os vizinhos.",
    "Há ocupação por posseiros segundo os confrontantes do imóvel.",
    # bairro ou região no começo da frase
    "No bairro Exemplo foi constatada a ocupação do imóvel por posseiros.",
    "No município de Exemplo há ocupação do imóvel por posseiros.",
    "No bairro Exemplo há ocupação por posseiros da gleba penhorada.",
    "Na região do Bairro Exemplo foi constatada a ocupação do imóvel por terceiros.",
    "A cidade é pequena e foram encontrados invasores na gleba.",
    # o desfecho no passado também é fato
    "Constatada a invasão do imóvel, a imissão na posse foi suspensa.",
    "Constatada a ocupação do imóvel por posseiros, as providências de retirada já foram tomadas.",
    "Constatada a ocupação do imóvel por posseiros, a desocupação foi determinada pelo juízo.",
    "Verificada a invasão da área, a imissão na posse ficou suspensa.",
    "Constatada a ocupação em 10/05/2020, a desocupação caberá ao arrematante.",
    # vizinhança e vizinhos não são o imóvel vizinho
    "Imóvel sem vizinhos, ocupado pelo executado.",
    "Sítio com vizinhos, ocupado pelo caseiro.",
    "Fazenda com confrontantes conhecidos e ocupada por posseiros.",
    # a frase cita o vizinho e volta ao próprio imóvel
    "O imóvel vizinho é tranquilo e o penhorado está ocupado por posseiros.",
    "O imóvel confronta com fazenda vizinha e foi invadido.",
    "A fazenda vizinha é produtiva e a penhorada está ocupada por posseiros.",
    "O imóvel tem acesso pela fazenda vizinha e está ocupado pelo executado.",
    # uso do solo com ocupante nomeado
    "A área está ocupada por edificação onde funciona a Cooperativa Exemplar.",
    # ressalva vazia e ressalva de alguém
    "O imóvel não está ocupado, exceto a casa sede, onde mora o caseiro.",
    "Não há ocupantes, exceto a família do executado.",
    "Não está ocupado, salvo pelo executado.",
    "Não há ocupantes, salvo Fulano Ficticio Pereira.",
    "Não há ocupantes, exceto animais do arrendatário.",
    # índice urbanístico, lotação e profissão
    "Imóvel com ocupação de longa data por posseiros.",
    "Imóvel com ocupação de famílias.",
    "Imóvel com ocupação antrópica por posseiros.",
    "Imóvel com ocupação de caseiro.",
    "O imóvel possui ocupação consolidada por famílias.",
    # situação processual da parte
    "Ocupação: executado.",
    # cláusula de praxe, proibição e isenção
    "A ocupação do imóvel por posseiros não é recente.",
    "A ação visa reaver o imóvel, pois há ocupação por posseiros.",
    "O executado não impediu a ocupação do imóvel por posseiros.",
    # invasão resolvida ou feita por construção
    "Houve invasão do imóvel por posseiros em 2019.",
    "Há invasão da área pelo vizinho.",
    # artigo, número e família antes de "posseiros"
    "Há um posseiro no imóvel.",
    "Há dois posseiros residindo no imóvel.",
    "Existe uma família de posseiros no imóvel.",
    "Ocupação urbana irregular por famílias no imóvel.",
    "Ocupação rural consolidada por posseiros.",
    "Ocupação por famílias da região.",
    "Constatou-se invasão por moradores do bairro.",
    "Há vários invasores no imóvel.",
    "Há 3 posseiros no imóvel.",
    "Há um grupo de invasores na área.",
    "Constatou-se a presença de uma família de posseiros no imóvel.",
    "Foram encontrados dois ocupantes no imóvel.",
    # outras vizinhas
    "Não há ocupantes além do executado.",
    "O imóvel não está ocupado, a não ser pelo caseiro.",
    "Não há ocupação por terceiros, salvo a do executado.",
    "Imóvel com ocupação de 3 famílias.",
    "Imóvel com ocupação de agricultor.",
    "Há ocupação não permitida no imóvel.",
    "Há ocupação por posseiros e isso não autoriza a desistência.",
    "O oficial não conseguiu evitar a invasão do imóvel por terceiros.",
    "Situação: posseiros.",
    "Há ocupação por posseiros no município de Exemplo.",
    "Foram localizados um posseiro e sua família no imóvel.",
    "O imóvel possui dois moradores.",
    "Constatada a ocupação por posseiros, a desocupação está em andamento.",
    "Há ocupação antiga por gente estranha no imóvel.",
    "Ocupação do imóvel por posseiros, conforme auto de constatação.",
    "Há outros posseiros no imóvel.",
    "Não há posseiros, mas o imóvel está ocupado pelo executado.",
    "O imóvel não está ocupado pelo executado e sim por terceiros.",
    "Há cerca de dez famílias de posseiros ocupando a área.",
    "Constatou o oficial que no imóvel reside um caseiro e há dois ocupantes.",
])
def test_revisao_ocupado_corrigido(frase):
    assert achado(frase) == ("O imóvel consta como ocupado", "ocupado")


# defeito no código de antes
@pytest.mark.parametrize("frase", [
    # "nenhum ocupante" que supõe ocupantes
    "Nenhum ocupante se identificou ao oficial.",
    "Nenhum posseiro concordou em sair do imóvel.",
    "Nenhum ocupante do imóvel aceitou receber a intimação.",
    "Nenhum ocupante apresentou contrato de arrendamento.",
    "Nenhum invasor foi identificado pelo nome.",
    "Nenhuma ocupação foi regularizada.",
    "Não foi identificado ocupante com título.",
    "Nenhum morador soube informar o nome do proprietário.",
    "Nenhum morador do imóvel quis se identificar.",
    "Nenhum dos ocupantes possui contrato.",
    "Não há ocupantes com título registrado.",
    "Não há posseiros com justo título.",
    "Não há ocupantes autorizados.",
    "Nenhum dos posseiros aceitou acordo.",
    "Nenhum lote ocupado por posseiros foi arrematado.",
    "Nenhum dos lotes penhorados e ocupados por posseiros foi vendido.",
    # bairro, região, cidade e via pública depois do termo
    "Há posseiros na região do imóvel.",
    # "constatado que", oficial e data: fato, e não condição
    "Verificada a ocupação por terceiros, as despesas serão do arrematante.",
    "Constatada a presença de posseiros no imóvel, a desocupação caberá ao arrematante.",
    # cláusula de praxe, proibição e isenção
    "A invasão do imóvel por terceiros não é motivo para desistência.",
    "A ocupação do imóvel por terceiros não enseja a anulação da arrematação.",
    # invasão resolvida ou feita por construção
    "Houve invasão por posseiros, já retirados, e o imóvel está livre.",
    "Houve ocupação por posseiros, que já foram retirados do imóvel.",
    # outras vizinhas
    "Não há outros ocupantes no imóvel.",
    "Nenhum invasor aceitou sair.",
    "O lote 1 foi invadido e o lote 2 já foi desocupado.",
    "Ocorrendo invasão do imóvel por terceiros, caberá ao arrematante a retomada.",
])
def test_revisao_a_confirmar_corrigido(frase):
    titulo, fato = achado(frase)
    assert titulo and titulo.startswith("A confirmar:") and fato is None


# defeito no código de antes
@pytest.mark.parametrize("frase", [
    # a vírgula depois de "não está locado" fecha a negação
    "O imóvel não está locado, arrendado ou ocupado.",
    "O imóvel não está locado, nem arrendado, nem ocupado.",
    "O imóvel não está invadido, locado, nem ocupado por terceiros.",
    "O imóvel não está arrendado, ocupado nem cedido a terceiros.",
    # "nenhum ocupante" que supõe ocupantes
    "Nenhum ocupante foi encontrado no imóvel.",
    "Nenhum ocupante no imóvel.",
    "Nenhum posseiro foi localizado na área.",
    "Nenhuma ocupação.",
    "Nenhuma ocupação por terceiros foi constatada.",
    "Nenhum invasor foi identificado no imóvel.",
    "Não foi identificado ocupante no imóvel.",
    "Nenhum ocupante há no imóvel.",
    # "nenhum" que alcançava por cima do verbo
    "Nenhum imóvel da Fazenda Exemplo está ocupado.",
    "Nenhum dos lotes é ocupado por terceiros.",
    "Nenhum lote ocupado.",
    "Nenhum imóvel ocupado foi identificado.",
    # invasão resolvida ou feita por construção
    "O imóvel foi invadido em 2010, tendo sido posteriormente desocupado.",
    # artigo, número e família antes de "posseiros"
    "Não há um posseiro sequer no imóvel.",
    # a matrícula não diz quem está no imóvel
    "Não há, no imóvel, ocupação por posseiros.",
    # outras vizinhas
    "Nenhum imóvel está ocupado e foi avaliado em R$ 100.000,00.",
    "Nenhum imóvel do devedor está ocupado.",
    "Nenhum lote da Fazenda Vale Exemplo está ocupado.",
    "Nenhum imóvel do possuidor encontra-se ocupado.",
    "Nenhum lote rural ou urbano está ocupado.",
    "Nenhum dos lotes de interesse social está ocupado.",
    "Nenhum imóvel está de fato ocupado.",
    "Não há contrato de locação nem ocupantes.",
])
def test_revisao_desocupado_corrigido(frase):
    assert achado(frase) == (None, "desocupado")


# defeito no código de antes
@pytest.mark.parametrize("frase", [
    # bairro, região, cidade e via pública depois do termo
    "Há posseiros na região.",
    "Há invasores no bairro vizinho.",
    "Há ocupação irregular no bairro.",
    "Há ocupação irregular na região do imóvel.",
    "Há posseiros às margens da via pública.",
    "Há posseiros na faixa de domínio da rodovia.",
    "Há posseiros na fazenda vizinha ao avaliando.",
    "Há posseiros na área do vizinho.",
    "Há invasores na gleba lindeira.",
    # a fonte da informação não é o lugar da ocupação
    "Segundo o oficial, há posseiros no imóvel vizinho.",
    "O vizinho informou que há posseiros no imóvel lindeiro.",
    # bairro ou região no começo da frase
    "Na região há ocupação irregular.",
    "Na região há posseiros.",
    "A região tem ocupação irregular por famílias.",
    "Na vizinhança existem invasores.",
    # "constatado que", oficial e data: fato, e não condição
    "Constatando-se que o imóvel está ocupado, a desocupação caberá ao arrematante.",
    "Encontrado o imóvel ocupado, caberá ao arrematante a desocupação.",
    # "nenhum" que alcançava por cima do verbo
    "Nenhum dos imóveis possui benfeitorias ocupadas por posseiros.",
    # vizinhança e vizinhos não são o imóvel vizinho
    "A casa vizinha está ocupada por posseiros.",
    # a frase cita o vizinho e volta ao próprio imóvel
    "O imóvel vizinho ao penhorado está ocupado por posseiros.",
    # outras vizinhas
    "Há posseiros na região, e não no imóvel.",
    "Há posseiros na fazenda vizinha, na área de divisa.",
    "Constatada a ocupação do imóvel, a desocupação está a cargo do arrematante.",
])
def test_revisao_sem_estado_corrigido(frase):
    assert achado(frase) == (None, None)


# já era assim no código de antes
@pytest.mark.parametrize("frase", [
    # a vírgula depois de "não está locado" fecha a negação
    "O imóvel não está arrendado, ocupado por posseiros.",
    "O imóvel não está locado, ocupado pelo executado.",
    "O imóvel não foi arrendado, ocupado por posseiros desde 2010.",
    "Imóvel não locado, ocupado pelo proprietário.",
    "Imóvel não alugado, ocupado.",
    "O imóvel não está locado, ocupada a casa sede pelo executado.",
    "O imóvel não está arrendado, e sim ocupado por posseiros.",
    "Imóvel não locado, mas ocupado pelo executado.",
    "O imóvel não foi invadido, está ocupado pelo proprietário.",
    # a falta de título ou de registro não anula a ocupação afirmada
    "O imóvel está ocupado por posseiros. Nenhum ocupante se identificou ao oficial.",
    "O imóvel está ocupado pelo executado. Nenhum morador quis assinar a certidão.",
    "O imóvel está ocupado por posseiros. Nenhuma ocupação foi autorizada pelo proprietário.",
    "O imóvel está ocupado pelo executado. Não há contrato de arrendamento ou ocupação registrado.",
    # bairro, região, cidade e via pública depois do termo
    "Há posseiros na região do imóvel, inclusive dentro da área penhorada.",
    "Há posseiros no bairro e dentro do imóvel.",
    "Há posseiros às margens da via pública e no imóvel.",
    "Há invasores oriundos do bairro vizinho no imóvel.",
    "Há ocupantes da região dentro do imóvel.",
    "Há moradores da cidade vivendo no imóvel.",
    "Há moradores no Bairro Exemplo, matrícula 1.234.",
    "Há ocupantes (família do executado) no Bairro Exemplo.",
    "Há moradores cadastrados na prefeitura do município.",
    # a fonte da informação não é o lugar da ocupação
    "Há posseiros conforme informação do vizinho.",
    "Há invasores segundo relato do confrontante.",
    "Há posseiros segundo informações colhidas na vizinhança.",
    "Existem invasores com base em relatos da vizinhança.",
    "Há ocupação irregular segundo o dono do imóvel vizinho.",
    "O vizinho informou que há posseiros no imóvel.",
    "Segundo o dono do imóvel vizinho, há posseiros no local.",
    "Há posseiros conforme relatado na vizinhança.",
    # bairro ou região no começo da frase
    "A região é servida por asfalto e há posseiros no local.",
    "A região é boa e há posseiros no imóvel.",
    "Na cidade de Exemplo há posseiros no imóvel.",
    # "constatado que", oficial e data: fato, e não condição
    "Constatado que o imóvel está ocupado por posseiros, a desocupação caberá ao arrematante.",
    "Verificado que o imóvel encontra-se ocupado pelo executado, caberá ao arrematante a imissão na posse.",
    "Certificado pelo oficial que o imóvel está ocupado por posseiros, as despesas de desocupação serão do arrematante.",
    "Encontrado o imóvel ocupado pelo executado em 10/05/2020, a desocupação caberá ao arrematante.",
    "Constatado pelo oficial de justiça que há posseiros no imóvel, a desocupação caberá ao arrematante.",
    # "nenhum" que alcançava por cima do verbo
    "Nenhum lote possui licença ambiental vigente e ocupado por posseiros está o lote 2.",
    # vizinhança e vizinhos não são o imóvel vizinho
    "Casa em vizinhança tranquila ocupada pelo executado.",
    "Chácara com vizinhança tranquila ocupada pelo caseiro.",
    # uso do solo com ocupante nomeado
    "Imóvel ocupado com lavoura de cana da Usina Exemplo S.A.",
    "Área ocupada com soja por Fulano Ficticio Pereira.",
    "Área ocupada com soja pelo Sr. Fulano Ficticio Pereira.",
    # ressalva vazia e ressalva de alguém
    "Nenhum lote está ocupado, com exceção do lote 3.",
    # situação processual da parte
    "Situação: ocupado.",
    # invasão resolvida ou feita por construção
    "Há posseiros no imóvel, já notificados.",
    "O imóvel sofreu invasão em 2005 e continua ocupado por posseiros.",
    # artigo, número e família antes de "posseiros"
    "Ocupação irregular por famílias do bairro vizinho.",
    # outras vizinhas
    "Há posseiros no imóvel, já determinada a retirada.",
    "Há posseiros no imóvel, que já deveriam ter sido retirados.",
    "Há posseiros no lote 2, já desocupado o lote 1.",
    "Há posseiros no imóvel, o que não é motivo para desistência.",
    "Há invasores na propriedade.",
    "Imóvel rural com posseiros, no Bairro Exemplo, município de Exemplo.",
    "O imóvel está ocupado por posseiros, e a fazenda vizinha está desocupada.",
    "Nenhum ocupante foi encontrado, mas há sinais de ocupação por terceiros.",
    "Há posseiros na faixa de domínio e em parte do imóvel.",
    "O Município informou que há ocupação irregular na gleba.",
])
def test_revisao_ocupado_continua(frase):
    assert achado(frase) == ("O imóvel consta como ocupado", "ocupado")


# já era assim no código de antes
@pytest.mark.parametrize("frase", [
    # a falta de título ou de registro não anula a ocupação afirmada
    "O imóvel está desocupado. Nenhum ocupante se identificou ao oficial.",
    # ressalva vazia e ressalva de alguém
    "Não está ocupado, salvo engano.",
    "Imóvel não ocupado, salvo melhor juízo.",
    "Não há ocupantes no imóvel, salvo informação em contrário.",
    "O imóvel não está ocupado, sendo por conta do arrematante as despesas, exceto as de condomínio.",
    "O imóvel não está ocupado, e a venda é por conta do arrematante, salvo pelos tributos.",
    "Não há ocupantes, exceto animais.",
    "O imóvel não está ocupado, mas por cautela recomenda-se a visita.",
    "Não há ocupantes, salvo disposição em contrário.",
    "O imóvel não está ocupado, salvo prova em contrário.",
    "Não há ocupantes no imóvel, exceto gado.",
    # invasão resolvida ou feita por construção
    "O imóvel sofreu invasão em 2005, já desocupado por ordem judicial.",
    # a matrícula não diz quem está no imóvel
    "Não há ocupação no imóvel da matrícula 1.234.",
    "Não há ocupantes, conforme certidão do oficial de justiça.",
    # outras vizinhas
    "Não há ocupantes no imóvel nem contrato de arrendamento.",
    "O imóvel não está mais ocupado.",
    "Não há posseiros, invasores ou ocupantes no imóvel.",
    "Não há ocupantes ou contrato de locação.",
    "Imóvel sem ocupantes, no Bairro Exemplo.",
    "Não há moradores no imóvel, apenas benfeitorias antigas.",
    "O imóvel não está ocupado, mas não há garantia de conservação.",
    "Não há ocupantes, mas o imóvel vizinho está ocupado por posseiros.",
    "Não há ocupantes, mas a cerca está danificada.",
])
def test_revisao_desocupado_continua(frase):
    assert achado(frase) == (None, "desocupado")


# já era assim no código de antes
@pytest.mark.parametrize("frase", [
    # a vírgula depois de "não está locado" fecha a negação
    "O imóvel não está locado, ocupado ou invadido.",
    # bairro ou região no começo da frase
    "O bairro possui invasões.",
    "A região do imóvel sofre com invasões.",
    # "constatado que", oficial e data: fato, e não condição
    "Constatada a ocupação do imóvel, a desocupação caberá ao arrematante.",
    # vizinhança e vizinhos não são o imóvel vizinho
    "O imóvel do vizinho está ocupado por posseiros.",
    # uso do solo com ocupante nomeado
    "A área é ocupada por pastagem formada por braquiária.",
    "Área ocupada por lavoura de soja e milho.",
    "Área ocupada por pastagem em 50 por cento da gleba.",
    "Área ocupada por mata em pelo menos 20% do total.",
    "Imóvel ocupado com plantação de eucalipto.",
    "A área é ocupada por benfeitorias e pastagem, próxima a uma usina.",
    # índice urbanístico, lotação e profissão
    "Galpão com ocupação máxima de 50% do terreno.",
    "Terreno com ocupação permitida de 50%.",
    "Zoneamento com ocupação de baixa densidade.",
    "Pousada com ocupação média de 80%.",
    "Imóvel com ocupação antrópica consolidada desde 2008.",
    "O imóvel possui ocupação predominantemente agrícola.",
    "O executado tem ocupação de lavrador.",
    "Fulano Ficticio Pereira, com ocupação de lavrador, devedor.",
    "Lote com ocupação mínima de 20%.",
    "O devedor possui ocupação de motorista.",
    "Hotel com ocupação de 80%.",
    "Área com ocupação residencial permitida.",
    # situação processual da parte
    "Situação: executado revel.",
    "Status: executado citado por edital.",
    "Situação: executada em recuperação judicial.",
    "Situação: herdeiros habilitados no processo.",
    # cláusula de praxe, proibição e isenção
    "O leiloeiro não responde por invasão do imóvel por terceiros após o leilão.",
    "O vendedor não responde por invasões por terceiros.",
    "É proibida a ocupação do imóvel por terceiros.",
    "O depositário deve impedir a ocupação do imóvel por terceiros.",
    "Seguro contra invasão por terceiros.",
    "Qualquer ocupação por posseiros é de responsabilidade do arrematante.",
    "O arrematante assume o imóvel com ocupação, se houver.",
    "É vedada a invasão da área por terceiros.",
    "O comodatário deverá evitar a ocupação do imóvel por posseiros.",
    "O leiloeiro não se responsabiliza por ocupação do imóvel por terceiros.",
    "O banco não responde pela ocupação do imóvel por terceiros.",
    "Quaisquer ocupações por terceiros correm por conta do arrematante.",
    # invasão resolvida ou feita por construção
    "Há invasão da rua pelo muro.",
    "Há invasão da estrada municipal pela cerca.",
    "A construção tem invasão do recuo.",
    "Há invasão da calçada pela construção.",
    "Há invasão da via pública pelo muro do imóvel.",
    # a matrícula não diz quem está no imóvel
    "Não há contrato de arrendamento ou ocupação registrado na matrícula.",
    "Não consta na matrícula ocupação por posseiros.",
    "Não há, na matrícula, ocupação averbada.",
    "Não consta na matrícula qualquer ocupação.",
    "Nenhuma ocupação averbada na matrícula.",
    "Não há averbação de ocupação na matrícula.",
    "Não há registro de ocupação por posseiros na matrícula.",
    # outras vizinhas
    "No bairro Exemplo há ocupação por chácaras.",
    "Executada, casada, com ocupação de professora.",
    "O arrematante verificará a existência de ocupantes no imóvel.",
    "O edital proíbe a ocupação do imóvel por terceiros.",
    "Os vizinhos do imóvel são moradores antigos.",
    "O município é servido por rodovia e tem população de 20 mil moradores.",
    "A cidade conta com 20.000 moradores.",
    "Bairro com poucos moradores.",
    "Sítio em bairro tranquilo, com vizinhos moradores.",
    "Cabe ao arrematante a retirada de ocupantes do imóvel.",
    "Não cabe ao leiloeiro evitar a invasão do imóvel por terceiros.",
    "O comprador declara ciência de que o imóvel pode ter ocupantes.",
    "O comprador fica exposto a disputas com outros ocupantes.",
    "O oficial certificou que nenhum morador do local conhece o executado.",
])
def test_revisao_sem_estado_continua(frase):
    assert achado(frase) == (None, None)
