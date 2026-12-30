"""Leitor da página de lote do Leilões Judiciais, com páginas inventadas montadas aqui mesmo.

``pagina()`` monta uma página com as duas coisas que o leitor usa: o bloco de dados do Nuxt
(``__NUXT_DATA__``, uma lista plana em que dicionários e listas guardam a posição dos seus valores) e a
caixa de valores da tela (``base-infos-lance``). Todo o conteúdo é fictício.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Optional

import pytest

from garimpo.modelo import BRT
from garimpo.oficial import leiloesjudiciais, leitor_para
from garimpo.oficial.base import PaginaIlegivel

LER = leiloesjudiciais.LEITOR.ler
LEILAO, LOTE = 4001, 9001
URL = f"https://www.leiloesjudiciais.com.br/lote/{LEILAO}/{LOTE}"
ANEXOS = "https://www.leiloeiro-exemplo.com.br/core/anexo/abrir"


class Envelope:
    """Um envelope do Nuxt (``["ShallowReactive", posição]``) em volta de um valor."""

    def __init__(self, valor: Any, nome: str = "ShallowReactive") -> None:
        self.valor, self.nome = valor, nome


def achatar(arvore: Any) -> list:
    """A árvore no formato plano do Nuxt: o item 0 é a raiz e cada valor composto guarda posições."""
    plano: list = []

    def por(valor: Any) -> int:
        posicao = len(plano)
        plano.append(None)
        if isinstance(valor, Envelope):
            plano[posicao] = [valor.nome, por(valor.valor)]
        elif isinstance(valor, dict):
            plano[posicao] = {chave: por(v) for chave, v in valor.items()}
        elif isinstance(valor, list):
            plano[posicao] = [por(v) for v in valor]
        else:
            plano[posicao] = valor
        return posicao

    por(arvore)
    return plano


def etapa(dt: str, nome: str, ordem: int) -> dict:
    dia, hora = dt.split(" ")
    ano, mes, d = dia.split("-")
    return {"id": 70 + ordem, "leilao_id": LEILAO, "dt": dt, "dt_formatado": f"{d}/{mes}/{ano} {hora[:5]}",
            "nu_ordemrotulo": ordem, "status_rotulo_nm": nome, "vl_depreciacao": "100"}


UMA_ETAPA = [etapa("2027-03-15 15:30:00-03", "Leilão", 1)]
AGENDA = [  # fora de ordem, como pode vir do site
    etapa("2027-03-31 14:00:00-03", "Encerramento", 2),
    etapa("2027-03-10 14:00:00-03", "Encerramento", 1),
    etapa("2027-04-20 14:00:00-03", "Repasse", 1),
]
DESCRICAO = ('<p style="text-align: justify">Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares, '
             "em Cidade Exemplo/SP.</p><p>Matrícula 12.345 do Registro de Imóveis de Cidade Exemplo.</p>"
             "<p>Proc. 1234567-89.2021.8.26.0999. Consta ação de outro juízo, processo 7654321-98.2019.8.26.0888.</p>")
DOCUMENTOS = [
    {"id": 101, "nm": "EDITAL", "nm_path": "101.pdf", "nm_path_completo": f"{ANEXOS}?id=101"},
    {"id": 102, "nm": "MATRÍCULA", "nm_path": "102.pdf", "nm_path_completo": f"{ANEXOS}?id=102"},
    {"id": 103, "nm": "AVALIAÇÃO", "nm_path": "103.pdf", "nm_path_completo": f"{ANEXOS}?id=103"},
    {"id": 104, "nm": "MODELO DE PROPOSTA", "nm_path": "104.docx", "nm_path_completo": f"{ANEXOS}?id=104"},
    {"id": 105, "nm": "CERTIDÃO SEM ARQUIVO", "nm_path": "", "nm_path_completo": ""},
]


def caixa(*, rotulo: str = "Aberto para Lance", classe: str = "status-aberto-para-lances",
          avaliacao: Optional[str] = "R$ 800.000,00", minimo: Optional[str] = "R$ 250.000,00",
          proxima: Optional[str] = None) -> str:
    marca = f'<div class="status__lote-nu"><span class="{classe} status__lote">{rotulo}</span></div>' if rotulo else ""
    avaliado = (f'<div class="vl-avaliacao"><div class="vl-avaliacao-label"><span>Avaliação:</span></div>'
                f'<span>{avaliacao}</span></div>') if avaliacao else ""
    atual = (f'<div class="lance-minimo"><div class="lance-minimo-label"><span><strong>Lance mínimo atual:</strong></span></div>'
             f'<strong>{minimo}</strong></div>') if minimo else ""
    seguinte = (f'<div class="lance-minimo base_desconto_segundoleilao"><div class="lance-minimo-label">'
                f'<span>L.Mín (Próxima Etapa):</span></div><strong>{proxima}</strong></div>') if proxima else ""
    return f"""<div class="base-infos-lance" data-v-000>
<div class="lote-nu"><button class="btn-anterior">Anterior</button><span>01</span><button class="btn-proximo">Próximo</button></div>
<div class="right-side">{marca}
<div class="visit-habili-lances"><div class="nu-lances"><span class="vhl-label">Lances</span><span>0</span></div></div>
<div class="cidade-avaliacao-minimo-atual"><div class="nm-cidade">Cidade Exemplo/SP</div>{avaliado}{atual}{seguinte}</div>
</div></div>
<div class="forma-pagamento-lote"><span class="status-vendido status__lote">Vendido</span>
<div class="lance-minimo"><span>Lance mínimo de outro quadro:</span><strong>R$ 999.999,99</strong></div></div>"""


def pagina(*, lote: Optional[dict] = None, leilao: Optional[dict] = None, tela: Optional[str] = None,
           datas: Optional[list] = None, dados: Optional[dict] = None) -> str:
    """``lote`` e ``leilao`` trocam campos dos dados; ``tela=""`` tira a caixa de valores da tela."""
    do_lote = {"lote_id": LOTE, "leilao_id": LEILAO, "nm_descricao": DESCRICAO, "nm_statuslote": "Aberto para Lance",
               "vl_lanceminimo": "800000.00", "bn_exibeavaliacao": True, "vl_lanceinicial": "250000.00",
               "vl_lanceinicialsegundoleilao": None, "vl_lance": None, "anexos": DOCUMENTOS, **(lote or {})}
    agenda = UMA_ETAPA if datas is None else datas
    do_leilao = {"datas": agenda, "dt": agenda[0]["dt"] if agenda else None, "nm_statusmontagem": "Aberto para Lances",
                 "nm_status": "Judicial Online", "nm_statusleilao": "Judicial Online",
                 "anexos": [{"id": 1, "nm": "EDITAL DO LEILÃO INTEIRO", "nm_path_completo": f"{ANEXOS}?id=1"}],
                 **(leilao or {})}
    if dados is None:
        dados = {"siteData": {"banners": [], "parametros": {"nm_statuslote": "Vendido"}},
                 f"dadosLeilao-{LEILAO}": do_leilao, f"dadosLotes-{LEILAO}-{LOTE}": {"lote": do_lote}}
    plano = achatar(Envelope({"data": Envelope(dados), "state": {}, "serverRendered": True}))
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Lote 01 | Leilões Judiciais</title></head>
<body><div id="__nuxt"><header><a href="/leiloes/encerrados">Leilões encerrados</a></header>
{caixa() if tela is None else tela}
<div class="descricao-lote"><h2>Descrição</h2><p>Texto da tela, que o leitor não usa.</p></div>
</div>
<script type="application/json" data-nuxt-data="nuxt-app" data-ssr="true" id="__NUXT_DATA__">{json.dumps(plano, ensure_ascii=False)}</script>
</body></html>"""


def brt(dia: int, mes: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2027, mes, dia, hora, minuto, tzinfo=BRT)


def pracas_de(lido) -> list[tuple]:
    return [(p.n, p.rotulo, p.data, p.lance_min) for p in lido.pracas]


def test_o_leitor_atende_os_dois_enderecos_do_site():
    assert leitor_para(URL) is leiloesjudiciais.LEITOR
    assert leitor_para("https://leiloesjudiciais.com.br/lote/1/2") is leiloesjudiciais.LEITOR


def test_lote_aberto_de_data_unica():
    lido = LER(pagina(), URL)
    assert lido.site == "Leilões Judiciais"
    assert (lido.situacao, lido.situacao_texto) == ("aberto", "Aberto para Lance")
    assert lido.modalidade_texto == "Judicial Online"
    assert pracas_de(lido) == [(0, "Leilão", brt(15, 3, 15, 30), 250000.0)]
    assert lido.avaliacao == 800000.0
    assert lido.lance_atual is None
    assert lido.avisos == [] and lido.notas == []


def test_descricao_vem_dos_dados_e_o_processo_e_o_anunciado_por_proc():
    lido = LER(pagina(), URL)
    assert lido.descricao.startswith("Imóvel rural denominado Sítio Exemplo, com área de 12,00 hectares")
    assert "<p" not in lido.descricao and "Texto da tela" not in lido.descricao
    assert lido.processo == "1234567-89.2021.8.26.0999"          # e não o da outra ação citada no texto
    so_outra_acao = LER(pagina(lote={"nm_descricao": "<p>Sítio. Consta a ação 7654321-98.2019.8.26.0888.</p>"}), URL)
    assert so_outra_acao.processo is None


def test_documentos_sao_os_anexos_do_lote_que_tem_endereco():
    lido = LER(pagina(), URL)
    assert [(d.tipo, d.titulo, d.url) for d in lido.documentos] == [
        ("edital", "EDITAL", f"{ANEXOS}?id=101"),
        ("matricula", "MATRÍCULA", f"{ANEXOS}?id=102"),
        ("laudo", "AVALIAÇÃO", f"{ANEXOS}?id=103"),
    ]   # o modelo de proposta, o anexo sem endereço e o edital do leilão inteiro ficam de fora
    sem = LER(pagina(lote={"anexos": []}), URL)
    assert (sem.documentos, sem.notas, sem.avisos) == ([], [leiloesjudiciais.AVISO_SEM_DOCUMENTOS], [])


def test_agenda_com_varias_etapas_so_tem_valor_na_etapa_em_curso_e_na_seguinte():
    html = pagina(datas=AGENDA, leilao={"dt": "2027-03-10 14:00:00-03"}, tela=caixa(proxima="R$ 150.000,00"))
    lido = LER(html, URL)
    assert pracas_de(lido) == [
        (1, "1º Encerramento", brt(10, 3, 14), 250000.0),     # em curso: "Lance mínimo atual"
        (2, "2º Encerramento", brt(31, 3, 14), 150000.0),     # seguinte: "L.Mín (Próxima Etapa)"
        (3, "Repasse", brt(20, 4, 14), None),                 # nome que não se repete fica sem número
    ]
    assert lido.avisos == []
    segunda = LER(pagina(datas=AGENDA, leilao={"dt": "2027-03-31 14:00:00-03"}), URL)
    assert [p.lance_min for p in segunda.pracas] == [None, 250000.0, None]


def test_hora_dos_dados_e_convertida_para_brasilia():
    lido = LER(pagina(datas=[etapa("2027-03-15 18:30:00+00", "Leilão", 1)]), URL)
    assert lido.pracas[0].data == brt(15, 3, 15, 30)


def test_avisos_de_agenda_e_de_valor():
    assert LER(pagina(datas=[]), URL).avisos == [leiloesjudiciais.AVISO_SEM_DATAS]
    assert LER(pagina(tela=caixa(minimo=None)), URL).avisos == [leiloesjudiciais.AVISO_SEM_LANCE]
    sem_etapa = LER(pagina(datas=AGENDA, leilao={"dt": "2027-05-05 10:00:00-03"}), URL)
    assert sem_etapa.avisos == [leiloesjudiciais.AVISO_SEM_ETAPA]
    assert [p.lance_min for p in sem_etapa.pracas] == [None, None, None]     # sem saber a etapa, nenhum valor é atribuído


def test_a_caixa_da_tela_vale_e_o_resto_da_tela_nao_contamina():
    """Depois da caixa há outro rótulo ("Vendido") e outro "lance mínimo": não são do lote."""
    lido = LER(pagina(lote={"vl_lanceinicial": "111111.00", "vl_lanceminimo": "222222.00"}), URL)
    assert (lido.situacao, lido.avaliacao) == ("aberto", 800000.0)
    assert pracas_de(lido) == [(0, "Leilão", brt(15, 3, 15, 30), 250000.0)]


def test_sem_a_caixa_da_tela_valem_os_dados():
    lido = LER(pagina(tela="", lote={"vl_lanceinicialsegundoleilao": "150000.00"}, datas=AGENDA,
                      leilao={"dt": "2027-03-10 14:00:00-03"}), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avaliacao) == ("aberto", "Aberto para Lance", 800000.0)
    assert [p.lance_min for p in lido.pracas] == [250000.0, 150000.0, None]
    # A avaliação que o site manda esconder não é usada; valor seguinte igual ao atual não é outro valor.
    escondida = LER(pagina(tela="", lote={"bn_exibeavaliacao": False, "vl_lanceinicialsegundoleilao": "250000.00"},
                           datas=AGENDA, leilao={"dt": "2027-03-10 14:00:00-03"}), URL)
    assert escondida.avaliacao is None
    assert [p.lance_min for p in escondida.pracas] == [250000.0, None, None]


def test_lance_atual_vem_dos_dados():
    assert LER(pagina(lote={"vl_lance": "262000.00"}), URL).lance_atual == 262000.0


@pytest.mark.parametrize("rotulo, classe, situacao", [
    ("Excluido", "status-cancelado", "cancelado"),
    ("Em Loteamento", "status-loteamento", "em_breve"),
    ("Aguardando", "status-aguardando", "em_breve"),
    ("Vendido", "status-vendido", "arrematado"),
    ("Sem Licitante", "status-finalizado", "sem_lance"),
    ("Rótulo Novo do Site", "status-vendido", "arrematado"),        # rótulo desconhecido: vale a cor
])
def test_situacao_do_lote_pelo_rotulo_e_pela_cor(rotulo, classe, situacao):
    lido = LER(pagina(tela=caixa(rotulo=rotulo, classe=classe)), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == (situacao, rotulo, [])


@pytest.mark.parametrize("rotulo", ["Condicional", "Repasse", "Indisponível", "Rótulo Novo do Site"])
def test_rotulo_duvidoso_ou_desconhecido_sem_cor_conhecida_fica_sem_situacao(rotulo):
    lido = LER(pagina(tela=caixa(rotulo=rotulo, classe="status-outra-cor")), URL)
    assert (lido.situacao, lido.situacao_texto, lido.avisos) == (None, rotulo, [leiloesjudiciais.AVISO_SEM_SITUACAO])


def test_lote_aberto_em_leilao_dado_por_fechado_e_contradicao():
    lido = LER(pagina(leilao={"nm_statusmontagem": "Encerrado"}), URL)
    assert lido.situacao is None
    assert lido.avisos == ['O lote aparece como "Aberto para Lance" em um leilão marcado como "Encerrado". Confira no site.']
    # O contrário não é contradição: lote excluído em leilão aberto é só um lote excluído.
    assert LER(pagina(tela=caixa(rotulo="Excluido", classe="status-cancelado")), URL).situacao == "cancelado"


def test_pagina_que_nao_e_de_lote_e_ilegivel():
    lista_de_lotes = pagina(dados={"siteData": {}, f"dadosLeilao-{LEILAO}": {"datas": UMA_ETAPA}})
    for html in ("", "<html><body><h1>Erro</h1></body></html>", lista_de_lotes,
                 '<script id="__NUXT_DATA__" type="application/json">{quebrado</script>',
                 '<script id="__NUXT_DATA__" type="application/json">[["ShallowReactive", 1], {"data": 2}, "texto"]</script>'):
        with pytest.raises(PaginaIlegivel):
            LER(html, URL)


def test_pagina_de_outro_lote_e_recusada_mas_o_leilao_pode_ter_mudado():
    with pytest.raises(PaginaIlegivel, match="outro lote"):
        LER(pagina(), f"https://www.leiloesjudiciais.com.br/lote/{LEILAO}/9999")
    # O site troca o leilão de um lote que volta à venda: o número do lote é o que identifica a página.
    assert LER(pagina(), f"https://www.leiloesjudiciais.com.br/lote/3000/{LOTE}").situacao == "aberto"


def test_envelope_que_aponta_para_si_mesmo_nao_prende_a_leitura():
    with pytest.raises(PaginaIlegivel):
        LER('<script id="__NUXT_DATA__" type="application/json">[["Ref", 0]]</script>', URL)
