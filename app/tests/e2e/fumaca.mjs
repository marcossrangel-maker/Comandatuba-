/**
 * Fumaça do Explorar completo: folha de filtros, aplicar, salvar busca, coração, recarga, detalhe e volta.
 * Roda nos modos web e artefato simulado, claro e escuro, em 390x844 e em 1280x800. Falha com qualquer
 * erro de console ou pedido.
 * Rodar: node app/tests/e2e/fumaca.mjs        (imagens em app/tests/saida/)
 */
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const TEM_MAPA = existsSync(fileURLToPath(new URL("../../js/telas/explorar-mapa.js", import.meta.url)));

const rolagemDe = (p) => p.evaluate(() => document.getElementById("principal").scrollTop);
const cartoes = (p) => p.locator(t("cartao")).count();
const numeroEm = (texto) => Number((texto.match(/\d+/) ?? ["0"])[0]);

/** A contagem escrita, a quantidade de cartões e o número esperado precisam ser o mesmo. */
async function conferirContagem(pagina, esperado, onde) {
  await pagina.waitForFunction(
    ([seletor, n]) => document.querySelectorAll(seletor).length === n,
    [t("cartao"), esperado],
    { timeout: 5000 },
  );
  assert.equal(numeroEm(await pagina.locator(t("contagem-resultados")).innerText()), esperado, onde);
}

async function conferirTela(pagina, onde) {
  const achados = await pagina.evaluate(() => {
    const folha = [...document.querySelectorAll(".folha-corpo")].pop();
    const area = folha ?? document.getElementById("principal");
    const raiz = folha ? folha.closest(".folha") : document.querySelector(".casca");
    const pequenos = [];
    for (const el of raiz.querySelectorAll("button, a[href], input")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || el.classList.contains("cartao-link")) continue;
      // Chips ampliam a área de toque com ::before (3 px acima e abaixo).
      const extra = el.classList.contains("chip") ? 6 : el.closest(".segmentado-compacto") ? 6 : el.matches("input") ? 2 : 0;
      if (r.height + extra < 43.5 || r.width < 40) pequenos.push(`${el.className || el.tagName} ${r.width}x${r.height}`);
    }
    return { sobra: area.scrollWidth - area.clientWidth, pequenos };
  });
  assert.ok(achados.sobra <= 0, `${onde}: conteúdo ${achados.sobra}px mais largo que a tela`);
  assert.deepEqual(achados.pequenos, [], `${onde}: alvos de toque pequenos`);
}

async function percorrer({ abrir }, modo, tema) {
  const nome = `fumaca-${modo}-${tema === "dark" ? "escuro" : "claro"}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema });
  await pagina.waitForSelector('.vinheta[data-desenhada="sim"]');
  const total = await cartoes(pagina);
  await conferirContagem(pagina, total, `${nome}: início`);
  assert.ok(total >= 8, `${nome}: poucos cartões para testar (${total})`);
  assert.equal(await pagina.locator(t("salvar-esta-busca")).count(), 0, "sem filtro não há o que salvar");
  await conferirTela(pagina, `${nome}, Explorar`);
  await foto(`${nome}-1-explorar`);

  // Folha de filtros: tipos e preço máximo, com a contagem ao vivo no botão.
  await pagina.locator(t("pilula-busca")).click();
  await pagina.waitForSelector(t("folha-filtros"));
  const aplicar = pagina.locator(t("aplicar-filtros"));
  assert.equal(numeroEm(await aplicar.innerText()), total);
  assert.equal(await pagina.locator(t("limpar-tudo")).isDisabled(), true);
  await foto(`${nome}-2-filtros`);
  await pagina.locator(t("tipo-sitio")).click();
  await pagina.locator(t("tipo-chacara")).click();
  await pagina.locator(t("preco-max")).fill("900000");
  assert.equal(await pagina.locator(t("preco-max")).inputValue(), "900.000");
  await conferirTela(pagina, `${nome}, filtros`);
  await pagina.locator(t("preco-max")).scrollIntoViewIfNeeded();
  await foto(`${nome}-3-filtros-preco`);
  const previsto = numeroEm(await aplicar.innerText());
  assert.ok(previsto > 0 && previsto < total, `${nome}: o filtro deveria reduzir ${total}, deu ${previsto}`);
  assert.equal(await cartoes(pagina), total, "a lista só muda ao aplicar");
  await aplicar.click();
  await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
  await conferirContagem(pagina, previsto, `${nome}: filtro aplicado`);
  assert.equal(numeroEm(await pagina.locator(t("criterios-ativos")).innerText()), 2);

  // Salvar a busca.
  await pagina.locator(t("salvar-esta-busca")).click();
  await pagina.waitForSelector(t("folha-salvar-busca"));
  assert.match(await pagina.locator(t("nome-busca")).inputValue(), /Sítios/);
  await conferirTela(pagina, `${nome}, salvar busca`);
  await foto(`${nome}-4-salvar`);
  await pagina.locator(t("nome-busca")).fill("Perto da família");
  await pagina.locator(t("confirmar-salvar-busca")).click();
  await pagina.waitForSelector(t("folha-salvar-busca"), { state: "detached" });
  const salva = pagina.locator(t("busca-salva"));
  assert.equal(await salva.innerText(), "Perto da família");
  assert.equal(await salva.getAttribute("aria-pressed"), "true");
  assert.equal(await pagina.locator(t("salvar-esta-busca")).count(), 0);

  // Coração.
  const coracao = pagina.locator(t("coracao")).first();
  const idSalvo = await pagina.locator(t("cartao")).first().getAttribute("data-id");
  await coracao.click();
  assert.equal(await coracao.getAttribute("aria-pressed"), "true");
  await foto(`${nome}-5-aplicado`);

  // Recarga: coração, busca salva e filtro em uso continuam.
  await pagina.waitForTimeout(900);
  await pagina.reload();
  await pagina.waitForSelector(`${t("cartao")}[data-id="${idSalvo}"] ${t("coracao")}[aria-pressed="true"]`);
  await pagina.waitForSelector(`${t("busca-salva")}[aria-pressed="true"]`);
  await conferirContagem(pagina, previsto, `${nome}: depois de recarregar`);

  // Tocar na busca ativa volta a mostrar tudo; tocar de novo aplica.
  await pagina.locator(t("busca-salva")).click();
  await conferirContagem(pagina, total, `${nome}: busca desligada`);
  await pagina.locator(t("busca-salva")).click();
  await conferirContagem(pagina, previsto, `${nome}: busca religada`);
  await pagina.locator(t("busca-salva")).click();

  // Categoria troca só o tipo.
  await pagina.locator(t("categoria-sitios")).click();
  assert.equal(await pagina.locator(t("categoria-sitios")).getAttribute("aria-pressed"), "true");
  const sitios = await cartoes(pagina);
  assert.ok(sitios > 0 && sitios < total);
  for (const titulo of await pagina.locator(t("cartao-link")).allInnerTexts()) assert.match(titulo, /^Sítio/);
  await pagina.locator(t("categoria-todos")).click();
  await conferirContagem(pagina, total, `${nome}: todos`);

  // Ordenação.
  await pagina.locator(t("ordenar")).click();
  await pagina.waitForSelector(t("folha-ordenar"));
  await conferirTela(pagina, `${nome}, ordenar`);
  await foto(`${nome}-6-ordenar`);
  await pagina.locator(t("ordem-preco_asc")).click();
  await pagina.waitForSelector(t("folha-ordenar"), { state: "detached" });
  assert.match(await pagina.locator(t("ordenar")).innerText(), /Menor preço/);

  // Mapa: enquanto o módulo não existe, o navegador registra o arquivo ausente. Só essa falha é tolerada.
  const antesDoMapa = problemas.length;
  await pagina.locator(`${t("visao")} [data-valor="mapa"]`).click();
  if (TEM_MAPA) {
    await pagina.waitForFunction((s) => document.querySelectorAll(s).length === 0, t("cartao"));
  } else {
    await pagina.waitForSelector(t("mapa-em-construcao"));
    const doMapa = problemas.splice(antesDoMapa);
    assert.ok(
      doMapa.every((p) => p.includes("explorar-mapa.js") || /console error: Failed to load resource.*404/.test(p)),
      `${nome}: ${doMapa.join(" | ")}`,
    );
  }
  await pagina.locator(`${t("visao")} [data-valor="lista"]`).click();
  await pagina.waitForSelector(t("cartao"));

  // Detalhe e volta ao mesmo ponto.
  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 1300));
  await pagina.waitForTimeout(100);
  const antes = await rolagemDe(pagina);
  assert.ok(antes > 1000, `${nome}: a lista não rolou`);
  await foto(`${nome}-7-rolada`);
  const visivel = await pagina.evaluate((s) => {
    const meio = innerHeight / 2;
    const i = [...document.querySelectorAll(s)].findIndex((c) => {
      const r = c.getBoundingClientRect();
      return r.top <= meio && r.bottom >= meio;
    });
    return i;
  }, t("cartao"));
  const cartao = pagina.locator(t("cartao")).nth(Math.max(visivel, 0));
  const id = await cartao.getAttribute("data-id");
  // Toque no corpo do cartão, longe do título: o cartão inteiro é o link.
  const caixa = await cartao.boundingBox();
  await pagina.mouse.click(caixa.x + caixa.width / 2, 844 / 2);
  await pagina.waitForSelector(t("tela-detalhe"));
  assert.equal(await pagina.evaluate(() => location.hash), `#imovel-${id}`);
  await pagina.locator(t("voltar")).click();
  await pagina.waitForSelector(t("cartao"));
  await pagina.waitForTimeout(200);
  assert.ok(Math.abs((await rolagemDe(pagina)) - antes) <= 2, `${nome}: a rolagem não voltou`);

  // Trocar a categoria no meio da lista leva ao começo dos resultados, com a busca ainda fixa no alto.
  await pagina.locator(t("categoria-sitios")).click();
  await conferirContagem(pagina, sitios, `${nome}: categoria com a lista rolada`);
  assert.ok((await rolagemDe(pagina)) < 200, `${nome}: a lista filtrada deveria abrir no começo`);

  if (modo === "artefato") {
    assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), [], "uso proibido do banco");
  }
  assert.deepEqual(problemas, [], `${nome}: erros de console ou pedidos com falha`);
  await fechar();
  console.log(`ok: ${nome} (${total} imóveis, ${previsto} com filtro)`);
}

/** Todos os campos da folha de filtros chegam ao filtro em uso, e a lista vazia tem saída. */
async function todosOsCampos({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: { width: 360, height: 740 } });
  await pagina.waitForSelector(t("cartao"));
  const total = await cartoes(pagina);
  await pagina.locator(t("pilula-busca")).click();
  const seg = (grupo, valor) => pagina.locator(`${t(grupo)} [data-valor="${valor}"]`);
  const chip = (texto) => pagina.locator(".filtros .chip", { hasText: new RegExp(`^\\s*${texto}\\s*$`) });

  // Municípios pelo teclado, sem acento; Esc fecha só as sugestões.
  const municipio = pagina.locator(t("campo-municipio"));
  await municipio.fill("sao luis do par");
  await pagina.waitForSelector(t("opcao-municipio"));
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("opcao-municipio"), { state: "detached" });
  assert.equal(await pagina.locator(t("folha-filtros")).count(), 1, "Esc não pode fechar a folha junto");
  await pagina.keyboard.press("ArrowDown");
  await pagina.keyboard.press("Enter");
  assert.match(await pagina.locator(t("municipio-escolhido")).innerText(), /São Luiz? do Paraitinga/);
  await municipio.fill("cam");
  await pagina.waitForSelector(t("opcao-municipio"));
  await foto("fumaca-360-municipios");
  // Tocar em algo abaixo da lista aberta não pode perder o toque quando ela fecha.
  await chip("Campinas").click();
  assert.equal(await chip("Campinas").getAttribute("aria-pressed"), "true", "toque perdido ao fechar as sugestões");
  await municipio.fill("");
  await seg("distancia", 200).click();
  await pagina.locator(t("preco-min")).fill("2000000");
  await pagina.locator(t("preco-ate-1000000")).click();
  await pagina.waitForSelector("text=O preço mínimo está acima do máximo.");
  await pagina.locator(t("preco-min")).fill("50000");
  await pagina.locator(t("area-min")).fill("0,5");
  await pagina.locator(t("area-max")).fill("1.500");
  await pagina.locator(t("modalidade-judicial")).click();
  await seg("prazo", 60).click();
  await seg("desagio", 20).click();
  await pagina.locator(".filtros .chip", { hasText: "Só desocupados" }).click();
  await pagina.locator(".filtros .chip", { hasText: "Com construção" }).click();
  await seg("nota", 50).click();
  await pagina.locator(t("ver-sinais")).click();
  await pagina.locator(t("sinal-recurso_pendente")).click();
  await foto("fumaca-360-sinais");
  await pagina.locator(t("ver-sinais")).click();
  assert.equal(await pagina.locator(t("sinal-recurso_pendente")).count(), 1, "sinal escolhido some ao recolher");
  await pagina.locator(t("termo-inclui")).fill("nascente, pomar");
  await pagina.waitForFunction((s) => document.querySelector(s).value === "", t("termo-inclui"));
  await pagina.locator(t("termo-exclui")).fill("usufruto");
  // Sem Enter: aplicar direto precisa levar o termo junto.
  await pagina.locator(t("incluir-incompletos")).click();
  await pagina.locator(t("incluir-encerrados")).click();
  await conferirTela(pagina, "360, filtros completos");
  await foto("fumaca-360-filtros-fim");
  await pagina.locator(t("aplicar-filtros")).click();
  await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
  await pagina.waitForTimeout(300);
  await pagina.locator(t("pilula-busca")).click();
  assert.equal(await pagina.locator(t("termo-inclui")).inputValue(), "");
  await pagina.locator(t("folha-fechar")).click();

  const guardado = await pagina.evaluate(() => {
    for (const chave of Object.keys(localStorage)) {
      const v = JSON.parse(localStorage.getItem(chave));
      if (v && v.filtro) return v.filtro;
    }
    return null;
  });
  assert.equal(guardado.municipios.length, 1);
  assert.deepEqual({ ...guardado, municipios: [] }, {
    tipos: [],
    modalidades: ["judicial"],
    preco_min: 50000,
    preco_max: 1000000,
    area_min_ha: 0.5,
    area_max_ha: 1500,
    dist_max_km: 200,
    mesorregioes: ["Campinas"],
    municipios: [],
    desagio_min_pct: 20,
    dias_ate_leilao_max: 60,
    ocupacao: "desocupado",
    com_construcao: true,
    nota_min: 50,
    excluir_sinais: ["recurso_pendente"],
    texto_inclui: ["nascente", "pomar"],
    texto_exclui: ["usufruto"],
    incluir_incompletos: false,
    incluir_encerrados: true,
  });

  // Lista vazia: cada saída oferecida traz exatamente o que promete.
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("limpar-tudo")).click();
  await pagina.locator(t("tipo-haras")).click();
  await pagina.locator(t("preco-ate-300000")).click();
  assert.equal(await pagina.locator(t("aplicar-filtros")).innerText(), "Nenhum imóvel");
  await pagina.locator(t("aplicar-filtros")).click();
  await pagina.waitForSelector(t("estado-vazio-acao"));
  await foto("fumaca-360-vazio");
  const saida = pagina.locator(t("saida")).first();
  const promessa = numeroEm((await saida.innerText()).split("(").pop());
  await saida.click();
  await conferirContagem(pagina, promessa, "saída da lista vazia");
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("limpar-tudo")).click();
  await pagina.locator(t("aplicar-filtros")).click();
  await conferirContagem(pagina, total, "limpar tudo");
  assert.deepEqual(problemas, [], "filtros completos: erros de console");
  await fechar();
  console.log("ok: todos os campos do filtro e lista vazia");
}

async function telaLarga({ abrir }) {
  for (const tema of ["light", "dark"]) {
    const nome = `fumaca-1280-${tema === "dark" ? "escuro" : "claro"}`;
    const { pagina, problemas, foto, fechar } = await abrir({ tema, tela: { width: 1280, height: 800 } });
    await pagina.waitForSelector('.vinheta[data-desenhada="sim"]');
    const total = await cartoes(pagina);
    await conferirTela(pagina, nome);
    await foto(`${nome}-explorar`);
    await pagina.locator(t("pilula-busca")).click();
    await pagina.locator(t("tipo-sitio")).click();
    const previsto = numeroEm(await pagina.locator(t("aplicar-filtros")).innerText());
    await foto(`${nome}-filtros`);
    await pagina.locator(t("salvar-busca-filtros")).click();
    await pagina.locator(t("confirmar-salvar-busca")).click();
    await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
    await conferirContagem(pagina, previsto, `${nome}: salvar pela folha também aplica`);
    assert.ok(previsto < total);
    assert.equal(await pagina.locator(t("busca-salva")).count(), 1);
    await foto(`${nome}-salva`);
    assert.deepEqual(problemas, [], nome);
    await fechar();
    console.log(`ok: ${nome}`);
  }
}

await comNavegador(async (ferramentas) => {
  await percorrer(ferramentas, "web", "light");
  await percorrer(ferramentas, "web", "dark");
  await percorrer(ferramentas, "artefato", "light");
  await percorrer(ferramentas, "artefato", "dark");
  await todosOsCampos(ferramentas);
  await telaLarga(ferramentas);
});
console.log("Explorar: tudo certo.");
