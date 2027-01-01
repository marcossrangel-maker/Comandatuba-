/**
 * Situação das fontes da coleta (meta.fontes), conferência nas páginas dos leiloeiros (meta.oficial), totais da
 * última atualização e idade dos dados. Funções puras.
 */
import { contar, filtroPadrao } from "../../dominio/filtros.js";
import { deIso, diaDeBrasilia, instante, statusEfetivo } from "../../dominio/imovel.js";
import { nomeDaFonte } from "../../dominio/fontes.js";
import { dataHoraBreve, numero, plural } from "../../dominio/formato.js";

const texto = (v) => (typeof v === "string" ? v.trim() : "");
const ORDEM = { falha: 0, aviso: 1, ok: 2 };

/**
 * @param {unknown} brutas meta.fontes
 * @returns {{fontes: {id: string, nome: string, origem: string, estado: "ok"|"aviso"|"falha", rotulo: string, mensagem: string, quando: string}[], comProblema: number}}
 */
export function situacaoDasFontes(brutas) {
  const fontes = (Array.isArray(brutas) ? brutas : [])
    .filter((f) => f && typeof f === "object")
    .map((f, n) => {
      const estado = f.ok !== true ? "falha" : texto(f.aviso) ? "aviso" : "ok";
      const itens = typeof f.itens === "number" ? (f.itens > 0 ? `${numero(f.itens)} ${f.itens === 1 ? "imóvel" : "imóveis"}` : "nenhum imóvel") : "";
      return {
        id: texto(f.id) || `fonte-${n}`,
        ...nomeDaFonte(f),
        estado,
        rotulo: estado === "falha" ? "Falhou na última coleta" : itens || "Quantidade não informada",
        mensagem: [texto(f.erro), texto(f.aviso)].filter(Boolean).join(". "),
        quando: dataHoraBreve(f.coletado_em),
      };
    })
    .sort((a, b) => ORDEM[a.estado] - ORDEM[b.estado]);
  return { fontes, comProblema: fontes.filter((f) => f.estado !== "ok").length };
}

const inteiro = (v) => (Number.isInteger(v) && v >= 0 ? v : null);

/**
 * De onde vem cada total que o app mostra: o que as fontes trouxeram, o que sobrou ao juntar repetidos, o que
 * está aberto agora e o que Explorar lista sem mexer nos filtros. Coleta antiga, sem meta.contagem, omite o que não sabe.
 * @param {{meta: object | null, imoveis: object[], agora: number}} dados
 * @returns {string}
 */
export function fraseDosTotais({ meta, imoveis, agora }) {
  const itens = (Array.isArray(meta?.fontes) ? meta.fontes : []).map((f) => inteiro(f?.itens)).filter((n) => n !== null);
  const lidos = inteiro(meta?.contagem?.lidos) ?? (itens.length ? itens.reduce((a, b) => a + b, 0) : null);
  const unicos = inteiro(meta?.contagem?.unicos);
  const fora = inteiro(meta?.contagem?.fora) ?? 0;
  const anteriores = inteiro(meta?.contagem?.anteriores) ?? 0;
  const abertos = imoveis.filter((i) => statusEfetivo(i, agora) === "aberto").length;
  const n = (v) => numero(v, 0);
  const partes = [
    lidos === null ? "" : `${n(lidos)} ${lidos === 1 ? "lido" : "lidos"} nas fontes`,
    unicos === null ? `${n(imoveis.length)} guardados no app` : `${n(unicos)} depois de juntar anúncios repetidos`,
    fora > 0 ? `${n(fora)} já encerrados há tempo, que não entram` : "",
    anteriores > 0 ? `${n(anteriores)} de coletas anteriores` : "",
    `${n(abertos)} ${abertos === 1 ? "aberto" : "abertos"} agora`,
    `${n(contar(imoveis, filtroPadrao(), agora))} no filtro padrão`,
  ];
  return `${partes.filter(Boolean).join(", ")}.`;
}

/** Por que uma página não foi lida, em palavras. `bloqueio` e `robots` contam juntos: o site não permite. */
const PAGINAS_NAO_LIDAS = [
  [["bloqueio", "robots"], (n) => `${n === 1 ? "não permite" : "não permitem"} leitura automática`],
  [["nao_encontrada"], (n) => (n === 1 ? "não encontrada" : "não encontradas")],
  [["rede"], () => "sem resposta"],
  [["tempo"], (n) => `${n === 1 ? "ficou" : "ficaram"} para a próxima atualização`],
  [["layout"], () => "com formato não reconhecido"],
];

/**
 * Sites em que a leitura parou no meio (meta.oficial.interrompidos: {site: motivo}; a lista de nomes, como no
 * resumo do relatório, também serve). Nomes limpos, sem repetição, em ordem alfabética e no máximo seis.
 * @returns {string[]}
 */
function sitesInterrompidos(interrompidos) {
  const nomes = Array.isArray(interrompidos)
    ? interrompidos
    : interrompidos !== null && typeof interrompidos === "object"
      ? Object.keys(interrompidos)
      : [];
  const limpos = nomes.map((nome) => (typeof nome === "string" ? nome.replace(/\s+/g, " ").trim().slice(0, 60) : "")).filter(Boolean);
  return [...new Set(limpos)].sort((a, b) => a.localeCompare(b, "pt-BR")).slice(0, 6);
}

const enumerar = (nomes) => (nomes.length <= 1 ? nomes.join("") : `${nomes.slice(0, -1).join(", ")} e ${nomes[nomes.length - 1]}`);

/**
 * A conferência nas páginas dos leiloeiros (meta.oficial), em uma linha: quantas foram lidas, por que as outras
 * não foram, em que sites a leitura parou no meio e o que a leitura mudou. Coleta que não passou por essa etapa
 * não traz o resumo.
 * @param {unknown} oficial meta.oficial: {tentados, lidos, corrigidos, fechados, reaproveitados?, nao_lidos?,
 *   interrompidos?, sem_acesso?}
 * @returns {string} "" sem resumo válido ou sem anúncio aberto para conferir
 */
export function fraseDasPaginasOficiais(oficial) {
  if (oficial === null || typeof oficial !== "object" || Array.isArray(oficial)) return "";
  const tentados = inteiro(oficial.tentados);
  const lidos = inteiro(oficial.lidos);
  if (!tentados || lidos === null || lidos > tentados) return "";
  if (oficial.sem_acesso === true || lidos === 0) return "As páginas dos leiloeiros não puderam ser lidas nesta atualização.";

  const n = (v) => numero(v, 0);
  const naoLidos = oficial.nao_lidos !== null && typeof oficial.nao_lidos === "object" && !Array.isArray(oficial.nao_lidos) ? oficial.nao_lidos : {};
  const conhecidos = PAGINAS_NAO_LIDAS.flatMap(([motivos]) => motivos);
  const soma = (motivos) => motivos.reduce((total, motivo) => total + (inteiro(naoLidos[motivo]) ?? 0), 0);
  const outros = soma(Object.keys(naoLidos).filter((motivo) => !conhecidos.includes(motivo)));
  const motivos = [
    ...PAGINAS_NAO_LIDAS.map(([chaves, dizer]) => [soma(chaves), dizer]),
    [outros, () => "por outro motivo"],
  ]
    .filter(([quantas]) => quantas > 0)
    .map(([quantas, dizer]) => `${n(quantas)} ${dizer(quantas)}`);
  const frases = [
    `Páginas dos leiloeiros: ${n(lidos)} de ${n(tentados)} ${lidos === 1 ? "conferida" : "conferidas"} nesta atualização${motivos.length ? ` (${motivos.join(", ")})` : ""}.`,
  ];

  // O site parou de entregar os lotes (recusa, falha de rede ou páginas que não são de lote): a leitura dele
  // não insiste e é retomada na rodada seguinte.
  const parados = sitesInterrompidos(oficial.interrompidos);
  if (parados.length) frases.push(`A leitura de ${enumerar(parados)} parou no meio e continua na próxima atualização.`);

  const reaproveitados = inteiro(oficial.reaproveitados) ?? 0;
  if (reaproveitados > 0) frases.push(`Em ${n(reaproveitados)} das páginas não lidas vale a conferência anterior.`);

  const corrigidos = inteiro(oficial.corrigidos);
  const fechados = inteiro(oficial.fechados);
  const comCorrecao = corrigidos ? `${n(corrigidos)} ${corrigidos === 1 ? "anúncio teve" : "anúncios tiveram"} dado corrigido` : "";
  if (comCorrecao && fechados) frases.push(`${comCorrecao} e ${n(fechados)} ${fechados === 1 ? "foi fechado" : "foram fechados"} no site.`);
  else if (comCorrecao) frases.push(`${comCorrecao}.`);
  else if (fechados) frases.push(`${n(fechados)} ${fechados === 1 ? "anúncio foi fechado" : "anúncios foram fechados"} no site.`);
  else if (corrigidos === 0 && fechados === 0) frases.push("Nenhum anúncio precisou de correção.");
  return frases.join(" ");
}

/** "hoje", "ontem" ou "há 5 dias", em dias de calendário de Brasília. */
export function haQuanto(iso, agora) {
  const quando = deIso(iso);
  if (quando === null) return "";
  const dias = diaDeBrasilia(instante(agora)) - diaDeBrasilia(quando);
  if (dias <= 0) return "hoje";
  if (dias === 1) return "ontem";
  return `há ${plural(dias, "dia", "dias")}`;
}
