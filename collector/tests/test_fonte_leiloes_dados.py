"""Testes do adaptador da base aberta "leiloes-dados"."""
from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path

import pytest

from garimpo.enriquecer import enriquecer
from garimpo.fontes import leiloes_dados as ld
from garimpo.fontes.base import fontes_registradas
from garimpo.modelo import BRT
from garimpo.rede import ClienteFalso, ErroDeRede

AMOSTRAS = Path(__file__).parent / "amostras" / "leiloes_dados"
REAIS = Path(__file__).parent / "amostras_reais" / "leiloes_dados"
AGORA = datetime(2026, 12, 29, 12, 0, tzinfo=BRT)


def _json(pasta: Path, nome: str):
    return json.loads((pasta / nome).read_text("utf-8"))


def _cliente(indice=None, dados=None) -> ClienteFalso:
    return ClienteFalso({ld.URL_IDX: indice or _json(AMOSTRAS, "idx.json"),
                         ld.URL_SP: dados or _json(AMOSTRAS, "SP.json")})


def _fonte(agora: datetime = AGORA) -> ld.LeiloesDados:
    return ld.LeiloesDados(relogio=lambda: agora)


@pytest.fixture(scope="module")
def coleta():
    fonte = _fonte()
    return fonte, list(fonte.coletar(_cliente()))


def _por_url(itens, trecho):
    achados = [i for i in itens if i.url.endswith(trecho)]
    assert len(achados) == 1, trecho
    return achados[0]


def test_registro_da_fonte():
    fonte = fontes_registradas()["leiloes-dados"]
    assert fonte.nome == "Base aberta Imóveis em Leilão (GitHub)"
    assert fonte.prioridade == 80


def test_pre_filtro_e_contagem_de_invalidos(coleta):
    fonte, itens = coleta
    urls = " ".join(i.url for i in itens)
    for presente in ("100001", "9000002", "900003", "x900004", "900005", "100006", "900007",
                     "900009", "900011", "100012"):
        assert presente in urls
    for ausente in ("900008", "x900010", "900013", "8555500000002", "8555500000003"):
        assert ausente not in urls
    assert len(itens) == 14
    assert fonte.ignorados == 2  # anúncio sem URL e imóvel da Caixa sem número
    assert fonte.aviso == "2 registro(s) fora do formato ignorado(s)"
    assert len({i.id for i in itens}) == len(itens)
    assert all(i.fonte == "leiloes-dados" and i.titulo and i.url.startswith("https://") for i in itens)


def test_campos_do_anuncio_judicial(coleta):
    i = _por_url(coleta[1], "/100001")
    assert i.id == "ld-leiloesjudiciais-com-br-100001"
    assert i.url == "https://www.leiloesjudiciais.com.br/lote/900001/100001"
    assert (i.municipio, i.uf, i.bairro) == ("Atibaia", "SP", "Bairro do Portão")
    assert i.endereco == "Estrada Municipal Fictícia, km 3"
    assert i.modalidade == "judicial"
    assert i.origem == "Tribunal de Justiça do Estado de São Paulo"
    assert i.leiloeiro == "Leiloeira Fictícia Um - leiloeiro-ficticio.com.br"
    assert i.processo == "0000001-11.2024.8.26.0000"
    assert i.matricula == "12345" and i.cartorio
    assert i.avaliacao == 1000000.0 and i.area_ha == 12.1
    assert [(p.n, p.data, p.lance_min) for p in i.pracas] == [
        (1, "2027-01-04T16:00:00-03:00", 800000.0), (2, "2027-01-25T16:00:00-03:00", 480000.0)]
    assert i.lance_min is None
    assert i.aceita_parcelamento is True and i.aceita_financiamento is None
    assert i.categoria_fonte == "Rural"
    assert i.descricao.endswith("Alertas da fonte: Só uma parte (fração ideal) do imóvel está à venda; "
                                "Nua-propriedade ou usufruto.")
    assert [(d.tipo, d.titulo) for d in i.docs] == [
        ("edital", "Edital de venda"), ("matricula", "Matrícula"), ("laudo", "Avaliação"),
        ("outro", "Documento")]
    assert i.fotos == [ld.URL_BRUTA + "fotos/f0.webp#p=0"]
    sinais = enriquecer(i, AGORA).sinais
    assert {"fracao_ideal", "nua_propriedade"} <= set(sinais)


@pytest.mark.parametrize("alerta, sinal", [
    ("Só uma parte (fração) do imóvel está à venda", "fracao_ideal"),
    ("Venda de direitos, não da propriedade plena", "direitos_possessorios"),
    ("Nua-propriedade ou usufruto", "nua_propriedade"),
])
def test_alertas_da_fonte_viram_sinais(alerta, sinal):
    dados = _json(AMOSTRAS, "SP.json")
    dados["itens"][2]["fl"] = [alerta]
    imovel = _por_url(list(_fonte().coletar(_cliente(dados=dados))), "90000-900003")
    assert sinal in enriquecer(imovel, AGORA).sinais


def test_venda_direta_com_e_sem_praca(coleta):
    com = _por_url(coleta[1], "-9000002")
    assert com.id == "ld-superbid-net-9000002"
    assert com.modalidade == "venda_direta" and len(com.pracas) == 1
    assert com.processo == "0000002-22.2014.5.15.0000"
    assert com.matricula == "10.355" and com.ocupacao == "desocupado"
    assert com.area_construida_m2 == 180.0 and com.area_ha is None  # o texto traz a área
    assert com.aceita_parcelamento is False
    assert com.origem == "Comitente Fictício" and com.leiloeiro == "superbid.net"
    assert com.fotos == [ld.URL_BRUTA + "fotos/f1.webp#p=5"]

    sem = _por_url(coleta[1], "90000-900003")
    assert sem.id == "ld-portalzuk-com-br-90000-900003"
    assert sem.pracas == [] and sem.lance_min == 350000.0 and sem.ocupacao == "ocupado"
    assert sem.aceita_financiamento is True and sem.fotos == []
    assert enriquecer(sem, AGORA).lance_min == 350000.0


def test_segundo_leilao_sem_data(coleta):
    i = _por_url(coleta[1], "x900004")
    assert i.modalidade == "extrajudicial"
    assert [(p.n, p.data is None, p.lance_min) for p in i.pracas] == [
        (1, False, 2000000.0), (2, True, 1200000.0)]


def test_datas_e_valores_ausentes_nao_sao_inventados(coleta):
    i = _por_url(coleta[1], "/900005")
    assert [(p.n, p.data, p.lance_min) for p in i.pracas] == [
        (2, "2027-02-01T10:00:00-03:00", None), (3, None, 90000.0)]
    assert i.avaliacao is None and i.processo is None and i.matricula is None
    assert i.area_ha == 4.0  # "at" só porque o texto não traz área


def test_texto_prevalece_sobre_ha_e_at_errados(coleta):
    errado = _por_url(coleta[1], "/100006")
    assert errado.area_ha is None
    assert enriquecer(errado, AGORA).area_ha == pytest.approx(2.9126)
    assert _por_url(coleta[1], "-900007").area_ha is None  # "at" igual à área construída
    assert _por_url(coleta[1], "casa-em-terreno-grande").area_ha == 1.2


def test_id_sem_numero_usa_resumo_da_url(coleta):
    casa = _por_url(coleta[1], "casa-em-terreno-grande")
    assert casa.id.startswith("ld-biasileiloes-com-br-")
    assert casa.id == ld.id_de_anuncio(casa.url)


def test_colisao_de_numero_no_mesmo_host_nao_divide_o_id():
    dados = _json(AMOSTRAS, "SP.json")
    outro = copy.deepcopy(dados["itens"][0])
    outro["u"] = "https://www.leiloesjudiciais.com.br/lote/900099/100001"
    dados["itens"].append(outro)
    ids = [i.id for i in _fonte().coletar(_cliente(dados=dados)) if i.url.endswith("/100001")]
    assert len(ids) == 2 and len(set(ids)) == 2


def test_caixa_licitacao(coleta):
    i = _por_url(coleta[1], "hdnimovel=0000010900001")
    assert i.id == "ld-caixa-0000010900001"
    assert i.url == "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel=0000010900001"
    assert i.titulo == "Imóvel rural da Caixa em Botucatu/SP"
    assert i.modalidade == "licitacao" and i.origem == "Caixa Econômica Federal"
    assert [(p.n, p.data, p.lance_min) for p in i.pracas] == [(0, "2027-01-15T18:00:00-03:00", 1278000.0)]
    assert i.area_ha == 1.3216 and i.avaliacao == 2000000.0 and i.leiloeiro is None and i.docs == []
    assert "Área do terreno: 13.215,50 m²" in i.descricao


def test_caixa_leilao_sfi(coleta):
    i = _por_url(coleta[1], "hdnimovel=8555500000001")
    assert i.modalidade == "extrajudicial"
    assert [(p.n, p.data, p.lance_min) for p in i.pracas] == [
        (1, "2027-01-19T10:00:00-03:00", 400000.0), (2, "2027-01-25T10:00:00-03:00", 250000.0)]
    assert i.leiloeiro == "Leiloeiro Fictício Dois - caixa-ficticio.com.br"
    assert [(d.tipo, d.url.rsplit("/", 1)[1]) for d in i.docs] == [("edital", "FICTICIO.PDF")]
    assert i.area_construida_m2 == 90.0 and i.aceita_financiamento is None
    assert "Bairro: Chácaras Fictícias" in i.descricao


def test_caixa_venda_direta(coleta):
    rural = _por_url(coleta[1], "hdnimovel=0000010900002")
    assert rural.modalidade == "venda_direta" and rural.pracas == []
    assert rural.lance_min == 1500000.0 and rural.ocupacao == "desocupado"
    pequena = _por_url(coleta[1], "hdnimovel=1444400000004")
    assert pequena.ocupacao == "ocupado" and pequena.fotos == [ld.URL_BRUTA + "fotos/f1.webp#p=1"]
    assert "Chácaras" not in pequena.descricao  # nome de bairro não vira indício rural em lote pequeno


@pytest.mark.parametrize("texto, esperado", [
    (None, (None, None)),
    ("À vista", (None, None)),
    ("Somente à vista", (False, None)),
    ("Parcelável: 100% de entrada + até 1x", (False, None)),
    ("Não admite parcelamento nem financiamento", (False, False)),
    ("À vista (não admite utilização de carta de crédito). 30x", (True, None)),
    ("8x Em 8 parcelas mensais sem juros. Aceita financiamento", (True, True)),
])
def test_condicoes_de_pagamento(texto, esperado):
    assert ld._condicoes_de_pagamento(texto) == esperado


def test_base_desatualizada_avisa_e_continua():
    fonte = _fonte(datetime(2027, 1, 3, 12, 0, tzinfo=BRT))
    assert list(fonte.coletar(_cliente()))
    assert "base desatualizada: última coleta em 28/12/2026" in fonte.aviso


@pytest.mark.parametrize("coleta_da_base", ["2026-11-01T10:00:00-03:00", None, "ontem"])
def test_base_parada_ou_sem_data_e_recusada(coleta_da_base):
    indice = {**_json(AMOSTRAS, "idx.json"), "coleta": coleta_da_base}
    with pytest.raises(ld.ErroDeDados):
        list(_fonte().coletar(_cliente(indice)))


@pytest.mark.parametrize("dados", [
    {"itens": {}, "cx": {"ed": {}, "itens": [], "vd": []}},
    {"itens": []},
    {"itens": [], "cx": {"ed": "x", "itens": [], "vd": []}},
    {"itens": [{"t": "Sítio", "k": "Rural"}], "cx": {"ed": {}, "itens": [], "vd": []}},
])
def test_formato_inesperado_e_erro(dados):
    with pytest.raises(ld.ErroDeDados):
        list(_fonte().coletar(_cliente(dados=dados)))


def test_falha_de_rede_se_propaga():
    cliente = ClienteFalso({ld.URL_IDX: _json(AMOSTRAS, "idx.json")})
    with pytest.raises(ErroDeRede):
        list(_fonte().coletar(cliente))


def test_mesma_coleta():
    fonte = _fonte()
    cliente = _cliente()
    assert fonte.mesma_coleta(cliente) is False  # ainda não coletou
    list(fonte.coletar(cliente))
    assert fonte.mesma_coleta(cliente) is True
    cliente.respostas[ld.URL_IDX] = {"coleta": "2026-12-29T15:00:00-03:00"}
    assert fonte.mesma_coleta(cliente) is False
    cliente.respostas[ld.URL_IDX] = ErroDeRede(ld.URL_IDX, 500)
    assert fonte.mesma_coleta(cliente) is False


def test_cache_em_disco_nao_e_reaproveitado(tmp_path):
    assert ld.sem_cache(_cliente()) == {}
    assert ld.sem_cache(ClienteFalso({}, cache_dir=tmp_path))["params"]["sem_cache"]


@pytest.mark.skipif(not (REAIS / "SP.json").is_file(), reason="amostra real privada ausente")
def test_amostra_real_completa():
    indice = _json(REAIS, "idx.json")
    quando = datetime.fromisoformat(indice["coleta"])
    fonte = _fonte(quando)
    candidatos = list(fonte.coletar(_cliente(indice, _json(REAIS, "SP.json"))))
    rurais = [r for r in (enriquecer(c, quando) for c in candidatos) if r is not None]
    assert 40 <= len(rurais) <= 600
    assert len(candidatos) < 1500  # o pré-filtro descarta a maior parte dos 4.800 registros
    assert fonte.ignorados == 0
    assert len({c.id for c in candidatos}) == len(candidatos)
    assert all(r.titulo and r.url.startswith("https://") and r.municipio and r.ibge for r in rurais)
    assert all(r.area_ha is None or 0.005 <= r.area_ha <= 20000 for r in rurais)
    assert sum(bool(r.pracas) for r in rurais) > len(rurais) / 2
    assert all(r.lance_min is None or r.lance_min > 0 for r in rurais)
