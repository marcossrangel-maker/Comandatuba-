/**
 * Folha: painel que sobe da base da tela (vira diálogo centralizado em telas largas).
 *
 * - O foco entra na folha ao abrir, fica preso nela (Tab dá a volta) e volta para quem abriu ao fechar.
 * - Esc, o véu e o botão fechar chamam `aoFechar`. O botão voltar do aparelho também fecha a folha
 *   (ver `usarVoltarFechaFolhas`), menos dentro do artefato, onde o histórico pertence ao hospedeiro.
 * - A alça no alto é só decorativa.
 *
 * As folhas são desenhadas na raiz do app (main.js), nunca dentro da área que rola. Cada tela declara as
 * suas na exportação `folhas`.
 */
import { html, useLayoutEffect, useRef } from "../lib/preact-htm.js";
import { ambiente } from "../nucleo/plataforma.js";
import { assinarRota } from "../nucleo/rotas.js";
import { BotaoIcone } from "./Botao.js";
import { classes, usarId } from "./util.js";

const FOCAVEIS =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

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
  if (anterior.current === undefined) anterior.current = document.activeElement;

  // Antes da pintura, junto com o ouvinte do Esc: fechada no mesmo instante, a folha ainda devolve o foco.
  useLayoutEffect(() => {
    if (ref.current) ref.current.focus({ preventScroll: true });
    return () => {
      const alvo = anterior.current;
      // Espera o fundo deixar de ser inerte. Se a tela mudou, o elemento já não está na página.
      setTimeout(() => {
        // Se nesse instante o foco já foi para outro controle, ele fica onde está.
        const livre = !document.activeElement || document.activeElement === document.body;
        if (livre && alvo && alvo.isConnected && typeof alvo.focus === "function") alvo.focus({ preventScroll: true });
      }, 0);
    };
  }, []);

  const aoTeclar = (evento) => {
    if (evento.key !== "Tab" || !ref.current) return;
    const focaveis = [...ref.current.querySelectorAll(FOCAVEIS)].filter((el) => el.getClientRects().length > 0);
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

/** Entradas de histórico criadas para folhas abertas e ainda não consumidas. */
let entradas = 0;
/** Eventos popstate que nós mesmos provocamos (ao fechar pela interface) e devem ser ignorados. */
let aIgnorar = 0;
let aoVoltarAtual = null;
let ouvindo = false;

function historicoDisponivel() {
  return typeof window !== "undefined" && ambiente() !== "artefato" && typeof window.history?.pushState === "function";
}

function ouvir() {
  if (ouvindo) return;
  ouvindo = true;
  window.addEventListener("popstate", () => {
    if (aIgnorar > 0) {
      aIgnorar -= 1;
      return;
    }
    if (entradas > 0) {
      entradas -= 1;
      if (aoVoltarAtual) aoVoltarAtual();
    }
  });
  // Ao trocar de tela as folhas fecham sozinhas; as entradas que sobraram no histórico são inofensivas.
  assinarRota(() => {
    entradas = 0;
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
    if (!historicoDisponivel()) return;
    ouvir();
    try {
      if (quantidade > entradas) {
        while (entradas < quantidade) {
          entradas += 1;
          window.history.pushState({ garimpoFolha: entradas }, "");
        }
      } else if (quantidade < entradas) {
        const passos = entradas - quantidade;
        entradas = quantidade;
        aIgnorar += 1;
        window.history.go(-passos);
      }
    } catch {
      entradas = quantidade;
    }
  }, [quantidade]);
}
