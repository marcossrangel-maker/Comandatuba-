/**
 * Estado vazio: quando não há nada para mostrar, diz o porquê e oferece a próxima ação.
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";
import { Botao } from "./Botao.js";

/**
 * @param {object} props
 * @param {string} [props.icone]
 * @param {string} props.titulo
 * @param {string} [props.texto]
 * @param {{rotulo: string, aoAcionar?: () => void, href?: string, icone?: string, variante?: string}} [props.acao]
 */
export function EstadoVazio({ icone = "busca", titulo, texto, acao, children, ...resto }) {
  return html`<div class="estado-vazio" ...${resto}>
    <div class="estado-vazio-icone"><${Icone} nome=${icone} tamanho=${32} /></div>
    <h2 class="estado-vazio-titulo">${titulo}</h2>
    ${texto ? html`<p class="estado-vazio-texto">${texto}</p>` : null}
    ${children}
    ${acao
      ? html`<${Botao}
          variante=${acao.variante ?? "primario"}
          icone=${acao.icone}
          href=${acao.href}
          onClick=${acao.aoAcionar}
          data-teste="estado-vazio-acao"
        >
          ${acao.rotulo}
        <//>`
      : null}
  </div>`;
}
