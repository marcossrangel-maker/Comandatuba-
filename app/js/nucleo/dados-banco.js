/**
 * Coleta guardada no banco do artefato (coleção "dados"), como tools/plano_banco.py a grava:
 *
 *   dados/meta          {versao, partes, total, gravado_em, meta}
 *   dados/imoveis-NNN   {versao, parte, partes, imoveis: [...]}
 *   dados/mudancas      {versao, mudancas: [...]}
 *   dados/feed          {versao, feed}            (para o widget; o app não usa)
 *   dados/capas         {folhas: {id: {asset, colunas, linhas, largura, altura, total}}, capas: {imovelId: [folha, posição]}}
 *
 * Os anúncios são de terceiros: nunca vão como arquivos da página, só como documentos do banco privado.
 * As capas ficam em folhas (mosaicos) enviadas como arquivos do artefato; cada imóvel aponta para uma peça.
 *
 * As funções puras deste módulo não tocam no banco e têm teste de unidade.
 */

export const COLECAO_DADOS = "dados";
const RE_ASSET = /^[A-Za-z0-9_-]{8,128}$/;
const RE_PARTE = /^imoveis-(\d{3})$/;

function objeto(v) {
  return v !== null && typeof v === "object" && !Array.isArray(v) ? v : null;
}

function inteiroPositivo(v, maximo) {
  return Number.isInteger(v) && v > 0 && v <= maximo ? v : null;
}

/**
 * Junta os documentos da coleção em uma coleta coerente.
 * Só devolve dados quando todas as partes existem e são da mesma versão de dados/meta: durante uma
 * gravação em andamento o resultado é "incompleto" e o app deve manter o que já mostrava.
 *
 * @param {Map<string, object> | Record<string, object>} documentos id do documento -> conteúdo
 * @returns {{situacao: "ok", versao: string, gravadoEm: string | null, imoveis: object[], meta: object | null,
 *            mudancas: object[], capas: {folhas: object, capas: object}}
 *          | {situacao: "vazio" | "incompleto", motivo: string}}
 */
export function montarColeta(documentos) {
  const pegar = (id) => objeto(documentos instanceof Map ? documentos.get(id) : documentos ? documentos[id] : null);
  const cabeca = pegar("meta");
  if (!cabeca) return { situacao: "vazio", motivo: "O banco ainda não tem coleta gravada." };
  const versao = typeof cabeca.versao === "string" ? cabeca.versao : "";
  const partes = inteiroPositivo(cabeca.partes, 400);
  if (!versao || !partes) return { situacao: "incompleto", motivo: "O registro da coleta no banco está sem versão." };

  const imoveis = [];
  for (let n = 0; n < partes; n++) {
    const parte = pegar(`imoveis-${String(n).padStart(3, "0")}`);
    if (!parte || parte.versao !== versao || !Array.isArray(parte.imoveis)) {
      return { situacao: "incompleto", motivo: "A coleta está sendo gravada no banco." };
    }
    for (const imovel of parte.imoveis) imoveis.push(imovel);
  }
  if (Number.isInteger(cabeca.total) && cabeca.total !== imoveis.length) {
    return { situacao: "incompleto", motivo: "A coleta no banco está incompleta." };
  }
  const mudancas = pegar("mudancas");
  return {
    situacao: "ok",
    versao,
    gravadoEm: typeof cabeca.gravado_em === "string" ? cabeca.gravado_em : null,
    imoveis,
    meta: objeto(cabeca.meta),
    // o histórico pode ser de uma gravação anterior por alguns segundos: melhor que nada
    mudancas: mudancas && Array.isArray(mudancas.mudancas) ? mudancas.mudancas : [],
    capas: normalizarCapas(pegar("capas")),
  };
}

/** Ids de documento que fazem parte de uma coleta com `partes` partes (para conferir o que chegou). */
export function idsDaColeta(partes) {
  const ids = ["meta", "mudancas", "capas"];
  for (let n = 0; n < partes; n++) ids.push(`imoveis-${String(n).padStart(3, "0")}`);
  return ids;
}

/** true quando o id é de um documento de imóveis (imoveis-000, imoveis-001...). */
export function ehParteDeImoveis(id) {
  return typeof id === "string" && RE_PARTE.test(id);
}

/**
 * Valida o mapa de capas: só entram folhas com arquivo de id bem formado e grade plausível, e capas que
 * apontam para uma peça existente.
 * @param {unknown} bruto conteúdo de dados/capas
 * @returns {{folhas: Record<string, {asset: string, colunas: number, linhas: number, largura: number, altura: number}>,
 *            capas: Record<string, [string, number]>}}
 */
export function normalizarCapas(bruto) {
  const resultado = { folhas: {}, capas: {} };
  const dados = objeto(bruto);
  if (!dados) return resultado;
  for (const [id, valor] of Object.entries(objeto(dados.folhas) ?? {})) {
    const folha = objeto(valor);
    if (!folha || typeof folha.asset !== "string" || !RE_ASSET.test(folha.asset)) continue;
    const colunas = inteiroPositivo(folha.colunas, 40);
    const linhas = inteiroPositivo(folha.linhas, 40);
    if (!colunas || !linhas) continue;
    resultado.folhas[id] = {
      asset: folha.asset,
      colunas,
      linhas,
      largura: inteiroPositivo(folha.largura, 4000) ?? 336,
      altura: inteiroPositivo(folha.altura, 4000) ?? 224,
    };
  }
  for (const [imovelId, valor] of Object.entries(objeto(dados.capas) ?? {})) {
    if (!Array.isArray(valor) || valor.length !== 2) continue;
    const [folhaId, posicao] = valor;
    const folha = resultado.folhas[folhaId];
    if (!folha || !Number.isInteger(posicao) || posicao < 0 || posicao >= folha.colunas * folha.linhas) continue;
    resultado.capas[imovelId] = [folhaId, posicao];
  }
  return resultado;
}

/**
 * Onde está a capa de um imóvel.
 * @param {{folhas: object, capas: object} | null | undefined} capas resultado de normalizarCapas
 * @param {string} imovelId
 * @returns {{url: string, colunas: number, linhas: number, coluna: number, linha: number, largura: number, altura: number} | null}
 */
export function capaDoImovel(capas, imovelId) {
  const par = capas && capas.capas ? capas.capas[imovelId] : null;
  if (!par) return null;
  const folha = capas.folhas[par[0]];
  if (!folha) return null;
  return {
    url: `/_blob/${folha.asset}`,
    colunas: folha.colunas,
    linhas: folha.linhas,
    coluna: par[1] % folha.colunas,
    linha: Math.floor(par[1] / folha.colunas),
    largura: folha.largura,
    altura: folha.altura,
  };
}

/**
 * Estilo para mostrar uma peça da folha como fundo de um elemento que tem a proporção da peça.
 * @param {ReturnType<typeof capaDoImovel>} capa
 * @returns {Record<string, string> | null}
 */
export function estiloDaCapa(capa) {
  if (!capa) return null;
  const pct = (indice, total) => (total > 1 ? `${((indice / (total - 1)) * 100).toFixed(4)}%` : "0%");
  return {
    backgroundImage: `url("${capa.url}")`,
    backgroundSize: `${capa.colunas * 100}% ${capa.linhas * 100}%`,
    backgroundPosition: `${pct(capa.coluna, capa.colunas)} ${pct(capa.linha, capa.linhas)}`,
    backgroundRepeat: "no-repeat",
  };
}

/**
 * Lê a coleção "dados" inteira uma vez, com limite de tempo.
 * @param {{collection: (nome: string) => {get: () => Promise<{docs: {id: string, data: () => object}[], metadata?: {fromCache?: boolean}}>}}} db
 * @param {{limiteMs?: number}} [opcoes]
 * @returns {Promise<{documentos: Map<string, object>, doCache: boolean}>} rejeita com Error("tempo") se estourar o limite
 */
export function lerColecaoDeDados(db, opcoes = {}) {
  const limiteMs = opcoes.limiteMs ?? 12000;
  return new Promise((resolver, rejeitar) => {
    const relogio = setTimeout(() => rejeitar(new Error("tempo")), limiteMs);
    db.collection(COLECAO_DADOS)
      .get()
      .then((resultado) => {
        clearTimeout(relogio);
        const documentos = new Map();
        for (const doc of resultado.docs || []) documentos.set(doc.id, doc.data());
        resolver({ documentos, doCache: Boolean(resultado.metadata && resultado.metadata.fromCache) });
      })
      .catch((erro) => {
        clearTimeout(relogio);
        rejeitar(erro instanceof Error ? erro : new Error(String((erro && erro.message) || erro)));
      });
  });
}
