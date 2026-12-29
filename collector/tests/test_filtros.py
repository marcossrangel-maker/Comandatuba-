"""Testes de ``garimpo.filtros``: vetores compartilhados com o app e verificações por propriedade."""
from __future__ import annotations

import copy
import json
import random
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from garimpo import filtros
from garimpo.modelo import BRT, MODALIDADES, SINAIS, TIPOS, Imovel, Praca, iso

PASTA = Path(__file__).resolve().parent
VETORES = json.loads((PASTA / "vetores_filtros.json").read_text(encoding="utf-8"))
AGORA = datetime.fromisoformat(VETORES["agora"])


def _nomes(casos):
    return [c["nome"] for c in casos]


# --------------------------------------------------------------------------- #
# Vetores compartilhados
# --------------------------------------------------------------------------- #


def test_vetores_tem_o_tamanho_minimo_e_nomes_unicos():
    for chave, minimo in (("casos", 70), ("ordenacoes", 8), ("pracas", 12)):
        nomes = _nomes(VETORES[chave])
        assert len(nomes) >= minimo, chave
        assert len(set(nomes)) == len(nomes), chave


@pytest.mark.parametrize("caso", VETORES["casos"], ids=_nomes(VETORES["casos"]))
def test_vetor_de_filtro(caso):
    assert filtros.passa(caso["imovel"], caso["filtro"], AGORA) is caso["passa"]


@pytest.mark.parametrize("caso", VETORES["ordenacoes"], ids=_nomes(VETORES["ordenacoes"]))
def test_vetor_de_ordenacao(caso):
    por_id = {i["id"]: i for i in caso["imoveis"]}
    entrada = [por_id[i] for i in caso["ids_entrada"]]
    saida = filtros.ordenar(entrada, caso["criterio"], AGORA)
    assert [i["id"] for i in saida] == caso["ids_esperados"]


@pytest.mark.parametrize("caso", VETORES["pracas"], ids=_nomes(VETORES["pracas"]))
def test_vetor_de_pracas(caso):
    imovel = caso["imovel"]
    proxima = filtros.proxima_praca(imovel, AGORA)
    assert (proxima["n"] if proxima else None) == caso["proxima_n"]
    for campo, funcao in (
        ("lance_vigente", filtros.lance_vigente),
        ("desagio_pct", filtros.desagio_pct),
        ("preco_ha", filtros.preco_ha),
    ):
        obtido = funcao(imovel, AGORA)
        if caso[campo] is None:
            assert obtido is None, campo
        else:
            assert obtido == pytest.approx(caso[campo]), campo


def test_vetores_dao_o_mesmo_resultado_no_javascript():
    node = shutil.which("node")
    if node is None or not (PASTA.parents[1] / "app" / "js" / "dominio" / "filtros.js").exists():
        pytest.skip("node ou o app não estão disponíveis")
    r = subprocess.run(
        [node, str(PASTA / "conferir_vetores_js.mjs")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0, r.stdout + r.stderr


# --------------------------------------------------------------------------- #
# Propriedades sobre uma massa aleatória (semente fixa)
# --------------------------------------------------------------------------- #


def _talvez(rng, valor, chance=0.2):
    return None if rng.random() < chance else valor


def _imovel_aleatorio(rng: random.Random, i: int) -> dict:
    pracas = []
    for n in range(1, rng.choice([1, 2, 3, 3])):
        data = AGORA + timedelta(hours=rng.randint(-900, 900))
        pracas.append(
            {
                "n": n,
                "data": _talvez(rng, iso(data)),
                "lance_min": _talvez(rng, rng.randint(1, 40) * 50_000.0),
            }
        )
    d = {
        "id": f"teste-{i:04d}",
        "titulo": rng.choice(["Sítio com represa", "Chácara Boa Água", "Fazenda", "Gleba"]),
        "tipo": rng.choice(TIPOS),
        "modalidade": rng.choice(MODALIDADES),
        "status": rng.choice(["aberto"] * 8 + ["suspenso", "removido"]),
        "ibge": _talvez(rng, rng.choice([3504107, 3550308])),
        "mesorregiao": _talvez(rng, rng.choice(["Bauru", "Campinas"])),
        "area_ha": _talvez(rng, rng.randint(1, 200) / 2),
        "area_construida_m2": _talvez(rng, rng.choice([0.0, 90.0]), 0.5),
        "dist_capital_km": _talvez(rng, rng.randint(0, 600)),
        "avaliacao": _talvez(rng, rng.randint(1, 40) * 50_000.0),
        "lance_min": _talvez(rng, rng.randint(1, 40) * 50_000.0),
        "ocupacao": _talvez(rng, rng.choice(["ocupado", "desocupado"]), 0.5),
        "nota": _talvez(rng, rng.randint(0, 100)),
        "primeira_vez": _talvez(rng, f"2026-12-{rng.randint(1, 28):02d}"),
        "sinais": rng.sample(SINAIS, rng.randint(0, 2)),
        "pracas": pracas,
    }
    return {k: v for k, v in d.items() if v not in (None, [])}


@pytest.fixture(scope="module")
def massa() -> list[dict]:
    rng = random.Random(20270110)
    return [_imovel_aleatorio(rng, i) for i in range(400)]


def _ids(lista, filtro):
    return {i["id"] for i in lista if filtros.passa(i, filtro, AGORA)}


RESTRICOES = [
    {"modalidades": ["judicial"]},
    {"preco_min": 500_000},
    {"preco_max": 900_000},
    {"area_min_ha": 10},
    {"area_max_ha": 60},
    {"dist_max_km": 200},
    {"mesorregioes": ["Bauru"]},
    {"municipios": [3504107]},
    {"desagio_min_pct": 20},
    {"dias_ate_leilao_max": 12},
    {"ocupacao": "nao_ocupado"},
    {"com_construcao": True},
    {"nota_min": 50},
    {"excluir_sinais": ["ocupado", "fracao_ideal"]},
    {"texto_inclui": ["sitio"]},
    {"texto_exclui": ["agua"]},
]


@pytest.mark.parametrize("restricao", RESTRICOES, ids=[next(iter(r)) for r in RESTRICOES])
def test_restricao_so_reduz_e_incompletos_so_amplia(massa, restricao):
    padrao = _ids(massa, filtros.filtro_padrao())
    com_incompletos = _ids(massa, restricao)
    sem_incompletos = _ids(massa, {**restricao, "incluir_incompletos": False})
    assert sem_incompletos <= com_incompletos <= padrao
    assert com_incompletos < padrao, "a restrição deveria eliminar algo na massa de teste"


def test_filtro_padrao_e_igual_a_filtro_vazio(massa):
    padrao = _ids(massa, filtros.filtro_padrao())
    assert padrao == _ids(massa, {}) == _ids(massa, None)
    assert padrao < _ids(massa, {"incluir_encerrados": True})
    assert all(i["tipo"] != "terreno" for i in massa if i["id"] in padrao)


@pytest.mark.parametrize("criterio", filtros.CRITERIOS_ORDENACAO)
def test_ordenacao_nao_depende_da_ordem_de_entrada(massa, criterio):
    saida = filtros.ordenar(massa, criterio, AGORA)
    embaralhada = massa[:]
    random.Random(1).shuffle(embaralhada)
    assert filtros.ordenar(embaralhada, criterio, AGORA) == saida
    assert filtros.ordenar(saida, criterio, AGORA) == saida
    assert sorted(i["id"] for i in saida) == sorted(i["id"] for i in massa)


@pytest.mark.parametrize(
    "criterio,valor,sentido",
    [
        ("preco_asc", filtros.lance_vigente, 1),
        ("preco_desc", filtros.lance_vigente, -1),
        ("preco_ha", filtros.preco_ha, 1),
        ("desagio", filtros.desagio_pct, -1),
        ("distancia", lambda i, _agora: i.get("dist_capital_km"), 1),
    ],
)
def test_ordenacao_e_monotona_e_ausentes_vao_para_o_fim(massa, criterio, valor, sentido):
    valores = [valor(i, AGORA) for i in filtros.ordenar(massa, criterio, AGORA)]
    presentes = [v for v in valores if v is not None]
    assert 0 < len(presentes) < len(valores)
    assert valores[: len(presentes)] == presentes
    assert presentes == sorted(presentes, reverse=sentido < 0)


def test_funcoes_nao_alteram_a_entrada(massa):
    antes = copy.deepcopy(massa)
    filtro = {"tipos": [" sitio ", "sitio"], "municipios": ["3504107"], "texto_inclui": ["Sítio"]}
    filtro_antes = copy.deepcopy(filtro)
    for imovel in massa:
        filtros.passa(imovel, filtro, AGORA)
        proxima = filtros.proxima_praca(imovel, AGORA)
        if proxima:
            proxima["lance_min"] = -1
    filtros.ordenar(massa, "relevancia", AGORA)
    assert massa == antes
    assert filtro == filtro_antes


# --------------------------------------------------------------------------- #
# Interface e detalhes que o contrato não fixa
# --------------------------------------------------------------------------- #


def test_filtro_padrao_devolve_copia_nova():
    f = filtros.filtro_padrao()
    f["tipos"].append("sitio")
    g = filtros.filtro_padrao()
    assert g["tipos"] == [] and g["excluir_sinais"] == []
    assert g["ativo"] is True and g["notificar"] is True
    assert g["incluir_incompletos"] is True and g["incluir_encerrados"] is False
    assert g["ocupacao"] == "qualquer" and g["com_construcao"] is None


def test_aceita_imovel_como_objeto():
    imovel = Imovel(
        id="x-1",
        fonte="x",
        url="https://exemplo.invalid/1",
        titulo="Sítio",
        tipo="sitio",
        area_ha=5,
        avaliacao=1_000_000,
        pracas=[Praca(1, "2027-01-20T14:00:00-03:00", 500_000)],
    )
    assert filtros.proxima_praca(imovel, AGORA)["n"] == 1
    assert filtros.lance_vigente(imovel, AGORA) == 500_000
    assert filtros.desagio_pct(imovel, AGORA) == 50
    assert filtros.preco_ha(imovel, AGORA) == 100_000
    assert filtros.passa(imovel, {"tipos": ["sitio"]}, AGORA)
    assert filtros.ordenar([imovel], "data", AGORA)[0]["id"] == "x-1"


def test_tipos_errados_de_argumento_geram_erro_claro():
    with pytest.raises(TypeError, match="imóvel"):
        filtros.passa(None, {}, AGORA)
    with pytest.raises(TypeError, match="filtro"):
        filtros.passa({"id": "a"}, ["sitio"], AGORA)


def test_agora_sem_fuso_vale_como_brasilia():
    imovel = {"pracas": [{"n": 1, "data": "2027-01-10T12:00:00-03:00"}]}
    assert filtros.proxima_praca(imovel, datetime(2027, 1, 10, 12, 0)) is not None
    assert filtros.proxima_praca(imovel, datetime(2027, 1, 10, 12, 1)) is None
    assert filtros.proxima_praca(imovel, datetime(2027, 1, 10, 12, 1, tzinfo=BRT)) is None


def test_data_ilegivel_vale_como_sem_data():
    imovel = {"pracas": [{"n": 1, "data": "a definir", "lance_min": 10}]}
    assert filtros.proxima_praca(imovel, AGORA)["n"] == 1
    assert not filtros.passa(imovel, {"dias_ate_leilao_max": 5, "incluir_incompletos": False}, AGORA)


def test_mesma_data_escolhe_a_menor_praca():
    data = "2027-01-20T14:00:00-03:00"
    imovel = {"pracas": [{"n": 2, "data": data}, {"n": 1, "data": data}]}
    assert filtros.proxima_praca(imovel, AGORA)["n"] == 1


def test_valor_de_filtro_com_tipo_errado_vale_como_ausente():
    normalizado = filtros.normalizar_filtro(
        {
            "preco_max": "100",
            "nota_min": True,
            "tipos": "sitio",
            "ocupacao": "talvez",
            "com_construcao": "sim",
            "municipios": ["3504107", 3550308, "x", 1.5],
            "texto_inclui": ["  ", " represa "],
        }
    )
    assert normalizado["preco_max"] is None and normalizado["nota_min"] is None
    assert normalizado["tipos"] == [] and normalizado["texto_inclui"] == ["represa"]
    assert normalizado["ocupacao"] == "qualquer" and normalizado["com_construcao"] is None
    assert normalizado["municipios"] == [3504107, 3550308]


def test_prazo_com_encerrado_segue_incluir_incompletos():
    """Interpretação igual à do app: sem próxima praça, não há data para comparar."""
    imovel = {"pracas": [{"n": 1, "data": "2027-01-05T14:00:00-03:00"}]}
    filtro = {"incluir_encerrados": True, "dias_ate_leilao_max": 5}
    assert filtros.passa(imovel, filtro, AGORA)
    assert not filtros.passa(imovel, {**filtro, "incluir_incompletos": False}, AGORA)


def test_criterio_desconhecido_vale_como_relevancia(massa):
    assert filtros.ordenar(massa, "outro", AGORA) == filtros.ordenar(massa, "relevancia", AGORA)
