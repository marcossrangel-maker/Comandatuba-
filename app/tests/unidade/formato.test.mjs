// Formatação de valores e rótulos. Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  numero,
  moeda,
  area,
  areaConstruida,
  precoPorHa,
  percentualDesagio,
  dataCurta,
  dataLonga,
  dataHoraBreve,
  dataNumerica,
  contagem,
  distancia,
  semAcento,
  TIPOS,
  MODALIDADES,
  SINAIS,
  SINAIS_INFO,
  ORDENACOES,
  ETAPAS,
  rotuloTipo,
  rotuloTipoPlural,
  iconeDoTipo,
  rotuloModalidade,
  rotuloStatus,
  rotuloPraca,
  rotuloSinal,
  sinaisOrdenados,
  rotuloOrdenacao,
  rotuloEtapa,
  tituloCurto,
  plural,
} from "../../js/dominio/formato.js";
import { CRITERIOS_ORDENACAO } from "../../js/dominio/filtros.js";

const MODELO = readFileSync(new URL("../../../collector/garimpo/modelo.py", import.meta.url), "utf8");

/** Lê uma tupla de textos de modelo.py: NOME = ( "a", "b", ... ) */
function tuplaDoModelo(nome) {
  const linha = new RegExp(`^${nome} = \\((.*)$`, "m").exec(MODELO);
  assert.ok(linha, `tupla ${nome} não encontrada em modelo.py`);
  if (linha[1].includes(")")) {
    // Tupla em uma linha só.
    const corpo = linha[1].slice(0, linha[1].indexOf(")"));
    return [...corpo.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
  }
  // Tupla em várias linhas: vale o primeiro texto entre aspas de cada linha (o resto é comentário).
  const inicio = linha.index + linha[0].length;
  const corpo = MODELO.slice(inicio, MODELO.indexOf("\n)", inicio));
  return [...corpo.matchAll(/^\s*"([a-z_]+)"/gm)].map((m) => m[1]);
}

test("numero usa ponto nos milhares e vírgula nos decimais", () => {
  assert.equal(numero(0), "0");
  assert.equal(numero(1234567), "1.234.567");
  assert.equal(numero(1234.5, 2), "1.234,50");
  assert.equal(numero(-1234.5, 1), "-1.234,5");
  assert.equal(numero(-0.001, 2), "0,00");
  assert.equal(numero(NaN), "");
});

test("moeda completa", () => {
  assert.equal(moeda(750000), "R$ 750.000,00");
  assert.equal(moeda(1234567.891), "R$ 1.234.567,89");
  assert.equal(moeda(0), "R$ 0,00");
  assert.equal(moeda(-100), "-R$ 100,00");
  assert.equal(moeda(null), "");
  assert.equal(moeda(undefined), "");
  assert.equal(moeda("750000"), "");
  assert.equal(moeda(Infinity), "");
});

test("moeda compacta para cartões", () => {
  const c = (v) => moeda(v, { compacto: true });
  assert.equal(c(950), "R$ 950");
  assert.equal(c(1000), "R$ 1 mil");
  assert.equal(c(85500), "R$ 85,5 mil");
  assert.equal(c(85000), "R$ 85 mil");
  assert.equal(c(99960), "R$ 100 mil");
  assert.equal(c(750000), "R$ 750 mil");
  assert.equal(c(752300), "R$ 752 mil");
  assert.equal(c(999499), "R$ 999 mil");
  assert.equal(c(999500), "R$ 1 mi");
  assert.equal(c(1000000), "R$ 1 mi");
  assert.equal(c(1500000), "R$ 1,5 mi");
  assert.equal(c(1250000), "R$ 1,25 mi");
  assert.equal(c(2000000), "R$ 2 mi");
  assert.equal(c(12400000), "R$ 12,4 mi");
  assert.equal(c(250000000), "R$ 250 mi");
  assert.equal(c(1200000000), "R$ 1,2 bi");
  assert.equal(c(null), "");
});

test("area em hectares, com metros quadrados abaixo de 1 ha", () => {
  assert.equal(area(12.1), "12,1 ha");
  assert.equal(area(5), "5 ha");
  assert.equal(area(12.04), "12 ha");
  assert.equal(area(242), "242 ha");
  assert.equal(area(1250.4), "1.250 ha");
  assert.equal(area(0.5), "5.000 m²");
  assert.equal(area(0), "");
  assert.equal(area(-3), "");
  assert.equal(area(null), "");
  assert.equal(areaConstruida(180.4), "180 m²");
  assert.equal(areaConstruida(0), "");
});

test("preço por hectare e deságio", () => {
  assert.equal(precoPorHa(62000), "R$ 62 mil/ha");
  assert.equal(precoPorHa(null), "");
  assert.equal(percentualDesagio(50), "-50%");
  assert.equal(percentualDesagio(-10), "+10%");
  assert.equal(percentualDesagio(0), "0%");
  assert.equal(percentualDesagio(null), "");
});

test("datas no horário de Brasília", () => {
  assert.equal(dataCurta("2027-01-15T14:00:00-03:00"), "sex, 15 jan · 14h");
  assert.equal(dataCurta("2027-01-18T14:30:00-03:00"), "seg, 18 jan · 14h30");
  assert.equal(dataCurta("2027-01-18"), "seg, 18 jan");
  assert.equal(dataCurta("2027-01-18T09:05:00-03:00", { comAno: true }), "seg, 18 jan 2027 · 9h05");
  assert.equal(dataCurta("2027-01-16T01:30:00Z"), "sex, 15 jan · 22h30", "UTC vira Brasília");
  assert.equal(dataCurta(null), "");
  assert.equal(dataCurta("lixo"), "");
  assert.equal(dataLonga("2027-01-15T14:00:00-03:00"), "sexta-feira, 15 de janeiro de 2027, às 14h");
  assert.equal(dataLonga("2027-03-01"), "segunda-feira, 1 de março de 2027");
  assert.equal(dataHoraBreve("2026-12-29T07:00:00-03:00"), "29/12 às 07h");
  assert.equal(dataHoraBreve("2026-12-29T07:15:00-03:00"), "29/12 às 07h15");
  assert.equal(dataHoraBreve("2026-12-29"), "29/12");
  assert.equal(dataNumerica("2027-01-05T10:00:00-03:00"), "05/01/2027");
});

test("contagem regressiva em palavras", () => {
  const agora = "2026-12-29T10:00:00-03:00";
  assert.equal(contagem("2026-12-29T15:00:00-03:00", agora), "hoje");
  assert.equal(contagem("2026-12-30T00:10:00-03:00", agora), "amanhã");
  assert.equal(contagem("2027-01-03T14:00:00-03:00", agora), "em 5 dias");
  assert.equal(contagem("2027-02-27T14:00:00-03:00", agora), "em 60 dias");
  assert.equal(contagem("2026-12-29T09:59:59-03:00", agora), "encerrado");
  assert.equal(contagem("2026-12-01T10:00:00-03:00", agora), "encerrado");
  assert.equal(contagem(null, agora), "");
  assert.equal(contagem("lixo", agora), "");
});

test("distância até a capital", () => {
  assert.equal(distancia(49), "49 km de São Paulo");
  assert.equal(distancia(1234), "1.234 km de São Paulo");
  assert.equal(distancia(0), "na capital");
  assert.equal(distancia(2), "na capital");
  assert.equal(distancia(5), "5 km de São Paulo");
  assert.equal(distancia(null), "");
  assert.equal(distancia(-5), "");
});

test("semAcento ignora acentos e caixa", () => {
  assert.equal(semAcento("Sítio São João, ÁGUA e Café"), "sitio sao joao, agua e cafe");
  assert.equal(semAcento(null), "");
});

test("rótulos cobrem exatamente os tipos, modalidades e sinais de modelo.py", () => {
  assert.deepEqual(TIPOS, tuplaDoModelo("TIPOS"));
  assert.deepEqual(MODALIDADES, tuplaDoModelo("MODALIDADES"));
  assert.deepEqual(SINAIS, tuplaDoModelo("SINAIS"));
  for (const status of tuplaDoModelo("STATUS")) {
    assert.notEqual(rotuloStatus(status), "Situação desconhecida", status);
  }
});

test("cada sinal tem rótulo, rótulo curto e explicação de uma linha, sem citar lei", () => {
  for (const sinal of SINAIS) {
    const info = SINAIS_INFO[sinal];
    assert.ok(info.rotulo.length >= 3, sinal);
    assert.ok(info.curto.length >= 3 && info.curto.length <= 18, `${sinal}: curto cabe em um chip`);
    assert.ok(info.explicacao.length >= 20 && info.explicacao.length <= 110, `${sinal}: explicação de uma linha`);
    assert.ok(!/\b(art\.|artigo|lei n|código)/i.test(info.explicacao), `${sinal}: sem citação legal`);
    assert.ok(!info.explicacao.includes("\n"));
  }
  assert.equal(rotuloSinal("fracao_ideal").rotulo, "Fração ideal");
  assert.equal(rotuloSinal("inventado").curto, "Atenção");
});

test("sinaisOrdenados segue a prioridade de modelo.SINAIS", () => {
  assert.deepEqual(sinaisOrdenados(["sem_matricula", "ocupado", "xyz", "fracao_ideal"]), [
    "fracao_ideal",
    "ocupado",
    "sem_matricula",
    "xyz",
  ]);
  assert.deepEqual(sinaisOrdenados(null), []);
});

test("rótulos de tipo, modalidade, praça, etapa e ordenação", () => {
  assert.equal(rotuloTipo("sitio"), "Sítio");
  assert.equal(rotuloTipo("chacara"), "Chácara");
  assert.equal(rotuloTipo("area_rural"), "Área rural");
  assert.equal(rotuloTipo("xyz"), "Imóvel rural");
  assert.equal(rotuloTipoPlural("sitio"), "Sítios");
  assert.equal(rotuloTipoPlural("haras"), "Haras");
  for (const tipo of TIPOS) assert.ok(iconeDoTipo(tipo));
  assert.equal(rotuloModalidade("judicial"), "Leilão judicial");
  assert.equal(rotuloModalidade("judicial", { curto: true }), "judicial");
  assert.equal(rotuloModalidade("venda_direta", { curto: true }), "venda direta");
  assert.equal(rotuloModalidade("xyz"), "Outra modalidade");
  assert.equal(rotuloPraca(1), "1ª praça");
  assert.equal(rotuloPraca(2), "2ª praça");
  assert.equal(rotuloPraca(0), "Praça única");
  assert.equal(rotuloPraca(null), "");
  for (const etapa of ETAPAS) assert.ok(rotuloEtapa(etapa));
  assert.deepEqual(ORDENACOES.map((o) => o.id), CRITERIOS_ORDENACAO);
  assert.equal(rotuloOrdenacao("data"), "Leilão mais próximo");
  assert.equal(rotuloOrdenacao("xyz"), rotuloOrdenacao("relevancia"));
});

test("tituloCurto e plural", () => {
  assert.equal(tituloCurto({ tipo: "sitio", municipio: "Atibaia", titulo: "Lote 12" }), "Sítio em Atibaia");
  assert.equal(tituloCurto({ tipo: "fazenda", titulo: "Fazenda Boa Vista, 200 ha" }), "Fazenda Boa Vista, 200 ha");
  assert.equal(tituloCurto({ tipo: "gleba" }), "Gleba");
  assert.equal(tituloCurto(null), "");
  assert.equal(plural(1, "imóvel", "imóveis"), "1 imóvel");
  assert.equal(plural(0, "imóvel", "imóveis"), "0 imóveis");
  assert.equal(plural(1280, "imóvel", "imóveis"), "1.280 imóveis");
});
