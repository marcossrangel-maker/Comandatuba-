/**
 * Contas da tela Novidades: funções puras, testadas em app/tests/unidade/novidades.test.mjs.
 * Nada aqui lê relógio nem banco: o instante e as listas chegam por parâmetro.
 */
import { criarPredicado, ordenar } from "../../dominio/filtros.js";
import { deIso, instante, situacao } from "../../dominio/imovel.js";
import { dataCurta, dataHoraBreve, moeda, plural, rotuloStatus } from "../../dominio/formato.js";
import { blocos } from "../../ui/Markdown.js";
import { ETAPAS_FORA, prazoDe } from "../catalogo/pendencias.js";

const MS_DIA = 86400000;

/** Leilões "próximos": até tantos dias de calendário. */
export const DIAS_PROXIMOS = 14;
/** Sem "visto até", vale como novidade o que aconteceu nestes dias (mesma janela dos selos "Novo"). */
export const JANELA_SEM_VISITA = 7;
/** Mudanças já vistas continuam listadas por este prazo. */
export const DIAS_DE_HISTORICO = 60;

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
 * Leilões dos imóveis acompanhados com data nos próximos dias, do mais perto para o mais longe. Vale a data mais
 * próxima, mesmo que venha de outro anúncio do mesmo imóvel (`prazo.divergente`).
 * @param {{catalogo: Map<string, object>, porId: Map<string, object>, agora: number, dias?: number}} dados
 * @returns {{imovel: object, item: object, situacao: ReturnType<typeof situacao>, prazo: ReturnType<typeof prazoDe>}[]}
 */
export function leiloesProximos({ catalogo, porId, agora, dias = DIAS_PROXIMOS }) {
  const saida = [];
  for (const item of catalogo.values()) {
    if (ETAPAS_FORA.includes(item.etapa)) continue;
    const imovel = porId.get(item.id);
    if (!imovel) continue;
    const s = situacao(imovel, agora);
    const prazo = prazoDe(imovel, s, agora);
    if (s.status !== "aberto" || prazo.quando === null || prazo.urgencia.dias > dias) continue;
    saida.push({ imovel, item, situacao: s, prazo });
  }
  return saida.sort((a, b) => a.prazo.quando - b.prazo.quando || (a.imovel.id < b.imovel.id ? -1 : 1));
}

/** Instante a partir do qual algo conta como novidade. */
export function inicioDasNovidades(vistoAte, agora) {
  return deIso(vistoAte) ?? instante(agora) - JANELA_SEM_VISITA * MS_DIA;
}

/**
 * Período que a tela cobre. Quando não resta nada a ver (inclusive porque o relatório foi aberto, sem "Marcar tudo
 * como visto"), a frase diz isso junto da data, para não contradizer o "Tudo visto" ao lado.
 * @param {string} desde data da última marcação já escrita ("27/12 às 8h"); "" quando nunca houve
 * @param {boolean} haNovidade
 */
export function textoDoPeriodo(desde, haNovidade) {
  if (haNovidade) return desde ? `Desde ${desde}` : `Últimos ${JANELA_SEM_VISITA} dias`;
  return desde ? `Nada mais a ver desde ${desde}` : `Nada mais a ver nos últimos ${JANELA_SEM_VISITA} dias`;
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

/** Aviso no alto do relatório aberto: ele não muda depois de escrito, e o app sim. */
export function retratoDoRelatorio(relatorio) {
  const quando = dataHoraBreve(relatorio?.gerado_em) || dataHoraBreve(relatorio?.id);
  return `Retrato${quando ? ` de ${quando}` : " do dia em que foi escrito"}: os números são daquele momento e podem ter mudado.`;
}

export function relatorioEhNovo(relatorio, vistoAte, agora) {
  return quandoDoRelatorio(relatorio) > inicioDasNovidades(vistoAte, agora);
}

/** Relatório a sinalizar com "Não lido": recente, ainda não aberto e não de demonstração. */
export function relatorioNaoLido(relatorio, config, agora) {
  if (relatorio.exemplo === true) return false;
  const lidos = Array.isArray(config?.relatorios_lidos) ? config.relatorios_lidos : [];
  return !lidos.includes(relatorio.id) && relatorioEhNovo(relatorio, config?.visto_ate, agora);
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

const inteiro = (v) => (Number.isInteger(v) && v >= 0 ? v : null);

/**
 * Número geral de leilões do relatório mais recente, para quem ainda não acompanha nenhum imóvel.
 * @param {object[]} lista relatórios do mais recente para o mais antigo
 * @param {{exemplo?: boolean}} [opcoes] exemplo: os dados em uso são de demonstração
 * @returns {string} "" quando nenhum relatório traz o número
 */
export function geralDoRelatorio(lista, { exemplo = false } = {}) {
  const r = lista.find((item) => exemplo || item.exemplo !== true);
  const total = inteiro(r?.resumo?.leiloes_14d);
  if (total === null) return "";
  const dia = dataDoRelatorio(r).split(" · ")[0];
  return `Entre todos os imóveis abertos, são ${plural(total, "leilão", "leilões")} em 14 dias (relatório de ${dia}).`;
}

/** A lista cortada termina em "Mais 16 imóveis nesta busca no app.": essa linha vale 16, não 1. */
function quantosNaLinha(texto) {
  const resto = /^Mais (\d+) /.exec(texto);
  return resto ? Number(resto[1]) : 1;
}

/**
 * Divide o relatório nas seções de nível 2, para a folha mostrar o resumo aberto e recolher o resto.
 * O parágrafo final da última seção (a recomendação de conferir na fonte) sai em `fecho`, sempre à vista.
 * @param {string} texto Markdown sem o título de nível 1
 * @returns {{abertura: string, secoes: {titulo: string, texto: string, itens: number, breve: boolean, aberta: boolean}[], fecho: string}}
 *   itens: linhas de lista; "Mais N imóveis..." vale N; breve: uma frase só, que não vale recolher
 */
export function secoesDoRelatorio(texto) {
  const pedacos = String(texto ?? "").split(/^##[ \t]+(?=\S)/m);
  const abertura = pedacos.shift().trim();
  let fecho = "";
  const secoes = pedacos.map((pedaco, n) => {
    const quebra = pedaco.indexOf("\n");
    const titulo = (quebra < 0 ? pedaco : pedaco.slice(0, quebra)).trim();
    let corpo = quebra < 0 ? "" : pedaco.slice(quebra + 1).trim();
    let partes = blocos(corpo);
    if (n === pedacos.length - 1 && partes.length > 1 && partes.at(-1).tipo === "paragrafo") {
      const corte = corpo.lastIndexOf("\n\n");
      if (corte > 0) {
        fecho = corpo.slice(corte).trim();
        corpo = corpo.slice(0, corte).trim();
        partes = blocos(corpo);
      }
    }
    const itens = partes.filter((b) => b.tipo === "lista").flatMap((b) => b.itens).reduce((n, i) => n + quantosNaLinha(i.texto), 0);
    return { titulo, texto: corpo, itens, breve: partes.length === 1 && partes[0].tipo === "paragrafo" && corpo.length <= 200, aberta: false };
  });
  const resumo = secoes.find((s) => /^resumo$/i.test(s.titulo)) ?? secoes[0];
  if (resumo) resumo.aberta = true;
  return { abertura, secoes, fecho };
}

/** O texto começa com um título que repete o da folha: fica sem ele. */
export function textoSemTitulo(texto) {
  return typeof texto === "string" ? texto.replace(/^\s*#\s+[^\n]*\n*/, "").trim() : "";
}
