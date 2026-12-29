/** Apoio da seção de due diligence: funções puras, sem DOM. */

const PESO = { critico: 0, atencao: 1, info: 2 };

/**
 * Achados mais graves, do pior para o menos grave. Ponto favorável não é risco e fica de fora.
 * @returns {{principais: object[], outros: number}} `outros`: quantos achados (de qualquer tipo) não aparecem
 */
export function achadosPrincipais(achados, quantos = 3) {
  const validos = (Array.isArray(achados) ? achados : []).filter((a) => a && typeof a.titulo === "string" && a.titulo.trim());
  const riscos = validos
    .map((a, i) => ({ a, i, peso: a.gravidade === "favoravel" ? null : PESO[a.gravidade] ?? 3 }))
    .filter((r) => r.peso !== null)
    .sort((x, y) => x.peso - y.peso || x.i - y.i)
    .slice(0, quantos)
    .map((r) => r.a);
  return { principais: riscos, outros: validos.length - riscos.length };
}

/** Sugestão de tipo pelo nome do arquivo; a pessoa pode trocar. */
export function tipoPeloNome(nome) {
  const texto = String(nome ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
  if (/matricula/.test(texto)) return "matricula";
  if (/edital/.test(texto)) return "edital";
  if (/laudo|avaliacao/.test(texto)) return "laudo";
  if (/ccir/.test(texto)) return "ccir";
  if (/(^|[^a-z])car([^a-z]|$)/.test(texto)) return "car";
  return "outro";
}

/** Só PDF e imagem. Alguns aparelhos não informam o tipo: aí vale a extensão. */
export function anexoAceito({ type, name } = {}) {
  if (type) return type === "application/pdf" || type.startsWith("image/");
  return /\.(pdf|jpe?g|png|webp|heic|heif|tiff?)$/i.test(name ?? "");
}

/**
 * Imóvel para o pedido: o publicado ou, se ele saiu dos dados, o resumo guardado no catálogo ou no pedido.
 * @returns {object | null}
 */
export function imovelDoPedido(id, imovel, ...resumos) {
  if (imovel) return imovel;
  const resumo = resumos.find((r) => r && typeof r === "object" && typeof r.titulo === "string" && r.titulo);
  return id && resumo ? { id, titulo: resumo.titulo, municipio: resumo.municipio ?? "", url: resumo.url ?? "" } : null;
}
