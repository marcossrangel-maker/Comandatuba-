/**
 * Glossário: palavras do leilão explicadas em linguagem comum. Os textos vêm do catálogo (data/regras.json,
 * campo `glossario`); nada é escrito aqui.
 *
 * - `Termo`: palavra dentro de um texto que abre a explicação.
 * - `ComTermos`: texto do catálogo com as palavras difíceis já ligadas ao glossário.
 * - `FolhaGlossario`: folha "glossario", registrada em main.js e aberta de qualquer tela com
 *   `acoes.abrirFolha("glossario")` ou `acoes.abrirFolha("glossario", { termo: id })`.
 */
import { html, useLayoutEffect, useRef, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { buscarTermos, glossario, termoDoGlossario, usarRegras } from "../nucleo/regras.js";
import { Botao } from "./Botao.js";
import { Campo } from "./Campo.js";
import { Esqueleto } from "./Esqueleto.js";
import { EstadoVazio } from "./EstadoVazio.js";
import { Folha } from "./Folha.js";
import { classes } from "./util.js";

/**
 * Palavra explicada: `<${Termo} id="praca">1ª praça<//>`. Se o catálogo ainda não chegou ou não tem o termo,
 * vira texto simples. É um <button>: não use dentro de link nem de outro botão.
 * @param {{id: string, classe?: string, children: any}} props id: termo do glossário; filho: o texto visível
 */
export function Termo({ id, classe, children, ...resto }) {
  const { catalogo } = usarRegras();
  const { acoes } = usarEstado();
  if (!termoDoGlossario(catalogo, id)) return children;
  const abrir = (evento) => {
    // Dentro de um rótulo ou de um título que recolhe, o toque é só do termo.
    evento.preventDefault();
    evento.stopPropagation();
    acoes.abrirFolha("glossario", { termo: id });
  };
  return html`<button type="button" class=${classes("termo", classe)} aria-haspopup="dialog" data-teste=${`termo-${id}`} ...${resto} onClick=${abrir}>${children}<span class="so-leitor"> (ver o que é)</span></button>`;
}

/** Palavras que o texto jurídico usa sem explicar. "vil" aparece sozinha ("se o preço for vil") ou em "preço vil". */
const PALAVRAS = [{ id: "preco_vil", re: /(^|[^\p{L}])((?:(?:preço|lance) )?vil)(?!\p{L})/iu }];

/** Texto com a primeira ocorrência de cada palavra difícil ligada ao glossário. Não use dentro de link nem de botão. */
export function ComTermos({ texto }) {
  const frase = String(texto ?? "");
  for (const { id, re } of PALAVRAS) {
    const m = re.exec(frase);
    if (!m) continue;
    const inicio = m.index + m[1].length;
    return html`${frase.slice(0, inicio)}<${Termo} id=${id}>${m[2]}<//>${frase.slice(inicio + m[2].length)}`;
  }
  return frase;
}

function Item({ termo, pedido, refPedido }) {
  const { acoes } = usarEstado();
  return html`<li class=${classes("glossario-item", pedido && "glossario-pedido")} data-teste=${`glossario-${termo.id}`}
    tabindex=${pedido ? "-1" : undefined} ref=${pedido ? refPedido : undefined}>
    <h3 class="glossario-termo">${termo.termo}</h3>
    <p class="glossario-texto">${termo.texto}</p>
    ${termo.regra
      ? html`<button type="button" class="ref-link" onClick=${() => acoes.abrirFolha("regra", { id: termo.regra })}>
          Ver base legal<span class="so-leitor">: ${termo.termo}</span>
        </button>`
      : null}
  </li>`;
}

/** @param {{dados: {termo?: string} | null, aoFechar: () => void, inerte: boolean}} props */
export function FolhaGlossario({ dados, aoFechar, inerte }) {
  const { fase, catalogo } = usarRegras();
  const [consulta, definirConsulta] = useState("");
  const refPedido = useRef(null);
  const termos = glossario(catalogo);
  const achados = buscarTermos(termos, consulta);
  const pedido = dados?.termo ?? null;

  // Já no termo pedido: a lista rola até ele e o foco vai junto, para o leitor de tela lê-lo.
  useLayoutEffect(() => {
    const item = refPedido.current;
    const corpo = item?.closest(".folha-corpo");
    if (!corpo) return;
    // A posição dentro da folha não muda com a animação de entrada, que desloca os dois juntos.
    corpo.scrollTop += item.getBoundingClientRect().top - corpo.getBoundingClientRect().top - 12;
    item.focus({ preventScroll: true });
  }, [fase, pedido]);

  return html`<${Folha} titulo="Glossário" aoFechar=${aoFechar} inerte=${inerte} cheia idTeste="folha-glossario"
    rodape=${html`<${Botao} largo onClick=${aoFechar}>Entendi<//>`}>
    ${fase === "carregando"
      ? html`<${Esqueleto} altura="160px" />`
      : termos.length === 0
        ? html`<p class="ref-texto" data-teste="glossario-indisponivel">Não foi possível carregar o glossário agora. Tente de novo mais tarde.</p>`
        : html`<div class="glossario">
            <${Campo} rotulo="Buscar no glossário" rotuloOculto marcador="Buscar uma palavra" valor=${consulta} aoMudar=${definirConsulta}
              enterkeyhint="search" data-teste="glossario-busca" />
            <p class="so-leitor" role="status">${consulta.trim() ? `${achados.length} de ${termos.length} termos` : ""}</p>
            ${achados.length
              ? html`<ul class="glossario-lista">
                  ${achados.map((termo) => html`<${Item} key=${termo.id} termo=${termo} pedido=${termo.id === pedido} refPedido=${refPedido} />`)}
                </ul>`
              : html`<${EstadoVazio} icone="busca" titulo="Nenhum termo encontrado" texto=${`Nada no glossário com "${consulta.trim()}".`}
                  acao=${{ rotulo: "Ver todos os termos", variante: "secundario", aoAcionar: () => definirConsulta("") }} />`}
          </div>`}
  <//>`;
}
