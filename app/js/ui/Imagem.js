/**
 * Uma imagem de imóvel (item de nucleo/imagens.imagensExibiveis): foto comum, em <img>, ou peça de uma
 * folha de capas, recortada em SVG. O recorte preenche o espaço como `object-fit: cover`, em qualquer
 * proporção, sem mostrar as peças vizinhas.
 */
import { html } from "../lib/preact-htm.js";
import { recorteDaPeca } from "../nucleo/imagens.js";

/**
 * @param {object} props
 * @param {import("../nucleo/imagens.js").ImagemDeImovel} props.imagem
 * @param {string} [props.classe]
 * @param {string} [props.alt] vazio quando a imagem é só decorativa
 * @param {boolean} [props.preguicosa] carrega só quando chega perto da tela (padrão true)
 * @param {() => void} [props.aoFalhar]
 */
export function Imagem({ imagem, classe = "", alt = "", preguicosa = true, aoFalhar, ...resto }) {
  if (imagem.peca) {
    const recorte = recorteDaPeca(imagem.peca);
    return html`<svg
      class=${`${classe} imagem-peca`.trim()}
      viewBox=${recorte.viewBox}
      preserveAspectRatio="xMidYMid slice"
      role=${alt ? "img" : undefined}
      aria-label=${alt || undefined}
      aria-hidden=${alt ? undefined : "true"}
      focusable="false"
      ...${resto}
    >
      <image href=${imagem.url} x="0" y="0" width=${recorte.larguraDaFolha} height=${recorte.alturaDaFolha} onError=${aoFalhar} />
    </svg>`;
  }
  return html`<img
    class=${classe || undefined}
    src=${imagem.url}
    alt=${alt}
    loading=${preguicosa ? "lazy" : "eager"}
    decoding="async"
    referrerpolicy="no-referrer"
    onError=${aoFalhar}
    ...${resto}
  />`;
}
