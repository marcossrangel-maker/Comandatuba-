/**
 * Regras do leilão de um imóvel (contrato de dados, seção 1).
 *
 * Este arquivo é o espelho em JavaScript das regras usadas pelo coletor. Qualquer mudança aqui precisa
 * acompanhar docs/contrato-de-dados.md e os vetores compartilhados em collector/tests/vetores_filtros.json.
 *
 * Convenções:
 * - "agora" pode ser um Date, um número (milissegundos desde 1970) ou um texto ISO. Sem valor, usa o relógio.
 * - Datas sem fuso são lidas como horário de Brasília (-03:00), igual a modelo.de_iso no coletor.
 * - Dado ausente ou ilegível vira null. Nenhuma função aqui inventa valor.
 */

const MS_DIA = 86400000;
const DESLOCAMENTO_BRT_MIN = -180;

const RE_ISO =
  /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d{1,9}))?)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$/i;

/**
 * Lê um texto ISO 8601 e devolve as partes como estão escritas (hora de parede) e o instante.
 * @param {unknown} texto
 * @returns {{ano:number, mes:number, dia:number, hora:number, minuto:number, segundo:number,
 *            temHora:boolean, deslocamentoMin:number, instante:number} | null}
 */
export function partesIso(texto) {
  if (typeof texto !== "string") return null;
  const m = RE_ISO.exec(texto.trim());
  if (!m) return null;
  const ano = Number(m[1]);
  const mes = Number(m[2]);
  const dia = Number(m[3]);
  const temHora = m[4] !== undefined;
  const hora = temHora ? Number(m[4]) : 0;
  const minuto = temHora ? Number(m[5]) : 0;
  const segundo = m[6] !== undefined ? Number(m[6]) : 0;
  const ms = m[7] !== undefined ? Number(m[7].padEnd(3, "0").slice(0, 3)) : 0;
  if (mes < 1 || mes > 12 || dia < 1 || dia > 31 || hora > 23 || minuto > 59 || segundo > 59) return null;

  let deslocamentoMin = DESLOCAMENTO_BRT_MIN;
  const fuso = m[8];
  if (fuso !== undefined) {
    if (fuso === "Z" || fuso === "z") {
      deslocamentoMin = 0;
    } else {
      const sinal = fuso[0] === "-" ? -1 : 1;
      const digitos = fuso.slice(1).replace(":", "");
      const h = Number(digitos.slice(0, 2));
      const min = digitos.length >= 4 ? Number(digitos.slice(2, 4)) : 0;
      if (h > 23 || min > 59) return null;
      deslocamentoMin = sinal * (h * 60 + min);
    }
  }

  const base = Date.UTC(ano, mes - 1, dia, hora, minuto, segundo, ms);
  // Date.UTC aceita dia 31 em mês de 30 e "vira" o mês; aqui isso é data inválida.
  const conferencia = new Date(base);
  if (conferencia.getUTCMonth() !== mes - 1 || conferencia.getUTCDate() !== dia) return null;

  return {
    ano,
    mes,
    dia,
    hora,
    minuto,
    segundo,
    temHora,
    deslocamentoMin,
    instante: base - deslocamentoMin * 60000,
  };
}

/**
 * Converte texto ISO em instante (milissegundos desde 1970). Devolve null se vazio ou ilegível.
 * @param {unknown} texto
 * @returns {number | null}
 */
export function deIso(texto) {
  const partes = partesIso(texto);
  return partes ? partes.instante : null;
}

/**
 * Normaliza o parâmetro "agora" para milissegundos.
 * @param {Date | number | string | null | undefined} agora
 * @returns {number}
 */
export function instante(agora) {
  if (agora instanceof Date) {
    const t = agora.getTime();
    if (Number.isFinite(t)) return t;
  } else if (typeof agora === "number" && Number.isFinite(agora)) {
    return agora;
  } else if (typeof agora === "string") {
    const t = deIso(agora);
    if (t !== null) return t;
  }
  return Date.now();
}

/**
 * Texto ISO com fuso de Brasília para um instante (mesmo formato de modelo.iso no coletor).
 * @param {Date | number | string | null | undefined} [quando]
 * @returns {string}
 */
export function paraIso(quando) {
  const t = instante(quando);
  const d = new Date(Math.floor(t / 1000) * 1000 + DESLOCAMENTO_BRT_MIN * 60000);
  const p = (n, casas = 2) => String(n).padStart(casas, "0");
  return (
    `${p(d.getUTCFullYear(), 4)}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}` +
    `T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}-03:00`
  );
}

/**
 * Número do dia (contado em Brasília) de um instante. A diferença entre dois valores é a distância em
 * dias de calendário, usada nos rótulos "hoje", "amanhã" e "em N dias".
 * @param {number} t
 * @returns {number}
 */
export function diaDeBrasilia(t) {
  return Math.floor((t + DESLOCAMENTO_BRT_MIN * 60000) / MS_DIA);
}

/** @param {unknown} v @returns {number | null} */
function numero(v) {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** Arredonda para inteiro com empate para o par, igual a round() do Python. */
export function arredondarMeioPar(x) {
  const piso = Math.floor(x);
  const resto = x - piso;
  let r;
  if (resto < 0.5) r = piso;
  else if (resto > 0.5) r = piso + 1;
  else r = piso % 2 === 0 ? piso : piso + 1;
  return r + 0; // evita -0
}

/**
 * Praças válidas do imóvel (objetos com n, data e lance_min).
 * @param {{pracas?: unknown} | null | undefined} imovel
 * @returns {Array<{n?: number, data?: string | null, lance_min?: number | null}>}
 */
export function pracasDe(imovel) {
  const lista = imovel && Array.isArray(imovel.pracas) ? imovel.pracas : [];
  return lista.filter((p) => p !== null && typeof p === "object");
}

function numeroDaPraca(p) {
  const n = numero(p.n);
  return n === null ? Number.MAX_SAFE_INTEGER : n;
}

/**
 * Próxima praça segundo a regra única do contrato:
 * 1. entre as praças com data >= agora, a de menor data;
 * 2. sem praça futura, a de menor n entre as praças sem data;
 * 3. todas com data e todas passadas: null (leilão encerrado).
 * Imóvel sem praças também devolve null (use pracasDe para diferenciar).
 * @returns {{n?: number, data?: string | null, lance_min?: number | null} | null}
 */
export function proximaPraca(imovel, agora) {
  const t = instante(agora);
  const pracas = pracasDe(imovel);

  let futura = null;
  let quandoFutura = Infinity;
  let semData = null;
  for (const p of pracas) {
    const quando = deIso(p.data);
    if (quando === null) {
      if (semData === null || numeroDaPraca(p) < numeroDaPraca(semData)) semData = p;
      continue;
    }
    if (quando < t) continue;
    if (quando < quandoFutura || (quando === quandoFutura && numeroDaPraca(p) < numeroDaPraca(futura))) {
      futura = p;
      quandoFutura = quando;
    }
  }
  return futura ?? semData;
}

/**
 * Lance mínimo vigente (regra 4 do contrato): o da próxima praça; se ela não tiver valor, o menor
 * lance conhecido entre as praças; se não houver praças, o lance_min do imóvel.
 * @returns {number | null}
 */
export function lanceVigente(imovel, agora) {
  const pracas = pracasDe(imovel);
  if (pracas.length === 0) return numero(imovel ? imovel.lance_min : null);

  const proxima = proximaPraca(imovel, agora);
  const daProxima = proxima ? numero(proxima.lance_min) : null;
  if (daProxima !== null) return daProxima;

  let menor = null;
  for (const p of pracas) {
    const v = numero(p.lance_min);
    if (v !== null && (menor === null || v < menor)) menor = v;
  }
  return menor;
}

/**
 * Deságio em relação à avaliação, em pontos percentuais inteiros (regra 5). Negativo quando o lance
 * está acima da avaliação. null quando falta lance ou avaliação.
 * @returns {number | null}
 */
export function desagioPct(imovel, agora) {
  const lance = lanceVigente(imovel, agora);
  const avaliacao = numero(imovel ? imovel.avaliacao : null);
  if (lance === null || avaliacao === null || !(avaliacao > 0)) return null;
  return arredondarMeioPar((1 - lance / avaliacao) * 100);
}

/**
 * Preço por hectare com o lance vigente (regra 6). null quando falta lance ou área.
 * @returns {number | null}
 */
export function precoHa(imovel, agora) {
  const lance = lanceVigente(imovel, agora);
  const area = numero(imovel ? imovel.area_ha : null);
  if (lance === null || area === null || !(area > 0)) return null;
  return lance / area;
}

/**
 * Situação do imóvel vista agora: o status publicado, exceto quando ele diz "aberto" mas todas as
 * praças já passaram (regra 3), caso em que vale "encerrado".
 * @returns {string}
 */
export function statusEfetivo(imovel, agora) {
  const publicado = imovel && typeof imovel.status === "string" && imovel.status ? imovel.status : "aberto";
  if (publicado !== "aberto") return publicado;
  if (pracasDe(imovel).length > 0 && proximaPraca(imovel, agora) === null) return "encerrado";
  return "aberto";
}

/**
 * Diz se o imóvel é um achado novo para quem usa o app.
 *
 * - Com `vistoAte` (ISO): é novo quando apareceu depois desse instante. O momento da primeira aparição
 *   vem de `opcoes.quandoNovo` (instante exato do histórico de mudanças, quando existir); sem ele, vale o
 *   fim do dia de `primeira_vez`, porque essa data não tem hora e assim um achado do mesmo dia não se perde.
 * - Sem `vistoAte`: é novo quando `primeira_vez` cai nos últimos `opcoes.janelaDias` dias (padrão 7).
 * - Sem `primeira_vez` e sem `quandoNovo`: false.
 * - Com `opcoes.baseEm` (meta.base_em, o instante da primeira coleta): o que veio com a base nunca é
 *   novo, e a base vale como "visto até" enquanto a pessoa não tiver uma marca mais recente.
 *
 * @param {{primeira_vez?: string | null}} imovel
 * @param {string | number | Date | null | undefined} vistoAte
 * @param {{quandoNovo?: string | number | null, agora?: Date | number | string, janelaDias?: number,
 *          baseEm?: string | null}} [opcoes]
 * @returns {boolean}
 */
export function ehNovo(imovel, vistoAte, opcoes = {}) {
  const exato =
    typeof opcoes.quandoNovo === "number" && Number.isFinite(opcoes.quandoNovo)
      ? opcoes.quandoNovo
      : deIso(opcoes.quandoNovo);
  const partes = partesIso(imovel ? imovel.primeira_vez : null);
  if (exato === null && partes === null) return false;

  let visto = null;
  if (vistoAte instanceof Date) visto = Number.isFinite(vistoAte.getTime()) ? vistoAte.getTime() : null;
  else if (typeof vistoAte === "number") visto = Number.isFinite(vistoAte) ? vistoAte : null;
  else visto = deIso(vistoAte);

  const inicioDoDia = partes ? Date.UTC(partes.ano, partes.mes - 1, partes.dia) - DESLOCAMENTO_BRT_MIN * 60000 : null;
  const base = deIso(opcoes.baseEm);
  if (base !== null) {
    const surgiu = exato !== null ? exato : partes.temHora ? partes.instante : inicioDoDia;
    if (surgiu <= base) return false;
    if (visto === null || visto < base) visto = base;
  }

  if (visto !== null) {
    if (exato !== null) return exato > visto;
    const fimDoDia = partes.temHora ? partes.instante : inicioDoDia + MS_DIA - 1;
    return fimDoDia > visto;
  }

  const t = instante(opcoes.agora);
  const janela = typeof opcoes.janelaDias === "number" && opcoes.janelaDias > 0 ? opcoes.janelaDias : 7;
  const primeira = exato !== null ? exato : partes.instante;
  const dias = diaDeBrasilia(t) - diaDeBrasilia(primeira);
  return dias >= 0 && dias < janela;
}

/**
 * Urgência do leilão para colorir a contagem regressiva.
 *
 * nivel:
 * - "encerrado": status diferente de aberto, ou todas as praças já passaram;
 * - "sem_data": aberto, mas sem data conhecida para a próxima praça (ou sem praças cadastradas);
 * - "hoje", "amanha": próxima praça hoje ou amanhã (dia de calendário em Brasília);
 * - "semana": em 2 a 7 dias;
 * - "normal": em mais de 7 dias.
 *
 * @returns {{nivel: "encerrado"|"sem_data"|"hoje"|"amanha"|"semana"|"normal", dias: number | null,
 *            status: string, praca: object | null}}
 */
export function urgencia(imovel, agora) {
  const t = instante(agora);
  const status = statusEfetivo(imovel, t);
  if (status !== "aberto") return { nivel: "encerrado", dias: null, status, praca: null };

  const praca = proximaPraca(imovel, t);
  const quando = praca ? deIso(praca.data) : null;
  if (quando === null) return { nivel: "sem_data", dias: null, status, praca };

  const dias = diaDeBrasilia(quando) - diaDeBrasilia(t);
  let nivel = "normal";
  if (dias <= 0) nivel = "hoje";
  else if (dias === 1) nivel = "amanha";
  else if (dias <= 7) nivel = "semana";
  return { nivel, dias, status, praca };
}

/**
 * Tudo o que as telas precisam saber do leilão de um imóvel neste instante, calculado de uma vez.
 * @returns {{praca: object | null, quando: number | null, lance: number | null, desagio: number | null,
 *            precoHa: number | null, status: string, urgencia: ReturnType<typeof urgencia>}}
 */
export function situacao(imovel, agora) {
  const t = instante(agora);
  const u = urgencia(imovel, t);
  const praca = u.status === "aberto" ? u.praca : proximaPraca(imovel, t);
  return {
    praca,
    quando: praca ? deIso(praca.data) : null,
    lance: lanceVigente(imovel, t),
    desagio: desagioPct(imovel, t),
    precoHa: precoHa(imovel, t),
    status: u.status,
    urgencia: u,
  };
}

/* ------------------------------------------------------------------ construção */

/**
 * Há casa, galpão ou outra construção? Regra 8 do contrato, a mesma do filtro `com_construcao`.
 * @param {{area_construida_m2?: number | null, tem_construcao?: boolean | null} | null | undefined} imovel
 * @returns {boolean | null} true: o anúncio informa construção (ou a área dela); false: o anúncio nega;
 *   null: o anúncio não diz
 */
export function temConstrucao(imovel) {
  if (!imovel) return null;
  const construida = numero(imovel.area_construida_m2);
  if ((construida !== null && construida > 0) || imovel.tem_construcao === true) return true;
  return imovel.tem_construcao === false ? false : null;
}

/* ------------------------------------------------------------------ data em outro anúncio */

/**
 * Data diferente em outro anúncio do mesmo imóvel, só enquanto ela interessa: ainda não passou e cai em
 * dia de calendário (Brasília) anterior ao da próxima praça do registro principal.
 * @returns {{data: string, fonte?: string, url?: string, lance_min?: number | null} | null} o próprio
 *   `data_divergente` do registro. O endereço ainda precisa passar por atributosLinkExterno.
 */
export function dataDivergente(imovel, agora) {
  const outra = imovel ? imovel.data_divergente : null;
  if (!outra || typeof outra !== "object") return null;
  const partes = partesIso(outra.data);
  if (partes === null) return null;
  const t = instante(agora);
  // Sem horário, a data vale até o fim do dia.
  const passou = partes.temHora ? partes.instante < t : diaDeBrasilia(partes.instante) < diaDeBrasilia(t);
  if (passou) return null;
  const praca = proximaPraca(imovel, t);
  const daPraca = praca ? deIso(praca.data) : null;
  if (daPraca === null || diaDeBrasilia(partes.instante) >= diaDeBrasilia(daPraca)) return null;
  return outra;
}

/**
 * A data mais próxima entre a próxima praça e a de outro anúncio, dizendo de onde ela vem.
 * @returns {{iso: string, quando: number, origem: "praca" | "divergente", praca: object | null,
 *            divergente: object | null} | null} null quando não há data futura conhecida
 */
export function proximaDataEfetiva(imovel, agora) {
  const t = instante(agora);
  const praca = proximaPraca(imovel, t);
  const divergente = dataDivergente(imovel, t);
  if (divergente) return { iso: divergente.data, quando: deIso(divergente.data), origem: "divergente", praca, divergente };
  const quando = praca ? deIso(praca.data) : null;
  if (quando === null) return null;
  return { iso: praca.data, quando, origem: "praca", praca, divergente: null };
}

/**
 * Prazo que vale para a contagem e para os avisos, em TODAS as telas (cartão, página do imóvel, Catálogo e
 * Novidades): a data mais próxima entre a do anúncio principal e a de outro anúncio do mesmo imóvel.
 * @param {object} imovel
 * @param {{status: string, quando: number | null, praca: object | null, urgencia: object}} sit situacao(imovel, agora)
 * @param {number | string} agora
 * @returns {{iso: string | null, quando: number | null, urgencia: object, divergente: object | null}}
 *   `divergente` é o `data_divergente` do registro quando a data mostrada vem de outro anúncio; senão, null
 */
export function prazoDe(imovel, sit, agora) {
  const doAnuncio = { iso: sit.quando === null ? null : sit.praca.data, quando: sit.quando, urgencia: sit.urgencia, divergente: null };
  if (sit.status !== "aberto") return doAnuncio;
  const efetiva = proximaDataEfetiva(imovel, agora);
  if (!efetiva || efetiva.origem !== "divergente") return doAnuncio;
  // Data sem horário vale até o fim do dia: a conta não pode dizer "encerrado" na manhã do leilão.
  const referencia = Math.min(instante(agora), efetiva.quando);
  return {
    iso: efetiva.iso,
    quando: efetiva.quando,
    urgencia: urgencia({ status: "aberto", pracas: [{ data: efetiva.iso }] }, referencia),
    divergente: efetiva.divergente,
  };
}

/**
 * Lance mínimo menor em outro anúncio do mesmo imóvel (campo opcional `lance_divergente`, vindo do coletor).
 * Só vale enquanto for menor que o lance vigente do anúncio principal e enquanto a data dele, se houver,
 * não tiver passado.
 * @returns {{lance_min: number, fonte: string, url: string, data: string | null} | null}
 *   o próprio objeto do registro. O endereço ainda precisa passar por atributosLinkExterno.
 */
export function lanceDivergente(imovel, agora) {
  const outro = imovel ? imovel.lance_divergente : null;
  if (!outro || typeof outro !== "object" || Array.isArray(outro)) return null;
  const valor = outro.lance_min;
  if (typeof valor !== "number" || !Number.isFinite(valor) || valor <= 0) return null;
  const t = instante(agora);
  if (outro.data !== null && outro.data !== undefined) {
    const partes = partesIso(outro.data);
    if (partes === null) return null;
    // Sem horário, a data vale até o fim do dia.
    const passou = partes.temHora ? partes.instante < t : diaDeBrasilia(partes.instante) < diaDeBrasilia(t);
    if (passou) return null;
  }
  const vigente = lanceVigente(imovel, t);
  if (typeof vigente !== "number" || !(valor < vigente)) return null;
  return outro;
}

/* ------------------------------------------------------------------ ramo da Justiça e tribunal */

export const RAMOS = ["estadual", "trabalho", "federal"];

const RAMO_POR_DIGITO = { 8: "estadual", 5: "trabalho", 4: "federal" };
const RE_CNJ = /(?:^|\D)\d{7}-?\d{2}\.?\d{4}\.?(\d)\.?(\d{2})\.?\d{4}(?!\d)/;

/** Ramo e tribunal escritos no número do processo (padrão CNJ: NNNNNNN-DD.AAAA.J.TR.OOOO). */
function doNumeroCnj(processo) {
  const m = typeof processo === "string" ? RE_CNJ.exec(processo) : null;
  if (!m) return { ramo: null, tribunal: null };
  const ramo = RAMO_POR_DIGITO[m[1]] ?? null;
  const regiao = Number(m[2]);
  let tribunal = null;
  if (ramo === "estadual" && regiao === 26) tribunal = "TJSP";
  else if (ramo === "trabalho" && regiao >= 1 && regiao <= 24) tribunal = `TRT${regiao}`;
  else if (ramo === "federal" && regiao >= 1 && regiao <= 6) tribunal = `TRF${regiao}`;
  return { ramo, tribunal };
}

/**
 * Ramo da Justiça que conduz o leilão judicial. Vale o campo `ramo`; sem ele, o número do processo.
 * @returns {"estadual" | "trabalho" | "federal" | null} null quando não é judicial ou não há indício
 */
export function ramoDe(imovel) {
  if (!imovel || imovel.modalidade !== "judicial") return null;
  if (RAMOS.includes(imovel.ramo)) return imovel.ramo;
  return doNumeroCnj(imovel.processo).ramo;
}

/**
 * Sigla do tribunal do leilão judicial, como no contrato: "TJSP", "TRT15", "TRF3".
 * @returns {string | null}
 */
export function tribunalDe(imovel) {
  if (!imovel || imovel.modalidade !== "judicial") return null;
  if (typeof imovel.tribunal === "string" && imovel.tribunal.trim()) return imovel.tribunal.trim().toUpperCase();
  return doNumeroCnj(imovel.processo).tribunal;
}

/**
 * Lê um número de processo no formato CNJ (NNNNNNN-DD.AAAA.J.TR.OOOO). Vinte dígitos seguidos também servem,
 * porque o teclado numérico do celular não tem traço: eles saem já com a pontuação. Os dígitos verificadores
 * (módulo 97, a mesma conta do coletor) pegam um algarismo trocado.
 * @param {unknown} texto
 * @returns {{valor: string, problema: "" | "formato" | "digito"}} valor "" quando está vazio ou não serve
 */
export function lerProcesso(texto) {
  const limpo = typeof texto === "string" ? texto.trim() : "";
  if (!limpo) return { valor: "", problema: "" };
  const m = /^(\d{7})-(\d{2})\.(\d{4})\.(\d)\.(\d{2})\.(\d{4})$/.exec(limpo) ?? /^(\d{7})(\d{2})(\d{4})(\d)(\d{2})(\d{4})$/.exec(limpo);
  if (!m) return { valor: "", problema: "formato" };
  const [, n, dd, ano, j, tr, origem] = m;
  const resto = [...`${n}${ano}${j}${tr}${origem}${dd}`].reduce((r, d) => (r * 10 + Number(d)) % 97, 0);
  return resto === 1 ? { valor: `${n}-${dd}.${ano}.${j}.${tr}.${origem}`, problema: "" } : { valor: "", problema: "digito" };
}

/**
 * O imóvel com o que se deduz do número de processo que a pessoa informou no pedido de análise
 * (`processo_informado` em dd_pedidos). Só vale para leilão judicial sem número no anúncio, e nunca troca o que
 * o anúncio diz: completa o ramo e o tribunal que faltam. `processo` continua vazio, porque o anúncio não o traz.
 * @param {object | null | undefined} imovel
 * @param {{processo_informado?: string} | null | undefined} pedido
 * @returns {object | null | undefined} o mesmo imóvel quando não há número informado que valha; senão, uma cópia
 *   com `processo_informado` e, se deduzidos dele, `ramo` e `tribunal`, com `ramo_informado: true`
 */
export function comProcessoInformado(imovel, pedido) {
  if (!imovel || imovel.modalidade !== "judicial") return imovel;
  if (typeof imovel.processo === "string" && imovel.processo.trim()) return imovel;
  const processo_informado = lerProcesso(pedido?.processo_informado).valor;
  if (!processo_informado) return imovel;
  const lido = doNumeroCnj(processo_informado);
  const doAnuncio = { ramo: ramoDe(imovel), tribunal: tribunalDe(imovel) };
  const ramo = doAnuncio.ramo ?? lido.ramo;
  const tribunal = doAnuncio.tribunal ?? (ramo === lido.ramo ? lido.tribunal : null);
  return { ...imovel, processo_informado, ramo, tribunal, ramo_informado: ramo !== doAnuncio.ramo || tribunal !== doAnuncio.tribunal };
}

/* ------------------------------------------------------------------ conferência na página oficial */

/** Situação do lote como o site do leiloeiro a mostra (mesma lista de garimpo.oficial.base.SITUACOES). */
export const SITUACOES_OFICIAIS = ["aberto", "em_breve", "encerrado", "arrematado", "sem_lance", "suspenso", "cancelado"];

/** Por que a página não foi lida (mesma lista de garimpo.oficial.aplicar.MOTIVOS). */
export const MOTIVOS_OFICIAIS = ["bloqueio", "robots", "nao_encontrada", "rede", "layout", "tempo"];

const STATUS_CORRIGIVEIS = ["aberto", "suspenso", "encerrado", "arrematado", "sem_lance", "cancelado"];

const textoLimpo = (v) => (typeof v === "string" ? v.trim() : "");
const valorPositivo = (v) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? v : null);
const ausente = (v) => v === null || v === undefined;

/** Um item de `oficial.corrigido`, ou null quando não dá para dizer com segurança o que mudou. */
function correcaoOficial(item) {
  if (item === null || typeof item !== "object" || Array.isArray(item)) return null;
  const { campo, de, para } = item;
  if (campo === "data") {
    const lida = (v) => (ausente(v) ? null : deIso(v) === null ? undefined : v.trim());
    const antes = lida(de);
    const depois = lida(para);
    if (antes === undefined || depois === undefined || (antes === null && depois === null)) return null;
    return { campo, de: antes, para: depois };
  }
  if (campo === "lance_min" || campo === "avaliacao") {
    const depois = valorPositivo(para);
    if (depois === null || (!ausente(de) && valorPositivo(de) === null)) return null;
    return { campo, de: ausente(de) ? null : de, para: depois };
  }
  if (campo === "status") {
    if (!STATUS_CORRIGIVEIS.includes(para)) return null;
    return { campo, de: textoLimpo(de) || null, para };
  }
  return null;
}

/**
 * Bloco `oficial` do registro: o que o coletor leu na página do lote, no site do leiloeiro. O bloco é opcional.
 *
 * Bloco malformado vira null, e o registro continua valendo sem ele. Vale o mesmo para o que muda o sentido
 * da conferência (`metodo`, `corrigido` e `avisos`): com um deles ilegível o bloco inteiro é descartado, porque
 * sem ele a tela afirmaria que tudo confere. O que só acrescenta (situação, modalidade, compra imediata,
 * rótulos e notas) some sozinho quando vem errado.
 *
 * `avisos` põem a leitura em dúvida (a tela deixa de afirmar que tudo confere); `notas` só informam
 * (documento que pede cadastro no site, lance dado em outro sistema).
 *
 * @param {unknown} bruto imovel.oficial
 * @returns {{em: string, site: string, lido: boolean, motivo?: string, metodo?: "presenca", confere?: true,
 *   situacao?: string, situacao_texto?: string, modalidade?: string, compre_ja?: number,
 *   corrigido?: {campo: "data" | "lance_min" | "avaliacao" | "status", de: string | number | null, para: string | number | null}[],
 *   rotulos?: string[], avisos?: string[], notas?: string[]} | null}
 */
export function normalizarOficial(bruto) {
  if (bruto === null || typeof bruto !== "object" || Array.isArray(bruto)) return null;
  if (typeof bruto.lido !== "boolean" || deIso(bruto.em) === null) return null;
  const base = { em: bruto.em.trim(), site: textoLimpo(bruto.site), lido: bruto.lido };

  if (!bruto.lido) return { ...base, motivo: MOTIVOS_OFICIAIS.includes(bruto.motivo) ? bruto.motivo : "" };

  if (!ausente(bruto.metodo)) {
    if (bruto.metodo !== "presenca") return null;
    return bruto.confere === true ? { ...base, metodo: "presenca", confere: true } : { ...base, metodo: "presenca" };
  }

  const lista = (v) => (ausente(v) ? [] : Array.isArray(v) ? v : null);
  const corrigidos = lista(bruto.corrigido);
  const avisos = lista(bruto.avisos);
  if (corrigidos === null || avisos === null || avisos.some((a) => typeof a !== "string")) return null;
  const corrigido = corrigidos.map(correcaoOficial);
  if (corrigido.includes(null)) return null;

  const bloco = { ...base };
  if (SITUACOES_OFICIAIS.includes(bruto.situacao)) bloco.situacao = bruto.situacao;
  if (textoLimpo(bruto.situacao_texto)) bloco.situacao_texto = textoLimpo(bruto.situacao_texto);
  if (textoLimpo(bruto.modalidade)) bloco.modalidade = textoLimpo(bruto.modalidade);
  if (valorPositivo(bruto.compre_ja) !== null) bloco.compre_ja = bruto.compre_ja;
  if (corrigido.length) bloco.corrigido = corrigido;
  if (Array.isArray(bruto.rotulos) && bruto.rotulos.length && bruto.rotulos.every((r) => typeof r === "string")) {
    bloco.rotulos = bruto.rotulos.map((r) => r.trim());
  }
  const comTexto = avisos.map((a) => a.trim()).filter(Boolean);
  if (comTexto.length) bloco.avisos = comTexto;
  const notas = (Array.isArray(bruto.notas) ? bruto.notas : [])
    .filter((n) => typeof n === "string")
    .map((n) => n.trim())
    .filter((n) => n && !comTexto.includes(n));
  if (notas.length) bloco.notas = notas.slice(0, 3);
  return bloco;
}

/* ------------------------------------------------------------------ origem de um sinal */

/**
 * De onde veio um ponto de atenção: trecho do anúncio, campo da fonte ou conta feita na coleta.
 * @returns {string} "" quando a coleta não registrou a origem
 */
export function trechoDoSinal(imovel, sinal) {
  const trechos = imovel ? imovel.sinais_trechos : null;
  const trecho = trechos && typeof trechos === "object" ? trechos[sinal] : null;
  return typeof trecho === "string" ? trecho.trim() : "";
}
