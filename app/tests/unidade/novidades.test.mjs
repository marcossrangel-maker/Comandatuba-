/** Contas da tela Novidades (js/telas/novidades/calculo.js). */
import test from "node:test";
import assert from "node:assert/strict";
import {
  contagemDaAba,
  dataDoRelatorio,
  descreverMudanca,
  geralDoRelatorio,
  leiloesProximos,
  mudancasDosAcompanhados,
  novosPorBusca,
  ordenarRelatorios,
  relatorioEhNovo,
  relatorioNaoLido,
  resumoDoRelatorio,
  secoesDoRelatorio,
  textoSemTitulo,
  retratoDoRelatorio,
  textoDoPeriodo,
} from "../../js/telas/novidades/calculo.js";
import { deIso } from "../../js/dominio/imovel.js";

const agora = deIso("2026-12-29T09:00:00-03:00");
const imovel = (id, extra = {}) => ({ id, tipo: "sitio", status: "aberto", pracas: [], sinais: [], ...extra });
const praca = (data, lance = 100000) => ({ n: 1, data, lance_min: lance });

test("novosPorBusca separa por busca ativa, conta cada imóvel uma vez e guarda os de fora", () => {
  const imoveis = [
    imovel("a", { nota: 50 }),
    imovel("b", { nota: 90 }),
    imovel("c", { tipo: "fazenda" }),
    imovel("velho"),
  ];
  const buscas = [
    { id: "b1", nome: "Sítios", ativo: true, tipos: ["sitio"] },
    { id: "b2", nome: "Tudo menos fazenda", tipos: ["sitio", "chacara"] },
    { id: "b3", nome: "Haras", ativo: true, tipos: ["haras"] },
    { id: "b4", nome: "Fazendas", ativo: false, tipos: ["fazenda"] },
  ];
  const r = novosPorBusca({ imoveis, buscas, novos: new Set(["a", "b", "c", "sumiu"]), agora });
  assert.equal(r.ativas, 3);
  assert.deepEqual(r.grupos.map((g) => [g.busca.id, g.itens.map((i) => i.id)]), [["b1", ["b", "a"]], ["b2", ["b", "a"]]]);
  assert.deepEqual(r.semNovos.map((b) => b.id), ["b3"]);
  assert.equal(r.total, 2);
  assert.deepEqual(r.fora.map((i) => i.id), ["c"], "busca desativada não cobre a fazenda");
});

test("leiloesProximos usa o relógio, o prazo e a etapa", () => {
  const porId = new Map(
    [
      imovel("longe", { pracas: [praca("2027-01-20T10:00:00-03:00")] }),
      imovel("limite", { pracas: [praca("2027-01-12T18:00:00-03:00")] }),
      imovel("hoje", { pracas: [praca("2026-12-29T15:00:00-03:00")] }),
      imovel("passou", { pracas: [praca("2026-12-29T08:00:00-03:00")] }),
      imovel("semdata", { pracas: [praca(null)] }),
      imovel("fora", { pracas: [praca("2026-12-30T10:00:00-03:00")] }),
      imovel("suspenso", { status: "suspenso", pracas: [praca("2026-12-30T10:00:00-03:00")] }),
    ].map((i) => [i.id, i]),
  );
  const catalogo = new Map([...porId.keys(), "inexistente"].map((id) => [id, { id, etapa: id === "fora" ? "descartado" : "interesse" }]));
  const r = leiloesProximos({ catalogo, porId, agora });
  assert.deepEqual(r.map((x) => x.imovel.id), ["hoje", "limite"]);
});

test("leiloesProximos usa a data de outro anúncio do mesmo imóvel, quando é antes", () => {
  const outra = { data: "2026-12-31T10:00:00-03:00", fonte: "Superbid", url: "https://www.superbid.net/x", lance_min: null };
  const porId = new Map([
    ["a", imovel("a", { pracas: [praca("2027-02-01T16:00:00-03:00")], data_divergente: outra })],
    ["b", imovel("b", { pracas: [praca("2026-12-30T16:00:00-03:00")] })],
  ]);
  const catalogo = new Map([...porId.keys()].map((id) => [id, { id, etapa: "interesse" }]));
  const r = leiloesProximos({ catalogo, porId, agora });
  assert.deepEqual(r.map((x) => [x.imovel.id, x.prazo.urgencia.dias]), [["b", 1], ["a", 2]]);
  assert.equal(r[1].prazo.divergente.fonte, "Superbid");
  assert.equal(r[1].situacao.urgencia.dias, 34, "a situação do anúncio principal não muda");
});

test("contagemDaAba soma os contadores do alto da tela", () => {
  const dados = {
    imoveis: [imovel("a"), imovel("c", { tipo: "fazenda" })],
    mudancas: [{ quando: "2026-12-28T07:00:00-03:00", id: "a", tipo: "preco", de: 2, para: 1 }],
  };
  const base = { dados, novos: new Set(["a", "c"]), catalogo: new Map([["a", { id: "a" }]]), vistoAte: null, agora };
  assert.equal(contagemDaAba({ ...base, buscas: [] }), 3, "sem busca ativa valem todos os novos");
  assert.equal(contagemDaAba({ ...base, buscas: [{ id: "b", nome: "Sítios", ativo: true, tipos: ["sitio"] }] }), 2);
});

test("mudancasDosAcompanhados separa novas e já vistas e ignora o resto", () => {
  const catalogo = new Map([["a", { id: "a", etapa: "analise" }], ["d", { id: "d", etapa: "descartado" }]]);
  const mudancas = [
    { quando: "2026-12-20T07:00:00-03:00", id: "a", tipo: "data", de: null, para: "2027-01-10" },
    { quando: "2026-12-28T07:00:00-03:00", id: "a", tipo: "preco", de: 450000, para: 180000 },
    { quando: "2026-12-28T07:00:00-03:00", id: "a", tipo: "novo" },
    { quando: "2026-12-28T07:00:00-03:00", id: "d", tipo: "preco", de: 2, para: 1 },
    { quando: "2026-12-28T07:00:00-03:00", id: "outro", tipo: "preco", de: 2, para: 1 },
    { quando: "2026-09-01T07:00:00-03:00", id: "a", tipo: "removido" },
  ];
  const r = mudancasDosAcompanhados({ mudancas, catalogo, vistoAte: "2026-12-25T00:00:00-03:00", agora });
  assert.deepEqual(r.recentes.map((x) => x.mudanca.tipo), ["preco"]);
  assert.deepEqual(r.anteriores.map((x) => x.mudanca.tipo), ["data"], "a de setembro passou do prazo");
  const semVisita = mudancasDosAcompanhados({ mudancas, catalogo, vistoAte: null, agora });
  assert.equal(semVisita.recentes.length, 1, "sem visita valem os últimos 7 dias");
});

test("descreverMudanca", () => {
  const d = (tipo, de, para) => descreverMudanca({ tipo, de, para });
  assert.equal(d("preco", 450000, 180000).titulo, "Preço caiu 60%");
  assert.match(d("preco", 450000, 180000).detalhe, /^De R\$\s450\.000(,00)? para R\$\s180\.000(,00)?$/);
  assert.equal(d("preco", 100, 150).titulo, "Preço subiu 50%");
  assert.equal(d("preco", 1000000, 999999).titulo, "Preço caiu", "menos de 1% não vira 0%");
  assert.match(d("preco", null, 5000).titulo, /^Valor informado/);
  assert.equal(d("preco", 5000, null).titulo, "Valor retirado do anúncio");
  assert.equal(d("preco", null, null), null);
  assert.equal(d("data", null, null), null);
  assert.equal(d("data", "2026-12-27T10:00:00-03:00", "2026-12-30T10:00:00-03:00").titulo, "Nova data: qua, 30 dez · 10h");
  assert.equal(d("data", "2026-12-27T10:00:00-03:00", null).titulo, "Data retirada do anúncio");
  assert.deepEqual([d("status", "aberto", "arrematado").titulo, d("status", "aberto", "arrematado").detalhe], ["Situação: arrematado", "Antes: aberto"]);
  assert.equal(d("removido", "aberto", "removido").titulo, "Saiu do site");
  assert.equal(d("voltou", "removido", "aberto").titulo, "Voltou ao site");
  assert.equal(d("novo"), null);
  assert.equal(d("inventado"), null);
  assert.equal(descreverMudanca(null), null);
});

test("relatórios: ordem, data, resumo e texto", () => {
  const lista = [{ id: "2026-12-22" }, { id: "x", gerado_em: "2026-12-29T07:40:00-03:00" }, { id: "2026-12-25" }];
  assert.deepEqual(ordenarRelatorios(lista).map((r) => r.id), ["x", "2026-12-25", "2026-12-22"]);
  assert.equal(lista[0].id, "2026-12-22", "não altera a lista recebida");
  assert.equal(dataDoRelatorio(lista[1]), "ter, 29 dez · 7h40");
  assert.equal(dataDoRelatorio(lista[0]), "ter, 22 dez");
  assert.equal(dataDoRelatorio({ id: "x" }), "Sem data");
  assert.equal(resumoDoRelatorio({ resumo: { novos_nas_buscas: 1, leiloes_7d: 5 } }), "1 novo nas buscas · 5 leilões em 7 dias");
  assert.equal(resumoDoRelatorio({}), "", "número ausente não é suposto");
  assert.equal(
    resumoDoRelatorio({ resumo: { carga_inicial: 172, novos_nas_buscas: 111, buscas_ativas: 0, leiloes_7d: 19 } }),
    "Primeira coleta · 111 no filtro padrão · 19 leilões em 7 dias",
    "sem busca salva, a linha fala do filtro padrão",
  );
  assert.equal(resumoDoRelatorio({ resumo: { novos_nas_buscas: 2, buscas_ativas: 0 } }), "2 novos no filtro padrão");
  assert.equal(resumoDoRelatorio({ resumo: { carga_inicial: 4, novos_nas_buscas: 4, buscas_ativas: 1 } }), "Primeira coleta · 4 nas buscas");
  assert.equal(relatorioEhNovo(lista[1], "2026-12-29T07:00:00-03:00", agora), true);
  assert.equal(relatorioEhNovo(lista[1], "2026-12-29T08:00:00-03:00", agora), false);
  assert.equal(textoSemTitulo("# Relatório\n\nPeríodo\n\n## Resumo"), "Período\n\n## Resumo");
  assert.equal(textoSemTitulo("## Resumo\n# x"), "## Resumo\n# x");
  assert.equal(textoSemTitulo(undefined), "");
});

test("relatório aberto diz de quando são os números", () => {
  assert.equal(
    retratoDoRelatorio({ id: "2026-12-29", gerado_em: "2026-12-29T18:57:00-03:00" }),
    "Retrato de 29/12 às 18h57: os números são daquele momento e podem ter mudado.",
  );
  assert.match(retratoDoRelatorio({ id: "2026-12-28" }), /^Retrato de 28\/12: /);
  assert.match(retratoDoRelatorio({ id: "sem-data" }), /^Retrato do dia em que foi escrito: /);
});

test("período do alto da tela combina com o Tudo visto", () => {
  assert.equal(textoDoPeriodo("27/12 às 8h", true), "Desde 27/12 às 8h");
  assert.equal(textoDoPeriodo("27/12 às 8h", false), "Nada mais a ver desde 27/12 às 8h");
  assert.equal(textoDoPeriodo("", true), "Últimos 7 dias");
  assert.equal(textoDoPeriodo("", false), "Nada mais a ver nos últimos 7 dias");
});

test("número geral do relatório mais recente, para quem não acompanha nada", () => {
  const lista = [
    { id: "2026-12-29", exemplo: true, resumo: { leiloes_14d: 10 } },
    { id: "2026-12-25", resumo: { leiloes_14d: 31 } },
  ];
  assert.equal(geralDoRelatorio(lista), "Entre todos os imóveis abertos, são 31 leilões em 14 dias (relatório de sex, 25 dez).");
  assert.match(geralDoRelatorio(lista, { exemplo: true }), /10 leilões/);
  assert.equal(geralDoRelatorio([{ id: "2026-12-25", resumo: {} }]), "", "número ausente não é suposto");
  assert.equal(geralDoRelatorio([]), "");
});

test("seções do relatório: resumo aberto, contagem de itens e fecho à vista", () => {
  const texto = [
    "Período: 7 dias", "", "## Resumo", "", "- a", "- b", "", "## Alertas", "", "Nenhum alerta no período.", "",
    "## Destaques", "", "### Busca (18)", "", "- um", "- dois", "- Mais 16 imóveis nesta busca no app.", "",
    "## Mudanças", "", "- preço", "", "Confira no edital", "antes de decidir.",
  ].join("\n");
  const r = secoesDoRelatorio(texto);
  assert.equal(r.abertura, "Período: 7 dias");
  assert.deepEqual(r.secoes.map((s) => [s.titulo, s.itens, s.aberta, s.breve]), [
    ["Resumo", 2, true, false],
    ["Alertas", 0, false, true],
    ["Destaques", 18, false, false],
    ["Mudanças", 1, false, false],
  ]);
  assert.match(r.secoes[2].texto, /### Busca/);
  assert.equal(r.fecho, "Confira no edital\nantes de decidir.");
  assert.ok(!r.secoes[3].texto.includes("Confira"));
  const semSecoes = secoesDoRelatorio("Só um texto.");
  assert.deepEqual([semSecoes.abertura, semSecoes.secoes, semSecoes.fecho], ["Só um texto.", [], ""]);
  assert.deepEqual(secoesDoRelatorio(undefined).secoes, []);
});

test("relatório não lido: recente, ainda não aberto e não de demonstração", () => {
  const r = { id: "2026-12-29", gerado_em: "2026-12-29T07:40:00-03:00" };
  assert.equal(relatorioNaoLido(r, {}, agora), true);
  assert.equal(relatorioNaoLido(r, { relatorios_lidos: ["2026-12-29"] }, agora), false);
  assert.equal(relatorioNaoLido(r, { visto_ate: "2026-12-29T08:00:00-03:00" }, agora), false);
  assert.equal(relatorioNaoLido({ ...r, exemplo: true }, {}, agora), false);
});
