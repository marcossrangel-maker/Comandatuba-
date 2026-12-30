/**
 * Busca salva (filtro) e ordenações: contrato de dados, seção 2.
 *
 * As regras aqui precisam dar o mesmo resultado que o coletor em Python. Os vetores compartilhados
 * ficam em collector/tests/vetores_filtros.json e rodam em app/tests/unidade/filtros.test.mjs.
 */
import {
  proximaDataEfetiva,
  proximaPraca,
  lanceVigente,
  desagioPct,
  precoHa,
  pracasDe,
  temConstrucao,
  deIso,
  instante,
} from "./imovel.js";
import { semAcento, moeda, area, rotuloTipoPlural, rotuloModalidade, rotuloSinal } from "./formato.js";

const MS_DIA = 86400000;

const CAMPOS_LISTA = [
  "tipos",
  "modalidades",
  "mesorregioes",
  "municipios",
  "excluir_sinais",
  "texto_inclui",
  "texto_exclui",
];
const CAMPOS_NUMERO = [
  "preco_min",
  "preco_max",
  "area_min_ha",
  "area_max_ha",
  "dist_max_km",
  "desagio_min_pct",
  "dias_ate_leilao_max",
  "nota_min",
];

/** Critérios de uma busca (sem id, nome, ativo, notificar e criada_em). */
export const CAMPOS_FILTRO = [
  ...CAMPOS_LISTA,
  ...CAMPOS_NUMERO,
  "ocupacao",
  "com_construcao",
  "incluir_incompletos",
  "incluir_encerrados",
];

export const OCUPACOES = ["qualquer", "desocupado", "nao_ocupado"];

export const CRITERIOS_ORDENACAO = [
  "relevancia",
  "data",
  "preco_asc",
  "preco_desc",
  "preco_ha",
  "desagio",
  "novos",
  "distancia",
];

/**
 * Filtro sem nenhuma restrição além das regras padrão (sem terrenos, sem encerrados).
 * @returns {object}
 */
export function filtroPadrao() {
  return {
    tipos: [],
    modalidades: [],
    preco_min: null,
    preco_max: null,
    area_min_ha: null,
    area_max_ha: null,
    dist_max_km: null,
    mesorregioes: [],
    municipios: [],
    desagio_min_pct: null,
    dias_ate_leilao_max: null,
    ocupacao: "qualquer",
    com_construcao: null,
    nota_min: null,
    excluir_sinais: [],
    texto_inclui: [],
    texto_exclui: [],
    incluir_incompletos: true,
    incluir_encerrados: false,
  };
}

function numeroOuNulo(v) {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function listaDeTextos(v) {
  if (!Array.isArray(v)) return [];
  const saida = [];
  for (const item of v) {
    if (typeof item !== "string") continue;
    const limpo = item.trim();
    if (limpo && !saida.includes(limpo)) saida.push(limpo);
  }
  return saida;
}

function listaDeCodigos(v) {
  if (!Array.isArray(v)) return [];
  const saida = [];
  for (const item of v) {
    const n = typeof item === "string" && item.trim() !== "" ? Number(item) : item;
    if (typeof n === "number" && Number.isInteger(n) && !saida.includes(n)) saida.push(n);
  }
  return saida;
}

/**
 * Devolve só os critérios do filtro, completos e com tipos corretos. Campos ausentes recebem o padrão
 * do contrato. Não altera o objeto recebido.
 * @param {object | null | undefined} filtro
 * @returns {object}
 */
export function normalizarFiltro(filtro) {
  const f = filtro && typeof filtro === "object" ? filtro : {};
  return {
    tipos: listaDeTextos(f.tipos),
    modalidades: listaDeTextos(f.modalidades),
    preco_min: numeroOuNulo(f.preco_min),
    preco_max: numeroOuNulo(f.preco_max),
    area_min_ha: numeroOuNulo(f.area_min_ha),
    area_max_ha: numeroOuNulo(f.area_max_ha),
    dist_max_km: numeroOuNulo(f.dist_max_km),
    mesorregioes: listaDeTextos(f.mesorregioes),
    municipios: listaDeCodigos(f.municipios),
    desagio_min_pct: numeroOuNulo(f.desagio_min_pct),
    dias_ate_leilao_max: numeroOuNulo(f.dias_ate_leilao_max),
    ocupacao: OCUPACOES.includes(f.ocupacao) ? f.ocupacao : "qualquer",
    com_construcao: f.com_construcao === true ? true : f.com_construcao === false ? false : null,
    nota_min: numeroOuNulo(f.nota_min),
    excluir_sinais: listaDeTextos(f.excluir_sinais),
    texto_inclui: listaDeTextos(f.texto_inclui),
    texto_exclui: listaDeTextos(f.texto_exclui),
    incluir_incompletos: f.incluir_incompletos !== false,
    incluir_encerrados: f.incluir_encerrados === true,
  };
}

const palheiros = new WeakMap();

/** Título + descrição + município + bairro, sem acentos e em minúsculas. */
function palheiroDe(imovel) {
  let texto = palheiros.get(imovel);
  if (texto === undefined) {
    texto = semAcento(
      [imovel.titulo, imovel.descricao, imovel.municipio, imovel.bairro]
        .filter((parte) => typeof parte === "string" && parte)
        .join(" "),
    );
    palheiros.set(imovel, texto);
  }
  return texto;
}

/**
 * Prepara o filtro uma vez e devolve a função que testa cada imóvel.
 * @param {object} filtro
 * @param {Date | number | string} [agora]
 * @returns {(imovel: object) => boolean}
 */
export function criarPredicado(filtro, agora) {
  const f = normalizarFiltro(filtro);
  const t = instante(agora);
  const incompletos = f.incluir_incompletos;
  const incluir = f.texto_inclui.map(semAcento).filter(Boolean);
  const excluir = f.texto_exclui.map(semAcento).filter(Boolean);
  const restringeLocal = f.mesorregioes.length > 0 || f.municipios.length > 0;

  /** Restrição numérica: dado ausente segue incluir_incompletos. */
  const cabe = (valor, minimo, maximo) => {
    if (minimo === null && maximo === null) return true;
    if (valor === null) return incompletos;
    if (minimo !== null && valor < minimo) return false;
    if (maximo !== null && valor > maximo) return false;
    return true;
  };

  return (imovel) => {
    if (!imovel || typeof imovel !== "object") return false;

    const tipo = typeof imovel.tipo === "string" && imovel.tipo ? imovel.tipo : "area_rural";
    if (f.tipos.length === 0) {
      if (tipo === "terreno") return false;
    } else if (!f.tipos.includes(tipo)) {
      return false;
    }

    if (f.modalidades.length > 0) {
      const modalidade = typeof imovel.modalidade === "string" && imovel.modalidade ? imovel.modalidade : "outro";
      if (!f.modalidades.includes(modalidade)) return false;
    }

    if (restringeLocal) {
      const naMeso = typeof imovel.mesorregiao === "string" && f.mesorregioes.includes(imovel.mesorregiao);
      const ibge = imovel.ibge === null || imovel.ibge === undefined ? NaN : Number(imovel.ibge);
      const noMunicipio = f.municipios.includes(ibge);
      if (!naMeso && !noMunicipio) return false;
    }

    if (!f.incluir_encerrados) {
      const status = typeof imovel.status === "string" && imovel.status ? imovel.status : "aberto";
      if (status !== "aberto") return false;
      if (pracasDe(imovel).length > 0 && proximaPraca(imovel, t) === null) return false;
    }

    if (f.preco_min !== null || f.preco_max !== null) {
      if (!cabe(lanceVigente(imovel, t), f.preco_min, f.preco_max)) return false;
    }
    if (!cabe(numeroOuNulo(imovel.area_ha), f.area_min_ha, f.area_max_ha)) return false;
    if (!cabe(numeroOuNulo(imovel.dist_capital_km), null, f.dist_max_km)) return false;
    if (f.desagio_min_pct !== null && !cabe(desagioPct(imovel, t), f.desagio_min_pct, null)) return false;
    if (!cabe(numeroOuNulo(imovel.nota), f.nota_min, null)) return false;

    if (f.dias_ate_leilao_max !== null) {
      // O prazo conta pela data mais próxima entre os anúncios do mesmo imóvel, a mesma que as telas mostram.
      const quando = dataDaProxima(imovel, t);
      if (quando === null) {
        if (!incompletos) return false;
      } else if ((quando - t) / MS_DIA > f.dias_ate_leilao_max) {
        return false;
      }
    }

    if (f.ocupacao === "desocupado") {
      if (imovel.ocupacao !== "desocupado") return false;
    } else if (f.ocupacao === "nao_ocupado") {
      const informada = typeof imovel.ocupacao === "string" && imovel.ocupacao !== "";
      if (informada && imovel.ocupacao !== "desocupado") return false;
    }

    // Anúncio que não diz se há construção conta como "não tem" (contrato, seção 2, mesma regra do coletor).
    if (f.com_construcao !== null && (temConstrucao(imovel) === true) !== f.com_construcao) return false;

    if (f.excluir_sinais.length > 0 && Array.isArray(imovel.sinais)) {
      for (const sinal of imovel.sinais) if (f.excluir_sinais.includes(sinal)) return false;
    }

    if (incluir.length > 0 || excluir.length > 0) {
      const texto = palheiroDe(imovel);
      for (const termo of incluir) if (!texto.includes(termo)) return false;
      for (const termo of excluir) if (texto.includes(termo)) return false;
    }

    return true;
  };
}

/**
 * Diz se o imóvel atende a todas as regras do filtro (contrato, seção 2).
 * @param {object} imovel
 * @param {object} filtro
 * @param {Date | number | string} [agora]
 * @returns {boolean}
 */
export function passa(imovel, filtro, agora) {
  return criarPredicado(filtro, agora)(imovel);
}

/**
 * Filtra uma lista preparando o filtro uma única vez.
 * @param {object[]} lista
 * @param {object} filtro
 * @param {Date | number | string} [agora]
 * @returns {object[]}
 */
export function filtrar(lista, filtro, agora) {
  if (!Array.isArray(lista)) return [];
  return lista.filter(criarPredicado(filtro, agora));
}

/**
 * Conta quantos imóveis passam, sem montar a lista.
 * @returns {number}
 */
export function contar(lista, filtro, agora) {
  if (!Array.isArray(lista)) return 0;
  const teste = criarPredicado(filtro, agora);
  let n = 0;
  for (const imovel of lista) if (teste(imovel)) n++;
  return n;
}

/** Data que vale para ordenar e para o filtro de prazo: a de `proximaDataEfetiva` (praça ou outro anúncio). */
function dataDaProxima(imovel, t) {
  const efetiva = proximaDataEfetiva(imovel, t);
  return efetiva ? efetiva.quando : null;
}

/** Chaves de comparação de cada critério: pares [valor ou null, direção (1 crescente, -1 decrescente)]. */
function chavesDe(imovel, criterio, t) {
  switch (criterio) {
    case "data":
      return [[dataDaProxima(imovel, t), 1]];
    case "preco_asc":
      return [[lanceVigente(imovel, t), 1]];
    case "preco_desc":
      return [[lanceVigente(imovel, t), -1]];
    case "preco_ha":
      return [[precoHa(imovel, t), 1]];
    case "desagio":
      return [[desagioPct(imovel, t), -1]];
    case "novos":
      return [[deIso(imovel.primeira_vez), -1]];
    case "distancia":
      return [[numeroOuNulo(imovel.dist_capital_km), 1]];
    case "relevancia":
    default:
      return [
        [numeroOuNulo(imovel.nota), -1],
        [dataDaProxima(imovel, t), 1],
      ];
  }
}

/**
 * Ordena sem alterar a lista recebida. Valores ausentes vão para o fim em qualquer critério e o
 * desempate é por id. Critério desconhecido vale como "relevancia".
 * @param {object[]} lista
 * @param {string} criterio um de CRITERIOS_ORDENACAO
 * @param {Date | number | string} [agora]
 * @returns {object[]}
 */
export function ordenar(lista, criterio, agora) {
  if (!Array.isArray(lista)) return [];
  const t = instante(agora);
  const itens = lista.map((imovel) => ({ imovel, chaves: chavesDe(imovel, criterio, t) }));
  itens.sort((a, b) => {
    for (let i = 0; i < a.chaves.length; i++) {
      const [va, direcao] = a.chaves[i];
      const [vb] = b.chaves[i];
      if (va === null && vb === null) continue;
      if (va === null) return 1;
      if (vb === null) return -1;
      if (va !== vb) return va < vb ? -direcao : direcao;
    }
    const ia = String(a.imovel.id ?? "");
    const ib = String(b.imovel.id ?? "");
    return ia < ib ? -1 : ia > ib ? 1 : 0;
  });
  return itens.map((item) => item.imovel);
}

function listasIguais(a, b) {
  if (a.length !== b.length) return false;
  const ordenadaA = [...a].map(String).sort();
  const ordenadaB = [...b].map(String).sort();
  return ordenadaA.every((v, i) => v === ordenadaB[i]);
}

/**
 * Compara só os critérios de dois filtros (a ordem dentro das listas não importa).
 * @returns {boolean}
 */
export function filtrosIguais(a, b) {
  const x = normalizarFiltro(a);
  const y = normalizarFiltro(b);
  for (const campo of CAMPOS_FILTRO) {
    if (CAMPOS_LISTA.includes(campo)) {
      if (!listasIguais(x[campo], y[campo])) return false;
    } else if (x[campo] !== y[campo]) {
      return false;
    }
  }
  return true;
}

/** @returns {boolean} true quando o filtro não restringe nada além do padrão */
export function filtroEhPadrao(filtro) {
  return filtrosIguais(filtro, filtroPadrao());
}

/**
 * Quantos critérios estão ativos (diferentes do padrão). Preço mínimo e máximo contam como um só,
 * assim como área mínima e máxima.
 * @returns {number}
 */
export function contarCriterios(filtro) {
  const f = normalizarFiltro(filtro);
  let n = 0;
  if (f.tipos.length) n++;
  if (f.modalidades.length) n++;
  if (f.preco_min !== null || f.preco_max !== null) n++;
  if (f.area_min_ha !== null || f.area_max_ha !== null) n++;
  if (f.dist_max_km !== null) n++;
  if (f.mesorregioes.length || f.municipios.length) n++;
  if (f.desagio_min_pct !== null) n++;
  if (f.dias_ate_leilao_max !== null) n++;
  if (f.ocupacao !== "qualquer") n++;
  if (f.com_construcao !== null) n++;
  if (f.nota_min !== null) n++;
  if (f.excluir_sinais.length) n++;
  if (f.texto_inclui.length) n++;
  if (f.texto_exclui.length) n++;
  if (!f.incluir_incompletos) n++;
  if (f.incluir_encerrados) n++;
  return n;
}

/** Categorias da barra de Explorar: cada uma define a lista `tipos` do filtro. */
export const CATEGORIAS = [
  { id: "todos", rotulo: "Todos", icone: "casa-campo", tipos: [] },
  { id: "sitios", rotulo: "Sítios", icone: "cerca", tipos: ["sitio"] },
  { id: "chacaras", rotulo: "Chácaras", icone: "arvore", tipos: ["chacara"] },
  { id: "fazendas", rotulo: "Fazendas", icone: "trator", tipos: ["fazenda"] },
  { id: "haras", rotulo: "Haras", icone: "cavalo", tipos: ["haras"] },
  { id: "glebas", rotulo: "Glebas e áreas", icone: "gleba", tipos: ["gleba", "area_rural"] },
];

/**
 * Categoria que corresponde exatamente aos tipos do filtro, ou null quando a combinação é outra.
 * @returns {string | null}
 */
export function categoriaDoFiltro(filtro) {
  const tipos = normalizarFiltro(filtro).tipos;
  const achada = CATEGORIAS.find((c) => listasIguais(c.tipos, tipos));
  return achada ? achada.id : null;
}

function juntar(partes) {
  if (partes.length <= 1) return partes.join("");
  return `${partes.slice(0, -1).join(", ")} e ${partes[partes.length - 1]}`;
}

function faixa(minimo, maximo, formatar) {
  if (minimo !== null && maximo !== null) return `de ${formatar(minimo)} a ${formatar(maximo)}`;
  if (maximo !== null) return `até ${formatar(maximo)}`;
  if (minimo !== null) return `a partir de ${formatar(minimo)}`;
  return "";
}

/**
 * Cidades e regiões do filtro em poucas palavras: "Atibaia", "região Campinas", "Atibaia e região Campinas",
 * "regiões Campinas e Bauru", "Atibaia e mais 2 lugares". A região vem escrita como região: várias têm o nome
 * da cidade principal (Campinas, Bauru, Marília), e sem isso a busca na região e a busca na cidade teriam o
 * mesmo resumo e o mesmo nome ao salvar. As cidades vêm antes, para "região" não parecer valer para todas.
 */
function descreverLocal(f, nomeMunicipio) {
  const cidades = f.municipios.map((ibge) => (nomeMunicipio ? nomeMunicipio(ibge) : undefined) || `município ${ibge}`);
  const regioes = f.mesorregioes.map((nome) => nome.replace(/\s+Paulista$/, ""));
  const lugares = cidades.length + regioes.length;
  if (lugares === 0) return "";
  const primeiro = cidades[0] ?? `região ${regioes[0]}`;
  if (lugares === 1) return primeiro;
  if (lugares === 2) {
    if (cidades.length === 2) return `${cidades[0]} e ${cidades[1]}`;
    if (cidades.length === 1) return `${cidades[0]} e região ${regioes[0]}`;
    return `regiões ${regioes[0]} e ${regioes[1]}`;
  }
  const oQue = cidades.length === 0 ? "regiões" : regioes.length === 0 ? "cidades" : "lugares";
  return `${primeiro} e mais ${lugares - 1} ${oQue}`;
}

/**
 * Descreve o filtro em pedaços curtos, na ordem de importância para quem lê:
 * ["Sítios e chácaras", "até R$ 1,5 mi", "até 150 km"...]. Lista vazia quando o filtro é o padrão.
 * @param {object} filtro
 * @param {{nomeMunicipio?: (ibge: number) => (string | undefined)}} [opcoes]
 * @returns {string[]}
 */
export function descreverFiltro(filtro, opcoes = {}) {
  const f = normalizarFiltro(filtro);
  const partes = [];

  if (f.tipos.length) {
    const nomes = f.tipos.map((t, i) => (i === 0 ? rotuloTipoPlural(t) : rotuloTipoPlural(t).toLowerCase()));
    partes.push(juntar(nomes));
  }

  const preco = faixa(f.preco_min, f.preco_max, (v) => moeda(v, { compacto: true }));
  if (preco) partes.push(preco);

  const local = descreverLocal(f, opcoes.nomeMunicipio);
  if (local) partes.push(local);

  if (f.dist_max_km !== null) partes.push(`até ${f.dist_max_km} km da capital`);

  const tamanho = faixa(f.area_min_ha, f.area_max_ha, (v) => area(v) || `${v} ha`);
  if (tamanho) partes.push(tamanho);

  if (f.modalidades.length) {
    partes.push(juntar(f.modalidades.map((m) => rotuloModalidade(m, { curto: true }))));
  }
  if (f.desagio_min_pct !== null) partes.push(`desconto de ${f.desagio_min_pct}% ou mais`);
  if (f.dias_ate_leilao_max !== null) {
    partes.push(f.dias_ate_leilao_max === 1 ? "leilão em até 1 dia" : `leilão em até ${f.dias_ate_leilao_max} dias`);
  }
  if (f.ocupacao === "desocupado") partes.push("desocupado");
  else if (f.ocupacao === "nao_ocupado") partes.push("sem ocupação declarada");
  if (f.com_construcao === true) partes.push("com casa ou construção");
  else if (f.com_construcao === false) partes.push("sem construção informada");
  if (f.nota_min !== null) partes.push(`nota ${f.nota_min} ou mais`);
  if (f.excluir_sinais.length === 1) {
    partes.push(`sem "${rotuloSinal(f.excluir_sinais[0]).rotulo.toLowerCase()}"`);
  } else if (f.excluir_sinais.length > 1) {
    partes.push(`sem ${f.excluir_sinais.length} pontos de atenção`);
  }
  if (f.texto_inclui.length) partes.push(`com ${f.texto_inclui.map((t) => `"${t}"`).join(", ")}`);
  if (f.texto_exclui.length) partes.push(`sem ${f.texto_exclui.map((t) => `"${t}"`).join(", ")}`);
  if (!f.incluir_incompletos) partes.push("só anúncios completos");
  if (f.incluir_encerrados) partes.push("com encerrados");
  return partes;
}

/**
 * Nome sugerido para salvar a busca, a partir dos primeiros critérios.
 * @returns {string}
 */
export function nomeSugerido(filtro, opcoes = {}) {
  const partes = descreverFiltro(filtro, opcoes);
  if (partes.length === 0) return "Todos os imóveis";
  let nome = partes[0];
  for (const parte of partes.slice(1, 3)) {
    if ((nome + ", " + parte).length > 48) break;
    nome += ", " + parte;
  }
  return nome.charAt(0).toUpperCase() + nome.slice(1);
}
