/** Tela Ajustes: aparência, dados e rotina, perfil de busca, avisos, widget, cópia dos dados e limites do app. */
import { html } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { ambiente, ponteAndroid } from "../nucleo/plataforma.js";
import { usarRegras } from "../nucleo/regras.js";
import { hrefDe } from "../nucleo/rotas.js";
import { AvisoCatalogo } from "../ui/Referencias.js";
import { Icone } from "../ui/icones.js";
import { Segmentado } from "../ui/Segmentado.js";
import { Dados } from "./ajustes/Dados.js";
import { FolhaTexto } from "./ajustes/FolhaTexto.js";
import { FolhaRestaurar, MeusDados } from "./ajustes/MeusDados.js";
import { Perfil } from "./ajustes/SecaoPerfil.js";

export const folhas = { "ajustes-restaurar": FolhaRestaurar, "ajustes-copia": FolhaTexto };

const TEMAS = [
  { valor: "auto", rotulo: "Automático" },
  { valor: "claro", rotulo: "Claro" },
  { valor: "escuro", rotulo: "Escuro" },
];

function Secao({ titulo, children, ...resto }) {
  return html`<section class="ajustes-secao" ...${resto}>
    <h2 class="titulo-secao">${titulo}</h2>
    ${children}
  </section>`;
}

function Avisos() {
  const { buscas } = usarEstado();
  const comAviso = buscas.filter((b) => b.ativo !== false && b.notificar === true).length;
  const situacao = buscas.length === 0 ? "Nenhuma busca salva" : `${comAviso} de ${buscas.length} com aviso ligado`;
  return html`<div class="ajustes-cartao">
    <p class="ajustes-apoio">O que vira aviso em cada rodada automática:</p>
    <ul class="ajustes-lista">
      <li><${Icone} nome="novidades" tamanho=${20} /><span>Imóvel novo em uma busca salva com aviso ligado</span></li>
      <li><${Icone} nome="calendario" tamanho=${20} /><span>Leilão de imóvel acompanhado em até 3 dias</span></li>
      <li><${Icone} nome="atualizar" tamanho=${20} /><span>Mudança em imóvel acompanhado: preço, data, situação ou saída do site</span></li>
    </ul>
    <a class="ajustes-link" href=${hrefDe("buscas")} data-teste="ir-buscas">
      <span><strong>Buscas salvas</strong><span class="ajustes-apoio">${situacao}</span></span>
      <${Icone} nome="seta-direita" tamanho=${20} />
    </a>
    <p class="ajustes-apoio">Os avisos não são em tempo real. Perto do leilão, confira data e situação no site do leiloeiro.</p>
  </div>`;
}

function Widget() {
  const noAplicativo = ambiente() === "android";
  const passos = [
    noAplicativo ? null : "Instale e abra uma vez o aplicativo Garimpo Rural para Android.",
    "Na tela inicial do celular, toque e segure em uma área vazia.",
    "Toque em Widgets e procure Garimpo Rural.",
    "Segure o widget, arraste para o lugar e ajuste o tamanho.",
  ].filter(Boolean);
  return html`<div class="ajustes-cartao" data-teste="widget">
    <p class="ajustes-apoio">
      ${noAplicativo
        ? ponteAndroid.disponivel()
          ? "O widget recebe seu catálogo e suas buscas sempre que você abre o app."
          : "Este aplicativo não respondeu ao pedido do widget. Atualize o aplicativo se o widget ficar vazio."
        : "O widget faz parte do aplicativo Android. Esta página, sozinha, não cria widget."}
    </p>
    <ol class="ajustes-passos">${passos.map((p) => html`<li key=${p}>${p}</li>`)}</ol>
    <p class="ajustes-apoio">Os nomes dos menus variam conforme o fabricante.</p>
  </div>`;
}

function Sobre() {
  const { banco } = usarEstado();
  const { catalogo: regras } = usarRegras();
  return html`<div class="ajustes-cartao" data-teste="sobre">
    <p class="ajustes-limite">
      <${Icone} nome="escudo" tamanho=${20} />
      <span>O app apoia a decisão. Não substitui a leitura do edital, da matrícula atualizada e dos autos.</span>
    </p>
    <h3 class="ajustes-subtitulo">O que ele faz</h3>
    <p>Reúne leilões de imóveis rurais em São Paulo, acompanha datas e preços, estima custos e organiza a due diligence.</p>
    <h3 class="ajustes-subtitulo">O que ele não faz</h3>
    <ul class="ajustes-pontos">
      <li>Não dá lance nem faz cadastro no leiloeiro.</li>
      <li>Não garante que a lista esteja completa: só lê as fontes listadas em Dados, na hora da coleta.</li>
      <li>Não recomenda compra: a nota de 0 a 100 é triagem automática.</li>
    </ul>
    <h3 class="ajustes-subtitulo">Privacidade</h3>
    <p data-teste="privacidade">
      ${banco.modo === "artefato"
        ? "Catálogo, buscas, anotações e análises ficam no banco privado deste app, na sua conta."
        : banco.volatil
          ? "Este navegador não guarda dados: tudo se perde ao fechar a página."
          : "Catálogo, buscas, anotações e análises ficam só neste aparelho. Limpar os dados do navegador apaga tudo: guarde uma cópia."}
    </p>
    ${regras ? html`<h3 class="ajustes-subtitulo">Referências jurídicas</h3><${AvisoCatalogo} catalogo=${regras} />` : null}
  </div>`;
}

export default function TelaAjustes() {
  const { config, acoes } = usarEstado();
  const mudarTema = (tema) => {
    // No artefato, aplicarTema("auto") não desfaz um tema escolhido antes quando o hospedeiro não definiu
    // o dele. Sem o atributo vale o sistema; se havia tema do hospedeiro, aplicarTema o repõe em seguida.
    if (tema === "auto") document.documentElement.removeAttribute("data-theme");
    acoes.configurar({ tema });
  };
  return html`<header class="topo-app"><h1 class="titulo-tela">Ajustes</h1></header>
    <div class="ajustes">
      <${Secao} titulo="Aparência">
        <${Segmentado} rotulo="Aparência" opcoes=${TEMAS} valor=${config.tema} aoMudar=${mudarTema} data-teste="tema" />
      <//>
      <${Secao} titulo="Dados" data-teste="secao-dados"><${Dados} /><//>
      <${Secao} titulo="Meu perfil de busca"><${Perfil} /><//>
      <${Secao} titulo="Avisos"><${Avisos} /><//>
      <${Secao} titulo="Widget no Android"><${Widget} /><//>
      <${Secao} titulo="Meus dados"><${MeusDados} /><//>
      <${Secao} titulo="Sobre e limites"><${Sobre} /><//>
    </div>`;
}
