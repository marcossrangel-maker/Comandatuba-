"""A conferência oficial ligada ao resto do coletor: validador, novidades, comando de coleta e análise."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from garimpo import cli
from garimpo.modelo import Imovel, Praca, iso
from garimpo.oficial.aplicar import MOTIVOS, STATUS_POR_SITUACAO
from garimpo.oficial.base import SITUACOES
from garimpo.rede import ClienteFalso, ErroDeRede
from garimpo.repositorio import ResultadoColeta, carregar_imoveis, consolidar
from test_cli import base_valida, gravar
from test_dd_cli import AGORA as AGORA_DD
from test_dd_cli import dd, ler
from test_dd_motor import EDITAL_LIMPO, MATRICULA_LIMPA
from test_dd_pdf import pdf_com_texto
from test_repositorio import INICIO, anuncio, dia

OFICIAL = {"em": "2027-01-10T06:20:00-03:00", "site": "Leiloeiro Exemplo", "lido": True}


# ----- validador ---------------------------------------------------------------------------------

def problemas_com(tmp_path, bloco, **campos):
    imovel = base_valida(tmp_path)
    imovel["oficial"] = bloco
    imovel.update(campos)
    gravar(tmp_path / "imoveis.json", [imovel])
    return "\n".join(cli.validar_pasta(tmp_path))


@pytest.mark.parametrize("bloco", [
    OFICIAL,
    {**OFICIAL, "situacao": "aberto", "situacao_texto": "Aberto para lances", "modalidade": "Judicial",
     "compre_ja": 900000.0, "fonte_ate": "2027-01-15T14:00:00-03:00", "rotulos": ["1º Ciclo", "2º Ciclo"],
     "corrigido": [{"campo": "lance_min", "de": 800000, "para": 750000}, {"campo": "data", "de": None, "para": "2027-01-15T14:00:00-03:00"}],
     "avisos": ["Confira no site."]},
    {**OFICIAL, "metodo": "presenca", "confere": True},
    {"em": "2027-01-10T06:20:00-03:00", "site": "leiloes.test", "lido": False, "motivo": "bloqueio"},
])
def test_bloco_oficial_valido(tmp_path, bloco):
    assert problemas_com(tmp_path, bloco) == ""


@pytest.mark.parametrize("bloco, trecho", [
    ("texto", "oficial precisa ser um objeto"),
    ({**OFICIAL, "em": "ontem"}, "oficial.em"),
    ({**OFICIAL, "site": " "}, "oficial.site"),
    ({**OFICIAL, "lido": "sim"}, "oficial.lido"),
    ({**OFICIAL, "lido": False}, "oficial.motivo desconhecido"),
    ({**OFICIAL, "lido": False, "motivo": "preguiça"}, "oficial.motivo desconhecido"),
    ({**OFICIAL, "motivo": "rede"}, "só cabe quando a página não foi lida"),
    ({**OFICIAL, "metodo": "adivinhação"}, "oficial.metodo"),
    ({**OFICIAL, "situacao": "talvez"}, "oficial.situacao"),
    ({**OFICIAL, "compre_ja": -1}, "oficial.compre_ja"),
    ({**OFICIAL, "fonte_ate": "2027-01-15"}, "oficial.fonte_ate"),
    ({**OFICIAL, "corrigido": [{"campo": "cor", "de": 1, "para": 2}]}, "oficial.corrigido"),
    ({**OFICIAL, "corrigido": [{"campo": "data", "para": None}]}, "oficial.corrigido"),
    ({**OFICIAL, "rotulos": ["só um"]}, "oficial.rotulos"),
    ({**OFICIAL, "avisos": [""]}, "oficial.avisos"),
])
def test_bloco_oficial_invalido(tmp_path, bloco, trecho):
    assert trecho in problemas_com(tmp_path, bloco)


def test_validador_e_etapa_usam_as_mesmas_listas():
    assert set(cli._SITUACOES_OFICIAIS) == set(SITUACOES)
    assert set(cli._MOTIVOS_OFICIAIS) == set(MOTIVOS)
    assert set(STATUS_POR_SITUACAO.values()) <= set(cli.STATUS)
    assert {"data", "lance_min", "avaliacao", "status"} == set(cli._CAMPOS_CORRIGIDOS)


# ----- novidades ------------------------------------------------------------------------------------

def gravar_base(tmp_path, imovel, agora):
    return consolidar(tmp_path, ResultadoColeta(imoveis=[imovel], saude=[], preservar=set()), agora)


def eventos_de(tmp_path, desde):
    historico = json.loads((tmp_path / "mudancas.json").read_text(encoding="utf-8"))
    return [(m["tipo"], m.get("de"), m.get("para")) for m in historico if m["quando"] >= iso(desde)]


def com_oficial(imovel, quando, **bloco):
    imovel.oficial = {"em": iso(quando), "site": "Leiloeiro Exemplo", "lido": True, **bloco}
    return imovel


def calcular(imovel, agora):
    from test_repositorio import enriquecedor

    return enriquecedor(imovel, agora)


def test_correcao_pela_pagina_oficial_nao_vira_novidade_de_preco_nem_de_data(tmp_path):
    ontem, hoje, amanha = INICIO, INICIO + timedelta(days=1), INICIO + timedelta(days=2)
    gravar_base(tmp_path, calcular(anuncio("a", 1), ontem), ontem)

    # hoje a página do leiloeiro passou a ser lida: outro lance e hora um pouco diferente
    corrigido = anuncio("a", 1, pracas=((10, 92000.0), (30, 60000.0)))
    corrigido.pracas[0].data = iso(INICIO.replace(hour=13, minute=57) + timedelta(days=10))
    gravar_base(tmp_path, com_oficial(calcular(corrigido, hoje), hoje), hoje)
    assert eventos_de(tmp_path, hoje) == []
    (na_base,) = carregar_imoveis(tmp_path)
    assert na_base.lance_min == 92000.0 and na_base.oficial["lido"] is True

    # amanhã o site baixa o lance de verdade: aí sim é novidade
    baixou = anuncio("a", 1, pracas=((10, 85000.0), (30, 60000.0)))
    baixou.pracas[0].data = corrigido.pracas[0].data
    gravar_base(tmp_path, com_oficial(calcular(baixou, amanha), amanha), amanha)
    assert eventos_de(tmp_path, amanha) == [("preco", 92000.0, 85000.0)]

    # se a leitura deixar de existir, a volta ao dado da fonte também não é novidade
    depois = amanha + timedelta(days=1)
    gravar_base(tmp_path, calcular(anuncio("a", 1), depois), depois)
    assert eventos_de(tmp_path, depois) == []


def test_fechamento_visto_no_site_e_novidade(tmp_path):
    ontem, hoje = INICIO, INICIO + timedelta(days=1)
    gravar_base(tmp_path, calcular(anuncio("a", 1), ontem), ontem)
    arrematado = com_oficial(calcular(anuncio("a", 1, status="arrematado"), hoje), hoje, situacao="arrematado")
    gravar_base(tmp_path, arrematado, hoje)
    assert eventos_de(tmp_path, hoje) == [("status", "aberto", "arrematado")]


def test_data_passada_que_o_site_passa_a_mostrar_nao_e_mudanca_de_data(tmp_path):
    ontem, hoje, amanha = INICIO, INICIO + timedelta(days=1), INICIO + timedelta(days=2)
    gravar_base(tmp_path, com_oficial(calcular(anuncio("a", 1), ontem), ontem), ontem)
    com_passada = anuncio("a", 1, pracas=((-20, 100000.0), (10, 100000.0), (30, 60000.0)))
    gravar_base(tmp_path, com_oficial(calcular(com_passada, hoje), hoje), hoje)
    assert eventos_de(tmp_path, hoje) == []
    adiado = anuncio("a", 1, pracas=((-20, 100000.0), (12, 100000.0), (30, 60000.0)))
    gravar_base(tmp_path, com_oficial(calcular(adiado, amanha), amanha), amanha)
    assert eventos_de(tmp_path, amanha) == [("data", dia(10), dia(12))]


def test_conferencia_simples_nao_conta_como_troca_de_origem(tmp_path):
    ontem, hoje = INICIO, INICIO + timedelta(days=1)
    gravar_base(tmp_path, calcular(anuncio("a", 1), ontem), ontem)
    baixou = com_oficial(calcular(anuncio("a", 1, pracas=((10, 90000.0), (30, 60000.0))), hoje), hoje, metodo="presenca")
    gravar_base(tmp_path, baixou, hoje)
    assert eventos_de(tmp_path, hoje) == [("preco", 100000.0, 90000.0)]


def test_resumo_da_conferencia_vai_para_o_meta(tmp_path):
    resumo = {"tentados": 3, "lidos": 2, "corrigidos": 1, "fechados": 0, "nao_lidos": {"bloqueio": 1}, "segundos": 4.2}
    resultado = ResultadoColeta(imoveis=[calcular(anuncio("a", 1), INICIO)], saude=[], preservar=set(), oficial=resumo)
    consolidar(tmp_path, resultado, INICIO)
    assert json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))["oficial"] == resumo
    sem = ResultadoColeta(imoveis=[calcular(anuncio("a", 1), INICIO)], saude=[], preservar=set())
    consolidar(tmp_path, sem, INICIO + timedelta(days=1))
    assert "oficial" not in json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))


# ----- comando de coleta --------------------------------------------------------------------------------

def test_conferencia_que_falha_inteira_nao_derruba_a_coleta(monkeypatch, capsys):
    import garimpo.oficial.etapa as etapa

    def quebrada(*args, **kwargs):
        raise RuntimeError("defeito inesperado")

    monkeypatch.setattr(etapa, "complementar", quebrada)
    imoveis = [anuncio("a", 1)]
    resultado = ResultadoColeta(imoveis=imoveis, saude=[], preservar=set())
    cli._conferir_paginas_oficiais(resultado, [], INICIO, 10.0)
    assert resultado.imoveis is imoveis and resultado.oficial is None
    assert "a conferência nas páginas oficiais falhou e foi pulada" in capsys.readouterr().err


def test_conferencia_grava_os_imoveis_e_o_resumo(monkeypatch, capsys):
    import garimpo.oficial.etapa as etapa

    vistos = {}

    def falsa(imoveis, agora, *, anteriores, segundos):
        vistos.update(anteriores=anteriores, segundos=segundos)
        return list(reversed(imoveis)), {"tentados": 2, "lidos": 2, "corrigidos": 0, "fechados": 0, "segundos": 1.0}

    monkeypatch.setattr(etapa, "complementar", falsa)
    a, b = anuncio("a", 1), anuncio("a", 2)
    resultado = ResultadoColeta(imoveis=[a, b], saude=[], preservar=set())
    cli._conferir_paginas_oficiais(resultado, [a], INICIO, 33.0)
    assert resultado.imoveis == [b, a] and resultado.oficial["lidos"] == 2
    assert vistos == {"anteriores": {"a-1": a}, "segundos": 33.0}
    assert "Páginas oficiais: 2 lidas de 2" in capsys.readouterr().out


def test_coletar_tem_a_opcao_das_paginas_oficiais(capsys):
    with pytest.raises(SystemExit):
        cli.main(["coletar", "--help"])
    ajuda = capsys.readouterr().out
    assert "--paginas-oficiais" in ajuda and "--oficial-segundos" in ajuda


# ----- análise (dd): documentos e robots.txt ---------------------------------------------------------------

@pytest.fixture(scope="module")
def pasta_de_exemplo(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("exemplo-oficial")
    assert cli.main(["exemplo", "--dados", str(pasta), "--agora", AGORA_DD]) == 0
    return pasta


@pytest.fixture
def imovel_com_docs(pasta_de_exemplo):
    imoveis = json.loads((pasta_de_exemplo / "imoveis.json").read_text(encoding="utf-8"))
    return next(i for i in imoveis if i["modalidade"] == "judicial" and i["status"] == "aberto"
                and {"edital", "matricula"} <= {d["tipo"] for d in i.get("docs", [])})


def test_documento_em_endereco_vedado_a_robos_nao_e_baixado(pasta_de_exemplo, imovel_com_docs, tmp_path, monkeypatch):
    saida = tmp_path / "r.json"
    documentos = ClienteFalso({
        "https://cdn.vedado.test/robots.txt": "User-agent: *\nDisallow: /\n",
        "https://cdn.vedado.test/lotes/1/edital.pdf": pdf_com_texto([EDITAL_LIMPO.splitlines()]),
        "https://recusa.test/robots.txt": ErroDeRede("u", 403, "http"),
        "https://livre.test/arquivos/edital.pdf": pdf_com_texto([EDITAL_LIMPO.splitlines()]),
    })
    monkeypatch.setattr(cli, "_clientes_dd", lambda: (documentos, ClienteFalso({})))
    assert dd(pasta_de_exemplo, imovel_com_docs["id"], "--saida", saida,
              "--doc", "edital=https://cdn.vedado.test/lotes/1/edital.pdf",
              "--doc", "matricula=https://recusa.test/m.pdf",
              "--doc", "laudo=https://livre.test/arquivos/edital.pdf") == 0
    edital, matricula, laudo = ler(saida)["documentos"]
    assert not edital["lido"] and "o site não permite que robôs baixem este arquivo" in edital["obs"]
    assert "anexe ao pedido" in edital["obs"]
    assert not matricula["lido"] and "o site bloqueou o acesso automatizado" in matricula["obs"]
    assert laudo["lido"]
    pedidos = [c["url"] for c in documentos.chamadas]
    assert "https://cdn.vedado.test/lotes/1/edital.pdf" not in pedidos and "https://recusa.test/m.pdf" not in pedidos
    assert pedidos.count("https://livre.test/robots.txt") == 1


def test_clientes_da_analise_se_identificam(monkeypatch):
    from garimpo.oficial.robos import AGENTE

    documentos, _ = cli._clientes_dd()
    assert documentos.sessao.headers["User-Agent"] == AGENTE and documentos.intervalo_por_host >= 2.0


# ----- análise (dd): releitura da página do lote --------------------------------------------------------------

from test_oficial_etapa import SITE, LeitorDeTeste, em  # noqa: E402
from test_oficial_etapa import AGORA as AGORA_ETAPA  # noqa: E402
from test_oficial_etapa import imovel as imovel_da_etapa  # noqa: E402

import garimpo.oficial as oficial  # noqa: E402


@pytest.fixture
def leitor_de_teste():
    oficial.carregar_leitores()
    oficial.registrar(LeitorDeTeste())
    yield
    oficial._LEITORES.pop(SITE, None)


def base_de_um(tmp_path, registro):
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / "imoveis.json").write_text(json.dumps([registro.para_dict()]), encoding="utf-8")
    return dados


def analisar_com(tmp_path, monkeypatch, registro, respostas, *extra):
    dados, saida = base_de_um(tmp_path, registro), tmp_path / "r.json"
    cliente = ClienteFalso(respostas)
    monkeypatch.setattr(cli, "_clientes_dd", lambda: (cliente, ClienteFalso({})))
    assert cli.main(["dd", registro.id, "--dados", str(dados), "--saida", str(saida),
                     "--agora", iso(AGORA_ETAPA), *extra]) == 0
    return ler(saida), cliente


TEXTO_COMPLETO = ("Sítio com 12 ha em Cidade Exemplo, com casa sede, curral e pomar. " + "Terra de cultura. " * 110
                  + "Imóvel ocupado pelo executado. Consta da matrícula penhora em favor de terceiro.")


def test_analise_rele_a_pagina_do_lote_e_usa_o_texto_inteiro(tmp_path, monkeypatch, leitor_de_teste):
    registro = imovel_da_etapa(1)
    assert len(TEXTO_COMPLETO) > 1500 and "ocupado" not in registro.sinais
    r, cliente = analisar_com(tmp_path, monkeypatch, registro, {
        f"https://{SITE}/lote/1": f"lote|aberto|6|880000|{TEXTO_COMPLETO}",
        "https://arquivos.leiloeiro.test/m.pdf": pdf_com_texto([MATRICULA_LIMPA.splitlines()]),
    })
    datajud, pagina = r["consultas"]
    assert pagina["base"] == cli.BASE_DA_PAGINA_OFICIAL and pagina["feita"] and pagina["url"] == f"https://{SITE}/lote/1"
    assert pagina["quando"] == iso(AGORA_ETAPA) and pagina["motivo"] == ""
    assert "Situação no site: aberto para lances." in pagina["resultado"]
    assert "lance mínimo R$ 880.000" in pagina["resultado"] and "Documentos oferecidos na página: matrícula" in pagina["resultado"]
    assert "A descrição completa do anúncio foi usada na análise." in pagina["resultado"]
    # o fim do texto, que a base não guarda, chegou à análise
    assert any(a["id"] == "ocupado" or "ocupad" in a["titulo"].lower() for a in r["achados"])
    # o documento que só a página oferece foi baixado e lido
    doc = next(d for d in r["documentos"] if d["tipo"] == "matricula")
    assert doc["lido"] and doc["url"] == "https://arquivos.leiloeiro.test/m.pdf"
    # a estimativa de custos parte do lance mínimo do site
    assert r["custos"]["base"] == 880000.0
    # a base não muda com a análise
    assert json.loads((tmp_path / "dados" / "imoveis.json").read_text(encoding="utf-8"))[0]["lance_min"] == 1_000_000.0
    assert [c["url"] for c in cliente.chamadas].count(f"https://{SITE}/lote/1") == 1


def test_lote_fechado_no_site_na_hora_da_analise_vira_ressalva(tmp_path, monkeypatch, leitor_de_teste):
    r, _ = analisar_com(tmp_path, monkeypatch, imovel_da_etapa(1), {f"https://{SITE}/lote/1": "lote|suspenso|6|1000000"})
    pagina = r["consultas"][1]
    assert pagina["feita"] and "Situação no site: suspenso." in pagina["resultado"]
    assert "Próxima data" not in pagina["resultado"]
    assert any(f.startswith("No site do leiloeiro, o lote aparece como suspenso (consulta de 04/01/2027).") for f in r["limites"])


@pytest.mark.parametrize("respostas, motivo", [
    ({f"https://{SITE}/robots.txt": "User-agent: *\nDisallow: /lote/\n"}, "o site não permite a leitura automática desta página"),
    ({f"https://{SITE}/robots.txt": ErroDeRede("u", 403, "http")}, "o site bloqueou o acesso automatizado"),
    ({f"https://{SITE}/lote/1": ErroDeRede("u", 404, "http")}, "a página do lote não foi encontrada no site"),
    ({f"https://{SITE}/lote/1": ErroDeRede("u", 403, "http")}, "o site bloqueou o acesso automatizado"),
    ({f"https://{SITE}/lote/1": ErroDeRede("u", None, "conexao")}, "sem conexão com o site"),
    ({f"https://{SITE}/lote/1": "<html>outra coisa</html>"}, "a página não pôde ser interpretada"),
    ({f"https://{SITE}/lote/1": "defeito"}, "a página não pôde ser interpretada"),
])
def test_pagina_que_nao_pode_ser_relida_nao_atrapalha_a_analise(tmp_path, monkeypatch, leitor_de_teste, respostas, motivo):
    r, _ = analisar_com(tmp_path, monkeypatch, imovel_da_etapa(1), respostas)
    pagina = r["consultas"][1]
    assert pagina == {"base": cli.BASE_DA_PAGINA_OFICIAL, "feita": False, "quando": None, "resultado": "",
                      "motivo": motivo, "url": f"https://{SITE}/lote/1"}
    assert r["parecer"]["semaforo"] in ("vermelho", "amarelo", "verde", "indefinido") and r["custos"]["base"] == 1_000_000.0


def test_site_sem_leitor_e_analise_sem_rede_dizem_que_a_pagina_nao_foi_relida(tmp_path, monkeypatch, leitor_de_teste):
    sem_leitor = imovel_da_etapa(1, host="www.semleitor.test")
    r, cliente = analisar_com(tmp_path, monkeypatch, sem_leitor, {})
    assert r["consultas"][1]["motivo"] == "ainda não há leitura automática para este site"
    assert cliente.chamadas == []
    outra = tmp_path / "outra"
    outra.mkdir()
    r, cliente = analisar_com(outra, monkeypatch, imovel_da_etapa(1), {}, "--sem-rede")
    assert r["consultas"][1]["motivo"] == "sem acesso à internet desta vez" and cliente.chamadas == []


def test_anuncio_sem_endereco_seguro_nao_ganha_consulta_da_pagina(tmp_path, monkeypatch, leitor_de_teste):
    registro = imovel_da_etapa(1)
    registro.url = f"http://{SITE}/lote/1"
    r, cliente = analisar_com(tmp_path, monkeypatch, registro, {})
    assert [c["base"] for c in r["consultas"]] == ["DataJud (CNJ)"] and cliente.chamadas == []
