/** Fatos do imóvel em grade de 2 colunas. O que o anúncio não traz aparece como não informado. */
import { html } from "../../lib/preact-htm.js";
import { precoPorArea } from "../../dominio/formato.js";
import { classes } from "../../ui/util.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import {
  areaDoAnuncioAcrescenta,
  construcaoDe,
  equivalentesDeArea,
  faltamNoAnuncio,
  nomeDoCartorio,
  ondeProcurarOQueFalta,
  rotuloDaMatricula,
  rotuloDoLance,
  trechoDaConstrucao,
} from "./calculos.js";
import { NomesExplicados } from "./Termos.js";
import { Secao } from "./Secao.js";

/** `fim`: resto da frase, mais leve que o valor ("Sem construção" + ", segundo o anúncio"). */
function Fato({ rotulo, valor, fim, apoio, trecho, vazio = "Não informado", largo, numeral, nome }) {
  return html`<div class=${classes("detalhe-fato", largo && "detalhe-fato-largo")} data-teste=${nome ? `fato-${nome}` : undefined}>
    <dt>${rotulo}</dt>
    <dd class=${classes("detalhe-fato-valor", !valor && "detalhe-ausente", numeral && "detalhe-numeral")}>
      ${valor || vazio}${valor && fim ? html`<span class="detalhe-fato-fim">${fim}</span>` : null}
    </dd>
    ${[].concat(apoio || []).map((texto) => html`<dd class="detalhe-fato-apoio" key=${texto}>${texto}</dd>`)}
    ${trecho ? html`<dd class="detalhe-ponto-origem" data-teste=${nome ? `trecho-${nome}` : undefined}>${trecho}</dd>` : null}
  </div>`;
}

const OCUPACAO = { ocupado: "Ocupado", desocupado: "Desocupado" };

/** Linha neutra com o que não veio no anúncio e onde procurar. */
function FaltamNoAnuncio({ imovel }) {
  const itens = faltamNoAnuncio(imovel);
  if (itens.length === 0) return null;
  const verbo = itens.length === 1 ? "Falta" : "Faltam";
  const onde = ondeProcurarOQueFalta(imovel);
  return html`<p class="detalhe-faltam" data-teste="faltam-no-anuncio">
    <${Icone} nome="info" tamanho=${20} />
    <span><strong>${verbo} no anúncio:</strong> <${NomesExplicados} itens=${itens} />. Procure ${onde} antes de decidir.</span>
  </p>`;
}

/** @param {{imovel: object, situacao: object}} props */
export function Fatos({ imovel, situacao: s }) {
  const area = equivalentesDeArea(imovel.area_ha);
  const noAnuncio = areaDoAnuncioAcrescenta(imovel.area_texto, imovel.area_ha) ? `No anúncio: ${imovel.area_texto}` : "";
  const construcao = construcaoDe(imovel);
  const trecho = trechoDaConstrucao(imovel);
  const preco = precoPorArea(s.lance, imovel.area_ha);
  const matricula = rotuloDaMatricula(imovel.matricula);
  const ocupacao = OCUPACAO[imovel.ocupacao];
  const lugar = [imovel.endereco, imovel.bairro].filter(Boolean).join(", ");
  const cadastros = [
    ["car", "CAR", imovel.car],
    ["ccir", "CCIR", imovel.ccir],
    ["cib", "CIB (NIRF)", imovel.cib],
  ].filter(([, , valor]) => valor);

  // Com o trecho do anúncio, o fato ocupa a largura toda e desce uma posição, para não deixar buraco ao lado da área.
  const blocoDaCasa = html`<${Fato} rotulo=${construcao.rotulo} valor=${construcao.valor} fim=${construcao.apoio} trecho=${trecho} largo=${Boolean(trecho)}
    vazio="Não informada" nome="construcao" />`;

  return html`<${Secao} titulo="O imóvel" nome="fatos">
    <dl class="detalhe-fatos">
      <${Fato}
        rotulo="Área"
        valor=${area?.valor}
        apoio=${[area?.apoio, noAnuncio].filter(Boolean)}
        vazio="Não informada"
        nome="area"
      />
      ${trecho ? null : blocoDaCasa}
      <${Fato}
        rotulo="Preço por área"
        valor=${preco?.texto}
        apoio=${preco ? `Pelo ${rotuloDoLance(imovel).toLowerCase()}` : ""}
        vazio="Sem dados para calcular"
        nome="preco-por-area"
      />
      ${trecho ? blocoDaCasa : null}
      <${Fato} rotulo="Ocupação" valor=${ocupacao} apoio=${ocupacao ? "Segundo o anúncio" : ""} vazio="Não informada" />
      <${Fato} rotulo=${html`<${Termo} id=${matricula === "Matrícula" ? "matricula" : "cnm"}>${matricula}<//>`} valor=${imovel.matricula} vazio="Não informada" nome="matricula" />
      <${Fato} rotulo="Cartório" valor=${nomeDoCartorio(imovel.cartorio)} nome="cartorio" />
      <${Fato} rotulo=${html`<${Termo} id="comitente">Quem vende<//>`} valor=${imovel.origem} nome="quem-vende" />
      <${Fato} rotulo="Leiloeiro" valor=${imovel.leiloeiro} />
      ${imovel.processo || imovel.modalidade === "judicial"
        ? html`<${Fato}
            rotulo=${imovel.processo_informado ? "Processo informado por você" : "Processo"}
            valor=${imovel.processo || imovel.processo_informado}
            apoio=${imovel.processo_informado ? "O anúncio não traz o número." : ""}
            largo
            numeral
            nome="processo"
          />`
        : null}
      ${lugar ? html`<${Fato} rotulo="Localização no anúncio" valor=${lugar} largo />` : null}
      ${cadastros.map(
        ([termo, rotulo, valor]) => html`<${Fato} key=${termo} rotulo=${html`<${Termo} id=${termo}>${rotulo}<//>`} valor=${valor} largo numeral />`,
      )}
    </dl>
    <${FaltamNoAnuncio} imovel=${imovel} />
  <//>`;
}
