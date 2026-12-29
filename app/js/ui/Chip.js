/**
 * Chip: pílula de escolha. Três usos:
 * - alternável: `ativo` booleano (vira aria-pressed);
 * - removível: `aoRemover` (mostra um X; o chip inteiro remove);
 * - ação simples: só `onClick`.
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";
import { classes } from "./util.js";

/**
 * @param {object} props
 * @param {boolean} [props.ativo]
 * @param {string} [props.icone]
 * @param {() => void} [props.aoRemover]
 * @param {boolean} [props.tracejado] contorno tracejado, para "adicionar" ou "salvar"
 */
export function Chip({ ativo, icone, aoRemover, tracejado, classe, children, ...resto }) {
  const nomes = classes("chip", tracejado && "chip-tracejado", aoRemover && "chip-remover", classe);
  if (aoRemover) {
    return html`<button type="button" class=${nomes} onClick=${aoRemover} ...${resto}>
      <span><span class="so-leitor">Remover </span>${children}</span>
      <${Icone} nome="fechar" tamanho=${16} />
    </button>`;
  }
  const pressionado = typeof ativo === "boolean" ? { "aria-pressed": ativo ? "true" : "false" } : null;
  return html`<button type="button" class=${nomes} ...${pressionado} ...${resto}>
    ${icone ? html`<${Icone} nome=${icone} tamanho=${18} />` : null}
    <span>${children}</span>
  </button>`;
}
