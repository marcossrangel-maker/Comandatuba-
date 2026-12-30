/** Lembrete do leilão: arquivo para a agenda ou, onde não dá para baixar, a data e o link copiados. */
import { useEffect, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { baixarArquivo, podeBaixar } from "../../nucleo/arquivos.js";
import { copiarComAviso } from "../../ui/Copiar.js";
import { arquivoDoLeilao, outraDataDe, textoDoLeilao } from "./calculos.js";

/** @returns {{baixa: boolean, adicionar: () => Promise<void>, copiar: () => void}} baixa: dá para criar o arquivo */
export function usarLembrete({ imovel, praca, lance, agora }) {
  const { acoes } = usarEstado();
  const [baixa, definirBaixa] = useState(true);
  useEffect(() => {
    let vivo = true;
    podeBaixar().then((sim) => vivo && definirBaixa(sim));
    return () => {
      vivo = false;
    };
  }, []);

  const copiar = () => copiarComAviso(acoes, textoDoLeilao(imovel, praca, lance, outraDataDe(imovel, agora)), "Data e link copiados");
  const adicionar = async () => {
    const arquivo = arquivoDoLeilao(imovel, praca, lance, agora);
    const resultado = arquivo ? await baixarArquivo(arquivo) : "indisponivel";
    if (resultado === "salvo") acoes.avisar("Arquivo salvo. Abra-o para criar o lembrete na agenda.", { tom: "ok" });
    else if (resultado === "recusado") acoes.avisar("O arquivo não foi salvo. Use Copiar data e link.");
    else definirBaixa(false);
  };
  return { baixa, adicionar, copiar };
}
