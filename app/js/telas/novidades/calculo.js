/**
 * Contas da tela Novidades: funções puras, testadas em app/tests/unidade/novidades.test.mjs.
 * Nada aqui lê relógio nem banco: o instante e as listas chegam por parâmetro.
 */
import { criarPredicado, ordenar } from "../../dominio/filtros.js";
import { deIso, instante, situacao } from "../../dominio/imovel.js";
import { dataCurta, moeda, plural, rotuloStatus } from "../../dominio/formato.js";

const MS_DIA = 86400000;

/** Leilões "próximos": até tantos dias de calendário. */
export const DIAS_PROXIMOS = 14;
/** Sem "visto até", vale como novidade o que aconteceu nestes dias (mesma janela dos selos "Novo"). */
export const JANELA_SEM_VISITA = 7;
/** Mudanças já vistas continuam listadas por este prazo. */
export const DIAS_DE_HISTORICO = 60;

/** Etapas em que o imóvel já saiu da disputa e não pede atenção. */
const ETAPAS_FORA = ["descartado", "arrematado"];

/**
 * Imóveis novos separados por busca ativa. Um imóvel que combina com duas buscas aparece nas duas, mas
 * conta uma vez no total.
 * @param {{imoveis: object[], buscas: object[], novos: Set<string>, agora: number}} dados
 * @returns {{ativas: number, grupos: {busca: object, itens: object[]}[], semNovos: object[], total: number, fora: object[]}}
 *   `fora`: novos que não combinam com nenhuma busca ativa
 */
export function novosPorBusca({ imoveis, buscas, novos, agora }) {
  const lista = ordenar(imoveis.filter((imovel) => novos.has(imovel.id)), "relevancia", agora);
  const ativas = buscas.filter((busca) => busca.ativo !== false);
  const cobertos = new Set();
  const grupos = [];
  const semNovos = [];
  for (const busca of ativas) {
    const itens = lista.filter(criarPredicado(busca, agora));
    for (const imovel of itens) cobertos.add(imovel.id);
    if (itens.length) grupos.push({ busca, itens });
    else semNovos.push(busca);
  }
  return {
    ativas: ativas.length,
    grupos,
    semNovos,
    total: cobertos.size,
    fora: lista.filter((imovel) => !cobertos.has(imovel.id)),
  };
}

/**
 * Número da aba Novidades: os mesmos dois contadores do alto da tela (novos nas buscas ativas, ou todos os
 * novos quando não há busca ativa, mais as mudanças ainda não vistas nos acompanhados).
 */
export function contagemDaAba({ dados, buscas, novos, catalogo, vistoAte, agora }) {
  const { ativas, total } = novosPorBusca({ imoveis: dados.imoveis, buscas, novos, agora });
  const { recentes } = mudancasDosAcompanhados({ mudancas: dados.mudancas, catalogo, vistoAte, agora });
  return (ativas ? total : novos.size) + recentes.length;
}

/**
 * Leilões dos imóveis acompanhados com data nos próximos dias, do mais perto para o mais longe.
 * @param {{catalogo: Map<string, object>, porId: Map<string, object>, agora: number, dias?: number}} dados
 * @returns {{imovel: object, item: object, situacao: ReturnType<typeof situacao>}[]}
 */
export function leiloesProximos({ catalogo, porId, agora, dias = DIAS_PROXIMOS }) {
  const saida = [];
  for (const item of catalogo.values()) {
    if (ETAPAS_FORA.includes(item.etapa)) continue;
    const imovel = porId.get(item.id);
    if (!imovel) continue;
    const s = situacao(imovel, agora);
    if (s.status !== "aberto" || s.quando === null || s.urgencia.dias > dias) continue;
    saida.push({ imovel, item, situacao: s });
  }
  return saida.sort((a, b) => a.situacao.quando - b.situacao.quando || (a.imovel.id < b.imovel.id ? -1 : 1));
}

/** Leilão em até 3 dias de um imóvel sem lance máximo definido. */
export function faltaLanceMaximo({ item, situacao: s }) {
  const definido = typeof item.lance_max === "number" && item.lance_max > 0;
  return !definido && s.urgencia.dias !== null && s.urgencia.dias <= 3;
}

/** Instante a partir do qual algo conta como novidade. */
export function inicioDasNovidades(vistoAte, agora) {
  return deIso(vistoAte) ?? instante(agora) - JANELA_SEM_VISITA * MS_DIA;
}

/**
 * Mudanças dos imóveis acompanhados, da mais recente para a mais antiga.
 * @param {{mudancas: object[], catalogo: Map<string, object>, vistoAte?: string | null, agora: number}} dados
 * @returns {{recentes: object[], anteriores: object[]}} cada item é {mudanca, descricao, quando}
 */
export function mudancasDosAcompanhados({ mudancas, catalogo, vistoAte, agora }) {
  const t = instante(agora);
  const inicio = inicioDasNovidades(vistoAte, t);
  const recentes = [];
  const anteriores = [];
  for (const mudanca of mudancas) {
    const item = catalogo.get(mudanca.id);
    if (!item || item.etapa === "descartado") continue;
    const quando = deIso(mudanca.quando);
    const descricao = descreverMudanca(mudanca);
    if (quando === null || descricao === null) continue;
    if (quando > inicio) recentes.push({ mudanca, descricao, quando });
    else if (t - quando <= DIAS_DE_HISTORICO * MS_DIA) anteriores.push({ mudanca, descricao, quando });
  }
  const ordem = (a, b) => b.quando - a.quando;
  return { recentes: recentes.sort(ordem), anteriores: anteriores.sort(ordem) };
}

/** Valor em reais sem quebra de linha entre "R$" e o número. */
const reais = (v) => moeda(v).replace(/ /g, "\u00a0");

const valor = (v) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? v : null);

function mudancaDePreco(de, para) {
  const antes = valor(de);
  const depois = valor(para);
  if (depois === null) {
    if (antes === null) return null;
    return { titulo: "Valor retirado do anúncio", detalhe: `Era ${reais(antes)}`, tom: "atencao", icone: "cifrao" };
  }
  if (antes === null) return { titulo: `Valor informado: ${reais(depois)}`, detalhe: "", tom: "neutro", icone: "cifrao" };
  if (antes === depois) return null;
  const pct = Math.round(Math.abs(1 - depois / antes) * 100);
  const quanto = pct >= 1 ? ` ${pct}%` : "";
  return {
    titulo: depois < antes ? `Preço caiu${quanto}` : `Preço subiu${quanto}`,
    detalhe: `De ${reais(antes)} para ${reais(depois)}`,
    tom: depois < antes ? "ok" : "atencao",
    icone: "cifrao",
  };
}

function mudancaDeData(de, para) {
  const antes = dataCurta(de);
  const depois = dataCurta(para);
  if (depois) {
    return { titulo: `Nova data: ${depois}`, detalhe: antes ? `Antes: ${antes}` : "", tom: "atencao", icone: "calendario" };
  }
  if (antes) return { titulo: "Data retirada do anúncio", detalhe: `Era ${antes}`, tom: "atencao", icone: "calendario" };
  return null;
}

/**
 * Texto e aparência de um evento de mudancas.json. null para o que não é mudança ("novo") ou não dá
 * para descrever sem supor.
 * @returns {{titulo: string, detalhe: string, tom: "ok"|"atencao"|"critico"|"neutro", icone: string} | null}
 */
export function descreverMudanca(mudanca) {
  const { tipo, de, para } = mudanca ?? {};
  switch (tipo) {
    case "preco":
      return mudancaDePreco(de, para);
    case "data":
      return mudancaDeData(de, para);
    case "status": {
      if (typeof para !== "string" || !para) return null;
      const detalhe = typeof de === "string" && de ? `Antes: ${rotuloStatus(de).toLowerCase()}` : "";
      return { titulo: `Situação: ${rotuloStatus(para).toLowerCase()}`, detalhe, tom: para === "aberto" ? "ok" : "critico", icone: "martelo" };
    }
    case "removido":
      return { titulo: "Saiu do site", detalhe: "O anúncio não apareceu mais na fonte", tom: "critico", icone: "alerta" };
    case "voltou":
      return { titulo: "Voltou ao site", detalhe: "O anúncio apareceu de novo na fonte", tom: "ok", icone: "atualizar" };
    default:
      return null;
  }
}

/* ------------------------------------------------------------------ relatórios */

const quandoDoRelatorio = (r) => deIso(r.gerado_em) ?? deIso(r.id) ?? 0;

/** Do mais recente para o mais antigo. Não altera a lista recebida. */
export function ordenarRelatorios(lista) {
  return [...lista].sort((a, b) => quandoDoRelatorio(b) - quandoDoRelatorio(a) || (a.id < b.id ? 1 : -1));
}

/** Data do relatório para títulos: do campo gerado_em ou, sem ele, do id (AAAA-MM-DD). */
export function dataDoRelatorio(relatorio) {
  return dataCurta(relatorio?.gerado_em) || dataCurta(relatorio?.id) || "Sem data";
}

export function relatorioEhNovo(relatorio, vistoAte, agora) {
  return quandoDoRelatorio(relatorio) > inicioDasNovidades(vistoAte, agora);
}

/** Uma linha com o que o relatório traz. Número ausente não aparece. */
export function resumoDoRelatorio(relatorio) {
  const r = relatorio?.resumo && typeof relatorio.resumo === "object" ? relatorio.resumo : {};
  const partes = [];
  const somar = (n, singular, pluralTexto) => {
    if (Number.isInteger(n) && n >= 0) partes.push(plural(n, singular, pluralTexto));
  };
  // Sem busca salva ativa o relatório usa o filtro padrão: a linha não fala em buscas que não existem.
  const onde = r.buscas_ativas === 0 ? "no filtro padrão" : "nas buscas";
  // O relatório que cobre a primeira coleta traz a base inteira: não são achados novos.
  if (Number.isInteger(r.carga_inicial) && r.carga_inicial > 0) {
    partes.push("Primeira coleta");
    somar(r.novos_nas_buscas, onde, onde);
  } else somar(r.novos_nas_buscas, `novo ${onde}`, `novos ${onde}`);
  somar(r.leiloes_7d, "leilão em 7 dias", "leilões em 7 dias");
  return partes.join(" · ");
}

/** O texto começa com um título que repete o da folha: fica sem ele. */
export function textoSemTitulo(texto) {
  return typeof texto === "string" ? texto.replace(/^\s*#\s+[^\n]*\n*/, "").trim() : "";
}
