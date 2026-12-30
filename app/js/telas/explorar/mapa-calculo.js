/**
 * Contas do mapa da tela Explorar: agrupamento por município, tamanho das bolhas, junção das que se
 * sobrepõem, nomes sem colisão, enquadramento e limites de zoom. Tudo puro e testado em
 * app/tests/unidade/mapa-calculo.test.mjs.
 *
 * Unidades: "u" é a unidade da malha (ref/sp-mapa.json); a escala diz quantos pixels cabem em uma unidade.
 * Uma vista é {cx, cy, escala}: o ponto da malha no centro do quadro e a escala.
 */
import { plural } from "../../dominio/formato.js";

/* ------------------------------------------------------------------ agrupamento por município */

/**
 * Agrupa os imóveis por município, do que tem mais para o que tem menos (empate: o mais perto da capital).
 * Fica em `semMunicipio` o que não tem código IBGE ou tem um código que não está na malha do estado.
 *
 * @param {object[]} imoveis
 * @param {{nomeMunicipio?: (ibge: number) => string | undefined, kmMunicipio?: (ibge: number) => number | undefined,
 *          existe?: (ibge: number) => boolean}} [opcoes]
 * @returns {{grupos: Array<{ibge: number, nome: string, km: number | null, quantidade: number}>, semMunicipio: number}}
 */
export function agruparPorMunicipio(imoveis, { nomeMunicipio, kmMunicipio, existe } = {}) {
  const porIbge = new Map();
  let semMunicipio = 0;
  for (const imovel of imoveis ?? []) {
    if (!temMunicipio(imovel, existe)) {
      semMunicipio += 1;
      continue;
    }
    const grupo = porIbge.get(imovel.ibge);
    if (grupo) {
      grupo.quantidade += 1;
      continue;
    }
    const km = kmMunicipio?.(imovel.ibge) ?? imovel.dist_capital_km;
    porIbge.set(imovel.ibge, {
      ibge: imovel.ibge,
      nome: nomeMunicipio?.(imovel.ibge) || imovel.municipio || `Município ${imovel.ibge}`,
      km: Number.isFinite(km) ? km : null,
      quantidade: 1,
    });
  }
  const grupos = [...porIbge.values()].sort(
    (a, b) => b.quantidade - a.quantidade || (a.km ?? 1e9) - (b.km ?? 1e9) || a.nome.localeCompare(b.nome, "pt-BR"),
  );
  return { grupos, semMunicipio };
}

/** O imóvel tem município reconhecido? `existe` confere o código na malha, quando ela já chegou. */
export function temMunicipio(imovel, existe) {
  return Number.isInteger(imovel?.ibge) && imovel.ibge > 0 && (!existe || existe(imovel.ibge));
}

/* ------------------------------------------------------------------ bolhas */

/** Faixas de quantidade e diâmetro em px. Por faixa, e não proporcional: o número é que informa o valor. */
export const FAIXAS_DE_BOLHA = [
  { ate: 1, diametro: 30 },
  { ate: 4, diametro: 36 },
  { ate: 9, diametro: 42 },
  { ate: 24, diametro: 48 },
  { ate: Infinity, diametro: 56 },
];

/** @returns {{faixa: number, diametro: number}} faixa de 1 a 5 */
export function escalaDaBolha(quantidade) {
  const i = FAIXAS_DE_BOLHA.findIndex((f) => quantidade <= f.ate);
  const indice = i < 0 ? 0 : i;
  return { faixa: indice + 1, diametro: FAIXAS_DE_BOLHA[indice].diametro };
}

/** Distância mínima entre centros: nenhum alvo de toque de 44 px cobre o do vizinho. */
const ALVO = 44;
/** O anel que marca uma bolha de vários municípios aumenta o desenho. */
export const ANEL = 5;

function raioDe(bolha) {
  return escalaDaBolha(bolha.quantidade).diametro / 2 + (bolha.membros.length > 1 ? ANEL : 0);
}

/**
 * Junta as bolhas que ficariam uma sobre a outra nesta escala. Cada junção fica no lugar do município com
 * mais imóveis, então a bolha não muda de lugar ao aproximar.
 *
 * @param {Array<{ibge: number, nome: string, quantidade: number, x: number, y: number}>} pontos em ordem de quantidade
 * @param {number} escala px por unidade
 * @returns {Array<{ibge: number, nome: string, quantidade: number, x: number, y: number, membros: object[]}>}
 */
export function juntarBolhas(pontos, escala) {
  // Coordenadas em px e raio ficam anotados: a conta passa por todos os pares e não pode ser lenta.
  let bolhas = pontos.map((p) => ({ ...p, membros: [p] }));
  const raios = new Map(bolhas.map((b) => [b, raioDe(b)]));
  let mudou = true;
  while (mudou) {
    mudou = false;
    const mantidas = [];
    for (const bolha of bolhas) {
      let perto = null;
      let menor = Infinity;
      const raio = raios.get(bolha) + 2;
      for (const outra of mantidas) {
        const dx = (outra.x - bolha.x) * escala;
        const dy = (outra.y - bolha.y) * escala;
        const d2 = dx * dx + dy * dy;
        if (d2 >= menor) continue;
        const minimo = Math.max(ALVO, raios.get(outra) + raio);
        if (d2 < minimo * minimo) {
          perto = outra;
          menor = d2;
        }
      }
      if (perto) {
        perto.membros.push(...bolha.membros);
        perto.quantidade += bolha.quantidade;
        raios.set(perto, raioDe(perto));
        mudou = true;
      } else {
        mantidas.push(bolha);
      }
    }
    bolhas = mantidas;
  }
  return bolhas;
}

/** Texto embaixo da bolha: o município, ou só a contagem quando ela reúne vários ("47 imóveis"). */
export function nomeDaBolha(bolha) {
  if (bolha.membros.length <= 1) return bolha.nome;
  // Só cidades escolhidas que não têm imóvel nesta busca: "0 imóveis" não diria o que a bolha reúne.
  return bolha.quantidade === 0 ? plural(bolha.membros.length, "cidade", "cidades") : plural(bolha.quantidade, "imóvel", "imóveis");
}

/** Lugar que a bolha representa: "Atibaia" ou "Atibaia e mais 3 municípios". */
export function lugarDaBolha(bolha) {
  const outros = bolha.membros.length - 1;
  return outros > 0 ? `${bolha.nome} e mais ${plural(outros, "município", "municípios")}` : bolha.nome;
}

const ALTURA_NOME = 16;
const larguraDoTexto = (texto) => texto.length * 6.9 + 8;

function seCruzam(a, b) {
  return a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
}

/** Caixa em px do nome, para a bolha de raio `r` com centro em (x, y). O mapa desenha com as mesmas folgas (CSS). */
function caixaDoNome(bolha, lado, x, y) {
  const r = raioDe(bolha);
  const largura = larguraDoTexto(nomeDaBolha(bolha));
  if (lado === "direita") return [x + r + 1, y - ALTURA_NOME / 2, x + r + 1 + largura, y + ALTURA_NOME / 2];
  if (lado === "esquerda") return [x - r - 1 - largura, y - ALTURA_NOME / 2, x - r - 1, y + ALTURA_NOME / 2];
  const topo = lado === "cima" ? y - r - 1 - ALTURA_NOME : y + r + 1;
  return [x - largura / 2, topo, x + largura / 2, topo + ALTURA_NOME];
}

/** Onde o nome tenta caber quando não há lugar embaixo da bolha. */
const OUTROS_LADOS = ["cima", "direita", "esquerda"];

/**
 * Quais bolhas podem mostrar o nome sem cobrir outra bolha nem outro nome, e de que lado. As de maior quantidade
 * escolhem primeiro. O lugar é embaixo; o município que não couber ali tenta, depois de todos, os outros lados. A
 * bolha de vários municípios não tenta: o texto dela só repete a contagem e, ao lado, pareceria da bolha vizinha.
 * A resposta vale para esta escala e para as pouco maiores.
 *
 * @param {ReturnType<typeof juntarBolhas>} bolhas
 * @param {number} escala
 * @param {number[][]} [reservas] caixas [x0, y0, x1, y1] em px já ocupadas (mesma origem da malha)
 * @returns {Map<number, "baixo"|"cima"|"direita"|"esquerda">} por código IBGE; quem não está nele fica sem nome
 */
export function nomesSemColisao(bolhas, escala, reservas = []) {
  const ocupadas = [...reservas];
  for (const b of bolhas) {
    const r = raioDe(b);
    ocupadas.push([b.x * escala - r, b.y * escala - r, b.x * escala + r, b.y * escala + r]);
  }
  const mostrados = new Map();
  const tentar = (b, lado) => {
    const caixa = caixaDoNome(b, lado, b.x * escala, b.y * escala);
    if (ocupadas.some((o) => seCruzam(o, caixa))) return false;
    ocupadas.push(caixa);
    mostrados.set(b.ibge, lado);
    return true;
  };
  const semLugar = bolhas.filter((b) => !tentar(b, "baixo"));
  for (const b of semLugar) if (b.membros.length === 1) OUTROS_LADOS.some((lado) => tentar(b, lado));
  return mostrados;
}

/**
 * Nomes que a borda do quadro cortaria: quantos px andar para dentro, ou null quando não há como sem passar
 * por cima de outra bolha ou quando mais da metade da bolha já está fora (aí o nome não aparece). O nome ao lado
 * da bolha não anda e o de cima não desce: cortados pela borda, não aparecem.
 *
 * @param {ReturnType<typeof juntarBolhas>} bolhas
 * @param {Map<number, string>} nomes de nomesSemColisao
 * @param {{cx: number, cy: number, escala: number}} vista
 * @param {{largura: number, altura: number}} quadro
 * @returns {Record<number, number | null>} só os que mudam, por código IBGE
 */
export function desviosDosNomes(bolhas, nomes, vista, quadro) {
  const naTela = bolhas.map((b) => ({
    b,
    r: raioDe(b),
    x: (b.x - vista.cx) * vista.escala + quadro.largura / 2,
    y: (b.y - vista.cy) * vista.escala + quadro.altura / 2,
  }));
  const desvios = {};
  for (const { b, r, x, y } of naTela) {
    if (!nomes.has(b.ibge)) continue;
    const lado = nomes.get(b.ibge);
    const [x0, topo, x1, base] = caixaDoNome(b, lado, x, y);
    // Inteiro fora do quadro: nada a fazer, e ele já estará no lugar se o mapa for arrastado.
    if (x1 < 0 || x0 > quadro.largura || y + r < 0 || y - r > quadro.altura) continue;
    if (lado === "cima" && topo < 2) {
      desvios[b.ibge] = null;
      continue;
    }
    const dx = Math.round(Math.max(0, 6 - x0) - Math.max(0, x1 - (quadro.largura - 6)));
    if (!dx) continue;
    if (lado === "direita" || lado === "esquerda") {
      desvios[b.ibge] = null;
      continue;
    }
    const foraDaMetade = x < 0 || x > quadro.largura;
    const caixa = [x0 + dx, topo, x1 + dx, base];
    const cobre = naTela.some((o) => o.b !== b && seCruzam([o.x - o.r, o.y - o.r, o.x + o.r, o.y + o.r], caixa));
    desvios[b.ibge] = cobre || foraDaMetade ? null : dx;
  }
  return desvios;
}

/** Caixas em px, a partir do canto do quadro, dos nomes que estão à mostra: outros rótulos não passam por cima. */
export function caixasDosNomes(bolhas, nomes, desvios, vista, quadro) {
  const caixas = [];
  for (const b of bolhas) {
    if (!nomes.has(b.ibge) || desvios[b.ibge] === null) continue;
    const x = (b.x - vista.cx) * vista.escala + quadro.largura / 2 + (desvios[b.ibge] ?? 0);
    const y = (b.y - vista.cy) * vista.escala + quadro.altura / 2;
    caixas.push(caixaDoNome(b, nomes.get(b.ibge), x, y));
  }
  return caixas;
}

/**
 * Caixa em px do marcador da capital com o nome embaixo, ou null se alguma bolha passar por cima dele.
 * @returns {number[] | null} mesma origem da malha
 */
export function caixaDaCapital(capital, bolhas, escala) {
  const x = capital.x * escala;
  const y = capital.y * escala;
  const caixa = [x - 36, y - 6, x + 36, y + 24];
  for (const b of bolhas) {
    const r = raioDe(b);
    if (seCruzam([b.x * escala - r, b.y * escala - r, b.x * escala + r, b.y * escala + r], caixa)) return null;
  }
  return caixa;
}

/* ------------------------------------------------------------------ zoom e enquadramento */

/** Aproximação máxima: 16 px por unidade (cerca de 20 km na largura de um celular). */
export const ESCALA_MAXIMA = 16;
/** Ao enquadrar poucos municípios, não aproxima mais que isto: o entorno dá a referência. */
export const ESCALA_DE_ENQUADRE = 3.2;

/** Níveis de quarto de oitava: as bolhas só são recalculadas quando a escala muda de nível. */
export function nivelDaEscala(escala) {
  return Math.floor(Math.log2(escala) * 4 + 1e-6);
}

/** Menor escala do nível. */
export function escalaDoNivel(nivel) {
  return 2 ** (nivel / 4);
}

/** Menor escala permitida: a que mostra o estado inteiro. */
export function escalaMinima(mapa, quadro, folga = 14) {
  const util = (lado) => Math.max(40, lado - 2 * folga);
  return Math.min(util(quadro.largura) / mapa.largura, util(quadro.altura) / mapa.altura);
}

export function limitarEscala(escala, minima, maxima = ESCALA_MAXIMA) {
  if (!Number.isFinite(escala)) return minima;
  return Math.min(Math.max(escala, minima), Math.max(minima, maxima));
}

/** Quanto do quadro pode ficar vazio depois da borda do estado. */
const SOBRA = 0.3;

/** Limites do centro em um eixo; iguais quando não há o que arrastar. */
function limitesDoEixo(tamanho, visivel) {
  if (visivel >= tamanho) return [tamanho / 2, tamanho / 2];
  const minimo = visivel / 2 - visivel * SOBRA;
  return [minimo, tamanho - minimo];
}

const entre = (v, [a, b]) => Math.min(Math.max(v, a), b);

/** Prende a vista aos limites de zoom e às bordas do estado. */
export function limitarVista(vista, mapa, quadro) {
  const escala = limitarEscala(vista.escala, escalaMinima(mapa, quadro));
  return {
    escala,
    cx: entre(vista.cx, limitesDoEixo(mapa.largura, quadro.largura / escala)),
    cy: entre(vista.cy, limitesDoEixo(mapa.altura, quadro.altura / escala)),
  };
}

/** A malha cabe inteira na vertical? Então o gesto vertical pode rolar a página. */
export function cabeNaVertical(escala, mapa, quadro) {
  return quadro.altura / escala >= mapa.altura;
}

/**
 * Vista que mostra todos os pontos, com margem em px para as bolhas caberem inteiras.
 * @param {Array<{x: number, y: number}>} pontos
 */
export function enquadrar(pontos, mapa, quadro, { margem = 40, maxima = ESCALA_DE_ENQUADRE } = {}) {
  if (!pontos.length) return limitarVista({ cx: mapa.largura / 2, cy: mapa.altura / 2, escala: 0 }, mapa, quadro);
  const xs = pontos.map((p) => p.x);
  const ys = pontos.map((p) => p.y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const util = (lado) => Math.max(40, lado - 2 * margem);
  const escala = Math.min(maxima, util(quadro.largura) / Math.max(x1 - x0, 1e-3), util(quadro.altura) / Math.max(y1 - y0, 1e-3));
  return limitarVista({ cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, escala }, mapa, quadro);
}

/**
 * Vista automática sem bolha debaixo dos botões de zoom (canto superior direito do quadro), onde ela não dá
 * para ler nem tocar. Se a primeira conta cobre alguma, o enquadramento é refeito na faixa à esquerda dos
 * botões e, se a bolha ainda encostar neles, em uma faixa meia bolha mais estreita; se nem assim (estado
 * inteiro à vista, sem para onde ir), fica a primeira.
 * @param {(quadro: {largura: number, altura: number}) => {cx: number, cy: number, escala: number}} enquadrarEm
 * @param {Array<{x: number, y: number}>} pontos bolhas, em unidades da malha
 * @param {{largura: number, altura: number}} controles canto tomado pelos botões, em px
 * @param {number} [raio] meia largura de uma bolha, em px
 */
export function vistaSemBolhaCoberta(enquadrarEm, pontos, mapa, quadro, controles, raio = 26) {
  const vista = enquadrarEm(quadro);
  const coberta = (v) =>
    pontos.some((p) => {
      const x = (p.x - v.cx) * v.escala + quadro.largura / 2;
      const y = (p.y - v.cy) * v.escala + quadro.altura / 2;
      return x > quadro.largura - controles.largura - raio && x < quadro.largura + raio && y > -raio && y < controles.altura + raio;
    });
  if (!coberta(vista)) return vista;
  for (const faixa of [controles.largura, controles.largura + raio]) {
    if (quadro.largura - faixa < 160) break;
    const estreita = enquadrarEm({ largura: quadro.largura - faixa, altura: quadro.altura });
    const deslocada = limitarVista({ ...estreita, cx: estreita.cx + faixa / 2 / estreita.escala }, mapa, quadro);
    if (!coberta(deslocada)) return deslocada;
  }
  return vista;
}

/**
 * Muda a escala mantendo parado o ponto do quadro (px, py), medido do canto superior esquerdo.
 */
export function aproximarEm(vista, fator, px, py, mapa, quadro) {
  const escala = limitarEscala(vista.escala * fator, escalaMinima(mapa, quadro));
  const dx = px - quadro.largura / 2;
  const dy = py - quadro.altura / 2;
  return limitarVista(
    { escala, cx: vista.cx + dx / vista.escala - dx / escala, cy: vista.cy + dy / vista.escala - dy / escala },
    mapa,
    quadro,
  );
}

/**
 * Vista para onde ir ao tocar em uma bolha de vários municípios: sempre aproxima, mas só o bastante para
 * separá-los, para não perder o entorno de referência.
 */
export function vistaDoAgrupamento(bolha, vista, mapa, quadro) {
  const alvo = enquadrar(bolha.membros, mapa, quadro, { margem: 64, maxima: ESCALA_MAXIMA });
  let menor = Infinity;
  for (const [i, a] of bolha.membros.entries()) {
    for (const b of bolha.membros.slice(0, i)) menor = Math.min(menor, Math.hypot(a.x - b.x, a.y - b.y));
  }
  const queSepara = (raioDe(bolha) * 2 + 4) / Math.max(menor, 1e-3);
  const desejada = Math.max(Math.min(alvo.escala, queSepara), vista.escala * 1.6);
  const escala = limitarEscala(desejada, escalaMinima(mapa, quadro));
  return limitarVista({ ...alvo, escala }, mapa, quadro);
}

/* ------------------------------------------------------------------ círculos de distância */

export const RAIOS_KM = [100, 150, 200];

/** Ângulos em ordem de preferência: o interior, a noroeste da capital, vem antes. */
const ANGULOS = [225, 210, 240, 195, 255, 180, 270, 165, 285, 150, 300, 135, 315, 120, 330, 105, 345, 90, 0, 75, 15, 60, 30, 45];

/**
 * Onde escrever a distância de cada círculo: um ponto do arco à vista, longe das bolhas, dos botões e dos
 * outros rótulos. Círculo sem lugar livre fica sem rótulo.
 *
 * @param {{x: number, y: number}} capital
 * @param {number} kmPorUnidade
 * @param {Array<{x: number, y: number}>} bolhas
 * @param {{cx: number, cy: number, escala: number}} vista
 * @param {{largura: number, altura: number}} quadro
 * @param {number[][]} [ocupadas] caixas do quadro em px que não podem ser cobertas
 * @returns {Array<{km: number, x: number, y: number}>} posição em unidades da malha
 */
export function rotulosDosCirculos(capital, kmPorUnidade, bolhas, vista, quadro, ocupadas = []) {
  const naTela = (p) => ({
    x: (p.x - vista.cx) * vista.escala + quadro.largura / 2,
    y: (p.y - vista.cy) * vista.escala + quadro.altura / 2,
  });
  const obstaculos = bolhas.map(naTela);
  const caixas = [...ocupadas];
  const rotulos = [];
  // Primeiro longe das bolhas e dos nomes embaixo delas; se não houver lugar, basta não cobrir bolha nem nome.
  const longe = (p, dx, acima, abaixo) =>
    obstaculos.every((o) => Math.abs(o.x - p.x) >= dx || o.y - p.y >= acima || p.y - o.y >= abaixo);
  const procurar = (km, livre) => {
    const raio = km / kmPorUnidade;
    for (const graus of ANGULOS) {
      const a = (graus * Math.PI) / 180;
      const ponto = { x: capital.x + raio * Math.cos(a), y: capital.y + raio * Math.sin(a) };
      const p = naTela(ponto);
      const caixa = [p.x - 27, p.y - 10, p.x + 27, p.y + 10];
      if (caixa[0] < 6 || caixa[1] < 6 || caixa[2] > quadro.largura - 6 || caixa[3] > quadro.altura - 6) continue;
      if (caixas.some((c) => seCruzam(c, caixa)) || !livre(p)) continue;
      caixas.push([caixa[0] - 14, caixa[1] - 2, caixa[2] + 14, caixa[3] + 2]);
      return { km, ...ponto };
    }
    return null;
  };
  for (const km of RAIOS_KM) {
    const rotulo = procurar(km, (p) => longe(p, 72, 42, 58)) ?? procurar(km, (p) => longe(p, 54, 38, 38));
    if (rotulo) rotulos.push(rotulo);
  }
  return rotulos;
}
