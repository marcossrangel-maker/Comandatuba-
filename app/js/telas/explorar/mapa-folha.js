/**
 * Folha "mapa-municipio": os imóveis de um município (ou os sem município identificado) em carrossel.
 * Lê os resultados em uso, então respeita os filtros e acompanha o coração e a atualização dos dados.
 * Com um município só, a folha também oferece buscar apenas nele ou na região dele: é o que abre ao tocar
 * em qualquer cidade do mapa, tenha ela imóveis ou não.
 *
 * dados: {ibges: number[], titulo: string} ou {semMunicipio: true}
 */
import { html, useEffect, useMemo, useRef, useState } from "../../lib/preact-htm.js";
import { distancia, plural } from "../../dominio/formato.js";
import { mapaCarregado } from "../../nucleo/mapa.js";
import { usarEstado } from "../../nucleo/estado.js";
import { Botao, BotaoIcone } from "../../ui/Botao.js";
import { CartaoImovel } from "../../ui/CartaoImovel.js";
import { Folha } from "../../ui/Folha.js";
import { usarAcompanhar } from "../../ui/usarAcompanhar.js";
import { comLimiteRetirado, nomeCurtoDaRegiao, regioesDoEstado, soNaCidade, soNaRegiao } from "./mapa-busca-calculo.js";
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

/** Buscar só nesta cidade ou na região dela. Quem já está assim pode tirar o critério por aqui. */
function BuscarAqui({ municipio, aoFechar }) {
  const { filtro, municipios, acoes } = usarEstado();
  const regiao = useMemo(
    () => regioesDoEstado(municipios).find((r) => r.nome === municipio.mesorregiao) ?? null,
    [municipios, municipio.mesorregiao],
  );
  const soCidade = filtro.mesorregioes.length === 0 && filtro.municipios.length === 1 && filtro.municipios[0] === municipio.ibge;
  const soRegiao = regiao !== null && filtro.municipios.length === 0 && filtro.mesorregioes.length === 1 && filtro.mesorregioes[0] === regiao.nome;
  // Quando a cidade ou a região fica além do limite de distância em uso, o limite sai junto: o aviso diz isso.
  const aplicar = (novo, texto) => {
    aoFechar();
    acoes.trocarFiltroComDesfazer(novo, comLimiteRetirado(texto, filtro, novo));
  };
  return html`<div class="mapa-municipio-buscar" data-teste="mapa-buscar-aqui">
    <${Botao}
      variante="secundario"
      icone="localizacao"
      data-teste="mapa-so-cidade"
      onClick=${() =>
        soCidade
          ? aplicar({ ...filtro, municipios: [] }, `${municipio.nome} saiu da busca`)
          : aplicar(soNaCidade(filtro, municipio), `Busca só em ${municipio.nome}`)}
      >${soCidade ? `Tirar ${municipio.nome} da busca` : `Buscar só em ${municipio.nome}`}<//
    >
    ${regiao
      ? html`<${Botao}
          variante="secundario"
          icone="mapa"
          data-teste="mapa-so-regiao"
          onClick=${() =>
            soRegiao
              ? aplicar({ ...filtro, mesorregioes: [] }, `Região ${regiao.curto} saiu da busca`)
              : aplicar(soNaRegiao(filtro, regiao), `Busca na região ${regiao.curto}`)}
          >${soRegiao ? `Tirar a região ${regiao.curto} da busca` : `Buscar na região ${regiao.curto}`}<//
        >`
      : null}
  </div>`;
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
  const municipio = !semMunicipio && ibges.length === 1 ? (municipios?.porIbge.get(ibges[0]) ?? null) : null;
  const km = municipio?.dist_capital_km ?? null;
  const regiao = municipio?.mesorregiao ? `região ${nomeCurtoDaRegiao(municipio.mesorregiao)}` : "";
  const apoio = [
    imoveis.length ? plural(imoveis.length, "imóvel", "imóveis") : "",
    semMunicipio ? "O anúncio não diz o município ou ele não foi reconhecido" : distancia(km),
    regiao,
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
        : html`<p class="mapa-municipio-apoio" data-teste="mapa-municipio-vazio">
            Nenhum imóvel aqui com os filtros em uso.${apoio ? html`<br />${apoio}` : null}
          </p>`}
      ${municipio ? html`<${BuscarAqui} municipio=${municipio} aoFechar=${aoFechar} />` : null}
    </div>
  <//>`;
}
