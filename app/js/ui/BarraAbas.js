/**
 * Abas principais: barra inferior no celular, trilho lateral em telas largas.
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";
import { abaDeOrigem, hrefDe } from "../nucleo/rotas.js";

export const ABAS = [
  { rota: "explorar", rotulo: "Explorar", icone: "explorar" },
  { rota: "catalogo", rotulo: "Catálogo", icone: "catalogo" },
  { rota: "novidades", rotulo: "Novidades", icone: "novidades" },
  { rota: "ajustes", rotulo: "Ajustes", icone: "ajustes" },
];

/** Aba a destacar em uma tela interna aberta direto; aberta de dentro do app, vale a aba de onde se veio. */
const ABA_DA_ROTA = { imovel: "explorar", dd: "catalogo", buscas: "ajustes" };

/**
 * @param {object} props
 * @param {{nome: string}} props.rota rota atual
 * @param {Record<string, number>} [props.contadores] número a mostrar sobre o ícone de uma aba ({novidades: 3})
 */
export function BarraAbas({ rota, contadores = {} }) {
  const interna = ABA_DA_ROTA[rota.nome];
  const ativa = interna ? (abaDeOrigem() ?? interna) : rota.nome;
  return html`<nav class="abas" aria-label="Seções do app">
    <div class="abas-marca" aria-hidden="true"><${Icone} nome="novidades" tamanho=${26} /><span>Garimpo Rural</span></div>
    ${ABAS.map((aba) => {
      const n = contadores[aba.rota] ?? 0;
      return html`<a
        key=${aba.rota}
        class="aba"
        href=${hrefDe(aba.rota)}
        aria-current=${ativa === aba.rota ? "page" : undefined}
        data-teste=${`aba-${aba.rota}`}
      >
        <span class="aba-icone">
          <${Icone} nome=${aba.icone} tamanho=${24} />
          ${n > 0 ? html`<span class="aba-ponto" aria-hidden="true">${n > 99 ? "99+" : n}</span>` : null}
        </span>
        <span>${aba.rotulo}${n > 0 ? html`<span class="so-leitor">, ${n} ${n === 1 ? "novidade" : "novidades"}</span>` : null}</span>
      </a>`;
    })}
  </nav>`;
}
