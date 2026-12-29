#!/usr/bin/env python3
"""Empacota o código-fonte do projeto em um único arquivo JSON, um registro por linha.

Serve de cópia de segurança fora do GitHub: o arquivo gerado é publicado em um
artefato privado e pode ser restaurado com tools/desempacotar_fonte.py (ou com o
trecho reproduzido na própria página da cópia).

Uso:
    python tools/empacotar_fonte.py [--saida .backup]

Entram os arquivos versionados e os novos ainda não ignorados pelo .gitignore.
Ficam de fora arquivos acima de 3 MB e os que não pertencem ao projeto.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
import json
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
LIMITE_ARQUIVO = 3_000_000
IGNORAR_SUFIXOS = (".mht",)
NOME_PACOTE = "codigo-fonte.json"
# Só entra o que foi escrito para o projeto. Dados coletados de terceiros (pasta data/, amostras
# reais) ficam de fora: o estado durável da coleta vive no banco privado do app.
EXTRAS: tuple[str, ...] = ()

TRECHO_RESTAURAR = r'''python3 -I - "ARQUIVO_SALVO" /home/user/Comandatuba- <<'PY'
import base64, json, os, sys
origem, destino = sys.argv[1], os.path.abspath(sys.argv[2])
n = 0
for linha in open(origem, encoding="utf-8"):
    linha = linha.strip().rstrip(",")
    if not linha.startswith("{"):
        continue
    r = json.loads(linha)
    if "c" not in r:
        continue
    alvo = os.path.abspath(os.path.join(destino, r["c"]))
    if not alvo.startswith(destino + os.sep):
        raise SystemExit("caminho inválido: " + r["c"])
    os.makedirs(os.path.dirname(alvo), exist_ok=True)
    dados = base64.b64decode(r["b64"]) if "b64" in r else r["t"].encode("utf-8")
    with open(alvo, "wb") as f:
        f.write(dados)
    if r.get("x"):
        os.chmod(alvo, 0o755)
    n += 1
print(n, "arquivos restaurados em", destino)
PY'''


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(RAIZ), *args], check=True, capture_output=True, text=True
    ).stdout


def listar_arquivos() -> list[str]:
    saida = _git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    caminhos = {c for c in saida.split("\0") if c}
    for extra in EXTRAS:
        pasta = RAIZ / extra
        if pasta.is_dir():
            for arquivo in pasta.rglob("*"):
                if arquivo.is_file():
                    caminhos.add(arquivo.relative_to(RAIZ).as_posix())
    return [c for c in sorted(caminhos) if not c.lower().endswith(IGNORAR_SUFIXOS)]


def empacotar(pasta_saida: Path) -> dict:
    pasta_saida.mkdir(parents=True, exist_ok=True)
    try:
        commit = _git("rev-parse", "--short", "HEAD").strip()
    except subprocess.CalledProcessError:
        commit = ""
    try:
        sujo = bool(_git("status", "--porcelain").strip())
    except subprocess.CalledProcessError:
        sujo = False

    registros: list[str] = []
    fora: list[str] = []
    total_bytes = 0
    for caminho in listar_arquivos():
        arquivo = RAIZ / caminho
        if not arquivo.is_file() or arquivo.is_symlink():
            continue
        tamanho = arquivo.stat().st_size
        if tamanho > LIMITE_ARQUIVO:
            fora.append(f"{caminho} ({tamanho} bytes)")
            continue
        dados = arquivo.read_bytes()
        registro: dict = {"c": caminho}
        try:
            registro["t"] = dados.decode("utf-8")
        except UnicodeDecodeError:
            registro["b64"] = base64.b64encode(dados).decode("ascii")
        if os.access(arquivo, os.X_OK):
            registro["x"] = True
        registros.append(json.dumps(registro, ensure_ascii=False, separators=(",", ":")))
        total_bytes += tamanho

    agora = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).replace(microsecond=0)
    cabecalho = {
        "formato": "garimpo-fonte",
        "versao": 1,
        "gerado_em": agora.isoformat(),
        "commit": commit,
        "alteracoes_nao_registradas": sujo,
        "arquivos": len(registros),
        "bytes": total_bytes,
    }
    linhas = [json.dumps(cabecalho, ensure_ascii=False, separators=(",", ":")), *registros]
    pacote = pasta_saida / NOME_PACOTE
    with open(pacote, "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n")
        f.write(",\n".join(linhas))
        f.write("\n]\n")

    # confere que o arquivo gerado é JSON válido e completo
    conferido = json.loads(pacote.read_text(encoding="utf-8"))
    assert len(conferido) == len(registros) + 1

    (pasta_saida / "index.html").write_text(_pagina(cabecalho, fora), encoding="utf-8")
    cabecalho["pacote"] = str(pacote)
    cabecalho["tamanho_pacote"] = pacote.stat().st_size
    cabecalho["fora"] = fora
    return cabecalho


def _pagina(cab: dict, fora: list[str]) -> str:
    quando = dt.datetime.fromisoformat(cab["gerado_em"]).strftime("%d/%m/%Y às %Hh%M")
    aviso_fora = ""
    if fora:
        itens = "".join(f"<li>{html.escape(x)}</li>" for x in fora)
        aviso_fora = f"<h2>Arquivos que ficaram de fora</h2><ul>{itens}</ul>"
    estado = "com alterações ainda não registradas em commit" if cab["alteracoes_nao_registradas"] else "igual ao último commit"
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Garimpo Rural: cópia de segurança do código</title>
<meta name="claude:search" content="Cópia de segurança do código-fonte do Garimpo Rural, o monitor de leilões de imóveis rurais em São Paulo. A página informa a data da cópia, a quantidade de arquivos e o passo a passo para restaurar o código em um ambiente de trabalho. É uma página técnica simples, de texto, sem dados pessoais.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ --papel:#F6F8F5; --superficie:#FFFFFF; --tinta:#14211B; --tinta-2:#4F5E55; --linha:#DCE4DD; --mata:#0F6B4F; }}
@media (prefers-color-scheme: dark) {{ :root {{ --papel:#0E1512; --superficie:#161F1A; --tinta:#E8EFE9; --tinta-2:#AFBDB3; --linha:#28362E; --mata:#4CC39A; }} }}
* {{ box-sizing: border-box; }}
body {{ margin:0; background:var(--papel); color:var(--tinta); font:16px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width: 760px; margin: 0 auto; padding: 32px 20px 64px; }}
h1 {{ font-size: 26px; line-height:1.2; margin: 0 0 8px; }}
h2 {{ font-size: 18px; margin: 32px 0 8px; }}
p, li {{ color: var(--tinta-2); }}
.fatos {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin: 20px 0; padding:0; list-style:none; }}
.fatos li {{ background:var(--superficie); border:1px solid var(--linha); border-radius:14px; padding:12px 14px; }}
.fatos b {{ display:block; color:var(--tinta); font-size:18px; font-variant-numeric: tabular-nums; }}
pre {{ background:var(--superficie); border:1px solid var(--linha); border-radius:14px; padding:14px; overflow-x:auto; font-size:13px; line-height:1.45; color:var(--tinta); }}
code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
a {{ color: var(--mata); }}
</style>
</head>
<body>
<main>
<h1>Garimpo Rural: cópia de segurança do código</h1>
<p>Esta página guarda uma cópia integral do código do monitor de leilões de imóveis rurais (coletor, due diligence, aplicativo, widget e testes). Os dados coletados não entram aqui: ficam no banco privado do aplicativo. O mesmo código está no GitHub; esta cópia existe para o caso de o repositório ficar fora de alcance.</p>
<ul class="fatos">
<li><b>{quando}</b>data da cópia</li>
<li><b>{cab["arquivos"]}</b>arquivos</li>
<li><b>{cab["bytes"] / 1_000_000:.2f} MB</b>de código</li>
<li><b>{html.escape(cab["commit"] or "sem commit")}</b>commit de referência, {estado}</li>
</ul>
<h2>Como restaurar</h2>
<p>O arquivo <code>{NOME_PACOTE}</code>, publicado junto com esta página, é uma lista JSON com um registro por linha: <code>c</code> é o caminho do arquivo, <code>t</code> o conteúdo em texto (ou <code>b64</code>, quando binário) e <code>x</code> indica arquivo executável.</p>
<ol>
<li>Baixe o arquivo <code>{NOME_PACOTE}</code> deste artefato para o disco (leitura de arquivo do artefato pelo caminho, em modo de salvar em arquivo).</li>
<li>Execute o trecho abaixo, trocando <code>ARQUIVO_SALVO</code> pelo caminho do arquivo baixado.</li>
<li>Recrie o ambiente Python: <code>python3 -m venv .venv &amp;&amp; .venv/bin/pip install -r collector/requirements-dev.txt</code>.</li>
<li>Confira com <code>.venv/bin/python -m pytest collector/tests -q</code>.</li>
</ol>
<pre><code>{html.escape(TRECHO_RESTAURAR)}</code></pre>
{aviso_fora}
<h2>Depois que o GitHub estiver liberado</h2>
<p>Com o acesso de escrita ao repositório, o código passa a ser enviado para a branch de trabalho e esta cópia deixa de ser necessária.</p>
</main>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Empacota o código-fonte em um arquivo JSON de cópia de segurança.")
    ap.add_argument("--saida", default=str(RAIZ / ".backup"), help="pasta de saída (padrão: .backup)")
    args = ap.parse_args(argv)
    info = empacotar(Path(args.saida))
    print(f"{info['arquivos']} arquivos, {info['bytes']} bytes de conteúdo, pacote com {info['tamanho_pacote']} bytes")
    print("pacote:", info["pacote"])
    for item in info["fora"]:
        print("fora (acima do limite):", item)
    return 0


if __name__ == "__main__":
    sys.exit(main())
