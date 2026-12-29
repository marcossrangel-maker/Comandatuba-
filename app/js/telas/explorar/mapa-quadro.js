/**
 * Quadro do mapa: malha do estado, círculos de distância, bolhas por município e botões de zoom.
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
import { ligarGestos } from "./mapa-gestos.js";
import {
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
  nivelDaEscala,
  nomeDaBolha,
  nomesSemColisao,
  rotulosDosCirculos,
  desviosDosNomes,
  caixasDosNomes,
  vistaDoAgrupamento,
} from "./mapa-calculo.js";

const DURACAO = 260;
/** Durante um gesto as bolhas são reagrupadas no máximo a cada tantos ms; ao parar, sempre. */
const INTERVALO_DE_NIVEL = 140;
const PASSO_DO_ZOOM = 1.8;

/** Última posição do mapa nesta visita: ao voltar do detalhe com os mesmos resultados, ele está onde ficou. */
let ultimaVista = null;

/* ------------------------------------------------------------------ camadas */

const Malha = memo(function Malha({ mapa, destaque }) {
  return html`<path class="mapa-terra" d=${estadoInteiro(mapa).formas} />
    <path class="mapa-com-imoveis" d=${destaque} />
    ${RAIOS_KM.map(
      (km) => html`<circle key=${km} class="mapa-circulo" cx=${mapa.capital.x} cy=${mapa.capital.y} r=${km / mapa.kmPorUnidade} />`,
    )}`;
});

/** Posição na malha dos elementos de tamanho fixo; `posicionar` os põe no lugar a cada mudança de escala. */
const posicao = (p) => ({ "data-x": p.x, "data-y": p.y });

function descricao(bolha) {
  const quantos = plural(bolha.quantidade, "imóvel", "imóveis");
  if (bolha.membros.length === 1) return `${bolha.nome}: ${quantos}`;
  return `${bolha.nome} e mais ${plural(bolha.membros.length - 1, "município", "municípios")}: ${quantos}. Aproximar`;
}

/** As bolhas ficam fora da ordem do Tab: a lista de municípios abaixo do mapa tem os mesmos caminhos. */
const Bolhas = memo(function Bolhas({ bolhas, nomes, desvios, aoTocar }) {
  return bolhas.map((bolha) => {
    const { faixa } = escalaDaBolha(bolha.quantidade);
    return html`<button
      type="button"
      key=${bolha.ibge}
      class=${classes("mapa-bolha", `mapa-bolha-${faixa}`, bolha.membros.length > 1 && "mapa-bolha-varios")}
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
        ? html`<span class="mapa-bolha-nome" style=${{ "--desvio": `${desvios[bolha.ibge] ?? 0}px` }}>${nomeDaBolha(bolha)}</span>`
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
 */
export function Quadro({ mapa, pontos, aoAbrir, idDescricao }) {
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

  const assinatura = useMemo(() => pontos.map((p) => p.ibge).sort((a, b) => a - b).join(","), [pontos]);
  const atual = useRef(null);
  atual.current = { mapa, pontos, assinatura };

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
      refQuadro.current.style.touchAction = cabeNaVertical(vista.escala, atual.current.mapa, quadro) ? "pan-y" : "none";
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
      const { mapa: m, pontos: ps } = atual.current;
      return enquadrar(ps.length ? [...ps, m.capital] : [], m, vivo.quadro);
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

  const destaque = useMemo(() => pontos.map((p) => mapa.porIbge.get(p.ibge).d).join(""), [mapa, assinatura]);
  const bolhas = useMemo(() => (nivel === null ? [] : juntarBolhas(pontos, escalaDoNivel(nivel))), [pontos, nivel]);
  const { nomes, capital } = useMemo(() => {
    if (nivel === null) return { nomes: new Set(), capital: false };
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
  const rotulos = useMemo(() => {
    if (!parada) return [];
    const { vista, quadro } = parada;
    const controles = [quadro.largura - 64, 0, quadro.largura, 168];
    const ocupadas = [controles, ...caixasDosNomes(bolhas, nomes, desvios, vista, quadro)];
    return rotulosDosCirculos(mapa.capital, mapa.kmPorUnidade, [...bolhas, mapa.capital], vista, quadro, ocupadas);
  }, [mapa, bolhas, nomes, desvios, parada]);

  // Uma referência só, para as bolhas não serem redesenhadas à toa.
  const aoAbrirAtual = useRef(aoAbrir);
  aoAbrirAtual.current = aoAbrir;
  const tocar = useMemo(
    () => (bolha) => {
      const separa = bolha.membros.length > 1 && vivo.vista.escala < ESCALA_MAXIMA - 0.01;
      if (separa) operar.agrupamento(bolha);
      else aoAbrirAtual.current(bolha.membros.map((m) => m.ibge), nomeDaBolha(bolha));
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
  >
    <svg class="mapa-desenho" aria-hidden="true" focusable="false">
      <g ref=${refGrupo}><${Malha} mapa=${mapa} destaque=${destaque} /></g>
    </svg>
    <div class="mapa-sobre" ref=${refSobre}>
      ${rotulos.map(
        (r) => html`<span key=${`km-${r.km}`} class="mapa-rotulo-km" ...${posicao(r)} data-teste="mapa-rotulo-km">${r.km} km</span>`,
      )}
      ${capital ? html`<span key="capital" class="mapa-capital" ...${posicao(mapa.capital)}>São Paulo</span>` : null}
      <${Bolhas} key="bolhas" bolhas=${bolhas} nomes=${nomes} desvios=${desvios} aoTocar=${tocar} />
    </div>
    <div class="mapa-controles">
      <${BotaoDoMapa} rotulo="Aproximar" teste="mapa-mais" limite=${escala >= ESCALA_MAXIMA - 0.01} onClick=${() => operar.saltar(PASSO_DO_ZOOM)}>
        <${Icone} nome="mais" tamanho=${22} />
      <//>
      <${BotaoDoMapa} rotulo="Afastar" teste="mapa-menos" limite=${noMinimo} onClick=${() => operar.saltar(1 / PASSO_DO_ZOOM)}>
        <${Icone} nome="menos" tamanho=${22} />
      <//>
      <${BotaoDoMapa} rotulo="Enquadrar os resultados" teste="mapa-enquadrar" onClick=${() => operar.enquadrar()}>
        <${Icone} nome="enquadrar" tamanho=${22} />
      <//>
    </div>
  </div>`;
}
