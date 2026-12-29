/**
 * Tela Catálogo: os imóveis acompanhados, em agenda (pela próxima praça) ou por etapa, com alertas no alto.
 * As regras de agrupamento, alertas e exportação são funções puras em telas/catalogo/agenda.js.
 */
import { html, useMemo } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { hrefDe } from "../nucleo/rotas.js";
import { semaforoInfo } from "../nucleo/dd.js";
import { plural } from "../dominio/formato.js";
import { Botao, BotaoIcone } from "../ui/Botao.js";
import { textoDaContagem } from "../ui/Contagem.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { Esqueleto } from "../ui/Esqueleto.js";
import { Icone } from "../ui/icones.js";
import { Segmentado } from "../ui/Segmentado.js";
import { classes } from "../ui/util.js";
import { agruparPorData, agruparPorEtapa, alertasDe } from "./catalogo/agenda.js";
import { FolhaExportar } from "./catalogo/FolhaExportar.js";
import { FolhaItem, FolhaRemover } from "./catalogo/FolhaItem.js";
import { ItemCatalogo } from "./catalogo/ItemCatalogo.js";
import { usarItens } from "./catalogo/usarItens.js";

export const folhas = {
  "catalogo-item": FolhaItem,
  "catalogo-remover": FolhaRemover,
  "catalogo-exportar": FolhaExportar,
};

const VISOES = [
  { valor: "agenda", rotulo: "Agenda" },
  { valor: "etapas", rotulo: "Etapas" },
];
const MAXIMO_DE_ALERTAS = 3;
/** Visão e grupos abertos ficam em `campos`: voltar do imóvel encontra a lista como estava. */
const CHAVE_TELA = "catalogo-tela";

/* ------------------------------------------------------------------ alertas */

function conteudoDoAlerta({ tipo, item }) {
  if (tipo === "sem_lance") {
    return { icone: "relogio", tom: "critico", texto: `Leilão ${textoDaContagem(item.sit.urgencia)}, sem lance máximo.`, acao: "Definir" };
  }
  if (tipo === "dd") {
    const info = item.dd.semaforo ? semaforoInfo(item.dd.semaforo) : null;
    const tom = info && info.tom !== "contorno" ? info.tom : "neutro";
    return { icone: info ? info.icone : "escudo", tom, texto: `Due diligence pronta${info ? `: ${info.rotulo.toLowerCase()}` : ""}.`, acao: "Ler" };
  }
  const texto = item.fora === "removido" ? "Saiu do site do leiloeiro." : "Não aparece mais na coleta.";
  return { icone: "alerta", tom: "atencao", texto, acao: "Conferir" };
}

function Alerta({ alerta }) {
  const { acoes } = usarEstado();
  const { tipo, marca, item } = alerta;
  const { icone, tom, texto, acao } = conteudoDoAlerta(alerta);
  const dispensar = () => acoes.atualizarCatalogo(item.id, { alertas_vistos: { ...item.doc.alertas_vistos, [tipo]: marca } });
  const abrir = () => acoes.abrirFolha("catalogo-item", { id: item.id, foco: tipo === "sem_lance" ? "lance" : "etapa" });
  const conteudo = html`<${Icone} nome=${icone} tamanho=${20} />
    <span class="catalogo-alerta-texto">
      <strong>${item.titulo}</strong>
      <span>${texto} <span class="catalogo-alerta-verbo">${acao}</span></span>
    </span>`;
  return html`<li class=${`catalogo-alerta catalogo-alerta-${tom}`} data-teste="catalogo-alerta" data-tipo=${tipo}>
    ${tipo === "dd"
      ? html`<a class="catalogo-alerta-acao" href=${hrefDe("dd", item.id)} onClick=${dispensar} data-teste="catalogo-alerta-acao">${conteudo}</a>`
      : html`<button type="button" class="catalogo-alerta-acao" aria-haspopup="dialog" onClick=${abrir} data-teste="catalogo-alerta-acao">${conteudo}</button>`}
    <${BotaoIcone} icone="fechar" tamanho=${18} rotulo=${`Dispensar alerta: ${item.titulo}`} onClick=${dispensar} data-teste="catalogo-alerta-dispensar" />
  </li>`;
}

function Alertas({ alertas }) {
  if (!alertas.length) return null;
  const visiveis = alertas.slice(0, MAXIMO_DE_ALERTAS);
  const resto = alertas.length - visiveis.length;
  return html`<section class="catalogo-alertas" aria-label="Alertas">
    <ul>
      ${visiveis.map((alerta) => html`<${Alerta} key=${`${alerta.tipo}-${alerta.item.id}`} alerta=${alerta} />`)}
    </ul>
    ${resto ? html`<p class="catalogo-alertas-resto">${plural(resto, "outro alerta aparece", "outros alertas aparecem")} ao dispensar estes.</p>` : null}
  </section>`;
}

/* ------------------------------------------------------------------ grupos */

function Grupo({ grupo, aberto, aoAlternar }) {
  const { acoes } = usarEstado();
  const idLista = `catalogo-grupo-${grupo.id}`;
  const cabeca = html`<span>${grupo.titulo}</span><span class="catalogo-grupo-total">${grupo.itens.length}</span>`;
  const visivel = !grupo.recolhivel || aberto;
  return html`<section class="catalogo-grupo" data-teste="catalogo-grupo" data-grupo=${grupo.id}>
    <h2 class="catalogo-grupo-titulo">
      ${grupo.recolhivel
        ? html`<button type="button" class="catalogo-grupo-botao" aria-expanded=${aberto ? "true" : "false"} aria-controls=${idLista} onClick=${aoAlternar}>
            ${cabeca}<${Icone} nome="seta-baixo" tamanho=${20} classe=${classes("catalogo-grupo-seta", aberto && "catalogo-grupo-seta-aberta")} />
          </button>`
        : cabeca}
    </h2>
    <ul class="catalogo-lista" id=${idLista} hidden=${!visivel}>
      ${visivel ? grupo.itens.map((item) => html`<${ItemCatalogo} key=${item.id} item=${item} acoes=${acoes} />`) : null}
    </ul>
  </section>`;
}

function EsqueletoLista() {
  return html`<div role="status" class="catalogo-lista">
    <span class="so-leitor">Carregando o seu catálogo</span>
    ${[0, 1, 2].map(
      (i) => html`<div class="catalogo-item catalogo-item-esqueleto" key=${i}>
        <${Esqueleto} largura="96px" altura="72px" />
        <div><${Esqueleto} largura="70%" altura="18px" /><${Esqueleto} largura="90%" altura="13px" /><${Esqueleto} largura="50%" altura="13px" /></div>
      </div>`,
    )}
  </div>`;
}

/* ------------------------------------------------------------------ tela */

function Conteudo({ itens, visao, abertos, mudarTela }) {
  const { dados, banco, acoes } = usarEstado();
  const alertas = useMemo(() => alertasDe(itens), [itens]);
  const grupos = useMemo(() => (visao === "etapas" ? agruparPorEtapa(itens) : agruparPorData(itens)), [itens, visao]);

  if (!itens.length && !banco.pronto) {
    if (!banco.desatualizado) return html`<${EsqueletoLista} />`;
    return html`<${EstadoVazio}
      icone="alerta"
      titulo="Não foi possível abrir seu catálogo"
      texto="Os imóveis que você acompanha continuam guardados. Verifique a conexão e abra o app de novo."
      acao=${{ rotulo: "Ir para Explorar", href: hrefDe("explorar"), variante: "secundario" }}
      data-teste="catalogo-sem-banco"
    />`;
  }
  if (!itens.length) {
    return html`<${EstadoVazio}
      icone="coracao"
      titulo="Nenhum imóvel acompanhado"
      texto="Toque no coração de um imóvel em Explorar. Ele aparece aqui com a data do leilão, seu limite e o que falta conferir."
      acao=${{ rotulo: "Procurar imóveis", href: hrefDe("explorar") }}
      data-teste="catalogo-vazio"
    />`;
  }
  if (dados.fase === "carregando") return html`<${EsqueletoLista} />`;

  return html`${dados.fase === "erro"
      ? html`<div class="faixa catalogo-erro" data-teste="catalogo-erro-dados">
          <${Icone} nome="alerta" tamanho=${20} />
          <p>Não foi possível carregar os dados atuais. Abaixo está o que ficou guardado na última coleta: confirme datas e valores no site do leilão.</p>
          <${Botao} variante="secundario" tamanho="pequeno" onClick=${acoes.recarregarDados}>Tentar de novo<//>
        </div>`
      : null}
    <${Alertas} alertas=${alertas} />
    ${grupos.map(
      (grupo) => html`<${Grupo}
        key=${`${visao}-${grupo.id}`}
        grupo=${grupo}
        aberto=${abertos.includes(`${visao}-${grupo.id}`)}
        aoAlternar=${() => {
          const chave = `${visao}-${grupo.id}`;
          mudarTela({ abertos: abertos.includes(chave) ? abertos.filter((c) => c !== chave) : [...abertos, chave] });
        }}
      />`,
    )}`;
}

export default function TelaCatalogo() {
  const { campos, acoes } = usarEstado();
  const { itens } = usarItens();
  const { visao = "agenda", abertos = [] } = campos[CHAVE_TELA] ?? {};
  const mudarTela = (parcial) => acoes.guardarCampo(CHAVE_TELA, { visao, abertos, ...parcial });
  return html`<header class="topo-app catalogo-topo">
      <div class="catalogo-topo-linha">
        <h1 class="titulo-tela">Catálogo</h1>
        ${itens.length
          ? html`<${Botao} variante="fantasma" icone="compartilhar" classe="catalogo-exportar-botao" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("catalogo-exportar")} data-teste="catalogo-exportar">Exportar<//>`
          : null}
      </div>
      ${itens.length
        ? html`<div class="catalogo-topo-linha">
            <p class="texto-apoio" data-teste="catalogo-total">${plural(itens.length, "imóvel", "imóveis")}</p>
            <${Segmentado} compacto rotulo="Organizar por" opcoes=${VISOES} valor=${visao} aoMudar=${(v) => mudarTela({ visao: v })} data-teste="catalogo-visao" />
          </div>`
        : null}
    </header>
    <${Conteudo} itens=${itens} visao=${visao} abertos=${abertos} mudarTela=${mudarTela} />`;
}
