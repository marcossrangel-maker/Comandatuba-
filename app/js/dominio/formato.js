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
 * Preço por hectare, compacto: "R$ 62 mil/ha".
 * @param {number | null | undefined} valor
 * @returns {string}
 */
export function precoPorHa(valor) {
  if (!finito(valor)) return "";
  return `${moedaCompacta(valor)}/ha`;
}

/**
 * Deságio como desconto: 50 vira "-50%"; -10 (lance acima da avaliação) vira "+10%".
 * @param {number | null | undefined} desagio
 * @returns {string}
 */
export function percentualDesagio(desagio) {
  if (!finito(desagio)) return "";
  const inteiro = Math.round(desagio);
  if (inteiro === 0) return "0%";
  return inteiro > 0 ? `-${inteiro}%` : `+${Math.abs(inteiro)}%`;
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
 * Data e hora breves para "Atualizado em 29/12 às 07h".
 * @param {string | null | undefined} iso
 * @returns {string}
 */
export function dataHoraBreve(iso) {
  const p = partesLocais(iso);
  if (!p) return "";
  const dois = (n) => String(n).padStart(2, "0");
  let texto = `${dois(p.dia)}/${dois(p.mes)}`;
  if (p.temHora) texto += ` às ${dois(p.hora)}h${p.minuto === 0 ? "" : dois(p.minuto)}`;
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
  penhoras_multiplas: {
    rotulo: "Várias penhoras",
    curto: "Várias penhoras",
    explicacao: "Há menção a mais de uma penhora sobre o imóvel.",
  },
  recurso_pendente: {
    rotulo: "Recurso pendente",
    curto: "Recurso pendente",
    explicacao: "Há menção a recurso, embargos ou agravo ainda sem decisão.",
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
  aprovado: "Aprovado",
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
