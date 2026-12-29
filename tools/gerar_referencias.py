#!/usr/bin/env python3
"""Gera as tabelas de referência de municípios paulistas usadas pelo coletor e pelo app.

Entradas (baixadas à parte, não versionadas):
  municipios.csv            github.com/kelvins/municipios-brasileiros (coordenadas das sedes)
  pf_brasil-municipios.csv  github.com/paulofreitas/geodata-br (micro e mesorregiões do IBGE)
  pf_brasil-mesorregioes.csv, pf_brasil-microrregioes.csv
  sp_simpl.json             malha municipal de SP (github.com/tbrugz/geodata-br, dados do IBGE),
                            simplificada com mapshaper (-clean rewind -simplify dp 6% keep-shapes)

Saídas:
  collector/garimpo/dados/municipios_sp.json
  app/ref/sp-mapa.json

Uso: python tools/gerar_referencias.py <pasta_com_as_entradas>
"""
import csv
import json
import math
import os
import sys

SE = (-23.5505, -46.6333)  # Praça da Sé, marco zero da capital
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def haversine_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(h))


def main(pasta):
    ler = lambda nome: list(csv.DictReader(open(os.path.join(pasta, nome), encoding="utf-8")))
    coords = {r["codigo_ibge"]: r for r in ler("municipios.csv") if r["codigo_uf"] == "35"}
    divisao = {r["id"]: r for r in ler("pf_brasil-municipios.csv") if r["id_estado"] == "35"}
    meso = {r["id"]: r["nome"] for r in ler("pf_brasil-mesorregioes.csv") if r["id_estado"] == "35"}
    micro = {r["id"]: r["nome"] for r in ler("pf_brasil-microrregioes.csv") if r["id_estado"] == "35"}

    municipios = []
    for ibge, c in sorted(coords.items(), key=lambda kv: kv[1]["nome"]):
        d = divisao[ibge]
        lat, lon = float(c["latitude"]), float(c["longitude"])
        municipios.append(
            {
                "ibge": int(ibge),
                "nome": c["nome"],
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "dist_capital_km": round(haversine_km(SE, (lat, lon))),
                "mesorregiao": meso[d["id_mesorregiao"]],
                "microrregiao": micro[d["id_microrregiao"]],
                "ddd": c["ddd"],
            }
        )
    destino = os.path.join(RAIZ, "collector", "garimpo", "dados", "municipios_sp.json")
    with open(destino, "w", encoding="utf-8") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(m, ensure_ascii=False, separators=(",", ":")) for m in municipios) + "\n]\n")
    print("municipios:", len(municipios), "->", destino)

    # Mapa: projeção equirretangular com correção de latitude, viewBox de 1000 de largura
    geo = json.load(open(os.path.join(pasta, "sp_simpl.json"), encoding="utf-8"))
    lon_min, lat_min, lon_max, lat_max = -53.12, -25.33, -44.15, -19.77
    k_lon = math.cos(math.radians((lat_min + lat_max) / 2))
    escala = 1000 / ((lon_max - lon_min) * k_lon)
    altura = round((lat_max - lat_min) * escala)

    def proj(lon, lat):
        return round((lon - lon_min) * k_lon * escala, 1), round((lat_max - lat) * escala, 1)

    def anel(pontos):
        saida, anterior = [], None
        for lon, lat in pontos:
            p = proj(lon, lat)
            if p != anterior:
                saida.append(p)
                anterior = p
        if len(saida) < 3:
            return ""
        return "M" + "L".join(f"{x:g},{y:g}" for x, y in saida) + "Z"

    por_ibge = {m["ibge"]: m for m in municipios}
    formas = []
    for f in geo["features"]:
        ibge = int(f["properties"]["id"])
        g = f["geometry"]
        poligonos = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        d = "".join(anel(a) for pol in poligonos for a in pol)
        m = por_ibge[ibge]
        x, y = proj(m["lon"], m["lat"])
        formas.append({"i": ibge, "x": x, "y": y, "d": d})
    formas.sort(key=lambda s: s["i"])
    mapa = {
        "viewBox": [1000, altura],
        "capital": dict(zip(("x", "y"), proj(SE[1], SE[0]))),
        "km_por_unidade": round(111.32 / escala, 4),
        "formas": formas,
    }
    destino = os.path.join(RAIZ, "app", "ref", "sp-mapa.json")
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(mapa, fh, ensure_ascii=False, separators=(",", ":"))
    print("mapa:", len(formas), "formas ->", destino, os.path.getsize(destino), "bytes")


if __name__ == "__main__":
    main(sys.argv[1])
