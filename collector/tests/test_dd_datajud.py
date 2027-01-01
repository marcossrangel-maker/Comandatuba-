"""Consulta ao DataJud com respostas simuladas. Nenhum teste usa a rede."""
from datetime import datetime

import pytest
import requests

from garimpo.dd import datajud
from garimpo.dd.datajud import classificar_movimento, consultar_processo, data_do_datajud, tribunal_do_numero
from garimpo.modelo import BRT
from garimpo.rede import ClienteFalso, ErroDeRede

AGORA = datetime(2026, 12, 29, 10, 0, tzinfo=BRT)
CHAVE = "chave-de-teste"


def cnj(sequencial="1000123", ano="2024", jtr="826", origem="0100"):
    """Número CNJ fictício com dígito verificador correto."""
    dd = 98 - int(sequencial + ano + jtr + origem + "00") % 97
    return f"{sequencial}-{dd:02d}.{ano}.{jtr[0]}.{jtr[1:]}.{origem}"


NUMERO = cnj()
DIGITOS = "".join(c for c in NUMERO if c.isdigit())


def fonte(**extra):
    return {
        "numeroProcesso": DIGITOS, "tribunal": "TJSP", "grau": "G1", "nivelSigilo": 0,
        "classe": {"codigo": 156, "nome": "Cumprimento de sentença"},
        "assuntos": [{"codigo": 1, "nome": "Duplicata"}],
        "orgaoJulgador": {"codigo": 9, "nome": "01 CIVEL DE ATIBAIA"},
        "movimentos": [
            {"codigo": 26, "nome": "Distribuição", "dataHora": "20240115093000"},
            {"movimentoNacional": {"codigo": 25, "nome": "Suspensão do Processo"},
             "dataHora": "2026-11-03T15:00:00.000Z"},
            {"codigo": 999, "nome": "Juntada de Petição", "dataHora": 1782000000000,
             "complementosTabelados": [{"nome": "Agravo de Instrumento"}]},
        ],
        **extra,
    }


def resposta(*fontes, falhas=0, total=None):
    return {"took": 5, "timed_out": False, "_shards": {"total": 5, "failed": falhas},
            "hits": {"total": {"value": len(fontes) if total is None else total},
                     "hits": [{"_source": f} for f in fontes]}}


def consultar(valor, numero=NUMERO, **kwargs):
    cliente = ClienteFalso({r"api-publica\.datajud": valor})
    kwargs.setdefault("chave", CHAVE)
    return consultar_processo(numero, cliente, agora=AGORA, **kwargs), cliente


def test_sucesso_resume_e_ordena_os_movimentos():
    c, cliente = consultar(resposta(fonte()))
    assert c.feita and c.localizado and not c.segredo
    assert c.classe == "Cumprimento de sentença" and c.orgao == "01 CIVEL DE ATIBAIA"
    assert c.assuntos == ["Duplicata"] and c.ultimo_movimento == "2026-11-03T12:00:00-03:00"
    assert [m["categoria"] for m in c.movimentos] == ["suspensao", "recurso"]
    assert "Suspensão do Processo" in c.resultado and "03/11/2026" in c.resultado
    assert c.para_dict() == {"base": "DataJud (CNJ)", "feita": True, "quando": "2026-12-29T10:00:00-03:00",
                             "resultado": c.resultado, "motivo": ""}
    (chamada,) = cliente.chamadas
    assert chamada["metodo"] == "POST"
    assert chamada["url"] == "https://api-publica.datajud.cnj.jus.br/api_publica_tjsp/_search"
    assert chamada["headers"]["Authorization"] == f"APIKey {CHAVE}"
    assert chamada["json"]["query"] == {"match": {"numeroProcesso": DIGITOS}}


def test_une_os_graus_e_nao_repete_movimento():
    segundo = fonte(grau="G2", movimentos=[{"nome": "Não-Provimento de Recurso", "dataHora": "20261201100000"}])
    c, _ = consultar(resposta(fonte(), fonte(), segundo))
    nomes = [m["nome"] for m in c.movimentos]
    assert nomes.count("Suspensão do Processo") == 1 and "Não-Provimento de Recurso" in nomes


def test_sem_resultados_nao_quer_dizer_que_nao_existe():
    c, _ = consultar(resposta())
    assert c.feita and not c.localizado
    assert "não localizado" in c.resultado and "segredo de justiça" in c.resultado


@pytest.mark.parametrize("corpo", [
    resposta(falhas=2),
    {"hits": {"total": {"value": 1}}},
    resposta(total=1),
    {"hits": {"total": {"value": 1}, "hits": [{}]}},
    resposta(fonte(numeroProcesso="00000000000000000000")),
    ["lista"], {}, {"hits": None},
])
def test_resposta_parcial_ou_malformada_nao_conta_como_consulta(corpo):
    c, _ = consultar(corpo)
    assert not c.feita and c.motivo and c.resultado == ""


def test_resposta_parcial_com_o_processo_vale():
    c, _ = consultar(resposta(fonte(), falhas=1))
    assert c.feita and c.localizado


@pytest.mark.parametrize("nivel", [1, 5, "2", "sigiloso"])
def test_segredo_de_justica_descarta_os_dados(nivel):
    c, _ = consultar(resposta(fonte(nivelSigilo=nivel)))
    assert c.feita and c.segredo and not c.movimentos and not c.classe and not c.orgao
    assert "sigiloso" in c.resultado


@pytest.mark.parametrize("falha, trecho", [
    (ErroDeRede("u", 401, "http"), "chave"),
    (ErroDeRede("u", 403, "http"), "chave"),
    (ErroDeRede("u", 429, "http"), "429"),
    (ErroDeRede("u", 504, "http"), "a tempo"),
    (ErroDeRede("u", None, "tempo_esgotado"), "a tempo"),
    (ErroDeRede("u", None, "conexao"), "conexão"),
    (ErroDeRede("u", 500, "http"), "500"),
    (RuntimeError("x"), "RuntimeError"),
    (b"<html>erro</html>", "JSON"),
])
def test_erros_viram_motivo_sem_lancar(falha, trecho):
    c, cliente = consultar(falha)
    assert not c.feita and trecho in c.motivo
    assert CHAVE not in str(c.para_dict())
    assert len(cliente.chamadas) == 1


def test_timeout_do_cliente_real_vira_motivo():
    class Sessao:
        headers: dict = {}

        def request(self, *args, **kwargs):
            raise requests.Timeout()

    from garimpo.rede import Cliente

    cliente = Cliente(sessao=Sessao(), tentativas=1, intervalo_por_host=0)
    c = consultar_processo(NUMERO, cliente, chave=CHAVE, agora=AGORA)
    assert not c.feita and "a tempo" in c.motivo


def test_chave_vem_do_parametro_ou_do_ambiente_e_nunca_do_codigo(monkeypatch):
    monkeypatch.delenv(datajud.VARIAVEL_DA_CHAVE, raising=False)
    c, cliente = consultar(resposta(), chave=None)
    assert not c.feita and c.motivo == "chave do DataJud não configurada" and not cliente.chamadas
    monkeypatch.setenv(datajud.VARIAVEL_DA_CHAVE, "APIKey do-ambiente")
    c, cliente = consultar(resposta(), chave=None)
    assert c.feita and cliente.chamadas[0]["headers"]["Authorization"] == "APIKey do-ambiente"


@pytest.mark.parametrize("status", [401, 403])
def test_chave_guardada_como_segredo_de_rede_sai_so_o_marcador(monkeypatch, status):
    monkeypatch.setenv(datajud.VARIAVEL_DA_CHAVE, datajud.CHAVE_PELA_REDE)
    c, cliente = consultar(resposta(fonte()), chave=None)
    assert c.feita and c.localizado
    assert cliente.chamadas[0]["headers"]["Authorization"] == f"APIKey {datajud.CHAVE_PELA_REDE}"
    # Sem o segredo salvo no ambiente, o marcador chega ao DataJud e é recusado: o motivo diz o que falta.
    c, cliente = consultar(ErroDeRede("u", status, "http"), chave=None)
    assert not c.feita and "segredo de rede" in c.motivo and str(status) in c.motivo
    assert len(cliente.chamadas) == 1


@pytest.mark.parametrize("numero, motivo", [
    (None, "sem número"),
    ("", "sem número"),
    ("123", "inválido"),
    (NUMERO[:8] + ("00" if NUMERO[8:10] != "00" else "01") + NUMERO[10:], "dígito verificador"),
    (cnj(jtr="819"), "tribunal não coberto"),
    (cnj(jtr="401"), "tribunal não coberto"),
])
def test_numero_que_nao_se_consulta(numero, motivo):
    c, cliente = consultar(resposta(), numero=numero)
    assert not c.feita and motivo in c.motivo and not cliente.chamadas


@pytest.mark.parametrize("jtr, sigla", [("826", "tjsp"), ("403", "trf3"), ("502", "trt2"), ("515", "trt15"),
                                       ("300", "stj")])
def test_tribunais_cobertos(jtr, sigla):
    assert tribunal_do_numero(cnj(jtr=jtr)) == sigla


def test_datas_nos_tres_formatos():
    assert data_do_datajud("20240115093000").isoformat() == "2024-01-15T09:30:00-03:00"
    assert data_do_datajud("2024-01-15T12:30:00.000Z").isoformat() == "2024-01-15T09:30:00-03:00"
    assert data_do_datajud(1705321800000).isoformat() == "2024-01-15T09:30:00-03:00"
    for ruim in (None, "", "ontem", "20241399000000", True, 9999999999999999):
        assert data_do_datajud(ruim) is None


@pytest.mark.parametrize("nome, codigo, esperado", [
    ("Suspensão ou Sobrestamento", None, ("suspensao", False)),
    ("Levantamento da Suspensão ou Dessobrestamento", 25, (None, False)),
    ("Embargos de Declaração", None, (None, False)),
    ("Embargos à Arrematação", None, ("impugnacao", False)),
    ("Conclusão", 51, (None, False)),
    ("Despacho", 11009, (None, False)),
    ("Movimento", "25", ("suspensao", True)),
    ("Arquivamento Definitivo", 246, ("encerramento", False)),
])
def test_classificacao_pelo_nome_antes_do_codigo(nome, codigo, esperado):
    assert classificar_movimento(nome, codigo) == esperado


def test_texto_da_base_e_tratado():
    sujo = fonte(classe={"nome": "Execução \u2014 título CPF 123.456.789-09"}, movimentos="nada",
                 assuntos=[[{"nome": "Aninhado"}]])
    c, _ = consultar(resposta(sujo))
    assert "\u2014" not in c.resultado and "123.456" not in c.resultado
    assert c.assuntos == ["Aninhado"] and c.movimentos == [] and c.ultimo_movimento is None
