/**
 * Busca no mapa: campo de cidade, botões de regiões e de distância da capital e o painel de cada um.
 * Tudo muda o filtro em uso (os mesmos critérios da folha de filtros), então a lista, a contagem e as buscas
 * salvas acompanham. Fica acima do quadro do mapa (telas/explorar-mapa.js); as contas estão em
 * mapa-busca-calculo.js.
 *
 * A barra tem altura fixa: as sugestões de cidade abrem por cima e os botões correm de lado em uma linha só.
 * Só os painéis (abertos pela pessoa) e o aviso de escolhas que se anulam mudam a altura.
 */
import { html, useEffect, useMemo, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { numero, plural } from "../../dominio/formato.js";
import { buscarMunicipios } from "../../ui/CampoMunicipios.js";
import { Icone } from "../../ui/icones.js";
import { classes, usarId } from "../../ui/util.js";
import { usarFaixaQueRola } from "./faixa.js";
import {
  cidadesDaRegiao,
  contarComDistancia,
  enumerar,
  foraDoLimite,
  kmDaPosicao,
  nomeCurtoDaRegiao,
  paradasDe,
  posicaoDe,
  rotuloDaDistancia,
  semLocal,
  temLocal,
} from "./mapa-busca-calculo.js";
import { rolarParaBaixoDoTopo } from "./rolar.js";

const quantos = (n) => (n === 0 ? "nenhum imóvel" : plural(n, "imóvel", "imóveis"));
const comMaiuscula = (texto) => texto.charAt(0).toUpperCase() + texto.slice(1);

/* ------------------------------------------------------------------ cidade */

/**
 * Campo "Buscar cidade no mapa": sugestões enquanto digita; a cidade escolhida entra no filtro.
 * Teclado: setas percorrem, Enter escolhe, Esc fecha a lista.
 */
function CampoCidade({ lista, porMunicipio, escolhidos, aoEscolher }) {
  const [texto, definirTexto] = useState("");
  const [aberta, definirAberta] = useState(false);
  const [ativo, definirAtivo] = useState(0);
  const idCampo = usarId("mapa-cidade");
  const idLista = usarId("mapa-cidades");
  const raiz = useRef(null);
  const campo = useRef(null);
  const fechamento = useRef(0);
  useEffect(() => () => clearTimeout(fechamento.current), []);

  const sugestoes = useMemo(
    () => buscarMunicipios(lista, texto, { limite: 5, fora: escolhidos, quantos: porMunicipio }),
    [lista, texto, escolhidos, porMunicipio],
  );
  const digitando = texto.trim() !== "";
  const mostrar = aberta && digitando;
  const indice = Math.min(ativo, Math.max(sugestoes.length - 1, 0));

  // Com o teclado do celular aberto sobra pouca tela: o campo sobe para as sugestões caberem.
  useEffect(() => {
    if (mostrar) rolarParaBaixoDoTopo(raiz.current);
  }, [mostrar]);

  const escolher = (municipio) => {
    definirTexto("");
    definirAtivo(0);
    definirAberta(false);
    // O teclado do celular sai do caminho: o que interessa agora é o mapa.
    campo.current?.blur();
    aoEscolher(municipio);
  };

  const aoTeclar = (evento) => {
    if (evento.key === "Escape" && mostrar) {
      evento.preventDefault();
      definirAberta(false);
    } else if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
      if (!digitando || sugestoes.length === 0) return;
      evento.preventDefault();
      if (!mostrar) definirAberta(true);
      else definirAtivo((indice + (evento.key === "ArrowDown" ? 1 : -1) + sugestoes.length) % sugestoes.length);
    } else if (evento.key === "Enter") {
      evento.preventDefault();
      if (mostrar && sugestoes[indice]) escolher(sugestoes[indice]);
    }
  };

  return html`<div
    class="mapa-cidade"
    ref=${raiz}
    onfocusout=${(evento) => {
      if (raiz.current?.contains(evento.relatedTarget)) return;
      clearTimeout(fechamento.current);
      fechamento.current = setTimeout(() => definirAberta(false), 300);
    }}
  >
    <label class="so-leitor" for=${idCampo}>Buscar cidade no mapa</label>
    <div class="mapa-cidade-campo">
      <${Icone} nome="busca" tamanho=${20} />
      <input
        id=${idCampo}
        ref=${campo}
        type="text"
        inputmode="search"
        enterkeyhint="search"
        autocomplete="off"
        autocapitalize="words"
        spellcheck=${false}
        placeholder="Buscar cidade no mapa"
        value=${texto}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded=${mostrar ? "true" : "false"}
        aria-controls=${idLista}
        aria-activedescendant=${mostrar && sugestoes.length ? `${idLista}-${indice}` : undefined}
        data-teste="mapa-campo-cidade"
        onInput=${(evento) => {
          definirTexto(evento.currentTarget.value);
          definirAtivo(0);
          definirAberta(true);
        }}
        onFocus=${() => {
          clearTimeout(fechamento.current);
          definirAberta(true);
        }}
        onKeyDown=${aoTeclar}
      />
      ${digitando
        ? html`<button
            type="button"
            class="mapa-cidade-apagar"
            aria-label="Apagar o que foi digitado"
            data-teste="mapa-cidade-apagar"
            onClick=${() => {
              definirTexto("");
              campo.current?.focus({ preventScroll: true });
            }}
          >
            <${Icone} nome="fechar" tamanho=${18} />
          </button>`
        : null}
    </div>
    <div class="mapa-cidade-sugestoes" hidden=${!mostrar}>
      <ul class="municipios-lista" id=${idLista} role="listbox" aria-label="Cidades sugeridas" hidden=${!sugestoes.length}>
        ${mostrar
          ? sugestoes.map((municipio, i) => {
              const n = porMunicipio.get(municipio.ibge) ?? 0;
              const km = typeof municipio.dist_capital_km === "number" ? `${numero(municipio.dist_capital_km)} km` : "";
              return html`<li
                key=${municipio.ibge}
                id=${`${idLista}-${i}`}
                class=${classes("municipios-opcao", i === indice && "municipios-opcao-ativa")}
                role="option"
                aria-selected=${i === indice ? "true" : "false"}
                data-teste="mapa-opcao-cidade"
                onMouseDown=${(evento) => evento.preventDefault()}
                onClick=${() => escolher(municipio)}
              >
                <${Icone} nome="localizacao" tamanho=${20} />
                <span class="municipios-nome">${municipio.nome}</span>
                <span class="municipios-apoio">${[km, n > 0 ? plural(n, "imóvel", "imóveis") : ""].filter(Boolean).join(" · ")}</span>
              </li>`;
            })
          : null}
      </ul>
      <p class="mapa-cidade-aviso" role="status" data-teste="mapa-cidade-aviso">
        ${mostrar && sugestoes.length === 0 ? "Nenhum município paulista com esse nome." : ""}
      </p>
    </div>
  </div>`;
}

/* ------------------------------------------------------------------ painéis */

function PainelDeRegioes({ id, regioes, porRegiao, escolhidas, tocada, aoAlternar }) {
  // A região marcada pelo mapa aparece no trilho: ele corre de lado até ela, sem mexer na página.
  const trilho = useRef(null);
  usarFaixaQueRola(trilho);
  const anteriores = useRef(escolhidas);
  useEffect(() => {
    const nova = escolhidas.find((nome) => !anteriores.current.includes(nome));
    anteriores.current = escolhidas;
    const el = trilho.current;
    if (!nova || !el || el.scrollWidth <= el.clientWidth) return;
    const chip = [...el.children].find((c) => c.dataset.regiao === nova);
    if (!chip) return;
    const folga = (el.clientWidth - chip.offsetWidth) / 2;
    el.scrollTo({ left: Math.max(0, chip.offsetLeft - folga) });
  }, [escolhidas]);

  // Só para o mouse: o dedo arrasta o trilho e, pelo teclado, o Tab leva a cada região.
  const correr = (sentido) => {
    const el = trilho.current;
    if (!el) return;
    const parado = matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollBy({ left: sentido * el.clientWidth * 0.7, behavior: parado ? "auto" : "smooth" });
  };

  const naBusca = tocada ? escolhidas.includes(tocada.nome) : false;
  // A contagem da região já está no chip dela, logo acima: em tela estreita a linha fica só com as cidades
  // (duas, para caber sem corte) e a contagem segue no texto lido pelo leitor de tela.
  const naRegiao = tocada ? comMaiuscula(quantos(porRegiao.get(tocada.nome) ?? 0)) : "";
  return html`<div class="mapa-painel" id=${id} role="group" aria-label="Regiões do estado" data-teste="mapa-painel-regioes">
    <div class="mapa-trilho-caixa">
      <div class="mapa-trilho" ref=${trilho}>
      ${regioes.map((regiao) => {
        const n = porRegiao.get(regiao.nome) ?? 0;
        const ativa = escolhidas.includes(regiao.nome);
        return html`<button
          type="button"
          key=${regiao.nome}
          class=${classes("chip mapa-chip", n === 0 && !ativa && "mapa-chip-vazio")}
          aria-pressed=${ativa ? "true" : "false"}
          aria-label=${`${regiao.curto}: ${quantos(n)}. ${cidadesDaRegiao(regiao.nome)}`}
          data-teste="mapa-regiao"
          data-regiao=${regiao.nome}
          onClick=${() => aoAlternar(regiao.nome)}
        >
          <span>${regiao.curto}</span>
          <span class="mapa-chip-numero" aria-hidden="true">${n}</span>
        </button>`;
      })}
      </div>
      <button type="button" class="mapa-trilho-seta mapa-trilho-antes" tabindex="-1" aria-label="Ver as regiões anteriores" data-teste="mapa-regioes-antes" onClick=${() => correr(-1)}>
        <${Icone} nome="seta-esquerda" tamanho=${20} />
      </button>
      <button type="button" class="mapa-trilho-seta mapa-trilho-depois" tabindex="-1" aria-label="Ver mais regiões" data-teste="mapa-regioes-depois" onClick=${() => correr(1)}>
        <${Icone} nome="seta-direita" tamanho=${20} />
      </button>
    </div>
    <div class="mapa-regiao-info" role="status" data-teste="mapa-regiao-info">
      ${tocada
        ? html`<p class="mapa-regiao-info-linha">
              <strong>${tocada.curto}</strong>${naBusca ? " na busca" : " fora da busca"}<span class="so-leitor mapa-so-estreito">. ${naRegiao}.</span>
            </p>
            <p class="mapa-regiao-info-linha">
              <span class="mapa-so-estreito">${cidadesDaRegiao(tocada.nome, 2)}.</span
              ><span class="mapa-so-largo">${naRegiao}. ${cidadesDaRegiao(tocada.nome)}.</span>
            </p>`
        : html`<p>Toque nas regiões, aqui ou no mapa, para pôr ou tirar da busca.</p>`}
    </div>
  </div>`;
}

function PainelDeDistancia({ id, km, total, paradas, aoPrever, aoConfirmar }) {
  const posicao = posicaoDe(paradas, km);
  return html`<div class="mapa-painel" id=${id} role="group" aria-label="Distância da capital" data-teste="mapa-painel-distancia">
    <p class="mapa-distancia-valor" data-teste="mapa-distancia-valor">
      <strong>${rotuloDaDistancia(km)}</strong>
      <span role="status"> · ${quantos(total)}</span>
    </p>
    <input
      class="mapa-regua"
      type="range"
      min="0"
      max=${paradas.length}
      step="1"
      value=${posicao}
      aria-label="Distância máxima da capital, em linha reta"
      aria-valuetext=${rotuloDaDistancia(km)}
      data-teste="mapa-distancia"
      onInput=${(evento) => aoPrever(kmDaPosicao(paradas, evento.currentTarget.value))}
      onChange=${(evento) => aoConfirmar(kmDaPosicao(paradas, evento.currentTarget.value))}
    />
    <div class="mapa-regua-pontas" aria-hidden="true"><span>${numero(paradas[0])} km</span><span>Qualquer distância</span></div>
    <p class="mapa-painel-dica">Em linha reta a partir da capital. Pela estrada, o caminho é mais longo.</p>
  </div>`;
}

/* ------------------------------------------------------------------ barra */

/**
 * @param {object} props
 * @param {null | "regioes" | "distancia"} props.modo painel aberto
 * @param {(modo: null | "regioes" | "distancia") => void} props.aoMudarModo
 * @param {(nome: string) => void} props.aoAlternarRegiao põe ou tira a região da busca
 * @param {{nome: string, curto: string} | null} props.regiaoTocada a última região tocada, para o painel dizer quem é
 * @param {ReturnType<import("./mapa-busca-calculo.js").regioesDoEstado>} props.regioes
 * @param {{porMunicipio: Map<number, number>, porRegiao: Map<string, number>}} props.contagens
 * @param {number | null | undefined} props.previa distância em prévia enquanto a régua é arrastada (undefined: nenhuma)
 * @param {(km: number | null | undefined) => void} props.aoPrever
 */
export function BuscaNoMapa({ modo, aoMudarModo, aoAlternarRegiao, regiaoTocada, regioes, contagens, previa, aoPrever }) {
  const { dados, filtro, agora, municipios, nomeMunicipio, acoes } = usarEstado();
  const idPainel = usarId("mapa-painel");
  const botoes = useRef(null);
  usarFaixaQueRola(botoes);

  const lista = municipios?.lista ?? [];
  const km = previa !== undefined ? previa : filtro.dist_max_km;
  const paradas = useMemo(() => paradasDe(filtro.dist_max_km), [filtro.dist_max_km]);
  const totalNaDistancia = useMemo(
    () => (modo === "distancia" ? contarComDistancia(dados.imoveis, filtro, agora, km) : 0),
    [modo, dados.imoveis, filtro, agora, km],
  );
  const conflito = useMemo(() => foraDoLimite(filtro, municipios, regioes), [filtro, municipios, regioes]);

  const mudar = (parcial) => acoes.definirFiltro({ ...filtro, ...parcial });
  const abrir = (qual) => {
    const proximo = modo === qual ? null : qual;
    aoPrever(undefined);
    aoMudarModo(proximo);
    // O painel abre entre os botões e o mapa: a barra sobe para caberem os dois na tela do celular.
    // O primeiro botão fica rente ao topo fixo, com o campo de cidade inteiro escondido atrás dele.
    if (proximo) requestAnimationFrame(() => rolarParaBaixoDoTopo(botoes.current?.firstElementChild, 6));
  };
  const limpar = () => {
    aoPrever(undefined);
    acoes.trocarFiltroComDesfazer(semLocal(filtro), "Local da busca limpo");
  };

  const nRegioes = filtro.mesorregioes.length;
  const comDistancia = filtro.dist_max_km !== null;
  const nomesDasRegioes = filtro.mesorregioes.map(nomeCurtoDaRegiao);

  return html`<div class="mapa-busca" data-teste="mapa-busca">
    <div class="mapa-busca-linha">
      <${CampoCidade}
        lista=${lista}
        porMunicipio=${contagens.porMunicipio}
        escolhidos=${filtro.municipios}
        aoEscolher=${(municipio) => mudar({ municipios: [...filtro.municipios, municipio.ibge] })}
      />
      ${temLocal(filtro)
        ? html`<button type="button" class="mapa-limpar" aria-label="Limpar o local da busca" data-teste="mapa-limpar-local" onClick=${limpar}>
            <span>Limpar</span>
          </button>`
        : null}
    </div>
    <div class="mapa-busca-botoes" ref=${botoes}>
      <button
        type="button"
        class=${classes("chip mapa-chip", nRegioes > 0 && "chip-ativo")}
        aria-expanded=${modo === "regioes" ? "true" : "false"}
        aria-controls=${idPainel}
        aria-label=${nRegioes ? `Regiões: ${enumerar(nomesDasRegioes)}` : "Regiões"}
        data-teste="mapa-botao-regioes"
        onClick=${() => abrir("regioes")}
      >
        <${Icone} nome="mapa" tamanho=${18} />
        <span>Regiões</span>
        ${nRegioes ? html`<span class="mapa-chip-numero" aria-hidden="true">${nRegioes}</span>` : null}
        <${Icone} nome="seta-baixo" tamanho=${16} />
      </button>
      <button
        type="button"
        class=${classes("chip mapa-chip", comDistancia && "chip-ativo")}
        aria-expanded=${modo === "distancia" ? "true" : "false"}
        aria-controls=${idPainel}
        aria-label=${comDistancia ? `Distância: até ${numero(filtro.dist_max_km)} km da capital` : "Distância da capital"}
        data-teste="mapa-botao-distancia"
        onClick=${() => abrir("distancia")}
      >
        <${Icone} nome="regua" tamanho=${18} />
        <span>${comDistancia ? `Até ${numero(filtro.dist_max_km)} km` : "Distância"}</span>
        <${Icone} nome="seta-baixo" tamanho=${16} />
      </button>
      ${filtro.municipios.map(
        (ibge) => html`<button
          type="button"
          key=${ibge}
          class="chip mapa-chip chip-ativo chip-remover"
          data-teste="mapa-cidade-escolhida"
          onClick=${() => mudar({ municipios: filtro.municipios.filter((c) => c !== ibge) })}
        >
          <span><span class="so-leitor">Tirar da busca: </span>${nomeMunicipio(ibge) ?? `Município ${ibge}`}</span>
          <${Icone} nome="fechar" tamanho=${16} />
        </button>`,
      )}
    </div>
    ${modo === "regioes"
      ? html`<${PainelDeRegioes}
          id=${idPainel}
          regioes=${regioes}
          porRegiao=${contagens.porRegiao}
          escolhidas=${filtro.mesorregioes}
          tocada=${regiaoTocada}
          aoAlternar=${aoAlternarRegiao}
        />`
      : null}
    ${modo === "distancia"
      ? html`<${PainelDeDistancia}
          id=${idPainel}
          km=${km}
          total=${totalNaDistancia}
          paradas=${paradas}
          aoPrever=${aoPrever}
          aoConfirmar=${(valor) => {
            aoPrever(undefined);
            if (valor !== filtro.dist_max_km) mudar({ dist_max_km: valor });
          }}
        />`
      : null}
    ${conflito
      ? html`<p class="mapa-aviso" data-teste="mapa-fora-do-limite">
          <span
            >${enumerar(conflito.nomes)} ${conflito.nomes.length === 1 ? "fica" : "ficam"} além de ${numero(conflito.limite)} km da capital: com
            o limite de distância, nada dali aparece.</span
          >
          <button type="button" class="mapa-limpar" data-teste="mapa-tirar-limite" onClick=${() => mudar({ dist_max_km: null })}>
            <span>Tirar o limite de distância</span>
          </button>
        </p>`
      : null}
  </div>`;
}
