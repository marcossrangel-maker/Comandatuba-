// Armazenamento do estado privado: banco local e banco do artefato (com o banco falso dos testes).
// Rodar: node --test "app/tests/unidade/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { criarBanco, COLECOES } from "../../js/nucleo/armazenamento.js";
import "../claude-falso.js";

const { criarDbFalso } = globalThis.GarimpoFalso;

const pausa = (ms) => new Promise((resolver) => setTimeout(resolver, ms));

/** Storage em memória com a mesma interface do localStorage. */
function armazemFalso(inicial = {}) {
  const mapa = new Map(Object.entries(inicial));
  return {
    get length() {
      return mapa.size;
    },
    key: (i) => [...mapa.keys()][i] ?? null,
    getItem: (k) => (mapa.has(k) ? mapa.get(k) : null),
    setItem: (k, v) => void mapa.set(k, String(v)),
    removeItem: (k) => void mapa.delete(k),
    despejo: () => Object.fromEntries(mapa),
  };
}

function bancoLocal(armazem = armazemFalso()) {
  return criarBanco({ esperarDb: false, armazem });
}

/** Banco em modo artefato com prazos curtos. `falso` é o retorno de criarDbFalso. */
function bancoArtefato(falso, extras = {}) {
  return criarBanco({
    esperarDb: true,
    obterDb: () => pausa(extras.atrasoDb ?? 5).then(() => falso.db),
    armazem: extras.armazem ?? armazemFalso(),
    esperaRajadaMs: 15,
    limiteCargaMs: extras.limiteCargaMs ?? 2000,
    novasTentativasMs: [5, 10],
  });
}

async function ate(condicao, limiteMs = 1500) {
  const inicio = Date.now();
  while (!condicao()) {
    if (Date.now() - inicio > limiteMs) throw new Error("condição não atingida no prazo");
    await pausa(5);
  }
}

test("as coleções são as do contrato", () => {
  assert.deepEqual(COLECOES, ["buscas", "catalogo", "dd_pedidos", "dd", "relatorios", "config"]);
  const banco = bancoLocal();
  assert.throws(() => banco.colecao("inexistente"));
});

/* ------------------------------------------------------------------ banco local */

test("local: gravar, obter, listar, mesclar e remover", async () => {
  const banco = bancoLocal();
  await banco.iniciar();
  const catalogo = banco.colecao("catalogo");
  assert.deepEqual(await catalogo.listar(), []);
  assert.equal(await catalogo.obter("demo-001"), null);

  assert.deepEqual(await catalogo.gravar("demo-002", { etapa: "interesse", notas: "" }), { ok: true });
  assert.deepEqual(await catalogo.gravar("demo-001", { etapa: "analise" }), { ok: true });
  assert.deepEqual(await catalogo.listar(), [
    { etapa: "analise", id: "demo-001" },
    { etapa: "interesse", notas: "", id: "demo-002" },
  ]);
  assert.deepEqual(catalogo.atual(), await catalogo.listar());

  await catalogo.mesclar("demo-002", { notas: "ligar para o leiloeiro" });
  assert.deepEqual(await catalogo.obter("demo-002"), { etapa: "interesse", notas: "ligar para o leiloeiro", id: "demo-002" });

  await catalogo.gravar("demo-002", { etapa: "aprovado" });
  assert.deepEqual(await catalogo.obter("demo-002"), { etapa: "aprovado", id: "demo-002" }, "gravar substitui o documento inteiro");

  await catalogo.mesclar("novo", { a: 1 });
  assert.deepEqual(await catalogo.obter("novo"), { a: 1, id: "novo" }, "mesclar cria o documento se não existir");

  assert.deepEqual(await catalogo.remover("demo-001"), { ok: true });
  assert.equal(await catalogo.obter("demo-001"), null);
  assert.deepEqual(await catalogo.remover("nunca-existiu"), { ok: true });

  assert.deepEqual(banco.estado(), { modo: "local", pronto: true, somenteLeitura: false, desatualizado: false, volatil: false });
});

test("local: os dados ficam no armazenamento com as chaves do contrato e voltam na próxima visita", async () => {
  const armazem = armazemFalso();
  const a = bancoLocal(armazem);
  await a.iniciar();
  await a.colecao("buscas").gravar("b1", { nome: "Sítios até 150 km", tipos: ["sitio"] });
  await a.colecao("config").mesclar("app", { tema: "escuro" });
  assert.deepEqual(Object.keys(armazem.despejo()).sort(), ["garimpo:buscas/b1", "garimpo:config/app"]);

  const b = bancoLocal(armazem);
  await b.iniciar();
  assert.deepEqual(await b.colecao("buscas").obter("b1"), { nome: "Sítios até 150 km", tipos: ["sitio"], id: "b1" });
  assert.deepEqual(await b.colecao("config").obter("app"), { tema: "escuro", id: "app" });
  await b.colecao("buscas").remover("b1");
  assert.deepEqual(Object.keys(armazem.despejo()), ["garimpo:config/app"]);
});

test("local: assinar recebe o estado atual e cada mudança; parar encerra", async () => {
  const banco = bancoLocal();
  await banco.iniciar();
  const buscas = banco.colecao("buscas");
  const vistos = [];
  const parar = buscas.assinar((lista, info) => vistos.push([lista.map((b) => b.id), info.sincronizada]));
  await pausa(5);
  assert.deepEqual(vistos, [[[], true]]);
  await buscas.gravar("b1", { nome: "x" });
  await buscas.gravar("b2", { nome: "y" });
  await buscas.remover("b1");
  assert.deepEqual(vistos.slice(1), [[["b1"], true], [["b1", "b2"], true], [["b2"], true]]);
  parar();
  await buscas.gravar("b3", { nome: "z" });
  assert.equal(vistos.length, 4);
});

test("local: recusa ids inválidos, dados que não são objeto e documentos grandes demais", async () => {
  const banco = bancoLocal();
  await banco.iniciar();
  const c = banco.colecao("catalogo");
  for (const id of ["", "com espaço", "a/b", "ç", null, 12]) {
    assert.equal((await c.gravar(id, { a: 1 })).erro.codigo, "id_invalido", String(id));
  }
  for (const dados of [null, "texto", 3, [1, 2]]) {
    assert.equal((await c.gravar("x", dados)).erro.codigo, "dados_invalidos");
  }
  const ciclo = {};
  ciclo.eu = ciclo;
  assert.equal((await c.gravar("x", ciclo)).erro.codigo, "dados_invalidos");
  assert.equal((await c.gravar("x", { texto: "a".repeat(300 * 1024) })).erro.codigo, "documento_grande");
  assert.deepEqual(await c.listar(), []);
  assert.deepEqual(await c.gravar("ok_-.~:@+", { a: 1 }), { ok: true });
});

test("local: armazenamento que falha vira memória desta visita, sem quebrar o app", async () => {
  const quebrado = {
    get length() {
      throw new Error("bloqueado");
    },
    key() {
      throw new Error("bloqueado");
    },
    getItem() {
      throw new Error("bloqueado");
    },
    setItem() {
      throw new Error("bloqueado");
    },
    removeItem() {
      throw new Error("bloqueado");
    },
  };
  for (const armazem of [quebrado, null]) {
    const banco = criarBanco({ esperarDb: false, armazem });
    await banco.iniciar();
    const c = banco.colecao("catalogo");
    assert.deepEqual(await c.gravar("demo-001", { etapa: "interesse" }), { ok: true });
    assert.deepEqual(await c.obter("demo-001"), { etapa: "interesse", id: "demo-001" });
    assert.equal(banco.estado().volatil, true);
    assert.equal(banco.estado().pronto, true);
  }
});

test("antes de iniciar, as escritas são recusadas com erro claro", async () => {
  const banco = bancoLocal();
  assert.equal((await banco.colecao("catalogo").gravar("a", { x: 1 })).erro.codigo, "nao_iniciado");
  assert.equal(banco.estado().pronto, false);
});

/* ------------------------------------------------------------------ banco do artefato */

test("artefato: mostra a cópia local na hora e concilia com a primeira resposta do servidor", async () => {
  const falso = criarDbFalso({ latenciaMs: 20 });
  falso.controle.definir("catalogo/demo-001", { etapa: "analise" });
  falso.controle.definir("catalogo/demo-009", { etapa: "interesse" });
  const armazem = armazemFalso({
    "garimpo:copia:catalogo": JSON.stringify({ v: 1, docs: { "demo-001": { etapa: "interesse" }, "demo-velho": { etapa: "interesse" } } }),
  });
  const banco = bancoArtefato(falso, { armazem, atrasoDb: 20 });
  const estados = [];
  banco.assinarEstado((e) => estados.push(e));
  await banco.iniciar();

  const catalogo = banco.colecao("catalogo");
  assert.deepEqual(catalogo.atual().map((d) => d.id), ["demo-001", "demo-velho"], "cópia local disponível de imediato");
  assert.equal(catalogo.sincronizada(), false);
  assert.deepEqual(banco.estado(), { modo: "artefato", pronto: false, somenteLeitura: false, desatualizado: false, volatil: false });

  const vistos = [];
  catalogo.assinar((lista, info) => vistos.push([lista.map((d) => `${d.id}:${d.etapa}`), info.sincronizada]));
  assert.equal(await catalogo.aguardar(), true);
  await ate(() => banco.estado().pronto);
  assert.deepEqual(catalogo.atual(), [
    { etapa: "analise", id: "demo-001" },
    { etapa: "interesse", id: "demo-009" },
  ]);
  assert.deepEqual(vistos[0], [["demo-001:interesse", "demo-velho:interesse"], false]);
  assert.deepEqual(vistos.at(-1), [["demo-001:analise", "demo-009:interesse"], true]);
  assert.equal(estados.at(-1).pronto, true);

  // Nada foi gravado só por carregar.
  assert.deepEqual(falso.controle.contadores, { leituras: 0, escritas: 0, apagadas: 0, inscricoes: 3 });
  assert.deepEqual(falso.controle.violacoes, []);

  // A cópia local é atualizada para a próxima visita.
  await pausa(350);
  assert.deepEqual(JSON.parse(armazem.getItem("garimpo:copia:catalogo")).docs, {
    "demo-001": { etapa: "analise" },
    "demo-009": { etapa: "interesse" },
  });
  banco.encerrar();
});

test("artefato: só as coleções imediatas são inscritas na partida; as outras, no primeiro uso, uma vez", async () => {
  const falso = criarDbFalso({ latenciaMs: 2 });
  falso.controle.definir("relatorios/2026-12-29", { texto: "relatório" });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  assert.equal(falso.controle.inscricoesAtivas(), 3);

  const relatorios = banco.colecao("relatorios");
  assert.equal(relatorios.sincronizada(), false);
  assert.equal(await relatorios.aguardar(), true);
  assert.deepEqual(await relatorios.listar(), [{ texto: "relatório", id: "2026-12-29" }]);
  banco.colecao("relatorios").atual();
  banco.colecao("relatorios").assinar(() => {});
  await banco.colecao("dd").listar();
  await pausa(20);
  assert.equal(falso.controle.inscricoesAtivas(), 5);
  assert.deepEqual(falso.controle.violacoes, []);
  banco.encerrar();
  assert.equal(falso.controle.inscricoesAtivas(), 0);
});

test("artefato: rajada no mesmo documento vira uma escrita só, e a tela muda na hora", async () => {
  const falso = criarDbFalso({ latenciaMs: 5 });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  const config = banco.colecao("config");

  const promessas = [
    config.mesclar("app", { tema: "escuro" }),
    config.mesclar("app", { ordenacao: "data" }),
    config.mesclar("app", { tema: "claro" }),
  ];
  assert.deepEqual(config.atual(), [{ tema: "claro", ordenacao: "data", id: "app" }], "otimista");
  assert.equal(falso.controle.contadores.escritas, 0, "nada vai ao banco antes da espera de agrupamento");
  assert.deepEqual(await Promise.all(promessas), [{ ok: true }, { ok: true }, { ok: true }]);
  assert.equal(falso.controle.contadores.escritas, 1);
  assert.deepEqual(falso.controle.ler("config/app"), { tema: "claro", ordenacao: "data" });
  assert.deepEqual(falso.controle.violacoes, []);
  banco.encerrar();
});

test("artefato: escritas no mesmo documento nunca se sobrepõem", async () => {
  const falso = criarDbFalso({ latenciaMs: 40 });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  const catalogo = banco.colecao("catalogo");

  const primeira = catalogo.gravar("demo-001", { etapa: "interesse" });
  await pausa(30); // a primeira já está a caminho do banco
  const segunda = catalogo.mesclar("demo-001", { notas: "ver matrícula" });
  const terceira = catalogo.mesclar("demo-001", { etapa: "analise" });
  const outra = catalogo.gravar("demo-002", { etapa: "interesse" });
  assert.deepEqual(await Promise.all([primeira, segunda, terceira, outra]), [{ ok: true }, { ok: true }, { ok: true }, { ok: true }]);
  assert.deepEqual(falso.controle.ler("catalogo/demo-001"), { etapa: "analise", notas: "ver matrícula" });
  assert.equal(falso.controle.contadores.escritas, 3, "duas para demo-001 (a segunda agrupada) e uma para demo-002");
  assert.deepEqual(falso.controle.violacoes, []);
  banco.encerrar();
});

test("artefato: marcar e desmarcar em seguida não gera escrita nenhuma", async () => {
  const falso = criarDbFalso({ latenciaMs: 2 });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  const catalogo = banco.colecao("catalogo");
  const a = catalogo.gravar("demo-001", { etapa: "interesse" });
  const b = catalogo.remover("demo-001");
  assert.deepEqual(catalogo.atual(), []);
  assert.deepEqual(await Promise.all([a, b]), [{ ok: true }, { ok: true }]);
  assert.deepEqual(falso.controle.contadores, { leituras: 0, escritas: 0, apagadas: 0, inscricoes: 3 });
  banco.encerrar();
});

test("artefato: mesclar antes da primeira resposta do servidor não apaga campos que estavam lá", async () => {
  const falso = criarDbFalso({ latenciaMs: 5, atrasoServidorMs: 120 });
  falso.controle.definir("config/app", { visto_ate: "2026-12-20T10:00:00-03:00", tema: "auto" });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  const config = banco.colecao("config");
  const resposta = await config.mesclar("app", { tema: "escuro" });
  assert.deepEqual(resposta, { ok: true });
  assert.deepEqual(falso.controle.ler("config/app"), { visto_ate: "2026-12-20T10:00:00-03:00", tema: "escuro" });
  assert.deepEqual(falso.controle.violacoes, []);
  banco.encerrar();
});

test("artefato: leitura vazia vinda do cache não apaga a cópia local nem libera mesclagens", async () => {
  const falso = criarDbFalso({ latenciaMs: 5, cachePrimeiro: true, atrasoServidorMs: 150 });
  falso.controle.configurar({ leiturasDoCache: true });
  falso.controle.definir("config/app", { visto_ate: "2026-12-20T10:00:00-03:00" });
  falso.controle.definir("catalogo/demo-001", { etapa: "analise" });
  const armazem = armazemFalso({
    "garimpo:copia:catalogo": JSON.stringify({ v: 1, docs: { "demo-001": { etapa: "interesse" } } }),
  });
  const banco = bancoArtefato(falso, { armazem });
  await banco.iniciar();
  const catalogo = banco.colecao("catalogo");
  const config = banco.colecao("config");

  const mescla = config.mesclar("app", { tema: "escuro" });
  await pausa(70); // o cache vazio já chegou; o servidor ainda não
  assert.deepEqual(catalogo.atual(), [{ etapa: "interesse", id: "demo-001" }], "a cópia local continua valendo");
  assert.equal(catalogo.sincronizada(), false);
  assert.equal(banco.estado().pronto, false);
  assert.equal(falso.controle.contadores.escritas, 0, "a mesclagem espera uma base confiável");

  assert.deepEqual(await mescla, { ok: true });
  assert.deepEqual(falso.controle.ler("config/app"), { visto_ate: "2026-12-20T10:00:00-03:00", tema: "escuro" });
  assert.deepEqual(catalogo.atual(), [{ etapa: "analise", id: "demo-001" }]);
  assert.deepEqual(falso.controle.violacoes, []);
  banco.encerrar();
});

test("artefato: mudança feita no servidor chega aos ouvintes", async () => {
  const falso = criarDbFalso({ latenciaMs: 2 });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  const vistos = [];
  banco.colecao("dd_pedidos").assinar((lista) => vistos.push(lista.map((d) => `${d.id}:${d.status}`)));
  await banco.colecao("dd_pedidos").aguardar();
  falso.controle.definir("dd_pedidos/demo-001", { status: "pendente" });
  falso.controle.definir("dd_pedidos/demo-001", { status: "concluida" });
  await ate(() => vistos.at(-1)?.[0] === "demo-001:concluida");
  falso.controle.apagar("dd_pedidos/demo-001");
  await ate(() => vistos.at(-1)?.length === 0);
  assert.deepEqual(falso.controle.violacoes, []);
  banco.encerrar();
});

test("artefato: escrita recusada (invalid_argument) desfaz a mudança e vira somente leitura", async () => {
  const falso = criarDbFalso({ latenciaMs: 2, modo: "somente_leitura" });
  falso.controle.definir("catalogo/demo-001", { etapa: "analise" });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  const catalogo = banco.colecao("catalogo");

  const a = catalogo.gravar("demo-002", { etapa: "interesse" });
  const b = catalogo.remover("demo-001");
  assert.deepEqual(catalogo.atual().map((d) => d.id), ["demo-002"], "otimista");
  const [ra, rb] = await Promise.all([a, b]);
  assert.equal(ra.ok, false);
  assert.equal(ra.erro.codigo, "somente_leitura");
  assert.equal(rb.ok, false);
  assert.deepEqual(catalogo.atual(), [{ etapa: "analise", id: "demo-001" }], "desfeito");
  assert.equal(banco.estado().somenteLeitura, true);

  const antes = falso.controle.contadores.escritas + falso.controle.contadores.apagadas;
  const depois = await catalogo.gravar("demo-003", { etapa: "interesse" });
  assert.equal(depois.erro.codigo, "somente_leitura");
  assert.deepEqual(catalogo.atual(), [{ etapa: "analise", id: "demo-001" }]);
  await pausa(40);
  assert.equal(falso.controle.contadores.escritas + falso.controle.contadores.apagadas, antes, "não tenta gravar de novo");
  banco.encerrar();
});

test("artefato: inscrição revogada mantém a cópia local, marca desatualizado e somente leitura", async () => {
  const falso = criarDbFalso({ latenciaMs: 2, modo: "revogado" });
  const armazem = armazemFalso({
    "garimpo:copia:catalogo": JSON.stringify({ v: 1, docs: { "demo-001": { etapa: "interesse" } } }),
  });
  const banco = bancoArtefato(falso, { armazem });
  await banco.iniciar();
  await ate(() => banco.estado().somenteLeitura);
  assert.deepEqual(banco.estado(), { modo: "artefato", pronto: false, somenteLeitura: true, desatualizado: true, volatil: false });
  assert.deepEqual(banco.colecao("catalogo").atual(), [{ etapa: "interesse", id: "demo-001" }]);
  banco.encerrar();
});

test("artefato: erro passageiro é tentado de novo antes de desistir", async () => {
  const falso = criarDbFalso({ latenciaMs: 2, falhasPassageiras: 2 });
  const banco = bancoArtefato(falso);
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  assert.deepEqual(await banco.colecao("catalogo").gravar("demo-001", { etapa: "interesse" }), { ok: true });
  assert.deepEqual(falso.controle.ler("catalogo/demo-001"), { etapa: "interesse" });
  assert.equal(banco.estado().somenteLeitura, false);

  falso.controle.configurar({ falhasPassageiras: 5 });
  const falhou = await banco.colecao("catalogo").gravar("demo-002", { etapa: "interesse" });
  assert.equal(falhou.ok, false);
  assert.equal(falhou.erro.codigo, "falha_ao_gravar");
  assert.equal(await banco.colecao("catalogo").obter("demo-002"), null, "desfeito");
  assert.equal(banco.estado().somenteLeitura, false, "erro passageiro não tira a permissão de escrita");
  assert.deepEqual(falso.controle.violacoes, []);
  banco.encerrar();
});

test("artefato: sem resposta no prazo, avisa que pode estar desatualizado e segue com a cópia local", async () => {
  const armazem = armazemFalso({
    "garimpo:copia:buscas": JSON.stringify({ v: 1, docs: { b1: { nome: "Sítios" } } }),
  });
  let entregar;
  const falso = criarDbFalso({ latenciaMs: 2 });
  falso.controle.definir("buscas/b1", { nome: "Sítios até 150 km" });
  const banco = criarBanco({
    esperarDb: true,
    obterDb: () => new Promise((resolver) => (entregar = resolver)),
    armazem,
    esperaRajadaMs: 10,
    limiteCargaMs: 40,
  });
  await banco.iniciar();
  assert.equal(banco.estado().desatualizado, false);
  await pausa(70);
  assert.deepEqual(banco.estado(), { modo: "artefato", pronto: false, somenteLeitura: false, desatualizado: true, volatil: false });
  assert.deepEqual(banco.colecao("buscas").atual(), [{ nome: "Sítios", id: "b1" }]);

  // Escrita feita durante a espera aparece na hora e é enviada quando o banco chega.
  const escrita = banco.colecao("catalogo").gravar("demo-001", { etapa: "interesse" });
  assert.deepEqual(banco.colecao("catalogo").atual(), [{ etapa: "interesse", id: "demo-001" }]);
  entregar(falso.db);
  assert.deepEqual(await escrita, { ok: true });
  await ate(() => banco.estado().pronto);
  assert.equal(banco.estado().desatualizado, false);
  assert.deepEqual(banco.colecao("buscas").atual(), [{ nome: "Sítios até 150 km", id: "b1" }]);
  assert.deepEqual(falso.controle.ler("catalogo/demo-001"), { etapa: "interesse" });
  banco.encerrar();
});

test("artefato sem banco (use devolve null): passa a usar o banco local, com o que já foi feito", async () => {
  const armazem = armazemFalso({ "garimpo:catalogo/demo-005": JSON.stringify({ etapa: "aprovado" }) });
  const banco = criarBanco({ esperarDb: true, obterDb: () => pausa(20).then(() => null), armazem, esperaRajadaMs: 10 });
  await banco.iniciar();
  assert.equal(banco.estado().modo, "artefato");
  const escrita = banco.colecao("catalogo").gravar("demo-001", { etapa: "interesse" });
  assert.deepEqual(await escrita, { ok: true });
  assert.deepEqual(banco.estado(), { modo: "local", pronto: true, somenteLeitura: false, desatualizado: false, volatil: false });
  assert.deepEqual(banco.colecao("catalogo").atual().map((d) => d.id), ["demo-001", "demo-005"]);
  assert.ok(armazem.getItem("garimpo:catalogo/demo-001"));
  assert.equal(await banco.colecao("catalogo").aguardar(), true);
  banco.encerrar();
});

test("descarregarTudo envia na hora o que esperava o agrupamento", async () => {
  const falso = criarDbFalso({ latenciaMs: 2 });
  const banco = criarBanco({ esperarDb: true, obterDb: async () => falso.db, armazem: armazemFalso(), esperaRajadaMs: 5000 });
  await banco.iniciar();
  await ate(() => banco.estado().pronto);
  const escrita = banco.colecao("catalogo").gravar("demo-001", { etapa: "interesse" });
  await pausa(20);
  assert.equal(falso.controle.contadores.escritas, 0);
  banco.descarregarTudo();
  assert.deepEqual(await escrita, { ok: true });
  assert.equal(falso.controle.contadores.escritas, 1);
  banco.encerrar();
});
