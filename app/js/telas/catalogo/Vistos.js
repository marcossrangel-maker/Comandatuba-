/**
 * Seção "Vistos recentemente": os últimos imóveis abertos que não são acompanhados, em linhas compactas. A
 * visita é registrada por nucleo/estado.js quando a rota do imóvel abre; aqui só se mostra e se limpa.
 */
import { html, useMemo } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { normalizarVistos, vistosParaMostrar } from "../../nucleo/vistos.js";
import { moeda, tituloCurto } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Contagem } from "../../ui/Contagem.js";
import { usarAcompanhar } from "../../ui/usarAcompanhar.js";
import { resumoDoVisto } from "./agenda.js";
import { Coracao, Miniatura } from "./pecas.js";

const MAXIMO_NA_TELA = 8;

function Visto({ imovel, agora, aoAcompanhar }) {
  const { sit, prazo, data } = resumoDoVisto(imovel, agora);
  const titulo = tituloCurto(imovel);
  return html`<li class="catalogo-visto" data-teste="visto" data-id=${imovel.id}>
    <${Miniatura} item=${{ imovel, ibge: imovel.ibge }} />
    <div class="catalogo-visto-texto">
      <h3 class="catalogo-visto-titulo"><a class="catalogo-item-link" href=${hrefDe("imovel", imovel.id)} data-teste="visto-link">${titulo}</a></h3>
      <p class="catalogo-visto-dados">${data ? html`<span>${data}</span>` : null}<${Contagem} urgencia=${prazo.urgencia} /></p>
      <p class="catalogo-visto-dados"><strong>${moeda(sit.lance, { compacto: true }) || "Valor não informado"}</strong></p>
    </div>
    <${Coracao} titulo=${titulo} acompanhado=${false} aoTocar=${() => aoAcompanhar(imovel)} data-teste="visto-acompanhar" />
  </li>`;
}

export function VistosRecentemente() {
  const { config, dados, catalogo, agora, acoes } = usarEstado();
  const aoAcompanhar = usarAcompanhar();
  const imoveis = useMemo(
    () => vistosParaMostrar({ vistos: config.vistos, porId: dados.porId, catalogo, limite: MAXIMO_NA_TELA }),
    [config.vistos, dados.porId, catalogo],
  );
  if (!imoveis.length) return null;

  const limpar = async () => {
    const anteriores = normalizarVistos(config.vistos);
    const resposta = await acoes.configurar({ vistos: [] });
    if (!resposta.ok) return;
    acoes.avisar("Lista de vistos limpa", {
      acao: { rotulo: "Desfazer", aoAcionar: () => void acoes.configurar({ vistos: anteriores }) },
    });
    // A seção some com o botão dentro: o foco volta para a área da tela.
    document.getElementById("principal")?.focus({ preventScroll: true });
  };

  return html`<section class="catalogo-vistos" aria-labelledby="catalogo-vistos-titulo" data-teste="vistos">
    <div class="catalogo-vistos-topo">
      <h2 class="catalogo-grupo-titulo" id="catalogo-vistos-titulo">Vistos recentemente</h2>
      <${Botao} variante="fantasma" tamanho="pequeno" onClick=${limpar} data-teste="vistos-limpar">Limpar lista<//>
    </div>
    <p class="catalogo-vistos-apoio">Imóveis que você abriu e não acompanha.</p>
    <ul class="catalogo-vistos-lista">
      ${imoveis.map((imovel) => html`<${Visto} key=${imovel.id} imovel=${imovel} agora=${agora} aoAcompanhar=${aoAcompanhar} />`)}
    </ul>
  </section>`;
}
