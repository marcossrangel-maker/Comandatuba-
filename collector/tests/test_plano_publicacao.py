"""tools/plano_publicacao.py, só com pastas temporárias."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from garimpo import cli

_CAMINHO = Path(__file__).resolve().parents[2] / "tools" / "plano_publicacao.py"
_spec = importlib.util.spec_from_file_location("plano_publicacao", _CAMINHO)
ferramenta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ferramenta)

JSONS = {"data/imoveis.json", "data/meta.json", "data/mudancas.json", "data/feed.json",
         "data/regras.json"}


def _soma(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


class Pasta:
    def __init__(self, raiz: Path, quantidade: int = 20):
        self.dados = raiz / "dados"
        self.saida = raiz / "plano" / "plano.json"
        self.anterior = raiz / "anterior.json"
        self.regras = raiz / "regras.json"
        self.regras.write_text('{"regras": []}', "utf-8")
        assert cli.main(["exemplo", "--dados", str(self.dados), "--quantidade",
                         str(quantidade)]) == 0
        (self.dados / "fotos").mkdir()
        self.registros = self.imoveis()
        for r in self.registros:
            r["fotos"] = []
        self._gravar()

    def imoveis(self) -> list[dict]:
        return json.loads((self.dados / "imoveis.json").read_text("utf-8"))

    def _gravar(self):
        linhas = ",\n".join(json.dumps(r, ensure_ascii=False) for r in self.registros)
        (self.dados / "imoveis.json").write_text(f"[\n{linhas}\n]\n", "utf-8")

    def capa(self, posicao: int, conteudo: bytes | None = b"capa") -> str:
        """Cita a capa no imóvel; ``conteudo`` ``None`` deixa sem arquivo local."""
        registro = self.registros[posicao]
        relativo = f"fotos/{registro['id']}.webp"
        registro["fotos"] = [relativo]
        if conteudo is not None:
            (self.dados / relativo).write_bytes(conteudo)
        self._gravar()
        return f"data/{relativo}"

    def manifesto(self, arquivos: dict[str, str]):
        self.anterior.write_text(json.dumps({"gerado_em": "x", "arquivos": arquivos}), "utf-8")
        return self.anterior

    def planejar(self, anterior: Path | None = None) -> tuple[dict, dict]:
        plano = ferramenta.planejar(self.dados, self.saida, anterior, regras=self.regras)
        assert json.loads(self.saida.read_text("utf-8")) == plano
        novo = json.loads(Path(plano["manifesto"]).read_text("utf-8"))
        assert novo["gerado_em"].endswith("-03:00")
        return plano, novo["arquivos"]


def _como(plano: dict) -> set[str]:
    return {p["as"] for p in plano["publicar"]}


def test_sem_manifesto_publica_tudo(tmp_path):
    p = Pasta(tmp_path)
    capa = p.capa(0)
    (p.dados / "fotos" / "solta.webp").write_bytes(b"de ninguem")
    (p.dados / "relatorios").mkdir()
    (p.dados / "relatorios" / "relatorio.md").write_text("privado", "utf-8")

    plano, manifesto = p.planejar()

    assert _como(plano) == JSONS | {capa, "data/manifesto.json"}
    assert set(manifesto) == JSONS | {capa}
    assert manifesto[capa] == _soma(b"capa") and plano["remover"] == []
    for item in plano["publicar"]:
        assert Path(item["path"]).is_absolute() and Path(item["path"]).is_file()
    regras = next(i for i in plano["publicar"] if i["as"] == "data/regras.json")
    assert Path(regras["path"]) == p.regras.resolve()


def test_so_publica_o_que_mudou_remove_orfas_e_mantem_a_publicada_sem_arquivo(tmp_path):
    p = Pasta(tmp_path)
    igual = p.capa(0, b"igual")
    mudou = p.capa(1, b"nova versao")
    sem_local = p.capa(2, None)
    perdida = p.capa(3, None)
    _, primeiro = p.planejar()
    anterior = {**primeiro, mudou: _soma(b"versao antiga"), sem_local: "soma-antiga",
                "data/fotos/morta.webp": "1", "data/extra.json": "2",
                "data/fotos/leia.txt": "3", "data/fotos/../imoveis.webp": "4",
                "index.html": "5"}

    plano, manifesto = p.planejar(p.manifesto(anterior))

    assert _como(plano) == {mudou, "data/manifesto.json"}
    assert plano["remover"] == ["data/fotos/morta.webp"]  # nada além de data/fotos/*.webp
    assert manifesto[sem_local] == "soma-antiga" and manifesto[igual] == _soma(b"igual")
    assert "data/fotos/morta.webp" not in manifesto and manifesto["data/extra.json"] == "2"
    assert perdida not in manifesto and sem_local not in _como(plano)
    assert plano["resumo"]["capas_mantidas_sem_arquivo"] == 1
    assert plano["resumo"]["capas_sem_arquivo_e_nao_publicadas"] == 1


def test_imovel_sem_capa_citada_nao_tem_a_publicada_apagada(tmp_path):
    p = Pasta(tmp_path)
    dele = f"data/fotos/{p.registros[0]['id']}.webp"
    plano, manifesto = p.planejar(p.manifesto({dele: "1"}))
    assert plano["remover"] == [] and manifesto[dele] == "1"


def test_limite_publica_json_e_as_capas_de_maior_nota(tmp_path, monkeypatch):
    p = Pasta(tmp_path)
    notas = [r.get("nota", -1) for r in p.registros]
    capas = [p.capa(k) for k in range(6)]
    monkeypatch.setattr(ferramenta, "LIMITE_PUBLICAR", len(JSONS) + 2 + 1)

    plano, manifesto = p.planejar()

    melhores = sorted(range(6), key=lambda k: (-notas[k], capas[k]))[:2]
    assert _como(plano) == JSONS | {capas[k] for k in melhores} | {"data/manifesto.json"}
    assert plano["resumo"]["adiadas_para_a_proxima"] == 4
    assert set(manifesto) == JSONS | {capas[k] for k in melhores}

    # a rodada seguinte leva o resto
    shutil.copyfile(plano["manifesto"], p.anterior)
    segundo, _ = p.planejar(p.anterior)
    assert len(_como(segundo) - {"data/manifesto.json"}) == 4


def test_limite_de_250_e_o_adiado_alterado_fica_com_a_soma_antiga(tmp_path):
    p = Pasta(tmp_path, quantidade=300)
    assert len(p.registros) > 260
    capas = [p.capa(k) for k in range(260)]
    plano, manifesto = p.planejar(p.manifesto({c: "velha" for c in capas}))
    assert len(plano["publicar"]) == 250 == plano["resumo"]["publicar"]
    assert plano["resumo"]["adiadas_para_a_proxima"] == 260 + len(JSONS) - 249
    assert sum(manifesto[c] == "velha" for c in capas) == plano["resumo"]["adiadas_para_a_proxima"]


@pytest.mark.parametrize("conteudo", ["nao e json", "[]", "{}", '{"arquivos": [1]}',
                                      '{"arquivos": {"a": 1}}'])
def test_manifesto_anterior_invalido_recusa(tmp_path, capsys, conteudo):
    p = Pasta(tmp_path)
    p.anterior.write_text(conteudo, "utf-8")
    argumentos = ["--dados", str(p.dados), "--saida", str(p.saida),
                  "--manifesto-anterior", str(p.anterior)]
    assert ferramenta.main(argumentos) == 1
    assert "manifesto anterior inválido" in capsys.readouterr().err
    assert not p.saida.exists()


def test_linha_de_comando_resume_em_uma_linha_e_recusa_dados_invalidos(tmp_path, capsys, monkeypatch):
    p = Pasta(tmp_path)
    monkeypatch.setattr(ferramenta.planejar, "__defaults__", (None, p.regras))
    argumentos = ["--dados", str(p.dados), "--saida", str(p.saida)]
    capsys.readouterr()
    assert ferramenta.main(argumentos) == 0
    assert capsys.readouterr().out.strip().count("\n") == 0
    assert ferramenta.main([*argumentos[:-1], str(p.saida.parent / "manifesto-novo.json")]) == 1
    (p.dados / "feed.json").unlink()
    assert ferramenta.main(argumentos) == 1
