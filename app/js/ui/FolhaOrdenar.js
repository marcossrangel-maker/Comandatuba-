/** Folha com as ordenações do contrato de dados. Escolher aplica na hora e fecha. */
import { html, useRef } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { ORDENACOES } from "../dominio/formato.js";
import { Folha } from "./Folha.js";
import { Icone } from "./icones.js";

export function FolhaOrdenar({ aoFechar, inerte }) {
  const { ordenacao, acoes } = usarEstado();
  const grupo = useRef(null);

  const aoTeclar = (evento) => {
    const passo = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[evento.key];
    if (!passo) return;
    evento.preventDefault();
    const opcoes = [...grupo.current.querySelectorAll('[role="radio"]')];
    opcoes[(opcoes.indexOf(document.activeElement) + passo + opcoes.length) % opcoes.length]?.focus();
  };

  return html`<${Folha} titulo="Ordenar por" aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-ordenar">
    <div class="ordenar" role="radiogroup" aria-label="Ordenar por" ref=${grupo} onKeyDown=${aoTeclar}>
      ${ORDENACOES.map(
        (opcao) => html`<button
          type="button"
          key=${opcao.id}
          class="ordenar-opcao"
          role="radio"
          aria-checked=${opcao.id === ordenacao ? "true" : "false"}
          data-teste=${`ordem-${opcao.id}`}
          onClick=${() => {
            if (opcao.id !== ordenacao) acoes.definirOrdenacao(opcao.id);
            aoFechar();
          }}
        >
          <span>${opcao.rotulo}</span>
          <${Icone} nome="check" tamanho=${22} />
        </button>`,
      )}
    </div>
  <//>`;
}
