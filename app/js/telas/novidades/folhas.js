/**
 * Folhas da tela Novidades: a lista completa de novos e o texto de um relatório.
 */
import { html, useMemo } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { usarDocumento } from "../../nucleo/colecoes.js";
import { navegar } from "../../nucleo/rotas.js";
import { plural } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { copiarComAviso } from "../../ui/Copiar.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Folha } from "../../ui/Folha.js";
import { Icone } from "../../ui/icones.js";
import { Markdown } from "../../ui/Markdown.js";
import { Selo } from "../../ui/Selo.js";
import { dataDoRelatorio, novosPorBusca, retratoDoRelatorio, secoesDoRelatorio, textoSemTitulo } from "./calculo.js";
import { LinhaImovel } from "./linha.js";

/** dados: {buscaId} ou {buscaId: null} para os novos que não combinam com nenhuma busca ativa. */
export function FolhaNovos({ dados, aoFechar, inerte }) {
  const { dados: base, buscas, novos, agora, acoes } = usarEstado();
  const calculo = useMemo(
    () => novosPorBusca({ imoveis: base.imoveis, buscas, novos, agora }),
    [base.imoveis, buscas, novos, agora],
  );
  const grupo = dados?.buscaId ? calculo.grupos.find((g) => g.busca.id === dados.buscaId) ?? null : null;
  const itens = dados?.buscaId ? grupo?.itens ?? [] : calculo.fora;
  const abrirBusca = () => {
    acoes.definirFiltro(grupo.busca, grupo.busca.id);
    navegar("explorar");
  };
  return html`<${Folha}
    titulo=${grupo ? "Novos nesta busca" : "Outros imóveis novos"}
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-novos"
    rodape=${grupo ? html`<${Botao} variante="secundario" largo=${true} onClick=${abrirBusca} data-teste="abrir-busca">Ver a busca no Explorar<//>` : null}
  >
    <p class="novidades-folha-resumo">
      ${grupo ? `${grupo.busca.nome}: ` : ""}${plural(itens.length, "imóvel novo", "imóveis novos")}${grupo
        ? ""
        : " fora das suas buscas ativas"}.
    </p>
    ${itens.length
      ? html`<ul class="novidades-linhas">${itens.map((imovel) => html`<${LinhaImovel} key=${imovel.id} imovel=${imovel} agora=${agora} />`)}</ul>`
      : null}
  <//>`;
}

/** Seção do relatório: o resumo e as de uma frase só ficam à vista; as outras abrem ao toque. */
function SecaoDoRelatorio({ secao }) {
  if (secao.aberta || secao.breve) {
    return html`<section class="novidades-rel-secao" data-teste="secao-relatorio">
      <h3>${secao.titulo}</h3>
      <${Markdown} texto=${secao.texto} />
    </section>`;
  }
  return html`<details class="novidades-rel-recolhida" data-teste="secao-relatorio">
    <summary>
      <h3>${secao.titulo}</h3>
      ${secao.itens ? html`<span class="novidades-rel-total">${plural(secao.itens, "item", "itens")}</span>` : null}
      <${Icone} nome="seta-baixo" tamanho=${20} />
    </summary>
    <${Markdown} texto=${secao.texto} />
  </details>`;
}

export function FolhaRelatorio({ dados, aoFechar, inerte }) {
  const { acoes } = usarEstado();
  const { doc, sincronizada } = usarDocumento("relatorios", dados?.id);
  const texto = textoSemTitulo(doc?.texto);
  const partes = useMemo(() => secoesDoRelatorio(texto), [texto]);
  const copiar = () => copiarComAviso(acoes, doc.texto, `Relatório de ${dataDoRelatorio(doc).split(" · ")[0]} copiado`, "Copiar relatório");

  let corpo;
  if (texto) {
    corpo = html`<div class="novidades-relatorio" data-teste="texto-relatorio">
      ${doc.exemplo === true ? html`<p class="novidades-relatorio-topo"><${Selo} tom="ouro-suave">Demonstração<//></p>` : null}
      ${partes.abertura ? html`<${Markdown} texto=${partes.abertura} />` : null}
      ${partes.secoes.map((secao, n) => html`<${SecaoDoRelatorio} key=${n} secao=${secao} />`)}
      ${partes.fecho ? html`<${Markdown} texto=${partes.fecho} />` : null}
      <${Botao} variante="fantasma" tamanho="pequeno" icone="info" classe="novidades-rel-glossario" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("glossario")} data-teste="relatorio-glossario">O que significam os termos<//>
    </div>`;
  } else if (doc) corpo = html`<p>Este relatório foi gravado sem texto.</p>`;
  else if (sincronizada) corpo = html`<p>Este relatório não existe mais.</p>`;
  else {
    corpo = html`<div role="status" class="novidades-esqueleto">
      <span class="so-leitor">Carregando o relatório</span>
      <${Esqueleto} largura="50%" altura="18px" /><${Esqueleto} /><${Esqueleto} largura="86%" /><${Esqueleto} largura="92%" />
    </div>`;
  }

  return html`<${Folha}
    titulo="Relatório"
    aoFechar=${aoFechar}
    inerte=${inerte}
    cheia=${true}
    idTeste="folha-relatorio"
    rodape=${texto ? html`<${Botao} variante="secundario" icone="copiar" largo=${true} onClick=${copiar} data-teste="copiar-relatorio">Copiar texto<//>` : null}
  >
    ${doc ? html`<p class="novidades-relatorio-data">${dataDoRelatorio(doc)}</p>` : null}
    ${texto ? html`<p class="novidades-relatorio-retrato" data-teste="relatorio-retrato">${retratoDoRelatorio(doc)}</p>` : null}
    ${corpo}
  <//>`;
}
