/**
 * Cópia dos dados da pessoa (buscas, catálogo e configuração) em JSON: montar, validar e restaurar.
 *
 * O texto colado em "Restaurar" pode vir de qualquer lugar: nada é gravado sem passar por lerCopia, que
 * confere tipos e tamanhos e descarta o que não reconhece (dizendo quantos itens ficaram de fora).
 * O endereço de dados remoto (fonte_remota) não entra na cópia, para um arquivo de terceiros não
 * trocar a origem dos dados do app.
 */
import { normalizarFiltro, CRITERIOS_ORDENACAO } from "../../dominio/filtros.js";
import { RAMOS, deIso, paraIso } from "../../dominio/imovel.js";
import { ETAPAS, MODALIDADES, TIPOS } from "../../dominio/formato.js";
import { pecaValida } from "../../nucleo/imagens.js";
import { fotoValida, urlSegura } from "../../nucleo/plataforma.js";
import { normalizarVistos } from "../../nucleo/vistos.js";
import { normalizarPerfil } from "./perfil.js";

export const MARCA = "garimpo-rural";
const LIMITE_TEXTO = 6 * 1024 * 1024;
const LIMITE_BUSCAS = 200;
const LIMITE_CATALOGO = 3000;
const RE_ID = /^[A-Za-z0-9_-]{1,120}$/;
const TEMAS = ["auto", "claro", "escuro"];

const objeto = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : null);
const texto = (v, limite) => (typeof v === "string" ? v.slice(0, limite) : "");
const positivo = (v) => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);
const data = (v) => (typeof v === "string" && deIso(v) !== null ? v : null);

function configDaCopia(bruto) {
  const c = objeto(bruto);
  if (!c) return {};
  const saida = {};
  if (TEMAS.includes(c.tema)) saida.tema = c.tema;
  if (CRITERIOS_ORDENACAO.includes(c.ordenacao)) saida.ordenacao = c.ordenacao;
  if (data(c.visto_ate)) saida.visto_ate = c.visto_ate;
  const vistos = normalizarVistos(c.vistos);
  if (vistos.length) saida.vistos = vistos;
  if (objeto(c.perfil)) {
    saida.perfil = normalizarPerfil(c.perfil);
    if (data(c.perfil.atualizado_em)) saida.perfil.atualizado_em = c.perfil.atualizado_em;
  }
  return saida;
}

/** @returns {string} JSON legível, pronto para copiar ou baixar */
export function montarCopia({ buscas, catalogo, config, agora }) {
  return JSON.stringify(
    { app: MARCA, versao: 1, gerado_em: paraIso(agora), buscas: [...buscas], catalogo: [...catalogo], config: configDaCopia(config) },
    null,
    1,
  );
}

function lerBusca(bruta) {
  const b = objeto(bruta);
  if (!b || !RE_ID.test(b.id ?? "") || typeof b.nome !== "string" || !b.nome.trim()) return null;
  const saida = {
    id: b.id,
    nome: b.nome.trim().slice(0, 60),
    ativo: b.ativo !== false,
    notificar: b.notificar === true,
    ...normalizarFiltro(b),
  };
  if (data(b.criada_em)) saida.criada_em = b.criada_em;
  return saida;
}

function lerItem(bruto) {
  const i = objeto(bruto);
  if (!i || !RE_ID.test(i.id ?? "") || !ETAPAS.includes(i.etapa)) return null;
  const r = objeto(i.resumo) ?? {};
  // Campos que esta tela não conhece (de versões novas) seguem como vieram; os conhecidos são conferidos.
  const saida = {
    ...i,
    lance_max: positivo(i.lance_max),
    notas: texto(i.notas, 20000),
    resumo: {
      ...r,
      titulo: texto(r.titulo, 300),
      municipio: typeof r.municipio === "string" ? texto(r.municipio, 120) : null,
      area_ha: positivo(r.area_ha),
      lance_min: positivo(r.lance_min),
      proxima_data: data(r.proxima_data),
      url: urlSegura(r.url),
    },
    checklist: Object.fromEntries(Object.entries(objeto(i.checklist) ?? {}).filter(([k, v]) => RE_ID.test(k) && typeof v === "boolean")),
  };
  // Só os itens mais novos têm estes; sem valor válido, ficam de fora.
  if (!TIPOS.includes(r.tipo)) delete saida.resumo.tipo;
  if (!MODALIDADES.includes(r.modalidade)) delete saida.resumo.modalidade;
  if (!Number.isInteger(r.ibge)) delete saida.resumo.ibge;
  if (!RAMOS.includes(r.ramo)) delete saida.resumo.ramo;
  if (!/^[A-Z]{2,6}\d{0,2}$/.test(r.tribunal ?? "")) delete saida.resumo.tribunal;
  delete saida.foto;
  if (fotoValida(i.foto)) saida.foto = fotoValida(i.foto);
  delete saida.capa;
  if (pecaValida(i.capa)) saida.capa = pecaValida(i.capa);
  for (const campo of ["adicionado_em", "atualizado_em"]) {
    if (data(i[campo])) saida[campo] = i[campo];
    else delete saida[campo];
  }
  return saida;
}

function lerLista(bruta, ler, limite) {
  const itens = new Map();
  const origem = Array.isArray(bruta) ? bruta : [];
  let lidos = 0;
  for (const item of origem.slice(0, limite)) {
    const pronto = ler(item);
    if (!pronto) continue;
    lidos += 1;
    itens.set(pronto.id, pronto);
  }
  return { itens: [...itens.values()], ignorados: origem.length - lidos };
}

/**
 * Valida o texto colado.
 * @returns {{ok: true, copia: {gerado_em: string | null, buscas: object[], catalogo: object[], config: object, ignorados: number}}
 *   | {ok: false, erro: string}}
 */
export function lerCopia(bruto) {
  const limpo = String(bruto ?? "").replace(/^\uFEFF/, "").trim();
  if (!limpo) return { ok: false, erro: "Cole aqui o texto da cópia." };
  if (limpo.length > LIMITE_TEXTO) return { ok: false, erro: "O texto é grande demais para ser uma cópia deste app." };
  let doc;
  try {
    doc = JSON.parse(limpo);
  } catch {
    return { ok: false, erro: "O texto está incompleto ou não é uma cópia deste app. Copie de novo, do começo ao fim." };
  }
  if (!objeto(doc) || doc.app !== MARCA) return { ok: false, erro: "Este texto não é uma cópia dos dados do Garimpo Rural." };
  if (doc.versao !== 1) return { ok: false, erro: "Esta cópia foi feita em outra versão do app e não pode ser lida aqui." };
  const buscas = lerLista(doc.buscas, lerBusca, LIMITE_BUSCAS);
  const catalogo = lerLista(doc.catalogo, lerItem, LIMITE_CATALOGO);
  const config = configDaCopia(doc.config);
  if (!buscas.itens.length && !catalogo.itens.length && !Object.keys(config).length) {
    return { ok: false, erro: "A cópia está vazia: não há nada para restaurar." };
  }
  return {
    ok: true,
    copia: {
      gerado_em: data(doc.gerado_em),
      buscas: buscas.itens,
      catalogo: catalogo.itens,
      config,
      ignorados: buscas.ignorados + catalogo.ignorados,
    },
  };
}

/** Quantos itens da cópia são novos e quantos trocam um que já existe. */
export function compararCopia(itens, idsAtuais) {
  const atuais = new Set(idsAtuais);
  const substituidos = itens.filter((i) => atuais.has(i.id)).length;
  return { novos: itens.length - substituidos, substituidos };
}

/**
 * Grava em blocos pequenos, para não abrir centenas de escritas de uma vez.
 * @param {{item: object, gravar: (item: object) => Promise<{ok: boolean}>}[]} tarefas
 * @returns {Promise<{gravados: number, falhas: number}>}
 */
export async function gravarEmBlocos(tarefas, tamanho = 8) {
  let gravados = 0;
  for (let i = 0; i < tarefas.length; i += tamanho) {
    const respostas = await Promise.all(tarefas.slice(i, i + tamanho).map((t) => t.gravar(t.item)));
    gravados += respostas.filter((r) => r && r.ok).length;
  }
  return { gravados, falhas: tarefas.length - gravados };
}
