/**
 * Apoio para os componentes: memorização de componentes e identificadores estáveis.
 */
import { Component, h, useRef } from "../lib/preact-htm.js";

/**
 * Evita redesenhar um componente quando nenhuma propriedade mudou (comparação rasa).
 * @template P
 * @param {(props: P) => any} Componente
 * @returns {(props: P) => any}
 */
export function memo(Componente) {
  class Memorizado extends Component {
    shouldComponentUpdate(proximas) {
      const atuais = this.props;
      for (const chave in proximas) if (proximas[chave] !== atuais[chave]) return true;
      for (const chave in atuais) if (!(chave in proximas)) return true;
      return false;
    }

    render() {
      return h(Componente, this.props);
    }
  }
  Memorizado.displayName = `Memorizado(${Componente.name || "Componente"})`;
  return Memorizado;
}

let contador = 0;

/**
 * Identificador estável durante a vida do componente, para ligar rótulo e campo.
 * @param {string} [prefixo]
 * @param {string} [fixo] se informado, é usado como está
 * @returns {string}
 */
export function usarId(prefixo = "id", fixo) {
  const ref = useRef(null);
  if (ref.current === null) ref.current = `${prefixo}-${++contador}`;
  return fixo || ref.current;
}

/** Junta nomes de classe, ignorando vazios. */
export function classes(...partes) {
  return partes.filter(Boolean).join(" ");
}
