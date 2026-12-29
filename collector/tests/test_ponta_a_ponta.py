"""Ponta a ponta: fonte falsa -> executar_coleta -> consolidar em vários dias -> validar."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from garimpo import cli
from garimpo.fontes.base import Fonte
from garimpo.modelo import BRT, Imovel, Praca, iso
from garimpo.rede import ClienteFalso
from garimpo.repositorio import AVISO_VAZIO, consolidar, executar_coleta

COLETOR = Path(__file__).resolve().parents[1]
DIA_1 = datetime(2027, 1, 4, 8, 0, tzinfo=BRT)


def _data(mes: int, dia: int, ano: int = 2027) -> str:
    return iso(datetime(ano, mes, dia, 14, 0, tzinfo=BRT))


class FonteFalsa(Fonte):
    """Não é registrada: assim não aparece para os demais testes."""

    url_base = "https://fonte.invalid/"

    def __init__(self, identificador: str, prioridade: int):
        self.id = self.nome = identificador
        self.prioridade = prioridade
        self.anuncios: list[Imovel] = []
        self.falha = False
        self.aviso = None

    def coletar(self, cliente):
        if self.falha:
            raise RuntimeError("fonte fora do ar")
        yield from self.anuncios


def _anuncio(fonte: str, chave: str, titulo: str, descricao: str, pracas: list[Praca], **campos) -> Imovel:
    campos.setdefault("modalidade", "judicial")
    return Imovel(id=f"{fonte}-{chave}", fonte=fonte, url=f"https://{fonte}.invalid/lote/{chave}",
                  titulo=titulo, descricao=descricao, pracas=pracas, **campos)


def _sitio(fonte: str) -> Imovel:
    return _anuncio(
        fonte, "sitio", "Sítio em Atibaia - SP",
        "Sítio com 5 hectares no município de Atibaia - SP, casa sede e nascente. "
        "Matrícula nº 12.345 do Cartório de Registro de Imóveis de Atibaia.",
        [Praca(1, _data(1, 10), 800_000), Praca(2, _data(1, 25), 400_000)],
        avaliacao=800_000, categoria_fonte="Rural")


def _chacara() -> Imovel:
    return _anuncio("alfa", "chacara", "Chácara em Bragança Paulista - SP",
                    "Chácara de 3.000 m² no município de Bragança Paulista - SP.",
                    [Praca(0, _data(1, 8), 250_000)], avaliacao=300_000, categoria_fonte="Rural")


def _fazenda() -> Imovel:
    return _anuncio("alfa", "fazenda", "Fazenda em Itu - SP",
                    "Fazenda com 120 hectares no município de Itu - SP.",
                    [Praca(0, None, 3_000_000)], categoria_fonte="Rural")


def _gleba() -> Imovel:
    return _anuncio("beta", "gleba", "Gleba de terras em Itapetininga - SP",
                    "Gleba rural com 20 alqueires paulistas no município de Itapetininga - SP.",
                    [Praca(0, _data(3, 15), 900_000)], categoria_fonte="Rural")


def _fora_do_escopo() -> list[Imovel]:
    return [
        _anuncio("alfa", "apto", "Apartamento em São Paulo - SP",
                 "Apartamento de 60 m² com uma vaga, na Vila Mariana, São Paulo - SP.",
                 [Praca(0, _data(2, 1), 400_000)], categoria_fonte="Apartamento"),
        _anuncio("alfa", "mg", "Fazenda em Uberaba - MG",
                 "Fazenda com 300 hectares no município de Uberaba - MG.",
                 [Praca(0, _data(2, 1), 5_000_000)], uf="MG", municipio="Uberaba",
                 categoria_fonte="Rural"),
    ]


def _ler(pasta: Path, nome: str):
    return json.loads((pasta / nome).read_text("utf-8"))


def _validar(pasta: Path) -> subprocess.CompletedProcess:
    ambiente = {**os.environ, "PYTHONPATH": str(COLETOR)}
    return subprocess.run([sys.executable, "-m", "garimpo", "validar", "--dados", str(pasta)],
                          cwd=COLETOR, env=ambiente, capture_output=True, text=True, timeout=120)


class Cenario:
    def __init__(self, pasta: Path):
        self.pasta = pasta
        self.alfa = FonteFalsa("alfa", 40)
        self.beta = FonteFalsa("beta", 80)

    def rodar(self, agora: datetime) -> tuple[dict, dict, list]:
        resultado = executar_coleta([self.alfa, self.beta], ClienteFalso({}), agora)
        resumo = consolidar(self.pasta, resultado, agora)
        imoveis = {d["id"]: d for d in _ler(self.pasta, "imoveis.json")}
        eventos = [e for e in _ler(self.pasta, "mudancas.json") if e["quando"] == iso(agora)]
        conferencia = _validar(self.pasta)
        assert conferencia.returncode == 0, conferencia.stdout + conferencia.stderr
        return resumo, imoveis, eventos


def _por_tipo(eventos: list) -> set[tuple[str, str]]:
    return {(e["tipo"], e["id"]) for e in eventos}


def test_varios_dias_de_coleta(tmp_path):
    c = Cenario(tmp_path)

    # Dia 1: só entram os rurais paulistas, e o sítio repetido vira um registro só.
    c.alfa.anuncios = [_sitio("alfa"), _chacara(), _fazenda(), *_fora_do_escopo()]
    c.beta.anuncios = [_sitio("beta"), _gleba()]
    resumo, imoveis, eventos = c.rodar(DIA_1)
    assert set(imoveis) == {"alfa-sitio", "alfa-chacara", "alfa-fazenda", "beta-gleba"}
    assert resumo["novos"] == 4 and resumo["abertos"] == 4
    assert {e["tipo"] for e in eventos} == {"novo"}
    sitio = imoveis["alfa-sitio"]
    assert [o["id"] for o in sitio["outras_fontes"]] == ["beta-sitio"]
    assert (sitio["municipio"], sitio["tipo"], sitio["area_ha"]) == ("Atibaia", "sitio", 5.0)
    assert (sitio["proxima_data"], sitio["lance_min"], sitio["desagio_pct"]) == (_data(1, 10), 800_000, 0)
    assert "preco_vil_risco" not in sitio.get("sinais", [])
    linhas = (tmp_path / "imoveis.json").read_text("utf-8").splitlines()
    assert linhas[0] == "[" and linhas[-1] == "]" and len(linhas) == len(imoveis) + 2
    feed = _ler(tmp_path, "feed.json")
    assert feed["n"] == 4 and feed["ex"] is False
    assert [x["i"] for x in feed["itens"]] == ["alfa-chacara", "alfa-sitio", "beta-gleba", "alfa-fazenda"]
    assert set(feed["itens"][0]) == set("itmkalvdposxu")
    meta = _ler(tmp_path, "meta.json")
    assert [(f["id"], f["ok"]) for f in meta["fontes"]] == [("alfa", True), ("beta", True)]

    # A mesma coleta repetida no mesmo dia não gera evento.
    resumo, _, eventos = c.rodar(DIA_1 + timedelta(hours=1))
    assert eventos == [] and resumo["novos"] == resumo["alterados"] == 0

    # Dia 11: passou a 1ª praça do sítio e a única da chácara.
    resumo, imoveis, eventos = c.rodar(DIA_1 + timedelta(days=7))
    assert _por_tipo(eventos) == {("preco", "alfa-sitio"), ("status", "alfa-chacara")}
    sitio = imoveis["alfa-sitio"]
    assert (sitio["proxima_data"], sitio["lance_min"], sitio["desagio_pct"]) == (_data(1, 25), 400_000, 50)
    assert imoveis["alfa-chacara"]["status"] == "encerrado"
    assert resumo["encerrados"] == 1 and resumo["abertos"] == 3
    assert "alfa-chacara" not in [x["i"] for x in _ler(tmp_path, "feed.json")["itens"]]

    # Dia 12: a fonte beta falha. O que só ela tem não é dado como removido.
    c.beta.falha = True
    resumo, imoveis, eventos = c.rodar(DIA_1 + timedelta(days=8))
    assert imoveis["beta-gleba"]["status"] == "aberto" and resumo["removidos"] == 0
    assert eventos == []
    saude = {f["id"]: f for f in _ler(tmp_path, "meta.json")["fontes"]}
    assert saude["beta"]["ok"] is False and "fonte fora do ar" in saude["beta"]["erro"]
    assert imoveis["alfa-sitio"]["outras_fontes"][0]["id"] == "beta-sitio"

    # Dia 13: beta devolve zero itens e avisa do próprio problema. Nada é removido.
    c.beta.falha, c.beta.anuncios, c.beta.aviso = False, [], "base parada há 9 dias"
    _, imoveis, eventos = c.rodar(DIA_1 + timedelta(days=9))
    assert imoveis["beta-gleba"]["status"] == "aberto" and eventos == []
    saude = {f["id"]: f for f in _ler(tmp_path, "meta.json")["fontes"]}
    assert saude["beta"]["aviso"] == f"{AVISO_VAZIO}; base parada há 9 dias"

    # Dia 14: beta volta a ser lida e a gleba sumiu.
    c.beta.anuncios, c.beta.aviso = [_sitio("beta")], None
    resumo, imoveis, eventos = c.rodar(DIA_1 + timedelta(days=10))
    assert _por_tipo(eventos) == {("removido", "beta-gleba")} and resumo["removidos"] == 1
    assert imoveis["beta-gleba"]["status"] == "removido"

    # Dia 15: a gleba reaparece.
    c.beta.anuncios = [_sitio("beta"), _gleba()]
    _, imoveis, eventos = c.rodar(DIA_1 + timedelta(days=11))
    assert _por_tipo(eventos) == {("voltou", "beta-gleba")}
    assert imoveis["beta-gleba"]["status"] == "aberto"
    assert imoveis["beta-gleba"]["primeira_vez"] == "2027-01-04"

    # Mais de 45 dias depois, o que a fonte já não lista e tem leilão antigo sai da base.
    c.alfa.anuncios, c.beta.anuncios = [_fazenda()], [_gleba()]
    _, imoveis, _ = c.rodar(DIA_1 + timedelta(days=75))
    assert set(imoveis) == {"alfa-fazenda", "beta-gleba"}
    assert imoveis["beta-gleba"]["status"] == "encerrado"


def test_sinal_derivado_acompanha_a_praca_quando_a_fonte_falha(tmp_path):
    c = Cenario(tmp_path)
    anuncio = _sitio("alfa")
    anuncio.pracas[1].lance_min = 300_000
    c.alfa.anuncios = [anuncio]
    _, imoveis, _ = c.rodar(DIA_1)
    antes = imoveis["alfa-sitio"]
    assert "preco_vil_risco" not in antes.get("sinais", [])

    c.alfa.falha = True
    _, imoveis, eventos = c.rodar(DIA_1 + timedelta(days=7))
    depois = imoveis["alfa-sitio"]
    assert depois["lance_min"] == 300_000 and "preco_vil_risco" in depois["sinais"]
    assert depois["nota"] != antes["nota"]
    assert _por_tipo(eventos) == {("preco", "alfa-sitio")}


def test_coletar_baixa_capas_antes_de_consolidar_e_publica_o_aviso(tmp_path, monkeypatch, capsys):
    fonte = FonteFalsa("alfa", 40)
    fonte.anuncios, fonte.aviso = [_sitio("alfa")], "1 registro(s) descartado(s)"
    chamadas = []

    def capas_falsas(imoveis, cliente, dados, **_):
        chamadas.append(([i.id for i in imoveis], (dados / "imoveis.json").exists()))
        for imovel in imoveis:
            imovel.fotos = [f"fotos/{imovel.id}.webp"]
        return {"novas": 1, "existentes": 0, "falhas": 0, "grades": 1}

    monkeypatch.setattr("garimpo.capas.baixar_capas", capas_falsas)
    monkeypatch.setattr(cli, "_carregar_fontes", lambda: {"alfa": fonte})
    assert cli.main(["coletar", "--dados", str(tmp_path), "--agora", iso(DIA_1)]) == 0

    assert chamadas == [(["alfa-sitio"], False)]
    assert _ler(tmp_path, "imoveis.json")[0]["fotos"] == ["fotos/alfa-sitio.webp"]
    assert _ler(tmp_path, "meta.json")["fontes"][0]["aviso"] == "1 registro(s) descartado(s)"
    assert "Capas: 1 novas" in capsys.readouterr().out
