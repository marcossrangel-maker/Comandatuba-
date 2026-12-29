/**
 * Apoio da calculadora de custos: leitura do que foi digitado e escolha dos itens. Funções puras, sem DOM.
 * As contas ficam em dominio/custos.js; os itens e as notas vêm do catálogo de regras.
 */
import { itensDeCusto } from "../../dominio/custos.js";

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

/** Separa os avisos entre colchetes do resto da nota: [{texto, aviso}]. */
export function partesDaNota(nota) {
  if (typeof nota !== "string" || !nota.trim()) return [];
  return nota
    .split(/(\[[^\]]*\])/)
    .map((parte) => ({ texto: parte.trim(), aviso: parte.startsWith("[") }))
    .filter((parte) => parte.texto);
}
