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
