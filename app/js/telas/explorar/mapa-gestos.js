/**
 * Gestos do quadro do mapa: arrasto com um dedo ou com o mouse, pinça com dois dedos, pinça do
 * touchpad (roda com Ctrl), toque duplo, toque simples na terra e teclado. A roda comum continua rolando
 * a página.
 *
 * O quadro diz em `touch-action` se o gesto vertical é dele ou da página (ver mapa-quadro.js). Quando é da
 * página, o dedo que desliza para cima ou para baixo não chega a arrastar o mapa: o navegador ainda entrega os
 * primeiros movimentos antes de assumir a rolagem, e eles tirariam o enquadramento automático (e, com ele, a
 * rolagem da página no gesto seguinte).
 */

/** Movimento em px a partir do qual um toque vira arrasto. */
const LIMIAR = 7;
/** Espera pelo segundo toque: só depois dela o toque simples na terra vale (o duplo aproxima o mapa). */
const ESPERA_DO_TOQUE_DUPLO = 280;

/**
 * @param {HTMLElement} quadro
 * @param {{arrastar: (dx: number, dy: number) => void, aproximar: (fator: number, x: number, y: number) => void,
 *          saltar: (fator: number, x: number, y: number) => void, enquadrar: () => void,
 *          tocar?: (x: number, y: number) => void,
 *          tocarJa?: (x: number, y: number, alvo: Element) => boolean}} acoes
 *   posições em px a partir do canto do quadro; `saltar` é a versão animada de `aproximar`; `tocar` recebe o
 *   toque simples fora das bolhas e dos botões, depois da espera pelo toque duplo; `tocarJa` recebe o mesmo
 *   toque na hora e devolve true quando já cuidou dele
 * @returns {() => void} desliga os gestos
 */
export function ligarGestos(quadro, acoes) {
  /** Dedos (ou mouse) em contato: id para a última posição. */
  const dedos = new Map();
  let inicio = null;
  let arrastando = false;
  let ignorarClique = false;
  let toqueSimples = 0;
  let ultimoToque = -Infinity;
  /** O contato em curso começou nos botões de zoom: soltar sobre a terra não é um toque nela. */
  let noControle = false;

  const posicao = (evento) => {
    const r = quadro.getBoundingClientRect();
    return { x: evento.clientX - r.left, y: evento.clientY - r.top };
  };

  const capturar = () => {
    // O toque simples que ainda esperava pelo segundo não abre nada no meio de um arrasto.
    clearTimeout(toqueSimples);
    arrastando = true;
    ignorarClique = true;
    quadro.classList.add("mapa-arrastando");
    for (const id of dedos.keys()) {
      try {
        quadro.setPointerCapture(id);
      } catch {
        // O contato já terminou.
      }
    }
  };

  const aoPressionar = (evento) => {
    if (evento.pointerType === "mouse" && evento.button !== 0) return;
    // Um novo contato decide de novo: o toque que esperava não vale enquanto o dedo está no quadro.
    clearTimeout(toqueSimples);
    noControle = Boolean(evento.target.closest(".mapa-controles"));
    if (noControle) return;
    if (dedos.size === 0) {
      arrastando = false;
      ignorarClique = false;
      inicio = posicao(evento);
    }
    if (dedos.size >= 2) return;
    dedos.set(evento.pointerId, posicao(evento));
    if (dedos.size === 2) capturar();
  };

  const aoMover = (evento) => {
    const antes = dedos.get(evento.pointerId);
    if (!antes) return;
    const agora = posicao(evento);
    if (dedos.size === 1) {
      if (!arrastando) {
        const [dx, dy] = [agora.x - inicio.x, agora.y - inicio.y];
        if (Math.hypot(dx, dy) < LIMIAR) return;
        // Gesto vertical entregue à página: ela rola, e o mapa fica como está. Se o dedo virar para o lado
        // antes de o navegador assumir a rolagem, o arrasto começa aí. Vale para dedo e para caneta, que em
        // celular e tablet também rola a página; o mouse não rola ao arrastar e sempre move o mapa.
        if (evento.pointerType !== "mouse" && Math.abs(dy) > Math.abs(dx) && quadro.style.touchAction === "pan-y") return;
        capturar();
      }
      dedos.set(evento.pointerId, agora);
      acoes.arrastar(agora.x - antes.x, agora.y - antes.y);
      return;
    }
    const outro = [...dedos.entries()].find(([id]) => id !== evento.pointerId)[1];
    const distancia = (p) => Math.max(12, Math.hypot(p.x - outro.x, p.y - outro.y));
    const meio = (p) => ({ x: (p.x + outro.x) / 2, y: (p.y + outro.y) / 2 });
    const [m0, m1] = [meio(antes), meio(agora)];
    dedos.set(evento.pointerId, agora);
    acoes.arrastar(m1.x - m0.x, m1.y - m0.y);
    acoes.aproximar(distancia(agora) / distancia(antes), m1.x, m1.y);
  };

  const aoSoltar = (evento) => {
    if (!dedos.delete(evento.pointerId)) return;
    if (dedos.size === 0) {
      arrastando = false;
      quadro.classList.remove("mapa-arrastando");
    }
  };

  // Depois de arrastar a partir de uma bolha, o clique que o navegador ainda envia não a abre.
  const aoClicar = (evento) => {
    if (!ignorarClique || evento.target.closest(".mapa-controles")) return;
    ignorarClique = false;
    evento.preventDefault();
    evento.stopPropagation();
  };

  // Toque na terra (fora das bolhas e dos botões). Espera um instante: se vier o segundo, é toque duplo.
  const aoTocarNaTerra = (evento) => {
    if (evento.defaultPrevented || !acoes.tocar) return;
    // Mouse pressionado em um botão de zoom e solto sobre o estado: o navegador manda o clique para o quadro.
    if (noControle) {
      noControle = false;
      return;
    }
    if (evento.target.closest(".mapa-controles")) return;
    clearTimeout(toqueSimples);
    if (evento.target.closest("button, a, input")) {
      // Toque em uma bolha: se vier outro logo depois (a bolha de vários municípios se desfaz e o segundo toque
      // cai na terra), ele é a continuação de um toque duplo, e não um pedido para abrir a cidade.
      ultimoToque = performance.now();
      return;
    }
    const p = posicao(evento);
    if (acoes.tocarJa?.(p.x, p.y, evento.target)) return;
    const agora = performance.now();
    const duplo = agora - ultimoToque < ESPERA_DO_TOQUE_DUPLO + 40;
    ultimoToque = agora;
    if (duplo) return;
    toqueSimples = setTimeout(() => acoes.tocar(p.x, p.y), ESPERA_DO_TOQUE_DUPLO);
  };

  const aoClicarDuasVezes = (evento) => {
    if (evento.target.closest("button")) return;
    const p = posicao(evento);
    acoes.saltar(2, p.x, p.y);
  };

  const aoRodar = (evento) => {
    if (!evento.ctrlKey) return;
    evento.preventDefault();
    clearTimeout(toqueSimples);
    const p = posicao(evento);
    acoes.aproximar(Math.exp(-evento.deltaY * 0.01), p.x, p.y);
  };

  // Com dois dedos o gesto é sempre do mapa, mesmo quando o vertical com um dedo rola a página.
  const aoTocarComDois = (evento) => {
    if (evento.touches.length >= 2 && evento.cancelable) evento.preventDefault();
  };

  const aoTeclar = (evento) => {
    if (evento.target !== quadro || evento.altKey || evento.ctrlKey || evento.metaKey) return;
    const passo = 60;
    const r = quadro.getBoundingClientRect();
    const teclas = {
      ArrowLeft: () => acoes.arrastar(passo, 0),
      ArrowRight: () => acoes.arrastar(-passo, 0),
      ArrowUp: () => acoes.arrastar(0, passo),
      ArrowDown: () => acoes.arrastar(0, -passo),
      "+": () => acoes.saltar(1.6, r.width / 2, r.height / 2),
      "=": () => acoes.saltar(1.6, r.width / 2, r.height / 2),
      "-": () => acoes.saltar(1 / 1.6, r.width / 2, r.height / 2),
      0: () => acoes.enquadrar(),
    };
    const acao = teclas[evento.key];
    if (!acao) return;
    evento.preventDefault();
    acao();
  };

  const ouvintes = [
    ["pointerdown", aoPressionar],
    ["pointermove", aoMover],
    ["pointerup", aoSoltar],
    ["pointercancel", aoSoltar],
    ["click", aoClicar, { capture: true }],
    ["click", aoTocarNaTerra],
    ["dblclick", aoClicarDuasVezes],
    ["wheel", aoRodar, { passive: false }],
    ["touchmove", aoTocarComDois, { passive: false }],
    ["keydown", aoTeclar],
  ];
  // Um dedo solto fora do quadro antes de virar arrasto também precisa ser esquecido.
  const soltarFora = (evento) => aoSoltar(evento);
  // Toque na terra e, antes de ele valer, toque em outra coisa da página (o botão "Regiões", por exemplo): a
  // pessoa mudou de ideia, e o primeiro não marca uma região nem abre a cidade por cima do que ela acabou de abrir.
  const pressionarFora = (evento) => {
    if (!quadro.contains(evento.target)) clearTimeout(toqueSimples);
  };
  for (const [tipo, fn, opcoes] of ouvintes) quadro.addEventListener(tipo, fn, opcoes);
  window.addEventListener("pointerup", soltarFora);
  window.addEventListener("pointercancel", soltarFora);
  document.addEventListener("pointerdown", pressionarFora, true);
  return () => {
    clearTimeout(toqueSimples);
    for (const [tipo, fn, opcoes] of ouvintes) quadro.removeEventListener(tipo, fn, opcoes);
    window.removeEventListener("pointerup", soltarFora);
    window.removeEventListener("pointercancel", soltarFora);
    document.removeEventListener("pointerdown", pressionarFora, true);
  };
}
