/**
 * Funções puras do Catálogo: junta cada item guardado com o imóvel atual, agrupa por data ou por etapa,
 * levanta os alertas e monta os textos de exportação.
 *
 * A data e o lance vêm sempre de dominio/imovel.js com o relógio atual. Só quando o imóvel não está nos
 * dados vale o `resumo` guardado no catálogo, lido pelas mesmas funções e marcado com `origem: "resumo"`.
 * `prazo` é a data que manda na agenda: pode vir de outro anúncio do mesmo imóvel (ver pendencias.js).
 */
import { comProcessoInformado, deIso, partesIso, ramoDe, situacao, tribunalDe } from "../../dominio/imovel.js";
import {
  area,
  dataCurta,
  dataNumerica,
  ETAPAS,
  moeda,
  ORIGEM_INFORMADA,
  rotuloEtapa,
  rotuloDoEvento,
  rotuloModalidade,
  rotuloRamo,
  rotuloSinal,
  rotuloStatus,
  rotuloTipo,
  rotuloTribunal,
  sinaisOrdenados,
  tituloCurto,
} from "../../dominio/formato.js";
import { checklistDoImovel } from "../../nucleo/regras.js";
import { semaforoInfo, situacaoDd } from "../../nucleo/dd.js";
import { documentoDoImovel } from "../../nucleo/reunidos.js";
import { DIAS_DE_DECISAO, ETAPAS_FORA, outroLanceDe, pendenciasDe, prazoDe, textoDaDivergencia, textoDoOutroLance } from "./pendencias.js";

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
 * Lista "Antes do lance": itens do catálogo de regras para a modalidade e o ramo da Justiça do imóvel, mais os
 * que só existem na análise. `estado` e `nota` vêm da análise, quando houver; a marcação da pessoa fica à parte.
 * @param {object | null} regras catálogo de regras
 * @param {{modalidade?: string | null, ramo?: string | null, tribunal?: string | null, processo?: string | null}} imovel
 * @param {object | null} analise documento dd/<id>
 */
export function itensDoChecklist(regras, imovel, analise) {
  const daAnalise = Array.isArray(analise?.checklist) ? analise.checklist.filter((i) => i && typeof i.id === "string") : [];
  const porId = new Map(daAnalise.map((i) => [i.id, i]));
  const base = checklistDoImovel(regras, imovel);
  // Item do catálogo que não vale para este imóvel (outro ramo, outra modalidade) não volta por uma análise antiga.
  const conhecidos = new Set((regras?.checklist ?? []).map((i) => i.id));
  const tribunal = tribunalDe(imovel);
  const juntar = (item, extra) => ({ ...item, onde: doTribunal(item.onde, tribunal), estado: extra?.estado ?? null, nota: extra?.nota || "" });
  return [
    ...base.map((i) => juntar(i, porId.get(i.id))),
    ...daAnalise.filter((i) => !conhecidos.has(i.id) && i.titulo).map((i) => juntar(i, i)),
  ];
}

/** "(2ª ou 15ª Região)" vira só a região do leilão, quando o tribunal é conhecido. */
function doTribunal(onde, tribunal) {
  const regiao = /^TRT-?(\d{1,2})$/.exec(tribunal ?? "")?.[1];
  return regiao && typeof onde === "string" ? onde.replace("2ª ou 15ª Região", `${Number(regiao)}ª Região`) : onde;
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
  return [...documentos].map((doc) => {
    const resumo = objeto(doc.resumo);
    const imovel = porId.get(doc.id) ?? null;
    const base = imovel ?? imovelDoResumo(resumo);
    const sit = situacao(base, agora);
    const resultado = documentoDoImovel(resultados, doc.id, porId);
    const marcas = objeto(doc.checklist);
    // Fora dos dados, vale o que o resumo guardou (itens antigos não têm estes campos).
    const modalidade = (imovel ? imovel.modalidade : resumo.modalidade) ?? null;
    // O que a lista de conferência e as regras precisam saber do imóvel. Sem processo no anúncio, conta o do pedido.
    const pedido = documentoDoImovel(pedidos, doc.id, porId);
    const referencia = comProcessoInformado(imovel ?? { modalidade, ramo: resumo.ramo, tribunal: resumo.tribunal }, pedido);
    const estadoDd = situacaoDd(pedido, resultado);
    const itens = itensDoChecklist(regras, referencia, resultado);
    const checklist = itens.length
      ? progresso(itens, marcas)
      : { feitos: Object.values(marcas).filter((v) => v === true).length, total: null };
    const etapa = ETAPAS.includes(doc.etapa) ? doc.etapa : "interesse";
    const lanceMax = finito(doc.lance_max) ? doc.lance_max : null;
    const sinais = sinaisOrdenados(imovel?.sinais);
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
      prazo: prazoDe(base, sit, agora),
      outroLance: outroLanceDe(imovel, sit, agora),
      referencia,
      sinais,
      dataIso: sit.quando === null ? null : sit.praca.data,
      ultimaIso: ultimaData(base),
      etapa,
      lanceMax,
      // Pendente, em andamento, erro ou concluída. Um pedido novo não esconde a análise que já existe.
      dd: {
        situacao: estadoDd,
        semaforo: resultado?.parecer?.semaforo ?? null,
        geradoEm: resultado?.parecer ? (resultado.gerado_em ?? "sem data") : null,
      },
      checklist,
      pendencias: pendenciasDe({ aberto: sit.status === "aberto", etapa, lanceMax, lance: sit.lance, checklist, sinais, modalidade }),
    };
  });
}

/**
 * Algum acompanhado tem leilão dentro do prazo do bloco "Precisa de decisão"? Conta barata, feita antes de montar
 * os itens: não olha checklist nem lance máximo.
 */
export function temPrazoCurto({ documentos, porId, agora }) {
  for (const doc of documentos) {
    if (ETAPAS_FORA.includes(doc.etapa)) continue;
    const base = porId.get(doc.id) ?? imovelDoResumo(doc.resumo);
    const { dias } = prazoDe(base, situacao(base, agora), agora).urgencia;
    if (dias !== null && dias <= DIAS_DE_DECISAO) return true;
  }
  return false;
}

/** O que a lista "Vistos recentemente" diz de um imóvel que não é acompanhado. */
export function resumoDoVisto(imovel, agora) {
  const sit = situacao(imovel, agora);
  const prazo = prazoDe(imovel, sit, agora);
  return { sit, prazo, data: textoDaData({ sit, prazo, ultimaIso: ultimaData(imovel) }) };
}

function ultimaData(imovel) {
  let maior = null;
  for (const p of imovel.pracas ?? []) {
    const t = deIso(p?.data);
    if (t !== null && (maior === null || t > deIso(maior))) maior = p.data;
  }
  return maior;
}

/** Texto da linha de data: a mais próxima (deste ou de outro anúncio do imóvel), ou quando foi a última. */
export function textoDaData(item) {
  if (item.sit.status !== "aberto") return dataCurta(item.ultimaIso, { comAno: true });
  if (item.prazo.iso) return dataCurta(item.prazo.iso);
  return item.sit.praca ? "Data a confirmar" : "Sem data marcada";
}

/** Aviso de que os valores mostrados podem não ser atuais. "" quando está tudo em dia. */
export function textoDaOrigem(item) {
  if (item.fora === "removido") return "Saiu do site do leiloeiro.";
  if (item.fora === "ausente") return "Fora dos dados atuais. Valores da última coleta guardada.";
  if (item.origem === "resumo") return "Valores da última coleta guardada.";
  return "";
}

/** Aviso de que a data mostrada é de outro anúncio. "" quando é a do próprio anúncio. */
export function textoDaOutraData(item) {
  return textoDaDivergencia(item.prazo, item.dataIso);
}

/** Aviso de que outro anúncio do mesmo imóvel tem lance menor. "" quando não há. */
export function textoDoLanceMenor(item) {
  return textoDoOutroLance(item.outroLance);
}

/**
 * Por que a lista de conferência traz estes itens: a Justiça do leilão ou o que falta saber.
 * @param {object} referencia `item.referencia`
 */
export function textoDaLista(referencia) {
  const modalidade = referencia?.modalidade;
  if (!modalidade || modalidade === "outro") return "Modalidade do leilão não informada: a lista mostra todos os itens.";
  if (modalidade !== "judicial") return "";
  const ramo = rotuloRamo(ramoDe(referencia));
  if (!ramo) return "O anúncio não diz em qual Justiça corre o processo: a lista traz as consultas de todas.";
  const tribunal = rotuloTribunal(tribunalDe(referencia));
  if (!tribunal) return `Lista para leilão da ${ramo}. O anúncio não informa o tribunal: veja no edital.`;
  return `Lista para leilão da ${ramo} (${tribunal}).${referencia.ramo_informado ? ` ${ORIGEM_INFORMADA}` : ""}`;
}

/**
 * Praça a nomear na tela. Com uma data só, o "1" é do coletor e não do anúncio: fica sem número.
 * @returns {object | null}
 */
export function pracaNumerada(item) {
  const { praca } = item.sit;
  if (!praca) return null;
  return praca.n === 1 && (item.imovel?.pracas ?? []).length < 2 ? null : praca;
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
  const { nivel } = item.prazo.urgencia;
  if (nivel === "amanha") return "semana";
  if (nivel === "normal") return "depois";
  if (nivel === "encerrado") return "encerrados";
  return nivel;
}

const porId = (a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

/** Data mais próxima primeiro; depois os sem data; por último os encerrados, do mais recente ao mais antigo. */
export function compararPorData(a, b) {
  const peso = (i) => (i.sit.status !== "aberto" ? 2 : i.prazo.quando === null ? 1 : 0);
  const pa = peso(a);
  const pb = peso(b);
  if (pa !== pb) return pa - pb;
  if (pa === 0) return a.prazo.quando - b.prazo.quando || porId(a, b);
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

/**
 * Grupos da agenda sem repetir quem já está à vista no bloco "Precisa de decisão". `total` conta todos os do grupo;
 * `acima`, quantos deles estão no bloco.
 * @param {ReturnType<typeof agruparPorData>} grupos
 * @param {Set<string>} noBloco ids à vista no bloco
 */
export function semOsDoBloco(grupos, noBloco) {
  return grupos.map((g) => {
    const itens = g.itens.filter((i) => !noBloco.has(i.id));
    return { ...g, itens, total: g.itens.length, acima: g.itens.length - itens.length };
  });
}

/** Grupos por etapa que têm itens, na ordem do caminho até o lance. */
export function agruparPorEtapa(itens) {
  const grupos = ETAPAS.map((id) => ({ id, titulo: rotuloEtapa(id), recolhivel: id === "descartado" }));
  return agrupar(grupos, itens, (i) => i.etapa);
}

/* ------------------------------------------------------------------ alertas */

/**
 * Avisos do alto da tela ainda não dispensados: análise pronta e imóvel que saiu do site. O que pede decisão
 * (lance, checklist, pontos de atenção) fica em precisamDeDecisao(), que não se dispensa. Cada um tem uma `marca`: dispensar grava essa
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
    if (item.dd.geradoEm) incluir("dd", item.dd.geradoEm, 0);
    if (item.fora && item.etapa !== "arrematado") incluir("saiu", item.fora, 1);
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

/** Situação da análise do imóvel em poucas palavras ("" sem pedido). */
export function textoDaDd(dd) {
  if (dd.situacao === "concluida") return dd.semaforo ? semaforoInfo(dd.semaforo).rotulo : ROTULO_DD.concluida;
  return ROTULO_DD[dd.situacao] ?? "";
}

function textoDoChecklist({ feitos, total }) {
  return total === null ? String(feitos) : `${feitos} de ${total}`;
}

const nomesDosSinais = (item) => item.sinais.map((s) => rotuloSinal(s).rotulo).join(", ");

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
        textoDaOutraData(item),
        `Lance mínimo: ${moeda(item.sit.lance) || "não informado"}`,
        textoDoLanceMenor(item),
        `Meu máximo: ${moeda(item.lanceMax) || "não definido"}`,
        `Etapa: ${rotuloEtapa(item.etapa)}. Checklist: ${textoDoChecklist(item.checklist)}`,
        item.sinais.length ? `Pontos de atenção: ${nomesDosSinais(item)}` : "",
        dd ? `Análise do imóvel: ${dd}` : "",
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
  "Análise do imóvel",
  "Checklist feitos",
  "Checklist total",
  "Pontos de atenção",
  "Data em outro anúncio",
  "Lance em outro anúncio",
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
      i.sit.praca ? rotuloDoEvento({ modalidade: i.modalidade }, pracaNumerada(i)) : "",
      decimal(i.sit.lance),
      decimal(i.imovel?.avaliacao),
      i.sit.desagio ?? "",
      decimal(i.lanceMax),
      rotuloEtapa(i.etapa),
      textoDaDd(i.dd),
      i.checklist.feitos,
      i.checklist.total ?? "",
      nomesDosSinais(i),
      i.prazo.divergente ? dataEHora(i.prazo.iso) : "",
      decimal(i.outroLance?.lance_min),
      typeof i.doc.notas === "string" ? i.doc.notas : "",
      dataNumerica(i.doc.adicionado_em),
      i.url ?? "",
    ]);
}
