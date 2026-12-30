/** Texto da tela com as palavras do leilão explicadas pelo glossário do catálogo (ui/Glossario.js). */
import { html } from "../../lib/preact-htm.js";
import { Termo } from "../../ui/Glossario.js";

const SIGLAS = { CCIR: "ccir", ITR: "itr", CAR: "car", ITBI: "itbi" };

/** Texto vindo do catálogo com as siglas que o glossário explica. */
export function ComSiglas({ texto }) {
  return String(texto ?? "")
    .split(/\b(CCIR|ITR|CAR|ITBI)\b/)
    .map((parte, i) => (i % 2 ? html`<${Termo} key=${i} id=${SIGLAS[parte]}>${parte}<//>` : parte));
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
