"""Testes da coleta e da base de dados, com fontes falsas e um enriquecedor mínimo."""
import json
import sys
from datetime import datetime, timedelta

import pytest

from garimpo.fontes import base
from garimpo.fontes.base import Fonte, fontes_registradas, registrar
from garimpo.modelo import BRT, Imovel, Praca, SaudeFonte, iso
from garimpo.rede import ClienteFalso, ErroDeRede
from garimpo.repositorio import (AVISO_VAZIO, ResultadoColeta, carregar_imoveis, consolidar,
                                 executar_coleta)

INICIO = datetime(2027, 1, 5, 7, 0, tzinfo=BRT)


def dia(n):
    return iso(INICIO.replace(hour=14) + timedelta(days=n))


def enriquecedor(imovel, agora):
    """Substituto do garimpo.enriquecer: só as contas de datas e valores."""
    if "apartamento" in imovel.titulo.lower():
        return None
    datas = [p for p in imovel.pracas if p.data]
    futuras = [p for p in datas if p.quando() >= agora]
    if futuras:
        proxima = min(futuras, key=lambda p: p.quando())
        imovel.proxima_data, imovel.lance_min = proxima.data, proxima.lance_min
    elif datas:
        imovel.lance_min = min(p.lance_min for p in datas)
        if imovel.status == "aberto":
            imovel.status = "encerrado"
    return imovel


def anuncio(fonte, n, pracas=((10, 100000.0), (30, 60000.0)), **kw):
    base_ = dict(id=f"{fonte}-{n}", fonte=fonte, url=f"https://{fonte}.test/{n}",
                 titulo=f"Sítio {n}", municipio="Atibaia", ibge=3504107, avaliacao=100000.0,
                 pracas=[Praca(k + 1, dia(d), v) for k, (d, v) in enumerate(pracas)])
    base_.update(kw)
    return Imovel(**base_)


class FonteFalsa(Fonte):
    url_base = "https://falsa.test"

    def __init__(self, ident, prioridade=50):
        self.id = self.nome = ident
        self.prioridade = prioridade
        self.anuncios = []
        self.erro = None

    def coletar(self, cliente):
        for a in self.anuncios:
            yield Imovel.de_dict(a.para_dict())  # cada coleta lê objetos novos
        if self.erro:
            raise self.erro


def rodar(tmp_path, fontes, agora):
    resultado = executar_coleta(fontes, ClienteFalso(), agora, enriquecedor=enriquecedor)
    return consolidar(tmp_path, resultado, agora), resultado


def base_por_id(pasta):
    return {i.id: i for i in carregar_imoveis(pasta)}


def eventos(pasta, quando=None):
    todos = json.loads((pasta / "mudancas.json").read_text("utf-8"))
    return [(e["tipo"], e["id"]) for e in todos if quando is None or e["quando"] == iso(quando)]


def test_executar_coleta_isola_as_fontes(tmp_path):
    boa, ruim, vazia = FonteFalsa("boa"), FonteFalsa("ruim"), FonteFalsa("vazia")
    boa.anuncios = [anuncio("boa", 1), anuncio("boa", 2, titulo="Apartamento"),
                    anuncio("boa", 3, titulo="quebra")]
    ruim.erro = ErroDeRede("https://ruim.test", 503)

    def falho(imovel, agora):
        if imovel.titulo == "quebra":
            raise KeyError("x")
        return enriquecedor(imovel, agora)

    r = executar_coleta([ruim, boa, vazia], ClienteFalso(), INICIO, enriquecedor=falho)
    saude = {s.id: s for s in r.saude}
    assert saude["ruim"].ok is False and "503" in saude["ruim"].erro
    assert (saude["boa"].ok, saude["boa"].brutos, saude["boa"].itens) == (True, 3, 1)
    assert "erro de processamento" in saude["boa"].aviso
    assert (saude["vazia"].ok, saude["vazia"].aviso) == (True, AVISO_VAZIO)
    assert saude["boa"].duracao_s >= 0 and saude["boa"].coletado_em == iso(INICIO)
    assert [i.id for i in r.imoveis] == ["boa-1"]
    assert r.preservar == {"boa-2", "boa-3"}


def test_ciclo_completo_com_duas_fontes(tmp_path):
    a, b = FonteFalsa("a", 10), FonteFalsa("b", 80)
    a.anuncios = [anuncio("a", 1), anuncio("a", 2), anuncio("a", 3)]
    b.anuncios = [anuncio("b", 7, ((40, 50000.0),)), anuncio("b", 8, ((60, 70000.0),))]

    # rodada 1: tudo novo
    resumo, resultado = rodar(tmp_path, [a, b], INICIO)
    assert resumo == {"novos": 5, "alterados": 0, "removidos": 0, "encerrados": 0,
                      "total": 5, "abertos": 5}
    r = base_por_id(tmp_path)
    assert r["a-1"].primeira_vez == r["a-1"].visto_em == r["a-1"].atualizado_em == "2027-01-05"
    # idempotência
    antes = {n: (tmp_path / n).read_text("utf-8")
             for n in ("imoveis.json", "mudancas.json", "meta.json", "feed.json")}
    assert consolidar(tmp_path, resultado, INICIO)["novos"] == 0
    assert antes == {n: (tmp_path / n).read_text("utf-8") for n in antes}

    linhas = antes["imoveis.json"].strip().splitlines()
    assert linhas[0] == "[" and linhas[-1] == "]" and len(linhas) == 7
    assert [i.id for i in carregar_imoveis(tmp_path)] == ["a-1", "a-2", "a-3", "b-7", "b-8"]
    meta = json.loads(antes["meta.json"])
    assert (meta["versao_esquema"], meta["total"], meta["abertos"], meta["exemplo"]) == (1, 5, 5,
                                                                                         False)
    assert [f["id"] for f in meta["fontes"]] == ["a", "b"] and "erro" not in meta["fontes"][0]
    assert len(json.loads(antes["feed.json"])["itens"]) == 5

    # rodada 2 (11 dias depois): a-1 cai para a 2ª praça, a-2 muda de data, a-3 sai; b falha
    agora2 = INICIO + timedelta(days=11)
    a.anuncios = [anuncio("a", 1), anuncio("a", 2, ((10, 100000.0), (35, 60000.0)))]
    b.anuncios, b.erro = [], ErroDeRede("https://b.test", None, "conexao")
    resumo, resultado = rodar(tmp_path, [a, b], agora2)
    assert resumo == {"novos": 0, "alterados": 2, "removidos": 1, "encerrados": 0,
                      "total": 5, "abertos": 4}
    assert sorted(eventos(tmp_path, agora2)) == [
        ("data", "a-2"), ("preco", "a-1"), ("preco", "a-2"), ("removido", "a-3")]
    todos = json.loads((tmp_path / "mudancas.json").read_text("utf-8"))
    assert todos[0]["quando"] == iso(agora2) and todos[-1]["quando"] == iso(INICIO)
    preco = next(e for e in todos if e["tipo"] == "preco" and e["id"] == "a-1")
    assert (preco["de"], preco["para"]) == (100000.0, 60000.0)
    data = next(e for e in todos if e["tipo"] == "data")
    assert (data["de"], data["para"]) == (dia(30), dia(35))
    r = base_por_id(tmp_path)
    assert r["a-3"].status == "removido" and r["a-3"].visto_em == "2027-01-05"
    assert r["b-7"].status == "aberto" and r["b-7"].visto_em == "2027-01-05"
    assert r["b-7"].atualizado_em == "2027-01-05"
    assert r["a-1"].primeira_vez == "2027-01-05" and r["a-1"].atualizado_em == "2027-01-16"
    assert rodar(tmp_path, [a, b], agora2)[0]["removidos"] == 0
    assert len(eventos(tmp_path, agora2)) == 4

    # rodada 3 (50 dias depois): a-3 reaparece; a-2 some depois das praças; b volta sem o b-7
    agora3 = INICIO + timedelta(days=50)
    a.anuncios = [anuncio("a", 1), anuncio("a", 3, ((70, 100000.0),))]
    b.anuncios, b.erro = [anuncio("b", 8, ((60, 70000.0),))], None
    resumo, _ = rodar(tmp_path, [a, b], agora3)
    assert ("voltou", "a-3") in eventos(tmp_path, agora3)
    assert ("status", "a-1") in eventos(tmp_path, agora3)      # ainda listado, praças passadas
    r = base_por_id(tmp_path)
    assert r["a-3"].status == "aberto" and r["a-3"].primeira_vez == "2027-01-05"
    assert r["a-2"].status == "encerrado"                       # 15 dias após a última praça
    assert r["b-7"].status == "encerrado"                       # 10 dias: ainda não expurga
    assert r["a-1"].status == "encerrado"
    assert resumo["encerrados"] == 3 and resumo["removidos"] == 0

    # rodada 4 (100 dias depois): expurgo do que encerrou há mais de 45 dias
    (tmp_path / "fotos").mkdir()
    for nome in ("a-2", "b-7", "a-3"):
        (tmp_path / "fotos" / f"{nome}.webp").write_bytes(b"x")
    agora4 = INICIO + timedelta(days=100)
    resumo, _ = rodar(tmp_path, [a, b], agora4)
    r = base_por_id(tmp_path)
    assert "a-2" not in r and "b-7" not in r
    assert not (tmp_path / "fotos" / "a-2.webp").exists()
    assert not (tmp_path / "fotos" / "b-7.webp").exists()
    assert (tmp_path / "fotos" / "a-3.webp").exists()
    # continua listado (visto hoje) não é expurgado, mesmo encerrado há muito tempo
    assert r["a-1"].status == "encerrado"
    # eventos com mais de 120 dias saem do histórico
    rodar(tmp_path, [a, b], INICIO + timedelta(days=125))
    assert not eventos(tmp_path, INICIO)


def test_fonte_vazia_ou_ausente_ou_erro_de_processamento_nao_remove(tmp_path):
    a, b = FonteFalsa("a"), FonteFalsa("b")
    a.anuncios = [anuncio("a", 1)]
    b.anuncios = [anuncio("b", 2, ((15, 5.0),), ibge=3550308)]
    rodar(tmp_path, [a, b], INICIO)
    a.anuncios = []
    resumo, _ = rodar(tmp_path, [a], INICIO + timedelta(days=1))  # a vazia, b não rodou
    assert resumo["removidos"] == 0 and resumo["total"] == 2
    a.anuncios = [anuncio("a", 1, titulo="agora parece apartamento")]
    assert rodar(tmp_path, [a], INICIO + timedelta(days=2))[0]["removidos"] == 0
    assert base_por_id(tmp_path)["a-1"].status == "aberto"
    # o tempo passa para o que foi mantido: cai para a 2ª praça, depois encerra
    agora = INICIO + timedelta(days=12)
    assert rodar(tmp_path, [], agora)[0]["alterados"] == 1
    assert base_por_id(tmp_path)["a-1"].lance_min == 60000.0
    assert base_por_id(tmp_path)["a-1"].proxima_data == dia(30)
    assert base_por_id(tmp_path)["b-2"].lance_min == 5.0
    assert ("preco", "a-1") in eventos(tmp_path, agora)
    assert base_por_id(tmp_path)["b-2"].status == "aberto"
    assert rodar(tmp_path, [], INICIO + timedelta(days=20))[0]["encerrados"] == 1


def test_troca_de_principal_mantem_o_id(tmp_path):
    oficial, agregador = FonteFalsa("oficial", 10), FonteFalsa("agregador", 80)
    agregador.anuncios = [anuncio("agregador", 1, matricula="9", fotos=["fotos/agregador-1.webp"])]
    oficial.anuncios = [anuncio("oficial", 9, titulo="Outro", ibge=3550308)]
    fontes = [oficial, agregador]
    rodar(tmp_path, [agregador], INICIO)

    def passo(n):
        agora = INICIO + timedelta(days=n)
        resumo, _ = rodar(tmp_path, fontes, agora)
        return resumo, base_por_id(tmp_path)

    oficial.anuncios.append(anuncio("oficial", 1, matricula="9"))
    resumo, r = passo(1)
    assert set(r) == {"agregador-1", "oficial-9"}
    assert (resumo["novos"], resumo["removidos"]) == (1, 0)
    unido = r["agregador-1"]
    assert unido.fonte == "oficial" and unido.url == "https://oficial.test/1"
    assert unido.primeira_vez == "2027-01-05" and unido.fotos == ["fotos/agregador-1.webp"]

    # agregador falha: continua o mesmo registro, sem "novo" nem "removido"
    agregador.erro = ErroDeRede("u", 500)
    agregador.anuncios, guardado = [], agregador.anuncios
    resumo, r = passo(2)
    assert set(r) == {"agregador-1", "oficial-9"} and resumo["novos"] == resumo["removidos"] == 0
    assert [o["fonte"] for o in r["agregador-1"].outras_fontes] == ["agregador"]

    # a fonte principal falha: valem os dados dela; o agregador só confirma que existe
    agregador.erro, agregador.anuncios = None, guardado
    oficial.erro = ErroDeRede("u", 500)
    oficial.anuncios, guardado = [], oficial.anuncios
    resumo, r = passo(3)
    assert set(r) == {"agregador-1", "oficial-9"} and resumo["novos"] == resumo["removidos"] == 0
    assert r["agregador-1"].fonte == "oficial" and r["agregador-1"].visto_em == "2027-01-08"

    # o oficial volta sem o lote e o agregador ainda o lista: segue aberto
    oficial.erro, oficial.anuncios = None, guardado[:1]
    resumo, r = passo(4)
    assert r["agregador-1"].fonte == "agregador" and r["agregador-1"].status == "aberto"
    assert resumo["removidos"] == 0 and len(r) == 2


def test_fusao_de_registros_ja_existentes_nao_vira_removido(tmp_path):
    a, b = FonteFalsa("a", 10), FonteFalsa("b", 80)
    a.anuncios, b.anuncios = [anuncio("a", 1)], [anuncio("b", 1)]
    assert rodar(tmp_path, [a, b], INICIO)[0]["total"] == 2
    a.anuncios, b.anuncios = [anuncio("a", 1, matricula="5")], [anuncio("b", 1, matricula="5")]
    for n in (1, 2):
        resumo, _ = rodar(tmp_path, [a, b], INICIO + timedelta(days=n))
        assert (resumo["total"], resumo["novos"], resumo["removidos"]) == (1, 0, 0)
    assert list(base_por_id(tmp_path)) == ["a-1"]


def test_encerrado_antigo_e_inedito_nao_entra(tmp_path):
    a = FonteFalsa("a")
    a.anuncios = [anuncio("a", 1, ((-90, 1.0),)), anuncio("a", 2, ((-10, 1.0),))]
    for _ in range(2):
        rodar(tmp_path, [a], INICIO)
    assert list(base_por_id(tmp_path)) == ["a-2"]
    assert eventos(tmp_path) == [("novo", "a-2")]


def test_demonstracao_nao_se_mistura_com_dados_reais(tmp_path):
    saude = [SaudeFonte("demo", "Demo", True, 1, 1)]
    demo = ResultadoColeta([anuncio("demo", 1, primeira_vez="2026-12-20")], saude)
    consolidar(tmp_path, demo, INICIO, exemplo=True)
    assert base_por_id(tmp_path)["demo-1"].primeira_vez == "2026-12-20"
    assert json.loads((tmp_path / "mudancas.json").read_text())[0]["quando"].startswith(
        "2026-12-20")
    real = FonteFalsa("a")
    real.anuncios = [anuncio("a", 1, primeira_vez="2020-01-01")]
    rodar(tmp_path, [real], INICIO)
    assert list(base_por_id(tmp_path)) == ["a-1"]
    assert base_por_id(tmp_path)["a-1"].primeira_vez == "2027-01-05"
    assert eventos(tmp_path) == [("novo", "a-1")]
    with pytest.raises(ValueError):
        consolidar(tmp_path, demo, INICIO, exemplo=True)


def test_arquivo_corrompido_nao_apaga_o_historico(tmp_path):
    assert carregar_imoveis(tmp_path) == []
    (tmp_path / "imoveis.json").write_text("[{", "utf-8")
    with pytest.raises(ValueError, match="corrompido"):
        consolidar(tmp_path, ResultadoColeta([], []), INICIO)
    assert (tmp_path / "imoveis.json").read_text("utf-8") == "[{"


def test_executar_coleta_com_o_enriquecedor_padrao():
    pytest.importorskip("garimpo.enriquecer")
    a = FonteFalsa("a")
    a.anuncios = [anuncio("a", 1, titulo="Sítio em Atibaia/SP com 5 hectares", ibge=None)]
    r = executar_coleta([a], ClienteFalso(), INICIO)
    assert r.saude[0].ok and r.saude[0].aviso is None
    assert [(i.tipo, i.ibge) for i in r.imoveis] == [("sitio", 3504107)]


def test_registro_de_fontes(monkeypatch):
    monkeypatch.setattr(base, "_registro", {})

    @registrar
    class Um(Fonte):
        id, nome, url_base = "um", "Um", "https://um.test"

        def coletar(self, cliente):
            yield from ()

    assert list(fontes_registradas()) == ["um"] and isinstance(fontes_registradas()["um"], Um)
    assert (Um.prioridade, Um.limite_paginas, Um.modalidades) == (50, 60, ())
    with pytest.raises(ValueError, match="duplicado"):
        registrar(Um)


def test_carregar_todas_isola_modulo_quebrado(monkeypatch, tmp_path):
    import garimpo.fontes as pacote

    monkeypatch.setattr(base, "_registro", {})
    monkeypatch.setattr(base, "_erros_de_carga", {})
    monkeypatch.setattr(pacote, "__path__", [str(tmp_path)])
    codigo = ("from garimpo.fontes.base import Fonte, registrar\n"
              "@registrar\n"
              "class F(Fonte):\n"
              "    id, nome, url_base = '{0}', '{0}', 'https://x.test'\n"
              "    def coletar(self, cliente):\n"
              "        yield from ()\n")
    (tmp_path / "teste_boa.py").write_text(codigo.format("boa"))
    (tmp_path / "teste_meio.py").write_text(codigo.format("meio") + "raise RuntimeError('quebrou')")
    base.carregar_todas()
    assert list(base.fontes_registradas()) == ["boa"]
    assert base.erros_de_carga() == {"teste_meio": "RuntimeError: quebrou"}
    base.carregar_todas()
    assert base.erros_de_carga() == {"teste_meio": "RuntimeError: quebrou"}
    sys.modules.pop("garimpo.fontes.teste_boa", None)


# ----- lista truncada ---------------------------------------------------------

def _base_com(tmp_path, quantos, fonte="a"):
    falsa = FonteFalsa(fonte)
    falsa.anuncios = [anuncio(fonte, n) for n in range(quantos)]
    rodar(tmp_path, [falsa], INICIO)
    return falsa


def _avisos(pasta):
    meta = json.loads((pasta / "meta.json").read_text("utf-8"))
    return {f["id"]: f.get("aviso", "") for f in meta["fontes"]}


@pytest.mark.parametrize("antes,depois,adia", [
    (10, 4, True),   # menos da metade
    (10, 5, False),  # exatamente a metade: remove
    (11, 5, True),
    (11, 6, False),
    (9, 1, False),   # base pequena demais para desconfiar
])
def test_lista_muito_menor_adia_as_remocoes(tmp_path, antes, depois, adia):
    fonte = _base_com(tmp_path, antes)
    fonte.anuncios = fonte.anuncios[:depois]
    resumo, r = rodar(tmp_path, [fonte], INICIO + timedelta(days=1))

    situacao = [i.status for i in base_por_id(tmp_path).values()]
    esperado = f"lista muito menor que a anterior ({depois} de {antes}): remoções adiadas"
    if adia:
        assert resumo["removidos"] == 0 and situacao == ["aberto"] * antes
        assert _avisos(tmp_path)["a"] == r.saude[0].aviso == esperado
    else:
        assert resumo["removidos"] == antes - depois
        assert situacao.count("removido") == antes - depois
        assert _avisos(tmp_path)["a"] == ""


def test_lista_truncada_nao_impede_o_status_por_data_nem_afeta_outra_fonte(tmp_path):
    a, b = FonteFalsa("a"), FonteFalsa("b")
    a.anuncios = [anuncio("a", n) for n in range(10)]
    a.anuncios.append(anuncio("a", "curto", pracas=((2, 50000.0),)))
    b.anuncios = [anuncio("b", n) for n in range(3)]
    rodar(tmp_path, [a, b], INICIO)

    a.anuncios, b.anuncios = a.anuncios[:2], b.anuncios[:1]
    resumo, _ = rodar(tmp_path, [a, b], INICIO + timedelta(days=5))

    base_ = base_por_id(tmp_path)
    assert base_["a-curto"].status == "encerrado"  # a praça passou: a data decide
    assert [base_[f"a-{n}"].status for n in range(10)] == ["aberto"] * 10
    assert base_["b-1"].status == base_["b-2"].status == "removido"
    assert (resumo["removidos"], resumo["encerrados"]) == (2, 1)
    # o que já venceu pela data não entra na conta da lista anterior
    assert _avisos(tmp_path)["a"].endswith("(2 de 10): remoções adiadas")
    assert _avisos(tmp_path)["b"] == ""


def test_so_os_abertos_contam_para_a_lista_truncada(tmp_path):
    fonte = _base_com(tmp_path, 12)
    fonte.anuncios = fonte.anuncios[:8]
    rodar(tmp_path, [fonte], INICIO + timedelta(days=1))  # 4 removidos, 8 abertos
    fonte.anuncios = fonte.anuncios[:3]
    resumo, _ = rodar(tmp_path, [fonte], INICIO + timedelta(days=2))
    assert resumo["removidos"] == 5  # havia só 8 abertos: menos que o mínimo


def test_registro_processado_com_erro_conta_como_devolvido(tmp_path):
    fonte = _base_com(tmp_path, 10)
    fonte.anuncios = fonte.anuncios[:8]

    def falho(imovel, agora):
        if imovel.id in {"a-3", "a-4", "a-5", "a-6", "a-7"}:
            raise KeyError("x")
        return enriquecedor(imovel, agora)

    agora = INICIO + timedelta(days=1)
    r = executar_coleta([fonte], ClienteFalso(), agora, enriquecedor=falho)
    resumo = consolidar(tmp_path, r, agora)
    assert r.saude[0].itens == 3 and resumo["removidos"] == 2  # a-8 e a-9 saíram mesmo
    assert "remoções adiadas" not in r.saude[0].aviso


def test_lote_citado_por_terceiro_com_outra_matricula_nao_e_absorvido_ao_sair(tmp_path):
    a, radar = FonteFalsa("a", 10), FonteFalsa("radar", 90)
    a.anuncios = [anuncio("a", 1, matricula="1"), anuncio("a", 2, matricula="2")]
    radar.anuncios = [anuncio("radar", 1, url="https://a.test/1",
                              outras_fontes=[{"fonte": "radar", "url": "https://a.test/2"}])]
    rodar(tmp_path, [a, radar], INICIO)
    assert set(base_por_id(tmp_path)) == {"a-1", "a-2"}

    a.anuncios = a.anuncios[:1]
    resumo, _ = rodar(tmp_path, [a, radar], INICIO + timedelta(days=1))

    assert base_por_id(tmp_path)["a-2"].status == "removido" and resumo["removidos"] == 1


def test_replica_citada_por_terceiro_fica_no_mesmo_cartao(tmp_path):
    a, radar = FonteFalsa("a", 10), FonteFalsa("radar", 90)
    a.anuncios = [anuncio("a", 1), anuncio("a", 2)]
    radar.anuncios = [anuncio("radar", 1, url="https://a.test/1",
                              outras_fontes=[{"fonte": "radar", "url": "https://a.test/2"}])]
    rodar(tmp_path, [a, radar], INICIO)
    base_ = base_por_id(tmp_path)
    assert set(base_) == {"a-1"}
    assert {o.get("id") for o in base_["a-1"].outras_fontes} == {"a-2", "radar-1"}

    # a réplica sai do ar no site, mas o cartão continua o mesmo, sem "removido"
    a.anuncios = a.anuncios[:1]
    resumo, _ = rodar(tmp_path, [a, radar], INICIO + timedelta(days=1))
    assert set(base_por_id(tmp_path)) == {"a-1"} and resumo["removidos"] == 0


def test_meta_guarda_o_momento_da_primeira_coleta(tmp_path):
    a = FonteFalsa("a", 10)
    a.anuncios = [anuncio("a", 1)]
    rodar(tmp_path, [a], INICIO)
    meta = json.loads((tmp_path / "meta.json").read_text("utf-8"))
    assert meta["base_em"] == iso(INICIO)
    a.anuncios.append(anuncio("a", 2, matricula="9"))
    rodar(tmp_path, [a], INICIO + timedelta(days=3))
    meta = json.loads((tmp_path / "meta.json").read_text("utf-8"))
    assert meta["base_em"] == iso(INICIO) and meta["gerado_em"] == iso(INICIO + timedelta(days=3))


def test_relacionados_usam_os_ids_definitivos_da_base(tmp_path):
    a = FonteFalsa("a", 10)
    a.anuncios = [anuncio("a", 1, matricula="77", pracas=((10, 100000.0),)),
                  anuncio("a", 2, matricula="77", pracas=((12, 90000.0),)),
                  anuncio("a", 3)]
    rodar(tmp_path, [a], INICIO)
    base_ = base_por_id(tmp_path)
    assert base_["a-1"].relacionados == ["a-2"] and base_["a-2"].relacionados == ["a-1"]
    assert base_["a-3"].relacionados == []


def test_meta_explica_a_diferenca_entre_lidos_unicos_e_abertos(tmp_path):
    a, b = FonteFalsa("a", 10), FonteFalsa("b", 20)
    a.anuncios = [anuncio("a", 1, matricula="7"), anuncio("a", 2, matricula="8", pracas=((20, 50000.0),))]
    b.anuncios = [anuncio("b", 1, matricula="7")]  # o mesmo imóvel do primeiro, em outro site
    rodar(tmp_path, [a, b], INICIO)
    meta = json.loads((tmp_path / "meta.json").read_text("utf-8"))
    assert meta["contagem"] == {"lidos": 3, "unicos": 2, "fora": 0, "anteriores": 0}
    assert meta["total"] == 2 and sum(f["itens"] for f in meta["fontes"]) == 3

    a.anuncios = a.anuncios[:1]  # o segundo sai do site: continua na base, mas não veio desta vez
    rodar(tmp_path, [a, b], INICIO + timedelta(days=1))
    meta = json.loads((tmp_path / "meta.json").read_text("utf-8"))
    c = meta["contagem"]
    assert (c["lidos"], c["unicos"], c["anteriores"]) == (2, 1, 1)
    assert meta["total"] == c["unicos"] - c["fora"] + c["anteriores"]


def test_campos_novos_passam_pela_fusao_para_a_base(tmp_path):
    a, b = FonteFalsa("a", 10), FonteFalsa("b", 20)
    a.anuncios = [anuncio("a", 1, matricula="7", modalidade="judicial", origem="Vara do Trabalho de Atibaia")]
    b.anuncios = [anuncio("b", 1, matricula="7", pracas=((5, 100000.0),),
                          descricao="Sítio com casa. Consta indisponibilidade na matrícula.")]
    resultado = executar_coleta([a, b], ClienteFalso(), INICIO)
    consolidar(tmp_path, resultado, INICIO)
    (registro,) = json.loads((tmp_path / "imoveis.json").read_text("utf-8"))
    assert registro["tem_construcao"] is True and registro["ramo"] == "trabalho"
    assert registro["data_divergente"]["url"] == "https://b.test/1"
    assert set(registro["sinais_trechos"]) == set(registro["sinais"])


# ----- lotes do mesmo imóvel em processos diferentes ----------------------------

def _dois_lotes(**segundo):
    dados = dict(matricula="4321", area_ha=7.2, titulo="Sítio com 7,2 hectares")
    um = anuncio("a", 1, pracas=((10, 100000.0),), processo="1000000-00.2025.8.26.0100", **dados)
    dois = anuncio("a", 2, **{"pracas": ((10, 98000.0),), "processo": "2000000-00.2025.8.26.0100", **dados, **segundo})
    return [um, dois]


def _coletar(tmp_path, fonte, agora):
    resultado = executar_coleta([fonte], ClienteFalso(), agora, enriquecedor=enriquecedor,
                                principais={i.id for i in carregar_imoveis(tmp_path)})
    return consolidar(tmp_path, resultado, agora)


def test_registros_reunidos_nao_saem_do_site_nem_voltam_como_novos(tmp_path):
    fonte = FonteFalsa("a")
    # base antiga, anterior à regra: dois registros do mesmo imóvel
    antigos = [enriquecedor(i, INICIO) for i in _dois_lotes()]
    consolidar(tmp_path, ResultadoColeta(antigos, [SaudeFonte("a", "a", True, 2, 2)]), INICIO)
    assert sorted(base_por_id(tmp_path)) == ["a-1", "a-2"]

    fonte.anuncios = _dois_lotes()
    segundo_dia = INICIO + timedelta(days=1)
    resumo = _coletar(tmp_path, fonte, segundo_dia)
    assert (resumo["total"], resumo["novos"], resumo["removidos"]) == (1, 0, 0)
    assert eventos(tmp_path, segundo_dia) == []
    unido = base_por_id(tmp_path)["a-1"]
    assert [o["id"] for o in unido.outras_fontes] == ["a-2"]

    # o segundo ficou mais completo: o principal não muda, nem o preço parece mudar
    fonte.anuncios = _dois_lotes(leiloeiro="Leiloeiro Exemplo", car="SP-1")
    terceiro_dia = INICIO + timedelta(days=2)
    _coletar(tmp_path, fonte, terceiro_dia)
    assert list(base_por_id(tmp_path)) == ["a-1"] and eventos(tmp_path, terceiro_dia) == []

    # a data de um deles muda e os dois se separam: o que volta não é novidade
    fonte.anuncios = _dois_lotes(pracas=((25, 98000.0),))
    quarto_dia = INICIO + timedelta(days=3)
    _coletar(tmp_path, fonte, quarto_dia)
    base_ = base_por_id(tmp_path)
    assert sorted(base_) == ["a-1", "a-2"] and eventos(tmp_path, quarto_dia) == []
    assert base_["a-2"].primeira_vez == INICIO.date().isoformat()
    assert base_["a-1"].relacionados == ["a-2"]


def test_so_o_segundo_lote_continua_no_ar(tmp_path):
    fonte = FonteFalsa("a")
    fonte.anuncios = _dois_lotes()
    _coletar(tmp_path, fonte, INICIO)
    fonte.anuncios = _dois_lotes()[1:]
    depois = INICIO + timedelta(days=1)
    _coletar(tmp_path, fonte, depois)
    base_ = base_por_id(tmp_path)
    assert list(base_) == ["a-1"] and base_["a-1"].url == "https://a.test/2"  # quem acompanhava não o perde
    assert eventos(tmp_path, depois) == [("preco", "a-1")]
