/** Fatos do imóvel em grade de 2 colunas. O que o anúncio não traz aparece como não informado. */
import { html } from "../../lib/preact-htm.js";
import { areaConstruida, moeda, numero } from "../../dominio/formato.js";
import { classes } from "../../ui/util.js";
import { areaDoAnuncioAcrescenta, equivalentesDeArea, rotuloDoLance } from "./calculos.js";
import { Secao } from "./Secao.js";

function Fato({ rotulo, valor, apoio, vazio = "Não informado", largo, numeral }) {
  return html`<div class=${classes("detalhe-fato", largo && "detalhe-fato-largo")}>
    <dt>${rotulo}</dt>
    <dd class=${classes("detalhe-fato-valor", !valor && "detalhe-ausente", numeral && "detalhe-numeral")}>${valor || vazio}</dd>
    ${[].concat(apoio || []).map((texto) => html`<dd class="detalhe-fato-apoio" key=${texto}>${texto}</dd>`)}
  </div>`;
}

const OCUPACAO = { ocupado: "Ocupado", desocupado: "Desocupado" };

/** @param {{imovel: object, situacao: object}} props */
export function Fatos({ imovel, situacao: s }) {
  const area = equivalentesDeArea(imovel.area_ha);
  const noAnuncio = areaDoAnuncioAcrescenta(imovel.area_texto, imovel.area_ha) ? `No anúncio: ${imovel.area_texto}` : "";
  const ocupacao = OCUPACAO[imovel.ocupacao];
  const lugar = [imovel.endereco, imovel.bairro].filter(Boolean).join(", ");
  const cadastros = [
    ["CAR", imovel.car],
    ["CCIR", imovel.ccir],
    ["CIB (NIRF)", imovel.cib],
  ].filter(([, valor]) => valor);

  return html`<${Secao} titulo="O imóvel" nome="fatos">
    <dl class="detalhe-fatos">
      <${Fato}
        rotulo="Área"
        valor=${area?.valor}
        apoio=${[area?.apoio, noAnuncio].filter(Boolean)}
        vazio="Não informada"
      />
      <${Fato} rotulo="Área construída" valor=${areaConstruida(imovel.area_construida_m2)} vazio="Não informada" />
      <${Fato}
        rotulo="Preço por hectare"
        valor=${s.precoHa === null ? "" : `R$ ${numero(Math.round(s.precoHa), 0)}`}
        apoio=${s.precoHa === null
          ? ""
          : imovel.area_ha < 1
            ? `${moeda(s.precoHa / 10000)} por m²`
            : `Pelo ${rotuloDoLance(imovel).toLowerCase()}`}
        vazio="Sem dados para calcular"
      />
      <${Fato} rotulo="Ocupação" valor=${ocupacao} apoio=${ocupacao ? "Segundo o anúncio" : ""} vazio="Não informada" />
      <${Fato} rotulo="Matrícula" valor=${imovel.matricula} vazio="Não informada" />
      <${Fato} rotulo="Cartório" valor=${imovel.cartorio} />
      <${Fato} rotulo="Comitente ou origem" valor=${imovel.origem} />
      <${Fato} rotulo="Leiloeiro" valor=${imovel.leiloeiro} />
      ${imovel.processo || imovel.modalidade === "judicial"
        ? html`<${Fato} rotulo="Processo" valor=${imovel.processo} largo numeral />`
        : null}
      ${lugar ? html`<${Fato} rotulo="Localização no anúncio" valor=${lugar} largo />` : null}
      ${cadastros.map(([rotulo, valor]) => html`<${Fato} key=${rotulo} rotulo=${rotulo} valor=${valor} largo numeral />`)}
    </dl>
  <//>`;
}
