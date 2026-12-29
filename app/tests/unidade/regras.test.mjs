import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { prepararRegras, regrasDaModalidade, checklistDaModalidade, regrasDosSinais } from "../../js/nucleo/regras.js";
import { SINAIS } from "../../js/dominio/formato.js";

const caminho = fileURLToPath(new URL("../../data/regras.json", import.meta.url));
const bruto = JSON.parse(readFileSync(caminho, "utf8"));
const catalogo = prepararRegras(structuredClone(bruto));

test("o catálogo embutido é válido e cobre todos os sinais do app", () => {
  assert.ok(catalogo);
  assert.ok(catalogo.regras.length >= 20);
  for (const sinal of SINAIS) assert.ok(catalogo.porSinal.get(sinal), `falta regra para o sinal ${sinal}`);
  assert.match(catalogo.conferidoEm, /^\d{4}-\d{2}-\d{2}$/);
  assert.ok(catalogo.aviso.length > 20);
});

test("toda referência tem link https e resumo rotulado; nada de travessão", () => {
  const texto = JSON.stringify(bruto);
  assert.equal(texto.includes("\u2014"), false);
  for (const r of catalogo.regras) {
    for (const b of r.base_legal) {
      assert.match(b.url, /^https:\/\//, `${r.id}: ${b.ref}`);
      assert.match(b.nota, /^Resumo: /, `${r.id}: ${b.ref}`);
      assert.equal(typeof b.verificado, "boolean");
    }
    for (const j of r.jurisprudencia) {
      assert.match(j.url, /^https:\/\//, `${r.id}: ${j.numero}`);
      assert.ok(j.tribunal && j.numero, `${r.id}: precedente sem tribunal ou número`);
      assert.equal(j.confirmado, true, `${r.id}: precedente não confirmado deve virar item de "confirmar"`);
    }
    for (const c of r.confirmar) assert.match(c, /^\[(VERIFICAR|CONFIRMAR): .+\]$/s, `${r.id}: ${c}`);
  }
});

test("filtros por modalidade e por sinais", () => {
  const judicial = regrasDaModalidade(catalogo, "judicial").map((r) => r.id);
  const direta = regrasDaModalidade(catalogo, "venda_direta").map((r) => r.id);
  assert.ok(judicial.includes("recurso_pendente"));
  assert.equal(direta.includes("recurso_pendente"), false);
  assert.ok(direta.includes("venda_direta_banco"));
  const lista = checklistDaModalidade(catalogo, "extrajudicial").map((i) => i.id);
  assert.ok(lista.includes("consolidacao"));
  assert.equal(lista.includes("autos_processo"), false);
  const doImovel = regrasDosSinais(catalogo, ["ocupado", "fracao_ideal", "inexistente"]);
  assert.deepEqual(doImovel.map((r) => r.id), ["fracao_ideal", "ocupado"]);
});

test("formato inesperado devolve null", () => {
  assert.equal(prepararRegras(null), null);
  assert.equal(prepararRegras({ regras: "x" }), null);
});
