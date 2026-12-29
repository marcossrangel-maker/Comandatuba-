/**
 * Outros anúncios do mesmo imóvel, agrupados pelo site, para a seção "Também anunciado em" do detalhe.
 * Um mesmo lote judicial costuma aparecer em vários sites e, dentro de um site, na página de vários
 * leiloeiros: o coletor junta tudo em um registro e guarda os demais endereços em `outras_fontes`.
 */
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { dataCurta, moeda, plural } from "../../dominio/formato.js";
import { dominioDe } from "./calculos.js";

/** Acima disto o grupo aparece recolhido, com a contagem. */
export const MAX_LINKS_ABERTOS = 3;

/**
 * @param {{url?: string, lance_min?: number | null, proxima_data?: string | null}[]} outras
 * @param {{lance?: number | null}} [principal] valores do registro mostrado, para destacar só o que difere
 * @returns {{dominio: string, itens: {url: string, apoio: string}[], recolhido: boolean, resumo: string}[]}
 */
export function agruparOutrasFontes(outras, principal = {}) {
  const grupos = new Map();
  const vistos = new Set();
  for (const o of Array.isArray(outras) ? outras : []) {
    const atributos = o && typeof o === "object" ? atributosLinkExterno(o.url) : null;
    if (!atributos || vistos.has(atributos.href)) continue;
    vistos.add(atributos.href);
    const dominio = dominioDe(atributos.href);
    if (!dominio) continue;
    const lance = typeof o.lance_min === "number" && o.lance_min > 0 ? o.lance_min : null;
    const apoio = [
      lance !== null ? (lance === principal.lance ? "mesmo valor" : moeda(lance, { compacto: true })) : "",
      o.proxima_data ? dataCurta(o.proxima_data, { comAno: true }) : "",
    ]
      .filter(Boolean)
      .join(" · ");
    if (!grupos.has(dominio)) grupos.set(dominio, []);
    grupos.get(dominio).push({ url: atributos.href, apoio });
  }
  return [...grupos]
    .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]))
    .map(([dominio, itens]) => ({
      dominio,
      itens,
      recolhido: itens.length > MAX_LINKS_ABERTOS,
      resumo: plural(itens.length, "anúncio", "anúncios"),
    }));
}
