/**
 * Hooks para ler coleções do banco que não fazem parte do estado global (dd_pedidos, dd, relatorios).
 * `buscas`, `catalogo` e `config` já chegam por usarEstado(): não use estes hooks para elas.
 */
import { useEffect, useState } from "../lib/preact-htm.js";
import { colecao } from "./armazenamento.js";
import { usarEstado } from "./estado.js";
import { documentoDoImovel } from "./reunidos.js";

/**
 * Lista viva de uma coleção.
 * @param {string} nome
 * @returns {{lista: object[], sincronizada: boolean}} `sincronizada: false` significa "ainda carregando":
 *   lista vazia nesse estado não prova que não há nada.
 */
export function usarColecao(nome) {
  const [estado, definir] = useState(() => ({ lista: colecao(nome).atual(), sincronizada: colecao(nome).sincronizada() }));
  useEffect(() => {
    const c = colecao(nome);
    definir({ lista: c.atual(), sincronizada: c.sincronizada() });
    return c.assinar((lista, info) => definir({ lista, sincronizada: info ? info.sincronizada !== false : c.sincronizada() }));
  }, [nome]);
  return estado;
}

/**
 * Um documento de uma coleção, pelo id. Em `dd` e `dd_pedidos`, que são por imóvel, também acha o que foi gravado
 * com o id de um anúncio depois reunido a este: para mexer no documento, use `doc.id`.
 * @returns {{doc: object | null, sincronizada: boolean}}
 */
export function usarDocumento(nome, id) {
  const { lista, sincronizada } = usarColecao(nome);
  const { dados } = usarEstado();
  const doc = nome === "dd" || nome === "dd_pedidos" ? documentoDoImovel(lista, id, dados.porId) : (lista.find((d) => d && d.id === id) ?? null);
  return { doc, sincronizada };
}
