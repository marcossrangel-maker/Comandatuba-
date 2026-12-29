/** Seções menores da análise: o que foi lido, fatos, custos e memorando. */
import { html, useEffect, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { atributosLinkExterno, copiarTexto } from "../../nucleo/plataforma.js";
import { baixarArquivo, podeBaixar } from "../../nucleo/arquivos.js";
import { moeda } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Icone } from "../../ui/icones.js";
import { Markdown } from "../../ui/Markdown.js";
import { classes } from "../../ui/util.js";
import { Expansivel } from "./Achados.js";
import { textoDoMemorando } from "./analise.js";

/** Destaca trechos entre colchetes ([VERIFICAR: ...], [CONFIRMAR: ...]) dentro de um texto comum. */
export function TextoComMarcas({ texto }) {
  return String(texto)
    .split(/(\[(?:VERIFICAR|CONFIRMAR)[^\]]*\])/g)
    .filter(Boolean)
    .map((parte, n) => (/^\[(VERIFICAR|CONFIRMAR)/.test(parte) ? html`<mark class="dd-marca" key=${n}>${parte}</mark>` : parte));
}

export function Fontes({ fontes }) {
  if (fontes.length === 0) {
    return html`<p class="dd-alerta" data-teste="sem-fontes">
      <${Icone} nome="alerta" tamanho=${20} /><span>A análise não registrou o que foi lido nem o que foi consultado.</span>
    </p>`;
  }
  const faltaram = fontes.filter((f) => !f.feito).length;
  return html`<p class=${classes("dd-fontes-resumo", faltaram > 0 && "dd-tom-atencao")} data-teste="resumo-fontes">
      ${faltaram === 0 ? "Tudo o que a análise previa foi lido e consultado." : `Faltou ler ou consultar ${faltaram} de ${fontes.length}.`}
    </p>
    <ul class="dd-fontes">
      ${fontes.map((f, n) => {
        const link = atributosLinkExterno(f.url);
        return html`<li key=${n} class=${classes("dd-fonte", !f.feito && "dd-fonte-falta")} data-teste=${f.feito ? "fonte-lida" : "fonte-faltou"}>
          <${Icone} nome=${f.feito ? "check" : "alerta"} tamanho=${20} />
          <div>
            <p class="dd-fonte-titulo">${f.titulo}</p>
            <p class="dd-fonte-detalhe">${f.detalhe}</p>
          </div>
          ${link
            ? html`<a class="botao-icone" ...${link} aria-label=${`Abrir ${f.titulo}`}><${Icone} nome="link-externo" tamanho=${20} /></a>`
            : null}
        </li>`;
      })}
    </ul>`;
}

export function Fatos({ linhas }) {
  return html`<dl class="dd-fatos" data-teste="fatos">
    ${linhas.map(
      (l) => html`<div key=${l.id} data-fato=${l.id}>
        <dt>${l.rotulo}</dt>
        ${l.valores.map((v, n) => html`<dd key=${n}><${TextoComMarcas} texto=${v} /></dd>`)}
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
          <dt>${i.titulo}${i.nota ? html`<span class="dd-custo-nota"><${TextoComMarcas} texto=${i.nota} /></span>` : null}</dt>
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

  const copiar = async () => {
    const texto = textoDoMemorando(doc);
    if (await copiarTexto(texto)) acoes.avisar("Memorando copiado", { tom: "ok" });
    else acoes.abrirFolha("dd-copia", { titulo: "Copiar memorando", texto });
  };
  const baixar = async () => {
    const r = await baixarArquivo({ nome: `memorando-${doc.id}.md`, conteudo: textoDoMemorando(doc), tipo: "text/markdown;charset=utf-8" });
    if (r === "salvo") acoes.avisar("Memorando baixado", { tom: "ok" });
    else acoes.avisar(r === "recusado" ? "O arquivo não foi salvo." : "Não dá para baixar aqui. Use Copiar.", { tom: "erro" });
  };

  return html`<div class="dd-memorando">
    <div class="dd-memorando-acoes">
      <${Botao} variante="secundario" tamanho="pequeno" icone="documento" onClick=${copiar} data-teste="copiar-memorando">Copiar<//>
      ${baixavel ? html`<${Botao} variante="secundario" tamanho="pequeno" icone="seta-baixo" onClick=${baixar} data-teste="baixar-memorando">Baixar<//>` : null}
    </div>
    <${Expansivel} nivel="h3" titulo=${html`<span>${aberto ? "Recolher o memorando" : "Ler o memorando"}</span>`} aberto=${aberto}
      aoAlternar=${aoAlternar} data-teste="ler-memorando">
      <${Markdown} texto=${doc.memorando_md} nivelInicial=${3} />
    <//>
  </div>`;
}
