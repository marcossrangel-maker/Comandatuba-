/**
 * Onde ficam os números da calculadora. Imóvel acompanhado: em `catalogo/<id>.custos` e `.lance_max`.
 * Não acompanhado: em `campos`, até a pessoa acompanhar (aí vão junto) ou fechar o app.
 */
import { useEffect, useRef } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { valoresValidos } from "./custos-calculo.js";

const ESPERA_MS = 700;

export const chaveDosCustos = (id) => `detalhe-custos-${id}`;
export const chaveDoLimite = (id) => `detalhe-limite-${id}`;

/**
 * Põe o imóvel no catálogo com o que já foi preenchido na calculadora, ou tira de lá. Só em resposta a um toque.
 * @param {ReturnType<typeof usarEstado>} estado
 */
export function alternarAcompanhamento({ acoes, campos }, imovel) {
  if (!acoes.alternarCatalogo(imovel)) return;
  const custos = campos[chaveDosCustos(imovel.id)];
  const limite = campos[chaveDoLimite(imovel.id)];
  const parcial = {};
  if (custos && Object.keys(custos).length) parcial.custos = custos;
  if (limite) parcial.lance_max = limite.v;
  if (Object.keys(parcial).length === 0) return;
  acoes.atualizarCatalogo(imovel.id, parcial).then((r) => {
    if (!r.ok) return;
    acoes.guardarCampo(chaveDosCustos(imovel.id), undefined);
    acoes.guardarCampo(chaveDoLimite(imovel.id), undefined);
  });
}

/**
 * Valores editados dos itens de custo. O que foi digitado aparece na hora; a gravação no catálogo espera
 * uma pausa na digitação, a saída do campo ou o fechamento da tela.
 * @returns {{valores: Record<string, number>, mudar: (valores: object) => void, salvar: () => void}}
 */
export function usarCustosGuardados(id) {
  const { catalogo, campos, acoes } = usarEstado();
  const chave = chaveDosCustos(id);
  const item = catalogo.get(id);
  const ref = useRef(null);
  // Um rascunho que sobrou (imóvel acompanhado depois, por outra tela) também é gravado na próxima saída.
  if (ref.current === null) ref.current = { pendente: campos[chave] ?? null, relogio: null };
  ref.current.acompanhado = Boolean(item);

  const salvar = () => {
    const r = ref.current;
    clearTimeout(r.relogio);
    const custos = r.pendente;
    // Sem acompanhar, o que foi digitado fica só em `campos`: gravar aqui recriaria um item removido.
    if (!custos || !r.acompanhado) return;
    r.pendente = null;
    acoes.atualizarCatalogo(id, { custos }).then((resposta) => {
      if (!resposta.ok) r.pendente ??= custos;
      else if (!r.pendente) acoes.guardarCampo(chave, undefined);
    });
  };
  const mudar = (valores) => {
    const r = ref.current;
    r.pendente = valores;
    acoes.guardarCampo(chave, valores);
    clearTimeout(r.relogio);
    r.relogio = setTimeout(() => ref.current.salvar(), ESPERA_MS);
  };
  ref.current.salvar = salvar;

  useEffect(() => {
    const aoEsconder = () => {
      if (document.visibilityState === "hidden") ref.current.salvar();
    };
    document.addEventListener("visibilitychange", aoEsconder);
    return () => {
      document.removeEventListener("visibilitychange", aoEsconder);
      ref.current.salvar();
    };
  }, []);

  return { valores: valoresValidos(campos[chave] ?? item?.custos), mudar, salvar };
}
