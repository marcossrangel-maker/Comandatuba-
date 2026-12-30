"""tools/rotina.py: a rodada automática, sempre em pastas temporárias e sem rede."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

_CAMINHO = Path(__file__).resolve().parents[2] / "tools" / "rotina.py"
_spec = importlib.util.spec_from_file_location("rotina", _CAMINHO)
rotina = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rotina)

BRT = rotina.BRT
AGORA = dt.datetime(2026, 12, 31, 6, 20, tzinfo=BRT)  # quinta-feira


def despejo(pasta: Path, nome: str, docs: dict[str, dict], versao: int = 3) -> str:
    """Arquivo no formato de db_list com as_file: um documento por linha."""
    arquivo = pasta / f"{nome}.txt"
    arquivo.write_text("".join(json.dumps({"id": i, "data": d, "version": versao, "updatedAt": "2026-12-30T10:00:00Z"},
                                          ensure_ascii=False) + "\n" for i, d in docs.items()), "utf-8")
    return str(arquivo)


@pytest.fixture()
def base(tmp_path: Path) -> Path:
    """Pasta de trabalho com uma base fictícia marcada como real (só assim ela pode ir ao banco)."""
    trabalho = tmp_path / "t"
    r = rotina._garimpo("exemplo", "--dados", str(trabalho / "data"), "--quantidade", "40",
                        "--agora", "2026-12-28T06:00:00-03:00")
    assert r.returncode == 0, r.stderr
    meta = json.loads((trabalho / "data" / "meta.json").read_text("utf-8"))
    meta.update(exemplo=False, base_em="2026-12-01T06:00:00-03:00")
    (trabalho / "data" / "meta.json").write_text(json.dumps(meta), "utf-8")
    return trabalho


def fechar(trabalho: Path, capsys, *extra: str, despejos: dict | None = None) -> dict:
    (trabalho / "rotina.json").write_text(json.dumps({"despejos": despejos or {}, "agora": rotina._iso(AGORA)}), "utf-8")
    codigo = rotina.main(["fechar", "--trabalho", str(trabalho), "--sem-rede", *extra])
    saida = json.loads(capsys.readouterr().out)
    assert (codigo == 0) == saida["ok"]
    return saida


def caminhos(saida: dict) -> list[list[str]]:
    return [[op["path"] for op in chamada] for chamada in saida["gravar"]]


def test_fechar_no_dia_de_relatorio_grava_coleta_widget_relatorio_e_ficha(base, capsys):
    saida = fechar(base, capsys, "--gatilho", "trig_abc123")
    grupos = caminhos(saida)
    assert grupos[0][-1] == "dados/meta" and "dados/imoveis-000" in grupos[0]
    assert grupos[-1] == ["dados/widget", "relatorios/2026-12-31", "config/rotina"]
    assert all("ifVersion" not in op for chamada in saida["gravar"] for op in chamada)  # banco vazio
    assert saida["notificar"]["titulo"] == "Garimpo Rural: relatório de quinta"
    assert "\u2014" not in json.dumps(saida, ensure_ascii=False)
    widget = json.loads((base / "banco" / "doc-widget.json").read_text("utf-8"))
    assert widget["versao"] == widget["widget"]["coleta"] == "2026-12-31T09:20:00Z"
    assert len(widget["widget"]["dias"]) == 15 and len(widget["widget"]["itens"]) <= 30
    rel = json.loads((base / "banco" / "doc-relatorio.json").read_text("utf-8"))
    assert rel["exemplo"] is False and isinstance(rel["texto"], str) and rel["resumo"]["abertos"] > 0
    ficha = json.loads((base / "banco" / "doc-rotina.json").read_text("utf-8"))
    assert ficha["coleta"] == ficha["dd"] == "trig_abc123" and ficha["atualizado_em"].startswith("2026-12-31T06:20")


def test_fora_do_dia_nao_ha_relatorio_e_a_ficha_igual_nao_e_regravada(base, tmp_path, capsys):
    config = despejo(tmp_path, "config", {"rotina": {"coleta": "trig_abc123", "dd": "trig_abc123", "agenda": rotina.AGENDA},
                                           "app": {"visto_ate": "2026-12-29T20:00:00-03:00"}})
    saida = fechar(base, capsys, "--gatilho", "trig_abc123", "--agora", "2026-12-30T06:20:00-03:00",
                   despejos={"config": config})
    assert caminhos(saida)[-1] == ["dados/widget"]
    assert saida["notificar"] is None and "relatório do período" not in saida["resumo"]


def test_relatorio_do_dia_nao_e_refeito_e_os_antigos_saem(base, tmp_path, capsys):
    antigos = {f"2026-{m:02d}-{d:02d}": {"gerado_em": f"2026-{m:02d}-{d:02d}T06:20:00-03:00"}
               for m in (9, 10, 11) for d in range(1, 11)}
    relatorios = despejo(tmp_path, "relatorios", {**antigos, "2026-12-31": {"gerado_em": "2026-12-31T06:00:00-03:00"}})
    saida = fechar(base, capsys, despejos={"relatorios": relatorios})
    assert all(p != "relatorios/2026-12-31" for grupo in caminhos(saida) for p in grupo)
    forcado = fechar(base, capsys, "--relatorio", "sim", despejos={"relatorios": relatorios})
    op = next(op for chamada in forcado["gravar"] for op in chamada if op["path"] == "relatorios/2026-12-31")
    assert op["ifVersion"] == 3
    assert [a["path"] for a in forcado["apagar"]] == ["relatorios/2026-09-01"]  # 31 guardados, ficam 30


def test_pedidos_de_due_diligence_viram_resultado_e_mudam_de_situacao(base, tmp_path, capsys):
    imoveis = json.loads((base / "data" / "imoveis.json").read_text("utf-8"))
    ident = imoveis[0]["id"]
    pedidos = despejo(tmp_path, "pedidos", {
        ident: {"id": ident, "status": "pendente", "pedido_em": "2026-12-30T10:00:00-03:00", "nivel": "aprofundada"},
        "nao-existe-1": {"id": "nao-existe-1", "status": "pendente"},
        "ja-feito": {"id": "ja-feito", "status": "concluida"},
        "com espaço": {"id": "com espaço", "status": "pendente"},  # id fora do padrão: ignorado
    })
    saida = fechar(base, capsys, "--agora", "2026-12-30T06:20:00-03:00", despejos={"pedidos": pedidos})
    grupos = caminhos(saida)
    assert f"dd/{ident}" in grupos[-2] and sorted(grupos[-1]) == sorted([f"dd_pedidos/{ident}", "dd_pedidos/nao-existe-1"])
    mesclas = {op["path"]: (op, json.loads(Path(op["file_path"]).read_text("utf-8"))) for op in saida["gravar"][-1]}
    op, conteudo = mesclas[f"dd_pedidos/{ident}"]
    assert op["op"] == "merge" and op["ifVersion"] == 3 and conteudo["status"] == "em_andamento"
    assert mesclas["dd_pedidos/nao-existe-1"][1]["status"] == "erro"
    assert saida["dd_aprofundadas"] == [ident]
    resultado = json.loads((base / "dd" / f"{ident}.json").read_text("utf-8"))
    assert resultado["id"] == ident and resultado["parecer"]["semaforo"] in {"verde", "amarelo", "vermelho"}


def _mesclas(saida: dict) -> dict[str, dict]:
    return {op["path"]: json.loads(Path(op["file_path"]).read_text("utf-8"))
            for chamada in saida["gravar"] for op in chamada if op["path"].startswith("dd_pedidos/")}


def test_analise_aprofundada_uma_por_rodada_e_as_outras_esperam_a_vez(base, tmp_path, capsys):
    """A sessão só faz uma análise aprofundada por rodada: as outras continuam na fila, sem se perder."""
    imoveis = json.loads((base / "data" / "imoveis.json").read_text("utf-8"))
    a, b, c = (i["id"] for i in imoveis[:3])
    aprofundado = {"status": "pendente", "nivel": "aprofundada"}
    pedidos = {
        b: {**aprofundado, "id": b, "pedido_em": "2026-12-30T11:00:00-03:00"},
        a: {**aprofundado, "id": a, "pedido_em": "2026-12-30T10:00:00-03:00"},
    }
    saida = fechar(base, capsys, despejos={"pedidos": despejo(tmp_path, "pedidos", pedidos)})
    agora = rotina._iso(AGORA)
    assert saida["dd_aprofundadas"] == [a], "só o pedido mais antigo vai para a sessão"
    mesclas = _mesclas(saida)
    assert mesclas[f"dd_pedidos/{a}"] == {"status": "em_andamento", "atualizado_em": agora, "aprofundada_rodadas": 1,
                                         "aprofundada_na_fila": False, "aprofundada_vez_em": agora}
    assert mesclas[f"dd_pedidos/{b}"] == {"status": "em_andamento", "atualizado_em": agora, "aprofundada_rodadas": 0,
                                         "aprofundada_na_fila": True}
    gravados = [op["path"] for chamada in saida["gravar"] for op in chamada]
    assert f"dd/{a}" in gravados and f"dd/{b}" in gravados, "os dois já recebem o parecer automático"

    # 7 minutos depois o app dispara outra rodada por causa de um pedido novo: a sessão anterior ainda trabalha em `a`
    depois = {a: {**pedidos[a], **mesclas[f"dd_pedidos/{a}"]}, b: {**pedidos[b], **mesclas[f"dd_pedidos/{b}"]},
              c: {"id": c, "status": "pendente", "pedido_em": "2026-12-31T06:26:00-03:00"}}
    saida = fechar(base, capsys, "--agora", "2026-12-31T06:27:00-03:00", despejos={"pedidos": despejo(tmp_path, "p2", depois)})
    assert saida["dd_aprofundadas"] == [b], "quem esperava a vez entra; o que está com outra sessão não é refeito"
    mesclas = _mesclas(saida)
    assert sorted(mesclas) == sorted([f"dd_pedidos/{b}", f"dd_pedidos/{c}"]), "o pedido em análise por outra sessão não é tocado"
    assert mesclas[f"dd_pedidos/{b}"]["aprofundada_rodadas"] == 1 and mesclas[f"dd_pedidos/{b}"]["aprofundada_na_fila"] is False
    assert mesclas[f"dd_pedidos/{c}"]["status"] == "concluida"

    # passada a carência sem conclusão, o pedido volta a ser entregue, e a contagem sobe
    tarde = rotina._iso(AGORA + rotina.CARENCIA_APROFUNDADA)
    saida = fechar(base, capsys, "--agora", tarde, despejos={"pedidos": despejo(tmp_path, "p3", {a: depois[a]})})
    assert saida["dd_aprofundadas"] == [a] and _mesclas(saida)[f"dd_pedidos/{a}"]["aprofundada_rodadas"] == 2
    cedo = rotina._iso(AGORA + rotina.CARENCIA_APROFUNDADA - dt.timedelta(minutes=1))
    saida = fechar(base, capsys, "--agora", cedo, despejos={"pedidos": despejo(tmp_path, "p4", {a: depois[a]})})
    assert saida["dd_aprofundadas"] == [] and _mesclas(saida) == {}


def test_fila_da_analise_aprofundada_ordem_limites_e_dados_estranhos(tmp_path):
    agora = AGORA
    velho = rotina._iso(agora - dt.timedelta(days=1))
    novo = rotina._iso(agora - dt.timedelta(minutes=5))
    esp = {"status": "em_andamento", "nivel": "aprofundada"}
    pedidos = {
        "esp-na-fila-2": {**esp, "aprofundada_na_fila": True, "pedido_em": "2026-12-29T10:00:00-03:00"},
        "esp-na-fila-1": {**esp, "aprofundada_na_fila": True, "pedido_em": "2026-12-28T10:00:00-03:00"},
        "com-outra-sessao": {**esp, "aprofundada_na_fila": False, "aprofundada_vez_em": novo, "pedido_em": "2026-12-20T10:00:00-03:00"},
        "antigo-recente": {**esp, "atualizado_em": novo, "pedido_em": "2026-12-21T10:00:00-03:00"},  # sem os campos novos
        "automatico-em-andamento": {"status": "em_andamento", "nivel": "automatica"},
        "feito": {"status": "concluida", "nivel": "aprofundada"},
        "com espaço": {"status": "pendente"},
    }
    pedidos.update({f"novo-{n}": {"status": "pendente", "pedido_em": f"2026-12-30T1{n}:00:00-03:00"} for n in range(rotina.MAX_DD + 2)})
    fila = [i for i, _ in rotina._fila_de_dd(rotina._docs(despejo(tmp_path, "fila", pedidos)), agora)]
    assert fila == ["esp-na-fila-1"] + [f"novo-{n}" for n in range(rotina.MAX_DD)], "um só em espera, e o limite vale para os novos"

    # pedido entregue há muito tempo, ou sem data legível, volta à fila; o recente não
    for campos, entra in (({"aprofundada_vez_em": velho}, True), ({"atualizado_em": velho}, True), ({}, True),
                          ({"aprofundada_vez_em": "ontem"}, True), ({"aprofundada_vez_em": novo}, False),
                          ({"aprofundada_vez_em": novo, "aprofundada_na_fila": True}, True)):
        assert rotina._espera_a_vez({**esp, **campos}, agora) is entra, campos
    assert rotina._espera_a_vez({"status": "pendente", "nivel": "aprofundada"}, agora) is False

    for valor, certo in ((2, 2), (2.0, 2), ("tres", 0), ([1], 0), (None, 0), (True, 0), (-1, 0), (float("inf"), 0), (float("nan"), 0)):
        assert rotina._rodadas({"aprofundada_rodadas": valor}) == certo, valor

    feita = {"nivel": "aprofundada", "memorando_md": "Texto.", "gerado_em": "2026-12-30T12:00:00-03:00"}
    assert rotina._aprofundada_deste_pedido(feita, {"pedido_em": "2026-12-30T10:00:00-03:00"}) is True
    assert rotina._aprofundada_deste_pedido(feita, {"pedido_em": "2026-12-30T13:00:00-03:00"}) is False, "análise de pedido anterior"
    assert rotina._aprofundada_deste_pedido(feita, {}) is True
    assert rotina._aprofundada_deste_pedido({**feita, "gerado_em": None}, {"pedido_em": "2026-12-30T10:00:00-03:00"}) is False
    assert rotina._aprofundada_deste_pedido({**feita, "nivel": "automatica"}, {}) is False
    assert rotina._aprofundada_deste_pedido({**feita, "memorando_md": ""}, {}) is False


def test_analise_aprofundada_que_nao_sai_fecha_com_o_parecer_automatico(base, tmp_path, capsys):
    imoveis = json.loads((base / "data" / "imoveis.json").read_text("utf-8"))
    a, b, c = (i["id"] for i in imoveis[:3])
    velho = "2026-12-29T06:20:00-03:00"
    esp = {"status": "em_andamento", "nivel": "aprofundada", "aprofundada_na_fila": False, "aprofundada_vez_em": velho}
    # `a` já foi entregue três vezes sem conclusão: fecha com o parecer automático
    pedidos = {a: {**esp, "id": a, "pedido_em": "2026-12-27T10:00:00-03:00", "aprofundada_rodadas": rotina.MAX_RODADAS_APROFUNDADA}}
    saida = fechar(base, capsys, despejos={"pedidos": despejo(tmp_path, "pedidos", pedidos)})
    assert saida["dd_aprofundadas"] == [] and _mesclas(saida)[f"dd_pedidos/{a}"]["status"] == "concluida"
    parecer = json.loads((base / "dd" / f"{a}.json").read_text("utf-8"))
    assert any("não pôde ser concluída em 3 tentativas" in x for x in parecer["limites"])
    assert "\u2014" not in json.dumps(parecer, ensure_ascii=False)

    # a análise aprofundada de `b` já estava gravada: só faltou fechar o pedido, e o resultado não é trocado
    pedidos = {b: {**esp, "id": b, "pedido_em": "2026-12-28T10:00:00-03:00", "aprofundada_rodadas": 1}}
    feitas = {b: {"id": b, "nivel": "aprofundada", "memorando_md": "Texto do memorando.", "gerado_em": "2026-12-29T06:40:00-03:00"}}
    saida = fechar(base, capsys, despejos={"pedidos": despejo(tmp_path, "p2", pedidos), "dd": despejo(tmp_path, "dd2", feitas)})
    gravados = [op["path"] for chamada in saida["gravar"] for op in chamada]
    assert saida["dd_aprofundadas"] == [] and f"dd/{b}" not in gravados
    assert _mesclas(saida)[f"dd_pedidos/{b}"] == {"status": "concluida", "atualizado_em": rotina._iso(AGORA)}

    # análise aprofundada de um pedido ANTERIOR (o pedido foi refeito depois): não serve, o pedido volta para a sessão
    pedidos = {c: {**esp, "id": c, "pedido_em": "2026-12-28T10:00:00-03:00", "aprofundada_rodadas": "tres"}}
    feitas = {c: {"id": c, "nivel": "aprofundada", "memorando_md": "Texto antigo.", "gerado_em": "2026-11-01T06:40:00-03:00"}}
    saida = fechar(base, capsys, despejos={"pedidos": despejo(tmp_path, "p3", pedidos), "dd": despejo(tmp_path, "dd3", feitas)})
    assert saida["ok"] and saida["dd_aprofundadas"] == [c]
    assert _mesclas(saida)[f"dd_pedidos/{c}"]["aprofundada_rodadas"] == 1, "contador estragado conta como zero"


def test_pedido_de_anuncio_reunido_a_outro_e_atendido_e_vai_inteiro_para_a_analise(base, tmp_path, capsys):
    caminho = base / "data" / "imoveis.json"
    imoveis = json.loads(caminho.read_text("utf-8"))
    fica = next(i for i in imoveis if i.get("modalidade") == "judicial")
    fica.update(processo=None, ramo=None, tribunal=None, docs=[],
                outras_fontes=[{"id": "saiu-1", "fonte": "f", "url": "https://exemplo.invalid/x"}])
    caminho.write_text(json.dumps(imoveis, ensure_ascii=False), "utf-8")
    pedido = {"id": "saiu-1", "status": "pendente", "nivel": "automatica", "obs": "ver a estrada", "anexos": [],
              "processo_informado": "0010456-74.2023.8.26.0140"}
    saida = fechar(base, capsys, "--agora", "2026-12-30T06:20:00-03:00",
                   despejos={"pedidos": despejo(tmp_path, "pedidos", {"saiu-1": pedido})})
    assert "dd/saiu-1" in caminhos(saida)[-2]
    assert json.loads((base / "dd" / "saiu-1.pedido.json").read_text("utf-8")) == pedido
    assert json.loads((base / "banco" / "mescla-pedido-saiu-1.json").read_text("utf-8"))["status"] == "concluida"
    resultado = json.loads((base / "dd" / "saiu-1.json").read_text("utf-8"))
    assert resultado["id"] == "saiu-1" and resultado["fatos"]["processo"] == pedido["processo_informado"]
    assert "informado por quem pediu" in resultado["fatos"]["processo_origem"]


def test_contar_novos_respeita_o_descarte_de_anuncio_reunido(base):
    imoveis = [i for i in json.loads((base / "data" / "imoveis.json").read_text("utf-8")) if i.get("status") == "aberto"]
    agora = dt.datetime(2026, 12, 28, 6, 0, tzinfo=BRT)
    for i in imoveis:
        i["primeira_vez"] = "2026-12-20T18:00:00-03:00"
    desde = dt.datetime(2026, 12, 20, 12, 0, tzinfo=BRT)
    alvo = next(i for i in imoveis if rotina.contar_novos([i], [], [], desde, agora))
    alvo["outras_fontes"] = [{"id": "saiu-1"}]
    descarte = {"id": "saiu-1", "etapa": "descartado"}
    assert rotina.contar_novos([alvo], [], [descarte], desde, agora) == 0
    assert rotina.contar_novos([alvo], [], [descarte, {"id": alvo["id"], "etapa": "interesse"}], desde, agora) == 1


def test_contar_novos_segue_o_instante_do_que_ja_foi_visto(base):
    imoveis = [i for i in json.loads((base / "data" / "imoveis.json").read_text("utf-8")) if i.get("status") == "aberto"]
    agora = dt.datetime(2026, 12, 28, 6, 0, tzinfo=BRT)
    visto = dt.datetime(2026, 12, 20, 12, 0, tzinfo=BRT)
    for n, i in enumerate(imoveis):
        i["primeira_vez"] = "2026-12-20T18:00:00-03:00" if n < 4 else "2026-12-20T06:00:00-03:00"
    todos = rotina.contar_novos(imoveis, [], [], visto, agora)
    assert 0 < todos <= 4  # mesmo dia, mas só os vistos depois do instante contam
    quem = [i for i in imoveis[:4] if rotina.contar_novos([i], [], [], visto, agora)]
    descartado = [{"id": quem[0]["id"], "etapa": "descartado"}]
    assert rotina.contar_novos(imoveis, [], descartado, visto, agora) == todos - 1
    sem_aviso = [{"id": "b1", "nome": "Tudo", "ativo": True, "notificar": False}]
    assert rotina.contar_novos(imoveis, sem_aviso, [], visto, agora) == 0


def test_avisos():
    rel = {"resumo": {"abertos": 172, "carga_inicial": 172, "novos_nas_buscas": 111, "leiloes_14d": 31, "acompanhados": 0}}
    assert rotina.aviso_do_relatorio(rel, "segunda") == {
        "titulo": "Garimpo Rural: relatório de segunda",
        "texto": "Primeira coleta: 172 anúncios abertos, 111 no filtro padrão; 31 leilões nos próximos 14 dias. O relatório está no app.",
    }
    rel["resumo"]["buscas_ativas"] = 2
    assert rotina.aviso_do_relatorio(rel, "segunda")["texto"].startswith("Primeira coleta: 172 anúncios abertos, 111 nas suas buscas;")
    sem_busca = {"resumo": {"novos_para_notificar": 3, "leiloes_14d": 0, "buscas_ativas": 0}}
    assert rotina.aviso_do_relatorio(sem_busca, "quinta")["texto"].startswith("3 achados novos no filtro padrão;")
    rel = {"resumo": {"novos_para_notificar": 1, "leiloes_14d": 1, "acompanhados": 2, "acompanhados_com_leilao_7d": 1,
                      "buscas_ativas": 1, "fontes_com_erro": ["caixa"]}}
    assert rotina.aviso_do_relatorio(rel, "quinta")["texto"] == (
        "1 achado novo nas suas buscas; 1 leilão nos próximos 14 dias; 1 imóvel que você acompanha com leilão em 7 dias; "
        "1 fonte com falha na coleta. O relatório está no app.")
    perto = {"proximos": [{"acompanhado": True, "dias": 1, "municipio": "Atibaia"}, {"acompanhado": True, "dias": 9, "municipio": "Itu"},
                          {"acompanhado": False, "dias": 0, "municipio": "Jarinu"}]}
    assert rotina.aviso_de_leilao(perto)["texto"] == "1 imóvel que você acompanha tem leilão em até 3 dias: Atibaia (amanhã)."
    assert rotina.aviso_de_leilao({"proximos": []}) is None

    agora = dt.datetime(2026, 12, 30, 6, 17, tzinfo=rotina.BRT)
    mudou = {"mudancas_acompanhados": [
        {"quando": "2026-12-30T06:15:00-03:00", "id": "a", "tipo": "preco", "municipio": "Atibaia"},
        {"quando": "2026-12-29T06:20:00-03:00", "id": "b", "tipo": "removido", "municipio": "Itu"},
        {"quando": "2026-12-27T06:20:00-03:00", "id": "c", "tipo": "data", "municipio": "Jarinu"},  # já avisada
        {"quando": "lixo", "id": "d", "tipo": "status"},
    ]}
    assert rotina.aviso_de_mudanca(mudou, agora) == {
        "titulo": "Garimpo Rural: mudança em imóvel que você acompanha",
        "texto": "2 mudanças nos imóveis que você acompanha: Atibaia (preço), Itu (saiu do site). Veja em Novidades.",
    }
    assert rotina.aviso_de_mudanca({"mudancas_acompanhados": mudou["mudancas_acompanhados"][2:]}, agora) is None
    juntos = rotina.aviso_do_dia({**perto, **mudou}, agora)
    assert juntos["titulo"] == "Garimpo Rural: leilão próximo"
    assert juntos["texto"].startswith("1 imóvel que você acompanha tem leilão em até 3 dias: Atibaia (amanhã). 2 mudanças")
    assert rotina.aviso_do_dia({"proximos": []}, agora) is None
    assert rotina.aviso_do_dia(mudou, agora)["titulo"] == "Garimpo Rural: mudança em imóvel que você acompanha"


def test_preparar_recusa_queda_suspeita_e_falha_de_coleta(tmp_path, capsys, monkeypatch):
    trabalho = tmp_path / "t"
    abertos = [{"id": f"x{n}", "status": "aberto"} for n in range(30)]
    banco = despejo(tmp_path, "dados", {
        "meta": {"versao": "v1", "partes": 1, "total": 30, "meta": {"gerado_em": "2026-12-29T06:00:00-03:00"}},
        "imoveis-000": {"versao": "v1", "parte": 0, "partes": 1, "imoveis": abertos},
    })
    sobra = {"n": 5, "codigo": 0}
    coletas = []

    def falso(*args):
        if args[0] == "coletar":
            coletas.append(args)
        if args[0] == "coletar" and sobra["codigo"] == 0:
            dados = Path(args[args.index("--dados") + 1])
            (dados / "imoveis.json").write_text(json.dumps(abertos[: sobra["n"]]), "utf-8")
            meta = {"total": sobra["n"], "fontes": [{"id": "caixa", "ok": False}]}
            if "--paginas-oficiais" in args:
                meta["oficial"] = {"tentados": sobra["n"], "lidos": 0, "sem_acesso": True}
            (dados / "meta.json").write_text(json.dumps(meta), "utf-8")
        return subprocess.CompletedProcess(args, sobra["codigo"] if args[0] == "coletar" else 0, "", "fonte fora do ar")

    monkeypatch.setattr(rotina, "_garimpo", falso)
    argumentos = ["preparar", "--trabalho", str(trabalho), "--dados", banco, "--agora", "2026-12-30T06:20:00-03:00"]
    assert rotina.main(argumentos) == 1
    saida = json.loads(capsys.readouterr().out)
    assert saida["ok"] is False and "de 30 para 5" in saida["erro"] and not (trabalho / "rotina.json").exists()

    sobra["n"] = 28
    assert rotina.main(argumentos) == 0
    saida = json.loads(capsys.readouterr().out)
    assert saida["coleta"] == {"imoveis": 28, "abertos": 28, "abertos_antes": 30, "primeira_coleta": False,
                               "fontes_com_erro": ["caixa"],
                               "paginas_oficiais": {"tentados": 28, "lidos": 0, "sem_acesso": True}}
    assert saida["folhas"] == [] and json.loads((trabalho / "rotina.json").read_text("utf-8"))["despejos"]["dados"] == banco
    # a conferência nas páginas dos leiloeiros faz parte da coleta, a menos que seja dispensada
    assert coletas[-1][-3:] == ("--paginas-oficiais", "--oficial-segundos", "240.0")
    assert rotina.main([*argumentos, "--sem-paginas-oficiais"]) == 0
    assert "--paginas-oficiais" not in coletas[-1]
    assert json.loads(capsys.readouterr().out)["coleta"]["paginas_oficiais"] is None

    sobra["codigo"] = 2
    assert rotina.main(argumentos) == 1
    assert "a coleta falhou" in json.loads(capsys.readouterr().out)["erro"]


def test_aviso_de_leilao_diz_quando_a_data_e_de_outro_anuncio():
    rel = {"proximos": [{"acompanhado": True, "dias": 1, "municipio": "Atibaia",
                         "data_divergente": {"data": "2026-12-31T10:00:00-03:00"}}]}
    assert rotina.aviso_de_leilao(rel)["texto"] == (
        "1 imóvel que você acompanha tem leilão em até 3 dias: Atibaia (amanhã, data de outro anúncio do mesmo "
        "imóvel). Há data diferente entre os anúncios: confira no site do leiloeiro.")
