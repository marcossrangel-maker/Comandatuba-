/**
 * Copiar com aviso. Quando o navegador não deixa copiar, abre a folha "detalhe-copiar" com o texto
 * selecionável, para a pessoa copiar à mão.
 */
import { html, useEffect, useRef } from "../../lib/preact-htm.js";
import { copiarTexto } from "../../nucleo/plataforma.js";
import { Folha } from "../../ui/Folha.js";
import { Botao } from "../../ui/Botao.js";

/** Chame dentro de um clique. */
export async function copiarComAviso(acoes, texto, confirmacao) {
  if (await copiarTexto(texto)) acoes.avisar(confirmacao, { tom: "ok" });
  else acoes.abrirFolha("detalhe-copiar", { texto });
}

export function FolhaCopiar({ dados, aoFechar, inerte }) {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.focus({ preventScroll: true });
    el.select();
  }, []);
  return html`<${Folha} titulo="Copiar" aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-copiar"
    rodape=${html`<${Botao} largo onClick=${aoFechar}>Fechar<//>`}>
    <label class="detalhe-copiar">
      <span>Não foi possível copiar sozinho. Selecione o texto abaixo e copie.</span>
      <textarea ref=${ref} readonly rows="6" value=${dados?.texto ?? ""} />
    </label>
  <//>`;
}
