/**
 * Cartão de imóvel da lista. O cartão inteiro leva ao detalhe (#imovel-<id>); o coração, por cima,
 * põe ou tira o imóvel do catálogo.
 *
 * Herói: a vinheta de mapa do município. Quando há foto que pode ser mostrada neste ambiente (capa local
 * em data/fotos/, ou endereço https fora do artefato), ela vira o herói e a vinheta passa a ser um encaixe
 * pequeno. Se a foto não carregar, tenta a próxima; sem nenhuma, volta a vinheta grande.
 */
import { html, useEffect, useState } from "../lib/preact-htm.js";
import { situacao } from "../dominio/imovel.js";
import {
  area,
  dataCurta,
  distancia,
  moeda,
  percentualDesagio,
  rotuloModalidade,
  rotuloPraca,
  rotuloSinal,
  sinaisOrdenados,
  tituloCurto,
} from "../dominio/formato.js";
import { hrefDe } from "../nucleo/rotas.js";
import { fotosExibiveis } from "../nucleo/plataforma.js";
import { Icone } from "./icones.js";
import { Selo } from "./Selo.js";
import { Contagem } from "./Contagem.js";
import { MapaVinheta } from "./MapaVinheta.js";
import { classes, memo } from "./util.js";

/** Cartões que já fizeram a animação de entrada nesta visita (ela acontece uma vez só). */
const jaEntraram = new Set();

function tomDaNota(nota) {
  if (nota >= 70) return "mata";
  if (nota >= 50) return "neutro";
  return "contorno";
}

/** Data mais recente entre as praças, para dizer quando um leilão encerrado aconteceu. */
function ultimaData(imovel) {
  let maior = null;
  for (const praca of imovel.pracas ?? []) {
    if (typeof praca.data === "string" && praca.data && (maior === null || praca.data > maior)) maior = praca.data;
  }
  return maior;
}

/**
 * @param {object} props
 * @param {object} props.imovel registro normalizado (nucleo/dados.js)
 * @param {number} props.agora instante atual em ms (vem do estado; muda a cada minuto)
 * @param {boolean} [props.novo] mostra o selo "Novo"
 * @param {boolean} [props.salvo] está no catálogo
 * @param {(imovel: object) => void} [props.aoAlternarSalvo]
 * @param {number} [props.ordem] posição na lista, para escalonar a entrada
 */
function Cartao({ imovel, agora, novo = false, salvo = false, aoAlternarSalvo, ordem = 0 }) {
  const [fotosComFalha, definirFotosComFalha] = useState(0);
  const [pulou, definirPulou] = useState(false);
  const entrou = jaEntraram.has(imovel.id);

  useEffect(() => {
    jaEntraram.add(imovel.id);
  }, [imovel.id]);

  const s = situacao(imovel, agora);
  const aberto = s.status === "aberto";
  const titulo = tituloCurto(imovel);
  const idTitulo = `cartao-${imovel.id}`;

  const meta = [
    area(imovel.area_ha),
    distancia(imovel.dist_capital_km),
    imovel.modalidade && imovel.modalidade !== "outro" ? rotuloModalidade(imovel.modalidade, { curto: true }) : "",
  ]
    .filter(Boolean)
    .join(" · ");

  let quando = "";
  if (aberto) {
    if (s.quando !== null) quando = dataCurta(s.praca.data);
    else quando = s.praca ? "Data a confirmar" : "Sem data marcada";
  } else {
    quando = dataCurta(ultimaData(imovel), { comAno: true });
  }

  const foto = fotosExibiveis(imovel)[fotosComFalha] ?? null;
  const sinais = sinaisOrdenados(imovel.sinais);
  const sinaisVisiveis = sinais.slice(0, 2);
  const rotuloLance = imovel.modalidade === "venda_direta" ? "Preço de venda" : "Lance mínimo";
  const temAvaliacao = typeof imovel.avaliacao === "number" && imovel.avaliacao > 0 && imovel.avaliacao !== s.lance;
  const praca = aberto && s.praca ? rotuloPraca(s.praca.n) : "";

  const aoTocarCoracao = (evento) => {
    evento.preventDefault();
    evento.stopPropagation();
    if (!salvo) definirPulou(true);
    if (aoAlternarSalvo) aoAlternarSalvo(imovel);
  };

  return html`<article
    class=${classes("cartao", entrou && "cartao-sem-entrada", !aberto && "cartao-encerrado")}
    style=${entrou ? undefined : { animationDelay: `${Math.min(ordem, 8) * 40}ms` }}
    aria-labelledby=${idTitulo}
    data-teste="cartao"
    data-id=${imovel.id}
  >
    <div class="cartao-heroi">
      ${foto
        ? html`<img
              class="cartao-foto"
              data-teste="cartao-foto"
              src=${foto}
              alt=""
              loading="lazy"
              decoding="async"
              referrerpolicy="no-referrer"
              onError=${() => definirFotosComFalha((n) => n + 1)}
            />
            <div class="cartao-encaixe"><${MapaVinheta} ibge=${imovel.ibge} pequeno=${true} /></div>`
        : html`<${MapaVinheta} ibge=${imovel.ibge} km=${imovel.dist_capital_km} />`}
      <div class="cartao-selos">
        ${novo ? html`<${Selo} tom="ouro" data-teste="selo-novo">Novo<//>` : null}
        ${praca ? html`<${Selo} tom="vidro">${praca}<//>` : null}
      </div>
    </div>

    <button
      type="button"
      class=${classes("cartao-coracao", pulou && "pulou")}
      aria-pressed=${salvo ? "true" : "false"}
      aria-label=${`Acompanhar ${titulo}`}
      data-teste="coracao"
      onClick=${aoTocarCoracao}
      onAnimationEnd=${() => definirPulou(false)}
    >
      <${Icone} nome=${salvo ? "coracao-cheio" : "coracao"} tamanho=${22} />
    </button>

    <div class="cartao-corpo">
      <div class="cartao-cabeca">
        <h3 class="cartao-titulo" id=${idTitulo}>
          <a class="cartao-link" href=${hrefDe("imovel", imovel.id)} data-teste="cartao-link">${titulo}</a>
        </h3>
        ${typeof imovel.nota === "number"
          ? html`<${Selo} tom=${tomDaNota(imovel.nota)} classe="cartao-nota">Nota ${imovel.nota}<//>`
          : null}
      </div>

      ${meta ? html`<p class="cartao-meta">${meta}</p>` : null}

      <p class="cartao-data">
        <${Icone} nome=${aberto ? "calendario" : "martelo"} tamanho=${16} />
        ${quando ? html`<span>${quando}</span>` : null}
        <${Contagem} urgencia=${s.urgencia} />
      </p>

      <div class="cartao-preco">
        <span class="cartao-preco-rotulo">${rotuloLance}</span>
        <div class="cartao-preco-linha">
          ${s.lance !== null
            ? html`<strong class="cartao-preco-valor">${moeda(s.lance, { compacto: true })}</strong>`
            : html`<span class="cartao-preco-avaliacao">Não informado</span>`}
          ${temAvaliacao
            ? html`<s class="cartao-preco-avaliacao"><span class="so-leitor">Avaliação: </span>${moeda(imovel.avaliacao, { compacto: true })}</s>`
            : null}
          ${s.desagio !== null && s.desagio !== 0
            ? html`<${Selo} tom=${s.desagio > 0 ? "ok" : "neutro"} classe="cartao-preco-desagio">${percentualDesagio(s.desagio)}<//>`
            : null}
        </div>
      </div>

      ${sinais.length
        ? html`<div class="cartao-sinais">
            ${sinaisVisiveis.map((sinal) => html`<${Selo} key=${sinal} tom="atencao">${rotuloSinal(sinal).curto}<//>`)}
            ${sinais.length > sinaisVisiveis.length
              ? html`<${Selo}><span class="so-leitor">mais </span>+${sinais.length - sinaisVisiveis.length}<span class="so-leitor"> pontos de atenção</span><//>`
              : null}
          </div>`
        : null}
    </div>
  </article>`;
}

export const CartaoImovel = memo(Cartao);
