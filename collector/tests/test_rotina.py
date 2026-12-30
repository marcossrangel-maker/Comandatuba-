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
        "1 achado novo nas suas buscas; 1 leilão nos próximos 14 dias; 1 lote acompanhado com leilão em 7 dias; "
        "1 fonte com falha na coleta. O relatório está no app.")
    perto = {"proximos": [{"acompanhado": True, "dias": 1, "municipio": "Atibaia"}, {"acompanhado": True, "dias": 9, "municipio": "Itu"},
                          {"acompanhado": False, "dias": 0, "municipio": "Jarinu"}]}
    assert rotina.aviso_de_leilao(perto)["texto"] == "1 lote que você acompanha tem leilão em até 3 dias: Atibaia (amanhã)."
    assert rotina.aviso_de_leilao({"proximos": []}) is None

    agora = dt.datetime(2026, 12, 30, 6, 17, tzinfo=rotina.BRT)
    mudou = {"mudancas_acompanhados": [
        {"quando": "2026-12-30T06:15:00-03:00", "id": "a", "tipo": "preco", "municipio": "Atibaia"},
        {"quando": "2026-12-29T06:20:00-03:00", "id": "b", "tipo": "removido", "municipio": "Itu"},
        {"quando": "2026-12-27T06:20:00-03:00", "id": "c", "tipo": "data", "municipio": "Jarinu"},  # já avisada
        {"quando": "lixo", "id": "d", "tipo": "status"},
    ]}
    assert rotina.aviso_de_mudanca(mudou, agora) == {
        "titulo": "Garimpo Rural: mudança em lote acompanhado",
        "texto": "2 mudanças nos lotes que você acompanha: Atibaia (preço), Itu (saiu do site). Veja em Novidades.",
    }
    assert rotina.aviso_de_mudanca({"mudancas_acompanhados": mudou["mudancas_acompanhados"][2:]}, agora) is None
    juntos = rotina.aviso_do_dia({**perto, **mudou}, agora)
    assert juntos["titulo"] == "Garimpo Rural: leilão próximo"
    assert juntos["texto"].startswith("1 lote que você acompanha tem leilão em até 3 dias: Atibaia (amanhã). 2 mudanças")
    assert rotina.aviso_do_dia({"proximos": []}, agora) is None
    assert rotina.aviso_do_dia(mudou, agora)["titulo"] == "Garimpo Rural: mudança em lote acompanhado"


def test_preparar_recusa_queda_suspeita_e_falha_de_coleta(tmp_path, capsys, monkeypatch):
    trabalho = tmp_path / "t"
    abertos = [{"id": f"x{n}", "status": "aberto"} for n in range(30)]
    banco = despejo(tmp_path, "dados", {
        "meta": {"versao": "v1", "partes": 1, "total": 30, "meta": {"gerado_em": "2026-12-29T06:00:00-03:00"}},
        "imoveis-000": {"versao": "v1", "parte": 0, "partes": 1, "imoveis": abertos},
    })
    sobra = {"n": 5, "codigo": 0}

    def falso(*args):
        if args[0] == "coletar" and sobra["codigo"] == 0:
            dados = Path(args[args.index("--dados") + 1])
            (dados / "imoveis.json").write_text(json.dumps(abertos[: sobra["n"]]), "utf-8")
            (dados / "meta.json").write_text(json.dumps({"total": sobra["n"], "fontes": [{"id": "caixa", "ok": False}]}), "utf-8")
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
                               "fontes_com_erro": ["caixa"]}
    assert saida["folhas"] == [] and json.loads((trabalho / "rotina.json").read_text("utf-8"))["despejos"]["dados"] == banco

    sobra["codigo"] = 2
    assert rotina.main(argumentos) == 1
    assert "a coleta falhou" in json.loads(capsys.readouterr().out)["erro"]


def test_aviso_de_leilao_diz_quando_a_data_e_de_outro_anuncio():
    rel = {"proximos": [{"acompanhado": True, "dias": 1, "municipio": "Atibaia",
                         "data_divergente": {"data": "2026-12-31T10:00:00-03:00"}}]}
    assert rotina.aviso_de_leilao(rel)["texto"] == (
        "1 lote que você acompanha tem leilão em até 3 dias: Atibaia (amanhã, data de outro anúncio do mesmo "
        "imóvel). Há data diferente entre os anúncios: confira no site do leiloeiro.")
