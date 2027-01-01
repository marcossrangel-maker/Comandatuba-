/**
 * Busca no mapa: campo de cidade, botões de regiões e de distância da capital e o painel de cada um.
 * Tudo muda o filtro em uso (os mesmos critérios da folha de filtros), então a lista, a contagem e as buscas
 * salvas acompanham. Fica acima do quadro do mapa (telas/explorar-mapa.js); as contas estão em
 * mapa-busca-calculo.js.
 *
 * A barra tem altura fixa: as sugestões de cidade abrem por cima e os botões correm de lado em uma linha só.
 * Só os painéis (abertos pela pessoa) e o aviso de escolhas que se anulam mudam a altura; com um painel aberto,
 * esse aviso vai para dentro dele, em uma linha que já existe, e a altura não muda.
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
  textoDaContagem,
} from "./mapa-busca-calculo.js";
import { focarContagem, focarSePerdeu, ignorarToquesPorUmInstante, mostrarAbaixoDoTopo, rolarParaBaixoDoTopo, trazerParaOMeio } from "./rolar.js";

const quantos = (n) => (n === 0 ? "nenhum imóvel" : plural(n, "imóvel", "imóveis"));
const comMaiuscula = (texto) => texto.charAt(0).toUpperCase() + texto.slice(1);

/* ------------------------------------------------------------------ cidade */

/**
 * Campo "Buscar cidade no mapa": sugestões enquanto digita; a cidade escolhida entra no filtro.
 * Teclado: setas percorrem, Enter escolhe, Esc fecha a lista.
 */
function CampoCidade({ lista, completa, porMunicipio, escolhidos, aoEscolher }) {
  const [texto, definirTexto] = useState("");
  const [aberta, definirAberta] = useState(false);
  // -1: a pessoa ainda não percorreu a lista com as setas.
  const [ativo, definirAtivo] = useState(-1);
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
  // As sugestões deixam de fora as cidades que já estão na busca. Quando a que melhor combina com o texto é
  // uma delas, a pessoa é avisada: sem isso a lista ofereceria só as vizinhas de nome ("atib" daria Itatiba,
  // com Atibaia já escolhida) ou diria que a cidade não existe. Com uma ou duas letras ainda não dá para dizer
  // qual cidade a pessoa procura, e o aviso seria só ruído.
  const jaNaBusca = useMemo(() => {
    if (!escolhidos.length || texto.trim().length < 3) return null;
    const melhor = buscarMunicipios(lista, texto, { limite: 1, quantos: porMunicipio })[0];
    return melhor && escolhidos.includes(melhor.ibge) ? melhor : null;
  }, [lista, texto, escolhidos, porMunicipio]);
  // A primeira sugestão já vem realçada (Enter a escolhe), menos quando a cidade procurada parece ser uma que
  // já está na busca: aí o Enter não põe a vizinha de nome no lugar dela, e a pessoa escolhe com as setas ou o toque.
  const indice = ativo < 0 ? (jaNaBusca ? -1 : 0) : Math.min(ativo, Math.max(sugestoes.length - 1, 0));
  const aviso = !mostrar
    ? ""
    : jaNaBusca
      ? `${jaNaBusca.nome} já está na busca.`
      : sugestoes.length
        ? ""
        : completa
          ? "Nenhum município paulista com esse nome."
          : "A lista de municípios ainda não carregou: por enquanto só aparecem as cidades com imóveis.";

  // Com o teclado do celular aberto sobra pouca tela: o campo sobe para as sugestões caberem.
  useEffect(() => {
    if (mostrar) rolarParaBaixoDoTopo(raiz.current);
  }, [mostrar]);

  const escolher = (municipio) => {
    definirTexto("");
    definirAtivo(-1);
    definirAberta(false);
    // No celular o teclado sai do caminho: o que interessa agora é o mapa. Com teclado de verdade o foco fica
    // no campo, para a pessoa seguir dali (outra cidade, ou Tab para os botões).
    if (matchMedia("(pointer: coarse)").matches) campo.current?.blur();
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
      else if (indice < 0) definirAtivo(evento.key === "ArrowDown" ? 0 : sugestoes.length - 1);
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
      fechamento.current = setTimeout(() => {
        definirAberta(false);
        // O que ficou digitado sem escolha não filtra nada: não continua no campo como se filtrasse.
        definirTexto("");
      }, 300);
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
        aria-activedescendant=${mostrar && sugestoes.length && indice >= 0 ? `${idLista}-${indice}` : undefined}
        data-teste="mapa-campo-cidade"
        onInput=${(evento) => {
          definirTexto(evento.currentTarget.value);
          definirAtivo(-1);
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
      <p class="mapa-cidade-aviso" role="status" data-teste="mapa-cidade-aviso">
        ${aviso}
      </p>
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
    </div>
  </div>`;
}

/* ------------------------------------------------------------------ painéis */

/**
 * Dentro de um painel aberto, o aviso de escolhas que se anulam ocupa as duas linhas que já existem: a altura
 * do painel não muda e os botões não fogem para trás do topo fixo. A saída vem no fim da frase. No celular, com
 * mais de um lugar, a lista dá lugar à quantidade (os nomes seguem para o leitor de tela, e aparecem no aviso
 * inteiro quando o painel fecha).
 */
function LimiteNoPainel({ conflito, aoTirar }) {
  const comeco = `Além do limite de ${numero(conflito.limite)} km: `;
  const inteiro = `${comeco}${enumerar(conflito.nomes)}.`;
  const varios = conflito.nomes.length > 1;
  return html`<p class="mapa-painel-limite" data-teste="mapa-fora-do-limite">
    ${varios
      ? html`<span class="mapa-so-estreito" aria-hidden="true" data-teste="mapa-limite-texto">${comeco}${conflito.nomes.length} lugares da busca.</span
          ><span class="so-leitor mapa-so-estreito">${inteiro}</span><span class="mapa-so-largo" data-teste="mapa-limite-texto">${inteiro}</span>`
      : html`<span data-teste="mapa-limite-texto">${inteiro}</span>`}
    ${" "}
    <button type="button" class="mapa-limpar" data-teste="mapa-tirar-limite" onClick=${aoTirar}><span>Tirar o limite</span></button>
  </p>`;
}

function PainelDeRegioes({ id, regioes, porRegiao, escolhidas, outrosLugares, total, tocada, conflito, aoTirarLimite, aoAlternar }) {
  // A região marcada pelo mapa aparece no trilho: ele corre de lado até ela, sem mexer na página.
  const trilho = useRef(null);
  usarFaixaQueRola(trilho);
  const anteriores = useRef(escolhidas);
  useEffect(() => {
    const nova = escolhidas.find((nome) => !anteriores.current.includes(nome));
    anteriores.current = escolhidas;
    const el = trilho.current;
    if (!nova || !el || el.scrollWidth <= el.clientWidth) return;
    trazerParaOMeio(el, [...el.children].find((c) => c.dataset.regiao === nova));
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
  const nDaRegiao = tocada ? (porRegiao.get(tocada.nome) ?? 0) : 0;
  const naRegiao = tocada ? comMaiuscula(quantos(nDaRegiao)) : "";
  // Em tela larga o pé do mapa pode ficar abaixo da dobra e a contagem, atrás do topo fixo: a linha do painel
  // diz também o total da busca, quando ele não é o da própria região.
  const noTotal = !tocada
    ? ""
    : !naBusca
      ? ` na região, ${numero(total)} no total da busca`
      : escolhidas.length + outrosLugares > 1 && nDaRegiao !== total
        ? `, ${numero(total)} no total`
        : "";
  return html`<div class="mapa-painel" id=${id} role="group" aria-label="Regiões do estado" data-teste="mapa-painel-regioes">
    <div class="mapa-trilho-caixa">
      <div
        class="mapa-trilho"
        ref=${trilho}
        onfocusin=${(evento) => {
          // Pelo teclado, a região em foco sai de baixo das setas e das bordas da faixa.
          const chip = evento.target.closest?.(".chip");
          if (chip?.matches(":focus-visible")) trazerParaOMeio(trilho.current, chip);
        }}
      >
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
      ${regioes.length === 0
        ? html`<p>A lista de municípios não carregou: as regiões não podem ser mostradas agora.</p>`
        : conflito
          ? // O que o toque fez segue escrito no pé do mapa e no próprio chip: as duas linhas ficam com o aviso.
            html`<${LimiteNoPainel} conflito=${conflito} aoTirar=${aoTirarLimite} />`
          : tocada
            ? html`<p class="mapa-regiao-info-linha">
                  <strong>${tocada.curto}</strong>${naBusca ? " na busca" : " fora da busca"}<span class="so-leitor mapa-so-estreito">. ${naRegiao}.</span>
                </p>
                <p class="mapa-regiao-info-linha">
                  <span class="mapa-so-estreito">${cidadesDaRegiao(tocada.nome, 2)}.</span
                  ><span class="mapa-so-largo">${naRegiao}${noTotal}. ${cidadesDaRegiao(tocada.nome)}.</span>
                </p>`
            : html`<p>O número é o de imóveis. Toque na região para pôr ou tirar da busca.</p>`}
    </div>
  </div>`;
}

function PainelDeDistancia({ id, km, contagem, paradas, conflito, aoTirarLimite, aoPrever, aoConfirmar }) {
  const posicao = posicaoDe(paradas, km);
  return html`<div class="mapa-painel" id=${id} role="group" aria-label="Distância da capital" data-teste="mapa-painel-distancia">
    <p class="mapa-distancia-valor" data-teste="mapa-distancia-valor">
      <strong>${rotuloDaDistancia(km)}</strong>
      <span role="status"> · ${textoDaContagem(contagem)}</span>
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
    <div class="mapa-painel-pe">
      ${conflito
        ? html`<${LimiteNoPainel} conflito=${conflito} aoTirar=${aoTirarLimite} />`
        : html`<p class="mapa-painel-dica">Em linha reta a partir da capital. Pela estrada, o caminho é mais longo.</p>`}
    </div>
  </div>`;
}

/* ------------------------------------------------------------------ barra */

/**
 * "Limpar" acionado pelo teclado: o botão some e o "Desfazer" fica poucos segundos na tela, no fim da ordem
 * do Tab. O foco vai direto para ele; desfeita a limpeza, volta para o "Limpar", que reaparece.
 * @param {HTMLElement | null} raiz a barra da busca no mapa
 */
function focarDesfazer(raiz) {
  requestAnimationFrame(() => {
    const acoes = document.querySelectorAll('[data-teste="aviso-acao"]');
    const desfazer = acoes[acoes.length - 1];
    if (!desfazer) return;
    desfazer.focus({ preventScroll: true });
    desfazer.addEventListener(
      "click",
      () => focarSePerdeu(() => raiz?.querySelector('[data-teste="mapa-limpar-local"]') ?? raiz?.querySelector('[data-teste="mapa-campo-cidade"]')),
      { once: true },
    );
  });
}

/**
 * @param {object} props
 * @param {null | "regioes" | "distancia"} props.modo painel aberto
 * @param {(modo: null | "regioes" | "distancia") => void} props.aoMudarModo
 * @param {(nome: string) => void} props.aoAlternarRegiao põe ou tira a região da busca
 * @param {{nome: string, curto: string} | null} props.regiaoTocada a última região tocada, para o painel dizer quem é
 * @param {ReturnType<import("./mapa-busca-calculo.js").regioesDoEstado>} props.regioes
 * @param {{porMunicipio: Map<number, number>, porRegiao: Map<string, number>}} props.contagens
 * @param {number} props.total imóveis da busca em uso
 * @param {number | null | undefined} props.previa distância em prévia enquanto a régua é arrastada (undefined: nenhuma)
 * @param {(km: number | null | undefined) => void} props.aoPrever
 */
export function BuscaNoMapa({ modo, aoMudarModo, aoAlternarRegiao, regiaoTocada, regioes, contagens, total, previa, aoPrever }) {
  const { dados, filtro, agora, municipios, nomeMunicipio, acoes } = usarEstado();
  const idPainel = usarId("mapa-painel");
  const raiz = useRef(null);
  const botoes = useRef(null);
  usarFaixaQueRola(botoes);

  // A lista oficial cobre os 645 municípios. Enquanto ela não chega (ou se o arquivo falhou), o campo de
  // cidade trabalha com os municípios dos imóveis carregados, como a folha de filtros.
  const completa = (municipios?.lista.length ?? 0) > 0;
  const lista = useMemo(() => {
    if (completa) return municipios.lista;
    const porIbge = new Map();
    for (const { ibge, municipio, mesorregiao, dist_capital_km } of dados.imoveis) {
      if (Number.isInteger(ibge) && municipio && !porIbge.has(ibge)) porIbge.set(ibge, { ibge, nome: municipio, mesorregiao, dist_capital_km });
    }
    return [...porIbge.values()];
  }, [completa, municipios, dados.imoveis]);
  const km = previa !== undefined ? previa : filtro.dist_max_km;
  const paradas = useMemo(() => paradasDe(filtro.dist_max_km), [filtro.dist_max_km]);
  const naDistancia = useMemo(
    () => (modo === "distancia" ? contarComDistancia(dados.imoveis, filtro, agora, km) : { total: 0, semDistancia: 0 }),
    [modo, dados.imoveis, filtro, agora, km],
  );
  const conflito = useMemo(() => foraDoLimite(filtro, municipios, regioes), [filtro, municipios, regioes]);
  // O aviso de escolhas que se anulam aumenta a barra, e o mapa (que não sai do lugar) a empurra para trás do
  // topo fixo. Quando ele aparece com os painéis fechados, a barra volta inteira para a vista: campo, botões
  // e aviso, com a saída ao lado.
  const haviaConflito = useRef(Boolean(conflito));
  useEffect(() => {
    const ha = Boolean(conflito);
    const apareceu = ha && !haviaConflito.current && modo === null;
    haviaConflito.current = ha;
    if (!apareceu) return undefined;
    const pedido = requestAnimationFrame(() => mostrarAbaixoDoTopo(raiz.current));
    return () => cancelAnimationFrame(pedido);
  }, [conflito, modo]);

  // Uma cidade que entra na busca (pelo campo ou pela folha da cidade) aparece na faixa de botões: no celular
  // a faixa corre de lado até ela, sem mexer na página.
  const cidadesDeAntes = useRef(filtro.municipios);
  useEffect(() => {
    const nova = filtro.municipios.find((ibge) => !cidadesDeAntes.current.includes(ibge));
    cidadesDeAntes.current = filtro.municipios;
    if (nova !== undefined) trazerParaOMeio(botoes.current, botoes.current?.querySelector(`[data-ibge="${nova}"]`));
  }, [filtro.municipios]);

  const mudar = (parcial) => acoes.definirFiltro({ ...filtro, ...parcial });
  const abrir = (qual) => {
    const proximo = modo === qual ? null : qual;
    aoPrever(undefined);
    aoMudarModo(proximo);
    // O painel muda o que está debaixo do dedo: o segundo toque de um toque duplo não aciona nada.
    ignorarToquesPorUmInstante();
    // O painel abre entre os botões e o mapa: a barra sobe para caberem os dois na tela do celular.
    // O primeiro botão fica rente ao topo fixo, com o campo de cidade inteiro escondido atrás dele.
    if (proximo) requestAnimationFrame(() => rolarParaBaixoDoTopo(botoes.current?.firstElementChild, 6));
  };
  const limpar = (evento) => {
    const peloTeclado = evento?.detail === 0;
    aoPrever(undefined);
    acoes.trocarFiltroComDesfazer(semLocal(filtro), "Local da busca limpo");
    // O botão some com a limpeza. Pelo teclado, o foco vai para o "Desfazer"; com o dedo ou o mouse, fica na
    // contagem de resultados (sem abrir o teclado do celular).
    if (peloTeclado) focarDesfazer(raiz.current);
    else focarContagem(raiz.current);
  };
  const tirarLimite = () => {
    mudar({ dist_max_km: null });
    // O aviso some junto com o limite: o foco segue no botão de distância.
    focarSePerdeu(() => raiz.current?.querySelector('[data-teste="mapa-botao-distancia"]'));
  };
  const tirarCidade = (ibge, posicao) => {
    mudar({ municipios: filtro.municipios.filter((c) => c !== ibge) });
    // O foco segue na cidade que tomou o lugar desta ou, sem outra, no botão anterior da faixa.
    focarSePerdeu(() => {
      const itens = botoes.current?.children ?? [];
      return itens[Math.min(posicao + 2, itens.length - 1)];
    });
  };

  const nRegioes = filtro.mesorregioes.length;
  const comDistancia = filtro.dist_max_km !== null;
  const nomesDasRegioes = filtro.mesorregioes.map(nomeCurtoDaRegiao);

  return html`<div class="mapa-busca" data-teste="mapa-busca" ref=${raiz}>
    <div class="mapa-busca-linha">
      <${CampoCidade}
        lista=${lista}
        completa=${completa}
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
        (ibge, posicao) => html`<button
          type="button"
          key=${ibge}
          class="chip mapa-chip chip-ativo chip-remover"
          data-teste="mapa-cidade-escolhida"
          data-ibge=${ibge}
          onClick=${() => tirarCidade(ibge, posicao)}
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
          outrosLugares=${filtro.municipios.length}
          total=${total}
          tocada=${regiaoTocada}
          conflito=${conflito}
          aoTirarLimite=${tirarLimite}
          aoAlternar=${aoAlternarRegiao}
        />`
      : null}
    ${modo === "distancia"
      ? html`<${PainelDeDistancia}
          id=${idPainel}
          km=${km}
          contagem=${naDistancia}
          paradas=${paradas}
          conflito=${conflito}
          aoTirarLimite=${tirarLimite}
          aoPrever=${aoPrever}
          aoConfirmar=${(valor) => {
            aoPrever(undefined);
            if (valor !== filtro.dist_max_km) mudar({ dist_max_km: valor });
          }}
        />`
      : null}
    ${conflito && modo === null
      ? html`<p class="mapa-aviso" data-teste="mapa-fora-do-limite">
          <span
            >${comMaiuscula(enumerar(conflito.nomes))} ${conflito.nomes.length === 1 ? "fica" : "ficam"} além de ${numero(conflito.limite)} km da
            capital: com o limite de distância, nada dali aparece.</span
          >
          <button type="button" class="mapa-limpar" data-teste="mapa-tirar-limite" onClick=${tirarLimite}>
            <span>Tirar o limite de distância</span>
          </button>
        </p>`
      : null}
  </div>`;
}
