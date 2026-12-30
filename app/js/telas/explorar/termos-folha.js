/**
 * Folha "explorar-termos": as palavras que aparecem no cartão, com a nota e a praça no alto. Os textos vêm do
 * glossário do catálogo (data/regras.json); o glossário completo fica a um toque.
 */
import { html } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { glossario, termoDoGlossario, usarRegras } from "../../nucleo/regras.js";
import { Botao } from "../../ui/Botao.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Folha } from "../../ui/Folha.js";

/** Palavras do cartão, na ordem em que mais geram dúvida. */
export const TERMOS_DO_CARTAO = ["nota", "praca", "lance_minimo", "avaliacao", "desagio", "hectare"];

export function FolhaTermosDoCartao({ aoFechar, inerte }) {
  const { acoes } = usarEstado();
  const { fase, catalogo } = usarRegras();
  const termos = TERMOS_DO_CARTAO.map((id) => termoDoGlossario(catalogo, id)).filter(Boolean);
  const total = glossario(catalogo).length;

  let conteudo;
  if (fase === "carregando") conteudo = html`<${Esqueleto} altura="160px" />`;
  else if (!termos.length) {
    conteudo = html`<p class="ref-texto">Não foi possível carregar as explicações agora. Tente de novo mais tarde.</p>`;
  } else {
    conteudo = html`<ul class="glossario-lista">
        ${termos.map(
          (termo) => html`<li key=${termo.id} class="glossario-item" data-teste=${`glossario-${termo.id}`}>
            <h3 class="glossario-termo">${termo.termo}</h3>
            <p class="glossario-texto">${termo.texto}</p>
          </li>`,
        )}
      </ul>
      ${total > termos.length
        ? html`<${Botao} variante="secundario" largo=${true} classe="explorar-termos-todos" aria-haspopup="dialog"
            onClick=${() => acoes.abrirFolha("glossario")} data-teste="ver-glossario">Ver os ${total} termos do glossário<//>`
        : null}`;
  }
  return html`<${Folha}
    titulo="Entenda os termos"
    aoFechar=${aoFechar}
    inerte=${inerte}
    cheia=${true}
    idTeste="folha-glossario"
    rodape=${html`<${Botao} largo=${true} onClick=${aoFechar}>Entendi<//>`}
  >
    ${conteudo}
  <//>`;
}
