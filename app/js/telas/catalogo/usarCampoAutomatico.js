/**
 * Campo que se salva sozinho: grava pouco depois da última tecla, ao sair do campo, ao esconder o app e ao
 * fechar a folha. O texto ainda não salvo fica em `campos`, para sobreviver à recarga de versão.
 */
import { useEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";

const ESPERA_MS = 700;

/**
 * @param {object} p
 * @param {string} p.chave chave do rascunho em `campos`
 * @param {any} p.valor valor salvo
 * @param {(valor: any) => Promise<{ok: boolean}>} p.gravar
 * @param {(situacao: "salvando" | "salvo" | "erro") => void} p.aoMudarSituacao
 * @returns {{valor: any, mudar: (valor: any) => void, salvar: () => void}}
 */
export function usarCampoAutomatico({ chave, valor, gravar, aoMudarSituacao }) {
  const { campos, acoes } = usarEstado();
  const rascunho = campos[chave];
  const [atual, definirAtual] = useState(() => (rascunho ? rascunho.v : valor));
  const ref = useRef(null);
  if (ref.current === null) ref.current = { valor: atual, pendente: Boolean(rascunho), relogio: null, vivo: true };
  ref.current.gravar = gravar;

  const salvar = () => {
    const r = ref.current;
    clearTimeout(r.relogio);
    if (!r.pendente) return;
    r.pendente = false;
    const enviado = r.valor;
    if (r.vivo) aoMudarSituacao("salvando");
    r.gravar(enviado).then((resposta) => {
      if (resposta.ok) {
        if (!r.pendente) acoes.guardarCampo(chave, undefined);
        if (r.vivo && !r.pendente) aoMudarSituacao("salvo");
        return;
      }
      // Falhou: o que foi digitado continua no campo e nova tentativa acontece na próxima saída dele.
      if (r.pendente) return;
      r.pendente = true;
      if (r.vivo) {
        definirAtual(r.valor);
        aoMudarSituacao("erro");
      }
    });
  };

  const mudar = (novo) => {
    const r = ref.current;
    if (novo === r.valor) return;
    r.valor = novo;
    r.pendente = true;
    definirAtual(novo);
    acoes.guardarCampo(chave, { v: novo });
    clearTimeout(r.relogio);
    r.relogio = setTimeout(salvar, ESPERA_MS);
  };

  // Mudou por fora (outro aparelho): acompanha, a não ser que haja edição em andamento.
  useEffect(() => {
    const r = ref.current;
    if (r.pendente || r.valor === valor) return;
    r.valor = valor;
    definirAtual(valor);
  }, [valor]);

  useEffect(() => {
    const aoEsconder = () => {
      if (document.visibilityState === "hidden") salvar();
    };
    document.addEventListener("visibilitychange", aoEsconder);
    return () => {
      document.removeEventListener("visibilitychange", aoEsconder);
      ref.current.vivo = false;
      salvar();
    };
  }, []);

  return { valor: atual, mudar, salvar };
}
