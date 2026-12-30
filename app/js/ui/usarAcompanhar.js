/** Coração dos cartões: acompanhar ou deixar de acompanhar, com aviso curto e "Desfazer" nos dois sentidos. */
import { useCallback } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";

/** @returns {(imovel: object) => void} referência estável, para não redesenhar os cartões */
export function usarAcompanhar() {
  const { acoes } = usarEstado();
  return useCallback((imovel) => void acoes.alternarCatalogo(imovel, { avisaEntrada: true }), [acoes]);
}
