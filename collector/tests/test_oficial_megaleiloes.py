"""Leitor da página de lote da Mega Leilões, com páginas inventadas montadas aqui mesmo.

``pagina()`` monta uma página com a estrutura que o leitor documenta (classes do ``body``, quadro
``summary-info``, aba ``tab-description``, bloco ``downloads`` e os cartões de outros lotes em
``related-batches``). Todo o conteúdo é fictício.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import leitor_para, megaleiloes
from garimpo.oficial.base import PaginaIlegivel

LER = megaleiloes.LEITOR.ler
URL = "https://www.megaleiloes.com.br/imoveis/imoveis-rurais/sp/cidade-exemplo/sitio-exemplo-j000001"

DUAS_PRACAS = (
    '<div class="instance first active"><span class="card-first-instance-date"><b>1ª Praça:</b> 10/03/2027 às 14:00</span>'
    '<span>Lance mínimo</span><span class="card-instance-value">R$ 500.000,00</span></div>'
    '<div class="instance active"><span class="card-second-instance-date"><b>2ª Praça:</b> 31/03/2027 às 14:00</span>'
    '<span>Lance mínimo</span><span class="card-instance-value">R$ 300.000,00</span></div>'
)
PRACAS_PASSADAS = DUAS_PRACAS.replace("instance first active", "instance first passed").replace("instance active", "instance passed")
DESCRICAO = (
    "<p>Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares, na Estrada Exemplo, km 1.</p>"
    "<p>Matrícula 12.345 do Registro de Imóveis de Cidade Exemplo.</p>"
    "<p>CONDIÇÕES GERAIS: o arrematante paga a comissão do leiloeiro. Lotes suspensos não são devolvidos.</p>"
)
DOCUMENTOS = (
    '<a class="btn-enable" href="https://www.megaleiloes.com.br/habilitar/J000001">Habilite-se para o leilão</a>'
    '<a class="btn-download" href="https://cdn1.megaleiloes.com.br/batches/000001/edital-exemplo.pdf"><span>Edital</span></a>'
    '<a class="btn-download" href="/batches/000001/laudo-exemplo.pdf"><span>Laudo de Avaliação</span></a>'
    '<a class="btn-download" href="https://cdn1.megaleiloes.com.br/batches/000001/matricula-exemplo.pdf"><span>Matricula</span></a>'
    '<a class="btn-download" href="https://www.megaleiloes.com.br/condicoes-gerais.pdf"><span>Condições Gerais de Venda</span></a>'
)


def pagina(*, estado: str = "open", rotulo: str = "Aberto para lances", ultimo: str = "Faça sua oferta!",
           datas: str = DUAS_PRACAS, descricao: str = DESCRICAO, documentos: str = DOCUMENTOS,
           modalidade: str = "Judicial", classes: str = "page-detail page-batch-J000001",
           quadro: bool = True) -> str:
    situacao = f'<div class="instance-text">{rotulo}</div>' if rotulo else ""
    resumo = (f'<div class="col-xs-12 col-sm-4 col-md-3 summary-info"><div class="row-1">'
              f'<div class="last-bid"><div class="header">Último Lance</div><div class="value">{ultimo}</div></div>'
              f'<a class="auditorium-btn" title="Faça seu lance" href="https://www.megaleiloes.com.br/auditorio/J000001"></a>'
              f'<div class="increment"><div class="header">Incremento</div><div class="value">R$ 1.000,00</div></div></div>'
              f'<div class="row-2">{situacao}{datas}</div>'
              f'<div class="timer"><p><strong>Tempo restante</strong></p></div></div>') if quadro else ""
    aba = f'<div id="tab-description" class="tab-pane"><div class="content">{descricao}</div></div>' if descricao else ""
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Sítio Exemplo | Mega Leilões</title>
<style>.finalized{{color:#900}}</style><script>var aviso = "Finalizado";</script></head>
<body class="{classes} {estado}">
<div class="top-alert">Atenção: leilões suspensos ou cancelados são avisados por e-mail.</div>
<div class="batch-header">
  <div class="batch-type">{modalidade}</div>
  <div class="process-number">Processo: 1234567-89.2021.8.26.0999</div>
  <div class="rating-value">Avaliação: R$ 800.000,00</div>
</div>
{resumo}
<div class="tabs">
  {aba}
  <div id="tab-rules" class="tab-pane"><div class="content"><p>Regras: imóvel ocupado é de desocupação do arrematante.</p></div></div>
  <div id="tab-payment" class="tab-pane"><div class="content"><p>Pagamento à vista. Lance mínimo de R$ 1,00 não vale.</p></div></div>
</div>
<div class="downloads">{documentos}</div>
<div class="related-batches"><div class="section-header">Veja outros lotes neste leilão</div>
  <div class="card"><div class="instance-text">Finalizado</div>
    <div class="instance passed"><b>1ª Praça:</b> 02/02/2027 às 10:00<span class="card-instance-value">R$ 999.999,99</span></div>
    <div class="last-bid"><div class="value">Não arrematado</div></div>
    <a class="btn-download" href="https://cdn1.megaleiloes.com.br/batches/000002/edital-de-outro-lote.pdf"><span>Edital</span></a>
  </div>
</div>
</body></html>"""


def brt(dia: int, mes: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2027, mes, dia, hora, minuto, tzinfo=BRT)


def test_o_leitor_atende_os_dois_enderecos_do_site():
    assert leitor_para(URL) is megaleiloes.LEITOR
    assert leitor_para("https://megaleiloes.com.br/x") is megaleiloes.LEITOR


def test_lote_judicial_aberto_com_duas_pracas():
    lido = LER(pagina(), URL)
    assert lido.site == "Mega Leilões"
    assert (lido.situacao, lido.situacao_texto) == ("aberto", "Aberto para lances")
    assert lido.modalidade_texto == "Judicial"
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [
        (1, "1ª Praça", brt(10, 3, 14), 500000.0),
        (2, "2ª Praça", brt(31, 3, 14), 300000.0),
    ]
    assert lido.lance_atual is None            # "Faça sua oferta!" não é lance, e o incremento também não
    assert lido.avaliacao == 800000.0
    assert lido.processo == "1234567-89.2021.8.26.0999"
    assert lido.avisos == [] and lido.notas == []


def test_descricao_e_so_a_do_lote_ate_as_condicoes_gerais():
    lido = LER(pagina(), URL)
    assert lido.descricao == ("Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares, na Estrada Exemplo, km 1. "
                              "Matrícula 12.345 do Registro de Imóveis de Cidade Exemplo.")
    for alheio in ("suspensos", "ocupado", "Pagamento", "Não arrematado", "Finalizado"):
        assert alheio not in lido.descricao


def test_documentos_sao_os_botoes_do_bloco_de_downloads():
    lido = LER(pagina(), URL)
    # Edital, matrícula e laudo, nessa ordem, qualquer que seja a ordem na página.
    assert [(d.tipo, d.url) for d in lido.documentos] == [
        ("edital", "https://cdn1.megaleiloes.com.br/batches/000001/edital-exemplo.pdf"),
        ("matricula", "https://cdn1.megaleiloes.com.br/batches/000001/matricula-exemplo.pdf"),
        ("laudo", "https://www.megaleiloes.com.br/batches/000001/laudo-exemplo.pdf"),   # endereço relativo vira absoluto
    ]
    assert [d.titulo for d in lido.documentos] == ["Edital", "Matricula", "Laudo de Avaliação"]
    # O botão de habilitação, as condições gerais do site e o edital do cartão de outro lote não são documentos do lote.
    assert "edital-de-outro-lote" not in " ".join(d.url for d in lido.documentos)


def test_cartoes_de_outros_lotes_nao_contaminam_a_leitura():
    """O cartão de outro lote traz "Finalizado", "Não arrematado" e uma praça passada com as mesmas classes."""
    lido = LER(pagina(), URL)
    assert lido.situacao == "aberto"
    assert 999999.99 not in [p.lance_min for p in lido.pracas]
    assert len(lido.pracas) == 2


def test_lote_em_breve():
    lido = LER(pagina(estado="waiting", rotulo="Em breve"), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == ("em_breve", "Em breve", [])


def test_finalizado_sem_lance_e_com_lance():
    passadas = PRACAS_PASSADAS
    sem = LER(pagina(estado="finalized", rotulo="Finalizado", ultimo="Não arrematado", datas=passadas), URL)
    assert (sem.situacao, sem.situacao_texto, sem.lance_atual, sem.avisos) == ("sem_lance", "Não arrematado", None, [])
    com = LER(pagina(estado="finalized", rotulo="Finalizado", ultimo="R$ 512.000,00", datas=passadas), URL)
    # A página do lote mostra o valor do último lance, mas não escreve "Arrematado": o leitor não adivinha.
    assert (com.situacao, com.situacao_texto, com.lance_atual, com.avisos) == ("encerrado", "Finalizado", 512000.0, [])


@pytest.mark.parametrize("mudanca", [
    {"estado": "finalized"},                                                        # o body diz que acabou
    {"datas": PRACAS_PASSADAS},                                                     # todas as datas passaram
])
def test_aberto_com_sinal_de_fechado_fica_sem_situacao(mudanca):
    lido = LER(pagina(**mudanca), URL)
    assert lido.situacao is None
    assert lido.avisos == [megaleiloes.AVISO_SITUACAO_CONTRADITORIA]


def test_rotulo_de_situacao_desconhecido_fica_sem_situacao():
    lido = LER(pagina(rotulo="Consulte o leiloeiro"), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == (None, "Consulte o leiloeiro", [megaleiloes.AVISO_SEM_SITUACAO])


def test_rotulo_de_suspenso_e_lido_pelo_mapa_comum():
    lido = LER(pagina(rotulo="Suspenso"), URL)
    assert lido.situacao == "suspenso"


def test_lote_de_data_unica_ignora_a_abertura_dos_lances():
    datas = ('<div class="instance"><b>Início:</b> 01/03/2027 às 09:00</div>'
             '<div class="instance"><b>Data:</b> 15/03/2027 às 15:30<span class="card-instance-value">R$ 250.000,00</span></div>')
    lido = LER(pagina(datas=datas), URL)
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [(0, "", brt(15, 3, 15, 30), 250000.0)]


def test_lote_aberto_sem_datas_ou_sem_descricao_avisa():
    assert LER(pagina(datas=""), URL).avisos == [megaleiloes.AVISO_SEM_DATAS]
    assert LER(pagina(descricao=""), URL).avisos == [megaleiloes.AVISO_SEM_DESCRICAO]
    # Em lote fechado a falta de datas não é notícia.
    assert LER(pagina(estado="finalized", rotulo="Finalizado", ultimo="Não arrematado", datas=""), URL).avisos == []


# ----- venda direta ---------------------------------------------------------------------------

def venda_direta(linhas: str, estado: str = "open") -> str:
    """Venda direta: sem rótulo de situação e sem datas; a descrição fica fora das abas."""
    html = pagina(estado=estado, rotulo="", datas="", descricao="", modalidade="Venda")
    preco = '<div class="price"><div class="header">Condição</div><div class="value">Imóvel à Venda</div></div>'
    corpo = f'<div class="section-header">Descrição</div><div class="text">{linhas}</div>'
    return html.replace('<div class="tabs">', preco + corpo + '<div class="tabs">')


def test_venda_direta_le_o_valor_da_linha_da_descricao():
    lido = LER(venda_direta("<p>Chácara Exemplo com 2 ha.</p><p>VALOR DE VENDA: R$ 350.000,00</p><p>AVALIAÇÃO: R$ 400.000,00</p>"), URL)
    assert lido.modalidade_texto == "Venda Direta"
    assert (lido.situacao, lido.situacao_texto) == ("aberto", "Imóvel à Venda")
    assert [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas] == [(0, "Valor de venda", None, 350000.0)]
    assert lido.avisos == []
    assert lido.descricao.startswith("Chácara Exemplo com 2 ha.")


def test_venda_direta_com_dois_valores_nao_escolhe_um():
    lido = LER(venda_direta("<p>Dois lotes.</p><p>VALOR DE VENDA: R$ 350.000,00</p><p>VALOR DE VENDA: R$ 90.000,00</p>"), URL)
    assert lido.pracas == []
    assert lido.avisos == [megaleiloes.AVISO_SEM_VALOR_DE_VENDA]


def test_venda_direta_finalizada():
    lido = LER(venda_direta("<p>Chácara Exemplo com 2 ha.</p>", estado="finalized"), URL)
    assert (lido.situacao, lido.pracas, lido.avisos) == ("encerrado", [], [])


# ----- páginas que não são de lote ----------------------------------------------------------

def test_pagina_que_nao_e_de_lote_e_ilegivel():
    for html in ("", "<html><body><h1>Erro 500</h1></body></html>",
                 pagina(classes="page-list"),                         # lista de lotes
                 pagina(classes="page-detail"),                       # detalhe de outra coisa
                 pagina(quadro=False)):                               # lote sem o quadro: o site mudou
        with pytest.raises(PaginaIlegivel):
            LER(html, URL)
