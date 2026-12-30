/**
 * Imóveis vistos recentemente (config/app.vistos). Funções puras.
 * Formato gravado: [{id, em}], do mais recente para o mais antigo; `em` é a data ISO da visita.
 * O campo é opcional: configuração antiga, sem ele, vale como lista vazia.
 */
import { deIso, instante, paraIso } from "../dominio/imovel.js";

export const LIMITE_DE_VISTOS = 12;
/** Abrir de novo o mesmo imóvel antes deste prazo não grava outra vez. */
const INTERVALO_MS = 60000;
const RE_ID = /^[a-z0-9-]{1,120}$/;

/** Só o que é reconhecido, sem repetir imóvel, do mais recente para o mais antigo. */
export function normalizarVistos(bruto) {
  const porId = new Map();
  for (const v of Array.isArray(bruto) ? bruto : []) {
    if (!v || typeof v !== "object" || typeof v.id !== "string" || !RE_ID.test(v.id)) continue;
    const t = typeof v.em === "string" ? deIso(v.em) : null;
    if (t === null) continue;
    const anterior = porId.get(v.id);
    if (!anterior || t > anterior.t) porId.set(v.id, { t, visto: { id: v.id, em: v.em } });
  }
  return [...porId.values()]
    .sort((a, b) => b.t - a.t) // no mesmo segundo vale a ordem gravada
    .slice(0, LIMITE_DE_VISTOS)
    .map((x) => x.visto);
}

/**
 * Lista com a visita de agora no alto.
 * @returns {{id: string, em: string}[] | null} null quando não há o que gravar (id estranho ou visita repetida)
 */
export function comVisita(bruto, id, agora) {
  if (typeof id !== "string" || !RE_ID.test(id)) return null;
  const lista = normalizarVistos(bruto);
  const t = instante(agora);
  const anterior = lista.find((v) => v.id === id);
  if (anterior && Math.abs(t - deIso(anterior.em)) < INTERVALO_MS) return null;
  return [{ id, em: paraIso(t) }, ...lista.filter((v) => v.id !== id)].slice(0, LIMITE_DE_VISTOS);
}

/** Imóveis da lista que ainda estão nos dados e não são acompanhados, do visto por último para o primeiro. */
export function vistosParaMostrar({ vistos, porId, catalogo, limite }) {
  // Dois anúncios que a coleta reuniu depois da visita são o mesmo imóvel: aparece uma vez.
  const imoveis = new Set(normalizarVistos(vistos).map((v) => porId.get(v.id)).filter(Boolean));
  return [...imoveis].filter((imovel) => !catalogo.has(imovel.id)).slice(0, limite);
}
