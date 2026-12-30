/**
 * Tela Ajustes: aparência, glossário, dados e rotina, perfil de busca, avisos, widget, cópia dos dados e limites
 * do app. No alto, atalhos para as seções; a partir de 1100 px, duas colunas, na mesma ordem de leitura.
 */
import { html, useRef } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { ambiente, ponteAndroid } from "../nucleo/plataforma.js";
import { usarRegras } from "../nucleo/regras.js";
import { hrefDe } from "../nucleo/rotas.js";
import { AvisoCatalogo } from "../ui/Referencias.js";
import { Icone } from "../ui/icones.js";
import { Segmentado } from "../ui/Segmentado.js";
import { Dados } from "./ajustes/Dados.js";
import { FolhaRestaurar, MeusDados } from "./ajustes/MeusDados.js";
import { Perfil } from "./ajustes/SecaoPerfil.js";

export const folhas = { "ajustes-restaurar": FolhaRestaurar };

const TEMAS = [
  { valor: "auto", rotulo: "Automático" },
  { valor: "claro", rotulo: "Claro" },
  { valor: "escuro", rotulo: "Escuro" },
];

/** Atalhos do alto: id da seção e nome curto. */
const ATALHOS = [
  { id: "aparencia", rotulo: "Aparência" },
  { id: "ajuda", rotulo: "Ajuda" },
  { id: "dados", rotulo: "Dados" },
  { id: "perfil", rotulo: "Meu perfil" },
  { id: "avisos", rotulo: "Avisos" },
  { id: "meus-dados", rotulo: "Meus dados" },
];

/** Leva à seção sem mexer no endereço (que é a rota do app) e põe o foco no título dela. */
function Indice({ raiz }) {
  const ir = (id) => {
    const secao = raiz.current?.querySelector(`[data-secao="${id}"]`);
    if (!secao) return;
    const calmo = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    secao.scrollIntoView({ block: "start", behavior: calmo ? "auto" : "smooth" });
    secao.querySelector("h2").focus({ preventScroll: true });
  };
  return html`<nav class="ajustes-indice" aria-label="Seções de Ajustes" data-teste="ajustes-indice">
    ${ATALHOS.map((a) => html`<button type="button" class="ajustes-atalho" key=${a.id} onClick=${() => ir(a.id)} data-teste=${`ajustes-ir-${a.id}`}>${a.rotulo}</button>`)}
  </nav>`;
}

function Secao({ id, titulo, children, ...resto }) {
  return html`<section class="ajustes-secao" data-secao=${id} ...${resto}>
    <h2 class="titulo-secao" tabindex="-1">${titulo}</h2>
    ${children}
  </section>`;
}

function Ajuda() {
  const { acoes } = usarEstado();
  return html`<div class="ajustes-cartao ajustes-cartao-link">
    <button type="button" class="ajustes-link" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("glossario")} data-teste="abrir-glossario">
      <span><strong>Glossário de leilão</strong><span class="ajustes-apoio">Praça, edital, matrícula, deságio e outros termos, em linguagem comum</span></span>
      <${Icone} nome="seta-direita" tamanho=${20} />
    </button>
  </div>`;
}

function Avisos() {
  const { buscas } = usarEstado();
  const comAviso = buscas.filter((b) => b.ativo !== false && b.notificar === true).length;
  const situacao = buscas.length === 0 ? "Nenhuma busca salva" : `${comAviso} de ${buscas.length} com aviso ligado`;
  return html`<div class="ajustes-cartao">
    <p class="ajustes-apoio">O que vira aviso depois da atualização automática de cada manhã:</p>
    <ul class="ajustes-lista">
      <li><${Icone} nome="novidades" tamanho=${20} /><span>Às segundas e quintas: relatório com os achados novos das buscas com aviso ligado e os próximos leilões</span></li>
      <li><${Icone} nome="calendario" tamanho=${20} /><span>Em qualquer dia: leilão de imóvel acompanhado em até 3 dias</span></li>
      <li><${Icone} nome="atualizar" tamanho=${20} /><span>Em qualquer dia: mudança em imóvel acompanhado (preço, data, situação ou saída do site)</span></li>
    </ul>
    <a class="ajustes-link" href=${hrefDe("buscas")} data-teste="ir-buscas">
      <span><strong>Buscas salvas</strong><span class="ajustes-apoio">${situacao}</span></span>
      <${Icone} nome="seta-direita" tamanho=${20} />
    </a>
    <p class="ajustes-apoio">Os avisos chegam como notificação do Claude e não são em tempo real. Perto do leilão, confira data e situação no site do leiloeiro.</p>
  </div>`;
}

function Widget() {
  const noAplicativo = ambiente() === "android";
  const passos = noAplicativo
    ? [
        "Na tela inicial do celular, toque e segure em uma área vazia.",
        "Toque em Widgets e procure Garimpo Rural.",
        "Segure o widget, arraste para o lugar e ajuste o tamanho.",
      ]
    : [
        "No celular (Android 12 ou mais novo), abra no app do Claude a conversa em que o widget Garimpo Rural foi criado.",
        "No cartão do widget, toque em Permitir e depois em Adicionar à tela inicial.",
        "Se o cartão não aparecer: toque e segure uma área vazia da tela inicial, abra Widgets, escolha Claude, adicione o item Widget e selecione Garimpo Rural.",
      ];
  return html`<div class="ajustes-cartao" data-teste="widget">
    <p class="ajustes-apoio">
      ${noAplicativo
        ? ponteAndroid.disponivel()
          ? "O widget recebe seu catálogo e suas buscas sempre que você abre o app."
          : "Este aplicativo não respondeu ao pedido do widget. Atualize o aplicativo se o widget ficar vazio."
        : "O widget é criado à parte, em uma conversa do Claude: esta página, sozinha, não o instala. Para colocá-lo na tela inicial:"}
    </p>
    <ol class="ajustes-passos">${passos.map((p) => html`<li key=${p}>${p}</li>`)}</ol>
    <p class="ajustes-apoio">
      ${noAplicativo
        ? "Os nomes dos menus variam conforme o fabricante."
        : "Ele mostra os achados novos e os próximos leilões e é atualizado uma vez por dia, depois da coleta da manhã. Não é em tempo real. Os nomes dos menus variam conforme o fabricante."}
    </p>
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
    <p>Reúne leilões de imóveis rurais em São Paulo, acompanha datas e preços, estima custos e organiza a análise do imóvel (due diligence).</p>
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
  const raiz = useRef(null);
  return html`<header class="topo-app"><h1 class="titulo-tela">Ajustes</h1></header>
    <${Indice} raiz=${raiz} />
    <div class="ajustes" ref=${raiz}>
      <div class="ajustes-coluna">
        <${Secao} id="aparencia" titulo="Aparência">
          <${Segmentado} rotulo="Aparência" opcoes=${TEMAS} valor=${config.tema} aoMudar=${(tema) => acoes.configurar({ tema })} data-teste="tema" />
        <//>
        <${Secao} id="ajuda" titulo="Ajuda"><${Ajuda} /><//>
        <${Secao} id="dados" titulo="Dados" data-teste="secao-dados"><${Dados} /><//>
        <${Secao} id="perfil" titulo="Meu perfil de busca"><${Perfil} /><//>
      </div>
      <div class="ajustes-coluna">
        <${Secao} id="avisos" titulo="Avisos"><${Avisos} /><//>
        <${Secao} id="widget" titulo="Widget no Android"><${Widget} /><//>
        <${Secao} id="meus-dados" titulo="Meus dados"><${MeusDados} /><//>
        <${Secao} id="sobre" titulo="Sobre e limites"><${Sobre} /><//>
      </div>
    </div>`;
}
