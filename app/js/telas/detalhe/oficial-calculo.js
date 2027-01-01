/**
 * Conferência na página oficial do lote: o que a tela do imóvel diz a partir do bloco `oficial` do registro.
 * O coletor abre a página do lote no site do leiloeiro e confere data, valor e situação; as fontes da coleta são
 * bases de terceiros. Funções puras, sem DOM, testadas em tests/unidade/oficial.test.mjs.
 */
import { deIso, diaDeBrasilia, instante, lanceVigente, normalizarOficial, paraIso, partesIso, pracasDe } from "../../dominio/imovel.js";
import { dataHoraBreve, dataNumerica, moeda, rotuloModalidade, rotuloStatus, semAcento } from "../../dominio/formato.js";
import { dataEHora, paginaEDoLeiloeiro, rotuloDoLance } from "./calculos.js";

const MS_HORA = 3600000;

/** Conferência lida há mais horas que isto é dita antiga. */
export const HORAS_DE_CONFERENCIA_RECENTE = 48;

const texto = (v) => (typeof v === "string" ? v.trim() : "");

/**
 * Quando a página foi lida, como se fala: "hoje, às 6h21", "ontem, às 6h21" ou "em 28/12" (com o ano, quando
 * não é o de agora). Conta dias de calendário de Brasília.
 * @param {string | null | undefined} iso
 * @param {Date | number | string} agora
 * @returns {string} "" quando a data é ilegível
 */
export function quandoFoi(iso, agora) {
  const partes = partesIso(iso);
  if (!partes) return "";
  const t = instante(agora);
  const dias = diaDeBrasilia(t) - diaDeBrasilia(partes.instante);
  const [dia, hora] = dataHoraBreve(iso).split(" às ");
  if (dias === 0 || dias === 1) return `${dias === 0 ? "hoje" : "ontem"}${hora ? `, às ${hora}` : ""}`;
  const completa = dataNumerica(iso);
  return `em ${completa.slice(-4) === dataNumerica(paraIso(t)).slice(-4) ? dia : completa}`;
}

/** A leitura tem mais de 48 horas? */
export function conferenciaAntiga(iso, agora) {
  const quando = deIso(iso);
  return quando !== null && instante(agora) - quando > HORAS_DE_CONFERENCIA_RECENTE * MS_HORA;
}

/**
 * Como a tela chama o site do anúncio. É a regra do botão "Ver no site do leiloeiro" (Documentos.js): leilão
 * judicial ou extrajudicial, ou anúncio com leiloeiro, é página de leiloeiro; os demais, página de origem.
 */
function vocabulario(imovel) {
  return paginaEDoLeiloeiro(imovel)
    ? { de: "do leiloeiro", vale: "o do leiloeiro", lote: "o lote", pagina: "A página do lote", retirado: "o anúncio pode ter sido retirado" }
    : { de: "de origem", vale: "o do site de origem", lote: "o anúncio", pagina: "A página do anúncio", retirado: "ele pode ter sido retirado" };
}

const SITUACAO_NOVA = {
  aberto: "aberto",
  suspenso: "suspenso",
  encerrado: "encerrado",
  arrematado: "arrematado",
  sem_lance: "encerrado sem lance",
  cancelado: "cancelado",
};

/**
 * Uma linha por dado corrigido: o que o anúncio coletado (a base de terceiros) informava e o que a página mostra.
 * Na tela a base de terceiros é "o anúncio coletado": é o nome que a pessoa conhece, o da coleta.
 */
function linhaDaCorrecao(correcao, imovel, v) {
  const { campo, de, para } = correcao;
  if (campo === "status") {
    // Com a situação de antes conhecida, a linha diz as duas, como nas correções de data e de valor.
    return SITUACAO_NOVA[de] && de !== para
      ? `Situação: ${SITUACAO_NOVA[de]} no anúncio coletado; ${SITUACAO_NOVA[para]} na página ${v.de}.`
      : `O site ${v.de} dá ${v.lote} como ${SITUACAO_NOVA[para]}.`;
  }
  const venda = imovel?.modalidade === "venda_direta";
  const escrever = campo === "data" ? dataEHora : moeda;
  const rotulo = campo === "data" ? (venda ? "Prazo" : "Data") : campo === "avaliacao" ? "Avaliação" : rotuloDoLance(imovel);
  const antes = de === null ? "o anúncio coletado não informava" : `o anúncio coletado informava ${escrever(de)}`;
  const depois = para === null ? `a página ${v.de} não mostra ${venda ? "prazo" : "data"}` : `a página ${v.de} mostra ${escrever(para)}`;
  return `${rotulo}: ${antes}; ${depois}.`;
}

/** "data, valor e situação conferem", só com o que o anúncio tem e a página informou. "" quando não há o que afirmar. */
function oQueConfere(imovel, oficial, agora) {
  const venda = imovel?.modalidade === "venda_direta";
  const itens = [
    pracasDe(imovel).some((p) => deIso(p.data) !== null) ? (venda ? "prazo" : "data") : "",
    lanceVigente(imovel, agora) !== null ? "valor" : "",
    oficial.situacao ? "situação" : "",
  ].filter(Boolean);
  if (itens.length === 0) return "";
  if (itens.length === 1) return `${itens[0] === "data" || itens[0] === "situação" ? "a" : "o"} ${itens[0]} confere`;
  return `${itens.slice(0, -1).join(", ")} e ${itens[itens.length - 1]} conferem`;
}

/** O nome que o site dá à venda só interessa quando difere do que a tela já mostra ("Judicial" em leilão judicial não). */
function modalidadeDoSite(imovel, oficial) {
  const noSite = texto(oficial.modalidade);
  if (!noSite) return "";
  const iguais = [rotuloModalidade(imovel?.modalidade), rotuloModalidade(imovel?.modalidade, { curto: true })].map(semAcento);
  return iguais.includes(semAcento(noSite)) ? "" : noSite;
}

/**
 * O rótulo de situação do site, quando acrescenta algo: some se só repete a situação nova que a linha da
 * correção já diz ("O site do leiloeiro dá o lote como arrematado." seguido de "Situação no site: Arrematado.").
 */
function situacaoDoSite(oficial) {
  const noSite = texto(oficial.situacao_texto);
  const nova = (oficial.corrigido ?? []).find((c) => c.campo === "status")?.para;
  if (!noSite || !nova) return noSite;
  const jaDito = [SITUACAO_NOVA[nova], rotuloStatus(nova)].map(semAcento);
  return jaDito.includes(semAcento(noSite).replace(/[.!]+$/, "")) ? "" : noSite;
}

const comPonto = (frase) => (/[.!?]$/.test(frase) ? frase : `${frase}.`);

/**
 * O bloco "No site do leiloeiro" da página do imóvel, em frases prontas.
 *
 * estado: "conferido" (lida, tudo confere), "corrigido" (lida, a base de terceiros dizia outra coisa), "lido" (lida,
 * com aviso do leitor ou sem nada a afirmar), "presenca" (site sem leitor: data e valor aparecem na página),
 * "aberta" (site sem leitor: a página abriu e nada foi conferido), "vedado" (o site não permite leitura automática),
 * "nao_encontrada" e "sem_leitura" (falha de rede, de tempo ou de leitura).
 *
 * @param {object | null | undefined} imovel
 * @param {Date | number | string} agora
 * `avisos` são do leitor quando algo esperado faltou (a tela deixa de afirmar que tudo confere); `notas` só
 * informam (documento que pede cadastro, lance dado em outro sistema) e não mudam o tom do quadro.
 *
 * @returns {{estado: string, tom: "ok" | "atencao" | "neutro", titulo: string, frase: string, correcoes: string[],
 *   linhas: string[], avisos: string[], notas: string[], antiga: string, apoio: string, link: string} | null}
 *   null quando o registro não traz o bloco ou ele veio malformado: a tela não mostra nada
 */
export function conferenciaOficial(imovel, agora) {
  const oficial = normalizarOficial(imovel?.oficial);
  if (!oficial) return null;
  const v = vocabulario(imovel);
  const quando = quandoFoi(oficial.em, agora);
  const site = oficial.site ? ` (${oficial.site})` : "";
  const bloco = { titulo: `No site ${v.de}`, correcoes: [], linhas: [], avisos: [], notas: [], antiga: "", apoio: "", link: `Abrir a página ${v.de}` };

  if (!oficial.lido) {
    const apoio = `Tentativa de leitura${oficial.site ? ` em ${oficial.site}` : ""} ${quando}.`;
    if (oficial.motivo === "bloqueio" || oficial.motivo === "robots") {
      const frase = `O site ${v.de} não permite leitura automática. Confira a data e o valor direto na página.`;
      return { ...bloco, estado: "vedado", tom: "neutro", frase, apoio };
    }
    if (oficial.motivo === "nao_encontrada") {
      const frase = `${v.pagina} não foi encontrada no site ${v.de}: ${v.retirado}. Confira antes de se programar.`;
      return { ...bloco, estado: "nao_encontrada", tom: "atencao", frase, apoio };
    }
    return { ...bloco, estado: "sem_leitura", tom: "neutro", frase: `Não foi possível conferir na página ${v.de} nesta atualização.`, apoio };
  }

  const antiga = conferenciaAntiga(oficial.em, agora) ? "Esta conferência tem mais de dois dias: a página pode ter mudado desde então." : "";
  const tomDeAcerto = antiga ? "neutro" : "ok";

  if (oficial.metodo === "presenca") {
    const apoio = `Página${oficial.site ? ` de ${oficial.site}` : ""} aberta ${quando}.`;
    if (oficial.confere) {
      const frase = `A data e o valor deste anúncio aparecem na página ${v.de} (conferência simples, sem leitura campo a campo).`;
      return { ...bloco, estado: "presenca", tom: tomDeAcerto, frase, antiga, apoio };
    }
    const frase = `A página ${v.de} foi aberta, mas este site ainda não tem leitura campo a campo: confira a data e o valor lá.`;
    return { ...bloco, estado: "aberta", tom: "neutro", frase, antiga, apoio };
  }

  const modalidade = modalidadeDoSite(imovel, oficial);
  const situacao = situacaoDoSite(oficial);
  const lida = {
    ...bloco,
    linhas: [
      situacao ? `Situação no site: ${comPonto(situacao)}` : "",
      modalidade ? `No site, a venda aparece como: ${comPonto(modalidade)}` : "",
      oficial.compre_ja ? `Compra imediata no site: ${moeda(oficial.compre_ja)}.` : "",
    ].filter(Boolean),
    avisos: oficial.avisos ?? [],
    notas: (oficial.notas ?? []).map(comPonto),
    antiga,
  };
  const correcoes = (oficial.corrigido ?? []).map((c) => linhaDaCorrecao(c, imovel, v));
  if (correcoes.length) {
    const frase = `Conferido na página ${v.de}${site} ${quando}. O anúncio coletado trazia dado diferente: vale ${v.vale}, que é o que esta tela mostra.`;
    return { ...lida, estado: "corrigido", tom: "atencao", frase, correcoes };
  }
  // Com aviso do leitor (algo que ele esperava achar e não achou), a tela não afirma que tudo confere.
  const confere = lida.avisos.length ? "" : oQueConfere(imovel, oficial, agora);
  if (!confere) return { ...lida, estado: "lido", tom: lida.avisos.length ? "atencao" : "neutro", frase: `Página ${v.de}${site} lida ${quando}.` };
  return { ...lida, estado: "conferido", tom: tomDeAcerto, frase: `Conferido na página ${v.de}${site} ${quando}: ${confere}.` };
}
