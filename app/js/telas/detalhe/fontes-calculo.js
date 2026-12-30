/**
 * Outros anúncios do mesmo imóvel, para a tabela "Também anunciado em" do detalhe: uma linha para cada
 * combinação de data, lance mínimo e site. Um mesmo lote judicial costuma aparecer em vários sites e, dentro de
 * um site, na página de vários leiloeiros: o coletor junta tudo em um registro e guarda os demais em `outras_fontes`.
 */
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { deIso, partesIso, pracasDe } from "../../dominio/imovel.js";
import { dataEHora, dominioDe, juntarNomes, reais } from "./calculos.js";

/** Os mesmos nomes que o coletor usa (collector/garimpo/deduplicar.py). Site fora da lista aparece pelo endereço. */
const NOMES_DE_SITE = {
  "venda-imoveis.caixa.gov.br": "Caixa",
  "comprei.pgfn.gov.br": "Comprei (PGFN)",
  "superbid.net": "Superbid",
  "megaleiloes.com.br": "Mega Leilões",
  "leiloesjudiciais.com.br": "Leilões Judiciais",
  "grupolance.com.br": "Grupo Lance",
  "portalzuk.com.br": "Portal Zuk",
  "leilaovip.com.br": "Leilão VIP",
  "d1lance.com.br": "D1Lance",
  "frazaoleiloes.com.br": "Frazão Leilões",
  "sodresantoro.com.br": "Sodré Santoro",
  "kwara.com.br": "Kwara",
};

/** Diferença a partir da qual dois lances contam como valores diferentes: a mesma do coletor. */
const DIFERENCA_DE_LANCE = 0.005;

export function nomeDoSite(url) {
  const dominio = dominioDe(url);
  const conhecido = Object.keys(NOMES_DE_SITE).find((d) => dominio === d || dominio.endsWith(`.${d}`));
  return conhecido ? NOMES_DE_SITE[conhecido] : dominio;
}

const lanceValido = (v) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? v : null);

/** Data para a linha: "31/12/2026, 10h". */
export const dataDaLinha = (iso) => dataEHora(iso).replace(", às ", ", ");

/** O outro anúncio diz o mesmo que uma das datas do principal? Sem hora em um deles, basta o mesmo dia. */
function mesmaData(iso, outra) {
  const [a, b] = [partesIso(iso), partesIso(outra)];
  if (!a || !b) return false;
  const mesmoDia = a.ano === b.ano && a.mes === b.mes && a.dia === b.dia;
  return a.temHora && b.temHora ? a.instante === b.instante : mesmoDia;
}

/**
 * Linhas da tabela, em ordem de data (sem data no fim), de valor e de site.
 * @param {object} imovel registro principal, com `outras_fontes`
 * @returns {{chave: string, data: string, lance: string, site: string, difere: string, repete: boolean, naAvaliacao: boolean, itens: {url: string}[]}[]}
 *   data e lance: texto pronto, "" quando o anúncio não informa; difere: "" ou o que não bate com o principal;
 *   repete: os dois anúncios informam data e valor, e eles batem (sem `difere` pode ser só falta do que comparar);
 *   naAvaliacao: o valor é o da avaliação, e não um lance deste anúncio
 */
export function linhasDeOutrasFontes(imovel) {
  const pracas = pracasDe(imovel);
  const datas = [imovel.proxima_data, ...pracas.map((p) => p.data)].filter((d) => deIso(d) !== null);
  const lances = [imovel.lance_min, ...pracas.map((p) => p.lance_min)].map(lanceValido).filter((v) => v !== null);
  const avaliacao = lanceValido(imovel.avaliacao);
  const linhas = new Map();
  const vistos = new Set();
  for (const o of Array.isArray(imovel.outras_fontes) ? imovel.outras_fontes : []) {
    const atributos = o && typeof o === "object" ? atributosLinkExterno(o.url) : null;
    if (!atributos || vistos.has(atributos.href)) continue;
    vistos.add(atributos.href);
    const site = nomeDoSite(atributos.href);
    if (!site) continue;
    const quando = deIso(o.proxima_data);
    const lance = lanceValido(o.lance_min);
    const data = quando === null ? "" : dataDaLinha(o.proxima_data);
    const chave = `${data}|${lance ?? ""}|${site}`;
    if (!linhas.has(chave)) {
      // Só conta como diferente o que os dois anúncios informam.
      const outraData = quando !== null && datas.length > 0 && !datas.some((d) => mesmaData(d, o.proxima_data));
      const nosLances = lance !== null && lances.some((v) => Math.abs(v - lance) < DIFERENCA_DE_LANCE * v);
      const outroLance = lance !== null && lances.length > 0 && !nosLances;
      const naAvaliacao = lance !== null && lance === avaliacao && !nosLances;
      const difere = outraData && outroLance ? "Data e valor diferentes" : outraData ? "Data diferente" : outroLance ? "Valor diferente" : "";
      const repete = quando !== null && datas.length > 0 && !outraData && nosLances;
      linhas.set(chave, { chave, data, lance: lance === null ? "" : reais(lance), site, difere, repete, naAvaliacao, itens: [], ordem: [quando ?? Infinity, lance ?? Infinity] });
    }
    linhas.get(chave).itens.push({ url: atributos.href });
  }
  return [...linhas.values()]
    .sort((a, b) => comparar(a.ordem[0], b.ordem[0]) || comparar(a.ordem[1], b.ordem[1]) || a.site.localeCompare(b.site))
    .map(({ ordem: _, ...linha }) => linha);
}

/** Com mais anúncios do que isto, a tela mostra só os que não batem com o principal e recolhe os iguais. */
const MAXIMO_A_VISTA = 5;

const contar = (lista) => lista.reduce((n, l) => n + l.itens.length, 0);

/** Anúncio que não diz nem a data nem o valor: não ajuda a comparar. */
const semDados = (l) => !l.data && !l.lance;

/**
 * Separa as linhas que ficam à vista das que ficam recolhidas. As quantidades são de anúncios, não de linhas.
 * @param {ReturnType<typeof linhasDeOutrasFontes>} linhas
 * @returns {{aVista: object[], iguais: object[], quantosIguais: number, vazios: {url: string, site: string}[]}} vazios:
 *   anúncios sem data nem valor, em uma lista só
 */
export function separarIguais(linhas) {
  const vazios = linhas.filter(semDados).flatMap((l) => l.itens.map((i) => ({ ...i, site: l.site })));
  const comDados = linhas.filter((l) => !semDados(l));
  if (contar(comDados) <= MAXIMO_A_VISTA) return { aVista: comDados, iguais: [], quantosIguais: 0, vazios };
  const destaca = (l) => Boolean(l.difere || l.naAvaliacao);
  const iguais = comDados.filter((l) => !destaca(l));
  return { aVista: comDados.filter(destaca), iguais, quantosIguais: contar(iguais), vazios };
}

/**
 * Quantos anúncios repetem este e quantos diferem, em frase: "O mesmo imóvel aparece em mais 6 anúncios: 4 repetem a
 * data e o valor deste, 1 traz data ou valor diferente e 1 não informa nenhum dos dois."
 * @param {ReturnType<typeof linhasDeOutrasFontes>} linhas
 */
export function resumoDasFontes(linhas) {
  const conhecidas = linhas.filter((l) => !semDados(l));
  const diferem = conhecidas.filter((l) => l.difere);
  const repetem = conhecidas.filter((l) => !l.difere);
  const vazias = linhas.filter(semDados);
  const total = contar(linhas);
  // Só repete quem informa a data e o valor, e quando este anúncio também informa os dois.
  const completas = repetem.every((l) => l.repete);
  const parte = (lista, um, varios) => {
    const n = contar(lista);
    return n === 0 ? "" : `${n} ${n === 1 ? um : varios}`;
  };
  const partes = [
    completas
      ? parte(repetem, "repete a data e o valor deste", "repetem a data e o valor deste")
      : parte(repetem, "não contradiz este", "não contradizem este"),
    parte(diferem, "traz data ou valor diferente", "trazem data ou valor diferente"),
    parte(vazias, "não informa nenhum dos dois", "não informam nenhum dos dois"),
  ].filter(Boolean);
  return `O mesmo imóvel aparece em mais ${total} ${total === 1 ? "anúncio" : "anúncios"}: ${juntarNomes(partes)}.`;
}

/** Domínio sem os subdomínios: "documentacaoleilao.portalzuk.com.br" vira "portalzuk.com.br". */
export function siteDe(url) {
  const partes = dominioDe(url).split(".");
  return partes.slice(/^(com|gov|jus|net|org|leg|adv|eco)$/.test(partes[partes.length - 2]) ? -3 : -2).join(".");
}

/**
 * Documentos do anúncio principal e os que a coleta trouxe de outros anúncios do mesmo imóvel. O documento não diz de
 * qual anúncio veio: vale o site dele. É do principal o que está no site do anúncio ou no do leiloeiro; sem anúncio em
 * outro site, não há de onde mais ter vindo.
 * @param {object} imovel
 * @param {{url: string}[]} docs
 * @returns {{deste: object[], deOutros: object[]}}
 */
export function separarDocumentos(imovel, docs) {
  const principal = siteDe(imovel.url);
  const emOutroSite = (Array.isArray(imovel.outras_fontes) ? imovel.outras_fontes : []).some((o) => {
    const site = siteDe(o?.url);
    return site && site !== principal;
  });
  if (!emOutroSite) return { deste: docs, deOutros: [] };
  const leiloeiro = String(imovel.leiloeiro ?? "").toLowerCase();
  const daqui = (d) => {
    const site = siteDe(d.url);
    return site === principal || leiloeiro.includes(site);
  };
  return { deste: docs.filter(daqui), deOutros: docs.filter((d) => !daqui(d)) };
}

const comparar = (a, b) => (a === b ? 0 : a < b ? -1 : 1);
