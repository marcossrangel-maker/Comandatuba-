/** Apoio da seção de due diligence: funções puras, sem DOM. */
import { ramoDe, tribunalDe } from "../../dominio/imovel.js";
import { estadoDoPedido, filaDaAprofundada } from "../../nucleo/dd.js";
import { juntarNomes } from "./calculos.js";

/** Números inventados, com dígito verificador certo, na numeração de cada Justiça de São Paulo. */
const EXEMPLOS_DE_PROCESSO = {
  estadual: "1234567-32.2024.8.26.0999",
  TRT2: "1234567-50.2024.5.02.0999",
  TRT15: "1234567-87.2024.5.15.0999",
  federal: "1234567-07.2024.4.03.0999",
};

/** Exemplo de número de processo na Justiça do anúncio; sem ela, na Estadual, que é a mais comum. */
export function exemploDeProcesso(imovel) {
  const ramo = ramoDe(imovel);
  return EXEMPLOS_DE_PROCESSO[tribunalDe(imovel)] ?? (ramo === "trabalho" ? EXEMPLOS_DE_PROCESSO.TRT2 : EXEMPLOS_DE_PROCESSO[ramo]) ?? EXEMPLOS_DE_PROCESSO.estadual;
}

/**
 * O que acontece ao confirmar, conforme o nível e a disponibilidade. É o único texto de prazo antes do pedido.
 * @param {{nivel: string, disponivel: boolean, agora: number, agenda?: string, local?: boolean}} p disponivel: o app
 *   consegue iniciar a atualização na hora; agenda: config/rotina.agenda; local: o app está sem o banco do Claude
 */
export function textoDoPrazo({ nivel, disponivel, agora, agenda = "", local = false }) {
  if (disponivel) {
    return nivel === "aprofundada"
      ? `Ao confirmar, a atualização começa na hora. A análise automática costuma levar alguns minutos, e a aprofundada demora mais. ${filaDaAprofundada(agenda)}`
      : "Ao confirmar, a análise começa na hora. O resultado costuma levar alguns minutos.";
  }
  const { texto } = estadoDoPedido({ status: "pendente", nivel }, { agora, agenda, local });
  return local ? texto : `Ao confirmar, o pedido ${texto.charAt(0).toLowerCase()}${texto.slice(1)}`;
}

/**
 * Aviso de que falta o material da análise aprofundada (número do processo ou documento anexado). Só avisa: não impede o pedido.
 * @param {{nivel: string, temProcesso: boolean, temAnexo: boolean, perguntaProcesso: boolean, aceitaAnexo: boolean}} p
 *   perguntaProcesso e aceitaAnexo: o que dá para preencher nesta folha
 * @returns {string} "" quando não falta nada
 */
export function faltaParaAprofundada({ nivel, temProcesso, temAnexo, perguntaProcesso, aceitaAnexo }) {
  if (nivel !== "aprofundada" || temProcesso || temAnexo) return "";
  let fazer = "Aqui não dá para informar nenhum dos dois: escolha a automática.";
  if (perguntaProcesso && aceitaAnexo) fazer = "Informe um dos dois.";
  else if (aceitaAnexo) fazer = "Anexe um documento.";
  else if (perguntaProcesso) fazer = "Informe o número do processo.";
  return `A análise aprofundada precisa do número do processo ou de um documento anexado. ${fazer}`;
}

const PESO = { critico: 0, atencao: 1, info: 2 };

/**
 * Achados mais graves, do pior para o menos grave. Ponto favorável não é risco e fica de fora.
 * @returns {{principais: object[], outros: number}} `outros`: quantos achados (de qualquer tipo) não aparecem
 */
export function achadosPrincipais(achados, quantos = 3) {
  const validos = (Array.isArray(achados) ? achados : []).filter((a) => a && typeof a.titulo === "string" && a.titulo.trim());
  const riscos = validos
    .map((a, i) => ({ a, i, peso: a.gravidade === "favoravel" ? null : PESO[a.gravidade] ?? 3 }))
    .filter((r) => r.peso !== null)
    .sort((x, y) => x.peso - y.peso || x.i - y.i)
    .slice(0, quantos)
    .map((r) => r.a);
  return { principais: riscos, outros: validos.length - riscos.length };
}

const NOME_DO_DOCUMENTO = {
  edital: ["edital", "editais"],
  matricula: ["matrícula", "matrículas"],
  laudo: ["laudo de avaliação", "laudos de avaliação"],
  certidao: ["certidão", "certidões"],
  processo: ["peça do processo", "peças do processo"],
};

/** Documentos por tipo, com a contagem: "3 editais, matrícula e laudo de avaliação". "" sem documento. */
export function documentosEmFrase(docs) {
  const contagem = new Map();
  for (const d of Array.isArray(docs) ? docs : []) {
    const tipo = d && NOME_DO_DOCUMENTO[d.tipo] ? d.tipo : "outro";
    contagem.set(tipo, (contagem.get(tipo) ?? 0) + 1);
  }
  return juntarNomes(
    [...contagem].map(([tipo, n]) => {
      const [um, varios] = NOME_DO_DOCUMENTO[tipo] ?? ["outro documento", "outros documentos"];
      return n === 1 ? um : `${n} ${varios}`;
    }),
  );
}

/** Sugestão de tipo pelo nome do arquivo; a pessoa pode trocar. */
export function tipoPeloNome(nome) {
  const texto = String(nome ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
  if (/matricula/.test(texto)) return "matricula";
  if (/edital/.test(texto)) return "edital";
  if (/laudo|avaliacao/.test(texto)) return "laudo";
  if (/ccir/.test(texto)) return "ccir";
  if (/(^|[^a-z])car([^a-z]|$)/.test(texto)) return "car";
  return "outro";
}

/** Só PDF e imagem. Alguns aparelhos não informam o tipo: aí vale a extensão. */
export function anexoAceito({ type, name } = {}) {
  if (type) return type === "application/pdf" || type.startsWith("image/");
  return /\.(pdf|jpe?g|png|webp|heic|heif|tiff?)$/i.test(name ?? "");
}

/**
 * Imóvel para o pedido: o publicado ou, se ele saiu dos dados, o resumo guardado no catálogo ou no pedido.
 * @returns {object | null}
 */
export function imovelDoPedido(id, imovel, ...resumos) {
  if (imovel) return imovel;
  const resumo = resumos.find((r) => r && typeof r === "object" && typeof r.titulo === "string" && r.titulo);
  return id && resumo ? { id, titulo: resumo.titulo, municipio: resumo.municipio ?? "", url: resumo.url ?? "" } : null;
}
