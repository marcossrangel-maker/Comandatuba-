"""tools/montar_publicacao.py, sempre com um app de mentira em pasta temporária."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from garimpo import cli

_CAMINHO = Path(__file__).resolve().parents[2] / "tools" / "montar_publicacao.py"
_spec = importlib.util.spec_from_file_location("montar_publicacao", _CAMINHO)
ferramenta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ferramenta)


@pytest.fixture
def pastas(tmp_path):
    app, dados = tmp_path / "app", tmp_path / "dados"
    for relativo in ("index.html", "js/main.js", "tests/x.test.mjs", "data/imoveis.json",
                     "data/regras.json", "data/fotos/ficticia.webp"):
        (app / relativo).parent.mkdir(parents=True, exist_ok=True)
        (app / relativo).write_text(f"app:{relativo}", "utf-8")
    assert cli.main(["exemplo", "--dados", str(dados), "--quantidade", "20"]) == 0
    (dados / "fotos").mkdir()
    (dados / "fotos" / "a.webp").write_bytes(b"capa")
    (dados / "relatorios").mkdir()
    (dados / "relatorios" / "relatorio.md").write_text("privado", "utf-8")
    return app, dados, tmp_path / "publicar"


def test_monta_app_e_dados_e_refaz_o_proprio_destino(pastas, capsys):
    app, dados, destino = pastas
    argumentos = ["--app", str(app), "--dados", str(dados), "--destino", str(destino)]
    assert ferramenta.main(argumentos) == 0
    nomes = {a.relative_to(destino).as_posix() for a in destino.rglob("*") if a.is_file()}
    assert nomes == {".publicacao", "index.html", "js/main.js", "data/imoveis.json", "data/meta.json",
                     "data/mudancas.json", "data/feed.json", "data/regras.json", "data/fotos/a.webp",
                     "data/manifesto.json"}
    assert (destino / "data" / "imoveis.json").read_bytes() == (dados / "imoveis.json").read_bytes()
    assert "9 arquivos" in capsys.readouterr().out

    manifesto = json.loads((destino / "data" / "manifesto.json").read_text("utf-8"))
    assert manifesto["gerado_em"].endswith("-03:00")
    assert set(manifesto["arquivos"]) == {n for n in nomes
                                          if n.startswith("data/")} - {"data/manifesto.json"}
    assert manifesto["arquivos"]["data/fotos/a.webp"] == hashlib.sha256(b"capa").hexdigest()

    (destino / "sobra.txt").write_text("antigo", "utf-8")
    assert ferramenta.main(argumentos) == 0
    assert not (destino / "sobra.txt").exists()


def test_recusa_destino_perigoso_e_dados_invalidos(pastas, tmp_path, capsys):
    app, dados, destino = pastas
    base = ["--app", str(app), "--dados", str(dados), "--destino"]
    alheia = tmp_path / "alheia"
    alheia.mkdir()
    (alheia / "importante.txt").write_text("x", "utf-8")
    for ruim in (app / "publicar", app, dados / "p", tmp_path, alheia):
        assert ferramenta.main([*base, str(ruim)]) == 1, ruim
    assert (alheia / "importante.txt").exists() and (app / "index.html").exists()

    (dados / "feed.json").unlink()
    assert ferramenta.main([*base, str(destino)]) == 1
    assert "validação" in capsys.readouterr().err
    assert not destino.exists()
