"""Leitor da página de lote da Superbid, com páginas inventadas (``amostras/oficial/superbid_*.html``).

As páginas de exemplo imitam a estrutura do site (dados do lote em ``__NEXT_DATA__``, cercados de menus,
outros lotes e textos de ajuda), mas todo o conteúdo é fictício. As variações de situação são feitas
alterando os dados embutidos da página de duas praças, sem novos arquivos.
"""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Callable

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import leitor_para, superbid
from garimpo.oficial.base import PaginaIlegivel, PaginaNaoEncontrada

AMOSTRAS = Path(__file__).parent / "amostras" / "oficial"
LER = superbid.LEITOR.ler
URL = "https://www.superbid.net/oferta/sitio-exemplo-com-12-ha-9000001"
_RE_DADOS = re.compile(r'(<script id="__NEXT_DATA__"[^>]*>)(.*?)(</script>)', re.S)


def pagina(nome: str) -> str:
    return (AMOSTRAS / f"superbid_{nome}.html").read_text(encoding="utf-8")


def com_dados(html: str, mudar: Callable[[dict, dict], None]) -> str:
    """A mesma página com os dados embutidos alterados por ``mudar(oferta, pageProps)``."""
    achado = _RE_DADOS.search(html)
    dados = copy.deepcopy(json.loads(achado.group(2)))
    props = dados["props"]["pageProps"]
    mudar(props["offerDetails"]["offers"][0], props)
    return html[:achado.start(2)] + json.dumps(dados, ensure_ascii=False) + html[achado.end(2):]


def brt(ano: int, mes: int, dia: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(ano, mes, dia, hora, minuto, tzinfo=BRT)


def test_o_leitor_atende_o_endereco_do_site():
    assert leitor_para(URL) is superbid.LEITOR
    assert leitor_para("https://superbid.exemplo.com/oferta/x-1") is None


# ----- lote judicial com duas praças -----------------------------------------------------

def test_lote_judicial_aberto_com_duas_pracas():
    lido = LER(pagina("duas_pracas"), URL)
    assert lido.site == "Superbid"
    assert (lido.situacao, lido.situacao_texto) == ("aberto", "")
    assert lido.modalidade_texto == "Leilão judicial"
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [
        (1, "1ª praça", brt(2027, 3, 10, 14), 500000.0),
        (2, "2ª praça", brt(2027, 3, 31, 14), 300000.0),
    ]
    assert lido.processo == "1234567-89.2021.8.26.0999"
    assert lido.lance_atual is None          # ninguém deu lance: o "lance atual" do site é só o lance inicial
    assert lido.compre_ja is None
    assert lido.avisos == [] and lido.notas == []


def test_so_os_dados_do_proprio_lote_sao_lidos():
    """A página mostra outros lotes ("Encerrado", "Vendido", "ocupada") e textos de ajuda: nada disso entra."""
    html = pagina("duas_pracas")
    assert "Outro Lote" in html and "Vendido" in html and "ocupada" in html
    lido = LER(html, URL)
    assert lido.situacao == "aberto"
    assert lido.descricao.startswith("Sítio Exemplo com 12 ha em Cidade Exemplo/SP. Imóvel rural denominado Sítio Exemplo")
    for alheio in ("Outro Lote", "Vendido", "ocupada", "Como dar", "Tribunal Exemplo", "Pessoa Exemplo", "Banco Exemplo"):
        assert alheio not in lido.descricao
    assert "<" not in lido.descricao        # a descrição detalhada vem em HTML e sai como texto


def test_edital_do_evento_e_anexos_do_lote_viram_documentos():
    lido = LER(pagina("duas_pracas"), URL)
    assert [(d.tipo, d.url) for d in lido.documentos] == [
        ("edital", "https://s.superbid.net/event/700001/attachment/edital-exemplo.pdf"),
        ("matricula", "https://s.superbid.net/attachment/aa/bb/aabb0001-exemplo.pdf"),   # nome sem o acento
        ("laudo", "https://s.superbid.net/laudo/cc/dd/ccdd0002-exemplo.pdf"),            # pelo caminho /laudo/
        ("processo", "https://s.superbid.net/attachment/ee/ff/eeff0003-exemplo.pdf"),
    ]
    assert lido.documentos[0].titulo == "Edital"


def test_edital_de_outro_evento_nao_e_atribuido_ao_lote():
    def outro_evento(oferta, props):
        props["eventDetails"]["events"][0]["id"] = 700099
    lido = LER(com_dados(pagina("duas_pracas"), outro_evento), URL)
    assert "edital" not in [d.tipo for d in lido.documentos]
    assert lido.notas == [superbid.AVISO_SEM_EDITAL]
    assert lido.avisos == []                # falta de edital informa, não põe a leitura em dúvida


def test_foto_nao_e_documento_e_nome_corrompido_ganha_o_nome_do_tipo():
    def anexos(oferta, props):
        oferta["product"]["attachments"] = [
            {"originalFileName": "fachada.jpg", "contentType": "image/jpeg",
             "link": "https://s.superbid.net/attachment/aa/fachada.jpg"},
            {"originalFileName": "matr\ufffdcula 9.876.pdf", "contentType": "application/pdf",
             "link": "https://s.superbid.net/attachment/bb/doc.pdf"},
            {"originalFileName": "sem link.pdf", "contentType": "application/pdf", "link": ""},
            {"originalFileName": "inseguro.pdf", "link": "http://s.superbid.net/attachment/cc/doc.pdf"},
        ]
    lido = LER(com_dados(pagina("duas_pracas"), anexos), URL)
    assert [(d.tipo, d.titulo) for d in lido.documentos if d.tipo != "edital"] == [("matricula", "Matrícula")]


def test_lance_atual_so_quando_houve_lance_e_o_site_mostra_o_valor():
    def com_lance(oferta, props):
        oferta["hasBids"], oferta["totalBids"] = True, 3
        oferta["offerDetail"]["currentMaxBid"] = 520000.0
    assert LER(com_dados(pagina("duas_pracas"), com_lance), URL).lance_atual == 520000.0

    def escondido(oferta, props):
        com_lance(oferta, props)
        oferta["hidePrices"] = True
    assert LER(com_dados(pagina("duas_pracas"), escondido), URL).lance_atual is None


# ----- situação ---------------------------------------------------------------------------

def _fechar(oferta: dict, marca: str) -> None:
    oferta["statusId"] = 3
    oferta["offerStatus"].update({"giveYourBid": False, marca: True})


@pytest.mark.parametrize("marca, situacao, rotulo", [
    ("stabbed", "suspenso", "Sustado"),
    ("sold", "arrematado", "Vendido"),
    ("removed", "cancelado", "Retirado do evento"),
])
def test_marcas_finais_do_site(marca, situacao, rotulo):
    lido = LER(com_dados(pagina("duas_pracas"), lambda oferta, props: _fechar(oferta, marca)), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == (situacao, rotulo, [])


def test_marca_final_junto_com_marca_de_aberto_fica_sem_situacao():
    def contraditorio(oferta, props):
        oferta["offerStatus"]["sold"] = True
    lido = LER(com_dados(pagina("duas_pracas"), contraditorio), URL)
    assert lido.situacao is None
    assert lido.avisos == ['A página marca o lote como "Vendido" e, ao mesmo tempo, como aberto.']


def test_sub_judice_e_reservado_pedem_conferencia_no_site():
    def sub_judice(oferta, props):
        oferta["offerStatus"]["subjudice"] = True
    lido = LER(com_dados(pagina("duas_pracas"), sub_judice), URL)
    assert lido.situacao is None
    assert lido.avisos == ["A página marca o lote como sub judice: confira no site se ele ainda está à venda."]


def test_aberto_com_data_ja_passada_nao_e_dado_como_aberto():
    def atrasado(oferta, props):
        oferta["currentTimestamp"] = "2027-03-11 09:00:00"
    lido = LER(com_dados(pagina("duas_pracas"), atrasado), URL)
    assert (lido.situacao, lido.avisos) == (None, [superbid.AVISO_ABERTO_COM_DATA_PASSADA])


def test_primeira_praca_fechada_com_a_segunda_por_vir_nao_fecha_o_lote():
    def primeira_fechada(oferta, props):
        oferta["statusId"] = 3
        oferta["offerStatus"].update({"giveYourBid": False, "closed": True})
        oferta["currentTimestamp"] = "2027-03-11 09:00:00"
        oferta["endDate"] = "2027-03-10 14:03:10"     # a hora em que a oferta saiu do ar
    lido = LER(com_dados(pagina("duas_pracas"), primeira_fechada), URL)
    assert (lido.situacao, lido.avisos) == (None, [superbid.AVISO_PRACA_FECHADA])
    # Fechada, vale a data marcada da praça, não a hora em que a oferta saiu do ar.
    assert [p.data for p in lido.pracas] == [brt(2027, 3, 10, 14), brt(2027, 3, 31, 14)]


def test_ultima_praca_fechada_encerra_o_lote():
    def tudo_fechado(oferta, props):
        oferta["statusId"] = 6
        oferta["offerStatus"].update({"giveYourBid": False, "closedToBids": True})
        oferta["currentTimestamp"] = "2027-04-01 09:00:00"
    lido = LER(com_dados(pagina("duas_pracas"), tudo_fechado), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == ("encerrado", "Fechado para lances", [])


def test_sem_marca_reconhecida_a_situacao_fica_vazia():
    def sem_marca(oferta, props):
        oferta["statusId"] = 42
        oferta["offerStatus"]["giveYourBid"] = False
    lido = LER(com_dados(pagina("duas_pracas"), sem_marca), URL)
    assert (lido.situacao, lido.avisos) == (None, [superbid.AVISO_SEM_SITUACAO])


def test_pracas_que_nao_se_ligam_ao_lote_nao_sao_usadas():
    def desligadas(oferta, props):
        for etapa in oferta["eventPipeline"]["stages"] + oferta["auction"]["eventPipeline"]["stages"]:
            etapa["eventId"] += 50
    lido = LER(com_dados(pagina("duas_pracas"), desligadas), URL)
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [(0, "Praça única", brt(2027, 3, 10, 14), 500000.0)]
    assert lido.avisos == [superbid.AVISO_PRACAS_SEM_LIGACAO]


# ----- lote fechado, tomada de preço e páginas que não são de lote -------------------------

def test_lote_fechado():
    lido = LER(pagina("fechado"), "https://www.superbid.net/oferta/fazenda-exemplo-9000003")
    assert (lido.situacao, lido.situacao_texto) == ("encerrado", "Encerrado")
    assert lido.modalidade_texto == "Leilão"
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [(0, "Praça única", brt(2026, 11, 10, 15), 900000.0)]
    assert lido.lance_atual is None
    assert lido.descricao == "Fazenda Exemplo com 80 ha em Cidade Exemplo/SP, com pastagem e represa."
    assert lido.documentos == [] and lido.avisos == []
    assert lido.notas == [superbid.AVISO_SEM_EDITAL]


def test_tomada_de_preco_tem_preco_de_compra_imediata_e_fim_da_oferta():
    lido = LER(pagina("tomada_de_preco"), "https://www.superbid.net/oferta/terreno-exemplo-9000002")
    assert lido.situacao == "aberto"
    assert lido.modalidade_texto == "Tomada de preço"
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [
        (0, "Encerramento da oferta", brt(2027, 2, 28, 18, 1), 640000.0)]
    assert lido.compre_ja == 800000.0        # o preço em destaque no site é o de compra imediata, não o lance mínimo
    assert [d.tipo for d in lido.documentos] == ["matricula"]
    assert lido.notas == []                  # tomada de preço não tem edital de leilão: a falta dele não é notícia
    assert "Imóvel ocupado." in lido.descricao


def test_pagina_sem_dados_de_lote_e_ilegivel():
    for html in (pagina("nao_e_lote"), "", "<html><body><h1>Página não encontrada</h1></body></html>",
                 '<script id="__NEXT_DATA__" type="application/json">{quebrado</script>'):
        with pytest.raises(PaginaIlegivel):
            LER(html, URL)


def test_pagina_de_nao_encontrado_do_site_e_reconhecida():
    # O site responde 200 com a sua página "/404" (montada à mão, sem nenhum dado real).
    dados = {"props": {"pageProps": {"_nextI18Next": {"initialLocale": "pt-BR"}, "styleConfig": {"portalId": 1}}},
             "page": "/404", "query": {}, "buildId": "exemplo"}
    html = ('<html><head><title></title></head><body><div id="__next"></div>'
            f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(dados)}</script></body></html>')
    with pytest.raises(PaginaNaoEncontrada):
        LER(html, URL)
    # A exceção é um caso de página ilegível: quem não a conhece trata como tal.
    assert issubclass(PaginaNaoEncontrada, PaginaIlegivel)
    # Página de lote de verdade não cai nesse caso, e outra rota sem lote continua só "ilegível".
    assert LER(pagina("duas_pracas"), "https://www.superbid.net/oferta/lote-exemplo").situacao == "aberto"
    outra = html.replace('"/404"', '"/busca"')
    with pytest.raises(PaginaIlegivel) as erro:
        LER(outra, URL)
    assert not isinstance(erro.value, PaginaNaoEncontrada)


def test_dados_de_outro_lote_no_endereco_pedido_sao_recusados():
    with pytest.raises(PaginaIlegivel, match="outro lote"):
        LER(pagina("duas_pracas"), "https://www.superbid.net/oferta/outro-lote-9999999")
    # Endereço sem número do lote: vale a única oferta da página.
    assert LER(pagina("duas_pracas"), "https://www.superbid.net/oferta/lote-exemplo").situacao == "aberto"


def test_o_leitor_nao_consulta_o_relogio_da_maquina():
    """A data "passada" é medida pela hora do servidor que vem na página: a leitura é a mesma em qualquer dia."""
    def sem_hora_do_servidor(oferta, props):
        oferta.pop("currentTimestamp")
    lido = LER(com_dados(pagina("fechado"), sem_hora_do_servidor), "https://www.superbid.net/oferta/fazenda-exemplo-9000003")
    assert (lido.situacao, lido.avisos) == (None, [superbid.AVISO_SEM_SITUACAO])
