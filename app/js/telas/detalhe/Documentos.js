/** Documentos e links, descrição do anúncio, histórico e outras fontes. */
import { html, useLayoutEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { caminhosDoProcesso, consultasDosAutos, termoDoGlossario, usarRegras } from "../../nucleo/regras.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { dataCurta, dataHoraBreve, juntarValores, moeda, plural, rotuloStatus, tituloCurto } from "../../dominio/formato.js";
import { nomeDaFonte } from "../../dominio/fontes.js";
import { prazoDe, situacao } from "../../dominio/imovel.js";
import { Botao } from "../../ui/Botao.js";
import { copiarComAviso } from "../../ui/Copiar.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { classes, usarId } from "../../ui/util.js";
import { buscaNoMapa, documentosAusentes, documentosDe, dominioDe, historicoDe, nomeDoCartorio, reais } from "./calculos.js";
import { dataDaLinha, linhasDeOutrasFontes, resumoDasFontes, separarDocumentos, separarIguais, siteDe } from "./fontes-calculo.js";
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

const enderecoDe = (item) => [dominioDe(item.url), item.url_confirmada === false ? "endereço a conferir" : ""].filter(Boolean).join(", ");

/** O item geral dos autos tem título de tarefa: como link, diz o portal que abre. */
const tituloDaConsulta = (item, primeiroComNumero) => {
  if (item.id !== "autos_processo") return item.titulo;
  return primeiroComNumero ? "Consultar processo" : "Processo no TJSP (e-SAJ)";
};

/** Links para consultar os autos, com o número do processo à mão ou não. */
const linksDosAutos = (consultas, comNumero) =>
  consultas.map(
    (item, i) => html`<${LinhaLink}
      key=${item.id}
      icone="martelo"
      titulo=${tituloDaConsulta(item, comNumero && i === 0)}
      apoio=${enderecoDe(item)}
      url=${item.url}
      teste=${`consulta-${item.id}`}
    />`,
  );

/** Os títulos dos portais já são links: a explicação dos nomes deles vai em uma linha própria. */
function NomesDosPortais({ consultas, catalogo }) {
  const doTjsp = consultas.some((c) => c.id === "autos_processo" || c.id === "autos_eproc");
  if (!doTjsp || !termoDoGlossario(catalogo, "esaj_eproc")) return null;
  return html`<li class="detalhe-onde-aviso" data-teste="nomes-dos-portais"><${Termo} id="esaj_eproc">O que são o e-SAJ e o eproc<//></li>`;
}

/** Número do processo com cópia: os portais abrem em um formulário, e o número precisa ser colado lá. */
function Processo({ imovel }) {
  const informado = !imovel.processo;
  const processo = informado ? imovel.processo_informado : imovel.processo;
  const { acoes } = usarEstado();
  const { catalogo } = usarRegras();
  // Há processo: para achar o portal vale a leitura de leilão judicial, mesmo que o anúncio não diga a modalidade.
  const consultas = consultasDosAutos(catalogo, { ...imovel, modalidade: "judicial" });
  return html`<li class="detalhe-processo" data-teste="processo">
      <span class="detalhe-link-texto">
        <span class="texto-apoio">${informado ? "Processo informado por você:" : "Processo"}</span>
        <span class="detalhe-link-titulo detalhe-numeral">${processo}</span>
        ${informado ? html`<span class="texto-apoio">O anúncio não traz o número: confira no edital se é o deste leilão.</span>` : null}
        ${consultas.length ? null : html`<span class="texto-apoio">Consulte no portal do tribunal onde ele corre.</span>`}
      </span>
      <${Botao} variante="fantasma" tamanho="pequeno" data-teste="copiar-processo"
        onClick=${() => copiarComAviso(acoes, processo, "Número do processo copiado")}>Copiar<span class="so-leitor"> número do processo</span><//>
    </li>
    ${linksDosAutos(consultas, true)}
    <${NomesDosPortais} consultas=${consultas} catalogo=${catalogo} />`;
}

/** Portal dos registradores, com o que a pessoa vai precisar digitar lá: o número da matrícula e o cartório. */
function OndeMatricula({ imovel, catalogo }) {
  const item = catalogo?.checklist.find((i) => i.id === "matricula_atualizada" && i.url);
  if (!item) return null;
  const cartorio = nomeDoCartorio(imovel.cartorio);
  const numero = imovel.matricula ? `Matrícula ${imovel.matricula}` : "";
  const sabido = [numero, cartorio].filter(Boolean).join(", ");
  const falta = [numero ? "" : "o número", cartorio ? "" : "o cartório"].filter(Boolean).join(" nem ");
  const dados = [sabido, falta ? `O anúncio não traz ${falta}` : ""].filter(Boolean).join(". ");
  return html`<${LinhaLink} icone="documento" titulo="Matrícula no portal dos registradores"
    apoio=${`${dados}. ${enderecoDe(item)}`} url=${item.url} teste="onde-matricula" />`;
}

/**
 * O que fazer quando faltam o edital, a matrícula ou o processo: a página do lote, o portal dos registradores e a consulta
 * do tribunal (os endereços são os do checklist do catálogo), e anotar o que achar.
 */
function OndeProcurar({ imovel }) {
  const { catalogo: acompanhados, acoes } = usarEstado();
  const { catalogo } = usarRegras();
  const semProcesso = imovel.modalidade === "judicial" && !imovel.processo && !imovel.processo_informado;
  const ausentes = documentosAusentes(imovel).map((d) => d.termo);
  const semEdital = ausentes.includes("edital");
  const semMatricula = ausentes.includes("matricula");
  if (!semProcesso && !semEdital && !semMatricula) return null;
  const { consultas, aviso } = semProcesso ? caminhosDoProcesso(catalogo, imovel) : { consultas: [], aviso: "" };
  const pagina = imovel.modalidade === "venda_direta" ? "página do imóvel no site de quem vende" : "página do lote no site do leiloeiro";
  const acompanha = acompanhados.has(imovel.id);
  return html`<div class="detalhe-onde" data-teste="onde-procurar">
    <h3 class="detalhe-subtitulo">Onde procurar</h3>
    <ul class="detalhe-links">
      ${semEdital
        ? html`<${LinhaLink} icone="link-externo" titulo=${`Edital, na ${pagina}`} apoio=${dominioDe(imovel.url)} url=${imovel.url} teste="onde-anuncio" />`
        : null}
      ${semMatricula ? html`<${OndeMatricula} imovel=${imovel} catalogo=${catalogo} />` : null}
      ${aviso ? html`<li class="detalhe-onde-aviso" data-teste="onde-aviso">${aviso}</li>` : null}
      ${linksDosAutos(consultas, false)}
      <${NomesDosPortais} consultas=${consultas} catalogo=${catalogo} />
    </ul>
    <p class="texto-apoio">
      ${semProcesso ? "Se achar o número do processo, informe ao pedir a análise do imóvel. " : ""}Anote o que achar em
      "Checklist e anotações"${acompanha ? "." : ", que aparece quando você acompanha o imóvel."}
    </p>
    ${acompanha
      ? html`<${Botao} variante="fantasma" tamanho="pequeno" aria-haspopup="dialog"
          onClick=${() => acoes.abrirFolha("catalogo-item", { id: imovel.id, foco: "checklist" })} data-teste="onde-anotar">Abrir checklist e anotações<//>`
      : null}
  </div>`;
}

/** Documento com o site de onde vem, para não haver dois links com o mesmo nome. */
const linhasDeDocs = (docs) =>
  docs.map(
    (d) => html`<${LinhaLink} key=${d.url} icone="documento" titulo=${html`${d.rotulo}<span class="detalhe-doc-site">, ${siteDe(d.url)}</span>`}
      apoio=${d.titulo} url=${d.url} teste=${`doc-${d.tipo}`} />`,
  );

/** @param {{imovel: object, prazo: object}} props prazo: prazoDe() */
export function Documentos({ imovel, prazo }) {
  const site = atributosLinkExterno(imovel.url);
  const { deste, deOutros } = separarDocumentos(imovel, documentosDe(imovel));
  const ausentes = documentosAusentes(imovel);
  const mapa = buscaNoMapa(imovel);
  const doLeiloeiro = imovel.leiloeiro || imovel.modalidade === "judicial" || imovel.modalidade === "extrajudicial";

  return html`<${Secao} titulo="Documentos e links" nome="documentos">
    ${prazo.divergente
      ? html`<p class="detalhe-datas-divergem" data-teste="docs-datas-divergentes">
          <${Icone} nome="alerta" tamanho=${20} />
          <span>As datas divergem entre os anúncios. Confira a data no edital de cada anúncio e, em leilão judicial, nos <${Termo} id="autos">autos<//> do processo.</span>
        </p>`
      : null}
    ${site
      ? html`<${Botao} largo icone="link-externo" ...${site} data-teste="site-leiloeiro">
            ${doLeiloeiro ? "Ver no site do leiloeiro" : "Ver no site de origem"}
          <//>
          <p class="detalhe-destino texto-apoio">${dominioDe(imovel.url)}</p>`
      : html`<p class="detalhe-ausente">O link do anúncio não foi informado.</p>`}
    <ul class="detalhe-links">
      ${linhasDeDocs(deste)}
      ${ausentes.length
        ? html`<li class="detalhe-sem-doc" data-teste="docs-ausentes">
            <${Icone} nome="info" tamanho=${22} /><span>Sem link no anúncio: <${NomesExplicados} itens=${ausentes} />.</span>
          </li>`
        : null}
      ${imovel.processo || imovel.processo_informado ? html`<${Processo} imovel=${imovel} />` : null}
      ${mapa ? html`<${LinhaLink} icone="mapa" titulo="Ver no mapa" apoio=${mapa.apoio} url=${mapa.url} teste="ver-mapa" />` : null}
    </ul>
    ${deOutros.length
      ? html`<div class="detalhe-onde" data-teste="docs-de-outros">
          <h3 class="detalhe-subtitulo">De outros anúncios do mesmo imóvel</h3>
          <ul class="detalhe-links">
            ${linhasDeDocs(deOutros)}
          </ul>
        </div>`
      : null}
    <${OndeProcurar} imovel=${imovel} />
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

/** Data, valor e site de uma linha da tabela, com a marca do que não bate com o anúncio mostrado. */
function TextoDaLinha({ linha }) {
  return html`<span class="detalhe-link-texto">
    <span class="detalhe-link-titulo detalhe-fonte-dados">
      <span>${linha.data || "Sem data"}</span> · <span>${linha.lance || "Sem valor"}</span> · ${" "}
      <span>${linha.site} (${plural(linha.itens.length, "anúncio", "anúncios")})</span>
    </span>
    ${linha.difere ? html`<span class="detalhe-fonte-difere"><${Icone} nome="alerta" tamanho=${16} />${linha.difere}</span>` : null}
    ${linha.naAvaliacao ? html`<span class="texto-apoio" data-teste="igual-a-avaliacao">Valor igual à avaliação: pode não ser o lance mínimo</span>` : null}
  </span>`;
}

/** Linha da tabela de outros anúncios: um só abre direto; vários no mesmo site ficam recolhidos. */
function LinhaDeFonte({ linha }) {
  const sozinho = linha.itens.length === 1 ? atributosLinkExterno(linha.itens[0].url) : null;
  const difere = linha.difere ? "sim" : "nao";
  if (sozinho) {
    return html`<li data-teste="linha-de-fonte" data-difere=${difere}>
      <a class="detalhe-link" ...${sozinho} data-teste="outra-fonte">
        <${TextoDaLinha} linha=${linha} />
        <${Icone} nome="link-externo" tamanho=${18} classe="detalhe-seta" />
        <span class="so-leitor">(abre em outra janela)</span>
      </a>
    </li>`;
  }
  return html`<li data-teste="linha-de-fonte" data-difere=${difere}>
    <details class="detalhe-grupo" data-teste="grupo-de-anuncios">
      <summary class="detalhe-link">
        <${TextoDaLinha} linha=${linha} />
        <${Icone} nome="seta-baixo" tamanho=${18} classe="detalhe-seta" />
      </summary>
      <ul class="detalhe-links detalhe-grupo-itens">
        ${linha.itens.map((item, i) => html`<${LinhaLink} key=${item.url} icone="link-externo" titulo=${`Anúncio ${i + 1}`} url=${item.url} teste="outra-fonte" />`)}
      </ul>
    </details>
  </li>`;
}

/** Anúncios que não dizem data nem valor: uma linha só, que abre a lista. */
function SemDados({ vazios }) {
  if (vazios.length === 0) return null;
  return html`<details class="detalhe-gerais" data-teste="anuncios-sem-dados">
    <summary>
      <span>${plural(vazios.length, "anúncio", "anúncios")} sem data nem valor</span>
      <${Icone} nome="seta-baixo" tamanho=${20} classe="detalhe-seta" />
    </summary>
    <ul class="detalhe-links">
      ${vazios.map((v, i) => html`<${LinhaLink} key=${v.url} icone="link-externo" titulo=${`${v.site}, anúncio ${i + 1}`} url=${v.url} teste="outra-fonte" />`)}
    </ul>
  </details>`;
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
 * Outros anúncios do mesmo imóvel, em ordem de data, com o que cada um diz, e outros registros da mesma matrícula.
 * @param {{imovel: object}} props
 */
export function OutrasFontes({ imovel }) {
  const { dados, agora } = usarEstado();
  const nome = (id) => nomeDaFonte((dados.meta?.fontes ?? []).find((f) => f?.id === id) ?? { id }).nome;
  const linhas = linhasDeOutrasFontes(imovel);
  const { aVista, iguais, quantosIguais, vazios } = separarIguais(linhas);
  const s = situacao(imovel, agora);
  const prazo = prazoDe(imovel, s, agora);
  const mostrado = [s.quando !== null ? dataDaLinha(s.praca.data) : "", s.lance !== null ? reais(s.lance) : ""].filter(Boolean).join(" · ");
  const relacionados = (imovel.relacionados ?? []).map((id) => dados.porId.get(id)).filter(Boolean);
  const visto = dataHoraBreve(imovel.visto_em);
  return html`${linhas.length
      ? html`<${Secao} titulo="Também anunciado em" nome="outras-fontes">
          <p class="texto-apoio" data-teste="outras-fontes-nota">
            ${resumoDasFontes(linhas)} ${mostrado ? `Este anúncio marca ${juntarValores(mostrado)}. ` : ""}${prazo.divergente
              ? `A contagem desta tela usa a data mais próxima, ${dataDaLinha(prazo.iso)}. `
              : ""}Confira no site antes de decidir.
          </p>
          ${aVista.length
            ? html`<ul class="detalhe-links">
                ${aVista.map((l) => html`<${LinhaDeFonte} key=${l.chave} linha=${l} />`)}
              </ul>`
            : null}
          ${iguais.length
            ? html`<details class="detalhe-gerais" data-teste="anuncios-iguais">
                <summary>
                  <span>Ver ${quantosIguais === 1 ? "o anúncio igual" : `os ${quantosIguais} anúncios iguais`}</span>
                  <${Icone} nome="seta-baixo" tamanho=${20} classe="detalhe-seta" />
                </summary>
                <ul class="detalhe-links">
                  ${iguais.map((l) => html`<${LinhaDeFonte} key=${l.chave} linha=${l} />`)}
                </ul>
              </details>`
            : null}
          <${SemDados} vazios=${vazios} />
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
