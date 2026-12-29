/** Tela Catálogo (em construção). */
import { html } from "../lib/preact-htm.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";

export default function TelaCatalogo() {
  return html`<header class="topo-app"><h1 class="titulo-tela">Catálogo</h1></header>
    <${EstadoVazio}
      icone="catalogo"
      titulo="Em construção"
      texto="Aqui vão ficar os imóveis que você acompanha."
      acao=${{ rotulo: "Ir para Explorar", href: "#explorar", variante: "secundario" }}
    />`;
}
