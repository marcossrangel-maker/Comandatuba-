// Regra das fotos e das rotas. Simula o navegador com um window mínimo antes de importar os módulos.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = {
  location: { hostname: "exemplo.com.br", hash: "" },
  document: { documentElement: { getAttribute: () => null } },
  addEventListener() {},
};
const { fotoValida, fotosExibiveis, urlDaFoto, urlSegura } = await import("../../js/nucleo/plataforma.js");
const { interpretar, hrefDe } = await import("../../js/nucleo/rotas.js");
const { carregarDados } = await import("../../js/nucleo/dados.js");

const LOCAL = "fotos/ld-ab12.webp";
const REMOTA = "https://www.example.com/a.jpg";

function noArtefato(fn) {
  window.claude = { use() {} };
  try {
    return fn();
  } finally {
    delete window.claude;
  }
}

test("capa local aponta para data/ e aparece em qualquer ambiente", () => {
  assert.match(urlDaFoto(LOCAL), /\/app\/data\/fotos\/ld-ab12\.webp$/);
  assert.match(noArtefato(() => urlDaFoto(LOCAL)), /\/app\/data\/fotos\/ld-ab12\.webp$/);
});

test("foto https só aparece fora do artefato", () => {
  assert.equal(urlDaFoto(REMOTA), REMOTA);
  assert.equal(noArtefato(() => urlDaFoto(REMOTA)), null);
  const imovel = { fotos: [REMOTA, LOCAL] };
  assert.equal(fotosExibiveis(imovel).length, 2);
  assert.equal(noArtefato(() => fotosExibiveis(imovel)).length, 1);
});

test("entradas perigosas ou estranhas são recusadas", () => {
  for (const ruim of ["http://a.com/b.jpg", "//a.com/b.jpg", "/etc/a.png", "../a.png", "fotos/../../a.png", "javascript:alert(1)", "data:image/png;base64,AA", "fotos/a.svg", "fotos/a", "", null, 7]) {
    assert.equal(fotoValida(ruim), null, String(ruim));
  }
  assert.equal(urlSegura("http://a.com"), null);
  assert.deepEqual(fotosExibiveis(null), []);
});

test("rotas: simples, com id e desconhecidas", () => {
  assert.deepEqual(interpretar("#imovel-caixa-123"), { nome: "imovel", id: "caixa-123", hash: "#imovel-caixa-123" });
  assert.equal(interpretar("#dd-x").nome, "dd");
  assert.equal(interpretar("").nome, "explorar");
  assert.equal(interpretar("#/a/b").nome, "explorar");
  assert.equal(hrefDe("imovel", "x-1"), "#imovel-x-1");
});

test("fonte remota: a capa local aponta para a pasta remota; sem ela, valem os arquivos do app", async (t) => {
  const original = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = original;
  });
  const conteudo = (url) => (url.endsWith("imoveis.json") ? [{ id: "x-1", fotos: [LOCAL, REMOTA] }] : url.endsWith("meta.json") ? {} : []);
  globalThis.fetch = async (url) => new Response(JSON.stringify(conteudo(url)));
  const remoto = await carregarDados({ fonteRemota: "https://dados.example.com/garimpo" });
  assert.equal(remoto.origem.tipo, "remoto");
  assert.deepEqual(remoto.porId.get("x-1").fotos, [`https://dados.example.com/garimpo/${LOCAL}`, REMOTA]);

  globalThis.fetch = async (url) => {
    if (url.startsWith("https://")) throw new Error("fora do ar");
    return new Response(JSON.stringify(conteudo(url)));
  };
  const embutido = await carregarDados({ fonteRemota: "https://dados.example.com/garimpo" });
  assert.equal(embutido.origem.tipo, "embutido");
  assert.deepEqual(embutido.porId.get("x-1").fotos, [LOCAL, REMOTA]);
});
