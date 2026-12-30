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
    assert f["avaliacao"] == 845300.0 and f["avaliacao_data"] == "2027-01-10"
    assert f["ocupacao"] == "ocupado" and f["fracao_pct"] == 50.0
    assert f["lance_minimo_pct"] == 60.0 and f["comissao_pct"] == 5.0
    assert f["parcelamento"] == "Admitido: entrada de 25%; saldo em até 30 parcelas."
    assert f["pracas"] == [
        {"n": 1, "inicio": "2027-03-01T14:00:00-03:00", "data": "2027-03-04T14:00:00-03:00"},
        {"n": 2, "data": "2027-03-25T14:00:00-03:00"},
    ]
    assert f["onus"] == ["Hipoteca (R.5)", "Penhora (R.7, a deste processo)", "Indisponibilidade (Av.8)"]
    assert "sub-rogam" in f["debitos"]
    # a hipoteca acende "outros credores"; a indisponibilidade tem sinal próprio
    assert ex.sinais == {"fracao_ideal", "ocupado", "penhoras_multiplas", "indisponibilidade"}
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
