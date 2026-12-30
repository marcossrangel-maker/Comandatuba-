/** Aviso de que outro anúncio do mesmo imóvel traz uma data anterior à mostrada na tela. */
import { html } from "../../lib/preact-htm.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { Icone } from "../../ui/icones.js";
import { outraDataDe } from "./calculos.js";

/** @param {{imovel: object, agora: number, nome: string}} props nome: vira o data-teste */
export function OutraData({ imovel, agora, nome }) {
  const outra = outraDataDe(imovel, agora);
  if (!outra) return null;
  const link = atributosLinkExterno(outra.url);
  return html`<div class="detalhe-outra-data" data-teste=${nome}>
    <${Icone} nome="alerta" tamanho=${22} />
    <div>
      <p>
        Outro anúncio deste imóvel indica leilão em <strong>${outra.quando}</strong> (${outra.site}), antes da data mostrada aqui. Confira no
        site do leiloeiro.
      </p>
      ${link
        ? html`<a class="detalhe-outra-data-link" ...${link}>Abrir o outro anúncio<${Icone} nome="link-externo" tamanho=${18} /><span class="so-leitor"> (abre em outra janela)</span></a>`
        : null}
    </div>
  </div>`;
}
