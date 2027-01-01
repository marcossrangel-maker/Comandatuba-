"""Detector de ocupação do anúncio: casos residuais (sujeito composto, "nenhum", substantivo e invasão). Textos inventados."""

import pytest

from garimpo import texto as tx

# -- defeitos corrigidos -------------------------------------------------------- #


@pytest.mark.parametrize("frase", [
    "O imóvel rural encontra-se ocupado pelo executado.",
    "O imóvel rural encontra-se ocupado por posseiros.",
    "O imóvel penhorado encontra-se ocupado.",
    "O imóvel em questão encontra-se ocupado.",
    "O imóvel, situado no Bairro Exemplo, encontra-se ocupado.",
    "O imóvel rural se encontra ocupado pelo executado.",
    "Os lotes encontram-se ocupados por posseiros.",
    "Os lotes acham-se ocupados.",
    "As glebas encontram-se ocupadas por famílias.",
    "Os imóveis encontravam-se ocupados por posseiros.",
    "Na vistoria constatou-se que o imóvel está ocupado por posseiros.",
    "Constatou-se que o imóvel está ocupado.",
    "Verificou-se que o imóvel está ocupado pelo executado.",
    "Apurou-se que o sítio está ocupado por terceiros.",
    "Certificou-se que o imóvel está ocupado.",
    "Na visita se constatou que o imóvel está ocupado por posseiros.",
    "Quando da vistoria o imóvel estava ocupado pelo executado.",
    "Vende-se imóvel ocupado.",
    "Tratando-se de imóvel rural, o bem encontra-se ocupado por posseiros.",
    "A vizinhança é tranquila, estando o imóvel ocupado pelo executado.",
    "Constatou-se ocupação por posseiros.",
    "Constatou-se a ocupação do imóvel por terceiros.",
    "Constatada a ocupação do imóvel.",
    "Há ocupação no imóvel.",
    "Ocupação por posseiros.",
    "Verificou-se ocupação irregular por terceiros.",
    "Imóvel com ocupação de terceiros.",
    "Ocupação: inquilino.",
    "Foram encontrados posseiros no imóvel.",
    "O imóvel rural encontra-se invadido por terceiros.",
    "Há invasão no imóvel.",
    "Houve invasão por integrantes de movimento.",
    "Nenhum dos lotes está desocupado.",
    "Nem todos os lotes estão desocupados.",
    "O imóvel não está ocupado por terceiros, mas pelo executado.",
    "Não há ocupantes, salvo o caseiro.",
])
def test_ocupado_que_o_detector_nao_via(frase):
    assert tx.detectar_ocupacao(frase) == "ocupado"


@pytest.mark.parametrize("frase", [
    "Nenhum dos imóveis está ocupado por terceiros.",
    "Nenhum imóvel está ocupado.",
    "Nenhum dos 3 lotes está ocupado.",
    "Nenhum dos lotes encontra-se ocupado.",
    "Nenhuma das glebas está ocupada.",
    "Nenhum deles está ocupado.",
    "Constatou-se que nenhum dos imóveis está ocupado.",
    "Constatou-se que o imóvel rural encontra-se desocupado.",
    "Os lotes encontram-se desocupados.",
    "Os lotes não se acham ocupados.",
    "O imóvel não estava ocupado.",
    "O imóvel não está atualmente ocupado.",
    "O imóvel nunca foi ocupado.",
    "O imóvel não está locado nem ocupado.",
    "Não há qualquer ocupação no imóvel.",
    "Não há, no imóvel, ocupação por posseiros.",
    "Não foi constatada a ocupação do imóvel por terceiros.",
    "Não se verificou ocupação irregular.",
    "Não consta ocupação.",
    "Imóvel sem qualquer ocupação.",
    "Nenhuma ocupação foi constatada.",
    "Nenhuma ocupação irregular foi verificada.",
    "Nenhum ocupante foi encontrado no imóvel.",
])
def test_desocupado_que_o_detector_nao_via(frase):
    assert tx.detectar_ocupacao(frase) == "desocupado"


@pytest.mark.parametrize("frase", [
    "O imóvel não foi invadido.",
    "O imóvel não está alugado.",
    "Não consta que o imóvel está ocupado.",
    "A região é ocupada por famílias.",
    "Região ocupada por famílias.",
    "O bairro é ocupado por chácaras.",
    "Sítio em bairro ocupado por chácaras.",
    "Sítio em bairro residencial, ocupado por casas de alto padrão.",
    "A região sofre com ocupação irregular.",
    "O imóvel vizinho está ocupado por posseiros.",
    "O imóvel lindeiro está ocupado por terceiros.",
    "A área vizinha foi invadida.",
    "Há posseiros no imóvel vizinho.",
    "O imóvel confronta com área ocupada por posseiros.",
    "Ocupação irregular da faixa de domínio do vizinho.",
    "A área é ocupada por pastagem.",
    "Área de 10 ha ocupada com lavoura de milho.",
    "Executado solteiro, sem ocupação definida.",
])
def test_alerta_falso_do_detector(frase):
    assert tx.detectar_ocupacao(frase) is None


# -- têm de continuar como estão ------------------------------------------------ #

@pytest.mark.parametrize("frase, esperado", [
    ("O imóvel encontra-se ocupado por posseiros.", "ocupado"),
    ("Os imóveis encontram-se ocupados.", "ocupado"),
    ("Imóvel invadido.", "ocupado"),
    ("Área invadida por integrantes de movimento.", "ocupado"),
    ("O imóvel vizinho ao parque está ocupado por posseiros.", "ocupado"),
    ("O imóvel e a área vizinha estão ocupados por posseiros.", "ocupado"),
    ("Fazenda na região ocupada por posseiros.", "ocupado"),
    ("Sítio no Bairro Exemplo ocupado pelo executado.", "ocupado"),
    ("Sítio Exemplo Município Cidade Exemplo Ocupado Lance R$ 100.000,00", "ocupado"),
    ("O imóvel está ocupado por lavoura explorada por terceiros.", "ocupado"),
    ("Nenhum dos lotes está ocupado, exceto o lote 3, que está ocupado por posseiros.", "ocupado"),
    ("Nenhum lote foi vendido e o lote 1 está ocupado por posseiros.", "ocupado"),
    ("Todos os lotes estão desocupados, salvo o lote 1, que está ocupado por posseiros.", "ocupado"),
    ("Desocupação por conta do arrematante.", "ocupado"),
    ("Imóvel desocupado.", "desocupado"),
    ("O imóvel não está ocupado.", "desocupado"),
    ("Não há ocupação.", "desocupado"),
    ("Imóvel livre de ocupação.", "desocupado"),
    ("Inexiste ocupação.", "desocupado"),
    ("Estando o imóvel ocupado, a desocupação correrá por conta do arrematante.", None),
    ("Estando o imóvel rural ocupado por terceiros, a desocupação correrá por conta do arrematante.", None),
    ("A venda é no estado, e, estando o imóvel ocupado por terceiros, a desocupação caberá ao arrematante.", None),
    ("Caso o imóvel esteja ocupado, a desocupação caberá ao arrematante.", None),
    ("Caso o imóvel rural encontre-se ocupado, a desocupação caberá ao arrematante.", None),
    ("Caso se constate ocupação por posseiros, caberá ao arrematante a imissão.", None),
    ("Constatada a ocupação do imóvel, caberá ao arrematante promover a desocupação.", None),
    ("Constatando-se ocupação por terceiros, caberá ao arrematante a imissão.", None),
    ("Tratando-se de imóvel ocupado, a desocupação caberá ao arrematante.", None),
    ("Em se tratando de imóvel ocupado, a desocupação caberá ao arrematante.", None),
    ("Se ocupado, a desocupação caberá ao arrematante.", None),
    ("Se o imóvel encontra-se ocupado, a desocupação caberá ao arrematante.", None),
    ("Não consta dos autos se o imóvel encontra-se ocupado.", None),
    ("Havendo ocupação por posseiros, caberá ao arrematante a imissão.", None),
    ("Em caso de invasão, caberá ao arrematante a imissão.", None),
    ("A desocupação do imóvel, se ocupado, cabe ao arrematante.", None),
    ("Cabe ao interessado verificar a existência de ocupação por posseiros.", None),
    ("Uso e ocupação do solo conforme a lei municipal.", None),
    ("Constatou-se ocupação do solo por pastagem.", None),
    ("Há ocupação por lavoura de cana.", None),
    ("Taxa de ocupação de 50%.", None),
    ("O valor da taxa de ocupação do imóvel pelo devedor é de 1%.", None),
    ("Profissão/ocupação do executado: lavrador.", None),
    ("Não há informações sobre a ocupação do imóvel.", None),
    ("Não há invasão no imóvel.", None),
    ("Há invasão de capim na área de cultivo.", None),
])
def test_o_que_o_detector_ja_acertava_continua(frase, esperado):
    assert tx.detectar_ocupacao(frase) == esperado


# -- achados da revisão e frases vizinhas --------------------------------------- #

# defeito no código de antes
@pytest.mark.parametrize("frase", [
    # a fonte da informação não é o lugar da ocupação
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
    "A ocupação do imóvel por terceiros impede a visita.",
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
    assert tx.detectar_ocupacao(frase) == "ocupado"


# defeito no código de antes
@pytest.mark.parametrize("frase", [
    # a vírgula depois de "não está locado" fecha a negação
    "O imóvel não está locado, arrendado ou ocupado.",
    "O imóvel não está locado, nem arrendado, nem ocupado.",
    "O imóvel não está invadido, locado, nem ocupado por terceiros.",
    "O imóvel não está locado, ocupado ou invadido.",
    "O imóvel não está arrendado, ocupado nem cedido a terceiros.",
    # "nenhum ocupante" que supõe ocupantes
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
    # outras vizinhas
    "Nenhum imóvel está ocupado e foi avaliado em R$ 100.000,00.",
    "Nenhum imóvel do devedor está ocupado.",
    "Nenhum lote da Fazenda Vale Exemplo está ocupado.",
    "Nenhum imóvel do possuidor encontra-se ocupado.",
    "Nenhum lote rural ou urbano está ocupado.",
    "Nenhum dos lotes de interesse social está ocupado.",
    "Nenhum imóvel está de fato ocupado.",
    "Não há contrato de locação nem ocupantes.",
    "Não há ocupantes, mas o imóvel vizinho está ocupado por posseiros.",
])
def test_revisao_desocupado_corrigido(frase):
    assert tx.detectar_ocupacao(frase) == "desocupado"


# defeito no código de antes
@pytest.mark.parametrize("frase", [
    # "nenhum ocupante" que supõe ocupantes
    "Não há ocupantes com título registrado.",
    "Não há posseiros com justo título.",
    "Não há ocupantes autorizados.",
    "Nenhum lote ocupado por posseiros foi arrematado.",
    "Nenhum dos lotes penhorados e ocupados por posseiros foi vendido.",
    # bairro, região, cidade e via pública depois do termo
    "Há posseiros na região.",
    "Há posseiros na região do imóvel.",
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
    "Verificada a ocupação por terceiros, as despesas serão do arrematante.",
    "Encontrado o imóvel ocupado, caberá ao arrematante a desocupação.",
    # "nenhum" que alcançava por cima do verbo
    "Nenhum dos imóveis possui benfeitorias ocupadas por posseiros.",
    # vizinhança e vizinhos não são o imóvel vizinho
    "A casa vizinha está ocupada por posseiros.",
    "O imóvel do vizinho está ocupado por posseiros.",
    # a frase cita o vizinho e volta ao próprio imóvel
    "O imóvel vizinho ao penhorado está ocupado por posseiros.",
    # uso do solo com ocupante nomeado
    "A área é ocupada por pastagem formada por braquiária.",
    "Área ocupada por lavoura de soja e milho.",
    "Área ocupada por pastagem em 50 por cento da gleba.",
    "Área ocupada por mata em pelo menos 20% do total.",
    "Imóvel ocupado com plantação de eucalipto.",
    "A área é ocupada por benfeitorias e pastagem, próxima a uma usina.",
    # outras vizinhas
    "Há posseiros na região, e não no imóvel.",
    "Há posseiros na fazenda vizinha, na área de divisa.",
    "Constatada a ocupação do imóvel, a desocupação está a cargo do arrematante.",
])
def test_revisao_sem_estado_corrigido(frase):
    assert tx.detectar_ocupacao(frase) is None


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
    "O imóvel está ocupado por posseiros. Não consta ocupação averbada na matrícula.",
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
    "O dono do imóvel vizinho informou que há posseiros no imóvel.",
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
    "Imóvel sem vizinhos, ocupado pelo executado.",
    "Sítio com vizinhos, ocupado pelo caseiro.",
    "Fazenda com confrontantes conhecidos e ocupada por posseiros.",
    # a frase cita o vizinho e volta ao próprio imóvel
    "O imóvel vizinho é tranquilo e o penhorado está ocupado por posseiros.",
    "O imóvel confronta com fazenda vizinha e foi invadido.",
    "A fazenda vizinha é produtiva e a penhorada está ocupada por posseiros.",
    "O imóvel tem acesso pela fazenda vizinha e está ocupado pelo executado.",
    # uso do solo com ocupante nomeado
    "Imóvel ocupado com lavoura de cana da Usina Exemplo S.A.",
    "Área ocupada com soja por Fulano Ficticio Pereira.",
    "Área ocupada com soja pelo Sr. Fulano Ficticio Pereira.",
    "A área está ocupada por edificação onde funciona a Cooperativa Exemplar.",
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
    assert tx.detectar_ocupacao(frase) == "ocupado"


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
    "Não há ocupantes, mas a cerca está danificada.",
])
def test_revisao_desocupado_continua(frase):
    assert tx.detectar_ocupacao(frase) == "desocupado"


# já era assim no código de antes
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
    "Nenhum dos posseiros aceitou acordo.",
    # bairro ou região no começo da frase
    "O bairro possui invasões.",
    "A região do imóvel sofre com invasões.",
    # "constatado que", oficial e data: fato, e não condição
    "Constatada a ocupação do imóvel, a desocupação caberá ao arrematante.",
    "Constatando-se que o imóvel está ocupado, a desocupação caberá ao arrematante.",
    "Constatada a presença de posseiros no imóvel, a desocupação caberá ao arrematante.",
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
    "A invasão do imóvel por terceiros não é motivo para desistência.",
    "Qualquer ocupação por posseiros é de responsabilidade do arrematante.",
    "O arrematante assume o imóvel com ocupação, se houver.",
    "É vedada a invasão da área por terceiros.",
    "O comodatário deverá evitar a ocupação do imóvel por posseiros.",
    "O leiloeiro não se responsabiliza por ocupação do imóvel por terceiros.",
    "O banco não responde pela ocupação do imóvel por terceiros.",
    "Quaisquer ocupações por terceiros correm por conta do arrematante.",
    "A ocupação do imóvel por terceiros não enseja a anulação da arrematação.",
    # invasão resolvida ou feita por construção
    "Houve invasão por posseiros, já retirados, e o imóvel está livre.",
    "Há invasão da rua pelo muro.",
    "Há invasão da estrada municipal pela cerca.",
    "A construção tem invasão do recuo.",
    "Há invasão da calçada pela construção.",
    "Há invasão da via pública pelo muro do imóvel.",
    "Houve ocupação por posseiros, que já foram retirados do imóvel.",
    # a matrícula não diz quem está no imóvel
    "Não há contrato de arrendamento ou ocupação registrado na matrícula.",
    "Não consta na matrícula ocupação por posseiros.",
    "Não há, na matrícula, ocupação averbada.",
    "Não consta na matrícula qualquer ocupação.",
    "Nenhuma ocupação averbada na matrícula.",
    "Não há averbação de ocupação na matrícula.",
    "Não há registro de ocupação por posseiros na matrícula.",
    # outras vizinhas
    "Não há outros ocupantes no imóvel.",
    "Nenhum invasor aceitou sair.",
    "O lote 1 foi invadido e o lote 2 já foi desocupado.",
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
    "Ocorrendo invasão do imóvel por terceiros, caberá ao arrematante a retomada.",
    "Não cabe ao leiloeiro evitar a invasão do imóvel por terceiros.",
    "O comprador declara ciência de que o imóvel pode ter ocupantes.",
    "O comprador fica exposto a disputas com outros ocupantes.",
    "O oficial certificou que nenhum morador do local conhece o executado.",
])
def test_revisao_sem_estado_continua(frase):
    assert tx.detectar_ocupacao(frase) is None
