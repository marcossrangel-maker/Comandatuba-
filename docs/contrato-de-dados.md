# Contrato de dados do Garimpo Rural

Este arquivo define o que o coletor publica, o que o app guarda e as regras de filtro
compartilhadas entre Python e JavaScript. A fonte de verdade dos campos do imóvel é
`collector/garimpo/modelo.py`.

## 1. Arquivos publicados pelo coletor (`data/`)

| Arquivo | Conteúdo |
|---|---|
| `imoveis.json` | Array JSON, um imóvel por linha (campos de `Imovel.para_dict()`), só imóveis rurais em SP. Campos vazios são omitidos. |
| `meta.json` | `{"versao_esquema":1,"gerado_em":ISO,"base_em":ISO,"total":n,"abertos":n,"contagem":{"lidos","unicos","fora","anteriores"},"fontes":[SaudeFonte...],"exemplo":bool}`. `exemplo: true` indica dados fictícios de demonstração. `base_em` é o momento da primeira coleta: o que ela trouxe é a base inicial, não novidade. `contagem` explica os totais (abaixo). Quando a coleta conferiu as páginas dos leiloeiros, traz também `oficial` (seção 1.2). |
| `mudancas.json` | Array de `Mudanca` dos últimos 120 dias, mais recente primeiro. |
| `feed.json` | Resumo compacto para o widget (ver seção 4). |
| `manifesto.json` | Só na publicação: `{"gerado_em":ISO,"arquivos":{"data/...":sha256}}` dos arquivos de `data/`, para publicar apenas o que mudou. |

Regras gerais:
- `id` só tem `[a-z0-9-]` e é estável entre coletas.
- Datas e horas em ISO 8601 com `-03:00`. Datas simples em `AAAA-MM-DD`.
- `pracas` é a verdade sobre datas e lances. `proxima_data`, `lance_min`, `desagio_pct` e
  `preco_ha` são fotografias do momento da coleta; app e widget recalculam com o relógio atual.
- Imóvel cuja fonte falhou em uma coleta não é marcado como removido.
- Um registro é uma venda de um bem. Os outros anúncios da mesma venda ficam em `outras_fontes`:
  `[{"fonte", "url", "id"?, "lance_min"?, "proxima_data"?, "processo"?}]`. `id` existe quando o
  anúncio foi coletado como registro próprio e fundido; `lance_min`, `proxima_data` e `processo`
  são os que aquele anúncio mostra e podem divergir do registro principal (confira no site antes de
  decidir).
- O mesmo imóvel oferecido em dois processos no mesmo dia é um registro só: juntam-se os anúncios com
  a mesma matrícula, no mesmo cartório ou no mesmo município, com áreas que diferem até 0,5%, leilão
  no mesmo dia e a mesma situação, ainda que o processo, o preço ou o site sejam outros. Ficam
  separados quando falta a matrícula, a área ou a data, quando falam de partes ideais diferentes (ou
  iguais, com textos que podem ser de donos diferentes), de porções diferentes da mesma matrícula
  ("gleba A" e "gleba B") ou quando uma avaliação é menor que 60% da outra. As demais regras estão no
  início de `collector/garimpo/deduplicar.py`.
- O registro que já era o principal na base continua sendo, com o mesmo `id`. O `id` do anúncio
  reunido a ele deixa de ser um registro e passa a existir só em `outras_fontes[].id`: quem guarda
  um `id` (catálogo, pedido de análise, link) e não o acha entre os registros deve procurá-lo ali. O
  app (`app/js/nucleo/reunidos.js`), o relatório, a rotina e o comando `dd` já fazem isso, sem regravar
  o documento antigo. Reunir ou separar anúncios já conhecidos não gera
  mudança "saiu do site" nem "novo".
- Anúncios reunidos com municípios diferentes: vale o que os textos ligam à localização do imóvel
  ("situado em", "localizado em", "no município de"), nunca a cidade do cartório. Sem isso, ou se
  os textos se contradizem, fica o município do registro principal.
- `relacionados` (lista de ids, omitida quando vazia) aponta outros registros da mesma matrícula
  no mesmo município que ficaram separados: outro leilão do mesmo imóvel, outra fração ou um
  anúncio repetido com valores diferentes.
- Novidade: é novo o que surgiu depois de `meta.base_em` e depois da última visita
  (`config/app.visto_ate`). A primeira coleta nunca é novidade.

### Por que os totais diferem (`meta.contagem`)

| Campo | Significado |
|---|---|
| `lidos` | Soma de `fontes[].itens`: anúncios rurais lidos nas fontes nesta coleta (`fontes[].brutos` conta tudo o que cada fonte devolveu, antes de descartar o que não é rural em SP). |
| `unicos` | Imóveis depois de juntar os anúncios repetidos desta coleta. |
| `fora` | Imóveis desta coleta que não entraram na base (encerrados antigos, sem registro anterior). |
| `anteriores` | Imóveis da base que não vieram nesta coleta (mantidos de coletas anteriores). |

`total = unicos - fora + anteriores`; `abertos` é quantos do `total` ainda podem ser disputados. Com
`fora` e `anteriores` iguais a zero, a tela escreve: "218 lidos nas fontes, 173 depois de juntar
repetidos, 172 abertos". `meta.json` sem `contagem` é de coleta anterior a ela: a tela não adivinha.

Onde os dados ficam:
- A pasta `data/` da raiz do repositório guarda o resultado real das coletas e está fora do git
  (`.gitignore`): anúncios e fotos são conteúdo de terceiros e o repositório é público.
- O estado durável dos dados reais é o banco do artefato privado do app, coleção `dados`
  (gravada por `tools/plano_banco.py`, lida por `app/js/nucleo/dados-banco.js`). Os anúncios
  nunca vão como arquivos da página:

  | Documento | Conteúdo |
  |---|---|
  | `dados/meta` | `{"versao", "partes", "total", "gravado_em", "meta"}`. `meta` é o `meta.json` da coleta. É gravado por último: o app só troca de coleta quando ele chega com todas as partes da mesma `versao`. |
  | `dados/imoveis-NNN` | `{"versao", "parte", "partes", "imoveis": [...]}`, em partes de até 180 KB. |
  | `dados/mudancas` | `{"versao", "mudancas": [...]}`, as 600 mais recentes. |
  | `dados/feed` | `{"versao", "feed"}` (seção 4). |
  | `dados/capas` | `{"folhas": {id: {"asset", "colunas", "linhas", "largura", "altura", "total"}}, "capas": {imovelId: [folha, posição]}}`. |
  | `dados/widget` | `{"versao", "widget"}`: o resumo que a tarefa do widget copia para o `data.json` dele (`tools/dados_widget.py`). |

- Capas: o coletor guarda uma miniatura por anúncio em `data/fotos/<id>.webp`. Para o app, elas são
  reunidas em folhas (mosaicos de 8 colunas, peças de 336 x 224, até 40 por folha), enviadas como
  arquivos do artefato e servidas em `/_blob/<asset>`. Cada imóvel aponta para uma peça de uma folha.
  No banco, os itens de `fotos` que não começam com `https://` são ignorados pelo app.
- `app/data/` no repositório contém apenas dados fictícios de demonstração (`"exemplo": true`). No
  artefato eles só aparecem, com aviso, enquanto o banco não tem coleta. Se o banco não responde, o
  app mostra erro com "tentar de novo": dado fictício nunca toma o lugar do dado real.
- Fora do artefato (desenvolvimento e testes), o app lê `data/*` como arquivos. No campo `fotos`, um
  item que não começa com `https://` é um caminho relativo à pasta `data/` (por exemplo
  `fotos/ld-ab12cd.webp`). Imagens de outros endereços não carregam dentro do artefato.

## 1.1. Campos apurados do anúncio

Todos são opcionais: ausente ou `null` quer dizer "não informado". O coletor os calcula em
`collector/garimpo/enriquecer.py` e recalcula ramo, tribunal, data e lance divergentes sempre que
junta anúncios.

| Campo | Tipo | Regra |
|---|---|---|
| `tem_construcao` | `true`, `false` ou `null` | `true`: o anúncio menciona casa, sede, residência, galpão, barracão, edificação, construção e semelhantes, ou `area_construida_m2 > 0`. `false`: só quando o anúncio nega de forma expressa ("sem benfeitorias", "s/ benfeitorias", "terra nua", "sem construção"). `null` nos demais casos. "Benfeitorias", sozinha, não afirma construção (pode ser cerca ou pasto). Não contam: finalidade ou possibilidade ("ideal para construir"), proibição, nome de lugar e sede de terceiro. A menção positiva vale sobre a negação. É o mesmo teste do fator `benfeitorias` da nota. |
| `construcao_trecho` | texto de até 200 caracteres ou `null` | Só com `tem_construcao: true` afirmado pelo texto: a primeira frase do título ou da descrição que o teste acima aceita, com reticências quando cortada (mesmo recorte de `sinais_trechos`). Fica ausente quando a construção só é conhecida pela área construída ou quando nenhuma frase a afirma ("benfeitorias", sozinha, não gera trecho). Em registro antigo, com a descrição já cortada, o trecho guardado é mantido; na reunião de anúncios, vale o do principal e, sem ele, o do outro. O app mostra no bloco "Casa ou construção". |
| `area_construida_m2` | número | Da fonte ou do título e da descrição ("casa de 180 m²", "125 m² (área construída)"), sem confundir com a área do terreno. |
| `ramo` | `"estadual"`, `"trabalho"`, `"federal"` ou `null` | Só em `modalidade: "judicial"`. Pelo número CNJ (dígito `J`: 8 estadual, 5 trabalho, 4 federal) e, sem número, pelo texto de `origem` ("Vara do Trabalho", "Vara Federal", "Vara Cível", "Foro de"). |
| `tribunal` | sigla ou `null` | Só em leilão judicial: `TJSP` (e `TJ` + UF, `TJDFT`), `TRT1` a `TRT24`, `TRF1` a `TRF6`. Pelo campo `TR` do número CNJ; sem número, só quando o texto diz o tribunal ou a região, ou quando é vara com sede declarada em SP. Como há dois tribunais do trabalho no estado, a "Vara do Trabalho de (município)/SP" segue a sede: `TRT2` nos municípios da lista do coletor (capital e parte da Grande São Paulo e da Baixada Santista), `TRT15` no interior e no restante do litoral. Fica `ramo` sem `tribunal` quando a sede está na zona de dúvida (os demais municípios da Grande São Paulo e da Baixada Santista), não é reconhecida ou vem sem "SP" ("Vara do Trabalho de São Paulo", sozinha, não basta). |
| `sinais_trechos` | objeto `{sinal: texto}` | Uma entrada para cada item de `sinais`, com até 200 caracteres: o trecho do anúncio (frase com mais de 200 caracteres é cortada na oração que contém o termo, com reticências) ou a frase do campo ou cálculo: "Campo de ocupação informado pela fonte: ocupado", "Lance mínimo de R$ 4.500.000 é 30% da avaliação de R$ 15.000.000", "Área de 0,10 ha, abaixo da fração mínima de parcelamento de 2 ha do município". Registro antigo sem o texto de origem: "Sinal registrado em coleta anterior; o trecho não está no texto guardado do anúncio". |
| `data_divergente` | `{"data", "fonte", "url", "lance_min"}` ou `null` | Outro anúncio do mesmo imóvel (`outras_fontes`) indica data futura cujo dia de calendário (Brasília) é anterior ao da próxima praça do registro principal. Guarda a mais próxima. `data` é ISO com `-03:00`, `fonte` o nome legível do site (ou o host), `url` o outro anúncio, `lance_min` número ou `null`. Sem próxima praça com data, fica `null`. Enquanto vale (data ainda futura e em dia anterior ao da próxima praça), é ela que o filtro de prazo (`dias_ate_leilao_max`), a ordenação por data e as contagens das telas usam. |
| `lance_divergente` | `{"lance_min", "fonte", "url", "data"}` ou `null` | Outro anúncio do mesmo imóvel (`outras_fontes`), para o mesmo dia ou sem data, tem lance mínimo pelo menos 0,5% menor que o do registro principal. Guarda o menor. `lance_min` é número, `fonte` o nome legível do site (ou o host), `url` o outro anúncio, `data` ISO com `-03:00` ou `null`. Não conta o valor que é de outra praça do próprio registro, nem anúncio com data passada. O app só mostra enquanto for menor que o lance vigente. |

Sinais (`sinais`), além dos que já existiam:

| Sinal | Quando | Peso na nota |
|---|---|---|
| `indisponibilidade` | O anúncio menciona indisponibilidade de bens. Essa menção não acende mais `penhoras_multiplas`. | -3 |
| `maior_area` | O anúncio descreve o lote como parte de área maior ("em maior área", "destacada de área maior", "a desmembrar", "sem matrícula individualizada", "parte de gleba maior"). | -8 |
| `penhoras_multiplas` | Várias penhoras, hipoteca ou outros credores. | -3 |

Frase negada ("não consta indisponibilidade"), hipotética ("se houver") ou de possibilidade ("pode ser
desmembrada") não acende sinal.

Limpeza dos textos: `cartorio` sem identificação ("RI local", "CRI", "Cartório local") fica vazio
("1º RI local" permanece, porque informa o ofício); `titulo`, `endereco` e `descricao` saem sem
escapes de barra invertida. Área em hectare, are e centiare ("21,07,30 hectares") sai em decimal em
`area_texto` e no `titulo` ("21,0730 hectares"), e `area_ha` recebe a medida exata; a `descricao` fica
como no anúncio.

Documentos pessoais: CPF, CNPJ e RG que venham no anúncio nunca ficam guardados com os dígitos à
mostra. `mascarar_documentos` (`collector/garimpo/texto.py`) troca cada dígito por `*`, sem mudar o
comprimento do texto, em `titulo`, `descricao`, `endereco`, `construcao_trecho` e em todos os trechos de
`sinais_trechos`, antes de o registro ser gravado; registros antigos são mascarados de novo a cada
coleta. `garimpo validar` recusa o registro que trouxer algum desses números em um desses campos. O
número do processo (CNJ) e o da matrícula não são documentos pessoais e ficam como estão.

`confianca_rural`: fica em 0,55 no máximo (o app escreve "Rural a confirmar" abaixo de 0,6) quando o
endereço ou o bairro é de loteamento urbano (quadra e lote, "Residencial", "Loteamento", "Conjunto
Habitacional", "Jardim ...", "Vila ...", "Distrito Industrial") e o próprio anúncio não diz zona rural,
sítio, chácara, fazenda ou estrada municipal. "Chácara urbana" não conta como dizer que é rural.

Nota: quando há o fator `classificacao` ("não é certo que seja imóvel rural"), não entra o bônus
genérico do fator `tipo` ("imóvel rural"). O fator vale -5 com confiança abaixo de 0,75 e -10 abaixo de
0,6.

## 1.2. Conferência na página do leiloeiro (`oficial`)

As fontes da coleta são bases de terceiros, que podem estar atrasadas. Com `--paginas-oficiais`, a
coleta abre a página de cada anúncio aberto no site do leiloeiro e confere data, valor e situação
(`collector/garimpo/oficial/`). O que a página diz vale sobre a base; o que foi trocado fica
registrado. O campo `oficial` do imóvel é opcional: ausente quer dizer que a página nunca foi
conferida (coleta sem a etapa, anúncio fechado ou ambiente sem acesso aos sites).

| Campo | Tipo | Significado |
|---|---|---|
| `em` | ISO com `-03:00` | Quando a página foi lida (ou quando se tentou). |
| `site` | texto | Nome do site do leiloeiro, ou o host. |
| `lido` | booleano | `true`: a página foi lida. `false`: não foi, e `motivo` diz por quê. |
| `motivo` | texto, só com `lido: false` | `bloqueio` (o site recusa acesso automatizado), `robots` (o `robots.txt` do site veda a página), `nao_encontrada` (404 ou 410, ou a página de "não encontrado" do próprio site, confirmada pela releitura de um lote que acabara de ser lido), `rede`, `layout` (a página não foi entendida, a leitura pareceu incorreta ou o site deixou de devolver páginas de lote) ou `tempo` (a etapa acabou antes). |
| `metodo` | `"presenca"`, opcional | Site sem leitor próprio: só se procurou, no texto da página, a data e o valor que a fonte informa. Com `confere: true`, os dois estavam lá. Nada é corrigido por esse método. |
| `situacao` | texto, opcional | Situação mostrada pelo site: `aberto`, `em_breve`, `encerrado`, `arrematado`, `sem_lance`, `suspenso` ou `cancelado`. `situacao_texto` guarda o rótulo do site. As quatro situações de encerramento, `suspenso` e `cancelado` mudam o `status` do imóvel. |
| `modalidade` | texto, opcional | Como o site chama a venda ("Leilão judicial", "Venda direta"). |
| `rotulos` | lista de textos, opcional | O nome que o site dá a cada praça, na ordem de `pracas` ("1º Leilão", "Encerramento"). Tem sempre o mesmo tamanho de `pracas`. |
| `compre_ja` | número, opcional | Preço de compra imediata mostrado pelo site, quando difere do lance mínimo. |
| `corrigido` | lista, opcional | O que a página trocou em relação à fonte: `{"campo": "data" \| "lance_min" \| "avaliacao" \| "status", "de", "para"}`. |
| `avisos` | lista de textos, opcional | Frases para a pessoa: valor lido muito diferente do anunciado (não aplicado), página só com datas passadas (não aplicada), leitura de situação desconsiderada. |
| `notas` | lista de até 3 textos de até 160 caracteres, opcional | O que a página informa e não põe a leitura em dúvida: documento que só abre com cadastro no site, página sem o edital, documentos sem endereço direto, lance que corre em outro sistema (por exemplo, o "Comprei" da PGFN). Nota igual a um aviso não é repetida. O app mostra as notas depois dos avisos, no bloco "No site do leiloeiro", e a análise as repete nos limites. |
| `fonte_ate` | ISO, opcional | A data mais distante que a fonte informava quando a página foi lida. Serve para saber, em uma coleta posterior sem acesso ao site, se a fonte trouxe uma data nova. |

Regras:
- Só anúncio com `status: "aberto"` e endereço `https://` é conferido. O `robots.txt` de cada site é
  respeitado, o programa se identifica (`GarimpoRural/1.0`) e espera 3 segundos entre pedidos ao mesmo
  site. Bloqueio não é contornado.
- A leitura de um site para, na rodada, depois de 3 recusas ou falhas de conexão seguidas, ou de 3
  páginas seguidas que não são de lote (5 quando nenhum lote do site foi lido na rodada), salvo se a
  releitura de um lote recém-lido mostrar que o site continua respondendo. O site e o motivo ficam em
  `meta.oficial.interrompidos`, e os lotes não lidos recebem `motivo` `bloqueio`, `rede` ou `layout`.
- Em cada site, primeiro são lidos os lotes com leilão em até 10 dias, pela data; depois os demais,
  começando pelo que está há mais tempo sem leitura (`oficial.em` da coleta anterior, com `lido: true`).
- Valor lido fora de 10% a 1.000% do anunciado, data fora de uma janela plausível ou página que só
  mostra datas passadas (sem dizer que o lote fechou) não são aplicados: ficam os dados da fonte e um
  aviso.
- Se, em uma mesma coleta, um site "fecha" antes da data 40% ou mais dos seus lotes, ou "corrige" data
  ou valor de metade deles, a leitura é tratada como defeito do leitor (o site mudou a página): não é
  usada, e `meta.oficial.suspeitos` acusa.
- A leitura vale por 72 horas: se a página não puder ser lida na coleta seguinte, o bloco anterior é
  mantido. Lote que o site mostrou como encerrado, arrematado, sem lance ou cancelado continua fechado
  além desse prazo, até que a fonte traga uma data posterior a `fonte_ate`.
- Trocar a origem do dado (da fonte para a página, ou o contrário) não gera mudança de preço nem de
  data em `mudancas.json`: só gera a de situação. Data que já passou e passa a aparecer também não.
- O campo nunca é copiado de um anúncio para outro quando registros são reunidos.

`meta.oficial` resume a etapa: `{"tentados", "lidos", "corrigidos", "fechados", "segundos"}`, mais
`nao_lidos` (`{motivo: quantidade}`), `reaproveitados`, `suspeitos` (`{site: quantidade}`),
`interrompidos` (`{site: "bloqueio" | "rede" | "layout"}`, os sites em que a leitura parou no meio) e
`sem_acesso: true` quando nenhuma página pôde ser lida (nesse caso os registros ficam exatamente como
vieram das fontes). O relatório repete os quatro primeiros números em `resumo.oficial`, com
`interrompidos` (lista de sites) quando houver.

## 2. Busca salva (filtro)

Campos e padrões em `filtro_padrao()` (`collector/garimpo/filtros.py`), com a mesma regra em
`app/js/dominio/filtros.js`; os vetores em `collector/tests/vetores_filtros.json` conferem os dois.

`com_construcao`: o imóvel tem construção quando `area_construida_m2` é um número maior que zero ou
`tem_construcao === true`. `com_construcao: true` exige que tenha; `false` exige que não tenha (o que
não informa conta como "não tem"); `null` não filtra. `incluir_incompletos` não muda essa regra.

## 3. Estado privado do app

Guardado no banco do artefato (`db`) ou, fora dele, em `localStorage` com as mesmas chaves.
Nunca vai para o repositório.

| Coleção/documento | Campos |
|---|---|
| `buscas/<id>` | Busca salva (seção 2) + `criada_em`. |
| `catalogo/<imovelId>` | `{"id","etapa","lance_max","notas","adicionado_em","atualizado_em","foto"?,"capa"?,"resumo":{titulo,municipio,area_ha,lance_min,proxima_data,url,tipo?,modalidade?,ibge?,ramo?,tribunal?},"checklist":{chave:bool},"custos"?:{idDoItem:number},"alertas_vistos"?:{"dd":gerado_em da análise ou "sem data","saiu":"ausente"|"removido"}}`. `capa` é a peça da folha de capas (`{url,colunas,linhas,coluna,linha,largura,altura}`) guardada para o item continuar com imagem se sair dos dados. Em `custos`, o valor é percentual nos itens `pct_lance` de `regras.json` e reais nos itens `valor`. `etapa`: `interesse`, `analise`, `aprovado`, `lance_dado`, `arrematado`, `descartado`. |
| `dd_pedidos/<imovelId>` | `{"id","pedido_em","status","nivel","obs","anexos":[{"id","nome","tipo"}],"resumo":{titulo,municipio,url},"disparado_em"?: ISO,"processo_informado"?: "NNNNNNN-DD.AAAA.J.TR.OOOO"}`. `processo_informado` é o número que a pessoa conhece e o anúncio não traz. `nivel`: `automatica` (padrão) ou `aprofundada`. `status`: `pendente`, `em_andamento`, `concluida`, `erro` (com `erro_msg`). Ver `docs/due-diligence.md`, seção 3. |
| `dd/<imovelId>` | Resultado da due diligence (ver `docs/due-diligence.md`). |
| `relatorios/<AAAA-MM-DD>` | `{"gerado_em","periodo":{de,ate},"resumo":{...},"novos":[...],"proximos":[...],"mudancas":[...],"texto":"markdown"}`. Cada item de `novos` e `proximos` traz `proxima_data` (a do registro principal), `data_divergente` (acima), `lance_divergente` (o do registro, enquanto valer) e `data_alerta` (a mais próxima das duas datas), que manda na lista dos próximos, nos alertas, nas contagens e em `dias`. O texto diz quando a data é a de outro anúncio e, no fim, de que dia partem as contagens ("hoje", "em N dias"). Acompanhado com `lance_divergente` ganha uma linha nos alertas. O widget e o aviso de "leilão em até 3 dias" seguem a mesma data. |
| `config/app` | `{"visto_ate": ISO, "tema": "auto|claro|escuro", "ordenacao": "...", "perfil": {orcamento_max, dist_max_km, area_min_ha, area_max_ha, preferencia: "casa"|"terreno"|"indiferente", atualizado_em}, "vistos"?: [{"id","em": ISO}], "relatorios_lidos"?: ["AAAA-MM-DD"]}`. O perfil preenche a folha de filtros quando a pessoa toca em "Usar meu perfil"; sozinho, não altera a nota nem a lista. `vistos` são os 12 últimos imóveis abertos, do mais recente para o mais antigo ("Vistos recentemente", no Catálogo). `relatorios_lidos` tira o selo "Não lido" do relatório. |
| `config/rotina` | `{"coleta": "trig_...", "dd": "trig_...", "agenda": "...", "atualizado_em": ISO}`. Gravado pela rodada automática (`tools/rotina.py`), nunca pelo app, que o usa para oferecer "atualizar agora". |

## 4. Feed compacto (`data/feed.json`)

```json
{"g":"2026-12-29T07:00:00-03:00","n":412,"ex":false,
 "itens":[{"i":"caixa-123","t":"sitio","m":"Atibaia","k":49,"a":12.1,"l":750000,"v":1500000,
           "d":"2027-01-15T14:00:00-03:00","p":2,"o":"j","s":82,"x":"2026-12-28","u":"https://..."}]}
```
`i` id, `t` tipo, `m` município, `k` distância da capital (km), `a` área (ha), `l` lance mínimo
vigente, `v` avaliação, `d` próxima data, `p` número da praça, `o` modalidade (`j` judicial,
`e` extrajudicial, `v` venda direta, `l` licitação, `o` outro), `s` nota, `x` primeira vez visto,
`u` url. Só imóveis abertos, ordenados por `d` crescente (sem data por último). Limite de 400 KB:
se passar, cortam-se os de menor nota.
