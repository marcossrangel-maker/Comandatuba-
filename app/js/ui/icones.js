/**
 * Ícones do app: um conjunto único de traço, desenhado em grade de 24 px com traço de 1,75.
 * Todos herdam a cor do texto (currentColor). Nada de emojis em lugar nenhum do app.
 *
 * Uso: html`<${Icone} nome="coracao" />` (decorativo) ou html`<${Icone} nome="alerta" rotulo="Atenção" />`.
 */
import { html } from "../lib/preact-htm.js";

/** Conteúdo SVG de cada ícone (constantes do código, nunca dados externos). */
const DESENHOS = {
  busca: '<circle cx="11" cy="11" r="6.25"/><path d="m15.6 15.6 4.4 4.4"/>',
  filtros:
    '<path d="M4 7.5h7.25M15.75 7.5H20M4 16.5h3.75M12.25 16.5H20"/><circle cx="13.5" cy="7.5" r="2.25"/><circle cx="10" cy="16.5" r="2.25"/>',
  coracao:
    '<path d="M12 20.25c-.3 0-7.75-4.5-7.75-10.1A4.4 4.4 0 0 1 12 7.3a4.4 4.4 0 0 1 7.75 2.85c0 5.6-7.45 10.1-7.75 10.1Z"/>',
  "coracao-cheio":
    '<path fill="currentColor" d="M12 20.25c-.3 0-7.75-4.5-7.75-10.1A4.4 4.4 0 0 1 12 7.3a4.4 4.4 0 0 1 7.75 2.85c0 5.6-7.45 10.1-7.75 10.1Z"/>',
  mapa: '<path d="M9 4.5 3.75 6.75v12.75L9 17.25l6 2.25 5.25-2.25V4.5L15 6.75 9 4.5ZM9 4.5v12.75M15 6.75V19.5"/>',
  lista: '<rect x="4" y="4.5" width="16" height="6" rx="1.75"/><rect x="4" y="13.5" width="16" height="6" rx="1.75"/>',
  "casa-campo":
    '<path d="M3.5 11.25 12 4.5l8.5 6.75"/><path d="M5.75 9.75v9.75h12.5V9.75"/><path d="M10 19.5v-5.25h4v5.25"/><path d="M16.25 5.25v2.5"/>',
  cerca:
    '<path d="M5 20V8.25L6.75 6l1.75 2.25V20"/><path d="M10.25 20V8.25L12 6l1.75 2.25V20"/><path d="M15.5 20V8.25L17.25 6 19 8.25V20"/><path d="M3 11.5h2M8.5 11.5h1.75M13.75 11.5h1.75M19 11.5h2M3 16.5h2M8.5 16.5h1.75M13.75 16.5h1.75M19 16.5h2"/>',
  trator:
    '<circle cx="7.75" cy="15.75" r="3.75"/><circle cx="18" cy="17.25" r="2.25"/><path d="M4.75 12V6.5h6l1.5 5"/><path d="M12.25 11.5H18a2 2 0 0 1 2 2v1.5"/><path d="M11.5 16.75h4.25"/><path d="M16.5 11.5V8"/>',
  cavalo:
    '<path d="M15.5 20.5c0-3-2.5-5-2.25-7.5L17 14.75c1.3.2 2.3-.4 2.75-1.5l-.25-2-7-4.75-1-3-2.25 3C6.5 9.5 5.25 14.5 5.5 20.5h10Z"/><path d="M14.25 9.9h.01" stroke-width="2.25"/>',
  arvore:
    '<path d="M8 14.5a4 4 0 0 1-1.2-7.8 5.25 5.25 0 0 1 10.4 0A4 4 0 0 1 16 14.5H8Z"/><path d="M12 11v9.5"/><path d="m12 17.25 2.25-2.25"/><path d="M9 20.5h6"/>',
  gleba:
    '<path d="M4.5 8.75 13.75 4.5l5.75 5.25-3.25 9.75-10.5-2.25L4.5 8.75Z"/><path d="M4.5 8.75h.01M13.75 4.5h.01M19.5 9.75h.01M16.25 19.5h.01M5.75 17.25h.01" stroke-width="3.25"/>',
  martelo:
    '<rect x="9.5" y="6" width="9" height="5" rx="1.25" transform="rotate(45 14 8.5)"/><path d="m12.25 10.25-7.5 7.5"/><path d="M13 20h7.5"/>',
  calendario:
    '<rect x="4" y="5.5" width="16" height="14.5" rx="2.5"/><path d="M4 10.25h16M8.25 3.5v4M15.75 3.5v4"/>',
  relogio: '<circle cx="12" cy="12" r="8.25"/><path d="M12 7.5V12l3 2"/>',
  alerta: '<path d="M12 4.25 21 19.5H3L12 4.25Z"/><path d="M12 10.25v4.25"/><path d="M12 17h.01" stroke-width="2.25"/>',
  escudo:
    '<path d="M12 3.5 5 6.25v5.25c0 4.4 2.9 7.6 7 9 4.1-1.4 7-4.6 7-9V6.25L12 3.5Z"/><path d="m9 12 2.25 2.25L15.25 10"/>',
  documento:
    '<path d="M7 3.5h7l4 4v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z"/><path d="M14 3.5v4h4"/><path d="M8.5 12.5h7M8.5 16h4.5"/>',
  "link-externo":
    '<path d="M13.5 5H19v5.5"/><path d="m19 5-8 8"/><path d="M10 6.5H6.5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V14"/>',
  compartilhar:
    '<circle cx="17.5" cy="6" r="2.5"/><circle cx="6.5" cy="12" r="2.5"/><circle cx="17.5" cy="18" r="2.5"/><path d="m8.7 10.8 6.6-3.6M8.7 13.2l6.6 3.6"/>',
  voltar: '<path d="M19.5 12h-15"/><path d="M10 6.5 4.5 12l5.5 5.5"/>',
  fechar: '<path d="m6 6 12 12M18 6 6 18"/>',
  mais: '<path d="M12 5v14M5 12h14"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  sino:
    '<path d="M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5L19 18H5l1.5-1.5Z"/><path d="M10 20.25a2.1 2.1 0 0 0 4 0"/><path d="M12 3.5v2"/>',
  ajustes:
    '<path d="M12 3.5 19.4 7.75v8.5L12 20.5l-7.4-4.25v-8.5L12 3.5Z"/><circle cx="12" cy="12" r="3"/>',
  catalogo:
    '<path d="M5 6a2 2 0 0 1 2-2h12v13H7a2 2 0 0 0-2 2V6Z"/><path d="M5 19a2 2 0 0 0 2 2h12"/><path d="M9.25 8.5h5.5"/>',
  novidades:
    '<path d="M7 4.5h10l4 5.25L12 20 3 9.75 7 4.5Z"/><path d="M3 9.75h18"/><path d="m9.75 4.5-1.5 5.25L12 20l3.75-10.25-1.5-5.25"/>',
  explorar: '<circle cx="12" cy="12" r="8.25"/><path d="m15.25 8.75-1.9 4.6-4.6 1.9 1.9-4.6 4.6-1.9Z"/>',
  ordenar: '<path d="M8 5v14"/><path d="M4.5 15.5 8 19l3.5-3.5"/><path d="M16 19V5"/><path d="M12.5 8.5 16 5l3.5 3.5"/>',
  localizacao:
    '<path d="M12 21c-.4 0-6.5-6.2-6.5-11a6.5 6.5 0 0 1 13 0c0 4.8-6.1 11-6.5 11Z"/><circle cx="12" cy="10" r="2.4"/>',
  regua:
    '<rect x="3" y="8.25" width="18" height="7.5" rx="1.75"/><path d="M7 8.25v2.5M10.5 8.25v3.75M14 8.25v2.5M17.5 8.25v3.75"/>',
  cifrao:
    '<path d="M12 3.5v17"/><path d="M16.25 8.25C15.7 6.6 14.1 5.75 12 5.75c-2.4 0-4 1.2-4 3 0 4.2 8.5 2 8.5 6.25 0 1.9-1.8 3.25-4.5 3.25-2.3 0-4.1-1-4.6-2.75"/>',
  /* Apoio de interface */
  "seta-direita": '<path d="m9.5 6 6 6-6 6"/>',
  "seta-baixo": '<path d="m6 9.5 6 6 6-6"/>',
  "seta-esquerda": '<path d="m14.5 6-6 6 6 6"/>',
  marcador: '<path d="M7.5 4h9a1.5 1.5 0 0 1 1.5 1.5V20l-6-4-6 4V5.5A1.5 1.5 0 0 1 7.5 4Z"/>',
  rumo: '<path d="M12 20V5"/><path d="m6.5 10.5 5.5-5.5 5.5 5.5"/>',
  info: '<circle cx="12" cy="12" r="8.25"/><path d="M12 11v5.25"/><path d="M12 7.75h.01" stroke-width="2.25"/>',
  atualizar:
    '<path d="M19.5 12a7.5 7.5 0 0 1-13.2 4.9"/><path d="M4.5 12a7.5 7.5 0 0 1 13.2-4.9"/><path d="M18.5 3.75v3.75h-3.75"/><path d="M5.5 20.25V16.5h3.75"/>',
  editar: '<path d="M4 20h4L19 9l-4-4L4 16v4Z"/><path d="m13 7 4 4"/>',
  copiar: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
  baixar: '<path d="M12 4v11"/><path d="m7 10.5 5 5 5-5"/><path d="M5 20h14"/>',
  menos: '<path d="M5 12h14"/>',
  enquadrar:
    '<path d="M4.5 9V6A1.5 1.5 0 0 1 6 4.5h3M15 4.5h3A1.5 1.5 0 0 1 19.5 6v3M19.5 15v3a1.5 1.5 0 0 1-1.5 1.5h-3M9 19.5H6A1.5 1.5 0 0 1 4.5 18v-3"/><circle cx="12" cy="12" r="2.25"/>',
  lixeira:
    '<path d="M4.5 7h15"/><path d="M9.5 7V4.75h5V7"/><path d="M6.5 7l.8 11.6a1.5 1.5 0 0 0 1.5 1.4h6.4a1.5 1.5 0 0 0 1.5-1.4L17.5 7"/><path d="M10 11v5M14 11v5"/>',
};

export const NOMES_DE_ICONES = Object.keys(DESENHOS);

/**
 * @param {object} props
 * @param {string} props.nome um de NOMES_DE_ICONES
 * @param {number} [props.tamanho] lado em px (padrão 24)
 * @param {string} [props.rotulo] texto para leitores de tela; sem ele o ícone é decorativo
 * @param {string} [props.classe]
 */
export function Icone({ nome, tamanho = 24, rotulo, classe = "" }) {
  const desenho = DESENHOS[nome] ?? DESENHOS.info;
  const acessibilidade = rotulo ? { role: "img", "aria-label": rotulo } : { "aria-hidden": "true" };
  return html`<svg
    class=${`icone ${classe}`.trim()}
    width=${tamanho}
    height=${tamanho}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.75"
    stroke-linecap="round"
    stroke-linejoin="round"
    focusable="false"
    ...${acessibilidade}
    dangerouslySetInnerHTML=${{ __html: desenho }}
  />`;
}
