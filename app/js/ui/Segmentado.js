/**
 * Segmentado: escolha única entre poucas opções, todas visíveis.
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";
import { classes } from "./util.js";

/**
 * @param {object} props
 * @param {string} props.rotulo nome do grupo para leitores de tela
 * @param {Array<{valor: any, rotulo: string, icone?: string, soIcone?: boolean}>} props.opcoes
 *        soIcone: mostra só o ícone (o rótulo continua valendo para leitores de tela)
 * @param {any} props.valor valor escolhido
 * @param {(valor: any) => void} props.aoMudar
 * @param {boolean} [props.compacto]
 */
export function Segmentado({ rotulo, opcoes, valor, aoMudar, compacto, classe, ...resto }) {
  return html`<div class=${classes("segmentado", compacto && "segmentado-compacto", classe)} role="group" aria-label=${rotulo} ...${resto}>
    ${opcoes.map(
      (opcao) => html`<button
        type="button"
        key=${String(opcao.valor)}
        class="segmentado-opcao"
        aria-pressed=${opcao.valor === valor ? "true" : "false"}
        aria-label=${opcao.soIcone ? opcao.rotulo : undefined}
        data-valor=${String(opcao.valor)}
        onClick=${() => {
          if (opcao.valor !== valor) aoMudar(opcao.valor);
        }}
      >
        ${opcao.icone ? html`<${Icone} nome=${opcao.icone} tamanho=${20} />` : null}
        ${opcao.soIcone ? null : html`<span>${opcao.rotulo}</span>`}
      </button>`,
    )}
  </div>`;
}
