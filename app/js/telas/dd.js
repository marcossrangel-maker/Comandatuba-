/**
 * Análise do imóvel (#dd-<id>): resultado da análise (dd/<id>) e situação do pedido
 * (dd_pedidos/<id>). Só mostra o que está no documento; nada jurídico é escrito aqui.
 * O imóvel pode já ter saído dos dados: a análise continua legível, com o resumo guardado no pedido.
 */
import { html, useRef, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { usarDocumento } from "../nucleo/colecoes.js";
import { comProcessoInformado } from "../dominio/imovel.js";
import { ALCANCE_DD, cancelarPedido, DICA_DE_ANEXO, NIVEIS_DD, semaforoInfo, situacaoDd } from "../nucleo/dd.js";
import { usarRegras } from "../nucleo/regras.js";
import { hrefDe } from "../nucleo/rotas.js";
import { atributosLinkExterno } from "../nucleo/plataforma.js";
import { dataHoraBreve, dataNumerica, tituloCurto } from "../dominio/formato.js";
import { AvisoCatalogo } from "../ui/Referencias.js";
import { Botao } from "../ui/Botao.js";
import { Chip } from "../ui/Chip.js";
import { Esqueleto } from "../ui/Esqueleto.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { Folha } from "../ui/Folha.js";
import { Icone } from "../ui/icones.js";
import { Selo } from "../ui/Selo.js";
import { TopoTela } from "../ui/TopoTela.js";
import { justicaDe } from "./detalhe/calculos.js";
import { usarEstadoDoPedido } from "./detalhe/usarEstadoDoPedido.js";
import { Achados } from "./dd/Achados.js";
import { Checklist } from "./dd/Checklist.js";
import { Custos, Fatos, Fontes, Memorando } from "./dd/Partes.js";
import {
  agruparAchados,
  analiseLimitada,
  analiseValida,
  ehTexto,
  fatosDaAnalise,
  fatosSoDoAnuncio,
  fontesAgrupadas,
  limitesAgrupados,
  linhasDeCusto,
  lista,
  procedenciaDoAchado,
  processoInformado,
  totalAConfirmar,
} from "./dd/analise.js";

export const folhas = { "dd-cancelar": FolhaCancelar };

const rotuloNivel = (nivel) => NIVEIS_DD.find((n) => n.id === nivel)?.rotulo ?? "Nível não informado";

/* ------------------------------------------------------------------ pedido */

/** Folha que confirma o cancelamento de um pedido ainda não processado. */
function FolhaCancelar({ dados, aoFechar, inerte }) {
  const { acoes } = usarEstado();
  const cancelar = async () => {
    aoFechar();
    const r = await cancelarPedido(dados.id);
    acoes.avisar(r.ok ? "Pedido cancelado" : "Não foi possível cancelar agora. Tente de novo.", { tom: r.ok ? "ok" : "erro" });
  };
  return html`<${Folha} titulo="Cancelar pedido?" aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-dd-cancelar"
    rodape=${html`<${Botao} variante="secundario" onClick=${aoFechar}>Manter<//>
      <${Botao} variante="perigo" onClick=${cancelar} data-teste="confirmar-cancelar">Cancelar pedido<//>`}>
    <p>O pedido sai da fila, com as observações e os anexos indicados nele. Uma análise já concluída não é apagada.</p>
  <//>`;
}

/** Quando o pedido foi feito, para os textos de situação que ainda não dizem isso. */
function dataDoPedido(pedido, estado) {
  if (estado.comData) return "";
  const quando = dataHoraBreve(pedido.pedido_em);
  return quando ? `Pedida em ${quando}. ` : "Pedida em data não informada. ";
}

/** Faixa no alto da análise antiga enquanto uma nova está a caminho, ou quando a nova falhou. */
function FaixaDoPedido({ pedido, situacao }) {
  const { acoes } = usarEstado();
  const estado = usarEstadoDoPedido(pedido);
  if (situacao === "erro") {
    return html`<div class="dd-faixa dd-faixa-erro" role="status" data-teste="faixa-pedido">
      <${Icone} nome="alerta" tamanho=${20} />
      <p><strong>A nova análise falhou.</strong> ${ehTexto(pedido.erro_msg) ? pedido.erro_msg : "O motivo não foi informado."} Abaixo está a anterior.</p>
    </div>`;
  }
  if (!estado) return null;
  return html`<div class="dd-faixa" role="status" data-teste="faixa-pedido">
    <${Icone} nome="relogio" tamanho=${20} />
    <div>
      <p><strong>Nova análise a caminho</strong> (${rotuloNivel(pedido.nivel ?? "automatica").toLowerCase()}). ${dataDoPedido(pedido, estado)}${estado.texto}</p>
      ${situacao === "pendente"
        ? html`<${Botao} variante="fantasma" classe="dd-cancelar" onClick=${() => acoes.abrirFolha("dd-cancelar", { id: pedido.id })} data-teste="cancelar-pedido">Cancelar pedido<//>`
        : null}
    </div>
  </div>`;
}

/* ------------------------------------------------------------------ sem resultado */

function SemAnalise({ id, imovel, informado, pedido, situacao }) {
  const { dados, acoes } = usarEstado();
  const estado = usarEstadoDoPedido(pedido);
  const pedir = () => acoes.abrirFolha("pedir-dd", { id, nivel: pedido?.nivel ?? "automatica" });

  if (estado) {
    return html`<${EstadoVazio}
      icone=${estado.situacao === "chamada" || estado.situacao === "andamento" ? "atualizar" : "relogio"}
      titulo=${estado.titulo}
      texto=${`${dataDoPedido(pedido, estado)}${estado.texto}`}
      data-teste="dd-pedido"
    >
      <dl class="dd-pedido">
        <div><dt>Nível</dt><dd>${rotuloNivel(pedido.nivel ?? "automatica")}</dd></div>
        ${informado ? html`<div><dt>Processo informado por você</dt><dd data-teste="processo-informado">${informado.numero}</dd></div>` : null}
        ${informado?.corre ? html`<div><dt>Onde corre, por esse número</dt><dd>${informado.corre}</dd></div>` : null}
        ${lista(pedido.anexos).length ? html`<div><dt>Anexos</dt><dd>${lista(pedido.anexos).map((a) => a.nome).filter(ehTexto).join(", ")}</dd></div>` : null}
        ${ehTexto(pedido.obs) ? html`<div><dt>Suas observações</dt><dd>${pedido.obs}</dd></div>` : null}
      </dl>
      <p class="dd-rodape">${ALCANCE_DD}</p>
      ${situacao === "pendente"
        ? html`<${Botao} variante="fantasma" onClick=${() => acoes.abrirFolha("dd-cancelar", { id: pedido.id })} data-teste="cancelar-pedido">Cancelar pedido<//>`
        : null}
    <//>`;
  }
  if (situacao === "erro") {
    return html`<${EstadoVazio}
      icone="alerta"
      titulo="A análise não foi concluída"
      texto=${ehTexto(pedido.erro_msg) ? pedido.erro_msg : "O processamento falhou e não informou o motivo."}
      acao=${imovel ? { rotulo: "Pedir de novo", icone: "atualizar", aoAcionar: pedir } : undefined}
      data-teste="dd-erro"
    />`;
  }
  if (situacao === "concluida") {
    return html`<${EstadoVazio}
      icone="documento"
      titulo="O resultado ainda não chegou"
      texto="O pedido consta como concluído, mas a análise não está disponível neste aparelho. Abra de novo em instantes ou peça outra."
      acao=${imovel ? { rotulo: "Pedir nova análise", aoAcionar: pedir } : undefined}
      data-teste="dd-sem-resultado"
    />`;
  }
  if (imovel) {
    return html`<${EstadoVazio}
      icone="escudo"
      titulo="Este imóvel ainda não foi analisado"
      texto=${`${ALCANCE_DD} ${DICA_DE_ANEXO}`}
      acao=${{ rotulo: "Pedir análise do imóvel", icone: "escudo", aoAcionar: pedir }}
      data-teste="dd-vazio"
    />`;
  }
  if (dados.fase === "carregando") return html`<${Carregando} />`;
  if (dados.fase === "erro") {
    return html`<${EstadoVazio} icone="alerta" titulo="Não foi possível carregar os dados do imóvel" texto="Não há análise guardada para ele."
      acao=${{ rotulo: "Tentar de novo", icone: "atualizar", aoAcionar: acoes.recarregarDados }} data-teste="dd-erro-dados" />`;
  }
  return html`<${EstadoVazio}
    icone="busca"
    titulo="Imóvel não encontrado"
    texto="Ele não está mais nos dados e não há análise guardada."
    acao=${{ rotulo: "Ir para o catálogo", href: hrefDe("catalogo") }}
    data-teste="dd-nao-encontrado"
  />`;
}

function Carregando() {
  return html`<div class="dd-carregando" role="status" data-teste="dd-carregando">
    <span class="so-leitor">Carregando a análise</span>
    <${Esqueleto} largura="40%" altura="26px" />
    <${Esqueleto} largura="90%" altura="30px" />
    <${Esqueleto} altura="96px" />
    <${Esqueleto} altura="180px" />
    <${Esqueleto} altura="88px" />
    <${Esqueleto} altura="88px" />
  </div>`;
}

/* ------------------------------------------------------------------ análise */

function Secao({ titulo, referencia, children, ...resto }) {
  return html`<section class="dd-secao" ...${resto}>
    <h2 class="titulo-secao" tabindex="-1" ref=${referencia}>${titulo}</h2>
    ${children}
  </section>`;
}

/** Aviso de que edital ou matrícula ficaram de fora, com o caminho para anexar e refazer. */
function AnaliseLimitada({ doc, aoRefazer }) {
  const limitada = analiseLimitada(doc);
  if (!limitada) return null;
  const { titulo, nomes, verbo, soAnuncio } = limitada;
  const inicio = soAnuncio ? `${nomes.charAt(0).toUpperCase()}${nomes.slice(1)} ${verbo}. O que está abaixo vem só do texto do anúncio. ` : "";
  return html`<div class="dd-limitada" data-teste="analise-limitada">
    <${Icone} nome="alerta" tamanho=${22} />
    <div>
      <h2 class="dd-limitada-titulo">${titulo}</h2>
      <p>
        ${inicio}Baixe ${nomes} no site do leiloeiro ou no cartório${aoRefazer ? " e anexe ao novo pedido: a análise é refeita com os documentos." : "."}
      </p>
      ${aoRefazer
        ? html`<${Botao} variante="secundario" tamanho="pequeno" icone="mais" onClick=${aoRefazer} data-teste="anexar-e-refazer">Anexar documentos e refazer<//>`
        : null}
    </div>
  </div>`;
}

function Analise({ id, doc, imovel, informado, pedido, situacao }) {
  const { dados, acoes } = usarEstado();
  const { catalogo: regras } = usarRegras();
  const [memorandoAberto, definirMemorando] = useState(false);
  const marcos = useRef({});

  const semaforo = semaforoInfo(doc.parecer.semaforo);
  const grupos = agruparAchados(doc.achados);
  const totalAchados = grupos.reduce((soma, g) => soma + g.itens.length, 0);
  const aConfirmar = totalAConfirmar(doc.achados);
  const fatos = fatosDaAnalise(doc, imovel);
  const custos = linhasDeCusto(doc.custos);
  const limites = limitesAgrupados(doc);
  const temMemorando = ehTexto(doc.memorando_md);
  const aprofundada = doc.nivel === "aprofundada";
  const naFila = situacao === "pendente" || situacao === "em_andamento";
  const pedir = (nivel) => acoes.abrirFolha("pedir-dd", { id, nivel });

  const marco = (nome) => (el) => {
    marcos.current[nome] = el;
  };
  const irPara = (nome) => {
    if (nome === "memorando") definirMemorando(true);
    const el = marcos.current[nome];
    if (!el) return;
    const suave = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.focus({ preventScroll: true });
    el.scrollIntoView({ block: "start", behavior: suave ? "smooth" : "auto" });
  };
  const atalhos = [
    ["achados", `Achados (${totalAchados})`, totalAchados > 0],
    ["fatos", "Fatos", fatos.length > 0],
    ["checklist", "Checklist", true],
    ["custos", "Custos", custos !== null],
    ["memorando", "Memorando", temMemorando],
    ["limites", "Limites", true],
  ].filter(([, , mostrar]) => mostrar);

  return html`<article class="dd-analise" data-teste="dd-analise">
    <${FaixaDoPedido} pedido=${pedido} situacao=${situacao} />
    ${doc.exemplo === true
      ? html`<p class="faixa faixa-ouro" data-teste="dd-exemplo"><${Icone} nome="info" tamanho=${20} /><span>Análise fictícia, para demonstração.</span></p>`
      : null}
    <section class=${`dd-parecer dd-parecer-${semaforo.tom}`} aria-label="Parecer" data-teste="parecer">
      <p class="dd-parecer-selos">
        <${Selo} tom=${semaforo.tom} icone=${semaforo.icone} classe="dd-semaforo" data-teste="semaforo">${semaforo.rotulo}<//>
        <${Selo} tom="contorno" data-teste="nivel">${rotuloNivel(doc.nivel)}<//>
      </p>
      ${ehTexto(doc.parecer.titulo) ? html`<h2 class="dd-parecer-titulo">${doc.parecer.titulo}</h2>` : null}
      ${ehTexto(doc.parecer.resumo) ? html`<p class="dd-parecer-resumo">${doc.parecer.resumo}</p>` : null}
      <p class="dd-parecer-data" data-teste="data-analise">
        ${dataNumerica(doc.gerado_em) ? `Análise de ${dataNumerica(doc.gerado_em)}` : "Data da análise não informada"}${aConfirmar ? ` · ${aConfirmar} a confirmar` : ""}
      </p>
      ${informado
        ? html`<p class="dd-parecer-data" data-teste="processo-informado">Processo informado por você: <span class="dd-numero">${informado.numero}</span>${informado.corre ? `. Onde corre, por esse número: ${informado.corre}.` : ""}</p>`
        : null}
    </section>

    <${AnaliseLimitada} doc=${doc} aoRefazer=${imovel && !naFila ? () => pedir(aprofundada ? "aprofundada" : "automatica") : null} />

    <nav class="dd-atalhos" aria-label="Partes da análise">
      ${atalhos.map(([nome, rotulo]) => html`<${Chip} key=${nome} onClick=${() => irPara(nome)} data-teste=${`ir-${nome}`}>${rotulo}<//>`)}
    </nav>

    <${Secao} titulo="O que foi lido e consultado"><${Fontes} fontes=${fontesAgrupadas(doc)} /><//>

    <${Secao} titulo="Achados" referencia=${marco("achados")} data-teste="secao-achados">
      ${totalAchados
        ? html`<${Achados} grupos=${grupos} origemDe=${(a) => procedenciaDoAchado(a, imovel, regras)} />${regras ? html`<${AvisoCatalogo} catalogo=${regras} />` : null}`
        : html`<p class="dd-ausente" data-teste="sem-achados">Nenhum achado registrado. Isso não quer dizer que não há risco: confira acima o que ficou sem ler.</p>`}
    <//>

    ${fatos.length ? html`<${Secao} titulo="Fatos apurados" referencia=${marco("fatos")}><${Fatos} linhas=${fatos} soAnuncio=${fatosSoDoAnuncio(doc)} comInformado=${processoInformado(doc)} /><//>` : null}

    <${Secao} titulo="Checklist antes do lance" referencia=${marco("checklist")} data-teste="secao-checklist">
      <${Checklist} id=${id} checklist=${doc.checklist} imovel=${imovel} />
    <//>

    ${custos ? html`<${Secao} titulo="Custos estimados" referencia=${marco("custos")}><${Custos} custos=${custos} /><//>` : null}

    ${temMemorando
      ? html`<${Secao} titulo="Memorando" referencia=${marco("memorando")} data-teste="secao-memorando">
          <${Memorando} doc=${{ ...doc, id }} aberto=${memorandoAberto} aoAlternar=${() => definirMemorando(!memorandoAberto)} />
        <//>`
      : null}

    <${Secao} titulo="Limites e data de corte" referencia=${marco("limites")} data-teste="limites">
      ${limites.length
        ? html`<ul class="dd-limites">${limites.map((l, n) => html`<li key=${n}>${l}</li>`)}</ul>`
        : html`<p class="dd-ausente">A análise não declarou os próprios limites.</p>`}
      <p class="dd-corte" data-teste="data-corte">${ehTexto(doc.data_corte) ? doc.data_corte : "Data de corte não informada."}</p>
      <p class="dd-rodape">Apoio à decisão. Não substitui a leitura do edital, da matrícula atualizada e dos autos.</p>
    <//>

    ${naFila
      ? null
      : imovel
        ? html`<div class="dd-acoes" data-teste="dd-acoes">
            ${aprofundada ? null : html`<${Botao} largo icone="escudo" onClick=${() => pedir("aprofundada")} data-teste="pedir-aprofundada">Pedir análise aprofundada<//>`}
            <${Botao} largo variante="secundario" icone="atualizar" onClick=${() => pedir(aprofundada ? "aprofundada" : "automatica")} data-teste="pedir-nova">Pedir nova análise<//>
          </div>`
        : dados.fase === "ok"
          ? html`<p class="dd-rodape" data-teste="sem-novo-pedido">O imóvel saiu dos dados: não dá para pedir nova análise por aqui.</p>`
          : null}
  </article>`;
}

/* ------------------------------------------------------------------ tela */

function LinhaDoImovel({ id, imovel, resumo, temAnalise }) {
  const { dados } = usarEstado();
  const nome = imovel ? tituloCurto(imovel) : resumo?.titulo;
  if (imovel) {
    return html`<a class="dd-imovel" href=${hrefDe("imovel", id)} data-teste="dd-imovel"><span>${nome}</span><${Icone} nome="seta-direita" tamanho=${18} /></a>`;
  }
  if (dados.fase !== "ok") return ehTexto(nome) ? html`<p class="dd-imovel"><span>${nome}</span></p>` : null;
  const link = atributosLinkExterno(resumo?.url);
  // O título guardado costuma trazer o município; só acrescenta quando faltar.
  const local = ehTexto(resumo?.municipio) && !String(nome ?? "").includes(resumo.municipio) ? resumo.municipio : "";
  return html`<div class="dd-saiu" data-teste="dd-saiu">
    <p><strong>${[nome, local].filter(ehTexto).join(", ") || "Imóvel sem resumo guardado"}</strong></p>
    <p>Este imóvel não está mais nos dados coletados.${temAnalise ? " A análise abaixo é a que ficou guardada." : ""}</p>
    ${link ? html`<a class="ref-link" ...${link}>Abrir o anúncio original<${Icone} nome="link-externo" tamanho=${16} /></a>` : null}
  </div>`;
}

export default function TelaDd({ id: idDaRota }) {
  const { dados, catalogo, banco } = usarEstado();
  // Endereço de um anúncio que a coleta reuniu a outro: vale o registro atual.
  const id = dados.porId.get(idDaRota)?.id ?? idDaRota;
  const { doc, sincronizada } = usarDocumento("dd", id);
  const { doc: pedido, sincronizada: pedidosProntos } = usarDocumento("dd_pedidos", id);
  const imovel = dados.porId.get(id);
  const visto = comProcessoInformado(imovel, pedido);
  const informado = visto?.processo_informado ? { numero: visto.processo_informado, corre: visto.ramo_informado ? justicaDe(visto) : "" } : null;
  const situacao = situacaoDd(pedido, doc);
  const valida = analiseValida(doc);
  const pronto = sincronizada && pedidosProntos;

  let corpo;
  if (valida) corpo = html`<${Analise} id=${id} doc=${doc} imovel=${visto} informado=${informado} pedido=${pedido} situacao=${situacao} />`;
  else if (doc && situacao !== "pendente" && situacao !== "em_andamento") {
    corpo = html`<${EstadoVazio} icone="alerta" titulo="Não foi possível ler esta análise" texto="O resultado guardado está incompleto."
      acao=${{ rotulo: "Ver o imóvel", href: hrefDe("imovel", id), variante: "secundario" }} data-teste="dd-ilegivel" />`;
  } else if (!pronto && !pedido) {
    corpo = banco.desatualizado
      ? html`<${EstadoVazio} icone="alerta" titulo="Não foi possível consultar as análises" texto="Seu banco de dados não respondeu. Quando a conexão voltar, a análise aparece aqui."
          acao=${{ rotulo: "Ver o imóvel", href: hrefDe("imovel", id), variante: "secundario" }} data-teste="dd-sem-conexao" />`
      : html`<${Carregando} />`;
  } else corpo = html`<${SemAnalise} id=${id} imovel=${imovel} informado=${informado} pedido=${pedido} situacao=${situacao} />`;

  const resumo = pedido?.resumo?.titulo ? pedido.resumo : catalogo.get(id)?.resumo;
  const mostrarImovel = imovel || valida || pedido;
  return html`<${TopoTela} titulo="Análise do imóvel" voltarPara=${`imovel-${id}`} />
    ${mostrarImovel ? html`<${LinhaDoImovel} id=${id} imovel=${imovel} resumo=${resumo} temAnalise=${valida} />` : null}
    ${corpo}`;
}
