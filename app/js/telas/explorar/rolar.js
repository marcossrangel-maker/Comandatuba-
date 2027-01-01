/**
 * Rolagem da tela Explorar: põe um elemento logo abaixo do topo fixo (busca e categorias).
 * Sem rolagem suave: o que vem depois (teclado do celular, novo desenho) a interromperia no meio do caminho.
 */

/** Quem acompanha as rolagens pedidas pelo app: o mapa, que segura o quadro no lugar. */
let vigiaDaRolagem = null;

/**
 * O mapa mantém o quadro na mesma altura da tela e desfaria, como se fosse um desvio, a rolagem que o próprio
 * app pediu. Com este aviso ele abre antes o espaço para a rolagem caber (`antes`) e toma o novo lugar do
 * quadro como referência (`depois`), seja qual for a ordem em que o navegador entrega os acontecimentos.
 * @param {{antes: (alvo: number) => void, depois: () => void}} vigia
 * @returns {() => void} deixa de acompanhar
 */
export function acompanharRolagemPedida(vigia) {
  vigiaDaRolagem = vigia;
  return () => {
    if (vigiaDaRolagem === vigia) vigiaDaRolagem = null;
  };
}

/**
 * @param {Element | null | undefined} elemento
 * @param {number} [folga] espaço em px entre o topo fixo e o elemento
 */
export function rolarParaBaixoDoTopo(elemento, folga = 8) {
  const area = elemento?.closest?.("[data-rolagem]");
  if (!area) return;
  const fixo = area.querySelector(".explorar-topo")?.getBoundingClientRect().height ?? 0;
  const alvo = Math.max(0, elemento.getBoundingClientRect().top - area.getBoundingClientRect().top + area.scrollTop - fixo - folga);
  vigiaDaRolagem?.antes(alvo);
  area.scrollTop = alvo;
  vigiaDaRolagem?.depois();
}

/**
 * Como rolarParaBaixoDoTopo, mas só quando o alto do elemento ficou escondido atrás do topo fixo (ou acima da
 * área): quem já o vê inteiro não tem a página mexida.
 * @param {Element | null | undefined} elemento
 * @param {number} [folga]
 */
export function mostrarAbaixoDoTopo(elemento, folga = 8) {
  const area = elemento?.closest?.("[data-rolagem]");
  if (!area) return;
  const fixo = area.querySelector(".explorar-topo")?.getBoundingClientRect().bottom ?? area.getBoundingClientRect().top;
  if (elemento.getBoundingClientRect().top < fixo) rolarParaBaixoDoTopo(elemento, folga);
}

/**
 * Depois de uma ação que tira da tela o controle em foco (um botão que some com o novo desenho), o foco do
 * teclado cairia no corpo da página e a pessoa recomeçaria do alto. Ele segue então para um vizinho que
 * continua na tela. Só age se o foco de fato se perdeu, e não rola a página.
 * @param {() => (Element | null | undefined)} obterAlvo chamada depois do novo desenho
 */
export function focarSePerdeu(obterAlvo) {
  requestAnimationFrame(() => {
    const ativo = document.activeElement;
    if (ativo && ativo !== document.body && ativo.isConnected) return;
    obterAlvo()?.focus({ preventScroll: true });
  });
}

/**
 * O controle acionado some com a troca da lista: quem usa o teclado continua na contagem de resultados, que
 * diz o que mudou.
 * @param {Element | null | undefined} [dentroDaTela] qualquer elemento da tela Explorar
 */
export function focarContagem(dentroDaTela) {
  const tela = dentroDaTela?.closest?.(".tela-explorar") ?? document.querySelector(".tela-explorar");
  focarSePerdeu(() => tela?.querySelector(".explorar-contagem"));
}

/**
 * Segundo toque de um toque duplo: o painel que acabou de abrir ou fechar mudou o que está debaixo do dedo, e
 * esse toque acionaria outra coisa (uma região, a régua, "Ordenar por"). Por um instante os toques não valem;
 * o teclado continua valendo.
 * @param {number} [ms]
 */
export function ignorarToquesPorUmInstante(ms = 400) {
  const engolir = (evento) => {
    if (evento.detail === 0) return;
    evento.preventDefault();
    evento.stopPropagation();
  };
  document.addEventListener("click", engolir, true);
  setTimeout(() => document.removeEventListener("click", engolir, true), ms);
}

/**
 * Faixa que corre de lado: traz o item para o meio da parte visível, sem mexer na rolagem da página.
 * @param {HTMLElement | null | undefined} faixa
 * @param {HTMLElement | null | undefined} item
 */
export function trazerParaOMeio(faixa, item) {
  if (!faixa || !item || faixa.scrollWidth <= faixa.clientWidth) return;
  const inicio = item.getBoundingClientRect().left - faixa.getBoundingClientRect().left + faixa.scrollLeft;
  faixa.scrollTo({ left: Math.max(0, inicio - Math.max(0, (faixa.clientWidth - item.offsetWidth) / 2)) });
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
