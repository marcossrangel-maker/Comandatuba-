/** Peças dos imóveis acompanhados que aparecem no Catálogo e em Novidades. Estilos em css/telas.css. */
import { html, useState } from "../../lib/preact-htm.js";
import { juntarValores, rotuloSinal, sinaisOrdenados } from "../../dominio/formato.js";
import { imagensExibiveis } from "../../nucleo/imagens.js";
import { Icone } from "../../ui/icones.js";
import { Imagem } from "../../ui/Imagem.js";
import { MapaVinheta } from "../../ui/MapaVinheta.js";
import { Selo } from "../../ui/Selo.js";
import { textoDasPendencias } from "./pendencias.js";

const SELOS_VISIVEIS = 2;

/** Foto que pode ser mostrada neste ambiente; sem nenhuma, a vinheta do município. */
export function Miniatura({ item }) {
  const [falhas, definirFalhas] = useState(0);
  const foto = imagensExibiveis(item.imovel ?? { capa: item.doc.capa, fotos: [item.doc.foto] })[falhas] ?? null;
  return html`<div class="catalogo-miniatura" aria-hidden="true">
    ${foto
      ? html`<${Imagem} key=${foto.chave} imagem=${foto} aoFalhar=${() => definirFalhas((n) => n + 1)} />`
      : html`<${MapaVinheta} ibge=${item.ibge} pequeno=${true} />`}
  </div>`;
}

/** Acompanhar ou deixar de acompanhar, com o mesmo coração e o mesmo nome dos cartões do Explorar. */
export function Coracao({ titulo, acompanhado, aoTocar, ...resto }) {
  return html`<button
    type="button"
    class="catalogo-coracao"
    aria-pressed=${acompanhado ? "true" : "false"}
    aria-label=${`Acompanhar ${titulo}`}
    title=${acompanhado ? "Deixar de acompanhar" : "Acompanhar"}
    onClick=${aoTocar}
    ...${resto}
  ><${Icone} nome=${acompanhado ? "coracao-cheio" : "coracao"} tamanho=${22} /></button>`;
}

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

/** A linha de pendências já diz os alertas pelo nome: com ela na tela, as etiquetas seriam repetição. */
export function alertasNaLinha(pendencias) {
  return Boolean(pendencias?.some((p) => p.tipo === "alerta"));
}

/** Linha "Sem lance máximo, checklist 0 de 23, recurso pendente". */
export function LinhaDePendencias({ pendencias, sinais }) {
  if (!pendencias?.length) return null;
  return html`<p class="acomp-pendencias" data-teste="pendencias">
    <${Icone} nome="alerta" tamanho=${16} /><span><span class="so-leitor">Pendências: </span>${textoDasPendencias(pendencias, sinais)}</span>
  </p>`;
}

/** Aviso de que a data mostrada vem de outro anúncio do mesmo imóvel. */
export function AvisoDeData({ texto }) {
  if (!texto) return null;
  return html`<p class="acomp-data" data-teste="data-divergente"><${Icone} nome="calendario" tamanho=${16} /><span>${texto}</span></p>`;
}

/** Aviso de que outro anúncio do mesmo imóvel pede um lance menor. */
export function AvisoDeLance({ texto }) {
  if (!texto) return null;
  return html`<p class="acomp-data" data-teste="lance-divergente"><${Icone} nome="cifrao" tamanho=${16} /><span>${juntarValores(texto)}</span></p>`;
}
