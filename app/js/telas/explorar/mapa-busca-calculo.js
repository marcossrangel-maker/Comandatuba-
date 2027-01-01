/**
 * Contas da busca no mapa: o que é "local" no filtro (cidades, regiões e distância da capital), quantos
 * imóveis há em cada região e em cada cidade, as paradas da régua de distância e os avisos de escolhas que
 * se anulam. A regra do filtro continua em dominio/filtros.js: aqui só se pergunta a ela.
 * Tudo puro e testado em app/tests/unidade/mapa-busca.test.mjs.
 */
import { criarPredicado } from "../../dominio/filtros.js";
import { numero, plural } from "../../dominio/formato.js";

/** Paradas da régua, em km em linha reta a partir da capital. Depois da última vem "qualquer distância". */
export const PARADAS_KM = [25, 50, 75, 100, 125, 150, 175, 200, 250, 300, 400, 500];

/** Paradas com o valor em uso incluído (uma busca salva pode ter 110 km, por exemplo). */
export function paradasDe(atual) {
  if (typeof atual !== "number" || !(atual > 0) || PARADAS_KM.includes(atual)) return PARADAS_KM;
  return [...PARADAS_KM, atual].sort((a, b) => a - b);
}

/** Posição da régua para o valor; a última posição (paradas.length) é "qualquer distância". */
export function posicaoDe(paradas, km) {
  const i = typeof km === "number" ? paradas.indexOf(km) : -1;
  return i < 0 ? paradas.length : i;
}

/** Valor da posição da régua: km, ou null para "qualquer distância". */
export function kmDaPosicao(paradas, posicao) {
  const i = Math.round(Number(posicao));
  return i >= 0 && i < paradas.length ? paradas[i] : null;
}

export function rotuloDaDistancia(km) {
  return typeof km === "number" ? `Até ${numero(km)} km da capital` : "Qualquer distância";
}

/** O filtro tem algum critério de local? */
export function temLocal(filtro) {
  return filtro.municipios.length > 0 || filtro.mesorregioes.length > 0 || filtro.dist_max_km !== null;
}

/** O mesmo filtro sem os critérios de local. */
export function semLocal(filtro) {
  return { ...filtro, municipios: [], mesorregioes: [], dist_max_km: null };
}

/** Assinatura dos critérios de local: muda só quando a área da busca muda. */
export function chaveDoLocal(filtro) {
  return JSON.stringify([[...filtro.municipios].sort((a, b) => a - b), [...filtro.mesorregioes].sort(), filtro.dist_max_km]);
}

/**
 * Teste de município para desenhar a área da busca: o mesmo critério de local do filtro, visto pelo município.
 * @returns {(municipio: {ibge: number, mesorregiao?: string, dist_capital_km?: number} | undefined) => boolean}
 */
export function testeDeArea(filtro) {
  const restringe = filtro.mesorregioes.length > 0 || filtro.municipios.length > 0;
  const limite = filtro.dist_max_km;
  return (municipio) => {
    if (!municipio) return false;
    if (restringe && !filtro.mesorregioes.includes(municipio.mesorregiao) && !filtro.municipios.includes(municipio.ibge)) return false;
    if (limite !== null && !(municipio.dist_capital_km <= limite)) return false;
    return true;
  };
}

/**
 * Quantos imóveis há por cidade e por região, com os outros filtros em uso.
 * - por cidade: sem nenhum critério de local (é o que a busca por nome mostra);
 * - por região: sem cidades nem regiões, mas com o limite de distância (é o que escolher a região traria).
 *
 * @returns {{porMunicipio: Map<number, number>, porRegiao: Map<string, number>}}
 */
export function contagensDoMapa(imoveis, filtro, agora) {
  const lista = Array.isArray(imoveis) ? imoveis : [];
  const porMunicipio = new Map();
  const porRegiao = new Map();
  const livre = criarPredicado(semLocal(filtro), agora);
  const comDistancia = criarPredicado({ ...filtro, municipios: [], mesorregioes: [] }, agora);
  for (const imovel of lista) {
    if (!livre(imovel)) continue;
    const ibge = imovel.ibge === null || imovel.ibge === undefined ? NaN : Number(imovel.ibge);
    if (Number.isInteger(ibge)) porMunicipio.set(ibge, (porMunicipio.get(ibge) ?? 0) + 1);
    if (typeof imovel.mesorregiao === "string" && imovel.mesorregiao && comDistancia(imovel)) {
      porRegiao.set(imovel.mesorregiao, (porRegiao.get(imovel.mesorregiao) ?? 0) + 1);
    }
  }
  return { porMunicipio, porRegiao };
}

/**
 * Quantos imóveis a busca traria com este limite de distância (null: sem limite) e, deles, quantos entram sem
 * distância conhecida: o filtro deixa passar o anúncio que não informa o dado, e no mapa ele não tem lugar.
 * @returns {{total: number, semDistancia: number}} semDistancia é sempre 0 sem limite
 */
export function contarComDistancia(imoveis, filtro, agora, km) {
  const teste = criarPredicado({ ...filtro, dist_max_km: km }, agora);
  let total = 0;
  let semDistancia = 0;
  for (const imovel of Array.isArray(imoveis) ? imoveis : []) {
    if (!teste(imovel)) continue;
    total += 1;
    if (km !== null && !(typeof imovel.dist_capital_km === "number" && Number.isFinite(imovel.dist_capital_km))) semDistancia += 1;
  }
  return { total, semDistancia };
}

/**
 * A contagem do painel de distância, dizendo quando parte dela não está no mapa:
 * "8 imóveis, 1 deles sem distância conhecida".
 * @param {{total: number, semDistancia: number}} contagem
 */
export function textoDaContagem({ total, semDistancia }) {
  if (total === 0) return "nenhum imóvel";
  const base = plural(total, "imóvel", "imóveis");
  if (!semDistancia) return base;
  if (total === 1) return `${base}, sem distância conhecida`;
  if (semDistancia >= total) return `${base}, todos sem distância conhecida`;
  return `${base}, ${numero(semDistancia)} deles sem distância conhecida`;
}

/** Nome da região como o mapa escreve: sem o "Paulista" do fim, que todas as do estado poderiam ter. */
export function nomeCurtoDaRegiao(nome) {
  return String(nome ?? "").replace(/\s+Paulista$/, "");
}

/**
 * Regiões do estado, da mais próxima à mais distante da capital (pela distância média dos municípios).
 * @param {{lista: Array<{ibge: number, mesorregiao?: string, dist_capital_km?: number}>} | null} municipios
 * @returns {Array<{nome: string, curto: string, ibges: number[], kmMinimo: number | null, kmMedio: number | null}>}
 */
export function regioesDoEstado(municipios) {
  const grupos = new Map();
  for (const m of municipios?.lista ?? []) {
    if (typeof m.mesorregiao !== "string" || !m.mesorregiao) continue;
    if (!grupos.has(m.mesorregiao)) grupos.set(m.mesorregiao, { ibges: [], kms: [] });
    const g = grupos.get(m.mesorregiao);
    g.ibges.push(m.ibge);
    if (typeof m.dist_capital_km === "number") g.kms.push(m.dist_capital_km);
  }
  const regioes = [...grupos.entries()].map(([nome, g]) => ({
    nome,
    curto: nomeCurtoDaRegiao(nome),
    ibges: g.ibges,
    kmMinimo: g.kms.length ? Math.min(...g.kms) : null,
    kmMedio: g.kms.length ? g.kms.reduce((s, v) => s + v, 0) / g.kms.length : null,
  }));
  return regioes.sort((a, b) => (a.kmMedio ?? Infinity) - (b.kmMedio ?? Infinity) || a.nome.localeCompare(b.nome, "pt-BR"));
}

/**
 * Cidades mais conhecidas de cada região, para quem não a conhece pelo nome do IBGE ("Macro Metropolitana
 * Paulista" é a região de Sorocaba, Jundiaí e Bragança). O teste de unidade confere, com a lista de
 * municípios do IBGE, que cada cidade pertence mesmo à região em que está escrita.
 */
export const CIDADES_DA_REGIAO = {
  "Metropolitana de São Paulo": ["São Paulo", "Guarulhos", "Santos"],
  "Macro Metropolitana Paulista": ["Sorocaba", "Jundiaí", "Bragança Paulista"],
  Campinas: ["Campinas", "Mogi Guaçu", "São João da Boa Vista"],
  Piracicaba: ["Piracicaba", "Limeira", "Rio Claro"],
  "Vale do Paraíba Paulista": ["São José dos Campos", "Taubaté", "Caraguatatuba"],
  "Litoral Sul Paulista": ["Registro", "Itanhaém", "Peruíbe"],
  Itapetininga: ["Itapetininga", "Tatuí", "Itapeva"],
  Araraquara: ["Araraquara", "São Carlos", "Matão"],
  Bauru: ["Bauru", "Botucatu", "Jaú"],
  "Ribeirão Preto": ["Ribeirão Preto", "Franca", "Barretos"],
  Assis: ["Assis", "Ourinhos"],
  Marília: ["Marília", "Tupã"],
  "São José do Rio Preto": ["São José do Rio Preto", "Catanduva", "Votuporanga"],
  Araçatuba: ["Araçatuba", "Birigui", "Andradina"],
  "Presidente Prudente": ["Presidente Prudente", "Dracena", "Adamantina"],
};

/**
 * "Inclui Sorocaba, Jundiaí e Bragança Paulista"; "" para região sem cidades anotadas.
 * @param {string} nome
 * @param {number} [limite] quantas cidades citar (em tela estreita cabem duas)
 */
export function cidadesDaRegiao(nome, limite = Infinity) {
  const cidades = (CIDADES_DA_REGIAO[nome] ?? []).slice(0, limite);
  return cidades.length ? `Inclui ${enumerar(cidades)}` : "";
}

/** Texto do botão de regiões: "Regiões", o nome da única escolhida ou "Campinas +2". */
export function resumoDasRegioes(escolhidas) {
  if (!escolhidas.length) return "Regiões";
  const primeiro = nomeCurtoDaRegiao(escolhidas[0]);
  return escolhidas.length === 1 ? primeiro : `${primeiro} +${escolhidas.length - 1}`;
}

/**
 * Municípios das cidades e regiões escolhidas que ficam inteiras além do limite de distância (códigos IBGE):
 * é o que o mapa desenha em traço interrompido, porque nada dali entra na busca.
 * @param {{mesorregioes: string[], municipios: number[], dist_max_km: number | null}} filtro
 * @param {{porIbge: Map<number, {dist_capital_km?: number}>} | null | undefined} municipios
 * @param {Array<{nome: string, ibges: number[], kmMinimo: number | null}>} regioes
 * @returns {number[]}
 */
export function lugaresAlemDoLimite(filtro, municipios, regioes) {
  const limite = filtro.dist_max_km;
  if (typeof limite !== "number") return [];
  const alem = new Set();
  for (const nome of filtro.mesorregioes) {
    const regiao = regioes.find((r) => r.nome === nome);
    if (regiao && regiao.kmMinimo !== null && regiao.kmMinimo > limite) for (const ibge of regiao.ibges) alem.add(ibge);
  }
  for (const ibge of filtro.municipios) {
    const km = municipios?.porIbge.get(ibge)?.dist_capital_km;
    if (typeof km === "number" && km > limite) alem.add(ibge);
  }
  return [...alem];
}

/**
 * Cidades e regiões escolhidas que ficam inteiras além do limite de distância: com os dois critérios juntos,
 * nada delas aparece. A cidade de uma região que já está na lista não é repetida, e a região vem escrita como
 * região ("a região Marília"), para não se confundir com a cidade de mesmo nome.
 * @returns {{nomes: string[], limite: number} | null} nomes prontos para a frase: cidades, depois regiões
 */
export function foraDoLimite(filtro, municipios, regioes) {
  const limite = filtro.dist_max_km;
  if (typeof limite !== "number") return null;
  const alem = new Set();
  for (const regiao of filtro.mesorregioes) {
    const dados = regioes.find((r) => r.nome === regiao);
    if (dados && dados.kmMinimo !== null && dados.kmMinimo > limite) alem.add(regiao);
  }
  const nomes = [];
  for (const ibge of filtro.municipios) {
    const m = municipios?.porIbge.get(ibge);
    if (m && typeof m.dist_capital_km === "number" && m.dist_capital_km > limite && !alem.has(m.mesorregiao)) nomes.push(m.nome);
  }
  for (const regiao of alem) nomes.push(`a região ${nomeCurtoDaRegiao(regiao)}`);
  return nomes.length ? { nomes, limite } : null;
}

/**
 * Texto do aviso depois de "buscar só aqui": diz quando o limite de distância saiu junto, porque a cidade ou a
 * região fica além dele ("Busca só em Tupã, sem o limite de 100 km").
 * @param {string} texto o que foi feito
 * @param {object} antes filtro de antes
 * @param {object} depois filtro aplicado
 */
export function comLimiteRetirado(texto, antes, depois) {
  const caiu = typeof antes.dist_max_km === "number" && depois.dist_max_km === null;
  return caiu ? `${texto}, sem o limite de ${numero(antes.dist_max_km)} km` : texto;
}

/**
 * Pé do mapa depois de tocar em uma região: "Campinas na busca: 6 imóveis, 7 no total" (o total só quando há
 * outros lugares na busca e ele difere) ou "Campinas saiu da busca: 17 imóveis no total". Com o painel de
 * regiões aberto, a barra de resultados fica atrás do topo fixo, e é aqui que a pessoa vê quanto a busca tem.
 * @param {{nome: string, curto: string}} regiao
 * @param {{mesorregioes: string[], municipios: number[]}} filtro
 * @param {number} naRegiao imóveis da região com os outros filtros em uso
 * @param {number} total imóveis da busca inteira
 */
export function notaDaRegiao(regiao, filtro, naRegiao, total) {
  const quantos = (n) => (n === 0 ? "nenhum imóvel" : plural(n, "imóvel", "imóveis"));
  if (!filtro.mesorregioes.includes(regiao.nome)) return `${regiao.curto} saiu da busca: ${quantos(total)} no total`;
  const lugares = filtro.mesorregioes.length + filtro.municipios.length;
  return `${regiao.curto} na busca: ${quantos(naRegiao)}${lugares > 1 && naRegiao !== total ? `, ${numero(total)} no total` : ""}`;
}

/** "A", "A e B", "A, B e C". */
export function enumerar(nomes) {
  if (nomes.length <= 1) return nomes.join("");
  return `${nomes.slice(0, -1).join(", ")} e ${nomes[nomes.length - 1]}`;
}

/** Põe ou tira o valor da lista, sem repetir. */
export function alternar(lista, valor) {
  return lista.includes(valor) ? lista.filter((v) => v !== valor) : [...lista, valor];
}

/**
 * Filtro para "buscar só nesta cidade": troca as cidades e regiões por ela. O limite de distância cai se a
 * cidade estiver além dele (senão a busca voltaria vazia).
 */
export function soNaCidade(filtro, municipio) {
  const alem = typeof filtro.dist_max_km === "number" && municipio.dist_capital_km > filtro.dist_max_km;
  return { ...filtro, municipios: [municipio.ibge], mesorregioes: [], dist_max_km: alem ? null : filtro.dist_max_km };
}

/** Filtro para "buscar na região inteira": troca as cidades e regiões por ela, com a mesma regra da distância. */
export function soNaRegiao(filtro, regiao) {
  const alem = typeof filtro.dist_max_km === "number" && regiao.kmMinimo !== null && regiao.kmMinimo > filtro.dist_max_km;
  return { ...filtro, municipios: [], mesorregioes: [regiao.nome], dist_max_km: alem ? null : filtro.dist_max_km };
}
