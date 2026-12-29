/**
 * Copiar com aviso. Quando o aparelho não deixa copiar, abre a folha "copiar" (registrada por
 * telas/detalhe.js) com o texto selecionado, para a pessoa copiar à mão.
 */
import { html, useEffect, useRef } from "../lib/preact-htm.js";
import { copiarTexto } from "../nucleo/plataforma.js";
import { Botao } from "./Botao.js";
import { Folha } from "./Folha.js";
import { usarId } from "./util.js";

/**
 * Chame dentro de um clique.
 * @param {object} acoes ações de usarEstado()
 * @param {string} texto
 * @param {string} confirmacao aviso mostrado quando copiou
 * @param {string} [titulo] título da folha alternativa
 */
export async function copiarComAviso(acoes, texto, confirmacao, titulo = "Copiar") {
  if (await copiarTexto(texto)) acoes.avisar(confirmacao, { tom: "ok" });
  else acoes.abrirFolha("copiar", { titulo, texto });
}

/** dados: {titulo, texto} */
export function FolhaCopiar({ dados, aoFechar, inerte }) {
  const area = useRef(null);
  const id = usarId("texto-para-copiar");
  const texto = dados?.texto ?? "";
  const selecionar = () => {
    area.current?.focus({ preventScroll: true });
    area.current?.select();
  };
  useEffect(selecionar, []);
  return html`<${Folha} titulo=${dados?.titulo ?? "Copiar"} aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-copiar"
    rodape=${html`<${Botao} variante="secundario" onClick=${selecionar}>Selecionar tudo<//><${Botao} onClick=${aoFechar}>Pronto<//>`}>
    <div class="campo">
      <label for=${id}>Este aparelho não deixou copiar sozinho. O texto abaixo está selecionado: use Copiar no menu do aparelho.</label>
      <textarea id=${id} class="campo-area" ref=${area} readonly spellcheck=${false} rows=${texto.length > 300 ? 12 : 4} value=${texto} />
    </div>
  <//>`;
}
