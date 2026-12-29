/**
 * Avisos curtos na base da tela (região viva para leitores de tela). Somem sozinhos; os que têm
 * ação ("Desfazer") ficam um pouco mais.
 */
import { html, useEffect } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";

function Aviso({ aviso, aoDispensar }) {
  useEffect(() => {
    const relogio = setTimeout(() => aoDispensar(aviso.id), aviso.acao ? 7000 : 4000);
    return () => clearTimeout(relogio);
  }, [aviso.id]);

  return html`<div class="aviso" data-teste="aviso" data-tom=${aviso.tom}>
    <span class="aviso-texto">${aviso.texto}</span>
    ${aviso.acao
      ? html`<button
          type="button"
          class="aviso-acao"
          data-teste="aviso-acao"
          onClick=${() => {
            aoDispensar(aviso.id);
            aviso.acao.aoAcionar();
          }}
        >
          ${aviso.acao.rotulo}
        </button>`
      : null}
    <button type="button" class="aviso-fechar" aria-label="Dispensar aviso" onClick=${() => aoDispensar(aviso.id)}>
      <${Icone} nome="fechar" tamanho=${18} />
    </button>
  </div>`;
}

/**
 * @param {object} props
 * @param {Array<{id: number, texto: string, tom: string, acao: {rotulo: string, aoAcionar: () => void} | null}>} props.avisos
 * @param {(id: number) => void} props.aoDispensar
 */
export function Avisos({ avisos, aoDispensar }) {
  return html`<div class="avisos" role="status" aria-live="polite">
    ${avisos.map((aviso) => html`<${Aviso} key=${aviso.id} aviso=${aviso} aoDispensar=${aoDispensar} />`)}
  </div>`;
}
