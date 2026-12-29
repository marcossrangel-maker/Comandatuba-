"""Capas locais: recorta a miniatura de cada anúncio das grades da base "leiloes-dados".

Cada grade é uma imagem com 8 colunas e 5 linhas de quadros de 336 x 224 px. O adaptador põe em
``Imovel.fotos`` a URL da grade com a posição no fragmento (``...webp#p=13``); aqui ela é trocada
pelo caminho relativo ``fotos/<id>.webp``, o único tipo de imagem que o app exibe.

As fotos são de anúncios de terceiros: ficam só na pasta de dados (fora do git) e no app privado.
"""
from __future__ import annotations

import io
import logging
import os
import re
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from PIL import Image

from .fontes.base import fontes_registradas
from .fontes.leiloes_dados import FOTOS_POR_GRADE, URL_BRUTA, sem_cache
from .modelo import Imovel

__all__ = ["baixar_capas", "limpar_orfas", "nomes_publicados"]

_log = logging.getLogger(__name__)

COLUNAS = 8
LARGURA, ALTURA = 336, 224
QUALIDADE = 72

_RE_GRADE = re.compile(rf"({re.escape(URL_BRUTA)}fotos/f\d+\.webp)#p=(\d+)")
_RE_ID = re.compile(r"[a-z0-9-]+")


def nomes_publicados(conteudo: Any) -> set[str]:
    """Nomes de arquivo (``x.webp``) das capas já publicadas.

    Aceita a lista de nomes (com ou sem a pasta) ou o manifesto de publicação
    (``{"arquivos": {"data/fotos/x.webp": "<sha256>", ...}}``). Levanta ``ValueError`` se não
    for nenhum dos dois.
    """
    if isinstance(conteudo, dict) and isinstance(conteudo.get("arquivos"), dict):
        caminhos = [c for c in conteudo["arquivos"] if c.startswith("data/fotos/")]
    elif isinstance(conteudo, list) and all(isinstance(c, str) for c in conteudo):
        caminhos = conteudo
    else:
        raise ValueError("esperava uma lista de nomes de capas ou o manifesto de publicação")
    nomes = (c.replace("\\", "/").rsplit("/", 1)[-1] for c in caminhos)
    return {n for n in nomes if n.endswith(".webp")}


def baixar_capas(imoveis: list[Imovel], cliente: Any, dir_dados: Path, *, maximo: int = 600,
                 confere: Optional[Callable[[], bool]] = None,
                 publicadas: Iterable[str] = ()) -> dict:
    """Grava as capas que faltam e ajusta ``fotos`` de cada imóvel (altera os objetos recebidos).

    Só mexe nas entradas que são URL de grade; as demais fotos ficam como estão. Toda entrada de
    grade sai da lista: vira ``fotos/<id>.webp`` (na primeira posição) ou, se a capa não puder
    ser obtida (falha, base atualizada no meio da rodada ou mais de ``maximo`` capas novas),
    é apenas removida. ``confere`` é chamada depois de baixar as grades e antes de recortar; se
    não devolver verdadeiro, nada é recortado e o resultado traz ``"abortado": True``. Sem
    ``confere``, usa-se a do adaptador quando ele coletou com este mesmo ``cliente``.

    ``publicadas`` são os nomes das capas que já estão na publicação (``<id>.webp``). Valem
    como existentes mesmo sem o arquivo local: a rodada agendada começa em máquina limpa.

    Devolve ``{"novas", "existentes", "falhas", "grades"}``. Nunca levanta exceção.
    """
    contagem: dict = {"novas": 0, "existentes": 0, "falhas": 0, "grades": 0}
    pendentes: list[tuple[Imovel, list[tuple[str, int]]]] = []
    ja_publicadas = set(publicadas)

    for imovel in imoveis:
        try:
            quadros = [(m.group(1), int(m.group(2))) for f in imovel.fotos
                       if (m := _RE_GRADE.fullmatch(f))]
            if not quadros:
                continue
            if not _RE_ID.fullmatch(imovel.id):
                contagem["falhas"] += 1
                _trocar(imovel, None)
            elif (f"{imovel.id}.webp" in ja_publicadas
                  or _arquivo(dir_dados, imovel.id).is_file()):
                contagem["existentes"] += 1
                _trocar(imovel, f"fotos/{imovel.id}.webp")
            elif len(pendentes) < maximo:
                pendentes.append((imovel, quadros))
            else:
                _trocar(imovel, None)
        except Exception as erro:  # um registro estranho não interrompe os demais
            _log.warning("capa de %s: %s", getattr(imovel, "id", "?"), erro)
            contagem["falhas"] += 1
            _descartar(imovel)

    if not pendentes:
        return contagem

    # Primeiro todas as grades, depois a conferência: assim ela cobre os downloads.
    grades: dict[str, Optional[bytes]] = {}
    for _, quadros in pendentes:
        url = quadros[0][0]
        if url not in grades:
            grades[url] = _baixar(cliente, url)

    if not _mesma_base(cliente, confere):
        _log.warning("a base mudou durante a rodada (ou não foi possível conferir): capas adiadas")
        for imovel, _ in pendentes:
            _descartar(imovel)
        contagem["grades"] = sum(g is not None for g in grades.values())
        contagem["abortado"] = True
        return contagem

    pendentes.sort(key=lambda par: par[1][0])  # mesma grade em sequência: decodifica uma vez
    aberta: tuple[Optional[str], Optional[Image.Image]] = (None, None)
    for imovel, quadros in pendentes:
        url, posicao = quadros[0]
        try:
            if aberta[0] != url:
                conteudo = grades[url]
                if conteudo is None:
                    raise ValueError("grade não baixada")
                aberta = (url, _abrir(conteudo))
            _gravar(_recortar(aberta[1], posicao), _arquivo(dir_dados, imovel.id))
            _trocar(imovel, f"fotos/{imovel.id}.webp")
            contagem["novas"] += 1
        except Exception as erro:
            _log.warning("capa de %s não gravada: %s", imovel.id, erro)
            _descartar(imovel)
            contagem["falhas"] += 1
    contagem["grades"] = sum(g is not None for g in grades.values())
    return contagem


def limpar_orfas(dir_dados: Path, ids_vivos: set[str]) -> int:
    """Apaga as capas (``fotos/*.webp``) cujo id não está em ``ids_vivos``. Devolve quantas."""
    pasta = Path(dir_dados) / "fotos"
    apagadas = 0
    for arquivo in pasta.glob("*.webp"):
        if arquivo.stem not in ids_vivos and arquivo.is_file():
            try:
                arquivo.unlink()
                apagadas += 1
            except OSError as erro:
                _log.warning("não foi possível apagar %s: %s", arquivo, erro)
    return apagadas


# ----- interno --------------------------------------------------------------

def _arquivo(dir_dados: Path, identificador: str) -> Path:
    return Path(dir_dados) / "fotos" / f"{identificador}.webp"


def _trocar(imovel: Imovel, local: Optional[str]) -> None:
    """Tira as URLs de grade e, se houver capa local, põe-na em primeiro lugar."""
    demais = [f for f in imovel.fotos if not _RE_GRADE.fullmatch(f) and f != local]
    imovel.fotos = ([local] if local else []) + demais


def _descartar(imovel: Imovel) -> None:
    try:
        _trocar(imovel, None)
    except Exception:  # registro sem lista de fotos utilizável
        pass


def _baixar(cliente: Any, url: str) -> Optional[bytes]:
    try:
        return cliente.get_bytes(url, **sem_cache(cliente))
    except Exception as erro:
        _log.warning("grade de fotos não baixada: %s", erro)
        return None


def _mesma_base(cliente: Any, confere: Optional[Callable[[], bool]]) -> bool:
    try:
        if confere is None:
            fonte = fontes_registradas().get("leiloes-dados")
            if fonte is None or fonte.cliente_da_coleta is not cliente:
                return True
            return fonte.mesma_coleta(cliente)
        return bool(confere())
    except Exception as erro:
        _log.warning("não foi possível conferir a data da base: %s", erro)
        return False


def _abrir(conteudo: bytes) -> Image.Image:
    imagem = Image.open(io.BytesIO(conteudo))
    if imagem.width != COLUNAS * LARGURA or imagem.height % ALTURA:
        raise ValueError(f"grade com tamanho inesperado: {imagem.width} x {imagem.height}")
    return imagem.convert("RGB")


def _recortar(grade: Image.Image, posicao: int) -> Image.Image:
    if not 0 <= posicao < FOTOS_POR_GRADE:
        raise ValueError(f"posição fora da grade: {posicao}")
    linha, coluna = divmod(posicao, COLUNAS)
    esquerda, topo = coluna * LARGURA, linha * ALTURA
    if topo + ALTURA > grade.height:
        raise ValueError(f"a grade não tem a posição {posicao}")
    return grade.crop((esquerda, topo, esquerda + LARGURA, topo + ALTURA))


def _gravar(quadro: Image.Image, destino: Path) -> None:
    """Gravação atômica: um arquivo pela metade nunca passa por capa pronta."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    provisorio = destino.with_suffix(".parcial")
    try:
        quadro.save(provisorio, "WEBP", quality=QUALIDADE)
        os.replace(provisorio, destino)
    finally:
        provisorio.unlink(missing_ok=True)
