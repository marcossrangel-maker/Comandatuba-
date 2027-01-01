/**
 * Geometria da busca no mapa: contorno de um conjunto de municípios (uma região, a área da busca), divisas
 * entre regiões, município sob um ponto e lugar dos nomes das regiões.
 *
 * A malha (ref/sp-mapa.json) foi simplificada preservando a topologia: a divisa entre dois municípios é o
 * mesmo trecho, ponto a ponto, nas duas formas. Por isso basta contar de quem é cada trecho: o que pertence
 * a um só município do conjunto está na borda dele. Tudo puro e testado em
 * app/tests/unidade/mapa-area.test.mjs.
 */

const RE_ANEL = /M[^M]+/g;
const RE_PONTO = /(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/g;

/** Anéis (listas de [x, y]) de um caminho feito só de M, L e Z com coordenadas absolutas. */
export function aneisDoCaminho(d) {
  const aneis = [];
  for (const trecho of String(d).match(RE_ANEL) ?? []) {
    const pontos = [];
    for (const m of trecho.matchAll(RE_PONTO)) pontos.push([Number(m[1]), Number(m[2])]);
    if (pontos.length >= 3) aneis.push(pontos);
  }
  return aneis;
}

/** Anéis de cada forma e de quem é cada trecho de divisa. Calculado uma vez e guardado na própria malha. */
function geometria(mapa) {
  if (mapa.geometria) return mapa.geometria;
  const aneis = new Map();
  const trechos = new Map();
  for (const forma of mapa.formas) {
    const lista = aneisDoCaminho(forma.d);
    aneis.set(forma.i, lista);
    for (const anel of lista) {
      for (let k = 0; k < anel.length; k++) {
        const a = anel[k];
        const b = anel[(k + 1) % anel.length];
        if (a[0] === b[0] && a[1] === b[1]) continue;
        const [p, q] = a[0] < b[0] || (a[0] === b[0] && a[1] <= b[1]) ? [a, b] : [b, a];
        const chave = `${p[0]},${p[1]}|${q[0]},${q[1]}`;
        const trecho = trechos.get(chave);
        if (trecho) trecho.donos.push(forma.i);
        else trechos.set(chave, { d: `M${p[0]},${p[1]}L${q[0]},${q[1]}`, donos: [forma.i] });
      }
    }
  }
  mapa.geometria = { aneis, trechos: [...trechos.values()] };
  return mapa.geometria;
}

/**
 * Contorno do conjunto de municípios: os trechos que só um município do conjunto tem.
 * @param {object} mapa malha pronta (nucleo/mapa.js)
 * @param {(ibge: number) => boolean} dentro
 * @returns {string} caminho SVG; "" quando o conjunto é vazio
 */
export function contornoDe(mapa, dentro) {
  let d = "";
  for (const trecho of geometria(mapa).trechos) {
    let n = 0;
    for (const ibge of trecho.donos) if (dentro(ibge)) n += 1;
    if (n === 1) d += trecho.d;
  }
  return d;
}

const RE_TRECHO = /M([^ML]+)L([^MLZ]+)/g;

/**
 * Emenda ponta com ponta os trechos soltos de um contorno ("Mx,yLx,y", um por divisa) em linhas contínuas,
 * fechadas com Z quando dão a volta. Serve ao traço interrompido: o padrão do tracejado recomeça a cada
 * subcaminho, e um contorno feito de dezenas de trechos de poucos px saía quase todo cheio.
 * @param {string} d caminho feito só de trechos "Mx,yLx,y" (a saída de contornoDe)
 * @returns {string} os mesmos trechos, em poucos subcaminhos
 */
export function emLinhasContinuas(d) {
  const trechos = [];
  const porPonto = new Map();
  for (const m of String(d).matchAll(RE_TRECHO)) {
    for (const ponto of [m[1], m[2]]) {
      const lista = porPonto.get(ponto);
      if (lista) lista.push(trechos.length);
      else porPonto.set(ponto, [trechos.length]);
    }
    trechos.push([m[1], m[2]]);
  }
  const usado = new Array(trechos.length).fill(false);
  /** Leva a linha adiante a partir do ponto, trecho a trecho, e devolve os pontos por onde passou. */
  const seguir = (ponto) => {
    const caminho = [];
    for (;;) {
      const i = porPonto.get(ponto).find((k) => !usado[k]);
      if (i === undefined) return caminho;
      usado[i] = true;
      ponto = trechos[i][0] === ponto ? trechos[i][1] : trechos[i][0];
      caminho.push(ponto);
    }
  };
  let saida = "";
  const tracar = (inicio) => {
    const adiante = seguir(inicio);
    if (!adiante.length) return;
    const fechada = adiante[adiante.length - 1] === inicio;
    // Linha aberta pega pelo meio: o que havia antes do ponto de partida vem na frente, de trás para diante.
    const pontos = fechada ? [inicio, ...adiante.slice(0, -1)] : [...seguir(inicio).reverse(), inicio, ...adiante];
    saida += `M${pontos.join("L")}${fechada ? "Z" : ""}`;
  };
  // Primeiro as pontas soltas (um trecho só no ponto), para a linha aberta sair inteira; depois, as voltas.
  for (const [ponto, lista] of porPonto) if (lista.length === 1) tracar(ponto);
  for (const [ponto] of porPonto) tracar(ponto);
  return saida;
}

/**
 * Divisas entre grupos de municípios (as regiões): os trechos entre dois municípios de grupos diferentes.
 * A borda do estado não entra.
 * @param {(ibge: number) => (string | undefined)} grupoDe
 */
export function divisasEntre(mapa, grupoDe) {
  let d = "";
  for (const trecho of geometria(mapa).trechos) {
    if (trecho.donos.length === 2 && grupoDe(trecho.donos[0]) !== grupoDe(trecho.donos[1])) d += trecho.d;
  }
  return d;
}

/** Formas dos municípios que passam no teste, em um caminho só. */
export function formasDe(mapa, passa) {
  let d = "";
  for (const forma of mapa.formas) if (passa(forma.i)) d += forma.d;
  return d;
}

function dentroDoAnel(anel, x, y) {
  let dentro = false;
  for (let i = 0, j = anel.length - 1; i < anel.length; j = i++) {
    const [xi, yi] = anel[i];
    const [xj, yj] = anel[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) dentro = !dentro;
  }
  return dentro;
}

/**
 * Município sob o ponto (em unidades da malha), ou null no mar e fora do estado.
 * @returns {{i: number, x: number, y: number, d: string, caixa: number[]} | null}
 */
export function municipioEm(mapa, x, y) {
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  const { aneis } = geometria(mapa);
  for (const forma of mapa.formas) {
    const c = forma.caixa;
    if (x < c[0] || x > c[2] || y < c[1] || y > c[3]) continue;
    let dentro = false;
    for (const anel of aneis.get(forma.i)) if (dentroDoAnel(anel, x, y)) dentro = !dentro;
    if (dentro) return forma;
  }
  return null;
}

/** Área (com sinal descartado) de uma forma, em unidades ao quadrado. */
function areaDaForma(aneisDaForma) {
  let total = 0;
  for (const anel of aneisDaForma) {
    let soma = 0;
    for (let i = 0, j = anel.length - 1; i < anel.length; j = i++) soma += anel[j][0] * anel[i][1] - anel[i][0] * anel[j][1];
    total += Math.abs(soma) / 2;
  }
  return total;
}

/** Quantos lugares de reserva um grupo oferece para o rótulo. */
const MAXIMO_DE_ALTERNATIVAS = 24;

/**
 * Caixa e lugar do nome de um grupo de municípios. O nome fica na sede do município mais próximo do centro
 * do grupo (pesado pela área): assim ele cai sempre dentro do grupo, mesmo quando o grupo abraça outro.
 * As outras sedes, da mais central à mais afastada, ficam de reserva para quando o lugar estiver tomado.
 * @param {number[]} ibges
 * @returns {{x: number, y: number, caixa: [number, number, number, number], alternativas: Array<{x: number, y: number}>} | null}
 *   null sem município na malha
 */
export function lugarDoGrupo(mapa, ibges) {
  const { aneis } = geometria(mapa);
  const formas = ibges.map((ibge) => mapa.porIbge.get(Number(ibge))).filter(Boolean);
  if (!formas.length) return null;
  let peso = 0;
  let cx = 0;
  let cy = 0;
  const caixa = [Infinity, Infinity, -Infinity, -Infinity];
  for (const forma of formas) {
    const area = areaDaForma(aneis.get(forma.i)) || 1e-6;
    peso += area;
    cx += forma.x * area;
    cy += forma.y * area;
    caixa[0] = Math.min(caixa[0], forma.caixa[0]);
    caixa[1] = Math.min(caixa[1], forma.caixa[1]);
    caixa[2] = Math.max(caixa[2], forma.caixa[2]);
    caixa[3] = Math.max(caixa[3], forma.caixa[3]);
  }
  cx /= peso;
  cy /= peso;
  const porCentro = formas
    .map((forma) => ({ x: forma.x, y: forma.y, distancia: Math.hypot(forma.x - cx, forma.y - cy) }))
    .sort((a, b) => a.distancia - b.distancia);
  const [melhor, ...outras] = porCentro;
  return {
    x: melhor.x,
    y: melhor.y,
    caixa,
    alternativas: outras.slice(0, MAXIMO_DE_ALTERNATIVAS).map(({ x, y }) => ({ x, y })),
  };
}

/**
 * Larguras estimadas, em px, dos rótulos de região (12 px em negrito, com a pílula do número). Erram para
 * mais: rótulo nenhum encosta no vizinho. O teste e2e do mapa confere a estimativa com o tamanho desenhado.
 */
export const larguraDoRotulo = (nome, quantidade) => Math.ceil(String(nome).length * 7 + String(quantidade).length * 7.4) + 36;
export const larguraDoNumero = (quantidade) => Math.ceil(String(quantidade).length * 7.4) + 20;
export const ALTURA_DO_ROTULO = 26;

/** Quanto o nome pode deslizar de lado, em fração da largura dele: o ponto da região continua sob o rótulo. */
const DESVIOS_DO_NOME = [0, -0.22, 0.22, -0.4, 0.4];

/** Em quantos lugares de reserva, além do principal, o nome de uma região marcada é tentado. */
const RESERVAS_DO_NOME = 16;

/** Quanto o nome de uma região marcada pode subir ou descer, em px: o ponto continua sob o rótulo. */
const SUBIDAS_DO_NOME = [0, -9, 9];

/**
 * Peso do rótulo de uma região ao comparar arranjos: o de região marcada vale mais que todos os outros
 * juntos, e o de região com imóveis, cem vezes o de uma vazia.
 */
const pesoDoRotulo = (regiao) => (regiao.ativa ? 1000000 : regiao.quantidade > 0 ? 10000 : 100);

const seCruzam = (a, b) => a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];

/** Até quantas regiões marcadas vale refazer o arranjo deixando algumas só com o número. */
const MARCADAS_COM_EMERGENCIA = 5;

/**
 * Rótulos de região para esta escala, sem um cobrir o outro e sem sair da janela.
 *
 * 1. Toda região garante primeiro o número de imóveis, no lugar dela ou em um lugar de reserva. Sem lugar
 *    livre, o número pode tomar o de uma vizinha que ache outro lugar para o dela.
 * 2. As regiões marcadas trocam o número pelo nome (é a escolha da pessoa: tem de dar para ler). Entre os
 *    lugares em que o nome cabe, vale o que deixa mais vizinhas com o número delas, primeiro as que têm imóveis.
 *    Com muitas marcadas em pouco espaço, uma delas pode ficar só com o número para nenhuma ficar sem rótulo.
 * 3. Onde sobra espaço, o número vira nome, começando pelas regiões com mais imóveis. Apertado, o nome
 *    desliza um pouco para o lado, sem sair de cima do ponto da região, e pode fazer deslizar o nome de uma
 *    vizinha não marcada ou mandar o número dela para um lugar de reserva.
 *
 * A região que nem com o número cabe fica sem rótulo (continua valendo o toque nela e a lista de regiões).
 *
 * @param {Array<{nome: string, x: number, y: number, quantidade: number, ativa: boolean, alternativas?: Array<{x: number, y: number}>}>} regioes
 * @param {number} escala px por unidade
 * @param {{janela?: number[], evitar?: number[][], medida?: {arranjos?: number}}} [opcoes] em px (unidades da
 *   malha vezes a escala): a parte visível do mapa, [x0, y0, x1, y1], e caixas que nenhum rótulo pode cobrir
 *   (os botões de zoom). `medida`, se vier, recebe quantos arranjos foram feitos (para os testes do custo)
 * @returns {Array<{nome: string, x: number, y: number, quantidade: number, ativa: boolean, curto: boolean}>}
 *   x e y (centro do rótulo) em unidades da malha; `curto` quando só o número aparece
 */
export function rotulosDasRegioes(regioes, escala, opcoes = {}) {
  const marcadas = regioes.filter((regiao) => regiao.ativa).map((regiao) => regiao.nome);
  const semRotulo = (rotulos) => marcadas.filter((nome) => !rotulos.some((r) => r.nome === nome));
  // Cada arranjo custa de alguns a dezenas de ms, e isto roda a cada toque em uma região: a conta fica à mão.
  let arranjos = 0;
  const arranjar = (frente, soNumero) => {
    arranjos += 1;
    return arranjarRotulos(regioes, escala, opcoes, frente, soNumero);
  };
  let melhor = arranjar([]);
  let faltamNoMelhor = semRotulo(melhor);
  // Com várias regiões marcadas em um canto apertado, o nome de uma pode tomar todos os lugares de outra, que
  // ficaria sem rótulo nenhum. A que faltou passa então à frente das outras marcadas e o arranjo é refeito;
  // vale o primeiro em que nenhuma marcada falta (ou, se não houver, o que deixa menos de fora).
  const frente = [];
  let faltam = faltamNoMelhor;
  for (let volta = 0; volta < 3 && faltam.length; volta += 1) {
    const novas = faltam.filter((nome) => !frente.includes(nome));
    if (!novas.length) break;
    frente.unshift(...novas);
    const outro = arranjar(frente);
    faltam = semRotulo(outro);
    if (faltam.length < faltamNoMelhor.length) {
      melhor = outro;
      faltamNoMelhor = faltam;
    }
  }
  // Ainda falta alguma (quatro ou cinco marcadas em uma tela estreita): marcadas passam a ficar só com o
  // número, e o espaço que o nome delas tomaria serve à que estava sem rótulo. Primeiro uma só (a que faltou
  // e depois as outras), depois a que faltou junto com cada uma das outras e, por fim, todas: melhor números
  // a mais que uma região escolhida sem nada escrito. Com seis ou mais marcadas a passada não roda: seriam
  // dezenas de arranjos a cada toque, para um caso em que a falta de rótulo é limite aceito (ARQUITETURA.md).
  if (faltamNoMelhor.length && marcadas.length <= MARCADAS_COM_EMERGENCIA) {
    const candidatas = [...faltamNoMelhor, ...marcadas.filter((nome) => !faltamNoMelhor.includes(nome))];
    const grupos = candidatas.map((nome) => [nome]);
    for (let a = 0; a < faltamNoMelhor.length; a += 1) {
      for (let b = a + 1; b < candidatas.length; b += 1) grupos.push([candidatas[a], candidatas[b]]);
    }
    if (candidatas.length > 2) grupos.push(candidatas);
    for (const soNumero of grupos) {
      const outro = arranjar(frente, soNumero);
      const faltam = semRotulo(outro);
      if (faltam.length >= faltamNoMelhor.length) continue;
      melhor = outro;
      faltamNoMelhor = faltam;
      if (!faltam.length) break;
    }
  }
  if (opcoes.medida) opcoes.medida.arranjos = arranjos;
  return melhor;
}

/**
 * Um arranjo dos rótulos; `frente` são nomes de regiões marcadas que passam à frente das outras marcadas e
 * `soNumero`, nomes de regiões marcadas que ficam só com o número.
 */
function arranjarRotulos(regioes, escala, opcoes, frente, soNumero = []) {
  const { janela = null, evitar = [] } = opcoes;
  const vez = (regiao) => {
    const i = frente.indexOf(regiao.nome);
    return i < 0 ? frente.length : i;
  };
  const ordem = [...regioes].sort(
    (a, b) => Number(b.ativa) - Number(a.ativa) || vez(a) - vez(b) || b.quantidade - a.quantidade || a.nome.localeCompare(b.nome, "pt-BR"),
  );
  /** Lugar de cada região: caixa do rótulo, a mesma caixa com folga e se é só o número. */
  let postos = new Map();

  /**
   * Caixa do rótulo no ponto, deslizada de lado por `desvio` (fração da largura) e para cima ou para baixo
   * por `sobe` (px): o ponto continua sob o rótulo. null quando o ponto está fora da janela, o rótulo não
   * cabe nela ou cobriria os botões.
   */
  const caixaEm = (ponto, largura, desvio = 0, sobe = 0) => {
    const y = ponto.y * escala + sobe;
    let x = ponto.x * escala;
    if (janela) {
      const [x0, y0, x1, y1] = janela;
      if (x < x0 || x > x1 || y - ALTURA_DO_ROTULO / 2 < y0 || y + ALTURA_DO_ROTULO / 2 > y1 || largura > x1 - x0) return null;
      x = Math.min(Math.max(x + desvio * largura, x0 + largura / 2), x1 - largura / 2);
    } else {
      x += desvio * largura;
    }
    const caixa = [x - largura / 2, y - ALTURA_DO_ROTULO / 2, x + largura / 2, y + ALTURA_DO_ROTULO / 2];
    return evitar.some((o) => seCruzam(o, caixa)) ? null : caixa;
  };
  const pontosDe = (regiao) => [regiao, ...(regiao.alternativas ?? [])];
  /** Regiões, fora a dona, cujo rótulo encosta na caixa. */
  const vizinhasEm = (caixa, dona) => {
    const lista = [];
    for (const [regiao, posto] of postos) if (regiao !== dona && seCruzam(posto.folga, caixa)) lista.push(regiao);
    return lista;
  };
  const livre = (caixa, dona) => {
    for (const [regiao, posto] of postos) if (regiao !== dona && seCruzam(posto.folga, caixa)) return false;
    return true;
  };
  const ocupar = (regiao, caixa, curto) => {
    postos.set(regiao, { caixa, folga: [caixa[0] - 3, caixa[1] - 2, caixa[2] + 3, caixa[3] + 2], curto });
    return true;
  };

  /** Caixas em que o número da região pode ficar, da preferida à última reserva. */
  const doNumero = new Map();
  const caixasDoNumero = (regiao) => {
    if (!doNumero.has(regiao)) {
      const largura = larguraDoNumero(regiao.quantidade);
      doNumero.set(regiao, pontosDe(regiao).map((ponto) => caixaEm(ponto, largura)).filter(Boolean));
    }
    return doNumero.get(regiao);
  };
  const comNumero = (regiao) => {
    for (const caixa of caixasDoNumero(regiao)) if (livre(caixa, regiao)) return ocupar(regiao, caixa, true);
    return false;
  };
  /** O número no lugar do de vizinhas que acham outro lugar para o delas. Nome não sai do lugar. */
  const comNumeroAbrindoEspaco = (regiao) => {
    for (const caixa of caixasDoNumero(regiao)) {
      const empurradas = vizinhasEm(caixa, regiao);
      if (empurradas.some((vizinha) => !postos.get(vizinha).curto)) continue;
      const antes = empurradas.map((vizinha) => [vizinha, postos.get(vizinha)]);
      for (const vizinha of empurradas) postos.delete(vizinha);
      ocupar(regiao, caixa, true);
      if (empurradas.every((vizinha) => comNumero(vizinha))) return true;
      // Alguma vizinha ficaria sem rótulo: tudo volta ao que era, para tentar o próximo lugar.
      for (const vizinha of empurradas) postos.delete(vizinha);
      for (const [vizinha, posto] of antes) postos.set(vizinha, posto);
      postos.delete(regiao);
    }
    return false;
  };
  /** Número para toda região que ainda não tem rótulo. */
  const numerar = () => {
    for (const regiao of ordem) if (!postos.has(regiao)) comNumero(regiao) || comNumeroAbrindoEspaco(regiao);
  };
  /** Quanto vale o arranjo em ensaio. */
  const valor = () => {
    let total = 0;
    for (const regiao of postos.keys()) total += pesoDoRotulo(regiao);
    return total;
  };
  /** O nome onde não encosta em ninguém. */
  const comNome = (regiao) => {
    const largura = larguraDoRotulo(regiao.nome, regiao.quantidade);
    for (const desvio of DESVIOS_DO_NOME) {
      const caixa = caixaEm(regiao, largura, desvio);
      if (caixa && livre(caixa, regiao)) return ocupar(regiao, caixa, false);
    }
    return false;
  };
  const valorMaximo = ordem.reduce((soma, regiao) => soma + pesoDoRotulo(regiao), 0);
  /**
   * O nome de uma região marcada, com os números já postos. Em cada lugar em que ele cabe sem encostar em
   * outro nome, os números em que ele encosta saem e procuram outro lugar; fica o lugar que deixa mais regiões
   * com rótulo (pelo peso de cada uma) e, entre lugares que valem o mesmo, o mais perto do ponto principal.
   * Cada lugar a mais na fila custa 1 ponto: o nome não vai para longe só para salvar o "0" de uma vizinha
   * vazia, que vale 100. O ensaio só para antes do fim se achar um lugar em que nenhuma região fica sem
   * rótulo: parar no primeiro lugar "sem perda" deixava passar arranjos melhores, em que o nome abre espaço
   * para um número que antes não cabia.
   */
  const comNomeDeMarcada = (regiao) => {
    const largura = larguraDoRotulo(regiao.nome, regiao.quantidade);
    const base = postos;
    let melhor = null;
    let tentativa = 0;
    busca: for (const ponto of pontosDe(regiao).slice(0, 1 + RESERVAS_DO_NOME)) {
      for (const sobe of SUBIDAS_DO_NOME) {
        for (const desvio of DESVIOS_DO_NOME) {
          tentativa += 1;
          const caixa = caixaEm(ponto, largura, desvio, sobe);
          if (!caixa) continue;
          const empurradas = vizinhasEm(caixa, regiao);
          if (empurradas.some((vizinha) => !base.get(vizinha).curto)) continue;
          postos = new Map(base);
          for (const vizinha of empurradas) postos.delete(vizinha);
          ocupar(regiao, caixa, false);
          numerar();
          const total = valor();
          const arranjo = postos;
          postos = base;
          if (!melhor || total - tentativa > melhor.nota) melhor = { arranjo, nota: total - tentativa };
          if (total === valorMaximo) break busca;
        }
      }
    }
    if (melhor) postos = melhor.arranjo;
    return Boolean(melhor);
  };
  /**
   * O nome de uma região não marcada onde ele só encosta em rótulos que acham outro lugar: o nome de outra
   * região não marcada desliza, o número vai para um lugar de reserva. Ninguém perde o nome nem o rótulo.
   */
  const comNomeAbrindoEspaco = (regiao) => {
    const largura = larguraDoRotulo(regiao.nome, regiao.quantidade);
    const proprio = postos.get(regiao);
    for (const desvio of DESVIOS_DO_NOME) {
      const caixa = caixaEm(regiao, largura, desvio);
      if (!caixa) continue;
      const empurradas = vizinhasEm(caixa, regiao);
      if (empurradas.some((vizinha) => vizinha.ativa)) continue;
      const antes = empurradas.map((vizinha) => [vizinha, postos.get(vizinha)]);
      for (const vizinha of empurradas) postos.delete(vizinha);
      ocupar(regiao, caixa, false);
      if (antes.every(([vizinha, posto]) => (posto.curto ? comNumero(vizinha) : comNome(vizinha)))) return true;
      for (const vizinha of empurradas) postos.delete(vizinha);
      for (const [vizinha, posto] of antes) postos.set(vizinha, posto);
      if (proprio) postos.set(regiao, proprio);
      else postos.delete(regiao);
    }
    return false;
  };

  numerar();
  for (const regiao of ordem) if (regiao.ativa && !soNumero.includes(regiao.nome)) comNomeDeMarcada(regiao);
  for (const regiao of ordem) if (!regiao.ativa) comNome(regiao);
  for (const regiao of ordem) if (!regiao.ativa && postos.get(regiao)?.curto) comNomeAbrindoEspaco(regiao);

  return ordem
    .filter((regiao) => postos.has(regiao))
    .map((regiao) => {
      const { caixa, curto } = postos.get(regiao);
      return { ...regiao, x: (caixa[0] + caixa[2]) / 2 / escala, y: (caixa[1] + caixa[3]) / 2 / escala, curto };
    });
}
