/** Seção da tela de detalhe: título e conteúdo, com espaçamento e separação iguais em todas. */
import { html } from "../../lib/preact-htm.js";
import { usarId } from "../../ui/util.js";

/**
 * @param {object} props
 * @param {string} props.titulo
 * @param {any} [props.lado] conteúdo curto ao lado do título (selo, contagem)
 * @param {string} [props.nome] vira data-teste="secao-<nome>"
 */
export function Secao({ titulo, lado, nome, children }) {
  const id = usarId("detalhe-secao");
  return html`<section class="detalhe-secao" aria-labelledby=${id} data-teste=${nome ? `secao-${nome}` : undefined}>
    <div class="detalhe-secao-topo">
      <h2 class="titulo-secao" id=${id}>${titulo}</h2>
      ${lado ?? null}
    </div>
    ${children}
  </section>`;
}
