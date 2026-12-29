/**
 * Contagem regressiva do leilão: "hoje", "amanhã", "em 5 dias", "encerrado". A cor segue a urgência.
 */
import { html } from "../lib/preact-htm.js";
import { urgencia as calcularUrgencia } from "../dominio/imovel.js";
import { rotuloStatus } from "../dominio/formato.js";

/**
 * Texto da contagem para uma urgência já calculada. "" quando não há o que mostrar (sem data).
 * @param {ReturnType<typeof calcularUrgencia>} u
 * @returns {string}
 */
export function textoDaContagem(u) {
  if (!u) return "";
  if (u.nivel === "encerrado") return rotuloStatus(u.status).toLowerCase();
  if (u.nivel === "hoje") return "hoje";
  if (u.nivel === "amanha") return "amanhã";
  if (u.nivel === "semana" || u.nivel === "normal") return `em ${u.dias} dias`;
  return "";
}

/**
 * @param {object} props
 * @param {ReturnType<typeof calcularUrgencia>} [props.urgencia] urgência já calculada, ou
 * @param {object} [props.imovel] imóvel (com `agora`) para calcular aqui
 * @param {number} [props.agora]
 */
export function Contagem({ urgencia, imovel, agora }) {
  const u = urgencia ?? (imovel ? calcularUrgencia(imovel, agora) : null);
  const texto = textoDaContagem(u);
  if (!texto) return null;
  return html`<span class=${`contagem contagem-${u.nivel}`} data-teste="contagem">${texto}</span>`;
}
