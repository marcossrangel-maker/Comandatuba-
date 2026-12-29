// Outros anúncios do mesmo imóvel, agrupados por site.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = {
  location: { hostname: "exemplo.com.br", hash: "" },
  document: { documentElement: { getAttribute: () => null } },
  addEventListener() {},
};
const { agruparOutrasFontes, MAX_LINKS_ABERTOS } = await import("../../js/telas/detalhe/fontes-calculo.js");

const lj = (n, extra = {}) => ({ fonte: "leiloes-dados", url: `https://www.leiloesjudiciais.com.br/lote/1034${n}/2306${n}`, ...extra });

test("agrupa pelo site, o maior grupo primeiro, e recolhe os grupos longos", () => {
  const outras = [
    { url: "https://www.superbid.net/oferta/1", lance_min: 4500000, proxima_data: "2026-12-31T10:00:00-03:00" },
    ...Array.from({ length: 5 }, (_, n) => lj(10 + n, { lance_min: 4500000, proxima_data: "2027-02-01T16:00:00-03:00" })),
    { url: "https://www.grupolance.com.br/sp/a", lance_min: 15000000 },
    { url: "https://www.grupolance.com.br/sp/b" },
  ];
  const grupos = agruparOutrasFontes(outras, { lance: 4500000 });
  assert.deepEqual(grupos.map((g) => [g.dominio, g.itens.length, g.recolhido, g.resumo]), [
    ["leiloesjudiciais.com.br", 5, true, "5 anúncios"],
    ["grupolance.com.br", 2, false, "2 anúncios"],
    ["superbid.net", 1, false, "1 anúncio"],
  ]);
  assert.equal(grupos[0].itens[0].apoio, "mesmo valor · seg, 1 fev 2027 · 16h");
  assert.equal(grupos[1].itens[0].apoio, "R$ 15 mi");
  assert.equal(grupos[1].itens[1].apoio, "");
  assert.ok(MAX_LINKS_ABERTOS >= 2);
});

test("ignora endereço inseguro, repetido ou malformado", () => {
  const grupos = agruparOutrasFontes([
    { url: "http://www.exemplo.com.br/a" },
    { url: "javascript:alert(1)" },
    { url: "https://www.megaleiloes.com.br/x" },
    { url: "https://www.megaleiloes.com.br/x" },
    null,
    "texto",
    {},
  ]);
  assert.deepEqual(grupos.map((g) => [g.dominio, g.itens.length]), [["megaleiloes.com.br", 1]]);
  assert.deepEqual(agruparOutrasFontes(undefined), []);
});
