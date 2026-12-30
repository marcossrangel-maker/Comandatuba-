/**
 * Exibição de conteúdo jurídico vindo do catálogo de regras (data/regras.json) ou de uma análise:
 * base legal, jurisprudência, itens a confirmar e o bloco completo de uma regra.
 *
 * O bloco de uma regra se lê de cima para baixo por qualquer pessoa: em resumo, de onde veio, por que
 * importa, o que fazer. Aberto a partir de um imóvel, só mostra o que vale para o tipo de venda dele. O que vale
 * para outros tipos, o que falta conferir, a base legal e a jurisprudência ficam recolhidos no fim.
 *
 * Regras de exibição (docs/due-diligence.md, seção 1): a nota de uma referência é sempre um resumo e
 * aparece rotulada assim; referência não conferida aparece como "a conferir"; precedente com link de
 * fonte secundária avisa que o inteiro teor deve ser conferido no tribunal; o que é controvertido é
 * sinalizado, com a explicação da controvérsia quando o catálogo a traz. Nenhum texto jurídico é escrito aqui: só rótulos de interface.
 */
import { html } from "../lib/preact-htm.js";
import { atributosLinkExterno } from "../nucleo/plataforma.js";
import { usarEstado } from "../nucleo/estado.js";
import { usarDocumento } from "../nucleo/colecoes.js";
import { baseLegalPara, condicaoDoRamo, jurisprudenciaPara, frasesDe, notaDoRamo, textoParaVenda, topicosDe, usarRegras } from "../nucleo/regras.js";
import { comProcessoInformado, ramoDe, trechoDoSinal } from "../dominio/imovel.js";
import { dataNumerica, ORIGEM_INFORMADA, plural, rotuloModalidade, rotuloRamo, separarEnderecos, textoConfirmar } from "../dominio/formato.js";
import { Folha } from "./Folha.js";
import { Botao } from "./Botao.js";
import { ComTermos } from "./Glossario.js";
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

/** Selo de controvérsia seguido da frase que diz o que é controvertido, quando o catálogo a traz. */
function Controversia({ texto, semTexto = "Controvertido" }) {
  if (!texto) return html`<${Selo} tom="atencao">${semTexto}<//>`;
  return html`<span class="ref-controversia" data-teste="controversia"><${Selo} tom="atencao">Controvertido<//> <span><${ComTermos} texto=${texto} /></span></span>`;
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
 * @param {{itens: {ref: string, url: string, nota: string, verificado?: boolean, controvertido?: boolean,
 *   controversia?: string | null}[]}} props
 */
export function ListaBaseLegal({ itens }) {
  if (!Array.isArray(itens) || itens.length === 0) return null;
  return html`<ul class="ref-lista" data-teste="base-legal">
    ${itens.map(
      (b) => html`<li class="ref-item" key=${b.id ?? b.ref}>
        <p class="ref-titulo">${b.ref}</p>
        ${b.nota ? html`<p class="ref-nota"><span class="ref-rotulo">Resumo (não é transcrição): </span>${semPrefixoResumo(b.nota)}</p>` : null}
        <p class="ref-pe">
          ${b.verificado === false
            ? html`<${Selo} tom="atencao">A conferir no texto oficial<//>`
            : b.conferencia === "busca"
              ? html`<${Selo} tom="neutro">Não conferido na fonte oficial<//>`
              : null}
          ${b.controvertido ? html`<${Controversia} texto=${b.controversia} />` : null}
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
          ${j.confirmado === false
            ? html`<${Selo} tom="atencao">Não confirmado<//>`
            : j.conferencia === "busca"
              ? html`<${Selo} tom="neutro">Não conferido na fonte oficial<//>`
              : null}
          ${j.controvertido ? html`<${Controversia} texto=${j.controversia} />` : null}
          <${LinkFonte} url=${j.url} rotulo=${j.fonte_oficial === false ? "Abrir a notícia" : "Abrir a fonte"} />
        </p>
        ${j.fonte_oficial === false
          ? html`<p class="ref-aviso">Fonte secundária: confira o inteiro teor no site do tribunal antes de usar.</p>`
          : null}
      </li>`;
    })}
  </ul>`;
}

/** O que sobra de "(notícia: https://...)" quando o endereço sai de dentro dos parênteses. */
const RE_PARENTESE_VAZIO = /\s*\((?:[^()]*:)?\s*\)/g;

function AbrirAFonte({ atributos }) {
  return html`<a class="ref-link-curto" ...${atributos}>abrir a fonte<span class="so-leitor"> (abre em outra janela)</span></a>`;
}

/**
 * Pendência em uma linha: a primeira frase, com o link da fonte ao lado, e o resto do texto em apoio, logo abaixo.
 * Endereço entre parênteses sai do texto; o que faz parte da frase vira link no lugar; o que não é https fica como está.
 */
function Pendencia({ texto }) {
  const partes = separarEnderecos(texto).map((p) => ({ ...p, atributos: p.url ? atributosLinkExterno(p.url) : null }));
  const links = partes.filter((p) => p.atributos);
  const semEndereco = partes.map((p) => (p.atributos ? "" : p.texto)).join("");
  if (links.length && semEndereco.match(RE_PARENTESE_VAZIO)?.length !== links.length) {
    return partes.map((p, i) => (p.atributos ? html`<${AbrirAFonte} key=${i} atributos=${p.atributos} />` : p.texto));
  }
  const [linha, ...resto] = frasesDe(links.length ? semEndereco.replace(RE_PARENTESE_VAZIO, "") : texto);
  return html`${linha} ${links.map((p, i) => html`<${AbrirAFonte} key=${i} atributos=${p.atributos} /> `)}${resto.length
    ? html`<span class="ref-pendencia-resto">${resto.join(" ")}</span>`
    : null}`;
}

/**
 * Itens que faltam conferir, um por linha, em frases limpas (sem os marcadores "[CONFIRMAR: ...]" das análises)
 * e com os endereços em links curtos.
 */
export function ListaConfirmar({ itens }) {
  const frases = Array.isArray(itens) ? itens.map(textoConfirmar).filter(Boolean) : [];
  if (frases.length === 0) return null;
  return html`<ul class="ref-confirmar" data-teste="confirmar">
    ${frases.map((frase, i) => html`<li key=${i}><${Icone} nome="busca" tamanho=${18} /><span><${Pendencia} texto=${frase} /></span></li>`)}
  </ul>`;
}

/**
 * Pendência dentro de outro texto (nota de custo, item da lista de conferência): etiqueta "A confirmar" e a
 * frase limpa. É um <span>, então cabe em parágrafo, item de lista ou ajuda de campo.
 * @param {{texto: string, classe?: string, desenhar?: (frase: string) => any}} props sem texto, não desenha nada; desenhar:
 *   troca a frase por ela mesma com palavras explicadas
 */
export function EtiquetaConfirmar({ texto, classe, desenhar, ...resto }) {
  const frase = textoConfirmar(texto);
  if (!frase) return null;
  return html`<span class=${classes("etiqueta-confirmar", classe)} data-teste="etiqueta-confirmar" ...${resto}>
    <span class="etiqueta-confirmar-rotulo">A confirmar</span><span class="so-leitor">: </span> ${desenhar ? desenhar(frase) : frase}
  </span>`;
}

/**
 * Texto do catálogo ou da análise: parágrafo quando é curto; com mais de duas frases, tópicos, uma ideia por linha.
 * @param {{texto: string | string[]}} props o texto, ou os trechos de textoParaVenda(). Demais propriedades vão para o elemento.
 */
export function TextoEmTopicos({ texto, ...resto }) {
  const topicos = topicosDe(texto);
  if (topicos.length === 0) return null;
  if (topicos.length === 1) return html`<p class="ref-texto" ...${resto}><${ComTermos} texto=${topicos[0]} /></p>`;
  return html`<ul class="ref-texto ref-topicos" ...${resto}>
    ${topicos.map((t, i) => html`<li key=${i}><${ComTermos} texto=${t} /></li>`)}
  </ul>`;
}

const semConferir = (r) => r?.conferencia === "busca" && r.verificado !== false && r.confirmado !== false;

/**
 * Frase com a data das referências, sem dizer "conferidas" quando alguma da lista ainda não foi.
 * @param {string} quando data pronta para a tela; "" não escreve nada
 * @param {object[]} regras regras à vista, já só com as referências mostradas
 */
export function textoDaConferencia(quando, regras) {
  if (!quando) return "";
  const lista = (Array.isArray(regras) ? regras : []).filter(Boolean);
  const referencias = lista.flatMap((r) => [...(r.base_legal ?? []), ...(r.jurisprudencia ?? [])]);
  if (referencias.some(semConferir)) {
    return `Referências revisadas em ${quando}. As que trazem o selo "Não conferido na fonte oficial" ainda não foram conferidas no texto oficial: confira antes de usar.`;
  }
  const pendente = referencias.some((r) => r?.verificado === false || r?.confirmado === false) || lista.some((r) => (r.confirmar ?? []).some(textoConfirmar));
  return pendente ? `Referências revisadas em ${quando}. Ainda há pontos a conferir, marcados na própria regra: confira antes de usar.` : `Referências conferidas em ${quando}.`;
}

/**
 * Aviso de data de conferência do catálogo.
 * @param {{catalogo: object, regras?: object[]}} props regras: as que estão à vista; sem elas, o aviso fala do catálogo inteiro
 */
export function AvisoCatalogo({ catalogo, regras }) {
  if (!catalogo) return null;
  const quando = catalogo.conferidoEm ? dataNumerica(catalogo.conferidoEm) || catalogo.conferidoEm : "";
  return html`<p class="ref-rodape" data-teste="aviso-catalogo">
    ${[textoDaConferencia(quando, regras ?? catalogo.regras), catalogo.aviso].filter(Boolean).join(" ")}
  </p>`;
}

/** Parte recolhida do bloco: a contagem fica no título, para quem lê saber o que há antes de abrir. */
export function Recolhido({ titulo, quantos, children, ...resto }) {
  return html`<details class="ref-recolhido" ...${resto}>
    <summary>
      <h4 class="ref-recolhido-titulo">${titulo} (${quantos})</h4>
      <${Icone} nome="seta-baixo" tamanho=${20} />
    </summary>
    <div class="ref-recolhido-corpo">${children}</div>
  </details>`;
}

/** O que falta conferir, recolhido: é trabalho de quem vai usar a referência, não o que decide o alerta. */
export function FaltaConferir({ itens }) {
  const quantos = Array.isArray(itens) ? itens.map(textoConfirmar).filter(Boolean).length : 0;
  if (quantos === 0) return null;
  return html`<${Recolhido} titulo="O que falta conferir" quantos=${quantos} data-teste="abrir-falta-conferir">
    <${ListaConfirmar} itens=${itens} />
  <//>`;
}

/** Trechos da regra que só valem em outros tipos de venda, cada um com o nome do tipo. */
function OutrosTipos({ partes }) {
  if (partes.length === 0) return null;
  const nome = (m) => rotuloModalidade(m).toLowerCase();
  return html`<${Recolhido} titulo="Em outros tipos de venda" quantos=${partes.length} data-teste="outros-tipos-de-venda">
    <ul class="ref-outros-tipos">
      ${partes.map((p, i) => html`<li key=${i}><strong>${p.modalidades.map(nome).join(", ")}${p.fazer ? ": o que fazer" : ""}</strong><p class="ref-texto"><${ComTermos} texto=${p.texto} /></p></li>`)}
    </ul>
  <//>`;
}

/**
 * Bloco completo de uma regra.
 * @param {object} props
 * @param {object} props.regra regra do catálogo
 * @param {object} [props.catalogo] mostra a data de conferência no fim
 * @param {string} [props.origem] de onde veio o ponto neste imóvel (normalmente o trecho do anúncio)
 * @param {object} [props.imovel] filtra os textos e a base legal pela modalidade e pelo ramo e mostra a nota do ramo
 * @param {boolean} [props.semTitulo]
 * @param {string} [props.classe]
 */
export function BlocoRegra({ regra, catalogo, origem, imovel, semTitulo = false, classe }) {
  if (!regra) return null;
  const base = baseLegalPara(regra, imovel);
  const omitidas = (regra.base_legal?.length ?? 0) - base.length;
  const precedentes = jurisprudenciaPara(regra, imovel).filter((j) => j && j.tribunal && j.numero);
  const doRamo = notaDoRamo(regra, imovel);
  const condicao = condicaoDoRamo(regra, imovel);
  const emResumo = textoParaVenda(regra, "em_resumo", imovel).aqui.join(" ");
  const oQueE = textoParaVenda(regra, "resumo", imovel).aqui.join(" ");
  const porQue = textoParaVenda(regra, "por_que_importa", imovel);
  const oQueFazer = textoParaVenda(regra, "o_que_fazer", imovel);
  const procedencia = typeof origem === "string" ? origem.trim() : "";
  return html`<div class=${classes("ref-bloco", classe)} data-teste="bloco-regra">
    ${semTitulo ? null : html`<h3 class="ref-bloco-titulo">${regra.titulo}</h3>`}
    ${condicao ? html`<p class="ref-condicao" data-teste="regra-condicao"><${Icone} nome="info" tamanho=${20} /><span>${condicao}</span></p>` : null}
    <p class="ref-selos">
      <${SeloGravidade} gravidade=${regra.gravidade} />
      ${regra.controvertido
        ? html`<${Controversia} texto=${regra.controversia} semTexto="Entendimento controvertido ou em evolução" />`
        : null}
    </p>
    ${emResumo
      ? html`<div class="ref-em-resumo" data-teste="em-resumo">
          <h4 class="ref-subtitulo">Em resumo</h4>
          <p><${ComTermos} texto=${emResumo} /></p>
        </div>`
      : oQueE
        ? html`<p class="ref-resumo"><${ComTermos} texto=${oQueE} /></p>`
        : null}
    ${procedencia
      ? html`<div class="ref-origem" data-teste="regra-origem">
          <h4 class="ref-subtitulo">De onde veio</h4>
          <p>${procedencia}</p>
        </div>`
      : null}
    ${emResumo && oQueE ? html`<h4 class="ref-subtitulo">O que é</h4><p class="ref-texto" data-teste="o-que-e"><${ComTermos} texto=${oQueE} /></p>` : null}
    ${porQue.aqui.length
      ? html`<h4 class="ref-subtitulo">Por que importa</h4>
          <${TextoEmTopicos} texto=${porQue.aqui} data-teste="por-que-importa" />`
      : null}
    ${oQueFazer.aqui.length
      ? html`<h4 class="ref-subtitulo">O que fazer</h4><${TextoEmTopicos} texto=${oQueFazer.aqui} data-teste="o-que-fazer" />`
      : null}
    ${doRamo
      ? html`<h4 class="ref-subtitulo">Na ${rotuloRamo(ramoDe(imovel))}</h4><${TextoEmTopicos} texto=${doRamo} data-teste="nota-ramo" />
          ${imovel.ramo_informado ? html`<p class="ref-nota-origem">${ORIGEM_INFORMADA}</p>` : null}`
      : null}
    <${OutrosTipos} partes=${[...porQue.outras, ...oQueFazer.outras.map((p) => ({ ...p, fazer: true }))]} />
    <${FaltaConferir} itens=${regra.confirmar} />
    ${base.length
      ? html`<${Recolhido} titulo="Base legal e fontes" quantos=${base.length} data-teste="abrir-base-legal-regra">
          <${ListaBaseLegal} itens=${base} />
          ${omitidas > 0
            ? html`<p class="ref-rodape">${plural(omitidas, "referência não aparece", "referências não aparecem")} por valer só para outro tipo de venda ou outro ramo da Justiça.</p>`
            : null}
        <//>`
      : null}
    ${precedentes.length
      ? html`<${Recolhido} titulo="Jurisprudência" quantos=${precedentes.length} data-teste="abrir-jurisprudencia-regra">
          <${ListaJurisprudencia} itens=${precedentes} />
        <//>`
      : null}
    <${AvisoCatalogo} catalogo=${catalogo} regras=${[{ base_legal: base, jurisprudencia: precedentes, confirmar: regra.confirmar }]} />
  </div>`;
}

/**
 * Folha com a explicação de uma regra. Registrada pela tela de detalhe com o nome "regra"; qualquer tela
 * abre com `acoes.abrirFolha("regra", dados)`.
 *
 * dados: `{id}` ou `{sinal}` escolhe a regra; opcionais: `imovel` (o id do imóvel ou o próprio registro),
 * que filtra os textos e a base legal e mostra a nota do ramo; `origem` (texto), a procedência do ponto. Com
 * `imovel` e sem `origem`, vale o trecho que a coleta guardou para o sinal da regra. O número de processo que a
 * pessoa informou no pedido de análise também conta para saber o ramo.
 */
export function FolhaRegra({ dados, aoFechar, inerte }) {
  const { fase, catalogo } = usarRegras();
  const { dados: coleta } = usarEstado();
  const regra = catalogo ? (dados?.id ? catalogo.porId.get(dados.id) : catalogo.porSinal.get(dados?.sinal)) : null;
  const publicado = (typeof dados?.imovel === "string" ? coleta.porId.get(dados.imovel) : dados?.imovel) ?? null;
  const { doc: pedido } = usarDocumento("dd_pedidos", publicado?.id);
  const imovel = comProcessoInformado(publicado, pedido);
  const origem = dados?.origem || (regra?.sinal ? trechoDoSinal(imovel, regra.sinal) : "");
  const titulo = regra ? regra.titulo : "Ponto de atenção";
  return html`<${Folha} titulo=${titulo} aoFechar=${aoFechar} inerte=${inerte} cheia idTeste="folha-regra"
    rodape=${html`<${Botao} largo onClick=${aoFechar}>Entendi<//>`}>
    ${fase === "carregando"
      ? html`<${Esqueleto} altura="160px" />`
      : regra
        ? html`<${BlocoRegra} regra=${regra} catalogo=${catalogo} origem=${origem} imovel=${imovel} semTitulo />`
        : html`<p class="ref-texto" data-teste="regra-indisponivel">
            Não foi possível carregar a explicação deste ponto agora. Leia o edital e a matrícula com atenção redobrada e tente de novo mais tarde.
          </p>`}
  <//>`;
}
