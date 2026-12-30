/**
 * O app no artefato lendo a coleta do banco (coleção "dados"), como a rodada automática a grava:
 * capas vindas de folhas em /_blob/, aviso de demonstração só quando o banco ainda não tem coleta,
 * novidade contada a partir da base inicial, o que foi gravado com o id de um anúncio depois reunido a outro
 * e erro com nova tentativa quando o banco falha.
 * Rodar: node app/tests/e2e/banco.mjs        (imagens em app/tests/saida/)
 */
import assert from "node:assert/strict";
import { copyFileSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { comNavegador, semearBanco as semearAntes } from "./apoio.mjs";

const DADOS = fileURLToPath(new URL("../../data/", import.meta.url));
const ler = (nome) => JSON.parse(readFileSync(join(DADOS, nome), "utf8"));
const t = (nome) => `[data-teste="${nome}"]`;
const cartao = (id) => `${t("cartao")}[data-id="${id}"]`;

const FOLHA_A = "capademo019aaaaaaaaaaaaaaaaaaaaa";
const FOLHA_B = "capademo020bbbbbbbbbbbbbbbbbbbbb";
const BASE = "2026-12-27T07:00:00-03:00";

/** A coleta de demonstração no formato do banco, marcada como real, com a base inicial em 27/12. */
function coleta({ versao = "v1", versaoDasPartes = versao } = {}) {
  const imoveis = ler("imoveis.json");
  const folha = (asset) => ({ asset, colunas: 1, linhas: 1, largura: 336, altura: 224, total: 1 });
  return {
    "dados/meta": {
      versao,
      partes: 2,
      total: imoveis.length,
      gravado_em: "2026-12-29T07:05:00-03:00",
      meta: { ...ler("meta.json"), exemplo: false, base_em: BASE },
    },
    "dados/imoveis-000": { versao: versaoDasPartes, parte: 0, partes: 2, imoveis: imoveis.slice(0, 12) },
    "dados/imoveis-001": { versao: versaoDasPartes, parte: 1, partes: 2, imoveis: imoveis.slice(12) },
    "dados/mudancas": { versao, mudancas: ler("mudancas.json") },
    "dados/capas": { folhas: { f1: folha(FOLHA_A), f2: folha(FOLHA_B) }, capas: { "demo-019": ["f1", 0], "demo-020": ["f2", 0] } },
  };
}

/** Quem deve levar o selo "Novo": o que surgiu depois da base inicial. */
function novosEsperados() {
  const base = Date.parse(BASE);
  const quando = new Map();
  for (const m of ler("mudancas.json")) {
    if (m.tipo === "novo" && (!quando.has(m.id) || Date.parse(m.quando) < quando.get(m.id))) quando.set(m.id, Date.parse(m.quando));
  }
  const novos = new Set();
  const antigos = new Set();
  for (const i of ler("imoveis.json")) {
    if (i.status !== "aberto" || !i.primeira_vez) continue;
    const dia = i.primeira_vez.slice(0, 10);
    const instante = quando.get(i.id) ?? (i.primeira_vez.length > 10 ? Date.parse(i.primeira_vez) : Date.parse(`${dia}T23:59:59-03:00`));
    (instante > base ? novos : antigos).add(i.id);
  }
  return { novos, antigos };
}

async function comColeta({ abrir }) {
  const aberto = await abrir({ modo: "artefato", antes: semearAntes(coleta()) });
  const { pagina, problemas, foto } = aberto;
  await pagina.waitForSelector(t("cartao"));
  assert.equal(await pagina.locator(t("faixa-exemplo")).count(), 0, "coleta real não leva aviso de demonstração");

  // capa: peça de uma folha guardada no artefato
  const capa = pagina.locator(`${cartao("demo-019")} svg${t("cartao-foto")} image`);
  await capa.waitFor({ state: "attached" });
  assert.equal(await capa.getAttribute("href"), `/_blob/${FOLHA_A}`);
  const caixa = await pagina.locator(`${cartao("demo-019")} svg${t("cartao-foto")}`).boundingBox();
  assert.ok(caixa && caixa.width > 200 && caixa.height > 100, "a capa ocupa o herói do cartão");

  // novidade: só o que surgiu depois da base inicial
  const { novos, antigos } = novosEsperados();
  assert.ok(novos.size > 0 && antigos.size > 0, "os dados de demonstração precisam ter os dois casos");
  for (const id of novos) {
    if ((await pagina.locator(cartao(id)).count()) === 0) continue;
    assert.equal(await pagina.locator(`${cartao(id)} ${t("selo-novo")}`).count(), 1, `${id} deveria ser novo`);
  }
  for (const id of antigos) {
    assert.equal(await pagina.locator(`${cartao(id)} ${t("selo-novo")}`).count(), 0, `${id} é da base inicial ou anterior`);
  }
  await foto("banco-explorar");

  // detalhe: a mesma capa no herói
  await pagina.locator(`${cartao("demo-019")} a`).first().click();
  await pagina.waitForSelector(t("heroi"));
  const heroi = pagina.locator(`${t("heroi")} svg${t("detalhe-foto")} image`);
  await heroi.waitFor({ state: "attached" });
  assert.equal(await heroi.getAttribute("href"), `/_blob/${FOLHA_A}`);
  await foto("banco-detalhe");

  assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), [], "uso proibido do banco");
  assert.deepEqual(problemas, [], "sem erros de console nem pedidos falhos");
  await aberto.fechar();
}

/** A coleta reuniu dois anúncios do mesmo imóvel: o que a pessoa gravou com o id antigo continua valendo. */
async function anuncioReunido({ abrir }) {
  const ANTIGO = "demo-003-antigo";
  const docs = coleta();
  const atual = docs["dados/imoveis-000"].imoveis.find((i) => i.id === "demo-003");
  atual.outras_fontes[0].id = ANTIGO;
  const item = { id: ANTIGO, etapa: "analise", lance_max: 5000000, notas: "Falar com o vizinho", checklist: {}, resumo: { titulo: "Título antigo" } };
  const aberto = await abrir({
    modo: "artefato",
    hash: `#imovel-${ANTIGO}`,
    antes: semearAntes({
      ...docs,
      [`catalogo/${ANTIGO}`]: item,
      [`dd_pedidos/${ANTIGO}`]: { id: ANTIGO, status: "pendente", pedido_em: "2026-12-28T20:00:00-03:00", nivel: "automatica" },
    }),
  });
  const { pagina, problemas } = aberto;
  const ler = (caminho) => pagina.evaluate((c) => window.__falso.ler(c), caminho);
  const gravado = async (caminho, confere) => {
    for (let i = 0; i < 80; i += 1) {
      if (confere(await ler(caminho))) return;
      await pagina.waitForTimeout(100);
    }
    assert.fail(`${caminho} não chegou ao estado esperado: ${JSON.stringify(await ler(caminho))}`);
  };
  // o link antigo abre o registro atual, já acompanhado e com o pedido
  await pagina.waitForSelector(t("acompanhamento"));
  assert.match(await pagina.locator(t("acompanhamento")).innerText(), /Em análise[\s\S]*Falar com o vizinho/);
  assert.equal(await pagina.locator(t("coracao")).getAttribute("aria-pressed"), "true");
  await pagina.waitForSelector(t("dd-em-curso"));
  // mudar a etapa grava no documento que já existe, sem criar outro
  await pagina.locator(t("etapa-atual")).click();
  await pagina.locator(t("etapa-aprovado")).click();
  await gravado(`catalogo/${ANTIGO}`, (d) => d?.etapa === "aprovado" && d.notas === item.notas);
  assert.equal(await ler("catalogo/demo-003"), null);
  // na lista o coração está aceso e, no Catálogo, há um item só, com os dados atuais
  await pagina.evaluate(() => (location.hash = "#explorar"));
  await pagina.waitForSelector(cartao("demo-003"));
  assert.equal(await pagina.locator(`${cartao("demo-003")} [aria-pressed="true"]`).count(), 1);
  await pagina.locator(t("aba-catalogo")).click();
  await pagina.waitForSelector(t("catalogo-item"));
  assert.deepEqual(await pagina.locator(t("catalogo-item")).evaluateAll((l) => l.map((e) => e.dataset.id)), ["demo-003"]);
  assert.doesNotMatch(await pagina.locator(t("catalogo-item")).innerText(), /Título antigo|Fora dos dados/);
  assert.equal(await pagina.locator(t("visto")).count(), 0, "acompanhado não entra em Vistos recentemente");
  await aberto.foto("banco-reunido");
  // deixar de acompanhar tira o documento antigo, e desfazer o devolve
  await pagina.locator(`${t("catalogo-item")} ${t("catalogo-coracao")}`).click();
  await gravado(`catalogo/${ANTIGO}`, (d) => d === null);
  await pagina.locator(t("aviso")).getByRole("button", { name: "Desfazer" }).click();
  await gravado(`catalogo/${ANTIGO}`, (d) => d?.notas === item.notas && !("gravado_como" in d));
  assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, []);
  await aberto.fechar();
}

async function semColeta({ abrir }) {
  const aberto = await abrir({ modo: "artefato" });
  await aberto.pagina.waitForSelector(t("cartao"));
  await aberto.pagina.waitForSelector(t("faixa-exemplo"));
  assert.deepEqual(aberto.problemas, []);
  await aberto.fechar();
}

async function coletaIncompleta({ abrir }) {
  // partes de uma versão e cabeçalho de outra: gravação pela metade
  const aberto = await abrir({ modo: "artefato", antes: semearAntes(coleta({ versao: "v2", versaoDasPartes: "v1" })) });
  const { pagina } = aberto;
  await pagina.waitForTimeout(300);
  await pagina.clock.runFor(8000);
  await pagina.waitForSelector(t("erro-dados"));
  assert.equal(await pagina.locator(t("cartao")).count(), 0, "nada de dados fictícios no lugar da coleta");
  assert.equal(await pagina.locator(t("faixa-exemplo")).count(), 0);
  await aberto.foto("banco-incompleto");

  // a gravação termina: tentar de novo mostra a coleta
  await pagina.evaluate((docs) => {
    for (const [caminho, dados] of Object.entries(docs)) window.__falso.definir(caminho, dados);
  }, coleta({ versao: "v2" }));
  await pagina.getByRole("button", { name: "Tentar de novo" }).click();
  await pagina.waitForSelector(t("cartao"));
  assert.equal(await pagina.locator(t("faixa-exemplo")).count(), 0);
  await aberto.fechar();
}

async function bancoMudo({ abrir }) {
  const aberto = await abrir({ modo: "artefato", parametros: "&db=mudo" });
  const { pagina } = aberto;
  await pagina.waitForTimeout(300);
  await pagina.clock.runFor(12000);
  await pagina.waitForSelector(t("erro-dados"));
  assert.equal(await pagina.locator(t("cartao")).count(), 0, "banco sem resposta não vira demonstração");
  await aberto.fechar();
}

const pastaDeFolhas = mkdtempSync(join(tmpdir(), "garimpo-folhas-"));
copyFileSync(join(DADOS, "fotos", "demo-019.webp"), join(pastaDeFolhas, `${FOLHA_A}.webp`));
copyFileSync(join(DADOS, "fotos", "demo-020.webp"), join(pastaDeFolhas, `${FOLHA_B}.webp`));
process.env.GARIMPO_FOLHAS = pastaDeFolhas;
try {
  await comNavegador(async (ferramentas) => {
    await comColeta(ferramentas);
    await anuncioReunido(ferramentas);
    await semColeta(ferramentas);
    await coletaIncompleta(ferramentas);
    await bancoMudo(ferramentas);
  });
  console.log("Banco: tudo certo.");
} finally {
  rmSync(pastaDeFolhas, { recursive: true, force: true });
}
