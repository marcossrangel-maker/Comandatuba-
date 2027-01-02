"""Os sinais lidos do texto, menção por menção: casos sintéticos, com nomes fictícios.

Cada lista traz a redação que falhava e a vizinha que já funcionava. O que afirma o risco acende o sinal no coletor,
na análise do anúncio e na do edital; o que o nega, supõe ou fala de outra coisa fica calado nas três leituras.
"""
import time

import pytest

from garimpo.enriquecer import DESCRICAO_MAX, detectar_sinais, trechos_dos_sinais
from garimpo.texto import limpar
from test_dd_motor import EDITAL_LIMPO, PROCESSO, documento, imovel, por_id, rodar, semaforo
from test_dd_residuais_gravames import analise

SITIO = "Sítio de 12 hectares em Atibaia, com casa sede e pomar. "

ARRENDAMENTO_AFIRMA = [
    "Não há penhora ou comodato, mas consta arrendamento registrado na R.5.",
    "Não há penhora nem comodato, porém existe contrato de arrendamento até 2029.",
    "Livre de hipoteca e comodato, mas arrendado a usina até 2029.",
    "Não consta hipoteca ou comodato, mas a gleba está arrendada a Fulano Ficticio Pereira.",
    "Sem parceria rural ou comodato, todavia há arrendamento vigente até 2029.",
    "Imóvel arrendado a usina, próximo à rodovia.",
    "Excelente fazenda arrendada para usina até 2029.",
    "Excelente fazenda com contrato de arrendamento vigente.",
    "Sítio vizinho à rodovia, arrendado para plantio de cana.",
    "Localizado na região de Atibaia e arrendado a usina.",
    "O arrematante poderá rescindir o arrendamento.",
    "Ótima fazenda, arrendada.",
    "O arrendatário permanecerá até o fim da safra.",
    "Consta arrendatário no imóvel.",
    "Fica o arrematante ciente de que há arrendatários no imóvel.",
    "Ficam intimados o executado e o arrendatário Fulano Ficticio Pereira.",
    "Imóvel com arrendamento em favor de terceiros.",
    "O comprador deverá respeitar o contrato de arrendamento.",
    "Parceria agrícola vigente com vizinho.",
    "O vizinho tem contrato de arrendamento do imóvel.",
    "Possibilidade de renovação do arrendamento com a usina.",
    "Livre de hipoteca, mas com arrendamento registrado.",
    "Renda de arrendamento de R$ 1.000,00 por mês.",
    "Há contrato de comodato, e a parceria foi encerrada.",
    "Imóvel se encontra arrendado.",
    "A fazenda está arrendada, gerando renda ao proprietário.",
    "Gera renda com arrendamento de pasto para vizinhos.",
    "Arrendamento: sim.",
    "Ficam intimados o executado e seu cônjuge, estando o imóvel arrendado à Cooperativa Exemplar.",
    "Fica intimado o arrendatário Banco Exemplo S.A.",
    "Ficam intimados os arrendatários do imóvel, conforme contrato registrado na Av.8.",
    "Notificado o arrendatário da área, que permanecerá até a colheita.",
    "Ideal para investidores, pois está arrendada até 2028.",
    "Excelente oportunidade: área arrendada com renda mensal.",
    "Ótima oportunidade de investimento, com contrato de arrendamento em vigor.",
    "Permite renda imediata, pois há arrendamento com usina.",
    "Região de Bragança, com parte da área em arrendamento.",
    "Área em região de citros, com contrato de parceria agrícola.",
    "Próximo à Fazenda Santa Clara, arrendado para pastagem.",
    "Terras arrendadas a vizinho confrontante.",
    "Fazenda vizinha à usina, arrendada para cana.",
    "Possui potencial turístico e está arrendado.",
    "Oportunidade para quem busca renda: o sítio está arrendado.",
    "O arrendatário tem direito de preferência e deverá ser notificado, conforme contrato vigente.",
    "Parte do pasto é objeto de comodato verbal.",
    "Não há hipoteca e o imóvel está arrendado.",
    "Sem ônus, arrendado a terceiros.",
    "Não há benfeitorias, e o arrendamento vence em 2027.",
    "Lavoura de soja do arrendatário.",
    "Ocupado por arrendatários.",
    "Ficam intimados o executado e os credores; imóvel arrendado a usina.",
    "Ficam intimados o executado; há arrendatário no imóvel.",
    "O sítio possui arrendamento de 5 hectares para vizinho.",
    "Próximo a Atibaia, com área arrendada para pasto.",
    "Parte da propriedade encontra-se arrendada para eucalipto.",
    "O arrendamento da área será respeitado pelo arrematante.",
    "Existe contrato verbal de arrendamento com vizinho.",
    "Boa fazenda, arrendamento em curso.",
    "Opção de compra dada ao arrendatário.",
    "Interessados devem saber que há arrendamento.",
    "Demanda cautela: imóvel sob arrendamento.",
    "Ótima localização, imóvel arrendado.",
    "Ideal para pecuária, hoje em regime de parceria agrícola.",
    "Excelente para investimento, arrendamento mensal de R$ 2.000,00.",
    "Terras arrendadas na região de Itu.",
]

RECURSO_AFIRMA = [
    "Não há agravo ou recurso pendente, mas há ação de usucapião em curso sobre o imóvel.",
    "Não consta penhora ou recurso pendente, mas pendem embargos de terceiro.",
    "Não há hipoteca ou ação reivindicatória, mas há agravo de instrumento pendente de julgamento.",
    "Há agravo ainda não julgado.",
    "Recurso especial pendente.",
    "Não há penhora, mas há ação reivindicatória.",
    "Apelação pendente no Tribunal.",
    "O executado interpôs recurso ainda não julgado.",
    "Aguarda julgamento de recurso especial.",
]

DIREITOS_AFIRMA = [
    "Não há cessão de direitos registrada, mas o leilão recai sobre a posse do sítio.",
    "Não há hipoteca ou cessão de direitos, mas o que se vende são os direitos do executado sobre o imóvel.",
    "Área de posse, sem escritura.",
    "Imóvel de posse, com contrato de gaveta.",
]

USUFRUTO_AFIRMA = [
    "Consta usufruto na matrícula.",
    "Há usufruto em favor da genitora do executado.",
    "Usufruto: Maria da Silva Fictícia.",
    "O arrematante deverá respeitar o usufruto.",
    "Ônus: usufruto (R.5).",
    "Ônus: USUFRUTO.",
    "O usufruto permanece em vigor.",
    "Imóvel com usufruto.",
    "Arrematação sem prejuízo do usufruto registrado na R.5.",
    "R.5 - usufruto em favor de Maria da Silva Fictícia.",
    "Fica intimada a usufrutuária Maria da Silva Fictícia.",
    "Ficam intimados os usufrutuários constantes do R.5.",
    "Fica o arrematante ciente do usufruto.",
    "Ônus: hipoteca, usufruto e penhora.",
    "Não há hipoteca, mas há usufruto.",
    "Sem benfeitorias, usufruto vitalício em favor de Maria.",
    "Há usufruto da mãe do executado.",
    "Imóvel gravado de usufruto.",
    "Permanece o usufruto em favor dos doadores.",
    "Usufruto: sim.",
    "Usufruto constante da matrícula.",
    "Direito real de usufruto registrado na matrícula.",
    "O usufruto sobre o imóvel não foi cancelado.",
    "A usufrutuária reside no imóvel.",
    "Ônus: usufruto em nome de terceiros.",
    "Consta na matrícula o usufruto.",
    "Fica intimado o usufrutuário Fulano Ficticio Pereira, que reside no imóvel.",
    "Ficam intimados os usufrutuários Fulano Ficticio Pereira e Maria da Silva Fictícia.",
    "Ficam intimados os usufrutuários, conforme R.3 da matrícula.",
    "Leilão da nua propriedade, intimados os usufrutuários.",
    "O leilão recai sobre a nua-propriedade.",
    "Não consta o cancelamento do usufruto na matrícula.",
    "Pendente o cancelamento do usufruto registrado na R.4.",
    "Há usufruto vitalício, sem prazo.",
    "Com reserva de usufruto.",
    "Reserva de usufruto em favor dos genitores.",
    "Os doadores reservaram para si o usufruto.",
    "Há um usufruto registrado na matrícula.",
    "Gravames: hipoteca; usufruto; penhora.",
    "Ficam intimados o executado e credores; usufruto registrado na matrícula.",
    "Ficam intimados o executado e credores. Ônus: usufruto.",
    "Ficam intimados o executado; consta usufruto na matrícula.",
    "Matrícula com usufruto em favor da mãe do devedor.",
    "Usufruto registrado sob R.2.",
    "Venda com reserva de usufruto vitalício.",
    "O imóvel possui usufrutuário.",
    "Os usufrutuários residem no imóvel.",
    "Foram intimados os usufrutuários, que têm direito vitalício sobre o imóvel.",
    "Ônus: usufruto vitalício. Intimem-se os interessados.",
    "Usufruto de 50% do imóvel em favor da viúva.",
]

DEBITOS_AFIRMA = [
    "Todos os débitos do imóvel serão assumidos pelo arrematante.",
    "Dívidas de IPTU e condomínio: responsabilidade do arrematante.",
    "Há débito de ITR de R$ 20.000,00, a ser pago pelo arrematante.",
    "O arrematante se responsabiliza pelos débitos existentes.",
    "Débitos de condomínio serão pagos pelo comprador.",
    "Os débitos de ITR serão suportados pelo arrematante.",
    "O arrematante assume os débitos de ITR.",
    "O arrematante é responsável pelos débitos de ITR.",
    "Débitos: por conta do arrematante.",
    "Os débitos de ITR não se sub-rogam no preço e ficarão por conta do arrematante.",
    "Não havendo sub-rogação, os débitos de IPTU correrão por conta do arrematante.",
    "Os débitos não serão pagos com o produto da venda, cabendo ao arrematante quitá-los.",
    "Serão pagos pelo arrematante os débitos de ITR em aberto.",
    "O arrematante responde pelos débitos de condomínio anteriores.",
    "Débitos de IPTU vencidos e a vencer serão de responsabilidade do arrematante.",
    "Ficarão a cargo do arrematante os débitos tributários existentes.",
    "O comprador assume todas as dívidas do imóvel.",
    "Débitos de ITR, comissão do leiloeiro e custas serão pagos pelo arrematante.",
    "Débitos de condomínio: responsabilidade exclusiva do arrematante.",
    "As dívidas de ITR deverão ser quitadas pelo arrematante.",
    "Fica o arrematante responsável pelos débitos do imóvel.",
    "Não há benfeitorias e os débitos de IPTU correm por conta do arrematante.",
    "Débitos tributários: arrematante.",
    "O arrematante assume débitos de ITR, sem prejuízo da sub-rogação do art. 130 do CTN.",
    "Os débitos não se sub-rogam no preço e serão suportados pelo arrematante.",
    "Correrão por conta do arrematante, sem direito a abatimento, os débitos de condomínio.",
    "Eventuais débitos de ITR serão pagos pelo arrematante.",
    "Os débitos de ITR existentes e a comissão do leiloeiro serão pagos pelo arrematante.",
    "Não serão abatidos do preço os débitos de IPTU, que ficam por conta do arrematante.",
    "Débitos de IPTU de R$ 5.000,00 por conta do arrematante.",
    "O arrematante deverá pagar os débitos de condomínio.",
    "Não há penhoras, e os débitos de ITR ficam a cargo do arrematante.",
    "Os débitos anteriores não serão de responsabilidade do banco, e sim do arrematante.",
    "O arrematante responde pelo IPTU em atraso.",
    "Dívida ativa de ITR a ser quitada pelo comprador.",
    "O vendedor não responde por débitos, que serão de responsabilidade do comprador.",
    "Todos os tributos em atraso serão pagos pelo adquirente.",
]

INDISPONIBILIDADE_AFIRMA = [
    "O imóvel encontra-se indisponível por ordem judicial.",
    "Bens do executado indisponíveis, conforme Av.5.",
    "Imóvel indisponível (CNIB), Av.7.",
    "Os bens do executado foram declarados indisponíveis na execução fiscal.",
    "Av.7 - tornado indisponível o imóvel por ordem da 2ª Vara do Trabalho.",
    "O imóvel tornou-se indisponível.",
    "Bens indisponíveis por ordem da 2ª Vara do Trabalho.",
    "O juízo declarou indisponíveis os bens do executado.",
    "Os bens de Fulano Ficticio Pereira foram declarados indisponíveis.",
    "Não consta o cancelamento da indisponibilidade da Av.7.",
    "A matrícula não registra a baixa da indisponibilidade averbada na Av.7.",
    "Será cancelada a indisponibilidade averbada na Av.7.",
    "Ainda não foi cancelada a indisponibilidade da Av.7.",
    "Cancelada a indisponibilidade da Av.5, permanecendo a da Av.7.",
    "Cancelada a penhora da Av.5 e mantida a indisponibilidade da Av.7.",
    "Pendente o levantamento da indisponibilidade averbada na matrícula.",
    "Cabe ao arrematante a baixa da indisponibilidade averbada.",
    "Indisponibilidade: não cancelada.",
    "Não há penhoras, mas o imóvel está indisponível por ordem judicial.",
    "Indisponibilidade de Fulano Ficticio Pereira averbada na Av.5.",
    "Indisponibilidade de ativos e bens do executado.",
    "Há indisponibilidade averbada? Sim.",
    "Foi requerido o cancelamento da indisponibilidade da Av.7.",
    "Decretada a indisponibilidade do bem pela Justiça do Trabalho.",
    "Imóvel indisponível, conforme Av.7.",
    "Av.5: indisponibilidade de bens; Av.6: cancelamento da penhora.",
    "Cancelada a hipoteca, consta indisponibilidade na Av.7.",
    "Baixa da hipoteca na Av.4; indisponibilidade na Av.5.",
    "Foi negado o levantamento da indisponibilidade.",
    "O arrematante deverá requerer a baixa das penhoras e indisponibilidades averbadas na matrícula.",
    "Caberá ao juízo o cancelamento da indisponibilidade da Av.7, após a arrematação.",
    "O levantamento da indisponibilidade depende de outro juízo.",
    "A carta de arrematação não cancela a indisponibilidade averbada.",
    "Indisponibilidade averbada, com ordem de cancelamento pendente.",
    "Ônus: penhora, hipoteca, indisponibilidade.",
    "Indisponibilidade sobre os bens do sócio.",
    "Imóvel com indisponibilidade na matrícula.",
    "Consta indisponibilidade do crédito do executado, averbada na Av.9.",
    "Há indisponibilidade em nome da proprietária.",
    "Os bens do devedor estão indisponíveis.",
    "O bem foi tornado indisponível.",
    "Indisponível o imóvel por decisão da Justiça Federal.",
    "Indisponibilidades averbadas: Av.4, Av.5 e Av.6.",
    "Com indisponibilidade decretada nos autos 1005678-29.2023.8.26.0048.",
    "Indisponibilidade averbada na Av.7, penhora já cancelada.",
    "Indisponibilidade na Av.5, a penhora da Av.4 foi cancelada.",
    "Há penhora e indisponibilidade averbadas.",
    "Consta averbação de indisponibilidade de bens.",
    "Existem várias indisponibilidades na matrícula.",
    "Averbadas as indisponibilidades Av.5 e Av.6, sem cancelamento.",
    "O cancelamento da indisponibilidade caberá ao arrematante.",
    "A indisponibilidade averbada não impede o leilão.",
    "Baixa de indisponibilidade por conta do arrematante.",
    "O arrematante arcará com os custos do cancelamento da indisponibilidade.",
    "Indisponibilidade de matrícula decretada.",
    "Cancelamento da indisponibilidade a ser requerido pelo comprador.",
    "Com a indisponibilidade averbada na Av.3.",
    "Indisponibilidade do imóvel, conforme CNIB.",
    "Levantamento da indisponibilidade em andamento.",
    "Cancelada parcialmente a indisponibilidade da Av.7.",
    "Indisponibilidade dos imóveis do executado.",
    "Há ordem de indisponibilidade contra o proprietário.",
]

INDISPONIBILIDADE_CALA = [
    "Cancelada a indisponibilidade da Av.7.",
    "Av.9 - cancelamento da indisponibilidade da Av.7.",
    "Foi baixada a indisponibilidade averbada sob nº 5.",
    "A Av.8 cancelou a indisponibilidade averbada na Av.7.",
    "Com o levantamento da indisponibilidade averbada na Av.7, o imóvel está livre.",
    "Houve a baixa da indisponibilidade averbada na matrícula.",
    "Revogada a indisponibilidade de bens do executado.",
    "Há indisponibilidade do edital no momento.",
    "Há indisponibilidade de documentos no site.",
    "Há indisponibilidade de financiamento para este imóvel.",
    "Consta indisponibilidade de vagas de garagem.",
    "Matrícula: indisponibilidade de cópia no momento.",
    "Há indisponibilidade de transporte público na região.",
    "Há indisponibilidade de agenda do leiloeiro para visitas.",
    "Visitas sujeitas à indisponibilidade de horário.",
    "Matrícula 12.345. Fotos: indisponibilidade temporária.",
    "A matrícula não apresenta indisponibilidade.",
    "Não se localizou indisponibilidade na matrícula.",
    "Indisponibilidade: não consta na matrícula.",
    "Indisponibilidade de bens: negativo.",
    "Consulta à CNIB: resultado negativo para indisponibilidade de bens.",
    "A matrícula não registra indisponibilidade.",
    "A matrícula não traz indisponibilidade averbada.",
    "Não foi localizada indisponibilidade de bens.",
    "Serão canceladas as penhoras e indisponibilidades averbadas na matrícula.",
    "Site indisponível no momento.",
    "Edital indisponível.",
    "Fotos do imóvel indisponíveis.",
    "Matrícula do imóvel indisponível.",
    "Imóvel indisponível para visitação.",
    "Imóvel indisponível para financiamento.",
    "O imóvel não está indisponível.",
    "Não poderá participar quem tiver bens indisponíveis.",
    "Financiamento indisponível para este imóvel.",
    "Visitas indisponíveis aos domingos.",
    "Laudo indisponível para consulta.",
    "Há indisponibilidade averbada? Não.",
    "Indisponibilidade: não.",
    "Indisponibilidade: negativo.",
    "Não foram encontradas indisponibilidades.",
    "Pesquisa CNIB negativa quanto à indisponibilidade de bens.",
    "A indisponibilidade da Av.7 foi levantada pela Av.9.",
    "Averbado o cancelamento da indisponibilidade.",
    "O juízo revogou a indisponibilidade de bens.",
    "Indisponibilidade de mão de obra na região.",
    "Serão baixadas as penhoras e indisponibilidades.",
    "Em razão da indisponibilidade do leiloeiro, a visita será remarcada.",
    "Certidão negativa de indisponibilidade.",
    "Livre de penhoras, hipotecas e indisponibilidades.",
    "Indisponibilidade de internet no local.",
    "Sujeito à disponibilidade do vendedor.",
    "Bens móveis não inclusos.",
    "O arrematante com bens indisponíveis não poderá participar.",
    "Indisponibilidade cancelada pela Av.9.",
    "Av.9: cancelada a indisponibilidade da Av.7.",
    "Não há ordem de indisponibilidade.",
    "Indisponibilidade averbada na matrícula, mas já cancelada pelo juízo.",
    "Indisponibilidade de crédito no momento.",
]

FRACAO_CALA = [
    "Metade do terreno é mata nativa.",
    "Aproximadamente 30% do terreno em declive.",
    "Lance mínimo de 50% do bem avaliado.",
    "A casa ocupa 1/3 do terreno.",
    "Irrigação em 60% da fazenda.",
    "Pagamento de 25% do imóvel à vista e o saldo em 30 parcelas.",
    "O terreno é plano em 80% da propriedade.",
    "Cerca de 40% do terreno é plano.",
    "Pasto em metade do sítio e mata na outra metade.",
    "Mata nativa em 40% do imóvel.",
    "Cerca de metade do sítio está coberta por eucaliptos.",
    "O lance não poderá ser inferior a 50% do bem.",
    "Lance inicial: 60% do imóvel avaliado.",
    "Sinal de 30% do imóvel.",
    "Terreno com 1/3 do terreno em aclive.",
    "O pagamento será de 25% do bem no ato e o restante em 30 dias.",
    "Café em produção em 30% da propriedade.",
    "A área construída representa cerca de 10% do terreno.",
    "Aproximadamente metade da gleba é aproveitável.",
    "Ficam intimados os coproprietários e titulares de fração ideal, se houver.",
    "O rio corta metade da propriedade.",
    "Quase 90% do sítio é plano.",
    "Pagamento parcelado de 25% do imóvel à vista.",
    "Cerca de 20% do terreno é de preservação.",
    "Possui pasto em metade da propriedade.",
    "Casa em metade do terreno.",
    "O saldo de 75% do bem em 30 parcelas.",
    "A entrada será de 25% do imóvel.",
    "O eucalipto cobre 40% da propriedade.",
    "Metade da fazenda tem topografia plana.",
    "O preço vil é o inferior a 50% do bem avaliado.",
    "Ficam intimados os titulares de parte ideal e demais interessados.",
    "Serão intimados os condôminos de fração ideal, se houver.",
]

CONDOMINIO_CALA = [
    "Próximo a chácaras de recreio e hotéis fazenda.",
    "Vizinho ao condomínio de chácaras Primavera.",
    "Fica ao lado de loteamento de chácaras.",
    "Ideal para implantar condomínio de chácaras.",
    "Região de chácaras de recreio, com fácil acesso.",
    "Cercado por condomínios e chácaras de recreio.",
    "Perto de condomínio de chácaras.",
    "Possibilidade de implantar loteamento de chácaras.",
    "Divisa com loteamento de chácaras de recreio.",
    "Apto para condomínio de chácaras.",
]

ARRENDAMENTO_CALA = [
    "A área tem aptidão para arrendamento.",
    "Região com forte demanda por arrendamento de terras para soja.",
    "Terras vizinhas arrendadas para usina de cana.",
    "Ótima opção para investidores que buscam arrendamento.",
    "Permite arrendamento de pasto.",
    "O imóvel pode gerar renda com arrendamento para cana.",
    "O imóvel está arrendado? Não.",
    "Há arrendamento? Resposta: Não.",
    "Arrendamento: não há.",
    "Arrendamento rural: inexistente.",
    "Boa terra para arrendamento de pasto.",
    "Região tradicional de arrendamento para cana.",
    "Na região há grande procura por arrendamento.",
    "Fazendas vizinhas são arrendadas para soja.",
    "Notifiquem-se eventuais arrendatários.",
    "Dê-se ciência aos credores, usufrutuários, arrendatários e demais interessados.",
    "Não há penhora, comodato ou arrendamento.",
    "Imóvel livre de arrendamento, parceria ou comodato.",
    "Potencial para pecuária, turismo rural ou arrendamento.",
    "Serão cientificados, se houver, o coproprietário, o usufrutuário, o arrendatário e o credor hipotecário.",
    "Ficam INTIMADOS, pelo presente edital, as partes, seus cônjuges se casados forem, arrendatários, comodatários e terceiros.",
    "Notificados arrendatários e ocupantes.",
    "Serão intimados o proprietário, o arrendatário e o locatário.",
]

DEBITOS_CALA = [
    "Os débitos anteriores ficam sub-rogados no preço, nos termos do art. 130 do CTN, não sendo de responsabilidade do arrematante.",
    "Os débitos de IPTU até a arrematação não serão de responsabilidade do arrematante.",
    "Débitos de ITR quitados, não restando dívidas a cargo do arrematante.",
    "O arrematante não será responsável pelos débitos de ITR.",
    "Os débitos de ITR serão pagos com o preço, nada cabendo ao arrematante.",
    "Os débitos de ITR sub-rogam-se no preço, sem responsabilidade do arrematante.",
    "O ITR a vencer será de responsabilidade do arrematante.",
    "Os débitos de IPTU sub-rogam-se no preço pago pelo arrematante.",
    "Os débitos de ITR serão quitados com o valor pago pelo arrematante.",
    "Os débitos de ITR sub-rogam-se no preço, sendo a comissão paga pelo arrematante.",
    "Débitos de ITR pagos pelo arrematante serão abatidos do preço.",
    "Os débitos anteriores não serão assumidos pelo arrematante.",
    "O arrematante não assume débitos anteriores.",
    "O arrematante assume o imóvel livre de débitos.",
    "A comissão será paga pelo arrematante.",
    "Os tributos incidentes após a arrematação serão pagos pelo arrematante.",
    "Não recaindo sobre o arrematante os débitos de ITR.",
    "Sem qualquer ônus ao arrematante quanto aos débitos anteriores.",
    "O arrematante paga a comissão, e os débitos de ITR sub-rogam-se no preço.",
    "O arrematante paga o preço, no qual se sub-rogam os débitos de IPTU.",
    "O arrematante recebe o imóvel sem débitos anteriores.",
    "Os débitos serão pagos com o produto da arrematação, nada cabendo ao arrematante.",
    "O valor pago pelo arrematante quitará os débitos de ITR.",
    "Os débitos serão quitados pelo executado, e a comissão será paga pelo arrematante.",
    "Débitos de ITR: R$ 1.000,00, que se sub-rogam no lance pago pelo arrematante.",
    "Não sendo os débitos de IPTU de responsabilidade do arrematante.",
    "Os débitos de ITR não serão de responsabilidade do arrematante.",
]

USUFRUTO_CALA = [
    "Não consta usufruto na matrícula.",
    "Há usufruto sobre o imóvel? Não.",
    "Usufruto: não há.",
    "Usufruto: nada consta.",
    "Não há hipoteca, usufruto ou servidão.",
    "Livre de hipoteca, usufruto e servidão.",
    "Casa com usufruto de lago.",
    "Condomínio com usufruto da piscina e do salão.",
    "Ficam intimados os titulares de direito de uso, usufruto, habitação e demais interessados.",
    "Serão cientificados o titular de usufruto, uso, habitação, enfiteuse, direito de superfície, se houver.",
    "Eventual usufruto será respeitado.",
    "O arrematante deverá respeitar o usufruto, se houver.",
    "O usufruto foi cancelado pela Av.7.",
    "Não se localizou usufruto na matrícula.",
    "Caso exista usufruto, será informado.",
    "Os moradores têm usufruto de toda a área de lazer.",
    "Terreno com usufruto de área comum.",
    "Chácara com total usufruto da represa.",
    "Para usufruto da família, piscina e churrasqueira.",
    "Consolidada a propriedade plena com a extinção do usufruto.",
    "Cancelado o usufruto pela Av.8.",
    "Usufruto: não consta.",
    "Sem usufruto.",
    "Serão intimados os eventuais: coproprietários; titular de: usufruto, uso, habitação, enfiteuse ou direito de superfície.",
    "Serão intimados: I - o executado; II - o usufrutuário; III - o credor hipotecário.",
    "Serão intimados o coproprietário; o titular de usufruto; o credor fiduciário.",
    "Ficam intimados o executado, os coproprietários, usufrutuários e demais interessados.",
    "Ficam cientes o executado, seu cônjuge, credores hipotecários e usufrutuários.",
    "INTIMAÇÃO: pelo presente edital ficam intimados os titulares de usufruto, usufrutuários, credores e terceiros interessados.",
    "O coproprietário, o usufrutuário e o credor fiduciário serão cientificados da alienação.",
    "Nos termos do art. 889 do CPC, serão cientificados o coproprietário, o usufrutuário e o credor hipotecário.",
]

FRACAO_AFIRMA = [
    "50% do imóvel.",
    "Metade do sítio com pomar e casa sede.",
    "Leilão de 50% do imóvel, formado por pasto.",
    "Leilão de 50% do imóvel em segunda praça.",
    "50% do imóvel é do executado.",
    "Metade do imóvel pertence ao executado.",
    "Venda de 1/3 do terreno, plano e com mata.",
    "Penhora em 50% do imóvel.",
    "O executado é proprietário de 50% do imóvel.",
    "Serão leiloados 50% do imóvel, com lance mínimo de 60% da avaliação.",
    "Lance mínimo para a aquisição da parte ideal de 50% do imóvel.",
    "Ficam intimados o executado da penhora da parte ideal de 50% do imóvel.",
    "O leilão abrange metade do sítio.",
    "Direitos sobre 25% do imóvel.",
    "Penhora de aproximadamente 50% do imóvel.",
    "Participação de 1/4 do imóvel.",
    "50% do imóvel, que é plano, será leiloado.",
    "A parte ideal de 1/2 do imóvel ocupa a frente da estrada.",
    "Direitos sobre 50% do sítio, com 30% de mata.",
    "A penhora recaiu sobre 50% do imóvel, que tem pasto e mata.",
    "50% do imóvel rural, com 30% de mata nativa.",
    "Será leiloada a metade do imóvel.",
    "Alienação de 1/4 do imóvel com lavoura de café.",
    "1/2 do sítio.",
    "Lote 1: 1/3 do imóvel, avaliado em R$ 100.000,00.",
    "Um terço do imóvel pertencente ao executado.",
    "Valor da avaliação de 50% do imóvel: R$ 200.000,00.",
    "Lance mínimo para 50% do imóvel: R$ 100.000,00.",
    "O executado detém 25% do imóvel.",
    "Pagamento à vista. Leilão de 50% do imóvel.",
    "Lote único: 50% do imóvel, pagamento parcelado.",
    "Imóvel ocupado. Venda de 50% do terreno.",
    "Arrematação de 33,33% do imóvel.",
    "Fração de 50% do imóvel, com pasto.",
    "Penhora no rosto sobre metade do bem.",
    "Os titulares da fração ideal de 1/3 foram intimados, sendo penhorada a parte ideal de 2/3.",
    "Valor mínimo da parte ideal de 50%: R$ 50.000,00.",
    "Ficam intimados os coproprietários da penhora da parte ideal do executado.",
    "Ficam intimados os coproprietários da parte ideal de 50% penhorada.",
    "Ficam intimados os interessados do leilão da fração ideal do imóvel.",
    "Ficam intimados os coproprietários de que será leiloada a parte ideal do executado.",
    "Pagamento parcelado. Objeto: 50% do imóvel.",
    "Avaliação de 1/3 do imóvel em R$ 100.000,00.",
    "Ocupado pelo executado, titular de 50% do imóvel.",
    "A casa fica em terreno do qual 50% do imóvel é do executado.",
    "Imóvel com plantação de café, leilão de metade do imóvel.",
    "Entrada de 25%, referente a 50% do imóvel.",
    "Plano de saneamento municipal; leilão de 50% do imóvel.",
    "Arrematação em segunda praça de 50% do imóvel por metade do valor.",
    "Cerca de 50% do imóvel pertence ao executado.",
    "50% do terreno será alienado.",
    "Propriedade de 50% do imóvel em nome do executado.",
    "50% do imóvel com área de 10 hectares de pasto.",
    "O bem corresponde a 25% do imóvel.",
    "Serão alienados 2/3 do sítio.",
]

CONDOMINIO_AFIRMA = [
    "Chácara em condomínio de chácaras, próximo ao centro.",
    "Chácara próxima ao centro, no loteamento de chácaras Primavera.",
    "Vizinho ao lago, chácara de recreio com piscina.",
    "Lote no condomínio de chácaras Recanto.",
    "Excelente chácara de recreio.",
    "Situado em condomínio rural de chácaras, vizinho à rodovia.",
    "Linda chácara de recreio na região de Atibaia.",
    "Chácara de recreio próxima à rodovia.",
    "Perto do centro, em loteamento de chácaras.",
    "Localizado no condomínio de chácaras, próximo a lago.",
    "Ótima chácara de recreio.",
    "Região privilegiada, chácara em condomínio de chácaras.",
    "Condomínio de chácaras próximo à represa.",
    "Chácara de recreio vizinha a clube.",
]

RECURSO_CALA = [
    "Recurso julgado, sem pendências.",
    "Não há recurso não julgado.",
    "O recurso não foi conhecido, com trânsito em julgado.",
    "Há recurso pendente? Não.",
]

DIREITOS_CALA = [
    "Imóvel em posse do executado.",
    "Sítio de posse do executado e sua família, com matrícula.",
]

PENHORAS_CALA = [
    "Pagamento parcelado, com hipoteca do imóvel em garantia.",
    "Lance parcelado: 25% à vista e o saldo em 30 meses, com hipoteca do próprio bem.",
]

PENHORAS_AFIRMA = [
    "Imóvel com hipoteca do Banco Outro S.A.",
    "Aceita parcelamento. Consta hipoteca registrada.",
]

AMBIENTAL_AFIRMA = [
    "Supressão ilegal de vegetação.",
    "Área embargada pelo IBAMA.",
    "Não há construção, mas há embargo ambiental.",
]

AMBIENTAL_CALA = [
    "Sem supressão irregular de vegetação.",
    "Desmatamento zero.",
]

AFIRMAM = [(sinal, texto) for sinal, textos in (
    ("arrendamento", ARRENDAMENTO_AFIRMA),
    ("recurso_pendente", RECURSO_AFIRMA),
    ("direitos_possessorios", DIREITOS_AFIRMA),
    ("nua_propriedade", USUFRUTO_AFIRMA),
    ("debitos_arrematante", DEBITOS_AFIRMA),
    ("indisponibilidade", INDISPONIBILIDADE_AFIRMA),
    ("fracao_ideal", FRACAO_AFIRMA),
    ("condominio_rural", CONDOMINIO_AFIRMA),
    ("penhoras_multiplas", PENHORAS_AFIRMA),
    ("passivo_ambiental", AMBIENTAL_AFIRMA),
) for texto in textos]

CALAM = [(sinal, texto) for sinal, textos in (
    ("indisponibilidade", INDISPONIBILIDADE_CALA),
    ("fracao_ideal", FRACAO_CALA),
    ("condominio_rural", CONDOMINIO_CALA),
    ("arrendamento", ARRENDAMENTO_CALA),
    ("debitos_arrematante", DEBITOS_CALA),
    ("nua_propriedade", USUFRUTO_CALA),
    ("recurso_pendente", RECURSO_CALA),
    ("direitos_possessorios", DIREITOS_CALA),
    ("penhoras_multiplas", PENHORAS_CALA),
    ("passivo_ambiental", AMBIENTAL_CALA),
) for texto in textos]


def coletor(texto):
    return detectar_sinais("Sítio em Atibaia", texto, "sitio")


def do_anuncio(texto, sinais=()):
    return rodar(imovel(processo=PROCESSO, sinais=list(sinais), descricao=texto))


@pytest.mark.parametrize("sinal, texto", AFIRMAM)
def test_o_risco_afirmado_acende_nas_tres_leituras(sinal, texto):
    assert sinal in coletor(SITIO + texto)
    assert sinal in por_id(do_anuncio(SITIO + texto))
    assert sinal in por_id(analise(edital=texto))


@pytest.mark.parametrize("sinal, texto", CALAM)
def test_o_que_nao_e_fato_do_imovel_fica_calado_nas_tres_leituras(sinal, texto):
    assert sinal not in coletor(SITIO + texto)
    assert sinal not in por_id(do_anuncio(SITIO + texto))
    assert sinal not in por_id(analise(edital=texto))


@pytest.mark.parametrize("texto", [
    "Ficam intimados o executado, os coproprietários, usufrutuários e demais interessados.",
    "O coproprietário, o usufrutuário e o credor fiduciário serão cientificados da alienação.",
    "Serão intimados o proprietário, o arrendatário e o locatário.",
    "Ficam intimados os condôminos, titulares de fração ideal, credores e demais interessados.",
    "Lance mínimo de 50% do bem avaliado.",
    "Terras vizinhas arrendadas para usina de cana.",
    "Há indisponibilidade de financiamento para este imóvel.",
])
def test_clausula_de_praxe_nao_tira_o_imovel_limpo_do_verde(texto):
    assert semaforo(do_anuncio(SITIO + texto, coletor(SITIO + texto))) == "verde"


@pytest.mark.parametrize("texto", [
    "O arrematante deverá respeitar o usufruto.",
    "Não consta o cancelamento do usufruto na matrícula.",
])
def test_usufruto_sem_titular_nem_ato_sai_a_confirmar(texto):
    r = rodar(imovel(processo=PROCESSO, sinais=[], descricao=SITIO + texto), docs=[documento("edital", EDITAL_LIMPO)])
    assert por_id(r)["nua_propriedade"]["titulo"].startswith("A confirmar:")


def test_usufruto_com_ato_e_sem_baixa_e_afirmado():
    r = rodar(imovel(processo=PROCESSO, sinais=[], descricao=SITIO + "Não consta o cancelamento do usufruto do R.3."),
              docs=[documento("edital", EDITAL_LIMPO)])
    assert not por_id(r)["nua_propriedade"]["titulo"].startswith("A confirmar:")


@pytest.mark.parametrize("texto", [
    "Av.5 - O imóvel desta matrícula tornou-se indisponível por ordem judicial, protocolo CNIB.",
    "Av.5 - Foram declarados indisponíveis os bens do executado, autos nº 1005678-29.2023.8.26.0048.",
])
def test_ato_da_matricula_que_torna_o_imovel_indisponivel(texto):
    assert "indisponibilidade" in por_id(analise(matricula=texto))


@pytest.mark.parametrize("texto, duvida", [
    ("Imóvel indisponível.", True),
    ("O imóvel está indisponível.", True),
    ("O imóvel está indisponível por ordem judicial.", False),
    ("O imóvel tornou-se indisponível.", False),
    ("Imóvel indisponível, conforme Av.7.", False),
])
def test_imovel_indisponivel_sem_dizer_por_que_sai_a_confirmar(texto, duvida):
    assert por_id(analise(edital=texto))["indisponibilidade"]["titulo"].startswith("A confirmar:") is duvida


ENCHE = ("com casa sede de três quartos, pomar formado, curral coberto, tulha, poço artesiano e cercas novas em todo o "
         "perímetro do terreno")


@pytest.mark.parametrize("sinal, texto, funda", [
    ("arrendamento", "Não há penhora ou comodato, mas consta arrendamento registrado na R.5.", "arrendamento registrado"),
    ("arrendamento", f"Terra boa para arrendamento, {ENCHE}, {ENCHE}, estando a área arrendada a usina até 2029", "2029"),
    ("fracao_ideal", f"Possui reserva legal de 20% do imóvel, {ENCHE}, {ENCHE}, e o leilão é de 50% do imóvel", "leilão é de 50%"),
    ("debitos_arrematante", f"Comissão de 5% por conta do arrematante, {ENCHE}, {ENCHE}, e débitos de ITR em aberto por conta do arrematante",
     "ITR"),
    ("recurso_pendente", f"O imóvel sub judice possui 12 hectares, {ENCHE}, {ENCHE}, e há agravo de instrumento pendente de julgamento",
     "agravo"),
    ("passivo_ambiental", f"Livre de desmatamento, {ENCHE}, {ENCHE}, mas a gleba 2 é área embargada pelo IBAMA desde 2020", "embargada"),
    ("indisponibilidade", f"Em caso de indisponibilidade do sistema o leilão será retomado, {ENCHE}, e {ENCHE}, e consta "
     "indisponibilidade averbada na Av.7 da matrícula", "averbada na Av.7"),
    ("nua_propriedade", "Casa com usufruto de lago. Usufruto vitalício em favor de Maria da Silva Fictícia.", "vitalício"),
])
def test_o_trecho_mostrado_contem_a_mencao_que_fundou_o_sinal(sinal, texto, funda):
    assert funda in trechos_dos_sinais([sinal], "Sítio", texto, "sitio")[sinal]
    evidencias = por_id(do_anuncio(texto, [sinal]))[sinal]["evidencias"]
    assert any(funda in e["trecho"] for e in evidencias)


def _cortado(frase, marca):
    """O anúncio que a base cortou em ``marca``, como o coletor o guarda."""
    falta = DESCRICAO_MAX - frase.index(marca) - 4
    enche = "Casa sede com três quartos, pomar formado e curral coberto. " * 30
    return limpar(enche[:falta - 2] + ". " + frase, DESCRICAO_MAX)


@pytest.mark.parametrize("sinal, frase, marca", [
    ("debitos_arrematante", "Débitos de ITR por conta do arrematante, salvo os anteriores à arrematação.", "salvo"),
    ("penhoras_multiplas", "Consta hipoteca cedular em favor de Cooperativa Exemplar, já cancelada.", "já cancel"),
])
def test_frase_cortada_no_fim_do_anuncio_so_sai_a_confirmar(sinal, frase, marca):
    texto = _cortado(frase, marca)
    assert por_id(do_anuncio(texto))[sinal]["titulo"].startswith("A confirmar:")
    # o que o coletor marcou com o texto inteiro à vista continua afirmado
    assert not por_id(do_anuncio(texto, [sinal]))[sinal]["titulo"].startswith("A confirmar:")


@pytest.mark.parametrize("unidade", [
    "usufruto, ", "ficam intimados os usufrutuários, ", "lance mínimo de 50% do bem ", "imóvel indisponível ",
    "cancelada a penhora, a indisponibilidade, ", "débitos pagos pelo arrematante ", "parcelado com hipoteca do imóvel ",
])
def test_coletor_le_texto_sem_pontuacao_em_tempo_proporcional(unidade):
    inicio = time.process_time()
    coletor(unidade * (40_000 // len(unidade)))
    assert time.process_time() - inicio < 3


# --------------------------------------------------------------------------- #
# A exclusão fica presa à própria menção
# --------------------------------------------------------------------------- #

# o roteiro da matrícula e o resumo do que se compra, como os anúncios de banco os trazem
DESCRICAO_DA_MATRICULA = ("Descrição da matrícula: 12,5% do imóvel rural com área total de 46,5895 ha, com o seguinte roteiro de divisas e "
                          "confrontações: inicia-se a descrição deste perímetro no vértice M16")

NAO_PODE_CALAR = {
    "fracao_ideal": [
        "O que você compra: Propriedade de 12,5% da área de terras.",
        DESCRICAO_DA_MATRICULA + ".",
        f"O que você compra: Propriedade de 12,5% da área de terras. Imóvel ocupado. {DESCRICAO_DA_MATRICULA}.",
        f"Situação: ocupado, lance à vista. {DESCRICAO_DA_MATRICULA}.",
        "Propriedade de 12,5% do imóvel, ocupado, com casa construída em terreno plano.",
        "A casa construída e 50% do imóvel serão leiloados.",
        "As benfeitorias construídas e 50% do imóvel vão a leilão.",
        "O devedor ocupa a casa e detém 50% do imóvel.",
        "Terreno plano com 1/3 do imóvel penhorado.",
        "Sítio cultivado do qual 50% do imóvel pertence ao executado.",
        "O executado ocupa o imóvel e é dono de 50% do imóvel.",
        "Fica intimada a coproprietária Maria da Silva Fictícia, titular de parte ideal.",
        "O condômino Fulano Ficticio Pereira, titular de parte ideal, será intimado.",
    ],
    "arrendamento": [
        "O arrendatário do imóvel será intimado para desocupar.",
        "O arrendatário da área será notificado para desocupar após a colheita.",
        "A arrendatária será intimada para depositar os aluguéis em juízo.",
        "Área na região de Atibaia com arrendamento para usina.",
        "Ideal para investidor, com arrendamento para usina.",
        "Ideal para renda: arrendamento com usina.",
        "Excelente para investidor, arrendamento de cana rendendo 40 toneladas.",
        "Opção de investimento com parceria agrícola com a usina.",
    ],
    "debitos_arrematante": [
        "Débitos de ITR por conta do arrematante, não cabendo ao arrematante reembolso.",
        "Débitos de ITR por conta do arrematante, não restando ao arrematante direito de reembolso.",
        "Débitos de ITR a cargo do arrematante, não devendo o arrematante pleitear abatimento.",
        "Os débitos de ITR são do arrematante, não cabendo ao arrematante qualquer indenização.",
        "Débitos de ITR serão pagos pelo arrematante, sem direito a reembolso.",
        "Débitos de ITR por conta do arrematante, não cabendo reclamação posterior.",
        "Não há débitos de IPTU, e os débitos de ITR correm por conta do arrematante.",
        "Os débitos fiscais e tributários sub-rogarão no preço da arrematação, ficando o arrematante responsável apenas pelo pagamento "
        "dos débitos de outra natureza, ainda que relativos a períodos anteriores à data da arrematação.",
    ],
    "indisponibilidade": [
        "Certidão: indisponibilidade averbada na Av.7.",
        "Conforme certidão: indisponibilidade de bens averbada na Av.7.",
        "Ônus constantes da certidão: indisponibilidade (Av.7).",
        "Certidão: indisponibilidade de bens, processo 1005678-29.2023.8.26.0048.",
        "Documentos: indisponibilidade na Av.7.",
        "Imóvel indisponível para venda por ordem judicial.",
        "Imóvel indisponível para alienação conforme Av.7.",
        "Patrimônio do executado declarado indisponível pelo TRT.",
        "Indisponíveis os bens do executado.",
        "Indisponibilidade do proprietário averbada na Av.7.",
        "A indisponibilidade da Av.7 foi cancelada? Não.",
    ],
    "nua_propriedade": [
        "Ônus: penhora, hipoteca e usufruto.",
        "Gravames: penhora e usufruto.",
        "Ônus: R.4 usufruto.",
        "Sobre o imóvel há penhora e usufruto.",
        "Há usufruto da família do executado sobre o imóvel.",
        "Usufruto não cancelado.",
        "O usufruto foi extinto? Não.",
        "O usufruto da R.4 já foi cancelado? Resposta: não.",
        "Usufruto na R.4. Pendente o cancelamento do usufruto.",
    ],
    "passivo_ambiental": [
        "Consta supressão irregular de vegetação nativa em 3 hectares.",
        "Não houve autorização, e a vistoria constatou supressão irregular de vegetação.",
    ],
    "direitos_possessorios": [
        "Imóvel de posse, sem registro.",
        "Área de posse de 5 hectares.",
        "Vende-se posse de sítio de 2 hectares.",
    ],
}

NAO_PODE_ACUSAR = {
    "fracao_ideal": [
        "Reserva legal de 20% do imóvel.",
        "50% do imóvel formado por pastagem.",
        "Casa construída ocupa 10% do terreno.",
        "Terreno plano em 80% do imóvel.",
        "Lance inicial: 60% do imóvel avaliado.",
        "O lance não poderá ser inferior a 50% do bem.",
        "Ficam intimados o executado, os coproprietários, titulares de parte ideal, e os credores.",
    ],
    "arrendamento": [
        "Terra ideal para arrendamento.",
        "Terras da região arrendadas para usina.",
        "Ótima opção de arrendamento para usina.",
        "Ficam intimados o executado, os arrendatários, se houver, e os credores.",
    ],
    "debitos_arrematante": [
        "Os débitos de ITR serão quitados com o produto da arrematação, não cabendo ao arrematante qualquer pagamento.",
        "Não caberá ao arrematante o pagamento dos débitos de ITR.",
        "Débitos de ITR pagos pelo arrematante serão reembolsados com o preço.",
    ],
    "indisponibilidade": [
        "Fotos: indisponibilidade temporária.",
        "Imóvel indisponível para visitação.",
        "Indisponibilidade hídrica na região.",
        "Indisponibilidade da área de lazer por reforma.",
        "Em razão da indisponibilidade do proprietário, as visitas são às segundas.",
    ],
    "nua_propriedade": [
        "Casa com usufruto total da natureza.",
        "Chácara com usufruto do campo de futebol.",
        "Possui usufruto de poço artesiano comum.",
        "Com usufruto de quadra e playground do condomínio.",
        "Com usufruto do açude.",
        "Usufruto na R.4, cancelado na Av.5.",
        "Ônus: R.4 - usufruto; Av.5 - cancelamento do usufruto.",
        "Há usufruto sobre o imóvel? Não.",
        "O usufruto foi extinto? Sim.",
    ] + [
        f"Ficam intimados o executado, o coproprietário de bem indivisível, o proprietário de terreno e/ou titular de{dois_pontos} usufruto, "
        "uso, habitação, enfiteuse, direito de superfície, concessão de uso especial para fins de moradia ou concessão de direito real de "
        "uso, o credor pignoratício, hipotecário, anticrético, fiduciário ou com penhora anteriormente averbada."
        for dois_pontos in (":", "")
    ],
    "passivo_ambiental": [
        "Não houve supressão irregular de vegetação.",
        "Não ocorreu supressão irregular de vegetação.",
        "Vistoria não identificou supressão irregular de vegetação.",
        "É proibida a supressão irregular de mata.",
    ],
    "direitos_possessorios": [
        "Imóvel de posse e propriedade do executado, matrícula 12.345.",
        "Imóvel de posse exclusiva do executado, matrícula 12.345.",
        "Área de posse e domínio do executado, matrícula 12.345.",
        "Sítio de posse imediata após a arrematação.",
        "Imóvel de posse plena, matrícula 12.345.",
    ],
}


@pytest.mark.parametrize("sinal, texto", [(s, t) for s, ts in NAO_PODE_CALAR.items() for t in ts])
def test_palavra_de_outra_coisa_na_oracao_nao_cala_o_risco(sinal, texto):
    assert sinal in coletor(texto)
    assert sinal in por_id(do_anuncio(texto))
    assert sinal in por_id(analise(edital=texto))


@pytest.mark.parametrize("sinal, texto", [(s, t) for s, ts in NAO_PODE_ACUSAR.items() for t in ts])
def test_frase_corrente_de_imovel_limpo_nao_acende(sinal, texto):
    assert sinal not in coletor(texto)
    assert sinal not in por_id(do_anuncio(texto))
    assert sinal not in por_id(analise(edital=texto))


def test_observacoes_numeradas_do_anuncio_acendem_os_tres_onus():
    sinais = coletor("OBSERVAÇÕES: 1) Há hipoteca não baixada. 2) Há indisponibilidade. 3) Há outras penhoras.")
    assert {"penhoras_multiplas", "indisponibilidade"} <= set(sinais)


def test_anuncio_cortado_na_hipoteca_sai_a_confirmar():
    texto = _cortado("ÔNUS/GRAVAMES: R.20 - HIPOTECA em favor de Banco Outro S.A.", " em favor")
    assert por_id(do_anuncio(texto))["penhoras_multiplas"]["titulo"].startswith("A confirmar:")


@pytest.mark.parametrize("onde", ["edital", "anuncio"])
@pytest.mark.parametrize("unidade", [
    "com o usufruto, ", "indisponibilidade de bens do executado ", "50% do imóvel, ", "Av.7 - Indisponibilidade\n",
    "tratando-se de parte ideal ", ", havendo parte ideal ",
])
def test_analise_le_frase_sem_ponto_em_tempo_proporcional(onde, unidade):
    """Dobrar o texto dobra o tempo; quando a conta era refeita a cada menção, quadruplicava."""
    def mede(tamanho):
        texto = unidade * (tamanho // len(unidade))
        inicio = time.process_time()
        do_anuncio(texto) if onde == "anuncio" else analise(edital=texto)
        return time.process_time() - inicio

    mede(1_000)
    pequeno, grande = mede(15_000), mede(60_000)
    assert grande < max(8 * pequeno, 2)  # 4 vezes o texto; no quadrado seriam 16


def test_usufruto_de_comodidade_nao_entra_nos_onus():
    assert "Usufruto" not in (analise(edital="Casa com usufruto total da natureza e da piscina.")["fatos"].get("onus") or [])
    assert any("Usufruto" in o for o in analise(edital="Ônus: usufruto da R.4, em favor de Maria da Silva Fictícia.")["fatos"]["onus"])


# --------------------------------------------------------------------------- #
# Terceira passada: a exclusão vale só para a própria menção, e palavra desconhecida mantém o risco
# --------------------------------------------------------------------------- #

# o que afirma o risco acende no coletor e sai na análise, ao menos como "A confirmar:"
TERCEIRA_ACENDE = {
    "fracao_ideal": [
        "Bem: 1/3 do imóvel com pastagem e benfeitorias.",
        "Bem a ser praceado: 50% do imóvel, com mata nativa e casa sede.",
        "Valor de 50% do imóvel: R$ 150.000,00.",
        "Preço de 50% do imóvel: R$ 150.000,00.",
        "Ficam intimados os coproprietários de parte ideal do imóvel.",
        "Será intimado o coproprietário da fração ideal remanescente, bem como o credor hipotecário.",
        "Valor de 50% do imóvel rural: R$ 250.000,00, conforme laudo.",
        "Valor total de 50% do imóvel: R$ 250.000,00.",
        "Lance mínimo de 50% do imóvel: R$ 250.000,00.",
        "Valor inicial de 1/3 do imóvel: R$ 80.000,00.",
        "Ficam cientificados os condôminos titulares das demais frações ideais do imóvel.",
        "Ficam intimados os herdeiros, titulares de parte ideal do imóvel, e demais interessados.",
        "Avaliação: R$ 500.000,00. Valor de 50% do imóvel: R$ 250.000,00. Matrícula 12.345.",
        "Preço de 50% do imóvel: R$ 250.000,00 à vista.",
        "Valor inicial de 50% do imóvel rural matriculado sob nº 12.345: R$ 250.000,00.",
        "Preço da avaliação de 50% do imóvel: R$ 200.000,00.",
        "Valor da metade do imóvel: R$ 200.000,00.",
        "Valor de mercado de 1/4 do sítio: R$ 90.000,00.",
        "Lance inicial de 1/3 do imóvel: R$ 80.000,00.",
        "Objeto: 1/6 do imóvel com lavoura de café.",
        "Serão intimados os condôminos titulares da fração ideal do imóvel.",
        "Os coproprietários de parte ideal foram cientificados.",
        "Avaliação da fração de 50% do imóvel: R$ 300.000,00.",
        "Valor da parte ideal de 1/3: R$ 100.000,00.",
        "Imóvel: 50% do sítio com pomar e pasto.",
        "Lote 1: 1/2 da fazenda com pastagem.",
        "Penhora de 50% do imóvel, avaliado em R$ 300.000,00.",
        "Leilão de 50% do imóvel por valor mínimo de R$ 100.000,00.",
        "Lance mínimo: R$ 100.000,00 para 50% do imóvel.",
        "Valor da avaliação da parte ideal penhorada, 50% do imóvel: R$ 100.000,00.",
    ],
    "arrendamento": [
        "Cana implantada em arrendamento.",
        "Tramita demanda sobre arrendamento rural do imóvel.",
        "Excelente oportunidade para investidor, arrendamento de cana com renda mensal garantida.",
        "Imóvel permite mecanização, com arrendamento de parte da área.",
        "Grande procura na região, imóvel com arrendamento ativo.",
        "Arrendamento: não vencido.",
        "Arrendamento: não há previsão de término.",
        "Ficam intimados o executado, seu cônjuge e o arrendatário do imóvel.",
        "Arrendamento: não terminado.",
        "Contrato de arrendamento: não há data de término.",
        "Contrato de arrendamento: não expirado.",
        "Arrendamento: não finalizado, vigente.",
        "Eucalipto implantado em arrendamento por terceiros.",
        "Terra com aptidão para grãos, com arrendamento de metade da área.",
        "Há demanda judicial envolvendo arrendamento do imóvel.",
        "Permite acesso por asfalto, arrendamento de pasto incluso.",
        "Busca e apreensão de gado em razão de arrendamento rural do imóvel.",
        "Serão cientificados o executado, o credor hipotecário e o arrendatário do imóvel.",
        "Fica intimado o arrendatário da área, bem como o cônjuge do executado.",
        "Fazenda com vocação para pecuária, com arrendamento de pasto em andamento.",
        "Área apta para soja, com arrendamento de 30 hectares a terceiros.",
        "Arrendamento: não há prazo definido.",
        "Arrendamento: não há contrato escrito, apenas verbal.",
        "Arrendamento: não formalizado em cartório.",
        "Arrendamento: não averbado.",
        "Arrendamento: não se sabe o prazo.",
        "Comodato: não há termo final.",
        "Parceria agrícola: não denunciada.",
        "Propriedade ideal para gado, arrendamento de pasto até a venda.",
        "Excelente para plantio de grãos, com parceria agrícola sobre metade da área.",
        "Oportunidade única! Sítio sob arrendamento.",
        "Busca-se comprador; área com arrendamento de eucalipto.",
        "Interessados devem consultar o contrato de arrendamento.",
        "O comprador pode encerrar o arrendamento ao fim da safra.",
        "Demanda trabalhista e arrendamento de pasto sobre o imóvel.",
        "Terreno permite uso misto, existindo arrendamento de parte.",
        "Sítio com potencial, arrendamento de 3 hectares a vizinho.",
        "Região com boa infraestrutura e arrendamento de parte da gleba a terceiros.",
        "A possibilidade de retomada depende do arrendamento em vigor.",
        "Fica intimada a arrendatária e demais interessados.",
        "Ficam intimados o executado e o arrendatário.",
        "Ficam intimados o executado, a esposa e os arrendatários do sítio.",
        "Arrendamento: não consta prazo.",
        "Terras para café, com arrendamento em vigor até 2027.",
        "O arrendamento oferece renda mensal ao comprador.",
        "Imóvel com excelente renda de arrendamento.",
        "O sítio tem bom potencial e está arrendado até 2029.",
        "Será intimado o arrendatário João, ocupante do imóvel.",
        "Fica intimado o arrendatário da área.",
        "Intime-se o arrendatário.",
        "O contrato serve para garantir o arrendamento em vigor.",
        "O contrato de arrendamento não foi apresentado.",
        "Não há notícia do término do arrendamento.",
        "O arrendatário não foi identificado, mas explora a área com cana.",
        "Não se localizou o devedor, e o imóvel está arrendado até 2029.",
        "Não se constatou ocupação irregular, arrendamento registrado no R.5.",
    ],
    "passivo_ambiental": [
        "Multa ambiental: não paga.",
        "Auto de infração ambiental: não anulado.",
        "Termo de ajustamento de conduta: não cumprido.",
        "Embargo ambiental: não suspenso.",
        "Não foi constatada a recuperação da área degradada.",
        "A vistoria não verificou a recuperação da área degradada.",
        "Multas ambientais - não pagas até a presente data.",
        "Multa ambiental: não recolhida.",
        "Área embargada: não liberada.",
        "Recuperação de área degradada: não iniciada.",
        "Recuperação de área degradada: não realizada.",
        "Passivo ambiental: não solucionado.",
        "O laudo não constatou recuperação da área degradada.",
        "Ainda não houve recuperação da área degradada.",
        "Não houve a recuperação das áreas degradadas exigida pela CETESB.",
        "Multa ambiental - não há comprovante de pagamento.",
        "Auto de infração ambiental: não há recurso, valor de R$ 50.000,00.",
        "Multa ambiental: não parcelada.",
        "Auto de infração ambiental: não prescrito.",
        "Passivo ambiental: não avaliado.",
        "Passivo ambiental: não remediado até hoje.",
        "Embargo ambiental: não há data para liberação.",
        "Multa ambiental: nada foi pago.",
        "Não foi executada a recuperação da área degradada.",
        "O proprietário não promoveu a recuperação da área degradada.",
        "Recuperação da área degradada: não houve.",
        "A recuperação da área degradada não foi feita.",
        "Não houve cumprimento do TAC ambiental.",
        "Não há comprovante de pagamento da multa ambiental.",
        "Não foi cumprido o termo de recuperação da área degradada.",
        "Não foi paga a multa ambiental.",
        "Não se localizaram moradores, embargo ambiental averbado na Av.8.",
    ],
    "nua_propriedade": [
        "Ficam intimados o nu-proprietário e o usufrutuário.",
        "Ficam intimados o executado e a usufrutuária do imóvel, genitora do executado, e demais interessados.",
        "Usufruto: não renunciado.",
        "Usufruto: não prescrito.",
        "Ficam intimados o executado, a cônjuge e a usufrutuária do imóvel.",
        "Serão intimados os executados, na qualidade de nu-proprietários, e a usufrutuária.",
        "Será intimada a usufrutuária do imóvel, bem como o credor hipotecário.",
        "Usufruto cancelado apenas quanto a um dos usufrutuários, mantido em favor de Maria da Silva Fictícia.",
        "Usufruto: não há averbação do cancelamento.",
        "Foram intimados o nu-proprietário, a usufrutuária e o credor hipotecário.",
        "Usufruto da R.4 cancelado por decisão posteriormente reformada.",
        "Cancelado o usufruto quanto à metade da usufrutuária, mantido no restante.",
        "Fica intimada a usufrutuária e demais interessados.",
        "Ficam intimados o devedor, nu-proprietário, e o usufrutuário.",
        "Foram cientificados os usufrutuários do imóvel e os credores.",
        "Averbações: hipoteca, usufruto e servidão.",
        "Ônus: usufruto, penhora.",
        "Usufruto: não extinto.",
        "Usufruto: não há renúncia registrada.",
        "Usufruto: não caducou.",
        "O usufruto foi cancelado, porém a decisão foi reformada.",
        "Intime-se a usufrutuária do imóvel.",
        "Será intimada a mãe do executado, usufrutuária.",
        "Gravames da matrícula: servidão, usufruto.",
        "Não há notícia da extinção do usufruto.",
        "Sem comprovação do cancelamento do usufruto.",
    ],
    "debitos_arrematante": [
        "Todos os débitos de ITR, parcelados e a vencer, são de responsabilidade do arrematante.",
        "Os débitos de IPTU e ITR, inclusive os a vencer, correrão por conta do arrematante.",
        "Dívida de ITR parcelada, com parcelas a vencer até 2030, por conta do arrematante.",
        "Não sendo de responsabilidade do banco os débitos de IPTU, que serão pagos pelo arrematante.",
        "Os débitos de ITR, não sendo de responsabilidade do vendedor, correrão por conta do arrematante.",
        "Os débitos de IPTU correm por conta do arrematante, nada devendo o banco ao arrematante.",
        "Débitos de IPTU em parcelamento, com parcelas a vencer, a cargo do arrematante.",
        "O arrematante arcará com os débitos de ITR, inclusive parcelas a vencer do parcelamento.",
        "Correrão por conta do arrematante os débitos de ITR, não sendo de responsabilidade do leiloeiro qualquer pagamento.",
        "Os débitos de ITR ficam a cargo do arrematante, não ficando sob responsabilidade do banco nenhum valor.",
        "Os débitos de ITR ficam a cargo do arrematante, nada cabendo ao banco pagar ao comprador.",
        "Débitos de IPTU, inclusive os parcelados a vencer: por conta do arrematante.",
        "Todos os débitos de IPTU, presentes e a vencer, são do arrematante, por conta do arrematante.",
        "O arrematante assumirá os débitos de ITR parcelados, com 20 parcelas a vencer.",
        "Parcelas de ITR a vencer e vencidas ficam por conta do arrematante.",
        "Os débitos de IPTU, tanto os presentes como os a vencer, serão do arrematante, por conta do arrematante.",
        "Débito de ITR objeto de acordo, com prestações a vencer, a cargo do arrematante.",
        "Débitos de condomínio a cargo do arrematante, nada podendo ser exigido do comitente pelo arrematante.",
        "Débitos de ITR por conta do arrematante, não sendo da responsabilidade do exequente.",
        "Débitos de ITR por conta do arrematante, sem responsabilidade do vendedor.",
        "Os débitos de ITR ficam a cargo do arrematante, não cabendo ao leiloeiro qualquer ônus.",
        "O arrematante assume o imóvel com os débitos de ITR existentes.",
        "O arrematante paga a comissão e os débitos de ITR.",
        "O comprador responde por todos os débitos de IPTU.",
        "O adquirente assume eventuais dívidas do executado junto ao ITR.",
        "O comprador assume os débitos de ITR não quitados.",
        "Débitos de ITR a cargo do arrematante, sem ônus para o exequente.",
        "O leiloeiro não responde pelos débitos de ITR, que são do arrematante.",
        "Débitos de ITR a cargo do arrematante, isento o comitente de qualquer responsabilidade.",
        "O arrematante responde pelos débitos de ITR, vencidos ou a vencer.",
        "Os débitos de ITR são do arrematante.",
        "Débitos de ITR a cargo do arrematante, ficando o comitente isento.",
        "Não havendo licitantes em primeira praça, os débitos de ITR ficarão por conta do arrematante na segunda.",
        "O banco é isento de responsabilidade; os débitos de ITR correm por conta do arrematante.",
        "Débitos de ITR por conta do arrematante, sendo o imóvel entregue sem ônus.",
        "O imóvel é entregue livre de pessoas, com débitos de ITR por conta do arrematante.",
        "O imóvel será entregue livre e desembaraçado de ônus, correndo por conta do arrematante os débitos de condomínio.",
        "Imóvel vendido livre de ônus, com débitos de IPTU por conta do comprador.",
    ],
    "recurso_pendente": [
        "A apelação do executado ainda não foi julgada.",
        "O agravo ainda não foi julgado.",
        "Recurso pendente de julgamento: não julgado.",
        "Há apelação pendente de julgamento.",
        "Há recurso pendente, ainda não julgado, do executado.",
    ],
    "indisponibilidade": [
        "O executado não apresentou defesa e foi decretada a indisponibilidade do imóvel.",
        "Não encontrados outros bens, foi decretada a indisponibilidade do imóvel.",
        "Não localizado o devedor, averbou-se a indisponibilidade do imóvel.",
        "O executado não se encontra no país e teve decretada a indisponibilidade de seus bens.",
        "O devedor não identificou outros bens, sendo averbada indisponibilidade na matrícula.",
        "A indisponibilidade da Av.7 foi levantada em primeiro grau e restabelecida pelo Tribunal.",
        "A indisponibilidade da Av.7 foi cancelada por engano e restabelecida na Av.9.",
        "O executado não apresentou embargos, e sobre o imóvel foi decretada a indisponibilidade.",
        "Por não localizar outros bens, o juízo averbou a indisponibilidade do imóvel na Av.7.",
        "O imóvel não apresenta benfeitorias e está com indisponibilidade averbada na Av.7.",
        "Há indisponibilidade averbada? Não consultado. Ver Av.7.",
        "Como não se localizaram bens livres, foi decretada a indisponibilidade do imóvel.",
        "O devedor não foi encontrado, motivo pelo qual se averbou a indisponibilidade do imóvel.",
        "Nada consta quanto a débitos, mas o imóvel tem indisponibilidade na Av.7.",
        "O leiloeiro não identificou ocupantes, apenas a indisponibilidade averbada na Av.7.",
        "O executado não apresentou bens à penhora, sendo decretada a indisponibilidade do imóvel (Av.7).",
        "A indisponibilidade da Av.7 foi levantada em primeiro grau, com recurso da União.",
        "Cancelada a indisponibilidade da Av.7 por liminar.",
        "Indisponibilidade da Av.7 cancelada, mas restabelecida pela Av.9.",
        "Cancelada a indisponibilidade da Av.7 quanto a um dos imóveis.",
        "O executado não pagou a dívida e teve bens indisponíveis, conforme Av.7.",
        "O leiloeiro não encontrou moradores no local; a matrícula traz indisponibilidade na Av.7.",
        "Não se identificou o cônjuge, e a indisponibilidade da Av.7 permanece.",
        "O laudo não registra construções, indisponibilidade averbada sob nº 7.",
        "Nada consta sobre débitos de IPTU, porém foi averbada indisponibilidade na Av.7.",
        "A matrícula não apresenta hipoteca, indisponibilidade na Av.7.",
        "Não localizada a certidão, o cartório informou a indisponibilidade da Av.7.",
        "Indisponibilidade: não suspensa.",
        "Indisponibilidade: não há notícia de levantamento.",
        "Indisponibilidade averbada: não consta levantamento.",
        "Há indisponibilidade averbada? Não foi possível consultar a CNIB.",
        "A indisponibilidade da Av.7 foi levantada por liminar.",
        "A indisponibilidade da Av.7 foi levantada, mas voltou a vigorar.",
        "Não sendo ocupado o imóvel, a indisponibilidade averbada na Av.7 impede a transferência.",
        "O executado, que não foi localizado, teve decretada a indisponibilidade de seus bens.",
        "Sem benfeitorias, com indisponibilidade averbada na matrícula.",
        "Indisponibilidade averbada na Av.7, não havendo ocupantes.",
        "Indisponibilidade averbada na Av.7, não há benfeitorias.",
        "A certidão não menciona área construída nem benfeitorias, apenas indisponibilidade na Av.7.",
        "Indisponibilidade: prejudicado.",
        "A matrícula não indica benfeitorias, indisponibilidade averbada na Av.7.",
        "A certidão não informa o valor da dívida, indisponibilidade averbada na Av.7.",
        "Nada consta contra o cônjuge, e há indisponibilidade em nome do executado.",
        "O perito não identificou o valor do débito que originou a indisponibilidade da Av.7.",
        "O cartório não informou a data da indisponibilidade averbada.",
        "Não foi apresentada certidão de baixa da indisponibilidade.",
        "Como não se localizaram outros bens, averbou-se a indisponibilidade do imóvel.",
        "Sem benfeitorias, indisponibilidade registrada na Av.7.",
    ],
    "condominio_rural": [
        "Próximo à rodovia, chácaras de recreio em condomínio fechado.",
        "Ao lado do lago, chácaras de recreio com portaria.",
        "Perto de tudo, chácaras de recreio em loteamento.",
        "Próximo ao centro chácara de recreio com piscina.",
        "Chácara em condomínio de chácaras de recreio.",
        "Próximo à rodovia, loteamento de chácaras com portaria.",
        "Lote em condomínio de chácaras próximo ao lago.",
    ],
    "direitos_possessorios": [
        "Imóvel de posse, sem escritura.",
        "Sítio de posse há mais de vinte anos, sem matrícula.",
        "Chácara de posse. Não possui escritura.",
        "Terreno de posse, documentação por contrato particular.",
        "Imóvel de posse, localizado em Atibaia.",
        "Terreno de posse com 5 hectares.",
        "Imóvel de posse em Atibaia, com casa e pomar.",
    ],
}
# o coletor não tem "A confirmar:"; na análise, a dúvida aparece
TERCEIRA_CONFERE = {
    "indisponibilidade": [
        "Há indisponibilidade averbada? Não analisado.",
        "Há indisponibilidade averbada? Prejudicado.",
        "A indisponibilidade da Av.7 foi cancelada? Não sei informar.",
        "A indisponibilidade da Av.7 foi cancelada? Prejudicado.",
    ],
    "nua_propriedade": [
        "Há usufruto registrado? Resposta: prejudicado.",
        "O usufruto foi extinto? Não foi possível apurar.",
        "Será intimada a usufrutuária Maria, na forma da lei.",
    ],
    "arrendamento": [
        "O imóvel está arrendado? Prejudicado.",
        "Serão intimados o credor, o arrendatário João, e demais interessados.",
    ],
    "fracao_ideal": [
        "Serão intimados os coproprietários de fração ideal.",
        "Os condôminos com fração ideal foram intimados.",
    ],
}
# a vizinha de cada regra: a frase corrente de imóvel limpo, a negação e o rol da lei
TERCEIRA_LIMPO = {
    "nua_propriedade": [
        "Ideal para descanso, usufruto e lazer da família.",
        "Perfeito para moradia, usufruto e investimento.",
        "Área de lazer com usufruto dos proprietários dos lotes.",
        "Espaço para lazer, usufruto e descanso.",
        "Lago para pesca, usufruto e contemplação.",
        "Possui lago, com usufruto do proprietário do sítio.",
        "Represa com usufruto de 3 proprietários.",
        "Água de nascente, usufruto de 2 sítios.",
        "Excelente para lazer, usufruto e renda.",
        "Destinado a moradia, usufruto e produção rural.",
        "Cancelado o usufruto da R.4 por óbito da usufrutuária.",
        "Ficam intimados os credores, usufrutuários e demais interessados, se houver.",
        "Ficam intimados o executado, coproprietários, nu-proprietários, usufrutuários e credores.",
        "Nos termos do art. 889 do CPC, serão intimados o coproprietário, o titular de usufruto e o credor hipotecário.",
        "Serão cientificados o coproprietário, o usufrutuário e o credor hipotecário.",
        "Churrasqueira, usufruto do lago e pomar.",
        "Ótimo para criar cavalos, usufruto e sossego.",
        "Açude com usufruto dos proprietários das chácaras vizinhas.",
        "Clube com usufruto dos condôminos.",
        "Usufruto: não existe.",
        "Usufruto: nenhum registrado.",
        "O usufruto foi cancelado pela Av.9.",
        "Sítio com lago, piscina e churrasqueira, para usufruto da família.",
        "Área de lazer completa para usufruto dos moradores.",
        "Há usufruto? Não. Em caso positivo, quem é o titular do usufruto? Prejudicado.",
        "A matrícula não registra usufruto.",
        "Não há usufruto, uso ou habitação registrados.",
        "Não há averbação de usufruto.",
        "Não há notícia de usufruto.",
        "Não se identificou usufruto na matrícula.",
    ],
    "direitos_possessorios": [
        "Imóvel de posse definitiva, matrícula 12.345, com escritura registrada.",
        "Sítio de posse regular, com matrícula e escritura.",
        "Terreno de posse consolidada, com escritura pública registrada.",
        "Imóvel de posse e uso exclusivos do proprietário, com matrícula 12.345.",
        "Imóvel de posse incontestada, registrado na matrícula 12.345.",
        "Sítio de posse desocupada, matrícula 12.345, com escritura.",
        "Imóvel de posse comprovada, com escritura registrada na matrícula 12.345.",
        "Imóvel de posse regularizada, com matrícula própria.",
        "Imóvel de posse antiga da família, com matrícula 12.345.",
        "Sítio de posse pacífica, matriculado sob nº 12.345, escritura registrada.",
        "Chácara de posse organizada e documentada, matrícula 12.345.",
        "Gleba de posse contínua do proprietário, domínio registrado.",
        "Imóvel de posse e domínio do executado.",
        "Imóvel de posse do Banco Exemplo S.A., matrícula 12.345.",
        "Imóvel de posse em Atibaia, matrícula 12.345.",
        "Imóvel de posse e propriedade do executado.",
        "O arrematante será imitido na posse.",
        "Imóvel de posse do executado e de sua propriedade, matrícula 12.345.",
        "Não se trata de venda de posse.",
    ],
    "debitos_arrematante": [
        "O comprador paga à vista e recebe o imóvel com débitos de ITR quitados.",
        "O arrematante paga o preço e o juízo quita os débitos de ITR com o valor.",
        "O comprador paga a comissão do leiloeiro e o vendedor quita os débitos de IPTU.",
        "O arrematante paga o lance, recebe a carta e o imóvel com todos os débitos de IPTU baixados.",
        "O comprador paga somente o ITBI, os débitos de ITR serão quitados pelo vendedor.",
        "O comprador assume o imóvel com os débitos de ITR quitados.",
        "Comprador responsável pelo ITBI e vendedor pelos débitos de ITR.",
        "O comprador paga o sinal e recebe a escritura após quitação dos débitos de IPTU pelo vendedor.",
        "O comprador paga o preço e os débitos de ITR são do vendedor.",
        "IPTU e ITR a vencer correm por conta do arrematante.",
        "O comprador paga o ITBI e recebe o sítio sem débitos.",
        "O arrematante paga o preço, e o vendedor entrega o imóvel com débitos de ITR baixados.",
        "O comprador paga o preço e os débitos de IPTU serão do banco.",
        "O comprador assume o financiamento, com débitos de ITR pagos pelo vendedor.",
        "O arrematante paga apenas o lance, pois os débitos de ITR se sub-rogam no preço.",
        "O comprador paga a entrada na assinatura do contrato, após a baixa dos débitos.",
        "Não ficando o arrematante com a responsabilidade pelos débitos de ITR.",
        "Débitos quitados, nada devendo o arrematante.",
        "O arrematante não responde pelos débitos anteriores.",
        "Fica o arrematante isento dos débitos de ITR.",
        "O arrematante paga o lance, a comissão e as custas; os débitos de ITR se sub-rogam no preço.",
        "O comprador paga o preço à vista. Não há débitos de ITR.",
        "O arrematante é responsável pela desocupação, e os débitos de ITR são do executado.",
        "O comprador paga a escritura e o registro, sem débitos de ITR.",
        "Os débitos de ITR não são do arrematante.",
        "Os débitos de ITR são do executado, e a comissão é do arrematante.",
        "Arrematante isento de débitos de ITR por conta do executado.",
        "O arrematante recebe o imóvel livre de débitos de ITR.",
        "Não recaem sobre o arrematante os débitos de ITR anteriores.",
        "Os débitos de ITR vincendos serão do arrematante.",
        "Comissão por conta do arrematante. Não há débitos de ITR.",
        "Não se apuraram débitos de ITR a cargo do arrematante.",
        "O imóvel é entregue livre de ônus e de débitos ao arrematante.",
        "Os débitos de ITR serão pagos pelo vendedor, sem ônus para o arrematante.",
        "O arrematante recebe o bem livre de quaisquer ônus, inclusive débitos de ITR.",
        "O arrematante assume o imóvel livre de ônus, inclusive débitos de ITR.",
        "O imóvel é vendido livre de ônus e débitos, por conta do arrematante apenas a comissão.",
        "A venda é livre de ônus, e os débitos de ITR se sub-rogam no preço pago pelo arrematante.",
    ],
    "indisponibilidade": [
        "Imóvel indisponível aos domingos.",
        "Cancelada a indisponibilidade da Av.7, decretada por liminar.",
        "Cancelada a indisponibilidade da Av.7 em razão da revogação da liminar.",
        "A indisponibilidade da Av.7 foi levantada por sentença transitada em julgado.",
        "A matrícula não apresenta registro de penhoras nem de indisponibilidades.",
        "Não se encontrou averbação de indisponibilidade.",
        "Nada consta quanto a indisponibilidade de bens.",
        "Não foram identificadas ordens de indisponibilidade em nome do executado.",
        "Indisponibilidade: não há registro.",
        "Indisponibilidade de bens: nenhuma.",
        "Imóvel indisponível para visitas durante a colheita.",
        "A indisponibilidade da Av.7 foi levantada por decisão definitiva.",
        "A certidão não menciona penhora, arresto ou indisponibilidade.",
        "Não pesa sobre o imóvel qualquer indisponibilidade.",
        "Inexiste indisponibilidade sobre o bem.",
        "O imóvel não está indisponível.",
        "A certidão da matrícula não registra hipoteca, penhora, arresto, sequestro ou indisponibilidade.",
        "Em pesquisa à CNIB não foi localizada indisponibilidade em nome do proprietário.",
        "Não constam ônus, tampouco indisponibilidade.",
        "Sem registro de indisponibilidade.",
        "Não se localizou penhora, arresto nem indisponibilidade.",
        "Sem penhoras, indisponibilidade ou arresto.",
    ],
    "passivo_ambiental": [
        "Passivo ambiental: não há.",
        "Passivo ambiental: nada consta.",
        "Multa ambiental: não consta.",
        "Passivo ambiental: não identificado.",
        "A vistoria não constatou desmatamento.",
        "Desmatamento: não houve.",
        "Não há área degradada.",
        "Imóvel sem área degradada.",
        "Não consta multa ambiental.",
        "Não foi identificado passivo ambiental na vistoria.",
        "Não há notícia de multa ambiental.",
        "Não há registro de embargo ambiental.",
        "Não se constatou multa nem embargo ambiental.",
        "Não se verificou desmatamento.",
        "Não se identificaram autos de infração ambiental.",
    ],
    "arrendamento": [
        "Arrendamento: não possui.",
        "Arrendamento: nenhum.",
        "Arrendamento rural: nada consta na matrícula.",
        "Comodato: não.",
        "Excelente área para arrendamento.",
        "Forte procura por arrendamento na região.",
        "Oportunidade de renda com arrendamento de pasto.",
        "Ideal para lazer, pecuária ou arrendamento.",
        "Boa opção para quem busca renda de arrendamento.",
        "Com vocação para arrendamento rural.",
        "Ficam intimados o executado, eventuais arrendatários, credores e demais interessados.",
        "Ficam intimados os credores, ocupantes, arrendatários e demais interessados.",
        "Serão cientificados os credores, arrendatários do imóvel, se houver, e terceiros.",
        "Solo fértil, bom para arrendamento.",
        "Área com perfil para arrendamento agrícola.",
        "Possibilidade de arrendamento a produtores vizinhos.",
        "Serve para arrendamento ou criação de gado.",
        "Não há arrendamento.",
        "Serão intimados o credor, o arrendatário rural, o locatário e demais interessados.",
        "Serão intimados o credor, o arrendatário, o locatário e demais interessados.",
        "Não se constatou arrendamento na vistoria.",
        "Não foi informado arrendamento.",
        "Não há notícia de arrendamento.",
        "Não se identificou contrato de arrendamento.",
        "Não se localizou contrato de arrendamento ou parceria.",
        "Não se apurou a existência de arrendamento.",
    ],
    "fracao_ideal": [
        "Valor mínimo de 50% do bem avaliado.",
        "Preço não inferior a 50% do imóvel avaliado.",
        "Lance mínimo correspondente a 60% do bem.",
        "Lances a partir de 50% do bem.",
        "Entrada de 30% do imóvel e o restante em 12 parcelas.",
        "Ficam intimados os condôminos, titulares de fração ideal, credores e demais interessados.",
        "Lance mínimo de 50% da avaliação.",
        "Descrição: 50% da fazenda com pastagem e 50% com mata.",
        "Pagamento de 50% do valor do imóvel em 30 dias.",
        "Valor mínimo: 60% do imóvel avaliado.",
        "Valor da avaliação do imóvel: R$ 100.000,00; lance mínimo de 50%.",
        "Não serão aceitos lances inferiores a 50% do valor do imóvel.",
        "Não se trata de fração ideal.",
    ],
    "condominio_rural": [
        "Sítio vizinho a chácaras de recreio.",
        "Cercado de mata e chácaras de recreio.",
        "Confronta com loteamento de chácaras.",
        "Próximo à rodovia e a loteamento de chácaras.",
        "Vizinhança formada por chácaras de recreio.",
        "Próximo a loteamentos e chácaras de recreio.",
        "Não se trata de condomínio de chácaras.",
    ],
    "recurso_pendente": [
        "Recurso pendente: não há.",
        "Não há recurso pendente.",
        "Sem recursos pendentes.",
        "Não se identificou recurso pendente.",
    ],
}


def _casos(grupos):
    return [(sinal, texto) for sinal, textos in grupos.items() for texto in textos]


@pytest.mark.parametrize("sinal, texto", _casos(TERCEIRA_ACENDE))
def test_exclusao_longe_da_mencao_nao_cala_o_risco(sinal, texto):
    assert sinal in coletor(SITIO + texto)
    assert sinal in por_id(do_anuncio(texto))
    assert sinal in por_id(analise(edital=texto))


@pytest.mark.parametrize("sinal, texto", _casos(TERCEIRA_CONFERE))
def test_resposta_de_quem_nao_sabe_e_pessoa_so_intimada_ficam_por_confirmar(sinal, texto):
    for achado in (por_id(do_anuncio(texto)), por_id(analise(edital=texto))):
        assert achado[sinal]["titulo"].startswith("A confirmar:")
    assert sinal in por_id(do_anuncio(texto, [sinal]))


@pytest.mark.parametrize("sinal, texto", _casos(TERCEIRA_LIMPO))
def test_imovel_limpo_continua_limpo_na_terceira_passada(sinal, texto):
    assert sinal not in coletor(SITIO + texto)
    assert sinal not in por_id(do_anuncio(texto))
    assert sinal not in por_id(analise(edital=texto))
