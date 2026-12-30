/** Ajustes, seção Meus dados: copiar, baixar e restaurar buscas, catálogo e configuração. */
import { html, useEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { colecao } from "../../nucleo/armazenamento.js";
import { baixarArquivo, podeBaixar } from "../../nucleo/arquivos.js";
import { paraIso } from "../../dominio/imovel.js";
import { dataHoraBreve, dataNumerica, plural } from "../../dominio/formato.js";
import { Botao } from "../../ui/Botao.js";
import { copiarComAviso } from "../../ui/Copiar.js";
import { Folha } from "../../ui/Folha.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { usarId } from "../../ui/util.js";
import { compararCopia, gravarEmBlocos, lerCopia, montarCopia } from "./copia.js";

export function MeusDados() {
  const { buscas, catalogo, config, banco, acoes } = usarEstado();
  const [baixavel, definirBaixavel] = useState(false);
  useEffect(() => {
    let vivo = true;
    podeBaixar().then((sim) => vivo && definirBaixavel(sim));
    return () => {
      vivo = false;
    };
  }, []);

  const copia = () => montarCopia({ buscas, catalogo: catalogo.values(), config, agora: Date.now() });
  const oQueVai = () => `${plural(catalogo.size, "imóvel acompanhado", "imóveis acompanhados")} e ${plural(buscas.length, "busca salva", "buscas salvas")}`;
  const copiar = () => copiarComAviso(acoes, copia(), `Copiado: ${oQueVai()}. Guarde em lugar seguro.`, "Copiar meus dados");
  const baixar = async () => {
    const nome = `garimpo-rural-${paraIso(Date.now()).slice(0, 10)}.json`;
    const r = await baixarArquivo({
      nome,
      conteudo: copia(),
      tipo: "application/json",
    });
    if (r === "salvo") acoes.avisar(`Cópia dos seus dados salva: ${nome}`, { tom: "ok" });
    else acoes.avisar(r === "recusado" ? "A cópia dos seus dados não foi salva." : "Não dá para baixar aqui. Use Copiar meus dados.", { tom: "erro" });
  };

  return html`<div class="ajustes-cartao" data-teste="meus-dados">
    <p>
      ${banco.pronto
        ? html`<strong>${plural(catalogo.size, "imóvel acompanhado", "imóveis acompanhados")}</strong> e <strong>${plural(buscas.length, "busca salva", "buscas salvas")}</strong>.`
        : "Conectando ao seu banco de dados..."}
    </p>
    <p class="ajustes-apoio">A cópia leva buscas, catálogo (com etapas, anotações e checklist), perfil, vistos recentemente e aparência. Pedidos e resultados da análise do imóvel (<${Termo} id="due_diligence">due diligence<//>) não entram.</p>
    <div class="ajustes-botoes">
      <${Botao} variante="secundario" icone="copiar" onClick=${copiar} disabled=${!banco.pronto} data-teste="copiar-dados">Copiar meus dados<//>
      ${baixavel ? html`<${Botao} variante="secundario" icone="baixar" onClick=${baixar} disabled=${!banco.pronto} data-teste="baixar-dados">Baixar arquivo<//>` : null}
      <${Botao} variante="secundario" icone="atualizar" onClick=${() => acoes.abrirFolha("ajustes-restaurar")} disabled=${banco.somenteLeitura} data-teste="restaurar">Restaurar<//>
    </div>
  </div>`;
}

function frase({ novos, substituidos }, singular, pluralTexto) {
  const total = novos + substituidos;
  if (total === 0) return "";
  const partes = [];
  if (novos) partes.push(`${novos} ${novos === 1 ? "novo" : "novos"}`);
  if (substituidos) partes.push(`${substituidos} no lugar do atual`);
  return `${plural(total, singular, pluralTexto)} (${partes.join(", ")})`;
}

function Previa({ copia }) {
  const { buscas, catalogo } = usarEstado();
  const doCatalogo = frase(compararCopia(copia.catalogo, catalogo.keys()), "imóvel acompanhado", "imóveis acompanhados");
  const dasBuscas = frase(compararCopia(copia.buscas, buscas.map((b) => b.id)), "busca salva", "buscas salvas").replace("novos", "novas").replace("novo", "nova").replace("do atual", "da atual");
  const ajustes = [copia.config.perfil && "perfil", copia.config.tema && "aparência", copia.config.ordenacao && "ordenação", copia.config.visto_ate && "marca de novidades vistas", copia.config.vistos && "vistos recentemente"].filter(Boolean);
  const quando = copia.gerado_em ? `${dataNumerica(copia.gerado_em)}, ${dataHoraBreve(copia.gerado_em).split(" às ")[1] ?? ""}`.replace(/, $/, "") : "";
  return html`<div class="ajustes-previa" data-teste="previa-restaurar">
    <p><strong>${quando ? `Cópia de ${quando}` : "Cópia sem data"}</strong></p>
    <ul>
      ${[doCatalogo, dasBuscas, ajustes.length ? `Ajustes: ${ajustes.join(", ")}` : ""].filter(Boolean).map((t) => html`<li key=${t}>${t}</li>`)}
    </ul>
    ${copia.ignorados
      ? html`<p class="ajustes-resultado ajustes-resultado-erro" data-teste="ignorados">
          <${Icone} nome="alerta" tamanho=${20} /><span>${plural(copia.ignorados, "item inválido fica", "itens inválidos ficam")} de fora.</span>
        </p>`
      : null}
    <p class="ajustes-apoio">O que existe aqui e não está na cópia continua como está. Onde houver os dois, vale a cópia, e isso não pode ser desfeito.</p>
  </div>`;
}

/** Duas etapas na mesma folha: colar e conferir; depois ver o que muda e confirmar. */
export function FolhaRestaurar({ aoFechar, inerte }) {
  const { acoes } = usarEstado();
  const [texto, definirTexto] = useState("");
  const [erro, definirErro] = useState("");
  const [copia, definirCopia] = useState(null);
  const [gravando, definirGravando] = useState(false);
  const arquivo = useRef(null);
  const id = usarId("restaurar-texto");

  const conferir = (conteudo) => {
    const r = lerCopia(conteudo);
    definirErro(r.ok ? "" : r.erro);
    definirCopia(r.ok ? r.copia : null);
  };
  const lerArquivo = async (evento) => {
    const escolhido = evento.target.files?.[0];
    evento.target.value = "";
    if (!escolhido) return;
    try {
      const conteudo = await escolhido.text();
      definirTexto(conteudo);
      conferir(conteudo);
    } catch {
      definirErro("Não foi possível ler o arquivo. Cole o texto da cópia.");
    }
  };
  const restaurar = async () => {
    if (gravando) return;
    definirGravando(true);
    const catalogo = colecao("catalogo");
    const buscas = colecao("buscas");
    const { gravados, falhas } = await gravarEmBlocos([
      ...copia.buscas.map((item) => ({ item, gravar: (b) => buscas.gravar(b.id, b) })),
      ...copia.catalogo.map((item) => ({ item, gravar: (i) => catalogo.gravar(i.id, i) })),
    ]);
    const temConfig = Object.keys(copia.config).length > 0;
    const config = temConfig ? await acoes.configurar(copia.config) : { ok: true };
    definirGravando(false);
    if (falhas || !config.ok) {
      definirErro(
        gravados
          ? `Restauração incompleta: ${plural(falhas, "item não foi gravado", "itens não foram gravados")}. Tente de novo; repetir não duplica nada.`
          : "Nada foi gravado. Tente de novo em instantes.",
      );
      return;
    }
    // O rascunho do perfil, se houver, esconderia o que acabou de ser restaurado.
    if (copia.config.perfil) acoes.guardarCampo("ajustes-perfil", undefined);
    aoFechar();
    acoes.avisar(`Restaurados: ${plural(copia.catalogo.length, "imóvel", "imóveis")} e ${plural(copia.buscas.length, "busca", "buscas")}`, { tom: "ok" });
  };

  const rodape = copia
    ? html`<${Botao} variante="secundario" onClick=${() => { definirCopia(null); definirErro(""); }} disabled=${gravando}>Voltar<//>
        <${Botao} onClick=${restaurar} disabled=${gravando} data-teste="confirmar-restaurar">${gravando ? "Restaurando..." : "Restaurar"}<//>`
    : html`<${Botao} onClick=${() => conferir(texto)} data-teste="conferir-copia">Conferir cópia<//>`;

  return html`<${Folha} titulo="Restaurar meus dados" aoFechar=${gravando ? () => {} : aoFechar} inerte=${inerte} rodape=${rodape} idTeste="folha-restaurar">
    ${copia
      ? html`<${Previa} copia=${copia} />${erro ? html`<p class="campo-erro" role="alert" data-teste="erro-restaurar">${erro}</p>` : null}`
      : html`<div class="ajustes-texto">
          <label for=${id}>Cole o texto gerado por "Copiar meus dados" ou escolha o arquivo baixado. Nada muda antes de você confirmar.</label>
          <textarea id=${id} class="campo-area" rows="7" spellcheck=${false} autocomplete="off" autocapitalize="off" value=${texto}
            aria-invalid=${erro ? "true" : undefined} aria-describedby=${erro ? `${id}-erro` : undefined}
            onInput=${(e) => { definirTexto(e.target.value); definirErro(""); }} data-teste="texto-restaurar" />
          ${erro ? html`<p class="campo-erro" role="alert" id=${`${id}-erro`} data-teste="erro-restaurar">${erro}</p>` : null}
          <input type="file" accept=".json,application/json,text/plain" hidden ref=${arquivo} onChange=${lerArquivo} data-teste="arquivo-restaurar" />
          <${Botao} variante="fantasma" icone="documento" onClick=${() => arquivo.current?.click()}>Escolher arquivo<//>
        </div>`}
  <//>`;
}
