/**
 * Selo: rótulo pequeno, não clicável ("Novo", "2ª praça", "Nota 82", pontos de atenção).
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";
import { classes } from "./util.js";

/**
 * @param {object} props
 * @param {"neutro"|"ouro"|"ouro-suave"|"vidro"|"mata"|"ok"|"atencao"|"critico"|"contorno"} [props.tom]
 * @param {string} [props.icone]
 */
export function Selo({ tom = "neutro", icone, classe, children, ...resto }) {
  return html`<span class=${classes("selo", tom !== "neutro" && `selo-${tom}`, classe)} ...${resto}>
    ${icone ? html`<${Icone} nome=${icone} tamanho=${14} />` : null}${children}
  </span>`;
}
