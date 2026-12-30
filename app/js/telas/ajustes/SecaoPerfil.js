/** Ajustes, seção Meu perfil: grava config/app.perfil quando a pessoa toca em Salvar. */
import { html, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { paraIso } from "../../dominio/imovel.js";
import { Botao } from "../../ui/Botao.js";
import { Campo } from "../../ui/Campo.js";
import { Segmentado } from "../../ui/Segmentado.js";
import { erroDoPerfil, normalizarPerfil, perfisIguais, PREFERENCIAS } from "./perfil.js";

const CHAVE = "ajustes-perfil";

export function Perfil() {
  const { config, campos, acoes } = usarEstado();
  const [salvando, definirSalvando] = useState(false);
  const gravado = normalizarPerfil(config.perfil);
  const rascunho = campos[CHAVE] ? normalizarPerfil(campos[CHAVE]) : gravado;
  const mudou = !perfisIguais(rascunho, gravado);
  const erro = erroDoPerfil(rascunho);

  const mudar = (campo) => (valor) => {
    const novo = { ...rascunho, [campo]: valor };
    // De volta ao que já está gravado: o rascunho deixa de existir.
    acoes.guardarCampo(CHAVE, perfisIguais(novo, gravado) ? undefined : novo);
  };
  const salvar = async (evento) => {
    evento.preventDefault();
    if (!mudou || erro || salvando) return;
    definirSalvando(true);
    const r = await acoes.configurar({ perfil: { ...rascunho, atualizado_em: paraIso(Date.now()) } });
    definirSalvando(false);
    if (!r.ok) return; // a ação já avisou; o rascunho continua na tela
    acoes.guardarCampo(CHAVE, undefined);
    acoes.avisar("Perfil salvo", { tom: "ok" });
  };

  return html`<form class="ajustes-cartao" onSubmit=${salvar} data-teste="perfil">
    <p class="ajustes-apoio">Guarda o que você procura. Na folha de filtros, o botão Usar meu perfil preenche preço, distância e área com estes valores e, se você prefere casa pronta, pede imóveis com construção. O perfil não muda a nota de triagem.</p>
    <div class="ajustes-campos">
      <${Campo} rotulo="Orçamento máximo" tipo="dinheiro" valor=${rascunho.orcamento_max} aoMudar=${mudar("orcamento_max")} marcador="Sem limite" data-teste="perfil-orcamento" />
      <${Campo} rotulo="Distância máxima de São Paulo" tipo="numero" sufixo="km" valor=${rascunho.dist_max_km} aoMudar=${mudar("dist_max_km")} marcador="Sem limite" data-teste="perfil-distancia" />
      <${Campo} rotulo="Área mínima" tipo="numero" sufixo="ha" valor=${rascunho.area_min_ha} aoMudar=${mudar("area_min_ha")} marcador="Qualquer" erro=${erro || undefined} data-teste="perfil-area-min" />
      <${Campo} rotulo="Área máxima" tipo="numero" sufixo="ha" valor=${rascunho.area_max_ha} aoMudar=${mudar("area_max_ha")} marcador="Qualquer" data-teste="perfil-area-max" />
    </div>
    <div class="ajustes-grupo">
      <p class="campo-rotulo" aria-hidden="true">O que você prefere</p>
      <${Segmentado} rotulo="O que você prefere: casa pronta ou terreno para construir" opcoes=${PREFERENCIAS} valor=${rascunho.preferencia} aoMudar=${mudar("preferencia")} data-teste="perfil-preferencia" />
      <p class="ajustes-apoio">Terreno: área para construir a casa.</p>
    </div>
    <${Botao} tipo="submit" largo disabled=${!mudou || Boolean(erro) || salvando} data-teste="salvar-perfil">Salvar perfil<//>
  </form>`;
}
