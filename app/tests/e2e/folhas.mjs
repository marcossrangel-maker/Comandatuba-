/**
 * Mecanismo de folhas da casca: usa uma tela de mentira no lugar de telas/ajustes.js, com duas folhas
 * declaradas na exportação `folhas`, e confere abrir, empilhar, fechar (Esc, voltar, botão), foco, histórico, erro
 * e o lugar dos avisos com uma folha aberta.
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
    <\${Botao} id="cheia" onClick=\${() => acoes.abrirFolha("cheia")}>Cheia<//>
    <\${Botao} id="informar" onClick=\${() => acoes.avisar("Imóvel acompanhado")}>Informar<//>
    <\${Botao} id="desfazer" onClick=\${() => acoes.avisar("Saiu do catálogo", { acao: { rotulo: "Desfazer", aoAcionar() {} } })}>Com desfazer<//>
    <\${Botao} id="quebrar" onClick=\${() => acoes.abrirFolha("quebrada")}>Quebrar<//>\`;
}
function Um({ dados, aoFechar, inerte }) {
  const { acoes } = usarEstado();
  return html\`<\${Folha} titulo=\${"Folha " + dados.n} aoFechar=\${aoFechar} inerte=\${inerte} idTeste="um">
    <\${Botao} id="outra" onClick=\${() => acoes.abrirFolha("dois")}>Outra<//>
    <a id="sair" href="#catalogo">Ir para o catálogo</a><//>\`;
}
const Dois = ({ aoFechar, inerte }) => html\`<\${Folha} titulo="Segunda" aoFechar=\${aoFechar} inerte=\${inerte} idTeste="dois">Oi<//>\`;
const Cheia = ({ aoFechar, inerte }) => html\`<\${Folha} titulo="Opções" cheia aoFechar=\${aoFechar} inerte=\${inerte} idTeste="cheia"
  rodape=\${html\`<\${Botao}>Aplicar<//>\`}>\${Array.from({ length: 30 }, (_, i) => html\`<p key=\${i}><\${Botao} classe="opcao">Opção \${i + 1}<//></p>\`)}<//>\`;
export const folhas = { um: Um, dois: Dois, cheia: Cheia };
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

    // Esc no instante em que a folha entra na página, no primeiro quadro: fecha e devolve o foco.
    await pagina.evaluate(() => {
      const observador = new MutationObserver(() => {
        if (!document.querySelector(".folha")) return;
        observador.disconnect();
        // Logo depois do quadro em que o fundo fica inerte e perde o foco.
        const canal = new MessageChannel();
        canal.port1.onmessage = () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
        requestAnimationFrame(() => canal.port2.postMessage(0));
      });
      observador.observe(document.getElementById("app"), { childList: true, subtree: true });
      document.getElementById("abrir").focus();
      document.getElementById("abrir").click();
    });
    await pagina.waitForTimeout(400);
    assert.equal(await pagina.locator(t("um")).count(), 0, `${modo}: o Esc imediato fecha a folha`);
    assert.equal(await focoEm(), "abrir", `${modo}: o foco volta mesmo com o Esc imediato`);

    // Voltar (do aparelho ou do navegador) fecha só a folha de cima e mantém a tela, também no artefato.
    const naTela = () => pagina.evaluate(() => ({ hash: location.hash, folhas: document.querySelectorAll(".folha").length }));
    await pagina.locator("#abrir").click();
    await pagina.waitForSelector(t("um"));
    await pagina.goBack();
    await sumiu("um");
    await pagina.waitForTimeout(200);
    assert.deepEqual(await naTela(), { hash: "#ajustes", folhas: 0 }, `${modo}: voltar fecha a folha e fica na tela`);
    assert.equal(await pagina.evaluate(() => document.querySelector(".casca").inert), false);
    assert.equal(await focoEm(), "abrir", `${modo}: o foco volta para quem abriu`);

    // Folha sobre folha: um voltar para cada uma; o terceiro, enfim, sai da tela.
    await pagina.locator("#abrir").click();
    await pagina.locator("#outra").click();
    await pagina.waitForSelector(t("dois"));
    await pagina.goBack();
    await sumiu("dois");
    assert.deepEqual(await naTela(), { hash: "#ajustes", folhas: 1 }, `${modo}: o primeiro voltar fecha só a de cima`);
    await pagina.goBack();
    await sumiu("um");
    assert.deepEqual(await naTela(), { hash: "#ajustes", folhas: 0 });
    await pagina.goBack();
    await pagina.waitForSelector(t("tela-explorar"));
    await pagina.locator(t("aba-ajustes")).click();

    // Dois voltares seguidos, sem esperar o desenho entre eles.
    await pagina.locator("#abrir").click();
    await pagina.locator("#outra").click();
    await pagina.waitForSelector(t("dois"));
    await pagina.evaluate(() => {
      history.back();
      setTimeout(() => history.back(), 0);
    });
    await sumiu("um");
    await pagina.waitForTimeout(200);
    assert.deepEqual(await naTela(), { hash: "#ajustes", folhas: 0 }, `${modo}: dois voltares seguidos fecham duas folhas`);

    // Fechada por Esc ou pelo botão, a folha não deixa entrada para trás: o voltar seguinte troca de tela.
    await pagina.locator("#abrir").click();
    await pagina.locator("#outra").click();
    await pagina.waitForSelector(t("dois"));
    await pagina.keyboard.press("Escape");
    await sumiu("dois");
    await pagina.locator(`${t("um")} ${t("folha-fechar")}`).click();
    await sumiu("um");
    await pagina.waitForTimeout(200);
    await pagina.goBack();
    await pagina.waitForSelector(t("tela-explorar"));
    await pagina.locator(t("aba-ajustes")).click();

    // Fechar e reabrir na hora: a folha nova fica, e o voltar ainda a fecha.
    await pagina.locator("#abrir").click();
    await pagina.waitForSelector(t("um"));
    await pagina.evaluate(async () => {
      document.querySelector('[data-teste="folha-fechar"]').click();
      await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
      document.getElementById("abrir").click();
    });
    await pagina.waitForTimeout(300);
    assert.deepEqual(await naTela(), { hash: "#ajustes", folhas: 1 }, `${modo}: reabrir logo depois de fechar`);
    await pagina.goBack();
    await sumiu("um");
    assert.equal((await naTela()).hash, "#ajustes");

    // Link dentro da folha: troca de tela; um só voltar retorna à tela, sem a folha e sem voltar perdido.
    await pagina.locator("#abrir").click();
    await pagina.locator("#sair").click();
    await pagina.waitForSelector(t("tela-catalogo"));
    assert.equal((await naTela()).folhas, 0);
    await pagina.goBack();
    await pagina.waitForSelector(t("tela-ajustes"));
    await pagina.waitForTimeout(200);
    assert.deepEqual(await naTela(), { hash: "#ajustes", folhas: 0 });
    await pagina.goBack();
    await pagina.waitForSelector(t("tela-explorar"));
    await pagina.locator(t("aba-ajustes")).click();

    // Página recarregada com a folha aberta (nova versão publicada): o voltar continua certo.
    await pagina.locator("#abrir").click();
    await pagina.waitForSelector(t("um"));
    if (modo === "artefato") {
      await pagina.evaluate(() => void setTimeout(() => window.__falso.simularNovaVersao(), 0));
      await pagina.waitForTimeout(1500);
      await pagina.waitForSelector(t("um"));
      await pagina.goBack();
      await sumiu("um");
    } else {
      await pagina.reload();
      await pagina.waitForSelector(t("tela-ajustes"));
    }
    await pagina.waitForTimeout(300);
    assert.deepEqual(await naTela(), { hash: "#ajustes", folhas: 0 }, `${modo}: depois da recarga`);
    await pagina.goBack();
    await pagina.waitForSelector(t("tela-explorar"));
    await pagina.locator(t("aba-ajustes")).click();

    // Folha que ninguém declarou não abre nem trava a tela.
    await pagina.locator("#quebrar").click();
    await pagina.waitForTimeout(100);
    assert.equal(await pagina.evaluate(() => document.querySelector(".casca").inert), false);
    assert.deepEqual(problemas, []);
    await fechar();
    console.log(`ok: folhas em ${modo}`);
  }

  // Avisos e folhas: o que só informa sai; o que tem "Desfazer" fica, sem cobrir a folha nem o que há nela.
  for (const [nome, tela, tema] of [["360", { width: 360, height: 740 }, "dark"], ["390", { width: 390, height: 844 }, "light"], ["1280", { width: 1280, height: 800 }, "light"]]) {
    const { pagina, problemas, foto, fechar } = await abrir({ tela, tema, reduzido: true });
    await pagina.route("**/js/telas/ajustes.js", (rota) => rota.fulfill({ contentType: "text/javascript", body: TELA }));
    await pagina.reload();
    await pagina.locator(t("aba-ajustes")).click();
    const aviso = pagina.locator(t("aviso"));
    for (const folha of ["abrir", "cheia"]) {
      await pagina.locator("#informar").click();
      await aviso.waitFor();
      const altura = (await aviso.boundingBox()).height;
      assert.ok(altura <= 48, `${nome}: aviso de uma linha com ${altura}px`);
      await pagina.locator("#desfazer").click();
      await pagina.waitForFunction((s) => document.querySelectorAll(s).length === 2, t("aviso"));
      await pagina.locator(`#${folha}`).click();
      await pagina.waitForSelector(".folha");
      await pagina.waitForTimeout(100);
      assert.deepEqual(await pagina.locator(".aviso-texto").allInnerTexts(), ["Saiu do catálogo"], `${nome}, ${folha}: só fica o que dá para desfazer`);
      const cobertos = await pagina.evaluate(() => {
        const a = document.querySelector(".aviso").getBoundingClientRect();
        const corpo = document.querySelector(".folha-corpo").getBoundingClientRect();
        return [...document.querySelectorAll(".folha button, .folha a, .folha h2")]
          .filter((el) => {
            const r = el.getBoundingClientRect();
            // Só o que está à vista: dentro da área que rola ou fora dela (cabeçalho e rodapé).
            const visivel = !el.closest(".folha-corpo") || (r.bottom > corpo.top && r.top < corpo.bottom);
            return visivel && a.top < Math.min(r.bottom, el.closest(".folha-corpo") ? corpo.bottom : r.bottom) && a.bottom > Math.max(r.top, el.closest(".folha-corpo") ? corpo.top : r.top) && a.left < r.right && a.right > r.left;
          })
          .map((el) => el.textContent.trim());
      });
      assert.deepEqual(cobertos, [], `${nome}, ${folha}: o aviso cobre a folha`);
      const caixa = await aviso.boundingBox();
      assert.ok(caixa.y >= 0 && caixa.y + caixa.height <= tela.height, `${nome}, ${folha}: aviso fora da tela`);
      await foto(`folhas-aviso-${nome}-${folha}`);
      await pagina.locator(".aviso-acao").click();
      await aviso.waitFor({ state: "detached" });
      await pagina.keyboard.press("Escape");
      await pagina.waitForSelector(".folha", { state: "detached" });
    }
    assert.deepEqual(problemas, []);
    await fechar();
    console.log(`ok: avisos com folha aberta (${nome})`);
  }

  // Navegador que recusa entradas novas no histórico: o voltar fecha a folha assim mesmo.
  {
    const { pagina, problemas, fechar } = await abrir({
      modo: "artefato",
      antes: (p) =>
        p.addInitScript(() => {
          history.pushState = () => {
            throw new DOMException("recusado", "SecurityError");
          };
        }),
    });
    await pagina.route("**/js/telas/ajustes.js", (rota) => rota.fulfill({ contentType: "text/javascript", body: TELA }));
    await pagina.reload();
    await pagina.locator(t("aba-ajustes")).click();
    await pagina.locator("#abrir").click();
    await pagina.locator("#outra").click();
    await pagina.waitForSelector(t("dois"));
    for (const [nome, restam] of [["dois", 1], ["um", 0]]) {
      await pagina.goBack();
      await pagina.waitForSelector(t(nome), { state: "detached" });
      await pagina.waitForTimeout(100);
      assert.equal(await pagina.locator(".folha").count(), restam);
      assert.equal(await pagina.evaluate(() => location.hash), "#ajustes");
    }
    await pagina.goBack();
    await pagina.waitForSelector(t("tela-explorar"));
    assert.deepEqual(problemas, []);
    await fechar();
    console.log("ok: voltar sem acesso ao histórico");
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
