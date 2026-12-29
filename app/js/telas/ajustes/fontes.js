/** Situação das fontes da coleta (meta.fontes) e idade dos dados. Funções puras. */
import { deIso, diaDeBrasilia, instante } from "../../dominio/imovel.js";
import { dataHoraBreve, numero, plural } from "../../dominio/formato.js";

const texto = (v) => (typeof v === "string" ? v.trim() : "");
const ORDEM = { falha: 0, aviso: 1, ok: 2 };

/**
 * @param {unknown} brutas meta.fontes
 * @returns {{fontes: {id: string, nome: string, estado: "ok"|"aviso"|"falha", rotulo: string, mensagem: string, quando: string}[], comProblema: number}}
 */
export function situacaoDasFontes(brutas) {
  const fontes = (Array.isArray(brutas) ? brutas : [])
    .filter((f) => f && typeof f === "object")
    .map((f, n) => {
      const estado = f.ok !== true ? "falha" : texto(f.aviso) ? "aviso" : "ok";
      const itens = typeof f.itens === "number" ? (f.itens > 0 ? `${numero(f.itens)} ${f.itens === 1 ? "imóvel" : "imóveis"}` : "nenhum imóvel") : "";
      return {
        id: texto(f.id) || `fonte-${n}`,
        nome: texto(f.nome) || texto(f.id) || "Fonte sem nome",
        estado,
        rotulo: estado === "falha" ? "Falhou na última coleta" : itens || "Quantidade não informada",
        mensagem: [texto(f.erro), texto(f.aviso)].filter(Boolean).join(". "),
        quando: dataHoraBreve(f.coletado_em),
      };
    })
    .sort((a, b) => ORDEM[a.estado] - ORDEM[b.estado]);
  return { fontes, comProblema: fontes.filter((f) => f.estado !== "ok").length };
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
