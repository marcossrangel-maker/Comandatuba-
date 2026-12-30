"""Catálogo de regras da due diligence."""
import json
import re
from pathlib import Path

import pytest

from garimpo.dd import carregar_catalogo
from garimpo.dd.catalogo import (ARQUIVO_REGRAS, RAMOS, checklist_da_modalidade, checklist_do_imovel, nota_do_ramo,
                                 pendencia_em_markdown, referencias_para, regras_da_modalidade, regras_do_imovel,
                                 texto_da_venda, vale_para)
from garimpo.modelo import MODALIDADES, SINAIS
from garimpo.modelo import RAMOS as RAMOS_DO_COLETOR

RAIZ = Path(__file__).resolve().parents[2]
FICHAS = RAIZ / "docs" / "pesquisa"


def test_carrega_o_catalogo_do_pacote_sem_alterar_os_textos():
    cat = carregar_catalogo()
    bruto = json.loads(ARQUIVO_REGRAS.read_text(encoding="utf-8"))
    assert cat.regras == bruto["regras"]
    assert cat.checklist == bruto["checklist"]
    assert cat.custos == bruto["custos"]
    assert cat.conferido_em == bruto["conferido_em"]
    assert cat.aviso == bruto["aviso"]
    assert cat.glossario == bruto["glossario"]


def test_cada_sinal_do_coletor_tem_uma_regra():
    cat = carregar_catalogo()
    assert set(SINAIS) <= set(cat.por_sinal)
    for sinal, regra in cat.por_sinal.items():
        assert regra["sinal"] == sinal
        assert cat.por_id[regra["id"]] is regra


def test_cada_carga_devolve_objetos_novos():
    a, b = carregar_catalogo(), carregar_catalogo()
    a.por_id["fracao_ideal"]["base_legal"].clear()
    assert b.por_id["fracao_ideal"]["base_legal"]


def test_filtro_por_modalidade():
    cat = carregar_catalogo()
    judicial = {r["id"] for r in regras_da_modalidade(cat, "judicial")}
    extrajudicial = {r["id"] for r in regras_da_modalidade(cat, "extrajudicial")}
    assert "intimacoes_judicial" in judicial and "intimacoes_judicial" not in extrajudicial
    assert "extrajudicial_consolidacao" in extrajudicial and "extrajudicial_consolidacao" not in judicial
    assert regras_da_modalidade(cat, None) == cat.regras
    # modalidade desconhecida: só o que vale para todas, e nunca lista vazia
    outro = {r["id"] for r in regras_da_modalidade(cat, "outro")}
    assert "fracao_ideal" in outro and "intimacoes_judicial" not in outro
    itens = {i["id"] for i in checklist_da_modalidade(cat, "venda_direta")}
    assert "regras_banco" in itens and "autos_processo" not in itens
    assert "edital" in {i["id"] for i in checklist_da_modalidade(cat, "outro")}


def test_ordem_do_catalogo():
    cat = carregar_catalogo()
    assert cat.ordem(cat.regras[0]["id"]) == 0
    assert cat.ordem("nao_existe") == len(cat.regras)


@pytest.mark.parametrize("conteudo", ["[]", "{}", '{"regras": [{"titulo": "x"}], "checklist": [], "custos": {"itens": []}}',
                                      "nao é json",
                                      json.dumps({"regras": [{"id": "a", "titulo": "A", "gravidade": "info",
                                                              "por_que_importa": "", "o_que_fazer": "", "base_legal": [],
                                                              "jurisprudencia": [], "confirmar": [], "modalidades": []}],
                                                  "checklist": [], "custos": {"itens": []},
                                                  "glossario": [{"termo": "sem id"}]})])
def test_catalogo_invalido_lanca_erro_claro(tmp_path, conteudo):
    arquivo = tmp_path / "regras.json"
    arquivo.write_text(conteudo, encoding="utf-8")
    with pytest.raises(ValueError):
        carregar_catalogo(arquivo)


# --------------------------------------------------------------------------- #
# Contrato do catálogo: linguagem comum, controvérsia, ramos, lista e glossário
# --------------------------------------------------------------------------- #

def test_catalogo_antigo_sem_os_campos_novos_continua_valido(tmp_path):
    antigo = {"regras": [{"id": "a", "titulo": "A", "gravidade": "info", "por_que_importa": "p", "o_que_fazer": "f",
                          "base_legal": [{"ref": "X"}], "jurisprudencia": [], "confirmar": ["[CONFIRMAR: x]"],
                          "modalidades": ["judicial"]}],
              "checklist": [{"id": "i", "titulo": "I"}], "custos": {"itens": []}}
    arquivo = tmp_path / "regras.json"
    arquivo.write_text(json.dumps(antigo), encoding="utf-8")
    cat = carregar_catalogo(arquivo)
    assert cat.glossario == [] and checklist_do_imovel(cat, "judicial", "trabalho") == cat.checklist
    assert referencias_para(cat.regras[0], "judicial", "trabalho") == ([{"ref": "X"}], [])
    assert nota_do_ramo(cat.regras[0], "judicial", "trabalho") == ""


def test_toda_regra_tem_resumo_para_leigo_e_diz_o_que_e_controvertido():
    cat = carregar_catalogo()
    assert RAMOS == RAMOS_DO_COLETOR
    for regra in cat.regras:
        resumo = regra["em_resumo"]
        assert 40 <= len(resumo) <= 330, regra["id"]
        assert not re.search(r"\bart\.|§|\bLei \d|\bCPC\b|\bCLT\b|\bSTJ\b", resumo), f"{regra['id']}: sem citar lei"
        assert bool(regra["controversia"]) == regra["controvertido"], regra["id"]
        assert set(regra.get("ramos", [])) <= set(RAMOS) and set(regra.get("notas_ramo", {})) <= set(RAMOS)
        assert set(regra["modalidades"]) <= set(MODALIDADES)
        for ref in regra["base_legal"] + regra["jurisprudencia"]:
            assert bool(ref.get("controversia")) == bool(ref.get("controvertido")), (regra["id"], ref["id"])
            assert set(ref.get("modalidades", regra["modalidades"])) <= set(regra["modalidades"]), (regra["id"], ref["id"])
            assert set(ref.get("ramos", [])) <= set(RAMOS)
            if ref.get("ramos") and "ramos" not in regra:
                assert ref.get("modalidades", regra["modalidades"]) == ["judicial"], "ramo só existe em leilão judicial"
        for pendencia in regra["confirmar"]:
            assert pendencia.strip().endswith(".") and not re.search(r"\[|CONFIRMAR:|VERIFICAR:", pendencia), regra["id"]
        if regra.get("sinal"):
            # redação neutra: o catálogo não sabe se a indicação veio do anúncio, do edital ou da matrícula
            assert regra["titulo"].startswith(("Há indicação", "Não há indicação")), regra["id"]
            assert not re.search(r"matrícula indica|edital (diz|atribui|indica)|anúncio (diz|não informa)",
                                 regra["titulo"] + " " + regra["resumo"], re.IGNORECASE), regra["id"]
    texto = ARQUIVO_REGRAS.read_text(encoding="utf-8")
    assert "\u2014" not in texto and "\u2013" not in texto and "http://" not in texto


def test_regras_novas_e_penhoras_sem_indisponibilidade():
    cat = carregar_catalogo()
    indisponibilidade, maior_area = cat.por_sinal["indisponibilidade"], cat.por_sinal["maior_area"]
    assert indisponibilidade["grupo"] == "onus" and indisponibilidade["gravidade"] == "atencao"
    assert maior_area["grupo"] == "titulo" and maior_area["gravidade"] == "atencao"
    assert set(indisponibilidade["modalidades"]) == set(maior_area["modalidades"]) == set(MODALIDADES) - {"outro"}
    penhoras = cat.por_sinal["penhoras_multiplas"]
    for campo in ("titulo", "resumo", "em_resumo", "por_que_importa", "o_que_fazer"):
        assert "indisponib" not in penhoras[campo].lower(), campo
    trabalhista = cat.por_id["leilao_trabalhista"]
    assert trabalhista["grupo"] == "processo" and trabalhista["gravidade"] == "info"
    assert trabalhista["modalidades"] == ["judicial"] and trabalhista["ramos"] == ["trabalho"]
    assert "891" in trabalhista["controversia"] and "895" in trabalhista["controversia"]
    assert "agravo de petição" in cat.por_id["recurso_pendente"]["notas_ramo"]["trabalho"]
    assert "Lei 6.830/1980" in cat.por_id["pagamento_carta"]["notas_ramo"]["federal"]
    assert cat.por_id["parcelamento_judicial"]["base"] == cat.custos["parcelamento_judicial"]["base"] == "CPC, art. 895, §§ 1º e 4º"


def test_filtros_por_modalidade_e_ramo():
    cat = carregar_catalogo()
    ids = lambda itens: {i["id"] for i in itens}  # noqa: E731
    do_tjsp, do_trabalho = {"autos_processo", "autos_eproc", "recursos_2grau"}, {"autos_trt2", "autos_trt15", "recursos_trt"}
    assert do_tjsp <= ids(checklist_do_imovel(cat, "judicial", "estadual"))
    assert not (do_trabalho | {"autos_trf3"}) & ids(checklist_do_imovel(cat, "judicial", "estadual"))
    assert do_trabalho <= ids(checklist_do_imovel(cat, "judicial", "trabalho"))
    assert not do_tjsp & ids(checklist_do_imovel(cat, "judicial", "trabalho"))
    assert ids(checklist_do_imovel(cat, "judicial", "trabalho", "TRT15")) & do_trabalho == {"autos_trt15", "recursos_trt"}
    assert not ids(checklist_do_imovel(cat, "judicial", "estadual", "TJMG")) & do_tjsp, "consulta do TJSP só para o TJSP"
    assert "autos_trf3" in ids(checklist_do_imovel(cat, "judicial", "federal"))
    todos = ids(checklist_do_imovel(cat, "judicial", None))
    assert do_tjsp | do_trabalho | {"autos_trf3", "tribunal_processo"} <= todos
    assert checklist_do_imovel(cat, "judicial", None) == checklist_da_modalidade(cat, "judicial")
    assert not (do_tjsp | do_trabalho | {"autos_trf3", "tribunal_processo"}) & ids(checklist_do_imovel(cat, "extrajudicial", "trabalho"))
    for item in cat.checklist:  # item de ramo só existe em leilão judicial
        assert not item.get("ramos") or item["modalidades"] == ["judicial"], item["id"]
        assert item.get("regra") is None or item["regra"] in cat.por_id, item["id"]
        # o dispositivo curto vem com a regra que o explica; a exceção é o item da numeração do processo,
        # que cita direto a resolução do CNJ (referência "cnj-res65-1" do banco)
        assert "base" not in item or item.get("regra") or item["id"] == "tribunal_processo", item["id"]
        assert ("url" in item) == ("url_confirmada" in item)

    assert "leilao_trabalhista" in ids(regras_do_imovel(cat, "judicial", "trabalho"))
    assert "leilao_trabalhista" in ids(regras_do_imovel(cat, "judicial", None)), "sem ramo conhecido, mostra-se tudo"
    assert "leilao_trabalhista" not in ids(regras_do_imovel(cat, "judicial", "estadual"))
    assert "leilao_trabalhista" not in ids(regras_do_imovel(cat, "extrajudicial", None))
    assert regras_do_imovel(cat, None) == cat.regras

    recurso = cat.por_id["recurso_pendente"]
    base, _ = referencias_para(recurso, "judicial", "trabalho")
    assert "clt-897-a" in ids(base) and "lef-1" not in ids(base)
    base, _ = referencias_para(recurso, "judicial", "estadual")
    assert not any(b.get("ramos") for b in base) and "cpc-903-par1" in ids(base)
    base, juris = referencias_para(cat.por_sinal["preco_vil_risco"], "extrajudicial")
    assert ids(base) == {"cpc-891", "lei9514-27-par2"} and ids(juris) == {"stj-resp-2096465", "stj-resp-2167979"}
    assert nota_do_ramo(recurso, "judicial", "trabalho") == recurso["notas_ramo"]["trabalho"]
    assert nota_do_ramo(recurso, "judicial", "estadual") == "" and nota_do_ramo(recurso, "judicial", None) == ""
    assert nota_do_ramo(recurso, "extrajudicial", "trabalho") == ""
    assert vale_para({"ramos": ["trabalho"]}, "outro", "federal") is False
    assert vale_para({"ramos": ["trabalho"]}, None, None) is True


def test_custos_em_linguagem_comum():
    custos = carregar_catalogo().custos
    for item in custos["itens"]:
        assert "[" not in item["nota"] and "[" not in item.get("confirmar", ""), item["id"]
    por_id = {i["id"]: i for i in custos["itens"]}
    assert por_id["itbi"]["confirmar"] and por_id["registro"]["confirmar"]
    assert por_id["comissao"]["regra"] == "comissao_leiloeiro"
    assert por_id["comissao"]["nota"] == "Percentual fixado no edital. O app parte de 5%."


def test_itbi_e_registro_trazem_a_base():
    cat = carregar_catalogo()
    por_id = {i["id"]: i for i in cat.custos["itens"]}
    assert por_id["itbi"]["base"] == "Constituição Federal, art. 156, II, e lei do município do imóvel"
    assert "10.169/2000" in por_id["registro"]["base"] and "11.331/2002" in por_id["registro"]["base"]
    refs = {b["id"]: b for b in cat.por_id["itbi_registro"]["base_legal"]}
    assert set(refs) == {"cf-156-ii", "lei-10169-2000", "lei-sp-11331-2002"}
    assert all(b["verificado"] and b["conferencia"] == "busca" for b in refs.values())


def test_lista_car_e_prefeitura():
    cat = carregar_catalogo()
    lista = {i["id"]: i for i in cat.checklist}
    assert "art. 29" in lista["car"]["base"] and "art. 2º, § 2º" in lista["car"]["base"]
    assert {"lei12651-29", "cflorestal-2-par2"} <= {b["id"] for b in cat.por_id["passivo_ambiental"]["base_legal"]}
    # orientação prática: não afirma efeito jurídico, por isso não cita dispositivo
    assert lista["prefeitura"]["por_que"].startswith("Pergunte") and "base" not in lista["prefeitura"]


def test_base_da_comissao_usa_o_rotulo_exato_das_referencias_da_regra():
    regra = carregar_catalogo().por_id["comissao_leiloeiro"]
    refs = {b["id"]: b for b in regra["base_legal"]}
    dispositivos = [refs[i] for i in ("cpc-884-pu", "dec21981-24-pu", "cnj-res236-7")]
    assert regra["base"] == "; ".join(b["ref"] for b in dispositivos)
    assert all(b["verificado"] for b in dispositivos)


# --------------------------------------------------------------------------- #
# Texto em partes, por modalidade de venda
# --------------------------------------------------------------------------- #

VENDAS = ("judicial", "extrajudicial", "venda_direta", "licitacao")
CAMPOS_EM_PARTES = (("por_que_importa", "por_que_partes"), ("o_que_fazer", "o_que_fazer_partes"),
                    ("em_resumo", "em_resumo_partes"), ("resumo", "o_que_e_partes"))


def test_partes_somam_o_texto_inteiro_e_marcam_so_modalidades_da_regra():
    cat = carregar_catalogo()
    for regra in cat.regras:
        assert ("por_que_partes" in regra) == (len(regra["modalidades"]) > 1), regra["id"]
        for campo, em_partes in CAMPOS_EM_PARTES:
            partes = regra.get(em_partes)
            if partes is None:
                continue
            assert " ".join(p["texto"] for p in partes) == regra[campo], (regra["id"], campo)
            for parte in partes:
                assert set(parte) == {"texto", "modalidades"} and parte["texto"].endswith("."), regra["id"]
                marca = parte["modalidades"]
                assert marca is None or (marca and set(marca) < set(regra["modalidades"])), (regra["id"], parte)
        for em_partes in ("o_que_fazer_partes", "em_resumo_partes", "o_que_e_partes"):
            assert em_partes not in regra or any(p["modalidades"] for p in regra[em_partes]), "só existe quando divide de fato"


def test_texto_da_venda_nao_mistura_regimes():
    cat = carregar_catalogo()
    de_outra_venda = {
        "judicial": r"leilão extrajudicial|vendas? diretas? de bancos|Caixa",
        "extrajudicial": r"leilão judicial",
        "venda_direta": r"leilão judicial|reintegração liminar",
        "licitacao": r"leilão judicial|reintegração liminar",
    }
    for regra in cat.regras:
        if len(regra["modalidades"]) == 1:
            continue
        for modalidade in regra["modalidades"]:
            for campo, em_partes in CAMPOS_EM_PARTES:
                if campo in ("em_resumo", "resumo") and em_partes not in regra:
                    continue  # resumo único: pode citar mais de um tipo de venda
                if regra["id"] == "preco_vil_risco" and modalidade in ("venda_direta", "licitacao"):
                    continue  # sem frase própria: ver o teste seguinte
                if regra["id"] == "penhoras_multiplas" and campo == "por_que_importa" and modalidade != "judicial":
                    continue  # todas as frases são do leilão judicial: fora dele fica o texto inteiro
                texto = texto_da_venda(regra, campo, modalidade)
                assert texto and not re.search(de_outra_venda[modalidade], texto), (regra["id"], campo, modalidade)


def test_texto_da_venda_do_imovel_ocupado():
    ocupado = carregar_catalogo().por_sinal["ocupado"]
    judicial, extrajudicial, direta, licitacao = (texto_da_venda(ocupado, "por_que_importa", m) for m in VENDAS)
    assert judicial.startswith("No leilão judicial, a carta") and judicial.endswith("ação própria.")
    assert "60 dias" in extrajudicial and "vendas da Caixa" in extrajudicial, "a Caixa também vende em leilão extrajudicial"
    assert direta == licitacao == "Nas vendas da Caixa, a desocupação é responsabilidade e custo do comprador."


def test_resumo_e_o_que_e_do_ocupado_por_tipo_de_venda():
    ocupado = carregar_catalogo().por_sinal["ocupado"]
    for campo in ("em_resumo", "resumo"):
        judicial, extrajudicial, direta, licitacao = (texto_da_venda(ocupado, campo, m) for m in VENDAS)
        assert "por conta de quem compra" not in judicial and "outras vendas" not in judicial, campo
        assert "posse" in judicial and "posse" not in direta, campo
        assert "por conta de quem compra" in extrajudicial and extrajudicial == direta == licitacao, campo
        assert texto_da_venda(ocupado, campo, None) == ocupado[campo]
    assert texto_da_venda({"id": "a"}, "em_resumo", "judicial") == "", "catálogo antigo sem o campo"


def test_indisponibilidade_em_partes_curtas_e_sem_ressalva_no_texto():
    regra = carregar_catalogo().por_sinal["indisponibilidade"]
    for campo, em_partes in CAMPOS_EM_PARTES[:2]:
        assert all(len(p["texto"]) <= 270 for p in regra[em_partes]), campo
        assert not re.search(r"CNJ|conferid|a confirmar", regra[campo]), "a ressalva fica só em confirmar"
    assert any("art. 320-G" in c and c.startswith("Não conferido no texto oficial") for c in regra["confirmar"])


def test_por_que_importa_nao_passa_de_cinco_frases_por_tipo_de_venda():
    for regra in carregar_catalogo().regras:
        for modalidade in regra["modalidades"]:
            texto = texto_da_venda(regra, "por_que_importa", modalidade)
            assert len(re.split(r"(?<=[.!?]) (?=[A-ZÁÉÍÓÚÂÊÔ])", texto)) <= 5, (regra["id"], modalidade)


def test_texto_da_tela_nao_conta_o_bastidor_da_pesquisa():
    bruto = json.loads(ARQUIVO_REGRAS.read_text(encoding="utf-8"))
    tela = json.dumps([bruto[k] for k in ("regras", "checklist", "custos", "glossario")], ensure_ascii=False)
    for trecho in ("não tenho", "exibido em busca", "exibida em busca", "exibidos em busca", "exibidas em busca",
                   "busca na internet", "resultado de busca", "resultados de busca", "fontes secundárias",
                   "não foi aberto", "não foram abertas", " na pesquisa", "A pesquisa não"):
        assert trecho not in tela, trecho


def test_texto_da_venda_mostra_tudo_quando_nao_sabe_dividir():
    cat = carregar_catalogo()
    ocupado, vil = cat.por_sinal["ocupado"], cat.por_sinal["preco_vil_risco"]
    for modalidade in (None, "", "outro", "desconhecida"):
        assert texto_da_venda(ocupado, "por_que_importa", modalidade) == ocupado["por_que_importa"]
    # nenhuma frase vale para a venda direta: fica o texto inteiro, nunca um bloco vazio
    assert texto_da_venda(vil, "por_que_importa", "venda_direta") == vil["por_que_importa"]
    # a frase da hipoteca vem do Código Civil, art. 1.501 (arrematação em execução): é do leilão judicial
    penhoras = cat.por_sinal["penhoras_multiplas"]
    assert all(parte["modalidades"] == ["judicial"] for parte in penhoras["por_que_partes"])
    for modalidade in ("extrajudicial", "venda_direta", "licitacao"):
        assert texto_da_venda(penhoras, "por_que_importa", modalidade) == penhoras["por_que_importa"]
        assert "leilão judicial" not in texto_da_venda(penhoras, "o_que_fazer", modalidade)
    antiga = {k: v for k, v in ocupado.items() if not k.endswith("_partes")}
    assert texto_da_venda(antiga, "por_que_importa", "judicial") == ocupado["por_que_importa"]


@pytest.mark.parametrize("partes", ["texto", [{"modalidades": None}], [{"texto": "x.", "modalidades": "judicial"}], ["x."]])
def test_partes_malformadas_sao_recusadas(tmp_path, partes):
    dados = json.loads(ARQUIVO_REGRAS.read_text(encoding="utf-8"))
    dados["regras"][0]["por_que_partes"] = partes
    arquivo = tmp_path / "regras.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    with pytest.raises(ValueError, match="por_que_partes"):
        carregar_catalogo(arquivo)


def test_resumo_do_preco_vil_explica_a_palavra():
    resumo = carregar_catalogo().por_sinal["preco_vil_risco"]["em_resumo"]
    assert "vil, isto é, baixo demais" in resumo
    assert "mínimo fixado pelo juiz" in resumo and "metade da avaliação" in resumo


def test_glossario():
    cat = carregar_catalogo()
    ids = [t["id"] for t in cat.glossario]
    assert len(ids) == len(set(ids)) >= 30
    assert {"praca", "arrematacao", "nota", "hectare", "indisponibilidade", "preco_vil", "due_diligence"} <= set(ids)
    for termo in cat.glossario:
        assert termo["termo"] and 0 < len(termo["curto"]) <= 90, termo["id"]
        assert 1 <= len(re.split(r"(?<=[.!?]) (?=[A-ZÁÉÍÓÚ])", termo["texto"])) <= 3, termo["id"]
        assert termo.get("regra") is None or termo["regra"] in cat.por_id, termo["id"]
    hectare = next(t for t in cat.glossario if t["id"] == "hectare")
    assert "10.000 m²" in hectare["texto"] and "2,42 hectares" in hectare["texto"] and "24.200 m²" in hectare["texto"]
    assert "não é recomendação" in next(t for t in cat.glossario if t["id"] == "nota")["texto"]


def test_pendencia_em_markdown_vai_entre_colchetes():
    assert pendencia_em_markdown("Alíquota do ITBI no município.") == "[CONFIRMAR: Alíquota do ITBI no município.]"
    assert pendencia_em_markdown("  frase   com espaços ") == "[CONFIRMAR: frase com espaços]"
    assert pendencia_em_markdown("[VERIFICAR: catálogo antigo]") == "[VERIFICAR: catálogo antigo]"


def test_referencias_novas_estao_nas_fichas_com_o_estado_da_conferencia():
    fichas = {x["id"]: x for nome in ("verificacao-ramos.json",) for x in json.loads((FICHAS / nome).read_text(encoding="utf-8"))}
    referencias = {r["id"]: r for r in json.loads(ARQUIVO_REGRAS.with_name("referencias.json").read_text(encoding="utf-8"))["referencias"]}
    assert len(fichas) == 16
    for ident, ficha in fichas.items():
        assert referencias[ident]["verificado"] == (ficha["status"] == "confirmado"), ident
        assert ficha["fonte_url"].startswith("https://") and ficha["observacao"], ident
        # o que foi visto só em resultado de busca, sem abrir a página oficial, sai marcado como tal
        assert ficha.get("conferencia") == ("busca" if ficha["status"] == "confirmado" else None), ident
        assert referencias[ident].get("conferencia") == ficha.get("conferencia"), ident
    assert referencias["cnj-cnn-320g-indisponibilidade"]["verificado"] is False
    assert referencias["lei8212-98"]["verificado"] is True and referencias["lei8212-98"]["conferencia"] == "busca"
    cat = carregar_catalogo()
    assert "busca" in json.loads(ARQUIVO_REGRAS.read_text(encoding="utf-8"))["legenda"]["conferencia"]
    marcadas = {b["id"] for r in cat.regras for b in r["base_legal"] + r["jurisprudencia"] if b.get("conferencia") == "busca"}
    usadas = {b["id"] for r in cat.regras for b in r["base_legal"] + r["jurisprudencia"]}
    assert marcadas == {i for i in usadas if referencias[i].get("conferencia") == "busca"}
    assert {i for i, f in fichas.items() if f.get("conferencia") == "busca"} <= marcadas


def test_conferencia_por_busca_vale_para_todas_as_fichas_e_para_as_referencias_do_gerador():
    referencias = {r["id"]: r for r in json.loads(ARQUIVO_REGRAS.with_name("referencias.json").read_text(encoding="utf-8"))["referencias"]}
    nas_fichas = set()
    for nome in ("verificacao-processo.json", "verificacao-fiduciaria.json", "verificacao-rural.json", "verificacao-ramos.json"):
        for ficha in json.loads((FICHAS / nome).read_text(encoding="utf-8")):
            nas_fichas.add(ficha["id"])
            assert ficha.get("conferencia") in (None, "busca"), ficha["id"]
            if ficha.get("conferencia") == "busca":
                # só o que foi confirmado leva o selo, e a observação diz como foi visto
                assert ficha["status"] == "confirmado" and "busca na internet" in ficha["observacao"], ficha["id"]
            assert referencias[ficha["id"]]["verificado"] == (ficha["status"] == "confirmado"), ficha["id"]
            assert referencias[ficha["id"]].get("conferencia") == ficha.get("conferencia"), ficha["id"]
    # referências escritas no gerador: o selo de busca vem com a observação padronizada
    for ident, ref in referencias.items():
        if ident in nas_fichas or ref.get("conferencia") != "busca":
            continue
        assert ref["verificado"] is True, ident
        assert ref["obs"].startswith("Conferido em 30/12/2026 por busca na internet, sem abrir a página oficial: "), ident
    # o que continua a conferir não leva selo e diz por quê
    pendentes = {i for i, r in referencias.items() if not r["verificado"]}
    assert pendentes == {"caixa-debitos-venda-online-licitacao", "cc-1322", "cnj-cnn-320g-indisponibilidade",
                         "cnj-prov-195-2025", "geo-carta-arrematacao", "lei9514-26-par3-4"}
    for ident in pendentes:
        assert referencias[ident].get("conferencia") is None and referencias[ident]["obs"], ident
    enderecos = {x["id"]: x for x in json.loads((FICHAS / "verificacao-enderecos.json").read_text(encoding="utf-8"))}
    lista = {i["id"]: i for i in carregar_catalogo().checklist}
    for item, ficha in (("autos_trt2", "end-trt2-consulta"), ("autos_trt15", "end-trt15-consulta"),
                        ("autos_trf3", "end-trf3-consulta"), ("ccir", "end-ccir-emissao"),
                        ("embargos", "end-ibama-embargos"), ("matricula_atualizada", "end-matricula-ridigital")):
        assert lista[item]["url"] == enderecos[ficha]["fonte_url"]
        assert lista[item]["url_confirmada"] == (enderecos[ficha]["status"] == "confirmado"), item


def test_copia_do_app_e_identica():
    copia = RAIZ / "app" / "data" / "regras.json"
    if not copia.is_file():
        pytest.skip("sem a pasta do app")
    assert copia.read_bytes() == ARQUIVO_REGRAS.read_bytes(), "refaça a cópia: cp collector/garimpo/dd/regras.json app/data/"
