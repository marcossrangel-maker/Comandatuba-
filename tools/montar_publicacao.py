#!/usr/bin/env python3
"""Monta a pasta de publicação: o app mais os dados de uma coleta.

    python tools/montar_publicacao.py --dados data --destino .publicar

O destino recebe uma cópia de ``app/`` (sem ``app/tests`` e sem os dados fictícios de
``app/data``) e, em ``data/``, os quatro arquivos publicados pelo coletor, as capas
(``fotos/``) e o catálogo ``regras.json``, que o app usa nas explicações. Nada é montado se a
pasta de dados não passar na validação. ``data/manifesto.json`` registra o sha256 de cada
arquivo de ``data/``, para a publicação seguinte enviar só o que mudou
(``tools/plano_publicacao.py``).

Um destino já existente só é refeito se tiver sido criado por esta ferramenta.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Optional, Sequence

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "collector"))

from garimpo import modelo  # noqa: E402
from garimpo.cli import ARQUIVOS_DE_DADOS, validar_pasta  # noqa: E402

MARCA = ".publicacao"
MANIFESTO = "data/manifesto.json"
_IGNORADOS_NO_APP = ("tests", "data", "node_modules")


class ErroDePublicacao(Exception):
    """Motivo pelo qual a publicação não pode ser montada."""


def sha256(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def gravar_manifesto(caminho: Path, arquivos: dict[str, str]) -> None:
    """``{"gerado_em": ISO, "arquivos": {"data/...": sha256}}``. Não lista o próprio manifesto."""
    conteudo = {"gerado_em": modelo.iso(modelo.agora()), "arquivos": dict(sorted(arquivos.items()))}
    caminho.write_text(json.dumps(conteudo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _dentro(caminho: Path, pasta: Path) -> bool:
    return caminho == pasta or pasta in caminho.parents


def _conferir_destino(destino: Path, app: Path, dados: Path) -> None:
    for pasta in (app, (RAIZ / "app").resolve()):
        if _dentro(destino, pasta):
            raise ErroDePublicacao(f"o destino não pode ficar dentro de {pasta}")
    if _dentro(destino, dados) or any(_dentro(p, destino) for p in (app, dados, RAIZ)):
        raise ErroDePublicacao("o destino não pode conter nem estar dentro das pastas de origem")
    if destino.exists():
        if not destino.is_dir():
            raise ErroDePublicacao(f"{destino} não é uma pasta")
        if any(destino.iterdir()) and not (destino / MARCA).is_file():
            raise ErroDePublicacao(f"{destino} não está vazia e não foi criada por esta ferramenta")


def montar(dados: Path, destino: Path, app: Optional[Path] = None) -> tuple[int, int]:
    """Monta a publicação e devolve ``(quantidade de arquivos, bytes)``."""
    dados, destino = Path(dados).resolve(), Path(destino).resolve()
    app = Path(app or RAIZ / "app").resolve()
    if not (app / "index.html").is_file():
        raise ErroDePublicacao(f"app não encontrado em {app}")
    if not dados.is_dir():
        raise ErroDePublicacao(f"pasta de dados não encontrada: {dados}")
    _conferir_destino(destino, app, dados)
    problemas = validar_pasta(dados)
    if problemas:
        amostra = "\n  ".join(problemas[:10])
        raise ErroDePublicacao(f"os dados não passaram na validação ({len(problemas)} problema(s)):\n  {amostra}")

    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True)
    (destino / MARCA).touch()

    def ignorar(pasta: str, nomes: list[str]) -> set[str]:
        na_raiz = Path(pasta).resolve() == app
        return {n for n in nomes
                if n.startswith(".") or n == "__pycache__" or (na_raiz and n in _IGNORADOS_NO_APP)}

    shutil.copytree(app, destino, ignore=ignorar, dirs_exist_ok=True)
    saida = destino / "data"
    saida.mkdir(exist_ok=True)
    for nome in ARQUIVOS_DE_DADOS:
        shutil.copyfile(dados / nome, saida / nome)
    catalogo = app / "data" / "regras.json"  # conteúdo de referência, não é dado fictício
    if catalogo.is_file():
        shutil.copyfile(catalogo, saida / "regras.json")
    else:
        print("Aviso: app/data/regras.json não existe; o app ficará sem o catálogo de explicações.",
              file=sys.stderr)
    capas = sorted((dados / "fotos").glob("*.webp"))
    if capas:
        (saida / "fotos").mkdir(exist_ok=True)
        for capa in capas:
            shutil.copyfile(capa, saida / "fotos" / capa.name)

    gravar_manifesto(destino / MANIFESTO, {
        a.relative_to(destino).as_posix(): sha256(a)
        for a in saida.rglob("*") if a.is_file() and a != destino / MANIFESTO})

    arquivos = [a for a in destino.rglob("*") if a.is_file() and a != destino / MARCA]
    return len(arquivos), sum(a.stat().st_size for a in arquivos)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Monta a pasta de publicação do Garimpo Rural.")
    parser.add_argument("--dados", required=True, metavar="PASTA", help="pasta de dados validada")
    parser.add_argument("--destino", required=True, metavar="PASTA", help="pasta a criar")
    parser.add_argument("--app", metavar="PASTA", help="pasta do app (padrão: app/ do repositório)")
    args = parser.parse_args(argv)
    try:
        quantos, tamanho = montar(Path(args.dados), Path(args.destino), args.app and Path(args.app))
    except (ErroDePublicacao, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    print(f"Publicação montada em {Path(args.destino).resolve()}: {quantos} arquivos, "
          f"{tamanho / 1_048_576:.2f} MB.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
