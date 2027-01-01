/**
 * Formatação de valores e rótulos em português, do ponto de vista de quem usa o app.
 *
 * Regras gerais:
 * - Dado ausente vira texto vazio (""), nunca "não informado": quem chama decide o que mostrar.
 * - Datas e horas aparecem no horário de Brasília, como vieram do coletor.
 * - Os textos usam espaço comum; onde a quebra de linha atrapalha, o CSS usa white-space: nowrap.
 */
import { partesIso, deIso, instante, diaDeBrasilia } from "./imovel.js";

const DIAS_CURTOS = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const DIAS_LONGOS = [
  "domingo",
  "segunda-feira",
  "terça-feira",
  "quarta-feira",
  "quinta-feira",
  "sexta-feira",
  "sábado",
];
const MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const MESES_LONGOS = [
  "janeiro",
  "fevereiro",
  "março",
  "abril",
  "maio",
  "junho",
  "julho",
  "agosto",
  "setembro",
  "outubro",
  "novembro",
  "dezembro",
];

function finito(v) {
  return typeof v === "number" && Number.isFinite(v);
}

/**
 * Número no padrão brasileiro: ponto nos milhares e vírgula nos decimais.
 * @param {number} valor
 * @param {number} [casas]
 * @returns {string}
 */
export function numero(valor, casas = 0) {
  if (!finito(valor)) return "";
  const fixo = Math.abs(valor).toFixed(casas);
  const [inteiro, fracao] = fixo.split(".");
  const comPontos = inteiro.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const negativo = valor < 0 && Number(fixo) !== 0;
  return (negativo ? "-" : "") + comPontos + (fracao ? "," + fracao : "");
}

/** Como numero(), mas sem zeros sobrando depois da vírgula ("1,50" vira "1,5"; "2,0" vira "2"). */
function enxuto(valor, casas) {
  const texto = numero(valor, casas);
  return texto.includes(",") ? texto.replace(/0+$/, "").replace(/,$/, "") : texto;
}

function moedaCompacta(valor) {
  const a = Math.abs(valor);
  const sinal = valor < 0 ? "-" : "";
  if (a < 1000) return `${sinal}R$ ${numero(a, 0)}`;
  if (a < 999500) {
    const mil = a / 1000;
    return `${sinal}R$ ${enxuto(mil, mil < 100 ? 1 : 0)} mil`;
  }
  if (a < 999500000) {
    const mi = a / 1e6;
    return `${sinal}R$ ${enxuto(mi, mi < 10 ? 2 : mi < 100 ? 1 : 0)} mi`;
  }
  const bi = a / 1e9;
  return `${sinal}R$ ${enxuto(bi, bi < 10 ? 2 : 1)} bi`;
}

/**
 * Valor em reais. Completo: "R$ 750.000,00". Compacto (cartões): "R$ 750 mil", "R$ 1,5 mi".
 * @param {number | null | undefined} valor
 * @param {{compacto?: boolean}} [opcoes]
 * @returns {string} "" quando não há valor
 */
export function moeda(valor, opcoes = {}) {
  if (!finito(valor)) return "";
  if (opcoes.compacto) return moedaCompacta(valor);
  const sinal = valor < 0 && Number(Math.abs(valor).toFixed(2)) !== 0 ? "-" : "";
  return `${sinal}R$ ${numero(Math.abs(valor), 2)}`;
}

/** Texto com valores em reais que não se partem entre "R$" e o número no fim da linha. Só para desenhar. */
export function juntarValores(texto) {
  return typeof texto === "string" ? texto.replace(/R\$ (?=\d)/g, "R$\u00a0") : "";
}

/**
 * Área em hectares: "12,1 ha", "242 ha". Abaixo de 1 ha mostra em metros quadrados: "5.000 m²".
 * @param {number | null | undefined} ha
 * @returns {string}
 */
export function area(ha) {
  if (!finito(ha) || !(ha > 0)) return "";
  if (ha < 1) return `${numero(Math.round(ha * 10000), 0)} m²`;
  if (ha < 100) return `${enxuto(ha, 1)} ha`;
  return `${numero(ha, 0)} ha`;
}

/**
 * Área construída: "180 m²".
 * @param {number | null | undefined} m2
 * @returns {string}
 */
export function areaConstruida(m2) {
  if (!finito(m2) || !(m2 > 0)) return "";
  return `${numero(Math.round(m2), 0)} m²`;
}

/**
 * Preço por área na unidade que ajuda a comparar: por metro quadrado quando a área é menor que 1 hectare,
 * por hectare nos demais casos.
 * @param {number | null | undefined} valor em reais
 * @param {number | null | undefined} areaHa
 * @returns {{valor: number, unidade: "m2" | "ha", preco: string, rotulo: string, texto: string, curto: string} | null}
 *   preco: "R$ 160,59"; rotulo: "Preço por m²"; texto: "R$ 160,59 por m²"; curto: "R$ 160,59/m²".
 *   null quando falta valor ou área
 */
export function precoPorArea(valor, areaHa) {
  if (!finito(valor) || valor < 0 || !finito(areaHa) || !(areaHa > 0)) return null;
  const emMetros = areaHa < 1;
  const v = emMetros ? valor / (areaHa * 10000) : valor / areaHa;
  const preco = `R$ ${numero(v, v < 1000 ? 2 : 0)}`;
  return {
    valor: v,
    unidade: emMetros ? "m2" : "ha",
    preco,
    rotulo: emMetros ? "Preço por m²" : "Preço por hectare",
    texto: `${preco} por ${emMetros ? "m²" : "hectare"}`,
    curto: `${preco}/${emMetros ? "m²" : "ha"}`,
  };
}

/** Nota de 0 a 100 com a escala junto: "Nota 88 de 100". "" quando não há nota. */
export function rotuloNota(nota) {
  return finito(nota) ? `Nota ${Math.round(nota)} de 100` : "";
}

/** Primeira letra maiúscula, para começar uma linha com um rótulo minúsculo. */
export function maiuscula(texto) {
  return texto ? texto[0].toUpperCase() + texto.slice(1) : "";
}

/** Partes de data e hora no horário de Brasília, como o anúncio informou. */
function partesLocais(iso) {
  const p = partesIso(iso);
  if (!p) return null;
  if (p.temHora && p.deslocamentoMin === 0) {
    // Texto em UTC ("Z"): converte para Brasília antes de mostrar.
    const d = new Date(p.instante - 180 * 60000);
    return {
      ano: d.getUTCFullYear(),
      mes: d.getUTCMonth() + 1,
      dia: d.getUTCDate(),
      hora: d.getUTCHours(),
      minuto: d.getUTCMinutes(),
      temHora: true,
      diaSemana: d.getUTCDay(),
    };
  }
  return {
    ano: p.ano,
    mes: p.mes,
    dia: p.dia,
    hora: p.hora,
    minuto: p.minuto,
    temHora: p.temHora,
    diaSemana: new Date(Date.UTC(p.ano, p.mes - 1, p.dia)).getUTCDay(),
  };
}

function horaTexto(p) {
  const h = String(p.hora);
  return p.minuto === 0 ? `${h}h` : `${h}h${String(p.minuto).padStart(2, "0")}`;
}

/**
 * Data curta para cartões: "seg, 15 jan · 14h" (ou "seg, 15 jan" quando não há hora).
 * @param {string | null | undefined} iso
 * @param {{comAno?: boolean}} [opcoes]
 * @returns {string}
 */
export function dataCurta(iso, opcoes = {}) {
  const p = partesLocais(iso);
  if (!p) return "";
  let texto = `${DIAS_CURTOS[p.diaSemana]}, ${p.dia} ${MESES_CURTOS[p.mes - 1]}`;
  if (opcoes.comAno) texto += ` ${p.ano}`;
  if (p.temHora) texto += ` · ${horaTexto(p)}`;
  return texto;
}

/**
 * Data por extenso: "sexta-feira, 15 de janeiro de 2027, às 14h".
 * @param {string | null | undefined} iso
 * @returns {string}
 */
export function dataLonga(iso) {
  const p = partesLocais(iso);
  if (!p) return "";
  let texto = `${DIAS_LONGOS[p.diaSemana]}, ${p.dia} de ${MESES_LONGOS[p.mes - 1]} de ${p.ano}`;
  if (p.temHora) texto += `, às ${horaTexto(p)}`;
  return texto;
}

/**
 * Data e hora breves, como se fala, sem zero à esquerda na hora: "29/12 às 7h", "30/12 às 8h30".
 * @param {string | null | undefined} iso
 * @returns {string}
 */
export function dataHoraBreve(iso) {
  const p = partesLocais(iso);
  if (!p) return "";
  const dois = (n) => String(n).padStart(2, "0");
  let texto = `${dois(p.dia)}/${dois(p.mes)}`;
  if (p.temHora) texto += ` às ${p.hora}h${p.minuto === 0 ? "" : dois(p.minuto)}`;
  return texto;
}

/**
 * Data simples: "15/01/2027".
 * @param {string | null | undefined} iso
 * @returns {string}
 */
export function dataNumerica(iso) {
  const p = partesLocais(iso);
  if (!p) return "";
  const dois = (n) => String(n).padStart(2, "0");
  return `${dois(p.dia)}/${dois(p.mes)}/${p.ano}`;
}

/**
 * Contagem regressiva em palavras: "hoje", "amanhã", "em 5 dias" ou "encerrado" (data já passou).
 * Conta dias de calendário em Brasília.
 * @param {string | null | undefined} iso
 * @param {Date | number | string} [agora]
 * @returns {string} "" quando a data é ausente ou ilegível
 */
export function contagem(iso, agora) {
  const quando = deIso(iso);
  if (quando === null) return "";
  const t = instante(agora);
  if (quando < t) return "encerrado";
  const dias = diaDeBrasilia(quando) - diaDeBrasilia(t);
  if (dias <= 0) return "hoje";
  if (dias === 1) return "amanhã";
  return `em ${dias} dias`;
}

/**
 * Distância em linha reta da Praça da Sé até a sede do município: "49 km de São Paulo".
 * Abaixo de 5 km só existe a própria capital (a sede de São Paulo fica a 2 km do marco zero).
 * @param {number | null | undefined} km
 * @returns {string}
 */
export function distancia(km) {
  if (!finito(km) || km < 0) return "";
  if (km < 5) return "na capital";
  return `${numero(Math.round(km), 0)} km de São Paulo`;
}

/** Remove acentos e passa para minúsculas (mesma comparação usada nos filtros de texto). */
export function semAcento(texto) {
  return String(texto ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

/* ------------------------------------------------------------------ pendências "a confirmar" */

const RE_MARCADOR = /\[\s*(?:a\s+)?(?:verificar|confirmar)\s*(?::\s*|(?=\]))/gi;

/**
 * Separa o texto comum das pendências marcadas com "[VERIFICAR: ...]" ou "[CONFIRMAR: ...]".
 * @param {unknown} texto
 * @returns {{texto: string, marcado: boolean}[]} trechos na ordem, já sem colchetes nem marcador
 */
function trechosMarcados(texto) {
  if (typeof texto !== "string") return [];
  const partes = [];
  let resto = 0;
  let m;
  RE_MARCADOR.lastIndex = 0;
  while ((m = RE_MARCADOR.exec(texto)) !== null) {
    partes.push({ texto: texto.slice(resto, m.index), marcado: false });
    // Acha o colchete que fecha, contando os que se abrem dentro da frase.
    let nivel = 1;
    let fim = RE_MARCADOR.lastIndex;
    for (; fim < texto.length; fim += 1) {
      if (texto[fim] === "[") nivel += 1;
      else if (texto[fim] === "]" && --nivel === 0) break;
    }
    partes.push({ texto: texto.slice(RE_MARCADOR.lastIndex, fim), marcado: true });
    resto = Math.min(fim + 1, texto.length);
    RE_MARCADOR.lastIndex = resto;
  }
  partes.push({ texto: texto.slice(resto), marcado: false });
  return partes.filter((p) => p.texto.trim());
}

const arrumarEspacos = (texto) => texto.replace(/\s+/g, " ").replace(/\s+([.,;:!?])/g, "$1").trim();

/**
 * Frase limpa de uma pendência: tira os marcadores "[VERIFICAR: ...]" e "[CONFIRMAR: ...]" e mantém o
 * conteúdo. "[VERIFICAR: alíquota do município]" vira "Alíquota do município".
 * @param {unknown} texto
 * @returns {string} "" quando não há texto
 */
export function textoConfirmar(texto) {
  let saida = "";
  for (const parte of trechosMarcados(texto)) {
    const comecaFrase = !saida.trim() || /[.!?]\s*$/.test(saida);
    saida += parte.marcado && comecaFrase ? maiuscula(parte.texto.trimStart()) : parte.texto;
  }
  return arrumarEspacos(saida);
}

/**
 * Separa uma nota que mistura texto comum e pendências marcadas (catálogo antigo).
 * @param {unknown} texto
 * @returns {{texto: string, confirmar: string[]}} texto sem as pendências; pendências em frases limpas
 */
export function separarConfirmar(texto) {
  const partes = trechosMarcados(texto);
  return {
    texto: arrumarEspacos(partes.filter((p) => !p.marcado).map((p) => p.texto).join(" ")),
    confirmar: partes.filter((p) => p.marcado).map((p) => maiuscula(arrumarEspacos(p.texto))),
  };
}

/** De onde veio a Justiça mostrada, quando foi do número que a pessoa informou no pedido de análise. */
export const ORIGEM_INFORMADA = "Pelo número de processo que você informou, não pelo anúncio.";

/**
 * Separa os endereços que vêm no meio de uma frase, para a tela mostrar um link curto no lugar de cada um.
 * A pontuação que fecha a frase não faz parte do endereço.
 * @param {unknown} texto
 * @returns {{texto: string, url: string}[]} trechos na ordem; `url` só nos que são endereço
 */
export function separarEnderecos(texto) {
  if (typeof texto !== "string") return [];
  const partes = [];
  let resto = 0;
  for (const m of texto.matchAll(/https?:\/\/[^\s<>"]+/gi)) {
    let url = m[0].replace(/[.,;:!?]+$/, "");
    while (url.endsWith(")") && !url.includes("(")) url = url.slice(0, -1).replace(/[.,;:!?]+$/, "");
    partes.push({ texto: texto.slice(resto, m.index), url: "" }, { texto: url, url });
    resto = m.index + url.length;
  }
  partes.push({ texto: texto.slice(resto), url: "" });
  return partes.filter((p) => p.texto);
}

/* ------------------------------------------------------------------ rótulos */

export const TIPOS = ["fazenda", "sitio", "chacara", "haras", "gleba", "area_rural", "terreno"];

const TIPO_INFO = {
  fazenda: { rotulo: "Fazenda", plural: "Fazendas", icone: "trator" },
  sitio: { rotulo: "Sítio", plural: "Sítios", icone: "cerca" },
  chacara: { rotulo: "Chácara", plural: "Chácaras", icone: "arvore" },
  haras: { rotulo: "Haras", plural: "Haras", icone: "cavalo" },
  gleba: { rotulo: "Gleba", plural: "Glebas", icone: "gleba" },
  area_rural: { rotulo: "Área rural", plural: "Áreas rurais", icone: "gleba" },
  terreno: { rotulo: "Terreno", plural: "Terrenos", icone: "regua" },
};

/** @returns {string} "Sítio", "Fazenda"... ("Imóvel rural" para tipo desconhecido) */
export function rotuloTipo(tipo) {
  return TIPO_INFO[tipo]?.rotulo ?? "Imóvel rural";
}

/** @returns {string} */
export function rotuloTipoPlural(tipo) {
  return TIPO_INFO[tipo]?.plural ?? "Imóveis rurais";
}

/** Nome do ícone (ui/icones.js) que representa o tipo. */
export function iconeDoTipo(tipo) {
  return TIPO_INFO[tipo]?.icone ?? "casa-campo";
}

export const MODALIDADES = ["judicial", "extrajudicial", "venda_direta", "licitacao", "outro"];

const MODALIDADE_INFO = {
  judicial: { rotulo: "Leilão judicial", curto: "judicial" },
  extrajudicial: { rotulo: "Leilão extrajudicial", curto: "extrajudicial" },
  venda_direta: { rotulo: "Venda direta", curto: "venda direta" },
  licitacao: { rotulo: "Licitação", curto: "licitação" },
  outro: { rotulo: "Outra modalidade", curto: "outra modalidade" },
};

/**
 * @param {string} modalidade
 * @param {{curto?: boolean}} [opcoes] curto: em minúsculas, para a linha de dados do cartão
 * @returns {string}
 */
export function rotuloModalidade(modalidade, opcoes = {}) {
  const info = MODALIDADE_INFO[modalidade] ?? MODALIDADE_INFO.outro;
  return opcoes.curto ? info.curto : info.rotulo;
}

const STATUS_ROTULO = {
  aberto: "Aberto",
  suspenso: "Suspenso",
  encerrado: "Encerrado",
  arrematado: "Arrematado",
  sem_lance: "Sem lance",
  cancelado: "Cancelado",
  removido: "Removido",
};

/** @returns {string} */
export function rotuloStatus(status) {
  return STATUS_ROTULO[status] ?? "Situação desconhecida";
}

/**
 * "1ª praça", "2ª praça"; n = 0 é o encerramento único de uma venda online.
 * @param {number | null | undefined} n
 * @returns {string}
 */
export function rotuloPraca(n) {
  if (!finito(n) || n < 0) return "";
  if (n === 0) return "Praça única";
  return `${Math.round(n)}ª praça`;
}

/**
 * Nome do evento de um imóvel. Venda direta não tem praça: "Venda direta". Nas demais modalidades vale o
 * número da praça ("2ª praça") e, sem ele, "Licitação" ou "Leilão".
 * @param {{modalidade?: string} | null | undefined} imovel
 * @param {{n?: number | null} | null | undefined} [praca] normalmente a próxima praça
 * @returns {string}
 */
export function rotuloDoEvento(imovel, praca) {
  const modalidade = imovel ? imovel.modalidade : null;
  if (modalidade === "venda_direta") return "Venda direta";
  return rotuloPraca(praca ? praca.n : null) || (modalidade === "licitacao" ? "Licitação" : "Leilão");
}

/**
 * Como o app chama o teto que a pessoa se impõe: na venda direta não há lance, há proposta.
 * @param {{modalidade?: string} | string | null | undefined} imovelOuModalidade
 * @returns {{rotulo: string, nome: string}} "Meu lance máximo" e "lance máximo"; na venda direta, "Meu valor máximo" e "valor máximo"
 */
export function nomeDoLimite(imovelOuModalidade) {
  const modalidade = typeof imovelOuModalidade === "string" ? imovelOuModalidade : imovelOuModalidade?.modalidade;
  return modalidade === "venda_direta" ? { rotulo: "Meu valor máximo", nome: "valor máximo" } : { rotulo: "Meu lance máximo", nome: "lance máximo" };
}

/**
 * O que a data do evento significa: na venda direta é um prazo informado no anúncio, não um leilão marcado.
 * @returns {string} "Prazo informado no anúncio", "Data da licitação" ou "Data do leilão"
 */
export function rotuloDaData(imovel) {
  if (imovel?.modalidade === "venda_direta") return "Prazo informado no anúncio";
  return imovel?.modalidade === "licitacao" ? "Data da licitação" : "Data do leilão";
}

const RAMO_ROTULO = { estadual: "Justiça Estadual", trabalho: "Justiça do Trabalho", federal: "Justiça Federal" };

/** @returns {string} "Justiça do Trabalho"... ("" quando o ramo não é conhecido) */
export function rotuloRamo(ramo) {
  return RAMO_ROTULO[ramo] ?? "";
}

/**
 * Sigla legível de um tribunal: "TRT15" vira "TRT-15"; "TJSP" fica como está.
 * @param {string | null | undefined} sigla
 * @param {{extenso?: boolean}} [opcoes] extenso: "Tribunal Regional do Trabalho da 15ª Região"
 * @returns {string} "" quando não há tribunal
 */
export function rotuloTribunal(sigla, opcoes = {}) {
  if (typeof sigla !== "string" || !sigla.trim()) return "";
  const limpa = sigla.trim().toUpperCase();
  const regional = /^(TRT|TRF)-?(\d{1,2})$/.exec(limpa);
  if (regional) {
    const regiao = Number(regional[2]);
    if (!opcoes.extenso) return `${regional[1]}-${regiao}`;
    return `Tribunal Regional ${regional[1] === "TRT" ? "do Trabalho" : "Federal"} da ${regiao}ª Região`;
  }
  return opcoes.extenso && limpa === "TJSP" ? "Tribunal de Justiça do Estado de São Paulo" : limpa;
}

/**
 * Sinais rápidos de atenção, na ordem de modelo.SINAIS (que é a ordem de prioridade nos cartões).
 * rotulo: nome completo; curto: cabe em um chip; explicacao: uma linha, sem citar lei.
 */
export const SINAIS_INFO = {
  fracao_ideal: {
    rotulo: "Fração ideal",
    curto: "Fração ideal",
    explicacao: "O leilão é de uma parte do imóvel, não do imóvel inteiro.",
  },
  direitos_possessorios: {
    rotulo: "Direitos de posse",
    curto: "Só a posse",
    explicacao: "O que se vende é a posse ou direitos sobre o imóvel, não a propriedade registrada.",
  },
  nua_propriedade: {
    rotulo: "Nua-propriedade",
    curto: "Nua-propriedade",
    explicacao: "Há usufruto em favor de outra pessoa, que mantém o direito de usar o imóvel.",
  },
  maior_area: {
    rotulo: "Parte de área maior",
    curto: "Em área maior",
    explicacao: "O lote é parte de uma área maior e pode ainda não ter matrícula só dele.",
  },
  ocupado: {
    rotulo: "Ocupado",
    curto: "Ocupado",
    explicacao: "O anúncio informa que há alguém ocupando o imóvel.",
  },
  arrendamento: {
    rotulo: "Arrendamento ou parceria",
    curto: "Arrendado",
    explicacao: "O anúncio menciona arrendamento ou parceria rural na área.",
  },
  area_abaixo_fmp: {
    rotulo: "Área abaixo da fração mínima",
    curto: "Área pequena",
    explicacao: "A área é menor que a fração mínima de parcelamento do município.",
  },
  sem_matricula: {
    rotulo: "Sem matrícula informada",
    curto: "Sem matrícula",
    explicacao: "O anúncio não informa o número da matrícula do imóvel.",
  },
  debitos_arrematante: {
    rotulo: "Débitos por conta do comprador",
    curto: "Débitos a assumir",
    explicacao: "O edital atribui débitos do imóvel a quem arrematar.",
  },
  passivo_ambiental: {
    rotulo: "Passivo ambiental",
    curto: "Passivo ambiental",
    explicacao: "Há menção a embargo, autuação ambiental ou irregularidade em APP ou reserva legal.",
  },
  sem_georreferenciamento: {
    rotulo: "Sem georreferenciamento",
    curto: "Sem georref.",
    explicacao: "O anúncio não indica georreferenciamento do imóvel.",
  },
  indisponibilidade: {
    rotulo: "Indisponibilidade de bens (bloqueio)",
    curto: "Bem bloqueado",
    explicacao: "O anúncio menciona ordem que impede o dono de vender ou transferir o imóvel.",
  },
  penhoras_multiplas: {
    rotulo: "Várias penhoras",
    curto: "Várias penhoras",
    explicacao: "Há menção a mais de uma penhora, a hipoteca ou a outros credores do imóvel.",
  },
  recurso_pendente: {
    rotulo: "Recurso ou ação pendente",
    curto: "Ação pendente",
    explicacao: "Há menção a recurso, embargos ou ação judicial ainda sem decisão.",
  },
  preco_vil_risco: {
    rotulo: "Lance muito abaixo da avaliação",
    curto: "Lance muito baixo",
    explicacao: "Leilão judicial com lance mínimo abaixo de metade da avaliação; a venda pode ser contestada.",
  },
  condominio_rural: {
    rotulo: "Loteamento de chácaras",
    curto: "Loteamento",
    explicacao: "Lote em condomínio ou loteamento de chácaras; vale conferir se o parcelamento é regular.",
  },
};

export const SINAIS = Object.keys(SINAIS_INFO);

/**
 * @param {string} sinal
 * @returns {{rotulo: string, curto: string, explicacao: string}}
 */
export function rotuloSinal(sinal) {
  return (
    SINAIS_INFO[sinal] ?? {
      rotulo: "Ponto de atenção",
      curto: "Atenção",
      explicacao: "O anúncio tem um ponto de atenção que este app ainda não sabe explicar.",
    }
  );
}

/** Sinais do imóvel na ordem de prioridade (a de modelo.SINAIS); desconhecidos vão para o fim. */
export function sinaisOrdenados(sinais) {
  if (!Array.isArray(sinais)) return [];
  const posicao = (s) => {
    const i = SINAIS.indexOf(s);
    return i < 0 ? SINAIS.length : i;
  };
  return sinais.filter((s) => typeof s === "string" && s).sort((a, b) => posicao(a) - posicao(b));
}

export const ORDENACOES = [
  { id: "relevancia", rotulo: "Mais relevantes", curto: "Relevância" },
  { id: "data", rotulo: "Leilão mais próximo", curto: "Data" },
  { id: "preco_asc", rotulo: "Menor preço", curto: "Menor preço" },
  { id: "preco_desc", rotulo: "Maior preço", curto: "Maior preço" },
  { id: "preco_ha", rotulo: "Menor preço por hectare", curto: "Preço por ha" },
  { id: "desagio", rotulo: "Maior desconto sobre a avaliação", curto: "Desconto" },
  { id: "novos", rotulo: "Encontrados mais recentemente", curto: "Recentes" },
  { id: "distancia", rotulo: "Mais perto de São Paulo", curto: "Distância" },
];

/**
 * @param {string} id
 * @param {{curto?: boolean}} [opcoes]
 * @returns {string}
 */
export function rotuloOrdenacao(id, opcoes = {}) {
  const o = ORDENACOES.find((x) => x.id === id) ?? ORDENACOES[0];
  return opcoes.curto ? o.curto : o.rotulo;
}

export const ETAPAS = ["interesse", "analise", "aprovado", "lance_dado", "arrematado", "descartado"];

const ETAPA_ROTULO = {
  interesse: "Interesse",
  analise: "Em análise",
  aprovado: "Aprovado para lance",
  lance_dado: "Lance dado",
  arrematado: "Arrematado",
  descartado: "Descartado",
};

/** @returns {string} */
export function rotuloEtapa(etapa) {
  return ETAPA_ROTULO[etapa] ?? "Interesse";
}

/**
 * Título curto do cartão: "Sítio em Atibaia". Sem município, usa o título do anúncio.
 * @param {{tipo?: string, municipio?: string | null, titulo?: string}} imovel
 * @returns {string}
 */
export function tituloCurto(imovel) {
  if (!imovel) return "";
  const tipo = rotuloTipo(imovel.tipo);
  if (typeof imovel.municipio === "string" && imovel.municipio.trim()) return `${tipo} em ${imovel.municipio.trim()}`;
  const titulo = typeof imovel.titulo === "string" ? imovel.titulo.trim() : "";
  return titulo || tipo;
}

/**
 * Plural simples para contagens: plural(1, "imóvel", "imóveis") devolve "1 imóvel".
 * @param {number} n
 * @param {string} singular
 * @param {string} pluralTexto
 * @returns {string}
 */
export function plural(n, singular, pluralTexto) {
  return `${numero(n, 0)} ${n === 1 ? singular : pluralTexto}`;
}
