"""Utilitários comuns dos leitores de página oficial e regras de ``robots.txt`` (dados inventados)."""
from __future__ import annotations

from datetime import datetime

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import base, erros_de_carga, leitor_para, leitores
from garimpo.oficial.robos import AGENTE, Porteiro, interpretar
from garimpo.rede import ClienteFalso, ErroDeRede


# ----- texto e dados embutidos ---------------------------------------------------------

def test_texto_visivel_ignora_script_estilo_e_comentario():
    pagina = ("<html><head><style>p{color:red}</style><script>var x = 'Encerrado';</script></head>"
              "<body><!-- ocupado --><p>Sítio&nbsp;Exemplo</p><div>10 ha &amp; casa</div></body></html>")
    assert base.texto_visivel(pagina) == "Sítio Exemplo 10 ha & casa"
    assert base.texto_visivel(pagina, linhas=True).split("\n") == ["Sítio Exemplo", "10 ha & casa"]


def test_recorte_entre_marcas():
    texto = "Menu Encerrados Descrição do Lote Sítio com casa. Documentos Edital"
    assert base.recorte(texto, "Descrição do Lote", "Documentos") == "Sítio com casa."
    assert base.recorte(texto, "Não existe") == ""
    assert base.recorte(texto, "Documentos") == "Edital"


def test_json_embutido_filtra_por_id_e_tipo_e_ignora_json_quebrado():
    pagina = ('<script id="__NEXT_DATA__" type="application/json">{"a": 1}</script>'
              '<script type="application/ld+json">{"@type": "Product"}</script>'
              '<script type="application/ld+json">{quebrado</script>')
    assert list(base.json_embutido(pagina, ident="__NEXT_DATA__")) == [{"a": 1}]
    assert list(base.json_embutido(pagina, tipo="ld+json")) == [{"@type": "Product"}]


@pytest.mark.parametrize("texto, esperado", [
    ("1ª Praça: 05/01/2027 às 14:00", datetime(2027, 1, 5, 14, 0, tzinfo=BRT)),
    ("04/01/27 às 14h34", datetime(2027, 1, 4, 14, 34, tzinfo=BRT)),
    ("Encerramento - 01/02/2027 16:00", datetime(2027, 2, 1, 16, 0, tzinfo=BRT)),
    ("até 31/01/2027", datetime(2027, 1, 31, 23, 59, tzinfo=BRT)),
    ("dia 10/03/2027, 9h", datetime(2027, 3, 10, 9, 0, tzinfo=BRT)),
    ("31/02/2027 10:00", None),
    ("processo 1234/56", None),
    ("", None),
])
def test_data_hora(texto, esperado):
    assert base.data_hora(texto) == esperado


def test_data_iso_e_reais():
    assert base.data_iso("2026-12-31 10:00:00") == datetime(2026, 12, 31, 10, 0, tzinfo=BRT)
    assert base.data_iso("2027-01-15") == datetime(2027, 1, 15, 23, 59, tzinfo=BRT)
    assert base.data_iso("31/12/2026") is None
    assert base.reais("R$ 1.504.800,00") == 1504800.0
    assert base.reais(442349.33) == 442349.33
    assert base.reais(0) is None and base.reais(None) is None and base.reais(True) is None
    assert base.reais("sem valor") is None


def test_processo_cnj_formata_ou_recusa():
    assert base.processo_cnj("Processo nº 0001234-56.2020.8.26.0100") in ("0001234-56.2020.8.26.0100", None)
    assert base.processo_cnj("sem número") is None


# ----- documentos ---------------------------------------------------------------------------

@pytest.mark.parametrize("rotulo, url, tipo", [
    ("Edital", "https://exemplo.test/a.pdf", "edital"),
    ("Matrícula do imóvel", "https://exemplo.test/b.pdf", "matricula"),
    ("Laudo de Avaliação", "https://exemplo.test/c.pdf", "laudo"),
    ("AVALIAÇÃO", "https://exemplo.test/d.pdf", "laudo"),
    ("Certidão de ônus", "https://exemplo.test/e.pdf", "certidao"),
    ("Decisão", "https://exemplo.test/f.pdf", "processo"),
    ("Baixar", "https://exemplo.test/arquivos/edital-do-leilao.pdf", "edital"),
    ("Anexo 3", "https://exemplo.test/x.pdf", "outro"),
])
def test_tipo_de_documento(rotulo, url, tipo):
    assert base.tipo_de_documento(rotulo, url) == tipo


def test_documento_monta_url_absoluta_e_descarta_institucional():
    d = base.documento("<b>Edital</b>", "/arquivos/edital.pdf", "https://www.exemplo.test/lote/1")
    assert (d.tipo, d.url, d.titulo) == ("edital", "https://www.exemplo.test/arquivos/edital.pdf", "Edital")
    assert base.documento("Política de Privacidade", "/privacidade.pdf", "https://www.exemplo.test/") is None
    assert base.documento("Relatório", "/relatorio-igualdade-salarial.pdf", "https://www.exemplo.test/") is None
    assert base.documento("Edital", "http://www.exemplo.test/edital.pdf", "http://www.exemplo.test/") is None
    assert base.documento("Edital", "", "") is None


def test_sem_repetir_ordena_e_limita():
    docs = [base.DocumentoOficial("outro", f"https://exemplo.test/{i}.pdf") for i in range(10)]
    docs += [base.DocumentoOficial("laudo", "https://exemplo.test/l.pdf"),
             base.DocumentoOficial("edital", "https://exemplo.test/e.pdf"),
             base.DocumentoOficial("edital", "https://exemplo.test/e.pdf", "repetido")]
    saida = base.sem_repetir(docs)
    assert [d.tipo for d in saida[:2]] == ["edital", "laudo"]
    assert len(saida) == base.MAX_DOCUMENTOS and len({d.url for d in saida}) == len(saida)


# ----- situação -------------------------------------------------------------------------------

@pytest.mark.parametrize("rotulo, situacao", [
    ("Aberto para lances", "aberto"), ("Em andamento", "aberto"), ("Recebendo propostas", "aberto"),
    ("Em breve", "em_breve"), ("Aguardando início", "em_breve"),
    ("Encerrado", "encerrado"), ("Leilão finalizado", "encerrado"), ("Aguardando homologação", "encerrado"),
    ("Arrematado", "arrematado"), ("Vendido", "arrematado"),
    ("Não vendido", "sem_lance"), ("Não arrematado", "sem_lance"), ("Sem licitantes", "sem_lance"),
    ("Leilão negativo", "sem_lance"),
    ("Suspenso", "suspenso"), ("Sustado por decisão judicial", "suspenso"),
    ("Cancelado", "cancelado"), ("Lote retirado", "cancelado"),
    ("", None), ("Lote 12", None), ("x" * 90 + " encerrado", None),
])
def test_situacao_do_rotulo(rotulo, situacao):
    assert base.situacao_do_rotulo(rotulo) == situacao


# ----- registro de leitores ---------------------------------------------------------------------

def test_registro_de_leitores_nao_quebra_e_respeita_o_contrato():
    assert leitor_para("https://site-sem-leitor.test/lote/1") is None
    assert leitor_para("") is None
    for host, leitor in leitores().items():
        assert host == host.lower() and host in leitor.hosts
        assert isinstance(leitor.nome, str) and leitor.nome.strip()
        with pytest.raises(base.PaginaIlegivel):
            leitor.ler("<html><body><h1>Página não encontrada</h1></body></html>", f"https://{host}/x")
    assert isinstance(erros_de_carga(), dict)


# ----- robots.txt ---------------------------------------------------------------------------------

ZUK = """User-agent: *
Allow: /
Disallow: /edital
Disallow: /minha-conta
Disallow: /ajax-lote*
"""
GRUPO = """User-agent: *
Disallow: /entrar/
Disallow: /search/
Disallow: /*.pdf$
Disallow: /ajax/
"""
JUDICIAIS = """User-agent: *
Content-Signal: ai-train=no, search=yes, ai-input=yes
Disallow: /*?pagina=
Disallow: /leilao/*?pagina=
Disallow: /busca
Allow: /blog
"""
GERENCIADO = """User-agent: *
Content-Signal: search=yes,ai-train=no
Allow: /

User-agent: GPTBot
Disallow: /

User-agent: ClaudeBot
Disallow: /
"""
SO_PARA_NOS = """User-agent: *
Allow: /

User-agent: GarimpoRural
Disallow: /lote/
"""
TUDO_VEDADO = "User-agent: *\nDisallow: /\nDisallow: /*\n"


@pytest.mark.parametrize("regras, url, pode", [
    (ZUK, "https://www.exemplo.test/imovel/sp/cidade/fazenda/123-456", True),
    (ZUK, "https://www.exemplo.test/edital/123", False),
    (ZUK, "https://www.exemplo.test/ajax-lote-detalhe?id=1", False),
    (GRUPO, "https://www.exemplo.test/lote/9/sitio", True),
    (GRUPO, "https://www.exemplo.test/arquivos/edital.pdf", False),
    (GRUPO, "https://www.exemplo.test/arquivos/edital.pdf?x=1", True),
    (JUDICIAIS, "https://www.exemplo.test/lote/103496/230681", True),
    (JUDICIAIS, "https://www.exemplo.test/imoveis?pagina=2", False),
    (JUDICIAIS, "https://www.exemplo.test/busca?q=sitio", False),
    (GERENCIADO, "https://www.exemplo.test/evento/1/lote/2", True),
    (SO_PARA_NOS, "https://www.exemplo.test/lote/1", False),
    (SO_PARA_NOS, "https://www.exemplo.test/sobre", True),
    (TUDO_VEDADO, "https://cdn.exemplo.test/batches/1/edital.pdf", False),
    ("", "https://www.exemplo.test/qualquer", True),
])
def test_regras_do_robots(regras, url, pode):
    assert interpretar(regras).pode(url) is pode


def test_empate_entre_permitir_e_proibir_permite_e_regra_longa_vence():
    regras = interpretar("User-agent: *\nDisallow: /lote\nAllow: /lote\nDisallow: /lote/privado\n")
    assert regras.pode("https://x.test/lote/1") and not regras.pode("https://x.test/lote/privado/1")


def test_porteiro_busca_o_robots_uma_vez_por_site_e_explica_o_motivo():
    cliente = ClienteFalso({"https://www.a.test/robots.txt": GRUPO})
    porteiro = Porteiro(cliente)
    assert porteiro.motivo("https://www.a.test/lote/1") is None
    assert porteiro.motivo("https://www.a.test/x/edital.pdf") == "robots"
    assert porteiro.pode("https://www.a.test/lote/2")
    assert len(cliente.chamadas) == 1


def test_porteiro_sem_robots_libera_e_recusa_do_site_bloqueia():
    nao_existe = Porteiro(ClienteFalso({}))  # URL desconhecida: 404
    assert nao_existe.motivo("https://www.b.test/lote/1") is None

    recusado = Porteiro(ClienteFalso({"https://www.c.test/robots.txt": ErroDeRede("u", 403, "http")}))
    assert recusado.motivo("https://www.c.test/lote/1") == "bloqueio"

    antirrobo = Porteiro(ClienteFalso({"https://www.d.test/robots.txt": ErroDeRede("u", 403, "bloqueio_antibot")}))
    assert antirrobo.motivo("https://www.d.test/lote/1") == "bloqueio"

    fora_do_ar = Porteiro(ClienteFalso({"https://www.e.test/robots.txt": ErroDeRede("u", None, "conexao")}))
    assert fora_do_ar.motivo("https://www.e.test/lote/1") == "rede"

    pagina_no_lugar = Porteiro(ClienteFalso({"https://www.f.test/robots.txt": "<html><body>Início</body></html>"}))
    assert pagina_no_lugar.motivo("https://www.f.test/lote/1") is None


def test_armazenamento_sem_o_arquivo_robots_nao_e_bloqueio():
    xml = b'<?xml version="1.0"?><Error><Code>AccessDenied</Code><Message>Access Denied</Message></Error>'
    porteiro = Porteiro(ClienteFalso({"https://arquivos.g.test/robots.txt": ErroDeRede("u", 403, "http", amostra=xml)}))
    assert porteiro.motivo("https://arquivos.g.test/anexo/edital.pdf") is None


def test_agente_se_identifica_sem_dado_pessoal():
    assert AGENTE.startswith("GarimpoRural/") and "@" not in AGENTE and "http" not in AGENTE


# ----- carga dos leitores com vários fios -------------------------------------------------------------

def test_quem_pede_um_leitor_durante_a_carga_espera_a_carga_terminar(monkeypatch):
    """A conferência roda um fio por site. Nenhum pode ver a lista de leitores pela metade."""
    import importlib
    import threading

    import garimpo.oficial as oficial

    monkeypatch.setattr(oficial, "_LEITORES", {})
    monkeypatch.setattr(oficial, "_ERROS", {})
    monkeypatch.setattr(oficial, "_carregados", False)
    importar = importlib.import_module
    dentro, liberar = threading.Event(), threading.Event()

    def importar_devagar(nome, *resto):
        dentro.set()                      # a carga começou...
        assert liberar.wait(timeout=10)   # ...e fica parada até o teste deixar
        return importar(nome, *resto)

    monkeypatch.setattr(oficial.importlib, "import_module", importar_devagar)
    achados = {}

    def pedir(chave, url):
        achados[chave] = oficial.leitor_para(url)

    primeiro = threading.Thread(target=pedir, args=("superbid", "https://www.superbid.net/oferta/x-1"))
    primeiro.start()
    assert dentro.wait(timeout=10)
    segundo = threading.Thread(target=pedir, args=("d1lance", "https://d1lance.com.br/lote/x"))
    segundo.start()
    segundo.join(timeout=0.3)
    assert segundo.is_alive() and "d1lance" not in achados  # espera, em vez de concluir "site sem leitor"
    liberar.set()
    primeiro.join(timeout=10)
    segundo.join(timeout=10)
    assert achados["superbid"] is not None and achados["superbid"].nome == "Superbid"
    assert achados["d1lance"] is not None and "d1lance.com.br" in achados["d1lance"].hosts
    assert oficial.erros_de_carga() == {}
