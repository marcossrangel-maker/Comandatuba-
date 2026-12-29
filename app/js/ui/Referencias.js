/**
 * Exibição de conteúdo jurídico vindo do catálogo de regras (data/regras.json) ou de uma análise:
 * base legal, jurisprudência, itens a confirmar e o bloco completo de uma regra.
 *
 * Regras de exibição (docs/due-diligence.md, seção 1): a nota de uma referência é sempre um resumo e
 * aparece rotulada assim; referência não conferida aparece como "a conferir"; precedente com link de
 * fonte secundária avisa que o inteiro teor deve ser conferido no tribunal; o que é controvertido é
 * sinalizado. Nenhum texto jurídico é escrito aqui: só rótulos de interface.
 */
import { html } from "../lib/preact-htm.js";
import { atributosLinkExterno } from "../nucleo/plataforma.js";
import { usarRegras } from "../nucleo/regras.js";
import { dataNumerica } from "../dominio/formato.js";
import { Folha } from "./Folha.js";
import { Botao } from "./Botao.js";
import { Icone } from "./icones.js";
import { Selo } from "./Selo.js";
import { Esqueleto } from "./Esqueleto.js";
import { classes } from "./util.js";

const ROTULO_GRAVIDADE = { critico: "Risco alto", atencao: "Atenção", info: "Informação", favoravel: "Ponto favorável" };
const TOM_GRAVIDADE = { critico: "critico", atencao: "atencao", info: "contorno", favoravel: "ok" };
const ICONE_GRAVIDADE = { critico: "alerta", atencao: "alerta", info: "info", favoravel: "check" };

/** Rótulo, tom do selo e ícone de uma gravidade (critico, atencao, info, favoravel). */
export function gravidadeInfo(gravidade) {
  return {
    rotulo: ROTULO_GRAVIDADE[gravidade] ?? ROTULO_GRAVIDADE.info,
    tom: TOM_GRAVIDADE[gravidade] ?? TOM_GRAVIDADE.info,
    icone: ICONE_GRAVIDADE[gravidade] ?? ICONE_GRAVIDADE.info,
  };
}

/** Selo de gravidade: sempre com texto, nunca só cor. */
export function SeloGravidade({ gravidade, ...resto }) {
  const g = gravidadeInfo(gravidade);
  return html`<${Selo} tom=${g.tom} icone=${g.icone} ...${resto}>${g.rotulo}<//>`;
}

function LinkFonte({ url, rotulo = "Abrir a fonte" }) {
  const atributos = atributosLinkExterno(url);
  if (!atributos) return null;
  return html`<a class="ref-link" ...${atributos}>${rotulo}<${Icone} nome="link-externo" tamanho=${16} /></a>`;
}

/** Data de um precedente: aceita "2024-10-09", "2025-12" e "2018". */
function dataDoPrecedente(data) {
  if (typeof data !== "string" || !data) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(data)) return dataNumerica(data) || data;
  const mes = /^(\d{4})-(\d{2})$/.exec(data);
  if (mes) return `${mes[2]}/${mes[1]}`;
  return data;
}

/** Tira o prefixo "Resumo: " (o rótulo é mostrado pela interface). */
function semPrefixoResumo(texto) {
  return typeof texto === "string" ? texto.replace(/^Resumo:\s*/, "") : "";
}

/**
 * Lista de dispositivos legais.
 * @param {{itens: {ref: string, url: string, nota: string, verificado?: boolean, controvertido?: boolean}[]}} props
 */
export function ListaBaseLegal({ itens }) {
  if (!Array.isArray(itens) || itens.length === 0) return null;
  return html`<ul class="ref-lista" data-teste="base-legal">
    ${itens.map(
      (b) => html`<li class="ref-item" key=${b.id ?? b.ref}>
        <p class="ref-titulo">${b.ref}</p>
        ${b.nota ? html`<p class="ref-nota"><span class="ref-rotulo">Resumo (não é transcrição): </span>${semPrefixoResumo(b.nota)}</p>` : null}
        <p class="ref-pe">
          ${b.verificado === false ? html`<${Selo} tom="atencao">A conferir no texto oficial<//>` : null}
          ${b.controvertido ? html`<${Selo} tom="atencao">Controvertido<//>` : null}
          <${LinkFonte} url=${b.url} />
        </p>
      </li>`,
    )}
  </ul>`;
}

/**
 * Lista de precedentes. Só entram os que têm tribunal e número.
 * @param {{itens: {tribunal: string, orgao?: string, numero: string, data?: string, tese: string, url: string,
 *   confirmado?: boolean, fonte_oficial?: boolean, controvertido?: boolean}[]}} props
 */
export function ListaJurisprudencia({ itens }) {
  const validos = Array.isArray(itens) ? itens.filter((j) => j && j.tribunal && j.numero) : [];
  if (validos.length === 0) return null;
  return html`<ul class="ref-lista" data-teste="jurisprudencia">
    ${validos.map((j) => {
      const data = dataDoPrecedente(j.data);
      return html`<li class="ref-item" key=${j.id ?? j.numero}>
        <p class="ref-titulo">${[j.tribunal, j.orgao].filter(Boolean).join(", ")}</p>
        <p class="ref-numero">${j.numero}${data ? `, julgado em ${data}` : ""}</p>
        ${j.tese ? html`<p class="ref-nota"><span class="ref-rotulo">Resumo da tese: </span>${semPrefixoResumo(j.tese)}</p>` : null}
        <p class="ref-pe">
          ${j.confirmado === false ? html`<${Selo} tom="atencao">Não confirmado<//>` : null}
          ${j.controvertido ? html`<${Selo} tom="atencao">Controvertido<//>` : null}
          <${LinkFonte} url=${j.url} rotulo=${j.fonte_oficial === false ? "Abrir a notícia" : "Abrir a fonte"} />
        </p>
        ${j.fonte_oficial === false
          ? html`<p class="ref-aviso">Fonte secundária: confira o inteiro teor no site do tribunal antes de usar.</p>`
          : null}
      </li>`;
    })}
  </ul>`;
}

/** Itens entre colchetes ([VERIFICAR: ...], [CONFIRMAR: ...]), em destaque. */
export function ListaConfirmar({ itens }) {
  if (!Array.isArray(itens) || itens.length === 0) return null;
  return html`<ul class="ref-confirmar" data-teste="confirmar">
    ${itens.map((texto) => html`<li key=${texto}><${Icone} nome="alerta" tamanho=${18} /><span>${texto}</span></li>`)}
  </ul>`;
}

/** Aviso de data de conferência do catálogo. */
export function AvisoCatalogo({ catalogo }) {
  if (!catalogo) return null;
  const quando = catalogo.conferidoEm ? dataNumerica(catalogo.conferidoEm) || catalogo.conferidoEm : "";
  return html`<p class="ref-rodape">
    ${quando ? `Referências conferidas em ${quando}. ` : ""}${catalogo.aviso}
  </p>`;
}

/**
 * Bloco completo de uma regra: resumo, por que importa, o que fazer, base legal, jurisprudência e itens a confirmar.
 * @param {{regra: object, catalogo?: object, semTitulo?: boolean, classe?: string}} props
 */
export function BlocoRegra({ regra, catalogo, semTitulo = false, classe }) {
  if (!regra) return null;
  return html`<div class=${classes("ref-bloco", classe)} data-teste="bloco-regra">
    ${semTitulo ? null : html`<h3 class="ref-bloco-titulo">${regra.titulo}</h3>`}
    <p class="ref-selos">
      <${SeloGravidade} gravidade=${regra.gravidade} />
      ${regra.controvertido ? html`<${Selo} tom="atencao">Entendimento controvertido ou em evolução<//>` : null}
    </p>
    ${regra.resumo ? html`<p class="ref-resumo">${regra.resumo}</p>` : null}
    ${regra.por_que_importa ? html`<h4 class="ref-subtitulo">Por que importa</h4><p class="ref-texto">${regra.por_que_importa}</p>` : null}
    ${regra.o_que_fazer ? html`<h4 class="ref-subtitulo">O que fazer</h4><p class="ref-texto">${regra.o_que_fazer}</p>` : null}
    ${regra.confirmar?.length ? html`<h4 class="ref-subtitulo">A confirmar antes de usar</h4><${ListaConfirmar} itens=${regra.confirmar} />` : null}
    ${regra.base_legal?.length ? html`<h4 class="ref-subtitulo">Base legal</h4><${ListaBaseLegal} itens=${regra.base_legal} />` : null}
    ${regra.jurisprudencia?.length ? html`<h4 class="ref-subtitulo">Jurisprudência</h4><${ListaJurisprudencia} itens=${regra.jurisprudencia} />` : null}
    <${AvisoCatalogo} catalogo=${catalogo} />
  </div>`;
}

/**
 * Folha com a explicação de uma regra. Registrada pela tela de detalhe com o nome "regra";
 * qualquer tela abre com `acoes.abrirFolha("regra", { id })` ou `{ sinal }`.
 */
export function FolhaRegra({ dados, aoFechar, inerte }) {
  const { fase, catalogo } = usarRegras();
  const regra = catalogo ? (dados?.id ? catalogo.porId.get(dados.id) : catalogo.porSinal.get(dados?.sinal)) : null;
  const titulo = regra ? regra.titulo : "Ponto de atenção";
  return html`<${Folha} titulo=${titulo} aoFechar=${aoFechar} inerte=${inerte} cheia idTeste="folha-regra"
    rodape=${html`<${Botao} largo onClick=${aoFechar}>Entendi<//>`}>
    ${fase === "carregando"
      ? html`<${Esqueleto} altura="160px" />`
      : regra
        ? html`<${BlocoRegra} regra=${regra} catalogo=${catalogo} semTitulo />`
        : html`<p class="ref-texto" data-teste="regra-indisponivel">
            Não foi possível carregar a explicação deste ponto agora. Leia o edital e a matrícula com atenção redobrada e tente de novo mais tarde.
          </p>`}
  <//>`;
}
