"""Testes do relatório."""
import json
from datetime import datetime, timedelta

import pytest

from garimpo.modelo import BRT

pytest.importorskip("garimpo.filtros")

from garimpo.relatorio import montar_relatorio, para_markdown, para_texto_curto  # noqa: E402

AGORA = datetime(2027, 1, 10, 12, 0, tzinfo=BRT)
DESDE = AGORA - timedelta(days=3)


def imovel(ident, dias=10, **campos):
    """Sítio aberto com 2ª praça daqui a ``dias`` dias (``None`` = sem data)."""
    data = None if dias is None else (AGORA + timedelta(days=dias)).isoformat()
    base = {
        "id": ident, "fonte": "f", "url": f"https://exemplo.invalid/{ident}",
        "titulo": f"Sítio {ident}", "tipo": "sitio", "uf": "SP", "municipio": "Atibaia",
        "ibge": 3504107, "dist_capital_km": 49, "area_ha": 12.1, "modalidade": "judicial",
        "avaliacao": 1_500_000, "status": "aberto", "primeira_vez": "2026-12-01", "nota": 70,
        "pracas": [{"n": 2, "data": data, "lance_min": 750_000}],
    }
    base.update(campos)
    return base


def montar(imoveis, *, mudancas=(), buscas=(), catalogo=(), meta=None):
    return montar_relatorio(imoveis, list(mudancas), list(buscas), list(catalogo),
                            DESDE, AGORA, meta)


def test_sem_nada():
    rel = montar([])
    assert rel["periodo"] == {"de": "2027-01-07T12:00:00-03:00", "ate": "2027-01-10T12:00:00-03:00"}
    assert rel["resumo"]["abertos"] == 0
    assert rel["novos"] == [{"id": None, "nome": "Todos os rurais", "total": 0, "itens": []}]
    assert rel["proximos"] == [] and rel["alertas"] == []
    md = para_markdown(rel)
    for frase in ("Nenhum alerta", "Nenhum imóvel novo", "Nenhum leilão", "Nenhuma mudança"):
        assert frase in md
    assert "Sem novidades" in para_texto_curto(rel)


def test_periodo_invertido():
    with pytest.raises(ValueError):
        montar_relatorio([], [], [], [], AGORA, DESDE)


def test_novos_por_busca_com_campos_e_ordem():
    imoveis = [imovel(f"n{i:02d}", primeira_vez="2027-01-09", nota=i) for i in range(20)]
    imoveis += [
        imovel("velho"),
        imovel("limite", primeira_vez="2027-01-07", nota=99),
        imovel("caro", primeira_vez="2027-01-09",
               pracas=[{"n": 1, "data": None, "lance_min": 9_000_000}]),
        imovel("suspenso", primeira_vez="2027-01-09", status="suspenso"),
    ]
    buscas = [
        {"id": "b1", "nome": "Até 1 milhão", "preco_max": 1_000_000},
        {"id": "b2", "nome": "Silenciosa", "notificar": False, "preco_min": 5_000_000},
        {"id": "b3", "nome": "Desligada", "ativo": False},
    ]
    rel = montar(imoveis, buscas=buscas)
    b1, b2 = rel["novos"]
    assert (b1["nome"], b1["total"], len(b1["itens"])) == ("Até 1 milhão", 21, 15)
    assert [i["id"] for i in b1["itens"][:3]] == ["limite", "n19", "n18"]
    assert [i["id"] for i in b2["itens"]] == ["caro"]
    assert rel["resumo"]["novos_no_periodo"] == 22
    assert rel["resumo"]["novos_nas_buscas"] == 22
    assert rel["resumo"]["novos_para_notificar"] == 21
    assert rel["resumo"]["buscas_ativas"] == 2
    item = b1["itens"][0]
    assert item["lance_min"] == 750_000 and item["desagio_pct"] == 50 and item["praca"] == 2
    for chave in ("titulo", "municipio", "dist_capital_km", "area_ha", "avaliacao",
                  "proxima_data", "modalidade", "sinais", "nota", "url"):
        assert chave in item
    assert "21 novos nas suas buscas" in para_texto_curto(rel)
    assert "Mais 6 imóveis" in para_markdown(rel)


def test_proximos_acompanhados_primeiro_e_janela():
    imoveis = [
        imovel("busca-cedo", dias=1),
        imovel("seguido", dias=12),
        imovel("seguido-fora-da-busca", dias=13, tipo="terreno"),
        imovel("longe", dias=14.5),
        imovel("no-limite", dias=14),
        imovel("sem-data", dias=None),
        imovel("passado", dias=-1),
        imovel("descartado", dias=2),
        imovel("arrematado-por-mim", dias=2),
    ]
    catalogo = [
        {"id": "seguido", "etapa": "analise"},
        {"id": "seguido-fora-da-busca", "etapa": "interesse"},
        {"id": "descartado", "etapa": "descartado"},
        {"id": "arrematado-por-mim", "etapa": "arrematado"},
    ]
    rel = montar(imoveis, catalogo=catalogo)
    assert [(i["id"], i["acompanhado"]) for i in rel["proximos"]] == [
        ("seguido", True), ("seguido-fora-da-busca", True),
        ("busca-cedo", False), ("no-limite", False)]
    r = rel["resumo"]
    assert r["acompanhados"] == 3
    assert r["acompanhados_com_leilao_14d"] == 2
    assert r["acompanhados_com_leilao_7d"] == 0
    assert r["leiloes_14d"] == 6 and r["leiloes_7d"] == 3
    assert r["abertos"] == 8
    assert "Acompanhado: [Sítio seguido]" in para_markdown(rel)


def test_alertas_dos_acompanhados():
    imoveis = [
        imovel("urgente", dias=2),
        imovel("removido", status="removido"),
        imovel("suspenso", status="suspenso"),
        imovel("vencido", dias=-2),
        imovel("caro", dias=20),
    ]
    catalogo = [{"id": i["id"], "etapa": "interesse"} for i in imoveis]
    catalogo[-1]["lance_max"] = 500_000
    catalogo.append({"id": "sumiu", "resumo": {"titulo": "Chácara que sumiu"}})
    rel = montar(imoveis, catalogo=catalogo)
    texto = "\n".join(rel["alertas"])
    assert rel["alertas"][0].startswith("Leilão em 2 dias: Sítio urgente (Atibaia), 2ª praça em "
                                        "ter, 12/01 12h, lance mínimo R$ 750.000")
    assert "saiu do site da fonte: Sítio removido" in texto
    assert "suspenso: Sítio suspenso" in texto
    assert "já passaram: Sítio vencido" in texto
    assert "acima do seu teto (R$ 500.000)" in texto
    assert "Chácara que sumiu" in texto and "não aparece" in texto
    curto = para_texto_curto(rel)
    assert curto.startswith("1 leilão acompanhado em até 3 dias")


@pytest.mark.parametrize("dias, alerta", [(3, True), (3.01, False)])
def test_limite_do_alerta_de_tres_dias(dias, alerta):
    rel = montar([imovel("a", dias=dias)], catalogo=[{"id": "a"}])
    assert any(a.startswith("Leilão em 3 dias") for a in rel["alertas"]) is alerta


def test_mudancas_so_dos_acompanhados_no_periodo():
    def evento(ident, tipo, horas, de=None, para=None):
        return {"quando": (AGORA - timedelta(hours=horas)).isoformat(), "id": ident,
                "tipo": tipo, "titulo": f"Sítio {ident}", "de": de, "para": para}

    mudancas = [
        evento("a", "preco", 5, 900_000, 750_000),
        evento("a", "status", 1, "aberto", "suspenso"),
        evento("a", "novo", 2),
        evento("a", "data", 24 * 10, None, None),
        evento("b", "preco", 1, 1, 2),
    ]
    rel = montar([imovel("a"), imovel("b")], mudancas=mudancas, catalogo=[{"id": "a"}])
    assert [e["tipo"] for e in rel["mudancas_acompanhados"]] == ["status", "preco"]
    assert rel["mudancas"] == rel["mudancas_acompanhados"]
    md = para_markdown(rel)
    assert "lance mínimo mudou de R$ 900.000 para R$ 750.000" in md
    assert "situação mudou de aberto para suspenso" in md


def test_fontes_com_erro_dados_velhos_e_exemplo():
    meta = {"exemplo": True, "gerado_em": "2027-01-01T07:00:00-03:00", "fontes": [
        {"id": "a", "nome": "Fonte A", "ok": False, "erro": "HTTP 503"},
        {"id": "b", "nome": "Fonte B", "ok": True, "aviso": "0 itens: layout pode ter mudado"},
    ]}
    rel = montar([], meta=meta)
    assert rel["resumo"]["fontes_com_erro"] == [{"id": "a", "nome": "Fonte A", "erro": "HTTP 503"}]
    texto = "\n".join(rel["alertas"])
    assert "fictícios" in rel["alertas"][0]
    assert "Falha na coleta da fonte Fonte A (HTTP 503)" in texto
    assert "layout pode ter mudado" in texto
    assert "Os dados são de sex, 01/01 7h" in texto
    assert para_texto_curto(rel).startswith("Exemplo: ")
    assert "1 fonte com erro" in para_texto_curto(rel)


def test_formatacao_e_texto_de_terceiros():
    sujo = imovel("x", dias=5, primeira_vez="2027-01-10", titulo="Sítio [promo] \u2014 *novo*\nok",
                  url="https://exemplo.invalid/a(1)", sinais=["fracao_ideal"],
                  pracas=[{"n": 1, "data": "2027-01-15T14:00:00-03:00", "lance_min": 1_650_000}])
    md = para_markdown(montar([sujo]))
    assert "[Sítio (promo) - novo ok](https://exemplo.invalid/a%281%29)" in md
    assert "\u2014" not in md
    assert "12,1 ha" in md
    assert "lance R$ 1.650.000 (10% acima da avaliação de R$ 1.500.000)" in md
    assert "1ª praça sex, 15/01 14h (em 5 dias)" in md
    assert "Atenção: fração ideal." in md


def test_link_so_para_http():
    md = para_markdown(montar([imovel("x", url="javascript:alert(1)")]))
    assert "javascript" not in md


def test_dados_ausentes_nao_sao_inventados():
    vazio = {"id": "v", "titulo": "Gleba", "tipo": "gleba", "status": "aberto",
             "primeira_vez": "2027-01-09"}
    rel = montar([vazio])
    item = rel["novos"][0]["itens"][0]
    assert item["lance_min"] is None and item["desagio_pct"] is None and item["praca"] is None
    md = para_markdown(rel)
    assert "área não informada, lance não informado, data não informada" in md
    assert "None" not in md
    json.dumps(rel)


def test_texto_curto_tem_no_maximo_180_caracteres():
    resumo = {chave: 123456 for chave in (
        "acompanhados_com_leilao_3d", "novos_para_notificar", "buscas_ativas", "leiloes_7d")}
    resumo.update(acompanhados_com_leilao_7d=999999, fontes_com_erro=[{}] * 50)
    curto = para_texto_curto({"resumo": resumo, "exemplo": True,
                              "mudancas_acompanhados": [{}] * 5000})
    assert 0 < len(curto) <= 180
    assert not curto.endswith((";", " "))


# ----- primeira coleta ----------------------------------------------------------

def _base(quando):
    return {"gerado_em": AGORA.isoformat(), "base_em": quando.isoformat()}


def test_primeira_coleta_e_base_inicial_e_nao_novidade():
    dia_da_base = AGORA - timedelta(days=1)
    imoveis = [imovel(f"b{i}", primeira_vez=dia_da_base.date().isoformat(), nota=50 + i)
               for i in range(4)]
    buscas = [{"id": "b1", "nome": "Minha busca"}]
    rel = montar(imoveis, buscas=buscas, meta=_base(dia_da_base))
    assert rel["resumo"]["carga_inicial"] == 4 and rel["resumo"]["novos_no_periodo"] == 4
    assert [i["id"] for i in rel["novos"][0]["itens"]] == ["b3", "b2", "b1", "b0"]
    md = para_markdown(rel)
    assert "Primeira coleta: 4 anúncios encontrados, 4 nas buscas" in md
    assert "## Destaques da primeira coleta nas buscas" in md and "## Novos nas buscas" not in md
    assert "primeira coleta: 4 imóveis nas suas buscas" in para_texto_curto(rel)
    assert "novos" not in para_texto_curto(rel)
    # Sem busca salva o relatório não fala em "buscas" que não existem e diz como seguir critérios próprios
    sem = para_markdown(montar(imoveis, meta=_base(dia_da_base)))
    assert "Primeira coleta: 4 anúncios encontrados, 4 no filtro padrão" in sem
    assert 'Nenhuma busca salva ativa: vale o filtro padrão "Todos os rurais"' in sem
    assert "## Destaques da primeira coleta\n" in sem and "nas buscas" not in sem
    assert "Nenhuma busca salva ativa" not in md


def test_periodo_escreve_a_data_uma_vez_so():
    def linha(desde, ate):
        rel = montar_relatorio([], [], [], [], desde, ate)
        return next(x for x in para_markdown(rel).splitlines() if x.startswith("Período"))

    tarde = datetime(2026, 12, 29, 18, 57, tzinfo=BRT)
    assert linha(tarde.replace(hour=17, minute=9), tarde) == "Período: de ter, 29/12/2026, 17h09 a 18h57."
    assert linha(datetime(2026, 12, 28, 7, 0, tzinfo=BRT), tarde) == (
        "Período: de seg, 28/12/2026, 7h a ter, 29/12/2026, 18h57.")
    # virada do ano: cada data com o seu
    assert linha(tarde, datetime(2027, 1, 2, 0, 0, tzinfo=BRT)) == "Período: de ter, 29/12/2026, 18h57 a sáb, 02/01/2027, 0h."


def test_relatorio_fala_em_imovel_que_voce_acompanha():
    imoveis = [imovel("a", titulo="Sítio suspenso", status="suspenso"), imovel("b", titulo="Sítio fora", status="removido")]
    seguidos = [{"id": i, "etapa": "interesse", "resumo": {"titulo": "Chácara sumida"}} for i in ("a", "b", "c")]
    md = para_markdown(montar(imoveis, catalogo=seguidos))
    assert "- 3 imóveis que você acompanha, 0 com leilão em 14 dias" in md
    assert "- Um imóvel que você acompanha está suspenso: Sítio suspenso" in md
    assert "- O anúncio de um imóvel que você acompanha saiu do site da fonte: Sítio fora" in md
    assert '- O imóvel "Chácara sumida", que você acompanha, não aparece nos dados atuais.' in md
    assert "Nenhuma mudança nos imóveis que você acompanha." in md
    assert "1 imóvel que você acompanha," in para_markdown(montar(imoveis[:1], catalogo=seguidos[:1]))
    assert "lote" not in md.lower() and "base inicial" not in md


def test_depois_da_primeira_coleta_so_conta_o_que_surgiu_depois():
    base = DESDE - timedelta(hours=2)           # a base foi gravada antes do início do período
    dia = base.date().isoformat()
    imoveis = [imovel("da-base-1", primeira_vez=dia), imovel("da-base-2", primeira_vez=dia),
               imovel("novo", primeira_vez="2027-01-09")]
    # o dia da base cai dentro do período (mesmo dia de DESDE), mas o momento da base não
    assert base.date() == DESDE.date()
    rel = montar(imoveis, meta=_base(base))
    assert rel["resumo"]["carga_inicial"] == 0 and rel["resumo"]["novos_no_periodo"] == 1
    assert [i["id"] for i in rel["novos"][0]["itens"]] == ["novo"]
    assert "1 novo no período" in para_markdown(rel) and "Primeira coleta" not in para_markdown(rel)
    # sem base_em (dados antigos), nada muda: vale só a data de primeira_vez
    sem_base = montar(imoveis, meta={"gerado_em": AGORA.isoformat()})
    assert sem_base["resumo"]["novos_no_periodo"] == 3 and sem_base["resumo"]["carga_inicial"] == 0


def test_relatorio_da_base_ainda_separa_o_que_surgiu_depois():
    base = AGORA - timedelta(days=2)
    imoveis = [imovel("da-base", primeira_vez=base.date().isoformat()),
               imovel("novo", primeira_vez=AGORA.date().isoformat())]
    rel = montar(imoveis, meta=_base(base))
    assert rel["resumo"]["novos_no_periodo"] == 2 and rel["resumo"]["carga_inicial"] == 1


# ---------------------------------------------------------------------------
# data divergente entre anúncios do mesmo imóvel


def _com_outro_anuncio(ident="div", dias=30, outro=2):
    quando = (AGORA + timedelta(days=outro)).isoformat()
    return imovel(ident, dias=dias, outras_fontes=[
        {"fonte": "f", "url": "https://www.superbid.net/oferta/x", "proxima_data": quando, "lance_min": 700_000}])


def test_data_de_outro_anuncio_entra_nos_proximos_nos_alertas_e_nas_contagens():
    rel = montar([_com_outro_anuncio()], catalogo=[{"id": "div", "etapa": "interesse"}])
    (item,) = rel["proximos"]
    assert item["dias"] == 2 and item["proxima_data"].startswith("2027-02-09")
    assert item["data_alerta"] == item["data_divergente"]["data"] == "2027-01-12T12:00:00-03:00"
    r = rel["resumo"]
    assert (r["leiloes_7d"], r["acompanhados_com_leilao_3d"], r["acompanhados_com_leilao_14d"]) == (1, 1, 1)
    frase = ("outro anúncio do mesmo imóvel (Superbid) indica leilão em 12/01, antes da data principal "
             "de 09/02: confira no site do leiloeiro")
    assert any(a.startswith("Leilão pode ser em 2 dias: Sítio div") and frase in a for a in rel["alertas"])
    md = para_markdown(rel)
    assert "Atenção à data: outro anúncio do mesmo imóvel ([Superbid](https://www.superbid.net/oferta/x))" in md
    json.dumps(rel)


def test_sem_divergencia_o_item_segue_a_praca_principal():
    rel = montar([imovel("a", dias=5)], catalogo=[{"id": "a", "etapa": "interesse"}])
    (item,) = rel["proximos"]
    assert item["data_divergente"] is None and item["data_alerta"] == item["proxima_data"]
    assert "outro anúncio" not in para_markdown(rel)


def test_o_fim_do_texto_diz_de_quando_sao_as_contagens():
    md = para_markdown(montar([]))
    frase = 'Contagens de dias ("hoje", "amanhã", "em N dias") feitas a partir de 10/01/2027.'
    assert md.count(frase) == 1 and md.index(frase) > md.index("## Mudanças nos acompanhados")
    assert md.rstrip().splitlines()[-1].startswith(frase)


def _com_lance_menor(ident="a", **outro):
    div = {"lance_min": 700_000, "fonte": "Site Fictício", "url": "https://exemplo.invalid/b", "data": None, **outro}
    return imovel(ident, dias=40, lance_divergente=div)


def test_lance_menor_em_outro_anuncio_do_acompanhado():
    rel = montar([_com_lance_menor("a"), _com_lance_menor("b")], catalogo=[{"id": "a", "etapa": "interesse"}])
    (alerta,) = rel["alertas"]
    assert "outro anúncio do mesmo imóvel com lance mínimo menor: R$ 700.000" in alerta
    assert "[Site Fictício](https://exemplo.invalid/b)" in alerta and "R$ 750.000" in alerta
    assert para_markdown(rel).count("com lance mínimo menor") == 1
    json.dumps(rel)
    # sem interesse: ninguém acompanha, a data do outro já passou, não é menor
    assert montar([_com_lance_menor()])["alertas"] == []
    for outro in (dict(data="2027-01-09T10:00:00-03:00"), dict(lance_min=750_000), dict(lance_min=None)):
        assert montar([_com_lance_menor(**outro)], catalogo=[{"id": "a", "etapa": "interesse"}])["alertas"] == []


def test_anuncio_acompanhado_que_foi_reunido_a_outro_continua_acompanhado():
    unido = imovel("fica", dias=2, outras_fontes=[{"fonte": "f", "url": "https://exemplo.invalid/x", "id": "saiu"}])
    evento = {"quando": "2027-01-09T07:00:00-03:00", "id": "saiu", "tipo": "preco", "titulo": "Sítio", "de": 1, "para": 2}
    rel = montar([unido], mudancas=[evento], catalogo=[{"id": "saiu", "etapa": "interesse", "resumo": {"titulo": "Sítio"}}])
    assert [i["id"] for i in rel["proximos"] if i["acompanhado"]] == ["fica"]
    assert rel["resumo"]["acompanhados"] == 1 and not any("não aparece" in a for a in rel["alertas"])
    assert [e["id"] for e in rel["mudancas_acompanhados"]] == ["fica"]
    # acompanhando os dois, é um só e vale o acompanhamento do que ficou
    rel = montar([unido], catalogo=[{"id": "saiu", "etapa": "interesse"}, {"id": "fica", "etapa": "arrematado"}])
    assert rel["resumo"]["acompanhados"] == 1 and rel["alertas"] == []


def test_descartar_o_anuncio_absorvido_vale_para_o_registro_que_ficou():
    unido = imovel("fica", dias=2, outras_fontes=[{"fonte": "f", "url": "https://exemplo.invalid/x", "id": "saiu"}])
    assert [i["id"] for i in montar([unido])["proximos"]] == ["fica"]
    assert montar([unido], catalogo=[{"id": "saiu", "etapa": "descartado"}])["proximos"] == []
    rel = montar([unido], catalogo=[{"id": "saiu", "etapa": "descartado"}, {"id": "fica", "etapa": "interesse"}])
    assert [i["id"] for i in rel["proximos"]] == ["fica"]


def test_rotulos_dos_sinais_novos():
    rel = montar([imovel("a", dias=5, sinais=["indisponibilidade", "maior_area"])],
                 catalogo=[{"id": "a", "etapa": "interesse"}])
    assert "Atenção: indisponibilidade de bens, parte de área maior." in para_markdown(rel)


# ----- conferência nas páginas dos leiloeiros --------------------------------------------------------

def test_conferencia_oficial_entra_no_resumo_e_no_texto():
    meta = {"oficial": {"tentados": 169, "lidos": 152, "corrigidos": 3, "fechados": 1, "segundos": 80.3,
                        "nao_lidos": {"bloqueio": 15, "rede": 2}}}
    rel = montar([imovel("a")], meta=meta)
    assert rel["resumo"]["oficial"] == {"tentados": 169, "lidos": 152, "corrigidos": 3, "fechados": 1, "sem_acesso": False}
    md = para_markdown(rel)
    assert "- Páginas dos leiloeiros: 152 de 169 conferidas na última atualização (3 anúncios com dado corrigido, 1 fechado no site)" in md
    assert rel["alertas"] == []
    json.dumps(rel)


def test_leitura_interrompida_em_um_site_e_dita_na_linha_da_conferencia():
    meta = {"oficial": {"tentados": 166, "lidos": 136, "corrigidos": 28, "fechados": 0,
                        "nao_lidos": {"bloqueio": 15, "layout": 13, "rede": 2},
                        "interrompidos": {"superbid.net": "layout", "outro*site.test": "rede"}}}
    rel = montar([imovel("a")], meta=meta)
    assert rel["resumo"]["oficial"]["interrompidos"] == ["outrosite.test", "superbid.net"]
    md = para_markdown(rel)
    assert ("- Páginas dos leiloeiros: 136 de 166 conferidas na última atualização (28 anúncios com dado corrigido); "
            "a leitura de outrosite.test e superbid.net parou no meio e continua na próxima atualização") in md
    assert rel["alertas"] == []  # não é alerta: os dados continuam os da fonte ou os da conferência anterior
    json.dumps(rel)
    # Chave malformada não quebra nem aparece.
    for ruim in ("superbid.net", ["superbid.net"], {}, {"": "layout"}, None):
        rel = montar([imovel("a")], meta={"oficial": {"tentados": 5, "lidos": 4, "interrompidos": ruim}})
        assert "interrompidos" not in rel["resumo"]["oficial"] and "parou no meio" not in para_markdown(rel)


def test_sem_conferencia_oficial_o_relatorio_nao_muda():
    rel = montar([imovel("a")], meta={"oficial": {"tentados": 0, "lidos": 0}})
    assert "oficial" not in rel["resumo"] and "leiloeiros" not in para_markdown(rel)
    assert "oficial" not in montar([imovel("a")])["resumo"]


def test_sem_acesso_as_paginas_oficiais_e_dito_no_resumo():
    rel = montar([imovel("a")], meta={"oficial": {"tentados": 12, "lidos": 0, "sem_acesso": True}})
    assert "As páginas dos leiloeiros não puderam ser lidas nesta atualização" in para_markdown(rel)
    assert rel["resumo"]["oficial"]["sem_acesso"] is True


def test_leitura_suspeita_de_um_site_vira_alerta():
    meta = {"oficial": {"tentados": 40, "lidos": 30, "corrigidos": 0, "fechados": 0, "suspeitos": {"megaleiloes.com.br": 9}}}
    (alerta,) = montar([imovel("a")], meta=meta)["alertas"]
    assert "megaleiloes.com.br" in alerta and "9 anúncios" in alerta and "não foi usada" in alerta


def test_avisos_da_pagina_oficial_so_para_os_acompanhados():
    oficial = {"em": "2027-01-10T06:20:00-03:00", "site": "Leiloeiro", "lido": True,
               "avisos": ["O valor lido no site difere muito do anunciado. Confira no site."]}
    sumiu = {"em": "2027-01-10T06:20:00-03:00", "site": "Leiloeiro", "lido": False, "motivo": "nao_encontrada"}
    bloqueado = {"em": "2027-01-10T06:20:00-03:00", "site": "Leiloeiro", "lido": False, "motivo": "bloqueio"}
    imoveis = [imovel("a", oficial=oficial), imovel("b", oficial=sumiu), imovel("c", oficial=bloqueado),
               imovel("d", oficial=oficial)]
    rel = montar(imoveis, catalogo=[{"id": "a"}, {"id": "b"}, {"id": "c"}])
    texto = "\n".join(rel["alertas"])
    assert "Sítio a (Atibaia): O valor lido no site difere muito do anunciado." in texto
    assert "A página do lote não foi encontrada no site do leiloeiro: Sítio b (Atibaia)." in texto
    assert "Sítio c" not in texto and "Sítio d" not in texto
