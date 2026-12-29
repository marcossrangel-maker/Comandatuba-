/**
 * Folha do item do catálogo: etapa, lance máximo, anotações e a lista "Antes do lance". Tudo se salva sozinho.
 * Abra com acoes.abrirFolha("catalogo-item", { id, foco }), foco: "etapa" | "lance" | "checklist" (opcional).
 */
import { html, useEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { ETAPAS, moeda, rotuloEtapa } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Campo } from "../../ui/Campo.js";
import { Chip } from "../../ui/Chip.js";
import { Contagem } from "../../ui/Contagem.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Folha } from "../../ui/Folha.js";
import { Icone } from "../../ui/icones.js";
import { Marcacao } from "../../ui/Interruptor.js";
import { AvisoCatalogo } from "../../ui/Referencias.js";
import { Selo } from "../../ui/Selo.js";
import { itensDoChecklist, progresso, textoDaData, textoDaOrigem } from "./agenda.js";
import { usarCampoAutomatico } from "./usarCampoAutomatico.js";
import { usarItens } from "./usarItens.js";

const SITUACOES = { salvando: "Salvando", salvo: "Salvo", erro: "Não salvo" };
const LIMITE_NOTAS = 8000;

const ESTADO_NA_ANALISE = {
  feito: { rotulo: "Conferido na análise", tom: "ok", icone: "check" },
  problema: { rotulo: "Problema apontado na análise", tom: "critico", icone: "alerta" },
  nao_aplicavel: { rotulo: "Não se aplica, segundo a análise", tom: "contorno", icone: "info" },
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
  const { acoes, banco } = usarEstado();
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
    if (temConteudo(item.doc)) acoes.abrirFolha("catalogo-remover", { id: item.id, titulo: item.titulo });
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
      analise=${resultados.find((d) => d.id === item.id) ?? null}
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
      if (foco === "checklist") alvo.scrollIntoView({ block: "start" });
    }, 80);
    return () => clearTimeout(relogio);
  }, []);

  const minimo = moeda(sit.lance);
  const rotuloMinimo = item.imovel?.modalidade === "venda_direta" ? "Preço de venda" : "Lance mínimo";
  const abaixo = sit.status === "aberto" && lance.valor !== null && sit.lance !== null && lance.valor < sit.lance;
  const ajudaLance = minimo
    ? `${rotuloMinimo}${item.origem === "resumo" ? " da última coleta" : ""}: ${minimo}.${abaixo ? " Seu limite está abaixo." : ""}`
    : `${rotuloMinimo} não informado.`;
  const site = atributosLinkExterno(item.url);
  const data = textoDaData(item);
  const origem = textoDaOrigem(item);

  return html`<div class="catalogo-folha" ref=${raiz}>
    <section class="catalogo-folha-resumo">
      <p class="catalogo-folha-data">${data ? html`<span>${data}</span>` : null}<${Contagem} urgencia=${sit.urgencia} /></p>
      ${origem ? html`<p class="catalogo-folha-apoio">${origem}</p>` : null}
      <p class="catalogo-folha-links">
        <a class="catalogo-folha-link" href=${hrefDe("imovel", item.id)} data-teste="catalogo-ver-imovel">Ver o imóvel<${Icone} nome="seta-direita" tamanho=${18} /></a>
        ${site ? html`<a class="catalogo-folha-link" ...${site}>Site do leilão<${Icone} nome="link-externo" tamanho=${16} /></a>` : null}
      </p>
    </section>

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
    </section>

    <section class="catalogo-folha-secao">
      <h3 class="titulo-secao">Limite e anotações</h3>
      <${Campo}
        id="catalogo-lance-max"
        rotulo="Meu lance máximo"
        tipo="dinheiro"
        valor=${lance.valor}
        aoMudar=${lance.mudar}
        onBlur=${lance.salvar}
        ajuda=${ajudaLance}
        data-teste="catalogo-lance-max"
      />
      <div class="campo">
        <label class="campo-rotulo" for="catalogo-campo-notas">Anotações</label>
        <textarea
          id="catalogo-campo-notas"
          class="catalogo-notas"
          rows="4"
          maxlength=${LIMITE_NOTAS}
          value=${notas.valor}
          onInput=${(e) => notas.mudar(e.target.value)}
          onBlur=${notas.salvar}
          data-teste="catalogo-notas"
        />
      </div>
    </section>

    <${Checklist} item=${item} regras=${regras} analise=${analise} aoMarcar=${(checklist) => gravarJa({ checklist })} />
  </div>`;
}

function Checklist({ item, regras, analise, aoMarcar }) {
  const marcas = item.doc.checklist ?? {};
  const itens = itensDoChecklist(regras.catalogo, item.imovel?.modalidade, analise);
  const { feitos, total } = progresso(itens, marcas);
  return html`<section class="catalogo-folha-secao" data-teste="catalogo-lista-antes">
    <div class="catalogo-checklist-topo">
      <h3 class="titulo-secao catalogo-checklist-titulo" tabindex="-1">Antes do lance</h3>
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
    ${itens.length && !item.imovel?.modalidade
      ? html`<p class="catalogo-folha-apoio">Modalidade do leilão não informada: a lista mostra todos os itens.</p>`
      : null}
    <ul class="catalogo-checklist">
      ${itens.map(
        (i) => html`<${Conferencia}
          key=${i.id}
          item=${i}
          marcado=${marcas[i.id] === true}
          aoMudar=${(v) => aoMarcar({ ...marcas, [i.id]: v })}
        />`,
      )}
    </ul>
    ${itens.length ? html`<${AvisoCatalogo} catalogo=${regras.catalogo} />` : null}
  </section>`;
}

/** Um item de conferência. Marcado, mostra só o título: sobra à vista o que falta fazer. */
function Conferencia({ item, marcado, aoMudar }) {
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
                ${link
                  ? html`<a class="catalogo-folha-link" ...${link}>Abrir a consulta<span class="so-leitor">: ${item.titulo}</span><${Icone} nome="link-externo" tamanho=${16} /></a>`
                  : null}
                ${link && item.url_confirmada === false
                  ? html`<p class="catalogo-conferencia-alerta" data-teste="catalogo-url-nao-confirmada">
                      Endereço ainda não conferido: veja se é o site oficial antes de informar dados.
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
    <p>${dados?.titulo ?? "O imóvel"} sai da sua lista, com a etapa, o lance máximo, as anotações e o checklist.</p>
  <//>`;
}
