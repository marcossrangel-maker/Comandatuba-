/**
 * Pedido de due diligence (docs/due-diligence.md, seções 3 e 4): grava `dd_pedidos/<id>` e tenta
 * disparar o processamento. O resultado chega em `dd/<id>`, gravado por quem processa.
 */
import { colecao } from "./armazenamento.js";
import { dispararRotina, previsaoDaRodada, textoDaAgenda } from "./rotina.js";
import { deIso, paraIso } from "../dominio/imovel.js";
import { dataHoraBreve, tituloCurto } from "../dominio/formato.js";

export const TIPOS_ANEXO = [
  { id: "matricula", rotulo: "Matrícula" },
  { id: "edital", rotulo: "Edital" },
  { id: "laudo", rotulo: "Laudo de avaliação" },
  { id: "ccir", rotulo: "CCIR" },
  { id: "car", rotulo: "CAR" },
  { id: "outro", rotulo: "Outro documento" },
];

export const NIVEIS_DD = [
  { id: "automatica", rotulo: "Automática", ajuda: "Leitura do anúncio e dos documentos disponíveis, com as regras do catálogo." },
  { id: "aprofundada", rotulo: "Aprofundada", ajuda: "Leitura integral dos documentos, consulta ao processo e memorando com precedentes confirmados." },
];

/** O que a análise automática faz e o que ela não faz: aparece antes e depois do pedido, sempre igual. */
export const ALCANCE_DD =
  "A análise automática lê o anúncio e os documentos que você anexar ou que ela conseguir baixar, e aplica o catálogo de regras. Não substitui a leitura da matrícula e do edital.";
export const DICA_DE_ANEXO = "Anexar o edital e a matrícula melhora o resultado.";

/** Uma rodada chamada costuma terminar em minutos; depois deste prazo, o pedido volta a esperar a rodada diária. */
const PRAZO_DA_CHAMADA_MS = 2 * 3600000;

/** Resumo guardado junto do pedido, para ele continuar legível se o imóvel sair dos dados. */
export function resumoDoImovel(imovel) {
  if (!imovel) return {};
  // Imóvel que saiu dos dados chega só com o resumo guardado, sem tipo: vale o título que está nele.
  const titulo = (imovel.tipo ? tituloCurto(imovel) : imovel.titulo) || tituloCurto(imovel) || "";
  const resumo = { titulo, municipio: imovel.municipio || "" };
  if (typeof imovel.url === "string" && imovel.url.startsWith("https://")) resumo.url = imovel.url;
  return resumo;
}

/**
 * Situação para a tela, a partir do pedido e do resultado.
 * @returns {"sem_pedido" | "pendente" | "em_andamento" | "concluida" | "erro"}
 */
export function situacaoDd(pedido, resultado) {
  const status = pedido && typeof pedido.status === "string" ? pedido.status : null;
  if (status === "pendente" || status === "em_andamento" || status === "erro") return status;
  if (resultado && resultado.parecer) return "concluida";
  return status === "concluida" ? "concluida" : "sem_pedido";
}

/**
 * O que dizer de um pedido que ainda não terminou. É a fonte única da folha do pedido, do cartão na tela do
 * imóvel e da tela da análise: os três mostram o mesmo estado.
 * @param {object | null} pedido documento de dd_pedidos
 * @param {{agora: number, agenda?: string, local?: boolean}} contexto agenda: config/rotina.agenda; local: o app
 *   está sem o banco do Claude e o pedido fica só neste aparelho
 * @returns {{situacao: "chamada" | "fila" | "atrasada" | "andamento" | "local", titulo: string, texto: string} | null}
 *   null quando não há pedido em curso
 */
export function estadoDoPedido(pedido, { agora, agenda = "", local = false }) {
  const status = situacaoDd(pedido, null);
  const aprofundada = pedido?.nivel === "aprofundada";
  if (status === "em_andamento") {
    return {
      situacao: "andamento",
      titulo: "Análise em andamento",
      texto: aprofundada
        ? "A rodada automática já passou por este pedido. Falta a parte aprofundada, que é feita em sessão própria e leva mais tempo. O resultado aparece aqui."
        : "A leitura dos documentos já começou. O resultado aparece aqui.",
    };
  }
  if (status !== "pendente") return null;
  if (local) {
    return {
      situacao: "local",
      titulo: "Pedido guardado neste aparelho",
      texto: "Fora do Claude, o app não envia o pedido para a rodada automática. Para receber a análise, faça o pedido pelo app aberto no Claude.",
    };
  }
  const chamada = deIso(pedido.disparado_em);
  const depois = aprofundada ? " A parte aprofundada vem depois, em sessão própria." : "";
  if (chamada !== null && agora - chamada < PRAZO_DA_CHAMADA_MS) {
    return {
      situacao: "chamada",
      titulo: "Análise a caminho",
      texto: `A rodada foi chamada em ${dataHoraBreve(pedido.disparado_em)}. O resultado costuma levar alguns minutos e aparece na tela do imóvel.${depois}`,
    };
  }
  const previsao = previsaoDaRodada(agora, agenda);
  const quando = previsao ? `próxima rodada automática: ${previsao}` : `próxima rodada automática. Ela roda ${textoDaAgenda(agenda)}`;
  if (chamada !== null) {
    return {
      situacao: "atrasada",
      titulo: "Pedido na fila",
      texto: `A rodada chamada em ${dataHoraBreve(pedido.disparado_em)} ainda não trouxe o resultado. Se ele não chegar, o pedido entra na ${quando}.${depois}`,
    };
  }
  return { situacao: "fila", titulo: "Pedido na fila", texto: `Entra na ${quando}.${depois}` };
}

/**
 * Registra o pedido e tenta disparar o processamento.
 * @param {object} imovel
 * @param {{obs?: string, anexos?: {id: string, nome: string, tipo: string}[], nivel?: "automatica" | "aprofundada"}} [opcoes]
 * @returns {Promise<{ok: boolean, erro?: object, disparado: boolean, motivo: string, pedido?: object}>} pedido: o
 *   documento como ficou, com `disparado_em` quando a rodada foi chamada na hora
 */
export async function pedirDd(imovel, opcoes = {}) {
  if (!imovel || typeof imovel.id !== "string") return { ok: false, disparado: false, motivo: "sem_imovel" };
  const nivel = opcoes.nivel === "aprofundada" ? "aprofundada" : "automatica";
  const anexos = Array.isArray(opcoes.anexos)
    ? opcoes.anexos
        .filter((a) => a && typeof a.id === "string" && a.id)
        .map((a) => ({ id: a.id, nome: String(a.nome ?? "").slice(0, 120), tipo: TIPOS_ANEXO.some((t) => t.id === a.tipo) ? a.tipo : "outro" }))
        .slice(0, 12)
    : [];
  const pedido = {
    id: imovel.id,
    pedido_em: paraIso(Date.now()),
    status: "pendente",
    nivel,
    obs: String(opcoes.obs ?? "").trim().slice(0, 4000),
    anexos,
    resumo: resumoDoImovel(imovel),
  };
  const gravacao = await colecao("dd_pedidos").gravar(imovel.id, pedido);
  if (!gravacao.ok) return { ok: false, erro: gravacao.erro, disparado: false, motivo: "erro_ao_gravar" };
  const disparo = await dispararRotina("dd", { texto: `Processar o pedido de due diligence do imóvel ${imovel.id} (nível: ${nivel}).` });
  if (!disparo.ok) return { ok: true, disparado: false, motivo: disparo.motivo, pedido };
  // Sem esta marca, a tela só saberia dizer "na fila" para um pedido que já está sendo processado.
  const disparado_em = paraIso(Date.now());
  // Cancelado ou já processado enquanto a chamada ia: não recria nem mexe no documento.
  const atual = colecao("dd_pedidos").atual().find((d) => d && d.id === imovel.id);
  if (atual?.status === "pendente" && atual.pedido_em === pedido.pedido_em) await colecao("dd_pedidos").mesclar(imovel.id, { disparado_em });
  return { ok: true, disparado: true, motivo: disparo.motivo, pedido: { ...pedido, disparado_em } };
}

/** Cancela um pedido ainda não processado. */
export function cancelarPedido(id) {
  return colecao("dd_pedidos").remover(id);
}

/** Tom do semáforo para selos e textos (nunca só cor: use sempre com o rótulo). */
export function semaforoInfo(semaforo) {
  const mapa = {
    vermelho: { rotulo: "Risco alto", tom: "critico", icone: "alerta" },
    amarelo: { rotulo: "Exige atenção", tom: "atencao", icone: "alerta" },
    verde: { rotulo: "Sem alertas relevantes", tom: "ok", icone: "check" },
    indefinido: { rotulo: "Sem material para opinar", tom: "contorno", icone: "info" },
  };
  return mapa[semaforo] ?? mapa.indefinido;
}
