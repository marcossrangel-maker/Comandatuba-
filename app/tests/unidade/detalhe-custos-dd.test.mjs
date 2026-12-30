import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  comoEstimar,
  comValor,
  faltaOrcar,
  fraseDoTotal,
  itensDaConta,
  lerPercentual,
  lerQuantidade,
  rotuloDoTotal,
  valorEmUso,
  valoresValidos,
} from "../../js/telas/detalhe/custos-calculo.js";
import { lerProcesso } from "../../js/dominio/imovel.js";
import { achadosPrincipais, anexoAceito, documentosEmFrase, exemploDeProcesso, imovelDoPedido, tipoPeloNome } from "../../js/telas/detalhe/dd-calculo.js";

const { custos } = JSON.parse(readFileSync(new URL("../../data/regras.json", import.meta.url), "utf8"));

test("percentual: vírgula, ponto, meio da digitação e limites", () => {
  assert.deepEqual(lerPercentual("2,5"), { valor: 2.5, erro: "" });
  assert.deepEqual(lerPercentual("2.125"), { valor: 2.125, erro: "" });
  assert.deepEqual(lerPercentual("2,"), { valor: 2, erro: "" });
  assert.deepEqual(lerPercentual(" 0 %"), { valor: 0, erro: "" });
  assert.deepEqual(lerPercentual(""), { valor: null, erro: "" });
  assert.ok(lerPercentual("dois").erro);
  assert.ok(lerPercentual("1,2,3").erro);
  assert.ok(lerPercentual("101").erro);
  assert.equal(lerPercentual("100").erro, "");
});

test("quantidade de parcelas: inteiro a partir de 1", () => {
  assert.deepEqual(lerQuantidade("30"), { valor: 30, erro: "" });
  assert.deepEqual(lerQuantidade(""), { valor: null, erro: "" });
  for (const ruim of ["0", "1,5", "-3", "abc"]) assert.ok(lerQuantidade(ruim).erro, ruim);
});

test("valores editados: guarda só números válidos e volta ao padrão", () => {
  assert.deepEqual(valoresValidos({ a: 1, b: 0, c: -1, d: "2", e: NaN, f: null }), { a: 1, b: 0 });
  for (const ruim of [null, undefined, [1], "x"]) assert.deepEqual(valoresValidos(ruim), {});
  const antes = { a: 1 };
  assert.deepEqual(comValor(antes, "b", 0), { a: 1, b: 0 });
  assert.deepEqual(comValor(antes, "a", null), {});
  assert.deepEqual(antes, { a: 1 });
});

test("valor em uso distingue zero informado de valor ausente", () => {
  assert.equal(valorEmUso({ id: "x", padrao: null }, {}), null);
  assert.equal(valorEmUso({ id: "x", padrao: null }, { x: 0 }), 0);
  assert.equal(valorEmUso({ id: "x", padrao: 5 }, {}), 5);
});

test("modalidade desconhecida mostra todos os itens e avisa", () => {
  assert.equal(itensDaConta(custos, "venda_direta").itens.some((i) => i.id === "comissao"), false);
  assert.equal(itensDaConta(custos, "judicial").geral, false);
  for (const m of [undefined, null, "outro"]) {
    const r = itensDaConta(custos, m);
    assert.equal(r.geral, true);
    assert.equal(r.modalidade, undefined);
    assert.equal(r.itens.length, custos.itens.length);
  }
});

test("fora da soma: conta e nomeia só o que não tem valor; zero informado conta como orçado", () => {
  const itens = [
    { id: "a", titulo: "Comissão", padrao: 5 },
    { id: "b", titulo: "ITBI", valor: null },
    { id: "c", titulo: "Desocupação", valor: null },
    { id: "d", titulo: "Dívidas", valor: null },
  ];
  assert.deepEqual(faltaOrcar(itens, { d: 0 }), { quantos: 2, frase: "Fora desta soma: ITBI e desocupação." });
  assert.deepEqual(faltaOrcar(itens, { b: 1, d: 0 }), { quantos: 1, frase: "Fora desta soma: desocupação." });
  assert.deepEqual(faltaOrcar(itens, { b: 1, c: 1, d: 1 }), { quantos: 0, frase: "" });
  // Itens do catálogo entram pelo nome curto.
  assert.deepEqual(faltaOrcar(itensDaConta(custos, "judicial").itens, {}), {
    quantos: 5,
    frase: "Fora desta soma: registro, dívidas do imóvel, desocupação, georreferenciamento, regularização, reforma e outros gastos.",
  });
});

test("frase do total fala do valor que está no campo", () => {
  const p = { lance: 900000, total: 963000, minimo: 640000, maximo: 900000, parcial: false, venda: false };
  assert.equal(fraseDoTotal(p), "Com o seu máximo de R$ 900.000, o total estimado é R$ 963.000.");
  assert.equal(fraseDoTotal({ ...p, lance: 640000, total: 684800.5, parcial: true }), "Com o lance mínimo de R$ 640.000, a soma parcial é R$ 684.800,50.");
  assert.equal(fraseDoTotal({ ...p, lance: 700000, maximo: null }), "Com um lance de R$ 700.000, o total estimado é R$ 963.000.");
  assert.equal(fraseDoTotal({ ...p, lance: 640000, venda: true }), "Com o preço de venda de R$ 640.000, o total estimado é R$ 963.000.");
});

test("rótulo do total diz se é parcial e com que valor a conta foi feita", () => {
  const p = { lance: 900000, minimo: 640000, maximo: 900000, parcial: true, venda: false };
  assert.equal(rotuloDoTotal(p), "Soma parcial com o seu máximo");
  assert.equal(rotuloDoTotal({ ...p, lance: 640000 }), "Soma parcial com o lance mínimo");
  assert.equal(rotuloDoTotal({ ...p, lance: 700000, parcial: false }), "Total estimado com este lance");
  assert.equal(rotuloDoTotal({ ...p, lance: 640000, venda: true }), "Soma parcial com o preço de venda");
  assert.equal(rotuloDoTotal({ ...p, lance: 1, venda: true }), "Soma parcial com este preço");
});

test("como estimar: todo item sem valor de partida tem orientação, sem número inventado nem lei", () => {
  for (const item of custos.itens) {
    const texto = comoEstimar(item);
    assert.ok(texto, item.id);
    if (!item.como_estimar) assert.doesNotMatch(texto, /\d|%|R\$|\bart\.|\bLei\b/, item.id);
  }
  assert.equal(comoEstimar({ id: "registro", como_estimar: "texto do catálogo" }), "texto do catálogo");
  assert.equal(comoEstimar({ id: "desconhecido" }), "");
});

test("exemplo de processo: número da Justiça do anúncio, com dígito que confere", () => {
  const casos = [
    [{ modalidade: "judicial" }, ".8.26."],
    [{ modalidade: "judicial", ramo: "estadual" }, ".8.26."],
    [{ modalidade: "judicial", ramo: "trabalho" }, ".5.02."],
    [{ modalidade: "judicial", ramo: "trabalho", tribunal: "TRT2" }, ".5.02."],
    [{ modalidade: "judicial", ramo: "trabalho", tribunal: "TRT15" }, ".5.15."],
    [{ modalidade: "judicial", ramo: "federal" }, ".4.03."],
    [undefined, ".8.26."],
  ];
  for (const [imovel, trecho] of casos) {
    const exemplo = exemploDeProcesso(imovel);
    assert.ok(exemplo.includes(trecho), `${exemplo} devia ter ${trecho}`);
    assert.deepEqual([lerProcesso(exemplo).valor, lerProcesso(exemplo).problema], [exemplo, ""]);
  }
});

test("documentos em frase: agrupa por tipo e não repete", () => {
  const d = (...tipos) => tipos.map((tipo) => ({ tipo }));
  assert.equal(documentosEmFrase(d("edital", "edital", "edital")), "3 editais");
  assert.equal(documentosEmFrase(d("edital", "matricula", "edital", "ccir")), "2 editais, matrícula e outro documento");
  assert.equal(documentosEmFrase([]), "");
  assert.equal(documentosEmFrase(undefined), "");
});

test("achados principais: por gravidade, sem os favoráveis", () => {
  const a = (gravidade, titulo) => ({ gravidade, titulo });
  const r = achadosPrincipais([a("favoravel", "f"), a("info", "i"), a("atencao", "1"), a("critico", "c"), a("atencao", "2"), { gravidade: "critico" }, null]);
  assert.deepEqual(r.principais.map((x) => x.titulo), ["c", "1", "2"]);
  assert.equal(r.outros, 2);
  assert.deepEqual(achadosPrincipais(undefined), { principais: [], outros: 0 });
});

test("tipo do anexo pelo nome e arquivos aceitos", () => {
  const casos = { "Matrícula 1987.pdf": "matricula", "EDITAL.pdf": "edital", "avaliação.pdf": "laudo", "ccir-2024.pdf": "ccir", "CAR_sp.pdf": "car", "carta.pdf": "outro", "foto.jpg": "outro" };
  for (const [nome, tipo] of Object.entries(casos)) assert.equal(tipoPeloNome(nome), tipo, nome);
  assert.equal(anexoAceito({ type: "application/pdf", name: "a" }), true);
  assert.equal(anexoAceito({ type: "image/png", name: "a" }), true);
  assert.equal(anexoAceito({ type: "text/html", name: "a.pdf" }), false);
  assert.equal(anexoAceito({ type: "", name: "A.PDF" }), true);
  assert.equal(anexoAceito({ type: "", name: "a.docx" }), false);
});

test("pedido de imóvel que saiu dos dados usa o resumo guardado", () => {
  const publicado = { id: "a" };
  assert.equal(imovelDoPedido("a", publicado, null), publicado);
  assert.deepEqual(imovelDoPedido("a", undefined, null, { titulo: "Sítio", municipio: "Cunha" }), { id: "a", titulo: "Sítio", municipio: "Cunha", url: "" });
  assert.equal(imovelDoPedido("a", undefined, {}, undefined), null);
});
