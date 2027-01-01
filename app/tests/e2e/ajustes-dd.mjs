/**
 * Ajustes e Análise completa no navegador: modos artefato e web, claro e escuro, 360 e 1280 px, com os
 * estados vazio, pendente, erro, imóvel fora dos dados e cópia/restauração.
 * Rodar: node app/tests/e2e/ajustes-dd.mjs        (imagens em app/tests/saida/ com prefixo ajustes- e dd-)
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const ler = (caminho) => JSON.parse(readFileSync(new URL(caminho, import.meta.url), "utf8"));
const COMPLETA = ler("../dados/dd-exemplo-aprofundada.json");
const AUTOMATICA = ler("../dados/dd-exemplo.json");
const TEM_PEDIR_DD = /["']pedir-dd["']\s*:/.test(readFileSync(new URL("../../js/telas/detalhe.js", import.meta.url), "utf8"));
const PEQUENA = { width: 360, height: 780 };
const GRANDE = { width: 1280, height: 860 };
const META = ler("../../data/meta.json");
// O resumo da conferência nas páginas dos leiloeiros que a coleta de demonstração traz em meta.oficial.
const PAGINAS_DA_DEMONSTRACAO =
  "Páginas dos leiloeiros: 5 de 7 conferidas nesta atualização (1 não permite leitura automática, 1 não encontrada). 2 anúncios tiveram dado corrigido e 1 foi fechado no site.";
const semEspaco = (texto) => texto.replace(/\s+/g, " ").trim();
/** A linha das páginas dos leiloeiros, dentro da seção Dados. */
const paginasOficiais = (pagina) => pagina.locator(`${t("secao-dados")} ${t("paginas-oficiais")}`);

/** Rolagem lateral, alvos pequenos, um h1 e nada de travessão. */
async function conferirTela(pagina, onde) {
  const a = await pagina.evaluate(() => {
    const folha = [...document.querySelectorAll(".folha")].pop();
    const raiz = folha ?? document.querySelector(".tela");
    const area = folha ? folha.querySelector(".folha-corpo") : document.getElementById("principal");
    const pequenos = [];
    for (const el of raiz.querySelectorAll("button, a[href], input:not([type=file]), textarea")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || el.closest(".md, .termo")) continue;
      const extra = el.classList.contains("chip") ? 6 : el.matches("input") ? 2 : 0;
      if (r.height + extra < 43.5 || r.width < 40) pequenos.push(`${el.className || el.tagName} ${r.width}x${r.height}`);
    }
    const largura = area.getBoundingClientRect().right;
    const vazando = [...raiz.querySelectorAll("*")]
      .filter((el) => !el.closest(".dd-atalhos, .md-tabela, .segmentado, .so-leitor, svg") && el.getBoundingClientRect().right > largura + 1)
      .map((el) => el.className || el.tagName);
    return {
      sobra: area.scrollWidth - area.clientWidth,
      pequenos,
      vazando,
      h1: document.querySelectorAll("h1").length,
      travessao: raiz.innerText.includes("\u2014"),
      vazios: /undefined|null|NaN|\[object/.test(raiz.innerText),
    };
  });
  assert.ok(a.sobra <= 0, `${onde}: ${a.sobra}px de rolagem lateral`);
  assert.deepEqual(a.pequenos, [], `${onde}: alvos pequenos`);
  assert.deepEqual(a.vazando, [], `${onde}: conteúdo fora da tela`);
  assert.equal(a.h1, 1, `${onde}: um h1 por tela`);
  assert.equal(a.travessao, false, `${onde}: travessão no texto`);
  assert.equal(a.vazios, false, `${onde}: valor cru na tela`);
}

const irPara = (pagina, hash) => pagina.evaluate((h) => { location.hash = h; }, hash);
const definir = (pagina, caminho, dados) => pagina.evaluate(([c, d]) => window.__falso.definir(c, d), [caminho, dados]);
const lerDoc = (pagina, caminho) => pagina.evaluate((c) => window.__falso.ler(c), caminho);
/** Espera o "servidor" chegar ao estado pedido (o app agrupa as escritas antes de enviar). */
async function esperarDoc(pagina, caminho, teste) {
  let doc = null;
  for (let i = 0; i < 80; i += 1) {
    doc = await lerDoc(pagina, caminho);
    if (teste(doc)) return doc;
    await pagina.waitForTimeout(100);
  }
  assert.fail(`${caminho} não chegou ao estado esperado: ${JSON.stringify(doc)}`);
}

/** A tela inteira em uma imagem: aumenta a janela até caber o conteúdo que rola. */
async function fotoInteira(aberto, nome, tela) {
  const altura = await aberto.pagina.evaluate(() => document.getElementById("principal").scrollHeight);
  await aberto.pagina.setViewportSize({ width: tela.width, height: Math.min(9000, altura + (tela.width < 900 ? 60 : 0)) });
  await aberto.foto(nome);
  await aberto.pagina.setViewportSize(tela);
}

const semProblemas = async (aberto, onde) => {
  const violacoes = await aberto.pagina.evaluate(() => window.__falso?.violacoes ?? []);
  assert.deepEqual(violacoes, [], `${onde}: uso proibido do banco`);
  assert.deepEqual(aberto.problemas, [], onde);
  await aberto.fechar();
};

/* ------------------------------------------------------------------ análise */

async function analiseArtefato(abrir, { tema, tela, nome }) {
  const aberto = await abrir({ modo: "artefato", tema, tela, hash: "#dd-demo-007" });
  const { pagina, foto } = aberto;

  await pagina.waitForSelector(t("dd-vazio"));
  await conferirTela(pagina, `${nome} vazio`);
  await foto(`dd-${nome}-1-vazio`);

  await definir(pagina, "dd_pedidos/demo-007", { id: "demo-007", pedido_em: "2026-12-29T08:30:00-03:00", status: "pendente", nivel: "aprofundada", obs: "Preocupa a ocupação.\nTenho a matrícula.", anexos: [{ id: "x1", nome: "matricula.pdf", tipo: "matricula" }], resumo: { titulo: "Sítio", municipio: "Atibaia" } });
  await pagina.waitForSelector(t("dd-pedido"));
  assert.match(await pagina.locator(t("dd-pedido")).innerText(), /29\/12 às 8h30[\s\S]*Aprofundada[\s\S]*matricula\.pdf/);
  await conferirTela(pagina, `${nome} pendente`);
  await foto(`dd-${nome}-2-pendente`);
  await pagina.locator(t("cancelar-pedido")).click();
  await pagina.waitForSelector(t("folha-dd-cancelar"));
  await conferirTela(pagina, `${nome} cancelar`);
  await foto(`dd-${nome}-3-cancelar`);
  await pagina.locator(t("confirmar-cancelar")).click();
  await pagina.waitForSelector(t("dd-vazio"));
  await esperarDoc(pagina, "dd_pedidos/demo-007", (d) => d === null);

  await definir(pagina, "dd_pedidos/demo-007", { id: "demo-007", pedido_em: "2026-12-29T08:30:00-03:00", status: "erro", erro_msg: "O PDF do edital está protegido por senha." });
  await pagina.waitForSelector(t("dd-erro"));
  assert.match(await pagina.locator(t("dd-erro")).innerText(), /protegido por senha/);
  await foto(`dd-${nome}-4-erro`);

  // Resultado chega enquanto a tela está aberta: a anterior falhou, então a faixa avisa.
  await definir(pagina, "dd/demo-007", COMPLETA);
  await pagina.waitForSelector(t("dd-analise"));
  assert.match(await pagina.locator(t("faixa-pedido")).innerText(), /falhou/);
  await definir(pagina, "dd_pedidos/demo-007", { id: "demo-007", pedido_em: "2026-12-29T08:30:00-03:00", status: "concluida" });
  await pagina.waitForSelector(t("faixa-pedido"), { state: "detached" });

  assert.match(await pagina.locator(t("semaforo")).innerText(), /Risco alto/);
  assert.equal(await pagina.locator(t("nivel")).innerText(), "Aprofundada");
  assert.match(await pagina.locator(t("data-analise")).innerText(), /29\/12\/2026/);
  assert.equal(await pagina.locator(t("fonte-faltou")).count(), 2);
  assert.match(await pagina.locator(t("resumo-fontes")).innerText(), /Faltou ler ou consultar 2 de 4/);
  assert.equal(await pagina.locator(t("achado")).count(), COMPLETA.achados.length);
  assert.equal(await pagina.locator(t("achado")).first().getAttribute("data-gravidade"), "critico");
  assert.match(await pagina.locator(t("data-corte")).innerText(), /Confirme a redação vigente/);
  assert.equal(await pagina.locator('[data-fato="executado"]').count(), 0);
  await conferirTela(pagina, `${nome} análise`);
  await foto(`dd-${nome}-5-analise`);
  await fotoInteira(aberto, `dd-${nome}-6-inteira`, tela);

  // Achado aberto: evidência com fonte, base legal e jurisprudência sob demanda, itens a confirmar.
  const ocupado = pagina.locator('[data-achado="ocupado"]');
  await ocupado.click();
  assert.equal(await ocupado.getAttribute("aria-expanded"), "true");
  const faltaConferir = pagina.locator(`${t("abrir-falta-conferir")} summary`).first();
  assert.match(await faltaConferir.innerText(), /O que falta conferir \(\d+\)/);
  await faltaConferir.click();
  const aConfirmar = await pagina.locator(t("confirmar")).first().innerText();
  assert.ok(aConfirmar.trim().length > 10);
  assert.doesNotMatch(await pagina.locator(".tela").innerText(), /\[CONFIRMAR/, "a marca da análise vira frase limpa");
  await pagina.locator(t("abrir-todos")).click();
  assert.equal(await pagina.locator(`${t("achado")}[aria-expanded="true"]`).count(), COMPLETA.achados.length);
  assert.equal(await pagina.locator(t("base-legal")).count(), 0);
  await pagina.locator(t("abrir-base-legal")).first().click();
  await pagina.locator(t("abrir-jurisprudencia")).first().click();
  assert.ok((await pagina.locator(`${t("base-legal")} .ref-item`).count()) >= 6);
  assert.match(await pagina.locator(t("jurisprudencia")).first().innerText(), /REsp 2\.096\.465/);
  const links = await pagina.locator('.tela-dd a[target="_blank"]').evaluateAll((els) => els.map((a) => [a.href.startsWith("https://"), a.rel]));
  assert.ok(links.length > 0 && links.every(([https, rel]) => https && rel.includes("noopener")));
  await conferirTela(pagina, `${nome} achados abertos`);
  await fotoInteira(aberto, `dd-${nome}-7-aberta`, tela);
  await pagina.locator(t("abrir-todos")).click();
  assert.equal(await pagina.locator(`${t("achado")}[aria-expanded="true"]`).count(), 0);

  // Checklist: precisa acompanhar antes; dois toques seguidos ficam os dois.
  assert.equal(await pagina.locator(t("marcar-item")).count(), 0);
  await pagina.locator(t("acompanhar")).click();
  await pagina.waitForSelector(t("marcar-item"));
  await pagina.locator(`${t("item-checklist")}[data-item="edital"] ${t("marcar-item")}`).click();
  await pagina.locator(`${t("item-checklist")}[data-item="visita"] ${t("marcar-item")}`).click();
  await esperarDoc(pagina, "catalogo/demo-007", (d) => d && d.checklist.edital === true && d.checklist.visita === true);
  assert.match(await pagina.locator(t("progresso-checklist")).innerText(), /^2 de/);
  await pagina.locator(`${t("item-checklist")}[data-item="visita"] ${t("marcar-item")}`).click();
  await esperarDoc(pagina, "catalogo/demo-007", (d) => d.checklist.visita === false && d.checklist.edital === true);
  assert.equal((await lerDoc(pagina, "catalogo/demo-007")).etapa, "interesse");
  assert.equal((await lerDoc(pagina, "dd/demo-007")).checklist.find((i) => i.id === "visita").estado, "pendente");
  await pagina.locator(`${t("item-checklist")}[data-item="matricula_atualizada"] ${t("detalhe-item")}`).click();
  await pagina.locator(`${t("item-checklist")}[data-item="edital"]`).scrollIntoViewIfNeeded();
  await conferirTela(pagina, `${nome} checklist`);
  await foto(`dd-${nome}-8-checklist`);

  // Memorando pelo atalho, copiar e baixar.
  await pagina.locator(t("ir-memorando")).click();
  await pagina.waitForSelector(t("markdown"));
  await pagina.locator(t("baixar-memorando")).click();
  await pagina.waitForFunction(() => window.__falso.downloads.length === 1);
  const baixado = await pagina.evaluate(() => window.__falso.downloads[0]);
  assert.equal(baixado.filename, "memorando-demo-007.md");
  assert.match(baixado.data, /# Memorando[\s\S]*Limites desta análise[\s\S]*Análise feita em/);
  await conferirTela(pagina, `${nome} memorando`);
  await foto(`dd-${nome}-9-memorando`);
  // Sem permissão para a área de transferência: a folha mostra o texto para seleção.
  await pagina.evaluate(() => { navigator.clipboard.writeText = () => Promise.reject(new Error("bloqueado")); });
  await pagina.locator(t("copiar-memorando")).click();
  await pagina.waitForSelector(t("folha-copiar"));
  assert.match(await pagina.locator(`${t("folha-copiar")} textarea`).inputValue(), /# Memorando/);
  await conferirTela(pagina, `${nome} folha de texto`);
  await foto(`dd-${nome}-10-copia`);
  await pagina.locator(t("folha-fechar")).click();

  // Aprofundada já feita: só "nova análise".
  assert.equal(await pagina.locator(t("pedir-aprofundada")).count(), 0);
  if (TEM_PEDIR_DD) {
    await pagina.locator(t("pedir-nova")).click();
    await pagina.waitForSelector('[role="dialog"]');
    await foto(`dd-${nome}-11-pedir`);
    await pagina.locator(t("folha-fechar")).click();
    await pagina.waitForSelector('[role="dialog"]', { state: "detached" });
  }
  await definir(pagina, "dd/demo-007", AUTOMATICA);
  await pagina.waitForSelector(t("pedir-aprofundada"));
  assert.equal(await pagina.locator(t("secao-memorando")).count(), 0);
  await definir(pagina, "dd_pedidos/demo-007", { id: "demo-007", pedido_em: "2026-12-29T08:50:00-03:00", status: "em_andamento", nivel: "aprofundada" });
  await pagina.waitForSelector(t("faixa-pedido"));
  assert.equal(await pagina.locator(t("dd-acoes")).count(), 0);
  await semProblemas(aberto, `${nome} análise`);
}

async function analiseCasosLimite(abrir) {
  const aberto = await abrir({ modo: "artefato", tela: PEQUENA, hash: "#dd-saiu-001" });
  const { pagina, foto } = aberto;
  await pagina.waitForSelector(t("dd-nao-encontrado"));
  await conferirTela(pagina, "não encontrado");
  await foto("dd-limite-1-nao-encontrado");

  // Imóvel que saiu dos dados, análise verde e bem incompleta: nada pode quebrar nem aparecer cru.
  await definir(pagina, "dd_pedidos/saiu-001", { id: "saiu-001", pedido_em: "2026-12-01T08:30:00-03:00", status: "concluida", resumo: { titulo: "Chácara com pomar", municipio: "Bragança Paulista", url: "https://www.example.com/x" } });
  await pagina.waitForSelector(t("dd-sem-resultado"));
  await definir(pagina, "dd/saiu-001", {
    id: "saiu-001", nivel: "automatica", gerado_em: null, parecer: { semaforo: "indefinido", titulo: "<b>Sem material</b> para opinar" },
    achados: [{ gravidade: "atencao", titulo: "Só título", evidencias: [{ trecho: "x", url: "javascript:alert(1)" }], base_legal: null, confirmar: "texto" }],
    checklist: [{ id: "edital", titulo: "Ler o edital", estado: "nao_aplicavel" }], custos: { base: 100, itens: [{ titulo: "ITBI", valor: 0 }], total: 100 },
  });
  await pagina.waitForSelector(t("dd-analise"));
  assert.match(await pagina.locator(t("dd-saiu")).innerText(), /Chácara com pomar, Bragança Paulista/);
  assert.match(await pagina.locator(".dd-parecer-titulo").innerText(), /<b>Sem material<\/b>/);
  assert.equal(await pagina.locator(t("sem-fontes")).count(), 1);
  assert.match(await pagina.locator(t("custos")).innerText(), /A estimar/);
  await pagina.locator(t("achado")).click();
  assert.equal(await pagina.locator('.tela-dd a[href^="javascript"]').count(), 0);
  await pagina.waitForSelector(t("sem-novo-pedido"));
  assert.equal(await pagina.locator(t("dd-acoes")).count(), 0);
  assert.equal(await pagina.locator(t("acompanhar")).count(), 0);
  await conferirTela(pagina, "imóvel fora dos dados");
  await fotoInteira(aberto, "dd-limite-2-saiu", PEQUENA);
  await definir(pagina, "dd/saiu-001", { id: "saiu-001", parecer: "quebrado" });
  await pagina.waitForSelector(t("dd-ilegivel"));
  await semProblemas(aberto, "casos limite");

  // Banco que nunca responde: esqueleto e depois explicação.
  const mudo = await abrir({ modo: "artefato", tela: PEQUENA, hash: "#dd-demo-007", parametros: "&db=mudo" });
  await mudo.pagina.waitForSelector(`${t("dd-carregando")}, ${t("dd-sem-conexao")}, ${t("dd-vazio")}`);
  await mudo.foto("dd-limite-3-carregando");
  await mudo.pagina.clock.runFor(30000);
  await mudo.pagina.waitForSelector(`${t("dd-sem-conexao")}, ${t("dd-vazio")}`);
  await mudo.foto("dd-limite-4-sem-conexao");
  await semProblemas(mudo, "banco mudo");
}

async function analiseWeb(abrir, { tema, tela, nome }) {
  const aberto = await abrir({ modo: "web", tema, tela, hash: "#dd-demo-007" });
  const { pagina } = aberto;
  await pagina.waitForSelector(t("dd-vazio"));
  await pagina.evaluate((d) => localStorage.setItem("garimpo:dd/demo-007", JSON.stringify(d)), COMPLETA);
  await pagina.reload();
  await pagina.waitForSelector(t("dd-analise"));
  await conferirTela(pagina, `${nome} web`);
  await fotoInteira(aberto, `dd-${nome}-web`, tela);
  await pagina.locator(t("ir-memorando")).click();
  const [arquivo] = await Promise.all([pagina.waitForEvent("download"), pagina.locator(t("baixar-memorando")).click()]);
  assert.equal(arquivo.suggestedFilename(), "memorando-demo-007.md");
  await pagina.locator(t("voltar")).click();
  await pagina.waitForFunction(() => location.hash === "#imovel-demo-007");
  await semProblemas(aberto, `${nome} web`);
}

/* ------------------------------------------------------------------ ajustes */

async function ajustesArtefato(abrir, { tema, tela, nome }) {
  const aberto = await abrir({ modo: "artefato", tema, tela, hash: "#ajustes" });
  const { pagina, foto } = aberto;
  await pagina.waitForSelector(t("rotina-indisponivel"));
  // No artefato o app consulta o banco antes de cair nos dados de demonstração: espera a carga terminar.
  await pagina.waitForSelector(t("faixa-exemplo"));
  assert.equal(await pagina.locator(t("faixa-exemplo")).count(), 1);
  assert.match(await pagina.locator(t("secao-dados")).innerText(), /29\/12 às 7h/);
  assert.match(await pagina.locator(t("totais")).innerText(), /lidos nas fontes, .*\d+ abertos agora, \d+ no filtro padrão\./);
  assert.equal(await paginasOficiais(pagina).count(), 1);
  assert.equal(semEspaco(await paginasOficiais(pagina).innerText()), PAGINAS_DA_DEMONSTRACAO);
  assert.doesNotMatch(await pagina.locator(t("secao-dados")).innerText(), /github|espelho/i);
  assert.equal(await pagina.locator(t("atualizar-agora")).count(), 0, "sem gatilho não há botão");
  assert.equal(await pagina.evaluate(() => window.__falso.contadores.escritas), 0, "nada é gravado ao abrir");
  await conferirTela(pagina, `${nome} ajustes`);
  await foto(`ajustes-${nome}-1`);
  await fotoInteira(aberto, `ajustes-${nome}-2-inteira`, tela);

  // Atalhos do alto: levam à seção, com o foco no título, sem mudar o endereço.
  for (const [id, titulo] of [["aparencia", "Aparência"], ["ajuda", "Ajuda"], ["dados", "Dados"], ["perfil", "Meu perfil de busca"], ["avisos", "Avisos"], ["meus-dados", "Meus dados"]]) {
    await pagina.locator(t(`ajustes-ir-${id}`)).click();
    assert.equal(await pagina.evaluate(() => document.activeElement.textContent), titulo);
  }
  await pagina.waitForTimeout(700);
  assert.ok(await pagina.evaluate(() => document.activeElement.getBoundingClientRect().top < innerHeight / 2), "a seção pedida fica à vista");
  assert.equal(await pagina.evaluate(() => location.hash), "#ajustes");
  const colunas = await pagina.locator(".ajustes-coluna").evaluateAll((l) => l.map((c) => c.getBoundingClientRect().left));
  assert.equal(colunas[0] < colunas[1], tela.width >= 1100, "duas colunas só em tela larga");
  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 0));
  assert.match(await pagina.locator(t("perfil")).innerText(), /botão Usar meu perfil preenche preço, distância e área/);

  // Glossário a um toque.
  await pagina.locator(t("abrir-glossario")).click();
  await pagina.waitForSelector(t("folha-glossario"));
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-glossario"), { state: "detached" });

  // Tema: aplica na hora e grava.
  await pagina.locator(`${t("tema")} [data-valor="${tema === "dark" ? "claro" : "escuro"}"]`).click();
  await esperarDoc(pagina, "config/app", (d) => d?.tema === (tema === "dark" ? "claro" : "escuro"));
  assert.equal(await pagina.evaluate(() => document.documentElement.getAttribute("data-theme")), tema === "dark" ? "light" : "dark");
  await pagina.locator(`${t("tema")} [data-valor="auto"]`).click();
  await esperarDoc(pagina, "config/app", (d) => d.tema === "auto");
  assert.equal(await pagina.evaluate(() => document.documentElement.getAttribute("data-theme")), null, "automático volta ao tema do sistema");

  // Perfil: só grava ao salvar; faixa invertida não passa.
  assert.equal(await pagina.locator(t("salvar-perfil")).isDisabled(), true);
  await pagina.locator(t("perfil-orcamento")).fill("900000");
  await pagina.locator(t("perfil-distancia")).fill("150");
  await pagina.locator(t("perfil-area-min")).fill("20");
  await pagina.locator(t("perfil-area-max")).fill("5");
  await pagina.locator(`${t("perfil-preferencia")} [data-valor="casa"]`).click();
  assert.equal(await pagina.locator(t("salvar-perfil")).isDisabled(), true);
  await conferirTela(pagina, `${nome} perfil com erro`);
  await pagina.locator(t("salvar-perfil")).scrollIntoViewIfNeeded();
  await foto(`ajustes-${nome}-3-perfil`);
  await pagina.locator(t("perfil-area-max")).fill("50,5");
  assert.equal((await lerDoc(pagina, "config/app")).perfil, undefined);
  await pagina.locator(t("salvar-perfil")).click();
  await esperarDoc(pagina, "config/app", (d) => d.perfil?.area_max_ha === 50.5);
  const perfil = (await lerDoc(pagina, "config/app")).perfil;
  assert.deepEqual([perfil.orcamento_max, perfil.dist_max_km, perfil.area_min_ha, perfil.preferencia], [900000, 150, 20, "casa"]);
  await pagina.waitForFunction((s) => document.querySelector(s).disabled, t("salvar-perfil"));

  // Cópia: baixa, apaga tudo e restaura.
  await definir(pagina, "catalogo/demo-001", { id: "demo-001", etapa: "analise", lance_max: 500000, notas: "ver acesso", checklist: { edital: true }, resumo: { titulo: "Sítio", municipio: "Atibaia" } });
  await definir(pagina, "config/app", { ...(await lerDoc(pagina, "config/app")), vistos: [{ id: "demo-002", em: "2026-12-28T10:00:00-03:00" }] });
  await definir(pagina, "buscas/b1", { id: "b1", nome: "Perto", ativo: true, notificar: true, tipos: ["sitio"], preco_max: 900000 });
  await pagina.waitForFunction((s) => /1 imóvel acompanhado e 1 busca salva/.test(document.querySelector(s).innerText.replace(/\s+/g, " ")), t("meus-dados"));
  await pagina.locator(t("baixar-dados")).click();
  await pagina.waitForFunction(() => window.__falso.downloads.length === 1);
  const copia = await pagina.evaluate(() => window.__falso.downloads[0]);
  assert.match(copia.filename, /^garimpo-rural-2026-12-29\.json$/);
  await pagina.getByText("Cópia dos seus dados salva: garimpo-rural-2026-12-29.json").waitFor();
  await pagina.evaluate(() => { window.__falso.apagar("catalogo/demo-001"); window.__falso.apagar("config/app"); });

  await pagina.locator(t("restaurar")).click();
  await pagina.waitForSelector(t("folha-restaurar"));
  await pagina.locator(t("texto-restaurar")).fill('{"app": "outro"}');
  await pagina.locator(t("conferir-copia")).click();
  assert.match(await pagina.locator(t("erro-restaurar")).innerText(), /não é uma cópia/);
  await conferirTela(pagina, `${nome} restaurar`);
  await foto(`ajustes-${nome}-4-restaurar-erro`);
  await pagina.locator(t("arquivo-restaurar")).setInputFiles({ name: "copia.json", mimeType: "application/json", buffer: Buffer.from(copia.data) });
  await pagina.waitForSelector(t("previa-restaurar"));
  const previa = await pagina.locator(t("previa-restaurar")).innerText();
  assert.match(previa, /1 imóvel acompanhado \(1 novo\)/);
  assert.match(previa, /1 busca salva \(1 no lugar da atual\)/);
  assert.equal(await lerDoc(pagina, "catalogo/demo-001"), null, "nada muda antes de confirmar");
  assert.match(previa, /vistos recentemente/);
  await conferirTela(pagina, `${nome} prévia`);
  await foto(`ajustes-${nome}-5-previa`);
  await pagina.locator(t("confirmar-restaurar")).click();
  await pagina.waitForSelector(t("folha-restaurar"), { state: "detached" });
  await esperarDoc(pagina, "catalogo/demo-001", (d) => d && d.lance_max === 500000 && d.checklist.edital === true && d.etapa === "analise");
  await esperarDoc(pagina, "config/app", (d) => d && d.perfil && d.perfil.orcamento_max === 900000 && d.vistos?.[0].id === "demo-002");

  // Área de transferência bloqueada: folha com o texto.
  await pagina.evaluate(() => { navigator.clipboard.writeText = () => Promise.reject(new Error("bloqueado")); });
  await pagina.locator(t("copiar-dados")).click();
  await pagina.waitForSelector(t("folha-copiar"));
  assert.match(await pagina.locator(`${t("folha-copiar")} textarea`).inputValue(), /"app": "garimpo-rural"/);
  await pagina.locator(t("folha-fechar")).click();

  // Rotina configurada: botão aparece ao reabrir, dispara uma vez e diz o resultado.
  await definir(pagina, "config/rotina", { id: "rotina", coleta: "trig_abc123", agenda: "segundas e quintas, 7h40" });
  await irPara(pagina, "#explorar");
  await pagina.waitForSelector(t("tela-explorar"));
  await irPara(pagina, "#ajustes");
  await pagina.locator(t("atualizar-agora")).click();
  await pagina.waitForFunction((s) => /Coleta pedida em/.test(document.querySelector(s).innerText), t("resultado-rotina"));
  assert.match(await pagina.locator(t("agenda")).innerText(), /segundas e quintas/);
  assert.equal(await pagina.locator(t("atualizar-agora")).isDisabled(), true);
  const chamadas = await pagina.evaluate(() => window.__falso.chamadasMcp);
  assert.equal(chamadas.length, 1);
  assert.deepEqual([chamadas[0].ferramenta, chamadas[0].argumentos.trigger_id], ["fire_trigger", "trig_abc123"]);
  await conferirTela(pagina, `${nome} rotina`);
  await pagina.locator(t("rotina")).scrollIntoViewIfNeeded();
  await foto(`ajustes-${nome}-6-rotina`);
  await semProblemas(aberto, `${nome} ajustes`);
}

/** Fontes com falha, coleta que o conector recusa e dados que não carregam. */
async function ajustesFalhas(abrir) {
  const aberto = await abrir({ modo: "artefato", tela: PEQUENA, hash: "#explorar", parametros: "&mcp=falha" });
  const { pagina, foto } = aberto;
  const meta = {
    versao_esquema: 1, gerado_em: "2026-12-24T07:00:00-03:00", total: 20, exemplo: false,
    fontes: [
      { id: "a", nome: "Leilões do TJSP", ok: true, itens: 210, coletado_em: "2026-12-24T07:00:00-03:00" },
      { id: "b", nome: "Caixa Econômica Federal", ok: true, itens: 0, aviso: "0 itens: o layout pode ter mudado", coletado_em: "2026-12-24T07:01:00-03:00" },
      { id: "c", nome: "Leiloeiro com um nome bastante comprido para testar a quebra", ok: false, itens: 0, erro: "HTTP 403 em https://www.example.com/um/endereco/muito/comprido/sem/espacos/que/precisa/quebrar?pagina=1" },
      ...["Mega", "Superbid", "Zuk", "Sodré"].map((n) => ({ id: n, nome: n, ok: true, itens: 1200, coletado_em: "2026-12-24T07:02:00-03:00" })),
    ],
  };
  await pagina.route("**/data/meta.json*", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(meta) }));
  await definir(pagina, "config/rotina", { id: "rotina", coleta: "trig_abc123" });
  await irPara(pagina, "#ajustes");
  await pagina.reload();
  await pagina.waitForSelector(t("atualizar-agora"));
  assert.equal(await pagina.locator(t("faixa-exemplo")).count(), 0);
  assert.equal(await pagina.locator(t("fonte")).first().getAttribute("data-estado"), "falha");
  assert.match(await pagina.locator(t("resumo-das-fontes")).innerText(), /2 de 7 fontes com problema/);
  assert.equal(await pagina.locator(t("paginas-oficiais")).count(), 0, "coleta sem o resumo das páginas dos leiloeiros: nenhuma linha");
  assert.match(await pagina.locator(t("secao-dados")).innerText(), /há 5 dias/);
  assert.equal(await pagina.locator(t("fonte")).count(), 4);
  await pagina.locator(t("todas-as-fontes")).click();
  assert.equal(await pagina.locator(t("fonte")).count(), 7);
  await pagina.locator(t("atualizar-agora")).click();
  await pagina.waitForFunction((s) => /Não foi possível iniciar a coleta/.test(document.querySelector(s).innerText), t("resultado-rotina"));
  assert.equal(await pagina.locator(t("atualizar-agora")).isDisabled(), false, "dá para tentar de novo");
  await conferirTela(pagina, "fontes com falha");
  await fotoInteira(aberto, "ajustes-falhas-1-fontes", PEQUENA);
  await semProblemas(aberto, "fontes com falha");

  const sem = await abrir({ modo: "web", tela: PEQUENA, tema: "dark", hash: "#ajustes" });
  await sem.pagina.route("**/data/imoveis.json*", (r) => r.fulfill({ status: 500, body: "" }));
  await sem.pagina.reload();
  await sem.pagina.waitForSelector(t("ajustes-erro-dados"));
  await conferirTela(sem.pagina, "ajustes sem dados");
  await sem.foto("ajustes-falhas-2-sem-dados");
  await irPara(sem.pagina, "#dd-demo-007");
  await sem.pagina.waitForSelector(t("dd-erro-dados"));
  await sem.foto("dd-limite-5-sem-dados");
  await sem.pagina.unroute("**/data/imoveis.json*");
  await sem.pagina.locator(t("estado-vazio-acao")).click();
  await sem.pagina.waitForSelector(t("dd-vazio"));
  // Os 500 provocados aqui são esperados; qualquer outro problema não.
  const outros = sem.problemas.filter((p) => !p.includes("500"));
  assert.deepEqual(outros, [], "ajustes sem dados");
  await sem.fechar();

  const leitura = await abrir({ modo: "artefato", tela: PEQUENA, hash: "#ajustes", parametros: "&db=somente_leitura" });
  await leitura.pagina.waitForSelector(t("perfil"));
  await leitura.pagina.locator(t("perfil-orcamento")).fill("500000");
  await leitura.pagina.locator(t("salvar-perfil")).click();
  await leitura.pagina.waitForSelector(".aviso");
  assert.match(await leitura.pagina.locator(".aviso").first().innerText(), /somente leitura/);
  assert.equal(await leitura.pagina.locator(t("perfil-orcamento")).inputValue(), "500.000", "o que foi digitado continua na tela");
  await semProblemas(leitura, "somente leitura");
}

/** A linha das páginas dos leiloeiros com outros resumos: rodada sem acesso, todos os motivos, resumo ilegível ou ausente. */
async function ajustesPaginasOficiais(abrir, { tema }) {
  const aberto = await abrir({ modo: "web", tema, tela: PEQUENA, hash: "#ajustes" });
  const { pagina, foto } = aberto;
  await pagina.waitForSelector(t("totais"));
  assert.equal(semEspaco(await paginasOficiais(pagina).innerText()), PAGINAS_DA_DEMONSTRACAO);

  /** Serve o meta de demonstração com outro `oficial` (undefined tira a chave) e espera a seção Dados. */
  const com = async (oficial, mudar = () => {}) => {
    const meta = structuredClone(META);
    if (oficial === undefined) delete meta.oficial;
    else meta.oficial = oficial;
    mudar(meta);
    await pagina.route("**/data/meta.json*", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(meta) }));
    await pagina.reload();
    await pagina.waitForSelector(t("totais"));
  };

  await com({ tentados: 169, lidos: 0, sem_acesso: true, segundos: 3.1 });
  assert.equal(semEspaco(await paginasOficiais(pagina).innerText()), "As páginas dos leiloeiros não puderam ser lidas nesta atualização.");
  await conferirTela(pagina, "páginas dos leiloeiros sem acesso");

  await com({
    tentados: 169, lidos: 142, corrigidos: 1, fechados: 2, reaproveitados: 4, segundos: 80.3,
    nao_lidos: { bloqueio: 14, layout: 3, nao_encontrada: 2, rede: 2, robots: 1, tempo: 5 },
    suspeitos: { "example.com": 3 },
    interrompidos: { "leiloes.example.com": "layout" },
  });
  assert.equal(
    semEspaco(await paginasOficiais(pagina).innerText()),
    "Páginas dos leiloeiros: 142 de 169 conferidas nesta atualização (15 não permitem leitura automática, 2 não encontradas, 2 sem resposta, " +
      "5 ficaram para a próxima atualização, 3 com formato não reconhecido). " +
      "A leitura de leiloes.example.com parou no meio e continua na próxima atualização. Em 4 das páginas não lidas vale a conferência anterior. " +
      "1 anúncio teve dado corrigido e 2 foram fechados no site.",
  );
  await conferirTela(pagina, "páginas dos leiloeiros, todos os motivos");
  await paginasOficiais(pagina).evaluate((el) => el.scrollIntoView({ block: "center" }));
  await foto(`ajustes-paginas-oficiais-${tema === "dark" ? "escuro" : "claro"}`);

  await com({ tentados: 12, lidos: 12, corrigidos: 0, fechados: 0, segundos: 9 });
  assert.equal(semEspaco(await paginasOficiais(pagina).innerText()), "Páginas dos leiloeiros: 12 de 12 conferidas nesta atualização. Nenhum anúncio precisou de correção.");

  // Sem a situação das fontes a linha continua lá; resumo ausente ou ilegível não mostra nada.
  await com({ tentados: 12, lidos: 12, corrigidos: 0, fechados: 0, segundos: 9 }, (meta) => void (meta.fontes = []));
  assert.equal(await pagina.locator(t("sem-fontes")).count(), 1);
  assert.equal(await paginasOficiais(pagina).count(), 1);
  for (const ruim of [undefined, null, "152 de 169", [], {}, { tentados: 0, lidos: 0 }, { tentados: "169", lidos: 152 }, { tentados: 5, lidos: 9 }]) {
    await com(ruim);
    assert.equal(await pagina.locator(t("paginas-oficiais")).count(), 0, JSON.stringify(ruim) ?? "sem a chave");
    assert.equal(await pagina.locator(t("resumo-das-fontes")).count(), 1, "o resto da seção continua lá");
  }
  await conferirTela(pagina, "ajustes sem o resumo das páginas");
  await semProblemas(aberto, "páginas dos leiloeiros");
}

async function ajustesWeb(abrir, { tema, tela, nome }) {
  const aberto = await abrir({ modo: "web", tema, tela, hash: "#ajustes" });
  const { pagina } = aberto;
  await pagina.waitForSelector(t("rotina-indisponivel"));
  assert.match(await pagina.locator(t("privacidade")).innerText(), /só neste aparelho/);
  assert.equal(semEspaco(await paginasOficiais(pagina).innerText()), PAGINAS_DA_DEMONSTRACAO);
  await conferirTela(pagina, `${nome} web`);
  await fotoInteira(aberto, `ajustes-${nome}-web`, tela);
  await pagina.locator(`${t("tema")} [data-valor="escuro"]`).click();
  await pagina.reload();
  await pagina.waitForSelector(t("tema"));
  assert.equal(await pagina.locator(`${t("tema")} [data-valor="escuro"]`).getAttribute("aria-pressed"), "true");
  const [arquivo] = await Promise.all([pagina.waitForEvent("download"), pagina.locator(t("baixar-dados")).click()]);
  assert.equal(arquivo.suggestedFilename(), "garimpo-rural-2026-12-29.json");
  await pagina.locator(t("ir-buscas")).click();
  await pagina.waitForSelector(t("tela-buscas"));
  await semProblemas(aberto, `${nome} web`);
}

await comNavegador(async ({ abrir }) => {
  const passos = [
    ["análise, artefato, claro, 360", () => analiseArtefato(abrir, { tema: "light", tela: PEQUENA, nome: "360-claro" })],
    ["análise, artefato, escuro, 1280", () => analiseArtefato(abrir, { tema: "dark", tela: GRANDE, nome: "1280-escuro" })],
    ["análise, casos limite", () => analiseCasosLimite(abrir)],
    ["análise, web, escuro, 360", () => analiseWeb(abrir, { tema: "dark", tela: PEQUENA, nome: "360-escuro" })],
    ["análise, web, claro, 1280", () => analiseWeb(abrir, { tema: "light", tela: GRANDE, nome: "1280-claro" })],
    ["ajustes, artefato, claro, 360", () => ajustesArtefato(abrir, { tema: "light", tela: PEQUENA, nome: "360-claro" })],
    ["ajustes, artefato, escuro, 1280", () => ajustesArtefato(abrir, { tema: "dark", tela: GRANDE, nome: "1280-escuro" })],
    ["ajustes, falhas", () => ajustesFalhas(abrir)],
    ["ajustes, páginas dos leiloeiros, claro", () => ajustesPaginasOficiais(abrir, { tema: "light" })],
    ["ajustes, páginas dos leiloeiros, escuro", () => ajustesPaginasOficiais(abrir, { tema: "dark" })],
    ["ajustes, web, escuro, 360", () => ajustesWeb(abrir, { tema: "dark", tela: PEQUENA, nome: "360-escuro" })],
    ["ajustes, web, claro, 1280", () => ajustesWeb(abrir, { tema: "light", tela: GRANDE, nome: "1280-claro" })],
  ];
  const falhas = [];
  for (const [nome, passo] of passos) {
    if (process.argv[2] && !nome.includes(process.argv[2])) continue;
    try {
      await passo();
      console.log(`ok      ${nome}`);
    } catch (erro) {
      falhas.push(nome);
      console.log(`FALHOU  ${nome}\n${erro.stack}`);
    }
  }
  assert.deepEqual(falhas, []);
});
