/** Avisos sobre outro anúncio do mesmo imóvel: a data mostrada vem dele, ou ele tem lance mínimo menor. */
import { html } from "../../lib/preact-htm.js";
import { textoDaContagem } from "../../ui/Contagem.js";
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

/**
 * A data mostrada é de outro anúncio: diz qual é, de onde vem e o que este anúncio marca.
 * @param {{imovel: object, prazo: object, agora: number, nome: string}} props prazo: prazoDe(); nome: vira o data-teste
 */
export function OutraData({ imovel, prazo, agora, nome }) {
  const outra = prazo.divergente ? outraDataDe(imovel, agora) : null;
  if (!outra) return null;
  const falta = textoDaContagem(prazo.urgencia);
  return html`<${Aviso} url=${outra.url} nome=${nome}>
    Outro anúncio deste imóvel (${outra.site}) marca o leilão para <strong>${outra.quando}${falta ? ` (${falta})` : ""}</strong>. ${outra.aqui
      ? `Este anúncio marca ${outra.aqui}. `
      : ""}Confirme qual data vale no site do leiloeiro.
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
