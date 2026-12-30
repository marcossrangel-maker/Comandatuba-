"""Leitor da página de lote do Portal Zuk, com páginas inventadas montadas aqui mesmo.

``pagina()`` monta uma página com a estrutura que o leitor documenta: o miolo ``property-main-content`` com
o quadro do leilão (``card-action`` e ``box-action``), as seções ``property-info`` e os documentos; depois
dele, "Veja também" (``property-more``), o histórico de alterações e os modais. Todo o conteúdo é fictício,
inclusive os números das "notas gerais" (tema e provimento que não existem).
"""
from __future__ import annotations

from datetime import datetime

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import leitor_para, portalzuk
from garimpo.oficial.base import PaginaIlegivel

LER = portalzuk.LEITOR.ler
URL = "https://www.portalzuk.com.br/imovel/sp/cidade-exemplo/bairro-exemplo/estrada-exemplo/12345-678901"
COMITENTE = "https://www.portalzuk.com.br/leilao-de-imoveis/v/vara-civel-de-cidade-exemplo-judicial"


def linha(rotulo: str, data: str, valor: str) -> str:
    return (f'<li class="card-action-item"><div class="card-action-item-content">'
            f'<span class="card-action-item-text ">{rotulo}</span><span class="card-action-item-date">{data}</span></div>'
            f'<span class="card-action-item-value">{valor}</span></li>')


def lista(*linhas: str, tipo: str = "Lance mínimo:") -> str:
    return (f'<ul class="card-action-items"><li class="card-action-item">'
            f'<div class="card-action-item-type-bid">{tipo}</div></li>{"".join(linhas)}</ul>')


DUAS_DATAS = lista(
    linha("1º Leilão", "10/03/27 às 14h00", "R$ 500.000,00"),
    linha("2º Leilão", "31/03/27 às 14h00",
          '<span class="card-action-item-value"><span class="card-property-price-percent">40</span>R$ 300.000,00</span>'))
UMA_DATA = lista(linha("Data", "15/03/27 às 15h30", "R$ 250.000,00"), tipo="Lance inicial:")
BOTAO = ('<div class="card-action-btn-group"><a class="btn btn-2xl btn-full" id="btn_participar" '
         'href="https://www.portalzuk.com.br/participar/12345">Participar do leilão</a></div>')
ENCERRADO = ('<div class="card-action-btn-group"></div><div class="card-action-closed">'
             '<span class="card-action-closed-label">Este leilão já foi encerrado.</span></div>')
VENDIDO = ENCERRADO + '<span class="card-action-closed-label">Este lote já foi vendido.</span>'
ACEITA_PROPOSTAS = ('<div class="card-action-btn-group"></div><div class="card-action-closed-bids">'
                    '<span class="card-action-closed-bids-label">Este leilão já foi <strong>encerrado</strong>, '
                    'mas ainda aceita propostas</span><button class="btn btn-2xl btn-full" id="btn_proposta">Enviar proposta</button></div>')
DOCUMENTOS = (
    '<a class="property-documents-item " href="https://documentacaoleilao.portalzuk.com.br/2027/03/edital-exemplo.pdf" data-id="1">'
    '<span class="property-documents-item-icon"></span><span class="property-documents-item-label">Edital de venda</span></a>'
    '<a class="property-documents-item " href="" data-id="2" data-toggle="modal" data-target="#modalLogin">'
    '<span class="property-documents-item-icon"></span><span class="property-documents-item-label">Matricula do Imóvel</span></a>'
    '<a class="property-documents-item " href="" data-id="3" data-toggle="modal" data-target="#modalLogin">'
    '<span class="property-documents-item-icon"></span><span class="property-documents-item-label">Laudo de Avaliação</span></a>'
)
OBSERVACOES = (
    "1) Imóvel ocupado. Desocupação por conta do arrematante.<br><br>"
    "2) Débitos de imposto até a arrematação ficam sub-rogados no preço.<br><br>"
    "NOTAS:<br><br>1) TEMA 0.000/2099 STJ<br><br>Texto geral, igual em todos os lotes judiciais do site, "
    "que fala de imóveis vendidos e de leilões cancelados.<br><br>"
    '2) PROVIMENTO CNJ Nº 000/2099:<br><br>Outro texto geral.<br><a class="btn-oculta-mostra" data-id="obs">Ver mais</a>')


def quadro(*, titulo: str = "Encerra em 31/03/27 às 14h00",
           dica: str = "O 2º leilão encerra em 31/03/27 às 14h00. Caso não haja lances, o lote é encerrado.",
           datas: str = DUAS_DATAS, acao: str = BOTAO, maior: str = "0,00", comitente: str = COMITENTE) -> str:
    return f"""<div class="card-action">
<div class="link_relacao_leilao"><a href="https://www.portalzuk.com.br/leilao/9999">Ver todos os lotes do leilão</a></div>
<div class="card-action-header"><div class="card-action-header-title">{titulo}</div>
<div class="tooltip"><span class="tooltip-hover"></span><div class="tooltip-wrapper"><div class="tooltip-content">
<span class="tooltip-title">Data de encerramento</span><span class="tooltip-text">{dica}</span></div></div></div></div>
<div class="card-action-countdown" id="countdown"><span class="card-action-countdown-item-value" id="dias">12</span></div>
{datas}
{acao}
<a class="card-action-edital" href="javascript:_gt('section-documents')"><span class="card-action-edital-label">Consulte o edital e os documentos do leilão</span></a>
</div>
<div class="box-action"><figure class="box-action-bank"><a href="{comitente}"><img src="https://imagens.portalzuk.com.br/comitente/exemplo.png"></a></figure>
<div class="box-action-wrapper"><div class="box-action-bid"><span class="box-action-bid-value">R$ <span id="maior-lance-vlr">{maior}</span></span>
<span class="box-action-bid-label">Maior lance até agora</span></div>
<div class="box-action-bid"><span class="box-action-bid-value">+R$ 5.000,00</span><span class="box-action-bid-label">Incremento mínimo</span></div></div></div>"""


def quadro_de_proposta(*, minimo: str = "640000", minimo_do_campo: str = "640000",
                       avaliacao: str = "* Valor de avaliação: <b>R$800.000,00</b>") -> str:
    oculto = f'<input type="hidden" name="vlr_min_prop" id="vlr_min_prop" value="{minimo}">' if minimo else ""
    campo = f' data-min="{minimo_do_campo}"' if minimo_do_campo else ""
    return f"""<div class="card-action"><div class="card-action-header"><div class="card-action-header-title">Envio de Proposta</div></div>
<div class="card-action-btn-group"><form class="form" id="formulario_proposta_venda">
<input type="hidden" name="_token" value="tokenDeExemplo">{oculto}
<div class="form-field"><label><span class="form-label">Valor da proposta</span>
<input type="text" class="form-input" id="proposta" name="proposta" value="" data-mask="money"{campo}></label></div>
<div class="form-label">{avaliacao}</div>
<div class="form-field"><label><span class="form-label">Nome *</span><input type="text" class="form-input" id="nome" value=""></label></div>
<textarea class="form-input" id="mensagem">Tenho interesse neste imóvel e gostaria de enviar uma proposta de R$ 1,00.</textarea>
<button type="submit" class="btn btn-2xl btn-full" id="enviar_proposta_venda">Enviar</button></form></div></div>
<div class="box-action"><figure class="box-action-bank"><a href="https://www.portalzuk.com.br/leilao-de-imoveis/v/banco-exemplo">
<img src="https://imagens.portalzuk.com.br/comitente/exemplo.png"></a></figure></div>"""


def pagina(*, quadro_html: str = "", titulo: str = "Sítio em leilão", descricao: bool = True, documentos: str = DOCUMENTOS,
           observacoes: str = OBSERVACOES, miolo: bool = True) -> str:
    quadro_html = quadro_html or quadro()
    texto = ("""<div class="property-info "><h3 class="property-info-title">Descrição do imóvel</h3><div class="property-info-text">
<p class="property-hide-show">Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares, na Estrada Exemplo, km 1.<span id="descricao-detalhes"></span></p>
<ul class="property-description-items"><div class="glossary"><h4 class="title_matricula_imovel" id="title_matricula">Matrícula do imóvel:</h4>
<p class="text_subtitle" id="itens_matricula">12.345 do 1º Cartório - Cidade Exemplo/SP</p></div>
<div class="glossary"><h4 class="title_processo_imovel" id="title_processo">Processo:</h4>
<p class="text_subtitle" id="itens_processo">1234567-89.2021.8.26.0999</p>
<a class="glossary-link" href="https://esaj.tjsp.jus.br/cpopg/open.do"><span class="glossary-link-label">Consultar processo</span></a></div></ul></div></div>"""
             if descricao else "")
    notas = (f'<div class="property-info property-info-comments"><h3 class="property-info-title">Observações</h3>'
             f'<div class="property-info-text div-text-observacoes"><p class="property-hide-show">{observacoes}</p></div></div>'
             if observacoes else "")
    lote = f"""<section class="property-main-content" id="imovel">
<div class="container"><div class="wrapper"><div class="content">
<div class="breadcrumb"><a class="breadcrumb-item" href="https://www.portalzuk.com.br/leilao-de-imoveis/u/todos-imoveis/sp">SP</a></div>
<h1 class="title">{titulo}</h1><p class="property-address">Estrada Exemplo, s/n - Bairro Exemplo - Cidade Exemplo / SP</p>
<div class="other-content sticky">{quadro_html}</div>
<div class="property-featured-items"><div class="property-featured-item"><div class="property-featured-item-content">
<span class="property-featured-item-label">Área do terreno</span>
<span class="property-featured-item-value">12,00ha</span></div></div></div>
<div class="property-status property-status-occupied"><span class="property-status-title">Imóvel ocupado</span>
<p class="property-status-text">A desocupação é por conta do comprador.</p></div>
{texto}
{notas}
<div class="property-info"><h3 class="property-info-title">Formas de pagamento</h3>
<ul class="property-payments-items"><li class="property-payments-item"><p class="property-payments-item-text">À vista, com sinal de R$ 9.999,99.</p></li></ul></div>
<div id="section-documents"><div class="property-info"><h3 class="property-info-title">Documentos</h3>
<div class="property-documents-items">{documentos}</div></div></div>
</div></div></div></section>""" if miolo else ""
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Sítio em leilão | Portal Zuk</title></head>
<body>
<header><a href="https://www.portalzuk.com.br/leiloes-encerrados">Leilões encerrados</a></header>
{lote}
<section class="property-more"><h2>Veja também</h2>
<div class="card-property"><div class="card-action"><ul class="card-action-items">{linha("1º Leilão", "02/02/27 às 10h00", "R$ 999.999,99")}</ul>
<span class="card-action-closed-label">Este lote já foi vendido.</span></div>
<a class="property-documents-item" href="https://documentacaoleilao.portalzuk.com.br/2027/02/edital-de-outro-lote.pdf">
<span class="property-documents-item-label">Edital de venda</span></a></div></section>
<div class="atualizacao" id="historico"><h3 class="property-info-title">Descrição do imóvel</h3>
<p class="property-hide-show">Versão antiga do texto: Fazenda de Outro Lote, desocupada, com 99 hectares.</p></div>
<div id="modalLogin"><form><input type="text" name="vlr_min_prop" value="111111"></form></div>
<footer><a href="https://www.portalzuk.com.br/leilao-de-imoveis/v/banco-de-rodape-extrajudicial">Banco de rodapé</a></footer>
</body></html>"""


def brt(dia: int, mes: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2027, mes, dia, hora, minuto, tzinfo=BRT)


def pracas_de(lido) -> list[tuple]:
    return [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas]


def test_o_leitor_atende_o_endereco_do_site():
    assert leitor_para(URL) is portalzuk.LEITOR


# ----- leilão ---------------------------------------------------------------------------------

def test_leilao_judicial_aberto_com_duas_datas():
    lido = LER(pagina(), URL)
    assert lido.site == "Portal Zuk"
    assert (lido.situacao, lido.situacao_texto) == ("aberto", "")      # o botão "Participar do leilão" é o sinal
    assert lido.modalidade_texto == "Leilão judicial"                   # pelo endereço do comitente
    assert pracas_de(lido) == [(1, "1º Leilão", brt(10, 3, 14), 500000.0), (2, "2º Leilão", brt(31, 3, 14), 300000.0)]
    assert lido.lance_atual is None                                     # "R$ 0,00" não é lance
    assert lido.processo == "1234567-89.2021.8.26.0999"
    assert lido.avaliacao is None
    assert lido.avisos == []


def test_descricao_junta_o_que_e_do_lote_e_deixa_as_notas_gerais_de_fora():
    lido = LER(pagina(), URL)
    assert lido.descricao == (
        "Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares, na Estrada Exemplo, km 1. "
        "Matrícula do imóvel: 12.345 do 1º Cartório - Cidade Exemplo/SP. "
        "Processo: 1234567-89.2021.8.26.0999. "
        "Área do terreno: 12,00ha. "
        "Imóvel ocupado. "
        "Observações: 1) Imóvel ocupado. Desocupação por conta do arrematante. "
        "2) Débitos de imposto até a arrematação ficam sub-rogados no preço.")
    for alheio in ("TEMA", "PROVIMENTO", "Ver mais", "Versão antiga", "Outro Lote", "pagamento"):
        assert alheio not in lido.descricao


def test_documentos_com_endereco_e_documentos_que_pedem_cadastro():
    lido = LER(pagina(), URL)
    assert [(d.tipo, d.titulo, d.url) for d in lido.documentos] == [
        ("edital", "Edital de venda", "https://documentacaoleilao.portalzuk.com.br/2027/03/edital-exemplo.pdf")]
    assert lido.notas == ["Só abrem com cadastro no site: Matricula do Imóvel, Laudo de Avaliação."]


def test_sem_edital_a_pagina_ganha_a_nota():
    lido = LER(pagina(documentos=""), URL)
    assert lido.documentos == []
    assert lido.notas == ["A página não traz o edital do leilão."]
    assert lido.avisos == []


def test_o_que_vem_depois_do_miolo_nao_contamina_a_leitura():
    """"Veja também" traz um lote vendido com as mesmas classes; o histórico traz um texto antigo; o modal, um valor."""
    lido = LER(pagina(), URL)
    assert lido.situacao == "aberto"
    assert 999999.99 not in [p.lance_min for p in lido.pracas]
    assert all("outro-lote" not in d.url for d in lido.documentos)
    assert "Versão antiga" not in lido.descricao


def test_maior_lance_ate_agora():
    assert LER(pagina(quadro_html=quadro(maior="512.000,00")), URL).lance_atual == 512000.0


def test_data_unica_e_comitente_extrajudicial_ou_ausente():
    extrajudicial = "https://www.portalzuk.com.br/leilao-de-imoveis/v/banco-exemplo-extrajudicial"
    lido = LER(pagina(quadro_html=quadro(datas=UMA_DATA, comitente=extrajudicial)), URL)
    assert pracas_de(lido) == [(0, "Leilão", brt(15, 3, 15, 30), 250000.0)]     # "Data" é só o cabeçalho da linha
    assert lido.modalidade_texto == "Leilão extrajudicial"
    sem_comitente = LER(pagina(quadro_html=quadro(comitente="https://www.portalzuk.com.br/leilao-de-imoveis/v/banco-exemplo")), URL)
    assert sem_comitente.modalidade_texto == "Leilão"


def test_leilao_encerrado_e_lote_vendido():
    encerrado = LER(pagina(quadro_html=quadro(acao=ENCERRADO)), URL)
    assert (encerrado.situacao, encerrado.situacao_texto, encerrado.avisos) == ("encerrado", "Este leilão já foi encerrado.", [])
    vendido = LER(pagina(quadro_html=quadro(acao=VENDIDO)), URL)
    assert (vendido.situacao, vendido.situacao_texto, vendido.avisos) == ("arrematado", "Este lote já foi vendido.", [])


def test_lote_vendido_sem_a_lista_de_datas_usa_o_encerramento_e_a_dica():
    lido = LER(pagina(quadro_html=quadro(datas="", acao=VENDIDO, dica="Em 2º leilão pelo valor de R$ 300.000,00")), URL)
    assert lido.situacao == "arrematado"
    assert pracas_de(lido) == [(2, "2º Leilão", brt(31, 3, 14), 300000.0)]
    assert lido.avisos == []


def test_leilao_encerrado_que_ainda_aceita_propostas_continua_a_venda():
    lido = LER(pagina(quadro_html=quadro(datas=UMA_DATA, acao=ACEITA_PROPOSTAS, dica="Lance inicial de R$ 250.000,00")), URL)
    assert (lido.situacao, lido.situacao_texto) == ("aberto", "Este leilão já foi encerrado, mas ainda aceita propostas")
    assert pracas_de(lido) == [(1, "Leilão", brt(15, 3, 15, 30), 250000.0), (0, "Propostas", None, 250000.0)]
    assert len(lido.avisos) == 1 and lido.avisos[0].startswith("O leilão terminou e o lote segue recebendo propostas.")


@pytest.mark.parametrize("acao, aviso", [
    (ENCERRADO.replace("Este leilão já foi encerrado.", "Consulte o leiloeiro."), "A página não deixa clara a situação do lote."),
    (VENDIDO + '<span class="card-action-closed-label">Leilão suspenso.</span>', "A página não deixa clara a situação do lote."),
    ('<div class="card-action-btn-group"></div>', "A página não deixa clara a situação do lote."),     # sem botão nem rótulo
])
def test_quadro_sem_sinal_claro_fica_sem_situacao(acao, aviso):
    lido = LER(pagina(quadro_html=quadro(acao=acao)), URL)
    assert lido.situacao is None
    assert lido.avisos == [aviso]


def test_quadro_aberto_sem_datas_avisa():
    lido = LER(pagina(quadro_html=quadro(datas="", titulo="Leilão", dica="")), URL)
    assert (lido.situacao, lido.pracas) == ("aberto", [])
    assert lido.avisos == ["A página não traz a data nem o valor do leilão."]
    assert lido.modalidade_texto == "Leilão judicial"


# ----- venda por proposta ---------------------------------------------------------------------

def test_venda_por_proposta():
    lido = LER(pagina(quadro_html=quadro_de_proposta(), titulo="Sítio à venda", documentos=""), URL)
    assert (lido.situacao, lido.situacao_texto, lido.modalidade_texto) == ("aberto", "Envio de Proposta", "Envio de Proposta")
    assert pracas_de(lido) == [(0, "Envio de Proposta", None, 640000.0)]
    assert lido.avaliacao == 800000.0
    assert lido.avisos == []
    assert lido.notas == []                  # venda por proposta não tem edital de leilão: a falta dele não é notícia
    assert lido.lance_atual is None


def test_proposta_sem_valor_minimo_ou_com_valores_que_discordam():
    sem = LER(pagina(quadro_html=quadro_de_proposta(minimo="", minimo_do_campo="")), URL)
    assert (sem.pracas, sem.avisos) == ([], ["A página não informa o valor mínimo da proposta."])
    discordam = LER(pagina(quadro_html=quadro_de_proposta(minimo="640000", minimo_do_campo="600000")), URL)
    assert (discordam.pracas, discordam.avisos) == ([], ["O formulário de proposta traz valores mínimos diferentes: nenhum foi usado."])
    # Um só dos dois campos basta; o valor de exemplo do modal, fora do miolo, nunca entra.
    so_um = LER(pagina(quadro_html=quadro_de_proposta(minimo="", minimo_do_campo="640000")), URL)
    assert pracas_de(so_um) == [(0, "Envio de Proposta", None, 640000.0)]


# ----- páginas que não são de lote -------------------------------------------------------------

def test_pagina_sem_o_miolo_do_lote_e_ilegivel():
    for html in ("", "<html><body><h1>Página não encontrada</h1></body></html>", pagina(miolo=False)):
        with pytest.raises(PaginaIlegivel):
            LER(html, URL)


def test_miolo_sem_quadro_nem_descricao_e_ilegivel_mas_so_sem_quadro_ainda_se_le():
    vazio = pagina(descricao=False).replace('<div class="card-action">', '<div class="outro-quadro">', 1)
    with pytest.raises(PaginaIlegivel):
        LER(vazio, URL)
    # Com a descrição, a página ainda serve (texto e documentos), mas o leitor avisa que não leu o leilão.
    sem_quadro = LER(pagina().replace('<div class="card-action">', '<div class="outro-quadro">', 1), URL)
    assert (sem_quadro.situacao, sem_quadro.pracas) == (None, [])
    assert sem_quadro.avisos == ["A página não traz o quadro do leilão: data, valor e situação não foram lidos."]
    assert sem_quadro.descricao.startswith("Imóvel rural denominado Sítio Exemplo")
    assert [d.tipo for d in sem_quadro.documentos] == ["edital"]


def test_sem_descricao_avisa():
    lido = LER(pagina(descricao=False, observacoes=""), URL)
    assert "A página não traz a descrição do imóvel." not in lido.avisos      # metragem e ocupação ainda descrevem o lote
    assert lido.descricao == "Área do terreno: 12,00ha. Imóvel ocupado."
    assert lido.processo is None
