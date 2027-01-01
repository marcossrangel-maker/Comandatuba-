/**
 * Detalhe do imóvel: fluxo principal nos modos web e artefato, claro e escuro, em 360 e 1280 px, mais alertas com
 * procedência, data de outro anúncio, conferência na página do leiloeiro, painel de acompanhamento, calculadora de custos, pedido de análise, processo informado, estados de carregando, vazio, erro, fotos com falha, catálogo de regras fora do ar e imóvel inexistente.
 * Rodar: node app/tests/e2e/detalhe.mjs        (imagens em app/tests/saida/, prefixo "detalhe-")
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const PEQUENO = { width: 360, height: 780 };
const LARGO = { width: 1280, height: 860 };
const BASE = JSON.parse(readFileSync(new URL("../../data/imoveis.json", import.meta.url), "utf8"));
// Os textos do catálogo mudam com a revisão jurídica: aqui eles são comparados com o arquivo, nunca com frase fixa.
const CATALOGO = JSON.parse(readFileSync(new URL("../../data/regras.json", import.meta.url), "utf8"));
const regraDe = (id) => CATALOGO.regras.find((r) => r.id === id);
const semEspaco = (texto) => texto.replace(/\s+/g, " ").trim();

/** Regra de um imóvel: só o que vale para o tipo de venda dele, o resto recolhido, e pendências com link curto. */
async function regraPorTipo({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tema: "dark", tela: PEQUENO, hash: "#imovel-demo-007" });
  const regra = regraDe("ocupado");
  await pagina.locator(`${t("ponto")}[data-sinal="ocupado"]`).click();
  await pagina.waitForSelector(t("bloco-regra"));
  const partes = regra.por_que_partes ?? [];
  const daqui = partes.filter((p) => !p.modalidades || p.modalidades.includes("judicial"));
  const esperado = daqui.length ? daqui.map((p) => p.texto).join(" ") : regra.por_que_importa;
  assert.equal(semEspaco(await pagina.locator(t("por-que-importa")).innerText()), semEspaco(esperado));
  // o bloco recolhido junta o que só vale em outros tipos de venda, de "por que importa" e de "o que fazer"
  const fazer = regra.o_que_fazer_partes ?? [];
  const deOutros = partes.length - daqui.length + fazer.filter((p) => p.modalidades && !p.modalidades.includes("judicial")).length;
  const outras = pagina.locator(t("outros-tipos-de-venda"));
  assert.equal(await outras.count(), deOutros > 0 ? 1 : 0);
  if (await outras.count()) {
    assert.match(await outras.locator("summary").innerText(), new RegExp(`Em outros tipos de venda \\(${deOutros}\\)`));
    assert.equal(await outras.evaluate((d) => d.open), false);
    await outras.locator("summary").click();
  }
  const falta = pagina.locator(t("abrir-falta-conferir"));
  assert.match(await falta.locator("summary").innerText(), new RegExp(`O que falta conferir \\(${regra.confirmar.length}\\)`));
  assert.equal(await falta.evaluate((d) => d.open), false);
  await falta.locator("summary").click();
  assert.equal(await falta.locator("li").count(), regra.confirmar.length);
  assert.doesNotMatch(await falta.innerText(), /https?:/, "endereço no meio da frase vira link curto");
  for (const link of await falta.locator("a").all()) {
    assert.equal(await link.getAttribute("target"), "_blank");
    assert.match(await link.innerText(), /^abrir a fonte/);
  }
  // Cada pendência começa por uma linha curta, com o link junto dela; o resto do texto vem abaixo, menor.
  for (const item of await falta.locator("li:has(a)").all()) {
    assert.equal(await item.evaluate((li) => Boolean(li.querySelector("a ~ .ref-pendencia-resto"))), true);
  }
  assert.doesNotMatch(await pagina.locator(t("folha-regra")).textContent(), /releia na fonte/);
  await conferirTela(pagina, "regra por tipo de venda");
  await falta.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await foto("detalhe-regra-por-tipo");

  // "preço vil" no texto do catálogo abre a explicação.
  await pagina.keyboard.press("Escape");
  await pagina.locator(`${t("ponto")}[data-sinal="preco_vil_risco"]`).click();
  await pagina.locator(`${t("folha-regra")} ${t("termo-preco_vil")}`).first().click();
  await pagina.waitForSelector(t("glossario-preco_vil"));
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Troca a lista de imóveis servida e recarrega. */
async function comImoveis(pagina, mudar) {
  const lista = mudar(structuredClone(BASE));
  await pagina.route("**/data/imoveis.json", (rota) => rota.fulfill({ json: lista }));
  await pagina.reload();
}

async function conferirTela(pagina, onde) {
  const achados = await pagina.evaluate(() => {
    const folha = [...document.querySelectorAll(".folha-corpo")].pop();
    const area = folha ?? document.getElementById("principal");
    const raiz = folha ? folha.closest(".folha") : document.querySelector(".tela");
    const pequenos = [];
    for (const el of raiz.querySelectorAll("button, a[href], input, textarea")) {
      // Palavra do glossário no meio do texto: a área de toque é ampliada por um pseudoelemento.
      if (el.classList.contains("termo")) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0) continue;
      if (r.height < 43.5 || r.width < 43.5) pequenos.push(`${el.className || el.tagName} ${r.width}x${r.height}`);
    }
    // Texto que passa da largura do próprio elemento, fora de áreas que rolam de propósito.
    // A área de toque dos termos e o texto do leitor de tela não são texto à vista: saem da medida.
    const medida = document.head.appendChild(document.createElement("style"));
    medida.textContent = ".termo::after, .termo .so-leitor { display: none }";
    const cortados = [...raiz.querySelectorAll("p, span, strong, dt, dd, h2, h3")]
      .filter((el) => el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 1 && !el.closest(".so-leitor, .folha-titulo, .detalhe-painel-apoio"))
      .map((el) => `${el.className}: ${el.textContent.slice(0, 40)}`);
    medida.remove();
    return {
      sobra: area.scrollWidth - area.clientWidth,
      pequenos,
      cortados,
      h1: document.querySelectorAll("h1").length,
      travessao: raiz.textContent.includes("\u2014"),
    };
  });
  assert.ok(achados.sobra <= 0, `${onde}: conteúdo ${achados.sobra}px mais largo que a tela`);
  assert.deepEqual(achados.pequenos, [], `${onde}: alvos de toque pequenos`);
  assert.deepEqual(achados.cortados, [], `${onde}: texto cortado`);
  assert.equal(achados.h1, 1, `${onde}: um h1 por tela`);
  assert.equal(achados.travessao, false, `${onde}: travessão no texto`);
}

/** Texto visível, sem o que só o leitor de tela ouve. */
const semLeitor = async (pagina, seletor) =>
  semEspaco(
    await pagina.locator(seletor).first().evaluate((el) => {
      const copia = el.cloneNode(true);
      copia.querySelectorAll(".so-leitor").forEach((x) => x.remove());
      return copia.textContent;
    }),
  );

/** No fim da rolagem, a barra não pode cobrir a última linha; no meio, fica presa na base. */
async function conferirBarra(pagina, onde) {
  const medir = () =>
    pagina.evaluate(() => {
      const barra = document.querySelector(".detalhe-barra").getBoundingClientRect();
      const conteudo = document.querySelector(".detalhe-conteudo").getBoundingClientRect();
      return { topo: barra.top, base: barra.bottom, conteudo: conteudo.bottom, altura: innerHeight };
    });
  const rolar = (fim) =>
    pagina.evaluate((f) => {
      const p = document.getElementById("principal");
      p.scrollTop = f ? p.scrollHeight : 300;
    }, fim);
  await rolar(false);
  let m = await medir();
  assert.ok(Math.abs(m.base - m.altura) <= 1, `${onde}: barra fora da base (${m.base} de ${m.altura})`);
  await rolar(true);
  m = await medir();
  assert.ok(Math.abs(m.base - m.altura) <= 1, `${onde}: barra fora da base no fim (${m.base} de ${m.altura})`);
  assert.ok(m.conteudo <= m.topo + 1, `${onde}: a barra cobre o fim do conteúdo`);
}

/** Fotografa a página inteira em pedaços da altura da tela. */
async function fotografarTudo(pagina, foto, nome) {
  const passos = await pagina.evaluate(() => {
    const p = document.getElementById("principal");
    return Math.ceil(p.scrollHeight / (p.clientHeight - 150));
  });
  for (let i = 0; i < passos; i++) {
    await pagina.evaluate((n) => {
      const p = document.getElementById("principal");
      p.scrollTop = n * (p.clientHeight - 150);
    }, i);
    await foto(`${nome}-${i + 1}`);
  }
}

async function fluxo({ abrir }, modo, tema) {
  const nome = `detalhe-${modo}-${tema === "dark" ? "escuro" : "claro"}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela: PEQUENO, hash: "#imovel-demo-007", reduzido: true });
  await pagina.waitForSelector(t("ponto"));
  await pagina.waitForSelector('.detalhe-heroi .vinheta[data-desenhada="sim"]');
  assert.equal(await pagina.locator("h1").innerText(), "Sítio em São Luiz do Paraitinga");
  assert.match(await semLeitor(pagina, t("selo-leilao")), /^Judicial · 2ª praça$/);
  assert.match(await pagina.locator(t("lugar")).innerText(), /São Luiz do Paraitinga, SP · \d+ km/);

  // Ordem das seções da especificação.
  const secoes = await pagina.locator(".detalhe-secao").evaluateAll((l) => l.map((s) => s.dataset.teste.replace("secao-", "")));
  assert.deepEqual(secoes, ["fatos", "leilao", "nota", "pontos", "custos", "dd", "documentos", "descricao", "historico"]);

  assert.equal(await pagina.locator(t("praca-passada")).count(), 1);
  const proxima = await pagina.locator(t("praca-proxima")).innerText();
  assert.match(proxima, /2ª praça/);
  assert.match(proxima, /em 9 dias/);
  assert.match(proxima, /R\$ 180\.000,00/);
  assert.match(proxima, /40% da avaliação/);
  assert.match(await pagina.locator(t("secao-nota")).innerText(), /Não é recomendação de compra/);
  assert.match(await pagina.locator(t("secao-historico")).innerText(), /caiu de R\$\s450\.000,00 para R\$\s180\.000,00/);
  await conferirTela(pagina, nome);
  await conferirBarra(pagina, nome);
  await fotografarTudo(pagina, foto, nome);

  // Pontos de atenção: resumo no alto leva à seção; a linha abre a explicação do catálogo de regras.
  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 0));
  await pagina.locator(t("resumo-pontos")).click();
  await pagina.waitForFunction(() => {
    const y = document.querySelector('[data-teste="secao-pontos"]').getBoundingClientRect().top;
    return y >= 0 && y < 200;
  });
  assert.equal(await pagina.locator(t("ponto")).first().getAttribute("data-sinal"), "fracao_ideal");
  await pagina.locator(t("ponto")).first().click();
  await pagina.waitForSelector(`${t("folha-regra")} ${t("bloco-regra")}`);
  const folha = await pagina.locator(t("folha-regra")).textContent();
  assert.ok(folha.includes(CATALOGO.regras.find((r) => r.sinal === "fracao_ideal").base_legal[0].ref), "a folha deveria trazer a base legal");
  assert.match(folha, /De onde veio/);
  await foto(`${nome}-regra`);
  await pagina.locator(`${t("folha-regra")} ${t("folha-fechar")}`).click();
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });

  // Links: só https, em outra janela, e o portal vem do catálogo.
  const links = await pagina.locator(`${t("secao-documentos")} a`).evaluateAll((l) => l.map((a) => [a.protocol, a.target, a.rel]));
  assert.ok(links.length >= 4);
  for (const l of links) assert.deepEqual(l, ["https:", "_blank", "noopener noreferrer"]);
  assert.match(await pagina.locator(t("consulta-autos_processo")).getAttribute("href"), /^https:\/\/esaj\.tjsp\.jus\.br\//);

  // Descrição recolhida.
  const ler = pagina.locator(t("ler-mais"));
  if (await ler.count()) {
    await ler.click();
    assert.equal(await ler.getAttribute("aria-expanded"), "true");
    await ler.click();
  }

  // Calendário.
  if (modo === "artefato") {
    await pagina.locator(t("calendario")).click();
    await pagina.waitForFunction(() => window.__falso.downloads.length === 1);
    const arquivo = await pagina.evaluate(() => window.__falso.downloads[0]);
    assert.equal(arquivo.filename, "leilao-demo-007.ics");
    assert.match(String(arquivo.data), /DTSTART:20270107T170000Z/);
  } else {
    const [baixado] = await Promise.all([pagina.waitForEvent("download"), pagina.locator(t("calendario")).click()]);
    assert.equal(baixado.suggestedFilename(), "leilao-demo-007.ics");
  }
  await pagina.waitForSelector(".aviso");
  await foto(`${nome}-aviso`);

  // Acompanhar, mudar a etapa, recarregar e deixar de acompanhar.
  await pagina.locator(t("acompanhar")).click();
  await pagina.waitForSelector(t("etapa-atual"));
  assert.equal(await pagina.locator(t("coracao")).getAttribute("aria-pressed"), "true");
  assert.match(await pagina.locator(t("etapa-atual")).innerText(), /Etapa:\s+Interesse/);
  await pagina.locator(t("etapa-atual")).click();
  await pagina.waitForSelector(t("folha-etapa"));
  await conferirTela(pagina, `${nome}, etapa`);
  await foto(`${nome}-etapa`);
  await pagina.locator(t("etapa-analise")).click();
  await pagina.waitForSelector(t("folha-etapa"), { state: "detached" });
  assert.match(await pagina.locator(t("etapa-atual")).innerText(), /Em análise/);
  await conferirTela(pagina, `${nome}, acompanhando`);
  await foto(`${nome}-acompanhando`);
  await pagina.waitForTimeout(900);
  await pagina.reload();
  await pagina.waitForSelector(t("etapa-atual"));
  assert.match(await pagina.locator(t("etapa-atual")).innerText(), /Em análise/);
  await pagina.locator(t("etapa-atual")).click();
  await pagina.locator(t("deixar-de-acompanhar")).click();
  await pagina.waitForSelector(t("acompanhar"));
  assert.equal(await pagina.locator(t("coracao")).getAttribute("aria-pressed"), "false");
  if (modo === "artefato") assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);

  assert.deepEqual(problemas, []);
  await fechar();
}

/** Copiar: com permissão avisa; sem ela, abre a folha com o texto. */
async function copiar({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tela: PEQUENO, hash: "#imovel-demo-001", parametros: "&downloads=nulo" });
  await pagina.evaluate(() => {
    window.__copiado = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async (texto) => (window.__negar ? Promise.reject(new Error("negado")) : void window.__copiado.push(texto)) },
    });
  });
  await pagina.waitForSelector(t("secao-leilao"));
  // Sem a capacidade de download, só resta copiar.
  await pagina.waitForSelector(t("calendario"), { state: "detached" });
  await pagina.locator(t("copiar-data")).click();
  await pagina.waitForSelector(".aviso");
  await pagina.locator(t("copiar-processo")).click();
  await pagina.locator(t("copiar-link")).click();
  const copiado = await pagina.evaluate(() => window.__copiado);
  assert.match(copiado[0], /^Leilão, 2ª praça: Sítio em Atibaia\ndomingo, 3 de janeiro de 2027, às 14h/);
  assert.equal(copiado[1], "1001234-56.2024.8.26.0048");
  assert.equal(copiado[2], "https://www.example.com/lotes/demo-001");
  await pagina.evaluate(() => (window.__negar = true));
  await pagina.locator(t("copiar-link")).click();
  await pagina.waitForSelector(t("folha-copiar"));
  assert.equal(await pagina.locator(`${t("folha-copiar")} textarea`).inputValue(), "https://www.example.com/lotes/demo-001");
  await conferirTela(pagina, "copiar à mão");
  await foto("detalhe-copiar");
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Tela larga: a barra vira cartão ao lado. */
async function telaLarga({ abrir }, modo, tema) {
  const nome = `detalhe-1280-${tema === "dark" ? "escuro" : "claro"}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela: LARGO, hash: "#imovel-demo-019" });
  await pagina.waitForFunction((s) => document.querySelector(s)?.naturalWidth > 0, t("detalhe-foto"));
  await conferirTela(pagina, nome);
  await foto(`${nome}-1`);
  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 900));
  const m = await pagina.evaluate(() => {
    const b = document.querySelector(".detalhe-barra").getBoundingClientRect();
    const c = document.querySelector(".detalhe-conteudo").getBoundingClientRect();
    return { esquerda: b.left, direita: c.right, topo: b.top, base: b.bottom, altura: innerHeight };
  });
  assert.ok(m.esquerda >= m.direita, `${nome}: o cartão de lance deveria ficar ao lado`);
  assert.ok(m.topo > 56 && m.base < m.altura, `${nome}: o cartão de lance deveria acompanhar a rolagem`);
  await foto(`${nome}-2`);
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Variações dos dados: sem praça, sem valores, encerrado, hoje, tablet. */
async function variacoes({ abrir }) {
  const casos = [
    ["demo-006", "venda", (texto) => assert.match(texto, /Preço de venda[\s\S]*O anúncio não informa prazo/)],
    ["demo-017", "incompleto", (texto) => assert.match(texto, /Área\s+Não informada[\s\S]*Avaliação\s+(\(ver o que é\)\s+)?Não informada/)],
    ["demo-012", "arrematado", (texto) => assert.match(texto, /Arrematado[\s\S]*Maior lance já dado/)],
    ["demo-005", "hoje", (texto) => assert.match(texto, /hoje[\s\S]*faltam 5 h|hoje[\s\S]*faltam 6 h/)],
    ["demo-009", "caro", (texto) => assert.match(texto, /R\$ 16\.000\.000,00/)],
    ["demo-015", "sem-data", (texto) => assert.match(texto, /Data a confirmar/)],
  ];
  for (const [id, rotulo, conferir] of casos) {
    const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: `#imovel-${id}` });
    await pagina.waitForSelector(t("secao-documentos"));
    await pagina.waitForFunction(() => !document.querySelector(".detalhe-conteudo .esqueleto"));
    conferir(await pagina.locator(".tela-detalhe").innerText());
    await conferirTela(pagina, rotulo);
    await conferirBarra(pagina, rotulo);
    await pagina.evaluate(() => document.querySelector('[data-teste="secao-fatos"]').scrollIntoView());
    await foto(`detalhe-${rotulo}`);
    assert.deepEqual(problemas, []);
    await fechar();
  }
  const { pagina, problemas, foto, fechar } = await abrir({ tela: { width: 768, height: 1024 }, hash: "#imovel-demo-001" });
  await pagina.waitForSelector('.detalhe-heroi .vinheta[data-desenhada="sim"]');
  await conferirTela(pagina, "tablet");
  await conferirBarra(pagina, "tablet");
  await pagina.evaluate(() => document.querySelector('[data-teste="secao-nota"]').scrollIntoView());
  await foto("detalhe-tablet");
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Carrossel, foto que falha, título longo, outras fontes e processo de outro tribunal. */
async function fotosEExtremos({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-019" });
  await pagina.waitForSelector(t("detalhe-foto"));
  problemas.length = 0;
  await comImoveis(pagina, (lista) => {
    const i = lista.find((x) => x.id === "demo-019");
    i.fotos = ["fotos/quebrada.webp", "fotos/demo-019.webp", "fotos/demo-020.webp"];
    i.titulo = "DIREITOS SOBRE O IMÓVEL RURAL DENOMINADO SÍTIO SANTA TEREZINHA, COM ÁREA DE 4,8 HECTARES, SITUADO NO BAIRRO DO CARMO, SÃO ROQUE/SP";
    i.descricao = "Linha de texto do anúncio, longa o bastante para passar de quatro linhas na tela do celular. ".repeat(8);
    i.processo = "0001234-56.2022.5.15.0108";
    i.url = "javascript:alert(1)";
    i.sinais = ["ocupado", "sinal_que_nao_existe"];
    i.outras_fontes = [{ fonte: "outra", url: "https://www.example.org/x" }, { fonte: "ruim", url: "http://example.org" }];
    i.docs = [
      { tipo: "laudo", url: "https://www.example.com/laudo.pdf" },
      { tipo: "matricula", url: "https://www.example.com/m.pdf" },
      { tipo: "edital", url: "https://www.example.com/e.pdf" },
    ];
    return lista;
  });
  await pagina.waitForFunction((s) => document.querySelectorAll(s).length === 2, t("detalhe-foto"));
  assert.match(await pagina.locator(t("foto-contador")).innerText(), /1\/2/);
  await pagina.waitForFunction((s) => document.querySelector(s)?.naturalWidth > 0, t("detalhe-foto"));
  await foto("detalhe-fotos");
  await pagina.locator(t("foto-proxima")).click();
  await pagina.waitForFunction((s) => /2\/2/.test(document.querySelector(s).textContent), t("foto-contador"));
  assert.equal(await pagina.locator(t("foto-proxima")).isDisabled(), true);

  await pagina.waitForSelector(t("ponto"));
  assert.equal(await pagina.locator(t("ponto")).count(), 1);
  assert.equal(await pagina.locator(`${t("pontos-simples")} li`).count(), 1);
  assert.equal(await pagina.locator(t("site-leiloeiro")).count(), 0, "endereço que não é https não vira link");
  assert.equal(await pagina.locator(t("copiar-link")).count(), 0);
  assert.equal(await pagina.locator(t("consulta-autos_processo")).count(), 0, "processo de outro tribunal não vai para o TJSP");
  assert.equal(await pagina.locator(t("outra-fonte")).count(), 1);
  assert.equal(await pagina.locator(t("docs-ausentes")).count(), 0);
  const ler = pagina.locator(t("ler-mais"));
  const altura = () => pagina.locator(".detalhe-descricao").evaluate((e) => e.clientHeight);
  const antes = await altura();
  await ler.click();
  assert.ok((await altura()) > antes);
  await conferirTela(pagina, "extremos");
  await pagina.locator(t("secao-documentos")).scrollIntoViewIfNeeded();
  await pagina.evaluate(() => document.querySelector('[data-teste="secao-documentos"]').scrollIntoView());
  await foto("detalhe-extremos");
  assert.ok(problemas.every((p) => /quebrada\.webp|404/.test(p)), problemas.join(" | "));
  problemas.length = 0;

  // Todas as fotos falham: volta a vinheta grande.
  await pagina.unroute("**/data/imoveis.json");
  await comImoveis(pagina, (lista) => {
    lista.find((x) => x.id === "demo-019").fotos = ["fotos/quebrada.webp"];
    return lista;
  });
  await pagina.waitForSelector(".detalhe-heroi > .vinheta");
  assert.ok(problemas.every((p) => /quebrada\.webp|404/.test(p)), problemas.join(" | "));
  problemas.length = 0;
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Catálogo de regras fora do ar: rótulos, aviso e nova tentativa. */
async function semRegras({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-007" });
  await pagina.waitForSelector(t("ponto"));
  await pagina.route("**/data/regras.json", (rota) => rota.fulfill({ status: 500, body: "" }));
  await pagina.reload();
  await pagina.waitForSelector(t("pontos-simples"));
  const texto = await pagina.locator(t("secao-pontos")).innerText();
  assert.match(texto, /Fração ideal/);
  assert.match(texto, /não pôde ser carregada/);
  await pagina.evaluate(() => document.querySelector('[data-teste="secao-pontos"]').scrollIntoView());
  await foto("detalhe-sem-regras");
  assert.equal(await pagina.locator(t("custos-lance")).inputValue(), "180.000");
  assert.equal(await pagina.locator(t("custos-total")).count(), 0);
  await conferirTela(pagina, "sem regras");
  await ver(pagina, "secao-custos");
  await foto("detalhe-custos-sem-regras");
  await pagina.unroute("**/data/regras.json");
  await pagina.locator(t("tentar-regras")).click();
  await pagina.waitForSelector(t("ponto"));
  await pagina.waitForSelector(t("custos-total"));
  assert.ok(problemas.every((p) => /regras\.json|500/.test(p)), problemas.join(" | "));
  await fechar();
}

/** Imóvel inexistente, com e sem resumo guardado; carregando; dados com erro. */
async function ausentes({ abrir }, tema) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tema, tela: PEQUENO, hash: "#imovel-sumiu-1" });
  await pagina.waitForSelector(t("nao-encontrado"));
  await conferirTela(pagina, "inexistente");
  await foto(`detalhe-inexistente-${tema}`);
  await pagina.evaluate(() =>
    window.__falso.definir("catalogo/sumiu-1", {
      id: "sumiu-1",
      etapa: "analise",
      lance_max: 400000,
      resumo: {
        titulo: "Sítio em Cunha",
        municipio: "Cunha",
        area_ha: 12,
        lance_min: 350000,
        proxima_data: "2026-12-10T14:00:00-03:00",
        url: "https://www.example.com/sumiu",
      },
    }),
  );
  await pagina.waitForSelector(t("secao-resumo-guardado"));
  assert.match(await pagina.locator(t("secao-resumo-guardado")).innerText(), /R\$ 350\.000,00[\s\S]*R\$ 400\.000,00/);
  await conferirTela(pagina, "resumo guardado");
  await foto(`detalhe-resumo-guardado-${tema}`);
  await pagina.locator(t("etapa-atual")).click();
  await pagina.waitForSelector(t("folha-etapa"));
  await pagina.locator(t("deixar-de-acompanhar")).click();
  await pagina.waitForSelector(t("secao-resumo-guardado"), { state: "detached" });
  assert.deepEqual(problemas, []);

  // Carregando.
  let soltar;
  const espera = new Promise((r) => (soltar = r));
  await pagina.route("**/data/imoveis.json", async (rota) => {
    await espera;
    await rota.continue();
  });
  await pagina.evaluate(() => (location.hash = "#imovel-demo-001"));
  await pagina.reload();
  await pagina.waitForSelector(t("detalhe-carregando"));
  await foto(`detalhe-carregando-${tema}`);
  soltar();
  await pagina.waitForSelector(t("secao-fatos"));
  assert.deepEqual(problemas, []);

  // Erro.
  await pagina.unroute("**/data/imoveis.json");
  await pagina.route("**/data/imoveis.json", (rota) => rota.fulfill({ status: 500, body: "" }));
  await pagina.reload();
  await pagina.waitForSelector(".detalhe-estreita .estado-vazio");
  await foto(`detalhe-erro-${tema}`);
  assert.ok(problemas.every((p) => /imoveis\.json|500/.test(p)), problemas.join(" | "));
  await fechar();
}

const ver = (pagina, nome) => pagina.evaluate((n) => document.querySelector(`[data-teste="${n}"]`).scrollIntoView(), nome);
const lerFalso = (pagina, caminho) => pagina.evaluate((c) => window.__falso.ler(c), caminho);

/** Calculadora: total, edição, limite, parcelamento e onde os valores ficam guardados. */
async function custos({ abrir }, modo, tema, tela) {
  const nome = `detalhe-custos-${tela.width}-${tema === "dark" ? "escuro" : "claro"}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela, hash: "#imovel-demo-007", reduzido: true });
  const total = pagina.locator(t("custos-total"));
  const campo = (id) => pagina.locator(`${t(`custo-${id}`)} input`);
  const espera = (texto) => pagina.waitForFunction(([s, x]) => document.querySelector(s)?.innerText.replace(/\s/g, " ").includes(x), [t("custos-total"), texto]);
  // O campo acompanha um valor vindo de fora logo depois do desenho: espera em vez de ler na hora.
  const comTexto = (seletor, valor) => pagina.waitForFunction(([s, v]) => document.querySelector(s)?.value === v, [seletor, valor]);
  await total.waitFor();

  // Padrões do catálogo: 5% de comissão e 2% de ITBI sobre o lance vigente de R$ 180 mil.
  assert.equal(await pagina.locator(t("custos-lance")).inputValue(), "180.000");
  assert.match(await total.innerText(), /R\$ 192\.600,00[\s\S]*Fora desta soma: registro, dívidas do imóvel, desocupação, georreferenciamento, regularização, reforma e outros gastos\.[\s\S]*R\$ 12\.600,00 além do lance \(7%\)[\s\S]*R\$ 7\.959 por hectare[\s\S]*42,8% da avaliação/);
  assert.match(await pagina.locator(t("custos-total-rotulo")).innerText(), /^Soma parcial com o lance mínimo$/i);
  assert.doesNotMatch(await semLeitor(pagina, t("custos-total")), /a soma parcial é/, "a frase longa é só para quem ouve a tela");
  assert.equal(semEspaco(await pagina.locator(t("custos-frase")).innerText()), "Com o lance mínimo de R$ 180.000, a soma parcial é R$ 192.600.");
  assert.match(await pagina.locator(t("custo-itbi")).innerText(), /R\$ 3\.600,00/);
  assert.equal(await pagina.locator(`${t("custo-itbi")} ${t("etiqueta-confirmar")}`).count(), 1);
  const base = regraDe("comissao_leiloeiro").base;
  // A base legal fica atrás de um botão do bloco, fechado; "Como estimar" continua à vista.
  assert.equal(await pagina.locator("[data-teste^=custo-base-]").count(), 0);
  assert.ok((await pagina.locator("[data-teste^=custo-estimar-]").count()) > 0);
  const verBase = pagina.locator(t("custos-ver-base"));
  assert.equal(await verBase.getAttribute("aria-expanded"), "false");
  assert.equal(await verBase.innerText(), "Ver a base legal de cada item");
  await verBase.focus();
  await pagina.keyboard.press("Enter");
  assert.equal(await verBase.getAttribute("aria-expanded"), "true");
  if (base) assert.equal(semEspaco(await pagina.locator(t("custo-base-comissao")).innerText()), `Base: ${semEspaco(base)}`);
  assert.equal(await pagina.locator(`${t("secao-custos")} ${t("termo-emolumentos")}`).count(), 1, "emolumentos explicado uma vez no bloco");
  await conferirTela(pagina, `${nome}, com a base legal`);
  await verBase.click();
  assert.equal(await pagina.locator("[data-teste^=custo-base-]").count(), 0);
  assert.equal(await pagina.getByText(/Referências (conferidas|revisadas) em/).count(), 1, "a data de conferência aparece uma vez por tela");
  assert.doesNotMatch(await pagina.locator(t("secao-custos")).innerText(), /\[(VERIFICAR|CONFIRMAR)/);
  await ver(pagina, "secao-custos");
  await foto(`${nome}-1`);
  await ver(pagina, "custo-itbi");
  await foto(`${nome}-itens`);
  await conferirTela(pagina, nome);

  // Lance: apagar deixa digitar outro; vazio volta ao mínimo ao sair.
  await pagina.locator(t("custos-lance")).fill("");
  assert.equal(await pagina.locator(t("custos-lance")).inputValue(), "");
  assert.match(await total.innerText(), /Informe o valor do lance/);
  await pagina.locator(t("custos-lance")).blur();
  await espera("192.600,00");
  await pagina.locator(t("custos-lance")).fill("200000");
  await espera("214.000,00");
  await pagina.locator(t("custos-usar-minimo")).click();
  await espera("192.600,00");

  // Percentual com vírgula, tecla a tecla; erro não muda a conta; vazio volta ao padrão.
  const itbi = campo("itbi");
  await itbi.click();
  await itbi.fill("");
  await itbi.pressSequentially("3,5");
  assert.equal(await itbi.inputValue(), "3,5");
  await espera("195.300,00");
  await itbi.fill("350");
  assert.match(await pagina.locator(t("custo-itbi")).innerText(), /até 100/);
  await itbi.fill("");
  await itbi.blur();
  await comTexto(`${t("custo-itbi")} input`, "2");
  await espera("192.600,00");
  await itbi.fill("3");
  await campo("registro").fill("4000");
  await espera("198.400,00");
  assert.match(await total.innerText(), /Fora desta soma: dívidas do imóvel, desocupação,/);

  // Informação do item.
  await pagina.locator(t("custo-regra-itbi")).click();
  await pagina.waitForSelector(`${t("folha-regra")} ${t("bloco-regra")}`);
  await pagina.locator(`${t("folha-regra")} ${t("folha-fechar")}`).click();
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });
  assert.equal(await campo("registro").inputValue(), "4.000");

  // Limite: total desejado dá o lance; sem acompanhar, o botão acompanha e leva os valores junto.
  await pagina.locator(t("total-desejado")).fill("250000");
  const resposta = await pagina.locator(t("lance-para-total")).innerText();
  assert.match(resposta, /Para pagar no máximo R\$ 250\.000,00 no total, o lance máximo é R\$ 227\.777,00/);
  await pagina.locator(t("usar-calculado")).click();
  await comTexto(t("limite"), "227.777");
  await ver(pagina, "custos-limite");
  await foto(`${nome}-limite`);
  await conferirTela(pagina, `${nome}, limite`);
  if (modo === "artefato") assert.equal(await lerFalso(pagina, "catalogo/demo-007"), null);
  await pagina.locator(t("limite-acompanhar")).click();
  await pagina.waitForSelector(t("etapa-atual"));
  if (modo === "artefato") {
    await pagina.waitForFunction(() => window.__falso.ler("catalogo/demo-007")?.lance_max === 227777);
    assert.deepEqual((await lerFalso(pagina, "catalogo/demo-007")).custos, { itbi: 3, registro: 4000 });
  }
  // Acompanhado: grava sozinho.
  await pagina.locator(t("limite")).fill("210000");
  await pagina.locator(t("limite")).blur();
  await pagina.waitForFunction((s) => /Salvo/.test(document.querySelector(s)?.textContent), t("limite-situacao"));
  await campo("debitos").fill("10000");
  await campo("debitos").blur();
  await espera("208.400,00");
  await pagina.waitForTimeout(1500);

  // Parcelamento, com limites e base legal do catálogo.
  await pagina.locator(t("abrir-parcelamento")).click();
  const parcelas = pagina.locator(t("custos-parcelamento"));
  assert.match(await parcelas.innerText(), /R\$ 45\.000,00[\s\S]*R\$ 135\.000,00[\s\S]*30 parcelas de\s+R\$ 4\.500,00[\s\S]*sem correção/);
  // Entrada mínima e número de parcelas: a frase e o dispositivo vêm do catálogo.
  const geral = semEspaco(await pagina.locator(t("parcelas-regra-geral")).innerText());
  assert.ok(geral.includes(semEspaco(regraDe("parcelamento_judicial").em_resumo)));
  assert.ok(semEspaco(await pagina.locator(t("parcelas-base")).innerText()).includes(CATALOGO.custos.parcelamento_judicial.base));
  await ver(pagina, "custos-parcelamento");
  await foto(`${nome}-parcelas`);
  await pagina.locator(t("parcelas-entrada")).fill("20");
  await pagina.locator(t("parcelas-numero")).fill("36");
  assert.match(await parcelas.innerText(), /Abaixo da entrada mínima de 25%[\s\S]*Acima do máximo de 30 parcelas[\s\S]*R\$ 4\.000,00/);
  await conferirTela(pagina, `${nome}, parcelas`);
  await pagina.locator(t("parcelas-regra")).click();
  await pagina.waitForSelector(`${t("folha-regra")} ${t("bloco-regra")}`);
  assert.ok((await pagina.locator(t("folha-regra")).textContent()).includes(regraDe("parcelamento_judicial").base_legal[0].ref));
  await pagina.locator(`${t("folha-regra")} ${t("folha-fechar")}`).click();

  // Recarregar: o que é do catálogo volta.
  await pagina.reload();
  await total.waitFor();
  // Com máximo definido, a conta abre nele: 210.000 + 5% + 3% + 4.000 de registro + 10.000 de dívidas.
  await espera("240.800,00");
  await comTexto(t("custos-lance"), "210.000");
  assert.match(semEspaco(await pagina.locator(t("custos-frase")).innerText()), /^Com o seu máximo de R\$ 210\.000, a soma parcial é R\$ 240\.800\.$/);
  assert.equal(await pagina.locator(t("custos-usar-maximo")).getAttribute("aria-pressed"), "true");
  await pagina.locator(t("custos-usar-minimo")).click();
  await espera("208.400,00");
  await comTexto(`${t("custo-itbi")} input`, "3");
  await comTexto(t("limite"), "210.000");
  await pagina.locator(t("custos-padrao")).click();
  await espera("192.600,00");
  await pagina.waitForTimeout(1500);
  if (modo === "artefato") {
    assert.deepEqual((await lerFalso(pagina, "catalogo/demo-007")).custos, {});
    // Deixar de acompanhar não pode ser desfeito por uma gravação atrasada.
    await campo("registro").fill("1000");
    await pagina.locator(t("coracao")).click();
    await pagina.waitForTimeout(1800);
    assert.equal(await lerFalso(pagina, "catalogo/demo-007"), null);
    assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  }
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Custos em imóveis sem lance usual: venda direta, sem área e avaliação, valores grandes. */
async function custosVariados({ abrir }) {
  const casos = [
    ["demo-006", /Preço de venda: R\$ 640\.000,00[\s\S]*R\$ 652\.800,00/],
    ["demo-017", /R\$ 91\.485,00[\s\S]*além do lance/],
    ["demo-009", /R\$ 17\.120\.000,00/],
  ];
  for (const [id, padrao] of casos) {
    const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: `#imovel-${id}` });
    await pagina.waitForSelector(t("custos-total"));
    assert.match(await pagina.locator(t("secao-custos")).evaluate((e) => [...e.querySelectorAll(".campo-ajuda, .detalhe-custos-total")].map((x) => x.innerText).join("\n")), padrao);
    assert.equal(await pagina.locator(t("custos-parcelamento")).count(), id === "demo-009" ? 1 : 0);
    assert.equal(await pagina.locator(t("custo-comissao")).count(), id === "demo-006" ? 0 : 1);
    if (id === "demo-017") assert.doesNotMatch(await pagina.locator(t("custos-total")).innerText(), /hectare|avaliação/);
    await conferirTela(pagina, `custos ${id}`);
    if (id === "demo-009") {
      await pagina.locator(`${t("custo-georreferenciamento")} input`).fill("10000000");
      const corta = await pagina.locator(`${t("custo-georreferenciamento")} input`).evaluate((e) => e.scrollWidth - e.clientWidth);
      assert.ok(corta <= 0, `valor de oito dígitos cortado em ${corta}px`);
    }
    await ver(pagina, id === "demo-009" ? "custo-debitos" : "secao-custos");
    await foto(`detalhe-custos-${id}`);
    assert.deepEqual(problemas, []);
    await fechar();
  }
}

/** Pedido de análise com anexos e disparo imediato, e os estados que chegam depois. */
async function dueDiligence({ abrir }, tema, tela) {
  const nome = `detalhe-dd-${tela.width}-${tema === "dark" ? "escuro" : "claro"}`;
  const exemplo = JSON.parse(readFileSync(new URL("../dados/dd-exemplo.json", import.meta.url), "utf8"));
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tema, tela, hash: "#imovel-demo-007", reduzido: true });
  await pagina.evaluate(() => window.__falso.definir("config/rotina", { dd: "trig_abc123", agenda: "segundas e quintas, 7h40" }));
  await pagina.waitForSelector(t("pedir-dd"));
  await ver(pagina, "secao-dd");
  await foto(`${nome}-sem-pedido`);
  await pagina.locator(t("pedir-dd")).click();
  await pagina.waitForSelector(t("dd-anexar"));
  assert.match(await pagina.locator(t("folha-pedir-dd")).innerText(), /Não substitui a leitura da matrícula e do edital[\s\S]*O anúncio traz edital/);
  await pagina.waitForSelector(t("dd-quando"));
  assert.equal(await pagina.locator(t("dd-quando")).innerText(), "Ao confirmar, a análise começa na hora. O resultado costuma levar alguns minutos.");
  await pagina.locator(t("nivel-aprofundada")).click();
  assert.match(await pagina.locator(t("dd-quando")).innerText(), /a aprofundada demora mais\. É feita uma análise aprofundada por atualização: se houver outra na frente/);
  assert.equal(await pagina.locator(t("dd-falta-material")).count(), 0, "o anúncio traz o número do processo");
  await pagina.locator(t("dd-obs")).fill("Quero saber da fração ideal.");
  await pagina.locator(t("dd-arquivo")).setInputFiles([
    { name: "matricula-1987-registro-de-imoveis-de-sao-luiz-do-paraitinga.pdf", mimeType: "application/pdf", buffer: Buffer.from("a") },
    { name: "foto.png", mimeType: "image/png", buffer: Buffer.from("b") },
    { name: "planilha.xlsx", mimeType: "application/vnd.ms-excel", buffer: Buffer.from("c") },
  ]);
  await pagina.waitForFunction((s) => document.querySelectorAll(s).length === 2, `${t("anexo")}[data-situacao="enviado"]`);
  assert.match(await pagina.locator(t("folha-pedir-dd")).innerText(), /1 arquivo ficou de fora/);
  await pagina.locator(`${t("anexo")} select`).nth(1).selectOption("laudo");
  await conferirTela(pagina, `${nome}, folha`);
  await foto(`${nome}-folha-1`);
  await pagina.evaluate(() => {
    const f = document.querySelector(".folha-corpo");
    f.scrollTop = f.scrollHeight;
  });
  await foto(`${nome}-folha-2`);

  // Fechar sem querer não perde o que foi preenchido.
  await pagina.locator(`${t("folha-pedir-dd")} ${t("folha-fechar")}`).click();
  await pagina.waitForSelector(t("folha-pedir-dd"), { state: "detached" });
  await pagina.locator(t("pedir-dd")).click();
  assert.equal(await pagina.locator(t("dd-obs")).inputValue(), "Quero saber da fração ideal.");
  assert.equal(await pagina.locator(t("nivel-aprofundada")).getAttribute("aria-checked"), "true");
  assert.equal(await pagina.locator(t("anexo")).count(), 2);

  await pagina.locator(t("confirmar-dd")).click();
  await pagina.waitForSelector(`${t("dd-resultado")}[data-disparado="sim"]`);
  await conferirTela(pagina, `${nome}, resultado`);
  await foto(`${nome}-disparado`);
  const pedido = await lerFalso(pagina, "dd_pedidos/demo-007");
  assert.match(await pagina.locator(t("dd-resultado")).innerText(), /Análise a caminho[\s\S]*A análise foi pedida em \d\d\/\d\d às \d+h[\s\S]*alguns minutos[\s\S]*Não substitui a leitura/);
  const tituloDaFolha = await pagina.locator(`${t("dd-resultado")} h3`).innerText();
  assert.ok(pedido.disparado_em, "o pedido guarda quando a análise começou");
  assert.equal(pedido.nivel, "aprofundada");
  assert.equal(pedido.obs, "Quero saber da fração ideal.");
  assert.deepEqual(pedido.anexos.map((a) => a.tipo), ["matricula", "laudo"]);
  assert.equal((await pagina.evaluate(() => window.__falso.chamadasMcp)).length, 1);
  await pagina.locator(t("dd-pronto")).click();
  await pagina.waitForSelector(t("folha-pedir-dd"), { state: "detached" });

  // Na fila: dados do pedido e cancelamento com confirmação.
  assert.match(await pagina.locator(t("dd-em-curso")).innerText(), /Análise a caminho[\s\S]*alguns minutos[\s\S]*Aprofundada[\s\S]*Anexos\s+matrícula e laudo de avaliação/);
  assert.equal(await pagina.locator(`${t("dd-em-curso")} .detalhe-dd-titulo`).innerText(), tituloDaFolha, "a folha e o cartão dizem o mesmo");
  await conferirTela(pagina, `${nome}, na fila`);
  await ver(pagina, "secao-dd");
  await foto(`${nome}-fila`);
  await pagina.locator(t("cancelar-dd")).click();
  await pagina.locator(t("confirmar-cancelar")).click();
  await pagina.waitForSelector(t("pedir-dd"));
  await pagina.waitForFunction(() => window.__falso.ler("dd_pedidos/demo-007") === null);

  // Em andamento, erro e concluída.
  const definir = (caminho, doc) => pagina.evaluate(([c, d]) => window.__falso.definir(c, d), [caminho, doc]);
  const base = { id: "demo-007", pedido_em: "2026-12-28T10:00:00-03:00", nivel: "automatica", obs: "", anexos: [], resumo: {} };
  await definir("dd_pedidos/demo-007", { ...base, status: "em_andamento" });
  await pagina.waitForFunction((s) => /em andamento/.test(document.querySelector(s)?.textContent), t("dd-em-curso"));
  assert.equal(await pagina.locator(t("cancelar-dd")).count(), 0);
  await definir("dd_pedidos/demo-007", { ...base, status: "erro", erro_msg: "O edital não pôde ser lido." });
  await pagina.waitForSelector(t("dd-com-erro"));
  assert.match(await pagina.locator(t("dd-com-erro")).innerText(), /O edital não pôde ser lido/);
  await ver(pagina, "secao-dd");
  await foto(`${nome}-erro`);
  await pagina.locator(t("dd-de-novo")).click();
  await pagina.waitForSelector(t("folha-pedir-dd"));
  await pagina.locator(`${t("folha-pedir-dd")} ${t("folha-fechar")}`).click();
  await definir("dd/demo-007", exemplo);
  await definir("dd_pedidos/demo-007", { ...base, status: "concluida" });
  await pagina.waitForSelector(t("dd-concluida"));
  await pagina.waitForSelector(t("dd-com-erro"), { state: "detached" });
  assert.equal(await pagina.locator(t("dd-semaforo")).innerText(), "Risco alto");
  assert.equal(await pagina.locator(t("dd-achado")).count(), 3);
  assert.match(await pagina.locator(t("dd-achado")).first().innerText(), /Risco alto[\s\S]*parte ideal de 50%/);
  await conferirTela(pagina, `${nome}, concluída`);
  await ver(pagina, "secao-dd");
  await foto(`${nome}-concluida`);
  await pagina.locator(t("ver-dd")).click();
  await pagina.waitForSelector(".tela-dd");
  assert.equal(await pagina.evaluate(() => location.hash), "#dd-demo-007");
  assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Web, sem envio de arquivos nem disparo; artefato com disparo recusado e com banco só para leitura. */
async function ddSemRecursos({ abrir }) {
  let { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-001" });
  await pagina.locator(t("pedir-dd")).click();
  await pagina.waitForSelector(t("sem-anexos"));
  await pagina.waitForSelector(t("dd-quando"));
  await conferirTela(pagina, "pedir-dd na web");
  await foto("detalhe-dd-web-folha");
  await pagina.locator(t("confirmar-dd")).click();
  await pagina.waitForSelector(`${t("dd-resultado")}[data-disparado="nao"]`);
  assert.match(await pagina.locator(t("dd-resultado")).innerText(), /Pedido guardado neste aparelho[\s\S]*pelo app aberto no Claude/);
  await foto("detalhe-dd-web-registrado");
  await pagina.locator(t("dd-pronto")).click();
  await pagina.waitForSelector(t("dd-em-curso"));
  assert.deepEqual(problemas, []);
  await fechar();

  ({ pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tela: PEQUENO, hash: "#imovel-demo-001", parametros: "&mcp=falha" }));
  await pagina.evaluate(() => window.__falso.definir("config/rotina", { dd: "trig_abc123", agenda: "segundas e quintas, 7h40" }));
  await pagina.locator(t("pedir-dd")).click();
  await pagina.waitForSelector(t("dd-anexar"));
  await pagina.locator(t("confirmar-dd")).click();
  await pagina.waitForSelector(`${t("dd-resultado")}[data-disparado="nao"]`);
  assert.match(await pagina.locator(t("dd-resultado")).innerText(), /Não foi possível começar a análise agora[\s\S]*próxima atualização automática[\s\S]*segundas e quintas, 7h40/);
  assert.deepEqual(problemas, []);
  await fechar();

  ({ pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tela: PEQUENO, hash: "#imovel-demo-001", parametros: "&db=somente_leitura" }));
  await pagina.locator(t("pedir-dd")).click();
  await pagina.locator(t("dd-obs")).fill("teste");
  await pagina.locator(t("confirmar-dd")).click();
  await pagina.waitForSelector(t("dd-falhou"));
  assert.equal(await pagina.locator(t("dd-obs")).inputValue(), "teste");
  await conferirTela(pagina, "pedido que falhou");
  const falha = await pagina.locator(t("dd-falhou")).boundingBox();
  assert.ok(falha.y + falha.height <= PEQUENO.height - 60, "a falha do pedido precisa aparecer sem rolar");
  await foto("detalhe-dd-falhou");
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Data única sem número de praça, documentos de outros anúncios e muitos anúncios iguais. Dados inventados. */
async function umaData({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-019" });
  await pagina.waitForSelector(t("secao-leilao"));
  const site = (n) => `https://www.leilao-${n}.example.com/lote`;
  await comImoveis(pagina, (lista) => {
    const x = lista.find((i) => i.id === "demo-019");
    const data = x.pracas.at(-1).data;
    Object.assign(x, {
      url: "https://www.leilao-principal.com.br/lote",
      leiloeiro: "Leiloeiro de exemplo",
      avaliacao: 1000000,
      construcao_trecho: "sítio com casa sede de três dormitórios, casa de caseiro e um paiol, em bom estado de conservação",
      lance_min: 500000,
      pracas: [{ n: 1, data, lance_min: 500000 }],
      data_divergente: null,
      lance_divergente: null,
      docs: [
        { tipo: "edital", titulo: "", url: "https://www.leilao-outro.com.br/edital.pdf" },
        { tipo: "edital", titulo: "", url: "https://www.leilao-principal.com.br/edital.pdf" },
      ],
      outras_fontes: [
        { fonte: "Site diferente", url: "https://www.leilao-outro.com.br/lote", proxima_data: data, lance_min: 900000 },
        { fonte: "Site da avaliação", url: "https://www.leilao-avaliacao.example.com/lote", proxima_data: data, lance_min: 1000000 },
        ...[7, 8].map((n) => ({ fonte: `Site ${n}`, url: site(n), proxima_data: null, lance_min: null })),
        ...[1, 2, 3, 4, 5, 6].map((n) => ({ fonte: `Site ${n}`, url: site(n), proxima_data: data, lance_min: 500000 })),
      ],
    });
    return lista;
  });
  await pagina.waitForSelector(t("praca-unica"));
  const leilao = semEspaco(await pagina.locator(t("secao-leilao")).innerText());
  assert.doesNotMatch(leilao, /1ª praça/);
  assert.match(leilao, /O anúncio traz uma única data, com lance mínimo de 50% da avaliação\. O preço mínimo é fixado no edital: confira nele se esta é a primeira ou a segunda praça\./);
  assert.match(await pagina.locator(`${t("praca-unica")} a`).getAttribute("href"), /^https:/);
  assert.match(await pagina.locator(`${t("praca-unica")} a`).innerText(), /^Base legal: CPC, art\. 886/);

  assert.equal(
    await pagina.locator(t("trecho-construcao")).innerText(),
    'Trecho do anúncio: "sítio com casa sede de três dormitórios, casa de caseiro e um paiol, em bom estado de conservação"',
  );

  const editais = await pagina.locator(t("doc-edital")).allInnerTexts();
  assert.deepEqual(editais.map((x) => semEspaco(x).replace(/ \(abre.*/, "")), ["Edital, leilao-principal.com.br", "Edital, leilao-outro.com.br"]);
  assert.equal(await pagina.locator(`${t("docs-de-outros")} ${t("doc-edital")}`).count(), 1);
  assert.match(await pagina.locator(t("docs-de-outros")).innerText(), /De outros anúncios do mesmo imóvel/);

  const iguais = pagina.locator(t("anuncios-iguais"));
  assert.match(await iguais.locator("> summary").innerText(), /Ver os 6 anúncios iguais/);
  assert.equal(await iguais.evaluate((d) => d.open), false);
  await iguais.locator("> summary").click();
  assert.equal(
    semEspaco(await pagina.locator(t("outras-fontes-nota")).innerText()).split(". ")[0],
    "O mesmo imóvel aparece em mais 10 anúncios: 6 repetem a data e o valor deste, 2 trazem data ou valor diferente e 2 não informam nenhum dos dois",
  );
  const naAvaliacao = pagina.locator(`${t("linha-de-fonte")}:has(${t("igual-a-avaliacao")})`);
  assert.equal(await naAvaliacao.count(), 1);
  assert.match(semEspaco(await naAvaliacao.innerText()), /R\$ 1\.000\.000.*Valor diferente.*igual à avaliação: pode não ser o lance mínimo/);
  const semDados = pagina.locator(t("anuncios-sem-dados"));
  assert.equal(semEspaco(await semDados.locator("> summary").innerText()), "2 anúncios sem data nem valor");
  assert.equal(await semDados.evaluate((d) => d.open || d !== d.parentElement.lastElementChild), false, "fechado, no fim do bloco");
  assert.doesNotMatch(await pagina.locator(t("secao-outras-fontes")).innerText(), /Sem data/);
  await semDados.locator("> summary").click();
  assert.equal(await semDados.locator(t("outra-fonte")).count(), 2);
  assert.equal(await pagina.locator(t("docs-datas-divergentes")).count(), 0);
  await conferirTela(pagina, "uma data");
  await ver(pagina, "secao-fatos");
  await foto("detalhe-trecho-da-casa");
  await ver(pagina, "praca-unica");
  await foto("detalhe-uma-data");
  await ver(pagina, "secao-outras-fontes");
  await foto("detalhe-anuncios-iguais");
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Data de outro anúncio, regras do ramo, alertas com procedência, "Rural a confirmar" e o que falta no anúncio. */
async function alertas({ abrir }) {
  let { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-003" });
  await pagina.waitForSelector(t("outra-data"));
  const outra = BASE.find((i) => i.id === "demo-003").data_divergente;
  const aviso = pagina.locator(t("outra-data"));
  assert.equal(await aviso.count(), 1, "o aviso aparece uma vez só");
  assert.match(
    semEspaco(await aviso.innerText()),
    /^Datas divergentes \d+ \p{L}{3} em outro anúncio \(.+\), \d+ \p{L}{3} neste\. Confira no edital\. A contagem desta tela usa a data mais próxima \(.+\)\./u,
  );
  assert.ok((await aviso.innerText()).includes(outra.fonte));
  assert.equal(await aviso.locator("a").getAttribute("href"), outra.url);
  // Vem logo abaixo do título, antes dos dados do imóvel.
  const depoisDe = (a, b) => pagina.evaluate(([x, y]) => Boolean(document.querySelector(x).compareDocumentPosition(document.querySelector(y)) & 4), [a, b]);
  assert.ok(await depoisDe(".detalhe-titulo", t("outra-data")));
  assert.ok(await depoisDe(t("outra-data"), t("secao-fatos")));
  assert.ok(await depoisDe(t("data-mais-proxima"), ".detalhe-pracas"));
  // Uma contagem só na tela: a barra, a seção do leilão e o aviso falam da mesma data.
  const conta = semEspaco(await pagina.locator(`${t("data-mais-proxima")} .contagem`).innerText());
  assert.ok(semEspaco(await aviso.innerText()).includes(`(${conta})`));
  assert.equal(semEspaco(await pagina.locator(".detalhe-barra .contagem").innerText()), conta);
  assert.equal(await pagina.locator(".detalhe-pracas .contagem").count(), 0);
  const naBarra = pagina.locator(t("barra-outra-data"));
  assert.match(await naBarra.textContent(), /^Datas divergentes: \d+ \p{L}{3} em outro, \d+ \p{L}{3} neste$/u);
  assert.ok((await naBarra.boundingBox()).height < 24, "a linha da barra não quebra em 360 px");
  assert.match(semEspaco(await pagina.locator(t("docs-datas-divergentes")).innerText()), /As datas divergem entre os anúncios\. Confira a data no edital de cada anúncio e, em leilão judicial, nos autos/);
  assert.match(semEspaco(await pagina.locator(t("outras-fontes-nota")).innerText()), /^O mesmo imóvel aparece em mais \d+ anúncios?: .*\. Este anúncio marca .* A contagem desta tela usa a data mais próxima/);
  // O lance menor de outro anúncio vem no mesmo estilo; lance igual à avaliação não é deságio.
  const menor = BASE.find((i) => i.id === "demo-003").lance_divergente;
  assert.ok(menor, "o exemplo precisa de um anúncio com lance menor");
  const avisoDeLance = pagina.locator(t("outro-lance"));
  assert.match(semEspaco(await avisoDeLance.innerText()), /Outro anúncio deste imóvel tem lance mínimo menor: R\$ [\d.]+ \(.+\)\. Confira no site do leiloeiro\./);
  assert.equal(await avisoDeLance.locator("a").getAttribute("href"), menor.url);
  assert.match(semEspaco(await pagina.locator(t("desagio")).innerText()), /^Lance e avaliação Igual à avaliação$/);
  const datas = await pagina.locator(`${t("linha-de-fonte")} .detalhe-fonte-dados > span:first-child`).allInnerTexts();
  const emOrdem = datas.map((d) => (d === "Sem data" ? "9" : d.replace(/^(\d\d)\/(\d\d)\/(\d{4}).*/, "$3$2$1")));
  assert.deepEqual(emOrdem, [...emOrdem].sort(), "tabela em ordem de data");
  await ver(pagina, "secao-outras-fontes");
  await foto("detalhe-outras-fontes");
  await ver(pagina, "secao-leilao");
  await conferirTela(pagina, "outra data");
  await foto("detalhe-outra-data");
  assert.deepEqual(problemas, []);
  await fechar();

  ({ pagina, problemas, foto, fechar } = await abrir({ tema: "dark", tela: PEQUENO, hash: "#imovel-demo-007" }));
  const imovel = BASE.find((i) => i.id === "demo-007");
  await pagina.waitForSelector(t("ponto"));
  assert.equal(await pagina.locator(t("outra-data")).count(), 0);
  for (const linha of await pagina.locator(t("ponto")).all()) {
    const sinal = await linha.getAttribute("data-sinal");
    const regra = CATALOGO.regras.find((x) => x.sinal === sinal);
    const doTipo = (regra.em_resumo_partes ?? []).filter((p) => !p.modalidades || p.modalidades.includes("judicial")).map((p) => p.texto);
    assert.equal(semEspaco(await linha.locator(t("ponto-resumo")).innerText()), semEspaco(doTipo.join(" ") || regra.em_resumo));
    const trecho = imovel.sinais_trechos[sinal];
    assert.ok(trecho, `o exemplo precisa de trecho para ${sinal}`);
    assert.ok(semEspaco(await linha.locator(t("ponto-origem")).innerText()).includes(semEspaco(trecho)));
  }
  // Regras gerais: recolhidas, sem entrar na conta de alertas.
  assert.equal(await pagina.locator(t("regra-geral")).count(), 0);
  await pagina.locator(`${t("regras-gerais")} summary`).click();
  await pagina.locator(t("regra-geral")).first().waitFor();
  const gerais = await pagina.locator(t("regra-geral")).evaluateAll((l) => l.map((b) => b.dataset.regra));
  assert.ok(gerais.includes("parcelamento_judicial"));
  assert.ok(!gerais.includes("leilao_trabalhista"), "regra de outro ramo não aparece");
  assert.ok(!gerais.includes("venda_direta_banco"));
  await conferirTela(pagina, "regras gerais");
  await ver(pagina, "secao-pontos");
  await foto("detalhe-alertas");
  // O glossário abre pelo rótulo, sem sair da tela.
  await pagina.locator(`${t("secao-leilao")} ${t("termo-desagio")}`).click();
  await pagina.waitForSelector(t("folha-glossario"));
  assert.deepEqual(problemas, []);
  await fechar();

  ({ pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-020" }));
  await pagina.waitForSelector(t("regra-do-ramo"));
  assert.match(await pagina.locator(t("justica")).innerText(), /Justiça do Trabalho, TRT-15/);
  assert.equal(await pagina.locator(t("regra-do-ramo")).first().getAttribute("data-regra"), "leilao_trabalhista");
  assert.match(await pagina.locator(t("regra-do-ramo-base")).innerText(), /^Base: CLT, art\. 888/);
  // A regra do quadro não se repete na lista, e a contagem bate com o que a lista mostra.
  const lista = pagina.locator(t("regras-gerais"));
  await lista.locator("summary").click();
  await pagina.locator(t("regra-geral")).first().waitFor();
  assert.equal(await pagina.locator(`${t("regra-geral")}[data-regra="leilao_trabalhista"]`).count(), 0);
  assert.ok((await lista.locator("summary").innerText()).includes(`(${await pagina.locator(t("regra-geral")).count()})`));
  assert.equal(await pagina.locator(t("pagamento-no-ramo")).count(), 0, "a regra das 24 horas fica em um quadro só, o da seção do leilão");
  if (await pagina.locator(t("abrir-parcelamento")).count()) {
    await pagina.locator(t("abrir-parcelamento")).click();
    assert.ok(semEspaco(await pagina.locator(t("parcelas-no-ramo")).innerText()).includes(semEspaco(regraDe("parcelamento_judicial").notas_ramo.trabalho)));
  }
  await conferirTela(pagina, "leilão trabalhista");
  await ver(pagina, "secao-leilao");
  await foto("detalhe-trabalhista");
  assert.deepEqual(problemas, []);
  await fechar();

  ({ pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-013" }));
  await pagina.waitForSelector(t("rural-a-confirmar"));
  assert.match(await pagina.locator(t("fato-construcao")).innerText(), /Sem construção, segundo o anúncio/);
  assert.equal(await pagina.locator(t("trecho-construcao")).count(), 0);
  assert.match(await pagina.locator(t("faltam-no-anuncio")).innerText(), /^Faltam no anúncio:[\s\S]*Procure no site/);
  await conferirTela(pagina, "rural a confirmar");
  await foto("detalhe-rural-a-confirmar");
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Judicial sem processo nem Justiça no anúncio: onde procurar, condição da regra e número informado no pedido. */
async function processoInformado({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tela: PEQUENO, hash: "#imovel-demo-019" });
  await pagina.waitForSelector(t("onde-procurar"));
  await comImoveis(pagina, (lista) => {
    Object.assign(lista.find((x) => x.id === "demo-019"), { ramo: null, tribunal: null, processo: null });
    return lista;
  });
  await pagina.waitForSelector(t("onde-procurar"));
  const onde = pagina.locator(t("onde-procurar"));
  assert.match(await onde.innerText(), /Matrícula no portal dos registradores[\s\S]*O anúncio não informa em qual Justiça o processo corre[\s\S]*Se achar o número do processo, informe ao pedir a análise[\s\S]*Checklist e anotações/);
  for (const id of ["processo", "trt2", "trt15", "trf3"]) assert.equal(await onde.locator(t(`consulta-autos_${id}`)).count(), 1, `sem saber a Justiça, falta ${id}`);
  // Os nomes dos portais estão em links: a explicação deles vem em uma linha própria, quando o glossário a traz.
  const comTermo = CATALOGO.glossario.some((g) => g.id === "esaj_eproc");
  assert.equal(await onde.locator(t("termo-esaj_eproc")).count(), comTermo ? 1 : 0);
  if (comTermo) {
    await onde.locator(t("termo-esaj_eproc")).click();
    await pagina.waitForSelector(t("glossario-esaj_eproc"));
    await pagina.keyboard.press("Escape");
    await pagina.waitForSelector(t("folha-glossario"), { state: "detached" });
    await ver(pagina, "onde-procurar");
    await foto("detalhe-onde-procurar");
  }
  assert.equal(await pagina.locator(t("justica")).count(), 0);

  // A regra trabalhista entra na lista, com a condição escrita, e a folha começa por ela.
  await pagina.locator(`${t("regras-gerais")} summary`).click();
  const trabalhista = pagina.locator(`${t("regra-geral")}[data-regra="leilao_trabalhista"]`);
  assert.match(semEspaco(await trabalhista.innerText()), /Só vale se o processo correr na Justiça do Trabalho\. O anúncio não diz onde corre\./);
  await conferirTela(pagina, "condição do ramo");
  await trabalhista.click();
  await pagina.waitForSelector(t("regra-condicao"));
  await foto("detalhe-regra-condicao");
  assert.ok((await pagina.locator(t("bloco-regra")).innerText()).startsWith("Só vale se"), "a condição é a primeira coisa da folha");
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });

  // Número incompleto ou trocado não passa; em branco, o campo não cobra nada.
  await pagina.locator(t("pedir-dd")).click();
  const campo = pagina.locator(t("dd-processo"));
  assert.match(await campo.getAttribute("placeholder"), /\.8\.26\./, "sem a Justiça no anúncio, o exemplo é o da Estadual");
  assert.equal(await pagina.locator(`${t("dd-entrega")} li`).count(), 3);
  // Aprofundada sem número nem anexo: a folha diz o que falta colado ao botão, à vista sem rolar.
  assert.equal(await pagina.locator(t("dd-falta-material")).count(), 0);
  await pagina.locator(t("nivel-aprofundada")).click();
  const falta = pagina.locator(t("dd-falta-material"));
  assert.equal(await falta.innerText(), "A análise aprofundada precisa do número do processo ou de um documento anexado. Informe um dos dois.");
  const [caixaFalta, caixaBotao] = [await falta.boundingBox(), await pagina.locator(t("confirmar-dd")).boundingBox()];
  assert.ok(caixaFalta.y > 0 && caixaFalta.y + caixaFalta.height <= caixaBotao.y && caixaBotao.y + caixaBotao.height <= PEQUENO.height);
  await conferirTela(pagina, "aprofundada sem material");
  await foto("detalhe-aprofundada-sem-material");
  await campo.fill("0010777-93.2023.5.15.0099");
  await falta.waitFor({ state: "detached" });
  await pagina.locator(t("nivel-automatica")).click();
  await campo.fill("0010777-93.2023");
  await campo.blur();
  assert.match(await pagina.locator(t("folha-pedir-dd")).innerText(), /20 algarismos/);
  await pagina.locator(t("confirmar-dd")).click();
  assert.equal(await lerFalso(pagina, "dd_pedidos/demo-019"), null, "não registra com o número errado");
  await campo.fill("0010777-39.2023.5.15.0099");
  await campo.blur();
  assert.match(await pagina.locator(t("folha-pedir-dd")).innerText(), /algum algarismo está trocado/);
  await conferirTela(pagina, "número do processo com erro");
  await foto("detalhe-processo-erro");
  await campo.fill("00107779320235150099");
  await campo.blur();
  await pagina.waitForFunction((s) => document.querySelector(s).value === "0010777-93.2023.5.15.0099", t("dd-processo"));
  await foto("detalhe-processo-campo");
  await pagina.locator(t("confirmar-dd")).click();
  await pagina.waitForSelector(t("dd-resultado"));
  assert.equal((await lerFalso(pagina, "dd_pedidos/demo-019")).processo_informado, "0010777-93.2023.5.15.0099");
  await pagina.locator(t("dd-pronto")).click();

  // A tela passa a dizer onde corre, sempre com a origem, e o portal do tribunal aparece.
  assert.match(semEspaco(await pagina.locator(t("justica")).innerText()), /Justiça do Trabalho, TRT-15 Pelo número de processo que você informou, não pelo anúncio\./);
  assert.match(semEspaco(await pagina.locator(t("processo")).innerText()), /Processo informado por você: 0010777-93\.2023\.5\.15\.0099/);
  assert.equal(await pagina.locator(t("consulta-autos_trt15")).count(), 1);
  await conferirTela(pagina, "processo informado");
  await ver(pagina, "secao-documentos");
  await foto("detalhe-processo-informado");
  await pagina.evaluate(() => (location.hash = "#dd-demo-019"));
  await pagina.waitForSelector(t("dd-pedido"));
  assert.match(semEspaco(await pagina.locator(t("dd-pedido")).innerText()), /Processo informado por você 0010777-93\.2023\.5\.15\.0099 Onde corre, por esse número Justiça do Trabalho, TRT-15/);
  await foto("detalhe-processo-na-analise");
  assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, []);
  await fechar();
}

/** "Meu acompanhamento": aparece só no catálogo, cada linha abre a folha certa e o máximo vale na calculadora. */
async function acompanhamento({ abrir }, tema, tela) {
  const nome = `detalhe-painel-${tela.width}-${tema === "dark" ? "escuro" : "claro"}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tema, tela, hash: "#imovel-demo-007", reduzido: true });
  await pagina.waitForSelector(t("custos-total"));
  assert.equal(await pagina.locator(t("acompanhamento")).count(), 0);
  // Sem máximo, o atalho leva ao campo que o define.
  await pagina.locator(t("custos-definir-maximo")).click();
  await pagina.waitForFunction((s) => document.activeElement?.matches(s), t("limite"));
  await pagina.locator(t("acompanhar")).click();
  const painel = pagina.locator(t("acompanhamento"));
  await painel.waitFor();
  assert.equal(await painel.count(), 1);
  assert.match(await pagina.locator(t("painel-etapa")).innerText(), /Etapa\s+Interesse/);
  assert.match(await pagina.locator(t("painel-lance")).innerText(), /Definir/);
  assert.match(await pagina.locator(t("painel-checklist")).innerText(), /0 de \d+ conferidos[\s\S]*Sem anotações/);
  const lugar = await pagina.evaluate(() => {
    const p = document.querySelector('[data-teste="acompanhamento"]').getBoundingClientRect();
    const f = document.querySelector('[data-teste="secao-fatos"]').getBoundingClientRect();
    return { aoLado: p.left >= f.right, antes: p.bottom <= f.top };
  });
  assert.ok(tela.width >= 1080 ? lugar.aoLado : lugar.antes, `${nome}: painel fora do lugar`);

  for (const linha of ["painel-etapa", "painel-lance", "painel-checklist"]) {
    await pagina.locator(t(linha)).click();
    await pagina.waitForSelector(t("folha-catalogo-item"));
    await pagina.locator(`${t("folha-catalogo-item")} ${t("folha-fechar")}`).click();
    await pagina.waitForSelector(t("folha-catalogo-item"), { state: "detached" });
  }

  // O app agrupa as gravações por um instante: a do "Acompanhar" precisa ter chegado antes da mudança de fora.
  await pagina.waitForFunction(() => window.__falso.ler("catalogo/demo-007") !== null);
  const doc = await lerFalso(pagina, "catalogo/demo-007");
  assert.equal(doc.etapa, "interesse");
  await pagina.evaluate((d) => window.__falso.definir("catalogo/demo-007", d), {
    ...doc,
    lance_max: 210000,
    notas: "\nVer o acesso pela estrada\nsegunda linha",
    checklist: { edital: true, visita: true },
  });
  await pagina.waitForFunction((s) => /210\.000/.test(document.querySelector(s)?.textContent), t("painel-lance"));
  assert.match(await pagina.locator(t("painel-checklist")).innerText(), /2 de \d+ conferidos[\s\S]*Ver o acesso pela estrada$/);
  // O máximo definido passa a ser o valor da conta, e a frase acompanha.
  await pagina.waitForFunction((s) => document.querySelector(s)?.value === "210.000", t("custos-lance"));
  assert.match(semEspaco(await pagina.locator(t("custos-frase")).innerText()), /^Com o seu máximo de R\$ 210\.000, a soma parcial é R\$ 224\.700\.$/);
  await pagina.locator(t("custos-lance")).fill("200000");
  await pagina.waitForFunction((s) => /Com um lance de/.test(document.querySelector(s)?.textContent), t("custos-frase"));

  await pagina.evaluate(() => (document.getElementById("principal").scrollTop = 0));
  await conferirTela(pagina, nome);
  await foto(nome);
  await pagina.locator(t("painel-calendario")).click();
  await pagina.waitForFunction(() => window.__falso.downloads.length === 1);
  assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, []);
  await fechar();
}

// Conferência na página do leiloeiro: o que os dados de demonstração trazem no bloco `oficial`, lido às 7h do
// dia do relógio dos testes. `frases` é o quadro inteiro, entre o título e o link.
const LIDA_HOJE = "hoje, às 7h";
const CONFERIDO = `Conferido na página do leiloeiro (Leilões Exemplo) ${LIDA_HOJE}: data, valor e situação conferem.`;
const CORRIGIDO = `Conferido na página do leiloeiro (Leilões Exemplo) ${LIDA_HOJE}. O anúncio coletado trazia dado diferente: vale o do leiloeiro, que é o que esta tela mostra.`;
const ABERTO_NO_SITE = "Situação no site: Aberto para lances.";
const OFICIAIS = [
  { id: "demo-016", estado: "conferido", tom: "ok", frases: [CONFERIDO, ABERTO_NO_SITE], datas: ["1ª praça", "2ª praça"] },
  {
    id: "demo-018",
    estado: "corrigido",
    tom: "atencao",
    frases: [CORRIGIDO, "Lance mínimo: o anúncio coletado informava R$ 363.000,00; a página do leiloeiro mostra R$ 330.000,00.", ABERTO_NO_SITE],
  },
  {
    id: "demo-008",
    estado: "conferido",
    tom: "ok",
    frases: [CONFERIDO, ABERTO_NO_SITE, "No site, a venda aparece como: Venda Direta.", "Compra imediata no site: R$ 979.000,00."],
    datas: ["1º Ciclo", "2º Ciclo"],
  },
  {
    id: "demo-014",
    estado: "presenca",
    tom: "ok",
    frases: ["A data e o valor deste anúncio aparecem na página do leiloeiro (conferência simples, sem leitura campo a campo).", `Página de example.com aberta ${LIDA_HOJE}.`],
  },
  {
    id: "demo-002",
    estado: "vedado",
    tom: "neutro",
    frases: ["O site do leiloeiro não permite leitura automática. Confira a data e o valor direto na página.", `Tentativa de leitura em example.com ${LIDA_HOJE}.`],
  },
  {
    id: "demo-010",
    estado: "nao_encontrada",
    tom: "atencao",
    origem: true, // licitação sem leiloeiro: a página é a "de origem"
    frases: ["A página do anúncio não foi encontrada no site de origem: ele pode ter sido retirado. Confira antes de se programar.", `Tentativa de leitura em example.com ${LIDA_HOJE}.`],
  },
  { id: "demo-012", estado: "corrigido", tom: "atencao", frases: [CORRIGIDO, "Situação: aberto no anúncio coletado; arrematado na página do leiloeiro."] },
];

/** Texto à vista de cada parte do quadro "No site do leiloeiro" (título, frases e link), na ordem em que aparecem. */
const partesDoOficial = (pagina) =>
  pagina.locator(t("oficial")).evaluate((quadro) =>
    [...quadro.querySelectorAll("h3, p, li, a")].map((el) => {
      const copia = el.cloneNode(true);
      copia.querySelectorAll(".so-leitor").forEach((x) => x.remove());
      return copia.textContent.replace(/\s+/g, " ").trim();
    }),
  );

/** Nome de cada data na lista das praças, sem o que só o leitor de tela ouve. */
const nomesDasDatas = (pagina) =>
  pagina.locator(".detalhe-pracas .detalhe-praca-topo > strong").evaluateAll((nomes) =>
    nomes.map((el) => {
      const copia = el.cloneNode(true);
      copia.querySelectorAll(".so-leitor").forEach((x) => x.remove());
      return copia.textContent.replace(/\s+/g, " ").trim();
    }),
  );

/** O quadro dos dados de demonstração, estado por estado: texto, lugar na tela, link, nomes das datas e medidas. */
async function oficial({ abrir }, tema, tela) {
  const sufixo = `${tela.width}-${tema === "dark" ? "escuro" : "claro"}`;
  for (const caso of OFICIAIS) {
    const onde = `oficial ${caso.id} ${sufixo}`;
    const { pagina, problemas, foto, fechar } = await abrir({ tema, tela, hash: `#imovel-${caso.id}` });
    const quadro = pagina.locator(t("oficial"));
    await quadro.waitFor();
    const de = caso.origem ? "de origem" : "do leiloeiro";
    assert.deepEqual(await partesDoOficial(pagina), [`No site ${de}`, ...caso.frases, `Abrir a página ${de}`], onde);
    assert.equal(await quadro.getAttribute("data-estado"), caso.estado, onde);
    assert.match(await quadro.getAttribute("class"), new RegExp(`detalhe-oficial-${caso.tom}$`), onde);
    // Um quadro só, na seção do leilão: depois das datas e antes das linhas de avaliação.
    assert.equal(await quadro.count(), 1, onde);
    assert.equal(await pagina.locator(`${t("secao-leilao")} > .detalhe-pracas ~ ${t("oficial")} ~ .detalhe-linhas`).count(), 1, onde);
    // O link leva ao anúncio, em outra janela.
    const link = pagina.locator(t("oficial-link"));
    assert.equal(await link.getAttribute("href"), BASE.find((i) => i.id === caso.id).url, onde);
    assert.equal(await link.getAttribute("target"), "_blank", onde);
    assert.equal(await link.getAttribute("rel"), "noopener noreferrer", onde);
    if (caso.datas) assert.deepEqual(await nomesDasDatas(pagina), caso.datas, onde);
    // Licitação sem leiloeiro: o que falta é um item só, e a orientação não manda ao "site do leiloeiro".
    if (caso.id === "demo-010") {
      const falta = (await pagina.locator(t("faltam-no-anuncio")).innerText()).replace(/\s+/g, " ").trim();
      assert.equal(falta, "Falta no anúncio: leiloeiro. Procure no site de origem antes de decidir.", onde);
    }
    await conferirTela(pagina, onde);
    await quadro.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await foto(`detalhe-oficial-${caso.id.replace("demo-", "")}-${caso.estado}-${sufixo}`);
    assert.deepEqual(problemas, [], onde);
    await fechar();
  }
}

/**
 * O mesmo site tem um nome só na página: o botão ("Ver no site do leiloeiro" ou "Ver no site de origem"), a frase
 * do que falta no anúncio e o título do quadro da conferência concordam, imóvel por imóvel.
 */
async function nomeDoSite({ abrir }) {
  const vistos = { leiloeiroSemNome: 0, origem: 0 };
  for (const imovel of BASE) {
    const onde = `nome do site ${imovel.id}`;
    const { pagina, problemas, fechar } = await abrir({ tela: PEQUENO, hash: `#imovel-${imovel.id}` });
    await pagina.waitForSelector(t("secao-leilao"));
    const textoDe = async (teste) => {
      const alvo = pagina.locator(t(teste));
      return (await alvo.count()) ? (await alvo.first().innerText()).replace(/\s+/g, " ").trim() : null;
    };
    const botao = await textoDe("site-leiloeiro");
    const falta = await textoDe("faltam-no-anuncio");
    const quadro = (await pagina.locator(`${t("oficial")} h3`).count()) ? (await pagina.locator(`${t("oficial")} h3`).first().innerText()).trim() : null;
    if (botao) {
      assert.match(botao, /^Ver no site (do leiloeiro|de origem)$/, onde);
      const nome = botao.replace("Ver no ", "");
      if (falta && imovel.modalidade !== "venda_direta") assert.ok(falta.endsWith(`Procure no ${nome} antes de decidir.`), `${onde}: o botão diz "${botao}" e a frase diz "${falta}"`);
      if (quadro) assert.equal(quadro, `No ${nome}`, `${onde}: o botão diz "${botao}" e o quadro da conferência, "${quadro}"`);
      const semNome = !String(imovel.leiloeiro ?? "").trim();
      if (semNome && nome === "site do leiloeiro" && falta) vistos.leiloeiroSemNome += 1;
      if (nome === "site de origem" && falta) vistos.origem += 1;
    }
    assert.deepEqual(problemas, [], onde);
    await fechar();
  }
  assert.ok(vistos.leiloeiroSemNome > 0, "nenhum leilão sem nome de leiloeiro nos dados de demonstração: o ensaio ficou sem o caso que importa");
  assert.ok(vistos.origem > 0, "nenhum anúncio de site de origem com item faltando nos dados de demonstração");
}

/** O que os dados de demonstração não trazem: registro sem o bloco, bloco malformado, leitura antiga, avisos e nomes fora de medida. */
async function oficialVariado({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENO, hash: "#imovel-demo-007" });
  await pagina.waitForSelector(t("praca-proxima"));
  await pagina.waitForFunction(() => !document.querySelector(".detalhe-conteudo .esqueleto"));
  assert.equal(await pagina.locator(t("oficial")).count(), 0, "registro sem o bloco não mostra o quadro");
  assert.deepEqual(await nomesDasDatas(pagina), ["1ª praça", "2ª praça"]);

  /** Serve demo-016 com outro bloco `oficial` e espera a tela: `estado` null quer dizer "sem quadro". */
  const com = async (bloco, estado, mudar = () => {}) => {
    await pagina.goto(pagina.url().replace(/#.*/, "#imovel-demo-016"));
    await comImoveis(pagina, (lista) => {
      const x = lista.find((i) => i.id === "demo-016");
      if (bloco === undefined) delete x.oficial;
      else x.oficial = bloco;
      mudar(x);
      return lista;
    });
    await pagina.waitForSelector(t("praca-proxima"));
    await pagina.waitForFunction(() => !document.querySelector(".detalhe-conteudo .esqueleto"));
    if (estado === null) await pagina.waitForFunction((s) => !document.querySelector(s), t("oficial"));
    else await pagina.waitForSelector(`${t("oficial")}[data-estado="${estado}"]`);
  };
  const LIDO = { em: "2026-12-29T07:00:00-03:00", site: "Leilões Exemplo", lido: true };

  // Malformado: o quadro some, o resto da página fica e as datas seguem com o nome comum.
  for (const ruim of [
    "conferido",
    { ...LIDO, em: "ontem cedo" },
    { ...LIDO, lido: "sim" },
    { ...LIDO, metodo: "adivinhacao" },
    { ...LIDO, corrigido: [{ campo: "lance_min", de: 1, para: "barato" }], rotulos: ["1º Ciclo", "2º Ciclo"] },
  ]) {
    await com(ruim, null);
    assert.equal(await pagina.locator(t("oficial")).count(), 0, JSON.stringify(ruim));
    assert.deepEqual(await nomesDasDatas(pagina), ["1ª praça", "2ª praça"], JSON.stringify(ruim));
    assert.match(await pagina.locator(t("praca-proxima")).innerText(), /R\$\s2\.500\.000,00/);
    assert.equal(await pagina.locator(t("secao-documentos")).count(), 1);
  }

  // Nomes do site: só valem com um para cada data; nome vazio deixa aquela data com o nome comum.
  // Sem a situação no bloco, a frase só afirma a data e o valor.
  const explicadas = pagina.locator(".detalhe-pracas .detalhe-praca-topo > strong .termo");
  await com({ ...LIDO, rotulos: ["1º Ciclo"] }, "conferido");
  assert.deepEqual(await nomesDasDatas(pagina), ["1ª praça", "2ª praça"]);
  assert.equal(await explicadas.count(), 2);
  assert.deepEqual(await partesDoOficial(pagina), [
    "No site do leiloeiro",
    `Conferido na página do leiloeiro (Leilões Exemplo) ${LIDA_HOJE}: data e valor conferem.`,
    "Abrir a página do leiloeiro",
  ]);
  await com({ ...LIDO, rotulos: ["1º Encerramento", ""] }, "conferido");
  assert.deepEqual(await nomesDasDatas(pagina), ["1º Encerramento", "2ª praça"]);
  assert.equal(await explicadas.count(), 1, "o nome dado pelo site não leva a explicação de praça");

  // Leitura de ontem e leitura antiga (mais de 48 horas).
  await com({ ...LIDO, em: "2026-12-28T06:21:00-03:00", situacao: "aberto" }, "conferido");
  assert.match(await pagina.locator(t("oficial-frase")).innerText(), /^Conferido na página do leiloeiro \(Leilões Exemplo\) ontem, às 6h21: data, valor e situação conferem\.$/);
  assert.equal(await pagina.locator(t("oficial-antiga")).count(), 0);
  await com({ ...LIDO, em: "2026-12-26T06:21:00-03:00", situacao: "aberto" }, "conferido");
  assert.match(await pagina.locator(t("oficial-frase")).innerText(), /^Conferido na página do leiloeiro \(Leilões Exemplo\) em 26\/12: data, valor e situação conferem\.$/);
  assert.equal(await pagina.locator(t("oficial-antiga")).innerText(), "Esta conferência tem mais de dois dias: a página pode ter mudado desde então.");
  assert.match(await pagina.locator(t("oficial")).getAttribute("class"), /detalhe-oficial-neutro$/, "conferência antiga não leva o tom de acerto");
  await conferirTela(pagina, "oficial: leitura antiga");
  await pagina.locator(t("oficial")).evaluate((el) => el.scrollIntoView({ block: "center" }));
  await foto("detalhe-oficial-antiga");

  // Aviso do leitor: a tela mostra cada um e não afirma que tudo confere. Várias correções: uma linha para cada.
  const avisos = [
    "A página do leiloeiro só mostra datas que já passaram e não diz se o lote foi encerrado. Confira no site se ele ainda está à venda.",
    "O lance mínimo lido na página do leiloeiro difere demais do informado pela fonte e não foi usado.",
  ];
  await com({ ...LIDO, situacao: "aberto", situacao_texto: "Aberto para lances", avisos }, "lido");
  assert.deepEqual(await partesDoOficial(pagina), [
    "No site do leiloeiro",
    `Página do leiloeiro (Leilões Exemplo) lida ${LIDA_HOJE}.`,
    ABERTO_NO_SITE,
    ...avisos,
    "Abrir a página do leiloeiro",
  ]);
  assert.match(await pagina.locator(t("oficial")).getAttribute("class"), /detalhe-oficial-atencao$/);
  await conferirTela(pagina, "oficial: avisos");
  await pagina.locator(t("oficial")).evaluate((el) => el.scrollIntoView({ block: "center" }));
  await foto("detalhe-oficial-avisos");

  const corrigido = [
    { campo: "data", de: "2027-02-11T14:00:00-03:00", para: "2027-02-13T14:30:00-03:00" },
    { campo: "lance_min", de: null, para: 2500000 },
    { campo: "avaliacao", de: 2400000, para: 2500000 },
  ];
  await com({ ...LIDO, site: "leiloes-de-exemplo-com-nome-comprido.example.com", situacao: "aberto", corrigido, avisos: [avisos[1]] }, "corrigido");
  assert.deepEqual(await pagina.locator(`${t("oficial-correcoes")} li`).allInnerTexts().then((l) => l.map(semEspaco)), [
    "Data: o anúncio coletado informava 11/02/2027, às 14h; a página do leiloeiro mostra 13/02/2027, às 14h30.",
    "Lance mínimo: o anúncio coletado não informava; a página do leiloeiro mostra R$ 2.500.000,00.",
    "Avaliação: o anúncio coletado informava R$ 2.400.000,00; a página do leiloeiro mostra R$ 2.500.000,00.",
  ]);
  assert.equal(await pagina.locator(t("oficial-aviso")).count(), 1);
  await conferirTela(pagina, "oficial: várias correções");
  await pagina.locator(t("oficial")).evaluate((el) => el.scrollIntoView({ block: "center" }));
  await foto("detalhe-oficial-correcoes");

  // Página não lida por falha passageira, e site sem leitor em que nada foi conferido.
  await com({ em: LIDO.em, site: "example.com", lido: false, motivo: "rede" }, "sem_leitura");
  assert.deepEqual(await partesDoOficial(pagina), [
    "No site do leiloeiro",
    "Não foi possível conferir na página do leiloeiro nesta atualização.",
    `Tentativa de leitura em example.com ${LIDA_HOJE}.`,
    "Abrir a página do leiloeiro",
  ]);
  await com({ em: LIDO.em, site: "example.com", lido: true, metodo: "presenca" }, "aberta");
  assert.deepEqual(await partesDoOficial(pagina), [
    "No site do leiloeiro",
    "A página do leiloeiro foi aberta, mas este site ainda não tem leitura campo a campo: confira a data e o valor lá.",
    `Página de example.com aberta ${LIDA_HOJE}.`,
    "Abrir a página do leiloeiro",
  ]);

  // Endereço que não é https: o quadro fica, sem link.
  await com({ ...LIDO, situacao: "aberto" }, "conferido", (x) => void (x.url = "http://www.example.com/lotes/demo-016"));
  assert.equal(await pagina.locator(t("oficial-link")).count(), 0);
  assert.deepEqual(problemas, []);
  await fechar();
}

const ETAPAS = {
  fluxo: async (f) => {
    for (const modo of ["web", "artefato"]) for (const tema of ["light", "dark"]) await fluxo(f, modo, tema);
  },
  copiar,
  larga: async (f) => {
    await telaLarga(f, "web", "light");
    await telaLarga(f, "artefato", "dark");
  },
  variacoes,
  alertas,
  acompanhamento: async (f) => {
    await acompanhamento(f, "dark", PEQUENO);
    await acompanhamento(f, "light", LARGO);
  },
  fotos: fotosEExtremos,
  regras: semRegras,
  custos: async (f) => {
    await custos(f, "web", "light", PEQUENO);
    await custos(f, "artefato", "dark", PEQUENO);
    await custos(f, "artefato", "light", LARGO);
  },
  "custos-variados": custosVariados,
  dd: async (f) => {
    await dueDiligence(f, "light", PEQUENO);
    await dueDiligence(f, "dark", PEQUENO);
    await dueDiligence(f, "dark", LARGO);
  },
  "dd-sem-recursos": ddSemRecursos,
  processo: processoInformado,
  "uma-data": umaData,
  oficial: async (f) => {
    await oficial(f, "light", PEQUENO);
    await oficial(f, "dark", PEQUENO);
    await oficial(f, "dark", LARGO);
    await oficialVariado(f);
    await nomeDoSite(f);
  },
  "regra-por-tipo": regraPorTipo,
  ausentes: async (f) => {
    await ausentes(f, "light");
    await ausentes(f, "dark");
  },
};

const pedidas = process.argv.slice(2);
await comNavegador(async (ferramentas) => {
  for (const [nome, fn] of Object.entries(ETAPAS)) {
    if (pedidas.length && !pedidas.includes(nome)) continue;
    await fn(ferramentas);
    console.log(`ok: ${nome}`);
  }
});
