/**
 * Apoio aos testes no navegador: sobe o servidor, abre o app em um dos modos e vigia erros.
 */
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { iniciarServidor } from "../servidor.mjs";

/** O Playwright está instalado globalmente: procura no caminho normal e na pasta global do npm. */
function carregarPlaywright() {
  const exigir = createRequire(import.meta.url);
  try {
    return exigir("playwright");
  } catch {
    const global = execFileSync("npm", ["root", "-g"], { encoding: "utf8" }).trim();
    return exigir(join(global, "playwright"));
  }
}

export const PASTA_SAIDA = fileURLToPath(new URL("../saida/", import.meta.url));

/** Relógio dos testes: os dados de demonstração foram coletados nesta manhã. */
export const AGORA = new Date("2026-12-29T09:00:00-03:00");

export const CELULAR = { width: 390, height: 844 };

/** Dentro da página: a data começa na dos testes e segue correndo; nada mais é trocado. */
function dataDosTestes(agora) {
  const Real = Date;
  const desvio = agora - Real.now();
  globalThis.Date = class extends Real {
    constructor(...partes) {
      if (partes.length === 0) super(Real.now() + desvio);
      else super(...partes);
    }

    static now() {
      return Real.now() + desvio;
    }
  };
}

/**
 * Para `abrir({antes})` no modo artefato: põe documentos no banco falso antes de o app abrir.
 * @param {Record<string, object>} documentos {"colecao/id": dados}
 */
export const semearBanco = (documentos) => (pagina) =>
  pagina.addInitScript((docs) => {
    if (!sessionStorage.getItem("__claude_falso_docs__")) sessionStorage.setItem("__claude_falso_docs__", JSON.stringify(docs));
  }, documentos);

/**
 * Coleta real para ensaios locais: o arquivo {"colecao/id": dados} indicado pela variável GARIMPO_BANCO.
 * Ele fica fora do repositório (anúncios são conteúdo de terceiros); as folhas de capas vão em GARIMPO_FOLHAS.
 * @returns {Record<string, object> | null}
 */
export function bancoReal() {
  const arquivo = process.env.GARIMPO_BANCO;
  return arquivo ? JSON.parse(readFileSync(arquivo, "utf8")) : null;
}

/**
 * Toques de verdade (um ou dois dedos) pelo protocolo do navegador.
 * @param {object} pagina
 * @param {number[][][]} quadros a cada passo, a posição [x, y] de cada dedo
 */
export async function tocar(pagina, quadros) {
  const cdp = await pagina.context().newCDPSession(pagina);
  const pontos = (q) => q.map(([x, y], id) => ({ x, y, id }));
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: pontos(quadros[0]) });
  for (const q of quadros.slice(1)) {
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: pontos(q) });
    await pagina.waitForTimeout(16);
  }
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await cdp.detach();
}

/**
 * Espera a folha da cidade do mapa abrir e ficar pronta para o toque: por meio segundo depois de abrir, os
 * toques não valem (seriam o segundo de um toque duplo na bolha). O teclado vale desde o começo.
 */
export async function folhaDaCidade(pagina) {
  await pagina.waitForSelector('[data-teste="folha-mapa-municipio"]');
  await pagina.waitForFunction(() => document.querySelector(".folha")?.contains(document.activeElement));
  await pagina.waitForTimeout(550);
}

/** Endereço do app em cada modo. */
export function endereco(base, modo, { hash = "", parametros = "" } = {}) {
  return modo === "artefato" ? `${base}tests/artefato.html?falso=1${parametros}${hash}` : `${base}${hash}`;
}

/**
 * Sobe servidor e navegador e entrega `abrir`. Encerra tudo no fim, mesmo com falha.
 * @param {(ferramentas: {base: string, abrir: Function}) => Promise<void>} fn
 */
export async function comNavegador(fn) {
  const { chromium } = carregarPlaywright();
  mkdirSync(PASTA_SAIDA, { recursive: true });
  const servidor = await iniciarServidor();
  const navegador = await chromium.launch();
  try {
    await fn({
      base: servidor.url,
      /**
       * Abre uma página nova (contexto limpo). `problemas` junta erros de console e pedidos que falharam.
       * @param {{modo?: "web"|"artefato", tema?: "light"|"dark", tela?: object, hash?: string, parametros?: string,
       *          reduzido?: boolean, relogio?: "falso"|"navegador", antes?: (pagina: object) => Promise<void>}} opcoes
       *   antes: roda antes de abrir o app. relogio "navegador": só a data é a dos testes; temporizadores e
       *   quadros de animação são os do navegador. O relógio do Playwright, em qualquer modo, troca o
       *   requestAnimationFrame por um temporizador, e a ordem entre ele, o desenho e o ResizeObserver deixa de
       *   ser a de um aparelho de verdade.
       */
      async abrir({ modo = "web", tema = "light", tela = CELULAR, hash = "", parametros = "", reduzido = false, relogio = "falso", antes } = {}) {
        const contexto = await navegador.newContext({
          viewport: tela,
          deviceScaleFactor: 2,
          hasTouch: tela.width < 900,
          isMobile: tela.width < 900,
          colorScheme: tema,
          locale: "pt-BR",
          timezoneId: "America/Sao_Paulo",
          reducedMotion: reduzido ? "reduce" : "no-preference",
        });
        const pagina = await contexto.newPage();
        const problemas = [];
        // Fontes externas não existem no ambiente de teste: uma folha vazia faz valer as do sistema.
        await contexto.route(/^https:\/\/fonts\.(googleapis|gstatic)\.com\//, (rota) =>
          rota.fulfill({ status: 200, contentType: "text/css", body: "" }),
        );
        pagina.on("console", (m) => {
          if (m.type() === "error" || m.type() === "warning") problemas.push(`console ${m.type()}: ${m.text()}`);
        });
        pagina.on("pageerror", (e) => problemas.push(`erro na página: ${e.message}`));
        pagina.on("requestfailed", (p) => {
          // Recarregar a página cancela pedidos em andamento: isso não é falha do app.
          const motivo = p.failure()?.errorText ?? "";
          if (motivo !== "net::ERR_ABORTED") problemas.push(`pedido falhou: ${p.url()} (${motivo})`);
        });
        pagina.on("response", (r) => {
          if (r.status() >= 400) problemas.push(`resposta ${r.status()}: ${r.url()}`);
        });
        if (relogio === "navegador") await pagina.addInitScript(dataDosTestes, AGORA.getTime());
        else await pagina.clock.install({ time: AGORA });
        if (antes) await antes(pagina);
        await pagina.goto(endereco(servidor.url, modo, { hash, parametros }));
        return {
          pagina,
          problemas,
          fechar: () => contexto.close(),
          /** Espera as animações de entrada e grava a tela em tests/saida/. */
          async foto(nome, opcoes = {}) {
            await pagina.waitForTimeout(700);
            await pagina.screenshot({ path: join(PASTA_SAIDA, `${nome}.png`), ...opcoes });
          },
        };
      },
    });
  } finally {
    await navegador.close();
    await servidor.parar();
  }
}
