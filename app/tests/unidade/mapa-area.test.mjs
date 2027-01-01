// Geometria da busca no mapa: contornos, divisas, município sob um ponto e nomes das regiões.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { prepararMapa, prepararMunicipios } from "../../js/nucleo/mapa.js";
import {
  aneisDoCaminho,
  contornoDe,
  divisasEntre,
  emLinhasContinuas,
  formasDe,
  ALTURA_DO_ROTULO,
  larguraDoNumero,
  larguraDoRotulo,
  lugarDoGrupo,
  municipioEm,
  rotulosDasRegioes,
} from "../../js/telas/explorar/mapa-area.js";
import { regioesDoEstado } from "../../js/telas/explorar/mapa-busca-calculo.js";

const ler = (nome) => JSON.parse(readFileSync(new URL(`../../ref/${nome}`, import.meta.url), "utf8"));
const mapa = prepararMapa(ler("sp-mapa.json"));
const municipios = prepararMunicipios(ler("municipios.json"));
const regioes = regioesDoEstado(municipios);
const ATIBAIA = 3504107;
const SAO_PAULO = 3550308;

const trechosDe = (d) => (d.match(/M/g) ?? []).length;

/** Malha de brinquedo: dois quadrados vizinhos (1 e 2) e um terceiro afastado (3). */
const brinquedo = prepararMapa({
  viewBox: [100, 100],
  capital: { x: 5, y: 5 },
  km_por_unidade: 1,
  formas: [
    { i: 1, x: 5, y: 5, d: "M0,0L10,0L10,10L0,10Z" },
    { i: 2, x: 15, y: 5, d: "M10,0L20,0L20,10L10,10Z" },
    { i: 3, x: 45, y: 5, d: "M40,0L50,0L50,10L40,10Z" },
  ],
});

test("os anéis de um caminho saem na ordem, com as ilhas separadas", () => {
  assert.deepEqual(aneisDoCaminho("M0,0L10,0L10,10ZM20,20L30,20L30,30L20,30Z"), [
    [
      [0, 0],
      [10, 0],
      [10, 10],
    ],
    [
      [20, 20],
      [30, 20],
      [30, 30],
      [20, 30],
    ],
  ]);
  assert.deepEqual(aneisDoCaminho(""), []);
  assert.deepEqual(aneisDoCaminho("M0,0L1,1"), [], "dois pontos não fecham um anel");
});

test("o contorno de vizinhos não inclui a divisa entre eles", () => {
  assert.equal(trechosDe(contornoDe(brinquedo, (i) => i === 1)), 4);
  assert.equal(trechosDe(contornoDe(brinquedo, (i) => i === 1 || i === 2)), 6, "a divisa comum some");
  assert.equal(trechosDe(contornoDe(brinquedo, () => true)), 10);
  assert.equal(contornoDe(brinquedo, () => false), "");
  assert.ok(!contornoDe(brinquedo, (i) => i !== 3).includes("M10,0L10,10"));
});

test("as divisas entre grupos são só os trechos de dois donos de grupos diferentes", () => {
  assert.equal(divisasEntre(brinquedo, (i) => (i === 1 ? "a" : "b")), "M10,0L10,10");
  assert.equal(divisasEntre(brinquedo, () => "a"), "", "um grupo só não tem divisa interna");
});

test("as formas de quem passa no teste saem em um caminho só", () => {
  assert.equal(formasDe(brinquedo, (i) => i !== 2), "M0,0L10,0L10,10L0,10ZM40,0L50,0L50,10L40,10Z");
  assert.equal(formasDe(brinquedo, () => false), "");
});

test("o município sob o ponto: dentro, na vizinha, no vão e fora", () => {
  assert.equal(municipioEm(brinquedo, 5, 5).i, 1);
  assert.equal(municipioEm(brinquedo, 15, 5).i, 2);
  assert.equal(municipioEm(brinquedo, 30, 5), null);
  assert.equal(municipioEm(brinquedo, -1, 5), null);
  assert.equal(municipioEm(brinquedo, Number.NaN, 5), null);
});

test("um buraco em uma forma não é dela", () => {
  const comBuraco = prepararMapa({
    viewBox: [100, 100],
    capital: { x: 1, y: 1 },
    km_por_unidade: 1,
    formas: [{ i: 7, x: 2, y: 2, d: "M0,0L30,0L30,30L0,30ZM10,10L20,10L20,20L10,20Z" }],
  });
  assert.equal(municipioEm(comBuraco, 2, 2).i, 7);
  assert.equal(municipioEm(comBuraco, 15, 15), null);
});

test("os trechos soltos de um contorno viram linhas contínuas, para o traço interrompido", () => {
  // Um quadrado: quatro trechos soltos viram uma volta fechada de quatro pontos.
  const quadrado = emLinhasContinuas(contornoDe(brinquedo, (i) => i === 1));
  assert.equal(trechosDe(quadrado), 1);
  assert.ok(quadrado.endsWith("Z"));
  assert.equal(aneisDoCaminho(quadrado)[0].length, 4);
  // Dois vizinhos: uma volta só, de seis pontos, sem a divisa comum. Com o afastado, duas voltas.
  const dupla = emLinhasContinuas(contornoDe(brinquedo, (i) => i === 1 || i === 2));
  assert.equal(trechosDe(dupla), 1);
  assert.equal(aneisDoCaminho(dupla)[0].length, 6);
  assert.equal(trechosDe(emLinhasContinuas(contornoDe(brinquedo, () => true))), 2);
  assert.equal(emLinhasContinuas(""), "");
  // Linha aberta, com os trechos fora de ordem e pega pelo meio: sai inteira, de ponta a ponta, sem fechar.
  assert.equal(emLinhasContinuas("M1,0L2,0M0,0L1,0M3,0L2,0"), "M0,0L1,0L2,0L3,0");
  assert.equal(emLinhasContinuas("M5,5L6,6"), "M5,5L6,6");
  // Na malha do estado: poucas voltas por região (o continente e as ilhas), todas fechadas, e os mesmos trechos.
  const trechosSoltos = (d) =>
    [...d.matchAll(/M([^ML]+)L([^MLZ]+)/g)].map((m) => [m[1], m[2]].sort().join("|")).sort();
  const trechosDasVoltas = (d) =>
    (d.match(/M[^M]+/g) ?? [])
      .flatMap((volta) => {
        const pontos = volta.replace(/^M|Z$/g, "").split("L");
        const pares = pontos.map((p, k) => [p, pontos[(k + 1) % pontos.length]]);
        return (volta.endsWith("Z") ? pares : pares.slice(0, -1)).map((par) => par.sort().join("|"));
      })
      .sort();
  for (const regiao of regioes) {
    const dentro = new Set(regiao.ibges);
    const solto = contornoDe(mapa, (ibge) => dentro.has(ibge));
    const emendado = emLinhasContinuas(solto);
    const voltas = emendado.match(/M[^M]+/g);
    assert.ok(voltas.length <= 12, `${regiao.nome}: ${voltas.length} subcaminhos no contorno emendado (eram ${trechosDe(solto)})`);
    assert.ok(voltas.every((volta) => volta.endsWith("Z")), `${regiao.nome}: o contorno de uma região é feito de voltas fechadas`);
    assert.deepEqual(trechosDasVoltas(emendado), trechosSoltos(solto), `${regiao.nome}: o contorno emendado tem os mesmos trechos`);
  }
});

test("na malha do estado a borda tem 343 trechos e cada sede cai no seu município", () => {
  assert.equal(trechosDe(contornoDe(mapa, () => true)), 343);
  let certos = 0;
  for (const forma of mapa.formas) if (municipioEm(mapa, forma.x, forma.y)?.i === forma.i) certos += 1;
  // A sede é o ponto de referência do IBGE: depois da simplificação da malha, quase todas continuam dentro.
  assert.ok(certos >= 640, `só ${certos} de 645 sedes caíram no próprio município`);
  assert.equal(municipioEm(mapa, mapa.capital.x, mapa.capital.y).i, SAO_PAULO);
  assert.equal(municipioEm(mapa, 2, 2), null, "o canto do desenho fica fora do estado");
});

test("as 15 regiões têm contorno fechado, lugar dentro delas e divisas com as vizinhas", () => {
  assert.equal(regioes.length, 15);
  const regiaoDe = (ibge) => municipios.porIbge.get(ibge)?.mesorregiao;
  let somaDosContornos = 0;
  for (const regiao of regioes) {
    const dentro = new Set(regiao.ibges);
    const contorno = contornoDe(mapa, (ibge) => dentro.has(ibge));
    assert.ok(trechosDe(contorno) > 20, `contorno de ${regiao.nome}`);
    somaDosContornos += trechosDe(contorno);
    const lugar = lugarDoGrupo(mapa, regiao.ibges);
    assert.ok(lugar, `lugar de ${regiao.nome}`);
    assert.equal(regiaoDe(municipioEm(mapa, lugar.x, lugar.y)?.i), regiao.nome, `o nome de ${regiao.nome} cai dentro dela`);
    const [x0, y0, x1, y1] = lugar.caixa;
    assert.ok(x0 < lugar.x && lugar.x < x1 && y0 < lugar.y && lugar.y < y1);
  }
  // Cada divisa entre regiões aparece no contorno das duas; a borda do estado, no de uma só.
  const divisas = trechosDe(divisasEntre(mapa, regiaoDe));
  assert.ok(divisas > 300, `vieram ${divisas} trechos de divisa`);
  assert.equal(somaDosContornos, 2 * divisas + 343);
});

test("o lugar de um grupo vazio ou fora da malha é nulo; o de um município é a sede dele", () => {
  assert.equal(lugarDoGrupo(mapa, []), null);
  assert.equal(lugarDoGrupo(mapa, [3300100]), null);
  const atibaia = mapa.porIbge.get(ATIBAIA);
  const lugar = lugarDoGrupo(mapa, [ATIBAIA, 3300100]);
  assert.equal(lugar.x, atibaia.x);
  assert.equal(lugar.y, atibaia.y);
  assert.deepEqual([...lugar.caixa], [...atibaia.caixa]);
  assert.deepEqual(lugar.alternativas, []);
  // As reservas são outras sedes do grupo, da mais central à mais afastada, sem repetir a principal.
  const macro = regioes.find((r) => r.nome === "Macro Metropolitana Paulista");
  const daRegiao = lugarDoGrupo(mapa, macro.ibges);
  assert.equal(daRegiao.alternativas.length, Math.min(24, macro.ibges.length - 1));
  const sedes = new Set(macro.ibges.map((i) => `${mapa.porIbge.get(i).x},${mapa.porIbge.get(i).y}`));
  for (const p of daRegiao.alternativas) assert.ok(sedes.has(`${p.x},${p.y}`));
  assert.ok(!daRegiao.alternativas.some((p) => p.x === daRegiao.x && p.y === daRegiao.y));
});

const caixaDoRotulo = (r, escala) => {
  const largura = r.curto ? larguraDoNumero(r.quantidade) : larguraDoRotulo(r.nome, r.quantidade);
  return [r.x * escala - largura / 2, r.y * escala - ALTURA_DO_ROTULO / 2, r.x * escala + largura / 2, r.y * escala + ALTURA_DO_ROTULO / 2];
};
const seCobrem = (a, b) => a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];

test("os rótulos das regiões não se cobrem: primeiro o número de todas, depois os nomes que couberem", () => {
  const perto = [
    { chave: "a", nome: "Campinas", x: 100, y: 100, quantidade: 3, ativa: false },
    { chave: "b", nome: "Piracicaba", x: 104, y: 100, quantidade: 9, ativa: false },
    { chave: "c", nome: "Bauru", x: 300, y: 300, quantidade: 1, ativa: false },
  ];
  // Escala 1: Campinas e Piracicaba estão a 4 px uma da outra. A de mais imóveis fica com o lugar.
  const apertado = rotulosDasRegioes(perto, 1);
  assert.deepEqual(
    apertado.map((r) => [r.chave, r.curto, r.x, r.y]),
    [
      ["b", false, 104, 100],
      ["c", false, 300, 300],
    ],
  );
  // Sem lugar ali nem para o número, vale um lugar de reserva da região; o nome não cabe ao lado da vizinha.
  const comReserva = rotulosDasRegioes([{ ...perto[0], alternativas: [{ x: 100, y: 60 }] }, perto[1]], 1, { janela: [40, 0, 170, 200] });
  assert.deepEqual(
    comReserva.map((r) => [r.chave, r.curto, r.x, r.y]),
    [
      ["b", false, 104, 100],
      ["a", true, 100, 60],
    ],
  );
  // Vizinhas com um pouco de folga: os nomes deslizam cada um para o seu lado e cabem os dois.
  const lado = rotulosDasRegioes([perto[0], { ...perto[1], x: 150 }], 1);
  assert.deepEqual(lado.map((r) => [r.chave, r.curto]), [["b", false], ["a", false]]);
  const [cb, ca] = lado.map((r) => caixaDoRotulo(r, 1));
  assert.ok(!seCobrem(ca, cb));
  assert.ok(ca[0] <= 100 && 100 <= ca[2] && cb[0] <= 150 && 150 <= cb[2], "o ponto de cada região continua sob o rótulo dela");
  // Três em fila: a do meio fica só com o número.
  const fila = rotulosDasRegioes(
    [perto[0], { ...perto[1], x: 150 }, { chave: "d", nome: "Dracena", x: 50, y: 100, quantidade: 5, ativa: false }],
    1,
  );
  assert.deepEqual(Object.fromEntries(fila.map((r) => [r.chave, r.curto])), { b: false, d: false, a: true });
  // Bem aproximado, todas com o nome.
  assert.ok(rotulosDasRegioes(perto, 40).every((r) => !r.curto));
  assert.equal(rotulosDasRegioes(perto, 40).length, 3);
  // A região marcada escolhe primeiro, mesmo com menos imóveis.
  const marcada = rotulosDasRegioes([{ ...perto[0], ativa: true }, perto[1]], 1);
  assert.deepEqual(marcada.map((r) => [r.chave, r.curto]), [["a", false]]);
});

test("o nome da região marcada fica onde as vizinhas guardam o número delas", () => {
  const porChave = (rotulos) => Object.fromEntries(rotulos.map((r) => [r.chave, [r.curto, r.x, r.y]]));
  // Centrado no ponto, o nome de Campinas cobriria o número da vizinha, que não tem lugar de reserva.
  const campinas = { chave: "c", nome: "Campinas", x: 100, y: 100, quantidade: 1, ativa: true };
  const vizinha = { chave: "p", nome: "Piracicaba", x: 140, y: 100, quantidade: 3, ativa: false };
  assert.equal(larguraDoRotulo("Campinas", 1), 100);
  // A janela é estreita demais para o nome da vizinha: ela fica com o número, e o nome de Campinas desliza.
  const rotulos = rotulosDasRegioes([campinas, vizinha], 1, { janela: [0, 80, 160, 120] });
  assert.deepEqual(porChave(rotulos), { c: [false, 60, 100], p: [true, 140, 100] });
  assert.ok(!seCobrem(...rotulos.map((r) => caixaDoRotulo(r, 1))));
  const doNome = caixaDoRotulo(rotulos.find((r) => r.chave === "c"), 1);
  assert.ok(doNome[0] <= 100 && 100 <= doNome[2], "o ponto de Campinas continua sob o nome");
  // Com a vizinha logo abaixo do ponto, não há deslize que a poupe: o nome sobe um pouco.
  const colada = rotulosDasRegioes([campinas, { ...vizinha, x: 100, y: 122 }], 1, { janela: [50, 60, 150, 140] });
  assert.deepEqual(porChave(colada), { c: [false, 100, 91], p: [true, 100, 122] });
  assert.ok(!seCobrem(...colada.map((r) => caixaDoRotulo(r, 1))));
  // Sem saída nenhuma, a escolha da pessoa vence: o nome fica no ponto e a vizinha perde o número.
  const semSaida = rotulosDasRegioes([campinas, { ...vizinha, x: 100, y: 104 }], 1);
  assert.deepEqual(porChave(semSaida), { c: [false, 100, 100] });
  // Entre tirar o número de uma região com imóveis e o de uma vazia, sai o da vazia.
  const vazia = { chave: "v", nome: "Vazia", x: 140, y: 100, quantidade: 0, ativa: false };
  const escolha = rotulosDasRegioes([campinas, { ...vizinha, x: 60, quantidade: 4 }, vazia], 1, { janela: [0, 80, 200, 120] });
  assert.deepEqual(porChave(escolha), { c: [false, 140, 100], p: [true, 60, 100] });
  // Duas marcadas vizinhas: as duas com o nome, cada um para o seu lado.
  const duas = rotulosDasRegioes([campinas, { ...vizinha, x: 190, ativa: true }], 1);
  assert.deepEqual(Object.fromEntries(duas.map((r) => [r.chave, r.curto])), { c: false, p: false });
  assert.ok(!seCobrem(...duas.map((r) => caixaDoRotulo(r, 1))));
  for (const [r, x] of [[duas.find((d) => d.chave === "c"), 100], [duas.find((d) => d.chave === "p"), 190]]) {
    const caixa = caixaDoRotulo(r, 1);
    assert.ok(caixa[0] <= x && x <= caixa[2], `o ponto de ${r.nome} continua sob o nome`);
  }
});

test("um número toma o lugar do da vizinha quando ela tem para onde ir", () => {
  // A região com mais imóveis escolhe primeiro e fica no único lugar da outra; tendo reserva, ela cede.
  const maior = { chave: "d", nome: "Dracena", x: 100, y: 100, quantidade: 9, ativa: false, alternativas: [{ x: 100, y: 60 }] };
  const menor = { chave: "u", nome: "Cunha", x: 110, y: 100, quantidade: 5, ativa: false };
  const rotulos = rotulosDasRegioes([maior, menor], 1);
  assert.deepEqual(
    rotulos.map((r) => [r.chave, r.x, r.y]),
    [
      ["d", 100, 60],
      ["u", 110, 100],
    ],
  );
  assert.ok(!seCobrem(...rotulos.map((r) => caixaDoRotulo(r, 1))));
  // Sem reserva para ninguém, fica só a de mais imóveis.
  assert.deepEqual(rotulosDasRegioes([{ ...maior, alternativas: [] }, menor], 1).map((r) => r.chave), ["d"]);
});

test("o nome de uma região faz deslizar o nome da vizinha em vez de ficar só com o número", () => {
  // O nome comprido só cabe se o da vizinha, que escolheu antes e ficou centrado, der um passo para o lado.
  const bauru = { chave: "b", nome: "Bauru", x: 100, y: 100, quantidade: 9, ativa: false };
  const rioPreto = { chave: "r", nome: "São José do Rio Preto", x: 158, y: 100, quantidade: 5, ativa: false };
  const rotulos = rotulosDasRegioes([bauru, rioPreto], 1);
  assert.deepEqual(rotulos.map((r) => [r.chave, r.curto]), [["b", false], ["r", false]]);
  const [cb, cr] = rotulos.map((r) => caixaDoRotulo(r, 1));
  assert.ok(!seCobrem(cb, cr));
  assert.ok(cb[0] <= 100 && 100 <= cb[2] && cr[0] <= 158 && 158 <= cr[2], "o ponto de cada região continua sob o nome dela");
  // Nome de região marcada não sai do lugar para dar espaço: a vizinha fica com o número.
  const comMarcada = rotulosDasRegioes([{ ...bauru, ativa: true }, rioPreto], 1, { janela: [0, 80, 400, 120] });
  assert.deepEqual(comMarcada.map((r) => [r.chave, r.curto, r.x]), [["b", false, 100], ["r", true, 158]]);
});

test("os rótulos ficam dentro da janela e longe dos botões de zoom", () => {
  const borda = [{ chave: "p", nome: "Presidente Prudente", x: 20, y: 100, quantidade: 12, ativa: false }];
  const largura = larguraDoRotulo("Presidente Prudente", 12);
  // Sem janela, o rótulo fica centrado no ponto, mesmo saindo pela esquerda.
  assert.equal(rotulosDasRegioes(borda, 1)[0].x, 20);
  // Com janela, desliza para dentro.
  const [dentro] = rotulosDasRegioes(borda, 1, { janela: [0, 0, 400, 300] });
  assert.equal(dentro.x, largura / 2);
  assert.equal(dentro.y, 100);
  assert.equal(dentro.curto, false);
  // Ponto fora da janela: sem rótulo.
  assert.deepEqual(rotulosDasRegioes(borda, 1, { janela: [100, 0, 400, 300] }), []);
  assert.deepEqual(rotulosDasRegioes([{ ...borda[0], y: 5 }], 1, { janela: [0, 0, 400, 300] }), [], "cortado em cima");
  // Janela mais estreita que o nome: fica o número.
  const [estreito] = rotulosDasRegioes(borda, 1, { janela: [0, 0, 120, 300] });
  assert.equal(estreito.curto, true);
  // A caixa dos botões de zoom não recebe rótulo: o número vai para o lugar de reserva e o nome não cabe.
  const noCanto = [{ chave: "v", nome: "Vale do Paraíba", x: 380, y: 30, quantidade: 4, ativa: false, alternativas: [{ x: 300, y: 200 }] }];
  const [desviado] = rotulosDasRegioes(noCanto, 1, { janela: [0, 0, 400, 300], evitar: [[250, 0, 400, 150]] });
  assert.deepEqual([desviado.x, desviado.y, desviado.curto], [300, 200, true]);
});

test("com o estado inteiro em um celular, todas as regiões aparecem, sem se cobrir e dentro do quadro", () => {
  const lugares = regioes.map((r, i) => {
    const lugar = lugarDoGrupo(mapa, r.ibges);
    return { chave: r.nome, nome: r.curto, x: lugar.x, y: lugar.y, alternativas: lugar.alternativas, quantidade: (i * 7) % 23, ativa: false };
  });
  // Celulares de 360 e 390 px de largura: o estado inteiro ocupa a largura do quadro, com 14 px de folga.
  for (const [largura, altura] of [
    [328, 328],
    [358, 358],
  ]) {
    const escala = (largura - 28) / mapa.largura;
    const x0 = (mapa.largura * escala - largura) / 2;
    const y0 = (mapa.altura * escala - altura) / 2;
    const janela = [x0 + 6, y0 + 6, x0 + largura - 6, y0 + altura - 6];
    const evitar = [[x0 + largura - 62, y0, x0 + largura, y0 + 150]];
    const rotulos = rotulosDasRegioes(lugares, escala, { janela, evitar });
    // No celular o leste do estado é apertado: quase todas mostram só o número (o nome está na lista de
    // regiões e aparece no mapa quando a região é marcada).
    assert.equal(rotulos.length, 15, `${largura} px: ${rotulos.length} de 15 regiões com rótulo`);
    assert.ok(rotulos.filter((r) => !r.curto).length >= 1, `${largura} px: ao menos uma com o nome`);
    // A região marcada mostra o nome inteiro.
    for (const alvo of ["Campinas", "Metropolitana de São Paulo", "Presidente Prudente", "Piracicaba"]) {
      const marcados = rotulosDasRegioes(lugares.map((l) => ({ ...l, ativa: l.chave === alvo })), escala, { janela, evitar });
      assert.equal(marcados.find((r) => r.chave === alvo)?.curto, false, `${largura} px: ${alvo} marcada mostra o nome`);
    }
    const caixas = rotulos.map((r) => caixaDoRotulo(r, escala));
    for (let i = 0; i < caixas.length; i++) {
      const c = caixas[i];
      assert.ok(c[0] >= janela[0] - 0.01 && c[2] <= janela[2] + 0.01 && c[1] >= janela[1] && c[3] <= janela[3], `${rotulos[i].nome} dentro do quadro`);
      assert.ok(!seCobrem(c, evitar[0]), `${rotulos[i].nome} longe dos botões`);
      for (let j = i + 1; j < caixas.length; j++) assert.ok(!seCobrem(c, caixas[j]), `${rotulos[i].nome} e ${rotulos[j].nome}`);
    }
    // O rótulo continua na própria região: é dela o município sob o ponto de referência.
    for (const r of rotulos) {
      const candidatos = [lugares.find((l) => l.chave === r.chave), ...lugares.find((l) => l.chave === r.chave).alternativas];
      assert.ok(candidatos.some((p) => Math.abs(p.y - r.y) < 1e-6), `${r.nome} usa um lugar da própria região`);
    }
  }
  // Na tela larga cabem quase todos os nomes.
  const largo = rotulosDasRegioes(lugares, 1.2, { janela: [0, 0, 1200, 810] });
  assert.equal(largo.length, 15);
  assert.ok(largo.filter((r) => !r.curto).length >= 13, `só ${largo.filter((r) => !r.curto).length} nomes na tela larga`);
});

test("com três regiões marcadas no celular, nenhuma delas fica sem rótulo (os 455 trios, em 360 e 390 px)", () => {
  // Quantidades de vários tamanhos: a largura do rótulo muda com o número de algarismos. (Sem a segunda
  // tentativa do arranjo, estes dois padrões deixavam uma região marcada sem rótulo em 6 e em 4 trios a 360 px.)
  const padroes = [(i) => (i * 7) % 23, (i) => [3, 0, 5, 1, 0, 2, 0, 1, 4, 0, 0, 1, 0, 0, 0][i]];
  for (const quantos of padroes) {
    const lugares = regioes.map((r, i) => {
      const lugar = lugarDoGrupo(mapa, r.ibges);
      return { chave: r.nome, nome: r.curto, x: lugar.x, y: lugar.y, alternativas: lugar.alternativas, quantidade: quantos(i), ativa: false };
    });
    for (const largura of [328, 358]) {
      const escala = (largura - 28) / mapa.largura;
      const x0 = (mapa.largura * escala - largura) / 2;
      const y0 = (mapa.altura * escala - largura) / 2;
      const janela = [x0 + 6, y0 + 6, x0 + largura - 6, y0 + largura - 6];
      const evitar = [[x0 + largura - 62, y0, x0 + largura, y0 + 150]];
      let trios = 0;
      for (let a = 0; a < 15; a++) {
        for (let b = a + 1; b < 15; b++) {
          for (let c = b + 1; c < 15; c++) {
            trios += 1;
            const marcadas = [a, b, c];
            const rotulos = rotulosDasRegioes(lugares.map((l, i) => ({ ...l, ativa: marcadas.includes(i) })), escala, { janela, evitar });
            const faltam = marcadas.filter((i) => !rotulos.some((r) => r.chave === lugares[i].chave)).map((i) => lugares[i].nome);
            assert.deepEqual(faltam, [], `${largura} px, ${marcadas.map((i) => lugares[i].nome).join(" + ")}: sem rótulo`);
            // E os rótulos continuam sem se cobrir.
            const caixas = rotulos.map((r) => caixaDoRotulo(r, escala));
            for (let i = 0; i < caixas.length; i++) {
              for (let j = i + 1; j < caixas.length; j++) assert.ok(!seCobrem(caixas[i], caixas[j]), `${rotulos[i].nome} e ${rotulos[j].nome}`);
            }
          }
        }
      }
      assert.equal(trios, 455);
    }
  }
});

test("com quatro regiões marcadas em 360 px, nenhuma fica sem rótulo (as 1.365 combinações)", () => {
  // Com quatro nomes em um canto apertado, um deles tomava todos os lugares de outra região marcada (Araraquara,
  // Assis, Marília e Presidente Prudente: a última ficava sem nome e sem número). Quando isso acontece, uma das
  // marcadas fica só com o número. Com cinco ou mais ainda pode faltar uma, em poucas combinações: é o limite
  // conhecido, dito na ARQUITETURA.md.
  const quantidades = [12, 17, 9, 8, 11, 2, 6, 4, 7, 15, 3, 2, 10, 5, 3];
  const lugares = regioes.map((r, i) => {
    const lugar = lugarDoGrupo(mapa, r.ibges);
    return { chave: r.nome, nome: r.curto, x: lugar.x, y: lugar.y, alternativas: lugar.alternativas, quantidade: quantidades[i], ativa: false };
  });
  // O quadro do mapa em uma tela de 360 px: 326 x 358, com o estado inteiro à vista.
  const [largura, altura] = [326, 358];
  const escala = Math.min((largura - 28) / mapa.largura, (altura - 28) / mapa.altura);
  const x0 = (mapa.largura * escala - largura) / 2;
  const y0 = (mapa.altura * escala - altura) / 2;
  const janela = [x0 + 6, y0 + 6, x0 + largura - 6, y0 + altura - 6];
  const evitar = [[x0 + largura - 62, y0, x0 + largura, y0 + 150]];
  const arranjo = (marcadas) => rotulosDasRegioes(lugares.map((l, i) => ({ ...l, ativa: marcadas.includes(i) })), escala, { janela, evitar });
  let combinacoes = 0;
  for (let a = 0; a < 15; a++) {
    for (let b = a + 1; b < 15; b++) {
      for (let c = b + 1; c < 15; c++) {
        for (let d = c + 1; d < 15; d++) {
          combinacoes += 1;
          const marcadas = [a, b, c, d];
          const rotulos = arranjo(marcadas);
          const faltam = marcadas.filter((i) => !rotulos.some((r) => r.chave === lugares[i].chave)).map((i) => lugares[i].nome);
          assert.deepEqual(faltam, [], `${marcadas.map((i) => lugares[i].nome).join(" + ")}: sem rótulo`);
          const caixas = rotulos.map((r) => caixaDoRotulo(r, escala));
          for (let i = 0; i < caixas.length; i++) {
            for (let j = i + 1; j < caixas.length; j++) assert.ok(!seCobrem(caixas[i], caixas[j]), `${rotulos[i].nome} e ${rotulos[j].nome}`);
          }
        }
      }
    }
  }
  assert.equal(combinacoes, 1365);
  // O caso que falhava: as quatro aparecem, e a saída de emergência deixa ao menos uma só com o número.
  const nomes = ["Araraquara", "Assis", "Marília", "Presidente Prudente"];
  const indices = nomes.map((nome) => lugares.findIndex((l) => l.nome === nome));
  assert.ok(indices.every((i) => i >= 0), "as quatro regiões existem na lista");
  const doCaso = arranjo(indices).filter((r) => r.ativa);
  assert.deepEqual(doCaso.map((r) => r.nome).sort(), nomes);
  assert.ok(doCaso.some((r) => r.curto), "uma das marcadas cede o nome");
});

test("quatro regiões marcadas têm rótulo também em quadros mais baixos e mais estreitos", () => {
  // Ceder um nome só não bastava nestes quadros: a região que faltou cede o nome junto com outra e, se preciso,
  // todas as marcadas ficam com o número. Contagens do teste anterior e as dos dados de demonstração.
  const conjuntos = {
    variadas: [12, 17, 9, 8, 11, 2, 6, 4, 7, 15, 3, 2, 10, 5, 3],
    demonstracao: [1, 7, 3, 1, 3, 1, 0, 0, 2, 0, 0, 0, 0, 1, 0],
  };
  // Quadro de uma tela de 360 px com pouca altura útil e o de uma tela de 320 px.
  const quadros = [
    [326, 311],
    [286, 316],
  ];
  // Os casos que ficavam com uma região marcada sem nome e sem número.
  const casos = [
    ["demonstracao", 326, ["Araraquara", "Bauru", "Ribeirão Preto", "São José do Rio Preto"]],
    ["demonstracao", 286, ["Campinas", "Piracicaba", "Araraquara", "Assis"]],
    ["variadas", 286, ["Metropolitana de São Paulo", "Macro Metropolitana", "Campinas", "Piracicaba"]],
    ["variadas", 286, ["Metropolitana de São Paulo", "Macro Metropolitana", "Campinas", "Bauru"]],
    ["variadas", 286, ["Metropolitana de São Paulo", "Macro Metropolitana", "Litoral Sul", "Piracicaba"]],
  ];
  for (const [conjunto, quantidades] of Object.entries(conjuntos)) {
    const lugares = regioes.map((r, i) => {
      const lugar = lugarDoGrupo(mapa, r.ibges);
      return { chave: r.nome, nome: r.curto, x: lugar.x, y: lugar.y, alternativas: lugar.alternativas, quantidade: quantidades[i], ativa: false };
    });
    for (const [largura, altura] of quadros) {
      const escala = Math.min((largura - 28) / mapa.largura, (altura - 28) / mapa.altura);
      const x0 = (mapa.largura * escala - largura) / 2;
      const y0 = (mapa.altura * escala - altura) / 2;
      const janela = [x0 + 6, y0 + 6, x0 + largura - 6, y0 + altura - 6];
      const evitar = [[x0 + largura - 62, y0, x0 + largura, y0 + 150]];
      const conferir = (marcadas) => {
        const onde = `${conjunto}, ${largura} x ${altura}, ${marcadas.map((i) => lugares[i].nome).join(" + ")}`;
        const rotulos = rotulosDasRegioes(lugares.map((l, i) => ({ ...l, ativa: marcadas.includes(i) })), escala, { janela, evitar });
        const faltam = marcadas.filter((i) => !rotulos.some((r) => r.chave === lugares[i].chave)).map((i) => lugares[i].nome);
        assert.deepEqual(faltam, [], `${onde}: sem rótulo`);
        const caixas = rotulos.map((r) => caixaDoRotulo(r, escala));
        for (let i = 0; i < caixas.length; i++) {
          for (let j = i + 1; j < caixas.length; j++) assert.ok(!seCobrem(caixas[i], caixas[j]), `${onde}: ${rotulos[i].nome} e ${rotulos[j].nome} se cobrem`);
        }
      };
      for (const [doConjunto, daLargura, nomes] of casos) {
        if (doConjunto !== conjunto || daLargura !== largura) continue;
        const indices = nomes.map((nome) => lugares.findIndex((l) => l.nome === nome));
        assert.ok(indices.every((i) => i >= 0), `as regiões de ${nomes.join(" + ")} existem na lista`);
        conferir(indices);
      }
      // E uma amostra das 1.365 combinações (uma a cada sete), para o conjunto não depender só dos casos conhecidos.
      let n = 0;
      for (let a = 0; a < 15; a++) {
        for (let b = a + 1; b < 15; b++) {
          for (let c = b + 1; c < 15; c++) {
            for (let d = c + 1; d < 15; d++) {
              n += 1;
              if (n % 7 === 0) conferir([a, b, c, d]);
            }
          }
        }
      }
    }
  }
});

test("com seis ou mais regiões marcadas o arranjo não é refeito região por região", () => {
  // A passada que deixa marcadas só com o número custa um arranjo inteiro por tentativa. Com muitas marcadas
  // ela triplicava o tempo de cada toque sem pôr rótulo em mais nenhuma. O arranjo comum faz no máximo quatro
  // tentativas (a primeira e três com a região que faltou à frente); a passada só roda com até cinco marcadas.
  const quantidades = [12, 17, 9, 8, 11, 2, 6, 4, 7, 15, 3, 2, 10, 5, 3];
  const lugares = regioes.map((r, i) => {
    const lugar = lugarDoGrupo(mapa, r.ibges);
    return { chave: r.nome, nome: r.curto, x: lugar.x, y: lugar.y, alternativas: lugar.alternativas, quantidade: quantidades[i], ativa: false };
  });
  const [largura, altura] = [286, 316];
  const escala = Math.min((largura - 28) / mapa.largura, (altura - 28) / mapa.altura);
  const x0 = (mapa.largura * escala - largura) / 2;
  const y0 = (mapa.altura * escala - altura) / 2;
  const opcoes = () => ({ janela: [x0 + 6, y0 + 6, x0 + largura - 6, y0 + altura - 6], evitar: [[x0 + largura - 62, y0, x0 + largura, y0 + 150]], medida: {} });
  const arranjo = (marcadas) => {
    const como = opcoes();
    const rotulos = rotulosDasRegioes(lugares.map((l, i) => ({ ...l, ativa: marcadas.includes(i) })), escala, como);
    const caixas = rotulos.map((r) => caixaDoRotulo(r, escala));
    for (let i = 0; i < caixas.length; i++) {
      for (let j = i + 1; j < caixas.length; j++) assert.ok(!seCobrem(caixas[i], caixas[j]), `${rotulos[i].nome} e ${rotulos[j].nome}`);
    }
    return { rotulos, arranjos: como.medida.arranjos };
  };
  const todas = lugares.map((_, i) => i);
  for (const quantas of [6, 8, 10, 15]) {
    // Grupos de regiões vizinhas na lista: os cantos apertados do leste do estado entram em vários deles.
    for (let inicio = 0; inicio + quantas <= 15; inicio += 3) {
      const { arranjos } = arranjo(todas.slice(inicio, inicio + quantas));
      assert.ok(arranjos <= 4, `${quantas} marcadas a partir da ${inicio + 1}ª: ${arranjos} arranjos`);
    }
  }
  // Com quatro marcadas em um canto apertado a passada roda, e é ela que dá rótulo a todas.
  const nomes = ["Metropolitana de São Paulo", "Macro Metropolitana", "Campinas", "Piracicaba"];
  const doCaso = arranjo(nomes.map((nome) => lugares.findIndex((l) => l.nome === nome)));
  assert.ok(doCaso.arranjos > 4, `o caso apertado de quatro regiões pediu só ${doCaso.arranjos} arranjos`);
  assert.ok(doCaso.arranjos <= 4 + 4 + 3 + 1, `quatro marcadas: ${doCaso.arranjos} arranjos, mais que uma a uma, os pares com a que faltou e todas`);
  assert.deepEqual(doCaso.rotulos.filter((r) => r.ativa).map((r) => r.nome).sort(), [...nomes].sort());
});
