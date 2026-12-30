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
      // O chip comum tem 40 px de altura e uma área de toque 3 px maior para cada lado (componentes.css).
      const altura = r.height + (el.classList.contains("chip") ? 6 : 0);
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
  assert.match(await pagina.locator(t("pilula-busca")).innerText(), /Campinas/);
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
  assert.equal(await pagina.locator(t("mapa-nota")).innerText(), "Bauru saiu da busca");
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

  // Região inteira além do limite: aviso com a saída.
  await pagina.locator(t("mapa-botao-regioes")).click();
  await pagina.waitForSelector(t("mapa-painel-regioes"));
  await chip(pagina, CAMPINAS).click();
  await chip(pagina, PRUDENTE).click();
  await parado(pagina);
  const filtroEmUso = { municipios: [], mesorregioes: [PRUDENTE], dist_max_km: 100 };
  assert.deepEqual(foraDoLimite(filtroEmUso, municipios, regioes)?.nomes, [PRUDENTE]);
  assert.match(await pagina.locator(t("mapa-fora-do-limite")).innerText(), /^Presidente Prudente fica além de 100 km da capital/);
  assert.equal(await total(pagina), 0);
  await conferirTela(pagina, `${nome}, aviso de limite`);
  await foto(`${nome}-5-fora-do-limite`);
  await pagina.locator(t("mapa-tirar-limite")).click();
  await parado(pagina);
  assert.equal(await pagina.locator(t("mapa-fora-do-limite")).count(), 0);
  assert.equal(await pagina.locator(".mapa-raio").count(), 0);
  assert.match(await pagina.locator(t("mapa-botao-distancia")).innerText(), /^\s*Distância\s*$/);
  await pagina.locator(t("mapa-botao-regioes")).click();
  await parado(pagina);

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
  await pagina.locator(t("mapa-cidade-escolhida")).first().click();
  await parado(pagina);
  assert.equal(await total(pagina), 0);
  assert.equal(await pagina.locator(t("mapa")).count(), 1, "sem resultado, o mapa continua na tela");
  assert.equal(await pagina.locator(t("mapa-nota")).innerText(), "Nenhum imóvel nesta busca");
  assert.match(await pagina.locator(t("mapa-vazio")).innerText(), /Nenhum imóvel com esses critérios/);
  assert.equal(await pagina.locator(t("mapa-bolha")).count(), 0);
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

const so = process.argv[2];
await comNavegador(async (ferramentas) => {
  const etapas = {
    web360: () => percorrer(ferramentas, "web", "light", PEQUENA),
    artefato390: () => percorrer(ferramentas, "artefato", "dark", CELULAR),
    web1280: () => percorrer(ferramentas, "web", "dark", GRANDE),
    artefato1280: () => percorrer(ferramentas, "artefato", "light", GRANDE),
    daLista: () => daLista(ferramentas),
  };
  for (const [nome, etapa] of Object.entries(etapas)) {
    if (so && so !== nome) continue;
    await etapa();
    console.log(`ok: ${nome}`);
  }
});
