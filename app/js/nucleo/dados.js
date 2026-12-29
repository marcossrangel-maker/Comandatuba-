/**
 * Carga dos dados publicados pelo coletor (contrato de dados, seção 1): imoveis.json, meta.json e
 * mudancas.json, sempre por caminho relativo ao app e sem cache.
 *
 * Fora do artefato, se a configuração tiver `fonte_remota` (endereço https de uma pasta com os mesmos
 * arquivos), ela é tentada primeiro, com limite de 6 segundos; se falhar, valem os arquivos do próprio app.
 *
 * carregarDados nunca lança erro: devolve um estado que as telas sabem mostrar.
 */
import { ambiente, fotoValida, urlDoApp, urlSegura } from "./plataforma.js";
import { paraIso } from "../dominio/imovel.js";

const LIMITE_REMOTO_MS = 6000;
const LIMITE_EMBUTIDO_MS = 20000;
const RE_ID = /^[a-z0-9-]+$/;

/**
 * @typedef {object} DadosCarregados
 * @property {"ok" | "erro"} fase
 * @property {object[]} imoveis imóveis válidos (campos de Imovel.para_dict, com pracas, sinais, fotos e docs sempre como listas)
 * @property {Map<string, object>} porId
 * @property {object | null} meta conteúdo de meta.json, ou null se não pôde ser lido
 * @property {object[]} mudancas histórico (vazio quando o arquivo falta)
 * @property {{tipo: "embutido" | "remoto", base: string, carregadoEm: string} | null} origem
 * @property {number} descartados registros ignorados por não terem id válido
 * @property {{tipo: "rede" | "formato", mensagem: string} | null} erro
 */

class FalhaDeCarga extends Error {
  /** @param {"rede" | "formato"} tipo */
  constructor(tipo, mensagem) {
    super(mensagem);
    this.tipo = tipo;
  }
}

async function buscarJson(url, limiteMs) {
  const controle = typeof AbortController !== "undefined" ? new AbortController() : null;
  const relogio = controle ? setTimeout(() => controle.abort(), limiteMs) : null;
  try {
    let resposta;
    let texto;
    try {
      resposta = await fetch(url, { cache: "no-store", signal: controle ? controle.signal : undefined });
      if (resposta.ok) texto = await resposta.text();
    } catch {
      throw new FalhaDeCarga("rede", `Sem resposta ao buscar ${url}`);
    }
    if (!resposta.ok) throw new FalhaDeCarga("rede", `Resposta ${resposta.status} ao buscar ${url}`);
    try {
      return JSON.parse(texto);
    } catch {
      throw new FalhaDeCarga("formato", `O arquivo ${url} não é um JSON válido`);
    }
  } finally {
    if (relogio !== null) clearTimeout(relogio);
  }
}

function listaDeObjetos(v) {
  return Array.isArray(v) ? v.filter((item) => item !== null && typeof item === "object" && !Array.isArray(item)) : [];
}

function listaDeTextos(v) {
  return Array.isArray(v) ? v.filter((item) => typeof item === "string" && item !== "") : [];
}

/**
 * Valida e completa um registro de imóvel. Devolve null quando não há id utilizável.
 * @param {unknown} bruto
 * @returns {object | null}
 */
export function normalizarImovel(bruto) {
  if (bruto === null || typeof bruto !== "object" || Array.isArray(bruto)) return null;
  if (typeof bruto.id !== "string" || !RE_ID.test(bruto.id)) return null;
  return {
    ...bruto,
    titulo: typeof bruto.titulo === "string" ? bruto.titulo : "",
    descricao: typeof bruto.descricao === "string" ? bruto.descricao : "",
    tipo: typeof bruto.tipo === "string" && bruto.tipo ? bruto.tipo : "area_rural",
    modalidade: typeof bruto.modalidade === "string" && bruto.modalidade ? bruto.modalidade : "outro",
    status: typeof bruto.status === "string" && bruto.status ? bruto.status : "aberto",
    pracas: listaDeObjetos(bruto.pracas),
    sinais: listaDeTextos(bruto.sinais),
    fotos: listaDeTextos(bruto.fotos),
    docs: listaDeObjetos(bruto.docs),
    outras_fontes: listaDeObjetos(bruto.outras_fontes),
    nota_fatores: listaDeObjetos(bruto.nota_fatores),
  };
}

/** Capa local de uma fonte remota: o caminho é relativo à pasta remota, não ao app. */
function enderecoRemoto(foto, base) {
  if (urlSegura(foto) || !fotoValida(foto)) return foto;
  return new URL(foto, base).href;
}

async function carregarDe(base, tipo, limiteMs) {
  const url = (arquivo) => (tipo === "remoto" ? new URL(arquivo, base).href : urlDoApp(`data/${arquivo}`));
  const [brutos, meta, mudancas] = await Promise.all([
    buscarJson(url("imoveis.json"), limiteMs),
    buscarJson(url("meta.json"), limiteMs).catch(() => null),
    buscarJson(url("mudancas.json"), limiteMs).catch(() => []),
  ]);
  if (!Array.isArray(brutos)) throw new FalhaDeCarga("formato", "imoveis.json não contém uma lista");

  const imoveis = [];
  const porId = new Map();
  let descartados = 0;
  for (const bruto of brutos) {
    const imovel = normalizarImovel(bruto);
    if (imovel && tipo === "remoto") imovel.fotos = imovel.fotos.map((foto) => enderecoRemoto(foto, base));
    if (!imovel || porId.has(imovel.id)) {
      descartados++;
      continue;
    }
    imoveis.push(imovel);
    porId.set(imovel.id, imovel);
  }
  return {
    fase: "ok",
    imoveis,
    porId,
    meta: meta !== null && typeof meta === "object" && !Array.isArray(meta) ? meta : null,
    mudancas: listaDeObjetos(mudancas),
    origem: { tipo, base: tipo === "remoto" ? base : urlDoApp("data/"), carregadoEm: paraIso(Date.now()) },
    descartados,
    erro: null,
  };
}

/** Estado inicial, antes da primeira carga. */
export function dadosVazios() {
  return {
    fase: "carregando",
    imoveis: [],
    porId: new Map(),
    meta: null,
    mudancas: [],
    origem: null,
    descartados: 0,
    erro: null,
  };
}

/**
 * Carrega os dados do coletor.
 * @param {{fonteRemota?: string | null}} [opcoes] endereço https de uma pasta com os arquivos (opcional)
 * @returns {Promise<DadosCarregados>}
 */
export async function carregarDados(opcoes = {}) {
  let remota = ambiente() === "artefato" ? null : urlSegura(opcoes.fonteRemota);
  if (remota && !remota.endsWith("/")) remota += "/";

  if (remota) {
    try {
      return await carregarDe(remota, "remoto", LIMITE_REMOTO_MS);
    } catch {
      /* fonte remota indisponível: segue com os arquivos do próprio app */
    }
  }
  try {
    return await carregarDe("", "embutido", LIMITE_EMBUTIDO_MS);
  } catch (erro) {
    return {
      ...dadosVazios(),
      fase: "erro",
      erro: {
        tipo: erro instanceof FalhaDeCarga ? erro.tipo : "rede",
        mensagem: erro instanceof Error ? erro.message : "Falha desconhecida ao carregar os dados",
      },
    };
  }
}
