/**
 * Esqueletos de carregamento: blocos neutros no lugar do conteúdo que ainda vai chegar.
 */
import { html } from "../lib/preact-htm.js";
import { classes } from "./util.js";

/**
 * @param {object} props
 * @param {string} [props.largura] ex.: "60%"
 * @param {string} [props.altura] ex.: "12px"
 */
export function Esqueleto({ largura = "100%", altura = "12px", classe }) {
  return html`<div class=${classes("esqueleto", classe)} style=${{ width: largura, height: altura }} aria-hidden="true" />`;
}

/** Cartão de imóvel em carregamento (mesmas proporções do cartão real). */
export function EsqueletoCartao() {
  return html`<div class="cartao cartao-esqueleto" aria-hidden="true">
    <div class="cartao-heroi esqueleto" />
    <div class="cartao-corpo">
      <${Esqueleto} largura="62%" altura="18px" />
      <${Esqueleto} largura="84%" />
      <${Esqueleto} largura="48%" />
      <${Esqueleto} largura="40%" altura="22px" />
    </div>
  </div>`;
}
