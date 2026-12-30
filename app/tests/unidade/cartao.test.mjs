/** Contas do cartão de imóvel: evento, linha de dados, desconto e etiquetas. */
import test from "node:test";
import assert from "node:assert/strict";
import {
  datasDivergentes,
  etiquetaDeConstrucao,
  etiquetasDoCartao,
  eventoDoCartao,
  linhaDeDados,
  textoDoDesconto,
} from "../../js/ui/cartao-etiquetas.js";
import { prazoDe, situacao } from "../../js/dominio/imovel.js";
import { textoDaContagem } from "../../js/ui/Contagem.js";

const AGORA = Date.parse("2026-12-29T09:00:00-03:00");

test("evento: praça numerada, venda direta sem praça e nada em leilão encerrado", () => {
  const duas = { modalidade: "judicial", pracas: [{ n: 1 }, { n: 2 }] };
  assert.equal(eventoDoCartao(duas, { aberto: true, praca: { n: 1 } }), "1ª praça");
  assert.equal(eventoDoCartao(duas, { aberto: true, praca: { n: 1 }, divergente: { data: "x" } }), "", "a data é de outro anúncio");
  const uma = (n) => eventoDoCartao({ modalidade: "judicial", pracas: [{ n }] }, { aberto: true, praca: { n } });
  assert.deepEqual([uma(1), uma(2), uma(0)], ["", "2ª praça", "Praça única"]);
  assert.equal(eventoDoCartao({ modalidade: "venda_direta" }, { aberto: true, praca: { n: 1 } }), "Venda direta");
  assert.equal(eventoDoCartao({ modalidade: "venda_direta" }, { aberto: true, praca: null }), "Venda direta");
  assert.equal(eventoDoCartao({ modalidade: "judicial" }, { aberto: true, praca: null }), "");
  assert.equal(eventoDoCartao({ modalidade: "judicial" }, { aberto: false, praca: { n: 1 } }), "");
});

test("linha de dados: modalidade por extenso, sem repetir o que já está sobre a imagem", () => {
  const base = { area_ha: 0.5, dist_capital_km: 60 };
  assert.deepEqual(linhaDeDados({ ...base, modalidade: "judicial" }, "1ª praça"), ["5.000 m²", "60 km de São Paulo", "leilão judicial"]);
  assert.deepEqual(linhaDeDados({ ...base, modalidade: "venda_direta" }, "Venda direta"), ["5.000 m²", "60 km de São Paulo"]);
  assert.deepEqual(linhaDeDados({ modalidade: "outro" }, ""), []);
});

test("desconto: diz do que é a porcentagem, para baixo e para cima da avaliação", () => {
  assert.deepEqual(textoDoDesconto(70), { longo: "70% abaixo da avaliação", curto: "70% abaixo" });
  assert.deepEqual(textoDoDesconto(-10), { longo: "10% acima da avaliação", curto: "10% acima" });
  for (const nada of [null, undefined, NaN, 0, 0.3]) assert.equal(textoDoDesconto(nada), null);
});

test("construção: só vira casa quando o anúncio fala em casa; sem informação não há etiqueta", () => {
  const com = (descricao, resto = {}) => etiquetaDeConstrucao({ titulo: "Sítio", descricao, tem_construcao: true, ...resto });
  assert.equal(com("Terreno c/ casa e um rancho"), "Com casa");
  assert.equal(com("Contém residência e galpões"), "Com casa");
  assert.equal(com("Área com galpões"), "Com construção");
  assert.equal(com("Área com galpões", { area_construida_m2: 125 }), "Construção de 125 m²");
  assert.equal(com("Casa e galpões", { area_construida_m2: 125 }), "Com casa");
  assert.equal(com("Gleba", { area_construida_m2: 80.4, tem_construcao: null }), "Construção de 80 m²");
  assert.equal(com("Galpão em Casa Branca, perto da sede do município"), "Com construção");
  for (const comodo of ["1 dormitório", "2 DORMITORIOS", "uma suíte", "3 quartos e varanda", "cozinha ampla", "banheiros"]) {
    assert.equal(com(`Chácara com ${comodo}`), "Com casa", comodo);
  }
  assert.equal(com("Um quarto do imóvel, com galpão"), "Com construção", "fração não é cômodo");
  assert.equal(com("Três quartos do imóvel, com galpão"), "Com construção", "fração não é cômodo");
  assert.equal(etiquetaDeConstrucao({ titulo: "Sítio", descricao: "casa", tem_construcao: false }), "");
  assert.equal(etiquetaDeConstrucao({ titulo: "Sítio" }), "");
});

test("alertas: no máximo dois à mostra, com o rural a confirmar antes dos sinais", () => {
  const imovel = { confianca_rural: 0.4, sinais: ["ocupado", "fracao_ideal", "arrendamento"] };
  const e = etiquetasDoCartao(imovel);
  assert.deepEqual(e.alertas.map((a) => a.texto), ["Rural a confirmar", "Fração ideal"]);
  assert.equal(e.outros, 2);
  assert.deepEqual(etiquetasDoCartao({ confianca_rural: 0.6, sinais: [] }), { construcao: "", alertas: [], outros: 0 });
  assert.deepEqual(etiquetasDoCartao({}), { construcao: "", alertas: [], outros: 0 });
});

test("outro anúncio: a data e a contagem são as dele, e o cartão diz as duas datas e o que fazer", () => {
  const origem = (imovel) => {
    const s = situacao(imovel, AGORA);
    const prazo = prazoDe(imovel, s, AGORA);
    return { iso: prazo.iso, contagem: textoDaContagem(prazo.urgencia), selo: datasDivergentes(prazo, s.praca?.data) };
  };
  const imovel = {
    status: "aberto",
    pracas: [{ n: 1, data: "2027-02-01T16:00:00-03:00" }],
    data_divergente: { data: "2026-12-31T10:00:00-03:00", fonte: "Outro site", url: "https://example.com" },
  };
  assert.deepEqual(origem(imovel), {
    iso: "2026-12-31T10:00:00-03:00",
    contagem: "em 2 dias",
    selo: { etiqueta: "Datas divergentes", texto: "31 dez em outro anúncio, 1 fev neste. Confira no edital." },
  });
  const proprio = origem({ ...imovel, data_divergente: null });
  assert.deepEqual([proprio.iso, proprio.contagem, proprio.selo], ["2027-02-01T16:00:00-03:00", "em 34 dias", null]);
  assert.equal(origem({ ...imovel, status: "encerrado" }).selo, null);
});
