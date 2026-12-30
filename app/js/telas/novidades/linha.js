/**
 * Linha compacta de um imóvel: miniatura, título, lance e data. A linha inteira leva ao detalhe.
 * Usada nas seções da tela Novidades e na folha "novidades-novos".
 */
import { html, useState } from "../../lib/preact-htm.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { imagensExibiveis } from "../../nucleo/imagens.js";
import { Imagem } from "../../ui/Imagem.js";
import { situacao } from "../../dominio/imovel.js";
import { area, dataCurta, distancia, moeda, tituloCurto } from "../../dominio/formato.js";
import { Contagem } from "../../ui/Contagem.js";
import { MapaVinheta } from "../../ui/MapaVinheta.js";
import { textoDoDesconto } from "../../ui/cartao-etiquetas.js";
import { AvisoDeData, AvisoDeLance } from "../catalogo/pecas.js";
import { outroLanceDe, prazoDe, textoDaDivergencia, textoDoOutroLance } from "../catalogo/pendencias.js";

function Miniatura({ imovel }) {
  const [falhas, definirFalhas] = useState(0);
  const foto = imagensExibiveis(imovel)[falhas] ?? null;
  return html`<div class="novidades-mini">
    ${foto
      ? html`<${Imagem} key=${foto.chave} imagem=${foto} aoFalhar=${() => definirFalhas((n) => n + 1)} />`
      : html`<${MapaVinheta} ibge=${imovel.ibge} pequeno=${true} />`}
  </div>`;
}

/**
 * @param {object} props
 * @param {object} props.imovel registro completo
 * @param {number} props.agora
 * @param {any} [props.extra] conteúdo abaixo dos dados (etapa, alertas, pendências...)
 */
export function LinhaImovel({ imovel, agora, extra }) {
  const s = situacao(imovel, agora);
  const meta = [area(imovel.area_ha), distancia(imovel.dist_capital_km)].filter(Boolean).join(" · ");
  const desconto = textoDoDesconto(s.desagio);
  const semData = s.praca ? "Data a confirmar" : "Sem data marcada";
  const prazo = prazoDe(imovel, s, agora);
  const quando = prazo.iso ? dataCurta(prazo.iso) : s.status === "aberto" ? semData : "";
  return html`<li class="novidades-linha" data-teste="linha-imovel" data-id=${imovel.id}>
    <${Miniatura} imovel=${imovel} />
    <div class="novidades-linha-texto">
      <h3 class="novidades-linha-titulo">
        <a href=${hrefDe("imovel", imovel.id)}>${tituloCurto(imovel)}</a>
      </h3>
      ${meta ? html`<p class="novidades-linha-meta">${meta}</p>` : null}
      <p class="novidades-linha-valor">
        ${s.lance !== null ? html`<strong>${moeda(s.lance, { compacto: true })}</strong>` : html`<span>Valor não informado</span>`}
        ${desconto
          ? html`<span class=${s.desagio > 0 ? "novidades-desagio" : undefined}>${desconto.curto}<span class="so-leitor"> da avaliação</span></span>`
          : null}
      </p>
      <p class="novidades-linha-data">
        ${quando ? html`<span>${quando}</span>` : null}
        <${Contagem} urgencia=${prazo.urgencia} />
      </p>
      <${AvisoDeData} texto=${textoDaDivergencia(prazo, s.quando === null ? null : s.praca.data)} />
      <${AvisoDeLance} texto=${textoDoOutroLance(outroLanceDe(imovel, s, agora))} />
      ${extra}
    </div>
  </li>`;
}
