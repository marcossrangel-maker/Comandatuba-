/** Saídas para a lista vazia: quais critérios do filtro mais prendem o resultado. Função pura. */
import { contar, filtroEhPadrao, filtroPadrao } from "../../dominio/filtros.js";

/** Critérios que se tiram juntos, para sugerir saídas quando a lista fica vazia. */
const GRUPOS = [
  ["tipos"],
  ["preco_min", "preco_max"],
  ["mesorregioes", "municipios"],
  ["dist_max_km"],
  ["area_min_ha", "area_max_ha"],
  ["modalidades"],
  ["desagio_min_pct"],
  ["dias_ate_leilao_max"],
  ["ocupacao"],
  ["com_construcao"],
  ["nota_min"],
  ["excluir_sinais"],
  ["texto_inclui"],
  ["texto_exclui"],
  ["incluir_incompletos"],
];

/**
 * Quais critérios, retirados um a um, trariam mais resultados.
 * @returns {Array<{so: object, sem: object, total: number}>} so: filtro só com o critério (para descrevê-lo);
 *          sem: filtro sem ele; do maior ganho para o menor
 */
export function saidasDoFiltro(imoveis, filtro, agora, limite = 3) {
  const padrao = filtroPadrao();
  const saidas = [];
  for (const campos of GRUPOS) {
    const so = { ...padrao };
    const sem = { ...filtro };
    for (const campo of campos) {
      so[campo] = filtro[campo];
      sem[campo] = padrao[campo];
    }
    if (filtroEhPadrao(so)) continue;
    const total = contar(imoveis, sem, agora);
    if (total > 0) saidas.push({ so, sem, total });
  }
  return saidas.sort((a, b) => b.total - a.total).slice(0, limite);
}
