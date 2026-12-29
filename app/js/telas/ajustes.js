/** Tela Ajustes (em construção). */
import { html } from "../lib/preact-htm.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";

export default function TelaAjustes() {
  return html`<header class="topo-app"><h1 class="titulo-tela">Ajustes</h1></header>
    <${EstadoVazio}
      icone="ajustes"
      titulo="Em construção"
      texto="Aqui vão ficar o tema, as buscas salvas e o seu perfil."
      acao=${{ rotulo: "Ir para Explorar", href: "#explorar", variante: "secundario" }}
    />`;
}
