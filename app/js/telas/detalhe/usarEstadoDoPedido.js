/** Estado de um pedido de due diligence em curso, igual na folha do pedido, no cartão do imóvel e na tela da análise. */
import { useEffect, useState } from "../../lib/preact-htm.js";
import { estadoDoPedido } from "../../nucleo/dd.js";
import { usarEstado } from "../../nucleo/estado.js";
import { configDaRotina } from "../../nucleo/rotina.js";

/** @returns {ReturnType<typeof estadoDoPedido>} null quando não há pedido em curso */
export function usarEstadoDoPedido(pedido) {
  const { agora, banco } = usarEstado();
  const [agenda, definir] = useState("");
  useEffect(() => {
    let vivo = true;
    configDaRotina().then((c) => vivo && typeof c?.agenda === "string" && definir(c.agenda));
    return () => {
      vivo = false;
    };
  }, []);
  return estadoDoPedido(pedido, { agora, agenda, local: banco.modo === "local" });
}
