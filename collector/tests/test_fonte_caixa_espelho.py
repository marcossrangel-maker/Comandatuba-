"""Testes do adaptador da lista da Caixa (espelho público), sem acesso à rede."""
from datetime import datetime
from pathlib import Path

import pytest

from garimpo.enriquecer import enriquecer
from garimpo.fontes.caixa_espelho import (
    URL_ESPELHO, CaixaEspelho, ErroListaCaixa, ler_lista, motivo_rural,
)
from garimpo.modelo import BRT
from garimpo.rede import ClienteFalso, ErroDeRede

PASTA = Path(__file__).resolve().parent
AMOSTRA = PASTA / "amostras" / "caixa" / "imoveis_SP.csv"
REAL = PASTA / "amostras_reais" / "caixa_espelho" / "imoveis_SP.csv"
AGORA = datetime(2026, 12, 29, 8, 0, tzinfo=BRT)

LINK = "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel="


def amostra() -> bytes:
    return AMOSTRA.read_bytes()


def trocar(antigo: str, novo: str) -> bytes:
    texto = amostra().decode("cp1252")
    assert antigo in texto
    return texto.replace(antigo, novo, 1).encode("cp1252")


def coletar(conteudo: bytes, agora: datetime = AGORA):
    fonte = CaixaEspelho(relogio=lambda: agora)
    itens = list(fonte.coletar(ClienteFalso({URL_ESPELHO: conteudo})))
    return fonte, {i.id: i for i in itens}


def test_formato_da_amostra():
    bruto = amostra()
    assert bruto.startswith(b"\n Lista de Im\xf3veis da Caixa;;Data de gera\xe7\xe3o:;28/12/2026")
    lista = ler_lista(bruto)
    assert lista.data_geracao.isoformat() == "2026-12-28"
    assert len(lista.linhas) == 9 and lista.ignoradas == 0


def test_pre_selecao_rural():
    motivos = {l.numero: motivo_rural(l) for l in ler_lista(amostra()).linhas}
    assert motivos == {
        "10000001": "tipo", "10000002": "tipo", "9999000000003": "bairro",
        "9999000000004": "area", "9999000000005": "palavra",
        "9999000000006": None, "9999000000007": None, "9999000000008": None, "9999000000009": None,
    }


def test_campos_do_imovel():
    fonte, itens = coletar(amostra())
    assert sorted(itens) == [
        "caixa-10000001", "caixa-10000002", "caixa-9999000000003",
        "caixa-9999000000004", "caixa-9999000000005",
    ]
    assert fonte.aviso is None and fonte.ignorados == 0

    rural = itens["caixa-10000001"]
    assert rural.fonte == "caixa"
    assert rural.url == LINK + "10000001"
    assert rural.categoria_fonte == "Imóvel rural"
    assert rural.municipio == "ATIBAIA"
    assert rural.titulo.startswith("Imóvel rural em Atibaia")
    assert rural.area_ha == 4.84
    assert rural.area_texto == "48.400,00 m² de terreno"
    assert rural.modalidade == "venda_direta"
    assert rural.avaliacao == 500000.0
    assert [(p.n, p.data, p.lance_min) for p in rural.pracas] == [(1, None, 300000.0)]
    assert rural.aceita_financiamento is False
    assert rural.endereco == "ESTRADA MUNICIPAL INVENTADA, N. SN, KM 4"
    assert "Aceita financiamento, segundo a lista: Não" in rural.descricao
    assert "Desconto informado na lista: 40,00%" in rural.descricao

    gleba = itens["caixa-10000002"]
    assert gleba.modalidade == "licitacao" and gleba.aceita_financiamento is True
    assert gleba.pracas[0].lance_min == 1278000.50

    casa = itens["caixa-9999000000003"]
    assert casa.modalidade == "extrajudicial"
    assert casa.area_construida_m2 == 120.0 and casa.area_ha == 0.03
    assert "Cômodos: 2 qto(s), área de serviço, WC" in casa.descricao
    assert "qual dos leilões" in casa.descricao
    assert itens["caixa-9999000000004"].modalidade == "venda_direta"


def test_passa_pelo_enriquecimento():
    _, itens = coletar(amostra())
    imovel = enriquecer(itens["caixa-10000001"], AGORA)
    assert imovel is not None
    assert imovel.municipio == "Atibaia" and imovel.ibge
    assert imovel.status == "aberto"
    assert imovel.lance_min == 300000.0 and imovel.desagio_pct == 40
    assert imovel.area_ha == 4.84


def test_metragem_construida_nao_vira_area_de_terra():
    conteudo = trocar("0.00 de área privativa, 48400.00 de área do terreno",
                      "171.43 de área privativa, 0.00 de área do terreno")
    _, itens = coletar(conteudo)
    item = itens["caixa-10000001"]
    assert item.area_ha is None and item.area_texto is None
    assert enriquecer(item, AGORA).area_ha is None


def test_lista_velha_e_recusada():
    with pytest.raises(ErroListaCaixa, match="desatualizada"):
        coletar(amostra(), datetime(2027, 1, 8, 8, 0, tzinfo=BRT))  # 11 dias


def test_lista_no_limite_passa_com_aviso():
    fonte, itens = coletar(amostra(), datetime(2027, 1, 7, 8, 0, tzinfo=BRT))  # 10 dias
    assert itens and "há 10 dias" in fonte.aviso


def test_data_no_futuro_e_recusada():
    with pytest.raises(ErroListaCaixa, match="futuro"):
        coletar(amostra(), datetime(2026, 12, 20, 8, 0, tzinfo=BRT))


@pytest.mark.parametrize("conteudo", [
    b"<!DOCTYPE html><html><body>Radware Bot Manager</body></html>" + b" " * 600,
    b"",
    b"404: Not Found",
])
def test_resposta_que_nao_e_csv(conteudo):
    with pytest.raises(ErroListaCaixa):
        ler_lista(conteudo)


@pytest.mark.parametrize("antigo,novo", [
    ("Data de geração:;28/12/2026", "Data de geração:;"),
    ("28/12/2026", "31/02/2026"),
    ("Lista de Imóveis", "Relação de Bens"),
    (";Financiamento;", ";Coluna Nova;"),
    (";Financiamento;", ";"),
])
def test_estrutura_alterada_e_recusada(antigo, novo):
    with pytest.raises(ErroListaCaixa):
        ler_lista(trocar(antigo, novo))


def test_uma_linha_ruim_e_descartada_e_contada():
    fonte, itens = coletar(trocar("ESTRADA  MUNICIPAL INVENTADA", "ESTRADA; QUEBRADA"))
    assert "caixa-10000001" not in itens and len(itens) == 4
    assert fonte.ignorados == 1 and "descartada" in fonte.aviso


def test_link_que_nao_confere_descarta_a_linha():
    _, itens = coletar(trocar(LINK + "10000001", "https://exemplo.invalid/?hdnimovel=10000001"))
    assert "caixa-10000001" not in itens


def test_muitas_linhas_ruins_recusam_o_arquivo():
    conteudo = amostra().replace(b";SP ;", b";RJ ;", 3)
    with pytest.raises(ErroListaCaixa, match="fora do padrão"):
        ler_lista(conteudo)


def test_crlf_e_utf8_tambem_sao_aceitos():
    texto = amostra().decode("cp1252")
    assert len(ler_lista(texto.replace("\n", "\r\n").encode("cp1252")).linhas) == 9
    assert len(ler_lista(texto.encode("utf-8")).linhas) == 9


def test_valor_ilegivel_fica_vazio():
    _, itens = coletar(trocar(";300.000,00;", ";consulte;"))
    assert itens["caixa-10000001"].pracas[0].lance_min is None


def test_falha_de_rede_sobe_para_quem_chamou():
    with pytest.raises(ErroDeRede):
        list(CaixaEspelho().coletar(ClienteFalso()))


@pytest.mark.skipif(not REAL.exists(), reason="amostra real privada ausente")
def test_arquivo_real():
    lista = ler_lista(REAL.read_bytes())
    assert 1000 <= len(lista.linhas) <= 10000
    assert lista.ignoradas == 0
    agora = datetime(lista.data_geracao.year, lista.data_geracao.month, lista.data_geracao.day,
                     23, 0, tzinfo=BRT)
    fonte, itens = coletar(REAL.read_bytes(), agora)
    assert 5 <= len(itens) <= 100
    assert fonte.ignorados == 0
    for item in itens.values():
        assert item.url.startswith(LINK)
        assert not item.titulo.startswith("Apartamento")
        assert item.pracas[0].data is None
    aceitos = [e for e in (enriquecer(i, agora) for i in itens.values()) if e]
    assert aceitos and all(e.ibge for e in aceitos)
