/*
 * Claude falso para testes: imita o `window.claude` que a plataforma de artefatos entrega à página.
 *
 * É um script clássico (sem import/export) para poder ser carregado antes do app por
 * app/tests/artefato.html. Em Node, `await import("./claude-falso.js")` deixa a fábrica em
 * `globalThis.GarimpoFalso`.
 *
 * No navegador ele só se instala quando o endereço tem ?falso=1. Parâmetros aceitos:
 *   falso=1            ativa
 *   db=normal          banco funcionando (padrão)
 *   db=nulo            use("db") resolve null (sem banco)
 *   db=mudo            use("db") nunca resolve
 *   db=somente_leitura escritas rejeitam com invalid_argument
 *   db=revogado        inscrições e escritas falham com revoked
 *   atraso=<ms>        demora de use("db") (padrão 30)
 *   latencia=<ms>      demora de cada operação do banco (padrão 15)
 *   cache=1            cada inscrição entrega primeiro uma leitura vazia vinda do cache
 *   servidor=<ms>      demora da primeira resposta do servidor nas inscrições (padrão igual à latência)
 *   tema=dark|light    põe data-theme na raiz, como faz o hospedeiro
 *   mcp=nulo|falha     use("mcp") resolve null, ou callTool rejeita
 *   downloads=nulo|recusa  use("downloads") resolve null, ou save rejeita
 *   quente=dados       expõe hot.data em vez de hot.ready
 *
 * Controles para os testes em `window.__falso`:
 *   violacoes          lista de usos proibidos do banco (deve terminar vazia)
 *   contadores         {leituras, escritas, apagadas, inscricoes}
 *   chamadasMcp        chamadas registradas de callTool
 *   downloads          arquivos salvos por use("downloads").save: [{filename, data}]
 *   ler(caminho), definir(caminho, dados), apagar(caminho), limpar(), documentos()
 *   modo(nome)         troca o modo do banco durante o teste
 *   simularNovaVersao() tira o instantâneo registrado em hot.snapshot e recarrega a página
 *
 * O "servidor" falso guarda os documentos em sessionStorage para sobreviver a um recarregamento.
 */
(function (global) {
  "use strict";

  var RE_SEGMENTO = /^[A-Za-z0-9_\-.~:@+]+$/;
  var LIMITE_DOCUMENTO = 256 * 1024;
  var LIMITE_INSCRICOES = 64;

  function erro(code, message) {
    return { code: code, message: message };
  }

  function congelar(v) {
    if (v && typeof v === "object") {
      Object.keys(v).forEach(function (k) {
        congelar(v[k]);
      });
      Object.freeze(v);
    }
    return v;
  }

  function copiar(v) {
    return JSON.parse(JSON.stringify(v));
  }

  function objetoSimples(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function temIndefinido(v) {
    if (v === undefined || typeof v === "function" || typeof v === "symbol") return true;
    if (typeof v === "number" && !isFinite(v)) return true;
    if (v && typeof v === "object") {
      var chaves = Object.keys(v);
      for (var i = 0; i < chaves.length; i++) if (temIndefinido(v[chaves[i]])) return true;
    }
    return false;
  }

  function campo(dados, caminho) {
    var partes = String(caminho).split(".");
    var atual = dados;
    for (var i = 0; i < partes.length; i++) {
      if (atual === null || typeof atual !== "object") return undefined;
      atual = atual[partes[i]];
    }
    return atual;
  }

  function comparar(a, b) {
    if (a === b) return 0;
    if (a === undefined || a === null) return -1;
    if (b === undefined || b === null) return 1;
    return a < b ? -1 : a > b ? 1 : 0;
  }

  /**
   * Banco falso no estilo Firestore.
   * @param {{latenciaMs?: number, modo?: string, cachePrimeiro?: boolean, atrasoServidorMs?: number,
   *          falhasPassageiras?: number, persistencia?: {ler: Function, gravar: Function}}} [opcoes]
   */
  function criarDbFalso(opcoes) {
    opcoes = opcoes || {};
    var cfg = {
      latenciaMs: typeof opcoes.latenciaMs === "number" ? opcoes.latenciaMs : 5,
      modo: opcoes.modo || "normal",
      cachePrimeiro: opcoes.cachePrimeiro === true,
      atrasoServidorMs: typeof opcoes.atrasoServidorMs === "number" ? opcoes.atrasoServidorMs : null,
      falhasPassageiras: opcoes.falhasPassageiras || 0,
      leiturasDoCache: opcoes.leiturasDoCache === true,
    };
    var persistencia = opcoes.persistencia || null;
    var docs = new Map();
    var ouvintes = new Set();
    var violacoes = [];
    var contadores = { leituras: 0, escritas: 0, apagadas: 0, inscricoes: 0 };
    var escritasEmCurso = new Map();
    var emRetorno = 0;

    if (persistencia) {
      try {
        var salvo = persistencia.ler();
        if (salvo) {
          Object.keys(salvo).forEach(function (caminho) {
            docs.set(caminho, salvo[caminho]);
          });
        }
      } catch (e) {
        /* sem dados salvos */
      }
    }

    function persistir() {
      if (!persistencia) return;
      try {
        var tudo = {};
        docs.forEach(function (dados, caminho) {
          tudo[caminho] = dados;
        });
        persistencia.gravar(tudo);
      } catch (e) {
        /* armazenamento indisponível: segue só na memória */
      }
    }

    function esperar(ms) {
      return new Promise(function (resolver) {
        setTimeout(resolver, ms);
      });
    }

    function segmentos(caminho) {
      if (typeof caminho !== "string" || !caminho) throw erro("invalid_argument", "caminho vazio");
      var partes = caminho.split("/");
      for (var i = 0; i < partes.length; i++) {
        if (!RE_SEGMENTO.test(partes[i])) throw erro("invalid_argument", "segmento inválido: " + partes[i]);
      }
      return partes;
    }

    function instantaneoDoc(caminho, doCache) {
      var partes = caminho.split("/");
      var dados = docs.get(caminho);
      var existe = dados !== undefined;
      var congelado = existe ? congelar(copiar(dados)) : undefined;
      return {
        id: partes[partes.length - 1],
        exists: existe,
        data: function () {
          return congelado;
        },
        metadata: { fromCache: doCache === true, hasPendingWrites: false },
      };
    }

    function documentosDa(colecao, consulta) {
      var prefixo = colecao + "/";
      var lista = [];
      docs.forEach(function (dados, caminho) {
        if (caminho.indexOf(prefixo) !== 0) return;
        if (caminho.slice(prefixo.length).indexOf("/") >= 0) return;
        lista.push({ caminho: caminho, dados: dados });
      });
      (consulta.filtros || []).forEach(function (f) {
        lista = lista.filter(function (item) {
          var v = campo(item.dados, f.campo);
          switch (f.op) {
            case "==":
              return v === f.valor;
            case "!=":
              return v !== undefined && v !== f.valor;
            case "<":
              return v !== undefined && v < f.valor;
            case "<=":
              return v !== undefined && v <= f.valor;
            case ">":
              return v !== undefined && v > f.valor;
            case ">=":
              return v !== undefined && v >= f.valor;
            case "in":
              return Array.isArray(f.valor) && f.valor.indexOf(v) >= 0;
            case "array-contains":
              return Array.isArray(v) && v.indexOf(f.valor) >= 0;
            default:
              throw erro("invalid_argument", "operador desconhecido: " + f.op);
          }
        });
      });
      var ordem = consulta.ordem || [];
      lista.sort(function (a, b) {
        for (var i = 0; i < ordem.length; i++) {
          var c = comparar(campo(a.dados, ordem[i].campo), campo(b.dados, ordem[i].campo));
          if (c !== 0) return ordem[i].direcao === "desc" ? -c : c;
        }
        return a.caminho < b.caminho ? -1 : a.caminho > b.caminho ? 1 : 0;
      });
      if (typeof consulta.limite === "number") lista = lista.slice(0, consulta.limite);
      return lista;
    }

    function instantaneoColecao(colecao, consulta, doCache, vazio) {
      var itens = vazio ? [] : documentosDa(colecao, consulta);
      var lista = itens.map(function (item) {
        return instantaneoDoc(item.caminho, doCache);
      });
      return {
        docs: lista,
        size: lista.length,
        empty: lista.length === 0,
        metadata: { fromCache: doCache === true, hasPendingWrites: false },
        forEach: function (fn) {
          lista.forEach(fn);
        },
      };
    }

    function entregar(ouvinte, valor) {
      if (!ouvintes.has(ouvinte)) return;
      emRetorno++;
      try {
        ouvinte.cb(valor);
      } catch (e) {
        violacoes.push("exceção dentro do retorno de inscrição em " + ouvinte.caminho + ": " + (e && e.message));
      } finally {
        emRetorno--;
      }
    }

    function avisarMudanca(caminho) {
      var colecao = caminho.slice(0, caminho.lastIndexOf("/"));
      ouvintes.forEach(function (ouvinte) {
        if (!ouvinte.pronto) return;
        if (ouvinte.tipo === "doc" && ouvinte.caminho === caminho) {
          entregar(ouvinte, instantaneoDoc(caminho, false));
        } else if (ouvinte.tipo === "colecao" && ouvinte.caminho === colecao) {
          entregar(ouvinte, instantaneoColecao(colecao, ouvinte.consulta, false, false));
        }
      });
    }

    function inscrever(tipo, caminho, consulta, cb, erroCb) {
      contadores.inscricoes++;
      if (typeof cb !== "function") throw erro("invalid_argument", "onSnapshot precisa de uma função");
      var repetida = false;
      ouvintes.forEach(function (o) {
        if (o.tipo === tipo && o.caminho === caminho) repetida = true;
      });
      if (repetida) violacoes.push("inscrição repetida em " + caminho);
      if (ouvintes.size >= LIMITE_INSCRICOES) violacoes.push("mais de " + LIMITE_INSCRICOES + " inscrições ativas");
      var ouvinte = { tipo: tipo, caminho: caminho, consulta: consulta, cb: cb, erroCb: erroCb, pronto: false };
      ouvintes.add(ouvinte);

      if (cfg.modo === "revogado") {
        setTimeout(function () {
          if (!ouvintes.has(ouvinte)) return;
          ouvintes.delete(ouvinte);
          if (typeof erroCb === "function") erroCb(erro("revoked", "acesso revogado"));
        }, cfg.latenciaMs);
      } else {
        var atrasoServidor = cfg.atrasoServidorMs === null ? cfg.latenciaMs : cfg.atrasoServidorMs;
        if (cfg.cachePrimeiro) {
          setTimeout(function () {
            if (tipo === "doc") entregar(ouvinte, { id: caminho.split("/").pop(), exists: false, data: function () {}, metadata: { fromCache: true, hasPendingWrites: false } });
            else entregar(ouvinte, instantaneoColecao(caminho, consulta, true, true));
          }, 0);
        }
        setTimeout(function () {
          if (!ouvintes.has(ouvinte)) return;
          ouvinte.pronto = true;
          if (tipo === "doc") entregar(ouvinte, instantaneoDoc(caminho, false));
          else entregar(ouvinte, instantaneoColecao(caminho, consulta, false, false));
        }, atrasoServidor);
      }
      return function parar() {
        ouvintes.delete(ouvinte);
      };
    }

    function antesDeEscrever(caminho) {
      if (emRetorno > 0) violacoes.push("escrita dentro do retorno de uma inscrição: " + caminho);
      if ((escritasEmCurso.get(caminho) || 0) > 0) violacoes.push("escritas simultâneas no mesmo documento: " + caminho);
      escritasEmCurso.set(caminho, (escritasEmCurso.get(caminho) || 0) + 1);
    }

    function depoisDeEscrever(caminho) {
      escritasEmCurso.set(caminho, (escritasEmCurso.get(caminho) || 1) - 1);
    }

    function recusaDeEscrita() {
      if (cfg.modo === "somente_leitura") return erro("invalid_argument", "escrita não permitida");
      if (cfg.modo === "revogado") return erro("revoked", "acesso revogado");
      if (cfg.falhasPassageiras > 0) {
        cfg.falhasPassageiras--;
        return erro("unavailable", "serviço indisponível no momento");
      }
      return null;
    }

    function validarDados(dados) {
      if (!objetoSimples(dados)) throw erro("invalid_argument", "o documento precisa ser um objeto");
      if (temIndefinido(dados)) throw erro("invalid_argument", "o documento tem valor que não é JSON");
      var texto = JSON.stringify(dados);
      var bytes = typeof TextEncoder !== "undefined" ? new TextEncoder().encode(texto).length : texto.length;
      if (bytes > LIMITE_DOCUMENTO) throw erro("invalid_argument", "documento maior que 256 KiB");
    }

    function refDoc(caminho) {
      var partes = segmentos(caminho);
      if (partes.length % 2 !== 0) throw erro("invalid_argument", "documento precisa de número par de segmentos: " + caminho);
      return {
        id: partes[partes.length - 1],
        path: caminho,
        get: function () {
          contadores.leituras++;
          return esperar(cfg.latenciaMs).then(function () {
            if (cfg.modo === "revogado") throw erro("revoked", "acesso revogado");
            return instantaneoDoc(caminho, cfg.leiturasDoCache);
          });
        },
        set: function (dados) {
          contadores.escritas++;
          antesDeEscrever(caminho);
          return esperar(cfg.latenciaMs).then(function () {
            try {
              validarDados(dados);
              var recusa = recusaDeEscrita();
              if (recusa) throw recusa;
              docs.set(caminho, copiar(dados));
              persistir();
            } finally {
              depoisDeEscrever(caminho);
            }
            avisarMudanca(caminho);
          });
        },
        update: function (parcial) {
          contadores.escritas++;
          antesDeEscrever(caminho);
          return esperar(cfg.latenciaMs).then(function () {
            try {
              validarDados(parcial);
              var recusa = recusaDeEscrita();
              if (recusa) throw recusa;
              if (!docs.has(caminho)) throw erro("invalid_argument", "update em documento que não existe");
              docs.set(caminho, Object.assign({}, docs.get(caminho), copiar(parcial)));
              persistir();
            } finally {
              depoisDeEscrever(caminho);
            }
            avisarMudanca(caminho);
          });
        },
        delete: function () {
          contadores.apagadas++;
          antesDeEscrever(caminho);
          return esperar(cfg.latenciaMs).then(function () {
            try {
              var recusa = recusaDeEscrita();
              if (recusa) throw recusa;
              docs.delete(caminho);
              persistir();
            } finally {
              depoisDeEscrever(caminho);
            }
            avisarMudanca(caminho);
          });
        },
        onSnapshot: function (cb, erroCb) {
          return inscrever("doc", caminho, null, cb, erroCb);
        },
      };
    }

    function refConsulta(caminho, consulta) {
      return {
        path: caminho,
        doc: function (id) {
          return refDoc(caminho + "/" + id);
        },
        get: function () {
          contadores.leituras++;
          return esperar(cfg.latenciaMs).then(function () {
            if (cfg.modo === "revogado") throw erro("revoked", "acesso revogado");
            return instantaneoColecao(caminho, consulta, cfg.leiturasDoCache, false);
          });
        },
        onSnapshot: function (cb, erroCb) {
          return inscrever("colecao", caminho, consulta, cb, erroCb);
        },
        where: function (nomeCampo, op, valor) {
          return refConsulta(caminho, {
            filtros: (consulta.filtros || []).concat([{ campo: nomeCampo, op: op, valor: valor }]),
            ordem: consulta.ordem,
            limite: consulta.limite,
          });
        },
        orderBy: function (nomeCampo, direcao) {
          return refConsulta(caminho, {
            filtros: consulta.filtros,
            ordem: (consulta.ordem || []).concat([{ campo: nomeCampo, direcao: direcao === "desc" ? "desc" : "asc" }]),
            limite: consulta.limite,
          });
        },
        limit: function (n) {
          return refConsulta(caminho, { filtros: consulta.filtros, ordem: consulta.ordem, limite: n });
        },
      };
    }

    var db = {
      doc: refDoc,
      collection: function (caminho) {
        var partes = segmentos(caminho);
        if (partes.length % 2 !== 1) throw erro("invalid_argument", "coleção precisa de número ímpar de segmentos: " + caminho);
        return refConsulta(caminho, {});
      },
    };

    /** Controles do "servidor" para os testes (não fazem parte da API que o app enxerga). */
    var controle = {
      violacoes: violacoes,
      contadores: contadores,
      ler: function (caminho) {
        var dados = docs.get(caminho);
        return dados === undefined ? null : copiar(dados);
      },
      /** Grava direto no servidor, como faria outro aparelho ou a rotina agendada. */
      definir: function (caminho, dados) {
        docs.set(caminho, copiar(dados));
        persistir();
        avisarMudanca(caminho);
      },
      apagar: function (caminho) {
        docs.delete(caminho);
        persistir();
        avisarMudanca(caminho);
      },
      limpar: function () {
        var caminhos = Array.from(docs.keys());
        docs.clear();
        persistir();
        caminhos.forEach(avisarMudanca);
      },
      documentos: function () {
        var tudo = {};
        docs.forEach(function (dados, caminho) {
          tudo[caminho] = copiar(dados);
        });
        return tudo;
      },
      modo: function (nome) {
        cfg.modo = nome;
      },
      configurar: function (parcial) {
        Object.assign(cfg, parcial);
      },
      inscricoesAtivas: function () {
        return ouvintes.size;
      },
    };

    return { db: db, controle: controle };
  }

  /**
   * Monta um `claude` falso completo.
   * @param {object} [opcoes] ver cabeçalho do arquivo
   */
  function criarClaudeFalso(opcoes) {
    opcoes = opcoes || {};
    var modoDb = opcoes.db || "normal";
    var banco = criarDbFalso({
      latenciaMs: opcoes.latenciaMs,
      modo: modoDb === "somente_leitura" || modoDb === "revogado" ? modoDb : "normal",
      cachePrimeiro: opcoes.cachePrimeiro,
      atrasoServidorMs: opcoes.atrasoServidorMs,
      persistencia: opcoes.persistencia,
    });
    var chamadasMcp = [];
    var downloads = [];
    var usos = [];
    var instantaneo = null;
    var blobs = 0;

    function depois(ms, valor) {
      return new Promise(function (resolver) {
        setTimeout(function () {
          resolver(valor);
        }, ms);
      });
    }

    var capacidades = {
      db: function () {
        if (modoDb === "mudo") return new Promise(function () {});
        if (modoDb === "nulo") return depois(10, null);
        return depois(typeof opcoes.atrasoMs === "number" ? opcoes.atrasoMs : 30, banco.db);
      },
      ui: function () {
        return depois(5, {});
      },
      mcp: function () {
        if (opcoes.mcp === "nulo") return depois(5, null);
        return depois(5, {
          callTool: function (servidor, ferramenta, argumentos) {
            chamadasMcp.push({ servidor: servidor, ferramenta: ferramenta, argumentos: argumentos });
            if (opcoes.mcp === "falha") return Promise.reject({ code: "unavailable", message: "conector indisponível" });
            return depois(20, { content: [{ type: "text", text: "ok" }] });
          },
          listTools: function () {
            return depois(10, [{ name: "fire_trigger" }, { name: "list_triggers" }]);
          },
        });
      },
      downloads: function () {
        if (opcoes.downloads === "nulo") return depois(5, null);
        return depois(5, {
          save: function (arquivo) {
            if (opcoes.downloads === "recusa") return Promise.reject({ code: "declined", message: "download recusado" });
            downloads.push({ filename: arquivo && arquivo.filename, data: arquivo && arquivo.data });
            return depois(10, { ok: true });
          },
        });
      },
      assets: function () {
        return depois(5, {
          upload: function (blob) {
            blobs++;
            var id = "falso-" + blobs;
            return depois(20, {
              id: id,
              url: "/_blob/" + id,
              sizeBytes: blob && typeof blob.size === "number" ? blob.size : 0,
              contentType: (blob && blob.type) || "application/octet-stream",
            });
          },
        });
      },
      sample: function () {
        return depois(5, function (prompt, extras) {
          var texto = "Resposta de teste para: " + String(prompt).slice(0, 40);
          if (extras && typeof extras.onText === "function") extras.onText(texto);
          return depois(20, { text: texto });
        });
      },
    };

    var quente = {
      snapshot: function (fn) {
        instantaneo = fn;
      },
    };
    if (opcoes.quente === "dados") quente.data = opcoes.dadosQuentes || {};
    else {
      quente.ready = function (fn) {
        setTimeout(function () {
          fn(opcoes.dadosQuentes || {});
        }, 0);
      };
    }

    var claude = {
      use: function (nome) {
        usos.push(nome);
        var fabrica = capacidades[nome];
        return fabrica ? fabrica() : depois(5, null);
      },
      hot: quente,
    };

    var controle = Object.assign({}, banco.controle, {
      chamadasMcp: chamadasMcp,
      downloads: downloads,
      usos: usos,
      tirarInstantaneo: function () {
        return typeof instantaneo === "function" ? instantaneo() : null;
      },
    });

    return { claude: claude, controle: controle };
  }

  global.GarimpoFalso = { criarDbFalso: criarDbFalso, criarClaudeFalso: criarClaudeFalso };

  /* ---------------------------------------------------------------- instalação no navegador */

  if (typeof window === "undefined" || typeof location === "undefined") return;
  var parametros;
  try {
    parametros = new URLSearchParams(location.search);
  } catch (e) {
    return;
  }
  if (parametros.get("falso") !== "1") return;

  var CHAVE_DOCS = "__claude_falso_docs__";
  var CHAVE_QUENTE = "__claude_falso_quente__";
  var numero = function (nome) {
    var bruto = parametros.get(nome);
    return bruto !== null && bruto !== "" && isFinite(Number(bruto)) ? Number(bruto) : undefined;
  };

  var dadosQuentes = null;
  try {
    var guardado = sessionStorage.getItem(CHAVE_QUENTE);
    if (guardado) {
      dadosQuentes = JSON.parse(guardado);
      sessionStorage.removeItem(CHAVE_QUENTE);
    }
  } catch (e) {
    dadosQuentes = null;
  }

  var falso = criarClaudeFalso({
    db: parametros.get("db") || "normal",
    atrasoMs: numero("atraso"),
    latenciaMs: numero("latencia") === undefined ? 15 : numero("latencia"),
    cachePrimeiro: parametros.get("cache") === "1",
    atrasoServidorMs: numero("servidor"),
    mcp: parametros.get("mcp") || undefined,
    downloads: parametros.get("downloads") || undefined,
    quente: parametros.get("quente") || undefined,
    dadosQuentes: dadosQuentes || {},
    persistencia: {
      ler: function () {
        var texto = sessionStorage.getItem(CHAVE_DOCS);
        return texto ? JSON.parse(texto) : null;
      },
      gravar: function (tudo) {
        sessionStorage.setItem(CHAVE_DOCS, JSON.stringify(tudo));
      },
    },
  });

  var tema = parametros.get("tema");
  if (tema === "dark" || tema === "light") document.documentElement.setAttribute("data-theme", tema);

  falso.controle.simularNovaVersao = function () {
    var estado = falso.controle.tirarInstantaneo();
    try {
      sessionStorage.setItem(CHAVE_QUENTE, JSON.stringify(estado === undefined ? null : estado));
    } catch (e) {
      /* sem sessionStorage: recarrega sem estado */
    }
    location.reload();
  };
  falso.controle.dadosQuentes = dadosQuentes;

  window.claude = falso.claude;
  window.__falso = falso.controle;
})(typeof globalThis !== "undefined" ? globalThis : this);
