/**
 * Tela Buscas salvas: o que cada busca procura, quantos imóveis combinam agora, e as chaves "Ativa" e "Avisar".
 * Uma busca ativa entra nas Novidades e nos relatórios; "Avisar" vale só para busca ativa.
 */
import { html, useMemo } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { navegar } from "../nucleo/rotas.js";
import { plural } from "../dominio/formato.js";
import { Botao } from "../ui/Botao.js";
import { Esqueleto } from "../ui/Esqueleto.js";
import { EstadoVazio } from "../ui/EstadoVazio.js";
import { Icone } from "../ui/icones.js";
import { Interruptor } from "../ui/Interruptor.js";
import { Selo } from "../ui/Selo.js";
import { TopoTela } from "../ui/TopoTela.js";
import { classes } from "../ui/util.js";
import { SUGESTOES, contagemDaBusca, documentoDaBusca, sugestoesPendentes } from "./buscas/calculo.js";
import { usarEdicao } from "./buscas/edicao.js";
import { FolhaConfirmar, FolhaExcluir, FolhaMais, FolhaRenomear, textoDosCriterios } from "./buscas/folhas.js";

export const folhas = {
  "buscas-mais": FolhaMais,
  "buscas-renomear": FolhaRenomear,
  "buscas-excluir": FolhaExcluir,
  "buscas-confirmar": FolhaConfirmar,
};

function rotuloVer(contagem) {
  if (!contagem || contagem.total === 0) return "Abrir";
  return `Ver ${plural(contagem.total, "imóvel", "imóveis")}`;
}

function CartaoBusca({ busca, contagem, aoEditar }) {
  const { nomeMunicipio, acoes } = usarEstado();
  const ativa = busca.ativo !== false;
  const idNome = `busca-nome-${busca.id}`;
  const ver = () => {
    acoes.definirFiltro(busca, busca.id);
    navegar("explorar");
  };
  return html`<article
    class=${classes("buscas-cartao", !ativa && "buscas-inativa")}
    aria-labelledby=${idNome}
    data-teste="busca"
    data-id=${busca.id}
  >
    <div class="buscas-cabeca">
      <h2 class="titulo-secao" id=${idNome}>${busca.nome}</h2>
      ${contagem && contagem.novos > 0
        ? html`<${Selo} tom="ouro" data-teste="busca-novos">${plural(contagem.novos, "novo", "novos")}<//>`
        : null}
    </div>
    <p class="buscas-criterios" data-teste="busca-criterios">${textoDosCriterios(busca, nomeMunicipio)}</p>
    ${contagem && contagem.total === 0
      ? html`<p class="buscas-nenhum">Nenhum imóvel combina com ela agora.</p>`
      : null}
    <div class="buscas-chaves">
      <${Interruptor}
        rotulo="Ativa"
        ligado=${ativa}
        aoMudar=${(ligado) => acoes.atualizarBusca(busca.id, { ativo: ligado })}
        aria-label=${`Ativa: ${busca.nome}`}
        data-teste="chave-ativa"
      />
      <${Interruptor}
        rotulo="Avisar"
        ligado=${ativa && busca.notificar !== false}
        aoMudar=${(ligado) => acoes.atualizarBusca(busca.id, { notificar: ligado })}
        disabled=${!ativa}
        aria-label=${`Avisar sobre novidades: ${busca.nome}`}
        data-teste="chave-avisar"
      />
    </div>
    ${ativa ? null : html`<p class="texto-apoio">Desativada: não entra nas Novidades nem nos relatórios.</p>`}
    <div class="buscas-acoes">
      <${Botao} tamanho="pequeno" onClick=${ver} data-teste="ver-busca">${rotuloVer(contagem)}<//>
      <${Botao} tamanho="pequeno" variante="secundario" onClick=${() => aoEditar(busca)} aria-haspopup="dialog" data-teste="editar-busca"
        >Editar<span class="so-leitor"> ${busca.nome}</span><//
      >
      <${Botao}
        tamanho="pequeno"
        variante="fantasma"
        aria-haspopup="dialog"
        onClick=${() => acoes.abrirFolha("buscas-mais", { id: busca.id })}
        data-teste="mais-busca"
        >Mais<span class="so-leitor"> opções de ${busca.nome}</span><//
      >
    </div>
  </article>`;
}

function Sugestoes({ itens, contagens, primeira }) {
  const { nomeMunicipio, acoes } = usarEstado();
  const criar = async (sugestao) => {
    const documento = documentoDaBusca({ nome: sugestao.nome, filtro: sugestao.filtro, agora: Date.now() });
    const resposta = await acoes.atualizarBusca(documento.id, documento);
    if (resposta.ok) acoes.avisar("Busca criada", { tom: "ok" });
  };
  return html`<section class="buscas-sugestoes" aria-labelledby="buscas-sugestoes-titulo" data-teste="sugestoes">
    <h2 class="titulo-secao" id="buscas-sugestoes-titulo">${primeira ? "Comece por uma destas" : "Outras sugestões"}</h2>
    <ul class="buscas-sugestoes-lista">
      ${itens.map((s) => {
        const contagem = contagens.get(s.chave);
        return html`<li key=${s.chave} class="buscas-sugestao" data-teste=${`sugestao-${s.chave}`}>
          <div class="buscas-sugestao-texto">
            <h3>${s.nome}</h3>
            <p>${textoDosCriterios(s.filtro, nomeMunicipio)}</p>
            ${contagem ? html`<p>${plural(contagem.total, "imóvel", "imóveis")} agora</p>` : null}
          </div>
          <${Botao} tamanho="pequeno" variante="secundario" icone="mais" onClick=${() => criar(s)}
            >Criar<span class="so-leitor"> ${s.nome}</span><//
          >
        </li>`;
      })}
    </ul>
  </section>`;
}

function Carregando() {
  return html`<div role="status" class="buscas-lista" data-teste="buscas-carregando">
    <span class="so-leitor">Carregando as buscas</span>
    ${[0, 1].map(
      (i) => html`<div class="buscas-cartao" key=${i}>
        <${Esqueleto} largura="60%" altura="20px" />
        <${Esqueleto} largura="90%" altura="14px" />
        <${Esqueleto} largura="100%" altura="44px" />
        <${Esqueleto} largura="70%" altura="44px" />
      </div>`,
    )}
  </div>`;
}

export default function TelaBuscas() {
  const { dados, buscas, novos, agora, banco, acoes } = usarEstado();
  const editar = usarEdicao();
  const pronto = dados.fase === "ok";

  const contagens = useMemo(() => {
    const mapa = new Map();
    if (!pronto) return mapa;
    for (const busca of buscas) mapa.set(busca.id, contagemDaBusca(busca, dados.imoveis, novos, agora));
    for (const s of SUGESTOES) mapa.set(s.chave, contagemDaBusca(s.filtro, dados.imoveis, novos, agora));
    return mapa;
  }, [pronto, dados.imoveis, buscas, novos, agora]);

  const ativas = buscas.filter((b) => b.ativo !== false).length;
  const pendentes = sugestoesPendentes(buscas);
  // Lista vazia antes da resposta do banco não prova que não há buscas: nada de sugerir ainda.
  const indefinido = !banco.pronto && buscas.length === 0;

  // Com buscas salvas é o último quadro da grade; sem nenhuma, vem depois das sugestões.
  const novaBusca = html`<${Botao}
    key="nova"
    variante=${buscas.length ? "secundario" : "primario"}
    icone="filtros"
    largo=${true}
    classe=${classes("buscas-nova", buscas.length > 0 && "buscas-nova-quadro")}
    aria-haspopup="dialog"
    onClick=${() => editar(null)}
    data-teste="nova-busca"
    >${buscas.length ? "Nova busca" : "Criar do zero"}<//
  >`;

  let conteudo;
  if (indefinido && banco.desatualizado) {
    conteudo = html`<${EstadoVazio}
      icone="alerta"
      titulo="Não foi possível carregar suas buscas"
      texto="Elas continuam guardadas. A lista aparece aqui assim que a conexão voltar."
      acao=${{ rotulo: "Ir para Explorar", href: "#explorar", variante: "secundario" }}
      data-teste="buscas-sem-conexao"
    />`;
  } else if (indefinido) {
    conteudo = html`<${Carregando} />`;
  } else {
    conteudo = html`${buscas.length
        ? html`<p class="buscas-resumo" data-teste="buscas-resumo">
              ${ativas ? `${plural(ativas, "ativa: entra", "ativas: entram")} nas Novidades e nos relatórios.` : "Nenhuma ativa: as Novidades ficam sem seus achados."}
            </p>
            <div class="buscas-lista">
              ${buscas.map((busca) => html`<${CartaoBusca} key=${busca.id} busca=${busca} contagem=${contagens.get(busca.id)} aoEditar=${editar} />`)}
              ${novaBusca}
            </div>`
        : html`<div class="buscas-inicio" data-teste="buscas-vazio">
            <p>Uma busca salva guarda seus critérios, separa os achados novos e entra nos relatórios.</p>
          </div>`}
      ${pendentes.length ? html`<${Sugestoes} itens=${pendentes} contagens=${contagens} primeira=${buscas.length === 0} />` : null}
      ${buscas.length ? null : novaBusca}`;
  }

  return html`<${TopoTela} titulo="Buscas salvas" voltarPara="ajustes" />
    ${dados.fase === "erro"
      ? html`<div class="faixa buscas-sem-dados" role="alert" data-teste="buscas-sem-dados">
          <${Icone} nome="alerta" tamanho=${20} />
          <span>Sem contagem: os imóveis não carregaram.</span>
          <${Botao} variante="fantasma" tamanho="pequeno" onClick=${acoes.recarregarDados}>Tentar de novo<//>
        </div>`
      : null}
    ${conteudo}`;
}
