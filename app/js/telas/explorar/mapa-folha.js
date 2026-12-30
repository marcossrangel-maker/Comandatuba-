/**
 * Folha "mapa-municipio": os imóveis de um município (ou os sem município identificado) em carrossel.
 * Lê os resultados em uso, então respeita os filtros e acompanha o coração e a atualização dos dados.
 *
 * dados: {ibges: number[], titulo: string} ou {semMunicipio: true}
 */
import { html, useEffect, useMemo, useRef, useState } from "../../lib/preact-htm.js";
import { distancia, plural } from "../../dominio/formato.js";
import { mapaCarregado } from "../../nucleo/mapa.js";
import { usarEstado } from "../../nucleo/estado.js";
import { BotaoIcone } from "../../ui/Botao.js";
import { CartaoImovel } from "../../ui/CartaoImovel.js";
import { Folha } from "../../ui/Folha.js";
import { usarAcompanhar } from "../../ui/usarAcompanhar.js";
import { temMunicipio } from "./mapa-calculo.js";

/** O código está na malha do estado? Sem a malha carregada, aceita qualquer código. */
export function existeNaMalha(ibge) {
  const mapa = mapaCarregado();
  return !mapa || mapa.porIbge.has(ibge);
}

function Carrossel({ imoveis }) {
  const { agora, novos, catalogo, filtro } = usarEstado();
  const acompanhar = usarAcompanhar();
  const trilho = useRef(null);
  const [atual, definirAtual] = useState(0);
  const total = imoveis.length;

  const passo = () => {
    const [a, b] = trilho.current.children;
    return b ? b.offsetLeft - a.offsetLeft : 1;
  };

  useEffect(() => {
    const el = trilho.current;
    let pedido = 0;
    const medir = () => {
      pedido = 0;
      if (el.isConnected) definirAtual(Math.round(el.scrollLeft / passo()));
    };
    const aoRolar = () => {
      if (!pedido) pedido = requestAnimationFrame(medir);
    };
    el.addEventListener("scroll", aoRolar, { passive: true });
    return () => {
      cancelAnimationFrame(pedido);
      el.removeEventListener("scroll", aoRolar);
    };
  }, []);

  const indice = Math.min(atual, total - 1);
  const ir = (i) => trilho.current.scrollTo({ left: Math.min(Math.max(i, 0), total - 1) * passo() });

  return html`<ul class="mapa-municipio-trilho" ref=${trilho} aria-label="Imóveis" data-teste="mapa-carrossel">
      ${imoveis.map(
        (imovel) => html`<li key=${imovel.id} class="mapa-municipio-item">
          <${CartaoImovel}
            imovel=${imovel}
            agora=${agora}
            novo=${novos.has(imovel.id)}
            salvo=${catalogo.has(imovel.id)}
            aoAlternarSalvo=${acompanhar}
            filtroDePreco=${filtro.preco_min !== null || filtro.preco_max !== null}
          />
        </li>`,
      )}
    </ul>
    ${total > 1
      ? html`<div class="mapa-municipio-passos">
          <${BotaoIcone} icone="seta-esquerda" rotulo="Imóvel anterior" aria-disabled=${indice === 0 ? "true" : undefined} onClick=${() => ir(indice - 1)} data-teste="mapa-anterior" />
          <span role="status" data-teste="mapa-posicao"><span class="so-leitor">Imóvel </span>${indice + 1} de ${total}</span>
          <${BotaoIcone} icone="seta-direita" rotulo="Próximo imóvel" aria-disabled=${indice === total - 1 ? "true" : undefined} onClick=${() => ir(indice + 1)} data-teste="mapa-proximo" />
        </div>`
      : null}`;
}

export function FolhaMapaMunicipio({ dados, aoFechar, inerte }) {
  const { resultados, municipios } = usarEstado();
  const semMunicipio = dados?.semMunicipio === true;
  const ibges = Array.isArray(dados?.ibges) ? dados.ibges : [];
  const chave = ibges.join(",");
  const imoveis = useMemo(
    () => resultados.filter((i) => (semMunicipio ? !temMunicipio(i, existeNaMalha) : ibges.includes(i.ibge))),
    [resultados, semMunicipio, chave],
  );
  const km = ibges.length === 1 ? municipios?.porIbge.get(ibges[0])?.dist_capital_km : null;
  const apoio = [
    plural(imoveis.length, "imóvel", "imóveis"),
    semMunicipio ? "O anúncio não diz o município ou ele não foi reconhecido" : distancia(km),
  ]
    .filter(Boolean)
    .join(" · ");

  return html`<${Folha}
    titulo=${semMunicipio ? "Sem município identificado" : dados?.titulo || "Imóveis do município"}
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-mapa-municipio"
  >
    <div class="mapa-municipio">
      ${imoveis.length
        ? html`<p class="mapa-municipio-apoio">${apoio}</p>
            <${Carrossel} key=${chave} imoveis=${imoveis} />`
        : html`<p class="mapa-municipio-apoio">Nenhum imóvel aqui com os filtros em uso.</p>`}
    </div>
  <//>`;
}
