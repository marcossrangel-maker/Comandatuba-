/** A tela está na largura pedida? Acompanha mudanças de tamanho. */
import { useEffect, useState } from "../../lib/preact-htm.js";

/** Largura em que a barra de lance vira a coluna da direita (a mesma de css/tela-detalhe.css). */
export const COLUNA_AO_LADO = "(min-width: 1080px)";

export function usarMidia(consulta) {
  const [vale, definir] = useState(() => window.matchMedia(consulta).matches);
  useEffect(() => {
    const midia = window.matchMedia(consulta);
    const aoMudar = () => definir(midia.matches);
    aoMudar();
    midia.addEventListener("change", aoMudar);
    return () => midia.removeEventListener("change", aoMudar);
  }, [consulta]);
  return vale;
}
