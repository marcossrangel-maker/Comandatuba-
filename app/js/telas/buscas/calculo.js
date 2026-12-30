/**
 * Regras da tela Buscas salvas: funções puras, testadas em app/tests/unidade/buscas.test.mjs.
 */
import { criarPredicado, filtrosIguais, normalizarFiltro } from "../../dominio/filtros.js";
import { paraIso } from "../../dominio/imovel.js";

export const LIMITE_NOME = 60;

/** Pontos de partida do primeiro uso. Só viram busca salva quando a pessoa toca em "Criar". */
export const SUGESTOES = [
  { chave: "perto", nome: "Casa de campo perto de São Paulo", filtro: { tipos: ["sitio", "chacara"], dist_max_km: 100 } },
  { chave: "sitios", nome: "Sítios até R$ 800 mil", filtro: { tipos: ["sitio"], preco_max: 800000 } },
  // Sem avaliação não há deságio para comparar: aqui o anúncio incompleto fica de fora.
  { chave: "desagio", nome: "Deságio acima de 40%", filtro: { desagio_min_pct: 40, incluir_incompletos: false } },
].map((s) => ({ ...s, filtro: normalizarFiltro(s.filtro) }));

/**
 * Sugestões a oferecer. Aparecem enquanto a pessoa não tem busca própria, para dar tempo de criar mais
 * de uma; a que já foi criada some da lista.
 */
export function sugestoesPendentes(buscas) {
  const ehSugestao = (busca) => SUGESTOES.some((s) => s.nome === busca.nome || filtrosIguais(s.filtro, busca));
  if (!buscas.every(ehSugestao)) return [];
  return SUGESTOES.filter((s) => !buscas.some((b) => b.nome === s.nome || filtrosIguais(s.filtro, b)));
}

/**
 * Quantos imóveis combinam com a busca agora e quantos deles são novos.
 * @returns {{total: number, novos: number}}
 */
export function contagemDaBusca(busca, imoveis, novos, agora) {
  const passa = criarPredicado(busca, agora);
  let total = 0;
  let quantosNovos = 0;
  for (const imovel of imoveis) {
    if (!passa(imovel)) continue;
    total += 1;
    if (novos.has(imovel.id)) quantosNovos += 1;
  }
  return { total, novos: quantosNovos };
}

/** O nome digitado na edição, se for outro e servir para a busca; senão null. */
export function nomeNovoDaBusca(digitado, busca, buscas) {
  const limpo = String(digitado ?? "").trim();
  if (!busca || limpo === busca.nome || erroDoNome(limpo, buscas, busca.id)) return null;
  return limpo;
}

const chaveDoNome = (nome) => String(nome ?? "").trim().toLowerCase();

/** Mensagem de erro para um nome, ou "" se ele serve. Dois nomes iguais se confundiriam ao salvar. */
export function erroDoNome(nome, buscas, id = null) {
  const chave = chaveDoNome(nome);
  if (!chave) return "Dê um nome para a busca.";
  if (buscas.some((b) => b.id !== id && chaveDoNome(b.nome) === chave)) return "Já existe uma busca com este nome.";
  return "";
}

/** O nome sugerido para uma busca nova, sem repetir o de outra e já no tamanho em que é gravado: "Haras", "Haras (2)"... */
export function nomeLivre(nome, buscas) {
  const base = String(nome ?? "").trim().slice(0, LIMITE_NOME).trimEnd();
  let candidato = base;
  for (let n = 2; base && erroDoNome(candidato, buscas); n += 1) candidato = `${base.slice(0, LIMITE_NOME - 6).trimEnd()} (${n})`;
  return candidato;
}

/** "Sítios (cópia)", "Sítios (cópia 2)"... sempre livre e dentro do limite. */
export function nomeDaCopia(nome, buscas) {
  const base = String(nome ?? "").trim().replace(/ \(cópia(?: \d+)?\)$/, "") || "Busca";
  for (let n = 1; ; n += 1) {
    const sufixo = n === 1 ? " (cópia)" : ` (cópia ${n})`;
    const candidato = base.slice(0, LIMITE_NOME - sufixo.length).trimEnd() + sufixo;
    if (!erroDoNome(candidato, buscas)) return candidato;
  }
}

/** Documento completo de uma busca nova (contrato de dados, seção 2), com id no mesmo formato do estado. */
export function documentoDaBusca({ nome, filtro, notificar = true, ativo = true, agora, sorteio = Math.random() }) {
  return {
    id: `b${Math.floor(agora).toString(36)}${Math.floor(sorteio * 1296).toString(36).padStart(2, "0")}`,
    nome: String(nome).trim().slice(0, LIMITE_NOME),
    ativo,
    notificar,
    ...normalizarFiltro(filtro),
    criada_em: paraIso(agora),
  };
}

/** Confirmação de "Salvar busca", com o estado do aviso: "Busca salva, com aviso de novidades". */
export function textoDaConfirmacao({ atualizou = false, avisa }) {
  return `Busca ${atualizou ? "atualizada" : "salva"}, ${avisa ? "com aviso de novidades" : "sem aviso"}`;
}

/**
 * O que fazer quando a folha de filtros, aberta por esta tela, fecha sem salvar.
 *
 * @param {object} dados
 * @param {{id: string | null, original: object}} dados.edicao busca em edição (id null: busca nova) e critérios de antes
 * @param {object} dados.filtro filtro em uso agora
 * @param {object[]} dados.buscas
 * @param {boolean} dados.aplicou a pessoa tocou em "Ver N imóveis": o rascunho virou o filtro em uso
 * @param {string | null} [dados.nomeNovo] nome novo e válido digitado na edição, ainda não gravado
 * @returns {"cancelada" | "ver" | "confirmar"} ver: seguir para Explorar com o filtro aplicado
 */
export function desfechoDaEdicao({ edicao, filtro, buscas, aplicou, nomeNovo = null }) {
  if (!aplicou) return "cancelada";
  if (edicao.id === null || (filtrosIguais(filtro, edicao.original) && !nomeNovo)) return "ver";
  return buscas.some((b) => b.id === edicao.id) ? "confirmar" : "ver";
}
