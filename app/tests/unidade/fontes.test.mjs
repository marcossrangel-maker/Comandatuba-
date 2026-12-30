// Outros anúncios do mesmo imóvel: uma linha por data, lance mínimo e site.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = {
  location: { hostname: "exemplo.com.br", hash: "" },
  document: { documentElement: { getAttribute: () => null } },
  addEventListener() {},
};
const { linhasDeOutrasFontes, nomeDoSite, resumoDasFontes, separarIguais } = await import("../../js/telas/detalhe/fontes-calculo.js");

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

test("valor igual à avaliação é avisado, menos quando este anúncio também traz esse lance", () => {
  const outros = [lj(1, { lance_min: 15000000, proxima_data: "2027-01-31T23:59:00-03:00" }), lj(2, { lance_min: 4500000, proxima_data: "2026-12-31T10:00:00-03:00" })];
  const naAvaliacao = (extra) => linhas(outros, extra).filter((l) => l.naAvaliacao).map((l) => l.lance);
  assert.deepEqual(naAvaliacao({ avaliacao: 15000000 }), ["R$ 15.000.000"]);
  assert.deepEqual(naAvaliacao({ avaliacao: null }), []);
  assert.deepEqual(naAvaliacao({ avaliacao: 4500000 }), [], "é o lance deste anúncio, não uma confusão");
});

test("anúncios sem data nem valor vão para uma lista só, com o site de cada um", () => {
  const r = linhas([
    lj(1, { lance_min: 4500000, proxima_data: "2026-12-31T10:00:00-03:00" }),
    lj(2, { lance_min: 15000000, proxima_data: "2027-01-31T23:59:00-03:00" }),
    lj(3, {}),
    lj(4, {}),
    { url: "https://www.exemplo-de-leiloes.com.br/b" },
  ]);
  const { aVista, iguais, vazios } = separarIguais(r);
  assert.equal(aVista.length, 2);
  assert.deepEqual(iguais, []);
  assert.deepEqual(vazios.map((v) => v.site), ["exemplo-de-leiloes.com.br", "Leilões Judiciais", "Leilões Judiciais"]);
  assert.equal(
    resumoDasFontes(r),
    "O mesmo imóvel aparece em mais 5 anúncios: 1 repete a data e o valor deste, 1 traz data ou valor diferente e 3 não informam nenhum dos dois.",
  );
  // Quem informa só um dos dois não repete data e valor.
  assert.equal(resumoDasFontes(linhas([lj(1, { lance_min: 4500000 })])), "O mesmo imóvel aparece em mais 1 anúncio: 1 não contradiz este.");
  // Este anúncio sem data ou sem valor: o outro não tem o que repetir, mesmo informando os dois.
  const outro = [lj(1, { lance_min: 900000, proxima_data: "2027-02-01T10:00:00-03:00" })];
  const semLance = linhasDeOutrasFontes({ avaliacao: 900000, pracas: [{ numero: 1, data: "2027-02-01T10:00:00-03:00", lance_min: null }], outras_fontes: outro });
  assert.deepEqual([semLance[0].difere, semLance[0].repete, semLance[0].naAvaliacao], ["", false, true]);
  assert.equal(resumoDasFontes(semLance), "O mesmo imóvel aparece em mais 1 anúncio: 1 não contradiz este.");
  const semNada = linhasDeOutrasFontes({
    outras_fontes: [lj(1, { lance_min: 500000, proxima_data: "2027-02-01T10:00:00-03:00" }), lj(2, { lance_min: 700000, proxima_data: "2027-03-01T10:00:00-03:00" })],
  });
  assert.equal(resumoDasFontes(semNada), "O mesmo imóvel aparece em mais 2 anúncios: 2 não contradizem este.");
  // Os vazios não contam para recolher os demais.
  assert.equal(separarIguais(linhas([1, 2, 3, 4, 5, 6].map((n) => lj(n, n > 1 ? {} : { lance_min: 4500000 })))).aVista.length, 1);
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
