/**
 * Cabeçalho das telas internas: voltar, título e ações. Fica preso no alto enquanto a tela rola.
 */
import { html } from "../lib/preact-htm.js";
import { voltar } from "../nucleo/rotas.js";
import { BotaoIcone } from "./Botao.js";

/**
 * @param {object} props
 * @param {string} props.titulo vira o h1 da tela
 * @param {string} [props.voltarPara] rota usada quando não há tela anterior nesta visita (padrão "explorar")
 * @param {any} [props.acoes] conteúdo do canto direito (BotaoIcone, por exemplo)
 */
export function TopoTela({ titulo, voltarPara = "explorar", acoes }) {
  return html`<header class="topo-tela">
    <${BotaoIcone} icone="voltar" rotulo="Voltar" data-teste="voltar" onClick=${() => voltar(voltarPara)} />
    <h1 class="topo-tela-titulo">${titulo}</h1>
    ${acoes ? html`<div class="topo-tela-acoes">${acoes}</div>` : null}
  </header>`;
}
