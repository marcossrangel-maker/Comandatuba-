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
    assert not {"matricula", "area_ha", "avaliacao", "onus"} & set(ex.fatos)
    assert any("mais de um dos 2 itens" in a for a in ex.avisos)
    assert ex.sinais and "alta" not in ex.certeza_sinais.values()


def test_anuncio_que_reune_dois_de_tres_lotes_nao_afirma_o_que_e_do_terceiro():
    tres = """EDITAL DE LEILÃO JUDICIAL
Lote 1 - Imóvel da matrícula nº 11.111, com área de 12,10 ha. Imóvel desocupado.
Lote 2 - Imóvel da matrícula nº 22.222, com área de 4,84 ha. Imóvel desocupado.
Lote 3 - Imóvel da matrícula nº 33.333, com área de 7,26 ha. Possui contrato de arrendamento rural em vigor.
Ônus: R.6 - HIPOTECA em favor de Outro Banco S.A.; AV.7 - INDISPONIBILIDADE de bens.
DA COMISSÃO: A comissão do leiloeiro é de 5%.
"""
    ex = extrair(ler_texto(tres), "edital", alvo=Alvo(matriculas=frozenset({"11111", "22222"})))
    assert ex.incerto and ex.itens == 3 and "onus" not in ex.fatos
    assert "alta" not in ex.certeza_sinais.values()  # o que for lido sai como "pode indicar"
    assert ex.fatos["comissao_pct"] == 5.0


def test_trecho_sem_dono_certo_so_entra_como_sinal_a_confirmar(monkeypatch):
    from garimpo.dd import extrair as modulo
    from garimpo.dd.recorte import Recorte
    proprio = "Lote 1 - Imóvel da matrícula nº 11.111, com área de 12,10 ha.\n"
    geral = ler_texto("EDITAL DE LEILÃO JUDICIAL\n" + proprio + "A comissão do leiloeiro é de 5% sobre o valor da arrematação.\n")
    duvidoso = ler_texto("O imóvel encontra-se ocupado por posseiros.\nÔnus: AV.8 - INDISPONIBILIDADE de bens.\n")
    recorte = Recorte(modo="itens", itens=2, escolhido="Lote 1", varios=True, geral=geral, proprio=ler_texto(proprio),
                      duvidoso=duvidoso)
    monkeypatch.setattr(modulo, "recortar", lambda doc, alvo: recorte)
    ex = extrair(geral, "edital", alvo=ALVO_1)
    assert ex.fatos["matricula"] == "11111" and not {"ocupacao", "onus"} & set(ex.fatos)
    assert (ex.certeza_sinais["ocupado"], ex.certeza_sinais["indisponibilidade"]) == ("baixa", "baixa")
    assert ex.evidencias_sinais["ocupado"] and any("não pôde ser atribuída" in a for a in ex.avisos)
    # sem trecho duvidoso, nada muda
    recorte.duvidoso = None
    ex = extrair(geral, "edital", alvo=ALVO_1)
    assert not ex.sinais and not any("não pôde ser atribuída" in a for a in ex.avisos)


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


def test_carimbo_com_numero_de_processo_nao_muda_de_quem_e_o_gravame():
    # cópia do edital juntada a outro processo (precatória, cumprimento): o carimbo do tribunal traz o número de lá
    # e cai no meio do texto, logo depois da linha dos ônus
    carimbo = (f"Para conferir o original, acesse o site https://tribunal.test/conferencia.do, informe o processo "
               f"{OUTRO_PROCESSO} e código AbCdEf12.\nEste documento é cópia do original, assinado digitalmente por "
               "ESCREVENTE FICTICIO e Tribunal de Justica do Estado de Sao Paulo, protocolado em 01/02/2026 às 10:20 , "
               "sob o número WABC26700000001 .\n")
    onus = "Ônus e Gravames: AV.3 - PENHORA referente aos autos da presente Ação.\n"
    assert DOIS_LOTES.count(onus) == 1
    carimbado = DOIS_LOTES.replace(onus, onus.rstrip(".\n") + ";\n" + carimbo)
    for tipo in ("edital", "matricula"):
        limpo, com_carimbo = (extrair(ler_texto(texto), tipo, alvo=ALVO_2) for texto in (DOIS_LOTES, carimbado))
        assert com_carimbo.fatos.get("onus") == limpo.fatos.get("onus") == ["Penhora (Av.3, a deste processo)"], tipo
        assert com_carimbo.sinais == limpo.sinais and "penhoras_multiplas" not in com_carimbo.sinais, tipo
        assert com_carimbo.trecho == limpo.trecho == "Lote 2", tipo
        assert OUTRO_PROCESSO not in str(com_carimbo.fatos), tipo


def test_fichas_com_oferta_no_texto_e_anexo_de_fichas_saem_do_laudo():
    cabecalho = "PERÍCIAS FICTÍCIAS LTDA\nRua Inventada, 10 - Cidade Exemplo\n"
    paginas = [cabecalho + "LAUDO DE AVALIAÇÃO\nImóvel avaliando: gleba com área de 10,89 ha, matrícula nº 22.222.",
               cabecalho + "O estudo de mercado considera as ofertas disponíveis na região.",
               cabecalho + "Valor total de avaliação do imóvel: R$ 850.000,00."]
    for n, area in enumerate(("6,05", "12,10", "6,92"), 1):
        titulo = "ANEXO 01 \u2013 FICHAS DE PESQUISAS\n" if n == 1 else ""
        paginas.append(f"{cabecalho}{titulo}Sítio com benfeitorias e pastagem. Área {area} hectares em OFERTA por R$ {n}20.000,00")
    paginas.append(cabecalho + "ANEXO 02 \u2013 DOCUMENTOS\nCópia da certidão do imóvel.")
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


# --------------------------------------------------------------------------- #
# Separação dos itens: rótulos, títulos, cláusulas e frases que citam os lotes
# --------------------------------------------------------------------------- #

A_11 = Alvo(matriculas=frozenset({"11111"}), area_ha=12.1, valores=(900000.0,))
A_22 = Alvo(matriculas=frozenset({"22222"}), area_ha=4.84, valores=(420000.0,))
SO_22 = Alvo(matriculas=frozenset({"22222"}))
CABECA = "EDITAL DE LEILÃO JUDICIAL\n"
LOTE_1 = "Lote 1 - Imóvel da matrícula nº 11.111, com área de 12,10 ha.\n"
LOTE_2 = "Lote 2 - Imóvel da matrícula nº 22.222, com área de 4,84 ha.\n"
LOTE_3 = "Lote 3 - Imóvel da matrícula nº 33.333, com área de 7,26 ha.\n"
VALOR_1, VALOR_2 = "Avaliação: R$ 900.000,00.\n", "Avaliação: R$ 420.000,00.\n"
COMISSAO = "DA COMISSÃO: A comissão do leiloeiro é de 5%.\n"
GRAVES = "R.7 - HIPOTECA em favor de Outro Banco S.A.; AV.8 - INDISPONIBILIDADE de bens."


def _ler(texto, alvo, tipo="edital"):
    return extrair(ler_texto(texto), tipo, alvo=alvo)


@pytest.mark.parametrize("rotulo", ["DOS ÔNUS:", "ÔNUS:", "DOS DÉBITOS E ÔNUS:", "DOS ÔNUS E GRAVAMES -"])
def test_rotulo_que_se_repete_nos_lotes_nao_encerra_o_ultimo(rotulo):
    t = (CABECA + LOTE_1 + f"{rotulo} nada consta.\nAVALIAÇÃO: R$ 900.000,00.\nOCUPAÇÃO: imóvel desocupado.\n"
         + LOTE_2 + f"{rotulo} {GRAVES}\nAVALIAÇÃO: R$ 420.000,00.\nOCUPAÇÃO: o imóvel encontra-se ocupado por posseiros.\n" + COMISSAO)
    ex = _ler(t, A_11)
    assert ex.trecho == "Lote 1" and "onus" not in ex.fatos and not ex.sinais
    assert ex.fatos["ocupacao"] == "desocupado" and ex.fatos["comissao_pct"] == 5.0
    ex = _ler(t, A_22)
    assert ex.fatos["onus"] == ["Hipoteca (R.7)", "Indisponibilidade (Av.8)"] and ex.fatos["avaliacao"] == 420000.0
    assert ex.certeza_sinais["ocupado"] == "alta" and ex.fatos["comissao_pct"] == 5.0


@pytest.mark.parametrize("campo", ["VISITAÇÃO: mediante agendamento.", "PAGAMENTO: à vista.", "DO PREÇO: conforme a avaliação."])
@pytest.mark.parametrize("nos_dois", [True, False])
def test_campo_no_meio_do_ultimo_lote_nao_solta_os_onus_dele(campo, nos_dois):
    t = (CABECA + LOTE_1 + (campo + "\n" if nos_dois else "") + "ÔNUS: nada consta.\nAVALIAÇÃO: R$ 900.000,00.\n"
         + LOTE_2 + f"{campo}\nÔNUS:\n{GRAVES.replace('; ', ';' + chr(10))}\nAVALIAÇÃO: R$ 420.000,00.\n" + COMISSAO)
    ex = _ler(t, A_11)
    assert "onus" not in ex.fatos and not ex.sinais and ex.fatos["comissao_pct"] == 5.0
    ex = _ler(t, A_22)
    assert ex.fatos["avaliacao"] == 420000.0 and "indisponibilidade" in ex.sinais


@pytest.mark.parametrize("cabecalho", ["", "LEILÕES FICTÍCIOS S.A.\n"])
def test_frase_igual_nos_lotes_de_cada_pagina_nao_e_cabecalho(cabecalho):
    paginas = [CABECA + "A comissão do leiloeiro é de 5% sobre o valor da arrematação."]
    for i, m in enumerate(("11.111", "22.222", "33.333", "44.444"), 1):
        risco = ("Imóvel cercado.\nÔnus: nada consta." if i == 2 else
                 "O imóvel encontra-se ocupado por posseiros.\nÔnus: penhora em favor de Outro Credor Ltda.")
        paginas.append(f"Lote {i} - Imóvel da matrícula nº {m}, com área de {i}0,00 ha.\nAvaliação: R$ {i}00.000,00.\n"
                       f"Acesso por estrada municipal.\nBenfeitorias: casa sede.\n{risco}")
    doc = ler_texto("\f".join(cabecalho + p for p in paginas))
    ex = extrair(doc, "edital", alvo=SO_22)
    assert ex.trecho == "Lote 2" and not {"ocupacao", "onus"} & set(ex.fatos) and not ex.sinais
    assert cabecalho.strip() in _texto(recortar(doc, SO_22).geral)
    # no lote que tem a frase, ela vale
    ex = extrair(doc, "edital", alvo=Alvo(matriculas=frozenset({"44444"})))
    assert ex.fatos["ocupacao"] == "ocupado" and ex.fatos["onus"] == ["Penhora"]


@pytest.mark.parametrize("clausulas", [
    ("DA OCUPAÇÃO: O imóvel encontra-se ocupado por posseiros.",
     "DOS ÔNUS: Consta AV.5 - INDISPONIBILIDADE de bens e R.6 - PENHORA em favor de Outro Credor Ltda.",
     "DA COMISSÃO: A comissão do leiloeiro é de 5% sobre o valor da arrematação."),
    ("O imóvel encontra-se ocupado por posseiros.",
     "Ônus: AV.5 - INDISPONIBILIDADE de bens e R.6 - PENHORA do imóvel em favor de Outro Credor Ltda., no valor de R$ 90.000,00.",
     "A comissão do leiloeiro é de 5% sobre o valor da arrematação."),
])
@pytest.mark.parametrize("alvo", [SO_22, A_22, None])
def test_clausulas_numeradas_como_item_nao_sao_outros_imoveis(clausulas, alvo):
    itens = ["Imóvel rural, matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.", *clausulas]
    t = CABECA + "".join(f"ITEM {n} - {texto}\n" for n, texto in enumerate(itens, 1))
    ex = _ler(t, alvo)
    assert not ex.trecho and not ex.incerto
    assert ex.fatos["ocupacao"] == "ocupado" and ex.fatos["comissao_pct"] == 5.0 and ex.fatos["avaliacao"] == 420000.0
    assert {"Penhora (R.6)", "Indisponibilidade (Av.5)"} == set(ex.fatos["onus"])
    assert ex.certeza_sinais["ocupado"] == ex.certeza_sinais["indisponibilidade"] == "alta"


@pytest.mark.parametrize("bem", ["Trator marca Fictícia, ano 2010", "Ordenhadeira mecânica"])
def test_outro_bem_do_edital_nao_esconde_o_que_se_diz_do_imovel(bem):
    t = (CABECA + "Bem 1 - Imóvel rural da matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n"
         f"Bem 2 - {bem}, avaliado em R$ 80.000,00.\n"
         "O imóvel encontra-se ocupado por posseiros.\nÔnus: AV.5 - INDISPONIBILIDADE de bens.\n")
    ex = _ler(t, SO_22)
    assert ex.trecho == "Bem 1" and ex.fatos["avaliacao"] == 420000.0
    assert {"ocupado", "indisponibilidade"} <= ex.sinais
    assert "80.000,00" not in _texto(recortar(ler_texto(t), SO_22).geral)


def test_partes_de_um_imovel_so_nao_sao_lotes():
    for partes in ("Gleba 1 - pastagem, com 5,00 ha.\nGleba 2 - mata, com 3,00 ha.\n",
                   "Área 1 - Pastagem com 5,00 ha, avaliada em R$ 300.000,00.\nÁrea 2 - Mata com 3,00 ha, avaliada em R$ 120.000,00.\n",
                   "Item 1 - Casa sede com 200 m², avaliada em R$ 100.000,00.\nItem 2 - Curral com 300 m², avaliado em R$ 30.000,00.\n"):
        t = ("LAUDO DE AVALIAÇÃO\nImóvel da matrícula nº 22.222, com área de 8,00 ha, dividido em:\n" + partes
             + "O imóvel encontra-se ocupado por posseiros.\nValor total da avaliação: R$ 420.000,00.\n")
        ex = _ler(t, SO_22, "laudo")
        assert not ex.incerto and ex.fatos["ocupacao"] == "ocupado" and ex.fatos["matricula"] == "22222", partes


MEMORIAL = CABECA + """Imóvel rural com área de 4,84 ha, objeto da matrícula nº 22.222 do Registro de Imóveis de Atibaia, com a seguinte descrição:
inicia no marco 1 e segue 100 metros, {0};
do marco 2 segue 50 metros, {0};
do marco 3 segue 80 metros, {0}, até o marco 1.
O imóvel encontra-se ocupado por posseiros.
Ônus: AV.5 - INDISPONIBILIDADE de bens; R.6 - PENHORA em favor de Outro Credor Ltda.
Avaliação: R$ 420.000,00, em 10/03/2026.
A comissão do leiloeiro é de 5% sobre o valor da arrematação.
"""


@pytest.mark.parametrize("vizinho", [
    "confrontando com o imóvel da matrícula nº 11.111",
    "confrontando com Beltrano Inventado, matrícula nº 11.111",
    "fazendo divisa com a matrícula nº 11.111",
    "onde se limita com terras de Beltrano Inventado (matrícula nº 11.111)",
    "com propriedade de Beltrano Inventado, objeto da matrícula nº 11.111",
    "pela cerca da matrícula nº 11.111",
])
@pytest.mark.parametrize("tipo", ["edital", "laudo"])
def test_matricula_de_confrontante_nao_e_outro_imovel(vizinho, tipo):
    t = MEMORIAL.format(vizinho).replace(CABECA, CABECA if tipo == "edital" else "LAUDO DE AVALIAÇÃO\n")
    com, sem = _ler(t, SO_22, tipo), _ler(t, None, tipo)
    assert (com.fatos, com.certeza_sinais, com.incerto) == (sem.fatos, sem.certeza_sinais, False)
    assert com.fatos["ocupacao"] == "ocupado" and com.fatos["avaliacao"] == 420000.0
    assert set(com.fatos["onus"]) == {"Penhora (R.6)", "Indisponibilidade (Av.5)"}


def test_confrontante_de_outro_lote_nao_confunde_a_escolha():
    t = (CABECA + "Lote 1 - Gleba confrontando com a estrada, objeto da matrícula nº 11.111, com 12,10 ha.\n"
         "Lote 2 - Gleba confrontando com a matrícula nº 11.111, objeto da matrícula nº 22.222, com 4,84 ha. Ocupada por posseiros.\n")
    for matricula, trecho in (("11111", "Lote 1"), ("22222", "Lote 2")):
        alvo = Alvo(matriculas=frozenset({matricula}))
        assert recortar(ler_texto(t), alvo).escolhido == trecho
        assert ("ocupado" in _ler(t, alvo).sinais) == (trecho == "Lote 2")


VALORES_DO_LAUDO = """\fVALORES
Valor do imóvel da matrícula nº 11.111 = R$ 900.000,00
Valor do imóvel da matrícula nº 22.222 = R$ 420.000,00
CONCLUSÃO
Área da matrícula nº 11.111: 12,10 ha
Área da matrícula nº 22.222: 4,84 ha
"""


@pytest.mark.parametrize("nome", ["SÍTIO PRIMAVERA\n", "Sítio Primavera\n", "2. IMÓVEL RURAL DE ATIBAIA\n", ""])
def test_descricao_que_vem_antes_da_matricula_do_vizinho_nao_e_do_alvo(nome):
    t = ("LAUDO DE AVALIAÇÃO\nObjeto: avaliação de dois imóveis rurais em Atibaia/SP.\nSÍTIO OUTONO\n"
         "Matrícula nº 22.222, com área de 4,84 ha.\nTerreno plano, com acesso por estrada municipal.\n" + nome +
         "O imóvel encontra-se ocupado por posseiros.\nPossui contrato de arrendamento rural em vigor.\n"
         "Cerca de 80% da área total é coberta por mata nativa.\nMatrícula nº 11.111, com área de 12,10 ha.\n" + VALORES_DO_LAUDO)
    for alvo, area, valor in ((SO_22, 4.84, 420000.0), (Alvo(matriculas=frozenset({"11111"})), 12.1, 900000.0)):
        ex = _ler(t, alvo, "laudo")
        assert not {"ocupacao", "vegetacao_nativa_pct"} & set(ex.fatos)
        assert ex.fatos["area_ha"] == area and ex.fatos["avaliacao"] == valor
        assert ex.certeza_sinais["ocupado"] == ex.certeza_sinais["arrendamento"] == "baixa"  # não some, nem se afirma


def test_trecho_do_outro_imovel_tem_limite_e_o_resto_fica_a_confirmar():
    t = ("LAUDO DE AVALIAÇÃO\nImóvel da matrícula nº 22.222: gleba com área de 4,84 ha.\n"
         "Imóvel da matrícula nº 11.111: gleba com área de 12,10 ha, arrendada a terceiros por contrato de arrendamento rural.\n"
         + "Linha de descrição do terreno.\n" * 13 + "O imóvel encontra-se ocupado por posseiros.\n" + VALORES_DO_LAUDO
         + "OBSERVAÇÕES FINAIS\nConsta indisponibilidade de bens averbada.\n")
    r = recortar(ler_texto(t), SO_22)
    assert r.modo == "matriculas" and "arrendada" not in _texto(r.geral)
    assert "posseiros" in _texto(r.geral) and "posseiros" not in _texto(r.proprio)
    assert _ler(t, SO_22, "laudo").certeza_sinais == {"ocupado": "baixa"}
    assert "indisponibilidade" in _texto(r.geral) and "indisponibilidade" not in _texto(r.proprio)


@pytest.mark.parametrize("um, dois", [
    ("LOTE 1 -", "LOTE 2 -"), ("LOTE 1 (UM):", "LOTE 2 (DOIS):"), ("LOTE 01 (UM) \u2013", "LOTE 02 (DOIS) \u2013"),
    ("1º LOTE:", "2º LOTE:"), ("1° Lote -", "2° Lote -"), ("PRIMEIRO LOTE:", "SEGUNDO LOTE:"), ("LOTE I -", "LOTE II -"),
    ("LOTE Nº I:", "LOTE Nº II:"), ("DO LOTE 1:", "DO LOTE 2:"), ("LOTE 1", "LOTE 2"), ("Lote 1  ", "Lote 2  "),
    ("LOTE 1\n", "LOTE 2\n"), ("Lote: 1\n", "Lote: 2\n"), ("LOTE UM -", "LOTE DOIS -"), ("Gleba 1 -", "Gleba 2 -"),
    ("Área 1 -", "Área 2 -"), ("GLEBA I:", "GLEBA II:"),
])
def test_grafias_de_titulo_de_lote(um, dois):
    t = (CABECA + f"{um} Imóvel rural da matrícula nº 11.111, com área de 12,10 ha, avaliado em R$ 900.000,00.\nÔnus: {GRAVES}\n"
         f"{dois} Imóvel rural da matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n" + COMISSAO)
    ex = _ler(t, A_22)
    assert ex.trecho.endswith(" 2") and not ex.incerto and "onus" not in ex.fatos and not ex.sinais
    assert (ex.fatos["matricula"], ex.fatos["area_ha"], ex.fatos["avaliacao"]) == ("22222", 4.84, 420000.0)
    assert set(_ler(t, A_11).fatos["onus"]) == {"Hipoteca (R.7)", "Indisponibilidade (Av.8)"}


@pytest.mark.parametrize("um, dois", [("a)", "b)"), ("LOTE A:", "LOTE B:"), ("-", "-")])
def test_titulo_desconhecido_nao_empresta_dado_do_vizinho(um, dois):
    t = (CABECA + f"{um} Imóvel rural da matrícula nº 11.111, com área de 12,10 ha, avaliado em R$ 900.000,00.\nÔnus: {GRAVES}\n"
         f"{dois} Imóvel rural da matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n" + COMISSAO)
    r = recortar(ler_texto(t), A_22)
    assert (r.modo, r.itens, r.varios) == ("", 2, True)
    ex = _ler(t, A_22)
    assert ex.incerto and not {"matricula", "area_ha", "avaliacao", "onus"} & set(ex.fatos)
    assert ex.sinais and "alta" not in ex.certeza_sinais.values()


@pytest.mark.parametrize("lotes", [
    "Lote 1 da Quadra B, com 500 m²;\nLote 2 da Quadra B, com 500 m²;\n",
    "LOTE 1 DA QUADRA B\nLOTE 2 DA QUADRA B\n", "Lote 1 - Quadra B\nLote 2 - Quadra B\n", "lote 12, quadra 5\nlote 13, quadra 5\n",
    "Lote 1\nQuadra B\nLote 2\nQuadra B\n",
])
def test_lote_de_loteamento_nao_e_titulo(lotes):
    t = CABECA + "Imóvel da matrícula nº 22.222, formado por:\n" + lotes + "O imóvel encontra-se ocupado por posseiros.\n"
    r = recortar(ler_texto(t), SO_22)
    assert (r.modo, r.varios) == ("", False)


@pytest.mark.parametrize("quebra", ["acesso comum ao\nlote 2. O imóvel", "servidão em favor do referido\nLote 2. O imóvel",
                                    "servidão instituída em favor do imóvel que no presente edital corresponde, portanto, ao\nLote 2 - O imóvel"])
def test_lote_citado_no_comeco_da_linha_por_quebra_nao_e_titulo(quebra):
    t = (CABECA + LOTE_1.replace(".\n", ", com ") + quebra + " encontra-se ocupado por posseiros.\n" + VALOR_1 + LOTE_2 + VALOR_2)
    ex = _ler(t, A_11)
    assert ex.trecho == "Lote 1" and ex.fatos["ocupacao"] == "ocupado" and ex.fatos["avaliacao"] == 900000.0
    assert not _ler(t, A_22).sinais


def test_valor_igual_nao_vence_a_matricula_diferente():
    t = CABECA + LOTE_1 + VALOR_1 + LOTE_2 + VALOR_2
    r = recortar(ler_texto(t), Alvo(matriculas=frozenset({"77777"}), area_ha=3.0, valores=(900000.0, 450000.0)))
    assert (r.modo, r.itens, r.varios) == ("", 2, True)
    # sem matrícula no anúncio, ou sem matrícula no edital, o valor continua servindo
    assert recortar(ler_texto(t), Alvo(valores=(900000.0,))).escolhido == "Lote 1"
    sem = t.replace("Imóvel da matrícula nº 11.111", "Sítio Primavera").replace("Imóvel da matrícula nº 22.222", "Sítio Outono")
    assert recortar(ler_texto(sem), Alvo(matriculas=frozenset({"77777"}), valores=(900000.0,))).escolhido == "Lote 1"


@pytest.mark.parametrize("frase", [
    "Os lotes 1 e 2 estão arrendados, conforme contrato de arrendamento rural em vigor.",
    "OCUPAÇÃO: todos os imóveis possuem contrato de arrendamento rural em vigor.",
    "Ambos os imóveis possuem contrato de arrendamento rural em vigor.",
    "Os imóveis possuem contrato de arrendamento rural em vigor.",
    "Há contrato de arrendamento rural em vigor sobre os lotes 1 a 3.",
    "O lote 1 e o lote 2 possuem contrato de arrendamento rural em vigor.",
    "Os imóveis das matrículas nº 11.111 e 22.222 possuem contrato de arrendamento rural em vigor.",
])
@pytest.mark.parametrize("onde", ["depois", "dentro", "antes"])
def test_frase_que_cita_todos_os_lotes_vale_para_o_do_anuncio(frase, onde):
    lote_2 = LOTE_2.replace(".\n", f". {frase}\n") if onde == "dentro" else LOTE_2
    t = (CABECA + (frase + "\n" if onde == "antes" else "") + LOTE_1 + VALOR_1 + LOTE_3 + "Avaliação: R$ 500.000,00.\n"
         + lote_2.replace("Lote 2", "Lote 4") + VALOR_2 + (frase + "\n" if onde == "depois" else ""))
    t = t.replace("Lote 3 -", "Lote 2 -").replace("Lote 4 -", "Lote 3 -")
    ex = _ler(t, A_11)
    assert ex.trecho == "Lote 1" and ex.certeza_sinais.get("arrendamento") == "alta"
    assert ex.fatos["matricula"] == "11111" and ex.fatos["avaliacao"] == 900000.0
    assert "420.000,00" not in _texto(recortar(ler_texto(t), A_11).geral)


@pytest.mark.parametrize("frase", [
    "O lote 2 encontra-se ocupado por posseiros.", "Os lotes 2 e 3 estão ocupados por posseiros.",
    "O imóvel da matrícula nº 22.222 encontra-se ocupado por posseiros.", "Lote 2: ocupado por posseiros.",
    "Matrícula nº 22.222: imóvel ocupado por posseiros.",
])
def test_frase_sobre_outro_lote_nao_chega_ao_do_anuncio(frase):
    ex = _ler(CABECA + LOTE_1 + VALOR_1 + LOTE_2 + VALOR_2 + LOTE_3 + "Avaliação: R$ 500.000,00.\n" + frase + "\n", A_11)
    assert ex.trecho == "Lote 1" and not ex.sinais and "ocupacao" not in ex.fatos
    # lote de outro imóvel que confronta com o do anúncio também não
    vizinho = LOTE_2.replace(".\n", ", que confronta com os lotes 1 e 3, ocupado por posseiros.\n")
    assert not _ler(CABECA + LOTE_1 + VALOR_1 + vizinho + VALOR_2 + LOTE_3, A_11).sinais


@pytest.mark.parametrize("frase, certeza", [
    ("O imóvel encontra-se ocupado por posseiros.", "baixa"),
    ("DA OCUPAÇÃO: O imóvel encontra-se ocupado por posseiros.", "baixa"),
    ("\nO imóvel encontra-se ocupado por posseiros.\n\nO arrematante receberá o imóvel no estado em que se encontra.", "baixa"),
])
def test_frase_sem_dono_depois_do_ultimo_lote_sai_a_confirmar(frase, certeza):
    t = CABECA + LOTE_1 + VALOR_1 + LOTE_2 + VALOR_2 + frase + "\n"
    ex = _ler(t, A_11)
    assert ex.certeza_sinais == {"ocupado": certeza} and "ocupacao" not in ex.fatos
    r = recortar(ler_texto(t), A_11)
    assert "posseiros" in _texto(r.duvidoso) and "posseiros" not in _texto(r.geral)
    assert len(r.duvidoso.paginas[0].split("\n")) == len(t.split("\n"))
    # quando os lotes trazem a frase na própria descrição, a do último é dele
    t = CABECA + LOTE_1 + "O imóvel encontra-se desocupado.\n" + VALOR_1 + LOTE_2 + "O imóvel encontra-se ocupado por posseiros.\n" + VALOR_2
    assert recortar(ler_texto(t), A_11).duvidoso is None and not _ler(t, A_11).sinais


def test_lote_com_subitens_e_uma_unidade_so():
    t = CABECA + """Lote 1
Item 1 - Imóvel da matrícula nº 11.111, com área de 12,10 ha.
Item 2 - Imóvel da matrícula nº 11.112, com área de 2,00 ha.
Item 3 - Imóvel da matrícula nº 11.113, com área de 3,00 ha.
Avaliação: R$ 900.000,00.
Lote 2
Item 1 - Imóvel da matrícula nº 22.222, com área de 4,84 ha. Ocupado por posseiros.
Item 2 - Imóvel da matrícula nº 22.223, com área de 1,00 ha.
Avaliação: R$ 420.000,00.
"""
    ex = _ler(t, A_22)
    assert (ex.trecho, ex.itens, ex.fatos["matricula"], ex.fatos["avaliacao"]) == ("Lote 2", 2, "22222", 420000.0)
    ex = _ler(t, Alvo(matriculas=frozenset({"11112"})))
    assert ex.trecho == "Lote 1" and not ex.sinais
    # sem o rótulo de fora reconhecido, "Item 1" abre dois imóveis diferentes: nada é atribuído
    r = recortar(ler_texto(t.replace("Lote 1\n", "GRUPO AZUL\n").replace("Lote 2\n", "GRUPO VERDE\n")), A_22)
    assert (r.modo, r.varios) == ("", True)


def test_anuncio_de_dois_lotes_nao_le_o_terceiro():
    t = (CABECA + LOTE_1 + LOTE_2 + LOTE_3.replace(".\n", ". Possui contrato de arrendamento rural em vigor.\n")
         + f"Ônus: {GRAVES}\n" + COMISSAO + "Os lotes 1 e 2 possuem nascente.\n")
    alvo = Alvo(matriculas=frozenset({"11111", "22222"}))
    r = recortar(ler_texto(t), alvo)
    assert (r.modo, r.conjunto, r.proprio, r.duvidoso) == ("", True, None, None)
    geral = _texto(r.geral)
    assert "11.111" in geral and "22.222" in geral and "33.333" not in geral and "arrendamento" not in geral
    ex = _ler(t, alvo)
    assert ex.incerto and not ex.sinais and ex.fatos["comissao_pct"] == 5.0


# --------------------------------------------------------------------------- #
# Fichas de pesquisa do laudo
# --------------------------------------------------------------------------- #

ENCHE = ("O método comparativo direto usa ofertas de imóveis rurais da região, tratadas por fatores de área, de acesso e de "
         "topografia, conforme a norma técnica aplicável às avaliações.\n")
ABRE_O_LAUDO = ["LAUDO DE AVALIAÇÃO\nImóvel avaliando: gleba da matrícula nº 22.222, com área de 4,84 ha.\n" + ENCHE,
                "METODOLOGIA\n" + ENCHE]
CONCLUSOES = [
    "CONCLUSÃO\nO valor de mercado do imóvel avaliando é de R$ 420.000,00.\nO imóvel encontra-se ocupado por posseiros.\n",
    "7. RESULTADO DA AVALIAÇÃO\nValor de mercado: R$ 420.000,00.\nO imóvel encontra-se ocupado por posseiros.\n",
    "Diante do exposto, o imóvel da matrícula nº 22.222 vale R$ 420.000,00.\nAvaliação: R$ 420.000,00.\nO imóvel encontra-se ocupado por posseiros.\n",
]


@pytest.mark.parametrize("conclusao", CONCLUSOES)
def test_conclusao_do_laudo_nao_sai_com_as_fichas(conclusao):
    paginas = list(ABRE_O_LAUDO)
    for n in (1, 2, 3):
        paginas.append(f"AMOSTRA 0{n}\nOFERTA: R$ {n}00.000,00\nFazenda arrendada, com pastagem.\n" + ENCHE)
        if n < 3:
            paginas.append(f"Fotos da amostra 0{n}.\n" + ENCHE)
    sem_fotos = paginas + [conclusao + ENCHE]
    entre = ABRE_O_LAUDO + ["HOMOGENEIZAÇÃO\nAmostra 1\nfator 0,90\nAmostra 2\nfator 0,95\n" + ENCHE, conclusao + ENCHE,
                            "ANEXO I\nCroqui.\n" + ENCHE, "ANEXO II - FICHAS DE PESQUISA\nAMOSTRA 01\nOFERTA: R$ 100.000,00\n" + ENCHE]
    for documento, saem in ((sem_fotos, [3, 4, 5, 6, 7]), (entre, [6])):
        doc = ler_texto("\f".join(documento))
        assert sem_fichas_de_pesquisa(doc)[1] == saem
        ex = extrair(doc, "laudo")
        assert ex.fatos["avaliacao"] == 420000.0 and ex.fatos["ocupacao"] == "ocupado"
        assert ex.certeza_sinais == {"ocupado": "alta"}


@pytest.mark.parametrize("amostra", [
    "AMOSTRA 0{n}\nOFERTA: R$ {n}00.000,00\nFazenda de {n}0 ha, arrendada para terceiros e ocupada pelo caseiro.\n",
    "ELEMENTO {n}\nSítio com {n}0 ha, ocupado por arrendatário, a {n} km do imóvel avaliando.\nFonte: imobiliária da região.\n",
    "Amostra {n}: Fazenda arrendada, com {n}0 ha, ocupada pelo caseiro, em oferta por R$ {n}00.000,00.\n",
    "Sítio de {n}0 ha, arrendado para terceiros\ne ocupado pelo caseiro, em oferta por R$ {n}00.000,00.\n",
])
def test_amostras_numa_pagina_so_saem_sem_levar_o_resto(amostra):
    fichas = "".join(amostra.format(n=n) for n in (1, 2, 3))
    fecho = "VISTORIA\nO imóvel avaliando possui nascente e reserva legal averbada.\n"
    doc = ler_texto("\f".join([ABRE_O_LAUDO[0], "PESQUISA DE MERCADO\n" + ENCHE + fichas + fecho, CONCLUSOES[0].split("O imóvel enc")[0] + ENCHE]))
    novo, saem = sem_fichas_de_pesquisa(doc)
    assert saem == [2] and [len(p.split("\n")) for p in novo.paginas] == [len(p.split("\n")) for p in doc.paginas]
    assert "caseiro" not in novo.paginas[1] and "arrend" not in novo.paginas[1]
    assert "PESQUISA DE MERCADO" in novo.paginas[1] and "nascente" in novo.paginas[1]
    ex = extrair(doc, "laudo")
    assert ex.fatos["area_ha"] == 4.84 and ex.fatos["avaliacao"] == 420000.0 and not {"ocupado", "arrendamento"} & ex.sinais


def test_documento_estranho_nao_derruba_o_recorte():
    for texto in ("Lote 1", "Lote 1\nLote 2", "1º LOTE\n2º LOTE:\n\f\f3º LOTE", "LOTE X -\nLOTE IX -", "Item 1 -\n" * 50,
                  "AMOSTRA 1\nAMOSTRA 2\nfazenda", "matrícula nº 1, matrícula nº 2\n" * 9):
        doc = ler_texto(texto)
        for alvo in (None, Alvo(), A_22):
            r = recortar(doc, alvo)
            assert r.geral is None or len(r.geral.paginas) == len(doc.paginas)
        assert len(sem_fichas_de_pesquisa(doc)[0].paginas) == len(doc.paginas)


# --------------------------------------------------------------------------- #
# Segunda verificação: a frase, e não a linha nem o título, diz de quem é o risco
# --------------------------------------------------------------------------- #

AVALIANDO = "LAUDO DE AVALIAÇÃO\nImóvel avaliando: gleba da matrícula nº 22.222, com área de 4,84 ha."
VALOR_FINAL = "CONCLUSÃO\nO valor de mercado do imóvel avaliando é de R$ 420.000,00."
POSSEIROS = "O imóvel encontra-se ocupado por posseiros.\n"
AMOSTRAS = "".join(f"AMOSTRA {n}\nFazenda de {n}0 ha, com pastagem.\nOferta: R$ {n}00.000,00\n" for n in (1, 2, 3))
SO_11, SO_33 = Alvo(matriculas=frozenset({"11111"})), Alvo(matriculas=frozenset({"33333"}))
TRES_LOTES = LOTE_1 + LOTE_2 + LOTE_3


def _laudo(*meio, fim=VALOR_FINAL):
    return ler_texto("\f".join([AVALIANDO, *meio, fim]))


@pytest.mark.parametrize("pagina, sinais", [
    (AMOSTRAS + POSSEIROS + "Há nascente no terreno.", {"ocupado"}),
    (AMOSTRAS + "Fonte: imobiliária da região.\n" + POSSEIROS, {"ocupado"}),
    (AMOSTRAS.replace("Fazenda de 30 ha, com pastagem.\n", "") + POSSEIROS, {"ocupado"}),  # a última é mais curta
    ("Chega-se ao local pela estrada municipal.\n" + POSSEIROS.replace(".\n", "\n") + "e possui contrato de arrendamento rural em vigor. "
     "Na mesma estrada há sítio em oferta por R$ 400.000,00.", {"ocupado", "arrendamento"}),
    (AMOSTRAS + "Na gleba há contrato de arrendamento rural em vigor.", {"arrendamento"}),
    (POSSEIROS.replace(".\n", " e fica perto de sítio em oferta por R$ 400.000,00."), {"ocupado"}),
    ("A Fazenda Outono possui contrato de arrendamento rural em vigor. Nas redondezas há gleba à venda por R$ 400.000,00.", {"arrendamento"}),
])
@pytest.mark.parametrize("paginado", [True, False])
def test_amostra_nao_leva_a_frase_do_imovel_avaliado(pagina, sinais, paginado):
    doc = _laudo(pagina) if paginado else ler_texto("\n".join([AVALIANDO, pagina, VALOR_FINAL]))
    ex = extrair(doc, "laudo")
    assert ex.certeza_sinais == dict.fromkeys(sinais, "alta") and ex.fatos["avaliacao"] == 420000.0
    assert ex.fatos.get("ocupacao") == ("ocupado" if "ocupado" in sinais else None)


@pytest.mark.parametrize("amostra", [
    "Dado nº {n}: Fazenda com {n}0 ha, possui contrato de arrendamento rural em vigor. Preço pedido: R$ {n}00.000,00\n",
    "{n}) Fazenda de {n}0 ha, ocupada por arrendatário, à venda por R$ {n}00.000,00. Fonte: imobiliária.\n",
    "{n}. Sítio com {n}0 ha. Ocupado por arrendatário.\nPreço pedido: R$ {n}00.000,00. Contato: imobiliária da região.\n",
    "Sítio de {n}0 ha, em terreno plano. Possui contrato de arrendamento rural em vigor. Anunciado por R$ {n}00.000,00.\n",
    "Oferta nº {n}\nFazenda de {n}0 ha, com contrato de arrendamento rural em vigor.\nPreço: R$ {n}00.000,00\n",
    "{n}) Fazenda de {n}0 ha, à venda por R$ {n}00.000,00. Possui contrato de arrendamento rural em vigor.\n",
    "AMOSTRA {n}\nFazenda de {n}0 ha.\nO imóvel está ocupado por arrendatário.\nOferta: R$ {n}00.000,00\n",
    "Elemento comparativo {n}\nFazenda de {n}0 ha, com contrato de arrendamento rural em vigor.\nPreço: R$ {n}00.000,00\n",
])
def test_amostra_com_outro_rotulo_nao_e_o_imovel_avaliado(amostra):
    ex = extrair(_laudo("PESQUISA DE MERCADO\n" + "".join(amostra.format(n=n) for n in (1, 2, 3))), "laudo")
    assert ex.fatos["avaliacao"] == 420000.0 and ex.fatos["area_ha"] == 4.84
    assert "ocupacao" not in ex.fatos and not ex.sinais


@pytest.mark.parametrize("fim", [
    "Diante do exposto, pelo método comparativo, atribui-se ao imóvel o valor de mercado de R$ 420.000,00.\n" + POSSEIROS,
    "VALOR DO BEM\nPelo método comparativo direto, R$ 420.000,00.\n" + POSSEIROS,
    "Comparadas as amostras, chega-se a R$ 420.000,00.\n" + POSSEIROS,
    "Adota-se, portanto, R$ 420.000,00.\nHá posseiros na gleba.",
])
def test_pagina_depois_da_ultima_ficha_so_sai_se_for_de_ficha(fim):
    paginas = ["METODOLOGIA\nMétodo usual."]
    for n in (1, 2, 3):
        paginas.append(f"AMOSTRA 0{n}\nOFERTA: R$ {n}00.000,00\nFazenda com pastagem.")
        if n < 3:
            paginas.append(f"Fotos da amostra 0{n}.")
    doc = _laudo(*paginas, fim=fim)
    assert sem_fichas_de_pesquisa(doc)[1] == [3, 4, 5, 6, 7]
    assert extrair(doc, "laudo").certeza_sinais == {"ocupado": "alta"}


@pytest.mark.parametrize("entre, sinal", [
    ("RESULTADO\nHá posseiros na gleba da matrícula nº 22.222.", "ocupado"),            # cita o avaliado
    ("CONCLUSÃO\nA gleba possui contrato de arrendamento rural em vigor.", "arrendamento"),     # título de conclusão
    ("O imóvel possui contrato de arrendamento rural em vigor.", "arrendamento"),                # nem título, nem ficha
])
def test_pagina_do_avaliado_no_meio_das_fichas_fica(entre, sinal):
    ficha = "AMOSTRA 0{0}\nOFERTA: R$ {0}00.000,00\nFazenda ocupada por arrendatário."
    doc = _laudo("METODOLOGIA\nMétodo usual.", ficha.format(1), entre, ficha.format(2), "Fotos da amostra 02.", fim="ANEXO I\nCroqui.")
    novo, saem = sem_fichas_de_pesquisa(doc)
    assert saem == [3, 5, 6] and novo.paginas[3] == doc.paginas[3]
    assert extrair(doc, "laudo").certeza_sinais.get(sinal) == "alta"


def test_ultima_amostra_mais_longa_e_conclusao_na_mesma_pagina():
    longa = AMOSTRAS + "com contrato de arrendamento rural em vigor.\n" + POSSEIROS
    assert extrair(_laudo(longa), "laudo").certeza_sinais == {"ocupado": "alta"}
    ficha = "AMOSTRA 0{0}\nFazenda com pastagem.\nOFERTA: R$ {0}00.000,00"
    doc = _laudo("METODOLOGIA\nMétodo usual.", ficha.format(1), ficha.format(2) + "\nConclui-se que há posseiros na gleba.", fim="ANEXO I\nCroqui.")
    novo, saem = sem_fichas_de_pesquisa(doc)
    assert saem == [3, 4] and novo.paginas[2] == "" and "posseiros" in novo.paginas[3] and "200.000" not in novo.paginas[3]


def _nos_dois_lugares(lotes, frase, alvo):
    """A frase solta vale o mesmo antes dos lotes e depois do último."""
    for t in (CABECA + "1ª Vara Cível de Atibaia.\n" + frase + "\n" + lotes, CABECA + lotes + frase + "\n"):
        yield _ler(t, alvo)


@pytest.mark.parametrize("frase, ocupados, duvida", [
    ("O lote 2 está desocupado e os demais lotes estão ocupados por posseiros.", "13", ""),
    ("O lote 2 está desocupado. Os demais estão ocupados por posseiros.", "13", ""),
    ("O lote 2 está desocupado; todos os outros lotes estão ocupados por posseiros.", "13", ""),
    ("À exceção do lote 3, os imóveis estão ocupados por posseiros.", "12", "3"),
    ("Os imóveis, exceto o lote 3, estão ocupados por posseiros.", "12", "3"),
    ("Todos os lotes, exceto o lote 1, estão ocupados por posseiros.", "23", "1"),
    ("Todos os lotes estão desocupados, salvo o lote 1, que está ocupado por posseiros.", "", "1"),
    ("Conforme certidão do oficial de justiça, o lote 1 está ocupado por posseiros e o lote 2 está desocupado.", "1", ""),
    ("O lote 1 está ocupado por posseiros e o lote 2, desocupado.", "1", ""),
    ("Os lotes 1 e 3 estão ocupados por posseiros, estando o lote 2 desocupado.", "13", ""),
    ("O imóvel da matrícula nº 11.111 está ocupado por posseiros, ao passo que o da matrícula nº 22.222 está desocupado.", "1", ""),
    ("O lote 1, assim como o lote 2, está ocupado por posseiros.", "12", ""),
    ("Tanto o lote 1 quanto o lote 2 estão ocupados por posseiros.", "12", ""),
    ("Conforme certidão do oficial de justiça, o lote 1 está ocupado por posseiros.", "1", ""),
    ("Há posseiros no lote 1.", "1", ""),
    ("O lote 1 está ocupado por posseiros, e o lote 2 também.", "", "12"),                     # não dá para dividir
    ("O lote 1 está ocupado por posseiros, e o lote 2 está na mesma situação.", "", "12"),
    ("Os lotes 1 e 2 estão ocupados, e o acesso ao lote 3 é livre de porteira.", "12", "3"),
])
def test_frase_que_da_a_situacao_de_cada_lote(frase, ocupados, duvida):
    for numero, alvo in (("1", SO_11), ("2", SO_22), ("3", SO_33)):
        for ex in _nos_dois_lugares(TRES_LOTES, frase, alvo):
            esperada = "alta" if numero in ocupados else "baixa" if numero in duvida else None
            assert ex.trecho == f"Lote {numero}" and ex.certeza_sinais.get("ocupado") == esperada, (numero, ex.certeza_sinais)
            assert (ex.fatos.get("ocupacao") == "ocupado") == (numero in ocupados)


def test_onus_de_cada_lote_na_mesma_frase():
    frase = "Ônus: no lote 1 consta indisponibilidade de bens, e no lote 2 nada consta."
    for ex in _nos_dois_lugares(LOTE_1 + LOTE_2, frase, SO_22):
        assert "onus" not in ex.fatos and not ex.sinais
    for ex in _nos_dois_lugares(LOTE_1 + LOTE_2, frase, SO_11):
        assert ex.fatos["onus"] == ["Indisponibilidade"] and ex.certeza_sinais == {"indisponibilidade": "alta"}


def test_frase_sobre_os_demais_e_sobre_todos_com_ressalva_de_um():
    arrendados = "possuem contrato de arrendamento rural em vigor."
    for frase, quem in ((f"O lote 2 está livre. Os demais {arrendados}", "13"), (f"Os demais lotes {arrendados}", "123"),
                        ("Todos os lotes possuem nascente, e o lote 2 possui contrato de arrendamento rural em vigor.", "2")):
        for numero, alvo in (("1", SO_11), ("2", SO_22), ("3", SO_33)):
            for ex in _nos_dois_lugares(TRES_LOTES, frase, alvo):
                assert ex.certeza_sinais == ({"arrendamento": "alta"} if numero in quem else {}), (frase, numero)
    # lote com mais de um imóvel: "todos os imóveis" pode ser só os dele
    duplo = "Lote 2 - Imóveis das matrículas nº 22.222 e 22.223, com área de 4,84 ha.\n" + f"Todos os imóveis {arrendados}\n"
    assert not _ler(CABECA + LOTE_1 + duplo + LOTE_3, SO_11).sinais
    assert _ler(CABECA + LOTE_1 + duplo, SO_11).certeza_sinais == {"arrendamento": "baixa"}


def test_clausula_que_cita_outro_lote_nao_perde_o_dado_do_leilao():
    t = CABECA + "A comissão do leiloeiro é de 5%, inclusive para o lote 2.\n" + LOTE_1 + LOTE_2
    assert _ler(t, SO_11).fatos["comissao_pct"] == 5.0


def test_referencia_a_outro_lote_nao_leva_o_risco_do_proprio():
    for frase in ("O lote 1 possui contrato de arrendamento rural em vigor e dá acesso ao lote 2.",
                  "O lote 1 fica ao lado do lote 2 e possui contrato de arrendamento rural em vigor."):
        for ex in _nos_dois_lugares(LOTE_1 + LOTE_2, frase, SO_11):
            assert ex.certeza_sinais == {"arrendamento": "alta"}, frase
    t = CABECA + LOTE_1 + "Gleba com acesso pelo lote 2, possui contrato de arrendamento rural em vigor.\n" + LOTE_2
    assert _ler(t, SO_11).certeza_sinais == {"arrendamento": "alta"} and not _ler(t, SO_22).sinais


@pytest.mark.parametrize("divisas", [
    "CONFRONTANTES:\nNorte: matrícula nº 11.111 (12,10 ha)\nSul: matrícula nº 11.111 (12,10 ha)\nLeste: matrícula nº 11.111 (12,10 ha)\n",
    "ao norte com a matrícula nº 11.111, com 12,10 ha;\nao sul com a matrícula nº 11.111;\na leste com a matrícula nº 11.111.\n",
    "Do lado direito, o imóvel da matrícula nº 11.111, com 12,10 ha. Do lado esquerdo, a matrícula nº 11.111. Nos fundos, a matrícula nº 11.111.\n",
    "Norte: Beltrano Inventado (matrícula nº 11.111, 12,10 ha).\nSul: Beltrano Inventado (matrícula nº 11.111).\nOeste: matrícula nº 11.111.\n",
    "Pelos fundos, com a matrícula nº 11.111, de 12,10 ha. Na lateral direita, com a matrícula nº 11.111. A leste, com a matrícula nº 11.111.\n",
])
@pytest.mark.parametrize("tipo", ["edital", "laudo"])
def test_confrontante_com_a_area_dele_nao_apaga_o_imovel(divisas, tipo):
    t = ((CABECA if tipo == "edital" else "LAUDO DE AVALIAÇÃO\n")
         + "Imóvel rural com área de 4,84 ha, objeto da matrícula nº 22.222, com a seguinte descrição:\n" + divisas
         + POSSEIROS + "Ônus: AV.5 - INDISPONIBILIDADE de bens.\n" + VALOR_2)
    com, sem = _ler(t, SO_22, tipo), _ler(t, None, tipo)
    assert (com.fatos, com.certeza_sinais, com.incerto, com.trecho) == (sem.fatos, sem.certeza_sinais, False, "")
    assert com.fatos["ocupacao"] == "ocupado" and com.fatos["avaliacao"] == 420000.0 and com.fatos["onus"] == ["Indisponibilidade (Av.5)"]


def test_matricula_so_com_area_nao_cobre_a_volta_ao_imovel():
    # sem palavra de divisa não se sabe se o documento trata dela: o que volta a falar do imóvel fica a confirmar
    t = ("LAUDO DE AVALIAÇÃO\nGleba com área de 4,84 ha, objeto da matrícula nº 22.222.\nA área da matrícula nº 11.111 é de 12,10 ha.\n"
         "A matrícula nº 11.111 está cercada.\nO acesso passa pela matrícula nº 11.111.\n" + POSSEIROS)
    assert _ler(t, SO_22, "laudo").certeza_sinais == {"ocupado": "baixa"}
    # e sem área nem valor próprio, não há segundo imóvel
    t = t.replace("é de 12,10 ha", "é maior")
    assert recortar(ler_texto(t), SO_22).modo == "" and _ler(t, SO_22, "laudo").certeza_sinais == {"ocupado": "alta"}


@pytest.mark.parametrize("campo, sinal", [
    ("DOS ÔNUS: Consta indisponibilidade de bens averbada na matrícula do imóvel.\n", "indisponibilidade"),
    ("DOS ÔNUS: penhora nos autos da execução fiscal e hipoteca ao Banco Inventado.\n", "penhoras_multiplas"),
    ("DOS ÔNUS: R.7 - HIPOTECA em favor de Outro Banco S.A.\n", "penhoras_multiplas"),
    ("VISITAÇÃO: não há.\nO imóvel está ocupado por posseiros.\n", "ocupado"),
    ("CONDIÇÕES DE PAGAMENTO: à vista.\nO imóvel está ocupado por posseiros.\n", "ocupado"),
    ("DA VISITAÇÃO: mediante agendamento. O imóvel está ocupado por posseiros, e a desocupação será por conta do arrematante.\n", "ocupado"),
    ("DAS CONDIÇÕES GERAIS:\nConsta contrato de arrendamento rural em vigor.\n", "arrendamento"),
])
def test_risco_sob_titulo_geral_depois_do_lote_do_vizinho_fica_a_confirmar(campo, sinal):
    t = CABECA + LOTE_1 + "ÔNUS: nada consta.\n" + LOTE_2 + campo + COMISSAO
    ex = _ler(t, SO_11)
    assert ex.trecho == "Lote 1" and not {"ocupacao", "onus"} & set(ex.fatos) and ex.fatos["comissao_pct"] == 5.0
    assert ex.certeza_sinais == {sinal: "baixa"}
    assert _ler(t, SO_22).certeza_sinais == {sinal: "alta"}


def test_clausula_de_praxe_depois_do_ultimo_lote_continua_geral():
    t = (CABECA + LOTE_1 + VALOR_1 + LOTE_2 + VALOR_2
         + "DOS DÉBITOS: Os débitos de ITR sub-rogam-se no preço da arrematação.\n"
         "DO PAGAMENTO: O interessado poderá apresentar proposta de pagamento parcelado, com entrada de 25% e saldo em até 30 meses, garantido por hipoteca judicial sobre o bem.\n"
         "DA DESOCUPAÇÃO: Caso o imóvel esteja ocupado por terceiros, a desocupação correrá por conta do arrematante.\n"
         "DOS ÔNUS: Eventuais penhoras serão baixadas por ordem do Juízo.\n" + COMISSAO)
    ex = _ler(t, SO_11)
    assert {"debitos", "parcelamento", "comissao_pct"} <= set(ex.fatos) and "onus" not in ex.fatos
    assert recortar(ler_texto(t), SO_11).duvidoso is None


@pytest.mark.parametrize("texto", [
    "O primeiro imóvel, da matrícula nº 22.222, tem 4,84 ha. O segundo imóvel está ocupado por posseiros.\n"
    "Ele é objeto da matrícula nº 11.111, com 12,10 ha.\n",
    "O primeiro imóvel, da matrícula nº 22.222,\ntem 4,84 ha. O segundo imóvel está ocupado por posseiros, e é\nobjeto de outro registro. "
    "Trata-se da matrícula nº 11.111, com 12,10 ha.\n",
    "Matrícula nº 11.111: área de 12,10 ha.\nTerreno plano.\nO segundo imóvel está ocupado por posseiros.\nMatrícula nº 22.222: área de 4,84 ha.\n",
    "MATRÍCULA Nº 11.111\nÁrea de 12,10 ha.\n\nO segundo imóvel está ocupado por posseiros.\nMATRÍCULA Nº 22.222\nÁrea de 4,84 ha.\n",
    "Matrícula nº 11.111: área de 12,10 ha.\nO segundo imóvel está ocupado por posseiros.\n\nMatrícula nº 22.222: área de 4,84 ha.\n",
])
def test_frase_entre_as_matriculas_nao_tem_dono_certo(texto):
    for alvo, area, valor in ((SO_22, 4.84, 420000.0), (SO_11, 12.1, 900000.0)):
        ex = _ler("LAUDO DE AVALIAÇÃO\n" + texto + VALORES_DO_LAUDO, alvo, "laudo")
        assert ex.fatos["area_ha"] == area and ex.fatos["avaliacao"] == valor
        assert "ocupacao" not in ex.fatos and ex.certeza_sinais == {"ocupado": "baixa"}


@pytest.mark.parametrize("texto", [
    "Matrícula nº 11.111: área de 12,10 ha.\nO imóvel está ocupado por posseiros.\n\nMatrícula nº 22.222: área de 4,84 ha.\n",   # mesmo parágrafo
    "Matrícula nº 11.111: área de 12,10 ha.\nBenfeitorias: casa, em imóvel ocupado por posseiros.\nMatrícula nº 22.222: área de 4,84 ha.\n",
])
def test_descricao_do_vizinho_fechada_antes_da_do_anuncio_e_so_dele(texto):
    assert not _ler("LAUDO DE AVALIAÇÃO\n" + texto + VALORES_DO_LAUDO, SO_22, "laudo").sinais


def test_dois_imoveis_no_mesmo_paragrafo_cada_frase_com_o_seu():
    t = ("LAUDO DE AVALIAÇÃO\nO imóvel da matrícula nº 22.222 tem 4,84 ha e possui nascente. O imóvel da matrícula nº 11.111 tem 12,10 ha e\n"
         "possui contrato de arrendamento rural em vigor. Foram vistoriados em 10/05/2026.\n" + VALORES_DO_LAUDO)
    assert not _ler(t, SO_22, "laudo").sinais
    assert _ler(t, SO_11, "laudo").certeza_sinais == {"arrendamento": "alta"}


@pytest.mark.parametrize("texto", [
    "a) Sítio Primavera, matrícula nº 11.111, com 12,10 ha, ocupado por posseiros. Valor: R$ 900.000,00.\nÔnus: AV.8 - INDISPONIBILIDADE de bens.\n"
    "b) Sítio Outono, matrícula nº 22.222, com 4,84 ha. Valor: R$ 420.000,00.\n",
    "- Sítio Primavera (matrícula nº 11.111), 12,10 ha, ocupado por posseiros, por R$ 900.000,00.\n- Sítio Outono (matrícula nº 22.222), 4,84 ha, por R$ 420.000,00.\n",
    "b) Sítio Outono, matrícula nº 22.222, com 4,84 ha. Valor: R$ 420.000,00.\na) Sítio Primavera, matrícula nº 11.111, com 12,10 ha, ocupado por posseiros.\n"
    "Valor: R$ 900.000,00.\n",
    # sem preço nenhum: as duas matrículas são apresentadas do mesmo modo, com áreas diferentes
    "a) Sítio Primavera, matrícula nº 11.111, com 12,10 ha, ocupado por posseiros.\nb) Sítio Outono, matrícula nº 22.222, com 4,84 ha.\n",
])
def test_rede_de_seguranca_com_outras_formas_de_preco(texto):
    ex = _ler(CABECA + texto, A_22)
    assert ex.incerto and not {"matricula", "area_ha", "avaliacao", "ocupacao", "onus"} & set(ex.fatos)
    assert "ocupado" in ex.sinais and set(ex.certeza_sinais.values()) == {"baixa"}


@pytest.mark.parametrize("outra", [
    "A reserva legal está compensada no imóvel da matrícula nº 11.111, com 12,10 ha.",
    "O executado também possui a matrícula nº 11.111, com 12,10 ha.",
    "O acesso se faz pelo imóvel da matrícula nº 11.111, com 12,10 ha.",
    "Há servidão de passagem sobre o imóvel da matrícula nº 11.111, de 12,10 ha, instituída por R$ 50.000,00.",
])
def test_matricula_citada_de_passagem_nao_faz_varios_lotes(outra):
    t = (CABECA + "Imóvel da matrícula nº 22.222, com 4,84 ha, avaliado em R$ 420.000,00.\n" + outra + "\n" + POSSEIROS
         + "Ônus: AV.5 - INDISPONIBILIDADE de bens.\nLance mínimo em segunda praça: R$ 252.000,00.\n")
    com, sem = _ler(t, A_22), _ler(t, None)
    assert (com.fatos, com.certeza_sinais, com.incerto) == (sem.fatos, sem.certeza_sinais, False)
    assert com.fatos["avaliacao"] == 420000.0 and com.certeza_sinais["ocupado"] == "alta"


@pytest.mark.parametrize("partes", [
    "formado por:\nLote 10 Gleba Pinhal, com 2,00 ha\nLote 11 Gleba Pinhal, com 2,84 ha\n", "dividido em:\nLote I: 2,00 ha\nLote II: 2,84 ha\n",
    "que se compõe de dois lotes, e compreende:\nLOTE 1 (UM): 2,00 ha\nLOTE 2 (DOIS): 2,84 ha\n",
])
@pytest.mark.parametrize("valores", [(420000.0,), ()])
def test_imovel_formado_por_lotes_e_um_so(partes, valores):
    t = (CABECA + "Imóvel rural da matrícula nº 22.222, com 4,84 ha, " + partes + POSSEIROS + "Ônus: AV.5 - INDISPONIBILIDADE de bens.\n" + VALOR_2)
    ex = _ler(t, Alvo(matriculas=frozenset({"22222"}), area_ha=4.84, valores=valores))
    assert (ex.trecho, ex.incerto, ex.fatos["matricula"], ex.fatos["area_ha"]) == ("", False, "22222", 4.84)
    assert ex.fatos["onus"] == ["Indisponibilidade (Av.5)"] and ex.certeza_sinais == {"ocupado": "alta", "indisponibilidade": "alta"}


def test_lotes_com_uma_so_matricula_antes_deles_continuam_separados():
    t = (CABECA + "Glebas penhoradas na execução, destacadas da matrícula nº 22.222.\nLOTE I - Sítio Primavera, com 12,10 ha. Possui contrato de "
         "arrendamento rural em vigor.\nLOTE II - Sítio Outono, com 4,84 ha.\n")
    ex = _ler(t, A_22)
    assert ex.trecho == "Lote 2" and ex.fatos["area_ha"] == 4.84 and not ex.sinais


@pytest.mark.parametrize("frase", ["Depositado em imóvel ocupado por terceiros.", "Depositado na Rua Inventada, 10, imóvel ocupado por terceiros.",
                                   "Trator que está no imóvel ocupado por terceiros.", "O bem está guardado no imóvel, que está ocupado por terceiros."])
def test_imovel_onde_o_trator_esta_depositado(frase):
    t = (CABECA + "Bem 1 - Imóvel rural da matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n"
         "Bem 2 - Trator marca Fictícia, avaliado em R$ 80.000,00.\n")
    ex = _ler(t + frase + "\n", SO_22)
    assert ex.trecho == "Bem 1" and "ocupacao" not in ex.fatos and ex.certeza_sinais.get("ocupado") in (None, "baixa")
    ex = _ler(t + frase + "\n" + POSSEIROS, SO_22)  # a frase do próprio imóvel continua valendo
    assert ex.fatos["ocupacao"] == "ocupado" and ex.certeza_sinais["ocupado"] == "alta"


def test_tempo_proporcional_ao_tamanho():
    import time

    def medir(texto, ler):
        doc = ler_texto(texto)
        inicio = time.process_time()
        ler(doc)
        return time.process_time() - inicio

    for texto, ler in ((lambda n: "LAUDO\n" + "AMOSTRA 1\nOferta: R$ 100,00\nfazenda\n" * n, sem_fichas_de_pesquisa),
                       (lambda n: LOTE_2 + LOTE_1 + "Ônus: nada\nVALOR: x\nPAGAMENTO: y\n" * n, lambda doc: recortar(doc, SO_22))):
        pequeno, grande = medir(texto(1000), ler), medir(texto(8000), ler)
        assert grande < 30 * pequeno + 0.5  # quadrático daria perto de 64 vezes


def test_campo_dos_lotes_nao_abre_as_clausulas_gerais():
    t = (CABECA + LOTE_1 + "CONDIÇÕES: venda no estado.\nPasto formado.\n" + LOTE_2 + "CONDIÇÕES: venda no estado.\nPomar de laranja.\n" + COMISSAO)
    geral = _texto(recortar(ler_texto(t), SO_11).geral)
    assert "Pomar" not in geral and geral.count("CONDIÇÕES") == 1 and "DA COMISSÃO" in geral
    lote = "VISITAÇÃO: com o caseiro.\nImóvel {} e certificado pelo INCRA.\n"
    t = (CABECA + LOTE_1 + lote.format("cercado, não georreferenciado").replace(" e certificado pelo INCRA", "") + VALOR_1
         + LOTE_2 + lote.format("georreferenciado") + VALOR_2 + COMISSAO)
    geral = _texto(recortar(ler_texto(t), SO_11).geral)
    assert "INCRA" not in geral and "420.000,00" not in geral and "DA COMISSÃO" in geral
    # título que só o último lote tem, com o ato registrado: é dele, e não encerra a descrição
    t = CABECA + LOTE_1 + LOTE_2 + "DOS ÔNUS: R.7 - HIPOTECA em favor de Outro Banco S.A.\nO imóvel está cercado.\n"
    proprio = _texto(recortar(ler_texto(t), SO_22).proprio)
    assert "HIPOTECA" in proprio and "cercado" in proprio


def test_dado_igual_nos_lotes_de_cada_pagina_e_do_lote():
    paginas = [CABECA + "A comissão do leiloeiro é de 5% sobre o valor da arrematação."]
    paginas += [f"Lote {i} - Imóvel da matrícula nº {m}, com área de {i}0,00 ha.\nAcesso {i} por estrada.\nAvaliação: R$ 420.000,00."
                for i, m in enumerate(("11.111", "22.222", "33.333", "44.444"), 1)]
    ex = _ler("\f".join(paginas), SO_22)
    assert ex.trecho == "Lote 2" and ex.fatos["avaliacao"] == 420000.0


# --------------------------------------------------------------------------- #
# Outras redações dos mesmos problemas
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("frase, quem, duvida", [
    ("Com exceção do lote 2, todos {}", "13", "2"), ("Todos {}, menos o lote 2.", "13", "2"),
    ("Os imóveis {}, exceto o de nº 2.", "13", "2"), ("Somente o lote 2 possui {0[1]}", "2", ""),
    ("O primeiro lote possui {0[1]}", "1", ""), ("O 1º e o 3º lotes {}", "13", ""), ("O primeiro e o segundo lotes {}", "12", ""),
])
def test_ressalva_sem_repetir_o_nome_e_lote_pelo_ordinal(frase, quem, duvida):
    risco = "contrato de arrendamento rural em vigor."
    frase = frase.format(["", risco]) if "{0[1]}" in frase else frase.replace("{}", "possuem " + risco.rstrip(".")).rstrip(".") + "."
    for numero, alvo in (("1", SO_11), ("2", SO_22), ("3", SO_33)):
        for ex in _nos_dois_lugares(TRES_LOTES, frase, alvo):
            esperada = {"arrendamento": "alta"} if numero in quem else {"arrendamento": "baixa"} if numero in duvida else {}
            assert ex.certeza_sinais == esperada, (frase, numero)


def test_frase_que_cita_outro_lote_no_meio_nao_afirma_nada_do_anuncio():
    frase = "Consta contrato de arrendamento rural em vigor no lote 1, firmado em 2020."
    assert not _ler(CABECA + frase + "\n" + LOTE_1 + LOTE_2, SO_22).sinais
    assert _ler(CABECA + LOTE_1 + LOTE_2 + frase + "\n", SO_22).certeza_sinais == {"arrendamento": "baixa"}


def test_quadro_de_valores_depois_do_ultimo_item_nao_troca_a_avaliacao():
    t = ("LAUDO DE AVALIAÇÃO\nImóvel 1\nGleba da matrícula nº 11.111, com área de 12,10 ha.\nImóvel 2\nGleba da matrícula nº 22.222, com área de 4,84 ha.\n"
         + VALORES_DO_LAUDO)
    for alvo, valor in ((SO_11, 900000.0), (SO_22, 420000.0)):
        ex = _ler(t, alvo, "laudo")
        assert ex.trecho.startswith("Imóvel") and ex.fatos["avaliacao"] == valor


@pytest.mark.parametrize("pagina", [
    "Foram pesquisadas ofertas:\n- Fazenda de 10 ha, à venda por R$ 100.000,00\n- Sítio de 20 ha, à venda por R$ 200.000,00\n" + POSSEIROS,
    "O imóvel encontra-se ocupado por posseiros, o que reduz o valor em relação aos imóveis em oferta por R$ 400.000,00.",
    "O imóvel, ocupado por posseiros, já foi oferecido à venda por R$ 400.000,00 pelo executado.",
    "PESQUISA DE MERCADO\n1) Fazenda de 10 ha, arrendada, R$ 100.000,00\n2) Sítio de 20 ha, arrendado, R$ 200.000,00\n" + POSSEIROS,
])
def test_oferta_sem_ponto_final_nao_leva_a_frase_de_baixo(pagina):
    ex = extrair(_laudo(pagina), "laudo")
    assert ex.fatos["ocupacao"] == "ocupado" and ex.certeza_sinais == {"ocupado": "alta"} and ex.fatos["avaliacao"] == 420000.0


@pytest.mark.parametrize("amostra", [
    "Imóvel {n}: Fazenda de {n}0 ha, {risco}. Valor: R$ {n}00.000,00\n", "Ref. {n} - Fazenda de {n}0 ha, {risco}. Oferta de R$ {n}00.000,00\n",
    "A{n} - Fazenda de {n}0 ha, {risco}. Preço: R$ {n}00.000,00\n", "{n}ª amostra: Fazenda de {n}0 ha, {risco}. Preço: R$ {n}00.000,00\n",
    "{n}) Sítio de {n}0 ha, {risco}, vendido por R$ {n}00.000,00\n", "- Gleba de {n}0 ha, {risco}. Pedem R$ {n}00.000,00.\n",
])
@pytest.mark.parametrize("titulo", ["PESQUISA DE MERCADO", "4. Elementos comparativos:", "Dados de mercado coletados"])
def test_lista_sob_titulo_de_pesquisa_e_de_amostras(titulo, amostra):
    lista = "".join(amostra.format(n=n, risco="com contrato de arrendamento rural em vigor") for n in (1, 2, 3))
    ex = extrair(_laudo(titulo + "\n" + lista), "laudo")
    assert not ex.sinais and not ex.incerto and (ex.fatos["area_ha"], ex.fatos["avaliacao"]) == (4.84, 420000.0)


def test_lista_que_nao_e_de_pesquisa_fica_no_laudo():
    lista = "1) Gleba com casa, de R$ 100.000,00\n2) Gleba com contrato de arrendamento rural em vigor, de R$ 20.000,00 por ano\n"
    for titulo in ("DADOS DO IMÓVEL", "BENFEITORIAS", "PESQUISA DE ÔNUS"):
        doc = _laudo(titulo + "\n" + lista)
        assert sem_fichas_de_pesquisa(doc)[1] == [] and "arrendamento" in extrair(doc, "laudo").sinais


@pytest.mark.parametrize("divisas", [
    "CONFRONTAÇÕES\n1. Matrícula nº 11.111, com 12,10 ha\n2. Matrícula nº 11.111, com 12,10 ha\n3. Matrícula nº 11.111, com 12,10 ha\n",
    "N: matrícula nº 11.111 - 12,10 ha\nS: matrícula nº 11.111\nL: matrícula nº 11.111\nO: matrícula nº 33.333\n",
    "ladeado pelo Sítio do Beltrano, matrícula nº 11.111, com 12,10 ha; segue com a matrícula nº 11.111 até o rio; daí, com a matrícula nº 11.111 até o marco 1.\n",
])
def test_confrontantes_em_lista_ou_sem_palavra_de_divisa(divisas):
    t = (CABECA + "Imóvel rural com área de 4,84 ha, objeto da matrícula nº 22.222, com a seguinte descrição:\n" + divisas
         + POSSEIROS + "Ônus: AV.5 - INDISPONIBILIDADE de bens.\n" + VALOR_2)
    com, sem = _ler(t, SO_22), _ler(t, None)
    assert (com.fatos, com.certeza_sinais, com.incerto) == (sem.fatos, sem.certeza_sinais, False)
    assert com.certeza_sinais == {"ocupado": "alta", "indisponibilidade": "alta"}


@pytest.mark.parametrize("divisas", [
    "Confrontações: matrícula nº 33.333.\n", "Confrontantes: matrícula nº 33.333\n", "Confrontante: matrícula nº 33.333, com 10,00 ha\n",
    "CONFRONTANTES\n1. Matrícula nº 33.333\n2. Matrícula nº 44.444\n",
])
@pytest.mark.parametrize("titulo", ["Matrícula nº 11.111", "2. Matrícula nº 11.111"])
def test_segundo_imovel_logo_depois_das_divisas_do_primeiro(divisas, titulo):
    t = ("LAUDO DE AVALIAÇÃO\n1. Matrícula nº 22.222\nÁrea: 4,84 ha\n" + divisas + titulo + "\nÁrea: 12,10 ha\n"
         "O imóvel está ocupado por posseiros.\n" + VALORES_DO_LAUDO)
    ex = _ler(t, SO_22, "laudo")
    assert "ocupacao" not in ex.fatos and not ex.sinais
    ex = _ler(t, SO_11, "laudo")
    assert ex.fatos["ocupacao"] == "ocupado" and ex.fatos["area_ha"] == 12.1 and ex.certeza_sinais == {"ocupado": "alta"}


@pytest.mark.parametrize("titulo", ["CONFRONTANTES", "Confrontantes:"])
def test_confrontante_em_lista_que_tambem_e_imovel_do_laudo_deixa_duvida(titulo):
    t = ("LAUDO DE AVALIAÇÃO\nMatrícula nº 22.222\nÁrea: 4,84 ha\n" + titulo + "\n1. Matrícula nº 33.333\n2. Matrícula nº 11.111\n"
         "O imóvel está ocupado por posseiros.\n" + VALORES_DO_LAUDO)
    for alvo in (SO_11, SO_22):
        ex = _ler(t, alvo, "laudo")
        assert "ocupacao" not in ex.fatos and ex.certeza_sinais == {"ocupado": "baixa"}


@pytest.mark.parametrize("texto", [
    "MATRÍCULA ÁREA VALOR\n11.111 12,10 ha R$ 900.000,00\n22.222 4,84 ha R$ 420.000,00\n" + POSSEIROS,
    "Serão leiloados o Sítio Primavera (matrícula nº 11.111, 12,10 ha), ocupado por posseiros, e o Sítio Outono (matrícula nº 22.222, 4,84 ha), "
    "por R$ 900.000,00 e R$ 420.000,00.\n",
])
def test_rede_de_seguranca_em_tabela_e_em_frase_corrida(texto):
    ex = _ler(CABECA + texto, A_22)
    assert ex.incerto and not {"matricula", "area_ha", "avaliacao", "ocupacao", "onus"} & set(ex.fatos)
    assert ex.certeza_sinais == {"ocupado": "baixa"}


def test_matriculas_unificadas_no_imovel_nao_sao_outros_imoveis():
    t = (CABECA + "Imóvel da matrícula nº 22.222, com 4,84 ha, resultante da unificação das matrículas nº 11.111, com 2,00 ha, e 33.333, com 2,84 ha.\n"
         "Avaliação: R$ 420.000,00.\nLance mínimo: R$ 210.000,00.\n" + POSSEIROS)
    ex = _ler(t, A_22)
    assert not ex.incerto and ex.fatos["matricula"] == "22222" and ex.certeza_sinais == {"ocupado": "alta"}


@pytest.mark.parametrize("valores", [(420000.0,), ()])
def test_lotes_que_somam_a_area_do_imovel_sao_partes_dele(valores):
    alvo = Alvo(matriculas=frozenset({"22222"}), area_ha=4.84, valores=valores)
    for abre in ("Imóvel rural da matrícula nº 22.222, com 4,84 ha, a saber:\n",
                 "Imóvel rural da matrícula nº 22.222, com 4,84 ha, resultante da reunião dos lotes:\n"):
        t = CABECA + abre + "LOTE 10 Gleba Pinhal, com 2,00 ha\nLOTE 11 Gleba Pinhal, com 2,84 ha\n" + POSSEIROS + VALOR_2
        ex = _ler(t, alvo)
        assert (ex.trecho, ex.fatos.get("matricula"), ex.fatos.get("area_ha")) == ("", "22222", 4.84), abre
        assert ex.certeza_sinais == {"ocupado": "alta"}
    # a soma não fecha: são lotes à venda
    t = t.replace("resultante da reunião dos lotes:", "a saber:").replace("2,00 ha", "12,10 ha")
    assert recortar(ler_texto(t), alvo).varios


def test_local_do_trator_e_onus_do_imovel_depois_dele():
    t = (CABECA + "Bem 1 - Imóvel rural da matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n"
         "Bem 2 - Trator marca Fictícia, avaliado em R$ 80.000,00.\n")
    assert _ler(t + "Localização: imóvel ocupado por terceiros.\n", SO_22).certeza_sinais == {"ocupado": "baixa"}
    assert _ler(t + "Sobre o imóvel recai indisponibilidade de bens.\n", SO_22).certeza_sinais == {"indisponibilidade": "alta"}


def test_matricula_do_item_dita_depois_das_divisas_continua_sendo_dele():
    t = (CABECA + "Lote 1 - Confrontantes: estrada municipal. Imóvel avaliado (matrícula nº 11.111), com 12,10 ha.\n"
         "Lote 2 - Confrontantes: córrego. Imóvel avaliado (matrícula nº 22.222), com 4,84 ha.\n")
    assert recortar(ler_texto(t), SO_11).escolhido == "Lote 1" and recortar(ler_texto(t), SO_22).escolhido == "Lote 2"


def test_frase_que_segue_a_oferta_na_mesma_linha_e_dela():
    pagina = "Nas redondezas há gleba à venda por R$ 400.000,00. Possui contrato de arrendamento rural em vigor."
    assert not extrair(_laudo(pagina), "laudo").sinais
