/**
 * Estado do app: dados do coletor, estado privado (catálogo, buscas, configuração), filtro em uso,
 * ordenação, folhas abertas e avisos. As telas leem tudo por `usarEstado()` e mudam por `acoes`.
 *
 * Regras que este arquivo garante:
 * - o banco é iniciado e inscrito uma única vez, fora de qualquer desenho de tela;
 * - nenhuma escrita no banco nasce de um relógio, de um desenho ou do retorno de uma inscrição:
 *   todas partem de ações de quem usa o app;
 * - nada é gravado ao carregar (os valores padrão da configuração só existem na memória);
 * - o estado de navegação (rota, rolagem, folha aberta, rascunho de filtro) é entregue à plataforma
 *   para sobreviver à recarga de uma nova versão publicada.
 */
import {
  html,
  createContext,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
} from "../lib/preact-htm.js";
import * as armazenamento from "./armazenamento.js";
import { carregarDados, dadosVazios } from "./dados.js";
import { pecaValida } from "./imagens.js";
import { carregarMunicipios } from "./mapa.js";
import { ambiente, aplicarTema, fotoValida, ponteAndroid, urlSegura } from "./plataforma.js";
import { rolagem, rotaAtual, assinarRota } from "./rotas.js";
import {
  filtroPadrao,
  normalizarFiltro,
  filtrar,
  ordenar,
  filtrosIguais,
  CRITERIOS_ORDENACAO,
} from "../dominio/filtros.js";
import { ehNovo, paraIso, deIso, proximaPraca, lanceVigente, ramoDe, tribunalDe } from "../dominio/imovel.js";
import { tituloCurto } from "../dominio/formato.js";
import { catalogoPorImovel, idNoBanco } from "./reunidos.js";
import { comVisita } from "./vistos.js";

const CHAVE_UI = "garimpo:ui";
const VISOES = ["lista", "mapa"];
const TEMAS = ["auto", "claro", "escuro"];
/** Quantos relatórios abertos ficam lembrados, para o selo "Não lido". */
const LIMITE_DE_LIDOS = 30;
const CONFIG_PADRAO = { tema: "auto", ordenacao: "relevancia", visto_ate: null, fonte_remota: null };

const Contexto = createContext(null);

/* ------------------------------------------------------------------ apoio */

function minutoAtual() {
  return Math.floor(Date.now() / 60000) * 60000;
}

function lerUi() {
  try {
    const texto = window.localStorage.getItem(CHAVE_UI);
    const valor = texto ? JSON.parse(texto) : null;
    return valor && typeof valor === "object" ? valor : {};
  } catch {
    return {};
  }
}

function gravarUi(valor) {
  try {
    window.localStorage.setItem(CHAVE_UI, JSON.stringify(valor));
  } catch {
    /* sem armazenamento: o filtro em uso vale só nesta visita */
  }
}

function ordenacaoValida(v) {
  return CRITERIOS_ORDENACAO.includes(v) ? v : null;
}

function configDe(lista) {
  const doc = Array.isArray(lista) ? lista.find((d) => d.id === "app") : null;
  const config = { ...CONFIG_PADRAO, ...(doc ?? {}) };
  delete config.id;
  if (!TEMAS.includes(config.tema)) config.tema = "auto";
  config.ordenacao = ordenacaoValida(config.ordenacao) ?? "relevancia";
  return config;
}

function ordenarBuscas(lista) {
  return [...lista].sort((a, b) => {
    const ta = deIso(a.criada_em) ?? 0;
    const tb = deIso(b.criada_em) ?? 0;
    if (ta !== tb) return ta - tb;
    return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
  });
}

/** Resumo guardado no catálogo para o cartão continuar legível mesmo se o imóvel sair dos dados. */
function resumoDe(imovel, agora) {
  const proxima = proximaPraca(imovel, agora);
  return {
    titulo: tituloCurto(imovel),
    tipo: imovel.tipo ?? null,
    modalidade: imovel.modalidade ?? null,
    municipio: imovel.municipio ?? null,
    ibge: imovel.ibge ?? null,
    area_ha: typeof imovel.area_ha === "number" ? imovel.area_ha : null,
    lance_min: lanceVigente(imovel, agora),
    proxima_data: proxima && proxima.data ? proxima.data : null,
    url: urlSegura(imovel.url),
    // A lista "Antes do lance" depende da Justiça em que o processo corre.
    ramo: ramoDe(imovel),
    tribunal: tribunalDe(imovel),
  };
}

function mensagemDeFalha(erro) {
  if (erro && erro.codigo === "somente_leitura") {
    return "Não foi possível salvar: este acesso está em modo somente leitura.";
  }
  if (erro && erro.codigo === "documento_grande") return "Não foi possível salvar: o conteúdo ficou grande demais.";
  return "Não foi possível salvar agora. Tente de novo em instantes.";
}

let contadorDeAvisos = 0;

/* ------------------------------------------------------------------ redutor */

function estadoInicial(inicial) {
  const quente = inicial && typeof inicial === "object" ? inicial : {};
  const ui = lerUi();
  const de = (campo) => (quente[campo] !== undefined ? quente[campo] : ui[campo]);
  const filtroGuardado = de("filtro");
  const config = configDe(armazenamento.colecao("config").atual());
  const ordenacaoGuardada = ordenacaoValida(quente.ordenacao);
  return {
    dados: dadosVazios(),
    banco: armazenamento.estadoDoBanco(),
    catalogo: new Map(armazenamento.colecao("catalogo").atual().map((d) => [d.id, d])),
    buscas: ordenarBuscas(armazenamento.colecao("buscas").atual()),
    config,
    municipios: null,
    filtro: filtroGuardado ? normalizarFiltro(filtroGuardado) : filtroPadrao(),
    buscaAtivaId: typeof de("buscaAtivaId") === "string" ? de("buscaAtivaId") : null,
    ordenacao: ordenacaoGuardada ?? config.ordenacao,
    ordenacaoEscolhida: ordenacaoGuardada !== null,
    visao: VISOES.includes(de("visao")) ? de("visao") : "lista",
    folhas: Array.isArray(quente.folhas) ? quente.folhas.filter((f) => f && typeof f.nome === "string") : [],
    rascunho: quente.rascunho ? normalizarFiltro(quente.rascunho) : null,
    campos: quente.campos && typeof quente.campos === "object" ? { ...quente.campos } : {},
    avisos: [],
    agora: minutoAtual(),
  };
}

function redutor(estado, acao) {
  switch (acao.tipo) {
    case "dados":
      // Uma recarga que falha não derruba os dados que já estavam na tela.
      if (acao.dados.fase === "erro" && estado.dados.fase === "ok") return estado;
      return { ...estado, dados: acao.dados };
    case "banco":
      return { ...estado, banco: acao.banco };
    case "catalogo":
      return { ...estado, catalogo: new Map(acao.lista.map((d) => [d.id, d])) };
    case "buscas": {
      const buscas = ordenarBuscas(acao.lista);
      const aindaExiste = estado.buscaAtivaId === null || buscas.some((b) => b.id === estado.buscaAtivaId);
      // Enquanto o banco não confirmou a lista, uma busca ativa ausente pode só não ter chegado ainda.
      const soltar = !aindaExiste && acao.sincronizada;
      return { ...estado, buscas, buscaAtivaId: soltar ? null : estado.buscaAtivaId };
    }
    case "config": {
      const config = configDe(acao.lista);
      return {
        ...estado,
        config,
        ordenacao: estado.ordenacaoEscolhida ? estado.ordenacao : config.ordenacao,
      };
    }
    case "municipios":
      return { ...estado, municipios: acao.municipios };
    case "filtro":
      return { ...estado, filtro: normalizarFiltro(acao.filtro), buscaAtivaId: acao.buscaAtivaId ?? null };
    case "ordenacao":
      return { ...estado, ordenacao: acao.ordenacao, ordenacaoEscolhida: true };
    case "visao":
      return { ...estado, visao: acao.visao };
    case "abrirFolha": {
      // Toque repetido não abre duas vezes. Mais abaixo na pilha a mesma folha pode existir (regra, glossário
      // e outra regra, por exemplo).
      if (estado.folhas[estado.folhas.length - 1]?.nome === acao.nome) return estado;
      // Aviso que só informa sai do caminho da folha; o que tem "Desfazer" continua até o tempo dele acabar.
      const avisos = estado.avisos.filter((a) => a.acao);
      const proximo = { ...estado, avisos, folhas: [...estado.folhas, { nome: acao.nome, dados: acao.dados ?? null }] };
      if (acao.nome === "filtros" && !estado.rascunho) proximo.rascunho = estado.filtro;
      return proximo;
    }
    case "fecharFolha": {
      if (estado.folhas.length === 0) return estado;
      const nome = acao.nome ?? estado.folhas[estado.folhas.length - 1].nome;
      const indice = estado.folhas.map((f) => f.nome).lastIndexOf(nome);
      if (indice < 0) return estado;
      // Fecha a folha pedida e as que estavam por cima dela.
      const folhas = estado.folhas.slice(0, indice);
      const proximo = { ...estado, folhas };
      if (!folhas.some((f) => f.nome === "filtros")) proximo.rascunho = null;
      return proximo;
    }
    case "fecharFolhas":
      if (estado.folhas.length === 0 && estado.rascunho === null) return estado;
      return { ...estado, folhas: [], rascunho: null };
    case "rascunho":
      return { ...estado, rascunho: normalizarFiltro({ ...(estado.rascunho ?? estado.filtro), ...acao.parcial }) };
    case "aplicarRascunho": {
      // Lido aqui dentro para valer o rascunho mais recente, mesmo que uma edição tenha acabado de chegar.
      const filtro = normalizarFiltro(estado.rascunho ?? estado.filtro);
      const ativa = estado.buscas.find((b) => b.id === estado.buscaAtivaId);
      return {
        ...estado,
        filtro,
        buscaAtivaId: ativa && filtrosIguais(ativa, filtro) ? ativa.id : null,
        folhas: [],
        rascunho: null,
      };
    }
    case "tipos": {
      const filtro = normalizarFiltro({ ...estado.filtro, tipos: acao.tipos });
      const ativa = estado.buscas.find((b) => b.id === estado.buscaAtivaId);
      return { ...estado, filtro, buscaAtivaId: ativa && filtrosIguais(ativa, filtro) ? ativa.id : null };
    }
    case "rascunhoInteiro":
      return { ...estado, rascunho: normalizarFiltro(acao.filtro) };
    case "campo": {
      const campos = { ...estado.campos };
      if (acao.valor === undefined || acao.valor === null) delete campos[acao.chave];
      else campos[acao.chave] = acao.valor;
      return { ...estado, campos };
    }
    case "aviso": {
      // Aviso repetido substitui o anterior (fica o mais novo, com a ação mais recente).
      const outros = estado.avisos.filter((a) => a.texto !== acao.aviso.texto);
      return { ...estado, avisos: [...outros.slice(-2), acao.aviso] };
    }
    case "dispensarAviso":
      return { ...estado, avisos: estado.avisos.filter((a) => a.id !== acao.id) };
    case "dispensarAvisos":
      return estado.avisos.length === 0 ? estado : { ...estado, avisos: [] };
    case "relogio":
      return acao.agora === estado.agora ? estado : { ...estado, agora: acao.agora };
    default:
      return estado;
  }
}

/* ------------------------------------------------------------------ provedor */

/**
 * Envolve o app e fornece o estado. Precisa ser montado depois de `armazenamento.iniciar()`.
 * @param {{inicial?: object, children?: any}} props inicial: instantâneo de recarga (hot.data)
 */
export function ProvedorEstado({ inicial, children }) {
  const [estado, despachar] = useReducer(redutor, inicial, estadoInicial);
  const ref = useRef(estado);
  ref.current = estado;

  const acoes = useMemo(() => {
    const catalogo = armazenamento.colecao("catalogo");
    const buscas = armazenamento.colecao("buscas");
    const config = armazenamento.colecao("config");

    const avisar = (texto, opcoes = {}) => {
      const aviso = {
        id: ++contadorDeAvisos,
        texto: String(texto),
        tom: opcoes.tom ?? "neutro",
        acao: opcoes.acao && typeof opcoes.acao.aoAcionar === "function" ? opcoes.acao : null,
      };
      despachar({ tipo: "aviso", aviso });
      return aviso.id;
    };
    const conferir = (promessa) =>
      promessa.then((resposta) => {
        if (!resposta.ok) avisar(mensagemDeFalha(resposta.erro), { tom: "erro" });
        return resposta;
      });

    /** Id do item no banco: pode ser o de um anúncio que foi reunido a outro (ver reunidos.js). */
    const noBanco = (id) => idNoBanco(id, ref.current.catalogo, ref.current.dados.porId);

    /** Entrada e saída do catálogo: o aviso novo substitui o anterior, para não cobrir a lista com dois. */
    let ultimoDoCatalogo = null;
    const avisarDoCatalogo = (texto, desfazer) => {
      if (ultimoDoCatalogo !== null) despachar({ tipo: "dispensarAviso", id: ultimoDoCatalogo });
      ultimoDoCatalogo = avisar(texto, { acao: { rotulo: "Desfazer", aoAcionar: () => void conferir(desfazer()) } });
    };

    let carregando = null;
    const recarregarDados = () => {
      if (!carregando) {
        carregando = carregarDados({ fonteRemota: ref.current.config.fonte_remota }).then((dados) => {
          carregando = null;
          despachar({ tipo: "dados", dados });
          return dados;
        });
      }
      return carregando;
    };

    /** Aviso com "Desfazer" da última mudança de busca feita por um atalho (limpar o local, buscar só em uma cidade). */
    let ultimoDaBusca = null;
    /**
     * O "Desfazer" de uma mudança anterior voltaria a uma busca mais velha que a de agora e apagaria o que a
     * pessoa acabou de escolher: sai da tela em toda troca do filtro, venha ela de onde vier (atalhos do mapa,
     * barra de categorias, folha de filtros, busca salva).
     */
    const dispensarDesfazer = () => {
      if (ultimoDaBusca !== null) despachar({ tipo: "dispensarAviso", id: ultimoDaBusca });
      ultimoDaBusca = null;
    };
    const definirFiltro = (filtro, buscaAtivaId = null) => {
      // Filtro trocado em outra tela: a lista é outra, então Explorar abre do começo.
      if (rotaAtual().nome !== "explorar") rolagem.guardar("explorar", 0);
      dispensarDesfazer();
      despachar({ tipo: "filtro", filtro, buscaAtivaId });
    };
    const trocarFiltroComDesfazer = (filtro, texto) => {
      const anterior = ref.current.filtro;
      const busca = ref.current.buscaAtivaId;
      definirFiltro(filtro);
      ultimoDaBusca = avisar(texto, { acao: { rotulo: "Desfazer", aoAcionar: () => definirFiltro(anterior, busca) } });
    };

    return {
      /** Busca de novo os arquivos do coletor. @returns {Promise<object>} */
      recarregarDados,

      /** Mostra um aviso curto. opcoes: {tom: "neutro"|"ok"|"erro", acao: {rotulo, aoAcionar}} */
      avisar,
      dispensarAviso: (id) => despachar({ tipo: "dispensarAviso", id }),

      /**
       * Põe o imóvel no catálogo (etapa "interesse") ou tira dele. Ao tirar, oferece desfazer.
       * @param {object} imovel registro completo do imóvel (para tirar, basta o id)
       * @param {{avisaEntrada?: boolean}} [opcoes] avisaEntrada: também avisa ao pôr, para o coração dos cartões
       * @returns {boolean} true se passou a estar no catálogo
       */
      alternarCatalogo(imovel, { avisaEntrada = false } = {}) {
        const existente = ref.current.catalogo.get(noBanco(imovel.id));
        if (existente) {
          const { id, ...dados } = existente;
          conferir(catalogo.remover(id));
          avisarDoCatalogo("Saiu do catálogo", () => catalogo.gravar(id, { ...dados, id }));
          return false;
        }
        const agora = paraIso(Date.now());
        const foto = (Array.isArray(imovel.fotos) ? imovel.fotos : []).map(fotoValida).find(Boolean) ?? null;
        const documento = {
          id: imovel.id,
          etapa: "interesse",
          lance_max: null,
          notas: "",
          adicionado_em: agora,
          atualizado_em: agora,
          resumo: resumoDe(imovel, Date.now()),
          checklist: {},
        };
        if (foto) documento.foto = foto;
        const capa = pecaValida(imovel.capa);
        if (capa) documento.capa = capa;
        conferir(catalogo.gravar(imovel.id, documento));
        if (avisaEntrada) avisarDoCatalogo("Acompanhando no Catálogo", () => catalogo.remover(imovel.id));
        return true;
      },

      /** Atualiza campos de um item do catálogo (etapa, notas, lance_max, checklist...). */
      atualizarCatalogo(id, parcial) {
        return conferir(catalogo.mesclar(noBanco(id), { ...parcial, atualizado_em: paraIso(Date.now()) }));
      },
      removerDoCatalogo: (id) => conferir(catalogo.remover(noBanco(id))),

      /** Troca o filtro em uso. buscaAtivaId: id da busca salva de onde ele veio, se houver. */
      definirFiltro,
      /**
       * Troca o filtro em uso e mostra um aviso com "Desfazer", que devolve o filtro e a busca salva de antes.
       * Só o aviso da última troca fica na tela: qualquer outra mudança do filtro tira o anterior.
       * @param {object} filtro
       * @param {string} texto
       */
      trocarFiltroComDesfazer,
      limparFiltro: () => definirFiltro(filtroPadrao(), null),
      /** Barra de categorias: troca só os tipos, mantendo os demais critérios. */
      definirTipos: (tipos) => {
        dispensarDesfazer();
        despachar({ tipo: "tipos", tipos });
      },
      /** Aplica uma busca salva (ou volta ao filtro padrão quando ela já estava ativa). */
      aplicarBusca(id) {
        const atual = ref.current;
        if (atual.buscaAtivaId === id) return definirFiltro(filtroPadrao(), null);
        const busca = atual.buscas.find((b) => b.id === id);
        if (busca) definirFiltro(busca, busca.id);
      },

      definirOrdenacao(ordenacao) {
        if (!ordenacaoValida(ordenacao)) return;
        despachar({ tipo: "ordenacao", ordenacao });
        conferir(config.mesclar("app", { ordenacao }));
      },
      definirVisao(visao) {
        if (VISOES.includes(visao)) despachar({ tipo: "visao", visao });
      },

      /** Abre uma folha declarada na exportação `folhas` de uma tela (ver ARQUITETURA.md). A de filtros começa com cópia do filtro em uso. */
      abrirFolha: (nome, dados = null) => despachar({ tipo: "abrirFolha", nome, dados }),
      /** Fecha a folha de cima (ou a de nome dado, junto com as que estiverem sobre ela). */
      fecharFolha: (nome) => despachar({ tipo: "fecharFolha", nome }),
      fecharFolhas: () => despachar({ tipo: "fecharFolhas" }),

      /** Folha de filtros: muda campos do rascunho sem tocar no filtro em uso. */
      editarRascunho: (parcial) => despachar({ tipo: "rascunho", parcial }),
      limparRascunho: () => despachar({ tipo: "rascunhoInteiro", filtro: filtroPadrao() }),
      /** Folha de filtros: o rascunho passa a ser o filtro em uso e as folhas fecham. */
      aplicarRascunho: () => {
        dispensarDesfazer();
        despachar({ tipo: "aplicarRascunho" });
      },

      /** Guarda o valor de um campo em edição para sobreviver à recarga de versão (undefined apaga). */
      guardarCampo: (chave, valor) => despachar({ tipo: "campo", chave, valor }),

      /**
       * Salva uma busca com os critérios dados. Se já existir uma busca com o mesmo nome, ela é atualizada.
       * @param {{nome: string, notificar: boolean, filtro: object}} dados
       * @returns {Promise<{ok: boolean, id?: string, erro?: object}>}
       */
      async salvarBusca({ nome, notificar, filtro }) {
        const limpo = String(nome ?? "").trim().slice(0, 60);
        if (!limpo) return { ok: false, erro: { codigo: "nome_vazio", mensagem: "Dê um nome para a busca." } };
        const atual = ref.current;
        const mesma = atual.buscas.find((b) => String(b.nome).trim().toLowerCase() === limpo.toLowerCase());
        const id = mesma ? mesma.id : `b${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`;
        const documento = {
          id,
          nome: limpo,
          ativo: mesma ? mesma.ativo !== false : true,
          notificar: notificar === true,
          ...normalizarFiltro(filtro),
          criada_em: mesma && mesma.criada_em ? mesma.criada_em : paraIso(Date.now()),
        };
        definirFiltro(documento, id);
        const resposta = await conferir(buscas.gravar(id, documento));
        return resposta.ok ? { ok: true, id } : resposta;
      },
      atualizarBusca: (id, parcial) => conferir(buscas.mesclar(id, parcial)),
      removerBusca(id) {
        if (ref.current.buscaAtivaId === id) despachar({ tipo: "filtro", filtro: ref.current.filtro, buscaAtivaId: null });
        return conferir(buscas.remover(id));
      },

      /** Muda a configuração (tema, fonte_remota, perfil, vistos...). */
      configurar: (parcial) => conferir(config.mesclar("app", parcial)),
      /** Marca tudo o que existe agora como já visto (zera os selos "Novo"). */
      marcarVisto: () => conferir(config.mesclar("app", { visto_ate: paraIso(Date.now()) })),

      /**
       * Anota que a pessoa abriu um imóvel ("Vistos recentemente"). Espera os dados e o banco: imóvel que não
       * existe não entra, e a lista guardada em outro aparelho não é trocada por uma incompleta. Falha ao gravar
       * não vira aviso, porque ninguém pediu esta gravação.
       */
      async registrarVisita(id) {
        const momento = Date.now();
        const dados = ref.current.dados.fase === "ok" ? ref.current.dados : await recarregarDados();
        const imovel = dados.porId.get(id);
        if (!imovel || !(await config.aguardar())) return;
        if (armazenamento.estadoDoBanco().somenteLeitura) return;
        const vistos = comVisita(config.atual().find((d) => d.id === "app")?.vistos, imovel.id, momento);
        if (vistos) await config.mesclar("app", { vistos });
      },
      /** Anota que o relatório foi aberto (tira o selo "Não lido"). Também sem aviso em caso de falha. */
      marcarRelatorioLido(id) {
        const lidos = Array.isArray(ref.current.config.relatorios_lidos) ? ref.current.config.relatorios_lidos : [];
        if (lidos.includes(id) || armazenamento.estadoDoBanco().somenteLeitura) return;
        config.mesclar("app", { relatorios_lidos: [id, ...lidos].slice(0, LIMITE_DE_LIDOS) });
      },
    };
  }, []);

  // Inscrições e carga inicial: uma vez só.
  useEffect(() => {
    const paradas = [
      armazenamento.assinarEstadoDoBanco((banco) => despachar({ tipo: "banco", banco })),
      armazenamento.colecao("catalogo").assinar((lista) => despachar({ tipo: "catalogo", lista })),
      armazenamento
        .colecao("buscas")
        .assinar((lista, info) => despachar({ tipo: "buscas", lista, sincronizada: info.sincronizada })),
      armazenamento.colecao("config").assinar((lista) => despachar({ tipo: "config", lista })),
    ];
    despachar({ tipo: "banco", banco: armazenamento.estadoDoBanco() });
    acoes.recarregarDados();
    carregarMunicipios().then((municipios) => despachar({ tipo: "municipios", municipios }));

    const relogio = setInterval(() => despachar({ tipo: "relogio", agora: minutoAtual() }), 20000);

    let ultimaCarga = Date.now();
    const aoMudarVisibilidade = () => {
      if (document.visibilityState === "hidden") {
        armazenamento.descarregarEscritas();
        return;
      }
      despachar({ tipo: "relogio", agora: minutoAtual() });
      if (Date.now() - ultimaCarga > 10 * 60000) {
        ultimaCarga = Date.now();
        acoes.recarregarDados();
      }
    };
    const aoSair = () => armazenamento.descarregarEscritas();
    document.addEventListener("visibilitychange", aoMudarVisibilidade);
    window.addEventListener("pagehide", aoSair);

    // Trocar de tela fecha qualquer folha aberta e tira os avisos da tela anterior.
    const pararRota = assinarRota((rota) => {
      despachar({ tipo: "fecharFolhas" });
      despachar({ tipo: "dispensarAvisos" });
      if (rota.nome === "imovel") acoes.registrarVisita(rota.id);
    });
    // O app aberto direto em um imóvel conta como visita; a recarga de uma versão nova, não.
    const primeira = rotaAtual();
    if (primeira.nome === "imovel" && inicial?.rota !== primeira.hash) acoes.registrarVisita(primeira.id);

    return () => {
      for (const parar of paradas) parar();
      clearInterval(relogio);
      document.removeEventListener("visibilitychange", aoMudarVisibilidade);
      window.removeEventListener("pagehide", aoSair);
      pararRota();
    };
  }, [acoes]);

  // Estado de navegação entregue à plataforma para a recarga de uma nova versão.
  useEffect(() => {
    const quente = typeof window !== "undefined" && window.claude ? window.claude.hot : null;
    if (!quente || typeof quente.snapshot !== "function") return;
    quente.snapshot(() => {
      const atual = ref.current;
      const principal = document.getElementById("principal");
      if (principal) rolagem.guardar(rotaAtual().hash, principal.scrollTop);
      return {
        v: 1,
        rota: rotaAtual().hash,
        rolagem: rolagem.tudo(),
        folhas: atual.folhas,
        filtro: atual.filtro,
        buscaAtivaId: atual.buscaAtivaId,
        ordenacao: atual.ordenacaoEscolhida ? atual.ordenacao : undefined,
        visao: atual.visao,
        rascunho: atual.rascunho,
        campos: atual.campos,
      };
    });
  }, []);

  // O filtro em uso fica guardado neste aparelho (não vai para o banco).
  useEffect(() => {
    gravarUi({ filtro: estado.filtro, buscaAtivaId: estado.buscaAtivaId, visao: estado.visao });
  }, [estado.filtro, estado.buscaAtivaId, estado.visao]);

  useEffect(() => {
    aplicarTema(estado.config.tema);
  }, [estado.config.tema]);

  // Cópia do estado privado para o aplicativo Android (widget), quando a ponte existe.
  useEffect(() => {
    if (ambiente() !== "android" || !ponteAndroid.disponivel()) return undefined;
    const relogio = setTimeout(() => {
      ponteAndroid.salvarEstado({
        catalogo: [...estado.catalogo.values()],
        buscas: estado.buscas,
        config: estado.config,
      });
    }, 600);
    return () => clearTimeout(relogio);
  }, [estado.catalogo, estado.buscas, estado.config]);

  /* ---------------------------------------------------------------- derivados */

  const { dados, config, filtro, ordenacao, agora, municipios } = estado;

  /** Instante exato em que cada imóvel apareceu, segundo o histórico de mudanças. */
  const quandoNovo = useMemo(() => {
    const mapa = new Map();
    for (const m of dados.mudancas) {
      if (m.tipo !== "novo" || typeof m.id !== "string") continue;
      const t = deIso(m.quando);
      if (t !== null && (!mapa.has(m.id) || t < mapa.get(m.id))) mapa.set(m.id, t);
    }
    return mapa;
  }, [dados.mudancas]);

  /** Instante da primeira coleta: o que veio com ela forma a base e não conta como novidade. */
  const baseEm = dados.meta?.base_em ?? null;

  const novos = useMemo(() => {
    const ids = new Set();
    for (const imovel of dados.imoveis) {
      const opcoes = { quandoNovo: quandoNovo.get(imovel.id) ?? null, agora, baseEm };
      if (ehNovo(imovel, config.visto_ate, opcoes)) ids.add(imovel.id);
    }
    return ids;
  }, [dados.imoveis, quandoNovo, config.visto_ate, baseEm, agora]);

  const resultados = useMemo(
    () => ordenar(filtrar(dados.imoveis, filtro, agora), ordenacao, agora),
    [dados.imoveis, filtro, ordenacao, agora],
  );

  const nomeMunicipio = useMemo(() => {
    const dosDados = new Map();
    for (const imovel of dados.imoveis) {
      if (Number.isInteger(imovel.ibge) && imovel.municipio) dosDados.set(imovel.ibge, imovel.municipio);
    }
    return (ibge) => municipios?.porIbge.get(Number(ibge))?.nome ?? dosDados.get(Number(ibge));
  }, [municipios, dados.imoveis]);

  const catalogo = useMemo(() => catalogoPorImovel(estado.catalogo, dados.porId), [estado.catalogo, dados.porId]);

  const valor = useMemo(
    () => ({ ...estado, catalogo, novos, resultados, nomeMunicipio, acoes }),
    [estado, catalogo, novos, resultados, nomeMunicipio, acoes],
  );

  return html`<${Contexto.Provider} value=${valor}>${children}<//>`;
}

/**
 * Hook com o estado do app e as ações.
 *
 * Campos: dados {fase, imoveis, porId, meta, mudancas, origem, erro}, banco {modo, pronto, somenteLeitura,
 * desatualizado, volatil}, catalogo (Map id -> documento), buscas (lista), config, municipios (ou null),
 * filtro, buscaAtivaId, ordenacao, visao, folhas, rascunho, campos, avisos, agora (ms, muda a cada minuto),
 * novos (Set de ids), resultados (imóveis filtrados e ordenados), nomeMunicipio(ibge), acoes.
 */
export function usarEstado() {
  const valor = useContext(Contexto);
  if (!valor) throw new Error("usarEstado precisa estar dentro de ProvedorEstado");
  return valor;
}
