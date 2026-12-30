"""Leitor da página de anúncio do Leilão VIP, com páginas inventadas montadas aqui mesmo.

``pagina()`` monta uma página com a estrutura que o leitor documenta: o selo de situação
(``detan-situation``), as faixas que o site deixa escondidas em toda página (``d-none``), o quadro
``an-desc``, a caixa de lance, os documentos e a descrição (``an-description``), seguida das notas gerais
do comitente. Todo o conteúdo é fictício.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import leilaovip, leitor_para
from garimpo.oficial.base import PaginaIlegivel

LER = leilaovip.LEITOR.ler
URL = "https://www.leilaovip.com.br/evento/anuncio/sitio-exemplo-com-12-ha-54321"
ARQUIVOS = "https://arquivos-exemplo.leilaovip.com.br/anuncios/54321"


def linha(rotulo: str, *valores: str, classe: str = "an-descitm-fll") -> str:
    return f'<span class="an-descitm">{rotulo}</span>' + "".join(f'<span class="{classe}">{v}</span>' for v in valores)


DOIS_LEILOES = (linha("1º Leilão", "10/03/2027 14:00", "R$ 500.000,00", classe="an-descitm-fll-resume")
                + linha("2º Leilão", "31/03/2027 14:00", "R$ 300.000,00"))
LEILAO_UNICO = (linha("Leilão Único") + linha("Data", "15/03/2027 15:30", "R$ 250.000,00")
                + linha("Remanescente Até:", "30/04/2027 18:00"))
VENDA_DIRETA = linha("Venda Direta", "R$ 350.000,00")
RESTO_DO_QUADRO = linha("Lote", "1") + linha("Categoria", "Imóveis") + linha("Situação", "Ocupado")
DOCUMENTOS = (f'<a class="an-document" href="{ARQUIVOS}/edital-exemplo.pdf">Edital</a>'
              f'<a class="an-document" href="{ARQUIVOS}/matricula-exemplo.pdf">Matrícula</a>'
              f'<a class="an-document" href="{ARQUIVOS}/avaliacao-exemplo.pdf">Avaliação</a>'
              f'<a class="an-link" href="{ARQUIVOS}/foto.jpg">Foto</a>')
ANUNCIO = ("<b>Sítio Exemplo com 12 ha em Cidade Exemplo/SP!</b><br><br>Imóvel rural com área de 12,00 hectares, "
           "casa sede e pomar.<br><br><b>Matrícula nº:</b> 12.345 do Registro de Imóveis de Cidade Exemplo.")


def pagina(*, estado: str = "AbertoParaOfertas", nome: str = "Aberto para lances", tipo: str = "Judicial",
           quadro: str = DOIS_LEILOES, rotulo_da_caixa: str = "Inicial:", valor_da_caixa: str = "500.000,00",
           faixas_visiveis: tuple[str, ...] = (), compre_ja: str = "R$ 0,00", anuncio: str = ANUNCIO,
           documentos: str = DOCUMENTOS, proprio: str = URL, estado_no_atributo: bool = True,
           com_descricao: bool = True, com_quadro: bool = True) -> str:
    def oculta(faixa: str) -> str:
        return "" if faixa in faixas_visiveis else "d-none "

    atributo = estado if estado_no_atributo else ""
    lateral = f'<div class="an-sidebar"><div class="an-desc">{quadro}{RESTO_DO_QUADRO}</div></div>' if com_quadro else ""
    descricao = f"""<div class="an-description"><div class="an-detail"><h2 class="mt-4">Descrição</h2>
<div><span class="an-end"><span>Endereço:</span> Estrada Exemplo, km 1, Bairro Exemplo</span></div>
<span class="an-cty"><span>Cidade:</span> Cidade Exemplo <span class="ms-2">Estado:</span> SP <span class="cep"></span></span>
<div class="mb-3"><span class="an-pro"><span>Processo:</span> <a href="https://esaj.tjsp.jus.br/cpopg/open.do">1234567-89.2021.8.26.0999</a></span></div>
<div class="mb-3"><span class="an-lei"><span>Leiloeiro:</span> Leiloeiro Exemplo - JUCESP nº 000</span></div>
<span class="an-obs">{anuncio}</span></div>
<div class="card"><div class="card-body"><div class="imagem-ajustavel"><p>Notas gerais do comitente: lotes vendidos, suspensos ou
cancelados não geram direito a indenização. Imóveis ocupados são de desocupação do comprador.</p></div></div></div>
<a class="an-map" href="https://www.google.com/maps/place/exemplo"><img src="{ARQUIVOS}/mapa.png"></a></div>""" if com_descricao else ""
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Sítio Exemplo | Leilão VIP</title>
<meta name="og:url" content="{proprio}"></head>
<body><main><form><div class="anuncio-View">
<div class="{oculta("encerrado")}box bg-danger box-highlight text-center mb-2 fs-3 fw-bold" data-bind-eventoEncerrado="">Leilão Encerrado</div>
<div class="{oculta("cancelado")}box bg-danger box-highlight text-center mb-2" data-bind-eventoCancelado="">Leilão Cancelado</div>
<div class="container-fluid"><div class="anuncio-grid">
<div class="anuncio-info mb-3">
<span class="an-dt"><span class="an-inflabel">Incremento:</span><span class="an-inffill">R$ 1.000,00</span></span>
<span class="an-dt"><span class="an-inflabel">Status:</span><span class="an-inffill">{nome}</span></span>
<span class="an-dt"><span class="an-inflabel">Tipo de Leilão:</span><span class="an-inffill">{tipo}</span></span>
<span class="an-dt"><span class="an-inflabel">Código:</span><span class="an-inffill">54321</span></span>
{documentos}
{descricao}
</div>
<div class="anuncio-acoes">
<div class="{oculta("vendido")}mb-2 text-center box box-highlight fw-bold text-uppercase" data-bind-vendidoPorCompreJa="">Vendido por Compre Já</div>
<div class="an-atual"><h2 class="an-lanceatual"><label data-bind-ofertaInicialOuAtual="">{rotulo_da_caixa}</label>
<span class="text-nowrap">R$ <span data-bind-valorAtual="">{valor_da_caixa}</span></span></h2>
<a class="d-block w-100 text-decoration-none"><div class="detan-situation anuncio-{estado} mt-1" data-bind-situacaoClass="{atributo}">
<span data-bind-situacaoNome="">{nome}</span></div></a></div>
<div class="{oculta("compre_ja")}box box-primary bg-warning mt-3 rounded" data-bind-compreJa="">
<button class="btn btn-warning fw-bold w-100 rounded" data-bind-valorCompreJa="">Compre Já {compre_ja}</button></div>
{lateral}
</div></div></div></div></form></main></body></html>"""


def brt(dia: int, mes: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2027, mes, dia, hora, minuto, tzinfo=BRT)


def pracas_de(lido) -> list[tuple]:
    return [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas]


def test_o_leitor_atende_os_dois_enderecos_do_site():
    assert leitor_para(URL) is leilaovip.LEITOR
    assert leitor_para("https://leilaovip.com.br/evento/anuncio/x-1") is leilaovip.LEITOR


def test_leilao_judicial_aberto_com_dois_leiloes():
    lido = LER(pagina(), URL)
    assert lido.site == "Leilão VIP"
    assert (lido.situacao, lido.situacao_texto, lido.modalidade_texto) == ("aberto", "Aberto para lances", "Judicial")
    assert pracas_de(lido) == [(1, "1º Leilão", brt(10, 3, 14), 500000.0), (2, "2º Leilão", brt(31, 3, 14), 300000.0)]
    assert lido.lance_atual is None            # a caixa diz "Inicial": ninguém ofertou ainda
    assert lido.compre_ja is None              # "Compre Já R$ 0,00" está em toda página, escondido
    assert lido.avaliacao is None
    assert lido.processo == "1234567-89.2021.8.26.0999"
    assert lido.avisos == [] and lido.notas == []


def test_descricao_tem_endereco_ocupacao_e_anuncio_sem_as_notas_gerais():
    lido = LER(pagina(), URL)
    assert lido.descricao == (
        "Endereço: Estrada Exemplo, km 1, Bairro Exemplo. Cidade: Cidade Exemplo Estado: SP. Situação: Ocupado. "
        "Sítio Exemplo com 12 ha em Cidade Exemplo/SP! Imóvel rural com área de 12,00 hectares, casa sede e pomar. "
        "Matrícula nº: 12.345 do Registro de Imóveis de Cidade Exemplo.")
    for alheio in ("Notas gerais", "indenização", "Leiloeiro Exemplo", "Leilão Encerrado", "Compre Já"):
        assert alheio not in lido.descricao


def test_documentos_sao_os_links_de_documento_do_lote():
    lido = LER(pagina(), URL)
    assert [(d.tipo, d.titulo, d.url) for d in lido.documentos] == [
        ("edital", "Edital", f"{ARQUIVOS}/edital-exemplo.pdf"),
        ("matricula", "Matrícula", f"{ARQUIVOS}/matricula-exemplo.pdf"),
        ("laudo", "Avaliação", f"{ARQUIVOS}/avaliacao-exemplo.pdf"),
    ]


@pytest.mark.parametrize("faixa, situacao", [("encerrado", "encerrado"), ("cancelado", "cancelado"), ("vendido", "arrematado")])
def test_faixa_do_topo_so_vale_quando_aparece(faixa, situacao):
    """As faixas existem em toda página com ``d-none``; visíveis, valem mais que o selo de lote aberto."""
    assert LER(pagina(), URL).situacao == "aberto"
    assert LER(pagina(faixas_visiveis=(faixa,)), URL).situacao == situacao
    # Um selo de lote fechado não é trocado pela faixa.
    assert LER(pagina(estado="Suspenso", nome="Suspenso", faixas_visiveis=(faixa,)), URL).situacao == "suspenso"


def test_lance_atual_e_compre_ja_quando_aparecem():
    lido = LER(pagina(estado="EmDisputa", nome="Em disputa", rotulo_da_caixa="Valor Atual", valor_da_caixa="512.000,00",
                      faixas_visiveis=("compre_ja",), compre_ja="R$ 900.000,00"), URL)
    assert (lido.situacao, lido.lance_atual, lido.compre_ja) == ("aberto", 512000.0, 900000.0)
    assert LER(pagina(rotulo_da_caixa="Outro rótulo"), URL).lance_atual is None


def test_leilao_unico_com_prazo_remanescente_usa_o_valor_inicial_da_caixa():
    lido = LER(pagina(tipo="Extrajudicial", quadro=LEILAO_UNICO, valor_da_caixa="250.000,00"), URL)
    assert pracas_de(lido) == [(1, "Leilão Único", brt(15, 3, 15, 30), 250000.0),
                               (0, "Remanescente até", brt(30, 4, 18), 250000.0)]
    assert lido.modalidade_texto == "Extrajudicial"
    assert lido.avisos == []
    so_a_data = LER(pagina(quadro=linha("Data", "15/03/2027 15:30", "R$ 250.000,00")), URL)
    assert pracas_de(so_a_data) == [(0, "Data", brt(15, 3, 15, 30), 250000.0)]


def test_venda_direta_tem_valor_sem_data():
    lido = LER(pagina(nome="Aberto para ofertas", tipo="Venda Direta", quadro=VENDA_DIRETA, valor_da_caixa="350.000,00"), URL)
    assert (lido.situacao, lido.situacao_texto, lido.modalidade_texto) == ("aberto", "Aberto para ofertas", "Venda Direta")
    assert pracas_de(lido) == [(0, "Venda Direta", None, 350000.0)]
    assert lido.avisos == []


@pytest.mark.parametrize("estado, situacao", [
    ("EmBreve", "em_breve"), ("DouLheDues", "aberto"), ("Vendido", "arrematado"), ("VendidoVendaDireta", "arrematado"),
    ("SemOfertas", "sem_lance"), ("Suspenso", "suspenso"), ("Cancelado", "cancelado"), ("Retirado", "cancelado"),
    ("EmAnalise", "encerrado"),
])
def test_estados_do_site(estado, situacao):
    assert LER(pagina(estado=estado, nome="Rótulo do site"), URL).situacao == situacao
    # O estado também vem só na classe do selo.
    assert LER(pagina(estado=estado, nome="Rótulo do site", estado_no_atributo=False), URL).situacao == situacao


@pytest.mark.parametrize("estado", ["Repasse", "Indisponivel", "NaoAbertoParaOfertas", "EstadoNovo"])
def test_estado_que_nao_diz_se_o_lote_esta_a_venda_fica_sem_situacao(estado):
    lido = LER(pagina(estado=estado, nome="Rótulo do site"), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == (None, "Rótulo do site", [leilaovip.AVISO_SEM_SITUACAO])


def test_avisos_de_quadro_e_de_descricao():
    sem_datas = LER(pagina(quadro=""), URL)
    assert (sem_datas.pracas, sem_datas.avisos) == ([], [leilaovip.AVISO_SEM_PRACAS])
    estranha = LER(pagina(quadro=DOIS_LEILOES + linha("Repescagem", "20/04/2027 10:00", "R$ 200.000,00")), URL)
    assert len(estranha.pracas) == 2
    assert estranha.avisos == ["A página do leiloeiro traz uma data que não foi reconhecida: Repescagem."]
    sem_descricao = LER(pagina(com_descricao=False), URL)
    assert sem_descricao.avisos == [leilaovip.AVISO_SEM_DESCRICAO]
    assert sem_descricao.processo is None


def test_avaliacao_do_quadro():
    assert LER(pagina(quadro=DOIS_LEILOES + linha("Avaliação", "R$ 800.000,00")), URL).avaliacao == 800000.0


def test_pagina_que_nao_e_de_anuncio_e_ilegivel():
    for html in ("", "<html><body><h1>Página não encontrada</h1></body></html>",
                 pagina(com_descricao=False, com_quadro=False)):
        with pytest.raises(PaginaIlegivel):
            LER(html, URL)


def test_pagina_de_outro_anuncio_e_recusada():
    outro = "https://www.leilaovip.com.br/evento/anuncio/fazenda-de-outro-anuncio-99999"
    with pytest.raises(PaginaIlegivel, match="outro anúncio"):
        LER(pagina(proprio=outro), URL)
    # Mesmo número com outro texto no endereço (o site renomeia anúncios) é o mesmo anúncio.
    renomeado = "https://www.leilaovip.com.br/evento/anuncio/sitio-exemplo-novo-nome-54321"
    assert LER(pagina(proprio=renomeado), URL).situacao == "aberto"
