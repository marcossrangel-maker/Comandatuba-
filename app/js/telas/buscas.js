/** Tela Buscas salvas (em construção). */
import { html } from "../lib/preact-htm.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { TopoTela } from "../ui/TopoTela.js";

export default function TelaBuscas() {
  return html`<${TopoTela} titulo="Buscas salvas" voltarPara="ajustes" />
    <${EstadoVazio}
      icone="marcador"
      titulo="Em construção"
      texto="Aqui você vai rever, editar e apagar as buscas salvas."
      acao=${{ rotulo: "Ir para Explorar", href: "#explorar", variante: "secundario" }}
    />`;
}
