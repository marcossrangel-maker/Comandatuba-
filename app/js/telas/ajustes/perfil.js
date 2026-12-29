/**
 * Perfil de busca (config/app.perfil): o que a pessoa procura. Funções puras.
 * Formato gravado: {orcamento_max, dist_max_km, area_min_ha, area_max_ha, preferencia, atualizado_em}.
 * Número ausente é null (sem preferência). preferencia: "casa", "terreno" ou "indiferente".
 */
export const PREFERENCIAS = [
  { valor: "indiferente", rotulo: "Tanto faz" },
  { valor: "casa", rotulo: "Casa pronta" },
  { valor: "terreno", rotulo: "Terreno" },
];

const NUMEROS = ["orcamento_max", "dist_max_km", "area_min_ha", "area_max_ha"];

export function normalizarPerfil(bruto) {
  const p = bruto && typeof bruto === "object" && !Array.isArray(bruto) ? bruto : {};
  const saida = {};
  for (const campo of NUMEROS) saida[campo] = typeof p[campo] === "number" && Number.isFinite(p[campo]) && p[campo] > 0 ? p[campo] : null;
  saida.preferencia = PREFERENCIAS.some((o) => o.valor === p.preferencia) ? p.preferencia : "indiferente";
  return saida;
}

export function perfisIguais(a, b) {
  const x = normalizarPerfil(a);
  const y = normalizarPerfil(b);
  return Object.keys(x).every((campo) => x[campo] === y[campo]);
}

/** Mensagem de erro da faixa de área, ou "". */
export function erroDoPerfil(perfil) {
  const p = normalizarPerfil(perfil);
  if (p.area_min_ha !== null && p.area_max_ha !== null && p.area_min_ha > p.area_max_ha) {
    return "A área mínima está maior que a máxima.";
  }
  return "";
}
