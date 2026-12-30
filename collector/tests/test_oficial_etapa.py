"""Etapa que lê as páginas oficiais durante a coleta, com rede falsa e um leitor de teste."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

import garimpo.oficial as oficial
from garimpo.enriquecer import enriquecer
from garimpo.modelo import BRT, Imovel, Praca, iso
from garimpo.oficial.base import (DocumentoOficial, PaginaIlegivel, PaginaNaoEncontrada, PaginaOficial,
                                  PracaOficial)
from garimpo.oficial.etapa import INTERVALO_PADRAO, cliente_padrao, complementar, frase_do_resumo
from garimpo.oficial.robos import AGENTE
from garimpo.rede import ClienteFalso, ErroDeRede

AGORA = datetime(2027, 1, 4, 6, 20, tzinfo=BRT)
SITE = "www.leiloeiro.test"
OUTRO = "www.semleitor.test"


def em(dias, hora=14, minuto=0):
    return (AGORA + timedelta(days=dias)).replace(hour=hora, minute=minuto, second=0, microsecond=0)


def imovel(n, host=SITE, **kw):
    dados = dict(
        id=f"fonte-{n}", fonte="fonte", url=f"https://{host}/lote/{n}", titulo=f"Sítio Exemplo {n} com 12 ha",
        descricao="Sítio com 12 ha em Cidade Exemplo.", municipio="Atibaia", uf="SP", area_ha=12.0,
        tipo="sitio", confianca_rural=0.9, modalidade="judicial", avaliacao=1_000_000.0,
        pracas=[Praca(1, iso(em(5 + n)), 1_000_000.0), Praca(2, iso(em(20 + n)), 600_000.0)],
    )
    dados.update(kw)
    return enriquecer(Imovel(**dados), AGORA)


class LeitorDeTeste:
    """Lê páginas de teste no formato ``lote|situação|dias da 1ª praça|lance``.

    ``sumiu`` é a página de "não encontrado" do site (resposta 200), ``defeito`` derruba o leitor e o
    resto não é página de lote.
    """

    nome = "Leiloeiro de Teste"
    hosts = (SITE,)

    def ler(self, pagina: str, url: str) -> PaginaOficial:
        if pagina.startswith("defeito"):
            raise ValueError("leitor com defeito")
        if pagina.startswith("sumiu"):
            raise PaginaNaoEncontrada("página de não encontrado")
        if not pagina.startswith("lote|"):
            raise PaginaIlegivel("não é página de lote")
        _, situacao, dias, lance, *resto = pagina.split("|")
        return PaginaOficial(
            site=self.nome, situacao=situacao or None, situacao_texto=situacao.capitalize(),
            pracas=[PracaOficial(1, em(int(dias)), float(lance), "1ª Praça")],
            descricao=resto[0] if resto else "",
            documentos=[DocumentoOficial("matricula", "https://arquivos.leiloeiro.test/m.pdf", "Matrícula")])


@pytest.fixture(autouse=True)
def leitor_de_teste():
    oficial.carregar_leitores()
    oficial.registrar(LeitorDeTeste())
    yield
    oficial._LEITORES.pop(SITE, None)


def rodar(imoveis, respostas, **kw):
    cliente = ClienteFalso(respostas)
    kw.setdefault("paralelo", False)
    novos, resumo = complementar(imoveis, AGORA, fabrica=lambda: cliente, **kw)
    return novos, resumo, cliente


def paginas_pedidas(cliente):
    return [c["url"] for c in cliente.chamadas if not c["url"].endswith("/robots.txt")]


def test_le_cada_anuncio_aberto_e_aplica_o_que_o_site_diz():
    imoveis = [imovel(1), imovel(2), imovel(3, status="arrematado")]
    novos, resumo, cliente = rodar(imoveis, {
        f"https://{SITE}/lote/1": "lote|aberto|6|1000000",          # confere
        f"https://{SITE}/lote/2": "lote|aberto|7|880000",           # lance diferente
    })
    assert paginas_pedidas(cliente) == [f"https://{SITE}/lote/1", f"https://{SITE}/lote/2"]  # o fechado não é lido
    assert novos[0].oficial["lido"] is True and "corrigido" not in novos[0].oficial
    assert novos[1].oficial["corrigido"] == [{"campo": "lance_min", "de": 1_000_000.0, "para": 880_000.0}]
    assert novos[1].lance_min == 880_000.0 and novos[1].proxima_data == iso(em(7))
    assert novos[1].docs[0].url == "https://arquivos.leiloeiro.test/m.pdf"
    assert novos[2] is imoveis[2] and novos[2].oficial is None
    assert resumo["tentados"] == 2 and resumo["lidos"] == 2 and resumo["corrigidos"] == 1 and resumo["fechados"] == 0
    assert "nao_lidos" not in resumo and "sem_acesso" not in resumo
    assert imoveis[1].lance_min == 1_000_000.0  # os objetos recebidos não mudam


def test_lote_arrematado_no_site_sai_dos_abertos():
    novos, resumo, _ = rodar([imovel(1)], {f"https://{SITE}/lote/1": "lote|arrematado|6|1000000"})
    assert novos[0].status == "arrematado" and resumo["fechados"] == 1 and resumo["corrigidos"] == 1


def test_descricao_completa_do_site_acende_sinais_e_mantem_a_classificacao():
    texto = ("Sítio com 12 ha em Cidade Exemplo, com casa sede, curral e pomar. Imóvel ocupado pelo executado. "
             "Consta da matrícula penhora em favor de terceiro.")
    original = imovel(1)
    novos, _, _ = rodar([original], {f"https://{SITE}/lote/1": f"lote|aberto|6|1000000|{texto}"})
    novo = novos[0]
    assert novo.descricao == texto and novo.tipo == original.tipo and novo.municipio == original.municipio
    assert novo.ocupacao == "ocupado" and "ocupado" in novo.sinais
    assert novo.tem_construcao is True
    assert novo.oficial["lido"] is True


def test_sem_acesso_a_site_nenhum_os_registros_ficam_como_vieram():
    imoveis = [imovel(1), imovel(2), imovel(3, host=OUTRO)]
    falha = ErroDeRede("u", None, "conexao")
    novos, resumo, _ = rodar(imoveis, {f"https://{SITE}/robots.txt": falha, f"https://{OUTRO}/robots.txt": falha})
    assert novos == imoveis and all(n.oficial is None for n in novos)
    assert resumo["sem_acesso"] is True and resumo["lidos"] == 0 and resumo["tentados"] == 3
    assert "nenhuma das 3" in frase_do_resumo(resumo)


def test_site_que_recusa_robos_nao_recebe_pedido_de_pagina():
    imoveis = [imovel(1), imovel(2), imovel(3, host=OUTRO)]
    data = em(8).strftime("%d/%m/%Y")
    novos, resumo, cliente = rodar(imoveis, {
        f"https://{SITE}/robots.txt": ErroDeRede("u", 403, "http"),
        f"https://{OUTRO}/lote/3": f"<html><body>{'Texto do anúncio. ' * 40} {data} R$ 1.000.000,00</body></html>",
    })
    assert paginas_pedidas(cliente) == [f"https://{OUTRO}/lote/3"]
    assert [n.oficial.get("motivo") for n in novos[:2]] == ["bloqueio", "bloqueio"]
    assert novos[2].oficial == {"em": iso(AGORA), "site": "semleitor.test", "lido": True, "metodo": "presenca",
                                "confere": True}
    assert resumo["nao_lidos"] == {"bloqueio": 2} and resumo["lidos"] == 1


def test_caminho_vedado_no_robots_nao_e_buscado_mas_os_outros_sim():
    imoveis = [imovel(1), imovel(2, url=f"https://{SITE}/privado/2")]
    novos, resumo, cliente = rodar(imoveis, {
        f"https://{SITE}/robots.txt": "User-agent: *\nDisallow: /privado/\n",
        f"https://{SITE}/lote/1": "lote|aberto|6|1000000",
    })
    assert paginas_pedidas(cliente) == [f"https://{SITE}/lote/1"]
    assert novos[1].oficial["motivo"] == "robots" and novos[0].oficial["lido"] is True
    assert resumo["nao_lidos"] == {"robots": 1}


def test_tres_falhas_seguidas_e_o_site_e_deixado_para_a_proxima_rodada():
    imoveis = [imovel(n) for n in range(1, 7)]
    respostas = {f"https://{SITE}/lote/{n}": ErroDeRede("u", 503, "http") for n in range(1, 7)}
    respostas[f"https://{OUTRO}/lote/9"] = "<html>" + "x" * 500 + "</html>"
    novos, resumo, cliente = rodar([*imoveis, imovel(9, host=OUTRO)], respostas)
    assert len(paginas_pedidas(cliente)) == 3 + 1
    assert [n.oficial["motivo"] for n in novos[:6]] == ["rede"] * 6
    assert resumo["nao_lidos"] == {"rede": 6}


def test_pagina_inexistente_ilegivel_e_leitor_com_defeito():
    imoveis = [imovel(1), imovel(2), imovel(3), imovel(4)]
    novos, resumo, _ = rodar(imoveis, {
        f"https://{SITE}/lote/2": "<html>lista de lotes</html>",
        f"https://{SITE}/lote/3": "defeito",
        f"https://{SITE}/lote/4": "lote|aberto|9|1000000",
    })
    assert [n.oficial.get("motivo") for n in novos] == ["nao_encontrada", "layout", "layout", None]
    assert all(n.status == "aberto" for n in novos)
    assert [(p.data, p.lance_min) for p in novos[0].pracas] == [(p.data, p.lance_min) for p in imoveis[0].pracas]
    assert resumo["nao_lidos"] == {"layout": 2, "nao_encontrada": 1} and resumo["lidos"] == 1


def test_teto_de_tempo_deixa_o_resto_para_depois_comecando_pelo_leilao_mais_proximo():
    imoveis = [imovel(3), imovel(1), imovel(2)]
    relogio = iter(range(0, 1000, 10))
    novos, resumo, cliente = rodar(
        imoveis, {f"https://{SITE}/lote/{n}": f"lote|aberto|{5 + n}|1000000" for n in (1, 2, 3)},
        segundos=15, relogio=lambda: next(relogio))
    assert paginas_pedidas(cliente) == [f"https://{SITE}/lote/1"]  # o de leilão mais próximo
    assert [n.oficial.get("motivo") for n in novos] == ["tempo", None, "tempo"]
    assert resumo["nao_lidos"] == {"tempo": 2}


def test_leitura_de_ontem_vale_quando_a_de_hoje_falha():
    ontem = AGORA - timedelta(days=1)
    cliente = ClienteFalso({f"https://{SITE}/lote/1": "lote|aberto|6|880000", f"https://{SITE}/lote/2": "lote|arrematado|7|1000000"})
    de_ontem, _ = complementar([imovel(1), imovel(2)], ontem, fabrica=lambda: cliente, paralelo=False)
    anteriores = {i.id: i for i in de_ontem}

    # hoje o lote 1 não responde, o 2 saiu do ar e o 3 (nunca lido) também falha; o 4 é lido
    hoje = [imovel(1), imovel(2), imovel(3), imovel(4)]
    novos, resumo, _ = rodar(hoje, {
        f"https://{SITE}/lote/1": ErroDeRede("u", 500, "http"),
        f"https://{SITE}/lote/3": ErroDeRede("u", 500, "http"),
        f"https://{SITE}/lote/4": "lote|aberto|9|1000000",
    }, anteriores=anteriores)
    assert novos[0].lance_min == 880_000.0 and novos[0].oficial["em"] == iso(ontem)
    assert novos[1].status == "arrematado" and novos[1].oficial["em"] == iso(ontem)
    assert novos[2].oficial == {"em": iso(AGORA), "site": "leiloeiro.test", "lido": False, "motivo": "rede"}
    assert resumo["reaproveitados"] == 2 and resumo["lidos"] == 1

    # sem acesso a nada, o que já se sabia do site continua valendo e o resto fica como veio da fonte
    falha = ErroDeRede("u", None, "conexao")
    sem_rede, resumo, _ = rodar([imovel(1), imovel(2), imovel(3)], {f"https://{SITE}/robots.txt": falha},
                                anteriores=anteriores)
    assert sem_rede[0].lance_min == 880_000.0 and sem_rede[1].status == "arrematado"
    assert sem_rede[2].oficial is None
    assert resumo["sem_acesso"] is True and resumo["reaproveitados"] == 2


def test_enriquecimento_que_tira_o_registro_do_escopo_mantem_o_texto_da_fonte():
    texto = "Sítio com 12 ha em Cidade Exemplo, com casa sede e pomar, ocupado pelo executado. " * 2
    original = imovel(1)
    novos, _, _ = rodar([original], {f"https://{SITE}/lote/1": f"lote|aberto|6|880000|{texto}"},
                        enriquecedor=lambda i, agora: None)
    assert novos[0].descricao == original.descricao and novos[0].lance_min == 880_000.0
    assert novos[0].oficial["lido"] is True


def test_roda_em_paralelo_com_um_fio_por_site():
    imoveis = [imovel(1), imovel(2), imovel(3, host=OUTRO)]
    novos, resumo, cliente = rodar(imoveis, {
        f"https://{SITE}/lote/1": "lote|aberto|6|1000000", f"https://{SITE}/lote/2": "lote|aberto|7|1000000",
        f"https://{OUTRO}/lote/3": "<html>" + "x" * 500 + "</html>",
    }, paralelo=True)
    assert resumo["lidos"] == 3 and all(n.oficial["lido"] for n in novos)
    assert sorted(paginas_pedidas(cliente)) == sorted(i.url for i in imoveis)


def test_nada_a_conferir_e_frases_do_resumo():
    novos, resumo, cliente = rodar([imovel(1, status="suspenso"), imovel(2, url="http://sem-https.test/2")], {})
    assert cliente.chamadas == [] and resumo["tentados"] == 0
    assert frase_do_resumo(resumo) == "Páginas oficiais: nenhum anúncio aberto para conferir."
    assert frase_do_resumo(None).startswith("Páginas oficiais: nenhum")
    frase = frase_do_resumo({"tentados": 10, "lidos": 7, "corrigidos": 2, "fechados": 1,
                             "nao_lidos": {"bloqueio": 2, "rede": 1}, "segundos": 12.3})
    assert "7 lidas de 10" in frase and "2 (o site não permite leitura automática)" in frase and "12.3 s" in frase


def test_cliente_padrao_se_identifica_e_espera_entre_pedidos():
    cliente = cliente_padrao()
    assert cliente.sessao.headers["User-Agent"] == AGENTE
    assert cliente.intervalo_por_host == INTERVALO_PADRAO >= 3.0 and cliente.tentativas == 2


# ----- site que deixa de devolver páginas de lote no meio da rodada --------------------------------

LOTE = "lote|aberto|6|1000000"
OUTRA_COISA = "<html>lista de lotes</html>"


def ate_a(vez, depois, antes=LOTE):
    """Resposta que muda: ``antes`` até o pedido de número ``vez`` (contando todos os endereços), ``depois`` a partir daí."""
    conta = {"n": 0}

    def responder(url):
        conta["n"] += 1
        return antes if conta["n"] <= vez else depois

    return responder


def lotes(numeros):
    return [f"https://{SITE}/lote/{n}" for n in numeros]


def test_site_que_para_de_devolver_lotes_e_deixado_para_a_proxima_rodada():
    imoveis = [imovel(n) for n in range(1, 9)]
    resposta = ate_a(2, OUTRA_COISA)
    novos, resumo, cliente = rodar([*imoveis, imovel(9, host=OUTRO)], {
        **{url: resposta for url in lotes(range(1, 9))}, f"https://{OUTRO}/lote/9": "<html>" + "x" * 500 + "</html>"})
    # três páginas fora do padrão em seguida; o lote 2, relido como controle, também não vem mais: para aí
    assert [u for u in paginas_pedidas(cliente) if SITE in u] == lotes([1, 2, 3, 4, 5, 2])
    assert [n.oficial.get("motivo") for n in novos[:8]] == [None, None, *["layout"] * 6]
    assert resumo["interrompidos"] == {"leiloeiro.test": "layout"} and resumo["nao_lidos"] == {"layout": 6}
    frase = frase_do_resumo(resumo)
    assert "Leitura interrompida no meio em leiloeiro.test (página fora do padrão esperado)" in frase


def test_lotes_fora_do_padrao_com_o_site_respondendo_nao_interrompem_a_leitura():
    imoveis = [imovel(n) for n in range(1, 7)]
    respostas = {url: LOTE for url in lotes([1, 5, 6])}
    respostas.update({url: OUTRA_COISA for url in lotes([2, 3, 4])})
    novos, resumo, cliente = rodar(imoveis, respostas)
    assert paginas_pedidas(cliente) == lotes([1, 2, 3, 4, 1, 5, 6])  # o lote 1 é relido e continua vindo
    assert [n.oficial.get("motivo") for n in novos] == [None, "layout", "layout", "layout", None, None]
    assert "interrompidos" not in resumo and resumo["lidos"] == 3


@pytest.mark.parametrize("estranha", [OUTRA_COISA, "sumiu"])
def test_sem_lote_lido_para_servir_de_controle_a_leitura_para_na_quinta_pagina_estranha(estranha):
    imoveis = [imovel(n) for n in range(1, 9)]
    novos, resumo, cliente = rodar([*imoveis, imovel(9, host=OUTRO)], {
        **{url: estranha for url in lotes(range(1, 9))}, f"https://{OUTRO}/lote/9": "<html>" + "x" * 500 + "</html>"})
    assert [u for u in paginas_pedidas(cliente) if SITE in u] == lotes([1, 2, 3, 4, 5])
    assert [n.oficial.get("motivo") for n in novos[:8]] == ["layout"] * 8
    assert resumo["interrompidos"] == {"leiloeiro.test": "layout"}


def test_falhas_de_rede_seguidas_depois_de_o_site_responder_ficam_anotadas_como_interrupcao():
    imoveis = [imovel(n) for n in range(1, 7)]
    respostas = {url: ErroDeRede("u", 503, "http") for url in lotes(range(2, 7))}
    respostas[lotes([1])[0]] = LOTE
    novos, resumo, cliente = rodar(imoveis, respostas)
    assert paginas_pedidas(cliente) == lotes([1, 2, 3, 4])
    assert [n.oficial.get("motivo") for n in novos] == [None, *["rede"] * 5]
    assert resumo["interrompidos"] == {"leiloeiro.test": "rede"}
    assert "Leitura interrompida no meio em leiloeiro.test (sem resposta)" in frase_do_resumo(resumo)


def test_site_que_nunca_respondeu_nao_e_dado_como_leitura_interrompida():
    imoveis = [imovel(n) for n in range(1, 6)]
    respostas = {url: ErroDeRede("u", 503, "http") for url in lotes(range(1, 6))}
    respostas[f"https://{OUTRO}/lote/9"] = "<html>" + "x" * 500 + "</html>"
    _, resumo, cliente = rodar([*imoveis, imovel(9, host=OUTRO)], respostas)
    assert [u for u in paginas_pedidas(cliente) if SITE in u] == lotes([1, 2, 3])
    assert "interrompidos" not in resumo and resumo["nao_lidos"] == {"rede": 5}


def test_pagina_de_nao_encontrado_com_o_site_respondendo_e_lote_retirado():
    imoveis = [imovel(1), imovel(2), imovel(3)]
    novos, resumo, cliente = rodar(imoveis, {**{url: LOTE for url in lotes([1, 3])}, lotes([2])[0]: "sumiu"})
    assert paginas_pedidas(cliente) == lotes([1, 2, 1, 3])  # o lote 1 é relido para confirmar
    assert [n.oficial.get("motivo") for n in novos] == [None, "nao_encontrada", None]
    assert "interrompidos" not in resumo and resumo["nao_lidos"] == {"nao_encontrada": 1}


def test_pagina_de_nao_encontrado_para_qualquer_lote_nao_e_lote_retirado():
    imoveis = [imovel(n) for n in range(1, 8)]
    resposta = ate_a(2, "sumiu")
    novos, resumo, cliente = rodar(imoveis, {url: resposta for url in lotes(range(1, 8))})
    # o terceiro lote "sumiu"; o segundo, relido, "sumiu" também: é o site, e a leitura para sem acusar ninguém
    assert paginas_pedidas(cliente) == lotes([1, 2, 3, 2])
    assert [n.oficial.get("motivo") for n in novos] == [None, None, *["layout"] * 5]
    assert resumo["interrompidos"] == {"leiloeiro.test": "layout"} and "nao_encontrada" not in resumo["nao_lidos"]


def test_nao_encontrado_antes_de_haver_controle_e_consultado_de_novo_quando_o_site_devolve_um_lote():
    # O primeiro lote da fila "sumiu" e ainda não há lote lido para desempatar. Quando o seguinte é lido,
    # o primeiro é consultado outra vez: continua "não encontrado" com o site respondendo, então saiu do ar.
    novos, resumo, cliente = rodar([imovel(1), imovel(2), imovel(3)],
                                   {lotes([1])[0]: "sumiu", lotes([2])[0]: LOTE, lotes([3])[0]: LOTE})
    assert paginas_pedidas(cliente) == lotes([1, 2, 1, 3])
    assert [n.oficial.get("motivo") for n in novos] == ["nao_encontrada", None, None]
    assert "interrompidos" not in resumo


def test_site_que_recusava_no_comeco_da_rodada_nao_gera_alarme_de_lote_retirado():
    # O site respondia "não encontrado" a tudo (resto de uma recusa anterior) e voltou ao normal no terceiro pedido.
    resposta = ate_a(2, LOTE, antes="sumiu")
    novos, resumo, cliente = rodar([imovel(n) for n in (1, 2, 3, 4)], {url: resposta for url in lotes([1, 2, 3, 4])})
    assert paginas_pedidas(cliente) == lotes([1, 2, 3, 1, 2, 4])  # os dois primeiros são consultados de novo e lidos
    assert [n.oficial["lido"] for n in novos] == [True] * 4
    assert "nao_lidos" not in resumo and "interrompidos" not in resumo and resumo["lidos"] == 4


def test_nao_encontrado_sem_controle_e_sem_lote_lido_depois_fica_sem_veredito():
    novos, resumo, cliente = rodar([imovel(1), imovel(2), imovel(9, host=OUTRO)], {
        lotes([1])[0]: "sumiu", lotes([2])[0]: OUTRA_COISA, f"https://{OUTRO}/lote/9": "<html>" + "x" * 500 + "</html>"})
    assert [u for u in paginas_pedidas(cliente) if SITE in u] == lotes([1, 2])
    assert [n.oficial.get("motivo") for n in novos[:2]] == ["layout", "layout"]  # nada de "lote retirado" sem prova


def test_releitura_de_controle_que_falha_na_rede_tambem_interrompe():
    imoveis = [imovel(n) for n in range(1, 5)]
    vezes = {"n": 0}

    def lote_um(url):
        vezes["n"] += 1
        return LOTE if vezes["n"] == 1 else ErroDeRede("u", 503, "http")

    novos, resumo, cliente = rodar(imoveis, {lotes([1])[0]: lote_um, **{url: "sumiu" for url in lotes([2, 3, 4])}})
    assert paginas_pedidas(cliente) == lotes([1, 2, 1])
    assert [n.oficial.get("motivo") for n in novos] == [None, "layout", "layout", "layout"]
    assert resumo["interrompidos"] == {"leiloeiro.test": "layout"}


# ----- a vez de cada lote ---------------------------------------------------------------------------

def test_leilao_proximo_primeiro_e_os_distantes_pela_leitura_mais_antiga():
    def distante(n, dias):
        return imovel(n, pracas=[Praca(1, iso(em(dias)), 1_000_000.0)])

    def lido_ha(registro, dias):
        return replace(registro, oficial={"em": iso(AGORA - timedelta(days=dias)), "site": "Leiloeiro de Teste", "lido": True})

    lido_ontem, lido_ha_tres_dias, nunca_lido, sem_sucesso = distante(1, 30), distante(2, 40), distante(3, 50), distante(4, 35)
    proximo = imovel(5, pracas=[Praca(1, iso(em(5)), 1_000_000.0)])
    no_limite = imovel(6, pracas=[Praca(1, iso(AGORA + timedelta(days=10)), 1_000_000.0)])
    logo_depois = imovel(7, pracas=[Praca(1, iso(AGORA + timedelta(days=10, minutes=1)), 1_000_000.0)])
    anteriores = {
        lido_ontem.id: lido_ha(lido_ontem, 1), lido_ha_tres_dias.id: lido_ha(lido_ha_tres_dias, 3),
        proximo.id: lido_ha(proximo, 0.2),
        sem_sucesso.id: replace(sem_sucesso, oficial={"em": iso(AGORA - timedelta(days=1)), "site": "x", "lido": False, "motivo": "rede"}),
    }
    imoveis = [lido_ontem, lido_ha_tres_dias, nunca_lido, sem_sucesso, proximo, no_limite, logo_depois]
    _, _, cliente = rodar(imoveis, {i.url: "lote|aberto|30|1000000" for i in imoveis}, anteriores=anteriores)
    # os de leilão em até 10 dias, pela data (mesmo lidos há pouco); depois os sem leitura (pela data) e,
    # por fim, da leitura mais antiga para a mais nova
    assert paginas_pedidas(cliente) == [i.url for i in (
        proximo, no_limite, logo_depois, sem_sucesso, nunca_lido, lido_ha_tres_dias, lido_ontem)]


def test_teto_de_tempo_com_revezamento_alcanca_na_rodada_seguinte_quem_ficou_de_fora():
    def distante(n):
        return imovel(n, pracas=[Praca(1, iso(em(30 + n)), 1_000_000.0)])

    imoveis = [distante(n) for n in (1, 2, 3, 4)]
    respostas = {i.url: f"lote|aberto|{30 + n}|1000000" for n, i in zip((1, 2, 3, 4), imoveis)}
    relogio = iter(range(0, 10_000, 10))
    primeira, _, cliente = rodar(imoveis, respostas, segundos=25, relogio=lambda: next(relogio))
    assert paginas_pedidas(cliente) == [imoveis[0].url, imoveis[1].url]
    relogio = iter(range(0, 10_000, 10))
    amanha = AGORA + timedelta(days=1)
    outro = ClienteFalso(respostas)
    complementar(imoveis, amanha, fabrica=lambda: outro, paralelo=False, segundos=25, relogio=lambda: next(relogio),
                 anteriores={i.id: i for i in primeira})
    assert paginas_pedidas(outro) == [imoveis[2].url, imoveis[3].url]  # a vez dos que não foram lidos ontem


# ----- leitor que quebrou (o site mudou a página) --------------------------------------------------

def test_site_que_fecha_quase_todos_os_lotes_de_uma_vez_e_tratado_como_leitura_suspeita():
    imoveis = [imovel(n) for n in range(1, 9)]
    respostas = {f"https://{SITE}/lote/{n}": f"lote|encerrado|{5 + n}|1000000" for n in range(1, 9)}
    novos, resumo, _ = rodar(imoveis, respostas)
    assert all(n.status == "aberto" for n in novos)
    assert all("parece incorreta" in n.oficial["avisos"][0] and "situacao" not in n.oficial for n in novos)
    assert resumo["suspeitos"] == {"leiloeiro.test": 8} and resumo["fechados"] == 0
    assert "ATENÇÃO: leitura suspeita" in frase_do_resumo(resumo)


def test_poucos_lotes_fechados_antes_da_data_sao_aceitos():
    imoveis = [imovel(n) for n in range(1, 9)]
    respostas = {f"https://{SITE}/lote/{n}": f"lote|aberto|{5 + n}|1000000" for n in range(1, 9)}
    respostas[f"https://{SITE}/lote/2"] = "lote|arrematado|7|1000000"
    respostas[f"https://{SITE}/lote/5"] = "lote|suspenso|10|1000000"
    novos, resumo, _ = rodar(imoveis, respostas)
    assert [n.status for n in novos] == ["aberto", "arrematado", "aberto", "aberto", "suspenso", "aberto", "aberto", "aberto"]
    assert "suspeitos" not in resumo and resumo["fechados"] == 2 and resumo["lidos"] == 8


def test_lotes_fechados_com_as_datas_ja_passadas_nao_sao_suspeitos():
    # um leilão com vários lotes terminou ontem: todos fecham no mesmo dia, e isso é normal
    imoveis = [imovel(n, pracas=[Praca(1, iso(em(-9)), 1_000_000.0), Praca(2, None, 600_000.0)]) for n in range(1, 7)]
    respostas = {f"https://{SITE}/lote/{n}": "lote|encerrado|-1|600000" for n in range(1, 7)}
    novos, resumo, _ = rodar(imoveis, respostas)
    assert all(n.status == "encerrado" for n in novos) and "suspeitos" not in resumo and resumo["fechados"] == 6


def test_site_que_corrige_o_valor_de_quase_todos_os_lotes_e_tratado_como_leitura_suspeita():
    imoveis = [imovel(n) for n in range(1, 9)]
    respostas = {f"https://{SITE}/lote/{n}": f"lote|aberto|{5 + n}|500000" for n in range(1, 9)}
    respostas[f"https://{SITE}/lote/8"] = "lote|aberto|13|1000000"
    novos, resumo, _ = rodar(imoveis, respostas)
    assert [n.oficial.get("motivo") for n in novos] == ["layout"] * 7 + [None]
    assert all(n.lance_min == 1_000_000.0 for n in novos)
    assert resumo["suspeitos"] == {"leiloeiro.test": 7} and resumo["lidos"] == 1
    assert resumo["nao_lidos"] == {"layout": 7} and resumo["corrigidos"] == 0


def test_diferenca_de_minutos_em_todos_os_lotes_nao_e_suspeita():
    imoveis = [imovel(n) for n in range(1, 9)]
    leitor = oficial._LEITORES[SITE]
    original = leitor.ler

    def com_minutos(pagina, url):
        lida = original(pagina, url)
        lida.pracas[0].data = lida.pracas[0].data.replace(minute=57, hour=13)
        return lida

    leitor.ler = com_minutos
    try:
        respostas = {f"https://{SITE}/lote/{n}": f"lote|aberto|{5 + n}|1000000" for n in range(1, 9)}
        novos, resumo, _ = rodar(imoveis, respostas)
    finally:
        del leitor.ler
    assert "suspeitos" not in resumo and resumo["corrigidos"] == 8
    assert all(n.oficial["corrigido"][0]["campo"] == "data" for n in novos)
