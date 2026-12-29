/** Setas do teclado em um grupo de escolha única (`role="radiogroup"`): movem o foco entre as opções. */
export function aoTeclarNoGrupo(evento, grupo) {
  const passo = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[evento.key];
  if (!passo || !grupo) return;
  evento.preventDefault();
  const opcoes = [...grupo.querySelectorAll('[role="radio"]')];
  opcoes[(opcoes.indexOf(document.activeElement) + passo + opcoes.length) % opcoes.length]?.focus();
}
