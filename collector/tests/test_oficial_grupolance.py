"""Leitor da página de lote do Grupo Lance, com páginas inventadas montadas aqui mesmo.

``pagina()`` monta uma página com a estrutura que o leitor documenta (``body`` de lote, quadro que começa
em ``product-info``, datas em ``product-instance``, documentos, informações adicionais, descrição e os
cartões de outros lotes: "Veja também", que no código da página vem ANTES do quadro do lote, e "Outros lotes
neste leilão", que vem depois). Todo o conteúdo é fictício.
"""
from __future__ import annotations

import base64
from datetime import datetime

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import grupolance, leitor_para
from garimpo.oficial.base import PaginaIlegivel

LER = grupolance.LEITOR.ler
URL = "https://www.grupolance.com.br/sp/cidade-exemplo/imoveis/rurais/sitio-exemplo-12345"


def reservado(caminho: str) -> str:
    """O atributo ``data-url`` dos documentos que o site só entrega a quem entra com a conta."""
    return base64.b64encode(caminho.encode("ascii")).decode("ascii")


def praca(rotulo: str, data: str, valor: str, classes: str = "", defasagem: str = "") -> str:
    faixa = f'<div class="card-defasagem bg-primary">{defasagem}</div>' if defasagem else ""
    return (f'<div class="product-detail product-instance border-alt rounded p-1 {classes}">{faixa}'
            f'{rotulo}<br><strong>{data}</strong>'
            f'<div>{valor} <span class="d-inline-block fs-px-12 text-muted">(Valor inicial)</span></div></div>')


DUAS_PRACAS = (praca("Encerramento 1ª praça", "10/03/2027 às 14:00", "R$ 500.000,00", "activ")
               + praca("Encerramento 2ª Praça", "31/03/2027 às 14:00", "R$ 300.000,00",
                       defasagem="40% abaixo da 1ª praça."))
PRACAS_PASSADAS = (praca("Encerramento 1ª praça", "10/03/2027 às 14:00", "R$ 500.000,00", "done")
                   + praca("Encerramento 2ª Praça", "31/03/2027 às 14:00", "R$ 300.000,00", "done"))
DOCUMENTOS = (
    '<li><a class="d-block" href="//cdn.grupolance.com.br/batches/12345/edital-exemplo.pdf"><i class="fas fa-external-link-alt"></i> Edital</a></li>'
    '<li><a class="d-block" href="//cdn.grupolance.com.br/batches/12345/processo-exemplo.pdf"><i class="fas fa-external-link-alt"></i> Processo</a></li>'
    f'<li><a class="d-block doc-link" href="#" data-url="{reservado("/lote/baixar-documento/12345/matricula")}"><i class="fas fa-external-link-alt"></i> Matrícula</a></li>'
    f'<li><a class="d-block doc-link" href="#" data-url="{reservado("/minha-conta/dados")}"> Meus dados</a></li>'
    '<li><a class="d-block" href="#"> Abrir simulador</a></li>'
)
DESCRICAO = ("<p>Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares, na Estrada Exemplo, km 1, "
             "em Cidade Exemplo/SP. Matrícula 12.345 do Registro de Imóveis de Cidade Exemplo.</p>")


def pagina(*, selo: str = '<span class="card-status waiting badge badge-warning text-white">Em breve</span>',
           lances: int = 0, atual: str = "R$ 500.000,00", pracas: str = DUAS_PRACAS, faixa: str = "",
           documentos: str = DOCUMENTOS, descricao: str = DESCRICAO, corpo: str = "page-auction-batch page-auction-batch-12345",
           quadro: bool = True) -> str:
    cabeca = (f'<div class="product-info fs-px-12"><span class="product-card-type text-uppercase">'
              f'<a href="/leiloes/judiciais">Judicial</a></span><span class="product-card-id">12345</span>{selo}</div>'
              ) if quadro else ""
    texto = (f'<h2 class="section-title">Descrição do lote</h2><div class="text-justify">{descricao}</div>'
             if descricao else "")
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Sítio Exemplo | Grupo Lance</title>
<script>var situacao = "Finalizado";</script></head>
<body class="{corpo}">
<header><a href="/leiloes/encerrados">Leilões encerrados</a><a href="/leiloes/suspensos">Suspensos</a></header>
<section class="nearby-batches-wrapper mt-5 mb-5"><h2 class="section-title">Veja também</h2>
<div class="card-item"><div class="card mb-4"><a class="card-title" href="/sp/outra-cidade/chacara-de-outro-lote-888">Chácara de Outro Lote</a>
<div class="card-price">R$ 888.888,88</div>
<div class="card-instance-info"><span class="card-status open badge badge-success text-white">Faça seu lance</span></div>
<span class="ml-3"><i class="fas fa-gavel" title="Lances"></i> 9</span></div></div>
</section>
{cabeca}
<div class="mt-3"><span><i class="far fa-eye" title="Visualizações"></i> 321</span>
<span class="ml-3"><i class="fas fa-gavel" title="Lances"></i> {lances}</span></div>
<h1 class="display-6">Sítio Exemplo, 120.000,00m², Bairro Exemplo, Cidade Exemplo/SP</h1>
<div class="product-detail">Valor atual<span class="fs-rem-xl">{atual}</span></div>
<div class="product-detail">Incremento<span>R$ 1.000,00</span></div>
<div class="product-detail">Valor de avaliação<span>R$ 800.000,00</span></div>
{faixa}
<div class="mb-3 font-weight-bold">Início do leilão / alienação:<br> 01/03/2027 às 09:00</div>
{pracas}
<div class="border-alt rounded documents border"><h2 class="section-title mb-2">Documentos</h2>
<ul class="list-group list-group-flush">{documentos}</ul></div>
<div class="border-alt rounded additional-info"><h2 class="section-title">Informações Adicionais</h2>
<div class="product-detail">Código<span>L12345</span></div>
<div class="product-detail">Processo<span><a title="Consultar situação no TJ" href="https://esaj.tjsp.jus.br/cpopg/open.do">
<i class="fas fa-external-link-alt"></i> 1234567-89.2021.8.26.0999</a></span></div>
<div class="product-detail">Vara<span>9ª Vara Cível de Cidade Exemplo</span></div></div>
{texto}
<h2 class="section-title mt-5">Localização</h2><div class="mb-3">Estrada Exemplo, s/n°, Cidade Exemplo, SP</div>
<section class="related-batches-wrapper mt-6 mb-0"><h2 class="section-header">Outros lotes neste leilão</h2>
<div class="card-item"><div class="card mb-4"><a class="card-title" href="/sp/outra-cidade/fazenda-de-outro-lote-999">Fazenda de Outro Lote, ocupada</a>
<div class="card-price">R$ 999.999,99</div>
<div class="product-detail product-instance done">Encerramento 1ª praça<br><strong>02/02/2027 às 10:00</strong><div>R$ 999.999,99</div></div>
<span class="card-status finalized badge">Finalizado</span>
<span class="ml-3"><i class="fas fa-gavel" title="Lances"></i> 7</span>
<div class="documents"><a href="//cdn.grupolance.com.br/batches/999/edital-de-outro-lote.pdf">Edital</a></div></div></div>
</section>
<footer class="footer"><a href="/leiloes/suspensos">Leilões suspensos</a></footer>
</body></html>"""


def brt(dia: int, mes: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2027, mes, dia, hora, minuto, tzinfo=BRT)


def selo(classe: str, texto: str) -> str:
    return f'<span class="card-status {classe} badge text-white">{texto}</span>'


def test_o_leitor_atende_os_dois_enderecos_do_site():
    assert leitor_para(URL) is grupolance.LEITOR
    assert leitor_para("https://grupolance.com.br/x") is grupolance.LEITOR


def test_lote_judicial_em_breve_com_duas_pracas():
    lido = LER(pagina(), URL)
    assert lido.site == "Grupo Lance"
    assert (lido.situacao, lido.situacao_texto) == ("em_breve", "Em breve")
    assert lido.modalidade_texto == "Judicial"
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [
        (1, "1ª praça", brt(10, 3, 14), 500000.0),
        (2, "2ª Praça", brt(31, 3, 14), 300000.0),     # a faixa "40% abaixo" não entra no rótulo
    ]
    assert lido.lance_atual is None                    # sem lances, o "valor atual" é só o valor inicial
    assert lido.avaliacao == 800000.0
    assert lido.processo == "1234567-89.2021.8.26.0999"
    assert lido.descricao.startswith("Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares")
    assert lido.avisos == [] and lido.notas == []


def test_documentos_com_link_direto_e_documentos_que_pedem_login():
    lido = LER(pagina(), URL)
    assert [(d.tipo, d.titulo, d.url) for d in lido.documentos] == [
        ("edital", "Edital", "https://cdn.grupolance.com.br/batches/12345/edital-exemplo.pdf"),
        ("matricula", f"Matrícula {grupolance.NOTA_DE_LOGIN}", "https://www.grupolance.com.br/lote/baixar-documento/12345/matricula"),
        ("processo", "Processo", "https://cdn.grupolance.com.br/batches/12345/processo-exemplo.pdf"),
    ]
    # O link reservado que não é documento do lote e o link "#" ficam de fora, assim como o edital de outro lote.
    assert not [d for d in lido.documentos if "minha-conta" in d.url or "outro-lote" in d.url]


def test_cartoes_de_outros_lotes_nao_contaminam_a_leitura():
    """Antes do quadro há um cartão "Faça seu lance" com 9 lances; depois, um "Finalizado" com praça passada."""
    html = pagina()
    assert html.index("nearby-batches-wrapper") < html.index("product-info") < html.index("related-batches-wrapper")
    lido = LER(html, URL)
    assert (lido.situacao, lido.situacao_texto) == ("em_breve", "Em breve")
    assert len(lido.pracas) == 2
    assert not {888888.88, 999999.99} & {p.lance_min for p in lido.pracas}
    assert lido.lance_atual is None
    assert "Outro Lote" not in lido.descricao and "ocupada" not in lido.descricao


def test_lote_aberto_com_lances_mostra_o_lance_atual():
    lido = LER(pagina(selo=selo("open", "Faça seu lance"), lances=3, atual="R$ 512.000,00"), URL)
    assert (lido.situacao, lido.situacao_texto, lido.lance_atual, lido.avisos) == ("aberto", "Faça seu lance", 512000.0, [])


def test_lote_finalizado_e_encerrado_sem_dizer_se_houve_arrematacao():
    fechado = dict(selo=selo("finalized", "Finalizado"), pracas=PRACAS_PASSADAS)
    sem = LER(pagina(**fechado), URL)
    assert (sem.situacao, sem.situacao_texto, sem.lance_atual, sem.avisos) == ("encerrado", "Finalizado", None, [])
    com = LER(pagina(**fechado, lances=4, atual="R$ 320.000,00"), URL)
    assert (com.situacao, com.lance_atual) == ("encerrado", 320000.0)


@pytest.mark.parametrize("mudanca", [
    {"selo": selo("open", "Finalizado")},                                              # classe e texto se desmentem
    {"selo": selo("open", "Faça seu lance"), "pracas": PRACAS_PASSADAS},               # todas as praças já passaram
    {"selo": selo("open", "Faça seu lance"),
     "faixa": '<div class="text-uppercase text-center text-danger font-weight-bold">Finalizado</div>'},
])
def test_sinais_que_se_desmentem_deixam_a_situacao_vazia(mudanca):
    lido = LER(pagina(**mudanca), URL)
    assert lido.situacao is None
    assert lido.avisos == [grupolance.AVISO_SITUACAO_CONTRADITORIA]


def test_selo_de_lote_parado_e_selo_ausente():
    assert LER(pagina(selo=selo("halted", "Suspenso")), URL).situacao == "suspenso"
    # Classe "halted" com texto que diz outra coisa: vale o texto.
    assert LER(pagina(selo=selo("halted", "Cancelado")), URL).situacao == "cancelado"
    sem_selo = LER(pagina(selo=""), URL)
    assert (sem_selo.situacao, sem_selo.situacao_texto, sem_selo.avisos) == (None, "", [grupolance.AVISO_SEM_SITUACAO])


def test_data_unica_e_falta_de_datas_ou_de_descricao():
    unica = LER(pagina(pracas=praca("Encerramento do leilão", "15/03/2027 às 15:30", "R$ 250.000,00")), URL)
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in unica.pracas] == [(0, "Encerramento do leilão", brt(15, 3, 15, 30), 250000.0)]
    assert LER(pagina(pracas=""), URL).avisos == [grupolance.AVISO_SEM_DATAS]
    assert LER(pagina(descricao=""), URL).avisos == [grupolance.AVISO_SEM_DESCRICAO]
    # Em lote fechado a falta de datas não é notícia.
    assert LER(pagina(selo=selo("finalized", "Finalizado"), pracas=""), URL).avisos == []


def test_lote_da_procuradoria_guarda_so_o_que_fala_do_bem_e_avisa_do_lance_em_outro_sistema():
    descricao = (
        "<p>ATENÇÃO: LEIA ATENTAMENTE as regras abaixo.</p><p>Regra geral que fala de imóveis ocupados.</p>"
        "<p>DESCRIÇÃO: Gleba de terras com 5 alqueires em Cidade Exemplo/SP.</p>"
        "<p>ÔNUS: consta penhora nos autos de exemplo.</p>"
        "<p>O QUE É O COMPREI?</p><p>O Comprei é o sistema de venda em comprei.pgfn.gov.br.</p>"
        "<p>DÚVIDAS FREQUENTES</p><p>Posso desistir? Lotes cancelados não geram direito.</p>")
    lido = LER(pagina(selo=selo("open", "Faça seu lance"), descricao=descricao), URL)
    assert lido.descricao == ("DESCRIÇÃO: Gleba de terras com 5 alqueires em Cidade Exemplo/SP. "
                              "ÔNUS: consta penhora nos autos de exemplo.")
    assert lido.notas == [grupolance.AVISO_LANCE_EM_OUTRO_SITE]
    assert lido.avisos == []            # é informação para quem vai dar o lance, não dúvida sobre a leitura


def test_pagina_que_nao_e_de_lote_e_ilegivel():
    for html in ("", "<html><body><h1>Erro 404</h1></body></html>",
                 pagina(corpo="page-auction-index"),                # lista de leilões
                 pagina(quadro=False)):                             # lote sem o quadro: o site mudou
        with pytest.raises(PaginaIlegivel):
            LER(html, URL)
