/**
 * Avisos curtos (região viva para leitores de tela): no alto, sobre o cabeçalho, nas telas das abas, para não cobrir
 * data, preço nem coração dos cartões; na base, nas telas internas. Somem sozinhos; os que têm ação ("Desfazer") ficam um pouco mais. Trocar de tela tira todos e abrir uma folha tira os que não têm ação
 * (estado.js). Com uma folha aberta, ficam acima dela ou logo abaixo do cabeçalho, em um espaço que a folha abre
 * para eles (ui/Folha.js), sem cobrir nenhuma opção.
 *
 * O aviso some quando a ação dele é acionada. Pelo teclado, o foco, que estava no botão, volta para o controle em
 * uso quando o aviso surgiu (a linha da cidade, o chip) ou, se ele não está mais na tela, segue para o ponto de
 * retorno da tela (ui/foco.js), a menos que quem criou o aviso já o tenha levado para outro lugar. Com toque ou
 * mouse o foco não volta a controle nenhum: devolvê-lo a um campo de texto reabriria o teclado do celular.
 */
import { html, useEffect, useLayoutEffect, useRef } from "../lib/preact-htm.js";
import { focoDeReserva, focoPerdido } from "./foco.js";
import { Icone } from "./icones.js";

const DURACAO_MS = 4000;
const DURACAO_COM_ACAO_MS = 7000;
const ESPERA_DO_FOCO_MS = 400;

/** Um controle da página, e não o corpo dela nem um botão dos próprios avisos. */
const controleDaPagina = (elemento) => elemento instanceof HTMLElement && elemento !== document.body && !elemento.closest(".avisos");

function Aviso({ aviso, aoDispensar }) {
  const ref = useRef(null);
  /**
   * Para onde o foco volta depois da ação. `controle` é o que a pessoa usava quando o aviso surgiu: o controle em
   * foco nesse instante ou, se o foco estava em trânsito (a folha que criou o aviso ainda o devolvia à linha ou
   * ao botão que a abriu), o primeiro a recebê-lo logo em seguida. `anterior` é de onde o Tab chegou ao botão da
   * ação, e só vale quando não houve o primeiro: os avisos vêm depois de todo o conteúdo, e o Tab chega a eles
   * pelo último controle da página, não pelo que a pessoa usava.
   */
  const partida = useRef({ controle: null, anterior: null });
  useEffect(() => {
    if (!aviso.acao) return undefined;
    const lugares = partida.current;
    if (controleDaPagina(document.activeElement)) {
      lugares.controle = document.activeElement;
      return undefined;
    }
    // Foco em trânsito: quem o devolve faz isso em um ou dois quadros. Depois da espera, um foco novo já é a
    // pessoa andando com o Tab, e não o lugar de onde ela partiu.
    const aoFocar = (evento) => {
      if (!controleDaPagina(evento.target)) return;
      lugares.controle = evento.target;
      parar();
    };
    const parar = () => {
      clearTimeout(espera);
      document.removeEventListener("focusin", aoFocar);
    };
    const espera = setTimeout(parar, ESPERA_DO_FOCO_MS);
    document.addEventListener("focusin", aoFocar);
    return parar;
  }, [aviso.id]);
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
          onFocus=${(evento) => {
            // O X do próprio aviso não conta: ele some junto.
            if (controleDaPagina(evento.relatedTarget)) partida.current.anterior = evento.relatedTarget;
          }}
          onClick=${(evento) => {
            // detail 0: teclado ou leitor de tela. Com toque ou mouse fica valendo só o ponto de retorno da tela.
            const { controle, anterior } = partida.current;
            const deOnde = evento.detail > 0 ? null : (controle ?? anterior);
            aoDispensar(aviso.id);
            aviso.acao.aoAcionar();
            // Dois quadros: quem criou o aviso tem a vez primeiro (o "Limpar" do mapa volta para o próprio botão).
            requestAnimationFrame(() =>
              requestAnimationFrame(() => {
                if (!focoPerdido()) return;
                if (deOnde?.isConnected && !deOnde.closest("[inert]")) deOnde.focus({ preventScroll: true });
                if (focoPerdido()) focoDeReserva();
              }),
            );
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
