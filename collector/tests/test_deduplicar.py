"""Testes da deduplicação entre fontes."""
import itertools

from garimpo.deduplicar import deduplicar, normalizar_url
from garimpo.modelo import Documento, Imovel, Praca

PRIORIDADES = {"oficial": 10, "agregador": 80, "outro": 60}
PROCESSO = "1000000-00.2025.8.26.0100"
DATA = "2027-02-10T14:00:00-03:00"


def im(fonte, n="1", **kw):
    base = dict(id=f"{fonte}-{n}", fonte=fonte, url=f"https://{fonte}.test/lote/{n}",
                titulo=f"Sítio {fonte} {n}", ibge=3504107, municipio="Atibaia")
    base.update(kw)
    return Imovel(**base)


def praca(data=DATA, lance=100.0, n=1):
    return [Praca(n, data, lance)]


def ids(lista):
    return [i.id for i in lista]


def test_normalizar_url():
    assert normalizar_url(" HTTPS://Exemplo.TEST/A/b/ ") == "https://exemplo.test/A/b"
    assert normalizar_url("https://x.test/a?i=1") != normalizar_url("https://x.test/a?i=2")
    assert normalizar_url(None) == ""


def test_regra_0_mesma_url():
    a = im("oficial", url="https://Leiloes.test/lote/9/")
    b = im("agregador", url="https://leiloes.test/lote/9", ibge=None)
    assert ids(deduplicar([b, a], PRIORIDADES)) == ["oficial-1"]
    assert len(deduplicar([im("oficial", url=""), im("agregador", url="")], PRIORIDADES)) == 2


def test_regra_a_processo_e_matricula():
    a = im("oficial", processo=PROCESSO, matricula="12.345", ibge=None)
    b = im("agregador", processo=PROCESSO, matricula="12345", ibge=None)
    assert len(deduplicar([a, b], PRIORIDADES)) == 1


def test_regra_b_matricula_e_municipio():
    a = im("oficial", matricula="555")
    assert len(deduplicar([a, im("agregador", matricula="555")], PRIORIDADES)) == 1
    assert len(deduplicar([a, im("agregador", matricula="555", ibge=3550308)], PRIORIDADES)) == 2
    assert len(deduplicar([im("oficial", matricula="555", cartorio="1º RI de Campinas"),
                           im("agregador", matricula="555", cartorio="2º RI de Campinas")],
                          PRIORIDADES)) == 2


def test_regra_c_processo_municipio_area_data():
    a = im("oficial", processo=PROCESSO, area_ha=10.0, pracas=praca())
    perto = im("agregador", processo=PROCESSO, area_ha=10.19,
               pracas=praca("2027-02-11T10:00:00-03:00"))
    assert len(deduplicar([a, perto], PRIORIDADES)) == 1
    for diferente in (
        dict(area_ha=10.5, pracas=praca()),
        dict(area_ha=None, pracas=praca()),
        dict(area_ha=10.0, pracas=praca("2027-02-13T14:00:00-03:00")),
        dict(area_ha=10.0, pracas=praca(), ibge=3550308),
    ):
        b = im("agregador", processo=PROCESSO, **diferente)
        assert len(deduplicar([a, b], PRIORIDADES)) == 2, diferente
    sem_area = [im("oficial", processo=PROCESSO), im("agregador", processo=PROCESSO)]
    assert len(deduplicar(sem_area, PRIORIDADES)) == 1


def test_regra_d_area_avaliacao_data():
    dados = dict(area_ha=10.0, avaliacao=500000.0, pracas=praca())
    a = im("oficial", **dados)
    assert len(deduplicar([a, im("agregador", **{**dados, "area_ha": 10.05,
                                                  "avaliacao": 500000.9})], PRIORIDADES)) == 1
    for mudanca in (dict(area_ha=10.2), dict(area_ha=None), dict(avaliacao=500002.0),
                    dict(avaliacao=None), dict(ibge=None),
                    dict(pracas=praca("2027-03-01T14:00:00-03:00")), dict(pracas=[])):
        b = im("agregador", **{**dados, **mudanca})
        assert len(deduplicar([a, b], PRIORIDADES)) == 2, mudanca


def test_lotes_distintos_nao_se_juntam():
    dados = dict(processo=PROCESSO, area_ha=2.0, avaliacao=90000.0, pracas=praca())
    # dois lotes iguais na mesma fonte
    assert len(deduplicar([im("oficial", "1", **dados), im("oficial", "2", **dados)],
                          PRIORIDADES)) == 2
    # matrículas diferentes em fontes diferentes
    assert len(deduplicar([im("oficial", matricula="1", **dados),
                           im("agregador", matricula="2", **dados)], PRIORIDADES)) == 2
    # agregador sem matrícula é ambíguo entre dois lotes: fica separado
    tres = [im("oficial", "1", matricula="1", **dados), im("oficial", "2", matricula="2", **dados),
            im("agregador", **dados)]
    assert len(deduplicar(tres, PRIORIDADES)) == 3
    # ambíguo entre dois lotes sem matrícula, listados nas duas fontes
    quatro = [im(f, n, **dados) for f in ("oficial", "agregador") for n in "12"]
    assert len(deduplicar(quatro, PRIORIDADES)) == 4


def test_fusao_prioridade_completa_campos_e_outras_fontes():
    principal = im("oficial", pracas=[], matricula="777", sinais=["ocupado"], nota=60,
                   nota_fatores=[{"fator": "ocupado", "pontos": -8, "texto": "ocupado"}],
                   fotos=["https://a.test/1.jpg"],
                   docs=[Documento("edital", "https://a.test/edital.pdf")])
    outro = im("agregador", matricula="777", cartorio="1º RI", area_ha=4.0, area_texto="4 ha",
               avaliacao=200000.0, pracas=praca(lance=100000.0), lance_min=100000.0,
               proxima_data=DATA, descricao="Com nascente", sinais=["fracao_ideal"], nota=20,
               nota_fatores=[{"fator": "fracao_ideal", "pontos": -30, "texto": "parte ideal"}],
               lat=-23.1, lon=-46.5, geo_precisao="municipio",
               fotos=["https://a.test/1.jpg", "fotos/agregador-1.webp"],
               docs=[Documento("edital", "https://a.test/edital.pdf"),
                     Documento("matricula", "https://b.test/m.pdf")])
    antes = outro.para_dict()
    (r,) = deduplicar([outro, principal], PRIORIDADES)
    assert (r.id, r.fonte, r.url, r.titulo) == (
        "oficial-1", "oficial", "https://oficial.test/lote/1", "Sítio oficial 1")
    assert (r.area_ha, r.area_texto, r.cartorio, r.descricao) == (4.0, "4 ha", "1º RI",
                                                                  "Com nascente")
    assert (r.lat, r.geo_precisao, r.proxima_data) == (-23.1, "municipio", DATA)
    assert (r.lance_min, r.desagio_pct, r.preco_ha) == (100000.0, 50, 25000.0)
    assert r.fotos == ["https://a.test/1.jpg", "fotos/agregador-1.webp"]
    assert [d.tipo for d in r.docs] == ["edital", "matricula"]
    # nenhum alerta se perde, e a nota acompanha o alerta novo
    assert r.sinais == ["fracao_ideal", "ocupado"] and r.nota == 20
    assert r.outras_fontes == [{"fonte": "agregador", "url": "https://agregador.test/lote/1",
                                "id": "agregador-1"}]
    assert outro.para_dict() == antes and principal.area_ha is None  # entrada intacta


def test_fusao_herda_preco_de_venda_sem_pracas():
    a = im("oficial", matricula="3", area_ha=2.0)
    b = im("agregador", matricula="3", lance_min=80000.0, avaliacao=100000.0)
    (r,) = deduplicar([a, b], PRIORIDADES)
    assert (r.lance_min, r.desagio_pct, r.preco_ha) == (80000.0, 20, 40000.0)


def test_empate_de_prioridade_vai_para_o_mais_completo_e_depois_o_id():
    pobre = im("x", matricula="1")
    rico = im("y", matricula="1", descricao="d", area_ha=1.0)
    assert deduplicar([pobre, rico], {})[0].id == "y-1"
    assert deduplicar([im("y", matricula="1"), im("x", matricula="1")], {})[0].id == "x-1"


def test_determinismo_em_qualquer_ordem():
    dados = dict(processo=PROCESSO, area_ha=2.0, avaliacao=90000.0, pracas=praca())
    lista = [
        im("oficial", "1", matricula="1", **dados),
        im("agregador", "1", matricula="1", **dados),
        im("outro", "1", **dados),
        im("oficial", "2", matricula="2", ibge=3550308),
        im("agregador", "2", url="https://oficial.test/lote/2"),
        im("agregador", "3"),
    ]
    esperado = [i.para_dict() for i in deduplicar(lista, PRIORIDADES)]
    assert len(esperado) == 3
    for ordem in itertools.permutations(lista):
        assert [i.para_dict() for i in deduplicar(list(ordem), PRIORIDADES)] == esperado


def _registro(ident, fonte, url, **campos):
    return Imovel(id=ident, fonte=fonte, url=url, titulo="Gleba em Pindamonhangaba", **campos)


def test_url_da_caixa_ignora_zeros_a_esquerda():
    base = "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel="
    a = _registro("caixa-10300975", "caixa", base + "10300975")
    b = _registro("ld-caixa-0000010300975", "agregador", base + "0000010300975")
    c = _registro("caixa-103", "caixa", base + "103")
    assert len(deduplicar([a, b, c], {})) == 2


def test_une_pela_url_de_uma_copia_reunida_pelo_adaptador():
    a = _registro("a-1", "radar", "https://x.invalid/lote/1",
                  outras_fontes=[{"fonte": "radar", "url": "https://x.invalid/lote/2"}])
    b = _registro("b-2", "agregador", "https://x.invalid/lote/2")
    assert len(deduplicar([a, b], {})) == 1


def test_praca_sem_data_recebe_a_data_do_outro_anuncio_com_o_mesmo_valor():
    url = "https://x.invalid/lote/9"
    data = "2027-01-08T10:00:00-03:00"
    lista = _registro("caixa-9", "caixa", url, pracas=[Praca(1, None, 500.0)], lance_min=500.0)
    datado = _registro("ag-9", "agregador", url, pracas=[Praca(0, data, 500.0)], lance_min=500.0,
                       proxima_data=data)
    (unido,) = deduplicar([lista, datado], {"caixa": 1})
    assert unido.id == "caixa-9" and unido.proxima_data == data and unido.pracas == [Praca(0, data, 500.0)]

    datado.pracas, datado.lance_min = [Praca(0, data, 400.0)], 400.0
    (unido,) = deduplicar([lista, datado], {"caixa": 1})
    assert unido.proxima_data is None and unido.lance_min == 500.0  # valores diferentes: não mistura
