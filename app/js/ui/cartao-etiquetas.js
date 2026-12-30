/**
 * Contas do cartão de imóvel: linha de dados, evento, desconto e etiquetas. Funções puras, testadas em
 * app/tests/unidade/cartao.test.mjs.
 */
import { temConstrucao } from "../dominio/imovel.js";
import {
  area,
  areaConstruida,
  dataCurta,
  distancia,
  rotuloDoEvento,
  rotuloModalidade,
  rotuloSinal,
  semAcento,
  sinaisOrdenados,
} from "../dominio/formato.js";

/** Abaixo disto a coleta não tem certeza de que o imóvel é rural. */
export const CONFIANCA_RURAL_MINIMA = 0.6;
/** Etiquetas de alerta à mostra no cartão; as demais viram "+N". */
export const MAXIMO_DE_ALERTAS = 2;

/** Partes da linha de dados: área, distância e modalidade. A venda direta já está escrita sobre a imagem. */
export function linhaDeDados(imovel, evento) {
  const { modalidade } = imovel;
  const mostrar = modalidade && modalidade !== "outro" && rotuloModalidade(modalidade) !== evento;
  return [area(imovel.area_ha), distancia(imovel.dist_capital_km), mostrar ? rotuloModalidade(modalidade).toLowerCase() : ""].filter(
    Boolean,
  );
}

/**
 * Nome do evento sobre a imagem: "2ª praça", "Venda direta", "Licitação".
 * @param {object} imovel
 * @param {{aberto: boolean, praca: object | null, divergente?: object | null}} situacao divergente: a data mostrada
 *   é de outro anúncio (prazoDe), e o número da praça deste não se refere a ela
 * @returns {string} "" em leilão encerrado, sem praça registrada (só a venda direta dispensa a praça) e quando a
 *   única data tem n = 1: o número é da coleta, não do anúncio
 */
export function eventoDoCartao(imovel, { aberto, praca, divergente = null }) {
  if (!aberto) return "";
  if (imovel.modalidade !== "venda_direta") {
    if (!praca || divergente) return "";
    if (praca.n === 1 && (imovel.pracas ?? []).length < 2) return "";
  }
  return rotuloDoEvento(imovel, praca);
}

/**
 * Desconto sobre a avaliação em duas versões: a curta, ao lado do valor da avaliação, e a comprida, quando esse
 * valor não está na linha. Sem sinal de mais ou menos: "-70% da avaliação" se lia como o preço.
 * @returns {{longo: string, curto: string} | null}
 */
export function textoDoDesconto(desagio) {
  if (typeof desagio !== "number" || !Number.isFinite(desagio)) return null;
  const inteiro = Math.round(desagio);
  if (inteiro === 0) return null;
  const curto = `${Math.abs(inteiro)}% ${inteiro > 0 ? "abaixo" : "acima"}`;
  return { longo: `${curto} da avaliação`, curto };
}

/** "1 fev": o dia e o mês de dataCurta(), sem o dia da semana nem a hora. */
const diaEMes = (iso) => dataCurta(iso).replace(/^[^,]*, /, "").replace(/ · .*$/, "");

/**
 * As duas datas, quando outro anúncio do mesmo imóvel marca o leilão antes: de onde vem cada uma e o que fazer.
 * @param {{iso: string | null, divergente: object | null}} prazo prazoDe(imovel, situacao, agora)
 * @param {string | null | undefined} isoDoAnuncio data da próxima praça deste anúncio
 * @param {string} [fonte] site do outro anúncio, onde há espaço para dizer
 * @returns {{etiqueta: string, texto: string} | null} texto: "31 dez em outro anúncio, 1 fev neste. Confira no edital."
 */
export function datasDivergentes(prazo, isoDoAnuncio, fonte = "") {
  if (!prazo?.divergente) return null;
  const aqui = diaEMes(isoDoAnuncio);
  return {
    etiqueta: "Datas divergentes",
    texto: `${diaEMes(prazo.iso)} em outro anúncio${fonte ? ` (${fonte})` : ""}${aqui ? `, ${aqui} neste` : ""}. Confira no edital.`,
  };
}

/** Cômodos também dizem que há casa. "Quartos" só no plural: "um quarto do imóvel" é fração. */
const RE_CASA =
  /\b(casas?|sede|residenci(a|as|al|ais)|moradias?|sobrados?|edicula|chale|dormitorios?|suites?|quartos|cozinhas?|banheiros?)\b/;
/** Lugares com "casa" ou "sede" no nome não são casas, e "três quartos do imóvel" é fração. */
const RE_LUGAR = /\bcasa (branca|verde)\b|\bsede d[oae]s? (municipio|comarca|distrito|juizo|cidade)\b|\bquartos? d[oae]s? (imove[li]s?|area|gleba|terreno|lote|propriedade|sitio|chacara|fazenda)\b/g;

/**
 * "Com casa" só quando o anúncio fala em casa, sede, residência ou nos cômodos dela. Sem isso vale a área construída
 * ("Construção de 125 m²") e, sem a área, "Com construção" (galpão, estábulo).
 * @returns {string} "" quando o anúncio não diz que há construção
 */
export function etiquetaDeConstrucao(imovel) {
  if (temConstrucao(imovel) !== true) return "";
  const texto = semAcento(`${imovel.titulo ?? ""} ${imovel.descricao ?? ""}`).replace(RE_LUGAR, " ");
  if (RE_CASA.test(texto)) return "Com casa";
  const metros = areaConstruida(imovel.area_construida_m2);
  return metros ? `Construção de ${metros}` : "Com construção";
}

/**
 * Etiquetas do pé do cartão. "Rural a confirmar" conta como alerta, ao lado dos pontos de atenção.
 * @returns {{construcao: string, alertas: Array<{chave: string, texto: string, tom: string}>, outros: number}}
 */
export function etiquetasDoCartao(imovel) {
  const alertas = sinaisOrdenados(imovel.sinais).map((s) => ({ chave: s, texto: rotuloSinal(s).curto, tom: "atencao" }));
  const confianca = imovel.confianca_rural;
  if (typeof confianca === "number" && confianca < CONFIANCA_RURAL_MINIMA) {
    alertas.unshift({ chave: "rural", texto: "Rural a confirmar", tom: "contorno" });
  }
  return {
    construcao: etiquetaDeConstrucao(imovel),
    alertas: alertas.slice(0, MAXIMO_DE_ALERTAS),
    outros: Math.max(0, alertas.length - MAXIMO_DE_ALERTAS),
  };
}
