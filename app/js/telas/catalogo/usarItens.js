/** Itens do catálogo prontos para a tela e para as folhas, com due diligence e checklist já ligados. */
import { useMemo } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { usarColecao } from "../../nucleo/colecoes.js";
import { usarRegras } from "../../nucleo/regras.js";
import { montarItens } from "./agenda.js";

export function usarItens() {
  const { dados, catalogo, agora } = usarEstado();
  const pedidos = usarColecao("dd_pedidos").lista;
  const resultados = usarColecao("dd").lista;
  const regras = usarRegras();
  const itens = useMemo(
    () =>
      montarItens({
        documentos: catalogo.values(),
        porId: dados.porId,
        dadosOk: dados.fase === "ok",
        pedidos,
        resultados,
        regras: regras.catalogo,
        agora,
      }),
    [catalogo, dados, pedidos, resultados, regras.catalogo, agora],
  );
  return { itens, regras, resultados };
}
