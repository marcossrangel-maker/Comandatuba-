/**
 * Rolagem da tela Explorar: põe um elemento logo abaixo do topo fixo (busca e categorias).
 * Sem rolagem suave: o que vem depois (teclado do celular, novo desenho) a interromperia no meio do caminho.
 */

/**
 * @param {Element | null | undefined} elemento
 * @param {number} [folga] espaço em px entre o topo fixo e o elemento
 */
export function rolarParaBaixoDoTopo(elemento, folga = 8) {
  const area = elemento?.closest?.("[data-rolagem]");
  if (!area) return;
  const fixo = area.querySelector(".explorar-topo")?.getBoundingClientRect().height ?? 0;
  const alvo = elemento.getBoundingClientRect().top - area.getBoundingClientRect().top + area.scrollTop - fixo - folga;
  area.scrollTop = Math.max(0, alvo);
}

/** Barra de resultados da tela Explorar que contém o elemento. */
const barraDeResultados = (dentroDaTela) => dentroDaTela?.closest?.(".tela-explorar")?.querySelector(".explorar-barra") ?? null;

let mapaNoAlto = false;

/**
 * Abrir o mapa a partir da lista rolada: a barra de resultados sobe para junto do topo fixo e o mapa fica com
 * a tela toda. Na primeira vez o módulo do mapa ainda está chegando e a página está curta demais para rolar
 * até lá; o pedido fica guardado e o mapa o atende ao aparecer (atenderMapaNoAlto).
 * @param {Element | null | undefined} dentroDaTela qualquer elemento da tela Explorar
 */
export function pedirMapaNoAlto(dentroDaTela) {
  rolarParaBaixoDoTopo(barraDeResultados(dentroDaTela), 4);
  mapaNoAlto = !dentroDaTela?.closest?.(".tela-explorar")?.querySelector(".mapa-visao");
}

export function cancelarMapaNoAlto() {
  mapaNoAlto = false;
}

/** O mapa acabou de entrar na página: atende, uma vez, ao pedido de subir. */
export function atenderMapaNoAlto(dentroDaTela) {
  if (!mapaNoAlto) return;
  mapaNoAlto = false;
  rolarParaBaixoDoTopo(barraDeResultados(dentroDaTela), 4);
}
