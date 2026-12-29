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
| `dados` | `{fase: "carregando" ou "ok" ou "erro", imoveis, porId: Map, meta, mudancas, origem, descartados, erro}`. `pracas`, `sinais`, `fotos`, `docs`, `outras_fontes` e `nota_fatores` são sempre listas; os demais campos podem faltar. |
| `resultados` | imóveis já filtrados por `filtro` e ordenados por `ordenacao` |
| `filtro`, `buscaAtivaId`, `ordenacao`, `visao` | filtro em uso, id da busca salva aplicada (ou null), critério, `"lista"` ou `"mapa"` |
| `rascunho` | filtro em edição na folha chamada `"filtros"` (null com ela fechada) |
| `catalogo` | `Map` de id do imóvel para o documento |
| `buscas`, `config` | lista de buscas salvas; `{tema, ordenacao, visto_ate, fonte_remota, ...}` |
| `novos` | `Set` de ids novos desde `config.visto_ate` (sem ele, últimos 7 dias) |
| `municipios`, `nomeMunicipio(ibge)` | `{lista, porIbge, ...}` ou null enquanto carrega; nome ou undefined |
| `banco` | `{modo, pronto, somenteLeitura, desatualizado, volatil}` |
| `folhas`, `avisos`, `campos` | pilha de folhas, avisos na tela, valores guardados por `guardarCampo` |
| `agora` | relógio em ms, muda a cada minuto. Passe-o às funções de domínio em vez de usar `Date.now()` ao desenhar. |

`acoes` (referência estável; pode ir em dependências de hooks):

| Ação | Efeito |
|---|---|
| `alternarCatalogo(imovel) -> boolean` | coração: põe com etapa `interesse` ou tira, com "Desfazer" |
| `atualizarCatalogo(id, parcial)`, `removerDoCatalogo(id)` | muda etapa, notas, lance_max, checklist (mescla só o primeiro nível) |
| `definirFiltro(filtro, buscaAtivaId?)`, `limparFiltro()`, `definirTipos(tipos)` | filtro em uso |
| `definirOrdenacao(id)`, `definirVisao("lista" ou "mapa")` | ordenação (vai para a config) e modo de exibição |
| `abrirFolha(nome, dados?)`, `fecharFolha(nome?)`, `fecharFolhas()` | `dados` precisa ser serializável em JSON |
| `editarRascunho(parcial)`, `limparRascunho()`, `aplicarRascunho()` | folha `"filtros"`: ela nasce com cópia do filtro em uso; aplicar fecha a folha |
| `salvarBusca({nome, notificar, filtro})`, `atualizarBusca(id, parcial)`, `removerBusca(id)`, `aplicarBusca(id)` | mesmo nome atualiza a busca existente; aplicar a que já está ativa volta ao padrão |
| `configurar(parcial)`, `marcarVisto()` | configuração; zera os selos "Novo" |
| `avisar(texto, {tom?, acao?: {rotulo, aoAcionar}})`, `dispensarAviso(id)` | aviso curto na base |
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

Regras: grave só em resposta a uma ação da pessoa (nunca ao desenhar, em relógio, ao carregar ou dentro de `assinar`). Lista vazia com `sincronizada: false` não prova que não há nada: mostre "carregando". Fila, espera entre escritas e somente leitura já são tratadas aqui.

## 4. Demais módulos do núcleo

`js/nucleo/plataforma.js`
- `ambiente() -> "artefato" | "android" | "web"`; `usar(nome, {limiteMs = 8000}) -> Promise<capacidade | null>`.
- `urlDoApp(caminho)`: use para todo arquivo próprio. `urlSegura(url) -> string | null` (só https).
- `atributosLinkExterno(url) -> {href, target, rel} | null`; `copiarTexto(texto) -> Promise<boolean>` (só em clique; nas telas prefira `copiarComAviso`, de `ui/Copiar.js`).
- `podeCarregarImagensRemotas()`, `fotoValida(entrada) -> string | null`, `urlDaFoto(entrada) -> string | null`, `fotosExibiveis(imovel) -> string[]`.
- `aplicarTema("auto" | "claro" | "escuro")`, `ponteAndroid.disponivel()`, `ponteAndroid.salvarEstado(objeto)`, `ponteAndroid.salvaArquivos()`, `ponteAndroid.salvarArquivo(nome, conteudo, tipo)`.

`js/nucleo/rotas.js`
- `navegar(destino, {substituir?})`, `voltar(padrao = "explorar")`, `hrefDe(nome, id?) -> "#nome-id"`, `usarRota() -> {nome, id, hash}`, `rotaAtual()`, `interpretar(hash)`, `assinarRota(fn)`, `aoSairDaRota(fn)`, `abaDeOrigem()`, `rolagem`, `rolagemAoEntrar()`, `ROTAS_SIMPLES`, `ROTAS_COM_ID`.
- A rolagem é guardada e devolvida pela casca: as telas não cuidam disso.

`js/nucleo/dados.js`: `carregarDados({fonteRemota?})`, `normalizarImovel(bruto)`, `dadosVazios()`. As telas usam `usarEstado().dados`.
- No artefato a coleta vem do banco privado (coleção `dados`, lida por `dados-banco.js`): `dados.origem.tipo` é `"banco"` e cada imóvel pode ter `capa`, uma peça de uma folha de capas servida em `/_blob/<id>`. Banco sem resposta ou coleta pela metade vira `dados.fase === "erro"` (com "Tentar de novo"); os arquivos de demonstração de `data/` só entram, com aviso, quando o banco responde e ainda não tem coleta.
- Fora do artefato: fonte remota opcional (Ajustes) e, por fim, os arquivos de `data/`.

`js/nucleo/imagens.js`: `imagensExibiveis(imovel) -> [{chave, url, peca}]` (a capa do banco primeiro, depois as fotos que o ambiente deixa carregar), `pecaValida(capa)`, `recorteDaPeca(peca)`. Desenhe sempre com `ui/Imagem.js`.

`js/nucleo/mapa.js`: `carregarMapa() -> Promise<mapa | null>`, `mapaCarregado()`, `recorte(mapa, ibge, {proporcao?, largura?})`, `estadoInteiro(mapa) -> {caixa, formas}`, `prepararMapa(bruto)`, `caixaDoCaminho(d)`, `RECORTE_LARGURA`, `RECORTE_PROPORCAO`, `carregarMunicipios()`, `prepararMunicipios(lista)`. O `mapa` pronto tem `formas` (`{i, x, y, d, caixa}`), `porIbge`, `capital` e `kmPorUnidade`. Falha não fica guardada: a chamada seguinte tenta de novo.

Outros módulos do núcleo (a assinatura completa está no alto de cada arquivo):

| Arquivo | Para quê |
|---|---|
| `regras.js` | catálogo jurídico de `data/regras.json`: `usarRegras() -> {fase, catalogo}`, `carregarRegras()`, `regrasDosSinais`, `checklistDaModalidade`. Texto jurídico só sai daqui ou do documento da análise |
| `dd.js` | pedido e resultado da due diligence: `pedirDd(imovel, opcoes)`, `cancelarPedido(id)`, `situacaoDd`, `semaforoInfo` |
| `rotina.js` | rodada automática: `rotinaDisponivel(tipo)`, `dispararRotina(tipo)` (só quando `config/rotina` existe), `fraseDaProximaRodada` |
| `arquivos.js` | `podeBaixar()`, `baixarArquivo(...)`, `montarCsv`, `eventoIcs({..., diaInteiro?})` ("AAAAMMDD" quando a praça não tem horário) |
| `colecoes.js` | `usarColecao(nome)` e `usarDocumento(nome, id)`: use estes hooks para `dd`, `dd_pedidos` e `relatorios` |
| `dados-banco.js` | leitura da coleta a partir do banco privado (`dados/*`): `lerColecaoDeDados(db, {limiteMs})`, `montarColeta(documentos)`, `capaDoImovel(capas, id)`. Usado por `dados.js` |

## 5. Domínio (funções puras, testadas)

`js/dominio/imovel.js` (`agora`: Date, ms ou ISO)
- `situacao(imovel, agora) -> {praca, quando, lance, desagio, precoHa, status, urgencia}`: calcula tudo de uma vez, prefira esta.
- `proximaPraca`, `lanceVigente`, `desagioPct`, `precoHa`, `statusEfetivo`, `urgencia -> {nivel, dias, status, praca}`: todas `(imovel, agora)`. `nivel`: encerrado, sem_data, hoje, amanha, semana, normal.
- `ehNovo(imovel, vistoAte, {quandoNovo?, agora?, janelaDias?})`, `pracasDe(imovel)`.
- Datas: `paraIso(quando?)`, `deIso(texto) -> ms | null`, `partesIso(texto)`, `instante(agora)`, `diaDeBrasilia(ms)`; `arredondarMeioPar(x)`.
- `lance_min`, `desagio_pct`, `preco_ha` e `proxima_data` do registro são fotografias da coleta: não mostre, calcule.

`js/dominio/filtros.js`
- `filtroPadrao()`, `normalizarFiltro(f)`, `passa(imovel, f, agora)`, `criarPredicado(f, agora)`, `filtrar(lista, f, agora)`, `contar(lista, f, agora)`, `ordenar(lista, criterio, agora)`.
- `filtrosIguais(a, b)`, `filtroEhPadrao(f)`, `contarCriterios(f)`, `descreverFiltro(f, {nomeMunicipio}) -> string[]`, `nomeSugerido(f, {nomeMunicipio})`.
- `CATEGORIAS` (barra de categorias), `categoriaDoFiltro(f) -> id | null`, `CAMPOS_FILTRO`, `OCUPACOES`, `CRITERIOS_ORDENACAO`.

`js/dominio/formato.js` (dado ausente vira `""`: a tela decide o que dizer)
- Valores: `moeda(v, {compacto?})`, `area(ha)`, `areaConstruida(m2)`, `percentualDesagio(d)`, `distancia(km)`, `numero(v, casas?)`, `plural(n, singular, plural)`.
- Datas: `dataCurta(iso, {comAno?})`, `dataLonga(iso)`, `dataHoraBreve(iso)`, `dataNumerica(iso)`, `contagem(iso, agora)`.
- Rótulos: `tituloCurto(imovel)`, `rotuloTipo`, `rotuloTipoPlural`, `iconeDoTipo`, `rotuloModalidade(m, {curto?})`, `rotuloStatus`, `rotuloPraca(n)`, `rotuloSinal(s) -> {rotulo, curto, explicacao}`, `sinaisOrdenados(lista)`, `rotuloOrdenacao(id, {curto?})`, `rotuloEtapa(e)`, `semAcento(texto)`, `maiuscula(texto)`.
- Listas: `TIPOS`, `MODALIDADES`, `SINAIS`, `SINAIS_INFO`, `ORDENACOES`, `ETAPAS`.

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
| `Folha.js` | `Folha {titulo, aoFechar, acao, rodape, cheia, inerte, idTeste}`; `usarVoltarFechaFolhas` (só a casca usa) |
| `TopoTela.js` | `TopoTela {titulo, voltarPara = "explorar", acoes}`: cabeçalho fixo das telas internas, contém o h1 |
| `CartaoImovel.js` | `CartaoImovel {imovel, agora, novo, salvo, aoAlternarSalvo, ordem}` |
| `GradeImoveis.js` | `GradeImoveis {imoveis}` (já ligada ao estado); `EsqueletoGrade {quantidade}`; `ErroDosDados {}` |
| `MapaVinheta.js` | `MapaVinheta {ibge, km, pequeno, classe}`: 16:10, desenha ao chegar perto da área visível |
| `Contagem.js` | `Contagem {urgencia}` ou `{imovel, agora}`; `textoDaContagem(u)` |
| `EstadoVazio.js` | `EstadoVazio {icone, titulo, texto, acao: {rotulo, aoAcionar ou href, icone?, variante?}}`, com filhos opcionais |
| `Esqueleto.js` | `Esqueleto {largura, altura, classe}`; `EsqueletoCartao {}` |
| `icones.js` | `Icone {nome, tamanho = 24, rotulo?, classe}`; `NOMES_DE_ICONES` |
| `Aviso.js`, `BarraAbas.js` | `Avisos`, `BarraAbas`, `ABAS`: só a casca usa. Para avisar, `acoes.avisar(...)` |
| `CampoMunicipios.js` | `CampoMunicipios {lista, quantos: Map, escolhidos, aoMudar, nomeMunicipio}`; `buscarMunicipios(lista, texto, {limite, fora, quantos})` (pura) |
| `CampoTermos.js` | `CampoTermos {rotulo, marcador, termos, aoMudar, idTeste}`: palavras viram chips; `juntarTermos(termos, texto)` (pura) |
| `FolhaFiltros.js`, `FolhaOrdenar.js`, `FolhaSalvarBusca.js` | folhas `"filtros"`, `"ordenar"` e `"salvar-busca"`, declaradas pela tela Explorar (ver seção 10) |
| `Copiar.js` | `copiarComAviso(acoes, texto, confirmacao, titulo?)`: copia ou abre a folha `"copiar"` com o texto selecionado |
| `Referencias.js` | regra do catálogo na tela: `FolhaRegra` (folha `"regra"`), `BlocoRegra`, `ListaBaseLegal`, `ListaJurisprudencia`, `ListaConfirmar` (o que está entre colchetes, em destaque), `SeloGravidade` e `AvisoCatalogo` (data da conferência) |
| `Markdown.js` | `Markdown {texto}`: subconjunto de Markdown desenhado como elementos, sem HTML |
| `Imagem.js` | `Imagem {imagem, classe, alt, preguicosa, aoFalhar}`: foto comum em `<img>` ou peça de folha recortada em SVG (classe `imagem-peca`), preenchendo o espaço como `object-fit: cover` |
| `usarCampoAutomatico.js` | hook de campo que se grava sozinho (anotações, lance máximo) |
| `util.js` | `memo(Componente)`, `usarId(prefixo, fixo?)`, `classes(...nomes)` |

Ícones: busca, filtros, coracao, coracao-cheio, mapa, lista, casa-campo, cerca, trator, cavalo, arvore, gleba, martelo, calendario, relogio, alerta, escudo, documento, link-externo, compartilhar, voltar, fechar, mais, check, sino, ajustes, catalogo, novidades, explorar, ordenar, localizacao, regua, cifrao, seta-direita, seta-baixo, seta-esquerda, marcador, rumo, info, atualizar, lixeira, editar, copiar, baixar, menos, enquadrar.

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
3. **Folhas**: sempre por `acoes.abrirFolha` e pela exportação `folhas`. Trocar de rota fecha todas. Esc, véu e botão voltar já funcionam.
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
node app/tests/e2e/mapa.mjs [etapa]             mapa: bolhas, gestos, 600 imóveis, folha do município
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

## 10. Tela Explorar

`telas/explorar.js` monta, de cima para baixo: nome e atualização, topo fixo (`.explorar-topo`: pílula de busca e categorias), faixa de demonstração, buscas salvas, barra de resultados (contagem, ordenar, lista ou mapa) e a grade. `telas/explorar/saidas.js` calcula quais critérios tirar quando a lista fica vazia.

- **Mapa**: `visao === "mapa"` carrega `telas/explorar-mapa.js` sob demanda (se não vier, aviso com saída para a lista). Peças em `telas/explorar/`: `mapa-quadro.js` (SVG, bolhas, botões), `mapa-gestos.js` (arrastar, pinça, roda), `mapa-calculo.js` (contas puras) e `mapa-folha.js` (folha do município). Bolhas próximas se juntam, com anel e "+N"; a lista "Por município", abaixo ou ao lado, é o caminho por teclado e leitor de tela.
- **Folhas de qualquer tela**: `acoes.abrirFolha("filtros")` edita e aplica o filtro em uso. `acoes.abrirFolha("salvar-busca")` salva o rascunho, se a folha de filtros estiver aberta, ou o filtro em uso.
- **Editar uma busca salva**: a tela Buscas abre a folha `"filtros"` sem sair do lugar e trata o fechamento em `telas/buscas/edicao.js`. Em "Salvar busca", um atalho oferece atualizar a busca ativa.
- **Mudança de lugar durante o toque**: campos que mudam a altura da folha ao perder o foco (sugestões, chips de termos) esperam 300 ms. Sem isso o botão tocado sai do lugar e o toque se perde. Siga o mesmo cuidado em campos novos.
- **Rolagem**: mudar filtro ou ordem com a lista rolada leva ao começo dos resultados. Filtro trocado em outra tela faz Explorar abrir do começo.

## 11. Folhas registradas

| Registrada em | Nomes |
|---|---|
| `explorar.js` | `filtros`, `ordenar`, `salvar-busca`, `mapa-municipio` |
| `detalhe.js` | `regra` (`{id}` ou `{sinal}`), `etapa`, `pedir-dd`, `copiar` (`{titulo, texto}`); todas podem ser abertas por outras telas |
| `catalogo.js` | `catalogo-item` (`{id, foco?}`), `catalogo-remover`, `catalogo-exportar` |
| `novidades.js` | `novidades-novos`, `novidades-relatorio` |
| `buscas.js` | `buscas-mais`, `buscas-renomear`, `buscas-excluir`, `buscas-confirmar` |
| `ajustes.js` | `ajustes-restaurar` |
| `dd.js` | `dd-cancelar` |

Com uma folha aberta os avisos sobem para o alto (ou vão para o canto em tela larga), para não cobrir os botões dela.
