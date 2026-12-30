/**
 * Busca no mapa da tela Explorar: cidade (campo com sugestões), regiões (pelo trilho e pelo toque no mapa),
 * distância da capital (régua com prévia), aviso de escolhas que se anulam, busca sem resultado com o mapa à
 * vista, toque em qualquer cidade (folha com "buscar só aqui" e "buscar na região") e o botão "Buscar no mapa"
 * da lista. Confere também que o mapa não muda de lugar enquanto as regiões são tocadas.
 * Roda nos modos web e artefato simulado, claro e escuro, em 360, 390 e 1280 px de largura.
 * Rodar: node app/tests/e2e/mapa-busca.mjs [etapa]      (imagens em app/tests/saida/, prefixo busca-mapa-)
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { CELULAR, comNavegador } from "./apoio.mjs";
import { prepararMapa, prepararMunicipios } from "../../js/nucleo/mapa.js";
import { ALTURA_DO_ROTULO, larguraDoNumero, larguraDoRotulo, municipioEm } from "../../js/telas/explorar/mapa-area.js";
import { cidadesDaRegiao, foraDoLimite, nomeCurtoDaRegiao, regioesDoEstado } from "../../js/telas/explorar/mapa-busca-calculo.js";
import { ESCALA_DE_ENQUADRE } from "../../js/telas/explorar/mapa-calculo.js";

const t = (nome) => `[data-teste="${nome}"]`;
const PEQUENA = { width: 360, height: 760 };
const GRANDE = { width: 1280, height: 800 };
const ler = (caminho) => JSON.parse(readFileSync(new URL(`../../${caminho}`, import.meta.url), "utf8"));
const mapa = prepararMapa(ler("ref/sp-mapa.json"));
const municipios = prepararMunicipios(ler("ref/municipios.json"));
const regioes = regioesDoEstado(municipios);
const regiaoDe = (nome) => regioes.find((r) => r.nome === nome);
const porNome = (nome) => municipios.lista.find((m) => m.nome === nome);

const CAMPINAS = "Campinas";
const BAURU = "Bauru";
const VALE = "Vale do Paraíba Paulista";
const PRUDENTE = "Presidente Prudente";

const numero = (texto) => Number((texto.match(/\d+/) ?? ["0"])[0]);
const quantos = (n) => (n === 0 ? "nenhum imóvel" : n === 1 ? "1 imóvel" : `${n} imóveis`);
const parado = (p) => p.waitForTimeout(560);
const escala = (p) => p.locator(t("mapa-quadro")).evaluate((el) => Number(el.dataset.escala));
const total = async (p) => numero(await p.locator(t("contagem-resultados")).innerText());
const marcadas = (p) =>
  p.locator(`${t("mapa-regiao")}[aria-pressed="true"]`).evaluateAll((lista) => lista.map((el) => el.dataset.regiao).sort());
const chip = (p, regiao) => p.locator(`${t("mapa-regiao")}[data-regiao="${regiao}"]`);
const noTrilho = async (p, regiao) => numero(await chip(p, regiao).locator(".mapa-chip-numero").innerText());
const topoDoQuadro = (p) => p.locator(t("mapa-quadro")).evaluate((el) => el.getBoundingClientRect().top);

/** Sem alvo de toque pequeno, sem conteúdo mais largo que a tela e com um título só. */
async function conferirTela(pagina, onde) {
  const achados = await pagina.evaluate(() => {
    const folha = [...document.querySelectorAll(".folha-corpo")].pop();
    const area = folha ?? document.getElementById("principal");
    const raiz = folha ? folha.closest(".folha") : document.querySelector(".mapa-visao");
    const pequenos = [];
    for (const el of raiz.querySelectorAll("button, a[href]")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || el.classList.contains("cartao-link")) continue;
      // O chip comum tem 40 px de altura e uma área de toque 3 px maior para cada lado (componentes.css). O
      // "Tirar o limite" de dentro de um painel tem a altura da linha e 13 px de área a mais para cada lado.
      const noPainel = el.closest(".mapa-painel-limite") ? 26 : 0;
      const altura = r.height + (el.classList.contains("chip") ? 6 : 0) + noPainel;
      if (altura < 43.5 || r.width < 43.5) pequenos.push(`${el.className} ${r.width}x${r.height}`);
    }
    return { sobra: area.scrollWidth - area.clientWidth, pequenos, h1: document.querySelectorAll("h1").length };
  });
  assert.ok(achados.sobra <= 0, `${onde}: conteúdo ${achados.sobra}px mais largo que a tela`);
  assert.deepEqual(achados.pequenos, [], `${onde}: alvos de toque pequenos`);
  assert.equal(achados.h1, 1, `${onde}: títulos de nível 1`);
}

/** Soma das bolhas, mais os sem município, igual à contagem escrita na tela. */
async function conferirSoma(pagina, onde) {
  const escrito = await total(pagina);
  const nasBolhas = (await pagina.locator(".mapa-bolha-disco").allInnerTexts()).reduce((s, n) => s + Number(n), 0);
  const fora = pagina.locator(t("mapa-sem-municipio"));
  const sem = (await fora.count()) ? numero(await fora.innerText()) : 0;
  assert.equal(nasBolhas + sem, escrito, `${onde}: ${nasBolhas} nas bolhas, ${sem} fora do mapa, ${escrito} no total`);
  return { escrito, sem };
}

async function abrirMapa(pagina) {
  await pagina.waitForSelector(t("cartao"));
  await pagina.locator(`${t("visao")} [data-valor="mapa"]`).click();
  await pagina.waitForSelector(t("mapa-bolha"));
  await pagina.waitForSelector(`${t("mapa-quadro")}[data-escala]`);
  await parado(pagina);
}

/** Rola a página até o quadro ficar inteiro abaixo do topo fixo. */
async function mostrarQuadro(pagina) {
  await pagina.evaluate(() => {
    const area = document.getElementById("principal");
    const topo = document.querySelector(".explorar-topo").getBoundingClientRect().height;
    const quadro = document.querySelector(".mapa-quadro").getBoundingClientRect();
    area.scrollTop += quadro.top - area.getBoundingClientRect().top - topo - 12;
  });
  await pagina.waitForTimeout(120);
}

/** Onde um ponto da malha está na tela agora. */
async function vistaDoMapa(pagina) {
  const texto = await pagina.locator(".mapa-desenho > g").getAttribute("transform");
  const [s, , , , x, y] = texto.match(/-?\d+(?:\.\d+)?(?:e-?\d+)?/g).map(Number);
  const caixa = await pagina.locator(t("mapa-quadro")).boundingBox();
  return { s, caixa, naTela: (mx, my) => ({ x: caixa.x + s * mx + x, y: caixa.y + s * my + y }) };
}

/** Sede de um dos municípios, visível e longe de rótulos, bolhas e botões: um toque ali é um toque na terra. */
async function pontoLivre(pagina, ibges) {
  const v = await vistaDoMapa(pagina);
  const ocupadas = await pagina
    .locator(`${t("mapa-rotulo-regiao")}, ${t("mapa-bolha")}, .mapa-controles, ${t("mapa-nota")}, ${t("mapa-rotulo-km")}, .mapa-capital`)
    .evaluateAll((lista) =>
      lista.map((el) => {
        const r = el.getBoundingClientRect();
        return [r.left - 8, r.top - 8, r.right + 8, r.bottom + 8];
      }),
    );
  const { caixa } = v;
  for (const ibge of ibges) {
    const forma = mapa.porIbge.get(ibge);
    if (!forma || municipioEm(mapa, forma.x, forma.y)?.i !== ibge) continue;
    const p = v.naTela(forma.x, forma.y);
    const dentro = p.x > caixa.x + 10 && p.x < caixa.x + caixa.width - 10 && p.y > caixa.y + 10 && p.y < caixa.y + caixa.height - 10;
    if (dentro && !ocupadas.some(([x0, y0, x1, y1]) => p.x > x0 && p.x < x1 && p.y > y0 && p.y < y1)) return { ...p, ibge };
  }
  throw new Error("nenhuma sede livre para tocar");
}

/**
 * Rótulos das regiões no mapa: sem sobreposição, dentro do quadro, fora dos botões e do tamanho estimado.
 * Toda região com imóveis tem o número dela no mapa, igual ao do trilho, e toda região marcada tem o nome.
 */
async function conferirRotulos(pagina, onde) {
  const medida = await pagina.evaluate(() => {
    const caixa = (el) => {
      const r = el.getBoundingClientRect();
      return { x0: r.left, y0: r.top, x1: r.right, y1: r.bottom };
    };
    return {
      quadro: caixa(document.querySelector(".mapa-quadro")),
      controles: caixa(document.querySelector(".mapa-controles")),
      trilho: [...document.querySelectorAll('[data-teste="mapa-regiao"]')].map((el) => ({
        regiao: el.dataset.regiao,
        quantidade: Number(el.querySelector(".mapa-chip-numero").textContent),
        marcada: el.getAttribute("aria-pressed") === "true",
      })),
      rotulos: [...document.querySelectorAll('[data-teste="mapa-rotulo-regiao"]')].map((el) => ({
        ...caixa(el),
        regiao: el.dataset.regiao,
        nome: el.querySelector(".mapa-regiao-nome")?.textContent ?? null,
        quantidade: Number(el.querySelector(".mapa-regiao-numero").textContent),
        ativa: el.classList.contains("mapa-regiao-ativa"),
        dica: el.getAttribute("title"),
      })),
    };
  });
  const { quadro, controles, rotulos, trilho } = medida;
  const cruzam = (a, b) => a.x0 < b.x1 - 0.5 && b.x0 < a.x1 - 0.5 && a.y0 < b.y1 - 0.5 && b.y0 < a.y1 - 0.5;
  assert.ok(rotulos.length >= 13, `${onde}: só ${rotulos.length} regiões com rótulo no mapa`);
  assert.equal(new Set(rotulos.map((r) => r.regiao)).size, rotulos.length, `${onde}: região com dois rótulos`);
  for (const chip of trilho) {
    const rotulo = rotulos.find((r) => r.regiao === chip.regiao);
    if (chip.quantidade > 0 || chip.marcada) assert.ok(rotulo, `${onde}: ${chip.regiao} (${chip.quantidade}) sem rótulo no mapa`);
    if (!rotulo) continue;
    assert.equal(rotulo.quantidade, chip.quantidade, `${onde}: ${chip.regiao} com um número no mapa e outro no trilho`);
    assert.equal(rotulo.ativa, chip.marcada, `${onde}: ${chip.regiao} marcada no trilho e não no mapa, ou o contrário`);
  }
  for (const [i, a] of rotulos.entries()) {
    assert.ok(a.x0 >= quadro.x0 - 0.5 && a.x1 <= quadro.x1 + 0.5 && a.y0 >= quadro.y0 - 0.5 && a.y1 <= quadro.y1 + 0.5, `${onde}: ${a.regiao} fora do quadro`);
    assert.ok(!cruzam(a, controles), `${onde}: ${a.regiao} debaixo dos botões de zoom`);
    for (const b of rotulos.slice(i + 1)) assert.ok(!cruzam(a, b), `${onde}: ${a.regiao} em cima de ${b.regiao}`);
    // A conta que evita as sobreposições usa tamanhos estimados: o desenho não pode ser maior que eles.
    const estimada = a.nome === null ? larguraDoNumero(a.quantidade) : larguraDoRotulo(a.nome, a.quantidade);
    assert.ok(a.x1 - a.x0 <= estimada + 1, `${onde}: ${a.regiao} desenhado com ${(a.x1 - a.x0).toFixed(1)} px, estimado ${estimada}`);
    assert.ok(a.y1 - a.y0 <= ALTURA_DO_ROTULO + 1, `${onde}: ${a.regiao} com ${(a.y1 - a.y0).toFixed(1)} px de altura`);
    if (a.ativa) assert.equal(a.nome, nomeCurtoDaRegiao(a.regiao), `${onde}: região escolhida sem o nome no mapa`);
    // Com o mouse parado no rótulo, o nome aparece mesmo quando só o número coube.
    const quantos = a.quantidade === 0 ? "nenhum imóvel" : a.quantidade === 1 ? "1 imóvel" : `${a.quantidade} imóveis`;
    assert.equal(a.dica, `${nomeCurtoDaRegiao(a.regiao)}: ${quantos}`, `${onde}: dica do rótulo de ${a.regiao}`);
  }
  return rotulos;
}

async function percorrer({ abrir }, modo, tema, tela) {
  const nome = `busca-mapa-${modo}-${tema === "dark" ? "escuro" : "claro"}-${tela.width}`;
  const celular = tela.width < 700;
  const { pagina, problemas, foto, fechar } = await abrir({ modo, tema, tela });
  await abrirMapa(pagina);
  const inicio = await conferirSoma(pagina, nome);
  assert.equal(inicio.sem, 1, "a demonstração tem um imóvel sem município");
  await conferirTela(pagina, nome);
  assert.equal(await pagina.locator(t("mapa-limpar-local")).count(), 0, "sem local na busca, não há o que limpar");
  assert.equal(await pagina.locator(t("mapa-enquadrar")).getAttribute("aria-label"), "Enquadrar os resultados");
  const escalaInicial = await escala(pagina);

  /* ---------------------------------------------------------------- regiões */
  await pagina.locator(t("mapa-botao-regioes")).click();
  await pagina.waitForSelector(t("mapa-painel-regioes"));
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-botao-regioes")).getAttribute("aria-expanded"), "true");
  assert.equal(await pagina.locator(t("mapa-quadro")).getAttribute("data-modo"), "regioes");
  assert.equal(await pagina.locator(t("mapa-bolha")).count(), 0, "no modo de regiões as bolhas saem do mapa");
  assert.equal(await pagina.locator(".mapa-circulo").count(), 0, "no modo de regiões os círculos de distância saem do mapa");
  assert.equal(await pagina.locator(t("mapa-regiao")).count(), 15);
  assert.equal(await pagina.locator(t("mapa-enquadrar")).getAttribute("aria-label"), "Enquadrar o estado");
  // O campo de cidade sobe para trás do topo fixo: os botões, o painel e o mapa ficam com a tela.
  const posicoes = await pagina.evaluate(() => {
    const topo = document.querySelector(".explorar-topo").getBoundingClientRect().bottom;
    const de = (seletor) => document.querySelector(seletor).getBoundingClientRect();
    return { topo, campo: de(".mapa-cidade-campo").bottom, botao: de('[data-teste="mapa-botao-regioes"]').top, quadro: de(".mapa-quadro").bottom, janela: innerHeight };
  });
  assert.ok(posicoes.campo <= posicoes.topo + 0.5, `${nome}: o campo de cidade ficou cortado pelo topo fixo`);
  assert.ok(posicoes.botao >= posicoes.topo && posicoes.botao <= posicoes.topo + 12, `${nome}: os botões não ficaram rentes ao topo`);
  if (celular) assert.ok(posicoes.quadro <= posicoes.janela - 56, `${nome}: o mapa não coube na tela com o painel aberto`);
  // Os números do trilho somam os imóveis com município (o sem município não tem região).
  const somaDoTrilho = (await pagina.locator(`${t("mapa-regiao")} .mapa-chip-numero`).allInnerTexts()).reduce((s, n) => s + Number(n), 0);
  assert.equal(somaDoTrilho, inicio.escrito - inicio.sem, `${nome}: soma das regiões`);
  await conferirTela(pagina, `${nome}, regiões`);
  assert.equal((await conferirRotulos(pagina, `${nome}, regiões`)).length, 15, `${nome}: sem nada marcado, toda região tem rótulo`);
  await foto(`${nome}-1-regioes`);
  if (!celular) await mostrarQuadro(pagina);

  // Toque no rótulo de uma região, no mapa.
  const emCampinas = await noTrilho(pagina, CAMPINAS);
  let topo = await topoDoQuadro(pagina);
  await pagina.locator(`${t("mapa-rotulo-regiao")}[data-regiao="${CAMPINAS}"]`).click();
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [CAMPINAS]);
  assert.equal(await total(pagina), emCampinas);
  assert.ok(Math.abs((await topoDoQuadro(pagina)) - topo) <= 1.5, `${nome}: o mapa mudou de lugar com o toque na região`);
  // Em tela estreita cabem duas cidades e a contagem fica para o leitor de tela; com espaço, a contagem e as três.
  // (o trecho só para o leitor de tela fica fora do fluxo: o innerText põe um espaço antes dele)
  const emLinha = (x) => x.replace(/\s+/g, " ").replace(/ \./g, ".").trim();
  const linhas = (await pagina.locator(`${t("mapa-regiao-info")} p`).allInnerTexts()).map(emLinha);
  const quantosEmCampinas = emCampinas === 1 ? "1 imóvel" : `${emCampinas} imóveis`;
  assert.deepEqual(
    linhas,
    tela.width < 520
      ? [`Campinas na busca. ${quantosEmCampinas}.`, `${cidadesDaRegiao(CAMPINAS, 2)}.`]
      : ["Campinas na busca", `${quantosEmCampinas}. ${cidadesDaRegiao(CAMPINAS)}.`],
  );
  const cortadas = await pagina.locator(`${t("mapa-regiao-info")} p`).evaluateAll((ps) => ps.filter((p) => p.scrollWidth > p.clientWidth + 1).length);
  assert.equal(cortadas, 0, `${nome}: linha de informação da região cortada`);
  assert.equal(await pagina.locator(t("mapa-nota")).innerText(), `Campinas na busca: ${emCampinas === 1 ? "1 imóvel" : `${emCampinas} imóveis`}`);
  // No resumo da busca a região vem escrita como região: não se confunde com a cidade de Campinas.
  assert.match(await pagina.locator(t("pilula-busca")).innerText(), /Região Campinas/);
  assert.equal(await pagina.locator(`${t("mapa-botao-regioes")} .mapa-chip-numero`).innerText(), "1");
  assert.ok(await pagina.locator(".mapa-area").count(), "a área da busca é contornada");
  assert.ok(await pagina.locator(".mapa-fora").count(), "o resto do estado fica esmaecido");
  await conferirRotulos(pagina, `${nome}, Campinas`);

  // Toque na terra de outra região, fora dos rótulos.
  const emBauru = await noTrilho(pagina, BAURU);
  topo = await topoDoQuadro(pagina);
  const terra = await pontoLivre(pagina, regiaoDe(BAURU).ibges);
  await pagina.mouse.click(terra.x, terra.y);
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [BAURU, CAMPINAS]);
  assert.equal(await total(pagina), emCampinas + emBauru, "com duas regiões vale qualquer uma delas");
  // Com o painel aberto a barra de resultados está atrás do topo fixo: a nota do mapa diz também o total.
  assert.equal(await pagina.locator(t("mapa-nota")).innerText(), `Bauru na busca: ${quantos(emBauru)}, ${emCampinas + emBauru} no total`);
  assert.match(await pagina.locator(t("pilula-busca")).innerText(), /Regiões Campinas e Bauru/);
  assert.ok(Math.abs((await topoDoQuadro(pagina)) - topo) <= 1.5, `${nome}: o mapa mudou de lugar com o toque na terra`);
  assert.equal(await chip(pagina, BAURU).evaluate((el) => {
    const trilho = el.parentElement.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    return r.left >= trilho.left - 1 && r.right <= trilho.right + 1;
  }), true, `${nome}: a região marcada pelo mapa não apareceu no trilho`);
  await conferirTela(pagina, `${nome}, duas regiões`);
  await conferirRotulos(pagina, `${nome}, duas regiões`);
  await foto(`${nome}-2-duas-regioes`);

  // Pelo trilho, com o mouse e com o teclado.
  await chip(pagina, BAURU).click();
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [CAMPINAS]);
  assert.equal(await pagina.locator(t("mapa-nota")).innerText(), `Bauru saiu da busca: ${quantos(emCampinas)} no total`);
  assert.match(emLinha((await pagina.locator(`${t("mapa-regiao-info")} p`).allInnerTexts())[0]), /^Bauru fora da busca(\. 2 imóveis\.)?$/);
  await chip(pagina, VALE).focus();
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [CAMPINAS, VALE]);
  await pagina.keyboard.press("Space");
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [CAMPINAS]);

  // Painel fechado: as bolhas voltam e o mapa enquadra a área da busca.
  await pagina.locator(t("mapa-botao-regioes")).click();
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-painel-regioes")).count(), 0);
  assert.equal(await pagina.locator(t("mapa-quadro")).getAttribute("data-modo"), "bolhas");
  assert.equal(await pagina.locator(t("mapa-rotulo-regiao")).count(), 0);
  assert.equal(await pagina.locator(t("mapa-enquadrar")).getAttribute("aria-label"), "Enquadrar a área da busca");
  assert.ok((await escala(pagina)) > escalaInicial, `${nome}: o mapa não aproximou da região escolhida`);
  assert.equal((await conferirSoma(pagina, `${nome}, Campinas`)).sem, 0);
  await conferirTela(pagina, `${nome}, região escolhida`);
  await foto(`${nome}-3-regiao-escolhida`);

  /* ---------------------------------------------------------------- distância */
  await pagina.locator(t("mapa-botao-distancia")).click();
  await pagina.waitForSelector(t("mapa-painel-distancia"));
  const regua = pagina.locator(t("mapa-distancia"));
  assert.equal(await regua.getAttribute("aria-valuetext"), "Qualquer distância");
  // Prévia: arrastar a régua desenha o raio e conta os imóveis sem mudar a busca.
  await regua.evaluate((el) => {
    el.value = "1";
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await pagina.waitForSelector('.mapa-raio[data-km="50"]');
  assert.match(await pagina.locator(t("mapa-distancia-valor")).innerText(), /^Até 50 km da capital · /);
  assert.equal(await total(pagina), emCampinas, "a prévia não muda a busca");
  // Soltar grava. Pelo teclado, cada seta grava.
  await regua.evaluate((el) => el.dispatchEvent(new Event("change", { bubbles: true })));
  await parado(pagina);
  assert.equal(numero((await pagina.locator(t("mapa-distancia-valor")).innerText()).split("·")[1]), await total(pagina));
  await regua.focus();
  await pagina.keyboard.press("ArrowRight");
  await pagina.keyboard.press("ArrowRight");
  await parado(pagina);
  assert.equal(await regua.getAttribute("aria-valuetext"), "Até 100 km da capital");
  assert.equal(await pagina.locator(".mapa-raio").getAttribute("data-km"), "100");
  assert.match(await pagina.locator(t("mapa-botao-distancia")).innerText(), /Até 100 km/);
  assert.equal(numero((await pagina.locator(t("mapa-distancia-valor")).innerText()).split("·")[1]), await total(pagina));
  await conferirSoma(pagina, `${nome}, Campinas até 100 km`);
  await conferirTela(pagina, `${nome}, distância`);
  await foto(`${nome}-4-distancia`);

  // Região inteira além do limite: aviso com a saída. Com o painel aberto, o aviso fica dentro dele, em uma
  // linha que já existia: os botões não fogem para trás do topo fixo.
  await pagina.locator(t("mapa-botao-regioes")).click();
  await pagina.waitForSelector(t("mapa-painel-regioes"));
  await parado(pagina);
  const alturaDoPainel = () => pagina.locator(t("mapa-painel-regioes")).evaluate((el) => el.getBoundingClientRect().height);
  const botaoSobOTopo = () =>
    pagina.evaluate(() => document.querySelector('[data-teste="mapa-botao-regioes"]').getBoundingClientRect().top - document.querySelector(".explorar-topo").getBoundingClientRect().bottom);
  await chip(pagina, CAMPINAS).click();
  await parado(pagina);
  const painelSemAviso = await alturaDoPainel();
  const botaoAntes = await botaoSobOTopo();
  await chip(pagina, PRUDENTE).click();
  await parado(pagina);
  const filtroEmUso = { municipios: [], mesorregioes: [PRUDENTE], dist_max_km: 100 };
  assert.deepEqual(foraDoLimite(filtroEmUso, municipios, regioes)?.nomes, ["a região Presidente Prudente"]);
  assert.equal(await pagina.locator(`${t("mapa-painel-regioes")} ${t("mapa-fora-do-limite")}`).count(), 1, `${nome}: o aviso de limite não está no painel`);
  assert.equal(await pagina.locator(".mapa-aviso").count(), 0, `${nome}: com o painel aberto, o aviso de fora empurraria os botões`);
  assert.equal(await limiteNoPainel(pagina, `${nome}, regiões`), "Além do limite de 100 km: a região Presidente Prudente. Tirar o limite");
  assert.ok(Math.abs((await alturaDoPainel()) - painelSemAviso) <= 1, `${nome}: o painel mudou de altura com o aviso de limite`);
  assert.ok(Math.abs((await botaoSobOTopo()) - botaoAntes) <= 1.5, `${nome}: os botões saíram do lugar com o aviso de limite`);
  assert.equal(await total(pagina), 0);
  await conferirTela(pagina, `${nome}, aviso de limite`);
  await foto(`${nome}-5-fora-do-limite`);
  // Painel fechado: o aviso inteiro, com a região escrita como região.
  await pagina.locator(t("mapa-botao-regioes")).click();
  await parado(pagina);
  assert.match(await pagina.locator(".mapa-aviso").innerText(), /^A região Presidente Prudente fica além de 100 km da capital: com o limite de distância, nada dali aparece\./);
  await conferirTela(pagina, `${nome}, aviso de limite com o painel fechado`);
  await pagina.locator(t("mapa-tirar-limite")).click();
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-fora-do-limite")).count(), 0);
  assert.equal(await pagina.locator(".mapa-raio").count(), 0);
  assert.match(await pagina.locator(t("mapa-botao-distancia")).innerText(), /^\s*Distância\s*$/);

  // Limpar o local, com o desfazer.
  await pagina.locator(t("mapa-limpar-local")).click();
  await parado(pagina);
  assert.equal(await total(pagina), inicio.escrito);
  assert.equal(await pagina.locator(t("mapa-limpar-local")).count(), 0);
  await pagina.locator(t("aviso-acao")).click();
  await parado(pagina);
  assert.equal(await pagina.locator(`${t("mapa-botao-regioes")} .mapa-chip-numero`).innerText(), "1");
  await pagina.locator(t("mapa-limpar-local")).click();
  await parado(pagina);

  /* ---------------------------------------------------------------- cidade */
  const campo = pagina.locator(t("mapa-campo-cidade"));
  await campo.fill("zzzz");
  assert.equal(await pagina.locator(t("mapa-cidade-aviso")).innerText(), "Nenhum município paulista com esse nome.");
  await pagina.locator(t("mapa-cidade-apagar")).click();
  assert.equal(await campo.inputValue(), "");
  await campo.fill("ati");
  await pagina.waitForSelector(t("mapa-opcao-cidade"));
  const opcoes = await pagina.locator(t("mapa-opcao-cidade")).allInnerTexts();
  assert.ok(opcoes.length >= 2 && opcoes.length <= 5, `${nome}: ${opcoes.length} sugestões`);
  assert.match(opcoes[0].replace(/\s+/g, " "), /^Atibaia 49 km · 1 imóvel$/);
  // As sugestões cabem na tela, por cima dos botões e do mapa, sem empurrar nada.
  const lista = await pagina.locator(".mapa-cidade-sugestoes").boundingBox();
  assert.ok(lista.y + lista.height <= tela.height - (celular ? 56 : 0), `${nome}: sugestões cortadas embaixo`);
  await conferirTela(pagina, `${nome}, sugestões`);
  await foto(`${nome}-6-sugestoes`);
  await pagina.keyboard.press("ArrowDown");
  assert.equal(await pagina.locator(`${t("mapa-opcao-cidade")}[aria-selected="true"]`).innerText().then((x) => x.split("\n")[0].trim()), opcoes[1].split("\n")[0].trim());
  await pagina.keyboard.press("ArrowUp");
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.equal(await campo.inputValue(), "");
  assert.deepEqual((await pagina.locator(t("mapa-cidade-escolhida")).allInnerTexts()).map((x) => x.replace(/\s+/g, " ").trim()), ["Tirar da busca: Atibaia"]);
  assert.equal(await total(pagina), 1);
  assert.equal((await conferirSoma(pagina, `${nome}, Atibaia`)).sem, 0);
  assert.ok(Math.abs((await escala(pagina)) - ESCALA_DE_ENQUADRE) < 0.01, `${nome}: uma cidade só é enquadrada de perto`);
  assert.ok(await pagina.locator(".mapa-area").count());
  await conferirTela(pagina, `${nome}, cidade`);
  await foto(`${nome}-7-cidade`);

  // Segunda cidade, sem imóveis: a busca continua com os da primeira. Sem a primeira, nada: o mapa fica.
  await campo.fill("presidente pru");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-cidade-escolhida")).count(), 2);
  assert.equal(await total(pagina), 1);
  // A cidade que acabou de entrar aparece na faixa de botões (no celular a faixa corre de lado até ela).
  assert.equal(await pagina.locator(t("mapa-cidade-escolhida")).last().evaluate((el) => {
    const faixa = el.parentElement.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    return r.left >= faixa.left - 1 && r.right <= faixa.right + 1;
  }), true, `${nome}: a cidade escolhida ficou fora da vista na faixa de botões`);
  // E tem nome no mapa mesmo sem imóveis: uma bolha com zero, de outra cor.
  const semImoveis = pagina.locator(`${t("mapa-bolha")}.mapa-bolha-vazia`);
  assert.equal(await semImoveis.count(), 1, `${nome}: a cidade escolhida sem imóveis não está no mapa`);
  assert.equal(await semImoveis.getAttribute("aria-label"), "Presidente Prudente: nenhum imóvel nesta busca");
  assert.equal((await conferirSoma(pagina, `${nome}, duas cidades`)).sem, 0);
  await pagina.locator(t("mapa-cidade-escolhida")).first().click();
  await parado(pagina);
  assert.equal(await total(pagina), 0);
  assert.equal(await pagina.locator(t("mapa")).count(), 1, "sem resultado, o mapa continua na tela");
  assert.equal(await pagina.locator(t("mapa-nota")).innerText(), "Nenhum imóvel nesta busca");
  assert.match(await pagina.locator(t("mapa-vazio")).innerText(), /Nenhum imóvel com esses critérios/);
  assert.equal(await pagina.locator(t("mapa-bolha")).count(), 1, "só a bolha vazia da cidade escolhida");
  assert.match((await semImoveis.innerText()).replace(/\s+/g, " "), /^0 Presidente Prudente$/, `${nome}: a cidade sem imóveis não mostra o nome no mapa`);
  assert.equal(await pagina.locator(".mapa-com-imoveis").getAttribute("d"), "", `${nome}: cidade sem imóveis destacada como se tivesse`);
  await conferirTela(pagina, `${nome}, sem resultado`);
  await foto(`${nome}-8-sem-resultado`);
  // Na lista, a mesma busca vazia não oferece o botão do mapa por cima do aviso.
  await pagina.locator(`${t("visao")} [data-valor="lista"]`).click();
  await pagina.waitForSelector(".tela-explorar .estado-vazio");
  assert.equal(await pagina.locator(t("buscar-no-mapa")).count(), 0);
  await pagina.locator(`${t("visao")} [data-valor="mapa"]`).click();
  await pagina.waitForSelector(`${t("mapa-quadro")}[data-escala]`);
  await pagina.locator(t("mapa-limpar-local")).click();
  await parado(pagina);
  assert.equal(await total(pagina), inicio.escrito);

  /* ---------------------------------------------------------------- toque em qualquer cidade */
  await mostrarQuadro(pagina);
  await parado(pagina);
  const comBolha = new Set(await pagina.locator(t("mapa-bolha")).evaluateAll((l) => l.map((el) => Number(el.dataset.ibge))));
  const vazios = municipios.lista.filter((m) => !comBolha.has(m.ibge) && m.mesorregiao === "Ribeirão Preto").map((m) => m.ibge);
  const ponto = await pontoLivre(pagina, vazios);
  const tocado = municipios.porIbge.get(ponto.ibge);
  // Com o quadro no alto da tela, a página está rolada até perto do fim: o que há abaixo do mapa vai encolher.
  const linhasAntes = await pagina.locator(t("mapa-municipio-linha")).count();
  const topoAntes = await topoDoQuadro(pagina);
  await pagina.mouse.click(ponto.x, ponto.y);
  await pagina.waitForSelector(t("folha-mapa-municipio"));
  await pagina.waitForFunction(() => document.querySelector(".folha")?.contains(document.activeElement));
  assert.equal(await pagina.locator(".folha-titulo").innerText(), tocado.nome);
  assert.match(await pagina.locator(t("mapa-municipio-vazio")).innerText(), /Nenhum imóvel aqui com os filtros em uso\./);
  assert.equal(await pagina.locator(t("mapa-so-cidade")).innerText(), `Buscar só em ${tocado.nome}`);
  assert.equal(await pagina.locator(t("mapa-so-regiao")).innerText(), "Buscar na região Ribeirão Preto");
  await conferirTela(pagina, `${nome}, folha da cidade`);
  await foto(`${nome}-9-folha-da-cidade`);
  await pagina.locator(t("mapa-so-regiao")).click();
  await pagina.waitForSelector(t("folha-mapa-municipio"), { state: "detached" });
  await parado(pagina);
  assert.equal(await pagina.locator(`${t("mapa-botao-regioes")} .mapa-chip-numero`).innerText(), "1");
  assert.match(await pagina.locator(t("pilula-busca")).innerText(), /Ribeirão Preto/);
  // Só o desfazer da última mudança fica na tela: o do "Limpar" de antes saiu.
  assert.equal(await pagina.locator(t("aviso")).count(), 1, `${nome}: dois avisos com desfazer ao mesmo tempo`);
  assert.match(await pagina.locator(t("aviso")).innerText(), /Busca na região Ribeirão Preto/);
  // A lista de cidades abaixo do mapa sumiu com a busca vazia, e o mapa não saiu do lugar.
  assert.ok(linhasAntes > 0 && (await pagina.locator(t("mapa-municipio-linha")).count()) === 0, `${nome}: a lista abaixo do mapa devia ter sumido`);
  assert.ok(Math.abs((await topoDoQuadro(pagina)) - topoAntes) <= 1.5, `${nome}: o mapa mudou de lugar quando a lista abaixo dele encolheu`);
  await conferirTela(pagina, `${nome}, busca pela folha`);
  await pagina.locator(t("aviso-acao")).click();
  await parado(pagina);
  assert.equal(await total(pagina), inicio.escrito, "o desfazer devolve a busca anterior");
  assert.equal(await pagina.locator(t("mapa-limpar-local")).count(), 0);
  assert.ok(Math.abs((await topoDoQuadro(pagina)) - topoAntes) <= 1.5, `${nome}: o mapa mudou de lugar no desfazer`);
  // O espaço que segurou a página é devolvido quando o conteúdo volta a dar a altura.
  await pagina.locator("#principal").evaluate((el) => (el.scrollTop = 0));
  await pagina.waitForTimeout(150);
  assert.equal(await pagina.locator(".tela-explorar").evaluate((el) => el.style.paddingBottom), "", `${nome}: sobrou espaço no pé da página`);
  await mostrarQuadro(pagina);
  await parado(pagina);


  // Dois toques seguidos aproximam o mapa e não abrem a folha.
  const antes = await escala(pagina);
  const outro = await pontoLivre(pagina, vazios);
  await pagina.mouse.dblclick(outro.x, outro.y);
  await parado(pagina);
  assert.ok((await escala(pagina)) > antes * 1.5, `${nome}: o toque duplo não aproximou`);
  assert.equal(await pagina.locator(t("folha-mapa-municipio")).count(), 0, "toque duplo não abre a folha");

  assert.deepEqual(problemas, []);
  await fechar();
}

/** Da lista rolada para o mapa: o botão flutuante leva ao mapa inteiro na tela, sem a rolagem antiga da lista. */
async function daLista({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: CELULAR });
  await pagina.waitForSelector(t("cartao"));
  const botao = pagina.locator(t("buscar-no-mapa"));
  await pagina.locator("#principal").evaluate((el) => (el.scrollTop = 500));
  const caixa = await botao.boundingBox();
  assert.ok(caixa.y + caixa.height <= CELULAR.height - 56 && caixa.height >= 43.5, "o botão fica acima das abas, com altura de toque");
  assert.ok(Math.abs(caixa.x + caixa.width / 2 - CELULAR.width / 2) <= 2, "o botão fica no meio da tela");
  await foto("busca-mapa-botao-da-lista");
  await botao.click();
  await pagina.waitForSelector(`${t("mapa-quadro")}[data-escala]`);
  const medir = () =>
    pagina.evaluate(() => {
      const topo = document.querySelector(".explorar-topo").getBoundingClientRect().bottom;
      return {
        barra: document.querySelector(".explorar-barra").getBoundingClientRect().top - topo,
        quadro: document.querySelector(".mapa-quadro").getBoundingClientRect().bottom,
        rolagem: document.getElementById("principal").scrollTop,
      };
    });
  const logo = await medir();
  await pagina.waitForTimeout(800);
  const depois = await medir();
  assert.ok(logo.barra >= 0 && logo.barra <= 12, `a barra de resultados ficou a ${logo.barra}px do topo fixo`);
  assert.ok(Math.abs(depois.rolagem - logo.rolagem) <= 1, "a rolagem mudou sozinha depois de o mapa aparecer");
  assert.ok(depois.quadro <= CELULAR.height - 56, "o mapa não coube inteiro na tela");
  assert.equal(await pagina.locator(`${t("visao")} [data-valor="mapa"]`).getAttribute("aria-pressed"), "true");
  assert.equal(await botao.count(), 0, "no mapa não há botão para o mapa");
  await foto("busca-mapa-vindo-da-lista");

  // A busca feita no mapa vale na lista: mesma contagem, mesmos cartões.
  await pagina.locator(t("mapa-campo-cidade")).fill("atibaia");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  await pagina.locator(`${t("visao")} [data-valor="lista"]`).click();
  await pagina.waitForSelector(t("cartao"));
  assert.equal(await pagina.locator(t("cartao")).count(), 1);
  assert.equal(await total(pagina), 1);
  assert.match(await pagina.locator(t("pilula-busca")).innerText(), /Atibaia/);
  assert.deepEqual(problemas, []);
  await fechar();
}

/**
 * O aviso de limite dentro de um painel aberto, como a pessoa o vê: o texto à vista e o botão, inteiros (sem
 * reticências nem corte) e dentro do painel.
 */
async function limiteNoPainel(pagina, onde) {
  const visto = await pagina.locator(t("mapa-fora-do-limite")).evaluate((aviso) => {
    const painel = aviso.closest(".mapa-painel").getBoundingClientRect();
    const partes = [...aviso.querySelectorAll('[data-teste="mapa-limite-texto"], [data-teste="mapa-tirar-limite"]')].filter((el) => el.getClientRects().length > 0);
    const dentro = partes.every((el) => [...el.getClientRects()].every((r) => r.left >= painel.left + 8 && r.right <= painel.right - 8 && r.bottom <= painel.bottom - 4));
    return { texto: partes.map((el) => el.textContent.trim()).join(" "), dentro, cortado: aviso.scrollWidth > aviso.clientWidth + 1, linhas: Math.round(aviso.getBoundingClientRect().height / parseFloat(getComputedStyle(aviso).lineHeight)) };
  });
  assert.ok(visto.dentro && !visto.cortado, `${onde}: aviso de limite cortado ou fora do painel`);
  assert.ok(visto.linhas <= 2, `${onde}: o aviso de limite ocupa ${visto.linhas} linhas`);
  return visto.texto;
}

/** Em que elemento está o foco: o nome de teste dele, a classe, ou "nenhum". */
const foco = (pagina) =>
  pagina.evaluate(() => {
    const el = document.activeElement;
    return !el || el === document.body ? "nenhum" : (el.dataset.teste ?? el.className);
  });

/** Posições que dizem se a tela ficou em branco ou se a barra saiu do lugar. */
const medidas = (pagina) =>
  pagina.evaluate(() => {
    const area = document.getElementById("principal");
    const caixa = (seletor) => document.querySelector(seletor)?.getBoundingClientRect() ?? null;
    const topo = caixa(".explorar-topo").bottom;
    const visao = caixa(".mapa-visao");
    return {
      topo,
      botao: caixa('[data-teste="mapa-botao-regioes"]').top - topo,
      quadroEmCima: caixa(".mapa-quadro").top,
      quadroEmbaixo: caixa(".mapa-quadro").bottom,
      fimDoConteudo: visao.bottom,
      fimDaArea: area.getBoundingClientRect().bottom,
      calco: document.querySelector(".tela-explorar").style.paddingBottom,
      rolagem: area.scrollTop,
      janela: innerHeight,
    };
  });

/**
 * O que os ensaios de uso e a revisão apontaram, em uma página com os temporizadores do navegador: a ordem
 * entre o desenho, o requestAnimationFrame e o ResizeObserver é a de um aparelho de verdade.
 */
async function correcoes({ abrir }, tela) {
  const nome = `busca-mapa-correcoes-${tela.width}`;
  const celular = tela.width < 700;
  const { pagina, problemas, foto, fechar } = await abrir({ tela, relogio: "navegador" });
  await abrirMapa(pagina);
  const inicio = await total(pagina);

  /* ---- o painel abre com os botões rentes ao topo fixo, e a página não volta sozinha ---- */
  await pagina.locator(t("mapa-botao-regioes")).click();
  await pagina.waitForSelector(t("mapa-painel-regioes"));
  await parado(pagina);
  const logo = await medidas(pagina);
  assert.ok(logo.botao >= 0 && logo.botao <= 12, `${nome}: os botões ficaram a ${logo.botao.toFixed(1)} px do topo fixo ao abrir o painel`);
  if (celular) assert.ok(logo.quadroEmbaixo <= logo.janela - 56, `${nome}: o mapa não coube na tela com o painel aberto`);
  await pagina.waitForTimeout(900);
  const assentado = await medidas(pagina);
  assert.ok(Math.abs(assentado.botao - logo.botao) <= 1 && Math.abs(assentado.rolagem - logo.rolagem) <= 1, `${nome}: a página se mexeu sozinha depois de o painel abrir`);
  // Toque em uma região: o mapa fica onde está.
  await pagina.locator(`${t("mapa-rotulo-regiao")}[data-regiao="${CAMPINAS}"]`).click();
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [CAMPINAS]);
  assert.ok(Math.abs((await medidas(pagina)).quadroEmCima - assentado.quadroEmCima) <= 1.5, `${nome}: o mapa mudou de lugar com o toque na região`);

  /* ---- toque duplo no botão do painel: o segundo toque não aciona o que apareceu debaixo do dedo ---- */
  await pagina.locator(t("mapa-botao-regioes")).click();
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-painel-regioes")).count(), 0);
  const engolido = await pagina.evaluate(async (regiao) => {
    const clique = (detalhe) => new MouseEvent("click", { bubbles: true, cancelable: true, detail: detalhe });
    // Um clique sem ponteiro (detalhe 0) é o do teclado: abre o painel.
    document.querySelector('[data-teste="mapa-botao-regioes"]').dispatchEvent(clique(0));
    await new Promise((feito) => requestAnimationFrame(() => requestAnimationFrame(feito)));
    const chip = document.querySelector(`[data-teste="mapa-regiao"][data-regiao="${regiao}"]`);
    const antes = chip.getAttribute("aria-pressed");
    chip.dispatchEvent(clique(1));
    await new Promise((feito) => requestAnimationFrame(() => requestAnimationFrame(feito)));
    return { antes, depois: chip.getAttribute("aria-pressed") };
  }, BAURU);
  assert.deepEqual(engolido, { antes: "false", depois: "false" }, `${nome}: o toque logo depois de o painel abrir acionou uma região`);
  // Pelo teclado não há toque duplo a evitar: Enter logo em seguida vale.
  await chip(pagina, BAURU).focus();
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [BAURU, CAMPINAS]);
  // Passado o instante, o toque vale.
  await chip(pagina, BAURU).click();
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [CAMPINAS]);

  /* ---- pelo teclado, cada região que recebe o foco aparece inteira no trilho ---- */
  await chip(pagina, regioes[0].nome).focus();
  for (let i = 0; i < regioes.length; i += 1) {
    const visto = await pagina.evaluate(() => {
      const el = document.activeElement;
      const trilho = el.parentElement.getBoundingClientRect();
      const r = el.getBoundingClientRect();
      return { regiao: el.dataset.regiao ?? null, dentro: r.left >= trilho.left - 1 && r.right <= trilho.right + 1 };
    });
    assert.ok(visto.regiao, `${nome}: o Tab saiu do trilho antes da hora (parada ${i})`);
    assert.ok(visto.dentro, `${nome}: ${visto.regiao} recebeu o foco cortada no trilho`);
    await pagina.keyboard.press("Tab");
    await pagina.waitForTimeout(60);
  }
  await pagina.locator(t("mapa-botao-regioes")).click();
  await parado(pagina);

  /* ---- "Limpar": pelo teclado o foco vai para o "Desfazer" e volta; com o ponteiro, fica na contagem ---- */
  await pagina.locator(t("mapa-limpar-local")).focus();
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.equal(await total(pagina), inicio);
  assert.equal(await foco(pagina), "aviso-acao", `${nome}: depois do "Limpar" pelo teclado, o foco não foi para o "Desfazer"`);
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.deepEqual(await pagina.locator(`${t("mapa-botao-regioes")} .mapa-chip-numero`).allInnerTexts(), ["1"], `${nome}: o desfazer não devolveu a região`);
  assert.equal(await foco(pagina), "mapa-limpar-local", `${nome}: desfeita a limpeza, o foco não voltou para o "Limpar"`);
  await pagina.locator(t("mapa-limpar-local")).click();
  await parado(pagina);
  assert.equal(await foco(pagina), "contagem-resultados", `${nome}: depois do "Limpar" com o ponteiro, o foco se perdeu`);

  /* ---- distância: a contagem diz quantos não têm distância conhecida ---- */
  await pagina.locator(t("mapa-botao-distancia")).click();
  await pagina.waitForSelector(t("mapa-painel-distancia"));
  await parado(pagina);
  const regua = pagina.locator(t("mapa-distancia"));
  const painelDeDistancia = pagina.locator(t("mapa-painel-distancia"));
  const alturaSemAviso = (await painelDeDistancia.boundingBox()).height;
  // A régua começa em "qualquer distância", a última parada: Home leva a 25 km, e três setas a 100 km.
  await regua.focus();
  await pagina.keyboard.press("Home");
  for (let i = 0; i < 3; i += 1) await pagina.keyboard.press("ArrowRight");
  await parado(pagina);
  assert.equal(await regua.getAttribute("aria-valuetext"), "Até 100 km da capital");
  const naRegua = (await pagina.locator(t("mapa-distancia-valor")).innerText()).replace(/\s+/g, " ");
  assert.match(naRegua, /^Até 100 km da capital · \d+ imóveis, 1 deles sem distância conhecida$/, `${nome}: a contagem da régua não fala do imóvel sem distância`);
  assert.equal(numero(naRegua.split("·")[1]), await total(pagina));
  await conferirSoma(pagina, `${nome}, até 100 km`);
  await foto(`${nome}-1-distancia`);

  /* ---- cidade além do limite: o aviso fica dentro do painel aberto, que não muda de altura ---- */
  const campo = pagina.locator(t("mapa-campo-cidade"));
  await campo.fill("presidente pru");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  assert.equal(await pagina.locator(`${t("mapa-painel-distancia")} ${t("mapa-fora-do-limite")}`).count(), 1, `${nome}: o aviso de limite não está no painel de distância`);
  assert.equal(await pagina.locator(".mapa-aviso").count(), 0);
  assert.equal(await limiteNoPainel(pagina, `${nome}, distância`), "Além do limite de 100 km: Presidente Prudente. Tirar o limite");
  assert.ok(Math.abs((await painelDeDistancia.boundingBox()).height - alturaSemAviso) <= 1, `${nome}: o painel de distância mudou de altura com o aviso`);
  // Com mais de um lugar além do limite, o celular diz quantos são (os nomes não cabem em duas linhas).
  await campo.fill("presidente epi");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  assert.equal(
    await limiteNoPainel(pagina, `${nome}, duas cidades além do limite`),
    celular ? "Além do limite de 100 km: 2 lugares da busca. Tirar o limite" : "Além do limite de 100 km: Presidente Prudente e Presidente Epitácio. Tirar o limite",
  );
  // No celular os nomes seguem para o leitor de tela; na tela larga o texto à vista já os traz, e só ele é lido.
  const paraOLeitor = await pagina.locator(`${t("mapa-fora-do-limite")} .so-leitor`).evaluateAll((l) => l.filter((el) => el.getClientRects().length > 0).map((el) => el.textContent).join(""));
  assert.equal(paraOLeitor, celular ? "Além do limite de 100 km: Presidente Prudente e Presidente Epitácio." : "");
  assert.ok(Math.abs((await painelDeDistancia.boundingBox()).height - alturaSemAviso) <= 1, `${nome}: o painel de distância mudou de altura com o aviso de dois lugares`);
  await pagina.locator(t("mapa-cidade-escolhida")).last().click();
  await parado(pagina);
  await conferirTela(pagina, `${nome}, aviso no painel de distância`);
  await foto(`${nome}-2-limite-no-painel`);
  // "Tirar o limite" pelo teclado: o aviso some e o foco segue no botão de distância.
  await pagina.locator(t("mapa-tirar-limite")).focus();
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-fora-do-limite")).count(), 0);
  assert.equal(await regua.getAttribute("aria-valuetext"), "Qualquer distância");
  assert.equal(await foco(pagina), "mapa-botao-distancia", `${nome}: tirado o limite, o foco se perdeu`);
  await pagina.locator(t("mapa-botao-distancia")).click();
  await parado(pagina);

  /* ---- cidade que já está na busca; tirar cidades pelo teclado ---- */
  await campo.fill("presidente prud");
  assert.equal(await pagina.locator(t("mapa-cidade-aviso")).innerText(), "Presidente Prudente já está na busca.");
  assert.equal(await pagina.locator(t("mapa-opcao-cidade")).count(), 0);
  await campo.fill("atib");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-cidade-escolhida")).count(), 2);
  if (!celular) assert.equal(await foco(pagina), "mapa-campo-cidade", `${nome}: com mouse e teclado, o foco segue no campo para a próxima cidade`);
  await pagina.locator(t("mapa-cidade-escolhida")).first().focus();
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.deepEqual((await pagina.locator(t("mapa-cidade-escolhida")).allInnerTexts()).map((x) => x.replace(/\s+/g, " ").trim()), ["Tirar da busca: Atibaia"]);
  assert.equal(await foco(pagina), "mapa-cidade-escolhida", `${nome}: tirada uma cidade, o foco não foi para a que tomou o lugar`);
  await pagina.keyboard.press("Enter");
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-cidade-escolhida")).count(), 0);
  assert.equal(await foco(pagina), "mapa-botao-distancia", `${nome}: tirada a última cidade, o foco não ficou na faixa de botões`);
  assert.equal(await total(pagina), inicio);

  /* ---- a cidade que estava com zero passa a ter imóveis: a bolha e o destaque acompanham ---- */
  await pagina.locator(t("categoria-haras")).click();
  await parado(pagina);
  await campo.fill("atib");
  await pagina.locator(t("mapa-opcao-cidade")).first().click();
  await parado(pagina);
  assert.equal(await total(pagina), 0, `${nome}: a demonstração não tem haras em Atibaia`);
  assert.equal(await pagina.locator(`${t("mapa-bolha")}.mapa-bolha-vazia`).count(), 1);
  assert.equal(await pagina.locator(".mapa-com-imoveis").getAttribute("d"), "");
  await pagina.locator(t("categoria-todos")).click();
  await parado(pagina);
  assert.equal(await total(pagina), 1);
  assert.equal(await pagina.locator(`${t("mapa-bolha")}.mapa-bolha-vazia`).count(), 0, `${nome}: a bolha continuou como vazia depois de a cidade ganhar imóveis`);
  assert.notEqual(await pagina.locator(".mapa-com-imoveis").getAttribute("d"), "", `${nome}: a cidade ganhou imóveis e não foi destacada no mapa`);
  await pagina.locator(t("mapa-limpar-local")).click();
  await parado(pagina);
  assert.equal(await total(pagina), inicio);

  /* ---- "buscar só aqui" em uma cidade além do limite: o aviso diz que o limite saiu ---- */
  await pagina.locator(t("mapa-botao-distancia")).click();
  await pagina.waitForSelector(t("mapa-painel-distancia"));
  await regua.focus();
  await pagina.keyboard.press("Home");
  for (let i = 0; i < 3; i += 1) await pagina.keyboard.press("ArrowRight");
  await parado(pagina);
  await pagina.locator(t("mapa-botao-distancia")).click();
  await parado(pagina);
  assert.match(await pagina.locator(t("mapa-botao-distancia")).innerText(), /Até 100 km/);
  await mostrarQuadro(pagina);
  for (let i = 0; i < 6; i += 1) {
    if ((await pagina.locator(t("mapa-menos")).getAttribute("aria-disabled")) === "true") break;
    await pagina.locator(t("mapa-menos")).click();
    await parado(pagina);
  }
  const longe = await pontoLivre(pagina, regiaoDe(PRUDENTE).ibges);
  const cidadeLonge = municipios.porIbge.get(longe.ibge);
  await pagina.mouse.click(longe.x, longe.y);
  await pagina.waitForSelector(t("folha-mapa-municipio"));
  assert.equal(await pagina.locator(t("mapa-so-cidade")).innerText(), `Buscar só em ${cidadeLonge.nome}`);
  await pagina.locator(t("mapa-so-cidade")).click();
  await pagina.waitForSelector(t("folha-mapa-municipio"), { state: "detached" });
  await parado(pagina);
  assert.match((await pagina.locator(t("aviso")).innerText()).replace(/\s+/g, " "), new RegExp(`^Busca só em ${cidadeLonge.nome}, sem o limite de 100 km`), `${nome}: o aviso não diz que o limite de distância saiu`);
  assert.match(await pagina.locator(t("mapa-botao-distancia")).innerText(), /^\s*Distância\s*$/);
  await foto(`${nome}-3-limite-retirado`);
  await pagina.locator(t("aviso-acao")).click();
  await parado(pagina);
  assert.match(await pagina.locator(t("mapa-botao-distancia")).innerText(), /Até 100 km/, `${nome}: o desfazer não devolveu o limite`);
  assert.equal(await pagina.locator(t("mapa-cidade-escolhida")).count(), 0);
  await pagina.locator(t("mapa-limpar-local")).click();
  await parado(pagina);
  assert.equal(await total(pagina), inicio);

  /* ---- o foco não fica escondido atrás do topo fixo ---- */
  await pagina.locator("#principal").evaluate((el) => (el.scrollTop = el.scrollHeight));
  await pagina.waitForTimeout(200);
  for (const alvo of ["mapa-campo-cidade", "mapa-botao-regioes", "mapa-botao-distancia"]) {
    await pagina.locator("#principal").evaluate((el) => (el.scrollTop = el.scrollHeight));
    await pagina.locator(t(alvo)).focus();
    await pagina.waitForTimeout(120);
    const lugar = await pagina.evaluate((seletor) => {
      const r = document.querySelector(seletor).getBoundingClientRect();
      return { em: r.top - document.querySelector(".explorar-topo").getBoundingClientRect().bottom, embaixo: innerHeight - r.bottom };
    }, t(alvo));
    assert.ok(lugar.em >= -0.5 && lugar.embaixo >= 0, `${nome}: ${alvo} recebeu o foco a ${lugar.em.toFixed(1)} px do topo fixo (escondido atrás dele)`);
  }

  /* ---- o filtro muda com o mapa fora da vista: a tela não fica em branco ---- */
  // (Na tela larga a lista fica ao lado do mapa, que não sai da vista: lá vale o mapa parado, já conferido.)
  const verTodos = pagina.locator(t("mapa-ver-todos"));
  assert.equal(await verTodos.count(), 1, `${nome}: a demonstração tem mais municípios do que a lista mostra de início`);
  await verTodos.click();
  await pagina.waitForTimeout(200);
  assert.equal(await verTodos.getAttribute("aria-expanded"), "true");
  await pagina.locator("#principal").evaluate((el) => (el.scrollTop = el.scrollHeight));
  await pagina.waitForTimeout(250);
  const noFim = await medidas(pagina);
  if (celular) assert.ok(noFim.quadroEmbaixo < noFim.topo + 40, `${nome}: para este ensaio o mapa precisa estar fora da vista (está a ${noFim.quadroEmbaixo.toFixed(0)} px)`);
  if (noFim.quadroEmbaixo < noFim.topo + 40) {
    // Um tipo de imóvel no topo fixo: a busca encolhe muito e a lista abaixo do mapa também.
    await pagina.locator(t("categoria-haras")).click();
    await parado(pagina);
    await pagina.waitForTimeout(400);
    const depois = await medidas(pagina);
    assert.ok(await total(pagina) < inicio, `${nome}: o tipo não reduziu a busca`);
    assert.equal(depois.calco, "", `${nome}: sobrou espaço em branco no pé da página (${depois.calco})`);
    assert.ok(depois.fimDoConteudo >= depois.fimDaArea - 200, `${nome}: a tela ficou em branco: o conteúdo acaba ${(depois.fimDaArea - depois.fimDoConteudo).toFixed(0)} px acima do pé`);
    await foto(`${nome}-4-filtro-com-o-mapa-fora-da-vista`);
    await pagina.locator(t("categoria-todos")).click();
    await parado(pagina);
    // "Mostrar menos", que fica no fim da lista, também encolhe a página com o mapa fora da vista.
    await pagina.locator("#principal").evaluate((el) => (el.scrollTop = 0));
    await pagina.waitForTimeout(150);
    if ((await verTodos.getAttribute("aria-expanded")) !== "true") await verTodos.click();
    await pagina.waitForTimeout(200);
    await pagina.locator("#principal").evaluate((el) => (el.scrollTop = el.scrollHeight));
    await pagina.waitForTimeout(250);
    await verTodos.click();
    await parado(pagina);
    await pagina.waitForTimeout(400);
    const recolhido = await medidas(pagina);
    assert.equal(recolhido.calco, "", `${nome}: "Mostrar menos" deixou espaço em branco no pé da página (${recolhido.calco})`);
    assert.ok(recolhido.fimDoConteudo >= recolhido.fimDaArea - 200, `${nome}: "Mostrar menos" deixou a tela em branco`);
  }

  assert.deepEqual(problemas, []);
  await fechar();
}

/** Toques que não são um pedido: nenhum deles abre a folha da cidade nem muda a busca. */
async function enganos({ abrir }) {
  const semFolha = async (pagina, quando) => assert.equal(await pagina.locator(t("folha-mapa-municipio")).count(), 0, `${quando}: abriu a folha de uma cidade`);

  /* ---- celular: dois toques seguidos em uma bolha de vários municípios só aproximam ---- */
  {
    const { pagina, problemas, fechar } = await abrir({ tela: CELULAR, relogio: "navegador" });
    await abrirMapa(pagina);
    await mostrarQuadro(pagina);
    await parado(pagina);
    for (const intervalo of [130, 250]) {
      const varios = pagina.locator(`${t("mapa-bolha")}.mapa-bolha-varios`).first();
      assert.equal(await varios.count(), 1, "a demonstração tem bolha de vários municípios no celular");
      const caixa = await varios.locator(".mapa-bolha-disco").boundingBox();
      const [x, y] = [caixa.x + caixa.width / 2, caixa.y + caixa.height / 2];
      const antes = await escala(pagina);
      await pagina.touchscreen.tap(x, y);
      await pagina.waitForTimeout(intervalo);
      await pagina.touchscreen.tap(x, y);
      await pagina.waitForTimeout(900);
      await semFolha(pagina, `dois toques em uma bolha, com ${intervalo} ms entre eles`);
      assert.ok((await escala(pagina)) > antes, `dois toques em uma bolha (${intervalo} ms) não aproximaram o mapa`);
      await pagina.locator(t("mapa-enquadrar")).click();
      await parado(pagina);
    }
    assert.deepEqual(problemas, []);
    await fechar();
  }

  /* ---- mouse: tocar e logo arrastar; desistir de um botão de zoom soltando sobre o estado ---- */
  const { pagina, problemas, fechar } = await abrir({ tela: GRANDE, relogio: "navegador" });
  await abrirMapa(pagina);
  await mostrarQuadro(pagina);
  await parado(pagina);
  const comBolha = new Set(await pagina.locator(t("mapa-bolha")).evaluateAll((l) => l.map((el) => Number(el.dataset.ibge))));
  const livres = municipios.lista.filter((m) => !comBolha.has(m.ibge) && ["Araçatuba", "Bauru", "Marília"].includes(m.mesorregiao)).map((m) => m.ibge);
  const terra = await pontoLivre(pagina, livres);
  await pagina.mouse.click(terra.x, terra.y);
  await pagina.waitForTimeout(80);
  await pagina.mouse.move(terra.x, terra.y);
  await pagina.mouse.down();
  await pagina.mouse.move(terra.x + 70, terra.y + 30, { steps: 8 });
  await pagina.waitForTimeout(600);
  await semFolha(pagina, "tocar e logo arrastar, com o botão ainda apertado");
  await pagina.mouse.up();
  await pagina.waitForTimeout(500);
  await semFolha(pagina, "tocar e logo arrastar, depois de soltar");
  // Um toque só, sem arrasto, continua abrindo a folha.
  await pagina.locator(t("mapa-enquadrar")).click();
  await parado(pagina);
  const outra = await pontoLivre(pagina, livres);
  await pagina.mouse.click(outra.x, outra.y);
  await pagina.waitForSelector(t("folha-mapa-municipio"));
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-mapa-municipio"), { state: "detached" });
  await parado(pagina);

  const desistir = async () => {
    const botao = await pagina.locator(t("mapa-mais")).boundingBox();
    const alvo = await pontoLivre(pagina, livres);
    await pagina.mouse.move(botao.x + botao.width / 2, botao.y + botao.height / 2);
    await pagina.mouse.down();
    await pagina.mouse.move(alvo.x, alvo.y, { steps: 8 });
    await pagina.mouse.up();
    await pagina.waitForTimeout(700);
  };
  const escalaAntes = await escala(pagina);
  await desistir();
  await semFolha(pagina, "apertar o botão de aproximar e soltar sobre o estado");
  assert.equal(await escala(pagina), escalaAntes, "desistir do botão de aproximar mudou o zoom");
  // No modo de regiões o mesmo gesto marcaria uma região na busca.
  await pagina.locator(t("mapa-botao-regioes")).click();
  await pagina.waitForSelector(t("mapa-painel-regioes"));
  await parado(pagina);
  await mostrarQuadro(pagina);
  await desistir();
  assert.deepEqual(await marcadas(pagina), [], "desistir de um botão de zoom marcou uma região na busca");
  // E o toque de verdade na terra continua marcando.
  const naTerra = await pontoLivre(pagina, regiaoDe(BAURU).ibges);
  await pagina.mouse.click(naTerra.x, naTerra.y);
  await parado(pagina);
  assert.deepEqual(await marcadas(pagina), [BAURU]);
  assert.deepEqual(problemas, []);
  await fechar();
}

const so = process.argv[2];
await comNavegador(async (ferramentas) => {
  const etapas = {
    web360: () => percorrer(ferramentas, "web", "light", PEQUENA),
    artefato390: () => percorrer(ferramentas, "artefato", "dark", CELULAR),
    web1280: () => percorrer(ferramentas, "web", "dark", GRANDE),
    artefato1280: () => percorrer(ferramentas, "artefato", "light", GRANDE),
    daLista: () => daLista(ferramentas),
    correcoes360: () => correcoes(ferramentas, PEQUENA),
    correcoes1280: () => correcoes(ferramentas, GRANDE),
    enganos: () => enganos(ferramentas),
  };
  for (const [nome, etapa] of Object.entries(etapas)) {
    if (so && so !== nome) continue;
    await etapa();
    console.log(`ok: ${nome}`);
  }
});
