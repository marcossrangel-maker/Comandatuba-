/** Nota da triagem e pontos de atenção. Os textos dos pontos vêm do catálogo de regras. */
import { html } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { regrasDosSinais, usarRegras } from "../../nucleo/regras.js";
import { plural, rotuloSinal, sinaisOrdenados } from "../../dominio/formato.js";
import { AvisoCatalogo, gravidadeInfo } from "../../ui/Referencias.js";
import { Botao } from "../../ui/Botao.js";
import { Icone } from "../../ui/icones.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Secao } from "./Secao.js";

const maiuscula = (texto) => (texto ? texto[0].toUpperCase() + texto.slice(1) : "");

/** @param {{imovel: object}} props */
export function Nota({ imovel }) {
  const fatores = imovel.nota_fatores.filter((f) => typeof f.texto === "string" && f.texto && typeof f.pontos === "number");
  if (typeof imovel.nota !== "number") {
    return html`<${Secao} titulo="Nota da triagem" nome="nota">
      <p class="detalhe-ausente">Este imóvel ainda não tem nota.</p>
    <//>`;
  }
  return html`<${Secao} titulo="Nota da triagem" nome="nota">
    <div class="detalhe-nota">
      <p class="detalhe-nota-numero"><strong>${imovel.nota}</strong><span>de 100</span></p>
      <p class="detalhe-nota-aviso">
        Triagem automática, feita só com os dados do anúncio. Serve para ordenar a lista. Não é recomendação de compra.
      </p>
    </div>
    ${fatores.length
      ? html`<h3 class="detalhe-subtitulo">O que pesou</h3>
          <ul class="detalhe-fatores">
            ${fatores.map(
              (f, i) => html`<li key=${f.fator ?? i}>
                <span>${maiuscula(f.texto)}</span>
                <span class=${f.pontos < 0 ? "detalhe-pontos detalhe-pontos-menos" : "detalhe-pontos"}>
                  ${f.pontos < 0 ? "−" : "+"}${Math.abs(f.pontos)}<span class="so-leitor"> pontos</span>
                </span>
              </li>`,
            )}
          </ul>`
      : null}
  <//>`;
}

function Ponto({ gravidade, titulo, resumo, aoAbrir, sinal }) {
  const g = gravidadeInfo(gravidade);
  return html`<li>
    <button type="button" class=${`detalhe-ponto detalhe-ponto-${gravidade}`} onClick=${aoAbrir} data-teste="ponto" data-sinal=${sinal}>
      <${Icone} nome=${g.icone} tamanho=${22} />
      <span class="detalhe-ponto-texto">
        <span class="detalhe-ponto-gravidade">${g.rotulo}</span>
        <span class="detalhe-ponto-titulo">${titulo}</span>
        ${resumo ? html`<span class="detalhe-ponto-resumo">${resumo}</span>` : null}
      </span>
      <${Icone} nome="seta-direita" tamanho=${20} classe="detalhe-seta" />
    </button>
  </li>`;
}

/** Pontos que o catálogo não explica: só o rótulo, sem botão. */
function SoRotulos({ sinais }) {
  return html`<ul class="detalhe-pontos-simples" data-teste="pontos-simples">
    ${sinais.map((s) => html`<li key=${s}><${Icone} nome="alerta" tamanho=${20} /><span>${rotuloSinal(s).rotulo}</span></li>`)}
  </ul>`;
}

/** @param {{imovel: object, aoTentar: () => void}} props `aoTentar` monta a seção de novo, o que refaz a carga */
export function PontosDeAtencao({ imovel, aoTentar }) {
  const { acoes } = usarEstado();
  const { fase, catalogo } = usarRegras();
  const sinais = sinaisOrdenados(imovel.sinais);
  const regras = regrasDosSinais(catalogo, sinais);
  const semRegra = catalogo ? sinais.filter((s) => !catalogo.porSinal.has(s)) : [];

  let conteudo;
  if (sinais.length === 0) {
    conteudo = html`<p class="texto-apoio" data-teste="sem-pontos">
      A triagem não encontrou alerta no texto do anúncio. Ela não lê o edital, a matrícula nem o processo: ausência de alerta não é
      ausência de risco.
    </p>`;
  } else if (fase === "carregando") {
    conteudo = html`<${Esqueleto} altura="72px" />`;
  } else if (!catalogo) {
    conteudo = html`<${SoRotulos} sinais=${sinais} />
      <p class="texto-apoio" role="status">A explicação destes pontos não pôde ser carregada.</p>
      <div class="detalhe-acoes">
        <${Botao} variante="secundario" tamanho="pequeno" icone="atualizar" onClick=${aoTentar} data-teste="tentar-regras">Tentar de novo<//>
      </div>`;
  } else {
    conteudo = html`${regras.length
        ? html`<ul class="detalhe-pontos-lista">
            ${regras.map(
              (r) => html`<${Ponto}
                key=${r.id}
                gravidade=${r.gravidade}
                titulo=${r.titulo}
                resumo=${r.resumo}
                sinal=${r.sinal}
                aoAbrir=${() => acoes.abrirFolha("regra", { sinal: r.sinal })}
              />`,
            )}
          </ul>`
        : null}
      ${semRegra.length ? html`<${SoRotulos} sinais=${semRegra} />` : null}
      <${AvisoCatalogo} catalogo=${catalogo} />`;
  }
  return html`<${Secao} titulo="Pontos de atenção" nome="pontos">${conteudo}<//>`;
}

/** Resumo dos pontos no alto da tela; o toque leva à seção. */
export function ResumoDosPontos({ imovel, aoTocar }) {
  const { catalogo } = usarRegras();
  const sinais = sinaisOrdenados(imovel.sinais);
  if (sinais.length === 0) return null;
  const altos = regrasDosSinais(catalogo, sinais).filter((r) => r.gravidade === "critico").length;
  return html`<button
    type="button"
    class=${altos ? "detalhe-alerta detalhe-alerta-critico" : "detalhe-alerta"}
    onClick=${aoTocar}
    data-teste="resumo-pontos"
  >
    <${Icone} nome="alerta" tamanho=${22} />
    <span class="detalhe-alerta-texto">
      <strong>${plural(sinais.length, "alerta", "alertas")}${altos ? `, ${altos} de risco alto` : ""}</strong>
      <span>${sinais.map((s) => rotuloSinal(s).curto).join(", ")}</span>
    </span>
    <${Icone} nome="seta-baixo" tamanho=${20} classe="detalhe-seta" />
  </button>`;
}
