/**
 * Campo de formulário com rótulo: texto, número (aceita vírgula) ou dinheiro (reais inteiros).
 * O rótulo fica sempre ligado ao campo por um id estável.
 */
import { html, useEffect, useState } from "../lib/preact-htm.js";
import { numero as formatarNumero } from "../dominio/formato.js";
import { usarId } from "./util.js";

/**
 * Lê um número digitado à brasileira. "12,5" e "12.5" valem 12,5; "1.500" e "1.500,5" usam o ponto
 * como separador de milhar. Texto vazio ou inválido devolve null.
 * @param {string} texto
 * @returns {number | null}
 */
export function lerNumero(texto) {
  let limpo = String(texto ?? "").trim().replace(/\s/g, "");
  if (!limpo) return null;
  if (limpo.includes(",")) limpo = limpo.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(limpo)) limpo = limpo.replace(/\./g, "");
  if (!/^\d+(\.\d+)?$/.test(limpo)) return null;
  const n = Number(limpo);
  return Number.isFinite(n) ? n : null;
}

/** Lê um valor em reais inteiros: só os dígitos contam. */
export function lerDinheiro(texto) {
  const digitos = String(texto ?? "").replace(/\D/g, "").slice(0, 12);
  if (!digitos) return null;
  return Number(digitos);
}

function textoDoValor(tipo, valor) {
  if (tipo === "texto") return typeof valor === "string" ? valor : "";
  if (typeof valor !== "number" || !Number.isFinite(valor)) return "";
  if (tipo === "dinheiro") return formatarNumero(Math.round(valor), 0);
  return String(valor).replace(".", ",");
}

/**
 * @param {object} props
 * @param {string} props.rotulo
 * @param {"texto"|"numero"|"dinheiro"} [props.tipo]
 * @param {string | number | null} props.valor texto, ou número (null quando vazio)
 * @param {(valor: any) => void} props.aoMudar recebe texto, ou número | null
 * @param {string} [props.id] id do campo (padrão: gerado e estável)
 * @param {string} [props.prefixo] ex.: "R$" (padrão para dinheiro)
 * @param {string} [props.sufixo] ex.: "ha"
 * @param {string} [props.ajuda]
 * @param {string} [props.erro]
 * @param {string} [props.marcador] texto de exemplo dentro do campo
 * @param {boolean} [props.rotuloOculto] rótulo só para leitores de tela
 * Demais propriedades (onKeyDown, role, aria-*, data-teste...) vão para o <input>.
 */
export function Campo({
  rotulo,
  tipo = "texto",
  valor,
  aoMudar,
  id,
  prefixo,
  sufixo,
  ajuda,
  erro,
  marcador,
  rotuloOculto,
  ...resto
}) {
  const idCampo = usarId("campo", id);
  const [texto, definirTexto] = useState(() => textoDoValor(tipo, valor));

  // O valor de fora manda quando difere do que o texto atual representa (ex.: atalho, "Limpar tudo").
  useEffect(() => {
    const atual = tipo === "texto" ? texto : tipo === "dinheiro" ? lerDinheiro(texto) : lerNumero(texto);
    const deFora = tipo === "texto" ? (typeof valor === "string" ? valor : "") : (valor ?? null);
    if (atual !== deFora) definirTexto(textoDoValor(tipo, valor));
  }, [valor, tipo]);

  const aoDigitar = (evento) => {
    const bruto = evento.target.value;
    if (tipo === "texto") {
      definirTexto(bruto);
      aoMudar(bruto);
      return;
    }
    if (tipo === "dinheiro") {
      const n = lerDinheiro(bruto);
      const formatado = n === null ? "" : formatarNumero(n, 0);
      definirTexto(formatado);
      // O campo é controlado à mão: o texto formatado substitui o digitado na hora.
      if (evento.target.value !== formatado) evento.target.value = formatado;
      aoMudar(n);
      return;
    }
    const filtrado = bruto.replace(/[^\d.,]/g, "");
    definirTexto(filtrado);
    if (evento.target.value !== filtrado) evento.target.value = filtrado;
    aoMudar(lerNumero(filtrado));
  };

  const idApoio = ajuda || erro ? `${idCampo}-apoio` : undefined;
  const modo = tipo === "dinheiro" ? "numeric" : tipo === "numero" ? "decimal" : undefined;
  const antes = prefixo ?? (tipo === "dinheiro" ? "R$" : null);

  return html`<div class="campo">
    <label class=${rotuloOculto ? "so-leitor" : "campo-rotulo"} for=${idCampo}>${rotulo}</label>
    <div class="campo-caixa">
      ${antes ? html`<span class="campo-prefixo" aria-hidden="true">${antes}</span>` : null}
      <input
        id=${idCampo}
        type="text"
        inputmode=${modo}
        autocomplete="off"
        autocapitalize=${tipo === "texto" ? undefined : "off"}
        spellcheck=${false}
        value=${texto}
        placeholder=${marcador}
        aria-describedby=${idApoio}
        aria-invalid=${erro ? "true" : undefined}
        onInput=${aoDigitar}
        ...${resto}
      />
      ${sufixo ? html`<span class="campo-sufixo" aria-hidden="true">${sufixo}</span>` : null}
    </div>
    ${erro
      ? html`<p class="campo-erro" id=${idApoio}>${erro}</p>`
      : ajuda
        ? html`<p class="campo-ajuda" id=${idApoio}>${ajuda}</p>`
        : null}
  </div>`;
}
