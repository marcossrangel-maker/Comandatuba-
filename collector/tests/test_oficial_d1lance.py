"""Leitor da página de lote da D1 Lance, com páginas inventadas montadas aqui mesmo.

``pagina()`` monta uma página com a estrutura que o leitor documenta: o cartão do lote (``div.card`` com o
bloco ``contador_horas_lote`` e seus atributos), repetido na coluna e na lateral; cartões de OUTROS lotes
com os mesmos atributos; e as seções recolhíveis "Descrição", "Informações" e "Documentos". Todo o conteúdo
é fictício.
"""
from __future__ import annotations

import html as _html
import json
from datetime import datetime
from typing import Optional

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import d1lance, leitor_para
from garimpo.oficial.base import PaginaIlegivel

LER = d1lance.LEITOR.ler
LOTE = "136"
URL = f"https://d1lance.com.br/lote/sitio-exemplo-cidade-exemplosp/{LOTE}"

DUAS_PRACAS = [
    {"nome": "primeira", "valor": "500000.00", "inicio": "2027-03-07 14:00:00.000000", "termino": "2027-03-10 14:00:00.000000"},
    {"nome": "segunda", "valor": "300000.00", "inicio": "2027-03-10 14:01:00.000000", "termino": "2027-03-31 14:00:00.000000"},
]
PRACA_UNICA = [{"nome": "primeira", "valor": "250000.00", "inicio": "2027-03-01 09:00:00.000000", "termino": "2027-03-15 15:30:00.000000"}]
DESCRICAO = """<h3><span>O que está à venda</span></h3>
<ul><li>Sítio Exemplo, com área de 12,00 hectares, em Cidade Exemplo/SP.</li><li>Casa sede e pomar.</li></ul>
<div><h3>Pontos de atenção</h3><ul><li>Imóvel ocupado.</li></ul><p>Avaliação: R$ 800.000,00</p></div>
<div><h3>Descrição da matrícula</h3><div>Matrícula 12.345 do Registro de Imóveis de Cidade Exemplo.</div></div>
<p><span>5% de comissão do leiloeiro.</span></p>
<h3><span>Avisos importantes</span></h3>
<ul><li>Lotes suspensos ou cancelados não geram direito a indenização.</li><li>Imóveis desocupados podem estar ocupados.</li></ul>"""


def linha_de_praca(nome: str, valor: str, inicio: str, termino: str) -> str:
    return (f'<div><div class="flex items-center justify-between"><strong class="text-xs font-semibold 2xl:text-sm">{nome}</strong>'
            f'<div class="flex items-center gap-2"><div class="percent flex items-center gap-0.5"></div>'
            f'<span class="price text-lg font-semibold leading-4">{valor}</span></div></div>'
            f'<div class="mt-2 flex items-center justify-between"><div><span class="pt-0.5 text-xs">{inicio}</span></div>'
            f'<div><span class="pt-0.5 text-xs">{termino}</span></div></div></div><hr>')


DOIS_LEILOES = (linha_de_praca("1º Leilão", "R$ 500.000,00", "07/03/2027 14h00", "10/03/2027 14h00")
                + linha_de_praca("2º Leilão", "R$ 300.000,00", "10/03/2027 14h01", "31/03/2027 14h00"))
LEILAO_UNICO = linha_de_praca("Leilão Único", "R$ 250.000,00", "01/03/2027 09h00", "15/03/2027 15h30")
VENDA_DIRETA = ('<div class="vd-caixa"><span>Valor sugerido</span><strong class="font-semibold">R$ 250.000,00</strong>'
                "<span>Propostas até</span><span>15/03/2027 15h30</span></div>")


def cartao(*, lote: str = LOTE, estado: str = "AGUARDANDO_INICIO", classe: str = "aguardando",
           cronometro: str = "Tempo para início:", pracas: Optional[list] = None, linhas: str = DOIS_LEILOES,
           tipo: str = "JUDICIAL", rotulo_do_valor: str = "Lance inicial:", valor: str = "R$ 500.000,00",
           lances: int = 0, resultado: str = "", dados_brutos: Optional[str] = None) -> str:
    dados = dados_brutos if dados_brutos is not None else json.dumps(DUAS_PRACAS if pracas is None else pracas)
    return f"""<div class="card {classe} flex snap-start flex-col overflow-hidden rounded-xl border">
<div class="flex flex-1 flex-col justify-between gap-3 p-3">
<div class="flex items-center justify-between"><div class="flex items-center gap-3"><div>
<div class="flex items-center gap-2 text-gray-600"><span class="text-[10px]">{tipo}</span></div>
<div class="flex items-center gap-0.5 text-[10px] text-gray-600"><span>L000{lote} Lote 1</span></div></div></div>
<div><span class="card-status grid h-8 place-content-center rounded border"></span></div></div><hr>
<div class="flex flex-col gap-3">{linhas}</div>
<div class="flex gap-4 py-2"><div class="flex flex-1 flex-col items-center gap-3"><span class="whitespace-nowrap text-sm text-gray-600">Incremento mínimo:</span>
<strong>R$ 1.000,00</strong></div><div class="flex flex-1 flex-col items-center gap-3"><span class="text-sm text-gray-600">Comissão:</span>
<strong>R$ 25.000,00 (5%)</strong></div></div>
{resultado}
<div class="flex flex-col items-center gap-4 rounded bg-orange-50 py-6"><span class="text-xs text-gray-600">{rotulo_do_valor}</span>
<div class="flex items-baseline gap-2"><strong class="valor_para_lance_no_card text-2xl">{valor}</strong>
<span class="apelido_cliente_lance_no_card text-[10px] text-gray-600"></span></div></div>
<div class="contador_horas_lote flex flex-col items-center gap-4" data-loteid="{lote}" data-statuslote="{estado}" data-leilaoid="77"
 data-pracas="{_html.escape(dados)}" data-pracaatual="primeira" data-quantidadelances="{lances}" data-ultimolance="">
<span class="titulo_cronometro whitespace-nowrap text-sm text-gray-600">{cronometro}</span>
<div class="flex gap-2"><span class="recebe_dias_{lote} text-2xl font-semibold">12</span><span class="text-sm text-gray-600">dias</span></div><hr></div>
<div><a class="habilitar_se_no_leilao flex h-10" data-loteid="{lote}"><span>Habilite-se para participar</span></a></div>
</div></div>"""


OUTRO_LOTE = cartao(lote="999", estado="ARREMATADO", classe="arrematado", cronometro="Leilão encerrado",
                    pracas=[{"nome": "primeira", "valor": "999999.99", "inicio": "2027-02-01 10:00:00", "termino": "2027-02-02 10:00:00"}],
                    linhas=linha_de_praca("Leilão Único", "R$ 999.999,99", "01/02/2027 10h00", "02/02/2027 10h00"),
                    rotulo_do_valor="Lance atual:", valor="R$ 999.999,99", lances=9)
PROPOSTAS_EM_ANALISE = '<div class="ppe-caixa"><strong class="ppe-texto">Propostas em análise</strong></div>'


def pagina(*, do_lote: Optional[str] = None, ao_lado: str = "", descricao: str = DESCRICAO, processo: str = "1234567-89.2021.8.26.0999",
           documentos: bool = True, canonico: Optional[str] = URL) -> str:
    do_lote = cartao() if do_lote is None else do_lote
    ligacao = f'<link rel="canonical" href="{canonico}">' if canonico else ""
    texto = (f'<details open><summary class="flex cursor-pointer"><div class="flex items-center gap-4"><strong>Descrição</strong></div></summary>'
             f'<div class="conteudo-editor pt-4">{descricao}</div></details>') if descricao else ""
    docs = ('<details><summary><div><strong>Documentos</strong></div></summary><div>'
            '<a class="download_documento_lote" data-id="1">Edital</a><a class="download_documento_lote" data-id="2">Matrícula</a>'
            "</div></details>") if documentos else ""
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Sítio Exemplo | D1 Lance</title>{ligacao}</head>
<body><nav><details><summary>Imóveis 12</summary><a href="/imoveis">Ver todos</a></details></nav>
<main>
<section><h2>Destaques</h2><div>{OUTRO_LOTE}</div></section>
<div class="grid"><div class="coluna">{do_lote}{ao_lado}</div>
<div class="conteudo">
{texto}
<details><summary><div><strong>Informações</strong></div></summary><div><ul>
<li><span class="text-gray-500">Número do Processo:</span><strong><a href="https://esaj.tjsp.jus.br/cpopg/open.do">{processo}</a></strong></li>
<li><span class="text-gray-500">Comarca:</span><strong>Cidade Exemplo</strong></li>
<li><span class="text-gray-500">Autor:</span><strong>Banco Exemplo S/A</strong></li></ul></div></details>
{docs}
</div>
<aside class="lateral">{do_lote}</aside></div>
<section><h2>Você também pode gostar</h2><div>{OUTRO_LOTE}</div></section>
</main></body></html>"""


def brt(dia: int, mes: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2027, mes, dia, hora, minuto, tzinfo=BRT)


def pracas_de(lido) -> list[tuple]:
    return [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas]


def test_o_leitor_atende_os_dois_enderecos_do_site():
    assert leitor_para(URL) is d1lance.LEITOR
    assert leitor_para("https://www.d1lance.com.br/lote/x/1") is d1lance.LEITOR


def test_lote_judicial_aguardando_inicio_com_dois_leiloes():
    lido = LER(pagina(), URL)
    assert lido.site == "D1 Lance"
    assert (lido.situacao, lido.situacao_texto, lido.modalidade_texto) == ("em_breve", "Tempo para início", "Judicial")
    # A data de cada praça é o término dela.
    assert pracas_de(lido) == [(1, "1º Leilão", brt(10, 3, 14), 500000.0), (2, "2º Leilão", brt(31, 3, 14), 300000.0)]
    assert lido.lance_atual is None
    assert lido.avaliacao == 800000.0
    assert lido.processo == "1234567-89.2021.8.26.0999"
    assert lido.documentos == []
    assert lido.avisos == []
    assert lido.notas == [d1lance.AVISO_DOCUMENTOS_SEM_LINK]


def test_o_cartao_e_escolhido_pelo_numero_do_lote():
    """Antes e depois do cartão do lote há cartões de outro lote, arrematado, com 9 lances e outro valor."""
    html = pagina()
    assert html.index('data-loteid="999"') < html.index(f'data-loteid="{LOTE}"')
    lido = LER(html, URL)
    assert lido.situacao == "em_breve"
    assert 999999.99 not in [p.lance_min for p in lido.pracas]
    assert lido.lance_atual is None


def test_descricao_para_nos_avisos_importantes():
    lido = LER(pagina(), URL)
    assert lido.descricao == (
        "O que está à venda Sítio Exemplo, com área de 12,00 hectares, em Cidade Exemplo/SP. Casa sede e pomar. "
        "Pontos de atenção Imóvel ocupado. Avaliação: R$ 800.000,00 "
        "Descrição da matrícula Matrícula 12.345 do Registro de Imóveis de Cidade Exemplo. "
        "5% de comissão do leiloeiro.")
    for alheio in ("Avisos importantes", "indenização", "desocupados", "Banco Exemplo"):
        assert alheio not in lido.descricao


def test_lote_aberto_com_lance_dado():
    aberto = cartao(estado="INICIADO", classe="aberto", cronometro="1º Leilão termina em:", rotulo_do_valor="Lance atual:",
                    valor="R$ 512.000,00", lances=3)
    lido = LER(pagina(do_lote=aberto), URL)
    assert (lido.situacao, lido.situacao_texto, lido.lance_atual, lido.avisos) == ("aberto", "1º Leilão termina em", 512000.0, [])
    # Com lances contados, mas sem o cartão dizer que o valor é um lance, o valor não é tomado por lance.
    sem_rotulo = cartao(estado="INICIADO", classe="aberto", cronometro="1º Leilão termina em:", lances=3)
    assert LER(pagina(do_lote=sem_rotulo), URL).lance_atual is None
    # E o contrário: rótulo de lance sem nenhum lance contado.
    sem_lances = cartao(estado="INICIADO", classe="aberto", rotulo_do_valor="Lance atual:", lances=0)
    assert LER(pagina(do_lote=sem_lances), URL).lance_atual is None


def test_lote_arrematado_usa_o_rotulo_do_resultado():
    resultado = '<div class="resultado-arrematado"><span>Arrematado</span><strong>R$ 512.000,00</strong></div>'
    vendido = cartao(estado="ARREMATADO", classe="arrematado", cronometro="Leilão encerrado", resultado=resultado)
    lido = LER(pagina(do_lote=vendido), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == ("arrematado", "Arrematado", [])


def test_lote_encerrado_sem_lances_e_com_propostas_em_analise():
    encerrado = cartao(estado="ENCERRADO", classe="finalizado", cronometro="Leilão encerrado", rotulo_do_valor="Leilão sem lances")
    sem_lance = LER(pagina(do_lote=encerrado), URL)
    assert (sem_lance.situacao, sem_lance.situacao_texto, sem_lance.avisos) == ("sem_lance", "Leilão sem lances", [])
    # Sem lance, mas a venda segue por proposta: o lote ainda pode sair, e o rótulo diz isso.
    com_propostas = LER(pagina(do_lote=encerrado, ao_lado=PROPOSTAS_EM_ANALISE), URL)
    assert (com_propostas.situacao, com_propostas.situacao_texto) == ("encerrado", "Propostas em análise")
    so_encerrado = cartao(estado="ENCERRADO", classe="finalizado", cronometro="Leilão encerrado")
    assert (LER(pagina(do_lote=so_encerrado), URL).situacao, LER(pagina(do_lote=so_encerrado), URL).situacao_texto) == (
        "encerrado", "Leilão encerrado")


def test_lote_suspenso():
    suspenso = cartao(estado="SUSPENSO", classe="suspenso", cronometro="Leilão suspenso")
    assert (LER(pagina(do_lote=suspenso), URL).situacao, LER(pagina(do_lote=suspenso), URL).situacao_texto) == ("suspenso", "Leilão suspenso")


def test_estado_e_cartao_que_se_desmentem_e_estado_desconhecido():
    desmentido = LER(pagina(do_lote=cartao(estado="INICIADO", classe="finalizado")), URL)
    assert (desmentido.situacao, desmentido.avisos) == (None, [d1lance.AVISO_SITUACAO_CONTRADITORIA])
    novo = LER(pagina(do_lote=cartao(estado="EM_ANALISE", classe="outra", cronometro="")), URL)
    assert (novo.situacao, novo.situacao_texto, novo.avisos) == (None, "Em analise", [d1lance.AVISO_SEM_SITUACAO])


def test_leilao_unico_e_venda_direta():
    unico = LER(pagina(do_lote=cartao(pracas=PRACA_UNICA, linhas=LEILAO_UNICO)), URL)
    assert pracas_de(unico) == [(0, "Leilão Único", brt(15, 3, 15, 30), 250000.0)]
    direta = cartao(estado="INICIADO", classe="aberto", cronometro="Leilão Único termina em:", tipo="VENDA DIRETA",
                    pracas=PRACA_UNICA, linhas=VENDA_DIRETA, rotulo_do_valor="Valor sugerido:", valor="R$ 250.000,00")
    lido = LER(pagina(do_lote=direta), URL)
    assert (lido.situacao, lido.situacao_texto, lido.modalidade_texto) == ("aberto", "Leilão Único termina em", "Venda Direta")
    assert pracas_de(lido) == [(0, "Propostas até", brt(15, 3, 15, 30), 250000.0)]
    assert lido.avisos == []


def test_pracas_sem_um_nome_para_cada_uma_ficam_sem_rotulo_e_sem_dados_avisam():
    sem_nomes = LER(pagina(do_lote=cartao(linhas=LEILAO_UNICO)), URL)        # dois valores nos dados, um nome no cartão
    assert pracas_de(sem_nomes) == [(1, "", brt(10, 3, 14), 500000.0), (2, "", brt(31, 3, 14), 300000.0)]
    for brutos in ("", "[]", "{quebrado", '{"nome": "primeira"}', '[{"nome": "primeira"}]'):
        lido = LER(pagina(do_lote=cartao(dados_brutos=brutos)), URL)
        assert (lido.pracas, lido.avisos) == ([], [d1lance.AVISO_SEM_PRACAS])


def test_sem_descricao_sem_processo_e_sem_documentos():
    lido = LER(pagina(descricao="", processo="", documentos=False), URL)
    assert lido.avisos == [d1lance.AVISO_SEM_DESCRICAO]
    assert (lido.descricao, lido.processo, lido.avaliacao, lido.notas) == ("", None, None, [])


def test_pagina_sem_o_cartao_do_lote_e_ilegivel():
    for html in ("", "<html><body><h1>Página não encontrada</h1></body></html>",
                 pagina(do_lote=""),                                             # só cartões de outros lotes
                 pagina(do_lote=cartao().replace('class="card ', 'class="quadro ', 1))):    # bloco de dados fora de um cartão
        with pytest.raises(PaginaIlegivel):
            LER(html, URL)


def test_endereco_e_pagina_de_lotes_diferentes():
    with pytest.raises(PaginaIlegivel, match="outro lote"):
        LER(pagina(canonico="https://d1lance.com.br/lote/fazenda-de-outro-lote/999"), URL)
    with pytest.raises(PaginaIlegivel, match="número do lote"):
        LER(pagina(canonico=None), "https://d1lance.com.br/lotes")
    # Sem número no endereço pedido, vale o endereço que a própria página declara.
    assert LER(pagina(), "https://d1lance.com.br/").situacao == "em_breve"
    # Endereço curto, só com o número.
    assert LER(pagina(canonico=None), f"https://d1lance.com.br/lote/{LOTE}").situacao == "em_breve"
