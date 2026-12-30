/** Faixa horizontal que rola: marca de que lado há mais conteúdo, para o CSS esmaecer aquela borda. */
import { useLayoutEffect } from "../../lib/preact-htm.js";

/** Sobra que conta como item escondido: a margem depois do último não é conteúdo. */
const FOLGA = 18;

/** @param {{current: HTMLElement | null}} ref elemento com overflow-x: auto; pode não existir em alguns desenhos */
export function usarFaixaQueRola(ref) {
  // Sem lista de dependências: a faixa e os itens dela podem ter mudado neste desenho.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const medir = () => {
      const sobra = el.scrollWidth - el.clientWidth;
      const lados = [el.scrollLeft > FOLGA ? "antes" : "", sobra - el.scrollLeft > FOLGA ? "depois" : ""].filter(Boolean).join(" ");
      if (el.dataset.mais !== lados) el.dataset.mais = lados;
    };
    medir();
    el.addEventListener("scroll", medir, { passive: true });
    const observador = typeof ResizeObserver === "function" ? new ResizeObserver(medir) : null;
    observador?.observe(el);
    return () => {
      el.removeEventListener("scroll", medir);
      observador?.disconnect();
    };
  });
}
