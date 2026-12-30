/** Resumo do filtro na barra do alto: pedaços curtos, para caber em telas de 360 px. Função pura. */
import { descreverFiltro } from "../../dominio/filtros.js";

const CURTOS = new Map([
  ["com casa ou construção", "com casa"],
  ["só anúncios completos", "só completos"],
]);

/**
 * @param {object} filtro
 * @param {{nomeMunicipio?: (ibge: number) => (string | undefined)}} [opcoes]
 * @returns {string[]} [] no filtro padrão
 */
export function partesDoResumo(filtro, opcoes) {
  return descreverFiltro(filtro, opcoes).map((parte) => CURTOS.get(parte) ?? parte);
}
