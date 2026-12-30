/**
 * Peças comuns a várias telas: folha de regra (ordem de leitura, procedência, base legal recolhida e
 * filtrada), glossário (termo no texto, busca, base legal por cima) e avisos (tempo, troca de tela, posição
 * com folha aberta). Usa um catálogo e uma tela fictícios, para não depender dos dados publicados.
 * Rodar: node app/tests/e2e/pecas.mjs        (imagens em app/tests/saida/)
 */
import assert from "node:assert/strict";
import { comNavegador } from "./apoio.mjs";

const lei = (ref, resto = {}) => ({ ref, url: "https://exemplo.test/lei", nota: `Resumo: texto fictício de ${ref}.`, verificado: true, ...resto });

const CATALOGO = {
  versao: 1,
  conferido_em: "2026-12-29",
  aviso: "Catálogo fictício de teste, sem valor jurídico.",
  regras: [
    {
      id: "ocupado", sinal: "ocupado", gravidade: "critico", titulo: "Imóvel ocupado",
      em_resumo: "Pode haver alguém morando no imóvel. Pesquise antes de dar lance e reserve verba para a saída.",
      resumo: "Resumo técnico fictício.",
      por_que_importa: "Texto fictício sobre a importância do ponto.",
      o_que_fazer: "Texto fictício sobre o que fazer.",
      confirmar: ["[CONFIRMAR: quem paga a desocupação]", "Prazo previsto no edital."],
      controvertido: true, controversia: "Discute-se se o prazo fictício corre do registro ou da carta.",
      notas_ramo: { trabalho: "Nota fictícia para leilão trabalhista." },
      base_legal: [
        lei("Lei fictícia geral"),
        lei("Lei fictícia extrajudicial", { modalidades: ["extrajudicial"] }),
        lei("Lei fictícia do trabalho", { ramos: ["trabalho"], controvertido: true, controversia: "Discute-se a aplicação fictícia." }),
        lei("Lei fictícia estadual", { ramos: ["estadual"] }),
      ],
      jurisprudencia: [{ tribunal: "Tribunal Fictício", numero: "n. 0", tese: "Resumo: tese fictícia.", url: "https://exemplo.test/julgado", confirmado: true }],
    },
    { id: "antiga", gravidade: "info", titulo: "Regra sem os campos novos", resumo: "Só o resumo antigo.", confirmar: ["[VERIFICAR: alíquota fictícia]"] },
  ],
  checklist: [],
  glossario: Array.from({ length: 14 }, (_, i) => ({
    id: `termo-${i}`, termo: `Termo fictício ${String.fromCharCode(65 + i)}`, curto: "Explicação curta.",
    texto: "Explicação em linguagem comum, com uma ou duas frases, só para dar corpo à lista do teste.",
  })).concat([{ id: "praca", termo: "Praça", curto: "Cada rodada do leilão.", texto: "Cada rodada do leilão, com data e lance próprios.", regra: "antiga" }]),
};

const IMOVEL = { id: "ficticio", modalidade: "judicial", ramo: "trabalho", sinais_trechos: { ocupado: "...o imóvel encontra-se ocupado por terceiros..." } };

const TELA = `
import { html } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { Folha } from "../ui/Folha.js";
import { Botao } from "../ui/Botao.js";
import { Termo } from "../ui/Glossario.js";
import { EtiquetaConfirmar } from "../ui/Referencias.js";
const IMOVEL = ${JSON.stringify(IMOVEL)};
export default function Tela() {
  const { acoes } = usarEstado();
  const b = (id, fn) => html\`<\${Botao} id=\${id} variante="secundario" onClick=\${fn}>\${id}<//>\`;
  return html\`<h1>Peças</h1>
    <p>Leilão em <\${Termo} id="praca">2ª praça<//>, e um <\${Termo} id="nao-existe">termo sem explicação<//>.</p>
    <p id="custo">Imposto pago à prefeitura. <\${EtiquetaConfirmar} texto="[VERIFICAR: a alíquota do município]" /></p>
    \${b("regra-imovel", () => acoes.abrirFolha("regra", { sinal: "ocupado", imovel: IMOVEL }))}
    \${b("regra-simples", () => acoes.abrirFolha("regra", { id: "ocupado" }))}
    \${b("regra-origem", () => acoes.abrirFolha("regra", { id: "antiga", origem: "Origem dada por quem abre" }))}
    \${b("glossario", () => acoes.abrirFolha("glossario"))}
    \${b("avisar", () => acoes.avisar("Imóvel acompanhado. Agora você pode marcar os itens.", { tom: "ok" }))}
    \${b("avisar-acao", () => acoes.avisar("Saiu do catálogo", { acao: { rotulo: "Desfazer", aoAcionar() {} } }))}
    \${b("baixa", () => acoes.abrirFolha("baixa"))}
    \${b("alta", () => acoes.abrirFolha("alta"))}\`;
}
const avisarDaqui = (acoes) => html\`<\${Botao} id="avisar-folha" onClick=\${() => acoes.avisar("Saiu do catálogo", { acao: { rotulo: "Desfazer", aoAcionar() {} } })}>Avisar<//>\`;
function Baixa({ aoFechar, inerte }) {
  return html\`<\${Folha} titulo="Folha baixa" aoFechar=\${aoFechar} inerte=\${inerte} idTeste="baixa">\${avisarDaqui(usarEstado().acoes)}<//>\`;
}
function Alta({ aoFechar, inerte }) {
  return html\`<\${Folha} titulo="Folha alta" cheia aoFechar=\${aoFechar} inerte=\${inerte} idTeste="alta"
    rodape=\${avisarDaqui(usarEstado().acoes)}><p>Conteúdo</p><//>\`;
}
export const folhas = { baixa: Baixa, alta: Alta };
`;

const t = (nome) => `[data-teste="${nome}"]`;

async function preparar(abrir, opcoes, tela = TELA) {
  const s = await abrir({
    ...opcoes,
    antes: async (p) => {
      if (tela) await p.route("**/js/telas/ajustes.js", (rota) => rota.fulfill({ contentType: "text/javascript", body: tela }));
      await p.route("**/data/regras.json", (rota) => rota.fulfill({ json: opcoes.catalogo ?? CATALOGO }));
    },
  });
  await s.pagina.locator(t("aba-ajustes")).click();
  return s;
}

const caixa = (pagina, seletor) => pagina.locator(seletor).first().evaluate((el) => {
  const r = el.getBoundingClientRect();
  return { topo: r.top, base: r.bottom, altura: r.height, esquerda: r.left, direita: r.right };
});

async function regra({ abrir }, nome, opcoes) {
  const { pagina, problemas, foto, fechar } = await preparar(abrir, opcoes);
  const folha = pagina.locator(t("folha-regra"));

  await pagina.locator("#regra-imovel").click();
  await pagina.waitForSelector(t("bloco-regra"));
  const texto = await folha.innerText();
  const ordem = ["Risco alto", "Discute-se se", "Pode haver alguém", "encontra-se ocupado", "Resumo técnico", "sobre a importância", "sobre o que fazer", "leilão trabalhista", "O que falta conferir (2)", "Base legal e fontes (2)", "Jurisprudência (1)"];
  const posicoes = ordem.map((trecho) => texto.indexOf(trecho));
  assert.ok(posicoes.every((p, i) => p >= 0 && (i === 0 || p > posicoes[i - 1])), `${nome}: ordem de leitura ${JSON.stringify(posicoes)}`);
  assert.doesNotMatch(texto, /CONFIRMAR:|\[/, `${nome}: nenhum marcador interno na tela`);
  assert.doesNotMatch(texto, /Lei fictícia geral/, `${nome}: a base legal começa recolhida`);
  assert.doesNotMatch(texto, /Quem paga a desocupação/, `${nome}: o que falta conferir começa recolhido`);
  await foto(`pecas-${nome}-regra`);
  await folha.locator(`${t("abrir-falta-conferir")} summary`).click();
  assert.match(await folha.innerText(), /Quem paga a desocupação/, `${nome}: o que falta conferir abre no toque`);

  const resumo = folha.locator(`${t("abrir-base-legal-regra")} summary`);
  assert.ok((await resumo.boundingBox()).height >= 44, `${nome}: alvo de toque`);
  await resumo.focus();
  await pagina.keyboard.press("Enter");
  const itens = await folha.locator(`${t("base-legal")} .ref-titulo`).allInnerTexts();
  assert.deepEqual(itens, ["Lei fictícia geral", "Lei fictícia do trabalho"], `${nome}: só o que vale para o imóvel`);
  assert.match(await folha.locator(t("base-legal")).innerText(), /Controvertido\s+Discute-se a aplicação fictícia/);
  assert.match(await folha.innerText(), /2 referências não aparecem/);
  await folha.locator(t("abrir-jurisprudencia-regra")).scrollIntoViewIfNeeded();
  await foto(`pecas-${nome}-regra-base`);
  assert.ok(await folha.locator(".folha-corpo").evaluate((el) => el.scrollWidth <= el.clientWidth), `${nome}: folha sem rolagem lateral`);
  await folha.locator(t("folha-fechar")).click();
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });

  // Sem imóvel nem origem: tudo da base legal, sem procedência e sem nota do ramo.
  await pagina.locator("#regra-simples").click();
  await pagina.waitForSelector(t("bloco-regra"));
  assert.match(await folha.innerText(), /Base legal e fontes \(4\)/);
  assert.equal(await folha.locator(t("regra-origem")).count(), 0);
  assert.equal(await folha.locator(t("nota-ramo")).count(), 0);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });

  // Foco preso na folha, contando só o que se alcança: do último controle, Tab volta ao primeiro.
  await pagina.locator("#regra-simples").click();
  await pagina.waitForSelector(t("bloco-regra"));
  const passos = [];
  for (let i = 0; i < 6; i += 1) {
    await pagina.keyboard.press("Tab");
    passos.push(await pagina.evaluate(() => document.activeElement.textContent.trim() || document.activeElement.ariaLabel));
  }
  assert.deepEqual(passos, ["Fechar", "O que falta conferir (2)", "Base legal e fontes (4)", "Jurisprudência (1)", "Entendi", "Fechar"], `${nome}: ordem do Tab`);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });

  // Regra de catálogo antigo, com origem informada por quem abre.
  await pagina.locator("#regra-origem").click();
  await pagina.waitForSelector(t("bloco-regra"));
  const antiga = await folha.innerText();
  assert.match(antiga, /Só o resumo antigo\./);
  assert.match(antiga, /Origem dada por quem abre/);
  assert.match(antiga, /O que falta conferir \(1\)/);
  await folha.locator(`${t("abrir-falta-conferir")} summary`).click();
  assert.match(await folha.innerText(), /Alíquota fictícia/);
  assert.equal(await folha.locator(t("em-resumo")).count(), 0);
  await pagina.keyboard.press("Escape");
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });

  assert.match(await pagina.locator("#custo").innerText(), /Imposto pago à prefeitura\.\s+A confirmar\s*:?\s*A alíquota do município/);
  await foto(`pecas-${nome}-tela`);
  assert.deepEqual(problemas, [], nome);
  await fechar();
  console.log(`ok: regra (${nome})`);
}

async function glossario({ abrir }, nome, opcoes) {
  const { pagina, problemas, foto, fechar } = await preparar(abrir, opcoes);
  const folha = pagina.locator(t("folha-glossario"));
  await pagina.waitForSelector(t("termo-praca"));
  assert.equal(await pagina.locator(t("termo-nao-existe")).count(), 0, "termo desconhecido vira texto simples");
  assert.match(await pagina.locator(t("tela-ajustes")).innerText(), /um termo sem explicação\./);

  await pagina.locator(t("termo-praca")).click();
  await pagina.waitForSelector(t("glossario-praca"));
  await pagina.waitForTimeout(400);
  const item = await caixa(pagina, t("glossario-praca"));
  const corpo = await caixa(pagina, `${t("folha-glossario")} .folha-corpo`);
  assert.ok(item.topo >= corpo.topo && item.base <= corpo.base, `${nome}: abre já no termo pedido`);
  assert.equal(await pagina.evaluate(() => document.activeElement.dataset.teste), "glossario-praca", "o foco vai para o termo");
  await foto(`pecas-${nome}-glossario-termo`);

  // A base legal abre por cima; voltar devolve ao glossário e depois à tela.
  await folha.getByRole("button", { name: /Ver base legal/ }).click();
  await pagina.waitForSelector(t("folha-regra"));
  await pagina.goBack();
  await pagina.waitForSelector(t("folha-regra"), { state: "detached" });
  assert.equal(await folha.count(), 1);
  await pagina.goBack();
  await pagina.waitForSelector(t("folha-glossario"), { state: "detached" });
  await pagina.waitForTimeout(200);
  assert.equal(await pagina.evaluate(() => document.activeElement.dataset.teste), "termo-praca", "o foco volta para o termo no texto");

  // Lista inteira, com busca.
  await pagina.locator("#glossario").click();
  await pagina.waitForSelector(t("folha-glossario"));
  assert.equal(await folha.locator(".glossario-item").count(), 15);
  await foto(`pecas-${nome}-glossario`);
  await folha.locator(t("glossario-busca")).fill("PRACA");
  assert.deepEqual(await folha.locator(".glossario-termo").allInnerTexts(), ["Praça"]);
  await folha.locator(t("glossario-busca")).fill("xyz");
  assert.match(await folha.innerText(), /Nenhum termo encontrado/);
  await folha.locator(t("estado-vazio-acao")).click();
  assert.equal(await folha.locator(".glossario-item").count(), 15);
  assert.deepEqual(problemas, [], nome);
  await fechar();
  console.log(`ok: glossário (${nome})`);
}

async function catalogoAntigo({ abrir }) {
  const { glossario: _, ...antigo } = CATALOGO;
  const { pagina, problemas, fechar } = await preparar(abrir, { catalogo: antigo });
  await pagina.waitForTimeout(300);
  assert.equal(await pagina.locator(".termo").count(), 0, "sem glossário, o termo é texto simples");
  await pagina.locator("#glossario").click();
  await pagina.waitForSelector(t("glossario-indisponivel"));
  assert.deepEqual(problemas, []);
  await fechar();
  console.log("ok: catálogo sem glossário");
}

async function avisos({ abrir }, nome, opcoes) {
  const { pagina, problemas, foto, fechar } = await preparar(abrir, opcoes);
  const aviso = pagina.locator(t("aviso"));
  const largura = opcoes.tela?.width ?? 390;

  // Tempo na tela: 4 segundos sem ação, 7 com ação.
  await pagina.clock.pauseAt(new Date("2026-12-29T09:10:00-03:00"));
  for (const [botao, ainda, passou] of [["#avisar", 3500, 1000], ["#avisar-acao", 6500, 1000]]) {
    await pagina.locator(botao).click();
    await aviso.waitFor();
    await pagina.clock.runFor(ainda);
    assert.equal(await aviso.count(), 1, `${nome}: ${botao} sumiu cedo`);
    await pagina.clock.runFor(passou);
    await pagina.waitForSelector(t("aviso"), { state: "detached" });
  }
  await pagina.clock.resume();

  // No alto da tela, longe da barra de abas, em até duas linhas.
  await pagina.locator("#avisar").click();
  await aviso.waitFor();
  await foto(`pecas-${nome}-aviso`);
  const c = await caixa(pagina, t("aviso"));
  const linhas = await pagina.locator(".aviso-texto").evaluate((el) => {
    const alcance = document.createRange();
    alcance.selectNodeContents(el);
    return new Set([...alcance.getClientRects()].map((r) => Math.round(r.top))).size;
  });
  assert.ok(linhas <= 2, `${nome}: aviso em ${linhas} linhas`);
  if (largura < 900) {
    const abas = await caixa(pagina, ".abas");
    assert.ok(abas.topo - c.base >= 6, `${nome}: margem até a barra de abas (${abas.topo - c.base})`);
    assert.ok(c.altura <= 56, `${nome}: aviso alto demais (${c.altura})`);
  }

  // Trocar de tela tira todos.
  await pagina.locator(t("aba-catalogo")).click();
  await pagina.waitForSelector(t("tela-catalogo"));
  assert.equal(await aviso.count(), 0, `${nome}: o aviso não acompanha a troca de tela`);
  await pagina.locator(t("aba-ajustes")).click();

  // Com folha aberta: não cobre o cabeçalho nem os botões do rodapé dela.
  for (const folha of ["alta", "baixa"]) {
    await pagina.locator(`#${folha}`).click();
    await pagina.waitForSelector(t(folha));
    await pagina.locator("#avisar-folha").click();
    await aviso.waitFor();
    await foto(`pecas-${nome}-aviso-folha-${folha}`);
    const a = await caixa(pagina, t("aviso"));
    const cruza = (o) => a.topo < o.base && a.base > o.topo && a.esquerda < o.direita && a.direita > o.esquerda;
    assert.ok(a.topo >= 0 && a.base <= (opcoes.tela?.height ?? 844), `${nome}, ${folha}: aviso fora da tela`);
    assert.equal(cruza(await caixa(pagina, `${t(folha)} .folha-topo`)), false, `${nome}, ${folha}: cobre o cabeçalho`);
    if (folha === "alta") assert.equal(cruza(await caixa(pagina, `${t(folha)} .folha-rodape`)), false, `${nome}: cobre o rodapé`);
    await pagina.locator(`${t(folha)} ${t("folha-fechar")}`).click();
    await pagina.waitForSelector(t(folha), { state: "detached" });
    await pagina.locator(".aviso-fechar").click();
  }
  assert.deepEqual(problemas, [], nome);
  await fechar();
  console.log(`ok: avisos (${nome})`);
}

const MODOS = [
  ["360-escuro", { tema: "dark", tela: { width: 360, height: 740 } }],
  ["390-claro", { modo: "artefato", tela: { width: 390, height: 844 } }],
  ["1280-claro", { tela: { width: 1280, height: 800 }, reduzido: true }],
];

await comNavegador(async (ferramentas) => {
  for (const [nome, opcoes] of MODOS) {
    await regra(ferramentas, nome, opcoes);
    await glossario(ferramentas, nome, opcoes);
    await avisos(ferramentas, nome, opcoes);
  }
  await catalogoAntigo(ferramentas);
});
console.log("Peças comuns: tudo certo.");
