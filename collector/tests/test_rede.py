"""Testes do cliente de rede, sempre com sessão falsa (nenhum acesso à internet)."""
import pytest
import requests

from garimpo.rede import Cliente, ClienteFalso, ErroDeRede

URL = "https://exemplo.test/lista"


class Resposta:
    def __init__(self, status=200, corpo=b"ok", cabecalhos=None):
        self.status_code = status
        self.corpo = corpo
        self.headers = requests.structures.CaseInsensitiveDict(cabecalhos or {})
        self.fechada = False

    def iter_content(self, tamanho):
        for i in range(0, len(self.corpo), tamanho):
            yield self.corpo[i:i + tamanho]

    def close(self):
        self.fechada = True


class Sessao:
    def __init__(self, *roteiro):
        self.roteiro = list(roteiro)
        self.chamadas = []
        self.headers = {}

    def request(self, metodo, url, **kwargs):
        self.chamadas.append((metodo, url, kwargs))
        item = self.roteiro.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Relogio:
    def __init__(self):
        self.t = 100.0
        self.sonos = []

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.sonos.append(s)
        self.t += s


def cliente(sessao, **kwargs):
    r = Relogio()
    c = Cliente(sessao=sessao, relogio=r, dormir=r.dormir, aleatorio=lambda: 0.0, **kwargs)
    return c, r


def test_cabecalhos_log_e_texto():
    s = Sessao(Resposta(corpo="Sítio".encode()))
    c, _ = cliente(s)
    assert c.get_texto(URL, params={"p": 1}) == "Sítio"
    assert "pt-BR" in s.headers["Accept-Language"] and "Mozilla" in s.headers["User-Agent"]
    assert c.requisicoes == [{"url": URL + "?p=1", "status": 200, "bytes": 6,
                              "duracao_s": 0.0, "do_cache": False}]
    assert s.chamadas[0][2]["timeout"] == 40


@pytest.mark.parametrize("corpo,tipo,codificacao", [
    ("Chácara".encode("latin-1"), "text/html; charset=ISO-8859-1", None),
    ("Chácara".encode("latin-1"), "text/html", None),
    (b'<meta charset="iso-8859-1">' + "Chácara".encode("latin-1"), "text/html", None),
    ("Chácara".encode("utf-8"), "text/html", None),
    ("Chácara".encode("latin-1"), "text/html; charset=utf-8", "latin-1"),
])
def test_codificacoes(corpo, tipo, codificacao):
    c, _ = cliente(Sessao(Resposta(corpo=corpo, cabecalhos={"Content-Type": tipo})))
    assert c.get_texto(URL, codificacao=codificacao).endswith("Chácara")


def test_intervalo_por_host():
    s = Sessao(Resposta(), Resposta(), Resposta())
    c, r = cliente(s, intervalo_por_host=2)
    c.get_texto(URL)
    c.get_texto("https://outro.test/")
    assert r.sonos == []
    r.t += 0.5
    c.get_texto(URL)
    assert r.sonos == [1.5]


def test_repete_com_recuo_exponencial_e_retry_after():
    s = Sessao(requests.Timeout(), Resposta(503), Resposta(corpo=b"fim"))
    c, r = cliente(s, intervalo_por_host=0)
    assert c.get_texto(URL) == "fim"
    assert r.sonos == [1.0, 2.0]
    assert [x["status"] for x in c.requisicoes] == [None, 503, 200]

    s = Sessao(Resposta(429, cabecalhos={"Retry-After": "7"}),
               Resposta(429, cabecalhos={"Retry-After": "900"}), Resposta())
    c, r = cliente(s, intervalo_por_host=0)
    c.get_texto(URL)
    assert r.sonos == [7.0, 60.0]


@pytest.mark.parametrize("falha,status,motivo", [
    (lambda: requests.ConnectionError(), None, "conexao"),
    (lambda: requests.Timeout(), None, "tempo_esgotado"),
    (lambda: Resposta(500), 500, "http"),
])
def test_desiste_depois_das_tentativas(falha, status, motivo):
    s = Sessao(falha(), falha(), falha())
    c, _ = cliente(s)
    with pytest.raises(ErroDeRede) as e:
        c.get_texto(URL)
    assert (e.value.status, e.value.motivo, e.value.url) == (status, motivo, URL)
    assert len(s.chamadas) == 3


@pytest.mark.parametrize("status", [400, 401, 403, 404, 410])
def test_nao_repete_outros_4xx(status):
    s = Sessao(Resposta(status, b"negado"))
    c, _ = cliente(s)
    with pytest.raises(ErroDeRede) as e:
        c.get_texto(URL)
    assert e.value.status == status and e.value.motivo == "http"
    assert len(s.chamadas) == 1


@pytest.mark.parametrize("resposta", [
    Resposta(403, b"x", {"cf-mitigated": "challenge"}),
    Resposta(403, b"<title>Just a moment...</title>"),
    Resposta(403, b"Attention Required! | Cloudflare"),
    Resposta(429, b"resolva o CAPTCHA"),
    Resposta(503, b"<title>Just a moment...</title>"),
    Resposta(200, b"<html><title>Just a moment...</title></html>"),
])
def test_bloqueio_antibot_nao_insiste(resposta):
    s = Sessao(resposta)
    c, _ = cliente(s)
    with pytest.raises(ErroDeRede) as e:
        c.get_texto(URL)
    assert e.value.motivo == "bloqueio_antibot" and e.value.status == resposta.status_code
    assert len(s.chamadas) == 1


def test_pagina_normal_que_usa_captcha_nao_e_bloqueio():
    c, _ = cliente(Sessao(Resposta(corpo=b"<script src='recaptcha.js'></script>")))
    assert "recaptcha" in c.get_texto(URL)


def test_limite_de_tamanho():
    for resposta in (Resposta(corpo=b"x" * 11),
                     Resposta(cabecalhos={"Content-Length": "999"})):
        s = Sessao(resposta)
        c, _ = cliente(s, max_bytes=10)
        with pytest.raises(ErroDeRede) as e:
            c.get_bytes(URL)
        assert e.value.motivo == "resposta_grande" and resposta.fechada
        assert len(s.chamadas) == 1


def test_url_invalida():
    c, _ = cliente(Sessao())
    with pytest.raises(ErroDeRede) as e:
        c.get_texto("file:///etc/passwd")
    assert e.value.motivo == "url_invalida"


def test_json_get_e_post():
    s = Sessao(Resposta(corpo=b'{"a": 1}'), Resposta(corpo=b"[2]"), Resposta(corpo=b"<html>"))
    c, _ = cliente(s, intervalo_por_host=0)
    assert c.get_json(URL) == {"a": 1}
    assert c.post_json(URL, json={"q": "sítio"}) == [2]
    assert s.chamadas[1][0] == "POST" and s.chamadas[1][2]["json"] == {"q": "sítio"}
    with pytest.raises(ErroDeRede) as e:
        c.get_json(URL)
    assert e.value.motivo == "json_invalido"


def test_cache_em_disco(tmp_path):
    s = Sessao(Resposta(corpo=b"um"), Resposta(corpo=b"dois"), Resposta(corpo=b"tres"),
               Resposta(404), Resposta(corpo=b"agora sim"), Resposta(corpo=b"<html>"),
               Resposta(corpo=b"{}"))
    c, _ = cliente(s, cache_dir=tmp_path, intervalo_por_host=0)
    assert c.get_texto(URL) == "um"
    assert c.get_texto(URL) == "um"
    assert c.requisicoes[-1]["do_cache"] is True
    assert c.get_texto(URL, params={"p": 2}) == "dois"
    assert c.get_texto(URL + "x") == "tres"
    # erros não vão para o cache
    with pytest.raises(ErroDeRede):
        c.get_texto(URL + "y")
    assert c.get_texto(URL + "y") == "agora sim"
    with pytest.raises(ErroDeRede):
        c.get_json(URL + "j")
    assert c.get_json(URL + "j") == {}
    assert not s.roteiro


def test_cliente_falso():
    c = ClienteFalso({
        URL: "<p>um</p>",
        URL + "?pagina=2": b"dois",
        r"/api/\d+$": {"ok": True},
        "https://exemplo.test/pag": lambda url, params=None: f"p{(params or {}).get('n')}",
        "https://exemplo.test/eco": lambda url, json=None: json,
        "https://exemplo.test/falha": ErroDeRede("u", 503, "http"),
    })
    assert c.get_texto(URL) == "<p>um</p>"
    assert c.get_texto(URL, params={"pagina": 2}) == "dois"
    assert c.get_json("https://exemplo.test/api/7") == {"ok": True}
    assert c.get_texto("https://exemplo.test/pag", params={"n": 3}) == "p3"
    assert c.post_json("https://exemplo.test/eco", json={"a": 1}) == {"a": 1}
    with pytest.raises(ErroDeRede) as e:
        c.get_texto("https://exemplo.test/falha")
    assert e.value.status == 503
    for desconhecida in (URL + "?pagina=3", URL + "/outra"):
        with pytest.raises(ErroDeRede) as e:
            c.get_bytes(desconhecida)
        assert e.value.status == 404
    assert [x["metodo"] for x in c.chamadas].count("POST") == 1
    assert len(c.chamadas) == len(c.requisicoes) == 8
