/**
 * Arquivos gerados pelo app (agenda .ics, catálogo .csv, memorando .md, cópia dos dados .json).
 *
 * No artefato, salvar depende da capacidade "downloads" e do aceite da pessoa. No aplicativo Android, da
 * ponte `GarimpoNativo.salvarArquivo`: o WebView não salva sozinho um arquivo gerado pela página. No site
 * comum, usa um link de download. Toda tela que oferece "Baixar" oferece também "Copiar".
 */
import { ambiente, ponteAndroid, usar } from "./plataforma.js";

/** @returns {Promise<boolean>} true quando o botão "Baixar" pode ser mostrado */
export async function podeBaixar() {
  if (ambiente() === "android") return ponteAndroid.salvaArquivos();
  if (ambiente() !== "artefato") return typeof document !== "undefined" && typeof Blob === "function";
  const d = await usar("downloads", { limiteMs: 6000 });
  return Boolean(d && typeof d.save === "function");
}

/**
 * Salva um arquivo de texto. Chame só em resposta a um toque.
 * @param {{nome: string, conteudo: string, tipo?: string}} arquivo
 * @returns {Promise<"salvo" | "recusado" | "indisponivel">}
 */
export async function baixarArquivo({ nome, conteudo, tipo = "text/plain;charset=utf-8" }) {
  const nomeSeguro = String(nome || "arquivo.txt").replace(/[^A-Za-z0-9._-]+/g, "-").slice(0, 80);
  if (ambiente() === "artefato") {
    const d = await usar("downloads", { limiteMs: 6000 });
    if (!d || typeof d.save !== "function") return "indisponivel";
    try {
      await d.save({ filename: nomeSeguro, data: String(conteudo) });
      return "salvo";
    } catch {
      return "recusado";
    }
  }
  if (ambiente() === "android") return ponteAndroid.salvarArquivo(nomeSeguro, String(conteudo), tipo) ? "salvo" : "indisponivel";
  try {
    const url = URL.createObjectURL(new Blob([String(conteudo)], { type: tipo }));
    const a = document.createElement("a");
    a.href = url;
    a.download = nomeSeguro;
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    return "salvo";
  } catch {
    return "indisponivel";
  }
}

/** Campo de CSV: aspas quando preciso e proteção contra fórmulas em planilhas. */
export function campoCsv(valor) {
  if (valor === null || valor === undefined) return "";
  let texto = String(valor);
  if (/^[=+\-@\t\r]/.test(texto) && typeof valor !== "number") texto = `'${texto}`;
  return /[";\n\r]/.test(texto) ? `"${texto.replace(/"/g, '""')}"` : texto;
}

/** Monta um CSV com ponto e vírgula (padrão das planilhas em português) e BOM para acentos. */
export function montarCsv(cabecalho, linhas) {
  const corpo = [cabecalho, ...linhas].map((linha) => linha.map(campoCsv).join(";")).join("\r\n");
  return `\uFEFF${corpo}\r\n`;
}

function dobrarLinhaIcs(linha) {
  const partes = [];
  let resto = linha;
  while (resto.length > 73) {
    partes.push(resto.slice(0, 73));
    resto = ` ${resto.slice(73)}`;
  }
  partes.push(resto);
  return partes.join("\r\n");
}

function textoIcs(texto) {
  return String(texto ?? "").replace(/\\/g, "\\\\").replace(/\r?\n/g, "\\n").replace(/([,;])/g, "\\$1");
}

function carimboUtc(ms) {
  return new Date(ms).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
}

/**
 * Evento de calendário (.ics) para um leilão, com lembretes na véspera e uma hora antes. Com `diaInteiro`
 * ("AAAAMMDD", para anúncio sem hora) o compromisso ocupa o dia e só tem o lembrete da véspera.
 * @param {{id: string, titulo: string, inicioMs: number, duracaoMin?: number, diaInteiro?: string, descricao?: string,
 *   url?: string, local?: string, agoraMs: number}} evento
 * @returns {string | null} null quando a data é inválida
 */
export function eventoIcs({ id, titulo, inicioMs, duracaoMin = 60, diaInteiro = "", descricao = "", url = "", local = "", agoraMs }) {
  if (!Number.isFinite(inicioMs)) return null;
  const linhas = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Garimpo Rural//Leiloes//PT-BR",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    "BEGIN:VEVENT",
    `UID:${String(id).replace(/[^A-Za-z0-9-]/g, "")}-${carimboUtc(inicioMs)}@garimpo-rural`,
    `DTSTAMP:${carimboUtc(Number.isFinite(agoraMs) ? agoraMs : inicioMs)}`,
    ...(diaInteiro
      ? [`DTSTART;VALUE=DATE:${diaInteiro}`]
      : [`DTSTART:${carimboUtc(inicioMs)}`, `DTEND:${carimboUtc(inicioMs + duracaoMin * 60000)}`]),
    `SUMMARY:${textoIcs(titulo)}`,
  ];
  if (descricao) linhas.push(`DESCRIPTION:${textoIcs(descricao)}`);
  if (local) linhas.push(`LOCATION:${textoIcs(local)}`);
  if (typeof url === "string" && url.startsWith("https://")) linhas.push(`URL:${url}`);
  const lembrete = (texto, antes) =>
    linhas.push("BEGIN:VALARM", "ACTION:DISPLAY", `DESCRIPTION:${texto}`, `TRIGGER:${antes}`, "END:VALARM");
  lembrete("Leilão amanhã", "-P1D");
  if (!diaInteiro) lembrete("Leilão em uma hora", "-PT1H");
  linhas.push("END:VEVENT", "END:VCALENDAR");
  return `${linhas.map(dobrarLinhaIcs).join("\r\n")}\r\n`;
}
