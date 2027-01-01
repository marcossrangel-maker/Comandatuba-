/**
 * Folha: painel que sobe da base da tela (vira diálogo centralizado em telas largas).
 *
 * - O foco entra na folha ao abrir, fica preso nela (Tab dá a volta) e volta para quem abriu ao fechar. Se
 *   quem abriu sumiu com o que a folha fez ("Salvar esta busca" dá lugar à busca salva), o foco vai para o
 *   substituto que ele indicou em `data-foco-depois` (um seletor) ou para o ponto de retorno da tela (ui/foco.js).
 * - Esc, o véu e o botão fechar chamam `aoFechar`. O botão voltar (do aparelho ou do navegador) fecha só a
 *   folha de cima, em todos os ambientes (ver `usarVoltarFechaFolhas`).
 * - A folha de cima diz aos avisos (ui/Aviso.js) onde ficar: acima dela, se houver espaço, ou logo abaixo do
 *   cabeçalho, com o conteúdo descendo para dar lugar. Assim eles nunca cobrem uma opção nem um botão.
 * - A alça no alto é só decorativa.
 *
 * As folhas são desenhadas na raiz do app (main.js), nunca dentro da área que rola. Cada tela declara as
 * suas na exportação `folhas`.
 */
import { html, useLayoutEffect, useRef } from "../lib/preact-htm.js";
import { assinarRota, definirGuardaDeVolta } from "../nucleo/rotas.js";
import { BotaoIcone } from "./Botao.js";
import { focoDeReserva, focoPerdido } from "./foco.js";
import { classes, usarId } from "./util.js";

const FOCAVEIS =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

/** O que está dentro de um <details> recolhido ocupa lugar para o navegador, mas não recebe foco. */
function alcancavel(el) {
  const recolhido = el.closest("details:not([open])");
  return el.getClientRects().length > 0 && (!recolhido || (el.localName === "summary" && el.parentElement === recolhido));
}

/** Altura que um aviso de duas linhas ocupa, com as margens. */
const ESPACO_DO_AVISO = 72;

/**
 * Publica o lugar dos avisos com esta folha aberta: em --aviso-base (distância até a base da tela) quando cabem
 * acima dela; em --aviso-topo (distância até o alto), com data-aviso="dentro" na camada, quando não cabem.
 */
function posicionarAvisos(folha) {
  const camada = folha.parentElement;
  const topo = folha.querySelector(":scope > .folha-topo");
  const raiz = document.documentElement.style;
  // offsetTop ignora a animação de entrada, que move a folha só por transform.
  const dentro = folha.offsetTop < ESPACO_DO_AVISO;
  camada.dataset.aviso = dentro ? "dentro" : "acima";
  raiz.setProperty("--aviso-base", `${Math.round(camada.clientHeight - folha.offsetTop)}px`);
  raiz.setProperty("--aviso-topo", `${Math.round(folha.offsetTop + topo.offsetTop + topo.offsetHeight)}px`);
}

/**
 * @param {object} props
 * @param {string} props.titulo
 * @param {() => void} props.aoFechar
 * @param {any} [props.acao] conteúdo do canto direito do cabeçalho (ex.: botão "Limpar tudo")
 * @param {any} [props.rodape] conteúdo fixo na base (botões de ação)
 * @param {boolean} [props.cheia] ocupa quase toda a altura (formulários longos)
 * @param {boolean} [props.inerte] há outra folha por cima desta
 * @param {string} [props.idTeste]
 */
export function Folha({ titulo, aoFechar, acao, rodape, cheia = false, inerte = false, idTeste, children }) {
  const ref = useRef(null);
  const idTitulo = usarId("folha-titulo");

  // Lido no primeiro desenho: logo depois o fundo fica inerte e o navegador tira o foco de lá.
  const anterior = useRef(undefined);
  const substituto = useRef("");
  if (anterior.current === undefined) {
    anterior.current = document.activeElement;
    substituto.current = anterior.current?.dataset?.focoDepois ?? "";
  }

  // Antes da pintura, junto com o ouvinte do Esc: fechada no mesmo instante, a folha ainda devolve o foco.
  useLayoutEffect(() => {
    if (ref.current) ref.current.focus({ preventScroll: true });
    return () => {
      const alvo = anterior.current;
      // Espera o fundo deixar de ser inerte. Se a tela mudou, o elemento já não está na página.
      setTimeout(() => {
        // Se nesse instante o foco já foi para outro controle, ele fica onde está.
        if (!focoPerdido()) return;
        if (alvo && alvo.isConnected && typeof alvo.focus === "function") alvo.focus({ preventScroll: true });
        // O alvo saiu da página. Ele pode ter ficado em outra folha, fechada no mesmo instante ("Renomear"
        // dentro de "Mais"): a de baixo tem a vez de devolver o foco a quem abriu tudo, e só depois vale a reserva.
        else setTimeout(() => focoPerdido() && focoDeReserva(substituto.current), 0);
      }, 0);
    };
  }, []);

  useLayoutEffect(() => {
    if (inerte || !ref.current) return undefined;
    const folha = ref.current;
    const medir = () => posicionarAvisos(folha);
    medir();
    if (typeof ResizeObserver !== "function") return undefined;
    const observador = new ResizeObserver(medir);
    observador.observe(folha);
    observador.observe(folha.parentElement);
    observador.observe(folha.querySelector(":scope > .folha-topo"));
    return () => observador.disconnect();
  }, [inerte]);

  const aoTeclar = (evento) => {
    if (evento.key !== "Tab" || !ref.current) return;
    const focaveis = [...ref.current.querySelectorAll(FOCAVEIS)].filter(alcancavel);
    if (focaveis.length === 0) {
      evento.preventDefault();
      return;
    }
    const primeiro = focaveis[0];
    const ultimo = focaveis[focaveis.length - 1];
    const ativo = document.activeElement;
    if (evento.shiftKey && (ativo === primeiro || ativo === ref.current)) {
      evento.preventDefault();
      ultimo.focus();
    } else if (!evento.shiftKey && ativo === ultimo) {
      evento.preventDefault();
      primeiro.focus();
    }
  };

  return html`<div class="folha-camada" data-teste=${idTeste} inert=${inerte}>
    <div class="folha-veu" onClick=${aoFechar} />
    <section
      class=${classes("folha", cheia && "folha-cheia")}
      role="dialog"
      aria-modal="true"
      aria-labelledby=${idTitulo}
      tabindex="-1"
      ref=${ref}
      onKeyDown=${aoTeclar}
    >
      <div class="folha-alca" aria-hidden="true" />
      <header class="folha-topo">
        <${BotaoIcone} icone="fechar" rotulo="Fechar" onClick=${aoFechar} data-teste="folha-fechar" />
        <h2 class="folha-titulo" id=${idTitulo}>${titulo}</h2>
        <div class="folha-acao">${acao}</div>
      </header>
      <div class="folha-corpo">${children}</div>
      ${rodape ? html`<footer class="folha-rodape">${rodape}</footer>` : null}
    </section>
  </div>`;
}

/* ------------------------------------------------------------------ voltar fecha a folha */

/*
 * Cada folha aberta tem uma entrada no histórico, com o mesmo endereço e {garimpoFolha: n} no estado
 * (n = quantas folhas havia abertas ali). Voltar passa a cair na entrada de baixo, sem trocar de rota.
 * A cada popstate, a profundidade da entrada em que se chegou é comparada com as folhas abertas:
 * - menos folhas na entrada do que na tela: foi um voltar, e as de cima fecham;
 * - mais folhas na entrada do que na tela: é uma entrada que sobrou (a pessoa saiu da tela com a folha
 *   aberta e voltou depois), e o app recua até a entrada da tela.
 */

/** Folhas abertas agora, segundo o app. */
let abertas = 0;
/** Recuo pedido pelo app (folha fechada pela interface) e ainda não atendido pelo navegador. */
let recuando = false;
let relogioDoRecuo = null;
/** O navegador recusou criar entradas: quem segura o voltar é a guarda de rotas.js. */
let semEntradas = false;
let aoVoltarAtual = null;
let ouvindo = false;

const profundidade = () => {
  const n = window.history.state?.garimpoFolha;
  return Number.isInteger(n) && n > 0 ? n : 0;
};

function fecharAte(quantas) {
  const excesso = abertas - quantas;
  // Já conta como fechada: outro voltar pode chegar antes do próximo desenho.
  abertas = quantas;
  for (let i = 0; i < excesso; i += 1) aoVoltarAtual?.();
}

function encerrarRecuo() {
  recuando = false;
  clearTimeout(relogioDoRecuo);
}

/** Põe o histórico de acordo com as folhas abertas. */
function acertarHistorico() {
  if (recuando || semEntradas) return;
  try {
    let n = profundidade();
    if (n > abertas) {
      recuando = true;
      // Se o navegador não atender o pedido, o próximo voltar da pessoa não pode ser confundido com ele.
      relogioDoRecuo = setTimeout(encerrarRecuo, 1000);
      window.history.go(abertas - n);
      return;
    }
    while (n < abertas) {
      n += 1;
      window.history.pushState({ garimpoFolha: n }, "");
    }
  } catch {
    encerrarRecuo();
    semEntradas = true;
  }
}

function ouvir() {
  if (ouvindo) return;
  ouvindo = true;
  window.addEventListener("popstate", () => {
    if (recuando) encerrarRecuo();
    else if (profundidade() < abertas && !semEntradas) fecharAte(profundidade());
    acertarHistorico();
  });
  // Ao trocar de tela as folhas fecham sozinhas (estado.js).
  assinarRota(() => {
    abertas = 0;
  });
  definirGuardaDeVolta(() => {
    if (!semEntradas || abertas === 0) return false;
    fecharAte(abertas - 1);
    return true;
  });
}

/**
 * Faz o botão voltar (do aparelho ou do navegador) fechar a folha de cima, e Esc também.
 * Chame uma vez, no componente que desenha a pilha de folhas.
 * @param {number} quantidade quantas folhas estão abertas agora
 * @param {() => void} aoVoltar fecha a folha de cima
 */
export function usarVoltarFechaFolhas(quantidade, aoVoltar) {
  aoVoltarAtual = aoVoltar;

  // Antes da pintura: um Esc apertado assim que a folha aparece já encontra quem o ouça.
  useLayoutEffect(() => {
    if (quantidade === 0) return undefined;
    const aoTeclar = (evento) => {
      if (evento.key === "Escape" && !evento.defaultPrevented) {
        evento.preventDefault();
        aoVoltar();
      }
    };
    document.addEventListener("keydown", aoTeclar);
    return () => document.removeEventListener("keydown", aoTeclar);
  }, [quantidade === 0, aoVoltar]);

  // Junto com o desenho: se a entrada do histórico viesse depois, um voltar imediato trocaria de tela.
  useLayoutEffect(() => {
    ouvir();
    abertas = quantidade;
    acertarHistorico();
  }, [quantidade]);
}
