/**
 * Contas do cartão de imóvel: linha de dados, evento, desconto e etiquetas. Funções puras, testadas em
 * app/tests/unidade/cartao.test.mjs.
 */
import { dataDivergente, temConstrucao } from "../dominio/imovel.js";
import {
  area,
  dataNumerica,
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
 * Nome do evento sobre a imagem: "1ª praça", "Venda direta", "Licitação".
 * @returns {string} "" em leilão encerrado, ou sem praça registrada (só a venda direta dispensa a praça)
 */
export function eventoDoCartao(imovel, { aberto, praca }) {
  if (!aberto || (!praca && imovel.modalidade !== "venda_direta")) return "";
  return rotuloDoEvento(imovel, praca);
}

/**
 * Desconto sobre a avaliação em duas versões: a comprida, quando o cartão tem largura, e a curta, que o cartão
 * completa para leitores de tela. Sem sinal de mais ou menos: "-70% da avaliação" se lia como o preço.
 * @returns {{longo: string, curto: string} | null}
 */
export function textoDoDesconto(desagio) {
  if (typeof desagio !== "number" || !Number.isFinite(desagio)) return null;
  const inteiro = Math.round(desagio);
  if (inteiro === 0) return null;
  const curto = `${Math.abs(inteiro)}% ${inteiro > 0 ? "abaixo" : "acima"}`;
  return { longo: `${curto} da avaliação`, curto };
}

/** Data mais próxima vista em outro anúncio do mesmo imóvel: "Outro anúncio: 31/12". "" quando não há. */
export function avisoDeOutraData(imovel, { agora, aberto }) {
  const outra = aberto ? dataDivergente(imovel, agora) : null;
  const dia = outra ? dataNumerica(outra.data).slice(0, 5) : "";
  return dia ? `Outro anúncio: ${dia}` : "";
}

/** Cômodos também dizem que há casa. "Quartos" só no plural: "um quarto do imóvel" é fração. */
const RE_CASA =
  /\b(casas?|sede|residenci(a|as|al|ais)|moradias?|sobrados?|edicula|chale|dormitorios?|suites?|quartos|cozinhas?|banheiros?)\b/;
/** Lugares com "casa" ou "sede" no nome não são casas, e "três quartos do imóvel" é fração. */
const RE_LUGAR = /\bcasa (branca|verde)\b|\bsede d[oae]s? (municipio|comarca|distrito|juizo|cidade)\b|\bquartos? d[oae]s? (imove[li]s?|area|gleba|terreno|lote|propriedade|sitio|chacara|fazenda)\b/g;

/**
 * "Com casa" só quando o anúncio fala em casa, sede, residência ou nos cômodos dela; galpão, estábulo e área construída sem
 * descrição são "Com construção".
 * @returns {string} "" quando o anúncio não diz que há construção
 */
export function etiquetaDeConstrucao(imovel) {
  if (temConstrucao(imovel) !== true) return "";
  const texto = semAcento(`${imovel.titulo ?? ""} ${imovel.descricao ?? ""}`).replace(RE_LUGAR, " ");
  return RE_CASA.test(texto) ? "Com casa" : "Com construção";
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
