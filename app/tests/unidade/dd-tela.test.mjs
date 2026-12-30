/** Pedido de análise (estado único) e leitura do resultado para a tela da análise. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { ALCANCE_DD, estadoDoPedido, NIVEIS_DD } from "../../js/nucleo/dd.js";
import { faltaParaAprofundada, textoDoPrazo } from "../../js/telas/detalhe/dd-calculo.js";
import { fraseDaProximaRodada, previsaoDaRodada, textoDaAgenda } from "../../js/nucleo/rotina.js";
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

test("previsão da atualização automática: hoje antes das 6h20 de Brasília, amanhã depois", () => {
  assert.match(previsaoDaRodada(AGORA), /^amanhã, por volta das 6h20/);
  assert.match(previsaoDaRodada(MADRUGADA), /^hoje, por volta das 6h20/);
  assert.match(previsaoDaRodada(Date.parse("2026-12-30T23:30:00-03:00")), /^amanhã/);
  assert.equal(previsaoDaRodada(AGORA, "segundas e quintas"), "");
  assert.equal(textoDaAgenda("todo dia de manhã; relatório às segundas e quintas"), "todo dia, por volta das 6h20 (horário de Brasília)");
  assert.match(fraseDaProximaRodada(""), /todo dia, por volta das 6h20 \(horário de Brasília\)\.$/);
  assert.match(fraseDaProximaRodada("todo dia de manhã; relatório às segundas e quintas"), /por volta das 6h20/);
});

test("pedido em curso: um estado só, conforme a análise começou na hora ou não", () => {
  const fila = estadoDoPedido(PEDIDO, { agora: AGORA });
  assert.equal(fila.situacao, "fila");
  assert.match(fila.texto, /^Entra na próxima atualização automática: amanhã, por volta das 6h20/);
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
  assert.match(NIVEIS_DD.find((n) => n.id === "aprofundada").ajuda, /número do processo ou de um documento anexado.*uma por atualização/);
  assert.equal(estadoDoPedido({ ...PEDIDO, status: "em_andamento" }, { agora: AGORA }).situacao, "andamento");
  assert.equal(estadoDoPedido(PEDIDO, { agora: AGORA, local: true }).situacao, "local");
  const naFila = estadoDoPedido({ ...PEDIDO, nivel: "aprofundada" }, { agora: AGORA }).texto;
  assert.equal(naFila, "Entra na próxima atualização automática: amanhã, por volta das 6h20 (horário de Brasília). É feita uma análise aprofundada por atualização: se houver outra na frente, a sua fica para a seguinte.");
  // Onde o texto em volta não diz quando é a atualização, a frase da fila diz, e segue a agenda gravada.
  const emCurso = (agenda) => estadoDoPedido({ ...PEDIDO, status: "em_andamento", nivel: "aprofundada" }, { agora: AGORA, agenda }).texto;
  assert.match(emCurso(""), /a sua fica para a seguinte\. As atualizações automáticas acontecem todo dia, por volta das 6h20 \(horário de Brasília\)\. O resultado aparece aqui\.$/);
  assert.match(emCurso("terças e sextas de manhã"), /As atualizações automáticas acontecem terças e sextas de manhã\./);
  assert.doesNotMatch(emCurso("terças e sextas de manhã"), /todo dia|6h20/);
  const comAgenda = estadoDoPedido({ ...PEDIDO, nivel: "aprofundada" }, { agora: AGORA, agenda: "terças e sextas de manhã" }).texto;
  assert.equal((comAgenda.match(/terças e sextas de manhã/g) ?? []).length, 1, "a agenda aparece uma vez só");
  assert.doesNotMatch(comAgenda, /todo dia|6h20/);
  for (const status of ["concluida", "erro"]) assert.equal(estadoDoPedido({ ...PEDIDO, status }, { agora: AGORA }), null);
  assert.equal(estadoDoPedido(null, { agora: AGORA }), null);
  assert.match(ALCANCE_DD, /Não substitui a leitura da matrícula e do edital/);
});

test("prazo do pedido: um texto só para cada nível, com a atualização começando na hora ou não", () => {
  const prazo = (nivel, disponivel, extra) => textoDoPrazo({ nivel, disponivel, agora: AGORA, ...extra });
  assert.equal(prazo("automatica", true), "Ao confirmar, a análise começa na hora. O resultado costuma levar alguns minutos.");
  const naHora = prazo("aprofundada", true);
  assert.match(naHora, /^Ao confirmar, a atualização começa na hora\. A análise automática costuma levar alguns minutos, e a aprofundada demora mais\./);
  assert.match(naHora, /uma análise aprofundada por atualização.*As atualizações automáticas acontecem todo dia, por volta das 6h20/);
  const outraAgenda = prazo("aprofundada", false, { agenda: "terças e sextas de manhã" });
  assert.equal((outraAgenda.match(/terças e sextas de manhã/g) ?? []).length, 1);
  assert.doesNotMatch(outraAgenda, /todo dia|6h20/);
  for (const nivel of ["automatica", "aprofundada"]) {
    assert.match(prazo(nivel, false), /^Ao confirmar, o pedido entra na próxima atualização automática: amanhã, por volta das 6h20/);
    assert.doesNotMatch(prazo(nivel, false), /na hora|alguns minutos/);
    assert.match(prazo(nivel, false, { local: true }), /^Fora do Claude/);
  }
  assert.doesNotMatch(prazo("automatica", false), /aprofundada/);
  assert.match(prazo("automatica", false, { agenda: "segundas e quintas" }), /segundas e quintas/);
  // A ajuda do nível não promete prazo próprio: quem fala de prazo é o pé da folha.
  assert.doesNotMatch(NIVEIS_DD.find((n) => n.id === "aprofundada").ajuda, /\d+h|por dia|na hora/);
  // Depois de confirmar, a aprofundada também não promete resultado em minutos.
  const chamada = estadoDoPedido({ ...PEDIDO, nivel: "aprofundada", disparado_em: "2026-12-30T08:29:30-03:00" }, { agora: AGORA });
  assert.match(chamada.texto, /A aprofundada demora mais\. É feita uma análise aprofundada por atualização/);
});

test("aprofundada sem número do processo nem anexo: a folha diz o que falta, conforme o que dá para preencher", () => {
  const base = { nivel: "aprofundada", temProcesso: false, temAnexo: false, perguntaProcesso: true, aceitaAnexo: true };
  assert.equal(faltaParaAprofundada(base), "A análise aprofundada precisa do número do processo ou de um documento anexado. Informe um dos dois.");
  assert.match(faltaParaAprofundada({ ...base, perguntaProcesso: false }), /Anexe um documento\.$/);
  assert.match(faltaParaAprofundada({ ...base, aceitaAnexo: false }), /Informe o número do processo\.$/);
  assert.match(faltaParaAprofundada({ ...base, perguntaProcesso: false, aceitaAnexo: false }), /escolha a automática\.$/);
  for (const ok of [{ temProcesso: true }, { temAnexo: true }, { nivel: "automatica" }]) assert.equal(faltaParaAprofundada({ ...base, ...ok }), "");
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
