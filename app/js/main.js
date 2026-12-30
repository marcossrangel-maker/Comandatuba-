/**
 * Partida do app: banco, estado, casca (abas, área que rola, folhas, avisos) e troca de telas.
 *
 * Cada tela é um módulo de js/telas/ que exporta:
 * - default: componente que recebe {rota, id};
 * - folhas (opcional): {nome: Componente}, aberta com acoes.abrirFolha(nome, dados). O componente recebe
 *   {dados, aoFechar, inerte} e devolve uma <Folha>. As que servem a qualquer tela ficam em FOLHAS_GERAIS.
 */
import { html, render, useEffect, useErrorBoundary, useLayoutEffect, useMemo, useRef, useState } from "./lib/preact-htm.js";
import * as armazenamento from "./nucleo/armazenamento.js";
import { ProvedorEstado, usarEstado } from "./nucleo/estado.js";
import { aplicarTema } from "./nucleo/plataforma.js";
import { aoSairDaRota, navegar, rolagem, rolagemAoEntrar, rotaAtual, usarRota } from "./nucleo/rotas.js";
import { Avisos } from "./ui/Aviso.js";
import { BarraAbas } from "./ui/BarraAbas.js";
import { EstadoVazio } from "./ui/EstadoVazio.js";
import { usarVoltarFechaFolhas } from "./ui/Folha.js";
import { FolhaGlossario } from "./ui/Glossario.js";
import { Icone } from "./ui/icones.js";
import { classes } from "./ui/util.js";
import * as explorar from "./telas/explorar.js";
import * as catalogo from "./telas/catalogo.js";
import * as novidades from "./telas/novidades.js";
import * as ajustes from "./telas/ajustes.js";
import * as buscas from "./telas/buscas.js";
import * as detalhe from "./telas/detalhe.js";
import * as dd from "./telas/dd.js";
import { temPrazoCurto } from "./telas/catalogo/agenda.js";
import { precisamDeDecisao } from "./telas/catalogo/pendencias.js";
import { usarItens } from "./telas/catalogo/usarItens.js";
import { contagemDaAba } from "./telas/novidades/calculo.js";

/** Nome da rota -> módulo da tela, classe CSS (.tela-<css>) e nome lido por leitores de tela. */
const TELAS = {
  explorar: { modulo: explorar, css: "explorar", nome: "Explorar" },
  catalogo: { modulo: catalogo, css: "catalogo", nome: "Catálogo" },
  novidades: { modulo: novidades, css: "novidades", nome: "Novidades" },
  ajustes: { modulo: ajustes, css: "ajustes", nome: "Ajustes" },
  buscas: { modulo: buscas, css: "buscas", nome: "Buscas salvas" },
  imovel: { modulo: detalhe, css: "detalhe", nome: "Detalhe do imóvel", semAbas: true },
  dd: { modulo: dd, css: "dd", nome: "Análise do imóvel", semAbas: true },
};

/** Folhas que não pertencem a nenhuma tela. */
const FOLHAS_GERAIS = { glossario: FolhaGlossario };

const FOLHAS = Object.assign({}, FOLHAS_GERAIS, ...Object.values(TELAS).map(({ modulo }) => modulo.folhas ?? {}));

/* ------------------------------------------------------------------ falhas */

/** Segura o erro de uma tela para que as abas continuem funcionando. */
function LimiteDeErro({ children, geral = false }) {
  const [erro, tentarDeNovo] = useErrorBoundary((falha) => console.error(falha));
  if (!erro) return children;
  return html`<div class=${geral ? "falha-geral" : undefined} role="alert">
    <${EstadoVazio}
      icone="alerta"
      titulo="Algo deu errado aqui"
      texto="Seu catálogo e suas buscas continuam guardados."
      acao=${{ rotulo: "Tentar de novo", icone: "atualizar", aoAcionar: tentarDeNovo }}
      data-teste="falha"
    />
  </div>`;
}

/* ------------------------------------------------------------------ casca */

function textoDaFaixa(banco) {
  if (banco.somenteLeitura) return "Modo somente leitura: as alterações não serão salvas.";
  if (banco.desatualizado) return "Catálogo e buscas podem estar desatualizados. Reconectando...";
  if (banco.volatil) return "Este navegador não guarda dados: catálogo e buscas valem só nesta visita.";
  return "";
}

/**
 * Guarda a rolagem de cada rota ao sair e devolve ao voltar. Se o conteúdo ainda não tem altura para
 * isso (dados chegando), tenta de novo quando os dados chegam, a menos que a pessoa já tenha rolado.
 */
function usarRolagem(ref, rota, fase) {
  const pendente = useRef(0);

  useEffect(
    () =>
      aoSairDaRota((deixada) => {
        if (ref.current) rolagem.guardar(deixada.hash, ref.current.scrollTop);
      }),
    [],
  );

  const aplicar = () => {
    const area = ref.current;
    if (!area) return;
    area.scrollTop = pendente.current;
    if (area.scrollTop >= pendente.current - 1) pendente.current = 0;
  };

  useLayoutEffect(() => {
    pendente.current = rolagemAoEntrar();
    aplicar();
  }, [rota.hash]);

  useLayoutEffect(() => {
    if (pendente.current > 0) aplicar();
  }, [fase]);

  const desistir = () => {
    pendente.current = 0;
  };
  return { onWheel: desistir, onTouchMove: desistir, onKeyDown: desistir };
}

function PilhaDeFolhas() {
  const { folhas, acoes } = usarEstado();
  const abertas = folhas.filter((folha) => FOLHAS[folha.nome]);
  usarVoltarFechaFolhas(abertas.length, acoes.fecharFolha);
  return abertas.map(
    (folha, i) => html`<${FOLHAS[folha.nome]}
      key=${`${folha.nome}-${i}`}
      dados=${folha.dados}
      inerte=${i < abertas.length - 1}
      aoFechar=${() => acoes.fecharFolha(folha.nome)}
    />`,
  );
}

/**
 * Conta os itens do bloco "Precisa de decisão" com as mesmas peças da tela Catálogo. Não desenha nada: só existe
 * enquanto há leilão perto entre os acompanhados, para não carregar regras e análises à toa na abertura.
 */
function ContaDecisoes({ aoContar }) {
  const { itens } = usarItens();
  const quantos = useMemo(() => precisamDeDecisao(itens).length, [itens]);
  useEffect(() => aoContar(quantos), [quantos]);
  useEffect(() => () => aoContar(0), []);
  return null;
}

function Casca() {
  const rota = usarRota();
  const { dados, banco, folhas, novos, buscas, catalogo, config, agora, avisos, acoes } = usarEstado();
  const tela = TELAS[rota.nome];
  const principal = useRef(null);
  const primeira = useRef(true);
  const aoRolar = usarRolagem(principal, rota, dados.fase);
  const faixa = textoDaFaixa(banco);
  const novidades = useMemo(
    () => contagemDaAba({ dados, buscas, novos, catalogo, vistoAte: config.visto_ate, agora }),
    [dados, buscas, novos, catalogo, config.visto_ate, agora],
  );

  const [decisoes, definirDecisoes] = useState(0);
  const haPrazoCurto = useMemo(
    () => dados.fase !== "carregando" && temPrazoCurto({ documentos: catalogo.values(), porId: dados.porId, agora }),
    [dados, catalogo, agora],
  );

  // Ao trocar de tela o foco vai para a área principal: leitores de tela anunciam o nome da tela nova.
  useEffect(() => {
    if (primeira.current) primeira.current = false;
    else principal.current?.focus({ preventScroll: true });
  }, [rota.hash]);

  return html`<div class=${classes("casca", tela.semAbas && "sem-abas")} inert=${folhas.some((f) => FOLHAS[f.nome])}>
      <${BarraAbas} rota=${rota} contadores=${{ novidades, catalogo: decisoes }} />
      ${haPrazoCurto ? html`<${ContaDecisoes} aoContar=${definirDecisoes} />` : null}
      <main class="principal" id="principal" data-rolagem tabindex="-1" aria-label=${tela.nome} ref=${principal} ...${aoRolar}>
        ${faixa
          ? html`<p class="faixa-estado" role="status" data-teste="faixa-estado">
              <${Icone} nome="alerta" tamanho=${18} /><span>${faixa}</span>
            </p>`
          : null}
        <div class=${`tela tela-${tela.css}`} key=${rota.hash} data-teste=${`tela-${tela.css}`}>
          <${LimiteDeErro}><${tela.modulo.default} rota=${rota} id=${rota.id} /><//>
        </div>
      </main>
    </div>
    <${LimiteDeErro}><${PilhaDeFolhas} /><//>
    <${Avisos} avisos=${avisos} aoDispensar=${acoes.dispensarAviso} />`;
}

/* ------------------------------------------------------------------ partida */

let iniciado = false;

/** @param {object | null | undefined} quente instantâneo entregue antes da recarga de uma nova versão */
async function iniciar(quente) {
  if (iniciado) return;
  iniciado = true;
  const inicial = quente && typeof quente === "object" ? quente : {};
  rolagem.restaurar(inicial.rolagem);
  if (typeof inicial.rota === "string" && inicial.rota !== rotaAtual().hash) navegar(inicial.rota, { substituir: true });

  await armazenamento.iniciar();
  // O tema escolhido entra antes do primeiro desenho, para a tela não piscar.
  const config = armazenamento.colecao("config").atual().find((doc) => doc.id === "app");
  if (config?.tema) aplicarTema(config.tema);

  const raiz = document.getElementById("app");
  raiz.textContent = "";
  render(
    html`<${LimiteDeErro} geral=${true}><${ProvedorEstado} inicial=${inicial}><${Casca} /><//><//>`,
    raiz,
  );
}

const quente = window.claude?.hot;
if (typeof quente?.ready === "function") {
  quente.ready(iniciar);
  // Se a plataforma não responder, o app abre assim mesmo, sem o estado anterior.
  setTimeout(() => iniciar({}), 3000);
} else {
  iniciar(quente?.data);
}
