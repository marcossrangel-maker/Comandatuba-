/**
 * Seção "Quanto custa de verdade": lance, custos do catálogo de regras, total, limite e parcelamento.
 * As contas são de dominio/custos.js; itens, percentuais, limites e notas vêm de catalogo.custos.
 */
import { html, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { basePara, notaDoCusto, notaDoRamo, textoParaVenda, usarRegras } from "../../nucleo/regras.js";
import { ramoDe, situacao } from "../../dominio/imovel.js";
import { juntarValores, moeda, nomeDoLimite, ORIGEM_INFORMADA, plural, precoPorArea, rotuloRamo } from "../../dominio/formato.js";
import { calcularCustos, lanceParaTotal, simularParcelamento } from "../../dominio/custos.js";
import { EtiquetaConfirmar } from "../../ui/Referencias.js";
import { Botao, BotaoIcone } from "../../ui/Botao.js";
import { Campo } from "../../ui/Campo.js";
import { Chip } from "../../ui/Chip.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Icone } from "../../ui/icones.js";
import { usarId } from "../../ui/util.js";
import { usarCampoAutomatico } from "../../ui/usarCampoAutomatico.js";
import { enxuto, pctDaAvaliacao, rotuloDoLance } from "./calculos.js";
import { comoEstimar, comValor, faltaOrcar, fraseDoTotal, itensDaConta, lerPercentual, lerQuantidade, rotuloDoTotal, valorEmUso } from "./custos-calculo.js";
import { alternarAcompanhamento, chaveDoLimite, usarCustosGuardados } from "./custos-guardados.js";
import { repartirRegras } from "./regras-do-ramo.js";
import { Secao } from "./Secao.js";
import { ComSiglas, TalvezTermo } from "./Termos.js";

const pct = (v) => `${enxuto(v, 2)}%`;

/** Valor de campo guardado em `campos`: `{v}`; sem nada guardado vale o padrão. */
function usarRascunho(chave, padrao) {
  const { campos, acoes } = usarEstado();
  const guardado = campos[chave];
  return {
    valor: guardado ? guardado.v : padrao,
    mudar: (v) => acoes.guardarCampo(chave, { v }),
    restaurar: () => acoes.guardarCampo(chave, undefined),
  };
}

/* ------------------------------------------------------------------ lance */

const ID_DO_LIMITE = "detalhe-limite";

/** Atalhos do valor simulado. Sem máximo definido, o segundo leva ao campo que o define. */
function Atalhos({ imovel, lance, minimo, maximo }) {
  const definirMaximo = () => {
    const campo = document.getElementById(ID_DO_LIMITE);
    campo?.scrollIntoView({ block: "center" });
    campo?.focus({ preventScroll: true });
  };
  return html`<div class="chips" role="group" aria-label="Valor usado na conta">
    ${minimo === null
      ? null
      : html`<${Chip} ativo=${lance.valor === minimo} onClick=${() => lance.mudar(minimo)} data-teste="custos-usar-minimo">${rotuloDoLance(imovel)}<//>`}
    ${maximo === null
      ? html`<${Chip} tracejado onClick=${definirMaximo} data-teste="custos-definir-maximo">Definir meu máximo<//>`
      : html`<${Chip} ativo=${lance.valor === maximo} onClick=${() => lance.mudar(maximo)} data-teste="custos-usar-maximo">Meu máximo<//>`}
  </div>`;
}

function CampoDoLance({ imovel, lance, minimo, maximo }) {
  const rotuloMinimo = rotuloDoLance(imovel);
  const venda = imovel.modalidade === "venda_direta";
  const referencia = minimo === null ? `${rotuloMinimo} não informado.` : `${rotuloMinimo}: ${moeda(minimo)}.`;
  const abaixo = minimo !== null && lance.valor !== null && lance.valor < minimo;
  return html`<div class="detalhe-custos-lance">
    <${Atalhos} imovel=${imovel} lance=${lance} minimo=${minimo} maximo=${maximo} />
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
  </div>`;
}

/* ------------------------------------------------------------------ itens */

const TERMO_DO_ITEM = {
  comissao: "comissao_leiloeiro",
  itbi: "itbi",
  registro: "carta_arrematacao",
  georreferenciamento: "georreferenciamento",
};

function NotaDoItem({ item }) {
  const { nota, confirmar } = notaDoCusto(item);
  return html`${nota ? html`<span><${ComSiglas} texto=${nota} /></span>` : null}<${EtiquetaConfirmar} texto=${confirmar} desenhar=${(frase) => html`<${ComSiglas} texto=${frase} />`} />`;
}

/** Dispositivos do item, em uma linha: os que ele traz ou, sem eles, os da regra do item. */
const textoDaBase = (item, catalogo, imovel) => (typeof item.base === "string" && item.base.trim()) || basePara(catalogo.porId.get(item.regra), imovel);

function ItemDeCusto({ item, base, mostrarBase, imovel, linha, valores, aoMudar, aoSair }) {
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
  const estimar = emUso === null ? comoEstimar(item) : "";
  const apoio =
    (percentual && linha) || item.nota || item.confirmar || (base && mostrarBase) || estimar
      ? html`${percentual && linha ? html`<strong>${moeda(linha.valor)}</strong>` : null}<${NotaDoItem} item=${item} />${base && mostrarBase
          ? html`<span class="detalhe-custo-base" data-teste=${`custo-base-${item.id}`}>Base: ${base}</span>`
          : null}${estimar
          ? html`<span class="detalhe-custo-estimar" data-teste=${`custo-estimar-${item.id}`}><strong>Como estimar:</strong> ${estimar}</span>`
          : null}`
      : null;

  return html`<li class="detalhe-custo" data-teste=${`custo-${item.id}`}>
    <${Campo}
      rotulo=${html`<${TalvezTermo} id=${TERMO_DO_ITEM[item.id]}>${item.titulo}<//>`}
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
          onClick=${() => acoes.abrirFolha("regra", { id: item.regra, imovel: imovel.id })}
          data-teste=${`custo-regra-${item.id}`}
        />`
      : null}
  </li>`;
}

/* ------------------------------------------------------------------ total */

function Total({ conta, imovel, minimo, maximo, falta }) {
  if (!conta) {
    return html`<p class="detalhe-custos-total detalhe-ausente" data-teste="custos-total">Informe o valor do lance para calcular o total.</p>`;
  }
  const venda = imovel.modalidade === "venda_direta";
  const parcial = falta.quantos > 0;
  const com = { lance: conta.lance, total: conta.total, minimo, maximo, parcial, venda };
  const comparacoes = [
    conta.adicionais > 0 ? `${moeda(conta.adicionais)} além do ${venda ? "preço" : "lance"} (${pct(conta.acrescimoPct)})` : "",
    precoPorArea(conta.total, imovel.area_ha)?.texto,
    pctDaAvaliacao(conta.total, imovel.avaliacao),
  ].filter(Boolean);
  return html`<div class="detalhe-custos-total" data-teste="custos-total" data-parcial=${parcial ? "sim" : "nao"}>
    <p class="detalhe-subtitulo" data-teste="custos-total-rotulo">${rotuloDoTotal(com)}</p>
    <p class="detalhe-custos-valor">${moeda(conta.total)}</p>
    <p class="so-leitor" aria-live="polite" data-teste="custos-frase">${fraseDoTotal(com)}</p>
    ${parcial
      ? html`<p class="detalhe-custos-falta" data-teste="custos-falta">
          <${Icone} nome="alerta" tamanho=${18} />
          <span>${falta.frase} O custo real é maior: preencha o que souber abaixo.</span>
        </p>`
      : null}
    <ul class="detalhe-custos-comparacoes">
      ${comparacoes.map((c) => html`<li key=${c}>${c}</li>`)}
    </ul>
  </div>`;
}

/** Quando a Justiça foi deduzida do número que a pessoa informou, a tela diz isso junto do que depende dela. */
function OrigemDoRamo({ imovel }) {
  return imovel.ramo_informado ? html`<p class="texto-apoio">${ORIGEM_INFORMADA}</p>` : null;
}

/** Condição de pagamento própria da Justiça em que o leilão corre, quando o catálogo a traz. */
function PagamentoNoRamo({ imovel, catalogo }) {
  const { acoes } = usarEstado();
  const regra = catalogo.porId.get("pagamento_carta");
  const nota = notaDoRamo(regra, imovel);
  // Ramo com regra própria já tem o quadro dela na seção do leilão: um só basta.
  const ramo = ramoDe(imovel);
  if (!nota || repartirRegras(catalogo, imovel).noQuadro.length) return null;
  return html`<div class="detalhe-no-ramo" data-teste="pagamento-no-ramo">
    <h3 class="detalhe-custos-titulo">Pagamento na ${rotuloRamo(ramo)}</h3>
    <p>${nota}</p>
    <${OrigemDoRamo} imovel=${imovel} />
    <${Botao} variante="fantasma" tamanho="pequeno" classe="detalhe-custos-restaurar" aria-haspopup="dialog"
      onClick=${() => acoes.abrirFolha("regra", { id: regra.id, imovel: imovel.id })} data-teste="pagamento-regra">Ver a regra e a base legal<//>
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
  return html`<${CampoDoLimite} imovel=${imovel} valor=${limite.valor} aoMudar=${limite.mudar} onBlur=${limite.salvar} ajuda=${ajuda(limite.valor)} />
    <p class="texto-apoio detalhe-custos-salvo" role="status" data-teste="limite-situacao">${dizer[estado] ?? ""}</p>`;
}

/** Sem acompanhar: o valor espera o toque em "Acompanhar e guardar". */
function LimiteSolto({ imovel, definirPreencher, ajuda }) {
  const estado = usarEstado();
  const limite = usarRascunho(chaveDoLimite(imovel.id), null);
  definirPreencher.current = limite.mudar;
  return html`<${CampoDoLimite} imovel=${imovel} valor=${limite.valor} aoMudar=${limite.mudar} ajuda=${ajuda(limite.valor)} />
    ${limite.valor !== null
      ? html`<${Botao} variante="secundario" icone="coracao" onClick=${() => alternarAcompanhamento(estado, imovel)} data-teste="limite-acompanhar">
          Acompanhar e guardar o limite
        <//>`
      : html`<p class="texto-apoio">Para guardar o limite, o imóvel passa a ser acompanhado no catálogo.</p>`}`;
}

function CampoDoLimite({ imovel, valor, aoMudar, onBlur, ajuda }) {
  return html`<${Campo} id=${ID_DO_LIMITE} rotulo=${nomeDoLimite(imovel).rotulo} tipo="dinheiro" valor=${valor} aoMudar=${aoMudar} onBlur=${onBlur} ajuda=${ajuda} data-teste="limite" />`;
}

function Limite({ imovel, minimo, conta, parcial }) {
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
    const frase = fraseDoTotal({ lance: valor, total: total.total, minimo, maximo: valor, parcial, venda: imovel.modalidade === "venda_direta" });
    return juntarValores(`${frase}${abaixo}`);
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
                  Para pagar no máximo ${moeda(desejado.valor)} no total, o ${nomeDoLimite(imovel).nome} é <strong>${moeda(maximo)}</strong>.${minimo !== null && maximo < minimo
                    ? ` Fica abaixo do ${rotuloDoLance(imovel).toLowerCase()}, de ${moeda(minimo)}.`
                    : ""}
                </p>
                <${Botao} variante="secundario" tamanho="pequeno" onClick=${() => preencher.current?.(maximo)} data-teste="usar-calculado">Usar como meu limite<//>`
            : html`<p>Os custos com valor fixo já passam desse total. Não sobra nada para ${imovel.modalidade === "venda_direta" ? "a proposta" : "o lance"}.</p>`}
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
  const base = limites.base || regra?.base || "";
  const resumo = ["em_resumo", "resumo"].map((campo) => textoParaVenda(regra, campo, imovel).aqui.join(" ")).find(Boolean);
  const ramo = ramoDe(imovel);
  const doRamo = notaDoRamo(regra, imovel);
  // Fora da Justiça Estadual, a regra geral pode não valer: a tela diz isso antes dela.
  const foraDaGeral = ramo === "trabalho" || ramo === "federal";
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
      ${foraDaGeral
        ? html`<div class="detalhe-no-ramo" data-teste="parcelas-no-ramo">
            <h4 class="detalhe-subtitulo">Na ${rotuloRamo(ramo)}</h4>
            <p>${doRamo || "O catálogo não traz nota sobre parcelamento neste ramo. Confirme no edital se ele é aceito e em que condições."}</p>
            <${OrigemDoRamo} imovel=${imovel} />
          </div>`
        : null}
      ${resumo
        ? html`<div data-teste="parcelas-regra-geral">
            ${foraDaGeral ? html`<h4 class="detalhe-subtitulo">Regra geral, que pode não valer aqui</h4>` : null}
            <p>${resumo}</p>
            ${base ? html`<p class="texto-apoio" data-teste="parcelas-base">Base: ${base}</p>` : null}
          </div>`
        : null}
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
              <span>Conta simples, sem correção das parcelas. Divide só o lance, sem os outros custos. Confira no edital como as parcelas são corrigidas.</span>
            </p>`
        : html`<p class="detalhe-ausente">${e.erro || p.erro ? "Corrija os campos acima para simular." : "Informe o valor do lance para simular."}</p>`}
      ${regra
        ? html`<${Botao} variante="secundario" aria-haspopup="dialog" onClick=${() => acoes.abrirFolha("regra", { id: regra.id, imovel: imovel.id })} data-teste="parcelas-regra">Regras e base legal<//>`
        : null}
    </div>
  </div>`;
}

/* ------------------------------------------------------------------ seção */

/** @param {{imovel: object, agora: number, aoTentar: () => void}} props `aoTentar` monta a seção de novo, o que refaz a carga */
export function SecaoCustos({ imovel, agora, aoTentar }) {
  const { fase, catalogo } = usarRegras();
  const minimo = situacao(imovel, agora).lance;
  const { catalogo: acompanhados, campos } = usarEstado();
  const item = acompanhados.get(imovel.id);
  const guardado = typeof item?.lance_max === "number" && item.lance_max > 0 ? item.lance_max : null;
  const maximo = item ? guardado : campos[chaveDoLimite(imovel.id)]?.v ?? null;
  // Com máximo definido, a conta abre nele; o que a pessoa digitar no campo prevalece.
  const lance = usarRascunho(`detalhe-lance-${imovel.id}`, guardado ?? minimo);
  const { valores, mudar, salvar } = usarCustosGuardados(imovel.id);
  const [mostrarBase, definirMostrarBase] = useState(false);
  const idDosItens = usarId("detalhe-custos-itens");
  const custos = catalogo?.custos ?? null;

  if (!custos) {
    return html`<${Secao} titulo="Quanto custa de verdade" nome="custos">
      <${CampoDoLance} imovel=${imovel} lance=${lance} minimo=${minimo} maximo=${maximo} />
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
  const falta = faltaOrcar(itens, valores);
  const editados = itens.some((i) => i.id in valores);
  const bases = new Map(itens.map((i) => [i.id, textoDaBase(i, catalogo, imovel)]));

  return html`<${Secao} titulo="Quanto custa de verdade" nome="custos">
    <${CampoDoLance} imovel=${imovel} lance=${lance} minimo=${minimo} maximo=${maximo} />
    <${Total} conta=${conta} imovel=${imovel} minimo=${minimo} maximo=${maximo} falta=${falta} />
    <${PagamentoNoRamo} imovel=${imovel} catalogo=${catalogo} />
    <div class="detalhe-custos-bloco">
      <h3 class="detalhe-custos-titulo">O que entra na conta</h3>
      ${geral ? html`<p class="texto-apoio">Modalidade não informada: a conta mostra todos os itens.</p>` : null}
      ${[...bases.values()].some(Boolean)
        ? html`<${Botao} variante="fantasma" tamanho="pequeno" classe="detalhe-custos-ver-base" aria-expanded=${mostrarBase ? "true" : "false"}
            aria-controls=${idDosItens} onClick=${() => definirMostrarBase(!mostrarBase)} data-teste="custos-ver-base">
            ${mostrarBase ? "Ocultar" : "Ver"} a base legal de cada item<${Icone} nome="seta-baixo" tamanho=${18} />
          <//>`
        : null}
      <ul class="detalhe-custos-itens" id=${idDosItens}>
        ${itens.map(
          (item) => html`<${ItemDeCusto}
            key=${item.id}
            item=${item}
            base=${bases.get(item.id)}
            mostrarBase=${mostrarBase}
            imovel=${imovel}
            linha=${conta?.linhas.find((l) => l.id === item.id)}
            valores=${valores}
            aoMudar=${mudar}
            aoSair=${salvar}
          />`,
        )}
      </ul>
      ${conta
        ? html`<p class="detalhe-custos-fecho"><span>${rotuloDoTotal({ lance: conta.lance, minimo, maximo, parcial: falta.quantos > 0, venda: imovel.modalidade === "venda_direta" })}</span><strong>${moeda(conta.total)}</strong></p>`
        : null}
      ${editados
        ? html`<${Botao} variante="fantasma" tamanho="pequeno" classe="detalhe-custos-restaurar" onClick=${() => mudar({})} data-teste="custos-padrao">Limpar o que editei<//>`
        : null}
      ${custos.aviso ? html`<p class="texto-apoio">${custos.aviso}</p>` : null}
    </div>
    <${Limite} imovel=${imovel} minimo=${minimo} conta=${base} parcial=${falta.quantos > 0} />
    ${imovel.modalidade === "judicial" && custos.parcelamento_judicial
      ? html`<${Parcelamento} imovel=${imovel} lance=${lance.valor} catalogo=${catalogo} />`
      : null}
  <//>`;
}
