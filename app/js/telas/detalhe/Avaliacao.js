/** Nota da triagem, pontos de atenção e regras que valem para o tipo de venda. Os textos vêm do catálogo de regras. */
import { html, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { condicaoDoRamo, regrasDosSinais, textoParaVenda, usarRegras } from "../../nucleo/regras.js";
import { maiuscula, plural, rotuloModalidade, rotuloSinal, sinaisOrdenados } from "../../dominio/formato.js";
import { gravidadeInfo } from "../../ui/Referencias.js";
import { Botao } from "../../ui/Botao.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { procedenciaDoSinal } from "./calculos.js";
import { repartirRegras } from "./regras-do-ramo.js";
import { Secao } from "./Secao.js";

/** @param {{imovel: object}} props */
export function Nota({ imovel }) {
  const fatores = imovel.nota_fatores.filter((f) => typeof f.texto === "string" && f.texto && typeof f.pontos === "number");
  if (typeof imovel.nota !== "number") {
    return html`<${Secao} titulo="Nota da triagem" nome="nota">
      <p class="detalhe-ausente">Este imóvel ainda não tem nota.</p>
    <//>`;
  }
  return html`<${Secao} titulo="Nota da triagem" nome="nota">
    <div>
      <p class="detalhe-nota-numero" data-teste="nota"><${Termo} id="nota">Nota <strong>${Math.round(imovel.nota)}</strong> de 100<//></p>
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

/** Um alerta: gravidade, título, o resumo da regra em linguagem comum e de onde ele veio. O toque abre a regra. */
function Ponto({ regra, imovel }) {
  const { acoes } = usarEstado();
  const g = gravidadeInfo(regra.gravidade);
  const origem = procedenciaDoSinal(imovel, regra.sinal);
  const resumo = [textoParaVenda(regra, "em_resumo", imovel), textoParaVenda(regra, "resumo", imovel)].map((t) => t.aqui.join(" ")).find(Boolean);
  return html`<li>
    <button
      type="button"
      class=${`detalhe-ponto detalhe-ponto-${regra.gravidade}`}
      aria-haspopup="dialog"
      onClick=${() => acoes.abrirFolha("regra", { sinal: regra.sinal, imovel: imovel.id, origem })}
      data-teste="ponto"
      data-sinal=${regra.sinal}
    >
      <${Icone} nome=${g.icone} tamanho=${22} />
      <span class="detalhe-ponto-texto">
        <span class="detalhe-ponto-gravidade">${g.rotulo}</span>
        <span class="detalhe-ponto-titulo">${regra.titulo}</span>
        ${resumo ? html`<span class="detalhe-ponto-resumo" data-teste="ponto-resumo">${resumo}</span>` : null}
        ${origem ? html`<span class="detalhe-ponto-origem" data-teste="ponto-origem">${origem}</span>` : null}
      </span>
      <${Icone} nome="seta-direita" tamanho=${20} classe="detalhe-seta" />
    </button>
  </li>`;
}

/** Pontos que o catálogo não explica: o rótulo e de onde veio, sem botão. */
function SoRotulos({ sinais, imovel }) {
  return html`<ul class="detalhe-pontos-simples" data-teste="pontos-simples">
    ${sinais.map((s) => {
      const origem = procedenciaDoSinal(imovel, s);
      return html`<li key=${s}>
        <${Icone} nome="alerta" tamanho=${20} />
        <span>${rotuloSinal(s).rotulo}${origem ? html`<span class="detalhe-ponto-origem">${origem}</span>` : null}</span>
      </li>`;
    })}
  </ul>`;
}

/** Regra que depende de onde o processo corre, quando isso não se sabe. */
function Condicao({ regra, imovel }) {
  const condicao = condicaoDoRamo(regra, imovel);
  return condicao ? html`<span class="detalhe-regra-condicao" data-teste="regra-geral-condicao">${condicao}</span>` : null;
}

/** Regras sem alerta no anúncio que valem para a modalidade e o ramo: lista recolhida, para não competir com os alertas. */
function RegrasGerais({ imovel }) {
  const { acoes } = usarEstado();
  const { catalogo } = usarRegras();
  const [aberto, definir] = useState(false);
  // As próprias do ramo já estão no quadro da seção do leilão: não se repetem aqui.
  const regras = repartirRegras(catalogo, imovel).naLista;
  if (regras.length === 0) return null;
  const conhecida = imovel.modalidade && imovel.modalidade !== "outro";
  const tipo = conhecida ? rotuloModalidade(imovel.modalidade).toLowerCase() : "leilão";
  return html`<details class="detalhe-gerais" open=${aberto} onToggle=${(e) => definir(e.currentTarget.open)} data-teste="regras-gerais">
    <summary>
      <span>Regras que valem para ${tipo} (${regras.length})</span>
      <${Icone} nome="seta-baixo" tamanho=${20} classe="detalhe-seta" />
    </summary>
    ${aberto
      ? html`<p class="texto-apoio">Não são alertas deste imóvel: valem para qualquer venda deste tipo.</p>
          <ul>
            ${regras.map(
              (r) => html`<li key=${r.id}>
                <button type="button" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("regra", { id: r.id, imovel: imovel.id })}
                  data-teste="regra-geral" data-regra=${r.id}>
                  <span>${r.titulo}<${Condicao} regra=${r} imovel=${imovel} /></span><${Icone} nome="seta-direita" tamanho=${18} classe="detalhe-seta" />
                </button>
              </li>`,
            )}
          </ul>`
      : null}
  </details>`;
}

/** @param {{imovel: object, aoTentar: () => void}} props `aoTentar` monta a seção de novo, o que refaz a carga */
export function PontosDeAtencao({ imovel, aoTentar }) {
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
    conteudo = html`<${SoRotulos} sinais=${sinais} imovel=${imovel} />
      <p class="texto-apoio" role="status">A explicação destes pontos não pôde ser carregada.</p>
      <div class="detalhe-acoes">
        <${Botao} variante="secundario" tamanho="pequeno" icone="atualizar" onClick=${aoTentar} data-teste="tentar-regras">Tentar de novo<//>
      </div>`;
  } else {
    conteudo = html`${regras.length
        ? html`<ul class="detalhe-pontos-lista">
            ${regras.map((r) => html`<${Ponto} key=${r.id} regra=${r} imovel=${imovel} />`)}
          </ul>`
        : null}
      ${semRegra.length ? html`<${SoRotulos} sinais=${semRegra} imovel=${imovel} />` : null}`;
  }
  return html`<${Secao} titulo="Pontos de atenção" nome="pontos">
    ${conteudo}
    <${RegrasGerais} imovel=${imovel} />
  <//>`;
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
