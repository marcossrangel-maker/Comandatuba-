// Geometria da vinheta de mapa e busca de municípios. Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { caixaDoCaminho, prepararMapa, prepararMunicipios, recorte } from "../../js/nucleo/mapa.js";

const ler = (nome) => JSON.parse(readFileSync(new URL(`../../ref/${nome}`, import.meta.url), "utf8"));
const mapa = prepararMapa(ler("sp-mapa.json"));
const ATIBAIA = 3504107;

test("a caixa de um caminho usa os extremos das coordenadas", () => {
  assert.deepEqual([...caixaDoCaminho("M10 20L30 5L15 40Z")], [10, 5, 30, 40]);
});

test("os 645 municípios têm recorte que contém a sede e o município inteiro", () => {
  assert.equal(mapa.formas.length, 645);
  for (const forma of mapa.formas) {
    const r = recorte(mapa, forma.i);
    const [x, y, l, a] = r.caixa;
    assert.ok(forma.caixa[0] >= x - 0.1 && forma.caixa[2] <= x + l + 0.1, `largura de ${forma.i}`);
    assert.ok(forma.caixa[1] >= y - 0.1 && forma.caixa[3] <= y + a + 0.1, `altura de ${forma.i}`);
    assert.ok(r.vizinhos.length > 0, `vizinhos de ${forma.i}`);
  }
});

test("Atibaia: distância plausível até a capital, cache e recorte menor sob medida", () => {
  const r = recorte(mapa, ATIBAIA);
  assert.ok(Math.abs(r.capital.km - 49) < 6, `veio ${r.capital.km}`);
  assert.equal(recorte(mapa, ATIBAIA), r);
  assert.ok(recorte(mapa, ATIBAIA, { largura: 80 }).caixa[2] < r.caixa[2]);
});

test("município fora da malha não tem recorte", () => {
  assert.equal(recorte(mapa, 3300100), null);
  assert.equal(recorte(null, ATIBAIA), null);
});

test("a lista de municípios cobre toda a malha", () => {
  const municipios = prepararMunicipios(ler("municipios.json"));
  assert.equal(municipios.porIbge.get(ATIBAIA).nome, "Atibaia");
  for (const forma of mapa.formas) assert.ok(municipios.porIbge.has(forma.i), `sem nome: ${forma.i}`);
});
