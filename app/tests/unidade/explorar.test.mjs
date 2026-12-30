/** Funções puras da tela Explorar: sugestão de municípios, termos digitados e saídas da lista vazia. */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buscarMunicipios } from "../../js/ui/CampoMunicipios.js";
import { juntarTermos } from "../../js/ui/CampoTermos.js";
import { partesDoResumo } from "../../js/telas/explorar/resumo.js";
import { poucoAlemDaDistancia, separarIncompletos } from "../../js/telas/explorar/avisos-calculo.js";
import { criteriosDoPerfil } from "../../js/telas/explorar/perfil-filtro.js";
import { leiloesProximos, textoDosProximos } from "../../js/telas/explorar/proximos.js";
import { saidasDoFiltro } from "../../js/telas/explorar/saidas.js";
import { contar, filtrar, filtroPadrao } from "../../js/dominio/filtros.js";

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

test("incompletos: conta quem entrou sem o dado filtrado e deixa a ordem dos demais como veio", () => {
  const base = { tipo: "sitio", status: "aberto", pracas: [], sinais: [] };
  const imoveis = [
    { ...base, id: "sem-preco", area_ha: 3 },
    { ...base, id: "a", lance_min: 900, area_ha: 2 },
    { ...base, id: "sem-area", lance_min: 800 },
    { ...base, id: "b", lance_min: 700, area_ha: 1 },
  ];
  const separar = (parcial) => {
    const f = { ...filtroPadrao(), ...parcial };
    const r = separarIncompletos(filtrar(imoveis, f, AGORA), f, AGORA);
    return [r.completos.map((i) => i.id), r.incompletos.map((i) => i.id), r.texto];
  };
  assert.deepEqual(separar({ preco_max: 1000 }), [["a", "sem-area", "b"], ["sem-preco"], "1 anúncio sem preço informado entrou na lista."]);
  assert.deepEqual(separar({ preco_max: 1000, area_max_ha: 5 }), [
    ["a", "b"],
    ["sem-preco", "sem-area"],
    "2 anúncios sem algum dado do filtro (preço, área) entraram na lista.",
  ]);
  assert.equal(separar({ dias_ate_leilao_max: 7 })[2], "4 anúncios sem data marcada entraram na lista.");
  assert.equal(separar({ desagio_min_pct: 20 })[1].length, 4);
  assert.deepEqual([separar({})[1], separar({})[2]], [[], ""], "sem filtro numérico não há o que explicar");
  assert.deepEqual(separar({ preco_max: 1000, incluir_incompletos: false }), [["a", "sem-area", "b"], [], ""]);
});

test("pouco além da distância: até 10% e só quem passaria nos demais critérios", () => {
  const base = { tipo: "sitio", status: "aberto", pracas: [], lance_min: 100 };
  const imoveis = [
    { ...base, id: "dentro", dist_capital_km: 100 },
    { ...base, id: "101", dist_capital_km: 101 },
    { ...base, id: "110", dist_capital_km: 110 },
    { ...base, id: "111", dist_capital_km: 111 },
    { ...base, id: "caro", dist_capital_km: 105, lance_min: 9000 },
    { ...base, id: "sem-distancia" },
  ];
  const f = { ...filtroPadrao(), dist_max_km: 100, preco_max: 1000 };
  const r = poucoAlemDaDistancia(imoveis, f, AGORA);
  assert.deepEqual(r, { limite: 100, ate: 110, total: 2 });
  assert.equal(contar(imoveis, { ...f, dist_max_km: r.ate }, AGORA) - contar(imoveis, f, AGORA), r.total, "o botão traz o que promete");
  assert.equal(poucoAlemDaDistancia(imoveis, { ...f, dist_max_km: 200 }, AGORA), null);
  assert.equal(poucoAlemDaDistancia(imoveis, filtroPadrao(), AGORA), null);
  assert.equal(poucoAlemDaDistancia([{ ...base, dist_capital_km: 6 }], { ...filtroPadrao(), dist_max_km: 5 }, AGORA).ate, 6);
});

test("perfil: preenche só o que a pessoa disse; sem nada útil não há botão", () => {
  assert.equal(criteriosDoPerfil(undefined), null);
  assert.equal(criteriosDoPerfil({ preferencia: "terreno", orcamento_max: null }), null);
  assert.deepEqual(criteriosDoPerfil({ orcamento_max: 1500000, dist_max_km: 150, area_min_ha: 1, area_max_ha: 10, preferencia: "casa" }), {
    preco_max: 1500000,
    dist_max_km: 150,
    area_min_ha: 1,
    area_max_ha: 10,
    com_construcao: true,
  });
  assert.deepEqual(criteriosDoPerfil({ area_max_ha: 5 }), { area_min_ha: null, area_max_ha: 5 });
});

test("resumo da barra: pedaços curtos, e nada no filtro padrão", () => {
  assert.deepEqual(partesDoResumo(filtroPadrao()), []);
  assert.deepEqual(partesDoResumo({ ...filtroPadrao(), tipos: ["sitio"], dist_max_km: 150, com_construcao: true }), [
    "Sítios",
    "até 150 km da capital",
    "com casa ou construção",
  ]);
  assert.deepEqual(partesDoResumo({ ...filtroPadrao(), com_construcao: false }), ["sem construção informada"]);
});

test("leilões próximos: acompanhados em até 7 dias, pela data mais próxima, sem os que saíram da disputa", () => {
  const im = (id, data, resto = {}) => [id, { id, status: "aberto", pracas: [{ n: 1, data }], ...resto }];
  const porId = new Map([
    im("a", "2027-01-04T10:00:00-03:00"),
    im("b", "2027-02-01T10:00:00-03:00", { data_divergente: { data: "2027-01-05T10:00:00-03:00" } }),
    im("c", "2027-01-06T10:00:00-03:00"),
    im("d", "2026-12-30T10:00:00-03:00"),
    im("e", "2027-01-05T10:00:00-03:00", { status: "removido" }),
  ]);
  const texto = (...docs) => textoDosProximos(leiloesProximos(docs, porId, AGORA)).replace(/\s/g, " ");
  assert.equal(texto({ id: "b", etapa: "interesse" }, { id: "a", etapa: "analise" }), "2 leilões que você acompanha em até 7 dias. O próximo: seg, 4/01.");
  assert.equal(texto({ id: "b" }), "1 leilão que você acompanha em até 7 dias: ter, 5/01.");
  const textoEm = (...municipios) =>
    textoDosProximos(municipios.map((municipio) => ({ iso: "2027-01-04T10:00:00-03:00", quando: 1, municipio }))).replace(/\s/g, " ");
  assert.equal(textoEm("Atibaia"), "1 leilão que você acompanha em até 7 dias: Atibaia, seg, 4/01.");
  assert.equal(textoEm("Franco da Rocha", "Indaiatuba"), "2 leilões que você acompanha em até 7 dias: Franco da Rocha e Indaiatuba. O próximo: seg, 4/01.");
  assert.match(textoEm("Atibaia", "Atibaia"), /: os dois em Atibaia\. O próximo/);
  assert.match(textoEm("Atibaia", "Itu", "Ibiúna", "Itu"), /: Atibaia e mais 2 municípios\. O próximo/);
  assert.match(textoEm("Itu", "Itu", "Itu"), /^3 leilões que você acompanha em até 7 dias: todos em Itu\. O próximo/);
  assert.match(textoEm("Itu", "Atibaia", "Itu"), /: Itu e Atibaia\. O próximo/);
  assert.match(textoEm("Itu", "", "Itu"), /: Itu e mais 2\. O próximo/, "sem o município de um deles, conta os leilões");
  assert.equal(texto({ id: "c" }, { id: "d", etapa: "descartado" }, { id: "e" }, { id: "fora" }), "");
});
