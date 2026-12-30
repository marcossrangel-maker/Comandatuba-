"""Custos da due diligence: os mesmos números de ``app/js/dominio/custos.js``."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from garimpo.dd.catalogo import carregar_catalogo
from garimpo.dd.custos import centavos, estimar_custos, itens_de_custo

CATALOGO = carregar_catalogo()
CUSTOS_JS = Path(__file__).resolve().parents[2] / "app" / "js" / "dominio" / "custos.js"


def valores(resultado):
    return {i["id"]: i["valor"] for i in resultado["itens"]}


def test_padroes_do_catalogo_como_no_teste_js():
    r = estimar_custos(500000, "judicial", CATALOGO)
    assert valores(r)["comissao"] == 25000 and valores(r)["itbi"] == 10000
    assert r["base"] == 500000 and r["total"] == 535000
    assert set(r) == {"base", "itens", "total"}
    assert all({"id", "titulo", "valor", "nota"} <= set(i) <= {"id", "titulo", "valor", "nota", "confirmar"}
               for i in r["itens"])
    # texto simples na nota; o que falta conferir vem separado, sem colchetes
    itbi = next(i for i in r["itens"] if i["id"] == "itbi")
    assert itbi["confirmar"] and "[" not in itbi["nota"] + itbi["confirmar"]
    assert "confirmar" not in next(i for i in r["itens"] if i["id"] == "desocupacao")


def test_valores_informados_substituem_os_padroes():
    r = estimar_custos(300000, "judicial", CATALOGO,
                       {"itbi": 3, "registro": 4200.5, "georreferenciamento": 12000, "comissao": 5})
    assert valores(r)["itbi"] == 9000
    assert r["total"] == centavos(300000 + 15000 + 9000 + 4200.5 + 12000)


def test_item_sem_padrao_entra_zerado_com_a_nota_do_catalogo():
    r = estimar_custos(100000, "judicial", CATALOGO)
    registro = next(i for i in r["itens"] if i["id"] == "registro")
    assert registro["valor"] == 0
    assert registro["nota"] == next(i for i in CATALOGO.custos["itens"] if i["id"] == "registro")["nota"]


def test_modalidades():
    assert "comissao" not in valores(estimar_custos(1000, "venda_direta", CATALOGO))
    assert estimar_custos(1000, "outro", CATALOGO)["itens"] == []
    assert len(itens_de_custo(CATALOGO, None)) == len(CATALOGO.custos["itens"])
    assert itens_de_custo({}, "judicial") == []


@pytest.mark.parametrize("lance", [0, -1, None, float("nan"), float("inf"), "100", True])
def test_lance_invalido_nao_inventa_numero(lance):
    assert estimar_custos(lance, "judicial", CATALOGO) is None


def test_valor_informado_invalido_cai_no_padrao():
    r = estimar_custos(1000, "judicial", CATALOGO, {"comissao": -3, "itbi": "4", "registro": None})
    assert valores(r)["comissao"] == 50 and valores(r)["itbi"] == 20 and valores(r)["registro"] == 0


@pytest.mark.skipif(shutil.which("node") is None or not CUSTOS_JS.is_file(), reason="sem node ou sem o app")
def test_paridade_com_o_javascript(tmp_path):
    sorteio = random.Random(11)
    casos = []
    for _ in range(400):
        casos.append({
            "lance": round(sorteio.uniform(0.01, 5_000_000), sorteio.choice([0, 1, 2, 3])) or 1,
            "modalidade": sorteio.choice(["judicial", "extrajudicial", "venda_direta", "licitacao", "outro"]),
            "valores": {k: round(sorteio.uniform(0, 9), 3) for k in ("comissao", "itbi") if sorteio.random() < 0.5}
            | ({"registro": round(sorteio.uniform(0, 9000), 3)} if sorteio.random() < 0.5 else {}),
        })
    casos += [{"lance": v, "modalidade": "judicial", "valores": {}} for v in (0.1, 1.005, 100.25, 2.675)]
    roteiro = tmp_path / "paridade.mjs"
    roteiro.write_text(
        f"import {{ calcularCustos }} from {json.dumps(CUSTOS_JS.as_uri())};\n"
        "import { readFileSync } from 'node:fs';\n"
        "const { casos, custos } = JSON.parse(readFileSync(0, 'utf8'));\n"
        "console.log(JSON.stringify(casos.map((c) => { const r = calcularCustos({ ...c, custos });\n"
        "  return r && { base: r.lance, total: r.total, itens: r.linhas.map((l) => [l.id, l.valor]) }; })));\n",
        encoding="utf-8")
    saida = subprocess.run(["node", str(roteiro)], input=json.dumps({"casos": casos, "custos": CATALOGO.custos}),
                           capture_output=True, text=True, timeout=60, check=True).stdout
    for caso, js in zip(casos, json.loads(saida), strict=True):
        py = estimar_custos(caso["lance"], caso["modalidade"], CATALOGO, caso["valores"])
        assert {"base": py["base"], "total": py["total"], "itens": [[i["id"], i["valor"]] for i in py["itens"]]} == js, caso
