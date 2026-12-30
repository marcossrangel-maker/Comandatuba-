/**
 * O que a lista do Explorar precisa explicar sobre o filtro em uso: anúncios que entraram sem o dado filtrado e
 * imóveis que ficaram de fora por pouco na distância. Funções puras: a regra do filtro continua em
 * dominio/filtros.js.
 */
import { criarPredicado } from "../../dominio/filtros.js";
import { deIso, desagioPct, lanceVigente, proximaPraca } from "../../dominio/imovel.js";
import { plural } from "../../dominio/formato.js";

const semNumero = (v) => typeof v !== "number" || !Number.isFinite(v);

/** Critérios em que o anúncio sem o dado entra na lista, na ordem em que aparecem na folha de filtros. */
const DADOS = [
  {
    curto: "distância",
    um: "sem distância conhecida",
    usa: (f) => f.dist_max_km !== null,
    falta: (i) => semNumero(i.dist_capital_km),
  },
  {
    curto: "preço",
    um: "sem preço informado",
    usa: (f) => f.preco_min !== null || f.preco_max !== null,
    falta: (i, agora) => lanceVigente(i, agora) === null,
  },
  {
    curto: "área",
    um: "sem área informada",
    usa: (f) => f.area_min_ha !== null || f.area_max_ha !== null,
    falta: (i) => semNumero(i.area_ha),
  },
  {
    curto: "data",
    um: "sem data marcada",
    usa: (f) => f.dias_ate_leilao_max !== null,
    falta: (i, agora) => deIso(proximaPraca(i, agora)?.data) === null,
  },
  {
    curto: "desconto",
    um: "sem avaliação ou preço para calcular o desconto",
    usa: (f) => f.desagio_min_pct !== null,
    falta: (i, agora) => desagioPct(i, agora) === null,
  },
  {
    curto: "nota",
    um: "sem nota",
    usa: (f) => f.nota_min !== null,
    falta: (i) => semNumero(i.nota),
  },
];

/**
 * Separa os resultados que não têm algum dado filtrado.
 * @param {object[]} resultados já filtrados
 * @param {object} filtro completo (normalizado)
 * @returns {{completos: object[], incompletos: object[], texto: string}} texto: "" quando não há nenhum
 */
export function separarIncompletos(resultados, filtro, agora) {
  const emUso = filtro.incluir_incompletos ? DADOS.filter((d) => d.usa(filtro)) : [];
  if (!emUso.length) return { completos: resultados, incompletos: [], texto: "" };
  const faltas = new Set();
  const completos = [];
  const incompletos = [];
  for (const imovel of resultados) {
    const ausentes = emUso.filter((d) => d.falta(imovel, agora));
    for (const d of ausentes) faltas.add(d);
    (ausentes.length ? incompletos : completos).push(imovel);
  }
  if (!incompletos.length) return { completos: resultados, incompletos, texto: "" };
  const lista = emUso.filter((d) => faltas.has(d));
  const oQueFalta =
    lista.length === 1
      ? lista[0].um
      : `sem algum dado do filtro (${lista.map((d) => d.curto).join(", ")})`;
  const quantos = plural(incompletos.length, "anúncio", "anúncios");
  return { completos, incompletos, texto: `${quantos} ${oQueFalta} ${incompletos.length === 1 ? "entrou" : "entraram"} na lista.` };
}

/** Folga da distância: até 10% além do limite. */
const FOLGA_DA_DISTANCIA = 0.1;

/**
 * Imóveis que só ficaram de fora por passarem um pouco da distância máxima.
 * @returns {{limite: number, ate: number, total: number} | null} null sem limite de distância ou sem nenhum
 */
export function poucoAlemDaDistancia(imoveis, filtro, agora) {
  const limite = filtro.dist_max_km;
  if (typeof limite !== "number" || !(limite > 0)) return null;
  const ate = Math.max(limite + 1, Math.floor(limite * (1 + FOLGA_DA_DISTANCIA) + 1e-6));
  const passa = criarPredicado({ ...filtro, dist_max_km: ate }, agora);
  let total = 0;
  for (const imovel of imoveis) if (imovel?.dist_capital_km > limite && passa(imovel)) total += 1;
  return total ? { limite, ate, total } : null;
}
