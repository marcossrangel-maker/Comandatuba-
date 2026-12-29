/**
 * Markdown seguro: transforma o texto dos relatórios e memorandos em elementos, sem nunca usar HTML
 * vindo dos dados. Qualquer marcação HTML no texto aparece como texto.
 *
 * Suporta: títulos (#, ##, ###, ####), parágrafos, listas com marcador e numeradas (um nível de
 * aninhamento por recuo), citação (>), linha (---), tabela simples com barras, **negrito**, *itálico*,
 * `código` e [links](https://...). Link que não seja https vira texto simples.
 */
import { h, html } from "../lib/preact-htm.js";
import { atributosLinkExterno } from "../nucleo/plataforma.js";
import { classes } from "./util.js";

const RE_INLINE = /(\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|`([^`\n]+)`|\[([^\]\n]+)\]\(([^)\s]+)\))/g;

/** Converte marcação dentro de uma linha em lista de nós. */
export function inline(texto) {
  const partes = [];
  let ultimo = 0;
  let m;
  RE_INLINE.lastIndex = 0;
  while ((m = RE_INLINE.exec(texto)) !== null) {
    if (m.index > ultimo) partes.push(texto.slice(ultimo, m.index));
    if (m[2] !== undefined) partes.push(h("strong", null, m[2]));
    else if (m[3] !== undefined) partes.push(h("em", null, m[3]));
    else if (m[4] !== undefined) partes.push(h("code", null, m[4]));
    else {
      const atributos = atributosLinkExterno(m[6]);
      partes.push(atributos ? h("a", atributos, m[5]) : m[5]);
    }
    ultimo = m.index + m[0].length;
  }
  if (ultimo < texto.length) partes.push(texto.slice(ultimo));
  return partes;
}

const RE_TITULO = /^(#{1,4})\s+(.*)$/;
const RE_ITEM = /^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$/;
const RE_LINHA = /^\s*([-*_])(\s*\1){2,}\s*$/;
const RE_SEPARADOR_TABELA = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

function celulas(linha) {
  return linha
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

/**
 * Divide o texto em blocos. Exportada para teste.
 * @returns {({tipo: "titulo", nivel: number, texto: string} | {tipo: "paragrafo", texto: string} |
 *   {tipo: "lista", ordenada: boolean, itens: {texto: string, filhos: {ordenada: boolean, itens: {texto: string}[]} | null}[]} |
 *   {tipo: "citacao", texto: string} | {tipo: "linha"} | {tipo: "tabela", cabecalho: string[], linhas: string[][]})[]}
 */
export function blocos(markdown) {
  const linhas = String(markdown ?? "").replace(/\r\n?/g, "\n").split("\n");
  const saida = [];
  let i = 0;
  while (i < linhas.length) {
    const linha = linhas[i];
    if (!linha.trim()) {
      i += 1;
      continue;
    }
    const titulo = RE_TITULO.exec(linha);
    if (titulo) {
      saida.push({ tipo: "titulo", nivel: titulo[1].length, texto: titulo[2].replace(/\s+#+\s*$/, "").trim() });
      i += 1;
      continue;
    }
    if (RE_LINHA.test(linha)) {
      saida.push({ tipo: "linha" });
      i += 1;
      continue;
    }
    if (linha.includes("|") && i + 1 < linhas.length && RE_SEPARADOR_TABELA.test(linhas[i + 1]) && linhas[i + 1].includes("-")) {
      const cabecalho = celulas(linha);
      const corpo = [];
      i += 2;
      while (i < linhas.length && linhas[i].trim() && linhas[i].includes("|")) {
        corpo.push(celulas(linhas[i]));
        i += 1;
      }
      saida.push({ tipo: "tabela", cabecalho, linhas: corpo });
      continue;
    }
    if (/^\s*>/.test(linha)) {
      const partes = [];
      while (i < linhas.length && /^\s*>/.test(linhas[i])) {
        partes.push(linhas[i].replace(/^\s*>\s?/, ""));
        i += 1;
      }
      saida.push({ tipo: "citacao", texto: partes.join(" ").trim() });
      continue;
    }
    const item = RE_ITEM.exec(linha);
    if (item) {
      const recuoBase = item[1].length;
      const lista = { tipo: "lista", ordenada: /\d/.test(item[2]), itens: [] };
      while (i < linhas.length) {
        const atual = RE_ITEM.exec(linhas[i]);
        if (atual) {
          const recuo = atual[1].length;
          // Mudou o tipo de marcador no mesmo nível: é outra lista.
          if (recuo <= recuoBase + 1 && /\d/.test(atual[2]) !== lista.ordenada) break;
          if (recuo > recuoBase + 1 && lista.itens.length) {
            const pai = lista.itens[lista.itens.length - 1];
            if (!pai.filhos) pai.filhos = { ordenada: /\d/.test(atual[2]), itens: [] };
            pai.filhos.itens.push({ texto: atual[3].trim() });
          } else {
            lista.itens.push({ texto: atual[3].trim(), filhos: null });
          }
          i += 1;
          continue;
        }
        // Linha de continuação de um item (recuada e não vazia).
        if (linhas[i].trim() && /^\s{2,}/.test(linhas[i]) && lista.itens.length) {
          const ultimo = lista.itens[lista.itens.length - 1];
          const alvo = ultimo.filhos?.itens.length ? ultimo.filhos.itens[ultimo.filhos.itens.length - 1] : ultimo;
          alvo.texto += ` ${linhas[i].trim()}`;
          i += 1;
          continue;
        }
        break;
      }
      saida.push(lista);
      continue;
    }
    const partes = [];
    while (
      i < linhas.length &&
      linhas[i].trim() &&
      !RE_TITULO.test(linhas[i]) &&
      !RE_ITEM.test(linhas[i]) &&
      !RE_LINHA.test(linhas[i]) &&
      !/^\s*>/.test(linhas[i])
    ) {
      partes.push(linhas[i].trim());
      i += 1;
    }
    saida.push({ tipo: "paragrafo", texto: partes.join(" ") });
  }
  return saida;
}

function Lista({ ordenada, itens }) {
  return h(
    ordenada ? "ol" : "ul",
    null,
    itens.map((item, n) => h("li", { key: n }, inline(item.texto), item.filhos ? h(Lista, item.filhos) : null)),
  );
}

/**
 * @param {{texto: string, classe?: string, nivelInicial?: number}} props
 *   nivelInicial: nível do título HTML usado para "#" (padrão 2, porque a tela já tem o seu h1)
 */
export function Markdown({ texto, classe, nivelInicial = 2 }) {
  const lista = blocos(texto);
  return html`<div class=${classes("md", classe)} data-teste="markdown">
    ${lista.map((b, n) => {
      if (b.tipo === "titulo") return h(`h${Math.min(6, nivelInicial + b.nivel - 1)}`, { key: n }, inline(b.texto));
      if (b.tipo === "paragrafo") return h("p", { key: n }, inline(b.texto));
      if (b.tipo === "lista") return h(Lista, { key: n, ordenada: b.ordenada, itens: b.itens });
      if (b.tipo === "citacao") return h("blockquote", { key: n }, inline(b.texto));
      if (b.tipo === "linha") return h("hr", { key: n });
      return html`<div class="md-tabela" key=${n} tabindex="0" role="group" aria-label="Tabela">
        <table>
          <thead>
            <tr>${b.cabecalho.map((c, k) => html`<th key=${k} scope="col">${inline(c)}</th>`)}</tr>
          </thead>
          <tbody>
            ${b.linhas.map(
              (linha, r) => html`<tr key=${r}>
                ${b.cabecalho.map((_, k) => {
                  const celula = linha[k] ?? "";
                  return html`<td key=${k} class=${celula.length > 40 ? "md-celula-longa" : undefined}>${inline(celula)}</td>`;
                })}
              </tr>`,
            )}
          </tbody>
        </table>
      </div>`;
    })}
  </div>`;
}
