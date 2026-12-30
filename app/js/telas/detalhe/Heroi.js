/**
 * Herói do detalhe: fotos do anúncio (carrossel quando há mais de uma) ou a vinheta de mapa grande.
 * Foto que não carrega sai da lista; sem nenhuma, fica a vinheta.
 */
import { html, useRef, useState } from "../../lib/preact-htm.js";
import { imagensExibiveis } from "../../nucleo/imagens.js";
import { Imagem } from "../../ui/Imagem.js";
import { MapaVinheta } from "../../ui/MapaVinheta.js";
import { BotaoIcone } from "../../ui/Botao.js";
import { Selo } from "../../ui/Selo.js";
import { rotuloTipo } from "../../dominio/formato.js";
import { partesDoSelo } from "./calculos.js";
import { TalvezTermo } from "./Termos.js";

/** @param {{imovel: object, situacao: object, novo: boolean}} props */
export function Heroi({ imovel, situacao: s, novo }) {
  const [falhas, definirFalhas] = useState([]);
  const [atual, definirAtual] = useState(0);
  const trilho = useRef(null);
  const fotos = imagensExibiveis(imovel).filter((imagem) => !falhas.includes(imagem.chave));
  const leilao = partesDoSelo(imovel, s);
  const posicao = Math.min(atual, Math.max(fotos.length - 1, 0));

  const aoRolar = () => {
    const el = trilho.current;
    if (el && el.clientWidth > 0) definirAtual(Math.round(el.scrollLeft / el.clientWidth));
  };
  const ir = (passo) => {
    const el = trilho.current;
    if (el) el.scrollTo({ left: (posicao + passo) * el.clientWidth, behavior: "smooth" });
  };

  return html`<div class="detalhe-heroi" data-teste="heroi">
    ${fotos.length === 0
      ? html`<${MapaVinheta} ibge=${imovel.ibge} km=${imovel.dist_capital_km} />`
      : html`<div
            class="detalhe-fotos"
            ref=${trilho}
            onScroll=${aoRolar}
            role="group"
            aria-label=${fotos.length > 1 ? `Fotos do anúncio, ${fotos.length} no total` : "Foto do anúncio"}
            tabindex=${fotos.length > 1 ? "0" : undefined}
          >
            ${fotos.map(
              (imagem, i) => html`<${Imagem}
                key=${imagem.chave}
                imagem=${imagem}
                classe="detalhe-foto"
                data-teste="detalhe-foto"
                alt=${fotos.length > 1 ? `Foto ${i + 1} de ${fotos.length} do anúncio` : "Foto do anúncio"}
                preguicosa=${i > 0}
                aoFalhar=${() => definirFalhas((antes) => (antes.includes(imagem.chave) ? antes : [...antes, imagem.chave]))}
              />`,
            )}
          </div>
          <div class="detalhe-encaixe"><${MapaVinheta} ibge=${imovel.ibge} pequeno=${true} /></div>
          ${fotos.length > 1
            ? html`<div class="detalhe-fotos-controle">
                <${BotaoIcone} icone="seta-esquerda" rotulo="Foto anterior" disabled=${posicao === 0} onClick=${() => ir(-1)} data-teste="foto-anterior" />
                <span data-teste="foto-contador"><span class="so-leitor">Foto </span>${posicao + 1}/${fotos.length}</span>
                <${BotaoIcone} icone="seta-direita" rotulo="Próxima foto" disabled=${posicao >= fotos.length - 1} onClick=${() => ir(1)} data-teste="foto-proxima" />
              </div>`
            : null}`}
    <div class="detalhe-selos">
      ${novo ? html`<${Selo} tom="ouro">Novo<//>` : null}
      <${Selo} tom="vidro">${rotuloTipo(imovel.tipo)}<//>
      ${leilao.length
        ? html`<${Selo} tom="vidro" data-teste="selo-leilao">
            <span>${leilao.map((p, i) => html`${i ? " · " : ""}<${TalvezTermo} key=${p.texto} id=${p.termo}>${p.texto}<//>`)}</span>
          <//>`
        : null}
    </div>
  </div>`;
}
