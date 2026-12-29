/** Tela de detalhe de um imóvel (em construção): lê o id da rota #imovel-<id> e mostra o título. */
import { html } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { tituloCurto } from "../dominio/formato.js";
import { TopoTela } from "../ui/TopoTela.js";
import { Esqueleto } from "../ui/Esqueleto.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { ErroDosDados } from "../ui/GradeImoveis.js";

export default function TelaDetalhe({ id }) {
  const { dados } = usarEstado();
  const imovel = dados.porId.get(id);

  if (imovel) {
    return html`<${TopoTela} titulo=${tituloCurto(imovel)} />
      <${EstadoVazio} icone="casa-campo" titulo="Em construção" texto=${imovel.titulo} />`;
  }
  if (dados.fase === "carregando") {
    return html`<${TopoTela} titulo="Imóvel" /><${Esqueleto} largura="60%" altura="24px" />`;
  }
  return html`<${TopoTela} titulo="Imóvel" />
    ${dados.fase === "erro"
      ? html`<${ErroDosDados} />`
      : html`<${EstadoVazio}
          icone="busca"
          titulo="Imóvel não encontrado"
          texto="Ele pode ter saído da lista depois da última atualização."
          acao=${{ rotulo: "Ver todos os imóveis", href: "#explorar" }}
          data-teste="nao-encontrado"
        />`}`;
}
