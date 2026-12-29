/**
 * Teste de fumaça da casca do app: abre nos modos web e artefato, confere os cartões, passa por todas as
 * abas, abre um imóvel e volta ao mesmo ponto da lista. Falha com qualquer erro de console ou pedido.
 * Rodar: node app/tests/e2e/casca.mjs        (imagens em app/tests/saida/)
 */
import assert from "node:assert/strict";
import { comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const rolagemDe = (pagina) => pagina.evaluate(() => document.getElementById("principal").scrollTop);

async function conferirLargura(pagina, onde) {
  const sobra = await pagina.evaluate(() => {
    const area = document.getElementById("principal");
    return Math.max(area.scrollWidth - area.clientWidth, document.documentElement.scrollWidth - window.innerWidth);
  });
  assert.ok(sobra <= 0, `${onde}: conteúdo ${sobra}px mais largo que a tela`);
}

async function percorrer({ abrir }, modo) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo });
  await pagina.waitForSelector(t("cartao"));
  const total = await pagina.locator(t("cartao")).count();
  assert.ok(total >= 10, `${modo}: esperava ao menos 10 cartões, vieram ${total}`);
  assert.match(await pagina.locator(t("contagem-resultados")).innerText(), new RegExp(`^${total} imóveis$`));
  await pagina.waitForSelector(t("faixa-exemplo"));
  await pagina.waitForSelector('.vinheta[data-desenhada="sim"]');
  assert.equal(await pagina.locator(t("faixa-estado")).count(), 0, `${modo}: faixa de estado inesperada`);
  await conferirLargura(pagina, `${modo}, Explorar`);
  await foto(`casca-${modo}-explorar`);

  // Capa local aparece em todos os ambientes, com a vinheta de encaixe.
  const comCapa = pagina.locator(`${t("cartao")}:has(${t("cartao-foto")})`);
  assert.equal(await comCapa.count(), 2, `${modo}: esperava 2 cartões com capa local`);
  await comCapa.first().scrollIntoViewIfNeeded();
  await pagina.waitForFunction((s) => document.querySelector(s).naturalWidth > 0, t("cartao-foto"));
  assert.equal(await comCapa.first().locator(".vinheta-pequena").count(), 1);
  await comCapa.first().scrollIntoViewIfNeeded();
  await foto(`casca-${modo}-capa`);

  // Coração: marca, grava e continua marcado depois de recarregar.
  const coracao = pagina.locator(t("coracao")).nth(1);
  await coracao.click();
  assert.equal(await coracao.getAttribute("aria-pressed"), "true");
  await pagina.waitForTimeout(900);
  await pagina.reload();
  await pagina.waitForSelector(`${t("coracao")}[aria-pressed="true"]`);
  assert.equal(await pagina.locator(`${t("coracao")}[aria-pressed="true"]`).count(), 1);

  for (const [aba, titulo] of [
    ["catalogo", "Catálogo"],
    ["novidades", "Novidades"],
    ["ajustes", "Ajustes"],
    ["explorar", "Garimpo Rural"],
  ]) {
    await pagina.locator(t(`aba-${aba}`)).click();
    await pagina.waitForSelector(t(`tela-${aba}`));
    assert.equal(await pagina.locator("h1").innerText(), titulo);
    assert.equal(await pagina.locator('.aba[aria-current="page"]').getAttribute("data-teste"), `aba-${aba}`);
    await conferirLargura(pagina, `${modo}, ${titulo}`);
    if (aba === "catalogo") await foto(`casca-${modo}-catalogo`);
  }

  // Detalhe e volta: a lista reaparece no mesmo ponto.
  await pagina.waitForSelector(t("cartao"));
  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 1500));
  const antes = await rolagemDe(pagina);
  assert.ok(antes > 1000, `${modo}: a lista não rolou`);
  const link = pagina.locator(t("cartao-link")).nth(4);
  const tituloDoCartao = await link.innerText();
  await link.evaluate((a) => a.click());
  await pagina.waitForSelector(t("tela-detalhe"));
  assert.equal(await pagina.locator("h1").innerText(), tituloDoCartao);
  assert.equal(await rolagemDe(pagina), 0, `${modo}: o detalhe deveria abrir no alto`);
  assert.equal(await pagina.locator(".abas").isVisible(), false, `${modo}: o detalhe usa a tela inteira`);
  await foto(`casca-${modo}-detalhe`);
  await pagina.locator(t("voltar")).click();
  await pagina.waitForSelector(t("tela-explorar"));
  await pagina.waitForSelector(t("cartao"));
  assert.ok(Math.abs((await rolagemDe(pagina)) - antes) <= 2, `${modo}: a rolagem não voltou ao ponto anterior`);

  // Rotas com id e rotas desconhecidas.
  await pagina.evaluate(() => (location.hash = "#dd-demo-001"));
  await pagina.waitForSelector(t("tela-dd"));
  assert.match(await pagina.locator(t("tela-dd")).innerText(), /Atibaia/);
  await pagina.evaluate(() => (location.hash = "#imovel-nao-existe"));
  await pagina.waitForSelector(t("nao-encontrado"));
  await pagina.evaluate(() => (location.hash = "#buscas"));
  await pagina.waitForSelector(t("tela-buscas"));

  if (modo === "artefato") {
    // Nova versão publicada: a página recarrega e volta para a mesma tela.
    await pagina.evaluate(() => {
      location.hash = "#explorar";
      setTimeout(() => {
        document.getElementById("principal").scrollTop = 900;
        window.__falso.simularNovaVersao();
      }, 300);
    });
    await pagina.waitForTimeout(1500);
    await pagina.waitForSelector(t("cartao"));
    const depois = await rolagemDe(pagina);
    assert.ok(Math.abs(depois - 900) <= 2, `artefato: a recarga de versão perdeu a rolagem (${depois})`);
    const violacoes = await pagina.evaluate(() => window.__falso.violacoes);
    assert.deepEqual(violacoes, [], "artefato: uso proibido do banco");
  }

  assert.deepEqual(problemas, [], `${modo}: erros de console ou pedidos com falha`);
  await fechar();
  console.log(`ok: ${modo} (${total} cartões)`);
}

async function falhasPrevistas({ abrir }) {
  // Dados fora do ar: aviso claro e nova tentativa que funciona.
  const a = await abrir({ modo: "web", hash: "#ajustes" });
  await a.pagina.waitForSelector(t("tela-ajustes"));
  await a.pagina.route("**/data/*.json", (rota) => rota.abort());
  await a.pagina.goto("about:blank");
  await a.pagina.goBack();
  await a.pagina.locator(t("aba-explorar")).click();
  await a.pagina.waitForSelector(t("erro-dados"));
  await a.foto("casca-erro-dados");
  await a.pagina.unroute("**/data/*.json");
  await a.pagina.locator(t("estado-vazio-acao")).click();
  await a.pagina.waitForSelector(t("cartao"));
  await a.fechar();

  // Capa que não carrega: o cartão volta para a vinheta grande.
  const b = await abrir({ modo: "web", hash: "#ajustes" });
  await b.pagina.route("**/data/fotos/*", (rota) => rota.abort());
  await b.pagina.locator(t("aba-explorar")).click();
  await b.pagina.waitForSelector(t("cartao"));
  await b.pagina.evaluate(async () => {
    const area = document.getElementById("principal");
    for (let y = 0; y < area.scrollHeight; y += 700) {
      area.scrollTop = y;
      await new Promise((r) => setTimeout(r, 60));
    }
  });
  await b.pagina.waitForFunction((s) => document.querySelectorAll(s).length === 0, t("cartao-foto"));
  await b.fechar();

  // Sem permissão de escrita no banco: faixa de aviso.
  const c = await abrir({ modo: "artefato", parametros: "&db=somente_leitura" });
  await c.pagina.waitForSelector(t("cartao"));
  await c.pagina.locator(t("coracao")).first().click();
  await c.pagina.waitForSelector(t("faixa-estado"));
  await c.foto("casca-somente-leitura");
  await c.fechar();
  console.log("ok: falhas previstas (dados fora do ar, capa quebrada, somente leitura)");
}

async function aparencias({ abrir }) {
  for (const [nome, opcoes] of [
    ["casca-escuro-explorar", { tema: "dark" }],
    ["casca-360-explorar", { tela: { width: 360, height: 740 } }],
    ["casca-tablet-explorar", { tela: { width: 768, height: 1024 } }],
    ["casca-1280-explorar", { tela: { width: 1280, height: 800 } }],
    ["casca-1000-escuro-explorar", { tela: { width: 1000, height: 760 }, tema: "dark", reduzido: true }],
  ]) {
    const { pagina, problemas, foto, fechar } = await abrir(opcoes);
    await pagina.waitForSelector('.vinheta[data-desenhada="sim"]');
    await conferirLargura(pagina, nome);
    await foto(nome);
    assert.deepEqual(problemas, [], nome);
    await fechar();
  }
  // Primeiro quadro: o esqueleto do próprio HTML, antes de o app iniciar.
  const { pagina, foto, fechar } = await abrir({ hash: "#ajustes" });
  await pagina.route("**/js/main.js", (rota) => rota.abort());
  await pagina.reload();
  await foto("casca-esqueleto");
  assert.match(await pagina.locator("#partida-texto").innerText(), /Não foi possível abrir o app/);
  await fechar();
  console.log("ok: aparências (escuro, 360, 768, 1000, 1280, esqueleto)");
}

await comNavegador(async (ferramentas) => {
  await percorrer(ferramentas, "web");
  await percorrer(ferramentas, "artefato");
  await falhasPrevistas(ferramentas);
  await aparencias(ferramentas);
});
console.log("Casca: tudo certo.");
