/**
 * Tela Explorar: busca, categorias, buscas salvas, ordenação, lista ou mapa e a grade de cartões.
 * Os filtros completos ficam em ui/FolhaFiltros.js; o mapa, em telas/explorar-mapa.js (carregado só ao abrir).
 */
import { html, useEffect, useLayoutEffect, useMemo, useRef, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { hrefDe } from "../nucleo/rotas.js";
import {
  CATEGORIAS,
  categoriaDoFiltro,
  contarCriterios,
  descreverFiltro,
  filtroEhPadrao,
  filtrosIguais,
} from "../dominio/filtros.js";
import { dataHoraBreve, maiuscula, numero, plural, rotuloOrdenacao } from "../dominio/formato.js";
import { Chip } from "../ui/Chip.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { FolhaFiltros } from "../ui/FolhaFiltros.js";
import { FolhaOrdenar } from "../ui/FolhaOrdenar.js";
import { FolhaSalvarBusca } from "../ui/FolhaSalvarBusca.js";
import { GradeImoveis, EsqueletoGrade, ErroDosDados } from "../ui/GradeImoveis.js";
import { Icone } from "../ui/icones.js";
import { Segmentado } from "../ui/Segmentado.js";
import { leiloesProximos, textoDosProximos } from "./explorar/proximos.js";
import { poucoAlemDaDistancia, separarIncompletos } from "./explorar/avisos-calculo.js";
import { FolhaMapaMunicipio } from "./explorar/mapa-folha.js";
import { cancelarMapaNoAlto, focarContagem, pedirMapaNoAlto } from "./explorar/rolar.js";
import { partesDoResumo } from "./explorar/resumo.js";
import { saidasDoFiltro } from "./explorar/saidas.js";
import { FolhaTermosDoCartao } from "./explorar/termos-folha.js";
import { usarFaixaQueRola } from "./explorar/faixa.js";

export const folhas = {
  filtros: FolhaFiltros,
  ordenar: FolhaOrdenar,
  "salvar-busca": FolhaSalvarBusca,
  "mapa-municipio": FolhaMapaMunicipio,
  "explorar-termos": FolhaTermosDoCartao,
};

const VISOES = [
  { valor: "lista", rotulo: "Ver em lista", icone: "lista", soIcone: true },
  { valor: "mapa", rotulo: "Ver no mapa", icone: "mapa", soIcone: true },
];

/* ------------------------------------------------------------------ busca e categorias */

function PilulaDeBusca() {
  const { filtro, nomeMunicipio, acoes } = usarEstado();
  const quantos = contarCriterios(filtro);
  const partes = partesDoResumo(filtro, { nomeMunicipio });
  const [primeira, ...resto] = partes;
  return html`<button
    type="button"
    class="explorar-pilula"
    aria-haspopup="dialog"
    data-teste="pilula-busca"
    onClick=${() => acoes.abrirFolha("filtros")}
  >
    <${Icone} nome="busca" tamanho=${22} />
    <span class="explorar-pilula-texto">
      <span class="explorar-pilula-titulo">${maiuscula(primeira) || "Cidade, palavra, tipo, preço"}</span>
      <span class="explorar-pilula-apoio">${partes.length
        ? resto.map((parte, i) => html`${i ? " · " : ""}<span key=${parte}>${parte}</span>`)
        : "Todo o estado de São Paulo"}${partes.length === 1 ? "Ver todos os filtros" : ""}</span>
    </span>
    <span class="explorar-pilula-filtros">
      <${Icone} nome="filtros" tamanho=${20} />
      ${quantos
        ? html`<span class="explorar-pilula-numero" data-teste="criterios-ativos">${quantos}<span class="so-leitor">${
            quantos === 1 ? " critério ativo" : " critérios ativos"
          }</span></span>`
        : html`<span class="so-leitor">Filtros</span>`}
    </span>
  </button>`;
}

function BarraDeCategorias() {
  const { filtro, acoes } = usarEstado();
  const atual = categoriaDoFiltro(filtro);
  // Com vários tipos escolhidos nos filtros, cada categoria contida neles aparece marcada.
  const marcada = (c) => (c.tipos.length ? c.tipos.every((tipo) => filtro.tipos.includes(tipo)) : c.id === atual);
  const barra = useRef(null);
  usarFaixaQueRola(barra);

  // A categoria escolhida fica à vista na faixa (a rolagem da página não se mexe).
  useEffect(() => {
    const faixa = barra.current;
    const botao = faixa?.querySelector('[aria-pressed="true"]');
    if (!botao) return;
    const inicio = botao.offsetLeft - faixa.offsetLeft;
    if (inicio < faixa.scrollLeft || inicio + botao.offsetWidth > faixa.scrollLeft + faixa.clientWidth) {
      faixa.scrollLeft = inicio - (faixa.clientWidth - botao.offsetWidth) / 2;
    }
  }, [filtro.tipos]);

  // Só para o dedo e o mouse: pelo teclado, o Tab já leva a cada tipo.
  const avancar = () => {
    const parado = matchMedia("(prefers-reduced-motion: reduce)").matches;
    barra.current.scrollBy({ left: barra.current.clientWidth / 2, behavior: parado ? "auto" : "smooth" });
  };

  return html`<div class="explorar-faixa">
    <div class="explorar-categorias" role="group" aria-label="Tipo de imóvel" ref=${barra}>
      ${CATEGORIAS.map(
        (c) => html`<button
          type="button"
          key=${c.id}
          class="explorar-categoria"
          aria-pressed=${marcada(c) ? "true" : "false"}
          data-teste=${`categoria-${c.id}`}
          onClick=${() => acoes.definirTipos(c.id === atual ? [] : c.tipos)}
        >
          <${Icone} nome=${c.icone} tamanho=${24} />
          <span>${c.rotulo}</span>
        </button>`,
      )}
    </div>
    <button type="button" class="explorar-mais" tabindex="-1" aria-label="Ver mais tipos" onClick=${avancar} data-teste="mais-tipos">
      <${Icone} nome="seta-direita" tamanho=${20} />
    </button>
  </div>`;
}

/* ------------------------------------------------------------------ leilões próximos */

/** Acompanhados com leilão em até 7 dias, com o caminho para o Catálogo. Sem nenhum, não aparece. */
function LeiloesProximos() {
  const { dados, catalogo, agora } = usarEstado();
  const texto = useMemo(
    () => (dados.fase === "ok" ? textoDosProximos(leiloesProximos(catalogo.values(), dados.porId, agora)) : ""),
    [dados, catalogo, agora],
  );
  // Se foi o toque em um coração que fez a faixa aparecer, a lista desce junto com a rolagem: o cartão tocado fica
  // onde estava. Fora do começo da página o navegador já faz isso.
  const faixa = useRef(null);
  const havia = useRef(false);
  useLayoutEffect(() => {
    const apareceu = Boolean(texto) && !havia.current;
    havia.current = Boolean(texto);
    if (!apareceu || !document.activeElement?.closest(".cartao-coracao")) return;
    const area = faixa.current.closest("[data-rolagem]");
    if (area.scrollTop === 0) area.scrollTop = faixa.current.offsetHeight + parseFloat(getComputedStyle(faixa.current).marginBottom);
  }, [texto]);
  if (!texto) return null;
  return html`<a class="explorar-proximos" href=${hrefDe("catalogo")} ref=${faixa} data-teste="leiloes-proximos">
    <${Icone} nome="calendario" tamanho=${20} />
    <span>${texto} <span class="explorar-proximos-verbo">Ver no Catálogo</span></span>
  </a>`;
}

/* ------------------------------------------------------------------ buscas salvas */

function BuscasSalvas() {
  const { filtro, buscas, buscaAtivaId, acoes } = usarEstado();
  const faixa = useRef(null);
  usarFaixaQueRola(faixa);
  const jaSalva = buscas.some((b) => filtrosIguais(b, filtro));
  const podeSalvar = !filtroEhPadrao(filtro) && !jaSalva;
  if (!buscas.length && !podeSalvar) return null;
  return html`<div class="explorar-buscas" role="group" aria-label="Buscas salvas" ref=${faixa}>
    ${podeSalvar
      ? html`<${Chip}
          icone="marcador"
          tracejado=${true}
          aria-haspopup="dialog"
          data-foco-depois='[data-teste="busca-salva"][aria-pressed="true"]'
          onClick=${() => acoes.abrirFolha("salvar-busca")}
          data-teste="salvar-esta-busca"
          >Salvar esta busca<//
        >`
      : null}
    ${buscas.map(
      (busca) => html`<${Chip}
        key=${busca.id}
        ativo=${busca.id === buscaAtivaId}
        onClick=${() => acoes.aplicarBusca(busca.id)}
        data-teste="busca-salva"
        ><span class="explorar-busca-nome">${busca.nome}</span><//
      >`,
    )}
    ${buscas.length ? html`<a class="explorar-gerenciar" href=${hrefDe("buscas")}>Gerenciar</a>` : null}
  </div>`;
}

/* ------------------------------------------------------------------ resultados */

function BarraDeResultados() {
  const { dados, resultados, ordenacao, visao, filtro, acoes } = usarEstado();
  // Sem imóvel nenhum na base, o aviso no lugar da lista já diz tudo. Com a busca vazia por causa dos filtros,
  // a barra fica: é por ela que se troca entre a lista e o mapa, onde se muda a cidade, a região ou a distância.
  if (dados.fase !== "ok" || (resultados.length === 0 && filtroEhPadrao(filtro))) return null;
  return html`<div class="explorar-barra">
    <h2 class="explorar-contagem" tabindex="-1" data-foco-de-volta data-teste="contagem-resultados"><span role="status">${resultados.length === 0 ? "Nenhum imóvel" : plural(resultados.length, "imóvel", "imóveis")}</span></h2>
    ${resultados.length === 0
      ? null
      : html`<button
          type="button"
          class="explorar-ordem"
          aria-haspopup="dialog"
          data-teste="ordenar"
          onClick=${() => acoes.abrirFolha("ordenar")}
        >
          <${Icone} nome="ordenar" tamanho=${20} />
          <span><span class="so-leitor">Ordenar por: </span>${rotuloOrdenacao(ordenacao, { curto: true })}</span>
        </button>`}
    <${Segmentado} compacto=${true} rotulo="Modo de exibição" opcoes=${VISOES} valor=${visao} aoMudar=${acoes.definirVisao} data-teste="visao" />
  </div>`;
}

/** O que está na lista quando nenhum filtro foi escolhido, e o caminho para as palavras dos cartões. */
function LinhaDeApoio() {
  const { dados, resultados, filtro, buscaAtivaId, acoes } = usarEstado();
  if (dados.fase !== "ok" || resultados.length === 0) return null;
  const padrao = buscaAtivaId === null && filtroEhPadrao(filtro);
  return html`<p class="explorar-apoio">
    ${padrao
      ? html`<span data-teste="filtro-padrao"
          >Filtro padrão: todos os rurais, sem terrenos e sem leilões encerrados ou suspensos.${" "}</span
        >`
      : null}
    <button type="button" class="explorar-entenda" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("explorar-termos")} data-teste="entender-termos">
      <span>Entenda os termos</span>
    </button>
  </p>`;
}

function AvisoDaLista({ texto, botao, aoAcionar, teste }) {
  const acionar = () => {
    aoAcionar();
    focarContagem();
  };
  return html`<p class="explorar-aviso" data-teste=${teste}>
    <span>${texto}</span>${" "}
    <button type="button" class="explorar-entenda" onClick=${acionar} data-teste=${`${teste}-acao`}><span>${botao}</span></button>
  </p>`;
}

/** O que entrou na lista sem o dado filtrado e o que ficou de fora por pouco na distância. */
function AvisosDaLista({ incompletos }) {
  const { dados, filtro, agora, acoes } = usarEstado();
  const alem = useMemo(
    () => (dados.fase === "ok" ? poucoAlemDaDistancia(dados.imoveis, filtro, agora) : null),
    [dados.fase, dados.imoveis, filtro, agora],
  );
  if (dados.fase !== "ok" || (!incompletos && !alem)) return null;
  // Pelo desfazer das trocas de busca: o aviso sai da tela se a pessoa mudar outro filtro em seguida.
  const esconder = () => acoes.trocarFiltroComDesfazer({ ...filtro, incluir_incompletos: false }, "Anúncios incompletos escondidos");
  return html`<div class="explorar-avisos">
    ${incompletos
      ? html`<${AvisoDaLista} texto=${incompletos} botao="Esconder incompletos" aoAcionar=${esconder} teste="incompletos" />`
      : null}
    ${alem
      ? html`<${AvisoDaLista}
          texto=${`Mais ${plural(alem.total, "imóvel", "imóveis")} um pouco além de ${numero(alem.limite)} km (até ${numero(alem.ate)} km).`}
          botao=${`Ver até ${numero(alem.ate)} km`}
          aoAcionar=${() => acoes.definirFiltro({ ...filtro, dist_max_km: alem.ate })}
          teste="alem-da-distancia"
        />`
      : null}
  </div>`;
}

/** Lista vazia: diz o motivo e oferece as saídas que de fato trazem resultados. */
function SemResultados() {
  const { dados, filtro, agora, nomeMunicipio, acoes } = usarEstado();
  const saidas = useMemo(() => saidasDoFiltro(dados.imoveis, filtro, agora), [dados.imoveis, filtro, agora]);
  if (filtroEhPadrao(filtro)) {
    return html`<${EstadoVazio}
      icone="casa-campo"
      titulo="Nenhum imóvel em aberto por enquanto"
      texto="Quando a próxima coleta encontrar leilões rurais, eles aparecem aqui."
      acao=${{ rotulo: "Procurar de novo", icone: "atualizar", variante: "secundario", aoAcionar: acoes.recarregarDados }}
    />`;
  }
  return html`<${EstadoVazio}
    icone="busca"
    titulo="Nenhum imóvel com esses critérios"
    texto=${saidas.length ? "Tire um critério para ver mais:" : "Tire alguns filtros para ver mais resultados."}
    acao=${{ rotulo: "Limpar filtros", aoAcionar: acoes.limparFiltro }}
  >
    ${saidas.length
      ? html`<div class="chips explorar-saidas">
          ${saidas.map(({ so, sem, total }) => {
            const nome = descreverFiltro(so, { nomeMunicipio }).join(" · ");
            // O número é o que a busca passa a ter sem o critério, e não o que o critério tem: o texto diz o
            // efeito do toque ("Tirar Bauru: 17 imóveis"), para não parecer que Bauru tem 17 imóveis.
            return html`<button type="button" key=${nome} class="chip chip-remover" onClick=${() => acoes.definirFiltro(sem)} data-teste="saida">
              <span>Tirar ${nome}: <span class="explorar-saida-total">${plural(total, "imóvel", "imóveis")}</span></span>
              <${Icone} nome="fechar" tamanho=${16} />
            </button>`;
          })}
        </div>`
      : null}
  <//>`;
}

let moduloDoMapa = null;

/** O mapa é carregado na primeira vez que é aberto. Se o módulo não vier, fica o aviso com a lista. */
function Mapa({ imoveis, vazio }) {
  const { acoes } = usarEstado();
  const [estado, definirEstado] = useState(moduloDoMapa ? "pronto" : "carregando");

  useEffect(() => {
    if (moduloDoMapa) return undefined;
    let vivo = true;
    import("./explorar-mapa.js")
      .then((modulo) => {
        if (typeof modulo.default !== "function") throw new Error("explorar-mapa.js sem componente padrão");
        moduloDoMapa = modulo.default;
        if (vivo) definirEstado("pronto");
      })
      .catch(() => {
        if (vivo) definirEstado("ausente");
      });
    return () => {
      vivo = false;
    };
  }, []);

  if (estado === "pronto") return html`<${moduloDoMapa} imoveis=${imoveis} vazio=${vazio} />`;
  if (estado === "carregando") {
    return html`<div class="esqueleto explorar-mapa-carregando" role="status"><span class="so-leitor">Carregando o mapa</span></div>`;
  }
  return html`<${EstadoVazio}
    icone="mapa"
    titulo="O mapa não carregou"
    texto="Confira a conexão e abra o app de novo. Na lista, cada cartão mostra a posição do município."
    acao=${{ rotulo: "Ver em lista", icone: "lista", aoAcionar: () => acoes.definirVisao("lista") }}
    data-teste="mapa-indisponivel"
  />`;
}

function Resultados({ imoveis }) {
  const { dados, resultados, visao, filtro } = usarEstado();
  if (dados.fase === "carregando") return html`<${EsqueletoGrade} />`;
  if (dados.fase === "erro") return html`<${ErroDosDados} />`;
  // No mapa a busca vazia não tira o mapa da tela: é nele que se muda a cidade, a região ou a distância.
  if (visao === "mapa" && (resultados.length > 0 || !filtroEhPadrao(filtro))) {
    return html`<${Mapa} imoveis=${resultados} vazio=${html`<${SemResultados} />`} />`;
  }
  if (resultados.length === 0) return html`<${SemResultados} />`;
  return html`<${GradeImoveis} imoveis=${imoveis} />`;
}

/* ------------------------------------------------------------------ tela */

/** Tempo depois de uma troca da lista em que um toque ainda é sobra do gesto anterior. */
const ESPERA_DO_TOQUE_MS = 400;

/**
 * Toque duplo em um critério: o primeiro muda a lista e o segundo cairia no cartão que surgiu no mesmo lugar.
 * Logo depois da troca, toques em cartões e no mapa não valem; o teclado (detail 0) continua valendo.
 */
function usarGuardaDeToque(filtro, ordenacao) {
  const trocou = useRef({ filtro, ordenacao, em: -Infinity });
  useLayoutEffect(() => {
    const t = trocou.current;
    if (t.filtro === filtro && t.ordenacao === ordenacao) return;
    trocou.current = { filtro, ordenacao, em: performance.now() };
  }, [filtro, ordenacao]);
  return (evento) => {
    if (evento.detail === 0 || performance.now() - trocou.current.em > ESPERA_DO_TOQUE_MS) return;
    // No modo de regiões do mapa nada muda de lugar: tocar em uma região logo depois da outra vale.
    if (!evento.target.closest?.('.cartao, .mapa-quadro:not([data-modo="regioes"]), .mapa-linha')) return;
    evento.preventDefault();
    evento.stopPropagation();
  };
}

/**
 * Mudou o filtro ou a ordem com a lista rolada: volta ao começo dos resultados, logo abaixo do topo fixo.
 * No mapa a página fica onde está: quem escolhe a cidade, a região ou a distância está olhando para ele.
 */
function usarVoltaAoComeco(marca, filtro, ordenacao, noMapa) {
  const anterior = useRef({ filtro, ordenacao });
  useLayoutEffect(() => {
    if (anterior.current.filtro === filtro && anterior.current.ordenacao === ordenacao) return;
    anterior.current = { filtro, ordenacao };
    if (noMapa) return;
    const area = marca.current?.closest("[data-rolagem]");
    if (!area) return;
    const comeco = marca.current.getBoundingClientRect().bottom - area.getBoundingClientRect().top + area.scrollTop;
    if (area.scrollTop > comeco) area.scrollTop = comeco;
  }, [filtro, ordenacao]);
}

/**
 * A altura do topo fixo vai para o CSS (--explorar-topo): o que recebe o foco pelo teclado rola para baixo
 * dele, e não para trás (scroll-margin-top, em css/tela-explorar.css).
 */
function usarAlturaDoTopo(marca) {
  useLayoutEffect(() => {
    const tela = marca.current?.closest(".tela-explorar");
    const topo = tela?.querySelector(".explorar-topo");
    if (!tela || !topo) return undefined;
    let anotada = "";
    const medir = () => {
      const altura = `${Math.ceil(topo.getBoundingClientRect().height)}px`;
      if (altura === anotada) return;
      anotada = altura;
      tela.style.setProperty("--explorar-topo", altura);
    };
    medir();
    const vigia = typeof ResizeObserver === "function" ? new ResizeObserver(medir) : null;
    vigia?.observe(topo);
    return () => {
      vigia?.disconnect();
      tela.style.removeProperty("--explorar-topo");
    };
  }, []);
}

export default function TelaExplorar() {
  const { dados, resultados, filtro, ordenacao, visao, agora, acoes } = usarEstado();
  const marca = useRef(null);
  usarAlturaDoTopo(marca);
  usarVoltaAoComeco(marca, filtro, ordenacao, visao === "mapa");
  // Ao abrir o mapa, a barra de resultados sobe para junto do topo fixo: sobra a tela toda para ele.
  const visaoAnterior = useRef(visao);
  useLayoutEffect(() => {
    if (visaoAnterior.current === visao) return;
    visaoAnterior.current = visao;
    if (visao === "mapa") pedirMapaNoAlto(marca.current);
    else cancelarMapaNoAlto();
  }, [visao]);
  const guardarToque = usarGuardaDeToque(filtro, ordenacao);
  const { completos, incompletos, texto } = useMemo(
    () => separarIncompletos(resultados, filtro, agora),
    [resultados, filtro, agora],
  );
  // Só na ordem de relevância: quem não informa o dado filtrado vem depois. Nas outras, vale a ordem pedida.
  const imoveis = useMemo(
    () => (incompletos.length && ordenacao === "relevancia" ? [...completos, ...incompletos] : resultados),
    [completos, incompletos, resultados, ordenacao],
  );
  const atualizado = dataHoraBreve(dados.meta?.gerado_em);
  // A chave por fase troca o invólucro quando os dados chegam: se ele ficasse, o navegador se ancoraria nele e
  // somaria à rolagem restaurada a altura do que aparece acima da lista.
  return html`<header class="explorar-marca" ref=${marca}>
      <h1 class="explorar-nome">Garimpo Rural</h1>
      <p class="explorar-atualizado" data-teste="atualizado">
        ${atualizado ? `Atualizado em ${atualizado}` : "Leilões rurais em São Paulo"}
      </p>
    </header>
    <div class="explorar-topo">
      <${PilulaDeBusca} />
      <${BarraDeCategorias} />
    </div>
    ${dados.meta?.exemplo === true
      ? html`<p class="faixa faixa-ouro explorar-exemplo" data-teste="faixa-exemplo">
          <${Icone} nome="info" tamanho=${20} />
          <span>Dados de demonstração: os imóveis abaixo são fictícios.</span>
        </p>`
      : null}
    <${LeiloesProximos} />
    <${BuscasSalvas} />
    <${BarraDeResultados} />
    <${LinhaDeApoio} />
    <${AvisosDaLista} incompletos=${texto} />
    <div key=${dados.fase} onClickCapture=${guardarToque}><${Resultados} imoveis=${imoveis} /></div>
    ${dados.fase === "ok" && visao === "lista" && resultados.length > 0
      ? html`<div class="explorar-flutuante">
          <button
            type="button"
            class="explorar-ver-mapa"
            data-teste="buscar-no-mapa"
            onClick=${(evento) => {
              // O botão some ao abrir o mapa: o foco do teclado segue na contagem, logo acima dele.
              focarContagem(evento.currentTarget);
              acoes.definirVisao("mapa");
            }}
          >
            <${Icone} nome="mapa" tamanho=${20} /><span>Buscar no mapa</span>
          </button>
        </div>`
      : null}`;
}
