/**
 * Visão de mapa da tela Explorar: bolhas por município sobre a malha do estado e, abaixo, a mesma
 * informação em lista. Carregada sob demanda por telas/explorar.js, que passa os imóveis já filtrados.
 */
import { html, useEffect, useMemo, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { carregarMapa, mapaCarregado, prepararMapa } from "../nucleo/mapa.js";
import { urlDoApp } from "../nucleo/plataforma.js";
import { numero, plural } from "../dominio/formato.js";
import { Botao } from "../ui/Botao.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { Icone } from "../ui/icones.js";
import { agruparPorMunicipio } from "./explorar/mapa-calculo.js";
import { existeNaMalha } from "./explorar/mapa-folha.js";
import { Quadro } from "./explorar/mapa-quadro.js";

const PRIMEIROS = 8;
const ID_LEGENDA = "mapa-legenda";

/** Malha obtida em nova tentativa: carregarMapa() guarda a primeira resposta, mesmo com falha. */
let malhaDaNovaTentativa = null;

async function tentarDeNovo() {
  try {
    const resposta = await fetch(urlDoApp("ref/sp-mapa.json"));
    malhaDaNovaTentativa = resposta.ok ? prepararMapa(await resposta.json()) : null;
  } catch {
    malhaDaNovaTentativa = null;
  }
  return malhaDaNovaTentativa;
}

function usarMalha() {
  const [mapa, definirMapa] = useState(() => mapaCarregado() ?? malhaDaNovaTentativa);
  const [fase, definirFase] = useState(mapa ? "ok" : "carregando");
  const [tentativa, definirTentativa] = useState(0);
  useEffect(() => {
    if (mapa) return undefined;
    let vivo = true;
    definirFase("carregando");
    (tentativa === 0 ? carregarMapa() : tentarDeNovo()).then((pronto) => {
      if (!vivo) return;
      if (pronto) definirMapa(pronto);
      definirFase(pronto ? "ok" : "erro");
    });
    return () => {
      vivo = false;
    };
  }, [tentativa]);
  return { mapa, fase, repetir: () => definirTentativa((n) => n + 1) };
}

function ListaDeMunicipios({ grupos, aoAbrir }) {
  const [todos, definirTodos] = useState(false);
  const visiveis = todos ? grupos : grupos.slice(0, PRIMEIROS);
  return html`<section class="mapa-lista" aria-labelledby="mapa-lista-titulo">
    <h3 class="titulo-secao mapa-lista-titulo" id="mapa-lista-titulo">Por município</h3>
    <ul>
      ${visiveis.map(
        (g) => html`<li key=${g.ibge}>
          <button
            type="button"
            class="mapa-linha"
            aria-haspopup="dialog"
            data-teste="mapa-municipio-linha"
            data-ibge=${g.ibge}
            onClick=${() => aoAbrir([g.ibge], g.nome)}
          >
            <span class="mapa-linha-nome">${g.nome}</span>
            ${g.km !== null ? html`<span class="mapa-linha-apoio">${numero(Math.round(g.km), 0)} km<span class="so-leitor"> de São Paulo</span></span>` : null}
            <span class="mapa-linha-numero">${g.quantidade}<span class="so-leitor">${g.quantidade === 1 ? " imóvel" : " imóveis"}</span></span>
            <${Icone} nome="seta-direita" tamanho=${18} />
          </button>
        </li>`,
      )}
    </ul>
    ${grupos.length > PRIMEIROS
      ? html`<${Botao} variante="secundario" largo=${true} aria-expanded=${todos ? "true" : "false"} onClick=${() => definirTodos(!todos)} data-teste="mapa-ver-todos">
          ${todos ? "Mostrar menos" : `Ver os ${grupos.length} municípios`}
        <//>`
      : null}
  </section>`;
}

/** @param {{imoveis: object[]}} props resultados filtrados e ordenados, nunca vazios */
export default function MapaDosResultados({ imoveis }) {
  const { municipios, nomeMunicipio, acoes } = usarEstado();
  const { mapa, fase, repetir } = usarMalha();

  const { grupos, semMunicipio } = useMemo(
    () =>
      agruparPorMunicipio(imoveis, {
        nomeMunicipio,
        kmMunicipio: (ibge) => municipios?.porIbge.get(ibge)?.dist_capital_km,
        existe: mapa ? (ibge) => mapa.porIbge.has(ibge) : existeNaMalha,
      }),
    [imoveis, municipios, nomeMunicipio, mapa],
  );
  const pontos = useMemo(
    () => (mapa ? grupos.map((g) => ({ ...g, x: mapa.porIbge.get(g.ibge).x, y: mapa.porIbge.get(g.ibge).y })) : []),
    [grupos, mapa],
  );
  const abrir = (ibges, titulo) => acoes.abrirFolha("mapa-municipio", { ibges, titulo });

  return html`<div class="mapa-visao" data-teste="mapa">
    <div class="mapa-coluna">
      ${fase === "carregando"
        ? html`<div class="mapa-quadro mapa-carregando esqueleto" role="status"><span class="so-leitor">Carregando o mapa</span></div>`
        : null}
      ${fase === "erro"
        ? html`<div class="mapa-quadro mapa-com-erro" data-teste="mapa-erro">
            <${EstadoVazio}
              icone="alerta"
              titulo="Não foi possível desenhar o mapa"
              texto="A lista por município continua funcionando."
              acao=${{ rotulo: "Tentar de novo", icone: "atualizar", variante: "secundario", aoAcionar: repetir }}
            />
          </div>`
        : null}
      ${fase === "ok"
        ? html`<${Quadro} mapa=${mapa} pontos=${pontos} aoAbrir=${abrir} idDescricao=${ID_LEGENDA} />
            <p class="mapa-legenda" id=${ID_LEGENDA}>
              Toque no número para ver os imóveis; com anel, para aproximar. Círculos: distância em linha reta da capital.
            </p>`
        : null}
      ${semMunicipio
        ? html`<button
            type="button"
            class="mapa-linha mapa-sem-municipio"
            aria-haspopup="dialog"
            data-teste="mapa-sem-municipio"
            onClick=${() => acoes.abrirFolha("mapa-municipio", { semMunicipio: true })}
          >
            <${Icone} nome="info" tamanho=${20} />
            <span class="mapa-linha-nome">${plural(semMunicipio, "imóvel", "imóveis")} sem município identificado, fora do mapa</span>
            <${Icone} nome="seta-direita" tamanho=${18} />
          </button>`
        : null}
    </div>
    ${grupos.length ? html`<${ListaDeMunicipios} grupos=${grupos} aoAbrir=${abrir} />` : null}
  </div>`;
}
