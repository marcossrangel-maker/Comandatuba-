/**
 * Funções puras do Catálogo: junta cada item guardado com o imóvel atual, agrupa por data ou por etapa,
 * levanta os alertas e monta os textos de exportação.
 *
 * A data e o lance vêm sempre de dominio/imovel.js com o relógio atual. Só quando o imóvel não está nos
 * dados vale o `resumo` guardado no catálogo, lido pelas mesmas funções e marcado com `origem: "resumo"`.
 */
import { deIso, partesIso, situacao } from "../../dominio/imovel.js";
import {
  area,
  dataCurta,
  dataNumerica,
  ETAPAS,
  moeda,
  rotuloEtapa,
  rotuloModalidade,
  rotuloPraca,
  rotuloStatus,
  rotuloTipo,
  tituloCurto,
} from "../../dominio/formato.js";
import { checklistDaModalidade } from "../../nucleo/regras.js";
import { semaforoInfo, situacaoDd } from "../../nucleo/dd.js";

const DIAS_DO_ALERTA = 3;

const finito = (v) => typeof v === "number" && Number.isFinite(v);
const objeto = (v) => (v !== null && typeof v === "object" && !Array.isArray(v) ? v : {});

/* ------------------------------------------------------------------ itens */

/** Imóvel mínimo a partir do resumo guardado, para as funções de domínio calcularem a situação. */
export function imovelDoResumo(resumo) {
  const r = objeto(resumo);
  const lance = finito(r.lance_min) ? r.lance_min : null;
  const data = deIso(r.proxima_data) === null ? null : r.proxima_data;
  return { status: "aberto", area_ha: r.area_ha, lance_min: lance, pracas: data ? [{ data, lance_min: lance }] : [] };
}

/**
 * Lista "Antes do lance": itens do catálogo de regras para a modalidade, mais os que só existem na análise.
 * `estado` e `nota` vêm da análise, quando houver; a marcação da pessoa fica à parte.
 */
export function itensDoChecklist(regras, modalidade, analise) {
  const daAnalise = Array.isArray(analise?.checklist) ? analise.checklist.filter((i) => i && typeof i.id === "string") : [];
  const porId = new Map(daAnalise.map((i) => [i.id, i]));
  const base = checklistDaModalidade(regras, modalidade);
  const conhecidos = new Set(base.map((i) => i.id));
  const juntar = (item, extra) => ({ ...item, estado: extra?.estado ?? null, nota: extra?.nota || "" });
  return [
    ...base.map((i) => juntar(i, porId.get(i.id))),
    ...daAnalise.filter((i) => !conhecidos.has(i.id) && i.titulo).map((i) => juntar(i, i)),
  ];
}

/** Quantos itens estão marcados. O que a análise diz não se aplicar só conta se a pessoa marcar. */
export function progresso(itens, marcas) {
  const m = objeto(marcas);
  const contam = itens.filter((i) => i.estado !== "nao_aplicavel" || m[i.id] === true);
  return { feitos: contam.filter((i) => m[i.id] === true).length, total: contam.length };
}

/**
 * @param {object} p
 * @param {Iterable<object>} p.documentos itens da coleção catalogo
 * @param {Map<string, object>} p.porId imóveis dos dados atuais
 * @param {boolean} p.dadosOk os dados foram carregados (sem isso não dá para dizer que um imóvel saiu)
 * @param {object[]} [p.pedidos] coleção dd_pedidos
 * @param {object[]} [p.resultados] coleção dd
 * @param {object | null} [p.regras] catálogo de regras já carregado
 * @param {number} p.agora
 */
export function montarItens({ documentos, porId, dadosOk, pedidos = [], resultados = [], regras = null, agora }) {
  const pedidoDe = new Map(pedidos.map((d) => [d.id, d]));
  const resultadoDe = new Map(resultados.map((d) => [d.id, d]));
  return [...documentos].map((doc) => {
    const resumo = objeto(doc.resumo);
    const imovel = porId.get(doc.id) ?? null;
    const base = imovel ?? imovelDoResumo(resumo);
    const sit = situacao(base, agora);
    const resultado = resultadoDe.get(doc.id) ?? null;
    const estadoDd = situacaoDd(pedidoDe.get(doc.id) ?? null, resultado);
    const marcas = objeto(doc.checklist);
    // Fora dos dados, vale o que o resumo guardou (itens antigos não têm estes campos).
    const modalidade = (imovel ? imovel.modalidade : resumo.modalidade) ?? null;
    const itens = itensDoChecklist(regras, modalidade, resultado);
    let fora = null;
    if (imovel) fora = sit.status === "removido" ? "removido" : null;
    else if (dadosOk) fora = "ausente";
    return {
      id: doc.id,
      doc,
      imovel,
      origem: imovel ? "dados" : "resumo",
      fora,
      titulo: (imovel ? tituloCurto(imovel) : resumo.titulo) || resumo.municipio || "Imóvel sem título",
      tipo: (imovel ? imovel.tipo : resumo.tipo) ?? null,
      modalidade,
      municipio: (imovel ? imovel.municipio : resumo.municipio) || "",
      ibge: (imovel ? imovel.ibge : resumo.ibge) ?? null,
      areaHa: imovel ? imovel.area_ha : resumo.area_ha,
      url: (imovel ? imovel.url : null) || resumo.url || null,
      sit,
      dataIso: sit.quando === null ? null : sit.praca.data,
      ultimaIso: ultimaData(base),
      etapa: ETAPAS.includes(doc.etapa) ? doc.etapa : "interesse",
      lanceMax: finito(doc.lance_max) ? doc.lance_max : null,
      // Pendente, em andamento, erro ou concluída. Um pedido novo não esconde a análise que já existe.
      dd: {
        situacao: estadoDd,
        semaforo: resultado?.parecer?.semaforo ?? null,
        geradoEm: resultado?.parecer ? (resultado.gerado_em ?? "sem data") : null,
      },
      checklist: itens.length
        ? progresso(itens, marcas)
        : { feitos: Object.values(marcas).filter((v) => v === true).length, total: null },
    };
  });
}

function ultimaData(imovel) {
  let maior = null;
  for (const p of imovel.pracas ?? []) {
    const t = deIso(p?.data);
    if (t !== null && (maior === null || t > deIso(maior))) maior = p.data;
  }
  return maior;
}

/** Texto da linha de data: a próxima praça, ou quando foi a última. */
export function textoDaData(item) {
  if (item.sit.status !== "aberto") return dataCurta(item.ultimaIso, { comAno: true });
  if (item.dataIso) return dataCurta(item.dataIso);
  return item.sit.praca ? "Data a confirmar" : "Sem data marcada";
}

/** Aviso de que os valores mostrados podem não ser atuais. "" quando está tudo em dia. */
export function textoDaOrigem(item) {
  if (item.fora === "removido") return "Saiu do site do leiloeiro.";
  if (item.fora === "ausente") return "Fora dos dados atuais. Valores da última coleta guardada.";
  if (item.origem === "resumo") return "Valores da última coleta guardada.";
  return "";
}

/* ------------------------------------------------------------------ grupos */

const GRUPOS_AGENDA = [
  { id: "hoje", titulo: "Hoje" },
  { id: "semana", titulo: "Nos próximos 7 dias" },
  { id: "depois", titulo: "Depois" },
  { id: "sem_data", titulo: "Sem data" },
  { id: "encerrados", titulo: "Encerrados", recolhivel: true },
  { id: "descartados", titulo: "Descartados", recolhivel: true },
];

/** Grupo da agenda. Leilão suspenso fica em "Sem data": pode ser remarcado, então não some entre os encerrados. */
export function grupoDaAgenda(item) {
  if (item.etapa === "descartado") return "descartados";
  if (item.sit.status === "suspenso") return "sem_data";
  const { nivel } = item.sit.urgencia;
  if (nivel === "amanha") return "semana";
  if (nivel === "normal") return "depois";
  if (nivel === "encerrado") return "encerrados";
  return nivel;
}

const porId = (a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

/** Data mais próxima primeiro; depois os sem data; por último os encerrados, do mais recente ao mais antigo. */
export function compararPorData(a, b) {
  const peso = (i) => (i.sit.status !== "aberto" ? 2 : i.sit.quando === null ? 1 : 0);
  const pa = peso(a);
  const pb = peso(b);
  if (pa !== pb) return pa - pb;
  if (pa === 0) return a.sit.quando - b.sit.quando || porId(a, b);
  if (pa === 2) return (deIso(b.ultimaIso) ?? 0) - (deIso(a.ultimaIso) ?? 0) || porId(a, b);
  return porId(a, b);
}

function agrupar(grupos, itens, grupoDe) {
  const ordenados = [...itens].sort(compararPorData);
  return grupos.map((g) => ({ ...g, itens: ordenados.filter((i) => grupoDe(i) === g.id) })).filter((g) => g.itens.length);
}

/** Grupos da agenda que têm itens, na ordem de exibição. */
export function agruparPorData(itens) {
  return agrupar(GRUPOS_AGENDA, itens, grupoDaAgenda);
}

/** Grupos por etapa que têm itens, na ordem do caminho até o lance. */
export function agruparPorEtapa(itens) {
  const grupos = ETAPAS.map((id) => ({ id, titulo: rotuloEtapa(id), recolhivel: id === "descartado" }));
  return agrupar(grupos, itens, (i) => i.etapa);
}

/* ------------------------------------------------------------------ alertas */

/**
 * Alertas ainda não dispensados, do mais urgente ao menos. Cada um tem uma `marca`: dispensar grava essa
 * marca em `alertas_vistos`, e o alerta só volta se a situação mudar (nova data, nova análise).
 */
export function alertasDe(itens) {
  const alertas = [];
  for (const item of [...itens].sort(compararPorData)) {
    if (item.etapa === "descartado") continue;
    const vistos = objeto(item.doc.alertas_vistos);
    const incluir = (tipo, marca, peso) => {
      if (vistos[tipo] !== marca) alertas.push({ tipo, marca, peso, item });
    };
    const { dias } = item.sit.urgencia;
    if (item.etapa !== "arrematado" && dias !== null && dias <= DIAS_DO_ALERTA && item.lanceMax === null && !item.fora) {
      incluir("sem_lance", item.dataIso, 0);
    }
    if (item.dd.geradoEm) incluir("dd", item.dd.geradoEm, 1);
    if (item.fora && item.etapa !== "arrematado") incluir("saiu", item.fora, 2);
  }
  return alertas.sort((a, b) => a.peso - b.peso);
}

/* ------------------------------------------------------------------ exportação */

const ROTULO_DD = {
  sem_pedido: "",
  pendente: "Pedida",
  em_andamento: "Em andamento",
  erro: "Com erro",
  concluida: "Concluída",
};

/** Situação da due diligence em poucas palavras ("" sem pedido). */
export function textoDaDd(dd) {
  if (dd.situacao === "concluida") return dd.semaforo ? semaforoInfo(dd.semaforo).rotulo : ROTULO_DD.concluida;
  return ROTULO_DD[dd.situacao] ?? "";
}

function textoDoChecklist({ feitos, total }) {
  return total === null ? String(feitos) : `${feitos} de ${total}`;
}

/** Resumo em texto para colar em mensagem ou e-mail. Não leva as anotações. */
export function resumoEmTexto(itens, agoraIso) {
  const blocos = [`Catálogo Garimpo Rural, ${dataNumerica(agoraIso)}`];
  for (const grupo of agruparPorData(itens)) {
    if (grupo.id === "descartados") continue;
    blocos.push(`${grupo.titulo.toUpperCase()} (${grupo.itens.length})`);
    for (const item of grupo.itens) {
      const dd = textoDaDd(item.dd);
      const situacaoTexto = item.sit.status !== "aberto" ? rotuloStatus(item.sit.status) : "";
      const linhas = [
        [item.titulo, area(item.areaHa)].filter(Boolean).join(", "),
        [textoDaData(item), situacaoTexto].filter(Boolean).join(", "),
        `Lance mínimo: ${moeda(item.sit.lance) || "não informado"}`,
        `Meu máximo: ${moeda(item.lanceMax) || "não definido"}`,
        `Etapa: ${rotuloEtapa(item.etapa)}. Checklist: ${textoDoChecklist(item.checklist)}`,
        dd ? `Due diligence: ${dd}` : "",
        textoDaOrigem(item),
        item.url ?? "",
      ];
      blocos.push(linhas.filter(Boolean).join("\n"));
    }
  }
  return blocos.join("\n\n");
}

export const CABECALHO_CSV = [
  "Código",
  "Imóvel",
  "Tipo",
  "Município",
  "Área (ha)",
  "Modalidade",
  "Situação",
  "Próxima data",
  "Praça",
  "Lance mínimo (R$)",
  "Avaliação (R$)",
  "Deságio (%)",
  "Meu lance máximo (R$)",
  "Etapa",
  "Due diligence",
  "Checklist feitos",
  "Checklist total",
  "Anotações",
  "Acompanhado desde",
  "Link",
];

/** Número com vírgula, para a planilha em português ler como número. */
const decimal = (v) => (finito(v) ? String(v).replace(".", ",") : "");

function dataEHora(iso) {
  const p = partesIso(iso);
  if (!p) return "";
  const dois = (n) => String(n).padStart(2, "0");
  return `${dataNumerica(iso)}${p.temHora ? ` ${dois(p.hora)}:${dois(p.minuto)}` : ""}`;
}

/** Linhas do CSV, na ordem da agenda, com todos os itens. */
export function linhasDoCsv(itens) {
  return agruparPorData(itens)
    .flatMap((g) => g.itens)
    .map((i) => [
      i.id,
      i.titulo,
      i.tipo ? rotuloTipo(i.tipo) : "",
      i.municipio,
      decimal(i.areaHa),
      i.modalidade ? rotuloModalidade(i.modalidade) : "",
      i.fora === "ausente" ? "Fora dos dados atuais" : i.origem === "resumo" ? "" : rotuloStatus(i.sit.status),
      dataEHora(i.dataIso),
      i.sit.praca ? rotuloPraca(i.sit.praca.n) : "",
      decimal(i.sit.lance),
      decimal(i.imovel?.avaliacao),
      i.sit.desagio ?? "",
      decimal(i.lanceMax),
      rotuloEtapa(i.etapa),
      textoDaDd(i.dd),
      i.checklist.feitos,
      i.checklist.total ?? "",
      typeof i.doc.notas === "string" ? i.doc.notas : "",
      dataNumerica(i.doc.adicionado_em),
      i.url ?? "",
    ]);
}
