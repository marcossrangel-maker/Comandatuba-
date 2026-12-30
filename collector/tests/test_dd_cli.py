"""Comando ``dd``. Sem rede: ``--sem-rede`` ou :class:`ClienteFalso` no lugar dos clientes."""
import json
import re

import pytest

from garimpo import cli
from garimpo.dd.datajud import VARIAVEL_DA_CHAVE
from garimpo.rede import ClienteFalso, ErroDeRede
from test_cli import rodar as rodar_processo
from test_dd_datajud import cnj, fonte, resposta
from test_dd_motor import EDITAL_FRACAO, EDITAL_LIMPO, EXECUTADO, MATRICULA_LIMPA, PROCESSO, conferir_contrato
from test_dd_pdf import pdf_com_texto

AGORA = "2026-12-29T10:00:00-03:00"


@pytest.fixture(scope="module")
def pasta_de_exemplo(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("exemplo")
    assert cli.main(["exemplo", "--dados", str(pasta), "--agora", AGORA]) == 0
    return pasta


@pytest.fixture
def imovel(pasta_de_exemplo):
    imoveis = json.loads((pasta_de_exemplo / "imoveis.json").read_text(encoding="utf-8"))
    return next(i for i in imoveis if i["modalidade"] == "judicial" and i["status"] == "aberto"
                and {"edital", "matricula"} <= {d["tipo"] for d in i.get("docs", [])})


@pytest.fixture(autouse=True)
def sem_rede_de_verdade(monkeypatch):
    """Qualquer cliente criado sem substituição explícita faz o teste falhar."""
    def proibido():
        raise AssertionError("o teste tentou usar a rede")

    monkeypatch.setattr(cli, "_clientes_dd", proibido)
    monkeypatch.delenv(VARIAVEL_DA_CHAVE, raising=False)


def dd(pasta, ident, *args):
    return cli.main(["dd", ident, "--dados", str(pasta), "--agora", AGORA, *map(str, args)])


def ler(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


def test_sem_doc_e_sem_rede_usa_os_documentos_do_registro(pasta_de_exemplo, imovel, tmp_path, capsys):
    saida = tmp_path / "r.json"
    capsys.readouterr()
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede", "--saida", saida) == 0
    (linha,) = capsys.readouterr().out.strip().splitlines()
    assert re.match(r"Semáforo: (amarelo|vermelho)\. Achados: \d+ crítico\(s\), \d+ de atenção, ", linha)
    assert str(saida) in linha and "Documentos lidos: 0 de" in linha
    r = ler(saida)
    assert r["id"] == imovel["id"] and r["gerado_em"] == AGORA
    assert [d["url"] for d in r["documentos"]] and all(not d["lido"] for d in r["documentos"])
    assert all("sem acesso à internet" in d["obs"] and "anexe ao pedido" in d["obs"] for d in r["documentos"])
    # nos limites, os documentos não baixados pelo mesmo motivo saem numa linha só
    nao_baixados = [x for x in r["limites"] if "não foi possível baixar" in x]
    assert len(nao_baixados) == 1 and "sem acesso à internet" in nao_baixados[0]
    if len(r["documentos"]) > 1:
        assert "os documentos desta vez" in nao_baixados[0] and "Abra cada link" in nao_baixados[0]
    assert r["consultas"][0]["feita"] is False and "sem acesso à internet" in r["consultas"][0]["motivo"]


def test_saida_padrao_fica_em_dd_dentro_dos_dados(pasta_de_exemplo, imovel):
    antes = (pasta_de_exemplo / "imoveis.json").read_bytes()
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede") == 0
    assert ler(pasta_de_exemplo / "dd" / f"{imovel['id']}.json")["id"] == imovel["id"]
    assert (pasta_de_exemplo / "imoveis.json").read_bytes() == antes
    assert not list((pasta_de_exemplo / "dd").glob("*.tmp"))


def test_com_doc_local_em_texto_e_pdf(pasta_de_exemplo, imovel, tmp_path, capsys):
    edital = tmp_path / "edital.pdf"
    edital.write_bytes(pdf_com_texto([EDITAL_FRACAO.replace("\u2013", "-").splitlines()]))
    matricula = tmp_path / "matricula.txt"
    matricula.write_bytes(MATRICULA_LIMPA.encode("cp1252"))
    saida = tmp_path / "sub" / "r.json"
    pedido = tmp_path / "pedido.json"
    pedido.write_text(json.dumps({"id": imovel["id"], "nivel": "aprofundada", "obs": "atenção"}), encoding="utf-8")
    capsys.readouterr()
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede", "--doc", f"edital={edital}", "--doc",
              f"matrícula={matricula}", "--pedido", pedido, "--saida", saida) == 0
    impresso = capsys.readouterr()
    assert impresso.out.startswith("Semáforo: vermelho.") and "Documentos lidos: 2 de 2" in impresso.out
    assert EXECUTADO not in impresso.out + impresso.err
    r = ler(saida)
    assert any(a["id"] == "fracao_ideal" for a in r["achados"])
    assert all("url" not in d for d in r["documentos"])
    assert any("aprofundada" in x for x in r["limites"])


def test_com_rede_simulada_baixa_e_consulta(pasta_de_exemplo, imovel, tmp_path, monkeypatch):
    urls = {d["tipo"]: d["url"] for d in imovel["docs"]}
    documentos = ClienteFalso({
        urls["edital"]: pdf_com_texto([EDITAL_LIMPO.splitlines()]),
        urls["matricula"]: "<html><body>Faça login</body></html>",
        r"laudo": ErroDeRede("u", 503, "http"),
    })
    datajud = ClienteFalso({r"api_publica_tjsp": resposta(fonte())})
    monkeypatch.setattr(cli, "_clientes_dd", lambda: (documentos, datajud))
    monkeypatch.setenv(VARIAVEL_DA_CHAVE, "chave-de-teste")
    saida = tmp_path / "r.json"
    assert dd(pasta_de_exemplo, imovel["id"], "--saida", saida) == 0
    r = ler(saida)
    por_tipo = {d["tipo"]: d for d in r["documentos"]}
    assert por_tipo["edital"]["lido"] and por_tipo["edital"]["paginas"] == 1
    assert not por_tipo["matricula"]["lido"] and "página da internet" in por_tipo["matricula"]["obs"]
    if "laudo" in urls:
        assert "HTTP 503" in por_tipo["laudo"]["obs"]
    # o número consultado é o do edital, que prevalece sobre o do anúncio
    assert r["consultas"][0]["feita"] and r["fatos"]["processo"] == PROCESSO
    assert datajud.chamadas[0]["json"]["query"]["match"]["numeroProcesso"] == re.sub(r"\D", "", PROCESSO)


def test_url_em_doc_sem_rede_e_download_com_erro(pasta_de_exemplo, imovel, tmp_path, monkeypatch):
    saida = tmp_path / "r.json"
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede", "--doc", "edital=https://x.test/e.pdf",
              "--saida", saida) == 0
    como = "Abra o link, baixe o arquivo e anexe ao pedido para que ele seja lido."
    assert ler(saida)["documentos"][0]["obs"] == (
        "Não foi possível baixar o documento desta vez (sem acesso à internet). " + como)
    monkeypatch.setattr(cli, "_clientes_dd", lambda: (ClienteFalso({}), ClienteFalso({})))
    assert dd(pasta_de_exemplo, imovel["id"], "--doc", "edital=https://x.test/e.pdf", "--saida", saida) == 0
    r = ler(saida)
    assert r["documentos"][0]["obs"] == (
        "Não foi possível baixar o documento desta vez (o servidor respondeu com erro, HTTP 404). " + como)
    # nos limites, o motivo que já diz "não foi possível" não repete a abertura
    assert any(x.startswith("Edital: não foi possível baixar o documento desta vez") for x in r["limites"])
    assert r["consultas"][0]["motivo"] in ("chave do DataJud não configurada", "sem número de processo para consultar")


def test_resultado_do_comando_cumpre_o_contrato(pasta_de_exemplo, tmp_path):
    imoveis = json.loads((pasta_de_exemplo / "imoveis.json").read_text(encoding="utf-8"))
    escolhidos = {}
    for i in imoveis:
        escolhidos.setdefault((i["modalidade"], tuple(i.get("sinais", []))[:1]), i["id"])
    for n, ident in enumerate(escolhidos.values()):
        saida = tmp_path / f"{n}.json"
        assert dd(pasta_de_exemplo, ident, "--sem-rede", "--saida", saida) == 0
        conferir_contrato(ler(saida))


@pytest.mark.parametrize("args", [
    ["--doc", "edital"],
    ["--doc", "escritura=x.txt"],
    ["--doc", "edital=/nao/existe.pdf"],
    ["--pedido", "/nao/existe.json"],
    ["--agora", "ontem"],
])
def test_erros_de_uso(pasta_de_exemplo, imovel, args, capsys):
    assert cli.main(["dd", imovel["id"], "--dados", str(pasta_de_exemplo), "--sem-rede", *args]) == 2
    assert "Erro:" in capsys.readouterr().err


def test_outros_erros_de_uso(pasta_de_exemplo, imovel, tmp_path):
    assert dd(pasta_de_exemplo, "nao-existe", "--sem-rede") == 2
    assert dd(pasta_de_exemplo, "../fora", "--sem-rede") == 2
    assert dd(tmp_path, imovel["id"], "--sem-rede") == 2
    base = (pasta_de_exemplo / "imoveis.json")
    antes = base.read_bytes()
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede", "--saida", base) == 2
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede", "--saida", tmp_path) == 2
    assert base.read_bytes() == antes
    pedido = tmp_path / "pedido.json"
    pedido.write_text('{"id": "outro"}', encoding="utf-8")
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede", "--pedido", pedido) == 2


def test_pedido_com_numero_de_processo_informado(pasta_de_exemplo, tmp_path):
    imoveis = ler(pasta_de_exemplo / "imoveis.json")
    alvo = next(i for i in imoveis if i.get("modalidade") == "judicial")
    alvo.update(processo=None, docs=[])
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / "imoveis.json").write_text(json.dumps([alvo]), encoding="utf-8")
    numero = cnj(sequencial="0010456", ano="2023", jtr="826", origem="0140")
    pedido, saida = tmp_path / "pedido.json", tmp_path / "r.json"
    pedido.write_text(json.dumps({"id": alvo["id"], "processo_informado": numero}), encoding="utf-8")
    assert dd(dados, alvo["id"], "--sem-rede", "--pedido", pedido, "--saida", saida) == 0
    r = ler(saida)
    assert r["fatos"]["processo"] == numero and "informado por quem pediu" in r["fatos"]["processo_origem"]
    consulta, da_pagina = r["consultas"]
    assert da_pagina["base"] == cli.BASE_DA_PAGINA_OFICIAL and not da_pagina["feita"]
    assert consulta["feita"] is False and "sem acesso à internet" in consulta["motivo"]  # e não "sem número"


def test_processo_informado_vai_ao_datajud(pasta_de_exemplo, tmp_path, monkeypatch):
    alvo = next(i for i in ler(pasta_de_exemplo / "imoveis.json") if i.get("modalidade") == "judicial")
    alvo.update(processo=None, docs=[])
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / "imoveis.json").write_text(json.dumps([alvo]), encoding="utf-8")
    datajud = ClienteFalso({r"api_publica_tjsp": resposta(fonte())})
    monkeypatch.setattr(cli, "_clientes_dd", lambda: (ClienteFalso({}), datajud))
    monkeypatch.setenv(VARIAVEL_DA_CHAVE, "chave-de-teste")
    pedido, saida = tmp_path / "pedido.json", tmp_path / "r.json"
    pedido.write_text(json.dumps({"id": alvo["id"], "processo_informado": PROCESSO}), encoding="utf-8")
    assert dd(dados, alvo["id"], "--pedido", pedido, "--saida", saida) == 0
    r = ler(saida)
    assert r["consultas"][0]["feita"] and "informado por quem pediu" in r["fatos"]["processo_origem"]
    assert datajud.chamadas[0]["json"]["query"]["match"]["numeroProcesso"] == re.sub(r"\D", "", PROCESSO)


def test_arquivo_binario_e_registrado_como_nao_lido(pasta_de_exemplo, imovel, tmp_path):
    imagem = tmp_path / "matricula.jpg"
    imagem.write_bytes(b"\xff\xd8\xff\x00\x00" * 100)
    saida = tmp_path / "r.json"
    assert dd(pasta_de_exemplo, imovel["id"], "--sem-rede", "--doc", f"matricula={imagem}", "--saida", saida) == 0
    assert ler(saida)["documentos"][0]["obs"].startswith("Formato não reconhecido")


def test_ajuda_e_processo_de_verdade(tmp_path):
    r = rodar_processo("dd", "--help")
    assert r.returncode == 0 and "--sem-rede" in r.stdout
    assert rodar_processo("dd", "x", "--dados", tmp_path, "--sem-rede").returncode == 2
