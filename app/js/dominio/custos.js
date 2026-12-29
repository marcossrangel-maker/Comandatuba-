/**
 * Custo total de uma arrematação e simulação do pagamento parcelado. Funções puras.
 *
 * Os itens e os percentuais de partida vêm do catálogo (`regras.json`, bloco `custos`); quem usa informa
 * o lance e os valores que já editou. Nada aqui decide o que a lei exige: os números são estimativas
 * e a tela mostra a nota de cada item (por exemplo, o aviso para confirmar a alíquota do ITBI).
 */

/** Arredonda para centavos. */
export function centavos(valor) {
  return Math.round((Number(valor) + Number.EPSILON) * 100) / 100;
}

function numeroValido(v) {
  return typeof v === "number" && Number.isFinite(v) && v >= 0;
}

/** Itens de custo que se aplicam à modalidade (sem modalidade, todos). */
export function itensDeCusto(custos, modalidade) {
  if (!custos || !Array.isArray(custos.itens)) return [];
  return custos.itens.filter(
    (i) => i && typeof i.id === "string" && (!modalidade || !Array.isArray(i.modalidades) || !i.modalidades.length || i.modalidades.includes(modalidade)),
  );
}

/**
 * Valor em uso de um item: o que a pessoa informou, ou o padrão do catálogo, ou zero.
 * Para `pct_lance` o número é um percentual; para `valor`, reais.
 */
export function valorDoItem(item, valores) {
  const informado = valores ? valores[item.id] : undefined;
  if (numeroValido(informado)) return informado;
  return numeroValido(item.padrao) ? item.padrao : 0;
}

/**
 * @param {object} p
 * @param {number} p.lance valor do lance
 * @param {object} p.custos bloco `custos` do catálogo
 * @param {string} [p.modalidade]
 * @param {Record<string, number>} [p.valores] valores editados por id do item
 * @param {number} [p.areaHa]
 * @param {number} [p.avaliacao]
 * @returns {{lance: number, linhas: {id: string, titulo: string, tipo: string, pct: number | null, valor: number,
 *   padrao: boolean, nota: string, regra: string | null}[], adicionais: number, total: number,
 *   totalPorHa: number | null, pctAvaliacao: number | null, acrescimoPct: number | null} | null}
 *   null quando o lance não é um número positivo
 */
export function calcularCustos({ lance, custos, modalidade, valores, areaHa, avaliacao }) {
  if (!numeroValido(lance) || lance <= 0) return null;
  const linhas = itensDeCusto(custos, modalidade).map((item) => {
    const bruto = valorDoItem(item, valores);
    const pct = item.tipo === "pct_lance" ? bruto : null;
    const informado = valores ? valores[item.id] : undefined;
    return {
      id: item.id,
      titulo: item.titulo,
      tipo: item.tipo,
      pct,
      valor: centavos(pct === null ? bruto : (lance * pct) / 100),
      padrao: !numeroValido(informado),
      nota: typeof item.nota === "string" ? item.nota : "",
      regra: item.regra ?? null,
    };
  });
  const adicionais = centavos(linhas.reduce((soma, l) => soma + l.valor, 0));
  const total = centavos(lance + adicionais);
  return {
    lance: centavos(lance),
    linhas,
    adicionais,
    total,
    totalPorHa: numeroValido(areaHa) && areaHa > 0 ? centavos(total / areaHa) : null,
    pctAvaliacao: numeroValido(avaliacao) && avaliacao > 0 ? Math.round((total / avaliacao) * 1000) / 10 : null,
    acrescimoPct: Math.round((adicionais / lance) * 1000) / 10,
  };
}

/**
 * Lance máximo para que o total (lance + custos) não passe de `totalDesejado`.
 * total = lance × (1 + soma dos percentuais) + soma dos valores fixos.
 * @returns {number | null} null quando os custos fixos já consomem o total
 */
export function lanceParaTotal({ totalDesejado, custos, modalidade, valores }) {
  if (!numeroValido(totalDesejado) || totalDesejado <= 0) return null;
  let pct = 0;
  let fixos = 0;
  for (const item of itensDeCusto(custos, modalidade)) {
    const v = valorDoItem(item, valores);
    if (item.tipo === "pct_lance") pct += v;
    else fixos += v;
  }
  const lance = (totalDesejado - fixos) / (1 + pct / 100);
  if (!(lance > 0)) return null;
  // Arredonda para baixo, em centavos, e garante que o total recalculado não ultrapasse o desejado.
  let resultado = Math.floor(lance * 100) / 100;
  const total = (l) => calcularCustos({ lance: l, custos, modalidade, valores })?.total ?? Infinity;
  while (resultado > 0 && total(resultado) > totalDesejado) resultado = centavos(resultado - 0.01);
  return resultado > 0 ? resultado : null;
}

/**
 * Simulação nominal do pagamento parcelado em leilão judicial: entrada à vista e saldo em parcelas mensais
 * iguais, sem correção monetária (o indexador é o da proposta ou do edital).
 * Os limites (entrada mínima e número máximo de parcelas) vêm de `custos.parcelamento_judicial`.
 *
 * @returns {{entrada: number, saldo: number, parcelas: number, valorParcela: number, entradaPct: number,
 *   limites: {entradaMinPct: number, parcelasMax: number}, problemas: ("entrada_baixa" | "parcelas_demais")[]} | null}
 */
export function simularParcelamento({ lance, entradaPct, parcelas, regra }) {
  if (!numeroValido(lance) || lance <= 0 || !regra) return null;
  const entradaMinPct = numeroValido(regra.entrada_min_pct) ? regra.entrada_min_pct : 0;
  const parcelasMax = numeroValido(regra.parcelas_max) && regra.parcelas_max >= 1 ? Math.floor(regra.parcelas_max) : 1;
  const pct = numeroValido(entradaPct) ? Math.min(entradaPct, 100) : entradaMinPct;
  const n = numeroValido(parcelas) && parcelas >= 1 ? Math.floor(parcelas) : parcelasMax;
  const entrada = centavos((lance * pct) / 100);
  const saldo = centavos(lance - entrada);
  const problemas = [];
  if (pct < entradaMinPct) problemas.push("entrada_baixa");
  if (n > parcelasMax) problemas.push("parcelas_demais");
  return {
    entrada,
    saldo,
    parcelas: n,
    valorParcela: saldo > 0 ? centavos(saldo / n) : 0,
    entradaPct: pct,
    limites: { entradaMinPct, parcelasMax },
    problemas,
  };
}
