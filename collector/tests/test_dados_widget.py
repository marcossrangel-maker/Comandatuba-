"""tools/dados_widget.py: o resumo que o widget Android desenha."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest

_CAMINHO = Path(__file__).resolve().parents[2] / "tools" / "dados_widget.py"
_spec = importlib.util.spec_from_file_location("dados_widget", _CAMINHO)
ferramenta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ferramenta)

HOSTS = {"www.megaleiloes.com.br", "venda-imoveis.caixa.gov.br"}
AGORA = dt.datetime(2026, 12, 30, 9, 30, tzinfo=dt.timezone.utc)


def proximo(data, municipio="Atibaia", **extra):
    return {"proxima_data": data, "municipio": municipio, "tipo": "sitio", "dist_capital_km": 49.4,
            "lance_min": 1_650_000.0, "url": "https://www.megaleiloes.com.br/imoveis/x1", **extra}


def relatorio(proximos, **resumo):
    return {"gerado_em": "2026-12-30T06:20:00-03:00", "exemplo": False, "proximos": proximos,
            "resumo": {"novos_para_notificar": 4, **resumo}}


@pytest.mark.parametrize("valor, texto", [
    (180_366.06, "R$ 180 mil"), (1_653_526.22, "R$ 1,65 mi"), (17_882_802.7, "R$ 17,9 mi"), (1_500_000, "R$ 1,5 mi"),
    (999_600, "R$ 1 mi"), (2_300_000_000, "R$ 2,3 bi"), (950, "R$ 950"), (0, ""), (None, ""), (True, ""),
])
def test_dinheiro_curto(valor, texto):
    assert ferramenta.dinheiro(valor) == texto
    assert len(texto) <= ferramenta.LIMITES["lance"]


def test_local_com_distancia_quando_cabe():
    assert ferramenta.local("Morro Agudo", 346.2, 30) == "Morro Agudo · 346 km"
    assert ferramenta.local("São José do Rio Preto", 415, 30) == "São José do Rio Preto · 415 km"
    assert ferramenta.local("Santa Rita do Passa Quatro", 250, 30) == "Santa Rita do Passa Quatro"  # com a distância passaria de 30
    assert ferramenta.local("Vila · Bela", None, 30) == "Vila Bela"
    assert ferramenta.local("Município de nome muito mais comprido que o limite", 10, 30).endswith("…")
    assert len(ferramenta.local("Município de nome muito mais comprido que o limite", 10, 30)) <= 30


def test_link_so_https_de_site_permitido():
    ok = "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel=10000001"
    assert ferramenta.link_permitido(ok, HOSTS) == ok
    for ruim in ("http://www.megaleiloes.com.br/x", "https://www.frazaoleiloes.com.br/lote/1", "https://www.megaleiloes.com.br",
                 "https://www.megaleiloes.com.br/a b", "https://www.megaleiloes.com.br/" + "a" * 400, None, 7):
        assert ferramenta.link_permitido(ruim, HOSTS) == ""


def test_montar_conta_por_dia_e_respeita_limites():
    proximos = [proximo("2026-12-30T23:30:00-03:00", acompanhado=True), proximo("2027-01-04T16:00:00-03:00"),
                proximo("2027-01-04T10:00:00-03:00", url="https://www.frazaoleiloes.com.br/lote/9"),
                proximo("2027-01-13T10:00:00-03:00"), proximo("2027-01-20T10:00:00-03:00"),
                proximo("sem data"), {"proxima_data": "2027-01-05T10:00:00-03:00"}]
    dados = ferramenta.montar(relatorio(proximos), HOSTS, AGORA)
    assert dados["at"] == "2026-12-30T09:30:00Z" and dados["coleta"] == "2026-12-30T09:20:00Z"
    assert dados["dias"] == [1, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 1] and dados["novos"] == 4
    assert [i["quando"] for i in dados["itens"]] == [p["proxima_data"] for p in proximos[:5]]
    assert dados["itens"][0] == {"quando": "2026-12-30T23:30:00-03:00", "tipo": "Sítio", "local": "Atibaia · 49 km",
                                 "lance": "R$ 1,65 mi", "seguido": True, "link": "https://www.megaleiloes.com.br/imoveis/x1"}
    assert dados["itens"][2]["link"] == ""  # site fora da lista do widget: a linha fica sem toque
    assert ferramenta.medir(dados) == {"tipo": 5, "local": 15, "lance": 10}


def test_montar_primeira_coleta_e_contagem_informada():
    primeira = relatorio([proximo("2027-01-04T16:00:00-03:00")], carga_inicial=172)
    assert ferramenta.montar(primeira, HOSTS, AGORA)["novos"] == 0
    assert ferramenta.montar(primeira, HOSTS, AGORA, novos=3)["novos"] == 3
    assert ferramenta.montar(relatorio([]), HOSTS, AGORA, novos=-2)["novos"] == 0
    muitos = ferramenta.montar(relatorio([proximo("2027-01-04T16:00:00-03:00")] * 45), HOSTS, AGORA)
    assert len(muitos["itens"]) == 30 and muitos["dias"][5] == 45
    assert len(json.dumps(muitos, ensure_ascii=False).encode("utf-8")) <= ferramenta.MAX_BYTES
    with pytest.raises(ferramenta.Erro):
        ferramenta.montar({"proximos": []}, HOSTS, AGORA)


def test_linha_de_comando_grava_documento_e_recusa_dados_ficticios(tmp_path, capsys):
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "widget.json").write_text(json.dumps({"hosts": sorted(HOSTS)}), "utf-8")
    rel = tmp_path / "relatorio.json"
    rel.write_text(json.dumps(relatorio([proximo("2027-01-04T16:00:00-03:00")])), "utf-8")
    argumentos = ["--relatorio", str(rel), "--widget", str(tmp_path / "w"), "--saida", str(tmp_path / "s" / "data.json"),
                  "--documento", str(tmp_path / "s" / "doc.json"), "--agora", "2026-12-30T06:30:00-03:00"]
    assert ferramenta.main(argumentos) == 0
    dados = json.loads((tmp_path / "s" / "data.json").read_text("utf-8"))
    assert json.loads((tmp_path / "s" / "doc.json").read_text("utf-8")) == {"versao": "2026-12-30T09:20:00Z", "widget": dados}
    assert "1 na lista" in capsys.readouterr().out
    rel.write_text(json.dumps({**relatorio([]), "exemplo": True}), "utf-8")
    assert ferramenta.main(argumentos) == 1
    assert "fictícios" in capsys.readouterr().err
    assert ferramenta.main([*argumentos[:-1], "2026-12-30T06:30:00"]) == 1  # sem fuso


def test_montar_usa_a_data_de_outro_anuncio_quando_ela_vem_antes():
    outro = {"data": "2027-01-02T10:00:00-03:00", "fonte": "Mega Leilões", "lance_min": 900_000.0,
             "url": "https://www.megaleiloes.com.br/imoveis/y2"}
    dados = ferramenta.montar(relatorio([proximo("2027-01-10T10:00:00-03:00", data_divergente=outro)]), HOSTS, AGORA)
    (item,) = dados["itens"]
    assert (item["quando"], item["lance"], item["link"]) == (outro["data"], "R$ 900 mil", outro["url"])
    assert dados["dias"][3] == 1 and sum(dados["dias"]) == 1
    assert set(item) == {"quando", "tipo", "local", "lance", "seguido", "link"}
    # sem lance no outro anúncio e site fora da lista: valem o lance e o endereço do principal
    outro = {**outro, "lance_min": None, "url": "https://www.superbid.net/oferta/x"}
    (item,) = ferramenta.montar(relatorio([proximo("2027-01-10T10:00:00-03:00", data_divergente=outro)]),
                                HOSTS, AGORA)["itens"]
    assert (item["lance"], item["link"]) == ("R$ 1,65 mi", "https://www.megaleiloes.com.br/imoveis/x1")
