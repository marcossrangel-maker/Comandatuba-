/**
 * Interruptor (liga e desliga) e Marcacao (caixa de seleção em linha, com explicação).
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";

/**
 * @param {object} props
 * @param {string} props.rotulo
 * @param {string} [props.ajuda] explicação curta abaixo do rótulo
 * @param {boolean} props.ligado
 * @param {(ligado: boolean) => void} props.aoMudar
 */
export function Interruptor({ rotulo, ajuda, ligado, aoMudar, ...resto }) {
  return html`<button
    type="button"
    class="interruptor"
    role="switch"
    aria-checked=${ligado ? "true" : "false"}
    onClick=${() => aoMudar(!ligado)}
    ...${resto}
  >
    <span class="interruptor-texto">
      <span class="interruptor-rotulo">${rotulo}</span>
      ${ajuda ? html`<span class="interruptor-ajuda">${ajuda}</span>` : null}
    </span>
    <span class="interruptor-trilho" aria-hidden="true" />
  </button>`;
}

/**
 * @param {object} props
 * @param {string} props.rotulo
 * @param {string} [props.ajuda]
 * @param {boolean} props.marcado
 * @param {(marcado: boolean) => void} props.aoMudar
 */
export function Marcacao({ rotulo, ajuda, marcado, aoMudar, ...resto }) {
  return html`<button
    type="button"
    class="marcacao"
    role="checkbox"
    aria-checked=${marcado ? "true" : "false"}
    onClick=${() => aoMudar(!marcado)}
    ...${resto}
  >
    <span class="marcacao-caixa" aria-hidden="true"><${Icone} nome="check" tamanho=${18} /></span>
    <span class="marcacao-texto">
      <span class="marcacao-rotulo">${rotulo}</span>
      ${ajuda ? html`<span class="marcacao-ajuda">${ajuda}</span>` : null}
    </span>
  </button>`;
}
