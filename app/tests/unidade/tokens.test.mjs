// Tokens de design: os dois blocos escuros são idênticos e os pares de texto têm contraste de 4,5:1.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../../css/tokens.css", import.meta.url), "utf8");

function bloco(seletor) {
  const inicio = css.indexOf(seletor + " {");
  assert.ok(inicio >= 0, `bloco ${seletor} não encontrado`);
  const abre = css.indexOf("{", inicio);
  const fecha = css.indexOf("}", abre);
  const declaracoes = new Map();
  for (const m of css.slice(abre + 1, fecha).matchAll(/(--[a-z0-9-]+|color-scheme)\s*:\s*([^;]+);/g)) {
    declaracoes.set(m[1], m[2].trim().replace(/\s+/g, " "));
  }
  return declaracoes;
}

const claro = bloco(":root");
const escuroSistema = bloco(':root:not([data-theme="light"])');
const escuroFixado = bloco(':root[data-theme="dark"]');

function rgb(valor) {
  const hex = /^#([0-9a-f]{6})$/i.exec(valor);
  if (hex) {
    const n = parseInt(hex[1], 16);
    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255, a: 1 };
  }
  const rgba = /^rgba?\(([^)]+)\)$/i.exec(valor);
  assert.ok(rgba, `cor não reconhecida: ${valor}`);
  const [r, g, b, a = "1"] = rgba[1].split(",").map((p) => p.trim());
  return { r: Number(r), g: Number(g), b: Number(b), a: Number(a) };
}

function sobre(frente, fundo) {
  const f = rgb(frente);
  const b = rgb(fundo);
  return {
    r: f.r * f.a + b.r * (1 - f.a),
    g: f.g * f.a + b.g * (1 - f.a),
    b: f.b * f.a + b.b * (1 - f.a),
    a: 1,
  };
}

function luminancia({ r, g, b }) {
  const canal = (v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b);
}

function contraste(a, b) {
  const [claroL, escuroL] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
  return (claroL + 0.05) / (escuroL + 0.05);
}

const ehCor = (valor) => /^#|^rgba?\(/.test(valor);

test("paleta clara tem os valores decididos pelo design", () => {
  const esperado = {
    "--papel": "#F6F8F5", "--superficie": "#FFFFFF", "--superficie-2": "#EDF2EC", "--tinta": "#14211B",
    "--tinta-2": "#4F5E55", "--tinta-3": "#7C8A81", "--linha": "#DCE4DD", "--mata": "#0F6B4F",
    "--mata-forte": "#0A4F3A", "--mata-suave": "#E1F0E8", "--ouro": "#B87A00", "--ouro-vivo": "#F0B429",
    "--critico": "#B8372D", "--atencao": "#B4610F", "--ok": "#23794A",
    "--raio-cartao": "20px", "--raio-controle": "14px", "--raio-pilula": "999px",
  };
  for (const [nome, valor] of Object.entries(esperado)) assert.equal(claro.get(nome), valor, nome);
  assert.equal(claro.get("color-scheme"), "light");
});

test("paleta escura tem os valores decididos pelo design", () => {
  const esperado = {
    "--papel": "#0E1512", "--superficie": "#161F1A", "--superficie-2": "#1D2922", "--tinta": "#E8EFE9",
    "--tinta-2": "#AFBDB3", "--tinta-3": "#7E8D83", "--linha": "#28362E", "--mata": "#4CC39A",
    "--mata-forte": "#7BD8B6", "--mata-suave": "#17352A", "--ouro": "#F0B429", "--ouro-vivo": "#F0B429",
    "--critico": "#F08A7E", "--atencao": "#F0A65A", "--ok": "#6DD39B",
  };
  for (const [nome, valor] of Object.entries(esperado)) assert.equal(escuroFixado.get(nome), valor, nome);
  assert.equal(escuroFixado.get("color-scheme"), "dark");
});

test("os dois blocos escuros são idênticos e cobrem todas as cores e sombras da paleta clara", () => {
  assert.deepEqual([...escuroSistema.entries()], [...escuroFixado.entries()]);
  for (const [nome, valor] of claro) {
    if (ehCor(valor) || nome.startsWith("--sombra")) assert.ok(escuroFixado.has(nome), `${nome} sem versão escura`);
  }
  for (const nome of escuroFixado.keys()) assert.ok(claro.has(nome), `${nome} só existe no tema escuro`);
});

const PARES_DE_TEXTO = [
  ["--tinta", "--papel"], ["--tinta", "--superficie"], ["--tinta", "--superficie-2"], ["--tinta", "--mata-suave"],
  ["--tinta-2", "--papel"], ["--tinta-2", "--superficie"], ["--tinta-2", "--superficie-2"], ["--tinta-2", "--mata-suave"],
  ["--mata", "--papel"], ["--mata", "--superficie"], ["--mata-forte", "--mata-suave"],
  ["--sobre-mata", "--mata"], ["--sobre-ouro", "--ouro-vivo"],
  ["--ouro-texto", "--ouro-suave"], ["--ouro-texto", "--superficie"],
  ["--critico-texto", "--critico-suave"], ["--critico-texto", "--superficie"], ["--critico", "--superficie"],
  ["--atencao-texto", "--atencao-suave"], ["--atencao-texto", "--superficie"],
  ["--ok-texto", "--ok-suave"], ["--ok-texto", "--superficie"], ["--ok", "--superficie"],
  ["--aviso-texto", "--aviso-fundo"], ["--aviso-acao", "--aviso-fundo"],
  // quadros com texto comum e link sobre fundo de apoio ou de atenção (ex.: "No site do leiloeiro", na tela do imóvel)
  ["--tinta", "--atencao-suave"], ["--tinta-2", "--atencao-suave"], ["--mata-forte", "--superficie-2"], ["--mata-forte", "--atencao-suave"],
];

/** Elementos gráficos (ícones, contorno de campos, município em destaque e ponto da sede) pedem 3:1. */
const PARES_GRAFICOS = [
  ["--tinta-3", "--papel"], ["--tinta-3", "--superficie"], ["--mapa-destaque", "--mapa-terra"],
  ["--mapa-sede", "--mapa-destaque"], ["--mapa-capital", "--mapa-terra"],
  ["--ok", "--superficie-2"], ["--atencao", "--atencao-suave"],
];

for (const [nomeTema, tema] of [["claro", claro], ["escuro", escuroFixado]]) {
  test(`contraste de texto de 4,5:1 no tema ${nomeTema}`, () => {
    for (const [frente, fundo] of PARES_DE_TEXTO) {
      const c = contraste(rgb(tema.get(frente)), rgb(tema.get(fundo)));
      assert.ok(c >= 4.5, `${frente} sobre ${fundo}: ${c.toFixed(2)}`);
    }
  });

  test(`contraste de elementos gráficos de 3:1 no tema ${nomeTema}`, () => {
    for (const [frente, fundo] of PARES_GRAFICOS) {
      const c = contraste(rgb(tema.get(frente)), rgb(tema.get(fundo)));
      assert.ok(c >= 3, `${frente} sobre ${fundo}: ${c.toFixed(2)}`);
    }
  });

  test(`texto sobre o vidro da vinheta continua legível no tema ${nomeTema}`, () => {
    for (const fundo of ["--mapa-fundo", "--mapa-terra", "--mapa-destaque"]) {
      const vidro = sobre(tema.get("--vidro"), tema.get(fundo));
      const c = contraste(rgb(tema.get("--tinta")), vidro);
      assert.ok(c >= 4.5, `--tinta sobre vidro em ${fundo}: ${c.toFixed(2)}`);
    }
  });
}
