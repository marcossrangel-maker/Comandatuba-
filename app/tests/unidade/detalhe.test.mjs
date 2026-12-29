import { test } from "node:test";
import assert from "node:assert/strict";
import {
  areaDoAnuncioAcrescenta,
  arquivoDoLeilao,
  buscaNoMapa,
  documentosAusentes,
  documentosDe,
  equivalentesDeArea,
  faltam,
  historicoDe,
  linhaDoTempo,
  pctDaAvaliacao,
  processoDoTjsp,
  seloDoLeilao,
  textoDaMudanca,
  textoDoLeilao,
} from "../../js/telas/detalhe/calculos.js";
import { situacao } from "../../js/dominio/imovel.js";

const AGORA = Date.parse("2026-12-29T09:00:00-03:00");
const IMOVEL = {
  id: "x-1",
  tipo: "sitio",
  municipio: "Atibaia",
  modalidade: "judicial",
  status: "aberto",
  url: "https://www.example.com/1",
  processo: "1001234-56.2024.8.26.0048",
  avaliacao: 1500000,
  pracas: [
    { n: 2, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 },
    { n: 1, data: "2026-12-20T14:00:00-03:00", lance_min: 1500000 },
  ],
};

test("área: hectares com alqueires paulistas; abaixo de 1 ha, metros quadrados", () => {
  assert.deepEqual(equivalentesDeArea(12.1), { valor: "12,1 ha", apoio: "5 alqueires paulistas" });
  assert.deepEqual(equivalentesDeArea(2.42), { valor: "2,42 ha", apoio: "1 alqueire paulista" });
  assert.deepEqual(equivalentesDeArea(0.8), { valor: "8.000 m²", apoio: "0,8 ha · 0,33 alqueire paulista" });
  assert.equal(equivalentesDeArea(484).apoio, "200 alqueires paulistas");
  assert.equal(equivalentesDeArea(0.005).apoio, "0,005 ha");
  assert.equal(equivalentesDeArea(null), null);
  assert.equal(equivalentesDeArea(0), null);
});

test("texto original da área só aparece quando traz número diferente", () => {
  assert.equal(areaDoAnuncioAcrescenta("12,1 ha (5 alqueires)", 12.1), false);
  assert.equal(areaDoAnuncioAcrescenta("2,5 alqueires mineiros", 12.1), true);
  assert.equal(areaDoAnuncioAcrescenta("", 12.1), false);
  assert.equal(areaDoAnuncioAcrescenta("5 alqueires", null), true);
});

test("percentual da avaliação não arredonda para cima da metade", () => {
  assert.equal(pctDaAvaliacao(750000, 1500000), "50% da avaliação");
  assert.equal(pctDaAvaliacao(496000, 1000000), "49,6% da avaliação");
  assert.equal(pctDaAvaliacao(1, null), "");
});

test("tempo que falta só nas próximas 48 horas e com hora conhecida", () => {
  assert.equal(faltam("2026-12-29T15:00:00-03:00", AGORA), "faltam 6 h");
  assert.equal(faltam("2026-12-29T10:30:00-03:00", AGORA), "falta 1 h");
  assert.equal(faltam("2026-12-29T09:40:00-03:00", AGORA), "faltam 40 min");
  assert.equal(faltam("2026-12-30", AGORA), "");
  assert.equal(faltam("2027-01-03T14:00:00-03:00", AGORA), "");
  assert.equal(faltam("2026-12-29T08:00:00-03:00", AGORA), "");
});

test("linha do tempo ordena por data e destaca só a próxima", () => {
  const itens = linhaDoTempo(IMOVEL, AGORA);
  assert.deepEqual(itens.map((i) => [i.rotulo, i.estado, i.pct]), [
    ["1ª praça", "passada", "100% da avaliação"],
    ["2ª praça", "proxima", "50% da avaliação"],
  ]);
  const suspenso = linhaDoTempo({ ...IMOVEL, status: "suspenso" }, AGORA);
  assert.deepEqual(suspenso.map((i) => i.estado), ["passada", "futura"]);
  const semData = linhaDoTempo({ ...IMOVEL, pracas: [{ n: 1, data: null, lance_min: null }] }, AGORA);
  assert.deepEqual([semData[0].estado, semData[0].iso, semData[0].lance], ["proxima", null, null]);
  assert.deepEqual(linhaDoTempo({ ...IMOVEL, pracas: undefined }, AGORA), []);
});

test("selo do leilão mostra a praça ou a situação", () => {
  assert.equal(seloDoLeilao(IMOVEL, situacao(IMOVEL, AGORA)), "Judicial · 2ª praça");
  const arrematado = { ...IMOVEL, status: "arrematado" };
  assert.equal(seloDoLeilao(arrematado, situacao(arrematado, AGORA)), "Judicial · Arrematado");
});

test("agenda: com hora usa o instante; sem hora, dia inteiro", () => {
  const comHora = arquivoDoLeilao(IMOVEL, IMOVEL.pracas[0], 750000, AGORA);
  assert.equal(comHora.nome, "leilao-x-1.ics");
  assert.match(comHora.conteudo, /\r\nDTSTART:20270103T170000Z\r\n/);
  assert.match(comHora.conteudo, /SUMMARY:Leilão\\, 2ª praça: Sítio em Atibaia/);
  const semHora = arquivoDoLeilao(IMOVEL, { n: 1, data: "2027-01-15" }, null, AGORA);
  assert.match(semHora.conteudo, /\r\nDTSTART;VALUE=DATE:20270115\r\nSUMMARY/);
  assert.doesNotMatch(semHora.conteudo, /DTEND|\r\r/);
  assert.equal(arquivoDoLeilao(IMOVEL, { n: 1, data: null }, null, AGORA), null);
});

test("texto do leilão traz data, valores, processo e link", () => {
  assert.equal(
    textoDoLeilao(IMOVEL, IMOVEL.pracas[0], 750000),
    [
      "Leilão, 2ª praça: Sítio em Atibaia",
      "domingo, 3 de janeiro de 2027, às 14h (horário de Brasília)",
      "Lance mínimo: R$ 750.000,00",
      "Avaliação: R$ 1.500.000,00",
      "Processo: 1001234-56.2024.8.26.0048",
      "https://www.example.com/1",
    ].join("\n"),
  );
  assert.match(textoDoLeilao(IMOVEL, { n: 1, data: "2027-01-15" }, null), /horário não informado no anúncio/);
});

test("consulta do TJSP só para processo da Justiça estadual de São Paulo", () => {
  assert.equal(processoDoTjsp("1001234-56.2024.8.26.0048"), true);
  assert.equal(processoDoTjsp("0001234-56.2024.5.15.0048"), false);
  assert.equal(processoDoTjsp(null), false);
});

test("mapa externo busca pelo município e avisa que não é o ponto exato", () => {
  const m = buscaNoMapa({ municipio: "São Roque", bairro: "Mata & Cia" });
  assert.equal(m.url, "https://www.google.com/maps/search/?api=1&query=Mata%20%26%20Cia%2C%20S%C3%A3o%20Roque%2C%20SP");
  assert.match(m.apoio, /Não é a localização exata/);
  assert.equal(buscaNoMapa({}), null);
});

test("documentos: ordem de leitura, só https, e o que falta", () => {
  const imovel = {
    docs: [
      { tipo: "matricula", url: "https://a/b.pdf" },
      { tipo: "edital", url: "https://a/e.pdf", titulo: "Edital" },
      { tipo: "laudo", url: "javascript:alert(1)" },
    ],
  };
  assert.deepEqual(documentosDe(imovel).map((d) => [d.rotulo, d.titulo]), [["Edital", ""], ["Matrícula", ""]]);
  assert.deepEqual(documentosAusentes(imovel), ["laudo de avaliação"]);
});

test("histórico: frases, ordem e entrada pela primeira vez", () => {
  assert.equal(textoDaMudanca({ tipo: "preco", de: 450000, para: 180000 }), "Lance mínimo caiu de R$ 450.000,00 para R$ 180.000,00");
  assert.equal(textoDaMudanca({ tipo: "preco", de: null, para: 180000 }), "Lance mínimo informado: R$ 180.000,00");
  assert.equal(textoDaMudanca({ tipo: "status", para: "suspenso" }), "Situação passou para suspenso");
  assert.equal(textoDaMudanca({ tipo: "inedito" }), "Anúncio atualizado");
  const lista = historicoDe(
    "a",
    [
      { id: "b", tipo: "novo", quando: "2026-12-28T07:00:00-03:00" },
      { id: "a", tipo: "preco", quando: "2026-12-28T07:00:00-03:00", de: 2, para: 1 },
      { id: "a", tipo: "removido", quando: "2026-12-29T07:00:00-03:00" },
    ],
    "2026-12-01",
  );
  assert.deepEqual(lista.map((e) => e.quando), ["29/12/2026", "28/12/2026", "01/12/2026"]);
  assert.equal(lista[2].texto, "Entrou na lista");
});
