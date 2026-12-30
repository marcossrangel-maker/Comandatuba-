/**
 * Imóvel anunciado mais de uma vez: a coleta junta os anúncios em um registro e guarda os demais em
 * `outras_fontes`, cada um com o id que tinha. O que a pessoa gravou antes da junção (acompanhamento, pedido e
 * resultado da análise) continua no banco com o id antigo. Estas funções puras fazem o app achar tudo pelo id do
 * registro atual, sem regravar nada.
 */

/** Põe em `porId` os ids absorvidos, apontando para o registro que os reuniu. Id que ainda existe não muda. */
export function comAbsorvidos(porId) {
  for (const imovel of [...porId.values()]) {
    for (const outra of imovel.outras_fontes ?? []) {
      if (typeof outra.id === "string" && outra.id && !porId.has(outra.id)) porId.set(outra.id, imovel);
    }
  }
  return porId;
}

/** Ids com que o imóvel pode estar gravado: o pedido, o do registro atual e os absorvidos por ele. */
function idsPossiveis(id, porId) {
  const imovel = porId.get(id);
  if (!imovel) return [id];
  const absorvidos = (imovel.outras_fontes ?? []).map((o) => o.id).filter((i) => porId.get(i) === imovel);
  return [...new Set([id, imovel.id, ...absorvidos])];
}

/** Documento do imóvel em uma lista do banco (dd, dd_pedidos): o do próprio id e, sem ele, o de um id absorvido. */
export function documentoDoImovel(lista, id, porId) {
  if (!id) return null;
  for (const candidato of idsPossiveis(id, porId)) {
    const doc = lista.find((d) => d && d.id === candidato);
    if (doc) return doc;
  }
  return null;
}

/**
 * Catálogo pela identidade atual de cada imóvel. O item gravado com um id absorvido passa a responder pelo id do
 * registro que o reuniu, com `gravado_como` dizendo onde ele está no banco. Se os dois ids estão no catálogo,
 * ficam os dois itens: nenhum esconde as anotações do outro.
 * @param {Map<string, object>} gravado id no banco -> documento
 * @param {Map<string, object>} porId imóveis dos dados, já com os absorvidos
 */
export function catalogoPorImovel(gravado, porId) {
  const saida = new Map();
  for (const [id, doc] of gravado) {
    const atual = porId.get(id)?.id ?? id;
    if (atual === id || gravado.has(atual) || saida.has(atual)) saida.set(id, doc);
    else saida.set(atual, { ...doc, id: atual, gravado_como: id });
  }
  return saida;
}

/** Id com que o item do catálogo está no banco, a partir do id que as telas usam. */
export function idNoBanco(id, gravado, porId) {
  if (gravado.has(id)) return id;
  return catalogoPorImovel(gravado, porId).get(id)?.gravado_como ?? id;
}
