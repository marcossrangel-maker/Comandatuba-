/** Frase com a data das referências: "conferidas" só quando toda a lista à vista foi conferida na fonte oficial. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { textoDaConferencia } from "../../js/ui/Referencias.js";

const CONFERIDA = { ref: "Lei de exemplo, art. 1", conferencia: "oficial" };
const SO_NA_BUSCA = { ref: "Lei de exemplo, art. 2", conferencia: "busca" };
const regra = (extra) => ({ base_legal: [CONFERIDA], jurisprudencia: [], confirmar: [], ...extra });

test("todas conferidas na fonte oficial: diz conferidas", () => {
  assert.equal(textoDaConferencia("30/12/2026", [regra()]), "Referências conferidas em 30/12/2026.");
  assert.equal(textoDaConferencia("30/12/2026", []), "Referências conferidas em 30/12/2026.");
  assert.equal(textoDaConferencia("", [regra()]), "");
});

test("alguma com o selo: diz revisadas e o que o selo quer dizer", () => {
  const esperado =
    'Referências revisadas em 30/12/2026. As que trazem o selo "Não conferido na fonte oficial" ainda não foram conferidas no texto oficial: confira antes de usar.';
  assert.equal(textoDaConferencia("30/12/2026", [regra(), regra({ base_legal: [CONFERIDA, SO_NA_BUSCA] })]), esperado);
  assert.equal(textoDaConferencia("30/12/2026", [regra({ jurisprudencia: [SO_NA_BUSCA] })]), esperado);
});

test("só pendência, sem o selo: não cita um selo que não está na tela", () => {
  for (const extra of [{ confirmar: ["[CONFIRMAR: redação vigente]"] }, { base_legal: [{ ...CONFERIDA, verificado: false }] }, { jurisprudencia: [{ confirmado: false }] }]) {
    const texto = textoDaConferencia("30/12/2026", [regra(extra)]);
    assert.match(texto, /^Referências revisadas em 30\/12\/2026\. Ainda há pontos a conferir/);
    assert.doesNotMatch(texto, /selo/);
  }
});
