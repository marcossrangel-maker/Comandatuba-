// Contas da busca no mapa: local do filtro, contagens por cidade e por região, régua de distância e avisos.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { contar, filtrar, filtroPadrao } from "../../js/dominio/filtros.js";
import { prepararMunicipios } from "../../js/nucleo/mapa.js";
import {
  CIDADES_DA_REGIAO,
  PARADAS_KM,
  alternar,
  chaveDoLocal,
  cidadesDaRegiao,
  contagensDoMapa,
  comLimiteRetirado,
  contarComDistancia,
  enumerar,
  foraDoLimite,
  kmDaPosicao,
  nomeCurtoDaRegiao,
  notaDaRegiao,
  paradasDe,
  posicaoDe,
  regioesDoEstado,
  resumoDasRegioes,
  rotuloDaDistancia,
  semLocal,
  soNaCidade,
  soNaRegiao,
  temLocal,
  testeDeArea,
  textoDaContagem,
} from "../../js/telas/explorar/mapa-busca-calculo.js";

const ler = (nome) => JSON.parse(readFileSync(new URL(`../../ref/${nome}`, import.meta.url), "utf8"));
const municipios = prepararMunicipios(ler("municipios.json"));
const regioes = regioesDoEstado(municipios);
const AGORA = "2026-12-29T10:00:00-03:00";

const ATIBAIA = 3504107;
const MACRO = "Macro Metropolitana Paulista";
const PRUDENTE = "Presidente Prudente";
const porNome = (nome) => municipios.lista.find((m) => m.nome === nome);

let serie = 0;
/** Imóvel aberto e completo na sede do município pedido. */
function imovelEm(nome, extra = {}) {
  const m = porNome(nome);
  assert.ok(m, `município de teste: ${nome}`);
  serie += 1;
  return {
    id: `teste-${serie}`,
    fonte: "teste",
    url: `https://www.example.com/lote/${serie}`,
    titulo: "Sítio de teste",
    descricao: "Área de terras.",
    tipo: "sitio",
    municipio: m.nome,
    ibge: m.ibge,
    dist_capital_km: m.dist_capital_km,
    mesorregiao: m.mesorregiao,
    area_ha: 5,
    modalidade: "judicial",
    status: "aberto",
    pracas: [{ numero: 1, data: "2027-02-10T14:00:00-03:00", lance_minimo: 300000 }],
    avaliacao: 500000,
    nota: 70,
    ...extra,
  };
}

const base = [
  imovelEm("Atibaia"),
  imovelEm("Atibaia", { tipo: "chacara" }),
  imovelEm("Bragança Paulista"),
  imovelEm("Campinas"),
  imovelEm("Presidente Prudente"),
  imovelEm("Presidente Prudente", { status: "encerrado" }),
  { ...imovelEm("Atibaia"), ibge: null, municipio: null, mesorregiao: null, dist_capital_km: null },
];

test("a régua: paradas, posição e volta", () => {
  assert.equal(paradasDe(null), PARADAS_KM);
  assert.equal(paradasDe(150), PARADAS_KM);
  assert.deepEqual(paradasDe(110).slice(3, 6), [100, 110, 125], "o valor de uma busca salva entra na régua");
  assert.equal(paradasDe(-5), PARADAS_KM);
  assert.equal(posicaoDe(PARADAS_KM, 25), 0);
  assert.equal(posicaoDe(PARADAS_KM, 150), 5);
  assert.equal(posicaoDe(PARADAS_KM, null), PARADAS_KM.length, "sem limite, a régua fica na ponta");
  assert.equal(posicaoDe(PARADAS_KM, 33), PARADAS_KM.length);
  for (const km of PARADAS_KM) assert.equal(kmDaPosicao(PARADAS_KM, posicaoDe(PARADAS_KM, km)), km);
  assert.equal(kmDaPosicao(PARADAS_KM, String(PARADAS_KM.length)), null);
  assert.equal(kmDaPosicao(PARADAS_KM, "2"), 75, "o valor do campo chega como texto");
  assert.equal(kmDaPosicao(PARADAS_KM, -1), null);
  assert.equal(rotuloDaDistancia(150), "Até 150 km da capital");
  assert.equal(rotuloDaDistancia(null), "Qualquer distância");
});

test("o local do filtro: tem, tira e assina", () => {
  const padrao = filtroPadrao();
  assert.equal(temLocal(padrao), false);
  assert.equal(temLocal({ ...padrao, municipios: [ATIBAIA] }), true);
  assert.equal(temLocal({ ...padrao, mesorregioes: [MACRO] }), true);
  assert.equal(temLocal({ ...padrao, dist_max_km: 100 }), true);
  const cheio = { ...padrao, municipios: [ATIBAIA], mesorregioes: [MACRO], dist_max_km: 100, area_min_ha: 2 };
  assert.deepEqual(semLocal(cheio), { ...padrao, area_min_ha: 2 }, "os outros critérios ficam");
  assert.equal(chaveDoLocal(cheio), chaveDoLocal({ ...cheio, area_min_ha: 9 }), "só o local entra na assinatura");
  assert.equal(
    chaveDoLocal({ ...padrao, municipios: [2, 1], mesorregioes: ["b", "a"] }),
    chaveDoLocal({ ...padrao, municipios: [1, 2], mesorregioes: ["a", "b"] }),
    "a ordem da escolha não muda a área",
  );
  assert.notEqual(chaveDoLocal(cheio), chaveDoLocal({ ...cheio, dist_max_km: 150 }));
});

test("a área desenhada segue a regra do filtro: região ou cidade, e dentro da distância", () => {
  const padrao = filtroPadrao();
  const atibaia = municipios.porIbge.get(ATIBAIA);
  const prudente = porNome("Presidente Prudente");
  assert.equal(testeDeArea(padrao)(atibaia), true, "sem local, o estado inteiro");
  assert.equal(testeDeArea(padrao)(undefined), false);
  const soRegiao = testeDeArea({ ...padrao, mesorregioes: [MACRO] });
  assert.equal(soRegiao(atibaia), true);
  assert.equal(soRegiao(prudente), false);
  const regiaoOuCidade = testeDeArea({ ...padrao, mesorregioes: [MACRO], municipios: [prudente.ibge] });
  assert.equal(regiaoOuCidade(prudente), true, "cidade e região se somam");
  const comDistancia = testeDeArea({ ...padrao, mesorregioes: [MACRO], municipios: [prudente.ibge], dist_max_km: 100 });
  assert.equal(comDistancia(atibaia), true);
  assert.equal(comDistancia(prudente), false, "a distância corta o que as outras escolhas trouxeram");
  // Município a município, a área desenhada é a mesma que o filtro aplica aos imóveis.
  for (const filtro of [
    { ...padrao, dist_max_km: 150 },
    { ...padrao, mesorregioes: [MACRO, "Campinas"], dist_max_km: 75 },
    { ...padrao, municipios: [ATIBAIA, prudente.ibge] },
  ]) {
    const teste = testeDeArea(filtro);
    for (const m of municipios.lista) {
      const imovel = imovelEm(m.nome);
      assert.equal(teste(m), filtrar([imovel], filtro, AGORA).length === 1, `${m.nome} em ${chaveDoLocal(filtro)}`);
    }
  }
});

test("as contagens do mapa usam os outros filtros e ignoram o local na medida certa", () => {
  const padrao = filtroPadrao();
  const livre = contagensDoMapa(base, padrao, AGORA);
  assert.equal(livre.porMunicipio.get(ATIBAIA), 2);
  assert.equal(livre.porMunicipio.get(porNome("Presidente Prudente").ibge), 1, "o encerrado não conta");
  assert.equal(livre.porRegiao.get(MACRO), 3, "Atibaia (2) e Bragança (1)");
  assert.equal(livre.porRegiao.get("Campinas"), 1);
  assert.equal(livre.porRegiao.get(PRUDENTE), 1);
  assert.equal([...livre.porMunicipio.values()].reduce((s, n) => s + n, 0), 5, "o imóvel sem município fica de fora");

  // Com cidade e região escolhidas, as contagens continuam mostrando o que cada escolha traria.
  const escolhido = { ...padrao, municipios: [ATIBAIA], mesorregioes: [PRUDENTE] };
  assert.deepEqual([...contagensDoMapa(base, escolhido, AGORA).porRegiao], [...livre.porRegiao]);
  assert.deepEqual([...contagensDoMapa(base, escolhido, AGORA).porMunicipio], [...livre.porMunicipio]);

  // O limite de distância vale para as regiões (é o que escolher a região traria), não para a busca por nome.
  const perto = contagensDoMapa(base, { ...padrao, dist_max_km: 100 }, AGORA);
  assert.equal(perto.porRegiao.get(PRUDENTE), undefined);
  assert.equal(perto.porRegiao.get(MACRO), 3);
  assert.equal(perto.porMunicipio.get(porNome("Presidente Prudente").ibge), 1);

  // Os outros critérios valem para tudo.
  const soChacara = contagensDoMapa(base, { ...padrao, tipos: ["chacara"] }, AGORA);
  assert.equal(soChacara.porMunicipio.get(ATIBAIA), 1);
  assert.equal(soChacara.porRegiao.get(MACRO), 1);

  // A contagem de uma região é o que a lista mostra quando só ela está escolhida.
  for (const regiao of [MACRO, "Campinas", PRUDENTE]) {
    assert.equal(livre.porRegiao.get(regiao), contar(base, { ...padrao, mesorregioes: [regiao] }, AGORA));
  }
  assert.deepEqual([...contagensDoMapa(null, padrao, AGORA).porMunicipio], []);
});

test("a prévia da régua conta o que a busca traria com cada distância", () => {
  const padrao = filtroPadrao();
  // Sem limite entra também o imóvel sem distância conhecida (a opção padrão inclui os incompletos).
  assert.deepEqual(contarComDistancia(base, padrao, AGORA, null), { total: contar(base, padrao, AGORA), semDistancia: 0 });
  const a100 = contarComDistancia(base, padrao, AGORA, 100);
  assert.equal(a100.total, contar(base, { ...padrao, dist_max_km: 100 }, AGORA));
  assert.ok(a100.total < contarComDistancia(base, padrao, AGORA, null).total);
  assert.equal(contarComDistancia(base, { ...padrao, mesorregioes: [PRUDENTE] }, AGORA, 100).total, 0);
  assert.equal(contarComDistancia(base, { ...padrao, mesorregioes: [PRUDENTE], dist_max_km: 100 }, AGORA, null).total, 1);
  // Com limite, o imóvel sem distância conhecida entra na contagem (o filtro o deixa passar) e é contado à parte:
  // ele não tem lugar no mapa, e o painel de distância diz isso.
  const semDistancia = base.filter((i) => typeof i.dist_capital_km !== "number").length;
  assert.ok(semDistancia > 0, "a base de teste tem imóvel sem distância");
  assert.equal(a100.semDistancia, semDistancia);
  assert.equal(contarComDistancia(base, padrao, AGORA, 25).semDistancia, semDistancia);
  assert.equal(contarComDistancia(base, { ...padrao, incluir_incompletos: false }, AGORA, 100).semDistancia, 0);
  assert.equal(textoDaContagem({ total: 0, semDistancia: 0 }), "nenhum imóvel");
  assert.equal(textoDaContagem({ total: 7, semDistancia: 0 }), "7 imóveis");
  assert.equal(textoDaContagem({ total: 1, semDistancia: 1 }), "1 imóvel, sem distância conhecida");
  assert.equal(textoDaContagem({ total: 8, semDistancia: 1 }), "8 imóveis, 1 deles sem distância conhecida");
  assert.equal(textoDaContagem({ total: 3, semDistancia: 3 }), "3 imóveis, todos sem distância conhecida");
});

test("as 15 regiões vêm da mais próxima à mais distante, com o nome curto", () => {
  assert.equal(regioes.length, 15);
  assert.equal(regioes[0].nome, "Metropolitana de São Paulo");
  assert.equal(regioes.reduce((s, r) => s + r.ibges.length, 0), 645);
  for (let i = 1; i < regioes.length; i++) assert.ok(regioes[i - 1].kmMedio <= regioes[i].kmMedio);
  for (const r of regioes) assert.ok(r.kmMinimo <= r.kmMedio, r.nome);
  assert.equal(nomeCurtoDaRegiao("Vale do Paraíba Paulista"), "Vale do Paraíba");
  assert.equal(nomeCurtoDaRegiao("Macro Metropolitana Paulista"), "Macro Metropolitana");
  assert.equal(nomeCurtoDaRegiao("Litoral Sul Paulista"), "Litoral Sul");
  assert.equal(nomeCurtoDaRegiao("Campinas"), "Campinas");
  assert.equal(nomeCurtoDaRegiao(null), "");
  assert.deepEqual(regioesDoEstado(null), []);
  assert.equal(new Set(regioes.map((r) => r.curto)).size, 15, "os nomes curtos não se confundem");
});

test("o botão de regiões resume a escolha", () => {
  assert.equal(resumoDasRegioes([]), "Regiões");
  assert.equal(resumoDasRegioes(["Campinas"]), "Campinas");
  assert.equal(resumoDasRegioes(["Vale do Paraíba Paulista", "Campinas", "Bauru"]), "Vale do Paraíba +2");
});

test("escolhas inteiras além do limite de distância são avisadas", () => {
  const padrao = filtroPadrao();
  const prudente = porNome("Presidente Prudente");
  assert.equal(foraDoLimite({ ...padrao, mesorregioes: [PRUDENTE] }, municipios, regioes), null, "sem limite não há conflito");
  assert.equal(foraDoLimite({ ...padrao, mesorregioes: [MACRO], dist_max_km: 100 }, municipios, regioes), null);
  // A cidade de uma região que já está na lista não é repetida, e a região vem escrita como região.
  assert.deepEqual(foraDoLimite({ ...padrao, mesorregioes: [PRUDENTE, MACRO], municipios: [prudente.ibge, ATIBAIA], dist_max_km: 100 }, municipios, regioes), {
    nomes: ["a região Presidente Prudente"],
    limite: 100,
  });
  assert.deepEqual(foraDoLimite({ ...padrao, municipios: [prudente.ibge, ATIBAIA], dist_max_km: 100 }, municipios, regioes), {
    nomes: ["Presidente Prudente"],
    limite: 100,
  });
  // Cidade distante de uma região e outra região distante: as duas aparecem, a cidade primeiro.
  const marilia = porNome("Marília");
  assert.deepEqual(foraDoLimite({ ...padrao, mesorregioes: [PRUDENTE], municipios: [marilia.ibge], dist_max_km: 100 }, municipios, regioes), {
    nomes: ["Marília", "a região Presidente Prudente"],
    limite: 100,
  });
  // Região cortada pela metade não é conflito: parte dela continua na busca.
  const campinas = regioes.find((r) => r.nome === "Campinas");
  const meio = Math.round((campinas.kmMinimo + campinas.kmMedio) / 2);
  assert.equal(foraDoLimite({ ...padrao, mesorregioes: ["Campinas"], dist_max_km: meio }, municipios, regioes), null);
  assert.equal(enumerar([]), "");
  assert.equal(enumerar(["A"]), "A");
  assert.equal(enumerar(["A", "B"]), "A e B");
  assert.equal(enumerar(["A", "B", "C"]), "A, B e C");
});

test("o aviso de buscar só aqui diz quando o limite de distância saiu junto", () => {
  const padrao = filtroPadrao();
  const prudente = porNome("Presidente Prudente");
  const atibaia = municipios.porIbge.get(ATIBAIA);
  const antes = { ...padrao, dist_max_km: 100 };
  assert.equal(comLimiteRetirado("Busca só em Presidente Prudente", antes, soNaCidade(antes, prudente)), "Busca só em Presidente Prudente, sem o limite de 100 km");
  assert.equal(comLimiteRetirado("Busca só em Atibaia", antes, soNaCidade(antes, atibaia)), "Busca só em Atibaia");
  assert.equal(comLimiteRetirado("Busca só em Atibaia", padrao, soNaCidade(padrao, atibaia)), "Busca só em Atibaia", "sem limite antes, nada a dizer");
  const oeste = regioes.find((r) => r.nome === PRUDENTE);
  assert.equal(comLimiteRetirado("Busca na região Presidente Prudente", antes, soNaRegiao(antes, oeste)), "Busca na região Presidente Prudente, sem o limite de 100 km");
});

test("a nota do mapa diz quanto a região trouxe e o total da busca", () => {
  const padrao = filtroPadrao();
  const campinas = { nome: "Campinas", curto: "Campinas" };
  assert.equal(notaDaRegiao(campinas, { ...padrao, mesorregioes: ["Campinas"] }, 6, 6), "Campinas na busca: 6 imóveis");
  assert.equal(notaDaRegiao(campinas, { ...padrao, mesorregioes: ["Campinas", MACRO] }, 6, 7), "Campinas na busca: 6 imóveis, 7 no total");
  assert.equal(notaDaRegiao(campinas, { ...padrao, mesorregioes: ["Campinas"], municipios: [ATIBAIA] }, 1, 3), "Campinas na busca: 1 imóvel, 3 no total");
  assert.equal(notaDaRegiao(campinas, { ...padrao, mesorregioes: ["Campinas", MACRO] }, 0, 4), "Campinas na busca: nenhum imóvel, 4 no total");
  assert.equal(notaDaRegiao(campinas, { ...padrao, mesorregioes: ["Campinas", MACRO] }, 5, 5), "Campinas na busca: 5 imóveis");
  assert.equal(notaDaRegiao(campinas, { ...padrao, mesorregioes: [MACRO] }, 6, 4), "Campinas saiu da busca: 4 imóveis no total");
  assert.equal(notaDaRegiao(campinas, padrao, 6, 0), "Campinas saiu da busca: nenhum imóvel no total");
});

test("pôr e tirar da lista", () => {
  assert.deepEqual(alternar([], "a"), ["a"]);
  assert.deepEqual(alternar(["a", "b"], "a"), ["b"]);
  assert.deepEqual(alternar(["a"], "b"), ["a", "b"]);
});

test("buscar só na cidade ou na região troca o local e só tira a distância quando ela anularia a busca", () => {
  const padrao = filtroPadrao();
  const atibaia = municipios.porIbge.get(ATIBAIA);
  const prudente = porNome("Presidente Prudente");
  const antes = { ...padrao, municipios: [prudente.ibge], mesorregioes: ["Campinas"], dist_max_km: 100, area_min_ha: 2 };

  const naCidade = soNaCidade(antes, atibaia);
  assert.deepEqual(naCidade.municipios, [ATIBAIA]);
  assert.deepEqual(naCidade.mesorregioes, []);
  assert.equal(naCidade.dist_max_km, 100, "Atibaia cabe nos 100 km: o limite fica");
  assert.equal(naCidade.area_min_ha, 2);
  assert.equal(soNaCidade(antes, prudente).dist_max_km, null, "Prudente fica além: o limite sai");
  assert.equal(soNaCidade(padrao, prudente).dist_max_km, null);

  const macro = regioes.find((r) => r.nome === MACRO);
  const oeste = regioes.find((r) => r.nome === PRUDENTE);
  const naRegiao = soNaRegiao(antes, macro);
  assert.deepEqual(naRegiao.municipios, []);
  assert.deepEqual(naRegiao.mesorregioes, [MACRO]);
  assert.equal(naRegiao.dist_max_km, 100);
  assert.equal(soNaRegiao(antes, oeste).dist_max_km, null);
  // O resultado nunca é uma busca anulada pela distância.
  for (const r of regioes) assert.equal(foraDoLimite(soNaRegiao(antes, r), municipios, regioes), null, r.nome);
  assert.equal(antes.dist_max_km, 100, "o filtro de origem não muda");
});

test("as cidades conhecidas de cada região pertencem mesmo a ela, pela lista do IBGE", () => {
  assert.deepEqual(Object.keys(CIDADES_DA_REGIAO).sort(), [...municipios.mesorregioes].sort());
  for (const [regiao, cidades] of Object.entries(CIDADES_DA_REGIAO)) {
    assert.ok(cidades.length >= 2 && cidades.length <= 3, regiao);
    for (const cidade of cidades) {
      const municipio = porNome(cidade);
      assert.ok(municipio, `${cidade} não está na lista de municípios`);
      assert.equal(municipio.mesorregiao, regiao, `${cidade} está em ${municipio.mesorregiao}, não em ${regiao}`);
    }
  }
  assert.equal(cidadesDaRegiao(MACRO), "Inclui Sorocaba, Jundiaí e Bragança Paulista");
  assert.equal(cidadesDaRegiao("Assis"), "Inclui Assis e Ourinhos");
  assert.equal(cidadesDaRegiao(MACRO, 2), "Inclui Sorocaba e Jundiaí");
  assert.equal(cidadesDaRegiao("Assis", 2), "Inclui Assis e Ourinhos");
  assert.equal(cidadesDaRegiao("Região que não existe"), "");
});
