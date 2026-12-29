/**
 * Armazenamento do estado privado do app (contrato de dados, seção 3).
 *
 * Uma única API assíncrona de documentos por chave, com dois fundos escolhidos na partida:
 * - banco do artefato (`claude.use("db")`), quando o app roda como artefato;
 * - banco local (localStorage, com memória como reserva quando o armazenamento falha), fora dele.
 *
 * Regras do banco do artefato seguidas aqui:
 * - uma escrita por vez por documento (fila por documento) e rajadas agrupadas (espera curta antes de gravar);
 * - uma inscrição por coleção, feita uma vez; nenhuma escrita acontece dentro do retorno de uma inscrição;
 * - nada é gravado ao carregar; leitura vazia vinda do cache não é tratada como "não há nada";
 * - o carregamento tem limite: passado o prazo, o estado vira "desatualizado" e o app segue funcionando;
 * - `invalid_argument`, `revoked` e `not_granted` em escrita viram modo somente leitura nesta visita;
 * - `update()` nunca é usado: mesclar lê a base conhecida e grava o documento inteiro.
 *
 * Enquanto o banco do artefato não responde, o app mostra a última cópia local e concilia quando chega
 * a primeira resposta do servidor. As escritas são otimistas: aparecem na hora e são desfeitas se falharem.
 */
import { ambiente, usar } from "./plataforma.js";

export const COLECOES = ["buscas", "catalogo", "dd_pedidos", "dd", "relatorios", "config"];

/** Coleções inscritas logo na partida; as demais só quando alguma tela as usa pela primeira vez. */
const IMEDIATAS = ["buscas", "catalogo", "config"];

const PREFIXO_LOCAL = "garimpo:";
const PREFIXO_COPIA = "garimpo:copia:";
const LIMITE_DOCUMENTO_BYTES = 256 * 1024;
const RE_ID = /^[A-Za-z0-9_\-.~:@+]{1,200}$/;
const CODIGOS_SEM_ESCRITA = new Set(["invalid_argument", "revoked", "not_granted", "permission_denied"]);

/* ------------------------------------------------------------------ utilidades */

/** JSON com chaves ordenadas, para comparar conteúdo sem depender da ordem dos campos. */
function estavel(v) {
  if (v === null || typeof v !== "object") return JSON.stringify(v) ?? "null";
  if (Array.isArray(v)) return "[" + v.map(estavel).join(",") + "]";
  return (
    "{" +
    Object.keys(v)
      .sort()
      .map((k) => JSON.stringify(k) + ":" + estavel(v[k]))
      .join(",") +
    "}"
  );
}

function iguais(a, b) {
  if (a === b) return true;
  if (a === undefined || b === undefined) return false;
  return estavel(a) === estavel(b);
}

/** Cópia em JSON puro de um objeto simples; null se não for um objeto serializável. */
function copiaJson(dados) {
  if (dados === null || typeof dados !== "object" || Array.isArray(dados)) return null;
  try {
    const copia = JSON.parse(JSON.stringify(dados));
    return copia !== null && typeof copia === "object" && !Array.isArray(copia) ? copia : null;
  } catch {
    return null;
  }
}

function tamanhoEmBytes(dados) {
  const texto = JSON.stringify(dados);
  return typeof TextEncoder !== "undefined" ? new TextEncoder().encode(texto).length : texto.length;
}

function falha(codigo, mensagem) {
  return { ok: false, erro: { codigo, mensagem } };
}

function codigoDe(erro) {
  return erro && typeof erro.code === "string" ? erro.code : "desconhecido";
}

function mensagemDe(erro) {
  return erro && typeof erro.message === "string" ? erro.message : String(erro ?? "erro desconhecido");
}

/** Aplica uma operação pendente sobre o valor conhecido (undefined = documento não existe). */
function aplicar(valor, op) {
  if (op.tipo === "gravar") return op.dados;
  if (op.tipo === "mesclar") return { ...(valor ?? {}), ...op.parcial };
  return undefined;
}

/** Junta a operação nova à que já esperava para o mesmo documento (rajada). */
function compor(anterior, nova) {
  if (!anterior || nova.tipo !== "mesclar") return nova;
  if (anterior.tipo === "gravar") return { tipo: "gravar", dados: { ...anterior.dados, ...nova.parcial } };
  if (anterior.tipo === "mesclar") return { tipo: "mesclar", parcial: { ...anterior.parcial, ...nova.parcial } };
  return { tipo: "gravar", dados: { ...nova.parcial } };
}

/**
 * Envolve um Storage (localStorage) tolerando ausência e exceções. Quando o armazenamento não funciona,
 * tudo fica só na memória desta visita.
 */
function criarGuarda(armazem) {
  let persistente = false;
  if (armazem) {
    try {
      const sonda = PREFIXO_LOCAL + "sonda";
      armazem.setItem(sonda, "1");
      armazem.removeItem(sonda);
      persistente = true;
    } catch {
      persistente = false;
    }
  }
  return {
    persistente: () => persistente,
    ler(chave) {
      if (!persistente) return null;
      try {
        return armazem.getItem(chave);
      } catch {
        return null;
      }
    },
    gravar(chave, texto) {
      if (!persistente) return false;
      try {
        armazem.setItem(chave, texto);
        return true;
      } catch {
        persistente = false;
        return false;
      }
    },
    remover(chave) {
      if (!persistente) return false;
      try {
        armazem.removeItem(chave);
        return true;
      } catch {
        return false;
      }
    },
    chaves(prefixo) {
      if (!persistente) return [];
      try {
        const saida = [];
        for (let i = 0; i < armazem.length; i++) {
          const chave = armazem.key(i);
          if (typeof chave === "string" && chave.startsWith(prefixo)) saida.push(chave);
        }
        return saida;
      } catch {
        return [];
      }
    },
  };
}

function lerJson(texto) {
  if (typeof texto !== "string") return undefined;
  try {
    return JSON.parse(texto);
  } catch {
    return undefined;
  }
}

/* ------------------------------------------------------------------ banco */

/**
 * Cria um banco. O app usa o banco único deste módulo (iniciar, colecao, estadoDoBanco); esta função
 * existe para os testes poderem injetar um banco falso, um armazenamento e prazos curtos.
 *
 * @param {object} [opcoes]
 * @param {boolean} [opcoes.esperarDb] true quando o app roda como artefato (padrão: detecta sozinho)
 * @param {() => Promise<any>} [opcoes.obterDb] devolve o banco do artefato ou null
 * @param {Storage | null} [opcoes.armazem] localStorage ou equivalente
 * @param {number} [opcoes.esperaRajadaMs] espera para agrupar escritas do mesmo documento (padrão 400)
 * @param {number} [opcoes.limiteCargaMs] prazo para a primeira resposta do servidor (padrão 10000)
 * @param {number[]} [opcoes.novasTentativasMs] esperas entre tentativas após erro passageiro
 */
export function criarBanco(opcoes = {}) {
  const esperarDb = opcoes.esperarDb ?? ambiente() === "artefato";
  const obterDb = opcoes.obterDb ?? (() => usar("db", { limiteMs: 0 }));
  const esperaRajadaMs = opcoes.esperaRajadaMs ?? 400;
  const limiteCargaMs = opcoes.limiteCargaMs ?? 10000;
  const novasTentativasMs = opcoes.novasTentativasMs ?? [800, 2500];
  let armazemPadrao = null;
  if (!("armazem" in opcoes)) {
    try {
      armazemPadrao = typeof window !== "undefined" ? window.localStorage : null;
    } catch {
      armazemPadrao = null;
    }
  }
  const guarda = criarGuarda("armazem" in opcoes ? opcoes.armazem : armazemPadrao);

  /** @type {"artefato" | "local"} */
  let modo = esperarDb ? "artefato" : "local";
  let db = null;
  let iniciado = false;
  let somenteLeitura = false;
  let prazoVencido = false;
  let erroDeInscricao = false;
  let relogioDeCarga = null;
  const ouvintesDeEstado = new Set();
  let ultimoEstado = "";

  const colecoes = new Map();
  for (const nome of COLECOES) {
    colecoes.set(nome, {
      nome,
      base: new Map(), // último conteúdo confirmado (servidor, ou cópia local enquanto ele não responde)
      docs: new Map(), // o que as telas veem: base + escrita em andamento + escrita pendente
      pendentes: new Map(), // id -> {op, espera: [resolver], relogio}
      emVoo: new Map(), // id -> {op, espera}
      ouvintes: new Set(),
      solicitada: IMEDIATAS.includes(nome),
      inscrita: false,
      sincronizada: false,
      parar: null,
      aguardando: [],
      relogioDaCopia: null,
      lista: null,
    });
  }

  function estado() {
    const imediatasProntas = IMEDIATAS.every((nome) => colecoes.get(nome).sincronizada);
    const pronto = iniciado && (modo === "local" || imediatasProntas);
    return {
      modo,
      pronto,
      somenteLeitura,
      desatualizado: modo === "artefato" && !pronto ? prazoVencido || erroDeInscricao : erroDeInscricao,
      volatil: !guarda.persistente(),
    };
  }

  function avisarEstado() {
    const atual = estado();
    const texto = JSON.stringify(atual);
    if (texto === ultimoEstado) return;
    ultimoEstado = texto;
    for (const fn of [...ouvintesDeEstado]) {
      try {
        fn(atual);
      } catch {
        /* um ouvinte com erro não derruba os outros */
      }
    }
  }

  function listaDe(c) {
    if (!c.lista) {
      c.lista = [...c.docs.entries()]
        .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
        .map(([id, dados]) => ({ ...dados, id }));
    }
    return c.lista;
  }

  function notificar(c) {
    c.lista = null;
    if (c.ouvintes.size === 0) return;
    const lista = listaDe(c);
    const info = { sincronizada: modo === "local" || c.sincronizada };
    for (const fn of [...c.ouvintes]) {
      try {
        fn(lista, info);
      } catch {
        /* um ouvinte com erro não derruba os outros */
      }
    }
  }

  /** Recalcula o documento visível. Devolve true se mudou. */
  function recalcular(c, id) {
    let valor = c.base.get(id);
    const emVoo = c.emVoo.get(id);
    if (emVoo) valor = aplicar(valor, emVoo.op);
    const pendente = c.pendentes.get(id);
    if (pendente) valor = aplicar(valor, pendente.op);
    const antes = c.docs.get(id);
    if (valor === undefined) c.docs.delete(id);
    else c.docs.set(id, valor);
    return !iguais(antes, valor);
  }

  /* ---------------------------------------------------------------- fundo local */

  function chaveLocal(c, id) {
    return `${PREFIXO_LOCAL}${c.nome}/${id}`;
  }

  function carregarLocal(c) {
    c.base = new Map();
    const prefixo = `${PREFIXO_LOCAL}${c.nome}/`;
    for (const chave of guarda.chaves(prefixo)) {
      const id = chave.slice(prefixo.length);
      const dados = lerJson(guarda.ler(chave));
      if (RE_ID.test(id) && dados && typeof dados === "object" && !Array.isArray(dados)) c.base.set(id, dados);
    }
    c.docs = new Map(c.base);
    c.lista = null;
  }

  function escreverLocal(c, id, op) {
    const valor = aplicar(c.base.get(id), op);
    if (valor === undefined) {
      c.base.delete(id);
      c.docs.delete(id);
      guarda.remover(chaveLocal(c, id));
    } else {
      c.base.set(id, valor);
      c.docs.set(id, valor);
      guarda.gravar(chaveLocal(c, id), JSON.stringify(valor));
    }
    notificar(c);
    avisarEstado();
    return { ok: true };
  }

  function aoMudarOutraAba(evento) {
    if (modo !== "local" || typeof evento.key !== "string" || !evento.key.startsWith(PREFIXO_LOCAL)) return;
    const resto = evento.key.slice(PREFIXO_LOCAL.length);
    const barra = resto.indexOf("/");
    if (barra < 0) return;
    const c = colecoes.get(resto.slice(0, barra));
    const id = resto.slice(barra + 1);
    if (!c || !RE_ID.test(id)) return;
    const dados = lerJson(evento.newValue);
    if (dados && typeof dados === "object" && !Array.isArray(dados)) {
      c.base.set(id, dados);
      c.docs.set(id, dados);
    } else {
      c.base.delete(id);
      c.docs.delete(id);
    }
    notificar(c);
  }

  /* ---------------------------------------------------------------- cópia local do artefato */

  function carregarCopia(c) {
    c.base = new Map();
    const copia = lerJson(guarda.ler(PREFIXO_COPIA + c.nome));
    const docs = copia && typeof copia === "object" && copia.docs && typeof copia.docs === "object" ? copia.docs : {};
    for (const [id, dados] of Object.entries(docs)) {
      if (RE_ID.test(id) && dados && typeof dados === "object" && !Array.isArray(dados)) c.base.set(id, dados);
    }
    c.docs = new Map(c.base);
    c.lista = null;
  }

  function agendarCopia(c) {
    if (c.relogioDaCopia !== null) return;
    c.relogioDaCopia = setTimeout(() => {
      c.relogioDaCopia = null;
      guarda.gravar(PREFIXO_COPIA + c.nome, JSON.stringify({ v: 1, docs: Object.fromEntries(c.base) }));
      avisarEstado();
    }, 300);
  }

  /* ---------------------------------------------------------------- fundo do artefato */

  function inscrever(c) {
    if (!db || c.inscrita || !c.solicitada) return;
    c.inscrita = true;
    try {
      c.parar = db.collection(c.nome).onSnapshot(
        (resultado) => aoReceber(c, resultado),
        (erro) => aoFalharInscricao(c, erro),
      );
    } catch (erro) {
      aoFalharInscricao(c, erro);
    }
  }

  function aoReceber(c, resultado) {
    const documentos = Array.isArray(resultado?.docs) ? resultado.docs : [];
    const doCache = resultado?.metadata?.fromCache === true;
    const afetados = new Set([...c.base.keys(), ...c.pendentes.keys(), ...c.emVoo.keys()]);
    let ficouSincronizada = false;

    if (doCache && !c.sincronizada) {
      // Resposta do cache antes do servidor: aproveita o que veio, mas a ausência de um documento
      // (ou a lista vazia) ainda não prova nada. Nada é removido aqui.
      for (const d of documentos) {
        const dados = copiaJson(typeof d.data === "function" ? d.data() : null);
        if (dados && typeof d.id === "string") {
          c.base.set(d.id, dados);
          afetados.add(d.id);
        }
      }
    } else {
      const nova = new Map();
      for (const d of documentos) {
        const dados = copiaJson(typeof d.data === "function" ? d.data() : null);
        if (dados && typeof d.id === "string") {
          nova.set(d.id, dados);
          afetados.add(d.id);
        }
      }
      c.base = nova;
      ficouSincronizada = !c.sincronizada;
      c.sincronizada = true;
      agendarCopia(c);
      if (ficouSincronizada) {
        for (const resolver of c.aguardando.splice(0)) resolver(true);
        // Escritas que esperavam a primeira resposta do servidor podem seguir.
        for (const id of [...c.pendentes.keys()]) agendar(c, id, 0);
      }
    }

    let mudou = false;
    for (const id of afetados) if (recalcular(c, id)) mudou = true;
    // Também avisa quando nada mudou mas a coleção acabou de ser confirmada pelo servidor.
    if (mudou || ficouSincronizada) notificar(c);
    if (IMEDIATAS.every((nome) => colecoes.get(nome).sincronizada) && relogioDeCarga !== null) {
      clearTimeout(relogioDeCarga);
      relogioDeCarga = null;
      prazoVencido = false;
    }
    avisarEstado();
  }

  function aoFalharInscricao(c, erro) {
    erroDeInscricao = true;
    if (CODIGOS_SEM_ESCRITA.has(codigoDe(erro))) entrarEmSomenteLeitura();
    avisarEstado();
  }

  function entrarEmSomenteLeitura() {
    if (somenteLeitura) return;
    somenteLeitura = true;
    const resposta = falha("somente_leitura", "Sem permissão para gravar nesta visita.");
    for (const c of colecoes.values()) {
      const ids = [...c.pendentes.keys()];
      for (const id of ids) {
        const registro = c.pendentes.get(id);
        if (registro.relogio !== null) clearTimeout(registro.relogio);
        c.pendentes.delete(id);
        for (const resolver of registro.espera) resolver(resposta);
      }
      let mudou = false;
      for (const id of ids) if (recalcular(c, id)) mudou = true;
      if (mudou) notificar(c);
    }
    avisarEstado();
  }

  function agendar(c, id, espera = esperaRajadaMs) {
    const registro = c.pendentes.get(id);
    if (!registro) return;
    if (registro.relogio !== null) clearTimeout(registro.relogio);
    registro.relogio = setTimeout(() => {
      registro.relogio = null;
      descarregar(c, id);
    }, espera);
  }

  /** Envia a escrita pendente do documento, se o banco estiver conectado e não houver outra em andamento. */
  function descarregar(c, id) {
    const registro = c.pendentes.get(id);
    if (!registro || !db || c.emVoo.has(id)) return;
    if (registro.relogio !== null) {
      clearTimeout(registro.relogio);
      registro.relogio = null;
    }
    c.pendentes.delete(id);
    c.emVoo.set(id, registro);
    executar(c, id, registro).then((resposta) => {
      c.emVoo.delete(id);
      const repor = resposta && resposta.aguardarSincronia === true;
      if (repor) {
        // Mesclagem sem base confiável: volta a esperar a primeira resposta do servidor.
        const posterior = c.pendentes.get(id);
        if (posterior) {
          posterior.op = compor(registro.op, posterior.op);
          posterior.espera.unshift(...registro.espera);
        } else {
          c.pendentes.set(id, { op: registro.op, espera: registro.espera, relogio: null });
        }
      } else {
        for (const resolver of registro.espera) resolver(resposta);
      }
      if (recalcular(c, id)) notificar(c);
      if (!repor && c.pendentes.has(id)) agendar(c, id, 0);
      if (!resposta.ok && CODIGOS_SEM_ESCRITA.has(resposta.erro?.codigoOriginal)) entrarEmSomenteLeitura();
      avisarEstado();
    });
  }

  async function executar(c, id, registro) {
    const op = registro.op;
    let tentativa = 0;
    for (;;) {
      try {
        const ref = db.doc(`${c.nome}/${id}`);
        if (op.tipo === "remover") {
          if (c.sincronizada && !c.base.has(id)) return { ok: true };
          await ref.delete();
          c.base.delete(id);
        } else {
          let dados = op.dados;
          if (op.tipo === "mesclar") {
            let base = c.base.get(id);
            if (!c.sincronizada) {
              const lido = await ref.get();
              if (lido?.metadata?.fromCache === true) return { ok: false, aguardarSincronia: true };
              base = lido && lido.exists ? copiaJson(lido.data()) ?? undefined : undefined;
            }
            dados = { ...(base ?? {}), ...op.parcial };
          }
          if (c.sincronizada && iguais(c.base.get(id), dados)) return { ok: true };
          await ref.set(dados);
          c.base.set(id, dados);
        }
        agendarCopia(c);
        return { ok: true };
      } catch (erro) {
        const codigo = codigoDe(erro);
        const semEscrita = CODIGOS_SEM_ESCRITA.has(codigo);
        if (!semEscrita && tentativa < novasTentativasMs.length) {
          await new Promise((resolver) => setTimeout(resolver, novasTentativasMs[tentativa]));
          tentativa++;
          continue;
        }
        const resposta = falha(semEscrita ? "somente_leitura" : "falha_ao_gravar", mensagemDe(erro));
        resposta.erro.codigoOriginal = codigo;
        return resposta;
      }
    }
  }

  function conectar(banco) {
    db = banco;
    for (const c of colecoes.values()) {
      inscrever(c);
      for (const id of [...c.pendentes.keys()]) agendar(c, id, 0);
    }
    avisarEstado();
  }

  function virarLocal() {
    modo = "local";
    if (relogioDeCarga !== null) {
      clearTimeout(relogioDeCarga);
      relogioDeCarga = null;
    }
    prazoVencido = false;
    for (const c of colecoes.values()) {
      const pendentes = [...c.pendentes.entries()];
      c.pendentes.clear();
      carregarLocal(c);
      for (const [id, registro] of pendentes) {
        if (registro.relogio !== null) clearTimeout(registro.relogio);
        const resposta = escreverLocal(c, id, registro.op);
        for (const resolver of registro.espera) resolver(resposta);
      }
      for (const resolver of c.aguardando.splice(0)) resolver(true);
      notificar(c);
    }
    avisarEstado();
  }

  /* ---------------------------------------------------------------- escrita (comum) */

  function escrever(c, id, op) {
    if (!iniciado) return Promise.resolve(falha("nao_iniciado", "O armazenamento ainda não foi iniciado."));
    if (typeof id !== "string" || !RE_ID.test(id)) {
      return Promise.resolve(falha("id_invalido", "Identificador de documento inválido."));
    }
    if (op.tipo !== "remover") {
      const campo = op.tipo === "gravar" ? "dados" : "parcial";
      const copia = copiaJson(op[campo]);
      if (!copia) return Promise.resolve(falha("dados_invalidos", "O documento precisa ser um objeto JSON."));
      op = { tipo: op.tipo, [campo]: copia };
      const previsto = aplicar(c.docs.get(id), op);
      if (tamanhoEmBytes(previsto) > LIMITE_DOCUMENTO_BYTES) {
        return Promise.resolve(falha("documento_grande", "O documento passa de 256 KiB."));
      }
    }
    c.solicitada = true;

    if (modo === "local") return Promise.resolve(escreverLocal(c, id, op));

    if (somenteLeitura) {
      return Promise.resolve(falha("somente_leitura", "Sem permissão para gravar nesta visita."));
    }

    inscrever(c);
    let registro = c.pendentes.get(id);
    if (!registro) {
      registro = { op: null, espera: [], relogio: null };
      c.pendentes.set(id, registro);
    }
    registro.op = compor(registro.op, op);
    const promessa = new Promise((resolver) => registro.espera.push(resolver));
    if (recalcular(c, id)) notificar(c);
    agendar(c, id);
    return promessa;
  }

  /* ---------------------------------------------------------------- API pública */

  function iniciar() {
    if (iniciado) return Promise.resolve();
    iniciado = true;
    if (modo === "local") {
      for (const c of colecoes.values()) carregarLocal(c);
      if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
        window.addEventListener("storage", aoMudarOutraAba);
      }
      avisarEstado();
      return Promise.resolve();
    }

    for (const c of colecoes.values()) carregarCopia(c);
    relogioDeCarga = setTimeout(() => {
      relogioDeCarga = null;
      prazoVencido = true;
      avisarEstado();
    }, limiteCargaMs);
    Promise.resolve()
      .then(obterDb)
      .then(
        (banco) => (banco ? conectar(banco) : virarLocal()),
        () => virarLocal(),
      );
    avisarEstado();
    return Promise.resolve();
  }

  function colecao(nome) {
    const c = colecoes.get(nome);
    if (!c) throw new Error(`Coleção desconhecida: ${nome}`);
    const tocar = () => {
      if (!c.solicitada) {
        c.solicitada = true;
        inscrever(c);
      }
    };
    return {
      nome,
      /** Lista atual (id + dados), em ordem de id. Síncrona: útil para o primeiro desenho da tela. */
      atual() {
        tocar();
        return listaDe(c);
      },
      /** @returns {Promise<Array<{id: string}>>} */
      listar() {
        tocar();
        return Promise.resolve(listaDe(c));
      },
      /** @returns {Promise<({id: string} & object) | null>} */
      obter(id) {
        tocar();
        const dados = c.docs.get(id);
        return Promise.resolve(dados === undefined ? null : { ...dados, id });
      },
      /** Substitui o documento inteiro. @returns {Promise<{ok: boolean, erro?: {codigo: string, mensagem: string}}>} */
      gravar(id, dados) {
        return escrever(c, id, { tipo: "gravar", dados });
      },
      /** Mescla campos de primeiro nível (cria o documento se não existir). */
      mesclar(id, parcial) {
        return escrever(c, id, { tipo: "mesclar", parcial });
      },
      remover(id) {
        return escrever(c, id, { tipo: "remover" });
      },
      /**
       * Avisa a cada mudança da coleção. A função recebe (lista, {sincronizada}) e é chamada uma
       * primeira vez logo em seguida, com o estado atual.
       * @returns {() => void} função para parar de ouvir
       */
      assinar(fn) {
        tocar();
        c.ouvintes.add(fn);
        let ativo = true;
        Promise.resolve().then(() => {
          if (!ativo) return;
          try {
            fn(listaDe(c), { sincronizada: modo === "local" || c.sincronizada });
          } catch {
            /* erro do ouvinte não interrompe o banco */
          }
        });
        return () => {
          ativo = false;
          c.ouvintes.delete(fn);
        };
      },
      /** true quando a lista já reflete o servidor (ou quando o banco é local). */
      sincronizada() {
        return modo === "local" || c.sincronizada;
      },
      /** Espera a primeira resposta do servidor. Resolve false se o prazo vencer antes. */
      aguardar(limiteMs = limiteCargaMs) {
        tocar();
        if (modo === "local" || c.sincronizada) return Promise.resolve(true);
        return new Promise((resolver) => {
          const relogio = setTimeout(() => {
            const i = c.aguardando.indexOf(feito);
            if (i >= 0) c.aguardando.splice(i, 1);
            resolver(false);
          }, limiteMs);
          const feito = (valor) => {
            clearTimeout(relogio);
            resolver(valor);
          };
          c.aguardando.push(feito);
        });
      },
    };
  }

  /** Envia agora tudo o que estava esperando (use ao esconder a página). */
  function descarregarTudo() {
    for (const c of colecoes.values()) {
      for (const id of [...c.pendentes.keys()]) descarregar(c, id);
    }
  }

  function assinarEstado(fn) {
    ouvintesDeEstado.add(fn);
    return () => ouvintesDeEstado.delete(fn);
  }

  function encerrar() {
    if (relogioDeCarga !== null) clearTimeout(relogioDeCarga);
    relogioDeCarga = null;
    for (const c of colecoes.values()) {
      if (typeof c.parar === "function") {
        try {
          c.parar();
        } catch {
          /* inscrição já encerrada */
        }
      }
      c.parar = null;
      if (c.relogioDaCopia !== null) clearTimeout(c.relogioDaCopia);
      c.relogioDaCopia = null;
      for (const registro of c.pendentes.values()) if (registro.relogio !== null) clearTimeout(registro.relogio);
      c.ouvintes.clear();
    }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("storage", aoMudarOutraAba);
    }
    ouvintesDeEstado.clear();
  }

  return { iniciar, colecao, estado, assinarEstado, descarregarTudo, encerrar };
}

/* ------------------------------------------------------------------ banco único do app */

let bancoDoApp = null;

function banco() {
  if (!bancoDoApp) bancoDoApp = criarBanco();
  return bancoDoApp;
}

/**
 * Escolhe o fundo (artefato ou local), carrega a cópia local e começa a conectar. Não espera o
 * servidor: resolve assim que a cópia local está disponível para o primeiro desenho.
 * @returns {Promise<void>}
 */
export function iniciar() {
  return banco().iniciar();
}

/**
 * @param {"buscas" | "catalogo" | "dd_pedidos" | "dd" | "relatorios" | "config"} nome
 * @returns {ReturnType<ReturnType<typeof criarBanco>["colecao"]>}
 */
export function colecao(nome) {
  return banco().colecao(nome);
}

/**
 * @returns {{modo: "artefato" | "local", pronto: boolean, somenteLeitura: boolean,
 *            desatualizado: boolean, volatil: boolean}}
 */
export function estadoDoBanco() {
  return banco().estado();
}

/**
 * Avisa quando o estado do banco muda (pronto, somente leitura, desatualizado).
 * @param {(estado: ReturnType<typeof estadoDoBanco>) => void} fn
 * @returns {() => void}
 */
export function assinarEstadoDoBanco(fn) {
  return banco().assinarEstado(fn);
}

/** Envia agora as escritas que esperavam o agrupamento (use ao esconder a página). */
export function descarregarEscritas() {
  banco().descarregarTudo();
}
