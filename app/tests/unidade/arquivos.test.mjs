import test from "node:test";
import assert from "node:assert/strict";
import { campoCsv, montarCsv, eventoIcs } from "../../js/nucleo/arquivos.js";
import { situacaoDd, semaforoInfo, resumoDoImovel } from "../../js/nucleo/dd.js";
import { fraseDaProximaRodada } from "../../js/nucleo/rotina.js";

test("CSV: aspas, ponto e vírgula e proteção contra fórmula", () => {
  assert.equal(campoCsv("Sítio; com casa"), '"Sítio; com casa"');
  assert.equal(campoCsv('diz "ok"'), '"diz ""ok"""');
  assert.equal(campoCsv("=SOMA(A1)"), "'=SOMA(A1)");
  assert.equal(campoCsv(-5), "-5");
  assert.equal(campoCsv(null), "");
  const csv = montarCsv(["Imóvel", "Lance"], [["Sítio", 500000]]);
  assert.equal(csv, "\uFEFFImóvel;Lance\r\nSítio;500000\r\n");
});

test("ICS: horário em UTC, texto escapado, lembretes e linhas dobradas", () => {
  const inicio = Date.parse("2027-01-08T14:00:00-03:00");
  const ics = eventoIcs({
    id: "demo-001",
    titulo: "Leilão: Sítio em São Roque, 2ª praça",
    inicioMs: inicio,
    descricao: "Lance mínimo R$ 588.000,00; confira o edital.\nLink no app.",
    url: "https://exemplo.org/lote/1",
    agoraMs: Date.parse("2026-12-29T10:00:00-03:00"),
  });
  assert.match(ics, /DTSTART:20270108T170000Z\r\n/);
  assert.match(ics, /DTEND:20270108T180000Z\r\n/);
  assert.match(ics, /SUMMARY:Leilão: Sítio em São Roque\\, 2ª praça\r\n/);
  assert.match(ics, /DESCRIPTION:Lance mínimo R\$ 588\.000\\,00\\; confira o edital\.\\nLink no app\.\r\n/);
  assert.match(ics, /TRIGGER:-P1D/);
  assert.match(ics, /URL:https:\/\/exemplo\.org\/lote\/1\r\n/);
  assert.ok(ics.split("\r\n").every((l) => l.length <= 75));
  assert.equal(eventoIcs({ id: "x", titulo: "t", inicioMs: NaN }), null);
  assert.equal(eventoIcs({ id: "x", titulo: "t", inicioMs: inicio, url: "http://inseguro" }).includes("URL:"), false);
});

test("ICS de dia inteiro: sem horário inventado e só com o lembrete da véspera", () => {
  const ics = eventoIcs({ id: "a", titulo: "Leilão", inicioMs: Date.parse("2027-01-08T00:00:00-03:00"), diaInteiro: "20270108" });
  assert.match(ics, /\r\nDTSTART;VALUE=DATE:20270108\r\n/);
  assert.equal(/DTEND|DTSTART:/.test(ics), false);
  assert.match(ics, /TRIGGER:-P1D/);
  assert.equal(/-PT1H/.test(ics), false);
});

test("resumo do pedido: imóvel fora dos dados mantém o título guardado", () => {
  assert.equal(resumoDoImovel({ id: "a", titulo: "Chácara em Cunha", municipio: "Cunha" }).titulo, "Chácara em Cunha");
  assert.equal(resumoDoImovel({ id: "a", tipo: "sitio", titulo: "LOTE 12", municipio: "Cunha" }).titulo, "Sítio em Cunha");
});

test("situação da due diligence e semáforo", () => {
  assert.equal(situacaoDd(null, null), "sem_pedido");
  assert.equal(situacaoDd({ status: "pendente" }, null), "pendente");
  assert.equal(situacaoDd({ status: "em_andamento" }, { parecer: {} }), "em_andamento");
  assert.equal(situacaoDd({ status: "concluida" }, { parecer: { semaforo: "amarelo" } }), "concluida");
  assert.equal(situacaoDd(null, { parecer: { semaforo: "verde" } }), "concluida");
  assert.equal(situacaoDd({ status: "erro" }, null), "erro");
  assert.equal(semaforoInfo("vermelho").tom, "critico");
  assert.equal(semaforoInfo("qualquer").rotulo, semaforoInfo("indefinido").rotulo);
  assert.deepEqual(resumoDoImovel({ id: "a", titulo: "Sítio X", municipio: "Atibaia", url: "http://x" }).url, undefined);
  assert.match(fraseDaProximaRodada("segundas e quintas"), /segundas e quintas/);
});
