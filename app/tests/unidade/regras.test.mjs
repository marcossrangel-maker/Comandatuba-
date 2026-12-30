import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  prepararRegras,
  checklistDaModalidade,
  checklistDoImovel,
  baseLegalPara,
  basePara,
  regrasInformativasPara,
  notaDoRamo,
  notaDoCusto,
  glossario,
  termoDoGlossario,
  buscarTermos,
  regrasDosSinais,
  textoParaVenda,
  condicaoDoRamo,
  caminhosDoProcesso,
  consultasDosAutos,
  baseCurta,
  frasesDe,
  referenciaPorId,
  topicosDe,
} from "../../js/nucleo/regras.js";
import { SINAIS } from "../../js/dominio/formato.js";

const caminho = fileURLToPath(new URL("../../data/regras.json", import.meta.url));
const bruto = JSON.parse(readFileSync(caminho, "utf8"));
const catalogo = prepararRegras(structuredClone(bruto));
/** Catálogo da geração nova: textos em linguagem comum, ramos e glossário. */
const novo = Array.isArray(bruto.glossario);

test("o catálogo embutido é válido e cobre todos os sinais do app", () => {
  assert.ok(catalogo);
  assert.ok(catalogo.regras.length >= 20);
  const recentes = ["indisponibilidade", "maior_area"];
  for (const sinal of SINAIS.filter((s) => novo || !recentes.includes(s))) assert.ok(catalogo.porSinal.get(sinal), `falta regra para o sinal ${sinal}`);
  assert.match(catalogo.conferidoEm, /^\d{4}-\d{2}-\d{2}$/);
  assert.ok(catalogo.aviso.length > 20);
});

test("toda referência tem link https e resumo rotulado; nada de travessão", () => {
  const texto = JSON.stringify(bruto);
  assert.equal(texto.includes("\u2014"), false);
  for (const r of catalogo.regras) {
    for (const b of r.base_legal) {
      assert.match(b.url, /^https:\/\//, `${r.id}: ${b.ref}`);
      assert.match(b.nota, /^Resumo: /, `${r.id}: ${b.ref}`);
      assert.equal(typeof b.verificado, "boolean");
    }
    for (const j of r.jurisprudencia) {
      assert.match(j.url, /^https:\/\//, `${r.id}: ${j.numero}`);
      assert.ok(j.tribunal && j.numero, `${r.id}: precedente sem tribunal ou número`);
      assert.equal(j.confirmado, true, `${r.id}: precedente não confirmado deve virar item de "confirmar"`);
    }
    for (const c of r.confirmar) {
      assert.ok(typeof c === "string" && c.trim(), `${r.id}: pendência vazia`);
      if (novo) assert.doesNotMatch(c, /\[(VERIFICAR|CONFIRMAR)/, `${r.id}: a tela já diz que falta confirmar`);
    }
  }
});

test("filtros por modalidade e por sinais", () => {
  const lista = checklistDaModalidade(catalogo, "extrajudicial").map((i) => i.id);
  assert.ok(lista.includes("consolidacao"));
  assert.equal(lista.includes("autos_processo"), false);
  const doImovel = regrasDosSinais(catalogo, ["ocupado", "fracao_ideal", "inexistente"]);
  assert.deepEqual(doImovel.map((r) => r.id), ["fracao_ideal", "ocupado"]);
});

test("formato inesperado devolve null", () => {
  assert.equal(prepararRegras(null), null);
  assert.equal(prepararRegras({ regras: "x" }), null);
});

/* ------------------------------------------------------------------ campos novos, com catálogo fictício */

const ficticio = () =>
  prepararRegras({
    regras: [
      {
        id: "ocupacao", titulo: "Ocupação", sinal: "ocupado", gravidade: "atencao", em_resumo: " Pode haver gente morando. ",
        notas_ramo: { trabalho: "Nota só do trabalho." },
        base_legal: [
          { ref: "A" },
          { ref: "B", modalidades: ["extrajudicial"] },
          { ref: "C", modalidades: ["judicial"], ramos: ["trabalho"] },
          { ref: "D", ramos: ["estadual", "federal"] },
        ],
      },
      { id: "pagamento", titulo: "Pagamento", modalidades: ["judicial"] },
      { id: "execucao_trabalhista", titulo: "Trabalhista", modalidades: ["judicial"], ramos: ["trabalho"] },
      { id: "consolidacao", titulo: "Consolidação", modalidades: ["extrajudicial"] },
      { id: "imposto", titulo: "Imposto" },
    ],
    checklist: [
      { id: "edital", titulo: "Edital" },
      { id: "autos", titulo: "Autos", modalidades: ["judicial"] },
      { id: "esaj", titulo: "e-SAJ", modalidades: ["judicial"], ramos: ["estadual"] },
      { id: "pje", titulo: "PJe", ramos: ["trabalho"] },
    ],
    glossario: [
      { id: "praca", termo: "Praça", curto: "Rodada do leilão.", texto: "Cada rodada do leilão.", regra: "pagamento" },
      { id: "arrematacao", termo: "Arrematação", curto: "Compra em leilão." },
      { id: "edital", termo: "Édito fictício", texto: "Regras da venda." },
      { id: "praca", termo: "Repetido", texto: "x" },
      { termo: "Sem id", texto: "x" },
      null,
    ],
  });
const ids = (lista) => lista.map((i) => i.id ?? i.ref);
const doTrabalho = { modalidade: "judicial", ramo: "trabalho" };
const estadual = { modalidade: "judicial", ramo: null, processo: "0000000-00.2020.8.26.0000" };
const semRamo = { modalidade: "judicial" };
const extrajudicial = { modalidade: "extrajudicial" };

test("checklistDoImovel filtra por modalidade e ramo; ramo desconhecido mostra todos", () => {
  const c = ficticio();
  assert.deepEqual(ids(checklistDoImovel(c, doTrabalho)), ["edital", "autos", "pje"]);
  assert.deepEqual(ids(checklistDoImovel(c, estadual)), ["edital", "autos", "esaj"]);
  assert.deepEqual(ids(checklistDoImovel(c, semRamo)), ["edital", "autos", "esaj", "pje"]);
  assert.deepEqual(ids(checklistDoImovel(c, extrajudicial)), ["edital"], "item de ramo é só para leilão judicial");
  assert.deepEqual(ids(checklistDoImovel(c, { modalidade: "outro" })), ["edital", "autos", "esaj", "pje"]);
  assert.deepEqual(checklistDoImovel(null, semRamo), []);
});

test("basePara tira da linha da base o que não vale para o tipo de venda", () => {
  const regra = { ...ficticio().porId.get("ocupacao"), base: "A; B; C; Edital, item 3" };
  assert.equal(basePara(regra, doTrabalho), "A; C; Edital, item 3");
  assert.equal(basePara(regra, extrajudicial), "A; B; Edital, item 3");
  assert.equal(basePara(regra, null), regra.base);
  assert.equal(basePara({ id: "sem" }, doTrabalho), "");
  assert.equal(basePara(undefined, doTrabalho), "");
  const comissao = catalogo.porId.get("comissao_leiloeiro");
  assert.match(basePara(comissao, { modalidade: "judicial" }), /^CPC, art\. 884, .*; Decreto 21\.981\/1932.*; Resolução CNJ 236/);
  assert.match(basePara(comissao, extrajudicial), /^Decreto 21\.981\/1932, [^;]*$/, "CPC e CNJ só valem no leilão judicial");
});

test("baseLegalPara, regrasInformativasPara e notaDoRamo", () => {
  const c = ficticio();
  const regra = c.porId.get("ocupacao");
  assert.deepEqual(ids(baseLegalPara(regra, doTrabalho)), ["A", "C"]);
  assert.deepEqual(ids(baseLegalPara(regra, estadual)), ["A", "D"]);
  assert.deepEqual(ids(baseLegalPara(regra, extrajudicial)), ["A", "B"]);
  assert.deepEqual(ids(baseLegalPara(regra, null)), ["A", "B", "C", "D"], "sem imóvel, tudo");
  assert.deepEqual(baseLegalPara(null, estadual), []);
  assert.deepEqual(ids(regrasInformativasPara(c, doTrabalho)), ["pagamento", "execucao_trabalhista", "imposto"]);
  assert.deepEqual(ids(regrasInformativasPara(c, estadual)), ["pagamento", "imposto"]);
  assert.deepEqual(ids(regrasInformativasPara(c, extrajudicial)), ["consolidacao", "imposto"]);
  assert.equal(notaDoRamo(regra, doTrabalho), "Nota só do trabalho.");
  assert.equal(notaDoRamo(regra, estadual), "");
  assert.equal(notaDoRamo(regra, semRamo), "");
  assert.equal(notaDoRamo(undefined, doTrabalho), "");
  assert.equal(regra.em_resumo, "Pode haver gente morando.");
});

test("textoParaVenda mostra o que vale para o tipo de venda e guarda o resto", () => {
  const partes = [
    { texto: "Vale sempre.", modalidades: null },
    { texto: "Só no judicial.", modalidades: ["judicial"] },
    { texto: "Fora do judicial.", modalidades: ["extrajudicial", "venda_direta"] },
  ];
  const regra = { por_que_importa: "Vale sempre. Só no judicial. Fora do judicial.", por_que_partes: partes, o_que_fazer: "Conferir." };
  assert.deepEqual(textoParaVenda(regra, "por_que_importa", doTrabalho), { aqui: ["Vale sempre.", "Só no judicial."], outras: [partes[2]] });
  assert.deepEqual(textoParaVenda(regra, "por_que_importa", extrajudicial).outras, [partes[1]]);
  for (const semTipo of [null, undefined, {}, { modalidade: "outro" }]) {
    assert.deepEqual(textoParaVenda(regra, "por_que_importa", semTipo), { aqui: [regra.por_que_importa], outras: [] });
  }
  assert.deepEqual(textoParaVenda(regra, "o_que_fazer", doTrabalho), { aqui: ["Conferir."], outras: [] }, "sem a divisão, o texto inteiro");
  assert.deepEqual(textoParaVenda({ ...regra, por_que_partes: [partes[2]] }, "por_que_importa", doTrabalho).aqui, [regra.por_que_importa], "nenhum trecho serve");
  assert.deepEqual(textoParaVenda({}, "por_que_importa", doTrabalho), { aqui: [], outras: [] });
  assert.deepEqual(textoParaVenda({ ...regra, por_que_partes: "x" }, "por_que_importa", doTrabalho).aqui, [regra.por_que_importa]);
});

test("condicaoDoRamo só quando não se sabe onde o leilão judicial corre", () => {
  const regra = ficticio().porId.get("execucao_trabalhista");
  assert.equal(condicaoDoRamo(regra, semRamo), "Só vale se o processo correr na Justiça do Trabalho. O anúncio não diz onde corre.");
  assert.equal(condicaoDoRamo(regra, doTrabalho), "");
  assert.equal(condicaoDoRamo(regra, extrajudicial), "");
  assert.equal(condicaoDoRamo(regra, null), "");
  assert.equal(condicaoDoRamo({ ramos: [] }, semRamo), "");
});

test("consultasDosAutos: as do tribunal, ou as do ramo quando só ele é conhecido", () => {
  assert.ok(ids(consultasDosAutos(catalogo, estadual)).includes("autos_processo"));
  assert.deepEqual(ids(consultasDosAutos(catalogo, { modalidade: "judicial", tribunal: "TRT15", ramo: "trabalho" })), ["autos_trt15"]);
  assert.deepEqual(ids(consultasDosAutos(catalogo, doTrabalho)).sort(), ["autos_trt15", "autos_trt2"]);
  assert.deepEqual(consultasDosAutos(catalogo, semRamo), []);
  assert.deepEqual(consultasDosAutos(catalogo, extrajudicial), []);
  assert.deepEqual(consultasDosAutos(null, estadual), []);
});

test("caminhosDoProcesso: só o tribunal conhecido, os do ramo ou os de todas as Justiças, com o que falta saber", () => {
  const trt15 = caminhosDoProcesso(catalogo, { modalidade: "judicial", tribunal: "TRT15" });
  assert.deepEqual([ids(trt15.consultas), trt15.aviso], [["autos_trt15"], ""]);
  const ramo = caminhosDoProcesso(catalogo, doTrabalho);
  assert.deepEqual(ids(ramo.consultas).sort(), ["autos_trt15", "autos_trt2"]);
  assert.match(ramo.aviso, /corre na Justiça do Trabalho, mas o anúncio não informa o tribunal/);
  const nada = caminhosDoProcesso(catalogo, semRamo);
  for (const id of ["autos_processo", "autos_trt2", "autos_trt15", "autos_trf3"]) assert.ok(ids(nada.consultas).includes(id), id);
  assert.match(nada.aviso, /não informa em qual Justiça o processo corre/);
  assert.equal(caminhosDoProcesso(catalogo, estadual).aviso, "");
});

test("tópicos: até duas frases é parágrafo; acima disso, uma ideia por linha, sem quebrar abreviação", () => {
  assert.deepEqual(frasesDe("Ver o art. 5 da lei. Pedir ao Rel. Min. Fulano o acórdão. Fim."), ["Ver o art. 5 da lei.", "Pedir ao Rel. Min. Fulano o acórdão.", "Fim."]);
  assert.deepEqual(topicosDe("Primeira. Segunda."), ["Primeira. Segunda."]);
  assert.deepEqual(topicosDe(["Primeira.", "Segunda."]), ["Primeira. Segunda."]);
  assert.deepEqual(topicosDe("Primeira. Segunda. Terceira."), ["Primeira.", "Segunda.", "Terceira."]);
  assert.deepEqual(topicosDe(["Um. Dois.", "Três."]), ["Um. Dois.", "Três."], "a divisão do catálogo vale quando já é curta");
  assert.deepEqual(topicosDe(""), []);
  // Nenhum texto do catálogo se perde nem se repete ao virar tópicos.
  for (const r of catalogo.regras) for (const campo of ["por_que_importa", "o_que_fazer"]) assert.equal(topicosDe(r[campo]).join(" "), r[campo].trim(), `${r.id}, ${campo}`);
});

test("em resumo e o que é também se dividem por tipo de venda, quando o catálogo traz as partes", () => {
  const partes = [{ texto: "Vale sempre." }, { texto: "Só no judicial.", modalidades: ["judicial"] }];
  const regra = { em_resumo: "Inteiro.", em_resumo_partes: partes, resumo: "O que é inteiro.", o_que_e_partes: partes };
  for (const campo of ["em_resumo", "resumo"]) {
    assert.deepEqual(textoParaVenda(regra, campo, extrajudicial).aqui, ["Vale sempre."]);
    assert.deepEqual(textoParaVenda(regra, campo, estadual).aqui, ["Vale sempre.", "Só no judicial."]);
  }
  assert.deepEqual(textoParaVenda({ em_resumo: "Inteiro." }, "em_resumo", estadual).aqui, ["Inteiro."]);
});

test("referência pelo id e em uma linha curta", () => {
  assert.match(referenciaPorId(catalogo, "cpc-886").url, /^https:/);
  assert.equal(referenciaPorId(catalogo, "nao-existe"), null);
  assert.equal(referenciaPorId(null, "cpc-886"), null);
  assert.equal(baseCurta("CLT (Decreto-Lei 5.452/1943), art. 888, caput (redação da Lei 5.584/1970)"), "CLT, art. 888, caput");
  assert.equal(baseCurta(undefined), "");
});

test("notaDoCusto lê o catálogo novo e o antigo", () => {
  assert.deepEqual(notaDoCusto({ nota: "Imposto da cidade.", confirmar: "A alíquota no município." }), {
    nota: "Imposto da cidade.",
    confirmar: "A alíquota no município.",
  });
  assert.deepEqual(notaDoCusto({ nota: "[VERIFICAR: alíquota no município]" }), { nota: "", confirmar: "Alíquota no município" });
  assert.deepEqual(notaDoCusto({}), { nota: "", confirmar: "" });
  assert.deepEqual(notaDoCusto(null), { nota: "", confirmar: "" });
});

test("glossário: ordem alfabética, sem repetidos, com busca sem acento", () => {
  const c = ficticio();
  assert.deepEqual(ids(glossario(c)), ["arrematacao", "edital", "praca"]);
  assert.equal(termoDoGlossario(c, "praca").regra, "pagamento");
  assert.equal(termoDoGlossario(c, "arrematacao").texto, "Compra em leilão.", "sem texto, vale o curto");
  assert.equal(termoDoGlossario(c, "nao_existe"), null);
  assert.deepEqual(ids(buscarTermos(glossario(c), "PRACA")), ["praca"]);
  assert.deepEqual(ids(buscarTermos(glossario(c), "leilão")), ["arrematacao", "praca"]);
  assert.deepEqual(ids(buscarTermos(glossario(c), "leilao rodada")), ["praca"]);
  assert.equal(buscarTermos(glossario(c), "  ").length, 3);
});

test("catálogo antigo, sem os campos novos, continua funcionando", () => {
  const antigo = prepararRegras({ regras: [{ id: "a", titulo: "A", base_legal: [{ ref: "X" }] }], checklist: [{ id: "i", titulo: "I" }] });
  assert.deepEqual(glossario(antigo), []);
  assert.equal(termoDoGlossario(antigo, "praca"), null);
  assert.deepEqual(glossario(null), []);
  assert.equal(termoDoGlossario(null, "praca"), null);
  assert.deepEqual(ids(checklistDoImovel(antigo, estadual)), ["i"]);
  assert.deepEqual(ids(baseLegalPara(antigo.regras[0], estadual)), ["X"]);
  assert.equal(antigo.regras[0].em_resumo, "");
  assert.equal(antigo.regras[0].controversia, "");
});
