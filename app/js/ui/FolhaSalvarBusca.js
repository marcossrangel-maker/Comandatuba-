/**
 * Folha "Salvar busca": nome e avisos. Aberta por cima da folha de filtros, salva o rascunho; aberta da
 * tela, salva o filtro em uso. Nome igual ao de uma busca existente atualiza aquela busca.
 */
import { html, useEffect, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { descreverFiltro, filtrosIguais, nomeSugerido } from "../dominio/filtros.js";
import { Botao } from "./Botao.js";
import { Campo } from "./Campo.js";
import { Chip } from "./Chip.js";
import { Folha } from "./Folha.js";
import { Interruptor } from "./Interruptor.js";

const CAMPO_NOME = "salvar-busca-nome";
const CAMPO_AVISO = "salvar-busca-avisar";
const LIMITE_NOME = 60;

export function FolhaSalvarBusca({ aoFechar, inerte }) {
  const { filtro, rascunho, buscas, buscaAtivaId, campos, nomeMunicipio, acoes } = usarEstado();
  const criterios = rascunho ?? filtro;
  const [erro, definirErro] = useState("");
  const [salvando, definirSalvando] = useState(false);
  // O nome começa com a sugestão e só muda por ação da pessoa.
  const [sugestao] = useState(() => nomeSugerido(criterios, { nomeMunicipio }));

  const nome = campos[CAMPO_NOME] ?? sugestao;
  const mesma = buscas.find((b) => String(b.nome).trim().toLowerCase() === nome.trim().toLowerCase()) ?? null;
  const notificar = campos[CAMPO_AVISO] ?? (mesma ? mesma.notificar === true : true);
  const ativa = buscas.find((b) => b.id === buscaAtivaId) ?? null;
  const podeAtualizar = ativa && ativa !== mesma && !filtrosIguais(ativa, criterios);
  const descricao = descreverFiltro(criterios, { nomeMunicipio });

  useEffect(
    () => () => {
      acoes.guardarCampo(CAMPO_NOME, undefined);
      acoes.guardarCampo(CAMPO_AVISO, undefined);
    },
    [],
  );

  const salvar = async (evento) => {
    evento?.preventDefault();
    if (salvando) return;
    if (!nome.trim()) {
      definirErro("Dê um nome para a busca.");
      return;
    }
    definirSalvando(true);
    const resposta = await acoes.salvarBusca({ nome, notificar, filtro: criterios });
    definirSalvando(false);
    if (!resposta.ok) return; // a ação já avisou o motivo; a folha fica aberta para tentar de novo
    acoes.fecharFolhas();
    acoes.avisar(mesma ? "Busca atualizada" : "Busca salva", { tom: "ok" });
  };

  return html`<${Folha}
    titulo="Salvar busca"
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-salvar-busca"
    rodape=${html`<${Botao} onClick=${salvar} disabled=${salvando} data-teste="confirmar-salvar-busca">
      ${mesma ? "Atualizar busca" : "Salvar busca"}
    <//>`}
  >
    <form class="salvar-busca" onSubmit=${salvar}>
      <${Campo}
        rotulo="Nome da busca"
        valor=${nome}
        aoMudar=${(texto) => {
          definirErro("");
          acoes.guardarCampo(CAMPO_NOME, texto);
        }}
        erro=${erro}
        ajuda=${mesma ? "Já existe uma busca com este nome. Os critérios dela serão trocados pelos atuais." : undefined}
        maxlength=${LIMITE_NOME}
        data-teste="nome-busca"
      />
      ${podeAtualizar
        ? html`<div class="chips">
            <${Chip} icone="atualizar" onClick=${() => acoes.guardarCampo(CAMPO_NOME, ativa.nome)}>Atualizar "${ativa.nome}"<//>
          </div>`
        : null}
      <div class="salvar-busca-criterios">
        <h3 class="campo-rotulo">Critérios</h3>
        <p>${descricao.length ? descricao.join(" · ") : "Todos os imóveis abertos, sem restrições."}</p>
      </div>
      <${Interruptor}
        rotulo="Avisar sobre novidades"
        ajuda="Imóveis novos que combinam com esta busca entram nos avisos."
        ligado=${notificar}
        aoMudar=${(ligado) => acoes.guardarCampo(CAMPO_AVISO, ligado)}
        data-teste="notificar-busca"
      />
    </form>
  <//>`;
}
