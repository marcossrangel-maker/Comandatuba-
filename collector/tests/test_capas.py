"""Testes das capas recortadas das grades da base "leiloes-dados"."""
from __future__ import annotations

import io
import json
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from garimpo import cli
from garimpo.capas import baixar_capas, limpar_orfas, nomes_publicados
from garimpo.fontes import leiloes_dados as ld
from garimpo.fontes.base import Fonte, fontes_registradas
from garimpo.modelo import BRT, Imovel, Praca
from garimpo.rede import ClienteFalso, ErroDeRede

AMOSTRAS = Path(__file__).parent / "amostras" / "leiloes_dados"


def _cor(posicao: int, base: int = 0) -> tuple[int, int, int]:
    linha, coluna = divmod(posicao, 8)
    return (20 + 30 * coluna, 30 + 45 * linha, 40 + base)


def _grade(base: int = 0, largura: int = 336, altura: int = 224) -> bytes:
    """Grade de 8 x 5 quadros de cor lisa."""
    imagem = Image.new("RGB", (8 * largura, 5 * altura))
    for posicao in range(40):
        linha, coluna = divmod(posicao, 8)
        imagem.paste(_cor(posicao, base), (coluna * largura, linha * altura,
                                           (coluna + 1) * largura, (linha + 1) * altura))
    saida = io.BytesIO()
    imagem.save(saida, "WEBP", lossless=True)
    return saida.getvalue()


def _url(n: int, p: int) -> str:
    return f"{ld.URL_BRUTA}fotos/f{n}.webp#p={p}"


def _imovel(identificador: str, fotos: list[str]) -> Imovel:
    return Imovel(id=identificador, fonte="leiloes-dados", url="https://exemplo.invalid/1",
                  titulo="Sítio", fotos=list(fotos))


def _cliente(**grades: bytes) -> ClienteFalso:
    return ClienteFalso({f"{ld.URL_BRUTA}fotos/{nome}.webp": dado for nome, dado in grades.items()})


@pytest.fixture(scope="module")
def grades() -> dict[str, bytes]:
    return {"f0": _grade(0), "f1": _grade(150)}


def _conferir_quadro(caminho: Path, posicao: int, base: int = 0) -> None:
    with Image.open(caminho) as imagem:
        assert imagem.format == "WEBP" and imagem.size == (336, 224)
        rgb = imagem.convert("RGB")
        for ponto in ((1, 1), (334, 1), (1, 222), (334, 222), (168, 112)):
            assert all(abs(a - b) <= 8 for a, b in zip(rgb.getpixel(ponto), _cor(posicao, base))), ponto


def test_recorta_a_posicao_exata(tmp_path, grades):
    posicoes = [0, 7, 8, 13, 39]
    imoveis = [_imovel(f"ld-{p}", [_url(0, p)]) for p in posicoes]
    imoveis.append(_imovel("ld-outra-grade", [_url(1, 13)]))
    cliente = _cliente(**grades)

    resultado = baixar_capas(imoveis, cliente, tmp_path)

    assert resultado == {"novas": 6, "existentes": 0, "falhas": 0, "grades": 2}
    assert len(cliente.chamadas) == 2  # cada grade uma vez só
    for p, imovel in zip(posicoes, imoveis):
        assert imovel.fotos == [f"fotos/ld-{p}.webp"]
        _conferir_quadro(tmp_path / imovel.fotos[0], p)
    _conferir_quadro(tmp_path / "fotos" / "ld-outra-grade.webp", 13, 150)
    assert sorted(a.suffix for a in (tmp_path / "fotos").iterdir()) == [".webp"] * 6


def test_outras_fotos_ficam_e_a_capa_vai_na_frente(tmp_path, grades):
    outra = "https://exemplo.invalid/foto.jpg"
    com = _imovel("ld-1", [outra, _url(0, 1), _url(1, 2)])
    sem = _imovel("ld-2", [outra])

    baixar_capas([com, sem], _cliente(**grades), tmp_path)

    assert com.fotos == ["fotos/ld-1.webp", outra]
    assert sem.fotos == [outra]


def test_capa_existente_nao_baixa_de_novo(tmp_path):
    (tmp_path / "fotos").mkdir()
    (tmp_path / "fotos" / "ld-1.webp").write_bytes(b"ja existe")
    imovel = _imovel("ld-1", [_url(0, 3)])
    cliente = _cliente()

    resultado = baixar_capas([imovel], cliente, tmp_path, confere=lambda: False)

    assert resultado == {"novas": 0, "existentes": 1, "falhas": 0, "grades": 0}
    assert imovel.fotos == ["fotos/ld-1.webp"] and cliente.chamadas == []


def test_falhas_removem_a_entrada_e_continuam(tmp_path, grades):
    sem_grade = _imovel("ld-sem-grade", [_url(9, 0)])
    corrompida = _imovel("ld-corrompida", [_url(2, 0)])
    pequena = _imovel("ld-pequena", [_url(3, 0)])
    fora = _imovel("ld-fora", [_url(0, 40)])
    id_ruim = _imovel("../fora", [_url(0, 0)])
    boa = _imovel("ld-boa", [_url(0, 2)])
    cliente = _cliente(f0=grades["f0"], f2=b"isto nao e imagem", f3=_grade(largura=10, altura=10))

    resultado = baixar_capas([sem_grade, corrompida, pequena, fora, id_ruim, boa], cliente, tmp_path)

    assert resultado == {"novas": 1, "existentes": 0, "falhas": 5, "grades": 3}
    assert [i.fotos for i in (sem_grade, corrompida, pequena, fora, id_ruim)] == [[]] * 5
    assert boa.fotos == ["fotos/ld-boa.webp"]
    assert [a.name for a in (tmp_path / "fotos").iterdir()] == ["ld-boa.webp"]


def test_pasta_inutilizavel_nao_levanta(tmp_path, grades):
    (tmp_path / "fotos").write_bytes(b"arquivo no lugar da pasta")
    imovel = _imovel("ld-1", [_url(0, 0)])
    resultado = baixar_capas([imovel], _cliente(**grades), tmp_path)
    assert resultado["falhas"] == 1 and imovel.fotos == []


def test_maximo_de_capas_novas(tmp_path, grades):
    imoveis = [_imovel(f"ld-{p}", [_url(0, p)]) for p in range(3)]
    resultado = baixar_capas(imoveis, _cliente(**grades), tmp_path, maximo=2)
    assert resultado["novas"] == 2 and imoveis[2].fotos == []


@pytest.mark.parametrize("confere", [lambda: False, lambda: 1 / 0])
def test_base_que_mudou_no_meio_nao_e_recortada(tmp_path, grades, confere):
    imovel = _imovel("ld-1", [_url(0, 0)])
    resultado = baixar_capas([imovel], _cliente(**grades), tmp_path, confere=confere)
    assert resultado == {"novas": 0, "existentes": 0, "falhas": 0, "grades": 1, "abortado": True}
    assert imovel.fotos == [] and not (tmp_path / "fotos").exists()


def test_conferencia_vem_depois_dos_downloads(tmp_path, grades):
    cliente = _cliente(**grades)
    vistos = []
    baixar_capas([_imovel("ld-1", [_url(0, 0)]), _imovel("ld-2", [_url(1, 0)])], cliente, tmp_path,
                 confere=lambda: vistos.append(len(cliente.chamadas)) or True)
    assert vistos == [2]


def test_sem_confere_usa_a_do_adaptador_que_coletou_com_o_mesmo_cliente(tmp_path, grades, monkeypatch):
    """É assim que a linha de comando chama: ``baixar_capas(imoveis, cliente, dados)``."""
    indice = json.loads((AMOSTRAS / "idx.json").read_text("utf-8"))
    dados = json.loads((AMOSTRAS / "SP.json").read_text("utf-8"))
    cliente = _cliente(**grades)
    cliente.respostas.update({ld.URL_IDX: indice, ld.URL_SP: dados})
    fonte = fontes_registradas()["leiloes-dados"]
    for atributo in ("coleta_vista", "cliente_da_coleta", "aviso", "ignorados"):
        monkeypatch.setattr(fonte, atributo, getattr(fonte, atributo))
    monkeypatch.setattr(fonte, "_relogio", lambda: datetime(2026, 12, 29, tzinfo=BRT))
    imoveis = list(fonte.coletar(cliente))

    cliente.respostas[ld.URL_IDX] = {**indice, "coleta": "2026-12-29T09:00:00-03:00"}
    resultado = baixar_capas(imoveis, cliente, tmp_path)

    assert resultado["abortado"] is True and resultado["novas"] == 0
    assert not any("fotos/" in f for i in imoveis for f in i.fotos)


def test_limpar_orfas(tmp_path):
    pasta = tmp_path / "fotos"
    pasta.mkdir()
    for nome in ("ld-1.webp", "ld-2.webp", "ld-3.webp", "leia-me.txt"):
        (pasta / nome).write_bytes(b"x")
    assert limpar_orfas(tmp_path, {"ld-2"}) == 2
    assert sorted(a.name for a in pasta.iterdir()) == ["ld-2.webp", "leia-me.txt"]
    assert limpar_orfas(tmp_path / "nao-existe", set()) == 0


def test_download_que_falha_nao_e_repetido(tmp_path):
    cliente = ClienteFalso({f"{ld.URL_BRUTA}fotos/f0.webp": ErroDeRede("x", 500)})
    resultado = baixar_capas([_imovel("ld-1", [_url(0, 0)]), _imovel("ld-2", [_url(0, 1)])],
                             cliente, tmp_path)
    assert resultado == {"novas": 0, "existentes": 0, "falhas": 2, "grades": 0}
    assert len(cliente.chamadas) == 1


# ----- capas já publicadas (rodada em máquina limpa) --------------------------

def test_capa_publicada_vale_como_existente_sem_o_arquivo(tmp_path, grades):
    publicada = _imovel("ld-1", [_url(0, 3)])
    nova = _imovel("ld-2", [_url(0, 4)])
    cliente = _cliente(**grades)

    resultado = baixar_capas([publicada, nova], cliente, tmp_path, publicadas={"ld-1.webp"})

    assert resultado == {"novas": 1, "existentes": 1, "falhas": 0, "grades": 1}
    assert publicada.fotos == ["fotos/ld-1.webp"] and nova.fotos == ["fotos/ld-2.webp"]
    assert [a.name for a in (tmp_path / "fotos").iterdir()] == ["ld-2.webp"]


def test_so_publicadas_nao_baixa_nada(tmp_path):
    imovel = _imovel("ld-1", [_url(0, 3)])
    cliente = _cliente()
    baixar_capas([imovel], cliente, tmp_path, publicadas=["ld-1.webp"])
    assert imovel.fotos == ["fotos/ld-1.webp"] and cliente.chamadas == []
    assert not (tmp_path / "fotos").exists()


def test_nomes_publicados_aceita_lista_ou_manifesto():
    assert nomes_publicados(["a.webp", "fotos/b.webp", "data/fotos/c.webp", "x.json"]) == {
        "a.webp", "b.webp", "c.webp"}
    manifesto = {"gerado_em": "2027-01-01T00:00:00-03:00",
                 "arquivos": {"data/imoveis.json": "0", "data/fotos/d.webp": "1"}}
    assert nomes_publicados(manifesto) == {"d.webp"}
    for ruim in ({"nomes": []}, [1], "a.webp", None):
        with pytest.raises(ValueError):
            nomes_publicados(ruim)


class _FonteComCapa(Fonte):
    id = nome = "boa"
    url_base = "https://boa.test"

    def coletar(self, cliente):
        yield Imovel(id="boa-1", fonte="boa", url="https://boa.test/1", titulo="Sítio com nascente",
                     descricao="Sítio de 5 hectares.", municipio="Atibaia",
                     categoria_fonte="rural", fotos=[_url(0, 1)],
                     pracas=[Praca(1, "2027-03-01T14:00:00-03:00", 100000.0)])


def test_coletar_com_capas_publicadas_limpa_so_as_orfas(tmp_path, monkeypatch, capsys):
    from garimpo import rede

    cliente = ClienteFalso()
    monkeypatch.setattr(rede, "Cliente", lambda **_: cliente)
    monkeypatch.setattr(cli, "_carregar_fontes", lambda: {"boa": _FonteComCapa()})
    dados = tmp_path / "dados"
    (dados / "fotos").mkdir(parents=True)
    (dados / "fotos" / "orfa.webp").write_bytes(b"x")
    manifesto = tmp_path / "manifesto.json"
    manifesto.write_text(json.dumps({"arquivos": {"data/fotos/boa-1.webp": "0"}}), "utf-8")
    argumentos = ["coletar", "--dados", str(dados), "--agora", "2027-01-10T12:00:00-03:00",
                  "--capas-publicadas", str(manifesto)]

    assert cli.main(argumentos) == 0

    registro = json.loads((dados / "imoveis.json").read_text("utf-8"))[0]
    assert registro["fotos"] == ["fotos/boa-1.webp"] and cliente.chamadas == []
    assert not (dados / "fotos" / "orfa.webp").exists()
    assert "1 já existentes" in capsys.readouterr().out

    # a capa local de um imóvel da base não é apagada
    (dados / "fotos" / "boa-1.webp").write_bytes(b"capa")
    assert cli.main(argumentos) == 0
    assert (dados / "fotos" / "boa-1.webp").read_bytes() == b"capa"

    manifesto.write_text("{}", "utf-8")
    assert cli.main(argumentos) == 2
    assert cli.main([*argumentos[:-1], str(tmp_path / "nao-existe.json")]) == 2
