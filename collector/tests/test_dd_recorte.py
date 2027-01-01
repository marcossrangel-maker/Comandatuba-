"""Recorte de documentos de vários imóveis pelo imóvel do anúncio (textos fictícios)."""
import pytest

from garimpo.dd.extrair import extrair
from garimpo.dd.pdf import ler_texto
from garimpo.dd.recorte import Alvo, alvo_do_anuncio, recortar, sem_fichas_de_pesquisa

PROCESSO = "1001234-16.2024.8.26.0048"
OUTRO_PROCESSO = "1005678-29.2023.8.26.0048"

# Edital com cláusulas gerais na frente e dois lotes no fim; o segundo lote atravessa a página.
DOIS_LOTES = f"""EDITAL DE LEILÃO JUDICIAL ELETRÔNICO
2ª Vara Cível da Comarca de Atibaia/SP
Processo nº {PROCESSO}
EXEQUENTE: Banco Fictício S.A.
EXECUTADO: JOÃO DA SILVA PEREIRA
Ação de execução de título extrajudicial.
DOS BENS - Os bens serão vendidos no estado em que se encontram, sem garantia.
DO LEILÃO - O 1º Leilão terá início em 01/03/2027 às 14h00 e encerramento em 04/03/2027 às 14h00.
O 2º Leilão terá encerramento em 25/03/2027 às 14h00, com lances não inferiores a 85% da avaliação atualizada.
DA PROPOSTA DE PARCELAMENTO - O interessado poderá apresentar proposta com entrada de 25% e saldo em até 30 meses, nos termos do art. 895 do CPC.
DOS DÉBITOS - Os débitos de IPTU e ITR sub-rogam-se no preço da arrematação.
DA COMISSÃO - A comissão do leiloeiro é de 5% sobre o valor da arrematação.
RELAÇÃO DOS BENS
Lote 1 - Imóvel registrado na Matrícula nº 11.111 do Registro de Imóveis de Atibaia/SP: gleba de terras com área de 12,10 ha, denominada Sítio Primavera, CCIR 111.222.333.444-5.
Observações: O imóvel encontra-se ocupado por arrendatário, conforme contrato de arrendamento rural em vigor.
Ônus e Gravames: R.2 - HIPOTECA em favor do Banco Fictício S.A. (exequente da presente Ação); AV.4 - PENHORA referente aos autos da presente Ação; AV.6 - PENHORA em favor de Outro Credor Ltda.
Débitos: Não constam débitos.
Valor de Avaliação: R$ 900.000,00 (novecentos mil reais), em maio de 2025.
Valor da avaliação Atualizado: R$ 950.000,00 (novecentos e cinquenta mil reais).
Local do bem: Estrada Municipal, km 3, Atibaia/SP.
Lote 2 - Imóvel registrado na Matrícula nº 22.222 do Registro de Imóveis de Atibaia/SP: gleba de terras com área de 4,84 ha, denominada Sítio Outono, CCIR 555.666.777.888-9.
\fObservações: O imóvel encontra-se desocupado.
Ônus e Gravames: AV.3 - PENHORA referente aos autos da presente Ação.
Débitos: Constam débitos de ITR no valor de R$ 1.234,56.
Valor de Avaliação: R$ 400.000,00 (quatrocentos mil reais), em maio de 2025.
Valor da avaliação Atualizado: R$ 420.000,00 (quatrocentos e vinte mil reais).
Local do bem: Estrada Vicinal, km 9, Atibaia/SP.
Será o edital afixado e publicado na forma da lei.
Atibaia, 19 de novembro de 2026.
"""

# Edital com os itens na frente, linhas de total e cláusulas gerais depois.
DOIS_ITENS = f"""EDITAL DE LEILÃO - 1ª Vara Cível da Comarca de Itu/SP - Processo nº {PROCESSO}
O 1º Leilão terá início em 01/03/2027 às 11h00 e encerramento em 04/03/2027 às 11h00. Não havendo lance, seguirá sem interrupção o 2º Leilão, com encerramento em 25/03/2027 às 11h00, quando serão aceitos lances pelo maior lanço oferecido, não inferior a 70% (setenta por cento) do valor da avaliação, exceto nos casos em que há reserva de quota parte do coproprietário ou determinação judicial de reserva de meação.
DO(S) BEM(NS):
ITEM 01) Um terreno rural com área de 3,63 ha, denominado Sítio A. Imóvel matriculado sob o nº 33.333 do Oficial de Registro de Imóveis de Itu/SP, avaliado em R$ 300.000,00, em 10 de março de 2025. Atualizado para R$ 310.000,00.
LANCE MÍNIMO: R$ 217.000,00 (duzentos e dezessete mil reais).
ITEM 02) Um terreno rural com área de 7,26 ha, denominado Sítio B. Imóvel matriculado sob o nº 44.444 do Oficial de Registro de Imóveis de Itu/SP, avaliado em R$ 600.000,00, em 10 de março de 2025. Atualizado para R$ 620.000,00.
LANCE MÍNIMO: R$ 434.000,00 (quatrocentos e trinta e quatro mil reais).
LOCALIZAÇÃO DO BEM: Conforme descrição acima.
AVALIAÇÃO TOTAL: R$ 930.000,00 (novecentos e trinta mil reais).
LANCE MÍNIMO TOTAL: R$ 651.000,00 (seiscentos e cinquenta e um mil reais).
ÔNUS: Itens 01 e 02) Eventuais constantes nas Matrículas Imobiliárias.
BAIXA PENHORAS, DEMAIS ÔNUS E TRIBUTOS: Caso haja penhoras, arrestos ou indisponibilidades, o Juízo determinará a baixa após a arrematação. Além disso, tratando-se de direitos sobre imóvel alienado fiduciariamente, os débitos decorrentes da baixa da hipoteca e da alienação fiduciária são de responsabilidade do arrematante.
HIPOTECA: Eventual gravame de hipoteca extingue-se com a arrematação, nos termos do art. 1.499, VI, do Código Civil.
MEAÇÃO: Nos termos do art. 843 do CPC, tratando-se de penhora de bem indivisível, o equivalente à quota-parte do coproprietário recairá sobre o produto da alienação do bem.
IMÓVEL OCUPADO: A desocupação do imóvel será realizada mediante expedição de Mandado de Imissão na Posse, que será expedido pelo Juízo.
COMISSÃO: A comissão do leiloeiro é de 5% sobre o valor da arrematação.
PAGAMENTO DE FORMA PARCELADA: O interessado poderá apresentar proposta com entrada de 25% e saldo em até 30 meses. Será garantida a integralização do lance por hipoteca judicial sobre o próprio bem imóvel, através de hipoteca na matrícula.
"""

# Laudo de dois imóveis sem títulos de item: as matrículas se alternam ao longo do texto.
LAUDO_CONJUNTO = """LAUDO DE AVALIAÇÃO
Objeto: avaliação de dois imóveis rurais situados no município de Atibaia/SP.
Os imóveis foram vistoriados em 10/05/2026.

Imóvel da matrícula nº 11.111: gleba com área de 12,10 ha, ocupada por arrendatário.
Benfeitorias: casa sede e curral.

Imóvel da matrícula nº 22.222: gleba com área de 4,84 ha, sem benfeitorias e desocupada.
Toda a área é coberta por vegetação nativa.
\fAVALIAÇÃO
Valor do imóvel da matrícula nº 11.111 = R$ 900.000,00
Valor do imóvel da matrícula nº 22.222 = R$ 400.000,00

A região é ocupada em sua maioria por propriedades rurais de diversos tamanhos.
\fCONCLUSÃO
Área da matrícula nº 11.111: 12,10 ha
Área da matrícula nº 22.222: 4,84 ha
Atibaia, 20 de maio de 2026.
"""

ALVO_2 = Alvo(matriculas=frozenset({"22222"}), area_ha=4.84, valores=(357000.0, 420000.0))
ALVO_1 = Alvo(matriculas=frozenset({"11111"}), area_ha=12.10)


def _texto(doc):
    return "\n".join(doc.paginas)


def test_alvo_do_anuncio_junta_o_que_identifica_o_imovel():
    alvo = alvo_do_anuncio({"matricula": "22.222", "area_ha": 4.84, "avaliacao": None, "lance_min": 357000.0,
                            "pracas": [{"n": 1, "lance_min": 420000.0}, {"n": 2, "lance_min": None}],
                            "ccir": "555.666.777.888-9", "cib": None})
    assert alvo.matriculas == {"22222"}
    assert alvo.area_ha == 4.84
    assert alvo.valores == (357000.0, 420000.0)
    assert alvo.codigos == {"5556667778889"}
    assert alvo_do_anuncio({}).vazio and alvo_do_anuncio(None).vazio
    assert alvo_do_anuncio({"matricula": "5.815 e 5.816"}).matriculas == {"5815", "5816"}


def test_edital_de_dois_lotes_fica_com_o_lote_do_anuncio():
    doc = ler_texto(DOIS_LOTES)
    r = recortar(doc, ALVO_2)
    assert (r.modo, r.itens, r.escolhido, r.varios) == ("itens", 2, "Lote 2", True)
    geral, proprio = _texto(r.geral), _texto(r.proprio)
    assert len(r.geral.paginas) == len(r.proprio.paginas) == len(doc.paginas) == 2
    assert "11.111" not in geral and "arrendatário" not in geral and "950.000,00" not in geral
    assert "DA COMISSÃO" in geral and "22.222" in geral and "420.000,00" in geral
    assert "22.222" in proprio and "desocupado" in proprio and "420.000,00" in proprio
    assert "DA COMISSÃO" not in proprio and "11.111" not in proprio
    assert "19 de novembro" not in proprio and "19 de novembro" in geral


def test_primeiro_lote_nao_leva_nada_do_segundo():
    r = recortar(ler_texto(DOIS_LOTES), ALVO_1)
    assert (r.modo, r.escolhido) == ("itens", "Lote 1")
    geral, proprio = _texto(r.geral), _texto(r.proprio)
    assert "22.222" not in geral and "1.234,56" not in geral and "420.000,00" not in geral
    assert "11.111" in proprio and "950.000,00" in proprio and "Outro Credor" in proprio
    assert "DOS DÉBITOS" in geral and "19 de novembro" in geral


def test_itens_com_totais_e_clausulas_depois():
    alvo = Alvo(matriculas=frozenset({"44444"}), valores=(434000.0,))
    r = recortar(ler_texto(DOIS_ITENS), alvo)
    assert (r.modo, r.itens, r.escolhido) == ("itens", 2, "Item 2")
    geral, proprio = _texto(r.geral), _texto(r.proprio)
    assert "33.333" not in geral and "217.000,00" not in geral
    assert "44.444" in proprio and "434.000,00" in proprio
    assert "AVALIAÇÃO TOTAL" not in proprio and "930.000,00" not in proprio  # o total não é dado do item
    assert "IMÓVEL OCUPADO" in geral and "COMISSÃO" in geral and "AVALIAÇÃO TOTAL" in geral

    r = recortar(ler_texto(DOIS_ITENS), Alvo(matriculas=frozenset({"33333"})))
    assert r.escolhido == "Item 1"
    geral = _texto(r.geral)
    assert "44.444" not in geral and "434.000,00" not in geral and "930.000,00" not in geral
    assert "ÔNUS: Itens 01 e 02" in geral and "COMISSÃO" in geral


def test_anuncio_que_reune_os_itens_nao_e_recortado():
    r = recortar(ler_texto(DOIS_ITENS), Alvo(matriculas=frozenset({"33333", "44444"})))
    assert (r.modo, r.conjunto, r.varios, r.itens) == ("", True, False, 2)
    r = recortar(ler_texto(DOIS_ITENS), Alvo(valores=(651000.0,)))  # o lance do anúncio é o total
    assert (r.modo, r.conjunto) == ("", True)


@pytest.mark.parametrize("alvo", [None, Alvo(), Alvo(matriculas=frozenset({"99999"})), Alvo(area_ha=55.0)])
def test_sem_reconhecer_o_alvo_nao_recorta_mas_avisa(alvo):
    r = recortar(ler_texto(DOIS_LOTES), alvo)
    assert (r.modo, r.varios, r.itens) == ("", True, 2)
    assert r.geral is None and r.proprio is None


def test_documento_de_um_so_imovel_fica_como_esta():
    um = DOIS_LOTES.split("Lote 2 -")[0].replace("Lote 1 - ", "Lote único - ")
    r = recortar(ler_texto(um), ALVO_1)
    assert (r.modo, r.varios, r.conjunto) == ("", False, False)
    # número de lote urbano na descrição não é título de item
    urbano = "EDITAL\nImóvel: lote 12 da quadra B, com 500 m².\nLote 12 - quadra B, matrícula nº 5.000.\nlote 13, quadra B, confrontante."
    assert recortar(ler_texto(urbano), Alvo(matriculas=frozenset({"5000"}))).modo == ""


def test_laudo_conjunto_separa_pela_matricula():
    doc = ler_texto(LAUDO_CONJUNTO)
    r = recortar(doc, ALVO_2)
    assert (r.modo, r.itens, r.escolhido, r.varios) == ("matriculas", 2, "matrícula 22.222", True)
    geral, proprio = _texto(r.geral), _texto(r.proprio)
    assert "400.000,00" in proprio and "4,84 ha" in proprio and "vegetação nativa" in proprio
    assert "900.000,00" not in proprio and "12,10" not in proprio and "arrendatário" not in proprio
    assert "900.000,00" not in geral and "arrendatário" not in geral and "curral" not in geral
    assert "Objeto: avaliação de dois imóveis" in geral
    assert len(r.geral.paginas) == len(doc.paginas)


def test_laudo_de_um_imovel_com_vizinho_citado_uma_vez_nao_e_recortado():
    laudo = LAUDO_CONJUNTO.replace("Valor do imóvel da matrícula nº 11.111 = R$ 900.000,00\n", "").replace(
        "Área da matrícula nº 11.111: 12,10 ha\n", "")
    assert recortar(ler_texto(laudo), ALVO_2).modo == ""
    # sem a matrícula do anúncio no texto, avisa que há mais de um imóvel e não recorta
    r = recortar(ler_texto(LAUDO_CONJUNTO.replace("22.222", "11.111")), ALVO_2)
    assert r.modo == ""


def test_fichas_de_pesquisa_saem_do_laudo():
    paginas = ["LAUDO DE AVALIAÇÃO\nImóvel avaliando: Sítio Outono, matrícula nº 22.222.", "METODOLOGIA\nMétodo comparativo."]
    for n in range(1, 4):
        paginas.append(f"AMOSTRA 0{n}\nOFERTA: R$ {n}00.000,00\nFazenda arrendada para terceiros, ocupada pelo caseiro.")
        paginas.append(f"Fotos da amostra 0{n}.")
    paginas.append("ANEXO III\nDocumentos do imóvel avaliando.")
    doc = ler_texto("\f".join(paginas))
    novo, fora = sem_fichas_de_pesquisa(doc)
    assert fora == [3, 4, 5, 6, 7, 8]
    assert len(novo.paginas) == len(doc.paginas) and novo.total_paginas == doc.total_paginas
    assert "arrendada" not in "\n".join(novo.paginas) and "ANEXO III" in novo.paginas[8]
    mesmo, fora = sem_fichas_de_pesquisa(ler_texto("\f".join(paginas[:2])))
    assert fora == []


# --------------------------------------------------------------------------- #
# Extração com o imóvel do anúncio
# --------------------------------------------------------------------------- #

def test_extracao_le_o_lote_do_anuncio_e_as_clausulas_gerais():
    ex = extrair(ler_texto(DOIS_LOTES), "edital", alvo=ALVO_2)
    f = ex.fatos
    assert (ex.itens, ex.trecho, ex.incerto) == (2, "Lote 2", False)
    assert f["matricula"] == "22222" and f["area_ha"] == 4.84 and f["avaliacao"] == 420000.0
    assert f["processo"] == PROCESSO and f["comissao_pct"] == 5.0 and f["lance_minimo_pct"] == 85.0
    assert "parcelamento" in f and len(f["pracas"]) == 2
    assert f["ocupacao"] == "desocupado" and not {"ocupado", "arrendamento"} & ex.sinais
    assert f["onus"] == ["Penhora (Av.3, a deste processo)"] and "penhoras_multiplas" not in ex.sinais
    assert "1.234,56" in f["debitos"]
    assert any("Lote 2" in a for a in ex.avisos) and not any("vários lotes" in a for a in ex.avisos)
    assert all(c == "alta" for c in ex.certeza_sinais.values())

    ex = extrair(ler_texto(DOIS_LOTES), "edital", alvo=ALVO_1)
    f = ex.fatos
    assert ex.trecho == "Lote 1" and f["matricula"] == "11111" and f["area_ha"] == 12.1 and f["avaliacao"] == 950000.0
    assert f["ocupacao"] == "ocupado" and ex.certeza_sinais["ocupado"] == "alta" and "arrendamento" in ex.sinais
    assert f["onus"] == ["Hipoteca (R.2, em favor do exequente)", "Penhora (Av.4, a deste processo)", "Penhora (Av.6)"]
    assert ex.certeza_sinais["penhoras_multiplas"] == "alta"  # a penhora do Av.6 é de outro credor
    assert "1.234,56" not in f.get("debitos", "")


def test_sem_saber_qual_e_o_lote_nada_proprio_e_extraido():
    ex = extrair(ler_texto(DOIS_LOTES), "edital")
    assert ex.incerto and ex.itens == 2 and not ex.trecho
    assert not {"matricula", "area_ha", "avaliacao", "ocupacao"} & set(ex.fatos)
    assert ex.fatos["processo"] == PROCESSO and ex.fatos["comissao_pct"] == 5.0
    assert any("vários lotes" in a for a in ex.avisos)
    assert ex.sinais and all(c != "alta" for c in ex.certeza_sinais.values())


def test_anuncio_que_reune_os_itens_fica_sem_dados_proprios():
    ex = extrair(ler_texto(DOIS_ITENS), "edital", alvo=Alvo(matriculas=frozenset({"33333", "44444"})))
    assert ex.incerto and ex.itens == 2 and not ex.trecho
    assert not {"matricula", "area_ha", "avaliacao"} & set(ex.fatos)
    assert any("mais de um dos 2 itens" in a for a in ex.avisos)


def test_clausulas_de_praxe_nao_viram_risco_do_imovel():
    ex = extrair(ler_texto(DOIS_ITENS), "edital", alvo=Alvo(matriculas=frozenset({"44444"}), valores=(434000.0,)))
    f = ex.fatos
    assert (ex.trecho, f["matricula"], f["area_ha"]) == ("Item 2", "44444", 7.26)
    # a avaliação é a atualizada; a data é a da avaliação original, e o valor original fica guardado
    assert f["avaliacao"] == 620000.0 and f["avaliacao_data"] == "2025-03-10" and f["avaliacao_original"] == 600000.0
    assert f["lance_minimo_pct"] == 70.0 and f["comissao_pct"] == 5.0
    # quota do coproprietário sobre o produto (art. 843 do CPC), título "IMÓVEL OCUPADO:", hipoteca em tese
    assert not {"fracao_ideal", "ocupado", "direitos_possessorios", "penhoras_multiplas", "nua_propriedade"} & ex.sinais
    assert "ocupacao" not in f and "onus" not in f
    assert any("desocupação por cláusula geral" in a for a in ex.avisos)
    # a cláusula condicional de débitos fica como hipótese, sem afirmar que a dívida é de quem compra
    assert ex.certeza_sinais.get("debitos_arrematante") == "baixa"
    assert f["debitos"].startswith("Ao arrematante, em hipótese que o documento prevê:")


def test_laudo_de_dois_imoveis_le_so_os_trechos_da_matricula_do_anuncio():
    ex = extrair(ler_texto(LAUDO_CONJUNTO), "laudo", alvo=ALVO_2)
    f = ex.fatos
    assert (ex.itens, ex.trecho, ex.incerto) == (2, "matrícula 22.222", True)
    assert f["matricula"] == "22222" and f["area_ha"] == 4.84 and f["avaliacao"] == 400000.0
    assert f["vegetacao_nativa_pct"] == 100.0
    assert not {"ocupado", "arrendamento"} & ex.sinais  # o arrendatário é do outro imóvel; a "região ocupada" não conta
    assert any("matrícula 22.222" in a for a in ex.avisos)


def test_arquivo_de_matricula_que_e_copia_do_edital_nao_e_reconhecido():
    carimbo = ("Este documento é cópia do original, assinado digitalmente por ESCREVENTE FICTICIO, liberado nos autos "
               "em 01/02/2026.\nPara conferir o original, acesse o site do tribunal e informe o processo.\n")
    misto = "\f".join([carimbo] * 3) + "\f" + DOIS_LOTES
    ex = extrair(ler_texto(misto), "matricula", alvo=ALVO_2)
    assert not ex.reconhecido and ex.trecho == "Lote 2"
    assert ex.fatos.get("onus") == ["Penhora (Av.3, a deste processo)"] and "penhoras_multiplas" not in ex.sinais
    # a matrícula de verdade continua reconhecida, com ou sem carimbo na frente
    matricula = ("REGISTRO DE IMÓVEIS DE ATIBAIA\nMATRÍCULA Nº 22.222 - LIVRO 2 - REGISTRO GERAL\n"
                 "IMÓVEL: Sítio Outono, com área de 4,84 ha.\nR.1 - COMPRA E VENDA. Adquirente: Fulano Ficticio.\n")
    assert extrair(ler_texto(carimbo + matricula), "matricula", alvo=ALVO_2).reconhecido
    assert extrair(ler_texto(matricula), "matricula").reconhecido


def test_fichas_com_oferta_no_texto_e_anexo_de_fichas_saem_do_laudo():
    cabecalho = "PERÍCIAS FICTÍCIAS LTDA\nRua Inventada, 10 - Cidade Exemplo\n"
    paginas = [cabecalho + "LAUDO DE AVALIAÇÃO\nImóvel avaliando: gleba com área de 10,89 ha, matrícula nº 22.222.",
               cabecalho + "O estudo de mercado considera as ofertas disponíveis na região.",
               cabecalho + "Valor total de avaliação do imóvel: R$ 850.000,00."]
    for n, area in enumerate(("6,05", "12,10", "6,92"), 1):
        titulo = "ANEXO 01 – FICHAS DE PESQUISAS\n" if n == 1 else ""
        paginas.append(f"{cabecalho}{titulo}Sítio com benfeitorias e pastagem. Área {area} hectares em OFERTA por R$ {n}20.000,00")
    paginas.append(cabecalho + "ANEXO 02 – DOCUMENTOS\nCópia da certidão do imóvel.")
    doc = ler_texto("\f".join(paginas))
    novo, fora = sem_fichas_de_pesquisa(doc)
    assert fora == [4, 5, 6] and "ANEXO 02" in novo.paginas[6]
    ex = extrair(doc, "laudo")
    assert ex.fatos["area_ha"] == 10.89 and ex.fatos["avaliacao"] == 850000.0
    assert any("fichas de pesquisa de mercado" in a and "p. 4 a 6" in a for a in ex.avisos)


@pytest.mark.parametrize("frase, esperado", [
    ("Constatou-se que o imóvel tem aproximadamente 99,54 % de área de vegetação nativa.", 99.54),
    ("Cerca de 80% da área total é coberta por mata nativa.", 80.0),
    ("A vegetação nativa ocupa 65% do imóvel.", 65.0),
    ("Fator de depreciação em função de toda a área do imóvel ser composta por vegetação nativa.", 100.0),
    ("O imóvel não possui vegetação nativa em 30% da área.", None),
    ("A reserva legal corresponde a 20% da área do imóvel.", None),
    ("Pastagem em 90% da área, com boa aguada.", None),
])
def test_percentual_de_vegetacao_nativa(frase, esperado):
    ex = extrair(ler_texto("LAUDO DE AVALIAÇÃO\nImóvel rural com área de 6,27 ha, matrícula nº 22.222.\n" + frase), "laudo")
    assert ex.fatos.get("vegetacao_nativa_pct") == esperado


@pytest.mark.parametrize("frase", [
    "IMÓVEL OCUPADO: A desocupação do imóvel será realizada mediante mandado de imissão na posse.",
    "A área é ocupada por pastagem e por pequena lavoura de milho.",
    "A região é ocupada em sua maioria por propriedades rurais de diversos tamanhos.",
    "O bairro é ocupado predominantemente por chácaras de recreio.",
])
def test_ocupado_que_nao_fala_de_quem_ocupa_o_imovel(frase):
    ex = extrair(ler_texto(f"EDITAL DE LEILÃO\nProcesso nº {PROCESSO}\nImóvel rural, matrícula nº 22.222.\n{frase}"), "edital")
    assert "ocupacao" not in ex.fatos and "ocupado" not in ex.sinais


def test_ocupacao_afirmada_continua_valendo():
    base = f"EDITAL DE LEILÃO\nProcesso nº {PROCESSO}\nImóvel rural, matrícula nº 22.222.\n"
    for frase in ("O imóvel encontra-se ocupado pelo executado.", "Imóvel ocupado por terceiros.",
                  "IMÓVEL OCUPADO: sim, pelo caseiro, que reside no local."):
        ex = extrair(ler_texto(base + frase), "edital")
        assert ex.fatos.get("ocupacao") == "ocupado", frase


@pytest.mark.parametrize("clausula", [
    "BAIXA PENHORAS, DEMAIS ÔNUS E TRIBUTOS: Caso haja penhoras ou hipotecas, o Juízo determinará a baixa.",
    "HIPOTECA: Eventual gravame de hipoteca extingue-se com a arrematação.",
    "Serão intimados os eventuais: coproprietários; titular de: usufruto, uso, habitação, enfiteuse ou direito de superfície.",
    "O saldo parcelado será garantido por hipoteca judicial sobre o próprio bem imóvel.",
    "Uso do solo: pastagem, estradas internas e servidões de passagem usuais na região.",
])
def test_onus_citado_so_em_clausula_de_praxe_nao_entra_na_lista(clausula):
    ex = extrair(ler_texto(f"EDITAL DE LEILÃO\nProcesso nº {PROCESSO}\nImóvel rural, matrícula nº 22.222.\n{clausula}"), "edital")
    assert "onus" not in ex.fatos and "penhoras_multiplas" not in ex.sinais


def test_onus_afirmado_continua_na_lista():
    base = f"EDITAL DE LEILÃO\nProcesso nº {PROCESSO}\nImóvel rural, matrícula nº 22.222.\n"
    ex = extrair(ler_texto(base + "Ônus: o imóvel está livre de dívidas, exceto a hipoteca registrada no R.5 em favor do Banco Fictício."), "edital")
    assert ex.fatos["onus"] == ["Hipoteca (R.5)"]
    ex = extrair(ler_texto(base + "R.5 - Hipoteca em favor do Banco Fictício: dívida de R$ 100.000,00."), "edital")
    assert ex.fatos["onus"] == ["Hipoteca (R.5)"]
    ex = extrair(ler_texto(base + "Sobre o imóvel há servidão de passagem instituída em favor do vizinho."), "edital")
    assert ex.fatos["onus"] == ["Servidão"]


def test_gravame_do_proprio_processo_e_acao_averbada():
    base = f"EDITAL DE LEILÃO\nProcesso nº {PROCESSO}\nImóvel rural, matrícula nº 22.222.\nÔnus e gravames: "
    # só a hipoteca do exequente e a penhora do processo: não há outros credores
    ex = extrair(ler_texto(base + "R.1 - HIPOTECA em favor de Banco Fictício S.A. (exequente da presente Ação); "
                                  f"AV.2 - PENHORA expedida nos autos nº {PROCESSO}."), "edital")
    assert ex.fatos["onus"] == ["Hipoteca (R.1, em favor do exequente)", "Penhora (Av.2, a deste processo)"]
    assert "penhoras_multiplas" not in ex.sinais
    # penhora de outro processo e ação de outro credor averbada: há outros credores
    ex = extrair(ler_texto(base + "AV.2 - PENHORA referente aos autos da presente Ação; "
                                  f"AV.3 - PENHORA expedida nos autos nº {OUTRO_PROCESSO}."), "edital")
    assert ex.fatos["onus"] == ["Penhora (Av.2, a deste processo)", "Penhora (Av.3)"]
    assert ex.certeza_sinais["penhoras_multiplas"] == "alta"
    ex = extrair(ler_texto(base + "AV.2 - PENHORA referente aos autos da presente Ação; AV.5 - Ajuizamento de Ação, "
                                  f"expedida pelo Juízo da 2ª Vara Cível, autos nº {OUTRO_PROCESSO}."), "edital")
    assert ex.fatos["onus"] == ["Penhora (Av.2, a deste processo)", "Averbação de ação (Av.5)"]
    assert ex.certeza_sinais["penhoras_multiplas"] == "alta"
    # hipoteca de outro banco, com o exequente citado em outra frase
    ex = extrair(ler_texto(base + "R.1 - HIPOTECA em favor de Outro Banco S.A.. O exequente requereu a venda."), "edital")
    assert ex.fatos["onus"] == ["Hipoteca (R.1)"] and ex.certeza_sinais["penhoras_multiplas"] == "alta"
