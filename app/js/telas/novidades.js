/** Tela Novidades (em construção). */
import { html } from "../lib/preact-htm.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";

export default function TelaNovidades() {
  return html`<header class="topo-app"><h1 class="titulo-tela">Novidades</h1></header>
    <${EstadoVazio}
      icone="novidades"
      titulo="Em construção"
      texto="Aqui vão aparecer os achados novos e as mudanças de preço e de data."
      acao=${{ rotulo: "Ir para Explorar", href: "#explorar", variante: "secundario" }}
    />`;
}
