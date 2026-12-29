import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { calcularCustos, lanceParaTotal, simularParcelamento, itensDeCusto, centavos } from "../../js/dominio/custos.js";

const catalogo = JSON.parse(readFileSync(fileURLToPath(new URL("../../data/regras.json", import.meta.url)), "utf8"));
const custos = catalogo.custos;

test("itens por modalidade: comissão não entra em venda direta", () => {
  assert.ok(itensDeCusto(custos, "judicial").some((i) => i.id === "comissao"));
  assert.equal(itensDeCusto(custos, "venda_direta").some((i) => i.id === "comissao"), false);
  assert.deepEqual(itensDeCusto(null, "judicial"), []);
});

test("total com os padrões do catálogo: lance + 5% de comissão + 2% de ITBI", () => {
  const r = calcularCustos({ lance: 500000, custos, modalidade: "judicial", areaHa: 5, avaliacao: 1000000 });
  assert.equal(r.linhas.find((l) => l.id === "comissao").valor, 25000);
  assert.equal(r.linhas.find((l) => l.id === "itbi").valor, 10000);
  assert.equal(r.adicionais, 35000);
  assert.equal(r.total, 535000);
  assert.equal(r.totalPorHa, 107000);
  assert.equal(r.pctAvaliacao, 53.5);
  assert.equal(r.acrescimoPct, 7);
  assert.ok(r.linhas.every((l) => l.padrao));
});

test("valores editados substituem os padrões e somam os fixos", () => {
  const r = calcularCustos({
    lance: 300000,
    custos,
    modalidade: "judicial",
    valores: { itbi: 3, registro: 4200.5, georreferenciamento: 12000, comissao: 5 },
  });
  assert.equal(r.linhas.find((l) => l.id === "itbi").valor, 9000);
  assert.equal(r.linhas.find((l) => l.id === "itbi").padrao, false);
  assert.equal(r.total, centavos(300000 + 15000 + 9000 + 4200.5 + 12000));
});

test("lance inválido devolve null; área e avaliação ausentes não inventam número", () => {
  assert.equal(calcularCustos({ lance: 0, custos, modalidade: "judicial" }), null);
  assert.equal(calcularCustos({ lance: NaN, custos }), null);
  const r = calcularCustos({ lance: 1000, custos, modalidade: "judicial" });
  assert.equal(r.totalPorHa, null);
  assert.equal(r.pctAvaliacao, null);
});

test("lance máximo para um total desejado é o inverso do cálculo", () => {
  const valores = { registro: 5000 };
  const lance = lanceParaTotal({ totalDesejado: 600000, custos, modalidade: "judicial", valores });
  const total = calcularCustos({ lance, custos, modalidade: "judicial", valores }).total;
  assert.ok(total <= 600000, `total ${total}`);
  assert.ok(600000 - total < 0.05, `folga ${600000 - total}`);
  assert.equal(lanceParaTotal({ totalDesejado: 4000, custos, modalidade: "judicial", valores }), null);
  assert.equal(lanceParaTotal({ totalDesejado: 0, custos }), null);
});

test("parcelamento: limites vêm do catálogo e o que sai deles é apontado", () => {
  const regra = custos.parcelamento_judicial;
  const padrao = simularParcelamento({ lance: 400000, regra });
  assert.equal(padrao.entradaPct, regra.entrada_min_pct);
  assert.equal(padrao.entrada, 100000);
  assert.equal(padrao.saldo, 300000);
  assert.equal(padrao.parcelas, regra.parcelas_max);
  assert.equal(padrao.valorParcela, 10000);
  assert.deepEqual(padrao.problemas, []);
  const fora = simularParcelamento({ lance: 400000, entradaPct: 10, parcelas: 48, regra });
  assert.deepEqual(fora.problemas, ["entrada_baixa", "parcelas_demais"]);
  const avista = simularParcelamento({ lance: 400000, entradaPct: 100, parcelas: 1, regra });
  assert.equal(avista.saldo, 0);
  assert.equal(avista.valorParcela, 0);
  assert.equal(simularParcelamento({ lance: 0, regra }), null);
  assert.equal(simularParcelamento({ lance: 1000, regra: null }), null);
});
