/**
 * Jornada completa em modo artefato: do primeiro filtro ao tema escuro, passando por imóvel, regra jurídica,
 * acompanhamento, custos, análise (também com o número do processo informado), catálogo, vistos recentemente,
 * aviso de decisão na aba, novidades, buscas (com troca de nome), mapa e ajustes. No celular (390 x 844) e
 * em 1280 de largura, nos dois temas. Em cada passo: sem rolagem lateral, sem controle coberto ou pequeno, um
 * h1, sem valor cru, sem uso proibido do banco e sem erro de console.
 * Rodar: node app/tests/e2e/jornada.mjs        (imagens em app/tests/saida/jornada-*.png)
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { CELULAR, comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;
const ler = (caminho) => JSON.parse(readFileSync(new URL(caminho, import.meta.url), "utf8"));
const ANALISE = ler("../dados/dd-exemplo.json");
const RELATORIO = ler("../dados/relatorio-exemplo.json");
const LARGA = { width: 1280, height: 800 };
/** Judicial, com fração ideal, ocupação e risco de preço vil; é também o imóvel da análise de exemplo. */
const ID = "demo-007";
/** Tem outro anúncio com lance mínimo menor. */
const COM_LANCE_MENOR = "demo-003";
/** Leilão judicial cujo anúncio não traz o número do processo. */
const SEM_PROCESSO = "demo-019";
/** Leilão no dia seguinte ao do teste: acompanhado, pede decisão. */
const PERTO = "demo-004";
const PROCESSO = "0010456-74.2023.8.26.0140"; // fictício

const numeroEm = (texto) => Number((texto.match(/\d+/) ?? ["0"])[0]);
const rolagem = (pagina) => pagina.evaluate(() => document.getElementById("principal").scrollTop);

/** Roda na página: examina a camada que recebe toques (a folha de cima ou a casca). */
function examinar() {
  const folha = [...document.querySelectorAll(".folha-camada")].pop();
  const raiz = folha ?? document.querySelector(".casca");
  const area = folha ? folha.querySelector(".folha-corpo") : document.getElementById("principal");
  const rolaveis = [raiz, ...raiz.querySelectorAll("*")].filter((el) => el.scrollTop || el.scrollLeft).map((el) => [el, el.scrollTop, el.scrollLeft]);
  const nome = (el) => `${el.dataset.teste ?? el.className ?? el.tagName} "${(el.getAttribute("aria-label") ?? el.innerText ?? "").trim().slice(0, 40)}"`;
  const cobertos = [];
  const pequenos = [];
  const semNome = [];
  for (const el of raiz.querySelectorAll("button, a[href], input:not([type=file]), textarea, select")) {
    if (el.disabled || el.getClientRects().length === 0) continue;
    // Dentro de uma parte recolhida o elemento ainda tem caixa, mas ninguém o vê nem o toca.
    if (el.closest("details:not([open])")) continue;
    if (!(el.getAttribute("aria-label") || el.innerText?.trim() || el.labels?.length || el.getAttribute("aria-labelledby"))) semNome.push(nome(el));
    if (el.closest(".mapa-quadro")) continue; // bolhas vizinhas podem se tocar; mapa.mjs trata delas
    el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    // Links dentro de texto corrido quebram de linha: vale o primeiro trecho.
    const caixa = el.closest(".md") ? el.getClientRects()[0] : r;
    const x = caixa.left + caixa.width / 2;
    const y = caixa.top + caixa.height / 2;
    const alvo = document.elementFromPoint(x, y);
    const dono = el.closest("label") ?? el;
    if (!alvo || !(dono.contains(alvo) || alvo.contains(el) && alvo.tagName === "LABEL")) cobertos.push(`${nome(el)} por ${alvo ? alvo.className?.baseVal ?? alvo.className : "nada"}`);
    // Chips e segmentos compactos ampliam a área de toque com ::before; as palavras do glossário, com ::after.
    const extra = el.closest(".chip, .segmentado-compacto") ? 6 : el.matches("input") ? 2 : 0;
    const ampliada = el.matches(".termo") ? getComputedStyle(el, "::after") : null;
    const largura = ampliada ? parseFloat(ampliada.width) : r.width;
    const altura = ampliada ? parseFloat(ampliada.height) : r.height + extra;
    const semLimite = el.closest(".md, label") || el.classList.contains("cartao-link") || el.matches(".catalogo-item-link, .novidades-linha-titulo a");
    if (!semLimite && !(altura >= 43.5 && largura >= 40)) pequenos.push(`${nome(el)} ${Math.round(largura)}x${Math.round(altura)}`);
  }
  for (const el of raiz.querySelectorAll("*")) {
    if ((el.scrollTop || el.scrollLeft) && !rolaveis.some(([r]) => r === el)) {
      el.scrollTop = 0;
      el.scrollLeft = 0;
    }
  }
  for (const [el, topo, lado] of rolaveis) {
    el.scrollTop = topo;
    el.scrollLeft = lado;
  }
  return {
    sobra: area.scrollWidth - area.clientWidth,
    pagina: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    cobertos,
    pequenos,
    semNome,
    h1: document.querySelectorAll("h1").length,
    cru: /undefined|\bnull\b|NaN|\[object|\u2014/.exec(raiz.innerText)?.[0] ?? "",
    violacoes: window.__falso.violacoes,
  };
}

async function percorrer({ abrir }, { tema, tela, nome }) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tema, tela });
  const um = (teste) => pagina.locator(t(teste));
  const definir = (caminho, dados) => pagina.evaluate(([c, d]) => window.__falso.definir(c, d), [caminho, dados]);
  let passo = 0;

  /** Fim de um passo: confere a tela e guarda a imagem. */
  const conferir = async (onde) => {
    passo += 1;
    await foto(`jornada-${nome}-${String(passo).padStart(2, "0")}-${onde}`);
    const a = await pagina.evaluate(examinar);
    const lugar = `${nome}, passo ${passo} (${onde})`;
    assert.ok(a.sobra <= 0 && a.pagina <= 0, `${lugar}: rolagem lateral de ${Math.max(a.sobra, a.pagina)}px`);
    assert.deepEqual(a.cobertos, [], `${lugar}: controle coberto`);
    assert.deepEqual(a.pequenos, [], `${lugar}: alvo pequeno`);
    assert.deepEqual(a.semNome, [], `${lugar}: controle sem nome`);
    assert.equal(a.h1, 1, `${lugar}: um h1 por tela`);
    assert.equal(a.cru, "", `${lugar}: valor cru ou travessão no texto`);
    assert.deepEqual(a.violacoes, [], `${lugar}: uso proibido do banco`);
    assert.deepEqual(problemas, [], `${lugar}: erros`);
  };
  const semFolha = () => pagina.waitForFunction(() => !document.querySelector(".folha-camada"));
  /** Abre uma folha por um controle, confere que o foco entrou nela e devolve como fechar conferindo a volta. */
  const abrirFolha = async (gatilho, folha) => {
    await gatilho.click();
    await pagina.waitForSelector(t(folha));
    await pagina.waitForFunction(() => document.activeElement?.closest(".folha"));
    // A folha da cidade do mapa ignora toques por meio segundo depois de abrir (toque duplo na bolha).
    if (folha === "folha-mapa-municipio") await pagina.waitForTimeout(550);
    return async () => {
      await um(folha).locator(t("folha-fechar")).click();
      await semFolha();
      await pagina.waitForTimeout(60);
      assert.ok(await gatilho.evaluate((el) => el === document.activeElement), `${nome}: o foco não voltou ao fechar ${folha}`);
    };
  };
  /** Espera o documento chegar ao banco. */
  const gravado = async (caminho, confere) => {
    let doc = null;
    for (let i = 0; i < 80; i += 1) {
      doc = await pagina.evaluate((c) => window.__falso.ler(c), caminho);
      if (confere(doc)) return doc;
      await pagina.waitForTimeout(100);
    }
    return assert.fail(`${nome}: ${caminho} não chegou ao estado esperado: ${JSON.stringify(doc)}`);
  };
  const aba = async (rota) => {
    await um(`aba-${rota}`).click();
    await pagina.waitForSelector(`${t(`tela-${rota}`)} h1`);
    assert.equal(await um(`aba-${rota}`).getAttribute("aria-current"), "page");
  };

  /* Abrir e filtrar */
  await pagina.waitForSelector('.vinheta[data-desenhada="sim"]');
  const total = await um("cartao").count();
  await conferir("explorar");
  const fecharGlossario = await abrirFolha(um("entender-termos"), "folha-glossario");
  await conferir("glossario");
  await fecharGlossario();
  const fecharFiltros = await abrirFolha(um("pilula-busca"), "folha-filtros");
  await conferir("filtros");
  await fecharFiltros();
  await um("pilula-busca").click();
  await um("modalidade-judicial").click();
  const previsto = numeroEm(await um("aplicar-filtros").innerText());
  assert.ok(previsto > 0 && previsto < total);
  await um("aplicar-filtros").click();
  await semFolha();
  await pagina.waitForFunction(([s, n]) => document.querySelectorAll(s).length === n, [t("cartao"), previsto]);
  // Logo depois da troca da lista, um toque no cartão é tomado como sobra do gesto anterior (explorar.js).
  await pagina.waitForTimeout(450);

  /* Imóvel com pontos de atenção */
  const cartao = pagina.locator(`${t("cartao")}[data-id="${ID}"]`);
  await cartao.scrollIntoViewIfNeeded();
  await pagina.waitForTimeout(150);
  const antes = await rolagem(pagina);
  await cartao.locator(t("cartao-link")).click();
  await pagina.waitForSelector(t("secao-leilao"));
  await pagina.waitForSelector(t("ponto"));
  await conferir("imovel");

  /* Explicação de um ponto: base legal com link e aviso de data */
  const fecharRegra = await abrirFolha(um("ponto").first(), "folha-regra");
  const regra = um("folha-regra");
  assert.ok((await regra.locator(`${t("base-legal")} a[href^="https://"][rel*="noopener"]`).count()) > 0, `${nome}: base legal sem link`);
  assert.match(await regra.innerText(), /\d{2}\/\d{2}\/\d{4}/, `${nome}: falta a data da conferência`);
  // A base legal começa recolhida: abrir mostra as referências com o link à vista.
  await regra.locator(`${t("abrir-base-legal-regra")} > summary, summary${t("abrir-base-legal-regra")}`).first().click();
  assert.ok(await regra.locator(`${t("base-legal")} a[href^="https://"]`).first().isVisible(), `${nome}: a base legal não abriu`);
  await conferir("regra");
  await fecharRegra();

  /* Acompanhar e mudar a etapa */
  await um("acompanhar").click();
  await pagina.waitForSelector(t("etapa-atual"));
  const salvo = await gravado(`catalogo/${ID}`, (d) => d?.etapa === "interesse");
  assert.deepEqual([salvo.resumo.modalidade, salvo.resumo.ramo, salvo.resumo.tribunal], ["judicial", "estadual", "TJSP"]);
  // O painel do acompanhamento surge na própria tela, com o que falta decidir.
  await pagina.waitForSelector(t("acompanhamento"));
  assert.match(await um("painel-etapa").innerText(), /Interesse/);
  await um("etapa-atual").click();
  await pagina.waitForSelector(t("folha-etapa"));
  await conferir("etapa");
  await um("etapa-aprovado").click();
  await semFolha();
  await gravado(`catalogo/${ID}`, (d) => d.etapa === "aprovado");
  assert.match(await um("etapa-atual").innerText(), /Aprovado para lance/);
  const soltos = await um("barra").evaluate((barra) => {
    const botao = barra.querySelector(".botao").getBoundingClientRect();
    return [...barra.querySelectorAll(".detalhe-barra-rotulo > *")]
      .map((el) => el.getBoundingClientRect())
      .filter((r) => r.right > botao.left && r.top < botao.bottom && r.top < barra.querySelector(".detalhe-barra-rotulo").getBoundingClientRect().bottom && r.bottom > botao.top).length;
  });
  if (tela.width < 900) assert.equal(soltos, 0, `${nome}: o prazo passa por baixo do botão da barra`);
  await conferir("etapa-mudada");

  /* Custos e lance máximo */
  const totalAntes = await um("custos-total").innerText();
  await um("custos-lance").fill("250000");
  assert.notEqual(await um("custos-total").innerText(), totalAntes);
  await um("limite").fill("240000");
  await um("limite").blur();
  await gravado(`catalogo/${ID}`, (d) => d.lance_max === 240000);
  await um("secao-custos").evaluate((el) => el.scrollIntoView({ block: "start" }));
  await conferir("custos");

  /* Pedido de análise */
  const fecharPedido = await abrirFolha(um("pedir-dd"), "folha-pedir-dd");
  await fecharPedido();
  await um("pedir-dd").click();
  await um("dd-obs").fill("Conferir a ocupação e a possibilidade de divisão.");
  await conferir("pedir-dd");
  await um("confirmar-dd").click();
  await pagina.waitForSelector(t("dd-resultado"));
  await conferir("dd-pedida");
  await um("dd-pronto").click();
  await semFolha();
  await gravado(`dd_pedidos/${ID}`, (d) => d?.status === "pendente");
  await pagina.waitForSelector(t("dd-em-curso"));

  /* Voltar devolve a lista filtrada, na mesma altura */
  await um("voltar").click();
  await pagina.waitForSelector(t("cartao"));
  assert.equal(await um("cartao").count(), previsto, "o filtro se perdeu na volta");
  assert.ok(Math.abs((await rolagem(pagina)) - antes) <= 2, `${nome}: a rolagem não voltou (${antes} para ${await rolagem(pagina)})`);

  /* Catálogo e checklist */
  await aba("catalogo");
  await pagina.waitForSelector(t("catalogo-item"));
  await conferir("catalogo");
  // Sem o checklist conferido, o imóvel ainda pede decisão se o leilão estiver perto; aqui faltam 9 dias.
  assert.equal(await um("precisa-de-decisao").count(), 0);
  const fecharItem = await abrirFolha(um("catalogo-checklist"), "folha-catalogo-item");
  await pagina.waitForSelector(t("catalogo-conferencia"));
  const marcas = um("catalogo-conferencia").getByRole("checkbox");
  await marcas.nth(0).click();
  await marcas.nth(1).click();
  await gravado(`catalogo/${ID}`, (d) => Object.values(d.checklist).filter(Boolean).length === 2);
  assert.match(await um("catalogo-progresso").innerText(), /^2 de \d+$/);
  await conferir("checklist");
  await fecharItem();
  assert.match(await um("catalogo-checklist").innerText(), /Checklist e anotações 2\/\d+/);

  /* Análise concluída, aberta pelo alerta do Catálogo */
  await definir(`dd/${ID}`, ANALISE);
  await definir(`dd_pedidos/${ID}`, { id: ID, pedido_em: "2026-12-29T09:00:00-03:00", status: "concluida", obs: "", anexos: [] });
  await pagina.waitForSelector(t("catalogo-alerta"));
  await conferir("catalogo-alerta");
  // Pelo imóvel, a análise também conta como lida.
  await um("catalogo-link").click();
  await pagina.waitForSelector(t("dd-concluida"));
  if (tela.width >= 900) assert.equal(await um("aba-catalogo").getAttribute("aria-current"), "page", "a aba destacada é a de origem");
  await um("dd-concluida").scrollIntoViewIfNeeded();
  await conferir("imovel-analisado");
  const alturaNoImovel = await rolagem(pagina);
  await um("ver-dd").click();
  await pagina.waitForSelector(t("dd-analise"));
  await gravado(`catalogo/${ID}`, (d) => d.alertas_vistos?.dd === ANALISE.gerado_em);
  await conferir("analise");
  assert.match(await um("progresso-checklist").innerText(), /^2 de/, "as marcas do Catálogo valem na análise");
  await um("achado").first().click();
  await um("abrir-base-legal").first().click();
  assert.ok((await pagina.locator(`${t("tela-dd")} ${t("base-legal")} a[href^="https://"]`).count()) > 0);
  await um("achado").first().evaluate((el) => el.scrollIntoView({ block: "start" }));
  await conferir("achado");
  await um("voltar").click();
  await pagina.waitForSelector(t("dd-concluida"));
  assert.ok(Math.abs((await rolagem(pagina)) - alturaNoImovel) <= 40, `${nome}: o imóvel não voltou na mesma altura`);
  await um("voltar").click();
  await pagina.waitForSelector(t("catalogo-item"));
  assert.equal(await um("catalogo-alerta").count(), 0, "o alerta da análise lida continua");

  /* Outro anúncio com lance menor, e pedido com o número do processo que o anúncio não traz */
  const abrirImovel = async (id) => {
    await pagina.evaluate((h) => (location.hash = h), `#imovel-${id}`);
    await pagina.waitForSelector(t("secao-leilao"));
  };
  await abrirImovel(COM_LANCE_MENOR);
  assert.match(await um("outro-lance").innerText(), /Outro anúncio deste imóvel tem lance mínimo menor/);
  await conferir("lance-menor");
  await abrirImovel(SEM_PROCESSO);
  await um("pedir-dd").click();
  await um("dd-processo").fill(PROCESSO);
  await conferir("pedir-dd-processo");
  await um("confirmar-dd").click();
  await pagina.waitForSelector(t("dd-resultado"));
  await um("dd-pronto").click();
  await semFolha();
  await gravado(`dd_pedidos/${SEM_PROCESSO}`, (d) => d?.processo_informado === PROCESSO);
  await pagina.waitForFunction((s) => document.querySelector(s)?.innerText.includes("informado por você"), t("processo"));
  assert.match(await um("justica").innerText(), /Justiça Estadual, TJSP[\s\S]*que você informou, não pelo anúncio/);

  /* Vistos recentemente e o aviso de decisão na aba (no celular, a tela do imóvel não mostra as abas) */
  await pagina.evaluate(() => (location.hash = "#catalogo"));
  await pagina.waitForSelector(t("vistos"));
  const vistos = await um("visto").evaluateAll((l) => l.map((e) => e.dataset.id));
  assert.deepEqual(vistos, [SEM_PROCESSO, COM_LANCE_MENOR], `${nome}: vistos, do último para o primeiro, sem o acompanhado`);
  const marcador = pagina.locator(`${t("aba-catalogo")} .aba-ponto`);
  assert.equal(await marcador.count(), 0, "sem prazo curto, a aba não avisa");
  await definir(`catalogo/${PERTO}`, { id: PERTO, etapa: "interesse", lance_max: null, notas: "", checklist: {}, resumo: {} });
  await pagina.waitForSelector(t("precisa-de-decisao"));
  await marcador.waitFor();
  assert.equal(Number(await marcador.innerText()), await um("decisao").count(), `${nome}: a aba conta o bloco Precisa de decisão`);
  assert.equal(await um("aba-catalogo").getAttribute("aria-label"), "Catálogo, 1 item precisa de decisão");
  await conferir("catalogo-decisao");

  /* Novidades e relatório */
  await definir("relatorios/2026-12-29", RELATORIO);
  await aba("novidades");
  await pagina.waitForSelector(t("relatorio"));
  await conferir("novidades");
  await um("marcar-visto").click();
  await pagina.waitForSelector(t("em-dia"));
  await gravado("config/app", (d) => typeof d?.visto_ate === "string");
  assert.equal(await pagina.locator(`${t("aba-novidades")} .aba-ponto`).count(), 0);
  await conferir("novidades-vistas");
  const fecharRelatorio = await abrirFolha(um("relatorio"), "folha-relatorio");
  await pagina.waitForSelector(`${t("texto-relatorio")} li`);
  assert.equal(await pagina.locator(`${t("texto-relatorio")} ul`).first().evaluate((el) => getComputedStyle(el).listStyleType), "disc");
  await conferir("relatorio");
  await fecharRelatorio();

  /* Criar e aplicar uma busca salva */
  await aba("ajustes");
  await um("ir-buscas").click();
  await pagina.waitForSelector(t("buscas-vazio"));
  await conferir("buscas-vazio");
  await um("sugestao-perto").getByRole("button").click();
  await pagina.waitForSelector(t("busca"));
  await conferir("buscas");
  // Editar: o nome muda na mesma folha dos critérios.
  await um("editar-busca").click();
  await pagina.waitForSelector(t("nome-da-edicao"));
  await conferir("editar-busca");
  await um("nome-da-edicao").fill("Fim de semana");
  await um("salvar-alteracoes").click();
  await semFolha();
  await pagina.waitForFunction((s) => document.querySelector(s).innerText.includes("Fim de semana"), t("busca"));
  await um("ver-busca").click();
  await pagina.waitForSelector(`${t("busca-salva")}[aria-pressed="true"]`);
  const daBusca = numeroEm(await um("contagem-resultados").innerText());
  assert.ok(daBusca > 0 && daBusca < total);
  assert.equal(await rolagem(pagina), 0, `${nome}: a busca aplicada tem de abrir do começo`);
  await conferir("busca-aplicada");

  /* Mapa e folha de um município */
  await pagina.locator(`${t("visao")} [data-valor="mapa"]`).click();
  await pagina.waitForSelector(t("mapa-bolha"));
  await conferir("mapa");
  const fecharMunicipio = await abrirFolha(um("mapa-municipio-linha").first(), "folha-mapa-municipio");
  await conferir("mapa-municipio");
  await fecharMunicipio();
  await pagina.locator(`${t("visao")} [data-valor="lista"]`).click();
  await pagina.waitForSelector(t("cartao"));

  /* Ajustes e tema */
  await aba("ajustes");
  await pagina.waitForSelector(t("atualizado"));
  await conferir("ajustes");
  const fundo = () => pagina.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const original = await fundo();
  await pagina.locator(`${t("tema")} [data-valor="${tema === "dark" ? "claro" : "escuro"}"]`).click();
  await gravado("config/app", (d) => d.tema === (tema === "dark" ? "claro" : "escuro"));
  assert.notEqual(await fundo(), original, `${nome}: o tema não mudou`);
  await conferir("tema-trocado");
  await pagina.locator(`${t("tema")} [data-valor="auto"]`).click();
  await gravado("config/app", (d) => d.tema === "auto");
  assert.equal(await fundo(), original, `${nome}: Automático não desfez o tema escolhido`);

  assert.deepEqual(await pagina.evaluate(() => window.__falso.violacoes), []);
  assert.deepEqual(problemas, []);
  await fechar();
  console.log(`ok: ${nome} (${passo} passos)`);
}

/** No aplicativo Android, "Baixar" depende da ponte nativa: sem ela o botão não aparece. */
async function downloadsNoAndroid({ abrir }) {
  for (const salva of [false, true]) {
    const { pagina, problemas, fechar } = await abrir({
      hash: "#ajustes",
      antes: (p) =>
        p.addInitScript((sim) => {
          window.salvos = [];
          window.GarimpoNativo = sim ? { salvarArquivo: (...a) => window.salvos.push(a) > 0 } : {};
        }, salva),
    });
    await pagina.waitForSelector(t("copiar-dados"));
    await pagina.waitForTimeout(200);
    assert.equal(await pagina.locator(t("baixar-dados")).count(), salva ? 1 : 0);
    if (salva) {
      await pagina.locator(t("baixar-dados")).click();
      await pagina.waitForSelector(t("aviso"));
      const [[nome, conteudo, tipo]] = await pagina.evaluate(() => window.salvos);
      assert.match(nome, /^garimpo-rural-2026-12-29\.json$/);
      assert.equal(JSON.parse(conteudo).app, "garimpo-rural");
      assert.equal(tipo, "application/json");
    }
    assert.deepEqual(problemas, []);
    await fechar();
  }
  console.log("ok: arquivos no aplicativo Android");
}

await comNavegador(async (ferramentas) => {
  await percorrer(ferramentas, { tema: "light", tela: CELULAR, nome: "390-claro" });
  await percorrer(ferramentas, { tema: "dark", tela: CELULAR, nome: "390-escuro" });
  await percorrer(ferramentas, { tema: "light", tela: LARGA, nome: "1280-claro" });
  await percorrer(ferramentas, { tema: "dark", tela: LARGA, nome: "1280-escuro" });
  await downloadsNoAndroid(ferramentas);
});
console.log("Jornada: tudo certo.");
