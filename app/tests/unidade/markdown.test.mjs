import test from "node:test";
import assert from "node:assert/strict";
import { blocos, inline, Markdown } from "../../js/ui/Markdown.js";

/** Achata uma árvore de nós em texto com marcas simples, para conferir o resultado. */
function achatar(no) {
  if (no === null || no === undefined || no === false) return "";
  if (typeof no === "string" || typeof no === "number") return String(no);
  if (Array.isArray(no)) return no.map(achatar).join("");
  if (typeof no.type === "function") return achatar(no.type(no.props));
  const filhos = achatar(no.props?.children);
  const href = no.props?.href ? ` href=${no.props.href}` : "";
  return `<${no.type}${href}>${filhos}</${no.type}>`;
}

test("blocos: títulos, parágrafos, listas, citação, linha e tabela", () => {
  const b = blocos(
    "# Relatório\n\nDois imóveis **novos**.\ncontinua aqui\n\n- um\n- dois\n  - dois a\n1. primeiro\n\n> cuidado\n\n---\n\n| Imóvel | Data |\n|---|---|\n| Sítio | 08/01 |\n",
  );
  assert.deepEqual(b.map((x) => x.tipo), ["titulo", "paragrafo", "lista", "lista", "citacao", "linha", "tabela"]);
  assert.equal(b[1].texto, "Dois imóveis **novos**. continua aqui");
  assert.equal(b[2].itens.length, 2);
  assert.equal(b[2].itens[1].filhos.itens[0].texto, "dois a");
  assert.equal(b[3].ordenada, true);
  assert.deepEqual(b[6].cabecalho, ["Imóvel", "Data"]);
  assert.deepEqual(b[6].linhas, [["Sítio", "08/01"]]);
});

test("inline: negrito, itálico, código e link https", () => {
  const html = achatar(inline("a **b** *c* `d` [e](https://exemplo.org/x) f"));
  assert.equal(html, "a <strong>b</strong> <em>c</em> <code>d</code> <a href=https://exemplo.org/x>e</a> f");
});

test("link que não é https vira texto; HTML nos dados aparece como texto", () => {
  assert.equal(achatar(inline("[x](javascript:alert)")), "x");
  assert.equal(achatar(inline("[x](data:text/html,oi)")), "x");
  assert.equal(achatar(inline("[x](http://exemplo.org)")), "x");
  const arvore = achatar(Markdown({ texto: "<img src=x onerror=alert(1)>\n\n<script>alert(1)</script>" }));
  assert.equal(arvore.includes("<img"), true, "o texto aparece literal dentro de um parágrafo");
  assert.match(arvore, /<p><img src=x onerror=alert\(1\)><\/p>/);
  assert.equal(/<script>alert\(1\)<\/script><\/p>/.test(arvore), true);
});

test("o título de nível 1 vira h2 por padrão; texto vazio não quebra", () => {
  assert.match(achatar(Markdown({ texto: "# Um\n## Dois" })), /<h2>Um<\/h2><h3>Dois<\/h3>/);
  assert.equal(achatar(Markdown({ texto: "" })), "<div></div>");
  assert.equal(achatar(Markdown({ texto: null })), "<div></div>");
});
