/**
 * Abas principais: barra inferior no celular, trilho lateral em telas largas.
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";
import { classes } from "./util.js";
import { abaDeOrigem, hrefDe } from "../nucleo/rotas.js";

export const ABAS = [
  { rota: "explorar", rotulo: "Explorar", icone: "explorar" },
  { rota: "catalogo", rotulo: "Catálogo", icone: "catalogo" },
  { rota: "novidades", rotulo: "Novidades", icone: "novidades" },
  { rota: "ajustes", rotulo: "Ajustes", icone: "ajustes" },
];

/** Aba a destacar em uma tela interna aberta direto; aberta de dentro do app, vale a aba de onde se veio. */
const ABA_DA_ROTA = { imovel: "explorar", dd: "catalogo", buscas: "ajustes" };

/** O que o número de cada aba quer dizer, para o nome lido por leitores de tela. */
const SENTIDO = {
  catalogo: (n) => `${n} ${n === 1 ? "item precisa" : "itens precisam"} de decisão`,
  novidades: (n) => `${n} ${n === 1 ? "novidade" : "novidades"}`,
};

/** "Catálogo, 1 item precisa de decisão". Sem número, só o nome da aba. */
export function nomeDaAba(aba, n = 0) {
  return n > 0 && SENTIDO[aba.rota] ? `${aba.rotulo}, ${SENTIDO[aba.rota](n)}` : aba.rotulo;
}

/**
 * @param {object} props
 * @param {{nome: string}} props.rota rota atual
 * @param {Record<string, number>} [props.contadores] número a mostrar sobre o ícone de uma aba:
 *   {novidades: 3, catalogo: 1}. O do Catálogo tem a cor de alerta, porque é prazo, não novidade.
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
        aria-label=${n > 0 ? nomeDaAba(aba, n) : undefined}
        aria-current=${ativa === aba.rota ? "page" : undefined}
        data-teste=${`aba-${aba.rota}`}
      >
        <span class="aba-icone">
          <${Icone} nome=${aba.icone} tamanho=${24} />
          ${n > 0 ? html`<span class=${classes("aba-ponto", aba.rota === "catalogo" && "aba-ponto-decisao")} aria-hidden="true">${n > 99 ? "99+" : n}</span>` : null}
        </span>
        <span>${aba.rotulo}</span>
      </a>`;
    })}
  </nav>`;
}
