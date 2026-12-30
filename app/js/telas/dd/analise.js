/**
 * Leitura de um resultado de due diligence (dd/<id>) para a tela: funções puras, sem desenho.
 * O documento vem de fora do app, então tudo aqui tolera campo ausente ou de tipo errado: o que não
 * puder ser lido é omitido, nunca suposto.
 */
import { area, dataNumerica, maiuscula, moeda, numero, plural, separarConfirmar, textoConfirmar } from "../../dominio/formato.js";
import { notaDoCusto } from "../../nucleo/regras.js";
import { juntarNomes, nomeDoCartorio, procedenciaDoSinal } from "../detalhe/calculos.js";
import { documentosEmFrase } from "../detalhe/dd-calculo.js";

const ORDEM_GRAVIDADE = ["critico", "atencao", "info", "favoravel"];

export const ehTexto = (v) => typeof v === "string" && v.trim() !== "";
const ehNumero = (v) => typeof v === "number" && Number.isFinite(v);
export const lista = (v) => (Array.isArray(v) ? v.filter((x) => x !== null && x !== undefined) : []);
const objetos = (v) => lista(v).filter((x) => typeof x === "object" && !Array.isArray(x));

/** O documento tem o mínimo para virar tela? */
export function analiseValida(doc) {
  return Boolean(doc && doc.parecer && typeof doc.parecer === "object" && (ehTexto(doc.parecer.titulo) || ehTexto(doc.parecer.resumo)));
}

/** Achados com título, em grupos por gravidade e na ordem do documento. Gravidade desconhecida entra como informação. */
export function agruparAchados(achados) {
  const grupos = new Map(ORDEM_GRAVIDADE.map((g) => [g, []]));
  objetos(achados).forEach((a, n) => {
    if (!ehTexto(a.titulo)) return;
    const gravidade = grupos.has(a.gravidade) ? a.gravidade : "info";
    grupos.get(gravidade).push({ ...a, gravidade, chave: `${ehTexto(a.id) ? a.id : "achado"}-${n}` });
  });
  return ORDEM_GRAVIDADE.map((gravidade) => ({ gravidade, itens: grupos.get(gravidade) })).filter((g) => g.itens.length > 0);
}

/** Total de itens "a confirmar" em todos os achados. */
export function totalAConfirmar(achados) {
  return objetos(achados).reduce((soma, a) => soma + lista(a.confirmar).filter(ehTexto).length, 0);
}

const ORIGENS = { edital: "edital", matricula: "matrícula", laudo: "laudo", anuncio: "anúncio" };

function comOrigem(texto, origem) {
  if (!texto || !ehTexto(origem)) return texto;
  return `${texto} (${ORIGENS[origem] ?? origem})`;
}

function percentual(v) {
  if (!ehNumero(v)) return "";
  return `${numero(v, Number.isInteger(v) ? 0 : 2)}%`;
}

/** Campo do contrato -> rótulo e texto. A ordem é a de leitura: o bem, o valor, o processo, a regularidade. */
const FATOS = [
  ["matricula", "Matrícula", (f) => f.matricula],
  ["cartorio", "Cartório", (f) => f.cartorio],
  ["area_ha", "Área", (f) => comOrigem(area(f.area_ha), f.area_origem)],
  ["ocupacao", "Ocupação", (f) => f.ocupacao],
  ["avaliacao", "Avaliação", (f) => moeda(f.avaliacao)],
  ["avaliacao_data", "Data da avaliação", (f) => (ehTexto(f.avaliacao_data) ? dataNumerica(f.avaliacao_data) || f.avaliacao_data : "")],
  ["lance_minimo_pct", "Lance mínimo", (f) => (ehNumero(f.lance_minimo_pct) ? `${percentual(f.lance_minimo_pct)} da avaliação` : "")],
  ["comissao_pct", "Comissão do leiloeiro", (f) => percentual(f.comissao_pct)],
  ["parcelamento", "Parcelamento", (f) => f.parcelamento],
  ["processo", "Processo", (f) => f.processo],
  ["vara", "Vara", (f) => f.vara],
  ["comarca", "Comarca", (f) => f.comarca],
  ["natureza", "Natureza", (f) => f.natureza],
  ["exequente", "Exequente", (f) => f.exequente],
  ["executado", "Executado", (f) => f.executado],
  ["onus", "Ônus", (f) => (Array.isArray(f.onus) ? lista(f.onus).filter(ehTexto) : f.onus)],
  ["debitos", "Débitos", (f) => (ehNumero(f.debitos) ? moeda(f.debitos) : f.debitos)],
  ["georreferenciado", "Georreferenciamento", (f) => (f.georreferenciado === true ? "Sim" : f.georreferenciado === false ? "Não" : "")],
  ["car", "CAR", (f) => f.car],
  ["ccir", "CCIR", (f) => f.ccir],
  ["cib", "CIB", (f) => f.cib],
];

/** Pares {id, rotulo, valores} dos fatos apurados, sem os vazios. */
export function linhasDeFatos(fatos) {
  if (!fatos || typeof fatos !== "object") return [];
  return FATOS.map(([id, rotulo, ler]) => {
    const bruto = ler(fatos);
    const valores = (Array.isArray(bruto) ? bruto : [ehNumero(bruto) ? String(bruto) : bruto]).filter(ehTexto);
    return { id, rotulo, valores };
  }).filter((l) => l.valores.length > 0);
}

/** Fatos que decidem um lance: aparecem mesmo quando ninguém os informou. */
const ESSENCIAIS = ["matricula", "cartorio", "area_ha", "ocupacao", "avaliacao", "onus"];
const SEM_VALOR = /^(nao_informad[oa]|desconhecid[oa]|null|none|n\/a|-)$/i;

/** Valor de máquina vira texto de gente: "nao_informado" some, "leilao_judicial" perde o sublinhado. */
function deGente(valor) {
  const limpo = valor.trim();
  if (SEM_VALOR.test(limpo)) return "";
  return maiuscula(/^[a-z]+(_[a-z]+)+$/.test(limpo) ? limpo.replace(/_/g, " ") : limpo);
}

const documentoLido = (doc, tipo) => objetos(doc?.documentos).some((d) => d.lido === true && (!tipo || d.tipo === tipo));

/** O dado veio só do anúncio? Vale quando nenhum documento foi lido ou quando a análise declara isso nos limites. */
function soDoAnuncio(doc, nome) {
  if (!documentoLido(doc)) return true;
  return lista(doc?.limites).some((l) => ehTexto(l) && l.startsWith("Dados tirados só do anúncio") && l.includes(nome));
}

/**
 * Fatos para a tela: os essenciais sempre aparecem, com `valores` vazio quando não informados.
 * @param {object} doc documento dd/<id>
 * @param {object | undefined} imovel
 * @returns {{id: string, rotulo: string, valores: string[]}[]}
 */
export function fatosDaAnalise(doc, imovel) {
  const achados = new Map(linhasDeFatos(doc?.fatos).map((l) => [l.id, l]));
  const judicial = imovel?.modalidade === "judicial" || achados.has("processo");
  const sempre = judicial ? [...ESSENCIAIS, "processo"] : ESSENCIAIS;
  return FATOS.filter(([id]) => achados.has(id) || sempre.includes(id)).map(([id, rotulo]) => {
    let valores = (achados.get(id)?.valores ?? []).map(deGente).filter(Boolean);
    if (id === "cartorio") valores = valores.map(nomeDoCartorio);
    if (id === "ocupacao" && valores.length === 1 && /^(Ocupado|Desocupado)$/.test(valores[0]) && soDoAnuncio(doc, "ocupação")) {
      valores = [`${valores[0]}, segundo o anúncio`];
    }
    const informado = id === "processo" && processoInformado(doc);
    return { id, rotulo: informado ? "Processo informado por você" : rotulo, valores };
  });
}

/** O motor marca a origem quando o número do processo veio do pedido, e não do anúncio nem de documento. */
export const processoInformado = (doc) => ehTexto(doc?.fatos?.processo_origem);

/** Nenhum documento foi lido: todos os fatos vieram do anúncio. */
export const fatosSoDoAnuncio = (doc) => !documentoLido(doc);

const ESSENCIAIS_NOMES = [
  ["edital", "o edital"],
  ["matricula", "a matrícula"],
];

/**
 * Documentos essenciais que a análise não leu.
 * @returns {{titulo: string, nomes: string, soAnuncio: boolean} | null} null quando edital e matrícula foram lidos
 */
export function analiseLimitada(doc) {
  const faltam = ESSENCIAIS_NOMES.filter(([tipo]) => !documentoLido(doc, tipo)).map(([, nome]) => nome);
  if (faltam.length === 0) return null;
  const soAnuncio = !documentoLido(doc);
  const nomes = juntarNomes(faltam);
  const verbo = faltam.length > 1 ? "não foram lidos" : faltam[0].startsWith("a ") ? "não foi lida" : "não foi lido";
  return { titulo: soAnuncio ? "Análise limitada ao anúncio" : `${maiuscula(nomes)} ${verbo}`, nomes, verbo, soAnuncio };
}

/**
 * Documentos e consultas em uma lista só, com os que faltaram primeiro.
 * @returns {{tipo: "documento" | "consulta", titulo: string, feito: boolean, detalhe: string, url: string | null}[]}
 */
export function fontesDaAnalise(doc) {
  const documentos = objetos(doc?.documentos).map((d) => {
    const feito = d.lido === true;
    const paginas = ehNumero(d.paginas) && d.paginas > 0 ? plural(d.paginas, "página", "páginas") : "";
    return {
      tipo: "documento",
      titulo: [d.titulo, d.tipo].find(ehTexto) ?? "Documento sem nome",
      feito,
      detalhe: frases([feito ? ["Lido", paginas].filter(Boolean).join(", ") : "Não lido", d.obs]),
      url: ehTexto(d.url) ? d.url : null,
    };
  });
  const consultas = objetos(doc?.consultas).map((c) => {
    const feito = c.feita === true;
    const quando = ehTexto(c.quando) ? dataNumerica(c.quando) || c.quando : "";
    return {
      tipo: "consulta",
      titulo: ehTexto(c.base) ? c.base : "Consulta sem nome",
      feito,
      detalhe: frases([feito ? ["Consultado", quando && `em ${quando}`].filter(Boolean).join(" ") : "Não consultado", c.resultado, feito ? "" : c.motivo]),
      url: ehTexto(c.url) ? c.url : null,
    };
  });
  const todas = [...documentos, ...consultas];
  return [...todas.filter((f) => !f.feito), ...todas.filter((f) => f.feito)];
}

/**
 * Mesma lista, com os documentos que faltaram pelo mesmo motivo em uma linha só: "3 editais e matrícula".
 * @returns {{titulo: string, feito: boolean, detalhe: string, quantos: number, links: {rotulo: string, url: string}[]}[]}
 */
export function fontesAgrupadas(doc) {
  const linhas = [];
  const grupos = new Map();
  for (const d of objetos(doc?.documentos)) {
    if (d.lido === true) continue;
    const obs = ehTexto(d.obs) ? semJargao(d.obs) : "";
    if (!grupos.has(obs)) grupos.set(obs, []);
    grupos.get(obs).push(d);
  }
  for (const [obs, docs] of grupos) {
    const nomes = docs.map((d) => [d.titulo, d.tipo].find(ehTexto) ?? "Documento sem nome");
    linhas.push({
      titulo: docs.length === 1 ? nomes[0] : maiuscula(documentosEmFrase(docs)),
      feito: false,
      detalhe: docs.length === 1 ? frases(["Não lido", obs]) : frases(["Não lidos", noPlural(obs)]),
      quantos: docs.length,
      links: docs.map((d, i) => ({ rotulo: nomes[i], url: d.url })).filter((l) => ehTexto(l.url)),
    });
  }
  const resto = fontesDaAnalise(doc).filter((f) => f.feito || f.tipo === "consulta");
  return [
    ...linhas,
    ...resto.map((f) => ({ titulo: f.titulo, feito: f.feito, detalhe: semJargao(f.detalhe), quantos: 1, links: f.url ? [{ rotulo: f.titulo, url: f.url }] : [] })),
  ];
}

/** A mensagem do motor fala de um documento só; aqui ela vale para o grupo. */
function noPlural(obs) {
  return obs
    .replace("baixar o documento", "baixar os documentos")
    .replace(/^O arquivo não foi baixado/, "Os arquivos não foram baixados")
    .replace("Abra o link, baixe o arquivo e anexe ao pedido para que ele seja lido", "Abra cada link, baixe os arquivos e anexe ao pedido para que sejam lidos");
}

/** Opções de linha de comando do motor não são motivo que a pessoa entenda. */
function semJargao(frase) {
  return frase
    .replace(/\s*\(--sem-rede\)/g, "")
    .replace(/download não feito/g, "o arquivo não foi baixado desta vez")
    .replace(/Download não feito/g, "O arquivo não foi baixado desta vez")
    .replace(/nesta rodada/g, "desta vez");
}

/** Limites declarados, com os documentos que falharam pelo mesmo motivo em uma linha só e sem repetição. */
export function limitesAgrupados(doc) {
  const tipos = new Map(objetos(doc?.documentos).map((d) => [d.titulo, d.tipo]));
  const saida = [];
  const falhas = new Map();
  for (const linha of new Set(lista(doc?.limites).filter(ehTexto).map((l) => semJargao(l.trim())))) {
    const m = /^Não foi possível ler o documento "([^"]+)": (.+?)\.?$/.exec(linha);
    if (!m) {
      saida.push(linha);
      continue;
    }
    const motivo = m[2];
    if (!falhas.has(motivo)) {
      falhas.set(motivo, []);
      saida.push({ motivo });
    }
    falhas.get(motivo).push({ titulo: m[1], tipo: tipos.get(m[1]) });
  }
  return saida.map((l) => {
    if (typeof l === "string") return l;
    const docs = falhas.get(l.motivo);
    const quais = docs.length === 1 ? `o documento "${docs[0].titulo}"` : `${docs.length} documentos (${documentosEmFrase(docs)})`;
    return `Não foi possível ler ${quais}: ${l.motivo}.`;
  });
}

/**
 * De onde veio um achado sem trecho na análise: o que a coleta guardou do anúncio para o mesmo ponto.
 * @param {object | null} regras catálogo de regras
 */
export function procedenciaDoAchado(achado, imovel, regras) {
  const sinal = regras?.porId.get(achado?.id)?.sinal;
  return imovel && sinal ? procedenciaDoSinal(imovel, sinal) : "";
}

/** Junta textos curtos em frases, sem ponto dobrado nem ponto faltando entre elas. */
function frases(partes) {
  const limpas = partes.filter(ehTexto).map((p) => maiuscula(p.trim().replace(/\.$/, "")));
  return limpas.length > 1 ? `${limpas.join(". ")}.` : limpas.join("");
}

const ESTADOS_CHECKLIST = {
  feito: { rotulo: "Conferido na análise", tom: "ok" },
  problema: { rotulo: "Problema apontado", tom: "critico" },
  nao_aplicavel: { rotulo: "Não se aplica", tom: "contorno" },
};

/** Itens do checklist da análise, com o que a análise apontou e a marcação da pessoa. */
export function itensDoChecklist(checklist, marcas) {
  const m = marcas && typeof marcas === "object" ? marcas : {};
  return objetos(checklist)
    .filter((i) => ehTexto(i.id) && ehTexto(i.titulo))
    .map((i) => ({
      ...i,
      marcado: m[i.id] === true,
      aplicavel: i.estado !== "nao_aplicavel",
      apontado: ESTADOS_CHECKLIST[i.estado] ?? null,
    }));
}

/**
 * Linhas da estimativa de custos. O motor grava 0 nos itens que não sabe estimar: zero e ausente viram
 * null, para a tela dizer "A estimar" em vez de sugerir custo nenhum.
 */
export function linhasDeCusto(custos) {
  if (!custos || typeof custos !== "object") return null;
  const itens = objetos(custos.itens)
    .filter((i) => ehTexto(i.titulo))
    .map((i, n) => ({
      chave: `${i.id ?? "item"}-${n}`,
      titulo: i.titulo,
      valor: ehNumero(i.valor) && i.valor !== 0 ? i.valor : null,
      ...notaDoCusto(i),
    }));
  const base = ehNumero(custos.base) && custos.base > 0 ? custos.base : null;
  const total = ehNumero(custos.total) && custos.total > 0 ? custos.total : null;
  if (base === null && total === null && itens.length === 0) return null;
  return { base, itens, total, incompleto: itens.some((i) => i.valor === null) };
}

/** Pendências do documento, em frases limpas e sem repetição: as dos achados e as dos custos. */
function pendencias(doc) {
  const dosAchados = objetos(doc?.achados).flatMap((a) => lista(a.confirmar));
  const dosCustos = objetos(doc?.custos?.itens).flatMap((i) => {
    const frase = notaDoCusto(i).confirmar;
    return frase && ehTexto(i.titulo) ? [`${i.titulo}: ${frase}`] : [];
  });
  return [...new Set([...dosAchados, ...dosCustos].map(textoConfirmar).filter(Boolean))];
}

/** Memorando na tela: a pendência marcada entre colchetes vira frase com "A confirmar" em destaque. */
export function memorandoDaTela(doc) {
  if (!ehTexto(doc?.memorando_md)) return "";
  return doc.memorando_md
    .split("\n")
    .map((linha) => {
      const { confirmar } = separarConfirmar(linha);
      if (confirmar.length === 0) return linha;
      return linha.replace(/\[\s*(?:a\s+)?(?:verificar|confirmar)\s*:\s*([^\]]*)\]/gi, (_, frase) => `**A confirmar:** ${frase.trim()}`);
    })
    .join("\n");
}

/**
 * Memorando para copiar ou baixar: leva junto as pendências, os limites e a data de corte, para não circular sem
 * eles. Fora do app, cada pendência fica marcada como "[CONFIRMAR: frase]".
 */
export function textoDoMemorando(doc) {
  if (!ehTexto(doc?.memorando_md)) return "";
  const corpo = doc.memorando_md.trim().replace(/\[\s*(?:a\s+)?verificar\s*:/gi, "[CONFIRMAR:");
  const partes = [corpo];
  const faltam = pendencias(doc).filter((p) => !corpo.toLowerCase().includes(p.replace(/\.$/, "").toLowerCase()));
  if (faltam.length) partes.push(`## A confirmar\n\n${faltam.map((p) => `- [CONFIRMAR: ${p}]`).join("\n")}`);
  const limites = limitesAgrupados(doc);
  if (limites.length) partes.push(`## Limites desta análise\n\n${limites.map((l) => `- ${l}`).join("\n")}`);
  if (ehTexto(doc.data_corte)) partes.push(doc.data_corte.trim());
  return `${partes.join("\n\n")}\n`;
}
