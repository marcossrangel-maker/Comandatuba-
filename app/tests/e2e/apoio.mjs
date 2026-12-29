/**
 * Apoio aos testes no navegador: sobe o servidor, abre o app em um dos modos e vigia erros.
 */
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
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
       *          reduzido?: boolean}} opcoes
       */
      async abrir({ modo = "web", tema = "light", tela = CELULAR, hash = "", parametros = "", reduzido = false } = {}) {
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
        await pagina.clock.install({ time: AGORA });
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
