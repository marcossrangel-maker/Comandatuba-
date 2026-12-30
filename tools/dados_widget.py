#!/usr/bin/env python3
"""Monta os dados do widget Android a partir do relatório da rodada.

Uso:
    python tools/dados_widget.py --relatorio data/relatorios/relatorio.json \
        --widget widget --saida widget/data.json [--documento ARQ] [--agora ISO]

O resultado tem só o que o widget desenha:

- ``at``: quando os dados foram publicados (a rotina do widget troca pela hora da execução dela).
  É por ele que o widget avisa que os dados envelheceram (49 horas sem publicação);
- ``coleta``: quando a coleta foi feita (o ``gerado_em`` do relatório), em UTC. A rotina do widget
  só publica coleta de até 20 horas, e ``dias`` começa no dia dela;
- ``novos``: achados novos nas buscas que notificam (zero na primeira coleta, que é a base). Quem
  chama ``montar`` pode informar a contagem exata, feita contra o que o usuário já viu no app;
- ``dias``: quantos leilões das buscas e do catálogo há em cada dia, do dia da coleta (horário de
  Brasília) até 14 dias depois. Conta todos, mesmo os que não couberam em ``itens``;
- ``itens``: os próximos leilões (acompanhados primeiro, depois os das buscas), com data, tipo,
  local ("Município · NNN km", a distância até a capital), lance e endereço do anúncio. Quando
  outro anúncio do mesmo imóvel marca o leilão antes (``data_divergente``), a data, o endereço e o
  lance (se houver) são os dele: avisar tarde é pior que avisar cedo.

Limites: cada texto cabe no tamanho que a rotina do widget aceita (LIMITES, ou ``--limites``), a
lista tem até 30 itens e o arquivo até 16 KB. Endereço que não é https, passa de 400 bytes ou é
de um site fora de ``hosts`` (em ``widget.json``) sai vazio: a linha aparece sem toque.

``--documento`` grava também o documento ``dados/widget`` do banco do app, ``{versao, widget}``,
que a rotina do widget lê e publica.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

MAX_ITENS = 30
MAX_BYTES = 16 * 1024
MAX_LINK = 400
JANELA_DIAS = 15  # o dia da coleta e os 14 seguintes
BRT = timezone(timedelta(hours=-3))
SEPARADOR = " · "
LIMITES = {"tipo": 10, "local": 30, "lance": 10}
TIPOS = {
    "sitio": "Sítio", "chacara": "Chácara", "fazenda": "Fazenda", "haras": "Haras",
    "gleba": "Gleba", "area_rural": "Área rural", "terreno": "Terreno",
}


class Erro(Exception):
    """Falha que o usuário pode corrigir."""


def dinheiro(valor) -> str:
    """Valor em reais, curto: R$ 180 mil, R$ 1,65 mi, R$ 17,9 mi."""
    if not isinstance(valor, (int, float)) or isinstance(valor, bool) or valor <= 0:
        return ""
    if valor >= 999_500_000:
        return "R$ " + _casas(valor / 1e9) + " bi"
    if valor >= 999_500:
        return "R$ " + _casas(valor / 1e6) + " mi"
    if valor >= 1_000:
        return f"R$ {round(valor / 1000)} mil"
    return f"R$ {round(valor)}"


def _casas(n: float) -> str:
    texto = f"{n:.2f}" if n < 10 else f"{n:.1f}" if n < 100 else f"{n:.0f}"
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def cortar(texto, limite: int) -> str:
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= limite else texto[: max(1, limite - 1)].rstrip() + "…"


def local(municipio, km, limite: int) -> str:
    """"Município · NNN km" quando cabe no limite; senão só o município."""
    nome = " ".join(str(municipio or "").replace(SEPARADOR.strip(), " ").split())
    if isinstance(km, (int, float)) and not isinstance(km, bool) and 0 <= km < 10_000:
        par = f"{nome}{SEPARADOR}{round(km)} km"
        if len(par) <= limite:
            return par
    return cortar(nome, limite)


def link_permitido(url, hosts: set[str]) -> str:
    if not isinstance(url, str) or len(url.encode("utf-8")) > MAX_LINK:
        return ""
    partes = urlsplit(url)
    if partes.scheme != "https" or partes.netloc not in hosts or not partes.path.startswith("/"):
        return ""
    if any(c in url for c in ' "<>\\') or "%20" in url or "+" in url:
        return ""
    return url


def _instante(valor) -> datetime | None:
    try:
        quando = datetime.fromisoformat(str(valor))
    except ValueError:
        return None
    return quando if quando.tzinfo else quando.replace(tzinfo=BRT)


def _utc(quando: datetime) -> str:
    return quando.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def montar(relatorio: dict, hosts: set[str], agora: datetime, limites: dict | None = None,
           novos: int | None = None) -> dict:
    """``agora`` é o momento da publicação; a coleta é o ``gerado_em`` do relatório.

    ``novos``, quando informado, substitui a contagem do relatório (que é por dia, não por instante).
    """
    limites = {**LIMITES, **(limites or {})}
    coleta = _instante(relatorio.get("gerado_em"))
    if coleta is None:
        raise Erro("o relatório não diz quando foi gerado (gerado_em)")
    resumo = relatorio.get("resumo") or {}
    primeira = bool(resumo.get("carga_inicial"))
    hoje = coleta.astimezone(BRT).date()
    dias = [0] * JANELA_DIAS
    itens = []
    for p in relatorio.get("proximos") or []:
        if not isinstance(p, dict):
            continue
        outro = p.get("data_divergente") if isinstance(p.get("data_divergente"), dict) else {}
        data = outro.get("data") or p.get("proxima_data")
        quando = _instante(data)
        if quando is None or not p.get("municipio"):
            continue
        k = (quando.astimezone(BRT).date() - hoje).days
        if 0 <= k < JANELA_DIAS:
            dias[k] += 1
        if len(itens) < MAX_ITENS:
            itens.append({
                "quando": str(data),
                "tipo": cortar(TIPOS.get(p.get("tipo"), "Imóvel"), limites["tipo"]),
                "local": local(p["municipio"], p.get("dist_capital_km"), limites["local"]),
                "lance": cortar(dinheiro(outro.get("lance_min") or p.get("lance_min")), limites["lance"]),
                "seguido": bool(p.get("acompanhado")),
                "link": link_permitido(outro.get("url"), hosts) or link_permitido(p.get("url"), hosts),
            })
    dados = {
        "at": _utc(agora),
        "coleta": _utc(coleta),
        # a primeira coleta é a base inicial: nada nela conta como novidade
        "novos": max(0, int(novos)) if novos is not None
        else 0 if primeira else int(resumo.get("novos_para_notificar") or 0),
        "dias": dias,
        "itens": itens,
    }
    while len(json.dumps(dados, ensure_ascii=False).encode("utf-8")) > MAX_BYTES and dados["itens"]:
        dados["itens"].pop()
    return dados


def medir(dados: dict) -> dict:
    """Maior texto de cada chave dos itens, para comparar com os limites da rotina."""
    limites = {}
    for item in dados.get("itens") or []:
        for chave in LIMITES:
            limites[chave] = max(limites.get(chave, 1), len(str(item.get(chave) or "")))
    return limites


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="monta os dados do widget Android")
    ap.add_argument("--relatorio", required=True, type=Path)
    ap.add_argument("--widget", required=True, type=Path, help="pasta com widget.json (lista hosts)")
    ap.add_argument("--saida", required=True, type=Path)
    ap.add_argument("--documento", type=Path,
                    help="grava também o documento dados/widget do banco do app: {versao, widget}")
    ap.add_argument("--limites", type=Path, help="JSON {chave: caracteres}")
    ap.add_argument("--agora", help="momento da publicação, em ISO com fuso (padrão: agora)")
    args = ap.parse_args(argv)
    try:
        relatorio = json.loads(args.relatorio.read_text("utf-8"))
        hosts = set(json.loads((args.widget / "widget.json").read_text("utf-8")).get("hosts") or [])
        limites = json.loads(args.limites.read_text("utf-8")) if args.limites else None
        agora = datetime.fromisoformat(args.agora) if args.agora else datetime.now(timezone.utc)
        if agora.tzinfo is None:
            raise Erro("--agora precisa de fuso (por exemplo -03:00)")
        if relatorio.get("exemplo"):
            raise Erro("o relatório é de dados fictícios: o widget só recebe dados reais")
        dados = montar(relatorio, hosts, agora, limites)
    except (OSError, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    except Erro as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", "utf-8")
    if args.documento:
        args.documento.parent.mkdir(parents=True, exist_ok=True)
        documento = {"versao": dados["coleta"], "widget": dados}
        args.documento.write_text(json.dumps(documento, ensure_ascii=False) + "\n", "utf-8")
    print(f"{args.saida}: {len(dados['itens'])} na lista, {sum(dados['dias'])} leilões em 14 dias, "
          f"{dados['novos']} novos, {args.saida.stat().st_size} bytes. "
          f"Maiores textos: {json.dumps(medir(dados), ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
