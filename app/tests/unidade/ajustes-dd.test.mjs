import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  agruparAchados,
  analiseValida,
  fontesDaAnalise,
  itensDoChecklist,
  linhasDeCusto,
  linhasDeFatos,
  textoDoMemorando,
  totalAConfirmar,
} from "../../js/telas/dd/analise.js";
import { compararCopia, gravarEmBlocos, lerCopia, montarCopia } from "../../js/telas/ajustes/copia.js";
import { erroDoPerfil, normalizarPerfil, perfisIguais } from "../../js/telas/ajustes/perfil.js";
import { fraseDasPaginasOficiais, fraseDosTotais, haQuanto, situacaoDasFontes } from "../../js/telas/ajustes/fontes.js";

const exemplo = JSON.parse(readFileSync(new URL("../dados/dd-exemplo-aprofundada.json", import.meta.url), "utf8"));
const AGORA = Date.parse("2026-12-29T09:00:00-03:00");

test("análise: achados por gravidade, com desconhecida como informação e sem título fora", () => {
  const grupos = agruparAchados([
    { id: "a", gravidade: "info", titulo: "A" },
    { id: "b", gravidade: "critico", titulo: "B" },
    { id: "c", gravidade: "estranha", titulo: "C" },
    { id: "b", gravidade: "critico", titulo: "B2" },
    { id: "d", gravidade: "critico" },
    null,
  ]);
  assert.deepEqual(grupos.map((g) => [g.gravidade, g.itens.map((i) => i.titulo)]), [["critico", ["B", "B2"]], ["info", ["A", "C"]]]);
  const chaves = grupos.flatMap((g) => g.itens.map((i) => i.chave));
  assert.equal(new Set(chaves).size, chaves.length, "ids repetidos não podem repetir a chave");
  assert.deepEqual(agruparAchados(undefined), []);
  assert.equal(totalAConfirmar(exemplo.achados), 1);
});

test("análise: documento sem parecer não é válido", () => {
  assert.equal(analiseValida(exemplo), true);
  for (const doc of [null, {}, { parecer: "texto" }, { parecer: { semaforo: "verde" } }]) assert.equal(analiseValida(doc), false);
});

test("fatos: omite vazios, formata valores e aceita não georreferenciado", () => {
  const linhas = Object.fromEntries(linhasDeFatos(exemplo.fatos).map((l) => [l.id, l.valores]));
  assert.deepEqual(linhas.area_ha, ["24,2 ha (edital)"]);
  assert.deepEqual(linhas.avaliacao, ["R$ 450.000,00"]);
  assert.deepEqual(linhas.avaliacao_data, ["10/03/2023"]);
  assert.deepEqual(linhas.lance_minimo_pct, ["40% da avaliação"]);
  assert.deepEqual(linhas.georreferenciado, ["Não"]);
  assert.equal("executado" in linhas, false);
  assert.deepEqual(linhasDeFatos({ processo: "", onus: [], area_ha: 0, area_origem: "edital", georreferenciado: null }), []);
  assert.deepEqual(linhasDeFatos(null), []);
});

test("fontes: o que faltou vem primeiro e diz o motivo", () => {
  const fontes = fontesDaAnalise(exemplo);
  assert.deepEqual(fontes.map((f) => [f.titulo, f.feito]), [["Matrícula", false], ["DataJud (CNJ)", false], ["Edital do leilão", true], ["Laudo de avaliação", true]]);
  assert.match(fontes[0].detalhe, /^Não lido\. Não disponível/);
  assert.match(fontes[2].detalhe, /^Lido, 6 páginas/);
  assert.deepEqual(fontesDaAnalise({}), []);
});

test("checklist: a marcação é só da pessoa; a análise aparece à parte", () => {
  const itens = itensDoChecklist(
    [{ id: "a", titulo: "A", estado: "feito" }, { id: "b", titulo: "B", estado: "pendente" }, { id: "c", titulo: "C", estado: "nao_aplicavel" }, { titulo: "sem id" }],
    { b: true, a: "sim" },
  );
  assert.deepEqual(itens.map((i) => [i.id, i.marcado, i.aplicavel, i.apontado?.tom ?? null]), [["a", false, true, "ok"], ["b", true, true, null], ["c", false, false, "contorno"]]);
});

test("custos: zero e ausente viram a estimar, nunca custo nenhum", () => {
  const c = linhasDeCusto({ base: 100, itens: [{ id: "x", titulo: "X", valor: 0 }, { id: "y", titulo: "Y", valor: 5 }], total: 105 });
  assert.deepEqual(c.itens.map((i) => i.valor), [null, 5]);
  assert.equal(c.incompleto, true);
  assert.equal(linhasDeCusto({}), null);
  assert.equal(linhasDeCusto(undefined), null);
});

test("memorando leva os limites e a data de corte", () => {
  const texto = textoDoMemorando(exemplo);
  assert.match(texto, /# Memorando/);
  assert.match(texto, /- A matrícula não foi lida\./);
  assert.match(texto, /Análise feita em 29\/12\/2026/);
  assert.equal(textoDoMemorando({ limites: ["x"] }), "");
});

const item = {
  id: "demo-001", etapa: "analise", lance_max: 500000, notas: "ver acesso", checklist: { edital: true },
  adicionado_em: "2026-12-20T10:00:00-03:00", atualizado_em: "2026-12-20T10:00:00-03:00",
  resumo: { titulo: "Sítio", municipio: "Atibaia", area_ha: 3, lance_min: 1000, proxima_data: null, url: "https://www.example.com/a", modalidade: "judicial", ramo: "trabalho", tribunal: "TRT15" },
};
const busca = { id: "b1", nome: "Perto", ativo: true, notificar: true, tipos: ["sitio"], preco_max: 900000, criada_em: "2026-12-20T10:00:00-03:00" };

test("cópia: ida e volta mantém buscas, catálogo e configuração", () => {
  const config = { tema: "escuro", ordenacao: "data", visto_ate: null, fonte_remota: "https://mau.example.com/", perfil: { orcamento_max: 900000, preferencia: "casa" }, vistos: [{ id: "demo-002", em: "2026-12-28T10:00:00-03:00" }] };
  const texto = montarCopia({ buscas: [busca], catalogo: new Map([[item.id, item]]).values(), config, agora: AGORA });
  assert.equal(texto.includes("mau.example.com"), false);
  const r = lerCopia(`\uFEFF ${texto}\n`);
  assert.equal(r.ok, true);
  assert.deepEqual(r.copia.catalogo, [item]);
  assert.equal(r.copia.buscas[0].preco_max, 900000);
  assert.equal(r.copia.buscas[0].notificar, true);
  assert.equal(r.copia.config.tema, "escuro");
  assert.equal(r.copia.config.perfil.orcamento_max, 900000);
  assert.deepEqual(r.copia.config.vistos, config.vistos);
  assert.equal("visto_ate" in r.copia.config, false);
  assert.equal(r.copia.ignorados, 0);
});

test("cópia: recusa o que não é cópia e limpa o que é suspeito", () => {
  for (const t of ["", "{", "[]", "null", '{"app":"outro","versao":1}', '{"app":"garimpo-rural","versao":2}', '{"app":"garimpo-rural","versao":1}']) {
    const r = lerCopia(t);
    assert.equal(r.ok, false, t);
    assert.ok(r.erro.length > 10);
  }
  const r = lerCopia(JSON.stringify({
    app: "garimpo-rural", versao: 1,
    buscas: [{ id: "../x", nome: "mau" }, { id: "b2", nome: " " }, { ...busca, tipos: "sitio", nome: "x".repeat(200) }],
    catalogo: [
      { ...item, etapa: "comprado" },
      { ...item, id: "demo-002", lance_max: "mil", notas: 5, foto: "javascript:alert(1)", checklist: { a: 1, b: true }, resumo: { url: "javascript:alert(1)", tipo: "castelo", modalidade: 5, ibge: "x", ramo: "militar", tribunal: "<b>" }, adicionado_em: "ontem" },
      "texto",
    ],
    config: { tema: "roxo", ordenacao: "x", fonte_remota: "https://mau.example.com/", perfil: [], vistos: [{ id: "<b>", em: "2026-12-28" }, "x"] },
  }));
  assert.equal(r.ok, true);
  assert.equal(r.copia.ignorados, 4);
  assert.deepEqual(r.copia.buscas[0].tipos, []);
  assert.equal(r.copia.buscas[0].nome.length, 60);
  const [limpo] = r.copia.catalogo;
  assert.equal(limpo.lance_max, null);
  assert.equal(limpo.notas, "");
  assert.equal(limpo.resumo.url, null);
  for (const campo of ["tipo", "modalidade", "ibge", "ramo", "tribunal"]) assert.equal(campo in limpo.resumo, false, campo);
  assert.equal("foto" in limpo, false);
  assert.equal("adicionado_em" in limpo, false);
  assert.deepEqual(limpo.checklist, { b: true });
  assert.deepEqual(r.copia.config, {});
});

test("cópia: comparação e gravação em blocos contam falhas", async () => {
  assert.deepEqual(compararCopia([{ id: "a" }, { id: "b" }], ["b", "c"]), { novos: 1, substituidos: 1 });
  const tarefas = Array.from({ length: 19 }, (_, n) => ({ item: n, gravar: async (i) => ({ ok: i !== 7 }) }));
  assert.deepEqual(await gravarEmBlocos(tarefas), { gravados: 18, falhas: 1 });
});

test("perfil: normaliza, compara e valida a faixa de área", () => {
  assert.deepEqual(normalizarPerfil({ orcamento_max: "9", dist_max_km: 0, area_min_ha: 2, preferencia: "x" }), {
    orcamento_max: null, dist_max_km: null, area_min_ha: 2, area_max_ha: null, preferencia: "indiferente",
  });
  assert.equal(perfisIguais(null, { atualizado_em: "x" }), true);
  assert.notEqual(erroDoPerfil({ area_min_ha: 5, area_max_ha: 2 }), "");
  assert.equal(erroDoPerfil({ area_min_ha: 5 }), "");
});

test("fontes da coleta: falhas primeiro; ok com aviso conta como problema", () => {
  const { fontes, comProblema } = situacaoDasFontes([
    { id: "a", nome: "A", ok: true, itens: 1 },
    { id: "b", nome: "B", ok: true, itens: 0, aviso: "0 itens" },
    { id: "c", ok: false, itens: 0, erro: "HTTP 403" },
  ]);
  assert.deepEqual(fontes.map((f) => [f.nome, f.estado, f.rotulo]), [["c", "falha", "Falhou na última coleta"], ["B", "aviso", "nenhum imóvel"], ["A", "ok", "1 imóvel"]]);
  assert.equal(comProblema, 2);
  assert.deepEqual(situacaoDasFontes(null), { fontes: [], comProblema: 0 });
  assert.equal(haQuanto("2026-12-29T07:00:00-03:00", AGORA), "hoje");
  assert.equal(haQuanto("2026-12-28T23:00:00-03:00", AGORA), "ontem");
  assert.equal(haQuanto("2026-12-24T07:00:00-03:00", AGORA), "há 5 dias");
});

test("totais: cada número sai de meta ou do estado", () => {
  const aberto = (id, extra = {}) => ({ id, tipo: "sitio", status: "aberto", pracas: [], sinais: [], ...extra });
  const imoveis = [aberto("a"), aberto("b"), aberto("c", { tipo: "terreno" }), aberto("d", { pracas: [{ n: 1, data: "2026-12-01T10:00:00-03:00" }] })];
  const meta = { contagem: { lidos: 1218, unicos: 4, fora: 0, anteriores: 0 }, fontes: [{ itens: 9 }] };
  assert.equal(
    fraseDosTotais({ meta, imoveis, agora: AGORA }),
    "1.218 lidos nas fontes, 4 depois de juntar anúncios repetidos, 3 abertos agora, 2 no filtro padrão.",
  );
  assert.match(fraseDosTotais({ meta: { contagem: { ...meta.contagem, anteriores: 2 } }, imoveis, agora: AGORA }), /, 2 de coletas anteriores, 3 abertos/);
  // Coleta antiga, sem a contagem: soma das fontes e o que está no app, sem supor quantos eram repetidos.
  assert.equal(
    fraseDosTotais({ meta: { fontes: [{ itens: 6 }, { itens: 3 }, {}] }, imoveis, agora: AGORA }),
    "9 lidos nas fontes, 4 guardados no app, 3 abertos agora, 2 no filtro padrão.",
  );
  assert.equal(fraseDosTotais({ meta: null, imoveis: [], agora: AGORA }), "0 guardados no app, 0 abertos agora, 0 no filtro padrão.");
});

test("páginas dos leiloeiros: quantas foram conferidas, por que as outras não e o que mudou", () => {
  assert.equal(
    fraseDasPaginasOficiais({ tentados: 169, lidos: 152, corrigidos: 3, fechados: 1, nao_lidos: { bloqueio: 15, rede: 2 }, segundos: 80.3 }),
    "Páginas dos leiloeiros: 152 de 169 conferidas nesta atualização (15 não permitem leitura automática, 2 sem resposta). 3 anúncios tiveram dado corrigido e 1 foi fechado no site.",
  );
  // Cada motivo com a sua palavra; bloqueio e robots contam juntos; motivo desconhecido não some da conta.
  assert.equal(
    fraseDasPaginasOficiais({ tentados: 2400, lidos: 1210, corrigidos: 1, fechados: 2, nao_lidos: { bloqueio: 1, layout: 3, nao_encontrada: 2, novo: 4, rede: 1, robots: 1, tempo: 1178 } }),
    "Páginas dos leiloeiros: 1.210 de 2.400 conferidas nesta atualização (2 não permitem leitura automática, 2 não encontradas, 1 sem resposta, " +
      "1.178 ficaram para a próxima atualização, 3 com formato não reconhecido, 4 por outro motivo). 1 anúncio teve dado corrigido e 2 foram fechados no site.",
  );
  assert.equal(
    fraseDasPaginasOficiais({ tentados: 3, lidos: 1, corrigidos: 0, fechados: 1, nao_lidos: { robots: 1, nao_encontrada: 1, tempo: 1 }, reaproveitados: 1 }),
    "Páginas dos leiloeiros: 1 de 3 conferida nesta atualização (1 não permite leitura automática, 1 não encontrada, 1 ficou para a próxima atualização). " +
      "Em 1 das páginas não lidas vale a conferência anterior. 1 anúncio foi fechado no site.",
  );
  assert.equal(
    fraseDasPaginasOficiais({ tentados: 7, lidos: 7, corrigidos: 2, fechados: 0 }),
    "Páginas dos leiloeiros: 7 de 7 conferidas nesta atualização. 2 anúncios tiveram dado corrigido.",
  );
  assert.equal(
    fraseDasPaginasOficiais({ tentados: 7, lidos: 7, corrigidos: 0, fechados: 0 }),
    "Páginas dos leiloeiros: 7 de 7 conferidas nesta atualização. Nenhum anúncio precisou de correção.",
  );
  // Resumo sem as contagens de correção não afirma que nada mudou.
  assert.equal(fraseDasPaginasOficiais({ tentados: 7, lidos: 6, nao_lidos: ["rede"] }), "Páginas dos leiloeiros: 6 de 7 conferidas nesta atualização.");
});

test("páginas dos leiloeiros: a leitura que parou no meio em um site é dita, com o nome do site", () => {
  const base = { tentados: 166, lidos: 142, corrigidos: 2, fechados: 0, nao_lidos: { bloqueio: 15, layout: 9 }, reaproveitados: 3 };
  assert.equal(
    fraseDasPaginasOficiais({ ...base, interrompidos: { "superbid.net": "layout" } }),
    "Páginas dos leiloeiros: 142 de 166 conferidas nesta atualização (15 não permitem leitura automática, 9 com formato não reconhecido). " +
      "A leitura de superbid.net parou no meio e continua na próxima atualização. Em 3 das páginas não lidas vale a conferência anterior. " +
      "2 anúncios tiveram dado corrigido.",
  );
  const parada = (interrompidos) => fraseDasPaginasOficiais({ tentados: 9, lidos: 4, interrompidos }).split(". ").slice(1).join(". ");
  // Vários sites em ordem alfabética; a lista de nomes (como no relatório) serve tanto quanto o dicionário.
  assert.equal(parada({ "site-b.example": "rede", "site-a.example": "bloqueio" }), "A leitura de site-a.example e site-b.example parou no meio e continua na próxima atualização.");
  assert.equal(parada(["c.example", "a.example", " b.example ", "a.example"]), "A leitura de a.example, b.example e c.example parou no meio e continua na próxima atualização.");
  // No máximo seis nomes, cada um com até 60 caracteres; o que não é nome não entra.
  const muitos = Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`s${i}.example`, "rede"]));
  assert.equal(parada(muitos), "A leitura de s0.example, s1.example, s2.example, s3.example, s4.example e s5.example parou no meio e continua na próxima atualização.");
  assert.ok(parada({ ["x".repeat(200)]: "rede" }).startsWith(`A leitura de ${"x".repeat(60)} parou`));
  for (const vazio of [undefined, null, {}, [], "superbid.net", 3, [null, 7, "  "]]) assert.equal(parada(vazio), "", JSON.stringify(vazio));
  // Sem acesso a nenhuma página, a frase é a de sempre: não há "meio" em que parar.
  assert.equal(
    fraseDasPaginasOficiais({ tentados: 9, lidos: 0, sem_acesso: true, interrompidos: { "a.example": "rede" } }),
    "As páginas dos leiloeiros não puderam ser lidas nesta atualização.",
  );
});

test("páginas dos leiloeiros: sem acesso diz isso; sem resumo não diz nada", () => {
  const semAcesso = "As páginas dos leiloeiros não puderam ser lidas nesta atualização.";
  assert.equal(fraseDasPaginasOficiais({ tentados: 169, lidos: 0, sem_acesso: true, segundos: 12.4 }), semAcesso);
  assert.equal(fraseDasPaginasOficiais({ tentados: 169, lidos: 0, corrigidos: 0, fechados: 0 }), semAcesso, "nenhuma lida é o mesmo que sem acesso");
  // Nenhum anúncio aberto para conferir, coleta que não passou pela etapa ou resumo malformado: nada a dizer.
  for (const vazio of [
    undefined,
    null,
    "152 de 169",
    [],
    {},
    { tentados: 0, lidos: 0, sem_acesso: false, segundos: 0 },
    { tentados: "169", lidos: 152 },
    { tentados: 169 },
    { tentados: 169, lidos: 170 },
    { tentados: -1, lidos: 0 },
    { tentados: 1.5, lidos: 1 },
  ]) assert.equal(fraseDasPaginasOficiais(vazio), "", JSON.stringify(vazio));
  assert.doesNotMatch(fraseDasPaginasOficiais({ tentados: 9, lidos: 4, corrigidos: 1, fechados: 1, nao_lidos: { rede: 5 }, reaproveitados: 2 }), /[\u2013\u2014]|undefined|null|NaN/);
});

test("fontes: nome comum na frente e origem em linha separada", () => {
  const { fontes } = situacaoDasFontes([
    { id: "caixa", nome: "Caixa Econômica Federal (lista de imóveis, via espelho público)", ok: true, itens: 6 },
    { id: "nova", nome: "Base Nova (GitHub)", ok: true, itens: 1 },
    { id: "tj", nome: "Leilões do TJSP", ok: true, itens: 2 },
  ]);
  assert.ok(fontes.every((f) => !/github|espelho/i.test(f.nome + f.origem)));
  assert.match(fontes[0].origem, /cópia pública mantida por terceiros/);
  assert.deepEqual([fontes[1].nome, fontes[1].origem], ["Base Nova", "Cópia pública mantida por terceiros"]);
  assert.deepEqual([fontes[2].nome, fontes[2].origem], ["Leilões do TJSP", ""]);
});
