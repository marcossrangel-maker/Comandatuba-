/** Situação das fontes da coleta (meta.fontes), totais da última atualização e idade dos dados. Funções puras. */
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

/** "hoje", "ontem" ou "há 5 dias", em dias de calendário de Brasília. */
export function haQuanto(iso, agora) {
  const quando = deIso(iso);
  if (quando === null) return "";
  const dias = diaDeBrasilia(instante(agora)) - diaDeBrasilia(quando);
  if (dias <= 0) return "hoje";
  if (dias === 1) return "ontem";
  return `há ${plural(dias, "dia", "dias")}`;
}
