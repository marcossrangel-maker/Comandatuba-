/** Leilão: situação, linha do tempo das praças, conferência no site do leiloeiro, avaliação, condições, Justiça e lembrete no calendário. */
import { html } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { baseCurta, referenciaPorId, textoParaVenda, usarRegras } from "../../nucleo/regras.js";
import { dataLonga, dataCurta, maiuscula, moeda, ORIGEM_INFORMADA, rotuloDaData, rotuloModalidade, rotuloStatus } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { Selo } from "../../ui/Selo.js";
import { Contagem } from "../../ui/Contagem.js";
import {
  eventoDoPrazo,
  faltam,
  justicaDe,
  lanceDaPracaUnica,
  lanceDianteDaAvaliacao,
  linhaDoTempo,
  outraDataDe,
  pctDaAvaliacao,
  rotuloDoLance,
  termoDaModalidade,
  termoDoEvento,
} from "./calculos.js";
import { Oficial } from "./Oficial.js";
import { OutroLance } from "./OutraData.js";
import { TalvezTermo } from "./Termos.js";
import { repartirRegras } from "./regras-do-ramo.js";
import { Secao } from "./Secao.js";
import { usarLembrete } from "./usarLembrete.js";

const TOM_STATUS = { aberto: "ok", suspenso: "atencao" };

/** "Lance mínimo" ou "Preço de venda", com a explicação quando é lance. */
export function RotuloDoLance({ imovel }) {
  return html`<${TalvezTermo} id=${imovel.modalidade === "venda_direta" ? "" : "lance_minimo"}>${rotuloDoLance(imovel)}<//>`;
}

const porExtenso = (iso) => maiuscula(dataLonga(iso)).replace(", às ", ", às\u00a0");

/** Uma praça do anúncio. Quando a data mais próxima é de outro anúncio, a contagem fica só nela (DataMaisProxima). */
function Praca({ item, imovel, prazo, agora }) {
  const proxima = item.estado === "proxima";
  const venda = imovel.modalidade === "venda_direta";
  const data = proxima ? porExtenso(item.iso) : dataCurta(item.iso, { comAno: true });
  const conta = proxima && !prazo.divergente;
  const falta = conta ? faltam(item.iso, agora) : "";
  return html`<li class=${`detalhe-praca detalhe-praca-${item.estado}`} data-teste=${`praca-${item.estado}`}>
    <span class="detalhe-praca-marco" aria-hidden="true" />
    <div class="detalhe-praca-corpo">
      <p class="detalhe-praca-topo">
        <strong><${TalvezTermo} id=${item.termo}>${item.rotulo}<//></strong>
        ${item.estado === "passada" ? html`<span class="texto-apoio">data já passou</span>` : null}
        ${conta ? html`<${Contagem} urgencia=${prazo.urgencia} />` : null}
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

/** A data que vale para a contagem quando ela vem de outro anúncio do mesmo imóvel. */
function DataMaisProxima({ imovel, prazo, agora }) {
  const outra = prazo.divergente ? outraDataDe(imovel, agora) : null;
  if (!outra) return null;
  const falta = faltam(prazo.iso, agora);
  return html`<div class="detalhe-mais-proxima" data-teste="data-mais-proxima">
    <p class="detalhe-praca-topo">
      <strong>Data mais próxima</strong><${Contagem} urgencia=${prazo.urgencia} />
      ${falta ? html`<span class="detalhe-praca-falta">${falta}</span>` : null}
    </p>
    <p class="detalhe-praca-data">${porExtenso(prazo.iso)}</p>
    <p class="texto-apoio">Em outro anúncio deste imóvel (${outra.site}). Abaixo, o que este anúncio marca.</p>
  </div>`;
}

/** Uma data só, com lance abaixo da avaliação: o anúncio não diz qual praça é. */
function PracaUnica({ imovel, situacao: s }) {
  const { catalogo } = usarRegras();
  const pct = lanceDaPracaUnica(imovel, s);
  if (!pct) return null;
  const base = referenciaPorId(catalogo, "cpc-886");
  const link = base ? atributosLinkExterno(base.url) : null;
  return html`<div class="detalhe-no-ramo" data-teste="praca-unica">
    <p>
      O anúncio traz uma única data, com lance mínimo de ${pct}. O preço mínimo é fixado no edital: confira nele se esta é a primeira ou a
      segunda praça.
    </p>
    ${link
      ? html`<a class="ref-link" ...${link}>Base legal: ${baseCurta(base.ref)}<${Icone} nome="link-externo" tamanho=${16} /><span class="so-leitor"> (abre em outra janela)</span></a>`
      : null}
  </div>`;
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
  const regras = repartirRegras(catalogo, imovel).noQuadro;
  if (regras.length === 0) return null;
  return html`<ul class="detalhe-regras-do-ramo">
    ${regras.map((r) => {
      const resumo = textoParaVenda(r, "em_resumo", imovel).aqui.join(" ");
      const base = r.base || baseCurta(r.base_legal[0]?.ref);
      return html`<li key=${r.id}>
        <button type="button" class="detalhe-regra-do-ramo" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("regra", { id: r.id, imovel: imovel.id })}
          data-teste="regra-do-ramo" data-regra=${r.id}>
          <${Icone} nome="martelo" tamanho=${22} />
          <span class="detalhe-ponto-texto">
            <span class="detalhe-ponto-titulo">${r.titulo}</span>
            ${resumo ? html`<span class="detalhe-ponto-resumo">${resumo}</span>` : null}
            ${base ? html`<span class="detalhe-ponto-origem" data-teste="regra-do-ramo-base">Base: ${base}</span>` : null}
          </span>
          <${Icone} nome="seta-direita" tamanho=${20} classe="detalhe-seta" />
        </button>
      </li>`;
    })}
  </ul>`;
}

/** @param {{imovel: object, situacao: object, prazo: object, agora: number}} props prazo: prazoDe() */
export function Leilao({ imovel, situacao: s, prazo, agora }) {
  // Nome dado pelo site ("1º Ciclo") não leva a explicação de praça do glossário.
  const itens = linhaDoTempo(imovel, agora).map((i) => ({ ...i, termo: i.doSite ? "" : termoDoEvento(imovel, i.praca) }));
  const temAvaliacao = typeof imovel.avaliacao === "number" && imovel.avaliacao > 0;
  const condicao = (valor) => (valor ? "Aceita, segundo o anúncio" : "Não aceita, segundo o anúncio");
  const lembrar = s.status === "aberto" && prazo.quando !== null;
  const venda = imovel.modalidade === "venda_direta";
  const justica = justicaDe(imovel);
  const diante = lanceDianteDaAvaliacao(imovel, s.lance);
  const titulo = imovel.modalidade === "outro" ? "Leilão" : rotuloModalidade(imovel.modalidade);

  return html`<${Secao}
    titulo=${html`<${TalvezTermo} id=${termoDaModalidade(imovel.modalidade)}>${titulo}<//>`}
    nome="leilao"
    lado=${html`<${Selo} tom=${TOM_STATUS[s.status] ?? "neutro"} data-teste="situacao">${rotuloStatus(s.status)}<//>`}
  >
    <${DataMaisProxima} imovel=${imovel} prazo=${prazo} agora=${agora} />
    <${OutroLance} imovel=${imovel} agora=${agora} nome="outro-lance" />
    ${itens.length
      ? html`<ol class="detalhe-pracas">
          ${itens.map((item) => html`<${Praca} key=${item.chave} item=${item} imovel=${imovel} prazo=${prazo} agora=${agora} />`)}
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
    <${PracaUnica} imovel=${imovel} situacao=${s} />
    <${Oficial} imovel=${imovel} agora=${agora} />
    ${lembrar ? html`<${Lembrete} imovel=${imovel} ...${eventoDoPrazo(s, prazo)} agora=${agora} />` : null}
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
