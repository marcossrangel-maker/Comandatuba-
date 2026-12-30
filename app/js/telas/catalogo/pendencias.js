/**
 * O que ainda falta resolver em um imóvel acompanhado e a data que manda na agenda. Funções puras, usadas
 * pelo Catálogo e por Novidades, para as duas telas dizerem a mesma coisa.
 */
import { deIso, instante, lanceDivergente, proximaDataEfetiva, urgencia } from "../../dominio/imovel.js";
import { dataCurta, maiuscula, moeda, plural, rotuloSinal, sinaisOrdenados } from "../../dominio/formato.js";

/** Leilões em até tantos dias entram no bloco "Precisa de decisão". */
export const DIAS_DE_DECISAO = 7;

/** Etapas em que o imóvel já saiu da disputa e não pede decisão. */
export const ETAPAS_FORA = ["descartado", "arrematado"];

/**
 * Data que vale para a agenda: a mais próxima entre a do anúncio principal e a de outro anúncio do mesmo imóvel.
 * @param {object} imovel
 * @param {{status: string, quando: number | null, praca: object | null, urgencia: object}} sit situacao(imovel, agora)
 * @param {number | string} agora
 * @returns {{iso: string | null, quando: number | null, urgencia: object, divergente: object | null}}
 */
export function prazoDe(imovel, sit, agora) {
  const doAnuncio = { iso: sit.quando === null ? null : sit.praca.data, quando: sit.quando, urgencia: sit.urgencia, divergente: null };
  if (sit.status !== "aberto") return doAnuncio;
  const efetiva = proximaDataEfetiva(imovel, agora);
  if (!efetiva || efetiva.origem !== "divergente") return doAnuncio;
  // Data sem horário vale até o fim do dia: a conta não pode dizer "encerrado" na manhã do leilão.
  const referencia = Math.min(instante(agora), efetiva.quando);
  return {
    iso: efetiva.iso,
    quando: efetiva.quando,
    urgencia: urgencia({ status: "aberto", pracas: [{ data: efetiva.iso }] }, referencia),
    divergente: efetiva.divergente,
  };
}

/** De onde vem a data mostrada, quando ela não é a do anúncio principal. "" nos demais casos. */
export function textoDaDivergencia(prazo, isoDoAnuncio) {
  if (!prazo?.divergente) return "";
  const fonte = typeof prazo.divergente.fonte === "string" ? prazo.divergente.fonte.trim() : "";
  const aqui = deIso(isoDoAnuncio) === null ? "" : ` Neste anúncio: ${dataCurta(isoDoAnuncio)}.`;
  return `Data de outro anúncio do mesmo imóvel${fonte ? ` (${fonte})` : ""}.${aqui} Confirme qual vale.`;
}

/**
 * Lance mínimo menor em outro anúncio do mesmo imóvel, só com o leilão aberto.
 * @returns {{lance_min: number, fonte?: string, url?: string, data?: string | null} | null}
 */
export function outroLanceDe(imovel, sit, agora) {
  return imovel && sit.status === "aberto" ? lanceDivergente(imovel, agora) : null;
}

/** "Outro anúncio com lance menor: R$ 700.000,00 (Superbid)." "" quando não há. */
export function textoDoOutroLance(outro) {
  if (!outro) return "";
  const fonte = typeof outro.fonte === "string" ? outro.fonte.trim() : "";
  return `Outro anúncio com lance menor: ${moeda(outro.lance_min)}${fonte ? ` (${fonte})` : ""}.`;
}

/**
 * Pendências de um imóvel acompanhado, na ordem em que pedem decisão. Vazio quando o leilão não está aberto,
 * quando a etapa já saiu da disputa ou quando está tudo resolvido.
 * @param {{aberto: boolean, etapa?: string, lanceMax: number | null, lance: number | null,
 *          checklist: {feitos: number, total: number | null}, sinais: string[]}} dados
 * @returns {{tipo: "sem_lance" | "abaixo" | "checklist" | "alerta", texto: string}[]}
 */
export function pendenciasDe({ aberto, etapa, lanceMax, lance, checklist, sinais }) {
  if (!aberto || ETAPAS_FORA.includes(etapa)) return [];
  const saida = [];
  if (lanceMax === null) saida.push({ tipo: "sem_lance", texto: "sem lance máximo" });
  else if (lance !== null && lanceMax < lance) saida.push({ tipo: "abaixo", texto: "máximo abaixo do mínimo" });
  // Sem a lista de conferência carregada não se sabe quanto falta: nada a dizer.
  if (checklist.total !== null && checklist.feitos < checklist.total) {
    saida.push({ tipo: "checklist", texto: `checklist ${checklist.feitos} de ${checklist.total}` });
  }
  if (sinais.length) saida.push({ tipo: "alerta", texto: plural(sinais.length, "alerta", "alertas") });
  return saida;
}

/**
 * "Sem lance máximo, checklist 0 de 23, recurso pendente". Os alertas vão pelo nome, até `quantos`, e o resto em
 * número. É o único texto de pendências do app: bloco de decisão, cartão e Novidades dizem a mesma frase.
 * @returns {string} "" sem pendência
 */
export function textoDasPendencias(pendencias, sinais = [], quantos = 2) {
  const nomes = sinaisOrdenados(sinais).map((s) => rotuloSinal(s).curto.toLowerCase());
  const resto = nomes.length - quantos;
  const alertas = [...nomes.slice(0, quantos), ...(resto > 0 ? [`mais ${plural(resto, "alerta", "alertas")}`] : [])];
  return maiuscula(pendencias.flatMap((p) => (p.tipo === "alerta" ? alertas : [p.texto])).join(", "));
}

/**
 * Acompanhados com leilão em até 7 dias e alguma pendência, do mais urgente para o menos.
 * @param {object[]} itens saída de montarItens()
 */
export function precisamDeDecisao(itens) {
  return itens
    .filter((i) => {
      const { dias } = i.prazo.urgencia;
      return !i.fora && i.pendencias.length > 0 && dias !== null && dias <= DIAS_DE_DECISAO;
    })
    .sort((a, b) => a.prazo.quando - b.prazo.quando || (a.id < b.id ? -1 : 1));
}
