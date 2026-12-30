/** Do perfil de busca (Ajustes) para os critérios da folha de filtros. Função pura. */
import { normalizarPerfil } from "../ajustes/perfil.js";

/**
 * Critérios que o perfil preenche. O que ele não diz fica fora, para não apagar o que já está no filtro; a
 * faixa de área vai sempre completa, porque um lado só poderia contrariar o outro.
 * @param {object | null | undefined} perfil config.perfil
 * @returns {object | null} null quando o perfil não preenche nada
 */
export function criteriosDoPerfil(perfil) {
  const p = normalizarPerfil(perfil);
  const criterios = {};
  if (p.orcamento_max !== null) criterios.preco_max = p.orcamento_max;
  if (p.dist_max_km !== null) criterios.dist_max_km = p.dist_max_km;
  if (p.area_min_ha !== null || p.area_max_ha !== null) {
    criterios.area_min_ha = p.area_min_ha;
    criterios.area_max_ha = p.area_max_ha;
  }
  if (p.preferencia === "casa") criterios.com_construcao = true;
  return Object.keys(criterios).length ? criterios : null;
}
