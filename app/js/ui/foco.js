/**
 * Foco do teclado quando o controle em uso some da tela: o "Desfazer" de um aviso que foi acionado, o botão
 * que abriu uma folha e deu lugar a outra coisa. Sem isto o foco cai no corpo da página e a pessoa recomeça
 * do alto, pelo menu.
 */

/**
 * Leva o foco, sem rolar a página, para o primeiro que existir:
 * - o substituto indicado por quem sumiu (seletor CSS);
 * - a folha aberta por cima, se houver uma;
 * - o ponto de retorno que a tela marcou com `data-foco-de-volta` (em Explorar, a contagem de resultados);
 * - a área principal da tela.
 * @param {string} [seletor]
 */
export function focoDeReserva(seletor = "") {
  const folhas = document.querySelectorAll(".folha-camada:not([inert]) > .folha");
  const principal = document.getElementById("principal");
  const alvo =
    (seletor ? document.querySelector(seletor) : null) ??
    folhas[folhas.length - 1] ??
    principal?.querySelector("[data-foco-de-volta]") ??
    principal;
  alvo?.focus?.({ preventScroll: true });
}

/** O foco está sem dono (no corpo da página ou em um elemento que saiu dela)? */
export function focoPerdido() {
  const ativo = document.activeElement;
  return !ativo || ativo === document.body || !ativo.isConnected;
}
