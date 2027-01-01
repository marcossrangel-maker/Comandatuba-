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
  textoDaLista,
  textoDaOrigem,
  textoDaOutraData,
  textoDoLanceMenor,
  pracaNumerada,
  semOsDoBloco,
} from "../../js/telas/catalogo/agenda.js";
import { partesDaDecisao, precisamDeDecisao, textoDaEtapa, textoDasPendencias, textoDoQueFaltaConferir } from "../../js/telas/catalogo/pendencias.js";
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

test("avisos do alto: análise não lida e saída do site; o lance máximo fica no bloco de decisão", () => {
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
    ["dd:dd", "saiu:ausente", "saiu:removido"],
  );
  assert.deepEqual(precisamDeDecisao(itens).map((i) => i.id), ["com-max", "hoje", "tres", "quatro"], "descartado, removido e ausente não pedem decisão");
});

test("alerta dispensado só volta quando a situação muda", () => {
  const visto = doc("a", { alertas_vistos: { saiu: "ausente" } });
  assert.equal(alertasDe([um(visto, null)]).length, 0);
  assert.equal(alertasDe([um(visto, imovel("a", "2026-12-31T10:00:00-03:00", { status: "removido" }))]).length, 1);
  const lida = doc("a", { alertas_vistos: { dd: "1" } });
  const analise = (gerado_em) => ({ resultados: [{ id: "a", gerado_em, parecer: {} }] });
  assert.equal(alertasDe([um(lida, imovel("a", null), analise("1"))]).length, 0);
  assert.equal(alertasDe([um(lida, imovel("a", null), analise("2"))]).length, 1);
});

test("checklist: itens da modalidade mais os que só a análise tem", () => {
  const judicial = itensDoChecklist(regras, { modalidade: "judicial" }, null);
  assert.ok(judicial.some((i) => i.id === "autos_processo"));
  assert.ok(!judicial.some((i) => i.id === "consolidacao"));
  assert.ok(itensDoChecklist(regras, { modalidade: "extrajudicial" }, null).some((i) => i.id === "consolidacao"));
  const com = itensDoChecklist(regras, { modalidade: "judicial" }, {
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

/* Os textos do catálogo jurídico mudam: os testes comparam com o próprio regras.json, por estrutura. */
const doTribunal = (sigla) => regras.checklist.filter((i) => i.tribunal === sigla).map((i) => i.id);
const doRamo = (ramo) => regras.checklist.filter((i) => i.ramos?.includes(ramo)).map((i) => i.id);

test("checklist segue o ramo e o tribunal do leilão", () => {
  assert.ok(doTribunal("TJSP").length && doTribunal("TRT15").length, "o catálogo traz itens por tribunal");
  const ids = (extra, analise = null) => itensDoChecklist(regras, { modalidade: "judicial", ...extra }, analise).map((i) => i.id);
  const trabalho = ids({ ramo: "trabalho", tribunal: "TRT15" });
  for (const id of doRamo("estadual")) assert.ok(!trabalho.includes(id), `${id} não vale para leilão trabalhista`);
  assert.ok(doTribunal("TRT15").every((id) => trabalho.includes(id)));
  assert.ok(!doTribunal("TRT2").some((id) => trabalho.includes(id)));
  assert.ok(doTribunal("TRT2").every((id) => ids({ ramo: "trabalho" }).includes(id)), "tribunal desconhecido: as consultas do ramo");
  // Uma análise antiga, feita antes da lista por ramo, não traz de volta a consulta do tribunal errado.
  const antiga = { checklist: [{ id: doTribunal("TJSP")[0], titulo: "Autos no tribunal errado", estado: "pendente" }] };
  assert.deepEqual(ids({ ramo: "trabalho", tribunal: "TRT15" }, antiga), trabalho);
  const item = um(doc("t"), imovel("t", "2027-01-03", { ramo: "trabalho", tribunal: "TRT15" }));
  assert.equal(item.checklist.total, trabalho.length);
});

test("número de processo informado no pedido de análise também escolhe a lista", () => {
  const pedidos = [{ id: "p", status: "pendente", processo_informado: "0010456-74.2023.8.26.0140" }];
  const sem = um(doc("p"), imovel("p", "2027-01-03"));
  const com = um(doc("p"), imovel("p", "2027-01-03"), { pedidos });
  assert.deepEqual([com.referencia.ramo, com.referencia.tribunal, com.referencia.ramo_informado], ["estadual", "TJSP", true]);
  assert.ok(com.checklist.total < sem.checklist.total, "saem as consultas das outras Justiças");
  assert.equal(com.imovel.ramo_informado, undefined, "o registro do imóvel não muda");
});

test("a folha diz que lista está mostrando", () => {
  assert.match(textoDaLista({ modalidade: "judicial", ramo: "trabalho", tribunal: "TRT15" }), /Justiça do Trabalho \(TRT-15\)/);
  assert.match(textoDaLista({ modalidade: "judicial", ramo: "trabalho" }), /não informa o tribunal/);
  assert.match(textoDaLista({ modalidade: "judicial" }), /em qual Justiça/);
  assert.match(textoDaLista({ modalidade: "judicial", ramo: "estadual", tribunal: "TJSP", ramo_informado: true }), /\(TJSP\)\. Pelo número de processo que você informou/);
  assert.match(textoDaLista({ modalidade: null }), /todos os itens/);
  assert.match(textoDaLista({ modalidade: "outro" }), /todos os itens/);
  assert.equal(textoDaLista({ modalidade: "extrajudicial" }), "");
});

test("tribunal do trabalho preenchido pela coleta: a lista fala só dele", () => {
  const extra = { modalidade: "judicial", ramo: "trabalho", processo: null };
  const com = um(doc("t"), imovel("t", "2027-01-03", { ...extra, tribunal: "TRT2" }));
  assert.equal(textoDaLista(com.referencia), "Lista para leilão da Justiça do Trabalho (TRT-2).");
  const lista = itensDoChecklist(regras, com.referencia, null);
  const ids = lista.map((i) => i.id);
  assert.ok(ids.includes("autos_trt2") && !ids.includes("autos_trt15"));
  assert.doesNotMatch(JSON.stringify(lista.map((i) => [i.titulo, i.por_que, i.onde])), /15ª/);
  // Sem o campo e sem número de processo, ficam as duas regiões e o aviso.
  const sem = um(doc("t"), imovel("t", "2027-01-03", { ...extra, tribunal: null }));
  assert.match(textoDaLista(sem.referencia), /não informa o tribunal/);
  assert.match(JSON.stringify(itensDoChecklist(regras, sem.referencia, null).map((i) => i.onde)), /15ª Região/);
});

test("etapa Aprovado para lance: a frase depende do máximo e do lance vigente", () => {
  const frase = (extra) => textoDaEtapa({ etapa: "aprovado", aberto: true, modalidade: "judicial", lanceMax: 5e6, lance: 7.41e6, ...extra });
  assert.equal(frase(), "Seu máximo (R$ 5.000.000,00) está abaixo do lance mínimo (R$ 7.410.000,00): com esse limite não dá para dar lance nesta praça.");
  assert.equal(frase({ lanceMax: null }), "Defina o seu lance máximo antes do leilão.");
  assert.match(frase({ lanceMax: 7.41e6 }), /dá para dar lance até o seu máximo \(R\$ 7\.410\.000,00\)/);
  assert.match(frase({ lance: null }), /não informa o lance mínimo/);
  assert.doesNotMatch(frase({ lance: null }), /dá para dar lance/);
  assert.match(frase({ modalidade: "venda_direta" }), /abaixo do preço de venda/);
  assert.doesNotMatch(["", null].map((lanceMax) => frase({ modalidade: "venda_direta", lanceMax })).join(), /praça|leilão/);
  assert.equal(frase({ aberto: false }), "Estudo feito.", "leilão encerrado não promete lance");
  assert.match(frase({ etapa: "analise" }), /^Em estudo/);
});

test("ao aprovar, a folha lista o que ainda falta conferir", () => {
  const de = (extra) => um(doc("a", { etapa: "aprovado", lance_max: 100, ...extra }), imovel("a", "2027-01-02", { sinais: ["recurso_pendente"] }));
  const item = de();
  assert.equal(textoDoQueFaltaConferir(item), `Ainda a conferir: checklist 0 de ${item.checklist.total}, ação pendente.`);
  assert.equal(textoDoQueFaltaConferir(de({ etapa: "analise" })), "");
  assert.equal(textoDoQueFaltaConferir({ etapa: "aprovado", pendencias: [{ tipo: "sem_lance", texto: "sem lance máximo" }], sinais: [] }), "");
});

test("agenda não repete quem está no bloco de decisão, e o número do grupo conta todos", () => {
  const itens = montar([
    [doc("a"), imovel("a", "2027-01-02")],
    [doc("b"), imovel("b", "2027-01-03")],
    [doc("c"), imovel("c", "2027-02-10")],
  ]);
  const ver = (ids) => semOsDoBloco(agruparPorData(itens), new Set(ids)).map((g) => [g.id, g.itens.map((i) => i.id), g.total, g.acima]);
  assert.deepEqual(ver(["a"]), [["semana", ["b"], 2, 1], ["depois", ["c"], 1, 0]]);
  assert.deepEqual(ver(["a", "b"]), [["semana", [], 2, 2], ["depois", ["c"], 1, 0]]);
});

test("com uma data só, a praça não ganha número", () => {
  const data = "2027-01-05T10:00:00-03:00";
  const praca = (pracas) => pracaNumerada(um(doc("p"), imovel("p", data, { modalidade: "judicial", pracas })))?.n ?? null;
  assert.equal(praca([{ n: 1, data, lance_min: 1 }]), null);
  assert.equal(praca([{ n: 2, data, lance_min: 1 }]), 2);
  assert.equal(praca([{ n: 1, data, lance_min: 2 }, { n: 2, data: "2027-01-20T10:00:00-03:00", lance_min: 1 }]), 1);
});

test("pendências: o que falta, em palavras", () => {
  const sinais = ["recurso_pendente", "ocupado", "fracao_ideal"];
  const total = um(doc("a"), imovel("a", "2027-01-02")).checklist.total;
  const sem = um(doc("a"), imovel("a", "2027-01-02", { sinais: ["recurso_pendente"] }));
  assert.equal(textoDasPendencias(sem.pendencias, sem.sinais), `Sem lance máximo, checklist 0 de ${total}, ação pendente`);
  const abaixo = um(doc("a", { lance_max: 100 }), imovel("a", "2027-01-02", { sinais }));
  assert.match(textoDasPendencias(abaixo.pendencias, abaixo.sinais), new RegExp(`^Máximo abaixo do mínimo, checklist 0 de ${total}, .*, mais 1 alerta$`));

  // No bloco de decisão, o que depende da pessoa e o risco do imóvel vão separados.
  assert.deepEqual(partesDaDecisao(sem.pendencias, sem.sinais), { fazer: `definir o lance máximo, conferir o checklist (0 de ${total})`, riscos: "ação pendente" });
  const quatro = partesDaDecisao(abaixo.pendencias, [...sinais, "arrendamento"]);
  assert.match(quatro.fazer, /^rever o lance máximo, abaixo do mínimo, conferir o checklist/);
  assert.match(quatro.riscos, /^[^,]+, [^,]+, [^,]+ e mais 1$/);

  const tudoMarcado = Object.fromEntries(regras.checklist.map((i) => [i.id, true]));
  const resolvido = um(doc("a", { lance_max: 800000, checklist: tudoMarcado }), imovel("a", "2027-01-02"));
  assert.deepEqual(resolvido.pendencias, []);
  assert.deepEqual(partesDaDecisao([], []), { fazer: "", riscos: "" });
  assert.deepEqual(precisamDeDecisao([resolvido]), []);
  assert.deepEqual(um(doc("a", { etapa: "descartado" }), imovel("a", "2027-01-02")).pendencias, []);
  assert.deepEqual(um(doc("a"), imovel("a", "2026-12-01")).pendencias, [], "leilão encerrado não tem o que decidir");
  const semRegras = um(doc("a"), imovel("a", "2027-01-02"), { regras: null });
  assert.equal(textoDasPendencias(semRegras.pendencias), "Sem lance máximo", "sem a lista não se sabe quanto falta");
});

test("pendências na venda direta: valor máximo e preço de venda, sem falar em lance", () => {
  const venda = { modalidade: "venda_direta" };
  const sem = um(doc("v"), imovel("v", "2027-01-02", venda), { regras: null });
  assert.equal(textoDasPendencias(sem.pendencias), "Sem valor máximo");
  assert.equal(partesDaDecisao(sem.pendencias).fazer, "definir o valor máximo");
  const abaixo = um(doc("v", { lance_max: 100 }), imovel("v", "2027-01-02", venda), { regras: null });
  assert.equal(textoDasPendencias(abaixo.pendencias), "Máximo abaixo do preço");
  assert.equal(partesDaDecisao(abaixo.pendencias).fazer, "rever o valor máximo, abaixo do preço");
  // No leilão nada muda, e o formato das pendências continua o mesmo.
  const leilao = um(doc("l"), imovel("l", "2027-01-02"), { regras: null });
  assert.deepEqual(leilao.pendencias, [{ tipo: "sem_lance", texto: "sem lance máximo" }]);
});

test("precisa de decisão: até 7 dias, do mais urgente para o menos", () => {
  const itens = montar([
    [doc("oito"), imovel("oito", "2027-01-06T09:00:00-03:00")],
    [doc("sete"), imovel("sete", "2027-01-05T09:00:00-03:00")],
    [doc("hoje"), imovel("hoje", "2026-12-29T15:00:00-03:00")],
    [doc("sem"), imovel("sem", null)],
    [doc("ganho", { etapa: "arrematado" }), imovel("ganho", "2026-12-30T10:00:00-03:00")],
  ]);
  assert.deepEqual(precisamDeDecisao(itens).map((i) => i.id), ["hoje", "sete"]);
});

test("data de outro anúncio do mesmo imóvel manda na agenda e é avisada", () => {
  const outra = { data: "2026-12-31T10:00:00-03:00", fonte: "Superbid", url: "https://www.superbid.net/x", lance_min: null };
  const [perto, longe] = montar([
    [doc("a"), imovel("a", "2027-02-01T16:00:00-03:00", { data_divergente: outra })],
    [doc("b"), imovel("b", "2027-01-02T16:00:00-03:00")],
  ]);
  assert.deepEqual(grupos(agruparPorData([longe, perto])), [["semana", ["a", "b"]]]);
  assert.match(textoDaData(perto), /31 dez · 10h/);
  assert.equal(perto.prazo.urgencia.dias, 2);
  assert.match(textoDaOutraData(perto), /^Datas divergentes: 31 dez em outro anúncio \(Superbid\), 1 fev neste\. Confira no edital\.$/);
  assert.equal(textoDaOutraData(longe), "");
  assert.deepEqual(precisamDeDecisao([perto, longe]).map((i) => i.id), ["a", "b"]);
  assert.match(resumoEmTexto([perto], AGORA), /Datas divergentes: 31 dez em outro anúncio/);
  const linha = linhasDoCsv([perto])[0];
  assert.equal(linha[CABECALHO_CSV.indexOf("Próxima data")], "01/02/2027 16:00");
  assert.equal(linha[CABECALHO_CSV.indexOf("Data em outro anúncio")], "31/12/2026 10:00");
  // Só o dia, sem horário: no próprio dia o leilão é hoje, não encerrado.
  const hoje = um(doc("a"), imovel("a", "2027-02-01T16:00:00-03:00", { data_divergente: { ...outra, data: "2026-12-29" } }));
  assert.equal(hoje.prazo.urgencia.nivel, "hoje");
  // Leilão encerrado ou suspenso não herda a data do outro anúncio.
  const suspenso = um(doc("a"), imovel("a", "2027-02-01T16:00:00-03:00", { status: "suspenso", data_divergente: outra }));
  assert.equal(suspenso.prazo.divergente, null);
});

test("lance menor em outro anúncio é avisado na tela, no resumo e na planilha", () => {
  const menor = { lance_min: 700000.5, fonte: "Superbid", url: "https://www.example.com/x", data: null };
  const com = (lance_divergente, extra = {}) => um(doc("a"), imovel("a", "2027-01-02T16:00:00-03:00", { lance_divergente, ...extra }));
  const item = com(menor);
  assert.equal(textoDoLanceMenor(item), "Outro anúncio com lance menor: R$ 700.000,50 (Superbid).");
  assert.match(resumoEmTexto([item], AGORA), /Outro anúncio com lance menor/);
  const coluna = CABECALHO_CSV.indexOf("Lance em outro anúncio");
  assert.equal(linhasDoCsv([item])[0][coluna], "700000,5");
  // Sem o campo, com lance maior, com data passada ou com o leilão fora de disputa: nada a dizer.
  const semAviso = [com(undefined), com({ ...menor, lance_min: 800000 }), com({ ...menor, data: "2026-12-01" }), com(menor, { status: "suspenso" }), um(doc("x"), null)];
  for (const i of semAviso) {
    assert.equal(textoDoLanceMenor(i), "");
    assert.equal(linhasDoCsv([i])[0][coluna], "");
  }
});
