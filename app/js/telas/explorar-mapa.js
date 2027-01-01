/**
 * Visão de mapa da tela Explorar: busca no mapa (cidade, regiões e distância da capital), bolhas por
 * município sobre a malha do estado e, abaixo, a mesma informação em lista. Carregada sob demanda por
 * telas/explorar.js, que passa os imóveis já filtrados.
 *
 * O local escolhido no mapa é o do filtro em uso: a área da busca fica destacada (o resto do estado,
 * esmaecido) e o mapa a enquadra. Tocar em qualquer cidade abre a folha dela, com "buscar só aqui" e
 * "buscar na região". No modo de regiões, o toque põe ou tira a região da busca.
 */
import { html, useEffect, useLayoutEffect, useMemo, useRef, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { carregarMapa, mapaCarregado } from "../nucleo/mapa.js";
import { numero, plural } from "../dominio/formato.js";
import { Botao } from "../ui/Botao.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { Icone } from "../ui/icones.js";
import { contornoDe, divisasEntre, emLinhasContinuas, formasDe, lugarDoGrupo, municipioEm } from "./explorar/mapa-area.js";
import { BuscaNoMapa } from "./explorar/mapa-busca.js";
import {
  alternar,
  chaveDoLocal,
  contagensDoMapa,
  lugaresAlemDoLimite,
  notaDaRegiao,
  regioesDoEstado,
  temLocal,
  testeDeArea,
} from "./explorar/mapa-busca-calculo.js";
import { agruparPorMunicipio } from "./explorar/mapa-calculo.js";
import { existeNaMalha } from "./explorar/mapa-folha.js";
import { Quadro } from "./explorar/mapa-quadro.js";
import { acompanharRolagemPedida, atenderMapaNoAlto, ignorarToquesPorUmInstante } from "./explorar/rolar.js";

const PRIMEIROS = 8;
/** Depois de a folha da cidade abrir, os toques não valem por este tempo: é o segundo de um toque duplo lento. */
const GUARDA_DA_FOLHA_MS = 500;
/** Uma lista só, para o quadro não se redesenhar à toa no modo de regiões. */
const SEM_PONTOS = [];
const ID_LEGENDA = "mapa-legenda";

function usarMalha() {
  const [mapa, definirMapa] = useState(() => mapaCarregado());
  const [fase, definirFase] = useState(mapa ? "ok" : "carregando");
  const [tentativa, definirTentativa] = useState(0);
  useEffect(() => {
    if (mapa) return undefined;
    let vivo = true;
    definirFase("carregando");
    carregarMapa().then((pronto) => {
      if (!vivo) return;
      if (pronto) definirMapa(pronto);
      definirFase(pronto ? "ok" : "erro");
    });
    return () => {
      vivo = false;
    };
  }, [tentativa]);
  return { mapa, fase, repetir: () => definirTentativa((n) => n + 1) };
}

function ListaDeMunicipios({ grupos, aoAbrir }) {
  const [todos, definirTodos] = useState(false);
  const visiveis = todos ? grupos : grupos.slice(0, PRIMEIROS);
  return html`<section class="mapa-lista" aria-labelledby="mapa-lista-titulo">
    <h3 class="titulo-secao mapa-lista-titulo" id="mapa-lista-titulo">Por município</h3>
    <ul>
      ${visiveis.map(
        (g) => html`<li key=${g.ibge}>
          <button
            type="button"
            class="mapa-linha"
            aria-haspopup="dialog"
            data-teste="mapa-municipio-linha"
            data-ibge=${g.ibge}
            onClick=${() => aoAbrir([g.ibge], g.nome)}
          >
            <span class="mapa-linha-nome">${g.nome}</span>
            ${g.km !== null ? html`<span class="mapa-linha-apoio">${numero(Math.round(g.km), 0)} km<span class="so-leitor"> de São Paulo</span></span>` : null}
            <span class="mapa-linha-numero">${g.quantidade}<span class="so-leitor">${g.quantidade === 1 ? " imóvel" : " imóveis"}</span></span>
            <${Icone} nome="seta-direita" tamanho=${18} />
          </button>
        </li>`,
      )}
    </ul>
    ${grupos.length > PRIMEIROS
      ? html`<${Botao} variante="secundario" largo=${true} aria-expanded=${todos ? "true" : "false"} onClick=${() => definirTodos(!todos)} data-teste="mapa-ver-todos">
          ${todos ? "Mostrar menos" : `Ver os ${grupos.length} municípios`}
        <//>`
      : null}
  </section>`;
}

const LEGENDA =
  "Toque no número para ver os imóveis. O número com anel soma municípios vizinhos: o toque aproxima o mapa. " +
  "Toque em qualquer cidade para buscar ali ou na região dela. Círculos tracejados: distância em linha reta da capital.";
const LEGENDA_DAS_REGIOES =
  "Toque em uma região para pôr ou tirar da busca. O número conta os imóveis da região com os outros filtros em uso.";
const LEGENDA_SEM_RESULTADOS = "Toque em qualquer cidade do mapa para buscar ali ou na região dela.";

/** Cantos da caixa, para enquadrar. */
const cantos = ([x0, y0, x1, y1]) => [
  { x: x0, y: y0 },
  { x: x1, y: y1 },
];

/**
 * @param {{imoveis: object[], vazio?: unknown}} props resultados filtrados e ordenados; `vazio` é o que mostrar
 *   abaixo do mapa quando a busca não trouxe nada (o mapa continua, para mudar o local ali mesmo)
 */
export default function MapaDosResultados({ imoveis, vazio = null }) {
  const { dados, filtro, agora, municipios, nomeMunicipio, acoes } = usarEstado();
  const { mapa, fase, repetir } = usarMalha();
  /** Painel aberto na busca: null, "regioes" ou "distancia". */
  const [modo, definirModo] = useState(null);
  /** Distância em prévia enquanto a régua é arrastada (undefined: nenhuma; null: qualquer distância). */
  const [previa, definirPrevia] = useState(undefined);
  // A prévia só vale enquanto a régua é arrastada. Arrastar e voltar ao mesmo valor não gera "change", e a
  // prévia ficaria valendo depois de o limite mudar por outro caminho ("Tirar o limite", a folha de filtros).
  useLayoutEffect(() => definirPrevia(undefined), [filtro.dist_max_km]);
  /** Região que acabou de entrar ou sair da busca: o pé do mapa diz o nome dela. */
  const [tocada, definirTocada] = useState(null);

  // O que há acima do mapa muda de altura com o filtro (avisos, buscas salvas, o painel de regiões). O quadro
  // fica na mesma altura da tela: quem está tocando nas regiões não pode ver o mapa fugir do dedo. O navegador
  // faria algo parecido sozinho (ancoragem da rolagem), mas ao trocar a lista pelo mapa ele devolve a rolagem
  // antiga da lista: aqui a ancoragem fica desligada e a conta é feita a cada mudança de altura da tela.
  // O que há abaixo do mapa também encolhe (a lista de cidades fica menor com menos resultados): com a página
  // rolada até perto do fim, o navegador puxaria a rolagem para trás e o mapa desceria. A tela ganha então, no
  // pé, o espaço que a rolagem em uso pede, e o devolve conforme a pessoa rola de volta. É espaço a mais, e não
  // altura mínima: assim uma mudança de altura acima do mapa continua mudando a altura da tela e sendo vista aqui.
  // Tudo isso só vale com o mapa à vista: metade do quadro ou a barra da busca (em celular deitado o quadro
  // fica abaixo da dobra enquanto a pessoa toca nos chips das regiões). Com a pessoa lá embaixo, na lista de
  // municípios, segurar o quadro deixaria a tela em branco quando a página encolhe: aí a rolagem fica por
  // conta do navegador.
  const raiz = useRef(null);
  useLayoutEffect(() => {
    const area = raiz.current?.closest("[data-rolagem]");
    const tela = raiz.current?.closest(".tela");
    if (!area || !tela) return undefined;
    const ancoragem = area.style.overflowAnchor;
    area.style.overflowAnchor = "none";
    atenderMapaNoAlto(raiz.current);
    const quadroNaTela = () => raiz.current?.querySelector(".mapa-quadro") ?? null;
    const peDaTela = parseFloat(getComputedStyle(tela).paddingBottom) || 0;
    let topo = null;
    /** O que é mantido no lugar: "quadro", "barra" ou null (nada da busca no mapa à vista). */
    let ancora = null;
    let alturaDaTela = null;
    let calco = 0;
    /** Dá à tela o espaço no pé que falta para a rolagem pedida caber, ou tira o que sobra. */
    const segurar = (rolagem) => {
      const caixa = tela.getBoundingClientRect();
      const antes = caixa.top - area.getBoundingClientRect().top + area.scrollTop;
      const novo = Math.max(0, Math.ceil(rolagem + area.clientHeight - antes - (caixa.height - calco)));
      if (novo === calco) return;
      calco = novo;
      tela.style.paddingBottom = calco ? `${peDaTela + calco}px` : "";
    };
    const barraNaTela = () => raiz.current?.querySelector(".mapa-busca") ?? null;
    const elementoDa = (qual) => (qual === "quadro" ? quadroNaTela() : qual === "barra" ? barraNaTela() : null);
    /**
     * O que aparece entre o topo fixo e o pé da área de rolagem e, por isso, fica parado quando a página muda de
     * altura: o quadro, com ao menos metade à vista; sem ele, a barra da busca (celular deitado, onde o quadro
     * fica abaixo da tela: os botões e os chips não saem de baixo do dedo); sem os dois, nada.
     */
    const ancoraAVista = (quadro) => {
      const q = quadro?.getBoundingClientRect();
      if (!q || q.height <= 0) return null;
      const a = area.getBoundingClientRect();
      const alto = Math.max(area.querySelector(".explorar-topo")?.getBoundingClientRect().bottom ?? a.top, a.top);
      const visivel = (caixa) => Math.min(caixa.bottom, a.bottom) - Math.max(caixa.top, alto);
      if (visivel(q) >= q.height / 2) return "quadro";
      const barra = barraNaTela()?.getBoundingClientRect();
      return barra && barra.height > 0 && visivel(barra) > 0 ? "barra" : null;
    };
    // Chamada depois de toda mudança no espaço do pé: uma altura diferente da anotada é, então, conteúdo que mudou.
    const anotar = () => {
      const quadro = quadroNaTela();
      ancora = ancoraAVista(quadro);
      topo = (elementoDa(ancora) ?? quadro)?.getBoundingClientRect().top ?? null;
      alturaDaTela = tela.getBoundingClientRect().height;
    };
    const aoRolar = () => {
      // Com a altura da tela mudada, esta rolagem pode ser o navegador recuando porque a página encolheu, e
      // não a pessoa rolando: o lugar anotado do quadro fica como está, para firmar() devolvê-lo logo a seguir.
      if (alturaDaTela !== null && Math.abs(tela.getBoundingClientRect().height - alturaDaTela) >= 0.5) return;
      if (calco) segurar(area.scrollTop);
      anotar();
    };
    const firmar = () => {
      const quadro = quadroNaTela();
      const preso = elementoDa(ancora);
      if (quadro && topo !== null && !preso) {
        // Mapa e barra fora da vista: nada a segurar. Se foi o conteúdo que mudou de altura, o espaço do pé sai inteiro
        // e o navegador acomoda a rolagem no fim da página; se foi só o próprio espaço diminuindo enquanto a
        // pessoa rola de volta, ele continua acompanhando a rolagem.
        const mudouOConteudo = alturaDaTela === null || Math.abs(tela.getBoundingClientRect().height - alturaDaTela) >= 0.5;
        if (calco) segurar(mudouOConteudo ? 0 : area.scrollTop);
      } else if (quadro && topo !== null) {
        const desvio = preso.getBoundingClientRect().top - topo;
        if (Math.abs(desvio) >= 0.5) {
          // A rolagem de destino é lida antes: tirar o espaço do pé pode fazer o navegador recuar a rolagem atual.
          const destino = area.scrollTop + desvio;
          segurar(destino);
          area.scrollTop = destino;
        } else if (calco) {
          segurar(area.scrollTop);
        }
      }
      anotar();
    };
    anotar();
    // Rolagem pedida pelo app (abrir "Regiões" ou "Distância" sobe os botões para junto do topo fixo): ela vale
    // como o novo lugar do quadro. Sem isso, firmar() a desfaria ao ver o quadro fora do lugar anotado.
    const deixarDeAcompanhar = acompanharRolagemPedida({ antes: segurar, depois: anotar });
    area.addEventListener("scroll", aoRolar, { passive: true });
    const vigia = typeof ResizeObserver === "function" ? new ResizeObserver(firmar) : null;
    vigia?.observe(tela);
    return () => {
      deixarDeAcompanhar();
      area.style.overflowAnchor = ancoragem;
      tela.style.paddingBottom = "";
      area.removeEventListener("scroll", aoRolar);
      vigia?.disconnect();
    };
  }, []);

  const { grupos, semMunicipio } = useMemo(
    () =>
      agruparPorMunicipio(imoveis, {
        nomeMunicipio,
        kmMunicipio: (ibge) => municipios?.porIbge.get(ibge)?.dist_capital_km,
        existe: mapa ? (ibge) => mapa.porIbge.has(ibge) : existeNaMalha,
      }),
    [imoveis, municipios, nomeMunicipio, mapa],
  );
  const pontos = useMemo(() => {
    if (!mapa) return [];
    const noMapa = (grupo) => ({ ...grupo, x: mapa.porIbge.get(grupo.ibge).x, y: mapa.porIbge.get(grupo.ibge).y });
    // A cidade escolhida que não tem imóvel nesta busca entra com zero: só o contorno não diria qual cidade é.
    const comImoveis = new Set(grupos.map((g) => g.ibge));
    const vazias = filtro.municipios
      .filter((ibge) => !comImoveis.has(ibge) && mapa.porIbge.has(ibge))
      .map((ibge) => ({ ibge, nome: nomeMunicipio(ibge) ?? `Município ${ibge}`, km: municipios?.porIbge.get(ibge)?.dist_capital_km ?? null, quantidade: 0 }));
    return [...grupos, ...vazias].map(noMapa);
  }, [grupos, mapa, filtro.municipios, municipios, nomeMunicipio]);
  const abrirFolha = (carga) => {
    // A folha sobe para debaixo do dedo: o segundo toque de um toque duplo não abre um imóvel dela.
    ignorarToquesPorUmInstante(GUARDA_DA_FOLHA_MS);
    acoes.abrirFolha("mapa-municipio", carga);
  };
  const abrir = (ibges, titulo) => abrirFolha({ ibges, titulo });

  /* ---- busca no mapa */
  const regioes = useMemo(() => regioesDoEstado(municipios), [municipios]);
  const contagens = useMemo(() => contagensDoMapa(dados.imoveis, filtro, agora), [dados.imoveis, filtro, agora]);
  // O local como está valendo no desenho: o do filtro, com a distância da régua enquanto ela é arrastada.
  const local = previa === undefined ? filtro : { ...filtro, dist_max_km: previa };
  const chaveLocal = chaveDoLocal(local);
  const area = useMemo(() => {
    if (!mapa || !municipios || !temLocal(local)) return null;
    const teste = testeDeArea(local);
    const dentro = (ibge) => teste(municipios.porIbge.get(ibge));
    const dentroDaMalha = mapa.formas.filter((f) => dentro(f.i)).map((f) => f.i);
    // Só com a distância, o círculo do raio já desenha o limite: o contorno dos municípios ao lado dele seria ruído.
    const comLugares = local.municipios.length > 0 || local.mesorregioes.length > 0;
    // Cidade ou região escolhida que fica inteira além do limite de distância: nada dela entra na busca, mas
    // ela continua desenhada (em traço interrompido) e enquadrada, para a pessoa ver do que o aviso fala.
    const alem = new Set(lugaresAlemDoLimite(local, municipios, regioes));
    const alemDaMalha = mapa.formas.filter((f) => alem.has(f.i)).map((f) => f.i);
    const naMalha = [...dentroDaMalha, ...alemDaMalha];
    return {
      fora: formasDe(mapa, (ibge) => !dentro(ibge)),
      contorno: comLugares ? contornoDe(mapa, dentro) : "",
      alem: alemDaMalha.length ? emLinhasContinuas(contornoDe(mapa, (ibge) => alem.has(ibge))) : "",
      lugar: lugarDoGrupo(mapa, naMalha),
      // As sedes dos municípios da área: o enquadramento desvia dos botões de zoom também por elas.
      sedes: naMalha.map((ibge) => ({ x: mapa.porIbge.get(ibge).x, y: mapa.porIbge.get(ibge).y })),
    };
  }, [mapa, municipios, regioes, chaveLocal]);
  const divisas = useMemo(
    () => (mapa && municipios && modo === "regioes" ? divisasEntre(mapa, (ibge) => municipios.porIbge.get(ibge)?.mesorregiao) : ""),
    [mapa, municipios, modo],
  );
  const regioesNoMapa = useMemo(() => {
    if (!mapa || modo !== "regioes") return null;
    return regioes
      .map((r) => ({ regiao: r, lugar: lugarDoGrupo(mapa, r.ibges) }))
      .filter((r) => r.lugar)
      .map(({ regiao, lugar }) => ({
        chave: regiao.nome,
        nome: regiao.curto,
        x: lugar.x,
        y: lugar.y,
        alternativas: lugar.alternativas,
        quantidade: contagens.porRegiao.get(regiao.nome) ?? 0,
        ativa: filtro.mesorregioes.includes(regiao.nome),
      }));
  }, [mapa, modo, regioes, contagens, filtro.mesorregioes]);
  const enquadre = useMemo(() => {
    if (!mapa) return null;
    if (modo === "regioes") return { chave: "estado", pontos: cantos([0, 0, mapa.largura, mapa.altura]) };
    if (area?.lugar) return { chave: chaveLocal, pontos: cantos(area.lugar.caixa), descobertos: area.sedes };
    return null;
  }, [mapa, modo, area, chaveLocal]);

  const alternarRegiao = (nome) => {
    definirTocada(nome);
    acoes.definirFiltro({ ...filtro, mesorregioes: alternar(filtro.mesorregioes, nome) });
  };
  // A nota vale enquanto o painel de regiões está aberto e a região continua existindo.
  const regiaoTocada = modo === "regioes" && tocada ? regioes.find((r) => r.nome === tocada) : null;
  // Pé do quadro: a região que acabou de entrar ou sair; fora do modo de regiões, a busca que não trouxe nada
  // (a contagem fica na barra de resultados, que pode estar rolada para fora da tela).
  // Com o painel aberto, a barra de resultados fica atrás do topo fixo: a nota diz também o total da busca.
  const nota = regiaoTocada
    ? notaDaRegiao(regiaoTocada, filtro, contagens.porRegiao.get(regiaoTocada.nome) ?? 0, imoveis.length)
    : modo !== "regioes" && imoveis.length === 0
      ? "Nenhum imóvel nesta busca"
      : "";

  const tocarNaTerra = (ponto) => {
    const forma = mapa ? municipioEm(mapa, ponto.x, ponto.y) : null;
    if (!forma) return;
    const municipio = municipios?.porIbge.get(forma.i);
    if (modo === "regioes") {
      if (municipio?.mesorregiao) alternarRegiao(municipio.mesorregiao);
      return;
    }
    abrir([forma.i], municipio?.nome ?? nomeMunicipio(forma.i) ?? "Município");
  };

  return html`<div class="mapa-visao" data-teste="mapa" ref=${raiz}>
    <div class="mapa-coluna">
      <${BuscaNoMapa}
        modo=${modo}
        aoMudarModo=${definirModo}
        aoAlternarRegiao=${alternarRegiao}
        regiaoTocada=${regiaoTocada}
        regioes=${regioes}
        contagens=${contagens}
        total=${imoveis.length}
        previa=${previa}
        aoPrever=${definirPrevia}
      />
      ${fase === "carregando"
        ? html`<div class="mapa-quadro mapa-carregando esqueleto" role="status"><span class="so-leitor">Carregando o mapa</span></div>`
        : null}
      ${fase === "erro"
        ? html`<div class="mapa-quadro mapa-com-erro" data-teste="mapa-erro">
            <${EstadoVazio}
              icone="alerta"
              titulo="Não foi possível desenhar o mapa"
              texto="A lista por município continua funcionando."
              acao=${{ rotulo: "Tentar de novo", icone: "atualizar", variante: "secundario", aoAcionar: repetir }}
            />
          </div>`
        : null}
      ${fase === "ok"
        ? html`<${Quadro}
              mapa=${mapa}
              pontos=${modo === "regioes" ? SEM_PONTOS : pontos}
              aoAbrir=${abrir}
              idDescricao=${ID_LEGENDA}
              area=${area}
              raioKm=${local.dist_max_km}
              divisas=${divisas}
              regioes=${regioesNoMapa}
              enquadre=${enquadre}
              nota=${nota}
              aoTocarNaRegiao=${alternarRegiao}
              aoTocarNaTerra=${tocarNaTerra}
            />
            <p class="mapa-legenda" id=${ID_LEGENDA}>
              ${modo === "regioes" ? LEGENDA_DAS_REGIOES : imoveis.length === 0 ? LEGENDA_SEM_RESULTADOS : LEGENDA}
            </p>`
        : null}
      ${semMunicipio
        ? html`<button
            type="button"
            class="mapa-linha mapa-sem-municipio"
            aria-haspopup="dialog"
            data-teste="mapa-sem-municipio"
            onClick=${() => abrirFolha({ semMunicipio: true })}
          >
            <${Icone} nome="info" tamanho=${20} />
            <span class="mapa-linha-nome">${plural(semMunicipio, "imóvel", "imóveis")} sem município identificado, fora do mapa</span>
            <${Icone} nome="seta-direita" tamanho=${18} />
          </button>`
        : null}
    </div>
    ${grupos.length ? html`<${ListaDeMunicipios} grupos=${grupos} aoAbrir=${abrir} />` : null}
    ${imoveis.length === 0 && vazio ? html`<div class="mapa-vazio" data-teste="mapa-vazio">${vazio}</div>` : null}
  </div>`;
}
