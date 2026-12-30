"""Testes da linha de comando."""
import json
import subprocess
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest

from garimpo import cli
from garimpo.modelo import BRT, Imovel, Praca

RAIZ_COLETOR = Path(__file__).resolve().parents[1]
AGORA = "2027-01-10T12:00:00-03:00"


def rodar(*args):
    return subprocess.run([sys.executable, "-m", "garimpo", *map(str, args)], cwd=RAIZ_COLETOR,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


def gravar(caminho, conteudo):
    caminho.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def base_valida(pasta, exemplo=False):
    """Pasta de dados mínima e correta, escrita à mão."""
    url = "https://exemplo.invalid/lote/1" if exemplo else "https://leiloes.test/lote/1"
    imovel = {
        "id": "f-1", "fonte": "f", "url": url, "titulo": "Sítio em Atibaia", "tipo": "sitio",
        "confianca_rural": 0.9, "uf": "SP", "municipio": "Atibaia", "ibge": 3504107,
        "dist_capital_km": 49, "area_ha": 12.1, "modalidade": "judicial", "avaliacao": 1500000,
        "status": "aberto", "primeira_vez": "2027-01-09", "nota": 80, "sinais": ["ocupado"],
        "pracas": [{"n": 1, "data": "2027-01-02T14:00:00-03:00", "lance_min": 1500000},
                   {"n": 2, "data": "2027-01-15T14:00:00-03:00", "lance_min": 750000}],
    }
    pasta.mkdir(parents=True, exist_ok=True)
    gravar(pasta / "imoveis.json", [imovel])
    gravar(pasta / "meta.json", {
        "versao_esquema": 1, "gerado_em": AGORA, "total": 1, "abertos": 1, "exemplo": exemplo,
        "fontes": [{"id": "f", "nome": "Fonte", "ok": True}]})
    gravar(pasta / "mudancas.json", [
        {"quando": AGORA, "id": "f-1", "tipo": "novo", "titulo": "Sítio em Atibaia"}])
    gravar(pasta / "feed.json", {"g": AGORA, "n": 1, "ex": exemplo, "itens": [{
        "i": "f-1", "t": "sitio", "m": "Atibaia", "k": 49, "a": 12.1, "l": 750000, "v": 1500000,
        "d": "2027-01-15T14:00:00-03:00", "p": 2, "o": "j", "s": 80, "x": "2027-01-09", "u": url}]})
    return imovel


def test_ajuda_em_portugues():
    r = rodar("--help")
    assert r.returncode == 0
    for palavra in ("uso:", "comandos", "coletar", "fontes", "exemplo", "relatorio", "validar"):
        assert palavra in r.stdout
    assert rodar("coletar", "--help").returncode == 0


@pytest.mark.parametrize("args", [
    (), ("inexistente",), ("validar",), ("relatorio",),
    ("validar", "--dados", "/caminho/que/nao/existe"),
    ("relatorio", "--dados", "x", "--dias", "3", "--desde", AGORA),
])
def test_uso_incorreto_sai_com_2(args):
    r = rodar(*args)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "Traceback" not in r.stderr


# --- validar ---------------------------------------------------------------


def test_validar_base_correta(tmp_path):
    base_valida(tmp_path)
    r = rodar("validar", "--dados", tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr


def test_validar_aponta_cada_problema(tmp_path):
    imovel = base_valida(tmp_path)
    imovel.update(id="F_1", tipo="apartamento", modalidade="x", status="y", ibge=3106200,
                  area_ha=-1, sinais=["inventado"], primeira_vez="ontem",
                  proxima_data="2027-01-15T14:00:00",
                  pracas=[{"n": 2, "data": "2027-01-15T14:00:00-03:00"},
                          {"n": 1, "data": "2027-01-02T14:00:00Z", "lance_min": 0}])
    gravar(tmp_path / "imoveis.json", [imovel])
    r = rodar("validar", "--dados", tmp_path)
    assert r.returncode == 1
    for trecho in ("id fora do padrão", "tipo inválido", "modalidade inválido", "status inválido",
                   "ibge fora da tabela", "area_ha precisa ser número positivo",
                   "sinais desconhecidos", "primeira_vez", "proxima_data", "praças fora de ordem",
                   "praça com data fora do padrão", "lance_min que não é número positivo",
                   "não existe em imoveis.json"):
        assert trecho in r.stdout, trecho


def test_validar_acusa_documento_pessoal_guardado(tmp_path):
    imovel = base_valida(tmp_path)
    imovel["descricao"] = "Sítio penhorado do executado, CPF 123.456.789-09."
    imovel["sinais"] = ["ocupado"]
    imovel["sinais_trechos"] = {"ocupado": "Ocupado pela empresa de CNPJ 12.345.678/0001-95"}
    gravar(tmp_path / "imoveis.json", [imovel])
    r = rodar("validar", "--dados", tmp_path)
    assert r.returncode == 1
    assert "descricao traz documento pessoal" in r.stdout
    assert "sinais_trechos.ocupado traz documento pessoal" in r.stdout
    assert "123.456.789-09" not in r.stdout and "12.345.678/0001-95" not in r.stdout  # não repete o dado

    imovel["descricao"] = "Sítio penhorado do executado, CPF ***.***.***-**. CCIR 638.012.004.561-8."
    imovel["sinais_trechos"] = {"ocupado": "Ocupado pela empresa de CNPJ **.***.***/****-**"}
    gravar(tmp_path / "imoveis.json", [imovel])
    r = rodar("validar", "--dados", tmp_path)
    assert "documento pessoal" not in r.stdout


def test_validar_meta_e_feed(tmp_path):
    base_valida(tmp_path)
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    meta.update(total=5, abertos=3)
    gravar(tmp_path / "meta.json", meta)
    feed = json.loads((tmp_path / "feed.json").read_text(encoding="utf-8"))
    feed["itens"][0].update(l=1, m="Itu")
    feed["enchimento"] = "x" * cli.LIMITE_FEED_BYTES
    gravar(tmp_path / "feed.json", feed)
    problemas = "\n".join(cli.validar_pasta(tmp_path))
    for trecho in ("total 5", "abertos 3", "400 KB", "'l' não vem das praças", "'m' difere"):
        assert trecho in problemas, trecho


def test_validar_arquivos_ausentes_ou_quebrados(tmp_path):
    (tmp_path / "imoveis.json").write_text("{quebrado", encoding="utf-8")
    problemas = "\n".join(cli.validar_pasta(tmp_path))
    assert "imoveis.json ilegível" in problemas
    for nome in ("meta.json", "mudancas.json", "feed.json"):
        assert f"{nome} não existe" in problemas


def test_validar_recusa_ficticio_em_base_real(tmp_path):
    imovel = base_valida(tmp_path)
    imovel["url"] = "https://exemplo.invalid/lote/9"
    gravar(tmp_path / "imoveis.json", [imovel])
    assert any("fictícios" in p for p in cli.validar_pasta(tmp_path))


# --- relatorio -------------------------------------------------------------


def test_relatorio(tmp_path):
    pytest.importorskip("garimpo.filtros")
    dados = tmp_path / "data"
    base_valida(dados)
    gravar(tmp_path / "buscas.json", [{"id": "b1", "nome": "Perto", "dist_max_km": 100}])
    gravar(tmp_path / "catalogo.json", [{"id": "f-1", "etapa": "analise"}])
    saida = tmp_path / "saida"
    r = rodar("relatorio", "--dados", dados, "--buscas", tmp_path / "buscas.json",
              "--catalogo", tmp_path / "catalogo.json", "--dias", "2", "--saida", saida,
              "--agora", AGORA)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "1 novo nas suas buscas" in r.stdout
    rel = json.loads((saida / "relatorio.json").read_text(encoding="utf-8"))
    assert rel["periodo"]["de"] == "2027-01-08T12:00:00-03:00"
    assert rel["novos"][0]["nome"] == "Perto"
    assert rel["resumo"]["acompanhados_com_leilao_7d"] == 1
    assert (saida / "relatorio.md").read_text(encoding="utf-8") == rel["texto"]


def test_relatorio_arquivos_opcionais_ausentes_e_invalidos(tmp_path):
    pytest.importorskip("garimpo.filtros")
    base_valida(tmp_path)
    r = rodar("relatorio", "--dados", tmp_path, "--buscas", tmp_path / "nao-ha.json",
              "--agora", AGORA)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "relatorios" / "relatorio.md").exists()
    assert "não encontrado" in r.stderr
    (tmp_path / "ruim.json").write_text('{"a": 1}', encoding="utf-8")
    r = rodar("relatorio", "--dados", tmp_path, "--catalogo", tmp_path / "ruim.json")
    assert r.returncode == 2 and "lista de objetos" in r.stderr
    r = rodar("relatorio", "--dados", tmp_path / "vazia")
    assert r.returncode == 2 and "imoveis.json" in r.stderr


# --- exemplo ---------------------------------------------------------------


def test_exemplo_nao_sobrescreve_base_real(tmp_path):
    base_valida(tmp_path)
    antes = (tmp_path / "imoveis.json").read_text(encoding="utf-8")
    r = rodar("exemplo", "--dados", tmp_path)
    assert r.returncode == 2 and "--forcar" in r.stderr
    assert (tmp_path / "imoveis.json").read_text(encoding="utf-8") == antes


def test_exemplo_nao_sobrescreve_dados_sem_meta(tmp_path):
    (tmp_path / "imoveis.json").write_text("[]", encoding="utf-8")
    assert rodar("exemplo", "--dados", tmp_path).returncode == 2


def test_exemplo_gera_base_valida(tmp_path):
    pytest.importorskip("garimpo.repositorio")
    dados = tmp_path / "data"
    for _ in range(2):  # a segunda vez substitui a demonstração anterior
        r = rodar("exemplo", "--dados", dados, "--quantidade", "60", "--agora", AGORA)
        assert r.returncode == 0, r.stdout + r.stderr
    meta = json.loads((dados / "meta.json").read_text(encoding="utf-8"))
    imoveis = json.loads((dados / "imoveis.json").read_text(encoding="utf-8"))
    assert meta["exemplo"] is True and meta["total"] == len(imoveis)
    assert len(imoveis) == 54  # as 6 repetições entre fontes são fundidas
    assert sum(bool(i.get("outras_fontes")) for i in imoveis) == 6
    r = rodar("validar", "--dados", dados)
    assert r.returncode == 0, r.stdout + r.stderr
    # o histórico fictício precisa sobreviver à gravação, para haver "novos" e "antigos"
    primeiras = {i["primeira_vez"] for i in imoveis}
    assert len(primeiras) > 10


# --- coletar e fontes ------------------------------------------------------


class _FonteBoa:
    id, nome, url_base, prioridade = "boa", "Fonte Boa", "https://boa.test", 1

    def coletar(self, cliente):
        yield Imovel(
            id="boa-1", fonte="boa", url="https://boa.test/1", titulo="Sítio com 10 ha em Atibaia",
            descricao="Sítio na zona rural de Atibaia/SP, com nascente.", municipio="Atibaia",
            modalidade="judicial", area_ha=10.0, avaliacao=900000.0,
            pracas=[Praca(1, "2027-02-01T14:00:00-03:00", 900000.0)])


class _FonteRuim(_FonteBoa):
    id, nome = "ruim", "Fonte Ruim"

    def coletar(self, cliente):
        raise RuntimeError("layout mudou")
        yield  # pragma: no cover


class _FonteExperimental(_FonteBoa):
    id, nome, experimental = "teste", "Fonte em teste", True


def test_selecao_de_fontes():
    registradas = {f.id: f() for f in (_FonteBoa, _FonteRuim, _FonteExperimental)}
    assert [f.id for f in cli._escolher_fontes(registradas, None)] == ["boa", "ruim"]
    assert [f.id for f in cli._escolher_fontes(registradas, "teste, boa")] == ["teste", "boa"]
    with pytest.raises(cli.ErroDeUso, match="desconhecida"):
        cli._escolher_fontes(registradas, "nada")


@pytest.fixture
def coleta(monkeypatch):
    """Prepara ``coletar`` sem rede, com fontes falsas."""
    rede = pytest.importorskip("garimpo.rede")
    pytest.importorskip("garimpo.repositorio")
    fontes = {}
    monkeypatch.setattr(rede, "Cliente", lambda **_: rede.ClienteFalso({}))
    monkeypatch.setattr(cli, "_carregar_fontes", lambda: fontes)
    capas = types.ModuleType("garimpo.capas")
    capas.chamadas = []
    capas.baixar_capas = lambda imoveis, cliente, dados, **_: capas.chamadas.append(len(imoveis))
    capas.limpar_orfas = lambda dados, vivas: 0
    monkeypatch.setitem(sys.modules, "garimpo.capas", capas)

    def configurar(*classes):
        fontes.update({c.id: c() for c in classes})
        return capas

    return configurar


def test_coletar_com_uma_fonte_com_erro(coleta, tmp_path, capsys):
    capas = coleta(_FonteBoa, _FonteRuim, _FonteExperimental)
    codigo = cli.main(["coletar", "--dados", str(tmp_path), "--agora", AGORA])
    saida = capsys.readouterr().out
    assert codigo == 0
    assert "boa" in saida and "erro" in saida and "layout mudou" in saida
    assert "teste" not in saida
    assert capas.chamadas == [1]
    assert cli.validar_pasta(tmp_path) == []


def test_coletar_todas_com_erro_sai_com_1(coleta, tmp_path):
    coleta(_FonteRuim)
    assert cli.main(["coletar", "--dados", str(tmp_path), "--agora", AGORA]) == 1


def test_coletar_sobrevive_a_falha_nas_capas(coleta, tmp_path, capsys):
    capas = coleta(_FonteBoa)

    def explode(*_, **__):
        raise RuntimeError("sem imagem")

    capas.baixar_capas = explode
    assert cli.main(["coletar", "--dados", str(tmp_path), "--agora", AGORA]) == 0
    assert "capas não baixadas" in capsys.readouterr().err
    assert (tmp_path / "imoveis.json").exists()


def test_coletar_sem_capas(coleta, tmp_path):
    capas = coleta(_FonteBoa)
    assert cli.main(["coletar", "--dados", str(tmp_path), "--sem-capas", "--agora", AGORA]) == 0
    assert capas.chamadas == []


def test_coletar_substitui_a_demonstracao(coleta, tmp_path, capsys):
    coleta(_FonteBoa)
    base_valida(tmp_path, exemplo=True)
    assert cli.main(["coletar", "--dados", str(tmp_path), "--agora", AGORA]) == 0
    assert "fictícios" in capsys.readouterr().err
    assert "exemplo.invalid" not in (tmp_path / "imoveis.json").read_text(encoding="utf-8")
    assert cli.validar_pasta(tmp_path) == []


def test_listar_fontes():
    pytest.importorskip("garimpo.fontes.base")
    r = rodar("fontes")
    assert r.returncode == 0, r.stderr


def test_data_invalida(tmp_path):
    base_valida(tmp_path)
    r = rodar("relatorio", "--dados", tmp_path, "--agora", "amanhã")
    assert r.returncode == 2 and "data inválida" in r.stderr


def test_quando_usa_horario_de_brasilia():
    assert cli._quando("2027-01-10T15:00:00+00:00") == datetime(2027, 1, 10, 12, 0, tzinfo=BRT)


def test_dd_de_anuncio_reunido_a_outro_usa_o_registro_que_ficou(tmp_path):
    imovel = base_valida(tmp_path)
    imovel["outras_fontes"] = [{"fonte": "f", "url": "https://leiloes.test/lote/2", "id": "f-2"}]
    gravar(tmp_path / "imoveis.json", [imovel])
    r = rodar("dd", "f-2", "--dados", tmp_path, "--sem-rede", "--agora", AGORA)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((tmp_path / "dd" / "f-2.json").read_text("utf-8"))["id"] == "f-2"
    assert rodar("dd", "f-3", "--dados", tmp_path, "--sem-rede").returncode == 2


def test_validar_acusa_lance_divergente_que_nao_e_menor(tmp_path):
    imovel = base_valida(tmp_path)
    imovel["lance_min"] = 750000
    outro = {"fonte": "Site Fictício", "url": "https://leiloes.test/lote/2", "data": None}
    for lance, codigo in ((700000, 0), (750000, 1)):
        gravar(tmp_path / "imoveis.json", [{**imovel, "lance_divergente": {**outro, "lance_min": lance}}])
        r = rodar("validar", "--dados", tmp_path)
        assert r.returncode == codigo and ("lance_divergente" in r.stdout + r.stderr) == bool(codigo)
