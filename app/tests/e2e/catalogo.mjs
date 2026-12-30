/**
 * Catálogo no navegador: vazio, agenda, etapas, bloco "Precisa de decisão", avisos, pendências dos cartões, folha do item, checklist, remoção com desfazer,
 * exportação e dados fora do ar. Modos web e artefato, claro e escuro, 360 e 1280 px.
 * Rodar: node app/tests/e2e/catalogo.mjs        (imagens em app/tests/saida/catalogo-*.png)
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const ESTREITA = { width: 360, height: 740 };
const LARGA = { width: 1280, height: 800 };
const regras = JSON.parse(readFileSync(new URL("../../data/regras.json", import.meta.url), "utf8"));
const analise = JSON.parse(readFileSync(new URL("../dados/dd-exemplo.json", import.meta.url), "utf8"));

const item = (id, extra = {}) => ({
  id,
  etapa: "interesse",
  lance_max: null,
  notas: "",
  adicionado_em: "2026-12-20T10:00:00-03:00",
  atualizado_em: "2026-12-20T10:00:00-03:00",
  // Campos fotografados de propósito errados: a tela tem de calcular pelos dados atuais.
  resumo: { titulo: "Resumo antigo", municipio: "Lugar", area_ha: 1, lance_min: 1, proxima_data: "2030-01-01T10:00:00-03:00", url: null },
  checklist: {},
  ...extra,
});

const DOCUMENTOS = {
  "catalogo/demo-005": item("demo-005"),
  "catalogo/demo-004": item("demo-004", { etapa: "aprovado", lance_max: 1900000, checklist: { edital: true, matricula_atualizada: true, visita: true } }),
  "catalogo/demo-007": item("demo-007", { etapa: "analise", lance_max: 200000 }),
  "catalogo/demo-019": item("demo-019", { etapa: "analise", lance_max: 650000 }),
  "catalogo/demo-009": item("demo-009"),
  "catalogo/demo-006": item("demo-006", { notas: "Ligar para o corretor" }),
  "catalogo/demo-012": item("demo-012"),
  "catalogo/demo-010": item("demo-010", { etapa: "descartado" }),
  "catalogo/ld-saiu": item("ld-saiu", {
    lance_max: 300000,
    resumo: { titulo: "Chácara em Serra Negra", municipio: "Serra Negra", area_ha: 2.4, lance_min: 280000, proxima_data: "2027-01-20T14:00:00-03:00", url: "https://exemplo.com.br/lote/9" },
  }),
  "dd/demo-007": analise,
  "dd_pedidos/demo-009": { id: "demo-009", pedido_em: "2026-12-28T10:00:00-03:00", status: "pendente", obs: "", anexos: [] },
};

async function semear(pagina, modo, documentos) {
  await pagina.evaluate(
    ([artefato, docs]) => {
      for (const [caminho, dados] of Object.entries(docs)) {
        if (artefato) window.__falso.definir(caminho, dados);
        else localStorage.setItem(`garimpo:${caminho}`, JSON.stringify(dados));
      }
    },
    [modo === "artefato", documentos],
  );
  if (modo !== "artefato") await pagina.reload();
}

const ler = (pagina, modo, caminho) =>
  pagina.evaluate(
    ([artefato, c]) => (artefato ? window.__falso.ler(c) : JSON.parse(localStorage.getItem(`garimpo:${c}`) ?? "null")),
    [modo === "artefato", caminho],
  );

/** Espera o documento gravado passar em `confere` (texto de função que recebe o documento). */
async function gravado(pagina, modo, caminho, confere, onde) {
  let doc = null;
  for (let i = 0; i < 40; i += 1) {
    doc = await ler(pagina, modo, caminho);
    if (confere(doc)) return doc;
    await pagina.waitForTimeout(100);
  }
  assert.fail(`${onde}: ${JSON.stringify(doc)}`);
}

async function conferirTela(pagina, onde) {
  const achados = await pagina.evaluate(() => {
    const folha = [...document.querySelectorAll(".folha")].pop();
    const raiz = folha ?? document.querySelector(".casca");
    const area = folha ? folha.querySelector(".folha-corpo") : document.getElementById("principal");
    const pequenos = [];
    const cortados = [];
    for (const el of raiz.querySelectorAll("button, a[href], input, textarea")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || el.matches(".catalogo-item-link, .termo")) continue; // .termo amplia o alvo com ::after
      const extra = el.matches(".chip, .segmentado-compacto *") ? 6 : el.matches("input") ? 2 : 0;
      if (r.height + extra < 43.5 || r.width < 40) pequenos.push(`${el.className || el.tagName} ${r.width}x${r.height}`);
      if (el.scrollWidth > el.clientWidth + 1 && !el.matches("textarea, input")) cortados.push(el.textContent.trim());
    }
    return { sobra: area.scrollWidth - area.clientWidth, pequenos, cortados, h1: document.querySelectorAll("h1").length };
  });
  assert.ok(achados.sobra <= 0, `${onde}: conteúdo ${achados.sobra}px mais largo que a tela`);
  assert.deepEqual(achados.pequenos, [], `${onde}: alvos de toque pequenos`);
  assert.deepEqual(achados.cortados, [], `${onde}: texto cortado`);
  assert.equal(achados.h1, 1, `${onde}: um h1 por tela`);
}

const grupos = (pagina) =>
  pagina.locator(t("catalogo-grupo")).evaluateAll((els) =>
    els.map((g) => [g.dataset.grupo, [...g.querySelectorAll('[data-teste="catalogo-item"]')].map((i) => i.dataset.id)]),
  );
const cartao = (pagina, id) => pagina.locator(`${t("catalogo-item")}[data-id="${id}"]`);
const alertas = (pagina) => pagina.locator(t("catalogo-alerta")).evaluateAll((els) => els.map((e) => e.dataset.tipo));

async function percorrer({ abrir }, modo, tema, tela) {
  const nome = `catalogo-${modo}-${tema === "dark" ? "escuro" : "claro"}-${tela.width}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela, hash: "#catalogo" });

  // Vazio, com saída.
  await pagina.waitForSelector(t("catalogo-vazio"));
  await conferirTela(pagina, `${nome}: vazio`);
  await foto(`${nome}-1-vazio`);

  await semear(pagina, modo, DOCUMENTOS);
  await pagina.waitForSelector(t("catalogo-item"));
  await pagina.waitForFunction((s) => document.querySelectorAll(s).length === 2, t("catalogo-alerta"));

  // Agenda pela praça calculada; o que saiu dos dados aparece pelo resumo.
  assert.deepEqual(await grupos(pagina), [
    ["hoje", []],
    ["semana", []],
    ["depois", ["demo-007", "demo-019", "ld-saiu", "demo-009"]],
    ["sem_data", ["demo-006"]],
    ["encerrados", []],
    ["descartados", []],
  ]);
  assert.match(await pagina.locator(t("catalogo-total")).innerText(), /^9 imóveis$/);
  assert.match(await cartao(pagina, "ld-saiu").innerText(), /Chácara em Serra Negra[\s\S]*Fora dos dados atuais[\s\S]*R\$ 280 mil/);
  // Quem está em "Precisa de decisão" não se repete embaixo; o grupo conta todos e diz onde estão.
  for (const grupo of ["hoje", "semana"]) {
    assert.match(await pagina.locator(`${t("catalogo-grupo")}[data-grupo="${grupo}"]`).innerText(), /\b1\s+Está acima, em "Precisa de decisão"\./, grupo);
  }
  assert.match(await cartao(pagina, "demo-007").innerText(), /Análise do imóvel: risco alto/);
  assert.match(await cartao(pagina, "demo-009").innerText(), /Análise do imóvel: pedida/);
  assert.deepEqual(await alertas(pagina), ["dd", "saiu"]);

  // Pendências no próprio cartão, com os alertas pelo nome.
  assert.match(await cartao(pagina, "demo-009").locator(t("pendencias")).innerText(), /\nSem lance máximo, checklist 0 de \d+/);
  const linhas = (await pagina.locator(t("pendencias")).allInnerTexts()).join("\n");
  assert.match(linhas, /checklist \d+ de \d+, [a-zç]/, "alerta pelo nome");
  assert.doesNotMatch(linhas, /, \d+ alertas?(\n|$)/, "alerta contado em vez de nomeado");
  const repetidos = await pagina.locator(`${t("catalogo-item")}:has(${t("selos-de-alerta")}) ${t("pendencias")}`).allInnerTexts();
  assert.deepEqual(repetidos, [], "etiqueta e linha não dizem o mesmo alerta");

  // A aba avisa quantos pedem decisão, com o mesmo número do bloco.
  const aba = pagina.locator(t("aba-catalogo"));
  assert.equal(await aba.getAttribute("aria-label"), "Catálogo, 2 itens precisam de decisão");
  assert.equal(await aba.locator(".aba-ponto").innerText(), "2");
  if (tela.width >= 900) {
    const [grupo, unico] = await Promise.all([pagina.locator(`${t("catalogo-grupo")}[data-grupo="sem_data"]`).boundingBox(), cartao(pagina, "demo-006").boundingBox()]);
    assert.ok(Math.abs(grupo.width - unico.width) < 1, "grupo de um imóvel usa a largura toda");
  }

  // "Precisa de decisão": só leilão em até 7 dias, do mais urgente para o menos, dizendo o que falta.
  const decisao = (id) => pagina.locator(`${t("precisa-de-decisao")} ${t("decisao")}[data-id="${id}"]`);
  assert.deepEqual(await pagina.locator(t("decisao")).evaluateAll((l) => l.map((e) => e.dataset.id)), ["demo-005", "demo-004"]);
  assert.match(await decisao("demo-005").locator(t("decisao-falta")).innerText(), /^Falta você fazer: definir o lance máximo, conferir o checklist \(0 de \d+\)\.$/);
  assert.match((await pagina.locator(t("decisao-riscos")).allInnerTexts()).join("\n"), /^Riscos: [a-zç].*\.$/m);
  assert.equal(await pagina.locator(`${t("decisao")} .catalogo-miniatura`).count(), 2);
  assert.match(await decisao("demo-004").locator(t("decisao-falta")).innerText(), /rever o lance máximo, abaixo do mínimo/);
  assert.match(await decisao("demo-005").locator(t("decisao-valores")).innerText(), /^Lance mínimo R\$\s290 mil$/);
  assert.match(await decisao("demo-004").locator(t("decisao-valores")).innerText(), /Lance mínimo R\$\s[\d,]+ mi · Meu máximo R\$\s1,9 mi/);
  await conferirTela(pagina, `${nome}: agenda`);
  await foto(`${nome}-2-agenda`);
  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 620));
  await foto(`${nome}-3-agenda-rolada`);
  await pagina.locator(`${t("catalogo-grupo")}[data-grupo="encerrados"] button`).first().click();
  await cartao(pagina, "demo-012").waitFor();
  await foto(`${nome}-4-encerrados`);

  // Dispensar um alerta grava a marca e não volta.
  await pagina.locator(`${t("catalogo-alerta")}[data-tipo="saiu"] ${t("catalogo-alerta-dispensar")}`).click();
  await gravado(pagina, modo, "catalogo/ld-saiu", (d) => d.alertas_vistos?.saiu === "ausente", `${nome}: dispensar`);
  assert.deepEqual(await alertas(pagina), ["dd"]);

  // A linha sem lance máximo abre a folha já no campo; digitar e fechar salva.
  await decisao("demo-005").locator(t("decisao-abrir")).click();
  await pagina.waitForFunction(() => document.activeElement?.id === "catalogo-lance-max");
  await pagina.keyboard.type("310000");
  assert.equal(await pagina.locator(t("catalogo-lance-max")).inputValue(), "310.000");
  await pagina.locator(t("folha-fechar")).click();
  await gravado(pagina, modo, "catalogo/demo-005", (d) => d.lance_max === 310000, `${nome}: lance máximo ao fechar`);
  assert.match(await decisao("demo-005").locator(t("decisao-valores")).innerText(), /Meu máximo R\$\s310 mil/);
  assert.doesNotMatch(await decisao("demo-005").locator(t("decisao-falta")).innerText(), /lance máximo/i);

  // Folha do item: etapa, anotações que se salvam sozinhas, checklist com link e aviso.
  await decisao("demo-004").locator(t("decisao-abrir")).click();
  await pagina.waitForSelector(t("catalogo-conferencia"));
  const sobreEtapa = pagina.locator(t("catalogo-sobre-etapa"));
  assert.match(await sobreEtapa.innerText(), /^Seu máximo \(R\$\s1\.900\.000,00\) está abaixo do lance mínimo \(R\$\s[\d.,]+\): com esse limite não dá para dar lance nesta praça\.$/);
  assert.match(await pagina.locator(t("catalogo-a-conferir")).innerText(), /^Ainda a conferir: checklist 3 de \d+/);
  await conferirTela(pagina, `${nome}: aprovado abaixo do mínimo`);
  await sobreEtapa.scrollIntoViewIfNeeded();
  await foto(`${nome}-5a-aprovado`);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-catalogo-item"), { state: "detached" });
  await decisao("demo-005").locator(t("decisao-abrir")).click();
  await pagina.waitForSelector(t("catalogo-conferencia"));
  await conferirTela(pagina, `${nome}: folha do item`);
  await foto(`${nome}-5-item`);
  // A data da folha vai para o calendário da pessoa, com o mesmo arquivo da página do imóvel.
  if (modo === "artefato") {
    await pagina.locator(t("catalogo-calendario")).click();
    await pagina.waitForFunction(() => window.__falso.downloads.length === 1);
    assert.match(JSON.stringify(await pagina.evaluate(() => window.__falso.downloads[0])), /demo-005\.ics/);
  } else {
    const [baixado] = await Promise.all([pagina.waitForEvent("download"), pagina.locator(t("catalogo-calendario")).click()]);
    assert.match(baixado.suggestedFilename(), /-demo-005\.ics$/);
  }
  await pagina.locator(t("catalogo-copiar-data")).waitFor();
  await conferirTela(pagina, `${nome}: folha com calendário`);
  await pagina.locator(t("etapa-analise")).click();
  await gravado(pagina, modo, "catalogo/demo-005", (d) => d.etapa === "analise", `${nome}: etapa`);
  await pagina.locator(t("catalogo-notas")).fill("Conferir acesso pela estrada municipal.");
  await gravado(pagina, modo, "catalogo/demo-005", (d) => /estrada municipal/.test(d.notas), `${nome}: anotações sem sair do campo`);
  await pagina.waitForFunction((s) => document.querySelector(s).textContent === "Salvo", t("catalogo-situacao"));
  const conferencia = (id) => pagina.locator(`${t("catalogo-conferencia")}[data-id="${id}"]`);
  assert.equal(await conferencia("consolidacao").count(), 0, "item de outra modalidade");
  assert.equal(await conferencia("car").locator(t("catalogo-url-nao-confirmada")).count(), 0);
  // Só o endereço que o catálogo marca como não confirmado traz o aviso para conferir quem é o dono do site.
  const comAviso = await pagina.locator(t("catalogo-conferencia")).filter({ has: pagina.locator(t("catalogo-url-nao-confirmada")) }).evaluateAll((l) => l.map((e) => e.dataset.id));
  // Base e "Ver base legal" só onde o catálogo traz; a regra abre por cima e fechar volta à lista.
  const naTela = await pagina.locator(t("catalogo-conferencia")).evaluateAll((l) => l.map((e) => e.dataset.id));
  assert.deepEqual(comAviso, naTela.filter((id) => regras.checklist.some((i) => i.id === id && i.url && i.url_confirmada === false)));
  const comRegra = regras.checklist.filter((i) => naTela.includes(i.id) && regras.regras.some((r) => r.id === i.regra));
  assert.equal(await pagina.locator(t("catalogo-base-legal")).count(), comRegra.length);
  assert.equal(await pagina.locator(t("catalogo-base")).count(), regras.checklist.filter((i) => naTela.includes(i.id) && i.base).length);
  assert.ok(comRegra.length > 0, "o catálogo liga itens a regras");
  await pagina.locator(t("catalogo-base-legal")).first().click();
  await pagina.waitForSelector(t("folha-regra"));
  await foto(`${nome}-5b-base-legal`);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });
  const link = conferencia("car").locator(t("catalogo-consulta"));
  assert.equal(await link.getAttribute("href"), "https://www.car.gov.br/");
  assert.match(await link.getAttribute("rel"), /noopener/);
  await conferencia("edital").getByRole("checkbox").click();
  await conferencia("car").getByRole("checkbox").click();
  await gravado(pagina, modo, "catalogo/demo-005", (d) => d.checklist.edital === true && d.checklist.car === true, `${nome}: checklist`);
  assert.match(await pagina.locator(t("catalogo-progresso")).innerText(), /^2 de \d+$/);
  await conferencia("edital").scrollIntoViewIfNeeded();
  await foto(`${nome}-6-checklist`);
  await pagina.locator(t("catalogo-pronto")).click();
  await pagina.waitForSelector(t("folha-catalogo-item"), { state: "detached" });
  assert.match(await decisao("demo-005").locator(t("decisao-falta")).innerText(), /checklist \(2 de \d+\)/i);

  // Checklist de quem tem análise: a folha abre na lista e mostra o que a análise apontou.
  await cartao(pagina, "demo-007").locator(t("catalogo-checklist")).click();
  await pagina.waitForFunction(() => document.activeElement?.classList.contains("catalogo-checklist-titulo"));
  assert.ok(await pagina.locator(t("catalogo-notas")).isVisible(), "as anotações ficam à vista junto da lista");
  assert.match(await conferencia("ocupacao").innerText(), /Problema apontado na análise/);
  await conferirTela(pagina, `${nome}: checklist com análise`);
  await foto(`${nome}-7-checklist-analise`);
  await pagina.keyboard.press("Escape");

  // Remover com conteúdo pede confirmação; desfazer devolve tudo.
  await cartao(pagina, "demo-006").locator(t("catalogo-etapa")).click();
  await pagina.locator(t("catalogo-notas")).fill("Texto ainda não salvo");
  await pagina.locator(t("catalogo-remover")).click();
  await pagina.waitForSelector(t("folha-catalogo-remover"));
  await conferirTela(pagina, `${nome}: remover`);
  await foto(`${nome}-8-remover`);
  await pagina.locator(t("catalogo-confirmar-remocao")).click();
  await cartao(pagina, "demo-006").waitFor({ state: "detached" });
  await pagina.waitForTimeout(1200);
  assert.ok(!(await ler(pagina, modo, "catalogo/demo-006")), `${nome}: item removido voltou`);
  await pagina.getByRole("button", { name: "Desfazer" }).click();
  await cartao(pagina, "demo-006").waitFor();
  await gravado(pagina, modo, "catalogo/demo-006", (d) => d?.notas === "Texto ainda não salvo", `${nome}: desfazer`);

  // O coração do cartão deixa de acompanhar, avisa e desfaz com tudo o que havia.
  await pagina.locator(t("aviso-acao")).waitFor({ state: "detached" });
  const coracao = cartao(pagina, "demo-006").locator(t("catalogo-coracao"));
  assert.equal(await coracao.getAttribute("aria-pressed"), "true");
  assert.match(await coracao.getAttribute("aria-label"), /^Acompanhar /);
  await coracao.click();
  await cartao(pagina, "demo-006").waitFor({ state: "detached" });
  await pagina.getByText("Saiu do catálogo").waitFor();
  assert.ok(await pagina.evaluate(() => document.activeElement !== document.body), "o foco não se perde");
  await pagina.getByRole("button", { name: "Desfazer" }).click();
  await cartao(pagina, "demo-006").waitFor();
  await gravado(pagina, modo, "catalogo/demo-006", (d) => d?.notas === "Texto ainda não salvo", `${nome}: desfazer pelo coração`);

  // Etapas; a escolha continua depois de ir ao imóvel e voltar.
  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 0));
  await pagina.locator(`${t("catalogo-visao")} [data-valor="etapas"]`).click();
  assert.deepEqual((await grupos(pagina)).map((g) => g[0]), ["interesse", "analise", "aprovado", "descartado"]);
  // Por etapa, o cartão continua completo, sem repetir as pendências que o bloco já diz.
  assert.match(await cartao(pagina, "demo-004").innerText(), /Abaixo do mínimo[\s\S]*Aprovado[\s\S]*Checklist e anotações 3\/\d+/);
  assert.match(await cartao(pagina, "demo-005").innerText(), /R\$ 310 mil[\s\S]*Em análise[\s\S]*Checklist e anotações 2\//);
  for (const id of ["demo-005", "demo-004"]) {
    assert.equal(await cartao(pagina, id).locator(`${t("pendencias")}, ${t("selos-de-alerta")}`).count(), 0, `${id} repete o bloco`);
  }
  await conferirTela(pagina, `${nome}: etapas`);
  await foto(`${nome}-9-etapas`);
  await cartao(pagina, "demo-009").locator(t("catalogo-link")).click();
  await pagina.waitForFunction(() => location.hash === "#imovel-demo-009");
  await pagina.evaluate(() => (location.hash = "#catalogo"));
  await pagina.waitForSelector(`${t("catalogo-grupo")}[data-grupo="interesse"]`);

  // Exportar: texto com o que está na tela, CSV com cabeçalho e uma linha por item.
  await pagina.locator(t("catalogo-exportar")).click();
  await pagina.waitForSelector(t("catalogo-baixar"));
  const texto = await pagina.locator(t("catalogo-texto")).inputValue();
  assert.match(texto, /Meu máximo: R\$ 310\.000,00/);
  assert.ok(!texto.includes("estrada municipal"), "anotações não vão no resumo");
  await conferirTela(pagina, `${nome}: exportar`);
  await foto(`${nome}-10-exportar`);
  let csv;
  if (modo === "artefato") {
    await pagina.locator(t("catalogo-baixar")).click();
    // O primeiro arquivo foi o do calendário.
    await pagina.waitForFunction(() => window.__falso.downloads.length === 2);
    csv = await pagina.evaluate(() => window.__falso.downloads[1]);
    assert.equal(csv.filename, "catalogo-garimpo-2026-12-29.csv");
    csv = csv.data;
  } else {
    const [arquivo] = await Promise.all([pagina.waitForEvent("download"), pagina.locator(t("catalogo-baixar")).click()]);
    assert.equal(arquivo.suggestedFilename(), "catalogo-garimpo-2026-12-29.csv");
    csv = readFileSync(await arquivo.path(), "utf8");
  }
  await pagina.getByText("Planilha do catálogo salva: catalogo-garimpo-2026-12-29.csv").waitFor();
  assert.equal(csv.trim().split("\r\n").length, 10);
  assert.match(csv, /estrada municipal/);
  await pagina.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await pagina.locator(t("catalogo-copiar")).click();
  await pagina.getByText(/Resumo do catálogo copiado \(\d+ imóveis\)/).waitFor();
  assert.equal(await pagina.evaluate(() => navigator.clipboard.readText()), texto);
  await pagina.keyboard.press("Escape");

  // "Ler" leva à análise e tira o alerta.
  await pagina.locator(`${t("catalogo-alerta")}[data-tipo="dd"] ${t("catalogo-alerta-acao")}`).click();
  await pagina.waitForFunction(() => location.hash === "#dd-demo-007");
  await gravado(pagina, modo, "catalogo/demo-007", (d) => d.alertas_vistos?.dd === "2026-12-29T07:45:00-03:00", `${nome}: análise lida`);

  if (modo === "artefato") assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), [], "uso proibido do banco");
  assert.deepEqual(problemas, [], `${nome}: erros de console ou pedidos com falha`);
  await fechar();
  console.log(`ok: ${nome}`);
}

/** Vistos recentemente: a visita é registrada pela rota; a lista aparece mesmo com o catálogo vazio. */
async function vistos({ abrir }, modo, tema, tela) {
  const nome = `catalogo-vistos-${modo}-${tela.width}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela });
  await pagina.waitForSelector(t("cartao"));
  const ir = (hash) => pagina.evaluate((h) => (location.hash = h), hash);
  const lista = () => pagina.locator(t("visto")).evaluateAll((l) => l.map((e) => e.dataset.id));
  const gravados = (n) => gravado(pagina, modo, "config/app", (d) => (d?.vistos ?? []).length === n, `${nome}: ${n} vistos`);
  await ir("#catalogo");
  await pagina.waitForSelector(t("catalogo-vazio"));
  assert.equal(await pagina.locator(t("vistos")).count(), 0);

  for (const id of ["demo-001", "demo-005", "nao-existe", "demo-007"]) {
    await ir(`#imovel-${id}`);
    await pagina.waitForSelector(t("tela-detalhe"));
    await pagina.waitForTimeout(60);
  }
  let doc = await gravados(3);
  assert.deepEqual(doc.vistos.map((v) => v.id), ["demo-007", "demo-005", "demo-001"], "imóvel que não existe não entra");
  // Voltar logo ao mesmo imóvel não grava outra vez.
  await ir("#catalogo");
  await ir("#imovel-demo-001");
  await pagina.waitForTimeout(700);
  assert.deepEqual((await ler(pagina, modo, "config/app")).vistos, doc.vistos);

  await ir("#catalogo");
  await pagina.waitForSelector(t("vistos"));
  assert.equal(await pagina.locator(t("catalogo-vazio")).count(), 1, "aparece abaixo do estado vazio");
  assert.deepEqual(await lista(), ["demo-007", "demo-005", "demo-001"]);
  const hoje = pagina.locator(`${t("visto")}[data-id="demo-005"]`);
  assert.match(await hoje.innerText(), /hoje[\s\S]*R\$ 290 mil/);
  await conferirTela(pagina, nome);
  await foto(nome);

  // Limpar e desfazer.
  await pagina.locator(t("vistos-limpar")).click();
  await pagina.waitForSelector(t("vistos"), { state: "detached" });
  await gravados(0);
  await pagina.getByRole("button", { name: "Desfazer" }).click();
  await pagina.waitForSelector(t("vistos"));
  await gravados(3);

  // Acompanhar tira da lista de vistos, põe no catálogo e acende o aviso da aba.
  assert.equal(await pagina.locator(`${t("aba-catalogo")} .aba-ponto`).count(), 0);
  await hoje.locator(t("visto-acompanhar")).click();
  await pagina.waitForSelector(`${t("decisao")}[data-id="demo-005"]`);
  assert.deepEqual(await lista(), ["demo-007", "demo-001"]);
  await pagina.waitForSelector(`${t("aba-catalogo")} .aba-ponto`);
  assert.equal(await pagina.locator(t("aba-catalogo")).getAttribute("aria-label"), "Catálogo, 1 item precisa de decisão");
  await pagina.locator(`${t("visto")}[data-id="demo-001"] ${t("visto-link")}`).click();
  await pagina.waitForFunction(() => location.hash === "#imovel-demo-001");

  // Mais de um minuto depois, a nova visita leva o imóvel para o alto.
  await ir("#catalogo");
  await pagina.clock.fastForward(61000);
  await ir("#imovel-demo-001");
  await gravado(pagina, modo, "config/app", (d) => d.vistos[0].id === "demo-001", `${nome}: nova visita`);
  if (modo === "artefato") assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), [], "uso proibido do banco");
  assert.deepEqual(problemas, [], nome);
  await fechar();

  // Aberto direto no imóvel: conta como visita.
  const direto = await abrir({ modo, tema, tela, hash: "#imovel-demo-004" });
  await gravado(direto.pagina, modo, "config/app", (d) => d?.vistos?.[0]?.id === "demo-004", `${nome}: aberto direto`);
  assert.deepEqual(direto.problemas, []);
  await direto.fechar();
  console.log(`ok: ${nome}`);
}

/** Lance menor em outro anúncio: cartão, folha e planilha; e em "Leilões próximos". */
async function lanceMenor({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({
    tela: ESTREITA,
    hash: "#ajustes",
    antes: (p) =>
      p.context().route("**/data/imoveis.json*", async (rota) => {
        const resposta = await rota.fetch();
        const corpo = await resposta.json();
        const lista = Array.isArray(corpo) ? corpo : corpo.imoveis;
        lista.find((i) => i.id === "demo-005").lance_divergente = { lance_min: 250000, fonte: "Leiloeiro Teste", url: "https://www.example.com/outro", data: null };
        await rota.fulfill({ response: resposta, json: corpo });
      }),
  });
  await semear(pagina, "web", { "catalogo/demo-005": item("demo-005"), "catalogo/demo-004": item("demo-004") });
  await pagina.evaluate(() => (location.hash = "#catalogo"));
  await pagina.locator(`${t("decisao")}[data-id="demo-005"] ${t("decisao-aviso")}`).getByText(/lance menor: R\$\s250\.000,00/).waitFor();
  await pagina.locator(`${t("catalogo-visao")} [data-valor="etapas"]`).click();
  const aviso = cartao(pagina, "demo-005").locator(t("lance-divergente"));
  await aviso.waitFor();
  assert.match(await aviso.innerText(), /Outro anúncio com lance menor: R\$\s250\.000,00 \(Leiloeiro Teste\)/);
  assert.equal(await pagina.locator(t("lance-divergente")).count(), 1);
  await foto("catalogo-lance-menor");
  await cartao(pagina, "demo-005").locator(t("catalogo-etapa")).click();
  assert.equal(await pagina.locator(t("catalogo-anuncio-menor")).getAttribute("href"), "https://www.example.com/outro");
  await conferirTela(pagina, "folha com lance menor");
  await pagina.keyboard.press("Escape");
  await pagina.evaluate(() => (location.hash = "#novidades"));
  await pagina.waitForSelector(`${t("linha-imovel")}[data-id="demo-005"] ${t("lance-divergente")}`);
  assert.deepEqual(problemas, []);
  await fechar();
  console.log("ok: catalogo, lance menor em outro anúncio");
}

/** Dados fora do ar, regras fora do ar, banco mudo e cópia bloqueada. */
async function falhas({ abrir }) {
  const a = await abrir({ tela: ESTREITA, hash: "#ajustes" });
  await semear(a.pagina, "web", DOCUMENTOS);
  await a.pagina.route("**/data/*.json", (rota) => rota.abort());
  await a.pagina.goto("about:blank");
  await a.pagina.goBack();
  await a.pagina.evaluate(() => (location.hash = "#catalogo"));
  await a.pagina.waitForSelector(t("catalogo-erro-dados"));
  assert.equal(await cartao(a.pagina, "demo-007").count(), 1, "o que está guardado continua à vista");
  assert.ok(!(await alertas(a.pagina)).includes("saiu"), "sem dados não se diz que o imóvel saiu");
  await conferirTela(a.pagina, "erro de dados");
  await a.foto("catalogo-erro-dados");
  await cartao(a.pagina, "ld-saiu").locator(t("catalogo-checklist")).click();
  await a.pagina.waitForSelector(t("catalogo-checklist-erro"));
  await a.foto("catalogo-erro-regras");
  await a.pagina.keyboard.press("Escape");
  await a.pagina.unroute("**/data/*.json");
  await a.pagina.getByRole("button", { name: "Tentar de novo" }).click();
  await a.pagina.waitForSelector(t("catalogo-erro-dados"), { state: "detached" });
  // Só as falhas provocadas (arquivos de data/) são toleradas.
  const outras = a.problemas.filter((p) => !/data\/\w+\.json|Failed to load resource/.test(p));
  assert.deepEqual(outras, []);
  await a.fechar();

  const b = await abrir({ modo: "artefato", tela: ESTREITA, hash: "#catalogo", parametros: "&db=mudo" });
  await b.pagina.waitForSelector('.tela-catalogo [role="status"]');
  await b.foto("catalogo-carregando");
  assert.equal(await b.pagina.locator(t("catalogo-vazio")).count(), 0, "não dizer vazio antes de saber");
  await b.pagina.waitForSelector(t("catalogo-sem-banco"), { timeout: 25000 });
  await b.foto("catalogo-sem-banco");
  assert.deepEqual(b.problemas, []);
  await b.fechar();

  // Escrita recusada: o que foi digitado continua no campo e a folha diz que não salvou.
  const c = await abrir({ modo: "artefato", tela: ESTREITA, hash: "#catalogo" });
  await semear(c.pagina, "artefato", DOCUMENTOS);
  await cartao(c.pagina, "demo-009").locator(t("catalogo-etapa")).click();
  await c.pagina.evaluate(() => window.__falso.modo("somente_leitura"));
  await c.pagina.locator(t("catalogo-notas")).fill("Não perder isto");
  await c.pagina.waitForFunction((s) => document.querySelector(s).textContent === "Não salvo", t("catalogo-situacao"));
  assert.equal(await c.pagina.locator(t("catalogo-notas")).inputValue(), "Não perder isto");
  await c.foto("catalogo-nao-salvo");
  assert.deepEqual(c.problemas, []);
  await c.fechar();

  // Sem downloads no artefato: só copiar.
  const d = await abrir({ modo: "artefato", tela: ESTREITA, hash: "#catalogo", parametros: "&downloads=nulo" });
  await semear(d.pagina, "artefato", DOCUMENTOS);
  await d.pagina.locator(t("catalogo-exportar")).click();
  await d.pagina.getByText("Este ambiente não permite salvar arquivos.").waitFor();
  assert.equal(await d.pagina.locator(t("catalogo-baixar")).count(), 0);
  assert.deepEqual(d.problemas, []);
  await d.fechar();
  console.log("ok: catalogo, falhas previstas");
}

await comNavegador(async (f) => {
  const so = process.argv[2];
  if (!so || so === "falhas") await falhas(f);
  if (so === "falhas") return;
  if (!so || so === "vistos") {
    await vistos(f, "web", "light", ESTREITA);
    await vistos(f, "artefato", "dark", LARGA);
    await lanceMenor(f);
  }
  if (so === "vistos") return;
  await percorrer(f, "web", "light", ESTREITA);
  if (so === "um") return;
  await percorrer(f, "artefato", "dark", ESTREITA);
  await percorrer(f, "artefato", "light", LARGA);
  await percorrer(f, "web", "dark", LARGA);
});
