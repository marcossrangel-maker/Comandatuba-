/** Documentos e links, descrição do anúncio, histórico e outras fontes. */
import { html, useLayoutEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { usarRegras } from "../../nucleo/regras.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { dataCurta, dataHoraBreve, juntarValores, moeda, plural, rotuloStatus, tituloCurto } from "../../dominio/formato.js";
import { nomeDaFonte } from "../../dominio/fontes.js";
import { situacao, tribunalDe } from "../../dominio/imovel.js";
import { Botao } from "../../ui/Botao.js";
import { copiarComAviso } from "../../ui/Copiar.js";
import { Icone } from "../../ui/icones.js";
import { classes, usarId } from "../../ui/util.js";
import { buscaNoMapa, documentosAusentes, documentosDe, dominioDe, historicoDe, processoDoTjsp } from "./calculos.js";
import { agruparOutrasFontes } from "./fontes-calculo.js";
import { OutraData } from "./OutraData.js";
import { NomesExplicados } from "./Termos.js";
import { Secao } from "./Secao.js";

function LinhaLink({ icone, titulo, apoio, url, teste }) {
  const atributos = atributosLinkExterno(url);
  if (!atributos) return null;
  return html`<li>
    <a class="detalhe-link" ...${atributos} data-teste=${teste}>
      <${Icone} nome=${icone} tamanho=${22} />
      <span class="detalhe-link-texto">
        <span class="detalhe-link-titulo">${titulo}</span>
        ${apoio ? html`<span class="texto-apoio">${apoio}</span>` : null}
      </span>
      <${Icone} nome="link-externo" tamanho=${18} classe="detalhe-seta" />
      <span class="so-leitor">(abre em outra janela)</span>
    </a>
  </li>`;
}

/** Consultas dos autos no portal do tribunal em que o processo corre, conforme a lista do catálogo. */
function consultasDoProcesso(catalogo, imovel) {
  const tribunal = tribunalDe(imovel) ?? (processoDoTjsp(imovel.processo) ? "TJSP" : null);
  if (!catalogo || !tribunal) return [];
  return catalogo.checklist.filter((i) => i.tribunal === tribunal && i.id.startsWith("autos_") && i.url);
}

/** Número do processo com cópia: os portais abrem em um formulário, e o número precisa ser colado lá. */
function Processo({ imovel }) {
  const { processo } = imovel;
  const { acoes } = usarEstado();
  const { catalogo } = usarRegras();
  const consultas = consultasDoProcesso(catalogo, imovel);
  return html`<li class="detalhe-processo" data-teste="processo">
      <span class="detalhe-link-texto">
        <span class="texto-apoio">Processo</span>
        <span class="detalhe-link-titulo detalhe-numeral">${processo}</span>
        ${consultas.length ? null : html`<span class="texto-apoio">Consulte no portal do tribunal onde ele corre.</span>`}
      </span>
      <${Botao} variante="fantasma" tamanho="pequeno" data-teste="copiar-processo"
        onClick=${() => copiarComAviso(acoes, processo, "Número do processo copiado")}>Copiar<span class="so-leitor"> número do processo</span><//>
    </li>
    ${consultas.map(
      (item, i) => html`<${LinhaLink}
        key=${item.id}
        icone="martelo"
        titulo=${i === 0 && item.id === "autos_processo" ? "Consultar processo" : item.titulo}
        apoio=${[dominioDe(item.url), item.url_confirmada === false ? "endereço a conferir" : ""].filter(Boolean).join(", ")}
        url=${item.url}
        teste=${`consulta-${item.id}`}
      />`,
    )}`;
}

/** @param {{imovel: object}} props */
export function Documentos({ imovel }) {
  const site = atributosLinkExterno(imovel.url);
  const docs = documentosDe(imovel);
  const ausentes = documentosAusentes(imovel);
  const mapa = buscaNoMapa(imovel);
  const doLeiloeiro = imovel.leiloeiro || imovel.modalidade === "judicial" || imovel.modalidade === "extrajudicial";

  return html`<${Secao} titulo="Documentos e links" nome="documentos">
    ${site
      ? html`<${Botao} largo icone="link-externo" ...${site} data-teste="site-leiloeiro">
            ${doLeiloeiro ? "Ver no site do leiloeiro" : "Ver no site de origem"}
          <//>
          <p class="detalhe-destino texto-apoio">${dominioDe(imovel.url)}</p>`
      : html`<p class="detalhe-ausente">O link do anúncio não foi informado.</p>`}
    <ul class="detalhe-links">
      ${docs.map(
        (d) => html`<${LinhaLink} key=${d.url} icone="documento" titulo=${d.rotulo} apoio=${d.titulo || dominioDe(d.url)} url=${d.url} teste=${`doc-${d.tipo}`} />`,
      )}
      ${ausentes.length
        ? html`<li class="detalhe-sem-doc" data-teste="docs-ausentes">
            <${Icone} nome="info" tamanho=${22} /><span>Sem link no anúncio: <${NomesExplicados} itens=${ausentes} />.</span>
          </li>`
        : null}
      ${imovel.processo ? html`<${Processo} imovel=${imovel} />` : null}
      ${mapa ? html`<${LinhaLink} icone="mapa" titulo="Ver no mapa" apoio=${mapa.apoio} url=${mapa.url} teste="ver-mapa" />` : null}
    </ul>
  <//>`;
}

/** @param {{imovel: object}} props */
export function Descricao({ imovel }) {
  const [aberta, definirAberta] = useState(false);
  const [cortada, definirCortada] = useState(false);
  const ref = useRef(null);
  const id = usarId("detalhe-descricao");
  const texto = imovel.descricao.trim();

  // O botão só aparece quando o texto recolhido fica mesmo cortado nesta largura.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || aberta) return undefined;
    const medir = () => definirCortada(el.scrollHeight > el.clientHeight + 2);
    medir();
    if (typeof ResizeObserver !== "function") return undefined;
    const observador = new ResizeObserver(medir);
    observador.observe(el);
    return () => observador.disconnect();
  }, [texto, aberta]);

  return html`<${Secao} titulo="Descrição do anúncio" nome="descricao">
    ${texto
      ? html`<p class=${classes("detalhe-descricao", !aberta && "detalhe-descricao-curta")} id=${id} ref=${ref}>${texto}</p>
          ${cortada || aberta
            ? html`<${Botao}
                variante="fantasma"
                classe="detalhe-ler-mais"
                aria-expanded=${aberta ? "true" : "false"}
                aria-controls=${id}
                onClick=${() => definirAberta(!aberta)}
                data-teste="ler-mais"
              >
                ${aberta ? "Ler menos" : "Ler mais"}
              <//>`
            : null}`
      : html`<p class="detalhe-ausente">O anúncio não traz descrição.</p>`}
  <//>`;
}

/** @param {{id: string, primeiraVez?: string}} props */
export function Historico({ id, primeiraVez }) {
  const { dados } = usarEstado();
  const eventos = historicoDe(id, dados.mudancas, primeiraVez);
  if (eventos.length === 0) return null;
  return html`<${Secao} titulo="Histórico" nome="historico">
    <ol class="detalhe-historico">
      ${eventos.map((e) => html`<li key=${e.chave}><span class="texto-apoio">${e.quando}</span><span>${juntarValores(e.texto)}</span></li>`)}
    </ol>
  <//>`;
}

/** Vários anúncios do mesmo site: uma linha que abre a lista, para não tomar a tela. */
function GrupoDeAnuncios({ grupo }) {
  return html`<li>
    <details class="detalhe-grupo" data-teste="grupo-de-anuncios">
      <summary class="detalhe-link">
        <${Icone} nome="link-externo" tamanho=${22} />
        <span class="detalhe-link-texto">
          <span class="detalhe-link-titulo">${grupo.dominio}</span>
          <span class="texto-apoio">${grupo.resumo} do mesmo imóvel</span>
        </span>
        <${Icone} nome="seta-baixo" tamanho=${18} classe="detalhe-seta" />
      </summary>
      <ul class="detalhe-links detalhe-grupo-itens">
        ${grupo.itens.map(
          (item, i) => html`<${LinhaLink} key=${item.url} icone="link-externo" titulo=${`Anúncio ${i + 1}`} apoio=${item.apoio} url=${item.url} teste="outra-fonte" />`,
        )}
      </ul>
    </details>
  </li>`;
}

/** Outro registro da mesma matrícula: abre a página dele no app. */
function LinhaRelacionado({ imovel, agora }) {
  const s = situacao(imovel, agora);
  const apoio = [
    s.status !== "aberto" ? rotuloStatus(s.status) : "",
    s.lance !== null ? moeda(s.lance, { compacto: true }) : "",
    s.quando !== null ? dataCurta(s.praca.data, { comAno: true }) : "",
  ]
    .filter(Boolean)
    .join(" · ");
  return html`<li>
    <a class="detalhe-link" href=${hrefDe("imovel", imovel.id)} data-teste="relacionado">
      <${Icone} nome="documento" tamanho=${22} />
      <span class="detalhe-link-texto">
        <span class="detalhe-link-titulo">${tituloCurto(imovel)}</span>
        ${apoio ? html`<span class="texto-apoio">${apoio}</span>` : null}
      </span>
      <${Icone} nome="seta-direita" tamanho=${18} classe="detalhe-seta" />
    </a>
  </li>`;
}

/**
 * Outros anúncios do mesmo imóvel, agrupados pelo site, e outros registros da mesma matrícula.
 * @param {{imovel: object}} props
 */
export function OutrasFontes({ imovel }) {
  const { dados, agora } = usarEstado();
  const nome = (id) => nomeDaFonte((dados.meta?.fontes ?? []).find((f) => f?.id === id) ?? { id }).nome;
  const grupos = agruparOutrasFontes(imovel.outras_fontes, { lance: imovel.lance_min });
  const total = grupos.reduce((n, g) => n + g.itens.length, 0);
  const relacionados = (imovel.relacionados ?? []).map((id) => dados.porId.get(id)).filter(Boolean);
  const visto = dataHoraBreve(imovel.visto_em);
  return html`${grupos.length
      ? html`<${Secao} titulo="Também anunciado em" nome="outras-fontes">
          ${total > 1
            ? html`<p class="texto-apoio" data-teste="outras-fontes-nota">
                É o mesmo imóvel em ${plural(total, "outro anúncio", "outros anúncios")}. Valor e data podem divergir de um para
                outro: confira no site antes de decidir.
              </p>`
            : null}
          <${OutraData} imovel=${imovel} agora=${agora} nome="outra-data-fontes" />
          <ul class="detalhe-links">
            ${grupos.map((g) =>
              g.recolhido
                ? html`<${GrupoDeAnuncios} key=${g.dominio} grupo=${g} />`
                : g.itens.map(
                    (item, i) => html`<${LinhaLink}
                      key=${item.url}
                      icone="link-externo"
                      titulo=${g.dominio}
                      apoio=${[g.itens.length > 1 ? `Anúncio ${i + 1} de ${g.itens.length}` : "", item.apoio].filter(Boolean).join(" · ")}
                      url=${item.url}
                      teste="outra-fonte"
                    />`,
                  ),
            )}
          </ul>
        <//>`
      : null}
    ${relacionados.length
      ? html`<${Secao} titulo="Mesma matrícula" nome="relacionados">
          <p class="texto-apoio">
            ${relacionados.length === 1 ? "Outro registro" : "Outros registros"} com a mesma matrícula neste município. Pode ser
            outro leilão do mesmo imóvel, outra fração ou um anúncio repetido com valores diferentes.
          </p>
          <ul class="detalhe-links">
            ${relacionados.map((r) => html`<${LinhaRelacionado} key=${r.id} imovel=${r} agora=${agora} />`)}
          </ul>
        <//>`
      : null}
    ${imovel.fonte || visto
      ? html`<p class="detalhe-origem texto-apoio">
          ${[imovel.fonte ? `Fonte: ${nome(imovel.fonte)}` : "", visto ? `visto pela última vez em ${visto}` : ""].filter(Boolean).join(", ")}.
        </p>`
      : null}`;
}
