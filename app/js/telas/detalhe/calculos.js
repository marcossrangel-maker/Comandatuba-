/**
 * Cálculos e textos da tela de detalhe: funções puras, sem DOM, testadas em tests/unidade/detalhe.test.mjs.
 * Dado ausente vira "" ou null: quem desenha decide o que dizer.
 */
import {
  dataDivergente,
  deIso,
  desagioPct,
  instante,
  lanceDivergente,
  normalizarOficial,
  partesIso,
  pracasDe,
  ramoDe,
  situacao,
  temConstrucao,
  trechoDoSinal,
  tribunalDe,
} from "../../dominio/imovel.js";
import {
  areaConstruida,
  dataCurta,
  dataHoraBreve,
  dataLonga,
  dataNumerica,
  maiuscula,
  moeda,
  numero,
  rotuloDaData,
  rotuloDoEvento,
  rotuloModalidade,
  rotuloPraca,
  rotuloRamo,
  rotuloStatus,
  rotuloTribunal,
  semAcento,
  tituloCurto,
} from "../../dominio/formato.js";
import { eventoIcs } from "../../nucleo/arquivos.js";
import { datasDivergentes } from "../../ui/cartao-etiquetas.js";

/** Alqueire paulista em hectares. */
export const ALQUEIRE_PAULISTA_HA = 2.42;

/** Abaixo disto a coleta não tem segurança de que o imóvel é rural. */
const CONFIANCA_RURAL_MINIMA = 0.6;

const finito = (v) => typeof v === "number" && Number.isFinite(v);
const texto = (v) => (typeof v === "string" ? v.trim() : "");

/** "edital", "edital e matrícula", "edital, matrícula e laudo". */
export function juntarNomes(nomes) {
  return nomes.length > 1 ? `${nomes.slice(0, -1).join(", ")} e ${nomes[nomes.length - 1]}` : nomes[0] ?? "";
}

/** Reais sem centavos quando eles são zero: "R$ 900.000", "R$ 1.234,50". */
export function reais(valor) {
  return moeda(valor).replace(/,00$/, "");
}

/** Data e hora em números: "31/12/2026, às 10h". Sem hora no anúncio, só a data. */
export function dataEHora(iso) {
  const hora = dataHoraBreve(iso).split(" às ")[1];
  return [dataNumerica(iso), hora ? `às ${hora}` : ""].filter(Boolean).join(", ");
}

/** Número sem zeros sobrando depois da vírgula. */
export function enxuto(valor, casas) {
  const escrito = numero(valor, casas);
  return escrito.includes(",") ? escrito.replace(/0+$/, "").replace(/,$/, "") : escrito;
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
  const unidade = alqueires >= 1.995 ? "alqueires paulistas" : "alqueire paulista";
  const emAlqueires = Number(alqueires.toFixed(casas)) > 0 ? `${enxuto(alqueires, casas)} ${unidade}` : "";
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
 * O anúncio traz uma data só e ela veio com o número 1? Esse número é da coleta, não do anúncio: a tela mostra a
 * data sem afirmar que é a 1ª praça.
 */
export function pracaSemNumero(imovel, praca) {
  return imovel?.modalidade !== "venda_direta" && praca?.n === 1 && pracasDe(imovel).length === 1;
}

/** "2ª praça", "Venda direta"... ou, na data única de número desconhecido, "Data do leilão". */
export function rotuloDaPraca(imovel, praca) {
  return pracaSemNumero(imovel, praca) ? rotuloDaData(imovel) : rotuloDoEvento(imovel, praca);
}

/**
 * Leilão judicial aberto com uma data só e lance mínimo abaixo da avaliação: não dá para saber qual praça é.
 * @returns {string} "50% da avaliação", ou "" quando não é o caso
 */
export function lanceDaPracaUnica(imovel, s) {
  if (imovel.modalidade !== "judicial" || s.status !== "aberto" || !pracaSemNumero(imovel, s.praca)) return "";
  return finito(s.lance) && finito(imovel.avaliacao) && s.lance < imovel.avaliacao ? pctDaAvaliacao(s.lance, imovel.avaliacao) : "";
}

/**
 * Nomes que o site do leiloeiro dá às datas ("1º Ciclo", "Prazo para propostas"), na ordem de `imovel.pracas`
 * (campo opcional `oficial.rotulos`). Só valem quando há um nome para cada praça; nome vazio quer dizer que
 * aquela data segue com o nome comum.
 * @returns {string[] | null} null quando o registro não traz os nomes ou eles não batem com as praças
 */
export function rotulosDoSite(imovel) {
  const rotulos = normalizarOficial(imovel?.oficial)?.rotulos;
  const pracas = Array.isArray(imovel?.pracas) ? imovel.pracas : [];
  return rotulos && rotulos.length === pracas.length ? rotulos : null;
}

/**
 * Praças em ordem de data (as sem data vão para o fim, por número), com a situação de cada uma.
 * Só há uma "proxima" quando o imóvel está aberto. O nome de cada data é o do site do leiloeiro, quando a
 * conferência o trouxe (rotulosDoSite); senão, o comum ("2ª praça").
 * @returns {{chave: string, praca: object, rotulo: string, doSite: boolean, iso: string | null, lance: number | null,
 *   pct: string, estado: "passada" | "proxima" | "futura" | "sem_data"}[]} doSite: o rótulo é o nome dado pelo site
 */
export function linhaDoTempo(imovel, agora) {
  const s = situacao(imovel, agora);
  const t = instante(agora);
  const n = (p) => (finito(p.n) ? p.n : Number.MAX_SAFE_INTEGER);
  const nomes = rotulosDoSite(imovel);
  return pracasDe(imovel)
    .map((praca) => ({ praca, quando: deIso(praca.data), nome: nomes ? nomes[imovel.pracas.indexOf(praca)] ?? "" : "" }))
    .sort((a, b) => (a.quando ?? Infinity) - (b.quando ?? Infinity) || n(a.praca) - n(b.praca))
    .map(({ praca, quando, nome }, i) => {
      let estado = "futura";
      if (s.status === "aberto" && praca === s.praca) estado = "proxima";
      else if (quando === null) estado = "sem_data";
      else if (quando < t) estado = "passada";
      const lance = finito(praca.lance_min) ? praca.lance_min : null;
      return {
        chave: `${i}-${praca.n ?? ""}`,
        praca,
        rotulo: nome || rotuloDaPraca(imovel, praca),
        doSite: Boolean(nome),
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

const TERMO_DA_MODALIDADE = {
  judicial: "leilao_judicial",
  extrajudicial: "leilao_extrajudicial",
  venda_direta: "venda_direta",
  licitacao: "licitacao",
};

/** Termo do glossário que explica a modalidade ("" quando não há). */
export function termoDaModalidade(modalidade) {
  return TERMO_DA_MODALIDADE[modalidade] ?? "";
}

/** Termo do glossário para o nome de um evento: a praça, ou a modalidade quando não há praça. */
export function termoDoEvento(imovel, praca) {
  if (imovel?.modalidade === "venda_direta") return "venda_direta";
  if (pracaSemNumero(imovel, praca)) return "";
  return rotuloPraca(praca?.n) ? "praca" : termoDaModalidade(imovel?.modalidade);
}

/**
 * Partes do selo do herói: modalidade e praça ("Judicial", "2ª praça"). Fora do estado aberto, a situação
 * entra no lugar da praça. Venda direta não tem praça.
 * @returns {{texto: string, termo: string}[]}
 */
export function partesDoSelo(imovel, s) {
  const conhecida = Boolean(imovel.modalidade && imovel.modalidade !== "outro");
  const curto = conhecida ? maiuscula(rotuloModalidade(imovel.modalidade, { curto: true })) : "";
  const praca = imovel.modalidade === "venda_direta" || pracaSemNumero(imovel, s.praca) ? "" : rotuloPraca(s.praca?.n);
  return [
    { texto: curto, termo: termoDaModalidade(imovel.modalidade) },
    s.status === "aberto" ? { texto: praca, termo: "praca" } : { texto: rotuloStatus(s.status), termo: "" },
  ].filter((p) => p.texto);
}

/** "Judicial · 2ª praça". */
export function seloDoLeilao(imovel, s) {
  return partesDoSelo(imovel, s)
    .map((p) => p.texto)
    .join(" · ");
}

/** "Justiça do Trabalho, TRT-15"; "" fora do leilão judicial ou sem ramo conhecido. */
export function justicaDe(imovel) {
  return [rotuloRamo(ramoDe(imovel)), rotuloTribunal(tribunalDe(imovel))].filter(Boolean).join(", ");
}

/**
 * O lance mínimo diante da avaliação, em uma linha.
 * @returns {{rotulo: string, termo: string, valor: string} | null} null quando falta um dos valores
 */
export function lanceDianteDaAvaliacao(imovel, lance) {
  const { avaliacao } = imovel;
  if (!finito(lance) || !finito(avaliacao) || !(avaliacao > 0)) return null;
  const rotulo = imovel.modalidade === "venda_direta" ? "Preço e avaliação" : "Lance e avaliação";
  if (lance === avaliacao) return { rotulo, termo: "", valor: "Igual à avaliação" };
  const inteiro = Math.abs(desagioPct({ avaliacao, lance_min: lance }));
  const quanto = inteiro >= 1 ? `${inteiro}%` : "Menos de 1%";
  if (lance > avaliacao) return { rotulo, termo: "", valor: `${quanto} acima da avaliação` };
  return { rotulo: "Deságio", termo: "desagio", valor: `${quanto} abaixo da avaliação` };
}

/** Rótulo da matrícula: o número pode vir como Código Nacional de Matrícula (NNNNNN.N.NNNNNNN-NN). */
export function rotuloDaMatricula(matricula) {
  return /^\d{6}\.\d\.\d{7}-\d{2}$/.test(texto(matricula)) ? "Código nacional de matrícula (CNM)" : "Matrícula";
}

/**
 * Data anterior em outro anúncio do mesmo imóvel, só enquanto ele está aberto. É a data que a tela mostra e conta.
 * @returns {{iso: string, quando: string, aqui: string, site: string, url: string} | null} aqui: a data deste anúncio
 */
export function outraDataDe(imovel, agora) {
  const s = situacao(imovel, agora);
  if (s.status !== "aberto") return null;
  const outra = dataDivergente(imovel, agora);
  if (!outra) return null;
  const url = texto(outra.url);
  return { iso: outra.data, quando: dataEHora(outra.data), aqui: dataEHora(s.praca?.data), site: texto(outra.fonte) || dominioDe(url) || "outro site", url };
}

/**
 * As duas datas divergentes em uma linha curta, para a barra: "31 dez em outro, 1 fev neste". É a frase do cartão, enxuta.
 * @param {object} prazo prazoDe(imovel, s, agora)
 * @param {string | null | undefined} isoDaqui data da próxima praça deste anúncio
 * @returns {string} "" quando as datas não divergem
 */
export function datasNaBarra(prazo, isoDaqui) {
  const frase = datasDivergentes(prazo, isoDaqui)?.texto ?? "";
  return frase.replace(/\. Confira.*$/, "").replace("outro anúncio", "outro");
}

/**
 * O que vai para a agenda: a praça do anúncio ou, quando a data mais próxima é de outro anúncio, essa data.
 * @param {object} s situacao(imovel, agora)
 * @param {object} prazo prazoDe(imovel, s, agora)
 * @returns {{praca: object | null, lance: number | null}}
 */
export function eventoDoPrazo(s, prazo) {
  if (!prazo.divergente) return { praca: s.praca, lance: s.lance };
  const { lance_min } = prazo.divergente;
  return { praca: { data: prazo.iso }, lance: finito(lance_min) ? lance_min : s.lance };
}

/**
 * Lance mínimo menor em outro anúncio do mesmo imóvel, só enquanto ele está aberto.
 * @returns {{valor: string, site: string, url: string} | null}
 */
export function outroLanceDe(imovel, agora) {
  if (situacao(imovel, agora).status !== "aberto") return null;
  const outro = lanceDivergente(imovel, agora);
  if (!outro) return null;
  const url = texto(outro.url);
  return { valor: reais(outro.lance_min), site: texto(outro.fonte) || dominioDe(url) || "outro site", url };
}

/**
 * Casa ou construção, com o que o anúncio informa.
 * @returns {{rotulo: string, valor: string, apoio: string}} valor "" quando o anúncio não diz
 */
export function construcaoDe(imovel) {
  const metros = areaConstruida(imovel.area_construida_m2);
  if (metros) return { rotulo: "Área construída", valor: metros, apoio: "" };
  const tem = temConstrucao(imovel);
  const rotulo = "Casa ou construção";
  if (tem === true) return { rotulo, valor: "Tem casa ou construção", apoio: ", segundo o anúncio (área não informada)" };
  if (tem === false) return { rotulo, valor: "Sem construção", apoio: ", segundo o anúncio" };
  return { rotulo, valor: "", apoio: "" };
}

/** Só letras e números, sem acento: para comparar dois textos do anúncio sem depender da pontuação. */
const soPalavras = (valor) => semAcento(valor).replace(/[^a-z0-9]+/g, " ").trim();

/**
 * Frase do anúncio sobre a casa ou a construção (campo opcional do coletor), como citação.
 * @returns {string} "" quando a coleta não guardou o trecho ou quando ele só repete o título, já mostrado no alto
 */
export function trechoDaConstrucao(imovel) {
  const trecho = texto(imovel.construcao_trecho);
  if (!trecho) return "";
  const titulo = soPalavras(texto(imovel.titulo));
  const dito = soPalavras(trecho);
  if (dito && titulo.includes(dito)) return "";
  return `Trecho do anúncio: "${trecho}"`;
}

/** Cartório por extenso: "RI de Atibaia" vira "Registro de Imóveis de Atibaia". */
export function nomeDoCartorio(nome) {
  return texto(nome).replace(/^((?:\d+[ºo°]\s*)?)(?:C?RI)\b/, "$1Registro de Imóveis");
}

/** A coleta não tem segurança de que o imóvel é rural? */
export function ruralAConfirmar(imovel) {
  return finito(imovel.confianca_rural) && imovel.confianca_rural < CONFIANCA_RURAL_MINIMA;
}

/**
 * O que costuma decidir um lance e não veio no anúncio, na ordem de leitura.
 * @returns {{nome: string, termo: string}[]}
 */
export function faltamNoAnuncio(imovel) {
  const docs = new Set(documentosDe(imovel).map((d) => d.tipo));
  const venda = imovel.modalidade === "venda_direta";
  return [
    { nome: "avaliação", termo: "avaliacao", falta: !(finito(imovel.avaliacao) && imovel.avaliacao > 0) },
    { nome: "matrícula", termo: "matricula", falta: !texto(imovel.matricula) && !docs.has("matricula") },
    { nome: "número do processo", termo: "", falta: imovel.modalidade === "judicial" && !texto(imovel.processo) },
    { nome: "leiloeiro", termo: "", falta: !venda && !texto(imovel.leiloeiro) },
    { nome: "edital", termo: "edital", falta: !docs.has("edital") },
  ]
    .filter((i) => i.falta)
    .map(({ nome, termo }) => ({ nome, termo }));
}

/**
 * A página do anúncio é a de um leiloeiro? É quando o leiloeiro é conhecido ou a venda é por leilão judicial ou
 * extrajudicial. Regra única para o botão do site ("Ver no site do leiloeiro" ou "Ver no site de origem"), para
 * o quadro da conferência e para "onde procurar": a tela chama o mesmo site sempre pelo mesmo nome.
 * @returns {boolean}
 */
export function paginaEDoLeiloeiro(imovel) {
  return Boolean(texto(imovel?.leiloeiro)) || imovel?.modalidade === "judicial" || imovel?.modalidade === "extrajudicial";
}

/**
 * Onde procurar o que falta no anúncio, com o nome que o botão do site usa na mesma página.
 * @returns {string}
 */
export function ondeProcurarOQueFalta(imovel) {
  if (imovel.modalidade === "venda_direta") return "no site de quem vende";
  return paginaEDoLeiloeiro(imovel) ? "no site do leiloeiro" : "no site de origem";
}

/** Frases que a coleta escreve quando o sinal não vem de um trecho do texto. */
const RE_FRASE_DA_COLETA =
  /^(Campo de ocupação informado|Lance mínimo de R\$|Área de .{1,20} ha, abaixo da fração|Sinal registrado em coleta anterior|Alertas da fonte:)/;

/**
 * De onde veio um ponto de atenção: trecho do anúncio, entre aspas, ou a frase da própria coleta.
 * @returns {string} "" quando a coleta não registrou a origem
 */
export function procedenciaDoSinal(imovel, sinal) {
  const trecho = trechoDoSinal(imovel, sinal);
  if (!trecho || RE_FRASE_DA_COLETA.test(trecho)) return trecho;
  return `Trecho do anúncio: "${trecho}"`;
}

/** "Atibaia, SP · 49 km de São Paulo · Macro Metropolitana Paulista", sem as partes ausentes. */
export function lugarDe(imovel, distancia) {
  const municipio = typeof imovel.municipio === "string" ? imovel.municipio.trim() : "";
  return [municipio ? `${municipio}, ${imovel.uf || "SP"}` : "", distancia, imovel.mesorregiao].filter(Boolean).join(" · ");
}

/** Título do compromisso e do texto copiado: "Leilão, 2ª praça: Sítio em Atibaia". */
function tituloDoEvento(imovel, praca) {
  const nome = tituloCurto(imovel);
  if (imovel.modalidade === "venda_direta") return `Venda direta, ${rotuloDaData(imovel).toLowerCase()}: ${nome}`;
  const evento = imovel.modalidade === "licitacao" ? "Licitação" : "Leilão";
  const rotulo = pracaSemNumero(imovel, praca) ? "" : rotuloPraca(praca?.n);
  return `${evento}${rotulo ? `, ${rotulo.toLowerCase()}` : ""}: ${nome}`;
}

/**
 * Texto para colar na agenda ou em uma mensagem.
 * @param {{iso?: string, quando: string, aqui?: string, site: string} | null} [outra] resultado de outraDataDe: vai junto como aviso
 */
export function textoDoLeilao(imovel, praca, lance, outra = null) {
  const partes = partesIso(praca?.data);
  const linhas = [tituloDoEvento(imovel, praca)];
  if (partes) {
    linhas.push(`${dataLonga(praca.data)}${partes.temHora ? " (horário de Brasília)" : " (horário não informado no anúncio)"}`);
  }
  if (outra && praca?.data === outra.iso) {
    linhas.push(`Atenção, datas divergentes: esta data vem de outro anúncio deste imóvel (${outra.site})${outra.aqui ? `; este anúncio marca ${outra.aqui}` : ""}. Confira no edital.`);
  } else if (outra) linhas.push(`Atenção, datas divergentes: outro anúncio deste imóvel indica ${outra.quando} (${outra.site}). Confira no edital.`);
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
  const [, ...descricao] = textoDoLeilao(imovel, praca, lance, outraDataDe(imovel, agora)).split("\n");
  const dois = (n) => String(n).padStart(2, "0");
  const conteudo = eventoIcs({
    id: imovel.id,
    titulo: tituloDoEvento(imovel, praca),
    inicioMs: partes.instante,
    diaInteiro: partes.temHora ? "" : `${partes.ano}${dois(partes.mes)}${dois(partes.dia)}`,
    descricao: descricao.join("\n"),
    url: imovel.url,
    agoraMs: instante(agora),
  });
  if (!conteudo) return null;
  return { nome: `${imovel.modalidade === "venda_direta" ? "prazo" : "leilao"}-${imovel.id}.ics`, conteudo, tipo: "text/calendar;charset=utf-8" };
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
  // Endereço que já traz o bairro ou a cidade não os repete.
  const jaTem = (parte) => ` ${semAcento(endereco).replace(/[^a-z0-9]+/g, " ")} `.includes(` ${semAcento(parte).replace(/[^a-z0-9]+/g, " ").trim()} `);
  const cidade = `${municipio}, ${imovel.uf || "SP"}`;
  const consulta = [endereco, bairro && !jaTem(bairro) ? bairro : "", endereco && jaTem(cidade) ? "" : cidade].filter(Boolean).join(", ");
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

/**
 * Documentos essenciais que o anúncio não trouxe, em palavras.
 * @returns {{nome: string, termo: string}[]}
 */
export function documentosAusentes(imovel) {
  const tem = new Set(documentosDe(imovel).map((d) => d.tipo));
  return [
    ["edital", "edital"],
    ["matricula", "matrícula"],
    ["laudo", "laudo de avaliação"],
  ]
    .filter(([tipo]) => !tem.has(tipo))
    .map(([tipo, nome]) => ({ nome, termo: tipo === "laudo" ? "laudo_avaliacao" : tipo }));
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
    if (de && para) return `Data mudou de ${de} para ${para}`;
    if (para) return `Nova data: ${para}`;
    return de ? `Data de ${de} foi retirada` : "As datas mudaram";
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
