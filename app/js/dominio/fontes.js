/** Nomes das fontes da coleta em linguagem comum. O nome técnico, dado pelo coletor, não diz nada a quem usa. */

const texto = (v) => (typeof v === "string" ? v.trim() : "");

const FONTES_CONHECIDAS = {
  caixa: { nome: "Imóveis à venda da Caixa", origem: "Lista oficial do banco, lida de uma cópia pública mantida por terceiros" },
  "leiloes-dados": { nome: "Anúncios de sites de leiloeiros", origem: "Cópia pública mantida por terceiros (base Imóveis em Leilão)" },
  "radar-oak": { nome: "Outros anúncios de leiloeiros", origem: "Cópia pública mantida por terceiros (Radar de leilões Oak)" },
};

/**
 * Nome e origem de uma fonte. Sem nome comum, fica o do coletor, sem o termo técnico entre parênteses.
 * @param {{id?: string, nome?: string}} fonte item de meta.fontes, ou só o id de imovel.fonte
 * @returns {{nome: string, origem: string}}
 */
export function nomeDaFonte(fonte) {
  const id = texto(fonte?.id);
  if (FONTES_CONHECIDAS[id]) return FONTES_CONHECIDAS[id];
  const nome = texto(fonte?.nome);
  const copia = /\((?:[^()]*\b)?(?:github|espelho público)\b[^()]*\)/i;
  const limpo = nome.replace(copia, "").trim();
  return { nome: limpo || id || "Fonte sem nome", origem: copia.test(nome) ? "Cópia pública mantida por terceiros" : "" };
}
