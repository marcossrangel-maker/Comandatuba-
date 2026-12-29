/**
 * Malha municipal de São Paulo (app/ref/sp-mapa.json) e nomes dos municípios (app/ref/municipios.json).
 *
 * A vinheta de mapa de cada cartão é um recorte dessa malha centrado no município do imóvel. Aqui ficam
 * a carga (uma vez só), a caixa de cada forma e o cálculo do recorte, com cache por município.
 * A parte de geometria não depende do navegador e é testada em app/tests/unidade/mapa.test.mjs.
 */
import { urlDoApp } from "./plataforma.js";

/** Tamanho do recorte em unidades do mapa (cerca de 148 x 92 km) e proporção da vinheta. */
export const RECORTE_LARGURA = 160;
export const RECORTE_PROPORCAO = 1.6;

/** Caixa [x0, y0, x1, y1] de um caminho SVG feito só de M, L e Z com coordenadas absolutas. */
export function caixaDoCaminho(d) {
  const numeros = String(d).match(/-?\d+(?:\.\d+)?/g);
  if (!numeros || numeros.length < 2) return null;
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (let i = 0; i + 1 < numeros.length; i += 2) {
    const x = Number(numeros[i]);
    const y = Number(numeros[i + 1]);
    if (x < x0) x0 = x;
    if (x > x1) x1 = x;
    if (y < y0) y0 = y;
    if (y > y1) y1 = y;
  }
  return [x0, y0, x1, y1];
}

/**
 * Prepara o conteúdo de sp-mapa.json: calcula a caixa de cada forma e indexa por código IBGE.
 * @param {{viewBox: number[], capital: {x: number, y: number}, km_por_unidade: number,
 *          formas: Array<{i: number, x: number, y: number, d: string}>}} bruto
 */
export function prepararMapa(bruto) {
  if (!bruto || !Array.isArray(bruto.formas) || !Array.isArray(bruto.viewBox)) return null;
  const formas = [];
  const porIbge = new Map();
  for (const f of bruto.formas) {
    if (!f || typeof f.d !== "string") continue;
    const caixa = caixaDoCaminho(f.d);
    if (!caixa) continue;
    const forma = { i: Number(f.i), x: Number(f.x), y: Number(f.y), d: f.d, caixa };
    formas.push(forma);
    porIbge.set(forma.i, forma);
  }
  return {
    largura: Number(bruto.viewBox[0]),
    altura: Number(bruto.viewBox[1]),
    capital: { x: Number(bruto.capital?.x), y: Number(bruto.capital?.y) },
    kmPorUnidade: Number(bruto.km_por_unidade),
    formas,
    porIbge,
    recortes: new Map(),
    estado: null,
  };
}

function arredondar(n) {
  return Math.round(n * 10) / 10;
}

/**
 * Recorte da malha centrado em um município.
 *
 * @param {ReturnType<typeof prepararMapa>} mapa
 * @param {number} ibge
 * @param {{proporcao?: number, largura?: number}} [opcoes] proporção largura/altura e largura base do recorte
 * @returns {{
 *   caixa: [number, number, number, number],  // x, y, largura, altura (viewBox do SVG)
 *   destaque: string,                         // caminho do município
 *   vizinhos: string,                         // caminhos dos demais municípios visíveis, concatenados
 *   sede: {x: number, y: number},
 *   capital: {dentro: boolean, x: number, y: number, angulo: number, km: number},
 *   escalaKm: number                          // quantos km cabem na largura do recorte
 * } | null} null quando o município não está na malha
 */
export function recorte(mapa, ibge, opcoes = {}) {
  if (!mapa) return null;
  const forma = mapa.porIbge.get(Number(ibge));
  if (!forma) return null;
  const proporcao = opcoes.proporcao ?? RECORTE_PROPORCAO;
  const larguraBase = opcoes.largura ?? RECORTE_LARGURA;
  const chave = `${forma.i}|${proporcao}|${larguraBase}`;
  const guardado = mapa.recortes.get(chave);
  if (guardado) return guardado;

  const [x0, y0, x1, y1] = forma.caixa;
  const alturaBase = larguraBase / proporcao;
  // Município grande: amplia o recorte para ele ocupar no máximo cerca de metade da vinheta.
  const fator = Math.max(1, (x1 - x0) / (larguraBase * 0.5), (y1 - y0) / (alturaBase * 0.56));
  const largura = larguraBase * fator;
  const altura = alturaBase * fator;
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;
  const esquerda = cx - largura / 2;
  const topo = cy - altura / 2;
  const direita = esquerda + largura;
  const base = topo + altura;

  let vizinhos = "";
  for (const f of mapa.formas) {
    if (f === forma) continue;
    const c = f.caixa;
    if (c[2] < esquerda || c[0] > direita || c[3] < topo || c[1] > base) continue;
    vizinhos += f.d;
  }

  const cap = mapa.capital;
  const dentro = cap.x >= esquerda && cap.x <= direita && cap.y >= topo && cap.y <= base;
  const resultado = {
    caixa: [arredondar(esquerda), arredondar(topo), arredondar(largura), arredondar(altura)],
    destaque: forma.d,
    vizinhos,
    sede: { x: forma.x, y: forma.y },
    capital: {
      dentro,
      x: cap.x,
      y: cap.y,
      angulo: (Math.atan2(cap.y - cy, cap.x - cx) * 180) / Math.PI,
      km: Math.hypot(cap.x - forma.x, cap.y - forma.y) * mapa.kmPorUnidade,
    },
    escalaKm: largura * mapa.kmPorUnidade,
  };
  mapa.recortes.set(chave, resultado);
  return resultado;
}

/**
 * Contorno do estado inteiro (todas as formas em um caminho só), para quando o município é desconhecido.
 * @returns {{caixa: [number, number, number, number], formas: string} | null}
 */
export function estadoInteiro(mapa) {
  if (!mapa) return null;
  if (!mapa.estado) {
    mapa.estado = {
      caixa: [0, 0, mapa.largura, mapa.altura],
      formas: mapa.formas.map((f) => f.d).join(""),
    };
  }
  return mapa.estado;
}

/* ------------------------------------------------------------------ carga (uma vez) */

let promessaDoMapa = null;
let mapaPronto = null;

/**
 * Carrega e prepara a malha uma única vez. Resolve null se o arquivo não puder ser lido (a vinheta
 * mostra um fundo liso nesse caso).
 * @returns {Promise<ReturnType<typeof prepararMapa>>}
 */
export function carregarMapa() {
  if (!promessaDoMapa) {
    promessaDoMapa = fetch(urlDoApp("ref/sp-mapa.json"))
      .then((r) => (r.ok ? r.json() : null))
      .then((bruto) => {
        mapaPronto = prepararMapa(bruto);
        return mapaPronto;
      })
      .catch(() => null);
  }
  return promessaDoMapa;
}

/** Malha já carregada, ou null se ainda não chegou. */
export function mapaCarregado() {
  return mapaPronto;
}

let promessaDosMunicipios = null;
let municipiosProntos = null;

/**
 * Prepara a lista de municípios para busca por nome.
 * @param {Array<{ibge: number, nome: string, mesorregiao: string, dist_capital_km: number}>} lista
 */
export function prepararMunicipios(lista) {
  const validos = (Array.isArray(lista) ? lista : []).filter(
    (m) => m && Number.isInteger(m.ibge) && typeof m.nome === "string" && m.nome,
  );
  const porIbge = new Map(validos.map((m) => [m.ibge, m]));
  const mesorregioes = [...new Set(validos.map((m) => m.mesorregiao).filter((t) => typeof t === "string" && t))].sort(
    (a, b) => a.localeCompare(b, "pt-BR"),
  );
  const ordenados = [...validos].sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
  return { lista: ordenados, porIbge, mesorregioes };
}

/**
 * Carrega os 645 municípios (ibge, nome, mesorregiao, dist_capital_km) uma única vez.
 * Resolve uma lista vazia se o arquivo não puder ser lido.
 * @returns {Promise<ReturnType<typeof prepararMunicipios>>}
 */
export function carregarMunicipios() {
  if (!promessaDosMunicipios) {
    promessaDosMunicipios = fetch(urlDoApp("ref/municipios.json"))
      .then((r) => (r.ok ? r.json() : []))
      .catch(() => [])
      .then((lista) => {
        municipiosProntos = prepararMunicipios(lista);
        return municipiosProntos;
      });
  }
  return promessaDosMunicipios;
}

/** Municípios já carregados, ou null se ainda não chegaram. */
export function municipiosCarregados() {
  return municipiosProntos;
}
