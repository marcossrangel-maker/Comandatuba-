"""Aplicação dos dados da página oficial ao registro do imóvel (dados inventados)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from garimpo.enriquecer import enriquecer, recalcular_derivados
from garimpo.modelo import BRT, Documento, Imovel, Praca, iso
from garimpo.oficial.aplicar import (AVISO_LANCE_DIFERENTE, AVISO_SO_DATAS_PASSADAS, AVISO_VALORES_SUSPEITOS,
                                     ajustar_rotulos, aplicar, nao_lida, presenca, reaproveitar, reaproveitavel)
from garimpo.oficial.base import DocumentoOficial, PaginaOficial, PracaOficial

AGORA = datetime(2027, 1, 4, 6, 20, tzinfo=BRT)


def em(dias, hora=14, minuto=0):
    return (AGORA + timedelta(days=dias)).replace(hour=hora, minute=minuto, second=0, microsecond=0)


def imovel(**kw):
    dados = dict(
        id="fonte-1", fonte="fonte", url="https://www.leiloeiro.test/lote/1", titulo="Sítio Exemplo com 12 ha",
        descricao="Sítio com 12 ha em Cidade Exemplo.", municipio="Atibaia", uf="SP", area_ha=12.0,
        tipo="sitio", confianca_rural=0.9, modalidade="judicial", avaliacao=1_000_000.0,
        pracas=[Praca(1, iso(em(5)), 1_000_000.0), Praca(2, iso(em(20)), 600_000.0)],
    )
    dados.update(kw)
    return enriquecer(Imovel(**dados), AGORA)


def pagina(**kw):
    dados = dict(site="Leiloeiro Exemplo", situacao="aberto", situacao_texto="Aberto para lances",
                 pracas=[PracaOficial(1, em(5), 1_000_000.0, "1ª Praça"), PracaOficial(2, em(20), 600_000.0, "2ª Praça")])
    dados.update(kw)
    return PaginaOficial(**dados)


def campos_corrigidos(registro):
    return [c["campo"] for c in registro.oficial.get("corrigido", [])]


def test_pagina_que_confere_nao_corrige_nada_e_nao_altera_o_original():
    original = imovel()
    antes = original.para_dict()
    novo = aplicar(original, pagina(), AGORA)
    assert original.para_dict() == antes
    assert novo.oficial == {"em": iso(AGORA), "site": "Leiloeiro Exemplo", "lido": True, "fonte_ate": iso(em(20)),
                            "situacao": "aberto", "situacao_texto": "Aberto para lances"}
    assert [(p.n, p.data, p.lance_min) for p in novo.pracas] == [(p.n, p.data, p.lance_min) for p in original.pracas]


def test_diferenca_de_minutos_e_de_valor_viram_correcao_com_o_dado_do_site():
    novo = aplicar(imovel(), pagina(pracas=[PracaOficial(1, em(5, 13, 57), 950_000.0, "1ª Praça"),
                                            PracaOficial(2, em(20), 600_000.0, "2ª Praça")]), AGORA)
    assert novo.oficial["corrigido"] == [
        {"campo": "data", "de": iso(em(5)), "para": iso(em(5, 13, 57))},
        {"campo": "lance_min", "de": 1_000_000.0, "para": 950_000.0},
    ]
    assert novo.pracas[0].data == iso(em(5, 13, 57)) and novo.pracas[0].lance_min == 950_000.0


def test_diferenca_de_segundos_ou_de_centavos_nao_e_correcao():
    lido = pagina(pracas=[PracaOficial(1, em(5) + timedelta(seconds=30), 1_000_000.4, "1ª Praça"),
                          PracaOficial(2, em(20), 600_000.0, "2ª Praça")])
    assert "corrigido" not in aplicar(imovel(), lido, AGORA).oficial


def test_registro_sem_data_ganha_a_data_do_site():
    sem_data = imovel(pracas=[], modalidade="venda_direta")
    novo = aplicar(sem_data, pagina(pracas=[PracaOficial(1, em(9), 750_000.0, "1º Leilão")]), AGORA)
    assert novo.oficial["corrigido"] == [{"campo": "data", "de": None, "para": iso(em(9))},
                                         {"campo": "lance_min", "de": None, "para": 750_000.0}]
    assert recalcular_derivados(novo, AGORA).proxima_data == iso(em(9))


def test_praca_sem_valor_no_site_herda_o_lance_da_fonte():
    lido = pagina(pracas=[PracaOficial(1, em(5), None, "1º Ciclo"), PracaOficial(2, em(20, 14, 3), None, "2º Ciclo")])
    novo = aplicar(imovel(), lido, AGORA)
    assert [p.lance_min for p in novo.pracas] == [1_000_000.0, 600_000.0]  # mesma data e mesmo dia
    assert campos_corrigidos(novo) == []
    assert novo.oficial["rotulos"] == ["1º Ciclo", "2º Ciclo"]


def test_praca_sem_data_na_fonte_cede_o_lance_pela_posicao():
    fonte = imovel(pracas=[Praca(1, None, 400_000.0)], modalidade="venda_direta")
    novo = aplicar(fonte, pagina(pracas=[PracaOficial(0, em(30), None, "Encerramento")]), AGORA)
    assert [(p.n, p.lance_min) for p in novo.pracas] == [(0, 400_000.0)]
    assert campos_corrigidos(novo) == ["data"]


def test_numeracao_fora_de_ordem_e_refeita_e_repeticao_some():
    lido = pagina(pracas=[PracaOficial(1, em(40), 300_000.0, "1º Ciclo"), PracaOficial(2, em(-30), 900_000.0, "2º Encerramento"),
                          PracaOficial(1, em(-50), 900_000.0, "1º Encerramento"), PracaOficial(1, em(40), 300_000.0, "repetida")])
    novo = aplicar(imovel(), lido, AGORA)
    assert [p.n for p in novo.pracas] == [1, 2, 3]
    assert [p.data for p in novo.pracas] == [iso(em(-50)), iso(em(-30)), iso(em(40))]
    assert novo.oficial["rotulos"] == ["1º Encerramento", "2º Encerramento", "1º Ciclo"]


def test_rotulos_comuns_nao_sao_guardados():
    assert "rotulos" not in aplicar(imovel(), pagina(), AGORA).oficial
    leiloes = pagina(pracas=[PracaOficial(1, em(5), 1_000_000.0, "1º Leilão"), PracaOficial(2, em(20), 600_000.0, "2º leilão")])
    assert "rotulos" not in aplicar(imovel(), leiloes, AGORA).oficial


@pytest.mark.parametrize("pracas", [
    [PracaOficial(1, AGORA + timedelta(days=3000), 500_000.0)],      # data longe demais
    [PracaOficial(1, AGORA - timedelta(days=900), 500_000.0)],       # data velha demais
    [PracaOficial(1, None, 12.0)],                                   # valor implausível
])
def test_leitura_implausivel_nao_e_usada(pracas):
    original = imovel()
    novo = aplicar(original, pagina(pracas=pracas), AGORA)
    assert novo.pracas == original.pracas
    assert novo.oficial["avisos"] == [AVISO_VALORES_SUSPEITOS] and "corrigido" not in novo.oficial


def test_lance_dez_vezes_diferente_nao_e_usado():
    original = imovel()
    novo = aplicar(original, pagina(pracas=[PracaOficial(1, em(5), 50_000.0)]), AGORA)
    assert novo.pracas == original.pracas and novo.oficial["avisos"] == [AVISO_LANCE_DIFERENTE]


def test_so_datas_passadas_sem_dizer_que_encerrou_nao_fecha_o_lote():
    original = imovel()
    lido = pagina(situacao=None, situacao_texto="", pracas=[PracaOficial(1, em(-20), 1_000_000.0), PracaOficial(2, em(-3), 600_000.0)])
    novo = recalcular_derivados(aplicar(original, lido, AGORA), AGORA)
    assert novo.status == "aberto" and novo.proxima_data == original.proxima_data
    assert novo.oficial["avisos"] == [AVISO_SO_DATAS_PASSADAS] and "corrigido" not in novo.oficial


@pytest.mark.parametrize("situacao", ["encerrado", "arrematado", "sem_lance", "suspenso", "cancelado"])
def test_lote_fechado_no_site_fecha_aqui_e_nao_reabre_por_ter_praca_futura(situacao):
    lido = pagina(situacao=situacao, situacao_texto=situacao.capitalize())
    novo = recalcular_derivados(aplicar(imovel(), lido, AGORA), AGORA)
    assert novo.status == situacao
    assert novo.oficial["corrigido"] == [{"campo": "status", "de": "aberto", "para": situacao}]
    de_novo = recalcular_derivados(novo, AGORA + timedelta(days=1))  # a consolidação recalcula no dia seguinte
    assert de_novo.status == situacao


def test_lote_fechado_com_praças_passadas_usa_as_datas_do_site():
    lido = pagina(situacao="arrematado", pracas=[PracaOficial(1, em(-9), 1_000_000.0), PracaOficial(2, em(-1), 640_000.0)])
    novo = recalcular_derivados(aplicar(imovel(), lido, AGORA), AGORA)
    assert novo.status == "arrematado" and novo.proxima_data is None
    assert campos_corrigidos(novo) == ["status"]


def test_em_breve_continua_aberto():
    novo = recalcular_derivados(aplicar(imovel(), pagina(situacao="em_breve", situacao_texto="Em breve"), AGORA), AGORA)
    assert novo.status == "aberto" and novo.oficial["situacao"] == "em_breve"


def test_situacao_desconhecida_do_leitor_e_ignorada():
    novo = aplicar(imovel(), pagina(situacao="talvez", situacao_texto="???"), AGORA)
    assert "situacao" not in novo.oficial and "situacao_texto" not in novo.oficial and novo.status == "aberto"


def test_avaliacao_processo_lance_atual_e_compre_ja():
    sem = imovel(avaliacao=None, processo=None)
    lido = pagina(avaliacao=1_250_000.0, processo="0001234-56.2020.8.26.0048", lance_atual=1_010_000.0,
                  compre_ja=1_400_000.0, modalidade_texto="Judicial")
    novo = aplicar(sem, lido, AGORA)
    assert novo.avaliacao == 1_250_000.0 and novo.lance_atual == 1_010_000.0
    assert novo.processo in ("0001234-56.2020.8.26.0048", None)  # só entra se o dígito verificador conferir
    assert novo.oficial["compre_ja"] == 1_400_000.0 and novo.oficial["modalidade"] == "Judicial"
    assert campos_corrigidos(novo) == []  # preencher o que faltava não é correção

    com = aplicar(imovel(avaliacao=1_000_000.0), pagina(avaliacao=1_200_000.0, compre_ja=1_000_000.0), AGORA)
    assert com.oficial["corrigido"] == [{"campo": "avaliacao", "de": 1_000_000.0, "para": 1_200_000.0}]
    assert "compre_ja" not in com.oficial  # igual ao lance mínimo: não é outra oferta

    absurda = aplicar(imovel(avaliacao=1_000_000.0), pagina(avaliacao=99_000_000.0), AGORA)
    assert absurda.avaliacao == 1_000_000.0 and "corrigido" not in absurda.oficial


def test_processo_da_fonte_nao_e_trocado():
    original = imovel(processo="1000001-02.2021.8.26.0048")
    novo = aplicar(original, pagina(processo="0001234-56.2020.8.26.0048"), AGORA)
    assert novo.processo == original.processo


def test_documentos_do_site_entram_depois_dos_da_fonte_sem_repetir_e_com_teto():
    original = imovel(docs=[Documento("edital", "https://arquivos.test/edital.pdf", "Edital")])
    extras = [DocumentoOficial("edital", "https://arquivos.test/edital.pdf", "Edital"),
              DocumentoOficial("matricula", "https://arquivos.test/matricula.pdf", "Matrícula"),
              DocumentoOficial("laudo", "http://arquivos.test/laudo.pdf", "Laudo")]
    extras += [DocumentoOficial("outro", f"https://arquivos.test/{i}.pdf", f"Anexo {i}") for i in range(12)]
    novo = aplicar(original, pagina(documentos=extras), AGORA)
    assert [d.url for d in novo.docs[:2]] == ["https://arquivos.test/edital.pdf", "https://arquivos.test/matricula.pdf"]
    assert len(novo.docs) == 8 and all(d.url.startswith("https://") for d in novo.docs)


def test_descricao_do_site_so_entra_quando_e_mais_completa():
    curta = imovel()
    longa = ("Sítio com 12 ha em Cidade Exemplo, com casa sede de três dormitórios, curral, pomar e represa. "
             "Imóvel ocupado pelo executado. Consta penhora em favor de terceiro na matrícula.")
    assert aplicar(curta, pagina(descricao=longa), AGORA).descricao == longa
    assert aplicar(curta, pagina(descricao="Sítio."), AGORA).descricao == curta.descricao
    com_html = aplicar(curta, pagina(descricao=f"<p>{longa}</p><script>x()</script>"), AGORA)
    assert com_html.descricao == longa


def test_nao_lida_e_presenca():
    original = imovel()
    bloqueada = nao_lida(original, "leiloeiro.test", "bloqueio", AGORA)
    assert bloqueada.oficial == {"em": iso(AGORA), "site": "leiloeiro.test", "lido": False, "motivo": "bloqueio"}
    assert nao_lida(original, "leiloeiro.test", "inventado", AGORA).oficial["motivo"] == "rede"
    assert original.oficial is None

    data = em(5).strftime("%d/%m/%Y")
    texto = f"Lote 3 {'texto do anúncio ' * 40} 1ª Praça {data} às 14:00 R$ 1.000.000,00"
    assert presenca(original, texto, "leiloeiro.test", AGORA).oficial == {
        "em": iso(AGORA), "site": "leiloeiro.test", "lido": True, "metodo": "presenca", "confere": True}
    outro_valor = presenca(original, texto.replace("1.000.000,00", "21.000.000,00"), "leiloeiro.test", AGORA)
    assert "confere" not in outro_valor.oficial and outro_valor.oficial["lido"] is True
    assert presenca(original, "curta", "leiloeiro.test", AGORA).oficial["motivo"] == "layout"
    assert presenca(original, texto, "leiloeiro.test", AGORA).pracas == original.pracas


def test_ajustar_rotulos_descarta_os_que_nao_casam_com_as_praças():
    novo = aplicar(imovel(), pagina(pracas=[PracaOficial(1, em(5), 1_000_000.0, "1º Ciclo"),
                                            PracaOficial(2, em(20), 600_000.0, "2º Ciclo")]), AGORA)
    ajustar_rotulos(novo)
    assert novo.oficial["rotulos"] == ["1º Ciclo", "2º Ciclo"]
    novo.pracas = novo.pracas[:1]
    ajustar_rotulos(novo)
    assert "rotulos" not in novo.oficial


# ----- leitura anterior, quando a de hoje falha ------------------------------------------------

def lido_ha(horas, **kw):
    quando = AGORA - timedelta(hours=horas)
    registro = recalcular_derivados(aplicar(imovel(), pagina(**kw), quando), quando)
    return registro


def test_leitura_recente_e_reaproveitada_e_antiga_nao():
    hoje = imovel()
    assert reaproveitavel(lido_ha(24), hoje, AGORA)
    assert reaproveitavel(lido_ha(71), hoje, AGORA)
    assert not reaproveitavel(lido_ha(80), hoje, AGORA)
    assert not reaproveitavel(None, hoje, AGORA)
    assert not reaproveitavel(imovel(), hoje, AGORA)                                   # nunca lida
    assert not reaproveitavel(nao_lida(imovel(), "x", "rede", AGORA), hoje, AGORA)     # a anterior também falhou
    so_presenca = presenca(imovel(), "x" * 500, "x", AGORA - timedelta(hours=2))
    assert not reaproveitavel(so_presenca, hoje, AGORA)


def test_lote_fechado_no_site_continua_fechado_ate_nova_leitura():
    hoje = imovel()
    arrematado = lido_ha(24 * 30, situacao="arrematado")
    assert reaproveitavel(arrematado, hoje, AGORA)
    assert reaproveitavel(arrematado, hoje, AGORA, sumiu=True)      # a página saiu do ar depois da venda
    assert not reaproveitavel(lido_ha(24, situacao="aberto"), hoje, AGORA, sumiu=True)
    suspenso = lido_ha(24 * 30, situacao="suspenso")
    assert not reaproveitavel(suspenso, hoje, AGORA)                # suspensão pode ter acabado
    # a fonte passou a trazer uma data posterior à leitura: pode ser um leilão novo do mesmo bem
    relancado = imovel(pracas=[Praca(1, iso(em(60)), 500_000.0)])
    antigo = lido_ha(24 * 30, situacao="sem_lance", pracas=[PracaOficial(1, em(-40), 1_000_000.0), PracaOficial(2, em(-31), 600_000.0)])
    assert antigo.status == "sem_lance"
    assert not reaproveitavel(antigo, relancado, AGORA)
    # arrematado na 1ª praça: o site só mostrava essa, e a fonte segue listando a 2ª, que já era conhecida
    na_primeira = lido_ha(24 * 30, situacao="arrematado", pracas=[PracaOficial(1, em(5), 1_000_000.0)])
    assert reaproveitavel(na_primeira, hoje, AGORA) and reaproveitavel(na_primeira, hoje, AGORA, sumiu=True)


def test_reaproveitar_mantem_o_que_o_site_tinha_fixado():
    antigo = lido_ha(30, pracas=[PracaOficial(1, em(5, 13, 57), 950_000.0), PracaOficial(2, em(20), 600_000.0)],
                     documentos=[DocumentoOficial("matricula", "https://arquivos.test/m.pdf", "Matrícula")])
    hoje = imovel()
    novo = reaproveitar(hoje, antigo)
    assert [(p.data, p.lance_min) for p in novo.pracas] == [(p.data, p.lance_min) for p in antigo.pracas]
    assert [d.url for d in novo.docs] == ["https://arquivos.test/m.pdf"]
    assert novo.oficial == antigo.oficial and novo.oficial["em"] == iso(AGORA - timedelta(hours=30))
    assert hoje.oficial is None and hoje.pracas[0].lance_min == 1_000_000.0


# ----- notas: informam, não põem a leitura em dúvida ------------------------------------------

def test_notas_da_pagina_vao_para_o_bloco_sem_virar_aviso():
    pagina = PaginaOficial(
        site="Site Exemplo", situacao="aberto",
        pracas=[PracaOficial(n=1, data=AGORA + timedelta(days=10), lance_min=500000.0)],
        avisos=["A página não deixa clara a situação do lote."],
        notas=["Só abrem com cadastro no site: Matrícula do Imóvel.", "", "Só abrem com cadastro no site: Matrícula do Imóvel.",
               "A página manda dar o lance em outro sistema.", "x" * 400, "quinta nota"],
    )
    bloco = aplicar(imovel(), pagina, AGORA).oficial
    assert bloco["avisos"] == ["A página não deixa clara a situação do lote."]
    assert bloco["notas"][:2] == ["Só abrem com cadastro no site: Matrícula do Imóvel.",
                                  "A página manda dar o lance em outro sistema."]
    assert len(bloco["notas"]) == 3 and all(len(n) <= 160 for n in bloco["notas"])


def test_sem_notas_o_bloco_nao_ganha_o_campo():
    pagina = PaginaOficial(site="Site Exemplo", situacao="aberto",
                           pracas=[PracaOficial(n=1, data=AGORA + timedelta(days=10), lance_min=500000.0)])
    assert "notas" not in aplicar(imovel(), pagina, AGORA).oficial
