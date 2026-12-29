/** Tela de due diligence de um imóvel (em construção): lê o id da rota #dd-<id> e mostra o título. */
import { html } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { tituloCurto } from "../dominio/formato.js";
import { TopoTela } from "../ui/TopoTela.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";

export default function TelaDd({ id }) {
  const { dados, catalogo } = usarEstado();
  const imovel = dados.porId.get(id);
  // O imóvel pode ter saído dos dados: o resumo guardado no catálogo ainda dá o nome.
  const nome = imovel ? tituloCurto(imovel) : catalogo.get(id)?.resumo?.titulo;
  return html`<${TopoTela} titulo="Due diligence" voltarPara=${`imovel-${id}`} />
    <${EstadoVazio} icone="escudo" titulo="Em construção" texto=${nome || (dados.fase === "carregando" ? "Carregando..." : "Imóvel não encontrado.")} />`;
}
