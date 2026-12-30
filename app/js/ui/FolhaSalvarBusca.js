/**
 * Folha "Salvar busca": nome e avisos. Aberta por cima da folha de filtros, salva o rascunho; aberta da
 * tela, salva o filtro em uso. Nome igual ao de uma busca existente atualiza aquela busca.
 *
 * Aberta a partir de "Nova busca", na tela Buscas salvas, grava sem tocar no filtro do Explorar: quem quer ver o
 * resultado usa "Ver os imóveis", no aviso. Ali a folha só cria: não oferece atualizar busca nenhuma.
 */
import { html, useEffect, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { navegar } from "../nucleo/rotas.js";
import { descreverFiltro, filtrosIguais, nomeSugerido } from "../dominio/filtros.js";
import { LIMITE_NOME, documentoDaBusca, erroDoNome, nomeLivre, textoDaConfirmacao } from "../telas/buscas/calculo.js";
import { Botao } from "./Botao.js";
import { Campo } from "./Campo.js";
import { Chip } from "./Chip.js";
import { Folha } from "./Folha.js";
import { Interruptor } from "./Interruptor.js";

const CAMPO_NOME = "salvar-busca-nome";
const CAMPO_AVISO = "salvar-busca-avisar";
/** Presente quando a folha de filtros foi aberta pela tela Buscas salvas (telas/buscas/edicao.js). */
const CAMPO_EDICAO = "buscas-edicao";

export function FolhaSalvarBusca({ aoFechar, inerte }) {
  const { filtro, rascunho, buscas, buscaAtivaId, campos, nomeMunicipio, acoes } = usarEstado();
  const criterios = rascunho ?? filtro;
  const [erro, definirErro] = useState("");
  const [salvando, definirSalvando] = useState(false);
  // O nome começa com a sugestão e só muda por ação da pessoa.
  const [sugestao] = useState(() => {
    const nome = nomeSugerido(criterios, { nomeMunicipio });
    return campos[CAMPO_EDICAO] ? nomeLivre(nome, buscas) : nome;
  });

  const nome = campos[CAMPO_NOME] ?? sugestao;
  const doExplorar = !campos[CAMPO_EDICAO];
  // Fora da busca nova, o nome igual ao de outra troca os critérios dela, com aviso no campo.
  const mesma = doExplorar ? (buscas.find((b) => String(b.nome).trim().toLowerCase() === nome.trim().toLowerCase()) ?? null) : null;
  const notificar = campos[CAMPO_AVISO] ?? (mesma ? mesma.notificar === true : true);
  const ativa = buscas.find((b) => b.id === buscaAtivaId) ?? null;
  const podeAtualizar = doExplorar && ativa && ativa !== mesma && !filtrosIguais(ativa, criterios);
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
    const problema = erroDoNome(nome, doExplorar ? [] : buscas);
    if (problema) {
      definirErro(problema);
      return;
    }
    definirSalvando(true);
    const resposta = doExplorar ? await acoes.salvarBusca({ nome, notificar, filtro: criterios }) : await gravarSemAplicar();
    definirSalvando(false);
    if (!resposta.ok) return; // a ação já avisou o motivo; a folha fica aberta para tentar de novo
    acoes.guardarCampo(CAMPO_EDICAO, undefined);
    acoes.fecharFolhas();
    const texto = textoDaConfirmacao({ atualizou: Boolean(mesma), avisa: notificar && mesma?.ativo !== false });
    const ver = () => {
      acoes.definirFiltro(criterios, resposta.id);
      navegar("explorar");
    };
    acoes.avisar(texto, { tom: "ok", acao: doExplorar ? null : { rotulo: "Ver os imóveis", aoAcionar: ver } });
  };

  const gravarSemAplicar = async () => {
    const nova = documentoDaBusca({ nome, filtro: criterios, notificar, agora: Date.now() });
    return { ...(await acoes.atualizarBusca(nova.id, nova)), id: nova.id };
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
        rotulo=${html`Avisar sobre novidades <span class="salvar-busca-estado" aria-hidden="true">${notificar ? "Ligado" : "Desligado"}</span>`}
        ajuda="Imóveis novos que combinam com esta busca entram nos avisos."
        ligado=${notificar}
        aoMudar=${(ligado) => acoes.guardarCampo(CAMPO_AVISO, ligado)}
        data-teste="notificar-busca"
      />
    </form>
  <//>`;
}
