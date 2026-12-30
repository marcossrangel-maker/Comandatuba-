"""Testes do gerador de dados fictícios."""
import copy
import json
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from garimpo import municipios
from garimpo.classificar import classificar
from garimpo.deduplicar import deduplicar
from garimpo.exemplos import (
    AVISO,
    DOMINIO_EXEMPLO,
    FONTES_EXEMPLO,
    SITE_EXEMPLO,
    acrescentar_conferencias,
    acrescentar_divergencias,
    gerar_exemplos,
)
from garimpo.modelo import BRT, MODALIDADES, SINAIS, TIPOS, de_iso, iso
from garimpo.texto import cnj_valido

AGORA = datetime(2027, 1, 10, 12, 0, tzinfo=BRT)


@pytest.fixture(scope="module")
def exemplos():
    return gerar_exemplos(AGORA)


def _originais(exemplos):
    """Sem as 6 repetições entre fontes (que vêm no fim)."""
    return exemplos[:-6]


def test_deterministico_e_sensivel_a_semente(exemplos):
    de_novo = gerar_exemplos(AGORA)
    assert [i.para_dict() for i in de_novo] == [i.para_dict() for i in exemplos]
    outra = gerar_exemplos(AGORA, semente=8)
    assert [i.titulo for i in outra] != [i.titulo for i in exemplos]


@pytest.mark.parametrize("quantidade", [0, 1, 5, 17, 160, 300])
def test_quantidade_pedida(quantidade):
    lista = gerar_exemplos(AGORA, quantidade)
    assert len(lista) == quantidade
    assert len({i.id for i in lista}) == quantidade


def test_quantidade_negativa():
    with pytest.raises(ValueError):
        gerar_exemplos(AGORA, -1)


def test_identidade_ficticia(exemplos):
    for i in exemplos:
        assert i.url.startswith("https://exemplo.invalid/lote/")
        assert i.fonte in FONTES_EXEMPLO
        assert i.id.startswith(i.fonte + "-")
        assert i.descricao.endswith(AVISO)
        assert all(f.startswith("https://exemplo.invalid/foto/") for f in i.fotos)
        assert all(d.url.startswith("https://exemplo.invalid/") for d in i.docs)
    texto = json.dumps([i.para_dict() for i in exemplos], ensure_ascii=False)
    assert "\u2014" not in texto


def test_variedade(exemplos):
    assert {i.tipo for i in exemplos} == set(TIPOS)
    modalidades = Counter(i.modalidade for i in _originais(exemplos))
    assert set(modalidades) == set(MODALIDADES) - {"outro"}
    n = len(_originais(exemplos))
    for modalidade, esperado in (("judicial", .55), ("extrajudicial", .25),
                                 ("venda_direta", .12), ("licitacao", .08)):
        assert abs(modalidades[modalidade] / n - esperado) < 0.03
    assert len({i.ibge for i in exemplos}) >= 65
    perto = sum(i.dist_capital_km <= 250 for i in _originais(exemplos)) / n
    assert 0.65 <= perto <= 0.75
    sem_foto = sum(not i.fotos for i in exemplos) / len(exemplos)
    assert 0.55 <= sem_foto <= 0.65


def test_municipios_reais_de_sp(exemplos):
    for i in exemplos:
        registro = municipios.por_ibge(i.ibge)
        assert registro is not None and registro["nome"] == i.municipio
        assert i.uf == "SP"


def test_classificacao_concorda_com_o_tipo(exemplos):
    for i in exemplos:
        assert classificar(i.titulo, i.descricao).tipo == i.tipo, i.titulo


def test_areas_e_precos_plausiveis(exemplos):
    faixas = {"chacara": (0.1, 3), "sitio": (2, 40), "fazenda": (40, 2000),
              "haras": (5, 80), "gleba": (1, 100)}
    for i in exemplos:
        if i.tipo in faixas:
            minimo, maximo = faixas[i.tipo]
            assert minimo * 0.99 <= i.area_ha <= maximo * 1.01, (i.tipo, i.area_ha)
        # os limites de R$/ha são da terra; as construções (até R$ 2.200/m²) somam por fora
        construido = 2_200 * (i.area_construida_m2 or 0)
        assert (i.avaliacao - construido) / i.area_ha <= 601_000, i.titulo
        assert i.avaliacao / i.area_ha >= 24_900, i.titulo


def test_pracas_coerentes(exemplos):
    for i in exemplos:
        assert i.pracas
        datas = [de_iso(p.data) for p in i.pracas if p.data]
        assert datas == sorted(datas)
        assert [p.n for p in i.pracas] == ([1, 2] if len(i.pracas) == 2 else [0])
        assert all(p.lance_min is None or p.lance_min > 0 for p in i.pracas)
        if i.modalidade == "judicial" and i.pracas[1].lance_min:
            assert 0.49 <= i.pracas[1].lance_min / i.avaliacao <= 0.61


def test_distribuicao_de_datas(exemplos):
    def datas(i):
        return [de_iso(p.data) for p in i.pracas if p.data]

    futuras = [min((d for d in datas(i) if d >= AGORA), default=None) for i in exemplos]
    assert any(d and d.date() == AGORA.date() for d in futuras)
    assert any(d and timedelta(days=1) <= d - AGORA <= timedelta(days=5) for d in futuras)
    assert sum(bool(d) and d - AGORA <= timedelta(days=60) for d in futuras) > 60
    assert any(not datas(i) for i in exemplos)
    vencidos = [i for i in exemplos if datas(i) and max(datas(i)) < AGORA]
    assert vencidos
    assert all(i.status != "aberto" for i in vencidos)


def test_situacao_e_primeira_vez(exemplos):
    originais = _originais(exemplos)
    fora = sum(i.status in ("suspenso", "arrematado", "removido") for i in originais)
    assert 0.06 <= fora / len(originais) <= 0.10
    idades = [(AGORA.date() - date.fromisoformat(i.primeira_vez)).days for i in originais]
    assert min(idades) >= 0 and max(idades) <= 40
    assert 0.09 <= sum(d <= 2 for d in idades) / len(idades) <= 0.15
    for i in originais:
        assert i.primeira_vez <= i.atualizado_em <= i.visto_em <= AGORA.date().isoformat()


def test_riscos_e_processos(exemplos):
    marcas = ("fração ideal", "direitos possessórios", "Imóvel ocupado", "arrendamento",
              "por conta do arrematante", "usufruto", "embargo ambiental")
    com_risco = [i for i in _originais(exemplos) if any(m in i.descricao for m in marcas)]
    assert 0.17 <= len(com_risco) / len(_originais(exemplos)) <= 0.23
    assert all(any(m in i.descricao for i in com_risco) for m in marcas)
    assert all(set(i.sinais) <= set(SINAIS) for i in exemplos)
    judiciais = [i for i in exemplos if i.modalidade == "judicial"]
    for i in judiciais:
        assert cnj_valido(i.processo)
        assert ".8.26.99" in i.processo
    assert all(i.processo is None for i in exemplos if i.modalidade != "judicial")


def test_duplicatas_entre_fontes(exemplos):
    originais = {i.processo: i for i in _originais(exemplos) if i.processo}
    copias = exemplos[-6:]
    for c in copias:
        o = originais[c.processo]
        assert c.fonte != o.fonte and c.url != o.url and c.id != o.id
        assert (c.ibge, c.area_ha, c.avaliacao, c.matricula) == (
            o.ibge, o.area_ha, o.avaliacao, o.matricula)
        assert [p.data for p in c.pracas] == [p.data for p in o.pracas]
    assert len(originais) == sum(bool(i.processo) for i in _originais(exemplos))


@pytest.mark.parametrize("agora", [
    datetime(2026, 12, 31, 23, 59, 30, tzinfo=BRT),
    datetime(2027, 3, 1, 0, 0, tzinfo=BRT),
])
def test_funciona_em_instantes_de_borda(agora):
    lista = gerar_exemplos(agora, 80)
    assert len(lista) == 80
    assert any(de_iso(p.data).date() == agora.date() and de_iso(p.data) >= agora
               for i in lista for p in i.pracas if p.data)


def test_passa_pelo_enriquecimento_quando_disponivel(exemplos):
    pytest.importorskip("garimpo.enriquecer")
    enriquecidos = [i for i in exemplos if i.nota is not None]
    assert len(enriquecidos) >= 0.9 * len(exemplos)
    assert any(i.sinais for i in enriquecidos)
    assert any(i.proxima_data for i in enriquecidos)


def test_divergencias_mudam_um_registro_e_nada_mais():
    imoveis = deduplicar(gerar_exemplos(AGORA, 60), {})
    antes = copy.deepcopy(imoveis)
    mudado = acrescentar_divergencias(imoveis, AGORA)
    assert [i.id for i in imoveis] == [i.id for i in antes]
    (diferente,) = [(a, b) for a, b in zip(antes, imoveis) if a != b]
    assert diferente[1] is mudado
    campos = {c for c, v in vars(mudado).items() if v != getattr(diferente[0], c)}
    assert campos == {"outras_fontes", "data_divergente", "lance_divergente"}
    assert len(mudado.outras_fontes) == len(diferente[0].outras_fontes) + 2
    assert mudado.lance_divergente["lance_min"] < mudado.lance_min
    assert mudado.data_divergente["data"] < mudado.proxima_data
    assert acrescentar_divergencias([], AGORA) is None


def _estado(bloco):
    """Nome curto do estado de um bloco ``oficial`` de demonstração."""
    if not bloco["lido"]:
        return bloco["motivo"]
    if bloco.get("metodo"):
        return bloco["metodo"]
    if bloco.get("corrigido"):
        return "corrigido:" + bloco["corrigido"][0]["campo"]
    return "ciclos" if bloco.get("rotulos") else "conferido"


def _proximo_lance(imovel):
    futuras = [p for p in imovel.pracas if p.data and de_iso(p.data) >= AGORA]
    return min(futuras, key=lambda p: de_iso(p.data)).lance_min


def test_conferencias_dao_um_estado_a_cada_imovel_e_nada_mais():
    imoveis = deduplicar(gerar_exemplos(AGORA, 60), {})
    antes = copy.deepcopy(imoveis)
    resumo = acrescentar_conferencias(imoveis, AGORA)
    assert [i.id for i in imoveis] == [i.id for i in antes]
    mudados = [(a, b) for a, b in zip(antes, imoveis) if a != b]
    for a, b in mudados:
        assert {c for c, v in vars(b).items() if v != getattr(a, c)} == {"oficial"}
        assert a.oficial is None
    por_estado = {_estado(b.oficial): b for _, b in mudados}
    assert sorted(por_estado) == sorted(["conferido", "corrigido:lance_min", "ciclos", "presenca", "bloqueio",
                                         "nao_encontrada", "corrigido:status"])
    assert len(mudados) == len(por_estado) == 7

    for estado, imovel in por_estado.items():
        bloco = imovel.oficial
        assert bloco["em"] == iso(AGORA)
        lido_por_leitor = bloco["lido"] and "metodo" not in bloco
        assert bloco["site"] == (SITE_EXEMPLO if lido_por_leitor else DOMINIO_EXEMPLO)
        assert ("motivo" in bloco) == (not bloco["lido"])
        if estado != "corrigido:status":
            # os estados de anúncio aberto não disputam o registro das divergências
            assert imovel.status == "aberto" and not imovel.outras_fontes and _proximo_lance(imovel)
    assert por_estado["conferido"].oficial == {
        "em": iso(AGORA), "site": SITE_EXEMPLO, "lido": True, "situacao": "aberto", "situacao_texto": "Aberto para lances"}
    (correcao,) = por_estado["corrigido:lance_min"].oficial["corrigido"]
    assert correcao["para"] == _proximo_lance(por_estado["corrigido:lance_min"]) < correcao["de"]
    ciclos = por_estado["ciclos"]
    assert ciclos.modalidade == "extrajudicial" and ciclos.oficial["modalidade"] == "Venda Direta"
    assert len(ciclos.oficial["rotulos"]) == len(ciclos.pracas) == 2
    assert ciclos.oficial["compre_ja"] > _proximo_lance(ciclos)
    assert por_estado["presenca"].oficial["confere"] is True
    fechado = por_estado["corrigido:status"]
    assert fechado.status == fechado.oficial["situacao"] == fechado.oficial["corrigido"][0]["para"] == "arrematado"

    assert resumo == {"tentados": 7, "lidos": 5, "corrigidos": 2, "fechados": 1,
                      "nao_lidos": {"bloqueio": 1, "nao_encontrada": 1}, "segundos": 16.1}
    texto = json.dumps([b.oficial for _, b in mudados], ensure_ascii=False)
    assert "\u2014" not in texto and "\u2013" not in texto

    # mesma entrada, mesmo resultado; e as divergências continuam indo para outro registro
    de_novo = copy.deepcopy(antes)
    assert acrescentar_conferencias(de_novo, AGORA) == resumo
    assert [i.para_dict() for i in de_novo] == [i.para_dict() for i in imoveis]
    divergente = acrescentar_divergencias(imoveis, AGORA)
    assert divergente is not None and divergente.oficial is None


@pytest.mark.parametrize("quantidade", [0, 1, 5, 17])
def test_conferencias_com_poucos_registros(quantidade):
    imoveis = deduplicar(gerar_exemplos(AGORA, quantidade), {})
    resumo = acrescentar_conferencias(imoveis, AGORA)
    blocos = [i.oficial for i in imoveis if i.oficial]
    if not blocos:
        assert resumo is None
        return
    assert resumo["tentados"] == len(blocos) <= 7
    assert resumo["lidos"] == sum(b["lido"] for b in blocos) >= 1
    assert sum(resumo.get("nao_lidos", {}).values()) == resumo["tentados"] - resumo["lidos"]
    assert len({_estado(b) for b in blocos}) == len(blocos)


def test_demonstracao_gravada_traz_a_conferencia_e_passa_na_validacao(tmp_path):
    from garimpo import cli

    dados = tmp_path / "demonstracao"
    assert cli.main(["exemplo", "--dados", str(dados), "--quantidade", "60", "--agora", iso(AGORA)]) == 0
    meta = json.loads((dados / "meta.json").read_text(encoding="utf-8"))
    imoveis = json.loads((dados / "imoveis.json").read_text(encoding="utf-8"))
    blocos = [i["oficial"] for i in imoveis if "oficial" in i]
    assert meta["oficial"] == {"tentados": 7, "lidos": 5, "corrigidos": 2, "fechados": 1,
                               "nao_lidos": {"bloqueio": 1, "nao_encontrada": 1}, "segundos": 16.1}
    assert len(blocos) == meta["oficial"]["tentados"]
    assert sorted(_estado(b) for b in blocos) == sorted(["conferido", "corrigido:lance_min", "ciclos", "presenca",
                                                         "bloqueio", "nao_encontrada", "corrigido:status"])
    for imovel in imoveis:
        if "rotulos" in imovel.get("oficial", {}):
            assert len(imovel["oficial"]["rotulos"]) == len(imovel["pracas"])
    assert cli.validar_pasta(dados) == []
