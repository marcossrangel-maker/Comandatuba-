#!/usr/bin/env python3
"""Leva a coleta para o banco privado do app e traz de volta o que já está lá.

Os dados coletados (anúncios de terceiros) nunca são publicados como arquivos da página: ficam no
banco do artefato, na coleção ``dados``. As capas vão em folhas (mosaicos) enviadas como assets, e o
documento ``dados/capas`` diz em que folha e posição está a capa de cada imóvel.

Subcomandos:

  restaurar --despejo ARQ [ARQ ...] --dados DIR
      Lê o que db_list ou db_query gravou em arquivo (as_file) da coleção "dados" e recria
      DIR/imoveis.json, meta.json, mudancas.json, feed.json e DIR/capas-publicadas.json.
      Sai com código 3 quando o banco ainda não tem coleta.

  folhas --dados DIR --saida PASTA [--despejo ARQ ...]
      Junta as capas novas (DIR/fotos/<id>.webp de imóveis vivos que ainda não estão no mapa do
      banco) em folhas de até 40 peças e grava PASTA/folhas.json. Imprime os arquivos a enviar.

  plano --dados DIR --saida PASTA [--despejo ARQ ...] [--folha ID_DA_FOLHA=ID_DO_ASSET ...]
      Grava um arquivo por documento e PASTA/plano.json com as chamadas de db_write_files na ordem
      em que devem ser feitas (o documento dados/meta vai por último: o app só troca de versão
      quando ele chega).

Formato dos documentos (coleção ``dados``):
  meta          {"versao", "partes", "total", "gravado_em", "meta": <meta.json>}
  imoveis-NNN   {"versao", "parte", "partes", "imoveis": [...]}
  mudancas      {"versao", "mudancas": [...]}
  feed          {"versao", "feed": {...}}
  capas         {"folhas": {id: {"asset", "colunas", "linhas", "largura", "altura", "total"}},
                 "capas": {imovelId: [idDaFolha, posição]}}
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable

COLECAO = "dados"
LIMITE_DOC = 180_000          # bytes do JSON compacto; o banco aceita 256 KiB por documento
LIMITE_CHAMADA = 900_000      # o banco aceita 960 KiB por chamada
ARQUIVOS_POR_CHAMADA = 50
PECA = (336, 224)             # largura e altura de cada capa na folha
COLUNAS = 8
PECAS_POR_FOLHA = 40
MAX_MUDANCAS = 600            # o histórico de eventos no banco é limitado aos mais recentes
BRT = dt.timezone(dt.timedelta(hours=-3))
STATUS_VIVOS = {"aberto", "suspenso"}


class Erro(Exception):
    pass


def compacto(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def canonico(valor: Any) -> Any:
    """Mesma estrutura com os números inteiros escritos como inteiros.

    O banco devolve 1200000 onde foi gravado 1200000.0; sem isto, a mesma coleta pareceria outra.
    """
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if isinstance(valor, dict):
        return {k: canonico(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [canonico(v) for v in valor]
    return valor


def tamanho(valor: Any) -> int:
    return len(compacto(valor).encode("utf-8"))


def ler_json(caminho: Path) -> Any:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Erro(f"arquivo não encontrado: {caminho}") from None
    except json.JSONDecodeError as e:
        raise Erro(f"JSON inválido em {caminho}: {e}") from None


# ----------------------------------------------------------------------------- despejo do banco

def _documentos_de(valor: Any) -> Iterable[dict]:
    if isinstance(valor, dict) and "id" in valor and ("data" in valor or "version" in valor):
        yield valor
    elif isinstance(valor, dict):
        for chave in ("documents", "docs", "documentos", "items"):
            if isinstance(valor.get(chave), list):
                for item in valor[chave]:
                    yield from _documentos_de(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from _documentos_de(item)


def ler_despejos(caminhos: Iterable[Path]) -> dict[str, dict]:
    """Devolve {id: {"data", "version"}} dos documentos encontrados nos arquivos de despejo.

    Aceita um objeto por linha (formato de db_list e db_query), uma lista ou um objeto com a lista
    dentro. Linhas que não são JSON (cabeçalho, marcações) são ignoradas.
    """
    docs: dict[str, dict] = {}
    for caminho in caminhos:
        texto = Path(caminho).read_text(encoding="utf-8")
        try:
            achados = list(_documentos_de(json.loads(texto)))
        except json.JSONDecodeError:
            achados = []
            for linha in texto.splitlines():
                linha = linha.strip().rstrip(",")
                if not linha.startswith("{"):
                    continue
                try:
                    achados.extend(_documentos_de(json.loads(linha)))
                except json.JSONDecodeError:
                    continue
        for doc in achados:
            ident = str(doc.get("id", "")).split("/")[-1]
            if ident:
                docs[ident] = {"data": doc.get("data"), "version": doc.get("version")}
    return docs


def capas_do_banco(docs: dict[str, dict]) -> dict:
    capas = (docs.get("capas") or {}).get("data") or {}
    return {"folhas": dict(capas.get("folhas") or {}), "capas": dict(capas.get("capas") or {})}


# ----------------------------------------------------------------------------- restaurar

def restaurar(despejos: list[Path], dados: Path) -> int:
    docs = ler_despejos(despejos)
    meta_doc = (docs.get("meta") or {}).get("data")
    if not isinstance(meta_doc, dict) or "meta" not in meta_doc:
        print("O banco ainda não tem coleta gravada (documento dados/meta ausente).")
        return 3
    versao, partes = meta_doc.get("versao"), int(meta_doc.get("partes") or 0)
    imoveis: list = []
    for n in range(partes):
        parte = (docs.get(f"imoveis-{n:03d}") or {}).get("data")
        if not isinstance(parte, dict) or parte.get("versao") != versao:
            raise Erro(f"a parte imoveis-{n:03d} falta no despejo ou é de outra versão; leia a coleção de novo")
        imoveis.extend(parte.get("imoveis") or [])
    if len(imoveis) != int(meta_doc.get("total") or 0):
        raise Erro(f"o banco diz {meta_doc.get('total')} imóveis e as partes somam {len(imoveis)}")
    dados.mkdir(parents=True, exist_ok=True)

    def gravar(nome: str, valor: Any) -> None:
        (dados / nome).write_text(json.dumps(valor, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    gravar("imoveis.json", imoveis)
    gravar("meta.json", meta_doc["meta"])
    gravar("mudancas.json", ((docs.get("mudancas") or {}).get("data") or {}).get("mudancas") or [])
    feed = ((docs.get("feed") or {}).get("data") or {}).get("feed")
    if feed is not None:
        gravar("feed.json", feed)
    capas = capas_do_banco(docs)
    gravar("capas-publicadas.json", sorted(f"{ident}.webp" for ident in capas["capas"]))
    print(f"Dados restaurados em {dados}: {len(imoveis)} imóveis, versão {versao}, "
          f"{len(capas['capas'])} capas já guardadas.")
    return 0


# ----------------------------------------------------------------------------- folhas de capas

def _vivos(dados: Path) -> list[dict]:
    imoveis = ler_json(dados / "imoveis.json")
    if not isinstance(imoveis, list):
        raise Erro("imoveis.json deveria ser uma lista")
    return [i for i in imoveis if isinstance(i, dict) and i.get("status") in STATUS_VIVOS]


def folhas(dados: Path, saida: Path, despejos: list[Path], agora: dt.datetime) -> int:
    from PIL import Image  # só este subcomando precisa do Pillow

    capas = capas_do_banco(ler_despejos(despejos))
    vivos = sorted(_vivos(dados), key=lambda i: (-(i.get("nota") or 0), i["id"]))
    novas = [i["id"] for i in vivos
             if i["id"] not in capas["capas"] and (dados / "fotos" / f"{i['id']}.webp").is_file()]
    saida.mkdir(parents=True, exist_ok=True)
    for velho in saida.glob("f*.webp"):
        velho.unlink()
    registro: dict[str, dict] = {}
    carimbo = agora.astimezone(BRT).strftime("%Y%m%d%H%M")
    for n in range(0, len(novas), PECAS_POR_FOLHA):
        lote = novas[n:n + PECAS_POR_FOLHA]
        colunas = min(COLUNAS, len(lote))
        linhas = math.ceil(len(lote) / colunas)
        folha = Image.new("RGB", (colunas * PECA[0], linhas * PECA[1]), (226, 232, 226))
        usados: list[str] = []
        for ident in lote:
            try:
                with Image.open(dados / "fotos" / f"{ident}.webp") as img:
                    peca = img.convert("RGB")
                    if peca.size != PECA:
                        peca = _encaixar(peca, Image)
                    pos = len(usados)
                    folha.paste(peca, ((pos % colunas) * PECA[0], (pos // colunas) * PECA[1]))
                    usados.append(ident)
            except OSError as e:
                print(f"  capa ignorada ({ident}): {e}", file=sys.stderr)
        if not usados:
            continue
        linhas = math.ceil(len(usados) / colunas)
        if linhas * PECA[1] != folha.height:
            folha = folha.crop((0, 0, folha.width, linhas * PECA[1]))
        ident_folha = f"f{carimbo}-{n // PECAS_POR_FOLHA + 1}"
        arquivo = saida / f"{ident_folha}.webp"
        folha.save(arquivo, "WEBP", quality=80, method=6)
        registro[ident_folha] = {"arquivo": str(arquivo.resolve()), "colunas": colunas, "linhas": linhas,
                                 "largura": PECA[0], "altura": PECA[1], "ids": usados}
    (saida / "folhas.json").write_text(json.dumps(registro, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not registro:
        print("Nenhuma capa nova: nada a enviar.")
        return 0
    print(f"{sum(len(f['ids']) for f in registro.values())} capas novas em {len(registro)} folha(s). "
          "Olhe cada folha antes de enviar e depois envie com upload_asset:")
    for ident_folha, f in registro.items():
        arq = Path(f["arquivo"])
        print(f"  {ident_folha}  {arq}  ({len(f['ids'])} capas, {arq.stat().st_size} bytes, "
              f"sha256 {hashlib.sha256(arq.read_bytes()).hexdigest()})")
    print("Confira o sha256 devolvido pelo envio com o de cada folha antes de registrar o id com --folha.")
    return 0


def _encaixar(img, Image):
    """Recorta ao centro na proporção da peça e redimensiona."""
    alvo = PECA[0] / PECA[1]
    w, h = img.size
    if w / h > alvo:
        novo_w = int(h * alvo)
        img = img.crop(((w - novo_w) // 2, 0, (w - novo_w) // 2 + novo_w, h))
    else:
        novo_h = int(w / alvo)
        img = img.crop((0, (h - novo_h) // 2, w, (h - novo_h) // 2 + novo_h))
    return img.resize(PECA, Image.LANCZOS)


# ----------------------------------------------------------------------------- plano de gravação

def _partes(imoveis: list, limite: int) -> list[list]:
    partes: list[list] = [[]]
    usado = 0
    for imovel in imoveis:
        t = tamanho(imovel) + 1
        if t > limite:
            raise Erro(f"o imóvel {imovel.get('id')} sozinho passa do limite de {limite} bytes por documento")
        if partes[-1] and usado + t > limite:
            partes.append([])
            usado = 0
        partes[-1].append(imovel)
        usado += t
    return partes


def plano(dados: Path, saida: Path, despejos: list[Path], folhas_enviadas: dict[str, str],
          agora: dt.datetime, limite_doc: int = LIMITE_DOC) -> int:
    docs_banco = ler_despejos(despejos)
    imoveis = ler_json(dados / "imoveis.json")
    meta = ler_json(dados / "meta.json")
    if not isinstance(imoveis, list) or not isinstance(meta, dict):
        raise Erro("imoveis.json deve ser uma lista e meta.json um objeto")
    if meta.get("exemplo"):
        raise Erro("estes são dados de demonstração (meta.exemplo): eles não vão para o banco")
    mudancas = ler_json(dados / "mudancas.json") if (dados / "mudancas.json").exists() else []
    feed = ler_json(dados / "feed.json") if (dados / "feed.json").exists() else None
    cortadas = max(0, len(mudancas) - MAX_MUDANCAS)
    if cortadas:
        mudancas = sorted(mudancas, key=lambda m: str(m.get("quando", "")))[-MAX_MUDANCAS:]

    versao = hashlib.sha256((compacto(canonico(imoveis)) + "|" + str(meta.get("gerado_em"))).encode("utf-8")).hexdigest()[:12]
    partes = _partes(imoveis, limite_doc)
    vivos = {i["id"] for i in imoveis if isinstance(i, dict) and i.get("status") in STATUS_VIVOS}

    # capas: o que já estava no banco, menos o que saiu de cena, mais as folhas enviadas agora
    capas = capas_do_banco(docs_banco)
    registro = ler_json(saida / "folhas.json") if (saida / "folhas.json").exists() else {}
    sem_envio = []
    for ident_folha, f in registro.items():
        asset = folhas_enviadas.get(ident_folha)
        if not asset:
            sem_envio.append(ident_folha)
            continue
        capas["folhas"][ident_folha] = {"asset": asset, "colunas": f["colunas"], "linhas": f["linhas"],
                                        "largura": f["largura"], "altura": f["altura"], "total": len(f["ids"])}
        for pos, ident in enumerate(f["ids"]):
            capas["capas"][ident] = [ident_folha, pos]
    desconhecidas = sorted(set(folhas_enviadas) - set(registro))
    if desconhecidas:
        raise Erro(f"folha(s) sem registro em folhas.json: {', '.join(desconhecidas)}")
    capas["capas"] = {i: v for i, v in sorted(capas["capas"].items()) if i in vivos and v[0] in capas["folhas"]}
    em_uso = {v[0] for v in capas["capas"].values()}
    assets_sem_uso = sorted(f["asset"] for k, f in capas["folhas"].items() if k not in em_uso and f.get("asset"))
    capas["folhas"] = {k: f for k, f in sorted(capas["folhas"].items()) if k in em_uso}

    novos: list[tuple[str, dict]] = []
    for n, parte in enumerate(partes):
        novos.append((f"imoveis-{n:03d}", {"versao": versao, "parte": n, "partes": len(partes), "imoveis": parte}))
    novos.append(("mudancas", {"versao": versao, "mudancas": mudancas}))
    if feed is not None:
        novos.append(("feed", {"versao": versao, "feed": feed}))
    novos.append(("capas", capas))
    novos.append(("meta", {"versao": versao, "partes": len(partes), "total": len(imoveis),
                           "gravado_em": agora.astimezone(BRT).isoformat(timespec="seconds"), "meta": meta}))

    saida.mkdir(parents=True, exist_ok=True)
    for velho in saida.glob("doc-*.json"):
        velho.unlink()
    chamadas: list[list[dict]] = [[]]
    peso = 0
    iguais = []
    for ident, conteudo in novos:
        antigo = docs_banco.get(ident)
        if ident != "meta" and antigo and antigo.get("data") is not None and canonico(antigo["data"]) == canonico(conteudo):
            iguais.append(ident)
            continue
        t = tamanho(conteudo)
        if t > 250_000:
            raise Erro(f"o documento {COLECAO}/{ident} ficou com {t} bytes; o banco aceita 256 KiB")
        arquivo = saida / f"doc-{ident}.json"
        arquivo.write_text(compacto(conteudo), encoding="utf-8")
        op = {"op": "set", "path": f"{COLECAO}/{ident}", "file_path": str(arquivo.resolve())}
        if antigo and antigo.get("version"):
            op["ifVersion"] = int(antigo["version"])
        if chamadas[-1] and (peso + t > LIMITE_CHAMADA or len(chamadas[-1]) >= ARQUIVOS_POR_CHAMADA):
            chamadas.append([])
            peso = 0
        chamadas[-1].append(op)
        peso += t
    apagar = [{"op": "delete", "path": f"{COLECAO}/{ident}", "ifVersion": int(d["version"])}
              for ident, d in sorted(docs_banco.items())
              if ident.startswith("imoveis-") and ident[8:].isdigit() and int(ident[8:]) >= len(partes) and d.get("version")]
    resumo = {
        "versao": versao, "imoveis": len(imoveis), "vivos": len(vivos), "partes": len(partes),
        "documentos_a_gravar": sum(len(c) for c in chamadas), "chamadas": len([c for c in chamadas if c]),
        "sem_mudanca": iguais, "capas_no_mapa": len(capas["capas"]), "folhas_no_mapa": len(capas["folhas"]),
        "folhas_sem_envio": sem_envio, "mudancas_cortadas": cortadas,
    }
    resultado = {"slug_do_app": None, "gravar": [c for c in chamadas if c], "apagar": apagar,
                 "assets_sem_uso": assets_sem_uso, "resumo": resumo}
    (saida / "plano.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Plano em {saida / 'plano.json'}: versão {versao}, {len(imoveis)} imóveis em {len(partes)} parte(s), "
          f"{resumo['documentos_a_gravar']} documento(s) em {resumo['chamadas']} chamada(s), "
          f"{len(apagar)} a apagar, {len(capas['capas'])} capas no mapa.")
    if sem_envio:
        print(f"Atenção: folha(s) sem id de asset informado, capas fora do mapa nesta rodada: {', '.join(sem_envio)}")
    return 0


# ----------------------------------------------------------------------------- linha de comando

def _agora(texto: str | None) -> dt.datetime:
    if texto:
        valor = dt.datetime.fromisoformat(texto)
        return valor if valor.tzinfo else valor.replace(tzinfo=BRT)
    return dt.datetime.now(tz=BRT)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Coleta para o banco do app e de volta.")
    sub = p.add_subparsers(dest="comando", required=True)
    r = sub.add_parser("restaurar", help="recria a pasta de dados a partir do banco")
    r.add_argument("--despejo", nargs="+", type=Path, required=True)
    r.add_argument("--dados", type=Path, required=True)
    f = sub.add_parser("folhas", help="monta as folhas de capas novas")
    f.add_argument("--dados", type=Path, required=True)
    f.add_argument("--saida", type=Path, required=True)
    f.add_argument("--despejo", nargs="*", type=Path, default=[])
    f.add_argument("--agora")
    g = sub.add_parser("plano", help="prepara os documentos e a ordem de gravação")
    g.add_argument("--dados", type=Path, required=True)
    g.add_argument("--saida", type=Path, required=True)
    g.add_argument("--despejo", nargs="*", type=Path, default=[])
    g.add_argument("--folha", action="append", default=[], metavar="FOLHA=ASSET")
    g.add_argument("--limite-doc", type=int, default=LIMITE_DOC)
    g.add_argument("--agora")
    a = p.parse_args(argv)
    try:
        if a.comando == "restaurar":
            return restaurar(a.despejo, a.dados)
        if a.comando == "folhas":
            return folhas(a.dados, a.saida, a.despejo, _agora(a.agora))
        enviadas = {}
        for item in a.folha:
            if "=" not in item:
                raise Erro(f"--folha espera FOLHA=ASSET, veio: {item}")
            chave, valor = item.split("=", 1)
            enviadas[chave.strip()] = valor.strip()
        return plano(a.dados, a.saida, a.despejo, enviadas, _agora(a.agora), a.limite_doc)
    except Erro as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
