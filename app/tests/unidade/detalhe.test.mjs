import { test } from "node:test";
import assert from "node:assert/strict";
import {
  areaDoAnuncioAcrescenta,
  arquivoDoLeilao,
  buscaNoMapa,
  construcaoDe,
  datasNaBarra,
  documentosAusentes,
  documentosDe,
  equivalentesDeArea,
  eventoDoPrazo,
  faltam,
  faltamNoAnuncio,
  historicoDe,
  justicaDe,
  lanceDaPracaUnica,
  lanceDianteDaAvaliacao,
  linhaDoTempo,
  nomeDoCartorio,
  ondeProcurarOQueFalta,
  paginaEDoLeiloeiro,
  outraDataDe,
  outroLanceDe,
  pctDaAvaliacao,
  procedenciaDoSinal,
  rotuloDaMatricula,
  trechoDaConstrucao,
  ruralAConfirmar,
  seloDoLeilao,
  textoDaMudanca,
  textoDoLeilao,
} from "../../js/telas/detalhe/calculos.js";
import { repartirRegras } from "../../js/telas/detalhe/regras-do-ramo.js";
import { separarDocumentos, separarIguais, siteDe } from "../../js/telas/detalhe/fontes-calculo.js";
import { prazoDe, situacao } from "../../js/dominio/imovel.js";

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

test("lance diante da avaliação: deságio só quando está abaixo", () => {
  const de = (lance, extra) => lanceDianteDaAvaliacao({ avaliacao: 1000000, ...extra }, lance);
  assert.deepEqual(de(600000), { rotulo: "Deságio", termo: "desagio", valor: "40% abaixo da avaliação" });
  assert.deepEqual(de(1010000), { rotulo: "Lance e avaliação", termo: "", valor: "1% acima da avaliação" });
  assert.deepEqual(de(1000000), { rotulo: "Lance e avaliação", termo: "", valor: "Igual à avaliação" });
  assert.equal(de(1000001).valor, "Menos de 1% acima da avaliação");
  assert.equal(de(999999).valor, "Menos de 1% abaixo da avaliação");
  assert.equal(de(1000000, { modalidade: "venda_direta" }).rotulo, "Preço e avaliação");
  assert.equal(de(null), null);
  assert.equal(lanceDianteDaAvaliacao({ avaliacao: null }, 10), null);
});

test("lance menor em outro anúncio: valor, site e link, só com o leilão aberto", () => {
  const com = { ...IMOVEL, lance_divergente: { lance_min: 600000, fonte: "Site Fictício", url: "https://www.example.org/9", data: null } };
  assert.deepEqual(outroLanceDe(com, AGORA), { valor: "R$ 600.000", site: "Site Fictício", url: "https://www.example.org/9" });
  assert.equal(outroLanceDe({ ...com, status: "arrematado" }, AGORA), null);
  assert.equal(outroLanceDe({ ...com, lance_divergente: { ...com.lance_divergente, lance_min: 900000 } }, AGORA), null);
  assert.equal(outroLanceDe(IMOVEL, AGORA), null);
});

test("matrícula no formato nacional ganha o nome por extenso", () => {
  assert.equal(rotuloDaMatricula("000000.2.0000000-00"), "Código nacional de matrícula (CNM)");
  assert.equal(rotuloDaMatricula("12.345"), "Matrícula");
  assert.equal(rotuloDaMatricula(null), "Matrícula");
});

test("mapa externo busca pelo município e avisa que não é o ponto exato", () => {
  const m = buscaNoMapa({ municipio: "São Roque", bairro: "Mata & Cia" });
  assert.equal(m.url, "https://www.google.com/maps/search/?api=1&query=Mata%20%26%20Cia%2C%20S%C3%A3o%20Roque%2C%20SP");
  assert.match(m.apoio, /Não é a localização exata/);
  assert.equal(buscaNoMapa({}), null);
  // bairro e cidade que o endereço já traz não se repetem; rua com o nome da cidade não conta como cidade
  const busca = (endereco, bairro) => buscaNoMapa({ municipio: "São Roque", endereco, bairro }).apoio.split('"')[1];
  assert.equal(busca("Estrada da Serra, 10, Mata Alta, São Roque/SP", "Mata Alta"), "Estrada da Serra, 10, Mata Alta, São Roque/SP");
  assert.equal(busca("Estrada de São Roque, 10", "Mata Alta"), "Estrada de São Roque, 10, Mata Alta, São Roque, SP");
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
  assert.deepEqual(documentosAusentes(imovel), [{ nome: "laudo de avaliação", termo: "laudo_avaliacao" }]);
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

test("construção: a área vale mais; sem ela, só o que o anúncio diz", () => {
  assert.equal(construcaoDe({ area_construida_m2: 180, tem_construcao: true }).valor, "180 m²");
  const tem = construcaoDe({ tem_construcao: true });
  assert.equal(tem.valor + tem.apoio, "Tem casa ou construção, segundo o anúncio (área não informada)");
  const nao = construcaoDe({ tem_construcao: false });
  assert.equal(nao.valor + nao.apoio, "Sem construção, segundo o anúncio");
  assert.equal(construcaoDe({}).valor, "");
});

test("rural a confirmar só com confiança baixa e conhecida", () => {
  assert.equal(ruralAConfirmar({ confianca_rural: 0.4 }), true);
  assert.equal(ruralAConfirmar({ confianca_rural: 0.6 }), false);
  assert.equal(ruralAConfirmar({}), false);
});

test("o que falta no anúncio depende da modalidade", () => {
  const nomes = (imovel) => faltamNoAnuncio(imovel).map((i) => i.nome);
  assert.deepEqual(nomes({ modalidade: "judicial" }), ["avaliação", "matrícula", "número do processo", "leiloeiro", "edital"]);
  assert.deepEqual(nomes({ modalidade: "venda_direta", avaliacao: 0 }), ["avaliação", "matrícula", "edital"]);
  const completo = { modalidade: "extrajudicial", avaliacao: 1, matricula: "1", leiloeiro: "L", docs: [{ tipo: "edital", url: "https://a/e.pdf" }] };
  assert.deepEqual(nomes(completo), []);
  assert.deepEqual(nomes({ ...completo, matricula: "", docs: [...completo.docs, { tipo: "matricula", url: "https://a/m.pdf" }] }), []);
});

test("onde procurar o que falta: o mesmo nome que o botão do site usa", () => {
  assert.equal(ondeProcurarOQueFalta({ modalidade: "judicial", leiloeiro: "Leilões Exemplo" }), "no site do leiloeiro");
  // Leilão judicial ou extrajudicial sem o nome do leiloeiro: a página continua sendo a de um leiloeiro.
  assert.equal(ondeProcurarOQueFalta({ modalidade: "judicial", leiloeiro: " " }), "no site do leiloeiro");
  assert.equal(ondeProcurarOQueFalta({ modalidade: "extrajudicial" }), "no site do leiloeiro");
  assert.equal(ondeProcurarOQueFalta({ modalidade: "licitacao", leiloeiro: "Leilões Exemplo" }), "no site do leiloeiro");
  assert.equal(ondeProcurarOQueFalta({ modalidade: "licitacao", leiloeiro: null }), "no site de origem");
  for (const imovel of [{ modalidade: "judicial" }, { modalidade: "extrajudicial", leiloeiro: "" }, { modalidade: "licitacao", leiloeiro: "L" }]) {
    assert.equal(paginaEDoLeiloeiro(imovel), true);
  }
  for (const imovel of [{ modalidade: "licitacao" }, { modalidade: "venda_direta", leiloeiro: " " }, {}, null]) {
    assert.equal(paginaEDoLeiloeiro(imovel), false);
  }
  assert.equal(ondeProcurarOQueFalta({ modalidade: "venda_direta", leiloeiro: "L" }), "no site de quem vende");
});

test("Justiça e tribunal, só no leilão judicial", () => {
  assert.equal(justicaDe({ modalidade: "judicial", ramo: "trabalho", tribunal: "TRT15" }), "Justiça do Trabalho, TRT-15");
  assert.equal(justicaDe({ modalidade: "judicial", ramo: "trabalho" }), "Justiça do Trabalho");
  assert.equal(justicaDe({ modalidade: "judicial" }), "");
});

test("outra data: aviso com data, hora e site, só com o imóvel aberto e a data ainda por vir", () => {
  const data_divergente = { data: "2026-12-31T10:00:00-03:00", fonte: "Outro site", url: "https://www.example.com/o", lance_min: null };
  const imovel = { ...IMOVEL, data_divergente };
  assert.deepEqual(outraDataDe(imovel, AGORA), {
    iso: "2026-12-31T10:00:00-03:00",
    quando: "31/12/2026, às 10h",
    aqui: "03/01/2027, às 14h",
    site: "Outro site",
    url: "https://www.example.com/o",
  });
  assert.equal(outraDataDe({ ...imovel, status: "suspenso" }, AGORA), null);
  assert.equal(outraDataDe(IMOVEL, AGORA), null);
  assert.match(textoDoLeilao(imovel, null, null, outraDataDe(imovel, AGORA)), /outro anúncio deste imóvel indica 31\/12\/2026, às 10h \(Outro site\)/);

  // Agenda e texto copiado usam a mesma data que a tela conta, e dizem de onde ela vem.
  const s = situacao(imovel, AGORA);
  const { praca, lance } = eventoDoPrazo(s, prazoDe(imovel, s, AGORA));
  assert.deepEqual([praca.data, lance], ["2026-12-31T10:00:00-03:00", 750000]);
  const copiado = textoDoLeilao(imovel, praca, lance, outraDataDe(imovel, AGORA));
  assert.match(copiado, /31 de dezembro de 2026, às 10h/);
  assert.match(copiado, /Atenção, datas divergentes: esta data vem de outro anúncio deste imóvel \(Outro site\); este anúncio marca 03\/01\/2027, às 14h\. Confira no edital\./);
  const semOutra = situacao(IMOVEL, AGORA);
  assert.deepEqual(eventoDoPrazo(semOutra, prazoDe(IMOVEL, semOutra, AGORA)), { praca: semOutra.praca, lance: semOutra.lance });
});

test("data única de número 1: a tela não afirma que é a 1ª praça", () => {
  const unica = { ...IMOVEL, pracas: [{ n: 1, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 }] };
  const s = situacao(unica, AGORA);
  assert.equal(linhaDoTempo(unica, AGORA)[0].rotulo, "Data do leilão");
  assert.doesNotMatch(seloDoLeilao(unica, s), /praça/);
  assert.doesNotMatch(textoDoLeilao(unica, unica.pracas[0], 750000), /praça/);
  assert.equal(lanceDaPracaUnica(unica, s), "50% da avaliação");
  // Lance igual à avaliação, leilão extrajudicial, número 2 ou duas datas: nada a observar.
  for (const outro of [
    { ...unica, avaliacao: 750000 },
    { ...unica, modalidade: "extrajudicial" },
    { ...unica, pracas: [{ ...unica.pracas[0], n: 2 }] },
    IMOVEL,
  ]) assert.equal(lanceDaPracaUnica(outro, situacao(outro, AGORA)), "");
  assert.equal(linhaDoTempo({ ...unica, pracas: [{ ...unica.pracas[0], n: 2 }] }, AGORA)[0].rotulo, "2ª praça");
  assert.deepEqual(linhaDoTempo(IMOVEL, AGORA).map((p) => p.rotulo), ["1ª praça", "2ª praça"]);
});

test("documentos: os do anúncio primeiro, os de outros anúncios à parte", () => {
  assert.equal(siteDe("https://arquivos.leilao-a.com.br/x.pdf"), "leilao-a.com.br");
  assert.equal(siteDe("https://www.leilao-b.net/x.pdf"), "leilao-b.net");
  const doc = (url) => ({ url });
  const docs = ["https://cdn.leilao-a.com.br/1.pdf", "https://www.casa-do-leiloeiro.com.br/2.pdf", "https://docs.leilao-b.net/3.pdf"].map(doc);
  const imovel = { url: "https://www.leilao-a.com.br/lote", leiloeiro: "Fulano - casa-do-leiloeiro.com.br", outras_fontes: [{ url: "https://leilao-b.net/9" }] };
  assert.deepEqual(separarDocumentos(imovel, docs), { deste: docs.slice(0, 2), deOutros: docs.slice(2) });
  assert.deepEqual(separarDocumentos({ ...imovel, outras_fontes: [] }, docs), { deste: docs, deOutros: [] }, "sem outro anúncio, são todos dele");
});

test("outros anúncios: acima de cinco, os iguais ficam recolhidos", () => {
  const linha = (difere, n) => ({ data: "x", lance: "y", difere, itens: Array(n).fill({}) });
  const poucas = [linha("Data diferente", 1), linha("", 4)];
  assert.deepEqual(separarIguais(poucas), { aVista: poucas, iguais: [], quantosIguais: 0, vazios: [] });
  const muitas = [linha("Data diferente", 1), linha("", 4), linha("", 2)];
  assert.deepEqual(separarIguais(muitas), { aVista: muitas.slice(0, 1), iguais: muitas.slice(1), quantosIguais: 6, vazios: [] });
});

test("datas divergentes na barra: a frase do cartão em uma linha curta", () => {
  const prazo = { iso: "2026-12-31T10:00:00-03:00", divergente: {} };
  assert.equal(datasNaBarra(prazo, "2027-02-01T16:00:00-03:00"), "31 dez em outro, 1 fev neste");
  assert.equal(datasNaBarra(prazo, null), "31 dez em outro");
  assert.equal(datasNaBarra({ ...prazo, divergente: null }, null), "");
});

test("trecho do anúncio sobre a casa: campo opcional, mostrado como citação", () => {
  assert.equal(trechoDaConstrucao({ construcao_trecho: " casa sede com varanda e paiol " }), 'Trecho do anúncio: "casa sede com varanda e paiol"');
  for (const vazio of [{}, { construcao_trecho: null }, { construcao_trecho: " " }, { construcao_trecho: 3 }]) assert.equal(trechoDaConstrucao(vazio), "");
  // Trecho que só repete o título, já mostrado no alto da página, não aparece de novo.
  const titulo = "Sítio com casa sede e galpão, 4,5 ha, em Atibaia/SP";
  assert.equal(trechoDaConstrucao({ titulo, construcao_trecho: "Sítio com casa-sede e galpão, 4,5 ha, em Atibaia/SP" }), "");
  assert.equal(trechoDaConstrucao({ titulo, construcao_trecho: "sítio com casa sede e galpão" }), "");
  assert.equal(
    trechoDaConstrucao({ titulo, construcao_trecho: "casa sede de três dormitórios e galpão de 200 m²" }),
    'Trecho do anúncio: "casa sede de três dormitórios e galpão de 200 m²"',
  );
});

test("regra própria da Justiça do leilão fica só no quadro, e não na lista", () => {
  const regra = (id, ramos, sinal = null) => ({ id, sinal, ramos, modalidades: ["judicial"] });
  const catalogo = { regras: [regra("geral", ["estadual", "federal", "trabalho"]), regra("so_trabalho", ["trabalho"]), regra("alerta", ["trabalho"], "ocupado"), { id: "sem_ramo", sinal: null, ramos: [], modalidades: ["judicial"] }] };
  const ids = (imovel) => Object.values(repartirRegras(catalogo, imovel)).map((l) => l.map((r) => r.id));
  const [noQuadro, naLista] = ids({ modalidade: "judicial", ramo: "trabalho" });
  assert.ok(noQuadro.includes("so_trabalho"));
  assert.ok(!naLista.includes("so_trabalho"));
  assert.ok(naLista.includes("sem_ramo"));
  assert.ok(![...noQuadro, ...naLista].includes("alerta"));
  // Sem saber a Justiça, não há quadro: a regra continua na lista, com a condição dela.
  const semRamo = repartirRegras(catalogo, { modalidade: "judicial" });
  assert.deepEqual(semRamo.noQuadro, []);
  assert.ok(semRamo.naLista.some((r) => r.id === "so_trabalho"));
  assert.deepEqual(repartirRegras(null, {}), { noQuadro: [], naLista: [] });
});

test("procedência: trecho entre aspas; frase da coleta como está", () => {
  const imovel = { sinais_trechos: { fracao_ideal: "parte ideal de 50%", ocupado: "Campo de ocupação informado pela fonte: ocupado" } };
  assert.equal(procedenciaDoSinal(imovel, "fracao_ideal"), 'Trecho do anúncio: "parte ideal de 50%"');
  assert.equal(procedenciaDoSinal(imovel, "ocupado"), "Campo de ocupação informado pela fonte: ocupado");
  assert.equal(procedenciaDoSinal(imovel, "usufruto"), "");
});

test("venda direta não tem praça: selo, linha do tempo e agenda falam em venda", () => {
  const venda = { ...IMOVEL, modalidade: "venda_direta", pracas: [{ n: 1, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 }] };
  assert.equal(seloDoLeilao(venda, situacao(venda, AGORA)), "Venda direta");
  assert.equal(linhaDoTempo(venda, AGORA)[0].rotulo, "Venda direta");
  assert.match(textoDoLeilao(venda, venda.pracas[0], 750000), /^Venda direta, prazo informado no anúncio: /);
});

test("cartório por extenso", () => {
  assert.equal(nomeDoCartorio("RI de Atibaia"), "Registro de Imóveis de Atibaia");
  assert.equal(nomeDoCartorio("1º CRI de Campinas"), "1º Registro de Imóveis de Campinas");
  assert.equal(nomeDoCartorio("Cartório de Itu"), "Cartório de Itu");
  assert.equal(nomeDoCartorio(null), "");
});
