#!/usr/bin/env python3
"""Planeja uma publicação incremental: o que enviar e o que apagar em ``data/``.

    python tools/plano_publicacao.py --dados data --manifesto-anterior manifesto.json \
        --saida plano/plano.json

``--manifesto-anterior`` é o ``data/manifesto.json`` baixado da publicação atual; sem ele tudo é
novo. A ferramenta não publica nada: grava o plano e, ao lado dele, ``manifesto-novo.json``.

- ``publicar``: arquivos novos ou com sha256 diferente (o manifesto novo sempre entra), como
  ``{"as": caminho na publicação, "path": arquivo local}``. No máximo 250 por rodada: os JSON e
  depois as capas dos imóveis de maior nota; o resto fica para a próxima.
- ``remover``: capas do manifesto anterior que não são mais de nenhum imóvel da base. Só
  ``data/fotos/*.webp`` pode ser removido. Também no máximo 250 por rodada.
- Capa já publicada e sem arquivo local (rodada em máquina limpa) continua publicada.

O manifesto novo descreve a publicação depois de aplicado o plano: se a publicação falhar,
descarte-o e use de novo o anterior.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from montar_publicacao import (ARQUIVOS_DE_DADOS, MANIFESTO, RAIZ, ErroDePublicacao,  # noqa: E402
                               gravar_manifesto, sha256, validar_pasta)

LIMITE_PUBLICAR = 250
LIMITE_REMOVER = 250
REGRAS = RAIZ / "collector" / "garimpo" / "dd" / "regras.json"
MANIFESTO_NOVO = "manifesto-novo.json"
_RE_CAPA = re.compile(r"data/fotos/[^./\\][^/\\]*\.webp")


def _ler_manifesto(caminho: Path) -> dict[str, str]:
    try:
        arquivos = json.loads(caminho.read_text("utf-8-sig"))["arquivos"]
        if not all(isinstance(v, str) for v in arquivos.values()):
            raise ValueError("sha256 que não é texto")
    except (ValueError, KeyError, TypeError, AttributeError) as erro:
        raise ErroDePublicacao(f"manifesto anterior inválido ({caminho}): {erro!r}") from None
    return dict(arquivos)


def _capas_dos_imoveis(imoveis: list[dict]) -> tuple[dict[str, float], set[str]]:
    """``({capa citada: maior nota de quem a usa}, capas que ainda pertencem a algum imóvel)``."""
    citadas: dict[str, float] = {}
    vivas: set[str] = set()
    for imovel in imoveis:
        locais = [f for f in imovel.get("fotos", []) if not f.startswith("https://")]
        for relativo in locais:
            caminho = f"data/{relativo}"
            if _RE_CAPA.fullmatch(caminho):
                citadas[caminho] = max(citadas.get(caminho, -1), imovel.get("nota", -1))
        if not locais:  # sem capa citada, a que tem o nome dele não é jogada fora
            vivas.add(f"data/fotos/{imovel['id']}.webp")
    return citadas, vivas | set(citadas)


def planejar(dados: Path, saida: Path, manifesto_anterior: Optional[Path] = None,
             regras: Path = REGRAS) -> dict:
    """Grava o plano em ``saida`` e o manifesto novo ao lado. Devolve o plano."""
    dados, saida = Path(dados).resolve(), Path(saida).resolve()
    novo = saida.parent / MANIFESTO_NOVO
    if saida == novo or (manifesto_anterior
                         and Path(manifesto_anterior).resolve() in (saida, novo)):
        raise ErroDePublicacao("a saída não pode sobrescrever o manifesto")
    if not dados.is_dir():
        raise ErroDePublicacao(f"pasta de dados não encontrada: {dados}")
    problemas = validar_pasta(dados)
    if problemas:
        amostra = "\n  ".join(problemas[:10])
        raise ErroDePublicacao(
            f"os dados não passaram na validação ({len(problemas)} problema(s)):\n  {amostra}")
    if not Path(regras).is_file():
        raise ErroDePublicacao(f"catálogo de explicações não encontrado: {regras}")
    anteriores = _ler_manifesto(Path(manifesto_anterior)) if manifesto_anterior else {}

    imoveis = json.loads((dados / "imoveis.json").read_text("utf-8"))
    citadas, vivas = _capas_dos_imoveis(imoveis)

    jsons = {f"data/{nome}": dados / nome for nome in ARQUIVOS_DE_DADOS}
    jsons["data/regras.json"] = Path(regras).resolve()
    capas, mantidas, sem_arquivo = {}, 0, 0
    for caminho in sorted(citadas, key=lambda c: (-citadas[c], c)):
        local = dados / caminho.removeprefix("data/")
        if local.is_file():
            capas[caminho] = local
        elif caminho in anteriores:
            mantidas += 1
        else:
            sem_arquivo += 1

    somas = {como: sha256(local) for como, local in [*jsons.items(), *capas.items()]}
    mudaram = [c for c in [*jsons, *capas] if anteriores.get(c) != somas[c]]
    vao = mudaram[:LIMITE_PUBLICAR - 1]  # a última vaga é do manifesto
    adiadas = len(mudaram) - len(vao)

    orfas = sorted(c for c in anteriores if _RE_CAPA.fullmatch(c) and c not in vivas)
    remover = orfas[:LIMITE_REMOVER]

    # O que fica para depois não entra com a soma nova: continua valendo como estava.
    arquivos = {c: s for c, s in anteriores.items() if c not in remover and c != MANIFESTO}
    arquivos.update((c, somas[c]) for c in vao)
    saida.parent.mkdir(parents=True, exist_ok=True)
    gravar_manifesto(novo, arquivos)

    locais = {**jsons, **capas}
    plano = {
        "publicar": [{"as": c, "path": str(locais[c])} for c in vao]
                    + [{"as": MANIFESTO, "path": str(novo)}],
        "remover": remover,
        "manifesto": str(novo),
        "resumo": {
            "publicar": len(vao) + 1,
            "capas_a_publicar": sum(c in capas for c in vao),
            "remover": len(remover),
            "inalterados": len(somas) - len(mudaram),
            "capas_mantidas_sem_arquivo": mantidas,
            "capas_sem_arquivo_e_nao_publicadas": sem_arquivo,
            "adiadas_para_a_proxima": adiadas,
            "remocoes_adiadas": len(orfas) - len(remover),
        },
    }
    saida.write_text(json.dumps(plano, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return plano


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Planeja a publicação incremental dos dados.")
    parser.add_argument("--dados", required=True, metavar="PASTA", help="pasta de dados coletada")
    parser.add_argument("--manifesto-anterior", metavar="ARQUIVO",
                        help="data/manifesto.json da publicação atual")
    parser.add_argument("--saida", required=True, metavar="ARQUIVO", help="plano a gravar (JSON)")
    args = parser.parse_args(argv)
    try:
        plano = planejar(Path(args.dados), Path(args.saida),
                         args.manifesto_anterior and Path(args.manifesto_anterior))
    except (ErroDePublicacao, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    r = plano["resumo"]
    print(f"Plano: publicar {r['publicar']} ({r['capas_a_publicar']} capas), remover "
          f"{r['remover']}, inalterados {r['inalterados']}, capas mantidas sem arquivo "
          f"{r['capas_mantidas_sem_arquivo']}, sem arquivo e não publicadas "
          f"{r['capas_sem_arquivo_e_nao_publicadas']}, adiadas para a próxima rodada "
          f"{r['adiadas_para_a_proxima']}, remoções adiadas {r['remocoes_adiadas']}. "
          f"Gravado em {Path(args.saida).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
