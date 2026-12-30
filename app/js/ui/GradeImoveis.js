/**
 * Grade de cartões ligada ao estado do app: selo "Novo", coração (catálogo) e relógio já resolvidos.
 */
import { html } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { CartaoImovel } from "./CartaoImovel.js";
import { EsqueletoCartao } from "./Esqueleto.js";
import { EstadoVazio } from "./EstadoVazio.js";
import { usarAcompanhar } from "./usarAcompanhar.js";
import { memo } from "./util.js";

/**
 * Lista de cartões memorizada: o estado do app muda a cada toque na folha de filtros, e com centenas de
 * imóveis refazer a grade por trás dela deixava o toque lento.
 */
const Cartoes = memo(function Cartoes({ imoveis, agora, novos, catalogo, aoAlternarSalvo, filtroDePreco }) {
  return html`<div class="grade">
    ${imoveis.map(
      (imovel, i) => html`<${CartaoImovel}
        key=${imovel.id}
        imovel=${imovel}
        agora=${agora}
        novo=${novos.has(imovel.id)}
        salvo=${catalogo.has(imovel.id)}
        aoAlternarSalvo=${aoAlternarSalvo}
        ordem=${i}
        filtroDePreco=${filtroDePreco}
      />`,
    )}
  </div>`;
});

/**
 * @param {object} props
 * @param {object[]} props.imoveis registros completos, já filtrados e ordenados
 */
export function GradeImoveis({ imoveis }) {
  const { agora, novos, catalogo, filtro } = usarEstado();
  const acompanhar = usarAcompanhar();
  return html`<${Cartoes}
    imoveis=${imoveis}
    agora=${agora}
    novos=${novos}
    catalogo=${catalogo}
    aoAlternarSalvo=${acompanhar}
    filtroDePreco=${filtro.preco_min !== null || filtro.preco_max !== null}
  />`;
}

/** Grade em carregamento. */
export function EsqueletoGrade({ quantidade = 6 }) {
  return html`<div role="status">
    <span class="so-leitor">Carregando os imóveis</span>
    <div class="grade">${Array.from({ length: quantidade }, (_, i) => html`<${EsqueletoCartao} key=${i} />`)}</div>
  </div>`;
}

/** Erro de carga dos dados, com nova tentativa. Use quando `dados.fase === "erro"`. */
export function ErroDosDados() {
  const { acoes } = usarEstado();
  return html`<${EstadoVazio}
    icone="alerta"
    titulo="Não foi possível carregar os dados"
    texto="Verifique a conexão e tente de novo. Seu catálogo e suas buscas continuam guardados."
    acao=${{ rotulo: "Tentar de novo", icone: "atualizar", aoAcionar: acoes.recarregarDados }}
    data-teste="erro-dados"
  />`;
}
