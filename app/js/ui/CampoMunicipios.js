/**
 * Campo de municípios: digitação com sugestões (caixa de combinação) e escolhidos em chips removíveis.
 * Teclado: setas percorrem as sugestões, Enter escolhe, Esc fecha a lista (sem fechar a folha).
 */
import { html, useEffect, useMemo, useRef, useState } from "../lib/preact-htm.js";
import { plural, semAcento } from "../dominio/formato.js";
import { Campo } from "./Campo.js";
import { Chip } from "./Chip.js";
import { Icone } from "./icones.js";
import { classes, usarId } from "./util.js";

/**
 * Texto para comparar: sem acento, minúsculo, com apóstrofo e hífen tratados como espaço. Grafias que
 * variam (São Luiz ou São Luís, Itapevy ou Itapevi) contam como iguais.
 */
function chave(texto) {
  return semAcento(String(texto ?? ""))
    .toLowerCase()
    .replace(/z/g, "s")
    .replace(/y/g, "i")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

/**
 * Municípios cujo nome combina com o texto: primeiro os que começam por ele, depois os que têm uma palavra
 * que começa por ele, por fim os que o contêm. Empate: mais imóveis primeiro, depois os mais perto da capital.
 * @param {Array<{ibge: number, nome: string}>} lista
 * @param {string} texto
 * @param {{limite?: number, fora?: number[], quantos?: Map<number, number>}} [opcoes] fora: códigos a omitir
 * @returns {object[]}
 */
export function buscarMunicipios(lista, texto, { limite = 7, fora = [], quantos = new Map() } = {}) {
  const alvo = chave(texto);
  if (!alvo) return [];
  const achados = [];
  for (const municipio of lista) {
    if (fora.includes(municipio.ibge)) continue;
    const nome = chave(municipio.nome);
    const posicao = nome.startsWith(alvo) ? 0 : nome.includes(` ${alvo}`) ? 1 : nome.includes(alvo) ? 2 : -1;
    if (posicao >= 0) achados.push({ municipio, posicao, exato: nome === alvo, n: quantos.get(municipio.ibge) ?? 0 });
  }
  achados.sort(
    (a, b) =>
      Number(b.exato) - Number(a.exato) ||
      a.posicao - b.posicao ||
      b.n - a.n ||
      (a.municipio.dist_capital_km ?? Infinity) - (b.municipio.dist_capital_km ?? Infinity) ||
      a.municipio.nome.localeCompare(b.municipio.nome, "pt-BR"),
  );
  return achados.slice(0, limite).map((a) => a.municipio);
}

/**
 * @param {object} props
 * @param {Array<{ibge: number, nome: string, dist_capital_km?: number}>} props.lista municípios oferecidos
 * @param {Map<number, number>} props.quantos imóveis por código IBGE
 * @param {number[]} props.escolhidos códigos IBGE
 * @param {(codigos: number[]) => void} props.aoMudar
 * @param {(ibge: number) => (string | undefined)} props.nomeMunicipio
 */
export function CampoMunicipios({ lista, quantos, escolhidos, aoMudar, nomeMunicipio }) {
  const [texto, definirTexto] = useState("");
  const [aberta, definirAberta] = useState(false);
  const [ativo, definirAtivo] = useState(0);
  const idLista = usarId("municipios-lista");
  const raiz = useRef(null);
  const fechamento = useRef(0);
  useEffect(() => () => clearTimeout(fechamento.current), []);

  const sugestoes = useMemo(
    () => buscarMunicipios(lista, texto, { fora: escolhidos, quantos }),
    [lista, texto, escolhidos, quantos],
  );
  const digitando = texto.trim() !== "";
  const mostrar = aberta && digitando;
  const indice = Math.min(ativo, Math.max(sugestoes.length - 1, 0));

  // Com o teclado do celular aberto sobra pouca tela: o campo sobe para as sugestões caberem. Sem rolagem
  // suave: a tecla seguinte a interromperia no meio do caminho.
  useEffect(() => {
    if (mostrar) raiz.current?.scrollIntoView({ block: "start" });
  }, [mostrar]);

  // O texto digitado sozinho não filtra. A mensagem fica enquanto ele estiver no campo, mesmo com a lista fechada.
  let aviso = "";
  if (digitando && sugestoes.length === 0) {
    aviso = "Nenhum município paulista com esse nome. O que está escrito aqui não entra no filtro.";
  } else if (digitando && !mostrar) {
    aviso = "Para filtrar pela cidade, escolha o nome na lista. Só digitar não entra no filtro.";
  }

  const escolher = (municipio) => {
    aoMudar([...escolhidos, municipio.ibge]);
    definirTexto("");
    definirAtivo(0);
    definirAberta(false);
    raiz.current?.querySelector("input")?.focus({ preventScroll: true });
  };

  const aoTeclar = (evento) => {
    if (evento.key === "Escape" && mostrar) {
      evento.preventDefault();
      definirAberta(false);
    } else if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
      if (!digitando || sugestoes.length === 0) return;
      evento.preventDefault();
      if (!mostrar) definirAberta(true);
      else definirAtivo((indice + (evento.key === "ArrowDown" ? 1 : -1) + sugestoes.length) % sugestoes.length);
    } else if (evento.key === "Enter") {
      evento.preventDefault();
      if (mostrar && sugestoes[indice]) escolher(sugestoes[indice]);
    }
  };

  return html`<div
    class="municipios"
    ref=${raiz}
    onfocusout=${(evento) => {
      if (raiz.current?.contains(evento.relatedTarget)) return;
      // A lista ocupa lugar na folha: fechar já moveria o botão que está sendo tocado, e o toque se perderia.
      clearTimeout(fechamento.current);
      fechamento.current = setTimeout(() => definirAberta(false), 300);
    }}
  >
    <${Campo}
      rotulo="Cidade"
      marcador="Digite o nome da cidade"
      valor=${texto}
      aoMudar=${(novo) => {
        definirTexto(novo);
        definirAtivo(0);
        definirAberta(true);
      }}
      onFocus=${() => {
        clearTimeout(fechamento.current);
        definirAberta(true);
      }}
      onKeyDown=${aoTeclar}
      role="combobox"
      aria-autocomplete="list"
      aria-expanded=${mostrar ? "true" : "false"}
      aria-controls=${idLista}
      aria-activedescendant=${mostrar && sugestoes.length ? `${idLista}-${indice}` : undefined}
      data-teste="campo-municipio"
    />
    <ul class="municipios-lista" id=${idLista} role="listbox" aria-label="Municípios sugeridos" hidden=${!mostrar || !sugestoes.length}>
      ${mostrar
        ? sugestoes.map((municipio, i) => {
            const n = quantos.get(municipio.ibge) ?? 0;
            return html`<li
              key=${municipio.ibge}
              id=${`${idLista}-${i}`}
              class=${classes("municipios-opcao", i === indice && "municipios-opcao-ativa")}
              role="option"
              aria-selected=${i === indice ? "true" : "false"}
              data-teste="opcao-municipio"
              onMouseDown=${(evento) => evento.preventDefault()}
              onClick=${() => escolher(municipio)}
            >
              <${Icone} nome="localizacao" tamanho=${20} />
              <span class="municipios-nome">${municipio.nome}</span>
              <span class="municipios-apoio">${n > 0
                ? plural(n, "imóvel", "imóveis")
                : typeof municipio.dist_capital_km === "number"
                  ? `${municipio.dist_capital_km} km`
                  : ""}</span>
            </li>`;
          })
        : null}
    </ul>
    <p class="filtros-ajuda" role="status" data-teste="municipio-aviso">${aviso}</p>
    ${escolhidos.length
      ? html`<div class="chips">
          ${escolhidos.map(
            (ibge) => html`<${Chip}
              key=${ibge}
              classe="chip-ativo"
              aoRemover=${() => aoMudar(escolhidos.filter((c) => c !== ibge))}
              data-teste="municipio-escolhido"
              >${nomeMunicipio(ibge) ?? `Município ${ibge}`}<//
            >`,
          )}
        </div>`
      : null}
  </div>`;
}
