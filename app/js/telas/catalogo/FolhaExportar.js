/** Folha "Exportar": copiar o resumo em texto ou baixar a planilha em CSV. */
import { html, useEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { copiarTexto } from "../../nucleo/plataforma.js";
import { baixarArquivo, montarCsv, podeBaixar } from "../../nucleo/arquivos.js";
import { paraIso } from "../../dominio/imovel.js";
import { Botao } from "../../ui/Botao.js";
import { Folha } from "../../ui/Folha.js";
import { CABECALHO_CSV, linhasDoCsv, resumoEmTexto } from "./agenda.js";
import { usarItens } from "./usarItens.js";

export function FolhaExportar({ aoFechar, inerte }) {
  const { acoes, agora } = usarEstado();
  const { itens } = usarItens();
  const [baixavel, definirBaixavel] = useState(null);
  const area = useRef(null);
  const hoje = paraIso(agora);
  const texto = resumoEmTexto(itens, hoje);

  useEffect(() => {
    let vivo = true;
    podeBaixar().then((sim) => vivo && definirBaixavel(sim));
    return () => {
      vivo = false;
    };
  }, []);

  const copiar = async () => {
    if (await copiarTexto(texto)) {
      acoes.avisar("Resumo copiado", { tom: "ok" });
      return;
    }
    area.current?.focus();
    area.current?.select();
    acoes.avisar("Não foi possível copiar sozinho. O texto está selecionado: use Copiar do aparelho.");
  };

  const baixar = async () => {
    const resultado = await baixarArquivo({
      nome: `catalogo-garimpo-${hoje.slice(0, 10)}.csv`,
      conteudo: montarCsv(CABECALHO_CSV, linhasDoCsv(itens)),
      tipo: "text/csv;charset=utf-8",
    });
    if (resultado === "salvo") acoes.avisar("Planilha salva", { tom: "ok" });
    else if (resultado === "recusado") acoes.avisar("A planilha não foi salva.");
    else {
      definirBaixavel(false);
      acoes.avisar("Não dá para salvar arquivos aqui. Use Copiar resumo.", { tom: "erro" });
    }
  };

  return html`<${Folha}
    titulo="Exportar catálogo"
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-catalogo-exportar"
    rodape=${html`${baixavel
        ? html`<${Botao} variante="secundario" onClick=${baixar} data-teste="catalogo-baixar">Baixar CSV<//>`
        : null}
      <${Botao} onClick=${copiar} data-teste="catalogo-copiar">Copiar resumo<//>`}
  >
    <div class="catalogo-exportar">
      <p>O resumo leva datas, valores e etapas, sem as suas anotações nem os descartados.</p>
      <textarea class="catalogo-notas catalogo-exportar-texto" readonly rows="10" aria-label="Resumo do catálogo" value=${texto} ref=${area} data-teste="catalogo-texto" />
      <p class="catalogo-folha-apoio">
        ${baixavel === false
          ? "Este ambiente não permite salvar arquivos."
          : "A planilha CSV traz todos os itens, com as anotações."}
      </p>
    </div>
  <//>`;
}
