/**
 * Rotina automática (coleta, relatórios e due diligence), que roda fora do app em sessões agendadas.
 *
 * O app só consegue pedir uma rodada imediata dentro do artefato, pelo conector "Claude Code Remote"
 * (ferramenta fire_trigger), e só quando o documento `config/rotina` informa o identificador da tarefa
 * agendada. Sem isso, nada se perde: os pedidos ficam gravados no banco e entram na próxima rodada.
 *
 * Documento `config/rotina` (gravado pela rotina, nunca pelo app):
 *   {"coleta": "trig_...", "dd": "trig_...", "agenda": "segundas e quintas, 7h40", "atualizado_em": ISO}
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

/** Frase pronta para dizer à pessoa o que acontece com um pedido que não pôde ser disparado na hora. */
export function fraseDaProximaRodada(agenda) {
  return agenda
    ? `O pedido ficou registrado e entra na próxima rodada automática (${agenda}).`
    : "O pedido ficou registrado e entra na próxima rodada automática.";
}
