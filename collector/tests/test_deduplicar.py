"""Testes da deduplicação entre fontes."""
import itertools

import pytest

from garimpo.deduplicar import deduplicar, normalizar_url, site_da_url, site_do_anuncio
from garimpo.modelo import Documento, Imovel, Praca

PRIORIDADES = {"oficial": 10, "agregador": 80, "outro": 60}
PROCESSO = "1000000-00.2025.8.26.0100"
OUTRO_PROCESSO = "2000000-00.2025.8.26.0100"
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
    # o outro anúncio fica ligado, com o lance e a data que ele mostra
    assert r.outras_fontes == [{"fonte": "agregador", "url": "https://agregador.test/lote/1",
                                "id": "agregador-1", "lance_min": 100000.0,
                                "proxima_data": DATA}]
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
    return Imovel(id=ident, fonte=fonte, url=url, titulo="Gleba em Cidade Exemplo", **campos)


def test_url_da_caixa_ignora_zeros_a_esquerda():
    base = "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel="
    a = _registro("caixa-90000975", "caixa", base + "90000975")
    b = _registro("ld-caixa-0000090000975", "agregador", base + "0000090000975")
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


# ----- mesma fonte e mesma matrícula ------------------------------------------

def test_mesma_fonte_nao_se_une_por_semelhanca():
    a = im("oficial", "1", processo=PROCESSO, area_ha=10.0, avaliacao=500000.0,
           pracas=praca(), proxima_data=DATA)
    b = im("oficial", "2", processo=PROCESSO, area_ha=10.0, avaliacao=500000.0,
           pracas=praca(), proxima_data=DATA)
    assert ids(deduplicar([a, b], PRIORIDADES)) == ["oficial-1", "oficial-2"]
    mesma_url = im("oficial", "2", url="https://OFICIAL.test/lote/1/")
    assert len(deduplicar([a, mesma_url], PRIORIDADES)) == 1


def test_terceira_fonte_nao_junta_dois_lotes_da_mesma_fonte():
    x1, x2 = im("oficial", "1", matricula="555"), im("oficial", "2", matricula="555")
    y = im("agregador", matricula="555")
    # não dá para saber a qual dos dois lotes o anúncio de fora se refere: fica só
    assert len(deduplicar([x1, x2, y], PRIORIDADES)) == 3
    # com os valores desmentindo um dos lotes, o outro é o par
    lotes = [im("oficial", "1", matricula="555", lance_min=100.0),
             im("oficial", "2", matricula="555", lance_min=200.0),
             im("agregador", matricula="555", lance_min=200.0)]
    saida = deduplicar(lotes, PRIORIDADES)
    assert ids(saida) == ["oficial-1", "oficial-2"]
    assert [o["id"] for o in saida[1].outras_fontes] == ["agregador-1"]


def test_url_citada_como_replica_une_salvo_matricula_ou_processo_divergentes():
    # quem cita uma URL declara que é o mesmo anúncio repetido: os três viram um cartão
    x1, x2 = im("oficial", "1"), im("oficial", "2")
    radar = im("outro", url=x1.url, outras_fontes=[{"fonte": "outro", "url": x2.url}])
    for ordem in itertools.permutations([x1, x2, radar]):
        (unido,) = deduplicar(list(ordem), PRIORIDADES)
        assert unido.id == "oficial-1"
        assert {o.get("id") for o in unido.outras_fontes} == {"oficial-2", "outro-1"}
    # matrícula (ou processo) diferente desmente a citação: o lote citado continua separado
    for campo, um, outro in (("matricula", "1", "2"),
                             ("processo", PROCESSO, "2000000-00.2025.8.26.0100")):
        y1, y2 = im("oficial", "1", **{campo: um}), im("oficial", "2", **{campo: outro})
        for ordem in itertools.permutations([y1, y2, radar]):
            assert ids(deduplicar(list(ordem), PRIORIDADES)) == ["oficial-1", "oficial-2"], campo


def test_url_citada_dentro_da_mesma_fonte_une():
    a = im("outro", "1", outras_fontes=[{"fonte": "outro", "url": "https://outro.test/lote/2"}])
    assert len(deduplicar([a, im("outro", "2")], PRIORIDADES)) == 1


@pytest.mark.parametrize("a,b,sem_processo,mesmo_processo", [
    (dict(lance_min=100.0), dict(lance_min=98.0), True, True),    # 2%: ainda é o mesmo
    # sem valor em comum: só o processo em comum garante que é a mesma venda
    (dict(lance_min=100.0), dict(lance_min=97.9), False, True),
    (dict(lance_min=100.0), dict(lance_min=None), True, True),
    (dict(area_ha=10.0), dict(area_ha=9.5), True, True),          # 5%
    (dict(area_ha=10.0), dict(area_ha=9.4), False, False),
    (dict(area_ha=10.0), dict(area_ha=None), True, True),
    (dict(lance_min=100.0, area_ha=10.0), dict(lance_min=100.0, area_ha=2.0), False, False),
    # um site mostra a 1ª praça pelo valor da avaliação e o outro só a 2ª: há valor em comum
    (dict(lance_min=1900.0, avaliacao=1900.0, pracas=[Praca(1, None, 1900.0), Praca(2, None, 950.0)]),
     dict(lance_min=950.0, avaliacao=1900.0), True, True),
    (dict(lance_min=15000.0, avaliacao=15000.0), dict(lance_min=4500.0), False, True),
])
def test_matricula_entre_sites_exige_valores_compativeis(a, b, sem_processo, mesmo_processo):
    for processo, funde in ((None, sem_processo), (PROCESSO, mesmo_processo)):  # regras b e a
        par = [im("oficial", matricula="555", processo=processo, **a),
               im("agregador", matricula="555", processo=processo, **b)]
        assert len(deduplicar(par, PRIORIDADES)) == (1 if funde else 2), processo


def test_mesma_matricula_em_processos_e_datas_diferentes_sao_vendas_diferentes():
    dados = dict(matricula="555", area_ha=10.0, lance_min=100.0)
    outra = "2027-03-10T14:00:00-03:00"
    par = [im("oficial", processo=PROCESSO, pracas=praca(), proxima_data=DATA, **dados),
           im("agregador", processo=OUTRO_PROCESSO, pracas=praca(outra), proxima_data=outra, **dados)]
    saida = deduplicar(par, PRIORIDADES)
    assert ids(saida) == ["agregador-1", "oficial-1"]
    # continuam separados, mas um aponta para o outro
    assert [i.relacionados for i in saida] == [["oficial-1"], ["agregador-1"]]


def test_matricula_com_valores_incompativeis_so_se_une_no_mesmo_dia():
    a = im("oficial", lance_min=100.0, pracas=praca(lance=100.0), matricula="555", area_ha=10.0, proxima_data=DATA)
    dados = dict(lance_min=70.0, matricula="555", area_ha=10.0)
    sem_data = im("agregador", pracas=praca(None, 70.0), **dados)
    assert len(deduplicar([a, sem_data], PRIORIDADES)) == 2
    no_mesmo_dia = im("agregador", pracas=praca(lance=70.0), proxima_data=DATA, **dados)
    assert len(deduplicar([a, no_mesmo_dia], PRIORIDADES)) == 1  # regra h


def test_compatibilidade_vale_para_o_grupo_inteiro():
    trio = [im("oficial", matricula="555", lance_min=100.0),
            im("outro", matricula="555", lance_min=101.5),
            im("agregador", matricula="555", lance_min=103.0)]  # 3% acima do primeiro
    saida = deduplicar(trio, PRIORIDADES)
    for registro in saida:
        fontes = {registro.fonte} | {o["fonte"] for o in registro.outras_fontes}
        assert not {"oficial", "agregador"} <= fontes


# ----- duplicata evidente sem matrícula ---------------------------------------

def _evidente(fonte, n="1", **kw):
    """Sem matrícula, sem processo e sem praça em comum com data: só a regra e pode unir."""
    base = dict(area_ha=10.0, pracas=[Praca(1, None, 300000.0)], proxima_data=DATA)
    base.update(kw)
    return im(fonte, n, **base)


def test_regra_e_pelo_lance_da_primeira_praca_ou_pela_avaliacao():
    a, b = _evidente("oficial"), _evidente("agregador", area_ha=10.05,
                                           proxima_data="2027-02-10T09:00:00-03:00")
    assert len(deduplicar([a, b], PRIORIDADES)) == 1
    sem_praca = dict(pracas=[], avaliacao=500000.0)
    assert len(deduplicar([_evidente("oficial", **sem_praca),
                           _evidente("agregador", **sem_praca)], PRIORIDADES)) == 1


@pytest.mark.parametrize("mudanca", [
    dict(ibge=3550308),
    dict(ibge=None),
    dict(area_ha=10.06),                                      # mais de 0,5%
    dict(area_ha=None),
    dict(pracas=[Praca(1, None, 300000.01)]),                 # um centavo
    dict(pracas=[Praca(2, None, 300000.0)]),                  # não é a primeira praça
    dict(pracas=[]),
    dict(proxima_data="2027-02-11T14:00:00-03:00"),
    dict(proxima_data=None),
])
def test_regra_e_falta_um_dos_quatro(mudanca):
    par = [_evidente("oficial"), _evidente("agregador", **mudanca)]
    assert len(deduplicar(par, PRIORIDADES)) == 2


def test_regra_e_respeita_fonte_matricula_processo_e_ambiguidade():
    assert len(deduplicar([_evidente("oficial", "1"), _evidente("oficial", "2")],
                          PRIORIDADES)) == 2
    for campo, um, outro in (("matricula", "1", "2"),
                             ("processo", PROCESSO, "2000000-00.2025.8.26.0100")):
        par = [_evidente("oficial", **{campo: um}), _evidente("agregador", **{campo: outro})]
        assert len(deduplicar(par, PRIORIDADES)) == 2, campo
    dois_lotes = [_evidente("oficial", "1"), _evidente("oficial", "2"), _evidente("agregador")]
    assert len(deduplicar(dois_lotes, PRIORIDADES)) == 3


# ----- site do anúncio, réplicas e regras f e g -------------------------------

def test_site_do_anuncio_e_o_host_sem_www():
    assert site_da_url("https://WWW.Exemplo.test:443/lote/1") == "exemplo.test"
    assert site_da_url("") == "" and site_da_url(None) == ""
    assert site_do_anuncio(im("oficial")) == "oficial.test"
    assert site_do_anuncio(im("oficial", url="")) == "fonte:oficial"


def _replica(n, fonte="agregador", **kw):
    """Anúncios do site rede.test recebidos por um agregador."""
    base = dict(url=f"https://www.rede.test/lote/{n}", titulo="Sítio c/ 13,91 hectares",
                processo=PROCESSO, matricula="10.901", area_ha=13.911, avaliacao=15000000.0,
                lance_min=4500000.0, pracas=praca(lance=4500000.0), proxima_data=DATA)
    base.update(kw)
    return im(fonte, str(n), **base)


def test_replicas_no_mesmo_site_viram_um_cartao():
    replicas = [_replica(n) for n in range(1, 12)]
    for ordem in (replicas, replicas[::-1]):
        (unido,) = deduplicar(list(ordem), PRIORIDADES)
        assert unido.id == "agregador-1" and len(unido.outras_fontes) == 10


@pytest.mark.parametrize("mudanca", [
    dict(titulo="Sítio c/ 13,91 hectares - Lote 2"),          # o mesmo agregador deu outro título
    dict(pracas=praca(data="2027-02-11T14:00:00-03:00", lance=4500000.0)),
    dict(area_ha=14.2),
    dict(area_ha=None),
    dict(matricula="10.356"),
    dict(ibge=3550308),
])
def test_no_mesmo_site_a_diferenca_no_imovel_ou_na_data_separa_os_lotes(mudanca):
    assert len(deduplicar([_replica(1), _replica(2, **mudanca)], PRIORIDADES)) == 2


@pytest.mark.parametrize("mudanca", [
    dict(lance_min=4500000.01),
    dict(pracas=praca(lance=4000000.0)),
    dict(avaliacao=14000000.0),
    dict(processo="2000000-00.2025.8.26.0100"),
])
def test_no_mesmo_site_sem_matricula_o_preco_ou_o_processo_ainda_separam(mudanca):
    """A regra h só vale com a matrícula: sem ela, qualquer diferença mantém os lotes separados."""
    assert len(deduplicar([_replica(1), _replica(2, **mudanca)], PRIORIDADES)) == 1
    a, b = _replica(1, matricula=None), _replica(2, matricula=None, **mudanca)
    assert len(deduplicar([a, b], PRIORIDADES)) == 2


def test_replica_vista_por_agregadores_diferentes_precisa_da_area():
    outro = dict(fonte="outro", titulo="Sítio c/ 13,91 hectares - Jaguariúna/SP",
                 matricula=None, processo=None)
    assert len(deduplicar([_replica(1), _replica(2, **outro)], PRIORIDADES)) == 1
    sem_area = [_replica(1, area_ha=None), _replica(2, area_ha=None, **outro)]
    assert len(deduplicar(sem_area, PRIORIDADES)) == 2


def test_mesmo_site_com_preco_diferente_e_outra_venda_mesmo_com_a_mesma_matricula():
    # o mesmo imóvel anunciado de novo, com outro lance e outra data, no mesmo site
    primeiro = _replica(1, processo=None, lance_min=1599200.0, pracas=praca(lance=1599200.0))
    segundo = _replica(2, fonte="outro", processo=None, lance_min=1504800.0,
                       pracas=praca(data="2027-03-01T10:00:00-03:00", lance=1504800.0))
    saida = deduplicar([primeiro, segundo], PRIORIDADES)
    assert len(saida) == 2 and saida[0].relacionados == [saida[1].id]


def test_mesmo_processo_e_matricula_em_sites_diferentes_com_valores_diferentes():
    """Caso real: réplicas numa rede, 1ª praça em outro site e venda direta num terceiro."""
    replicas = [_replica(n) for n in range(1, 5)]
    primeira_praca = im("oficial", processo=PROCESSO, matricula="10901", avaliacao=15000000.0,
                        lance_min=15000000.0, pracas=praca(lance=15000000.0))
    terceiro = im("outro", processo=PROCESSO, matricula="10901", area_ha=13.9, lance_min=4500000.0)
    portal = im("portal", area_ha=13.911)  # linha de portal sem preço nem matrícula
    todos = replicas + [primeira_praca, terceiro, portal]
    for ordem in (todos, todos[::-1]):
        (unido,) = deduplicar(list(ordem), PRIORIDADES)
        assert unido.id == "oficial-1"
        sites = {site_da_url(o["url"]) for o in unido.outras_fontes}
        assert sites == {"rede.test", "outro.test", "portal.test"}
        do_terceiro = next(o for o in unido.outras_fontes if o["id"] == "outro-1")
        assert do_terceiro["lance_min"] == 4500000.0 and "proxima_data" not in do_terceiro


def test_regra_f_mesma_area_e_mesmo_lance_sem_data():
    a = im("oficial", area_ha=6.0759, lance_min=864000.0, pracas=praca(lance=864000.0),
           proxima_data=DATA, matricula="34.795")
    b = im("agregador", area_ha=6.0759, lance_min=864000.0)
    assert len(deduplicar([a, b], PRIORIDADES)) == 1
    for mudanca in (dict(lance_min=864000.01), dict(area_ha=6.2), dict(area_ha=None), dict(ibge=3550308)):
        outro = im("agregador", **{**dict(area_ha=6.0759, lance_min=864000.0), **mudanca})
        assert len(deduplicar([a, outro], PRIORIDADES)) == 2, mudanca


def test_regra_g_area_exata_so_vale_para_anuncio_sem_preco_e_area_precisa():
    com_preco = im("oficial", area_ha=13.911, lance_min=4500000.0)
    assert len(deduplicar([com_preco, im("portal", area_ha=13.9113)], PRIORIDADES)) == 1
    # área redonda não identifica imóvel nenhum
    assert len(deduplicar([im("oficial", area_ha=3.0, lance_min=5616000.0),
                           im("portal", area_ha=3.0)], PRIORIDADES)) == 2
    # os dois com preço (e preços diferentes): a área sozinha não basta
    assert len(deduplicar([com_preco, im("portal", area_ha=13.911, lance_min=900000.0)],
                          PRIORIDADES)) == 2
    # diferença acima de 0,05%
    assert len(deduplicar([com_preco, im("portal", area_ha=13.93)], PRIORIDADES)) == 2
    # ambíguo entre dois lotes do mesmo site: fica só
    dois = [im("oficial", "1", area_ha=13.911, lance_min=100.0),
            im("oficial", "2", area_ha=13.911, lance_min=200.0), im("portal", area_ha=13.911)]
    assert len(deduplicar(dois, PRIORIDADES)) == 3


def test_url_citada_que_tambem_e_anuncio_do_grupo_aparece_uma_vez():
    a = im("oficial", "1", outras_fontes=[{"fonte": "oficial", "url": "https://agregador.test/lote/1"},
                                          {"fonte": "oficial", "url": "https://fora.test/x"}])
    b = im("agregador", "1")
    (unido,) = deduplicar([a, b], PRIORIDADES)
    assert unido.outras_fontes == [
        {"fonte": "agregador", "url": "https://agregador.test/lote/1", "id": "agregador-1"},
        {"fonte": "oficial", "url": "https://fora.test/x"}]


def test_relacionados_ligam_registros_da_mesma_matricula_no_municipio():
    a = im("oficial", "1", matricula="13.901", lance_min=100.0)
    b = im("oficial", "2", matricula="13901", lance_min=200.0)
    outro_municipio = im("agregador", "3", matricula="13901", ibge=3550308, lance_min=300.0)
    outro_cartorio = im("outro", "4", matricula="13901", cartorio="2º RI", lance_min=400.0)
    a.cartorio = b.cartorio = "1º RI"
    sem = im("portal", "5")
    saida = {i.id: i for i in deduplicar([a, b, outro_municipio, outro_cartorio, sem], PRIORIDADES)}
    assert saida["oficial-1"].relacionados == ["oficial-2"]
    assert saida["oficial-2"].relacionados == ["oficial-1"]
    assert saida["agregador-3"].relacionados == [] and saida["outro-4"].relacionados == []
    assert saida["portal-5"].relacionados == []
    assert "relacionados" not in saida["portal-5"].para_dict()


# ----- regra h: o mesmo imóvel em lotes de processos diferentes ---------------

def _lote(n, fonte="agregador", **kw):
    """Lote de um leilão em que cada imóvel aparece duas vezes, uma por execução."""
    base = dict(url=f"https://www.rede.test/lote/{n}", titulo="Sítio com 7,2050 hectares",
                descricao=f"Os lotes 01 e 02 são iguais. Sítio com 7,2050 hectares, situado em Atibaia/SP. (Proc. {n}).",
                matricula="4.321", area_ha=7.205, avaliacao=500000.0, lance_min=400000.0,
                processo=PROCESSO, pracas=praca(lance=400000.0), proxima_data=DATA)
    base.update(kw)
    return im(fonte, str(n), **base)


def _par(**segundo):
    dados = dict(processo=OUTRO_PROCESSO, lance_min=395000.0, avaliacao=493750.0, pracas=praca(lance=395000.0))
    dados.update(segundo)
    return [_lote(1), _lote(2, **dados)]


def test_regra_h_reune_o_mesmo_imovel_de_dois_processos_no_mesmo_site():
    for ordem in (_par(), _par()[::-1]):
        (unido,) = deduplicar(ordem, PRIORIDADES)
        assert (unido.id, unido.processo, unido.lance_min) == ("agregador-1", PROCESSO, 400000.0)
        assert unido.outras_fontes == [{
            "fonte": "agregador", "url": "https://www.rede.test/lote/2", "id": "agregador-2",
            "lance_min": 395000.0, "proxima_data": DATA, "processo": OUTRO_PROCESSO}]
        assert unido.relacionados == []


@pytest.mark.parametrize("mudanca", [
    dict(matricula=None),
    dict(matricula="4.322"),
    dict(area_ha=None),
    dict(area_ha=7.3),                                                       # 1,3% de diferença
    dict(pracas=praca("2027-02-11T14:00:00-03:00"), proxima_data="2027-02-11T14:00:00-03:00"),
    dict(pracas=praca(None), proxima_data=None),
    dict(status="cancelado"),
    dict(ibge=3525201),                                                      # outro município, sem cartório
    dict(cartorio="2º RI de Atibaia"),
    dict(avaliacao=250000.0),                                                # metade: deve ser uma parte
    dict(titulo="Parte ideal de 50% - Sítio com 7,2050 hectares"),
    dict(sinais=["fracao_ideal"]),
    dict(sinais=["nua_propriedade"]),
    dict(titulo="Sítio com 7,2050 hectares - Gleba B"),
])
def test_regra_h_na_duvida_nao_reune(mudanca):
    par = _par(**mudanca)
    if "cartorio" in mudanca:
        par[0].cartorio = "1º RI de Atibaia"
    assert len(deduplicar(par, PRIORIDADES)) == 2


def test_regra_h_vale_com_o_mesmo_cartorio_em_municipios_diferentes():
    par = _par(ibge=3525201, municipio="Jarinu", cartorio="RI de Atibaia")
    par[0].cartorio = "Cartório de Registro de Imóveis de Atibaia"
    assert len(deduplicar(par, PRIORIDADES)) == 1
    par[1].cartorio = "RI de Jundiaí"
    assert len(deduplicar(par, PRIORIDADES)) == 2


@pytest.mark.parametrize("primeiro, segundo, iguais", [
    ("Parte ideal de 50% do sítio", "Parte ideal de 50% do sítio", True),
    ("Parte ideal de 50% do sítio", "Parte ideal de 25% do sítio", False),
    ("Fração ideal de 1/3 do sítio", "Fração ideal de 1/6 do sítio", False),
    ("Direitos, 33,333% do sítio", "Direitos, 25% do sítio", False),
    # o mesmo percentual, de donos diferentes
    ("Parte ideal de 50% do sítio, de Fulano", "Parte ideal de 50% do sítio, de Beltrano", False),
])
def test_regra_h_entre_partes_ideais(primeiro, segundo, iguais):
    par = _par(descricao=f"{segundo}. (Proc. {OUTRO_PROCESSO})", sinais=["fracao_ideal"])
    par[0].descricao, par[0].sinais = f"{primeiro}. (Proc. {PROCESSO})", ["fracao_ideal"]
    assert len(deduplicar(par, PRIORIDADES)) == (1 if iguais else 2)


@pytest.mark.parametrize("primeiro, segundo", [("Gleba A", "Gleba B"), ("Quinhão 1", "Quinhão 2"), ('gleba "a"', "gleba")])
def test_regra_h_nao_junta_porcoes_da_mesma_matricula(primeiro, segundo):
    par = _par(titulo=f"{segundo} com 7,2050 hectares")
    par[0].titulo = f"{primeiro} com 7,2050 hectares"
    assert len(deduplicar(par, PRIORIDADES)) == 2


def test_regra_h_leva_junto_a_copia_de_outro_site_e_respeita_a_parte_ideal():
    copia = im("outro", titulo="Sítio em Atibaia", processo=PROCESSO, matricula="4321", area_ha=7.2,
               lance_min=400000.0, pracas=praca(lance=400000.0), proxima_data=DATA)
    (unido,) = deduplicar(_par() + [copia], PRIORIDADES)
    assert unido.id == "outro-1" and len(unido.outras_fontes) == 2
    # a cópia não diz que é parte ideal: não pode servir de ponte para o lote que vende o todo
    parte, todo = _par()
    parte.descricao, parte.sinais = "Parte ideal de 50% do sítio.", ["fracao_ideal"]
    todo.lance_min, todo.pracas, todo.avaliacao = 800000.0, praca(lance=800000.0), 800000.0
    for registro in deduplicar([parte, todo, copia], PRIORIDADES):
        grupo = {registro.id} | {o["id"] for o in registro.outras_fontes}
        assert not {"agregador-1", "agregador-2"} <= grupo


def test_quem_ja_era_principal_na_base_continua():
    par = _par(leiloeiro="Leiloeiro Exemplo", car="SP-1")  # o segundo ficou mais completo
    assert ids(deduplicar(par, PRIORIDADES)) == ["agregador-2"]
    assert ids(deduplicar(par, PRIORIDADES, {"agregador-1"})) == ["agregador-1"]
    # a prioridade da fonte continua mandando
    oficial = im("oficial", matricula="4.321")
    assert ids(deduplicar([oficial, _lote(1)], PRIORIDADES, {"agregador-1"})) == ["oficial-1"]


def test_municipio_do_grupo_e_o_que_o_texto_liga_ao_imovel():
    texto = "Sítio com 7,2050 hectares, situado na Fazenda Boa Vista, Jarinu/SP. CRI n.º 4.321 de Atibaia/SP."
    na_comarca = dict(descricao=texto, cartorio="RI de Atibaia", lat=-23.1, lon=-46.5, geo_precisao="municipio",
                      dist_capital_km=50)
    no_lugar = dict(na_comarca, ibge=3525201, municipio="Jarinu", lat=-23.1, lon=-46.7, dist_capital_km=52)
    a, b = _lote(1, **na_comarca), _lote(2, processo=OUTRO_PROCESSO, **no_lugar)
    (unido,) = deduplicar([a, b], PRIORIDADES)
    assert (unido.id, unido.municipio, unido.ibge, unido.lon, unido.dist_capital_km) == (
        "agregador-1", "Jarinu", 3525201, -46.7, 52)
    # coordenada mais precisa que a do município não se perde
    a.geo_precisao, a.lon = "imovel", -46.61
    (unido,) = deduplicar([a, b], PRIORIDADES)
    assert unido.municipio == "Jarinu" and unido.lon == -46.61
    # os textos não dizem, ou se contradizem: fica o do principal
    for outro_texto in ("Sítio em leilão.", "Sítio situado em Jarinu/SP e localizado em Atibaia/SP."):
        a.descricao = b.descricao = outro_texto
        (unido,) = deduplicar([a, b], PRIORIDADES)
        assert unido.municipio == "Atibaia"
