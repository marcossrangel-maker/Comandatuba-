/** Seção "Análise do imóvel" (due diligence): explicação e pedido, andamento, erro ou resumo da análise concluída. */
import { html } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { usarDocumento } from "../../nucleo/colecoes.js";
import { ALCANCE_DD, DICA_DE_ANEXO, NIVEIS_DD, semaforoInfo, situacaoDd } from "../../nucleo/dd.js";
import { hrefDe } from "../../nucleo/rotas.js";
import { dataHoraBreve, dataNumerica } from "../../dominio/formato.js";
import { SeloGravidade } from "../../ui/Referencias.js";
import { Botao } from "../../ui/Botao.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Icone } from "../../ui/icones.js";
import { Selo } from "../../ui/Selo.js";
import { Termo } from "../../ui/Glossario.js";
import { achadosPrincipais, documentosEmFrase } from "./dd-calculo.js";
import { Secao } from "./Secao.js";
import { usarEstadoDoPedido } from "./usarEstadoDoPedido.js";

const texto = (v) => (typeof v === "string" ? v.trim() : "");
const rotuloNivel = (nivel) => NIVEIS_DD.find((n) => n.id === (nivel ?? "automatica"))?.rotulo ?? "Não informado";

function SemPedido({ aoPedir }) {
  return html`<p data-teste="dd-alcance">${ALCANCE_DD}</p>
    <p class="texto-apoio">${DICA_DE_ANEXO} Também não substitui a leitura dos <${Termo} id="autos">autos<//> nem a visita ao imóvel.</p>
    <${Botao} variante="secundario" icone="escudo" largo onClick=${aoPedir} data-teste="pedir-dd">Pedir análise do imóvel<//>`;
}

/** Pedido na fila ou em processamento: mesmo título e mesmo texto da folha do pedido. */
function EmCurso({ pedido, situacao }) {
  const { acoes } = usarEstado();
  const estado = usarEstadoDoPedido(pedido);
  const andamento = situacao === "em_andamento";
  const anexos = Array.isArray(pedido.anexos) ? pedido.anexos : [];
  const tem = (tipo) => anexos.some((a) => a?.tipo === tipo);
  return html`<div class="detalhe-dd-cartao" data-teste="dd-em-curso" data-estado=${estado.situacao}>
    <p class="detalhe-dd-titulo">
      <${Icone} nome=${andamento || estado.situacao === "chamada" ? "atualizar" : "relogio"} tamanho=${22} />
      <span>${estado.titulo}</span>
    </p>
    <p>${estado.texto}</p>
    <p class="texto-apoio">${ALCANCE_DD}${tem("edital") && tem("matricula") ? "" : ` ${DICA_DE_ANEXO}`}</p>
    <dl class="detalhe-linhas">
      <div class="detalhe-linha"><dt>Pedido em</dt><dd>${dataHoraBreve(pedido.pedido_em) || html`<span class="detalhe-ausente">Não informado</span>`}</dd></div>
      <div class="detalhe-linha"><dt>Nível</dt><dd>${rotuloNivel(pedido.nivel)}</dd></div>
      <div class="detalhe-linha"><dt>Anexos</dt><dd>${documentosEmFrase(anexos) || "Nenhum"}</dd></div>
    </dl>
    ${andamento
      ? null
      : html`<div class="detalhe-acoes">
          ${estado.situacao === "local"
            ? null
            : html`<${Botao} variante="secundario" tamanho="pequeno" icone="mais" onClick=${() => acoes.abrirFolha("pedir-dd", { id: pedido.id, nivel: pedido.nivel })} data-teste="dd-anexar-mais">Anexar documentos<//>`}
          <${Botao} variante="fantasma" tamanho="pequeno" onClick=${() => acoes.abrirFolha("dd-cancelar", { id: pedido.id })} data-teste="cancelar-dd">Cancelar pedido<//>
        </div>`}
  </div>`;
}

function ComErro({ pedido, aoPedir }) {
  return html`<div class="detalhe-dd-cartao" data-teste="dd-com-erro">
    <p class="detalhe-dd-titulo detalhe-dd-erro"><${Icone} nome="alerta" tamanho=${22} /><span>A análise não foi concluída</span></p>
    <p>${texto(pedido.erro_msg) || "O processamento falhou e não informou o motivo."}</p>
    <${Botao} variante="secundario" icone="atualizar" onClick=${aoPedir} data-teste="dd-de-novo">Pedir de novo<//>
  </div>`;
}

function Concluida({ id, doc, anterior }) {
  const { catalogo, acoes } = usarEstado();
  // Abrir a análise daqui também vale como lida: tira o alerta de análise pronta do Catálogo.
  const marcarLida = () => {
    const item = catalogo.get(id);
    const marca = doc.gerado_em ?? "sem data";
    if (item && item.alertas_vistos?.dd !== marca) acoes.atualizarCatalogo(id, { alertas_vistos: { ...item.alertas_vistos, dd: marca } });
  };
  const semaforo = semaforoInfo(doc.parecer.semaforo);
  const { principais, outros } = achadosPrincipais(doc.achados);
  const data = dataNumerica(doc.gerado_em);
  return html`<div class=${`detalhe-dd-cartao detalhe-dd-${semaforo.tom}`} data-teste="dd-concluida">
    ${anterior ? html`<p class="detalhe-subtitulo">Análise anterior</p>` : null}
    <p class="detalhe-dd-selos">
      <${Selo} tom=${semaforo.tom} icone=${semaforo.icone} classe="detalhe-dd-semaforo" data-teste="dd-semaforo">${semaforo.rotulo}<//>
      <span class="texto-apoio">${[rotuloNivel(doc.nivel), data].filter(Boolean).join(", ")}</span>
    </p>
    ${doc.exemplo === true ? html`<p class="texto-apoio">Análise fictícia, para demonstração.</p>` : null}
    ${texto(doc.parecer.titulo) ? html`<h3 class="detalhe-dd-parecer">${doc.parecer.titulo}</h3>` : null}
    ${texto(doc.parecer.resumo) ? html`<p>${doc.parecer.resumo}</p>` : null}
    ${principais.length
      ? html`<ul class="detalhe-dd-achados" aria-label="Achados mais graves">
          ${principais.map(
            (a, i) => html`<li key=${`${a.id ?? ""}-${i}`} data-teste="dd-achado">
              <${SeloGravidade} gravidade=${a.gravidade} /><span>${a.titulo}</span>
            </li>`,
          )}
        </ul>`
      : null}
    ${outros ? html`<p class="texto-apoio">${outros === 1 ? "Há mais 1 achado" : `Há mais ${outros} achados`} na análise.</p>` : null}
    <${Botao} largo href=${hrefDe("dd", id)} onClick=${marcarLida} data-teste="ver-dd">Ver a análise<//>
  </div>`;
}

/** @param {{imovel: object}} props */
export function SecaoDd({ imovel }) {
  const { acoes } = usarEstado();
  const pedido = usarDocumento("dd_pedidos", imovel.id);
  const analise = usarDocumento("dd", imovel.id);
  const doc = analise.doc?.parecer ? analise.doc : null;
  const situacao = situacaoDd(pedido.doc, doc);
  const pedir = () => acoes.abrirFolha("pedir-dd", { id: imovel.id, nivel: pedido.doc?.nivel ?? "automatica" });
  const carregando = !(pedido.sincronizada && analise.sincronizada);

  let conteudo;
  if (situacao === "pendente" || situacao === "em_andamento") conteudo = html`<${EmCurso} pedido=${pedido.doc} situacao=${situacao} />`;
  else if (situacao === "erro") conteudo = html`<${ComErro} pedido=${pedido.doc} aoPedir=${pedir} />`;
  else if (situacao === "sem_pedido" && !carregando) conteudo = html`<${SemPedido} aoPedir=${pedir} />`;
  else if (!doc && carregando) conteudo = html`<${Esqueleto} altura="120px" />`;
  else if (!doc) {
    conteudo = html`<p data-teste="dd-sem-resultado">O pedido consta como concluído, mas o resultado ainda não chegou a este aparelho.</p>
      <${Botao} variante="secundario" onClick=${pedir}>Pedir nova análise<//>`;
  }

  return html`<${Secao} titulo="Análise do imóvel" nome="dd">
    <p class="texto-apoio detalhe-dd-nome">Também chamada de <${Termo} id="due_diligence">due diligence<//>.</p>
    ${conteudo ?? null}
    ${doc ? html`<${Concluida} id=${imovel.id} doc=${doc} anterior=${situacao !== "concluida"} />` : null}
  <//>`;
}
