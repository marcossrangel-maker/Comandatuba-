/** Regras gerais do imóvel, cada uma em um lugar só: no quadro da seção do leilão ou na lista recolhida dos pontos de atenção. */
import { ramoDe } from "../../dominio/imovel.js";
import { regrasInformativasPara } from "../../nucleo/regras.js";

/**
 * @param {object | null} catalogo
 * @param {object} imovel
 * @returns {{noQuadro: object[], naLista: object[]}} noQuadro: as próprias da Justiça em que o leilão corre
 */
export function repartirRegras(catalogo, imovel) {
  const ramo = ramoDe(imovel);
  const noQuadro = [];
  const naLista = [];
  for (const r of regrasInformativasPara(catalogo, imovel)) (ramo && r.ramos.includes(ramo) ? noQuadro : naLista).push(r);
  return { noQuadro, naLista };
}
