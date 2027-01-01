/**
 * Quadro do mapa: malha do estado, círculos de distância, bolhas por município e botões de zoom. Para a
 * busca no mapa, desenha também a área da busca (o resto do estado fica esmaecido), o raio escolhido a
 * partir da capital e, no modo de regiões, as divisas e os nomes das regiões.
 *
 * Desempenho: a malha é desenhada uma vez (um caminho só). Arrastar e aproximar mudam apenas a
 * transformação do grupo SVG e da camada das bolhas, direto no elemento e no máximo uma vez por quadro de
 * animação. O Preact só redesenha as bolhas quando a escala muda de nível, e os rótulos quando o mapa para.
 */
import { html, useEffect, useLayoutEffect, useMemo, useRef, useState } from "../../lib/preact-htm.js";
import { estadoInteiro } from "../../nucleo/mapa.js";
import { plural } from "../../dominio/formato.js";
import { Icone } from "../../ui/icones.js";
import { classes, memo } from "../../ui/util.js";
import { rotulosDasRegioes } from "./mapa-area.js";
import { ligarGestos } from "./mapa-gestos.js";
import {
  ESCALA_DE_ENQUADRE,
  ESCALA_MAXIMA,
  RAIOS_KM,
  aproximarEm,
  cabeNaVertical,
  caixaDaCapital,
  enquadrar,
  escalaDaBolha,
  escalaDoNivel,
  escalaMinima,
  juntarBolhas,
  limitarVista,
  lugarDaBolha,
  nivelDaEscala,
  nomeDaBolha,
  nomesSemColisao,
  rotulosDosCirculos,
  desviosDosNomes,
  caixasDosNomes,
  vistaDoAgrupamento,
  vistaSemBolhaCoberta,
} from "./mapa-calculo.js";

const DURACAO = 260;
/** Durante um gesto as bolhas são reagrupadas no máximo a cada tantos ms; ao parar, sempre. */
const INTERVALO_DE_NIVEL = 140;
const PASSO_DO_ZOOM = 1.8;

/** Última posição do mapa nesta visita: ao voltar do detalhe com os mesmos resultados, ele está onde ficou. */
let ultimaVista = null;

/* ------------------------------------------------------------------ camadas */

const Malha = memo(function Malha({ mapa, destaque, area, raioKm, divisas, semCirculos }) {
  return html`<path class="mapa-terra" d=${estadoInteiro(mapa).formas} />
    <path class="mapa-com-imoveis" d=${destaque} />
    ${area?.fora ? html`<path class="mapa-fora" d=${area.fora} />` : null}
    ${divisas ? html`<path class="mapa-divisas" d=${divisas} />` : null}
    ${semCirculos
      ? null
      : RAIOS_KM.map(
          (km) => html`<circle key=${km} class="mapa-circulo" cx=${mapa.capital.x} cy=${mapa.capital.y} r=${km / mapa.kmPorUnidade} />`,
        )}
    ${area?.contorno ? html`<path class="mapa-area" d=${area.contorno} />` : null}
    ${area?.alem ? html`<path class="mapa-area mapa-area-alem" d=${area.alem} />` : null}
    ${raioKm
      ? html`<circle class="mapa-raio" cx=${mapa.capital.x} cy=${mapa.capital.y} r=${raioKm / mapa.kmPorUnidade} data-km=${raioKm} />`
      : null}`;
});

/** Canto do quadro tomado pelos botões de zoom (três de 44 px, com 10 px de margem e folga). */
const CONTROLES = { largura: 62, altura: 150 };

/** Posição na malha dos elementos de tamanho fixo; `posicionar` os põe no lugar a cada mudança de escala. */
const posicao = (p) => ({ "data-x": p.x, "data-y": p.y });

function descricao(bolha) {
  const quantos = bolha.quantidade === 0 ? "nenhum imóvel nesta busca" : plural(bolha.quantidade, "imóvel", "imóveis");
  return `${lugarDaBolha(bolha)}: ${quantos}${bolha.membros.length > 1 ? ". Aproximar" : ""}`;
}

/** As bolhas ficam fora da ordem do Tab: a lista de municípios abaixo do mapa tem os mesmos caminhos. */
const Bolhas = memo(function Bolhas({ bolhas, nomes, desvios, aoTocar }) {
  return bolhas.map((bolha) => {
    const { faixa } = escalaDaBolha(bolha.quantidade);
    return html`<button
      type="button"
      key=${bolha.ibge}
      class=${classes("mapa-bolha", `mapa-bolha-${faixa}`, bolha.membros.length > 1 && "mapa-bolha-varios", bolha.quantidade === 0 && "mapa-bolha-vazia")}
      ...${posicao(bolha)}
      tabindex="-1"
      aria-label=${descricao(bolha)}
      data-teste="mapa-bolha"
      data-ibge=${bolha.ibge}
      data-municipios=${bolha.membros.length}
      onClick=${() => aoTocar(bolha)}
    >
      <span class="mapa-bolha-disco">${bolha.quantidade}</span>
      ${nomes.has(bolha.ibge) && desvios[bolha.ibge] !== null
        ? html`<span class=${`mapa-bolha-nome mapa-nome-${nomes.get(bolha.ibge)}`} style=${{ "--desvio": `${desvios[bolha.ibge] ?? 0}px` }}>${nomeDaBolha(bolha)}</span>`
        : null}
    </button>`;
  });
});

/** No limite do zoom o botão fica esmaecido, mas continua focável: quem usa o teclado não perde o lugar. */
function BotaoDoMapa({ rotulo, limite = false, onClick, teste, children }) {
  return html`<button
    type="button"
    class="mapa-controle"
    aria-label=${rotulo}
    title=${rotulo}
    aria-disabled=${limite ? "true" : undefined}
    data-teste=${teste}
    onClick=${limite ? undefined : onClick}
  >${children}</button>`;
}

/* ------------------------------------------------------------------ quadro */

function semMovimento() {
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * @param {object} props
 * @param {object} props.mapa malha pronta (nucleo/mapa.js)
 * @param {Array<{ibge: number, nome: string, quantidade: number, x: number, y: number}>} props.pontos
 * @param {(ibges: number[], titulo: string) => void} props.aoAbrir
 * @param {string} props.idDescricao id do texto que explica o mapa
 * @param {{fora: string, contorno: string, alem?: string} | null} [props.area] área da busca: o que fica fora dela, o
 *   contorno e, em `alem`, o contorno dos lugares escolhidos que ficam inteiros além do limite de distância
 * @param {number | null} [props.raioKm] raio escolhido a partir da capital
 * @param {string} [props.divisas] divisas entre regiões (modo de regiões)
 * @param {Array<{chave: string, nome: string, x: number, y: number, quantidade: number, ativa: boolean}> | null} [props.regioes]
 *   regiões a nomear no mapa (modo de regiões); com elas, as bolhas e os rótulos de distância saem
 * @param {{chave: string, pontos: Array<{x: number, y: number}>, maxima?: number, descobertos?: Array<{x: number, y: number}>} | null} [props.enquadre]
 *   descobertos: pontos que o enquadramento automático não deixa debaixo dos botões de zoom
 *   o que enquadrar no lugar dos resultados; a vista muda quando a chave muda
 * @param {string} [props.nota] frase curta no pé do quadro (a região que acabou de entrar ou sair da busca)
 * @param {((ponto: {x: number, y: number}) => void) | null} [props.aoTocarNaTerra] toque simples fora das bolhas,
 *   em unidades da malha. Com as regiões no mapa o toque vale na hora; sem elas, espera o toque duplo.
 * @param {((chave: string) => void) | null} [props.aoTocarNaRegiao] toque no rótulo de uma região
 */
export function Quadro({ mapa, pontos, aoAbrir, idDescricao, area = null, raioKm = null, divisas = "", regioes = null, enquadre = null, nota = "", aoTocarNaTerra = null, aoTocarNaRegiao = null }) {
  const refQuadro = useRef(null);
  const refGrupo = useRef(null);
  const refSobre = useRef(null);
  /** O que muda a cada quadro de animação fica fora do estado do Preact. */
  const vivo = useRef({
    vista: null,
    quadro: null,
    automatica: true, // ninguém mexeu ainda: ao mudar de tamanho, enquadra de novo
    pedido: 0,
    animacao: 0,
    espera: 0,
    nivelEm: -Infinity,
    fixos: [],
    escalaPosta: 0,
  }).current;
  const [nivel, definirNivel] = useState(null);
  const [parada, definirParada] = useState(null);

  // A cidade escolhida que entra com zero é marcada: quando ela passa a ter imóveis, o destaque e o
  // enquadramento são refeitos mesmo com o conjunto de cidades igual.
  const municipiosComImoveis = useMemo(() => pontos.map((p) => `${p.ibge}${p.quantidade > 0 ? "" : "z"}`).sort().join(","), [pontos]);
  /** Muda quando os resultados ou o alvo do enquadramento mudam: aí o mapa volta a enquadrar. */
  const assinatura = `${municipiosComImoveis}|${enquadre?.chave ?? ""}`;
  const atual = useRef(null);
  atual.current = { mapa, pontos, assinatura, enquadre, aoTocarNaTerra, aoTocarNaRegiao, toqueImediato: Boolean(regioes) };

  /** Operações do mapa: uma referência só durante toda a vida do quadro. */
  const operar = useMemo(() => {
    const desenhar = () => {
      vivo.pedido = 0;
      const { vista, quadro } = vivo;
      if (!vista || !refGrupo.current) return;
      const x = quadro.largura / 2 - vista.cx * vista.escala;
      const y = quadro.altura / 2 - vista.cy * vista.escala;
      refGrupo.current.setAttribute("transform", `matrix(${vista.escala} 0 0 ${vista.escala} ${x} ${y})`);
      refSobre.current.style.transform = `translate(${x}px, ${y}px)`;
      if (vivo.escalaPosta !== vista.escala) posicionar();
    };
    // Um transform por elemento: uma variável CSS herdada pela camada custava dez vezes mais por quadro.
    const posicionar = () => {
      const escala = vivo.vista?.escala;
      if (!escala) return;
      vivo.escalaPosta = escala;
      for (const { el, x, y } of vivo.fixos) {
        el.style.transform = `translate(${(x * escala).toFixed(1)}px, ${(y * escala).toFixed(1)}px) translate(-50%, -50%)`;
      }
    };
    const parar = () => {
      const { vista, quadro } = vivo;
      if (!refQuadro.current) return;
      definirNivel(nivelDaEscala(vista.escala));
      // Com o estado inteiro à vista não há o que arrastar para cima ou para baixo: o gesto rola a página.
      // Também enquanto o enquadramento é o automático (a busca aproximou o mapa, e não a pessoa): o dedo que
      // passa sobre o quadro continua rolando a página, em vez de arrastar a cidade para fora. Pinça, botão de
      // zoom ou arrasto de lado entregam o gesto vertical ao mapa.
      refQuadro.current.style.touchAction = vivo.automatica || cabeNaVertical(vista.escala, atual.current.mapa, quadro) ? "pan-y" : "none";
      refQuadro.current.dataset.escala = vista.escala.toFixed(3);
      ultimaVista = { assinatura: atual.current.assinatura, vista, automatica: vivo.automatica };
      definirParada({ vista, quadro });
    };
    const aplicar = (vista) => {
      vivo.vista = limitarVista(vista, atual.current.mapa, vivo.quadro);
      if (!vivo.pedido) vivo.pedido = requestAnimationFrame(desenhar);
      const agora = performance.now();
      if (agora - vivo.nivelEm >= INTERVALO_DE_NIVEL) {
        vivo.nivelEm = agora;
        definirNivel(nivelDaEscala(vivo.vista.escala));
      }
      clearTimeout(vivo.espera);
      vivo.espera = setTimeout(parar, 90);
    };
    const interromper = () => {
      cancelAnimationFrame(vivo.animacao);
      vivo.animacao = 0;
    };
    const irPara = (alvo, animar = true) => {
      interromper();
      const de = vivo.vista;
      if (!de || !animar || semMovimento()) return aplicar(alvo);
      let inicio = null;
      const passo = (t) => {
        inicio ??= t;
        const p = Math.min(1, (t - inicio) / DURACAO);
        const s = 1 - (1 - p) ** 3;
        const escala = de.escala * (alvo.escala / de.escala) ** s;
        // O centro acompanha a escala: assim o ponto sob o dedo não escorrega durante a animação.
        const w = Math.abs(alvo.escala - de.escala) < 1e-6 ? s : (1 / de.escala - 1 / escala) / (1 / de.escala - 1 / alvo.escala);
        aplicar({ escala, cx: de.cx + (alvo.cx - de.cx) * w, cy: de.cy + (alvo.cy - de.cy) * w });
        vivo.animacao = p < 1 ? requestAnimationFrame(passo) : 0;
      };
      vivo.animacao = requestAnimationFrame(passo);
      return undefined;
    };
    const vistaDosResultados = () => {
      const { mapa: m, pontos: ps, enquadre: alvo } = atual.current;
      const enquadrarEm = (quadro) =>
        alvo?.pontos.length
          ? enquadrar(alvo.pontos, m, quadro, { margem: 22, maxima: alvo.maxima ?? ESCALA_DE_ENQUADRE })
          : enquadrar(ps.length ? [...ps, m.capital] : [], m, quadro);
      // Nem bolha nem parte da área da busca ficam debaixo dos botões de zoom.
      return vistaSemBolhaCoberta(enquadrarEm, alvo?.descobertos?.length ? [...ps, ...alvo.descobertos] : ps, m, vivo.quadro, CONTROLES);
    };
    const tocarNaTerra = (x, y) => {
      const { vista, quadro } = vivo;
      const avisar = atual.current.aoTocarNaTerra;
      if (!vista || !avisar) return;
      avisar({ x: vista.cx + (x - quadro.largura / 2) / vista.escala, y: vista.cy + (y - quadro.altura / 2) / vista.escala });
    };
    return {
      /** Depois de cada desenho do Preact: anota os elementos da camada e põe os novos no lugar. */
      recolher() {
        vivo.fixos = [...refSobre.current.children].map((el) => ({ el, x: Number(el.dataset.x), y: Number(el.dataset.y) }));
        posicionar();
      },
      arrastar(dx, dy) {
        if (!vivo.vista) return;
        interromper();
        vivo.automatica = false;
        const { cx, cy, escala } = vivo.vista;
        aplicar({ escala, cx: cx - dx / escala, cy: cy - dy / escala });
      },
      aproximar(fator, x, y) {
        if (!vivo.vista) return;
        interromper();
        vivo.automatica = false;
        aplicar(aproximarEm(vivo.vista, fator, x, y, atual.current.mapa, vivo.quadro));
      },
      saltar(fator, x = vivo.quadro.largura / 2, y = vivo.quadro.altura / 2) {
        if (!vivo.vista) return;
        vivo.automatica = false;
        irPara(aproximarEm(vivo.vista, fator, x, y, atual.current.mapa, vivo.quadro));
      },
      enquadrar(animar = true) {
        vivo.automatica = true;
        irPara(vistaDosResultados(), animar);
      },
      agrupamento(bolha) {
        vivo.automatica = false;
        irPara(vistaDoAgrupamento(bolha, vivo.vista, atual.current.mapa, vivo.quadro));
      },
      /** Toque simples na terra: entrega o ponto em unidades da malha. */
      tocar: tocarNaTerra,
      tocarJa(x, y, alvo) {
        if (!atual.current.toqueImediato) return false;
        // O rótulo pode ter deslizado para cima da região vizinha: o toque nele vale para a região dele.
        const rotulo = alvo?.closest?.(".mapa-regiao");
        if (rotulo?.dataset.regiao && atual.current.aoTocarNaRegiao) atual.current.aoTocarNaRegiao(rotulo.dataset.regiao);
        else tocarNaTerra(x, y);
        return true;
      },
      medir() {
        const el = refQuadro.current;
        const quadro = { largura: el.clientWidth, altura: el.clientHeight };
        if (!quadro.largura || !quadro.altura) return;
        const primeira = !vivo.vista;
        if (!primeira && quadro.largura === vivo.quadro.largura && quadro.altura === vivo.quadro.altura) return;
        vivo.quadro = quadro;
        const guardada = primeira && ultimaVista?.assinatura === atual.current.assinatura && !ultimaVista.automatica;
        if (guardada) {
          vivo.automatica = false;
          aplicar(ultimaVista.vista);
        } else if (vivo.automatica) {
          interromper();
          aplicar(vistaDosResultados());
        } else {
          aplicar(vivo.vista);
        }
      },
      desligar() {
        interromper();
        cancelAnimationFrame(vivo.pedido);
        clearTimeout(vivo.espera);
        vivo.pedido = 0;
      },
    };
  }, []);

  useLayoutEffect(() => {
    operar.medir();
    const observador = typeof ResizeObserver === "function" ? new ResizeObserver(() => operar.medir()) : null;
    observador?.observe(refQuadro.current);
    const desligarGestos = ligarGestos(refQuadro.current, operar);
    return () => {
      observador?.disconnect();
      desligarGestos();
      operar.desligar();
    };
  }, []);

  useLayoutEffect(operar.recolher);

  // Outros resultados: volta a enquadrar, senão eles poderiam ficar fora do quadro.
  const assinaturaAnterior = useRef(assinatura);
  useEffect(() => {
    if (assinaturaAnterior.current === assinatura) return;
    assinaturaAnterior.current = assinatura;
    if (vivo.vista) operar.enquadrar();
  }, [assinatura]);

  // Só os municípios com imóveis: a cidade escolhida que entra com zero (ver explorar-mapa.js) não é destacada.
  const destaque = useMemo(() => pontos.filter((p) => p.quantidade > 0).map((p) => mapa.porIbge.get(p.ibge).d).join(""), [mapa, municipiosComImoveis]);
  const bolhas = useMemo(() => (nivel === null ? [] : juntarBolhas(pontos, escalaDoNivel(nivel))), [pontos, nivel]);
  const { nomes, capital } = useMemo(() => {
    if (nivel === null) return { nomes: new Map(), capital: false };
    const escala = escalaDoNivel(nivel);
    const caixa = caixaDaCapital(mapa.capital, bolhas, escala);
    return { nomes: nomesSemColisao(bolhas, escala, caixa ? [caixa] : []), capital: Boolean(caixa) };
  }, [mapa, bolhas, nivel]);
  // Mesma resposta, mesmo objeto: as bolhas só são redesenhadas quando algum nome muda de lugar.
  const guardados = useRef({ texto: "{}", desvios: {} });
  const desvios = useMemo(() => {
    const novos = parada ? desviosDosNomes(bolhas, nomes, parada.vista, parada.quadro) : {};
    const texto = JSON.stringify(novos);
    if (texto !== guardados.current.texto) guardados.current = { texto, desvios: novos };
    return guardados.current.desvios;
  }, [bolhas, nomes, parada]);
  // Rótulos das regiões para a vista parada: dentro do quadro e fora dos botões de zoom.
  const nomesDasRegioes = useMemo(() => {
    if (!regioes || !parada) return [];
    const { vista, quadro } = parada;
    const x0 = vista.cx * vista.escala - quadro.largura / 2;
    const y0 = vista.cy * vista.escala - quadro.altura / 2;
    const x1 = x0 + quadro.largura;
    return rotulosDasRegioes(regioes, vista.escala, {
      janela: [x0 + 6, y0 + 6, x1 - 6, y0 + quadro.altura - 6],
      evitar: [[x1 - CONTROLES.largura, y0, x1, y0 + CONTROLES.altura]],
    });
  }, [regioes, parada]);
  const rotulos = useMemo(() => {
    if (!parada || regioes) return [];
    const { vista, quadro } = parada;
    const controles = [quadro.largura - 64, 0, quadro.largura, 168];
    const ocupadas = [controles, ...caixasDosNomes(bolhas, nomes, desvios, vista, quadro)];
    return rotulosDosCirculos(mapa.capital, mapa.kmPorUnidade, [...bolhas, mapa.capital], vista, quadro, ocupadas);
  }, [mapa, bolhas, nomes, desvios, parada, regioes]);

  // Uma referência só, para as bolhas não serem redesenhadas à toa.
  const aoAbrirAtual = useRef(aoAbrir);
  aoAbrirAtual.current = aoAbrir;
  const tocar = useMemo(
    () => (bolha) => {
      const separa = bolha.membros.length > 1 && vivo.vista.escala < ESCALA_MAXIMA - 0.01;
      if (separa) operar.agrupamento(bolha);
      else aoAbrirAtual.current(bolha.membros.map((m) => m.ibge), lugarDaBolha(bolha));
    },
    [],
  );

  const escala = parada?.vista.escala ?? 0;
  const noMinimo = parada ? escala <= escalaMinima(mapa, parada.quadro) + 1e-4 : false;
  const agrupadas = bolhas.some((b) => b.membros.length > 1);

  return html`<div
    class=${classes("mapa-quadro", nivel !== null && nivel >= 2 && "mapa-de-perto")}
    ref=${refQuadro}
    role="group"
    tabindex="0"
    aria-label="Mapa do estado de São Paulo"
    aria-describedby=${idDescricao}
    data-teste="mapa-quadro"
    data-agrupadas=${agrupadas ? "sim" : "nao"}
    data-modo=${regioes ? "regioes" : "bolhas"}
  >
    <svg class="mapa-desenho" aria-hidden="true" focusable="false">
      <g ref=${refGrupo}>
        <${Malha} mapa=${mapa} destaque=${destaque} area=${area} raioKm=${raioKm} divisas=${divisas} semCirculos=${Boolean(regioes)} />
      </g>
    </svg>
    <div class="mapa-sobre" ref=${refSobre}>
      ${rotulos.map(
        (r) => html`<span key=${`km-${r.km}`} class="mapa-rotulo-km" ...${posicao(r)} data-teste="mapa-rotulo-km">${r.km} km</span>`,
      )}
      ${capital && !regioes ? html`<span key="capital" class="mapa-capital" ...${posicao(mapa.capital)}>São Paulo</span>` : null}
      ${nomesDasRegioes.map(
        (r) => html`<span
          key=${`regiao-${r.chave}`}
          class=${classes("mapa-regiao", r.ativa && "mapa-regiao-ativa", r.quantidade === 0 && "mapa-regiao-vazia")}
          ...${posicao(r)}
          data-teste="mapa-rotulo-regiao"
          data-regiao=${r.chave}
          title=${`${r.nome}: ${r.quantidade === 0 ? "nenhum imóvel" : plural(r.quantidade, "imóvel", "imóveis")}`}
          >${r.curto ? null : html`<span class="mapa-regiao-nome">${r.nome}</span>`}<span class="mapa-regiao-numero">${r.quantidade}</span></span
        >`,
      )}
      <${Bolhas} key="bolhas" bolhas=${bolhas} nomes=${nomes} desvios=${desvios} aoTocar=${tocar} />
    </div>
    ${nota ? html`<p class="mapa-nota" aria-hidden="true" data-teste="mapa-nota">${nota}</p>` : null}
    <div class="mapa-controles">
      <${BotaoDoMapa} rotulo="Aproximar" teste="mapa-mais" limite=${escala >= ESCALA_MAXIMA - 0.01} onClick=${() => operar.saltar(PASSO_DO_ZOOM)}>
        <${Icone} nome="mais" tamanho=${22} />
      <//>
      <${BotaoDoMapa} rotulo="Afastar" teste="mapa-menos" limite=${noMinimo} onClick=${() => operar.saltar(1 / PASSO_DO_ZOOM)}>
        <${Icone} nome="menos" tamanho=${22} />
      <//>
      <${BotaoDoMapa}
        rotulo=${regioes ? "Enquadrar o estado" : enquadre ? "Enquadrar a área da busca" : "Enquadrar os resultados"}
        teste="mapa-enquadrar"
        onClick=${() => operar.enquadrar()}
      >
        <${Icone} nome="enquadrar" tamanho=${22} />
      <//>
    </div>
  </div>`;
}
