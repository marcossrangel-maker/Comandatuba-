/** Funções puras da tela Explorar: sugestão de municípios, termos digitados e saídas da lista vazia. */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buscarMunicipios } from "../../js/ui/CampoMunicipios.js";
import { juntarTermos } from "../../js/ui/CampoTermos.js";
import { partesDoResumo } from "../../js/telas/explorar/resumo.js";
import { saidasDoFiltro } from "../../js/telas/explorar/saidas.js";
import { contar, filtroPadrao } from "../../js/dominio/filtros.js";

const MUNICIPIOS = JSON.parse(readFileSync(new URL("../../ref/municipios.json", import.meta.url), "utf8"));
const nomes = (texto, opcoes) => buscarMunicipios(MUNICIPIOS, texto, opcoes).map((m) => m.nome);
const AGORA = "2026-12-29T09:00:00-03:00";

test("município: ignora acento, hífen e grafias com z ou s", () => {
  assert.equal(nomes("sao luis do par")[0], "São Luiz do Paraitinga");
  assert.equal(nomes("embu guacu")[0], "Embu-Guaçu");
  assert.deepEqual(nomes("   "), []);
  assert.deepEqual(nomes("xyzxyz"), []);
});

test("município: nome exato primeiro, depois quem tem imóveis, depois o mais perto; omite os escolhidos", () => {
  assert.equal(nomes("itu")[0], "Itu");
  const campos = MUNICIPIOS.find((m) => m.nome === "Campos do Jordão");
  assert.equal(nomes("cam", { quantos: new Map([[campos.ibge, 2]]) })[0], "Campos do Jordão");
  const distancias = buscarMunicipios(MUNICIPIOS, "cam", { limite: 4 }).map((m) => m.dist_capital_km);
  assert.deepEqual(distancias, [...distancias].sort((a, b) => a - b));
  assert.ok(!nomes("cam", { fora: [campos.ibge], limite: 50 }).includes("Campos do Jordão"));
});

test("termos: separa por vírgula, limpa espaços e não repete (sem acento nem caixa)", () => {
  assert.deepEqual(juntarTermos(["Água"], " agua, casa  sede ,, pomar"), ["Água", "casa sede", "pomar"]);
  assert.deepEqual(juntarTermos(["a"], "  "), ["a"]);
});

test("saídas da lista vazia: só critérios em uso, com o total que cada retirada traz de verdade", () => {
  const base = { status: "aberto", pracas: [], sinais: [] };
  const imoveis = [
    { ...base, id: "a", tipo: "haras", lance_min: 900000 },
    { ...base, id: "b", tipo: "sitio", lance_min: 100000 },
    { ...base, id: "c", tipo: "sitio", lance_min: 120000 },
  ];
  const filtro = { ...filtroPadrao(), tipos: ["haras"], preco_max: 300000 };
  assert.equal(contar(imoveis, filtro, AGORA), 0);
  const saidas = saidasDoFiltro(imoveis, filtro, AGORA);
  assert.deepEqual(
    saidas.map((s) => [s.so.tipos.length > 0 ? "tipos" : "preco", s.total]),
    [["tipos", 2], ["preco", 1]],
  );
  for (const s of saidas) assert.equal(contar(imoveis, s.sem, AGORA), s.total);
  assert.deepEqual(saidasDoFiltro(imoveis, filtroPadrao(), AGORA), []);
});

test("resumo da barra: pedaços curtos, e nada no filtro padrão", () => {
  assert.deepEqual(partesDoResumo(filtroPadrao()), []);
  assert.deepEqual(partesDoResumo({ ...filtroPadrao(), tipos: ["sitio"], dist_max_km: 150, com_construcao: true }), [
    "Sítios",
    "até 150 km da capital",
    "com casa",
  ]);
  assert.deepEqual(partesDoResumo({ ...filtroPadrao(), com_construcao: false }), ["sem construção"]);
});
