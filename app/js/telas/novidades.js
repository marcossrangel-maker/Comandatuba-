/**
 * Tela Novidades: o que apareceu nas buscas ativas, os leilões próximos e as mudanças dos imóveis
 * acompanhados, e os relatórios das rodadas automáticas.
 */
import { html, useMemo, useRef, useState } from "../lib/preact-htm.js";
import { usarColecao } from "../nucleo/colecoes.js";
import { usarEstado } from "../nucleo/estado.js";
import { hrefDe } from "../nucleo/rotas.js";
import { deIso } from "../dominio/imovel.js";
import { dataCurta, dataHoraBreve, moeda, numero, plural, rotuloEtapa, tituloCurto } from "../dominio/formato.js";
import { textoDaAgenda } from "../nucleo/rotina.js";
import { Botao } from "../ui/Botao.js";
import { textoDaContagem } from "../ui/Contagem.js";
import { Esqueleto } from "../ui/Esqueleto.js";
import { ErroDosDados } from "../ui/GradeImoveis.js";
import { Icone } from "../ui/icones.js";
import { Selo } from "../ui/Selo.js";
import { classes } from "../ui/util.js";
import {
  DIAS_PROXIMOS,
  dataDoRelatorio,
  geralDoRelatorio,
  leiloesProximos,
  mudancasDosAcompanhados,
  novosPorBusca,
  ordenarRelatorios,
  relatorioNaoLido,
  resumoDoRelatorio,
  textoDoPeriodo,
} from "./novidades/calculo.js";
import { FolhaNovos, FolhaRelatorio } from "./novidades/folhas.js";
import { LinhaImovel } from "./novidades/linha.js";
import { alertasNaLinha, LinhaDePendencias, SelosDeAlerta } from "./catalogo/pecas.js";
import { usarItens } from "./catalogo/usarItens.js";

export const folhas = {
  "novidades-novos": FolhaNovos,
  "novidades-relatorio": FolhaRelatorio,
};

/** Quantos itens cada lista mostra antes do "Ver todos". */
const POR_BUSCA = 3;
const POR_LISTA = 5;

/* ------------------------------------------------------------------ peças */

function Secao({ id, titulo, alvo, acao, children }) {
  return html`<section class="novidades-secao" aria-labelledby=${id} data-teste=${id}>
    <div class="novidades-secao-topo">
      <h2 class="titulo-secao" id=${id} tabindex="-1" ref=${alvo}>${titulo}</h2>
      ${acao}
    </div>
    ${children}
  </section>`;
}

/** Seção sem nada a mostrar: uma frase e, quando ajuda, um caminho. */
function Nada({ children, rotulo, href }) {
  return html`<div class="novidades-nada">
    <p>${children}</p>
    ${href ? html`<${Botao} variante="secundario" tamanho="pequeno" href=${href}>${rotulo}<//>` : null}
  </div>`;
}

function VerTodos({ aberto, total, aoTocar }) {
  return html`<${Botao} variante="fantasma" tamanho="pequeno" classe="novidades-ver" aria-expanded=${aberto ? "true" : "false"} onClick=${aoTocar}>
    ${aberto ? "Mostrar menos" : `Ver todos (${numero(total, 0)})`}
  <//>`;
}

/* ------------------------------------------------------------------ alto da tela */

/** Os três números respondem à pergunta principal; cada um leva à sua seção. `nota`: linha abaixo deles. */
function Contadores({ itens, nota }) {
  const ir = (alvo) => {
    const elemento = alvo.current;
    if (!elemento) return;
    const calmo = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    elemento.closest("section").scrollIntoView({ block: "start", behavior: calmo ? "auto" : "smooth" });
    elemento.focus({ preventScroll: true });
  };
  return html`<div class="novidades-contadores" data-teste="contadores">
    ${itens.map(
      (c) => html`<button
        type="button"
        key=${c.id}
        class=${classes("novidades-contador", c.valor === 0 && "novidades-contador-zero")}
        onClick=${() => ir(c.alvo)}
        data-teste=${`contador-${c.id}`}
      >
        <strong>${numero(c.valor, 0)}</strong>
        <span>${c.rotulo}</span>
        ${c.alerta ? html`<span class="novidades-contador-alerta">${c.alerta}</span>` : null}
      </button>`,
    )}
    ${nota ? html`<p class="novidades-contadores-nota" data-teste="sem-acompanhados">${nota}</p>` : null}
  </div>`;
}

/* ------------------------------------------------------------------ seções */

function NovosNasBuscas({ calculo, alvo }) {
  const { agora, acoes } = usarEstado();
  const { ativas, grupos, semNovos, fora } = calculo;
  let corpo;
  if (ativas === 0) {
    corpo = html`<${Nada} rotulo="Ver buscas salvas" href=${hrefDe("buscas")}>
      Nenhuma busca ativa. Com uma busca salva, os achados que combinam com você aparecem aqui.
    <//>`;
  } else if (grupos.length === 0) {
    corpo = html`<${Nada}>Nada novo nas suas buscas.<//>`;
  } else {
    corpo = html`${grupos.map(
      ({ busca, itens }) => html`<div class="novidades-grupo" key=${busca.id} data-teste="grupo-busca">
        <h3 class="novidades-grupo-nome">${busca.nome} <span>${plural(itens.length, "novo", "novos")}</span></h3>
        <ul class="novidades-linhas">
          ${itens.slice(0, POR_BUSCA).map((imovel) => html`<${LinhaImovel} key=${imovel.id} imovel=${imovel} agora=${agora} />`)}
        </ul>
        ${itens.length > POR_BUSCA
          ? html`<${Botao}
              variante="fantasma"
              tamanho="pequeno"
              classe="novidades-ver"
              aria-haspopup="dialog"
              onClick=${() => acoes.abrirFolha("novidades-novos", { buscaId: busca.id })}
              data-teste="ver-novos"
              >Ver todos (${itens.length})<span class="so-leitor"> os novos de ${busca.nome}</span><//
            >`
          : null}
      </div>`,
    )}
    ${semNovos.length
      ? html`<p class="texto-apoio">Sem novidade em: ${semNovos.map((b) => b.nome).join(", ")}.</p>`
      : null}`;
  }
  return html`<${Secao}
    id="secao-novos"
    titulo="Novos nas suas buscas"
    alvo=${alvo}
    acao=${ativas > 0 ? html`<a class="novidades-atalho" href=${hrefDe("buscas")}>Buscas</a>` : null}
  >
    ${corpo}
    ${fora.length
      ? html`<button
          type="button"
          class="novidades-fora"
          aria-haspopup="dialog"
          onClick=${() => acoes.abrirFolha("novidades-novos", { buscaId: null })}
          data-teste="novos-fora"
        >
          <span>${ativas > 0 ? `Mais ${plural(fora.length, "novo", "novos")} fora das suas buscas` : `Ver ${plural(fora.length, "imóvel novo", "imóveis novos")}`}</span>
          <${Icone} nome="seta-direita" tamanho=${20} />
        </button>`
      : null}
  <//>`;
}

function LeiloesProximos({ itens, alvo }) {
  const { agora, catalogo } = usarEstado();
  const { itens: doCatalogo } = usarItens();
  const porId = useMemo(() => new Map(doCatalogo.map((i) => [i.id, i])), [doCatalogo]);
  const [tudo, definirTudo] = useState(false);
  let corpo;
  if (catalogo.size === 0) {
    corpo = html`<${Nada} rotulo="Explorar imóveis" href=${hrefDe("explorar")}>
      Toque no coração de um anúncio para acompanhar o imóvel: o leilão, as mudanças e o que falta decidir aparecem aqui.
    <//>`;
  } else if (itens.length === 0) {
    corpo = html`<${Nada}>Nenhum leilão nos próximos ${DIAS_PROXIMOS} dias entre os que você acompanha.<//>`;
  } else {
    const visiveis = tudo ? itens : itens.slice(0, POR_LISTA);
    corpo = html`<ul class="novidades-linhas">
        ${visiveis.map(({ imovel, item }) => {
          const acompanhado = porId.get(imovel.id);
          const temMaximo = typeof item.lance_max === "number" && item.lance_max > 0;
          return html`<${LinhaImovel}
            key=${imovel.id}
            imovel=${imovel}
            agora=${agora}
            extra=${html`<p class="novidades-linha-etapa">
                <span>${rotuloEtapa(item.etapa)}</span>
                ${temMaximo ? html`<span>Meu máximo: ${moeda(item.lance_max, { compacto: true })}</span>` : null}
              </p>
              ${alertasNaLinha(acompanhado?.pendencias) ? null : html`<${SelosDeAlerta} sinais=${imovel.sinais} />`}
              <${LinhaDePendencias} pendencias=${acompanhado?.pendencias} sinais=${imovel.sinais} />`}
          />`;
        })}
      </ul>
      ${itens.length > POR_LISTA ? html`<${VerTodos} aberto=${tudo} total=${itens.length} aoTocar=${() => definirTudo(!tudo)} />` : null}`;
  }
  return html`<${Secao}
    id="secao-proximos"
    titulo="Leilões próximos"
    alvo=${alvo}
    acao=${catalogo.size ? html`<a class="novidades-atalho" href=${hrefDe("catalogo")}>Catálogo</a>` : null}
  >
    ${itens.length ? html`<p class="texto-apoio">Imóveis que você acompanha, nos próximos ${DIAS_PROXIMOS} dias</p>` : null}
    ${corpo}
  <//>`;
}

function LinhaMudanca({ item: { mudanca, descricao }, nova, imovel }) {
  const nome = imovel ? tituloCurto(imovel) : mudanca.titulo || "Imóvel sem título";
  return html`<li class="novidades-mudanca" data-teste="mudanca" data-tipo=${mudanca.tipo}>
    <span class=${`novidades-mudanca-icone novidades-tom-${descricao.tom}`}><${Icone} nome=${descricao.icone} tamanho=${20} /></span>
    <div class="novidades-linha-texto">
      <h3 class="novidades-linha-titulo">
        <a href=${hrefDe("imovel", mudanca.id)}>${descricao.titulo}<span class="so-leitor">, ${nome}</span></a>
      </h3>
      <p class="novidades-mudanca-imovel" aria-hidden="true">${nome}</p>
      ${descricao.detalhe ? html`<p class="novidades-linha-meta">${descricao.detalhe}</p>` : null}
      <p class="novidades-linha-meta">
        ${nova ? html`<${Selo} tom="ouro-suave">Nova<//> ` : null}Registrada em ${dataCurta(mudanca.quando).split(" · ")[0]}
      </p>
    </div>
  </li>`;
}

function Mudancas({ recentes, anteriores, alvo }) {
  const { dados, catalogo } = usarEstado();
  const [tudo, definirTudo] = useState(false);
  if (catalogo.size === 0) return null;
  const todas = [...recentes, ...anteriores];
  // As novas aparecem sempre; as já vistas completam a lista curta.
  const visiveis = tudo ? todas : todas.slice(0, Math.max(recentes.length, POR_BUSCA));
  return html`<${Secao} id="secao-mudancas" titulo="Mudanças nos acompanhados" alvo=${alvo}>
    ${todas.length === 0
      ? html`<${Nada}>Nenhuma mudança de preço, data ou situação nos imóveis que você acompanha.<//>`
      : html`<ul class="novidades-linhas">
            ${visiveis.map(
              (item, i) => html`<${LinhaMudanca}
                key=${`${item.mudanca.id}-${item.mudanca.tipo}-${item.mudanca.quando}`}
                item=${item}
                nova=${i < recentes.length}
                imovel=${dados.porId.get(item.mudanca.id)}
              />`,
            )}
          </ul>
          ${todas.length > visiveis.length || tudo
            ? html`<${VerTodos} aberto=${tudo} total=${todas.length} aoTocar=${() => definirTudo(!tudo)} />`
            : null}`}
  <//>`;
}

function Relatorios({ lista, sincronizada }) {
  const { agora, config, acoes } = usarEstado();
  const [tudo, definirTudo] = useState(false);
  const abrir = (id) => {
    acoes.marcarRelatorioLido(id);
    acoes.abrirFolha("novidades-relatorio", { id });
  };
  let corpo;
  if (lista.length === 0 && !sincronizada) {
    corpo = html`<div role="status" class="novidades-esqueleto" data-teste="relatorios-carregando">
      <span class="so-leitor">Carregando os relatórios</span><${Esqueleto} altura="56px" />
    </div>`;
  } else if (lista.length === 0) {
    corpo = html`<${Nada}>Nenhum relatório ainda. A atualização automática roda ${textoDaAgenda("")}, e grava um aqui às segundas e quintas.<//>`;
  } else {
    const visiveis = tudo ? lista : lista.slice(0, POR_LISTA);
    corpo = html`<ul class="novidades-linhas">
        ${visiveis.map((relatorio) => {
          const resumo = resumoDoRelatorio(relatorio);
          return html`<li key=${relatorio.id}>
            <button
              type="button"
              class="novidades-relatorio-linha"
              aria-haspopup="dialog"
              onClick=${() => abrir(relatorio.id)}
              data-teste="relatorio"
              data-id=${relatorio.id}
            >
              <span class="novidades-mudanca-icone novidades-tom-neutro"><${Icone} nome="documento" tamanho=${20} /></span>
              <span class="novidades-relatorio-texto">
                <span class="novidades-linha-titulo">${dataDoRelatorio(relatorio)}</span>
                ${resumo ? html`<span class="novidades-linha-meta">${resumo}</span>` : null}
                ${relatorio.exemplo === true ? html`<span class="novidades-linha-meta">Demonstração, com dados fictícios</span>` : null}
              </span>
              ${relatorioNaoLido(relatorio, config, agora)
                ? html`<${Selo} tom="ouro-suave" data-teste="relatorio-nao-lido">Não lido<//>`
                : null}
              <${Icone} nome="seta-direita" tamanho=${20} />
            </button>
          </li>`;
        })}
      </ul>
      ${lista.length > POR_LISTA ? html`<${VerTodos} aberto=${tudo} total=${lista.length} aoTocar=${() => definirTudo(!tudo)} />` : null}`;
  }
  return html`<${Secao} id="secao-relatorios" titulo="Relatórios">${corpo}<//>`;
}

function Carregando() {
  return html`<div role="status" class="novidades-esqueleto" data-teste="novidades-carregando">
    <span class="so-leitor">Carregando as novidades</span>
    <${Esqueleto} altura="84px" />
    <${Esqueleto} largura="55%" altura="20px" />
    ${[0, 1, 2].map((i) => html`<${Esqueleto} key=${i} altura="88px" />`)}
  </div>`;
}

/* ------------------------------------------------------------------ tela */

export default function TelaNovidades() {
  const { dados, buscas, catalogo, novos, config, agora, banco, acoes } = usarEstado();
  const relatorios = usarColecao("relatorios");
  const alvoNovos = useRef(null);
  const alvoProximos = useRef(null);
  const alvoMudancas = useRef(null);
  const visto = config.visto_ate;

  const calculo = useMemo(
    () => novosPorBusca({ imoveis: dados.imoveis, buscas, novos, agora }),
    [dados.imoveis, buscas, novos, agora],
  );
  const proximos = useMemo(() => leiloesProximos({ catalogo, porId: dados.porId, agora }), [catalogo, dados.porId, agora]);
  const mudancas = useMemo(
    () => mudancasDosAcompanhados({ mudancas: dados.mudancas, catalogo, vistoAte: visto, agora }),
    [dados.mudancas, catalogo, visto, agora],
  );
  const lista = useMemo(() => ordenarRelatorios(relatorios.lista), [relatorios.lista]);
  // Demonstração não é novidade de verdade: não segura o "Marcar tudo como visto".
  const haRelatorioNovo = lista.some((r) => relatorioNaoLido(r, config, agora));

  // Sem resposta do banco, "nenhuma busca" e "nada acompanhado" seriam palpites.
  const esperando = dados.fase === "carregando" || (!banco.pronto && !banco.desatualizado);
  const ok = dados.fase === "ok" && !esperando;
  const haNovidade = novos.size > 0 || mudancas.recentes.length > 0 || haRelatorioNovo;
  const temVisita = deIso(visto) !== null;

  const marcar = async () => {
    const anterior = visto ?? null;
    const resposta = await acoes.marcarVisto();
    if (!resposta.ok) return;
    acoes.avisar("Tudo marcado como visto", {
      acao: { rotulo: "Desfazer", aoAcionar: () => void acoes.configurar({ visto_ate: anterior }) },
    });
  };

  // Quem não acompanha nada lê "0" sem saber por quê: a nota explica e dá o número geral do último relatório.
  const nota = catalogo.size
    ? ""
    : ["Você ainda não acompanha nenhum imóvel.", geralDoRelatorio(lista, { exemplo: dados.meta?.exemplo === true })].filter(Boolean).join(" ");
  const primeiro = proximos[0]?.prazo.urgencia;
  const contadores = [
    // Sem busca ativa, o número que interessa é o de todos os achados, o mesmo da aba.
    calculo.ativas
      ? { id: "novos", valor: calculo.total, rotulo: calculo.total === 1 ? "novo nas suas buscas" : "novos nas suas buscas", alvo: alvoNovos }
      : { id: "novos", valor: novos.size, rotulo: novos.size === 1 ? "imóvel novo" : "imóveis novos", alvo: alvoNovos },
    {
      id: "proximos",
      valor: proximos.length,
      rotulo: `${proximos.length === 1 ? "acompanhado" : "acompanhados"} com leilão em ${DIAS_PROXIMOS}\u00a0dias`,
      alerta: primeiro && primeiro.dias <= 3 ? `${proximos.length > 1 ? "o 1º " : ""}${textoDaContagem(primeiro)}` : "",
      alvo: alvoProximos,
    },
    // Sem catálogo a seção de mudanças não existe: o toque leva à explicação sobre acompanhar imóveis.
    { id: "mudancas", valor: mudancas.recentes.length, rotulo: mudancas.recentes.length === 1 ? "mudança nos acompanhados" : "mudanças nos acompanhados", alvo: catalogo.size ? alvoMudancas : alvoProximos },
  ];

  const secaoNovos = html`<${NovosNasBuscas} calculo=${calculo} alvo=${alvoNovos} />`;
  const secaoProximos = html`<${LeiloesProximos} itens=${proximos} alvo=${alvoProximos} />`;
  const secaoMudancas = html`<${Mudancas} ...${mudancas} alvo=${alvoMudancas} />`;
  const secaoRelatorios = html`<${Relatorios} lista=${lista} sincronizada=${relatorios.sincronizada} />`;
  // Sem achados para listar, o que tem data marcada vem primeiro (e à esquerda, em tela larga).
  const colunas = calculo.grupos.length === 0 && proximos.length > 0
    ? [[secaoProximos, secaoMudancas], [secaoNovos, secaoRelatorios]]
    : [[secaoNovos], [secaoProximos, secaoMudancas, secaoRelatorios]];

  return html`<header class="topo-app">
      <h1 class="titulo-tela">Novidades</h1>
      ${ok
        ? html`<div class="novidades-visita">
            <p data-teste="desde">
              ${textoDoPeriodo(temVisita ? dataHoraBreve(visto) : "", haNovidade)}
            </p>
            ${haNovidade
              ? html`<${Botao} variante="fantasma" tamanho="pequeno" icone="check" onClick=${marcar} data-teste="marcar-visto">Marcar tudo como visto<//>`
              : html`<p class="novidades-em-dia" data-teste="em-dia"><${Icone} nome="check" tamanho=${18} /><span>Tudo visto</span></p>`}
          </div>`
        : null}
    </header>
    ${esperando ? html`<${Carregando} />` : null}
    ${dados.fase === "erro" ? html`<${ErroDosDados} />` : null}
    ${ok
      ? html`<${Contadores} itens=${contadores} nota=${nota} />
          <div class="novidades-colunas">
            ${colunas.map((secoes, n) => html`<div class="novidades-coluna" key=${n}>${secoes}</div>`)}
          </div>`
      : null}
    ${dados.fase === "erro" ? secaoRelatorios : null}`;
}
