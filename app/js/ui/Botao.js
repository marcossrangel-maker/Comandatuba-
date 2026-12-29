/**
 * Botões. `Botao` tem texto (e ícone opcional); `BotaoIcone` é redondo, só com ícone e rótulo acessível.
 */
import { html } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";
import { classes } from "./util.js";

/**
 * @param {object} props
 * @param {"primario"|"secundario"|"fantasma"|"perigo"} [props.variante]
 * @param {"pequeno"} [props.tamanho]
 * @param {boolean} [props.largo] ocupa a largura toda
 * @param {string} [props.icone] nome do ícone antes do texto
 * @param {string} [props.href] quando informado, vira um link com aparência de botão
 * @param {"button"|"submit"} [props.tipo]
 * Demais propriedades (onClick, disabled, data-teste...) vão para o elemento.
 */
export function Botao({ variante = "primario", tamanho, largo, icone, href, tipo = "button", classe, children, ...resto }) {
  const nomes = classes(
    "botao",
    `botao-${variante}`,
    tamanho === "pequeno" && "botao-pequeno",
    largo && "botao-largo",
    classe,
  );
  const conteudo = html`${icone ? html`<${Icone} nome=${icone} tamanho=${20} />` : null}<span>${children}</span>`;
  if (href) return html`<a class=${nomes} href=${href} ...${resto}>${conteudo}</a>`;
  return html`<button type=${tipo} class=${nomes} ...${resto}>${conteudo}</button>`;
}

/**
 * @param {object} props
 * @param {string} props.icone
 * @param {string} props.rotulo texto lido por leitores de tela
 * @param {number} [props.tamanho] tamanho do ícone
 */
export function BotaoIcone({ icone, rotulo, tamanho = 24, classe, ...resto }) {
  return html`<button type="button" class=${classes("botao-icone", classe)} aria-label=${rotulo} ...${resto}>
    <${Icone} nome=${icone} tamanho=${tamanho} />
  </button>`;
}
