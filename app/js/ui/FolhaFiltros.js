/**
 * Folha de busca e filtros: todos os critérios da busca salva (contrato de dados, seção 2). Edita o rascunho do
 * estado; nada muda na lista até tocar em "Mostrar N imóveis". Cidade e palavras vêm primeiro, porque a barra
 * que abre a folha parece um campo de busca.
 *
 * Aberta pela tela Buscas (telas/buscas/edicao.js guarda a edição em `campos`), a folha diz qual busca está em
 * edição e o botão principal grava nela.
 */
import { html, useMemo, useRef, useState } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { termoDoGlossario, usarRegras } from "../nucleo/regras.js";
import { contar, descreverFiltro, filtroEhPadrao, filtroPadrao, filtrosIguais, normalizarFiltro } from "../dominio/filtros.js";
import {
  MODALIDADES,
  SINAIS,
  TIPOS,
  iconeDoTipo,
  moeda,
  plural,
  rotuloModalidade,
  rotuloSinal,
  rotuloTipoPlural,
} from "../dominio/formato.js";
import { LIMITE_NOME, erroDoNome } from "../telas/buscas/calculo.js";
import { criteriosDoPerfil } from "../telas/explorar/perfil-filtro.js";
import { Botao } from "./Botao.js";
import { Campo } from "./Campo.js";
import { CampoMunicipios } from "./CampoMunicipios.js";
import { CampoTermos, juntarTermos } from "./CampoTermos.js";
import { Chip } from "./Chip.js";
import { Folha } from "./Folha.js";
import { Termo } from "./Glossario.js";
import { Interruptor, Marcacao } from "./Interruptor.js";
import { Segmentado } from "./Segmentado.js";
import { usarId } from "./util.js";

const PRECOS_RAPIDOS = [300000, 500000, 1000000, 2000000, 5000000];
const AREAS_RAPIDAS = [
  { rotulo: "Até 2 ha", min: null, max: 2 },
  { rotulo: "2 a 10 ha", min: 2, max: 10 },
  { rotulo: "10 a 50 ha", min: 10, max: 50 },
  { rotulo: "Acima de 50 ha", min: 50, max: null },
];
const DISTANCIAS = [50, 100, 150, 200, 300];
const DESAGIOS = [20, 30, 40, 50];
const PRAZOS = [7, 15, 30, 60];
const NOTAS = [50, 60, 70, 80];
const SINAIS_SEMPRE_VISIVEIS = 5;
const REGIOES_SEMPRE_VISIVEIS = 6;
/** Campo onde a tela Buscas guarda a edição em curso: {id: string | null, original, anterior}. */
const CAMPO_EDICAO = "buscas-edicao";
/** Nome em edição: telas/buscas/edicao.js o preenche ao abrir e o apaga ao fechar. */
const CAMPO_NOME = "salvar-busca-nome";

/** Palavras do glossário ligadas a cada parte da folha. */
const TERMOS_DO_LEILAO = [
  ["leilao_judicial", "leilão judicial"],
  ["leilao_extrajudicial", "extrajudicial"],
  ["venda_direta", "venda direta"],
  ["licitacao", "licitação"],
  ["praca", "praça"],
];
const TERMOS_DA_NOTA = [
  ["nota", "nota"],
  ["avaliacao", "avaliação"],
  ["desagio", "deságio"],
];
const TERMOS_DOS_SINAIS = [
  ["fracao_ideal", "fração ideal"],
  ["direitos_possessorios", "posse"],
  ["usufruto", "nua-propriedade"],
  ["indisponibilidade", "indisponibilidade"],
  ["penhora", "penhora"],
  ["georreferenciamento", "georreferenciamento"],
];

/** Os critérios com o que está digitado nos campos de palavras e ainda não virou chip. */
function comPendentes(f, pendentes) {
  const soma = {};
  for (const [campo, texto] of Object.entries(pendentes)) {
    const termos = juntarTermos(f[campo], texto);
    if (termos.length !== f[campo].length) soma[campo] = termos;
  }
  return Object.keys(soma).length ? { ...f, ...soma } : f;
}

/** Põe ou tira um item de uma lista, sem alterar a original. */
const alternar = (lista, item) => (lista.includes(item) ? lista.filter((x) => x !== item) : [...lista, item]);

/**
 * Opções de um Segmentado numérico. "Qualquer" fica na ponta aberta da escala. Um valor salvo fora dos
 * atalhos ganha a própria opção, para nunca ficar invisível.
 */
function opcoesNumericas(valores, atual, { rotular = String, qualquerNoFim = false } = {}) {
  const todos = atual !== null && !valores.includes(atual) ? [...valores, atual].sort((a, b) => a - b) : valores;
  const opcoes = todos.map((v) => ({ valor: v, rotulo: rotular(v) }));
  const qualquer = { valor: null, rotulo: "Qualquer" };
  return qualquerNoFim ? [...opcoes, qualquer] : [qualquer, ...opcoes];
}

function Secao({ titulo, ajuda, children }) {
  const id = usarId("filtros-secao");
  return html`<section class="filtros-secao" role="group" aria-labelledby=${id}>
    <h3 class="titulo-secao" id=${id}>${titulo}</h3>
    ${ajuda ? html`<p class="filtros-ajuda">${ajuda}</p>` : null}
    ${children}
  </section>`;
}

function Subgrupo({ rotulo, ajuda, children }) {
  const id = usarId("filtros-subgrupo");
  return html`<div class="filtros-subgrupo" role="group" aria-labelledby=${id}>
    <h4 class="campo-rotulo" id=${id}>${rotulo}</h4>
    ${children}
    ${ajuda ? html`<p class="filtros-ajuda">${ajuda}</p>` : null}
  </div>`;
}

/** Linha "O que é", com os termos que existem no glossário. */
function Explicados({ termos }) {
  const { catalogo } = usarRegras();
  const conhecidos = termos.filter(([id]) => termoDoGlossario(catalogo, id));
  if (!conhecidos.length) return null;
  return html`<p class="filtros-explicados">
    <span>O que é:</span>
    ${conhecidos.map(([id, texto]) => html`<${Termo} key=${id} id=${id}>${texto}<//>`)}
  </p>`;
}

/** Escolha única em chips, para rótulos longos demais para o Segmentado. */
function Escolha({ opcoes, valor, aoMudar }) {
  return html`<div class="chips">
    ${opcoes.map(
      (o) => html`<${Chip} key=${String(o.valor)} ativo=${o.valor === valor} data-valor=${String(o.valor)} onClick=${() => aoMudar(o.valor)}>${o.rotulo}<//>`,
    )}
  </div>`;
}

function VerMais({ aberto, rotulo, aoAlternar, idTeste }) {
  return html`<${Botao}
    variante="fantasma"
    classe="filtros-ver-mais"
    aria-expanded=${aberto ? "true" : "false"}
    onClick=${aoAlternar}
    data-teste=${idTeste}
    >${aberto ? "Ver menos" : rotulo}<//
  >`;
}

/** Preenche os critérios com o perfil salvo em Ajustes. Sem perfil, não aparece. */
function UsarPerfil({ perfil, filtro, aoUsar }) {
  const criterios = useMemo(() => criteriosDoPerfil(perfil), [perfil]);
  if (!criterios) return null;
  const emUso = Object.keys(criterios).every((campo) => filtro[campo] === criterios[campo]);
  const resumo = descreverFiltro({ ...filtroPadrao(), ...criterios }).join(" · ");
  return html`<div class="filtros-perfil" data-teste="perfil">
    <${Botao} variante="secundario" tamanho="pequeno" icone="filtros" onClick=${() => aoUsar(criterios)} data-teste="usar-perfil">Usar meu perfil<//>
    <p class="filtros-ajuda" role="status">${emUso ? "Em uso: " : ""}${resumo}</p>
  </div>`;
}

export function FolhaFiltros({ aoFechar, inerte }) {
  const { dados, rascunho, filtro, municipios, nomeMunicipio, agora, buscas, buscaAtivaId, campos, config, acoes } = usarEstado();
  const f = rascunho ?? filtro;
  const editar = acoes.editarRascunho;
  const [todosOsSinais, definirTodosOsSinais] = useState(false);
  const [todasAsRegioes, definirTodasAsRegioes] = useState(false);
  const idMinMax = usarId("filtros-faixa");
  const [salvando, definirSalvando] = useState(false);
  const edicao = campos[CAMPO_EDICAO] ?? null;
  const editada = edicao?.id ? (buscas.find((b) => b.id === edicao.id) ?? null) : null;

  const nome = editada ? (campos[CAMPO_NOME] ?? editada.nome) : "";
  const [erroNome, definirErroNome] = useState("");
  const refNome = useRef(null);

  // Palavra digitada e ainda sem "Adicionar" já conta: entra no número do botão e vai junto ao mostrar ou salvar.
  const [pendentes, definirPendentes] = useState({});
  const completo = useMemo(() => comPendentes(f, pendentes), [f, pendentes]);
  // CampoTermos confirma o texto ao perder o foco. No iPhone, tocar em um botão não tira o foco do campo.
  // O campo avisa o que está digitado, e avisa "" quando esvazia (palavra confirmada, repetida ou apagada).
  const aoDigitarTermo = (campo) => (texto) => definirPendentes((p) => ((p[campo] ?? "") === texto ? p : { ...p, [campo]: texto }));
  const mudarTermos = (campo) => (termos) => editar({ [campo]: termos });
  // "Limpar tudo" também apaga o que está digitado e ainda não virou chip, nos dois campos de palavras.
  const [limpezas, definirLimpezas] = useState(0);
  const limparTudo = () => {
    acoes.limparRascunho();
    definirPendentes({});
    definirLimpezas((n) => n + 1);
  };
  const comTudo = (seguir) => () => {
    if (completo !== f) editar({ texto_inclui: completo.texto_inclui, texto_exclui: completo.texto_exclui });
    definirPendentes({});
    seguir();
  };
  const verImoveis = comTudo(acoes.aplicarRascunho);
  const salvarBusca = comTudo(() => acoes.abrirFolha("salvar-busca"));

  const total = useMemo(() => contar(dados.imoveis, completo, agora), [dados.imoveis, completo, agora]);

  const quantosPorMunicipio = useMemo(() => {
    const mapa = new Map();
    for (const { ibge } of dados.imoveis) if (Number.isInteger(ibge)) mapa.set(ibge, (mapa.get(ibge) ?? 0) + 1);
    return mapa;
  }, [dados.imoveis]);

  // A lista oficial cobre os 645 municípios; sem ela, valem os que aparecem nos imóveis carregados.
  const { listaMunicipios, regioes } = useMemo(() => {
    const porIbge = new Map((municipios?.lista ?? []).map((m) => [m.ibge, m]));
    for (const { ibge, municipio, mesorregiao, dist_capital_km } of dados.imoveis) {
      if (Number.isInteger(ibge) && municipio && !porIbge.has(ibge)) {
        porIbge.set(ibge, { ibge, nome: municipio, mesorregiao, dist_capital_km });
      }
    }
    const lista = [...porIbge.values()];
    // Regiões da mais próxima à mais distante da capital, pela distância média dos municípios.
    const distancias = new Map();
    for (const m of lista) {
      if (!m.mesorregiao) continue;
      if (!distancias.has(m.mesorregiao)) distancias.set(m.mesorregiao, []);
      if (typeof m.dist_capital_km === "number") distancias.get(m.mesorregiao).push(m.dist_capital_km);
    }
    const media = (nome) => {
      const d = distancias.get(nome);
      return d.length ? d.reduce((a, b) => a + b, 0) / d.length : Infinity;
    };
    const nomes = [...distancias.keys()].sort((a, b) => media(a) - media(b) || a.localeCompare(b, "pt-BR"));
    return { listaMunicipios: lista, regioes: nomes };
  }, [municipios, dados.imoveis]);
  // Uma região já escolhida fica sempre à vista, mesmo com a lista recolhida ou fora dela.
  const regioesVisiveis = [
    ...regioes.filter((r, i) => todasAsRegioes || i < REGIOES_SEMPRE_VISIVEIS || f.mesorregioes.includes(r)),
    ...f.mesorregioes.filter((r) => !regioes.includes(r)),
  ];

  // Um sinal já escolhido fica sempre à vista, mesmo com a lista recolhida.
  const sinais = todosOsSinais
    ? SINAIS
    : SINAIS.filter((s, i) => i < SINAIS_SEMPRE_VISIVEIS || f.excluir_sinais.includes(s));

  const precoInvertido = f.preco_min !== null && f.preco_max !== null && f.preco_min > f.preco_max;
  const areaInvertida = f.area_min_ha !== null && f.area_max_ha !== null && f.area_min_ha > f.area_max_ha;

  const semContagem = dados.fase !== "ok";
  const quantos = plural(total, "imóvel", "imóveis");
  const mostrar = semContagem ? "Aplicar filtros" : total === 0 ? "Nenhum imóvel" : `Mostrar ${quantos}`;
  // Sem resultado não há o que ver: no lugar do botão, a frase diz que ainda vale a pena salvar.
  const ver =
    !semContagem && total === 0
      ? html`<p class="filtros-sem-resultado" role="status" data-teste="sem-resultado">Nenhum anúncio combina agora. Dá para salvar e ser avisado quando aparecer.</p>`
      : html`<${Botao} variante="secundario" onClick=${verImoveis} data-teste="aplicar-filtros">${semContagem ? "Ver sem salvar" : `Ver ${quantos}`}<//>`;

  /** Grava o nome e os critérios na busca em edição. O filtro em uso no Explorar não muda. */
  const salvarAlteracoes = async () => {
    if (salvando) return;
    const problema = erroDoNome(nome, buscas, editada.id);
    if (problema) {
      // O botão está no rodapé e o campo, no alto da folha: o foco leva até ele.
      definirErroNome(problema);
      refNome.current?.querySelector("input")?.focus();
      return;
    }
    const criterios = normalizarFiltro(completo);
    const limpo = nome.trim();
    if (limpo === editada.nome && filtrosIguais(editada, criterios)) {
      acoes.fecharFolhas();
      acoes.avisar("Nada mudou nesta busca");
      return;
    }
    definirSalvando(true);
    const resposta = await acoes.atualizarBusca(editada.id, { ...criterios, nome: limpo });
    definirSalvando(false);
    if (!resposta.ok) return; // a ação já avisou o motivo; a folha fica aberta para tentar de novo
    // Se o Explorar está com esta busca, ele passa a usar os critérios novos.
    if (buscaAtivaId === editada.id) acoes.definirFiltro(criterios, editada.id);
    acoes.guardarCampo(CAMPO_EDICAO, undefined);
    acoes.guardarCampo(CAMPO_NOME, undefined);
    acoes.fecharFolhas();
    acoes.avisar("Alterações salvas", { tom: "ok" });
  };

  let titulo = "Buscar e filtrar";
  let rodape;
  if (editada) {
    titulo = `Editar: ${editada.nome}`;
    rodape = html`${ver}
      <${Botao} onClick=${salvarAlteracoes} disabled=${salvando} data-teste="salvar-alteracoes">Salvar alterações<//>`;
  } else if (edicao) {
    titulo = "Nova busca";
    rodape = html`${ver}
      <${Botao} onClick=${salvarBusca} data-teste="salvar-busca-filtros">Salvar busca<//>`;
  } else {
    rodape = html`<${Botao} variante="secundario" onClick=${salvarBusca} data-teste="salvar-busca-filtros">
        Salvar busca
      <//>
      <${Botao} onClick=${verImoveis} data-teste="aplicar-filtros">${mostrar}<//>`;
  }

  return html`<${Folha}
    titulo=${titulo}
    cheia=${true}
    aoFechar=${aoFechar}
    inerte=${inerte}
    idTeste="folha-filtros"
    acao=${html`<${Botao}
      variante="fantasma"
      tamanho="pequeno"
      disabled=${filtroEhPadrao(completo)}
      onClick=${limparTudo}
      data-teste="limpar-tudo"
      >Limpar tudo<//
    >`}
    rodape=${rodape}
  >
    <div class="filtros">
      ${editada
        ? html`<div class="filtros-nome" ref=${refNome}>
            <${Campo}
              rotulo="Nome da busca"
              valor=${nome}
              aoMudar=${(texto) => {
                definirErroNome("");
                acoes.guardarCampo(CAMPO_NOME, texto);
              }}
              erro=${erroNome}
              maxlength=${LIMITE_NOME}
              data-teste="nome-da-edicao"
            />
          </div>`
        : null}
      <${UsarPerfil} perfil=${config.perfil} filtro=${f} aoUsar=${editar} />
      <${Secao} titulo="O que você procura">
        <${CampoMunicipios}
          lista=${listaMunicipios}
          quantos=${quantosPorMunicipio}
          escolhidos=${f.municipios}
          aoMudar=${(codigos) => editar({ municipios: codigos })}
          nomeMunicipio=${nomeMunicipio}
        />
        <${CampoTermos}
          limpar=${limpezas}
          rotulo="Palavras no anúncio"
          marcador="Ex.: nascente"
          ajuda="Procura no título, na descrição, no município e no bairro. Com mais de uma palavra, o anúncio precisa ter todas."
          termos=${f.texto_inclui}
          aoMudar=${mudarTermos("texto_inclui")}
          aoDigitar=${aoDigitarTermo("texto_inclui")}
          idTeste="termo-inclui"
        />
      <//>

      <${Secao} titulo="Tipo de imóvel">
        <div class="chips">
          ${TIPOS.map(
            (tipo) => html`<${Chip}
              key=${tipo}
              icone=${iconeDoTipo(tipo)}
              ativo=${f.tipos.includes(tipo)}
              onClick=${() => editar({ tipos: alternar(f.tipos, tipo) })}
              data-teste=${`tipo-${tipo}`}
              >${rotuloTipoPlural(tipo)}<//
            >`,
          )}
        </div>
        <p class="filtros-ajuda">Sem escolher nenhum, entram todos menos terrenos.</p>
      <//>

      <${Secao} titulo="Distância e região">
        <${Subgrupo} rotulo="Distância máxima da capital, em km (em linha reta)" ajuda="Pela estrada, o caminho é mais longo.">
          <${Segmentado}
            rotulo="Distância máxima da capital, em km, em linha reta"
            opcoes=${opcoesNumericas(DISTANCIAS, f.dist_max_km, { qualquerNoFim: true })}
            valor=${f.dist_max_km}
            aoMudar=${(v) => editar({ dist_max_km: v })}
            data-teste="distancia"
          />
        <//>
        ${regioesVisiveis.length
          ? html`<${Subgrupo}
              rotulo="Regiões, da mais próxima à mais distante"
              ajuda=${f.municipios.length && f.mesorregioes.length
                ? "Com regiões e municípios escolhidos, basta o imóvel estar em um deles."
                : undefined}
            >
              <div class="chips">
                ${regioesVisiveis.map(
                  (regiao) => html`<${Chip}
                    key=${regiao}
                    ativo=${f.mesorregioes.includes(regiao)}
                    onClick=${() => editar({ mesorregioes: alternar(f.mesorregioes, regiao) })}
                    >${regiao}<//
                  >`,
                )}
              </div>
              ${regioes.length > REGIOES_SEMPRE_VISIVEIS
                ? html`<${VerMais}
                    aberto=${todasAsRegioes}
                    rotulo=${`Ver as ${regioes.length} regiões`}
                    aoAlternar=${() => definirTodasAsRegioes(!todasAsRegioes)}
                    idTeste="ver-regioes"
                  />`
                : null}
            <//>`
          : null}
      <//>

      <${Secao} titulo="Preço" ajuda="Compara com o lance mínimo da próxima praça.">
        <div class="filtros-dupla">
          <${Campo}
            rotulo="Mínimo"
            tipo="dinheiro"
            valor=${f.preco_min}
            aoMudar=${(v) => editar({ preco_min: v })}
            marcador="0"
            aria-label="Preço mínimo"
            data-teste="preco-min"
          />
          <${Campo}
            rotulo="Máximo"
            tipo="dinheiro"
            valor=${f.preco_max}
            aoMudar=${(v) => editar({ preco_max: v })}
            marcador="Sem limite"
            aria-label="Preço máximo"
            aria-describedby=${precoInvertido ? `${idMinMax}-preco` : undefined}
            data-teste="preco-max"
          />
        </div>
        ${precoInvertido
          ? html`<p class="campo-erro" id=${`${idMinMax}-preco`} role="alert">O preço mínimo está acima do máximo.</p>`
          : null}
        <div class="chips">
          ${PRECOS_RAPIDOS.map(
            (v) => html`<${Chip}
              key=${v}
              ativo=${f.preco_max === v}
              onClick=${() => editar({ preco_max: f.preco_max === v ? null : v })}
              data-teste=${`preco-ate-${v}`}
              >Até ${moeda(v, { compacto: true })}<//
            >`,
          )}
        </div>
      <//>

      <${Secao} titulo="Área do terreno">
        <div class="filtros-dupla">
          <${Campo}
            rotulo="Mínima"
            tipo="numero"
            sufixo="ha"
            valor=${f.area_min_ha}
            aoMudar=${(v) => editar({ area_min_ha: v })}
            marcador="0"
            aria-label="Área mínima em hectares"
            data-teste="area-min"
          />
          <${Campo}
            rotulo="Máxima"
            tipo="numero"
            sufixo="ha"
            valor=${f.area_max_ha}
            aoMudar=${(v) => editar({ area_max_ha: v })}
            marcador="Sem limite"
            aria-label="Área máxima em hectares"
            aria-describedby=${areaInvertida ? `${idMinMax}-area` : undefined}
            data-teste="area-max"
          />
        </div>
        ${areaInvertida
          ? html`<p class="campo-erro" id=${`${idMinMax}-area`} role="alert">A área mínima está acima da máxima.</p>`
          : null}
        <div class="chips">
          ${AREAS_RAPIDAS.map((a) => {
            const ativo = f.area_min_ha === a.min && f.area_max_ha === a.max;
            return html`<${Chip}
              key=${a.rotulo}
              ativo=${ativo}
              onClick=${() => editar({ area_min_ha: ativo ? null : a.min, area_max_ha: ativo ? null : a.max })}
              >${a.rotulo}<//
            >`;
          })}
        </div>
      <//>

      <${Secao} titulo="Leilão">
        <${Subgrupo} rotulo="Modalidade">
          <div class="chips">
            ${MODALIDADES.map(
              (m) => html`<${Chip}
                key=${m}
                ativo=${f.modalidades.includes(m)}
                onClick=${() => editar({ modalidades: alternar(f.modalidades, m) })}
                data-teste=${`modalidade-${m}`}
                >${rotuloModalidade(m)}<//
              >`,
            )}
          </div>
          <${Explicados} termos=${TERMOS_DO_LEILAO} />
        <//>
        <${Subgrupo} rotulo="Prazo máximo até o leilão, em dias">
          <${Segmentado}
            rotulo="Prazo máximo até o leilão, em dias"
            opcoes=${opcoesNumericas(PRAZOS, f.dias_ate_leilao_max, { qualquerNoFim: true })}
            valor=${f.dias_ate_leilao_max}
            aoMudar=${(v) => editar({ dias_ate_leilao_max: v })}
            data-teste="prazo"
          />
        <//>
        <${Subgrupo} rotulo="Desconto mínimo sobre a avaliação">
          <${Segmentado}
            rotulo="Desconto mínimo sobre a avaliação"
            opcoes=${opcoesNumericas(DESAGIOS, f.desagio_min_pct, { rotular: (v) => `${v}%` })}
            valor=${f.desagio_min_pct}
            aoMudar=${(v) => editar({ desagio_min_pct: v })}
            data-teste="desagio"
          />
        <//>
      <//>

      <${Secao} titulo="Situação do imóvel">
        <${Subgrupo} rotulo="Ocupação">
          <${Escolha}
            opcoes=${[
              { valor: "qualquer", rotulo: "Qualquer" },
              { valor: "desocupado", rotulo: "Só desocupados" },
              { valor: "nao_ocupado", rotulo: "Desocupados ou não informado" },
            ]}
            valor=${f.ocupacao}
            aoMudar=${(v) => editar({ ocupacao: v })}
          />
        <//>
        <${Subgrupo}
          rotulo="Construção"
          ajuda="Vale o que o anúncio diz: casa, sede, galpão ou área construída. Se ele não diz nada, conta como sem construção."
        >
          <${Escolha}
            opcoes=${[
              { valor: null, rotulo: "Tanto faz" },
              { valor: true, rotulo: "Com casa ou construção" },
              { valor: false, rotulo: "Sem construção informada" },
            ]}
            valor=${f.com_construcao}
            aoMudar=${(v) => editar({ com_construcao: v })}
          />
        <//>
        <${Subgrupo}
          rotulo="Nota mínima, de 0 a 100"
          ajuda="Triagem automática do app, para ordenar a lista."
        >
          <${Segmentado}
            rotulo="Nota mínima"
            opcoes=${opcoesNumericas(NOTAS, f.nota_min)}
            valor=${f.nota_min}
            aoMudar=${(v) => editar({ nota_min: v })}
            data-teste="nota"
          />
          <${Explicados} termos=${TERMOS_DA_NOTA} />
        <//>
      <//>

      <${Secao} titulo="Esconder imóveis com" ajuda="Marque os pontos de atenção que você não quer ver ou escreva palavras.">
        <div class="filtros-marcacoes">
          ${sinais.map((s) => {
            const info = rotuloSinal(s);
            return html`<${Marcacao}
              key=${s}
              rotulo=${info.rotulo}
              ajuda=${info.explicacao}
              marcado=${f.excluir_sinais.includes(s)}
              aoMudar=${() => editar({ excluir_sinais: alternar(f.excluir_sinais, s) })}
              data-teste=${`sinal-${s}`}
            />`;
          })}
        </div>
        <${VerMais}
          aberto=${todosOsSinais}
          rotulo=${`Ver os ${SINAIS.length} pontos de atenção`}
          aoAlternar=${() => definirTodosOsSinais(!todosOsSinais)}
          idTeste="ver-sinais"
        />
        <${Explicados} termos=${TERMOS_DOS_SINAIS} />
        <${CampoTermos}
          limpar=${limpezas}
          rotulo="Com estas palavras no anúncio"
          marcador="Ex.: usufruto"
          termos=${f.texto_exclui}
          aoMudar=${mudarTermos("texto_exclui")}
          aoDigitar=${aoDigitarTermo("texto_exclui")}
          idTeste="termo-exclui"
        />
      <//>

      <${Secao} titulo="Também mostrar">
        <${Interruptor}
          rotulo="Anúncios incompletos"
          ajuda="Mantém na lista quem não informa preço, área ou outro dado que você filtrou."
          ligado=${f.incluir_incompletos}
          aoMudar=${(v) => editar({ incluir_incompletos: v })}
          data-teste="incluir-incompletos"
        />
        <${Interruptor}
          rotulo="Leilões encerrados"
          ajuda="Inclui suspensos, vendidos e os que já passaram da última praça."
          ligado=${f.incluir_encerrados}
          aoMudar=${(v) => editar({ incluir_encerrados: v })}
          data-teste="incluir-encerrados"
        />
      <//>
    </div>
  <//>`;
}
