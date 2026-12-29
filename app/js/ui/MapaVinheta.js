/**
 * Vinheta de mapa: recorte da malha municipal de São Paulo centrado no município do imóvel.
 * O município aparece em destaque, os vizinhos bem claros e um ponto marca a sede. Quando a capital
 * fica fora do recorte, um rótulo diz a distância em linha reta e uma seta aponta a direção dela.
 *
 * O desenho só é montado quando a vinheta chega perto da área visível, e o recorte de cada município
 * fica guardado (nucleo/mapa.js). A vinheta é decorativa: a mesma informação está no texto do cartão.
 */
import { html, useEffect, useRef, useState } from "../lib/preact-htm.js";
import { carregarMapa, mapaCarregado, recorte, estadoInteiro } from "../nucleo/mapa.js";
import { distancia } from "../dominio/formato.js";
import { Icone } from "./icones.js";
import { classes } from "./util.js";

/** Recorte mais fechado no encaixe pequeno, para o município continuar legível. */
const LARGURA_ENCAIXE = 80;

const SEM_RAIZ = {};
const observadores = new WeakMap();
/** Vinhetas já desenhadas nesta visita: ao voltar para a lista elas aparecem direto, sem esperar. */
const jaDesenhadas = new Set();

function observar(elemento, aoChegarPerto) {
  if (typeof IntersectionObserver !== "function" || !elemento) {
    aoChegarPerto();
    return () => {};
  }
  const raiz = elemento.closest("[data-rolagem]");
  const chave = raiz ?? SEM_RAIZ;
  let registro = observadores.get(chave);
  if (!registro) {
    const alvos = new Map();
    const observador = new IntersectionObserver(
      (entradas) => {
        for (const entrada of entradas) {
          if (!entrada.isIntersecting) continue;
          const fn = alvos.get(entrada.target);
          alvos.delete(entrada.target);
          observador.unobserve(entrada.target);
          if (fn) fn();
        }
      },
      { root: raiz, rootMargin: "600px 0px" },
    );
    registro = { alvos, observador };
    observadores.set(chave, registro);
  }
  registro.alvos.set(elemento, aoChegarPerto);
  registro.observador.observe(elemento);
  return () => {
    registro.alvos.delete(elemento);
    registro.observador.unobserve(elemento);
  };
}

function ponto(x, y) {
  return `M${x} ${y}l0.01 0`;
}

/**
 * @param {object} props
 * @param {number | null | undefined} props.ibge código IBGE do município (sem ele, mostra o estado inteiro)
 * @param {number | null} [props.km] distância até a capital para o rótulo (padrão: calculada pela malha)
 * @param {boolean} [props.pequeno] versão de encaixe sobre a foto: sem rótulos
 */
export function MapaVinheta({ ibge, km, pequeno = false, classe }) {
  const chave = `${ibge ?? "sp"}${pequeno ? "p" : ""}`;
  const ref = useRef(null);
  const [perto, definirPerto] = useState(() => jaDesenhadas.has(chave));
  const [mapa, definirMapa] = useState(mapaCarregado);

  useEffect(() => {
    if (perto) return undefined;
    return observar(ref.current, () => {
      jaDesenhadas.add(chave);
      definirPerto(true);
    });
  }, [perto, chave]);

  useEffect(() => {
    if (!perto || mapa) return undefined;
    let vivo = true;
    carregarMapa().then((pronto) => {
      if (vivo && pronto) definirMapa(pronto);
    });
    return () => {
      vivo = false;
    };
  }, [perto, mapa]);

  let desenho = null;
  let sobreposto = null;

  if (perto && mapa) {
    const r = ibge ? recorte(mapa, ibge, pequeno ? { largura: LARGURA_ENCAIXE } : undefined) : null;
    if (r) {
      const [x, y, largura, altura] = r.caixa;
      const sedeEhCapital = Math.hypot(r.capital.x - r.sede.x, r.capital.y - r.sede.y) < 4;
      const esquerda = ((r.capital.x - x) / largura) * 100;
      const topo = ((r.capital.y - y) / altura) * 100;
      // Nos cantos de cima ficam o coração e os selos do cartão: ali a capital sairia encoberta, e o
      // rótulo com distância e direção vale mais que o ponto no mapa.
      const encoberta = topo < 30 && (esquerda > 72 || esquerda < 50);
      const capitalVisivel = r.capital.dentro && !sedeEhCapital && !encoberta;
      desenho = html`<svg viewBox=${`${x} ${y} ${largura} ${altura}`} preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <path class="vinheta-vizinhos" d=${r.vizinhos} />
        <path class="vinheta-destaque" d=${r.destaque} />
        ${pequeno
          ? null
          : html`${capitalVisivel ? html`<path class="vinheta-capital" d=${ponto(r.capital.x, r.capital.y)} />` : null}
              <path class="vinheta-sede-aro" d=${ponto(r.sede.x, r.sede.y)} />
              <path class="vinheta-sede" d=${ponto(r.sede.x, r.sede.y)} />`}
      </svg>`;

      if (!pequeno) {
        const distanciaKm = typeof km === "number" && Number.isFinite(km) ? km : r.capital.km;
        if (capitalVisivel) {
          sobreposto = html`<span
            class=${classes("vinheta-nome-capital", esquerda > 62 && "vinheta-nome-esquerda")}
            style=${{ left: `${esquerda.toFixed(1)}%`, top: `${topo.toFixed(1)}%` }}
          >
            São Paulo
          </span>`;
        } else if (!sedeEhCapital && distanciaKm >= 5) {
          sobreposto = html`<span class="vinheta-rotulo">
            <span style=${{ transform: `rotate(${Math.round(r.capital.angulo + 90)}deg)` }}>
              <${Icone} nome="rumo" tamanho=${14} />
            </span>
            ${distancia(distanciaKm)}
          </span>`;
        }
      }
    } else {
      const estado = estadoInteiro(mapa);
      desenho = html`<svg
        viewBox=${`${estado.caixa[0] - 40} ${estado.caixa[1] - 40} ${estado.caixa[2] + 80} ${estado.caixa[3] + 80}`}
        preserveAspectRatio="xMidYMid meet"
        aria-hidden="true"
      >
        <path class="vinheta-vizinhos vinheta-estado" d=${estado.formas} />
      </svg>`;
      if (!pequeno) sobreposto = html`<span class="vinheta-rotulo vinheta-rotulo-simples">Município não informado</span>`;
    }
  }

  return html`<div class=${classes("vinheta", pequeno && "vinheta-pequena", classe)} ref=${ref} aria-hidden="true" data-desenhada=${desenho ? "sim" : "nao"}>
    ${desenho}${sobreposto}
  </div>`;
}
