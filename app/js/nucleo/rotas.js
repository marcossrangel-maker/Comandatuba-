/**
 * Rotas do app por fragmento simples (#nome), como a plataforma de artefatos exige: só letras ASCII,
 * dígitos e hífens, nunca "#/a/b" nem "#k=v".
 *
 * Rotas: #explorar (padrão), #catalogo, #novidades, #ajustes, #buscas, #imovel-<id>, #dd-<id>.
 * Os ids de imóvel só têm [a-z0-9-], então cabem no fragmento sem codificação.
 */
import { useEffect, useState } from "../lib/preact-htm.js";

const janela = typeof window !== "undefined" ? window : null;

export const ROTAS_SIMPLES = ["explorar", "catalogo", "novidades", "ajustes", "buscas"];
export const ROTAS_COM_ID = ["imovel", "dd"];
const ROTA_PADRAO = "explorar";
const RE_FRAGMENTO = /^[a-z0-9-]+$/;

/**
 * Interpreta um fragmento. Fragmento vazio ou desconhecido vale como a rota padrão.
 * @param {string} hash "#imovel-demo-001", "catalogo", ""...
 * @returns {{nome: string, id: string | null, hash: string}} hash já na forma canônica ("#explorar")
 */
export function interpretar(hash) {
  const texto = String(hash ?? "").replace(/^#/, "");
  if (RE_FRAGMENTO.test(texto)) {
    if (ROTAS_SIMPLES.includes(texto)) return { nome: texto, id: null, hash: `#${texto}` };
    for (const prefixo of ROTAS_COM_ID) {
      if (texto.startsWith(`${prefixo}-`) && texto.length > prefixo.length + 1) {
        return { nome: prefixo, id: texto.slice(prefixo.length + 1), hash: `#${texto}` };
      }
    }
  }
  return { nome: ROTA_PADRAO, id: null, hash: `#${ROTA_PADRAO}` };
}

/**
 * Fragmento de uma rota, para usar em href.
 * @param {string} nome
 * @param {string | null} [id]
 * @returns {string} "#catalogo", "#imovel-demo-001"
 */
export function hrefDe(nome, id = null) {
  return id ? `#${nome}-${id}` : `#${nome}`;
}

/** Rotas que têm aba própria na barra (as demais são telas internas). */
const ABAS_PRINCIPAIS = ["explorar", "catalogo", "novidades", "ajustes"];

let atual = interpretar(janela ? janela.location.hash : "");
/** Fragmentos visitados nesta sessão, para saber se "voltar" tem para onde ir. */
let pilha = [atual.hash];
let ultimaFoiRetorno = false;
/** Quantas vezes a rota mudou: diz a voltar() se o navegador já obedeceu. */
let navegacoes = 0;
const ouvintes = new Set();
const antesDeSair = new Set();
const posicoes = new Map();

function mudarPara(hash, modo) {
  const nova = interpretar(hash);
  if (nova.hash === atual.hash) return;
  for (const fn of [...antesDeSair]) {
    try {
      fn(atual);
    } catch {
      /* quem guarda rolagem não pode impedir a navegação */
    }
  }
  if (modo === "substituir") {
    pilha[pilha.length - 1] = nova.hash;
    ultimaFoiRetorno = false;
  } else if (pilha.length >= 2 && pilha[pilha.length - 2] === nova.hash) {
    // Voltou para onde estava antes (botão voltar do aparelho ou do app).
    pilha.pop();
    ultimaFoiRetorno = true;
  } else {
    pilha.push(nova.hash);
    if (pilha.length > 60) pilha = pilha.slice(-60);
    ultimaFoiRetorno = false;
  }
  atual = nova;
  navegacoes += 1;
  for (const fn of [...ouvintes]) {
    try {
      fn(atual);
    } catch {
      /* um ouvinte com erro não derruba os outros */
    }
  }
}

let guardaDeVolta = null;

/**
 * Última defesa do voltar com folha aberta, para navegador que recusa entradas novas no histórico (ver
 * ui/Folha.js). É consultada quando o endereço volta sozinho para a tela anterior; se devolver true, o app
 * fica onde está e o endereço é reposto.
 * @param {() => boolean} fn
 */
export function definirGuardaDeVolta(fn) {
  guardaDeVolta = fn;
}

if (janela) {
  janela.addEventListener("hashchange", () => {
    const nova = interpretar(janela.location.hash).hash;
    if (nova !== atual.hash && nova === pilha[pilha.length - 2] && guardaDeVolta?.()) {
      janela.location.hash = atual.hash;
      return;
    }
    mudarPara(nova, "externo");
  });
}

/** @returns {{nome: string, id: string | null, hash: string}} */
export function rotaAtual() {
  return atual;
}

/**
 * Aba de onde a pessoa chegou à tela atual: a última visitada entre as principais.
 * @returns {string | null} null quando o app abriu direto em uma tela interna
 */
export function abaDeOrigem() {
  for (let i = pilha.length - 1; i >= 0; i -= 1) {
    const { nome } = interpretar(pilha[i]);
    if (ABAS_PRINCIPAIS.includes(nome)) return nome;
  }
  return null;
}

/**
 * Vai para uma rota.
 * @param {string} destino "catalogo", "imovel-demo-001" ou já com "#"
 * @param {{substituir?: boolean}} [opcoes] substituir: troca a entrada atual do histórico em vez de criar outra
 */
export function navegar(destino, opcoes = {}) {
  const nova = interpretar(destino);
  if (nova.hash === atual.hash) return;
  mudarPara(nova.hash, opcoes.substituir ? "substituir" : "empurrar");
  if (!janela) return;
  try {
    if (opcoes.substituir) janela.location.replace(nova.hash);
    else janela.location.hash = nova.hash;
  } catch {
    /* sem acesso ao endereço: a rota já mudou dentro do app */
  }
}

/**
 * Volta para a tela anterior. Sem tela anterior nesta sessão (o app abriu direto aqui), vai para `padrao`.
 * @param {string} [padrao]
 */
export function voltar(padrao = ROTA_PADRAO) {
  if (pilha.length < 2 || !janela) {
    navegar(padrao, { substituir: true });
    return;
  }
  const esperado = pilha[pilha.length - 2];
  const antes = navegacoes;
  try {
    janela.history.back();
  } catch {
    navegar(esperado);
    return;
  }
  // Se o histórico do navegador não obedecer (iframe restrito), a rota muda assim mesmo. Se ela já mudou,
  // a volta aconteceu: agir de novo desfaria a aba que a pessoa tocou em seguida.
  setTimeout(() => {
    if (navegacoes === antes) navegar(esperado);
  }, 400);
}

/**
 * @param {(rota: ReturnType<typeof rotaAtual>) => void} fn
 * @returns {() => void}
 */
export function assinarRota(fn) {
  ouvintes.add(fn);
  return () => ouvintes.delete(fn);
}

/**
 * Chamada logo antes de sair de uma rota (recebe a rota que está sendo deixada).
 * @returns {() => void}
 */
export function aoSairDaRota(fn) {
  antesDeSair.add(fn);
  return () => antesDeSair.delete(fn);
}

/** Posição de rolagem guardada por rota, para devolver a pessoa ao ponto onde estava. */
export const rolagem = {
  /** @param {string} hash @param {number} topo */
  guardar(hash, topo) {
    if (typeof topo === "number" && Number.isFinite(topo)) posicoes.set(interpretar(hash).hash, Math.max(0, Math.round(topo)));
  },
  /** @returns {number} 0 quando não há posição guardada */
  obter(hash) {
    return posicoes.get(interpretar(hash).hash) ?? 0;
  },
  /** @returns {Record<string, number>} */
  tudo() {
    return Object.fromEntries(posicoes);
  },
  /** @param {unknown} guardadas objeto {fragmento: topo} vindo do instantâneo de recarga */
  restaurar(guardadas) {
    if (!guardadas || typeof guardadas !== "object") return;
    for (const [hash, topo] of Object.entries(guardadas)) this.guardar(hash, Number(topo));
  },
};

/**
 * Posição de rolagem a aplicar ao entrar na rota atual: a guardada, quando é um retorno ou uma das abas
 * principais; o topo, quando é uma tela nova (detalhe de imóvel aberto agora).
 * @returns {number}
 */
export function rolagemAoEntrar() {
  if (ultimaFoiRetorno || ROTAS_SIMPLES.includes(atual.nome)) return rolagem.obter(atual.hash);
  return 0;
}

/**
 * Hook: rota atual, atualizada a cada navegação.
 * @returns {{nome: string, id: string | null, hash: string}}
 */
export function usarRota() {
  const [rota, definir] = useState(atual);
  useEffect(() => {
    definir(atual);
    return assinarRota(definir);
  }, []);
  return rota;
}
