/**
 * Servidor de arquivos estáticos da pasta app/, para desenvolver e testar. Sem cache.
 *
 * Linha de comando: node app/tests/servidor.mjs [porta]     (padrão 4173)
 *   App:               http://127.0.0.1:4173/
 *   Artefato simulado: http://127.0.0.1:4173/tests/artefato.html?falso=1
 * Módulo: const s = await iniciarServidor({porta: 0}); s.url; await s.parar();
 *
 * Arquivos enviados ao artefato (as folhas de capas) são servidos em /_blob/<id>, como na página
 * hospedada: ficam na pasta indicada pela variável GARIMPO_FOLHAS, com o nome <id> ou <id>.<extensão>.
 */
import { createServer } from "node:http";
import { readFile, readdir } from "node:fs/promises";
import { extname, join, normalize, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const RAIZ = fileURLToPath(new URL("../", import.meta.url)).replace(/[\\/]$/, "");

const TIPOS = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".webp": "image/webp",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".svg": "image/svg+xml",
  ".txt": "text/plain; charset=utf-8",
  ".md": "text/plain; charset=utf-8",
};

/** Aproximação da CSP da página hospedada: nada de imagens nem dados de outros endereços. */
const CSP_ARTEFATO = [
  "default-src 'none'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src https://fonts.gstatic.com",
  "img-src 'self' data: blob:",
  "connect-src 'self'",
].join("; ");

const RE_ID_DE_ARQUIVO = /^[A-Za-z0-9_-]{8,128}$/;

/** Arquivo enviado ao artefato: {corpo, tipo}, ou null quando não existe. */
async function arquivoEnviado(id) {
  const pasta = process.env.GARIMPO_FOLHAS;
  if (!pasta || !RE_ID_DE_ARQUIVO.test(id)) return null;
  const nomes = await readdir(pasta).catch(() => []);
  const nome = nomes.find((n) => n === id || n.startsWith(`${id}.`));
  if (!nome) return null;
  return { corpo: await readFile(join(pasta, nome)), tipo: TIPOS[extname(nome).toLowerCase()] ?? "application/octet-stream" };
}

/**
 * @param {{porta?: number, raiz?: string}} [opcoes] porta 0 escolhe uma livre
 * @returns {Promise<{url: string, porta: number, parar: () => Promise<void>}>} url termina com "/"
 */
export async function iniciarServidor({ porta = 0, raiz = RAIZ } = {}) {
  const servidor = createServer(async (pedido, resposta) => {
    const responder = (codigo, tipo, corpo, extras = {}) => {
      resposta.writeHead(codigo, { "Content-Type": tipo, "Cache-Control": "no-store", ...extras });
      resposta.end(pedido.method === "HEAD" ? undefined : corpo);
    };
    try {
      let caminho = decodeURIComponent(new URL(pedido.url, "http://local").pathname);
      if (caminho.startsWith("/_blob/")) {
        const enviado = await arquivoEnviado(caminho.slice("/_blob/".length));
        return enviado ? responder(200, enviado.tipo, enviado.corpo) : responder(404, TIPOS[".txt"], "Não encontrado");
      }
      if (caminho.endsWith("/")) caminho += "index.html";
      const arquivo = normalize(join(raiz, caminho));
      if (!arquivo.startsWith(raiz + sep)) return responder(403, TIPOS[".txt"], "Fora da pasta do app");
      const corpo = await readFile(arquivo);
      const extras = caminho === "/tests/artefato.html" ? { "Content-Security-Policy": CSP_ARTEFATO } : {};
      return responder(200, TIPOS[extname(arquivo).toLowerCase()] ?? "application/octet-stream", corpo, extras);
    } catch (erro) {
      const ausente = erro?.code === "ENOENT" || erro?.code === "EISDIR";
      return responder(ausente ? 404 : 400, TIPOS[".txt"], ausente ? "Não encontrado" : "Pedido inválido");
    }
  });
  await new Promise((resolver, rejeitar) => {
    servidor.once("error", rejeitar);
    servidor.listen(porta, "127.0.0.1", resolver);
  });
  const real = servidor.address().port;
  return {
    url: `http://127.0.0.1:${real}/`,
    porta: real,
    parar: () =>
      new Promise((resolver) => {
        servidor.closeAllConnections?.();
        servidor.close(() => resolver());
      }),
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { url } = await iniciarServidor({ porta: Number(process.argv[2]) || 4173 });
  console.log(`Garimpo Rural em ${url}`);
  console.log(`Artefato simulado em ${url}tests/artefato.html?falso=1`);
}
