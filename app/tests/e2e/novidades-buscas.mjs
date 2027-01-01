/**
 * Novidades e Buscas salvas no navegador: primeiro uso, criar, editar, duplicar, renomear, excluir, chaves,
 * seções das novidades, relatório, "marcar tudo como visto", vazio e erro. Modos web e artefato, claro e
 * escuro, 360 e 1280 px.
 * Rodar: node app/tests/e2e/novidades-buscas.mjs        (imagens em app/tests/saida/nb-*.png)
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const RELATORIO = JSON.parse(readFileSync(new URL("../dados/relatorio-exemplo.json", import.meta.url), "utf8"));
const C360 = { width: 360, height: 780 };
const DESKTOP = { width: 1280, height: 860 };

const naRota = (p, hash) => p.waitForFunction((h) => location.hash === h, hash);
const numeroEm = (texto) => Number((texto.match(/\d+/) ?? ["0"])[0]);
const semFolha = (p) => p.waitForFunction(() => !document.querySelector(".folha-camada"));

/** A folha recebe o foco alguns milissegundos após abrir: Esc e digitação só valem depois disso. */
async function folhaPronta(p) {
  await p.waitForFunction(() => [...document.querySelectorAll(".folha")].pop()?.contains(document.activeElement));
  await p.waitForTimeout(60);
}

async function esc(p) {
  await folhaPronta(p);
  await p.keyboard.press("Escape");
}

async function conferirTela(pagina, onde) {
  const r = await pagina.evaluate(() => {
    const folha = [...document.querySelectorAll(".folha-corpo")].pop();
    const area = folha ?? document.getElementById("principal");
    const raiz = folha ? folha.closest(".folha") : area;
    const pequenos = [];
    const cortados = [];
    for (const el of raiz.querySelectorAll("button, a[href], input")) {
      const c = el.getBoundingClientRect();
      if (c.width === 0) continue;
      // O link do título cobre a linha inteira com ::after; links dentro do relatório são texto corrido.
      if (el.closest(".novidades-linha-titulo, .md, .termo")) continue;
      const extra = el.classList.contains("chip") ? 6 : el.matches("input") ? 2 : 0;
      if (c.height + extra < 43.5 || c.width < 40) pequenos.push(`${el.className || el.tagName} ${c.width}x${c.height}`);
      if (el.scrollWidth > el.clientWidth + 1 && !el.matches("input")) cortados.push(el.textContent.trim().slice(0, 40));
    }
    const h1 = document.querySelectorAll("#principal h1").length;
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    return { sobra: area.scrollWidth - area.clientWidth, pequenos, cortados, h1, repetidos: ids.filter((id, i) => ids.indexOf(id) !== i) };
  });
  assert.ok(r.sobra <= 0, `${onde}: ${r.sobra}px de rolagem horizontal`);
  assert.deepEqual(r.pequenos, [], `${onde}: alvos pequenos`);
  assert.deepEqual(r.cortados, [], `${onde}: botões com texto cortado`);
  assert.equal(r.h1, 1, `${onde}: um h1 por tela`);
  assert.deepEqual(r.repetidos, [], `${onde}: ids repetidos`);
}

/** Grava documentos no banco do modo em teste e recarrega para o app ler. */
async function semear(pagina, modo, documentos) {
  await pagina.waitForTimeout(400);
  await pagina.evaluate(
    ([m, docs]) => {
      for (const [caminho, dados] of Object.entries(docs)) {
        if (m === "artefato") window.__falso.definir(caminho, dados);
        else localStorage.setItem(`garimpo:${caminho}`, JSON.stringify(dados));
      }
    },
    [modo, documentos],
  );
  await pagina.reload();
}

const item = (id, extra = {}) => ({
  id,
  etapa: "interesse",
  lance_max: null,
  notas: "",
  adicionado_em: "2026-12-20T10:00:00-03:00",
  atualizado_em: "2026-12-20T10:00:00-03:00",
  resumo: {},
  checklist: {},
  ...extra,
});

const busca = (id, nome, extra = {}) => ({
  id,
  nome,
  ativo: true,
  notificar: true,
  tipos: [],
  criada_em: `2026-12-2${id.slice(1)}T10:00:00-03:00`,
  ...extra,
});

/* ------------------------------------------------------------------ Buscas */

async function fluxoBuscas({ abrir }, { modo, tema, tela, nome }) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela, hash: "#buscas" });
  const cartao = (texto) => pagina.locator(t("busca")).filter({ has: pagina.locator("h2", { hasText: texto }) });

  // Primeiro uso: três sugestões, nada gravado antes do toque.
  await pagina.waitForSelector(t("buscas-vazio"));
  assert.equal(await pagina.locator(`${t("sugestoes")} li`).count(), 3);
  assert.equal(await pagina.locator(t("busca")).count(), 0);
  await conferirTela(pagina, `${nome}: primeiro uso`);
  await foto(`nb-${nome}-1-primeiro-uso`);

  await pagina.locator(`${t("sugestao-perto")} button`).click();
  await cartao("Casa de campo perto de São Paulo").waitFor();
  assert.equal(await pagina.locator(`${t("sugestoes")} li`).count(), 2, "as outras sugestões continuam");
  await pagina.locator(`${t("sugestao-sitios")} button`).click();
  await cartao("Sítios até R$ 800 mil").waitFor();
  assert.equal(await cartao("Casa de campo").locator(t("chave-ativa")).getAttribute("aria-checked"), "true");
  assert.ok(numeroEm(await cartao("Casa de campo").locator(t("ver-busca")).innerText()) > 0);
  assert.ok((await cartao("Casa de campo").locator(t("busca-novos")).count()) === 1);
  if (tela.width >= 1080) {
    // Tela larga: duas buscas e "Nova busca" lado a lado, na mesma linha da grade.
    const topos = await pagina.locator(`${t("busca")}, ${t("nova-busca")}`).evaluateAll((l) => l.map((e) => Math.round(e.getBoundingClientRect().top)));
    assert.deepEqual(new Set(topos).size, 1, `${nome}: grade ${topos}`);
  }
  await conferirTela(pagina, `${nome}: com buscas`);
  await foto(`nb-${nome}-2-lista`, { fullPage: false });

  // Chaves: desativar desliga o aviso na tela, sem perder a escolha; religar devolve.
  const sitios = cartao("Sítios até");
  await sitios.locator(t("chave-ativa")).click();
  assert.equal(await sitios.locator(t("chave-ativa")).getAttribute("aria-checked"), "false");
  assert.equal(await sitios.locator(t("chave-avisar")).isDisabled(), true);
  await conferirTela(pagina, `${nome}: busca desativada`);
  await sitios.locator(t("chave-ativa")).click();
  assert.equal(await sitios.locator(t("chave-avisar")).getAttribute("aria-checked"), "true");
  await sitios.locator(t("chave-avisar")).click();
  assert.equal(await sitios.locator(t("chave-avisar")).getAttribute("aria-checked"), "false");

  // Editar e desistir: nada muda.
  const criterios = sitios.locator(t("busca-criterios"));
  const antes = await criterios.innerText();
  await sitios.locator(t("editar-busca")).click();
  await pagina.waitForSelector(t("folha-filtros"));
  assert.equal(await pagina.locator(t("preco-max")).inputValue(), "800.000", "a folha abre com os critérios da busca");
  await pagina.locator(t("tipo-chacara")).click();
  await esc(pagina);
  await semFolha(pagina);
  await pagina.waitForTimeout(400);
  assert.equal(await criterios.innerText(), antes);
  assert.equal(await pagina.evaluate(() => location.hash), "#buscas");

  // Editar e aplicar: pergunta se atualiza; fechar sem escolher preserva e permite retomar.
  const alterar = async () => {
    await sitios.locator(t("editar-busca")).click();
    await pagina.waitForSelector(t("folha-filtros"));
    await pagina.locator(t("tipo-chacara")).click();
    await pagina.locator(t("aplicar-filtros")).click();
    await pagina.waitForSelector(t("folha-buscas-confirmar"));
  };
  await alterar();
  await conferirTela(pagina, `${nome}: confirmar`);
  await foto(`nb-${nome}-3-confirmar`);
  await esc(pagina);
  await semFolha(pagina);
  assert.equal(await criterios.innerText(), antes);
  await pagina.locator(t("aviso-acao"), { hasText: "Retomar" }).click();
  await pagina.locator(t("confirmar-atualizar")).click();
  await naRota(pagina, "#explorar");
  await pagina.waitForSelector(`${t("busca-salva")}[aria-pressed="true"]`);
  await pagina.waitForTimeout(500);
  assert.equal(await pagina.evaluate(() => location.hash), "#explorar", "a troca de tela não é desfeita");
  await pagina.evaluate(() => (location.hash = "#buscas"));
  await pagina.waitForSelector(t("busca"));
  assert.match(await criterios.innerText(), /chácaras/);

  // Editar e salvar pela própria folha de filtros: grava nesta busca, sem perguntar o nome.
  await sitios.locator(t("editar-busca")).click();
  await pagina.locator(t("tipo-haras")).click();
  await pagina.locator(t("salvar-alteracoes")).click();
  await semFolha(pagina);
  await pagina.waitForTimeout(400);
  assert.equal(await pagina.evaluate(() => location.hash), "#buscas");
  assert.match(await criterios.innerText(), /haras/i);
  assert.equal(await pagina.locator(t("busca")).count(), 2, "atualiza, não cria outra");

  // Duplicar, renomear e excluir com desfazer.
  await sitios.locator(t("mais-busca")).click();
  await pagina.waitForSelector(t("folha-buscas-mais"));
  await conferirTela(pagina, `${nome}: opções`);
  await foto(`nb-${nome}-4-opcoes`);
  await pagina.locator(t("duplicar")).click();
  await cartao("(cópia)").waitFor();
  assert.equal(await cartao("(cópia)").locator(t("chave-avisar")).getAttribute("aria-checked"), "false", "copia as chaves");
  // Pelo teclado: "Mais", "Renomear" e salvar. As duas folhas fecham de uma vez.
  await cartao("(cópia)").locator(t("mais-busca")).focus();
  await pagina.keyboard.press("Enter");
  await pagina.waitForSelector(t("folha-buscas-mais"));
  await folhaPronta(pagina);
  await pagina.locator(t("renomear")).focus();
  await pagina.keyboard.press("Enter");
  await pagina.waitForSelector(t("folha-buscas-renomear"));
  await folhaPronta(pagina);
  await pagina.locator(t("novo-nome")).fill("Casa de campo perto de São Paulo");
  await pagina.locator(t("confirmar-renomear")).click();
  await pagina.locator(t("folha-buscas-renomear")).getByText("Já existe uma busca com este nome.").waitFor();
  await foto(`nb-${nome}-5-renomear`);
  await pagina.locator(t("novo-nome")).fill("Haras e sítios da família");
  await pagina.locator(t("confirmar-renomear")).focus();
  await pagina.keyboard.press("Enter");
  await semFolha(pagina);
  const familia = cartao("Haras e sítios da família");
  await familia.waitFor();
  // O foco volta para o botão "Mais" da mesma busca, que abriu tudo: a folha de cima, cujo botão de origem
  // sumiu com a de baixo, não pode mandá-lo antes para a área principal.
  await pagina.waitForTimeout(200);
  const ondeFicou = await pagina.evaluate(() => {
    const ativo = document.activeElement;
    return { controle: ativo?.dataset?.teste ?? ativo?.id ?? ativo?.tagName, busca: ativo?.closest('[data-teste="busca"]')?.querySelector("h2")?.textContent.trim() ?? null };
  });
  assert.deepEqual(ondeFicou, { controle: "mais-busca", busca: "Haras e sítios da família" }, `${nome}: depois de renomear pelo teclado, o foco não voltou ao botão "Mais" da busca`);
  await familia.locator(t("mais-busca")).click();
  await pagina.locator(t("excluir")).click();
  await conferirTela(pagina, `${nome}: excluir`);
  await foto(`nb-${nome}-6-excluir`);
  await pagina.locator(t("confirmar-excluir")).click();
  await familia.waitFor({ state: "detached" });
  await pagina.locator(t("aviso-acao"), { hasText: "Desfazer" }).click();
  await familia.waitFor();

  // Tudo gravado: sobrevive à recarga.
  await pagina.waitForTimeout(1200);
  await pagina.reload();
  await familia.waitFor();
  assert.equal(await pagina.locator(t("busca")).count(), 3);

  // Nova busca: cancelar volta ao que era; aplicar vai para Explorar.
  await pagina.locator(t("nova-busca")).click();
  await pagina.waitForSelector(t("folha-filtros"));
  await pagina.locator(t("tipo-gleba")).click();
  await pagina.locator(t("aplicar-filtros")).click();
  await naRota(pagina, "#explorar");
  await pagina.waitForSelector(t("salvar-esta-busca"));

  // Aplicar uma busca salva: a mesma quantidade aparece no Explorar.
  await pagina.evaluate(() => (location.hash = "#buscas"));
  const botao = cartao("Casa de campo").locator(t("ver-busca"));
  const esperado = numeroEm(await botao.innerText());
  await botao.click();
  await naRota(pagina, "#explorar");
  await pagina.waitForFunction(([s, n]) => document.querySelectorAll(s).length === n, [t("cartao"), esperado]);

  if (modo === "artefato") assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, [], nome);
  await fechar();
}

/* ------------------------------------------------------------------ Novidades */

async function fluxoNovidades({ abrir }, { modo, tema, tela, nome }) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela, hash: "#novidades" });

  // Primeiro uso: sem busca, sem catálogo, sem relatório.
  await pagina.waitForSelector(t("contadores"));
  assert.match(await pagina.locator(t("desde")).innerText(), /7 dias/);
  assert.match(await pagina.locator(t("secao-novos")).locator("..").locator("..").innerText(), /Nenhuma busca ativa/);
  assert.equal(await pagina.locator(t("mudanca")).count(), 0);
  assert.match(await pagina.locator(t("contador-proximos")).innerText(), /acompanhados com leilão em 14\sdias/);
  assert.match(await pagina.locator(t("sem-acompanhados")).innerText(), /^Você ainda não acompanha nenhum imóvel\.$/, "sem relatório não há número geral");
  assert.match(await pagina.locator(t("tela-novidades")).innerText(), /A atualização automática roda todo dia, por volta das 6h20 \(horário de Brasília\), e grava um aqui às segundas e quintas\./);
  await conferirTela(pagina, `${nome}: vazio`);
  await foto(`nb-${nome}-1-vazio`);

  await semear(pagina, modo, {
    "buscas/b1": busca("b1", "Casa de campo perto de São Paulo", { tipos: ["sitio", "chacara"], dist_max_km: 100 }),
    "buscas/b2": busca("b2", "Fazendas grandes", { tipos: ["fazenda"], area_min_ha: 200 }),
    "catalogo/demo-004": item("demo-004", { etapa: "analise" }),
    "catalogo/demo-001": item("demo-001", { lance_max: 800000, etapa: "aprovado" }),
    "catalogo/demo-007": item("demo-007"),
    "catalogo/demo-012": item("demo-012"),
    "relatorios/2026-12-29": { ...RELATORIO, exemplo: false },
    "relatorios/2026-12-25": { gerado_em: "2026-12-25T07:40:00-03:00", texto: "# Relatório\n\nTexto <b>cru</b>.", resumo: { novos_nas_buscas: 1 } },
    "config/app": { visto_ate: "2026-12-27T12:00:00-03:00" },
  });
  await pagina.waitForSelector(t("grupo-busca"));
  await pagina.waitForSelector(t("relatorio"));
  assert.match(await pagina.locator(t("desde")).innerText(), /27\/12 às 12h/);
  const contador = async (id) => numeroEm(await pagina.locator(t(`contador-${id}`)).innerText());
  assert.equal(await contador("proximos"), 3);
  assert.equal(await contador("mudancas"), 1);
  const novos = await contador("novos");
  assert.ok(novos >= 2, `poucos novos: ${novos}`);
  assert.equal(await pagina.locator(t("grupo-busca")).count(), 1);
  assert.match(await pagina.locator(`section${t("secao-novos")}`).innerText(), /Sem novidade em: Fazendas grandes/);
  const proximos = pagina.locator(`section${t("secao-proximos")} ${t("linha-imovel")}`);
  assert.deepEqual(await proximos.evaluateAll((l) => l.map((e) => e.dataset.id)), ["demo-004", "demo-001", "demo-007"]);
  assert.equal(await pagina.locator(t("sem-acompanhados")).count(), 0);
  assert.match(await proximos.nth(0).locator(t("pendencias")).innerText(), /Sem lance máximo, checklist 0 de \d+/);
  assert.match((await proximos.locator(t("pendencias")).allInnerTexts()).join("\n"), /checklist \d+ de \d+, [a-zç]/, "pontos de atenção pelo nome");
  assert.equal(await proximos.locator(t("selos-de-alerta")).count(), 0, "a etiqueta não repete a linha");
  assert.match(await proximos.nth(1).innerText(), /Meu máximo/);
  const mudancas = pagina.locator(t("mudanca"));
  assert.match(await mudancas.nth(0).innerText(), /Preço caiu 60%/);
  assert.equal(await mudancas.count(), 3);
  assert.deepEqual(await pagina.locator(t("relatorio")).evaluateAll((l) => l.map((e) => e.dataset.id)), ["2026-12-29", "2026-12-25"]);
  await conferirTela(pagina, `${nome}: cheia`);
  await foto(`nb-${nome}-2-cheia`);

  // O contador leva à seção.
  await pagina.locator(t("contador-mudancas")).click();
  await pagina.waitForTimeout(700);
  assert.equal(await pagina.evaluate(() => document.activeElement?.id), "secao-mudancas");
  await foto(`nb-${nome}-3-mudancas`);
  assert.equal(await pagina.evaluate(() => location.hash), "#novidades");

  // Relatório em folha: Markdown sem HTML e sem repetir o título.
  const naoLidos = pagina.locator(t("relatorio-nao-lido"));
  assert.deepEqual(await naoLidos.allInnerTexts(), ["Não lido"], "só o de depois da última visita");
  await pagina.locator(t("relatorio")).nth(0).click();
  await pagina.waitForSelector(`${t("texto-relatorio")} .md`);
  assert.match(await pagina.locator(t("relatorio-retrato")).innerText(), /^Retrato de \d\d\/\d\d às \d+h\d*: os números são daquele momento e podem ter mudado\.$/);
  assert.equal(await pagina.locator(`${t("texto-relatorio")} a[href^="https://"][rel*="noopener"]`).count() > 5, true);
  // O resumo fica aberto; as outras seções abrem ao toque.
  const secoes = pagina.locator(t("secao-relatorio"));
  assert.match(await secoes.first().innerText(), /^Resumo/);
  const recolhidas = pagina.locator(`details${t("secao-relatorio")}`);
  assert.ok((await recolhidas.count()) > 0);
  assert.equal(await pagina.locator(`details${t("secao-relatorio")}[open]`).count(), 0);
  assert.match(await recolhidas.first().locator("summary").innerText(), /\d+ ite(m|ns)/);
  await recolhidas.first().locator("summary").click();
  assert.ok(await recolhidas.first().locator(".md").isVisible());
  await conferirTela(pagina, `${nome}: relatório`);
  await foto(`nb-${nome}-4-relatorio`);
  await pagina.locator(t("folha-fechar")).click();
  await semFolha(pagina);
  assert.equal(await naoLidos.count(), 0, "aberto deixa de ser não lido");
  await pagina.locator(t("relatorio")).nth(1).click();
  assert.match(await pagina.locator(t("texto-relatorio")).innerText(), /Texto <b>cru<\/b>\./);
  await esc(pagina);
  await semFolha(pagina);

  // Outros novos, fora das buscas; a linha leva ao detalhe e voltar devolve a tela.
  await pagina.locator(t("novos-fora")).click();
  await pagina.waitForSelector(t("folha-novos"));
  await conferirTela(pagina, `${nome}: outros novos`);
  await foto(`nb-${nome}-5-outros`);
  const linha = pagina.locator(`${t("folha-novos")} ${t("linha-imovel")}`).first();
  const id = await linha.getAttribute("data-id");
  const caixa = await linha.boundingBox();
  await pagina.mouse.click(caixa.x + caixa.width - 20, caixa.y + caixa.height / 2);
  await naRota(pagina, `#imovel-${id}`);
  await semFolha(pagina);
  await pagina.goBack();
  await pagina.waitForSelector(t("contadores"));

  // Marcar tudo como visto zera novidades e a aba; desfazer devolve.
  await pagina.locator(t("marcar-visto")).click();
  await pagina.waitForSelector(t("em-dia"));
  assert.match(await pagina.locator(t("desde")).innerText(), /^Nada mais a ver desde \d\d\/\d\d às /);
  assert.equal(await contador("novos"), 0);
  assert.equal(await contador("mudancas"), 0);
  assert.equal(await contador("proximos"), 3, "leilão próximo não depende da visita");
  assert.equal(await pagina.locator(`${t("aba-novidades")} .aba-ponto`).count(), 0);
  assert.equal(await mudancas.count(), 3, "as mudanças vistas continuam na lista");
  if (tela.width >= 1080) {
    const x = async (id) => (await pagina.locator(`section${t(id)}`).boundingBox()).x;
    assert.ok((await x("secao-proximos")) < (await x("secao-novos")), "sem achados novos, os leilões ficam à esquerda");
  }
  await foto(`nb-${nome}-6-visto`);
  await pagina.locator(t("aviso-acao")).click();
  await pagina.waitForSelector(t("marcar-visto"));
  assert.equal(await contador("novos"), novos);

  if (modo === "artefato") assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, [], nome);
  await fechar();
}

/* ------------------------------------------------------------------ erro e espera */

async function falhas({ abrir }) {
  // Dados fora do ar: as buscas aparecem sem contagem; novidades mostra o erro e segue com os relatórios.
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "web", hash: "#buscas", tela: C360 });
  await pagina.waitForSelector(t("buscas-vazio"));
  await pagina.context().route("**/data/imoveis.json*", (rota) => rota.fulfill({ status: 200, contentType: "application/json", body: "{}" }));
  await semear(pagina, "web", { "buscas/b1": busca("b1", "Sítios", { tipos: ["sitio"] }), "relatorios/2026-12-29": RELATORIO });
  await pagina.waitForSelector(t("buscas-sem-dados"));
  assert.equal(await pagina.locator(t("busca")).count(), 1);
  await conferirTela(pagina, "buscas sem dados");
  await foto("nb-erro-buscas");
  await pagina.evaluate(() => (location.hash = "#novidades"));
  await pagina.waitForSelector(t("erro-dados"));
  assert.equal(await pagina.locator(t("relatorio")).count(), 1);
  await conferirTela(pagina, "novidades com erro");
  await foto("nb-erro-novidades");
  await pagina.context().unroute("**/data/imoveis.json*");
  await pagina.locator(t("estado-vazio-acao")).click();
  await pagina.waitForSelector(t("contadores"));
  assert.deepEqual(problemas, []);
  await fechar();

  // Banco que não responde: espera, sem dizer que não há nada nem oferecer sugestões.
  for (const hash of ["#buscas", "#novidades"]) {
    const mudo = await abrir({ modo: "artefato", hash, tela: C360, parametros: "&db=normal&atraso=3000" });
    await mudo.pagina.waitForSelector(t(hash === "#buscas" ? "buscas-carregando" : "novidades-carregando"));
    assert.equal(await mudo.pagina.locator(t("sugestoes")).count(), 0);
    await mudo.foto(`nb-carregando-${hash.slice(1)}`);
    await mudo.pagina.waitForSelector(t(hash === "#buscas" ? "buscas-vazio" : "contadores"), { timeout: 8000 });
    assert.deepEqual(mudo.problemas, []);
    await mudo.fechar();
  }

  // Somente leitura: a chave volta e o aviso explica.
  const leitura = await abrir({ modo: "artefato", hash: "#buscas", tela: C360, parametros: "&db=somente_leitura" });
  await leitura.pagina.waitForSelector(t("sugestoes"));
  await leitura.pagina.locator(`${t("sugestao-perto")} button`).click();
  await leitura.pagina.waitForSelector(`${t("aviso")}[data-tom="erro"]`);
  await leitura.pagina.waitForFunction((s) => document.querySelectorAll(s).length === 0, t("busca"));
  assert.deepEqual(leitura.problemas, []);
  await leitura.fechar();
}

await comNavegador(async (ferramentas) => {
  const casos = [
    { modo: "web", tema: "light", tela: C360, nome: "web-360-claro" },
    { modo: "artefato", tema: "dark", tela: C360, nome: "artefato-360-escuro" },
    { modo: "artefato", tema: "light", tela: DESKTOP, nome: "artefato-1280-claro" },
    { modo: "web", tema: "dark", tela: DESKTOP, nome: "web-1280-escuro" },
  ];
  for (const caso of casos) {
    await fluxoBuscas(ferramentas, { ...caso, nome: `buscas-${caso.nome}` });
    await fluxoNovidades(ferramentas, { ...caso, nome: `novidades-${caso.nome}` });
    console.log("ok", caso.nome);
  }
  await falhas(ferramentas);
  console.log("novidades-buscas: tudo certo");
});
