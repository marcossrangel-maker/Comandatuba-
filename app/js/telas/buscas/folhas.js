/**
 * Folhas da tela Buscas salvas: mais opções, renomear, excluir e confirmar os critérios alterados.
 */
import { html, useEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { navegar } from "../../nucleo/rotas.js";
import { descreverFiltro, filtrosIguais, normalizarFiltro } from "../../dominio/filtros.js";
import { Botao } from "../../ui/Botao.js";
import { Campo } from "../../ui/Campo.js";
import { Folha } from "../../ui/Folha.js";
import { Icone } from "../../ui/icones.js";
import { maiuscula } from "../../dominio/formato.js";
import { LIMITE_NOME, documentoDaBusca, erroDoNome, nomeDaCopia, nomeNovoDaBusca } from "./calculo.js";

const usarBusca = (id) => usarEstado().buscas.find((b) => b.id === id) ?? null;

/** Critérios em uma linha, para o cartão e para as folhas. */
export function textoDosCriterios(filtro, nomeMunicipio) {
  const partes = descreverFiltro(filtro, { nomeMunicipio });
  const texto = partes.length ? partes.join(" · ") : "todos os imóveis abertos, sem restrições";
  return maiuscula(texto);
}

/** A busca sumiu com a folha aberta (excluída em outro aparelho). */
function BuscaAusente({ titulo, aoFechar, inerte }) {
  return html`<${Folha} titulo=${titulo} aoFechar=${aoFechar} inerte=${inerte}>
    <p>Esta busca não existe mais.</p>
  <//>`;
}

export function FolhaMais({ dados, aoFechar, inerte }) {
  const { buscas, acoes } = usarEstado();
  const busca = usarBusca(dados?.id);
  if (!busca) return html`<${BuscaAusente} titulo="Opções" aoFechar=${aoFechar} inerte=${inerte} />`;

  const duplicar = async () => {
    const copia = documentoDaBusca({
      nome: nomeDaCopia(busca.nome, buscas),
      filtro: busca,
      notificar: busca.notificar !== false,
      ativo: busca.ativo !== false,
      agora: Date.now(),
    });
    aoFechar();
    const resposta = await acoes.atualizarBusca(copia.id, copia);
    if (resposta.ok) acoes.avisar(`Criada: ${copia.nome}`, { tom: "ok" });
  };

  const abrir = (nome) => acoes.abrirFolha(nome, { id: busca.id });

  const opcao = (icone, rotulo, aoTocar, teste, classe = "") => html`<button
    type="button"
    class=${`buscas-opcao ${classe}`}
    onClick=${aoTocar}
    data-teste=${teste}
  >
    <${Icone} nome=${icone} tamanho=${22} /><span>${rotulo}</span>
  </button>`;

  return html`<${Folha} titulo="Opções da busca" aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-buscas-mais">
    <p class="buscas-folha-nome">${busca.nome}</p>
    <div class="buscas-opcoes">
      ${opcao("editar", "Renomear", () => abrir("buscas-renomear"), "renomear")}
      ${opcao("copiar", "Duplicar", duplicar, "duplicar")}
      ${opcao("lixeira", "Excluir", () => abrir("buscas-excluir"), "excluir", "buscas-opcao-perigo")}
    </div>
  <//>`;
}

export function FolhaRenomear({ dados, aoFechar, inerte }) {
  const { buscas, campos, acoes } = usarEstado();
  const busca = usarBusca(dados?.id);
  const [erro, definirErro] = useState("");
  const [salvando, definirSalvando] = useState(false);
  const chave = `buscas-nome-${dados?.id}`;
  useEffect(() => () => acoes.guardarCampo(chave, undefined), [chave]);
  if (!busca) return html`<${BuscaAusente} titulo="Renomear busca" aoFechar=${aoFechar} inerte=${inerte} />`;
  const nome = campos[chave] ?? busca.nome;

  const salvar = async (evento) => {
    evento?.preventDefault();
    if (salvando) return;
    const problema = erroDoNome(nome, buscas, busca.id);
    if (problema) {
      definirErro(problema);
      return;
    }
    definirSalvando(true);
    const resposta = await acoes.atualizarBusca(busca.id, { nome: nome.trim() });
    definirSalvando(false);
    if (!resposta.ok) return; // a ação já avisou; a folha fica para tentar de novo
    acoes.fecharFolhas();
    acoes.avisar("Nome alterado", { tom: "ok" });
  };

  return html`<${Folha}
    titulo="Renomear busca"
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-buscas-renomear"
    rodape=${html`<${Botao} onClick=${salvar} disabled=${salvando} data-teste="confirmar-renomear">Salvar nome<//>`}
  >
    <form onSubmit=${salvar}>
      <${Campo}
        rotulo="Nome da busca"
        valor=${nome}
        aoMudar=${(texto) => {
          definirErro("");
          acoes.guardarCampo(chave, texto);
        }}
        erro=${erro}
        maxlength=${LIMITE_NOME}
        data-teste="novo-nome"
      />
    </form>
  <//>`;
}

export function FolhaExcluir({ dados, aoFechar, inerte }) {
  const { acoes } = usarEstado();
  const busca = usarBusca(dados?.id);
  if (!busca) return html`<${BuscaAusente} titulo="Excluir busca" aoFechar=${aoFechar} inerte=${inerte} />`;

  const excluir = async () => {
    acoes.fecharFolhas();
    const resposta = await acoes.removerBusca(busca.id);
    if (!resposta.ok) return;
    acoes.avisar("Busca excluída", {
      acao: { rotulo: "Desfazer", aoAcionar: () => void acoes.atualizarBusca(busca.id, busca) },
    });
  };

  return html`<${Folha}
    titulo="Excluir busca?"
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-buscas-excluir"
    rodape=${html`<div class="buscas-dupla">
      <${Botao} variante="secundario" onClick=${aoFechar}>Cancelar<//>
      <${Botao} variante="perigo" icone="lixeira" onClick=${excluir} data-teste="confirmar-excluir">Excluir<//>
    </div>`}
  >
    <p class="buscas-folha-nome">${busca.nome}</p>
    <p class="buscas-folha-texto">
      Ela deixa de aparecer no Explorar, nas Novidades e nos relatórios. Os imóveis que você acompanha continuam no
      catálogo.
    </p>
  <//>`;
}

/** Depois de "Mostrar N imóveis" na edição: os critérios novos ainda não estão na busca salva. */
export function FolhaConfirmar({ dados, aoFechar, inerte }) {
  const { buscas, nomeMunicipio, acoes } = usarEstado();
  const busca = usarBusca(dados?.id);
  const [salvando, definirSalvando] = useState(false);
  const decidiu = useRef(false);

  // Fechar sem escolher (X, véu, voltar ou Esc) não muda a busca e devolve o filtro de antes.
  useEffect(
    () => () => {
      if (decidiu.current || !dados?.anterior) return;
      acoes.definirFiltro(dados.anterior.filtro, dados.anterior.buscaAtivaId);
      acoes.avisar("A busca ficou como estava", {
        acao: {
          rotulo: "Retomar",
          aoAcionar: () => {
            acoes.definirFiltro(dados.filtro, null);
            acoes.abrirFolha("buscas-confirmar", dados);
          },
        },
      });
    },
    [],
  );

  if (!busca) return html`<${BuscaAusente} titulo="Atualizar busca" aoFechar=${aoFechar} inerte=${inerte} />`;

  const nomeNovo = nomeNovoDaBusca(dados.nome, busca, buscas);
  const usarSemSalvar = () => {
    decidiu.current = true;
    navegar("explorar");
  };
  const atualizar = async () => {
    if (salvando) return;
    definirSalvando(true);
    const resposta = await acoes.atualizarBusca(busca.id, { ...normalizarFiltro(dados.filtro), ...(nomeNovo ? { nome: nomeNovo } : {}) });
    definirSalvando(false);
    if (!resposta.ok) return;
    decidiu.current = true;
    acoes.definirFiltro(dados.filtro, busca.id);
    navegar("explorar");
    acoes.avisar("Busca atualizada", { tom: "ok" });
  };

  return html`<${Folha}
    titulo="Atualizar busca"
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-buscas-confirmar"
    rodape=${html`<div class="buscas-dupla">
      <${Botao} variante="secundario" onClick=${usarSemSalvar} data-teste="usar-sem-salvar">Usar sem salvar<//>
      <${Botao} onClick=${atualizar} disabled=${salvando} data-teste="confirmar-atualizar">Atualizar<//>
    </div>`}
  >
    <p class="buscas-folha-nome">${busca.nome}</p>
    ${nomeNovo ? html`<p class="buscas-folha-texto" data-teste="nome-novo">Novo nome: <strong>${nomeNovo}</strong></p>` : null}
    ${filtrosIguais(busca, dados.filtro)
      ? null
      : html`<dl class="buscas-antes-depois">
          <dt>Antes</dt>
          <dd>${textoDosCriterios(busca, nomeMunicipio)}</dd>
          <dt>Agora</dt>
          <dd class="buscas-depois">${textoDosCriterios(dados.filtro, nomeMunicipio)}</dd>
        </dl>`}
  <//>`;
}
