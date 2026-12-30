/** Achados da análise: cartões que abrem, em grupos por gravidade. */
import { html, useState } from "../../lib/preact-htm.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { juntarValores, plural } from "../../dominio/formato.js";
import { FaltaConferir, gravidadeInfo, ListaBaseLegal, ListaJurisprudencia } from "../../ui/Referencias.js";
import { ComTermos } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { Selo } from "../../ui/Selo.js";
import { classes, usarId } from "../../ui/util.js";
import { ehTexto, lista } from "./analise.js";

/** Bloco que abre e fecha, com o título em um botão. */
export function Expansivel({ titulo, classe, aberto, aoAlternar, nivel = "h4", children, ...resto }) {
  const id = usarId("expansivel");
  return html`<div class=${classes("dd-expansivel", classe)}>
    <${nivel} class="dd-expansivel-cabeca">
      <button type="button" class="dd-expansivel-botao" aria-expanded=${aberto ? "true" : "false"} aria-controls=${id} onClick=${aoAlternar} ...${resto}>
        ${titulo}
        <${Icone} nome="seta-baixo" tamanho=${20} classe="dd-seta" />
      </button>
    <//>
    <div id=${id} class="dd-expansivel-corpo" hidden=${!aberto}>${aberto ? children : null}</div>
  </div>`;
}

function ListaQueAbre({ titulo, teste, children }) {
  const [aberto, definir] = useState(false);
  return html`<${Expansivel} classe="dd-lista-que-abre" nivel="h5" titulo=${html`<span>${titulo}</span>`} aberto=${aberto}
    aoAlternar=${() => definir(!aberto)} data-teste=${teste}>${children}<//>`;
}

function Evidencia({ evidencia }) {
  if (!evidencia || !(ehTexto(evidencia.trecho) || ehTexto(evidencia.fonte))) return null;
  const link = atributosLinkExterno(evidencia.url);
  const fonte = ehTexto(evidencia.fonte) ? evidencia.fonte : "Abrir a fonte";
  return html`<li class="dd-evidencia">
    ${ehTexto(evidencia.trecho) ? html`<blockquote>${evidencia.trecho}</blockquote>` : null}
    ${link
      ? html`<a class="ref-link" ...${link}>${fonte}<${Icone} nome="link-externo" tamanho=${16} /></a>`
      : html`<p class="dd-evidencia-fonte">${ehTexto(evidencia.fonte) ? evidencia.fonte : "Fonte não informada"}</p>`}
  </li>`;
}

function Bloco({ titulo, children }) {
  return html`<section class="dd-bloco"><h5 class="ref-subtitulo">${titulo}</h5>${children}</section>`;
}

function Achado({ achado, origem, aberto, aoAlternar }) {
  const g = gravidadeInfo(achado.gravidade);
  const evidencias = lista(achado.evidencias);
  const confirmar = lista(achado.confirmar).filter(ehTexto);
  const base = lista(achado.base_legal).filter((b) => ehTexto(b.ref));
  const precedentes = lista(achado.jurisprudencia).filter((j) => j.tribunal && j.numero);
  const cabeca = html`<span class=${`dd-achado-icone dd-tom-${g.tom}`}><${Icone} nome=${g.icone} tamanho=${20} /></span>
    <span class="dd-achado-texto">
      <span class="dd-achado-titulo">${achado.titulo}</span>
      ${!aberto && ehTexto(achado.o_que_vimos) ? html`<span class="dd-achado-previa">${juntarValores(achado.o_que_vimos)}</span>` : null}
      ${achado.controvertido || confirmar.length
        ? html`<span class="dd-achado-selos">
            ${confirmar.length ? html`<${Selo} tom="atencao">${confirmar.length} a confirmar<//>` : null}
            ${achado.controvertido ? html`<${Selo} tom="atencao">Controvertido<//>` : null}
          </span>`
        : null}
    </span>`;
  return html`<${Expansivel} classe="dd-achado" titulo=${cabeca} aberto=${aberto} aoAlternar=${aoAlternar}
    data-teste="achado" data-achado=${achado.id} data-gravidade=${achado.gravidade}>
    ${ehTexto(achado.em_resumo) ? html`<${Bloco} titulo="Em resumo"><p class="ref-texto"><${ComTermos} texto=${achado.em_resumo} /></p><//>` : null}
    ${ehTexto(achado.o_que_vimos) ? html`<${Bloco} titulo="O que vimos"><p class="ref-texto">${juntarValores(achado.o_que_vimos)}</p><//>` : null}
    <${Bloco} titulo="Evidências">
      ${evidencias.length
        ? html`<ul class="dd-evidencias">${evidencias.map((e, n) => html`<${Evidencia} key=${n} evidencia=${e} />`)}</ul>`
        : html`<p class=${classes("ref-texto", !origem && "dd-ausente")} data-teste="achado-origem">
            ${origem || "A análise não indicou trecho nem fonte para este ponto."}
          </p>`}
    <//>
    ${ehTexto(achado.por_que_importa) ? html`<${Bloco} titulo="Por que importa"><p class="ref-texto"><${ComTermos} texto=${achado.por_que_importa} /></p><//>` : null}
    ${ehTexto(achado.o_que_fazer) ? html`<${Bloco} titulo="O que fazer"><p class="ref-texto"><${ComTermos} texto=${achado.o_que_fazer} /></p><//>` : null}
    ${ehTexto(achado.controversia) ? html`<${Bloco} titulo="Pontos controvertidos"><p class="ref-texto"><${ComTermos} texto=${achado.controversia} /></p><//>` : null}
    <${FaltaConferir} itens=${confirmar} />
    ${base.length
      ? html`<${ListaQueAbre} titulo=${`Base legal (${base.length})`} teste="abrir-base-legal"><${ListaBaseLegal} itens=${base} /><//>`
      : null}
    ${precedentes.length
      ? html`<${ListaQueAbre} titulo=${`Jurisprudência (${precedentes.length})`} teste="abrir-jurisprudencia"
          ><${ListaJurisprudencia} itens=${precedentes} /><//>`
      : null}
  <//>`;
}

/**
 * @param {{grupos: {gravidade: string, itens: object[]}[], origemDe: (achado: object) => string}} props grupos: resultado de
 *   agruparAchados; origemDe: procedência do achado que veio sem trecho
 */
export function Achados({ grupos, origemDe }) {
  const chaves = grupos.flatMap((g) => g.itens.map((a) => a.chave));
  const [abertos, definir] = useState(() => new Set());
  const todos = chaves.length > 0 && chaves.every((c) => abertos.has(c));
  const alternar = (chave) =>
    definir((atual) => {
      const novo = new Set(atual);
      if (!novo.delete(chave)) novo.add(chave);
      return novo;
    });
  return html`<div class="dd-achados">
    <button type="button" class="dd-abrir-todos" onClick=${() => definir(todos ? new Set() : new Set(chaves))} data-teste="abrir-todos">
      ${todos ? "Recolher todos" : "Abrir todos"}
    </button>
    ${grupos.map(({ gravidade, itens }) => {
      const g = gravidadeInfo(gravidade);
      return html`<section class="dd-grupo" key=${gravidade} data-teste="grupo-achados">
        <h3 class=${`dd-grupo-titulo dd-tom-${g.tom}`}>
          ${g.rotulo}<span class="dd-grupo-total" aria-label=${plural(itens.length, "achado", "achados")}>${itens.length}</span>
        </h3>
        ${itens.map((a) => html`<${Achado} key=${a.chave} achado=${a} origem=${origemDe(a)} aberto=${abertos.has(a.chave)} aoAlternar=${() => alternar(a.chave)} />`)}
      </section>`;
    })}
  </div>`;
}
