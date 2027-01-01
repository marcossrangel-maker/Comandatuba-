/**
 * Folha do item do catálogo: etapa, lance máximo, anotações e o checklist antes do lance. Tudo se salva sozinho.
 * Abra com acoes.abrirFolha("catalogo-item", { id, foco }), foco: "etapa" | "lance" | "checklist" (opcional).
 * "checklist" abre com as anotações e a lista à vista.
 */
import { html, useEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { documentoDoImovel } from "../../nucleo/reunidos.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { ETAPAS, juntarValores, moeda, nomeDoLimite, rotuloEtapa, rotuloModalidade, rotuloPraca, rotuloSinal } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Campo } from "../../ui/Campo.js";
import { Chip } from "../../ui/Chip.js";
import { Contagem } from "../../ui/Contagem.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Folha } from "../../ui/Folha.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { Marcacao } from "../../ui/Interruptor.js";
import { AvisoCatalogo } from "../../ui/Referencias.js";
import { Selo } from "../../ui/Selo.js";
import { itensDoChecklist, pracaNumerada, progresso, textoDaData, textoDaLista, textoDaOrigem, textoDaOutraData, textoDoLanceMenor } from "./agenda.js";
import { AvisoDeData, AvisoDeLance } from "./pecas.js";
import { textoDaEtapa, textoDoQueFaltaConferir } from "./pendencias.js";
import { classes } from "../../ui/util.js";
import { usarCampoAutomatico } from "../../ui/usarCampoAutomatico.js";
import { eventoDoPrazo } from "../detalhe/calculos.js";
import { usarLembrete } from "../detalhe/usarLembrete.js";
import { usarItens } from "./usarItens.js";

const SITUACOES = { salvando: "Salvando", salvo: "Salvo", erro: "Não salvo" };
const LIMITE_NOTAS = 8000;

const ESTADO_NA_ANALISE = {
  feito: { rotulo: "Conferido na análise", tom: "ok", icone: "check" },
  problema: { rotulo: "Problema apontado na análise", tom: "critico", icone: "alerta" },
  nao_aplicavel: { rotulo: "Não se aplica, segundo a análise", tom: "contorno", icone: "info" },
};

const TERMO_DA_MODALIDADE = {
  judicial: "leilao_judicial",
  extrajudicial: "leilao_extrajudicial",
  venda_direta: "venda_direta",
  licitacao: "licitacao",
};

/** Há algo que se perderia ao remover: nesse caso a remoção pede confirmação. */
function temConteudo(doc) {
  return Boolean(
    (typeof doc.notas === "string" && doc.notas.trim()) ||
      typeof doc.lance_max === "number" ||
      Object.values(doc.checklist ?? {}).some((v) => v === true),
  );
}

export function FolhaItem({ dados, aoFechar, inerte }) {
  const { acoes, banco, dados: { porId } } = usarEstado();
  const { itens, regras, resultados } = usarItens();
  const [situacao, definirSituacao] = useState(null);
  const item = itens.find((i) => i.id === dados?.id) ?? null;
  // Lido por gravações atrasadas: um item removido não pode voltar por causa de um campo ainda aberto.
  const existe = useRef(false);
  existe.current = item !== null;

  if (!item) {
    return html`<${Folha} titulo="Imóvel" aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-catalogo-item"
      rodape=${html`<${Botao} onClick=${aoFechar}>Fechar<//>`}>
      <p>${banco.pronto ? "Este imóvel não está mais no seu catálogo." : "Abrindo o seu catálogo..."}</p>
    <//>`;
  }

  const gravar = (parcial) => (existe.current ? acoes.atualizarCatalogo(item.id, parcial) : Promise.resolve({ ok: true }));
  const remover = () => {
    if (temConteudo(item.doc)) acoes.abrirFolha("catalogo-remover", { id: item.id, titulo: item.titulo, modalidade: item.modalidade });
    else {
      acoes.alternarCatalogo({ id: item.id });
      aoFechar();
    }
  };

  return html`<${Folha}
    titulo=${item.titulo}
    aoFechar=${aoFechar}
    inerte=${inerte}
    cheia
    idTeste="folha-catalogo-item"
    acao=${html`<span class="catalogo-situacao" role="status" data-teste="catalogo-situacao">${SITUACOES[situacao] ?? ""}</span>`}
    rodape=${html`<${Botao} variante="perigo" icone="lixeira" onClick=${remover} data-teste="catalogo-remover">Remover<//>
      <${Botao} onClick=${aoFechar} data-teste="catalogo-pronto">Pronto<//>`}
  >
    <${Formulario}
      key=${item.id}
      item=${item}
      foco=${dados?.foco}
      gravar=${gravar}
      aoMudarSituacao=${definirSituacao}
      regras=${regras}
      analise=${documentoDoImovel(resultados, item.id, porId)}
    />
  <//>`;
}

function Formulario({ item, foco, gravar, aoMudarSituacao, regras, analise }) {
  const { doc, sit } = item;
  const raiz = useRef(null);
  const lance = usarCampoAutomatico({
    chave: `catalogo-lance-${item.id}`,
    valor: item.lanceMax,
    gravar: (v) => gravar({ lance_max: v }),
    aoMudarSituacao,
  });
  const notas = usarCampoAutomatico({
    chave: `catalogo-notas-${item.id}`,
    valor: typeof doc.notas === "string" ? doc.notas : "",
    gravar: (v) => gravar({ notas: v }),
    aoMudarSituacao,
  });

  const gravarJa = async (parcial) => {
    aoMudarSituacao("salvando");
    const r = await gravar(parcial);
    aoMudarSituacao(r.ok ? "salvo" : "erro");
  };

  // Vai para a parte pedida depois que a folha recebeu o foco e terminou de subir.
  useEffect(() => {
    if (foco !== "lance" && foco !== "checklist") return undefined;
    const relogio = setTimeout(() => {
      const alvo = raiz.current?.querySelector(foco === "lance" ? "#catalogo-lance-max" : ".catalogo-checklist-titulo");
      if (!alvo) return;
      alvo.focus({ preventScroll: true });
      if (foco === "checklist") raiz.current.querySelector(".catalogo-folha-notas")?.scrollIntoView({ block: "start" });
    }, 80);
    return () => clearTimeout(relogio);
  }, []);

  const minimo = moeda(sit.lance);
  const rotuloMinimo = item.modalidade === "venda_direta" ? "Preço de venda" : "Lance mínimo";
  // Vale o máximo já gravado: a frase não muda a cada algarismo digitado no campo abaixo.
  const sobreAEtapa = textoDaEtapa({ etapa: item.etapa, aberto: sit.status === "aberto", modalidade: item.modalidade, lanceMax: item.lanceMax, lance: sit.lance });
  const naoAlcanca = item.etapa === "aprovado" && item.pendencias.some((p) => p.tipo === "abaixo");
  const aConferir = textoDoQueFaltaConferir(item);
  const abaixo = sit.status === "aberto" && lance.valor !== null && sit.lance !== null && lance.valor < sit.lance;
  const ajudaLance = minimo
    ? `${rotuloMinimo}${item.origem === "resumo" ? " da última coleta" : ""}: ${minimo}.${abaixo ? " Seu limite está abaixo." : ""}`
    : `${rotuloMinimo} não informado.`;
  const site = atributosLinkExterno(item.url);
  const outroAnuncio = atributosLinkExterno(item.prazo.divergente?.url);
  // O lance menor costuma estar no mesmo anúncio da outra data: um endereço só, um link só.
  const comLanceMenor = item.outroLance && item.outroLance.url !== item.prazo.divergente?.url ? atributosLinkExterno(item.outroLance.url) : null;
  const data = textoDaData(item);
  const origem = textoDaOrigem(item);

  return html`<div class="catalogo-folha" ref=${raiz}>
    <section class="catalogo-folha-resumo">
      <p class="catalogo-folha-data">${data ? html`<span>${data}</span>` : null}<${Contagem} urgencia=${item.prazo.urgencia} /></p>
      <${Evento} item=${item} />
      <${AvisoDeData} texto=${textoDaOutraData(item)} />
      <${AvisoDeLance} texto=${textoDoLanceMenor(item)} />
      ${origem ? html`<p class="catalogo-folha-apoio">${origem}</p>` : null}
      <p class="catalogo-folha-links">
        <a class="catalogo-folha-link" href=${hrefDe("imovel", item.id)} data-teste="catalogo-ver-imovel">Ver o imóvel<${Icone} nome="seta-direita" tamanho=${18} /></a>
        ${site ? html`<a class="catalogo-folha-link" ...${site}>Site do leilão<${Icone} nome="link-externo" tamanho=${16} /></a>` : null}
        ${outroAnuncio ? html`<a class="catalogo-folha-link" ...${outroAnuncio} data-teste="catalogo-outro-anuncio">Ver o outro anúncio<${Icone} nome="link-externo" tamanho=${16} /></a>` : null}
        ${comLanceMenor ? html`<a class="catalogo-folha-link" ...${comLanceMenor} data-teste="catalogo-anuncio-menor">Ver o anúncio com lance menor<${Icone} nome="link-externo" tamanho=${16} /></a>` : null}
        ${item.imovel && sit.status === "aberto" && item.prazo.iso ? html`<${Calendario} item=${item} />` : null}
      </p>
    </section>

    <${Atencao} item=${item} />

    <section class="catalogo-folha-secao">
      <h3 class="titulo-secao" id="catalogo-rotulo-etapa">Etapa</h3>
      <div class="chips" role="group" aria-labelledby="catalogo-rotulo-etapa">
        ${ETAPAS.map(
          (etapa) => html`<${Chip}
            key=${etapa}
            ativo=${etapa === item.etapa}
            onClick=${() => {
              if (etapa !== item.etapa) gravarJa({ etapa });
            }}
            data-teste=${`etapa-${etapa}`}
            >${rotuloEtapa(etapa)}<//
          >`,
        )}
      </div>
      <div class="catalogo-folha-etapa" role="status">
        <p class=${classes("catalogo-folha-apoio", naoAlcanca && "catalogo-folha-alerta")} data-teste="catalogo-sobre-etapa">${juntarValores(sobreAEtapa)}</p>
        ${aConferir ? html`<p class="catalogo-folha-apoio" data-teste="catalogo-a-conferir">${aConferir}</p>` : null}
      </div>
    </section>

    <section class="catalogo-folha-secao">
      <h3 class="titulo-secao">Limite</h3>
      <${Campo}
        id="catalogo-lance-max"
        rotulo=${nomeDoLimite(item).rotulo}
        tipo="dinheiro"
        valor=${lance.valor}
        aoMudar=${lance.mudar}
        onBlur=${lance.salvar}
        ajuda=${ajudaLance}
        data-teste="catalogo-lance-max"
      />
    </section>

    <section class="catalogo-folha-secao catalogo-folha-notas">
      <h3 class="titulo-secao"><label for="catalogo-campo-notas">Anotações</label></h3>
      <textarea
        id="catalogo-campo-notas"
        class="campo-area"
        rows="3"
        maxlength=${LIMITE_NOTAS}
        value=${notas.valor}
        placeholder="Visita, conversas, dúvidas para o leiloeiro..."
        onInput=${(e) => notas.mudar(e.target.value)}
        onBlur=${notas.salvar}
        data-teste="catalogo-notas"
      />
    </section>

    <${Checklist} item=${item} regras=${regras} analise=${analise} aoMarcar=${(checklist) => gravarJa({ checklist })} />
  </div>`;
}

/**
 * A data da folha na agenda da pessoa, com o mesmo arquivo da página do imóvel. Onde não dá para salvar arquivo, ou
 * depois da primeira tentativa, aparece também a cópia de data e link.
 */
function Calendario({ item }) {
  const { agora } = usarEstado();
  const { baixa, adicionar, copiar } = usarLembrete({ imovel: item.imovel, ...eventoDoPrazo(item.sit, item.prazo), agora });
  const [tentou, definirTentou] = useState(false);
  const aoAdicionar = async () => {
    await adicionar();
    definirTentou(true);
  };
  return html`${baixa
    ? html`<button type="button" class="catalogo-folha-link" onClick=${aoAdicionar} data-teste="catalogo-calendario">Adicionar ao calendário<${Icone} nome="calendario" tamanho=${18} /></button>`
    : null}
  ${!baixa || tentou
    ? html`<button type="button" class="catalogo-folha-link" onClick=${copiar} data-teste="catalogo-copiar-data">Copiar data e link<${Icone} nome="copiar" tamanho=${18} /></button>`
    : null}`;
}

/** "Leilão judicial, 2ª praça", com a explicação de cada termo a um toque. */
function Evento({ item }) {
  const termo = TERMO_DA_MODALIDADE[item.modalidade];
  if (!termo) return null;
  // Com a data de outro anúncio, a praça deste não descreve a data mostrada.
  // Venda direta não tem praça, mesmo quando a fonte numera a data.
  const temPraca = item.modalidade !== "venda_direta" && item.sit.status === "aberto" && !item.prazo.divergente;
  const praca = temPraca ? rotuloPraca(pracaNumerada(item)?.n) : "";
  return html`<p class="catalogo-folha-apoio">
    <${Termo} id=${termo}>${rotuloModalidade(item.modalidade)}<//>${praca ? html`, <${Termo} id="praca">${praca.toLowerCase()}<//>` : null}
  </p>`;
}

/** Pontos de atenção do anúncio: cada um abre a explicação e a base legal. */
function Atencao({ item }) {
  const { acoes } = usarEstado();
  if (!item.sinais.length) return null;
  return html`<section class="catalogo-folha-secao" data-teste="catalogo-atencao">
    <h3 class="titulo-secao">Pontos de atenção</h3>
    <div class="chips">
      ${item.sinais.map(
        (sinal) => html`<${Chip} key=${sinal} icone="alerta" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("regra", { sinal, imovel: item.id })} data-teste=${`atencao-${sinal}`}
          >${rotuloSinal(sinal).curto}<//
        >`,
      )}
    </div>
  </section>`;
}

function Checklist({ item, regras, analise, aoMarcar }) {
  const { acoes } = usarEstado();
  const marcas = item.doc.checklist ?? {};
  const itens = itensDoChecklist(regras.catalogo, item.referencia, analise);
  const criterio = textoDaLista(item.referencia);
  const { feitos, total } = progresso(itens, marcas);
  return html`<section class="catalogo-folha-secao" data-teste="catalogo-lista-antes">
    <div class="catalogo-checklist-topo">
      <h3 class="titulo-secao catalogo-checklist-titulo" tabindex="-1">Checklist antes do lance</h3>
      ${total ? html`<span class="catalogo-checklist-total" data-teste="catalogo-progresso">${feitos} de ${total}</span>` : null}
    </div>
    ${total ? html`<div class="catalogo-barra" aria-hidden="true"><span style=${{ width: `${(feitos / total) * 100}%` }} /></div>` : null}
    ${regras.fase === "carregando" ? html`<${Esqueleto} altura="120px" />` : null}
    ${regras.fase === "erro"
      ? html`<p class="faixa" data-teste="catalogo-checklist-erro">
          <${Icone} nome="alerta" tamanho=${20} />
          <span>Não foi possível carregar a lista de conferência. Suas marcações continuam guardadas. Feche e abra de novo para tentar outra vez.</span>
        </p>`
      : null}
    ${itens.length && criterio ? html`<p class="catalogo-folha-apoio" data-teste="catalogo-criterio-lista">${criterio}</p>` : null}
    <ul class="catalogo-checklist">
      ${itens.map(
        (i) => html`<${Conferencia}
          key=${i.id}
          item=${i}
          aoVerBase=${regras.catalogo?.porId.has(i.regra)
            ? () => acoes.abrirFolha("regra", { id: i.regra, imovel: item.imovel ? item.id : item.referencia })
            : null}
          marcado=${marcas[i.id] === true}
          aoMudar=${(v) => aoMarcar({ ...marcas, [i.id]: v })}
        />`,
      )}
    </ul>
    ${itens.length ? html`<${AvisoCatalogo} catalogo=${regras.catalogo} />` : null}
  </section>`;
}

/** Um item de conferência. Marcado, mostra só o título: sobra à vista o que falta fazer. */
function Conferencia({ item, marcado, aoMudar, aoVerBase }) {
  const link = atributosLinkExterno(item.url);
  const daAnalise = ESTADO_NA_ANALISE[item.estado];
  return html`<li class="catalogo-conferencia" data-teste="catalogo-conferencia" data-id=${item.id}>
    <${Marcacao} rotulo=${item.titulo} ajuda=${marcado ? undefined : item.por_que} marcado=${marcado} aoMudar=${aoMudar} />
    ${marcado && item.estado !== "problema"
      ? null
      : html`<div class="catalogo-conferencia-apoio">
          ${daAnalise ? html`<p><${Selo} tom=${daAnalise.tom} icone=${daAnalise.icone}>${daAnalise.rotulo}<//></p>` : null}
          ${item.nota ? html`<p>${item.nota}</p>` : null}
          ${marcado
            ? null
            : html`${item.onde ? html`<p><span class="catalogo-conferencia-rotulo">Onde: </span>${item.onde}</p>` : null}
                ${item.precisa ? html`<p><span class="catalogo-conferencia-rotulo">Tenha em mãos: </span>${item.precisa}</p>` : null}
                ${item.base
                  ? html`<p data-teste="catalogo-base"><span class="catalogo-conferencia-rotulo">Dispositivo: </span>${item.base}</p>`
                  : null}
                ${link && item.url_confirmada === false
                  ? html`<p data-teste="catalogo-url-nao-confirmada">
                      O link abaixo leva a <strong>${new URL(link.href).hostname}</strong>. Antes de informar dados, veja no navegador se o endereço é do próprio órgão
                      (termina em .gov.br ou .jus.br) ou do operador oficial dos cartórios.
                    </p>`
                  : null}
                ${link || aoVerBase
                  ? html`<p class="catalogo-conferencia-links">
                      ${link
                        ? html`<a class="catalogo-folha-link" ...${link} data-teste="catalogo-consulta">Abrir a consulta<span class="so-leitor">: ${item.titulo}</span><${Icone} nome="link-externo" tamanho=${16} /></a>`
                        : null}
                      ${aoVerBase
                        ? html`<button type="button" class="catalogo-folha-link" aria-haspopup="dialog" onClick=${aoVerBase} data-teste="catalogo-base-legal">Ver base legal<span class="so-leitor">: ${item.titulo}</span></button>`
                        : null}
                    </p>`
                  : null}`}
        </div>`}
  </li>`;
}

export function FolhaRemover({ dados, aoFechar, inerte }) {
  const { acoes } = usarEstado();
  const confirmar = () => {
    acoes.alternarCatalogo({ id: dados.id });
    acoes.fecharFolhas();
  };
  return html`<${Folha}
    titulo="Remover do catálogo?"
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-catalogo-remover"
    rodape=${html`<${Botao} variante="secundario" onClick=${aoFechar}>Cancelar<//>
      <${Botao} variante="perigo" classe="catalogo-confirmar" onClick=${confirmar} data-teste="catalogo-confirmar-remocao">Remover<//>`}
  >
    <p>${dados?.titulo ?? "O imóvel"} sai da sua lista, com a etapa, o ${nomeDoLimite(dados?.modalidade).nome}, as anotações e o checklist.</p>
  <//>`;
}
