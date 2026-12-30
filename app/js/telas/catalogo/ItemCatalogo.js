/**
 * Item da lista do Catálogo. O corpo leva ao imóvel; "Meu máximo", a etapa e "Checklist e anotações" abrem a
 * folha do item já na parte certa. O coração deixa de acompanhar. Os pontos de atenção e as pendências ficam à
 * vista no próprio cartão, a não ser que o bloco "Precisa de decisão", logo acima, já os diga (`noBloco`).
 */
import { html } from "../../lib/preact-htm.js";
import { area, moeda, rotuloEtapa, rotuloModalidade } from "../../dominio/formato.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { semaforoInfo } from "../../nucleo/dd.js";
import { Contagem } from "../../ui/Contagem.js";
import { Icone } from "../../ui/icones.js";
import { Selo } from "../../ui/Selo.js";
import { classes } from "../../ui/util.js";
import { textoDaData, textoDaDd, textoDaOrigem, textoDaOutraData, textoDoLanceMenor } from "./agenda.js";
import { alertasNaLinha, AvisoDeData, AvisoDeLance, Coracao, LinhaDePendencias, Miniatura, SelosDeAlerta } from "./pecas.js";

export function SeloDd({ dd, ...resto }) {
  const texto = textoDaDd(dd);
  if (!texto) return null;
  const info = dd.situacao === "concluida" && dd.semaforo ? semaforoInfo(dd.semaforo) : null;
  const tom = info ? info.tom : dd.situacao === "erro" ? "atencao" : "contorno";
  const icone = info ? info.icone : dd.situacao === "erro" ? "alerta" : dd.situacao === "concluida" ? "check" : "relogio";
  return html`<${Selo} tom=${tom} icone=${icone} ...${resto}>Análise do imóvel: ${texto.toLowerCase()}<//>`;
}

/** Tira o imóvel do catálogo (o aviso traz "Desfazer") e leva o foco ao cartão vizinho, para o teclado não se perder. */
function deixarDeAcompanhar(evento, id, acoes) {
  const li = evento.currentTarget.closest("li");
  const vizinho = li?.nextElementSibling ?? li?.previousElementSibling;
  acoes.alternarCatalogo({ id });
  const alvo = vizinho?.querySelector(".catalogo-coracao") ?? document.getElementById("principal");
  alvo?.focus({ preventScroll: true });
}

export function ItemCatalogo({ item, acoes, noBloco = false }) {
  const { id, sit, modalidade, lanceMax, checklist } = item;
  const aberto = sit.status === "aberto";
  const data = textoDaData(item);
  const origem = textoDaOrigem(item);
  const abaixo = aberto && lanceMax !== null && sit.lance !== null && lanceMax < sit.lance;
  const meta = [
    area(item.areaHa),
    modalidade && modalidade !== "outro" ? rotuloModalidade(modalidade, { curto: true }) : "",
  ].filter(Boolean);
  const abrir = (foco) => () => acoes.abrirFolha("catalogo-item", { id, foco });

  return html`<li class=${classes("catalogo-item", !aberto && "catalogo-item-encerrado")} data-teste="catalogo-item" data-id=${id}>
    <${Coracao} titulo=${item.titulo} acompanhado aoTocar=${(e) => deixarDeAcompanhar(e, id, acoes)} data-teste="catalogo-coracao" />
    <div class="catalogo-item-principal">
      <div class="catalogo-item-corpo">
        <${Miniatura} item=${item} />
        <div class="catalogo-item-texto">
          <h3 class="catalogo-item-titulo">
            <a class="catalogo-item-link" href=${hrefDe("imovel", id)} data-teste="catalogo-link">${item.titulo}</a>
          </h3>
          ${meta.length ? html`<p class="catalogo-item-meta">${meta.join(" · ")}</p>` : null}
          <p class="catalogo-item-data">
            ${data ? html`<span>${data}</span>` : null}
            <${Contagem} urgencia=${item.prazo.urgencia} />
          </p>
          ${noBloco || alertasNaLinha(item.pendencias) ? null : html`<${SelosDeAlerta} sinais=${item.sinais} />`}
        </div>
      </div>
      <${AvisoDeData} texto=${textoDaOutraData(item)} />
      <${AvisoDeLance} texto=${textoDoLanceMenor(item)} />
      ${origem
        ? html`<p class="catalogo-item-origem" data-teste="catalogo-origem"><${Icone} nome="info" tamanho=${16} /><span>${origem}</span></p>`
        : null}
    </div>
    <div class="catalogo-item-lateral">
      <div class="catalogo-item-valores">
        <p class="catalogo-valor">
          <span class="catalogo-valor-rotulo">${modalidade === "venda_direta" ? "Preço de venda" : "Lance mínimo"}</span>
          <strong class="catalogo-valor-numero">${moeda(sit.lance, { compacto: true }) || "Não informado"}</strong>
        </p>
        <button type="button" class="catalogo-valor catalogo-valor-botao" aria-haspopup="dialog" onClick=${abrir("lance")} data-teste="catalogo-maximo">
          <span class="catalogo-valor-rotulo">Meu máximo</span>
          <span class=${classes("catalogo-valor-numero", lanceMax === null && "catalogo-valor-definir")}>
            ${moeda(lanceMax, { compacto: true }) || "Definir"}
          </span>
          ${abaixo ? html`<span class="catalogo-valor-alerta">Abaixo do mínimo</span>` : null}
        </button>
      </div>
      ${item.dd.situacao !== "sem_pedido"
        ? html`<p class="catalogo-item-dd"><${SeloDd} dd=${item.dd} data-teste="catalogo-dd" /></p>`
        : null}
      ${noBloco ? null : html`<${LinhaDePendencias} pendencias=${item.pendencias} sinais=${item.sinais} />`}
    </div>
    <div class="catalogo-item-pe">
      <button type="button" class="catalogo-pe-botao" aria-haspopup="dialog" onClick=${abrir("etapa")} data-teste="catalogo-etapa">
        <span class="so-leitor">Etapa: </span><span>${rotuloEtapa(item.etapa)}</span><${Icone} nome="seta-baixo" tamanho=${18} />
      </button>
      <button type="button" class="catalogo-pe-botao" aria-haspopup="dialog" onClick=${abrir("checklist")} data-teste="catalogo-checklist">
        <span>Checklist e anotações <span class="catalogo-pe-numero">${checklist.total === null ? checklist.feitos : `${checklist.feitos}/${checklist.total}`}</span></span>
        <${Icone} nome="seta-direita" tamanho=${18} />
      </button>
    </div>
  </li>`;
}
