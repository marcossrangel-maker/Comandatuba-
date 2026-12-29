/**
 * Seção "Quanto custa de verdade": lance, custos do catálogo de regras, total, limite e parcelamento.
 * As contas são de dominio/custos.js; itens, percentuais, limites e notas vêm de catalogo.custos.
 */
import { html, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { usarRegras } from "../../nucleo/regras.js";
import { situacao } from "../../dominio/imovel.js";
import { moeda, plural } from "../../dominio/formato.js";
import { calcularCustos, lanceParaTotal, simularParcelamento } from "../../dominio/custos.js";
import { AvisoCatalogo } from "../../ui/Referencias.js";
import { Botao, BotaoIcone } from "../../ui/Botao.js";
import { Campo } from "../../ui/Campo.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Icone } from "../../ui/icones.js";
import { usarId } from "../../ui/util.js";
import { usarCampoAutomatico } from "../catalogo/usarCampoAutomatico.js";
import { enxuto, pctDaAvaliacao, rotuloDoLance } from "./calculos.js";
import { comValor, itensDaConta, lerPercentual, lerQuantidade, partesDaNota, valorEmUso } from "./custos-calculo.js";
import { alternarAcompanhamento, chaveDoLimite, usarCustosGuardados } from "./custos-guardados.js";
import { Secao } from "./Secao.js";

const pct = (v) => `${enxuto(v, 2)}%`;

/** Valor de campo guardado em `campos`: `{v}`; sem nada guardado vale o padrão. */
function usarRascunho(chave, padrao) {
  const { campos, acoes } = usarEstado();
  const guardado = campos[chave];
  return {
    valor: guardado ? guardado.v : padrao,
    mudado: Boolean(guardado) && guardado.v !== null && guardado.v !== padrao,
    mudar: (v) => acoes.guardarCampo(chave, { v }),
    restaurar: () => acoes.guardarCampo(chave, undefined),
  };
}

/* ------------------------------------------------------------------ lance */

function CampoDoLance({ imovel, lance, minimo }) {
  const rotuloMinimo = rotuloDoLance(imovel);
  const venda = imovel.modalidade === "venda_direta";
  const referencia = minimo === null ? `${rotuloMinimo} não informado.` : `${rotuloMinimo}: ${moeda(minimo)}.`;
  const abaixo = minimo !== null && lance.valor !== null && lance.valor < minimo;
  return html`<div class="detalhe-custos-lance">
    <${Campo}
      rotulo=${venda ? "Preço oferecido" : "Valor do lance"}
      tipo="dinheiro"
      valor=${lance.valor}
      aoMudar=${lance.mudar}
      onBlur=${() => {
        if (lance.valor === null) lance.restaurar();
      }}
      ajuda=${`${referencia}${abaixo ? " Seu valor está abaixo." : ""}`}
      data-teste="custos-lance"
    />
    ${lance.mudado && minimo !== null
      ? html`<${Botao} variante="fantasma" tamanho="pequeno" classe="detalhe-custos-restaurar" onClick=${lance.restaurar} data-teste="custos-lance-minimo">
          Voltar ao ${rotuloMinimo.toLowerCase()}
        <//>`
      : null}
  </div>`;
}

/* ------------------------------------------------------------------ itens */

function NotaDoItem({ nota }) {
  return partesDaNota(nota).map((p, i) =>
    p.aviso ? html`<span key=${i} class="detalhe-custo-aviso">${p.texto}</span>` : html`<span key=${i}>${p.texto}</span>`,
  );
}

function ItemDeCusto({ item, linha, valores, aoMudar, aoSair }) {
  const { acoes } = usarEstado();
  const percentual = item.tipo === "pct_lance";
  const emUso = valorEmUso(item, valores);
  // Texto em edição: deixa apagar o campo e digitar a vírgula sem que o padrão volte no meio.
  const [texto, definirTexto] = useState(null);
  const [vazio, definirVazio] = useState(false);
  const { erro } = percentual && texto !== null ? lerPercentual(texto) : { erro: "" };

  const digitar = (novo) => {
    if (percentual) {
      definirTexto(novo);
      const lido = lerPercentual(novo);
      if (!lido.erro) aoMudar(comValor(valores, item.id, lido.valor));
    } else {
      definirVazio(novo === null);
      aoMudar(comValor(valores, item.id, novo));
    }
  };
  const apoio =
    (percentual && linha) || item.nota
      ? html`${percentual && linha ? html`<strong>${moeda(linha.valor)}</strong>` : null}<${NotaDoItem} nota=${item.nota} />`
      : null;

  return html`<li class="detalhe-custo" data-teste=${`custo-${item.id}`}>
    <${Campo}
      rotulo=${item.titulo}
      tipo=${percentual ? "texto" : "dinheiro"}
      inputmode=${percentual ? "decimal" : "numeric"}
      sufixo=${percentual ? "%" : undefined}
      maxlength=${percentual ? 6 : undefined}
      valor=${percentual ? texto ?? (emUso === null ? "" : enxuto(emUso, 4)) : vazio ? null : emUso}
      aoMudar=${digitar}
      onBlur=${() => {
        definirTexto(null);
        definirVazio(false);
        aoSair();
      }}
      ajuda=${apoio}
      erro=${erro}
    />
    ${item.regra
      ? html`<${BotaoIcone}
          icone="info"
          tamanho=${22}
          rotulo=${`Entenda: ${item.titulo}`}
          onClick=${() => acoes.abrirFolha("regra", { id: item.regra })}
          data-teste=${`custo-regra-${item.id}`}
        />`
      : null}
  </li>`;
}

/* ------------------------------------------------------------------ total */

function Total({ conta, imovel, semValor }) {
  if (!conta) {
    return html`<p class="detalhe-custos-total detalhe-ausente" data-teste="custos-total">Informe o valor do lance para calcular o total.</p>`;
  }
  const comparacoes = [
    conta.adicionais > 0 ? `${moeda(conta.adicionais)} além do ${imovel.modalidade === "venda_direta" ? "preço" : "lance"} (${pct(conta.acrescimoPct)})` : "",
    conta.totalPorHa !== null ? `${moeda(conta.totalPorHa)} por hectare` : "",
    pctDaAvaliacao(conta.total, imovel.avaliacao),
  ].filter(Boolean);
  return html`<div class="detalhe-custos-total" data-teste="custos-total">
    <p class="detalhe-subtitulo">Total estimado</p>
    <p class="detalhe-custos-valor" aria-live="polite">${moeda(conta.total)}</p>
    <ul class="detalhe-custos-comparacoes">
      ${comparacoes.map((c) => html`<li key=${c}>${c}</li>`)}
    </ul>
    ${semValor
      ? html`<p class="detalhe-custos-falta" data-teste="custos-falta">
          <${Icone} nome="alerta" tamanho=${18} />
          <span>${semValor === 1 ? "1 custo ainda sem valor não entra" : `${plural(semValor, "custo", "custos")} ainda sem valor não entram`} nesta soma.</span>
        </p>`
      : null}
  </div>`;
}

/* ------------------------------------------------------------------ limite */

/** Campo ligado ao catálogo: grava sozinho. */
function LimiteGuardado({ imovel, item, existe, definirPreencher, ajuda }) {
  const { acoes } = usarEstado();
  const [estado, definirEstado] = useState(null);
  const limite = usarCampoAutomatico({
    chave: `catalogo-lance-${imovel.id}`,
    valor: typeof item.lance_max === "number" ? item.lance_max : null,
    // Gravação atrasada não pode recriar um item que acabou de sair do catálogo.
    gravar: (v) => (existe.current ? acoes.atualizarCatalogo(imovel.id, { lance_max: v }) : Promise.resolve({ ok: true })),
    aoMudarSituacao: definirEstado,
  });
  definirPreencher.current = limite.mudar;
  const dizer = { salvando: "Salvando", salvo: "Salvo no catálogo", erro: "Não foi salvo. Saia do campo para tentar de novo." };
  return html`<${CampoDoLimite} valor=${limite.valor} aoMudar=${limite.mudar} onBlur=${limite.salvar} ajuda=${ajuda(limite.valor)} />
    <p class="texto-apoio detalhe-custos-salvo" role="status" data-teste="limite-situacao">${dizer[estado] ?? ""}</p>`;
}

/** Sem acompanhar: o valor espera o toque em "Acompanhar e guardar". */
function LimiteSolto({ imovel, definirPreencher, ajuda }) {
  const estado = usarEstado();
  const limite = usarRascunho(chaveDoLimite(imovel.id), null);
  definirPreencher.current = limite.mudar;
  return html`<${CampoDoLimite} valor=${limite.valor} aoMudar=${limite.mudar} ajuda=${ajuda(limite.valor)} />
    ${limite.valor !== null
      ? html`<${Botao} variante="secundario" icone="coracao" onClick=${() => alternarAcompanhamento(estado, imovel)} data-teste="limite-acompanhar">
          Acompanhar e guardar o limite
        <//>`
      : html`<p class="texto-apoio">Para guardar o limite, o imóvel passa a ser acompanhado no catálogo.</p>`}`;
}

function CampoDoLimite({ valor, aoMudar, onBlur, ajuda }) {
  return html`<${Campo} rotulo="Meu lance máximo" tipo="dinheiro" valor=${valor} aoMudar=${aoMudar} onBlur=${onBlur} ajuda=${ajuda} data-teste="limite" />`;
}

function Limite({ imovel, minimo, conta }) {
  const { catalogo } = usarEstado();
  const item = catalogo.get(imovel.id);
  const desejado = usarRascunho(`detalhe-total-${imovel.id}`, null);
  const preencher = useRef(null);
  const existe = useRef(false);
  existe.current = Boolean(item);
  const calculado = desejado.valor ? lanceParaTotal({ totalDesejado: desejado.valor, ...conta }) : null;
  // O campo do limite é em reais inteiros: arredonda para baixo, para o total não passar do informado.
  const maximo = calculado === null ? null : Math.floor(calculado);

  const ajuda = (valor) => {
    if (!valor) return undefined;
    const total = calcularCustos({ lance: valor, ...conta });
    const abaixo = minimo !== null && valor < minimo ? ` Está abaixo do ${rotuloDoLance(imovel).toLowerCase()}.` : "";
    return `Com esse lance, o total estimado é ${moeda(total.total)}.${abaixo}`;
  };

  return html`<div class="detalhe-custos-bloco" data-teste="custos-limite">
    <h3 class="detalhe-custos-titulo">Até onde ir</h3>
    <${Campo}
      rotulo="Quanto aceito pagar no total"
      tipo="dinheiro"
      valor=${desejado.valor}
      aoMudar=${(v) => (v === null ? desejado.restaurar() : desejado.mudar(v))}
      data-teste="total-desejado"
    />
    ${desejado.valor
      ? html`<div class="detalhe-custos-resposta" role="status" data-teste="lance-para-total">
          ${maximo
            ? html`<p>
                  Para pagar no máximo ${moeda(desejado.valor)} no total, o lance máximo é <strong>${moeda(maximo)}</strong>.${minimo !== null && maximo < minimo
                    ? ` Fica abaixo do ${rotuloDoLance(imovel).toLowerCase()}, de ${moeda(minimo)}.`
                    : ""}
                </p>
                <${Botao} variante="secundario" tamanho="pequeno" onClick=${() => preencher.current?.(maximo)} data-teste="usar-calculado">Usar como meu limite<//>`
            : html`<p>Os custos com valor fixo já passam desse total. Não sobra nada para o lance.</p>`}
        </div>`
      : null}
    ${item
      ? html`<${LimiteGuardado} key="guardado" imovel=${imovel} item=${item} existe=${existe} definirPreencher=${preencher} ajuda=${ajuda} />`
      : html`<${LimiteSolto} key="solto" imovel=${imovel} definirPreencher=${preencher} ajuda=${ajuda} />`}
  </div>`;
}

/* ------------------------------------------------------------------ parcelamento */

function Parcelamento({ imovel, lance, catalogo }) {
  const { acoes } = usarEstado();
  const [aberto, definirAberto] = useState(false);
  const id = usarId("detalhe-parcelas");
  const limites = catalogo.custos.parcelamento_judicial;
  const entrada = usarRascunho(`detalhe-entrada-${imovel.id}`, String(limites.entrada_min_pct ?? "").replace(".", ","));
  const parcelas = usarRascunho(`detalhe-parcelas-${imovel.id}`, String(limites.parcelas_max ?? ""));
  const e = lerPercentual(entrada.valor);
  const p = lerQuantidade(parcelas.valor);
  const regra = catalogo.porId.get(limites.regra);
  const s = e.erro || p.erro ? null : simularParcelamento({ lance, entradaPct: e.valor, parcelas: p.valor, regra: limites });
  const erroEntrada = e.erro || (s?.problemas.includes("entrada_baixa") ? `Abaixo da entrada mínima de ${pct(s.limites.entradaMinPct)}.` : "");
  const erroParcelas = p.erro || (s?.problemas.includes("parcelas_demais") ? `Acima do máximo de ${s.limites.parcelasMax} parcelas.` : "");
  const noAnuncio =
    imovel.aceita_parcelamento === true
      ? "O anúncio informa que aceita parcelamento."
      : imovel.aceita_parcelamento === false
        ? "O anúncio informa que não aceita parcelamento."
        : "O anúncio não informa se aceita parcelamento.";

  return html`<div class="detalhe-custos-bloco detalhe-custos-parcelas" data-teste="custos-parcelamento">
    <h3 class="detalhe-custos-titulo">
      <button
        type="button"
        class="detalhe-custos-abrir"
        aria-expanded=${aberto ? "true" : "false"}
        aria-controls=${id}
        onClick=${() => definirAberto(!aberto)}
        data-teste="abrir-parcelamento"
      >
        <span>Simular pagamento parcelado</span><${Icone} nome="seta-baixo" tamanho=${22} />
      </button>
    </h3>
    <div class="detalhe-custos-bloco" id=${id} hidden=${!aberto}>
      <p class="texto-apoio">${noAnuncio}</p>
      ${regra?.resumo ? html`<p>${regra.resumo}</p>` : null}
      <div class="detalhe-custos-par">
        <${Campo} rotulo="Entrada" sufixo="%" inputmode="decimal" maxlength="6" valor=${entrada.valor} aoMudar=${entrada.mudar} erro=${erroEntrada}
          onBlur=${() => entrada.valor.trim() || entrada.restaurar()} data-teste="parcelas-entrada" />
        <${Campo} rotulo="Parcelas" inputmode="numeric" maxlength="4" valor=${parcelas.valor} aoMudar=${parcelas.mudar} erro=${erroParcelas}
          onBlur=${() => parcelas.valor.trim() || parcelas.restaurar()} data-teste="parcelas-numero" />
      </div>
      ${s
        ? html`<dl class="detalhe-linhas" data-teste="parcelas-resultado">
              <div class="detalhe-linha"><dt>Entrada (${pct(s.entradaPct)})</dt><dd>${moeda(s.entrada)}</dd></div>
              <div class="detalhe-linha"><dt>Saldo</dt><dd>${moeda(s.saldo)}</dd></div>
              <div class="detalhe-linha"><dt>${plural(s.parcelas, "parcela", "parcelas")} de</dt><dd>${moeda(s.valorParcela)}</dd></div>
            </dl>
            <p class="faixa">
              <${Icone} nome="info" tamanho=${18} />
              <span>Valor nominal, sem correção: o indexador é o da proposta ou do edital. A simulação divide só o lance, sem os outros custos.</span>
            </p>`
        : html`<p class="detalhe-ausente">${e.erro || p.erro ? "Corrija os campos acima para simular." : "Informe o valor do lance para simular."}</p>`}
      ${regra
        ? html`<${Botao} variante="secundario" onClick=${() => acoes.abrirFolha("regra", { id: regra.id })} data-teste="parcelas-regra">Regras e base legal<//>`
        : null}
    </div>
  </div>`;
}

/* ------------------------------------------------------------------ seção */

/** @param {{imovel: object, agora: number, aoTentar: () => void}} props `aoTentar` monta a seção de novo, o que refaz a carga */
export function SecaoCustos({ imovel, agora, aoTentar }) {
  const { fase, catalogo } = usarRegras();
  const minimo = situacao(imovel, agora).lance;
  const lance = usarRascunho(`detalhe-lance-${imovel.id}`, minimo);
  const { valores, mudar, salvar } = usarCustosGuardados(imovel.id);
  const custos = catalogo?.custos ?? null;

  if (!custos) {
    return html`<${Secao} titulo="Quanto custa de verdade" nome="custos">
      <${CampoDoLance} imovel=${imovel} lance=${lance} minimo=${minimo} />
      ${fase === "carregando"
        ? html`<${Esqueleto} altura="180px" />`
        : html`<p class="faixa" role="status" data-teste="custos-sem-catalogo">
              <${Icone} nome="alerta" tamanho=${20} />
              <span>As estimativas de custo não puderam ser carregadas. Por enquanto, só o lance aparece aqui.</span>
            </p>
            <div class="detalhe-acoes">
              <${Botao} variante="secundario" tamanho="pequeno" icone="atualizar" onClick=${aoTentar} data-teste="custos-tentar">Tentar de novo<//>
            </div>`}
    <//>`;
  }

  const { itens, modalidade, geral } = itensDaConta(custos, imovel.modalidade);
  const base = { custos, modalidade, valores };
  const conta = calcularCustos({ lance: lance.valor, ...base, areaHa: imovel.area_ha, avaliacao: imovel.avaliacao });
  const semValor = itens.filter((i) => valorEmUso(i, valores) === null).length;
  const editados = itens.some((i) => i.id in valores);

  return html`<${Secao} titulo="Quanto custa de verdade" nome="custos">
    <${CampoDoLance} imovel=${imovel} lance=${lance} minimo=${minimo} />
    <${Total} conta=${conta} imovel=${imovel} semValor=${semValor} />
    <div class="detalhe-custos-bloco">
      <h3 class="detalhe-custos-titulo">O que entra na conta</h3>
      ${geral ? html`<p class="texto-apoio">Modalidade não informada: a conta mostra todos os itens.</p>` : null}
      <ul class="detalhe-custos-itens">
        ${itens.map(
          (item) => html`<${ItemDeCusto}
            key=${item.id}
            item=${item}
            linha=${conta?.linhas.find((l) => l.id === item.id)}
            valores=${valores}
            aoMudar=${mudar}
            aoSair=${salvar}
          />`,
        )}
      </ul>
      ${conta
        ? html`<p class="detalhe-custos-fecho"><span>Total estimado</span><strong>${moeda(conta.total)}</strong></p>`
        : null}
      ${editados
        ? html`<${Botao} variante="fantasma" tamanho="pequeno" classe="detalhe-custos-restaurar" onClick=${() => mudar({})} data-teste="custos-padrao">Limpar o que editei<//>`
        : null}
      ${custos.aviso ? html`<p class="texto-apoio">${custos.aviso}</p>` : null}
    </div>
    <${Limite} imovel=${imovel} minimo=${minimo} conta=${base} />
    ${imovel.modalidade === "judicial" && custos.parcelamento_judicial
      ? html`<${Parcelamento} imovel=${imovel} lance=${lance.valor} catalogo=${catalogo} />`
      : null}
    <${AvisoCatalogo} catalogo=${catalogo} />
  <//>`;
}
