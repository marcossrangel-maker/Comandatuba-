/** Checklist antes do lance: as marcações ficam em catalogo/<id>.checklist e não mudam a análise. */
import { html, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { colecao } from "../../nucleo/armazenamento.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { Botao, BotaoIcone } from "../../ui/Botao.js";
import { Marcacao } from "../../ui/Interruptor.js";
import { Icone } from "../../ui/icones.js";
import { Selo } from "../../ui/Selo.js";
import { classes, usarId } from "../../ui/util.js";
import { itensDoChecklist as itensParaOLance, progresso } from "../catalogo/agenda.js";
import { usarRegras } from "../../nucleo/regras.js";
import { TextoComPendencias } from "./Partes.js";
import { ehTexto, itensDoChecklist } from "./analise.js";

function Item({ item, podeMarcar, aoMarcar }) {
  const [aberto, definir] = useState(false);
  const id = usarId("item-checklist");
  const link = atributosLinkExterno(item.url);
  const temDetalhe = ehTexto(item.onde) || ehTexto(item.por_que) || link;
  return html`<li class=${classes("dd-item", !item.aplicavel && "dd-item-fora")} data-teste="item-checklist" data-item=${item.id}>
    <div class="dd-item-linha">
      ${podeMarcar && item.aplicavel
        ? html`<${Marcacao} rotulo=${item.titulo} marcado=${item.marcado} aoMudar=${(v) => aoMarcar(item.id, v)} data-teste="marcar-item" />`
        : html`<p class="dd-item-titulo">${item.titulo}</p>`}
      ${temDetalhe
        ? html`<${BotaoIcone} icone="seta-baixo" tamanho=${20} rotulo=${`Onde e por quê: ${item.titulo}`} aria-expanded=${aberto ? "true" : "false"}
            aria-controls=${id} classe="dd-item-mais" onClick=${() => definir(!aberto)} data-teste="detalhe-item" />`
        : null}
    </div>
    ${item.apontado ? html`<p class="dd-item-selo"><${Selo} tom=${item.apontado.tom}>${item.apontado.rotulo}<//></p>` : null}
    ${ehTexto(item.nota) ? html`<p class="dd-item-nota"><${TextoComPendencias} texto=${item.nota} /></p>` : null}
    <div id=${id} class="dd-item-detalhe" hidden=${!aberto}>
      ${aberto
        ? html`${ehTexto(item.por_que) ? html`<p>${item.por_que}</p>` : null}
            ${ehTexto(item.onde) ? html`<p><strong>Onde:</strong> <${TextoComPendencias} texto=${item.onde} /></p>` : null}
            ${link
              ? html`<p class="dd-item-link">
                  <a class="ref-link" ...${link}>Abrir a consulta<${Icone} nome="link-externo" tamanho=${16} /></a>
                  ${item.url_confirmada === false ? html`<span class="dd-item-aviso">Endereço não conferido.</span>` : null}
                </p>`
              : null}`
        : null}
    </div>
  </li>`;
}

/** Itens do catálogo para o ramo da Justiça do imóvel, com o que a análise apontou. É a mesma lista do Catálogo. */
export function Checklist({ id, checklist, imovel }) {
  const { catalogo, acoes } = usarEstado();
  const doCatalogo = catalogo.get(id);
  const { catalogo: regras } = usarRegras();
  // Imóvel que saiu dos dados: vale o resumo guardado. Sem modalidade conhecida, só o que a análise trouxe.
  const referencia = imovel ?? doCatalogo?.resumo;
  const daLista = regras && referencia?.modalidade ? itensParaOLance(regras, referencia, { checklist }) : checklist;
  const itens = itensDoChecklist(daLista, doCatalogo?.checklist);
  if (itens.length === 0) return html`<p class="dd-ausente">A análise não trouxe itens de conferência.</p>`;
  const { feitos, total } = progresso(itens, doCatalogo?.checklist);

  const marcar = (item, valor) => {
    // Lê a versão mais recente: dois toques seguidos não podem perder a primeira marcação.
    const atual = colecao("catalogo").atual().find((d) => d.id === (doCatalogo?.gravado_como ?? id))?.checklist;
    acoes.atualizarCatalogo(id, { checklist: { ...(atual && typeof atual === "object" ? atual : {}), [item]: valor } });
  };
  const acompanhar = () => {
    if (!catalogo.has(id) && imovel) {
      acoes.alternarCatalogo(imovel);
      acoes.avisar("Imóvel acompanhado. Agora você pode marcar os itens.", { tom: "ok" });
    }
  };

  return html`${doCatalogo
      ? html`<div class="dd-progresso">
          <p data-teste="progresso-checklist" role="status">${feitos} de ${total} conferidos por você</p>
          <progress max=${total} value=${feitos} aria-label="Itens conferidos" />
        </div>`
      : html`<div class="dd-acompanhar" data-teste="checklist-sem-catalogo">
          <p>${imovel ? "Para marcar os itens, acompanhe o imóvel primeiro." : "Este imóvel não está mais nos dados nem no seu catálogo: a lista fica só para consulta."}</p>
          ${imovel ? html`<${Botao} tamanho="pequeno" icone="coracao" onClick=${acompanhar} data-teste="acompanhar">Acompanhar imóvel<//>` : null}
        </div>`}
    <ul class="dd-checklist">
      ${itens.map((item) => html`<${Item} key=${item.id} item=${item} podeMarcar=${Boolean(doCatalogo)} aoMarcar=${marcar} />`)}
    </ul>
    ${doCatalogo ? html`<p class="dd-rodape">Suas marcações ficam no catálogo e não mudam a análise.</p>` : null}`;
}
