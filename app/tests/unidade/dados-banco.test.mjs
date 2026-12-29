/** Coleta guardada no banco do artefato: montagem coerente e localização das capas. */
import test from "node:test";
import assert from "node:assert/strict";
import {
  capaDoImovel,
  ehParteDeImoveis,
  estiloDaCapa,
  idsDaColeta,
  lerColecaoDeDados,
  montarColeta,
  normalizarCapas,
} from "../../js/nucleo/dados-banco.js";

const ASSET = "2c98f5f2f90cfbe6f648bbe94e82e29a";

function coleta(extra = {}) {
  return {
    meta: { versao: "v1", partes: 2, total: 3, gravado_em: "2026-12-29T16:45:34-03:00", meta: { total: 3, exemplo: false } },
    "imoveis-000": { versao: "v1", parte: 0, partes: 2, imoveis: [{ id: "a" }, { id: "b" }] },
    "imoveis-001": { versao: "v1", parte: 1, partes: 2, imoveis: [{ id: "c" }] },
    mudancas: { versao: "v1", mudancas: [{ id: "a", tipo: "novo" }] },
    capas: { folhas: { f1: { asset: ASSET, colunas: 8, linhas: 5, largura: 336, altura: 224 } }, capas: { a: ["f1", 0], c: ["f1", 39] } },
    ...extra,
  };
}

test("monta a coleta quando todas as partes são da mesma versão", () => {
  const r = montarColeta(coleta());
  assert.equal(r.situacao, "ok");
  assert.deepEqual(r.imoveis.map((i) => i.id), ["a", "b", "c"]);
  assert.equal(r.versao, "v1");
  assert.equal(r.meta.total, 3);
  assert.equal(r.mudancas.length, 1);
  assert.equal(r.gravadoEm, "2026-12-29T16:45:34-03:00");
  assert.deepEqual(Object.keys(r.capas.capas), ["a", "c"]);
});

test("aceita Map e objeto simples", () => {
  const r = montarColeta(new Map(Object.entries(coleta())));
  assert.equal(r.situacao, "ok");
  assert.equal(r.imoveis.length, 3);
});

test("banco sem meta é coleta vazia, não erro", () => {
  assert.equal(montarColeta({}).situacao, "vazio");
  assert.equal(montarColeta(new Map()).situacao, "vazio");
  assert.equal(montarColeta(null).situacao, "vazio");
});

test("parte de outra versão, parte ausente ou total divergente deixam a coleta incompleta", () => {
  assert.equal(montarColeta(coleta({ "imoveis-001": { versao: "v0", imoveis: [{ id: "c" }] } })).situacao, "incompleto");
  assert.equal(montarColeta(coleta({ "imoveis-001": undefined })).situacao, "incompleto");
  assert.equal(montarColeta(coleta({ meta: { versao: "v1", partes: 2, total: 9, meta: {} } })).situacao, "incompleto");
  assert.equal(montarColeta(coleta({ meta: { partes: 2 } })).situacao, "incompleto");
  assert.equal(montarColeta(coleta({ meta: { versao: "v1", partes: 0 } })).situacao, "incompleto");
});

test("histórico e capas ausentes não impedem a carga", () => {
  const r = montarColeta(coleta({ mudancas: undefined, capas: undefined }));
  assert.equal(r.situacao, "ok");
  assert.deepEqual(r.mudancas, []);
  assert.deepEqual(r.capas, { folhas: {}, capas: {} });
});

test("ids esperados de uma coleta", () => {
  assert.deepEqual(idsDaColeta(2), ["meta", "mudancas", "capas", "imoveis-000", "imoveis-001"]);
  assert.equal(ehParteDeImoveis("imoveis-012"), true);
  assert.equal(ehParteDeImoveis("imoveis-12"), false);
  assert.equal(ehParteDeImoveis("meta"), false);
});

test("mapa de capas descarta folha malformada e peça fora da grade", () => {
  const capas = normalizarCapas({
    folhas: {
      boa: { asset: ASSET, colunas: 2, linhas: 2 },
      semArquivo: { colunas: 2, linhas: 2 },
      caminho: { asset: "../segredo", colunas: 2, linhas: 2 },
      grade: { asset: ASSET, colunas: 0, linhas: 2 },
    },
    capas: { a: ["boa", 3], b: ["boa", 4], c: ["semArquivo", 0], d: ["boa", -1], e: "boa", f: ["boa", 1.5], g: ["nada", 0] },
  });
  assert.deepEqual(Object.keys(capas.folhas), ["boa"]);
  assert.deepEqual(capas.capas, { a: ["boa", 3] });
  assert.equal(capas.folhas.boa.largura, 336);
  assert.deepEqual(normalizarCapas(null), { folhas: {}, capas: {} });
  assert.deepEqual(normalizarCapas("x"), { folhas: {}, capas: {} });
});

test("capa do imóvel: endereço do arquivo, coluna e linha", () => {
  const capas = normalizarCapas(coleta().capas);
  assert.deepEqual(capaDoImovel(capas, "c"), { url: `/_blob/${ASSET}`, colunas: 8, linhas: 5, coluna: 7, linha: 4, largura: 336, altura: 224 });
  assert.equal(capaDoImovel(capas, "a").coluna, 0);
  assert.equal(capaDoImovel(capas, "zzz"), null);
  assert.equal(capaDoImovel(null, "a"), null);
});

test("estilo da capa: posição em porcentagem, inclusive em folha de uma coluna", () => {
  const capas = normalizarCapas(coleta().capas);
  const estilo = estiloDaCapa(capaDoImovel(capas, "c"));
  assert.equal(estilo.backgroundSize, "800% 500%");
  assert.equal(estilo.backgroundPosition, "100.0000% 100.0000%");
  assert.equal(estilo.backgroundImage, `url("/_blob/${ASSET}")`);
  const unica = estiloDaCapa({ url: "/_blob/x", colunas: 1, linhas: 1, coluna: 0, linha: 0 });
  assert.equal(unica.backgroundPosition, "0% 0%");
  assert.equal(estiloDaCapa(null), null);
  const meio = estiloDaCapa({ url: "/_blob/x", colunas: 8, linhas: 5, coluna: 3, linha: 2 });
  assert.equal(meio.backgroundPosition, "42.8571% 50.0000%");
});

test("leitura da coleção: devolve documentos, respeita o limite de tempo e repassa falhas", async () => {
  const docs = Object.entries(coleta()).map(([id, dados]) => ({ id, data: () => dados }));
  const db = { collection: (nome) => ({ get: async () => (nome === "dados" ? { docs, metadata: { fromCache: false } } : { docs: [] }) }) };
  const lido = await lerColecaoDeDados(db);
  assert.equal(lido.documentos.size, 5);
  assert.equal(lido.doCache, false);
  assert.equal(montarColeta(lido.documentos).situacao, "ok");

  const lento = { collection: () => ({ get: () => new Promise(() => {}) }) };
  await assert.rejects(lerColecaoDeDados(lento, { limiteMs: 20 }), /tempo/);

  const quebrado = { collection: () => ({ get: () => Promise.reject({ code: "revoked", message: "sem acesso" }) }) };
  await assert.rejects(lerColecaoDeDados(quebrado, { limiteMs: 500 }), /sem acesso/);
});
