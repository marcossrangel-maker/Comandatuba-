"""Testes do adaptador do radar Oak, sem acesso à rede."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from garimpo.enriquecer import enriquecer
from garimpo.fontes.radar_oak import URL_RADAR, ErroRadarOak, RadarOak, extrair_dados
from garimpo.modelo import BRT
from garimpo.rede import ClienteFalso, ErroDeRede

PASTA = Path(__file__).resolve().parent
AMOSTRA = PASTA / "amostras" / "radar_oak" / "index.html"
REAL = PASTA / "amostras_reais" / "oak" / "index.html"
AGORA = datetime(2026, 12, 29, 8, 0, tzinfo=BRT)


def amostra() -> str:
    return AMOSTRA.read_text(encoding="utf-8")


def alterar(mudanca) -> str:
    """Aplica ``mudanca`` ao objeto D da amostra e devolve a página refeita."""
    html = amostra()
    inicio = html.index("const D = ") + len("const D = ")
    fim = html.index(";\nconst C = ")
    dados = json.loads(html[inicio:fim])
    mudanca(dados)
    return html[:inicio] + json.dumps(dados, ensure_ascii=False) + html[fim:]


def coletar(html, agora: datetime = AGORA):
    fonte = RadarOak(relogio=lambda: agora)
    itens = list(fonte.coletar(ClienteFalso({URL_RADAR: html})))
    return fonte, {i.url.rsplit("/", 1)[-1]: i for i in itens}


def test_extrai_dados_com_chaves_e_aspas_dentro_das_strings():
    colunas, dados = extrair_dados(amostra())
    assert len(colunas) == 29 and colunas[0] == "fonte" and colunas[-1] == "mun"
    assert len(dados["imoveis"]) == 11
    assert '"Exemplo" {A}' in dados["imoveis"][0][2]


def test_triagem():
    fonte, itens = coletar(amostra())
    # Ficam de fora: Caixa, outra UF, apartamento e casa pequena. O par repetido vira um.
    assert sorted(itens) == [
        "1", "ficticio-5", "ficticio-6", "lote-ficticio-1", "lote-ficticio-3", "lote-ficticio-4",
    ]
    assert fonte.aviso is None and fonte.ignorados == 0
    assert len({i.id for i in itens.values()}) == 6


def test_campos_do_imovel_judicial():
    _, itens = coletar(amostra())
    item = itens["lote-ficticio-1"]
    assert item.fonte == "radar-oak" and item.id.startswith("radar-oak-mega-")
    assert item.url == "https://www.megaleiloes.com.br/imoveis/lote-ficticio-1"
    assert item.categoria_fonte == "Rural" and item.leiloeiro == "Mega Leilões"
    assert item.modalidade == "judicial"
    assert item.avaliacao == 2_000_000.0
    assert [(p.n, p.data, p.lance_min) for p in item.pracas] == [
        (1, "2027-02-05T15:00:00-03:00", 2_000_000.0),
        (2, "2027-03-02T15:00:00-03:00", 1_000_000.0),
    ]
    assert item.area_ha == 12.0
    assert item.aceita_parcelamento is True and item.aceita_financiamento is False
    assert item.ocupacao == "ocupado"
    assert [d.tipo for d in item.docs] == ["edital"]
    assert "até 30 parcelas, entrada de 25%" in item.descricao


def test_anuncios_repetidos_sao_reunidos():
    _, itens = coletar(amostra())
    item = itens["1"]
    assert item.url.endswith("/999999/1")
    assert item.outras_fontes == [
        {"fonte": "radar-oak", "url": "https://www.leiloesjudiciais.com.br/lote/999999/2"}]
    assert "Há mais 1 anúncio" in item.descricao
    assert item.leiloeiro is None and item.origem == "1ª VARA FICTÍCIA DE EXEMPLO"
    assert item.area_ha == pytest.approx(13.911, abs=0.001)


def test_area_com_separador_de_milhar_errado():
    _, itens = coletar(amostra())
    # O título corrige a coluna "139.11"; sem título legível, a área fica vazia.
    assert itens["lote-ficticio-3"].area_ha == pytest.approx(13.9113)
    assert itens["lote-ficticio-4"].area_ha is None


def test_sem_data_e_sem_preco():
    _, itens = coletar(amostra())
    direta = itens["ficticio-5"]
    assert direta.modalidade == "venda_direta" and direta.ocupacao == "desocupado"
    assert [(p.n, p.data, p.lance_min) for p in direta.pracas] == [(1, None, 900_000.0)]
    assert direta.avaliacao is None and direta.area_ha == 3.0
    terreno = itens["ficticio-6"]
    assert terreno.pracas == [] and terreno.lance_min is None and terreno.area_ha == 0.6


def test_passa_pelo_enriquecimento():
    _, itens = coletar(amostra())
    imovel = enriquecer(itens["lote-ficticio-1"], AGORA)
    assert imovel is not None and imovel.municipio == "Severínia"
    assert imovel.status == "aberto" and imovel.lance_min == 2_000_000.0


def test_aceita_bytes_como_vem_da_rede():
    _, itens = coletar(AMOSTRA.read_bytes())
    assert len(itens) == 6


def test_aviso_quando_os_dados_envelhecem():
    fonte, itens = coletar(amostra(), datetime(2027, 1, 10, 8, 0, tzinfo=BRT))
    assert itens and "há 13 dias" in fonte.aviso


def test_dados_velhos_demais_sao_recusados():
    with pytest.raises(ErroRadarOak, match="desatualizados"):
        coletar(amostra(), datetime(2027, 2, 1, 8, 0, tzinfo=BRT))


def test_sem_gerado_em_usa_o_visto_mais_recente():
    html = alterar(lambda d: d.pop("gerado_em"))
    fonte, _ = coletar(html, datetime(2027, 1, 2, 8, 0, tzinfo=BRT))
    assert "há 13 dias" in fonte.aviso


@pytest.mark.parametrize("antigo,novo", [
    ('"minimo",', '"piso",'),          # coluna desconhecida
    ('"minimo",', ""),                 # coluna ausente
    ('"minimo",', '"minimo","nova",'),  # coluna a mais
    ("const C = [", "const COLUNAS = ["),
    ("const D = ", "const DADOS = "),
])
def test_formato_alterado_falha_com_clareza(antigo, novo):
    html = amostra()
    assert antigo in html
    with pytest.raises(ErroRadarOak):
        coletar(html.replace(antigo, novo, 1))


def test_arquivo_truncado():
    html = amostra()
    with pytest.raises(ErroRadarOak, match="incompleto"):
        coletar(html[: html.index("lote-ficticio-3")])


def test_registro_ruim_e_descartado_e_contado():
    def estragar(dados):
        dados["imoveis"][0][11] = "2000000,00"      # avaliação fora do formato em centavos
        dados["imoveis"].append(["linha", "curta"])

    fonte, itens = coletar(alterar(estragar))
    assert "lote-ficticio-1" not in itens and len(itens) == 5
    assert fonte.ignorados == 2 and "descartado" in fonte.aviso


def test_muitos_registros_ruins_sao_erro():
    def estragar(dados):
        dados["imoveis"] = [linha[:-1] for linha in dados["imoveis"]]

    with pytest.raises(ErroRadarOak, match="fora do padrão"):
        coletar(alterar(estragar))


def test_falha_de_rede_sobe_para_quem_chamou():
    with pytest.raises(ErroDeRede):
        list(RadarOak().coletar(ClienteFalso()))


@pytest.mark.skipif(not REAL.exists(), reason="amostra real privada ausente")
def test_arquivo_real():
    bruto = REAL.read_bytes()
    _, dados = extrair_dados(bruto.decode("utf-8"))
    agora = datetime.fromisoformat(dados["gerado_em"]).replace(tzinfo=BRT)
    fonte, _ = coletar(bruto, agora)
    itens = list(fonte.coletar(ClienteFalso({URL_RADAR: bruto})))
    assert 40 <= len(itens) <= 600
    assert fonte.ignorados == 0
    assert len({i.id for i in itens}) == len(itens)
    assert all(i.url.startswith("https://") and "caixa.gov.br" not in i.url for i in itens)
    assert not any(i.categoria_fonte == "Apartamento" for i in itens)
    aceitos = [e for e in (enriquecer(i, agora) for i in itens) if e]
    assert len(aceitos) >= 20 and all(e.ibge for e in aceitos)
    precos = [e.lance_min for e in aceitos if e.lance_min]
    assert precos and 1_000 < min(precos) and max(precos) < 2_000_000_000
