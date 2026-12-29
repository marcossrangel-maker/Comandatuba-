"""Testes do feed compacto e da regra da próxima praça."""
import json
from datetime import datetime

from garimpo.feed import lance_vigente, montar_feed, proxima_praca, serializar
from garimpo.modelo import BRT, Imovel, Praca

AGORA = datetime(2026, 12, 29, 7, 0, tzinfo=BRT)


def im(n, data="2027-01-15T14:00:00-03:00", **kw):
    base = dict(id=f"f-{n}", fonte="f", url=f"https://f.test/{n}", titulo="Sítio", tipo="sitio",
                municipio="Atibaia", dist_capital_km=49, area_ha=12.1, avaliacao=1500000.0,
                modalidade="judicial", nota=82, primeira_vez="2026-12-28",
                pracas=[Praca(1, "2026-12-01T14:00:00-03:00", 1500000.0), Praca(2, data, 750000.0)])
    base.update(kw)
    return Imovel(**base)


def test_formato_do_contrato():
    feed = montar_feed([im(1)], AGORA)
    assert feed == {"g": "2026-12-29T07:00:00-03:00", "n": 1, "ex": False, "itens": [{
        "i": "f-1", "t": "sitio", "m": "Atibaia", "k": 49, "a": 12.1, "l": 750000.0,
        "v": 1500000.0, "d": "2027-01-15T14:00:00-03:00", "p": 2, "o": "j", "s": 82,
        "x": "2026-12-28", "u": "https://f.test/1"}]}
    assert montar_feed([], AGORA, exemplo=True)["ex"] is True


def test_so_abertos_ordenados_por_data():
    lista = [
        im("tarde", data="2027-03-01T10:00:00-03:00"),
        im("sem-praca", pracas=[], lance_min=10.0, modalidade="venda_direta"),
        im("cedo", data="2027-01-02T10:00:00-03:00"),
        im("passado", data="2026-12-20T10:00:00-03:00"),
        im("suspenso", status="suspenso"),
        im("removido", status="removido"),
    ]
    feed = montar_feed(lista, AGORA)
    assert [x["i"] for x in feed["itens"]] == ["f-cedo", "f-tarde", "f-sem-praca"]
    ultimo = feed["itens"][-1]
    assert (ultimo["d"], ultimo["p"], ultimo["l"], ultimo["o"]) == (None, None, 10.0, "v")


def test_regra_da_proxima_praca():
    pracas = [Praca(1, "2026-12-01T10:00:00-03:00", 100.0), Praca(3, None, None),
              Praca(2, None, 60.0)]
    assert proxima_praca(pracas, AGORA).n == 2
    assert proxima_praca(pracas[:1], AGORA) is None
    imovel = im(1, pracas=[Praca(1, "2027-01-01T10:00:00-03:00", None),
                           Praca(2, "2027-02-01T10:00:00-03:00", 60.0)])
    assert lance_vigente(imovel, AGORA) == 60.0


def test_limite_de_bytes_corta_as_menores_notas():
    lista = [im(n, nota=n) for n in range(100)] + [im("sem", nota=None)]
    completo = montar_feed(lista, AGORA)
    assert len(completo["itens"]) == 101
    feed = montar_feed(lista, AGORA, limite_bytes=3000)
    assert len(serializar(feed).encode("utf-8")) <= 3000
    notas = sorted(x["s"] for x in feed["itens"])
    assert notas == list(range(100 - len(notas), 100))
    assert feed["n"] == 101
    # cabe o máximo possível: mais um item estouraria
    assert len(serializar(feed).encode()) + len(serializar(completo["itens"][0]).encode()) > 3000
    assert json.loads(serializar(feed)) == feed
