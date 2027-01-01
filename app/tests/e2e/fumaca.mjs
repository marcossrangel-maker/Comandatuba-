/**
 * Fumaça do Explorar completo: folha de filtros, aplicar, salvar busca, coração, recarga, detalhe e volta.
 * Roda nos modos web e artefato simulado, claro e escuro, em 390x844 e em 1280x800. Falha com qualquer
 * erro de console ou pedido.
 * Rodar: node app/tests/e2e/fumaca.mjs        (imagens em app/tests/saida/)
 */
import assert from "node:assert/strict";
import { comNavegador } from "./apoio.mjs";

const t = (nome) => `[data-teste="${nome}"]`;

const rolagemDe = (p) => p.evaluate(() => document.getElementById("principal").scrollTop);
/** Passa do tempo em que toques em cartões são ignorados, logo depois de a lista mudar. */
const toqueLiberado = (p) => p.waitForTimeout(450);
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
  assert.match(await pagina.locator(t("filtro-padrao")).innerText(), /^Filtro padrão: todos os rurais, sem terrenos/);
  await conferirTela(pagina, `${nome}, Explorar`);
  await foto(`${nome}-1-explorar`);

  // Folha de filtros: tipos e preço máximo, com a contagem ao vivo no botão.
  await pagina.locator(t("pilula-busca")).click();
  await pagina.waitForSelector(t("folha-filtros"));
  const aplicar = pagina.locator(t("aplicar-filtros"));
  assert.equal(numeroEm(await aplicar.innerText()), total);
  assert.equal(await pagina.locator(t("limpar-tudo")).isDisabled(), true);
  await foto(`${nome}-2-filtros`);
  // Cidade e palavras no alto, sem o foco cair nelas (abriria o teclado do celular).
  assert.equal(await pagina.evaluate(() => document.activeElement.matches("input")), false, "a folha não pode abrir o teclado");
  for (const campo of ["campo-municipio", "termo-inclui"]) {
    const caixa = await pagina.locator(t(campo)).boundingBox();
    assert.ok(caixa.y + caixa.height < 420, `${nome}: ${campo} fora do alto da folha`);
  }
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
  assert.equal(await pagina.locator(t("filtro-padrao")).count(), 0, "com filtro próprio, a linha do filtro padrão some");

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
  await toqueLiberado(pagina);
  await coracao.click();
  assert.equal(await coracao.getAttribute("aria-pressed"), "true");
  const aviso = pagina.locator(t("aviso"), { hasText: "catálogo" });
  assert.match(await aviso.innerText(), /^Acompanhando no Catálogo/);
  // Tirar mostra um aviso só, e Desfazer devolve.
  await coracao.click();
  assert.equal(await coracao.getAttribute("aria-pressed"), "false");
  assert.match(await aviso.innerText(), /^Saiu do catálogo/);
  await aviso.locator(t("aviso-acao")).click();
  await pagina.waitForSelector(`${t("cartao")}[data-id="${idSalvo}"] ${t("coracao")}[aria-pressed="true"]`);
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

  // Mapa e de volta à lista.
  await pagina.locator(`${t("visao")} [data-valor="mapa"]`).click();
  await pagina.waitForSelector(t("mapa-quadro"));
  assert.equal(await cartoes(pagina), 0);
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
  await pagina.locator(".filtros .chip", { hasText: "Com casa ou construção" }).click();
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
  assert.match(await saida.innerText(), /^Tirar .+: \d+ imóve(l|is)$/, "a saída diz o efeito do toque");
  const promessa = numeroEm((await saida.innerText()).split(":").pop());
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

/** Cartões: etiquetas, porcentagem e nota explicadas, e o motivo de um imóvel sem preço passar pelo teto. */
async function cartoesExplicados({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ tela: { width: 360, height: 740 } });
  const lista = [
    imovel("com-casa", { descricao: "Sítio com casa sede e pomar.", tem_construcao: true, desagio: true }),
    imovel("so-galpao", { descricao: "Área com galpão.", tem_construcao: true, area_ha: 0.5 }),
    imovel("sem-nada", { descricao: "Gleba de pasto.", confianca_rural: 0.4, sinais: ["ocupado", "fracao_ideal", "arrendamento"] }),
    imovel("duas-pracas", {
      pracas: [
        { n: 1, data: "2027-02-01T16:00:00-03:00", lance_min: 300000 },
        { n: 2, data: "2027-02-10T16:00:00-03:00", lance_min: 200000 },
      ],
    }),
    imovel("com-area", { descricao: "Área com galpão.", area_construida_m2: 125 }),
    imovel("venda", { modalidade: "venda_direta", lance_min: null, pracas: [] }),
    imovel("outra-data", {
      data_divergente: { data: "2026-12-31T10:00:00-03:00", fonte: "Outro site de exemplo", url: "https://www.example.com/x", lance_min: null },
    }),
  ];
  await pagina.route(/\/data\/imoveis\.json/, (rota) => rota.fulfill({ json: lista }));
  await pagina.reload();
  await pagina.waitForSelector(t("cartao"));
  const no = (id, peca) => pagina.locator(`${t("cartao")}[data-id="${id}"] ${t(peca)}`);
  assert.equal(await cartoes(pagina), lista.length);
  assert.equal(await no("com-casa", "cartao-construcao").innerText(), "Com casa");
  assert.equal(await no("so-galpao", "cartao-construcao").innerText(), "Com construção");
  assert.equal(await no("sem-nada", "cartao-construcao").count(), 0);
  assert.match(await no("com-casa", "cartao-nota").textContent(), /Nota de triagem 88 de 100: não é recomendação de compra/);
  assert.match(await no("com-casa", "cartao-nota").getAttribute("class"), /^selo cartao-nota$/, "a nota tem tom neutro");
  assert.match(await no("com-casa", "cartao-desconto").textContent(), /^\s*70% abaixo da avaliação\s*$/);
  assert.match(await no("com-casa", "cartao-avaliacao").innerText(), /^Avaliação R\$\s1 mi$/);
  assert.ok((await no("com-casa", "cartao-avaliacao").boundingBox()).width > 80, "a palavra Avaliação está à vista");
  assert.equal(await pagina.locator(`${t("cartao")} s`).count(), 0, "nada riscado");
  assert.equal(await no("com-casa", "cartao-evento").count(), 0, "data única: o anúncio não diz que é 1ª praça");
  assert.equal(await no("duas-pracas", "cartao-evento").innerText(), "1ª praça");
  assert.equal(await no("com-area", "cartao-construcao").innerText(), "Construção de 125 m²");
  assert.equal(await no("venda", "cartao-evento").innerText(), "Venda direta");
  assert.match(await no("so-galpao", "cartao-por-area").innerText(), /\/m²$/);
  assert.match(await no("com-casa", "cartao-por-area").innerText(), /\/ha$/);
  assert.deepEqual(await no("sem-nada", "cartao-alerta").allInnerTexts(), ["Rural a confirmar", "Fração ideal"]);
  assert.match(await no("sem-nada", "cartao-etiquetas").innerText(), /\+2/);
  const cartaoDeOutraData = pagina.locator(`${t("cartao")}[data-id="outra-data"]`);
  assert.match(await cartaoDeOutraData.locator(".cartao-data").innerText(), /^qui, 31 dez · 10h\s+em 2 dias\s+Datas divergentes$/);
  assert.equal(await no("outra-data", "cartao-datas").innerText(), "31 dez em outro anúncio, 1 fev neste. Confira no edital.");
  assert.equal(await pagina.locator(t("cartao-outra-data")).count(), 1);
  assert.equal(await pagina.locator(t("cartao-sem-preco")).count(), 0, "sem filtro de preço, basta o Não informado");
  await conferirTela(pagina, "360, cartões");
  await foto("fumaca-360-cartoes");

  // A faixa de tipos avisa que rola, e o aviso muda de lado no fim.
  const faixa = pagina.locator(".explorar-categorias");
  assert.equal(await faixa.getAttribute("data-mais"), "depois");
  // O corte cai entre dois tipos: "Haras" inteiro antes da seta, "Glebas e áreas" todo atrás dela.
  const seta = (await pagina.locator(t("mais-tipos")).boundingBox()).x;
  const texto = (id) => pagina.locator(`${t(`categoria-${id}`)} span`).last().boundingBox();
  const haras = await texto("haras");
  assert.ok(haras.x + haras.width <= seta, "Haras cortado pela seta");
  assert.ok((await texto("glebas")).x >= seta + 14, "sobra uma letra ao lado da seta");
  await pagina.locator(t("mais-tipos")).click();
  await pagina.waitForFunction(() => document.querySelector(".explorar-categorias").dataset.mais === "antes");
  assert.equal(await pagina.locator(t("mais-tipos")).isVisible(), false);
  assert.ok((await pagina.locator(t("categoria-glebas")).boundingBox()).x < 280, "Glebas e áreas à vista");

  // Casa ou construção: entram a casa e o galpão; o resumo cabe inteiro na barra.
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(".filtros .chip", { hasText: "Com casa ou construção" }).click();
  await pagina.locator(t("tipo-sitio")).click();
  await pagina.locator(`${t("distancia")} [data-valor="150"]`).click();
  await pagina.locator(t("preco-ate-1000000")).click();
  await pagina.locator(t("aplicar-filtros")).click();
  await conferirContagem(pagina, 3, "com casa ou construção");
  const resumo = pagina.locator(".explorar-pilula-apoio");
  assert.match(await resumo.innerText(), /com casa ou construção$/);
  assert.ok(await resumo.evaluate((el) => el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth), "resumo cortado");
  await foto("fumaca-360-com-casa");

  // Teto de preço: o imóvel sem preço continua na lista e diz por quê.
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("limpar-tudo")).click();
  await pagina.locator(t("preco-max")).fill("1000");
  await pagina.locator(t("aplicar-filtros")).click();
  await conferirContagem(pagina, 1, "teto de R$ 1.000");
  assert.equal(await no("venda", "cartao-sem-preco").innerText(), "Sem preço informado");
  assert.match(await pagina.locator(t("incompletos")).innerText(), /^1 anúncio sem preço informado entrou na lista\./);
  await conferirTela(pagina, "360, aviso dos incompletos");
  await foto("fumaca-360-incompletos");
  await pagina.locator(t("incompletos-acao")).click();
  await pagina.waitForSelector(t("saida"));
  assert.equal(await pagina.locator(t("incompletos")).count(), 0);
  await pagina.locator(t("aviso"), { hasText: "incompletos escondidos" }).locator(t("aviso-acao")).click();
  await conferirContagem(pagina, 1, "desfazer devolve o incompleto");

  // Com preço folgado, quem não informa o preço vem depois na ordem de relevância.
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("preco-max")).fill("900000");
  await pagina.locator(t("aplicar-filtros")).click();
  await conferirContagem(pagina, lista.length, "teto folgado");
  assert.equal(await pagina.locator(t("cartao")).last().getAttribute("data-id"), "venda");
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("preco-max")).fill("1000");
  await pagina.locator(t("aplicar-filtros")).click();
  await conferirContagem(pagina, 1, "teto de R$ 1.000 de novo");

  // Toque duplo em remover critério: o segundo não abre o cartão que surge no lugar.
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("incluir-incompletos")).click();
  await pagina.locator(t("aplicar-filtros")).click();
  const saida = pagina.locator(t("saida")).first();
  await saida.waitFor();
  const lugar = await saida.boundingBox();
  const ponto = [lugar.x + lugar.width / 2, lugar.y + lugar.height / 2];
  await pagina.mouse.click(...ponto);
  await pagina.waitForSelector(t("cartao"));
  const embaixo = await pagina.evaluate(([x, y]) => Boolean(document.elementFromPoint(x, y)?.closest(".cartao")), ponto);
  assert.ok(embaixo, "o teste precisa de um cartão no lugar do critério");
  await pagina.mouse.click(...ponto);
  await pagina.waitForTimeout(500);
  assert.match(await pagina.evaluate(() => location.hash || "#explorar"), /^#explorar/, "o segundo toque abriu o imóvel");
  await pagina.mouse.click(...ponto);
  await pagina.waitForSelector(t("tela-detalhe"));
  assert.deepEqual(problemas, [], "cartões: erros de console");
  await fechar();
  console.log("ok: cartões explicados, casa no filtro e toque duplo");
}

/** Um pouco além da distância, perfil de busca, cidade que não existe, termos do cartão e anel de foco. */
async function ajudasDaBusca({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tela: { width: 360, height: 740 } });
  await pagina.route(/\/data\/imoveis\.json/, (rota) =>
    rota.fulfill({ json: [
      imovel("dentro", { dist_capital_km: 90, descricao: "Chácara com 1 dormitório.", tem_construcao: true }),
      imovel("por-pouco", { dist_capital_km: 101, nota: 95 }),
      imovel("longe", { dist_capital_km: 140 }),
    ] }));
  await pagina.reload();
  await pagina.waitForSelector(t("cartao"));

  // O anel de foco fica em volta do texto e termina antes dos cartões.
  await pagina.locator(t("entender-termos")).focus();
  await pagina.keyboard.press("Shift+Tab");
  await pagina.keyboard.press("Tab");
  const anel = await pagina.locator(`${t("entender-termos")} > span`).evaluate((el) => {
    const e = getComputedStyle(el);
    const folga = parseFloat(e.outlineOffset) + parseFloat(e.outlineWidth);
    return { estilo: e.outlineStyle, raio: parseFloat(e.borderRadius), base: el.getBoundingClientRect().bottom + folga, cartao: document.querySelector(".cartao").getBoundingClientRect().top };
  });
  assert.ok(anel.estilo === "solid" && anel.raio > 0 && anel.base < anel.cartao, JSON.stringify(anel));
  await pagina.keyboard.press("Enter");
  await pagina.waitForSelector(t("folha-glossario"));
  await pagina.waitForSelector(".glossario-termo");
  const primeiros = (await pagina.locator(".glossario-termo").allInnerTexts()).slice(0, 2);
  assert.deepEqual(primeiros, ["Nota (0 a 100)", "Praça (1ª e 2ª praça ou leilão)"]);
  await conferirTela(pagina, "360, termos do cartão");
  await foto("fumaca-360-termos");
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-glossario"), { state: "detached" });

  // Sem perfil salvo não há botão. Cidade que não existe: a mensagem diz que ela não conta, e não some.
  await pagina.locator(t("pilula-busca")).click();
  assert.equal(await pagina.locator(t("usar-perfil")).count(), 0);
  await pagina.locator(t("campo-municipio")).fill("Xyzabc");
  await pagina.locator(t("termo-inclui")).focus();
  await pagina.waitForTimeout(400);
  assert.match(await pagina.locator(t("municipio-aviso")).innerText(), /não entra no filtro/);
  await pagina.locator(`${t("distancia")} [data-valor="100"]`).click();
  await pagina.locator(t("aplicar-filtros")).click();
  await conferirContagem(pagina, 1, "até 100 km");
  assert.equal(await pagina.locator(t("cartao-construcao")).innerText(), "Com casa");
  assert.match(await pagina.locator(t("alem-da-distancia")).innerText(), /^Mais 1 imóvel um pouco além de 100 km \(até 110 km\)\./);
  await conferirTela(pagina, "360, além da distância");
  await foto("fumaca-360-alem");
  await pagina.locator(t("alem-da-distancia-acao")).click();
  await conferirContagem(pagina, 2, "até 110 km");
  assert.equal(await pagina.locator(t("alem-da-distancia")).count(), 0);

  // Perfil salvo em Ajustes: um toque preenche os critérios.
  await pagina.evaluate(() => window.__falso.definir("config/app", { perfil: { orcamento_max: 1500000, dist_max_km: 150, area_min_ha: 1, area_max_ha: 10, preferencia: "casa" } }));
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("usar-perfil")).click();
  // O campo recebe o valor um desenho depois do toque.
  await pagina.waitForFunction((s) => document.querySelector(s).value === "1.500.000", t("preco-max"));
  assert.equal(await pagina.locator(t("area-min")).inputValue(), "1");
  assert.equal(await pagina.locator(t("area-max")).inputValue(), "10");
  assert.equal(await pagina.locator(`${t("distancia")} [data-valor="150"]`).getAttribute("aria-pressed"), "true");
  assert.equal(await pagina.locator(".filtros .chip", { hasText: "Com casa ou construção" }).getAttribute("aria-pressed"), "true");
  await conferirTela(pagina, "360, perfil");
  await foto("fumaca-360-perfil");
  await pagina.locator(t("aplicar-filtros")).click();
  await conferirContagem(pagina, 1, "perfil aplicado");
  assert.deepEqual(problemas, [], "ajudas da busca: erros de console");
  await fechar();
  console.log("ok: além da distância, perfil, cidade inexistente, termos e foco");
}

/** Imóvel fictício para os cartões. */
function imovel(id, { desagio = false, ...resto } = {}) {
  return {
    id,
    titulo: `Sítio de exemplo ${id}`,
    tipo: "sitio",
    modalidade: "judicial",
    status: "aberto",
    municipio: "Atibaia",
    ibge: 3504107,
    dist_capital_km: 49,
    area_ha: 5,
    nota: 88,
    confianca_rural: 0.9,
    lance_min: 300000,
    avaliacao: desagio ? 1000000 : null,
    pracas: [{ n: 1, data: "2027-02-01T16:00:00-03:00", lance_min: resto.lance_min === undefined ? 300000 : resto.lance_min }],
    sinais: [],
    ...resto,
  };
}

/** Editar uma busca salva: a folha diz o nome dela e grava nela mesma; o filtro do Explorar não muda. */
async function editarBusca({ abrir }) {
  const { pagina, problemas, foto, fechar } = await abrir({ modo: "artefato", tela: { width: 360, height: 740 }, tema: "dark" });
  await pagina.waitForSelector(t("cartao"));
  const total = await cartoes(pagina);
  await pagina.locator(t("pilula-busca")).click();
  await pagina.locator(t("tipo-sitio")).click();
  await pagina.locator(t("salvar-busca-filtros")).click();
  await pagina.locator(t("nome-busca")).fill("Casa de campo perto de São Paulo");
  await pagina.locator(t("confirmar-salvar-busca")).click();
  await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
  // Anel de foco de "Gerenciar" inteiro dentro da faixa, que corta o que passa dela.
  await pagina.locator(".explorar-gerenciar").focus();
  await pagina.keyboard.press("Shift+Tab");
  await pagina.keyboard.press("Tab");
  assert.ok(await pagina.locator(".explorar-gerenciar").evaluate((el) => el.matches(":focus-visible") && parseFloat(getComputedStyle(el).outlineOffset) < 0));
  await foto("fumaca-360-foco-gerenciar");
  await pagina.locator(t("busca-salva")).click();
  await conferirContagem(pagina, total, "busca desligada antes de editar");

  await pagina.evaluate(() => (location.hash = "#buscas"));
  await pagina.locator(t("editar-busca")).click();
  await pagina.waitForSelector(t("folha-filtros"));
  assert.equal(await pagina.locator(".folha-titulo").innerText(), "Editar: Casa de campo perto de São Paulo");
  assert.equal(await pagina.locator(t("salvar-busca-filtros")).count(), 0);
  await pagina.locator(t("tipo-chacara")).click();
  await conferirTela(pagina, "360, editar busca");
  await foto("fumaca-360-editar-busca");
  // O nome também se edita aqui: vazio não passa, e o foco volta ao campo.
  const nome = pagina.locator(t("nome-da-edicao"));
  assert.equal(await nome.inputValue(), "Casa de campo perto de São Paulo");
  await nome.fill("  ");
  await pagina.locator(t("salvar-alteracoes")).click();
  await pagina.waitForSelector("text=Dê um nome para a busca.");
  assert.ok(await nome.evaluate((el) => el === document.activeElement));
  await nome.fill("Sítios e chácaras");
  await pagina.locator(t("salvar-alteracoes")).click();
  await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
  await pagina.waitForFunction((s) => /chácaras/.test(document.querySelector(s).innerText), t("busca-criterios"));
  await pagina.waitForTimeout(400);
  assert.equal(await pagina.locator(t("busca")).count(), 1, "grava na própria busca, sem criar outra");
  assert.equal(await pagina.evaluate(() => location.hash), "#buscas");
  await pagina.evaluate(() => (location.hash = "#explorar"));
  await conferirContagem(pagina, total, "editar não troca o filtro do Explorar");
  assert.equal(await pagina.locator(t("busca-salva")).innerText(), "Sítios e chácaras", "o chip mostra o nome novo");

  // Busca nova: o botão principal é Salvar busca.
  await pagina.evaluate(() => (location.hash = "#buscas"));
  await pagina.locator(t("nova-busca")).click();
  assert.equal(await pagina.locator(".folha-titulo").innerText(), "Nova busca");
  assert.match(await pagina.locator(t("salvar-busca-filtros")).getAttribute("class"), /botao-primario/);

  // Salvar uma busca nova não filtra o Explorar; "Ver os imóveis", no aviso, é que aplica.
  const salvarHaras = async (nomeDaBusca) => {
    await pagina.locator(t("tipo-haras")).click();
    await pagina.locator(t("salvar-busca-filtros")).click();
    await pagina.locator(t("nome-busca")).fill(nomeDaBusca);
    const chave = pagina.locator(t("notificar-busca"));
    assert.match(await chave.innerText(), /Avisar sobre novidades\s+Ligado/);
    await chave.click();
    assert.match(await chave.innerText(), /Avisar sobre novidades\s+Desligado/);
    await conferirTela(pagina, "360, salvar busca");
    await foto("fumaca-360-salvar-busca");
    await pagina.locator(t("confirmar-salvar-busca")).click();
    await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
    await pagina.waitForTimeout(400);
    assert.equal(await pagina.evaluate(() => location.hash), "#buscas", "salvar não troca de tela");
  };
  await salvarHaras("Haras");
  const aviso = pagina.locator(t("aviso"));
  assert.match(await aviso.innerText(), /^Busca salva, sem aviso\s+Ver os imóveis/);
  await foto("fumaca-360-busca-salva");
  await pagina.evaluate(() => (location.hash = "#explorar"));
  await conferirContagem(pagina, total, "salvar uma busca nova não filtra o Explorar");
  assert.equal(await pagina.locator(`${t("busca-salva")}[aria-pressed="true"]`).count(), 0);

  await pagina.evaluate(() => (location.hash = "#buscas"));
  await pagina.locator(t("nova-busca")).click();
  // Com outra busca aplicada no Explorar, a busca nova só cria: não oferece atualizar nenhuma nem aceita nome repetido.
  await pagina.locator(t("tipo-haras")).click();
  await pagina.locator(t("salvar-busca-filtros")).click();
  assert.equal(await pagina.locator(t("nome-busca")).inputValue(), "Haras (2)", "a sugestão não repete o nome de outra");
  await pagina.locator(t("nome-busca")).fill("haras");
  assert.equal(await pagina.locator(`${t("folha-salvar-busca")} .chip`).count(), 0, "não oferece atualizar outra busca");
  assert.equal(await pagina.locator(t("confirmar-salvar-busca")).innerText(), "Salvar busca");
  await pagina.locator(t("confirmar-salvar-busca")).click();
  await pagina.locator(t("folha-salvar-busca")).getByText("Já existe uma busca com este nome.").waitFor();
  await pagina.locator(`${t("folha-salvar-busca")} ${t("folha-fechar")}`).click();
  await pagina.waitForSelector(t("folha-salvar-busca"), { state: "detached" });
  await pagina.locator(t("tipo-haras")).click();
  // Sem resultado: no lugar do botão, uma frase; salvar continua. A palavra digitada já conta sem "Adicionar".
  await pagina.locator(t("termo-inclui")).fill("unicornio");
  await pagina.waitForSelector(t("sem-resultado"));
  assert.equal(await pagina.locator(t("aplicar-filtros")).count(), 0);
  assert.equal(await pagina.locator(t("sem-resultado")).innerText(), "Nenhum anúncio combina agora. Dá para salvar e ser avisado quando aparecer.");
  await conferirTela(pagina, "360, busca nova sem resultado");
  await foto("fumaca-360-nova-sem-resultado");
  // Como no iPhone: o toque em "Salvar busca" não tira o foco do campo.
  await pagina.locator(t("salvar-busca-filtros")).evaluate((el) => el.click());
  assert.match(await pagina.locator(".salvar-busca-criterios").innerText(), /"unicornio"/);
  await pagina.locator(`${t("folha-salvar-busca")} ${t("folha-fechar")}`).click();
  await pagina.waitForSelector(t("folha-salvar-busca"), { state: "detached" });
  await pagina.locator(t("limpar-tudo")).click();
  await pagina.waitForTimeout(400);
  assert.equal(await pagina.locator(t("termo-inclui")).inputValue(), "");
  // "Limpar tudo" também apaga a palavra digitada e ainda não adicionada, mesmo quando o toque não tira o foco do campo.
  await pagina.locator(t("termo-inclui")).fill("unicornio");
  await pagina.waitForSelector(t("sem-resultado"));
  await pagina.locator(t("limpar-tudo")).evaluate((el) => el.click());
  await pagina.waitForSelector(t("sem-resultado"), { state: "detached" });
  await pagina.waitForFunction((s) => document.querySelector(s).value === "", t("termo-inclui"));
  await pagina.waitForTimeout(400);
  assert.equal(await pagina.locator(t("termo-inclui")).inputValue(), "", "o texto não volta depois de apagado");
  assert.equal(await pagina.locator(t("sem-resultado")).count(), 0, "a palavra apagada não volta ao filtro");
  assert.equal(await pagina.locator(t("limpar-tudo")).isDisabled(), true, "nada mais a limpar");
  await salvarHaras("Haras de novo");
  await aviso.locator(t("aviso-acao")).click();
  await pagina.waitForSelector(`${t("busca-salva")}[aria-pressed="true"]`);
  assert.equal(await pagina.locator(`${t("busca-salva")}[aria-pressed="true"]`).innerText(), "Haras de novo");
  assert.ok((await cartoes(pagina)) < total, "Ver os imóveis aplica a busca");

  // Com uma busca aplicada: cancelar outra nova não mexe nela, e mudar os critérios dela chega ao Explorar.
  const filtrados = await cartoes(pagina);
  await pagina.evaluate(() => (location.hash = "#buscas"));
  await pagina.locator(t("nova-busca")).click();
  await pagina.locator(t("tipo-fazenda")).click();
  await pagina.locator(t("folha-fechar")).click();
  await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
  await pagina.evaluate(() => (location.hash = "#explorar"));
  await conferirContagem(pagina, filtrados, "cancelar uma busca nova");
  assert.equal(await pagina.locator(`${t("busca-salva")}[aria-pressed="true"]`).innerText(), "Haras de novo");
  await pagina.evaluate(() => (location.hash = "#buscas"));
  await pagina.locator(t("busca"), { hasText: "Haras de novo" }).locator(t("editar-busca")).click();
  await pagina.locator(t("tipo-sitio")).click();
  await pagina.locator(t("salvar-alteracoes")).click();
  await pagina.waitForSelector(t("folha-filtros"), { state: "detached" });
  await pagina.waitForTimeout(400);
  assert.equal(await pagina.evaluate(() => location.hash), "#buscas");
  await pagina.evaluate(() => (location.hash = "#explorar"));
  await pagina.waitForSelector(`${t("busca-salva")}[aria-pressed="true"]`);
  assert.ok((await cartoes(pagina)) > filtrados, "a busca aplicada passa a usar os critérios novos");
  assert.deepEqual(problemas, [], "editar busca: erros de console");
  await fechar();
  console.log("ok: edição de busca salva");
}

/** Aviso do coração sem cobrir os cartões, e a faixa dos leilões próximos com o mesmo número da aba Catálogo. */
async function avisoEProximos({ abrir }) {
  for (const [largura, altura, tema] of [[360, 740, "dark"], [390, 844, "light"], [1280, 800, "light"]]) {
    const { pagina, problemas, foto, fechar } = await abrir({ tela: { width: largura, height: altura }, tema, reduzido: true });
    const lista = [
      imovel("perto", { desagio: true, pracas: [{ n: 1, data: "2027-01-04T10:00:00-03:00", lance_min: 300000 }] }),
      imovel("outra-data", { data_divergente: { data: "2027-01-05T10:00:00-03:00", fonte: "Outro site de exemplo", url: "https://www.example.com/x", lance_min: null } }),
      imovel("longe"),
      ...[1, 2, 3, 4, 5].map((n) => imovel(`outro-${n}`)),
    ];
    await pagina.route(/\/data\/imoveis\.json/, (rota) => rota.fulfill({ json: lista }));
    await pagina.reload();
    const no = (id, peca) => pagina.locator(`${t("cartao")}[data-id="${id}"] ${t(peca)}`);
    const topoDe = async (id) => (await pagina.locator(`${t("cartao")}[data-id="${id}"]`).boundingBox()).y;
    await no("perto", "coracao").waitFor();
    assert.equal(await pagina.locator(t("leiloes-proximos")).count(), 0, "sem acompanhados não há faixa");

    await pagina.waitForTimeout(600); // a entrada dos cartões move a caixa medida
    const antes = await topoDe("perto");
    await no("perto", "coracao").click();
    const faixa = pagina.locator(t("leiloes-proximos"));
    await faixa.waitFor();
    assert.ok(Math.abs((await topoDe("perto")) - antes) <= 3, `${largura}: o cartão tocado sai do lugar`); // com o mouse em cima ele sobe 2 px
    assert.match(await faixa.innerText(), /^1\sleilão que você acompanha em até 7 dias: Atibaia, seg, 4\/01\. Ver no Catálogo$/);
    const aviso = await pagina.locator(t("aviso")).boundingBox();
    assert.ok(aviso.height <= 48, `${largura}: aviso em mais de uma linha`);
    const topoFixo = await pagina.locator(".explorar-topo").boundingBox();
    assert.ok(aviso.y >= 0 && aviso.y + aviso.height <= topoFixo.y + topoFixo.height, `${largura}: o aviso passa do cabeçalho e cobre a lista`);
    assert.ok((await pagina.locator(t("aviso-acao")).boundingBox()).height >= 44, "Desfazer com altura de toque");
    await foto(`fumaca-${largura}-aviso-no-alto`);

    await no("outra-data", "coracao").click();
    await no("longe", "coracao").click();
    await pagina.locator("#principal").evaluate((el) => (el.scrollTop = 0));
    assert.match(await faixa.innerText(), /^2\sleilões que você acompanha em até 7 dias: os dois em Atibaia\. O próximo: seg, 4\/01\./);
    await pagina.waitForFunction((s) => document.querySelector(`${s} .aba-ponto`)?.textContent === "2", t("aba-catalogo"));
    await conferirTela(pagina, `${largura}, leilões próximos`);
    await foto(`fumaca-${largura}-proximos`);
    await faixa.click();
    await pagina.waitForSelector(t("tela-catalogo"));
    assert.deepEqual(problemas, [], `${largura}: aviso e próximos`);
    await fechar();
  }
  console.log("ok: aviso no alto e leilões próximos");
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
  await cartoesExplicados(ferramentas);
  await ajudasDaBusca(ferramentas);
  await editarBusca(ferramentas);
  await avisoEProximos(ferramentas);
  await telaLarga(ferramentas);
});
console.log("Explorar: tudo certo.");
