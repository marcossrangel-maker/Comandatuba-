/** Barra fixa com lance, contagem e botão principal, e a folha que muda a etapa do catálogo. */
import { html, useRef } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { ETAPAS, dataCurta, dataNumerica, moeda, rotuloEtapa, tituloCurto } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Contagem } from "../../ui/Contagem.js";
import { Folha } from "../../ui/Folha.js";
import { Icone } from "../../ui/icones.js";
import { rotuloDoLance } from "./calculos.js";
import { alternarAcompanhamento } from "./custos-guardados.js";
import { aoTeclarNoGrupo } from "./opcoes.js";

/** "31/12", para caber na barra. */
const diaEMes = (iso) => dataNumerica(iso).slice(0, 5);

/** @param {{imovel: object, situacao: object, prazo: object}} props prazo: prazoDe(), a data que a tela inteira conta */
export function Barra({ imovel, situacao: s, prazo }) {
  const estado = usarEstado();
  const { catalogo, acoes } = estado;
  const item = catalogo.get(imovel.id);
  const quando = s.status === "aberto" && prazo.quando !== null ? dataCurta(prazo.iso) : "";
  return html`<div class="detalhe-barra" role="region" aria-label="Lance e acompanhamento" data-teste="barra">
    <div class="detalhe-barra-lance">
      <p class="detalhe-barra-rotulo"><span>${rotuloDoLance(imovel)}</span><${Contagem} urgencia=${prazo.urgencia} /></p>
      ${s.lance === null
        ? html`<p class="detalhe-ausente">Não informado</p>`
        : html`<p class="detalhe-barra-valor">${moeda(s.lance)}</p>`}
      ${quando ? html`<p class="detalhe-barra-data">${quando}</p>` : null}
      ${prazo.divergente
        ? html`<p class="detalhe-barra-outra" data-teste="barra-outra-data">${diaEMes(prazo.iso)} em outro anúncio${s.quando === null ? "" : `, ${diaEMes(s.praca.data)} neste`}</p>`
        : null}
    </div>
    ${item
      ? html`<${Botao}
          variante="secundario"
          classe="detalhe-barra-etapa"
          aria-haspopup="dialog"
          onClick=${() => acoes.abrirFolha("etapa", { id: imovel.id })}
          data-teste="etapa-atual"
        >
          <span class="detalhe-barra-etapa-texto"><span class="detalhe-barra-etapa-rotulo">Etapa: </span>${rotuloEtapa(item.etapa)}</span
          ><span class="so-leitor"> (mudar)</span><${Icone} nome="seta-baixo" tamanho=${18} />
        <//>`
      : html`<${Botao} onClick=${() => alternarAcompanhamento(estado, imovel)} data-teste="acompanhar">Acompanhar<//>`}
  </div>`;
}

/** Folha "etapa": `dados = {id}`. Escolher grava na hora e fecha. */
export function FolhaEtapa({ dados, aoFechar, inerte }) {
  const { catalogo, dados: publicados, acoes } = usarEstado();
  const grupo = useRef(null);
  const id = dados?.id;
  const item = catalogo.get(id);
  const imovel = publicados.porId.get(id);
  const nome = imovel ? tituloCurto(imovel) : item?.resumo?.titulo ?? "";
  const atual = item ? (ETAPAS.includes(item.etapa) ? item.etapa : "interesse") : null;

  const escolher = (etapa) => {
    if (etapa !== atual) {
      acoes.atualizarCatalogo(id, { etapa });
      acoes.avisar(`Etapa: ${rotuloEtapa(etapa)}`, { tom: "ok" });
    }
    aoFechar();
  };

  return html`<${Folha}
    titulo="Etapa"
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-etapa"
    rodape=${item
      ? html`<${Botao}
          variante="perigo"
          largo
          onClick=${() => {
            acoes.alternarCatalogo({ id });
            aoFechar();
          }}
          data-teste="deixar-de-acompanhar"
        >
          Deixar de acompanhar
        <//>`
      : null}
  >
    ${item
      ? html`${nome ? html`<p class="texto-apoio">${nome}</p>` : null}
          <div class="detalhe-etapas" role="radiogroup" aria-label="Etapa" ref=${grupo} onKeyDown=${(e) => aoTeclarNoGrupo(e, grupo.current)}>
            ${ETAPAS.map(
              (etapa) => html`<button
                type="button"
                key=${etapa}
                role="radio"
                class="detalhe-etapa"
                aria-checked=${etapa === atual ? "true" : "false"}
                onClick=${() => escolher(etapa)}
                data-teste=${`etapa-${etapa}`}
              >
                <span>${rotuloEtapa(etapa)}</span><${Icone} nome="check" tamanho=${22} />
              </button>`,
            )}
          </div>`
      : html`<p>Este imóvel não está mais no seu catálogo.</p>`}
  <//>`;
}
