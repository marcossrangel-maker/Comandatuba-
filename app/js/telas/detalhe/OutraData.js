/** Avisos de que outro anúncio do mesmo imóvel traz uma data anterior ou um lance mínimo menor que os da tela. */
import { html } from "../../lib/preact-htm.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { Icone } from "../../ui/icones.js";
import { outraDataDe, outroLanceDe, rotuloDoLance } from "./calculos.js";

function Aviso({ url, nome, children }) {
  const link = atributosLinkExterno(url);
  return html`<div class="detalhe-outra-data" data-teste=${nome}>
    <${Icone} nome="alerta" tamanho=${22} />
    <div>
      <p>${children}</p>
      ${link
        ? html`<a class="detalhe-outra-data-link" ...${link}>Abrir o outro anúncio<${Icone} nome="link-externo" tamanho=${18} /><span class="so-leitor"> (abre em outra janela)</span></a>`
        : null}
    </div>
  </div>`;
}

/** @param {{imovel: object, agora: number, nome: string}} props nome: vira o data-teste */
export function OutraData({ imovel, agora, nome }) {
  const outra = outraDataDe(imovel, agora);
  if (!outra) return null;
  return html`<${Aviso} url=${outra.url} nome=${nome}>
    Outro anúncio deste imóvel indica leilão em <strong>${outra.quando}</strong> (${outra.site}), antes da data mostrada aqui. Confira no
    site do leiloeiro.
  <//>`;
}

/** @param {{imovel: object, agora: number, nome: string}} props nome: vira o data-teste */
export function OutroLance({ imovel, agora, nome }) {
  const outro = outroLanceDe(imovel, agora);
  if (!outro) return null;
  return html`<${Aviso} url=${outro.url} nome=${nome}>
    Outro anúncio deste imóvel tem ${rotuloDoLance(imovel).toLowerCase()} menor: <strong>${outro.valor}</strong> (${outro.site}). Confira no
    site do leiloeiro.
  <//>`;
}
