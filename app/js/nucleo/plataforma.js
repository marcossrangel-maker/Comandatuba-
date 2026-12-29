/**
 * Plataforma: em que ambiente o app está rodando e o que ele pode usar ali.
 *
 * O app roda em três ambientes e precisa funcionar em todos:
 * - "artefato": página hospedada em iframe com CSP. `window.claude.use(nome)` dá acesso às capacidades
 *   (banco, conectores). Não carrega imagens nem dados de outros endereços.
 * - "android": dentro do WebView do aplicativo Android (ponte opcional `window.GarimpoNativo`).
 * - "web": site estático comum, sem `window.claude`.
 *
 * Nada aqui lança erro para quem chama: capacidade ausente vira null ou false.
 */

const janela = typeof window !== "undefined" ? window : null;

/** Raiz do app (pasta que contém index.html), calculada a partir deste arquivo. */
const RAIZ_DO_APP = new URL("../../", import.meta.url);

/**
 * Endereço de um arquivo do próprio app ("data/imoveis.json", "ref/sp-mapa.json"), relativo à raiz do
 * app e não à página que o carregou. Use sempre esta função para buscar arquivos próprios.
 * @param {string} caminho caminho relativo, sem barra inicial
 * @returns {string}
 */
export function urlDoApp(caminho) {
  return new URL(String(caminho).replace(/^\.?\//, ""), RAIZ_DO_APP).href;
}

/**
 * @returns {"artefato" | "android" | "web"}
 */
export function ambiente() {
  if (!janela) return "web";
  if (janela.GarimpoNativo && typeof janela.GarimpoNativo === "object") return "android";
  if (janela.claude && typeof janela.claude.use === "function") return "artefato";
  return "web";
}

const capacidades = new Map();

/**
 * Pede uma capacidade do artefato ("db", "mcp", "assets", "ui", "sample").
 * Resolve null quando não existe, quando falha ou quando demora mais que o limite. A promessa original
 * fica guardada: uma chamada posterior ainda recebe a capacidade se ela chegar atrasada.
 * @param {string} nome
 * @param {{limiteMs?: number}} [opcoes] limite de espera (padrão 8000; 0 espera sem limite)
 * @returns {Promise<any | null>}
 */
export function usar(nome, opcoes = {}) {
  const limiteMs = typeof opcoes.limiteMs === "number" ? opcoes.limiteMs : 8000;
  if (!capacidades.has(nome)) {
    const bruta = (async () => {
      try {
        const claude = janela ? janela.claude : null;
        if (!claude || typeof claude.use !== "function") return null;
        const capacidade = await claude.use(nome);
        return capacidade ?? null;
      } catch {
        return null;
      }
    })();
    capacidades.set(nome, bruta);
  }
  const bruta = capacidades.get(nome);
  if (!(limiteMs > 0) || !Number.isFinite(limiteMs)) return bruta;
  return new Promise((resolver) => {
    const relogio = setTimeout(() => resolver(null), limiteMs);
    bruta.then((valor) => {
      clearTimeout(relogio);
      resolver(valor);
    });
  });
}

/**
 * Fotos de anúncios ficam em outros endereços. Dentro do artefato a CSP bloqueia essas imagens.
 * @returns {boolean}
 */
export function podeCarregarImagensRemotas() {
  if (!janela) return false;
  if (janela.claude) return false;
  const host = String(janela.location?.hostname ?? "").toLowerCase();
  if (/(^|\.)claude\.ai$/.test(host) || /(^|\.)claudeusercontent\.com$/.test(host)) return false;
  return true;
}

/**
 * Só endereços https são aceitos em links e imagens vindos de dados.
 * @param {unknown} url
 * @returns {string | null}
 */
export function urlSegura(url) {
  if (typeof url !== "string") return null;
  const limpo = url.trim();
  if (!/^https:\/\//i.test(limpo)) return null;
  try {
    return new URL(limpo).protocol === "https:" ? limpo : null;
  } catch {
    return null;
  }
}

/**
 * Atributos para um link externo seguro, ou null se o endereço não for https.
 * Uso: html`<a ...${atributosLinkExterno(url)}>Ver no site do leiloeiro</a>`
 * @param {unknown} url
 * @returns {{href: string, target: "_blank", rel: string} | null}
 */
export function atributosLinkExterno(url) {
  const href = urlSegura(url);
  return href ? { href, target: "_blank", rel: "noopener noreferrer" } : null;
}

/**
 * Abre um endereço https fora do app. No artefato não existe window.open: usa um link temporário.
 * Chame dentro de um clique de quem usa o app.
 * @param {unknown} url
 * @returns {boolean} false quando o endereço não é https ou não foi possível abrir
 */
export function abrirExterno(url) {
  const href = urlSegura(url);
  if (!href || !janela) return false;
  try {
    const nativo = janela.GarimpoNativo;
    if (nativo && typeof nativo.abrirExterno === "function") {
      nativo.abrirExterno(href);
      return true;
    }
    const link = janela.document.createElement("a");
    link.href = href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.style.display = "none";
    janela.document.body.appendChild(link);
    link.click();
    link.remove();
    return true;
  } catch {
    return false;
  }
}

/**
 * Copia um texto. Só funciona dentro de um clique; em caso de bloqueio devolve false.
 * @param {string} texto
 * @returns {Promise<boolean>}
 */
export async function copiarTexto(texto) {
  try {
    if (!janela || !janela.navigator?.clipboard?.writeText) return false;
    await janela.navigator.clipboard.writeText(String(texto));
    return true;
  } catch {
    return false;
  }
}

/** Ponte opcional com o aplicativo Android (interface JavaScript `GarimpoNativo` do WebView). */
export const ponteAndroid = {
  /** @returns {boolean} */
  disponivel() {
    return Boolean(janela && janela.GarimpoNativo && typeof janela.GarimpoNativo.salvarEstado === "function");
  },
  /**
   * Entrega ao aplicativo uma cópia do estado privado (catálogo, buscas, configuração) para o widget.
   * @param {object} estado objeto serializável em JSON
   * @returns {boolean} true quando a ponte existe e aceitou o estado
   */
  salvarEstado(estado) {
    if (!this.disponivel()) return false;
    try {
      janela.GarimpoNativo.salvarEstado(JSON.stringify(estado));
      return true;
    } catch {
      return false;
    }
  },
};

const raiz = janela ? janela.document.documentElement : null;
const temaDoHospedeiro = raiz ? raiz.getAttribute("data-theme") : null;

/**
 * Aplica a preferência de tema. "auto" segue o sistema (ou o tema que o hospedeiro do artefato definiu).
 * @param {"auto" | "claro" | "escuro"} tema
 */
export function aplicarTema(tema) {
  if (!raiz) return;
  if (tema === "claro") raiz.setAttribute("data-theme", "light");
  else if (tema === "escuro") raiz.setAttribute("data-theme", "dark");
  else if (ambiente() === "artefato" && temaDoHospedeiro) raiz.setAttribute("data-theme", temaDoHospedeiro);
  else if (ambiente() !== "artefato") raiz.removeAttribute("data-theme");
  sincronizarCorDoTema(tema === "claro" || tema === "escuro");
}

/** @returns {"claro" | "escuro"} */
export function temaEfetivo() {
  if (!raiz || !janela) return "claro";
  const forcado = raiz.getAttribute("data-theme");
  if (forcado === "dark") return "escuro";
  if (forcado === "light") return "claro";
  try {
    return janela.matchMedia("(prefers-color-scheme: dark)").matches ? "escuro" : "claro";
  } catch {
    return "claro";
  }
}

/**
 * Mantém a cor da barra do navegador igual ao fundo da página. Com tema forçado, as duas metas
 * (clara e escura) recebem a cor do tema escolhido; em "auto" voltam ao que o HTML declarou.
 * @param {boolean} forcado
 */
function sincronizarCorDoTema(forcado) {
  try {
    const cor = forcado ? janela.getComputedStyle(raiz).getPropertyValue("--papel").trim() : "";
    for (const meta of janela.document.querySelectorAll('meta[name="theme-color"]')) {
      if (meta.dataset.original === undefined) meta.dataset.original = meta.getAttribute("content") ?? "";
      meta.setAttribute("content", cor || meta.dataset.original);
    }
  } catch {
    /* sem estilos calculados: mantém as cores declaradas no HTML */
  }
}
