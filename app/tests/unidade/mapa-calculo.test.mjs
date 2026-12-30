// Contas do mapa da tela Explorar. Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { prepararMapa } from "../../js/nucleo/mapa.js";
import {
  ESCALA_DE_ENQUADRE,
  ESCALA_MAXIMA,
  agruparPorMunicipio,
  aproximarEm,
  caixaDaCapital,
  cabeNaVertical,
  enquadrar,
  escalaDaBolha,
  escalaDoNivel,
  escalaMinima,
  juntarBolhas,
  limitarEscala,
  limitarVista,
  lugarDaBolha,
  nivelDaEscala,
  nomeDaBolha,
  nomesSemColisao,
  desviosDosNomes,
  caixasDosNomes,
  rotulosDosCirculos,
  vistaDoAgrupamento,
  vistaSemBolhaCoberta,
} from "../../js/telas/explorar/mapa-calculo.js";

const mapa = prepararMapa(JSON.parse(readFileSync(new URL("../../ref/sp-mapa.json", import.meta.url), "utf8")));
const quadro = { largura: 328, altura: 380 };
const ATIBAIA = 3504107;
const pontos = mapa.formas.map((f, i) => ({ ibge: f.i, nome: `M${f.i}`, quantidade: i % 7 === 0 ? 12 : 1, x: f.x, y: f.y }));
const maisPrimeiro = [...pontos].sort((a, b) => b.quantidade - a.quantidade);
const perto = (a, b, folga = 1e-6) => assert.ok(Math.abs(a - b) <= folga, `${a} longe de ${b}`);

test("agrupa por município, em ordem de quantidade e de distância, e conta à parte os sem município", () => {
  const { grupos, semMunicipio } = agruparPorMunicipio(
    [
      { ibge: 2, municipio: "Beta", dist_capital_km: 30 },
      { ibge: 1, municipio: "Ávila" },
      { ibge: 3, municipio: "Gama", dist_capital_km: 80 },
      { ibge: 3, municipio: "Gama" },
      { ibge: null },
      {},
      { ibge: 999, municipio: "Fora da malha" },
    ],
    { existe: (i) => i < 10, nomeMunicipio: (i) => (i === 3 ? "Gama do Sul" : undefined) },
  );
  assert.deepEqual(
    grupos.map((g) => [g.ibge, g.nome, g.quantidade, g.km]),
    [
      [3, "Gama do Sul", 2, 80],
      [2, "Beta", 1, 30],
      [1, "Ávila", 1, null],
    ],
  );
  assert.equal(semMunicipio, 3);
  assert.deepEqual(agruparPorMunicipio(undefined), { grupos: [], semMunicipio: 0 });
});

test("o tamanho da bolha cresce por faixa", () => {
  assert.deepEqual([1, 2, 4, 5, 9, 10, 24, 25, 600].map((n) => escalaDaBolha(n).faixa), [1, 2, 2, 3, 3, 4, 4, 5, 5]);
  const d = [1, 3, 7, 15, 80].map((n) => escalaDaBolha(n).diametro);
  assert.deepEqual([...d].sort((a, b) => a - b), d);
});

test("nenhum imóvel some ao juntar bolhas, e as que ficam guardam 44 px entre si", () => {
  const total = pontos.reduce((s, p) => s + p.quantidade, 0);
  for (const escala of [0.33, 0.8, 2, 5]) {
    const bolhas = juntarBolhas(maisPrimeiro, escala);
    assert.equal(bolhas.reduce((s, b) => s + b.quantidade, 0), total);
    assert.equal(bolhas.reduce((s, b) => s + b.membros.length, 0), 645);
    for (let i = 0; i < bolhas.length; i += 1) {
      for (let j = 0; j < i; j += 1) {
        const px = Math.hypot(bolhas[i].x - bolhas[j].x, bolhas[i].y - bolhas[j].y) * escala;
        assert.ok(px >= 44, `escala ${escala}: ${px}px`);
      }
    }
  }
  assert.ok(juntarBolhas(maisPrimeiro, 0.33).length < juntarBolhas(maisPrimeiro, 2).length);
});

test("juntar não altera os pontos recebidos; o conjunto mostra a contagem, e um município só, o nome", () => {
  const a = { ibge: 1, nome: "Atibaia", quantidade: 3, x: 10, y: 10 };
  const b = { ibge: 2, nome: "Jarinu", quantidade: 1, x: 12, y: 10 };
  const [junta, ...resto] = juntarBolhas([a, b], 1);
  assert.equal(resto.length, 0);
  assert.equal(a.quantidade, 3);
  assert.equal(junta.quantidade, 4);
  assert.equal(nomeDaBolha(junta), "4 imóveis");
  assert.equal(lugarDaBolha(junta), "Atibaia e mais 1 município");
  const [sozinha] = juntarBolhas([a], 1);
  assert.deepEqual([nomeDaBolha(sozinha), lugarDaBolha(sozinha)], ["Atibaia", "Atibaia"]);
  assert.equal(juntarBolhas([a, b], 40).length, 2);
});

test("nomes: embaixo da bolha; o que cobriria outro vai para o lado livre ou some, e reservas são respeitadas", () => {
  const bolhas = juntarBolhas(
    [
      { ibge: 1, nome: "Bragança Paulista", quantidade: 9, x: 0, y: 0 },
      { ibge: 2, nome: "Joanópolis", quantidade: 1, x: 50, y: 0 },
      { ibge: 3, nome: "Avaré", quantidade: 1, x: 400, y: 0 },
    ],
    1,
  );
  assert.deepEqual([...nomesSemColisao(bolhas, 1)], [[1, "baixo"], [3, "baixo"], [2, "direita"]]);
  assert.equal(nomesSemColisao(bolhas, 1, [[380, 10, 420, 30]]).get(3), "cima");
  const varios = bolhas.map((b) => (b.ibge === 2 ? { ...b, membros: [{}, {}] } : b));
  assert.equal(nomesSemColisao(varios, 1).has(2), false, "a contagem de vários municípios só fica embaixo");
  assert.equal(nomesSemColisao(bolhas, 1, [[300, -40, 500, 40]]).has(3), false, "sem lugar nenhum, fica sem nome");
});

test("nome perto da borda anda para dentro do quadro, sem cobrir bolha vizinha", () => {
  const bolha = (ibge, x, y, nome = "Caraguatatuba") => ({ ibge, nome, quantidade: 1, x, y, membros: [{}] });
  const caixa = { largura: 300, altura: 300 };
  const vista = { cx: 150, cy: 150, escala: 1 };
  const bolhas = [bolha(1, 280, 100), bolha(2, 20, 100), bolha(3, 150, 200), bolha(4, 305, 100), bolha(5, 600, 100)];
  const desvios = desviosDosNomes(bolhas, new Map([1, 2, 3, 4, 5].map((i) => [i, "baixo"])), vista, caixa);
  assert.ok(desvios[1] < 0 && desvios[2] > 0);
  assert.deepEqual([3 in desvios, desvios[4], 5 in desvios], [false, null, false]);
  const caixas = caixasDosNomes(bolhas, new Map([[1, "baixo"], [2, "cima"]]), desvios, vista, caixa);
  assert.ok(caixas.length === 2 && caixas.every(([x0, , x1]) => x0 >= 5 && x1 <= 295), JSON.stringify(caixas));
  assert.equal(desviosDosNomes([bolha(1, 280, 100), bolha(5, 200, 125)], new Map([[1, "baixo"]]), vista, caixa)[1], null);
  assert.equal(desviosDosNomes([bolha(1, 280, 100)], new Map([[1, "direita"]]), vista, caixa)[1], null, "ao lado, cortado pela borda");
  assert.equal(desviosDosNomes([bolha(1, 150, 20)], new Map([[1, "cima"]]), vista, caixa)[1], null, "em cima, cortado pela borda");
  assert.deepEqual(desviosDosNomes([bolha(1, 280, 100)], new Map([[1, "esquerda"]]), vista, caixa), {});
});

test("níveis: a escala do nível nunca passa da escala real", () => {
  for (const escala of [0.3, 0.5, 1, 1.1, 3.7, 16]) {
    const base = escalaDoNivel(nivelDaEscala(escala));
    assert.ok(base <= escala + 1e-6 && base * 1.2 > escala);
  }
});

test("limites de zoom: o estado inteiro é o mínimo", () => {
  const minima = escalaMinima(mapa, quadro);
  assert.ok(mapa.largura * minima <= quadro.largura && mapa.altura * minima <= quadro.altura);
  assert.equal(limitarEscala(0, minima), minima);
  assert.equal(limitarEscala(NaN, minima), minima);
  assert.equal(limitarEscala(1000, minima), ESCALA_MAXIMA);
  const v = limitarVista({ cx: -5000, cy: 9000, escala: 0.001 }, mapa, quadro);
  perto(v.escala, minima);
  perto(v.cx, mapa.largura / 2);
  perto(v.cy, mapa.altura / 2);
  assert.equal(cabeNaVertical(v.escala, mapa, quadro), true);
  assert.equal(cabeNaVertical(4, mapa, quadro), false);
});

test("arrastar para longe para perto da borda, sem perder o estado de vista", () => {
  const v = limitarVista({ cx: 9000, cy: -9000, escala: 4 }, mapa, quadro);
  assert.ok(v.cx - quadro.largura / 8 < mapa.largura);
  assert.ok(v.cy + quadro.altura / 8 > 0);
});

test("enquadrar mostra todos os pontos e não aproxima demais um só", () => {
  const alguns = pontos.slice(0, 40);
  const v = enquadrar(alguns, mapa, quadro);
  for (const p of alguns) {
    const x = (p.x - v.cx) * v.escala + quadro.largura / 2;
    const y = (p.y - v.cy) * v.escala + quadro.altura / 2;
    assert.ok(x > 0 && x < quadro.largura && y > 0 && y < quadro.altura);
  }
  assert.equal(enquadrar([mapa.porIbge.get(ATIBAIA)], mapa, quadro).escala, ESCALA_DE_ENQUADRE);
  perto(enquadrar([], mapa, quadro).escala, escalaMinima(mapa, quadro));
});

test("aproximar mantém parado o ponto sob o dedo", () => {
  const v = { cx: 700, cy: 430, escala: 2 };
  const [px, py] = [90, 250];
  const n = aproximarEm(v, 1.5, px, py, mapa, quadro);
  perto(n.escala, 3);
  perto(v.cx + (px - quadro.largura / 2) / v.escala, n.cx + (px - quadro.largura / 2) / n.escala);
  perto(v.cy + (py - quadro.altura / 2) / v.escala, n.cy + (py - quadro.altura / 2) / n.escala);
  assert.equal(aproximarEm({ ...v, escala: ESCALA_MAXIMA }, 2, px, py, mapa, quadro).escala, ESCALA_MAXIMA);
});

test("tocar em uma bolha de vários municípios sempre aproxima até separar ou chegar ao limite", () => {
  let vista = enquadrar(pontos, mapa, quadro);
  let bolha = juntarBolhas(maisPrimeiro, vista.escala).find((b) => b.membros.length > 1);
  for (let i = 0; i < 12 && bolha?.membros.length > 1 && vista.escala < ESCALA_MAXIMA; i += 1) {
    const proxima = vistaDoAgrupamento(bolha, vista, mapa, quadro);
    assert.ok(proxima.escala > vista.escala);
    vista = proxima;
    bolha = juntarBolhas(maisPrimeiro, vista.escala).find((b) => b.ibge === bolha.ibge);
  }
  assert.ok(!bolha || bolha.membros.length === 1 || vista.escala === ESCALA_MAXIMA);
});

test("rótulos dos círculos ficam à vista, na distância certa e longe das bolhas", () => {
  const vista = enquadrar(pontos, mapa, quadro);
  const livres = rotulosDosCirculos(mapa.capital, mapa.kmPorUnidade, [], vista, quadro);
  assert.deepEqual(livres.map((r) => r.km), [100, 150, 200]);
  for (const r of livres) perto(Math.hypot(r.x - mapa.capital.x, r.y - mapa.capital.y) * mapa.kmPorUnidade, r.km, 0.01);
  const bolhas = [{ x: livres[0].x, y: livres[0].y }];
  const desviado = rotulosDosCirculos(mapa.capital, mapa.kmPorUnidade, bolhas, vista, quadro)[0];
  assert.notDeepEqual([desviado.x, desviado.y], [livres[0].x, livres[0].y]);
  const fechada = { cx: mapa.capital.x, cy: mapa.capital.y, escala: ESCALA_MAXIMA };
  assert.deepEqual(rotulosDosCirculos(mapa.capital, mapa.kmPorUnidade, [], fechada, quadro), []);
});

test("a capital só aparece quando nenhuma bolha passa por cima", () => {
  const capital = { x: 100, y: 100 };
  const bolha = (x) => juntarBolhas([{ ibge: 1, nome: "A", quantidade: 1, x, y: 100 }], 1);
  assert.equal(caixaDaCapital(capital, bolha(120), 1), null);
  assert.deepEqual(caixaDaCapital(capital, bolha(200), 1), [64, 94, 136, 124]);
});

test("o enquadramento automático não deixa bolha debaixo dos botões de zoom", () => {
  const controles = { largura: 62, altura: 150 };
  const naZona = (vista, p) => {
    const x = (p.x - vista.cx) * vista.escala + quadro.largura / 2;
    const y = (p.y - vista.cy) * vista.escala + quadro.altura / 2;
    return x > quadro.largura - controles.largura - 26 && y < controles.altura + 26;
  };
  const cantos = [
    { x: 600, y: 300 },
    { x: 700, y: 400 },
  ];
  const enquadrarEm = (q) => enquadrar(cantos, mapa, q, { margem: 22 });
  // Bolha no canto de baixo à esquerda da área: longe dos botões, vale a primeira conta.
  const longe = [{ x: 600, y: 400 }];
  assert.deepEqual(vistaSemBolhaCoberta(enquadrarEm, longe, mapa, quadro, controles), enquadrarEm(quadro));
  // Bolha no canto de cima à direita: a primeira conta a põe debaixo dos botões.
  const noCanto = [...longe, { x: 700, y: 300 }];
  assert.ok(naZona(enquadrarEm(quadro), noCanto[1]), "o caso do teste precisa começar com a bolha coberta");
  const vista = vistaSemBolhaCoberta(enquadrarEm, noCanto, mapa, quadro, controles);
  assert.ok(!noCanto.some((p) => naZona(vista, p)), "nenhuma bolha debaixo dos botões");
  assert.ok(vista.escala < enquadrarEm(quadro).escala, "a área fica um pouco menor para caber ao lado dos botões");
  for (const p of [...cantos, ...noCanto]) {
    const x = (p.x - vista.cx) * vista.escala + quadro.largura / 2;
    const y = (p.y - vista.cy) * vista.escala + quadro.altura / 2;
    assert.ok(x >= 20 && x <= quadro.largura - controles.largura && y >= 20 && y <= quadro.altura - 20, `(${p.x}, ${p.y}) fora da parte livre do quadro`);
  }
  // Sem bolhas, nada a evitar.
  assert.deepEqual(vistaSemBolhaCoberta(enquadrarEm, [], mapa, quadro, controles), enquadrarEm(quadro));
  // Estado inteiro à vista: não há para onde levar a bolha, fica a primeira conta.
  const estado = (q) => enquadrar([], mapa, q);
  const noNordeste = [{ x: mapa.largura * 0.8, y: mapa.altura * 0.1 }];
  assert.ok(naZona(estado(quadro), noNordeste[0]));
  assert.deepEqual(vistaSemBolhaCoberta(estado, noNordeste, mapa, quadro, controles), estado(quadro));
  // Quadro estreito demais para abrir mão da faixa dos botões: fica a primeira conta.
  const estreito = { largura: 200, altura: 380 };
  const emEstreito = (q) => enquadrar(cantos, mapa, q, { margem: 22 });
  assert.deepEqual(vistaSemBolhaCoberta(emEstreito, [{ x: 700, y: 300 }], mapa, estreito, controles), emEstreito(estreito));
});
