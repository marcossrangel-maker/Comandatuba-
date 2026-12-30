/**
 * Catálogo jurídico da due diligence (data/regras.json): textos dos pontos de atenção, base legal,
 * lista de conferência antes do lance e itens da estimativa de custos.
 *
 * Toda informação jurídica mostrada pelo app sai daqui. As telas não escrevem texto jurídico próprio.
 * carregarRegras nunca lança erro: devolve null quando o arquivo não pôde ser lido, e a tela diz isso.
 *
 * Um catálogo antigo, sem os campos mais novos (em_resumo, controversia, ramos, notas_ramo, por_que_partes,
 * base, glossario), continua valendo: os textos ficam vazios e os filtros por ramo não tiram nada.
 */
import { urlDoApp } from "./plataforma.js";
import { useEffect, useState } from "../lib/preact-htm.js";
import { ramoDe, tribunalDe } from "../dominio/imovel.js";
import { rotuloRamo, rotuloTribunal, semAcento, separarConfirmar, textoConfirmar } from "../dominio/formato.js";

const LIMITE_MS = 20000;
let promessa = null;
let carregado = null;

/**
 * @typedef {object} Catalogo
 * @property {object[]} regras lista de regras (docs/due-diligence.md, seção 5)
 * @property {Map<string, object>} porId regra por id
 * @property {Map<string, object>} porSinal regra por sinal do imóvel
 * @property {object[]} checklist itens de conferência antes do lance
 * @property {{aviso: string, itens: object[], parcelamento_judicial: object} | null} custos
 * @property {{id: string, termo: string, curto: string, texto: string, regra: string | null}[]} glossario em ordem alfabética
 * @property {Map<string, object>} porTermo termo do glossário por id
 * @property {{verificado: string, nao_verificado: string, fonte_oficial: string}} legenda
 * @property {string} aviso aviso geral a mostrar junto das referências
 * @property {string} conferidoEm data ISO da conferência das referências
 */

const textoOuVazio = (v) => (typeof v === "string" ? v.trim() : "");
const listaOuVazia = (v) => (Array.isArray(v) ? v : []);

function prepararGlossario(bruto) {
  const vistos = new Set();
  return listaOuVazia(bruto)
    .filter((t) => t && textoOuVazio(t.id) && textoOuVazio(t.termo) && (textoOuVazio(t.texto) || textoOuVazio(t.curto)) && !vistos.has(t.id) && vistos.add(t.id))
    .map((t) => ({ id: t.id, termo: textoOuVazio(t.termo), curto: textoOuVazio(t.curto), texto: textoOuVazio(t.texto) || textoOuVazio(t.curto), regra: textoOuVazio(t.regra) || null }))
    .sort((a, b) => a.termo.localeCompare(b.termo, "pt-BR"));
}

/** Monta os índices a partir do JSON bruto. Devolve null se o formato não for o esperado. */
export function prepararRegras(bruto) {
  if (!bruto || typeof bruto !== "object" || !Array.isArray(bruto.regras)) return null;
  const regras = bruto.regras.filter((r) => r && typeof r.id === "string" && typeof r.titulo === "string");
  const porId = new Map();
  const porSinal = new Map();
  for (const r of regras) {
    r.base_legal = listaOuVazia(r.base_legal);
    r.jurisprudencia = listaOuVazia(r.jurisprudencia);
    r.confirmar = listaOuVazia(r.confirmar);
    r.modalidades = listaOuVazia(r.modalidades);
    r.ramos = listaOuVazia(r.ramos);
    r.em_resumo = textoOuVazio(r.em_resumo);
    r.controversia = textoOuVazio(r.controversia);
    r.base = textoOuVazio(r.base);
    porId.set(r.id, r);
    if (typeof r.sinal === "string" && r.sinal) porSinal.set(r.sinal, r);
  }
  const custos = bruto.custos && Array.isArray(bruto.custos.itens) ? bruto.custos : null;
  const glossario = prepararGlossario(bruto.glossario);
  return {
    regras,
    porId,
    porSinal,
    glossario,
    porTermo: new Map(glossario.map((t) => [t.id, t])),
    checklist: Array.isArray(bruto.checklist) ? bruto.checklist.filter((i) => i && typeof i.id === "string") : [],
    custos,
    legenda: bruto.legenda && typeof bruto.legenda === "object" ? bruto.legenda : {},
    aviso: typeof bruto.aviso === "string" ? bruto.aviso : "",
    conferidoEm: typeof bruto.conferido_em === "string" ? bruto.conferido_em : "",
  };
}

/** Itens da lista de conferência que se aplicam a uma modalidade, sem olhar o ramo. Com o imóvel em mãos, use checklistDoImovel. */
export function checklistDaModalidade(catalogo, modalidade) {
  if (!catalogo) return [];
  return catalogo.checklist.filter(
    (i) => !Array.isArray(i.modalidades) || !i.modalidades.length || !modalidade || i.modalidades.includes(modalidade),
  );
}

/**
 * Diz se algo do catálogo (regra, item da lista de conferência ou referência) vale para um imóvel.
 * - `modalidades`: vale quando a modalidade do imóvel está na lista, ou quando ela não é conhecida.
 * - `ramos`: vale quando o leilão é judicial e do ramo listado, ou judicial de ramo desconhecido.
 * Lista ausente ou vazia não restringe.
 */
function valePara(item, imovel) {
  const modalidade = modalidadeConhecida(imovel);
  if (modalidade && listaOuVazia(item.modalidades).length && !item.modalidades.includes(modalidade)) return false;
  if (listaOuVazia(item.ramos).length === 0 || !modalidade) return true;
  if (modalidade !== "judicial") return false;
  const ramo = ramoDe(imovel);
  return ramo === null || item.ramos.includes(ramo);
}

const modalidadeConhecida = (imovel) => (imovel?.modalidade && imovel.modalidade !== "outro" ? imovel.modalidade : null);

/** Campos cuja divisão por tipo de venda não se chama "<campo>_partes". */
const EM_PARTES = { por_que_importa: "por_que_partes", resumo: "o_que_e_partes" };

/**
 * Texto de uma regra para o tipo de venda do imóvel: os trechos que valem para ele (mais os gerais) e, à parte,
 * os que só valem em outros tipos de venda. Sem imóvel, sem modalidade conhecida ou sem a divisão no catálogo,
 * vale o texto inteiro.
 * @param {object} regra
 * @param {"em_resumo" | "resumo" | "por_que_importa" | "o_que_fazer"} campo resumo é o "O que é"
 * @param {object} [imovel]
 * @returns {{aqui: string[], outras: {texto: string, modalidades: string[]}[]}} aqui: [] quando a regra não traz o texto
 */
export function textoParaVenda(regra, campo, imovel) {
  const inteiro = textoOuVazio(regra?.[campo]);
  const tudo = { aqui: inteiro ? [inteiro] : [], outras: [] };
  const modalidade = modalidadeConhecida(imovel);
  const partes = listaOuVazia(regra?.[EM_PARTES[campo] ?? `${campo}_partes`])
    .map((p) => ({ texto: textoOuVazio(p?.texto), modalidades: listaOuVazia(p?.modalidades) }))
    .filter((p) => p.texto);
  if (!modalidade || partes.length === 0) return tudo;
  const vale = (p) => p.modalidades.length === 0 || p.modalidades.includes(modalidade);
  const aqui = partes.filter(vale).map((p) => p.texto);
  // Nenhum trecho para este tipo de venda: melhor o texto inteiro do que uma explicação vazia.
  return aqui.length ? { aqui, outras: partes.filter((p) => !vale(p)) } : tudo;
}

/** Abreviação no fim do trecho ("art.", "Rel. Min.", "S.A.") não termina frase. */
const RE_ABREVIACAO = /(?:^|[\s(])(?:arts?|incs?|al|n|nº|rel|min|des|dr|dra|sr|sra|j|dje|ed|vol|pág|p|c\/c|[A-Z]|(?:[A-Z]\.)+[A-Z])\.$/i;

/** Frases de um texto corrido, sem quebrar em abreviação. */
export function frasesDe(texto) {
  const frases = [];
  for (const parte of textoOuVazio(texto).split(/(?<=[.!?])\s+(?=[\p{Lu}"])/u)) {
    if (frases.length && RE_ABREVIACAO.test(frases[frases.length - 1])) frases[frases.length - 1] += ` ${parte}`;
    else if (parte) frases.push(parte);
  }
  return frases;
}

/**
 * Texto do catálogo em tópicos, uma ideia por linha: a divisão que ele já traz e, no trecho que ainda ficar longo,
 * uma frase por tópico. Até duas frases no total, fica um parágrafo só.
 * @param {string | string[]} trechos o texto, ou `aqui` de textoParaVenda()
 * @returns {string[]} [] sem texto; um item quando cabe em um parágrafo
 */
export function topicosDe(trechos) {
  const partes = [].concat(trechos ?? []).map((t) => frasesDe(t)).filter((f) => f.length);
  const total = partes.reduce((n, f) => n + f.length, 0);
  if (total === 0) return [];
  if (total <= 2) return [partes.map((f) => f.join(" ")).join(" ")];
  return partes.flatMap((f) => (f.length > 2 ? f : [f.join(" ")]));
}

/**
 * Referência legal pelo id, em qualquer regra do catálogo.
 * @returns {{id: string, ref: string, url: string} | null}
 */
export function referenciaPorId(catalogo, id) {
  for (const regra of catalogo?.regras ?? []) {
    const achada = regra.base_legal.find((b) => b?.id === id);
    if (achada) return achada;
  }
  return null;
}

/** Referência em uma linha curta, sem as datas e redações entre parênteses: "CLT, art. 888, caput e §§ 1º a 4º". */
export function baseCurta(ref) {
  return textoOuVazio(ref).replace(/\s*\([^()]*\)/g, "");
}

/**
 * Condição de uma regra que só vale em certos ramos da Justiça, quando não se sabe em qual o leilão corre.
 * @returns {string} "" quando a regra não depende do ramo, ou quando o ramo é conhecido
 */
export function condicaoDoRamo(regra, imovel) {
  const nomes = listaOuVazia(regra?.ramos).map(rotuloRamo).filter(Boolean);
  if (nomes.length === 0 || imovel?.modalidade !== "judicial" || ramoDe(imovel) !== null) return "";
  return `Só vale se o processo correr na ${nomes.join(" ou na ")}. O anúncio não diz onde corre.`;
}

/**
 * Consultas dos autos no portal do tribunal, como estão na lista de conferência do catálogo. Com o tribunal
 * conhecido, só as dele; sabendo só o ramo, as dos tribunais desse ramo que o catálogo traz.
 * @returns {object[]} [] quando não se sabe o tribunal nem o ramo
 */
export function consultasDosAutos(catalogo, imovel) {
  const tribunal = tribunalDe(imovel);
  if (!tribunal && !ramoDe(imovel)) return [];
  return checklistDoImovel(catalogo, imovel).filter(
    (i) => i.id.startsWith("autos_") && i.url && (tribunal ? i.tribunal === tribunal : Boolean(i.tribunal)),
  );
}

/**
 * Onde consultar um processo judicial cujo número o anúncio não traz, com os endereços da lista de conferência: só o
 * tribunal conhecido, os do ramo ou, sem nada conhecido, os de todas as Justiças. `aviso` diz o que falta saber.
 * @returns {{consultas: object[], aviso: string}}
 */
export function caminhosDoProcesso(catalogo, imovel) {
  const tribunal = tribunalDe(imovel);
  const ramo = ramoDe(imovel);
  const consultas =
    tribunal || ramo ? consultasDosAutos(catalogo, imovel) : checklistDoImovel(catalogo, imovel).filter((i) => i.id.startsWith("autos_") && i.url && i.tribunal);
  let aviso = "";
  if (tribunal) aviso = consultas.length ? "" : `O processo corre no ${rotuloTribunal(tribunal)}: procure no site desse tribunal.`;
  else if (!ramo) aviso = "O anúncio não informa em qual Justiça o processo corre. O edital costuma trazer o número e o tribunal.";
  else if (new Set(consultas.map((i) => i.tribunal)).size > 1) aviso = `O processo corre na ${rotuloRamo(ramo)}, mas o anúncio não informa o tribunal. Veja no edital.`;
  return { consultas, aviso };
}

/**
 * Itens da lista de conferência que se aplicam a um imóvel: modalidade e, no leilão judicial, ramo da Justiça.
 * @param {Catalogo | null} catalogo
 * @param {{modalidade?: string, ramo?: string | null, processo?: string | null}} imovel
 * @returns {object[]}
 */
export function checklistDoImovel(catalogo, imovel) {
  if (!catalogo) return [];
  // Com o tribunal conhecido, sai o item que aponta a consulta de OUTRO tribunal (campo `tribunal` do item).
  const tribunal = tribunalDe(imovel);
  return catalogo.checklist.filter((i) => valePara(i, imovel) && (!tribunal || !i.tribunal || i.tribunal === tribunal));
}

/**
 * Referências legais de uma regra que se aplicam ao imóvel. Sem imóvel, todas.
 * @returns {object[]}
 */
export function baseLegalPara(regra, imovel) {
  const itens = listaOuVazia(regra?.base_legal);
  return imovel ? itens.filter((b) => b && valePara(b, imovel)) : itens;
}

/**
 * O campo `base` de uma regra (dispositivos em uma linha) sem os que não valem para o tipo de venda do imóvel. As partes
 * de `base` são os rótulos (`ref`) da base legal da própria regra; o que não for reconhecido fica.
 * @returns {string} "" quando a regra não tem `base`
 */
export function basePara(regra, imovel) {
  if (typeof regra?.base !== "string") return "";
  const valem = new Set(baseLegalPara(regra, imovel).map((b) => b.ref));
  const fora = listaOuVazia(regra.base_legal).map((b) => b.ref).filter((ref) => ref && !valem.has(ref));
  return regra.base.split("; ").filter((parte) => !fora.includes(parte)).join("; ");
}

/**
 * Precedentes de uma regra que se aplicam ao imóvel (mesma regra de modalidade e ramo da base legal). Sem imóvel, todos.
 * @returns {object[]}
 */
export function jurisprudenciaPara(regra, imovel) {
  const itens = listaOuVazia(regra?.jurisprudencia);
  return imovel ? itens.filter((j) => j && valePara(j, imovel)) : itens;
}

/**
 * Regras gerais (sem sinal: consolidação, intimações, pagamento, ITBI...) que valem para o imóvel,
 * na ordem do catálogo.
 * @returns {object[]}
 */
export function regrasInformativasPara(catalogo, imovel) {
  return catalogo ? catalogo.regras.filter((r) => !r.sinal && valePara(r, imovel)) : [];
}

/**
 * Parágrafo adicional de uma regra para o ramo da Justiça do leilão.
 * @returns {string} "" quando não há nota ou o ramo não é conhecido
 */
export function notaDoRamo(regra, imovel) {
  const ramo = ramoDe(imovel);
  return ramo ? textoOuVazio(regra?.notas_ramo?.[ramo]) : "";
}

/**
 * Nota de um item de custo e o que falta conferir. Aceita o catálogo antigo, em que a pendência vinha
 * dentro da nota, entre colchetes.
 * @param {{nota?: string, confirmar?: string}} item item de custos.itens
 * @returns {{nota: string, confirmar: string}} "" em cada campo quando não há
 */
export function notaDoCusto(item) {
  const partes = separarConfirmar(item?.nota);
  return { nota: partes.texto, confirmar: textoConfirmar(item?.confirmar) || partes.confirmar.join(" ") };
}

/** Termos do glossário, em ordem alfabética ([] quando o catálogo não traz glossário). */
export function glossario(catalogo) {
  return catalogo?.glossario ?? [];
}

/** @returns {{id: string, termo: string, curto: string, texto: string, regra: string | null} | null} */
export function termoDoGlossario(catalogo, id) {
  return catalogo?.porTermo?.get(id) ?? null;
}

/** Busca simples no glossário: todas as palavras precisam aparecer no termo ou na explicação, sem acento nem caixa. */
export function buscarTermos(lista, consulta) {
  const palavras = semAcento(consulta).split(/\s+/).filter(Boolean);
  if (palavras.length === 0) return lista;
  return lista.filter((t) => {
    const onde = semAcento(`${t.termo} ${t.curto} ${t.texto}`);
    return palavras.every((p) => onde.includes(p));
  });
}

/** Regras dos sinais de um imóvel, na ordem do catálogo (críticos primeiro). */
export function regrasDosSinais(catalogo, sinais) {
  if (!catalogo || !Array.isArray(sinais)) return [];
  const ordem = { critico: 0, atencao: 1, info: 2, favoravel: 3 };
  return sinais
    .map((s) => catalogo.porSinal.get(s))
    .filter(Boolean)
    .sort((a, b) => (ordem[a.gravidade] ?? 9) - (ordem[b.gravidade] ?? 9) || catalogo.regras.indexOf(a) - catalogo.regras.indexOf(b));
}

/** Carrega o catálogo uma única vez. @returns {Promise<Catalogo | null>} */
export function carregarRegras() {
  if (!promessa) {
    promessa = (async () => {
      const controle = typeof AbortController === "function" ? new AbortController() : null;
      const relogio = controle ? setTimeout(() => controle.abort(), LIMITE_MS) : null;
      try {
        const resposta = await fetch(urlDoApp("data/regras.json"), { cache: "no-store", signal: controle ? controle.signal : undefined });
        if (!resposta.ok) return null;
        carregado = prepararRegras(await resposta.json());
        return carregado;
      } catch {
        return null;
      } finally {
        if (relogio) clearTimeout(relogio);
      }
    })();
    promessa.then((c) => {
      if (!c) promessa = null; // falhou: a próxima chamada tenta de novo
    });
  }
  return promessa;
}

/**
 * Hook para telas: `{fase: "carregando" | "ok" | "erro", catalogo}`.
 * Em "erro", a tela mostra que as explicações jurídicas não puderam ser carregadas e segue funcionando.
 */
export function usarRegras() {
  const [estado, definir] = useState(() => (carregado ? { fase: "ok", catalogo: carregado } : { fase: "carregando", catalogo: null }));
  useEffect(() => {
    if (estado.fase === "ok") return undefined;
    let vivo = true;
    carregarRegras().then((c) => {
      if (vivo) definir(c ? { fase: "ok", catalogo: c } : { fase: "erro", catalogo: null });
    });
    return () => {
      vivo = false;
    };
  }, []);
  return estado;
}
