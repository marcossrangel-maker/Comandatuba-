/** Peças dos imóveis acompanhados que aparecem no Catálogo e em Novidades. Estilos em css/telas.css. */
import { html } from "../../lib/preact-htm.js";
import { rotuloSinal, sinaisOrdenados } from "../../dominio/formato.js";
import { Icone } from "../../ui/icones.js";
import { Selo } from "../../ui/Selo.js";
import { textoDasPendencias } from "./pendencias.js";

const SELOS_VISIVEIS = 2;

/** Etiquetas dos pontos de atenção: até duas e "+N". */
export function SelosDeAlerta({ sinais }) {
  const lista = sinaisOrdenados(sinais);
  if (!lista.length) return null;
  const resto = lista.length - SELOS_VISIVEIS;
  return html`<div class="acomp-selos" data-teste="selos-de-alerta">
    <span class="so-leitor">Pontos de atenção: </span>
    ${lista.slice(0, SELOS_VISIVEIS).map((s) => html`<${Selo} key=${s} tom="atencao">${rotuloSinal(s).curto}<//>`)}
    ${resto > 0 ? html`<${Selo}><span class="so-leitor">mais </span>+${resto}<//>` : null}
  </div>`;
}

/** Linha "Sem lance máximo, checklist 0 de 23, 1 alerta". */
export function LinhaDePendencias({ pendencias }) {
  if (!pendencias?.length) return null;
  return html`<p class="acomp-pendencias" data-teste="pendencias">
    <${Icone} nome="alerta" tamanho=${16} /><span><span class="so-leitor">Pendências: </span>${textoDasPendencias(pendencias)}</span>
  </p>`;
}

/** Aviso de que a data mostrada vem de outro anúncio do mesmo imóvel. */
export function AvisoDeData({ texto }) {
  if (!texto) return null;
  return html`<p class="acomp-data" data-teste="data-divergente"><${Icone} nome="calendario" tamanho=${16} /><span>${texto}</span></p>`;
}
