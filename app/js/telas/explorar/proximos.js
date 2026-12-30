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
 * @returns {{iso: string, quando: number, municipio: string}[]} do mais próximo para o mais distante
 */
export function leiloesProximos(documentos, porId, agora) {
  const saida = [];
  for (const doc of documentos) {
    const imovel = porId.get(doc.id);
    if (!imovel || ETAPAS_FORA.includes(doc.etapa)) continue;
    const { iso, quando, urgencia } = prazoDe(imovel, situacao(imovel, agora), agora);
    if (!iso || urgencia.dias === null || urgencia.dias > DIAS_DE_DECISAO) continue;
    saida.push({ iso, quando, municipio: imovel.municipio || "" });
  }
  return saida.sort((a, b) => a.quando - b.quando);
}

/** "seg, 4/01" */
const diaDaSemanaEData = (iso) => `${dataCurta(iso).split(",")[0]}, ${dataHoraBreve(iso).split(" ")[0].replace(/^0/, "")}`;

/**
 * Onde ficam: "Franco da Rocha e Indaiatuba" até dois municípios; acima disso, "Franco da Rocha e mais 2 municípios".
 * Todos no mesmo lugar: "os dois em Itu", "todos em Itu". "" quando o primeiro não tem município.
 */
function lugares(proximos) {
  const nomes = proximos.map((p) => p.municipio);
  const [primeiro] = nomes;
  if (!primeiro) return "";
  if (proximos.length === 1) return primeiro;
  if (nomes.some((nome) => !nome)) return `${primeiro} e mais ${proximos.length - 1}`;
  const distintos = [...new Set(nomes)];
  if (distintos.length === 1) return `${proximos.length === 2 ? "os dois" : "todos"} em ${primeiro}`;
  if (distintos.length === 2) return `${distintos[0]} e ${distintos[1]}`;
  return `${primeiro} e mais ${distintos.length - 1} municípios`;
}

/** "2 leilões que você acompanha em até 7 dias: Franco da Rocha e Indaiatuba. O próximo: seg, 4/01." "" sem nenhum. */
export function textoDosProximos(proximos) {
  if (!proximos.length) return "";
  const inicio = `${plural(proximos.length, "leilão", "leilões")} que você acompanha em até ${DIAS_DE_DECISAO} dias`;
  const dia = diaDaSemanaEData(proximos[0].iso);
  const onde = lugares(proximos);
  if (proximos.length === 1) return `${inicio}: ${[onde, dia].filter(Boolean).join(", ")}.`;
  return `${inicio}${onde ? `: ${onde}` : ""}. O próximo: ${dia}.`;
}
