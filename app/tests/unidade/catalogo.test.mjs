import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  agruparPorData,
  agruparPorEtapa,
  alertasDe,
  CABECALHO_CSV,
  itensDoChecklist,
  linhasDoCsv,
  montarItens,
  progresso,
  resumoEmTexto,
  textoDaData,
  textoDaDd,
  textoDaOrigem,
} from "../../js/telas/catalogo/agenda.js";
import { prepararRegras } from "../../js/nucleo/regras.js";
import { montarCsv } from "../../js/nucleo/arquivos.js";

const AGORA = "2026-12-29T09:00:00-03:00";
const regras = prepararRegras(JSON.parse(readFileSync(new URL("../../data/regras.json", import.meta.url), "utf8")));

const imovel = (id, data, extra = {}) => ({
  id,
  tipo: "sitio",
  municipio: "Atibaia",
  modalidade: "judicial",
  status: "aberto",
  area_ha: 12.1,
  pracas: data === undefined ? [] : [{ n: 1, data, lance_min: 750000 }],
  ...extra,
});
const doc = (id, extra = {}) => ({ id, etapa: "interesse", lance_max: null, notas: "", checklist: {}, resumo: {}, ...extra });

function montar(pares, extra = {}) {
  return montarItens({
    documentos: pares.map(([d]) => d),
    porId: new Map(pares.filter(([, i]) => i).map(([, i]) => [i.id, i])),
    dadosOk: true,
    regras,
    agora: AGORA,
    ...extra,
  });
}
const um = (d, i, extra) => montar([[d, i]], extra)[0];
const grupos = (lista) => lista.map((g) => [g.id, g.itens.map((i) => i.id)]);

test("agenda agrupa pela praça calculada agora, não pelos campos fotografados", () => {
  const foto = { proxima_data: "2027-06-01T10:00:00-03:00", lance_min: 1 };
  const itens = montar([
    [doc("hoje"), imovel("hoje", "2026-12-29T15:00:00-03:00", foto)],
    [doc("amanha"), imovel("amanha", "2026-12-30T10:00:00-03:00", foto)],
    [doc("sete"), imovel("sete", "2027-01-05T23:00:00-03:00", foto)],
    [doc("oito"), imovel("oito", "2027-01-06T00:30:00-03:00", foto)],
    [doc("sem"), imovel("sem", null, foto)],
    [doc("sem-praca"), imovel("sem-praca", undefined, foto)],
    [doc("passou"), imovel("passou", "2026-12-29T08:59:00-03:00", foto)],
    [doc("suspenso"), imovel("suspenso", "2027-01-02T10:00:00-03:00", { status: "suspenso" })],
    [doc("fora-da-lista", { etapa: "descartado" }), imovel("fora-da-lista", "2026-12-29T15:00:00-03:00")],
  ]);
  assert.deepEqual(grupos(agruparPorData(itens)), [
    ["hoje", ["hoje"]],
    ["semana", ["amanha", "sete"]],
    ["depois", ["oito"]],
    ["sem_data", ["sem", "sem-praca", "suspenso"]],
    ["encerrados", ["passou"]],
    ["descartados", ["fora-da-lista"]],
  ]);
  assert.equal(itens[0].sit.lance, 750000);
});

test("primeira praça vencida: vale a segunda, com o lance dela", () => {
  const i = um(
    doc("a"),
    imovel("a", null, {
      pracas: [
        { n: 1, data: "2026-12-20T14:00:00-03:00", lance_min: 1500000 },
        { n: 2, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 },
      ],
    }),
  );
  assert.equal(i.dataIso, "2027-01-03T14:00:00-03:00");
  assert.equal(i.sit.lance, 750000);
  assert.match(textoDaData(i), /3 jan · 14h/);
});

test("todo item cai em exatamente um grupo de cada visão", () => {
  const etapas = ["interesse", "analise", "aprovado", "lance_dado", "arrematado", "descartado", "invalida", undefined];
  const itens = montar(etapas.map((etapa, n) => [doc(`i${n}`, { etapa }), imovel(`i${n}`, "2027-01-02")]));
  for (const agrupar of [agruparPorData, agruparPorEtapa]) {
    const ids = agrupar(itens).flatMap((g) => g.itens.map((i) => i.id));
    assert.deepEqual(ids.sort(), itens.map((i) => i.id).sort());
  }
  assert.deepEqual(agruparPorEtapa(itens)[0].itens.map((i) => i.id), ["i0", "i6", "i7"]);
});

test("imóvel que saiu dos dados continua pelo resumo guardado", () => {
  const resumo = { titulo: "Sítio em Cunha", municipio: "Cunha", area_ha: 5, lance_min: 90000, proxima_data: "2027-01-02T10:00:00-03:00", url: "https://a.com/x" };
  const i = um(doc("x", { resumo }), null);
  assert.equal(i.titulo, "Sítio em Cunha");
  assert.equal(i.fora, "ausente");
  assert.equal(i.sit.lance, 90000);
  assert.equal(agruparPorData([i])[0].id, "semana");
  assert.match(textoDaOrigem(i), /última coleta/);
  // Sem os dados carregados não se afirma que saiu.
  const semDados = um(doc("x", { resumo }), null, { dadosOk: false });
  assert.equal(semDados.fora, null);
  assert.equal(textoDaOrigem(semDados), "Valores da última coleta guardada.");
  // Resumo ausente ou estranho não quebra nem inventa valor.
  const vazio = um({ id: "y", resumo: null, checklist: null }, null);
  assert.equal(vazio.titulo, "Imóvel sem título");
  assert.equal(vazio.sit.lance, null);
  assert.equal(textoDaData(vazio), "Sem data marcada");
});

test("imóvel fora dos dados mantém modalidade, tipo e município do resumo", () => {
  const guardado = doc("a", { resumo: { titulo: "X", municipio: "Atibaia", tipo: "sitio", modalidade: "extrajudicial", ibge: 3504107 } });
  const [novo, antigo] = montar([[guardado, null], [doc("b"), null]]);
  assert.deepEqual([novo.tipo, novo.modalidade, novo.ibge], ["sitio", "extrajudicial", 3504107]);
  assert.deepEqual([antigo.tipo, antigo.modalidade, antigo.ibge], [null, null, null]);
  assert.ok(novo.checklist.total > 0 && novo.checklist.total < antigo.checklist.total, "sem modalidade entram todos os itens");
});

test("alertas: sem lance máximo até 3 dias, saída do site e análise não lida", () => {
  const analise = { id: "dd", gerado_em: "2026-12-29T07:00:00-03:00", parecer: { semaforo: "vermelho" }, checklist: [] };
  const pares = [
    [doc("tres"), imovel("tres", "2027-01-01T10:00:00-03:00")],
    [doc("quatro"), imovel("quatro", "2027-01-02T10:00:00-03:00")],
    [doc("com-max", { lance_max: 1 }), imovel("com-max", "2026-12-29T15:00:00-03:00")],
    [doc("hoje"), imovel("hoje", "2026-12-29T15:00:00-03:00")],
    [doc("removido"), imovel("removido", "2026-12-30T10:00:00-03:00", { status: "removido" })],
    [doc("ausente"), null],
    [doc("desc", { etapa: "descartado" }), null],
    [doc("dd"), imovel("dd", "2027-03-01T10:00:00-03:00")],
  ];
  const itens = montar(pares, { resultados: [analise] });
  assert.deepEqual(
    alertasDe(itens).map((a) => `${a.tipo}:${a.item.id}`),
    ["sem_lance:hoje", "sem_lance:tres", "dd:dd", "saiu:ausente", "saiu:removido"],
  );
});

test("alerta dispensado só volta quando a situação muda", () => {
  const visto = doc("a", { alertas_vistos: { sem_lance: "2026-12-30T10:00:00-03:00" } });
  assert.equal(alertasDe([um(visto, imovel("a", "2026-12-30T10:00:00-03:00"))]).length, 0);
  assert.equal(alertasDe([um(visto, imovel("a", "2026-12-31T10:00:00-03:00"))]).length, 1);
  const lida = doc("a", { alertas_vistos: { dd: "1" } });
  const analise = (gerado_em) => ({ resultados: [{ id: "a", gerado_em, parecer: {} }] });
  assert.equal(alertasDe([um(lida, imovel("a", null), analise("1"))]).length, 0);
  assert.equal(alertasDe([um(lida, imovel("a", null), analise("2"))]).length, 1);
});

test("checklist: itens da modalidade mais os que só a análise tem", () => {
  const judicial = itensDoChecklist(regras, "judicial", null);
  assert.ok(judicial.some((i) => i.id === "autos_processo"));
  assert.ok(!judicial.some((i) => i.id === "consolidacao"));
  assert.ok(itensDoChecklist(regras, "extrajudicial", null).some((i) => i.id === "consolidacao"));
  const com = itensDoChecklist(regras, "judicial", {
    checklist: [
      { id: "edital", titulo: "Outro título", estado: "problema", nota: "Falta anexo" },
      { id: "servidao", titulo: "Servidão de passagem", estado: "pendente" },
      { id: "ccir", titulo: "CCIR", estado: "nao_aplicavel" },
    ],
  });
  assert.equal(com.length, judicial.length + 1);
  assert.equal(com.find((i) => i.id === "edital").nota, "Falta anexo");
  assert.notEqual(com.find((i) => i.id === "edital").titulo, "Outro título");
  assert.deepEqual(progresso(com, { edital: true, visita: false, sumiu: true }), { feitos: 1, total: judicial.length });
  assert.deepEqual(progresso(com, { ccir: true }), { feitos: 1, total: judicial.length + 1 });
});

test("sem o catálogo de regras o progresso diz só o que foi marcado", () => {
  assert.deepEqual(um(doc("a", { checklist: { edital: true, car: false } }), imovel("a", null), { regras: null }).checklist, { feitos: 1, total: null });
});

test("due diligence: situação e semáforo em palavras", () => {
  const com = (pedidos, resultados) => textoDaDd(um(doc("a"), imovel("a", null), { pedidos, resultados }).dd);
  assert.equal(com([], []), "");
  assert.equal(com([{ id: "a", status: "pendente" }], []), "Pedida");
  assert.equal(com([{ id: "a", status: "concluida" }], [{ id: "a", parecer: { semaforo: "vermelho" } }]), "Risco alto");
});

test("exportação: texto sem anotações e CSV com números que a planilha entende", () => {
  const itens = montar([
    [doc("a", { notas: "segredo; =1+1", lance_max: 700000, adicionado_em: AGORA }), imovel("a", "2027-01-03T14:00:00-03:00", { avaliacao: 1500000, url: "https://a.com/1" })],
    [doc("b", { etapa: "descartado" }), imovel("b", null, { municipio: "Cunha" })],
  ]);
  const texto = resumoEmTexto(itens, AGORA);
  assert.match(texto, /29\/12\/2026/);
  assert.match(texto, /Meu máximo: R\$ 700\.000,00/);
  assert.match(texto, /https:\/\/a\.com\/1/);
  assert.ok(!texto.includes("segredo") && !texto.includes("Cunha"));
  const linhas = linhasDoCsv(itens);
  assert.equal(linhas.length, 2);
  for (const l of linhas) assert.equal(l.length, CABECALHO_CSV.length);
  assert.equal(linhas[0][4], "12,1");
  assert.equal(linhas[0][7], "03/01/2027 14:00");
  assert.equal(linhas[0][11], 50);
  assert.equal(linhas[1][12], "");
  assert.match(montarCsv(CABECALHO_CSV, linhas), /"segredo; =1\+1"/);
});
