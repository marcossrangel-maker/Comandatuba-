// Roda os vetores compartilhados contra a implementação em JavaScript (app/js/dominio/).
// Imprime cada divergência e termina com código 1 se houver alguma.
// Rodar na raiz do repositório: node collector/tests/conferir_vetores_js.mjs [arquivo.json]
import { readFileSync } from "node:fs";
import { passa, ordenar } from "../../app/js/dominio/filtros.js";
import { proximaPraca, lanceVigente, desagioPct, precoHa } from "../../app/js/dominio/imovel.js";

const caminho = process.argv[2] ?? new URL("./vetores_filtros.json", import.meta.url);
const { agora, casos = [], ordenacoes = [], pracas = [] } = JSON.parse(readFileSync(caminho, "utf8"));

let divergencias = 0;

function conferir(grupo, nome, obtido, esperado) {
  const iguais =
    typeof obtido === "number" && typeof esperado === "number"
      ? Math.abs(obtido - esperado) <= 1e-6 * Math.max(1, Math.abs(esperado))
      : JSON.stringify(obtido) === JSON.stringify(esperado);
  if (iguais) return;
  divergencias++;
  console.log(`[${grupo}] ${nome}: esperado ${JSON.stringify(esperado)}, obtido ${JSON.stringify(obtido)}`);
}

for (const caso of casos) {
  conferir("casos", caso.nome, passa(caso.imovel, caso.filtro, agora), caso.passa);
}

for (const caso of ordenacoes) {
  const porId = new Map(caso.imoveis.map((imovel) => [imovel.id, imovel]));
  const entrada = caso.ids_entrada.map((id) => porId.get(id));
  const obtidos = ordenar(entrada, caso.criterio, agora).map((imovel) => imovel.id);
  conferir("ordenacoes", caso.nome, obtidos, caso.ids_esperados);
}

for (const caso of pracas) {
  const proxima = proximaPraca(caso.imovel, agora);
  const obtidos = {
    proxima_n: proxima ? proxima.n : null,
    lance_vigente: lanceVigente(caso.imovel, agora),
    desagio_pct: desagioPct(caso.imovel, agora),
    preco_ha: precoHa(caso.imovel, agora),
  };
  for (const [campo, obtido] of Object.entries(obtidos)) {
    conferir("pracas", `${caso.nome} (${campo})`, obtido, caso[campo]);
  }
}

console.log(
  `${casos.length} casos, ${ordenacoes.length} ordenações, ${pracas.length} praças: ` +
    `${divergencias} divergência(s).`,
);
process.exitCode = divergencias ? 1 : 0;
