/**
 * Cálculos e textos da tela de detalhe: funções puras, sem DOM, testadas em tests/unidade/detalhe.test.mjs.
 * Dado ausente vira "" ou null: quem desenha decide o que dizer.
 */
import { deIso, instante, partesIso, situacao, pracasDe } from "../../dominio/imovel.js";
import {
  dataCurta,
  dataLonga,
  dataNumerica,
  moeda,
  numero,
  rotuloModalidade,
  rotuloPraca,
  rotuloStatus,
  tituloCurto,
} from "../../dominio/formato.js";
import { eventoIcs } from "../../nucleo/arquivos.js";

/** Alqueire paulista em hectares. */
export const ALQUEIRE_PAULISTA_HA = 2.42;

const finito = (v) => typeof v === "number" && Number.isFinite(v);

/** Número sem zeros sobrando depois da vírgula. */
export function enxuto(valor, casas) {
  const texto = numero(valor, casas);
  return texto.includes(",") ? texto.replace(/0+$/, "").replace(/,$/, "") : texto;
}

/**
 * Área principal e equivalentes. A partir de 1 ha: hectares e alqueires paulistas. Abaixo de 1 ha: metros
 * quadrados no valor principal, hectares e alqueires no apoio.
 * @param {number | null | undefined} ha
 * @returns {{valor: string, apoio: string} | null}
 */
export function equivalentesDeArea(ha) {
  if (!finito(ha) || !(ha > 0)) return null;
  const alqueires = ha / ALQUEIRE_PAULISTA_HA;
  const casas = alqueires < 10 ? 2 : 1;
  const plural = alqueires >= 1.995 ? "alqueires paulistas" : "alqueire paulista";
  const emAlqueires = Number(alqueires.toFixed(casas)) > 0 ? `${enxuto(alqueires, casas)} ${plural}` : "";
  if (ha < 1) {
    return {
      valor: `${numero(Math.round(ha * 10000), 0)} m²`,
      apoio: [`${enxuto(ha, 4)} ha`, emAlqueires].filter(Boolean).join(" · "),
    };
  }
  return { valor: `${enxuto(ha, 2)} ha`, apoio: emAlqueires };
}

/** Diz se o texto original da área acrescenta algum número ao que já está na tela. */
export function areaDoAnuncioAcrescenta(areaTexto, ha) {
  if (typeof areaTexto !== "string" || !areaTexto.trim()) return false;
  const numeros = areaTexto.match(/\d+(?:[.,]\d+)*/g);
  if (!numeros) return false;
  const e = equivalentesDeArea(ha);
  const mostrados = e ? `${e.valor} ${e.apoio}`.match(/\d+(?:[.,]\d+)*/g) ?? [] : [];
  return numeros.some((n) => !mostrados.includes(n));
}

/** Lance como percentual da avaliação: "50% da avaliação", "49,6% da avaliação". */
export function pctDaAvaliacao(lance, avaliacao) {
  if (!finito(lance) || !finito(avaliacao) || !(avaliacao > 0)) return "";
  return `${enxuto((lance / avaliacao) * 100, 1)}% da avaliação`;
}

/**
 * Tempo que falta quando o leilão é nas próximas 48 horas: "faltam 6 h", "faltam 40 min".
 * @param {string | null | undefined} iso data com hora (sem hora devolve "")
 */
export function faltam(iso, agora) {
  const partes = partesIso(iso);
  if (!partes || !partes.temHora) return "";
  const minutos = Math.floor((partes.instante - instante(agora)) / 60000);
  if (minutos <= 0 || minutos >= 48 * 60) return "";
  if (minutos < 60) return minutos === 1 ? "falta 1 min" : `faltam ${minutos} min`;
  const horas = Math.floor(minutos / 60);
  return horas === 1 ? "falta 1 h" : `faltam ${horas} h`;
}

/**
 * Praças em ordem de data (as sem data vão para o fim, por número), com a situação de cada uma.
 * Só há uma "proxima" quando o imóvel está aberto.
 * @returns {{chave: string, rotulo: string, iso: string | null, lance: number | null, pct: string,
 *   estado: "passada" | "proxima" | "futura" | "sem_data"}[]}
 */
export function linhaDoTempo(imovel, agora) {
  const s = situacao(imovel, agora);
  const t = instante(agora);
  const n = (p) => (finito(p.n) ? p.n : Number.MAX_SAFE_INTEGER);
  return pracasDe(imovel)
    .map((praca) => ({ praca, quando: deIso(praca.data) }))
    .sort((a, b) => (a.quando ?? Infinity) - (b.quando ?? Infinity) || n(a.praca) - n(b.praca))
    .map(({ praca, quando }, i) => {
      let estado = "futura";
      if (s.status === "aberto" && praca === s.praca) estado = "proxima";
      else if (quando === null) estado = "sem_data";
      else if (quando < t) estado = "passada";
      const lance = finito(praca.lance_min) ? praca.lance_min : null;
      return {
        chave: `${i}-${praca.n ?? ""}`,
        rotulo: rotuloPraca(praca.n) || "Leilão",
        iso: quando === null ? null : praca.data,
        lance,
        pct: pctDaAvaliacao(lance, imovel.avaliacao),
        estado,
      };
    });
}

/** Rótulo do valor mínimo conforme a modalidade. */
export function rotuloDoLance(imovel) {
  return imovel?.modalidade === "venda_direta" ? "Preço de venda" : "Lance mínimo";
}

/** "Judicial · 2ª praça": selo do herói. Fora do estado aberto, mostra a situação. */
export function seloDoLeilao(imovel, s) {
  const curto = imovel.modalidade && imovel.modalidade !== "outro" ? rotuloModalidade(imovel.modalidade, { curto: true }) : "";
  const modalidade = curto ? curto[0].toUpperCase() + curto.slice(1) : "";
  const praca = s.status === "aberto" ? rotuloPraca(s.praca?.n) : rotuloStatus(s.status);
  return [modalidade, praca].filter(Boolean).join(" · ");
}

/** "Atibaia, SP · 49 km de São Paulo · Macro Metropolitana Paulista", sem as partes ausentes. */
export function lugarDe(imovel, distancia) {
  const municipio = typeof imovel.municipio === "string" ? imovel.municipio.trim() : "";
  return [municipio ? `${municipio}, ${imovel.uf || "SP"}` : "", distancia, imovel.mesorregiao].filter(Boolean).join(" · ");
}

/** Título do compromisso e do texto copiado: "Leilão, 2ª praça: Sítio em Atibaia". */
function tituloDoEvento(imovel, praca) {
  const rotulo = rotuloPraca(praca?.n);
  return `Leilão${rotulo ? `, ${rotulo}` : ""}: ${tituloCurto(imovel)}`;
}

/** Texto para colar na agenda ou em uma mensagem. */
export function textoDoLeilao(imovel, praca, lance) {
  const partes = partesIso(praca?.data);
  const linhas = [tituloDoEvento(imovel, praca)];
  if (partes) {
    linhas.push(`${dataLonga(praca.data)}${partes.temHora ? " (horário de Brasília)" : " (horário não informado no anúncio)"}`);
  }
  if (finito(lance)) linhas.push(`${rotuloDoLance(imovel)}: ${moeda(lance)}`);
  if (finito(imovel.avaliacao)) linhas.push(`Avaliação: ${moeda(imovel.avaliacao)}`);
  if (imovel.processo) linhas.push(`Processo: ${imovel.processo}`);
  if (typeof imovel.url === "string" && imovel.url.startsWith("https://")) linhas.push(imovel.url);
  return linhas.join("\n");
}

/**
 * Arquivo .ics da praça. Sem hora no anúncio, o compromisso é de dia inteiro: nenhum horário é inventado.
 * @returns {{nome: string, conteudo: string, tipo: string} | null}
 */
export function arquivoDoLeilao(imovel, praca, lance, agora) {
  const partes = partesIso(praca?.data);
  if (!partes) return null;
  const [, ...descricao] = textoDoLeilao(imovel, praca, lance).split("\n");
  let conteudo = eventoIcs({
    id: imovel.id,
    titulo: tituloDoEvento(imovel, praca),
    inicioMs: partes.instante,
    descricao: descricao.join("\n"),
    url: imovel.url,
    agoraMs: instante(agora),
  });
  if (!conteudo) return null;
  if (!partes.temHora) {
    const dia = `${partes.ano}${String(partes.mes).padStart(2, "0")}${String(partes.dia).padStart(2, "0")}`;
    conteudo = conteudo.replace(/^DTSTART:.*$/m, `DTSTART;VALUE=DATE:${dia}`).replace(/^DTEND:.*\r\n/m, "");
  }
  return { nome: `leilao-${imovel.id}.ics`, conteudo, tipo: "text/calendar;charset=utf-8" };
}

/** Número CNJ da Justiça estadual de São Paulo (segmento 8, tribunal 26). */
export function processoDoTjsp(processo) {
  return typeof processo === "string" && /^\d{7}-\d{2}\.\d{4}\.8\.26\.\d{4}$/.test(processo.trim());
}

/**
 * Busca em mapa externo pelo endereço do anúncio ou, sem ele, pelo município.
 * @returns {{url: string, apoio: string} | null}
 */
export function buscaNoMapa(imovel) {
  const municipio = typeof imovel.municipio === "string" ? imovel.municipio.trim() : "";
  if (!municipio) return null;
  const endereco = typeof imovel.endereco === "string" ? imovel.endereco.trim() : "";
  const bairro = typeof imovel.bairro === "string" ? imovel.bairro.trim() : "";
  const consulta = [endereco, bairro, municipio, imovel.uf || "SP"].filter(Boolean).join(", ");
  return {
    url: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(consulta)}`,
    apoio: `Busca por "${consulta}". ${endereco ? "Confira se o ponto é o do imóvel." : "Não é a localização exata."}`,
  };
}

const ROTULO_DOC = {
  edital: "Edital",
  matricula: "Matrícula",
  laudo: "Laudo de avaliação",
  certidao: "Certidão",
  processo: "Peças do processo",
  outro: "Documento",
};
const ORDEM_DOC = Object.keys(ROTULO_DOC);

/** Documentos com endereço https, na ordem de leitura (edital, matrícula, laudo...). */
export function documentosDe(imovel) {
  const posicao = (tipo) => (ORDEM_DOC.includes(tipo) ? ORDEM_DOC.indexOf(tipo) : ORDEM_DOC.length);
  return (imovel.docs ?? [])
    .filter((d) => typeof d.url === "string" && /^https:\/\//i.test(d.url.trim()))
    .map((d) => {
      const rotulo = ROTULO_DOC[d.tipo] ?? ROTULO_DOC.outro;
      const titulo = typeof d.titulo === "string" ? d.titulo.trim() : "";
      return { tipo: d.tipo, url: d.url.trim(), rotulo, titulo: titulo && titulo !== rotulo ? titulo : "" };
    })
    .sort((a, b) => posicao(a.tipo) - posicao(b.tipo));
}

/** Documentos essenciais que o anúncio não trouxe, em palavras. */
export function documentosAusentes(imovel) {
  const tem = new Set(documentosDe(imovel).map((d) => d.tipo));
  return [
    ["edital", "edital"],
    ["matricula", "matrícula"],
    ["laudo", "laudo de avaliação"],
  ]
    .filter(([tipo]) => !tem.has(tipo))
    .map(([, nome]) => nome);
}

/** Domínio de um endereço, para dizer aonde o link leva. */
export function dominioDe(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/**
 * Frase de um evento do histórico (data/mudancas.json).
 * @param {{tipo: string, de?: any, para?: any}} m
 */
export function textoDaMudanca(m) {
  if (m.tipo === "novo") return "Entrou na lista";
  if (m.tipo === "removido") return "Saiu do site de origem";
  if (m.tipo === "voltou") return "Voltou a ser anunciado";
  if (m.tipo === "preco") {
    const de = moeda(m.de);
    const para = moeda(m.para);
    if (de && para) return `Lance mínimo ${m.para < m.de ? "caiu" : "subiu"} de ${de} para ${para}`;
    return para ? `Lance mínimo informado: ${para}` : "Lance mínimo mudou";
  }
  if (m.tipo === "data") {
    const de = dataCurta(m.de);
    const para = dataCurta(m.para);
    if (de && para) return `Data do leilão mudou de ${de} para ${para}`;
    if (para) return `Nova data de leilão: ${para}`;
    return de ? `Data de ${de} foi retirada` : "Datas do leilão mudaram";
  }
  if (m.tipo === "status") {
    const para = typeof m.para === "string" ? rotuloStatus(m.para).toLowerCase() : "";
    return para ? `Situação passou para ${para}` : "Situação mudou";
  }
  return "Anúncio atualizado";
}

/**
 * Histórico de um imóvel, do mais recente para o mais antigo. Sem o evento de entrada, usa `primeira_vez`.
 * @returns {{chave: string, quando: string, texto: string}[]}
 */
export function historicoDe(id, mudancas, primeiraVez) {
  const eventos = (mudancas ?? []).filter((m) => m.id === id && deIso(m.quando) !== null);
  const lista = eventos.map((m, i) => ({ t: deIso(m.quando), i, iso: m.quando, texto: textoDaMudanca(m) }));
  if (!eventos.some((m) => m.tipo === "novo") && deIso(primeiraVez) !== null) {
    lista.push({ t: deIso(primeiraVez), i: lista.length, iso: primeiraVez, texto: "Entrou na lista" });
  }
  return lista
    .sort((a, b) => b.t - a.t || a.i - b.i)
    .map((e) => ({ chave: `${e.i}-${e.iso}`, quando: dataNumerica(e.iso), texto: e.texto }));
}
