/** Texto da tela com as palavras do leilão explicadas pelo glossário do catálogo (ui/Glossario.js). */
import { html } from "../../lib/preact-htm.js";
import { Termo } from "../../ui/Glossario.js";

/** Palavras que os textos da calculadora usam, com o termo do glossário que explica cada uma. */
const PALAVRAS = {
  CCIR: "ccir",
  ITR: "itr",
  CAR: "car",
  ITBI: "itbi",
  INCRA: "incra",
  Incra: "incra",
  CRI: "cri",
  CNM: "cnm",
  emolumentos: "emolumentos",
  benfeitorias: "benfeitorias",
  gleba: "gleba",
  autos: "autos",
};
const RE_PALAVRAS = new RegExp(`(?<![\\p{L}])(${Object.keys(PALAVRAS).join("|")})(?![\\p{L}])`, "u");

/** Texto do catálogo com as siglas e palavras que o glossário explica. */
export function ComSiglas({ texto }) {
  return String(texto ?? "")
    .split(RE_PALAVRAS)
    .map((parte, i) => (i % 2 ? html`<${Termo} key=${i} id=${PALAVRAS[parte]}>${parte}<//>` : parte));
}

/** Explica `children` quando há termo; sem termo, devolve o texto como está. */
export function TalvezTermo({ id, children }) {
  return id ? html`<${Termo} id=${id}>${children}<//>` : children;
}

/** Nomes em frase, cada um com a sua explicação: "avaliação, matrícula e edital". */
export function NomesExplicados({ itens }) {
  return itens.map(({ nome, termo }, i) => {
    const antes = i === 0 ? "" : i === itens.length - 1 ? " e " : ", ";
    return html`${antes}<${TalvezTermo} key=${nome} id=${termo}>${nome}<//>`;
  });
}
