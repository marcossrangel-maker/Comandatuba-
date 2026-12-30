/** Anúncios que a coleta reuniu em um registro só (js/nucleo/reunidos.js). */
import test from "node:test";
import assert from "node:assert/strict";
import { catalogoPorImovel, comAbsorvidos, documentoDoImovel, idNoBanco } from "../../js/nucleo/reunidos.js";
import { vistosParaMostrar } from "../../js/nucleo/vistos.js";
import { montarItens } from "../../js/telas/catalogo/agenda.js";
import { deIso } from "../../js/dominio/imovel.js";

const AGORA = deIso("2026-12-29T09:00:00-03:00");
const novo = { id: "novo", titulo: "Sítio", status: "aberto", modalidade: "judicial", pracas: [], sinais: [], outras_fontes: [{ id: "antigo" }, { fonte: "x" }, { id: "outro" }] };
const outro = { id: "outro", titulo: "Chácara", status: "aberto", pracas: [], sinais: [], outras_fontes: [] };
const dados = () => comAbsorvidos(new Map([["novo", novo], ["outro", outro]]));

test("reunidos: o id absorvido leva ao registro atual, e o que ainda existe não muda", () => {
  const porId = dados();
  assert.equal(porId.get("antigo"), novo);
  assert.equal(porId.get("outro"), outro);
  assert.deepEqual([...porId.keys()], ["novo", "outro", "antigo"]);
  assert.equal(comAbsorvidos(new Map([["a", { id: "a" }]])).size, 1, "registro sem outras_fontes");
});

test("reunidos: quem acompanhava o anúncio absorvido acompanha o registro atual", () => {
  const porId = dados();
  const gravado = new Map([["antigo", { id: "antigo", notas: "minha nota" }], ["sumiu", { id: "sumiu" }]]);
  const catalogo = catalogoPorImovel(gravado, porId);
  assert.deepEqual([...catalogo.keys()], ["novo", "sumiu"]);
  assert.deepEqual(catalogo.get("novo"), { id: "novo", notas: "minha nota", gravado_como: "antigo" });
  assert.equal(idNoBanco("novo", gravado, porId), "antigo", "a gravação vai para o documento que existe");
  assert.equal(idNoBanco("sumiu", gravado, porId), "sumiu");
  assert.equal(idNoBanco("outro", gravado, porId), "outro", "ainda não acompanhado: id próprio");
});

test("reunidos: com os dois ids no catálogo ficam os dois itens", () => {
  const gravado = new Map([["novo", { id: "novo", notas: "a" }], ["antigo", { id: "antigo", notas: "b" }]]);
  const catalogo = catalogoPorImovel(gravado, dados());
  assert.deepEqual([...catalogo.values()], [...gravado.values()]);
  assert.equal(idNoBanco("antigo", gravado, dados()), "antigo");
});

test("reunidos: pedido e análise feitos com o id antigo aparecem no registro atual e no Catálogo", () => {
  const porId = dados();
  const doAntigo = { id: "antigo", status: "pendente" };
  assert.equal(documentoDoImovel([doAntigo], "novo", porId), doAntigo);
  assert.equal(documentoDoImovel([doAntigo, { id: "novo" }], "novo", porId).id, "novo", "o do próprio id prevalece");
  assert.equal(documentoDoImovel([{ id: "outro" }], "novo", porId), null, "anúncio que segue separado é outro imóvel");
  assert.equal(documentoDoImovel([doAntigo], undefined, porId), null);
  const [item] = montarItens({ documentos: catalogoPorImovel(new Map([["antigo", { id: "antigo" }]]), porId).values(), porId, dadosOk: true, pedidos: [doAntigo], agora: AGORA });
  assert.deepEqual([item.id, item.imovel, item.fora, item.dd.situacao], ["novo", novo, null, "pendente"]);
});

test("reunidos: em Vistos recentemente o imóvel aparece uma vez, e some quando acompanhado", () => {
  const porId = dados();
  const vistos = [{ id: "antigo", em: "2026-12-29" }, { id: "novo", em: "2026-12-28" }];
  assert.deepEqual(vistosParaMostrar({ vistos, porId, catalogo: new Map(), limite: 8 }), [novo]);
  assert.deepEqual(vistosParaMostrar({ vistos, porId, catalogo: new Map([["novo", {}]]), limite: 8 }), []);
});
