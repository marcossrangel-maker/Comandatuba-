/**
 * Folha com um texto pronto para selecionar, usada quando o aparelho não deixa copiar sozinho.
 * dados: {titulo, texto}. Cada tela a registra com o seu próprio nome.
 */
import { html, useRef } from "../../lib/preact-htm.js";
import { Botao } from "../../ui/Botao.js";
import { Folha } from "../../ui/Folha.js";
import { usarId } from "../../ui/util.js";

export function FolhaTexto({ dados, aoFechar, inerte }) {
  const area = useRef(null);
  const id = usarId("texto-para-copiar");
  const selecionar = () => {
    area.current?.focus();
    area.current?.select();
  };
  return html`<${Folha} titulo=${dados?.titulo ?? "Copiar"} aoFechar=${aoFechar} inerte=${inerte} cheia idTeste="folha-texto"
    rodape=${html`<${Botao} onClick=${selecionar}>Selecionar tudo<//>`}>
    <div class="ajustes-texto">
      <label for=${id}>Este aparelho não deixou copiar sozinho. Selecione o texto e use Copiar no menu do teclado.</label>
      <textarea id=${id} ref=${area} readonly spellcheck=${false} value=${dados?.texto ?? ""} />
    </div>
  <//>`;
}
