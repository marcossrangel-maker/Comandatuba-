/**
 * Rotina automática (coleta, relatórios e due diligence), que roda fora do app em sessões agendadas.
 *
 * O app só consegue pedir uma rodada imediata dentro do artefato, pelo conector "Claude Code Remote"
 * (ferramenta fire_trigger), e só quando o documento `config/rotina` informa o identificador da tarefa
 * agendada. Sem isso, nada se perde: os pedidos ficam gravados no banco e entram na próxima rodada.
 *
 * Documento `config/rotina` (gravado pela rotina, nunca pelo app):
 *   {"coleta": "trig_...", "dd": "trig_...", "agenda": "todo dia de manhã; relatório às segundas e quintas", "atualizado_em": ISO}
 */
import { usar } from "./plataforma.js";
import { colecao } from "./armazenamento.js";

const SERVIDOR = "Claude Code Remote";
const FERRAMENTA = "fire_trigger";
const RE_GATILHO = /^trig_[A-Za-z0-9]+$/;

/** Configuração da rotina, ou null quando ainda não foi gravada. */
export async function configDaRotina() {
  try {
    const doc = await colecao("config").obter("rotina");
    return doc && typeof doc === "object" ? doc : null;
  } catch {
    return null;
  }
}

function gatilhoDe(config, tipo) {
  const id = config ? config[tipo] ?? config.coleta : null;
  return typeof id === "string" && RE_GATILHO.test(id) ? id : null;
}

/**
 * Diz se dá para pedir uma rodada imediata.
 * @param {"coleta" | "dd"} tipo
 * @returns {Promise<{disponivel: boolean, motivo: "ok" | "sem_gatilho" | "sem_conector", agenda: string}>}
 */
export async function rotinaDisponivel(tipo, opcoes = {}) {
  const config = await configDaRotina();
  const agenda = config && typeof config.agenda === "string" ? config.agenda : "";
  if (!gatilhoDe(config, tipo)) return { disponivel: false, motivo: "sem_gatilho", agenda };
  const mcp = await usar("mcp", { limiteMs: opcoes.limiteMs ?? 8000 });
  if (!mcp || typeof mcp.callTool !== "function") return { disponivel: false, motivo: "sem_conector", agenda };
  return { disponivel: true, motivo: "ok", agenda };
}

/**
 * Pede uma rodada imediata. Chame só em resposta a um toque.
 * @param {"coleta" | "dd"} tipo
 * @param {{texto?: string, limiteMs?: number}} [opcoes] `texto` vai como recado para a rodada (sem dados pessoais)
 * @returns {Promise<{ok: boolean, motivo: "ok" | "sem_gatilho" | "sem_conector" | "recusado" | "erro", mensagem: string}>}
 */
export async function dispararRotina(tipo, opcoes = {}) {
  const config = await configDaRotina();
  const gatilho = gatilhoDe(config, tipo);
  if (!gatilho) return { ok: false, motivo: "sem_gatilho", mensagem: "" };
  const mcp = await usar("mcp", { limiteMs: opcoes.limiteMs ?? 8000 });
  if (!mcp || typeof mcp.callTool !== "function") return { ok: false, motivo: "sem_conector", mensagem: "" };
  try {
    const argumentos = { trigger_id: gatilho };
    if (typeof opcoes.texto === "string" && opcoes.texto.trim()) argumentos.text = opcoes.texto.trim().slice(0, 2000);
    await mcp.callTool(SERVIDOR, FERRAMENTA, argumentos);
    return { ok: true, motivo: "ok", mensagem: "" };
  } catch (erro) {
    const codigo = erro && typeof erro.code === "string" ? erro.code : "";
    const recusado = /denied|declin|cancel|not_granted|revoked/i.test(codigo);
    return { ok: false, motivo: recusado ? "recusado" : "erro", mensagem: erro && typeof erro.message === "string" ? erro.message : "" };
  }
}

/** Rodada diária: hora de Brasília em que ela costuma começar. */
const HORA_DA_RODADA = { hora: 6, minuto: 17 };
const DIA_MS = 86400000;
const BRASILIA_MS = 3 * 3600000;

/**
 * Quando a atualização automática acontece, em palavras. A agenda gravada pela rotina só entra quando não é a diária.
 * @param {string} [agenda] config/rotina.agenda
 */
export function textoDaAgenda(agenda) {
  const texto = typeof agenda === "string" ? agenda.trim() : "";
  if (texto && !/tod[oa]s?( os)? dias?|di[aá]ri/i.test(texto)) return texto;
  return "todos os dias de manhã, por volta das 6h17 no horário de Brasília";
}

/**
 * Previsão da próxima atualização automática a partir de um instante: "amanhã, por volta das 6h17 (horário de Brasília)".
 * Com agenda que não é a diária, não dá para prever o dia: devolve "".
 * @param {number} agora
 * @param {string} [agenda]
 */
export function previsaoDaRodada(agora, agenda) {
  if (typeof agora !== "number" || !Number.isFinite(agora)) return "";
  if (textoDaAgenda(agenda) !== textoDaAgenda("")) return "";
  const minutos = ((agora - BRASILIA_MS) % DIA_MS) / 60000;
  const dia = minutos < HORA_DA_RODADA.hora * 60 + HORA_DA_RODADA.minuto ? "hoje" : "amanhã";
  return `${dia}, por volta das ${HORA_DA_RODADA.hora}h${HORA_DA_RODADA.minuto} (horário de Brasília)`;
}

/** Frase pronta para dizer à pessoa o que acontece com um pedido que não pôde ser disparado na hora. */
export function fraseDaProximaRodada(agenda) {
  return `O pedido ficou registrado e entra na próxima atualização automática. Ela acontece ${textoDaAgenda(agenda)}.`;
}
