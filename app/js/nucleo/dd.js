/**
 * Pedido de due diligence (docs/due-diligence.md, seções 3 e 4): grava `dd_pedidos/<id>` e tenta
 * disparar o processamento. O resultado chega em `dd/<id>`, gravado por quem processa.
 */
import { colecao } from "./armazenamento.js";
import { dispararRotina } from "./rotina.js";
import { paraIso } from "../dominio/imovel.js";
import { tituloCurto } from "../dominio/formato.js";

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
 * Registra o pedido e tenta disparar o processamento.
 * @param {object} imovel
 * @param {{obs?: string, anexos?: {id: string, nome: string, tipo: string}[], nivel?: "automatica" | "aprofundada"}} [opcoes]
 * @returns {Promise<{ok: boolean, erro?: object, disparado: boolean, motivo: string}>}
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
  return { ok: true, disparado: disparo.ok, motivo: disparo.motivo };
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
