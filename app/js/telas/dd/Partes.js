/** Seções menores da análise: o que foi lido, fatos, custos e memorando. */
import { html, useEffect, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { atributosLinkExterno } from "../../nucleo/plataforma.js";
import { baixarArquivo, podeBaixar } from "../../nucleo/arquivos.js";
import { moeda, separarConfirmar } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { copiarComAviso } from "../../ui/Copiar.js";
import { Icone } from "../../ui/icones.js";
import { Markdown } from "../../ui/Markdown.js";
import { EtiquetaConfirmar } from "../../ui/Referencias.js";
import { classes } from "../../ui/util.js";
import { Expansivel } from "./Achados.js";
import { memorandoDaTela, textoDoMemorando } from "./analise.js";

/** Texto da análise com as pendências marcadas ([CONFIRMAR: ...]) em frase limpa e etiqueta "A confirmar". */
export function TextoComPendencias({ texto }) {
  const partes = separarConfirmar(texto);
  return html`${partes.texto}${partes.confirmar.map((frase) => html` <${EtiquetaConfirmar} key=${frase} texto=${frase} />`)}`;
}

export function Fontes({ fontes }) {
  if (fontes.length === 0) {
    return html`<p class="dd-alerta" data-teste="sem-fontes">
      <${Icone} nome="alerta" tamanho=${20} /><span>A análise não registrou o que foi lido nem o que foi consultado.</span>
    </p>`;
  }
  const contar = (linhas) => linhas.reduce((soma, f) => soma + f.quantos, 0);
  const faltaram = contar(fontes.filter((f) => !f.feito));
  return html`<p class=${classes("dd-fontes-resumo", faltaram > 0 && "dd-tom-atencao")} data-teste="resumo-fontes">
      ${faltaram === 0 ? "Tudo o que a análise previa foi lido e consultado." : `Faltou ler ou consultar ${faltaram} de ${contar(fontes)}.`}
    </p>
    <ul class="dd-fontes">
      ${fontes.map((f, n) => {
        const links = f.links.map((l) => ({ rotulo: l.rotulo, atributos: atributosLinkExterno(l.url) })).filter((l) => l.atributos);
        return html`<li key=${n} class=${classes("dd-fonte", !f.feito && "dd-fonte-falta")} data-teste=${f.feito ? "fonte-lida" : "fonte-faltou"}>
          <${Icone} nome=${f.feito ? "check" : "alerta"} tamanho=${20} />
          <div>
            <p class="dd-fonte-titulo">${f.titulo}</p>
            <p class="dd-fonte-detalhe">${f.detalhe}</p>
            ${links.length > 1
              ? html`<ul class="dd-fonte-links">
                  ${links.map((l, i) => html`<li key=${i}><a class="ref-link" ...${l.atributos}>${l.rotulo}<${Icone} nome="link-externo" tamanho=${16} /></a></li>`)}
                </ul>`
              : null}
          </div>
          ${links.length === 1
            ? html`<a class="botao-icone" ...${links[0].atributos} aria-label=${`Abrir ${f.titulo}`}><${Icone} nome="link-externo" tamanho=${20} /></a>`
            : null}
        </li>`;
      })}
    </ul>`;
}

/**
 * @param {{linhas: object[], soAnuncio: boolean, comInformado: boolean}} props soAnuncio: nenhum documento foi lido;
 *   comInformado: o número do processo veio de quem pediu a análise
 */
export function Fatos({ linhas, soAnuncio, comInformado }) {
  const origem = comInformado
    ? "Tudo veio do anúncio, sem conferência em documento, menos o número do processo, que foi informado por você."
    : "Tudo veio do anúncio, sem conferência em documento.";
  return html`${soAnuncio ? html`<p class="dd-rodape" data-teste="fatos-origem">${origem}</p>` : null}<dl class="dd-fatos" data-teste="fatos">
    ${linhas.map(
      (l) => html`<div key=${l.id} data-fato=${l.id}>
        <dt>${l.rotulo}</dt>
        ${l.valores.length
          ? l.valores.map((v, n) => html`<dd key=${n}><${TextoComPendencias} texto=${v} /></dd>`)
          : html`<dd class="dd-ausente">Não informado</dd>`}
      </div>`,
    )}
  </dl>`;
}

export function Custos({ custos }) {
  return html`<dl class="dd-custos" data-teste="custos">
      <div>
        <dt>Lance considerado</dt>
        <dd>${custos.base === null ? "Não informado" : moeda(custos.base)}</dd>
      </div>
      ${custos.itens.map(
        (i) => html`<div key=${i.chave}>
          <dt>${i.titulo}${i.nota || i.confirmar
            ? html`<span class="dd-custo-nota">${i.nota ? html`<span>${i.nota}</span> ` : null}<${EtiquetaConfirmar} texto=${i.confirmar} /></span>`
            : null}</dt>
          <dd class=${i.valor === null ? "dd-ausente" : undefined}>${i.valor === null ? "A estimar" : moeda(i.valor)}</dd>
        </div>`,
      )}
      ${custos.total === null
        ? null
        : html`<div class="dd-custo-total">
            <dt>${custos.incompleto ? "Total parcial" : "Total"}</dt>
            <dd>${moeda(custos.total)}</dd>
          </div>`}
    </dl>
    ${custos.incompleto ? html`<p class="dd-rodape">Os itens "A estimar" não entram na soma.</p>` : null}`;
}

export function Memorando({ doc, aberto, aoAlternar }) {
  const { acoes } = usarEstado();
  const [baixavel, definirBaixavel] = useState(false);
  useEffect(() => {
    let vivo = true;
    podeBaixar().then((sim) => vivo && definirBaixavel(sim));
    return () => {
      vivo = false;
    };
  }, []);

  const copiar = () => copiarComAviso(acoes, textoDoMemorando(doc), "Memorando copiado", "Copiar memorando");
  const baixar = async () => {
    const r = await baixarArquivo({ nome: `memorando-${doc.id}.md`, conteudo: textoDoMemorando(doc), tipo: "text/markdown;charset=utf-8" });
    if (r === "salvo") acoes.avisar("Memorando baixado", { tom: "ok" });
    else acoes.avisar(r === "recusado" ? "O arquivo não foi salvo." : "Não dá para baixar aqui. Use Copiar.", { tom: "erro" });
  };

  return html`<div class="dd-memorando">
    <div class="dd-memorando-acoes">
      <${Botao} variante="secundario" tamanho="pequeno" icone="copiar" onClick=${copiar} data-teste="copiar-memorando">Copiar<//>
      ${baixavel ? html`<${Botao} variante="secundario" tamanho="pequeno" icone="baixar" onClick=${baixar} data-teste="baixar-memorando">Baixar<//>` : null}
    </div>
    <${Expansivel} nivel="h3" titulo=${html`<span>${aberto ? "Recolher o memorando" : "Ler o memorando"}</span>`} aberto=${aberto}
      aoAlternar=${aoAlternar} data-teste="ler-memorando">
      <${Markdown} texto=${memorandoDaTela(doc)} nivelInicial=${3} />
    <//>
  </div>`;
}
