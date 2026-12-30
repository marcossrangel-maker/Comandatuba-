// Outros anúncios do mesmo imóvel: uma linha por data, lance mínimo e site.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = {
  location: { hostname: "exemplo.com.br", hash: "" },
  document: { documentElement: { getAttribute: () => null } },
  addEventListener() {},
};
const { linhasDeOutrasFontes, nomeDoSite } = await import("../../js/telas/detalhe/fontes-calculo.js");

const PRINCIPAL = {
  lance_min: 4500000,
  proxima_data: "2026-12-31T10:00:00-03:00",
  pracas: [{ n: 1, data: "2026-12-31T10:00:00-03:00", lance_min: 4500000 }],
};
const linhas = (outras_fontes, extra) => linhasDeOutrasFontes({ ...PRINCIPAL, ...extra, outras_fontes });
const lj = (n, extra = {}) => ({ url: `https://www.leiloesjudiciais.com.br/lote/${n}`, ...extra });

test("uma linha por data, valor e site, em ordem de data e com a contagem de anúncios", () => {
  const r = linhas([
    ...[1, 2, 3].map((n) => lj(n, { lance_min: 4500000, proxima_data: "2027-02-01T16:00:00-03:00" })),
    { url: "https://www.grupolance.com.br/a", lance_min: 15000000 },
    { url: "https://www.superbid.net/oferta/1", lance_min: 4500000, proxima_data: "2026-12-31T10:00:00-03:00" },
    lj(4, { lance_min: 3000000, proxima_data: "2027-02-01T16:00:00-03:00" }),
    { url: "https://www.exemplo-de-leiloes.com.br/b" },
  ]);
  assert.deepEqual(r.map((l) => [l.data, l.lance, l.site, l.itens.length, l.difere]), [
    ["31/12/2026, 10h", "R$ 4.500.000", "Superbid", 1, ""],
    ["01/02/2027, 16h", "R$ 3.000.000", "Leilões Judiciais", 1, "Data e valor diferentes"],
    ["01/02/2027, 16h", "R$ 4.500.000", "Leilões Judiciais", 3, "Data diferente"],
    ["", "R$ 15.000.000", "Grupo Lance", 1, "Valor diferente"],
    ["", "", "exemplo-de-leiloes.com.br", 1, ""],
  ]);
});

test("não marca como diferente o que bate com alguma praça, sem hora ou por centavos", () => {
  const pracas = [...PRINCIPAL.pracas, { n: 2, data: "2027-01-20T10:00:00-03:00", lance_min: 2250000 }];
  const r = linhas(
    [
      lj(1, { lance_min: 2250000, proxima_data: "2027-01-20T10:00:00-03:00" }),
      lj(2, { lance_min: 4500100, proxima_data: "2026-12-31" }),
    ],
    { pracas },
  );
  assert.deepEqual(r.map((l) => l.difere), ["", ""]);
  const semNada = linhasDeOutrasFontes({ outras_fontes: [lj(1, { lance_min: 10, proxima_data: "2027-01-20" })] });
  assert.equal(semNada[0].difere, "", "sem valor no anúncio principal não há com o que comparar");
});

test("ignora endereço inseguro, repetido ou malformado", () => {
  const r = linhas([
    { url: "http://www.exemplo.com.br/a" },
    { url: "javascript:alert(1)" },
    { url: "https://www.megaleiloes.com.br/x" },
    { url: "https://www.megaleiloes.com.br/x" },
    null,
    "texto",
    {},
  ]);
  assert.deepEqual(r.map((l) => [l.site, l.itens.length]), [["Mega Leilões", 1]]);
  assert.deepEqual(linhas(undefined), []);
});

test("nome do site: conhecido, subdomínio e desconhecido", () => {
  assert.equal(nomeDoSite("https://www.superbid.net/x"), "Superbid");
  assert.equal(nomeDoSite("https://sp.superbid.net/x"), "Superbid");
  assert.equal(nomeDoSite("https://www.naosuperbid.net/x"), "naosuperbid.net");
});
