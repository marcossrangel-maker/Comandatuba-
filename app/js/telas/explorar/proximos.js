/**
 * Lembrete no alto do Explorar: imóveis acompanhados com leilão em até 7 dias, pela data de prazoDe. Mesmo prazo e mesmas
 * etapas do bloco "Precisa de decisão" do Catálogo, para o número daqui e o da aba dizerem a mesma coisa.
 */
import { prazoDe, situacao } from "../../dominio/imovel.js";
import { dataCurta, dataHoraBreve, plural } from "../../dominio/formato.js";
import { DIAS_DE_DECISAO, ETAPAS_FORA } from "../catalogo/pendencias.js";

/**
 * @param {Iterable<{id: string, etapa?: string}>} documentos itens do catálogo
 * @param {Map<string, object>} porId imóveis dos dados atuais
 * @param {number} agora
 * @returns {{iso: string, quando: number}[]} do mais próximo para o mais distante
 */
export function leiloesProximos(documentos, porId, agora) {
  const saida = [];
  for (const doc of documentos) {
    const imovel = porId.get(doc.id);
    if (!imovel || ETAPAS_FORA.includes(doc.etapa)) continue;
    const { iso, quando, urgencia } = prazoDe(imovel, situacao(imovel, agora), agora);
    if (iso && urgencia.dias !== null && urgencia.dias <= DIAS_DE_DECISAO) saida.push({ iso, quando });
  }
  return saida.sort((a, b) => a.quando - b.quando);
}

/** "seg, 4/01" */
const diaDaSemanaEData = (iso) => `${dataCurta(iso).split(",")[0]}, ${dataHoraBreve(iso).split(" ")[0].replace(/^0/, "")}`;

/** "2 leilões que você acompanha em até 7 dias. O próximo: seg, 4/01." "" sem nenhum. */
export function textoDosProximos(proximos) {
  if (!proximos.length) return "";
  const inicio = `${plural(proximos.length, "leilão", "leilões")} que você acompanha em até ${DIAS_DE_DECISAO} dias`;
  const dia = diaDaSemanaEData(proximos[0].iso);
  return proximos.length === 1 ? `${inicio}: ${dia}.` : `${inicio}. O próximo: ${dia}.`;
}
