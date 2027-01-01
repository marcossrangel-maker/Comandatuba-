/**
 * O que ainda falta resolver em um imóvel acompanhado e a data que manda na agenda. Funções puras, usadas
 * pelo Catálogo e por Novidades, para as duas telas dizerem a mesma coisa.
 */
import { lanceDivergente, prazoDe } from "../../dominio/imovel.js";
import { maiuscula, moeda, nomeDoLimite, plural, rotuloSinal, sinaisOrdenados } from "../../dominio/formato.js";
import { datasDivergentes } from "../../ui/cartao-etiquetas.js";

/** Leilões em até tantos dias entram no bloco "Precisa de decisão". */
export const DIAS_DE_DECISAO = 7;

/** Etapas em que o imóvel já saiu da disputa e não pede decisão. */
export const ETAPAS_FORA = ["descartado", "arrematado"];

// prazoDe mora no domínio, para o cartão, a página do imóvel, o Catálogo e as Novidades contarem igual.
export { prazoDe };

/** "Datas divergentes: 31 dez em outro anúncio (Superbid), 1 fev neste. Confira no edital." "" sem divergência. */
export function textoDaDivergencia(prazo, isoDoAnuncio) {
  if (!prazo?.divergente) return "";
  const fonte = typeof prazo.divergente.fonte === "string" ? prazo.divergente.fonte.trim() : "";
  const { etiqueta, texto } = datasDivergentes(prazo, isoDoAnuncio, fonte);
  return `${etiqueta}: ${texto}`;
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
 *          checklist: {feitos: number, total: number | null}, sinais: string[], modalidade?: string}} dados
 * @returns {{tipo: "sem_lance" | "abaixo" | "checklist" | "alerta", texto: string, venda?: boolean}[]}
 */
export function pendenciasDe({ aberto, etapa, lanceMax, lance, checklist, sinais, modalidade }) {
  if (!aberto || ETAPAS_FORA.includes(etapa)) return [];
  const saida = [];
  // Na venda direta não há lance nem mínimo: há o valor da proposta e o preço de venda.
  const venda = modalidade === "venda_direta" ? { venda: true } : {};
  if (lanceMax === null) saida.push({ tipo: "sem_lance", texto: `sem ${nomeDoLimite(modalidade).nome}`, ...venda });
  else if (lance !== null && lanceMax < lance) saida.push({ tipo: "abaixo", texto: venda.venda ? "máximo abaixo do preço" : "máximo abaixo do mínimo", ...venda });
  // Sem a lista de conferência carregada não se sabe quanto falta: nada a dizer.
  if (checklist.total !== null && checklist.feitos < checklist.total) {
    saida.push({ tipo: "checklist", texto: `checklist ${checklist.feitos} de ${checklist.total}` });
  }
  if (sinais.length) saida.push({ tipo: "alerta", texto: plural(sinais.length, "alerta", "alertas") });
  return saida;
}

/**
 * "Sem lance máximo, checklist 0 de 23, ação pendente". Os alertas vão pelo nome, até `quantos`, e o resto em
 * número. É a linha de pendências do cartão do Catálogo e das Novidades; o bloco de decisão usa partesDaDecisao().
 * @returns {string} "" sem pendência
 */
export function textoDasPendencias(pendencias, sinais = [], quantos = 2) {
  const nomes = sinaisOrdenados(sinais).map((s) => rotuloSinal(s).curto.toLowerCase());
  const resto = nomes.length - quantos;
  const alertas = [...nomes.slice(0, quantos), ...(resto > 0 ? [`mais ${plural(resto, "alerta", "alertas")}`] : [])];
  return maiuscula(pendencias.flatMap((p) => (p.tipo === "alerta" ? alertas : [p.texto])).join(", "));
}

/**
 * As pendências do bloco "Precisa de decisão", separadas: o que depende da pessoa e o que é risco do imóvel.
 * @returns {{fazer: string, riscos: string}} "" na parte que não tem nada
 */
export function partesDaDecisao(pendencias, sinais = [], quantos = 3) {
  const fazer = pendencias.flatMap(({ tipo, texto, venda }) => {
    if (tipo === "sem_lance") return [venda ? "definir o valor máximo" : "definir o lance máximo"];
    if (tipo === "abaixo") return [venda ? "rever o valor máximo, abaixo do preço" : "rever o lance máximo, abaixo do mínimo"];
    return tipo === "checklist" ? [`conferir o checklist (${texto.replace("checklist ", "")})`] : [];
  });
  const nomes = sinaisOrdenados(sinais).map((s) => rotuloSinal(s).curto.toLowerCase());
  const resto = nomes.length - quantos;
  return { fazer: fazer.join(", "), riscos: nomes.slice(0, quantos).join(", ") + (resto > 0 ? ` e mais ${resto}` : "") };
}

/**
 * O que ainda falta conferir em quem foi marcado como "Aprovado para lance": checklist e alertas. O lance máximo fica
 * de fora porque textoDaEtapa() já fala dele.
 * @returns {string} "Ainda a conferir: checklist 2 de 24, ação pendente." ou ""
 */
export function textoDoQueFaltaConferir({ etapa, pendencias, sinais }) {
  if (etapa !== "aprovado") return "";
  const falta = textoDasPendencias(pendencias.filter((p) => p.tipo === "checklist" || p.tipo === "alerta"), sinais);
  return falta ? `Ainda a conferir: ${falta.charAt(0).toLowerCase()}${falta.slice(1)}.` : "";
}

/** O que cada etapa quer dizer no app. "Aprovado" depende dos números: ver textoDaEtapa(). */
const SOBRE_A_ETAPA = {
  interesse: "Chamou a atenção e ainda não foi estudado.",
  analise: "Em estudo: documentos, visita e contas em andamento.",
  aprovado: "Estudo feito.",
  lance_dado: "Você já deu lance e acompanha o resultado.",
  arrematado: "Seu lance venceu: não aparece mais entre as decisões.",
  descartado: "Fora da disputa: fica guardado no fim da lista.",
};

/**
 * Frase da etapa na folha do item. Em "Aprovado para lance", confronta o lance máximo com o lance vigente: não diz que
 * dá para dar lance quando o limite não alcança o mínimo.
 * @param {{etapa: string, aberto: boolean, modalidade?: string | null, lanceMax: number | null, lance: number | null}} dados
 * @returns {string}
 */
export function textoDaEtapa({ etapa, aberto, modalidade, lanceMax, lance }) {
  if (etapa !== "aprovado" || !aberto) return SOBRE_A_ETAPA[etapa] ?? "";
  const venda = modalidade === "venda_direta";
  if (lanceMax === null) return venda ? "Defina o seu valor máximo antes de fazer a proposta." : "Defina o seu lance máximo antes do leilão.";
  if (lance === null) return `Estudo feito: seu máximo é ${moeda(lanceMax)}. O anúncio não informa o ${venda ? "preço" : "lance mínimo"}.`;
  if (lanceMax < lance) {
    return venda
      ? `Seu máximo (${moeda(lanceMax)}) está abaixo do preço de venda (${moeda(lance)}).`
      : `Seu máximo (${moeda(lanceMax)}) está abaixo do lance mínimo (${moeda(lance)}): com esse limite não dá para dar lance nesta praça.`;
  }
  return venda ? `Estudo feito: o preço de venda cabe no seu máximo (${moeda(lanceMax)}).` : `Estudo feito: dá para dar lance até o seu máximo (${moeda(lanceMax)}).`;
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
