/**
 * Avisos curtos (região viva para leitores de tela): no alto, sobre o cabeçalho, nas telas das abas, para não cobrir
 * data, preço nem coração dos cartões; na base, nas telas internas. Somem sozinhos; os que têm ação ("Desfazer") ficam um pouco mais. Trocar de tela tira todos e abrir uma folha tira os que não têm ação
 * (estado.js). Com uma folha aberta, ficam acima dela ou logo abaixo do cabeçalho, em um espaço que a folha abre
 * para eles (ui/Folha.js), sem cobrir nenhuma opção.
 */
import { html, useEffect, useLayoutEffect, useRef } from "../lib/preact-htm.js";
import { Icone } from "./icones.js";

const DURACAO_MS = 4000;
const DURACAO_COM_ACAO_MS = 7000;

function Aviso({ aviso, aoDispensar }) {
  const ref = useRef(null);
  useEffect(() => {
    let relogio;
    const encerrar = () => {
      // Quem chegou ao aviso pelo teclado não o perde no meio do caminho.
      if (ref.current?.querySelector(":focus-visible")) relogio = setTimeout(encerrar, 1000);
      else aoDispensar(aviso.id);
    };
    relogio = setTimeout(encerrar, aviso.acao ? DURACAO_COM_ACAO_MS : DURACAO_MS);
    return () => clearTimeout(relogio);
  }, [aviso.id]);

  return html`<div class="aviso" data-teste="aviso" data-tom=${aviso.tom} ref=${ref}>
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
  const ref = useRef(null);
  // A folha aberta reserva exatamente esta altura (css/componentes.css).
  useLayoutEffect(() => {
    if (avisos.length) document.documentElement.style.setProperty("--avisos-altura", `${ref.current.offsetHeight}px`);
  }, [avisos]);
  return html`<div class="avisos" role="status" aria-live="polite" ref=${ref}>
    ${avisos.map((aviso) => html`<${Aviso} key=${aviso.id} aviso=${aviso} aoDispensar=${aoDispensar} />`)}
  </div>`;
}
