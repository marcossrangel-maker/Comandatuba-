"""Extratores determinísticos sobre editais, matrículas e laudos sintéticos (todos fictícios)."""
import json
import re

import pytest

from garimpo.dd.extrair import Evidencia, extrair, mascarar_documentos
from garimpo.dd.pdf import DocumentoLido, ler_pdf, ler_texto
from test_dd_pdf import pdf_com_texto


def cnj(sequencial, ano=2024, origem="0048", segmento="8", tribunal="26"):
    base = int(f"{sequencial:07d}{ano}{segmento}{tribunal}{origem}")
    return f"{sequencial:07d}-{98 - (base * 100) % 97:02d}.{ano}.{segmento}.{tribunal}.{origem}"


PROCESSO = cnj(1001234)
AGRAVO = cnj(2000111, origem="0000")

JUDICIAL = f"""EDITAL DE LEILÃO JUDICIAL ELETRÔNICO
2ª Vara Cível da Comarca de Atibaia
Processo nº {PROCESSO}
EXEQUENTE: Banco Fictício S.A.
EXECUTADO: JOÃO DA SILVA PEREIRA, CPF 123.456.789-09
Ação de execução de título extrajudicial.
DO BEM: Parte ideal correspondente a 50% do imóvel rural denominado Sítio Boa Vista, com área total de 5 alqueires paulistas, matrícula nº 12.345 do Registro de Imóveis de Atibaia, CCIR 638.012.004.561-8, NIRF 1.234.567-8.
ÔNUS: R.5 - hipoteca em favor do Banco Fictício S.A.; R.7 - penhora exequenda; Av.8 - indisponibilidade de bens.
AVALIAÇÃO: R$ 800.000,00 (maio de 2025), atualizada até 10/01/2027 para R$ 845.300,00.
OCUPAÇÃO: O imóvel encontra-se ocupado pelo coproprietário José Carlos Almeida.
1º Leilão: início em 01/03/2027 às 14h00 e encerramento em 04/03/2027 às 14h00.
2º Leilão: encerramento em 25/03/2027 às 14h00, com lances não inferiores a 60% (sessenta por cento) da avaliação atualizada.
DA COMISSÃO: A comissão do leiloeiro é de 5% sobre o valor da arrematação.
DO PAGAMENTO: à vista ou parcelado, com entrada de 25% e saldo em até 30 meses, nos termos do art. 895 do CPC.
DOS DÉBITOS: Os débitos de IPTU e ITR sub-rogam-se no preço da arrematação. Eventuais despesas de desocupação correrão por conta do arrematante.
Dos autos não consta recurso ou causa pendente de julgamento. Conforme Agravo de Instrumento {AGRAVO}, o preço vil é o inferior a 50%.
"""

EXTRAJUDICIAL = """EDITAL DE LEILÃO EXTRAJUDICIAL - LEI 9.514/97
Credor fiduciário: Banco Exemplo S.A.
Devedor fiduciante: CARLOS EDUARDO NOGUEIRA
Imóvel: Chácara com área de 24.200,00 m², matrícula 999 do Registro de Imóveis de Itu. Consolidação da propriedade averbada em 02/02/2026.
1º leilão dia 10/02/2027 às 10:00 e 2º leilão dia 24/02/2027 às 10:00, pelo valor da dívida.
Pagamento somente à vista. Comissão de 5% ao leiloeiro, matrícula JUCESP 1234.
O imóvel está ocupado. A desocupação correrá por conta do arrematante.
Os débitos de IPTU e condomínio anteriores à arrematação ficarão a cargo do arrematante.
"""

VENDA_DIRETA = """EDITAL DE VENDA DIRETA ONLINE - IMÓVEIS DO BANCO
Fazenda Santa Rita, zona rural de Itapetininga. Área total: 48,40 ha. Matrícula: 5555 - 1º CRI de Itapetininga.
Valor de avaliação: R$ 1.500.000,00. Valor de venda: R$ 900.000,00. Envie sua proposta.
Imóvel com gravame/penhora/indisponibilidade averbada na matrícula. Regularização por conta do adquirente.
Regularização de CCIR, ITR, CAR, reserva legal e georreferenciamento por conta do adquirente.
"""

NEGATIVO = """EDITAL DE LEILÃO
O imóvel está livre de ocupação. Não há arrendamento. Não há penhora, arrendamento ou usufruto sobre o bem.
Cabe ao interessado verificar a existência de eventuais débitos, passivos ambientais, ocupantes ou parte ideal.
Caso o imóvel seja objeto de fração ideal, o coproprietário terá preferência na arrematação.
Os interessados deverão verificar se há necessidade de georreferenciamento. O imóvel é entregue livre de hipotecas.
Eventuais ocupantes serão intimados. Venda no estado de ocupação e conservação em que se encontra.
Ficam intimados os credores hipotecários e o titular de usufruto. O arrematante poderá usar recursos próprios.
Não constam autuações ambientais nem recursos pendentes de julgamento. O leiloeiro atende pelo sítio do leiloeiro.
"""

MATRICULA = f"""REGISTRO DE IMÓVEIS DE BRAGANÇA PAULISTA
MATRÍCULA Nº 45.678 - LIVRO 2 - REGISTRO GERAL
IMÓVEL: Gleba de terras com a área de 10,0 alqueires, neste município. REGISTRO ANTERIOR: matrícula 1.111.
PROPRIETÁRIOS: ANTONIO MOREIRA LIMA, brasileiro, casado, CPF 111.222.333-44.
R.1/45.678 - Em 10/01/2000. Doação com reserva de usufruto em favor de MARIA MOREIRA LIMA.
Av.2/45.678 - Em 05/05/2010. Cancelamento do usufruto, em razão do falecimento da usufrutuária.
R.3/45.678 - Em 03/03/2012. HIPOTECA em favor de Banco Exemplo S.A., para garantir a quitação da dívida.
Av.4/45.678 - Em 09/09/2018. Averba-se o cancelamento da hipoteca objeto do
R.3, em virtude do pagamento.
Av.5/45.678 - Em 10/10/2019. RETIFICAÇÃO. O imóvel passa a ter a área de 22,35 hectares.
R.6/45.678 - Em 01/06/2023. PENHORA da parte ideal de 50% do imóvel, processo {PROCESSO}.
Av.7/45.678 - Em 02/07/2024. INDISPONIBILIDADE de bens.
R.8/45.678 - Em 03/08/2024. ALIENAÇÃO FIDUCIÁRIA em favor do Banco Exemplo S.A.
Av.9/45.678 - Em 04/04/2025. Georreferenciamento: o imóvel foi certificado pelo INCRA.
"""

LAUDO = f"""LAUDO DE AVALIAÇÃO
Processo {PROCESSO} - Vara Única do Foro de Piracaia
Sítio com área total de 3 ha, 45 a e 20 ca, objeto da matrícula nº 777.
Na vistoria, o imóvel encontrava-se desocupado. Não há arrendamento.
Valor das benfeitorias: R$ 90.000,00. Valor total do imóvel: R$ 410.000,00. Data da avaliação: 12 de agosto de 2025.
"""


def ler(texto, tipo, **kw):
    return extrair(ler_texto(texto), tipo, **kw)


def conferir_formato(ex):
    """Invariantes que valem para qualquer extração."""
    assert set(ex.fatos) == set(ex.evidencias)
    assert ex.sinais == set(ex.evidencias_sinais) == set(ex.certeza_sinais)
    for grupo in (ex.evidencias, ex.evidencias_sinais):
        for chave, evidencias in grupo.items():
            assert evidencias, chave
            for ev in evidencias:
                assert isinstance(ev, Evidencia)
                assert 0 < len(ev.trecho) <= 240
                assert re.search(r", p\. \d+$", ev.fonte)
    despejo = json.dumps(
        [ex.fatos, ex.avisos, [e.trecho for g in (ex.evidencias, ex.evidencias_sinais) for v in g.values() for e in v]],
        ensure_ascii=False,
    )
    assert "\u2014" not in despejo
    assert not re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", despejo)
    return despejo


@pytest.mark.parametrize("texto,tipo", [(JUDICIAL, "edital"), (EXTRAJUDICIAL, "edital"), (VENDA_DIRETA, "edital"),
                                        (NEGATIVO, "edital"), (MATRICULA, "matricula"), (LAUDO, "laudo")])
def test_formato_privacidade_e_estabilidade(texto, tipo):
    ex = ler(texto, tipo)
    assert ex.reconhecido
    conferir_formato(ex)
    assert ler(texto, tipo) == ex


def test_judicial_com_fracao_ideal_e_ocupacao():
    ex = ler(JUDICIAL, "edital")
    f = ex.fatos
    assert f["processo"] == PROCESSO  # o agravo citado não vira o processo do leilão
    assert f["vara"] == "2ª Vara Cível da Comarca de Atibaia" and f["comarca"] == "Atibaia"
    assert f["natureza"] == "Execução de título extrajudicial"
    assert f["exequente"] == "Banco Fictício S.A." and f["executado"] == "JOÃO DA SILVA PEREIRA"
    assert f["matricula"] == "12345" and f["cartorio"] == "RI de Atibaia"
    assert f["ccir"] == "638.012.004.561-8" and f["cib"] == "1.234.567-8"
    assert f["area_ha"] == pytest.approx(12.1) and f["area_origem"] == "edital"
    assert f["area_texto"] == "5 alqueires paulistas" and f["area_unidade"] == "alqueire"
    # 10/01/2027 é a data da atualização do valor; a avaliação original só diz "maio de 2025", que não vira data
    assert f["avaliacao"] == 845300.0 and f["avaliacao_original"] == 800000.0 and "avaliacao_data" not in f
    assert any("só informa mês e ano" in aviso for aviso in ex.avisos)
    assert f["ocupacao"] == "ocupado" and f["fracao_pct"] == 50.0
    assert f["lance_minimo_pct"] == 60.0 and f["comissao_pct"] == 5.0
    assert f["parcelamento"] == "Admitido: entrada de 25%; saldo em até 30 parcelas."
    assert f["pracas"] == [
        {"n": 1, "inicio": "2027-03-01T14:00:00-03:00", "data": "2027-03-04T14:00:00-03:00"},
        {"n": 2, "data": "2027-03-25T14:00:00-03:00"},
    ]
    # a hipoteca é do banco que executa: o nome do credor é o do exequente
    assert f["onus"] == ["Hipoteca (R.5, em favor do exequente)", "Penhora (R.7, a deste processo)", "Indisponibilidade (Av.8)"]
    assert "sub-rogam" in f["debitos"]
    # hipoteca e penhora são do próprio exequente: não há "outros credores"; a indisponibilidade tem sinal próprio
    assert ex.sinais == {"fracao_ideal", "ocupado", "indisponibilidade"}
    assert set(ex.certeza_sinais.values()) == {"alta"}
    assert "indisponibilidade" in ex.evidencias_sinais["indisponibilidade"][0].trecho.lower()
    assert "Parte ideal correspondente a 50%" in ex.evidencias_sinais["fracao_ideal"][0].trecho


def test_nomes_so_aparecem_nos_fatos_de_parte():
    ex = ler(JUDICIAL, "edital")
    despejo = conferir_formato(ex)
    assert "José Carlos" not in despejo and "Almeida" not in despejo
    assert despejo.count("JOÃO DA SILVA") == 1  # só em fatos["executado"]
    assert "[nome omitido]" in ex.evidencias_sinais["ocupado"][0].trecho
    assert all("JOÃO" not in a for a in ex.avisos)


@pytest.mark.parametrize("trecho,nome", [
    ("O imóvel está ocupado por Benedito Ramos.", "Benedito"),
    ("Arrendado a Sebastião de Oliveira até 2028.", "Oliveira"),
    ("A Sra. Zuleide Fontes está ocupando o imóvel, que se encontra ocupado.", "Zuleide"),
    ("Imóvel ocupado. Proprietário: Kleberson Matos, brasileiro, casado.", "Kleberson"),
])
def test_nome_mascarado_nos_trechos(trecho, nome):
    ex = ler("EDITAL DE LEILÃO. Lance mínimo ao arrematante. " + trecho, "edital")
    assert ex.sinais
    assert nome not in conferir_formato(ex)


def test_mascarar_documentos_mantem_o_comprimento():
    texto = "CPF 123.456.789-09, CNPJ 12.345.678/0001-95, CPF nº 12345678909, RG 12.345.678-9, processo " + PROCESSO
    mascarado = mascarar_documentos(texto)
    assert len(mascarado) == len(texto)
    for numero in ("123.456.789-09", "12.345.678/0001-95", "12345678909", "12.345.678-9"):
        assert numero not in mascarado
    assert "***.***.***-**" in mascarado and PROCESSO in mascarado
    assert mascarar_documentos("CCIR 638.012.004.561-8") == "CCIR 638.012.004.561-8"


def test_extrajudicial_com_consolidacao():
    ex = ler(EXTRAJUDICIAL, "edital")
    f = ex.fatos
    assert f["natureza"] == "Alienação fiduciária (leilão extrajudicial)"
    assert f["exequente"] == "Banco Exemplo S.A." and f["executado"] == "CARLOS EDUARDO NOGUEIRA"
    assert f["matricula"] == "999"  # a matrícula do leiloeiro na JUCESP não entra
    assert f["area_ha"] == pytest.approx(2.42) and f["area_unidade"] == "m2"
    assert f["parcelamento"].startswith("Não admitido")
    assert f["ocupacao"] == "ocupado" and f["comissao_pct"] == 5.0
    assert [p["n"] for p in f["pracas"]] == [1, 2]
    assert "processo" not in f and "vara" not in f and "lance_minimo_pct" not in f
    assert ex.sinais == {"ocupado", "debitos_arrematante"}
    assert ex.certeza_sinais["debitos_arrematante"] == "alta"
    assert "CARLOS EDUARDO" not in json.dumps([e.trecho for v in ex.evidencias_sinais.values() for e in v])


def test_venda_direta_de_banco():
    ex = ler(VENDA_DIRETA, "edital")
    f = ex.fatos
    assert f["area_ha"] == pytest.approx(48.4) and f["matricula"] == "5555"
    assert f["cartorio"] == "1º RI de Itapetininga"
    assert f["avaliacao"] == 1_500_000.0  # o valor de venda não é a avaliação
    assert f["onus"] == ["Penhora", "Indisponibilidade"]
    assert "georreferenciado" not in f  # passar a providência ao comprador não prova que falta
    assert ex.certeza_sinais["sem_georreferenciamento"] == "baixa"
    assert ex.certeza_sinais["indisponibilidade"] == "alta"
    assert "penhoras_multiplas" not in ex.sinais  # uma penhora e uma indisponibilidade não são "outros credores"
    assert "debitos_arrematante" not in ex.sinais or ex.certeza_sinais["debitos_arrematante"] == "baixa"


def test_clausulas_negativas_e_de_praxe_nao_geram_sinal():
    ex = ler(NEGATIVO, "edital")
    assert ex.sinais == set()
    assert "onus" not in ex.fatos
    assert ex.fatos["ocupacao"] == "desocupado"  # "livre de ocupação"


@pytest.mark.parametrize("frase", [
    "O imóvel não possui ocupantes.",
    "Não há ocupantes no imóvel.",
])
def test_sem_ocupantes_e_desocupado(frase):
    ex = ler("EDITAL DE LEILÃO. Lance ao arrematante. " + frase, "edital")
    assert ex.fatos["ocupacao"] == "desocupado" and "ocupado" not in ex.sinais


def test_desocupacao_de_praxe_nao_afirma_ocupacao():
    ex = ler("EDITAL DE LEILÃO. Lance. A desocupação do imóvel correrá por conta do arrematante.", "edital")
    assert "ocupacao" not in ex.fatos and "ocupado" not in ex.sinais
    assert any("cláusula geral" in a for a in ex.avisos)


@pytest.mark.parametrize("frase,sinal", [
    ("O imóvel está arrendado a terceiro, devendo o interessado verificar os termos do contrato.", "arrendamento"),
    ("Há agravo de instrumento pendente de julgamento.", "recurso_pendente"),
    ("Há auto de infração ambiental e área embargada pelo IBAMA.", "passivo_ambiental"),
    ("O imóvel não está georreferenciado.", "sem_georreferenciamento"),
    ("Venda da posse do imóvel, sem título registrado.", "direitos_possessorios"),
    ("Leilão da nua-propriedade do imóvel.", "nua_propriedade"),
    ("Chácara em condomínio de chácaras de recreio.", "condominio_rural"),
    ("O imóvel não possui matrícula.", "sem_matricula"),
    ("Bem: 1/6 (um sexto) do imóvel rural.", "fracao_ideal"),
])
def test_cada_risco_afirmado_gera_o_sinal(frase, sinal):
    ex = ler("EDITAL DE LEILÃO. Lance ao arrematante. " + frase, "edital")
    assert sinal in ex.sinais
    assert ex.evidencias_sinais[sinal][0].trecho


def test_meacao_resguardada_no_preco_nao_e_fracao():
    ex = ler("EDITAL DE LEILÃO. A meação do cônjuge será resguardada sobre o produto da venda. Lance.", "edital")
    assert "fracao_ideal" not in ex.sinais


def test_hipoteca_com_credor_intimado_continua_na_lista():
    ex = ler("EDITAL DE LEILÃO. Consta R.4 hipoteca, cujo credor será intimado. Lance ao arrematante.", "edital")
    assert ex.fatos["onus"] == ["Hipoteca (R.4)"]


def test_processo_com_digito_errado_nao_entra():
    errado = PROCESSO.replace("-", "-9", 1)[:]
    errado = f"{PROCESSO[:8]}{(int(PROCESSO[8:10]) + 1) % 100:02d}{PROCESSO[10:]}"
    ex = ler(f"EDITAL DE LEILÃO. Processo nº {errado}. Lance ao arrematante.", "edital")
    assert "processo" not in ex.fatos
    assert any("dígitos verificadores" in a for a in ex.avisos)


def test_processo_de_precedente_nao_entra():
    ex = ler(f"EDITAL DE LEILÃO. Lance. Nesse sentido o Agravo de Instrumento {AGRAVO}.", "edital")
    assert "processo" not in ex.fatos and ex.avisos


@pytest.mark.parametrize("texto,hectares", [
    ("com área de 2 alqueires paulistas", 4.84),
    ("com área de 10 alqueires", 24.2),
    ("com área de 48.400,00 m²", 4.84),
    ("com área total de 12,5 hectares", 12.5),
])
def test_conversao_de_areas(texto, hectares):
    ex = ler(f"EDITAL DE LEILÃO. Sítio {texto}. Lance ao arrematante.", "edital")
    assert ex.fatos["area_ha"] == pytest.approx(hectares)
    assert ("alqueire paulista" in " ".join(ex.avisos)) == texto.endswith("10 alqueires")


def test_modulo_fiscal_nao_e_a_area():
    ex = ler("EDITAL DE LEILÃO. Sítio com área de 7,2 ha. Módulo fiscal: 22 ha; fração mínima de parcelamento 2 ha. Lance.",
             "edital")
    assert ex.fatos["area_ha"] == pytest.approx(7.2)


def test_matricula_considera_cancelamentos_e_retificacao():
    ex = ler(MATRICULA, "matricula")
    f = ex.fatos
    assert f["matricula"] == "45678" and f["cartorio"] == "RI de Bragança Paulista"
    assert f["area_ha"] == pytest.approx(22.35) and f["area_origem"] == "matricula"
    assert f["onus"] == [
        f"Penhora (R.6, processo {PROCESSO}, sobre parte ideal de 50%)",
        "Indisponibilidade (Av.7)",
        "Alienação fiduciária (R.8)",
    ]
    assert f["georreferenciado"] is True
    assert f["fracao_pct"] == 50.0
    # o usufruto e a hipoteca foram cancelados
    assert "nua_propriedade" not in ex.sinais
    assert ex.certeza_sinais["fracao_ideal"] == "alta"
    assert ex.certeza_sinais["indisponibilidade"] == "alta"
    assert ex.evidencias_sinais["indisponibilidade"][0].trecho.startswith("Av.7")
    assert "penhoras_multiplas" not in ex.sinais  # a hipoteca foi cancelada e só há uma penhora
    # o processo da penhora não é apresentado como o do leilão, e a matrícula não nomeia partes
    assert not {"processo", "exequente", "executado", "ocupacao"} & set(f)
    despejo = conferir_formato(ex)
    assert "MOREIRA" not in despejo


def test_matricula_com_usufruto_em_vigor():
    texto = ("REGISTRO DE IMÓVEIS DE ITU. MATRÍCULA 321.\nIMÓVEL: Sítio com 5 ha.\n"
             "R.1/321 - Em 02/02/2015. Doação com reserva de usufruto.\n"
             "R.2/321 - Em 03/03/2016. Servidão de passagem.")
    ex = ler(texto, "matricula")
    assert ex.certeza_sinais["nua_propriedade"] == "alta"
    assert ex.fatos["onus"] == ["Usufruto (R.1)", "Servidão (R.2)"]


def test_cancelamento_sem_indicar_o_ato_mantem_os_onus_e_avisa():
    texto = ("REGISTRO DE IMÓVEIS DE ITU. MATRÍCULA 321.\n"
             "R.1/321 - PENHORA do imóvel.\nR.2/321 - PENHORA do imóvel.\n"
             "Av.3/321 - Cancelamento de penhora.")
    ex = ler(texto, "matricula")
    assert ex.fatos["onus"] == ["Penhora (R.1)", "Penhora (R.2)"]
    assert any("não foi possível ligar" in a for a in ex.avisos)


def test_cancelamento_pelo_numero_do_registro():
    texto = ("REGISTRO DE IMÓVEIS DE ITU. MATRÍCULA 321.\n"
             "R.1/321 - HIPOTECA.\nR.2/321 - HIPOTECA.\nAv.3/321 - Fica cancelado o registro n. 1.")
    assert ler(texto, "matricula").fatos["onus"] == ["Hipoteca (R.2)"]


def test_matricula_ato_posterior_supera_o_anterior():
    texto = ("REGISTRO DE IMÓVEIS DE ITU. MATRÍCULA 321.\n"
             "R.1/321 - ARRENDAMENTO do imóvel. O imóvel não está georreferenciado.\n"
             "Av.2/321 - Cancelamento do arrendamento objeto do R.1.\n"
             "Av.3/321 - Averbação do georreferenciamento certificado pelo INCRA.")
    ex = ler(texto, "matricula")
    assert "sem_georreferenciamento" not in ex.sinais
    assert ex.certeza_sinais["arrendamento"] == "baixa"


@pytest.mark.parametrize("frase", [
    "O imóvel poderá estar ocupado.",
    "Não consta dos autos se o imóvel está ocupado.",
    "Não há informações sobre a ocupação do imóvel.",
    "Caso o imóvel se encontre ocupado, a desocupação será do arrematante.",
])
def test_ocupacao_em_duvida_nao_vira_fato(frase):
    ex = ler("EDITAL DE LEILÃO. Lance ao arrematante. " + frase, "edital")
    assert "ocupacao" not in ex.fatos and "ocupado" not in ex.sinais


def test_se_reflexivo_nao_e_condicao():
    ex = ler("EDITAL DE LEILÃO. Lance. O sítio se encontra arrendado e ocupado por terceiro.", "edital")
    assert {"arrendamento", "ocupado"} <= ex.sinais


@pytest.mark.parametrize("frase", [
    "O interessado deve consultar a Central Nacional de Indisponibilidade de Bens.",
    "Em caso de indisponibilidade do sistema, o leilão será prorrogado.",
    "Não poderá arrematar quem tiver indisponibilidade de bens decretada.",
])
def test_indisponibilidade_de_outra_coisa_nao_e_gravame(frase):
    ex = ler("EDITAL DE LEILÃO. Lance ao arrematante. " + frase, "edital")
    assert "onus" not in ex.fatos and not {"penhoras_multiplas", "indisponibilidade"} & ex.sinais


def test_acao_sobre_o_imovel_na_matricula():
    texto = ("REGISTRO DE IMÓVEIS DE ITU. MATRÍCULA 321.\n"
             "Av.1/321 - Averba-se a existência de ação reivindicatória sobre o imóvel.")
    assert "recurso_pendente" in ler(texto, "matricula").sinais


def test_laudo():
    ex = ler(LAUDO, "laudo")
    f = ex.fatos
    assert f["processo"] == PROCESSO and f["comarca"] == "Piracaia"
    assert f["avaliacao"] == 410000.0 and f["avaliacao_data"] == "2025-08-12"
    assert f["area_ha"] == pytest.approx(3.452) and f["matricula"] == "777"
    assert f["ocupacao"] == "desocupado"
    assert ex.sinais == set()
    assert not {"comissao_pct", "parcelamento", "pracas"} & set(f)


def test_preco_vil_so_em_edital_judicial():
    base = "2º Leilão: lances a partir de 40% da avaliação. Arrematante."
    judicial = ler(f"EDITAL DE LEILÃO. Vara Única da Comarca de Itu. Processo {PROCESSO}. {base}", "edital")
    assert "preco_vil_risco" in judicial.sinais
    assert "preco_vil_risco" not in ler(f"EDITAL DE LEILÃO. {base}", "edital").sinais


def test_redacao_usual_das_duas_pracas():
    ex = ler(
        "EDITAL DE 1º e 2º LEILÃO. O 1º Leilão terá início no dia 10/03/2027 às 14h00 e se encerrará dia 13/03/2027 "
        "às 14h00, com lances iguais ou superiores ao valor da avaliação; não havendo lances, seguirá sem interrupção "
        "o 2º Leilão, que se encerrará em 02/04/2027 às 14h00, desde que acima de 60% do valor da avaliação.",
        "edital",
    )
    assert ex.fatos["lance_minimo_pct"] == 60.0
    assert ex.fatos["pracas"] == [
        {"n": 1, "inicio": "2027-03-10T14:00:00-03:00", "data": "2027-03-13T14:00:00-03:00"},
        {"n": 2, "data": "2027-04-02T14:00:00-03:00"},
    ]


def test_varios_lotes_nao_misturam_dados():
    ex = ler("EDITAL DE LEILÃO. Lances.\nLote 1 - Sítio A com 3 ha, matrícula 10.\n"
             "Lote 2 - Sítio B com 9 ha, matrícula 11, fração ideal de 50% do imóvel.", "edital")
    assert not {"matricula", "area_ha", "fracao_pct"} & set(ex.fatos)
    assert ex.certeza_sinais["fracao_ideal"] == "baixa"
    assert any("vários lotes" in a for a in ex.avisos)


def test_catalogo_com_muitas_matriculas_nao_escolhe_um_imovel():
    linhas = " ".join(f"Sítio número {i} com área de {i} ha, matrícula {100 + i} do CRI de Itu." for i in range(1, 6))
    ex = ler("EDITAL DE LEILÃO. Lances. " + linhas, "edital")
    assert not {"matricula", "area_ha"} & set(ex.fatos)
    assert any("vários lotes" in a for a in ex.avisos)


def test_fonte_com_pagina_titulo_e_url_a_partir_de_pdf():
    paginas = [
        ["EDITAL DE LEILÃO - cabeçalho do leiloeiro fictício", "Condições gerais da venda e dos lances pela internet."] * 3,
        ["EDITAL DE LEILÃO - cabeçalho do leiloeiro fictício", "O imóvel está arrendado a terceiro até 2028."],
    ]
    doc = ler_pdf(pdf_com_texto(paginas))
    ex = extrair(doc, "edital", titulo="Edital retificado", url="https://exemplo.invalid/edital.pdf")
    ev = ex.evidencias_sinais["arrendamento"][0]
    assert ev.fonte == "Edital retificado, p. 2"
    assert ev.para_dict() == {"trecho": ev.trecho, "fonte": ev.fonte, "url": "https://exemplo.invalid/edital.pdf"}
    assert "url" not in ler(LAUDO, "laudo").evidencias["matricula"][0].para_dict()


def test_cabecalho_repetido_nao_multiplica_penhoras():
    paginas = "\f".join(
        f"Leilão do imóvel com penhora averbada\nPágina {i}\nTexto corrido da cláusula {letra} do edital, sem nada relevante."
        for i, letra in enumerate("abcd", 1)
    )
    assert "penhoras_multiplas" not in ler(paginas, "edital").sinais


def test_trecho_longo_e_cortado_com_reticencias():
    ex = ler("EDITAL DE LEILÃO. Lance. " + "palavra " * 80 + "o imóvel está arrendado " + "outra " * 80, "edital")
    trecho = ex.evidencias_sinais["arrendamento"][0].trecho
    assert len(trecho) <= 240 and trecho.startswith("...") and trecho.endswith("...") and "arrendado" in trecho


def test_documento_ilegivel_ou_de_outro_tipo():
    ex = extrair(DocumentoLido(erro="PDF protegido por senha"), "edital")
    assert not ex.fatos and not ex.sinais and not ex.reconhecido and ex.avisos
    pagina_de_erro = ler("Faça login para continuar. Sua sessão expirou e é preciso entrar novamente no portal.", "edital")
    assert not pagina_de_erro.reconhecido and any("não parece" in a for a in pagina_de_erro.avisos)
    assert not ler(JUDICIAL, "matricula").reconhecido
    digitalizado = extrair(ler_texto("x"), "matricula")
    assert any("digitalizado" in a for a in digitalizado.avisos)
    assert extrair(ler_texto(LAUDO), "certidao").tipo == "outro"


@pytest.mark.parametrize("frase", [
    "O imóvel encontra-se livre de arrendamento, parceria ou comodato.",
    "Não há arrendamento, parceria ou comodato.",
    "O sítio encontra-se livre de qualquer arrendamento, parceria ou comodato.",
])
def test_negacao_alcanca_todos_os_termos_da_enumeracao(frase):
    ex = ler("EDITAL DE LEILÃO judicial eletrônico, com lances pela internet e arrematação por quem der mais.\n" + frase,
             "edital")
    assert "arrendamento" not in ex.sinais


@pytest.mark.parametrize("frase", [
    "Não há arrendamento, mas existe contrato de comodato em vigor.",
    "O imóvel está sem benfeitorias, com parceria agrícola em vigor.",
])
def test_negacao_de_um_termo_nao_apaga_o_outro_afirmado(frase):
    ex = ler("EDITAL DE LEILÃO judicial eletrônico, com lances pela internet e arrematação por quem der mais.\n" + frase,
             "edital")
    assert "arrendamento" in ex.sinais


_CABECA_DE_EDITAL = "EDITAL DE LEILÃO judicial eletrônico, com lances pela internet e arrematação por quem der mais.\n"


@pytest.mark.parametrize("clausula", [
    "No 2º leilão não serão aceitos lances inferiores a 58,15% do valor da avaliação (R$ 1.699.900,00).",
    "O lance mínimo será de 60% da avaliação, ou seja, R$ 1.754.100,00.",
    "Lance mínimo: metade do valor da avaliação, equivalente a R$ 1.461.750,00.",
    "Serão aceitos lances a partir de 50% (cinquenta por cento) do valor atualizado da avaliação (R$ 1.461.750,00).",
])
def test_montante_de_um_percentual_nao_vira_avaliacao(clausula):
    so_a_clausula = ler(_CABECA_DE_EDITAL + clausula, "edital")
    assert "avaliacao" not in so_a_clausula.fatos
    com_rotulo = ler(_CABECA_DE_EDITAL + "Avaliação: R$ 2.923.500,00 em 14/05/2025.\n" + clausula, "edital")
    assert com_rotulo.fatos["avaliacao"] == 2923500
    assert com_rotulo.fatos["avaliacao_data"] == "2025-05-14"
    assert not any("mais de um valor" in a for a in com_rotulo.avisos)


@pytest.mark.parametrize("clausula", [
    "O lance mínimo é de 60% do valor da avaliação, que é de R$ 2.000.000,00.",
    "Valor da avaliação (R$ 2.000.000,00) em março.",
])
def test_avaliacao_dita_junto_do_percentual_continua_lida(clausula):
    assert ler(_CABECA_DE_EDITAL + clausula, "edital").fatos["avaliacao"] == 2000000


@pytest.mark.parametrize("frase, afirma", [
    ("Pesam sobre o imóvel penhoras de outros processos.", True),
    ("Constam da matrícula outras penhoras em favor de terceiros.", True),
    ("Não há outras penhoras sobre o imóvel.", False),
    ("Cabe ao interessado verificar a existência de outras penhoras.", False),
    ("Eventuais outras penhoras serão levantadas pelo juízo.", False),
])
def test_outras_penhoras_declaradas_no_edital(frase, afirma):
    assert ("penhoras_multiplas" in ler(_CABECA_DE_EDITAL + frase, "edital").sinais) is afirma


def test_natureza_em_frase_propria_depois_do_numero_do_processo():
    texto = _CABECA_DE_EDITAL + f"Processo nº {cnj(1004218)}. Cumprimento de sentença. Lote único."
    assert ler(texto, "edital").fatos["natureza"] == "Cumprimento de sentença"


# --------------------------------------------------------------------------- #
# Sinais novos: indisponibilidade e lote que é parte de área maior
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("frase, afirma", [
    ("Consta indisponibilidade de bens averbada na matrícula do imóvel.", True),
    ("Há ordem de indisponibilidade sobre o imóvel, oriunda de outro processo.", True),
    ("Não consta indisponibilidade de bens sobre o imóvel.", False),
    ("A indisponibilidade averbada na Av.4 foi cancelada.", False),
    ("Cabe ao interessado verificar a existência de indisponibilidade de bens.", False),
])
def test_indisponibilidade_no_edital(frase, afirma):
    ex = ler(_CABECA_DE_EDITAL + frase, "edital")
    assert ("indisponibilidade" in ex.sinais) is afirma
    assert "penhoras_multiplas" not in ex.sinais
    if afirma:
        assert ex.certeza_sinais["indisponibilidade"] == "alta"
        conferir_formato(ex)


def test_indisponibilidade_cancelada_na_matricula_nao_acende_o_sinal():
    texto = ("REGISTRO DE IMÓVEIS DE ITU. MATRÍCULA Nº 4.321 - LIVRO 2.\n"
             "IMÓVEL: Sítio com área de 10 hectares.\n"
             "Av.1/4.321 - Em 02/02/2020. INDISPONIBILIDADE de bens.\n"
             "Av.2/4.321 - Em 03/03/2022. Averba-se o cancelamento da indisponibilidade objeto da Av.1.\n")
    assert "indisponibilidade" not in ler(texto, "matricula").sinais
    em_vigor = ler(texto.replace("Av.2/4.321 - Em 03/03/2022. Averba-se o cancelamento da indisponibilidade objeto da Av.1.\n", ""),
                   "matricula")
    assert em_vigor.certeza_sinais["indisponibilidade"] == "alta"
    assert em_vigor.fatos["onus"] == ["Indisponibilidade (Av.1)"]


@pytest.mark.parametrize("frase, afirma", [
    ("Consta hipoteca registrada em favor do Banco Exemplo S.A.", True),
    ("Constam três penhoras averbadas na matrícula.", True),
    ("Ficam intimados os credores hipotecários, se houver.", False),
])
def test_hipoteca_e_varias_penhoras_sao_outros_credores(frase, afirma):
    ex = ler(_CABECA_DE_EDITAL + frase, "edital")
    assert ("penhoras_multiplas" in ex.sinais) is afirma
    assert "indisponibilidade" not in ex.sinais


@pytest.mark.parametrize("frase, afirma", [
    ("O lote corresponde a uma área de 2 hectares a ser desmembrada da matrícula.", True),
    ("Gleba de 3 hectares situada dentro de uma área maior, sem matrícula própria.", True),
    ("O imóvel não faz parte de área maior.", False),
    ("Terreno ideal para desmembramento futuro, a critério do comprador.", False),
])
def test_lote_em_area_maior_no_edital(frase, afirma):
    ex = ler(_CABECA_DE_EDITAL + frase, "edital")
    assert ("maior_area" in ex.sinais) is afirma
    if afirma:
        assert ex.certeza_sinais["maior_area"] == "alta"
        conferir_formato(ex)


def test_origem_em_area_maior_na_matricula_nao_e_pendencia():
    base = ("REGISTRO DE IMÓVEIS DE ITU. MATRÍCULA Nº 4.321 - LIVRO 2.\n"
            "IMÓVEL: Sítio com área de 10 hectares, {descricao}.\n"
            "R.1/4.321 - COMPRA E VENDA.\n")
    # a matrícula que conta a própria origem já é a prova do desmembramento
    assert "maior_area" not in ler(base.format(descricao="destacado de maior área da Fazenda Fictícia"), "matricula").sinais
    # desmembramento ainda por fazer: pode indicar, e pede conferência
    pendente = ler(base.format(descricao="com parte de 2 hectares pendente de desmembramento"), "matricula")
    assert pendente.certeza_sinais["maior_area"] == "baixa"


def test_tipos_de_documento_cobrem_os_sinais_novos():
    from garimpo.dd.extrair import _SINAIS_POR_TIPO
    from garimpo.modelo import SINAIS
    for tipo in ("edital", "outro", "matricula"):
        assert {"indisponibilidade", "maior_area"} <= set(_SINAIS_POR_TIPO[tipo])
    assert "maior_area" in _SINAIS_POR_TIPO["laudo"] and "indisponibilidade" not in _SINAIS_POR_TIPO["laudo"]
    assert all(set(sinais) <= set(SINAIS) for sinais in _SINAIS_POR_TIPO.values())


# --------------------------------------------------------------------------- #
# O que o documento afirma não some, e o que é de outro não entra
# --------------------------------------------------------------------------- #

CABECA_CURTA = ("EDITAL DE LEILÃO. O leilão será eletrônico e os lances serão feitos no site do leiloeiro. "
                "Imóvel da matrícula nº 22.222. ")
CABECA_COM_JUIZO = (f"EDITAL DE LEILÃO. 2ª Vara Cível da Comarca de Atibaia. Processo nº {PROCESSO}. Exequente: Banco Fictício S.A. "
                    "O leilão será eletrônico e os lances serão feitos no site do leiloeiro. Imóvel da matrícula nº 22.222. ")
COM_EXEQUENTE = CABECA_CURTA + "Exequente: Banco Fictício S.A. "
CERTIDAO = ("REGISTRO DE IMÓVEIS DE ITU. LIVRO 2 - REGISTRO GERAL. MATRÍCULA Nº 22.222.\n"
            "Imóvel: Sítio Inventado, com área de 4,84 hectares.\n"
            "R.1 - COMPRA E VENDA. Adquirido por Fulano de Tal Inventado.\n")
CABECA_DE_LAUDO = ("Laudo de avaliação do sítio, com área de 6,27 ha, matrícula nº 22.222. "
                   "O imóvel foi vistoriado pelo perito, que percorreu as divisas e as benfeitorias. ")


def ler_edital(texto):
    return ler(texto, "edital")


@pytest.mark.parametrize("frase, pct", [
    ("Será leiloada a parte ideal do executado no imóvel, nos termos do art. 843 do CPC.", None),
    ("O leilão recai sobre a parte ideal de 1/2 do imóvel, observado o art. 843 do CPC.", 50.0),
    ("Será alienada, nos termos do art. 843 do CPC, a quota-parte do executado.", None),
    ("A fração ideal do executado vai a hasta pública, devendo o coproprietário ser intimado (art. 843 do CPC).", None),
    ("BEM: Parte ideal correspondente a 1/2 (metade) do Sítio Santa Luzia, matrícula nº 12.345, resguardada a quota do "
     "coproprietário, nos termos do art. 843 do CPC.", 50.0),
    ("O bem penhorado consiste na metade ideal do sítio, e o condômino terá preferência nos termos do art. 843 do CPC.", 50.0),
    ("Lote 1: metade ideal do Sítio Inventado, matrícula 22.222, e o coproprietário terá preferência, art. 843 do CPC.", 50.0),
    ("O leilão tem por objeto a parte ideal de 50% do imóvel, e o coproprietário terá preferência na arrematação, "
     "nos termos do art. 843, § 1º, do CPC.", 50.0),
    ("Será leiloada a parte ideal de 50% do imóvel pertencente ao executado, sendo assegurada aos coproprietários a "
     "preferência na arrematação (art. 843, § 1º, do CPC).", 50.0),
    ("O que vai a leilão é a parte ideal de 50% do imóvel, e o coproprietário terá preferência (art. 843 do CPC).", 50.0),
    ("Vai a leilão a parte ideal de 50% do imóvel, cujo arrematante deverá observar o art. 504 do Código Civil.", 50.0),
    ("A parte ideal de 25% do imóvel, pertencente ao executado, será levada a leilão, resguardada a preferência do "
     "art. 843, § 1º, do CPC, que poderá ser exercida.", 25.0),
    ("Penhora de 50% do imóvel, cabendo ao coproprietário a preferência do art. 843, que poderá ser exercida no leilão.", 50.0),
    ("Foi penhorada a parte ideal de 50% do imóvel, e o cônjuge terá sua meação reservada no produto (art. 843 do CPC).", 50.0),
])
def test_parte_ideal_que_vai_a_leilao_e_afirmada_mesmo_com_a_lei_na_frase(frase, pct):
    e = ler_edital(CABECA_CURTA + frase)
    assert e.certeza_sinais.get("fracao_ideal") == "alta"
    assert e.fatos.get("fracao_pct") == pct


def test_objeto_da_venda_sem_a_fracao_sai_a_confirmar():
    e = ler_edital(CABECA_CURTA + "O que se leiloa é a parte ideal do imóvel, observado o art. 843 do CPC.")
    assert e.certeza_sinais.get("fracao_ideal") == "baixa"


@pytest.mark.parametrize("sinal, frase", [
    ("direitos_possessorios", "São leiloados os direitos possessórios do executado sobre o sítio, e o arrematante deverá buscar a "
                              "regularização pela usucapião (art. 1.238 do Código Civil)."),
    ("direitos_possessorios", "Os direitos possessórios sobre o sítio serão levados a leilão, e o arrematante deverá propor "
                              "usucapião (art. 1.238 do Código Civil)."),
    ("direitos_possessorios", "Trata-se de imóvel sem matrícula, e o que se vende são os direitos possessórios do executado."),
    ("nua_propriedade", "Leiloa-se a nua-propriedade do imóvel, e o usufrutuário poderá permanecer nele (art. 1.394 do Código Civil)."),
])
def test_posse_e_nua_propriedade_leiloadas_sao_afirmadas_mesmo_com_a_lei_na_frase(sinal, frase):
    assert ler_edital(CABECA_CURTA + frase).certeza_sinais.get(sinal) == "alta"


@pytest.mark.parametrize("frase, esperado", [
    ("O coproprietário de 50% do imóvel terá direito à quota-parte sobre o produto, art. 843.", "tese"),
    ("O imóvel será leiloado por inteiro, e a quota-parte do coproprietário recairá sobre o produto da alienação (art. 843 do CPC).", None),
    ("Será leiloado o imóvel todo, resguardada a quota-parte do coproprietário, nos termos do art. 843 do CPC.", None),
    ("Nos termos do art. 843 do CPC, tratando-se de penhora de bem indivisível, o equivalente à quota-parte do coproprietário "
     "recairá sobre o produto da alienação do bem.", None),
    ("Penhora de 100% do imóvel, resguardada a quota-parte de 50% do cônjuge no produto da alienação.", None),
])
def test_quota_do_coproprietario_sobre_o_produto_continua_regra_em_tese(frase, esperado):
    assert ler_edital(CABECA_CURTA + frase).certeza_sinais.get("fracao_ideal") == esperado


@pytest.mark.parametrize("frase", [
    "Na alienação de quota-parte de bem indivisível, o coproprietário terá preferência na arrematação (art. 843, § 1º, do CPC).",
    "Se for leiloada parte ideal do imóvel, o coproprietário terá preferência, art. 843 do CPC.",
    "Caso a penhora recaia sobre parte ideal, o coproprietário terá preferência, art. 843 do CPC.",
    "Quando o objeto do leilão for parte ideal, o condômino terá preferência (art. 504 do Código Civil).",
    "Respeitada a quota-parte de 50% do imóvel do cônjuge, o bem será leiloado, art. 843 do CPC.",
])
def test_regra_sobre_parte_ideal_em_tese_nao_vira_venda_de_parte_ideal(frase):
    assert ler_edital(CABECA_CURTA + frase).certeza_sinais.get("fracao_ideal") in (None, "tese")


@pytest.mark.parametrize("ato, sinal", [
    ("Av.2 - PENHORA da parte ideal pertencente ao executado, processo nº 5.", "fracao_ideal"),
    ("Av.2 - PENHORA. Recai sobre a fração ideal do devedor.", "fracao_ideal"),
    ("Av.2 - PENHORA dos direitos possessórios do executado.", "direitos_possessorios"),
    ("Av.2 - ARRESTO da parte ideal do executado.", "fracao_ideal"),
])
def test_penhora_de_parte_ideal_na_matricula_nao_e_historia(ato, sinal):
    assert ler(CERTIDAO + ato, "matricula").certeza_sinais.get(sinal) in ("baixa", "alta")


@pytest.mark.parametrize("atos", [
    "R.2 - VENDA da parte ideal de Fulano a Beltrano.",
    "Av.2 - PENHORA da parte ideal pertencente ao executado.\nAv.3 - Cancelamento da penhora Av.2.",
])
def test_transmissao_e_penhora_cancelada_de_parte_ideal_sao_historia(atos):
    assert ler(CERTIDAO + atos, "matricula").certeza_sinais.get("fracao_ideal") == "tese"


# -- de quem é o gravame ------------------------------------------------------ #

@pytest.mark.parametrize("frase, onus", [
    ("Consta hipoteca em favor do Banco Inventado S.A., cujo crédito prefere ao da presente execução.", "Hipoteca"),
    ("R.3 hipoteca em favor do Banco Inventado S.A., que não é o exequente da presente ação.", "Hipoteca (R.3)"),
    ("Consta hipoteca em favor do Banco Inventado S.A., habilitado nestes autos.", "Hipoteca"),
    ("Consta hipoteca em favor do Banco Inventado S.A., credor hipotecário intimado nos presentes autos.", "Hipoteca"),
])
def test_hipoteca_de_outro_credor_nao_vira_a_do_exequente(frase, onus):
    e = ler_edital(COM_EXEQUENTE + frase)
    assert e.fatos["onus"] == [onus]
    assert e.certeza_sinais.get("penhoras_multiplas") == "alta"


@pytest.mark.parametrize("frase", [
    "Av.5 penhora em favor do exequente Cooperativa Imaginária, na execução nº 456/2012 da 2ª Vara de Salto. "
    "Av.6 penhora em favor da exequente União, execução fiscal nº 789/2014.",
    "Av.5 penhora destes autos. Av.6 penhora destes autos.",  # duas "a deste processo": não dá para afirmar
])
def test_penhoras_de_outras_execucoes_nao_sao_deste_processo(frase):
    e = ler_edital(COM_EXEQUENTE + frase)
    assert e.fatos["onus"] == ["Penhora (Av.5)", "Penhora (Av.6)"]
    assert e.certeza_sinais.get("penhoras_multiplas") == "baixa"


def test_numero_de_outro_processo_longe_da_mencao_ainda_conta():
    credor = ("Cooperativa Imaginária de Crédito, Investimento e Desenvolvimento dos Produtores Rurais e Empresários da Região "
              "Inventada do Interior Paulista e Adjacências, credora com sede em Itu")
    e = ler_edital(CABECA_COM_JUIZO + f"Av.4 - penhora destes autos. Av.5 - penhora em favor do exequente {credor}, autos nº {cnj(1005678)}.")
    assert e.fatos["onus"] == ["Penhora (Av.4, a deste processo)", "Penhora (Av.5)"]
    assert e.certeza_sinais.get("penhoras_multiplas") == "alta"


@pytest.mark.parametrize("frase", [
    "Av.4 - penhora em favor do exequente, pela 1ª Vara Cível da Comarca de Atibaia.",
    "Av.4 - penhora em favor do exequente, pela Comarca de Salto.",
    "Av.4 - penhora em favor do exequente Cooperativa Imaginária.",
    "Av.4 - penhora em favor do exequente, na execução fiscal nº 789/2014.",
])
def test_outra_vara_comarca_execucao_ou_exequente_e_de_outro_processo(frase):
    assert ler_edital(CABECA_COM_JUIZO + frase).fatos["onus"] == ["Penhora (Av.4)"]


@pytest.mark.parametrize("frase", [
    "Av.4 - penhora determinada nestes autos pela 2ª Vara Cível da Comarca de Atibaia.",
    f"Av.4 - penhora expedida nos autos nº {PROCESSO} da 2ª Vara Cível de Atibaia.",
    "Av.4 - penhora em favor do exequente Banco Fictício S.A.",
    "Av.4 - penhora, destes autos, tendo como depositário o executado intimado.",
])
def test_penhora_do_proprio_processo_continua_marcada(frase):
    e = ler_edital(CABECA_COM_JUIZO + frase)
    assert e.fatos["onus"] == ["Penhora (Av.4, a deste processo)"]
    assert "penhoras_multiplas" not in e.certeza_sinais


def test_na_matricula_o_exequente_e_o_da_acao_de_cada_penhora():
    atos = ("Av.2 - PENHORA em favor do exequente Cooperativa Imaginária, nos autos da execução nº 456/2012 da 1ª Vara de Salto.\n"
            "Av.3 - PENHORA em favor da exequente União, execução fiscal nº 789/2014.")
    e = ler(CERTIDAO + atos, "matricula")
    assert e.fatos["onus"] == ["Penhora (Av.2)", "Penhora (Av.3)"]
    assert e.certeza_sinais.get("penhoras_multiplas") == "baixa"
    so_uma = ler(CERTIDAO + "Av.2 - PENHORA em favor do exequente, referente a estes autos.", "matricula")
    assert so_uma.fatos["onus"] == ["Penhora (Av.2)"]


def test_penhoras_de_outros_credores_na_mesma_frase_da_penhora_propria():
    e = ler_edital(CABECA_CURTA + "Constam penhoras em favor da Fazenda Nacional e da Prefeitura, além da penhora destes autos.")
    assert e.fatos["onus"] == ["Penhora", "Penhora (a deste processo)"]
    assert e.certeza_sinais.get("penhoras_multiplas") == "alta"


# -- arresto e sequestro ------------------------------------------------------ #

def test_arresto_e_sequestro_de_outro_credor_entram_na_lista():
    e = ler_edital(CABECA_COM_JUIZO + "R.1 - HIPOTECA em favor do Banco Fictício S.A. (exequente da presente Ação); AV.2 - PENHORA referente aos "
            "autos da presente Ação; AV.3 - ARRESTO em favor de Outro Credor Ltda.; Av.9 - SEQUESTRO expedido pela 1ª Vara Criminal.")
    assert e.fatos["onus"] == ["Hipoteca (R.1, em favor do exequente)", "Penhora (Av.2, a deste processo)", "Arresto (Av.3)",
                               "Sequestro (Av.9)"]
    assert e.certeza_sinais.get("penhoras_multiplas") == "alta"


def test_ato_citado_antes_do_arresto_nao_e_da_penhora():
    e = ler_edital(CABECA_COM_JUIZO + "Consta penhora destes autos e, na Av.7, arresto expedido pela 3ª Vara Cível de Salto.")
    assert e.fatos["onus"] == ["Penhora (a deste processo)", "Arresto (Av.7)"]
    assert e.certeza_sinais.get("penhoras_multiplas") == "alta"


def test_arresto_do_proprio_processo_recebe_a_marca():
    e = ler_edital(CABECA_COM_JUIZO + "AV.2 - ARRESTO referente aos autos da presente Ação.")
    assert e.fatos["onus"] == ["Arresto (Av.2, a deste processo)"]
    assert "penhoras_multiplas" not in e.certeza_sinais


def test_arresto_na_matricula_cancelado_ou_convertido_em_penhora():
    cancelado = ler(CERTIDAO + "Av.2 - ARRESTO.\nAv.3 - ARRESTO.\nAv.4 - Cancelamento do arresto Av.2.", "matricula")
    assert cancelado.fatos["onus"] == ["Arresto (Av.3)"]
    convertido = ler(CERTIDAO + "Av.2 - ARRESTO em favor de Cooperativa Imaginária.\nAv.3 - Conversão do arresto Av.2 em penhora.", "matricula")
    assert convertido.fatos["onus"] == ["Penhora (Av.3)"]


@pytest.mark.parametrize("frase", [
    "O imóvel será entregue livre de hipotecas, penhoras, arrestos e sequestros anteriores.",
    "Não constam penhoras, arrestos ou sequestros sobre o imóvel.",
    "O arrematante providenciará o cancelamento das penhoras, arrestos e hipotecas.",
    "O arresto de bens do executado poderá ser requerido.",
    "O projeto prevê sequestro de carbono no solo.",
])
def test_arresto_e_sequestro_negados_ou_em_praxe_ficam_fora(frase):
    e = ler_edital(CABECA_CURTA + frase)
    assert "onus" not in e.fatos and "penhoras_multiplas" not in e.certeza_sinais


# -- "tratando-se de" --------------------------------------------------------- #

def test_tratando_se_de_com_dado_do_objeto_nao_some():
    fracao = ler_edital(CABECA_CURTA + "Tratando-se de fração ideal de 50% do imóvel, o arrematante passará a ser condômino.")
    assert fracao.certeza_sinais.get("fracao_ideal") == "baixa" and fracao.fatos["fracao_pct"] == 50.0
    posse = ler_edital(CABECA_CURTA + "Tratando-se de direitos possessórios sobre o sítio, o arrematante não receberá registro.")
    assert posse.certeza_sinais.get("direitos_possessorios") == "baixa"
    parte = ler_edital(CABECA_CURTA + "Em se tratando da parte ideal do executado, o arrematante será condômino.")
    assert parte.certeza_sinais.get("fracao_ideal") == "baixa"


@pytest.mark.parametrize("frase, sinal, onus", [
    ("Tratando-se de imóvel rural, consta usufruto em favor de Maria Inventada.", "nua_propriedade", ["Usufruto"]),
    ("Tratando-se de imóvel rural, o bem encontra-se arrendado a terceiros até 2030.", "arrendamento", None),
    ("Tratando-se de imóvel rural, constam três penhoras averbadas na matrícula.", "penhoras_multiplas", ["Penhora"]),
    ("Tratando-se de imóvel rural, o bem encontra-se ocupado por posseiros.", "ocupado", None),
    ("Tratando-se de bem indivisível, será leiloada a parte ideal de 50% do imóvel.", "fracao_ideal", None),
])
def test_oracao_principal_depois_de_tratando_se_e_afirmacao(frase, sinal, onus):
    e = ler_edital(CABECA_CURTA + frase)
    assert e.certeza_sinais.get(sinal) == "alta"
    assert e.fatos.get("onus") == onus


@pytest.mark.parametrize("frase", [
    "Além disso, tratando-se de direitos sobre imóvel alienado fiduciariamente, os débitos decorrentes da baixa da hipoteca e da "
    "alienação fiduciária são de responsabilidade do arrematante.",
    "Tratando-se de imóvel com hipoteca, o credor será intimado.",
    "Tratando-se de imóvel arrendado, o arrendatário terá preferência.",
    "Tratando-se de fração ideal, o coproprietário terá preferência na arrematação.",
    "Tratando-se de imóvel ocupado, a desocupação caberá ao arrematante.",
])
def test_tratando_se_de_em_clausula_geral_continua_sem_alerta(frase):
    e = ler_edital(CABECA_CURTA + frase)
    assert not {s for s, c in e.certeza_sinais.items() if c != "tese"} - {"debitos_arrematante"}
    assert "onus" not in e.fatos and "ocupacao" not in e.fatos


# -- ocupação ----------------------------------------------------------------- #

@pytest.mark.parametrize("frase", [
    "O imóvel situado no município de Itu está ocupado por terceiros.",
    "Sítio Inventado, Bairro dos Pires, Itu/SP, ocupado pelo executado.",
    "O imóvel, localizado no Bairro dos Pires, encontra-se ocupado.",
    "O imóvel localizado na região de Itu encontra-se ocupado.",
    "IMÓVEL OCUPADO: residem no local o executado e sua família.",
    "IMÓVEL OCUPADO: família do caseiro, conforme auto de constatação.",
    "IMÓVEL OCUPADO:\n\nResidem no local o executado e sua família.",
    "O imóvel encontra-se ocupado por residência do executado.",
    "O imóvel está ocupado por lavoura de cana explorada por terceiros, sem contrato.",
    "O imóvel está ocupado por indústria de cerâmica, locatária do executado.",
    "O imóvel está ocupado por Chácara Recanto Eventos Ltda.",
    "Quando da vistoria o imóvel estava ocupado pelo executado.",
    "Quando da vistoria do imóvel, este se encontrava ocupado por posseiros.",
])
def test_ocupacao_por_pessoa_nao_some_pelo_endereco_rotulo_ou_uso_do_solo(frase):
    e = ler_edital(CABECA_CURTA + frase)
    assert e.fatos.get("ocupacao") == "ocupado"
    assert e.certeza_sinais.get("ocupado") == "alta"


@pytest.mark.parametrize("frase", [
    "A região é ocupada por chácaras de recreio.",
    "O entorno é ocupado por sítios e chácaras.",
    "O município é ocupado em grande parte por mata atlântica.",
    "O imóvel está localizado em bairro residencial, ocupado por casas de alto padrão.",
    "O imóvel vizinho está ocupado por terceiros.",
    "A área é ocupada por pastagem, sem presença de terceiros.",
    "A área é ocupada por pastagem, conforme informou o executado.",
    "IMÓVEL OCUPADO: a responsabilidade pela desocupação é do comprador, inclusive se ocupado por terceiros.",
    "O laudo aponta que a região do entorno é ocupada por pequenas propriedades de famílias locais.",
    "O imóvel faz divisa com sítio vizinho ocupado por posseiros.",
    "Quando o imóvel estiver ocupado, a desocupação caberá ao arrematante.",
])
def test_regiao_vizinho_uso_do_solo_e_titulo_de_clausula_nao_sao_ocupacao(frase):
    e = ler_edital(CABECA_CURTA + frase)
    assert "ocupacao" not in e.fatos and "ocupado" not in e.certeza_sinais


def test_ocupacao_dentro_de_tratando_se_sai_a_confirmar():
    e = ler_edital(CABECA_CURTA + "Tratando-se de imóvel ocupado pelo executado, a desocupação caberá ao arrematante.")
    assert e.certeza_sinais.get("ocupado") == "baixa" and "ocupacao" not in e.fatos


# -- avaliação ---------------------------------------------------------------- #

@pytest.mark.parametrize("frase", [
    "Valor atualizado da dívida: R$ 1.200.000,00.",
    "Valor atualizado do débito de IPTU: R$ 12.000,00.",
    "Atualizado o débito exequendo para R$ 90.000,00.",
    "Valor atualizado da execução: R$ 700.000,00 em 01/02/2026.",
    "Valor atualizado da causa: R$ 800.000,00.",
    "Valor atualizado da quota-parte: R$ 550.000,00.",
    "Valor atualizado: R$ 300.000,00.",  # correção monetária não reduz
])
def test_valor_atualizado_de_outra_coisa_nao_e_a_avaliacao(frase):
    e = ler_edital(CABECA_CURTA + "O imóvel foi avaliado em R$ 500.000,00 em 10/01/2024. " + frase)
    assert e.fatos["avaliacao"] == 500000.0
    assert "avaliacao_original" not in e.fatos
    assert e.fatos["avaliacao_data"] == "2024-01-10"


def test_divida_atualizada_na_mesma_frase_da_avaliacao():
    e = ler_edital(CABECA_CURTA + "O imóvel foi avaliado em R$ 500.000,00, em 10/01/2024, sendo o valor atualizado da dívida de R$ 1.200.000,00.")
    assert e.fatos["avaliacao"] == 500000.0 and "avaliacao_original" not in e.fatos


@pytest.mark.parametrize("frase, data", [
    ("O imóvel foi avaliado em R$ 500.000,00 em 10/01/2024. Atualizado para R$ 550.000,00, em 05/06/2026.", "2024-01-10"),
    ("O imóvel foi avaliado em R$ 500.000,00. Atualizado para R$ 550.000,00, em 05/06/2026.", None),
    ("O imóvel foi avaliado em R$ 500.000,00, atualizado para R$ 550.000,00 em 05/06/2026.", None),
    ("O imóvel foi avaliado em R$ 500.000,00, em janeiro/2020. Atualizado para R$ 550.000,00, em 05/06/2026.", None),
])
def test_data_da_atualizacao_nao_e_a_da_avaliacao(frase, data):
    e = ler_edital(CABECA_CURTA + frase)
    assert (e.fatos["avaliacao"], e.fatos["avaliacao_original"]) == (550000.0, 500000.0)
    assert e.fatos.get("avaliacao_data") == data


# -- desmatamento ------------------------------------------------------------- #

@pytest.mark.parametrize("frase", [
    "Constatou-se desmatamento de mata nativa sem autorização do órgão competente.",
    "Foi verificado desmatamento sem licença ambiental no imóvel.",
    "Há desmatamento na área, com necessidade de recuperação.",
    "A área sofreu desmatamento com falta de licença.",
    "Ausência de autorização para o desmatamento realizado.",
    "Não foi apresentada autorização para o desmatamento constatado.",
    "O custo de regularização do desmatamento foi considerado.",
])
def test_desmatamento_afirmado_e_passivo(frase):
    assert ler(CABECA_DE_LAUDO + frase, "laudo").certeza_sinais.get("passivo_ambiental") == "alta"


@pytest.mark.parametrize("frase", [
    "O custo de desmatamento da gleba foi estimado.",
    "Aplicou-se fator de depreciação para desmatamento da área.",
    "A construção depende de licença para desmatamento.",
    "Será necessária autorização do órgão ambiental para o desmatamento.",
    "O desmatamento depende de prévia autorização do órgão ambiental.",
    "Não houve desmatamento sem autorização.",
])
def test_custo_ou_licenca_para_desmatar_nao_e_passivo(frase):
    assert "passivo_ambiental" not in ler(CABECA_DE_LAUDO + frase, "laudo").certeza_sinais


# -- ônus em forma de rótulo --------------------------------------------------- #

@pytest.mark.parametrize("frase, onus, certeza", [
    ("HIPOTECA: em favor do Banco Inventado S.A., R.3, credor hipotecário já intimado.", ["Hipoteca (R.3)"], "alta"),
    ("Hipoteca: Banco Inventado S.A. (art. 889, V, do CPC).", ["Hipoteca"], "alta"),
    ("HIPOTECA: credor hipotecário Banco Inventado S.A., intimado.", ["Hipoteca"], "alta"),
    ("HIPOTECA: registrada sob o nº R.4, em benefício do credor hipotecário, art. 889 do CPC.", ["Hipoteca (R.4)"], "alta"),
    ("PENHORAS E DEMAIS ÔNUS: Cooperativa Imaginária, 2ª Vara de Salto; Fazenda Nacional, execução fiscal.", ["Penhora"], None),
])
def test_onus_em_rotulo_com_credor_ou_ato_nao_some(frase, onus, certeza):
    e = ler_edital(CABECA_CURTA + frase)
    assert e.fatos.get("onus") == onus
    assert e.certeza_sinais.get("penhoras_multiplas") == certeza


@pytest.mark.parametrize("frase", [
    "BAIXA PENHORAS, DEMAIS ÔNUS E TRIBUTOS: caso haja penhoras em favor da Fazenda Nacional, o Juízo determinará a baixa.",
    "HIPOTECA: não há.",
    "HIPOTECA: Eventual hipoteca em favor de banco credor extingue-se com a arrematação.",
    "HIPOTECA: o saldo do parcelamento será garantido por hipoteca do próprio imóvel em favor do exequente.",
    "RESPONSABILIDADE PELA BAIXA DAS PENHORAS: o arrematante requererá ao Município de Itu e à União.",
])
def test_rotulo_de_clausula_de_praxe_continua_fora(frase):
    e = ler_edital(CABECA_CURTA + frase)
    assert "onus" not in e.fatos and "penhoras_multiplas" not in e.certeza_sinais


# -- ação averbada e servidão ------------------------------------------------- #

@pytest.mark.parametrize("frase", [
    "O débito será corrigido desde o ajuizamento da ação.",
    "Juros de mora de 1% ao mês a contar do ajuizamento da ação.",
    "O valor foi apurado até a data do ajuizamento da ação.",
    "Os executados ficam cientes da existência da ação e do leilão.",
    "O ajuizamento da ação não impede o leilão.",
])
def test_ajuizamento_sem_averbacao_nao_e_onus(frase):
    e = ler_edital(CABECA_CURTA + frase)
    assert "onus" not in e.fatos and not e.certeza_sinais


@pytest.mark.parametrize("frase", [
    "Consta da matrícula a existência da ação movida por Cooperativa Imaginária.",
    "Foi averbado o ajuizamento da execução movida pela Cooperativa Imaginária.",
    "Há averbação premonitória na matrícula.",
])
def test_acao_averbada_continua_na_lista(frase):
    e = ler_edital(CABECA_CURTA + frase)
    assert e.fatos["onus"] == ["Averbação de ação"] and e.certeza_sinais.get("penhoras_multiplas") == "baixa"


@pytest.mark.parametrize("frase", [
    "ÔNUS: servidão de passagem de gasoduto (faixa de 20 m).",
    "Imóvel com servidão de passagem da CESP.",
    "Gravames: servidão de passagem de linha de transmissão.",
])
def test_servidao_em_lista_sem_verbo_e_onus(frase):
    assert ler_edital(CABECA_CURTA + frase).fatos.get("onus") == ["Servidão"]


@pytest.mark.parametrize("frase", [
    "ÔNUS: nada consta, inclusive servidão.",
    "Uso do solo: pastagem, estradas internas e servidões de passagem usuais na região.",
    "Imóvel sem servidão de passagem.",
    "Acesso por servidão de passagem.",
])
def test_servidao_negada_ou_de_uso_comum_fica_fora(frase):
    assert "onus" not in ler_edital(CABECA_CURTA + frase).fatos


# -- vegetação nativa --------------------------------------------------------- #

@pytest.mark.parametrize("frase", [
    "O imóvel vizinho tem 70% de sua área coberta por vegetação nativa.",
    "O município possui 60% de vegetação nativa.",
    "No município, 60% da área é de vegetação nativa.",
    "A vegetação nativa ocupa 65% do município.",
    "Da reserva legal, 90% está coberta por vegetação nativa.",
    "Da área de preservação permanente do imóvel, 90% é de vegetação nativa.",
    "Toda a área de preservação permanente é composta por vegetação nativa.",
    "O paradigma possui 75% de mata nativa.",
    "Amostra 2: Fazenda Inventada, com 50 ha. Possui 90% de mata nativa.",
])
def test_vegetacao_de_outra_coisa_ou_de_uma_parte_nao_e_do_imovel(frase):
    assert "vegetacao_nativa_pct" not in ler(CABECA_DE_LAUDO + frase, "laudo").fatos


@pytest.mark.parametrize("frase, pct", [
    ("O imóvel, situado no município de Itu, tem 80% de vegetação nativa.", 80.0),
    ("Além da reserva legal, o imóvel tem 80% de vegetação nativa.", 80.0),
    ("A região tem 90% de vegetação nativa e o imóvel, 60% de vegetação nativa.", 60.0),
    ("O imóvel tem 12% de vegetação nativa. Amostra da região: fazenda com 90% de mata nativa.", 12.0),
    ("Toda a área é coberta por vegetação nativa.", 100.0),
])
def test_vegetacao_do_proprio_imovel_continua_lida(frase, pct):
    assert ler(CABECA_DE_LAUDO + frase, "laudo").fatos.get("vegetacao_nativa_pct") == pct


# -- reconhecimento do tipo --------------------------------------------------- #

def test_cabecalho_repetido_em_todas_as_paginas_conta_para_reconhecer_o_tipo():
    edital = ("EDITAL DE LEILÃO JUDICIAL ELETRÔNICO\nLivro 2 - Registro Geral\nCláusulas do leilão e lances do arrematante na forma da lei.\f"
              "EDITAL DE LEILÃO JUDICIAL ELETRÔNICO\nOutras cláusulas do leilão, com a comissão do leiloeiro.")
    assert ler_edital(edital).reconhecido is True
    assert ler(edital, "matricula").reconhecido is False
    # o endereço do leiloeiro carimbado nas páginas não faz da certidão um edital
    certidao = ("www.leiloeiroficticio.com.br\nREGISTRO DE IMÓVEIS DE ITU\nMATRÍCULA Nº 22.222 - LIVRO 2\nImóvel: sítio.\n"
                "R.1 - COMPRA E VENDA.\fwww.leiloeiroficticio.com.br\nAv.2 - Retificação da área do sítio.")
    assert ler(certidao, "matricula").reconhecido is True


# --------------------------------------------------------------------------- #
# De quem é o dado: fração, vegetação, ocupação, credor, valor e data
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("frase, certeza", [
    ("Arrematação de 50% do imóvel, parte do executado, art. 843 do CPC.", "alta"),
    ("Parte ideal de 1/2 do Sítio Inventado, matrícula nº 22.222, art. 843 do CPC.", "alta"),
    ("A penhora recaiu sobre a parte ideal de 50% do executado, mas o imóvel será alienado por inteiro (art. 843 do CPC).", "tese"),
    ("O coproprietário poderá adquirir a parte ideal penhorada, em igualdade de condições (art. 843, § 1º, do CPC).", None),
    ("O coproprietário de 50% do imóvel terá direito à quota-parte sobre o produto da alienação, art. 843 do CPC.", "tese"),
    ("O bem será leiloado por inteiro, e a parte ideal do coproprietário será paga com o produto da venda.", None),
    ("A parte ideal de 50% será leiloada por inteiro, art. 843 do CPC.", "alta"),
    ("Será alienada a integralidade da fração ideal de 1/3 pertencente ao executado.", "alta"),
    ("O imóvel não será leiloado por inteiro, mas apenas a parte ideal de 50% do executado, art. 843 do CPC.", "alta"),
])
def test_fracao_ideal_objeto_da_venda_ou_regra(frase, certeza):
    assert ler_edital(frase).certeza_sinais.get("fracao_ideal") == certeza


def test_lance_em_percentual_da_avaliacao_nao_e_a_fracao_a_venda():
    ex = ler_edital("Será leiloada a parte ideal do executado por 60% da avaliação.")
    assert "fracao_ideal" in ex.certeza_sinais and "fracao_pct" not in ex.fatos


@pytest.mark.parametrize("frase, pct", [
    ("O imóvel possui APP e 85% de vegetação nativa.", 85),
    ("Incluída a reserva legal, 80% da área é de mata nativa.", 80),
    ("O imóvel, cortado por faixa de servidão, tem 80% de vegetação nativa.", 80),
    ("O imóvel, inserido no bioma Mata Atlântica, tem 80% de mata nativa.", 80),
    ("O imóvel, vizinho ao Parque Estadual, tem 80% de mata nativa.", 80),
    ("Cerca de 80% da área do imóvel é coberta por vegetação nativa.", 80),
    ("Reserva legal averbada na matrícula, e 85% de mata nativa.", 85),
    ("O sítio lindeiro, ao sul, tem 90% de mata nativa.", None),
    ("A reserva legal do imóvel tem 90% de vegetação nativa.", None),
    ("O imóvel possui reserva legal com 90% de vegetação nativa.", None),
    ("O imóvel é plano, e a reserva legal tem 90% de vegetação nativa.", None),
    ("A faixa de servidão tem 90% de vegetação nativa.", None),
    ("Cerca de 70% da área do imóvel vizinho é coberta por vegetação nativa.", None),
    ("O Estado de São Paulo tem 60% de vegetação nativa em certas regiões.", None),
])
def test_percentual_de_vegetacao_e_do_imovel_ou_de_outra_coisa(frase, pct):
    assert ler(CABECA_DE_LAUDO + frase, "laudo").fatos.get("vegetacao_nativa_pct") == pct


@pytest.mark.parametrize("frase, ocupacao", [
    ("O imóvel vizinho está vazio, mas o imóvel avaliando está ocupado por posseiros.", "ocupado"),
    ("A região é residencial e o imóvel está ocupado por terceiros.", "ocupado"),
    ("Informa-se que o imóvel está ocupado pelo executado.", "ocupado"),
    ("O imóvel vizinho, assim como o avaliando, está ocupado por posseiros.", "ocupado"),
    ("O imóvel e a área vizinha estão ocupados por posseiros.", "ocupado"),
    ("O sítio vizinho à Fazenda Inventada está ocupado por posseiros.", "ocupado"),
    ("O imóvel avaliando é vizinho de sítio ocupado por posseiros.", None),
    ("O imóvel confrontante está ocupado por posseiros.", None),
    ("A propriedade vizinha, ao norte, está ocupada por posseiros.", None),
    ("O terreno limítrofe está ocupado por terceiros.", None),
    ("A região do imóvel é ocupada por famílias de baixa renda.", None),
])
def test_ocupacao_e_do_imovel_ou_da_vizinhanca(frase, ocupacao):
    assert ler_edital(frase).fatos.get("ocupacao") == ocupacao


@pytest.mark.parametrize("exequente, ato, onus, outros_credores", [
    ("Banco Mercantil do Brasil S.A.", "R.4 - Hipoteca em favor do exequente Banco do Brasil S.A.", "Hipoteca (R.4)", "alta"),
    # a única penhora nomeia credor que não é o exequente do leilão: pode ser outro crédito, e fica a confirmar
    ("Fazenda Nacional", "Av.4 - Penhora em favor da exequente Fazenda do Estado de São Paulo.", "Penhora (Av.4)", "baixa"),
    # o sobrenome em comum não faz de duas pessoas a mesma: também fica a confirmar
    ("João da Silva Inventado", "Av.4 - Penhora em favor da exequente Maria da Silva Fictícia.", "Penhora (Av.4)", "baixa"),
    # um dos dois exequentes do leilão, e o espólio no lugar da parte
    ("João da Silva Inventado e Maria da Silva Fictícia", "Av.4 - Penhora em favor de Maria da Silva Fictícia.",
     "Penhora (Av.4, em favor do exequente)", None),
    ("Espólio de João da Silva Inventado", "Av.4 - Penhora em favor de João da Silva Inventado.",
     "Penhora (Av.4, em favor do exequente)", None),
    (None, "Av.4 - Penhora em favor da União, com pedido de reserva de valores nestes autos.", "Penhora (Av.4)", None),
    (None, "R.4 - Hipoteca em favor do Banco Inventado S.A., sobre o imóvel objeto da presente execução.", "Hipoteca (R.4)", "alta"),
    (None, "Av.4 - Penhora em favor da União, que participa do concurso de credores nestes autos.", "Penhora (Av.4)", None),
    (None, "R.4 - Hipoteca sobre o imóvel objeto da presente execução.", "Hipoteca (R.4)", "alta"),
    ("Banco do Brasil S.A.", "R.4 - Hipoteca em favor do exequente Banco do Brasil S.A.", "Hipoteca (R.4, em favor do exequente)", None),
    ("Banco Inventado de Investimentos S.A.", "R.4 - Hipoteca em favor do exequente Banco Inventado S.A., conforme cédula.",
     "Hipoteca (R.4, em favor do exequente)", None),
    (None, "Av.4 - Penhora em favor do Banco Inventado S.A. para garantia da presente execução.",
     "Penhora (Av.4, a deste processo)", None),
])
def test_marca_deste_processo_exige_o_mesmo_credor(exequente, ato, onus, outros_credores):
    ex = ler_edital((f"Exequente: {exequente}\n\n" if exequente else "") + ato)
    assert ex.fatos["onus"] == [onus]
    assert ex.certeza_sinais.get("penhoras_multiplas") == outros_credores


@pytest.mark.parametrize("frase, passivo", [
    ("O desmatamento exigia licença, nunca apresentada.", True),
    ("O pedido de licença para o desmatamento foi indeferido.", True),
    ("A licença para o desmatamento expirou em 2019.", True),
    ("O custo do desmatamento ocorrido em 2019 será do arrematante.", True),
    ("O desmatamento foi realizado com autorização do órgão ambiental.", False),
    ("O desmatamento dependerá de licença do órgão competente.", False),
    ("O custo do desmatamento a ser realizado foi somado.", False),
])
def test_licenca_que_vale_e_licenca_que_nao_cobre_o_desmatamento(frase, passivo):
    assert ("passivo_ambiental" in ler(CABECA_DE_LAUDO + frase, "laudo").certeza_sinais) is passivo


@pytest.mark.parametrize("frase, valor", [
    ("Valor atualizado do financiamento: R$ 750.000,00.", 500000.0),
    ("Valor atualizado do contrato: R$ 750.000,00.", 500000.0),
    ("Valor atualizado devido ao banco: R$ 750.000,00.", 500000.0),
    ("Valor atualizado das obrigações: R$ 750.000,00.", 500000.0),
    ("Valor atualizado do imóvel: R$ 750.000,00.", 750000.0),
    ("Valor atualizado pelo índice do tribunal até a data do edital: R$ 750.000,00.", 750000.0),
    ("Valor atualizado pela Tabela Prática do TJSP até 05/2026: R$ 750.000,00.", 750000.0),
    ("Atualizado para R$ 750.000,00, em 05/06/2026.", 750000.0),
])
def test_valor_atualizado_so_vale_se_for_o_da_avaliacao(frase, valor):
    ex = ler_edital("O imóvel foi avaliado em R$ 500.000,00 em 10/01/2024. " + frase)
    assert ex.fatos["avaliacao"] == valor and ex.fatos["avaliacao_data"] == "2024-01-10"


def test_valor_atualizado_menor_na_mesma_frase_nao_substitui_a_avaliacao():
    ex = ler_edital("O imóvel foi avaliado em R$ 500.000,00 (10/01/2024), atualizado para R$ 400.000,00 em 05/06/2026.")
    assert ex.fatos["avaliacao"] == 500000.0 and "avaliacao_original" not in ex.fatos


@pytest.mark.parametrize("frase, valor, data", [
    ("Avaliação: R$ 560.000,00, atualizado até 05/05/2026.", 560000.0, None),
    ("Avaliação: R$ 560.000,00 - corrigida até 05/05/2026.", 560000.0, None),
    ("Avaliado em R$ 560.000,00, valor atualizado em 05/05/2026 pelo TJSP.", 560000.0, None),
    ("Imóvel avaliado em R$ 1.400.000,00 em janeiro/2020, atualizado para R$ 1.500.000,00 em 05/06/2026.", 1500000.0, None),
    ("Avaliado em R$ 560.000,00 em 10/03/2024, atualizado até 05/05/2026.", 560000.0, "2024-03-10"),
])
def test_data_da_atualizacao_nao_e_a_da_avaliacao(frase, valor, data):
    ex = ler_edital(frase)
    assert ex.fatos["avaliacao"] == valor and ex.fatos.get("avaliacao_data") == data


@pytest.mark.parametrize("topo", ["Documento anexo ao Edital de Leilão", "Edital 123/2026 - Leiloeiro Oficial Fictício"])
def test_certidao_com_edital_carimbado_no_topo_das_paginas_e_matricula(topo):
    folhas = [CERTIDAO + "R.1 - COMPRA E VENDA. Adquirido por Fulano Inventado.", "Av.2 - Averbado o CCIR do imóvel da matrícula."]
    doc = DocumentoLido(paginas=[f"{topo}\n{folha}" for folha in folhas])
    assert extrair(doc, "matricula").reconhecido
    assert not extrair(doc, "edital").reconhecido


@pytest.mark.parametrize("ato", [
    "Conversão em penhora do arresto objeto da Av.2.",
    "PENHORA. Por conversão do arresto da Av.2.",
    "Fica convertido em penhora o arresto averbado sob Av.2.",
])
def test_arresto_convertido_em_penhora_conta_uma_vez(ato):
    ex = ler(CERTIDAO + "Av.2 - ARRESTO em favor de Cooperativa Imaginária.\nAv.3 - " + ato, "matricula")
    assert ex.fatos["onus"] == ["Penhora (Av.3)"] and "penhoras_multiplas" not in ex.certeza_sinais


def test_marco_de_correcao_com_acao_averbada_nao_e_onus():
    assert not ler_edital("O débito será corrigido desde o ajuizamento da ação averbada na matrícula.").fatos.get("onus")
