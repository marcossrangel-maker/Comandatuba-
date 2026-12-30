/**
 * Carga dos dados do coletor (contrato de dados, seção 1).
 *
 * No artefato a coleta vem do banco privado (coleção "dados", ver dados-banco.js): os anúncios são de
 * terceiros e não vão como arquivos da página. Se o banco responde e ainda não tem coleta, valem os dados
 * de demonstração embutidos, que são fictícios e levam aviso nas telas. Se o banco não responde, o
 * resultado é erro, com "tentar de novo": dado fictício nunca toma o lugar do dado real.
 *
 * Fora do artefato valem os arquivos do próprio app (imoveis.json, meta.json e mudancas.json, por caminho
 * relativo e sem cache). Se a configuração tiver `fonte_remota` (endereço https de uma pasta com os mesmos
 * arquivos), ela é tentada primeiro, com limite de 6 segundos; se falhar, valem os arquivos do app.
 *
 * carregarDados nunca lança erro: devolve um estado que as telas sabem mostrar.
 */
import { ambiente, fotoValida, urlDoApp, urlSegura, usar } from "./plataforma.js";
import { capaDoImovel, lerColecaoDeDados, montarColeta } from "./dados-banco.js";
import { comAbsorvidos } from "./reunidos.js";
import { normalizarOficial, paraIso } from "../dominio/imovel.js";

const LIMITE_REMOTO_MS = 6000;
const LIMITE_EMBUTIDO_MS = 20000;
const ESPERA_DO_BANCO_MS = 9000;
const LIMITE_DO_BANCO_MS = 12000;
const TENTATIVAS_DE_COLETA_INCOMPLETA = 3;
const PAUSA_DE_COLETA_INCOMPLETA_MS = 1500;
const RE_ID = /^[a-z0-9-]+$/;

/**
 * @typedef {object} DadosCarregados
 * @property {"ok" | "erro"} fase
 * @property {object[]} imoveis imóveis válidos (campos de Imovel.para_dict, com pracas, sinais, fotos e docs sempre como listas
 *   e `oficial` já conferido por normalizarOficial, ou null)
 * @property {Map<string, object>} porId também acha, pelo id antigo, o anúncio que foi reunido a outro (ver reunidos.js)
 * @property {object | null} meta conteúdo de meta.json, ou null se não pôde ser lido
 * @property {object[]} mudancas histórico (vazio quando o arquivo falta)
 * @property {{tipo: "embutido" | "remoto" | "banco", base: string, carregadoEm: string, versao?: string, gravadoEm?: string | null} | null} origem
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

function objetoOuVazio(v) {
  return v !== null && typeof v === "object" && !Array.isArray(v) ? v : {};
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
    relacionados: listaDeTextos(bruto.relacionados).filter((id) => RE_ID.test(id)),
    nota_fatores: listaDeObjetos(bruto.nota_fatores),
    sinais_trechos: objetoOuVazio(bruto.sinais_trechos),
    oficial: normalizarOficial(bruto.oficial),
    capa: null,
  };
}

/** Capa local de uma fonte remota: o caminho é relativo à pasta remota, não ao app. */
function enderecoRemoto(foto, base) {
  if (urlSegura(foto) || !fotoValida(foto)) return foto;
  return new URL(foto, base).href;
}

/**
 * Junta os registros lidos em um estado pronto para as telas.
 * @param {unknown[]} brutos
 * @param {{meta: unknown, mudancas: unknown, origem: object, ajustar?: (imovel: object) => void}} resto
 * @returns {DadosCarregados}
 */
function consolidar(brutos, { meta, mudancas, origem, ajustar }) {
  const imoveis = [];
  const porId = new Map();
  let descartados = 0;
  for (const bruto of brutos) {
    const imovel = normalizarImovel(bruto);
    if (!imovel || porId.has(imovel.id)) {
      descartados++;
      continue;
    }
    if (ajustar) ajustar(imovel);
    imoveis.push(imovel);
    porId.set(imovel.id, imovel);
  }
  return {
    fase: "ok",
    imoveis,
    porId: comAbsorvidos(porId),
    meta: meta !== null && typeof meta === "object" && !Array.isArray(meta) ? meta : null,
    mudancas: listaDeObjetos(mudancas),
    origem,
    descartados,
    erro: null,
  };
}

async function carregarDe(base, tipo, limiteMs) {
  const url = (arquivo) => (tipo === "remoto" ? new URL(arquivo, base).href : urlDoApp(`data/${arquivo}`));
  const [brutos, meta, mudancas] = await Promise.all([
    buscarJson(url("imoveis.json"), limiteMs),
    buscarJson(url("meta.json"), limiteMs).catch(() => null),
    buscarJson(url("mudancas.json"), limiteMs).catch(() => []),
  ]);
  if (!Array.isArray(brutos)) throw new FalhaDeCarga("formato", "imoveis.json não contém uma lista");
  return consolidar(brutos, {
    meta,
    mudancas,
    origem: { tipo, base: tipo === "remoto" ? base : urlDoApp("data/"), carregadoEm: paraIso(Date.now()) },
    ajustar: tipo === "remoto" ? (imovel) => void (imovel.fotos = imovel.fotos.map((foto) => enderecoRemoto(foto, base))) : undefined,
  });
}

const pausa = (ms) => new Promise((resolver) => setTimeout(resolver, ms));

/**
 * Lê a coleta do banco do artefato.
 * @returns {Promise<DadosCarregados | null>} null quando o banco responde e ainda não tem coleta
 */
async function carregarDoBanco() {
  const db = await usar("db", { limiteMs: ESPERA_DO_BANCO_MS });
  if (!db || typeof db.collection !== "function") throw new FalhaDeCarga("rede", "O banco de dados do app não respondeu");
  let coleta = null;
  for (let tentativa = 0; tentativa < TENTATIVAS_DE_COLETA_INCOMPLETA; tentativa++) {
    // "incompleto" quase sempre é uma gravação em andamento: uma pausa curta resolve
    if (tentativa > 0) await pausa(PAUSA_DE_COLETA_INCOMPLETA_MS);
    let leitura;
    try {
      leitura = await lerColecaoDeDados(db, { limiteMs: LIMITE_DO_BANCO_MS });
    } catch {
      throw new FalhaDeCarga("rede", "Sem resposta do banco de dados do app");
    }
    coleta = montarColeta(leitura.documentos);
    if (coleta.situacao !== "incompleto") break;
  }
  if (coleta.situacao === "vazio") return null;
  if (coleta.situacao !== "ok") throw new FalhaDeCarga("formato", coleta.motivo);
  const capas = coleta.capas;
  return consolidar(coleta.imoveis, {
    meta: coleta.meta,
    mudancas: coleta.mudancas,
    origem: { tipo: "banco", base: "", carregadoEm: paraIso(Date.now()), versao: coleta.versao, gravadoEm: coleta.gravadoEm },
    ajustar: (imovel) => {
      // as capas locais do coletor não existem na página: no lugar delas entra a peça da folha de capas
      imovel.fotos = imovel.fotos.filter((foto) => urlSegura(foto) !== null);
      imovel.capa = capaDoImovel(capas, imovel.id);
    },
  });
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

function falha(erro) {
  return {
    ...dadosVazios(),
    fase: "erro",
    erro: {
      tipo: erro instanceof FalhaDeCarga ? erro.tipo : "rede",
      mensagem: erro instanceof Error ? erro.message : "Falha desconhecida ao carregar os dados",
    },
  };
}

/**
 * Carrega os dados do coletor.
 * @param {{fonteRemota?: string | null}} [opcoes] endereço https de uma pasta com os arquivos (opcional, só fora do artefato)
 * @returns {Promise<DadosCarregados>}
 */
export async function carregarDados(opcoes = {}) {
  if (ambiente() === "artefato") {
    try {
      const doBanco = await carregarDoBanco();
      if (doBanco) return doBanco;
    } catch (erro) {
      return falha(erro);
    }
    // banco sem coleta: segue com os dados de demonstração embutidos
  }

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
    return falha(erro);
  }
}
