/**
 * Tela Catálogo: os imóveis acompanhados, em agenda (pela próxima data) ou por etapa. No alto, o que precisa de
 * decisão nos próximos dias e os avisos (análise pronta, anúncio que saiu do site). No fim, os vistos recentemente.
 * As regras são funções puras em telas/catalogo/agenda.js e telas/catalogo/pendencias.js.
 */
import { html, useMemo } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { hrefDe } from "../nucleo/rotas.js";
import { semaforoInfo } from "../nucleo/dd.js";
import { juntarValores, moeda, plural } from "../dominio/formato.js";
import { Botao, BotaoIcone } from "../ui/Botao.js";
import { Contagem } from "../ui/Contagem.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { Esqueleto } from "../ui/Esqueleto.js";
import { Icone } from "../ui/icones.js";
import { Segmentado } from "../ui/Segmentado.js";
import { classes } from "../ui/util.js";
import { agruparPorData, agruparPorEtapa, alertasDe, semOsDoBloco, textoDaData, textoDaDd, textoDaOutraData, textoDoLanceMenor } from "./catalogo/agenda.js";
import { FolhaExportar } from "./catalogo/FolhaExportar.js";
import { FolhaItem, FolhaRemover } from "./catalogo/FolhaItem.js";
import { ItemCatalogo } from "./catalogo/ItemCatalogo.js";
import { DIAS_DE_DECISAO, partesDaDecisao, precisamDeDecisao } from "./catalogo/pendencias.js";
import { Miniatura } from "./catalogo/pecas.js";
import { usarItens } from "./catalogo/usarItens.js";
import { VistosRecentemente } from "./catalogo/Vistos.js";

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
const MAXIMO_DE_DECISOES = 3;
/** Visão e grupos abertos ficam em `campos`: voltar do imóvel encontra a lista como estava. */
const CHAVE_TELA = "catalogo-tela";

/* ------------------------------------------------------------------ precisa de decisão */

/** "Lance mínimo R$ 7,41 mi · Meu máximo R$ 5 mi": o cartão deste imóvel não aparece mais abaixo, na agenda. */
function valoresDaDecisao(item) {
  const lance = moeda(item.sit.lance, { compacto: true });
  const rotulo = item.modalidade === "venda_direta" ? "Preço de venda" : "Lance mínimo";
  const maximo = moeda(item.lanceMax, { compacto: true });
  return juntarValores([lance ? `${rotulo} ${lance}` : `${rotulo} não informado`, maximo && `Meu máximo ${maximo}`].filter(Boolean).join(" · "));
}

/** Cada linha diz o que falta e abre a folha do item na primeira pendência. Só com alerta, leva ao imóvel. */
function Decisao({ item }) {
  const { acoes } = usarEstado();
  const tipos = item.pendencias.map((p) => p.tipo);
  const foco = tipos.includes("sem_lance") || tipos.includes("abaixo") ? "lance" : tipos.includes("checklist") ? "checklist" : null;
  const analise = textoDaDd(item.dd);
  const avisos = [textoDaOutraData(item), juntarValores(textoDoLanceMenor(item)), analise && `Análise do imóvel: ${analise.toLowerCase()}.`].filter(Boolean);
  const { fazer, riscos } = partesDaDecisao(item.pendencias, item.sinais);
  const conteudo = html`<${Miniatura} item=${item} />
    <span class="catalogo-decisao-texto">
      <span class="catalogo-decisao-titulo">${item.titulo}</span>
      <span class="catalogo-decisao-data"><span>${textoDaData(item)}</span><${Contagem} urgencia=${item.prazo.urgencia} /></span>
      <span class="catalogo-decisao-valores" data-teste="decisao-valores">${valoresDaDecisao(item)}</span>
      <span class="catalogo-decisao-partes">
        ${fazer ? html`<span class="catalogo-decisao-falta" data-teste="decisao-falta"><strong>Falta você fazer:</strong> ${fazer}.</span>` : null}
        ${riscos ? html`<span data-teste="decisao-riscos"><strong>Riscos:</strong> ${riscos}.</span>` : null}
      </span>
      ${avisos.map((texto) => html`<span key=${texto} class="catalogo-decisao-aviso" data-teste="decisao-aviso">${texto}</span>`)}
    </span>
    <${Icone} nome="seta-direita" tamanho=${20} />`;
  return html`<li data-teste="decisao" data-id=${item.id}>
    ${foco
      ? html`<button type="button" class="catalogo-decisao" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("catalogo-item", { id: item.id, foco })} data-teste="decisao-abrir">${conteudo}</button>`
      : html`<a class="catalogo-decisao" href=${hrefDe("imovel", item.id)} data-teste="decisao-abrir">${conteudo}</a>`}
  </li>`;
}

/** O que o bloco mostra agora: esses imóveis não reaparecem na agenda e, por etapa, o cartão não repete a linha. */
const decisoesVisiveis = (itens, tudo) => (tudo ? itens : itens.slice(0, MAXIMO_DE_DECISOES));

function PrecisaDeDecisao({ itens, tudo, aoAlternar }) {
  if (!itens.length) return null;
  const visiveis = decisoesVisiveis(itens, tudo);
  return html`<section class="catalogo-decisoes" aria-labelledby="catalogo-decisoes-titulo" data-teste="precisa-de-decisao">
    <div class="catalogo-decisoes-topo">
      <h2 class="catalogo-decisoes-titulo" id="catalogo-decisoes-titulo"><${Icone} nome="relogio" tamanho=${20} />Precisa de decisão</h2>
      <p class="catalogo-decisoes-apoio">${plural(itens.length, "imóvel", "imóveis")} em até ${DIAS_DE_DECISAO} dias</p>
    </div>
    <ul>${visiveis.map((item) => html`<${Decisao} key=${item.id} item=${item} />`)}</ul>
    ${itens.length > MAXIMO_DE_DECISOES
      ? html`<${Botao} variante="fantasma" tamanho="pequeno" aria-expanded=${tudo ? "true" : "false"} onClick=${aoAlternar} data-teste="decisoes-todas">
          ${tudo ? "Mostrar menos" : `Ver todos (${itens.length})`}
        <//>`
      : null}
  </section>`;
}

/* ------------------------------------------------------------------ alertas */

function conteudoDoAlerta({ tipo, item }) {
  if (tipo === "dd") {
    const info = item.dd.semaforo ? semaforoInfo(item.dd.semaforo) : null;
    const tom = info && info.tom !== "contorno" ? info.tom : "neutro";
    return { icone: info ? info.icone : "escudo", tom, texto: `Análise do imóvel pronta${info ? `: ${info.rotulo.toLowerCase()}` : ""}.`, acao: "Ler" };
  }
  const texto = item.fora === "removido" ? "Saiu do site do leiloeiro." : "Não aparece mais na coleta.";
  return { icone: "alerta", tom: "atencao", texto, acao: "Conferir" };
}

function Alerta({ alerta }) {
  const { acoes } = usarEstado();
  const { tipo, marca, item } = alerta;
  const { icone, tom, texto, acao } = conteudoDoAlerta(alerta);
  const dispensar = () => acoes.atualizarCatalogo(item.id, { alertas_vistos: { ...item.doc.alertas_vistos, [tipo]: marca } });
  const abrir = () => acoes.abrirFolha("catalogo-item", { id: item.id, foco: "etapa" });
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

/** Os do grupo que estão no bloco do alto: a lista não os repete, mas o número do grupo conta todos. */
function textoDosDeCima({ acima, total }) {
  if (acima < total) return `${plural(acima, "está", "estão")} acima, em "Precisa de decisão".`;
  return `${total === 1 ? "Está" : "Estão"} acima, em "Precisa de decisão".`;
}

function Grupo({ grupo, aberto, aoAlternar, noBloco }) {
  const { acoes } = usarEstado();
  const idLista = `catalogo-grupo-${grupo.id}`;
  const cabeca = html`<span>${grupo.titulo}</span><span class="catalogo-grupo-total">${grupo.total ?? grupo.itens.length}</span>`;
  const visivel = !grupo.recolhivel || aberto;
  return html`<section class="catalogo-grupo" data-teste="catalogo-grupo" data-grupo=${grupo.id}>
    <h2 class="catalogo-grupo-titulo">
      ${grupo.recolhivel
        ? html`<button type="button" class="catalogo-grupo-botao" aria-expanded=${aberto ? "true" : "false"} aria-controls=${idLista} onClick=${aoAlternar}>
            ${cabeca}<${Icone} nome="seta-baixo" tamanho=${20} classe=${classes("catalogo-grupo-seta", aberto && "catalogo-grupo-seta-aberta")} />
          </button>`
        : cabeca}
    </h2>
    ${grupo.acima ? html`<p class="catalogo-grupo-acima" data-teste="grupo-acima">${textoDosDeCima(grupo)}</p>` : null}
    ${grupo.itens.length
      ? html`<ul class="catalogo-lista" id=${idLista} hidden=${!visivel}>
          ${visivel ? grupo.itens.map((item) => html`<${ItemCatalogo} key=${item.id} item=${item} acoes=${acoes} noBloco=${noBloco.has(item.id)} />`) : null}
        </ul>`
      : null}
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

function Conteudo({ itens, visao, abertos, decisoes, mudarTela }) {
  const { dados, banco, acoes } = usarEstado();
  const aDecidir = useMemo(() => precisamDeDecisao(itens), [itens]);
  const noBloco = useMemo(() => new Set(decisoesVisiveis(aDecidir, decisoes).map((i) => i.id)), [aDecidir, decisoes]);
  const alertas = useMemo(() => alertasDe(itens), [itens]);
  const grupos = useMemo(() => (visao === "etapas" ? agruparPorEtapa(itens) : semOsDoBloco(agruparPorData(itens), noBloco)), [itens, visao, noBloco]);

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
    />
    <${VistosRecentemente} />`;
  }
  if (dados.fase === "carregando") return html`<${EsqueletoLista} />`;

  return html`${dados.fase === "erro"
      ? html`<div class="faixa catalogo-erro" data-teste="catalogo-erro-dados">
          <${Icone} nome="alerta" tamanho=${20} />
          <p>Não foi possível carregar os dados atuais. Abaixo está o que ficou guardado na última coleta: confirme datas e valores no site do leilão.</p>
          <${Botao} variante="secundario" tamanho="pequeno" onClick=${acoes.recarregarDados}>Tentar de novo<//>
        </div>`
      : null}
    <${PrecisaDeDecisao} itens=${aDecidir} tudo=${decisoes} aoAlternar=${() => mudarTela({ decisoes: !decisoes })} />
    <${Alertas} alertas=${alertas} />
    ${grupos.map(
      (grupo) => html`<${Grupo}
        key=${`${visao}-${grupo.id}`}
        grupo=${grupo}
        noBloco=${noBloco}
        aberto=${abertos.includes(`${visao}-${grupo.id}`)}
        aoAlternar=${() => {
          const chave = `${visao}-${grupo.id}`;
          mudarTela({ abertos: abertos.includes(chave) ? abertos.filter((c) => c !== chave) : [...abertos, chave] });
        }}
      />`,
    )}
    <${VistosRecentemente} />`;
}

export default function TelaCatalogo() {
  const { campos, acoes } = usarEstado();
  const { itens } = usarItens();
  const { visao = "agenda", abertos = [], decisoes = false } = campos[CHAVE_TELA] ?? {};
  const mudarTela = (parcial) => acoes.guardarCampo(CHAVE_TELA, { visao, abertos, decisoes, ...parcial });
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
    <${Conteudo} itens=${itens} visao=${visao} abertos=${abertos} decisoes=${decisoes} mudarTela=${mudarTela} />`;
}
