/** Conferência na página oficial do lote: o que a coleta leu no site do leiloeiro, logo abaixo das datas do leilão. */
import { html } from "../../lib/preact-htm.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { juntarValores } from "../../dominio/formato.js";
import { Icone } from "../../ui/icones.js";
import { conferenciaOficial } from "./oficial-calculo.js";

const ICONE_DO_TOM = { ok: "check", atencao: "alerta", neutro: "info" };

/**
 * Quadro "No site do leiloeiro". Registro sem o bloco `oficial` (ou com ele malformado) não mostra nada.
 * @param {{imovel: object, agora: number}} props
 */
export function Oficial({ imovel, agora }) {
  const c = conferenciaOficial(imovel, agora);
  if (!c) return null;
  const link = atributosLinkExterno(imovel.url);
  return html`<div class=${`detalhe-oficial detalhe-oficial-${c.tom}`} data-teste="oficial" data-estado=${c.estado}>
    <${Icone} nome=${ICONE_DO_TOM[c.tom]} tamanho=${20} />
    <div class="detalhe-oficial-corpo">
      <h3 class="detalhe-subtitulo">${c.titulo}</h3>
      <p data-teste="oficial-frase">${juntarValores(c.frase)}</p>
      ${c.correcoes.length
        ? html`<ul class="detalhe-oficial-lista" data-teste="oficial-correcoes">
            ${c.correcoes.map((linha, i) => html`<li key=${i}>${juntarValores(linha)}</li>`)}
          </ul>`
        : null}
      ${c.linhas.map((linha, i) => html`<p key=${`linha-${i}`}>${juntarValores(linha)}</p>`)}
      ${c.avisos.map((aviso, i) => html`<p key=${`aviso-${i}`} class="detalhe-oficial-aviso" data-teste="oficial-aviso">${aviso}</p>`)}
      ${c.notas.map((nota, i) => html`<p key=${`nota-${i}`} data-teste="oficial-nota">${nota}</p>`)}
      ${c.antiga ? html`<p class="detalhe-oficial-antiga" data-teste="oficial-antiga">${c.antiga}</p>` : null}
      ${c.apoio ? html`<p class="texto-apoio" data-teste="oficial-apoio">${c.apoio}</p>` : null}
      ${link
        ? html`<a class="ref-link" ...${link} data-teste="oficial-link">${c.link}<${Icone} nome="link-externo" tamanho=${16} /><span class="so-leitor"> (abre em outra janela)</span></a>`
        : null}
    </div>
  </div>`;
}
