/**
 * Edição de uma busca salva pela folha "filtros", que é a mesma do Explorar.
 *
 * A folha edita o filtro em uso. Por isso, ao abrir, esta tela põe os critérios da busca em uso e guarda os
 * anteriores; ao fechar, decide o que fazer (ver desfechoDaEdicao): devolver os anteriores, seguir para
 * Explorar ou perguntar se a busca salva deve ser atualizada.
 */
import { useEffect, useRef } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { ambiente } from "../../nucleo/plataforma.js";
import { navegar } from "../../nucleo/rotas.js";
import { filtroPadrao, normalizarFiltro } from "../../dominio/filtros.js";
import { desfechoDaEdicao, nomeNovoDaBusca } from "./calculo.js";

const CAMPO_EDICAO = "buscas-edicao";
/** Nome em edição, no alto da folha de filtros. Também preenche a folha "Salvar busca". */
const CAMPO_NOME = "salvar-busca-nome";

/**
 * Espera o histórico consumir a entrada da folha que acabou de fechar. Trocar de tela ou abrir outra folha
 * antes disso faria o "voltar" pendente desfazer a troca.
 */
function depoisDeFechar(fn) {
  if (ambiente() === "artefato") {
    fn();
    return;
  }
  let feito = false;
  const seguir = () => {
    if (feito) return;
    feito = true;
    clearTimeout(limite);
    window.removeEventListener("popstate", seguir);
    setTimeout(fn, 0);
  };
  const limite = setTimeout(seguir, 300);
  window.addEventListener("popstate", seguir);
}

/** @returns {(busca: object | null) => void} abre a folha de filtros para a busca (null: busca nova) */
export function usarEdicao() {
  const { folhas, filtro, buscaAtivaId, buscas, campos, acoes } = usarEstado();
  const edicao = campos[CAMPO_EDICAO] ?? null;
  const aberta = folhas.some((f) => f.nome === "filtros");
  const visto = useRef(null);

  useEffect(() => {
    if (!edicao) {
      visto.current = null;
      return;
    }
    if (aberta) {
      const antes = visto.current;
      visto.current = { filtro, trocouAberta: Boolean(antes && (antes.trocouAberta || antes.filtro !== filtro)) };
      return;
    }
    if (!visto.current) return;
    const { trocouAberta } = visto.current;
    const trocouAoFechar = visto.current.filtro !== filtro;
    visto.current = null;
    const nomeNovo = nomeNovoDaBusca(campos[CAMPO_NOME], buscas.find((b) => b.id === edicao.id), buscas);
    const desfecho = desfechoDaEdicao({ edicao, filtro, buscaAtivaId, buscas, trocouAberta, trocouAoFechar, nomeNovo });
    acoes.guardarCampo(CAMPO_EDICAO, undefined);
    acoes.guardarCampo(CAMPO_NOME, undefined);
    if (desfecho === "cancelada") acoes.definirFiltro(edicao.anterior.filtro, edicao.anterior.buscaAtivaId);
    else if (desfecho === "ver") depoisDeFechar(() => navegar("explorar"));
    else if (desfecho === "confirmar") {
      const dados = { id: edicao.id, filtro: normalizarFiltro(filtro), anterior: edicao.anterior, nome: nomeNovo };
      depoisDeFechar(() => acoes.abrirFolha("buscas-confirmar", dados));
    }
  }, [edicao, aberta, filtro]);

  return (busca) => {
    const original = busca ? normalizarFiltro(busca) : filtroPadrao();
    acoes.guardarCampo(CAMPO_EDICAO, {
      id: busca ? busca.id : null,
      original,
      anterior: { filtro: normalizarFiltro(filtro), buscaAtivaId },
    });
    acoes.guardarCampo(CAMPO_NOME, busca ? busca.nome : undefined);
    acoes.definirFiltro(original, busca ? busca.id : null);
    acoes.abrirFolha("filtros");
  };
}
