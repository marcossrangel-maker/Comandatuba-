// Imagens de um imóvel: a capa guardada (peça de uma folha) e as fotos do anúncio.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = {
  location: { hostname: "exemplo.com.br", hash: "" },
  document: { documentElement: { getAttribute: () => null } },
  addEventListener() {},
};
const { imagensExibiveis, pecaValida, recorteDaPeca } = await import("../../js/nucleo/imagens.js");

const PECA = { url: "/_blob/2c98f5f2f90cfbe6f648bbe94e82e29a", colunas: 8, linhas: 5, coluna: 7, linha: 4, largura: 336, altura: 224 };
const REMOTA = "https://www.example.com/a.jpg";

function noArtefato(fn) {
  window.claude = { use() {} };
  try {
    return fn();
  } finally {
    delete window.claude;
  }
}

test("a capa guardada vem antes das fotos do anúncio", () => {
  const lista = imagensExibiveis({ capa: PECA, fotos: [REMOTA] });
  assert.deepEqual(lista.map((i) => i.chave), ["/_blob/2c98f5f2f90cfbe6f648bbe94e82e29a#7,4", REMOTA]);
  assert.deepEqual(lista[0].peca, PECA);
  assert.equal(lista[1].peca, null);
});

test("no artefato sobra só a capa: as fotos de outros endereços são bloqueadas", () => {
  const lista = noArtefato(() => imagensExibiveis({ capa: PECA, fotos: [REMOTA] }));
  assert.equal(lista.length, 1);
  assert.equal(lista[0].url, PECA.url);
});

test("sem capa e sem foto a lista fica vazia", () => {
  assert.deepEqual(imagensExibiveis({ fotos: [] }), []);
  assert.deepEqual(imagensExibiveis(null), []);
  assert.deepEqual(imagensExibiveis({ capa: null }), []);
});

test("peça malformada é ignorada", () => {
  const ruins = [
    { ...PECA, url: "https://exemplo.com/folha.webp" },
    { ...PECA, url: "/_blob/../segredo" },
    { ...PECA, url: '/_blob/abc"onerror=x' },
    { ...PECA, coluna: 8 },
    { ...PECA, linha: -1 },
    { ...PECA, colunas: 0 },
    { ...PECA, largura: 0 },
    { ...PECA, altura: "224" },
    [PECA],
    "peca",
  ];
  for (const ruim of ruins) assert.equal(pecaValida(ruim), null, JSON.stringify(ruim));
  assert.deepEqual(imagensExibiveis({ capa: ruins[0], fotos: [REMOTA] }).map((i) => i.chave), [REMOTA]);
});

test("o recorte aponta para a peça dentro da folha, com folga na borda", () => {
  assert.deepEqual(recorteDaPeca(PECA), { viewBox: "2352.5 896.5 335 223", larguraDaFolha: 2688, alturaDaFolha: 1120 });
  assert.equal(recorteDaPeca({ ...PECA, coluna: 0, linha: 0 }).viewBox, "0.5 0.5 335 223");
});
