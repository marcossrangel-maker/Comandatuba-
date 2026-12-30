/** Vistos recentemente (js/nucleo/vistos.js) e o número da aba Catálogo (js/ui/BarraAbas.js). */
import test from "node:test";
import assert from "node:assert/strict";
import { comVisita, LIMITE_DE_VISTOS, normalizarVistos, vistosParaMostrar } from "../../js/nucleo/vistos.js";
import { ABAS, nomeDaAba } from "../../js/ui/BarraAbas.js";
import { temPrazoCurto } from "../../js/telas/catalogo/agenda.js";
import { deIso } from "../../js/dominio/imovel.js";

const AGORA = deIso("2026-12-29T09:00:00-03:00");
const visto = (id, em) => ({ id, em });

test("vistos: lista ausente ou estranha não quebra", () => {
  for (const v of [undefined, null, "x", {}, [null, 3, {}, visto("Id Ruim", "2026-12-29T08:00:00-03:00"), visto("a", "ontem")]]) {
    assert.deepEqual(normalizarVistos(v), []);
  }
  assert.deepEqual(
    normalizarVistos([visto("a", "2026-12-27"), { ...visto("b", "2026-12-28"), outro: 1 }, visto("a", "2026-12-29")]),
    [visto("a", "2026-12-29"), visto("b", "2026-12-28")],
    "sem repetir, do mais recente para o mais antigo, só com os campos conhecidos",
  );
});

test("vistos: a visita vai para o alto e a lista tem limite", () => {
  let lista = [];
  for (let n = 0; n < 15; n += 1) lista = comVisita(lista, `i${n}`, AGORA + n * 1000);
  assert.equal(lista.length, LIMITE_DE_VISTOS);
  assert.equal(lista[0].id, "i14");
  assert.equal(lista.at(-1).id, "i3");
  const denovo = comVisita(lista, "i5", AGORA + 5 * 60000);
  assert.deepEqual([denovo[0], denovo.length], [visto("i5", "2026-12-29T09:05:00-03:00"), LIMITE_DE_VISTOS]);
});

test("vistos: mesmo imóvel em menos de 1 minuto não grava de novo", () => {
  const lista = comVisita(undefined, "a", AGORA);
  assert.equal(comVisita(lista, "a", AGORA + 59000), null);
  assert.equal(comVisita(lista, "a", AGORA + 60000)[0].em, "2026-12-29T09:01:00-03:00");
  assert.equal(comVisita(lista, "../x", AGORA), null);
});

test("vistos: some da tela o acompanhado e o que saiu dos dados", () => {
  const porId = new Map(["a", "b", "c"].map((id) => [id, { id }]));
  const vistos = [visto("a", "2026-12-29"), visto("saiu", "2026-12-28"), visto("b", "2026-12-27"), visto("c", "2026-12-26")];
  const ids = (extra) => vistosParaMostrar({ vistos, porId, catalogo: new Map([["a", {}]]), limite: 8, ...extra }).map((i) => i.id);
  assert.deepEqual(ids(), ["b", "c"]);
  assert.deepEqual(ids({ limite: 1 }), ["b"]);
});

test("aba Catálogo: nome lido e conta barata antes da completa", () => {
  const aba = (rota) => ABAS.find((a) => a.rota === rota);
  assert.equal(nomeDaAba(aba("catalogo"), 1), "Catálogo, 1 item precisa de decisão");
  assert.equal(nomeDaAba(aba("catalogo"), 2), "Catálogo, 2 itens precisam de decisão");
  assert.equal(nomeDaAba(aba("catalogo"), 0), "Catálogo");
  assert.equal(nomeDaAba(aba("novidades"), 3), "Novidades, 3 novidades");
  const com = (data, doc = {}) =>
    temPrazoCurto({ documentos: [{ id: "a", ...doc }], porId: new Map([["a", { id: "a", status: "aberto", pracas: [{ data }] }]]), agora: AGORA });
  assert.equal(com("2027-01-05T10:00:00-03:00"), true);
  assert.equal(com("2027-01-06T10:00:00-03:00"), false);
  assert.equal(com("2026-12-20T10:00:00-03:00"), false);
  assert.equal(com("2027-01-05T10:00:00-03:00", { etapa: "descartado" }), false);
  assert.equal(temPrazoCurto({ documentos: [{ id: "b", resumo: { proxima_data: "2026-12-30" } }], porId: new Map(), agora: AGORA }), true, "vale o resumo");
});
