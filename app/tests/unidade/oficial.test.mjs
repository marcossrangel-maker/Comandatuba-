// Conferência na página oficial do lote: bloco `oficial` do registro, frases da página do imóvel e nomes das datas.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { normalizarOficial } from "../../js/dominio/imovel.js";
import { linhaDoTempo, rotulosDoSite } from "../../js/telas/detalhe/calculos.js";
import { conferenciaAntiga, conferenciaOficial, quandoFoi } from "../../js/telas/detalhe/oficial-calculo.js";

const AGORA = Date.parse("2026-12-29T09:00:00-03:00");
const EM = "2026-12-29T06:21:00-03:00";
const SITE = "Leilões Exemplo";

const IMOVEL = {
  id: "x-1",
  url: "https://www.example.com/lotes/x-1",
  tipo: "sitio",
  municipio: "Cidade Exemplo",
  modalidade: "judicial",
  leiloeiro: "Leiloeiro de Exemplo",
  status: "aberto",
  avaliacao: 1500000,
  pracas: [
    { n: 1, data: "2026-12-20T14:00:00-03:00", lance_min: 1500000 },
    { n: 2, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 },
  ],
};
const LIDO = { em: EM, site: SITE, lido: true };
const com = (oficial, resto = {}) => ({ ...IMOVEL, ...resto, oficial });
const textosDe = (c) => [c.titulo, c.frase, ...c.correcoes, ...c.linhas, ...c.avisos, ...c.notas, c.antiga, c.apoio, c.link];

test("bloco oficial: ausente ou malformado vira null e não derruba nada", () => {
  for (const ruim of [
    undefined,
    null,
    "lido",
    42,
    [],
    [LIDO],
    {},
    { em: EM, site: SITE },
    { em: EM, site: SITE, lido: "sim" },
    { em: EM, site: SITE, lido: 1 },
    { site: SITE, lido: true },
    { em: "ontem", site: SITE, lido: true },
    { em: 1798535460000, site: SITE, lido: true },
    { em: "2026-02-30T06:21:00-03:00", site: SITE, lido: true },
    { ...LIDO, metodo: "adivinhacao" },
    { ...LIDO, metodo: true },
    { ...LIDO, corrigido: "lance_min" },
    { ...LIDO, corrigido: { campo: "lance_min", de: 1, para: 2 } },
    { ...LIDO, corrigido: [null] },
    { ...LIDO, corrigido: [{ campo: "area", de: 1, para: 2 }] },
    { ...LIDO, corrigido: [{ campo: "lance_min", de: 500000, para: null }] },
    { ...LIDO, corrigido: [{ campo: "lance_min", de: "500 mil", para: 400000 }] },
    { ...LIDO, corrigido: [{ campo: "avaliacao", de: 500000, para: -1 }] },
    { ...LIDO, corrigido: [{ campo: "data", de: null, para: null }] },
    { ...LIDO, corrigido: [{ campo: "data", de: "amanhã", para: "2027-01-10T14:00:00-03:00" }] },
    { ...LIDO, corrigido: [{ campo: "status", de: "aberto", para: "vendido" }] },
    { ...LIDO, corrigido: [{ campo: "lance_min", de: 500000, para: 400000 }, { campo: "status" }] },
    { ...LIDO, avisos: "aviso solto" },
    { ...LIDO, avisos: ["Texto.", 7] },
  ]) {
    assert.equal(normalizarOficial(ruim), null, JSON.stringify(ruim));
    assert.equal(conferenciaOficial(com(ruim), AGORA), null, JSON.stringify(ruim));
    assert.equal(rotulosDoSite(com(ruim)), null);
    assert.deepEqual(linhaDoTempo(com(ruim), AGORA).map((p) => p.rotulo), ["1ª praça", "2ª praça"]);
  }
  assert.equal(conferenciaOficial(IMOVEL, AGORA), null, "registro sem o bloco não mostra nada");
  assert.equal(conferenciaOficial(null, AGORA), null);
  assert.equal(conferenciaOficial(undefined, AGORA), null);
});

test("bloco oficial: o que só acrescenta some sozinho quando vem errado", () => {
  const bloco = normalizarOficial({
    em: ` ${EM} `,
    site: `  ${SITE} `,
    lido: true,
    situacao: "em_leilao",
    situacao_texto: 12,
    modalidade: "   ",
    compre_ja: -5,
    rotulos: ["1º Ciclo", 2],
    avisos: ["  ", ""],
    corrigido: [],
    // Chaves que a tela não usa (como a `fonte_ate`, que o coletor guarda para si) não atrapalham nem ficam.
    fonte_ate: "2027-01-03T14:00:00-03:00",
    campo_novo: "ignorado",
  });
  assert.deepEqual(bloco, { em: EM, site: SITE, lido: true });
  assert.deepEqual(normalizarOficial({ em: EM, lido: true, compre_ja: "508713.8", rotulos: [] }), { em: EM, site: "", lido: true });
  assert.deepEqual(normalizarOficial({ em: EM, lido: true, rotulos: "1º Ciclo" }), { em: EM, site: "", lido: true });
});

test("bloco oficial: guarda só o que vale em cada estado e normalizar de novo não muda nada", () => {
  const completo = {
    em: EM,
    site: SITE,
    lido: true,
    situacao: "aberto",
    situacao_texto: " Aberto para lances ",
    modalidade: "Venda Direta",
    compre_ja: 508713.8,
    corrigido: [
      { campo: "data", de: null, para: "2027-01-10T14:00:00-03:00" },
      { campo: "lance_min", de: 508713.8, para: 442349.33 },
      { campo: "avaliacao", de: 1400000, para: 1500000 },
      { campo: "status", de: "aberto", para: "arrematado" },
    ],
    rotulos: [" 1º Encerramento ", ""],
    avisos: [" A página não informa a comissão. "],
  };
  const lido = normalizarOficial(completo);
  assert.deepEqual(lido, {
    ...completo,
    situacao_texto: "Aberto para lances",
    rotulos: ["1º Encerramento", ""],
    avisos: ["A página não informa a comissão."],
  });
  assert.deepEqual(normalizarOficial(lido), lido);
  assert.deepEqual(normalizarOficial({ ...completo, lido: false, motivo: "bloqueio" }), { em: EM, site: SITE, lido: false, motivo: "bloqueio" });
  assert.deepEqual(normalizarOficial({ em: EM, site: SITE, lido: false, motivo: "sem_luz" }), { em: EM, site: SITE, lido: false, motivo: "" });
  assert.deepEqual(normalizarOficial({ em: EM, site: SITE, lido: false }), { em: EM, site: SITE, lido: false, motivo: "" });
  // Site sem leitor: fica só o que a conferência simples afirma.
  assert.deepEqual(normalizarOficial({ ...completo, metodo: "presenca", confere: true }), { em: EM, site: SITE, lido: true, metodo: "presenca", confere: true });
  assert.deepEqual(normalizarOficial({ ...completo, metodo: "presenca", confere: "sim" }), { em: EM, site: SITE, lido: true, metodo: "presenca" });
  for (const bloco of [{ em: EM, site: SITE, lido: false, motivo: "rede" }, { em: EM, site: SITE, lido: true, metodo: "presenca" }]) {
    assert.deepEqual(normalizarOficial(normalizarOficial(bloco)), normalizarOficial(bloco));
  }
});

test("quando a página foi lida: hoje, ontem ou a data", () => {
  assert.equal(quandoFoi(EM, AGORA), "hoje, às 6h21");
  assert.equal(quandoFoi("2026-12-29T07:00:00-03:00", AGORA), "hoje, às 7h");
  assert.equal(quandoFoi("2026-12-29T00:05:00-03:00", AGORA), "hoje, às 0h05");
  assert.equal(quandoFoi("2026-12-28T23:59:00-03:00", AGORA), "ontem, às 23h59");
  assert.equal(quandoFoi("2026-12-28T06:21:00-03:00", AGORA), "ontem, às 6h21");
  assert.equal(quandoFoi("2026-12-27T23:59:00-03:00", AGORA), "em 27/12");
  assert.equal(quandoFoi("2026-12-01T06:21:00-03:00", AGORA), "em 01/12");
  assert.equal(quandoFoi("2025-12-28T06:21:00-03:00", AGORA), "em 28/12/2025", "outro ano leva o ano");
  assert.equal(quandoFoi("2026-12-30T06:21:00-03:00", AGORA), "em 30/12", "relógio do aparelho atrasado: a data, sem dizer hoje");
  assert.equal(quandoFoi("2026-12-29", AGORA), "hoje", "sem hora, só o dia");
  assert.equal(quandoFoi("2026-12-28", AGORA), "ontem");
  // O dia é o de Brasília: 02h21 em UTC do dia 29 ainda é 23h21 do dia 28.
  assert.equal(quandoFoi("2026-12-29T02:21:00Z", AGORA), "ontem, às 23h21");
  assert.equal(quandoFoi("2026-12-29T09:21:00Z", AGORA), "hoje, às 6h21");
  // Virada do ano: 1º de janeiro, olhando para a véspera.
  const anoNovo = Date.parse("2027-01-01T08:00:00-03:00");
  assert.equal(quandoFoi("2026-12-31T22:10:00-03:00", anoNovo), "ontem, às 22h10");
  assert.equal(quandoFoi("2026-12-30T22:10:00-03:00", anoNovo), "em 30/12/2026");
  for (const ilegivel of [null, undefined, "", "ontem", 5]) assert.equal(quandoFoi(ilegivel, AGORA), "");
});

test("conferência antiga: só depois de 48 horas", () => {
  assert.equal(conferenciaAntiga(EM, AGORA), false);
  assert.equal(conferenciaAntiga("2026-12-27T09:00:00-03:00", AGORA), false, "48 horas exatas ainda não");
  assert.equal(conferenciaAntiga("2026-12-27T08:59:00-03:00", AGORA), true);
  assert.equal(conferenciaAntiga("2026-12-30T06:21:00-03:00", AGORA), false, "data no futuro não é antiga");
  assert.equal(conferenciaAntiga("sem data", AGORA), false);

  const recente = conferenciaOficial(com({ ...LIDO, em: "2026-12-28T06:21:00-03:00", situacao: "aberto" }), AGORA);
  assert.equal(recente.frase, "Conferido na página do leiloeiro (Leilões Exemplo) ontem, às 6h21: data, valor e situação conferem.");
  assert.deepEqual([recente.antiga, recente.tom], ["", "ok"]);

  const velha = conferenciaOficial(com({ ...LIDO, em: "2026-12-26T06:21:00-03:00", situacao: "aberto" }), AGORA);
  assert.equal(velha.frase, "Conferido na página do leiloeiro (Leilões Exemplo) em 26/12: data, valor e situação conferem.");
  assert.equal(velha.antiga, "Esta conferência tem mais de dois dias: a página pode ter mudado desde então.");
  assert.equal(velha.tom, "neutro", "conferência antiga perde o sinal de acerto");

  const presencaVelha = conferenciaOficial(com({ ...LIDO, em: "2026-12-26T06:21:00-03:00", metodo: "presenca", confere: true }), AGORA);
  assert.match(presencaVelha.antiga, /^Esta conferência tem mais de dois dias/);
  assert.equal(presencaVelha.apoio, "Página de Leilões Exemplo aberta em 26/12.");
  // Tentativa que falhou não é conferência: a data da tentativa basta.
  const falhaVelha = conferenciaOficial(com({ em: "2026-12-26T06:21:00-03:00", site: SITE, lido: false, motivo: "rede" }), AGORA);
  assert.deepEqual([falhaVelha.antiga, falhaVelha.apoio], ["", "Tentativa de leitura em Leilões Exemplo em 26/12."]);
});

test("conferido, sem correção: diz quando, onde e o que confere", () => {
  const c = conferenciaOficial(com({ ...LIDO, situacao: "aberto", situacao_texto: "Aberto para lances" }), AGORA);
  assert.deepEqual(c, {
    estado: "conferido",
    tom: "ok",
    titulo: "No site do leiloeiro",
    frase: "Conferido na página do leiloeiro (Leilões Exemplo) hoje, às 6h21: data, valor e situação conferem.",
    correcoes: [],
    linhas: ["Situação no site: Aberto para lances."],
    avisos: [],
    notas: [],
    antiga: "",
    apoio: "",
    link: "Abrir a página do leiloeiro",
  });
  // Sem o nome do site, a frase não deixa parênteses vazios.
  assert.equal(
    conferenciaOficial(com({ em: EM, lido: true, situacao: "aberto" }), AGORA).frase,
    "Conferido na página do leiloeiro hoje, às 6h21: data, valor e situação conferem.",
  );
  // O texto da situação que já termina com ponto não ganha outro.
  assert.deepEqual(conferenciaOficial(com({ ...LIDO, situacao: "em_breve", situacao_texto: "Em breve." }), AGORA).linhas, ["Situação no site: Em breve."]);
});

test("conferido: só afirma o que o anúncio tem e a página informou", () => {
  const frase = (oficial, resto) => conferenciaOficial(com(oficial, resto), AGORA).frase.replace(/^.*?: /, "");
  assert.equal(frase(LIDO), "data e valor conferem.", "página sem situação não confere situação");
  assert.equal(frase({ ...LIDO, situacao: "aberto" }, { pracas: [{ n: 1, data: null, lance_min: 750000 }] }), "valor e situação conferem.");
  assert.equal(frase({ ...LIDO, situacao: "aberto" }, { pracas: [{ n: 1, data: "2027-01-03T14:00:00-03:00", lance_min: null }] }), "data e situação conferem.");
  assert.equal(frase(LIDO, { pracas: [{ n: 1, data: "2027-01-03T14:00:00-03:00", lance_min: null }] }), "a data confere.");
  assert.equal(frase(LIDO, { pracas: [], lance_min: 640000 }), "o valor confere.");
  assert.equal(frase({ ...LIDO, situacao: "aberto" }, { pracas: [] }), "a situação confere.");
  const venda = { modalidade: "venda_direta", leiloeiro: null, pracas: [{ n: 0, data: "2027-01-10T18:00:00-03:00", lance_min: 640000 }] };
  assert.equal(frase({ ...LIDO, situacao: "aberto" }, venda), "prazo, valor e situação conferem.");
  assert.equal(frase(LIDO, { ...venda, pracas: [{ n: 0, data: "2027-01-10T18:00:00-03:00", lance_min: null }] }), "o prazo confere.");

  const semNada = conferenciaOficial(com(LIDO, { pracas: [] }), AGORA);
  assert.deepEqual([semNada.estado, semNada.tom, semNada.frase], ["lido", "neutro", "Página do leiloeiro (Leilões Exemplo) lida hoje, às 6h21."]);
});

test("com aviso do leitor a tela não afirma que tudo confere", () => {
  const aviso = "As datas ou os valores lidos na página parecem errados e não foram usados.";
  const c = conferenciaOficial(com({ ...LIDO, situacao: "aberto", situacao_texto: "Aberto para lances", avisos: [aviso, "Edital não encontrado na página."] }), AGORA);
  assert.deepEqual([c.estado, c.tom], ["lido", "atencao"]);
  assert.equal(c.frase, "Página do leiloeiro (Leilões Exemplo) lida hoje, às 6h21.");
  assert.doesNotMatch(c.frase, /confere/);
  assert.deepEqual(c.avisos, [aviso, "Edital não encontrado na página."]);
  assert.deepEqual(c.linhas, ["Situação no site: Aberto para lances."]);
});

test("notas da página informam sem tirar o 'confere' nem mudar o tom", () => {
  const nota = "Só abrem com cadastro no site: Matrícula do Imóvel.";
  const c = conferenciaOficial(com({ ...LIDO, situacao: "aberto", notas: [nota, "  ", 7, "A página manda dar o lance em outro sistema"] }), AGORA);
  assert.deepEqual([c.estado, c.tom], ["conferido", "ok"]);
  assert.match(c.frase, /data, valor e situação conferem\.$/);
  assert.deepEqual(c.avisos, []);
  assert.deepEqual(c.notas, [nota, "A página manda dar o lance em outro sistema."]);

  // nota repetida no aviso não aparece duas vezes; mais de três notas não entram; nota malformada some sozinha
  const repetida = normalizarOficial({ ...LIDO, avisos: [nota], notas: [nota, "a", "b", "c", "d"] });
  assert.deepEqual(repetida.notas, ["a", "b", "c"]);
  assert.equal(normalizarOficial({ ...LIDO, notas: "solta" }).notas, undefined);
  assert.equal(normalizarOficial({ ...LIDO, notas: [] }).notas, undefined);
  const semNotas = conferenciaOficial(com({ ...LIDO, situacao: "aberto" }), AGORA);
  assert.deepEqual(semNotas.notas, []);
  // página não lida ou conferência simples não têm notas
  assert.deepEqual(conferenciaOficial(com({ em: EM, site: SITE, lido: false, motivo: "rede", notas: [nota] }), AGORA).notas, []);
  assert.deepEqual(conferenciaOficial(com({ ...LIDO, metodo: "presenca", confere: true, notas: [nota] }), AGORA).notas, []);
});

test("corrigido: uma linha por dado, com o que a base dizia e o que a página mostra", () => {
  const c = conferenciaOficial(
    com({
      ...LIDO,
      situacao: "aberto",
      corrigido: [
        { campo: "lance_min", de: 508713.8, para: 442349.33 },
        { campo: "data", de: "2027-01-12T14:00:00-03:00", para: "2027-01-19T14:30:00-03:00" },
        { campo: "avaliacao", de: 1400000, para: 1500000 },
      ],
      avisos: ["A página não informa a comissão."],
    }),
    AGORA,
  );
  assert.deepEqual([c.estado, c.tom], ["corrigido", "atencao"]);
  assert.equal(
    c.frase,
    "Conferido na página do leiloeiro (Leilões Exemplo) hoje, às 6h21. O anúncio coletado trazia dado diferente: vale o do leiloeiro, que é o que esta tela mostra.",
  );
  assert.deepEqual(c.correcoes, [
    "Lance mínimo: o anúncio coletado informava R$ 508.713,80; a página do leiloeiro mostra R$ 442.349,33.",
    "Data: o anúncio coletado informava 12/01/2027, às 14h; a página do leiloeiro mostra 19/01/2027, às 14h30.",
    "Avaliação: o anúncio coletado informava R$ 1.400.000,00; a página do leiloeiro mostra R$ 1.500.000,00.",
  ]);
  assert.deepEqual(c.avisos, ["A página não informa a comissão."]);

  const linhas = (corrigido, resto) => conferenciaOficial(com({ ...LIDO, corrigido }, resto), AGORA).correcoes;
  assert.deepEqual(linhas([{ campo: "lance_min", de: null, para: 442349.33 }]), [
    "Lance mínimo: o anúncio coletado não informava; a página do leiloeiro mostra R$ 442.349,33.",
  ]);
  assert.deepEqual(linhas([{ campo: "data", de: null, para: "2027-01-19" }]), [
    "Data: o anúncio coletado não informava; a página do leiloeiro mostra 19/01/2027.",
  ]);
  assert.deepEqual(linhas([{ campo: "data", de: "2027-01-12T14:00:00-03:00", para: null }]), [
    "Data: o anúncio coletado informava 12/01/2027, às 14h; a página do leiloeiro não mostra data.",
  ]);
  // Venda direta: preço e prazo, e a página é de quem vende, não de leiloeiro.
  const venda = { modalidade: "venda_direta", leiloeiro: null };
  assert.deepEqual(linhas([{ campo: "lance_min", de: 700000, para: 640000 }, { campo: "data", de: "2027-01-12", para: null }], venda), [
    "Preço de venda: o anúncio coletado informava R$ 700.000,00; a página de origem mostra R$ 640.000,00.",
    "Prazo: o anúncio coletado informava 12/01/2027; a página de origem não mostra prazo.",
  ]);
});

test("corrigido: situação nova no site", () => {
  const linha = (para, resto, de = "aberto") =>
    conferenciaOficial(com({ ...LIDO, situacao: para, corrigido: [{ campo: "status", de, para }] }, resto), AGORA).correcoes[0];
  // Com a situação de antes conhecida, a linha diz as duas, como nas correções de data e de valor.
  assert.equal(linha("arrematado"), "Situação: aberto no anúncio coletado; arrematado na página do leiloeiro.");
  assert.equal(linha("encerrado"), "Situação: aberto no anúncio coletado; encerrado na página do leiloeiro.");
  assert.equal(linha("sem_lance"), "Situação: aberto no anúncio coletado; encerrado sem lance na página do leiloeiro.");
  assert.equal(linha("suspenso"), "Situação: aberto no anúncio coletado; suspenso na página do leiloeiro.");
  assert.equal(linha("cancelado"), "Situação: aberto no anúncio coletado; cancelado na página do leiloeiro.");
  assert.equal(linha("aberto", undefined, "suspenso"), "Situação: suspenso no anúncio coletado; aberto na página do leiloeiro.");
  assert.equal(
    linha("encerrado", { modalidade: "venda_direta", leiloeiro: "" }),
    "Situação: aberto no anúncio coletado; encerrado na página de origem.",
  );
  // Sem a situação de antes (registro antigo ou valor desconhecido), a linha diz só a de agora.
  assert.equal(linha("arrematado", undefined, null), "O site do leiloeiro dá o lote como arrematado.");
  assert.equal(linha("arrematado", undefined, "outra"), "O site do leiloeiro dá o lote como arrematado.");
  assert.equal(linha("aberto"), "O site do leiloeiro dá o lote como aberto.");
  assert.equal(linha("encerrado", { modalidade: "venda_direta", leiloeiro: "" }, null), "O site de origem dá o anúncio como encerrado.");
  // O rótulo do site só vira linha quando acrescenta algo à situação nova, que a correção já diz.
  const fechado = (situacao_texto, para = "arrematado") => {
    const c = conferenciaOficial(com({ ...LIDO, situacao: para, situacao_texto, corrigido: [{ campo: "status", de: "aberto", para }] }, { status: para }), AGORA);
    return [c.estado, c.linhas];
  };
  assert.deepEqual(fechado("Arrematado"), ["corrigido", []]);
  assert.deepEqual(fechado("ARREMATADO."), ["corrigido", []]);
  assert.deepEqual(fechado("Sem lance", "sem_lance"), ["corrigido", []]);
  assert.deepEqual(fechado("Encerrado sem lance", "sem_lance"), ["corrigido", []]);
  assert.deepEqual(fechado("Arrematado em 2ª praça"), ["corrigido", ["Situação no site: Arrematado em 2ª praça."]]);
  assert.deepEqual(fechado("Vendido"), ["corrigido", ["Situação no site: Vendido."]]);
  // Sem correção de situação, o rótulo aparece sempre, mesmo junto de outra correção.
  const aberto = conferenciaOficial(com({ ...LIDO, situacao: "aberto", situacao_texto: "Aberto", corrigido: [{ campo: "lance_min", de: 800000, para: 750000 }] }), AGORA);
  assert.deepEqual(aberto.linhas, ["Situação no site: Aberto."]);
  assert.deepEqual(conferenciaOficial(com({ ...LIDO, situacao: "arrematado", situacao_texto: "Arrematado" }, { status: "arrematado" }), AGORA).linhas, ["Situação no site: Arrematado."]);
});

test("compra imediata e nome da venda no site", () => {
  const c = conferenciaOficial(com({ ...LIDO, situacao: "aberto", situacao_texto: "Aberto para lances", modalidade: "Venda Direta", compre_ja: 508713.8 }), AGORA);
  assert.equal(c.estado, "conferido");
  assert.deepEqual(c.linhas, ["Situação no site: Aberto para lances.", "No site, a venda aparece como: Venda Direta.", "Compra imediata no site: R$ 508.713,80."]);
  // O nome que só repete a modalidade já mostrada não vira linha.
  const linhas = (modalidade, resto) => conferenciaOficial(com({ ...LIDO, modalidade }, resto), AGORA).linhas;
  assert.deepEqual(linhas("Judicial"), []);
  assert.deepEqual(linhas("LEILÃO JUDICIAL"), []);
  assert.deepEqual(linhas("Extrajudicial"), ["No site, a venda aparece como: Extrajudicial."]);
  assert.deepEqual(linhas("venda direta", { modalidade: "venda_direta" }), []);
  assert.deepEqual(linhas("Tomada de preço", { modalidade: "licitacao" }), ["No site, a venda aparece como: Tomada de preço."]);
});

test("site sem leitor próprio: conferência simples, com e sem data e valor achados", () => {
  const achou = conferenciaOficial(com({ em: EM, site: "example.com", lido: true, metodo: "presenca", confere: true }), AGORA);
  assert.deepEqual([achou.estado, achou.tom], ["presenca", "ok"]);
  assert.equal(achou.frase, "A data e o valor deste anúncio aparecem na página do leiloeiro (conferência simples, sem leitura campo a campo).");
  assert.equal(achou.apoio, "Página de example.com aberta hoje, às 6h21.");

  const abriu = conferenciaOficial(com({ em: EM, site: "example.com", lido: true, metodo: "presenca" }), AGORA);
  assert.deepEqual([abriu.estado, abriu.tom], ["aberta", "neutro"]);
  assert.equal(abriu.frase, "A página do leiloeiro foi aberta, mas este site ainda não tem leitura campo a campo: confira a data e o valor lá.");
  assert.equal(abriu.apoio, "Página de example.com aberta hoje, às 6h21.");
  // O que um leitor completo traria não aparece na conferência simples.
  const cheio = conferenciaOficial(com({ em: EM, site: "example.com", lido: true, metodo: "presenca", confere: true, compre_ja: 5, situacao_texto: "Aberto", corrigido: [{ campo: "status", de: "aberto", para: "encerrado" }] }), AGORA);
  assert.deepEqual([cheio.linhas, cheio.correcoes], [[], []]);
  assert.equal(conferenciaOficial(com({ em: EM, lido: true, metodo: "presenca" }), AGORA).apoio, "Página aberta hoje, às 6h21.");
});

test("página não lida: cada motivo com a sua frase", () => {
  const de = (motivo, resto) => conferenciaOficial(com({ em: EM, site: "example.com", lido: false, motivo }, resto), AGORA);
  for (const motivo of ["bloqueio", "robots"]) {
    const c = de(motivo);
    assert.deepEqual([c.estado, c.tom], ["vedado", "neutro"]);
    assert.equal(c.frase, "O site do leiloeiro não permite leitura automática. Confira a data e o valor direto na página.");
    assert.equal(c.apoio, "Tentativa de leitura em example.com hoje, às 6h21.");
  }
  const sumiu = de("nao_encontrada");
  assert.deepEqual([sumiu.estado, sumiu.tom], ["nao_encontrada", "atencao"]);
  assert.equal(sumiu.frase, "A página do lote não foi encontrada no site do leiloeiro: o anúncio pode ter sido retirado. Confira antes de se programar.");
  for (const motivo of ["rede", "tempo", "layout", "motivo_novo", undefined]) {
    const c = de(motivo);
    assert.deepEqual([c.estado, c.tom], ["sem_leitura", "neutro"], String(motivo));
    assert.equal(c.frase, "Não foi possível conferir na página do leiloeiro nesta atualização.");
  }
  assert.equal(conferenciaOficial(com({ em: EM, lido: false, motivo: "rede" }), AGORA).apoio, "Tentativa de leitura hoje, às 6h21.");
  // Em todos os estados há o rótulo do link, e nada além da frase e da data da tentativa.
  assert.deepEqual([sumiu.link, sumiu.correcoes, sumiu.linhas, sumiu.avisos, sumiu.antiga], ["Abrir a página do leiloeiro", [], [], [], ""]);
});

test("anúncio sem leiloeiro: a página é a de origem", () => {
  const venda = { modalidade: "venda_direta", leiloeiro: null, pracas: [], lance_min: 640000 };
  const lido = conferenciaOficial(com({ ...LIDO, situacao: "aberto" }, venda), AGORA);
  assert.deepEqual([lido.titulo, lido.link], ["No site de origem", "Abrir a página de origem"]);
  assert.equal(lido.frase, "Conferido na página de origem (Leilões Exemplo) hoje, às 6h21: valor e situação conferem.");
  const corrigido = conferenciaOficial(com({ ...LIDO, corrigido: [{ campo: "lance_min", de: 700000, para: 640000 }] }, venda), AGORA);
  assert.match(corrigido.frase, /vale o do site de origem, que é o que esta tela mostra\.$/);
  const de = (oficial, resto = venda) => conferenciaOficial(com({ em: EM, site: "example.com", ...oficial }, resto), AGORA).frase;
  assert.equal(de({ lido: false, motivo: "bloqueio" }), "O site de origem não permite leitura automática. Confira a data e o valor direto na página.");
  assert.equal(de({ lido: false, motivo: "nao_encontrada" }), "A página do anúncio não foi encontrada no site de origem: ele pode ter sido retirado. Confira antes de se programar.");
  assert.equal(de({ lido: false, motivo: "tempo" }), "Não foi possível conferir na página de origem nesta atualização.");
  assert.equal(de({ lido: true, metodo: "presenca", confere: true }), "A data e o valor deste anúncio aparecem na página de origem (conferência simples, sem leitura campo a campo).");
  assert.equal(de({ lido: true, metodo: "presenca" }), "A página de origem foi aberta, mas este site ainda não tem leitura campo a campo: confira a data e o valor lá.");
  // Licitação sem leiloeiro é página de origem; com leiloeiro, ou em leilão, é do leiloeiro.
  const licitacao = { modalidade: "licitacao", leiloeiro: null };
  assert.equal(conferenciaOficial(com(LIDO, licitacao), AGORA).titulo, "No site de origem");
  assert.equal(conferenciaOficial(com(LIDO, { ...licitacao, leiloeiro: "Leiloeiro de Exemplo" }), AGORA).titulo, "No site do leiloeiro");
  assert.equal(conferenciaOficial(com(LIDO, { modalidade: "extrajudicial", leiloeiro: null }), AGORA).titulo, "No site do leiloeiro");
});

test("nenhum texto da conferência usa travessão", () => {
  const blocos = [
    { ...LIDO, situacao: "aberto", situacao_texto: "Aberto para lances", modalidade: "Venda Direta", compre_ja: 508713.8 },
    { ...LIDO, em: "2026-12-20T06:21:00-03:00", corrigido: [{ campo: "lance_min", de: 1, para: 2 }, { campo: "data", de: null, para: "2027-01-19" }, { campo: "status", de: "aberto", para: "sem_lance" }] },
    { ...LIDO, avisos: ["Aviso."] },
    { ...LIDO, metodo: "presenca", confere: true },
    { ...LIDO, metodo: "presenca" },
    ...["bloqueio", "robots", "nao_encontrada", "rede", "layout", "tempo"].map((motivo) => ({ em: EM, site: SITE, lido: false, motivo })),
  ];
  for (const bloco of blocos) {
    for (const resto of [{}, { modalidade: "venda_direta", leiloeiro: null }]) {
      for (const texto of textosDe(conferenciaOficial(com(bloco, resto), AGORA))) assert.doesNotMatch(texto, /[\u2013\u2014]|undefined|null|NaN/, texto);
    }
  }
});

test("nomes das datas: os do site, quando há um para cada praça", () => {
  const rotulos = ["1º Ciclo", "2º Ciclo"];
  assert.deepEqual(rotulosDoSite(com({ ...LIDO, rotulos })), rotulos);
  const itens = linhaDoTempo(com({ ...LIDO, rotulos }), AGORA);
  assert.deepEqual(itens.map((p) => [p.rotulo, p.doSite, p.estado]), [["1º Ciclo", true, "passada"], ["2º Ciclo", true, "proxima"]]);
  // Sem a conferência, tudo como antes.
  assert.deepEqual(linhaDoTempo(IMOVEL, AGORA).map((p) => [p.rotulo, p.doSite]), [["1ª praça", false], ["2ª praça", false]]);
  // Nome vazio em uma posição: essa data segue com o nome comum.
  assert.deepEqual(linhaDoTempo(com({ ...LIDO, rotulos: ["", "Prazo para propostas"] }), AGORA).map((p) => [p.rotulo, p.doSite]), [["1ª praça", false], ["Prazo para propostas", true]]);
  // Data única de número desconhecido: vale o nome do site no lugar de "Data do leilão".
  const unica = { pracas: [{ n: 1, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 }] };
  assert.equal(linhaDoTempo(com(LIDO, unica), AGORA)[0].rotulo, "Data do leilão");
  assert.equal(linhaDoTempo(com({ ...LIDO, rotulos: ["1º Encerramento"] }, unica), AGORA)[0].rotulo, "1º Encerramento");
});

test("nomes das datas: tamanho diferente do das praças não vale", () => {
  for (const rotulos of [["1º Encerramento"], ["1º Encerramento", "1º Ciclo", "2º Ciclo"], [], ["1º Ciclo", 2]]) {
    const imovel = com({ ...LIDO, rotulos });
    assert.equal(rotulosDoSite(imovel), null, JSON.stringify(rotulos));
    assert.deepEqual(linhaDoTempo(imovel, AGORA).map((p) => [p.rotulo, p.doSite]), [["1ª praça", false], ["2ª praça", false]]);
  }
  assert.equal(rotulosDoSite(com({ ...LIDO, rotulos: ["1º Ciclo"] }, { pracas: undefined })), null);
  assert.equal(rotulosDoSite(com({ ...LIDO, rotulos: ["1º Ciclo"] }, { pracas: [] })), null);
  assert.equal(rotulosDoSite(null), null);
  // Só a página lida campo a campo dá nome às datas.
  assert.equal(rotulosDoSite(com({ ...LIDO, metodo: "presenca", rotulos: ["1º Ciclo", "2º Ciclo"] })), null);
  assert.equal(rotulosDoSite(com({ em: EM, site: SITE, lido: false, motivo: "rede", rotulos: ["1º Ciclo", "2º Ciclo"] })), null);
});

test("nomes das datas: seguem a ordem de imovel.pracas, não a da tela", () => {
  // O registro traz as praças fora de ordem; a tela ordena por data e cada nome acompanha a sua praça.
  const pracas = [
    { n: 2, data: "2027-01-17T14:00:00-03:00", lance_min: 600000 },
    { n: 1, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 },
    { n: 3, data: null, lance_min: null },
  ];
  const itens = linhaDoTempo(com({ ...LIDO, rotulos: ["2º Ciclo", "1º Ciclo", "Repasse"] }, { pracas }), AGORA);
  assert.deepEqual(itens.map((p) => [p.rotulo, p.praca.n, p.estado]), [["1º Ciclo", 1, "proxima"], ["2º Ciclo", 2, "futura"], ["Repasse", 3, "sem_data"]]);
});
