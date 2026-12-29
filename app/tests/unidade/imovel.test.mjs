// Regras da seção 1 do contrato de dados (próxima praça, lance vigente, deságio, preço por hectare).
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  partesIso,
  deIso,
  instante,
  paraIso,
  diaDeBrasilia,
  arredondarMeioPar,
  pracasDe,
  proximaPraca,
  lanceVigente,
  desagioPct,
  precoHa,
  statusEfetivo,
  ehNovo,
  urgencia,
  situacao,
} from "../../js/dominio/imovel.js";

const AGORA = "2026-12-29T10:00:00-03:00";

test("deIso lê data e hora com fuso, sem fuso (Brasília) e só data", () => {
  assert.equal(deIso("2027-01-15T14:00:00-03:00"), Date.UTC(2027, 0, 15, 17, 0, 0));
  assert.equal(deIso("2027-01-15T14:00:00"), Date.UTC(2027, 0, 15, 17, 0, 0));
  assert.equal(deIso("2027-01-15T14:00"), Date.UTC(2027, 0, 15, 17, 0, 0));
  assert.equal(deIso("2027-01-15 14:00:00"), Date.UTC(2027, 0, 15, 17, 0, 0));
  assert.equal(deIso("2027-01-15T17:00:00Z"), Date.UTC(2027, 0, 15, 17, 0, 0));
  assert.equal(deIso("2027-01-15T14:00:00-0300"), Date.UTC(2027, 0, 15, 17, 0, 0));
  assert.equal(deIso("2027-01-15T15:00:00-02:00"), Date.UTC(2027, 0, 15, 17, 0, 0));
  assert.equal(deIso("2027-01-15"), Date.UTC(2027, 0, 15, 3, 0, 0));
  assert.equal(deIso("2027-01-15T14:00:00.250-03:00"), Date.UTC(2027, 0, 15, 17, 0, 0, 250));
});

test("deIso devolve null para vazio, lixo e datas impossíveis", () => {
  for (const ruim of [null, undefined, "", "amanhã", "15/01/2027", "2027-13-01", "2027-02-30", "2027-01-15T25:00", 20270115, {}]) {
    assert.equal(deIso(ruim), null, String(ruim));
  }
});

test("partesIso preserva a hora de parede escrita no texto", () => {
  const p = partesIso("2027-01-15T14:30:00-03:00");
  assert.deepEqual(
    { ano: p.ano, mes: p.mes, dia: p.dia, hora: p.hora, minuto: p.minuto, temHora: p.temHora },
    { ano: 2027, mes: 1, dia: 15, hora: 14, minuto: 30, temHora: true },
  );
  assert.equal(partesIso("2027-01-15").temHora, false);
});

test("instante aceita Date, número e texto; paraIso escreve no fuso de Brasília", () => {
  const t = Date.UTC(2026, 11, 29, 13, 0, 0);
  assert.equal(instante(new Date(t)), t);
  assert.equal(instante(t), t);
  assert.equal(instante(AGORA), t);
  assert.equal(paraIso(t), "2026-12-29T10:00:00-03:00");
  assert.equal(paraIso(Date.UTC(2027, 0, 1, 2, 59, 59, 900)), "2026-12-31T23:59:59-03:00");
  assert.equal(deIso(paraIso(t)), t);
});

test("diaDeBrasilia muda à meia-noite de Brasília, não à meia-noite UTC", () => {
  const antes = deIso("2026-12-29T23:59:59-03:00");
  const depois = deIso("2026-12-30T00:00:00-03:00");
  assert.equal(diaDeBrasilia(depois) - diaDeBrasilia(antes), 1);
  assert.equal(diaDeBrasilia(deIso("2026-12-29T21:30:00-03:00")), diaDeBrasilia(deIso("2026-12-29T00:00:00-03:00")));
});

test("arredondarMeioPar imita round() do Python", () => {
  const casos = [
    [0.5, 0], [1.5, 2], [2.5, 2], [3.5, 4], [50.5, 50], [51.5, 52], [49.4, 49], [49.6, 50],
    [-0.5, 0], [-1.5, -2], [-2.5, -2], [-3.5, -4], [-0.4, 0], [7, 7],
  ];
  for (const [entrada, esperado] of casos) {
    assert.equal(arredondarMeioPar(entrada), esperado, String(entrada));
    assert.ok(!Object.is(arredondarMeioPar(entrada), -0), "nunca devolve -0");
  }
});

test("pracasDe tolera ausência e itens inválidos", () => {
  assert.deepEqual(pracasDe(null), []);
  assert.deepEqual(pracasDe({}), []);
  assert.deepEqual(pracasDe({ pracas: "x" }), []);
  assert.equal(pracasDe({ pracas: [null, { n: 1 }, 3] }).length, 1);
});

test("regra 1: entre as praças futuras, vale a de menor data", () => {
  const imovel = {
    pracas: [
      { n: 2, data: "2027-01-25T14:00:00-03:00", lance_min: 500000 },
      { n: 1, data: "2027-01-15T14:00:00-03:00", lance_min: 1000000 },
    ],
  };
  assert.equal(proximaPraca(imovel, AGORA).n, 1);
  assert.equal(proximaPraca(imovel, "2027-01-15T14:00:00-03:00").n, 1, "data igual a agora ainda conta");
  assert.equal(proximaPraca(imovel, "2027-01-15T14:00:01-03:00").n, 2);
});

test("regra 1 vence a regra 2: praça futura datada passa na frente de praça sem data", () => {
  const imovel = { pracas: [{ n: 1, data: null }, { n: 2, data: "2027-02-01T10:00:00-03:00" }] };
  assert.equal(proximaPraca(imovel, AGORA).n, 2);
});

test("regra 2: sem praça futura, vale a de menor n entre as sem data", () => {
  const imovel = {
    pracas: [
      { n: 1, data: "2026-12-01T14:00:00-03:00", lance_min: 900000 },
      { n: 3, data: null, lance_min: 400000 },
      { n: 2, lance_min: 600000 },
    ],
  };
  assert.equal(proximaPraca(imovel, AGORA).n, 2);
});

test("regra 3: todas com data e todas passadas, não há próxima praça", () => {
  const imovel = {
    status: "aberto",
    pracas: [
      { n: 1, data: "2026-12-01T14:00:00-03:00", lance_min: 900000 },
      { n: 2, data: "2026-12-15T14:00:00-03:00", lance_min: 450000 },
    ],
  };
  assert.equal(proximaPraca(imovel, AGORA), null);
  assert.equal(statusEfetivo(imovel, AGORA), "encerrado");
});

test("sem praças não há próxima praça, mas o imóvel segue aberto", () => {
  assert.equal(proximaPraca({ pracas: [] }, AGORA), null);
  assert.equal(proximaPraca({}, AGORA), null);
  assert.equal(statusEfetivo({ status: "aberto" }, AGORA), "aberto");
  assert.equal(statusEfetivo({}, AGORA), "aberto");
});

test("praça só com data (sem hora) vale a partir da meia-noite de Brasília", () => {
  const imovel = { pracas: [{ n: 1, data: "2027-01-15", lance_min: 10 }] };
  assert.equal(proximaPraca(imovel, "2027-01-14T23:59:59-03:00").n, 1);
  assert.equal(proximaPraca(imovel, "2027-01-15T00:00:00-03:00").n, 1);
  assert.equal(proximaPraca(imovel, "2027-01-15T00:00:01-03:00"), null);
});

test("regra 4: lance vigente é o da próxima praça", () => {
  const imovel = {
    lance_min: 1,
    pracas: [
      { n: 1, data: "2027-01-15T14:00:00-03:00", lance_min: 1000000 },
      { n: 2, data: "2027-01-25T14:00:00-03:00", lance_min: 500000 },
    ],
  };
  assert.equal(lanceVigente(imovel, AGORA), 1000000);
  assert.equal(lanceVigente(imovel, "2027-01-20T00:00:00-03:00"), 500000);
});

test("regra 4: próxima praça sem valor usa o menor lance conhecido", () => {
  const imovel = {
    pracas: [
      { n: 1, data: "2026-12-01T14:00:00-03:00", lance_min: 800000 },
      { n: 2, data: "2027-01-25T14:00:00-03:00", lance_min: null },
      { n: 3, data: "2027-02-25T14:00:00-03:00", lance_min: 300000 },
    ],
  };
  assert.equal(lanceVigente(imovel, AGORA), 300000);
});

test("regra 4: leilão encerrado mostra o menor lance conhecido", () => {
  const imovel = {
    pracas: [
      { n: 1, data: "2026-12-01T14:00:00-03:00", lance_min: 800000 },
      { n: 2, data: "2026-12-10T14:00:00-03:00", lance_min: 400000 },
    ],
  };
  assert.equal(lanceVigente(imovel, AGORA), 400000);
});

test("regra 4: sem praças usa o lance_min do imóvel; com praças sem valor, é null", () => {
  assert.equal(lanceVigente({ lance_min: 250000 }, AGORA), 250000);
  assert.equal(lanceVigente({ lance_min: 250000, pracas: [] }, AGORA), 250000);
  assert.equal(lanceVigente({}, AGORA), null);
  assert.equal(lanceVigente({ lance_min: 250000, pracas: [{ n: 1, data: "2027-01-25T14:00:00-03:00" }] }, AGORA), null);
});

test("regra 5: deságio inteiro, negativo quando o lance passa da avaliação", () => {
  const com = (lance, avaliacao) => ({ avaliacao, pracas: [{ n: 1, data: "2027-01-25T14:00:00-03:00", lance_min: lance }] });
  assert.equal(desagioPct(com(750000, 1500000), AGORA), 50);
  assert.equal(desagioPct(com(1000000, 1000000), AGORA), 0);
  assert.equal(desagioPct(com(1100000, 1000000), AGORA), -10);
  assert.equal(desagioPct(com(333333, 1000000), AGORA), 67);
  assert.equal(desagioPct(com(750000, 0), AGORA), null);
  assert.equal(desagioPct(com(750000, null), AGORA), null);
  assert.equal(desagioPct({ avaliacao: 1000000 }, AGORA), null);
  assert.ok(!Object.is(desagioPct(com(1000000, 1000000), AGORA), -0));
});

test("regra 5: o deságio acompanha a praça vigente, não a fotografia da coleta", () => {
  const imovel = {
    avaliacao: 1000000,
    desagio_pct: 0,
    pracas: [
      { n: 1, data: "2027-01-15T14:00:00-03:00", lance_min: 1000000 },
      { n: 2, data: "2027-01-25T14:00:00-03:00", lance_min: 600000 },
    ],
  };
  assert.equal(desagioPct(imovel, AGORA), 0);
  assert.equal(desagioPct(imovel, "2027-01-16T00:00:00-03:00"), 40);
});

test("regra 6: preço por hectare só com lance e área positivos", () => {
  const imovel = { area_ha: 12.5, pracas: [{ n: 1, data: "2027-01-25T14:00:00-03:00", lance_min: 750000 }] };
  assert.equal(precoHa(imovel, AGORA), 60000);
  assert.equal(precoHa({ ...imovel, area_ha: 0 }, AGORA), null);
  assert.equal(precoHa({ ...imovel, area_ha: null }, AGORA), null);
  assert.equal(precoHa({ area_ha: 10 }, AGORA), null);
});

test("statusEfetivo mantém o status publicado quando não é aberto", () => {
  const futuro = [{ n: 1, data: "2027-01-25T14:00:00-03:00" }];
  for (const status of ["suspenso", "arrematado", "sem_lance", "cancelado", "removido", "encerrado"]) {
    assert.equal(statusEfetivo({ status, pracas: futuro }, AGORA), status);
  }
});

test("ehNovo com visto_ate: compara com a primeira aparição", () => {
  const imovel = { primeira_vez: "2026-12-28" };
  assert.equal(ehNovo(imovel, "2026-12-27T20:00:00-03:00"), true);
  assert.equal(ehNovo(imovel, "2026-12-28T10:00:00-03:00"), true, "achado do mesmo dia não se perde");
  assert.equal(ehNovo(imovel, "2026-12-29T00:00:00-03:00"), false);
  assert.equal(ehNovo({}, "2026-12-01T00:00:00-03:00"), false);
  assert.equal(ehNovo({ primeira_vez: "lixo" }, "2026-12-01T00:00:00-03:00"), false);
});

test("ehNovo usa o instante exato do histórico quando informado", () => {
  const imovel = { primeira_vez: "2026-12-28" };
  const opcoes = { quandoNovo: "2026-12-28T07:00:00-03:00" };
  assert.equal(ehNovo(imovel, "2026-12-28T10:00:00-03:00", opcoes), false);
  assert.equal(ehNovo(imovel, "2026-12-28T06:00:00-03:00", opcoes), true);
  assert.equal(ehNovo({}, "2026-12-28T06:00:00-03:00", opcoes), true);
});

test("ehNovo com a base inicial: a primeira coleta nunca é novidade", () => {
  const baseEm = "2026-12-27T16:45:00-03:00";
  const agora = "2026-12-29T10:00:00-03:00";
  const daBase = { primeira_vez: "2026-12-27" };
  // registro da base, com e sem o instante exato do histórico, com e sem visita
  assert.equal(ehNovo(daBase, null, { baseEm, agora, quandoNovo: baseEm }), false);
  assert.equal(ehNovo(daBase, null, { baseEm, agora }), false);
  assert.equal(ehNovo(daBase, "2026-12-26T08:00:00-03:00", { baseEm, agora, quandoNovo: baseEm }), false);
  assert.equal(ehNovo({ primeira_vez: "2026-12-20" }, null, { baseEm, agora }), false, "anterior à base");
  // segunda coleta no mesmo dia da base: só o histórico distingue
  assert.equal(ehNovo(daBase, null, { baseEm, agora, quandoNovo: "2026-12-27T18:02:00-03:00" }), true);
  // dias seguintes: novo até a pessoa visitar
  const depois = { primeira_vez: "2026-12-28" };
  assert.equal(ehNovo(depois, null, { baseEm, agora }), true);
  assert.equal(ehNovo(depois, "2026-12-26T08:00:00-03:00", { baseEm, agora }), true, "visita anterior à base não esconde");
  assert.equal(ehNovo(depois, "2026-12-29T09:00:00-03:00", { baseEm, agora }), false);
  // sem base, nada muda
  assert.equal(ehNovo(daBase, null, { agora }), true);
  assert.equal(ehNovo(daBase, null, { agora, baseEm: "lixo" }), true);
});

test("ehNovo sem visto_ate: janela de dias a partir de agora", () => {
  const agora = "2026-12-29T10:00:00-03:00";
  assert.equal(ehNovo({ primeira_vez: "2026-12-29" }, null, { agora }), true);
  assert.equal(ehNovo({ primeira_vez: "2026-12-23" }, null, { agora }), true);
  assert.equal(ehNovo({ primeira_vez: "2026-12-22" }, null, { agora }), false);
  assert.equal(ehNovo({ primeira_vez: "2026-12-28" }, undefined, { agora, janelaDias: 1 }), false);
  assert.equal(ehNovo({ primeira_vez: "2026-12-30" }, null, { agora }), false, "data futura não é novidade");
});

test("urgencia classifica por dia de calendário em Brasília", () => {
  const em = (data, status = "aberto") => ({ status, pracas: [{ n: 1, data, lance_min: 1 }] });
  assert.equal(urgencia(em("2026-12-29T23:00:00-03:00"), AGORA).nivel, "hoje");
  assert.equal(urgencia(em("2026-12-30T00:30:00-03:00"), AGORA).nivel, "amanha");
  assert.equal(urgencia(em("2026-12-31T09:00:00-03:00"), AGORA).nivel, "semana");
  assert.equal(urgencia(em("2027-01-05T09:00:00-03:00"), AGORA).nivel, "semana");
  assert.equal(urgencia(em("2027-01-05T09:00:00-03:00"), AGORA).dias, 7);
  assert.equal(urgencia(em("2027-01-06T09:00:00-03:00"), AGORA).nivel, "normal");
  assert.equal(urgencia(em("2026-12-20T09:00:00-03:00"), AGORA).nivel, "encerrado");
  assert.equal(urgencia(em("2027-01-06T09:00:00-03:00", "suspenso"), AGORA).nivel, "encerrado");
  assert.equal(urgencia(em("2027-01-06T09:00:00-03:00", "suspenso"), AGORA).status, "suspenso");
  assert.equal(urgencia(em(null), AGORA).nivel, "sem_data");
  assert.equal(urgencia({ status: "aberto" }, AGORA).nivel, "sem_data");
});

test("situacao reúne praça, lance, deságio, preço por hectare e urgência", () => {
  const imovel = {
    status: "aberto",
    avaliacao: 1500000,
    area_ha: 12.5,
    pracas: [
      { n: 1, data: "2026-12-20T14:00:00-03:00", lance_min: 1500000 },
      { n: 2, data: "2027-01-03T14:00:00-03:00", lance_min: 750000 },
    ],
  };
  const s = situacao(imovel, AGORA);
  assert.equal(s.praca.n, 2);
  assert.equal(s.quando, deIso("2027-01-03T14:00:00-03:00"));
  assert.equal(s.lance, 750000);
  assert.equal(s.desagio, 50);
  assert.equal(s.precoHa, 60000);
  assert.equal(s.status, "aberto");
  assert.equal(s.urgencia.nivel, "semana");
  assert.equal(s.urgencia.dias, 5);
});
