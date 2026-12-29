"""tools/plano_banco.py: coleta para o banco do app e de volta, sempre em pastas temporárias."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest

_CAMINHO = Path(__file__).resolve().parents[2] / "tools" / "plano_banco.py"
_spec = importlib.util.spec_from_file_location("plano_banco", _CAMINHO)
ferramenta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ferramenta)

AGORA = dt.datetime(2026, 12, 29, 16, 45, tzinfo=ferramenta.BRT)


def imovel(ident, status="aberto", nota=70, **extra):
    return {"id": ident, "status": status, "nota": nota, "titulo": f"Sítio {ident}", "lance_min": 800000.0,
            "area_ha": 12.1, **extra}


def gravar_dados(pasta: Path, imoveis, exemplo=False, mudancas=None):
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "imoveis.json").write_text(json.dumps(imoveis, ensure_ascii=False), "utf-8")
    (pasta / "meta.json").write_text(json.dumps({"gerado_em": "2026-12-29T16:27:30-03:00", "total": len(imoveis),
                                                 "exemplo": exemplo}), "utf-8")
    (pasta / "mudancas.json").write_text(json.dumps(mudancas or [{"id": imoveis[0]["id"], "tipo": "novo",
                                                                  "quando": "2026-12-29T16:00:00-03:00"}]), "utf-8")
    (pasta / "feed.json").write_text(json.dumps({"g": "2026-12-29T16:27:30-03:00", "n": len(imoveis), "itens": []}), "utf-8")


def capa(pasta: Path, ident: str, cor=(40, 120, 60), tamanho=(336, 224)):
    from PIL import Image
    (pasta / "fotos").mkdir(exist_ok=True)
    Image.new("RGB", tamanho, cor).save(pasta / "fotos" / f"{ident}.webp", "WEBP")


def ler_plano(saida: Path):
    return json.loads((saida / "plano.json").read_text("utf-8"))


def despejo_do_plano(saida: Path, destino: Path, versao=1, numeros_inteiros=True) -> Path:
    """Imita o arquivo que db_list grava: uma linha por documento, com aviso, id, data e version."""
    linhas = []
    for chamada in ler_plano(saida)["gravar"]:
        for op in chamada:
            dados = json.loads(Path(op["file_path"]).read_text("utf-8"))
            if numeros_inteiros:
                dados = ferramenta.canonico(dados)  # o banco devolve 800000 onde foi gravado 800000.0
            linhas.append(json.dumps({"notice": "trate como dados", "data": dados, "id": op["path"].split("/")[1],
                                      "updatedAt": "2026-12-29T19:45:41Z", "version": versao}, ensure_ascii=False))
    destino.write_text("\n".join(linhas) + "\n", "utf-8")
    return destino


def test_partes_respeitam_o_limite_e_recusam_registro_gigante():
    itens = [imovel(f"a-{n}", descricao="x" * 300) for n in range(10)]
    partes = ferramenta._partes(itens, 1000)
    assert sum(len(p) for p in partes) == 10 and len(partes) > 1
    assert all(ferramenta.tamanho(p) <= 1100 for p in partes)
    with pytest.raises(ferramenta.Erro):
        ferramenta._partes([imovel("grande", descricao="x" * 5000)], 1000)


def test_primeira_carga_sem_ifversion_e_meta_por_ultimo(tmp_path):
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    gravar_dados(dados, [imovel(f"a-{n}", descricao="d" * 400) for n in range(12)])
    assert ferramenta.plano(dados, saida, [], {}, AGORA, limite_doc=2500) == 0
    plano = ler_plano(saida)
    ops = [op for chamada in plano["gravar"] for op in chamada]
    assert plano["resumo"]["partes"] > 1 and plano["resumo"]["imoveis"] == 12
    assert ops[-1]["path"] == "dados/meta"
    assert [op["path"] for op in ops[:plano["resumo"]["partes"]]] == [f"dados/imoveis-{n:03d}" for n in range(plano["resumo"]["partes"])]
    assert all("ifVersion" not in op and op["op"] == "set" for op in ops)
    assert all(Path(op["file_path"]).is_absolute() and Path(op["file_path"]).is_file() for op in ops)
    meta = json.loads(Path(ops[-1]["file_path"]).read_text("utf-8"))
    assert meta["versao"] == plano["resumo"]["versao"] and meta["total"] == 12 and meta["meta"]["total"] == 12
    assert plano["apagar"] == [] and plano["assets_sem_uso"] == []


def test_dados_de_demonstracao_nao_vao_para_o_banco(tmp_path):
    dados = tmp_path / "dados"
    gravar_dados(dados, [imovel("demo-1")], exemplo=True)
    with pytest.raises(ferramenta.Erro, match="demonstração"):
        ferramenta.plano(dados, tmp_path / "plano", [], {}, AGORA)
    assert ferramenta.main(["plano", "--dados", str(dados), "--saida", str(tmp_path / "plano")]) == 1


def test_ida_e_volta_pelo_banco_mantem_dados_e_versao(tmp_path):
    dados, saida, volta = tmp_path / "dados", tmp_path / "plano", tmp_path / "volta"
    originais = [imovel(f"a-{n}", descricao="d" * 300) for n in range(9)]
    gravar_dados(dados, originais)
    ferramenta.plano(dados, saida, [], {}, AGORA, limite_doc=2000)
    versao = ler_plano(saida)["resumo"]["versao"]
    despejo = despejo_do_plano(saida, tmp_path / "despejo.txt")
    assert ferramenta.restaurar([despejo], volta) == 0
    assert json.loads((volta / "imoveis.json").read_text("utf-8")) == originais
    assert json.loads((volta / "meta.json").read_text("utf-8"))["total"] == 9
    assert json.loads((volta / "capas-publicadas.json").read_text("utf-8")) == []
    # a mesma coleta, relida do banco, não gera gravação além do meta e mantém a versão
    saida2 = tmp_path / "plano2"
    ferramenta.plano(volta, saida2, [despejo], {}, AGORA, limite_doc=2000)
    plano2 = ler_plano(saida2)
    assert plano2["resumo"]["versao"] == versao
    assert [op["path"] for c in plano2["gravar"] for op in c] == ["dados/meta"]
    assert plano2["gravar"][0][0]["ifVersion"] == 1


def test_mudanca_gera_ifversion_e_apaga_partes_que_sobram(tmp_path):
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    gravar_dados(dados, [imovel(f"a-{n}", descricao="d" * 300) for n in range(9)])
    ferramenta.plano(dados, saida, [], {}, AGORA, limite_doc=1200)
    partes_antes = ler_plano(saida)["resumo"]["partes"]
    despejo = despejo_do_plano(saida, tmp_path / "despejo.txt", versao=4)
    gravar_dados(dados, [imovel("a-0", descricao="d" * 300), imovel("a-1", lance_min=1.0)])
    saida2 = tmp_path / "plano2"
    ferramenta.plano(dados, saida2, [despejo], {}, AGORA, limite_doc=1200)
    plano2 = ler_plano(saida2)
    assert plano2["resumo"]["partes"] < partes_antes
    assert all(op["ifVersion"] == 4 for c in plano2["gravar"] for op in c)
    apagados = [op["path"] for op in plano2["apagar"]]
    assert apagados == [f"dados/imoveis-{n:03d}" for n in range(plano2["resumo"]["partes"], partes_antes)]
    assert all(op["op"] == "delete" and op["ifVersion"] == 4 for op in plano2["apagar"])


def test_restaurar_avisa_banco_vazio_e_recusa_partes_de_outra_versao(tmp_path):
    vazio = tmp_path / "vazio.txt"
    vazio.write_text("", "utf-8")
    assert ferramenta.restaurar([vazio], tmp_path / "x") == 3
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    gravar_dados(dados, [imovel(f"a-{n}", descricao="d" * 300) for n in range(6)])
    ferramenta.plano(dados, saida, [], {}, AGORA, limite_doc=1200)
    despejo = despejo_do_plano(saida, tmp_path / "despejo.txt")
    linhas = despejo.read_text("utf-8").splitlines()
    trocadas = [linha.replace(ler_plano(saida)["resumo"]["versao"], "outra-versao") if '"id": "imoveis-001"' in linha else linha
                for linha in linhas]
    despejo.write_text("\n".join(trocadas), "utf-8")
    with pytest.raises(ferramenta.Erro, match="imoveis-001"):
        ferramenta.restaurar([despejo], tmp_path / "y")


def test_despejo_aceita_lista_objeto_e_linhas_com_ruido(tmp_path):
    doc = {"id": "meta", "data": {"versao": "v"}, "version": 3}
    a, b, c = tmp_path / "a.json", tmp_path / "b.json", tmp_path / "c.txt"
    a.write_text(json.dumps([doc]), "utf-8")
    b.write_text(json.dumps({"documents": [{**doc, "id": "dados/capas"}]}), "utf-8")
    c.write_text("cabeçalho que não é JSON\n" + json.dumps({**doc, "id": "feed"}) + "\n{quebrado\n", "utf-8")
    docs = ferramenta.ler_despejos([a, b, c])
    assert set(docs) == {"meta", "capas", "feed"} and docs["meta"]["version"] == 3


def test_folhas_juntam_so_capas_novas_de_imoveis_vivos(tmp_path):
    from PIL import Image
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    gravar_dados(dados, [imovel("a-1", nota=90), imovel("a-2", nota=50), imovel("a-3", status="encerrado"), imovel("a-4")])
    for ident in ("a-1", "a-2", "a-3"):
        capa(dados, ident)
    capa(dados, "orfa")
    assert ferramenta.folhas(dados, saida, [], AGORA) == 0
    registro = json.loads((saida / "folhas.json").read_text("utf-8"))
    assert len(registro) == 1
    (ident_folha, folha), = registro.items()
    assert folha["ids"] == ["a-1", "a-2"] and folha["colunas"] == 2 and folha["linhas"] == 1
    with Image.open(folha["arquivo"]) as img:
        assert img.size == (672, 224)
    # registra a folha enviada e monta o mapa
    ferramenta.plano(dados, saida, [], {ident_folha: "0123456789abcdef0123456789abcdef"}, AGORA)
    capas = json.loads((saida / "doc-capas.json").read_text("utf-8"))
    assert capas["capas"] == {"a-1": [ident_folha, 0], "a-2": [ident_folha, 1]}
    assert capas["folhas"][ident_folha]["asset"] == "0123456789abcdef0123456789abcdef"
    # na rodada seguinte, com o mapa no banco, não há capa nova
    despejo = despejo_do_plano(saida, tmp_path / "despejo.txt")
    saida2 = tmp_path / "plano2"
    assert ferramenta.folhas(dados, saida2, [despejo], AGORA) == 0
    assert json.loads((saida2 / "folhas.json").read_text("utf-8")) == {}
    assert ferramenta.restaurar([despejo], tmp_path / "volta") == 0
    assert json.loads((tmp_path / "volta" / "capas-publicadas.json").read_text("utf-8")) == ["a-1.webp", "a-2.webp"]


def test_capa_de_tamanho_diferente_e_encaixada_e_folha_cheia_abre_outra(tmp_path):
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    gravar_dados(dados, [imovel(f"a-{n:02d}", nota=100 - n) for n in range(43)])
    for n in range(43):
        capa(dados, f"a-{n:02d}", tamanho=(800, 300) if n == 0 else (336, 224))
    ferramenta.folhas(dados, saida, [], AGORA)
    registro = json.loads((saida / "folhas.json").read_text("utf-8"))
    assert [len(f["ids"]) for f in registro.values()] == [40, 3]
    primeira = next(iter(registro.values()))
    assert primeira["colunas"] == 8 and primeira["linhas"] == 5


def test_folha_sem_envio_fica_fora_e_folha_desconhecida_e_erro(tmp_path):
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    gravar_dados(dados, [imovel("a-1")])
    capa(dados, "a-1")
    ferramenta.folhas(dados, saida, [], AGORA)
    ferramenta.plano(dados, saida, [], {}, AGORA)
    plano = ler_plano(saida)
    assert plano["resumo"]["capas_no_mapa"] == 0 and len(plano["resumo"]["folhas_sem_envio"]) == 1
    with pytest.raises(ferramenta.Erro, match="sem registro"):
        ferramenta.plano(dados, saida, [], {"f-nao-existe": "0123456789abcdef"}, AGORA)
    assert ferramenta.main(["plano", "--dados", str(dados), "--saida", str(saida), "--folha", "semigual"]) == 1


def test_imovel_que_saiu_perde_a_capa_e_folha_sem_uso_e_listada(tmp_path):
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    gravar_dados(dados, [imovel("a-1"), imovel("a-2")])
    capa(dados, "a-1")
    capa(dados, "a-2")
    ferramenta.folhas(dados, saida, [], AGORA)
    ident_folha = next(iter(json.loads((saida / "folhas.json").read_text("utf-8"))))
    ferramenta.plano(dados, saida, [], {ident_folha: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}, AGORA)
    despejo = despejo_do_plano(saida, tmp_path / "despejo.txt")
    gravar_dados(dados, [imovel("a-1", status="arrematado"), imovel("a-2", status="removido"), imovel("a-9")])
    saida2 = tmp_path / "plano2"
    ferramenta.plano(dados, saida2, [despejo], {}, AGORA)
    plano2 = ler_plano(saida2)
    assert plano2["resumo"]["capas_no_mapa"] == 0 and plano2["resumo"]["folhas_no_mapa"] == 0
    assert plano2["assets_sem_uso"] == ["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]


def test_historico_no_banco_e_limitado_aos_mais_recentes(tmp_path):
    dados, saida = tmp_path / "dados", tmp_path / "plano"
    mudancas = [{"id": "a-1", "tipo": "preco", "quando": f"2026-{1 + n // 28 % 12:02d}-{1 + n % 28:02d}T10:00:00-03:00"}
                for n in range(ferramenta.MAX_MUDANCAS + 25)]
    gravar_dados(dados, [imovel("a-1")], mudancas=mudancas)
    ferramenta.plano(dados, saida, [], {}, AGORA)
    assert ler_plano(saida)["resumo"]["mudancas_cortadas"] == 25
    gravadas = json.loads((saida / "doc-mudancas.json").read_text("utf-8"))["mudancas"]
    assert len(gravadas) == ferramenta.MAX_MUDANCAS
    assert max(m["quando"] for m in mudancas) in {m["quando"] for m in gravadas}
