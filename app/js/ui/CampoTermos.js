/**
 * Campo de termos: cada palavra ou expressão vira um chip. Enter, vírgula, "Adicionar" ou sair do campo
 * confirmam o que foi digitado, para nada ficar esquecido ao aplicar o filtro.
 */
import { html, useEffect, useRef, useState } from "../lib/preact-htm.js";
import { semAcento } from "../dominio/formato.js";
import { Botao } from "./Botao.js";
import { Campo } from "./Campo.js";
import { Chip } from "./Chip.js";
import { usarId } from "./util.js";

/** Tempo para o toque em curso terminar antes de o conteúdo mudar de lugar. */
const ESPERA_DO_TOQUE_MS = 300;

const igual = (a, b) => semAcento(a).toLowerCase() === semAcento(b).toLowerCase();

/** Junta à lista os termos do texto (separados por vírgula), sem repetir. */
export function juntarTermos(termos, texto) {
  const saida = [...termos];
  for (const parte of String(texto ?? "").split(",")) {
    const termo = parte.trim().replace(/\s+/g, " ").slice(0, 60);
    if (termo && !saida.some((t) => igual(t, termo))) saida.push(termo);
  }
  return saida;
}

/**
 * @param {object} props
 * @param {string} props.rotulo
 * @param {string} [props.marcador]
 * @param {string} [props.ajuda]
 * @param {string[]} props.termos
 * @param {(termos: string[]) => void} props.aoMudar
 * @param {(texto: string) => void} [props.aoDigitar] recebe o texto ainda não confirmado, e "" quando o campo esvazia
 * @param {number} [props.limpar] quando o número muda, o texto digitado e ainda não confirmado é apagado
 * @param {string} [props.idTeste]
 */
export function CampoTermos({ rotulo, marcador, ajuda, termos, aoMudar, aoDigitar, limpar = 0, idTeste }) {
  const [texto, definirTexto] = useState("");
  // Apagar por aqui, e não recriando o campo: um campo com foco, ao sair da tela, confirmaria o texto (aoSair).
  useEffect(() => {
    if (!limpar) return;
    descongelar();
    definirTexto("");
  }, [limpar]);
  // Quem usa o campo sabe o que está digitado e ainda não virou chip, inclusive quando o campo é esvaziado.
  useEffect(() => {
    aoDigitar?.(texto);
  }, [texto]);
  // Lista mostrada enquanto o toque que tirou o foco do campo ainda não terminou (ver aoSair).
  const [congelados, definirCongelados] = useState(null);
  const espera = useRef(0);
  useEffect(() => () => clearTimeout(espera.current), []);
  const idAjuda = usarId("termos-ajuda");
  const visiveis = congelados ?? termos;

  const confirmar = (valor = texto) => {
    const proximos = juntarTermos(termos, valor);
    if (proximos.length !== termos.length) aoMudar(proximos);
    descongelar();
    definirTexto("");
  };

  const descongelar = () => {
    clearTimeout(espera.current);
    definirCongelados(null);
  };

  // Ao sair do campo o termo entra no filtro na hora, mas o chip só aparece depois: se ele surgisse agora,
  // empurraria o botão que a pessoa está tocando e o toque se perderia.
  const aoSair = () => {
    const proximos = juntarTermos(termos, texto);
    if (proximos.length === termos.length) {
      definirTexto("");
      return;
    }
    definirCongelados(termos);
    aoMudar(proximos);
    clearTimeout(espera.current);
    espera.current = setTimeout(() => {
      definirCongelados(null);
      definirTexto("");
    }, ESPERA_DO_TOQUE_MS);
  };

  // Vírgula separa termos, inclusive em texto colado. Num efeito, para o campo chegar a mostrar o texto antes
  // de ser esvaziado (ele só se atualiza quando o valor recebido muda).
  useEffect(() => {
    if (texto.includes(",")) confirmar(texto);
  }, [texto]);

  return html`<div class="termos">
    <div class="termos-linha">
      <${Campo}
        rotulo=${rotulo}
        marcador=${marcador}
        aria-describedby=${ajuda ? idAjuda : undefined}
        valor=${texto}
        aoMudar=${(novo) => {
          descongelar();
          definirTexto(novo);
        }}
        onKeyDown=${(evento) => {
          if (evento.key !== "Enter") return;
          evento.preventDefault();
          confirmar();
        }}
        onBlur=${aoSair}
        data-teste=${idTeste}
      />
      ${texto.trim()
        ? html`<${Botao} variante="secundario" onMouseDown=${(e) => e.preventDefault()} onClick=${() => confirmar()}>Adicionar<//>`
        : null}
    </div>
    ${visiveis.length
      ? html`<div class="chips">
          ${visiveis.map(
            (termo) => html`<${Chip} key=${termo} classe="chip-ativo" aoRemover=${() => aoMudar(termos.filter((t) => t !== termo))}
              >${termo}<//
            >`,
          )}
        </div>`
      : null}
    ${ajuda ? html`<p class="filtros-ajuda" id=${idAjuda}>${ajuda}</p>` : null}
  </div>`;
}
