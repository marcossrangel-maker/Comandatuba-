/**
 * Leitura de um resultado de due diligence (dd/<id>) para a tela: funções puras, sem desenho.
 * O documento vem de fora do app, então tudo aqui tolera campo ausente ou de tipo errado: o que não
 * puder ser lido é omitido, nunca suposto.
 */
import { area, dataNumerica, moeda, numero, plural } from "../../dominio/formato.js";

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

/** Junta textos curtos em frases, sem ponto dobrado nem ponto faltando entre elas. */
function frases(partes) {
  const limpas = partes.filter(ehTexto).map((p) => p.trim().replace(/\.$/, ""));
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
      nota: ehTexto(i.nota) ? i.nota : "",
    }));
  const base = ehNumero(custos.base) && custos.base > 0 ? custos.base : null;
  const total = ehNumero(custos.total) && custos.total > 0 ? custos.total : null;
  if (base === null && total === null && itens.length === 0) return null;
  return { base, itens, total, incompleto: itens.some((i) => i.valor === null) };
}

/** Memorando para copiar ou baixar: leva junto os limites e a data de corte, para não circular sem eles. */
export function textoDoMemorando(doc) {
  if (!ehTexto(doc?.memorando_md)) return "";
  const partes = [doc.memorando_md.trim()];
  const limites = lista(doc.limites).filter(ehTexto);
  if (limites.length) partes.push(`## Limites desta análise\n\n${limites.map((l) => `- ${l}`).join("\n")}`);
  if (ehTexto(doc.data_corte)) partes.push(doc.data_corte.trim());
  return `${partes.join("\n\n")}\n`;
}
