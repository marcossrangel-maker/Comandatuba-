/**
 * "Meu acompanhamento": etapa, lance máximo, checklist, anotações e calendário de um imóvel do catálogo.
 * Cada linha abre a folha do Catálogo na parte certa. Sem acompanhar, o painel não aparece.
 */
import { html } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { dataCurta, moeda, nomeDoLimite, rotuloEtapa } from "../../dominio/formato.js";
import { datasDivergentes } from "../../ui/cartao-etiquetas.js";
import { Icone } from "../../ui/icones.js";
import { usarId } from "../../ui/util.js";
import { usarItens } from "../catalogo/usarItens.js";
import { eventoDoPrazo } from "./calculos.js";
import { usarLembrete } from "./usarLembrete.js";

const primeiraLinha = (notas) => (typeof notas === "string" ? notas.split("\n").map((l) => l.trim()).find(Boolean) ?? "" : "");

function Linha({ rotulo, valor, apoio, vazio, icone = "seta-direita", ...resto }) {
  return html`<li>
    <button type="button" class="detalhe-painel-linha" ...${resto}>
      <span class="detalhe-painel-texto">
        <span class="detalhe-painel-rotulo">${rotulo}</span>
        <span class=${vazio ? "detalhe-painel-valor detalhe-painel-vazio" : "detalhe-painel-valor"}>${valor}</span>
        ${apoio ? html`<span class="detalhe-painel-apoio">${apoio}</span>` : null}
      </span>
      <${Icone} nome=${icone} tamanho=${20} classe="detalhe-seta" />
    </button>
  </li>`;
}

function Calendario({ imovel, situacao: s, prazo, agora }) {
  const { baixa, adicionar, copiar } = usarLembrete({ imovel, ...eventoDoPrazo(s, prazo), agora });
  return html`<${Linha}
    rotulo="Calendário"
    valor=${`${baixa ? "Adicionar" : "Copiar"} ${dataCurta(prazo.iso)}`}
    apoio=${prazo.divergente ? datasDivergentes(prazo, s.praca?.data).texto : ""}
    icone=${baixa ? "calendario" : "copiar"}
    onClick=${baixa ? adicionar : copiar}
    data-teste="painel-calendario"
  />`;
}

/** @param {{imovel: object, situacao: object, prazo: object, agora: number}} props prazo: prazoDe() */
export function Painel({ imovel, situacao: s, prazo, agora }) {
  const { acoes } = usarEstado();
  const { itens } = usarItens();
  const titulo = usarId("detalhe-painel");
  const item = itens.find((i) => i.id === imovel.id);
  if (!item) return null;
  const abrir = (foco) => () => acoes.abrirFolha("catalogo-item", { id: imovel.id, foco });
  const { feitos, total } = item.checklist;
  const notas = primeiraLinha(item.doc.notas);
  const comData = s.status === "aberto" && prazo.quando !== null;

  return html`<section class="detalhe-painel" aria-labelledby=${titulo} data-teste="acompanhamento">
    <h2 class="detalhe-painel-titulo" id=${titulo}>Meu acompanhamento</h2>
    <ul>
      <${Linha} rotulo="Etapa" valor=${rotuloEtapa(item.etapa)} aria-haspopup="dialog" onClick=${abrir("etapa")} data-teste="painel-etapa" />
      <${Linha}
        rotulo=${nomeDoLimite(imovel).rotulo}
        valor=${item.lanceMax === null ? "Definir" : moeda(item.lanceMax)}
        vazio=${item.lanceMax === null}
        aria-haspopup="dialog"
        onClick=${abrir("lance")}
        data-teste="painel-lance"
      />
      <${Linha}
        rotulo="Checklist e anotações"
        valor=${total ? `${feitos} de ${total} conferidos` : `${feitos} ${feitos === 1 ? "conferido" : "conferidos"}`}
        apoio=${notas || "Sem anotações"}
        aria-haspopup="dialog"
        onClick=${abrir("checklist")}
        data-teste="painel-checklist"
      />
      ${comData ? html`<${Calendario} imovel=${imovel} situacao=${s} prazo=${prazo} agora=${agora} />` : null}
    </ul>
  </section>`;
}
