/**
 * Mecanismo de folhas da casca: usa uma tela de mentira no lugar de telas/ajustes.js, com duas folhas
 * declaradas na exportação `folhas`, e confere abrir, empilhar, fechar (Esc, voltar, botão), foco e erro.
 * Rodar: node app/tests/e2e/folhas.mjs
 */
import assert from "node:assert/strict";
import { comNavegador } from "./apoio.mjs";

const TELA = `
import { html } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { Folha } from "../ui/Folha.js";
import { Botao } from "../ui/Botao.js";
export default function Tela() {
  const { acoes } = usarEstado();
  return html\`<h1>Teste</h1><\${Botao} id="abrir" onClick=\${() => acoes.abrirFolha("um", { n: 7 })}>Abrir<//>
    <\${Botao} id="quebrar" onClick=\${() => acoes.abrirFolha("quebrada")}>Quebrar<//>\`;
}
function Um({ dados, aoFechar, inerte }) {
  const { acoes } = usarEstado();
  return html\`<\${Folha} titulo=\${"Folha " + dados.n} aoFechar=\${aoFechar} inerte=\${inerte} idTeste="um">
    <\${Botao} id="outra" onClick=\${() => acoes.abrirFolha("dois")}>Outra<//><//>\`;
}
const Dois = ({ aoFechar, inerte }) => html\`<\${Folha} titulo="Segunda" aoFechar=\${aoFechar} inerte=\${inerte} idTeste="dois">Oi<//>\`;
export const folhas = { um: Um, dois: Dois };
`;

const t = (nome) => `[data-teste="${nome}"]`;

await comNavegador(async ({ abrir }) => {
  for (const modo of ["web", "artefato"]) {
    const { pagina, problemas, foto, fechar } = await abrir({ modo });
    await pagina.route("**/js/telas/ajustes.js", (rota) => rota.fulfill({ contentType: "text/javascript", body: TELA }));
    await pagina.reload();
    await pagina.locator(t("aba-ajustes")).click();
    const sumiu = (nome) => pagina.waitForSelector(t(nome), { state: "detached" });
    const focoEm = () => pagina.evaluate(() => document.activeElement?.id ?? "");

    await pagina.locator("#abrir").click();
    await pagina.waitForSelector(t("um"));
    assert.equal(await pagina.locator(".folha-titulo").innerText(), "Folha 7");
    assert.equal(await pagina.evaluate(() => document.querySelector(".casca").inert), true);
    assert.ok(await pagina.evaluate(() => document.activeElement.closest(".folha") !== null), "o foco entra na folha");
    await foto(`folhas-${modo}`);

    // Empilha a segunda; Esc fecha uma de cada vez.
    await pagina.locator("#outra").click();
    await pagina.waitForSelector(t("dois"));
    await pagina.keyboard.press("Escape");
    await sumiu("dois");
    assert.equal(await pagina.locator(t("um")).count(), 1);
    await pagina.keyboard.press("Escape");
    await sumiu("um");
    await pagina.waitForTimeout(200);
    assert.equal(await focoEm(), "abrir", `${modo}: o foco volta para quem abriu`);
    assert.equal(await pagina.locator(t("tela-ajustes")).count(), 1, `${modo}: fechar a folha não troca de tela`);

    // Botão voltar do aparelho fecha a folha e mantém a tela (fora do artefato).
    await pagina.locator("#abrir").click();
    await pagina.waitForSelector(t("um"));
    if (modo === "web") await pagina.goBack();
    else await pagina.locator(t("folha-fechar")).click();
    await sumiu("um");
    assert.equal(await pagina.locator(t("tela-ajustes")).count(), 1);
    assert.equal(await pagina.evaluate(() => document.querySelector(".casca").inert), false);

    // Folha que ninguém declarou não abre nem trava a tela.
    await pagina.locator("#quebrar").click();
    await pagina.waitForTimeout(100);
    assert.equal(await pagina.evaluate(() => document.querySelector(".casca").inert), false);
    assert.deepEqual(problemas, []);
    await fechar();
    console.log(`ok: folhas em ${modo}`);
  }

  // Tela que falha ao desenhar: mensagem na tela, abas continuam funcionando.
  const { pagina, foto, fechar } = await abrir({});
  await pagina.route("**/js/telas/ajustes.js", (rota) =>
    rota.fulfill({ contentType: "text/javascript", body: "export default function T() { throw new Error('de propósito'); }" }),
  );
  await pagina.reload();
  await pagina.locator(t("aba-ajustes")).click();
  await pagina.waitForSelector(t("falha"));
  await foto("casca-falha");
  await pagina.locator(t("aba-explorar")).click();
  await pagina.waitForSelector(t("cartao"));
  await fechar();
  console.log("ok: tela com erro não derruba o app");
});
console.log("Folhas: tudo certo.");
