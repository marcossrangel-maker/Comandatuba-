/**
 * Imagens de um imóvel que este ambiente pode mostrar.
 *
 * Quando os dados vêm do banco do artefato, cada imóvel pode ter `capa`: uma peça de uma folha de capas
 * (mosaico guardado como arquivo do artefato, ver dados-banco.js). Ela vem primeiro. Depois vêm as fotos
 * do anúncio que o ambiente deixa carregar (plataforma.fotosExibiveis).
 */
import { fotosExibiveis } from "./plataforma.js";

const RE_URL_DE_FOLHA = /^\/_blob\/[A-Za-z0-9_-]{8,128}$/;

function inteiro(v, minimo, maximo) {
  return Number.isInteger(v) && v >= minimo && v <= maximo;
}

/**
 * Confere uma peça de folha (resultado de dados-banco.capaDoImovel).
 * @param {unknown} capa
 * @returns {{url: string, colunas: number, linhas: number, coluna: number, linha: number, largura: number, altura: number} | null}
 */
export function pecaValida(capa) {
  if (capa === null || typeof capa !== "object" || Array.isArray(capa)) return null;
  const { url, colunas, linhas, coluna, linha, largura, altura } = /** @type {any} */ (capa);
  if (typeof url !== "string" || !RE_URL_DE_FOLHA.test(url)) return null;
  if (!inteiro(colunas, 1, 40) || !inteiro(linhas, 1, 40)) return null;
  if (!inteiro(coluna, 0, colunas - 1) || !inteiro(linha, 0, linhas - 1)) return null;
  if (!inteiro(largura, 16, 4000) || !inteiro(altura, 16, 4000)) return null;
  return { url, colunas, linhas, coluna, linha, largura, altura };
}

/**
 * @typedef {object} ImagemDeImovel
 * @property {string} chave identifica a imagem na lista (serve de key e para marcar as que falharam)
 * @property {string} url endereço da foto, ou da folha de capas quando `peca` existe
 * @property {ReturnType<typeof pecaValida>} peca recorte da folha, ou null para uma foto comum
 */

/**
 * @param {{capa?: unknown, fotos?: unknown} | null | undefined} imovel
 * @returns {ImagemDeImovel[]}
 */
export function imagensExibiveis(imovel) {
  const lista = [];
  const peca = imovel ? pecaValida(imovel.capa) : null;
  if (peca) lista.push({ chave: `${peca.url}#${peca.coluna},${peca.linha}`, url: peca.url, peca });
  for (const url of fotosExibiveis(imovel)) lista.push({ chave: url, url, peca: null });
  return lista;
}

/**
 * Atributos do recorte em SVG: a área da peça dentro da folha, com meio pixel de folga para a peça
 * vizinha não aparecer na borda.
 * @param {NonNullable<ReturnType<typeof pecaValida>>} peca
 * @returns {{viewBox: string, larguraDaFolha: number, alturaDaFolha: number}}
 */
export function recorteDaPeca(peca) {
  const x = peca.coluna * peca.largura + 0.5;
  const y = peca.linha * peca.altura + 0.5;
  return {
    viewBox: `${x} ${y} ${peca.largura - 1} ${peca.altura - 1}`,
    larguraDaFolha: peca.colunas * peca.largura,
    alturaDaFolha: peca.linhas * peca.altura,
  };
}
