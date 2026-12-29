/**
 * Catálogo jurídico da due diligence (data/regras.json): textos dos pontos de atenção, base legal,
 * lista de conferência antes do lance e itens da estimativa de custos.
 *
 * Toda informação jurídica mostrada pelo app sai daqui. As telas não escrevem texto jurídico próprio.
 * carregarRegras nunca lança erro: devolve null quando o arquivo não pôde ser lido, e a tela diz isso.
 */
import { urlDoApp } from "./plataforma.js";
import { useEffect, useState } from "../lib/preact-htm.js";

const LIMITE_MS = 20000;
let promessa = null;
let carregado = null;

/**
 * @typedef {object} Catalogo
 * @property {object[]} regras lista de regras (docs/due-diligence.md, seção 5)
 * @property {Map<string, object>} porId regra por id
 * @property {Map<string, object>} porSinal regra por sinal do imóvel
 * @property {object[]} checklist itens de conferência antes do lance
 * @property {{aviso: string, itens: object[], parcelamento_judicial: object} | null} custos
 * @property {{verificado: string, nao_verificado: string, fonte_oficial: string}} legenda
 * @property {string} aviso aviso geral a mostrar junto das referências
 * @property {string} conferidoEm data ISO da conferência das referências
 */

/** Monta os índices a partir do JSON bruto. Devolve null se o formato não for o esperado. */
export function prepararRegras(bruto) {
  if (!bruto || typeof bruto !== "object" || !Array.isArray(bruto.regras)) return null;
  const regras = bruto.regras.filter((r) => r && typeof r.id === "string" && typeof r.titulo === "string");
  const porId = new Map();
  const porSinal = new Map();
  for (const r of regras) {
    r.base_legal = Array.isArray(r.base_legal) ? r.base_legal : [];
    r.jurisprudencia = Array.isArray(r.jurisprudencia) ? r.jurisprudencia : [];
    r.confirmar = Array.isArray(r.confirmar) ? r.confirmar : [];
    r.modalidades = Array.isArray(r.modalidades) ? r.modalidades : [];
    porId.set(r.id, r);
    if (typeof r.sinal === "string" && r.sinal) porSinal.set(r.sinal, r);
  }
  const custos = bruto.custos && Array.isArray(bruto.custos.itens) ? bruto.custos : null;
  return {
    regras,
    porId,
    porSinal,
    checklist: Array.isArray(bruto.checklist) ? bruto.checklist.filter((i) => i && typeof i.id === "string") : [],
    custos,
    legenda: bruto.legenda && typeof bruto.legenda === "object" ? bruto.legenda : {},
    aviso: typeof bruto.aviso === "string" ? bruto.aviso : "",
    conferidoEm: typeof bruto.conferido_em === "string" ? bruto.conferido_em : "",
  };
}

/** Regras que se aplicam a uma modalidade (lista vazia de modalidades vale para todas). */
export function regrasDaModalidade(catalogo, modalidade) {
  if (!catalogo) return [];
  return catalogo.regras.filter((r) => !r.modalidades.length || !modalidade || r.modalidades.includes(modalidade));
}

/** Itens da lista de conferência que se aplicam a uma modalidade. */
export function checklistDaModalidade(catalogo, modalidade) {
  if (!catalogo) return [];
  return catalogo.checklist.filter(
    (i) => !Array.isArray(i.modalidades) || !i.modalidades.length || !modalidade || i.modalidades.includes(modalidade),
  );
}

/** Regras dos sinais de um imóvel, na ordem do catálogo (críticos primeiro). */
export function regrasDosSinais(catalogo, sinais) {
  if (!catalogo || !Array.isArray(sinais)) return [];
  const ordem = { critico: 0, atencao: 1, info: 2, favoravel: 3 };
  return sinais
    .map((s) => catalogo.porSinal.get(s))
    .filter(Boolean)
    .sort((a, b) => (ordem[a.gravidade] ?? 9) - (ordem[b.gravidade] ?? 9) || catalogo.regras.indexOf(a) - catalogo.regras.indexOf(b));
}

/** Carrega o catálogo uma única vez. @returns {Promise<Catalogo | null>} */
export function carregarRegras() {
  if (!promessa) {
    promessa = (async () => {
      const controle = typeof AbortController === "function" ? new AbortController() : null;
      const relogio = controle ? setTimeout(() => controle.abort(), LIMITE_MS) : null;
      try {
        const resposta = await fetch(urlDoApp("data/regras.json"), { cache: "no-store", signal: controle ? controle.signal : undefined });
        if (!resposta.ok) return null;
        carregado = prepararRegras(await resposta.json());
        return carregado;
      } catch {
        return null;
      } finally {
        if (relogio) clearTimeout(relogio);
      }
    })();
    promessa.then((c) => {
      if (!c) promessa = null; // falhou: a próxima chamada tenta de novo
    });
  }
  return promessa;
}

/** Catálogo já carregado, ou null. */
export function regrasCarregadas() {
  return carregado;
}

/**
 * Hook para telas: `{fase: "carregando" | "ok" | "erro", catalogo}`.
 * Em "erro", a tela mostra que as explicações jurídicas não puderam ser carregadas e segue funcionando.
 */
export function usarRegras() {
  const [estado, definir] = useState(() => (carregado ? { fase: "ok", catalogo: carregado } : { fase: "carregando", catalogo: null }));
  useEffect(() => {
    if (estado.fase === "ok") return undefined;
    let vivo = true;
    carregarRegras().then((c) => {
      if (vivo) definir(c ? { fase: "ok", catalogo: c } : { fase: "erro", catalogo: null });
    });
    return () => {
      vivo = false;
    };
  }, []);
  return estado;
}
