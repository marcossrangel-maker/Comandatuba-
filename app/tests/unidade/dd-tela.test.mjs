/** Pedido de análise (estado único) e leitura do resultado para a tela da análise. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { ALCANCE_DD, estadoDoPedido, NIVEIS_DD } from "../../js/nucleo/dd.js";
import { fraseDaProximaRodada, previsaoDaRodada } from "../../js/nucleo/rotina.js";
import {
  analiseLimitada,
  fatosDaAnalise,
  fontesAgrupadas,
  limitesAgrupados,
  memorandoDaTela,
  procedenciaDoAchado,
  textoDoMemorando,
} from "../../js/telas/dd/analise.js";

const AGORA = Date.parse("2026-12-30T08:30:00-03:00");
const MADRUGADA = Date.parse("2026-12-30T05:00:00-03:00");
const PEDIDO = { id: "x", status: "pendente", nivel: "automatica", pedido_em: "2026-12-30T08:29:00-03:00" };

test("previsão da atualização automática: hoje antes das 6h17 de Brasília, amanhã depois", () => {
  assert.match(previsaoDaRodada(AGORA), /^amanhã, por volta das 6h17/);
  assert.match(previsaoDaRodada(MADRUGADA), /^hoje, por volta das 6h17/);
  assert.match(previsaoDaRodada(Date.parse("2026-12-30T23:30:00-03:00")), /^amanhã/);
  assert.equal(previsaoDaRodada(AGORA, "segundas e quintas"), "");
  assert.match(fraseDaProximaRodada(""), /todos os dias de manhã, por volta das 6h17/);
  assert.match(fraseDaProximaRodada("todo dia de manhã; relatório às segundas e quintas"), /por volta das 6h17/);
});

test("pedido em curso: um estado só, conforme a análise começou na hora ou não", () => {
  const fila = estadoDoPedido(PEDIDO, { agora: AGORA });
  assert.equal(fila.situacao, "fila");
  assert.match(fila.texto, /^Entra na próxima atualização automática: amanhã, por volta das 6h17/);
  const chamada = estadoDoPedido({ ...PEDIDO, disparado_em: "2026-12-30T08:29:30-03:00" }, { agora: AGORA });
  assert.equal(chamada.situacao, "chamada");
  assert.match(chamada.texto, /^A análise foi pedida em 30\/12 às 8h29\. O resultado costuma levar alguns minutos e aparece na tela do imóvel\.$/);
  const atrasada = estadoDoPedido({ ...PEDIDO, disparado_em: "2026-12-30T04:00:00-03:00" }, { agora: AGORA });
  assert.equal(atrasada.situacao, "atrasada");
  assert.match(atrasada.texto, /ainda não trouxe o resultado.*próxima atualização automática: amanhã/);
  assert.deepEqual([fila, chamada, atrasada].map((e) => e.comData === true), [false, true, true], "só o texto sem data ganha a data ao lado");
  const porAgenda = estadoDoPedido(PEDIDO, { agora: AGORA, agenda: "segundas e quintas" });
  assert.equal(porAgenda.texto, "Entra na próxima atualização automática. Ela acontece segundas e quintas.");
  const textos = [fila, chamada, atrasada, porAgenda, estadoDoPedido({ ...PEDIDO, status: "em_andamento", nivel: "aprofundada" }, { agora: AGORA })];
  for (const e of textos) assert.doesNotMatch(e.texto, /rodada|sessão/);
  assert.match(NIVEIS_DD.find((n) => n.id === "aprofundada").ajuda, /número do processo ou dos documentos anexados.*Fica pronta na atualização automática seguinte \(por volta das 6h20\), uma análise aprofundada por dia\./);
  assert.equal(estadoDoPedido({ ...PEDIDO, status: "em_andamento" }, { agora: AGORA }).situacao, "andamento");
  assert.equal(estadoDoPedido(PEDIDO, { agora: AGORA, local: true }).situacao, "local");
  assert.match(estadoDoPedido({ ...PEDIDO, nivel: "aprofundada" }, { agora: AGORA }).texto, /parte aprofundada vem depois/);
  for (const status of ["concluida", "erro"]) assert.equal(estadoDoPedido({ ...PEDIDO, status }, { agora: AGORA }), null);
  assert.equal(estadoDoPedido(null, { agora: AGORA }), null);
  assert.match(ALCANCE_DD, /Não substitui a leitura da matrícula e do edital/);
});

const naoLido = (tipo, titulo, obs) => ({ tipo, titulo, lido: false, paginas: 0, obs, url: `https://www.example.com/${titulo}` });
const MOTIVO = "Não foi possível baixar o documento nesta rodada. Abra o link, baixe o arquivo e anexe ao pedido para que ele seja lido.";
const DOC = {
  documentos: [naoLido("edital", "Edital", MOTIVO), naoLido("edital", "Edital 2", MOTIVO), naoLido("matricula", "Matrícula", MOTIVO)],
  consultas: [{ base: "DataJud", feita: false, motivo: "sem resposta" }],
  fatos: { matricula: "123", cartorio: "RI de Atibaia", ocupacao: "ocupado", area_ha: 10, area_origem: "anuncio" },
};

test("documentos que falharam pelo mesmo motivo ficam em uma linha, com os links de todos", () => {
  const linhas = fontesAgrupadas(DOC);
  assert.deepEqual(linhas.map((l) => [l.titulo, l.quantos, l.links.length]), [["2 editais e matrícula", 3, 3], ["DataJud", 1, 0]]);
  assert.match(linhas[0].detalhe, /^Não lidos\. Não foi possível baixar os documentos desta vez\./);
  assert.deepEqual(fontesAgrupadas({}), []);
});

test("limites: um download que falhou por documento vira uma linha com a contagem", () => {
  const falha = (t) => `Não foi possível ler o documento "${t}": download não feito (--sem-rede).`;
  const limites = limitesAgrupados({ ...DOC, limites: ["Primeiro.", falha("Edital"), falha("Edital 2"), falha("Matrícula"), "Último.", "Último."] });
  assert.deepEqual(limites, [
    "Primeiro.",
    "Não foi possível ler 3 documentos (2 editais e matrícula): o arquivo não foi baixado desta vez.",
    "Último.",
  ]);
});

test("análise limitada: diz o que ficou sem ler", () => {
  assert.equal(analiseLimitada(DOC).titulo, "Análise limitada ao anúncio");
  const lido = (tipo) => ({ tipo, titulo: tipo, lido: true });
  assert.equal(analiseLimitada({ documentos: [lido("edital")] }).titulo, "A matrícula não foi lida");
  assert.equal(analiseLimitada({ documentos: [lido("laudo")] }).titulo, "O edital e a matrícula não foram lidos");
  assert.equal(analiseLimitada({ documentos: [lido("edital"), lido("matricula")] }), null);
});

test("fatos: valores em texto de gente e essenciais vazios como não informados", () => {
  const fatos = Object.fromEntries(fatosDaAnalise(DOC, { modalidade: "judicial" }).map((l) => [l.id, l.valores]));
  assert.deepEqual(fatos.ocupacao, ["Ocupado, segundo o anúncio"]);
  assert.deepEqual(fatos.cartorio, ["Registro de Imóveis de Atibaia"]);
  assert.deepEqual(fatos.processo, []);
  assert.deepEqual(fatos.onus, []);
  const processo = (extra) => fatosDaAnalise({ fatos: { processo: "0010777-93.2023.5.15.0099", ...extra } }).find((l) => l.id === "processo").rotulo;
  assert.equal(processo({ processo_origem: "número informado no pedido" }), "Processo informado por você");
  assert.equal(processo({}), "Processo");
  assert.equal("executado" in fatos, false);
  const comDocumento = fatosDaAnalise({ documentos: [{ tipo: "edital", lido: true }], fatos: { ocupacao: "ocupado" } });
  assert.deepEqual(comDocumento.find((l) => l.id === "ocupacao").valores, ["Ocupado"]);
  assert.deepEqual(fatosDaAnalise({ fatos: { ocupacao: "nao_informado" } }).find((l) => l.id === "ocupacao").valores, []);
});

test("achado sem trecho usa a procedência guardada pela coleta", () => {
  const regras = { porId: new Map([["r1", { id: "r1", sinal: "usufruto" }]]) };
  const imovel = { sinais_trechos: { usufruto: "gravado com usufruto" } };
  assert.equal(procedenciaDoAchado({ id: "r1" }, imovel, regras), 'Trecho do anúncio: "gravado com usufruto"');
  assert.equal(procedenciaDoAchado({ id: "outro" }, imovel, regras), "");
  assert.equal(procedenciaDoAchado({ id: "r1" }, undefined, null), "");
});

test("pendências: limpas na tela, marcadas no arquivo exportado", () => {
  const doc = {
    memorando_md: "# Memorando\n\nValor [VERIFICAR: índice de correção].",
    achados: [{ confirmar: ["[CONFIRMAR: quem ocupa]", "Índice de correção"] }],
    custos: { itens: [{ titulo: "ITBI", confirmar: "A alíquota do município." }] },
  };
  assert.equal(memorandoDaTela(doc), "# Memorando\n\nValor **A confirmar:** índice de correção.");
  const arquivo = textoDoMemorando(doc);
  assert.match(arquivo, /Valor \[CONFIRMAR: índice de correção\]\./);
  assert.match(arquivo, /- \[CONFIRMAR: Quem ocupa\]\n- \[CONFIRMAR: ITBI: A alíquota do município\.\]/);
  assert.equal(arquivo.match(/ndice de correção/g).length, 1);
});
