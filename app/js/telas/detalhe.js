/**
 * Tela de detalhe de um imóvel (rota #imovel-<id>): fotos ou mapa, fatos, leilão, nota, pontos de atenção,
 * custos, pedido de análise, documentos, descrição e histórico, com a barra de lance sempre à vista. Para imóvel do
 * catálogo, "Meu acompanhamento" vem logo abaixo do título ou, em tela larga, na coluna da direita.
 * Cada seção fica em telas/detalhe/; os cálculos e textos puros, em telas/detalhe/calculos.js.
 */
import { html, useRef, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { usarDocumento } from "../nucleo/colecoes.js";
import { usarRegras } from "../nucleo/regras.js";
import { urlSegura } from "../nucleo/plataforma.js";
import { comProcessoInformado, prazoDe, situacao } from "../dominio/imovel.js";
import { distancia, tituloCurto } from "../dominio/formato.js";
import { TopoTela } from "../ui/TopoTela.js";
import { BotaoIcone } from "../ui/Botao.js";
import { copiarComAviso, FolhaCopiar } from "../ui/Copiar.js";
import { Esqueleto } from "../ui/Esqueleto.js";
import { Icone } from "../ui/icones.js";
import { AvisoCatalogo, FolhaRegra } from "../ui/Referencias.js";
import { Selo } from "../ui/Selo.js";
import { classes } from "../ui/util.js";
import { lugarDe, ruralAConfirmar } from "./detalhe/calculos.js";
import { Heroi } from "./detalhe/Heroi.js";
import { Fatos } from "./detalhe/Fatos.js";
import { Leilao } from "./detalhe/Leilao.js";
import { OutraData } from "./detalhe/OutraData.js";
import { Nota, PontosDeAtencao, ResumoDosPontos } from "./detalhe/Avaliacao.js";
import { SecaoCustos } from "./detalhe/custos.js";
import { alternarAcompanhamento } from "./detalhe/custos-guardados.js";
import { SecaoDd } from "./detalhe/dd.js";
import { FolhaPedirDd } from "./detalhe/FolhaPedirDd.js";
import { Descricao, Documentos, Historico, OutrasFontes } from "./detalhe/Documentos.js";
import { Barra, FolhaEtapa } from "./detalhe/Acompanhar.js";
import { Painel } from "./detalhe/Painel.js";
import { COLUNA_AO_LADO, usarMidia } from "./detalhe/usarMidia.js";
import { Ausente } from "./detalhe/Ausente.js";

/** regra, pedir-dd e copiar também são abertas por outras telas. */
export const folhas = { regra: FolhaRegra, etapa: FolhaEtapa, "pedir-dd": FolhaPedirDd, copiar: FolhaCopiar };

function Carregando() {
  return html`<${TopoTela} titulo="Imóvel" />
    <div class="detalhe-corpo" data-teste="detalhe-carregando" aria-busy="true">
      <div class="detalhe-conteudo">
        <div class="detalhe-heroi detalhe-heroi-esqueleto"><${Esqueleto} altura="100%" /></div>
        <div class="detalhe-esqueleto">
          <${Esqueleto} largura="80%" altura="26px" />
          <${Esqueleto} largura="60%" altura="16px" />
          <${Esqueleto} altura="180px" />
          <${Esqueleto} altura="220px" />
        </div>
      </div>
    </div>`;
}

export default function TelaDetalhe({ id }) {
  const estado = usarEstado();
  const { dados, catalogo, novos, agora, acoes } = estado;
  const [tentativa, definirTentativa] = useState(0);
  const pontos = useRef(null);
  const aoLado = usarMidia(COLUNA_AO_LADO);
  const { catalogo: regras } = usarRegras();
  // Endereço de um anúncio que a coleta reuniu a outro: `publicado` é o registro atual, com outro id.
  const publicado = dados.porId.get(id);
  const { doc: pedido } = usarDocumento("dd_pedidos", publicado?.id);
  const imovel = comProcessoInformado(publicado, pedido);

  if (!imovel) {
    if (dados.fase === "carregando") return html`<${Carregando} />`;
    return html`<${TopoTela} titulo="Imóvel" /><${Ausente} id=${id} />`;
  }

  const s = situacao(imovel, agora);
  // A data e a contagem da tela inteira: a mais próxima entre este anúncio e os outros do mesmo imóvel.
  const prazo = prazoDe(imovel, s, agora);
  const curto = tituloCurto(imovel);
  const titulo = imovel.titulo.trim() || curto;
  const lugar = lugarDe(imovel, distancia(imovel.dist_capital_km));
  const link = urlSegura(imovel.url);
  const salvo = catalogo.has(imovel.id);

  const tentarRegras = () => definirTentativa((n) => n + 1);
  const irAosPontos = () => {
    const reduzido = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    pontos.current?.scrollIntoView({ block: "start", behavior: reduzido ? "auto" : "smooth" });
    pontos.current?.focus({ preventScroll: true });
  };

  return html`<${TopoTela}
      titulo=${curto}
      acoes=${html`${link
          ? html`<${BotaoIcone}
              icone="compartilhar"
              rotulo="Copiar link do anúncio"
              onClick=${() => copiarComAviso(acoes, link, "Link do anúncio copiado")}
              data-teste="copiar-link"
            />`
          : null}
        <${BotaoIcone}
          icone=${salvo ? "coracao-cheio" : "coracao"}
          rotulo=${`Acompanhar ${curto}`}
          classe="detalhe-coracao"
          aria-pressed=${salvo ? "true" : "false"}
          onClick=${() => alternarAcompanhamento(estado, imovel)}
          data-teste="coracao"
        />`}
    />
    <div class="detalhe-corpo">
      <div class="detalhe-conteudo">
        <${Heroi} imovel=${imovel} situacao=${s} novo=${novos.has(imovel.id)} />
        <header class="detalhe-cabeca">
          <h2 class=${classes("detalhe-titulo", titulo.length > 80 && "detalhe-titulo-longo")} data-teste="titulo">${titulo}</h2>
          ${lugar ? html`<p class="detalhe-lugar" data-teste="lugar">${lugar}</p>` : null}
          <${OutraData} imovel=${imovel} prazo=${prazo} agora=${agora} nome="outra-data" />
          ${ruralAConfirmar(imovel)
            ? html`<p class="detalhe-rural" data-teste="rural-a-confirmar">
                <${Selo} tom="atencao">Rural a confirmar<//>
                <span>O anúncio não deixa claro que o imóvel é rural. Confira a matrícula e o cadastro antes de seguir.</span>
              </p>`
            : null}
          ${dados.meta?.exemplo === true
            ? html`<p class="faixa faixa-ouro">
                <${Icone} nome="info" tamanho=${18} /><span>Dados de demonstração: este imóvel é fictício.</span>
              </p>`
            : null}
          <${ResumoDosPontos} imovel=${imovel} aoTocar=${irAosPontos} key=${`resumo-${tentativa}`} />
          ${aoLado ? null : html`<${Painel} imovel=${imovel} situacao=${s} prazo=${prazo} agora=${agora} />`}
        </header>
        <${Fatos} imovel=${imovel} situacao=${s} />
        <${Leilao} imovel=${imovel} situacao=${s} prazo=${prazo} agora=${agora} />
        <${Nota} imovel=${imovel} />
        <div class="detalhe-ancora" ref=${pontos} tabindex="-1">
          <${PontosDeAtencao} imovel=${imovel} key=${`pontos-${tentativa}`} aoTentar=${tentarRegras} />
        </div>
        <${SecaoCustos} imovel=${imovel} agora=${agora} key=${`custos-${tentativa}`} aoTentar=${tentarRegras} />
        <${SecaoDd} imovel=${imovel} />
        <${Documentos} imovel=${imovel} prazo=${prazo} />
        <${Descricao} imovel=${imovel} />
        <${Historico} id=${imovel.id} primeiraVez=${imovel.primeira_vez} />
        <${OutrasFontes} imovel=${imovel} />
        <${AvisoCatalogo} catalogo=${regras} />
      </div>
      <div class="detalhe-lateral">
        <${Barra} imovel=${imovel} situacao=${s} prazo=${prazo} />
        ${aoLado ? html`<${Painel} imovel=${imovel} situacao=${s} prazo=${prazo} agora=${agora} />` : null}
      </div>
    </div>`;
}
