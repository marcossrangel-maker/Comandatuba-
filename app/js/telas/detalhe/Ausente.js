/** Imóvel fora dos dados: mostra o resumo guardado no catálogo, se houver, e os caminhos de volta. */
import { html } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { area, dataCurta, moeda, nomeDoLimite, rotuloDaData, rotuloEtapa } from "../../dominio/formato.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { Botao } from "../../ui/Botao.js";
import { EstadoVazio } from "../../ui/EstadoVazio.js";
import { ErroDosDados } from "../../ui/GradeImoveis.js";
import { Historico } from "./Documentos.js";
import { Secao } from "./Secao.js";

function ResumoGuardado({ item }) {
  const { acoes } = usarEstado();
  const r = item.resumo ?? {};
  const linhas = [
    ["Município", r.municipio],
    ["Área", area(r.area_ha)],
    [r.modalidade === "venda_direta" ? "Preço de venda" : "Lance mínimo", moeda(r.lance_min)],
    [rotuloDaData(r), dataCurta(r.proxima_data, { comAno: true })],
    [`Seu ${nomeDoLimite(r).nome}`, moeda(item.lance_max)],
  ].filter(([, valor]) => valor);
  const site = atributosLinkExterno(r.url);
  return html`<${Secao} titulo=${r.titulo || "Imóvel do seu catálogo"} nome="resumo-guardado">
    <p class="texto-apoio">Dados de quando você passou a acompanhar. Podem estar desatualizados.</p>
    <dl class="detalhe-linhas">
      ${linhas.map(([rotulo, valor]) => html`<div class="detalhe-linha" key=${rotulo}><dt>${rotulo}</dt><dd>${valor}</dd></div>`)}
    </dl>
    <div class="detalhe-acoes detalhe-acoes-coluna">
      ${site ? html`<${Botao} largo icone="link-externo" ...${site}>Ver o anúncio original<//>` : null}
      <${Botao} largo variante="secundario" onClick=${() => acoes.abrirFolha("etapa", { id: item.id })} data-teste="etapa-atual">
        Etapa: ${rotuloEtapa(item.etapa)}
      <//>
      <${Botao} largo variante="fantasma" href=${hrefDe("catalogo")}>Voltar ao catálogo<//>
    </div>
  <//>`;
}

/** @param {{id: string}} props */
export function Ausente({ id }) {
  const { dados, catalogo } = usarEstado();
  const item = catalogo.get(id);
  const erro = dados.fase === "erro";
  return html`<div class="detalhe-estreita">
    ${erro
      ? html`<${ErroDosDados} />`
      : html`<${EstadoVazio}
          icone="busca"
          titulo="Imóvel não encontrado"
          texto=${item ? "Ele saiu da lista, mas o resumo abaixo ficou no seu catálogo." : "Ele pode ter saído da lista depois da última atualização."}
          acao=${item ? undefined : { rotulo: "Ver todos os imóveis", href: hrefDe("explorar") }}
          data-teste="nao-encontrado"
        />`}
    ${item ? html`<${ResumoGuardado} item=${item} />` : null}
    ${erro ? null : html`<${Historico} id=${id} />`}
  </div>`;
}
