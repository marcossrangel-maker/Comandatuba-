/** Leilão: situação, linha do tempo das praças, avaliação, condições e lembrete no calendário. */
import { html, useEffect, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { baixarArquivo, podeBaixar } from "../../nucleo/arquivos.js";
import { dataLonga, dataCurta, moeda, rotuloModalidade, rotuloStatus } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { Selo } from "../../ui/Selo.js";
import { Contagem } from "../../ui/Contagem.js";
import { arquivoDoLeilao, faltam, linhaDoTempo, pctDaAvaliacao, rotuloDoLance, textoDoLeilao } from "./calculos.js";
import { copiarComAviso } from "./copiar.js";
import { Secao } from "./Secao.js";

const TOM_STATUS = { aberto: "ok", suspenso: "atencao" };

const maiuscula = (texto) => (texto ? texto[0].toUpperCase() + texto.slice(1) : "");

function Praca({ item, imovel, situacao: s, agora }) {
  const proxima = item.estado === "proxima";
  const data = proxima ? maiuscula(dataLonga(item.iso)).replace(", às ", ", às\u00a0") : dataCurta(item.iso, { comAno: true });
  const falta = proxima ? faltam(item.iso, agora) : "";
  return html`<li class=${`detalhe-praca detalhe-praca-${item.estado}`} data-teste=${`praca-${item.estado}`}>
    <span class="detalhe-praca-marco" aria-hidden="true" />
    <div class="detalhe-praca-corpo">
      <p class="detalhe-praca-topo">
        <strong>${item.rotulo}</strong>
        ${item.estado === "passada" ? html`<span class="texto-apoio">data já passou</span>` : null}
        ${proxima ? html`<${Contagem} urgencia=${s.urgencia} />` : null}
        ${falta ? html`<span class="detalhe-praca-falta">${falta}</span>` : null}
      </p>
      <p class="detalhe-praca-data">${data || "Data a confirmar"}</p>
      <p class="detalhe-praca-lance">
        ${item.lance === null
          ? html`<span class="detalhe-ausente">Lance mínimo não informado</span>`
          : html`<span class="detalhe-praca-valor">${moeda(item.lance)}</span>
              ${item.pct ? html`<span class="texto-apoio">${item.pct}</span>` : null}`}
      </p>
    </div>
  </li>`;
}

function Lembrete({ imovel, praca, lance, agora }) {
  const { acoes } = usarEstado();
  const [baixa, definirBaixa] = useState(true);
  useEffect(() => {
    let vivo = true;
    podeBaixar().then((sim) => vivo && definirBaixa(sim));
    return () => {
      vivo = false;
    };
  }, []);

  const copiar = () => copiarComAviso(acoes, textoDoLeilao(imovel, praca, lance), "Data e link copiados");
  const adicionar = async () => {
    const arquivo = arquivoDoLeilao(imovel, praca, lance, agora);
    const resultado = arquivo ? await baixarArquivo(arquivo) : "indisponivel";
    if (resultado === "salvo") acoes.avisar("Arquivo salvo. Abra-o para criar o lembrete na agenda.", { tom: "ok" });
    else if (resultado === "recusado") acoes.avisar("O arquivo não foi salvo. Use Copiar data e link.");
    else definirBaixa(false);
  };

  return html`<div class="detalhe-acoes detalhe-acoes-iguais">
    ${baixa
      ? html`<${Botao} variante="secundario" icone="calendario" onClick=${adicionar} data-teste="calendario">Adicionar ao calendário<//>
          <${Botao} variante="fantasma" onClick=${copiar} data-teste="copiar-data">Copiar data e link<//>`
      : html`<${Botao} variante="secundario" icone="calendario" onClick=${copiar} data-teste="copiar-data">Copiar data e link<//>`}
  </div>`;
}

function Linha({ rotulo, valor, apoio }) {
  return html`<div class="detalhe-linha">
    <dt>${rotulo}</dt>
    <dd>${valor}${apoio ? html`<span class="texto-apoio">${apoio}</span>` : null}</dd>
  </div>`;
}

/** @param {{imovel: object, situacao: object, agora: number}} props */
export function Leilao({ imovel, situacao: s, agora }) {
  const itens = linhaDoTempo(imovel, agora);
  const temAvaliacao = typeof imovel.avaliacao === "number" && imovel.avaliacao > 0;
  const condicao = (valor) => (valor ? "Aceita, segundo o anúncio" : "Não aceita, segundo o anúncio");
  const lembrar = s.status === "aberto" && s.quando !== null;

  return html`<${Secao}
    titulo=${imovel.modalidade === "outro" ? "Leilão" : rotuloModalidade(imovel.modalidade)}
    nome="leilao"
    lado=${html`<${Selo} tom=${TOM_STATUS[s.status] ?? "neutro"} data-teste="situacao">${rotuloStatus(s.status)}<//>`}
  >
    ${itens.length
      ? html`<ol class="detalhe-pracas">
          ${itens.map((item) => html`<${Praca} key=${item.chave} item=${item} imovel=${imovel} situacao=${s} agora=${agora} />`)}
        </ol>`
      : html`<div class="detalhe-sem-praca">
          <p class="texto-apoio">${rotuloDoLance(imovel)}</p>
          <p class="detalhe-praca-lance">
            ${s.lance === null
              ? html`<span class="detalhe-ausente">Não informado</span>`
              : html`<span class="detalhe-praca-valor">${moeda(s.lance)}</span>
                  <span class="texto-apoio">${pctDaAvaliacao(s.lance, imovel.avaliacao)}</span>`}
          </p>
          <p class="texto-apoio">O anúncio não informa data.</p>
        </div>`}
    ${lembrar ? html`<${Lembrete} imovel=${imovel} praca=${s.praca} lance=${s.lance} agora=${agora} />` : null}
    <dl class="detalhe-linhas">
      <${Linha}
        rotulo="Avaliação"
        valor=${temAvaliacao ? moeda(imovel.avaliacao) : html`<span class="detalhe-ausente">Não informada</span>`}
        apoio=${temAvaliacao && s.desagio ? `${imovel.modalidade === "venda_direta" ? "preço" : "lance"} ${Math.abs(s.desagio)}% ${s.desagio > 0 ? "abaixo" : "acima"}` : ""}
      />
      ${typeof imovel.lance_atual === "number" ? html`<${Linha} rotulo="Maior lance já dado" valor=${moeda(imovel.lance_atual)} />` : null}
      ${typeof imovel.aceita_parcelamento === "boolean"
        ? html`<${Linha} rotulo="Parcelamento" valor=${condicao(imovel.aceita_parcelamento)} />`
        : null}
      ${typeof imovel.aceita_financiamento === "boolean"
        ? html`<${Linha} rotulo="Financiamento" valor=${condicao(imovel.aceita_financiamento)} />`
        : null}
    </dl>
  <//>`;
}
