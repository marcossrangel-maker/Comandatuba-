/**
 * Visão de mapa da tela Explorar: bolhas, zoom, arrasto, pinça, folha do município em carrossel, lista por
 * município, imóveis sem município, filtros, erro na malha e desempenho com 600 imóveis.
 * Roda nos modos web e artefato simulado, claro e escuro, em 360 e 1280 px de largura.
 * Rodar: node app/tests/e2e/mapa.mjs        (imagens em app/tests/saida/, prefixo mapa-)
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { comNavegador, folhaDaCidade, tocar } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const PEQUENA = { width: 360, height: 760 };
const GRANDE = { width: 1280, height: 800 };
const ler = (caminho) => JSON.parse(readFileSync(new URL(`../../${caminho}`, import.meta.url), "utf8"));
const municipios = ler("ref/municipios.json");
const brutos = ler("data/imoveis.json");

const escala = (p) => p.locator(t("mapa-quadro")).evaluate((el) => Number(el.dataset.escala));
const numero = (texto) => Number((texto.match(/\d+/) ?? ["0"])[0]);
const parado = (p) => p.waitForTimeout(520);
const posicaoDoGrupo = (p) => p.locator(".mapa-desenho g").getAttribute("transform");

/** Soma das bolhas, mais os sem município, igual à contagem escrita na tela. */
async function conferirSoma(pagina, onde) {
  const total = numero(await pagina.locator(t("contagem-resultados")).innerText());
  const nasBolhas = (await pagina.locator(".mapa-bolha-disco").allInnerTexts()).reduce((s, n) => s + Number(n), 0);
  const fora = pagina.locator(t("mapa-sem-municipio"));
  const sem = (await fora.count()) ? numero(await fora.innerText()) : 0;
  assert.equal(nasBolhas + sem, total, `${onde}: ${nasBolhas} nas bolhas, ${sem} fora do mapa, ${total} no total`);
  return { total, sem };
}

/** Embaixo da bolha: a contagem quando ela reúne municípios ("47 imóveis"); o nome quando é um só. */
async function conferirRotulos(pagina, onde) {
  const bolhas = await pagina.locator(t("mapa-bolha")).evaluateAll((lista) =>
    lista.map((el) => ({
      varios: el.dataset.municipios !== "1",
      numero: el.querySelector(".mapa-bolha-disco").textContent,
      rotulo: el.querySelector(".mapa-bolha-nome")?.textContent ?? null,
      ibge: el.dataset.ibge,
    })),
  );
  for (const b of bolhas.filter((x) => x.rotulo !== null)) {
    if (b.varios) assert.match(b.rotulo, new RegExp(`^${b.numero} imóveis$`), onde);
    else assert.equal(b.rotulo, municipios.find((m) => String(m.ibge) === b.ibge).nome, onde);
  }
  return bolhas.length;
}

async function conferirTela(pagina, onde) {
  const achados = await pagina.evaluate(() => {
    const folha = [...document.querySelectorAll(".folha-corpo")].pop();
    const area = folha ?? document.getElementById("principal");
    const raiz = folha ? folha.closest(".folha") : document.querySelector(".mapa-visao");
    const pequenos = [];
    for (const el of raiz.querySelectorAll("button, a[href]")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || el.classList.contains("cartao-link")) continue;
      if (r.height < 43.5 || r.width < 43.5) pequenos.push(`${el.className} ${r.width}x${r.height}`);
    }
    return { sobra: area.scrollWidth - area.clientWidth, pequenos, h1: document.querySelectorAll("h1").length };
  });
  assert.ok(achados.sobra <= 0, `${onde}: conteúdo ${achados.sobra}px mais largo que a tela`);
  assert.deepEqual(achados.pequenos, [], `${onde}: alvos de toque pequenos`);
  assert.equal(achados.h1, 1);
}

/**
 * Espera a folha receber o foco. ui/Folha.js liga o Esc depois da primeira pintura: apertado antes disso
 * (só um robô consegue), ele se perde. Espera também passar a guarda de toque da folha.
 */
const folhaAberta = folhaDaCidade;

async function abrirMapa(pagina) {
  await pagina.waitForSelector(t("cartao"));
  await pagina.locator(`${t("visao")} [data-valor="mapa"]`).click();
  await pagina.waitForSelector(t("mapa-bolha"));
  await pagina.waitForSelector(`${t("mapa-quadro")}[data-escala]`);
}

/** Rola a página até o quadro ficar inteiro abaixo do topo fixo e devolve a caixa dele. */
async function mostrarQuadro(pagina) {
  await pagina.evaluate(() => {
    const area = document.getElementById("principal");
    const topo = document.querySelector(".explorar-topo").getBoundingClientRect().height;
    const quadro = document.querySelector(".mapa-quadro").getBoundingClientRect();
    area.scrollTop += quadro.top - area.getBoundingClientRect().top - topo - 12;
  });
  await pagina.waitForTimeout(100);
  return pagina.locator(t("mapa-quadro")).boundingBox();
}

async function percorrer({ abrir }, modo, tema, tela) {
  const nome = `mapa-${modo}-${tema === "dark" ? "escuro" : "claro"}-${tela.width}`;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela });
  await abrirMapa(pagina);
  await parado(pagina);
  const { sem } = await conferirSoma(pagina, nome);
  assert.equal(sem, 1, "a demonstração tem um imóvel sem município");
  await conferirTela(pagina, nome);
  await foto(`${nome}-1-inicio`);
  await mostrarQuadro(pagina);
  await foto(`${nome}-2-quadro`);

  // Zoom por botões, com limite, e enquadrar.
  const inicial = await escala(pagina);
  await pagina.locator(t("mapa-mais")).click();
  await parado(pagina);
  assert.ok((await escala(pagina)) > inicial * 1.5, `${nome}: não aproximou`);
  await conferirSoma(pagina, `${nome}, aproximado`);
  await pagina.locator(t("mapa-enquadrar")).click();
  await parado(pagina);
  assert.ok(Math.abs((await escala(pagina)) - inicial) < 0.01, `${nome}: não enquadrou`);
  for (let i = 0; i < 4 && (await pagina.locator(t("mapa-menos")).getAttribute("aria-disabled")) !== "true"; i += 1) {
    await pagina.locator(t("mapa-menos")).click();
    await parado(pagina);
  }
  assert.equal(await pagina.locator(t("mapa-menos")).getAttribute("aria-disabled"), "true");
  await conferirSoma(pagina, `${nome}, estado inteiro`);
  assert.ok((await conferirRotulos(pagina, `${nome}, estado inteiro`)) > 0);
  await pagina.locator(t("mapa-enquadrar")).click();
  await parado(pagina);

  // Bolha com vários municípios aproxima; bolha de um município abre a folha.
  const agrupada = pagina.locator(`${t("mapa-bolha")}.mapa-bolha-varios`).first();
  if (await agrupada.count()) {
    await agrupada.click();
    await parado(pagina);
    assert.ok((await escala(pagina)) > inicial, `${nome}: a bolha com anel não aproximou`);
    await conferirSoma(pagina, `${nome}, dentro do grupo`);
    await foto(`${nome}-3-aproximado`);
    await pagina.locator(t("mapa-enquadrar")).click();
    await parado(pagina);
  }
  const simples = pagina.locator(`${t("mapa-bolha")}[data-municipios="1"]`).first();
  const ibge = await simples.getAttribute("data-ibge");
  await simples.click();
  await folhaAberta(pagina);
  assert.equal(await pagina.locator(".folha-titulo").innerText(), municipios.find((m) => String(m.ibge) === ibge).nome);
  await conferirTela(pagina, `${nome}, folha`);
  await foto(`${nome}-4-folha`);

  // Coração na folha grava sem fechar; o cartão leva ao detalhe; voltar devolve o mapa.
  await pagina.locator(`${t("folha-mapa-municipio")} ${t("coracao")}`).first().click();
  await pagina.waitForSelector(`${t("folha-mapa-municipio")} ${t("coracao")}[aria-pressed="true"]`);
  await pagina.locator(`${t("folha-mapa-municipio")} ${t("cartao-link")}`).first().click();
  await pagina.waitForSelector(".tela-detalhe");
  await pagina.evaluate(() => (location.hash = "#explorar"));
  await pagina.waitForSelector(t("mapa-bolha"));

  // Sem município: folha própria.
  await pagina.locator(t("mapa-sem-municipio")).click();
  await folhaAberta(pagina);
  assert.equal(await pagina.locator(`${t("folha-mapa-municipio")} ${t("cartao")}`).count(), sem);
  await foto(`${nome}-5-sem-municipio`);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-mapa-municipio"), { state: "detached" });

  // Lista por município, só com o teclado.
  const linha = pagina.locator(t("mapa-municipio-linha")).first();
  await linha.focus();
  await foto(`${nome}-6-lista`);
  await pagina.keyboard.press("Enter");
  await folhaAberta(pagina);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-mapa-municipio"), { state: "detached" });
  await pagina.waitForTimeout(60);
  assert.ok(await linha.evaluate((el) => el === document.activeElement), `${nome}: o foco não voltou à linha`);

  // Teclado no quadro.
  await pagina.locator(t("mapa-quadro")).focus();
  await pagina.keyboard.press("+");
  await parado(pagina);
  const antes = await posicaoDoGrupo(pagina);
  await pagina.keyboard.press("ArrowRight");
  await parado(pagina);
  assert.notEqual(await posicaoDoGrupo(pagina), antes, `${nome}: a seta não moveu o mapa`);

  // O filtro em uso vale no mapa.
  await pagina.locator(t("categoria-sitios")).click();
  await parado(pagina);
  await conferirSoma(pagina, `${nome}, só sítios`);

  if (modo === "artefato") assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, [], nome);
  await fechar();
}

/**
 * A caneta do celular ou do tablet rola a página como o dedo, mas chega ao app como ponteiro do tipo "pen". O
 * ensaio usa o gesto de toque de verdade (é o navegador que rola) e só troca o tipo informado ao app: com o
 * mapa aproximado pela busca, deslizar na vertical continua rolando a página, quantas vezes for.
 */
async function caneta({ abrir }) {
  const { pagina, problemas, fechar } = await abrir({
    tela: PEQUENA,
    antes: (p) =>
      p.addInitScript(() => {
        const original = Object.getOwnPropertyDescriptor(PointerEvent.prototype, "pointerType");
        Object.defineProperty(PointerEvent.prototype, "pointerType", {
          get() {
            const tipo = original.get.call(this);
            return tipo === "touch" ? "pen" : tipo;
          },
        });
      }),
  });
  await abrirMapa(pagina);
  await parado(pagina);
  const inicial = await escala(pagina);
  await pagina.locator(t("mapa-campo-cidade")).fill("atib");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  await pagina.waitForTimeout(700);
  const naCidade = await escala(pagina);
  assert.ok(naCidade > inicial * 2, `a busca por uma cidade não aproximou o mapa (${inicial} para ${naCidade})`);
  const trilha = (de, ate, n = 10) =>
    Array.from({ length: n + 1 }, (_, i) => [[de[0] + ((ate[0] - de[0]) * i) / n, de[1] + ((ate[1] - de[1]) * i) / n]]);
  const rolagem = () => pagina.evaluate(() => document.getElementById("principal").scrollTop);
  const gestoVertical = () => pagina.locator(t("mapa-quadro")).evaluate((el) => el.style.touchAction);
  assert.equal(await gestoVertical(), "pan-y");
  for (const vez of [1, 2]) {
    await pagina.locator("#principal").evaluate((el) => (el.scrollTop = 0));
    await pagina.waitForTimeout(150);
    const caixa = await pagina.locator(t("mapa-quadro")).boundingBox();
    const meio = caixa.x + caixa.width / 2;
    const partida = await rolagem();
    await tocar(pagina, trilha([meio, caixa.y + 170], [meio, caixa.y + 30]));
    await parado(pagina);
    assert.ok((await rolagem()) > partida + 60, `caneta: deslizar sobre o mapa aproximado pela busca não rolou a página (vez ${vez})`);
    assert.equal(await gestoVertical(), "pan-y", `caneta: depois de rolar a página (vez ${vez}), o mapa tomou o gesto vertical`);
  }
  assert.equal(await escala(pagina), naCidade);
  assert.deepEqual(problemas, []);
  await fechar();
}

async function gestos({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENA });
  await abrirMapa(pagina);
  await parado(pagina);
  let q = await mostrarQuadro(pagina);
  const [cx, cy] = [q.x + q.width / 2, q.y + q.height / 2];
  const trilha = (de, ate, n = 10) =>
    Array.from({ length: n + 1 }, (_, i) => [[de[0] + ((ate[0] - de[0]) * i) / n, de[1] + ((ate[1] - de[1]) * i) / n]]);
  const rolagem = () => pagina.evaluate(() => document.getElementById("principal").scrollTop);

  // Com o estado inteiro à vista, deslizar para cima sobre o mapa rola a página.
  assert.equal(await pagina.locator(t("mapa-quadro")).evaluate((el) => el.style.touchAction), "pan-y");
  const antes = await rolagem();
  await tocar(pagina, trilha([cx, cy + 80], [cx, cy - 80]));
  await parado(pagina);
  assert.ok((await rolagem()) > antes + 60, "a página não rolou com o estado inteiro à vista");
  q = await mostrarQuadro(pagina);

  // Pinça: dois dedos se afastando aproximam, sem rolar a página.
  const inicial = await escala(pagina);
  const base = await rolagem();
  const [px, py] = [q.x + q.width / 2, q.y + q.height / 2];
  const pinca = (de, ate, n = 14) =>
    Array.from({ length: n + 1 }, (_, i) => {
      const d = de + ((ate - de) * i) / n;
      return [[px - d, py], [px + d, py]];
    });
  await tocar(pagina, pinca(25, 125));
  await parado(pagina);
  const aproximada = await escala(pagina);
  assert.ok(aproximada > inicial * 3, `a pinça foi de ${inicial} a ${aproximada}`);
  assert.equal(await rolagem(), base);
  assert.equal(await pagina.locator(t("folha-mapa-municipio")).count(), 0);
  await foto("mapa-gestos-pinca");

  // Aproximado, um dedo arrasta o mapa nos dois eixos e a página fica parada.
  assert.equal(await pagina.locator(t("mapa-quadro")).evaluate((el) => el.style.touchAction), "none");
  const de = await posicaoDoGrupo(pagina);
  await tocar(pagina, trilha([px, py], [px - 60, py - 70]));
  await parado(pagina);
  const [a, b] = [de, await posicaoDoGrupo(pagina)].map((m) => m.match(/-?[\d.]+/g).map(Number));
  assert.ok(Math.abs(b[4] - a[4] + 60) < 12 && Math.abs(b[5] - a[5] + 70) < 12, `arrasto: ${a} para ${b}`);
  assert.equal(await rolagem(), base);

  // Fora do mapa, o dedo rola a página.
  const legenda = await pagina.locator(".mapa-legenda").boundingBox();
  await tocar(pagina, trilha([cx, legenda.y + 20], [cx, legenda.y - 150]));
  await parado(pagina);
  assert.ok((await rolagem()) > base + 60, "a página não rolou fora do mapa");
  q = await mostrarQuadro(pagina);

  // Arrastar começando em uma bolha não a abre; tocar abre.
  await pagina.locator(t("mapa-enquadrar")).click();
  await parado(pagina);
  const bolha = pagina.locator(`${t("mapa-bolha")}[data-municipios="1"]`).first();
  const c = await bolha.boundingBox();
  const [bx, by] = [c.x + c.width / 2, c.y + c.height / 2];
  await tocar(pagina, trilha([bx, by], [bx + 50, by]));
  await parado(pagina);
  assert.equal(await pagina.locator(t("folha-mapa-municipio")).count(), 0, "o arrasto abriu a bolha");
  await pagina.locator(t("mapa-enquadrar")).click();
  await parado(pagina);
  await bolha.tap();
  await folhaAberta(pagina);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-mapa-municipio"), { state: "detached" });

  // A busca por uma cidade aproxima o mapa sozinha: o dedo que desliza sobre ele continua rolando a página,
  // quantas vezes for, e a cidade fica no quadro. Só quando a pessoa arrasta de lado o mapa passa a ser dela.
  await pagina.locator(t("mapa-campo-cidade")).fill("atib");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  await pagina.waitForTimeout(700);
  const naCidade = await escala(pagina);
  assert.ok(naCidade > inicial * 2, `a busca por uma cidade não aproximou o mapa (${inicial} para ${naCidade})`);
  const gestoVertical = () => pagina.locator(t("mapa-quadro")).evaluate((el) => el.style.touchAction);
  assert.equal(await gestoVertical(), "pan-y", "com o enquadramento automático, o gesto vertical é da página");
  for (const vez of [1, 2]) {
    await pagina.locator("#principal").evaluate((el) => (el.scrollTop = 0));
    await pagina.waitForTimeout(150);
    const caixa = await pagina.locator(t("mapa-quadro")).boundingBox();
    const meio = caixa.x + caixa.width / 2;
    const partida = await rolagem();
    await tocar(pagina, trilha([meio, caixa.y + 170], [meio, caixa.y + 30]));
    await parado(pagina);
    assert.ok((await rolagem()) > partida + 60, `deslizar sobre o mapa aproximado pela busca não rolou a página (vez ${vez})`);
    assert.equal(await gestoVertical(), "pan-y", `depois de rolar a página (vez ${vez}), o mapa tomou o gesto vertical`);
  }
  assert.equal(await escala(pagina), naCidade);
  const noQuadro = await pagina.locator(t("mapa-quadro")).boundingBox();
  const daCidade = await pagina.locator(`${t("mapa-bolha")} .mapa-bolha-disco`).first().boundingBox();
  assert.ok(
    daCidade.x >= noQuadro.x && daCidade.x + daCidade.width <= noQuadro.x + noQuadro.width && daCidade.y >= noQuadro.y && daCidade.y + daCidade.height <= noQuadro.y + noQuadro.height,
    "a cidade saiu do quadro com o dedo que só rolava a página",
  );
  const antesDoLado = await posicaoDoGrupo(pagina);
  const altura = noQuadro.y + noQuadro.height * 0.75;
  await tocar(pagina, trilha([noQuadro.x + noQuadro.width / 2 + 40, altura], [noQuadro.x + noQuadro.width / 2 - 40, altura + 4]));
  await parado(pagina);
  assert.notEqual(await posicaoDoGrupo(pagina), antesDoLado, "o arrasto de lado não moveu o mapa");
  assert.equal(await gestoVertical(), "none", "depois do arrasto de lado, o gesto vertical é do mapa");
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Troca os dados do coletor por uma lista montada aqui. */
async function comImoveis(pagina, lista) {
  await pagina.route(/\/data\/imoveis\.json/, (rota) => rota.fulfill({ json: lista }));
  await pagina.reload();
}

function muitos(n) {
  const base = brutos.find((i) => i.ibge);
  return Array.from({ length: n }, (_, i) => {
    // Um terço concentrado em 12 municípios, o resto espalhado por 220.
    const m = i % 3 === 0 ? municipios[(i % 12) * 40] : municipios[(i * 7) % 220 + 200];
    const sem = i % 50 === 0;
    return {
      ...base,
      id: `teste-${i}`,
      municipio: sem ? null : m.nome,
      ibge: sem ? null : m.ibge,
      dist_capital_km: sem ? null : m.dist_capital_km,
    };
  });
}

/** Com o mapa parado, nenhum nome aparece cortado pela borda lateral do quadro. */
async function conferirNomes(pagina, onde) {
  // O nome anda para dentro logo depois de o mapa parar: espera um pouco pela última posição.
  await pagina.waitForTimeout(500);
  const cortados = await pagina.evaluate(() => {
    const q = document.querySelector(".mapa-quadro").getBoundingClientRect();
    return [...document.querySelectorAll(".mapa-bolha-nome")]
      .filter((el) => {
        const n = el.getBoundingClientRect();
        const atravessa = (borda) => n.left < borda && n.right > borda;
        return n.bottom > q.top && n.top < q.bottom && (atravessa(q.left) || atravessa(q.right));
      })
      .map((el) => el.textContent);
  });
  assert.deepEqual(cortados, [], `${onde}: nome cortado na borda do mapa`);
}

async function seiscentos({ abrir }, tela, tema) {
  const nome = `mapa-600-${tela.width}`;
  const { pagina, problemas, foto, fechar } = await abrir({ tela, tema });
  await comImoveis(pagina, muitos(600));
  await abrirMapa(pagina);
  await parado(pagina);
  const { total, sem } = await conferirSoma(pagina, nome);
  await conferirRotulos(pagina, nome);
  assert.equal(total, 600);
  assert.equal(sem, 12);
  await mostrarQuadro(pagina);
  await conferirNomes(pagina, `${nome}, enquadrado`);
  await foto(`${nome}-1-enquadrado`);

  // Tempo de cada quadro ao arrastar e aproximar, com o processador quatro vezes mais lento.
  const cdp = await pagina.context().newCDPSession(pagina);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  await pagina.locator(t("mapa-mais")).click();
  await parado(pagina);
  await conferirNomes(pagina, `${nome}, aproximado`);
  const medidas = await pagina.evaluate(async () => {
    const quadro = document.querySelector(".mapa-quadro");
    const r = quadro.getBoundingClientRect();
    const evento = (tipo, x, y) =>
      quadro.dispatchEvent(new PointerEvent(tipo, { pointerId: 1, pointerType: "mouse", button: 0, clientX: x, clientY: y, bubbles: true }));
    const [x, y] = [r.left + r.width / 2, r.top + r.height / 2];
    const tempos = [];
    let antes = await new Promise(requestAnimationFrame);
    const medir = async () => {
      const agora = await new Promise(requestAnimationFrame);
      tempos.push(agora - antes);
      antes = agora;
    };
    evento("pointerdown", x, y);
    for (let i = 1; i <= 40; i += 1) {
      evento("pointermove", x + 60 * Math.sin(i / 6), y + 40 * Math.cos(i / 6));
      await medir();
    }
    evento("pointerup", x, y);
    const arrasto = [...tempos].sort((a, b) => a - b);
    tempos.length = 0;
    for (let i = 0; i < 40; i += 1) {
      quadro.dispatchEvent(new WheelEvent("wheel", { ctrlKey: true, deltaY: i < 20 ? -8 : 8, clientX: x, clientY: y, bubbles: true, cancelable: true }));
      await medir();
    }
    const zoom = [...tempos].sort((a, b) => a - b);
    return { arrasto: [arrasto[20], arrasto[37]], zoom: [zoom[20], zoom[37]] };
  });
  console.log(`${nome}, 4x mais lento, ms por quadro (mediana e pior de cada vinte):`, JSON.stringify(medidas));
  assert.ok(medidas.arrasto[0] < 40 && medidas.zoom[0] < 50, `${nome}: lento ${JSON.stringify(medidas)}`);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
  await foto(`${nome}-2-aproximado`);
  await conferirSoma(pagina, `${nome}, aproximado`);

  // Lista: começa curta e abre inteira.
  await pagina.locator(t("mapa-ver-todos")).click();
  const linhas = await pagina.locator(t("mapa-municipio-linha")).count();
  assert.ok(linhas > 100, `${linhas} municípios`);
  await pagina.locator(t("mapa-ver-todos")).click();

  // Carrossel: próximo e anterior param em cada cartão, até o último.
  await pagina.locator(t("mapa-municipio-linha")).first().click();
  await pagina.waitForSelector(t("mapa-carrossel"));
  const cartoes = await pagina.locator(`${t("mapa-carrossel")} ${t("cartao")}`).count();
  assert.ok(cartoes > 2);
  const posicao = pagina.locator(t("mapa-posicao"));
  assert.match(await posicao.innerText(), new RegExp(`1 de ${cartoes}$`));
  assert.equal(await pagina.locator(t("mapa-anterior")).getAttribute("aria-disabled"), "true");
  await foto(`${nome}-3-carrossel`);
  await conferirTela(pagina, `${nome}, carrossel`);
  for (let i = 2; i <= cartoes; i += 1) {
    await pagina.locator(t("mapa-proximo")).click();
    await pagina.waitForFunction(([s, n]) => document.querySelector(s).textContent.includes(` ${n} de`), [t("mapa-posicao"), i]);
    await pagina.waitForTimeout(450);
  }
  assert.equal(await pagina.locator(t("mapa-proximo")).getAttribute("aria-disabled"), "true");
  await foto(`${nome}-4-carrossel-fim`);
  await pagina.locator(t("mapa-anterior")).click();
  await pagina.waitForFunction(([s, n]) => document.querySelector(s).textContent.includes(` ${n} de`), [t("mapa-posicao"), cartoes - 1]);
  assert.deepEqual(problemas, [], nome);
  await fechar();
}

/** A posição do mapa sobrevive à ida ao detalhe; outro resultado volta a enquadrar. */
async function lembrar({ abrir }) {
  const { pagina, problemas, fechar } = await abrir({ reduzido: true });
  await abrirMapa(pagina);
  await parado(pagina);
  const inicial = await escala(pagina);
  await pagina.locator(t("mapa-mais")).click();
  await parado(pagina);
  const guardada = await escala(pagina);
  assert.ok(guardada > inicial);
  await pagina.locator(t("mapa-municipio-linha")).first().click();
  await folhaAberta(pagina);
  await pagina.locator(`${t("folha-mapa-municipio")} ${t("cartao-link")}`).first().click();
  await pagina.waitForSelector(".tela-detalhe");
  await pagina.goBack();
  await pagina.waitForSelector(`${t("mapa-quadro")}[data-escala]`);
  await parado(pagina);
  assert.equal(await escala(pagina), guardada);
  assert.deepEqual(problemas, []);
  await fechar();
}

/** Malha indisponível: a lista continua, com nova tentativa. Sem resultados e com erro nos dados: telas da Explorar. */
async function falhas({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: PEQUENA });
  await pagina.waitForSelector(t("cartao"));
  await pagina.route(/\/ref\/sp-mapa\.json/, (rota) => rota.fulfill({ status: 200, contentType: "application/json", body: "null" }));
  await pagina.reload();
  await pagina.waitForSelector(t("cartao"));
  await pagina.locator(`${t("visao")} [data-valor="mapa"]`).click();
  await pagina.waitForSelector(t("mapa-erro"));
  assert.ok((await pagina.locator(t("mapa-municipio-linha")).count()) > 5);
  await foto("mapa-erro-malha");
  await pagina.unroute(/\/ref\/sp-mapa\.json/);
  await pagina.locator(`${t("mapa-erro")} button`).click();
  await pagina.waitForSelector(t("mapa-bolha"));

  // Só imóveis sem município: o mapa aparece vazio e a contagem à parte leva a eles.
  await comImoveis(pagina, brutos.filter((i) => !i.ibge));
  await pagina.waitForSelector(t("mapa-sem-municipio"));
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-bolha")).count(), 0);
  await foto("mapa-so-sem-municipio");

  await comImoveis(pagina, []);
  await pagina.waitForSelector(".tela-explorar .estado-vazio");
  assert.equal(await pagina.locator(t("mapa")).count(), 0);
  await foto("mapa-vazio");
  assert.deepEqual(problemas, []);

  await pagina.unroute(/\/data\/imoveis\.json/);
  await pagina.route(/\/data\/imoveis\.json/, (rota) => rota.fulfill({ status: 500, body: "" }));
  await pagina.reload();
  await pagina.waitForSelector(t("erro-dados"));
  assert.equal(await pagina.locator(t("mapa")).count(), 0);
  // O próprio teste provocou estas respostas 500.
  assert.deepEqual(problemas.filter((p) => !/500/.test(p)), []);
  await fechar();
}

const so = process.argv[2];
await comNavegador(async (ferramentas) => {
  const etapas = {
    web360: () => percorrer(ferramentas, "web", "light", PEQUENA),
    artefato360: () => percorrer(ferramentas, "artefato", "dark", PEQUENA),
    web1280: () => percorrer(ferramentas, "web", "dark", GRANDE),
    artefato1280: () => percorrer(ferramentas, "artefato", "light", GRANDE),
    gestos: async () => {
      await gestos(ferramentas);
      await caneta(ferramentas);
    },
    lembrar: () => lembrar(ferramentas),
    falhas: () => falhas(ferramentas),
    muitos360: () => seiscentos(ferramentas, PEQUENA, "light"),
    muitos1280: () => seiscentos(ferramentas, GRANDE, "dark"),
  };
  for (const [nome, etapa] of Object.entries(etapas)) {
    if (so && so !== nome) continue;
    await etapa();
    console.log(`ok: ${nome}`);
  }
});
