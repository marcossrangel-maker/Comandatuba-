/** Regras da tela Buscas salvas (js/telas/buscas/calculo.js). */
import test from "node:test";
import assert from "node:assert/strict";
import {
  LIMITE_NOME,
  SUGESTOES,
  contagemDaBusca,
  desfechoDaEdicao,
  documentoDaBusca,
  erroDoNome,
  nomeDaCopia,
  nomeLivre,
  nomeNovoDaBusca,
  sugestoesPendentes,
  textoDaConfirmacao,
} from "../../js/telas/buscas/calculo.js";
import { filtroPadrao, normalizarFiltro } from "../../js/dominio/filtros.js";
import { deIso } from "../../js/dominio/imovel.js";

const agora = deIso("2026-12-29T09:00:00-03:00");

test("contagemDaBusca conta os que combinam e os novos entre eles", () => {
  const imoveis = ["a", "b", "c"].map((id) => ({ id, tipo: id === "c" ? "haras" : "sitio", status: "aberto", pracas: [] }));
  assert.deepEqual(contagemDaBusca({ tipos: ["sitio"] }, imoveis, new Set(["b", "c"]), agora), { total: 2, novos: 1 });
});

test("sugestões somem ao serem criadas e quando a pessoa já tem busca própria", () => {
  assert.equal(sugestoesPendentes([]).length, 3);
  const criada = documentoDaBusca({ ...SUGESTOES[0], agora });
  assert.deepEqual(sugestoesPendentes([criada]).map((s) => s.chave), ["sitios", "desagio"]);
  assert.deepEqual(sugestoesPendentes([{ ...criada, nome: "Outro nome" }]).map((s) => s.chave), ["sitios", "desagio"]);
  assert.deepEqual(sugestoesPendentes([criada, { id: "x", nome: "Minha", tipos: ["haras"] }]), []);
});

test("a sugestão de deságio não aceita anúncio sem avaliação", () => {
  const s = SUGESTOES.find((x) => x.chave === "desagio");
  const base = { tipo: "sitio", status: "aberto", pracas: [], lance_min: 50 };
  const imoveis = [{ id: "a", ...base, avaliacao: 100 }, { id: "b", ...base }, { id: "c", ...base, avaliacao: 60 }];
  assert.equal(contagemDaBusca(s.filtro, imoveis, new Set(), agora).total, 1);
});

test("documentoDaBusca segue o contrato", () => {
  const d = documentoDaBusca({ nome: "  Sítios ", filtro: { id: "velho", tipos: ["sitio"], extra: 1 }, agora, sorteio: 0.5 });
  assert.match(d.id, /^b[0-9a-z]+$/);
  assert.notEqual(d.id, documentoDaBusca({ nome: "x", filtro: {}, agora, sorteio: 0.9 }).id);
  assert.equal(d.nome, "Sítios");
  assert.deepEqual([d.ativo, d.notificar, d.criada_em, d.extra], [true, true, "2026-12-29T09:00:00-03:00", undefined]);
  assert.deepEqual(normalizarFiltro(d), normalizarFiltro({ tipos: ["sitio"] }));
});

test("nomes: vazio, repetido e cópia", () => {
  const buscas = [{ id: "1", nome: "Sítios" }, { id: "2", nome: "Sítios (cópia)" }];
  assert.notEqual(erroDoNome("  ", buscas), "");
  assert.notEqual(erroDoNome("sítios", buscas), "");
  assert.equal(erroDoNome("SÍTIOS", buscas, "1"), "");
  assert.equal(nomeDaCopia("Sítios", buscas), "Sítios (cópia 2)");
  assert.equal(nomeDaCopia("Sítios (cópia)", buscas), "Sítios (cópia 2)");
  assert.equal(nomeNovoDaBusca(" Perto ", buscas[0], buscas), "Perto");
  for (const nada of ["Sítios", " Sítios ", "", "sítios (cópia)", undefined]) assert.equal(nomeNovoDaBusca(nada, buscas[0], buscas), null);
  assert.equal(nomeNovoDaBusca("Perto", undefined, buscas), null, "busca excluída em outro aparelho");
  assert.ok(nomeDaCopia("x".repeat(60), []).length <= LIMITE_NOME);
  assert.equal(nomeLivre("Haras", [{ id: "1", nome: "Sítios" }]), "Haras");
  assert.equal(nomeLivre("Haras", [{ id: "1", nome: "haras" }, { id: "2", nome: "Haras (2)" }]), "Haras (3)");
  // O nome é gravado com até 60 caracteres: a sugestão já nasce desse tamanho, para a repetição ser vista.
  const longo = `Sítios com ${"nascente, casa sede, represa, energia elétrica e pomar formado"} em Atibaia`;
  assert.ok(longo.length > LIMITE_NOME);
  const gravado = nomeLivre(longo, []);
  assert.equal(gravado, longo.slice(0, LIMITE_NOME).trimEnd());
  const segundo = nomeLivre(longo, [{ id: "1", nome: gravado }]);
  assert.ok(segundo.endsWith(" (2)") && segundo.length <= LIMITE_NOME && segundo !== gravado);
  assert.equal(nomeLivre("  ", []), "");
});

test("desfechoDaEdicao: só quem pede para ver os imóveis sai da tela ou responde pergunta", () => {
  const original = normalizarFiltro({ tipos: ["sitio"] });
  const novo = normalizarFiltro({ tipos: ["sitio", "chacara"] });
  const buscas = [{ id: "b1", nome: "Sítios", ...original }];
  const base = { edicao: { id: "b1", original }, filtro: original, buscas, aplicou: false };
  const d = (extra) => desfechoDaEdicao({ ...base, ...extra });
  assert.equal(d({}), "cancelada");
  assert.equal(d({ filtro: novo }), "cancelada", "o filtro do Explorar é outro, mas ninguém aplicou nada");
  assert.equal(d({ aplicou: true }), "ver", "aplicou sem mudar nada");
  assert.equal(d({ aplicou: true, filtro: novo }), "confirmar");
  assert.equal(d({ aplicou: true, nomeNovo: "Perto" }), "confirmar", "só o nome mudou");
  assert.equal(d({ nomeNovo: "Perto" }), "cancelada");
  assert.equal(d({ aplicou: true, filtro: novo, buscas: [] }), "ver", "a busca sumiu");
  const nova = { id: null, original: filtroPadrao() };
  assert.equal(d({ edicao: nova, aplicou: true, filtro: novo }), "ver");
});

test("confirmação de salvar diz o estado do aviso", () => {
  assert.equal(textoDaConfirmacao({ avisa: true }), "Busca salva, com aviso de novidades");
  assert.equal(textoDaConfirmacao({ avisa: false }), "Busca salva, sem aviso");
  assert.equal(textoDaConfirmacao({ atualizou: true, avisa: true }), "Busca atualizada, com aviso de novidades");
});
