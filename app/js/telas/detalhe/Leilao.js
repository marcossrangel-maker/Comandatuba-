/** Leilão: situação, linha do tempo das praças, avaliação, condições, Justiça e lembrete no calendário. */
import { html } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { regrasInformativasPara, usarRegras } from "../../nucleo/regras.js";
import { ramoDe } from "../../dominio/imovel.js";
import { dataLonga, dataCurta, maiuscula, moeda, ORIGEM_INFORMADA, rotuloDaData, rotuloModalidade, rotuloStatus } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { Selo } from "../../ui/Selo.js";
import { Contagem } from "../../ui/Contagem.js";
import { faltam, justicaDe, lanceDianteDaAvaliacao, linhaDoTempo, pctDaAvaliacao, rotuloDoLance, termoDaModalidade, termoDoEvento } from "./calculos.js";
import { OutraData, OutroLance } from "./OutraData.js";
import { TalvezTermo } from "./Termos.js";
import { Secao } from "./Secao.js";
import { usarLembrete } from "./usarLembrete.js";

const TOM_STATUS = { aberto: "ok", suspenso: "atencao" };

/** "Lance mínimo" ou "Preço de venda", com a explicação quando é lance. */
export function RotuloDoLance({ imovel }) {
  return html`<${TalvezTermo} id=${imovel.modalidade === "venda_direta" ? "" : "lance_minimo"}>${rotuloDoLance(imovel)}<//>`;
}

function Praca({ item, imovel, situacao: s, agora }) {
  const proxima = item.estado === "proxima";
  const venda = imovel.modalidade === "venda_direta";
  const data = proxima ? maiuscula(dataLonga(item.iso)).replace(", às ", ", às\u00a0") : dataCurta(item.iso, { comAno: true });
  const falta = proxima ? faltam(item.iso, agora) : "";
  return html`<li class=${`detalhe-praca detalhe-praca-${item.estado}`} data-teste=${`praca-${item.estado}`}>
    <span class="detalhe-praca-marco" aria-hidden="true" />
    <div class="detalhe-praca-corpo">
      <p class="detalhe-praca-topo">
        <strong><${TalvezTermo} id=${item.termo}>${item.rotulo}<//></strong>
        ${item.estado === "passada" ? html`<span class="texto-apoio">data já passou</span>` : null}
        ${proxima ? html`<${Contagem} urgencia=${s.urgencia} />` : null}
        ${falta ? html`<span class="detalhe-praca-falta">${falta}</span>` : null}
      </p>
      ${venda && data ? html`<p class="texto-apoio">${rotuloDaData(imovel)}</p>` : null}
      <p class="detalhe-praca-data">${data || (venda ? "O anúncio não informa prazo" : "Data a confirmar")}</p>
      ${proxima ? html`<p class="texto-apoio detalhe-praca-rotulo"><${RotuloDoLance} imovel=${imovel} /></p>` : null}
      <p class="detalhe-praca-lance">
        ${item.lance === null
          ? html`<span class="detalhe-ausente">${proxima ? "Não informado" : `${rotuloDoLance(imovel)} não informado`}</span>`
          : html`<span class="detalhe-praca-valor">${moeda(item.lance)}</span>
              ${item.pct ? html`<span class="texto-apoio">${item.pct}</span>` : null}`}
      </p>
    </div>
  </li>`;
}

function Lembrete(props) {
  const { baixa, adicionar, copiar } = usarLembrete(props);
  return html`<div class="detalhe-acoes detalhe-acoes-iguais">
    ${baixa
      ? html`<${Botao} variante="secundario" icone="calendario" onClick=${adicionar} data-teste="calendario">Adicionar ao calendário<//>
          <${Botao} variante="fantasma" onClick=${copiar} data-teste="copiar-data">Copiar data e link<//>`
      : html`<${Botao} variante="secundario" icone="calendario" onClick=${copiar} data-teste="copiar-data">Copiar data e link<//>`}
  </div>`;
}

function Linha({ rotulo, valor, apoio, nome }) {
  return html`<div class="detalhe-linha" data-teste=${nome}>
    <dt>${rotulo}</dt>
    <dd>${valor}${apoio ? html`<span class="texto-apoio">${apoio}</span>` : null}</dd>
  </div>`;
}

/** Regras do catálogo próprias do ramo da Justiça em que o leilão corre (ex.: leilão trabalhista). */
function RegrasDoRamo({ imovel }) {
  const { acoes } = usarEstado();
  const { catalogo } = usarRegras();
  const ramo = ramoDe(imovel);
  const regras = ramo ? regrasInformativasPara(catalogo, imovel).filter((r) => r.ramos.includes(ramo)) : [];
  if (regras.length === 0) return null;
  return html`<ul class="detalhe-regras-do-ramo">
    ${regras.map(
      (r) => html`<li key=${r.id}>
        <button type="button" class="detalhe-regra-do-ramo" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("regra", { id: r.id, imovel: imovel.id })}
          data-teste="regra-do-ramo" data-regra=${r.id}>
          <${Icone} nome="martelo" tamanho=${22} />
          <span class="detalhe-ponto-texto">
            <span class="detalhe-ponto-titulo">${r.titulo}</span>
            ${r.em_resumo ? html`<span class="detalhe-ponto-resumo">${r.em_resumo}</span>` : null}
          </span>
          <${Icone} nome="seta-direita" tamanho=${20} classe="detalhe-seta" />
        </button>
      </li>`,
    )}
  </ul>`;
}

/** @param {{imovel: object, situacao: object, agora: number}} props */
export function Leilao({ imovel, situacao: s, agora }) {
  const itens = linhaDoTempo(imovel, agora).map((i) => ({ ...i, termo: termoDoEvento(imovel, i.praca) }));
  const temAvaliacao = typeof imovel.avaliacao === "number" && imovel.avaliacao > 0;
  const condicao = (valor) => (valor ? "Aceita, segundo o anúncio" : "Não aceita, segundo o anúncio");
  const lembrar = s.status === "aberto" && s.quando !== null;
  const venda = imovel.modalidade === "venda_direta";
  const justica = justicaDe(imovel);
  const diante = lanceDianteDaAvaliacao(imovel, s.lance);
  const titulo = imovel.modalidade === "outro" ? "Leilão" : rotuloModalidade(imovel.modalidade);

  return html`<${Secao}
    titulo=${html`<${TalvezTermo} id=${termoDaModalidade(imovel.modalidade)}>${titulo}<//>`}
    nome="leilao"
    lado=${html`<${Selo} tom=${TOM_STATUS[s.status] ?? "neutro"} data-teste="situacao">${rotuloStatus(s.status)}<//>`}
  >
    <${OutraData} imovel=${imovel} agora=${agora} nome="outra-data" />
    <${OutroLance} imovel=${imovel} agora=${agora} nome="outro-lance" />
    ${itens.length
      ? html`<ol class="detalhe-pracas">
          ${itens.map((item) => html`<${Praca} key=${item.chave} item=${item} imovel=${imovel} situacao=${s} agora=${agora} />`)}
        </ol>`
      : html`<div class="detalhe-sem-praca">
          <p class="texto-apoio"><${RotuloDoLance} imovel=${imovel} /></p>
          <p class="detalhe-praca-lance">
            ${s.lance === null
              ? html`<span class="detalhe-ausente">Não informado</span>`
              : html`<span class="detalhe-praca-valor">${moeda(s.lance)}</span>
                  <span class="texto-apoio">${pctDaAvaliacao(s.lance, imovel.avaliacao)}</span>`}
          </p>
          <p class="texto-apoio">O anúncio não informa ${venda ? "prazo" : "data"}.</p>
        </div>`}
    ${lembrar ? html`<${Lembrete} imovel=${imovel} praca=${s.praca} lance=${s.lance} agora=${agora} />` : null}
    <dl class="detalhe-linhas">
      <${Linha}
        rotulo=${html`<${Termo} id="avaliacao">Avaliação<//>`}
        valor=${temAvaliacao ? moeda(imovel.avaliacao) : html`<span class="detalhe-ausente">Não informada</span>`}
      />
      ${diante
        ? html`<${Linha} rotulo=${html`<${TalvezTermo} id=${diante.termo}>${diante.rotulo}<//>`} valor=${diante.valor} nome="desagio" />`
        : null}
      ${justica ? html`<${Linha} rotulo="Onde corre" valor=${justica} apoio=${imovel.ramo_informado ? ORIGEM_INFORMADA : ""} nome="justica" />` : null}
      ${typeof imovel.lance_atual === "number" ? html`<${Linha} rotulo="Maior lance já dado" valor=${moeda(imovel.lance_atual)} />` : null}
      ${typeof imovel.aceita_parcelamento === "boolean"
        ? html`<${Linha} rotulo="Parcelamento" valor=${condicao(imovel.aceita_parcelamento)} />`
        : null}
      ${typeof imovel.aceita_financiamento === "boolean"
        ? html`<${Linha} rotulo="Financiamento" valor=${condicao(imovel.aceita_financiamento)} />`
        : null}
    </dl>
    <${RegrasDoRamo} imovel=${imovel} />
  <//>`;
}
