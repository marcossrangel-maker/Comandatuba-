# Arquitetura do app Garimpo Rural

App em módulos ES puros, sem etapa de build e sem dependências externas. Roda em três ambientes: página hospedada (artefato, com CSP rígida), site estático e WebView do Android. Este arquivo substitui a leitura dos módulos: leia-o inteiro antes de escrever uma tela.

## 1. Partida e casca

`index.html` mostra um esqueleto estático e carrega `js/main.js`, que: recebe o instantâneo de recarga (`claude.hot`), inicia o armazenamento, aplica o tema, limpa `#app` e monta `ProvedorEstado > Casca`.

```
#app
  .casca (.sem-abas em detalhe e dd, no celular)      fica inerte com folha aberta
    nav.abas                                          barra inferior; trilho lateral a partir de 900 px
    main#principal.principal[data-rolagem]            única área que rola
      p.faixa-estado                                  só se o banco estiver desatualizado, somente leitura ou volátil
      .tela.tela-<nome>                               a sua tela é desenhada aqui dentro
  folhas abertas
  .avisos
```

| Rota | Módulo | Classe | Estilos |
|---|---|---|---|
| `#explorar` (padrão) | `telas/explorar.js` | `.tela-explorar` | `css/tela-explorar.css` |
| `#catalogo` | `telas/catalogo.js` | `.tela-catalogo` | `css/tela-catalogo.css` |
| `#novidades` | `telas/novidades.js` | `.tela-novidades` | `css/tela-novidades.css` |
| `#ajustes` | `telas/ajustes.js` | `.tela-ajustes` | `css/tela-ajustes.css` |
| `#buscas` | `telas/buscas.js` | `.tela-buscas` | `css/tela-buscas.css` |
| `#imovel-<id>` | `telas/detalhe.js` | `.tela-detalhe` | `css/tela-detalhe.css` |
| `#dd-<id>` | `telas/dd.js` | `.tela-dd` | `css/tela-dd.css` |

As peças de cada tela ficam em uma pasta com o nome dela (`telas/detalhe/`, `telas/explorar/`...); as contas puras, nos arquivos `calculo*.js`, `*-calculo.js`, `agenda.js`, `analise.js`, `copia.js` e afins, com teste de unidade.

Em tela interna (imóvel, análise, buscas) a barra destaca a aba de onde a pessoa veio.

### Contrato de um módulo de tela

```js
import { html } from "../lib/preact-htm.js";
import { usarEstado } from "../nucleo/estado.js";
import { TopoTela } from "../ui/TopoTela.js";
import { Folha } from "../ui/Folha.js";
import { Botao } from "../ui/Botao.js";

export default function TelaExemplo({ rota, id }) {   // id: null nas rotas simples
  const { dados, acoes } = usarEstado();
  const imovel = dados.porId.get(id);
  return html`<${TopoTela} titulo="Exemplo" />
    <${Botao} onClick=${() => acoes.abrirFolha("exemplo", { id })}>Abrir<//>`;
}

// Opcional: folhas desta tela. O nome precisa ser único em todo o app.
export const folhas = { exemplo: FolhaExemplo };

function FolhaExemplo({ dados, aoFechar, inerte }) {  // dados: o que foi passado em abrirFolha
  return html`<${Folha} titulo="Exemplo" aoFechar=${aoFechar} inerte=${inerte}
    rodape=${html`<${Botao} onClick=${aoFechar}>Pronto<//>`}>
    <p>Conteúdo de ${dados.id}</p>
  <//>`;
}
```

Não crie outro `<div class="tela">`. A chave da tela é a rota: abrir outro imóvel monta a tela de novo.

## 2. Estado: `js/nucleo/estado.js`

`usarEstado()` devolve um objeto com:

| Campo | Conteúdo |
|---|---|
| `dados` | `{fase: "carregando" ou "ok" ou "erro", imoveis, porId: Map, meta, mudancas, origem, descartados, erro}`. `pracas`, `sinais`, `fotos`, `docs`, `outras_fontes` e `nota_fatores` são sempre listas e `sinais_trechos` é sempre objeto; os demais campos podem faltar. `porId` também acha, pelo id antigo, o anúncio reunido a outro: use `imovel.id`, não o id da rota. |
| `resultados` | imóveis já filtrados por `filtro` e ordenados por `ordenacao` |
| `filtro`, `buscaAtivaId`, `ordenacao`, `visao` | filtro em uso, id da busca salva aplicada (ou null), critério, `"lista"` ou `"mapa"` |
| `rascunho` | filtro em edição na folha chamada `"filtros"` (null com ela fechada) |
| `catalogo` | `Map` de id do imóvel para o documento. O item gravado com o id de um anúncio que a coleta depois reuniu a outro aparece com o id atual e traz `gravado_como` (ver `nucleo/reunidos.js`); as ações do catálogo já gravam no documento certo |
| `buscas`, `config` | lista de buscas salvas; `{tema, ordenacao, visto_ate, fonte_remota, perfil?, vistos?, relatorios_lidos?}` |
| `novos` | `Set` de ids novos desde `config.visto_ate` (sem ele, últimos 7 dias) |
| `municipios`, `nomeMunicipio(ibge)` | `{lista, porIbge, ...}` ou null enquanto carrega; nome ou undefined |
| `banco` | `{modo, pronto, somenteLeitura, desatualizado, volatil}` |
| `folhas`, `avisos`, `campos` | pilha de folhas, avisos na tela, valores guardados por `guardarCampo` |
| `agora` | relógio em ms, muda a cada minuto. Passe-o às funções de domínio em vez de usar `Date.now()` ao desenhar. |

`acoes` (referência estável; pode ir em dependências de hooks):

| Ação | Efeito |
|---|---|
| `alternarCatalogo(imovel, {avisaEntrada?}) -> boolean` | põe com etapa `interesse` ou tira ("Saiu do catálogo", com "Desfazer"). `avisaEntrada` também avisa ao pôr: é o que o coração dos cartões usa, por `ui/usarAcompanhar.js`. O aviso novo do catálogo substitui o anterior. O resumo guardado inclui `ramo` e `tribunal`, para o checklist seguir certo se o imóvel sair dos dados |
| `atualizarCatalogo(id, parcial)`, `removerDoCatalogo(id)` | muda etapa, notas, lance_max, checklist (mescla só o primeiro nível) |
| `definirFiltro(filtro, buscaAtivaId?)`, `limparFiltro()`, `definirTipos(tipos)` | filtro em uso |
| `trocarFiltroComDesfazer(filtro, texto)` | troca o filtro por um atalho (limpar o local, buscar só em uma cidade ou região, esconder os anúncios incompletos) e avisa com "Desfazer", que devolve o filtro e a busca salva de antes. Só o aviso da última troca fica na tela: qualquer outra mudança de filtro o dispensa, porque desfazer voltaria a uma busca mais velha |
| `definirOrdenacao(id)`, `definirVisao("lista" ou "mapa")` | ordenação (vai para a config) e modo de exibição |
| `abrirFolha(nome, dados?)`, `fecharFolha(nome?)`, `fecharFolhas()` | `dados` precisa ser serializável em JSON. A folha que já está no topo não abre de novo; mais abaixo na pilha ela pode repetir (glossário, regra, glossário) |
| `editarRascunho(parcial)`, `limparRascunho()`, `aplicarRascunho()` | folha `"filtros"`: ela nasce com cópia do filtro em uso; aplicar fecha a folha |
| `salvarBusca({nome, notificar, filtro})`, `atualizarBusca(id, parcial)`, `removerBusca(id)`, `aplicarBusca(id)` | mesmo nome atualiza a busca existente; aplicar a que já está ativa volta ao padrão |
| `configurar(parcial)`, `marcarVisto()` | configuração; zera os selos "Novo" |
| `registrarVisita(id)`, `marcarRelatorioLido(id)` | "Vistos recentemente" (o próprio estado chama quando a rota do imóvel abre) e selo "Não lido" do relatório. Falham em silêncio |
| `avisar(texto, {tom?, acao?: {rotulo, aoAcionar}})`, `dispensarAviso(id)` | aviso curto, no alto nas telas das abas (sobre o cabeçalho) e na base nas telas internas, que têm o botão voltar no alto: some em 4 s, ou em 7 s quando tem ação, e ao trocar de rota. Abrir uma folha fecha os que não têm ação. Para avisar e navegar no mesmo gesto, navegue primeiro |
| `guardarCampo(chave, valor)` | rascunho de campo que sobrevive à recarga de versão; `undefined` apaga |
| `recarregarDados()` | busca de novo os arquivos do coletor |

As ações que gravam devolvem `Promise<{ok, erro?}>`, aparecem na hora (otimistas) e já avisam quando falham.

## 3. Armazenamento: `js/nucleo/armazenamento.js`

Mesma API com banco do artefato ou `localStorage`. `buscas`, `catalogo` e `config` já chegam por `usarEstado()`: não se inscreva nelas. Use direto só `dd_pedidos`, `dd` e `relatorios`:

```js
import { colecao } from "../nucleo/armazenamento.js";

function usarColecao(nome) {
  const [lista, definir] = useState(() => colecao(nome).atual());
  useEffect(() => colecao(nome).assinar(definir), [nome]);   // assinar devolve a função que encerra
  return lista;                                              // [{id, ...dados}] em ordem de id
}

const r = await colecao("dd_pedidos").gravar(id, { id, pedido_em: paraIso(Date.now()), status: "pendente", obs: "", anexos: [] });
if (!r.ok) acoes.avisar("Não foi possível salvar agora.", { tom: "erro" });
```

`colecao(nome)`: `atual()`, `listar()`, `obter(id)`, `gravar(id, dados)` (substitui tudo), `mesclar(id, parcial)` (cria se não existir), `remover(id)`, `assinar(fn(lista, {sincronizada}))`, `sincronizada()`, `aguardar(limiteMs?)`. Outras exportações: `iniciar()`, `estadoDoBanco()`, `assinarEstadoDoBanco(fn)`, `descarregarEscritas()`, `criarBanco(opcoes)` (testes), `COLECOES`.

Regras: grave só em resposta a uma ação da pessoa (nunca ao desenhar, em relógio, ao carregar ou dentro de `assinar`). Abrir um imóvel conta como ação: grava a visita em `config/app.vistos`, no máximo uma vez por minuto para o mesmo imóvel. Lista vazia com `sincronizada: false` não prova que não há nada: mostre "carregando". Fila, espera entre escritas e somente leitura já são tratadas aqui.

## 4. Demais módulos do núcleo

`js/nucleo/plataforma.js`
- `ambiente() -> "artefato" | "android" | "web"`; `usar(nome, {limiteMs = 8000}) -> Promise<capacidade | null>`.
- `urlDoApp(caminho)`: use para todo arquivo próprio. `urlSegura(url) -> string | null` (só https).
- `atributosLinkExterno(url) -> {href, target, rel} | null`; `copiarTexto(texto) -> Promise<boolean>` (só em clique; nas telas prefira `copiarComAviso`, de `ui/Copiar.js`).
- `podeCarregarImagensRemotas()`, `fotoValida(entrada) -> string | null`, `urlDaFoto(entrada) -> string | null`, `fotosExibiveis(imovel) -> string[]`.
- `aplicarTema("auto" | "claro" | "escuro")`, `ponteAndroid.disponivel()`, `ponteAndroid.salvarEstado(objeto)`, `ponteAndroid.salvaArquivos()`, `ponteAndroid.salvarArquivo(nome, conteudo, tipo)`.

`js/nucleo/rotas.js`
- `navegar(destino, {substituir?})`, `voltar(padrao = "explorar")`, `hrefDe(nome, id?) -> "#nome-id"`, `usarRota() -> {nome, id, hash}`, `rotaAtual()`, `interpretar(hash)`, `assinarRota(fn)`, `aoSairDaRota(fn)`, `definirGuardaDeVolta(fn)` (só `ui/Folha.js` usa), `abaDeOrigem()`, `rolagem`, `rolagemAoEntrar()`, `ROTAS_SIMPLES`, `ROTAS_COM_ID`.
- A rolagem é guardada e devolvida pela casca: as telas não cuidam disso.

`js/nucleo/dados.js`: `carregarDados({fonteRemota?})`, `normalizarImovel(bruto)`, `dadosVazios()`. As telas usam `usarEstado().dados`.
- No artefato a coleta vem do banco privado (coleção `dados`, lida por `dados-banco.js`): `dados.origem.tipo` é `"banco"` e cada imóvel pode ter `capa`, uma peça de uma folha de capas servida em `/_blob/<id>`. Banco sem resposta ou coleta pela metade vira `dados.fase === "erro"` (com "Tentar de novo"); os arquivos de demonstração de `data/` só entram, com aviso, quando o banco responde e ainda não tem coleta.
- Fora do artefato: fonte remota opcional (Ajustes) e, por fim, os arquivos de `data/`.

`js/nucleo/imagens.js`: `imagensExibiveis(imovel) -> [{chave, url, peca}]` (a capa do banco primeiro, depois as fotos que o ambiente deixa carregar), `pecaValida(capa)`, `recorteDaPeca(peca)`. Desenhe sempre com `ui/Imagem.js`.

`js/nucleo/mapa.js`: `carregarMapa() -> Promise<mapa | null>`, `mapaCarregado()`, `recorte(mapa, ibge, {proporcao?, largura?})`, `estadoInteiro(mapa) -> {caixa, formas}`, `prepararMapa(bruto)`, `caixaDoCaminho(d)`, `RECORTE_LARGURA`, `RECORTE_PROPORCAO`, `carregarMunicipios()`, `prepararMunicipios(lista)`. O `mapa` pronto tem `formas` (`{i, x, y, d, caixa}`), `porIbge`, `capital` e `kmPorUnidade`. Falha não fica guardada: a chamada seguinte tenta de novo.

Outros módulos do núcleo (a assinatura completa está no alto de cada arquivo):

| Arquivo | Para quê |
|---|---|
| `regras.js` | catálogo jurídico de `data/regras.json` (ver abaixo). Texto jurídico só sai daqui ou do documento da análise |
| `dd.js` | pedido e resultado da due diligence: `pedirDd(imovel, {obs, anexos, nivel, processo_informado?})`, `cancelarPedido(id)`, `situacaoDd`, `semaforoInfo`. `estadoDoPedido(...)` é a única fonte do que se diz de um pedido em curso (folha, cartão e tela da análise). `pedirDd` grava `disparado_em` (data ISO) em `dd_pedidos/<id>` quando a rodada pôde ser chamada na hora |
| `rotina.js` | rodada automática: `rotinaDisponivel(tipo)`, `dispararRotina(tipo)` (só quando `config/rotina` existe), `fraseDaProximaRodada`, `textoDaAgenda(agenda)` e `previsaoDaRodada(agora, agenda)` (`""` se a agenda não for diária). O horário da rodada diária está em `HORA_DA_RODADA`: mudou o agendamento, mude ali |
| `arquivos.js` | `podeBaixar()`, `baixarArquivo(...)`, `montarCsv`, `eventoIcs({..., diaInteiro?})` ("AAAAMMDD" quando a praça não tem horário) |
| `colecoes.js` | `usarColecao(nome)` e `usarDocumento(nome, id)`: use estes hooks para `dd`, `dd_pedidos` e `relatorios`. Em `dd` e `dd_pedidos`, `usarDocumento` também acha o que foi gravado com o id de um anúncio reunido: para mexer no documento, use `doc.id` |
| `reunidos.js` | anúncios do mesmo imóvel reunidos pela coleta (`outras_fontes[].id`): `comAbsorvidos(porId)`, `catalogoPorImovel`, `documentoDoImovel(lista, id, porId)`, `idNoBanco`. Nada é regravado: o documento antigo continua valendo |
| `vistos.js` | `config/app.vistos`, `[{id, em}]`, os 12 últimos imóveis abertos: `normalizarVistos`, `comVisita`, `vistosParaMostrar` |
| `dados-banco.js` | leitura da coleta a partir do banco privado (`dados/*`): `lerColecaoDeDados(db, {limiteMs})`, `montarColeta(documentos)`, `capaDoImovel(capas, id)`. Usado por `dados.js` |

`js/nucleo/regras.js` (tudo aceita catálogo null ou antigo, sem os campos novos)
- `usarRegras() -> {fase, catalogo}` (hook), `carregarRegras() -> Promise<catalogo | null>`, `prepararRegras(bruto)`.
- O catálogo pronto tem `regras`, `porId`, `porSinal`, `checklist`, `custos`, `glossario`, `porTermo`, `legenda`, `aviso`, `conferidoEm`. Cada regra tem sempre `em_resumo` e `controversia` como texto (`""` quando falta) e `ramos`, `modalidades`, `base_legal`, `jurisprudencia` e `confirmar` como listas.
- Para um imóvel: `checklistDoImovel(catalogo, imovel)`, `baseLegalPara(regra, imovel)`, `basePara(regra, imovel) -> string` (o campo `base` sem os dispositivos que não valem para o tipo de venda), `regrasInformativasPara(catalogo, imovel)` (regras sem sinal), `notaDoRamo(regra, imovel) -> string`, `condicaoDoRamo(regra, imovel) -> string` ("Só vale se o processo correr na ...", quando não se sabe o ramo), `consultasDosAutos(catalogo, imovel)`. O que tem `modalidades` só vale para elas; o que tem `ramos` só vale para leilão judicial, do ramo listado ou de ramo desconhecido. Modalidade ausente ou "outro" não tira nada.
- `textoParaVenda(regra, campo, imovel)`, com `campo` igual a `"em_resumo"`, `"resumo"` (o "O que é"), `"por_que_importa"` ou `"o_que_fazer"` `-> {aqui: string[], outras: [{texto, modalidades}]}`: as partes do texto que valem para o tipo de venda (campos `em_resumo_partes`, `o_que_e_partes`, `por_que_partes` e `o_que_fazer_partes`) e as dos outros. Sem as partes, sem modalidade ou sem nenhuma parte que valha, `aqui` traz o texto inteiro.
- `frasesDe(texto)` e `topicosDe(trechos)`: texto com mais de duas frases vira tópicos (`TextoEmTopicos`, em `ui/Referencias.js`). `referenciaPorId(catalogo, id)` e `baseCurta(ref)`: citação em uma linha.
- `caminhosDoProcesso(catalogo, imovel) -> {consultas, aviso}`: onde procurar um processo cujo número o anúncio não traz (só o tribunal conhecido, os do ramo ou os de todas as Justiças).
- `regrasDosSinais(catalogo, sinais)`, `checklistDaModalidade(catalogo, modalidade)` (não olha o ramo).
- `notaDoCusto(item) -> {nota, confirmar}`: separa a explicação do que falta conferir, também no catálogo antigo.
- `glossario(catalogo) -> termos em ordem alfabética`, `termoDoGlossario(catalogo, id) -> termo | null`, `buscarTermos(lista, texto)`.

## 5. Domínio (funções puras, testadas)

`js/dominio/imovel.js` (`agora`: Date, ms ou ISO)
- `situacao(imovel, agora) -> {praca, quando, lance, desagio, precoHa, status, urgencia}`: calcula tudo de uma vez, prefira esta.
- `proximaPraca`, `lanceVigente`, `desagioPct`, `precoHa`, `statusEfetivo`, `urgencia -> {nivel, dias, status, praca}`: todas `(imovel, agora)`. `nivel`: encerrado, sem_data, hoje, amanha, semana, normal.
- `ehNovo(imovel, vistoAte, {quandoNovo?, agora?, janelaDias?})`, `pracasDe(imovel)`.
- `temConstrucao(imovel) -> true | false | null` (null: o anúncio não diz). É a regra do filtro `com_construcao`, a mesma do coletor.
- `dataDivergente(imovel, agora) -> data_divergente | null`: outro anúncio do mesmo imóvel com data ainda futura, em dia anterior ao da próxima praça. `proximaDataEfetiva(imovel, agora) -> {iso, quando, origem: "praca" | "divergente", praca, divergente} | null`: a mais próxima das duas. Nenhuma olha o status: confira `situacao().status` antes de mostrar. O filtro de prazo e a ordenação por data de `dominio/filtros.js` usam `proximaDataEfetiva`, igual ao `filtros.py` do coletor (os vetores compartilhados cobrem os dois).
- `prazoDe(imovel, situacao, agora) -> {iso, quando, urgencia, divergente}`: a data e a contagem que TODAS as telas mostram (cartão, folha do mapa, página do imóvel, Catálogo, Novidades). Com `divergente`, a tela diz que a data vem de outro anúncio do mesmo imóvel e qual é a deste. A ordenação e os filtros por data (`filtros.js`) seguem pela data do anúncio principal.
- `lanceDivergente(imovel, agora) -> lance_divergente | null`: outro anúncio do mesmo imóvel com lance mínimo menor que o vigente e data ainda não passada. Não leia o campo direto.
- `lerProcesso(texto) -> {valor, problema: "" | "formato" | "digito"}`: número CNJ digitado, com os dígitos verificadores conferidos. `comProcessoInformado(imovel, pedido)`: cópia do imóvel judicial sem processo no anúncio com o que se deduz do número informado no pedido (`processo_informado`, `ramo`, `tribunal`, `ramo_informado: true`). Mostre sempre a origem (`ORIGEM_INFORMADA`, de `formato.js`).
- `ramoDe(imovel) -> "estadual" | "trabalho" | "federal" | null` e `tribunalDe(imovel) -> "TJSP" | "TRT15" | ... | null`: só em leilão judicial; sem os campos do contrato, valem os dígitos do número CNJ. `RAMOS` lista os ramos.
- `trechoDoSinal(imovel, sinal) -> string`: de onde veio o ponto de atenção (`""` quando a coleta não registrou).
- Datas: `paraIso(quando?)`, `deIso(texto) -> ms | null`, `partesIso(texto)`, `instante(agora)`, `diaDeBrasilia(ms)`; `arredondarMeioPar(x)`.
- `lance_min`, `desagio_pct`, `preco_ha` e `proxima_data` do registro são fotografias da coleta: não mostre, calcule.

`js/dominio/filtros.js`
- `filtroPadrao()`, `normalizarFiltro(f)`, `passa(imovel, f, agora)`, `criarPredicado(f, agora)`, `filtrar(lista, f, agora)`, `contar(lista, f, agora)`, `ordenar(lista, criterio, agora)`.
- `filtrosIguais(a, b)`, `filtroEhPadrao(f)`, `contarCriterios(f)`, `descreverFiltro(f, {nomeMunicipio}) -> string[]`, `nomeSugerido(f, {nomeMunicipio})`.
- `CATEGORIAS` (barra de categorias), `categoriaDoFiltro(f) -> id | null`, `CAMPOS_FILTRO`, `OCUPACOES`, `CRITERIOS_ORDENACAO`.

`js/dominio/formato.js` (dado ausente vira `""`: a tela decide o que dizer)
- Valores: `moeda(v, {compacto?})`, `area(ha)`, `areaConstruida(m2)`, `distancia(km)`, `numero(v, casas?)`, `plural(n, singular, plural)`.
- `precoPorArea(valor, areaHa) -> {valor, unidade, preco, rotulo, texto, curto} | null`: por m² abaixo de 1 ha, por hectare nos demais casos ("R$ 160,59 por m²"). Use no lugar de escrever "por hectare" na tela.
- `rotuloNota(nota) -> "Nota 88 de 100"`. `juntarValores(texto)`: não deixa "R$" separado do número na quebra de linha (só para desenhar; não use em texto copiado).
- Pendências: `textoConfirmar(texto)` tira os marcadores "[CONFIRMAR: ...]" e "[VERIFICAR: ...]" e devolve a frase limpa; `separarConfirmar(texto) -> {texto, confirmar: string[]}`. `separarEnderecos(texto) -> [{texto, url}]`: para trocar endereço no meio da frase por um link curto.
- Datas: `dataCurta(iso, {comAno?})`, `dataLonga(iso)`, `dataHoraBreve(iso)` ("30/12 às 8h30", sem zero à esquerda na hora), `dataNumerica(iso)`, `contagem(iso, agora)`.
- Rótulos: `tituloCurto(imovel)`, `rotuloTipo`, `rotuloTipoPlural`, `iconeDoTipo`, `rotuloModalidade(m, {curto?})`, `rotuloStatus`, `rotuloPraca(n)`, `rotuloDoEvento(imovel, praca)` ("2ª praça", "Venda direta", "Licitação", "Leilão": prefira este a `rotuloPraca`), `rotuloDaData(imovel)` ("Data do leilão" ou "Prazo informado no anúncio"), `rotuloRamo(ramo)`, `rotuloTribunal(sigla, {extenso?})` ("TRT-15"), `rotuloSinal(s) -> {rotulo, curto, explicacao}`, `sinaisOrdenados(lista)`, `rotuloOrdenacao(id, {curto?})`, `rotuloEtapa(e)`, `semAcento(texto)`, `maiuscula(texto)`.
- Listas: `TIPOS`, `MODALIDADES`, `SINAIS`, `SINAIS_INFO`, `ORDENACOES`, `ETAPAS`.

`js/dominio/fontes.js`: `nomeDaFonte({id, nome}) -> {nome, origem}`, o nome comum de cada fonte da coleta. Não mostre `meta.fontes[].nome` direto.

`js/dominio/custos.js`: a conta de quanto custa de verdade (itens e percentuais vêm de `regras.json`; nada de alíquota no código).

## 6. Componentes (`js/ui/`)

Propriedades não listadas (`onClick`, `data-teste`, `aria-*`) seguem para o elemento em `Botao`, `BotaoIcone`, `Chip`, `Selo`, `Segmentado`, `Interruptor`, `Marcacao`, `Campo` (no input) e `EstadoVazio`. Classe extra: `classe`.

| Arquivo | Componentes e propriedades |
|---|---|
| `Botao.js` | `Botao {variante: primario, secundario, fantasma, perigo; tamanho: pequeno; largo, icone, href, tipo}`; `BotaoIcone {icone, rotulo, tamanho}` |
| `Chip.js` | `Chip {ativo?: boolean, icone, aoRemover, tracejado}` |
| `Selo.js` | `Selo {tom: neutro, ouro, ouro-suave, vidro, mata, ok, atencao, critico, contorno; icone}` |
| `Campo.js` | `Campo {rotulo, tipo: texto, numero, dinheiro; valor, aoMudar, id, prefixo, sufixo, ajuda, erro, marcador, rotuloOculto}`; `lerNumero(t)`, `lerDinheiro(t)`. É um `<input>` de uma linha. |
| `Segmentado.js` | `Segmentado {rotulo, opcoes: [{valor, rotulo, icone?, soIcone?}], valor, aoMudar, compacto}` |
| `Interruptor.js` | `Interruptor {rotulo, ajuda, ligado, aoMudar}`; `Marcacao {rotulo, ajuda, marcado, aoMudar}` |
| `Folha.js` | `Folha {titulo, aoFechar, acao, rodape, cheia, inerte, idTeste}`; `usarVoltarFechaFolhas` (só a casca usa). Ao fechar, o foco volta para quem abriu; se ele sumiu com o que a folha fez, vai para o seletor que ele indicou em `data-foco-depois` ou para o foco de reserva. O foco de reserva espera um ciclo: quando duas folhas empilhadas fecham juntas ("Renomear" sobre "Mais"), a de baixo devolve antes o foco a quem a abriu |
| `foco.js` | `focoDeReserva(seletor?)` e `focoPerdido()`: para onde o foco do teclado vai quando o controle em uso some (o "Desfazer" de um aviso acionado, o botão que abriu a folha). Ordem: o seletor indicado, a folha aberta, o elemento que a tela marcou com `data-foco-de-volta` (em Explorar, a contagem de resultados) e a área principal |
| `TopoTela.js` | `TopoTela {titulo, voltarPara = "explorar", acoes}`: cabeçalho fixo das telas internas, contém o h1 |
| `CartaoImovel.js` | `CartaoImovel {imovel, agora, novo, salvo, aoAlternarSalvo, ordem, filtroDePreco}` (`filtroDePreco`: há limite de preço no filtro, e o cartão diz "Sem preço informado") |
| `cartao-etiquetas.js` | contas puras do cartão: linha de dados, evento, desconto em duas larguras, `datasDivergentes(prazo, isoDoAnuncio, fonte?) -> {etiqueta, texto} \| null` ("Datas divergentes" e "31 dez em outro anúncio, 1 fev neste. Confira no edital.") e etiquetas. "Com casa" só quando o anúncio fala em casa, sede, residência ou nos cômodos (dormitório, suíte, quartos, cozinha, banheiro); nos demais, "Com construção". No máximo dois alertas à vista e "+N". `textoDoDesconto(desagio) -> {longo, curto} | null` ("70% abaixo da avaliação", "1% acima"): use em toda tela |
| `usarAcompanhar.js` | `usarAcompanhar() -> (imovel) => void`: o coração dos cartões e da lista do mapa |
| `GradeImoveis.js` | `GradeImoveis {imoveis}` (já ligada ao estado); `EsqueletoGrade {quantidade}`; `ErroDosDados {}` |
| `MapaVinheta.js` | `MapaVinheta {ibge, km, pequeno, classe}`: 16:10, desenha ao chegar perto da área visível |
| `Contagem.js` | `Contagem {urgencia}` ou `{imovel, agora}`; `textoDaContagem(u)` |
| `EstadoVazio.js` | `EstadoVazio {icone, titulo, texto, acao: {rotulo, aoAcionar ou href, icone?, variante?}}`, com filhos opcionais |
| `Esqueleto.js` | `Esqueleto {largura, altura, classe}`; `EsqueletoCartao {}` |
| `icones.js` | `Icone {nome, tamanho = 24, rotulo?, classe}`; `NOMES_DE_ICONES` |
| `Aviso.js`, `BarraAbas.js` | `Avisos`, `BarraAbas {rota, contadores: {novidades, catalogo}}`, `ABAS`: só a casca usa. Acionada a ação de um aviso pelo teclado ou pelo leitor de tela, o foco perdido volta, dois quadros depois, para o controle em uso quando o aviso apareceu (`controle`, anotado na criação ou no primeiro foco que a página receber em 400 ms) ou, sem ele, para o último controle da página antes do botão (`anterior`; os botões do próprio aviso não contam); sem nenhum dos dois, para o foco de reserva. Quem criou o aviso pode levar o foco antes para outro lugar. Acionada com o dedo ou com o mouse (`detail` maior que zero), o foco não volta para controle nenhum: devolvê-lo ao campo de cidade reabria as sugestões e o teclado do celular. O número do Catálogo é o de itens do bloco "Precisa de decisão", na cor de alerta. Para avisar, `acoes.avisar(...)` |
| `CampoMunicipios.js` | `CampoMunicipios {lista, quantos: Map, escolhidos, aoMudar, nomeMunicipio}`; `buscarMunicipios(lista, texto, {limite, fora, quantos})` (pura) |
| `CampoTermos.js` | `CampoTermos {rotulo, marcador, termos, aoMudar, idTeste}`: palavras viram chips; `juntarTermos(termos, texto)` (pura) |
| `FolhaFiltros.js`, `FolhaOrdenar.js`, `FolhaSalvarBusca.js` | folhas `"filtros"`, `"ordenar"` e `"salvar-busca"`, declaradas pela tela Explorar (ver seção 10) |
| `Copiar.js` | `copiarComAviso(acoes, texto, confirmacao, titulo?)`: copia ou abre a folha `"copiar"` com o texto selecionado |
| `Referencias.js` | regra do catálogo na tela: `FolhaRegra` (folha `"regra"`), `BlocoRegra {regra, catalogo, origem, imovel, semTitulo}`, `ListaBaseLegal`, `ListaJurisprudencia`, `ListaConfirmar {itens}` (limpa os marcadores), `EtiquetaConfirmar {texto}` (etiqueta "A confirmar" e a frase, para notas de custo e checklist), `Recolhido {titulo, quantos}` (parte que abre no toque), `FaltaConferir {itens}` ("O que falta conferir (N)", recolhido), `SeloGravidade` e `AvisoCatalogo {catalogo, regras}` (data das referências; só diz "conferidas" quando nenhuma das regras à vista tem o selo ou pendência; sem `regras`, vale o catálogo inteiro) |
| `Glossario.js` | `Termo {id, classe}`: palavra no texto que abre a explicação; `FolhaGlossario` (folha `"glossario"`) |
| `Markdown.js` | `Markdown {texto}`: subconjunto de Markdown desenhado como elementos, sem HTML |
| `Imagem.js` | `Imagem {imagem, classe, alt, preguicosa, aoFalhar}`: foto comum em `<img>` ou peça de folha recortada em SVG (classe `imagem-peca`), preenchendo o espaço como `object-fit: cover` |
| `usarCampoAutomatico.js` | hook de campo que se grava sozinho (anotações, lance máximo) |
| `util.js` | `memo(Componente)`, `usarId(prefixo, fixo?)`, `classes(...nomes)` |

Ícones: busca, filtros, coracao, coracao-cheio, mapa, lista, casa-campo, cerca, trator, cavalo, arvore, gleba, martelo, calendario, relogio, alerta, escudo, documento, link-externo, compartilhar, voltar, fechar, mais, check, sino, ajustes, catalogo, novidades, explorar, ordenar, localizacao, regua, cifrao, seta-direita, seta-baixo, seta-esquerda, marcador, rumo, info, atualizar, lixeira, editar, copiar, baixar, menos, enquadrar.

**Regra e glossário.** A ordem de leitura do `BlocoRegra` é: condição do ramo (quando não se sabe a Justiça), gravidade e controvérsia, "Em resumo", "De onde veio", "O que é", "Por que importa" e "O que fazer" (só o que vale para o tipo de venda; o resto em "Em outros tipos de venda (N)", recolhido), nota do ramo e, recolhidas com a contagem, "O que falta conferir", base legal e jurisprudência.

```js
acoes.abrirFolha("regra", { sinal: "ocupado", imovel: imovel.id });   // filtra a base legal e mostra o trecho do anúncio
acoes.abrirFolha("regra", { id: "itbi_registro" });                   // sem imóvel: tudo, sem procedência
acoes.abrirFolha("glossario", { termo: "praca" });                    // já no termo; sem dados, abre a lista
html`Leilão em <${Termo} id="praca">2ª praça<//>`                     // não use dentro de link ou de outro botão
html`${nota} <${EtiquetaConfirmar} texto=${confirmar} />`             // com {nota, confirmar} = notaDoCusto(item)
```

Sem glossário no catálogo, `Termo` é texto simples. Os ids dos termos estão em `glossario` de `data/regras.json`.

`js/lib/preact-htm.js` exporta `h, html, render, Component, createContext, useState, useReducer, useEffect, useLayoutEffect, useRef, useImperativeHandle, useMemo, useCallback, useContext, useErrorBoundary`.

## 7. CSS

Ordem: `tokens.css`, `base.css`, `componentes.css`, `telas.css` (peças comuns), `tela-<nome>.css`. Nos arquivos de tela, todo seletor começa por `.tela-<nome>`. Folhas ficam fora de `.tela`: use para elas um prefixo próprio (`.filtros-...`).

- Superfícies e linhas: `--papel`, `--superficie`, `--superficie-2`, `--linha`, `--linha-forte`, `--vidro`, `--veu`.
- Texto: `--tinta`, `--tinta-2` (apoio). `--tinta-3` não tem contraste para texto: só ícones e enfeites.
- Ação e seleção: `--mata`, `--mata-forte`, `--mata-suave`, `--sobre-mata`. Achados: `--ouro-vivo` (preenchimento, com `--sobre-ouro`), `--ouro-suave` com `--ouro-texto`, `--ouro` (ícones).
- Situação: `--critico`, `--atencao`, `--ok`, cada um com `-suave` (fundo) e `-texto` (texto pequeno).
- Mapa: `--mapa-fundo`, `--mapa-terra`, `--mapa-malha`, `--mapa-destaque`, `--mapa-sede`, `--mapa-sede-aro`, `--mapa-capital`.
- Forma: `--raio-cartao` 20, `--raio-controle` 14, `--raio-pilula`, `--margem` 16, `--sombra-1`, `--sombra-2` (folha), `--sombra-flutuante`.
- Tipografia: `--fonte-titulo`, `--fonte-texto`, `--t-12`, `--t-13`, `--t-15`, `--t-17`, `--t-20`, `--t-24`, `--t-30`. Movimento: `--rapido`, `--medio`, `--curva`; animações `aparecer`, `subir`, `pulo`.

Classes prontas: `.campo-area` (textarea), `.titulo-tela`, `.titulo-secao`, `.texto-apoio`, `.so-leitor`, `.topo-app` (cabeçalho das abas), `.grade` (1, 2 ou 3 colunas), `.chips`, `.faixa`, `.faixa-ouro`, `.esqueleto`, além das classes de cada componente. Pontos de quebra: 560 (2 colunas), 900 (trilho lateral), 1080 (3 colunas), 1280 (trilho com nomes ao lado).

Cores sempre por token: os dois temas saem de graça. `tokens.test.mjs` confere os blocos escuros e o contraste.

## 8. Regras de toda tela

1. **Estados**: trate `dados.fase` carregando (esqueleto), erro (`ErroDosDados`) e lista vazia (`EstadoVazio` com uma saída). Id que não existe: "Imóvel não encontrado", com caminho de volta. Dado ausente aparece como ausente, nunca com valor suposto.
2. **Rotas**: links com `href=${hrefDe(...)}`. Só `#nome` simples. Nunca dê a um elemento um `id` igual a uma rota (`catalogo`, `ajustes`...): o navegador rolaria até ele.
3. **Folhas**: sempre por `acoes.abrirFolha` e pela exportação `folhas`. Trocar de rota fecha todas. Esc, véu e botão voltar já funcionam: cada um fecha só a folha de cima. Cada folha aberta tem uma entrada no histórico, com o mesmo endereço (`ui/Folha.js`); não chame `history` nas telas.
4. **Conteúdo de dados nunca é HTML**: nada de `innerHTML` nem `dangerouslySetInnerHTML` com dados. Links externos só com `atributosLinkExterno(url)`; se vier null, não mostre o link.
5. **Fotos**: não decida na tela o que pode aparecer. Use `imagensExibiveis(imovel)` (de `nucleo/imagens.js`) com o componente `Imagem` e trate `aoFalhar`, voltando para `MapaVinheta`. A lista traz primeiro a capa guardada no artefato (`imovel.capa`, peça de uma folha) e depois as fotos do anúncio: item que não começa por `https://` é relativo a `data/` (`fotos/x.webp`); item `https://` só aparece fora do artefato.
11. **Novidade**: quem decide é `estado.novos` (`ehNovo` com `visto_ate` e `meta.base_em`). O que veio com a primeira coleta nunca leva o selo "Novo".
6. **Não existem no artefato**: `alert`, `confirm`, `prompt`, `window.open`, `window.print`, downloads diretos, fetch para outros endereços. Capacidades por `usar(nome)`, com caminho alternativo quando vier null.
7. **Acessibilidade**: um `h1` por tela, botões e links de verdade, alvo de toque de 44 px, rótulo em botão só com ícone, foco visível.
8. **Rolagem**: só `#principal` e as folhas rolam. Faixa horizontal interna precisa de `overflow-x: auto` próprio e `min-width: 0`.
9. **Texto**: português direto, do ponto de vista de quem usa; sem emojis e sem travessão.
10. **Testes**: dê `data-teste` ao que o teste precisa achar.

## 9. Dados de demonstração e testes

`app/data/` só tem dados fictícios (`meta.exemplo: true`); uma etapa posterior troca os arquivos, então não dependa de ids específicos fora dos testes.

```
node --test "app/tests/unidade/*.test.mjs"      unidade (use o padrão entre aspas, não a pasta)
node app/tests/e2e/jornada.mjs                  uso completo, 390 e 1280 px, dois temas: comece por este
node app/tests/e2e/casca.mjs                    navegação, recarga de versão, dados fora do ar
node app/tests/e2e/fumaca.mjs                   Explorar completo: filtros, busca salva, coração, volta
node app/tests/e2e/folhas.mjs                   mecanismo de folhas e tela com erro
node app/tests/e2e/pecas.mjs                    folha de regra, glossário e avisos, com catálogo fictício
node app/tests/e2e/mapa.mjs [etapa]             mapa: bolhas, gestos, 600 imóveis, folha do município
node app/tests/e2e/mapa-busca.mjs [etapa]       busca no mapa: cidade, regiões, distância, desfazer, foco, toques por engano
node app/tests/e2e/detalhe.mjs                  imóvel, regras, custos, pedido de due diligence
node app/tests/e2e/catalogo.mjs                 agenda, etapas, alertas, checklist, exportação
node app/tests/e2e/novidades-buscas.mjs         novidades, relatório, buscas salvas
node app/tests/e2e/ajustes-dd.mjs               ajustes, cópia dos dados, análise completa
node app/tests/e2e/banco.mjs                    coleta lida do banco: capas em folhas, base inicial, banco fora do ar
node app/tests/servidor.mjs 4173                abre em http://127.0.0.1:4173/
```

- `tests/dados/`: `dd-exemplo.json` e `dd-exemplo-aprofundada.json` (análises de demo-007), `relatorio-exemplo.json`.
- Os testes no navegador deixam as imagens em `app/tests/saida/`.
- Artefato simulado: `/tests/artefato.html?falso=1` (mesma página, com CSP e `window.claude` falso). Parâmetros `db=nulo`, `mudo`, `somente_leitura`, `revogado`, `atraso`, `latencia`, `mcp=nulo`, `tema=dark` e outros estão no alto de `tests/claude-falso.js`.
- `window.__falso`: `violacoes` (usos proibidos do banco, deve ficar vazia), `ler(caminho)`, `definir(caminho, dados)`, `documentos()`, `chamadasMcp`, `modo(nome)`, `simularNovaVersao()`.
- Coleta no banco falso: `abrir({modo: "artefato", antes: semearBanco(documentos)})`, com `documentos` no formato `{"dados/meta": {...}, "dados/imoveis-000": {...}}`. As folhas de capas são servidas em `/_blob/<id>` a partir da pasta da variável `GARIMPO_FOLHAS`. Para ensaiar com a coleta real, aponte `GARIMPO_BANCO` para um arquivo nesse formato (fora do repositório) e use `bancoReal()`.
- Teste novo no navegador: importe `comNavegador` de `tests/e2e/apoio.mjs`. `abrir({modo, tema, tela, hash, parametros, reduzido, antes})` devolve `{pagina, problemas, foto(nome), fechar}`; termine com `assert.deepEqual(problemas, [])`. O relógio dos testes é fixado na manhã de 29/12/2026 e segue andando.
- **Relógio do navegador**: o relógio do Playwright troca o `requestAnimationFrame` por um temporizador, e a ordem entre ele, o desenho e o `ResizeObserver` deixa de ser a de um aparelho de verdade. O que depende dessa ordem (rolagem pedida, mapa parado, foco) é conferido com `abrir({relogio: "navegador"})`: só a data é a dos testes, o resto é do navegador. As etapas `correcoes360`, `correcoes1280` e `enganos` de `mapa-busca.mjs` rodam assim.

## 10. Tela Explorar

`telas/explorar.js` monta, de cima para baixo: nome e atualização, topo fixo (`.explorar-topo`: pílula de busca e categorias), faixa de demonstração, faixa de leilões próximos (`explorar/proximos.js`: acompanhados com data em até 7 dias, com os municípios e o link para o Catálogo), buscas salvas, barra de resultados (contagem, ordenar, lista ou mapa), avisos acima da lista e a grade. `telas/explorar/saidas.js` calcula quais critérios tirar quando a lista fica vazia.

- **Avisos acima da lista** (`explorar/avisos-calculo.js`): quantos anúncios entraram sem o dado filtrado ("1 anúncio sem preço informado entrou na lista."), com "Esconder incompletos" (que passa por `trocarFiltroComDesfazer`: o "Desfazer" sai da tela se outro filtro mudar em seguida), e quantos imóveis ficam até 10% além da distância pedida, com "Ver até 110 km". Na ordem de relevância os incompletos vêm depois, só na apresentação: `dominio/filtros.js` não muda.
- **Usar meu perfil** (`explorar/perfil-filtro.js`): `criteriosDoPerfil(config.perfil)` diz o que o perfil de Ajustes preenche na folha de filtros (preço, distância, área e, para quem prefere casa pronta, com construção). O botão só aparece quando há o que preencher.
- **Mapa**: `visao === "mapa"` carrega `telas/explorar-mapa.js` sob demanda (se não vier, aviso com saída para a lista). Peças em `telas/explorar/`: `mapa-quadro.js` (SVG, bolhas, rótulos, botões), `mapa-gestos.js` (arrastar, pinça, roda, toque na terra), `mapa-calculo.js` (contas puras das bolhas e da vista), `mapa-area.js` (contas puras da malha: contorno de um grupo de municípios, divisas, município sob um ponto, lugar e rótulos das regiões) e `mapa-folha.js` (folha do município). Bolhas próximas se juntam, com anel e "+N"; o nome do município que não cabe embaixo do pino vai para cima ou para o lado, e some só quando cobriria um vizinho; a lista "Por município", abaixo ou ao lado, é o caminho por teclado e leitor de tela. O enquadramento automático nunca deixa bolha debaixo dos botões de zoom (`vistaSemBolhaCoberta`), nem a sede de um município da área da busca (`enquadre.descobertos`). A cidade escolhida que não tem imóvel na busca entra no mapa com uma bolha "0" de outra cor (`mapa-bolha-vazia`) e o nome: só o contorno não diria qual cidade é. Na assinatura dos pontos do quadro ela vai marcada, para o destaque e o enquadramento serem refeitos quando a cidade ganha ou perde imóveis com o conjunto de cidades igual.
  - *Toques que não são um pedido* (`mapa-gestos.js`): o segundo toque depois de tocar em uma bolha de vários municípios é a continuação de um toque duplo (aproxima, não abre cidade); tocar e logo arrastar cancela o toque que esperava; apertar um botão de zoom e soltar sobre o estado não abre folha nem marca região; tocar na terra e, antes de o toque valer, em outra coisa da página (o botão "Regiões") cancela o primeiro, que não marca região nem abre a cidade por cima do painel. A etapa `enganos` confere os quatro.
  - *Dedo que rola a página*: enquanto o enquadramento é o automático (a busca aproximou o mapa, e não a pessoa), o gesto vertical sobre o quadro rola a página (`touch-action: pan-y`), como com o estado inteiro à vista. Pinça, botão de zoom ou arrasto de lado entregam o gesto vertical ao mapa. Enquanto o gesto vertical é da página, `mapa-gestos.js` não trata como arrasto o dedo que desliza para cima ou para baixo: o navegador ainda entrega os primeiros movimentos antes de assumir a rolagem, e eles tirariam o enquadramento automático. A regra vale para tudo que não é mouse, porque a caneta do celular ou do tablet também rola a página. Limite aceito: em mesa digitalizadora de computador, onde a caneta não rola a página, o arrasto só vertical não move o mapa enquanto o enquadramento é o automático (zoom ou arrasto de lado liberam).
- **Busca no mapa** (`explorar/mapa-busca.js`, contas em `explorar/mapa-busca-calculo.js`): a barra acima do quadro tem o campo de cidade com sugestões, o botão "Regiões" e o botão "Distância" (que passa a dizer "Até 150 km" com limite em uso). O painel de cada botão abre entre a barra e o mapa. Ela não tem estado próprio de busca: edita os mesmos campos do filtro (`municipios`, `mesorregioes`, `dist_max_km`), então a lista, as contagens, as buscas salvas e os avisos acompanham. Cidades e regiões se somam; a distância da capital restringe o conjunto, e é medida em linha reta da capital até a sede do município.
  - *Regiões*: com o painel aberto o mapa enquadra o estado inteiro, troca as bolhas pelos rótulos das 15 mesorregiões (`rotulosDasRegioes`) e o toque na terra ou no rótulo marca ou desmarca a região na hora. O trilho de chips do painel faz o mesmo por teclado e mostra a contagem de cada região; a linha de informação (`mapa-regiao-info`, `role="status"`) diz o que foi tocado e as cidades mais conhecidas da região.
  - *Rótulos das regiões*: toda região garante primeiro o número de imóveis (no lugar dela ou em um lugar de reserva); as marcadas trocam o número pelo nome, no lugar que deixa mais vizinhas com o número delas; onde sobra espaço, o número das outras vira nome. Em celular estreito, uma região não marcada pode ficar só com o número ou, apertada entre duas marcadas, sem rótulo: ela continua valendo no toque e no trilho. Com até quatro regiões marcadas, nenhuma fica sem rótulo nos quadros medidos (telas de 320, 360 e 390 px, inclusive com pouca altura útil): quando o nome de uma toma todos os lugares de outra, o arranjo é refeito com a que faltou à frente e, se ainda faltar, com marcadas só com o número: primeiro uma, depois a que faltou junto com cada uma das outras e, por fim, todas (`rotulosDasRegioes`; os testes de unidade varrem os 455 trios em 360 e 390 px, as 1.365 quádruplas no quadro de 360 px e, em quadros mais baixos e mais estreitos, os casos que falhavam e uma amostra das demais). Com cinco marcadas, a medição feita fora da bateria achou uma combinação sem rótulo em 1.001, só no quadro mais apertado (286 por 284 px). Com seis ou mais em tela estreita não há garantia, e a passada que cede nomes nem roda (`MARCADAS_COM_EMERGENCIA`): cada tentativa é um arranjo inteiro, e com muitas marcadas ela triplicava o tempo de cada toque sem dar rótulo a mais nenhuma. O pior caso medido em computador com quatro marcadas ficou perto de 250 ms no quadro de 320 px e abaixo de 80 ms no de 360 px; `opcoes.medida` devolve quantos arranjos foram feitos, e um teste limita esse número.
  - *Nota no pé do mapa* (`notaDaRegiao`): depois de tocar em uma região, diz quanto ela trouxe e o total da busca ("Bauru na busca: 2 imóveis, 3 no total"). Com o painel aberto a barra de resultados fica atrás do topo fixo, e é ali que a pessoa vê o total. Em tela larga o pé do mapa pode ficar abaixo da dobra: a linha de informação do painel diz então o total também ("6 imóveis, 7 no total", ou "6 imóveis na região, 17 no total da busca" quando a região saiu).
  - *Distância*: a régua tem paradas fixas (`PARADAS_KM`) e "qualquer distância" no fim. Arrastar só mostra a prévia (círculo no mapa e contagem); soltar grava no filtro. A prévia é apagada sempre que o limite gravado muda, venha a mudança de onde vier ("Tirar o limite", a folha de filtros): arrastar e voltar ao mesmo valor não gera `change`, e ela ficaria valendo. No celular a linha da contagem reserva duas linhas, para o painel não crescer no meio do arrasto. A contagem diz quantos imóveis entram sem distância conhecida (`textoDaContagem`): eles passam pelo filtro e não têm lugar no mapa. Escolhas que se anulam (cidade ou região toda além do limite, `foraDoLimite`) ganham um aviso com a saída "Tirar o limite de distância" e continuam desenhadas no mapa, em traço interrompido e dentro do enquadramento (`lugaresAlemDoLimite`), para a pessoa ver do que o aviso fala. Esse contorno passa por `emLinhasContinuas` (`explorar/mapa-area.js`), que emenda os trechos soltos de `contornoDe` em voltas inteiras: o tracejado recomeça a cada subcaminho e, com trechos de poucos px (duas regiões na busca em um celular), a linha saía quase toda cheia. Quando o aviso aparece com os painéis fechados, a barra volta inteira para baixo do topo fixo (`mostrarAbaixoDoTopo`). Com um painel aberto o aviso fica dentro dele (`LimiteNoPainel`), nas duas linhas que já existem e com a saída no fim da frase: a altura do painel não muda e os botões não fogem para trás do topo fixo. No celular, com mais de um lugar além do limite, a lista dá lugar à quantidade ("2 lugares da busca"); os nomes seguem para o leitor de tela.
  - *Fora do modo de regiões*, o toque na terra abre a folha do município (`mapa-municipio`), que tem "Buscar só em (cidade)" e "Buscar na região (região)", mesmo sem imóvel ali; quando a busca já é só aquela cidade ou região, o botão passa a tirá-la da busca. As duas trocas usam `trocarFiltroComDesfazer`, e o aviso diz quando o limite de distância saiu junto ("Busca só em Tupã, sem o limite de 100 km", `comLimiteRetirado`). Só o "Desfazer" da última troca fica na tela: qualquer outra mudança do filtro o dispensa (`dispensarDesfazer` em `nucleo/estado.js`). A área da busca fica destacada e o resto do estado esmaecido.
  - *Sem resultado*: com filtro diferente do padrão, o mapa continua na tela (é por ele que se muda o local) e a barra de resultados mantém o seletor de lista ou mapa. As saídas da lista vazia dizem o efeito do toque ("Tirar Bauru: 17 imóveis"): o número é o que a busca passa a ter sem o critério, e não o que o critério tem.
  - *O quadro não sai do lugar*: painéis, chips e avisos mudam de altura acima e abaixo do mapa. `explorar-mapa.js` desliga a ancoragem de rolagem do navegador enquanto o mapa está montado e ele mesmo corrige a rolagem (um `ResizeObserver` na `.tela`). Quando a página encolhe com a rolagem perto do fim, a tela ganha um calço no `padding-bottom` para a rolagem pedida caber; o calço some quando deixa de ser preciso. Fica parado o que está à vista (`ancoraAVista`): o quadro, quando ao menos metade dele aparece; sem ele, a barra da busca. A barra serve de âncora no celular deitado, onde o quadro fica abaixo da dobra enquanto a pessoa toca nos chips das regiões: um chip novo acima da barra não pode tirar os botões de baixo do dedo, e fechar um painel, que fica abaixo do alto da barra, deixa os botões onde estão e traz o mapa para cima (segurar ali o quadro, invisível, empurraria os botões para trás das abas). Com o mapa e a barra fora da vista, um filtro que encolhe a página solta o calço em vez de deixar a tela em branco. A rolagem pedida pelo próprio app (abrir um painel leva os botões para junto do topo fixo) avisa antes e depois por `acompanharRolagemPedida`, de `explorar/rolar.js`, para não ser desfeita como se fosse um deslocamento. Ao mexer nessa parte, rode `mapa-busca.mjs`: ele mede o topo do quadro antes e depois de cada mudança, com o relógio falso e com o do navegador.
  - *Toque duplo no botão de um painel ou em uma bolha*: o painel e a folha do município mudam o que está debaixo do dedo, então os toques são ignorados por 400 ms depois de o painel abrir ou fechar e por 500 ms depois de a folha abrir (`ignorarToquesPorUmInstante`; o teclado não é afetado). Sem isso, o segundo toque em uma bolha de uma cidade só abria o primeiro imóvel da folha. Em teste de navegador, espere 450 ms antes de tocar em um chip do painel e 550 ms antes de tocar em algo da folha da cidade.
  - *Foco*: o que some ao ser acionado devolve o foco a um vizinho (`focarSePerdeu`): "Limpar" pelo teclado leva ao "Desfazer" e, desfeito, de volta ao "Limpar"; com o ponteiro, à contagem de resultados; tirar uma cidade leva à que tomou o lugar; "Tirar o limite", ao botão de distância. O campo de cidade mantém o foco depois de uma escolha quando o ponteiro é fino (mouse) e o solta no celular, para o teclado fechar. Acionado pelo teclado o "Desfazer" de um aviso, o foco volta para o controle em uso quando o aviso apareceu (a linha da cidade, por exemplo, e não o último controle por onde o Tab passou a caminho do aviso), se ele continua na tela; acionado com o dedo, não volta para o campo de cidade (as regras estão em `ui/Aviso.js`). Sem esse controle, e na folha cujo botão sumiu ("Salvar esta busca" dá lugar à busca salva), vale o foco de reserva (`ui/foco.js`): a contagem de resultados, marcada com `data-foco-de-volta`, ou o substituto indicado em `data-foco-depois`. Nada recebe o foco escondido atrás do topo fixo: `usarAlturaDoTopo` mede o topo e todo controle da tela abaixo dele usa essa medida em `scroll-margin-top`.
  - *Campo de cidade*: diz, a partir de três letras, quando a cidade que melhor combina com o texto já está na busca, mesmo havendo outras sugestões ("atib" com Atibaia escolhida mostra o aviso acima de Itatiba); nesse caso nenhuma sugestão vem realçada, e o Enter não põe a vizinha de nome no lugar dela. Se a lista oficial de municípios não carregou, trabalha com os municípios dos imóveis carregados e avisa.
  - *Da lista para o mapa*: o botão flutuante "Buscar no mapa" (`buscar-no-mapa`) aparece na lista com resultados e leva o mapa para junto do topo fixo (`explorar/rolar.js`).
- **Folhas de qualquer tela**: `acoes.abrirFolha("filtros")` edita e aplica o filtro em uso. `acoes.abrirFolha("salvar-busca")` salva o rascunho, se a folha de filtros estiver aberta, ou o filtro em uso.
- **Folha "Buscar e filtrar"**: começa por Cidade e Palavras, sem abrir o teclado sozinha. Palavra digitada e ainda sem "Adicionar" já entra na contagem e vai junto ao mostrar ou salvar. Aberta por "Nova busca", a folha de salvar só cria: não atualiza outra busca nem aceita nome repetido. `explorar/resumo.js` encurta as partes do filtro para a pílula de busca (no resumo, a região vem escrita como região, "Região Campinas", para não se confundir com a cidade de mesmo nome: `descreverFiltro` em `dominio/filtros.js`); `explorar/faixa.js` marca de que lado uma faixa horizontal tem mais itens.
- **Guarda de toque**: por 400 ms depois de a lista mudar (filtro ou ordem), toques em cartões e no mapa são ignorados, porque seriam sobra do gesto anterior; o teclado não é afetado. Em teste de navegador, espere 450 ms antes de tocar num cartão.
- **Editar uma busca salva**: a tela Buscas abre a folha `"filtros"` sem sair do lugar, com o título "Editar: nome da busca" e o botão "Salvar alterações" (`salvar-alteracoes`), que grava na própria busca. O campo "Nome da busca" fica no alto da folha e é gravado junto; nome vazio ou de outra busca é recusado. Ver os imóveis sem salvar leva à pergunta da folha `"buscas-confirmar"`. O fechamento é tratado em `telas/buscas/edicao.js`. Em "Salvar busca", um atalho oferece atualizar a busca ativa. A folha aberta pela tela Buscas edita só o rascunho: salvar uma nova busca ou cancelar não muda o filtro do Explorar, e a confirmação oferece "Ver os imóveis", que aplica a busca.
- **Mudança de lugar durante o toque**: campos que mudam a altura da folha ao perder o foco (sugestões, chips de termos) esperam 300 ms. Sem isso o botão tocado sai do lugar e o toque se perde. Siga o mesmo cuidado em campos novos.
- **Rolagem**: mudar filtro ou ordem com a lista rolada leva ao começo dos resultados. Filtro trocado em outra tela faz Explorar abrir do começo.

## 11. Telas Imóvel, Análise e Catálogo

- **Imóvel** (`telas/detalhe/`): `Painel.js` ("Meu acompanhamento", abaixo do título no celular e na coluna direita em tela larga), `OutraData.js` (avisos de datas divergentes e de lance mínimo menor em outro anúncio), `fontes-calculo.js` ("Também anunciado em", agrupado por data, valor e site; os anúncios sem data nem valor ficam em uma linha recolhida no fim), `regras-do-ramo.js` (reparte as regras gerais entre o quadro da Justiça do leilão e a lista recolhida, sem repetir), `Termos.js` (rótulos com glossário), `usarEstadoDoPedido.js` (estado do pedido de due diligence com o relógio e a agenda), `usarLembrete.js` (arquivo de calendário) e `usarMidia.js`. O prazo da análise antes do pedido vem só de `textoDoPrazo` (`dd-calculo.js`), conforme o nível e a disponibilidade da atualização; o campo opcional `construcao_trecho` aparece como citação em "Casa ou construção". Venda direta não tem praça em nenhuma tela, e com uma única data de número 1 as telas não dizem "1ª praça": esse número é do coletor, não do anúncio. Em leilão judicial sem processo no anúncio, a folha do pedido de análise pergunta o número (`processo_informado`), e as telas dizem que ele foi informado pela pessoa.
- **Conferência na página do leiloeiro** (campo opcional `oficial` do registro, conferido por `normalizarOficial`, em `dominio/imovel.js`; bloco malformado vira `null` e o registro continua valendo): `detalhe/Oficial.js` desenha o quadro "No site do leiloeiro" dentro da seção do leilão, logo depois das datas, com as frases de `conferenciaOficial` (`detalhe/oficial-calculo.js`): conferido, dado corrigido (o que a base de terceiros informava e o que a página mostra; na tela a base de terceiros é "o anúncio coletado", e a correção de situação diz a de antes e a de agora), conferência simples em site sem leitor, página não lida (cada motivo com a sua frase) e conferência com mais de 48 horas. O nome do site segue uma regra só, `paginaEDoLeiloeiro` (`detalhe/calculos.js`): "site do leiloeiro" quando o anúncio traz o nome do leiloeiro ou a modalidade é leilão judicial ou extrajudicial; nos demais (venda direta, licitação sem leiloeiro), "site de origem". O botão "Ver no site...", o título do quadro e o aviso do que falta usam essa mesma regra, para a tela não dar dois nomes ao mesmo site. Os nomes que o site dá às datas (`oficial.rotulos`) entram na lista das praças por `rotulosDoSite` (`detalhe/calculos.js`), só quando há um para cada praça. Registro sem `oficial` não mostra nada. O aviso do que falta no anúncio (`FaltamNoAnuncio`, em `detalhe/Fatos.js`) segue a mesma regra por `ondeProcurarOQueFalta` (na venda direta, "no site de quem vende"). Em Ajustes, `fraseDasPaginasOficiais` (`ajustes/fontes.js`) resume `meta.oficial` em uma linha, abaixo das fontes, e diz em que sites a leitura parou no meio (`interrompidos`).
- **Pendência jurídica**: na tela, frase limpa com `EtiquetaConfirmar`; no memorando exportado ou copiado, "[CONFIRMAR: frase]".
- **Catálogo** (`telas/catalogo/`): `pendencias.js` (contas puras: o que falta decidir e frases, inclusive a da etapa, `textoDaEtapa`; reexporta `prazoDe`, do domínio) e `pecas.js` (etiquetas de alerta e linha de pendências, também usadas em Novidades, classes `.acomp-*` em `telas.css`). O bloco "Precisa de decisão" reúne os acompanhados com data em até 7 dias, separa "Falta você fazer" de "Riscos" (`partesDaDecisao`) e, na Agenda, quem está à vista nele não se repete nos grupos (`semOsDoBloco`, em `agenda.js`): o grupo conta todos e diz quantos estão acima; o número da aba usa a mesma conta (`precisamDeDecisao`), e a casca só a faz quando `temPrazoCurto` diz que há leilão perto. `Vistos.js`: até 8 imóveis abertos por último que não são acompanhados.
- **Ajustes**: atalhos no alto para as seis seções; duas colunas a partir de 1100 px.
- `itensDoChecklist(regras, imovel, analise)` recebe o imóvel (ou `item.referencia`), não a modalidade: a lista depende do ramo e do tribunal.
- O CSV do Catálogo traz as colunas "Pontos de atenção", "Data em outro anúncio" e "Lance em outro anúncio".

## 12. Folhas registradas

| Registrada em | Nomes |
|---|---|
| `main.js` (gerais) | `glossario` (`{termo?}`) |
| `explorar.js` | `filtros`, `ordenar`, `salvar-busca`, `mapa-municipio`, `explorar-termos` (termos do cartão, com saída para o glossário completo; usa o mesmo `data-teste` do glossário) |
| `detalhe.js` | `regra` (`{id}` ou `{sinal}`, mais `imovel?` (id ou registro) e `origem?` (texto)), `etapa`, `pedir-dd`, `copiar` (`{titulo, texto}`); todas podem ser abertas por outras telas |
| `catalogo.js` | `catalogo-item` (`{id, foco?}`), `catalogo-remover`, `catalogo-exportar` |
| `novidades.js` | `novidades-novos`, `novidades-relatorio` |
| `buscas.js` | `buscas-mais`, `buscas-renomear`, `buscas-excluir`, `buscas-confirmar` |
| `ajustes.js` | `ajustes-restaurar` |
| `dd.js` | `dd-cancelar` |

Com uma folha aberta os avisos ficam acima dela, quando ela é baixa, ou logo abaixo do cabeçalho, quando é alta (no canto, em tela larga), sem cobrir as opções nem o rodapé. A folha de cima mede o lugar e o publica em `--aviso-base` e `--aviso-topo`; na folha alta, o conteúdo ganha espaço no começo enquanto há aviso.
