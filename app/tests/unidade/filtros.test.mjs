// Regras da seção 2 do contrato de dados (busca salva e ordenações).
// Além dos casos escritos aqui, roda os vetores compartilhados com o coletor quando o arquivo
// collector/tests/vetores_filtros.json existir.
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  filtroPadrao,
  normalizarFiltro,
  criarPredicado,
  passa,
  filtrar,
  contar,
  ordenar,
  filtrosIguais,
  filtroEhPadrao,
  contarCriterios,
  CATEGORIAS,
  categoriaDoFiltro,
  descreverFiltro,
  nomeSugerido,
  CAMPOS_FILTRO,
} from "../../js/dominio/filtros.js";

const AGORA = "2026-12-29T10:00:00-03:00";

/** Imóvel completo e sem nada de especial: passa no filtro padrão. */
function imovel(extra = {}) {
  return {
    id: "fonte-1",
    fonte: "fonte",
    url: "https://www.example.com/lote/1",
    titulo: "Sítio com casa e pomar",
    descricao: "Área de terras com represa, casa sede e galpão.",
    tipo: "sitio",
    municipio: "Atibaia",
    ibge: 3504107,
    bairro: "Bairro do Portão",
    dist_capital_km: 49,
    mesorregiao: "Macro Metropolitana Paulista",
    area_ha: 12.1,
    area_construida_m2: 180,
    modalidade: "judicial",
    avaliacao: 1500000,
    pracas: [
      { n: 1, data: "2027-01-05T14:00:00-03:00", lance_min: 1500000 },
      { n: 2, data: "2027-01-15T14:00:00-03:00", lance_min: 750000 },
    ],
    ocupacao: "desocupado",
    status: "aberto",
    primeira_vez: "2026-12-20",
    sinais: [],
    nota: 82,
    ...extra,
  };
}

const com = (extra) => ({ ...filtroPadrao(), ...extra });

test("filtroPadrao segue o contrato e aceita um imóvel comum", () => {
  const f = filtroPadrao();
  assert.deepEqual(Object.keys(f).sort(), [...CAMPOS_FILTRO].sort());
  assert.equal(f.incluir_incompletos, true);
  assert.equal(f.incluir_encerrados, false);
  assert.equal(f.ocupacao, "qualquer");
  assert.equal(passa(imovel(), f, AGORA), true);
  assert.equal(passa(imovel(), {}, AGORA), true, "filtro vazio vale como padrão");
  assert.equal(passa(null, f, AGORA), false);
});

test("tipos: vazio aceita todos menos terreno; terreno só entra se estiver na lista", () => {
  for (const tipo of ["fazenda", "sitio", "chacara", "haras", "gleba", "area_rural"]) {
    assert.equal(passa(imovel({ tipo }), com({}), AGORA), true, tipo);
  }
  assert.equal(passa(imovel({ tipo: "terreno" }), com({}), AGORA), false);
  assert.equal(passa(imovel({ tipo: "terreno" }), com({ tipos: ["terreno"] }), AGORA), true);
  assert.equal(passa(imovel({ tipo: "terreno" }), com({ tipos: ["sitio", "terreno"] }), AGORA), true);
  assert.equal(passa(imovel({ tipo: "sitio" }), com({ tipos: ["fazenda"] }), AGORA), false);
  assert.equal(passa(imovel({ tipo: "sitio" }), com({ tipos: ["fazenda", "sitio"] }), AGORA), true);
  assert.equal(passa(imovel({ tipo: undefined }), com({ tipos: ["area_rural"] }), AGORA), true, "tipo ausente é area_rural");
});

test("modalidades: vazio aceita todas", () => {
  assert.equal(passa(imovel(), com({ modalidades: ["judicial"] }), AGORA), true);
  assert.equal(passa(imovel(), com({ modalidades: ["extrajudicial", "venda_direta"] }), AGORA), false);
  assert.equal(passa(imovel({ modalidade: undefined }), com({ modalidades: ["outro"] }), AGORA), true);
});

test("mesorregiões e municípios: basta estar em um dos dois conjuntos", () => {
  const meso = "Macro Metropolitana Paulista";
  assert.equal(passa(imovel(), com({ mesorregioes: [meso] }), AGORA), true);
  assert.equal(passa(imovel(), com({ mesorregioes: ["Bauru"] }), AGORA), false);
  assert.equal(passa(imovel(), com({ municipios: [3504107] }), AGORA), true);
  assert.equal(passa(imovel(), com({ municipios: ["3504107"] }), AGORA), true, "código como texto");
  assert.equal(passa(imovel(), com({ municipios: [3550308] }), AGORA), false);
  assert.equal(passa(imovel(), com({ mesorregioes: ["Bauru"], municipios: [3504107] }), AGORA), true);
  assert.equal(passa(imovel(), com({ mesorregioes: [meso], municipios: [3550308] }), AGORA), true);
  assert.equal(passa(imovel(), com({ mesorregioes: ["Bauru"], municipios: [3550308] }), AGORA), false);
  const semLocal = imovel({ ibge: undefined, mesorregiao: undefined, municipio: undefined });
  assert.equal(passa(semLocal, com({ mesorregioes: [meso] }), AGORA), false, "local não é restrição numérica");
  assert.equal(passa(semLocal, com({ municipios: [3504107] }), AGORA), false);
  assert.equal(passa(semLocal, com({}), AGORA), true);
});

test("preço compara com o lance vigente (limites inclusivos)", () => {
  // Em 29/12 a praça vigente é a 1ª (R$ 1.500.000); depois de 05/01 passa a ser a 2ª (R$ 750.000).
  assert.equal(passa(imovel(), com({ preco_max: 1500000 }), AGORA), true);
  assert.equal(passa(imovel(), com({ preco_max: 1499999 }), AGORA), false);
  assert.equal(passa(imovel(), com({ preco_min: 1500000 }), AGORA), true);
  assert.equal(passa(imovel(), com({ preco_min: 1500001 }), AGORA), false);
  const depois = "2027-01-06T00:00:00-03:00";
  assert.equal(passa(imovel(), com({ preco_max: 800000 }), depois), true);
  assert.equal(passa(imovel(), com({ preco_min: 800000 }), depois), false);
  assert.equal(passa(imovel(), com({ preco_min: 700000, preco_max: 800000 }), depois), true);
});

test("restrição numérica com dado ausente segue incluir_incompletos", () => {
  const casos = [
    [{ pracas: [], lance_min: undefined }, { preco_max: 1000000 }],
    [{ pracas: [], lance_min: undefined }, { preco_min: 1000 }],
    [{ area_ha: undefined }, { area_min_ha: 1 }],
    [{ area_ha: undefined }, { area_max_ha: 50 }],
    [{ dist_capital_km: undefined }, { dist_max_km: 150 }],
    [{ avaliacao: undefined }, { desagio_min_pct: 30 }],
    [{ nota: undefined }, { nota_min: 60 }],
    [{ pracas: [{ n: 1, data: null, lance_min: 500000 }] }, { dias_ate_leilao_max: 30 }],
    [{ pracas: [] }, { dias_ate_leilao_max: 30 }],
  ];
  for (const [faltando, restricao] of casos) {
    const alvo = imovel(faltando);
    const nome = JSON.stringify(restricao);
    assert.equal(passa(alvo, com({ ...restricao, incluir_incompletos: true }), AGORA), true, nome);
    assert.equal(passa(alvo, com({ ...restricao, incluir_incompletos: false }), AGORA), false, nome);
  }
  // Sem restrição numérica, incluir_incompletos não muda nada.
  assert.equal(passa(imovel({ area_ha: undefined, nota: undefined }), com({ incluir_incompletos: false }), AGORA), true);
});

test("área, distância, deságio e nota (limites inclusivos)", () => {
  assert.equal(passa(imovel(), com({ area_min_ha: 12.1, area_max_ha: 12.1 }), AGORA), true);
  assert.equal(passa(imovel(), com({ area_min_ha: 12.2 }), AGORA), false);
  assert.equal(passa(imovel(), com({ area_max_ha: 12 }), AGORA), false);
  assert.equal(passa(imovel(), com({ dist_max_km: 49 }), AGORA), true);
  assert.equal(passa(imovel(), com({ dist_max_km: 48 }), AGORA), false);
  assert.equal(passa(imovel(), com({ nota_min: 82 }), AGORA), true);
  assert.equal(passa(imovel(), com({ nota_min: 83 }), AGORA), false);
  // Deságio recalculado: 0% na 1ª praça, 50% na 2ª.
  assert.equal(passa(imovel(), com({ desagio_min_pct: 0 }), AGORA), true);
  assert.equal(passa(imovel(), com({ desagio_min_pct: 1 }), AGORA), false);
  assert.equal(passa(imovel(), com({ desagio_min_pct: 50 }), "2027-01-06T00:00:00-03:00"), true);
  assert.equal(passa(imovel(), com({ desagio_min_pct: 51 }), "2027-01-06T00:00:00-03:00"), false);
});

test("dias_ate_leilao_max conta dias corridos com fração", () => {
  const agora = "2027-01-02T02:00:00-03:00"; // faltam 3,5 dias para 05/01 às 14h
  assert.equal(passa(imovel(), com({ dias_ate_leilao_max: 4 }), agora), true);
  assert.equal(passa(imovel(), com({ dias_ate_leilao_max: 3.5 }), agora), true);
  assert.equal(passa(imovel(), com({ dias_ate_leilao_max: 3 }), agora), false);
  assert.equal(passa(imovel(), com({ dias_ate_leilao_max: 0 }), "2027-01-05T14:00:00-03:00"), true);
});

test("ocupação: qualquer, desocupado e nao_ocupado", () => {
  const ocupado = imovel({ ocupacao: "ocupado" });
  const desocupado = imovel({ ocupacao: "desocupado" });
  const naoInformado = imovel({ ocupacao: undefined });
  for (const alvo of [ocupado, desocupado, naoInformado]) {
    assert.equal(passa(alvo, com({ ocupacao: "qualquer" }), AGORA), true);
  }
  assert.equal(passa(ocupado, com({ ocupacao: "desocupado" }), AGORA), false);
  assert.equal(passa(desocupado, com({ ocupacao: "desocupado" }), AGORA), true);
  assert.equal(passa(naoInformado, com({ ocupacao: "desocupado" }), AGORA), false);
  assert.equal(passa(ocupado, com({ ocupacao: "nao_ocupado" }), AGORA), false);
  assert.equal(passa(desocupado, com({ ocupacao: "nao_ocupado" }), AGORA), true);
  assert.equal(passa(naoInformado, com({ ocupacao: "nao_ocupado" }), AGORA), true);
  assert.equal(passa(imovel({ ocupacao: null }), com({ ocupacao: "nao_ocupado" }), AGORA), true);
});

test("com_construcao: null ignora, true exige área construída, false exige ausência ou zero", () => {
  const comCasa = imovel({ area_construida_m2: 180 });
  const semCasa = imovel({ area_construida_m2: undefined });
  const zero = imovel({ area_construida_m2: 0 });
  assert.equal(passa(comCasa, com({ com_construcao: null }), AGORA), true);
  assert.equal(passa(semCasa, com({ com_construcao: null }), AGORA), true);
  assert.equal(passa(comCasa, com({ com_construcao: true }), AGORA), true);
  assert.equal(passa(semCasa, com({ com_construcao: true }), AGORA), false);
  assert.equal(passa(zero, com({ com_construcao: true }), AGORA), false);
  assert.equal(passa(comCasa, com({ com_construcao: false }), AGORA), false);
  assert.equal(passa(semCasa, com({ com_construcao: false }), AGORA), true);
  assert.equal(passa(zero, com({ com_construcao: false }), AGORA), true);
  // Não é restrição numérica: incluir_incompletos não salva quem não tem construção.
  assert.equal(passa(semCasa, com({ com_construcao: true, incluir_incompletos: true }), AGORA), false);
});

test("com_construcao olha a área construída e o campo tem_construcao (regra 8 do contrato)", () => {
  const casos = [
    // [campos, passa com true, passa com false]
    [{ tem_construcao: true }, true, false],
    [{ tem_construcao: false }, false, true],
    [{ tem_construcao: null }, false, true],
    [{ tem_construcao: false, area_construida_m2: 90 }, true, false],
    [{ tem_construcao: true, area_construida_m2: 0 }, true, false],
    [{ tem_construcao: "sim" }, false, true],
  ];
  for (const [campos, comTrue, comFalse] of casos) {
    const alvo = imovel({ area_construida_m2: undefined, ...campos });
    assert.equal(passa(alvo, com({ com_construcao: true }), AGORA), comTrue, JSON.stringify(campos));
    assert.equal(passa(alvo, com({ com_construcao: false }), AGORA), comFalse, JSON.stringify(campos));
    assert.equal(passa(alvo, com({ com_construcao: null }), AGORA), true, JSON.stringify(campos));
  }
  assert.deepEqual(descreverFiltro(com({ com_construcao: true })), ["com casa ou construção"]);
  assert.deepEqual(descreverFiltro(com({ com_construcao: false })), ["sem construção informada"]);
});

test("excluir_sinais reprova quem tem qualquer sinal listado", () => {
  const alvo = imovel({ sinais: ["ocupado", "sem_matricula"] });
  assert.equal(passa(alvo, com({ excluir_sinais: ["fracao_ideal"] }), AGORA), true);
  assert.equal(passa(alvo, com({ excluir_sinais: ["fracao_ideal", "sem_matricula"] }), AGORA), false);
  assert.equal(passa(imovel({ sinais: undefined }), com({ excluir_sinais: ["fracao_ideal"] }), AGORA), true);
});

test("texto_inclui e texto_exclui ignoram acentos e caixa", () => {
  assert.equal(passa(imovel(), com({ texto_inclui: ["REPRESA"] }), AGORA), true);
  assert.equal(passa(imovel(), com({ texto_inclui: ["sitio", "galpao"] }), AGORA), true);
  assert.equal(passa(imovel(), com({ texto_inclui: ["represa", "piscina"] }), AGORA), false);
  assert.equal(passa(imovel(), com({ texto_inclui: ["atibaia"] }), AGORA), true, "município entra na busca");
  assert.equal(passa(imovel(), com({ texto_inclui: ["portão"] }), AGORA), true, "bairro entra na busca");
  assert.equal(passa(imovel(), com({ texto_exclui: ["posse"] }), AGORA), true);
  assert.equal(passa(imovel(), com({ texto_exclui: ["posse", "Galpão"] }), AGORA), false);
  assert.equal(passa(imovel(), com({ texto_inclui: ["  "], texto_exclui: [""] }), AGORA), true, "termo vazio é ignorado");
});

test("incluir_encerrados: falso exige status aberto e próxima praça (ou nenhuma praça)", () => {
  const passadas = [
    { n: 1, data: "2026-12-01T14:00:00-03:00", lance_min: 900000 },
    { n: 2, data: "2026-12-15T14:00:00-03:00", lance_min: 450000 },
  ];
  const encerradoPorData = imovel({ pracas: passadas });
  const arrematado = imovel({ status: "arrematado" });
  const semPracas = imovel({ pracas: [], lance_min: 500000 });
  const semData = imovel({ pracas: [{ n: 1, data: null, lance_min: 500000 }] });
  assert.equal(passa(encerradoPorData, com({}), AGORA), false);
  assert.equal(passa(arrematado, com({}), AGORA), false);
  assert.equal(passa(semPracas, com({}), AGORA), true);
  assert.equal(passa(semData, com({}), AGORA), true);
  assert.equal(passa(encerradoPorData, com({ incluir_encerrados: true }), AGORA), true);
  assert.equal(passa(arrematado, com({ incluir_encerrados: true }), AGORA), true);
  for (const status of ["suspenso", "encerrado", "sem_lance", "cancelado", "removido"]) {
    assert.equal(passa(imovel({ status }), com({}), AGORA), false, status);
  }
});

test("filtrar e contar dão o mesmo resultado que passa", () => {
  const lista = [
    imovel({ id: "a" }),
    imovel({ id: "b", tipo: "fazenda" }),
    imovel({ id: "c", tipo: "terreno" }),
    imovel({ id: "d", status: "cancelado" }),
  ];
  const f = com({ tipos: ["sitio", "terreno"] });
  assert.deepEqual(filtrar(lista, f, AGORA).map((i) => i.id), ["a", "c"]);
  assert.equal(contar(lista, f, AGORA), 2);
  assert.equal(contar(lista, filtroPadrao(), AGORA), 2);
  assert.deepEqual(filtrar(null, f, AGORA), []);
  const teste = criarPredicado(f, AGORA);
  assert.deepEqual(lista.map(teste), [true, false, true, false]);
});

test("normalizarFiltro completa campos e limpa tipos errados", () => {
  const f = normalizarFiltro({
    id: "b1",
    nome: "Minha busca",
    tipos: ["sitio", "sitio", 3, " chacara "],
    municipios: ["3504107", 3550308, "x", 1.5],
    preco_max: "1500000",
    area_min_ha: 1,
    ocupacao: "talvez",
    com_construcao: "sim",
    texto_inclui: ["  represa ", ""],
    incluir_incompletos: undefined,
    incluir_encerrados: 1,
  });
  assert.deepEqual(f.tipos, ["sitio", "chacara"]);
  assert.deepEqual(f.municipios, [3504107, 3550308]);
  assert.equal(f.preco_max, null);
  assert.equal(f.area_min_ha, 1);
  assert.equal(f.ocupacao, "qualquer");
  assert.equal(f.com_construcao, null);
  assert.deepEqual(f.texto_inclui, ["represa"]);
  assert.equal(f.incluir_incompletos, true);
  assert.equal(f.incluir_encerrados, false);
  assert.equal("id" in f, false);
  assert.equal("nome" in f, false);
  assert.deepEqual(normalizarFiltro(null), filtroPadrao());
});

test("o exemplo de busca salva do contrato funciona como descrito", () => {
  const busca = {
    id: "b1", nome: "Sítios até 150 km", ativo: true, notificar: true,
    tipos: ["sitio", "chacara"],
    modalidades: [],
    preco_min: null, preco_max: 1500000,
    area_min_ha: 1, area_max_ha: 50,
    dist_max_km: 150,
    mesorregioes: [], municipios: [],
    desagio_min_pct: null,
    dias_ate_leilao_max: null,
    ocupacao: "qualquer",
    com_construcao: null,
    nota_min: null,
    excluir_sinais: ["fracao_ideal", "direitos_possessorios"],
    texto_inclui: [], texto_exclui: [],
    incluir_incompletos: true,
    incluir_encerrados: false,
  };
  assert.equal(passa(imovel(), busca, AGORA), true);
  assert.equal(passa(imovel({ sinais: ["fracao_ideal"] }), busca, AGORA), false);
  assert.equal(passa(imovel({ dist_capital_km: 151 }), busca, AGORA), false);
  assert.equal(passa(imovel({ area_ha: 0.5 }), busca, AGORA), false);
  assert.equal(passa(imovel({ tipo: "fazenda" }), busca, AGORA), false);
});

/* ------------------------------------------------------------------ ordenações */

function ids(lista) {
  return lista.map((i) => i.id);
}

const pracaEm = (data, lance) => [{ n: 1, data, lance_min: lance }];

test("ordenar não altera a lista original e desempata por id", () => {
  const lista = [imovel({ id: "c" }), imovel({ id: "a" }), imovel({ id: "b" })];
  const copia = [...lista];
  assert.deepEqual(ids(ordenar(lista, "relevancia", AGORA)), ["a", "b", "c"]);
  assert.deepEqual(lista, copia);
  assert.deepEqual(ordenar(null, "data", AGORA), []);
});

test("relevancia: nota decrescente, depois data crescente, ausentes no fim", () => {
  const lista = [
    imovel({ id: "sem-nota", nota: undefined }),
    imovel({ id: "nota-70", nota: 70 }),
    imovel({ id: "nota-90-tarde", nota: 90, pracas: pracaEm("2027-03-01T10:00:00-03:00", 1) }),
    imovel({ id: "nota-90-cedo", nota: 90, pracas: pracaEm("2027-01-10T10:00:00-03:00", 1) }),
    imovel({ id: "nota-90-sem-data", nota: 90, pracas: pracaEm(null, 1) }),
  ];
  assert.deepEqual(ids(ordenar(lista, "relevancia", AGORA)), [
    "nota-90-cedo",
    "nota-90-tarde",
    "nota-90-sem-data",
    "nota-70",
    "sem-nota",
  ]);
  assert.deepEqual(ids(ordenar(lista, "criterio-inexistente", AGORA)), ids(ordenar(lista, "relevancia", AGORA)));
});

test("data: próxima praça crescente, sem data por último", () => {
  const lista = [
    imovel({ id: "encerrado", pracas: pracaEm("2026-12-01T10:00:00-03:00", 1) }),
    imovel({ id: "sem-data", pracas: pracaEm(null, 1) }),
    imovel({ id: "marco", pracas: pracaEm("2027-03-01T10:00:00-03:00", 1) }),
    imovel({ id: "janeiro", pracas: pracaEm("2027-01-10T10:00:00-03:00", 1) }),
    imovel({ id: "sem-pracas", pracas: [] }),
  ];
  assert.deepEqual(ids(ordenar(lista, "data", AGORA)), ["janeiro", "marco", "encerrado", "sem-data", "sem-pracas"]);
});

test("preco_asc, preco_desc e preco_ha usam o lance vigente; ausentes sempre no fim", () => {
  const futuro = "2027-02-01T10:00:00-03:00";
  const lista = [
    imovel({ id: "caro", area_ha: 10, pracas: pracaEm(futuro, 900000) }),
    imovel({ id: "barato", area_ha: 1, pracas: pracaEm(futuro, 300000) }),
    imovel({ id: "medio", area_ha: 100, pracas: pracaEm(futuro, 600000) }),
    imovel({ id: "sem-preco", area_ha: 5, pracas: pracaEm(futuro, null) }),
  ];
  assert.deepEqual(ids(ordenar(lista, "preco_asc", AGORA)), ["barato", "medio", "caro", "sem-preco"]);
  assert.deepEqual(ids(ordenar(lista, "preco_desc", AGORA)), ["caro", "medio", "barato", "sem-preco"]);
  assert.deepEqual(ids(ordenar(lista, "preco_ha", AGORA)), ["medio", "caro", "barato", "sem-preco"]);
});

test("desagio decrescente, novos por primeira_vez decrescente, distancia crescente", () => {
  const futuro = "2027-02-01T10:00:00-03:00";
  const lista = [
    imovel({ id: "a", avaliacao: 1000000, pracas: pracaEm(futuro, 800000), primeira_vez: "2026-12-01", dist_capital_km: 300 }),
    imovel({ id: "b", avaliacao: 1000000, pracas: pracaEm(futuro, 400000), primeira_vez: "2026-12-28", dist_capital_km: 80 }),
    imovel({ id: "c", avaliacao: undefined, pracas: pracaEm(futuro, 100000), primeira_vez: undefined, dist_capital_km: undefined }),
    imovel({ id: "d", avaliacao: 1000000, pracas: pracaEm(futuro, 1200000), primeira_vez: "2026-12-28", dist_capital_km: 80 }),
  ];
  assert.deepEqual(ids(ordenar(lista, "desagio", AGORA)), ["b", "a", "d", "c"]);
  assert.deepEqual(ids(ordenar(lista, "novos", AGORA)), ["b", "d", "a", "c"]);
  assert.deepEqual(ids(ordenar(lista, "distancia", AGORA)), ["b", "d", "a", "c"]);
});

/* ------------------------------------------------------------------ apoio às telas */

test("filtrosIguais ignora ordem das listas e campos que não são critério", () => {
  const a = com({ tipos: ["sitio", "chacara"], preco_max: 1500000 });
  const b = { ...com({ tipos: ["chacara", "sitio"], preco_max: 1500000 }), id: "b1", nome: "x", notificar: true };
  assert.equal(filtrosIguais(a, b), true);
  assert.equal(filtrosIguais(a, com({ tipos: ["sitio"], preco_max: 1500000 })), false);
  assert.equal(filtrosIguais(a, com({ tipos: ["sitio", "chacara"], preco_max: 1500001 })), false);
  assert.equal(filtroEhPadrao(filtroPadrao()), true);
  assert.equal(filtroEhPadrao({}), true);
  assert.equal(filtroEhPadrao(com({ incluir_encerrados: true })), false);
});

test("contarCriterios conta grupos de critérios ativos", () => {
  assert.equal(contarCriterios(filtroPadrao()), 0);
  assert.equal(contarCriterios(com({ tipos: ["sitio"], preco_min: 1, preco_max: 2, dist_max_km: 100 })), 3);
  assert.equal(contarCriterios(com({ mesorregioes: ["Bauru"], municipios: [1], incluir_incompletos: false })), 2);
});

test("categorias da barra de Explorar", () => {
  assert.equal(CATEGORIAS[0].id, "todos");
  assert.equal(categoriaDoFiltro(filtroPadrao()), "todos");
  assert.equal(categoriaDoFiltro(com({ tipos: ["sitio"] })), "sitios");
  assert.equal(categoriaDoFiltro(com({ tipos: ["area_rural", "gleba"] })), "glebas");
  assert.equal(categoriaDoFiltro(com({ tipos: ["sitio", "fazenda"] })), null);
  for (const categoria of CATEGORIAS) assert.equal(categoria.tipos.includes("terreno"), false);
});

test("descreverFiltro e nomeSugerido falam a língua de quem usa", () => {
  assert.deepEqual(descreverFiltro(filtroPadrao()), []);
  assert.equal(nomeSugerido(filtroPadrao()), "Todos os imóveis");
  const f = com({ tipos: ["sitio", "chacara"], preco_max: 1500000, dist_max_km: 150, area_min_ha: 1, area_max_ha: 50 });
  assert.deepEqual(descreverFiltro(f), ["Sítios e chácaras", "até R$ 1,5 mi", "até 150 km da capital", "de 1 ha a 50 ha"]);
  assert.equal(nomeSugerido(f), "Sítios e chácaras, até R$ 1,5 mi");
  const nomeMunicipio = (i) => ({ 3504107: "Atibaia", 3509502: "Campinas", 3506003: "Bauru" })[i];
  const local = (municipios, mesorregioes) => descreverFiltro(com({ municipios, mesorregioes }), { nomeMunicipio });
  assert.deepEqual(local([3504107], ["Campinas"]), ["Atibaia e região Campinas"]);
  // A região e a cidade de mesmo nome não se confundem, nem no resumo nem no nome sugerido para salvar.
  assert.deepEqual(local([], ["Campinas"]), ["região Campinas"]);
  assert.deepEqual(local([3509502], []), ["Campinas"]);
  assert.deepEqual(local([3509502], ["Campinas"]), ["Campinas e região Campinas"]);
  assert.equal(nomeSugerido(com({ mesorregioes: ["Campinas"] })), "Região Campinas");
  assert.equal(nomeSugerido(com({ municipios: [3509502] }), { nomeMunicipio }), "Campinas");
  assert.deepEqual(local([], ["Vale do Paraíba Paulista"]), ["região Vale do Paraíba"]);
  assert.deepEqual(local([], ["Campinas", "Bauru"]), ["regiões Campinas e Bauru"]);
  assert.deepEqual(local([3504107, 3506003], []), ["Atibaia e Bauru"]);
  assert.deepEqual(local([], ["Campinas", "Bauru", "Marília"]), ["região Campinas e mais 2 regiões"]);
  assert.deepEqual(local([3504107, 3506003, 3509502], []), ["Atibaia e mais 2 cidades"]);
  assert.deepEqual(local([3504107], ["Campinas", "Bauru"]), ["Atibaia e mais 2 lugares"]);
  assert.deepEqual(local([9999999], []), ["município 9999999"]);
  assert.deepEqual(descreverFiltro(com({ preco_min: 300000 })), ["a partir de R$ 300 mil"]);
  assert.deepEqual(descreverFiltro(com({ excluir_sinais: ["fracao_ideal"], incluir_encerrados: true })), [
    'sem "fração ideal"',
    "com encerrados",
  ]);
});

/* ------------------------------------------------------------------ vetores compartilhados */

const CAMINHO_VETORES = fileURLToPath(new URL("../../../collector/tests/vetores_filtros.json", import.meta.url));

if (existsSync(CAMINHO_VETORES)) {
  const vetores = JSON.parse(readFileSync(CAMINHO_VETORES, "utf8"));
  const casos = Array.isArray(vetores.casos) ? vetores.casos : [];
  test(`vetores compartilhados com o coletor (${casos.length} casos)`, async (t) => {
    assert.ok(casos.length > 0, "vetores_filtros.json sem casos");
    for (const [i, caso] of casos.entries()) {
      await t.test(caso.nome ?? `caso ${i + 1}`, () => {
        const agora = caso.agora ?? vetores.agora;
        assert.ok(agora, "caso sem 'agora'");
        assert.equal(passa(caso.imovel, caso.filtro, agora), caso.passa);
      });
    }
  });
} else {
  test("vetores compartilhados com o coletor", { skip: "collector/tests/vetores_filtros.json ainda não existe" }, () => {});
}
