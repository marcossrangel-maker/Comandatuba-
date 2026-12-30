/**
 * Apoio da calculadora de custos: leitura do que foi digitado e escolha dos itens. Funções puras, sem DOM.
 * As contas ficam em dominio/custos.js; os itens e as notas vêm do catálogo de regras.
 */
import { itensDeCusto } from "../../dominio/custos.js";
import { juntarNomes, reais } from "./calculos.js";

const valido = (v) => typeof v === "number" && Number.isFinite(v) && v >= 0;

/**
 * Lê um percentual digitado: "2", "2,5", "2.5" e "2," (vírgula ainda sem casa decimal).
 * @param {string} texto
 * @returns {{valor: number | null, erro: string}} valor null sem erro quando o campo está vazio
 */
export function lerPercentual(texto) {
  const limpo = String(texto ?? "").replace(/[\s%]/g, "");
  if (!limpo) return { valor: null, erro: "" };
  if (!/^\d+([.,]\d*)?$/.test(limpo)) return { valor: null, erro: "Use só números, como 2,5." };
  const valor = Number(limpo.replace(",", "."));
  return valor > 100 ? { valor: null, erro: "Use um percentual de até 100." } : { valor, erro: "" };
}

/** Lê uma quantidade inteira a partir de 1. */
export function lerQuantidade(texto) {
  const limpo = String(texto ?? "").trim();
  if (!limpo) return { valor: null, erro: "" };
  const valor = /^\d{1,4}$/.test(limpo) ? Number(limpo) : 0;
  return valor >= 1 ? { valor, erro: "" } : { valor: null, erro: "Use um número inteiro, a partir de 1." };
}

/** Só os valores utilizáveis de um objeto guardado (por item do catálogo). */
export function valoresValidos(valores) {
  if (!valores || typeof valores !== "object" || Array.isArray(valores)) return {};
  return Object.fromEntries(Object.entries(valores).filter(([, v]) => valido(v)));
}

/** Cópia de `valores` com o item mudado; `null` devolve o item ao padrão do catálogo. */
export function comValor(valores, id, valor) {
  const { [id]: _, ...resto } = valores;
  return valido(valor) ? { ...resto, [id]: valor } : resto;
}

/** Valor em uso de um item, ou null quando nem a pessoa nem o catálogo informam um. */
export function valorEmUso(item, valores) {
  if (valido(valores[item.id])) return valores[item.id];
  return valido(item.padrao) ? item.padrao : null;
}

/**
 * Itens da conta. Modalidade ausente ou desconhecida do catálogo mostra todos, e `geral` avisa a tela.
 * @returns {{itens: object[], modalidade: string | undefined, geral: boolean}}
 */
export function itensDaConta(custos, modalidade) {
  const itens = modalidade ? itensDeCusto(custos, modalidade) : [];
  if (itens.length) return { itens, modalidade, geral: false };
  return { itens: itensDeCusto(custos), modalidade: undefined, geral: true };
}

/** Onde pedir cada valor. Só orientação prática, sem número e sem lei: o que é jurídico vem do catálogo. */
const COMO_ESTIMAR = {
  comissao: "o percentual está no edital e na página do lote.",
  itbi: "pergunte a alíquota e a base de cálculo na prefeitura da cidade do imóvel.",
  registro: "peça o valor ao cartório de registro de imóveis da cidade do imóvel, informando o lance.",
  debitos: "veja no edital o que fica com o comprador e peça os valores a quem cobra: prefeitura, Receita Federal ou condomínio.",
  desocupacao: "peça orçamento a um advogado, dizendo quem ocupa o imóvel. Se ele já estiver vazio, preencha com zero.",
  georreferenciamento: "peça orçamento a um agrimensor da região, com a matrícula em mãos.",
  outros: "depois da visita, peça orçamento da reforma, das cercas e do acesso a quem trabalha na região.",
};

/** Orientação para um item sem valor: a do catálogo (`como_estimar`, opcional) ou a da tela. "" quando não há. */
export function comoEstimar(item) {
  return (typeof item?.como_estimar === "string" && item.como_estimar.trim()) || COMO_ESTIMAR[item?.id] || "";
}

/** Título de um item no meio de uma frase: "Desocupação" vira "desocupação"; siglas ficam como estão. */
function noMeio(titulo) {
  return /^\p{Lu}{2}/u.test(titulo) ? titulo : titulo.charAt(0).toLowerCase() + titulo.slice(1);
}

/** Nomes curtos dos itens do catálogo, para a frase do que ficou fora da soma. Item desconhecido entra pelo título. */
const NOME_CURTO = {
  comissao: ["comissão do leiloeiro"],
  itbi: ["ITBI"],
  registro: ["registro"],
  debitos: ["dívidas do imóvel"],
  desocupacao: ["desocupação"],
  georreferenciamento: ["georreferenciamento", "regularização"],
  outros: ["reforma", "outros gastos"],
};

/**
 * O que a soma deixa de fora por não ter valor, em frase. Nenhum valor é suposto.
 * @returns {{quantos: number, frase: string}} frase "" quando todos têm valor
 */
export function faltaOrcar(itens, valores) {
  const semValor = itens.filter((i) => valorEmUso(i, valores) === null);
  if (semValor.length === 0) return { quantos: 0, frase: "" };
  const nomes = semValor.flatMap((i) => NOME_CURTO[i.id] ?? [noMeio(String(i.titulo ?? ""))]);
  return { quantos: semValor.length, frase: `Fora desta soma: ${juntarNomes(nomes)}.` };
}

/**
 * Rótulo do total: diz se a conta está completa e com que valor ela foi feita.
 * @param {{lance: number, minimo: number | null, maximo: number | null, parcial: boolean, venda: boolean}} p
 */
export function rotuloDoTotal({ lance, minimo, maximo, parcial, venda }) {
  let com = venda ? "com este preço" : "com este lance";
  if (lance === maximo) com = "com o seu máximo";
  else if (lance === minimo) com = venda ? "com o preço de venda" : "com o lance mínimo";
  return `${parcial ? "Soma parcial" : "Total estimado"} ${com}`;
}

/**
 * A conta em uma frase, para quem ouve a tela, sempre com o valor que está no campo: "Com o seu máximo de R$ 900.000, o total estimado é
 * R$ 963.000."
 * @param {{lance: number, total: number, minimo: number | null, maximo: number | null, parcial: boolean, venda: boolean}} p
 */
export function fraseDoTotal({ lance, total, minimo, maximo, parcial, venda }) {
  let inicio = venda ? "Com um preço de" : "Com um lance de";
  if (lance === maximo) inicio = "Com o seu máximo de";
  else if (lance === minimo) inicio = venda ? "Com o preço de venda de" : "Com o lance mínimo de";
  return `${inicio} ${reais(lance)}, ${parcial ? "a soma parcial" : "o total estimado"} é ${reais(total)}.`;
}
