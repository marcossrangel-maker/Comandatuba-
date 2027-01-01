"""Separação do imóvel do anúncio vista pelo motor inteiro: o risco do vizinho não entra, o do imóvel não some."""
import pytest

from test_dd_motor import conferir_contrato, documento, imovel, por_id, rodar, semaforo

CABECA = ("EDITAL DE LEILÃO JUDICIAL\n1ª Vara Cível da Comarca de Atibaia. Cumprimento de sentença.\n"
          "A venda será feita pelo maior lance, no estado em que o bem se encontra, na forma da lei processual civil.\n")
LOTE_1 = "Lote 1 - Imóvel rural da matrícula nº 11.111, com área de 12,10 ha, denominado Sítio Primavera, em Atibaia.\n"
LOTE_2 = "Lote 2 - Imóvel rural da matrícula nº 22.222, com área de 4,84 ha, denominado Sítio Outono, em Atibaia.\n"
ONUS = "R.7 - HIPOTECA em favor de Outro Banco S.A.; AV.8 - INDISPONIBILIDADE de bens."
COMISSAO = "DA COMISSÃO: A comissão do leiloeiro é de 5% sobre o valor da arrematação.\n"
RISCOS = {"ocupado", "indisponibilidade", "penhoras_multiplas", "arrendamento"}


def sitio_outono(**extra):
    return imovel(**{**dict(matricula="22.222", area_ha=4.84, avaliacao=420000.0, lance_min=None, pracas=[],
                            descricao="Sítio Outono, gleba de terras com 4,84 ha em Atibaia."), **extra})


def sitio_primavera():
    return sitio_outono(matricula="11.111", area_ha=12.1, avaliacao=900000.0, descricao="Sítio Primavera, com 12,10 ha em Atibaia.")


def texto_da_pagina(k):
    """Texto que muda de página para página, como num documento de verdade (o repetido parece cabeçalho)."""
    lugares = ["do córrego", "da estrada municipal", "da mata ciliar", "do açude", "do curral", "da sede", "do pomar", "da divisa norte"]
    return "".join(f"{abre} {lugares[(k + j) % 8]}, na folha de número {k} do processo, {fecha}\n" for j, (abre, fecha) in enumerate([
        ("O terreno próximo", "tem relevo ondulado e solo argiloso."), ("Junto", "há cercas em bom estado de conservação."),
        ("O trecho perto", "foi percorrido a pé e fotografado.")]))


def analisar(im, *docs):
    r = rodar(im, docs=[documento(tipo, texto) for tipo, texto in docs], consulta=None)
    conferir_contrato(r)
    return r


@pytest.mark.parametrize("campo", ["", "VISITAÇÃO: mediante agendamento.\n"])
def test_onus_do_ultimo_lote_nao_vira_risco_do_primeiro(campo):
    edital = (CABECA + LOTE_1 + "DOS ÔNUS: nada consta.\nAVALIAÇÃO: R$ 900.000,00.\nOCUPAÇÃO: imóvel desocupado.\n"
              + LOTE_2 + campo + f"DOS ÔNUS: {ONUS}\nAVALIAÇÃO: R$ 420.000,00.\nOCUPAÇÃO: o imóvel encontra-se ocupado por posseiros.\n"
              + COMISSAO)
    r = analisar(sitio_primavera(), ("edital", edital))
    assert not RISCOS & set(por_id(r)) and "onus" not in r["fatos"] and r["fatos"]["ocupacao"] == "desocupado"
    r = analisar(sitio_outono(), ("edital", edital))
    assert {"ocupado", "indisponibilidade", "penhoras_multiplas"} <= set(por_id(r))
    assert r["fatos"]["avaliacao"] == 420000.0 and semaforo(r) == "amarelo"
    assert not any(a["titulo"].startswith("A confirmar:") for a in r["achados"] if a["id"] in RISCOS)


def test_um_lote_por_pagina_com_frases_iguais():
    paginas = [CABECA + "A comissão do leiloeiro é de 5% sobre o valor da arrematação.\n" + texto_da_pagina(0)]
    for i, (m, area) in enumerate((("11.111", "2,42"), ("22.222", "4,84"), ("33.333", "7,26"), ("44.444", "9,68")), 1):
        risco = ("Ônus: nada consta.\n" if i == 2 else
                 "O imóvel encontra-se ocupado por posseiros.\nÔnus: consta indisponibilidade de bens do executado.\n")
        paginas.append(f"Lote {i} - Imóvel da matrícula nº {m}, com área de {area} ha.\n" + texto_da_pagina(i)
                       + f"Avaliação: R$ {i * 210}.000,00.\n" + risco + "Visitação: mediante agendamento.")
    r = analisar(sitio_outono(), ("edital", "\f".join(paginas)))
    assert r["documentos"][0]["lido"] and "foi lido o trecho do Lote 2" in r["documentos"][0]["obs"]
    assert not RISCOS & set(por_id(r)) and not {"ocupacao", "onus"} & set(r["fatos"])
    assert r["fatos"]["comissao_pct"] == 5.0


def test_clausulas_com_o_rotulo_item_continuam_sendo_lidas():
    edital = CABECA + ("ITEM 1 - DO BEM: Imóvel rural, matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n"
                       "ITEM 2 - DA OCUPAÇÃO: O imóvel encontra-se ocupado por posseiros.\n"
                       f"ITEM 3 - DOS ÔNUS: Constam {ONUS}\n"
                       "ITEM 4 - DA COMISSÃO: A comissão do leiloeiro é de 5% sobre o valor da arrematação.\n")
    com, sem = analisar(sitio_outono(), ("edital", edital)), analisar(sitio_outono(), ("edital", edital.replace("ITEM ", "")))
    assert set(por_id(com)) == set(por_id(sem)) >= {"ocupado", "indisponibilidade"}
    assert com["fatos"] == sem["fatos"] and semaforo(com) == "amarelo" and com["documentos"][0]["obs"] == ""


def test_trator_no_mesmo_edital_nao_esconde_a_ocupacao_do_imovel():
    edital = CABECA + ("Bem 1 - Imóvel rural da matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n"
                       "Bem 2 - Trator marca Fictícia, ano 2010, avaliado em R$ 80.000,00.\n"
                       "O imóvel encontra-se ocupado por posseiros.\n")
    r = analisar(sitio_outono(), ("edital", edital))
    assert "ocupado" in por_id(r) and r["fatos"]["avaliacao"] == 420000.0


def test_memorial_descritivo_nao_apaga_o_risco_do_imovel():
    edital = CABECA + ("Imóvel rural com área de 4,84 ha, objeto da matrícula nº 22.222, com a seguinte descrição: inicia no marco 1 e segue\n"
                       + "".join(f"{n}0 metros confrontando com Beltrano Inventado, matrícula nº 11.111, até o marco {n};\n" for n in range(2, 7))
                       + f"e fecha no marco 1.\nO imóvel encontra-se ocupado por posseiros.\nÔnus: {ONUS}\nAvaliação: R$ 420.000,00.\n" + COMISSAO)
    r = analisar(sitio_outono(), ("edital", edital), ("laudo", edital.replace("EDITAL DE LEILÃO JUDICIAL", "LAUDO DE AVALIAÇÃO")))
    assert {"ocupado", "indisponibilidade"} <= set(por_id(r)) and semaforo(r) == "amarelo"
    assert not por_id(r)["ocupado"]["titulo"].startswith("A confirmar:")
    assert r["fatos"]["avaliacao"] == 420000.0 and r["fatos"]["comissao_pct"] == 5.0
    assert not any("Trata de" in d["obs"] for d in r["documentos"])


def test_laudo_com_fichas_mantem_a_conclusao():
    paginas = ["LAUDO DE AVALIAÇÃO\nImóvel avaliando: Sítio Outono, matrícula nº 22.222, com área de 4,84 ha.\n", "METODOLOGIA\n"]
    for n in (1, 2, 3):
        paginas.append(f"AMOSTRA 0{n}\nOFERTA: R$ {n}00.000,00\nFazenda com contrato de arrendamento rural em vigor.\n")
        if n < 3:
            paginas.append(f"Fotos da amostra 0{n}.\n")
    paginas.append("CONCLUSÃO\nO valor de mercado do imóvel avaliando é de R$ 420.000,00.\nO imóvel encontra-se ocupado por posseiros.\n")
    paginas = [pagina + texto_da_pagina(k) for k, pagina in enumerate(paginas, 1)]
    r = analisar(sitio_outono(), ("laudo", "\f".join(paginas)))
    assert "ocupado" in por_id(r) and "arrendamento" not in por_id(r) and r["fatos"]["avaliacao"] == 420000.0
    assert any("p. 3 a 7" in limite for limite in r["limites"])


def test_laudo_que_descreve_o_vizinho_antes_da_matricula_dele_pede_conferencia():
    laudo = ("LAUDO DE AVALIAÇÃO\nObjeto: avaliação de dois imóveis rurais em Atibaia/SP.\nSÍTIO OUTONO\n"
             "Matrícula nº 22.222, com área de 4,84 ha.\nTerreno plano, com acesso por estrada municipal.\nSÍTIO PRIMAVERA\n"
             "O imóvel encontra-se ocupado por posseiros.\nPossui contrato de arrendamento rural em vigor.\n"
             "Matrícula nº 11.111, com área de 12,10 ha.\nVALORES\nValor do imóvel da matrícula nº 11.111 = R$ 900.000,00\n"
             "Valor do imóvel da matrícula nº 22.222 = R$ 420.000,00\nCONCLUSÃO\nÁrea da matrícula nº 11.111: 12,10 ha\n"
             "Área da matrícula nº 22.222: 4,84 ha\n")
    achados = por_id(analisar(sitio_outono(), ("laudo", laudo)))
    assert achados["ocupado"]["titulo"].startswith("A confirmar:") and achados["arrendamento"]["titulo"].startswith("A confirmar:")


@pytest.mark.parametrize("um, dois", [("1º LOTE:", "2º LOTE:"), ("LOTE 01 (UM) -", "LOTE 02 (DOIS) -"), ("LOTE I -", "LOTE II -")])
def test_titulos_usuais_de_lote_separam_o_edital(um, dois):
    edital = CABECA + (f"{um} Imóvel da matrícula nº 11.111, com área de 12,10 ha, avaliado em R$ 900.000,00.\nÔnus: {ONUS}\n"
                       f"O imóvel encontra-se ocupado por posseiros.\n{dois} Imóvel da matrícula nº 22.222, com área de 4,84 ha, avaliado em "
                       "R$ 420.000,00.\n" + COMISSAO)
    r = analisar(sitio_outono(), ("edital", edital))
    assert not (RISCOS | {"divergencia_matricula", "divergencia_area", "divergencia_avaliacao"}) & set(por_id(r))
    assert r["fatos"]["matricula"] == "22222" and "foi lido o trecho do Lote 2" in r["documentos"][0]["obs"]


@pytest.mark.parametrize("im, um, dois", [
    (sitio_outono(), "a)", "b)"),                                  # títulos que o recorte não conhece
    (sitio_outono(matricula="77.777", area_ha=3.0), "Lote 1 -", "Lote 2 -"),  # o valor coincide, a matrícula não
])
def test_sem_certeza_do_lote_nada_e_afirmado_e_nao_ha_verde(im, um, dois):
    edital = CABECA + (f"{um} Imóvel da matrícula nº 11.111, com área de 12,10 ha, avaliado em R$ 900.000,00. Ocupado por posseiros.\n"
                       f"Ônus: {ONUS}\n{dois} Imóvel da matrícula nº 22.222, com área de 4,84 ha, avaliado em R$ 420.000,00.\n")
    r = analisar(im, ("edital", edital))
    assert "Traz vários lotes" in r["documentos"][0]["obs"] and semaforo(r) != "verde" and "onus" not in r["fatos"]
    riscos = [a for a in r["achados"] if a["id"] in RISCOS]
    assert riscos and all(a["titulo"].startswith("A confirmar:") for a in riscos)


def test_risco_dito_de_todos_os_lotes_vale_para_o_do_anuncio():
    base = CABECA + LOTE_1 + "Avaliação: R$ 900.000,00.\n" + LOTE_2 + "Avaliação: R$ 420.000,00.\n"
    for frase in ("Os lotes 1 e 2 estão ocupados por posseiros.\n", "OCUPAÇÃO: todos os imóveis estão ocupados por terceiros.\n"):
        r = analisar(sitio_primavera(), ("edital", base + frase))
        assert not por_id(r)["ocupado"]["titulo"].startswith("A confirmar:") and semaforo(r) == "amarelo", frase
    # dito de "o imóvel", sem dizer qual, depois do último lote: aparece, mas a confirmar
    r = analisar(sitio_primavera(), ("edital", base + "O imóvel encontra-se ocupado por posseiros.\n"))
    assert por_id(r)["ocupado"]["titulo"].startswith("A confirmar:") and "ocupacao" not in r["fatos"]
    assert semaforo(r) != "verde"


def test_risco_dos_demais_lotes_e_de_cada_lote():
    base = CABECA + LOTE_1 + "Avaliação: R$ 900.000,00.\n" + LOTE_2 + "Avaliação: R$ 420.000,00.\n"
    for frase in ("O lote 2 está desocupado e os demais lotes estão ocupados por posseiros.\n",
                  "À exceção do lote 2, os imóveis estão ocupados por posseiros.\n",
                  "Conforme certidão do oficial de justiça, o lote 1 está ocupado por posseiros e o lote 2 está desocupado.\n"):
        r = analisar(sitio_primavera(), ("edital", base + frase))
        assert not por_id(r)["ocupado"]["titulo"].startswith("A confirmar:") and r["fatos"]["ocupacao"] == "ocupado", frase
        r = analisar(sitio_outono(), ("edital", base + frase))
        assert r["fatos"].get("ocupacao") != "ocupado", frase
        assert "ocupado" not in por_id(r) or por_id(r)["ocupado"]["titulo"].startswith("A confirmar:"), frase


def test_risco_do_vizinho_sob_titulo_geral_sai_a_confirmar():
    edital = (CABECA + LOTE_1 + "ÔNUS: nada consta.\n" + LOTE_2 + "VISITAÇÃO: não há.\nO imóvel está ocupado por posseiros.\n"
              "DOS ÔNUS: Consta indisponibilidade de bens averbada na matrícula do imóvel.\n" + COMISSAO)
    r = analisar(sitio_primavera(), ("edital", edital))
    assert not {"ocupacao", "onus"} & set(r["fatos"]) and semaforo(r) != "verde"
    assert all(por_id(r)[i]["titulo"].startswith("A confirmar:") for i in ("ocupado", "indisponibilidade"))


def test_confrontante_com_area_nao_apaga_o_risco_do_imovel():
    edital = CABECA + ("Imóvel rural com área de 4,84 ha, objeto da matrícula nº 22.222, com a seguinte descrição:\n"
                       "ao norte com a matrícula nº 11.111, com 12,10 ha;\nao sul com a matrícula nº 11.111;\na leste com a matrícula nº 11.111.\n"
                       f"O imóvel encontra-se ocupado por posseiros.\nÔnus: {ONUS}\nAvaliação: R$ 420.000,00.\n" + COMISSAO)
    r = analisar(sitio_outono(), ("edital", edital))
    assert {"ocupado", "indisponibilidade"} <= set(por_id(r)) and r["fatos"]["avaliacao"] == 420000.0
    assert not por_id(r)["ocupado"]["titulo"].startswith("A confirmar:") and "Trata de" not in r["documentos"][0]["obs"]


def test_laudo_com_amostras_mantem_a_frase_do_imovel():
    amostras = "".join(f"AMOSTRA {n}\nFazenda de {n}0 ha, arrendada a terceiros.\nOferta: R$ {n}00.000,00\n" for n in (1, 2, 3))
    laudo = "\f".join([
        "LAUDO DE AVALIAÇÃO\nImóvel avaliando: Sítio Outono, matrícula nº 22.222, com área de 4,84 ha.\n" + texto_da_pagina(1),
        "PESQUISA DE MERCADO\n" + amostras + "O imóvel encontra-se ocupado por posseiros.\n" + texto_da_pagina(2),
        "CONCLUSÃO\nO valor de mercado do imóvel avaliando é de R$ 420.000,00.\n" + texto_da_pagina(3)])
    r = analisar(sitio_outono(), ("laudo", laudo))
    assert r["fatos"]["ocupacao"] == "ocupado" and r["fatos"]["avaliacao"] == 420000.0
    assert "arrendamento" not in por_id(r) and not por_id(r)["ocupado"]["titulo"].startswith("A confirmar:")


def test_laudo_em_paragrafo_corrido_nao_afirma_a_ocupacao_do_outro_imovel():
    laudo = ("LAUDO DE AVALIAÇÃO\nO primeiro imóvel, da matrícula nº 22.222, tem 4,84 ha. O segundo imóvel está ocupado por posseiros.\n"
             "Ele é objeto da matrícula nº 11.111, com 12,10 ha.\nVALORES\nValor do imóvel da matrícula nº 11.111 = R$ 900.000,00\n"
             "Valor do imóvel da matrícula nº 22.222 = R$ 420.000,00\nCONCLUSÃO\nÁrea da matrícula nº 11.111: 12,10 ha\n"
             "Área da matrícula nº 22.222: 4,84 ha\n")
    for im in (sitio_outono(), sitio_primavera()):
        r = analisar(im, ("laudo", laudo))
        assert "ocupacao" not in r["fatos"] and por_id(r)["ocupado"]["titulo"].startswith("A confirmar:")
