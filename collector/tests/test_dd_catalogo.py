"""Catálogo de regras da due diligence."""
import json

import pytest

from garimpo.dd import carregar_catalogo
from garimpo.dd.catalogo import ARQUIVO_REGRAS, checklist_da_modalidade, regras_da_modalidade
from garimpo.modelo import SINAIS


def test_carrega_o_catalogo_do_pacote_sem_alterar_os_textos():
    cat = carregar_catalogo()
    bruto = json.loads(ARQUIVO_REGRAS.read_text(encoding="utf-8"))
    assert cat.regras == bruto["regras"]
    assert cat.checklist == bruto["checklist"]
    assert cat.custos == bruto["custos"]
    assert cat.conferido_em == bruto["conferido_em"]
    assert cat.aviso == bruto["aviso"]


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
                                      "nao é json"])
def test_catalogo_invalido_lanca_erro_claro(tmp_path, conteudo):
    arquivo = tmp_path / "regras.json"
    arquivo.write_text(conteudo, encoding="utf-8")
    with pytest.raises(ValueError):
        carregar_catalogo(arquivo)
